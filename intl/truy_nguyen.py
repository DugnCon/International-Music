"""Truy nguyên (root-cause tracing) for the international musicians graph – run THIS FIRST when an edge is wrong, missing, or a gate
fails; count causes by stage, then fix at the stage of origin with a general rule (user rule 17/12: no guessing, no per-entity patch).

Read-only: local files only (no Wikipedia / Wikidata API), sqlite opened with mode=ro, every optional file may be missing or half-written
(a broken jsonl line is skipped and reported). The pipeline modules (filter_candidates, step2_patterns, build_corpus, build_graph) are
imported only for their rules (regexes, rels_of, PageNames, section_kind …); their main() never runs. If one cannot be imported (another
agent is editing it) the stage that needs it says so instead of failing.

Stages (the data flow of intl/, in order):
  a_endpoint  endpoint is not a node of the version (out of set: corpus entity? expand cache? US–UK list?)
  b_sentence  sentence not in the corpus, or its section was excluded (heading + kind from the page wikitext)
  c_linking   endpoint not linked in the sentence (link / redirect / mentions_text / page-name resolution)
  d_candidates pair not a candidate (keyword family, section kind, node types, artist–artist pair budget)
  e_step2     step-2 pattern classes: gate (film / collab / planned …), no match, match with other roles, dropped in add()
  f_step3     never batched / batched but reader NONE / other relation / reversed / low confidence / dropped by a review / collect rule
  g_filter    in a step file but dropped by a build_graph filter (F1–F19 predicates replayed on the edge)
  h_merge     merged or relinked into another id (merge_entities, F5 / F11 relinks, edge_reattach, evidence on another id)
Origins of an existing edge: step1 (Infobox / Wikidata), e_step2 (pattern), f_step3 (reader), external (fetch_external), audit (F19).

Commands (python3 = ~/miniconda3/bin/python3):
  edge SRC REL DST --version V                       lineage of an existing edge
  missing SRC REL DST --page P [--text T] --version V  first stage that loses an expected edge
  batch FILE [--version V] [--bad-only] [--md OUT]   jsonl / json list of edges or misses (gold misses, audit files) → cause table
  fp --version V --rel R [--sample N] [--seed S]     lineage of N sampled edges of one relation (20-sample checks)
  gold --version V [--split dev,test] [--out FILE] [--md OUT]  recompute gold misses / false positives from the graph, then batch them
SRC / DST: QID (Q2831), node id (en:Q2831, stub:…, genre:…), 'name:The Beatles' or a plain name. REL: raw (INSPIRED_BY) or app code
(TRUYEN_CAM_HUNG). --corpus DIR / --step2 FILE / --step3 FILE override the inputs (default: data/clean/V/inputs_V.json, else the step
files of data/intl/loc that best match the version's edges). Every output ends with ROOT_CAUSE=<stage>:<reason> (batch: one per item).
"""
import argparse
import collections
import csv
import importlib
import json
import os
import random
import re
import sqlite3
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'data' / 'intl'
B = D / 'loc'
VER = ROOT / 'reports' / 'intl' / 'verify'
sys.dont_write_bytecode = True   # read-only: no __pycache__ written for the imported pipeline modules
sys.path.insert(0, str(Path(__file__).resolve().parent))
csv.field_size_limit(1 << 30)

REL_APP = {'INSPIRED_BY': 'TRUYEN_CAM_HUNG', 'PRODUCED': 'SAN_XUAT_CHO', 'LABEL_DISPUTE': 'TRANH_CHAP_HANG', 'LEFT_GROUP_SOLO': 'TACH_NHOM_SOLO',
           'MEMBER_OF': 'THANH_VIEN', 'SIGNED_TO': 'TRUC_THUOC', 'COLLABORATED_WITH': 'HOP_TAC', 'HAS_GENRE': 'THUOC_DONG_NHAC',
           'WROTE_FOR': 'SANG_TAC', 'FOUNDED_LABEL': 'LAP_HANG', 'SPOUSE_OF': 'NGUOI_THAN', 'RELATIVE_OF': 'NGUOI_THAN'}
APP_REL = {v: k for k, v in REL_APP.items() if k not in ('SPOUSE_OF', 'RELATIVE_OF')}
TEXT_RELS = ('INSPIRED_BY', 'PRODUCED', 'LABEL_DISPUTE', 'LEFT_GROUP_SOLO', 'WROTE_FOR', 'FOUNDED_LABEL')
GOLD_RELS = {'dev': TEXT_RELS[:4], 'test': TEXT_RELS[:4]}   # test2* splits: all six
WARN = []


# ------------------------------------------------------------------ tolerant readers
def jload(p, default=None):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception as ex:   # half-written by another process
        WARN.append(f'{p}: không đọc được ({type(ex).__name__}: {str(ex)[:80]})')
        return default


def jlines(p):
    out = []
    try:
        with open(p, encoding='utf-8') as f:
            for i, l in enumerate(f):
                l = l.strip()
                if l:
                    try:
                        out.append(json.loads(l))
                    except ValueError:
                        WARN.append(f'{p}:{i + 1}: dòng hỏng (tệp đang ghi?) – bỏ qua')
    except FileNotFoundError:
        pass
    return out


def ro(db):
    """sqlite read-only (never locks a writer, never creates the file)"""
    if not Path(db).exists():
        return None
    try:
        return sqlite3.connect(f'file:{db}?mode=ro', uri=True, timeout=30)
    except sqlite3.Error as ex:
        WARN.append(f'{db}: {ex}')
        return None


def q_all(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error as ex:
        WARN.append(f'sqlite: {ex}')
        return []


_MODS = {}


def mod(name):
    """pipeline module, imported for its rules only; None (and a warning) when it cannot be imported right now"""
    if name not in _MODS:
        try:
            _MODS[name] = importlib.import_module(name)
        except Exception as ex:
            WARN.append(f'không import được intl/{name}.py ({type(ex).__name__}: {str(ex)[:100]}) – tầng dùng nó bị bỏ qua')
            _MODS[name] = None
    return _MODS[name]


def norm_txt(t):
    t = (t or '').replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', t.lower())).strip()


def base(n):
    return re.sub(r'\s*\([^)]*\)\s*$', '', n or '').strip()


def raw_of(nid):
    return nid[3:] if isinstance(nid, str) and nid.startswith('en:') else nid


def node_id(q):
    if not isinstance(q, str):
        return q
    if q.startswith(('genre:', 'stub:', 'en:')):
        return q
    if q.startswith('label:'):
        return 'stub:CONG_TY:' + q[6:]
    if re.fullmatch(r'Q\d+', q):
        return 'en:' + q
    return q


def to_rel(r):
    r = (r or '').strip()
    return APP_REL.get(r, r)


def short(t, n=160):
    t = (t or '').replace('\n', ' ')
    return t if len(t) <= n else t[:n - 1] + '…'


# ------------------------------------------------------------------ context (lazy loads, one per version)
class Ctx:
    def __init__(self, version, corpus=None, step2=None, step3=None):
        self.ver = version
        self.G = ROOT / 'data' / 'clean' / version
        if not self.G.exists():
            sys.exit(f'không có data/clean/{version}')
        self._c = {}
        man = jload(self.G / f'inputs_{version}.json') or {}
        self.manifest = man.get('files') or {}
        self.corpus_dir = Path(corpus) if corpus else (Path(self.manifest['corpus_sentences']['path']).parent
                                                        if self.manifest.get('corpus_sentences') else B / 'corpus')
        self._step2_arg, self._step3_arg = step2, step3
        self.filters = jload(self.G / f'filters_{version}.json') or {}
        self.flags = self.filters.get('flags') or {}

    def lazy(self, k, f):
        if k not in self._c:
            self._c[k] = f()
        return self._c[k]

    # --- graph
    @property
    def nodes(self):
        def ld():
            out = {}
            try:
                for r in csv.DictReader(open(self.G / f'nodes_{self.ver}.csv', encoding='utf-8')):
                    out[r['node_id']] = r
            except FileNotFoundError:
                WARN.append('không có nodes csv')
            return out
        return self.lazy('nodes', ld)

    @property
    def edges(self):
        return self.lazy('edges', lambda: jlines(self.G / f'edges_{self.ver}.jsonl'))

    @property
    def eidx(self):
        def ld():
            by_key, by_txt = collections.defaultdict(list), collections.defaultdict(list)
            for e in self.edges:
                by_key[(e['src'], e['rel'], e['dst'])].append(e)
                for p in e.get('provenance') or []:
                    if p.get('text'):
                        by_txt[norm_txt(p['text'])].append((e, p))
            return by_key, by_txt
        return self.lazy('eidx', ld)

    def rel_goc(self, e):
        return (e.get('attrs') or {}).get('rel_goc') or APP_REL.get(e['rel'], e['rel'])

    def graph_edges(self, src, rel, dst):
        """graph edges for raw ids + raw relation"""
        return [e for e in self.eidx[0].get((node_id(src), REL_APP.get(rel, rel), node_id(dst)), []) if self.rel_goc(e) == rel]

    def name_of(self, q):
        n = self.nodes.get(node_id(q))
        if n:
            return n['name']
        e = self.ents.get(q)
        if e:
            return e['name']
        x = self.expand_ent(q)
        return (x or {}).get('en') or q

    # --- corpus
    @property
    def sents(self):
        return self.lazy('sents', lambda: jlines(self.corpus_dir / 'sentences.jsonl'))

    @property
    def sidx(self):
        def ld():
            by_pt, by_norm, by_page = {}, collections.defaultdict(list), collections.defaultdict(list)
            for i, s in enumerate(self.sents):
                s.setdefault('sid', i)
                by_pt.setdefault((s['page'], s['text']), i)
                by_norm[(s['page'], norm_txt(s['text']))].append(i)
                by_page[s['page']].append(i)
            return by_pt, by_norm, by_page
        return self.lazy('sidx', ld)

    def find_sent(self, page, text):
        """index of the corpus sentence (exact, else same normalized text, else the sentence containing it); with how it matched"""
        by_pt, by_norm, by_page = self.sidx
        if (page, text) in by_pt:
            return by_pt[(page, text)], 'exact'
        n = norm_txt(text)
        if by_norm.get((page, n)):
            return by_norm[(page, n)][0], 'normalized'
        if len(n) >= 30:
            for i in by_page.get(page, []):
                m = norm_txt(self.sents[i]['text'])
                if n in m or (len(m) >= 30 and m in n):
                    return i, 'contained'
        return None, None

    @property
    def ents(self):
        return self.lazy('ents', lambda: {e['qid']: e for e in jlines(self.corpus_dir / 'entities.jsonl')})

    @property
    def arts(self):
        return self.lazy('arts', lambda: {a['qid']: a for a in (jload(self.corpus_dir / 'artists.json') or [])})

    @property
    def title_q(self):
        return self.lazy('title_q', lambda: {a['title']: q for q, a in self.arts.items()})

    @property
    def infobox(self):
        return self.lazy('ib', lambda: {r['qid']: r for r in jlines(self.corpus_dir / 'infobox.jsonl')})

    # --- sqlite + caches
    @property
    def wiki(self):
        return self.lazy('wiki', lambda: ro(D / 'enwiki_intl.sqlite'))

    @property
    def xcache(self):
        return self.lazy('xcache', lambda: ro(D / 'expand' / 'cache.sqlite'))

    def expand_ent(self, q):
        r = q_all(self.xcache, 'SELECT json FROM ent WHERE qid=?', (q,))
        try:
            return json.loads(r[0][0]) if r else None
        except ValueError:
            return None

    def label_of(self, q):
        r = q_all(self.wiki, 'SELECT label FROM labels WHERE qid=?', (q,))
        if r and r[0][0]:
            return r[0][0]
        x = self.expand_ent(q)
        return (x or {}).get('en') or q

    def redirects_to(self, q):
        return [t for (t,) in q_all(self.wiki, 'SELECT from_title FROM redirects WHERE qid=?', (q,))]

    # --- step files of the version
    def _pick(self, kind, pattern):
        """the step file this version was built from: manifest, else the file of data/intl/loc whose edges best cover the version's
        step-<kind> evidence (recall over (src, rel, dst, page, text), ties by precision)"""
        arg = self._step2_arg if kind == 2 else self._step3_arg
        if arg:
            return Path(arg), 'tham số'
        m = self.manifest.get(f'step{kind}')
        if m and m.get('path') and Path(m['path']).exists():
            return Path(m['path']), 'inputs_' + self.ver + '.json'
        want = set()
        for e in self.edges:
            for p in e.get('provenance') or []:
                if p.get('step') == kind and p.get('text'):
                    want.add((raw_of(e['src']), self.rel_goc(e), raw_of(e['dst']), p.get('page'), p['text']))
        best = None
        for f in sorted(B.glob(pattern)):
            if re.search(r'_(ledger|performer_guard|collect)', f.name) or f.suffix != '.jsonl':
                continue
            have = set()
            for e in jlines(f):
                for p in e.get('provenance') or []:
                    if p.get('text'):
                        have.add((e['src'], e['rel'], e['dst'], p.get('page'), p['text']))
            if not have:
                continue
            rec = len(want & have) / max(1, len(want))
            prec = len(want & have) / len(have)
            if best is None or (rec, prec) > best[0]:
                best = ((rec, prec), f)
        if best:
            return best[1], f'tự dò (phủ {best[0][0]:.3f}, chính xác {best[0][1]:.3f} so với bằng chứng bước {kind} của đồ thị)'
        return None, 'không có'

    def stepfile(self, kind):
        def ld():
            if kind == 1:
                f = Path((self.manifest.get('step1') or {}).get('path') or B / 'step1_edges.jsonl')
                how = 'manifest' if self.manifest.get('step1') else 'mặc định'
            elif kind == 'ext':
                f, how = Path((self.manifest.get('external') or {}).get('path') or D / 'external' / 'edges.jsonl'), 'external'
            elif kind == 'audit':
                f = Path((self.manifest.get('audit') or {}).get('path') or VER / 'bo_sung_accepted.jsonl')
                how = 'F19' if self.flags.get('F19') else 'không dùng (bản không có F19)'
                if not self.flags.get('F19'):
                    return None, how, {}, {}
            else:
                f, how = self._pick(kind, f'step{kind}_edges*.jsonl')
            es = jlines(f) if f else []
            by_key, by_txt = {}, collections.defaultdict(set)
            for e in es:
                if kind == 'ext':
                    e.setdefault('methods', ['external'])
                by_key.setdefault((e['src'], e['rel'], e['dst']), e)
                for p in e.get('provenance') or []:
                    t = p.get('text') or p.get('quote')
                    if t:
                        by_txt[norm_txt(t)].add((e['src'], e['rel'], e['dst']))
            return f, how, by_key, by_txt
        return self.lazy(f'step{kind}', ld)

    # --- step 3 batches / results
    @property
    def batches(self):
        def ld():
            idx = collections.defaultdict(list)   # (page, normalized text) → [(bid, item)]
            other = collections.defaultdict(list)
            for f in sorted((B / 'step3_batches').glob('lo_*.json')):
                for it in jload(f) or []:
                    idx[(it['page'], norm_txt(it['text']))].append((f.stem.split('_', 1)[1], it))
            for d in sorted(B.glob('step3_batches_*')):
                # final fix 17/12 (cum_vun_core1_b.md 9): a batch run step3_batches_<tag> whose results exist in step3_results_<tag>
                # (or _<tag>_r2, the second review, which overrides) is a READ run, not "another folder": its pairs were read.
                # TN_ALL_BATCHES=0 = old behaviour (only step3_batches/ counts as read).
                tag = d.name[len('step3_batches_'):]
                read_run = os.environ.get('TN_ALL_BATCHES', '1') != '0' and any((B / f'step3_results_{tag}{x}').is_dir() for x in ('_r2', ''))
                for f in sorted(d.glob('lo_*.json')):
                    b0 = f.stem.split('_', 1)[1]
                    # QA4 #10: a batch is read only when ITS result file exists and parses as a list (a results folder of a run still
                    # being read does not make its unread batches "read"); TN_BATCH_FILE=0 = folder-level rule
                    rb = read_run and (os.environ.get('TN_BATCH_FILE', '1') == '0' or any(
                        isinstance(jload(B / f'step3_results_{tag}{x}' / f'kq_{b0}.json') if (B / f'step3_results_{tag}{x}' / f'kq_{b0}.json').exists()
                                   else None, list) for x in ('_r2', '')))
                    for it in jload(f) or []:
                        (idx if rb else other)[(it['page'], norm_txt(it['text']))].append(
                            (f'{tag}:{b0}' if rb else f'{d.name}/{f.stem}', it))
            return idx, other
        return self.lazy('batches', ld)

    def results(self, bid):
        def ld():
            rows = []
            if ':' in bid:   # tagged run: the _r2 result file replaces the first read of the same batch
                tag, b0 = bid.split(':', 1)
                for d in (f'step3_results_{tag}_r2', f'step3_results_{tag}'):
                    f = B / d / f'kq_{b0}.json'
                    if f.exists():
                        return [{**r, '_file': f'{d}/{f.name}'} for r in jload(f) or []]
                return rows
            for d in ('step3_results', 'step3_results_overlap'):
                for f in sorted((B / d).glob(f'kq_{bid}*.json')):
                    if f.stem == f'kq_{bid}' or f.stem.startswith(f'kq_{bid}_'):
                        for r in jload(f) or []:
                            rows.append({**r, '_file': f'{d}/{f.name}'})
            return rows
        return self.lazy(f'kq:{bid}', ld)

    @property
    def candidates(self):
        def ld():
            out = {}
            for f in sorted(B.glob('candidates*.jsonl')):
                idx = collections.defaultdict(set)
                for r in jlines(f):
                    for p in r.get('pairs') or []:
                        idx[(r['page'], norm_txt(r['text']))].add(frozenset((p['a'], p['b'])))
                out[f.name] = idx
            return out
        return self.lazy('cands', ld)

    # --- reviews
    @property
    def review3(self):
        def ld():
            R = jload(VER / 'review_step3_keys.json') or {}
            items = {x['i']: x for x in jload(VER / 'review_step3.json') or []}
            res = jload(VER / 'review_step3_result.json') or []
            sent = {}
            for r, (k, v) in zip(res, R.items()):
                it = items.get(r.get('i'))
                if it and r.get('quyet_dinh') == v.get('quyet_dinh') and r.get('ly_do') == v.get('ly_do'):
                    sent[k] = (self.title_q.get(it.get('page_title')), it.get('text'))
            return R, sent
        return self.lazy('rv3', ld)

    @property
    def review_delta(self):
        def ld():
            items = jload(VER / 'review_delta.json') or []
            final = {x['id']: x for x in jload(VER / 'review_delta_final.json') or []}
            raw = {}
            for f in 'ABC':
                for x in jload(VER / f'review_delta_result_{f}.json') or []:
                    raw.setdefault(x['id'], {**x, 'reviewer': f})
            idx = collections.defaultdict(list)
            for it in items:
                idx[(it.get('src'), it.get('rel'), it.get('dst'))].append(it)
            ledger = collections.defaultdict(list)
            for f in B.glob('*_ledger.json'):
                for d in (jload(f) or {}).get('decisions') or []:
                    k = d.get('key')
                    if isinstance(k, list) and len(k) == 3:
                        ledger[tuple(k)].append({**d, '_file': f.name})
            return idx, final, raw, ledger
        return self.lazy('rvd', ld)

    @property
    def merges(self):
        def ld():
            m = {}   # node id → (kept node id, why)
            for it in jload(D / 'merge_entities.json') or []:
                for x in it.get('merge_ids') or []:
                    m[x] = (it.get('keep_id'), f"merge_entities {it.get('id')} ({it.get('type')})")
            for f in ('step1_merge.json', 'step1_alias.json'):
                for k, v in (jload(B / f) or {}).items():
                    m.setdefault(node_id(k), (node_id(v), f))
            for x in (self.filters.get('examples') or {}).get('F11') or []:
                m.setdefault(node_id(x.get('tu')), (node_id(x.get('sang')), f"F11 gộp hãng trùng ({x.get('tu_ten')})"))
            reat = jload(D / 'edge_reattach.json') or []
            return m, reat
        return self.lazy('merges', ld)

    @property
    def groups_of(self):
        def ld():
            g = collections.defaultdict(set)
            f, _, by_key, _ = self.stepfile(1)
            for (s, r, d) in by_key:
                if r == 'MEMBER_OF':
                    g[s].add(d)
            for e in self.edges:
                if e['rel'] == 'THANH_VIEN':
                    g[raw_of(e['src'])].add(raw_of(e['dst']))
            return g
        return self.lazy('groups', ld)


# ------------------------------------------------------------------ entity resolution
def resolve_name(cx, x, sent_ents=None):
    """QID / node id for an endpoint given as QID, node id, 'name:…' or a plain name; None when not mappable"""
    if not x:
        return None
    x = x.strip()
    if x.startswith('en:'):
        return x[3:]
    if re.fullmatch(r'Q\d+', x) or x.startswith(('genre:', 'label:', 'stub:')):
        return x
    nm = x[5:] if x.startswith('name:') else x
    low = nm.strip().lower()
    for e in sent_ents or []:
        if e['name'].lower() == low or base(e['name']).lower() == low:
            return e['qid']
    def ld():
        names = collections.defaultdict(set)
        for nid, n in cx.nodes.items():
            names[n['name'].lower()].add(raw_of(nid))
            names[base(n['name']).lower()].add(raw_of(nid))
        for q, e in cx.ents.items():
            names[e['name'].lower()].add(q)
            names[base(e['name']).lower()].add(q)
        return names
    names = cx.lazy('names', ld)
    if len(names.get(low, ())) == 1:
        return next(iter(names[low]))
    for sql in ('SELECT qid FROM redirects WHERE lower(from_title)=?', 'SELECT qid FROM labels WHERE lower(label)=?'):
        r = {q for (q,) in q_all(cx.wiki, sql, (low,))}
        if len(r) == 1 and (node_id(next(iter(r))) in cx.nodes or next(iter(r)) in cx.ents):
            return next(iter(r))
    r = {q for (q,) in q_all(cx.xcache, 'SELECT qid FROM t2q WHERE lower(title)=? OR lower(canon)=?', (low, low)) if q}
    if len(r) == 1 and node_id(next(iter(r))) in cx.nodes:
        return next(iter(r))
    return None


def page_qid(cx, p):
    if not p:
        return None
    if re.fullmatch(r'Q\d+', p):
        return p
    if p.startswith('en:'):
        return p[3:]
    return cx.title_q.get(p) or cx.title_q.get(p.replace('_', ' ')) or resolve_name(cx, p)


def loose_name(cx, x, page, rel, slot):
    """looser mapping of a gold 'name:' endpoint, for diagnosis only: label name without Records / Music … (label side), or a bare
    surname / first name that names exactly one entity linked on the page (gold writes 'Lange' for Robert John "Mutt" Lange)"""
    nm = (x or '')[5:] if (x or '').startswith('name:') else (x or '')
    if not nm:
        return None
    key = lambda n: re.sub(r'(?i)\s*\((?:record )?label\)$|\s+(?:records|recordings|music|music group|entertainment|inc\.?|ltd\.?)$|^the\s+', '', (n or '').strip().lower())
    if slot == 'dst' and rel in ('LABEL_DISPUTE', 'FOUNDED_LABEL', 'SIGNED_TO'):
        hit = {raw_of(nid) for nid, n in cx.nodes.items() if n['type'] == 'CONG_TY' and key(n['name']) == key(nm)}
        if len(hit) == 1:
            return next(iter(hit))
    if slot == 'dst' and rel in ('LABEL_DISPUTE', 'FOUNDED_LABEL', 'SIGNED_TO'):
        lt = cx.lazy('ltq', lambda: {k.lower(): v for k, v in (jload(D / 'types' / 'label_title_qid.json') or {}).items()})
        q = (lt.get(nm.lower()) or {}).get('qid')
        if not q:   # 'BMG' = label title 'BMG Records' without the suffix (as eval_run.name_key)
            qs = {v.get('qid') for t, v in lt.items() if v.get('qid') and key(t) == key(nm)}
            q = next(iter(qs)) if len(qs) == 1 else None
        if q:
            return q
    on_page = {m for i in cx.sidx[2].get(page, []) for m in cx.sents[i].get('mentions') or []} | {page}
    hit = {q for q in on_page if q in cx.ents and nm.lower() in {w.lower() for w in base(cx.ents[q]['name']).split()}}
    if len(hit) == 1 and node_id(next(iter(hit))) in cx.nodes:
        return next(iter(hit))
    # an unlinked link target of the page naming it (out-of-set person: [[Robert John "Mutt" Lange]] → t2q → QID)
    tg = {t for i in cx.sidx[2].get(page, []) for t in cx.sents[i].get('unlinked') or []
          if nm.lower() in {w.strip('"').lower() for w in base(t).split()} or base(t).lower() == nm.lower()}
    # corpora without 'unlinked': a fuller name ending with it in the page text ('Robert John "Mutt" Lange')
    rx = re.compile(r'((?:["“]?[A-Z][\w.\'"”-]*\s+){1,3})' + re.escape(nm) + r'(?![\w-])')
    for i in cx.sidx[2].get(page, []):
        for m in rx.finditer(cx.sents[i]['text']):
            ws = m.group(1).split()
            tg |= {' '.join(ws[k:] + [nm]) for k in range(len(ws))} | {re.sub(r'["“”]', '', ' '.join(ws[k:] + [nm])) for k in range(len(ws))}
    qs = {r[0] for t in tg for r in q_all(cx.xcache, 'SELECT qid FROM t2q WHERE title=?', (t,)) if r[0]}
    if len(qs) == 1:
        return next(iter(qs))
    return None


# ------------------------------------------------------------------ stage helpers
def endpoint_status(cx, q, slot):
    """(ok, reason, evidence) for an endpoint of the graph version"""
    ev = []
    nid = node_id(q)
    if nid in cx.nodes:
        return True, None, ev
    m, _ = cx.merges
    if nid in m:
        return False, f'h_merge:gop_vao:{m[nid][0]}', [f'{nid} được gộp vào {m[nid][0]} ({m[nid][1]})']
    in_ent = cx.ents.get(q)
    st1 = cx.stepfile(1)[2]
    deg1 = sum(1 for k in st1 if q in (k[0], k[2]))
    if in_ent:
        ev.append(f"{q} là thực thể corpus ({in_ent['type']}{', mo_rong' if in_ent.get('mo_rong') else ''}), "
                  f"{deg1} cạnh bước 1, nhưng không phải nút của {cx.ver} → bị bỏ ở build_graph (nút cô lập sau lọc / F13 / F14)")
        return False, 'a_endpoint:thuc_the_corpus_bi_bo_khi_dung_do_thi', ev
    x = cx.expand_ent(q) if re.fullmatch(r'Q\d+', q or '') else None
    usuk = jload(D / 'artists_ext_usuk.json')
    in_usuk = usuk is not None and any(a.get('qid') == q for a in usuk)
    if x:
        cl = x.get('claims') or {}
        occ = [cx.label_of(o) for o in cl.get('P106') or []][:6]
        p31 = [cx.label_of(o) for o in cl.get('P31') or []][:4]
        bc = mod('build_corpus')
        mp = None
        if bc and occ:
            try:
                mp = bool(bc.music_person(occ))
            except Exception:
                mp = None
        ev.append(f"{q} ngoài tập; có trong expand cache: '{x.get('en')}' P31={p31} P106={occ} music_person={mp}"
                  + (' ; trong artists_ext_usuk.json' if in_usuk else (' ; KHÔNG trong artists_ext_usuk.json' if usuk is not None
                                                                         else ' ; artists_ext_usuk.json chưa có')))
        grp = bool(bc and any(bc.GROUP_P31.search(x or '') for x in p31))
        why = 'ngoai_tap_co_trong_expand' + ('_nhom_nhac' if grp else '_nguoi_nhac' if mp else '_khong_phai_nhac' if mp is False else '_khong_ro_nghe')
        return False, f'a_endpoint:{why}', ev
    ev.append(f'{q} ngoài tập, không có trong expand cache' + (' ; có trong artists_ext_usuk.json' if in_usuk else ''))
    return False, 'a_endpoint:ngoai_tap_khong_co_trong_expand', ev


def wikitext_section(cx, page, text):
    """(heading, kind, path) of the page section whose rendered text contains the sentence; kind None = excluded section"""
    bc = mod('build_corpus')
    r = q_all(cx.wiki, 'SELECT wikitext_z FROM pages WHERE qid=?', (page,))
    if not r or bc is None:
        return None
    try:
        import mwparserfromhell as mw
        wt = zlib.decompress(r[0][0]).decode()
    except Exception as ex:
        WARN.append(f'wikitext {page}: {ex}')
        return None
    needle = norm_txt(text)[:70]
    code = mw.parse(re.sub(r'(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->', '', wt), skip_style_tags=True)
    lead = re.split(r'\n==', str(code), 1)[0]
    try:
        if needle and needle in norm_txt(bc.render(lead)[0]):
            return 'LEAD (phần mở đầu)', None, 'lead – build_corpus không đọc phần mở đầu'
    except Exception:
        pass
    stack = []
    label_name = lambda h: len(h.split()) >= 2 and bool(bc.LABEL_STRICT.search(bc.norm(h)))
    for sec in code.get_sections(levels=[2, 3, 4, 5], include_lead=False, flat=True):
        hs = sec.filter_headings()
        if not hs:
            continue
        head, lvl = hs[0].title.strip_code().strip(), hs[0].level
        stack = [x for x in stack if x[0] < lvl]
        parent = stack[-1][1] if stack else None
        try:
            kind = bc.section_kind(head, parent, getattr(bc, 'BUSINESS_ON', True), label_name)
        except TypeError:
            kind = bc.section_kind(head, parent)
        path = ' > '.join([x[2] for x in stack] + [head])
        stack.append((lvl, kind, head))
        body = str(sec).split('\n', 1)[1] if '\n' in str(sec) else ''
        body_t = re.sub(r'(?s)\{\{(?:[^{}]|\{\{[^{}]*\}\})*\}\}', '', body)
        try:
            plain = ' '.join(bc.render(p.strip().lstrip('*#:; '))[0] for p in body_t.split('\n') if p.strip())
        except Exception:
            plain = mw.parse(body_t).strip_code()
        if needle and needle in norm_txt(plain):
            return head, kind, path
        if needle and needle in norm_txt(mw.parse(body).strip_code()):
            return head, kind, path + ' (chỉ thấy trong template / bảng – build_corpus bỏ template và dòng bắt đầu bằng | { !)'
    return None


def link_path(cx, s, q, idx=None):
    """how endpoint q is found in sentence s: page_subject / wikilink[(redirect…)] / mentions_text / page_names / step2_alias / absent"""
    if q == s['page']:
        return 'page_subject'
    tag = ' [nút mở rộng]' if (cx.ents.get(q) or {}).get('mo_rong') or (cx.nodes.get(node_id(q)) or {}).get('mo_rong') == '1' else ''
    if q in (s.get('mentions_text') or []):
        return 'mentions_text' + tag
    if q in (s.get('mentions') or []):
        nm = base(cx.name_of(q))
        if nm and nm.lower() in s['text'].lower():
            return 'wikilink' + tag
        rd = [t for t in cx.redirects_to(q) if t.lower() in s['text'].lower()]
        return (f'wikilink(redirect:{rd[0]})' if rd else 'wikilink(neo_khac_ten)') + tag
    if idx is not None:
        fc = mod('filter_candidates')
        if fc and q in page_names_resolve(cx, fc, s['page'], idx):
            return 'page_names' + tag
    nm = base(cx.name_of(q))
    w = nm.split()
    if nm and nm.lower() in s['text'].lower():
        return 'ten_trong_cau_khong_link' + tag
    if len(w) >= 2 and re.search(r'(?<!\w)' + re.escape(w[-1]) + r'(?!\w)', s['text']):
        return 'step2_alias(ho)' + tag
    return 'khong_co_trong_cau' + tag


def page_names_resolve(cx, fc, page, idx):
    """entities filter_candidates --page-names resolves in sentence idx (replays the page up to it)"""
    key = ('pn', page, idx)
    if key in cx._c:
        return cx._c[key]
    ids = cx.sidx[2].get(page, [])
    ps = [cx.sents[i] for i in ids]
    out = []
    try:
        pn = fc.PageNames(cx.ents)
        if page in cx.ents:
            pn.start_page(page, ps)
            for i, s in zip(ids, ps):
                r = pn.resolve(s)
                if i == idx:
                    out = r
                    break
    except Exception as ex:
        WARN.append(f'PageNames: {ex}')
    cx._c[key] = out
    return out


WEAK_LINK = ('page_names', 'step2_alias', 'khong_co_trong_cau', 'mentions_text', 'wikilink(neo_khac_ten)')   # a full name in the text that is only unlinked is not weak


# ------------------------------------------------------------------ step 2 diagnosis (approximate placeholder text)
def step2_diag(cx, s, rel, src, dst):
    S2 = mod('step2_patterns')
    if S2 is None:
        return [], 'step2_patterns không import được'
    if rel == 'INSPIRED_BY' and s['kind'] == 'DISPUTE':
        return [], 'muc_DISPUTE_chan_INSPIRED_BY'
    if rel != 'INSPIRED_BY' and s['kind'] == 'EARLY':
        return [], 'muc_EARLY_chi_doc_INSPIRED_BY'
    if s['kind'] == 'BUSINESS' and rel not in S2.BUSINESS_RELS:
        return [], 'muc_BUSINESS_chi_doc_FL_DISPUTE'
    page = s['page']
    ents = cx.ents
    al = collections.defaultdict(set)
    for q in {page, src, dst} | set(s.get('mentions') or []):
        if q in ents:
            for a in S2.name_aliases(ents[q], True):
                al[a].add(q)
    if page in ents:
        for a in S2.name_aliases(ents[page], True):
            al[a] = {page}
    local = {a: next(iter(v)) for a, v in al.items() if len(v) == 1}
    ft = S2.fold(s['text'])
    spans = []
    for a in sorted(local, key=len, reverse=True):
        for m in re.finditer(r'(?<![\w-])' + re.escape(a) + r"(?![\w-])", ft):
            if all(m.end() <= x[0] or m.start() >= x[1] for x in spans):
                spans.append((m.start(), m.end(), local[a]))
    spans.sort()
    pieces, buf, pos = [], [], 0
    for b_, e_, q in spans:
        buf.append(ft[pos:b_])
        if q == page:
            buf.append('⟨S⟩')
        else:
            buf.append('⟨%d⟩' % len(pieces)); pieces.append(q)
        pos = e_
    buf.append(ft[pos:])
    T = ''.join(buf)
    tok = lambda t: page if t == 'S' else pieces[int(t)]
    out = []
    gate = None
    if rel == 'PRODUCED' and S2.FILM.search(T):
        gate = 'FILM'
    if rel == 'WROTE_FOR' and (S2.FILM.search(T) or S2.WRITE_COLLAB.search(T)):
        gate = 'FILM' if S2.FILM.search(T) else 'WRITE_COLLAB'
    for P in S2.PATTERNS:
        if P['rel'] != rel:
            continue
        cls = P['cls']
        if gate:
            out.append((cls, 'cong_' + gate)); continue
        if rel == 'PRODUCED' and cls in S2.COLLAB_CLS and S2.COLLAB.search(T):
            out.append((cls, 'cong_COLLAB')); continue
        rx = P.get('rx_fix') or P['rx']
        ms = list(rx.finditer(T))
        if not ms:
            out.append((cls, 'khong_khop')); continue
        best = None
        for m in ms:
            def ids(role):
                r = set()
                for name in re.split(r'[|+]', role):
                    if name in ('SUBJ', 'PAGEGROUP', 'SUBJ_NEAR', 'SUBJ_ALONE', 'OWNER', 'OWNER_AFTER'):
                        r.add(page); continue
                    t = m.groupdict().get(name)
                    if t:
                        r |= {tok(x) for x in re.findall(r'⟨(\d+|S)⟩', t)}
                        if re.search(r'(?i)\b(?:he|she|they|his|her|their|him|them|the band|the group)\b', t):
                            r.add(page)
                return r
            sr, dr = ids(P['src']), ids(P['dst'])
            if src in sr and dst in dr:
                best = 'khop_dung_vai'; break
            if dst in sr and src in dr:
                best = best or 'khop_nguoc_chieu'
            else:
                best = best or ('khop_vai_khac: src=' + ','.join(sorted(cx.name_of(x) for x in sr))[:60] + ' dst=' + ','.join(sorted(cx.name_of(x) for x in dr))[:60])
        if best == 'khop_dung_vai':
            why = None
            if rel == 'PRODUCED' and S2.PLANNED.search(s['text']):
                why = 'du_dinh(PLANNED)'
            elif rel in ('FOUNDED_LABEL', 'WROTE_FOR') and S2.PLANNED_NEW.search(s['text']):
                why = 'du_dinh(PLANNED_NEW)'
            elif rel in ('PRODUCED', 'WROTE_FOR') and (dst in cx.groups_of.get(src, ()) or cx.groups_of.get(src, set()) & cx.groups_of.get(dst, set())):
                why = 'cung_nhom'
            else:
                ts, td = S2.TYPES[rel]
                if (ents.get(src) or {}).get('type') not in ts or (ents.get(dst) or {}).get('type') not in td:
                    why = 'sai_loai_nut'
            best = f'khop_nhung_bo_o_add:{why}' if why else 'khop_dung_vai(xap_xi: lẽ ra bước 2 sinh cạnh – xem tên trong câu / tệp bước 2)'
        out.append((cls, best))
    return out, T


# ------------------------------------------------------------------ build_graph filter replay
ALL_FLAGS = {f: True for f in ('F1', 'F2', 'F3', 'F7', 'F8', 'F9', 'F10', 'F10b', 'F14')}


def replay_filters(cx, rel, src, dst, texts, methods, flags=None, examples=True):
    """which build_graph filter (flag ON in filters_<ver>.json, or `flags`) drops this edge; [] = none of the replayable predicates"""
    BG = mod('build_graph')
    hits = []
    fl = flags if flags is not None else cx.flags
    if BG is None:
        return ['build_graph không import được']
    ex = (cx.filters.get('examples') or {}) if examples else {}
    sn, dn = cx.name_of(src), cx.name_of(dst)
    for k, xs in ex.items():
        for x in xs:
            if x.get('src') in (src, sn) and x.get('dst') in (dst, dn):
                hits.append(f'{k} (có trong ví dụ filters_{cx.ver}.json)')
    if fl.get('F1') and methods and set(methods) <= BG.STRUCT_DROP:
        hits.append('F1 chỉ nguồn cấu trúc P737/P162/wrote_for')
    if fl.get('F2') and rel in ('COLLABORATED_WITH', 'PRODUCED') and (dst in cx.groups_of.get(src, ()) or src in cx.groups_of.get(dst, ())):
        hits.append('F2 thành viên ↔ nhóm mình')
    if fl.get('F3') and rel == 'FOUNDED_LABEL' and not texts:
        hits.append('F3 lập hãng không có câu')
    if rel == 'PRODUCED' and texts:
        if fl.get('F7') and all(BG.clause_has(t, BG.PRODUC, BG.REMIX) for t in texts):
            hits.append('F7 remix / sample')
        if fl.get('F7') and methods and set(methods) == {'pattern:prod_with_producer'} and \
                all(not BG.VERB_OK.search(t) or BG.BAD_VERB.search(t) for t in texts):
            hits.append('F7 "producer X" chỉ là chức danh (động từ biểu diễn)')
        if fl.get('F8') and all(BG.PLANNED.search(t) or BG.UNFINISHED.search(t) for t in texts):
            hits.append('F8 dự định / dở dang')
    if rel == 'LABEL_DISPUTE' and fl.get('F9') and 'external' not in (methods or []):
        if texts and not any(BG.LEGAL.search(t) for t in texts):
            hits.append('F9 không có từ pháp lý / hợp đồng')
        if texts and all(BG.FILM_CTX.search(t) and not BG.MUSIC_CTX.search(t) for t in texts):
            hits.append('F9 ngữ cảnh phim')
        if texts and all(BG.CORP_AFTER.search(t[t.lower().find(base(dn).lower()) + len(base(dn)):] if base(dn).lower() in t.lower() else '')
                         for t in texts):
            hits.append('F9 công ty mẹ (Company / Pictures … sau tên)')
    if rel == 'LEFT_GROUP_SOLO' and fl.get('F10') and texts:
        if all(BG.SOLO_BEFORE.search(t) or (fl.get('F10b') and BG.SOLO_BEFORE_EXT.search(t)) for t in texts):
            hits.append('F10 solo từ trước khi rời')
        elif all(BG.DISBAND.search(t) and not BG.DEPART.search(t) for t in texts):
            hits.append('F10 nhóm tan, người lập / trưởng nhóm (cần kiểm tên nhóm / người lập)')
    if rel in ('SIGNED_TO', 'FOUNDED_LABEL', 'LABEL_DISPUTE') and fl.get('F14'):
        lok = jload(D / 'types' / 'label_ok.json') or {}
        if re.fullmatch(r'Q\d+', dst or '') and dst in lok and not (lok[dst] or {}).get('is_label'):
            hits.append('F14 đích không phải hãng thu âm (label_ok)')
    return hits


# ------------------------------------------------------------------ missing
class Out:
    def __init__(self, quiet=False):
        self.lines, self.quiet = [], quiet

    def __call__(self, *a):
        t = ' '.join(str(x) for x in a)
        self.lines.append(t)
        if not self.quiet:
            print(t)


def trace_missing(cx, src, rel, dst, page, text=None, out=None, sent_ents=None):
    """returns (stage:reason, info). Walks a → h and stops at the first stage that loses the edge."""
    out = out or Out()
    rel = to_rel(rel)
    page_q = page_qid(cx, page)
    s_raw, d_raw = src, dst
    src, dst = resolve_name(cx, src, sent_ents), resolve_name(cx, dst, sent_ents)
    out(f'## missing {s_raw} -[{rel}]-> {d_raw}  | page {page} ({page_q}) | version {cx.ver}')
    if text:
        out(f'   câu: {short(text, 300)}')
    # (a) endpoints
    if src is None or dst is None:
        alt = [loose_name(cx, xr, page_q, rel, slot) if x is None else x for x, xr, slot in ((src, s_raw, 'src'), (dst, d_raw, 'dst'))]
        for x, slot in zip(alt, ('src', 'dst')):
            if x and not endpoint_status(cx, x, slot)[0]:
                ok, why, ev = endpoint_status(cx, x, slot)
                out(f'(a) {slot}: tên gold ánh xạ lỏng → {x} ({cx.name_of(x)}), không phải nút của {cx.ver}')
                for l in ev:
                    out('    ', l)
                return why, {}
        if all(alt):
            out(f'(a) tên gold không khớp tên nút nhưng ánh xạ lỏng được: {s_raw} → {alt[0]} ({cx.name_of(alt[0])}), {d_raw} → {alt[1]} ({cx.name_of(alt[1])})')
            sub = Out(True)
            rc, info = trace_missing(cx, alt[0], rel, alt[1], page_q, text, sub, sent_ents)
            for l in sub.lines[1:]:
                out('    ' + l)
            if rc.startswith('ok:'):
                return 'a_endpoint:ten_gold_khong_khop_ten_nut(cham_diem_sot_nhung_do_thi_co)', info
            return rc, info
    for x, xr, slot in ((src, s_raw, 'src'), (dst, d_raw, 'dst')):
        if x is None:
            nm = (xr or '')[5:] if (xr or '').startswith('name:') else xr
            r = q_all(cx.xcache, 'SELECT qid, canon FROM t2q WHERE lower(title)=? OR lower(canon)=?', ((nm or '').lower(), (nm or '').lower()))
            out(f'(a) {slot} "{xr}" không ánh xạ được sang QID nào của đồ thị / câu'
                + (f'; expand t2q: {r[:3]}' if r else '; không có trong expand t2q'))
            if r and r[0][0]:
                ok, why, ev = endpoint_status(cx, r[0][0], slot)
                for l in ev:
                    out('    ', l)
                return why or 'a_endpoint:ten_khong_anh_xa', {}
            return 'a_endpoint:ten_khong_anh_xa', {}
    for x, slot in ((src, 'src'), (dst, 'dst')):
        ok, why, ev = endpoint_status(cx, x, slot)
        if not ok:
            out(f'(a) {slot} {x} ({cx.name_of(x)}) không phải nút của {cx.ver}')
            for l in ev:
                out('    ', l)
            return why, {}
    out(f'(a) OK: {src} = {cx.name_of(src)} ; {dst} = {cx.name_of(dst)}')
    ge = cx.graph_edges(src, rel, dst)
    if ge:
        tx = norm_txt(text) if text else None
        hit = [p for e in ge for p in e.get('provenance') or [] if tx and (norm_txt(p.get('text')) == tx or tx in norm_txt(p.get('text') or p.get('quote')))]
        if hit or not text:
            out(f'→ cạnh CÓ trong đồ thị ({len(ge[0].get("provenance") or [])} bằng chứng) – không mất. Xem: edge')
            return 'ok:co_trong_do_thi', {}
        out(f'   (cạnh có trong đồ thị nhờ câu khác: {short((ge[0].get("attrs") or {}).get("trich"), 120)}) – vẫn truy cho câu này')
    if not text:
        out('   không có --text: chỉ kiểm được đầu mút / đồ thị')
        return 'absent:khong_co_cau_de_truy', {}
    # (b) sentence
    idx, how = cx.find_sent(page_q, text)
    if idx is None:
        if page_q not in cx.arts:
            dr = jload(cx.corpus_dir / 'dropped.json') or {}
            why = next((k for k, v in dr.items() if cx.name_of(page_q) in v or (page or '') in v), None)
            out(f'(b) trang {page_q} không có trong corpus' + (f' – bị loại: {why}' if why else ''))
            return f'b_sentence:trang_khong_trong_corpus:{why or "khong_ro"}', {}
        sec = wikitext_section(cx, page_q, text)
        if sec is None:
            out('(b) câu không có trong corpus, cũng không tìm thấy trong wikitext của trang (văn bản gold khác bản trang đã tải?)')
            return 'b_sentence:khong_thay_trong_wikitext', {}
        head, kind, path = sec
        out(f'(b) câu không có trong corpus; trong wikitext ở mục "{path}" → kind={kind}')
        if kind is None:
            return f"b_sentence:muc_bi_loai:{re.sub(r'[^\w]+', '_', head)[:40].strip('_')}", {}
        return f'b_sentence:tach_cau_hoac_cau_ngan:{kind}', {}
    s = cx.sents[idx]
    out(f"(b) OK: sid {idx} ({how}) mục \"{s['section']}\" kind={s['kind']}")
    # (c) linking
    lp = {x: link_path(cx, s, x, idx) for x in (src, dst)}
    out(f"(c) liên kết: {cx.name_of(src)}: {lp[src]} ; {cx.name_of(dst)}: {lp[dst]} ; unlinked={s.get('unlinked', [])[:6]}")
    # step outputs for this sentence
    nt = norm_txt(s['text'])
    f2, how2, k2, t2 = cx.stepfile(2)
    f3, how3, k3, t3 = cx.stepfile(3)
    fx, _, kx, tx_ = cx.stepfile('ext')
    fa, _, ka, ta = cx.stepfile('audit')
    key = (src, rel, dst)
    in2, in3 = key in t2.get(nt, ()), key in t3.get(nt, ())
    inx = key in kx and any(norm_txt(p.get('quote') or p.get('text')).find(nt[:60]) >= 0 for p in kx[key].get('provenance') or [])
    ina = key in ta.get(nt, ())
    out(f"   tệp bước 2: {f2.name if f2 else '-'} [{how2}] ; bước 3: {f3.name if f3 else '-'} [{how3}]")
    pair = frozenset((src, dst))
    s_info = {}
    if not (in2 or in3 or inx or ina):
        # what WAS extracted for this sentence about the pair
        other = sorted({f'{k[1]}{"(ngược)" if k[0] == dst else ""}@b{n}' for n, tt in ((2, t2), (3, t3)) for k in tt.get(nt, ())
                        if frozenset((k[0], k[2])) == pair and k != key})
        if other:
            out(f'   cặp đã được trích từ câu này với quan hệ / chiều khác: {other}')
        # (c) loss for step 3: endpoint not linked and not resolved
        weak = [x for x in (src, dst) if lp[x].startswith(('ten_trong_cau_khong_link', 'khong_co_trong_cau', 'step2_alias'))]
        # (d) candidates
        fc = mod('filter_candidates')
        cand_files = {fn for fn, ix in cx.candidates.items() if pair in ix.get((s['page'], nt), set())}
        d_reason = None
        if fc:
            rels = fc.rels_of(s)
            old_cue = getattr(fc, 'CITE_ON', None)
            ty = (cx.ents.get(src) or {}).get('type'), (cx.ents.get(dst) or {}).get('type')
            ta_, tb_ = fc.TYPES.get(rel, (set(), set()))
            subj_pair = s['page'] in (src, dst)
            if rel not in rels:
                kwm = fc.KW[rel].search(s['text']) if rel in fc.KW else None
                if not kwm:
                    d_reason = f'khong_tu_khoa_{rel}'
                else:
                    d_reason = f'muc_{s["kind"]}_chan_{rel}'
            elif not (ty[0] in ta_ and ty[1] in tb_) and not (rel not in fc.ONE_WAY and ty[1] in ta_ and ty[0] in tb_):
                d_reason = f'sai_loai_nut:{ty[0]}-{ty[1]}'
            elif rel == 'LEFT_GROUP_SOLO' and set(ty) != {'ARTIST', 'GROUP'}:
                d_reason = 'solo_can_nguoi_nhom'
            elif not subj_pair:
                if rel != 'INSPIRED_BY' or s['kind'] not in ('STYLE', 'LEGACY'):
                    d_reason = 'cap_nghe_si_nghe_si_chi_cho_INSPIRED_STYLE_LEGACY'
                else:
                    n_subj = sum(1 for m in s.get('mentions') or [] if m in cx.ents)
                    d_reason = f'cap_nghe_si_nghe_si_vuot_ngan_sach_8(chu_the_co_{n_subj}_cap)' if not cand_files else None
            out(f"(d) họ từ khoá của câu: {rels} ; loại {ty} ; cặp chủ thể={subj_pair} ; có trong tệp ứng viên: {sorted(cand_files) or 'không'}"
                + (f' ; luật hiện tại: {d_reason}' if d_reason else ''))
        else:
            out(f"(d) có trong tệp ứng viên: {sorted(cand_files) or 'không'} (filter_candidates không import được)")
        if not cand_files and d_reason is None:
            d_reason = 'khong_trong_tep_ung_vien(luat_hien_tai_cho_qua)' + (':lien_ket_yeu' if weak else '')
        # (e) step 2
        diag, T = step2_diag(cx, s, rel, src, dst)
        if isinstance(T, str) and not diag:
            out(f'(e) bước 2: {T}')
        else:
            cnt = collections.Counter(r.split(':')[0].split('(')[0] for _, r in diag)
            out(f'(e) bước 2 (chữ giữ chỗ xấp xỉ): {short(T, 220)}')
            out(f'    {len(diag)} lớp mẫu {rel}: {dict(cnt)}')
            for cls, r in diag:
                if r != 'khong_khop':
                    out(f'      {cls}: {r}')
        e_reason = None
        if diag:
            rs = [r for _, r in diag]
            e_reason = next((r.split('(')[0] for r in rs if r.startswith('khop_nhung_bo')), None) or \
                next((r.split(':')[0] for r in rs if r.startswith(('khop_nguoc', 'khop_vai'))), None) or \
                next((r for r in rs if r.startswith('cong_')), None) or 'khong_lop_nao_khop'
        elif isinstance(T, str):
            e_reason = T
        # (f) step 3
        idxb, other_b = cx.batches
        items = [(bid, it) for bid, it in idxb.get((s['page'], nt), []) if any(frozenset((p['a'], p['b'])) == pair for p in it['pairs'])]
        oth = [(bid, it) for bid, it in other_b.get((s['page'], nt), []) if any(frozenset((p['a'], p['b'])) == pair for p in it['pairs'])]
        f_reason = None
        if not items:
            any_item = idxb.get((s['page'], nt), [])
            out(f'(f) bước 3: cặp chưa từng vào lô nào' + (f' (câu có trong lô {sorted({b for b, _ in any_item})} với cặp khác)' if any_item else '')
                + (f' ; lô ở thư mục khác: {sorted({b for b, _ in oth})}' if oth else ''))
            if cand_files:
                gold_txt = (page_q, s['text']) in gold_keys()
                f_reason = 'co_ung_vien_nhung_chua_vao_lo' + (':cau_gold' if gold_txt else '')
        else:
            verdicts = []
            for bid, it in items:
                rows = [r for r in cx.results(bid) if frozenset((r.get('a') or r.get('src'), r.get('b') or r.get('dst'))) == pair
                        and (r.get('sid') == it['sid'] or norm_txt(r.get('quote') or '')[:40] in nt)]
                hint = next((p.get('hint') for p in it['pairs'] if frozenset((p['a'], p['b'])) == pair), None)
                if not rows:
                    has_file = bool(cx.results(bid))
                    out(f'(f) lô {bid} (gợi ý {hint}): ' + ('không có dòng kết quả cho cặp' if has_file else f'chưa có kq_{bid}.json'))
                    verdicts.append('lo_chua_doc' if not has_file else 'khong_co_dong_ket_qua')
                for r in rows:
                    v = r.get('rel')
                    out(f"(f) lô {bid} [{r['_file']}] gợi ý {hint}: rel={v} src={cx.name_of(r.get('src')) if r.get('src') else None} "
                        f"conf={r.get('confidence')} note={short(r.get('note'), 120)}")
                    if v == rel and r.get('src') == src and r.get('dst') == dst:
                        verdicts.append('doc_low' if r.get('confidence') == 'low' else 'doc_dung')
                    elif v == rel:
                        verdicts.append('doc_nguoc_chieu')
                    elif v in (None, 'NONE'):
                        verdicts.append('doc_NONE')
                    else:
                        verdicts.append(f'doc_quan_he_khac:{v}')
            order = ['doc_dung', 'doc_low', 'doc_nguoc_chieu', 'doc_quan_he_khac', 'doc_NONE', 'khong_co_dong_ket_qua', 'lo_chua_doc']
            best = min(verdicts, key=lambda v: next((i for i, o in enumerate(order) if v.startswith(o)), 99)) if verdicts else 'khong_ro'
            if best == 'doc_dung':
                # read correctly → lost in collect / review
                R, rsent = cx.review3
                k = f'{src}|{rel}|{dst}'
                rvd_idx, final, raw, ledger = cx.review_delta
                why = []
                if (R.get(k) or {}).get('quyet_dinh') in ('bo', 'dao_chieu'):
                    why.append(f"ra_lan_2:{R[k]['quyet_dinh']} ({short(R[k].get('ly_do'), 80)})")
                for it in rvd_idx.get((src, rel, dst), []):
                    if norm_txt(it.get('text')) == nt:
                        v = final.get(it['id']) or raw.get(it['id']) or {}
                        if v.get('verdict') not in (None, 'keep'):
                            why.append(f"review_delta id {it['id']}: {v.get('verdict')} ({short(v.get('reason'), 80)})")
                if s['kind'] == 'BUSINESS' and rel not in ('FOUNDED_LABEL', 'LABEL_DISPUTE'):
                    why.append('collect:business_chi_giu_FL_DISPUTE')
                if rel in ('PRODUCED', 'WROTE_FOR') and dst in cx.groups_of.get(src, ()):
                    why.append('collect:thanh_vien_nhom_minh')
                for l in why:
                    out('    rà / collect:', l)
                f_reason = ('bo_khi_ra:' + re.sub(r'\W+', '_', why[0].split('(')[0].split(':')[0] if not why[0].startswith('collect') else why[0].split('(')[0]).strip('_')[:50]) if why else 'doc_dung_nhung_khong_co_trong_tep_buoc3(tep_cu_hon_lo?)'
            else:
                f_reason = best
        # first stage that loses it: a batched pair is a step-3 outcome; else an endpoint filter_candidates cannot see (not linked,
        # not resolved by --page-names) is a linking loss; else the candidate rules; else a candidate that never reached a batch
        if items:
            stage = f'f_step3:{f_reason}'
        elif cand_files and not weak:
            stage = f'f_step3:{f_reason or "co_ung_vien_nhung_chua_vao_lo"}'
        elif any(lp[x].startswith('khong_co_trong_cau') for x in (src, dst)):
            stage = 'c_linking:dau_mut_khong_co_trong_cau(dai_tu/ten_khac)'
        elif weak:
            stage = f'c_linking:{lp[weak[0]].split("(")[0].split(" ")[0]}'
        elif d_reason and not d_reason.startswith('khong_trong_tep_ung_vien'):
            stage = f'd_candidates:{d_reason}'
        else:   # rules let it through (linked / page-name resolved) but no batch has it: the candidate file of that run is gone
            gold_txt = (page_q, s['text']) in gold_keys()
            stage = 'f_step3:co_ung_vien_nhung_chua_vao_lo' + (':cau_gold' if gold_txt else '')
        out(f'   bước 2: {e_reason}')
        s_info = {'e': e_reason}
        return stage, s_info
    # extracted by some step → (h) relinked / merged, else (g) filter
    srcs = [n for n, v in ((2, in2), (3, in3), ('ngoài', inx), ('audit', ina)) if v]
    out(f'(e/f) ĐÃ trích ở bước {srcs}')
    _, by_txt = cx.eidx
    alt = [(e, p) for e, p in by_txt.get(nt, []) if cx.rel_goc(e) == rel and (raw_of(e['src']) in (src, dst) or raw_of(e['dst']) in (src, dst))]
    for e, p in alt:
        a_, b_ = raw_of(e['src']), raw_of(e['dst'])
        if (a_, b_) != (src, dst):
            how = (e.get('attrs') or {}).get('doi_hang_tu')
            out(f"(h) câu này nằm trên cạnh {cx.name_of(a_)} -[{e['rel']}]-> {cx.name_of(b_)}" + (f' (F5 đổi hãng từ {how})' if how else ''))
            if (a_, b_) == (dst, src):
                return 'h_merge:dao_chieu_o_build_graph_hoac_ra_lan_2', {}
            return f"h_merge:noi_lai:{'F5' if how else 'id_khac'}", {}
    m, reat = cx.merges
    for x in (src, dst):
        if node_id(x) in m:
            out(f'(h) {x} gộp vào {m[node_id(x)][0]} ({m[node_id(x)][1]})')
            return 'h_merge:gop_nut', {}
    se = (k2.get(key) or k3.get(key) or kx.get(key) or ka.get(key) or {})
    texts = [p.get('text') or p.get('quote') for k_ in (k2, k3, kx, ka) for p in (k_.get(key) or {}).get('provenance') or [] if p.get('text') or p.get('quote')]
    hits = replay_filters(cx, rel, src, dst, texts, se.get('methods'))
    out(f'(g) build_graph: ' + ('; '.join(hits) if hits else 'không vị từ lọc nào phát lại khớp (cần chạy lại build_graph tắt từng cờ)'))
    return f"g_filter:{hits[0].split(' ')[0] if hits else 'khong_ro'}", {}


_GOLD_KEYS = None


def gold_keys():
    global _GOLD_KEYS
    if _GOLD_KEYS is None:
        _GOLD_KEYS = set()
        for f in (D / 'gold').glob('*_todo.json'):
            _GOLD_KEYS |= {(x['page'], x['text']) for x in jload(f) or []}
    return _GOLD_KEYS


# ------------------------------------------------------------------ edge lineage
def trace_edge(cx, src, rel, dst, out=None):
    out = out or Out()
    rel = to_rel(rel)
    s0, d0 = src, dst
    src, dst = resolve_name(cx, src), resolve_name(cx, dst)
    out(f'## edge {s0} -[{rel}]-> {d0} | version {cx.ver}')
    if src is None or dst is None:
        out('   không ánh xạ được tên → QID')
        return 'absent:ten_khong_anh_xa', {}
    ge = cx.graph_edges(src, rel, dst)
    if not ge:
        rev = cx.graph_edges(dst, rel, src)
        out(f'   cạnh KHÔNG có trong {cx.ver}' + (' (có cạnh ngược chiều)' if rev else '') + ' → dùng lệnh missing với --page / --text')
        m, _ = cx.merges
        for x in (src, dst):
            if node_id(x) in m:
                out(f'   (h) {x} gộp vào {m[node_id(x)][0]} ({m[node_id(x)][1]})')
                return 'h_merge:gop_nut', {}
        return 'absent:khong_co_trong_do_thi' + (':co_canh_nguoc' if rev else ''), {}
    e = ge[0]
    at = e.get('attrs') or {}
    out(f"   tệp bước 2: {cx.stepfile(2)[0]} [{cx.stepfile(2)[1]}] ; bước 3: {cx.stepfile(3)[0]} [{cx.stepfile(3)[1]}]")
    out(f"   {cx.name_of(src)} ({src}) -[{e['rel']} / {rel}]-> {cx.name_of(dst)} ({dst}) ; methods={e.get('methods')} buoc={at.get('buoc')}")
    flags = {k: at[k] for k in ('yeu', 'doi_hang_tu', 'ra_lan_2', 'tu_ghi_chu', 'list_hub', 'confidence', 'detail', 'year') if at.get(k) is not None}
    if flags:
        out(f'   attrs: {flags}')
    f2, _, k2, _ = cx.stepfile(2)
    f3, _, k3, _ = cx.stepfile(3)
    origins, weak = [], []
    n_text = 0
    for i, p in enumerate(e.get('provenance') or []):
        st = p.get('step')
        if st == 1 or (st is None and p.get('source', '').startswith(('wikidata', 'infobox'))):
            srcn = p.get('source')
            ib = ''
            if str(srcn).startswith('infobox:'):
                fld = srcn.split(':', 1)[1]
                row = (cx.infobox.get(p.get('page') or src) or {}).get(fld) or {}
                ib = f" | Infobox {fld}: {short(row.get('text'), 100)} targets={row.get('targets', [])[:5]}"
            out(f'  [{i}] bước 1 {srcn}' + (f" qid={p.get('qid')}" if p.get('qid') else '') + ib)
            origins.append(f'step1:{srcn}')
            continue
        if st == 4 or p.get('url'):
            out(f"  [{i}] ngoài (fetch_external) {p.get('source')} {p.get('url')}\n       \"{short(p.get('quote') or p.get('text'), 240)}\"")
            js = [j for j in jlines(D / 'external' / 'judgments.jsonl') if j.get('rel') == rel and (j.get('quote') or '')[:80] in (p.get('quote') or '')
                  and j.get('quote')]
            if js:
                out(f"       phán quyết: cid={js[0].get('cid')} ok={js[0].get('ok')} note={short(js[0].get('note'), 100)}")
            origins.append('external:' + str(p.get('source') or '?').replace('external:', ''))
            continue
        n_text += 1
        pg, tx = p.get('page'), p.get('text')
        idx, how = cx.find_sent(pg, tx) if tx else (None, None)
        s = cx.sents[idx] if idx is not None else None
        sec = f"mục \"{s['section']}\" kind={s['kind']}" if s else 'câu không còn trong corpus hiện tại'
        meth = ''
        if st == 2:
            se = k2.get((src, rel, dst)) or {}
            meth = ' lớp ' + ','.join(m for m in se.get('methods') or e.get('methods') or [] if m.startswith('pattern:'))
        out(f"  [{i}] bước {st}{meth} | trang {cx.name_of(pg)} | {sec}\n       \"{short(tx, 300)}\"")
        lps = {}
        if s:
            for x in (src, dst):
                lps[x] = link_path(cx, s, x, idx)
            out(f'       liên kết: {cx.name_of(src)}: {lps[src]} ; {cx.name_of(dst)}: {lps[dst]} ; số thực thể trong câu: {len(s.get("mentions") or [])}')
        if st == 3 or p.get('lo'):
            lo = p.get('lo')
            rows = [r for r in cx.results(lo) if r.get('src') == src and r.get('dst') == dst and r.get('rel') == rel] if lo else []
            rows = [r for r in rows if r.get('sid') == p.get('sid')] or rows
            for r in rows[:2]:
                out(f"       lô {lo} [{r['_file']}] conf={r.get('confidence')} detail={short(r.get('detail'), 60)} note={short(r.get('note'), 140)}")
            if lo and not rows:
                out(f'       lô {lo}: không thấy dòng kết quả khớp (sửa tay / hậu xử lý?)')
            origins.append(f"f_step3:reader:{p.get('confidence') or (rows[0].get('confidence') if rows else '?')}"
                           + (':cau_liet_ke' if s and len(s.get('mentions') or []) >= 6 else ''))
        elif st == 2:
            origins.append('e_step2:pattern:' + (meth.strip().split(' ')[-1].split(',')[0].replace('pattern:', '') or '?'))
        elif st == 5:
            origins.append('audit:bo_sung')
        else:
            origins.append(f'step{st}')
        if lps and any(any(lps[x].startswith(w) for w in WEAK_LINK) for x in (src, dst)):
            weak.append(next(lps[x] for x in (src, dst) if any(lps[x].startswith(w) for w in WEAK_LINK)))
    # second-pass reviews
    R, rsent = cx.review3
    k = f'{src}|{rel}|{dst}'
    if k in R:
        out(f"   rà lần 2 (review_step3_keys): {R[k].get('quyet_dinh')} – {short(R[k].get('ly_do'), 120)}"
            + (f' | câu: {short(rsent[k][1], 80)}' if k in rsent else ' | áp cả cạnh'))
    idx_d, final, raw, ledger = cx.review_delta
    for it in idx_d.get((src, rel, dst), []):
        v = final.get(it['id']) or {}
        r_ = raw.get(it['id']) or {}
        out(f"   review_delta id {it['id']} (lô {it.get('lo')}, sid {it.get('sid')}): final={v.get('verdict')} raw[{r_.get('reviewer')}]={r_.get('verdict')} – {short(v.get('reason') or r_.get('reason'), 110)}")
    for d in ledger.get((src, rel, dst), [])[:4]:
        out(f"   hậu xử lý ({d['_file']}): {d.get('ap_dung')} id={d.get('id')} – {short(d.get('reason'), 100)}")
    # filters that touched it
    touched = []
    if at.get('yeu'):
        touched.append('F4 hãng chỉ có P264 (yeu)')
    if at.get('doi_hang_tu'):
        touched.append(f"F5 đổi hãng từ {at['doi_hang_tu']}")
    for kx_, xs in (cx.filters.get('examples') or {}).items():
        for x in xs:
            if (x.get('src') in (src, cx.name_of(src)) or x.get('tu') in (dst,) or x.get('sang') in (dst,)) and \
                    (x.get('dst') in (dst, cx.name_of(dst), None) or x.get('sang') == dst):
                touched.append(f'{kx_} (ví dụ trong filters_{cx.ver}.json)')
    se3 = k3.get((src, rel, dst)) or {}
    se2 = k2.get((src, rel, dst)) or {}
    st_m = set(se2.get('methods') or []) | set(se3.get('methods') or [])
    if not touched:
        touched.append('không cờ lọc nào ghi trên cạnh' + (f' (bản có cờ: {sorted(k for k, v in cx.flags.items() if v)})' if cx.flags else ''))
    out('   lọc build_graph: ' + '; '.join(dict.fromkeys(touched)))
    texts = [p.get('text') or p.get('quote') for p in e.get('provenance') or [] if p.get('step') in (2, 3, 4, 5) and (p.get('text') or p.get('quote'))]
    now = replay_filters(cx, rel, src, dst, texts, [m for m in e.get('methods') or []], ALL_FLAGS, examples=False)
    if now:
        out('   phát lại luật lọc của build_graph HIỆN TẠI trên bằng chứng này: ' + '; '.join(now) + ' (bản mới hơn có thể đã bỏ cạnh)')
    # node type evidence
    for x in (src, dst):
        n = cx.nodes.get(node_id(x)) or {}
        en = cx.ents.get(x) or {}
        cl = {}
        r = q_all(cx.wiki, 'SELECT json FROM claims WHERE qid=?', (x,))
        if r:
            try:
                cl = {p: [(v.get('v') or {}).get('id') if isinstance(v, dict) else v for v in vs] for p, vs in json.loads(r[0][0]).items()}
            except Exception:
                cl = {}
        else:
            xe = cx.expand_ent(x) if re.fullmatch(r'Q\d+', x or '') else None
            cl = (xe or {}).get('claims') or {}
        p31 = [cx.label_of(o) for o in (cl.get('P31') or []) if isinstance(o, str)][:3]
        p106 = [cx.label_of(o) for o in (cl.get('P106') or []) if isinstance(o, str)][:4]
        out(f"   nút {x} {n.get('name')}: type={n.get('type')} subtypes={n.get('subtypes')} nhóm={n.get('node_group')} mo_rong={n.get('mo_rong')}"
            f" | corpus={en.get('type')}{' (mo_rong)' if en.get('mo_rong') else ''} | P31={p31} P106={p106}")
    # origin = the earliest stage that emitted the edge (step 2 before step 3 before external …); a weak link path present in EVERY
    # sentence is appended as a flag (it is a risk, not a proven cause – a verdict WRONG_ENTITY in batch turns it into c_linking)
    pri = sorted(origins, key=lambda o: ('e_step2' not in o, 'f_step3' not in o, 'external' not in o, o))
    rc = pri[0] if pri else 'khong_ro'
    wk = weak[0].split(' ')[0] if weak and n_text and len(weak) == n_text else None
    if at.get('doi_hang_tu'):
        rc = f"h_merge:F5_doi_hang_tu:{at['doi_hang_tu']}"
    if wk:
        rc += f':lien_ket_{wk}'
    return rc, {'origins': origins, 'weak': wk, 'now_filters': now}


# ------------------------------------------------------------------ gold misses / false positives from the graph
def gold_rows(cx, splits):
    """gold misses (and predicted edges not in gold) per split, scored from the graph's own edges (rel_goc + provenance text;
    external quotes containing the gold sentence), as qa_log 2.1 recommends"""
    rows, summ = [], {}
    _, by_txt = cx.eidx
    ext_provs = [(e, p) for e in cx.edges for p in e.get('provenance') or [] if p.get('url')]
    for split in splits:
        gf, tf = D / 'gold' / f'{split}_gold.json', D / 'gold' / f'{split}_todo.json'
        if split.endswith('_v2'):   # dev_v2 / test_v2 = dev_gold_v2.json / test_gold_v2.json (17/12, six relations), texts in dev_todo …
            gf, tf = D / 'gold' / f'{split[:-3]}_gold_v2.json', D / 'gold' / f'{split[:-3]}_todo.json'
        G, T = jload(gf), {x['gid']: x for x in jload(tf) or []}
        if G is None:
            continue
        rels = GOLD_RELS.get(split, TEXT_RELS)
        c = collections.Counter()
        for g in G:
            t = T.get(g['gid']) or {'page': g.get('page'), 'text': g.get('text'), 'entities': []}
            nt = norm_txt(t['text'])
            pred = {(raw_of(e['src']), cx.rel_goc(e), raw_of(e['dst'])) for e, p in by_txt.get(nt, []) if p.get('page') in (t['page'], None)}
            pred |= {(raw_of(e['src']), cx.rel_goc(e), raw_of(e['dst'])) for e, p in ext_provs if nt and nt in norm_txt(p.get('quote') or p.get('text'))
                     and t['page'] in (raw_of(e['src']), raw_of(e['dst']))}
            pred = {x for x in pred if x[1] in rels}
            gold = set()
            for ed in g['edges']:
                if ed['rel'] not in rels:
                    continue
                a = resolve_name(cx, ed['src'], t.get('entities')) or ed['src']
                b = resolve_name(cx, ed['dst'], t.get('entities')) or ed['dst']
                gold.add((a, ed['rel'], b, ed['src'], ed['dst']))
            gk = {(a, r, b) for a, r, b, _, _ in gold}
            for a, r, b, a0, b0 in gold:
                if (a, r, b) in pred:
                    c['tp'] += 1
                else:
                    c['fn'] += 1
                    rows.append({'kind': 'missing', 'split': split, 'gid': g['gid'], 'src': a, 'rel': r, 'dst': b, 'src_gold': a0, 'dst_gold': b0,
                                 'page': t['page'], 'text': t['text'], 'entities': t.get('entities') or []})
            for a, r, b in pred - gk:
                c['fp'] += 1
                rows.append({'kind': 'fp', 'split': split, 'gid': g['gid'], 'src': a, 'rel': r, 'dst': b, 'page': t['page'], 'text': t['text']})
        P = c['tp'] / (c['tp'] + c['fp']) if c['tp'] + c['fp'] else None
        R = c['tp'] / (c['tp'] + c['fn']) if c['tp'] + c['fn'] else None
        summ[split] = {**c, 'P': round(P, 3) if P is not None else None, 'R_do_phu': round(R, 3) if R is not None else None}
    return rows, summ


# ------------------------------------------------------------------ batch
def load_items(path):
    p = Path(path)
    if p.suffix == '.jsonl':
        xs = jlines(p)
    else:
        x = jload(p)
        xs = x if isinstance(x, list) else (x.get('items') or x.get('rows') or []) if isinstance(x, dict) else []
    return xs


def run_item(cx, x, quiet=True):
    o = Out(quiet)
    src, dst, rel = x.get('src'), x.get('dst'), x.get('rel')
    kind = x.get('kind')
    try:
        if kind == 'missing' or (kind != 'fp' and x.get('text') and not cx.graph_edges(resolve_name(cx, src) or '', to_rel(rel), resolve_name(cx, dst) or '')):
            rc, _ = trace_missing(cx, src, rel, dst, x.get('page'), x.get('text'), o, x.get('entities'))
            mode = 'missing'
        else:
            rc, info = trace_edge(cx, src, rel, dst, o)
            mode = 'edge'
            if x.get('verdict') == 'WRONG_ENTITY' and not rc.startswith('absent'):
                rc = f"c_linking:sai_thuc_the:{info.get('weak') or 'lien_ket_binh_thuong'}"
            elif x.get('verdict') not in (None, 'CORRECT') and info.get('now_filters'):
                rc += ':luat_loc_hien_tai_da_bat(' + info['now_filters'][0].split(' ')[0] + ')'
    except Exception as ex:   # one broken item never stops the batch
        rc, mode = f'loi_cong_cu:{type(ex).__name__}', 'error'
        o(f'LỖI: {ex}')
    o(f'ROOT_CAUSE={rc}')
    return rc, mode, o.lines


def table(results, title, md=None):
    by_stage = collections.Counter(r['rc'].split(':')[0] for r in results)
    by_reason = collections.Counter(r['rc'] for r in results)
    by_rel = collections.defaultdict(collections.Counter)
    ex = collections.defaultdict(list)
    for r in results:
        by_rel[r['rc'].split(':')[0]][r['rel']] += 1
        if len(ex[r['rc']]) < 3:
            ex[r['rc']].append(f"{r['src_name']} -[{r['rel']}]-> {r['dst_name']}" + (f" ({r['split']})" if r.get('split') else ''))
    rels = sorted({r['rel'] for r in results})
    L = [f'### {title} – {len(results)} mục', '', '| tầng | số | ' + ' | '.join(rels) + ' |', '|---|---|' + '---|' * len(rels)]
    for st, n in by_stage.most_common():
        L.append(f'| {st} | {n} | ' + ' | '.join(str(by_rel[st][r] or '') for r in rels) + ' |')
    L += ['', '| ROOT_CAUSE | số | ví dụ |', '|---|---|---|']
    for rc, n in by_reason.most_common():
        L.append(f"| `{rc}` | {n} | {'; '.join(ex[rc])} |")
    txt = '\n'.join(L)
    print(txt)
    return txt


def run_batch(cx, items, title, bad_only=False, verbose=False):
    res = []
    for x in items:
        if bad_only and (x.get('verdict') in ('CORRECT', None) and x.get('kind') not in ('missing', 'fp')):
            continue
        if x.get('part') == 'removed':   # audit rows of edges a filter removed: trace as missing (they are absent by design)
            x = {**x, 'kind': 'edge'}
        rc, mode, lines = run_item(cx, x, quiet=not verbose)
        rel = to_rel(x.get('rel'))
        src_q, dst_q = resolve_name(cx, x.get('src') or ''), resolve_name(cx, x.get('dst') or '')
        r = {'rc': rc, 'mode': mode, 'rel': rel, 'split': x.get('split'), 'verdict': x.get('verdict'),
             'src_name': x.get('src_name') or (cx.name_of(src_q) if src_q else x.get('src')),
             'dst_name': x.get('dst_name') or (cx.name_of(dst_q) if dst_q else x.get('dst'))}
        res.append(r)
        print(f"{mode:7s} {short(r['src_name'], 28):28s} -[{rel}]-> {short(r['dst_name'], 28):28s} {('[' + str(x.get('verdict')) + ']') if x.get('verdict') else ''} ROOT_CAUSE={rc}")
    return res, table(res, title)


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--version', default='intl_loc_s123g_dry')
    common.add_argument('--corpus')
    common.add_argument('--step2')
    common.add_argument('--step3')
    p = sub.add_parser('edge', parents=[common]); p.add_argument('src'); p.add_argument('rel'); p.add_argument('dst')
    p = sub.add_parser('missing', parents=[common]); p.add_argument('src'); p.add_argument('rel'); p.add_argument('dst')
    p.add_argument('--page', required=True); p.add_argument('--text')
    p = sub.add_parser('batch', parents=[common]); p.add_argument('file'); p.add_argument('--bad-only', action='store_true')
    p.add_argument('--md'); p.add_argument('--verbose', action='store_true'); p.add_argument('--limit', type=int)
    p = sub.add_parser('fp', parents=[common]); p.add_argument('--rel', required=True); p.add_argument('--sample', type=int, default=20)
    p.add_argument('--seed', type=int, default=0); p.add_argument('--md')
    p = sub.add_parser('gold', parents=[common]); p.add_argument('--split', default='dev,test'); p.add_argument('--out')
    p.add_argument('--md'); p.add_argument('--no-trace', action='store_true'); p.add_argument('--verbose', action='store_true')
    a = ap.parse_args()
    cx = Ctx(a.version, a.corpus, a.step2, a.step3)
    md_parts = []
    if a.cmd == 'edge':
        rc, _ = trace_edge(cx, a.src, a.rel, a.dst)
    elif a.cmd == 'missing':
        rc, _ = trace_missing(cx, a.src, a.rel, a.dst, a.page, a.text)
    elif a.cmd == 'batch':
        items = load_items(a.file)[:a.limit] if a.limit else load_items(a.file)
        res, md = run_batch(cx, items, f'{Path(a.file).name} @ {cx.ver}', a.bad_only, a.verbose)
        md_parts.append(md)
        rc = f'batch:{len(res)}_muc'
    elif a.cmd == 'fp':
        rel = to_rel(a.rel)
        es = [e for e in cx.edges if cx.rel_goc(e) == rel]
        rnd = random.Random(a.seed)
        pick = rnd.sample(es, min(a.sample, len(es)))
        res = []
        for e in pick:
            o = Out()
            r, _ = trace_edge(cx, raw_of(e['src']), rel, raw_of(e['dst']), o)
            print(f'ROOT_CAUSE={r}\n')
            res.append({'rc': r, 'rel': rel, 'src_name': cx.name_of(raw_of(e['src'])), 'dst_name': cx.name_of(raw_of(e['dst']))})
        md_parts.append(table(res, f'mẫu {len(pick)} cạnh {rel} @ {cx.ver} (seed {a.seed}) – nguồn gốc'))
        rc = f'fp:{len(res)}_mau'
    elif a.cmd == 'gold':
        rows, summ = gold_rows(cx, [x.strip() for x in a.split.split(',') if x.strip()])
        print('chấm từ cạnh đồ thị:', json.dumps(summ, ensure_ascii=False))
        if a.out:
            Path(a.out).write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
            print('→', a.out)
        md_parts.append(f'Chấm lại từ cạnh của {cx.ver}: ' + json.dumps(summ, ensure_ascii=False))
        if not a.no_trace:
            for kind, lab in (('missing', 'cạnh gold bị sót'), ('fp', 'cạnh dự đoán không có trong gold')):
                its = [r for r in rows if r['kind'] == kind]
                if its:
                    _, md = run_batch(cx, its, f'{lab} ({a.split}) @ {cx.ver}', verbose=a.verbose)
                    md_parts.append(md)
        rc = f'gold:{len(rows)}_muc'
    if a.cmd in ('batch', 'fp', 'gold') and getattr(a, 'md', None):
        Path(a.md).parent.mkdir(parents=True, exist_ok=True)
        Path(a.md).write_text('\n\n'.join(md_parts) + '\n', encoding='utf-8')
        print('→', a.md)
    for w in dict.fromkeys(WARN):
        print('CẢNH BÁO:', w, file=sys.stderr)
    print(f'ROOT_CAUSE={rc}')


if __name__ == '__main__':
    main()
