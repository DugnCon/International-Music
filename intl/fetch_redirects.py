"""International music network – redirects to the chosen artist pages ([[Beatles]], [[Rolling Stones]], [[B.B. King]] …) so that wikilinks
through redirects resolve. Output table redirects(from_title, qid) in data/intl/enwiki_intl.sqlite.

Run: python3 intl/fetch_redirects.py                 # every page
     python3 intl/fetch_redirects.py --ext [ext_usuk]  # only pages of that set (page_set.bo, intl/fetch_pages.py --artists) plus
                                                       # core pages that have no redirect row yet
"""
import sqlite3
import sys
import time
from pathlib import Path

from fetch_pages import DB, WP, get

def main(ext=None):
    db = sqlite3.connect(DB, timeout=120)
    db.execute('CREATE TABLE IF NOT EXISTS redirects(from_title TEXT PRIMARY KEY, qid TEXT)')
    rows = db.execute('SELECT qid, title FROM pages').fetchall()
    if ext:
        db.execute('CREATE TABLE IF NOT EXISTS page_set(qid TEXT PRIMARY KEY, bo TEXT)')
        bo = dict(db.execute('SELECT qid, bo FROM page_set'))
        has_rd = {q for (q,) in db.execute('SELECT DISTINCT qid FROM redirects')}
        rows = [(q, t) for q, t in rows if bo.get(q) == ext or (bo.get(q, 'core') == 'core' and q not in has_rd)]
        print('redirects for set', ext, '+ core pages without redirects:', len(rows), 'pages', flush=True)
    by_title = {t: q for q, t in rows}
    titles = list(by_title)
    for k in range(0, len(titles), 50):
        params = {'action': 'query', 'prop': 'redirects', 'rdlimit': 'max', 'rdnamespace': 0, 'titles': '|'.join(titles[k:k + 50]), 'format': 'json', 'formatversion': 2}
        while True:
            js = get(WP, params)
            for p in js.get('query', {}).get('pages', []):
                for r in p.get('redirects', []):
                    db.execute('INSERT OR REPLACE INTO redirects VALUES (?,?)', (r['title'], by_title.get(p['title'])))
            if 'continue' not in js:
                break
            params.update(js['continue'])
        db.commit()
        time.sleep(0.5)
    print('redirects', db.execute('SELECT count(*) FROM redirects').fetchone()[0])

if __name__ == '__main__':
    a = sys.argv[1:]
    main((a[a.index('--ext') + 1] if a.index('--ext') + 1 < len(a) else 'ext_usuk') if '--ext' in a else None)
