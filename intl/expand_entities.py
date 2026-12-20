"""Expand the entity set with musicians / groups / record labels that the artist pages link to but that are outside the 2,000 chosen
artists (diagnosis 17/12: 218 of 401 gold edges pointed to such people, so their edges were lost).

1. collect unresolved wikilink targets of a corpus (sentences.jsonl 'unlinked' + infobox 'unlinked': associated acts, members, labels)
2. enwiki: title → Wikidata QID following redirects (prop=pageprops, redirects=1), also keeping every alias title that led there
3. Wikidata: claims P31 / P106 / P27 / P495 / P136 / P264 / P463 + labels en / vi; labels of the P31 / P106 values
4. keep: human whose main career is music (build_corpus.music_person on P106) → ARTIST; music group (band, duo, ensemble …) → GROUP; record label → LABEL; Vietnamese (Q881) and the chosen artists out
5. guards (build_corpus.title_ok / extra_type_ok, off with --no-guards): LABEL only when P31 says record label / record company; no comedy /
   fictional / tribute groups; a redirect title that shares no word with its target and whose form says another type (Tijuana Brass →
   Herb Alpert, Tim Simenon → Bomb the Bass, Sounds Interchange → Change Records) is not kept as a title of the entity.
   --min: a title linked in a sentence with a relation keyword (filter_candidates.KW) is kept even below --min (--no-kw-exempt = old rule)
Output data/intl/expand/extra_entities.json [{qid, name, name_vi, type, titles, n_mentions, occupations, p31}] + cache
data/intl/expand/cache.sqlite (re-runnable). ONE API process; polite sleep / back-off.

Run: python3 intl/expand_entities.py --corpus /tmp/opencode/corpus_new [--min 1]
"""
import argparse
import collections
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_corpus import GROUP_P31, NS, extra_type_ok, music_person, norm, title_ok  # noqa: E402
from filter_candidates import KW  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'intl' / 'expand'
UA = {'User-Agent': 'intl-music-kg-student-project/0.1 (educational)'}
LABEL_P31 = re.compile(r'(?i)record label|record company|music company|independent record label')


def get(url, params, tries=8):
    for i in range(tries):
        try:
            r = requests.get(url, params={**params, 'format': 'json'}, headers=UA, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(int(r.headers.get('Retry-After', 0) or 0) or min(120, 5 * 2 ** i)); continue
            return r.json()
        except Exception:
            time.sleep(min(120, 5 * 2 ** i))
    raise RuntimeError('API failed: ' + url)


def count_titles(C, kw_exempt=True):
    """mention counts of unresolved link titles in corpus dir C: sentence 'unlinked' (+1 each) and infobox relation fields (+3 each);
    kw_titles = titles linked in a sentence with a relation keyword. Shared with intl/select_us_uk.py."""
    C = Path(C)
    cnt, kw_titles = collections.Counter(), set()
    for l in open(C / 'sentences.jsonl', encoding='utf-8'):
        s = json.loads(l)
        ts = [t.split('#')[0].strip() for t in s.get('unlinked') or []]
        cnt.update(ts)
        if ts and kw_exempt and any(rx.search(s['text']) for rx in KW.values()):
            kw_titles.update(ts)   # Mree / GoodLuck / Kool Kojak: one mention, but in a relation sentence
    for l in open(C / 'infobox.jsonl', encoding='utf-8'):
        r = json.loads(l)
        for f in ('associated_acts', 'current_members', 'past_members', 'members', 'label'):
            for t in (r.get(f) or {}).get('unlinked') or []:
                cnt[t.split('#')[0].strip()] += 3   # infobox relations weigh more
    return cnt, kw_titles


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--corpus', required=True)
    ap.add_argument('--min', type=int, default=1, help='minimum number of mentions of a title')
    ap.add_argument('--no-kw-exempt', action='store_true', help='old rule: --min applies to every title (by default a title linked in a '
                    'sentence with a relation keyword is kept even when mentioned fewer than --min times)')
    ap.add_argument('--no-guards', action='store_true', help='no redirect-type / P31 guards (same as INTL_EXTRA_GUARDS=0)')
    a = ap.parse_args()
    if a.no_guards:
        import build_corpus
        build_corpus.EXTRA_GUARDS = False
    C = Path(a.corpus)
    cnt, kw_titles = count_titles(C, not a.no_kw_exempt)
    titles = [t for t, n in cnt.items() if (n >= a.min or t in kw_titles) and t and not NS.match(t) and not t.startswith(':')]
    print('tiêu đề chưa khớp', len(cnt), '| xét', len(titles), '| trong đó dưới --min nhưng ở câu có từ khoá quan hệ',
          sum(1 for t in titles if cnt[t] < a.min))
    OUT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(OUT / 'cache.sqlite', timeout=300)
    db.execute('CREATE TABLE IF NOT EXISTS t2q (title TEXT PRIMARY KEY, qid TEXT, canon TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS ent (qid TEXT PRIMARY KEY, json TEXT)')
    done = {r[0] for r in db.execute('SELECT title FROM t2q')}
    todo = [t for t in titles if t not in done]
    for i in range(0, len(todo), 50):
        part = todo[i:i + 50]
        j = get('https://en.wikipedia.org/w/api.php', {'action': 'query', 'titles': '|'.join(part), 'redirects': 1, 'prop': 'pageprops',
                                                      'ppprop': 'wikibase_item', 'formatversion': 2})
        q = j.get('query', {})
        m = {}
        for x in q.get('normalized', []) + q.get('redirects', []):
            m[x['from']] = x['to']
        page = {p['title']: (p.get('pageprops') or {}).get('wikibase_item') for p in q.get('pages', [])}
        for t in part:
            c = t
            for _ in range(3):
                c = m.get(c, c)
            db.execute('INSERT OR REPLACE INTO t2q VALUES (?,?,?)', (t, page.get(c), c))
        db.commit()
        if i % 2500 == 0:
            print('  tiêu đề', i, '/', len(todo), flush=True)
        time.sleep(0.5)
    t2q = {t: (q, c) for t, q, c in db.execute('SELECT title, qid, canon FROM t2q') if q}
    tset = set(titles)   # built once (a set literal inside the comprehension made this O(n²))
    # the chosen artists (data/intl/artists.json + the corpus' artists.json) are already nodes → never "extra"
    core = set()
    for af in (ROOT / 'data' / 'intl' / 'artists.json', C / 'artists.json'):
        if af.exists():
            core |= {x['qid'] for x in json.load(open(af, encoding='utf-8'))}
    qids = sorted({q for t, (q, c) in t2q.items() if t in tset} - core)
    have = {r[0] for r in db.execute('SELECT qid FROM ent')}
    todo = [q for q in qids if q not in have]
    print('QID', len(qids), '| cần lấy', len(todo))
    keep_p = ('P31', 'P106', 'P27', 'P495', 'P136', 'P264', 'P463', 'P569', 'P571')
    for i in range(0, len(todo), 50):
        j = get('https://www.wikidata.org/w/api.php', {'action': 'wbgetentities', 'ids': '|'.join(todo[i:i + 50]), 'props': 'claims|labels',
                                                       'languages': 'en|vi'})
        for q, e in (j.get('entities') or {}).items():
            cl = {p: [s['mainsnak'].get('datavalue', {}).get('value') for s in (e.get('claims') or {}).get(p, [])] for p in keep_p}
            cl = {p: [v.get('id') if isinstance(v, dict) and 'id' in v else v for v in vs if v] for p, vs in cl.items() if vs}
            lab = e.get('labels') or {}
            db.execute('INSERT OR REPLACE INTO ent VALUES (?,?)', (q, json.dumps({'en': (lab.get('en') or {}).get('value'),
                                                                                   'vi': (lab.get('vi') or {}).get('value'), 'claims': cl})))
        db.commit()
        if i % 2500 == 0:
            print('  thực thể', i, '/', len(todo), flush=True)
        time.sleep(0.5)
    ent = {q: json.loads(j) for q, j in db.execute('SELECT qid, json FROM ent')}
    # labels of P31 / P106 values
    need = sorted({v for q in qids for p in ('P31', 'P106') for v in (ent.get(q, {}).get('claims', {}).get(p) or []) if isinstance(v, str)} - set(ent))
    for i in range(0, len(need), 50):
        j = get('https://www.wikidata.org/w/api.php', {'action': 'wbgetentities', 'ids': '|'.join(need[i:i + 50]), 'props': 'labels', 'languages': 'en|vi'})
        for q, e in (j.get('entities') or {}).items():
            lab = e.get('labels') or {}
            db.execute('INSERT OR REPLACE INTO ent VALUES (?,?)', (q, json.dumps({'en': (lab.get('en') or {}).get('value'),
                                                                                   'vi': (lab.get('vi') or {}).get('value'), 'claims': {}})))
        db.commit()
        time.sleep(0.5)
    ent = {q: json.loads(j) for q, j in db.execute('SELECT qid, json FROM ent')}
    L = lambda v: (ent.get(v) or {}).get('en') or ''
    titles_of = collections.defaultdict(list)   # qid → [(title, canonical title it redirects to)]
    for t in titles:
        if t in t2q:
            titles_of[t2q[t][0]].append((t, t2q[t][1]))
    out, why = [], collections.Counter()
    for q in qids:
        e = ent.get(q)
        if not e or not e.get('en'):
            why['khong_co_nhan'] += 1; continue
        cl = e['claims']
        p31 = [L(v) for v in cl.get('P31', [])]
        occ = [L(v) for v in cl.get('P106', [])]
        if 'Q881' in (cl.get('P27') or []) + (cl.get('P495') or []):
            why['viet_nam'] += 1; continue
        if 'Q5' in (cl.get('P31') or []):
            # music evidence: a music occupation AND music is the main career (first P106 or the majority) – no actors / directors /
            # politicians who once sang (same rule build_corpus / step 1 apply to an existing extra_entities.json)
            typ = 'ARTIST' if music_person(occ) else None
        elif any(GROUP_P31.search(x) for x in p31):
            typ = 'GROUP'
        elif any(LABEL_P31.search(x) for x in p31):
            typ = 'LABEL'
        else:
            typ = None
        if not typ:
            why['khong_phai_nhac'] += 1; continue
        if not extra_type_ok(typ, p31):   # "music company" without record label; comedy / fictional / tribute group
            why['p31_bi_chan_' + typ] += 1; continue
        # a redirect title that shares no word with the page it leads to and whose form says another type is not this entity
        tl = [(t, c) for t, c in titles_of[q] if title_ok(t, typ, [c, e['en']])]
        why['tieu_de_doi_loai_bi_bo'] += len(titles_of[q]) - len(tl)
        if not tl:
            why['moi_tieu_de_doi_loai'] += 1; continue
        why[typ] += 1
        out.append({'qid': q, 'name': e['en'], 'name_vi': e.get('vi'), 'type': typ, 'titles': sorted({x for tc in tl for x in tc}),
                    'n_mentions': sum(cnt[t] for t, _ in tl),
                    'occupations': occ[:20], 'p31': p31[:4], 'genres': cl.get('P136', [])[:10], 'labels': cl.get('P264', [])[:10],
                    'member_of': cl.get('P463', [])[:10]})
    out.sort(key=lambda x: -x['n_mentions'])
    (OUT / 'extra_entities.json').write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding='utf-8')
    print(dict(why), '| giữ', len(out), '→', OUT / 'extra_entities.json')
    print('nhắc nhiều nhất:', [(x['name'], x['type'], x['n_mentions']) for x in out[:25]])


if __name__ == '__main__':
    main()
