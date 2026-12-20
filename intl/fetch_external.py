"""International network – external supplement for LABEL_DISPUTE and LEFT_GROUP_SOLO (sources beyond the artist pages).

Sources (one API process, polite, cached in data/intl/external/cache.sqlite):
  wd      Wikidata SPARQL: members of the groups (P463 / P527 with end time P582, also members outside the set), group dissolution
          (P576), solo albums of those members (album with P175 = the person only, P577 date) → LEFT_GROUP_SOLO candidates
          (method 'wikidata:P463_end+solo_album' / 'wikidata:P576_dissolved+solo_album').
  pages   English Wikipedia wikitext of: member pages outside the set, record-label pages, pages of lawsuit categories,
          pages found by per-artist search (list=search) about lawsuits with record labels. Pageprops wikibase_item → QID.
  search  per-artist list=search queries (lawsuit / sued / breach of contract + label) → titles fetched by `pages`.
  cands   sentence candidates → data/intl/external/cand_{dispute,solo}.jsonl (read and judged by an agent, decisions in
          data/intl/external/judgments.jsonl: {cid, rel, ok, src, dst, year, ben_kien, loai, note}).
  build   judged candidates → data/intl/external/edges.jsonl (step-edge layout of step1_infobox_structured.py) + new_nodes.json.

Run: python3 intl/fetch_external.py wd|search|pages|cands|build [--ext-sets ext_usuk[,ext_x|all]] [--core-only]
Set: the core artists (data/intl/artists.json) ONLY by default (a core-only rebuild is unchanged, QA 3.3). Extension sets fetched into
enwiki_intl.sqlite (page_set.bo != 'core', e.g. ext_usuk from intl/fetch_pages.py --artists) are OPT-IN: --ext-sets ext_usuk (comma
list, 'all' = every non-core set), or env INTL_EXT_SETS=ext_usuk. --core-only (or INTL_EXT_SETS=0) overrides both. Outputs that a stage rebuilds
from the set are supersets; search_hits.json is merged (never loses an artist), the API cache and judgments.jsonl are append-only,
and candidate ids are content hashes, so earlier judgments still apply.
"""
import collections
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import zlib
from pathlib import Path

import mwparserfromhell as mw
import requests

ROOT = Path(__file__).resolve().parents[1]
# INTL_DATA_DIR (release core_v1): read every data/intl input from a frozen snapshot (data/intl/freeze_core_v1) instead of the live
# dir; unset = data/intl as before. Outputs are given explicitly (--out / --out-dir) in the frozen chain.
D = Path(__import__('os').environ['INTL_DATA_DIR']).resolve() if __import__('os').environ.get('INTL_DATA_DIR') else ROOT / 'data' / 'intl'
OUT = D / 'external'
OUT.mkdir(parents=True, exist_ok=True)
UA = 'intl-music-kg-student-project/0.1 (educational)'
WP = 'https://en.wikipedia.org/w/api.php'
SPARQL = 'https://query.wikidata.org/sparql'
S = requests.Session()
S.headers['User-Agent'] = UA
_last = [0.0]
PACE = [0.7]


# ---------------------------------------------------------------- http + cache
def cache():
    c = sqlite3.connect(OUT / 'cache.sqlite', timeout=120)
    c.execute('CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v BLOB)')
    return c


CC = None


def cget(k):
    r = CC.execute('SELECT v FROM kv WHERE k=?', (k,)).fetchone()
    return json.loads(zlib.decompress(r[0])) if r else None


def cput(k, v):
    CC.execute('INSERT OR REPLACE INTO kv VALUES (?,?)', (k, zlib.compress(json.dumps(v, ensure_ascii=False).encode())))
    CC.commit()


def http(url, params, post=False):
    for k in range(10):
        wait = PACE[0] - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = (S.post if post else S.get)(url, params=None if post else params, data=params if post else None, timeout=90)
        except requests.RequestException as e:
            print('  net', e, flush=True); time.sleep(10 * (k + 1)); continue
        if r.status_code in (429, 503, 502, 504):
            ra = r.headers.get('Retry-After')
            w = min(900, int(ra) if ra and ra.isdigit() else 30 * 2 ** k)
            print(f'  {r.status_code} → sleep {w}s', flush=True); time.sleep(w); continue
        r.raise_for_status()
        try:
            j = r.json()
        except ValueError:
            print('  truncated json → retry', flush=True); time.sleep(5 * (k + 1)); continue
        if isinstance(j, dict) and j.get('error', {}).get('code') == 'maxlag':
            print('  maxlag', flush=True); time.sleep(10); continue
        return j
    raise RuntimeError('too many retries ' + url)


def sparql(q):
    k = 'sparql:' + q
    v = cget(k)
    if v is None:
        v = http(SPARQL, {'query': q, 'format': 'json'}, post=True)['results']['bindings']
        cput(k, v)
    return v


def wp(params):
    p = dict(params, action='query', format='json', formatversion=2, maxlag=5)
    k = 'wp:' + json.dumps(p, sort_keys=True)
    p.pop('maxlag')   # read-only queries: maxlag kept only in the cache key (compatibility with cached entries)
    v = cget(k)
    if v is None:
        v = http(WP, p); cput(k, v)
    return v


def val(b, k):
    x = b.get(k, {}).get('value')
    return x.rsplit('/', 1)[-1] if x and x.startswith('http://www.wikidata.org/entity/') else x


# ---------------------------------------------------------------- set / entities
def _ext_sets():
    """extension sets requested explicitly (opt-in); empty = core only"""
    v = None
    for i, x in enumerate(sys.argv):
        if x == '--ext-sets' and i + 1 < len(sys.argv):
            v = sys.argv[i + 1]
        elif x.startswith('--ext-sets='):
            v = x.split('=', 1)[1]
    if v is None:
        v = os.environ.get('INTL_EXT_SETS', '')
    if '--core-only' in sys.argv or v.strip() in ('', '0'):
        return set()
    return {'all' if b.strip() == '1' else b.strip() for b in v.split(',') if b.strip()}   # legacy INTL_EXT_SETS=1 = all


EXT_SETS = _ext_sets()   # {'ext_usuk'} / {'all'} / set() = core only
CORE_ONLY = not EXT_SETS
EXT = {}   # qid → set name of the extension artists in the current set (filled by load_set)


def ext_artists():
    """extension artists: page_set rows with bo != 'core' that have a fetched page; title = the fetched page title, kind / sitelinks /
    n_mentions from the set's list file (data/intl/artists_<bo>.json) when present"""
    db = ro_db()
    if CORE_ONLY or not db.execute("SELECT 1 FROM sqlite_master WHERE name='page_set'").fetchone():
        return []
    rows = db.execute("SELECT s.qid, s.bo, p.title FROM page_set s JOIN pages p ON p.qid = s.qid WHERE s.bo != 'core'").fetchall()
    if 'all' not in EXT_SETS:
        rows = [r for r in rows if r[1] in EXT_SETS]
    meta = {}
    for bo in {b for _, b, _ in rows}:
        f = D / ('artists_' + bo + '.json')
        if f.exists():
            meta.update({a['qid']: a for a in json.load(open(f, encoding='utf-8'))})
    out = []
    for q, bo, t in rows:
        m = meta.get(q, {})
        out.append({'qid': q, 'title': t, 'kind': 'group' if m.get('kind') == 'group' else 'person', 'sitelinks': m.get('sitelinks') or 0,
                    'n_mentions': m.get('n_mentions') or 0, 'bo': bo})
    return sorted(out, key=lambda a: (-a['n_mentions'], -a['sitelinks'], a['title']))


def load_set():
    arts = json.load(open(D / 'artists.json', encoding='utf-8'))
    core_q = {a['qid'] for a in arts}
    ext = [a for a in ext_artists() if a['qid'] not in core_q]
    EXT.clear(); EXT.update({a['qid']: a['bo'] for a in ext})
    arts = arts + ext
    kind = {a['qid']: a['kind'] for a in arts}
    for p in (D / 'loc' / 'corpus' / 'artists.json', D / 'raw' / 'corpus' / 'artists.json'):
        try:
            for a in json.load(open(p, encoding='utf-8')):
                if a.get('kind') == 'group':
                    kind[a['qid']] = 'group'
        except Exception:
            pass
    title = {a['qid']: a['title'] for a in arts}
    return arts, kind, title


def ro_db():
    return sqlite3.connect(f'file:{D / "enwiki_intl.sqlite"}?mode=ro', uri=True, timeout=120)


def merge_jsonl(path, rows, key):
    """append-only candidate file: rows already in `path` keep their place and cid (judgments.jsonl refers to them, including the old
    sequential ids S00423 / D00012); a new row is added only when its key (pair + sentence) is not there yet"""
    old = [json.loads(l) for l in open(path, encoding='utf-8')] if path.exists() else []
    have = {key(c) for c in old} | {c['cid'] for c in old}
    new = [c for c in rows if key(c) not in have and c['cid'] not in have]
    with open(path, 'w', encoding='utf-8') as f:
        for c in old + new:
            f.write(json.dumps(c, ensure_ascii=False) + '\n')
    return len(old), len(new)


def chunks(xs, n):
    xs = list(xs)
    return [xs[i:i + n] for i in range(0, len(xs), n)]


# ---------------------------------------------------------------- stage wd
def stage_wd():
    arts, kind, title = load_set()
    groups = [q for q, k in kind.items() if k == 'group']
    rows = []
    for ch in chunks(groups, 15):
        vs = ' '.join('wd:' + q for q in ch)
        body = ['?st ps:P463 ?g . ?p p:P463 ?st .', '?g p:P527 ?st . ?st ps:P527 ?p .']
        q = [f'''SELECT ?g ?p ?start ?end WHERE {{ hint:Query hint:optimizer "None" . VALUES ?g {{ {vs} }} {bd} ?p wdt:P31 wd:Q5 .
          OPTIONAL {{ ?st pq:P580 ?start }} OPTIONAL {{ ?st pq:P582 ?end }} }}''' for bd in body]
        for b in sparql(q[0]) + sparql(q[1]):
            rows.append({k: val(b, k) for k in ('g', 'p', 'start', 'end')})
    dis = {}
    for ch in chunks(groups, 100):
        q = 'SELECT ?g ?dis WHERE { VALUES ?g { %s } ?g wdt:P576 ?dis }' % ' '.join('wd:' + x for x in ch)
        for b in sparql(q):
            dis[val(b, 'g')] = min(dis.get(val(b, 'g'), '9'), val(b, 'dis'))
    pinfo = {}
    for ch in chunks(sorted({r['p'] for r in rows}), 100):
        q = '''SELECT ?p ?pl ?title WHERE { VALUES ?p { %s }
          OPTIONAL { ?a schema:about ?p ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?title }
          OPTIONAL { ?p rdfs:label ?pl FILTER(lang(?pl)='en') } }''' % ' '.join('wd:' + x for x in ch)
        for b in sparql(q):
            pinfo[val(b, 'p')] = {'pl': val(b, 'pl'), 'title': val(b, 'title')}
    for r in rows:
        r.update(pinfo.get(r['p'], {'pl': None, 'title': None}), dis=dis.get(r['g']))
    mem = {}
    for r in rows:
        k = (r['p'], r['g'])
        m = mem.setdefault(k, {'person': r['p'], 'group': r['g'], 'name': r['pl'], 'title': r['title'], 'start': None, 'end': None,
                               'dissolved': r['dis'], 'open_stint': False})
        if r['end']:
            m['end'] = max(m['end'] or '', r['end'])
        else:
            m['open_stint'] = True
        if r['start']:
            m['start'] = min(m['start'] or '9', r['start'])
    persons = sorted({m['person'] for m in mem.values()})
    albums = collections.defaultdict(list)
    for ch in chunks(persons, 10):
        vs = ' '.join('wd:' + q for q in ch)
        q = f'''SELECT ?p ?al (SAMPLE(?l) AS ?all) (MIN(?d) AS ?date) (COUNT(DISTINCT ?o) AS ?n) WHERE {{ VALUES ?p {{ {vs} }}
          VALUES ?t {{ wd:Q482994 wd:Q208569 }} ?al wdt:P175 ?p ; wdt:P31 ?t ; wdt:P175 ?o . OPTIONAL {{ ?al wdt:P577 ?d }}
          OPTIONAL {{ ?al rdfs:label ?l FILTER(lang(?l)='en') }} }} GROUP BY ?p ?al'''
        for b in sparql(q):
            if val(b, 'n') != '1':
                continue
            albums[val(b, 'p')].append({'qid': val(b, 'al'), 'name': val(b, 'all'), 'date': val(b, 'date')})
    for m in mem.values():
        al = {}
        for a in albums.get(m['person'], []):
            if a['date'] and (a['qid'] not in al or a['date'] < al[a['qid']]['date']):
                al[a['qid']] = a
        m['solo_albums'] = sorted(al.values(), key=lambda a: a['date'])
    wf = OUT / 'wd_members.json'   # merged: pairs of earlier runs (e.g. a wider set) are kept, this run's values win
    old = {(m['person'], m['group']): m for m in json.load(open(wf, encoding='utf-8'))} if wf.exists() else {}
    old.update(mem)
    wf.write_text(json.dumps(list(old.values()), ensure_ascii=False, indent=0), encoding='utf-8')
    print('wd: groups', len(groups), '| member pairs', len(mem), '| with end', sum(bool(m['end']) for m in mem.values()),
          '| persons with solo albums', sum(bool(m['solo_albums']) for m in mem.values()))


# ---------------------------------------------------------------- stage search
SEARCH_Q = ['"{n}" lawsuit record label', '"{n}" sued records']


def stage_search():
    PACE[0] = 1.5
    arts, kind, title = load_set()
    hf = OUT / 'search_hits.json'
    old = json.load(open(hf, encoding='utf-8')) if hf.exists() else {}
    hits = {}
    n = 0
    # search is rate limited hard (429, Retry-After ~1 min): both queries for the 350 core artists with most sitelinks, the first for the
    # next 450; then the first query for every extension artist (most mentioned first). Cached per query, so a re-run only asks new ones.
    core = sorted((a for a in arts if a['qid'] not in EXT), key=lambda a: -a['sitelinks'])[:800]
    for i, a in enumerate(core + [a for a in arts if a['qid'] in EXT]):
        qs = SEARCH_Q if i < 350 else SEARCH_Q[:1]
        nm = re.sub(r'\s*\(.*\)$', '', a['title'])
        for qq in qs:
            j = wp({'list': 'search', 'srsearch': qq.format(n=nm), 'srlimit': 10, 'srnamespace': 0, 'srprop': ''})
            hits.setdefault(a['qid'], []).extend(x['title'] for x in j.get('query', {}).get('search', []))
        n += 1
        if n % 100 == 0:
            print('search', n, flush=True)
    for q, ts in old.items():   # merge: an artist searched before (e.g. a core-only run) keeps its hits
        hits[q] = list(dict.fromkeys(hits.get(q, []) + ts))
    hf.write_text(json.dumps(hits, ensure_ascii=False), encoding='utf-8')
    print('search hits', sum(map(len, hits.values())), 'distinct', len({t for v in hits.values() for t in v}))


# ---------------------------------------------------------------- stage pages
CATS = ['Category:Music industry lawsuits', 'Category:Lawsuits involving record labels', 'Category:Music copyright lawsuits',
        'Category:United States copyright case law', 'Category:Music law', 'Category:Contract law', 'Category:Music controversies',
        'Category:Works subject to a lawsuit', 'Category:Lawsuits', 'Category:Lawsuits in the United States', 'Category:Entertainment law']


def fetch_pages(titles):
    got = 0
    for ch in chunks(sorted(set(titles)), 50):
        todo = [t for t in ch if cget('page:' + t) is None]
        if not todo:
            continue
        j = wp({'titles': '|'.join(todo), 'prop': 'revisions|pageprops', 'rvprop': 'content', 'rvslots': 'main',
                'ppprop': 'wikibase_item', 'redirects': 1})
        qy = j.get('query', {})
        alias = {}
        for x in qy.get('normalized', []) + qy.get('redirects', []):
            alias[x['from']] = x['to']
        bytitle = {p['title']: p for p in qy.get('pages', [])}
        for t in todo:
            tt = t
            for _ in range(3):
                tt = alias.get(tt, tt)
            p = bytitle.get(tt)
            if not p or p.get('missing'):
                cput('page:' + t, {'title': tt, 'qid': None, 'wt': ''}); continue
            wt = p['revisions'][0]['slots']['main']['content'] if p.get('revisions') else ''
            cput('page:' + t, {'title': tt, 'qid': (p.get('pageprops') or {}).get('wikibase_item'), 'wt': wt})
            got += 1
    return got


def resolve_titles(titles):
    """title → {title, qid} via pageprops (redirects followed), cached."""
    out = {}
    todo = []
    for t in set(titles):
        v = cget('qid:' + t)
        if v is None:
            todo.append(t)
        else:
            out[t] = v
    for ch in chunks(sorted(todo), 50):
        j = wp({'titles': '|'.join(ch), 'prop': 'pageprops', 'ppprop': 'wikibase_item', 'redirects': 1})
        qy = j.get('query', {})
        alias = {x['from']: x['to'] for x in qy.get('normalized', []) + qy.get('redirects', [])}
        bytitle = {p['title']: p for p in qy.get('pages', [])}
        for t in ch:
            tt = t
            for _ in range(3):
                tt = alias.get(tt, tt)
            p = bytitle.get(tt) or {}
            v = {'title': tt, 'qid': (p.get('pageprops') or {}).get('wikibase_item')}
            cput('qid:' + t, v); out[t] = v
    return out


def cat_members(cat, depth=1):
    out, seen = [], set()
    stack = [(cat, 0)]
    while stack:
        c, d = stack.pop()
        if c in seen:
            continue
        seen.add(c)
        cont = {}
        while True:
            j = wp(dict({'list': 'categorymembers', 'cmtitle': c, 'cmlimit': 500, 'cmtype': 'page|subcat'}, **cont))
            for m in j.get('query', {}).get('categorymembers', []):
                if m['ns'] == 14:
                    if d < depth:
                        stack.append((m['title'], d + 1))
                elif m['ns'] == 0:
                    out.append(m['title'])
            if 'continue' not in j:
                break
            cont = {'cmcontinue': j['continue']['cmcontinue']}
    return out


def stage_pages():
    arts, kind, title = load_set()
    lt = json.load(open(D / 'types' / 'label_title_qid.json', encoding='utf-8'))
    lok = json.load(open(D / 'types' / 'label_ok.json', encoding='utf-8'))
    label_titles = sorted({v['title'] for v in lt.values() if (lok.get(v['qid']) or {}).get('is_label')})
    mem = json.load(open(OUT / 'wd_members.json', encoding='utf-8'))
    member_titles = sorted({m['title'] for m in mem if m['title'] and m['person'] not in kind})
    cats = {}
    for c in CATS:
        j = wp({'titles': c, 'prop': 'categoryinfo'})
        pg = j['query']['pages'][0]
        if pg.get('missing'):
            continue
        cats[c] = cat_members(c, depth=1 if 'lawsuit' in c.lower() or 'Music law' in c else 0)
    cat_titles = sorted({t for v in cats.values() for t in v})
    hits = json.load(open(OUT / 'search_hits.json', encoding='utf-8')) if (OUT / 'search_hits.json').exists() else {}
    search_titles = sorted({t for v in hits.values() for t in v} - set(title.values()))
    pf = OUT / 'page_sets.json'   # merged with the earlier lists (append-only)
    if pf.exists():
        o = json.load(open(pf, encoding='utf-8'))
        label_titles = sorted(set(label_titles) | set(o.get('labels', [])))
        member_titles = sorted(set(member_titles) | set(o.get('members', [])))
        search_titles = sorted(set(search_titles) | set(o.get('search', [])))
        for c, ts in (o.get('cats') or {}).items():
            cats[c] = sorted(set(cats.get(c, [])) | set(ts))
        cat_titles = sorted({t for v in cats.values() for t in v})
    pf.write_text(json.dumps({'labels': label_titles, 'members': member_titles, 'cats': cats,
                                                    'search': search_titles}, ensure_ascii=False), encoding='utf-8')
    print('labels', len(label_titles), '| members outside set', len(member_titles), '| category pages', len(cat_titles),
          {k: len(v) for k, v in cats.items()}, '| search pages', len(search_titles), flush=True)
    for nm, ts in (('members', member_titles), ('labels', label_titles), ('cats', cat_titles), ('search', search_titles)):
        print(nm, 'fetched', fetch_pages(ts), flush=True)


# ---------------------------------------------------------------- text
SENT = re.compile(r'[.!?]["”’\')]*\s+(?=["“(]?[A-Z0-9])')
ABBR = re.compile(r'(?:\b(?:Dr|St|Mr|Mrs|Ms|Jr|Sr|vs|No|Nos|Vol|feat|ft|Inc|Co|Bros|Ltd|Mt|Ft|Lt|Sgt|Gen|Col|Capt|Rev|Prof|Op|pp|ca|c|approx|Corp|Ave|Pt|v)\.|'
                  r'\b[A-Z]\.|(?:\b[A-Za-z]\.){2,})$')
NS = re.compile(r'(?i)^\s*(file|image|category|media|wikt|wiktionary|s|commons):')
KEEP_TPL = re.compile(r"(?i)^(nowrap|lang|langx|ill|interlanguage link|abbr|sic|not a typo|small|nobr|'|'s|nbsp|snd|ndash|mdash|as of)$")
SKIP_SEC = re.compile(r'(?i)^(references|notes|citations|sources|external links|further reading|see also|bibliography|discography|'
                      r'filmography|track listing|personnel|charts?|certifications|awards.*|release history)$')


def split_sents(t):
    out, start = [], 0
    for m in SENT.finditer(t):
        if ABBR.search(t[start:m.start() + 1]):
            continue
        out.append((start, m.end())); start = m.end()
    out.append((start, len(t)))
    return out


def render(para):
    buf, spans, pos = [], [], 0
    for n in mw.parse(para, skip_style_tags=True).nodes:
        if isinstance(n, mw.nodes.Wikilink):
            tgt = str(n.title).split('#')[0].strip()
            if NS.match(tgt):
                continue
            txt = re.sub(r"'{2,}", '', n.text.strip_code() if n.text is not None else str(n.title))
            spans.append((pos, pos + len(txt), tgt))
        elif isinstance(n, mw.nodes.Template):
            nm = str(n.name).strip().lower()
            if KEEP_TPL.match(nm):
                pos_ = [p for p in n.params if not p.showkey]
                txt = ' ' if nm in ('nbsp',) else ' – ' if nm in ('snd', 'ndash', 'mdash') else (
                    pos_[-1].value.strip_code() if pos_ else '')
            else:
                txt = ''
        else:
            txt = re.sub(r"'{2,}", '', mw.wikicode.Wikicode([n]).strip_code())
        buf.append(txt); pos += len(txt)
    return ''.join(buf), spans


def sentences(wt):
    """yield (section, sentence, [link targets], prev sentence, next sentence) of the whole article body."""
    wt = re.sub(r'(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->', '', wt or '')
    sec = '(lead)'
    for block in re.split(r'\n(?==)', wt):
        m = re.match(r'(=+)\s*(.*?)\s*\1\s*\n', block)
        if m:
            sec = re.sub(r"'{2,}|\[\[(?:[^|\]]*\|)?|\]\]", '', m.group(2)); block = block[m.end():]
        if SKIP_SEC.match(sec):
            continue
        block = re.sub(r'(?s)\{\{(?:[^{}]|\{\{(?:[^{}]|\{\{[^{}]*\}\})*\}\})*\}\}', lambda x: x.group(0) if KEEP_TPL.match(
            re.split(r'[|}]', x.group(0)[2:], 1)[0].strip()) else '', block)
        for para in block.split('\n'):
            para = para.strip()
            if not para or para.startswith(('|', '{', '!', '}', '[[File:', '[[Image:', '[[Category:')):
                continue
            try:
                ptext, spans = render(para.lstrip('*#:; '))
            except Exception:
                continue
            ptext = re.sub(r'[ \t]{2,}', ' ', ptext)
            ss = split_sents(ptext)
            texts = [ptext[b:e].strip() for b, e in ss]
            for i, (b, e) in enumerate(ss):
                if len(texts[i]) < 20:
                    continue
                yield sec, texts[i], [t for sb, se, t in spans if b <= sb < e], (texts[i - 1] if i else ''), (
                    texts[i + 1] if i + 1 < len(texts) else '')


# ---------------------------------------------------------------- stage cands
LEGAL = re.compile(r'(?i)\bsu(?:ed|es|e|ing)\b|lawsuit|law suit|\bsuit\b|litigat|legal (?:battle|action|dispute|proceedings|fight|wrangl|trouble)|'
                   r'court|breach of contract|arbitrat|injunction|countersu|settle(?:d|ment)|dispute|royalt|masters?\b|copyright|'
                   r'legal|judge|ruling|jury|damages')
STRONG = re.compile(r'(?i)\bsu(?:ed|es|e|ing)\b|lawsuit|\bsuit\b|litigat|legal (?:battle|action|dispute|proceedings|fight)|court|breach|'
                    r'arbitrat|injunction|countersu|settle(?:d|ment)|dispute')
LEAVE = re.compile(r'(?i)\bleft\b|\bleav(?:e|es|ing)\b|depart|\bquit|\bexit|split (?:from|with|up)|went solo|go(?:ing)? solo|disband|'
                   r'break-?up|broke up|dissol|fired|dismissed|ousted|parted ways|amicabl|replaced')
SOLO = re.compile(r'(?i)\bsolo\b')
TRIVIAL_LABEL_WORDS = {'island', 'epic', 'sire', 'virgin', 'mercury', 'liberty', 'apple', 'imperial', 'jive', 'immediate', 'factory',
                       'creation', 'parlophone', 'asylum', 'arista', 'warner', 'universal', 'sony', 'capitol', 'columbia', 'atlantic',
                       'motown', 'elektra', 'geffen', 'interscope', 'polydor', 'decca', 'chrysalis', 'reprise', 'zomba', 'laface',
                       'kemosabe', 'emi', 'rca', 'mca', 'a&m', 'def jam', 'roc-a-fella', 'death row', 'bad boy', 'cash money',
                       'big machine', 'aftermath', 'shady', 'young money', 'top dawg', 'maverick', 'stax', 'chess', 'sun', 'casablanca'}


def label_key(name):
    k = (name or '').strip().lower()
    for _ in range(3):
        k = re.sub(r'(?i)\s*\((record )?label\)$|^the\s+|\s+(records|recordings|music|record company|entertainment|music group|'
                   r'music entertainment)$', '', k).strip()
    return k


def entity_maps():
    arts, kind, title = load_set()
    db = ro_db()
    t2q = {t: q for q, t in title.items()}
    for f, q in db.execute('SELECT from_title, qid FROM redirects'):
        t2q.setdefault(f, q)
    lt = json.load(open(D / 'types' / 'label_title_qid.json', encoding='utf-8'))
    lok = json.load(open(D / 'types' / 'label_ok.json', encoding='utf-8'))
    l2q = {t: v['qid'] for t, v in lt.items() if (lok.get(v['qid']) or {}).get('is_label')}
    l2q.update({v['title']: v['qid'] for v in lt.values() if (lok.get(v['qid']) or {}).get('is_label')})
    lname = {q: v.get('label_en') for q, v in lok.items() if v.get('is_label')}
    for t, q in l2q.items():
        lname.setdefault(q, t)
    # string patterns for label names (full names, and stripped names that are multiword or well known)
    pats = {}
    for q, nm in lname.items():
        if not nm:
            continue
        for v in {nm, re.sub(r'\s*\(.*\)$', '', nm)}:
            if len(v) >= 4:
                pats.setdefault(v, q)
        k = label_key(re.sub(r'\s*\(.*\)$', '', nm))
        if k and (k in TRIVIAL_LABEL_WORDS or (len(k.split()) >= 2 and len(k) >= 6)):
            orig = re.search(re.escape(k), nm, re.I)
            if orig:
                pats.setdefault(nm[orig.start():orig.end()], q)
    # artist name patterns (exact title without disambiguation; multiword or known to be unique enough)
    apat = {}
    for q, t in title.items():
        v = re.sub(r'\s*\(.*\)$', '', t)
        if len(v) >= 4 and (' ' in v or q in kind):
            apat.setdefault(v, q)
    return arts, kind, title, t2q, l2q, lname, pats, apat


def build_regex(names):
    names = sorted(names, key=len, reverse=True)
    return re.compile(r'(?<![\w&])(' + '|'.join(re.escape(n) for n in names) + r')(?![\w&])')


def stage_cands():
    global CC
    arts, kind, title, t2q, l2q, lname, pats, apat = entity_maps()
    rl, ra = build_regex(pats), build_regex(apat)
    ps = json.load(open(OUT / 'page_sets.json', encoding='utf-8'))
    hits = json.load(open(OUT / 'search_hits.json', encoding='utf-8')) if (OUT / 'search_hits.json').exists() else {}
    mem = json.load(open(OUT / 'wd_members.json', encoding='utf-8'))
    db = ro_db()
    own = {q: zlib.decompress(z).decode() for q, z in db.execute('SELECT qid, wikitext_z FROM pages') if q in title}   # pages of the set only

    def page(t):
        return cget('page:' + t) or {'title': t, 'qid': None, 'wt': ''}

    # ---------- LABEL_DISPUTE: label pages, category pages, search pages (+ artist pages rescanned for unlinked label names)
    srcs = [('label_page', t) for t in ps['labels']] + [('category', t) for v in ps['cats'].values() for t in v] + \
           [('search', t) for t in ps['search']]
    seen_pg = set()
    cands, n = [], 0
    unresolved = collections.Counter()
    for src, t in srcs:
        if t in seen_pg:
            continue
        seen_pg.add(t)
        pg = page(t)
        if not pg['wt']:
            continue
        subj_label = l2q.get(pg['title']) or (pg['qid'] if pg['qid'] in lname else None)
        subj_art = t2q.get(pg['title']) if pg['qid'] not in kind else pg['qid']
        for sec, s, links, prev, nxt in sentences(pg['wt']):
            if not STRONG.search(s):
                continue
            a_q = {t2q[l] for l in links if l in t2q} | {apat[m] for m in ra.findall(s)}
            l_q = {l2q[l] for l in links if l in l2q} | {pats[m] for m in rl.findall(s)}
            for l in links:
                if l not in t2q and l not in l2q:
                    unresolved[l] += 1
            if subj_label and re.search(r'(?i)\b(the )?(label|company)\b', s):
                l_q.add(subj_label)
            if subj_art and re.search(r'(?i)\b(he|she|they|the band|the group|the singer|his|her|their)\b', s):
                a_q.add(subj_art)
            for a in sorted(a_q):
                for l in sorted(l_q):
                    if a == l:
                        continue
                    cands.append({'src_kind': src, 'url': 'https://en.wikipedia.org/wiki/' + pg['title'].replace(' ', '_'),
                                  'page': pg['title'], 'section': sec, 'a': a, 'name_a': title.get(a), 'l': l, 'name_l': lname.get(l),
                                  'text': s, 'prev': prev, 'next': nxt})
    # artist pages rescanned: sentences with a strong legal word and a label (linked OR unlinked name) – source 'artist_page_rescan'
    for q, wt in own.items():
        for sec, s, links, prev, nxt in sentences(wt):
            if not STRONG.search(s):
                continue
            l_q = {l2q[l] for l in links if l in l2q} | {pats[m] for m in rl.findall(s)}
            for l in sorted(l_q):
                cands.append({'src_kind': 'artist_page', 'url': 'https://en.wikipedia.org/wiki/' + title[q].replace(' ', '_'),
                              'page': title[q], 'section': sec, 'a': q, 'name_a': title[q], 'l': l, 'name_l': lname.get(l),
                              'text': s, 'prev': prev, 'next': nxt})
    # keep one row per (a, l, text)
    uniq = {}
    for c in cands:
        uniq.setdefault((c['a'], c['l'], c['text']), c)
    cands = list(uniq.values())
    for c in cands:   # stable ids (judgments refer to them across re-runs)
        c['cid'] = 'D' + hashlib.sha1(f"{c['a']}|{c['l']}|{c['text']}".encode()).hexdigest()[:10]
    print('dispute file: kept / added', merge_jsonl(OUT / 'cand_dispute.jsonl', cands, lambda c: (c['a'], c['l'], c['text'])))
    print('dispute cands', len(cands), collections.Counter(c['src_kind'] for c in cands), '| pairs', len({(c['a'], c['l']) for c in cands}))

    # ---------- LEFT_GROUP_SOLO: member pages (in and outside the set) and group pages
    by_group = collections.defaultdict(list)
    for m in mem:
        by_group[m['group']].append(m)
    sc = []
    gtitle = {g: title[g] for g in by_group if g in title}

    def mention(s, links, q, ttl, nm):
        if q in {t2q.get(l) for l in links} or any(l == ttl for l in links):
            return True
        for v in {re.sub(r'\s*\(.*\)$', '', x) for x in (ttl, nm) if x}:
            if v and re.search(r'(?<!\w)' + re.escape(v) + r'(?!\w)', s):
                return True
        return False

    for g, ms in by_group.items():
        gt = gtitle.get(g)
        if not gt:
            continue
        gwt = own.get(g, '')
        gsents = list(sentences(gwt))
        for m in ms:
            pt = m['title']
            if not pt:
                continue
            pwt = own.get(m['person']) or page(pt)['wt']
            surname = (m['name'] or pt).split(' (')[0].split()[-1] if (m['name'] or pt) else None
            found = []
            for sec, s, links, prev, nxt in (sentences(pwt) if pwt else []):
                ctx = s + ' ' + nxt
                if LEAVE.search(s) and SOLO.search(ctx) and (mention(s, links, g, gt, None) or re.search(
                        r'(?i)\bthe (band|group)\b', s)):
                    found.append(('member_page', pt, sec, s, prev, nxt))
            for sec, s, links, prev, nxt in gsents:
                ctx = s + ' ' + nxt
                if LEAVE.search(s) and SOLO.search(ctx) and (mention(s, links, m['person'], pt, m['name']) or (
                        surname and len(surname) > 3 and re.search(r'(?<!\w)' + re.escape(surname) + r'(?!\w)', s))):
                    found.append(('group_page', gt, sec, s, prev, nxt))
            for kind_, pgt, sec, s, prev, nxt in found:
                sc.append({'src_kind': kind_, 'url': 'https://en.wikipedia.org/wiki/' + pgt.replace(' ', '_'), 'page': pgt,
                           'section': sec, 'p': m['person'], 'name_p': m['name'] or pt, 'p_title': pt, 'g': g, 'name_g': gt,
                           'wd_end': m['end'], 'wd_open': m['open_stint'], 'dissolved': m['dissolved'],
                           'solo_albums': [(a['name'], a['date'][:4]) for a in m['solo_albums']][:4],
                           'text': s, 'prev': prev, 'next': nxt})
    uniq = {}
    for c in sc:
        uniq.setdefault((c['p'], c['g'], c['text']), c)
    sc = list(uniq.values())
    for c in sc:
        c['cid'] = 'S' + hashlib.sha1(f"{c['p']}|{c['g']}|{c['text']}".encode()).hexdigest()[:10]
    print('solo file: kept / added', merge_jsonl(OUT / 'cand_solo.jsonl', sc, lambda c: (c['p'], c['g'], c['text'])))
    print('solo cands', len(sc), collections.Counter(c['src_kind'] for c in sc), '| pairs', len({(c['p'], c['g']) for c in sc}))
    # Wikidata-only candidates: membership ended (or group dissolved) and a solo album released in / after that year
    wdc = []
    for m in mem:
        yr = lambda x: int(x[:4]) if x and re.match(r'\d{4}', x) else None
        endy = yr(m['end']) if m['end'] else yr(m['dissolved'])
        if not endy or not m['solo_albums'] or (m['open_stint'] and not m['end'] and not m['dissolved']):
            continue
        if m['end'] and m['open_stint'] and not m['dissolved']:
            continue   # rejoined (an open stint besides the ended one)
        after = [a for a in m['solo_albums'] if yr(a['date']) and yr(a['date']) >= endy]
        if not after or m['group'] not in title:
            continue
        wdc.append({'p': m['person'], 'name_p': m['name'] or m['title'], 'p_title': m['title'], 'g': m['group'], 'name_g': title[m['group']],
                    'end': m['end'], 'dissolved': m['dissolved'], 'method': 'wikidata:P463_end+solo_album' if m['end'] else
                    'wikidata:P576_dissolved+solo_album', 'first_solo_after': after[0], 'n_solo_after': len(after),
                    'solo_before': [a for a in m['solo_albums'] if yr(a['date']) and yr(a['date']) < endy][:3]})
    wf = OUT / 'cand_solo_wd.json'   # merged by (p, g): earlier rows kept (their W:p:g ids are judged), this run's values win
    old = {(c['p'], c['g']): c for c in json.load(open(wf, encoding='utf-8'))} if wf.exists() else {}
    old.update({(c['p'], c['g']): c for c in wdc})
    wf.write_text(json.dumps(list(old.values()), ensure_ascii=False, indent=0), encoding='utf-8')
    print('wd solo cands', len(wdc), collections.Counter(c['method'] for c in wdc))
    (OUT / 'unresolved_links.json').write_text(json.dumps(unresolved.most_common(3000), ensure_ascii=False), encoding='utf-8')


# ---------------------------------------------------------------- build hygiene (offline: local caches only)
# country adjective at the start of a Wikidata label description → country QIDs it stands for (P27 / P495 of the artist)
DEMONYM = {'american': {'Q30'}, 'us': {'Q30'}, 'u.s.': {'Q30'}, 'british': {'Q145', 'Q21', 'Q22', 'Q25', 'Q26'},
           'uk': {'Q145', 'Q21', 'Q22', 'Q25', 'Q26'}, 'english': {'Q145', 'Q21'}, 'scottish': {'Q145', 'Q22'},
           'japanese': {'Q17'}, 'south korean': {'Q884'}, 'korean': {'Q884'}, 'german': {'Q183', 'Q713750'}, 'french': {'Q142'},
           'canadian': {'Q16'}, 'australian': {'Q408'}, 'swedish': {'Q34'}, 'italian': {'Q38'}, 'spanish': {'Q29'}, 'dutch': {'Q55'},
           'mexican': {'Q96'}, 'brazilian': {'Q155'}, 'chinese': {'Q148'}, 'taiwanese': {'Q865'}, 'filipino': {'Q928'},
           'indian': {'Q668'}, 'russian': {'Q159'}, 'greek': {'Q41'}, 'irish': {'Q27'}, 'jamaican': {'Q766'}, 'norwegian': {'Q20'},
           'danish': {'Q35'}, 'finnish': {'Q33'}, 'belgian': {'Q31'}, 'austrian': {'Q40'}, 'swiss': {'Q39'}, 'colombian': {'Q739'},
           'argentine': {'Q414'}, 'turkish': {'Q43'}, 'puerto rican': {'Q1183'}, 'new zealand': {'Q664'}, 'hong kong': {'Q8646'},
           'indonesian': {'Q252'}, 'thai': {'Q869'}, 'polish': {'Q36'}, 'portuguese': {'Q45'}, 'nigerian': {'Q1033'}}
_DEM = '|'.join(re.escape(k) for k in sorted(DEMONYM, key=len, reverse=True))
DEMONYM_RE = re.compile(r'(?i)^(?:former\s+|defunct\s+)?((?:' + _DEM + r')(?:\s*[-\u2013/]\s*(?:' + _DEM + r'))*)\b')
BOUND_RE = re.compile(r'(?i)\b(division|imprint|subsidiary|branch|local arm|j-pop|k-pop|c-pop)\b')
GLOBAL_RE = re.compile(r'(?i)\b(international|multinational|global|worldwide|major)\b')
# album-title shapes that are not a new studio album (P31 of the albums is not cached locally; the query asked album OR studio album)
NOT_STUDIO = re.compile(r'(?i)\b(greatest hits|hits|best of|the best|collection|anthology|essential|retrospective|live|in concert|'
                        r'unplugged|remix(?:es|ed)?|b-sides|rarities|compilation|definitive|ultimate|box set|demos?|sessions|'
                        r'singles|archives?|recorded live)\b')
PUBLISHER_FORM = r'(?:/\w+)?\s+(?:music\s+publishing|publishing|music|songs)\b(?!\s+(?:group|entertainment))'
CLAUSE = re.compile(r'[;:]|\s[–—-]\s')   # clause = sentence part between ';' / ':' / spaced dash (commas keep relative clauses)
PRON3 = re.compile(r'(?i)\b(he|she|his|her|him|himself|herself)\b')
VEHICLE = re.compile(r"(?i)^(?:the\s+|'s\s+)*(?:project|band|group|experience|orchestra|trio|quartet|quintet|ensemble|combo|"
                     r"collective|singers|all[- ]stars|revue|show|explosion|express)?\s*$")
NAME_STOP = {'the', 'and', 'van', 'von', 'der', 'de', 'la', 'le', 'del', 'jr', 'sr', 'mc', 'dj', 'lil', 'big', 'young', 'little'}


def bare(t):
    return re.sub(r'\s*\(.*\)$', '', t or '').strip()


class LabelResolver:
    """same-name label QIDs → one choice. Primary names come from label_ok.json (label_en), the enwiki title of label_title_qid.json and
    the labels table of enwiki_intl.sqlite (redirect aliases only feed `names_all`, used for the publisher test); a key group holds the
    QIDs whose primary names share the step-1 label_key. A label is country-bound when its description starts with a country adjective
    AND calls it a division / imprint / subsidiary / branch of something (EMI Records Japan: "Japanese record label; J-Pop division …",
    King Records Japan: "… imprint of King Record Co."); a bound label is never chosen for an artist whose P27 / P495 lie elsewhere.
    Choice: a wiki link of the source sentence into the key group > the judged QID when allowed > the allowed QID with most SIGNED_TO
    edges in step 1. Duplicates (same primary name, same binding, e.g. Sony Music Q330629 / Q56760250) collapse to the best-ranked one."""

    def __init__(self, lname, l2q, label_key_fn, lt):
        self.key = label_key_fn
        db = ro_db()
        self.descr = {q: d for q, d in db.execute('SELECT qid, descr FROM labels') if d}
        sq = {q: l for q, l in db.execute('SELECT qid, label FROM labels') if l}
        self.claims = {q: json.loads(j) for q, j in db.execute('SELECT qid, json FROM claims')}
        self.names = collections.defaultdict(set)      # primary names
        self.names_all = collections.defaultdict(set)  # + redirect / alias titles
        for q, nm in lname.items():
            if nm:
                self.names[q].add(bare(nm))
        for v in lt.values():
            if v['qid'] in lname:
                self.names[v['qid']].add(bare(v['title']))
        for q in list(self.names):
            if sq.get(q):
                self.names[q].add(bare(sq[q]))
            self.names_all[q] |= self.names[q]
        for t, q in l2q.items():
            self.names_all[q].add(bare(t))
        self.pool = collections.defaultdict(set)
        for q, ns in self.names.items():
            for n in ns:
                k = self.key(n)
                if k:
                    self.pool[k].add(q)
        self.deg = collections.Counter()
        for v in ('loc', 'raw'):
            p = D / v / 'step1_edges.jsonl'
            if p.exists():
                for l in open(p, encoding='utf-8'):
                    e = json.loads(l)
                    if e['rel'] == 'SIGNED_TO':
                        self.deg[e['dst']] += 1
                break
        self.lt_q = set(l2q.values())

    def bound(self, q):
        """country QIDs a country-specific division / imprint is bound to, else None."""
        d = self.descr.get(q) or ''
        m = DEMONYM_RE.match(d)
        if not m or not BOUND_RE.search(d) or GLOBAL_RE.search(d.split(';')[0]):
            return None
        return frozenset().union(*[DEMONYM[x.lower()] for x in re.split(r'\s*[-\u2013/]\s*|\s+and\s+', m.group(1)) if x.lower() in DEMONYM]) or None

    def artist_countries(self, a):
        cl = self.claims.get(a) or {}
        return {(s.get('v') or {}).get('id') for p in ('P27', 'P495') for s in cl.get(p, []) if isinstance(s.get('v'), dict)} - {None}

    def keys(self, q, text):
        ks = {self.key(n) for n in self.names.get(q, ())} - {''}
        low = (text or '').lower()
        hit = {k for k in ks if re.search(r'(?<![\w&])' + re.escape(k) + r'(?![\w&])', low)}
        return hit or ks

    def resolve(self, a, q, text, link_qs):
        """→ (chosen QID | None when several same-name labels exist and every one is bound to another country, how)"""
        group = set().union(*[self.pool[k] for k in self.keys(q, text)]) | {q}
        ac = self.artist_countries(a)
        allowed = [x for x in group if not (ac and self.bound(x) and not (self.bound(x) & ac))]
        if not allowed:
            # no same-name alternative fits the artist's country: the judged label stays (a US imprint does sign UK acts); the
            # caller drops only when an alternative existed and every one is bound elsewhere
            return (q, 'giu_khong_thay_the') if group == {q} else (None, 'nuoc_khac')
        rank = lambda x: (self.deg[x], x in self.lt_q, x == q)
        linked = [x for x in allowed if x in link_qs]
        if linked:
            best, how = max(linked, key=rank), 'link'
        elif q in allowed:
            best, how = q, 'giu'
        else:
            best, how = max(allowed, key=rank), 'bac'
        dup = [x for x in allowed if self.bound(x) == self.bound(best) and {n.lower() for n in self.names.get(x, ())} &
               {n.lower() for n in self.names.get(best, ())}]
        top = max(dup + [best], key=rank)
        return top, (how if top == best else how + '+gop_trung')


def sentence_links(text, page_title, own_by_title):
    """wiki-link targets of the sentence `text` in its source page (artist pages from the sqlite dump, other pages from the cache)."""
    wt = own_by_title.get(page_title)
    if wt is None:
        wt = (cget('page:' + page_title) or {}).get('wt') or ''
    for _, s, links, _, _ in sentences(wt):
        if s == text:
            return [(l[:1].upper() + l[1:]).replace('_', ' ') for l in links]
    return []


def publisher_only(text, label_names, key):
    """the sentence names the company only as 'X Music' / 'X Publishing' (a publisher form that is none of the label's own names) and
    says neither 'Records' nor 'label' (ABKCO Music suing Lil Wayne is not ABKCO Records)."""
    if re.search(r'(?i)\brecords?\b|\blabels?\b|record company', text):
        return False
    occ = list(re.finditer(r'(?i)(?<![\w&])' + re.escape(key) + r'(?![\w&])', text))
    if not occ:
        return False
    own = {bare(n).lower() for n in label_names}
    for m in occ:
        mm = re.match(r'(?i)' + PUBLISHER_FORM, text[m.end():])
        if not mm:
            return False
        form = re.sub(r'\s+', ' ', key + mm.group(0)).lower()
        if any(n == form or n.startswith(form + ' ') for n in own):
            return False
    return True


def name_variants(*names):
    out = set()
    for n in names:
        n = bare(n)
        if not n:
            continue
        out.add(n)
        out |= {t for t in re.findall(r"[\w'.-]+", n) if len(t) >= 3 and t.lower() not in NAME_STOP}
        toks = n.split()
        if len(toks) >= 2 and len(toks[-1]) >= 2:
            out.add(toks[-1])
    return out


def name_in(names, s):
    return any(re.search(r'(?<!\w)' + re.escape(v) + r'(?!\w)', s) for v in names)


# ---------------------------------------------------------------- stage build
def stage_build():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from step1_infobox_structured import label_key as step1_label_key   # same normalization as step 1's label merge
    arts, kind, title, t2q, l2q, lname, pats, apat = entity_maps()
    LR = LabelResolver(lname, l2q, step1_label_key, json.load(open(D / 'types' / 'label_title_qid.json', encoding='utf-8')))
    db = ro_db()
    own_by_title = {t: zlib.decompress(z).decode() for t, z in db.execute('SELECT title, wikitext_z FROM pages')}
    mem = {(m['person'], m['group']): m for m in json.load(open(OUT / 'wd_members.json', encoding='utf-8'))}
    hyg = collections.Counter()
    relinks = collections.Counter()
    J = [json.loads(l) for l in open(OUT / 'judgments.jsonl', encoding='utf-8')]
    cd = {c['cid']: c for f in ('cand_dispute.jsonl', 'cand_solo.jsonl') for c in map(json.loads, open(OUT / f, encoding='utf-8'))}
    wdc = {f"W:{c['p']}:{c['g']}": c for c in json.load(open(OUT / 'cand_solo_wd.json', encoding='utf-8'))}
    extra_nodes = json.load(open(OUT / 'extra_nodes.json', encoding='utf-8')) if (OUT / 'extra_nodes.json').exists() else {}
    edges, seen, new = [], {}, {}
    known = set(title) - set(EXT)   # an extension artist is a node only once step 1 has it; until then it goes to new_nodes.json
    for v in ('loc', 'raw'):
        try:
            known |= {n['qid'] for n in json.load(open(D / v / 'step1_nodes.json', encoding='utf-8'))}
        except Exception:
            pass
    for j in J:
        if not j.get('ok'):
            continue
        c = cd.get(j['cid']) or wdc.get(j['cid']) or {}
        if not c and (j['cid'].startswith('W:') or not (j.get('quote') and j.get('src') and j.get('dst'))):
            hyg['bo_cid_khong_con_ung_vien'] += 1   # candidate row gone and the judgment carries no quote / ends of its own
            continue
        rel = j['rel']
        s, d = j.get('src') or (c.get('a') if rel == 'LABEL_DISPUTE' else c.get('p')), j.get('dst') or (
            c.get('l') if rel == 'LABEL_DISPUTE' else c.get('g'))
        text = c.get('text') or j.get('quote') or ''
        if rel == 'LABEL_DISPUTE' and text:
            # (1) same-name label → link in the sentence / most SIGNED_TO / not bound to another country; duplicate QIDs collapse
            links = sentence_links(c['text'], c['page'], own_by_title) if c.get('text') and c.get('page') else []
            link_qs = {l2q[l] for l in links if l in l2q} | ({j['dst']} if j.get('dst') else set())
            d2, how = LR.resolve(s, d, text, link_qs)
            if d2 is None:
                hyg['dispute_bo_hang_nuoc_khac'] += 1
                continue
            if d2 != d:
                relinks[(d, d2, how)] += 1
                hyg['dispute_doi_qid_' + how] += 1
                d = d2
            # (2) publisher ≠ label
            if any(publisher_only(text, LR.names_all.get(d, set()) | {lname.get(d) or ''}, k) for k in LR.keys(d, text)):
                hyg['dispute_bo_nha_xuat_ban'] += 1
                continue
        if rel == 'LEFT_GROUP_SOLO':
            np_ = name_variants(c.get('name_p'), c.get('p_title'), (extra_nodes.get(s) or {}).get('name'), title.get(s))
            ng = bare(c.get('name_g') or title.get(d) or '')
            full = {bare(x) for x in (c.get('name_p'), c.get('p_title'), title.get(s)) if x and len(bare(x)) >= 4}
            # (b) the group is the person's own vehicle: its name is the person's name plus at most a generic word (the Alan Parsons
            # Project – Alan Parsons); a separately named band fronted by the person stays (Paul McCartney and Wings)
            if ng and any(VEHICLE.match(re.sub(r'(?i)(?<!\w)' + re.escape(v) + r'(?!\w)', ' ', ng, count=1).strip())
                          for v in full if re.search(r'(?i)(?<!\w)' + re.escape(v) + r'(?!\w)', ng)):
                hyg['solo_bo_nhom_mang_ten'] += 1
                continue
            # (c) group-page sentence: the person (name or surname) in the clause that says "solo" – or a he / she / his / her there
            # when the person is named in that sentence or, for the following sentence, in the leave sentence before it (a
            # group-level "they pursued solo careers" names no one)
            if c.get('src_kind') == 'group_page':
                ok_c = False
                for sent in (c['text'], c.get('next') or ''):
                    for x in CLAUSE.split(sent):
                        if SOLO.search(x) and (name_in(np_, x) or (PRON3.search(x) and name_in(np_, sent if sent is c['text'] else
                                                                                       c['text'] + ' ' + sent))):
                            ok_c = True
                if not ok_c:
                    hyg['solo_bo_group_page_khac_menh_de'] += 1
                    continue
            # (a) Wikidata-only: a later album that is not a compilation / live record, released in or after the end year
            if j['cid'].startswith('W:'):
                m = mem.get((c['p'], c['g'])) or {}
                yr = lambda x: int(x[:4]) if x and re.match(r'\d{4}', x) else None
                endy = yr(c.get('end')) or yr(c.get('dissolved'))
                after = [a for a in m.get('solo_albums') or [] if yr(a.get('date')) and endy and yr(a['date']) >= endy
                         and not NOT_STUDIO.search(a.get('name') or '')]   # no English title: kept (cannot be judged locally)
                if not after:
                    hyg['solo_bo_wd_khong_album_phong_thu'] += 1
                    continue
                if after[0]['qid'] != c['first_solo_after'].get('qid'):
                    hyg['solo_wd_doi_album_dau'] += 1
                    c = dict(c, first_solo_after=after[0], n_solo_after=len(after))
        if j['cid'].startswith('W:'):
            fa = c['first_solo_after']
            quote = j.get('quote') or (f"{c['name_p']}: member of {c['name_g']} (P463 end {(c['end'] or '')[:4]})" if c['end'] else
                                       f"{c['name_g']} dissolved (P576 {c['dissolved'][:4]}); member {c['name_p']}") + \
                f"; solo album '{fa['name']}' ({fa['date'][:4]}, P175 = {c['name_p']} only)"
            url = j.get('url') or f'https://www.wikidata.org/wiki/{s}'
            method = 'external:' + c['method']
        else:
            quote, url = j.get('quote') or c['text'], j.get('url') or c.get('url') or ''
            method = 'external:' + {'label_page': 'enwiki_label_page', 'category': 'enwiki_lawsuit_category', 'search': 'enwiki_search',
                                    'artist_page': 'enwiki_artist_page_rescan', 'member_page': 'enwiki_member_page',
                                    'group_page': 'enwiki_group_page', 'web': 'web'}.get(c.get('src_kind') or j.get('src_kind'), 'enwiki')
        for q, t in ((s, 'ARTIST'), (d, 'LABEL' if rel == 'LABEL_DISPUTE' else 'GROUP')):
            if q not in known and q not in new:
                nm = (extra_nodes.get(q) or {}).get('name') or (lname.get(q) if t == 'LABEL' else None) or (
                    c.get('name_p') if q == c.get('p') else c.get('name_l') if q == c.get('l') else None) or title.get(q)
                if t != 'GROUP' or q in EXT:
                    t = 'GROUP' if q in EXT and kind.get(q) == 'group' else t
                    new[q] = {'qid': q, 'name': nm, 'type': t}
        attrs = {'quote': quote[:400], 'url': url, 'year': j.get('year')}
        if rel == 'LABEL_DISPUTE':
            attrs['ben_kien'] = j.get('ben_kien') or 'artist'
            if j.get('loai'):
                attrs['loai'] = j['loai']
        if j.get('detail'):
            attrs['detail'] = j['detail']
        k = (s, rel, d)
        prov = {'url': url, 'quote': quote[:400], 'source': method}
        if k in seen:
            e = edges[seen[k]]
            e['methods'] = sorted(set(e['methods']) | {method})
            if url not in {p['url'] for p in e['provenance']}:
                e['provenance'].append(prov)
            for kk, vv in attrs.items():
                if e['attrs'].get(kk) is None:
                    e['attrs'][kk] = vv
            continue
        seen[k] = len(edges)
        edges.append({'src': s, 'rel': rel, 'dst': d, 'directed': True, 'methods': [method], 'attrs': attrs, 'provenance': [prov]})
    with open(OUT / 'edges.jsonl', 'w', encoding='utf-8') as f:
        for e in edges:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    (OUT / 'new_nodes.json').write_text(json.dumps(list(new.values()), ensure_ascii=False, indent=0), encoding='utf-8')
    c = collections.Counter((e['rel'], m) for e in edges for m in e['methods'])
    print('edges', len(edges), collections.Counter(e['rel'] for e in edges), '| by method', dict(c), '| new nodes', len(new),
          collections.Counter(n['type'] for n in new.values()))
    print('hygiene', dict(hyg))
    for (a, b, how), n in sorted(relinks.items(), key=lambda x: -x[1]):
        print(f'  relink {a} {lname.get(a)!r} -> {b} {lname.get(b)!r} ({how}) x{n}')


if __name__ == '__main__':
    CC = cache()
    {'wd': stage_wd, 'search': stage_search, 'pages': stage_pages, 'cands': stage_cands, 'build': stage_build}[sys.argv[1]]()
