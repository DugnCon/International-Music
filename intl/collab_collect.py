"""Collect + normalise the collab round (COLLABORATED_WITH / MEMBER_OF read from sentences, intl/AGENT_PROMPT_COLLAB.md) into a step-3 edge
file with the record layout of step3_agents.collect (src, rel, dst, directed, methods, attrs{quote, detail, year, confidence, section, …},
provenance[{page, sid, text, lo, quote, confidence}]).

Read-only on every shared file: batches data/intl/loc/step3_batches_collab/lo_c*.json, results step3_results_collab/kq_c*.json (only
pairs of a batch whose kq exists and validates: same length, same sid / a / b order), the graph data/clean/intl_loc_core_final
(membership for R-bandmates, new-pair counts, fragment simulation). Re-runnable: rerun when more kq files arrive.

Rules (each on by default, --no-<rule> switches it off; every rule is counted):
  gate        rel ∈ RELS and ∈ the item's prompt_rels; src / dst must be the pair (a, b) (else repaired from a / b); src ≠ dst.
  COLLAB      sorted pair (src = min qid string). MEMBER_OF person → group by the batch types (swapped when written group → person;
              person ↔ person / group ↔ group dropped).
  R-low       confidence low dropped (as step3_agents.collect).
  R-defn      (prompt counter-examples the early batches still output) detail says only a sample / interpolation, or (lowercase,
              outside a quoted title) a planned / announced / unreleased / shelved work → low (dropped). A remix, a joint cover or a
              joint tribute record is NOT dropped (both artists perform on it).
  R-member-not-node  MEMBER_OF whose group endpoint is a generic lowercase word or a "list of" page → dropped.
  R-tour      COLLABORATED_WITH whose detail / role is only a touring / backing-band / stand-in role, no named tour / show and no joint
              record / TV / concert appearance → low (dropped). --tour-sideman (off): also "sideman in X's band" with no named work
              (counted either way; the prompt's sideman clause keeps them).
  R-bandmates person ↔ person COLLABORATED_WITH, both members of the same group (core_final THANH_VIEN / TACH_NHOM_SOLO or a MEMBER_OF row
              of this round that survives the rules; supergroups / side projects included – any group node), and the sentence is on
              that group's page or names the group (text / detail / quote) other than in an appositive ("former X guitarist",
              "fellow X bandmate"), and the row's detail names no other work / project than
              that group → dropped. Sub-cases: songwriting, joined / formed, other.
  R-list      a sentence where one endpoint has ≥ --list-min (4) COLLABORATED_WITH partners: the rows whose detail names no specific
              work / show / tour (no quoted title in detail / quote, no capitalised name besides the sentence's entities) → list_hub (provenance +
              attrs list_hub, methods agent:step3:list_hub; excluded by build_graph F22 unless --include-list-hub).
  MEMBER_OF   year → attrs.tu_nam, year_end → attrs.den_nam (+ trang_thai da_roi when a leave year is stated); role / detail in attrs;
              recall_check kept (attrs + provenance).

Run: python3 intl/collab_collect.py [--out FILE] [--report MD] [--samples JSON] [--list-min 4] [--no-low] [--no-defn]
       [--no-member-not-node] [--no-tour] [--no-bandmates] [--no-list] [--merge-with STEP3_FILE --merged-out FILE] [--no-sim]
  --merge-with / --merged-out: writes one step-3 file = the given step-3 file + this round (build_graph reads ONE --step3-file).
"""
import argparse
import collections
import csv
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
L = ROOT / 'data' / 'intl' / 'loc'
RELS = ('COLLABORATED_WITH', 'MEMBER_OF')
GRAPH = ROOT / 'data' / 'clean' / 'intl_loc_core_final'

GENERIC = re.compile(r'^(?:list of|lists of)\b|^[a-z][a-z0-9 \-&\'/]*$')    # as cum_vun E8
QUOTED = re.compile(r'["“”«»]|\'\'|(?<![A-Za-z])\'(?=[A-Z0-9])|‘')
# 'remix' is NOT here: a featured verse on a remix (Ice Spice on Minaj's 'Princess Diana' remix) is a joint record (20-sample check 17/12:
# 9 / 10 detail-'remix of …' rows were true co-performances); only cover / sample / interpolation / tribute details
# cover / tribute are NOT here either: "collaborated with Rascal Flatts on a cover of 'Let It Go'", Haggard + Asleep at the Wheel on a
# Bob Wills tribute album are joint records (20-sample check 17/12). Only a sample / interpolation detail, and lowercase planning words
# outside a title ("Unfinished Business" is an album)
REMIX_ONLY = re.compile(r'^\W*(?:a |the |his |her |their |official )?(?:sampl\w+|interpolat\w+)\b')
PLANNED = re.compile(r'\b(?:planned|announced|unreleased|shelved|scrapped|unfinished|rumou?red|never released|was to|were to|abandoned)\b')
TITLE_Q = re.compile(r'"[^"]*"|“[^”]*”|\'[^\']*\'|‘[^’]*’')
FEAT = re.compile(r'(?i)featur|guest|duet')
TOUR = re.compile(r'(?i)\btour\w*|\bbacking (?:band|musician|group)|\blive (?:band|keyboard\w*|guitar\w*|drumm\w*|bass\w*|musician|member)'
                  r'|\b(?:stand|fill)-?in\b|\bsubstitut\w*|\bstood in\b|\bdeputi\w*|\bon the road\b|\bsupport(?:ing)? (?:act|slot|band)\b'
                  r'|\bopen(?:ed|ing)? (?:act|for)\b|\bbackup\b')
# --tour-sideman (off by default): also a sideman in a person's own band with no named work (Metheny in Burton's band, Parker in Hines's
# band) – the prompt's sideman clause counts these as COLLABORATED_WITH, so they are only counted
SIDEMAN = re.compile(r"(?i)\bsideman\b|\bin (?:his|her|their|\w+'s) (?:\w+ )?(?:band|quartet|quintet|trio|sextet|orchestra|group)\b")
JOINT = re.compile(r'(?i)\b(?:albums?|singles?|songs?|record(?:ed|ing|ings)?|eps?|duets?|featur\w*|co-?wr\w*|wrote|tracks?|lp|sessions?|'
                   r'soundtrack|tv|television|special|concerts?|appear\w*|collaborat\w*|on[- ]stage|jam\w*)\b')
WRITE = re.compile(r'(?i)writ|wrote|compos|songwrit|lyric|co-?wr')
JOIN = re.compile(r'(?i)join|recruit|replac|member|line-?up|form(?:ed|ing)|found|reunit|bandmate|enlist|hired|band\b|group\b')
STOP_CAP = {'The', 'A', 'An', 'His', 'Her', 'Their', 'He', 'She', 'They', 'On', 'In', 'At', 'Of', 'And', 'With', 'For', 'As', 'By',
            'Live', 'Guest', 'Featured', 'Featuring', 'Duet', 'Co', 'Joint', 'Performed', 'Played', 'Sang', 'Recorded', 'Sideman',
            'Collaboration', 'Collaborations', 'Collaborated', 'Album', 'Song', 'Songs', 'Single', 'Tour', 'Various', 'Several', 'Some',
            'Many', 'Session', 'Backing', 'Vocals', 'Guitar', 'Piano', 'Drums', 'Bass', 'European', 'American', 'British', 'English',
            'US', 'UK', 'North', 'World', 'Christmas', 'TV', 'I', 'II', 'Jr', 'Sr', 'Mr', 'Dr', 'St'}


def bare(nm):
    return re.sub(r'\s*\(.*\)$', '', nm or '').strip()


def name_forms(nm):
    b = bare(nm)
    out = {b} if b else set()
    if b.startswith('The '):
        out.add(b[4:])
    w = b.split()
    if len(w) >= 2 and len(w[-1]) >= 4:
        out.add(w[-1])
    return out


def strip_names(t, names):
    for n in sorted({f for nm in names for f in name_forms(nm)}, key=len, reverse=True):
        t = re.sub(r'(?<!\w)' + re.escape(n) + r"(?:'s)?(?!\w)", ' ', t)
    return t


def names_work(detail, names):
    """detail names a specific work / show / tour: a quoted title, or a capitalised word that is not an entity of the sentence"""
    d = detail or ''
    if QUOTED.search(d):
        return True
    if re.search(r"\b(?:on|album|EP|single|song|mixtape|compilation)\s+(?:the\s+)?[A-Z0-9][\w&.:-]*(?!['’]s)\b", d):
        return True   # "guests on 2001", "album Slash", "tracks on Collaborations" – a title may equal a name / a year / a stop word
    d = strip_names(d, names)
    caps = [w for w in re.findall(r"(?<![\w'])[A-Z0-9][\w'&.:-]*", d) if w.strip('.:') not in STOP_CAP and not re.fullmatch(r'\d{1,3}', w)]
    caps = [w for w in caps if not re.fullmatch(r'(?:19|20)\d\ds?', w)]
    return bool(caps)


def names_in(text, nm):
    return any(re.search(r'(?<!\w)' + re.escape(f) + r'(?!\w)', text or '') for f in ({bare(nm)} | ({bare(nm)[4:]} if bare(nm).startswith('The ') else set())) if f)


# recall round 2 (18/12): --batch-dir / --results-dir / --batch-glob read another round with the same layout (default: the collab round)
BATCH_DIR, RESULT_DIR, BATCH_GLOB = L / 'step3_batches_collab', L / 'step3_results_collab', 'lo_c*.json'


def load_round(n):
    items, rows, status = {}, [], {}
    for lf in sorted(BATCH_DIR.glob(BATCH_GLOB), key=lambda p: (re.sub(r'\d', '', p.stem), int(re.sub(r'\D', '', p.stem) or 0))):
        bid = lf.stem[3:]
        kf = RESULT_DIR / f'kq_{bid}.json'
        if not kf.exists():
            status[bid] = 'chua_co_kq'; continue
        B = json.load(open(lf, encoding='utf-8'))
        try:
            K = json.load(open(kf, encoding='utf-8'))
        except ValueError:
            status[bid] = 'kq_hong_json'; continue
        flat = [(r, p) for r in B for p in r['pairs']]
        if len(flat) != len(K) or any((r['sid'], p['a'], p['b']) != (k.get('sid'), k.get('a'), k.get('b')) for (r, p), k in zip(flat, K)):
            status[bid] = 'kq_lech_lo'; continue
        status[bid] = 'ok'
        for (r, p), k in zip(flat, K):
            rows.append({'lo': bid, 'item': r, 'pair': p, 'k': k})
    n['lo_ok'] = sum(v == 'ok' for v in status.values())
    for v in status.values():
        if v != 'ok':
            n['lo_' + v] += 1
    return rows, status


def graph_membership():
    mem = collections.defaultdict(set)
    hop, tv = set(), set()
    for l in open(GRAPH / 'edges_intl_loc_core_final.jsonl', encoding='utf-8'):
        e = json.loads(l)
        s, d = e['src'].replace('en:', ''), e['dst'].replace('en:', '')
        if e['rel'] in ('THANH_VIEN', 'TACH_NHOM_SOLO'):
            mem[s].add(d)
        if e['rel'] == 'THANH_VIEN':
            tv.add((s, d))
        if e['rel'] == 'HOP_TAC':
            hop.add(frozenset((s, d)))
    return mem, hop, tv


def normalise(rows, a, n, ename, etype):
    out = []
    for x in rows:
        k, p, it = x['k'], x['pair'], x['item']
        n['cap'] += 1
        rel = k.get('rel')
        if rel not in RELS:
            n['none_or_other:' + str(rel)] += 1; continue
        if rel not in (it.get('prompt_rels') or RELS):
            n['gate_ngoai_prompt_rels'] += 1; continue
        n[f'ra:{rel}:{k.get("confidence")}'] += 1
        pair = {p['a'], p['b']}
        src, dst = k.get('src'), k.get('dst')
        if {src, dst} != pair:
            src, dst = p['a'], p['b']; n['sua_src_dst_theo_cap'] += 1
        if src == dst:
            n['bo_tu_vong'] += 1; continue
        typ = {p['a']: p['type_a'], p['b']: p['type_b']}
        if rel == 'COLLABORATED_WITH':
            src, dst = min(src, dst), max(src, dst)
        else:
            if typ[src] == 'GROUP' and typ[dst] == 'ARTIST':
                src, dst = dst, src; n['member_of_dao_chieu'] += 1
            if not (typ[src] == 'ARTIST' and typ[dst] == 'GROUP'):
                n['member_of_bo_sai_loai:' + typ[src] + '-' + typ[dst]] += 1; continue
        r = {'lo': x['lo'], 'item': it, 'pair': p, 'k': k, 'rel': rel, 'src': src, 'dst': dst, 'conf': k.get('confidence'),
             'rule': None, 'list_hub': False, 'typ': typ}
        out.append(r)
    return out


def apply_rules(R, a, n, mem_graph, ename):
    sent_names = collections.defaultdict(set)   # names of every entity of the sentence (all its items / pairs)
    for r in R:
        it = r['item']
        for p in it['pairs']:
            sent_names[(it['page'], it['sid'])] |= {p['name_a'], p['name_b']}
    live = lambda r: r['rule'] is None
    # R-low
    for r in R:
        if r['conf'] == 'low':
            r['rule'] = 'R-low' if a.low else None
            n['R-low' if a.low else 'R-low_tat_giu'] += 1
    # R-defn
    for r in filter(live, R):
        d = r['k'].get('detail') or ''
        d = TITLE_Q.sub(' ', d)
        if (REMIX_ONLY.search(d) and not FEAT.search(d)) or PLANNED.search(d):
            n['R-defn' + ('' if a.defn else '_tat')] += 1
            n['R-defn:' + ('sample_interpolation' if REMIX_ONLY.search(d) and not FEAT.search(d) else 'planned')] += 1
            if a.defn:
                r['rule'] = 'R-defn'
    # R-member-not-node
    for r in filter(live, R):
        if r['rel'] == 'MEMBER_OF':
            g = bare(ename.get(r['dst']) or (r['pair']['name_a'] if r['pair']['a'] == r['dst'] else r['pair']['name_b']))
            if GENERIC.search(g):
                n['R-member-not-node' + ('' if a.member_not_node else '_tat')] += 1
                if a.member_not_node:
                    r['rule'] = 'R-member-not-node'
    # R-tour
    for r in filter(live, R):
        if r['rel'] != 'COLLABORATED_WITH':
            continue
        d, role = r['k'].get('detail') or '', r['k'].get('role') or ''
        q = r['k'].get('quote') or ''
        nm = sent_names[(r['item']['page'], r['item']['sid'])]
        named_event = QUOTED.search(q) or re.search(r"[A-Z][\w'&.-]*(?:\s+[A-Z0-9][\w'&.-]*)*\s+(?:Tour|Tours|Festival|Party|Show|Concert|Awards|Circus|Live|Revue)\b", q)
        if (TOUR.search(d) or TOUR.search(role) or (not d and TOUR.search(q))) and not JOINT.search(d + ' ' + role) and not names_work(d, nm) \
                and not named_event:
            n['R-tour' + ('' if a.tour else '_tat')] += 1
            if a.tour:
                r['rule'] = 'R-tour'
        elif SIDEMAN.search(d) and not JOINT.search(d + ' ' + role) and not names_work(d, nm):
            n['R-tour_sideman' + ('' if a.tour_sideman else '_chi_dem')] += 1
            if a.tour_sideman:
                r['rule'] = 'R-tour'
    # membership: graph + this round's surviving MEMBER_OF
    mem = collections.defaultdict(set, {k: set(v) for k, v in mem_graph.items()})
    for r in filter(live, R):
        if r['rel'] == 'MEMBER_OF':
            mem[r['src']].add(r['dst'])
    # R-bandmates
    for r in filter(live, R):
        if r['rel'] != 'COLLABORATED_WITH' or r['typ'][r['src']] != 'ARTIST' or r['typ'][r['dst']] != 'ARTIST':
            continue
        shared = mem.get(r['src'], set()) & mem.get(r['dst'], set())
        if not shared:
            continue
        it, k = r['item'], r['k']
        blob = ' '.join([it.get('text') or '', k.get('detail') or '', k.get('quote') or ''])
        # a group named only in an appositive ("Former Iron Maiden guitarist Adrian Smith … Dickinson's solo outfit", "fellow Kyuss
        # bandmate") does not make the sentence about that group
        def about(g):
            if g == it['page']:
                return True
            fs = [f for f in name_forms(ename.get(g, '')) if f and f != (bare(ename.get(g, '')).split() or [''])[-1]] or [bare(ename.get(g, ''))]
            occ = [m for f in fs for m in re.finditer(r'(?<!\w)' + re.escape(f) + r'(?!\w)', blob)]
            appos = lambda m: re.search(r"(?i)(?:former|ex-|fellow|formerly of|of|from)\s+(?:the\s+)?$", blob[max(0, m.start() - 20):m.start()]) or \
                re.match(r"(?i)['’]?s?\s+(?:former\s+)?(?:bandmates?|members?|guitarist|drummer|singer|vocalist|bassist|keyboardist|frontman|"
                         r"lead singer|co-founder)\b", blob[m.end():m.end() + 30])
            return bool(occ) and not all(appos(m) for m in occ)
        hit = [g for g in shared if about(g)]
        if not hit and any(g == it['page'] or names_in(blob, ename.get(g, '')) for g in shared):
            n['R-bandmates_nhom_chi_la_dong_vi'] += 1; continue
        if not hit:
            n['R-bandmates_cung_nhom_nhung_cau_khong_ve_nhom'] += 1; continue
        # the row names ANOTHER work / project than the shared group ("vocals on 'The Last Train'" by former Kyuss bandmates,
        # "band Headshells" formed by ex-Tears for Fears members, "played on Skull Ring") → a joint work outside the group: kept
        if names_work(k.get('detail'), sent_names[(it['page'], it['sid'])] | {ename.get(g, '') for g in shared}):
            n['R-bandmates_giu_tac_pham_khac_nhom'] += 1; continue
        dq = (k.get('detail') or '') + ' ' + (k.get('quote') or '')
        sub = 'songwriting' if WRITE.search(k.get('detail') or '') else 'joined_formed' if JOIN.search(dq) else 'other'
        r['bandmate_group'] = hit[0]
        n['R-bandmates' + ('' if a.bandmates else '_tat')] += 1
        n['R-bandmates:' + sub] += 1
        if a.bandmates:
            r['rule'] = 'R-bandmates'
    # R-list (on survivors)
    by_s = collections.defaultdict(lambda: collections.defaultdict(set))
    for r in filter(live, R):
        if r['rel'] == 'COLLABORATED_WITH':
            s = by_s[(r['item']['page'], r['item']['sid'])]
            s[r['src']].add(r['dst']); s[r['dst']].add(r['src'])
    for r in filter(live, R):
        if r['rel'] != 'COLLABORATED_WITH':
            continue
        key = (r['item']['page'], r['item']['sid'])
        s = by_s[key]
        hub = max(len(s[r['src']]), len(s[r['dst']]))
        # (tried 17/12 and dropped: "a quote naming only this partner = pair singled out" – readers quote one list item, 15 / 15
        # sampled exemptions were list rows. Known misses of R-list: a singled-out pair inside a hub sentence, 2 / 20.)
        q = r['k'].get('quote') or ''
        if hub >= a.list_min and not names_work(r['k'].get('detail'), sent_names[key]) and not QUOTED.search(q):
            n['R-list' + ('' if a.list else '_tat')] += 1
            r['list_cand'] = True
            if a.list:
                r['list_hub'] = True
    n['R-list_cau'] = len({(r['item']['page'], r['item']['sid']) for r in R if r.get('list_cand')})


def yr(v):
    m = re.match(r'^\s*((?:1[89]|20)\d\d)', str(v)) if v is not None else None
    return int(m.group(1)) if m else None


def build_edges(R, n):
    edges, seen = [], {}
    for r in R:
        if r['rule']:
            continue
        k, it = r['k'], r['item']
        key = (r['src'], r['rel'], r['dst'])
        prov = {'page': it.get('page'), 'sid': it['sid'], 'text': it.get('text'), 'lo': r['lo'], 'quote': k.get('quote'),
                'confidence': k.get('confidence')}
        if r['list_hub']:
            prov['list_hub'] = True
        if r['pair'].get('recall_check'):
            prov['recall_check'] = r['pair']['recall_check']
        for f in ('detail', 'role'):
            if k.get(f):
                prov[f] = k[f]
        y, ye = yr(k.get('year')), yr(k.get('year_end'))
        if key in seen:
            e = edges[seen[key]]
            if (prov['page'], prov['text']) not in {(p['page'], p['text']) for p in e['provenance']}:
                e['provenance'].append(prov)
            else:
                n['trung_cau_cung_canh'] += 1
            A = e['attrs']
            if not r['list_hub'] and A.get('list_hub'):   # a non-hub sentence makes the edge a normal one
                A.pop('list_hub'); e['methods'] = ['agent:step3']
                A.update({'quote': k.get('quote'), 'detail': k.get('detail'), 'confidence': k.get('confidence')})
            if A.get('confidence') == 'medium' and k.get('confidence') == 'high' and not r['list_hub']:
                A['confidence'] = 'high'
            for f in ('role',):
                if A.get(f) is None and k.get(f):
                    A[f] = k[f]
            if r['rel'] == 'MEMBER_OF':
                if y and (A.get('tu_nam') is None or y < A['tu_nam']):
                    A['tu_nam'] = y
                if ye and (A.get('den_nam') is None or ye > A['den_nam']):
                    A['den_nam'] = ye; A['trang_thai'] = 'da_roi'
            elif y and A.get('year') is None:
                A['year'] = y
            if r['pair'].get('recall_check'):
                A['recall_check'] = r['pair']['recall_check']
            continue
        A = {'quote': k.get('quote'), 'detail': k.get('detail'), 'year': y, 'confidence': k.get('confidence'), 'section': it.get('section'),
             'role': k.get('role'), 'vong': 'collab'}
        if r['rel'] == 'MEMBER_OF':
            A['tu_nam'], A['den_nam'] = y, ye
            if ye:
                A['trang_thai'] = 'da_roi'
        if r['list_hub']:
            A['list_hub'] = True
        if r['pair'].get('recall_check'):
            A['recall_check'] = r['pair']['recall_check']
        seen[key] = len(edges)
        edges.append({'src': r['src'], 'rel': r['rel'], 'dst': r['dst'], 'directed': r['rel'] != 'COLLABORATED_WITH',
                      'methods': ['agent:step3:list_hub' if r['list_hub'] else 'agent:step3'], 'attrs': A, 'provenance': [prov]})
    return edges


def agreement(n):
    out = {}
    for b in ('c20', 'c50'):
        f1, f2 = L / 'step3_results_collab' / f'kq_{b}.json', L / 'step3_results_collab' / f'kq_{b}_R2.json'
        if not (f1.exists() and f2.exists()):
            continue
        pos = lambda k: (k['rel'], ) if k.get('rel') in RELS and k.get('confidence') != 'low' else None
        A = {(k['sid'], k['a'], k['b']): k for k in json.load(open(f1, encoding='utf-8'))}
        B = {(k['sid'], k['a'], k['b']): k for k in json.load(open(f2, encoding='utf-8'))}
        keys = set(A) & set(B)
        both = sum(1 for x in keys if pos(A[x]) and pos(B[x]) and pos(A[x]) == pos(B[x]))
        rel_diff = sum(1 for x in keys if pos(A[x]) and pos(B[x]) and pos(A[x]) != pos(B[x]))
        only1 = [x for x in keys if pos(A[x]) and not pos(B[x])]
        only2 = [x for x in keys if pos(B[x]) and not pos(A[x])]
        n1, n2 = sum(1 for x in keys if pos(A[x])), sum(1 for x in keys if pos(B[x]))
        agree_all = sum(1 for x in keys if pos(A[x]) == pos(B[x]))
        out[b] = {'cap_chung': len(keys), 'chi_o_1': len(set(A) - set(B)), 'chi_o_2': len(set(B) - set(A)), 'duong_1': n1, 'duong_2': n2,
                  'ca_hai_duong_cung_rel': both, 'ca_hai_duong_khac_rel': rel_diff, 'chi_ban_chinh_duong': len(only1),
                  'chi_R2_duong': len(only2), 'dong_y_toan_bo': agree_all,
                  'positive_agreement': round(2 * both / (n1 + n2), 3) if n1 + n2 else None,
                  'vi_du_lech': [{'sid': x[0], 'a': x[1], 'b': x[2], 'chinh': [A[x]['rel'], A[x].get('confidence'), A[x].get('detail')],
                                  'R2': [B[x]['rel'], B[x].get('confidence'), B[x].get('detail') or B[x].get('note')]}
                                 for x in sorted(only1 + only2)[:12]]}
    return out


def simulate(edges, n, etype):
    """read-only: core_final's collaboration layer (cum_vun layer c) + the new edges → LCC / isolates / fragments by cum_vun structure"""
    import networkx as nx
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cum_vun as CV
    N = {r['node_id']: r for r in csv.DictReader(open(GRAPH / 'nodes_intl_loc_core_final.csv', encoding='utf-8'))}
    E = [e for e in map(json.loads, open(GRAPH / 'edges_intl_loc_core_final.jsonl', encoding='utf-8')) if e['src'] in N and e['dst'] in N and e['src'] != e['dst']]

    class D0:
        pass

    def stats(D):
        G = CV.layer_graph(D, CV.LAYERS['cong_tac'])
        rbn = collections.defaultdict(set)
        for e in D.E:
            rbn[e['src']].add(e['rel']); rbn[e['dst']].add(e['rel'])
        comps = sorted(nx.connected_components(G), key=len, reverse=True)
        st = collections.Counter(CV.structure(D, G, c, 'cong_tac', rbn) for c in comps[1:])
        iso = [next(iter(c)) for c in comps[1:] if len(c) == 1]
        return {'nut_nguoi_nhom': G.number_of_nodes(), 'canh_lop': G.number_of_edges(), 'tplt': len(comps), 'lcc': len(comps[0]),
                'lcc_ty_le': round(len(comps[0]) / G.number_of_nodes(), 4), 'co_lap': len(iso),
                'cum_nho_2plus': sum(1 for c in comps[1:] if len(c) > 1), 'nut_trong_cum_nho': sum(len(c) for c in comps[1:] if len(c) > 1),
                'cau_truc': dict(st.most_common())}, set(iso), comps

    D = D0(); D.N, D.E = N, E
    before, iso0, comps0 = stats(D)
    members = {(e['src'], e['dst']) for e in E if e['rel'] == 'THANH_VIEN'}
    have = {frozenset((e['src'], e['dst'])) for e in E if e['rel'] == 'HOP_TAC'} | {frozenset(m) for m in members}
    N2, E2, sim = dict(N), list(E), collections.Counter()
    for e in edges:
        if e['attrs'].get('list_hub'):
            continue
        s, d = 'en:' + e['src'], 'en:' + e['dst']
        for q, nid in ((e['src'], s), (e['dst'], d)):
            if nid not in N2:
                N2[nid] = {'node_id': nid, 'name': q, 'type': {'ARTIST': 'NGUOI', 'GROUP': 'NHOM_NHAC'}[etype[q]], 'qid': q}
                sim['nut_moi_tao'] += 1
        rel = 'HOP_TAC' if e['rel'] == 'COLLABORATED_WITH' else 'THANH_VIEN'
        if rel == 'THANH_VIEN':
            members.add((s, d))
        E2.append({'src': s, 'rel': rel, 'dst': d})
    E3 = []
    for e in E2:   # F2 as build_graph: HOP_TAC member ↔ own group
        if e['rel'] == 'HOP_TAC' and ((e['src'], e['dst']) in members or (e['dst'], e['src']) in members):
            sim['F2_bo_hop_tac'] += 1; continue
        E3.append(e)
    D2 = D0(); D2.N, D2.E = N2, E3
    after, iso1, comps1 = stats(D2)
    sim['co_lap_cu_duoc_noi'] = len(iso0 - iso1)
    old_core = {n for n in N if N[n].get('mo_rong') == '0'}
    sim['co_lap_cu_duoc_noi_trang_loi'] = len((iso0 - iso1) & old_core)
    giant1 = comps1[0]
    sim['nut_cu_ngoai_lcc_vao_lcc'] = len((set(N) - comps0[0]) & giant1)
    return {'truoc': before, 'sau': after, 'them': dict(sim)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(L / 'step3_edges_collab.jsonl'))
    ap.add_argument('--batch-dir', help='recall round 2: batch dir (default data/intl/loc/step3_batches_collab)')
    ap.add_argument('--results-dir', help='recall round 2: result dir (default data/intl/loc/step3_results_collab)')
    ap.add_argument('--batch-glob', help='recall round 2: batch file glob (default lo_c*.json)')
    ap.add_argument('--report', default=str(ROOT / 'reports' / 'intl' / 'verify' / 'collab_collect_stats.json'))
    ap.add_argument('--samples', default=str(ROOT / 'reports' / 'intl' / 'verify' / 'collab_collect_samples.json'))
    ap.add_argument('--list-min', type=int, default=4)
    ap.add_argument('--seed', type=int, default=20261217)
    for r in ('low', 'defn', 'member-not-node', 'tour', 'bandmates', 'list'):
        ap.add_argument('--no-' + r, action='store_true')
    ap.add_argument('--tour-sideman', action='store_true', help='R-tour also drops a sideman in a person\'s band without a named work')
    ap.add_argument('--merge-with')
    ap.add_argument('--merged-out')
    ap.add_argument('--no-sim', action='store_true')
    a = ap.parse_args()
    global BATCH_DIR, RESULT_DIR, BATCH_GLOB
    BATCH_DIR = Path(a.batch_dir) if a.batch_dir else BATCH_DIR
    RESULT_DIR = Path(a.results_dir) if a.results_dir else RESULT_DIR
    BATCH_GLOB = a.batch_glob or BATCH_GLOB
    for r in ('low', 'defn', 'member_not_node', 'tour', 'bandmates', 'list'):
        setattr(a, r, not getattr(a, 'no_' + r))
    n = collections.Counter()
    ents = [json.loads(l) for l in open(L / 'corpus_core_v1' / 'entities.jsonl', encoding='utf-8')]
    ename = {e['qid']: e['name'] for e in ents}
    rows, status = load_round(n)
    etype = {}
    for x in rows:
        p = x['pair']
        etype[p['a']], etype[p['b']] = p['type_a'], p['type_b']
        ename.setdefault(p['a'], p['name_a']); ename.setdefault(p['b'], p['name_b'])
    mem_graph, hop, tv = graph_membership()
    R = normalise(rows, a, n, ename, etype)
    apply_rules(R, a, n, mem_graph, ename)
    edges = build_edges(R, n)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, 'w', encoding='utf-8') as fo:
        for e in edges:
            fo.write(json.dumps(e, ensure_ascii=False) + '\n')
    # recall_check
    rc = [x for x in rows if x['pair'].get('recall_check')]
    want = {'HOP_TAC': 'COLLABORATED_WITH', 'THANH_VIEN': 'MEMBER_OF'}
    rc_found = sum(1 for x in rc if x['k'].get('rel') in {want.get(h, h) for h in x['pair']['recall_check']} and x['k'].get('confidence') != 'low')
    rc_kept = sum(1 for r in R if r['pair'].get('recall_check') and not r['rule'] and not r['list_hub'])
    # per rel / confidence, new vs graph
    S = {'lo': dict(collections.Counter(status.values())), 'lo_chua_ok': sorted(k for k, v in status.items() if v != 'ok'),
         'dem': dict(sorted(n.items())), 'canh': dict(collections.Counter(e['rel'] for e in edges)),
         'canh_theo_conf': dict(collections.Counter(f"{e['rel']}:{e['attrs']['confidence']}:{'list_hub' if e['attrs'].get('list_hub') else 'thuong'}" for e in edges)),
         'hang_song_sot': dict(collections.Counter(f"{r['rel']}:{r['conf']}" for r in R if not r['rule'] and not r['list_hub'])),
         'recall_check': {'tong': len(rc), 'doc_ra_dung_rel': rc_found, 'ty_le': round(rc_found / len(rc), 3) if rc else None,
                          'con_sau_luat': rc_kept}}
    nonhub = [e for e in edges if not e['attrs'].get('list_hub')]
    S['moi_so_voi_core_final'] = {
        'HOP_TAC_moi': sum(1 for e in nonhub if e['rel'] == 'COLLABORATED_WITH' and frozenset((e['src'], e['dst'])) not in hop),
        'HOP_TAC_da_co': sum(1 for e in nonhub if e['rel'] == 'COLLABORATED_WITH' and frozenset((e['src'], e['dst'])) in hop),
        'HOP_TAC_moi_nhung_la_thanh_vien_F2': sum(1 for e in nonhub if e['rel'] == 'COLLABORATED_WITH' and frozenset((e['src'], e['dst'])) not in hop
                                                  and ((e['src'], e['dst']) in tv or (e['dst'], e['src']) in tv)),
        'THANH_VIEN_moi': sum(1 for e in nonhub if e['rel'] == 'MEMBER_OF' and (e['src'], e['dst']) not in tv),
        'THANH_VIEN_da_co': sum(1 for e in nonhub if e['rel'] == 'MEMBER_OF' and (e['src'], e['dst']) in tv),
        'THANH_VIEN_co_tu_nam': sum(1 for e in nonhub if e['rel'] == 'MEMBER_OF' and e['attrs'].get('tu_nam')),
        'THANH_VIEN_co_den_nam': sum(1 for e in nonhub if e['rel'] == 'MEMBER_OF' and e['attrs'].get('den_nam')),
        'list_hub_canh': sum(1 for e in edges if e['attrs'].get('list_hub'))}
    S['dong_thuan_R2'] = agreement(n)
    if a.merge_with and a.merged_out:
        base = [l for l in open(a.merge_with, encoding='utf-8') if l.strip()]
        with open(a.merged_out, 'w', encoding='utf-8') as fo:
            fo.writelines(x if x.endswith('\n') else x + '\n' for x in base)
            for e in edges:
                fo.write(json.dumps(e, ensure_ascii=False) + '\n')
        S['gop'] = {'base': a.merge_with, 'base_dong': len(base), 'them': len(edges), 'out': a.merged_out}
    if not a.no_sim:
        S['mo_phong_cum_vun'] = simulate(edges, n, etype)
    # samples for hand reading (fixed seed)
    rng = random.Random(a.seed)
    view = lambda r: {'lo': r['lo'], 'sid': r['item']['sid'], 'page': ename.get(r['item']['page']), 'rel': r['rel'],
                      'src': ename.get(r['src']), 'dst': ename.get(r['dst']), 'conf': r['conf'], 'detail': r['k'].get('detail'),
                      'role': r['k'].get('role'), 'year': r['k'].get('year'), 'year_end': r['k'].get('year_end'), 'text': r['item'].get('text'),
                      'rule': r['rule'], 'bandmate_group': ename.get(r.get('bandmate_group'))}
    pick = lambda xs, k: [view(r) for r in rng.sample(xs, min(k, len(xs)))]
    samples = {'R-list': pick([r for r in R if r['list_hub']], 20),
               'CW_song_sot': pick([r for r in R if not r['rule'] and not r['list_hub'] and r['rel'] == 'COLLABORATED_WITH'], 20),
               'MO_song_sot': pick([r for r in R if not r['rule'] and r['rel'] == 'MEMBER_OF'], 20),
               'R-bandmates': pick([r for r in R if r['rule'] == 'R-bandmates'], 10),
               'R-tour': pick([r for r in R if r['rule'] == 'R-tour'], 10),
               'R-defn': pick([r for r in R if r['rule'] == 'R-defn'], 10),
               'R-member-not-node': pick([r for r in R if r['rule'] == 'R-member-not-node'], 10)}
    Path(a.samples).write_text(json.dumps(samples, ensure_ascii=False, indent=1), encoding='utf-8')
    Path(a.report).write_text(json.dumps(S, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in S.items() if k != 'dong_thuan_R2'}, ensure_ascii=False, indent=1))
    print(json.dumps({b: {k: v for k, v in x.items() if k != 'vi_du_lech'} for b, x in S['dong_thuan_R2'].items()}, ensure_ascii=False))


if __name__ == '__main__':
    main()
