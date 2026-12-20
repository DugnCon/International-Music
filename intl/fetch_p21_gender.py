#!/usr/bin/env python3
"""Lấy giới tính Wikidata P21 cho mọi nút NGUOI của đồ thị pr4.

- wbgetentities, 50 id / lần, props=claims, chỉ giữ P21.
- Tuần tự, nghỉ giữa các lần gọi, User-Agent chung chung, lùi khi 429/5xx.
- Bộ nhớ đệm: data/intl/external/p21_gender_pr4.json  {qid: [p21 qid, ...]}  (danh sách rỗng = không có P21).
  Chạy lại chỉ hỏi những qid chưa có trong đệm.
"""
import csv, json, os, sys, time, gzip, urllib.request, urllib.parse, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODES = os.path.join(ROOT, 'data/clean/intl_loc_core_pr4/nodes_intl_loc_core_pr4.csv')
OUT = os.path.join(ROOT, 'data/intl/external/p21_gender_pr4.json')
API = 'https://www.wikidata.org/w/api.php'
UA = 'music-kg-research-bot/0.1 (offline dataset build; contact via project maintainer)'
DELAY = float(os.environ.get('P21_DELAY', '1.0'))


def get(ids):
    q = urllib.parse.urlencode({'action': 'wbgetentities', 'ids': '|'.join(ids), 'props': 'claims',
                                'format': 'json', 'formatversion': '2', 'maxlag': '5'})
    wait = 5
    for attempt in range(8):
        req = urllib.request.Request(API + '?' + q, headers={'User-Agent': UA, 'Accept-Encoding': 'gzip'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    raw = gzip.decompress(raw)
                d = json.loads(raw)
            if 'error' in d:
                if d['error'].get('code') == 'maxlag':
                    time.sleep(wait); wait = min(wait * 2, 120); continue
                raise RuntimeError(d['error'])
            return d.get('entities', {})
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                ra = e.headers.get('Retry-After')
                time.sleep(int(ra) if ra and ra.isdigit() else wait); wait = min(wait * 2, 300); continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(wait); wait = min(wait * 2, 300)
    raise RuntimeError('quá số lần thử')


def main():
    qids = sorted({r['qid'] for r in csv.DictReader(open(NODES)) if r['type'] == 'NGUOI' and r['qid'].startswith('Q')})
    cache = json.load(open(OUT)) if os.path.exists(OUT) else {}
    todo = [q for q in qids if q not in cache]
    print(f'NGUOI qid: {len(qids)}, đã đệm: {len(cache)}, cần hỏi: {len(todo)}', flush=True)
    for k in range(0, len(todo), 50):
        ids = todo[k:k + 50]
        ents = get(ids)
        redir = {e['redirects']['from']: e for e in ents.values() if isinstance(e, dict) and e.get('redirects')}
        for q in ids:
            # chuyển hướng (gộp mục): wbgetentities có thể trả theo id đích
            e = ents.get(q) or redir.get(q) or {}
            cl = (e.get('claims') or {}).get('P21') or []
            cache[q] = [c['mainsnak'].get('datavalue', {}).get('value', {}).get('id') for c in cl
                        if c.get('rank') != 'deprecated' and c.get('mainsnak', {}).get('snaktype') == 'value']
        if (k // 50) % 10 == 0 or k + 50 >= len(todo):
            json.dump(cache, open(OUT + '.tmp', 'w'), ensure_ascii=False)
            os.replace(OUT + '.tmp', OUT)
            print(f'{min(k + 50, len(todo))}/{len(todo)}', flush=True)
        time.sleep(DELAY)
    json.dump(cache, open(OUT + '.tmp', 'w'), ensure_ascii=False)
    os.replace(OUT + '.tmp', OUT)
    print('xong', len(cache), flush=True)


if __name__ == '__main__':
    main()
