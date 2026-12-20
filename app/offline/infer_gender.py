import csv
import json
import re
import sqlite3
import sys
import zlib

RE_VALID = re.compile(r'(?im)^\s*\|\s*giới[ _]tính\s*=\s*\[*\s*(nam|nữ)\b')
RE_TL = re.compile(r'^(Nữ|Nam) [a-zà-ỹđ]')


def main():
    V = sys.argv[1] if len(sys.argv) > 1 else 'v34'
    nodes = {r['node_id']: r for r in csv.DictReader(open(f'data/clean/{V}/nodes_{V}.csv')) if r['type'] == 'NGUOI'}
    db = sqlite3.connect('data/viwiki.sqlite')
    out, tally = {}, {}
    for i, r in nodes.items():
        pid = r.get('page_id')
        if not pid:
            continue
        row = db.execute('SELECT wikitext_z, categories FROM pages WHERE page_id=?', (int(float(pid)),)).fetchone()
        if not row:
            continue
        try:
            txt = zlib.decompress(row[0]).decode() if row[0] else ''
        except Exception:
            txt = row[0] if isinstance(row[0], str) else ''
        try:
            cat = json.loads(row[1] or '[]')
        except Exception:
            cat = []
        gt = {RE_TL.match(c).group(1) for c in cat if isinstance(c, str) and RE_TL.match(c)}
        g = n = None
        m = RE_VALID.search(txt[:6000])
        if m:
            g, n = ('nu' if m.group(1).lower() == 'nữ' else 'nam'), 'hop_thong_tin'
        elif len(gt) == 1:
            g, n = ('nu' if gt == {'Nữ'} else 'nam'), 'the_loai'
        if g:
            out[i] = {'gioi': g, 'nguon': n}
            tally[n] = tally.get(n, 0) + 1
    json.dump(out, open('app/data/gioi_tinh.json', 'w'), ensure_ascii=False)
    print(f'{len(out)}/{len(nodes)} người có giới; theo nguồn: {tally}')


if __name__ == "__main__":
    main()
