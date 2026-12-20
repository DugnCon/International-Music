import json
import sys
import os
import collections as C
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'analysis'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'src'))
os.chdir(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..'))
FROM_JSON = '--tu-json' in sys.argv
sys.argv = [sys.argv[0], next((a for a in sys.argv[1:] if not a.startswith('--')), 'v23')]
import sna_v17 as S
import networkx as nx
from networkx.algorithms import community as nxc
from common import neo4j_driver
V = S.V
N, E = (S.N, S.E)

def main():
    G = S.build('nguoi')
    pr = nx.pagerank(G, weight='weight', alpha=0.85)
    Dg = nx.DiGraph()
    # influence graph: an edge points from the follower to the one credited. SNA_ANH_HUONG_NGUOC = relations whose source is credited
    # (writer → singer, teacher → student; default SANG_TAC,THAY_TRO); SNA_ANH_HUONG_XUOI = relations whose target is credited
    # (international graph: TRUYEN_CAM_HUNG = a inspired by b). Both comma-separated env lists.
    nguoc = set(os.environ.get('SNA_ANH_HUONG_NGUOC', 'SANG_TAC,THAY_TRO').split(',')) - {''}
    xuoi = set(os.environ.get('SNA_ANH_HUONG_XUOI', '').split(',')) - {''}
    for e in E:
        if e['rel'] in nguoc | xuoi and N[e['src']]['type'] in S.PEOPLE and (N[e['dst']]['type'] in S.PEOPLE) and e['src'] != e['dst']:
            Dg.add_edge(*((e['dst'], e['src']) if e['rel'] in nguoc else (e['src'], e['dst'])))
    prd = nx.pagerank(Dg, alpha=0.85)
    btw = nx.betweenness_centrality(G, normalized=True)
    core = nx.core_number(G)
    kmax = max(core.values())
    from sklearn.metrics import adjusted_rand_score
    runs = []
    for sd in [42] + list(range(20)):
        cs = nxc.louvain_communities(G, weight='weight', seed=sd, resolution=1.0)
        runs.append((nxc.modularity(G, cs, weight='weight'), sd, cs))
    Qbest, seed_best, best = runs[0]
    comms = sorted(best, key=len, reverse=True)
    Q = Qbest
    nodes_ = list(G.nodes())
    lab = lambda cs: [next((i for i, c in enumerate(cs) if n in c)) for n in nodes_]
    lb = lab(comms)
    aris = [adjusted_rand_score(lb, lab(cs)) for q_, sd, cs in runs if sd != seed_best]
    STABLE = {'seed_chon': seed_best, 'Q': round(Q, 4), 'Q_min': round(min((r[0] for r in runs)), 4), 'Q_max': round(max((r[0] for r in runs)), 4), 'seed_Q_cao_nhat': max(runs, key=lambda r: r[0])[1], 'ARI_tb': round(sum(aris) / len(aris), 3), 'ARI_min': round(min(aris), 3), 'so_seed': len(runs)}
    print('Louvain:', STABLE)
    genre = C.defaultdict(C.Counter)
    for e in E:
        if e['rel'] == 'THUOC_DONG_NHAC':
            genre[e['src']][N[e['dst']]['name']] += 1
    gall = C.Counter()
    for k in G.nodes():
        gall.update(genre[k])
    cinfo = []
    cid = {}
    core_cluster = {}
    for i, cm in enumerate(comms):
        g = C.Counter()
        for k in cm:
            g.update(genre[k])
        top = sorted(cm, key=lambda x: -pr[x])[:3]
        sub = G.subgraph(cm)
        cc = nx.core_number(sub) if sub.number_of_edges() else {k: 0 for k in cm}
        km = max(cc.values()) if cc else 0
        sing = sorted([k for k, c in cc.items() if c == km], key=lambda x: -pr[x])
        core_cluster.update(cc)
        special = sorted(((c / gall[x] ** 0.5, c, x) for x, c in g.items() if c >= max(3, 0.1 * len(cm))), reverse=True)
        special = [(a, x) for a, _, x in special]
        name_val = (special[0][1] if special else g.most_common(1)[0][0] if g else 'khác') + ' – ' + ', '.join((N[k]['name'] for k in top[:2]))
        cinfo.append({'id': i + 1, 'ten': name_val, 'so_node': len(cm), 'so_canh': sub.number_of_edges(), 'mat_do': round(nx.density(sub), 4), 'dong_nhac': [x for x, _ in g.most_common(3)], 'pagerank_cao': [k for k in top], 'hat_nhan': sing, 'so_hat_nhan': len(sing), 'k_core_cum': km})
        for k in cm:
            cid[k] = i + 1
    rank = {k: i + 1 for i, k in enumerate(sorted(pr, key=lambda x: -pr[x]))}
    lcc = G.subgraph(max(nx.connected_components(G), key=len))
    clo = nx.closeness_centrality(lcc)
    clu = nx.clustering(G)
    try:
        eig = nx.eigenvector_centrality_numpy(G, weight='weight')
        mx = max((abs(v) for v in eig.values())) or 1
        eig = {k: abs(v) / mx for k, v in eig.items()}
    except Exception:
        eig = {k: 0.0 for k in G}
    H = nx.Graph()
    for u, v, x in G.edges(data=True):
        H.add_edge(u, v, weight=x['weight'] / (G.degree(u) * G.degree(v)) ** 0.5)
    prh = nx.pagerank(H, weight='weight', alpha=0.85)
    rank_h = {k: i + 1 for i, k in enumerate(sorted(prh, key=lambda x: -prh[x]))}
    rank_cd = {}
    for c in cinfo:
        mem = [k for k in G if cid[k] == c['id']]
        for i, k in enumerate(sorted(mem, key=lambda x: -pr[x])):
            rank_cd[k] = i + 1
    k_in = {k: sum((1 for x in G[k] if cid[x] == cid[k])) for k in G}
    tk = C.defaultdict(list)
    for k in G:
        tk[cid[k]].append(k_in[k])
    power = {c: sum(v) / len(v) for c, v in tk.items()}
    sd = {c: (sum(((x - power[c]) ** 2 for x in v)) / len(v)) ** 0.5 for c, v in tk.items()}
    z = {k: (k_in[k] - power[cid[k]]) / sd[cid[k]] if sd[cid[k]] else 0.0 for k in G}
    Pp = {}
    for k in G:
        condition = G.degree(k)
        cc_ = C.Counter((cid[x] for x in G[k]))
        Pp[k] = 1 - sum(((v / condition) ** 2 for v in cc_.values())) if condition else 0.0

    def role(k):
        if z[k] >= 2.5:
            return 'hub kết nối' if Pp[k] >= 0.3 else 'hub nội cụm'
        if Pp[k] >= 0.62:
            return 'nút kết nối'
        return 'ngoại vi' if Pp[k] < 0.05 else 'thành viên nội cụm'
    import math as _m
    ks = list(G.nodes())
    feat = {k: [_m.log1p(G.degree(k)), _m.log1p(pr[k] * 10000.0), _m.log1p(btw[k] * 1000.0), clo.get(k, 0), clu[k], z[k], Pp[k]] for k in ks}
    dims = len(next(iter(feat.values())))
    exp_f = [sum((feat[k][i] for k in ks)) / len(ks) for i in range(dims)]
    sd_f = [(sum(((feat[k][i] - exp_f[i]) ** 2 for k in ks)) / len(ks)) ** 0.5 or 1 for i in range(dims)]
    vec = {k: [(feat[k][i] - exp_f[i]) / sd_f[i] for i in range(dims)] for k in ks}
    nrm = {k: sum((x * x for x in v)) ** 0.5 or 1 for k, v in vec.items()}
    similar = {}
    for a_ in ks:
        sc = []
        for b_ in ks:
            if b_ == a_ or G.has_edge(a_, b_):
                continue
            cs_ = sum((x * y for x, y in zip(vec[a_], vec[b_]))) / (nrm[a_] * nrm[b_])
            sc.append((cs_ + (0.15 if cid[a_] == cid[b_] else 0), b_))
        similar[a_] = [b_ for _, b_ in sorted(sc, reverse=True)[:8]]
    nodes = {}
    for k in G.nodes():
        nodes[k] = {'pagerank': round(pr[k] * 1000, 4), 'pagerank_hang': rank[k], 'pagerank_anh_huong': round(prd.get(k, 0) * 1000, 4), 'betweenness': round(btw[k], 5), 'bac_nguoi': G.degree(k), 'bac_trong_so': round(G.degree(k, weight='weight'), 3), 'core': core[k], 'cong_dong': cid[k], 'hat_nhan': core[k] == kmax, 'core_cum': core_cluster.get(k, 0), 'hat_nhan_cum': core_cluster.get(k, 0) == next((c['k_core_cum'] for c in cinfo if c['id'] == cid[k])) and core_cluster.get(k, 0) >= 2, 'closeness': round(clo.get(k, 0), 4), 'phan_cum': round(clu[k], 4), 'eigenvector': round(eig.get(k, 0), 5), 'pagerank_phat_hub': round(prh[k] * 1000, 4), 'hang_phat_hub': rank_h[k], 'hang_cong_dong': rank_cd[k], 'z_noi_cum': round(z[k], 3), 'he_so_tham_gia': round(Pp[k], 3), 'vai_tro_mang': role(k)}
    sw = list(__import__('csv').DictReader(open(f'reports/{V}/sna_the_gioi_nho.csv')))
    out = {'phien_ban': V, 'so_nguoi_co_canh': G.number_of_nodes(), 'Q': round(Q, 4), 'k_max': kmax, 'so_hat_nhan': sum((1 for v in nodes.values() if v['hat_nhan'])), 'the_gioi_nho': sw, 'cong_dong': cinfo, 'node': nodes, 'on_dinh_louvain': STABLE, 'tuong_tu': similar, 'vai_tro_dem': dict(C.Counter((v['vai_tro_mang'] for v in nodes.values())))}
    os.makedirs('app/data', exist_ok=True)
    json.dump(out, open('app/data/sna.json', 'w'), ensure_ascii=False)
    write_neo4j(nodes, cinfo, Q)

def write_neo4j(nodes, cinfo, Q):
    d = neo4j_driver()
    with d.session() as s:
        rows = [{'id': k, **v} for k, v in nodes.items()]
        for i in range(0, len(rows), 2000):
            s.run('UNWIND $rows AS r MATCH (n:Entity {node_id: r.id}) SET n.pagerank = r.pagerank, n.pagerank_hang = r.pagerank_hang, n.pagerank_anh_huong = r.pagerank_anh_huong, n.betweenness = r.betweenness, n.bac_nguoi = r.bac_nguoi, n.core = r.core, n.cong_dong = r.cong_dong, n.hat_nhan = r.hat_nhan, n.core_cum = r.core_cum, n.hat_nhan_cum = r.hat_nhan_cum, n.closeness = r.closeness, n.phan_cum = r.phan_cum, n.eigenvector = r.eigenvector, n.pagerank_phat_hub = r.pagerank_phat_hub, n.hang_cong_dong = r.hang_cong_dong, n.z_noi_cum = r.z_noi_cum, n.he_so_tham_gia = r.he_so_tham_gia, n.vai_tro_mang = r.vai_tro_mang', rows=rows[i:i + 2000]).consume()
        s.run('MATCH (c:CongDong) DETACH DELETE c').consume()
        s.run('UNWIND $cs AS c CREATE (:CongDong {id: c.id, ten: c.ten, so_node: c.so_node, mat_do: c.mat_do, dong_nhac: c.dong_nhac, version: $v})', cs=cinfo, v=V).consume()
        s.run('MATCH (n:Entity) WHERE n.cong_dong IS NOT NULL MATCH (c:CongDong {id: n.cong_dong}) MERGE (n)-[:THUOC_CONG_DONG]->(c)').consume()
        cnt = s.run('MATCH (:Entity)-[r:THUOC_CONG_DONG]->(:CongDong) RETURN count(r) AS c').single()['c']
    d.close()
    print('ghi', len(nodes), 'node;', len(cinfo), 'cộng đồng; Q', round(Q, 3), '; quan hệ THUOC_CONG_DONG', cnt)
    for c in cinfo[:8]:
        print(' ', c['id'], c['so_node'], c['ten'])
if __name__ == '__main__':
    if FROM_JSON:
        sj = json.load(open('app/data/sna.json'))
        write_neo4j(sj['node'], sj['cong_dong'], sj['Q'])
    else:
        main()
