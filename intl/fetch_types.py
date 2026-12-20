"""International music network – type checks for record labels and genres.

1. label_title_qid.json  enwiki title → {qid, title (canonical after redirects)} for every wikilink in infobox `label`/`labels`
                         fields + the names of LABEL stubs (qid 'label:…') in data/intl/{loc,raw}/corpus/entities.jsonl.
2. label_ok.json         {qid: {is_label, label_en, p31}} for QIDs of step 1 + P264 claims + structured labels_signed/founded_label;
                         is_label ⇔ ?x wdt:P31/wdt:P279* wd:Q18127 (record label).
3. genre_ok.json         {qid: {is_music_genre, label_en}} for every P136 claim value; accepted if P31/P279* reaches Q188451 (music genre)
                         or P279* reaches a genre that is (P31/P279*) a music genre.
Output: data/intl/types/. Re-runnable: cached results are kept, only missing items are queried.

Run: python3 intl/fetch_types.py
"""
import json
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

import mwparserfromhell as mwp

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'data' / 'intl'
DB = D / 'enwiki_intl.sqlite'
OUT = D / 'types'
UA = {'User-Agent': 'intl-music-kg-student-project/0.1 (educational; contact: local)'}
WP = 'https://en.wikipedia.org/w/api.php'
SPARQL = 'https://query.wikidata.org/sparql'
REF = re.compile(r'<ref[^>/]*/>|<ref[^>]*>.*?</ref>', re.S | re.I)


def _open(req, tries=6):
    for k in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as ex:
            wait = 3 * (k + 1)
            if ex.code == 429:
                wait = max(int(ex.headers.get('Retry-After') or 0), 30 * (k + 1))
            print('  retry', k, ex, 'sleep', wait)
            time.sleep(wait)
        except Exception as ex:
            print('  retry', k, ex)
            time.sleep(3 * (k + 1))
    return {}


def get(url, params):
    return _open(urllib.request.Request(url + '?' + urllib.parse.urlencode(params), headers=UA))


def sparql(q):
    data = urllib.parse.urlencode({'query': q, 'format': 'json'}).encode()
    js = _open(urllib.request.Request(SPARQL, data=data, headers={**UA, 'Accept': 'application/sparql-results+json'}))
    return (js.get('results') or {}).get('bindings', []) if js else None


def norm_title(t):
    t = t.split('#')[0].replace('_', ' ').strip()
    t = re.sub(r'\s+', ' ', t)
    if t.startswith(':'):
        t = t[1:].strip()
    return t[:1].upper() + t[1:] if t else ''


def label_targets():
    titles = set()
    db = sqlite3.connect(DB)
    for (z,) in db.execute('SELECT wikitext_z FROM pages'):
        txt = REF.sub('', zlib.decompress(z).decode('utf-8', 'replace'))
        try:
            code = mwp.parse(txt, skip_style_tags=True)
        except Exception:
            continue
        for tpl in code.filter_templates(recursive=True):
            if not str(tpl.name).strip().lower().startswith('infobox'):
                continue
            for f in ('label', 'labels'):
                if tpl.has(f):
                    for wl in tpl.get(f).value.filter_wikilinks(recursive=True):
                        t = norm_title(str(wl.title))
                        if t and not re.match(r'(?i)(file|image|category|wikt|wiktionary|wp|wikipedia|template|help|[a-z]{2,3}(-[a-z]+)?):', t):
                            titles.add(t)
    for part in ('loc', 'raw'):
        p = D / part / 'corpus' / 'entities.jsonl'
        if p.exists():
            for line in open(p, encoding='utf-8'):
                e = json.loads(line)
                if e.get('type') == 'LABEL' and str(e.get('qid', '')).startswith('label:') and e.get('name'):
                    titles.add(norm_title(e['name']))
    titles.discard('')
    return titles


def resolve_titles(titles, cache):
    todo = sorted(t for t in titles if t not in cache)
    print('titles', len(titles), 'to resolve', len(todo))
    for k in range(0, len(todo), 50):
        part = todo[k:k + 50]
        js = get(WP, {'action': 'query', 'prop': 'pageprops', 'ppprop': 'wikibase_item', 'redirects': 1,
                      'titles': '|'.join(part), 'format': 'json', 'formatversion': 2})
        if not js:
            continue
        q = js.get('query', {})
        norm = {r['from']: r['to'] for r in q.get('normalized', [])}
        redir = {r['from']: r['to'] for r in q.get('redirects', [])}
        pages = {p['title']: p for p in q.get('pages', [])}
        for t in part:
            c = norm.get(t, t)
            seen = set()
            while c in redir and c not in seen:
                seen.add(c)
                c = redir[c]
            p = pages.get(c) or {}
            qid = (p.get('pageprops') or {}).get('wikibase_item')
            cache[t] = {'qid': qid, 'title': c if not p.get('missing') else None}
        if k % 1000 == 0:
            print('  resolved', k + len(part))
        time.sleep(0.6)
    return cache


def claim_values(prop):
    out = set()
    for (j,) in sqlite3.connect(DB).execute('SELECT json FROM claims'):
        for s in json.loads(j).get(prop, []):
            if isinstance(s['v'], dict) and str(s['v'].get('id', '')).startswith('Q'):
                out.add(s['v']['id'])
    return out


def batch_check(qids, cache, build_query, key, batch=150):
    todo = sorted(q for q in qids if q not in cache)
    print(key, 'items', len(qids), 'to query', len(todo))
    for k in range(0, len(todo), batch):
        part = todo[k:k + batch]
        rows = sparql(build_query(' '.join('wd:' + q for q in part)))
        if rows is None:
            print('  batch failed', k)
            continue
        info = {q: {key: False, 'label_en': None, 'p31': set()} for q in part}
        for r in rows:
            q = r['x']['value'].rsplit('/', 1)[-1]
            if q not in info:
                continue
            if r.get('ok', {}).get('value') in ('true', '1'):
                info[q][key] = True
            if 'lab' in r:
                info[q]['label_en'] = r['lab']['value']
            if 'p31' in r:
                info[q]['p31'].add(r['p31']['value'].rsplit('/', 1)[-1])
        for q, v in info.items():
            v['p31'] = sorted(v['p31'])
            cache[q] = v
        time.sleep(1.0)
    return cache


def q_label(values):
    return f"""SELECT ?x ?lab ?p31 ?ok WHERE {{
  VALUES ?x {{ {values} }}
  OPTIONAL {{ ?x rdfs:label ?lab FILTER(lang(?lab)='en') }}
  OPTIONAL {{ ?x wdt:P31 ?p31 }}
  BIND(EXISTS {{ ?x wdt:P31/wdt:P279* wd:Q18127 }} AS ?ok)
}}"""


def q_genre(values):
    return f"""SELECT ?x ?lab ?ok WHERE {{
  VALUES ?x {{ {values} }}
  OPTIONAL {{ ?x rdfs:label ?lab FILTER(lang(?lab)='en') }}
  BIND(EXISTS {{ ?x wdt:P279*/wdt:P31/wdt:P279* wd:Q188451 }} AS ?ok)
}}"""


def load(p):
    return json.load(open(p, encoding='utf-8')) if p.exists() else {}


def dump(obj, p):
    json.dump(obj, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=0, sort_keys=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    p1, p2, p3 = OUT / 'label_title_qid.json', OUT / 'label_ok.json', OUT / 'genre_ok.json'
    titles = label_targets()
    tq = resolve_titles(titles, load(p1))
    dump(tq, p1)

    lq = {v['qid'] for v in tq.values() if v.get('qid')} | claim_values('P264')
    for f in ('labels_signed.jsonl', 'founded_label.jsonl'):
        p = D / 'structured' / f
        if p.exists():
            for line in open(p, encoding='utf-8'):
                x = json.loads(line).get('label')
                if x and str(x).startswith('Q'):
                    lq.add(x)
    lab = batch_check(lq, load(p2), q_label, 'is_label')
    dump(lab, p2)

    gen = batch_check(claim_values('P136'), load(p3), q_genre, 'is_music_genre', batch=100)
    for v in gen.values():
        v.pop('p31', None)
    dump(gen, p3)
    print('titles', len(tq), '| labels', len(lab), '| genres', len(gen), '→', OUT)


if __name__ == '__main__':
    main()
