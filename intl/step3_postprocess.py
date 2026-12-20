"""Step 3 post-processing (QA fix 1, item 1.1–1.5): reproduces by rule what was done by hand to step3_edges_v3b / v3c.jsonl.

Input : the collect output (default data/intl/loc/step3_edges.jsonl, i.e. step3_agents.py collect without --performer-guard),
        the step-3 results / batches (notes, sentence pairs), the delta review reports/intl/verify/review_delta.json (items) +
        review_delta_result_{A,B,C}.json (raw reviewer verdicts; review_delta_final.json fills missing ids) and step1 MEMBER_OF (dates).
Output: --out (default <collect stem>_pp.jsonl) + <out stem>_ledger.json (every decision with its rule, counts).

Passes (each can be switched off; all off = input unchanged):
  (b) review per (page, sid)   [--no-review]   drop removes that sentence's evidence (edge goes when none is left); change_rel moves it to
      (src, new_rel, dst); keep changes nothing. Items whose edge / evidence is not in the input are counted (review_khong_co_canh).
      The RAW reviewer verdicts are used, so no hand override is needed; the restore rule (d) is applied on top.
  (d) restore rule for WROTE_FOR   [--no-restore]   a raw 'drop' whose reason says src performs on the record is re-decided from
      role_on_record (derived from the reason): featured / duet-joint-own record / lead → drop stays; backing / session → keep (still a
      writing credit), unless src was a member of dst at the time (step1 MEMBER_OF; record year from the row / sentence against the
      membership years; a "later / eventually joined / became a member" cue = not a member then; no year = member). Reasons naming
      another defect (no release, cover, list not tied, conducted, premiere, wrong direction …) are never restored.
  (e) hub list sentences   [--no-list-hub]   a sentence naming >= --hub-min (8) linked artists whose page subject wrote / produced for
      a list: each listed dst gets the relations whose verbs are attached to the list segment before its name (wr… → WROTE_FOR,
      produc… → PRODUCED), evidence = that sentence only, attrs.list_hub = true, confidence medium; other WROTE_FOR / PRODUCED
      evidence of the sentence for that pair is removed. Review verdicts on such rows that argue only about the list tie are superseded
      (item-specific ones – unsupported, joint single, duet, cover – still apply).
  (a) note-derived second relation   [--no-notes]   a kept WROTE_FOR / PRODUCED row whose reader note states the other relation
      ("X PRODUCED Y", "-> Y (WROTE_FOR)", "also wrote / produced …", not "… produced by …") gives (src, other, dst) with ONLY that
      sentence as evidence (method agent:step3:note, attrs.tu_ghi_chu = the row's relation) – only on non-hub sentences (< hub-min
      linked artists) and never member → own group.
  (g) review2 G6 rows on hub sentences   [--no-g6-hub | PP_G6_HUB=0]   a row the second reviewer added (review.rule G6 / review.added)
      on a sentence with >= hub-min linked artists or >= hub-min distinct dsts of the same src: its evidence from that sentence is
      marked list_hub + g6_hub (build_graph F22 then drops it unless another sentence supports the pair). gate_core1_step3.
  (c) no hand reversals: the Parsons → Benatar reversal of v3c is NOT reproduced (review id 1026 is 'drop' only).

Run: python3 intl/step3_postprocess.py [--in FILE] [--out FILE] [--hub-min 8] [--no-review] [--no-restore] [--no-list-hub] [--no-notes]
     or python3 intl/step3_agents.py collect --postprocess [--out FILE]   (collect, then this with the same file as input)
"""
import argparse
import collections
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step3_agents as S3  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'data' / 'intl'
V = ROOT / 'reports' / 'intl' / 'verify'
TWO = ('WROTE_FOR', 'PRODUCED')
OTHER = {'WROTE_FOR': 'PRODUCED', 'PRODUCED': 'WROTE_FOR'}

# (d) role_on_record from the reviewer's reason
PERF = re.compile(r'(?i)perform|play|backing|background|harmony|additional vocal|guitar|bass|drum|keyboard|piano|harmonica|instrument|'
                  r'musician|\bsang\b|\bsings?\b|vocal|featur|duet|joint')
BLOCK = re.compile(r'(?i)no (?:record|release|recording)|never (?:released|recorded)|unreleased|shelved|scrapped|\bcover|not tied|'
                   r'does not tie|wrong direction|concert|conduct|premiere|not (?:the |a )?songwriter|not written for|alone')
ROLES = [('featured', re.compile(r'(?i)featur|guest (?:vocal|singer|verse|rap|artist|appearance)|as (?:a |the )?guest(?! musician)|hook')),
         ('duet_joint_own', re.compile(r"(?i)duet|joint|own (?:record|album|soundtrack|single)|writer.s own")),
         ('backing', re.compile(r'(?i)backing|background|harmony|additional vocal')),
         ('lead', re.compile(r'(?i)vocal|\bsang\b|\bsings?\b|singer|rapp')),
         ('session', re.compile(r'(?i)play|guitar|bass|drum|keyboard|piano|harmonica|instrument|musician|perform|arrang|session'))]
RESTORE_ROLES = {'backing', 'session'}
LATER = re.compile(r'(?i)\b(?:later|eventually|subsequently|afterwards|then)\b[^.;]{0,40}\b(?:join\w*|bec[ao]me?s?|became)\b')
YEAR = re.compile(r'\b(19[0-9]{2}|20[0-9]{2})\b')
# (b)/(e) a review reason that argues only about the list tie (superseded by the hub rule)
LIST_TIE = re.compile(r'(?i)not tied|does not tie|conjunctive|long list')
ITEM_SPECIFIC = re.compile(r'(?i)unsupported|joint|duet|cover|wrong|featur|never|unreleased')
# (a) note stating the other relation
NOTE_REL = {'PRODUCED': re.compile(r'\bPRODUCED\b|(?i:\balso (?:co-?)?produc(?:ed|es|e|ing)\b)(?!\s+by\b)'),
            'WROTE_FOR': re.compile(r'\bWROTE_FOR\b|(?i:\balso (?:co-?)?(?:wrote|written|writes)\b)(?!\s+by\b)')}
VERB = {'WROTE_FOR': re.compile(r'(?i)\b(?:co-?)?wr(?:ote|itten|ite|iting)\b|\bsongwrit'), 'PRODUCED': re.compile(r'(?i)\bproduc(?:ed|ing|es|e)\b')}


def role_on_record(reason):
    if not PERF.search(reason or '') or BLOCK.search(reason or ''):
        return None
    return next((r for r, rx in ROLES if rx.search(reason)), None)


def load_rows(B):
    """(page, sid) → {'text', 'pairs', 'n_art', 'rows': [result rows]} over all result / batch files (as collect)"""
    out = {}
    for f in sorted((B / 'step3_results').glob('kq_*.json')):
        lf = B / 'step3_batches' / f'lo_{S3.batch_id(f)}.json'
        if not lf.exists():
            continue
        ss = {}
        for r in json.load(open(lf, encoding='utf-8')):
            x = ss.setdefault(r['sid'], {**r, 'pairs': []})
            x['pairs'] = x['pairs'] + r['pairs']
        for k in json.load(open(f, encoding='utf-8')):
            s = ss.get(k.get('sid'))
            if not s:
                continue
            key = (s['page'], s['sid'])
            o = out.setdefault(key, {'text': s.get('text'), 'pairs': s['pairs'], 'section': s.get('section'), 'lo': S3.batch_id(f), 'rows': []})
            o['rows'].append(k)
    for o in out.values():
        o['n_art'] = len({q for p in o['pairs'] for q, t in ((p['a'], p.get('type_a')), (p['b'], p.get('type_b'))) if t in ('ARTIST', 'GROUP')})
    return out


def members(B):
    m = collections.defaultdict(dict)   # src → {group: (from_year, to_year)}
    for l in open(B / 'step1_edges.jsonl', encoding='utf-8'):
        e = json.loads(l)
        if e['rel'] == 'MEMBER_OF':
            a = e.get('attrs') or {}
            y = lambda v: int(v[:4]) if isinstance(v, str) and v[:4].isdigit() else None
            m[e['src']][e['dst']] = (y(a.get('tu')), y(a.get('den')))
    return m


def member_at_time(mem, src, dst, year, text):
    if dst not in mem.get(src, {}):
        return False
    if LATER.search(text or ''):
        return False
    tu, den = mem[src][dst]
    if year and tu:
        return tu <= year <= (den or 9999)
    return True


CLAUSE = re.compile(r'(?i)\b(?:has|have|had|was|were|is|are|played|worked|collaborated|recorded|toured|performed|sang|signed)\b')


def attached_verbs(text, name_variants):
    """relations whose verbs stand in the list segment before the first occurrence of the listed item's name"""
    pos = [text.find(n) for n in name_variants if n and text.find(n) >= 0]
    if not pos:
        return set()
    pre = text[:min(pos)]
    while re.search(r'\([^()]*\)', pre):          # closed parentheses inside the list do not end the list segment
        pre = re.sub(r'\([^()]*\)', '', pre)
    pre = pre.rsplit('(', 1)[-1]
    # a ';' inside a list ("…; dance acts including …; and rock acts including X") continues it: walk back over verbless segments,
    # stop at a segment that starts another clause
    for seg in reversed(pre.split(';')):
        got = {r for r, rx in VERB.items() if rx.search(seg)}
        if got:
            return got
        if CLAUSE.search(seg):
            return set()
    return set()


def run(inp, out, hub_min=8, review=True, restore=True, list_hub=True, notes=True, B=D / 'loc', g6_hub=None):
    if g6_hub is None:   # pass (g); off: --no-g6-hub or PP_G6_HUB=0
        g6_hub = os.environ.get('PP_G6_HUB', '1') != '0'
    edges = [json.loads(l) for l in open(inp, encoding='utf-8')]
    idx = {(e['src'], e['rel'], e['dst']): e for e in edges}
    rows = load_rows(B)
    mem = members(B)
    ename = {e['qid']: e['name'] for e in map(json.loads, open(B / 'corpus' / 'entities.jsonl', encoding='utf-8'))}
    n, ledger = collections.Counter(), []
    pk = lambda p: (p.get('page'), p.get('sid'))

    def strip(key, page, sid):
        """remove the (page, sid) evidence from edge key; returns the removed items"""
        e = idx.get(key)
        if not e:
            return []
        hit = [p for p in e['provenance'] if pk(p) == (page, sid)]
        if hit:
            e['provenance'] = [p for p in e['provenance'] if pk(p) != (page, sid)]
            if not e['provenance']:
                del idx[key]
            else:
                e['attrs'] = {**e['attrs'], 'quote': e['provenance'][0].get('quote'), 'confidence': e['provenance'][0].get('confidence')}
        return hit

    def add(key, provs, base_attrs, methods):
        e = idx.get(key)
        if e is None:
            idx[key] = {'src': key[0], 'rel': key[1], 'dst': key[2], 'directed': True, 'methods': methods,
                        'attrs': {**base_attrs, 'quote': provs[0].get('quote')}, 'provenance': list(provs)}
            return 'new'
        have = {pk(p) for p in e['provenance']}
        new = [p for p in provs if pk(p) not in have]
        e['provenance'] += new
        for m_ in methods:
            if m_ not in e['methods']:
                e['methods'] = e['methods'] + [m_]
        return 'merged' if new else 'present'

    def is_hub(page, sid, src):
        s = rows.get((page, sid))
        return bool(s and s['n_art'] >= hub_min and src == page)

    # ---------------- (b) + (d) review per (page, sid)
    if review:
        items = {x['id']: x for x in json.load(open(V / 'review_delta.json', encoding='utf-8'))}
        verdict = {x['id']: x for x in json.load(open(V / 'review_delta_final.json', encoding='utf-8'))}
        for f in 'ABC':
            p_ = V / f'review_delta_result_{f}.json'
            if p_.exists():
                verdict.update({x['id']: x for x in json.load(open(p_, encoding='utf-8'))})   # raw verdicts win (no hand overrides)
        for i in sorted(items):
            it, v = items[i], verdict.get(i)
            if not v:
                n['review_khong_co_phan_quyet'] += 1; continue
            d, reason = v['verdict'], v.get('reason') or ''
            key = (it['src'], it['rel'], it['dst'])
            rec = {'id': i, 'key': key, 'page': it['page'], 'sid': it['sid'], 'verdict_goc': d, 'reason': reason}
            if list_hub and it['rel'] in TWO and is_hub(it['page'], it['sid'], it['src']) and d != 'keep' \
                    and LIST_TIE.search(reason) and not ITEM_SPECIFIC.search(reason):
                n['review_thay_boi_list_hub'] += 1; ledger.append({**rec, 'ap_dung': 'list_hub'}); continue
            if restore and d == 'drop' and it['rel'] == 'WROTE_FOR':
                role = role_on_record(reason)
                if role:
                    s = rows.get((it['page'], it['sid'])) or {}
                    row = next((k for k in s.get('rows', []) if (k['src'], k['rel'], k['dst']) == key), {})
                    ym = YEAR.search(it.get('text') or '')
                    year = row.get('year') if isinstance(row.get('year'), int) else (int(ym.group(1)) if ym else None)
                    mb = member_at_time(mem, it['src'], it['dst'], year, it.get('text'))
                    rec.update(role_on_record=role, member_at_time=mb)
                    if role in RESTORE_ROLES and not mb:
                        d = 'keep'; n['khoi_phuc_luat_d'] += 1
                        e = idx.get(key)
                        for p in (e or {}).get('provenance', []):
                            if pk(p) == (it['page'], it['sid']):
                                p['role_on_record'] = role
            rec['ap_dung'] = d
            if d == 'keep':
                n['review_keep'] += 1
                if key not in idx or not any(pk(p) == (it['page'], it['sid']) for p in idx[key]['provenance']):
                    n['review_khong_co_canh'] += 1; rec['khong_co_canh'] = True
            elif d == 'drop':
                hit = strip(key, it['page'], it['sid'])
                n['review_drop' if hit else 'review_khong_co_canh'] += 1
                rec['khong_co_canh'] = not hit
            elif d == 'change_rel' and v.get('new_rel'):
                hit = strip(key, it['page'], it['sid'])
                if hit:
                    old = idx.get(key) or {'attrs': {}}
                    add((it['src'], v['new_rel'], it['dst']), [{**p, 'review': f"change_rel from {it['rel']}"} for p in hit],
                        {k_: v_ for k_, v_ in (old.get('attrs') or {}).items() if k_ != 'quote'} or {'confidence': hit[0].get('confidence')},
                        ['agent:step3'])
                    n['review_change_rel'] += 1
                else:
                    n['review_khong_co_canh'] += 1; rec['khong_co_canh'] = True
            ledger.append(rec)

    # ---------------- (e) hub list sentences
    if list_hub:
        for (page, sid), s in rows.items():
            if s['n_art'] < hub_min:
                continue
            pairs = collections.defaultdict(list)
            for k in s['rows']:
                if k.get('rel') in TWO and k.get('confidence') != 'low' and k.get('src') == page and k.get('dst') and k['dst'] != page:
                    pairs[k['dst']].append(k)
            nm_of = {}
            for dst in pairs:
                names = {ename.get(dst, '')} | {p.get('name_a') if p['a'] == dst else p.get('name_b') for p in s['pairs'] if dst in (p['a'], p['b'])}
                nm_of[dst] = {re.sub(r'\s*\(.*\)$', '', x or '').strip() for x in names} - {''}
            # verbs attached to the list as a whole (segment before its first item found in the text): used for an item whose name
            # form is not in the text (P!nk for Pink (singer))
            list_rels = attached_verbs(s['text'] or '', set().union(*nm_of.values())) if nm_of else set()
            for dst, ks in pairs.items():
                found = any(x and x in (s['text'] or '') for x in nm_of[dst])
                rels = attached_verbs(s['text'] or '', nm_of[dst]) if found else list_rels
                if not rels:
                    n['hub_khong_co_dong_tu_gan'] += 1; continue
                # item-specific review drops for this pair stay applied (the edge evidence is already gone): do not re-add
                gone = {(r['key'][1]) for r in ledger if r.get('ap_dung') == 'drop' and (r['page'], r['sid']) == (page, sid)
                        and r['key'][0] == page and r['key'][2] == dst and ITEM_SPECIFIC.search(r['reason'])}
                q = ks[0]
                prov = {'page': page, 'sid': sid, 'text': s['text'], 'lo': s['lo'], 'quote': q.get('quote'), 'confidence': 'medium', 'list_hub': True}
                for r in TWO:
                    key = (page, r, dst)
                    if r not in rels or gone:
                        if strip(key, page, sid):
                            n['hub_bo_quan_he_khong_gan:' + r] += 1
                        continue
                    strip(key, page, sid)
                    st = add(key, [prov], {'detail': q.get('detail'), 'year': q.get('year'), 'confidence': 'medium', 'section': s['section'],
                                           'list_hub': True}, ['agent:step3:list_hub'])
                    if st == 'new' or len(idx[key]['provenance']) == 1:
                        idx[key]['attrs'].update(list_hub=True, confidence='medium')
                    n['hub_canh:' + r + ':' + st] += 1
                if gone:
                    n['hub_giu_quyet_dinh_rieng'] += 1

    # ---------------- (g) review2 G6 second relation on hub list sentences (gate_core1_step3 rec. 2): a row the second reviewer ADDED
    # (review.rule == 'G6' or review.added) on a list sentence (>= hub_min linked artists, or >= hub_min distinct dsts read with the
    # same src as WROTE_FOR / PRODUCED) carries no evidence of its own beyond the list → its evidence from that sentence is marked
    # list_hub (+ g6_hub) like pass (e), so build_graph F22 drops it unless another sentence supports the pair.
    if g6_hub:
        for (page, sid), s in rows.items():
            for k in s['rows']:
                rv = k.get('review')
                if not (isinstance(rv, dict) and (rv.get('rule') == 'G6' or rv.get('added'))) or k.get('rel') not in TWO:
                    continue
                n_dst = len({r.get('dst') for r in s['rows'] if r.get('src') == k.get('src') and r.get('rel') in TWO})
                if s['n_art'] < hub_min and n_dst < hub_min:
                    continue
                e = idx.get((k.get('src'), k['rel'], k.get('dst')))
                hit = [p for p in (e or {}).get('provenance', []) if pk(p) == (page, sid)]
                if not hit:
                    n['g6_hub_khong_co_bang_chung'] += 1; continue
                if all(p.get('list_hub') for p in hit):
                    n['g6_hub_da_la_list_hub'] += 1; continue
                for p in hit:
                    p.update(list_hub=True, g6_hub=True)
                if all(p.get('list_hub') for p in e['provenance']):
                    e['attrs'] = {**e['attrs'], 'list_hub': True}
                    n['g6_hub_danh_dau:' + k['rel'] + ':chi_con_list_hub'] += 1
                else:
                    n['g6_hub_danh_dau:' + k['rel'] + ':con_bang_chung_khac'] += 1
                ledger.append({'key': (k['src'], k['rel'], k['dst']), 'page': page, 'sid': sid, 'ap_dung': 'g6_hub', 'reason': 'G6 row on hub sentence'})

    # ---------------- (a) note-derived second relation (non-hub sentences only, that sentence only)
    if notes:
        groups_of = {s: set(g) for s, g in mem.items()}
        for (page, sid), s in rows.items():
            for k in s['rows']:
                r = k.get('rel')
                if r not in TWO or k.get('confidence') == 'low' or not k.get('note'):
                    continue
                o = OTHER[r]
                if not NOTE_REL[o].search(k['note']):
                    continue
                base = idx.get((k['src'], r, k['dst']))
                if not base or not any(pk(p) == (page, sid) for p in base['provenance']):
                    n['ghi_chu_bo_canh_goc_khong_con'] += 1; continue
                if s['n_art'] >= hub_min:
                    n['ghi_chu_bo_cau_hub'] += 1; continue
                if k['dst'] in groups_of.get(k['src'], ()):
                    n['ghi_chu_bo_thanh_vien_nhom_minh'] += 1; continue
                prov = {'page': page, 'sid': sid, 'text': s['text'], 'lo': s['lo'], 'quote': k.get('quote'), 'confidence': k.get('confidence'),
                        'tu_ghi_chu': r, 'note': k['note']}
                st = add((k['src'], o, k['dst']), [prov], {'detail': k.get('detail'), 'year': k.get('year'), 'confidence': k.get('confidence'),
                                                           'section': s['section'], 'tu_ghi_chu': r}, ['agent:step3:note'])
                n['ghi_chu_canh:' + o + ':' + st] += 1

    res = list(idx.values())
    with open(out, 'w', encoding='utf-8') as fo:
        for e in res:
            fo.write(json.dumps(e, ensure_ascii=False) + '\n')
    summary = {'input': str(inp), 'output': str(out), 'hub_min': hub_min,
               'passes': {'review': review, 'restore': restore, 'list_hub': list_hub, 'notes': notes, 'g6_hub': g6_hub},
               'counts': dict(sorted(n.items())), 'edges_in': len(edges), 'edges_out': len(res),
               'by_rel_out': dict(collections.Counter(e['rel'] for e in res))}
    Path(out).with_name(Path(out).stem + '_ledger.json').write_text(
        json.dumps({**summary, 'decisions': [{**r, 'key': list(r['key'])} for r in ledger]}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', default=str(D / 'loc' / 'step3_edges.jsonl'))
    ap.add_argument('--out')
    ap.add_argument('--hub-min', type=int, default=8)
    ap.add_argument('--no-review', action='store_true')
    ap.add_argument('--no-restore', action='store_true')
    ap.add_argument('--no-list-hub', action='store_true')
    ap.add_argument('--no-notes', action='store_true')
    ap.add_argument('--no-g6-hub', action='store_true', help='pass (g) off: review2 G6 rows on hub sentences stay plain evidence')
    ap.add_argument('--khong-loc', action='store_true')
    a = ap.parse_args(argv)
    inp = Path(a.inp)
    out = Path(a.out) if a.out else inp.with_name(inp.stem + '_pp.jsonl')
    run(inp, out, a.hub_min, not a.no_review, not a.no_restore, not a.no_list_hub, not a.no_notes,
        B=D / ('raw' if a.khong_loc else 'loc'), g6_hub=False if a.no_g6_hub else None)


if __name__ == '__main__':
    main()
