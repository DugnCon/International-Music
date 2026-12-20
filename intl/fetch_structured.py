"""International music network – structured relations from Wikidata (SPARQL) for the artists in data/intl/artists.json.

Outputs data/intl/structured/*.jsonl:
  influence.jsonl      a wdt:P737 b (a influenced by b), both in the artist list          {a, b, source}
  produced.jsonl       works (P175 performer = artist) with producer P162 = another artist   {producer, artist, n_works, works}
  membership.jsonl     person P463 group / group P527 person, both in list, with P580/P582   {person, group, start, end, source}
  labels_signed.jsonl  artist P264 record label (any label), with P580/P582                  {artist, label, label_name, start, end}
  wrote_for.jsonl      works (P175 performer = artist) with composer P86 / lyricist P676 = another artist
                       who is not also a performer of that work                              {writer, artist, n_works, works}
  founded_label.jsonl  record labels (P31/P279* Q18127) whose founder P112 is an artist     {artist, label, label_name, inception}
Artists are queried in VALUES batches; files are rewritten on every run (re-runnable).

Run: python3 intl/fetch_structured.py [--batch 150] [--only wrote_for founded_label ...]
"""
import argparse
import json
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'intl' / 'structured'
UA = {'User-Agent': 'intl-music-kg-student-project/0.1 (educational)'}
SPARQL = 'https://query.wikidata.org/sparql'


def sparql(q, tries=5):
    data = urllib.parse.urlencode({'query': q, 'format': 'json'}).encode()
    for k in range(tries):
        try:
            req = urllib.request.Request(SPARQL, data=data, headers={**UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)['results']['bindings']
        except Exception as ex:
            print('  sparql retry', k, ex)
            time.sleep(10 * (k + 1))
    print('  sparql FAILED after', tries, 'tries')
    return []


def qid(uri):
    return uri.rsplit('/', 1)[-1]


def val(b, k):
    return b[k]['value'] if k in b else None


def day(b, k):
    v = val(b, k)
    return v[:10] if v else None


def batched(qids, size, query, sleep=1.5):
    rows = []
    for i in range(0, len(qids), size):
        values = ' '.join('wd:' + q for q in qids[i:i + size])
        rows += sparql(query.replace('VALS', values))
        print(f'  {min(i + size, len(qids))}/{len(qids)} rows={len(rows)}')
        time.sleep(sleep)
    return rows


def write(name, rows):
    with open(OUT / name, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    return len(rows)


def influence(qids, known, size):
    q = 'SELECT DISTINCT ?a ?b WHERE { VALUES ?a { VALS } ?a wdt:P737 ?b . }'
    pairs = {(qid(val(b, 'a')), qid(val(b, 'b'))) for b in batched(qids, size, q)}
    return [{'a': a, 'b': b, 'source': 'wikidata:P737'} for a, b in sorted(pairs) if b in known and a != b]


def aggregate(works, key):
    out = []
    for (x, p), ws in sorted(works.items()):
        labels = sorted(l for l in ws.values() if l)
        out.append({key: x, 'artist': p, 'n_works': len(ws), 'works': labels[:5]})
    return out


def produced(qids, known, size):
    # the producer must not also be a performer of that work (Taylor Swift producing her own "Fortnight" feat. Post Malone is not
    # "Taylor Swift produced for Post Malone")
    q = """SELECT DISTINCT ?w ?p ?x ?wl WHERE { VALUES ?p { VALS } ?w wdt:P175 ?p ; wdt:P162 ?x .
             FILTER NOT EXISTS { ?w wdt:P175 ?x }
             OPTIONAL { ?w rdfs:label ?wl FILTER(LANG(?wl) = 'en') } }"""
    works = defaultdict(dict)
    for b in batched(qids, size, q):
        p, x = qid(val(b, 'p')), qid(val(b, 'x'))
        if x in known and x != p:
            works[(x, p)][qid(val(b, 'w'))] = val(b, 'wl')
    return aggregate(works, 'producer')


def wrote_for(qids, known, size):
    q = """SELECT DISTINCT ?w ?p ?y ?wl WHERE { VALUES ?p { VALS } ?w wdt:P175 ?p ; wdt:P86|wdt:P676 ?y .
             FILTER NOT EXISTS { ?w wdt:P175 ?y }
             OPTIONAL { ?w rdfs:label ?wl FILTER(LANG(?wl) = 'en') } }"""
    works = defaultdict(dict)
    for b in batched(qids, size, q):
        p, y = qid(val(b, 'p')), qid(val(b, 'y'))
        if y in known and y != p:
            works[(y, p)][qid(val(b, 'w'))] = val(b, 'wl')
    return aggregate(works, 'writer')


def founded_label(qids, size):
    q = """SELECT DISTINCT ?a ?l ?ll ?inc WHERE { VALUES ?a { VALS } ?l wdt:P112 ?a ; wdt:P31/wdt:P279* wd:Q18127 .
             OPTIONAL { ?l rdfs:label ?ll FILTER(LANG(?ll) = 'en') } OPTIONAL { ?l wdt:P571 ?inc } }"""
    rows = {}
    for b in batched(qids, size, q):
        a, l = qid(val(b, 'a')), qid(val(b, 'l'))
        inc = val(b, 'inc')
        year = int(inc[:4]) if inc and inc[:4].isdigit() else None
        r = rows.setdefault((a, l), {'artist': a, 'label': l, 'label_name': val(b, 'll'), 'inception': year})
        if year and (r['inception'] is None or year < r['inception']):
            r['inception'] = year
    return [rows[k] for k in sorted(rows)]


def membership(persons, groups, size):
    # P463 statements on the person, and P527 statements on the group (each with optional start/end qualifiers)
    qp = """SELECT ?p ?g ?s ?e WHERE { VALUES ?p { VALS } ?p p:P463 ?st . ?st ps:P463 ?g .
              OPTIONAL { ?st pq:P580 ?s } OPTIONAL { ?st pq:P582 ?e } }"""
    qg = """SELECT ?p ?g ?s ?e WHERE { VALUES ?g { VALS } ?g p:P527 ?st . ?st ps:P527 ?p .
              OPTIONAL { ?st pq:P580 ?s } OPTIONAL { ?st pq:P582 ?e } }"""
    rows = {}
    for src, q, ids in (('wikidata:P463', qp, persons), ('wikidata:P527', qg, groups)):
        for b in batched(sorted(ids), size, q):
            p, g = qid(val(b, 'p')), qid(val(b, 'g'))
            if p not in persons or g not in groups:
                continue
            r = rows.setdefault((p, g), {'person': p, 'group': g, 'start': None, 'end': None, 'source': []})
            r['start'] = r['start'] or day(b, 's')
            r['end'] = r['end'] or day(b, 'e')
            if src not in r['source']:
                r['source'].append(src)
    for r in rows.values():
        r['source'] = '+'.join(r['source'])
    return [rows[k] for k in sorted(rows)]


def labels_signed(qids, size):
    q = """SELECT ?a ?l ?ll ?s ?e WHERE { VALUES ?a { VALS } ?a p:P264 ?st . ?st ps:P264 ?l .
             OPTIONAL { ?l rdfs:label ?ll FILTER(LANG(?ll) = 'en') }
             OPTIONAL { ?st pq:P580 ?s } OPTIONAL { ?st pq:P582 ?e } }"""
    rows = {}
    for b in batched(qids, size, q):
        a, l = qid(val(b, 'a')), qid(val(b, 'l'))
        r = rows.setdefault((a, l), {'artist': a, 'label': l, 'label_name': val(b, 'll'), 'start': None, 'end': None})
        r['start'] = r['start'] or day(b, 's')
        r['end'] = r['end'] or day(b, 'e')
    return [rows[k] for k in sorted(rows)]


def main(size, only):
    OUT.mkdir(parents=True, exist_ok=True)
    artists = json.load(open(ROOT / 'data' / 'intl' / 'artists.json', encoding='utf-8'))
    qids = [a['qid'] for a in artists]
    known = set(qids)
    persons = {a['qid'] for a in artists if a['kind'] == 'person'}
    groups = {a['qid'] for a in artists if a['kind'] == 'group'}
    parts = {
        'influence': lambda: influence(qids, known, size),
        'produced': lambda: produced(qids, known, max(25, size // 3)),
        'membership': lambda: membership(persons, groups, size),
        'labels_signed': lambda: labels_signed(qids, size),
        'wrote_for': lambda: wrote_for(qids, known, max(25, size // 3)),
        'founded_label': lambda: founded_label(qids, size),
    }
    counts = {}
    for name, fn in parts.items():
        if only and name not in only:
            continue
        print(name)
        counts[name + '.jsonl'] = write(name + '.jsonl', fn())
    print('\n'.join(f'{k}: {v}' for k, v in counts.items()))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch', type=int, default=150)
    ap.add_argument('--only', nargs='*', default=None)
    args = ap.parse_args()
    main(args.batch, args.only)
