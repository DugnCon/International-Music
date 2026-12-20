"""International music network – step 1: choose ~2,000 artists (persons and groups) with an English Wikipedia article.

Seeds (Wikidata SPARQL): singers / singer-songwriters / rappers / musicians / record producers / composers and musical groups,
ranked by sitelinks (number of Wikipedia language editions = objective popularity), plus Rock and Roll Hall of Fame inductees.
Expansion (1 step from the seeds): influenced by (P737), member of (P463) / has part (P527), producers (P162) of albums and songs
whose performer (P175) is a seed. Output: data/intl/artists.json  [{qid, title, kind, sitelinks, via}]

Run: python3 intl/fetch_seeds.py [--n 2000]
"""
import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'intl'
UA = {'User-Agent': 'intl-music-kg-student-project/0.1 (educational; contact: local)'}
SPARQL = 'https://query.wikidata.org/sparql'
OCC = {'Q177220': 'singer', 'Q488205': 'singer-songwriter', 'Q2252262': 'rapper', 'Q639669': 'musician', 'Q183945': 'record producer',
       'Q36834': 'composer', 'Q753110': 'songwriter'}
GROUP = {'Q215380': 'musical group', 'Q5741069': 'rock band', 'Q9212979': 'musical duo', 'Q216337': 'girl group', 'Q641066': 'boy band'}


def sparql(q, tries=4):
    url = SPARQL + '?' + urllib.parse.urlencode({'query': q, 'format': 'json'})
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return json.load(r)['results']['bindings']
        except Exception as ex:
            print('  sparql retry', k, ex)
            time.sleep(5 * (k + 1))
    return []


# popular-music artists only: a music genre (P136) is required, and persons born 1900 or later (removes Goethe, Luther, da Vinci,
# Nietzsche… whom Wikidata also tags "composer" / "musician")
MUSIC_FILTER = '?a wdt:P136 ?genre . OPTIONAL { ?a wdt:P569 ?born } FILTER(!BOUND(?born) || YEAR(?born) >= 1900)'


def qid(uri):
    return uri.rsplit('/', 1)[-1]


def title_of(url):
    return urllib.parse.unquote(url.rsplit('/wiki/', 1)[-1]).replace('_', ' ')


def ranked(cls_prop, cls, min_sl, limit):
    q = f"""SELECT DISTINCT ?a ?sl ?art WHERE {{ ?a wdt:{cls_prop} wd:{cls} ; wikibase:sitelinks ?sl . FILTER(?sl >= {min_sl})
              {MUSIC_FILTER}
              ?art schema:about ?a ; schema:isPartOf <https://en.wikipedia.org/> . }} ORDER BY DESC(?sl) LIMIT {limit}"""
    return [(qid(b['a']['value']), title_of(b['art']['value']), int(b['sl']['value'])) for b in sparql(q)]


def main(n):
    OUT.mkdir(parents=True, exist_ok=True)
    pool = {}

    def add(q, t, kind, sl, via):
        if q not in pool:
            pool[q] = {'qid': q, 'title': t, 'kind': kind, 'sitelinks': sl, 'via': via}

    for c, name in OCC.items():
        rows = ranked('P106', c, 25, 900)
        print(name, len(rows))
        for q, t, sl in rows:
            add(q, t, 'person', sl, 'seed:' + name)
        time.sleep(2)
    for c, name in GROUP.items():
        rows = ranked('P31', c, 25, 500)
        print(name, len(rows))
        for q, t, sl in rows:
            add(q, t, 'group', sl, 'seed:' + name)
        time.sleep(2)
    hof = sparql("""SELECT ?a ?sl ?art ?g WHERE { ?a wdt:P166 wd:Q179191 ; wikibase:sitelinks ?sl . OPTIONAL { ?a wdt:P31 ?g } """ + MUSIC_FILTER + """
                   ?art schema:about ?a ; schema:isPartOf <https://en.wikipedia.org/> . }""")
    for b in hof:
        add(qid(b['a']['value']), title_of(b['art']['value']), 'group' if b.get('g') and qid(b['g']['value']) in GROUP else 'person',
            int(b['sl']['value']), 'seed:rock_hall_of_fame')
    print('seeds before cut', len(pool))
    seeds = sorted(pool.values(), key=lambda x: -x['sitelinks'])[: int(n * 0.7)]
    keep = {x['qid']: x for x in seeds}
    ids = ' '.join('wd:' + q for q in keep)
    # one-step expansion through influences, membership and producers (only musicians / groups with an enwiki article)
    exp_q = {
        'influence': 'SELECT DISTINCT ?b ?sl ?art WHERE {{ VALUES ?a {{ {ids} }} {{ ?a wdt:P737 ?b }} UNION {{ ?b wdt:P737 ?a }} '
                     '?b wikibase:sitelinks ?sl ; wdt:P136 ?gb . OPTIONAL {{ ?b wdt:P569 ?bb }} FILTER(!BOUND(?bb) || YEAR(?bb) >= 1900) '
                     '?art schema:about ?b ; schema:isPartOf <https://en.wikipedia.org/> . '
                     '{{ ?b wdt:P106/wdt:P279* wd:Q639669 }} UNION {{ ?b wdt:P31/wdt:P279* wd:Q215380 }} }}',
        'member': 'SELECT DISTINCT ?b ?sl ?art WHERE {{ VALUES ?a {{ {ids} }} {{ ?a wdt:P463 ?b }} UNION {{ ?a wdt:P527 ?b }} UNION {{ ?b wdt:P463 ?a }} '
                  '?b wikibase:sitelinks ?sl ; wdt:P136 ?gb . OPTIONAL {{ ?b wdt:P569 ?bb }} FILTER(!BOUND(?bb) || YEAR(?bb) >= 1900) '
                     '?art schema:about ?b ; schema:isPartOf <https://en.wikipedia.org/> . '
                  '{{ ?b wdt:P106/wdt:P279* wd:Q639669 }} UNION {{ ?b wdt:P31/wdt:P279* wd:Q215380 }} }}',
        'producer': 'SELECT DISTINCT ?b ?sl ?art WHERE {{ VALUES ?a {{ {ids} }} ?w wdt:P175 ?a ; wdt:P162 ?b . '
                    '?b wikibase:sitelinks ?sl ; wdt:P136 ?gb . OPTIONAL {{ ?b wdt:P569 ?bb }} FILTER(!BOUND(?bb) || YEAR(?bb) >= 1900) '
                    '?art schema:about ?b ; schema:isPartOf <https://en.wikipedia.org/> . }}',
    }
    seed_list = list(keep)
    cand = {}
    for via, tmpl in exp_q.items():
        for k in range(0, len(seed_list), 200):
            q = tmpl.format(ids=' '.join('wd:' + x for x in seed_list[k:k + 200]))
            for b in sparql(q):
                bq = qid(b['b']['value'])
                if bq not in keep:
                    c = cand.setdefault(bq, {'qid': bq, 'title': title_of(b['art']['value']), 'kind': 'person', 'sitelinks': int(b['sl']['value']), 'via': []})
                    c['via'].append(via)
            time.sleep(1)
        print('expansion', via, 'candidates so far', len(cand))
    extra = sorted(cand.values(), key=lambda x: (-len(set(x['via'])), -x['sitelinks']))[: n - len(keep)]
    for x in extra:
        x['via'] = 'expand:' + '+'.join(sorted(set(x['via'])))
        keep[x['qid']] = x
    out = sorted(keep.values(), key=lambda x: -x['sitelinks'])
    (OUT / 'artists.json').write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding='utf-8')
    print('artists', len(out), '| seeds', len(seeds), '| expanded', len(extra), '→', OUT / 'artists.json')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=2000)
    main(ap.parse_args().n)
