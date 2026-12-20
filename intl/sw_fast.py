"""Fast small-world measures (igraph engine) – same keys and definitions as analysis/sna_v17.small_world (the networkx engine, kept
unchanged and still reachable with eval_run.py / tach_gop_quan_he.py --sw-engine nx). Only the engine changes, not the method:

  LCC          largest connected component, taken with networkx exactly as sna_v17 (same node order → same grid_mix lattice)
  L            mean shortest-path length over ordered pairs of the LCC = Σ k·count(k) / Σ count(k) from igraph path_length_hist
               (exact integer sums, identical to nx.average_shortest_path_length)
  duong_kinh   largest k of that histogram = exact diameter. sna_v17 uses nx.approximation.diameter (2-sweep lower bound, random
               start) when n > 4000; the exact value is ≥ that bound (see PHUONG_PHAP.md "Động cơ small world")
  C            mean local clustering, nodes of degree < 2 count 0 = igraph transitivity_local_undirected(mode='zero') mean
               (= nx.average_clustering)
  transitivity igraph transitivity_undirected (= nx.transitivity: 3·triangles / connected triples)
  dist         distance histogram over ORDERED pairs (as nx.all_pairs_shortest_path_length) → ty_le_cap_le_6_buoc
  ER baseline  G(n, m) with the LCC's n, m (igraph Erdos_Renyi(n, m=m)), its LCC; L, C; seeds 0..rep-1
  degree-pres. copy of the LCC rewired by igraph rewire(n=10·m trials, 'simple'): double-edge swaps that keep every degree and keep
               the graph simple (no loop / multi-edge) – the same move set as nx.double_edge_swap(nswap=3m); its LCC; L, C
  grid_mix     sna_v17.grid_mix ported line by line (deterministic ring-lattice construction from the shuffled LCC nodes, seeds
               100..102); identical edge set, C computed in igraph
  σ, σ_giữ_bậc, ω, ω_lưới_vòng, C_lưới_vòng, ln n – same formulas as sna_v17.

Random baselines use igraph's RNG (Python random.Random(seed) per replicate), so they are not the same draws as networkx; they agree
within the networkx seed spread (validation in PHUONG_PHAP.md). Replicates and lattices run in up to `workers` processes (default 4);
the result does not depend on the number of workers.
"""
import collections
import math
import multiprocessing as mp
import random
import statistics as st

import networkx as nx

LAT_REP = 3


def _ig(n, edges):
    import igraph as ig
    return ig.Graph(n=n, edges=edges, directed=False)


def _hist(g):
    """{k: ordered-pair count} for k ≥ 1 over reachable pairs (as nx all_pairs_shortest_path_length)"""
    d = collections.Counter()
    for a, _, c in g.path_length_hist(directed=False).bins():
        if c:
            d[int(a)] += 2 * int(c)
    return d


def _L(d):
    return sum(k * c for k, c in d.items()) / sum(d.values())


def _C(g):
    v = g.transitivity_local_undirected(mode='zero')
    return math.fsum(v) / len(v) if v else 0.0


def _rep(args):
    """one random replicate: (seed, n, m, lcc edges) → (L_ER, C_ER, L_deg, C_deg)"""
    import igraph as ig
    seed, n, m, edges = args
    ig.set_random_number_generator(random.Random(seed))
    R = ig.Graph.Erdos_Renyi(n=n, m=m).connected_components().giant()
    Dg = _ig(n, edges)
    deg0 = Dg.degree()
    Dg.rewire(n=10 * m, allowed_edge_types='simple')
    assert Dg.degree() == deg0 and Dg.is_simple() and Dg.ecount() == m, 'rewire must preserve degrees and simplicity'
    Dl = Dg.connected_components().giant()
    return _L(_hist(R)), _C(R), _L(_hist(Dl)), _C(Dl)


def grid_mix_edges(nodes, deg, seed):
    """sna_v17.grid_mix, same construction: shuffle the nodes with Random(seed), then for d = 1, 2, … ≤ n//2 link i to i+d (mod n)
    while both still have unused degree. Only nodes with unused degree are visited (others do nothing in the original loop), in the
    same increasing order, so the edge set is identical."""
    rng = random.Random(seed)
    nodes = list(nodes); rng.shuffle(nodes); n = len(nodes)
    child = [deg[v] for v in nodes]
    E = set()
    active = [i for i in range(n) if child[i] > 0]
    d = 1
    while d <= n // 2 and active:
        for i in active:
            if child[i] <= 0:
                continue
            j = (i + d) % n
            if child[j] > 0:
                e = (i, j) if i < j else (j, i)
                if e not in E:
                    E.add(e); child[i] -= 1; child[j] -= 1
        active = [i for i in active if child[i] > 0]
        d += 1
    return n, sorted(E)


def _lat(args):
    nodes, deg, seed = args
    n, E = grid_mix_edges(nodes, deg, seed)
    return _C(_ig(n, E))


def small_world_fast(G, name, rep=5, workers=4, seed0=0):
    """same return value as analysis/sna_v17.small_world(G, name, rep): (row dict, distance Counter over ordered pairs). Replicate
    seeds seed0 .. seed0+rep-1 (0.. as sna_v17); another seed0 is only for the seed-spread check."""
    lcc = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    nodes = list(lcc.nodes())
    idx = {v: i for i, v in enumerate(nodes)}
    edges = [(idx[a], idx[b]) for a, b in lcc.edges()]
    n, m = len(nodes), len(edges)
    deg = dict(lcc.degree())
    jobs_r = [(seed0 + i, n, m, edges) for i in range(rep)]
    jobs_l = [(nodes, deg, 100 + i) for i in range(LAT_REP)]
    w = max(1, min(workers, rep + LAT_REP))
    if w > 1:
        with mp.get_context('fork').Pool(w) as pool:
            ar = pool.map_async(_rep, jobs_r)
            al = pool.map_async(_lat, jobs_l)
            g = _ig(n, edges)
            dist = _hist(g)
            Cc, T = _C(g), g.transitivity_undirected()
            reps, Cl = ar.get(), al.get()
    else:
        g = _ig(n, edges)
        dist = _hist(g)
        Cc, T = _C(g), g.transitivity_undirected()
        reps, Cl = [_rep(j) for j in jobs_r], [_lat(j) for j in jobs_l]
    L = _L(dist)
    diam = max(dist)
    Lr, Cr, Ld, Cd = (list(x) for x in zip(*reps))
    good = sum(dist.values())
    lr, cr = st.mean(Lr), st.mean(Cr)
    sigma = (Cc / cr) / (L / lr)
    sigma_d = (Cc / st.mean(Cd)) / (L / st.mean(Ld))
    cl = st.mean(Cl)
    k_tb = 2 * m / n
    cl_loop = 3 * (k_tb - 2) / (4 * (k_tb - 1)) if k_tb > 2 else 0.0
    omega = st.mean(Ld) / L - Cc / cl
    omega_loop = st.mean(Ld) / L - Cc / cl_loop if cl_loop else None
    return {"graph": name, "node_tplt_lon": n, "canh_tplt_lon": m, "ty_le_tplt_lon": round(100 * n / G.number_of_nodes(), 1),
            "bac_tb": round(2 * m / n, 2), "L": round(L, 3), "duong_kinh": diam, "C": round(Cc, 4), "transitivity": round(T, 4),
            "L_ngau_nhien_ER": round(lr, 3), "C_ngau_nhien_ER": round(cr, 4), "L_giu_bac": round(st.mean(Ld), 3), "C_giu_bac": round(st.mean(Cd), 4),
            "sigma": round(sigma, 2), "sigma_giu_bac": round(sigma_d, 2), "C_luoi": round(cl, 4), "C_luoi_vong": round(cl_loop, 4),
            "omega": round(omega, 3), "omega_luoi_vong": round(omega_loop, 3) if omega_loop is not None else None, "ln_n": round(math.log(n), 3),
            "ty_le_cap_le_6_buoc": round(100 * sum(v for k, v in dist.items() if k <= 6) / good, 1)}, dist


def get_small_world(engine='igraph', workers=4):
    """engine 'igraph' → small_world_fast; 'nx' → the original analysis/sna_v17.small_world (via eval_run.load_small_world)"""
    if engine == 'nx':
        from eval_run import load_small_world
        return load_small_world()
    return lambda G, name, rep=5: small_world_fast(G, name, rep=rep, workers=workers)
