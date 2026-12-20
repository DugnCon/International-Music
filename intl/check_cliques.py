"""Clique check on the person–person projection (artists / groups) of a step-edges file: maximal clique sizes, the largest cliques
with the relations of their edges, clustering, max k-core. Used to decide star nodes / merges (as tiết mục ≥ 11 người in Nhạc Việt).

Run: python3 intl/check_cliques.py loc|raw
"""
import json,collections as C,networkx as nx,sys
B=sys.argv[1]
nodes={n['qid']:n for n in json.load(open(f'data/intl/{B}/step1_nodes.json'))}
E=[json.loads(l) for l in open(f'data/intl/{B}/step1_edges.jsonl')]
P={'ARTIST','GROUP'}
G=nx.Graph(); src=C.defaultdict(list)
for e in E:
  if nodes.get(e['src'],{}).get('type') in P and nodes.get(e['dst'],{}).get('type') in P:
    G.add_edge(e['src'],e['dst']); src[frozenset((e['src'],e['dst']))].append(e['rel'])
print('mạng người–người:', G.number_of_nodes(),'nút', G.number_of_edges(),'cạnh', '| theo loại', dict(C.Counter(r for v in src.values() for r in v)))
cl=list(nx.find_cliques(G)); sz=C.Counter(len(c) for c in cl)
print('phân bố cỡ clique cực đại:', dict(sorted(sz.items())))
big=sorted([c for c in cl if len(c)>=4], key=len, reverse=True)
print('clique >= 4:', len(big))
for c in big[:8]:
  rels=C.Counter(r for i in range(len(c)) for j in range(i+1,len(c)) for r in src[frozenset((c[i],c[j]))])
  print(' ', len(c), [nodes[x]['name'] for x in c][:8], dict(rels))
print('clustering TB:', round(nx.average_clustering(G),3), '| k-core max:', max(nx.core_number(G).values()))
