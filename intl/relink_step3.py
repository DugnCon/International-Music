"""Re-key step-3 evidence onto another corpus by (page, text) – never by bare sid (QA Review 2 – 2.3; release core_v1).

Every provenance item with page + text gets the line number (sid) of the same (page, text) in the target corpus (exact text, else the
normalised text of truy_nguyen.norm_txt); an item whose sentence is not in the target corpus keeps its text, gets sid None and
'sid_cu' = the old sid ('khong_co_trong_corpus_moi': true). Edges, relations, attrs are unchanged; nothing is dropped.

Run: python3 intl/relink_step3.py IN.jsonl CORPUS_DIR OUT.jsonl   (OUT must not exist)
"""
import collections
import json
import re
import sys
from pathlib import Path


def norm_txt(t):
    t = (t or '').replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', t.lower())).strip()


def main(inp, corpus, out):
    out = Path(out)
    if out.exists():
        sys.exit(f'{out} exists – never overwritten')
    exact, loose = {}, {}
    for i, l in enumerate(open(Path(corpus) / 'sentences.jsonl', encoding='utf-8')):
        s = json.loads(l)
        exact.setdefault((s['page'], s['text']), i)
        loose.setdefault((s['page'], norm_txt(s['text'])), i)
    n = collections.Counter()
    with open(out, 'w', encoding='utf-8') as fo:
        for l in open(inp, encoding='utf-8'):
            e = json.loads(l)
            for p in e.get('provenance') or []:
                if not (p.get('page') and p.get('text')):
                    n['khong_page_text'] += 1; continue
                j = exact.get((p['page'], p['text']))
                how = 'exact'
                if j is None:
                    j = loose.get((p['page'], norm_txt(p['text']))); how = 'norm'
                if j is None:
                    p['sid_cu'] = p.get('sid'); p['sid'] = None; p['khong_co_trong_corpus_moi'] = True
                    n['khong_thay'] += 1
                else:
                    n['doi_sid' if p.get('sid') != j else 'giu_sid'] += 1
                    n['khop_' + how] += 1
                    if p.get('sid') != j:
                        p['sid_cu'] = p.get('sid')
                    p['sid'] = j
            fo.write(json.dumps(e, ensure_ascii=False) + '\n')
    print(json.dumps({'in': str(inp), 'corpus': str(corpus), 'out': str(out), **n}, ensure_ascii=False))


if __name__ == '__main__':
    main(*sys.argv[1:4])
