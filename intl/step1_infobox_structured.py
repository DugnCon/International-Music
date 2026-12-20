"""International network – step 1 (as src/build_graph.py for Nhạc Việt): edges from Infobox + structured Wikidata sources.

Infobox (corpus/infobox.jsonl): label → SIGNED_TO, associated_acts → COLLABORATED_WITH, current/past members on a group page → MEMBER_OF.
Wikidata (data/intl/structured/*.jsonl + claims): P737 → INSPIRED_BY, P162 of works → PRODUCED, P463/P527 → MEMBER_OF (end time →
trang_thai da_roi), P264 → SIGNED_TO, P86/P676 of works → WROTE_FOR (pairs where the writer is a member of the performing group are
dropped), P112 → FOUNDED_LABEL, P136 → HAS_GENRE, P26 → SPOUSE_OF, P3373 / P22 / P25 / P40 → RELATIVE_OF.
Only edges between nodes of the chosen set (artists / groups of the corpus, labels, genres). Same edge layout as data/clean/v38.
Output: data/intl/{loc|raw}/step1_edges.jsonl + step1_nodes.json + step1_merge.json (group → same-name person) + step1_alias.json
        (label stub → label QID); build_graph applies both to every step and creates nodes for endpoints dropped here (degree-0 labels)

Run: python3 intl/step1_infobox_structured.py [--khong-loc] [--corpus DIR] [--out DIR]
     --corpus DIR: read artists / entities / infobox from DIR (default data/intl/{loc|raw}/corpus); --out DIR: write the step1_* files there
     INTL_LABEL_GUARDS=0 (build_corpus flag): old label rules (no P31 / description / name deny, no stub label-name test)
Fixes from the missed-extraction audit B (reports/intl/verify/trich_sot_final_B.md, 17/12); each flag '0' restores the old output exactly:
     INTL_S1_IB_GENRE=0      no HAS_GENRE from the infobox `genre` field (old: P136 only – infobox genre links were never read)
     INTL_S1_GENRE_NAME=0    a P136 / infobox genre QID without an English label in the labels table is dropped (old) instead of named
                             by genre_ok.label_en / the expand cache / its enwiki title (punk rock Q3071 had no label → every edge lost)
     INTL_S1_IB_RERESOLVE=0  unresolved infobox member / member_of / label titles stay unresolved (old) instead of being re-resolved
                             locally: html-unescaped (&nbsp;), enwiki title → QID cache (expand/cache.sqlite t2q), the person's own
                             Wikidata P463 / P361 (group P527) whose label is the title; type-checked (GROUP / human / record label)
     INTL_S1_LABEL_SAMENAME=0  keep a Wikidata P264 label edge to a node that has the same base name as a label the infobox already
                             links but is another node (James Brown → King Records Japan beside King Records (United States))
"""
import collections
import html
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_corpus import extra_ok  # noqa: E402  (same music rule as intl/expand_entities.py for extra_entities.json)
import build_corpus  # noqa: E402
import node_guards  # noqa: E402  (label guards, audit_nodes 17/12)
# INTL_DATA_DIR (release core_v1): read every data/intl input from a frozen snapshot (data/intl/freeze_core_v1) instead of the live
# dir; unset = data/intl as before. Outputs are given explicitly (--out / --out-dir) in the frozen chain.
D = Path(__import__('os').environ['INTL_DATA_DIR']).resolve() if __import__('os').environ.get('INTL_DATA_DIR') else ROOT / 'data' / 'intl'
ST = D / 'structured'
SYM = {'COLLABORATED_WITH', 'SPOUSE_OF', 'RELATIVE_OF'}
TO_LABEL = {'SIGNED_TO', 'FOUNDED_LABEL'}
TY = D / 'types'   # intl/fetch_types.py: label_ok.json {qid: {is_label}}, genre_ok.json {qid: {is_music_genre}}
BAD_STUB = re.compile(r'(?i)^:|\(page does not exist\)|^independent|\blist of\b|\bawards?\b|\bagency\b|\bstudios?\b|distribution|publishing|'
                      r'\balbum\b|guinness|:|\bcomplete\b|\blive\b|field recordings|master recordings|^radio & records')
# real music genres / forms that Wikidata files under dance genre or musical form, not under Q188451 (checked by hand, 17/12)
MUSIC_GENRE_EXTRA = {'avant-garde', 'cabaret', 'spoken word', 'groove', 'polka', 'honky-tonk', 'ballad', 'salsa', 'cha-cha-cha', 'soundtrack',
                     'estrada', 'mambo', 'sirtaki'}
LABEL_NAME = re.compile(r'(?i)^(?!.*\b(list of|discography|album|song|single|film|award|tour)\b).*\b(records|recordings|music|label)\b')
LABEL_SUFFIX = re.compile(r'(?i)\s*\((record )?label\)$|^the\s+|\s+(records|recordings|music|record company|entertainment)$')
IB_GENRE = os.environ.get('INTL_S1_IB_GENRE', '1') != '0'
GENRE_NAME = os.environ.get('INTL_S1_GENRE_NAME', '1') != '0'
IB_RERESOLVE = os.environ.get('INTL_S1_IB_RERESOLVE', '1') != '0'
LABEL_SAMENAME = os.environ.get('INTL_S1_LABEL_SAMENAME', '1') != '0'
MUSIC_GENRE_Q = 'Q188451'   # Wikidata "music genre"


def norm(t):
    return re.sub(r'\s+', ' ', html.unescape(t or '').replace('\xa0', ' ').replace('_', ' ')).strip().lower()


def title_variants(t):
    """the infobox link title as written and html-unescaped (Zack de&nbsp;la&nbsp;Rocha → Zack de la Rocha)"""
    u = re.sub(r'\s+', ' ', html.unescape(t or '').replace('\xa0', ' ')).strip()
    return [t] if u == t else [t, u]


def name_key(t):
    """title / label compared by name: unescaped, disambiguation in parentheses dropped, case-folded, no leading 'the'"""
    return re.sub(r'^the\s+', '', re.sub(r'\s*\([^)]*\)$', '', norm(t))).strip()


def same_label_key(name):
    """same name of two labels: only the country / disambiguation in parentheses and a leading 'the' dropped (King Records (United
    States) = King Records (Japan)); label words stay, so EMI ≠ EMI Records and Sony Music ≠ Sony Records"""
    return name_key(name)


def label_key(name):
    k = (name or '').strip().lower()
    for _ in range(3):
        k = LABEL_SUFFIX.sub('', k).strip()
    return k


def jl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8')] if p.exists() else []


def main(loc=True, corpus=None, out=None):
    B = D / ('loc' if loc else 'raw')
    C = Path(corpus) if corpus else B / 'corpus'
    O = Path(out) if out else B
    O.mkdir(parents=True, exist_ok=True)
    arts = json.load(open(C / 'artists.json', encoding='utf-8'))
    ents = {e['qid']: e for e in jl(C / 'entities.jsonl')}
    db = sqlite3.connect(D / 'enwiki_intl.sqlite', timeout=120)
    lab = {q: l for q, l in db.execute('SELECT qid, label FROM labels')}
    claims = {q: json.loads(j) for q, j in db.execute('SELECT qid, json FROM claims')}
    A = {a['qid']: a for a in arts}
    kind = {q: ('GROUP' if a['kind'] == 'group' else 'ARTIST') for q, a in A.items()}
    nodes = {q: {'qid': q, 'name': a['title'], 'type': kind[q]} for q, a in A.items()}
    edges, seen = [], {}

    label_ok = json.load(open(TY / 'label_ok.json')) if (TY / 'label_ok.json').exists() else None
    genre_ok = json.load(open(TY / 'genre_ok.json')) if (TY / 'genre_ok.json').exists() else None
    artist_names = {a['title'].lower() for a in arts}
    alias = {}   # label stub id → label QID with the same normalized name (label:elektra records → Elektra)
    n_bad = collections.Counter()
    LG = build_corpus.LABEL_GUARDS
    ltypes = node_guards.LabelTypes(db, label_ok, D / 'expand' / 'cache.sqlite') if LG else None
    n_fix = collections.Counter()   # audit-B fixes (genre / re-resolve / same-name label)
    fix_ex = collections.defaultdict(list)

    # local title / type tables (no API): enwiki title → QID cache of intl/expand_entities.py (follows redirects), its Wikidata entities
    # (en label + P31 …), and P31 of every labelled QID in the snapshot
    t2q, xent, lab_p31 = {}, {}, {}
    if IB_GENRE or IB_RERESOLVE or GENRE_NAME:
        XC = D / 'expand' / 'cache.sqlite'
        if XC.exists():
            xc = sqlite3.connect(f'file:{XC}?mode=ro', uri=True)
            t2q = {t: (q, c) for t, q, c in xc.execute('SELECT title, qid, canon FROM t2q') if q}
            xent = {q: json.loads(j) for q, j in xc.execute('SELECT qid, json FROM ent')}
        lab_p31 = {q: json.loads(p or '[]') for q, p in db.execute('SELECT qid, p31 FROM labels')}
    q2canon = {}   # QID → its enwiki title (t2q canon), the last-resort English name of a genre
    for t, (q, c) in t2q.items():
        q2canon.setdefault(q, c)
    red = {norm(f): q for f, q in db.execute('SELECT from_title, qid FROM redirects')} if IB_RERESOLVE or IB_GENRE else {}
    red.update({norm(t): q for q, t in db.execute('SELECT qid, title FROM pages') if norm(t) not in red} if red else {})
    p31_of = lambda q: set(lab_p31.get(q) or []) | set(((xent.get(q) or {}).get('claims') or {}).get('P31') or [])
    p31_names = lambda q: [lab.get(v) or (xent.get(v) or {}).get('en') or '' for v in sorted(p31_of(q))]

    def title_qid(t):
        """enwiki link title → (QID, canonical title) through the local t2q cache, then the snapshot's redirects / page titles"""
        for v in title_variants(t):
            if v in t2q:
                return t2q[v]
        for v in title_variants(t):
            if norm(v) in red:
                return red[norm(v)], v
        return None, None

    def genre_name(g, canon=None):
        """English name of a genre QID: labels table (old rule), else genre_ok.label_en / expand-cache label / its enwiki title"""
        if lab.get(g) or not GENRE_NAME:
            return lab.get(g)
        return (genre_ok or {}).get(g, {}).get('label_en') or (xent.get(g) or {}).get('en') or \
            re.sub(r'\s*\([^)]*\)$', '', canon or q2canon.get(g) or '') or None

    def genre_forms(t):
        """spelling variants of a genre name: disambiguation dropped, ' music' dropped / added, hyphen ~ space (Hip hop music ~ hip-hop)"""
        k = norm(t)
        out = []
        for b in (k, re.sub(r'\s*\([^)]*\)$', '', k)):
            for m in (b, re.sub(r'\s+music$', '', b), b + ' music'):
                out += [m, m.replace('-', ' '), m.replace(' ', '-')]
        return list(dict.fromkeys(x for x in out if x))

    gidx = {}
    if IB_GENRE:
        gq = {g for g, v in (genre_ok or {}).items() if v.get('is_music_genre')} | \
             {q for q, p in lab_p31.items() if MUSIC_GENRE_Q in p} | \
             {q for q, e in xent.items() if MUSIC_GENRE_Q in ((e.get('claims') or {}).get('P31') or [])}
        amb = set()
        for g in sorted(gq):
            for nm in {genre_name(g), lab.get(g), (genre_ok or {}).get(g, {}).get('label_en'), (xent.get(g) or {}).get('en')} - {None, ''}:
                for f in genre_forms(nm):
                    if gidx.get(f, g) != g:
                        amb.add(f)   # two genres share this spelling → no name match on it
                    gidx.setdefault(f, g)
        for f in amb:
            del gidx[f]

    def genre_by_name(t):
        return next((gidx[f] for f in genre_forms(t) if f in gidx), None)

    def music_genre(g, name):
        """same gate as P136: genre_ok.is_music_genre, or the hand list MUSIC_GENRE_EXTRA; a QID genre_ok has not typed passes only
        when its P31 is music genre (Q188451)"""
        if genre_ok is not None and g in genre_ok:
            return bool(genre_ok[g].get('is_music_genre')) or (name or '').lower() in MUSIC_GENRE_EXTRA
        return MUSIC_GENRE_Q in p31_of(g) or (name or '').lower() in MUSIC_GENRE_EXTRA

    def add_node(q, name, t):
        if q in nodes or not name:
            return
        if t == 'LABEL':
            if q.startswith('label:'):
                if BAD_STUB.search(name) or name.lower() in artist_names:
                    n_bad['stub_khong_phai_hang'] += 1; return
            elif LG and ltypes.verdict(q, name):   # person / work / publisher / agency / venue … (P31, description, name)
                n_bad['qid_khong_phai_hang_' + ltypes.verdict(q, name)] += 1; return
            elif label_ok is not None and not (label_ok.get(q) or {}).get('is_label') and \
                    not (ltypes.fallback_ok(q, name) if LG else LABEL_NAME.search(name)):
                n_bad['qid_khong_phai_hang'] += 1; return
        nodes[q] = {'qid': q, 'name': name, 'type': t}

    def add(s, rel, d, method, attrs=None, prov=None):
        s, d = alias.get(s, s), alias.get(d, d)
        if not s or not d or s == d or s not in nodes or d not in nodes:
            return
        if rel in TO_LABEL and nodes[d]['type'] != 'LABEL':
            n_bad['dich_khong_phai_hang'] += 1; return
        k = (min(s, d), rel, max(s, d)) if rel in SYM else (s, rel, d)
        if k in seen:
            e = edges[seen[k]]
            e['methods'] = sorted(set(e['methods']) | {method})
            e['provenance'].append(prov or {'source': method})
            for kk, vv in (attrs or {}).items():
                e['attrs'].setdefault(kk, vv)
            return
        seen[k] = len(edges)
        edges.append({'src': k[0], 'rel': rel, 'dst': k[2], 'directed': rel not in SYM, 'methods': [method], 'attrs': dict(attrs or {}),
                      'provenance': [prov or {'source': method}]})

    # --- labels / genres as nodes
    for r in jl(ST / 'labels_signed.jsonl'):
        if r['artist'] in A:
            add_node(r['label'], r.get('label_name') or lab.get(r['label']), 'LABEL')
    for r in jl(ST / 'founded_label.jsonl'):
        if r['artist'] in A:
            add_node(r['label'], r.get('label_name'), 'LABEL')
    for q, e in ents.items():
        if e['type'] == 'LABEL':
            add_node(q, e['name'], 'LABEL')
    by_key = {}
    for q, n in nodes.items():
        if n['type'] == 'LABEL' and not q.startswith('label:'):
            by_key.setdefault(label_key(n['name']), q)
    for q in [q for q, n in nodes.items() if n['type'] == 'LABEL' and q.startswith('label:')]:
        k = by_key.get(label_key(nodes[q]['name']))
        if k:
            alias[q] = k; del nodes[q]
        elif LG and not node_guards.stub_label_ok(nodes[q]['name']) and not (ents.get(q) or {}).get('ib_redirect'):
            del nodes[q]; n_bad['stub_ten_khong_phai_hang'] += 1   # a stub without QID must look like a label (no Heidi Klum, Dutty Rock)
    for q in A:
        for s in claims.get(q, {}).get('P136', []):
            g = (s.get('v') or {}).get('id') if isinstance(s.get('v'), dict) else None
            if g and genre_ok is not None and not (genre_ok.get(g) or {}).get('is_music_genre') \
                    and (lab.get(g) or '').lower() not in MUSIC_GENRE_EXTRA:
                n_bad['the_loai_khong_phai_nhac'] += 1; continue
            gn = genre_name(g) if g else None
            if g and gn:
                if not lab.get(g):
                    n_fix['p136_the_loai_dat_ten_moi'] += 1
                add_node('genre:' + gn.lower(), gn, 'GENRE')
                add(q, 'HAS_GENRE', 'genre:' + gn.lower(), 'wikidata:P136', prov={'source': 'wikidata:P136', 'qid': g})
            elif g:
                n_fix['p136_the_loai_khong_ten_bo'] += 1
    # --- expanded entities (intl/expand_entities.py): linked musicians / groups outside the chosen set, with their own Wikidata facts
    XF = D / 'expand' / 'extra_entities.json'
    extra = [x for x in json.load(open(XF, encoding='utf-8')) if x['qid'] not in A and extra_ok(x)] if XF.exists() else []
    for x in extra:
        if x['qid'] in ents and x['type'] in ('ARTIST', 'GROUP'):
            add_node(x['qid'], x['name'], x['type']); nodes[x['qid']]['mo_rong'] = True
            kind.setdefault(x['qid'], x['type'])
    # recall round X (18/12): auxiliary endpoint entities of the corpus (build_corpus --aux-entities, entities.jsonl 'aux') are enrichment
    # nodes too – otherwise an infobox member / label link that now resolves to one of them loses its edge (48 MEMBER_OF on core1c).
    # No-op for a corpus without 'aux' rows. Off: INTL_S1_AUX_NODES=0
    if os.environ.get('INTL_S1_AUX_NODES', '1') != '0':
        for q, e in ents.items():
            if e.get('aux') and e['type'] in ('ARTIST', 'GROUP') and q not in nodes and q not in A:
                add_node(q, e['name'], e['type']); nodes[q]['mo_rong'] = True
                kind.setdefault(q, e['type'])
    for x in extra:
        if x['qid'] not in nodes or x['type'] not in ('ARTIST', 'GROUP'):
            continue
        for g in x.get('member_of', []):
            if kind.get(g) == 'GROUP' and x['type'] == 'ARTIST':
                add(x['qid'], 'MEMBER_OF', g, 'wikidata:P463', {'trang_thai': 'dang'})
        for l in x.get('labels', []):
            add(x['qid'], 'SIGNED_TO', l, 'wikidata:P264')
        for g in x.get('genres', []):
            if (genre_ok or {}).get(g, {}).get('is_music_genre') and genre_name(g):
                add(x['qid'], 'HAS_GENRE', 'genre:' + genre_name(g).lower(), 'wikidata:P136', prov={'source': 'wikidata:P136', 'qid': g})
    # --- re-resolve infobox titles build_corpus left unlinked (audit B: 315 member titles, 8 titles with &nbsp;). Local data only:
    # 1. the title (as written / html-unescaped) → QID through the enwiki title cache or the snapshot's redirects / page titles; an
    #    existing node must have the slot's type; a QID that is no node yet becomes an enrichment node (mo_rong) only when its Wikidata
    #    P31 says music group (GROUP_P31, not comedy / tribute: extra_type_ok) for a group slot, or human (Q5) for a person slot listed by
    #    a group's own infobox, and the title passes build_corpus.title_ok (a redirect of another type is not this entity);
    # 2. a title with no QID at all (the expand run never looked person member_of titles up) matches the page subject's OWN Wikidata
    #    P463 / P361 (person → group) or P527 (group → person) by name: Tupac "Thug Life (group)" = P463 Thug Life (musical group).
    #    Labels are only linked to existing LABEL nodes (no new label node without the label guards of build_corpus).
    ib_label_keys = {}
    claim_ids = lambda q, p: [s['v']['id'] for s in claims.get(q, {}).get(p, []) if isinstance(s.get('v'), dict) and s['v'].get('id')]
    pwt = {}

    def page_wt(q):
        if q not in pwt:
            row = db.execute('SELECT wikitext_z FROM pages WHERE qid=?', (q,)).fetchone()
            pwt[q] = __import__('zlib').decompress(row[0]).decode() if row and row[0] else None
        return pwt[q]

    def slot_entity(g, t, canon, typ, how):
        """QID g found for title t: an existing node of type typ, or a new enrichment node when Wikidata types it as typ"""
        if g in nodes:
            return (g, how) if nodes[g]['type'] == typ else (None, 'nut_sai_loai')
        e = xent.get(g) or {}
        cl = e.get('claims') or {}
        name = e.get('en') or lab.get(g)
        if not name or 'Q881' in (cl.get('P27') or []) + (cl.get('P495') or []):
            return None, 'khong_ten_hoac_vn'
        p31n = p31_names(g)
        if typ == 'GROUP':
            ok = any(build_corpus.GROUP_P31.search(x) for x in p31n) and build_corpus.extra_type_ok('GROUP', p31n)
        else:
            ok = 'Q5' in p31_of(g)
        if not ok or (how == 't2q' and not build_corpus.title_ok(t, typ, [x for x in (canon, name) if x])):
            return None, 'khong_dung_loai'
        add_node(g, name, typ)
        nodes[g]['mo_rong'] = True
        kind[g] = typ
        return g, how + '_nut_moi'

    def resolve_slot(page_q, t, typ, props):
        g, canon = title_qid(t)
        if g:
            return slot_entity(g, t, canon, typ, 't2q')
        k = {name_key(v) for v in title_variants(t)}
        cand = [g for p in props for g in claim_ids(page_q, p) if name_key(lab.get(g) or (xent.get(g) or {}).get('en')) in k]
        if not cand:
            return None, 'khong_qid'
        return slot_entity(cand[0], t, None, typ, 'wikidata_' + '_'.join(props) + '_ten')

    def reresolve(rows):
        for r in rows:
            q = r['qid']
            if kind.get(q) == 'GROUP':
                for f in ('current_members', 'past_members', 'members'):
                    fv = r.get(f) or {}
                    for t in list(fv.get('unlinked') or []):
                        x, how = resolve_slot(q, t, 'ARTIST', ('P527',))
                        n_fix[f'rr_{f}:{how}'] += 1
                        if x and x not in fv['links']:
                            fv['links'].append(x); fv['unlinked'].remove(t)
                            fix_ex['rr_member'].append((r['title'], f, t, x, nodes[x]['name'], how))
            if kind.get(q) == 'ARTIST' and build_corpus.IB_PEOPLE:
                for f in ('current_member_of', 'past_member_of'):
                    fv = r.get(f) or {}
                    for pr in fv.get('pairs') or []:
                        t, x0 = pr
                        if x0:
                            continue
                        x, how = resolve_slot(q, t, 'GROUP', ('P463', 'P361'))
                        n_fix[f'rr_{f}:{how}'] += 1
                        if not x:
                            continue
                        pr[1] = x
                        fv.setdefault('links', []).append(x)
                        if t in (fv.get('unlinked') or []):
                            fv['unlinked'].remove(t)
                        note = (fv.get('notes') or {}).get(t, '')
                        if node_guards.TOURING.search(note) or re.search(r'(?i)touring|session', note) or \
                                node_guards.touring_note(page_wt(q), node_guards.name_forms(nodes[x]['name']) | {t}, None,
                                                         node_guards.name_forms(r['title'])):
                            fv.setdefault('touring', []).append(x)
                        fix_ex['rr_member_of'].append((r['title'], f, t, x, nodes[x]['name'], how))
            fv = r.get('label') or {}
            for t in list(fv.get('unlinked') or []):
                g, _ = title_qid(t)
                g = alias.get(g, g)
                ok = g in nodes and nodes[g]['type'] == 'LABEL'
                n_fix['rr_label:' + ('co' if ok else 'khong')] += 1
                if ok and g not in fv['links']:
                    fv['links'].append(g); fv['unlinked'].remove(t)
                    fix_ex['rr_label'].append((r['title'], t, g, nodes[g]['name']))

    # --- infobox
    ibrows = jl(C / 'infobox.jsonl')
    if IB_RERESOLVE:
        reresolve(ibrows)
    for r in ibrows:
        q = r['qid']
        if IB_GENRE and q in nodes:
            # infobox `genre` (audit B: only P136 was read, so 45 % of the genres a page states had no edge). Every wikilink of the
            # field (flatlist / hlist / <br> / plain links, read by build_corpus up to the field boundary) → QID by its enwiki title
            # (t2q cache, redirects); a title with no local QID falls back to the name of a music-genre QID ("Soul" ~ soul).
            # Same music gate and node id 'genre:<English label>' as P136, so both sources meet on one node.
            for t in (r.get('genre') or {}).get('targets', []):
                g, canon = title_qid(t)
                how = 't2q'
                if not g:
                    g, how = genre_by_name(t), 'ten'
                if not g:
                    n_fix['ib_genre_khong_resolve'] += 1; fix_ex['ib_genre_khong_resolve'].append(t); continue
                gn = genre_name(g, canon)
                if not gn or not music_genre(g, gn):
                    n_fix['ib_genre_khong_phai_nhac'] += 1; fix_ex['ib_genre_khong_phai_nhac'].append((t, g, gn)); continue
                gid = 'genre:' + gn.lower()
                add_node(gid, gn, 'GENRE')
                k = (q, 'HAS_GENRE', gid)
                n_fix['ib_genre_' + ('trung_p136' if k in seen else 'moi')] += 1
                n_fix['ib_genre_qua_' + how] += 1
                if k not in seen:
                    fix_ex['ib_genre_moi'].append((r['title'], t, g, gn, how))
                add(q, 'HAS_GENRE', gid, 'infobox:genre', prov={'source': 'infobox:genre', 'page': q, 'qid': g, 'title': t})
        if LABEL_SAMENAME:
            for x in (r.get('label') or {}).get('links', []):
                if alias.get(x, x) in nodes:
                    ib_label_keys.setdefault(q, {}).setdefault(same_label_key(nodes[alias.get(x, x)]['name']), set()).add(alias.get(x, x))
        for x in (r.get('label') or {}).get('links', []):
            add(q, 'SIGNED_TO', x, 'infobox:label', prov={'source': 'infobox:label', 'page': q})
        for x in (r.get('associated_acts') or {}).get('links', []):
            add(q, 'COLLABORATED_WITH', x, 'infobox:associated_acts', {'yeu': True}, {'source': 'infobox:associated_acts', 'page': q})
        if kind.get(q) == 'GROUP':
            for f, st in (('current_members', 'dang'), ('members', 'dang'), ('past_members', 'da_roi')):
                for x in (r.get(f) or {}).get('links', []):
                    if kind.get(x) == 'ARTIST':
                        add(x, 'MEMBER_OF', q, 'infobox:' + f, {'trang_thai': st}, {'source': 'infobox:' + f, 'page': q})
    # --- person infobox fields (build_corpus INTL_IB_PEOPLE; audit trich_sot_B): current_member_of / past_member_of → MEMBER_OF (dang /
    # da_roi), spouse → SPOUSE_OF, relatives / children / parents → RELATIVE_OF. A membership the person's page names but that is a
    # touring / session / fill-in stint (Axl Rose → AC/DC, Satriani → Deep Purple, Simon Phillips → The Who) is not MEMBER_OF:
    #   kept when the group's own infobox member list has the person; otherwise dropped when a touring note / sentence exists, or when the
    #   group's member list is complete (no "see list of …") and lacks the person (James Newton Howard → Toto).
    n_people = collections.Counter()
    if build_corpus.IB_PEOPLE:
        glist = {r['qid']: {x for f in ('current_members', 'past_members', 'members') for x in (r.get(f) or {}).get('links', [])}
                 for r in ibrows if kind.get(r['qid']) == 'GROUP'}
        # the group's member list is complete when no members field points elsewhere ("See list of AC/DC members", "Full list",
        # "List of Black Sabbath … members", "See below"); a person missing from a complete list is not a member (James Newton Howard
        # → Toto, Simon Phillips → The Who, Mike Portnoy → Avenged Sevenfold were touring / session players)
        gcomplete = {r['qid'] for r in ibrows if kind.get(r['qid']) == 'GROUP'
                     and any(r.get(f) for f in ('current_members', 'past_members', 'members'))
                     and not any(re.search(r'(?i)list of|\bsee\b|full list|\bbelow\b|former members|\bothers\b',
                                           (r.get(f) or {}).get('text', '') + ' ' + ' '.join((r.get(f) or {}).get('targets', [])))
                                 for f in ('current_members', 'past_members', 'members'))}
        rel_of = re.compile(r'(?i)\b(sister|brother|sibling|half-sister|half-brother)\b')
        par_of = re.compile(r'(?i)\b(father|mother|parent)\b')
        chi_of = re.compile(r'(?i)\b(son|daughter|child)\b')
        for r in ibrows:
            q = r['qid']
            if kind.get(q) != 'ARTIST':
                continue
            for f, st in (('current_member_of', 'dang'), ('past_member_of', 'da_roi')):
                fv = r.get(f) or {}
                for t, g in fv.get('pairs', []):
                    if not g or kind.get(g) != 'GROUP':
                        continue
                    listed = q in glist.get(g, ())
                    if not listed and g in fv.get('touring', []):
                        n_people['member_of_luu_dien_bo'] += 1; continue
                    if not listed and g in gcomplete:
                        n_people['member_of_khong_xac_nhan_bo'] += 1; continue
                    n_people['member_of_' + st] += 1
                    add(q, 'MEMBER_OF', g, 'infobox:' + f, {'trang_thai': st}, {'source': 'infobox:' + f, 'page': q})
            for t, o in (r.get('spouse') or {}).get('pairs', []):
                if o and kind.get(o) == 'ARTIST':
                    n_people['spouse'] += 1
                    add(q, 'SPOUSE_OF', o, 'infobox:spouse', {'quan_he': 'vo_chong'}, {'source': 'infobox:spouse', 'page': q})
            for f in ('relatives', 'children', 'parents'):
                fv = r.get(f) or {}
                for t, o in fv.get('pairs', []):
                    if not o or kind.get(o) != 'ARTIST':
                        continue
                    note = (fv.get('notes') or {}).get(t, '')
                    prov = {'source': 'infobox:' + f, 'page': q}
                    n_people[f] += 1
                    if re.search(r'(?i)in-law|\bin law\b|\bstep|\bgod(?:father|mother|son|daughter|child)', note):
                        # in-laws / step / god relations (Diana Ross mother-in-law of Ashlee Simpson): not parent–child
                        add(q, 'RELATIVE_OF', o, 'infobox:' + f, {'quan_he': 'ho_hang'}, prov)
                    elif f == 'children' or (f == 'relatives' and chi_of.search(note)):
                        add(q, 'RELATIVE_OF', o, 'infobox:' + f, {'quan_he': 'cha_me_con', 'cha_me': q}, prov)
                    elif f == 'parents' or (f == 'relatives' and par_of.search(note)):
                        add(o, 'RELATIVE_OF', q, 'infobox:' + f, {'quan_he': 'cha_me_con', 'cha_me': o}, prov)
                    elif rel_of.search(note):
                        add(q, 'RELATIVE_OF', o, 'infobox:' + f, {'quan_he': 'anh_chi_em'}, prov)
                    else:
                        add(q, 'RELATIVE_OF', o, 'infobox:' + f, {'quan_he': 'ho_hang'}, prov)
    # --- structured
    for r in jl(ST / 'influence.jsonl'):
        add(r['a'], 'INSPIRED_BY', r['b'], 'wikidata:P737')
    members = collections.defaultdict(set)
    for r in jl(ST / 'membership.jsonl'):
        members[r['group']].add(r['person'])
        add(r['person'], 'MEMBER_OF', r['group'], 'wikidata:P463', {'trang_thai': 'da_roi' if r.get('end') else 'dang', 'tu': r.get('start'), 'den': r.get('end')})
    for e in edges:
        if e['rel'] == 'MEMBER_OF':
            members[e['dst']].add(e['src'])
    LTQ = TY / 'label_title_qid.json'
    lt_q = {v['qid'] for v in json.load(open(LTQ, encoding='utf-8')).values() if v.get('qid')} if LABEL_SAMENAME and LTQ.exists() else set()
    for r in jl(ST / 'labels_signed.jsonl'):
        if LABEL_SAMENAME:
            # the infobox already links a label of this base name and P264 points to ANOTHER node of that name (King Records
            # (United States) in the infobox, P264 = King Records Japan): the Wikidata value is the namesake → not added
            l = alias.get(r['label'], r['label'])
            ibk = ib_label_keys.get(r['artist']) or {}
            sk = same_label_key((nodes.get(l) or {}).get('name'))
            # only when both are labels with their own enwiki article (distinct namesakes); a QID without an article is a Wikidata
            # duplicate of the same label (Sony Music Q330629 / Q56760250, EMI Q55965015) that build_graph F11 folds – its P264 stays
            if l in nodes and sk and sk in ibk and l not in ibk[sk] and l in lt_q and all(x in lt_q for x in ibk[sk]):
                n_fix['p264_cung_ten_khac_nut_bo'] += 1
                fix_ex['p264_cung_ten'].append((nodes.get(r['artist'], {}).get('name'), nodes[l]['name'], l,
                                                [(nodes[x]['name'], x) for x in sorted(ibk[sk])]))
                continue
        add(r['artist'], 'SIGNED_TO', r['label'], 'wikidata:P264', {'tu': r.get('start'), 'den': r.get('end')})
    def year(q, p):
        for st in claims.get(q, {}).get(p, []):
            v = st.get('v')
            if isinstance(v, dict) and str(v.get('time', ''))[1:5].isdigit():
                return int(str(v['time'])[1:5])
        return None

    def active_from(q):   # group: inception; person: born + 15
        y = year(q, 'P571')
        return y if y else (year(q, 'P569') + 15 if year(q, 'P569') else None)

    def cover(w, art):
        """writer / producer died before the artist was active → the artist recorded an old song (a cover), not a work made for them
        (diag_X: Lennon → Guns N' Roses, Richard Rodgers → 62 performers)"""
        d, a0 = year(w, 'P570'), active_from(art)
        return bool(d and a0 and d < a0)

    n_inner = collections.Counter()
    for r in jl(ST / 'produced.jsonl'):
        if r['producer'] in members.get(r['artist'], ()):
            n_inner['produced_noi_bo'] += 1; continue   # a member producing their own band = band's record, already MEMBER_OF
        if cover(r['producer'], r['artist']):
            n_inner['produced_cover'] += 1; continue
        add(r['producer'], 'PRODUCED', r['artist'], 'wikidata:P162', {'n_works': r['n_works'], 'works': r['works'][:5]})
    for r in jl(ST / 'wrote_for.jsonl'):
        if r['writer'] in members.get(r['artist'], ()):
            n_inner['wrote_for_noi_bo'] += 1; continue  # member writing for their own group is not "writing for another artist"
        if cover(r['writer'], r['artist']):
            n_inner['wrote_for_cover'] += 1; continue
        add(r['writer'], 'WROTE_FOR', r['artist'], 'wikidata:P86/P676', {'n_works': r['n_works'], 'works': r['works'][:5]})
    for r in jl(ST / 'founded_label.jsonl'):
        add(r['artist'], 'FOUNDED_LABEL', r['label'], 'wikidata:P112', {'nam': r.get('inception')})
    for q in A:
        cl = claims.get(q, {})
        ids = lambda p: [s['v']['id'] for s in cl.get(p, []) if isinstance(s.get('v'), dict) and s['v'].get('id')]
        for o in ids('P26'):
            add(q, 'SPOUSE_OF', o, 'wikidata:P26', {'quan_he': 'vo_chong'})
        for o in ids('P3373'):
            add(q, 'RELATIVE_OF', o, 'wikidata:P3373', {'quan_he': 'anh_chi_em'})
        for o in ids('P22') + ids('P25'):
            add(o, 'RELATIVE_OF', q, 'wikidata:P22/P25', {'quan_he': 'cha_me_con', 'cha_me': o})
        for o in ids('P40'):
            add(q, 'RELATIVE_OF', o, 'wikidata:P40', {'quan_he': 'cha_me_con', 'cha_me': q})
    # eponymous group whose member has the same name (Marilyn Manson (band) ↔ Marilyn Manson) → one node (the person); "X and the Y"
    # bands (Nick Cave and the Bad Seeds, Paul McCartney and Wings) have other names and stay separate
    base = lambda n: re.sub(r'\s*\(.*\)$', '', n or '').strip().lower()
    # entity-merge audit (reports/intl/verify/entity_merge.md): a band and its same-name person stay SEPARATE nodes by default;
    # INTL_MERGE_BAND_PERSON=1 restores the old fold (wrongly attached edges are fixed in build_graph via data/intl/edge_reattach.json)
    MERGE_BAND_PERSON = os.environ.get('INTL_MERGE_BAND_PERSON', '0') == '1'
    same = {g: p for g, ps in members.items() for p in ps
            if g in nodes and p in nodes and nodes[g]['type'] == 'GROUP' and base(nodes[g]['name']) == base(nodes[p]['name'])} \
        if MERGE_BAND_PERSON else {}
    if same:
        merged, idx = [], {}
        for e in edges:
            e['src'], e['dst'] = same.get(e['src'], e['src']), same.get(e['dst'], e['dst'])
            if e['src'] == e['dst']:
                continue
            k = (min(e['src'], e['dst']), e['rel'], max(e['src'], e['dst'])) if e['rel'] in SYM else (e['src'], e['rel'], e['dst'])
            if k in idx:   # the group's edge and the person's edge become one: keep both sources and every attribute
                m = merged[idx[k]]
                m['methods'] = sorted(set(m['methods']) | set(e['methods']))
                m['provenance'] += [p for p in e['provenance'] if p not in m['provenance']]
                for kk, vv in e['attrs'].items():
                    if kk == 'trang_thai' and 'da_roi' in (vv, m['attrs'].get(kk)):
                        m['attrs'][kk] = 'da_roi'
                    elif m['attrs'].get(kk) is None:
                        m['attrs'][kk] = vv
                continue
            idx[k] = len(merged); merged.append(e)
        edges[:] = merged
        for g, p in same.items():
            nodes[p].setdefault('aliases', []).append(nodes[g]['name']); del nodes[g]
        n_inner['gop_nhom_trung_ten'] = len(same)
    deg = collections.Counter(x for e in edges for x in (e['src'], e['dst']))
    for q in [q for q, n in nodes.items() if n['type'] in ('LABEL', 'GENRE') and not deg[q]]:
        del nodes[q]   # no isolated label / genre nodes
    with open(O / 'step1_edges.jsonl', 'w', encoding='utf-8') as f:
        for e in edges:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    (O / 'step1_merge.json').write_text(json.dumps(same, ensure_ascii=False), encoding='utf-8')
    (O / 'step1_alias.json').write_text(json.dumps(alias, ensure_ascii=False), encoding='utf-8')   # label stub → QID, for steps 2–3
    (O / 'step1_nodes.json').write_text(json.dumps(list(nodes.values()), ensure_ascii=False, indent=0), encoding='utf-8')
    if n_fix and (IB_GENRE or GENRE_NAME or IB_RERESOLVE or LABEL_SAMENAME):   # audit-B fixes: counts + examples for review (side file of this step)
        (O / 'step1_fix_report.json').write_text(json.dumps({'flags': {'INTL_S1_IB_GENRE': IB_GENRE, 'INTL_S1_GENRE_NAME': GENRE_NAME,
                                                                        'INTL_S1_IB_RERESOLVE': IB_RERESOLVE,
                                                                        'INTL_S1_LABEL_SAMENAME': LABEL_SAMENAME},
                                                              'counts': dict(sorted(n_fix.items())),
                                                              'examples': {k: v for k, v in fix_ex.items()}},
                                                             ensure_ascii=False, indent=1), encoding='utf-8')
    c = collections.Counter(e['rel'] for e in edges)
    print(O.name, '| nút', len(nodes), dict(collections.Counter(n['type'] for n in nodes.values())), '| cạnh', len(edges), dict(c),
          '| bỏ', dict(n_inner), '| gộp hãng stub→QID', len(alias), '| loại', dict(n_bad), '| infobox người', dict(n_people),
          '| types', label_ok is not None, genre_ok is not None, '| sửa audit B', dict(sorted(n_fix.items())))


if __name__ == '__main__':
    av = sys.argv
    main(loc='--khong-loc' not in av, corpus=av[av.index('--corpus') + 1] if '--corpus' in av else None,
         out=av[av.index('--out') + 1] if '--out' in av else None)
