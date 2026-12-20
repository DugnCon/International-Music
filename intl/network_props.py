"""Network-analysis properties for the international graph (rerunnable after every reload of the graph into Neo4j).

Reuses the Vietnamese-graph pipeline instead of re-implementing it:
  1. export the live graph (bolt from .env / NEO4J_URI) → data/clean/<V>/nodes_<V>.csv + edges_<V>.jsonl (format of sna_v17);
  2. analysis/sna_v17.py <V>      → reports/<V>/sna_the_gioi_nho.csv (small world σ / ω), person graph from SNA_P2P;
  3. app/analytics/sna_to_neo4j.py <V> → node props pagerank, pagerank_hang, pagerank_anh_huong, betweenness, bac_nguoi
     (degree), core, cong_dong (Louvain, best of 21 seeds), closeness, eigenvector, z_noi_cum, he_so_tham_gia, vai_tro_mang …
     + :CongDong nodes / THUOC_CONG_DONG edges + app/data/sna.json;
  4. app/data/vai_tro_nut.csv (columns read by server.ROLE_NAMES): birth / formation year and generation from
     app/data/thuoc_tinh.json (intl/app_attributes.py), genre families from THUOC_DONG_NHAC;
  5. app/analytics/community_report.py (template mode, no LLM) → app/data/bao_cao_cong_dong.json;
  6. app/offline/stats_report.py (STATS_BAN=<V>) → app/data/thong_ke.json.

Run (≈ a few minutes, CPU only):  APP_DOMAIN=intl python3 intl/network_props.py [--ban intl_app] [--skip-stats]
"""
import argparse
import collections as C
import csv
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from common import neo4j_driver, load_env  # noqa: E402

# person–person relations of the international graph (all of them: writing / producing for, membership, collaboration,
# kinship, influence, leaving a group to go solo)
P2P = 'SANG_TAC,SAN_XUAT_CHO,THANH_VIEN,HOP_TAC,NGUOI_THAN,TRUYEN_CAM_HUNG,TACH_NHOM_SOLO'
# influence PageRank: TRUYEN_CAM_HUNG a→b = a inspired by b (b credited); SANG_TAC a→b = a wrote for b (a credited)
ANH_HUONG_XUOI, ANH_HUONG_NGUOC = 'TRUYEN_CAM_HUNG', 'SANG_TAC'
THE_HE = [(0, 1944, 'trước 1945'), (1945, 1959, '1945–1959'), (1960, 1974, '1960–1974'), (1975, 1989, '1975–1989'), (1990, 2100, 'từ 1990')]


def export(V):
    d = neo4j_driver()
    out = ROOT / 'data' / 'clean' / V
    out.mkdir(parents=True, exist_ok=True)
    with d.session() as s:
        nodes = [dict(r) for r in s.run('MATCH (n:Entity) RETURN n.node_id AS node_id, n.name AS name, n.type AS type, '
                                        "coalesce(n.subtypes, []) AS subtypes")]
        edges = [dict(r) for r in s.run("MATCH (a:Entity)-[r]->(b:Entity) WHERE type(r) <> 'THUOC_CONG_DONG' "
                                        'RETURN a.node_id AS src, type(r) AS rel, b.node_id AS dst, '
                                        "coalesce(r.trang_thai_duyet, 'chap_nhan') AS td, r.trong_so AS ts, r.so_nguoi AS sn")]
    d.close()
    with open(out / f'nodes_{V}.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['node_id', 'name', 'type', 'subtypes'])
        w.writeheader()
        for n in nodes:
            w.writerow({**n, 'subtypes': '|'.join(n['subtypes'] or [])})
    with open(out / f'edges_{V}.jsonl', 'w', encoding='utf-8') as f:
        for e in edges:
            attrs = {'trang_thai_duyet': e['td']}
            if e['ts'] is not None:
                attrs['trong_so'] = e['ts']
            if e['sn'] is not None:
                attrs['so_nguoi'] = e['sn']
            f.write(json.dumps({'src': e['src'], 'rel': e['rel'], 'dst': e['dst'], 'attrs': attrs}, ensure_ascii=False) + '\n')
    print(f'xuất {len(nodes)} nút, {len(edges)} cạnh → {out}')
    return nodes, edges


def run(args, env):
    print('$', ' '.join(args), flush=True)
    subprocess.run([sys.executable] + args, cwd=ROOT, env=env, check=True)


def _year(v):
    m = re.search(r'(?<!\d)(1[89]\d\d|20[0-2]\d)(?!\d)', str(v or ''))
    return int(m.group(1)) if m else None


def roles_csv(nodes, edges):
    """app/data/vai_tro_nut.csv for the people in sna.json (same columns as analysis/roles.py of the Vietnamese graph)."""
    sna = json.load(open(ROOT / 'app' / 'data' / 'sna.json', encoding='utf-8'))
    tt_path = ROOT / 'app' / 'data' / 'thuoc_tinh.json'
    tt = json.load(open(tt_path, encoding='utf-8')) if tt_path.exists() else {}
    name = {n['node_id']: n for n in nodes}
    genre = C.defaultdict(set)
    for e in edges:
        if e['rel'] == 'THUOC_DONG_NHAC' and e['dst'] in name:
            genre[e['src']].add(name[e['dst']]['name'])
    p2p = set(P2P.split(','))
    nb = C.defaultdict(set)
    for e in edges:
        if e['rel'] in p2p and e['src'] in sna['node'] and e['dst'] in sna['node'] and e['src'] != e['dst']:
            nb[e['src']].add(e['dst'])
            nb[e['dst']].add(e['src'])
    year = {}
    for k in sna['node']:
        t = tt.get(k) or {}
        year[k] = _year(t.get('ngay_sinh')) or _year(t.get('thanh_lap')) or _year(t.get('nam_hoat_dong'))
    gen = {k: next((g for a, b, g in THE_HE if y and a <= y <= b), '?') for k, y in year.items()}
    rows = []
    for k, v in sna['node'].items():
        ns = nb.get(k, set())
        fam = C.Counter(g for m in ns for g in genre.get(m, ()))
        th = C.Counter(gen[m] for m in ns if gen.get(m, '?') != '?')
        rows.append({'node_id': k, 'ten': name[k]['name'], 'loai': name[k]['type'], 'nghe': ';'.join(name[k]['subtypes'] or []),
                     'bac': v['bac_nguoi'], 'betweenness': v['betweenness'], 'pagerank': v['pagerank'], 'cong_dong': v['cong_dong'],
                     'nam': year[k] or '', 'the_he': gen[k], 'ho_dong_nhac': '; '.join(sorted(genre.get(k, ()))),
                     'so_ho_lang_gieng': len(fam), 'so_the_he_lang_gieng': len(th),
                     'canh_lien_the_he': sum(1 for m in ns if gen[k] != '?' and gen.get(m, '?') not in ('?', gen[k])),
                     'so_cong_dong_lang_gieng': len({sna['node'][m]['cong_dong'] for m in ns if m in sna['node']}),
                     'he_so_tham_gia': v['he_so_tham_gia']})
    rows.sort(key=lambda r: -r['betweenness'])
    with open(ROOT / 'app' / 'data' / 'vai_tro_nut.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f'vai_tro_nut.csv: {len(rows)} nút, có năm {sum(1 for r in rows if r["nam"])}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ban', default='intl_app')
    ap.add_argument('--skip-stats', action='store_true')
    a = ap.parse_args()
    load_env(ROOT / '.env')
    V = a.ban
    nodes, edges = export(V)
    (ROOT / 'reports' / V).mkdir(parents=True, exist_ok=True)
    env = {**os.environ, 'SNA_P2P': P2P, 'SNA_ANH_HUONG_XUOI': ANH_HUONG_XUOI, 'SNA_ANH_HUONG_NGUOC': ANH_HUONG_NGUOC,
           'APP_DOMAIN': os.environ.get('APP_DOMAIN', 'intl')}
    run(['analysis/sna_v17.py', V], env)
    run(['app/analytics/sna_to_neo4j.py', V], env)
    roles_csv(nodes, edges)
    run(['app/analytics/community_report.py'], {**env, 'LLM_BASE_URL': ''})
    if not a.skip_stats:
        run(['app/offline/stats_report.py'], {**env, 'STATS_BAN': V})


if __name__ == '__main__':
    main()
