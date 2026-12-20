"""Auxiliary endpoint entities (recall round X, 18/12): musicians / groups / labels that the corpus pages WIKILINK, that the expand cache
(expand/cache.sqlite: t2q title → QID, ent QID → Wikidata claims) already knows, but that never became entities. Offline – no API.

Root causes (trich_sot_pr2_blind §5.3 a1, trich_sot_pr2_gold a4 / a6), confirmed on the frozen cache:
  1. 990 cached QIDs have no English label stored ('en': null – Tyga, Future, William Orbit, Lil Baby …); expand_entities drops them
     as 'khong_co_nhan' → name them by their enwiki canonical title (t2q canon) instead.                         flag INTL_AUX_NONAME
  2. extra_entities.json is older than the core corpus: titles of the core corpus that the cache resolves (Al Jolson, Stargate, Gustav
     Mahler) were never classified → classify every unlinked title of THIS corpus again with the same guards.
  3. occupation classifier: a singer whose P106 list is led / outnumbered by actor / presenter / writer families (Lola Beltrán,
     Regine Velasquez, Bessie Smith, Bernie Taupin) is "not music" → music evidence also counts a record label (P264) and a music
     genre (P136, genre_ok.is_music_genre): a person with BOTH (recording career evidence) passes when music families + 1 >= other
     families. Ties without that evidence (Meryl Streep, Anne Hathaway, Jeremy Irons: 'singer' + actor) stay out.  flag INTL_OCC_EVIDENCE
  Guards kept: Vietnamese out; build_corpus.extra_type_ok (comedy / tribute groups, label guards); title_ok (type-changing redirects);
  a GROUP whose P31 also says magazine / publisher / website / company / broadcaster (The New Yorker has 'production team') is out.
Rows have the extra_entities.json shape plus 'aux_ok': True and 'aux_why' (noname / stale / occ_evidence); build_corpus loads them
with --aux-entities FILE as enrichment nodes (mo_rong, aux) – build_graph F25 drops the ones that end with degree 0.

Run: INTL_DATA_DIR=data/intl/freeze_core_v1 python3 intl/aux_entities.py --corpus data/intl/loc/corpus_core_v1 --out FILE.json
"""
import argparse
import collections
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_corpus as bc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
D = Path(os.environ['INTL_DATA_DIR']).resolve() if os.environ.get('INTL_DATA_DIR') else ROOT / 'data' / 'intl'
NONAME = os.environ.get('INTL_AUX_NONAME', '1') != '0'
OCC_EVIDENCE = os.environ.get('INTL_OCC_EVIDENCE', '1') != '0'
GROUP_P31_DENY = re.compile(r'(?i)magazine|publish|website|newspaper|company|business|broadcast|television|radio station|film|'
                            r'periodical|organi[sz]ation|venue|festival|record label')
LABEL_P31 = re.compile(r'(?i)record label|record company')
ROLE = re.compile(r'(?i)(?:produced|co-produced|producer|written|co-written|penned|composed|featuring|feat\.|with)\s*(?:by\s*)?$')


def music_person_ev(occ, has_label, has_genre):
    """build_corpus.music_person, plus (INTL_OCC_EVIDENCE) a tie-break by music claims: a person with a record label (P264) AND a
    music genre (P136) passes when music occupation families + 1 >= the non-music families (actor variants count once, generic
    'artist' not at all) – Lola Beltrán, Regine Velasquez, Bessie Smith, Bernie Taupin"""
    if bc.music_person(occ):
        return True
    if not OCC_EVIDENCE or not (has_label and has_genre):
        return False
    occ = [o for o in occ or [] if o]
    music = {o.lower() for o in occ if bc.MUSIC_OCC.search(o)}
    if not music:
        return False
    other = {next((f for rx, f in bc._OCC_FAMILY if rx.search(o)), o.lower()) for o in occ
             if not bc.MUSIC_OCC.search(o) and not bc._OCC_GENERIC.match(o)}
    return len(music) + 1 >= len(other)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--corpus', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    C = Path(a.corpus)
    ents = {json.loads(l)['qid'] for l in open(C / 'entities.jsonl', encoding='utf-8')}
    old = {x['qid'] for x in json.load(open(D / 'expand' / 'extra_entities.json', encoding='utf-8'))}
    gok = json.load(open(D / 'types' / 'genre_ok.json', encoding='utf-8'))
    db = sqlite3.connect(D / 'expand' / 'cache.sqlite')
    t2q = {t: (q, c) for t, q, c in db.execute('SELECT title, qid, canon FROM t2q') if q}
    ent = {q: json.loads(j) for q, j in db.execute('SELECT qid, json FROM ent')}
    L = lambda v: (ent.get(v) or {}).get('en') or ''
    cnt, role = collections.Counter(), collections.Counter()
    for l in open(C / 'sentences.jsonl', encoding='utf-8'):
        s = json.loads(l)
        for t in s.get('unlinked') or []:
            t = t.split('#')[0].strip()
            cnt[t] += 1
    for l in open(C / 'infobox.jsonl', encoding='utf-8'):
        r = json.loads(l)
        for f in ('associated_acts', 'current_members', 'past_members', 'members', 'label'):
            for t in (r.get(f) or {}).get('unlinked') or []:
                cnt[t.split('#')[0].strip()] += 3
    titles_of = collections.defaultdict(list)
    for t in cnt:
        if t in t2q and t2q[t][0] not in ents:
            titles_of[t2q[t][0]].append((t, t2q[t][1]))
    out, why = [], collections.Counter()
    for q, tcs in titles_of.items():
        e = ent.get(q)
        if not e:
            why['khong_co_trong_cache'] += 1; continue
        name = e.get('en')
        noname = not name
        if noname:
            if not NONAME:
                why['khong_co_nhan'] += 1; continue
            name = tcs[0][1]                       # enwiki canonical title (same for every title of q)
        cl = e.get('claims') or {}
        if 'Q881' in (cl.get('P27') or []) + (cl.get('P495') or []):
            why['viet_nam'] += 1; continue
        p31 = [L(v) for v in cl.get('P31', [])]
        occ = [L(v) for v in cl.get('P106', [])]
        ev = False
        if 'Q5' in (cl.get('P31') or []):
            has_g = any((gok.get(g) or {}).get('is_music_genre') for g in cl.get('P136') or [])
            typ = 'ARTIST' if music_person_ev(occ, cl.get('P264'), has_g) else None
            ev = typ and not bc.music_person(occ)
        elif any(bc.GROUP_P31.search(x) for x in p31):
            typ = None if any(GROUP_P31_DENY.search(x) for x in p31) else 'GROUP'
        elif any(LABEL_P31.search(x) for x in p31):
            typ = 'LABEL'
        else:
            typ = None
        if not typ:
            why['khong_phai_nhac'] += 1; continue
        if not bc.extra_type_ok(typ, p31, name):
            why['p31_bi_chan_' + typ] += 1; continue
        tl = [(t, c) for t, c in tcs if bc.title_ok(t, typ, [c, name])]
        if not tl:
            why['moi_tieu_de_doi_loai'] += 1; continue
        w = 'occ_evidence' if ev else 'noname' if noname else 'stale' if q not in old else 'old_extra'
        if w == 'old_extra':          # already handled by extra_entities.json (dropped there by its own guards) – not ours
            why['da_co_trong_extra'] += 1; continue
        why[typ + ':' + w] += 1
        out.append({'qid': q, 'name': name, 'type': typ, 'titles': sorted({x for tc in tl for x in tc}),
                    'n_mentions': sum(cnt[t] for t, _ in tl), 'occupations': occ[:20], 'p31': p31[:4],
                    'labels': (cl.get('P264') or [])[:10], 'member_of': (cl.get('P463') or [])[:10],
                    'aux_ok': True, 'aux_why': w})
    out.sort(key=lambda x: -x['n_mentions'])
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding='utf-8')
    print(dict(why), '| giữ', len(out), '→', a.out)
    print('cờ', {'INTL_AUX_NONAME': NONAME, 'INTL_OCC_EVIDENCE': OCC_EVIDENCE})


if __name__ == '__main__':
    main()
