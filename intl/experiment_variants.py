"""Split / merge experiments on the person–person network (NGUOI + NHOM_NHAC) of one data/clean version: Leiden Q + small world
(σ, σ degree-preserving, ω – same functions as intl/eval_run.py) for each variant, to decide which structure to keep.

Variants
  hien_tai            every person–person relation
  tach_cong_tac       collaboration layer only (members, producer, songwriter, collaboration, family, left-solo) – no influence
  tach_anh_huong      influence layer only (TRUYEN_CAM_HUNG)
  gop_nhom            a group and its members merged into one node (members' edges move to the group)
  gop_nhom_cong_tac   gop_nhom on the collaboration layer
Output: reports/intl/runs/<time>_variants_<version>.json + a section in reports/intl/RUNS.md

Run: python3 intl/experiment_variants.py [--version intl_loc_s123b] [--rep 3] [--only v1,v2]
"""
import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

import networkx as nx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_run import ROOT, REP, leiden, load_small_world  # noqa: E402

PEOPLE = {'NGUOI', 'NHOM_NHAC'}
INFL = {'TRUYEN_CAM_HUNG'}


def graphs(ver):
    d = ROOT / 'data' / 'clean' / ver
    N = {r['node_id']: r for r in csv.DictReader(open(d / f'nodes_{ver}.csv', encoding='utf-8'))}
    E = [json.loads(l) for l in open(d / f'edges_{ver}.jsonl', encoding='utf-8')]
    P = [e for e in E if e['src'] != e['dst'] and N.get(e['src'], {}).get('type') in PEOPLE and N.get(e['dst'], {}).get('type') in PEOPLE]
    rep = {}
    for e in P:   # member → group (one group per member: the one with most members, stable)
        if e['rel'] == 'THANH_VIEN' and N[e['dst']]['type'] == 'NHOM_NHAC':
            rep.setdefault(e['src'], set()).add(e['dst'])
    size = {}
    for gs in rep.values():
        for g in gs:
            size[g] = size.get(g, 0) + 1
    rep = {m: max(gs, key=lambda g: (size[g], g)) for m, gs in rep.items()}

    def make(keep, merge):
        G = nx.Graph()
        for e in P:
            if not keep(e['rel']):
                continue
            a, b = (rep.get(x, x) if merge else x for x in (e['src'], e['dst']))
            if a != b:
                G.add_edge(a, b)
        return G
    return {
        'hien_tai': make(lambda r: True, False),
        'tach_cong_tac': make(lambda r: r not in INFL, False),
        'tach_anh_huong': make(lambda r: r in INFL, False),
        'gop_nhom': make(lambda r: True, True),
        'gop_nhom_cong_tac': make(lambda r: r not in INFL, True),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', default='intl_loc_s123b')
    ap.add_argument('--rep', type=int, default=3)
    ap.add_argument('--only')
    a = ap.parse_args()
    sw = load_small_world()
    res = {}
    for name, G in graphs(a.version).items():
        if a.only and name not in a.only.split(','):
            continue
        r = sw(G, name, rep=a.rep)[0]
        res[name] = {'nut': G.number_of_nodes(), 'canh': G.number_of_edges(), 'leiden': leiden(G), **{k: r[k] for k in (
            'ty_le_tplt_lon', 'bac_tb', 'L', 'C', 'L_giu_bac', 'C_giu_bac', 'C_luoi', 'sigma', 'sigma_giu_bac', 'omega')}}
        print(name, json.dumps(res[name], ensure_ascii=False))
    t = dt.datetime.now().strftime('%Y%m%d_%H%M')
    (REP / 'runs').mkdir(parents=True, exist_ok=True)
    f = REP / 'runs' / f'{t}_variants_{a.version}.json'
    f.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    with open(REP / 'RUNS.md', 'a', encoding='utf-8') as fo:
        fo.write(f'\n### Thử tách / gộp – {t} – {a.version}\n\n| phương án | nút | cạnh | Q Leiden | cộng đồng | C | C lưới | σ | σ giữ bậc | ω |\n|---|---|---|---|---|---|---|---|---|---|\n')
        for k, r in res.items():
            fo.write(f"| {k} | {r['nut']} | {r['canh']} | {r['leiden']['Q']} | {r['leiden']['so_cong_dong']} | {r['C']} | {r['C_luoi']} | "
                     f"{r['sigma']} | {r['sigma_giu_bac']} | {r['omega']} |\n")
        fo.write('\n')
    print('→', f)


if __name__ == '__main__':
    main()
