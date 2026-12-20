"""Gold sentence sample for the 4 text relations (INSPIRED_BY, PRODUCED, LABEL_DISPUTE, LEFT_GROUP_SOLO), split dev / test BY PAGE.

Sentences are keyed by (page, text) – stable across corpus rebuilds (line numbers are not). Stratified: sentences with a keyword
of each relation + random sentences of the analysed sections (to measure recall on sentences without obvious keywords).
Two agents annotate: one the dev file, one the test file, plus a shared overlap file annotated by both (agreement).
Output: data/intl/gold/{dev,test,overlap}_todo.json  → agents write {dev,test}_gold.json / overlap_<dev|test>.json

Run: python3 intl/make_gold.py [--n 800] [--seed 7]

Held-out set test2 (17/12, QA: dev / test are no longer held out – fixes were designed from their misses and lo_60 put gold
sentences in front of the extraction agents). Same method (keyword strata + 20 % random, key (page, text)), but 6 relations
(+ WROTE_FOR, FOUNDED_LABEL), only core artist pages that are in NEITHER dev nor test, and no sentence of step3_batches/lo_60.json.
Rare strata get a floor (--floor, default 25) so that each relation has enough candidate sentences. Unlabelled sample only:
  python3 intl/make_gold.py --test2 [--n 350] [--seed 17]
      → data/intl/gold/test2_todo.json + test2_pages.json (chosen pages + stratum counts)
  python3 intl/make_gold.py --pages-from page_set bo=ext_usuk [--n 250]
      → data/intl/gold/test2_usuk_todo.json + test2_usuk_pages.json: same sampler restricted to the pages of the US–UK extension
        set (enwiki_intl.sqlite page_set.bo, or corpus artists.json rows flagged ext_usuk). Needs the ext pages fetched AND rebuilt
        into the loc corpus first; exits with a message otherwise. Never overwrites an existing todo file (--force to do so).
Annotator instructions: intl/GOLD_TEST2_GUIDE.md, intl/GOLD_TEST2_USUK_GUIDE.md.
"""
import argparse
import hashlib
import json
import random
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
C = ROOT / 'data' / 'intl' / 'loc' / 'corpus'
G = ROOT / 'data' / 'intl' / 'gold'
KW = {
    'INSPIRED_BY': re.compile(r'(?i)influenc|inspir|idoli[sz]|role model|looked up to|emulat|admir'),
    'PRODUCED': re.compile(r'(?i)produc'),
    'LABEL_DISPUTE': re.compile(r'(?i)\bsue[ds]?\b|lawsuit|legal|litigat|dispute|breach|royalt|masters|countersu|settle'),
    'LEFT_GROUP_SOLO': re.compile(r'(?i)\bsolo\b|\bleft\b|depart|\bquit\b|disband|split|break-?up|broke up|went on hiatus'),
}
KINDS = {'STYLE', 'LEGACY', 'CAREER', 'DISPUTE', 'EARLY'}


def main(n, seed):
    rnd = random.Random(seed)
    ents = {e['qid']: e for e in map(json.loads, open(C / 'entities.jsonl', encoding='utf-8'))}
    rows = [json.loads(l) for l in open(C / 'sentences.jsonl', encoding='utf-8')]
    page_ents = defaultdict(set)
    for r in rows:
        page_ents[r['page']].update(r.get('mentions') or [])
    pools = defaultdict(list)
    for i, r in enumerate(rows):
        if r['kind'] not in KINDS or len(r['text']) < 25:
            continue
        hit = [k for k, rx in KW.items() if rx.search(r['text'])]
        for k in hit:
            pools[k].append(i)
        if not hit:
            pools['RANDOM'].append(i)
    quota = {'INSPIRED_BY': .25, 'PRODUCED': .2, 'LABEL_DISPUTE': .15, 'LEFT_GROUP_SOLO': .2, 'RANDOM': .2}
    pick = []
    for k, f in quota.items():
        pool = [i for i in pools[k] if i not in set(pick)]
        pick += rnd.sample(pool, min(len(pool), int(n * f)))
    split = lambda p: 'dev' if int(hashlib.md5(p.encode()).hexdigest(), 16) % 2 == 0 else 'test'
    out = {'dev': [], 'test': []}
    for i in sorted(set(pick)):
        r = rows[i]
        prev = rows[i - 1]['text'] if i and rows[i - 1]['page'] == r['page'] and rows[i - 1]['section'] == r['section'] else ''
        cand = [r['page']] + [q for q in r.get('mentions') or [] if q != r['page']] + \
               sorted(q for q in page_ents[r['page']] if q not in set(r.get('mentions') or []) and q != r['page'])[:40]
        out[split(r['page'])].append({
            'gid': hashlib.md5((r['page'] + '|' + r['text']).encode()).hexdigest()[:12], 'page': r['page'], 'page_title': r['title'],
            'section': r['section'], 'kind': r['kind'], 'prev': prev, 'text': r['text'],
            'entities': [{'qid': q, 'name': ents[q]['name'], 'type': ents[q]['type']} for q in cand if q in ents]})
    G.mkdir(parents=True, exist_ok=True)
    overlap = rnd.sample(out['dev'], 30) + rnd.sample(out['test'], 30)
    for k, v in out.items():
        (G / f'{k}_todo.json').write_text(json.dumps(v, ensure_ascii=False, indent=0), encoding='utf-8')
    (G / 'overlap_todo.json').write_text(json.dumps(overlap, ensure_ascii=False, indent=0), encoding='utf-8')
    print('gold câu: dev', len(out['dev']), 'trang', len({x['page'] for x in out['dev']}), '| test', len(out['test']), 'trang',
          len({x['page'] for x in out['test']}), '| overlap', len(overlap), '| pool', {k: len(v) for k, v in pools.items()})


# ---------------------------------------------------------------- held-out test2 (6 relations)
WRITE = re.compile(r'(?i)\b(?:co-?)?wr(?:ote|itten)\b|\bpenn(?:ed|ing)\b|songwrit|\bcompos(?:ed|er)\b|\blyrics? (?:by|for)\b|\bco-?wr')
FOUND = re.compile(r'(?i)\b(?:co-?)?found(?:ed|ing|er|ers)\b|\bestablish(?:ed|ing)\b|\blaunch(?:ed|ing)\b|\bset up\b|\bstart(?:ed|ing)\b|'
                   r'\bimprint\b|(?:own|vanity|boutique) (?:record )?label')
FOUND_STRICT = re.compile(r'(?i)\b(?:co-?)?found(?:ed|ing|er|ers)\b|\bestablish(?:ed|ing)\b|\blaunch(?:ed|ing)\b|\bset up\b|\bimprint\b|'
                          r'(?:own|vanity|boutique) (?:record )?label')
_LW = r'(?:record )?label|records\b|recordings\b|imprint|music group'
FOUND_NEAR = re.compile(r'(?i)(?:\b(?:co-?)?found(?:ed|ing|er|ers)|\bestablish(?:ed|ing)|\blaunch(?:ed|ing)|\bset up|\bstart(?:ed|ing))\b'
                        r'[^.;]{0,80}?\b(?:' + _LW + r')|\b(?:' + _LW + r')\b[^.;]{0,60}?\b(?:(?:co-?)?founded|established|launched|set up|started)\b|'
                        r'(?:own|vanity|boutique) (?:record )?label|\bimprint\b')
KW6 = dict(KW)
KW6['WROTE_FOR'] = WRITE          # + gate in hits6: another artist / group mentioned, or "for"
KW6['FOUNDED_LABEL'] = FOUND      # + gate in hits6: founding word near a label word, or a strict founding word + LABEL entity
                                  # (else "formed the band" / "starting in 1985" swamp the pool)
KINDS6 = KINDS | {'BUSINESS'}
QUOTA6 = {'INSPIRED_BY': .20, 'PRODUCED': .15, 'LABEL_DISPUTE': .11, 'LEFT_GROUP_SOLO': .11, 'WROTE_FOR': .12,
          'FOUNDED_LABEL': .11, 'RANDOM': .20}
RARE = ('LABEL_DISPUTE', 'LEFT_GROUP_SOLO', 'FOUNDED_LABEL', 'WROTE_FOR')


def hits6(r, ents):
    t, ms = r['text'], [q for q in r.get('mentions') or [] if q != r['page']]
    types = {ents[q]['type'] for q in ms if q in ents}
    out = []
    for k, rx in KW6.items():
        if not rx.search(t):
            continue
        if k == 'WROTE_FOR' and not (types & {'ARTIST', 'GROUP'} or re.search(r'(?i)\bfor\b', t)):
            continue
        if k == 'FOUNDED_LABEL' and not (FOUND_NEAR.search(t) or ('LABEL' in types and FOUND_STRICT.search(t))):
            continue
        out.append(k)
    return out


def ext_pages(bo):
    """pages of an extension set: page_set.bo in enwiki_intl.sqlite (intl/fetch_pages.py --artists), else the loc corpus artists.json
    rows flagged with that set (build_corpus --extra-artists)."""
    import sqlite3
    pages = set()
    db = ROOT / 'data' / 'intl' / 'enwiki_intl.sqlite'
    if db.exists():
        con = sqlite3.connect(db)
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='page_set'").fetchone():
            pages |= {q for q, in con.execute('SELECT qid FROM page_set WHERE bo = ?', (bo,))}
    ca = C / 'artists.json'
    if ca.exists():
        pages |= {a['qid'] for a in json.load(open(ca, encoding='utf-8')) if a.get(bo) or a.get('bo') == bo}
    return pages


def held_out(n, seed, name, pages_bo=None, floor=25, force=False):
    out_f, pages_f = G / f'{name}_todo.json', G / f'{name}_pages.json'
    if out_f.exists() and not force:
        raise SystemExit(f'{out_f} exists – not overwritten (--force to rebuild)')
    rnd = random.Random(seed)
    ents = {e['qid']: e for e in map(json.loads, open(C / 'entities.jsonl', encoding='utf-8'))}
    rows = [json.loads(l) for l in open(C / 'sentences.jsonl', encoding='utf-8')]
    # pages: never a page of an earlier gold file (dev / test / overlap / a previous held-out set)
    used_pages = set()
    for f in G.glob('*_todo.json'):
        if f != out_f:
            used_pages |= {x['page'] for x in json.load(open(f, encoding='utf-8'))}
    if pages_bo:
        allowed = ext_pages(pages_bo)
        if not allowed:
            raise SystemExit(f'no pages for set {pages_bo!r} (page_set table / corpus flag missing – fetch the pages and rebuild the corpus first)')
    else:
        allowed = {a['qid'] for a in json.load(open(ROOT / 'data' / 'intl' / 'artists.json', encoding='utf-8'))}   # core list
    allowed -= used_pages
    # sentences already shown to the extraction agents as gold (lo_60)
    seen = {(x['page'], x['text']) for x in json.load(open(ROOT / 'data' / 'intl' / 'loc' / 'step3_batches' / 'lo_60.json', encoding='utf-8'))}
    page_ents = defaultdict(set)
    for r in rows:
        page_ents[r['page']].update(r.get('mentions') or [])
    pools, n_cand = defaultdict(list), 0
    for i, r in enumerate(rows):
        if r['page'] not in allowed or r['kind'] not in KINDS6 or len(r['text']) < 25 or (r['page'], r['text']) in seen:
            continue
        n_cand += 1
        hit = hits6(r, ents)
        for k in hit:
            pools[k].append(i)
        if not hit:
            pools['RANDOM'].append(i)
    if not n_cand:
        raise SystemExit('no candidate sentence on the allowed pages – is the set in the loc corpus (build_corpus --extra-artists)?')
    # stratified draw: rare relations first so their floor is met, then the frequent ones, RANDOM last (20 %)
    order = list(RARE) + ['INSPIRED_BY', 'PRODUCED', 'RANDOM']
    pick, strata, taken, keys = [], {}, set(), set()
    for k in order:
        want = max(int(round(n * QUOTA6[k])), floor if k in RARE else 0)
        pool = [i for i in pools[k] if i not in taken and (rows[i]['page'], rows[i]['text']) not in keys]
        got = rnd.sample(pool, min(len(pool), want))
        pick += got; taken |= set(got); strata[k] = len(got)
        keys |= {(rows[i]['page'], rows[i]['text']) for i in got}   # (page, text) is the key: a repeated sentence is drawn once
    out = []
    for i in sorted(taken):
        r = rows[i]
        prev = rows[i - 1]['text'] if i and rows[i - 1]['page'] == r['page'] and rows[i - 1]['section'] == r['section'] else ''
        cand = [r['page']] + [q for q in r.get('mentions') or [] if q != r['page']] + \
               sorted(q for q in page_ents[r['page']] if q not in set(r.get('mentions') or []) and q != r['page'])[:40]
        out.append({
            'gid': hashlib.md5((r['page'] + '|' + r['text']).encode()).hexdigest()[:12], 'page': r['page'], 'page_title': r['title'],
            'section': r['section'], 'kind': r['kind'], 'prev': prev, 'text': r['text'],
            'entities': [{'qid': q, 'name': ents[q]['name'], 'type': ents[q]['type']} for q in cand if q in ents]})
    assert len({x['gid'] for x in out}) == len(out)
    # keyword coverage of the final sample (a sentence can carry several keyword families)
    cover = {k: sum(1 for i in taken if k in hits6(rows[i], ents)) for k in KW6}
    pg = defaultdict(lambda: [None, 0])
    for x in out:
        pg[x['page']][0] = x['page_title']; pg[x['page']][1] += 1
    G.mkdir(parents=True, exist_ok=True)
    out_f.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding='utf-8')
    meta = {'set': name, 'source': f'page_set bo={pages_bo}' if pages_bo else 'core artists.json', 'seed': seed, 'n_target': n,
            'n_sentences': len(out), 'n_pages': len(pg),
            'excluded': {'gold_pages': len(used_pages), 'lo_60_sentences': len(seen)},
            'strata_drawn': strata, 'keyword_coverage': cover, 'pool_sizes': {k: len(v) for k, v in pools.items()},
            'pages': [{'qid': q, 'title': t, 'n': c} for q, (t, c) in sorted(pg.items(), key=lambda z: z[1][0] or '')]}
    pages_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
    print(name, 'câu', len(out), 'trang', len(pg), '| tầng', strata, '| phủ từ khoá', cover, '| pool', meta['pool_sizes'])


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=None, help='800 (dev/test), 350 (--test2), 250 (--pages-from)')
    ap.add_argument('--seed', type=int, default=None)
    ap.add_argument('--test2', action='store_true', help='held-out test2 sample from core pages outside dev / test')
    ap.add_argument('--pages-from', nargs='+', metavar='SPEC', help='page_set bo=<set>: held-out sample from an extension set')
    ap.add_argument('--floor', type=int, default=25, help='minimum sentences for each rare relation stratum')
    ap.add_argument('--force', action='store_true', help='overwrite an existing held-out todo file')
    a = ap.parse_args()
    if a.pages_from:
        if a.pages_from[0] != 'page_set' or len(a.pages_from) != 2 or not a.pages_from[1].startswith('bo='):
            ap.error('--pages-from page_set bo=<set>')
        bo = a.pages_from[1][3:]
        held_out(a.n or 250, 23 if a.seed is None else a.seed, 'test2_usuk' if bo == 'ext_usuk' else f'test2_{bo}',
                 pages_bo=bo, floor=a.floor, force=a.force)
    elif a.test2:
        held_out(a.n or 350, 17 if a.seed is None else a.seed, 'test2', floor=a.floor, force=a.force)
    else:
        main(a.n or 800, 7 if a.seed is None else a.seed)
