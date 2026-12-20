import csv
import json
import sys
import random
import statistics as st
import collections as C
import networkx as nx
from networkx.algorithms import community as nxc

V = sys.argv[1] if len(sys.argv) > 1 else "v18"
D = f"data/clean/{V}"; O = f"reports/{V}/"
N = {r["node_id"]: r for r in csv.DictReader(open(f"{D}/nodes_{V}.csv"))}
E = [e for e in (json.loads(l) for l in open(f"{D}/edges_{V}.jsonl")) if (e.get("attrs") or {}).get("trang_thai_duyet", "chap_nhan") == "chap_nhan" and (e.get("attrs") or {}).get("chap_nhan", True) is not False]
P2P = {"SANG_TAC", "SONG_CA", "HOP_CA", "THANH_VIEN", "THAY_TRO", "HOP_TAC", "NGUOI_THAN"}
PEOPLE = {"NGUOI", "NHOM_NHAC"}
random.seed(42)
LAT_REP = 3


def build(kind):
    G = nx.Graph()
    for e in E:
        s, d = e["src"], e["dst"]
        if s == d:
            continue
        a = e.get("attrs") or {}
        if kind != "toan_graph":
            if e["rel"] not in P2P or N[s]["type"] not in PEOPLE or N[d]["type"] not in PEOPLE:
                continue
            if kind == "nguoi_k3" and e["rel"] in ("SONG_CA", "HOP_CA") and (a.get("so_nguoi") or 2) >= 4:
                continue
        w = float(a.get("trong_so", 1.0) or 0.0) if e["rel"] in ("SONG_CA", "HOP_CA") else 1.0
        if G.has_edge(s, d):
            G[s][d]["weight"] += w
            G[s][d]["rels"].add(e["rel"])
        else:
            G.add_edge(s, d, weight=w, rels={e["rel"]})
    return G


def grid_mix(G, seed=0, **_):
    rng = random.Random(seed)
    nodes = list(G.nodes()); rng.shuffle(nodes); n = len(nodes)
    child = {v: G.degree(v) for v in nodes}
    H = nx.Graph(); H.add_nodes_from(nodes)
    d = 1
    while d <= n // 2 and any(child.values()):
        for i in range(n):
            u, v = nodes[i], nodes[(i + d) % n]
            if child[u] > 0 and child[v] > 0 and not H.has_edge(u, v):
                H.add_edge(u, v); child[u] -= 1; child[v] -= 1
        d += 1
    H.graph["ty_le_bac_giu"] = 1 - sum(child.values()) / max(1, 2 * G.number_of_edges())
    return H


def small_world(G, name, rep=5):
    lcc = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    n, m = lcc.number_of_nodes(), lcc.number_of_edges()
    L = nx.average_shortest_path_length(lcc)
    Cc = nx.average_clustering(lcc)
    T = nx.transitivity(lcc)
    diam = nx.diameter(lcc) if n <= 4000 else nx.approximation.diameter(lcc)
    dist = C.Counter()
    for s, dd in nx.all_pairs_shortest_path_length(lcc):
        for _, k in dd.items():
            if k:
                dist[k] += 1
    good = sum(dist.values())
    Lr, Cr, Ld, Cd = [], [], [], []
    for i in range(rep):
        R = nx.gnm_random_graph(n, m, seed=i)
        R = R.subgraph(max(nx.connected_components(R), key=len)).copy()
        Lr.append(nx.average_shortest_path_length(R)); Cr.append(nx.average_clustering(R))
        Dg = nx.Graph(lcc)
        nx.double_edge_swap(Dg, nswap=m * 3, max_tries=m * 30, seed=i)
        Dl = Dg.subgraph(max(nx.connected_components(Dg), key=len)).copy()
        Ld.append(nx.average_shortest_path_length(Dl)); Cd.append(nx.average_clustering(Dl))
    lr, cr = st.mean(Lr), st.mean(Cr)
    sigma = (Cc / cr) / (L / lr)
    sigma_d = (Cc / st.mean(Cd)) / (L / st.mean(Ld))
    Cl = []
    for i in range(LAT_REP):
        Is = grid_mix(lcc, seed=100 + i)
        Cl.append(nx.average_clustering(Is))
    cl = st.mean(Cl)
    k_tb = 2 * m / n
    cl_loop = 3 * (k_tb - 2) / (4 * (k_tb - 1)) if k_tb > 2 else 0.0
    omega = st.mean(Ld) / L - Cc / cl
    omega_loop = st.mean(Ld) / L - Cc / cl_loop if cl_loop else None
    return {"graph": name, "node_tplt_lon": n, "canh_tplt_lon": m, "ty_le_tplt_lon": round(100 * n / G.number_of_nodes(), 1),
            "bac_tb": round(2 * m / n, 2), "L": round(L, 3), "duong_kinh": diam, "C": round(Cc, 4), "transitivity": round(T, 4),
            "L_ngau_nhien_ER": round(lr, 3), "C_ngau_nhien_ER": round(cr, 4), "L_giu_bac": round(st.mean(Ld), 3), "C_giu_bac": round(st.mean(Cd), 4),
            "sigma": round(sigma, 2), "sigma_giu_bac": round(sigma_d, 2), "C_luoi": round(cl, 4), "C_luoi_vong": round(cl_loop, 4),
            "omega": round(omega, 3), "omega_luoi_vong": round(omega_loop, 3) if omega_loop is not None else None, "ln_n": round(__import__("math").log(n), 3),
            "ty_le_cap_le_6_buoc": round(100 * sum(v for k, v in dist.items() if k <= 6) / good, 1)}, dist


def main():
    rows, dists = [], {}
    graphs = {k: build(k) for k in ("toan_graph", "nguoi", "nguoi_k3")}
    for k, G in graphs.items():
        r, dist = small_world(G, k)
        rows.append(r); dists[k] = dist
        print(r, flush=True)
    w = lambda fn, h, R: csv.writer(open(O + fn, "w", newline="")).writerows([h] + R)
    w("sna_the_gioi_nho.csv", list(rows[0].keys()), [list(r.values()) for r in rows])
    mx = max(max(d) for d in dists.values())
    w("sna_khoang_cach.csv", ["so_buoc"] + list(dists), [[k] + [dists[g].get(k, 0) for g in dists] for k in range(1, mx + 1)])

    G = graphs["nguoi"]
    pr = nx.pagerank(G, weight="weight", alpha=0.85)
    Dg = nx.DiGraph()
    for e in E:
        if e["rel"] in ("SANG_TAC", "THAY_TRO") and N[e["src"]]["type"] in PEOPLE and N[e["dst"]]["type"] in PEOPLE:
            Dg.add_edge(e["dst"], e["src"])
    prd = nx.pagerank(Dg, alpha=0.85) if Dg.number_of_nodes() else {}
    btw = nx.betweenness_centrality(G, k=min(800, G.number_of_nodes()), seed=42, normalized=True)
    deg = dict(G.degree())
    top = sorted(pr, key=lambda x: -pr[x])[:50]
    w("sna_pagerank.csv", ["hang", "node_id", "ten", "loai", "nghe", "pagerank", "pagerank_anh_huong", "bac", "betweenness"],
      [[i + 1, k, N[k]["name"], N[k]["type"], N[k]["subtypes"], round(pr[k] * 1000, 3), round(prd.get(k, 0) * 1000, 3), deg[k], round(btw[k], 4)] for i, k in enumerate(top)])
    topd = sorted(prd, key=lambda x: -prd[x])[:30]
    w("sna_pagerank_anh_huong.csv", ["hang", "node_id", "ten", "nghe", "pagerank_anh_huong", "so_nguoi_hat_bai_hoac_hoc_tro"],
      [[i + 1, k, N[k]["name"], N[k]["subtypes"], round(prd[k] * 1000, 3), Dg.in_degree(k)] for i, k in enumerate(topd)])
    import numpy as np
    ks = list(G.nodes())
    rk = lambda d: {k: i for i, k in enumerate(sorted(ks, key=lambda x: -d.get(x, 0)))}
    a, b = rk(pr), rk(deg)
    rho = 1 - 6 * sum((a[k] - b[k]) ** 2 for k in ks) / (len(ks) * (len(ks) ** 2 - 1))

    comms = nxc.louvain_communities(G, weight="weight", seed=42, resolution=1.0)
    comms = sorted(comms, key=len, reverse=True)
    Q = nxc.modularity(G, comms, weight="weight")
    core = nx.core_number(G)
    kmax = max(core.values())
    inner = [k for k, c in core.items() if c == kmax]
    cr = []
    for i, cm in enumerate(comms[:15]):
        sub = G.subgraph(cm)
        cc = nx.core_number(sub)
        km = max(cc.values()) if cc else 0
        sing = sorted([k for k, c in cc.items() if c == km], key=lambda x: -pr[x])
        sub_pr = sorted(cm, key=lambda x: -pr[x])[:5]
        subt = C.Counter(t for k in cm for t in N[k]["subtypes"].split("|") if t)
        cr.append([i + 1, len(cm), sub.number_of_edges(), round(nx.density(sub), 4), km, len(sing), "; ".join(N[k]["name"] for k in sing[:8]),
                   "; ".join(N[k]["name"] for k in sub_pr), ", ".join(f"{t} {c}" for t, c in subt.most_common(3))])
    w("sna_cong_dong.csv", ["cong_dong", "so_node", "so_canh_trong", "mat_do", "k_core_trong_cum", "so_node_hat_nhan", "hat_nhan_tieu_bieu", "pagerank_cao_nhat", "nghe_chu_yeu"], cr)
    kd = C.Counter(core.values())
    w("sna_k_core.csv", ["k", "so_node_co_core_bang_k", "so_node_core_ge_k"], [[k, kd[k], sum(v for kk, v in kd.items() if kk >= k)] for k in sorted(kd)])
    rc = nx.rich_club_coefficient(G, normalized=False)
    w("sna_hat_nhan_toan_mang.csv", ["hang", "ten", "nghe", "bac", "pagerank", "cong_dong"],
      [[i + 1, N[k]["name"], N[k]["subtypes"], deg[k], round(pr[k] * 1000, 3), next(j + 1 for j, cm in enumerate(comms) if k in cm)] for i, k in enumerate(sorted(inner, key=lambda x: -pr[x]))])
    sw = {r["graph"]: r for r in rows}
    md = [f"# Phân tích mạng xã hội – {V}", "",
          "## 1. Thế giới nhỏ (thành phần liên thông lớn nhất, vô hướng)", "",
          "| Đồ thị | Node TPLT lớn | Cạnh | Bậc TB | L | Đường kính | C | L ngẫu nhiên (ER) | C ngẫu nhiên | L giữ bậc | C giữ bậc | σ (ER) | σ (giữ bậc) | C lưới hoá | ω | ln n | Cặp ≤ 6 bước |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['graph']} | {r['node_tplt_lon']} ({r['ty_le_tplt_lon']}%) | {r['canh_tplt_lon']} | {r['bac_tb']} | {r['L']} | {r['duong_kinh']} | {r['C']} | {r['L_ngau_nhien_ER']} | {r['C_ngau_nhien_ER']} | {r['L_giu_bac']} | {r['C_giu_bac']} | {r['sigma']} | {r['sigma_giu_bac']} | {r['C_luoi']} | {r['omega']} | {r['ln_n']} | {r['ty_le_cap_le_6_buoc']}% |")
    md += ["", "σ = (C/C_ngẫu nhiên)/(L/L_ngẫu nhiên) (Humphries & Gurney 2008); σ > 1 và L ≈ ln n là dấu hiệu thế giới nhỏ (Watts & Strogatz 1998). "
           "ω = L_ngẫu nhiên giữ bậc / L − C / C_lưới hoá (Telesford et al. 2011): ω ≈ 0 thế giới nhỏ, → −1 giống lưới, → +1 giống ngẫu nhiên.",
           "nguoi_k3: bỏ SONG_CA chỉ từ tiết mục ≥ 4 người để kiểm tra clustering không phải do chiếu clique (Latapy 2008).", "",
           "## 2. Xếp hạng PageRank (lớp người, trọng số)", "", f"Tương quan hạng Spearman giữa PageRank và bậc: {rho:.3f}.", "",
           "| Hạng | Tên | Nghề | PageRank (‰) | PR ảnh hưởng (‰) | Bậc | Betweenness |", "|---|---|---|---|---|---|---|"]
    for i, k in enumerate(top[:20]):
        md.append(f"| {i+1} | {N[k]['name']} | {N[k]['subtypes']} | {pr[k]*1000:.2f} | {prd.get(k,0)*1000:.2f} | {deg[k]} | {btw[k]:.4f} |")
    md += ["", "PR ảnh hưởng: PageRank có hướng trên đồ thị người hát → nhạc sĩ (SANG_TAC) và trò → thầy (THAY_TRO).", "",
           f"## 3. Cộng đồng và hạt nhân", "", f"Louvain có trọng số (seed 42): {len(comms)} cộng đồng, Q = {Q:.3f}. Hạt nhân toàn mạng: k-core lớn nhất k = {kmax}, {len(inner)} node.", "",
           "| # | Node | Cạnh trong | Mật độ | k-core | Hạt nhân (k-core trong cụm) | PageRank cao nhất | Nghề chủ yếu |", "|---|---|---|---|---|---|---|---|"]
    for r in cr:
        md.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[6]} | {r[7]} | {r[8]} |")
    md += ["", "Rich-club (chưa chuẩn hoá) tại bậc 10/20/40: " + ", ".join(f"{k}: {rc.get(k, 0):.3f}" for k in (10, 20, 40))]
    open(O + "sna.md", "w").write("\n".join(md) + "\n")
    print("Q", round(Q, 3), "kmax", kmax, len(inner), "rho", round(rho, 3))


if __name__ == "__main__":
    main()
