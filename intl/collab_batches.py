"""Collab round (17/12, cum_vun fix B): batches + stats for the COLLABORATED_WITH / MEMBER_OF candidates (read-only on every input).

Why a separate batcher and not `step3_agents.py prepare`: prepare stamps every item with prompt_rels = the six old relations, drops the
pairs step 2 caught for OTHER relations, and with --delta / --reread-new-rels decides "already read" from data/intl/loc/step3_results
only – none of that fits a round that reads two new relations on pairs mostly read before for other ones. Layout of the batches is the
same as prepare's (list of candidate items, 75 per file) plus prompt_rels = [COLLABORATED_WITH, MEMBER_OF]; ids lo_c01 … (prefix 'c'
never clashes with lo_NN / lo_dNN / lo_rK_NN; step3_agents.batch_id('lo_c01') = 'c01' pairs it with kq_c01).

  batch: candidates_collab.jsonl → <out-dir>/lo_cNN.json (new dir; never overwrites). Items whose (page, text) is a gold sentence
         (data/intl/gold/*_todo.json) are kept but marked in_gold (no gold exists for these two relations; marked so a later gold
         for them can exclude them).
  stats: sentences / items / pairs per hint and keyword sub-family, recall_check pairs, and pairs touching isolated / fragment nodes
         of the collaboration layer (c) of a graph version, by cum_vun structure class.

Run: python3 intl/collab_batches.py batch --candidates data/intl/loc/core1/candidates_collab.jsonl --out-dir data/intl/loc/step3_batches_collab
         [--priority-version intl_loc_core1_b]   (items touching isolated / fragment nodes of layer (c) first, marked uu_tien)
     python3 intl/collab_batches.py stats --candidates … [--version intl_loc_core1_b] [--json OUT]
"""
import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
PROMPT_RELS = ['COLLABORATED_WITH', 'MEMBER_OF']
SIZE = 75


def load(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()]


def batch(a):
    rows = load(a.candidates)
    gold = set()
    for f in (ROOT / 'data' / 'intl' / 'gold').glob('*_todo.json'):
        gold |= {(x['page'], x['text']) for x in json.load(open(f, encoding='utf-8'))}
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    assert not list(out.glob('lo_*.json')), f'{out} already has batches (never overwritten)'
    items = [{**r, 'prompt_rels': PROMPT_RELS, **({'in_gold': True} if (r['page'], r['text']) in gold else {})} for r in rows]
    if a.priority_version:
        # items with a pair touching an isolated / fragment node of the collaboration layer first (stable order otherwise), marked
        # 'uu_tien': the first batches can be read alone if the round is cut short
        D, _G, _c, cls = layer_classes(a.priority_version)
        hit = lambda r: any(cls.get(D.nid(x), ('?',))[0] in ('co_lap', 'cum_nho') for p in r['pairs'] for x in (p['a'], p['b']))
        items = [{**r, 'uu_tien': True} for r in items if hit(r)] + [r for r in items if not hit(r)]
    n = 0
    for i in range(0, len(items), SIZE):
        n += 1
        f = out / f'lo_c{n:02d}.json'
        assert not f.exists(), f
        f.write_text(json.dumps(items[i:i + SIZE], ensure_ascii=False, indent=0), encoding='utf-8')
    print('mục', len(items), '| câu', len({(r['page'], r['text']) for r in items}), '| cặp', sum(len(r['pairs']) for r in items),
          '| mục ưu tiên', sum(1 for r in items if r.get('uu_tien')), '| câu gold (đánh dấu)', len({(r['page'], r['text']) for r in items if r.get('in_gold')}), '| lô', n, f'lo_c01 … lo_c{n:02d} →', out)


def layer_classes(version):
    """collaboration layer (c) of a version (cum_vun): node → ('lon_nhat' | 'co_lap' | 'cum_nho', cum_vun structure class)"""
    import cum_vun as CV
    import networkx as nx
    D = CV.Data(version)
    G = CV.layer_graph(D, CV.LAYERS['cong_tac'])
    rels_by_node = collections.defaultdict(set)
    for e in D.E:
        rels_by_node[e['src']].add(e['rel']); rels_by_node[e['dst']].add(e['rel'])
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    cls = {n: ('lon_nhat', None) for n in comps[0]}
    for c in comps[1:]:
        st = CV.structure(D, G, c, 'cong_tac', rels_by_node)
        for n in c:
            cls[n] = ('co_lap' if len(c) == 1 else 'cum_nho', st)
    return D, G, comps, cls


def stats(a):
    rows = load(a.candidates)
    R = {'cau': len({(r['page'], r['text']) for r in rows}), 'muc': len(rows), 'cap': sum(len(r['pairs']) for r in rows)}
    hint, fam, kinds, rc = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    sent_hint = collections.defaultdict(set)
    for r in rows:
        kinds[r['kind']] += 1
        for p in r['pairs']:
            for h in p['hint']:
                hint[h] += 1
                sent_hint[h].add((r['page'], r['text']))
            for f in p.get('kw_family') or []:
                fam[f] += 1
            for g in p.get('recall_check') or []:
                rc[g] += 1
    R['cap_theo_goi_y'] = dict(hint)
    R['cau_theo_goi_y'] = {h: len(v) for h, v in sent_hint.items()}
    R['cap_theo_ho_tu'] = dict(fam.most_common())
    R['muc_theo_kind'] = dict(kinds)
    R['cap_recall_check'] = dict(rc)
    # collaboration layer (c) of the version: isolated / fragment nodes and their structure class (cum_vun.structure)
    D, G, comps, cls = layer_classes(a.version)
    comp_of = {n: i for i, c in enumerate(comps) for n in c}
    by = collections.Counter()
    nodes = collections.defaultdict(set)
    join_giant = collections.Counter()
    cross = 0
    miss = 0
    for r in rows:
        for p in r['pairs']:
            na, nb = D.nid(p['a']), D.nid(p['b'])
            if na not in cls or nb not in cls:
                miss += 1; continue
            if comp_of[na] != comp_of[nb]:
                cross += 1
            for n, o in ((na, nb), (nb, na)):
                k, st = cls[n]
                if k == 'lon_nhat':
                    continue
                by[f'{k}:{st}'] += 1
                nodes[k].add(n)
                nodes[f'{k}:{st}'].add(n)
                if cls[o][0] == 'lon_nhat':
                    join_giant[k] += 1
    frag_comps = {comp_of[n] for n in nodes.get('cum_nho', ())}
    R['lop_c'] = {'co_lap_tong': sum(1 for c in comps[1:] if len(c) == 1), 'cum_nho_tong': sum(1 for c in comps[1:] if len(c) > 1),
                  'cap_cham_nut_theo_lop': dict(by.most_common()),
                  'nut_khac_nhau': {k: len(v) for k, v in sorted(nodes.items())},
                  'cum_nho_khac_nhau_cham': len(frag_comps),
                  'cap_noi_vao_tplt_lon_nhat': dict(join_giant),
                  'cap_hai_dau_khac_tplt': cross, 'cap_khong_phai_nut_cua_ban': miss}
    print(json.dumps(R, ensure_ascii=False, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(R, ensure_ascii=False, indent=1), encoding='utf-8')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('cmd', choices=['batch', 'stats'])
    ap.add_argument('--candidates', required=True)
    ap.add_argument('--out-dir', default='data/intl/loc/step3_batches_collab')
    ap.add_argument('--version', default='intl_loc_core1_b')
    ap.add_argument('--json')
    ap.add_argument('--priority-version', help='batch: put items touching isolated / fragment nodes of layer (c) of this version first')
    a = ap.parse_args()
    (batch if a.cmd == 'batch' else stats)(a)


if __name__ == '__main__':
    main()
