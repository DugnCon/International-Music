"""Cụm vụn – root cause of every small fragment and isolated node of an international graph version (read-only).

User rule 17/12: every fragment must have an explained cause, counted by class; fixes are general rules at the stage of origin, never
per-entity patches. This script only reads (data/clean/<ver>, the step files / corpus / candidates / sqlite named by inputs_<ver>.json);
it calls no Wikipedia / Wikidata API and writes only the report.

Layers (undirected, simple):
  (a) whole   every node, every edge
  (b) nguoi   person–person: NGUOI + NHOM_NHAC nodes, every relation between two of them (genre / label never join two people)
  (c) cong_tac collaboration as tach_gop_quan_he V10: THANH_VIEN, TACH_NHOM_SOLO (merged into membership), SAN_XUAT_CHO, SANG_TAC, HOP_TAC
              (NGUOI_THAN out, TRUYEN_CAM_HUNG out)
Isolated node = degree 0 in the layer (for (b), (c) every person / group node of the version counts, also those with no layer edge).

Per isolated node / non-giant component two labels:
  structure (what holds it):  khong_canh (no edge at all) | chi_the_loai_hang (only genre / label) | chi_anh_huong / chi_gia_dinh /
      anh_huong+gia_dinh (only relations outside layer c) | ban+thanh_vien (one group + own members) | nhieu_nhom | gia_dinh |
      sang_tao | anh_huong | tron
  cause (first match, why it has no layer edge to the rest):
      E0 trung_ten          a node of the set has the same normalised name (same kind) as a node outside it (duplicate entity)
      E1 canh_bi_loc:<F>    a step-1/2/3/external/audit edge of a layer relation to an outside node existed and a build filter dropped it
      E2 thieu_nut          a raw layer edge whose other endpoint is not a node of the version
      E3 ung_vien_chua_trich candidate sentence (candidates file, layer hint) pairs it with an outside node, no step-3 / graph edge
                             (sampled + traced with truy_nguyen trace_missing → stage)
      E4 dong_nhac_khong_ung_vien  the corpus co-mentions it (linked) with an outside person / group, but no candidate with a layer hint
      E5 trang_khong_cau    core page without CAREER / STYLE sentences (or no sentence at all)
      E6 ngoai_le_trang     core page of a non-music person (occupations without any music word) – selection issue
      E7 khong_bang_chung   no evidence anywhere in the corpus (mo_rong node never co-mentioned; core page never co-mentioning a node)
Plus: duplicate-entity candidates (normalised name, QID redirect via t2q / redirects), membership years (THANH_VIEN tu / den vs
TACH_NHOM_SOLO year), TRUYEN_CAM_HUNG both directions + chronology check (influencer started ≥ 30 years after the influenced).

Run: python3 intl/cum_vun.py [--version intl_loc_core1_b] [--candidates FILE] [--trace 12] [--seed 0] [--md OUT] [--json OUT]
"""
import argparse
import collections
import csv
import json
import random
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

import networkx as nx

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
csv.field_size_limit(1 << 30)

PEOPLE = {'NGUOI', 'NHOM_NHAC'}
REL_APP = {'INSPIRED_BY': 'TRUYEN_CAM_HUNG', 'PRODUCED': 'SAN_XUAT_CHO', 'LABEL_DISPUTE': 'TRANH_CHAP_HANG', 'LEFT_GROUP_SOLO': 'TACH_NHOM_SOLO',
           'MEMBER_OF': 'THANH_VIEN', 'SIGNED_TO': 'TRUC_THUOC', 'COLLABORATED_WITH': 'HOP_TAC', 'HAS_GENRE': 'THUOC_DONG_NHAC',
           'WROTE_FOR': 'SANG_TAC', 'FOUNDED_LABEL': 'LAP_HANG', 'SPOUSE_OF': 'NGUOI_THAN', 'RELATIVE_OF': 'NGUOI_THAN'}
MEMBER = {'THANH_VIEN', 'TACH_NHOM_SOLO'}
CREATIVE = {'SAN_XUAT_CHO', 'SANG_TAC', 'HOP_TAC'}
CT_RELS = MEMBER | CREATIVE
PP_RELS = CT_RELS | {'TRUYEN_CAM_HUNG', 'NGUOI_THAN'}
GL_RELS = {'THUOC_DONG_NHAC', 'TRUC_THUOC', 'LAP_HANG', 'TRANH_CHAP_HANG'}
LAYERS = {'whole': None, 'nguoi': PP_RELS, 'cong_tac': CT_RELS}
HINTS = {'nguoi': {'INSPIRED_BY', 'PRODUCED', 'WROTE_FOR', 'LEFT_GROUP_SOLO'}, 'cong_tac': {'PRODUCED', 'WROTE_FOR', 'LEFT_GROUP_SOLO'},
         'whole': {'INSPIRED_BY', 'PRODUCED', 'WROTE_FOR', 'LEFT_GROUP_SOLO', 'FOUNDED_LABEL', 'LABEL_DISPUTE'}}
STRUCT_DROP = {'wikidata:P737', 'wikidata:P162', 'wikidata:P86/P676'}
MUSIC_OCC = re.compile(r'(?i)singer|music|compos|song|rapper|guitar|drumm|bass|pian|keyboard|vocal|producer|\bdj\b|disc jockey|conductor|'
                       r'violin|organist|saxo|trumpet|percuss|lyricist|band ?leader|beatbox|turntabl|mc\b|cellist|flaut|harp|accordion|'
                       r'opera|choir|record|orchestr')
LABEL_SUFFIX = re.compile(r'\b(?:records?|recordings|music|musique|entertainment|group|inc|ltd|llc|corp|corporation|company|co|label|'
                          r'international|gmbh|plc|limited|holdings)\b')


def jl(p):
    out = []
    try:
        with open(p, encoding='utf-8') as f:
            for l in f:
                l = l.strip()
                if l:
                    try:
                        out.append(json.loads(l))
                    except ValueError:
                        pass
    except FileNotFoundError:
        pass
    return out


def nid_of(q):
    if not q:
        return q
    if q.startswith(('genre:', 'stub:', 'en:')):
        return q
    if q.startswith('label:'):
        return 'stub:CONG_TY:' + q[len('label:'):]
    if q[:1] == 'Q' and q[1:].isdigit():
        return 'en:' + q
    return q


def norm_name(s, kind):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\s*\([^)]*\)\s*$', '', s)       # disambiguator "(band)", "(American record label)"
    s = s.replace('&', ' and ')
    s = re.sub(r"[^a-z0-9 ]+", ' ', s)
    s = re.sub(r'^the\s+', '', s.strip())
    if kind == 'CONG_TY':
        s = LABEL_SUFFIX.sub(' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def kind_of(t):
    return 'P' if t in PEOPLE else t


def claim_vals(v):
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
        if m and 1000 < int(m.group(1)) < 2100:
            return int(m.group(1))
    return None


def short(t, n=200):
    t = re.sub(r'\s+', ' ', str(t or '')).strip()
    return t if len(t) <= n else t[:n - 1] + '…'


# ------------------------------------------------------------------ load
class Data:
    def __init__(self, ver, cand_path=None):
        self.ver = ver
        d = ROOT / 'data' / 'clean' / ver
        self.dir = d
        self.inputs = json.loads((d / f'inputs_{ver}.json').read_text(encoding='utf-8'))
        F = self.inputs['files']
        self.files = {k: Path(v['path']) for k, v in F.items() if isinstance(v, dict) and v.get('path')}
        self.N = {r['node_id']: r for r in csv.DictReader(open(d / f'nodes_{ver}.csv', encoding='utf-8'))}
        self.E = [e for e in jl(d / f'edges_{ver}.jsonl') if e['src'] in self.N and e['dst'] in self.N and e['src'] != e['dst']]
        self.filters = json.loads((d / f'filters_{ver}.json').read_text(encoding='utf-8')) if (d / f'filters_{ver}.json').exists() else {}
        self.f21 = jl(d / f'f21_moved_{ver}.jsonl')
        cdir = self.files.get('corpus_dir') or self.files['corpus_sentences'].parent
        self.cdir = cdir
        self.arts = {a['qid']: a for a in json.load(open(cdir / 'artists.json', encoding='utf-8'))}
        self.ib = {r['qid']: r for r in jl(cdir / 'infobox.jsonl')}
        src_dir = Path(self.inputs.get('src_dir') or '')
        self.cand_path = Path(cand_path) if cand_path else next(
            (p for p in (src_dir / 'candidates_core1.jsonl', src_dir / 'candidates.jsonl') if p.exists()), None)
        # merges applied by build_graph (step1_alias + step1_merge minus group→person, F20)
        merge = {}
        for k in ('step1_alias', 'step1_merge'):
            if k in self.files and self.files[k].exists():
                merge.update(json.loads(self.files[k].read_text(encoding='utf-8')) or {})
        self.merge = merge
        self.qid2nid = {r['qid']: nid for nid, r in self.N.items() if r.get('qid')}

    def nid(self, q):
        q = self.merge.get(q, q)
        n = nid_of(q)
        return n

    def name(self, n):
        r = self.N.get(n)
        return r['name'] if r else n

    def core(self, n):
        r = self.N.get(n)
        return bool(r) and r.get('qid') in self.arts


def load_raw(D):
    """every step-file edge as (step, app_rel, src_nid, dst_nid, methods, flags, texts, page)"""
    out = []
    for step, key in ((1, 'step1'), (2, 'step2'), (3, 'step3'), (4, 'external'), (5, 'audit')):
        p = D.files.get(key)
        if not p:
            continue
        for e in jl(p):
            r = REL_APP.get(e.get('rel'), e.get('rel'))
            pv = e.get('provenance') or []
            texts = [x.get('text') or x.get('quote') for x in pv if x.get('text') or x.get('quote')] or \
                ([(e.get('attrs') or {}).get('quote')] if (e.get('attrs') or {}).get('quote') else [])
            fl = set()
            if pv and all(x.get('list_hub') for x in pv):
                fl.add('F22')
            if pv and all(x.get('tu_ghi_chu') for x in pv) or 'agent:step3:note' in (e.get('methods') or []):
                fl.add('F23')
            if (e.get('attrs') or {}).get('list_hub') and not any(not x.get('list_hub') for x in pv):
                fl.add('F22')
            out.append({'step': step, 'rel': r, 'raw_rel': e.get('rel'), 'src': D.nid(e.get('src')), 'dst': D.nid(e.get('dst')),
                        'methods': e.get('methods') or [], 'flags': fl, 'texts': texts,
                        'page': next((x.get('page') for x in pv if x.get('page')), None)})
    return out


# relation-word families of a co-mention sentence (E4 sub-cause: which relation the sentence states that no hint covers)
FAMILY = [('hop_tac', re.compile(r'(?i)\bduets?\b|\bfeat(?:uring|ured|\.)|\bcollaborat\w*|\bteam(?:ed)? up\b|\bco-?wr(?:ote|itten|iting)\b|'
                                  r'\b(?:recorded|performed|sang|played|jammed|appeared) (?:\w+ ){0,3}(?:with|alongside)\b|\btogether with\b|\bguest\w*')),
          ('cover', re.compile(r'(?i)\bcover(?:ed|s|ing)?\b|\bversion of\b|\brecorded (?:a |his |her |their )?(?:song|songs) (?:by|of)\b')),
          ('anh_huong', re.compile(r'(?i)\binfluen\w*|\binspir\w*|\bidol\w*|\bheroe?s?\b|\bcompared\b|\bin the style of\b')),
          ('thanh_vien', re.compile(r'(?i)\bmembers?\b|\bjoin(?:ed|s|ing)?\b|\bform(?:ed|ing)?\b(?! (?:a |the )?(?:label|company))|\bbandmates?\b|'
                                    r'\breplac\w+|\bline-?up\b|\bincluded\b|\bsidem[ae]n\b')),
          ('luu_dien', re.compile(r'(?i)\btour\w*|\bopen(?:ed|ing)? for\b|\bsupport(?:ing)? act\b|\bconcert\w*|\bfestival\b')),
          ('san_xuat_sang_tac', re.compile(r'(?i)\bproduc\w*|\bwr(?:ote|itten|iting)\b|\bcompos\w*|\bsongwrit\w*|\barrang\w*|\blyric\w*')),
          ('gia_dinh', re.compile(r'(?i)\b(?:married|wife|husband|son|daughter|father|mother|brother|sister|cousin|nephew|niece|uncle|aunt|'
                                   r'grand\w+|relationship|dating|engaged|divorc\w*)\b')),
          ('giai_bxh', re.compile(r'(?i)\baward\w*|\bgramm\w*|\bchart\w*|\bbillboard\b|\bnominat\w*|\bbest[- ]selling\b|\balongside\b'))]


def family_of(t):
    for f, rx in FAMILY:
        if rx.search(t):
            return f
    return 'khong_tu_quan_he'


def load_sentences(D, P_nodes):
    """per page: kind counts; per person node: co-mentioned person nodes (linked mentions, same sentence) with the sentence ids"""
    kinds = collections.defaultdict(collections.Counter)
    co = collections.defaultdict(dict)        # node → {other: first sentence index}
    mentioned = collections.Counter()
    texts = []
    for s in jl(D.files['corpus_sentences']):
        kinds[s['page']][s['kind']] += 1
        ms = {D.nid(q) for q in (s.get('mentions') or [])}
        pg = D.nid(s['page'])
        ms.add(pg)
        ms = {m for m in ms if m in P_nodes}
        for m in ms:
            mentioned[m] += 1
        if len(ms) > 1:
            i = len(texts)
            texts.append(s['text'])
            for m in ms:
                for o in ms - {m}:
                    subj = pg in (m, o)   # a pair with the page subject (what filter_candidates pairs); else two names in one sentence
                    lst = co[m].setdefault(o, [])
                    if len(lst) < 5:
                        lst.append((i, subj))
    return kinds, co, mentioned, texts


def load_candidates(D):
    by_node = collections.defaultdict(list)
    if not D.cand_path:
        return by_node
    for r in jl(D.cand_path):
        for p in r.get('pairs') or []:
            a, b = D.nid(p['a']), D.nid(p['b'])
            it = {'sid': r.get('sid'), 'page': r['page'], 'text': r['text'], 'kind': r.get('kind'), 'a': a, 'b': b,
                  'hint': set(p.get('hint') or [])}
            by_node[a].append(it)
            by_node[b].append(it)
    return by_node


def norm_txt(t):
    return re.sub(r'\s+', ' ', str(t or '')).strip().lower()


def step3_reader(D):
    """fate of a candidate pair in step 3, over EVERY batch run of data/intl/loc (step3_batches*/lo_<id>.json + step3_results*/kq_<id>*.json;
    the core1 step-3 file also carries results of the older runs via sid_cu), keyed by (page, sentence text, pair) since sids differ
    between runs. f(c, n, o, rels) → chua_vao_lo | trong_lo_chua_co_ket_qua | doc_NONE | doc_quan_he_khac:<R> | doc_ra_quan_he_lop_nhung_mat"""
    B = ROOT / 'data' / 'intl' / 'loc'
    batched, res = set(), collections.defaultdict(set)
    rdirs = [d for d in B.glob('step3_results*') if d.is_dir()]
    nb = 0
    for bd in B.glob('step3_batches*'):
        if not bd.is_dir():
            continue
        for f in bd.glob('lo_*.json'):
            bid = f.stem[3:]
            try:
                items = json.load(open(f, encoding='utf-8'))
            except ValueError:
                continue
            by_sid = {}
            for it in items:
                by_sid[it['sid']] = (it['page'], norm_txt(it['text']))
                for p in it.get('pairs') or []:
                    batched.add((it['page'], norm_txt(it['text']), frozenset((D.nid(p['a']), D.nid(p['b'])))))
                    nb += 1
            for rd in rdirs:
                for rf in list(rd.glob(f'kq_{bid}.json')) + list(rd.glob(f'kq_{bid}_*.json')):
                    try:
                        rows = json.load(open(rf, encoding='utf-8'))
                    except ValueError:
                        continue
                    for r in rows if isinstance(rows, list) else []:
                        if r.get('a') and r.get('b') and r.get('sid') in by_sid:
                            pg, tx = by_sid[r['sid']]
                            rv = r.get('review') or {}
                            res[(pg, tx, frozenset((D.nid(r['a']), D.nid(r['b']))))].add(
                                (r.get('rel') or 'NONE', r.get('confidence') or '', rv.get('rule') or '', rd.name.endswith('_r2')))
    print(f'  bước 3: {len(batched)} (câu, cặp) trong lô, {len(res)} có kết quả', flush=True)

    def fate(c, n, o, rels):
        k = (c['page'], norm_txt(c['text']), frozenset((n, o)))
        if k not in batched and k not in res:
            return 'chua_vao_lo'
        rows = res.get(k, set())
        if not rows:
            return 'trong_lo_chua_co_ket_qua'
        if any(x[3] for x in rows):   # a second-pass review (step3_results_*_r2) supersedes the first reading
            rows = {x for x in rows if x[3]}
        app = {REL_APP.get(x[0], x[0]) for x in rows}
        if app <= {'NONE'}:
            return 'doc_NONE'
        hit = [x for x in rows if rels is None or REL_APP.get(x[0], x[0]) in rels]
        if hit:
            if all(x[1] == 'low' for x in hit):
                return 'doc_ra_nhung_conf_low' + (':' + '/'.join(sorted({x[2] for x in hit if x[2]})) if any(x[2] for x in hit) else '')
            return 'doc_ra_nhung_mat_sau_collect'
        return 'doc_quan_he_khac:' + '/'.join(sorted({x[0] for x in rows} - {'NONE'}))
    return fate


def layer_graph(D, rels):
    G = nx.Graph()
    if rels is None:
        G.add_nodes_from(D.N)
    else:
        G.add_nodes_from(n for n, r in D.N.items() if r['type'] in PEOPLE)
    for e in D.E:
        if rels is not None and (e['rel'] not in rels or D.N[e['src']]['type'] not in PEOPLE or D.N[e['dst']]['type'] not in PEOPLE):
            continue
        if G.has_edge(e['src'], e['dst']):
            G[e['src']][e['dst']]['rels'].add(e['rel'])
        else:
            G.add_edge(e['src'], e['dst'], rels={e['rel']})
    return G


# ------------------------------------------------------------------ classification
def structure(D, G, comp, layer, rels_by_node):
    if len(comp) == 1:
        n = next(iter(comp))
        rs = rels_by_node.get(n, set())
        if not rs:
            return 'khong_canh'
        if layer == 'whole':
            return 'khac'
        pp = rs & PP_RELS
        if not pp:
            return 'chi_the_loai_hang'
        if layer == 'cong_tac':
            o = pp - CT_RELS
            return {frozenset({'TRUYEN_CAM_HUNG'}): 'chi_anh_huong', frozenset({'NGUOI_THAN'}): 'chi_gia_dinh'}.get(frozenset(o), 'anh_huong+gia_dinh')
        return 'khac'
    rs = set()
    for a, b in G.subgraph(comp).edges():
        rs |= G[a][b]['rels']
    ng = sum(1 for x in comp if D.N[x]['type'] == 'NHOM_NHAC')
    if rs <= MEMBER:
        return 'ban+thanh_vien' if ng == 1 else 'nhieu_nhom_thanh_vien'
    if rs <= {'NGUOI_THAN'}:
        return 'gia_dinh'
    if rs <= CREATIVE:
        return 'sang_tao'
    if rs <= {'TRUYEN_CAM_HUNG'}:
        return 'anh_huong'
    if rs <= GL_RELS:
        return 'the_loai_hang'
    if rs & MEMBER and rs - MEMBER <= CREATIVE:
        return 'nhom+sang_tao_noi_bo'
    return 'tron:' + '+'.join(sorted(rs))


class Ctx:
    def __init__(self, D, raw, kinds, co, mentioned, cands, dup_index, texts, s3read):
        self.D, self.raw, self.kinds, self.co, self.mentioned, self.cands, self.dup = D, raw, kinds, co, mentioned, cands, dup_index
        self.texts, self.s3read = texts, s3read
        self._sig = {}
        sq, ec = D.files.get('sqlite_enwiki'), D.files.get('expand_cache_sqlite')
        self._claims = {}
        if sq and sq.exists():
            self._claims = {q: json.loads(j) for q, j in sqlite3.connect(f'file:{sq}?mode=ro', uri=True).execute('select qid, json from claims')}
        self._ec = sqlite3.connect(f'file:{ec}?mode=ro', uri=True) if ec and ec.exists() else None
        self.cand_keys = {(norm_txt(c['text']), frozenset((c['a'], c['b']))) for cs in cands.values() for c in cs}
        self.raw_by = collections.defaultdict(list)
        for i, e in enumerate(raw):
            self.raw_by[e['src']].append(i)
            self.raw_by[e['dst']].append(i)
        self.s3_pairs = {frozenset((e['src'], e['dst'])) for e in raw if e['step'] == 3}
        self.f21_old = collections.defaultdict(list)
        for x in D.f21:
            self.f21_old[D.nid(x['src_cu'])].append(x)
        self.members = {(e['src'], e['dst']) for e in D.E if e['rel'] == 'THANH_VIEN'}
        self.final_pairs = collections.defaultdict(set)
        for e in D.E:
            self.final_pairs[frozenset((e['src'], e['dst']))].add(e['rel'])

    def sig(self, n):
        """Wikidata P31 + P106 signature of a node ('' when unknown)"""
        if n not in self._sig:
            q = self.D.N[n].get('qid')
            cl = self._claims.get(q)
            if cl is None and self._ec is not None and q:
                row = self._ec.execute('select json from ent where qid=?', (q,)).fetchone()
                cl = json.loads(row[0]).get('claims', {}) if row else {}
            cl = cl or {}
            parts = ['|'.join(sorted(map(str, claim_vals(cl.get(p))))) for p in ('P31', 'P106', 'P27', 'P495')]
            y = year_of(claim_vals(cl.get('P569'))) or year_of(claim_vals(cl.get('P571')))
            parts.append(str(y // 10 * 10) if y else '')
            # a bare 'band' P31 alone tells nothing: the signature needs a country or a decade besides P31 / P106
            self._sig[n] = '/'.join(parts) if any(parts[2:]) else ''
        return self._sig[n]

    def lost_reason(self, e):
        """why a raw edge whose both ends are nodes did not become a final edge of its relation"""
        D = self.D
        if e['flags'] & {'F22'}:
            return 'F22_list_hub'
        if e['flags'] & {'F23'}:
            return 'F23_ghi_chu'
        if e['methods'] and set(e['methods']) <= STRUCT_DROP:
            return 'F1_chi_nguon_cau_truc:' + '/'.join(sorted(set(e['methods'])))
        if e['rel'] in ('HOP_TAC', 'SAN_XUAT_CHO') and ((e['src'], e['dst']) in self.members or (e['dst'], e['src']) in self.members):
            return 'F2_thanh_vien_nhom_minh'
        if e['src'] in self.f21_old and any(D.nid(x['dst']) == e['dst'] for x in self.f21_old[e['src']]):
            return 'F21_chuyen_sang_thanh_vien'
        return 'loc_khac(F7/F8/F10/F18/F21/hướng)'

    def evidence(self, S, layer, inside):
        """cause flags of set S (component / singleton) in a layer; inside = nodes considered 'not outside' (S)"""
        D = self.D
        rels = LAYERS[layer]
        hints = HINTS[layer]
        flags, ex = {}, {}
        # E0 duplicate entity
        for n in S:
            r = D.N[n]
            k = (kind_of(r['type']), norm_name(r['name'], r['type']))
            others = [m for m in self.dup.get(k, ()) if m not in inside]
            if not (others and k[1]):
                continue
            # same entity only when nothing tells them apart: same node type and (one side has no QID, or the same Wikidata
            # P31 + P106 signature); otherwise a homonym (Bill Evans pianist / saxophonist) – counted apart, not a cause
            same = [m for m in others if D.N[m]['type'] == r['type'] and
                    (not D.N[m].get('qid') or not r.get('qid') or (self.sig(n) and self.sig(n) == self.sig(m)))]
            key = 'E0_trung_ten' if same else 'E0h_dong_am'
            flags[key] = flags.get(key, 0) + 1
            o = (same or others)[0]
            ex.setdefault(key, f"{r['name']} ({n}) ~ {D.name(o)} ({o})")
        # E1 / E2 raw layer edges to outside
        for n in S:
            for i in self.raw_by.get(n, ()):
                e = self.raw[i]
                if rels is not None and e['rel'] not in rels:
                    continue
                o = e['dst'] if e['src'] == n else e['src']
                if o in inside:
                    continue
                if o not in D.N:
                    flags['E2_thieu_nut'] = flags.get('E2_thieu_nut', 0) + 1
                    ex.setdefault('E2_thieu_nut', f"{D.name(n)} -{e['raw_rel']}- {o} (bước {e['step']})")
                    continue
                if rels is not None and D.N[o]['type'] not in PEOPLE:
                    continue
                if e['rel'] in self.final_pairs.get(frozenset((n, o)), ()):
                    continue   # exists (would have joined) – cannot happen for an outside node; kept for safety
                why = self.lost_reason(e)
                k = 'E1_canh_bi_loc:' + why
                flags[k] = flags.get(k, 0) + 1
                ex.setdefault(k, f"{D.name(e['src'])} -{e['raw_rel']}-> {D.name(e['dst'])} (bước {e['step']}; {short(e['texts'][0] if e['texts'] else ','.join(e['methods']), 120)})")
        # E3 candidates with a layer hint, other side outside and a node
        for n in S:
            for c in self.cands.get(n, ()):
                o = c['b'] if c['a'] == n else c['a']
                if o in inside or o not in D.N or not (c['hint'] & hints):
                    continue
                if layer != 'whole' and D.N[o]['type'] not in PEOPLE:
                    continue
                st = self.s3read(c, n, o, rels)
                k = 'E3_ung_vien_chua_trich:' + (st.split(':')[0] if st.startswith('doc_ra_nhung_conf_low') else st)
                flags[k] = flags.get(k, 0) + 1
                ex.setdefault(k, {'src': c['a'], 'dst': c['b'], 'rel': sorted(c['hint'] & hints)[0], 'page': c['page'], 'text': c['text'],
                                  'doc_buoc3_co_cap': frozenset((n, o)) in self.s3_pairs})
        # E4 co-mention with an outside person node
        fams, mm = collections.Counter(), 0
        fex = {}
        for n in S:
            for o, sids in self.co.get(n, {}).items():
                if o in inside:
                    continue
                for i, subj in sids:
                    if (norm_txt(self.texts[i]), frozenset((n, o))) in self.cand_keys:
                        continue   # this sentence was a candidate for the pair → counted under E3
                    if not subj:
                        mm += 1
                        fex.setdefault('_mm', f'{D.name(n)} ~ {D.name(o)}: {short(self.texts[i], 150)}')
                        continue
                    f = family_of(self.texts[i])
                    fams[f] += 1
                    fex.setdefault(f, f'{D.name(n)} ~ {D.name(o)}: {short(self.texts[i], 150)}')
        if fams:
            best = next((f for f, _ in FAMILY if fams.get(f)), 'khong_tu_quan_he')
            k = 'E4_dong_nhac_khong_ung_vien:' + best
            flags[k] = sum(fams.values())
            ex[k] = fex[best]
        elif mm:
            k = 'E4b_chi_cung_cau_hai_ten_khong_phai_chu_the'
            flags[k] = mm
            ex[k] = fex['_mm']
        # E5 / E6 page
        e6 = []
        for n in S:
            q = D.N[n].get('qid')
            if q in D.arts:
                k = self.kinds.get(q, {})
                occ = D.arts[q].get('occupations') or []
                share = sum(1 for o in occ if MUSIC_OCC.search(o)) / max(1, len(occ))
                ibt = str((D.ib.get(q) or {}).get('infobox') or '').lower()
                # music is a side occupation: no 'Infobox musical artist', < half of P106 are music, none of the first two is music
                if D.N[n]['type'] == 'NGUOI' and 'musical artist' not in ibt and share < 0.5 and not any(MUSIC_OCC.search(o) for o in occ[:2]):
                    e6.append(f"{D.name(n)}: {short(', '.join(occ[:4]), 80)} ({ibt or 'không infobox'})")
                if not (k.get('CAREER', 0) + k.get('STYLE', 0)):
                    flags['E5_trang_khong_cau'] = flags.get('E5_trang_khong_cau', 0) + 1
                    ex.setdefault('E5_trang_khong_cau', f"{D.name(n)}: {dict(k) or 'không câu'}")
        if e6 and len(e6) == sum(1 for n in S if D.N[n].get('qid') in D.arts):   # every core page of the set is a side-musician
            flags['E6_ngoai_le_trang'] = len(e6)
            ex['E6_ngoai_le_trang'] = e6[0]
        return flags, ex


ORDER = ['E0_trung_ten', 'E6_ngoai_le_trang', 'E1_canh_bi_loc', 'E2_thieu_nut', 'E3_ung_vien_chua_trich:chua_vao_lo', 'E3_ung_vien_chua_trich:trong_lo',
         'E3_ung_vien_chua_trich:doc_ra', 'E3_ung_vien_chua_trich:doc_quan_he_khac', 'E5_trang_khong_cau',
         'E4_dong_nhac_khong_ung_vien', 'E3_ung_vien_chua_trich:doc_NONE', 'E4b_chi_cung_cau']


GENERIC = re.compile(r'^(?:list of|lists of)\b|^[a-z][a-z0-9 \-&\'/]*$')


def first_cause(flags, S, D):
    if len(S) == 1 and GENERIC.search(D.name(next(iter(S)))):
        return 'E8_khai_niem_chung_go_thanh_nhom_nguoi'   # 'orchestra', 'big band', 'list of band members of X' typed GROUP / ARTIST
    for k in ORDER:
        hit = [f for f in flags if f.startswith(k)]
        if hit:
            return max(hit, key=lambda f: flags[f])
    tier = 'mo_rong' if all(not D.core(n) for n in S) else 'co_trang'
    return 'E7_khong_bang_chung:' + tier


def analyse_layer(cx, layer, rng):
    D = cx.D
    G = layer_graph(D, LAYERS[layer])
    rels_by_node = collections.defaultdict(set)
    for e in D.E:
        rels_by_node[e['src']].add(e['rel'])
        rels_by_node[e['dst']].add(e['rel'])
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    giant = comps[0]
    rows = []
    for c in comps[1:]:
        st = structure(D, G, c, layer, rels_by_node)
        flags, ex = cx.evidence(c, layer, c)
        cause = first_cause(flags, c, D)
        tier = 'mo_rong' if all(not D.core(n) for n in c) else ('co_trang' if all(D.core(n) for n in c) else 'tron')
        rows.append({'size': len(c), 'nodes': sorted(c, key=lambda x: D.name(x)), 'structure': st, 'cause': cause, 'flags': flags, 'ex': ex,
                     'tier': tier, 'types': collections.Counter(D.N[x]['type'] for x in c)})
    return G, comps, giant, rows


def trace_samples(items, version, k, rng):
    """trace_missing (truy_nguyen) on a sample of E3 items → ROOT_CAUSE per item"""
    if not items or k <= 0:
        return []
    try:
        import truy_nguyen as TN
    except Exception as ex:   # another agent editing it
        return [{'loi': f'truy_nguyen không import được: {ex}'}]
    cx = TN.Ctx(version)
    out = []
    for it in rng.sample(items, min(k, len(items))):
        o = TN.Out(True)
        try:
            src = it['src'][3:] if it['src'].startswith('en:') else it['src']
            dst = it['dst'][3:] if it['dst'].startswith('en:') else it['dst']
            rc, _ = TN.trace_missing(cx, src, it['rel'], dst, it['page'], it['text'], o)
        except Exception as ex:
            rc = f'loi_cong_cu:{type(ex).__name__}:{ex}'
        out.append({**it, 'rc': rc})
    return out


# ------------------------------------------------------------------ duplicates
def duplicates(D, G_whole, giant_whole, cx):
    idx = collections.defaultdict(list)
    for n, r in D.N.items():
        k = (kind_of(r['type']), norm_name(r['name'], r['type']))
        if k[1]:
            idx[k].append(n)
    groups = {k: v for k, v in idx.items() if len(v) > 1}
    # QID redirects: a node name / alias that is an enwiki title (t2q / redirects) resolving to ANOTHER node's QID
    red = []
    con = None
    p = D.files.get('expand_cache_sqlite')
    if p and p.exists():
        con = sqlite3.connect(f'file:{p}?mode=ro', uri=True)
    sq = D.files.get('sqlite_enwiki')
    con2 = sqlite3.connect(f'file:{sq}?mode=ro', uri=True) if sq and sq.exists() else None
    for n, r in D.N.items():
        if r['type'] not in PEOPLE | {'CONG_TY'} or not r.get('qid'):
            continue
        for t in {r['name']}:
            q2 = None
            if con is not None:
                row = con.execute('select qid from t2q where title=?', (t,)).fetchone()
                q2 = row[0] if row else None
            if not q2 and con2 is not None:
                row = con2.execute('select qid from redirects where from_title=?', (t,)).fetchone()
                q2 = row[0] if row else None
            if q2 and q2 != r['qid'] and q2 in D.qid2nid and D.N[D.qid2nid[q2]]['type'] in (PEOPLE if r['type'] in PEOPLE else {'CONG_TY'}):
                red.append((n, D.qid2nid[q2]))
    return groups, red


# ------------------------------------------------------------------ membership years / influence chronology
def start_years(D):
    """first active year per person / group node: infobox years_active, else P571 (group) / P2031, else born + 20"""
    claims = {}
    sq = D.files.get('sqlite_enwiki')
    if sq and sq.exists():
        con = sqlite3.connect(f'file:{sq}?mode=ro', uri=True)
        claims = {q: json.loads(j) for q, j in con.execute('select qid, json from claims')}
    cc = None
    p = D.files.get('expand_cache_sqlite')
    if p and p.exists():
        cc = sqlite3.connect(f'file:{p}?mode=ro', uri=True)
    out = {}
    for n, r in D.N.items():
        if r['type'] not in PEOPLE or not r.get('qid'):
            continue
        q = r['qid']
        ya = (D.ib.get(q) or {}).get('years_active')
        txt = ya.get('text') if isinstance(ya, dict) else ya
        m = re.search(r'\b(1[89]\d\d|20\d\d)s?\b', str(txt or ''))   # '1950s–2015' → 1950
        cl = claims.get(q)
        if cl is None and cc is not None:
            row = cc.execute('select json from ent where qid=?', (q,)).fetchone()
            cl = json.loads(row[0]).get('claims', {}) if row else {}
        cl = cl or {}
        born, formed, ws = year_of(claim_vals(cl.get('P569'))), year_of(claim_vals(cl.get('P571'))), year_of(claim_vals(cl.get('P2031')))
        if m:
            out[n] = (int(m.group(1)), 'infobox')
        elif r['type'] == 'NHOM_NHAC' and formed:
            out[n] = (formed, 'P571')
        elif ws:
            out[n] = (ws, 'P2031')
        elif born and r['type'] == 'NGUOI':   # a group with P569 is a Wikidata error (Caligula's Horse: 1901, century precision)
            out[n] = (born + 20, 'P569+20')
    return out


def quote_of(e, n=260):
    a = e.get('attrs') or {}
    for p in e.get('provenance') or []:
        t = p.get('text') or p.get('quote')
        if t:
            return f"[trang {p.get('page') or p.get('source')}] " + short(t, n)
    if a.get('quote'):
        return short(a['quote'], n)
    return 'chỉ nguồn cấu trúc: ' + ','.join(e.get('methods') or [])


# ------------------------------------------------------------------ report
def md_table(head, rows):
    L = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    for r in rows:
        L.append('| ' + ' | '.join(str(x).replace('|', '/') for x in r) + ' |')
    return L


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--version', default='intl_loc_core1_b')
    ap.add_argument('--candidates')
    ap.add_argument('--trace', type=int, default=12, help='E3 items per layer traced with truy_nguyen (0 = none)')
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--md')
    ap.add_argument('--json')
    ap.add_argument('--notes', help='hand-written md (sample judgements, proposals) inserted after the legend; kept across re-runs')
    a = ap.parse_args()
    rng = random.Random(a.seed)
    D = Data(a.version, a.candidates)
    P_nodes = {n for n, r in D.N.items() if r['type'] in PEOPLE}
    print('đọc step files …', flush=True)
    raw = load_raw(D)
    print('đọc câu corpus …', flush=True)
    kinds, co, mentioned, texts = load_sentences(D, P_nodes)
    cands = load_candidates(D)
    s3read = step3_reader(D)
    dup_index = collections.defaultdict(list)
    for n, r in D.N.items():
        dup_index[(kind_of(r['type']), norm_name(r['name'], r['type']))].append(n)
    cx = Ctx(D, raw, kinds, co, mentioned, cands, dup_index, texts, s3read)
    R = {'version': a.version, 'layers': {}}
    L = [f'# Cụm vụn và nút cô lập – {a.version}', '',
         f'Sinh bởi `intl/cum_vun.py --version {a.version}` (chỉ đọc; không gọi API). Nguồn: `data/clean/{a.version}` + các file trong '
         f'`inputs_{a.version}.json` (step 1/2/3, external, audit, corpus `{D.cdir.name}`), ứng viên `{D.cand_path}`.', '',
         '**Cách đọc.** Mỗi TPLT không lớn nhất và mỗi nút cô lập được gắn 2 nhãn: *cấu trúc* (cái gì đang giữ nó) và *nguyên nhân* '
         '(vì sao không có cạnh của lớp nối ra phần còn lại; quy tắc khớp đầu tiên theo thứ tự E0 → E7, cột "mọi cờ" đếm mọi cờ đúng).', '',
         '| mã | nguyên nhân | khâu gốc |', '|---|---|---|',
         '| E0_trung_ten | một nút của cụm trùng tên chuẩn hoá với một nút ngoài cụm, CÙNG loại nút và không phân biệt được (một bên không có QID, hoặc cùng chữ ký Wikidata P31 + P106 + nước P27/P495 + thập kỷ sinh/lập) | gộp thực thể (step1_alias / F11 / liên kết) |',
         '| (E0h_dong_am) | trùng tên nhưng là người / nhóm khác (khác loại hoặc khác P31/P106) – chỉ ghi cờ, không tính là nguyên nhân | – |',
         '| E1_canh_bi_loc:<F> | có cạnh thô của lớp (step 1/2/3/external/audit) tới nút ngoài, bị bộ lọc build_graph bỏ | build_graph F-cờ |',
         '| E2_thieu_nut | cạnh thô của lớp có đầu kia không phải nút của bản | tập thực thể / build_graph tạo nút |',
         '| E3_ung_vien_chua_trich:<số phận> | câu ứng viên (gợi ý quan hệ của lớp) ghép nó với nút ngoài, không có cạnh; số phận ở bước 3 tra trên MỌI lô '
         '`step3_batches*` + `step3_results*` theo (trang, câu, cặp), bản `_r2` (rà lần 2) thay bản đầu: chua_vao_lo / doc_ra_nhung_conf_low '
         '(đọc ra quan hệ của lớp, rà hạ xuống low → collect bỏ) / doc_ra_nhung_mat_sau_collect / doc_quan_he_khac:<R> / doc_NONE (đọc, nói không có quan hệ) | bước 3 |',
         '| E6_ngoai_le_trang | trang lõi của người mà âm nhạc là nghề phụ (không Infobox musical artist, < ½ P106 là nghề nhạc, 2 nghề đầu không phải nhạc) | chọn trang (select) |',
         '| E5_trang_khong_cau | trang lõi không có câu CAREER / STYLE | build_corpus (cắt mục) |',
         '| E4_dong_nhac_khong_ung_vien | corpus có câu nhắc (liên kết) cùng một người / nhóm ngoài cụm nhưng không thành ứng viên của lớp | filter_candidates (từ khoá) / lược đồ |',
         '| E4b_chi_cung_cau_hai_ten_khong_phai_chu_the | chỉ cùng câu với nút ngoài khi CẢ HAI đều là tên được nhắc (không phải chủ thể trang) – thường là danh sách | (bằng chứng yếu) |',
         '| E8_khai_niem_chung_go_thanh_nhom_nguoi | tên là khái niệm chung chữ thường / trang "list of …" bị gõ GROUP / ARTIST | expand_entities (kiểu thực thể) |',
         '| E7_khong_bang_chung:<tầng> | không có bằng chứng nào trong corpus | dữ liệu nguồn (ngoại vi thật) |', '',
         'Thứ tự khớp: E8 → E0 → E6 → E1 → E2 → E3 (trừ doc_NONE) → E5 → E4 → E3:doc_NONE → E4b → E7. E4 chỉ đếm câu mà một đầu là chủ thể '
         'trang và câu đó KHÔNG là ứng viên của cặp; nhãn con của E4 = họ từ quan hệ của câu (hop_tac > cover > anh_huong > thanh_vien > '
         'luu_dien > san_xuat_sang_tac > gia_dinh > giai_bxh > khong_tu_quan_he).', '']
    if a.notes and Path(a.notes).exists():
        L += [Path(a.notes).read_text(encoding='utf-8').rstrip(), '']
    traces = {}
    summary = {}
    for layer in ('whole', 'nguoi', 'cong_tac'):
        print('lớp', layer, flush=True)
        G, comps, giant, rows = analyse_layer(cx, layer, rng)
        nn = G.number_of_nodes()
        iso = [r for r in rows if r['size'] == 1]
        frag = [r for r in rows if r['size'] > 1]
        sizes = collections.Counter(r['size'] for r in rows)
        info = {'nut': nn, 'canh': G.number_of_edges(), 'tplt': len(comps), 'lon_nhat': len(giant), 'co_lap': len(iso), 'cum_nho': len(frag),
                'nut_trong_cum_nho': sum(r['size'] for r in frag), 'co_trang_trong_lon': sum(1 for n in giant if D.core(n)),
                'co_trang': sum(1 for n in G if D.core(n))}
        info['co_lap_mo_rong'] = sum(1 for r in iso if r['tier'] == 'mo_rong')
        summary[layer] = (collections.Counter(r['cause'] for r in iso), collections.Counter(r['cause'] for r in frag),
                          collections.Counter(r['structure'] for r in iso), len(iso), len(frag))
        R['layers'][layer] = {'info': info, 'rows': [{k: (dict(v) if isinstance(v, collections.Counter) else v) for k, v in r.items()
                                                       if k != 'ex'} | {'ex': {k: v for k, v in r['ex'].items()}} for r in rows]}
        title = {'whole': '(a) Toàn đồ thị', 'nguoi': '(b) Lớp người – người', 'cong_tac': '(c) Lớp cộng tác (V10)'}[layer]
        L += [f'## {title}', '',
              f"{nn} nút, {G.number_of_edges()} cạnh đơn; {len(comps)} TPLT; lớn nhất {len(giant)} ({len(giant) / nn:.1%}); "
              f"{len(iso)} nút cô lập; {len(frag)} cụm nhỏ ≥ 2 nút ({info['nut_trong_cum_nho']} nút; cỡ: "
              + ', '.join(f'{s}×{c}' for s, c in sorted(sizes.items()) if s > 1) + f"). Trang lõi: {info['co_trang_trong_lon']} / "
              f"{info['co_trang']} nằm trong TPLT lớn nhất.", '']
        for part, rr in (('Nút cô lập', iso), ('Cụm nhỏ (≥ 2 nút)', frag)):
            if not rr:
                continue
            # structure × tier
            st = collections.Counter((r['structure'], r['tier']) for r in rr)
            L += [f'### {part} – cấu trúc × tầng nút ({len(rr)})', '']
            L += md_table(['cấu trúc', 'tầng', 'số', 'ví dụ (3)'],
                          [(s, t, c, '; '.join(' + '.join(D.name(x) for x in r['nodes'][:4])
                                               for r in [r for r in rr if (r['structure'], r['tier']) == (s, t)][:3]))
                           for (s, t), c in st.most_common()])
            cs = collections.Counter(r['cause'] for r in rr)
            anyc = collections.Counter()
            for r in rr:
                for f in {re.sub(r':.*', '', f) for f in r['flags']}:
                    anyc[f] += 1
            L += ['', f'### {part} – nguyên nhân (khớp đầu tiên; "mọi cờ" = số mục có cờ đó)', '']
            rows_md = []
            for c, k in cs.most_common():
                exs = []
                for r in [r for r in rr if r['cause'] == c][:3]:
                    nm = ' + '.join(D.name(x) for x in r['nodes'][:3]) + (f' (+{r["size"] - 3})' if r['size'] > 3 else '')
                    key = c if c in r['ex'] else re.sub(r':.*', '', c)
                    e = r['ex'].get(c) or r['ex'].get(key)
                    if isinstance(e, dict):
                        e = f"{D.name(e['src'])} ~{e['rel']}~ {D.name(e['dst'])}: {short(e['text'], 110)}"
                    exs.append(nm + (f' [{short(e, 150)}]' if e else ''))
                rows_md.append((c, k, f'{k / len(rr):.1%}', anyc.get(re.sub(r':.*', '', c), ''), '<br>'.join(exs)))
            L += md_table(['nguyên nhân', 'số', '%', 'mọi cờ', 'ví dụ'], rows_md)
            L += ['', 'Mọi cờ: ' + ', '.join(f'{k} {v}' for k, v in anyc.most_common()), '']
            # cause × structure crosstab
            xt = collections.Counter((r['structure'], re.sub(r':.*', '', r['cause'])) for r in rr)
            sts = [s for s, _ in collections.Counter(r['structure'] for r in rr).most_common()]
            cols = [c for c, _ in collections.Counter(re.sub(r':.*', '', r['cause']) for r in rr).most_common()]
            L += [f'Chéo cấu trúc × nguyên nhân ({part.lower()}):', '']
            L += md_table(['cấu trúc'] + cols, [[s] + [xt.get((s, c), '') for c in cols] for s in sts])
            L += ['']
        # doc_NONE: relation-word family of the example sentence (schema gap vs right rejection)
        dn = collections.Counter(family_of(r['ex'][r['cause']]['text']) for r in rows
                                 if r['cause'] == 'E3_ung_vien_chua_trich:doc_NONE' and isinstance(r['ex'].get(r['cause']), dict))
        if dn:
            L += [f'E3:doc_NONE theo họ từ của câu ví dụ (một câu / mục): ' + ', '.join(f'{k} {v}' for k, v in dn.most_common()) + '.', '']
        R['layers'][layer]['doc_none_ho'] = dict(dn)
        # E3 traces
        e3 = [dict(r['ex'][r['cause']], fate=r['cause'].split(':', 1)[1]) for r in rows
              if r['cause'].startswith('E3_') and isinstance(r['ex'].get(r['cause']), dict)]
        if layer != 'whole' and a.trace and e3:
            print('  truy', min(a.trace, len(e3)), 'mục E3', flush=True)
            tr = trace_samples(e3, a.version, a.trace, rng)
            traces[layer] = tr
            st_ = collections.Counter(str(t.get('rc', t.get('loi'))).split(':')[0] for t in tr)
            L += [f'### E3 – truy nguyên {len(tr)} mục mẫu (truy_nguyen trace_missing)', '',
                  'Theo khâu: ' + ', '.join(f'{k} {v}' for k, v in st_.most_common()), '']
            L += md_table(['cặp', 'gợi ý', 'số phận ở bước 3 (lô / kq core)', 'ROOT_CAUSE truy_nguyen', 'câu'],
                          [(f"{D.name(t['src'])} – {D.name(t['dst'])}", t['rel'], t.get('fate'),
                            f"`{t.get('rc')}`", short(t['text'], 160)) for t in tr if 'src' in t])
            L += ['']
    # ---------------- causes → stage → proposed general fix (counts: isolated / fragments per layer)
    FIX = [('A', 'build_graph: xoá MỌI nút không lõi bậc 0 cuối build (hiện chỉ xoá nút trong `touched`); expand_entities: khái niệm chung chữ '
                  'thường / trang "list of" không được gõ GROUP / ARTIST', lambda c, st: c.startswith('E8') or st == 'khong_canh_mo_rong'),
           ('B', 'Thêm quan hệ văn bản COLLABORATED_WITH (duet / featuring / collaborated / co-wrote / performed–recorded with / guest) và '
                 'MEMBER_OF (joined / formed … with / line-up / replaced / quartet of X) vào filter_candidates.KW + lược đồ đọc bước 3',
            lambda c, st: c.split(':')[-1] in ('hop_tac', 'thanh_vien') and c.startswith('E4_')),
           ('C', 'Câu ứng viên đã đọc, nói NONE (đúng với gợi ý PRODUCED / WROTE_FOR); phần câu có từ cộng tác cũng hết nhờ B',
            lambda c, st: c == 'E3_ung_vien_chua_trich:doc_NONE'),
           ('D', 'F1 bỏ cạnh chỉ có nguồn cấu trúc P162 / P86 / P737: đưa vào hàng đọc lại F16 (đã có recall_queue) và chạy bước 3 delta',
            lambda c, st: c.startswith('E1_canh_bi_loc:F1')),
           ('E', 'F22 câu danh sách hub: chạy cổng 20 mẫu để bật lại (hoặc giữ tắt có lý do)', lambda c, st: c.startswith('E1_canh_bi_loc:F22')),
           ('F', 'Rà lần 2 hạ conf=low (R1 "release not stated" …) → collect bỏ: cho low vào cạnh yếu (attrs.yeu) thay vì bỏ',
            lambda c, st: c.startswith('E3_ung_vien_chua_trich:doc_ra')),
           ('G', 'Chọn trang lõi: bỏ trang người không làm nhạc / trang không có mục CAREER-STYLE (select / build_corpus)',
            lambda c, st: c.startswith(('E5', 'E6', 'E7_khong_bang_chung:co_trang'))),
           ('H', 'Gộp thực thể trùng (stub ↔ QID, cùng chữ ký Wikidata) ở step1_alias / F11', lambda c, st: c.startswith('E0_')),
           ('I', 'Ngoại vi thật (không bằng chứng / chỉ cùng câu danh sách / câu lưu diễn, cover, giải, không từ quan hệ): không sửa dữ liệu; lớp phân tích '
                 'chỉ nên tính nút có ≥ 1 cạnh của lớp', lambda c, st: c.startswith(('E7_khong_bang_chung:mo_rong', 'E4b')) or c.endswith(
                ('khong_tu_quan_he', 'giai_bxh', 'gia_dinh', 'cover', 'san_xuat_sang_tac', 'anh_huong', 'luu_dien')) and c.startswith('E4_')),
           ('J', 'Đúng thiết kế: câu đọc ra quan hệ NGOÀI lớp (INSPIRED_BY trong lớp cộng tác) hoặc bộ lọc F7 / F8 / F10 / F21 / hướng bỏ có lý do',
            lambda c, st: c.startswith(('E3_ung_vien_chua_trich:doc_quan_he_khac', 'E1_canh_bi_loc:loc_khac'))),
           ('K', 'Lẻ: cặp ứng viên chưa vào lô / đầu mút cạnh thô không thành nút (chạy delta bước 3; build_graph tạo nút theo khe)',
            lambda c, st: c.startswith(('E3_ung_vien_chua_trich:chua_vao_lo', 'E3_ung_vien_chua_trich:trong_lo', 'E2_')))]
    L += ['## Tổng hợp: nguyên nhân gốc → khâu → đề xuất chung', '',
          'Số mục theo nguyên nhân khớp đầu tiên (cô lập / cụm nhỏ). Cột "còn lại" = mục chưa vào nhóm nào (để đối chiếu đủ).', '']
    rows_md, cover = [], {}
    for code, txt, pred in FIX:
        cells = []
        for layer in ('whole', 'nguoi', 'cong_tac'):
            ci, cf, _, _, _ = summary[layer]
            ni = sum(v for c, v in ci.items() if pred(c, ''))
            nf = sum(v for c, v in cf.items() if pred(c, ''))
            cells.append(f'{ni} / {nf}')
            for c in list(ci) + list(cf):
                if pred(c, ''):
                    cover.setdefault(layer, set()).add(c)
        rows_md.append((code, txt, *cells))
    rest = []
    for layer in ('whole', 'nguoi', 'cong_tac'):
        ci, cf, _, _, _ = summary[layer]
        left = {c: ci.get(c, 0) + cf.get(c, 0) for c in set(ci) | set(cf) if c not in cover.get(layer, set())}
        rest.append(', '.join(f'{c} {v}' for c, v in sorted(left.items(), key=lambda x: -x[1])) or '0')
    L += [f"Riêng (a): {R['layers']['whole']['info']['co_lap_mo_rong']} nút mở rộng bậc 0 (mọi nguyên nhân) chỉ tồn tại vì build_graph không "
          f"dọn chúng → đề xuất A xoá hết; chúng cũng là {R['layers']['whole']['info']['co_lap_mo_rong']} nút cô lập của (b) và (c).", '']
    L += md_table(['mã', 'đề xuất (khâu)', '(a) toàn đồ thị', '(b) người – người', '(c) cộng tác'], rows_md)
    L += ['', '| còn lại | ' + ' | '.join(rest) + ' |', '']
    R['fix_counts'] = [list(r) for r in rows_md]
    # ---------------- duplicates
    print('trùng thực thể …', flush=True)
    Gw = layer_graph(D, None)
    giant_w = max(nx.connected_components(Gw), key=len)
    groups, red = duplicates(D, Gw, giant_w, cx)
    by_kind = collections.Counter(k[0] for k in groups)
    L += ['## Ứng viên trùng thực thể', '',
          'Cùng tên chuẩn hoá (bỏ dấu, chữ thường, bỏ "(…)" cuối, "the" đầu, dấu câu; hãng còn bỏ Records / Music / Entertainment / Inc …), '
          'cùng nhóm loại (người+nhóm gộp làm một vì Marilyn Manson kiểu tên người = tên nhóm), khác id.', '']
    descr = {}
    sq = D.files.get('sqlite_enwiki')
    if sq and sq.exists():
        descr = {q: d or '' for q, d in sqlite3.connect(f'file:{sq}?mode=ro', uri=True).execute('select qid, descr from labels')}
    PARENT = re.compile(r'(?i)subsidiar|division|umbrella|imprint|\barm of\b|owned by|label group|corporat|conglomerate|multinational')

    def dup_class(kd, v):
        if kd == 'P':
            if len({D.N[x]['type'] for x in v}) > 1:
                return 'nguoi_va_nhom_cung_ten (F20: không gộp)'
            if any(not D.N[x].get('qid') for x in v):
                return 'co_the_trung:stub_va_QID'
            sigs = [cx.sig(x) for x in v]
            if all(sigs) and len(set(sigs)) == 1:
                return 'co_the_trung:cung_chu_ky_wikidata'
            return 'dong_am (khác P31/P106 hoặc thiếu chữ ký)'
        ds = [descr.get(D.N[x].get('qid'), '') for x in v]
        if any(not D.N[x].get('qid') for x in v):
            return 'co_the_trung:stub_va_QID'
        if any(PARENT.search(d) for d in ds):
            return 'me_con (giữ hai nút; V6 nối cạnh)'
        if sum(1 for d in ds if d) >= 2:
            return 'dong_am (mô tả khác nước / thời kỳ)'
        return 'co_the_trung:thieu_mo_ta'
    rows_md = []
    for (kd, nm), v in groups.items():
        pass
    cls = collections.Counter()
    exs = collections.defaultdict(list)
    for (kd, nm), v in sorted(groups.items(), key=lambda kv: -sum(int(D.N[x]['degree']) for x in kv[1])):
        c = dup_class(kd, v)
        cls[(kd, c)] += 1
        if len(exs[(kd, c)]) < 4:
            exs[(kd, c)].append(' / '.join(f"{D.name(x)} ({D.N[x].get('qid') or x}, bậc {D.N[x]['degree']})" for x in v[:3]))
    for (kd, c), n in sorted(cls.items(), key=lambda x: (x[0][0], -x[1])):
        rows_md.append((kd, c, n, '; '.join(exs[(kd, c)])))
    L += md_table(['loại', 'phân loại', 'nhóm', 'ví dụ (bậc cao nhất trước)'], rows_md)
    L += ['', f"Tổng: {sum(by_kind.values())} nhóm trùng tên ({', '.join(f'{k} {v}' for k, v in by_kind.items())}). Chỉ các dòng "
          '`co_the_trung` là ứng viên gộp; `dong_am` là người / hãng khác cùng tên (rủi ro liên kết nhầm, không gộp).', '']
    L += [f'Trùng qua chuyển hướng (tên nút là tiêu đề enwiki trỏ tới QID của nút khác cùng loại; t2q / redirects): {len(red)} cặp. Ví dụ: '
          + '; '.join(f"{D.name(a)} ({a}) → {D.name(b)} ({b})" for a, b in red[:8]), '']
    R['duplicates'] = {'by_kind': dict(by_kind), 'phan_loai': {f'{k[0]}:{k[1]}': v for k, v in cls.items()}, 'groups': {f'{k[0]}:{k[1]}': v for k, v in groups.items()}, 'redirect': red}
    # ---------------- membership years
    tv = [e for e in D.E if e['rel'] == 'THANH_VIEN']
    ts = [e for e in D.E if e['rel'] == 'TACH_NHOM_SOLO']
    cnt = collections.Counter((e['attrs'].get('trang_thai'), e['attrs'].get('tu') is not None, e['attrs'].get('den') is not None) for e in tv)
    src_tu = collections.Counter('|'.join(sorted(m for m in e['methods'])) for e in tv if e['attrs'].get('tu') is not None)
    ts_year = collections.Counter(type(e['attrs'].get('year')).__name__ for e in ts)
    tvk = {(e['src'], e['dst']): e for e in tv}
    both = [(e, tvk.get((e['src'], e['dst']))) for e in ts]
    cmp_ = collections.Counter()
    exs = collections.defaultdict(list)
    for s, m in both:
        y = s['attrs'].get('year')
        y = int(y) if isinstance(y, int) or (isinstance(y, str) and y.isdigit()) else None
        if m is None:
            cmp_['khong_co_THANH_VIEN'] += 1
            continue
        den = m['attrs'].get('den')
        den = int(den) if isinstance(den, int) or (isinstance(den, str) and str(den).isdigit()) else None
        if y is None or den is None:
            cmp_['thieu_nam:' + ('solo' if y is None else '') + ('den' if den is None else '')] += 1
            continue
        k = 'khop' if y == den else ('lech_1' if abs(y - den) == 1 else 'lech')
        cmp_[k] += 1
        if len(exs[k]) < 3:
            exs[k].append(f"{D.name(s['src'])} / {D.name(s['dst'])}: solo {y}, den {den}")
    L += ['## (i) Năm tham gia / rời nhóm', '',
          f'THANH_VIEN: {len(tv)} cạnh. (trạng thái, có tu, có den): ' + ', '.join(f'{k} {v}' for k, v in cnt.most_common()) + '.',
          f'Nguồn của cạnh có `tu`: ' + ', '.join(f'{k} {v}' for k, v in src_tu.most_common(5)) + '.',
          f'TACH_NHOM_SOLO: {len(ts)} cạnh; kiểu attrs.year: ' + ', '.join(f'{k} {v}' for k, v in ts_year.most_common()) + '.',
          'So năm solo (TACH_NHOM_SOLO.year) với THANH_VIEN.den cùng cặp: ' + ', '.join(f'{k} {v}' for k, v in cmp_.most_common()) + '. '
          + ' '.join(f"{k}: " + '; '.join(v) + '.' for k, v in exs.items()), '']
    R['membership'] = {'thanh_vien': {str(k): v for k, v in cnt.items()}, 'tach_nhom_year': dict(ts_year), 'so_sanh': dict(cmp_)}
    # ---------------- influence chronology
    sy = start_years(D)
    inf = [e for e in D.E if e['rel'] == 'TRUYEN_CAM_HUNG']
    ik = {(e['src'], e['dst']): e for e in inf}
    bidir = sorted({tuple(sorted(p)) for p in ik if (p[1], p[0]) in ik})
    late = []
    for e in inf:
        a_, b_ = sy.get(e['src']), sy.get(e['dst'])
        if a_ and b_ and b_[0] - a_[0] >= 30:
            late.append((b_[0] - a_[0], e, a_, b_))
    cov = sum(1 for e in inf if e['src'] in sy and e['dst'] in sy)
    R['influence'] = {'canh': len(inf), 'hai_chieu': len(bidir), 'co_nam_ca_hai': cov, 'nguoi_anh_huong_tre_hon_30': len(late)}
    L += ['## (ii) TRUYEN_CAM_HUNG – hai chiều và thứ tự thời gian', '',
          f'{len(inf)} cạnh (src chịu ảnh hưởng của dst). Cặp có cả hai chiều: {len(bidir)}. Cạnh có năm bắt đầu hoạt động ở cả hai đầu: {cov}; '
          f'trong đó dst (người ảnh hưởng) bắt đầu ≥ 30 năm SAU src: {len(late)} (ứng viên sai hướng). Năm bắt đầu = năm đầu '
          '`years_active` Infobox, else P571 (nhóm), else P2031, else năm sinh + 20.', '']
    rs = random.Random(a.seed)
    L += ['### Mẫu 10 cặp hai chiều', '']
    for p in rs.sample(bidir, min(10, len(bidir))):
        e1, e2 = ik[p], ik[(p[1], p[0])]
        L += [f"- **{D.name(p[0])} ↔ {D.name(p[1])}** (năm {sy.get(p[0], ('?',))[0]} / {sy.get(p[1], ('?',))[0]})",
              f"  - {D.name(e1['src'])} ← {D.name(e1['dst'])} [{','.join(e1['methods'])}]: {quote_of(e1)}",
              f"  - {D.name(e2['src'])} ← {D.name(e2['dst'])} [{','.join(e2['methods'])}]: {quote_of(e2)}"]
    L += ['', '### Mẫu 10 cạnh người ảnh hưởng bắt đầu muộn ≥ 30 năm', '']
    late.sort(key=lambda x: -x[0])
    for gap, e, a_, b_ in rs.sample(late, min(10, len(late))):
        L += [f"- **{D.name(e['src'])}** ({a_[0]} {a_[1]}) chịu ảnh hưởng **{D.name(e['dst'])}** ({b_[0]} {b_[1]}), lệch {gap} năm "
              f"[{','.join(e['methods'])}]: {quote_of(e)}"]
    L += ['']
    R['influence']['mau_hai_chieu'] = [list(p) for p in bidir]
    R['influence']['mau_muon'] = [(g, e['src'], e['dst'], a_, b_, quote_of(e)) for g, e, a_, b_ in late]
    R['traces'] = traces
    md = Path(a.md) if a.md else ROOT / 'reports' / 'intl' / 'verify' / f"cum_vun_{a.version.replace('intl_loc_', '')}.md"
    md.write_text('\n'.join(L) + '\n', encoding='utf-8')
    print('ghi', md)
    if a.json:
        Path(a.json).write_text(json.dumps(R, ensure_ascii=False, default=list, indent=1), encoding='utf-8')
        print('ghi', a.json)


if __name__ == '__main__':
    main()
