"""Audit-verified additions → reports/intl/verify/bo_sung_accepted.jsonl (QA fix 1, item 4.1 / 4.3). Replaces the coordinator's
hand-built file by one reproducible pass; every edge keeps attrs.nguon_bo_sung = audit_verified_1712 (load / rollback key, see
reports/intl/verify/bo_sung_LOAD_ROLLBACK.md).

Inputs: bo_sung_cau_van_A.jsonl (text: INSPIRED_BY / WROTE_FOR / PRODUCED, step codes), bo_sung_cau_van_B.jsonl (infobox + text,
app codes), verify_bo_sung_A.json / verify_bo_sung_B.json (verifier verdicts, input_line = 1-based line of the input file).
Rules (same as the coordinator's, except R5 which replaces the name filter on James Newton Howard / Delaney & Bonnie):
  R1  A / B new_edge rows with a verifier verdict other than CORRECT are dropped.
  R2  A INSPIRED_BY whose sentence only describes / compares (described as, compar…) is dropped when it has no influence word
      ('inspirational' is praise, not influence) or when what is described is a work / its sound ("This Is War was described as …").
  R3  A WROTE_FOR with confidence medium is held (bo_sung_held.jsonl), not accepted (verifier medium sample 4 / 6).
  R4  B THANH_VIEN whose note says touring / session member is dropped.
  R5  B THANH_VIEN that comes ONLY from the person-side infobox field past_member_of needs confirmation from the group side:
      the group's infobox members / current_members / past_members (local wikitext in enwiki_intl.sqlite, no API) names the person
      (link target, title, redirect or display name; when the infobox defers – "see below" – its members / personnel / line-up
      sections), or a corpus sentence on either page mentions both with a membership cue and
      no touring / session / guest cue. Otherwise dropped (listed with reason in the ledger).
  R6  relation codes normalised to step codes (THANH_VIEN → MEMBER_OF, HOP_TAC → COLLABORATED_WITH, TACH_NHOM_SOLO →
      LEFT_GROUP_SOLO, LAP_HANG → FOUNDED_LABEL, TRUC_THUOC → SIGNED_TO, TRANH_CHAP_HANG → LABEL_DISPUTE, NGUOI_THAN → SPOUSE_OF /
      RELATIVE_OF by attrs.quan_he); the original code is kept in attrs.rel_app.
Output: bo_sung_accepted.jsonl (the previous file is kept as bo_sung_accepted.jsonl.bak_<time>), bo_sung_held.jsonl,
        bo_sung_accepted_ledger.json (counts + every drop / hold with its rule).
Run: python3 intl/bo_sung_accept.py [--dry]
"""
import collections
import json
import re
import shutil
import sqlite3
import sys
import time
import zlib
from pathlib import Path

import mwparserfromhell as mw

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'data' / 'intl'
V = ROOT / 'reports' / 'intl' / 'verify'
TAG = 'audit_verified_1712'
APP_TO_REL = {'TRUYEN_CAM_HUNG': 'INSPIRED_BY', 'SAN_XUAT_CHO': 'PRODUCED', 'TRANH_CHAP_HANG': 'LABEL_DISPUTE', 'TACH_NHOM_SOLO': 'LEFT_GROUP_SOLO',
              'THANH_VIEN': 'MEMBER_OF', 'TRUC_THUOC': 'SIGNED_TO', 'HOP_TAC': 'COLLABORATED_WITH', 'THUOC_DONG_NHAC': 'HAS_GENRE',
              'SANG_TAC': 'WROTE_FOR', 'LAP_HANG': 'FOUNDED_LABEL'}   # = intl/build_graph.py APP_TO_REL
DESCRIBE = re.compile(r'(?i)described as|compar')
INFL_WORD = re.compile(r'(?i)influenc|inspir|idol|role model|modell?ed|hero|grew up listening|looked up to')   # = eval_run.INFL_WORD
INFL_STRICT = re.compile(r'(?i)influenc|inspir(?!ational)|idol|role model|modell?ed|hero|grew up listening|looked up to')
WORK_DESCRIBED = re.compile(r'(?i)\b(?:release|album|single|record|song|sound|EP|LP)\b[^.;]{0,60}\bdescribed as')
EARLIER_ROLE = re.compile(r'(?i)\b(?:initially|originally|first|at first)\b[^.;]{0,30}\b(?:session|guest|touring|fill)')
TOURING = re.compile(r'(?i)touring|session')
MEMBER_CUE = re.compile(r'(?i)\b(?:join\w*|member|founding|co-?found\w*|formed|line-?up|left|quit|replac\w*|frontman|guitarist|bassist|'
                        r'drummer|singer|vocalist|keyboardist|rejoin\w*|reunit\w*)\b')
NOT_MEMBER_CUE = re.compile(r'(?i)\btour(?:ing|ed|s)?\b|session|guest|fill(?:ed|ing)?[- ]in|substitut\w*|stand-?in|deputi\w*|live (?:band|musician)')
GROUP_FIELDS = ('members', 'current_members', 'past_members', 'former_members')


def jl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8')]


def verdicts(f, inp):
    """input_line (1-based) → verdict; checked against the input row's (src, rel, dst)"""
    out, bad = {}, 0
    for x in json.load(open(f, encoding='utf-8')):
        i = x.get('input_line')
        if i is None:
            continue
        r = inp[i - 1]
        if (r['src'], r['rel'], r['dst']) != (x['src'], x['rel'], x['dst']):
            bad += 1; continue
        out[i] = x
    return out, bad


class GroupSide:
    """members named on the group's own infobox (local wikitext) + corpus sentences mentioning both"""
    def __init__(self):
        self.db = sqlite3.connect(f'file:{D / "enwiki_intl.sqlite"}?mode=ro', uri=True, timeout=120)
        self.title = dict(self.db.execute('SELECT qid, title FROM pages'))
        self.redir = collections.defaultdict(set)
        for t, q in self.db.execute('SELECT from_title, qid FROM redirects'):
            self.redir[q].add(t)
        self.name = {e['qid']: e['name'] for e in jl(D / 'loc' / 'corpus' / 'entities.jsonl')}
        self.sents = collections.defaultdict(list)
        for s in jl(D / 'loc' / 'corpus' / 'sentences.jsonl'):
            if s.get('mentions'):
                self.sents[s['page']].append(s)

    def forms(self, q):
        xs = {self.title.get(q), self.name.get(q)} | self.redir.get(q, set())
        xs |= {re.sub(r'\s*\(.*\)$', '', x) for x in xs if x}
        return {x.replace('_', ' ').strip().lower() for x in xs if x}

    def infobox_members(self, g):
        row = self.db.execute('SELECT wikitext_z FROM pages WHERE qid = ?', (g,)).fetchone()
        if not row:
            return None
        code = mw.parse(zlib.decompress(row[0]).decode('utf-8', 'replace'))
        vals = []
        for t in code.filter_templates(recursive=True):
            if str(t.name).strip().lower().startswith('infobox'):
                for p in t.params:
                    if str(p.name).strip().lower().replace(' ', '_') in GROUP_FIELDS:
                        v = p.value
                        vals += [str(l.title).strip().lower() for l in v.filter_wikilinks()]
                        vals += [str(l.text).strip().lower() for l in v.filter_wikilinks() if l.text]
                        vals += [x.strip().lower() for x in re.split(r'[\n*,]|<br\s*/?>', v.strip_code()) if x.strip()]
        # the infobox often defers ("see below", "#Band members", "List of … members"): the group page's own members /
        # personnel / line-up sections are the group side too
        for sec in code.get_sections(matches=r'(?i)member|personnel|line-?up', include_headings=False):
            vals += [str(l.title).strip().lower() for l in sec.filter_wikilinks()]
            vals += [x.strip().lower() for x in re.split(r'[\n*,;–—(]|<br\s*/?>| - ', sec.strip_code()) if x.strip()]
        return vals

    def confirm(self, person, g):
        vals = self.infobox_members(g)
        if vals and self.forms(person) & set(vals):
            return 'group_infobox'
        for pg, other in ((g, person), (person, g)):
            for s in self.sents.get(pg, []):
                if other in s['mentions'] or (pg == g and person in s['mentions']):
                    t = s['text']
                    # "joined X after initially playing as a session musician": the earlier role does not block the joining
                    if MEMBER_CUE.search(t) and (not NOT_MEMBER_CUE.search(t) or (re.search(r'(?i)\bjoin\w*', t) and EARLIER_ROLE.search(t))):
                        return 'text:' + s['text'][:160]
        return None


def main():
    dry = '--dry' in sys.argv
    A, B = jl(V / 'bo_sung_cau_van_A.jsonl'), jl(V / 'bo_sung_cau_van_B.jsonl')
    vA, badA = verdicts(V / 'verify_bo_sung_A.json', A)
    vB, badB = verdicts(V / 'verify_bo_sung_B.json', B)
    n, ledger, acc, held = collections.Counter(), [], [], []
    gs = GroupSide()

    def drop(src, i, e, rule, why=''):
        n[f'{src}:{rule}'] += 1
        ledger.append({'file': src, 'input_line': i, 'src': e['src'], 'rel': e['rel'], 'dst': e['dst'], 'rule': rule, 'why': why})

    for i, e in enumerate(A, 1):
        v = vA.get(i)
        if v and v['verdict'] != 'CORRECT':
            drop('A', i, e, 'R1_verifier', v['verdict']); continue
        txt = ' '.join([(e['attrs'].get('quote') or '')] + [p.get('text') or '' for p in e.get('provenance') or []])
        if e['rel'] == 'INSPIRED_BY' and DESCRIBE.search(txt) and (not INFL_STRICT.search(txt) or WORK_DESCRIBED.search(txt)):
            drop('A', i, e, 'R2_described_compared'); continue
        if e['rel'] == 'WROTE_FOR' and e['attrs'].get('confidence') == 'medium':
            n['A:R3_held'] += 1; held.append(e); continue
        acc.append(e)
    for i, e in enumerate(B, 1):
        v = vB.get(i)
        if v and v.get('set', 'new_edge') == 'new_edge' and v['verdict'] != 'CORRECT':
            drop('B', i, e, 'R1_verifier', v['verdict']); continue
        a = e.get('attrs') or {}
        if e['rel'] == 'THANH_VIEN' and TOURING.search(a.get('note') or ''):
            drop('B', i, e, 'R4_touring_session'); continue
        if e['rel'] == 'THANH_VIEN' and a.get('infobox_field') == 'past_member_of':
            # other evidence for the same pair in B from the group side counts too
            side = next(('B_group_infobox' for x in B if (x['src'], x['dst']) == (e['src'], e['dst'])
                         and (x.get('attrs') or {}).get('infobox_field') in ('past_members', 'current_members')), None) or gs.confirm(e['src'], e['dst'])
            if not side:
                drop('B', i, e, 'R5_past_member_of_unconfirmed', 'no group-side infobox / membership sentence'); continue
            e = {**e, 'attrs': {**a, 'xac_nhan_phia_nhom': side}}
            n['B:R5_confirmed'] += 1
        acc.append(e)
    out = []
    for e in acc:
        a = dict(e.get('attrs') or {})
        r = e['rel']
        if r in APP_TO_REL or r == 'NGUOI_THAN':
            a['rel_app'] = r
            r = ('SPOUSE_OF' if a.get('quan_he') == 'vo_chong' else 'RELATIVE_OF') if r == 'NGUOI_THAN' else APP_TO_REL[r]
        a['nguon_bo_sung'] = TAG
        out.append({**e, 'rel': r, 'attrs': a})
    summary = {'A_in': len(A), 'B_in': len(B), 'verify_line_mismatch': {'A': badA, 'B': badB}, 'counts': dict(sorted(n.items())),
               'accepted': len(out), 'held': len(held), 'by_rel': dict(collections.Counter(e['rel'] for e in out)),
               'endpoint_not_node': sum(1 for e in out if e['attrs'].get('src_is_node') is False or e['attrs'].get('dst_is_node') is False)}
    print(json.dumps(summary, ensure_ascii=False))
    for x in ledger:
        if x['rule'].startswith('R5'):
            print('  R5 drop:', gs.name.get(x['src'], x['src']), '->', gs.name.get(x['dst'], x['dst']))
    if dry:
        return
    f = V / 'bo_sung_accepted.jsonl'
    if f.exists():
        shutil.copy2(f, f.with_name(f.name + time.strftime('.bak_%Y%m%d_%H%M%S')))
    for path, rows in ((f, out), (V / 'bo_sung_held.jsonl', held)):
        with open(path, 'w', encoding='utf-8') as fo:
            for e in rows:
                fo.write(json.dumps(e, ensure_ascii=False) + '\n')
    (V / 'bo_sung_accepted_ledger.json').write_text(json.dumps({**summary, 'ledger': ledger}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('→', f, len(out))


if __name__ == '__main__':
    main()
