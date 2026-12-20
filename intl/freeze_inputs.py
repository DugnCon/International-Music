"""Input manifest and frozen snapshot for the core build (QA Review 2 – 1.2 / 2.4, release core_v1, 17/12).

Every file the core chain reads (build_corpus → step1 → step2 → filter_candidates → build_graph → eval_run) is listed here once, so the
build manifest (data/clean/<ver>/inputs_<ver>.json) and the frozen snapshot (data/intl/freeze_core_v1/MANIFEST.json) share one list.
Entries: {path, md5, bytes}; a sqlite file also gets row counts + max rowid per table; a directory gets one entry per file.

  python3 intl/freeze_inputs.py freeze DEST [--audit FILE] [--step3 FILE]   # copy every data/intl input under DEST (same layout) + MANIFEST.json
  python3 intl/freeze_inputs.py verify DEST/MANIFEST.json                 # md5 of every frozen copy (exit 1 on a mismatch)

Build from the snapshot: INTL_DATA_DIR=DEST (read by build_corpus / step1 / step2 / filter_candidates / build_graph / fetch_external /
eval_run) and `build_graph.py --freeze DEST/MANIFEST.json` (md5 check before the build). sqlite files are copied with the sqlite backup
API (consistent even while another process writes the live file). Nothing here calls an API.
"""
import hashlib
import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / 'data' / 'intl'

# files under data/intl (relative paths) that the core chain reads; '/' at the end = whole directory
DATA_INPUTS = [
    'enwiki_intl.sqlite',                  # pages / claims / labels / redirects / vi_labels / page_set
    'artists.json',                        # the 2,000 chosen artists (build_corpus, fetch_external.load_set)
    'vi_label_overrides.json',             # build_graph display labels
    'merge_entities.json', 'edge_reattach.json',   # F17 (off by default; recorded anyway)
    'types/genre_ok.json', 'types/label_ok.json', 'types/label_title_qid.json',
    'structured/',                         # step1 Wikidata relation dumps
    'expand/extra_entities.json', 'expand/cache.sqlite',
    'external/edges.jsonl', 'external/new_nodes.json', 'external/extra_nodes.json', 'external/wd_members.json',
    'external/page_sets.json', 'external/cache.sqlite',
    # read by fetch_external.load_set / LabelResolver when build_graph imports it (old fixed paths, not --src-dir): group kinds and
    # SIGNED_TO degree of labels. Frozen as they are; see the release note.
    'loc/corpus/artists.json', 'loc/step1_edges.jsonl',
    'gold/',                               # eval_run / step3 prepare (gold sentences)
]


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as fh:
        for blk in iter(lambda: fh.read(1 << 20), b''):
            h.update(blk)
    return h.hexdigest()


def sqlite_counts(p):
    out = {}
    try:
        c = sqlite3.connect(f'file:{p}?mode=ro', uri=True, timeout=120)
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            n = c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            try:
                mx = c.execute(f'SELECT MAX(rowid) FROM "{t}"').fetchone()[0]
            except sqlite3.Error:
                mx = None
            out[t] = {'rows': n, 'max_rowid': mx}
        c.close()
    except sqlite3.Error as ex:
        out['_error'] = str(ex)
    return out


def entry(p):
    p = Path(p)
    if not p.exists():
        return {'path': str(p.resolve()) if p.parent.exists() else str(p), 'md5': None}
    if p.is_dir():
        return {'path': str(p.resolve()), 'dir': {f.name: entry(f) for f in sorted(p.iterdir()) if f.is_file()}}
    e = {'path': str(p.resolve()), 'md5': md5(p), 'bytes': p.stat().st_size}
    if p.suffix == '.sqlite':
        e['sqlite'] = sqlite_counts(p)
    elif p.suffix == '.jsonl':
        with open(p, 'rb') as fh:
            e['lines'] = sum(1 for _ in fh)
    return e


def describe(files):
    """{name: path} → {name: entry}"""
    return {k: entry(v) for k, v in files.items()}


def copy_sqlite(src, dst):
    s = sqlite3.connect(f'file:{src}?mode=ro', uri=True, timeout=300)
    d = sqlite3.connect(dst)
    with d:
        s.backup(d)
    d.close(); s.close()


def freeze(dest, extra=None):
    """copy DATA_INPUTS (+ extra {name: path}) under dest, write MANIFEST.json; refuses a non-empty dest"""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        sys.exit(f'{dest} is not empty – a snapshot is never overwritten')
    dest.mkdir(parents=True, exist_ok=True)
    files, src_of = {}, {}
    for rel in DATA_INPUTS:
        src = LIVE / rel.rstrip('/')
        if not src.exists():
            files[rel] = {'path': str(dest / rel), 'md5': None, 'missing_at_freeze': True}
            continue
        items = [(f, Path(rel.rstrip('/')) / f.name) for f in sorted(src.iterdir()) if f.is_file()] if src.is_dir() else [(src, Path(rel))]
        for f, r in items:
            t = dest / r
            t.parent.mkdir(parents=True, exist_ok=True)
            if f.suffix == '.sqlite':
                copy_sqlite(f, t)
            else:
                shutil.copy2(f, t)
            files[str(r)] = entry(t)
            src_of[str(r)] = {'live': str(f), 'live_md5_at_freeze': md5(f) if f.suffix != '.sqlite' else None}
    for name, p in (extra or {}).items():
        p = Path(p)
        t = dest / 'extra' / p.name
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, t)
        files['extra/' + p.name] = entry(t)
        src_of['extra/' + p.name] = {'live': str(p), 'role': name, 'live_md5_at_freeze': md5(p)}
    import datetime as dt
    man = {'created': dt.datetime.now().isoformat(timespec='seconds'), 'live_root': str(LIVE), 'files': files, 'source': src_of,
           'use': 'INTL_DATA_DIR=<this dir> for every chain step; build_graph --freeze <this>/MANIFEST.json'}
    (dest / 'MANIFEST.json').write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding='utf-8')
    return man


def verify(manifest):
    man = json.load(open(manifest, encoding='utf-8'))
    root = Path(manifest).parent
    bad = []
    for rel, e in man['files'].items():
        p = root / rel
        if e.get('md5') is None:
            if p.exists():
                bad.append(f'{rel}: missing at freeze but present now')
            continue
        if not p.exists():
            bad.append(f'{rel}: missing'); continue
        if md5(p) != e['md5']:
            bad.append(f'{rel}: md5 changed')
    return bad


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == 'freeze':
        arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
        ex = {k: arg('--' + k) for k in ('audit', 'step3') if arg('--' + k)}
        m = freeze(sys.argv[2], ex)
        print(len(m['files']), 'files frozen →', Path(sys.argv[2]) / 'MANIFEST.json')
    elif len(sys.argv) >= 3 and sys.argv[1] == 'verify':
        b = verify(sys.argv[2])
        print('OK' if not b else '\n'.join(b))
        sys.exit(1 if b else 0)
    else:
        print(__doc__)
