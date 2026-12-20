"""Extension artist sets for build_corpus.py (kept out of build_corpus.py so its diff stays minimal while other agents edit it).

- extra_artists(argv): rows of every `--extra-artists FILE` (e.g. data/intl/artists_ext_usuk.json) not already in the core list, each
  flagged with the set name (`ext_usuk: True` for *usuk* files, else `ext_<stem>: True`) and `bo` = that name; build_corpus then
  processes them as ordinary artist pages (same guards: music occupation, music infobox / lead noun, not Vietnamese, one page = one node).
- only_listed(pages, arts): the pages table also holds pages of extension sets (intl/fetch_pages.py --artists); a build without
  --extra-artists must read only the core pages (label vocabulary, page owners), exactly as before the extension was fetched.
- mark(ents, keep): copy the set flag onto the entity rows (entities.jsonl) of extension artists.
"""
import json
from pathlib import Path


def set_name(path):
    p = Path(path)
    return 'ext_usuk' if 'usuk' in p.name else 'ext_' + p.stem.replace('artists_', '')


def extra_artists(argv, core):
    files = [argv[i + 1] for i, x in enumerate(argv) if x == '--extra-artists' and i + 1 < len(argv)]
    have = {a['qid'] for a in core}
    out = []
    for f in files:
        name = set_name(f)
        for a in json.load(open(f, encoding='utf-8')):
            if a['qid'] in have:
                continue
            have.add(a['qid'])
            out.append({**a, name: True, 'bo': name})
    if files:
        print('extra artists', len(out), 'from', files)
    return out


def only_listed(pages, arts):
    ids = {a['qid'] for a in arts}
    return {q: v for q, v in pages.items() if q in ids}


def mark(ents, keep):
    for a in keep:
        if a.get('bo') and a['qid'] in ents:
            ents[a['qid']][a['bo']] = True
