"""International music network – extension set: ~1,000 MORE popular US / UK musicians (persons, groups, producers, songwriters)
whose pages are fetched on top of the 2,000 core artists (data/intl/artists.json stays unchanged).

Pool A (no API): entities of the enrichment cache data/intl/expand/cache.sqlite (t2q, ent; opened read-only) that
  - pass the music guard: Q5 + build_corpus.music_person on P106 (person / producer), or P31 music group + extra_type_ok (group);
  - are US / UK: persons P27 ∈ {Q30, Q145, Q21, Q22, Q25, Q26, Q174193}, groups P495 ∈ the same set;
  - are not Vietnamese (Q881), not in the core set (data/intl/artists.json, the corpus' artists.json, pages whose page_set.bo is
    'core' or missing). Pages of extension sets (page_set.bo != 'core') are NOT excluded, so a re-run selects the same list;
  - are linked from the corpus: n_mentions = expand_entities.count_titles over the titles that lead to them (title_ok guard: a
    redirect that shares no word with the entity and whose form says another type – e.g. a member redirecting to a band section –
    does not count); persons born before 1900 dropped (same rule as fetch_seeds).
  ranked by n_mentions; entries with >= --min-mentions (3) come first.
Pool B (Wikidata SPARQL, skipped with --dry): when Pool A gives fewer than --n entries with >= --min-mentions, fill up with the
  next US / UK artists by sitelinks (fetch_seeds.ranked approach: same occupation / group classes, P136 genre, born >= 1900,
  enwiki article; persons by P27, groups by P495), skipping core / fetched / Pool A; music_person on the (unordered) P106 labels.
Output: data/intl/artists_ext_usuk.json  [{qid, title, kind (person|group|producer), sitelinks?, n_mentions, via, region}]
  + artists_ext_usuk.meta.json (corpus path + md5 of its files, args, time).
Frozen list: once the output exists it is NEVER overwritten silently. A re-run reuses it (prints a report, exit 0) unless --refresh
is given; --refresh first copies the old list to <out>.bak_<time>.
Corpus: default data/intl/loc/corpus_for_expand (durable copy of the scratch corpus /tmp/opencode/corpus_new that expand_entities
used on 17/12; MD5SUMS in that folder).

Run: python3 intl/select_us_uk.py [--n 1000] [--min-mentions 3] [--dry] [--refresh]   (--dry: no API call, no output file unless --out)
"""
import argparse
import collections
import hashlib
import json
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_corpus import GROUP_P31, MUSIC_OCC, NS, extra_type_ok, music_person, title_ok  # noqa: E402
from expand_entities import count_titles  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'data' / 'intl'
CACHE = D / 'expand' / 'cache.sqlite'
CORPUS = D / 'loc' / 'corpus_for_expand'   # durable copy of /tmp/opencode/corpus_new (QA 3.2)
US = {'Q30'}
UK = {'Q145', 'Q21', 'Q22', 'Q25', 'Q26', 'Q174193'}   # UK, England, Scotland, Wales, Northern Ireland, UK of GB and Ireland
PRODUCER = re.compile(r'(?i)record producer|music producer|\bproducer\b|beatmaker|disc jockey|\bdj\b')
PERFORMER = re.compile(r'(?i)singer|rapper|vocalist')


def region_of(codes):
    c = set(codes or [])
    us, uk = bool(c & US), bool(c & UK)
    return 'US+UK' if us and uk else 'US' if us else 'UK' if uk else None


def person_kind(occ):
    """producer: a production occupation and no performing (singer / rapper / vocalist) one; else person"""
    return 'producer' if any(PRODUCER.search(o) for o in occ) and not any(PERFORMER.search(o) for o in occ) else 'person'


def born_year(cl):
    for v in cl.get('P569') or []:
        m = re.match(r'([+-]\d+)-', (v or {}).get('time', '') if isinstance(v, dict) else '')
        if m:
            return int(m.group(1))
    return None


def known(root=D, corpus=CORPUS):
    """core qids, core-set pages (page_set.bo = 'core' or no page_set row; extension-set pages are NOT returned, so the
    selection does not change after its own pages are fetched – QA 3.1), Wikidata labels"""
    core = set()
    for af in (root / 'artists.json', Path(corpus) / 'artists.json'):
        if af.exists():
            core |= {x['qid'] for x in json.load(open(af, encoding='utf-8'))}
    db = sqlite3.connect(f'file:{root / "enwiki_intl.sqlite"}?mode=ro', uri=True, timeout=120)
    bo = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='page_set'").fetchone():
        bo = dict(db.execute('SELECT qid, bo FROM page_set'))
    fetched = {r[0] for r in db.execute('SELECT qid FROM pages') if bo.get(r[0], 'core') == 'core'}
    labels = {q: l for q, l in db.execute('SELECT qid, label FROM labels') if l}
    return core, fetched, labels


def corpus_md5(corpus):
    out = {}
    for f in sorted(Path(corpus).glob('*')):
        if f.is_file() and f.name != 'MD5SUMS':
            h = hashlib.md5()
            with open(f, 'rb') as fh:
                for b in iter(lambda: fh.read(1 << 20), b''):
                    h.update(b)
            out[f.name] = h.hexdigest()
    return out


def pool_a(corpus, core, fetched, extra_labels):
    cnt, _ = count_titles(corpus, True)
    db = sqlite3.connect(f'file:{CACHE}?mode=ro', uri=True, timeout=300)
    t2q = {t: (q, c) for t, q, c in db.execute('SELECT title, qid, canon FROM t2q') if q}
    ent = {q: json.loads(j) for q, j in db.execute('SELECT qid, json FROM ent')}
    L = lambda v: (ent.get(v) or {}).get('en') or extra_labels.get(v) or ''
    titles_of = collections.defaultdict(list)
    for t, n in cnt.items():
        if t in t2q and t and not NS.match(t) and not t.startswith(':'):
            titles_of[t2q[t][0]].append((t, t2q[t][1]))
    why, out = collections.Counter(), []
    unlabeled_occ = 0
    for q, tl in titles_of.items():
        if q in core:
            why['core'] += 1; continue
        if q in fetched:
            why['da_lay'] += 1; continue
        e = ent.get(q)
        if not e or not e.get('en'):
            why['chua_co_trong_cache'] += 1; continue
        cl = e.get('claims') or {}
        if 'Q881' in (cl.get('P27') or []) + (cl.get('P495') or []):
            why['viet_nam'] += 1; continue
        p31 = [L(v) for v in cl.get('P31', [])]
        if 'Q5' in (cl.get('P31') or []):
            occ_ids = cl.get('P106') or []
            occ = [L(v) for v in occ_ids]
            if occ_ids and not all(occ):
                unlabeled_occ += 1
            if not music_person(occ):
                why['khong_phai_nhac'] += 1; continue
            reg = region_of(cl.get('P27'))
            kind = person_kind(occ)
            typ = 'ARTIST'
            by = born_year(cl)
            if by is not None and by < 1900:
                why['sinh_truoc_1900'] += 1; continue
        elif any(GROUP_P31.search(x) for x in p31):
            if not extra_type_ok('GROUP', p31):
                why['nhom_bi_chan_p31'] += 1; continue
            reg, kind, typ, occ = region_of(cl.get('P495')), 'group', 'GROUP', []
        else:
            why['khong_phai_nghe_si'] += 1; continue
        if not reg:
            why['khong_phai_my_anh'] += 1; continue
        ok = [(t, c) for t, c in tl if title_ok(t, typ, [c, e['en']])]
        if not ok:
            why['moi_tieu_de_doi_loai'] += 1; continue
        canon = collections.Counter(c for _, c in ok).most_common(1)[0][0]
        if '#' in canon:
            why['chuyen_huong_toi_muc'] += 1; continue
        n = sum(cnt[t] for t, _ in ok)
        why['giu'] += 1
        out.append({'qid': q, 'title': canon, 'kind': kind, 'n_mentions': n, 'via': 'poolA:mentions', 'region': reg,
                    'name': e['en'], 'occupations': occ[:8]})
    out.sort(key=lambda x: (-x['n_mentions'], x['title']))
    return out, why, unlabeled_occ, len(ent)


# ---- Pool B: Wikidata SPARQL (fetch_seeds approach, restricted to US / UK) ----
def pool_b(need, skip, min_sl=10):
    import fetch_seeds as fs
    cvals = ' '.join('wd:' + c for c in sorted(US | UK))
    pool = {}
    for c, name in fs.OCC.items():
        q = f"""SELECT ?a ?sl ?art (GROUP_CONCAT(DISTINCT ?ol; separator="|") AS ?occ) (SAMPLE(?cc) AS ?c) WHERE {{
                  ?a wdt:P106 wd:{c} ; wdt:P27 ?cc ; wikibase:sitelinks ?sl . VALUES ?cc {{ {cvals} }} FILTER(?sl >= {min_sl})
                  {fs.MUSIC_FILTER}
                  ?art schema:about ?a ; schema:isPartOf <https://en.wikipedia.org/> .
                  OPTIONAL {{ ?a wdt:P106 ?o . ?o rdfs:label ?ol . FILTER(LANG(?ol) = 'en') }} }}
                GROUP BY ?a ?sl ?art ORDER BY DESC(?sl) LIMIT 1500"""
        rows = fs.sparql(q)
        print('  pool B', name, len(rows), flush=True)
        for b in rows:
            a = fs.qid(b['a']['value'])
            if a in skip or a in pool:
                continue
            occ = [o for o in (b.get('occ') or {}).get('value', '').split('|') if o]
            if sum(1 for o in occ if MUSIC_OCC.search(o)) * 2 < len(occ):
                continue   # unordered P106 → music_person's majority rule only (first-listed rule needs the claim order)
            pool[a] = {'qid': a, 'title': fs.title_of(b['art']['value']), 'kind': person_kind(occ), 'sitelinks': int(b['sl']['value']),
                       'n_mentions': 0, 'via': 'poolB:seed:' + name, 'region': region_of([fs.qid(b['c']['value'])])}
        time.sleep(3)
    for c, name in fs.GROUP.items():
        q = f"""SELECT ?a ?sl ?art (SAMPLE(?cc) AS ?c) WHERE {{ ?a wdt:P31 wd:{c} ; wdt:P495 ?cc ; wikibase:sitelinks ?sl .
                  VALUES ?cc {{ {cvals} }} FILTER(?sl >= {min_sl}) {fs.MUSIC_FILTER}
                  ?art schema:about ?a ; schema:isPartOf <https://en.wikipedia.org/> . }}
                GROUP BY ?a ?sl ?art ORDER BY DESC(?sl) LIMIT 800"""
        rows = fs.sparql(q)
        print('  pool B', name, len(rows), flush=True)
        for b in rows:
            a = fs.qid(b['a']['value'])
            if a not in skip and a not in pool:
                pool[a] = {'qid': a, 'title': fs.title_of(b['art']['value']), 'kind': 'group', 'sitelinks': int(b['sl']['value']),
                           'n_mentions': 0, 'via': 'poolB:seed:' + name, 'region': region_of([fs.qid(b['c']['value'])])}
        time.sleep(3)
    return sorted(pool.values(), key=lambda x: -x['sitelinks'])[:need]


def report(sel, label):
    print(f'== {label}: {len(sel)}')
    print('  kind', dict(collections.Counter(x['kind'] for x in sel)))
    print('  region', dict(collections.Counter(x['region'] for x in sel)))
    print('  via', dict(collections.Counter(x['via'].split(':')[0] for x in sel)))
    ns = [x['n_mentions'] for x in sel]
    bins = [(1, 2), (3, 4), (5, 9), (10, 19), (20, 49), (50, 99), (100, 10 ** 9)]
    print('  mentions', {f'{a}-{b}' if b < 10 ** 9 else f'{a}+': sum(1 for n in ns if a <= n <= b) for a, b in bins},
          '| zero', sum(1 for n in ns if n == 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--corpus', default=str(CORPUS))
    ap.add_argument('--n', type=int, default=1000)
    ap.add_argument('--min-mentions', type=int, default=3)
    ap.add_argument('--dry', action='store_true', help='offline: Pool A only, no SPARQL, no output file unless --out')
    ap.add_argument('--out', default=None)
    ap.add_argument('--top', type=int, default=30)
    ap.add_argument('--refresh', action='store_true', help='re-select and replace an existing output (old one kept as .bak_<time>)')
    a = ap.parse_args()
    out = Path(a.out) if a.out else (None if a.dry else D / 'artists_ext_usuk.json')
    if out and out.exists() and not a.refresh:
        frozen = json.load(open(out, encoding='utf-8'))
        print(f'{out} exists ({len(frozen)} entries): frozen list reused, nothing re-selected (use --refresh to replace it)')
        report(frozen, 'FROZEN')
        return
    core, fetched, labels = known(corpus=a.corpus)
    A, why, unl, n_ent = pool_a(a.corpus, core, fetched, labels)
    print('cache ent rows', n_ent, '| Pool A reasons', dict(why), '| persons with unlabeled P106 values', unl)
    strong = [x for x in A if x['n_mentions'] >= a.min_mentions]
    report(A, 'Pool A (all mentions)')
    report(strong, f'Pool A (>= {a.min_mentions} mentions)')
    sel = strong[:a.n]
    if len(sel) < a.n:
        need = a.n - len(sel)
        if a.dry:
            print(f'[dry] Pool B would be asked for {need} more entries (SPARQL, by sitelinks)')
        else:
            skip = core | fetched | {x['qid'] for x in A}
            sel += pool_b(need, skip)
    # one entry per title / qid
    seen_t, seen_q, final = set(), set(), []
    for x in sel:
        k = x['title'].lower()
        if k in seen_t or x['qid'] in seen_q:
            continue
        seen_t.add(k); seen_q.add(x['qid']); final.append(x)
    report(final, 'SELECTED')
    print(f'top {a.top}:')
    for i, x in enumerate(final[:a.top], 1):
        print(f'  {i:2d}. {x["title"]} ({x["qid"]}) {x["kind"]} {x["region"]} n={x["n_mentions"]} {",".join(x.get("occupations", [])[:3])}')
    if out:
        if out.exists():
            bak = out.with_name(out.name + time.strftime('.bak_%Y%m%d_%H%M%S'))
            shutil.copy2(out, bak)
            print('old list kept as', bak)
        out.with_name(out.stem + '.meta.json').write_text(json.dumps(
            {'corpus': str(Path(a.corpus).resolve()), 'corpus_md5': corpus_md5(a.corpus), 'n': a.n, 'min_mentions': a.min_mentions,
             'selected': len(final), 'time': time.strftime('%Y-%m-%d %H:%M:%S')}, indent=1), encoding='utf-8')
        out.write_text(json.dumps([{k: v for k, v in x.items() if k not in ('name', 'occupations')} for x in final],
                                  ensure_ascii=False, indent=0), encoding='utf-8')
        print('→', out, len(final))


if __name__ == '__main__':
    main()
