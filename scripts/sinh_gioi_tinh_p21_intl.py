"""Bổ sung giới tính cho nút NGUOI của đồ thị quốc tế từ Wikidata P21 → app/data/gioi_tinh.json (bản intl của worktree này).

Nguồn: bộ đệm data/intl/external/p21_gender_pr4.json do intl/fetch_p21_gender.py tải (wbgetentities, chỉ P21).
Luật: chỉ ĐIỀN chỗ trống, không ghi đè giá trị đã có (đếm đại từ enwiki); P21 = nam (Q6581097) → 'nam', nữ (Q6581072) → 'nu';
giá trị khác (phi nhị nguyên, chuyển giới …) hoặc nhiều giá trị lẫn nhau → để trống (đại từ «họ / người ấy» không bị ép giới).
Báo cáo: độ phủ trước / sau trên nút NGUOI của pr4, số chỗ P21 khác giá trị đã có (chỉ báo, không sửa).

Chạy:  python3 scripts/sinh_gioi_tinh_p21_intl.py [--dry]
"""
import argparse
import csv
import json
import random
from pathlib import Path
from pathlib import Path as _Path
_ROOT = _Path(__file__).resolve().parents[1]

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'app' / 'data' / 'gioi_tinh.json'
NODES = str(_ROOT / 'data/clean/intl_loc_core_pr4/nodes_intl_loc_core_pr4.csv')
P21 = str(_ROOT / 'data/intl/external/p21_gender_pr4.json')
MAP = {'Q6581097': 'nam', 'Q6581072': 'nu'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    g = json.loads(OUT.read_text(encoding='utf-8'))
    p21 = json.load(open(P21, encoding='utf-8'))
    people = [r for r in csv.DictReader(open(NODES, encoding='utf-8')) if r['type'] == 'NGUOI']
    val = lambda x: x.get('gioi') if isinstance(x, dict) else x
    before = sum(1 for r in people if val(g.get(r['node_id'])) in ('nam', 'nu'))
    added, other, none, missing, conflict = [], [], 0, 0, []
    for r in people:
        nid, q = r['node_id'], r['qid']
        vals = p21.get(q)
        if vals is None:
            missing += 1
            continue
        mapped = {MAP.get(v, 'khac') for v in vals}
        cur = val(g.get(nid))
        if cur in ('nam', 'nu'):
            if len(mapped) == 1 and next(iter(mapped)) in ('nam', 'nu') and next(iter(mapped)) != cur:
                conflict.append((nid, r['name'], cur, vals))
            continue
        if not vals:
            none += 1
            continue
        if len(mapped) == 1 and next(iter(mapped)) in ('nam', 'nu'):
            g[nid] = {'gioi': next(iter(mapped)), 'nguon': 'wikidata_p21', 'p21': vals}
            added.append((nid, r['name'], g[nid]['gioi']))
        else:
            other.append((nid, r['name'], vals))
    after = sum(1 for r in people if val(g.get(r['node_id'])) in ('nam', 'nu'))
    n = len(people)
    print(f'NGUOI pr4: {n} | có giới trước: {before} ({before / n:.1%}) → sau: {after} ({after / n:.1%})')
    print(f'thêm: {len(added)} (nam {sum(1 for x in added if x[2] == "nam")}, nữ {sum(1 for x in added if x[2] == "nu")}) | '
          f'P21 khác nam/nữ (để trống): {len(other)} | không có P21: {none} | chưa tải: {missing} | P21 khác giá trị đã có (giữ cũ): {len(conflict)}')
    for x in other:
        print('   khac', x)
    for x in conflict:
        print('   lech', x)
    random.seed(1)
    for x in random.sample(added, min(20, len(added))):
        print('   mau', x)
    if not a.dry:
        OUT.write_text(json.dumps(g, ensure_ascii=False), encoding='utf-8')
        print('ghi', OUT, len(g), 'mục')


if __name__ == '__main__':
    main()
