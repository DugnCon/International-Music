"""International music network – Vietnamese display labels from Wikidata.

For every item in table labels (genres, countries, labels, occupations…) and every artist qid in data/intl/artists.json,
fetch the 'vi' label (wbgetentities props=labels languages=vi, 50 ids per request, one process, 0.5 s pause, retries with backoff).
Storage: data/intl/enwiki_intl.sqlite  vi_labels(qid, label_vi)  – label_vi is NULL when Wikidata has no Vietnamese label.
Re-runnable: ids already in vi_labels are skipped.

Run: python3 intl/fetch_vi_labels.py
"""
import json
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'data' / 'intl'
DB = D / 'enwiki_intl.sqlite'
UA = {'User-Agent': 'intl-music-kg-student-project/0.1 (educational; contact: local)'}
WD = 'https://www.wikidata.org/w/api.php'


def get(url, params, tries=6):
    u = url + '?' + urllib.parse.urlencode(params)
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=90) as r:
                js = json.load(r)
            if 'error' in js:
                raise RuntimeError(js['error'].get('code'))
            return js
        except Exception as ex:
            wait = 5 * 2 ** k
            if isinstance(ex, urllib.error.HTTPError) and ex.headers.get('Retry-After', '').isdigit():
                wait = max(wait, int(ex.headers['Retry-After']))
            print('  retry', k, ex, 'sleep', wait)
            time.sleep(wait)
    return None


def main():
    arts = json.load(open(D / 'artists.json', encoding='utf-8'))
    db = sqlite3.connect(DB, timeout=300)
    db.execute('CREATE TABLE IF NOT EXISTS vi_labels(qid TEXT PRIMARY KEY, label_vi TEXT)')
    ids = {r[0] for r in db.execute('SELECT qid FROM labels')} | {a['qid'] for a in arts}
    have = {r[0] for r in db.execute('SELECT qid FROM vi_labels')}
    todo = sorted(ids - have)
    print('ids', len(ids), '| to fetch', len(todo))
    failed = 0
    for k in range(0, len(todo), 50):
        part = todo[k:k + 50]
        js = get(WD, {'action': 'wbgetentities', 'ids': '|'.join(part), 'props': 'labels', 'languages': 'vi',
                      'format': 'json', 'maxlag': 5})
        if js is None:
            failed += len(part)
            continue
        ents = js.get('entities') or {}
        for q in part:
            ent = ents.get(q) or {}
            if 'missing' in ent or not ent:
                continue  # deleted/unknown id: leave out so a later run may retry
            lab = ent.get('labels', {}).get('vi') or {}
            db.execute('INSERT OR REPLACE INTO vi_labels VALUES (?,?)', (q, lab.get('value') if lab.get('language') == 'vi' else None))
        db.commit()
        if k % 2000 == 0:
            print('  done', k + len(part))
        time.sleep(0.5)
    n, nv = db.execute('SELECT count(*), count(label_vi) FROM vi_labels').fetchone()
    print('vi_labels', n, '| with vi label', nv, '| failed this run', failed, '→', DB)


if __name__ == '__main__':
    main()
