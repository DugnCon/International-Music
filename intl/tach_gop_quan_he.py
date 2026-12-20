"""Split / merge experiment for the relation types and entities of one data/clean/<version> graph (user rule 17/12: merge what has the
same meaning, split what does not; judge clusterings by Leiden + Louvain AND semantic coherence, never by the highest Q alone).

READ-ONLY on graph data: reads data/clean/<ver>/, data/intl/enwiki_intl.sqlite (Wikidata claims / labels, mode=ro), the version's corpus
infobox.jsonl; writes variant edge lists only to --tmp, the report to reports/intl/verify/tach_gop_quan_he[_<ver>].md, a json to
reports/intl/runs/ and (unless --no-runs) one row per variant to reports/intl/RUNS.md. Imports from eval_run only leiden-free helpers
(ROOT, load_small_world) – it never edits eval_run / build_graph.

Part 1  overlap of every pair of relations (11 → 55 pairs): node pairs carrying both (same / reverse direction), Jaccard over unordered
        endpoint pairs, overlap coefficient, Jaccard of endpoint-type signatures and of participating nodes; direction conflicts inside a
        relation; logical implications / contradictions; evidence quotes of sampled overlapping pairs (+ intl/truy_nguyen.py lineage with
        --truy N).
Part 2  variants (relation merges change the simple undirected graph only through layer membership, so every layer is measured both
        unweighted and weighted by the number of distinct relation types on a pair – that weight is what a merge changes):
          V1  hien_tai              current graph
          V2  gop_thanh_vien        TACH_NHOM_SOLO → THANH_VIEN (status attribute "roi_solo")
          V3  gop_hang              LAP_HANG → TRUC_THUOC (role attribute "lap")
          V4  gop_sang_tao          SANG_TAC + SAN_XUAT_CHO + HOP_TAC → CONG_TAC_SANG_TAO
          V5a thanh_vien_vao_nhom   each member contracted into its (largest) group
          V5b nhom_vao_thanh_vien   each group dissolved: its edges copied to every member (membership edges dropped)
          V6  gop_hang_me_con       child label → root parent label (Wikidata description "subsidiary / imprint / division of, owned by X")
          V7  tach_anh_huong        TRUYEN_CAM_HUNG out of the people layer (people layer = collaboration layer; influence measured apart)
          V8  bo_nguoi_than         NGUOI_THAN out of the collaboration layer (family is not collaboration)
          V9  chi_sang_tao          collaboration layer without membership (THANH_VIEN, TACH_NHOM_SOLO): creative work only
          V10 ket_hop               V2 + V3 + V6 + V8 (the merges / splits the meaning analysis supports)
        layers (as eval_run): nguoi_nguoi (all person–person), cong_tac (main: social relations), anh_huong (TRUYEN_CAM_HUNG), hang
        (people + labels through TRUC_THUOC / LAP_HANG / TRANH_CHAP_HANG). Per layer: Leiden + Louvain Q over --seeds seeds (mean, std),
        communities, sizes, tiny communities; semantic purity (genre family, decade born/formed, decade active, country) against a
        label-shuffle baseline, NMI / AMI vs genre family; σ, σ degree-preserving, ω (definitions of analysis/sna_v17.small_world, --rep;
        engine --sw-engine igraph = intl/sw_fast.py, nx = the original code); components.

Run: python3 intl/tach_gop_quan_he.py --version intl_loc_s123h2_dry [--seeds 10] [--rep 3] [--truy 12] [--no-runs] [--only V1,V2]
"""
import argparse
import collections
import contextlib
import csv
import datetime as dt
import hashlib
import io
import json
import os
import random
import re
import sqlite3
import statistics as st
import sys
import zlib  # noqa: F401  (truy_nguyen needs it at import)
from itertools import combinations
from pathlib import Path

import networkx as nx

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_run import ROOT, load_small_world  # noqa: E402

SW_ENGINE_DEFAULT = 'igraph'   # --sw-engine: 'igraph' = intl/sw_fast.small_world_fast, 'nx' = analysis/sna_v17.small_world

REP = ROOT / 'reports' / 'intl'
TMP_DEFAULT = Path(__file__).resolve().parents[1] / 'tmp' / 'tach_gop'
PEOPLE = {'NGUOI', 'NHOM_NHAC'}
RELS = ('TRUYEN_CAM_HUNG', 'SAN_XUAT_CHO', 'SANG_TAC', 'HOP_TAC', 'THANH_VIEN', 'TACH_NHOM_SOLO', 'TRANH_CHAP_HANG', 'LAP_HANG',
        'TRUC_THUOC', 'NGUOI_THAN', 'THUOC_DONG_NHAC')
UNDIRECTED = {'HOP_TAC', 'NGUOI_THAN'}
SOCIAL = {'THANH_VIEN', 'SAN_XUAT_CHO', 'SANG_TAC', 'HOP_TAC', 'NGUOI_THAN', 'TACH_NHOM_SOLO', 'CONG_TAC_SANG_TAO'}
INFL = {'TRUYEN_CAM_HUNG'}
LABEL_RELS = {'TRUC_THUOC', 'LAP_HANG', 'TRANH_CHAP_HANG'}
CREATIVE = {'SAN_XUAT_CHO', 'SANG_TAC', 'HOP_TAC', 'CONG_TAC_SANG_TAO'}
MEMBER = {'THANH_VIEN', 'TACH_NHOM_SOLO'}
TINY = 3          # community / component size counted as "tiny" (< TINY)
PUR_MIN = 5       # purity is averaged over communities with ≥ PUR_MIN labelled nodes (smaller ones are trivially pure)

# coarse genre families: first matching rule wins (order matters: metal before rock, hip hop before pop …) – one general table, no
# per-artist rule
FAMILY = [
    ('hip hop', r'hip.?hop|\brap\b|rapping|trap|grime|drill|boom bap|crunk|gangsta|horrorcore'),
    ('metal', r'metal|grindcore|deathcore|djent|thrash|doom|sludge|nu-metal'),
    ('electronic', r'electro|house|techno|trance|\bedm\b|dubstep|drum and bass|jungle|ambient|idm|big beat|breakbeat|garage|'
                   r'electronica|eurodance|hi-nrg|industrial|downtempo|trip hop|chiptune|hardstyle|synthwave'),
    ('r&b/soul', r'r&b|rhythm and blues|soul|funk|disco|gospel|motown|new jack|doo-wop|quiet storm|neo soul'),
    ('latin', r'latin|reggaeton|salsa|bachata|cumbia|bossa|samba|flamenco|tango|ranchera|mariachi|banda|regional mexican|'
              r'merengue|norteño|norteno|vallenato|mpb|sertanejo|tropical'),
    ('reggae', r'reggae|\bska\b|dancehall|\bdub\b|rocksteady|calypso|soca|afrobeat'),
    ('jazz/blues', r'jazz|blues|swing|bebop|big band|boogie|ragtime|dixieland'),
    ('country/folk', r'country|folk|bluegrass|americana|honky|singer-songwriter|western|celtic|cajun|zydeco'),
    ('classical', r'classical|opera|baroque|orchestral|soundtrack|film score|chamber|symphon|contemporary classical|musical theatre|'
                  r'show tune|cabaret|easy listening|traditional pop|vocal'),
    ('rock', r'rock|punk|grunge|\bemo\b|indie|alternative|shoegaze|new wave|post-punk|britpop|psychedel|garage|surf|beat music|'
             r'skiffle|noise|krautrock|madchester|power pop'),
    ('pop', r'pop|teen|bubblegum|idol|schlager|chanson|europop|ballad|adult contemporary'),
]
FAMILY = [(f, re.compile(p, re.I)) for f, p in FAMILY]


def genre_family(name):
    for f, rx in FAMILY:
        if rx.search(name):
            return f
    return 'khac'


# ------------------------------------------------------------------ loading
def jl(p):
    out = []
    with open(p, encoding='utf-8') as f:
        for l in f:
            l = l.strip()
            if l:
                try:
                    out.append(json.loads(l))
                except json.JSONDecodeError:
                    pass
    return out


def load(ver):
    d = ROOT / 'data' / 'clean' / ver
    N = {r['node_id']: r for r in csv.DictReader(open(d / f'nodes_{ver}.csv', encoding='utf-8'))}
    E = [e for e in jl(d / f'edges_{ver}.jsonl') if e['src'] in N and e['dst'] in N and e['src'] != e['dst']]
    inputs = {}
    if (d / f'inputs_{ver}.json').exists():
        inputs = json.loads((d / f'inputs_{ver}.json').read_text(encoding='utf-8'))
    return N, E, inputs


def claim_vals(v):
    """values of one claim list in either format (enwiki_intl.claims: [{'v': …}], expand cache: [id | {time…}])"""
    out = []
    for x in v or []:
        x = x.get('v', x) if isinstance(x, dict) and 'v' in x else x
        if isinstance(x, dict):
            out.append(x.get('id') or x.get('time'))
        else:
            out.append(x)
    return [x for x in out if x]


def year_of(vals):
    for t in vals:
        m = re.match(r'[+-]?(\d{3,4})-', str(t))
        if m:
            y = int(m.group(1))
            if 1000 < y < 2100:
                return y
    return None


def active_span(txt):
    """infobox years_active → (start year, end year | None). Years and decades in text order: '1950s' = 1950, 'Mid-1970s' = 1970,
    a run of 8 digits '19582014' (en-dash lost in the dump) = 1958, 2014; start = the first, end = the last ('present' / a single
    year → end None or that year). Only 1800–2099."""
    ys = []
    for d in re.findall(r'(?<!\d)(\d{4}|\d{8})(?!\d)', str(txt or '')):
        for y in ((d,) if len(d) == 4 else (d[:4], d[4:])):
            if re.fullmatch(r'1[89]\d\d|20\d\d', y):
                ys.append(int(y))
    if not ys:
        return None, None
    end = None if re.search(r'(?i)present\W*$', str(txt)) else ys[-1]
    return ys[0], end


def node_meta(N, E, inputs):
    """{node_id: {'genre': family, 'dec_sinh': decade born / formed, 'dec_hd': decade active, 'nuoc': country label}} for PEOPLE.
    Sources: THUOC_DONG_NHAC edges of the graph (genre), Wikidata claims of enwiki_intl.sqlite / expand cache (P569 born, P571 formed,
    P27 citizenship, P495 country of origin), the version's corpus infobox years_active (first year / decade = active start, see
    active_span; TG_DECADE_YEAR=0 = the old first-\\b-year rule)."""
    D = ROOT / 'data' / 'intl'
    con = sqlite3.connect(f"file:{D / 'enwiki_intl.sqlite'}?mode=ro", uri=True)
    claims = {q: json.loads(j) for q, j in con.execute('select qid, json from claims')}
    labels = {q: l for q, l in con.execute('select qid, label from labels')}
    cache = D / 'expand' / 'cache.sqlite'
    cc = sqlite3.connect(f'file:{cache}?mode=ro', uri=True) if cache.exists() else None
    ib_path = None
    sp = (inputs.get('files') or {}).get('corpus_sentences', {}).get('path')
    if sp and (Path(sp).parent / 'infobox.jsonl').exists():
        ib_path = Path(sp).parent / 'infobox.jsonl'
    elif (D / 'loc' / 'corpus' / 'infobox.jsonl').exists():
        ib_path = D / 'loc' / 'corpus' / 'infobox.jsonl'
    active = {}
    if ib_path:
        for r in jl(ib_path):
            ya = r.get('years_active')
            txt = ya.get('text') if isinstance(ya, dict) else ya
            # "1950s–2015": a decade counts as its first year (the old \b…\b skipped "1950s" and took 2015, which made 34 / 51
            # influence edges look reversed by ≥ 30 years: Ginger Baker, Ornette Coleman, John Lee Hooker); TG_DECADE_YEAR=0 = old
            if os.environ.get('TG_DECADE_YEAR', '1') != '0':
                y0, _y1 = active_span(txt)
                if y0:
                    active[r['qid']] = y0
            else:
                m = re.search(r'\b(1[89]\d\d|20\d\d)\b', str(txt or ''))
                if m:
                    active[r['qid']] = int(m.group(1))
    gen = collections.defaultdict(list)
    for e in E:
        if e['rel'] == 'THUOC_DONG_NHAC':
            gen[e['src']].append(N[e['dst']]['name'] or e['dst'][6:])
    meta = {}
    for nid, r in N.items():
        if r['type'] not in PEOPLE:
            continue
        q = r.get('qid') or ''
        cl = claims.get(q)
        if cl is None and cc is not None and q:
            row = cc.execute('select json from ent where qid=?', (q,)).fetchone()
            cl = json.loads(row[0]).get('claims', {}) if row else None
        cl = cl or {}
        born = year_of(claim_vals(cl.get('P569')))
        formed = year_of(claim_vals(cl.get('P571')))
        base = born if r['type'] == 'NGUOI' else (formed or born)
        act = active.get(q) or (born + 20 if r['type'] == 'NGUOI' and born else formed)
        cs = claim_vals(cl.get('P495')) + claim_vals(cl.get('P27')) if r['type'] == 'NHOM_NHAC' else \
            claim_vals(cl.get('P27')) + claim_vals(cl.get('P495'))
        fams = collections.Counter()
        for i, g in enumerate(gen.get(nid, [])):
            fams[genre_family(g)] += 1.5 if i == 0 else 1.0
        fams.pop('khac', None)
        meta[nid] = {'genre': fams.most_common(1)[0][0] if fams else None,
                     'dec_sinh': base // 10 * 10 if base else None,
                     'dec_hd': act // 10 * 10 if act else None,
                     'nuoc': labels.get(cs[0], cs[0]) if cs else None}
    return meta


# ------------------------------------------------------------------ part 1: overlap
def quote_of(e, n=220):
    for p in e.get('provenance') or []:
        t = p.get('text') or p.get('quote')
        if t:
            return (p.get('source') or f"trang {p.get('page')}") + ': ' + re.sub(r'\s+', ' ', t).strip()[:n]
    a = e.get('attrs') or {}
    if a.get('quote'):
        return 'quote: ' + a['quote'][:n]
    return 'chỉ nguồn cấu trúc: ' + ', '.join(e.get('methods') or [])


def overlap(N, E, rng):
    T = lambda x: N[x]['type']  # noqa: E731
    D, U, sig, nodes, ex = {}, {}, {}, {}, collections.defaultdict(dict)
    for r in RELS:
        D[r], U[r], sig[r], nodes[r] = set(), set(), collections.Counter(), set()
    for e in E:
        r, a, b = e['rel'], e['src'], e['dst']
        if r not in D:
            continue
        D[r].add((a, b))
        if r in UNDIRECTED:
            D[r].add((b, a))
        U[r].add(frozenset((a, b)))
        sig[r][tuple(sorted((T(a), T(b)))) if r in UNDIRECTED else (T(a), T(b))] += 1
        nodes[r].update((a, b))
        ex[r].setdefault((a, b), e)
    rows = []
    for A, B in combinations(RELS, 2):
        und = A in UNDIRECTED or B in UNDIRECTED
        # an undirected relation holds both orientations in D, so the intersection deduplicated as unordered pairs is the count
        same = len({frozenset(p) for p in D[A] & D[B]}) if und else len(D[A] & D[B])
        rev = None if und else len(D[A] & {(b, a) for a, b in D[B]})
        inter = U[A] & U[B]
        sa, sb = set(sig[A]), set(sig[B])
        na, nb = sum(sig[A].values()) or 1, sum(sig[B].values()) or 1
        keys = sa | sb
        wj = sum(min(sig[A][k] / na, sig[B][k] / nb) for k in keys) / max(1e-9, sum(max(sig[A][k] / na, sig[B][k] / nb) for k in keys))
        sample = []
        for p in rng.sample(sorted(inter, key=lambda s: sorted(s)), min(3, len(inter))):
            a, b = sorted(p)
            ea = ex[A].get((a, b)) or ex[A].get((b, a))
            eb = ex[B].get((a, b)) or ex[B].get((b, a))
            sample.append({'a': ea['src'], 'b': ea['dst'], 'ten_a': N[ea['src']]['name'], 'ten_b': N[ea['dst']]['name'],
                           'chieu_B': 'cùng' if (eb['src'], eb['dst']) == (ea['src'], ea['dst']) else 'ngược',
                           'bc_A': quote_of(ea), 'bc_B': quote_of(eb), 'canh_A': ea, 'canh_B': eb})
        rows.append({'A': A, 'B': B, 'nA': len(U[A]), 'nB': len(U[B]), 'cung_chieu': same, 'nguoc_chieu': rev, 'giao': len(inter),
                     'jaccard_cap': round(len(inter) / max(1, len(U[A] | U[B])), 4),
                     'he_so_chong': round(len(inter) / max(1, min(len(U[A]), len(U[B]))), 4),
                     'jaccard_kieu': round(len(sa & sb) / max(1, len(sa | sb)), 3), 'jaccard_kieu_tl': round(wj, 3),
                     'jaccard_nut': round(len(nodes[A] & nodes[B]) / max(1, len(nodes[A] | nodes[B])), 4), 'mau': sample})
    # direction conflicts inside one directed relation
    conflicts = {}
    for r in RELS:
        if r in UNDIRECTED:
            continue
        both = {frozenset(p) for p in D[r] if (p[1], p[0]) in D[r]}
        conflicts[r] = {'so_cap': len(both), 'vi_du': [(N[a]['name'], N[b]['name'], quote_of(ex[r][(a, b)], 160),
                                                         quote_of(ex[r][(b, a)], 160)) for a, b in (sorted(p) for p in sorted(both, key=sorted)[:4])]}
    return rows, conflicts, D, U, sig, ex


def logic_checks(N, E, D, U, ex, meta):
    T = lambda x: N[x]['type']  # noqa: E731
    nm = lambda x: N[x]['name']  # noqa: E731
    status = {}
    for e in E:
        if e['rel'] == 'THANH_VIEN':
            status[(e['src'], e['dst'])] = (e.get('attrs') or {}).get('trang_thai')
    groups_of = collections.defaultdict(set)
    for a, b in D['THANH_VIEN']:
        groups_of[a].add(b)
    co = collections.defaultdict(set)
    for g in {b for _, b in D['THANH_VIEN']}:
        ms = [a for a, b in D['THANH_VIEN'] if b == g]
        for x, y in combinations(ms, 2):
            co[frozenset((x, y))].add(g)
    out = []

    def add(name, why, pairs, rel, kind='vi_pham'):
        pairs = sorted(pairs)
        out.append({'kiem': name, 'ly_do': why, 'so': len(pairs), 'loai': kind,
                    'vi_du': [(nm(a), nm(b), quote_of(ex[rel].get((a, b)) or ex[rel].get((b, a)) or {}, 160)) for a, b in pairs[:4]]})
    solo = D['TACH_NHOM_SOLO']
    add('TACH_NHOM_SOLO(p,g) không có THANH_VIEN(p,g)', 'rời nhóm để solo ⇒ từng là thành viên', solo - D['THANH_VIEN'], 'TACH_NHOM_SOLO')
    add('TACH_NHOM_SOLO(p,g) mà THANH_VIEN(p,g) còn "dang"', 'đã rời nhưng vẫn ghi đang là thành viên (mâu thuẫn trạng thái, hoặc quay lại nhóm)',
        {p for p in solo & D['THANH_VIEN'] if status.get(p) == 'dang'}, 'TACH_NHOM_SOLO')
    add('TACH_NHOM_SOLO: kiểu đầu mút khác NGUOI→NHOM_NHAC', 'chỉ người rời nhóm', {p for p in solo if (T(p[0]), T(p[1])) != ('NGUOI', 'NHOM_NHAC')},
        'TACH_NHOM_SOLO')
    add('THANH_VIEN: kiểu đầu mút khác NGUOI→NHOM_NHAC', 'nhóm trong nhóm / người trong người',
        {p for p in D['THANH_VIEN'] if (T(p[0]), T(p[1])) != ('NGUOI', 'NHOM_NHAC')}, 'THANH_VIEN')
    add('LAP_HANG(x,L) không có TRUC_THUOC(x,L)', 'lập hãng thường kèm phát hành qua hãng đó – không bắt buộc (lập hãng cho người khác)',
        D['LAP_HANG'] - D['TRUC_THUOC'], 'LAP_HANG', 'goi_y')
    add('LAP_HANG(x,L) có cả TRUC_THUOC(x,L)', 'hai vai cùng cặp: chủ + nghệ sĩ của hãng', D['LAP_HANG'] & D['TRUC_THUOC'], 'LAP_HANG', 'thong_ke')
    add('TRANH_CHAP_HANG(x,L) không có TRUC_THUOC(x,L)', 'tranh chấp hợp đồng ⇒ thường từng ký với hãng (hoặc hãng mẹ / con)',
        D['TRANH_CHAP_HANG'] - D['TRUC_THUOC'], 'TRANH_CHAP_HANG', 'goi_y')
    for r in ('SAN_XUAT_CHO', 'SANG_TAC', 'HOP_TAC', 'TRUYEN_CAM_HUNG', 'NGUOI_THAN'):
        own = {p for p in D[r] if (p[1] in groups_of.get(p[0], ())) or (p[0] in groups_of.get(p[1], ()))}
        if r in UNDIRECTED:
            own = {tuple(sorted(p)) for p in own}
        add(f'{r} giữa thành viên và nhóm của chính họ',
            'F2 phải bỏ loại này (sản xuất / hợp tác với nhóm mình là việc nội bộ)' if r in ('SAN_XUAT_CHO', 'HOP_TAC') else
            'có thể đúng (chịu ảnh hưởng nhóm trước khi gia nhập, viết cho nhóm khi chưa vào) – cần rà',
            own, r, 'vi_pham' if r in ('SAN_XUAT_CHO', 'HOP_TAC') else 'goi_y')
        cm = {p for p in D[r] if frozenset(p) in co}
        if r in UNDIRECTED:
            cm = {tuple(sorted(p)) for p in cm}
        add(f'{r} giữa hai thành viên cùng nhóm', 'hợp lệ nhưng làm dày lớp cộng tác trong nội nhóm', cm, r, 'thong_ke')
    # influence direction plausibility: src influenced BY dst, so dst should not be much younger (general era rule, 25 years)
    late = set()
    for a, b in D['TRUYEN_CAM_HUNG']:
        ya, yb = (meta.get(a) or {}).get('dec_hd'), (meta.get(b) or {}).get('dec_hd')
        if ya and yb and yb - ya >= 30:
            late.add((a, b))
    add('TRUYEN_CAM_HUNG(a,b): b bắt đầu hoạt động ≥ 30 năm sau a', 'có thể ngược chiều (người đi sau truyền cảm hứng cho người đi trước)',
        late, 'TRUYEN_CAM_HUNG', 'goi_y')
    late = set()
    for a, b in D['SAN_XUAT_CHO']:
        ya, yb = (meta.get(a) or {}).get('dec_sinh'), (meta.get(b) or {}).get('dec_sinh')
        if ya and yb and ya - yb >= 50:
            late.add((a, b))
    add('SAN_XUAT_CHO(a,b): a sinh / lập ≥ 50 năm sau b', 'sản xuất cho người già hơn nhiều là có thể (làm lại, album cuối), chỉ để rà', late,
        'SAN_XUAT_CHO', 'goi_y')
    return out


def run_truy(ver, samples, n):
    """lineage of n sampled edges (both relations of an overlapping pair) with intl/truy_nguyen.py, in-process (one Ctx)"""
    try:
        import truy_nguyen as tn
    except Exception as ex:   # another agent may be editing it
        return {'loi': f'không import được truy_nguyen: {ex}'}
    with contextlib.redirect_stdout(io.StringIO()):
        cx = tn.Ctx(ver)
    out = []
    for s in samples[:n]:
        for side in ('canh_A', 'canh_B'):
            e = s[side]
            o = tn.Out(quiet=True)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    # raw code (SPOUSE_OF / RELATIVE_OF …): truy_nguyen has no single app→raw mapping for NGUOI_THAN
                    rel = (e.get('attrs') or {}).get('rel_goc') or e['rel']
                    rc, _ = tn.trace_edge(cx, tn.raw_of(e['src']), rel, tn.raw_of(e['dst']), o)
            except Exception as ex:
                rc, o.lines = f'loi:{ex}', []
            q = [l.strip() for l in '\n'.join(o.lines).splitlines() if l.strip().startswith('"')][:3]
            out.append({'cap': f"{s['ten_a']} – {s['ten_b']}", 'rel': e['rel'], 'root': rc, 'cau': q})
    return out


# ------------------------------------------------------------------ part 2: variants
def label_parents(N):
    """child label → root parent label node, from the Wikidata description of the child (subsidiary / imprint / division / sublabel of X,
    owned by X); X resolved to a CONG_TY node by normalized name. General rule, no list."""
    con = sqlite3.connect(f"file:{ROOT / 'data' / 'intl' / 'enwiki_intl.sqlite'}?mode=ro", uri=True)
    desc = {q: d or '' for q, d in con.execute('select qid, descr from labels')}
    # only legal-form suffixes are stripped ("imprint of Stax Records, Inc." is the label's own company, not a parent → self, skipped)
    suf = re.compile(r'(?i)[,.]?\s+(?:inc|ltd|llc|plc|corp|co|limited|gmbh|s\.?a|s\.?r\.?l|ab|a\.?-?g|pty|n\.?v|sp\. z o\.o)\.?$')

    def key(s):
        s = re.sub(r'(?i)^(?:the|n\.v\.)\s+|\s*\(.*?\)', '', (s or '').strip())
        for _ in range(4):
            s2 = suf.sub('', s).strip()
            if s2 == s:
                break
            s = s2
        return re.sub(r'\s+', ' ', s.lower())

    def core(s):
        return re.sub(r'\s+(?:records|recordings|recording company|music)$', '', key(s))
    by = collections.defaultdict(list)
    for nid, r in N.items():
        if r['type'] == 'CONG_TY':
            by[key(r['name'])].append(nid)
    rx = re.compile(r'(?i)(?:subsidiary|imprint|division|sublabel|sub-label|sub label|part)\s+(?:of|within)\s+(?:the\s+)?([^,;()]+)|'
                    r'owned by\s+(?:the\s+)?([^,;()]+)')
    par = {}
    for nid, r in N.items():
        if r['type'] != 'CONG_TY':
            continue
        m = rx.search(desc.get(r.get('qid') or '', ''))
        if not m:
            continue
        txt = m.group(1) or m.group(2)
        if core(txt) == core(r['name']):
            continue
        cands = [x for x in by.get(key(txt), []) if x != nid]
        if len(cands) == 1:
            par[nid] = cands[0]
    par = {c: p for c, p in par.items() if par.get(p) != c}   # a 2-cycle means one description is wrong: keep neither
    root = {}
    for c in par:
        x, seen = c, {c}
        while x in par and par[x] not in seen:
            x = par[x]
            seen.add(x)
        root[c] = x
    return root


def members_of(E):
    m = collections.defaultdict(set)
    for e in E:
        if e['rel'] in MEMBER:
            m[e['dst']].add(e['src'])
    return m


VARIANTS = {
    'V1': ('hien_tai', 'đồ thị hiện tại'),
    'V2': ('gop_thanh_vien', 'TACH_NHOM_SOLO gộp vào THANH_VIEN (thuộc tính trạng thái)'),
    'V3': ('gop_hang', 'LAP_HANG gộp vào TRUC_THUOC (thuộc tính vai trò)'),
    'V4': ('gop_sang_tao', 'SANG_TAC + SAN_XUAT_CHO + HOP_TAC → CONG_TAC_SANG_TAO'),
    'V5a': ('thanh_vien_vao_nhom', 'thành viên co vào nhóm (nhóm đông nhất của họ)'),
    'V5b': ('nhom_vao_thanh_vien', 'nhóm tan vào thành viên: cạnh của nhóm chép cho mọi thành viên'),
    'V6': ('gop_hang_me_con', 'hãng con gộp vào hãng mẹ gốc (mô tả Wikidata)'),
    'V7': ('tach_anh_huong', 'TRUYEN_CAM_HUNG tách khỏi lớp người (đo riêng)'),
    'V8': ('bo_nguoi_than', 'NGUOI_THAN tách khỏi lớp cộng tác'),
    'V9': ('chi_sang_tao', 'lớp cộng tác bỏ quan hệ thành viên (chỉ sáng tạo + gia đình)'),
    'V10': ('ket_hop', 'V2 + V3 + V6 + V8'),
}


def variant_edges(vid, N, E, parents):
    """[(a, b, rel)] after the variant's merges + the variant's layer rules {layer: set(rel) | None}"""
    rmap, nmap = {}, {}
    social, people_excl = set(SOCIAL), set()
    if vid in ('V2', 'V10'):
        rmap['TACH_NHOM_SOLO'] = 'THANH_VIEN'
    if vid in ('V3', 'V10'):
        rmap['LAP_HANG'] = 'TRUC_THUOC'
    if vid == 'V4':
        rmap.update({r: 'CONG_TAC_SANG_TAO' for r in ('SANG_TAC', 'SAN_XUAT_CHO', 'HOP_TAC')})
    if vid in ('V6', 'V10'):
        nmap.update(parents)
    if vid == 'V7':
        people_excl = set(INFL)
    if vid in ('V8', 'V10'):
        social.discard('NGUOI_THAN')
    if vid == 'V9':
        social -= MEMBER
    out = []
    if vid == 'V5a':
        mem = members_of(E)
        size = {g: len(ms) for g, ms in mem.items()}
        rep = collections.defaultdict(set)
        for g, ms in mem.items():
            for m in ms:
                rep[m].add(g)
        nmap = {m: max(gs, key=lambda g: (size[g], g)) for m, gs in rep.items()}
    if vid == 'V5b':
        mem = members_of(E)
        for e in E:
            if e['rel'] in MEMBER:
                continue
            A = sorted(mem[e['src']]) if e['src'] in mem else [e['src']]
            B = sorted(mem[e['dst']]) if e['dst'] in mem else [e['dst']]
            out += [(a, b, e['rel']) for a in A for b in B if a != b]
    else:
        for e in E:
            a, b = nmap.get(e['src'], e['src']), nmap.get(e['dst'], e['dst'])
            if a != b:
                out.append((a, b, rmap.get(e['rel'], e['rel'])))
    layers = {'nguoi_nguoi': ('P', None, people_excl), 'cong_tac': ('P', social, set()), 'anh_huong': ('P', INFL, set()),
              'hang': ('PL', LABEL_RELS | {'LAP_HANG'}, set())}
    return out, layers


def build_layer(N, edges, spec):
    kind, keep, excl = spec
    ok = PEOPLE if kind == 'P' else PEOPLE | {'CONG_TY'}
    rels = collections.defaultdict(set)
    for a, b, r in edges:
        if r in excl or (keep is not None and r not in keep):
            continue
        if N[a]['type'] not in ok or N[b]['type'] not in ok:
            continue
        if kind == 'PL' and 'CONG_TY' not in (N[a]['type'], N[b]['type']):
            continue
        rels[frozenset((a, b))].add(r)
    G = nx.Graph()
    for p, rs in rels.items():
        a, b = sorted(p)
        G.add_edge(a, b, weight=len(rs), rels='|'.join(sorted(rs)))
    return G


def leiden_part(G, seed, weighted):
    import igraph as ig
    import leidenalg as la
    nodes = list(G.nodes())
    idx = {x: i for i, x in enumerate(nodes)}
    H = ig.Graph(n=len(nodes), edges=[(idx[a], idx[b]) for a, b in G.edges()])
    H.es['weight'] = [d.get('weight', 1) for _, _, d in G.edges(data=True)]
    p = la.find_partition(H, la.ModularityVertexPartition, weights='weight' if weighted else None, seed=seed, n_iterations=-1)
    return p.modularity, [[nodes[i] for i in c] for c in p]


def purity(comms, meta, attr, rng, shuffles=20):
    lab = {x: meta[x][attr] for c in comms for x in c if x in meta and meta[x].get(attr)}

    def score(L):
        num = den = 0
        for c in comms:
            v = [L[x] for x in c if x in L]
            if len(v) >= PUR_MIN:
                num += collections.Counter(v).most_common(1)[0][1]
                den += len(v)
        return num / den if den else None
    s = score(lab)
    keys, vals = list(lab), list(lab.values())
    base = []
    for _ in range(shuffles):
        rng.shuffle(vals)
        base.append(score(dict(zip(keys, vals))))
    base = [b for b in base if b is not None]
    return s, (st.mean(base) if base else None), len(lab)


def nmi_ami(comms, meta, attr):
    from sklearn.metrics import adjusted_mutual_info_score, normalized_mutual_info_score
    cid = {x: i for i, c in enumerate(comms) for x in c}
    xs = [x for x in cid if x in meta and meta[x].get(attr)]
    if len(xs) < 10:
        return None, None
    y, p = [meta[x][attr] for x in xs], [cid[x] for x in xs]
    return normalized_mutual_info_score(y, p), adjusted_mutual_info_score(y, p)


def part_nmi(c1, c2):
    from sklearn.metrics import normalized_mutual_info_score
    a = {x: i for i, c in enumerate(c1) for x in c}
    b = {x: i for i, c in enumerate(c2) for x in c}
    xs = sorted(set(a) & set(b))
    return normalized_mutual_info_score([a[x] for x in xs], [b[x] for x in xs])


def ms(v, nd=4):
    v = [x for x in v if x is not None]
    if not v:
        return None, None
    return round(st.mean(v), nd), round(st.pstdev(v), nd)


COMM_WORKERS = int(os.environ.get('TG_WORKERS', '4'))   # ≤ 4 processes on the shared server; TG_WORKERS=1 = sequential
_CG = None   # graph of the current _comm_runs call, inherited by the forked workers


def _comm_job(job):
    from networkx.algorithms import community as nxc
    kind, s, w = job
    if kind == 'leiden':
        return leiden_part(_CG, s, w)
    c = nxc.louvain_communities(_CG, weight='weight' if w else None, seed=s)
    return nxc.modularity(_CG, c, weight='weight' if w else None), [list(x) for x in c]


def _comm_runs(G, jobs):
    global _CG
    _CG = G
    if COMM_WORKERS <= 1:
        return [_comm_job(j) for j in jobs]
    import multiprocessing as mp
    with mp.get_context('fork').Pool(min(COMM_WORKERS, len(jobs))) as pool:
        return pool.map(_comm_job, jobs, chunksize=1)


def measure(G, meta, seeds, rep, sw, weighted_too=True):
    from networkx.algorithms import community as nxc
    rng = random.Random(7)
    r = {'nut': G.number_of_nodes(), 'canh': G.number_of_edges(), 'canh_da_quan_he': sum(1 for *_, d in G.edges(data=True) if d['weight'] > 1)}
    if not G.number_of_edges():
        return r
    for wname in (('khong_trong_so', False), ('trong_so', True)) if weighted_too else (('khong_trong_so', False),):
        tag, w = wname
        # one job per (method, seed), run in ≤ COMM_WORKERS forked processes (same seeds, same graph, same hash secret → the same
        # partitions as the old sequential loop; results are collected in seed order)
        res = _comm_runs(G, [('leiden', s, w) for s in range(seeds)] + [('louvain', s, w) for s in range(seeds)])
        Ql, parts = [q for q, _ in res[:seeds]], [c for _, c in res[:seeds]]
        Qv, lparts = [q for q, _ in res[seeds:]], [c for _, c in res[seeds:]]
        best = max(range(seeds), key=lambda i: Ql[i])
        comms = sorted(parts[best], key=len, reverse=True)
        sizes = [len(c) for c in comms]
        x = {'leiden_Q': ms(Ql), 'louvain_Q': ms(Qv), 'leiden_k': ms([len(p) for p in parts], 1),
             'louvain_k': ms([len(p) for p in lparts], 1), 'co_top5': sizes[:5], 'co_trung_vi': st.median(sizes),
             'cong_dong_nho': sum(1 for s_ in sizes if s_ < TINY), 'nut_trong_cong_dong_nho': sum(s_ for s_ in sizes if s_ < TINY),
             'cong_dong_ge5': sum(1 for s_ in sizes if s_ >= 5),
             'on_dinh_leiden_nmi': ms([part_nmi(parts[i], parts[j]) for i, j in combinations(range(min(seeds, 6)), 2)], 3),
             'leiden_vs_louvain_nmi': ms([part_nmi(parts[i], lparts[i]) for i in range(min(seeds, 6))], 3)}
        if not w:
            sem = {}
            for attr in ('genre', 'dec_sinh', 'dec_hd', 'nuoc'):
                vals, bases = [], []
                for c in parts[:min(seeds, 5)]:
                    s_, b_, n_ = purity(c, meta, attr, rng)
                    vals.append(s_)
                    bases.append(b_)
                nmi, ami = nmi_ami(comms, meta, attr)
                sem[attr] = {'thuan': ms(vals, 3)[0], 'nen': ms(bases, 3)[0], 'nmi': round(nmi, 3) if nmi is not None else None,
                             'ami': round(ami, 3) if ami is not None else None, 'nut_co_nhan': n_}
                if sem[attr]['thuan'] is not None and sem[attr]['nen'] is not None:
                    sem[attr]['loi'] = round(sem[attr]['thuan'] - sem[attr]['nen'], 3)
            x['ngu_nghia'] = sem
            x['_comms'] = comms
        r[tag] = x
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    r['tplt'] = {'ty_le_lon_nhat': round(len(comps[0]) / G.number_of_nodes(), 4), 'so_tplt': len(comps),
                 'tplt_nho': sum(1 for c in comps[1:] if len(c) < 10), 'co_tplt_2_3': sum(1 for c in comps if 2 <= len(c) <= 3)}
    if sw:
        s = sw(G, 'x', rep=rep)[0]
        r['small_world'] = {k: s[k] for k in ('node_tplt_lon', 'canh_tplt_lon', 'bac_tb', 'L', 'C', 'L_giu_bac', 'C_giu_bac', 'C_luoi',
                                              'sigma', 'sigma_giu_bac', 'omega')}
    return r


def fragment_reason(G, comp, N, other):
    rels = collections.Counter(r for a, b in G.subgraph(comp).edges() for r in G[a][b]['rels'].split('|'))
    types = collections.Counter(N[x]['type'] for x in comp)
    rs = set(rels)
    ng = types.get('NHOM_NHAC', 0)
    if rs <= MEMBER:
        why = f'chỉ quan hệ thành viên ({ng} nhóm), không ai có cạnh cộng tác ra ngoài'
    elif rs & MEMBER:
        why = f'cụm quanh nhóm ({ng} nhóm) + cạnh nội bộ ' + ', '.join(sorted(rs - MEMBER))
    elif rs <= {'NGUOI_THAN'}:
        why = 'chỉ quan hệ gia đình'
    elif rs <= CREATIVE:
        why = 'chỉ cộng tác sáng tạo, cặp / sao nhỏ'
    else:
        why = 'gia đình + sáng tạo: ' + ', '.join(sorted(rs))
    ext = sorted({r for x in comp for r in other.get(x, ())})
    why += ('; chỉ nối phần còn lại qua ' + ', '.join(ext)) if ext else '; không có cạnh người–người nào khác'
    return why


# ------------------------------------------------------------------ report
def f(x, nd=3):
    if x is None:
        return '–'
    if isinstance(x, float):
        return f'{x:.{nd}f}'
    return str(x)


def pm(t, nd=3):
    return '–' if not t or t[0] is None else f'{t[0]:.{nd}f} ± {t[1]:.{nd}f}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', default='intl_loc_s123h2_dry')
    ap.add_argument('--seeds', type=int, default=10)
    ap.add_argument('--rep', type=int, default=3)
    ap.add_argument('--truy', type=int, default=0, help='trace N sampled overlapping pairs with truy_nguyen (≈15 s load + 1 s / edge)')
    ap.add_argument('--only', help='variants, e.g. V1,V2')
    ap.add_argument('--no-sw', action='store_true')
    ap.add_argument('--sw-engine', choices=('igraph', 'nx'), default=SW_ENGINE_DEFAULT,
                    help='small world: igraph = intl/sw_fast.py (same definitions, fast), nx = analysis/sna_v17.small_world (old)')
    ap.add_argument('--no-runs', action='store_true', help='do not append to RUNS.md')
    ap.add_argument('--tmp', default=str(TMP_DEFAULT))
    ap.add_argument('--out', help='report path (default reports/intl/verify/tach_gop_quan_he.md for the default version)')
    a = ap.parse_args()
    ver = a.version
    t0 = dt.datetime.now()
    stamp = t0.strftime('%Y%m%d_%H%M')
    tmp = Path(a.tmp) / ver
    tmp.mkdir(parents=True, exist_ok=True)
    N, E, inputs = load(ver)
    meta = node_meta(N, E, inputs)
    rng = random.Random(17)
    rows, conflicts, D, U, sig, ex = overlap(N, E, rng)
    checks = logic_checks(N, E, D, U, ex, meta)
    samples = [s for r in rows if r['giao'] for s in r['mau'][:1]]
    truy = run_truy(ver, samples, a.truy) if a.truy else []
    print(f'[1] overlap done {dt.datetime.now() - t0}', flush=True)

    parents = label_parents(N)
    if a.no_sw:
        sw = None
    elif a.sw_engine == 'nx':
        sw = load_small_world()
    else:
        from sw_fast import small_world_fast as sw
    res, cache_sw, graphs_keep = {}, {}, {}
    want = a.only.split(',') if a.only else list(VARIANTS)
    for vid in want:
        edges, layers = variant_edges(vid, N, E, parents)
        with open(tmp / f'edges_{vid}.tsv', 'w', encoding='utf-8') as fo:
            fo.writelines(f'{x}\t{r}\t{y}\n' for x, y, r in edges)
        res[vid] = {}
        for ln, spec in layers.items():
            if ln == 'anh_huong' and vid not in ('V1', 'V5a', 'V5b'):
                continue
            if ln == 'hang' and vid not in ('V1', 'V3', 'V5a', 'V5b', 'V6', 'V10'):
                continue
            G = build_layer(N, edges, spec)
            topo = hashlib.md5('\n'.join(sorted(f'{x}\t{y}' for x, y in G.edges())).encode()).hexdigest()
            # the people + label layer is bipartite (no triangles, C = 0): σ = 0 and ω ≈ 1 by construction, so it is not computed there
            do_sw = sw if (topo not in cache_sw and ln != 'hang') else None
            r = measure(G, meta, a.seeds, a.rep, do_sw)
            if topo in cache_sw:
                r['small_world'] = cache_sw[topo]
                r['cung_cau_truc_voi'] = cache_sw[topo].get('_tu')
            elif 'small_world' in r:
                cache_sw[topo] = dict(r['small_world'], _tu=f'{vid}/{ln}')
            res[vid][ln] = r
            graphs_keep[(vid, ln)] = G
            print(f'[2] {vid} {ln} n={G.number_of_nodes()} m={G.number_of_edges()} Q={r.get("khong_trong_so", {}).get("leiden_Q")} '
                  f'{dt.datetime.now() - t0}', flush=True)

    # fragments of the main layer (V1 collaboration), with the edges each member has in the other person–person relations
    frag = []
    if ('V1', 'cong_tac') in graphs_keep:
        G = graphs_keep[('V1', 'cong_tac')]
        other = collections.defaultdict(set)
        for e in E:
            if e['rel'] not in SOCIAL and N[e['src']]['type'] in PEOPLE | {'CONG_TY'} and N[e['dst']]['type'] in PEOPLE | {'CONG_TY'}:
                for x in (e['src'], e['dst']):
                    other[x].add(e['rel'])
        comps = sorted(nx.connected_components(G), key=len, reverse=True)
        lcc = comps[0]
        for c in comps[1:]:
            # does a member reach the LCC through another relation? (influence / shared label)
            why = fragment_reason(G, c, N, {x: v for x, v in other.items()})
            frag.append({'co': len(c), 'thanh_vien': sorted(N[x]['name'] for x in c), 'ly_do': why})
        iso = [x for x, r in N.items() if r['type'] in PEOPLE and x not in G]
        frag_iso = collections.Counter(N[x]['type'] for x in iso)
        reasons = collections.Counter(fr['ly_do'].split(';')[0] for fr in frag)
        res['_manh'] = {'so_manh': len(frag), 'ly_do': dict(reasons), 'nut_co_lap': dict(frag_iso), 'tplt_lon': len(lcc)}

    # dump
    (REP / 'runs').mkdir(parents=True, exist_ok=True)
    js = REP / 'runs' / f'{stamp}_tach_gop_{ver}.json'
    clean = json.loads(json.dumps({k: {ln: {kk: ({k3: v3 for k3, v3 in vv.items() if k3 != '_comms'} if isinstance(vv, dict) else vv)
                                              for kk, vv in lr.items()} for ln, lr in v.items()} if not k.startswith('_') else v
                                   for k, v in res.items()}, default=str))
    js.write_text(json.dumps({'version': ver, 'thoi_gian': stamp, 'sw_engine': None if a.no_sw else a.sw_engine, 'overlap': [{k: v for k, v in r.items() if k != 'mau'} for r in rows],
                              'xung_dot_chieu': conflicts, 'logic': checks, 'bien_the': clean, 'manh': frag, 'truy': truy,
                              'hang_me_con': {N[c]['name']: N[p]['name'] for c, p in parents.items()}}, ensure_ascii=False, indent=1),
                  encoding='utf-8')
    out = Path(a.out) if a.out else (REP / 'verify' / ('tach_gop_quan_he.md' if ver == 'intl_loc_s123h2_dry' else f'tach_gop_quan_he_{ver}.md'))
    write_report(out, ver, stamp, N, E, rows, conflicts, checks, truy, res, frag, parents, meta, sig, a, graphs_keep)
    if not a.no_runs:
        append_runs(ver, stamp, res, None if a.no_sw else a.sw_engine)
    print('→', out, js, f'{dt.datetime.now() - t0}')


# ------------------------------------------------------------------ verdicts (meaning first – schema level, valid for any version)
# (A, B) → (verdict, meaning reason). Numbers from part 1 are printed beside it; a pair not listed gets the default rule in verdict().
VERDICT = {
    ('THANH_VIEN', 'TACH_NHOM_SOLO'): ('gộp', 'cùng một sự kiện "p thuộc g"; rời-nhóm-để-solo là một trạng thái kết thúc của tư cách thành viên '
                                       '→ một quan hệ thành viên có thuộc tính trang_thai = dang / da_roi / roi_solo'),
    ('LAP_HANG', 'TRUC_THUOC'): ('gộp cho lớp phân tích', 'cùng là "gắn với hãng" nhưng khác vai: chủ / người lập ≠ nghệ sĩ ký hợp đồng '
                                 '(có người lập hãng cho người khác). Lược đồ giữ hai mã (hoặc một mã + vai trò), lớp hãng gộp'),
    ('TRANH_CHAP_HANG', 'TRUC_THUOC'): ('giữ riêng', 'trái dấu: tranh chấp là xung đột, ký hợp đồng là gắn bó; trùng cặp vì tranh chấp '
                                        'thường phát sinh từ hợp đồng, không phải cùng nghĩa'),
    ('TRANH_CHAP_HANG', 'LAP_HANG'): ('giữ riêng', 'kiện hãng do chính mình lập là sự kiện riêng, hiếm'),
    ('SAN_XUAT_CHO', 'SANG_TAC'): ('gộp cho lớp phân tích', 'hai vai khác nhau trong cùng một sản phẩm (sản xuất ≠ viết bài); nhiều nhà '
                                   'sản xuất kiêm viết nên trùng cặp. Lược đồ giữ riêng (đề hỏi riêng "viết cho" và "sản xuất cho"); lớp '
                                   'cộng tác đã gộp'),
    ('SAN_XUAT_CHO', 'HOP_TAC'): ('gộp cho lớp phân tích', 'HOP_TAC vô hướng, ngang hàng (song ca, góp giọng); sản xuất có hướng và có vai'),
    ('SANG_TAC', 'HOP_TAC'): ('gộp cho lớp phân tích', 'viết cho người khác có hướng; hợp tác là cùng trình diễn'),
    ('TRUYEN_CAM_HUNG', 'SAN_XUAT_CHO'): ('giữ riêng', 'ảnh hưởng phong cách (có thể cách nhau nhiều thập kỷ, không quen biết) ≠ cùng '
                                          'làm sản phẩm; trùng cặp là quan hệ thầy – trò thật, cả hai cùng đúng'),
    ('TRUYEN_CAM_HUNG', 'SANG_TAC'): ('giữ riêng', 'như trên'),
    ('TRUYEN_CAM_HUNG', 'HOP_TAC'): ('giữ riêng', 'như trên; ảnh hưởng là quan hệ trích dẫn, không phải quan hệ xã hội'),
    ('TRUYEN_CAM_HUNG', 'THANH_VIEN'): ('giữ riêng', 'thành viên chịu ảnh hưởng của chính nhóm mình là bất thường – xem mục kiểm logic'),
    ('TRUYEN_CAM_HUNG', 'NGUOI_THAN'): ('giữ riêng', 'cha mẹ truyền cảm hứng cho con là hai sự kiện thật, khác nghĩa'),
    ('NGUOI_THAN', 'SAN_XUAT_CHO'): ('giữ riêng', 'gia đình ≠ công việc; trùng là người thân cùng làm nhạc'),
    ('SAN_XUAT_CHO', 'NGUOI_THAN'): ('giữ riêng', 'gia đình ≠ công việc; trùng là người thân cùng làm nhạc'),
    ('SANG_TAC', 'NGUOI_THAN'): ('giữ riêng', 'gia đình ≠ công việc'),
    ('HOP_TAC', 'NGUOI_THAN'): ('giữ riêng', 'gia đình ≠ công việc; còn nên tách NGUOI_THAN khỏi lớp cộng tác (V8)'),
    ('SANG_TAC', 'THANH_VIEN'): ('giữ riêng', 'viết cho nhóm mình là việc nội bộ, khác tư cách thành viên'),
}


def verdict(r):
    k = (r['A'], r['B'])
    if k in VERDICT:
        return VERDICT[k]
    if (r['B'], r['A']) in VERDICT:
        return VERDICT[(r['B'], r['A'])]
    if r['jaccard_kieu_tl'] < 0.2:
        return ('giữ riêng', 'khác kiểu đầu mút (đích khác loại thực thể) → khác nghĩa')
    if r['giao'] == 0:
        return ('giữ riêng', 'không có cặp chung; nghĩa khác')
    return ('giữ riêng', 'nghĩa khác, chồng ít')


# ------------------------------------------------------------------ report
LAYER_VI = {'cong_tac': 'lớp cộng tác (chính)', 'nguoi_nguoi': 'người – người', 'anh_huong': 'lớp ảnh hưởng', 'hang': 'người + hãng'}
ATTR_VI = {'genre': 'thể loại', 'dec_sinh': 'thập kỷ sinh / lập', 'dec_hd': 'thập kỷ hoạt động', 'nuoc': 'quốc gia'}


def write_report(out, ver, stamp, N, E, rows, conflicts, checks, truy, res, frag, parents, meta, sig, a, graphs_keep):
    L = []
    w = L.append
    cnt = collections.Counter(e['rel'] for e in E)
    w(f'# Thử tách / gộp quan hệ và thực thể – {ver}\n')
    w(f'Sinh bởi `intl/tach_gop_quan_he.py --version {ver}` lúc {stamp} (seeds {a.seeds}, rep small world {a.rep}). Chỉ đọc dữ liệu đồ thị; '
      f'các biến thể ghi ở `{a.tmp}/{ver}/`. Không gọi API.\n')
    w(f'Đồ thị: {len(N)} nút ({", ".join(f"{k} {v}" for k, v in collections.Counter(r["type"] for r in N.values()).most_common())}), '
      f'{len(E)} cạnh. Quan hệ: ' + ', '.join(f'{r} {cnt[r]}' for r in RELS) + '.\n')
    cov = {k: sum(1 for v in meta.values() if v.get(k)) for k in ATTR_VI}
    w(f'Nhãn ngữ nghĩa cho {len(meta)} nút NGUOI + NHOM_NHAC (thuoc_tinh của bản này chỉ có qid / tên, nên lấy từ claims Wikidata trong '
      f'`enwiki_intl.sqlite` + cache mở rộng, và năm đầu `years_active` của Infobox): ' +
      ', '.join(f'{ATTR_VI[k]} {v}' for k, v in cov.items()) + '. Thể loại = họ thể loại thô (11 họ: rock, pop, metal, hip hop, r&b/soul, '
      'electronic, country/folk, jazz/blues, classical, latin, reggae) lấy theo đa số các cạnh THUOC_DONG_NHAC (thể loại đầu tiên nặng 1,5). '
      'Thập kỷ sinh / lập: P569 với người, P571 với nhóm. Thập kỷ hoạt động: năm đầu years_active, thiếu thì năm sinh + 20 / năm lập. '
      'Quốc gia: P27 (người), P495 (nhóm).\n')

    w('## 1. Chồng lấn của 55 cặp quan hệ\n')
    w('Cặp nút được tính theo thứ tự (src, dst). `cùng chiều` = số cặp có cả A(x,y) và B(x,y); `ngược` = A(x,y) và B(y,x) '
      '(– khi một bên vô hướng). `giao` = cặp vô hướng chung. `J cặp` = Jaccard cặp vô hướng; `hệ số chồng` = giao / min(|A|, |B|) – '
      'phần của quan hệ nhỏ hơn nằm trong quan hệ lớn hơn. `J kiểu` = Jaccard tập chữ ký kiểu đầu mút; `J kiểu tl` = Jaccard có trọng '
      'số theo tỉ lệ chữ ký; `J nút` = Jaccard tập nút tham gia.\n')
    w('| A | B | \\|A\\| | \\|B\\| | cùng chiều | ngược | giao | J cặp | hệ số chồng | J kiểu | J kiểu tl | J nút | kết luận |')
    w('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for r in sorted(rows, key=lambda r: (-r['giao'], -r['jaccard_kieu_tl'])):
        w(f"| {r['A']} | {r['B']} | {r['nA']} | {r['nB']} | {r['cung_chieu']} | {f(r['nguoc_chieu'])} | {r['giao']} | {r['jaccard_cap']:.4f} | "
          f"{r['he_so_chong']:.3f} | {r['jaccard_kieu']:.2f} | {r['jaccard_kieu_tl']:.2f} | {r['jaccard_nut']:.3f} | {verdict(r)[0]} |")
    w('\nChữ ký kiểu đầu mút (src → dst; vô hướng: cặp đã sắp xếp):\n')
    w('| quan hệ | chữ ký (số cạnh) |\n|---|---|')
    for r in RELS:
        w(f"| {r} | " + '; '.join(f'{x[0]}→{x[1]} {n}' for x, n in sig[r].most_common()) + ' |')

    w('\n### 1.1. Xung đột chiều trong cùng một quan hệ có hướng\n')
    w('| quan hệ | cặp có cả hai chiều | ví dụ (x, y, bằng chứng x→y, bằng chứng y→x) |\n|---|---|---|')
    for r, c in conflicts.items():
        ex_ = '<br>'.join(f'{x} ↔ {y}: « {q1} » / « {q2} »' for x, y, q1, q2 in c['vi_du'][:3]) or '–'
        w(f"| {r} | {c['so_cap']} | {ex_} |")

    w('\n### 1.2. Kéo theo và mâu thuẫn logic\n')
    w('`vi_pham` = sai theo định nghĩa; `goi_y` = đáng rà, có thể hợp lệ; `thong_ke` = chỉ đếm.\n')
    w('| kiểm | loại | số | lý do | ví dụ |\n|---|---|---|---|---|')
    for c in checks:
        ex_ = '<br>'.join(f'{x} → {y}: « {q} »' for x, y, q in c['vi_du'][:2]) or '–'
        w(f"| {c['kiem']} | {c['loai']} | {c['so']} | {c['ly_do']} | {ex_} |")

    w('\n### 1.3. Đọc bằng chứng các cặp chồng nhau\n')
    w('Mỗi cặp quan hệ có giao > 0: tối đa 3 cặp nút (seed 17), câu bằng chứng đầu tiên của từng cạnh.\n')
    for r in sorted(rows, key=lambda r: -r['giao']):
        if not r['giao']:
            continue
        w(f"**{r['A']} × {r['B']}** (giao {r['giao']}) – kết luận: {verdict(r)[0]}. {verdict(r)[1]}.\n")
        for s in r['mau']:
            w(f"- {s['ten_a']} → {s['ten_b']} (B {s['chieu_B']} chiều)<br>A: « {s['bc_A']} »<br>B: « {s['bc_B']} »")
        w('')
    if truy:
        w('#### Truy nguyên (`intl/truy_nguyen.py`, trace_edge) của các mẫu\n')
        if isinstance(truy, dict):
            w(f"- {truy.get('loi')}\n")
        else:
            w('| cặp | quan hệ | ROOT_CAUSE (nguồn gốc) | câu |\n|---|---|---|---|')
            for t in truy:
                w(f"| {t['cap']} | {t['rel']} | {t['root']} | {' / '.join(x[:150] for x in t['cau']) or '–'} |")
            w('')

    w('## 2. Các phương án\n')
    w('| mã | tên | nội dung |\n|---|---|---|')
    for k, (n, d) in VARIANTS.items():
        w(f'| {k} | {n} | {d} |')
    w(f'\nHãng mẹ – con (V6, V10): {len(parents)} hãng con có mô tả Wikidata "subsidiary / imprint / division / sublabel of, owned by X" mà X '
      'là một nút CONG_TY khác (chỉ bỏ hậu tố pháp lý; "imprint of <chính nó> Inc." bị bỏ qua): ' +
      '; '.join(f'{N[c]["name"]} → {N[p]["name"]}' for c, p in sorted(parents.items(), key=lambda x: N[x[0]]['name'])) + '.\n')
    w('**Lưu ý cấu trúc.** Gộp hai *loại quan hệ* không đổi đồ thị vô hướng đơn nếu cả hai đã cùng nằm trong một lớp: '
      'Q, số cộng đồng, σ, ω không trọng số của V2 / V3 / V4 trùng V1 trên mọi lớp chứa cả hai (ghi "= V1"). Gộp chỉ đổi (a) trọng '
      'số của cặp mang nhiều quan hệ (đo ở cột "trọng số" = số loại quan hệ khác nhau trên cặp), (b) lớp nào chứa quan hệ nào (V7, V8, '
      'V9). Gộp *thực thể* (V5, V6) mới đổi cấu trúc. Vì vậy quyết định gộp loại quan hệ là quyết định lược đồ / nghĩa, phải dựa vào '
      'mục 1 chứ không vào Q.\n')

    for ln in ('cong_tac', 'nguoi_nguoi', 'hang', 'anh_huong'):
        vs = [v for v in res if not v.startswith('_') and ln in res[v]]
        if not vs:
            continue
        w(f'### 2.{["cong_tac", "nguoi_nguoi", "hang", "anh_huong"].index(ln) + 1}. {LAYER_VI[ln]}\n')
        w('**Mô-đun hoá** (Leiden / Louvain: trung bình ± độ lệch chuẩn qua seeds; k = số cộng đồng; nhỏ = cộng đồng < 3 nút; ổn định = '
          'NMI giữa các seed Leiden; L~V = NMI Leiden vs Louvain cùng seed).\n')
        w('| PA | nút | cạnh | cạnh nhiều qh | Q Leiden | Q Louvain | k Leiden | k Louvain | top5 cỡ | cỡ trung vị | ≥5 nút | nhỏ (nút) | '
          'ổn định | L~V | Q Leiden trọng số | Q Louvain trọng số |')
        w('|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|')
        for v in vs:
            r = res[v][ln]
            u, t = r.get('khong_trong_so', {}), r.get('trong_so', {})
            same = f" (= {r['cung_cau_truc_voi']})" if r.get('cung_cau_truc_voi') else ''
            w(f"| {v}{same} | {r['nut']} | {r['canh']} | {r.get('canh_da_quan_he')} | {pm(u.get('leiden_Q'))} | {pm(u.get('louvain_Q'))} | "
              f"{f(u.get('leiden_k', [None])[0], 1)} | {f(u.get('louvain_k', [None])[0], 1)} | {u.get('co_top5')} | {f(u.get('co_trung_vi'))} | "
              f"{u.get('cong_dong_ge5')} | {u.get('cong_dong_nho')} ({u.get('nut_trong_cong_dong_nho')}) | "
              f"{f((u.get('on_dinh_leiden_nmi') or [None])[0])} | {f((u.get('leiden_vs_louvain_nmi') or [None])[0])} | "
              f"{pm(t.get('leiden_Q'))} | {pm(t.get('louvain_Q'))} |")
        w(f'\n**Độ sạch ngữ nghĩa** (cộng đồng Leiden, 5 seed đầu; độ thuần = tỉ lệ nhãn trội trong cộng đồng, bình quân theo số nút, chỉ cộng '
          f'đồng có ≥ {PUR_MIN} nút có nhãn; nền = cùng cỡ cộng đồng nhưng xáo nhãn 20 lần; lợi = thuần − nền; AMI = thông tin tương hỗ hiệu '
          f'chỉnh theo may rủi – NMI tăng giả khi có nhiều cụm nhỏ, AMI thì không).\n')
        w('| PA | ' + ' | '.join(f'{ATTR_VI[k]}: thuần / nền / lợi' for k in ATTR_VI) + ' | NMI thể loại | AMI thể loại | AMI thập kỷ hđ | AMI quốc gia |')
        w('|---|' + '---|' * (len(ATTR_VI) + 4))
        for v in vs:
            s = res[v][ln].get('khong_trong_so', {}).get('ngu_nghia', {})
            w(f'| {v} | ' + ' | '.join(f"{f(s.get(k, {}).get('thuan'))} / {f(s.get(k, {}).get('nen'))} / **{f(s.get(k, {}).get('loi'))}**"
                                       for k in ATTR_VI) +
              f" | {f(s.get('genre', {}).get('nmi'))} | {f(s.get('genre', {}).get('ami'))} | {f(s.get('dec_hd', {}).get('ami'))} | "
              f"{f(s.get('nuoc', {}).get('ami'))} |")
        w('\n**Small world và thành phần liên thông** (σ, σ giữ bậc, ω tính trên TPLT lớn nhất theo định nghĩa `analysis/sna_v17.small_world`, động cơ '
          f'{"igraph – intl/sw_fast.py" if a.sw_engine == "igraph" else "networkx – mã gốc"}, '
          f'rep {a.rep}).' + (' Lớp người + hãng là đồ thị hai phía (không có tam giác, C = 0): σ, ω không có nghĩa nên không tính.'
                              if ln == 'hang' else '') + '\n')
        w('| PA | TPLT lớn nhất (tỉ lệ) | số TPLT | TPLT < 10 nút | TPLT 2–3 nút | n TPLT | bậc tb | C | L | σ | σ giữ bậc | ω |')
        w('|---|---|---|---|---|---|---|---|---|---|---|---|')
        for v in vs:
            r = res[v][ln]
            c, s = r.get('tplt', {}), r.get('small_world') or {}
            w(f"| {v} | {f(c.get('ty_le_lon_nhat'))} | {c.get('so_tplt')} | {c.get('tplt_nho')} | {c.get('co_tplt_2_3')} | {s.get('node_tplt_lon', '–')} | "
              f"{f(s.get('bac_tb'), 2)} | {f(s.get('C'), 4)} | {f(s.get('L'))} | {f(s.get('sigma'), 2)} | {f(s.get('sigma_giu_bac'), 2)} | {f(s.get('omega'))} |")
        w('')

    m = res.get('_manh')
    if m:
        w('## 3. Mảnh rời của lớp cộng tác (V1)\n')
        w(f"TPLT lớn nhất {m['tplt_lon']} nút; {m['so_manh']} mảnh khác. Nút PEOPLE không có cạnh nào trong lớp cộng tác (cô lập): "
          f"{m['nut_co_lap']}. Lý do theo loại: " + '; '.join(f'{k}: {v}' for k, v in sorted(m['ly_do'].items(), key=lambda x: -x[1])) + '.\n')
        w('| # | cỡ | thành viên | vì sao tách khỏi phần còn lại |\n|---|---|---|---|')
        for i, fr in enumerate(frag, 1):
            names = ', '.join(fr['thanh_vien'][:8]) + (' …' if len(fr['thanh_vien']) > 8 else '')
            w(f"| {i} | {fr['co']} | {names} | {fr['ly_do']} |")
        w('')

    w('## 4. Kết luận\n')
    w(conclusion(rows, res, checks, conflicts, parents))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(L) + '\n', encoding='utf-8')


def g(res, v, ln, *path):
    x = res.get(v, {}).get(ln, {})
    for p in path:
        x = (x or {}).get(p) if isinstance(x, dict) else None
    return x


def conclusion(rows, res, checks, conflicts, parents):
    """verdict table + variant reading; numbers interpolated so the text follows the version measured"""
    L = []
    w = L.append
    w('### 4.1. Phán quyết từng cặp quan hệ\n')
    w('Các cặp không có cặp nút chung và khác chữ ký kiểu đầu mút được gom ở cuối bảng.\n')
    w('| A | B | phán quyết | lý do (nghĩa) | số liệu |\n|---|---|---|---|---|')
    rest = []
    for r in sorted(rows, key=lambda r: (-r['giao'], -r['jaccard_kieu_tl'])):
        v, why = verdict(r)
        if r['giao'] == 0 and (r['A'], r['B']) not in VERDICT and (r['B'], r['A']) not in VERDICT:
            rest.append(f"{r['A']}–{r['B']}")
            continue
        w(f"| {r['A']} | {r['B']} | **{v}** | {why} | giao {r['giao']}, hệ số chồng {r['he_so_chong']:.2f}, J kiểu tl {r['jaccard_kieu_tl']:.2f} |")
    w(f"| {len(rest)} cặp còn lại | | **giữ riêng** | không có cặp nút chung; phần lớn khác loại đích (hãng / thể loại / người) | "
      f"{', '.join(rest)} |\n")

    w('### 4.2. Phương án nào cho gom cụm có nghĩa nhất\n')
    ln = 'cong_tac'
    vs = [v for v in res if not v.startswith('_') and ln in res[v]]

    def lift(v, attr):
        return g(res, v, ln, 'khong_trong_so', 'ngu_nghia', attr, 'loi')

    def ami(v, attr):
        return g(res, v, ln, 'khong_trong_so', 'ngu_nghia', attr, 'ami')
    w('Lớp cộng tác (chỉ số chính). Điểm ngữ nghĩa tổng = trung bình "lợi" (thuần − nền) của thể loại, thập kỷ hoạt động, quốc gia; '
      'xếp theo điểm này, **không theo Q**.\n')
    w('| PA | Q Leiden | k | lợi thể loại | lợi thập kỷ hđ | lợi quốc gia | điểm ngữ nghĩa | AMI thể loại | σ giữ bậc | ω | TPLT lớn |')
    w('|---|---|---|---|---|---|---|---|---|---|---|')
    sc = {}
    for v in vs:
        ls = [lift(v, k) for k in ('genre', 'dec_hd', 'nuoc')]
        sc[v] = st.mean(ls) if all(x is not None for x in ls) else None
    for v in sorted(vs, key=lambda v: -(sc[v] or -9)):
        w(f"| {v} | {f((g(res, v, ln, 'khong_trong_so', 'leiden_Q') or [None])[0])} | {f((g(res, v, ln, 'khong_trong_so', 'leiden_k') or [None])[0], 1)} | "
          f"{f(lift(v, 'genre'))} | {f(lift(v, 'dec_hd'))} | {f(lift(v, 'nuoc'))} | **{f(sc[v])}** | {f(ami(v, 'genre'))} | "
          f"{f(g(res, v, ln, 'small_world', 'sigma_giu_bac'), 2)} | {f(g(res, v, ln, 'small_world', 'omega'))} | {f(g(res, v, ln, 'tplt', 'ty_le_lon_nhat'))} |")
    w('')
    w(reading(rows, res, checks, conflicts, parents, sc))
    return '\n'.join(L)


def reading(rows, res, checks, conflicts, parents, sc):
    """the reading of the variant tables; every number is taken from this run (the wording was checked on s123h2 – re-read it when
    a new version flips a comparison)"""
    def q(v, ln, *p):
        x = g(res, v, ln, *p)
        return x[0] if isinstance(x, (list, tuple)) else x

    def lf(v, ln, a):
        return g(res, v, ln, 'khong_trong_so', 'ngu_nghia', a, 'loi')

    def am(v, ln, a):
        return g(res, v, ln, 'khong_trong_so', 'ngu_nghia', a, 'ami')
    row = {(r['A'], r['B']): r for r in rows}
    ck = {c['kiem']: c['so'] for c in checks}
    tv = row.get(('THANH_VIEN', 'TACH_NHOM_SOLO'), {})
    lt = row.get(('LAP_HANG', 'TRUC_THUOC'), {})
    L = ['### 4.3. Đọc kết quả\n']
    w = L.append
    w(f"1. **Gộp loại quan hệ (V2, V3, V4) không đổi cấu trúc**, nên Q, số cộng đồng, σ, ω và độ sạch không trọng số trùng V1. Chỉ trọng số đổi, "
      f"và đó là chỗ Q dễ đánh lừa: ở V1 cặp mang cả THANH_VIEN và TACH_NHOM_SOLO (cùng một sự kiện, {tv.get('giao', '–')} cặp) được đếm hai lần, "
      f"nên Louvain trọng số V1 = {f(q('V1', 'cong_tac', 'trong_so', 'louvain_Q'))} > V2 = {f(q('V2', 'cong_tac', 'trong_so', 'louvain_Q'))}. "
      f"Q cao hơn ở đây là do đếm trùng, không phải cụm tốt hơn. Vì vậy quyết định gộp loại quan hệ dựa vào mục 1 (nghĩa + chồng lấn).")
    w(f"2. **THANH_VIEN + TACH_NHOM_SOLO → gộp** (V2). {tv.get('he_so_chong', 0) * 100:.0f}% cặp TACH_NHOM_SOLO đã có THANH_VIEN, cùng chữ ký "
      f"NGUOI→NHOM_NHAC, và câu bằng chứng của TACH_NHOM_SOLO chỉ kể cách tư cách thành viên kết thúc. Một quan hệ thành viên có `trang_thai` "
      f"(dang / da_roi / roi_solo) là đủ. Việc gộp còn lộ ra mâu thuẫn mà hai mã riêng đang che: {ck.get('TACH_NHOM_SOLO(p,g) mà THANH_VIEN(p,g) còn \"dang\"', 0)} "
      f"cặp vừa \"rời để solo\" vừa \"đang là thành viên\". Mẫu đọc được có cả hai loại: quay lại nhóm hoặc tái hợp (Black Francis → Pixies) và "
      f"trạng thái sai (Coverdale → Deep Purple). Trạng thái cần mốc thời gian, một cờ là không đủ. Ngoài ra có {ck.get('TACH_NHOM_SOLO(p,g) không có THANH_VIEN(p,g)', 0)} cặp solo không có cạnh thành viên (F18 chưa suy ra hết).")
    w(f"3. **LAP_HANG + TRUC_THUOC → chỉ gộp cho lớp phân tích** (V3). {lt.get('he_so_chong', 0) * 100:.0f}% cặp lập hãng cũng ký với hãng đó, "
      f"nhưng vai khác (chủ ≠ nghệ sĩ; {ck.get('LAP_HANG(x,L) không có TRUC_THUOC(x,L)', 0)} cặp lập hãng mà không phát hành ở đó). Lược đồ "
      "giữ vai trò (một mã + `vai_tro`, hoặc hai mã), lớp người + hãng gộp. **TRANH_CHAP_HANG giữ riêng**: trùng cặp với TRUC_THUOC vì tranh "
      "chấp sinh ra từ hợp đồng, nhưng nghĩa trái dấu.")
    w(f"4. **SANG_TAC, SAN_XUAT_CHO, HOP_TAC → chỉ gộp cho lớp phân tích** (V4). Chồng lớn nhất là SAN_XUAT_CHO × SANG_TAC "
      f"({row.get(('SAN_XUAT_CHO', 'SANG_TAC'), {}).get('giao', '–')} cặp, gần hết cùng chiều): nhà sản xuất kiêm viết bài, hai vai thật trên "
      "cùng sản phẩm. Đề hỏi riêng \"viết cho\" và \"sản xuất cho\", nên lược đồ giữ ba mã; lớp cộng tác vốn đã gộp. HOP_TAC chủ yếu đến từ "
      "`infobox:associated_acts`, là quan hệ yếu hơn hai mã kia.")
    w(f"5. **Nhóm và thành viên: không gộp** (V5a, V5b). Trên lớp cộng tác, co thành viên vào nhóm làm mọi chỉ số nghĩa xấu đi: lợi quốc gia "
      f"{f(lf('V1', 'cong_tac', 'nuoc'))} → {f(lf('V5a', 'cong_tac', 'nuoc'))} / {f(lf('V5b', 'cong_tac', 'nuoc'))}; AMI thể loại "
      f"{f(am('V1', 'cong_tac', 'genre'))} → {f(am('V5a', 'cong_tac', 'genre'))} / {f(am('V5b', 'cong_tac', 'genre'))}; σ giữ bậc "
      f"{f(q('V1', 'cong_tac', 'small_world', 'sigma_giu_bac'), 2)} → {f(q('V5a', 'cong_tac', 'small_world', 'sigma_giu_bac'), 2)} / "
      f"{f(q('V5b', 'cong_tac', 'small_world', 'sigma_giu_bac'), 2)}. TPLT lớn nhất có tăng, nhưng đó là do nối gượng, không phải do có thêm "
      f"thông tin. Ngoại lệ là lớp ảnh hưởng: V5a nâng lợi thể loại {f(lf('V1', 'anh_huong', 'genre'))} → {f(lf('V5a', 'anh_huong', 'genre'))}, "
      "vì câu ảnh hưởng hay nêu tên ban nhạc khi ý là một thành viên (Clapton → Delaney & Bonnie, Marr → \"James Honeyman-Scott of the "
      "Pretenders\"). Điều này cho thấy độ hạt thực thể của TRUYEN_CAM_HUNG chưa chuẩn. Nên xử lý bằng một luật chung ở khâu trích xuất, "
      "không gộp nút.")
    w(f"6. **Hãng mẹ – con: không gộp** (V6, {len(parents)} hãng con nhận ra qua mô tả Wikidata). Lớp người + hãng gần như không đổi: Q "
      f"{f(q('V1', 'hang', 'khong_trong_so', 'leiden_Q'))} → {f(q('V6', 'hang', 'khong_trong_so', 'leiden_Q'))}, lợi thể loại "
      f"{f(lf('V1', 'hang', 'genre'))} → {f(lf('V6', 'hang', 'genre'))}, AMI quốc gia {f(am('V1', 'hang', 'nuoc'))} → {f(am('V6', 'hang', 'nuoc'))}. "
      "Gộp imprint theo nước (Universal Music Japan / France / Mexico) vào tập đoàn làm mất thông tin quốc gia. Nên ghi quan hệ hãng mẹ thành "
      "một cạnh hoặc thuộc tính riêng. Lưu ý: chỉ nhận ra được hãng con có mô tả rõ ràng, nên độ phủ thấp.")
    w(f"7. **TRUYEN_CAM_HUNG tách khỏi lớp xã hội** (V7, giữ như eval_run). Hai lớp gom theo hai trục khác nhau. Lớp cộng tác gom theo thời kỳ "
      f"và quốc gia (lợi thập kỷ hđ {f(lf('V1', 'cong_tac', 'dec_hd'))}, quốc gia {f(lf('V1', 'cong_tac', 'nuoc'))}). Lớp ảnh hưởng gom theo "
      f"thể loại (AMI thể loại {f(am('V1', 'anh_huong', 'genre'))}, lợi quốc gia chỉ {f(lf('V1', 'anh_huong', 'nuoc'))}). Trộn chung (người – "
      f"người, Q {f(q('V1', 'nguoi_nguoi', 'khong_trong_so', 'leiden_Q'))}) làm nhoè trục thời kỳ / quốc gia (lợi {f(lf('V1', 'nguoi_nguoi', 'dec_hd'))}"
      f" / {f(lf('V1', 'nguoi_nguoi', 'nuoc'))}). Hai quan hệ khác nghĩa nên đo riêng. Lớp ảnh hưởng có {conflicts.get('TRUYEN_CAM_HUNG', {}).get('so_cap', 0)} "
      f"cặp hai chiều và {ck.get('TRUYEN_CAM_HUNG(a,b): b bắt đầu hoạt động ≥ 30 năm sau a', 0)} cạnh mà người truyền cảm hứng bắt đầu hoạt động "
      "≥ 30 năm sau người chịu ảnh hưởng. Đây là ứng viên nhầm hướng, cần truy nguyên.")
    w(f"8. **NGUOI_THAN tách khỏi lớp cộng tác** (V8). Gia đình không phải cộng tác. Bỏ nó làm tăng nhẹ lợi thời kỳ / quốc gia "
      f"({f(lf('V1', 'cong_tac', 'dec_hd'))} → {f(lf('V8', 'cong_tac', 'dec_hd'))}, {f(lf('V1', 'cong_tac', 'nuoc'))} → {f(lf('V8', 'cong_tac', 'nuoc'))}), "
      f"giảm nhẹ lợi thể loại ({f(lf('V1', 'cong_tac', 'genre'))} → {f(lf('V8', 'cong_tac', 'genre'))}). σ giữ bậc giảm "
      f"{f(q('V1', 'cong_tac', 'small_world', 'sigma_giu_bac'), 2)} → {f(q('V8', 'cong_tac', 'small_world', 'sigma_giu_bac'), 2)}, vì tam giác "
      f"gia đình trong ban nhạc gia đình ({ck.get('NGUOI_THAN giữa hai thành viên cùng nhóm', 0)} cặp người thân cùng nhóm) đã thổi phồng C. "
      "Chênh lệch nhỏ, nên lý do chính để tách vẫn là nghĩa.")
    w(f"9. **Không bỏ quan hệ thành viên khỏi lớp cộng tác** (V9). Mọi chỉ số nghĩa xấu đi (lợi quốc gia {f(lf('V9', 'cong_tac', 'nuoc'))}, "
      f"AMI thể loại {f(am('V9', 'cong_tac', 'genre'))}, σ giữ bậc {f(q('V9', 'cong_tac', 'small_world', 'sigma_giu_bac'), 2)}). Thành viên là "
      "xương sống của các \"cảnh nhạc\". Tuy vậy, Q của V9 vẫn còn {0}, nên Q không phân biệt được phương án có nghĩa với phương án không."
      .format(f(q('V9', 'cong_tac', 'khong_trong_so', 'leiden_Q'))))
    best = max((v for v in sc if sc[v] is not None), key=lambda v: sc[v], default=None)
    w(f"\n**Phương án nên dùng: V10** (V2 + V3 + V6 + V8). Trong dữ liệu, gộp THANH_VIEN / TACH_NHOM_SOLO thành một quan hệ có trạng thái. Lớp "
      "phân tích gộp LAP_HANG vào gắn-với-hãng. Hãng con được nối với hãng mẹ qua cạnh, không gộp nút. NGUOI_THAN ra khỏi lớp cộng tác. "
      "TRUYEN_CAM_HUNG đo riêng. Nhóm và thành viên giữ riêng. "
      f"Trên lớp cộng tác, V10 có điểm ngữ nghĩa {f(sc.get('V10'))} so với V1 {f(sc.get('V1'))} (cao nhất trong bảng: {best}), Q gần như bằng "
      f"({f(q('V10', 'cong_tac', 'khong_trong_so', 'leiden_Q'))} so với {f(q('V1', 'cong_tac', 'khong_trong_so', 'leiden_Q'))}). Mức chênh này nhỏ, "
      "chưa đủ để coi là khác biệt thật (độ lệch của độ thuần giữa các seed chưa được đo). Vì vậy V10 được chọn vì nghĩa: không đếm trùng một sự kiện, không trộn gia đình vào cộng tác, không "
      "trộn quan hệ trích dẫn vào quan hệ xã hội. Các phương án làm gom cụm tệ đi rõ là V5a, V5b và V9.")
    m = res.get('_manh') or {}
    if m:
        w(f"\n**Mảnh rời.** Lớp cộng tác có {m.get('so_manh')} mảnh ngoài TPLT lớn nhất, cộng {sum(m.get('nut_co_lap', {}).values())} nút "
          "người / nhóm không có cạnh cộng tác nào. Phần lớn mảnh là một ban nhạc với các thành viên, không ai có cạnh sáng tạo ra ngoài (Iron "
          "Maiden, Nightwish, Rammstein, Twice…). Chúng chỉ nối với phần còn lại qua ảnh hưởng hoặc hãng. Đây là thiếu cạnh cộng tác (độ phủ "
          "trích xuất), không phải lỗi tách / gộp, và không phương án tách / gộp nào sửa được.")
    return '\n'.join(L)


def append_runs(ver, stamp, res, engine=None):
    p = REP / 'RUNS.md'
    t = p.read_text(encoding='utf-8') if p.exists() else ''
    L = []
    if '## Thử tách/gộp (17/12)' not in t:
        L.append('\n## Thử tách/gộp (17/12)\n\nMỗi dòng = một phương án của `intl/tach_gop_quan_he.py` trên lớp cộng tác (chỉ số chính); Q là trung bình '
                 '± độ lệch qua seeds; "lợi" = độ thuần − nền xáo nhãn. Báo cáo: `reports/intl/verify/tach_gop_quan_he.md`.\n')
    L.append(f'\n### Thử tách/gộp (17/12) – {stamp} – {ver}' + (f' – small world: {engine}' if engine else '') + '\n')
    L.append('| thời gian | bản | PA | nội dung | nút | cạnh | Q Leiden | Q Louvain | k Leiden | Q Leiden trọng số | lợi thể loại | lợi thập kỷ hđ | '
             'lợi quốc gia | AMI thể loại | TPLT lớn | σ | σ giữ bậc | ω | Q người–người | Q người+hãng |')
    L.append('|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for v, (n, _) in VARIANTS.items():
        if v not in res or 'cong_tac' not in res[v]:
            continue
        r = res[v]['cong_tac']
        u, wt, s = r.get('khong_trong_so', {}), r.get('trong_so', {}), r.get('small_world') or {}
        sem = u.get('ngu_nghia', {})
        qn = (g(res, v, 'nguoi_nguoi', 'khong_trong_so', 'leiden_Q') or [None])[0]
        qh = (g(res, v, 'hang', 'khong_trong_so', 'leiden_Q') or [None])[0]
        L.append(f"| {stamp} | {ver} | {v} | {n} | {r['nut']} | {r['canh']} | {pm(u.get('leiden_Q'))} | {pm(u.get('louvain_Q'))} | "
                 f"{f(u['leiden_k'][0], 1)} | {pm(wt.get('leiden_Q'))} | {f(sem.get('genre', {}).get('loi'))} | {f(sem.get('dec_hd', {}).get('loi'))} | "
                 f"{f(sem.get('nuoc', {}).get('loi'))} | {f(sem.get('genre', {}).get('ami'))} | {f(r['tplt']['ty_le_lon_nhat'])} | "
                 f"{f(s.get('sigma'), 2)} | {f(s.get('sigma_giu_bac'), 2)} | {f(s.get('omega'))} | {f(qn)} | {f(qh)} |")
    with open(p, 'a', encoding='utf-8') as fo:
        fo.write('\n'.join(L) + '\n')

if __name__ == '__main__':
    main()
