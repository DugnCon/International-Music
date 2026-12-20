"""Measure one run of the international network: text-relation P / R / F1 against the gold (dev and test separately) + network
metrics (Leiden, Louvain, density, clustering, cliques, small world σ / ω) – used to decide whether a filter / merge / star split
makes things better. Every run is written to reports/intl/runs/<time>_<tag>.json and appended as a row to reports/intl/RUNS.md.

Text predictions: step2 + step3 edges whose evidence sentence is a gold sentence (key = page + sentence text; a bare sid only when the
current corpus line has the same page), + external edges (data/intl/external/edges.jsonl) whose quote contains a gold sentence – only
when the measured version was built with the external supplement, so P / R describe the graph's edge set.
Gold: data/intl/gold/{dev,test}_gold.json (+ *_todo.json for the texts). Endpoints 'name:…' in gold are mapped to an entity of the
sentence by exact name when possible, else through the alias table (titles / redirects / label names without 'Records' …, unique,
only to a node of the graph: name:BMG → Bertelsmann Music Group; --no-alias = old rule); the rest are counted apart (R_ngoai_tap).
Gold INSPIRED_BY items whose sentence only says admired / referenced / compared … are listed per run (run json key 'gold_dang_ngo' +
reports/intl/verify/gold_questionable_runs/<time>_<tag>.json); the user's verdicts go to reports/intl/verify/gold_adjudication.json,
which this script never overwrites (it only adds new items with verdict null). Gold unchanged.
Step files (QA fix 1): the step2 / step3 files are read from data/clean/<version>/inputs_<version>.json (written by build_graph) and
their md5 must match, else the run stops (--allow-input-mismatch: score anyway, flagged in _meta). A version without that file is
scored from the current step2_edges.jsonl / step3_edges.jsonl as before, flagged 'nguon_tep': 'hien_tai_khong_manifest'.
Recall (QA fix 1 / user 17/12): exactly two named numbers per split and relation – recall_trich_xuat = gold edges found / gold edges
whose BOTH endpoints are nodes of the measured graph (extraction quality); recall_do_phu = gold edges found / ALL gold edges incl.
out-of-set and 'name:' endpoints (coverage); F1_trich_xuat / F1_do_phu with the same P. P counts only predicted edges whose evidence
sentence is in the gold sample (unchanged rule). Splits: dev, test (NOT held-out: used for error diagnosis), test2* (held-out).
Network: data/clean/<version>/ (output of intl/build_graph.py), whole graph and person projection (NGUOI + NHOM_NHAC).

Small world (σ, σ giữ bậc, ω): --sw-engine igraph = intl/sw_fast.py (same definitions as analysis/sna_v17.small_world, igraph + up to
4 processes, ~1 min instead of ~60), nx = the original networkx code; the engine is written to the run json ('sw_engine', and
'dong_co' in each small_world block) and next to the file name in RUNS.md / the tag in RUNS_LAYERS.md.

Run: python3 intl/eval_run.py --tag <short description> [--version intl_loc_v1] [--khong-loc] [--rep 3] [--no-sw] [--sw-engine igraph|nx]
"""
import argparse
import collections
import hashlib
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# INTL_DATA_DIR (release core_v1): read every data/intl input from a frozen snapshot (data/intl/freeze_core_v1) instead of the live
# dir; unset = data/intl as before. Outputs are given explicitly (--out / --out-dir) in the frozen chain.
D = Path(__import__('os').environ['INTL_DATA_DIR']).resolve() if __import__('os').environ.get('INTL_DATA_DIR') else ROOT / 'data' / 'intl'
GOLD = D / 'gold'
REP = ROOT / 'reports' / 'intl'
RELS = ('INSPIRED_BY', 'PRODUCED', 'LABEL_DISPUTE', 'LEFT_GROUP_SOLO')
# held-out splits data/intl/gold/test2*_gold.json (+ *_todo.json): the 4 relations + WROTE_FOR / FOUNDED_LABEL; dev / test keep RELS
RELS_X = RELS + ('WROTE_FOR', 'FOUNDED_LABEL')


OLD_GOLD = False   # --old-gold: dev / test = dev_gold.json / test_gold.json (4 relations) as before 17/12 evening


def split_specs():
    """[(name, gold file, todo file, relations, skip added_rel_new edges)]. Default (coordinator 17/12): dev / test = dev_gold_v2 /
    test_gold_v2 (cross-reviewed, adjudicated, GOLD_GUIDE "Bổ sung 17/12") – scored twice: '<split>' = new scope (6 relations,
    added_rel_new edges included) and '<split>@4qh' = old scope (4 relations, added_rel_new edges left out); test2* likewise.
    --old-gold: the old dev_gold / test_gold (4 relations only, one scope)."""
    out = []
    for sp in ('dev', 'test'):
        if OLD_GOLD:
            out.append((sp, GOLD / f'{sp}_gold.json', GOLD / f'{sp}_todo.json', RELS, False))
        else:
            gf = GOLD / f'{sp}_gold_v2.json'
            out += [(sp, gf, GOLD / f'{sp}_todo.json', RELS_X, False), (sp + '@4qh', gf, GOLD / f'{sp}_todo.json', RELS, True)]
    for x in sorted(f.name[:-len('_gold.json')] for f in GOLD.glob('test2*_gold.json')):
        gf, tf = GOLD / f'{x}_gold.json', GOLD / f'{x}_todo.json'
        out += [(x, gf, tf, RELS_X, False), (x + '@4qh', gf, tf, RELS, True)]
        if x == 'test2' and not OLD_GOLD:   # QA4 #4: test2 without the sentences a test2-derived rule (F21b) changed
            out.append((x + '-f21b', gf, tf, RELS_X, False))
    return out


def splits():
    """(name, relations) of every scored split (see split_specs)"""
    return [(n, r) for n, _, _, r, _ in split_specs()]


PEOPLE = {'NGUOI', 'NHOM_NHAC'}
# social / collaboration layer (as P2P of analysis/sna_v17.py for Nhạc Việt); influence is a citation-like layer measured apart
SOCIAL = {'THANH_VIEN', 'SAN_XUAT_CHO', 'SANG_TAC', 'HOP_TAC', 'NGUOI_THAN', 'TACH_NHOM_SOLO'}
INFL = {'TRUYEN_CAM_HUNG'}


SCORER, NAME_PARTIAL, DUMP, NBR, GNAME, F21B_REF = 'v3', False, None, {}, {}, 'intl_loc_core_final'   # --old-scorer / --gold-name-partial (set in main)
MERGE_MAP = False   # --scorer-merge-map (recall round 2, 18/12, default OFF): see scorer_merge_map()


def scorer_merge_map(ver):
    """--scorer-merge-map (gold audit trich_sot_pr2_gold.md h1, default OFF): ({raw id → node qid}, {CONG_TY exact name → qid}).
    (i) the build's own merge table – step1_alias / step1_merge of inputs_<ver>.json and the label folds F11 / F11b / F11c listed in
    filters_<ver>.json (examples; a fold count above the listed examples is reported as incomplete) – so a gold QID / label: stub that the
    build folded into another node (Sony Music Q330629 → Q56760250, label:surco records → Q99439350) is scored on that node; (ii) a gold
    'name:' label endpoint whose exact name (case-insensitive, '(…)' dropped) is the name of exactly one CONG_TY node maps to it
    (name:Universal Music → Q57027012; name_key would cut 'music'). Measurement only – the graph is untouched."""
    import re
    d = ROOT / 'data' / 'clean' / ver
    mm, info = {}, {}
    mf = d / f'inputs_{ver}.json'
    F = (json.load(open(mf, encoding='utf-8')).get('files') or {}) if mf.exists() else {}
    for k in ('step1_alias', 'step1_merge'):
        f = (F.get(k) or {}).get('path')
        if f and Path(f).exists():
            mm.update(json.load(open(f, encoding='utf-8')) or {})
    ff = d / f'filters_{ver}.json'
    if ff.exists():
        fl = json.load(open(ff, encoding='utf-8'))
        ex, cnt = fl.get('examples') or {}, fl.get('counts') or {}
        for key, rows in ex.items():
            if key == 'F11' or key.startswith('F11b_gop') or key.startswith('F11c_gop'):
                for r in rows:
                    if r.get('tu') and r.get('sang'):
                        mm[r['tu']] = r['sang']
                c = cnt.get('F11_gop_nut' if key == 'F11' else key, len(rows))
                if c > len(rows):
                    info['bang_gop_thieu:' + key] = c - len(rows)
    for _ in range(5):   # chains
        mm = {k: mm.get(v, v) for k, v in mm.items()}
    names = collections.defaultdict(set)
    f = node_file(ver)
    if f.exists():
        for r in csv.DictReader(open(f, encoding='utf-8')):
            if r['type'] == 'CONG_TY' and r.get('qid'):
                names[re.sub(r'\s*\(.*\)$', '', r['name']).strip().lower()].add(r['qid'])
    return mm, {k: next(iter(v)) for k, v in names.items() if len(v) == 1}, info


def jl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8')] if p.exists() else []


def node_file(ver):
    """scorer v3 (QA4 #3): the node universe BEFORE pruning (nodes_truoc_cat_<ver>.csv, build_graph) when the build wrote it – F25 /
    F25b / isolated-node pruning then never moves a gold edge out of the R_tx denominator; else nodes_<ver>.csv"""
    d = ROOT / 'data' / 'clean' / ver
    pre = d / f'nodes_truoc_cat_{ver}.csv'
    return pre if SCORER == 'v3' and pre.exists() else d / f'nodes_{ver}.csv'


def graph_names(ver):
    """unique lower-cased names (without '(…)') of the graph's person / group nodes → qid, to map gold 'name:' endpoints to added nodes"""
    f = node_file(ver)
    if not f.exists():
        return {}
    import re
    cnt, m = collections.Counter(), {}
    for r in csv.DictReader(open(f, encoding='utf-8')):
        if r['type'] in PEOPLE and r.get('qid'):
            k = re.sub(r'\s*\(.*\)$', '', r['name']).strip().lower()
            cnt[k] += 1; m[k] = r['qid']
    return {k: v for k, v in m.items() if cnt[k] == 1}


# label name suffixes (as step1_infobox_structured.label_key): 'BMG' = 'BMG Records' = 'BMG Music'
LABEL_SUFFIX = __import__('re').compile(r'(?i)\s*\((?:record )?label\)$|\s+(?:records|recordings|music|music group|entertainment|inc\.?|ltd\.?)$|^the\s+')


def name_key(name):
    k = (name or '').strip().lower().rstrip(',')
    for _ in range(3):
        k = LABEL_SUFFIX.sub('', k).strip().rstrip(',')
    return k


def alias_table():
    """lower-cased alias (title, redirect, label name with / without 'Records' …) → qid, kept only when unique. Sources (read-only):
    data/intl/types/label_title_qid.json (enwiki label titles through redirects), enwiki_intl.sqlite redirects (artists) and labels,
    data/intl/expand/cache.sqlite t2q (titles → QID). Used to map gold 'name:' endpoints (name:BMG → Bertelsmann Music Group).
    Returns (exact, label_key): exact lower-cased titles, and keys without 'The' / 'Records' / 'Music' … – the latter ONLY for the label
    side of a label relation (else name:Future → Future Records, name:Prodigy → The Prodigy)."""
    import sqlite3
    m, mk = collections.defaultdict(set), collections.defaultdict(set)

    def add(name, q):
        if name and q:
            m[name.strip().lower()].add(q)
            k = name_key(name)
            if k:
                mk[k].add(q)
    f = D / 'types' / 'label_title_qid.json'
    if f.exists():
        for t, v in json.load(open(f, encoding='utf-8')).items():
            if v.get('qid'):
                add(t, v['qid']); add(v.get('title'), v['qid'])
    for db, sql in ((D / 'enwiki_intl.sqlite', ('SELECT from_title, qid FROM redirects', 'SELECT label, qid FROM labels')),
                    (D / 'expand' / 'cache.sqlite', ('SELECT title, qid FROM t2q', 'SELECT canon, qid FROM t2q'))):
        if db.exists():
            try:
                c = sqlite3.connect(f'file:{db}?mode=ro', uri=True, timeout=60)
                for q in sql:
                    for t, x in c.execute(q):
                        add(t, x)
            except sqlite3.Error:
                pass
    uniq = lambda d: {k: next(iter(v)) for k, v in d.items() if len(v) == 1}
    return uniq(m), uniq(mk)


def graph_qids(ver):
    f = node_file(ver) if ver else None
    if not f or not f.exists():
        return {}
    return {r['qid']: r['type'] for r in csv.DictReader(open(f, encoding='utf-8')) if r.get('qid')}


# gold INSPIRED_BY items worth a second look (GOLD_GUIDE: admire ≠ influence; a reference / comparison is not influence) – listed for
# the user to adjudicate in reports/intl/verify/gold_questionable.json, the gold itself is never changed
QUESTION = __import__('re').compile(r'(?i)admir|referenc|compar|reminiscent|tribute|homage|fan of|praised')
INFL_WORD = __import__('re').compile(r'(?i)influenc|inspir|idol|role model|modell?ed|hero|grew up listening|looked up to')


def version_has_external(ver):
    """True when the built version contains edges of the external supplement (build_graph: methods 'external' / attrs.buoc 4) –
    the text scores then count the external edges too, so P / R always describe the same edge set as the graph"""
    f = ROOT / 'data' / 'clean' / ver / f'edges_{ver}.jsonl' if ver else None
    if not f or not f.exists():
        return False
    with open(f, encoding='utf-8') as fh:   # streamed, stops at the first external edge (same answer as reading the whole list)
        return any('external' in (json.loads(l).get('methods') or []) for l in fh if '"external"' in l)


def md5_of(p):
    h = hashlib.md5()
    with open(p, 'rb') as fh:
        for blk in iter(lambda: fh.read(1 << 20), b''):
            h.update(blk)
    return h.hexdigest()


def step_inputs(B, ver, allow_mismatch=False):
    """the step2 / step3 files the version was built from (inputs_<ver>.json of build_graph), md5-checked"""
    mf = ROOT / 'data' / 'clean' / ver / f'inputs_{ver}.json' if ver else None
    if not mf or not mf.exists():
        return [B / 'step2_edges.jsonl', B / 'step3_edges.jsonl'], {'nguon_tep': 'hien_tai_khong_manifest'}
    m = json.load(open(mf, encoding='utf-8'))['files']
    files, bad = [], []
    for k in ('step2', 'step3'):
        x = m.get(k) or {}
        p = Path(x.get('path') or '')
        if not x.get('path') or not p.exists() or (x.get('md5') and md5_of(p) != x['md5']):
            bad.append(f'{k}: {p}')
        files.append(p)
    meta = {'nguon_tep': 'manifest', 'manifest': str(mf), 'tep': {k: m.get(k) for k in ('step2', 'step3')}}
    if bad:
        if not allow_mismatch:
            sys.exit(f'eval_run: input files of {ver} changed or missing since build ({bad}); rebuild, or --allow-input-mismatch')
        meta['lech_manifest'] = bad
        files = [f for f in files if f.exists()]
    return files, meta


def norm_txt(t):
    """same normalisation as truy_nguyen.norm_txt (quotes, punctuation, spaces, case) – graph-mode sentence key"""
    import re
    t = (t or '').replace('\u2019', "'").replace('\u2018', "'").replace('\u201c', '"').replace('\u201d', '"')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', t.lower())).strip()


def graph_pred(ver, gold_pages_txt):
    """predictions from the GRAPH's own edges (QA Review 2 – 3.1): data/clean/<ver>/edges_<ver>.jsonl, relation = attrs.rel_goc
    (+ rel_goc_ds), endpoints = raw QIDs ('en:' stripped), evidence = every provenance item with text, keyed by (page, normalised text);
    an item without a page counts for any page with that text. External / audit items with a url + quote predict a gold sentence whose
    text is inside the quote when the url is the gold page or the gold page is an endpoint. Only gold sentences are kept."""
    f = ROOT / 'data' / 'clean' / ver / f'edges_{ver}.jsonl'
    if not f.exists():
        sys.exit(f'eval_run: no {f} – build the version first, or --score-from steps')
    raw = lambda n: n[3:] if isinstance(n, str) and n.startswith('en:') else n
    want = {(pg, norm_txt(t)) for t, pgs in gold_pages_txt.items() for pg in pgs}
    want_txt = collections.defaultdict(set)
    for pg, nt in want:
        want_txt[nt].add(pg)
    pred, n_ext, n_nopage = collections.defaultdict(set), 0, 0
    title_q = {}   # url title → page QID, from the corpus the version was built from (inputs_<ver>.json)
    mf = ROOT / 'data' / 'clean' / ver / f'inputs_{ver}.json'
    cs = ((json.load(open(mf, encoding='utf-8')).get('files') or {}).get('corpus_sentences') or {}).get('path') if mf.exists() else None
    af = Path(cs).parent / 'artists.json' if cs else D / 'loc' / 'corpus' / 'artists.json'
    if af.exists():
        title_q = {x['title'].replace('_', ' '): x['qid'] for x in json.load(open(af, encoding='utf-8'))}
    for e in jl(f):
        a = e.get('attrs') or {}
        rels = {r for r in ([a.get('rel_goc')] + list(a.get('rel_goc_ds') or [])) if r in RELS_X}
        if not rels:
            continue
        s, d = raw(e['src']), raw(e['dst'])
        for p in e.get('provenance') or []:
            if p.get('url'):
                qt = norm_txt(p.get('quote') or p.get('text'))
                upage = None
                if '/wiki/' in p['url']:
                    upage = title_q.get(unquote(p['url'].rsplit('/wiki/', 1)[-1]).replace('_', ' '))
                for nt, pgs in want_txt.items():
                    if nt and nt in qt:
                        for pg in pgs:
                            if pg in (s, d) or upage == pg:
                                pred[(pg, nt)].update((s, r, d) for r in rels); n_ext += 1
                continue
            if not p.get('text'):
                continue
            nt = norm_txt(p['text'])
            if p.get('page'):
                if (p['page'], nt) in want:
                    pred[(p['page'], nt)].update((s, r, d) for r in rels)
            else:
                for pg in want_txt.get(nt, ()):
                    pred[(pg, nt)].update((s, r, d) for r in rels); n_nopage += 1
    return pred, {'nguon_du_doan': 'do_thi', 'edges_file': str(f), 'md5_edges': md5_of(f), 'external_khop_cau_gold': n_ext,
                  'bang_chung_khong_page': n_nopage}


def gold_texts():
    gt = collections.defaultdict(set)
    for split, gf, tf, _, _ in split_specs():
        if tf.exists():
            for x in json.load(open(tf, encoding='utf-8')):
                gt[x['text']].add(x['page'])
        if gf.exists():
            for x in json.load(open(gf, encoding='utf-8')):
                if x.get('text') and x.get('page'):
                    gt[x['text']].add(x['page'])
    return gt


def text_scores(B, ver=None, use_alias=True, allow_mismatch=False, score_from='graph'):
    """score_from 'graph' (default, QA Review 2 – 3.1): predictions = the measured graph's own edges; 'steps' = the old extraction-only
    score from the step2 / step3 files of inputs_<ver>.json + external edges (kept as an option)."""
    if score_from == 'graph' and ver:
        gpred, gmeta = graph_pred(ver, gold_texts())
        return _score(gpred, {'_meta': {**gmeta, 'co_external': version_has_external(ver)}}, ver, use_alias, keyf=norm_txt)
    return _text_scores_steps(B, ver, use_alias, allow_mismatch)


def _text_scores_steps(B, ver=None, use_alias=True, allow_mismatch=False):
    sents = [json.loads(l) for l in open(B / 'corpus' / 'sentences.jsonl', encoding='utf-8')]
    pred = collections.defaultdict(set)      # (page, text) → {(src, rel, dst)}
    n_drift = 0

    def key(p):
        # (page, text) of the evidence; a bare sid (line number) is trusted only when that line of the CURRENT corpus has the same page
        if p.get('text'):
            return p.get('page'), p['text']
        i = p.get('sid')
        if isinstance(i, int) and 0 <= i < len(sents) and sents[i]['page'] == p.get('page'):
            return p.get('page'), sents[i]['text']
        return None

    step_files, src_meta = step_inputs(B, ver, allow_mismatch)
    for f in step_files:
        for e in jl(f):
            if e['rel'] not in RELS_X:
                continue
            for p in e.get('provenance') or []:
                k = key(p)
                if k:
                    pred[k].add((e['src'], e['rel'], e['dst']))
                else:
                    n_drift += 1
    # external supplement (data/intl/external/edges.jsonl, intl/fetch_external.py): its evidence is a quote from a page (url), not a
    # corpus line → it predicts a gold sentence when the quote contains that sentence's text and the url is the page of the sentence
    # (or of an entity of the edge, when the page is unknown)
    n_ext, has_ext = 0, version_has_external(ver)
    if has_ext:
        gold_txt = collections.defaultdict(set)
        for split, _, tf, _, _ in split_specs():
            if tf.exists():
                for x in json.load(open(tf, encoding='utf-8')):
                    gold_txt[x['text']].add(x['page'])
        title_q = {}
        af = B / 'corpus' / 'artists.json'
        if af.exists():
            title_q = {a['title'].replace(' ', '_'): a['qid'] for a in json.load(open(af, encoding='utf-8'))}
        for e in jl(D / 'external' / 'edges.jsonl'):
            if e['rel'] not in RELS_X:
                continue
            for p in e.get('provenance') or []:
                qt, url = p.get('quote') or '', p.get('url') or ''
                upage = title_q.get(unquote(url.rsplit('/wiki/', 1)[-1])) if '/wiki/' in url else None
                for t, pages in gold_txt.items():
                    if t in qt:
                        for pg in pages:
                            if upage in (pg, None) or pg in (e['src'], e['dst']):
                                pred[(pg, t)].add((e['src'], e['rel'], e['dst'])); n_ext += 1
    out = {'_meta': {'nguon_du_doan': 'tep_buoc', 'provenance_lech_sid': n_drift, 'external_khop_cau_gold': n_ext, 'co_external': has_ext,
                     **src_meta}}
    return _score(pred, out, ver, use_alias)


def f21b_texts(ref):
    """normalised texts of the sentences whose evidence F21b moved (cach 'ten_vi_ngu') in build `ref` (default intl_loc_core_final, the
    build where F21b was introduced) – fixed reference so every build is scored on the same test2-f21b sentences"""
    f = ROOT / 'data' / 'clean' / ref / f'f21_moved_{ref}.jsonl'
    out = set()
    for r in jl(f):
        if r.get('cach') == 'ten_vi_ngu':
            out |= {norm_txt(t) for t in r.get('cau') or []}
    return out


F21B_TXT = set()


def _score(pred, out, ver, use_alias, keyf=lambda t: t):
    gnames = graph_names(ver) if ver else {}
    alias, alias_k = alias_table() if use_alias else ({}, {})
    gq = graph_qids(ver)
    n_alias, questionable = collections.Counter(), []
    MM, MNAME, minfo = scorer_merge_map(ver) if MERGE_MAP and ver else ({}, {}, {})
    if MERGE_MAP:
        out['_meta']['scorer_merge_map'] = {'so_muc_gop': len(MM), 'so_ten_hang': len(MNAME), **minfo}
    global F21B_TXT
    F21B_TXT = f21b_texts(F21B_REF)
    out['_meta']['test2_f21b_cau_bo'] = len(F21B_TXT)
    global NBR, GNAME
    if (NAME_PARTIAL or SCORER == 'v3') and ver:
        NBR, GNAME = collections.defaultdict(set), {}
        raw = lambda n: n[3:] if n.startswith('en:') else n
        d = ROOT / 'data' / 'clean' / ver
        for r in csv.DictReader(open(node_file(ver), encoding='utf-8')):
            if r.get('qid'):
                GNAME[r['qid']] = r['name']
        for e in (jl(d / f'edges_{ver}.jsonl') if NAME_PARTIAL else []):
            a, b = raw(e['src']), raw(e['dst'])
            NBR[a].add(b); NBR[b].add(a)
    for split, gf, tf, srels, skip_new in split_specs():
        if not gf.exists():
            continue
        todo = {x['gid']: x for x in json.load(open(tf, encoding='utf-8'))} if tf.exists() else {}
        for x in json.load(open(gf, encoding='utf-8')):   # a gold file with page / text inline and no todo entry
            todo.setdefault(x['gid'], {'gid': x['gid'], 'page': x.get('page'), 'text': x.get('text'), 'entities': []})
        tp, fp, fn, fn_out = (collections.Counter() for _ in range(4))
        tp_g, n_g = collections.Counter(), collections.Counter()   # gold edges with BOTH endpoints nodes of the measured graph
        for g in json.load(open(gf, encoding='utf-8')):
            s = todo[g['gid']]
            if split.endswith('-f21b') and norm_txt(s.get('text') or '') in F21B_TXT:
                continue
            byname = {**gnames, **{x['name'].lower(): x['qid'] for x in s['entities']}}
            sent_q = {x['qid']: x['type'] for x in s['entities']}

            def map_name(v, label_side):
                if not v.startswith('name:'):
                    return v
                nm = v[5:].lower()
                if nm in byname:
                    q0 = byname[nm]
                    # scorer fix M1-1 (18/12): the label slot of LABEL_DISPUTE / FOUNDED_LABEL maps only to a label (CONG_TY node or a
                    # LABEL entity of the sentence) – the person / group name table must not turn name:Chameleon into the band
                    if SCORER == 'old' or not label_side or gq.get(q0) == 'CONG_TY' or sent_q.get(q0) == 'LABEL':
                        return q0
                # alias / redirect / label-suffix variants, only to an entity the graph (or the sentence) actually has
                q = alias.get(nm)
                if q is not None and label_side and SCORER == 'v3' and not (gq.get(q) == 'CONG_TY' or sent_q.get(q) == 'LABEL'):
                    q = None   # QA4 #5: the label slot accepts only a label from the alias table too (name:Silent Explosion → band)
                if q is None and label_side:
                    q = alias_k.get(name_key(nm))
                    q = q if gq.get(q) == 'CONG_TY' or sent_q.get(q) == 'LABEL' else None
                if q and (q in gq or q in sent_q):
                    n_alias[split] += 1
                    return q
                if SCORER == 'v3' or (SCORER != 'old' and NAME_PARTIAL):
                    # scorer v3 (18/12, user decision): a surname / short form (name:Moreno, name:Lange, name:Kurstin) = the ONE entity
                    # of the slot's type (label vs artist / group) whose name contains it as whole words, among the entities of the gold
                    # sentence itself and the page subject only. --gold-name-partial (sensitivity, not official) also searches the page
                    # node's graph neighbours.
                    toks = nm.split()
                    kind = lambda t: 'L' if t in ('LABEL', 'CONG_TY') else 'A' if t in ('ARTIST', 'GROUP', 'NGUOI', 'NHOM_NHAC') else 'X'
                    cand = {x['qid']: (x['name'], kind(x['type'])) for x in s['entities'] if x.get('qid')}
                    extra = {s['page']} | (NBR.get(s['page'], set()) if NAME_PARTIAL else set())
                    for q in extra:
                        if q in GNAME:
                            cand.setdefault(q, (GNAME[q], kind(gq.get(q))))
                    norm = lambda n: re.sub(r'\s*\(.*\)$', '', n).lower().split()
                    hit = {q for q, (n, k) in cand.items() if k == ('L' if label_side else 'A') and
                           any(norm(n)[i:i + len(toks)] == toks for i in range(len(norm(n))))}
                    if len(hit) == 1:
                        n_alias[split + ':ten_mot_phan'] += 1
                        return next(iter(hit))
                return v
            gold = set()
            for e in g['edges']:
                if e['rel'] not in srels or (skip_new and e.get('added_rel_new')):
                    continue
                if e['rel'] == 'INSPIRED_BY' and QUESTION.search(s['text']) and not INFL_WORD.search(s['text']) and '@' not in split:
                    questionable.append({'split': split, 'gid': g['gid'], 'page': s.get('page_title'), 'section': s.get('section'),
                                         'text': s['text'], 'src': e['src'], 'rel': e['rel'], 'dst': e['dst'],
                                         'flag': sorted({m.group(0).lower() for m in QUESTION.finditer(s['text'])})})
                a, b = map_name(e['src'], False), map_name(e['dst'], e['rel'] in ('LABEL_DISPUTE', 'FOUNDED_LABEL'))
                if MERGE_MAP:   # --scorer-merge-map: the build's merge table, then an exact CONG_TY name for a label slot
                    a0, b0 = a, b
                    a, b = MM.get(a, a), MM.get(b, b)
                    if b.startswith('name:') and e['rel'] in ('LABEL_DISPUTE', 'FOUNDED_LABEL'):
                        b = MNAME.get(re.sub(r'\s*\(.*\)$', '', b[5:]).strip().lower(), b)
                    if (a, b) != (a0, b0):
                        n_alias[split + ':bang_gop_bo_cham'] += 1
                # scorer fix M1-2 (18/12): a 'name:' endpoint that maps onto the OTHER endpoint (name:Silent Explosion redirects to
                # White Zombie) is a self-loop → endpoint not a node: out of the R_tx denominator, still counted in R_dp
                loop = SCORER != 'old' and a == b and (e['src'].startswith('name:') or e['dst'].startswith('name:'))
                if loop:
                    n_alias[split + ':vong_tu_than'] += 1
                if loop or a.startswith('name:') or b.startswith('name:'):
                    fn_out[e['rel']] += 1
                else:
                    gold.add((a, e['rel'], b))
            p = {x for x in pred.get((s['page'], keyf(s['text'])), set()) if x[1] in srels}
            if DUMP is not None:   # --dump FILE: one row per TP / FP / FN (diagnosis only, never read by the scorer)
                for kind, xs in (('tp', p & gold), ('fp', p - gold), ('fn', gold - p)):
                    DUMP.extend({'split': split, 'kind': kind, 'gid': g['gid'], 'page': s['page'], 'text': s['text'],
                                 'src': x[0], 'rel': x[1], 'dst': x[2], 'in_set': (x[0] in gq and x[2] in gq) if gq else True} for x in xs)
            for x in p & gold:
                tp[x[1]] += 1
            for x in p - gold:
                fp[x[1]] += 1
            for x in gold - p:
                fn[x[1]] += 1
            for x in gold:
                if (x[0] in gq and x[2] in gq) if gq else True:   # no node file → the mapped gold (old in-set rule), flagged in _meta
                    n_g[x[1]] += 1
                    tp_g[x[1]] += x in p
        res = {}
        r3 = lambda v: round(v, 3) if v is not None else None
        f1 = lambda P, R: r3(2 * P * R / (P + R)) if P and R else None
        S = lambda c, r: sum(c.values()) if r == 'ALL' else c[r]
        for r in srels + ('ALL',):
            T, F, N, O, TG, NG = (S(c, r) for c in (tp, fp, fn, fn_out, tp_g, n_g))
            P = T / (T + F) if T + F else None
            R_tx = TG / NG if NG else None          # extraction recall: gold edges whose both endpoints are graph nodes
            R_dp = T / (T + N + O) if T + N + O else None   # coverage recall: ALL gold edges (out-of-set / 'name:' endpoints too)
            res[r] = {'tp': T, 'fp': F, 'P': r3(P),
                      'recall_trich_xuat': r3(R_tx), 'F1_trich_xuat': f1(P, R_tx), 'tp_trich_xuat': TG, 'gold_hai_dau_la_nut': NG,
                      'recall_do_phu': r3(R_dp), 'F1_do_phu': f1(P, R_dp), 'gold_tat_ca': T + N + O, 'gold_dau_ngoai_tap': O}
        base = split.split('@')[0]
        res['_split'] = {'held_out': base.startswith('test2'), 'gold': gf.name,
                         'ghi_chu_giu_rieng': ('giữ riêng TRỪ INSPIRED_BY / câu Bathory (F21b dựng từ FP test2) và mục Silent Explosion '
                                               '(M1-2); xem test2-f21b = bỏ các câu F21b đổi') if base.startswith('test2') else None,
                         'pham_vi': ('cũ: 4 quan hệ, bỏ cạnh added_rel_new' if skip_new else
                                     '4 quan hệ (gold cũ)' if srels == RELS else 'mới: 6 quan hệ, gồm cạnh added_rel_new'),
                         'ghi_chu': {'dev': 'dev (dùng để chỉnh)',
                                     'test': 'KHÔNG giữ riêng (đã dùng để chẩn đoán lỗi, QA 2.2)'}.get(base, 'giữ riêng (held-out)')}
        out[split] = res
    out['_meta']['gold_name_qua_bi_danh'] = dict(n_alias)
    out['_meta']['dinh_nghia'] = {
        'P': 'chỉ tính cạnh dự đoán có câu bằng chứng nằm trong mẫu gold (key page + text): TP / (TP + FP)',
        'recall_trich_xuat': 'cạnh gold tìm được / cạnh gold có CẢ HAI đầu là nút của đồ thị đo' + ('' if gq else
                             ' (phiên bản không có nodes_<ver>.csv: dùng cạnh gold ánh xạ được, luật cũ)'),
        'recall_do_phu': 'cạnh gold tìm được / TẤT CẢ cạnh gold (kể cả đầu ngoài tập / name:)',
        'F1': 'F1_trich_xuat = F1(P, recall_trich_xuat); F1_do_phu = F1(P, recall_do_phu)'}
    out['_meta']['gold_dang_ngo'] = len(questionable)
    out['gold_dang_ngo'] = questionable   # per run (QA fix 1 – 2.5); main() also writes gold_questionable_runs/<run>.json
    add_to_adjudication(questionable)
    return out


def add_to_adjudication(items):
    """reports/intl/verify/gold_adjudication.json: the user's verdicts on questionable gold items. Never overwritten: existing
    entries (and their verdicts) are kept as they are; only items not yet listed are appended with verdict null."""
    af = REP / 'verify' / 'gold_adjudication.json'
    af.parent.mkdir(parents=True, exist_ok=True)
    cur = json.load(open(af, encoding='utf-8')) if af.exists() else []
    have = {(x.get('gid'), x.get('src'), x.get('rel'), x.get('dst')) for x in cur}
    new = [{**x, 'verdict': None, 'note': None} for x in items if (x.get('gid'), x.get('src'), x.get('rel'), x.get('dst')) not in have]
    if new or not af.exists():
        tmp = af.with_name(af.name + '.tmp')
        tmp.write_text(json.dumps(cur + new, ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(af)


def leiden(G, seed=42):
    import igraph as ig
    import leidenalg as la
    H = ig.Graph.from_networkx(G)
    part = la.find_partition(H, la.ModularityVertexPartition, seed=seed, n_iterations=-1)
    sizes = sorted((len(c) for c in part), reverse=True)
    return {'Q': round(part.modularity, 4), 'so_cong_dong': len(part), 'top5_co': sizes[:5]}


def load_small_world():
    """grid_mix + small_world of analysis/sna_v17.py (same σ / ω as Nhạc Việt); that module reads data at import, so only the two
    functions are compiled."""
    import ast
    import random
    import statistics
    src = (ROOT / 'analysis' / 'sna_v17.py').read_text(encoding='utf-8')
    mod = ast.Module(body=[n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in ('grid_mix', 'small_world')],
                     type_ignores=[])
    ns = {'nx': nx, 'C': collections, 'st': statistics, 'random': random, 'LAT_REP': 3}
    exec(compile(mod, 'sna_v17', 'exec'), ns)
    return ns['small_world']


SW_ENGINE_DEFAULT = 'igraph'


def network(ver, rep, sw, engine=None):
    """engine 'igraph' = intl/sw_fast.small_world_fast (same measures, igraph + ≤ 4 processes), 'nx' = analysis/sna_v17.small_world"""
    if (engine or SW_ENGINE_DEFAULT) == 'nx':
        small_world = load_small_world()
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from sw_fast import small_world_fast as small_world
    d = ROOT / 'data' / 'clean' / ver
    nodes = {r['node_id']: r for r in csv.DictReader(open(d / f'nodes_{ver}.csv', encoding='utf-8'))}
    edges = jl(d / f'edges_{ver}.jsonl')
    full, ppl, soc, inf = nx.Graph(), nx.Graph(), nx.Graph(), nx.Graph()
    full.add_nodes_from(nodes)
    members = collections.defaultdict(set)
    for e in edges:
        if e['src'] in nodes and e['dst'] in nodes and e['src'] != e['dst']:
            full.add_edge(e['src'], e['dst'])
            if nodes[e['src']]['type'] in PEOPLE and nodes[e['dst']]['type'] in PEOPLE:
                ppl.add_edge(e['src'], e['dst'])
                (soc if e['rel'] in SOCIAL else inf if e['rel'] in INFL else nx.Graph()).add_edge(e['src'], e['dst'])
                if e['rel'] == 'THANH_VIEN':
                    members[e['dst']].add(e['src'])
    # derived layer, reported apart (agents X / Y): members of the same group linked to each other (groups are small, < 11 as the
    # Nhạc Việt star threshold); never part of the main figures
    soc_dm = soc.copy()
    for g, ms in members.items():
        ms = sorted(ms)
        if len(ms) < 11:
            soc_dm.add_edges_from((a, b) for i, a in enumerate(ms) for b in ms[i + 1:])
    res = {'nut': len(nodes), 'canh': len(edges), 'loai_quan_he': dict(collections.Counter(e['rel'] for e in edges)),
           'loai_nut': dict(collections.Counter(n['type'] for n in nodes.values())), 'nut_co_lap': sum(1 for x in full if not full.degree(x))}
    for name, G in (('toan_do_thi', full), ('nguoi_nguoi', ppl), ('lop_cong_tac', soc), ('lop_cong_tac_dan_xuat_dong_thanh_vien', soc_dm),
                    ('lop_anh_huong', inf)):
        G2 = G.subgraph([x for x in G if G.degree(x)]).copy()
        cl = list(nx.find_cliques(G2)) if name == 'nguoi_nguoi' else []
        from networkx.algorithms import community as nxc
        r = {'nut': G2.number_of_nodes(), 'canh': G2.number_of_edges(), 'mat_do': round(nx.density(G2), 5),
             'clustering_tb': round(nx.average_clustering(G2), 4) if G2 else None,
             'tplt_lon_nhat': max(map(len, nx.connected_components(G2)), default=0),
             'leiden': leiden(G2) if G2.number_of_edges() else {'Q': None, 'so_cong_dong': 0, 'top5_co': []},
             'louvain_Q': round(nxc.modularity(G2, nxc.louvain_communities(G2, seed=42)), 4) if G2.number_of_edges() else None}
        if cl:
            r['clique_max'] = max(map(len, cl)); r['clique_ge4'] = sum(1 for c in cl if len(c) >= 4)
        if sw and name != 'toan_do_thi' and G2.number_of_edges():
            r['small_world'] = small_world(G2, name, rep=rep)[0]
            r['small_world']['dong_co'] = engine or SW_ENGINE_DEFAULT
        res[name] = r
    return res


def fmt(x):
    return '–' if x is None else (f'{x:.3f}' if isinstance(x, float) else str(x))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag', required=True)
    ap.add_argument('--version')
    ap.add_argument('--khong-loc', action='store_true')
    ap.add_argument('--rep', type=int, default=6)
    ap.add_argument('--no-sw', action='store_true')
    ap.add_argument('--sw-engine', choices=('igraph', 'nx'), default=SW_ENGINE_DEFAULT,
                    help='small-world engine: igraph = intl/sw_fast.py (same definitions, ~1 min), nx = analysis/sna_v17.small_world (old, ~60 min)')
    ap.add_argument('--gold-dir', help='gold directory (default <INTL_DATA_DIR>/gold; the frozen snapshot holds gold v2.0, the live '
                    'data/intl/gold holds v2.1 from 18/12)')
    ap.add_argument('--dump', help='write every TP / FP / FN item of the text scores to this jsonl (diagnosis)')
    ap.add_argument('--scorer', choices=('old', 'v2', 'v3'), default='v3', help="v3 (default, 18/12): v2 + gold 'name:<surname / short "
                    "form>' mapped to the one entity of the slot type among the gold sentence's entities and the page subject; v2: M1-1 "
                    "label slot + M1-2 self-loop; old: before 18/12")
    ap.add_argument('--old-scorer', action='store_true', help='= --scorer old')
    ap.add_argument('--scorer-merge-map', action='store_true', help='(recall round 2, default OFF) gold endpoints through the build\'s '
                    'merge table (step1_alias / step1_merge, F11 / F11b / F11c) and name:<label> → the CONG_TY node of that exact name')
    ap.add_argument('--gold-name-partial', action='store_true', help="sensitivity only: map gold 'name:<surname>' to the one sentence "
                    'entity whose name contains it')
    ap.add_argument('--no-alias', action='store_true', help="old rule: gold 'name:' endpoints mapped by exact name only")
    ap.add_argument('--allow-input-mismatch', action='store_true', help='score even when the step files differ from inputs_<ver>.json')
    ap.add_argument('--old-gold', action='store_true', help='dev / test = the old dev_gold.json / test_gold.json (4 relations); '
                    'default: dev_gold_v2 / test_gold_v2, both scopes')
    ap.add_argument('--score-from', choices=('graph', 'steps'), default='graph',
                    help="graph (default): the version's own edges_<ver>.jsonl restricted to gold sentences, (page, text) provenance; "
                         "steps: the old extraction-only score from the step files of inputs_<ver>.json")
    a = ap.parse_args()
    global OLD_GOLD, SCORER, NAME_PARTIAL, DUMP, GOLD, MERGE_MAP
    MERGE_MAP = a.scorer_merge_map
    if a.gold_dir:
        GOLD = Path(a.gold_dir).resolve()
    DUMP = [] if a.dump else None
    OLD_GOLD = a.old_gold
    SCORER, NAME_PARTIAL = ('old' if a.old_scorer else a.scorer), a.gold_name_partial
    B = D / ('raw' if a.khong_loc else 'loc')
    ver = a.version or ('intl_raw_v1' if a.khong_loc else 'intl_loc_v1')
    t = dt.datetime.now().strftime('%Y%m%d_%H%M')
    run = {'thoi_gian': t, 'tag': a.tag, 'bo_cham': SCORER + ('+ten_mot_phan' if NAME_PARTIAL else '') + ('+bang_gop' if MERGE_MAP else ''), 'thu_muc_gold': str(GOLD), 'cham_tu': a.score_from, 'gold': 'cu' if a.old_gold else 'v2', 'ban': B.name, 'version': ver, 'van_ban': text_scores(B, ver, not a.no_alias, a.allow_input_mismatch, a.score_from), 'mang': network(ver, a.rep, not a.no_sw, a.sw_engine),
           'sw_engine': None if a.no_sw else a.sw_engine}
    if a.dump:
        with open(a.dump, 'w', encoding='utf-8') as fh:
            fh.writelines(json.dumps(x, ensure_ascii=False) + '\n' for x in DUMP)
    (REP / 'runs').mkdir(parents=True, exist_ok=True)
    f = REP / 'runs' / f'{t}_{a.tag}.json'
    f.write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding='utf-8')
    qd = REP / 'verify' / 'gold_questionable_runs'
    qd.mkdir(parents=True, exist_ok=True)
    (qd / f'{t}_{a.tag}.json').write_text(json.dumps(run['van_ban'].get('gold_dang_ngo', []), ensure_ascii=False, indent=1), encoding='utf-8')
    md = REP / 'RUNS.md'
    if not md.exists():
        md.write_text('# Các lần đo mạng quốc tế (intl/eval_run.py)\n', encoding='utf-8')
    vb, m = run['van_ban'], run['mang']
    p = m['nguoi_nguoi']; sw = p.get('small_world') or {}
    # QA fix 1 / user 17/12: exactly two named recalls per split (definitions in run json van_ban._meta.dinh_nghia); test = NOT held-out,
    # test2 = held-out. From this version on a second table (marker below) carries the columns; older rows stay in the first table.
    MARK = '<!-- bang_hai_recall -->'
    SPL = [('dev', 'dev'), ('test', 'test (KHÔNG giữ riêng)'), ('test2', 'test2 (giữ riêng)')]
    COLS = ('P', 'recall_trich_xuat', 'F1_trich_xuat', 'recall_do_phu', 'F1_do_phu')
    if MARK not in md.read_text(encoding='utf-8'):
        hdr = ['thời gian', 'tag', 'bản', 'nút', 'cạnh', 'loại'] + [f'{c} {lab}' for _, lab in SPL for c in COLS] + \
              ['test2* khác', 'Q Leiden người', 'cộng đồng', 'σ', 'σ giữ bậc', 'ω', 'clique max', 'file']
        with open(md, 'a', encoding='utf-8') as fo:
            fo.write(f'\n{MARK}\n## Từ QA fix 1 (17/12): hai recall có tên\n\n'
                     'P = chỉ cạnh có câu bằng chứng nằm trong mẫu gold. recall_trich_xuat = cạnh gold tìm được / cạnh gold có cả hai đầu là '
                     'nút của đồ thị đo (chất lượng trích xuất). recall_do_phu = cạnh gold tìm được / tất cả cạnh gold, kể cả đầu ngoài tập / '
                     '"name:" (độ phủ thực tế). F1_* = F1 của P với recall tương ứng. test KHÔNG giữ riêng (đã dùng để chẩn đoán); test2 là '
                     'tập giữ riêng (2 người gán, F1 đồng thuận 0,919; có thêm WROTE_FOR, FOUNDED_LABEL).\n\n'
                     '| ' + ' | '.join(hdr) + ' |\n|' + '---|' * len(hdr) + '\n')
    g = lambda s, k: (vb.get(s) or {}).get('ALL', {}).get(k)
    others = [sp for sp, _ in splits() if sp not in ('dev', 'test', 'test2') and sp in vb]   # incl. dev@4qh / test@4qh / test2@4qh
    oth = '; '.join(f"{sp}: P {fmt(g(sp, 'P'))} R_tx {fmt(g(sp, 'recall_trich_xuat'))} R_dp {fmt(g(sp, 'recall_do_phu'))}" for sp in others) or None
    with open(md, 'a', encoding='utf-8') as fo:
        fo.write('| ' + ' | '.join(map(fmt, [t, f"{a.tag} [chấm {run['bo_cham']}]", B.name, m['nut'], m['canh'], len(m['loai_quan_he'])] +
                 [g(sp, c) for sp, _ in SPL for c in COLS] + [oth, p['leiden']['Q'], p['leiden']['so_cong_dong'],
                 sw.get('sigma'), sw.get('sigma_giu_bac'), sw.get('omega'), p.get('clique_max'),
                 f.name + (f" (sw {run['sw_engine']})" if run['sw_engine'] else '')])) + ' |\n')
    ml = REP / 'RUNS_LAYERS.md'
    if not ml.exists():
        ml.write_text('# Chỉ số mạng theo lớp (intl/eval_run.py)\n\nlop_cong_tac = quan hệ xã hội như sna_v17 (thành viên, producer, viết bài, '
                      'hợp tác, người thân, tách solo) – CHỈ SỐ CHÍNH để so với Nhạc Việt; dẫn xuất = thêm cạnh giữa thành viên cùng nhóm '
                      '(< 11 người), báo riêng; lop_anh_huong = mạng kiểu trích dẫn.\n\n| thời gian | tag | lớp | nút | cạnh | Q Leiden | cộng đồng | C | '
                      'σ | σ giữ bậc | ω |\n|---|---|---|---|---|---|---|---|---|---|---|\n', encoding='utf-8')
    with open(ml, 'a', encoding='utf-8') as fo:
        for k in ('nguoi_nguoi', 'lop_cong_tac', 'lop_cong_tac_dan_xuat_dong_thanh_vien', 'lop_anh_huong'):
            r = m[k]; w = r.get('small_world') or {}
            fo.write('| ' + ' | '.join(map(fmt, [t, a.tag + f" [chấm {run['bo_cham']}]" + (f" [sw {run['sw_engine']}]" if w else ''), k, r['nut'], r['canh'], r['leiden']['Q'], r['leiden']['so_cong_dong'],
                     w.get('C'), w.get('sigma'), w.get('sigma_giu_bac'), w.get('omega')])) + ' |\n')
    print(json.dumps({'van_ban': vb, 'nguoi_nguoi': p, 'toan_do_thi_Q': m['toan_do_thi']['leiden']}, ensure_ascii=False)[:3000])
    print('→', f, '| tổng hợp', md)


if __name__ == '__main__':
    main()
