"""Agreement of the two gold annotators on data/intl/gold/overlap_{dev,test}.json: edge-level P/R/F1 of one vs the other (exact
src, rel, dst; 'name:' compared case-insensitively) and sentence-level agreement (same edge set). Prints the disagreements.

Run: python3 intl/gold_agreement.py
"""
import json
from pathlib import Path

G = Path(__file__).resolve().parents[1] / 'data' / 'intl' / 'gold'
key = lambda e: (e['src'].lower(), e['rel'], e['dst'].lower())
a = {x['gid']: {key(e) for e in x['edges']} for x in json.load(open(G / 'overlap_dev.json'))}
b = {x['gid']: {key(e) for e in x['edges']} for x in json.load(open(G / 'overlap_test.json'))}
txt = {x['gid']: x['text'] for x in json.load(open(G / 'overlap_todo.json'))}
both = sum(len(a[g] & b[g]) for g in a); na = sum(map(len, a.values())); nb = sum(map(len, b.values()))
same = sum(a[g] == b[g] for g in a)
print(f'câu đồng ý {same}/{len(a)} | cạnh: dev {na}, test {nb}, chung {both} | F1 đồng thuận {2 * both / (na + nb):.3f}' if na + nb else 'không có cạnh')
for g in a:
    if a[g] != b[g]:
        print('-', txt[g][:160], '\n   chỉ dev:', sorted(a[g] - b[g]), '\n   chỉ test:', sorted(b[g] - a[g]))
