"""International music network – step 2: fetch English Wikipedia wikitext and Wikidata claims for the chosen artists.

- enwiki (MediaWiki API, 50 titles per request, follows redirects): full wikitext; sections are cut later.
- Wikidata (wbgetentities, 50 ids per request): claims of the artists, plus labels of every item they point to (labels table).
Storage: data/intl/enwiki_intl.sqlite  pages(qid, title, rev_id, wikitext_z) · claims(qid, json) · labels(qid, label, desc, p31)
         · page_set(qid, bo): which artist list a page / claims row came from ('core' = data/intl/artists.json, 'ext_usuk' =
           data/intl/artists_ext_usuk.json); a separate table so the 4-column pages rows and every existing reader stay unchanged.
Re-runnable: already fetched rows are skipped. ONE API process at a time (429 otherwise); Retry-After / exponential back-off.

Run: python3 intl/fetch_pages.py                                                  # core set (data/intl/artists.json)
     python3 intl/fetch_pages.py --artists data/intl/artists_ext_usuk.json [--bo ext_usuk]   # another list, same tables
"""
import argparse
import json
import sqlite3
import time
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'data' / 'intl'
DB = D / 'enwiki_intl.sqlite'
UA = {'User-Agent': 'intl-music-kg-student-project/0.1 (educational; contact: local)'}
WP = 'https://en.wikipedia.org/w/api.php'
WD = 'https://www.wikidata.org/w/api.php'
KEEP_P = ['P31', 'P106', 'P136', 'P264', 'P463', 'P527', 'P737', 'P1066', 'P802', 'P162', 'P175', 'P2031', 'P2032', 'P495', 'P27', 'P569', 'P570',
          'P571', 'P576', 'P166', 'P1303', 'P412', 'P26', 'P1038', 'P3373', 'P40', 'P22', 'P25']


def get(url, params, tries=6):
    u = url + '?' + urllib.parse.urlencode(params)
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=90) as r:
                return json.load(r)
        except Exception as ex:
            ra = getattr(ex, 'headers', None) and ex.headers.get('Retry-After')
            wait = int(ra) if ra and str(ra).isdigit() else min(120, 3 * 2 ** k)   # 429 / 5xx: honour Retry-After, else exponential
            print('  retry', k, ex, '| sleep', wait, flush=True)
            time.sleep(wait)
    return {}


# INTL_FETCH_QID_CHECK (default '1'; '0' = old rule): see the redirect check in main
QID_CHECK = __import__('os').environ.get('INTL_FETCH_QID_CHECK', '1') != '0'


def main(artists=None, bo=None):
    af = Path(artists) if artists else D / 'artists.json'
    bo = bo or ('core' if not artists else 'ext_usuk' if 'usuk' in af.name else af.stem)
    arts = json.load(open(af, encoding='utf-8'))
    db = sqlite3.connect(DB, timeout=120)
    db.executescript("""CREATE TABLE IF NOT EXISTS pages(qid TEXT PRIMARY KEY, title TEXT, rev_id INTEGER, wikitext_z BLOB);
                        CREATE TABLE IF NOT EXISTS claims(qid TEXT PRIMARY KEY, json TEXT);
                        CREATE TABLE IF NOT EXISTS labels(qid TEXT PRIMARY KEY, label TEXT, descr TEXT, p31 TEXT);
                        CREATE TABLE IF NOT EXISTS page_set(qid TEXT PRIMARY KEY, bo TEXT);""")
    # provenance: the core list is recorded first; an existing row is never relabelled (a core artist also listed elsewhere stays core)
    core = json.load(open(D / 'artists.json', encoding='utf-8'))
    db.executemany("INSERT OR IGNORE INTO page_set VALUES (?, 'core')", [(a['qid'],) for a in core])
    db.executemany('INSERT OR IGNORE INTO page_set VALUES (?, ?)', [(a['qid'], bo) for a in arts])
    db.commit()
    print('list', af, '| bo', bo, '| artists', len(arts), flush=True)
    have = {r[0] for r in db.execute('SELECT qid FROM pages')}
    todo = [a for a in arts if a['qid'] not in have]
    print('pages to fetch', len(todo))
    for k in range(0, len(todo), 50):
        part = todo[k:k + 50]
        by_title = {a['title']: a['qid'] for a in part}
        js = get(WP, {'action': 'query', 'prop': 'revisions|pageprops' if QID_CHECK else 'revisions', 'rvprop': 'content|ids',
                      'rvslots': 'main', 'redirects': 1, 'ppprop': 'wikibase_item',
                      'titles': '|'.join(by_title), 'format': 'json', 'formatversion': 2})
        q = js.get('query', {})
        alias = {r['to']: r['from'] for r in q.get('redirects', []) + q.get('normalized', [])}
        redirected = {r['to'] for r in q.get('redirects', [])}
        for p in q.get('pages', []):
            if 'revisions' not in p:
                continue
            t = p['title']
            src = alias.get(t, t)
            src = alias.get(src, src)
            qid = by_title.get(src) or by_title.get(t)
            if not qid:
                continue
            # QID check (usuk_reconcile §3): a page reached through a redirect must carry the requested QID, else it is another
            # entity's page (The Jimi Hendrix Experience → Jimi Hendrix) and is not stored under this QID
            if QID_CHECK and t in redirected and (p.get('pageprops') or {}).get('wikibase_item') != qid:
                print('  bỏ: redirect sang thực thể khác', src, '->', t, (p.get('pageprops') or {}).get('wikibase_item'), '≠', qid, flush=True)
                continue
            rv = p['revisions'][0]
            db.execute('INSERT OR REPLACE INTO pages VALUES (?,?,?,?)', (qid, t, rv['revid'], zlib.compress(rv['slots']['main']['content'].encode())))
        db.commit()
        if k % 500 == 0:
            print('  pages', k + len(part), flush=True)
        time.sleep(0.5)
    have_c = {r[0] for r in db.execute('SELECT qid FROM claims')}
    ids = [a['qid'] for a in arts if a['qid'] not in have_c]
    print('claims to fetch', len(ids))
    targets = set()
    for k in range(0, len(ids), 50):
        js = get(WD, {'action': 'wbgetentities', 'ids': '|'.join(ids[k:k + 50]), 'props': 'claims', 'format': 'json'})
        for q, ent in (js.get('entities') or {}).items():
            cl = {p: [{'v': (s.get('mainsnak', {}).get('datavalue') or {}).get('value'),
                       'q': {qp: [(x.get('datavalue') or {}).get('value') for x in qv] for qp, qv in (s.get('qualifiers') or {}).items() if qp in ('P580', 'P582', 'P585')}}
                      for s in ent.get('claims', {}).get(p, [])] for p in KEEP_P if p in ent.get('claims', {})}
            db.execute('INSERT OR REPLACE INTO claims VALUES (?,?)', (q, json.dumps(cl, ensure_ascii=False)))
        db.commit()
        time.sleep(0.5)
    for (j,) in db.execute('SELECT json FROM claims'):
        for vs in json.loads(j).values():
            for s in vs:
                if isinstance(s['v'], dict) and s['v'].get('id', '').startswith('Q'):
                    targets.add(s['v']['id'])
    have_l = {r[0] for r in db.execute('SELECT qid FROM labels')}
    lids = sorted(targets - have_l)
    print('labels to fetch', len(lids))
    for k in range(0, len(lids), 50):
        js = get(WD, {'action': 'wbgetentities', 'ids': '|'.join(lids[k:k + 50]), 'props': 'labels|descriptions|claims', 'languages': 'en', 'format': 'json'})
        for q, ent in (js.get('entities') or {}).items():
            p31 = [((s.get('mainsnak', {}).get('datavalue') or {}).get('value') or {}).get('id') for s in ent.get('claims', {}).get('P31', [])]
            db.execute('INSERT OR REPLACE INTO labels VALUES (?,?,?,?)', (q, (ent.get('labels', {}).get('en') or {}).get('value'),
                                                                         (ent.get('descriptions', {}).get('en') or {}).get('value'), json.dumps([x for x in p31 if x])))
        db.commit()
        time.sleep(0.5)
    print('pages', db.execute('SELECT count(*) FROM pages').fetchone()[0], '| claims', db.execute('SELECT count(*) FROM claims').fetchone()[0],
          '| labels', db.execute('SELECT count(*) FROM labels').fetchone()[0], '→', DB)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--artists', default=None, help='artist list [{qid, title, ...}] (default data/intl/artists.json = core)')
    ap.add_argument('--bo', default=None, help="set name stored in page_set.bo (default 'core', or 'ext_usuk' for *usuk* lists)")
    a = ap.parse_args()
    main(a.artists, a.bo)
