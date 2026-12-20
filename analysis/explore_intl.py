"""'Điều thú vị trong mạng' (/api/kham_pha) for the international graph → app/data/kham_pha_intl.json.

Same keys as analysis/explore.py (VN) so the page renders unchanged; the card titles / sentences that name VN-only relations are
rewritten for APP_DOMAIN=intl by the phrase table app/domain.THAY. Read from the live Neo4j graph + app/data/thuoc_tinh.json, so it is
rerun unchanged after every reload:
  trung_tam : closeness centre of the largest person/group component (relations between people / groups);
  the_he    : one-step pairs (writer / producer → artist, work named on the edge) with the largest birth-year gap;
  du_doan   : link prediction check (Adamic–Adar): hide moc% of the person–person edges at random, rank the non-edges, precision@K;
  thay_tro  : influence tree – who influenced the most artists directly (hoc_tro) and over all generations (hau_due);
  gia_dinh  : largest family clusters (NGUOI_THAN);  cau_noi : articulation points;  giai : producers working for the most artists.
Run:  python3 analysis/explore_intl.py
"""
import collections as C
import json
import math
import random
import re
import sys
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from common import neo4j_driver  # noqa: E402

OUT = ROOT / 'app' / 'data' / 'kham_pha_intl.json'
P = ('NGUOI', 'NHOM_NHAC')
P2P = ('SANG_TAC', 'SAN_XUAT_CHO', 'THANH_VIEN', 'HOP_TAC', 'NGUOI_THAN', 'TRUYEN_CAM_HUNG', 'TACH_NHOM_SOLO')
VERB = {'SANG_TAC': 'viết bài cho', 'SAN_XUAT_CHO': 'sản xuất cho', 'THANH_VIEN': 'thành viên', 'HOP_TAC': 'hợp tác',
        'NGUOI_THAN': 'người thân', 'TRUYEN_CAM_HUNG': 'ảnh hưởng', 'TACH_NHOM_SOLO': 'tách nhóm'}


def main():
    d = neo4j_driver()
    with d.session() as s:
        N = {r['id']: r for r in (dict(x) for x in s.run('MATCH (n:Entity) RETURN n.node_id AS id, n.name AS name, n.type AS type'))}
        E = [dict(x) for x in s.run('MATCH (a:Entity)-[r]->(b:Entity) WHERE type(r) IN $t '
                                     'RETURN a.node_id AS src, b.node_id AS dst, type(r) AS rel, r.works AS works', t=list(P2P))]
    d.close()
    tt = json.loads((ROOT / 'app' / 'data' / 'thuoc_tinh.json').read_text(encoding='utf-8'))
    name = lambda i: re.sub(r'\s*\((?:band|singer|musician|rapper|group|producer|American band|British band)\)$', '', N[i]['name'])
    node = lambda i: {'id': i, 'ten': name(i)}
    year = lambda s: (lambda m: int(m.group(0)) if m else None)(re.search(r'\b(1[89]\d\d|20[0-2]\d)\b', s or ''))
    sinh = {k: year(v.get('ngay_sinh')) for k, v in tt.items()}
    E = [e for e in E if e['src'] in N and e['dst'] in N and N[e['src']]['type'] in P and N[e['dst']]['type'] in P and e['src'] != e['dst']]
    out = {'phien_ban': 'intl', 'linh_vuc': 'intl'}

    G = nx.Graph((e['src'], e['dst']) for e in E)
    L = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    cl = nx.closeness_centrality(L)
    top = sorted(cl, key=lambda x: -cl[x])[:6]
    dist = nx.single_source_shortest_path_length(L, top[0])
    pb = C.Counter(dist.values())
    tot = L.number_of_nodes()
    out['trung_tam'] = {'so_nguoi': tot, 'top': [{**node(x), 'tb_buoc': round(1 / cl[x], 2)} for x in top],
                        'phan_bo': {str(k): pb[k] for k in sorted(pb)},
                        'trong_3': round(100 * sum(v for k, v in pb.items() if k <= 3) / tot, 1),
                        'trong_4': round(100 * sum(v for k, v in pb.items() if k <= 4) / tot, 1)}

    xt = []
    for e in E:
        a, b = e['src'], e['dst']
        if e['rel'] in ('SANG_TAC', 'SAN_XUAT_CHO') and e.get('works') and sinh.get(a) and sinh.get(b):
            xt.append((abs(sinh[a] - sinh[b]), a, b, e['rel'], e['works'][0]))
    xt.sort(key=lambda t: -t[0])
    seen, the_he = set(), []
    for gap, a, b, r, w in xt:
        if a in seen or b in seen:
            continue
        seen |= {a, b}
        old, young = (a, b) if sinh[a] < sinh[b] else (b, a)
        the_he.append({'gia': {**node(old), 'sinh': sinh[old]}, 'tre': {**node(young), 'sinh': sinh[young]}, 'cach': gap, 'rel': r,
                       'bai': f'{name(a)} {VERB[r]} {name(b)}: {w}'[:80]})
        if len(the_he) >= 6:
            break
    out['the_he'] = the_he

    # link prediction on a random holdout (the intl edges carry almost no dates, so a time split is not possible)
    rnd = random.Random(17)
    pairs = sorted({tuple(sorted((e['src'], e['dst']))) for e in E if e['rel'] != 'TRUYEN_CAM_HUNG'})
    rel_of = {tuple(sorted((e['src'], e['dst']))): e['rel'] for e in E}
    dd = []
    for moc in (10, 20):
        hide = set(rnd.sample(pairs, len(pairs) * moc // 100))
        H = nx.Graph([p for p in pairs if p not in hide])
        sc = C.Counter()
        for z in H:
            nb = list(H[z])
            w = 1 / math.log(len(nb)) if len(nb) > 1 else 0
            for i in range(len(nb)):
                for j in range(i + 1, len(nb)):
                    if not H.has_edge(nb[i], nb[j]):
                        sc[tuple(sorted((nb[i], nb[j])))] += w
        n = H.number_of_nodes()
        base = len(hide) / (n * (n - 1) / 2 - H.number_of_edges())
        rk = [k for k, _ in sc.most_common(100)]
        kq = {'moc': moc, 'so_nguoi': n, 'cap_moi_sau_moc': len(hide), 'ngau_nhien_pct': round(100 * base, 3)}
        for K in (20, 100):
            hit = sum(1 for k in rk[:K] if k in hide)
            kq[f'p_at_{K}'] = round(100 * hit / K, 1)
            kq[f'gap_{K}'] = round(hit / K / base, 1) if base else None
        kq['trung'] = [{'cap': [node(x) for x in k], 'nam': VERB[rel_of[k]]} for k in rk if k in hide][:8]
        dd.append(kq)
    out['du_doan'] = dd

    T = nx.DiGraph((e['dst'], e['src']) for e in E if e['rel'] == 'TRUYEN_CAM_HUNG')   # B → A: B influenced A
    tree = sorted(T, key=lambda x: (-T.out_degree(x), -len(nx.descendants(T, x))))[:6]
    out['thay_tro'] = {'cay': [{**node(x), 'hoc_tro': T.out_degree(x), 'hau_due': len(nx.descendants(T, x))} for x in tree]}

    F = nx.Graph((e['src'], e['dst']) for e in E if e['rel'] == 'NGUOI_THAN')
    out['gia_dinh'] = [[node(x) for x in sorted(c, key=lambda x: -G.degree(x))]
                       for c in sorted(nx.connected_components(F), key=len, reverse=True)[:4]]

    ap = []
    for x in nx.articulation_points(L):
        H = L.copy()
        H.remove_node(x)
        cs = sorted(nx.connected_components(H), key=len, reverse=True)
        left = [y for c in cs[1:] for y in c]
        ap.append((len(left), x, left))
    ap.sort(key=lambda t: -t[0])
    out['cau_noi'] = [{**node(x), 'roi': n, 'vi_du_roi': [name(y) for y in sorted(left, key=lambda y: -L.degree(y))[:4]]} for n, x, left in ap[:6]]

    sx = C.defaultdict(set)
    for e in E:
        if e['rel'] == 'SAN_XUAT_CHO':
            sx[e['src']].add(e['dst'])
    out['giai'] = [{**node(x), 'so_chuoi': len(v), 'vi_du': [name(y) for y in list(v)[:4]]} for x, v in sorted(sx.items(), key=lambda t: -len(t[1]))[:6]]

    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print('trung tâm:', [x['ten'] for x in out['trung_tam']['top']], '| ảnh hưởng:', [(x['ten'], x['hoc_tro']) for x in out['thay_tro']['cay']])
    print('đoán:', [{k: v for k, v in x.items() if k != 'trung'} for x in dd])
    print('producer:', [(x['ten'], x['so_chuoi']) for x in out['giai']], '| thế hệ:', [(x['gia']['ten'], x['tre']['ten'], x['cach']) for x in the_he])


if __name__ == '__main__':
    main()
