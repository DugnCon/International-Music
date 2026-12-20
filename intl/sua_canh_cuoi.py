"""Hậu kiểm đồ thị cuối bằng luật chung (không vá theo thực thể), ghi ra phiên bản mới.

Luật:
  L1 chiều loại đầu mút: THANH_VIEN / TACH_NHOM_SOLO phải là NGUOI → NHOM_NHAC; ngược thì lật (bỏ nếu chiều đúng đã có).
  L2 cặp hai chiều SANG_TAC / SAN_XUAT_CHO (A→B và B→A cùng có):
     a. một đầu là NHOM_NHAC, đầu kia là NGUOI → giữ chiều NGUOI → NHOM_NHAC (người viết / sản xuất cho nhóm);
     (câu nói đồng sáng tác / đồng sản xuất – "co-wrote with", "together", "X and Y wrote" – thì giữ cả hai chiều)
     b. câu trích của một chiều nêu rõ ĐẦU ĐÍCH là người viết / sản xuất ("written by B", "B wrote", "co-produced by B",
        "B-produced") mà không nêu đầu nguồn → bỏ chiều đó (chiều còn lại giữ).
  L3 TACH_NHOM_SOLO chỉ từ mẫu câu (không có tầng đọc câu), không có cạnh thành viên độc lập, và nhóm đích chỉ xuất hiện
     trong câu ở vai người làm ra sản phẩm ("produced by X", "by X") → bỏ (kèm cạnh THANH_VIEN suy ra từ nó).
  L4 bỏ nút cô lập (bậc 0) – không có quan hệ âm nhạc nào trong đồ thị.

Chạy: python3 intl/sua_canh_cuoi.py --src intl_loc_core_pr4 --dst intl_loc_core_pr4b
Ghi: data/clean/<dst>/ (sao chép mọi file của <src>, đổi tên theo <dst>) + sua_canh_cuoi_<dst>.json (danh sách thay đổi).
"""
import argparse
import csv
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITER_REL = ('SANG_TAC', 'SAN_XUAT_CHO')
CO_WRITE = re.compile(r'\b(?:co-wr(?:o|i)te\w*\s+with|wrote\s+(?:\w+\s+){0,3}together|together\s+(?:they\s+)?wrote|co-produced\s+with|wrote\s+with)\b', re.I)
AGENT_VERB = r'(?:wrote|writes|written|co-wrote|co-written|composed|produced|co-produced|produces)'


def name_keys(name):
    base = re.sub(r'\s*\(.*?\)\s*', ' ', name or '').strip()
    toks = [t for t in re.split(r'\s+', base) if t]
    keys = {base}
    if len(toks) >= 2:
        keys.add(toks[-1])
    return {k for k in keys if len(k) >= 3}


def names_agent(text, name):
    """câu nêu `name` ở vai người viết / sản xuất"""
    for k in name_keys(name):
        k_ = re.escape(k)
        if re.search(rf'\b(?:written|co-written|composed|produced|co-produced)\s+(?:and\s+\w+\s+)?by\s+(?:[^.;]{{0,60}}?)\b{k_}\b', text) \
                or re.search(rf'\b{k_}(?:\'s)?\s+(?:also\s+|later\s+|has\s+been\s+)?{AGENT_VERB}\b', text) \
                or re.search(rf'\b{k_}-produced\b', text) or re.search(rf'\b{k_}\s+(?:has\s+been\s+)?writing\s+songs\b', text):
            return True
    return False


def only_as_maker(text, name):
    """nhóm chỉ xuất hiện trong câu sau 'by' (vai người làm ra sản phẩm)"""
    hit = False
    for k in name_keys(name):
        for m in re.finditer(rf'\b{re.escape(k)}\b', text):
            hit = True
            if not re.search(r'\bby\s+(?:[^.;,]{0,20})$', text[:m.start()]):
                return False
    return hit


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default='intl_loc_core_pr4')
    ap.add_argument('--dst', default='intl_loc_core_pr4b')
    a = ap.parse_args()
    S, D = ROOT / 'data/clean' / a.src, ROOT / 'data/clean' / a.dst
    D.mkdir(parents=True, exist_ok=True)
    nodes = list(csv.DictReader(open(S / f'nodes_{a.src}.csv', encoding='utf-8')))
    fields = list(nodes[0].keys())
    N = {r['node_id']: r for r in nodes}
    E = [json.loads(l) for l in open(S / f'edges_{a.src}.jsonl', encoding='utf-8')]
    log = {'L1': [], 'L2a': [], 'L2b': [], 'L3': [], 'L4': []}
    nm = lambda i: N[i]['name']
    ty = lambda i: N[i]['type']
    txt = lambda e: ' '.join(p.get('text', '') for p in e.get('provenance') or [])

    # L1
    keys = {(e['src'], e['rel'], e['dst']) for e in E}
    out = []
    for e in E:
        if e['rel'] in ('THANH_VIEN', 'TACH_NHOM_SOLO') and ty(e['src']) == 'NHOM_NHAC' and ty(e['dst']) == 'NGUOI':
            log['L1'].append([nm(e['src']), e['rel'], nm(e['dst'])])
            if (e['dst'], e['rel'], e['src']) in keys:
                continue
            e = {**e, 'src': e['dst'], 'dst': e['src'], 'attrs': {**(e.get('attrs') or {}), 'lat_chieu': 'L1'}}
            keys.add((e['src'], e['rel'], e['dst']))
        out.append(e)
    E = out

    # L2
    K = {(e['src'], e['rel'], e['dst']): e for e in E}
    drop = set()
    for (s, r, t), e in K.items():
        if r not in WRITER_REL or (t, r, s) not in K or s > t:
            continue
        rev = K[(t, r, s)]
        if ty(s) == 'NHOM_NHAC' and ty(t) == 'NGUOI':
            drop.add((s, r, t)); log['L2a'].append([nm(s), r, nm(t)]); continue
        if ty(t) == 'NHOM_NHAC' and ty(s) == 'NGUOI':
            drop.add((t, r, s)); log['L2a'].append([nm(t), r, nm(s)]); continue
        if any(CO_WRITE.search(txt(x_)) for x_ in (e, rev)):
            continue   # đồng sáng tác / đồng sản xuất: hai chiều đều đúng
        for x, y, ed in ((s, t, e), (t, s, rev)):
            tx = txt(ed)
            if names_agent(tx, nm(y)) and not names_agent(tx, nm(x)):
                drop.add((x, r, y)); log['L2b'].append([nm(x), r, nm(y), tx[:160]])
                break
    E = [e for e in E if (e['src'], e['rel'], e['dst']) not in drop]

    # L3
    mem = {(e['src'], e['dst']) for e in E if e['rel'] == 'THANH_VIEN' and e.get('methods') != ['derived:tach_nhom_solo']}
    drop3 = set()
    for e in E:
        if e['rel'] == 'TACH_NHOM_SOLO' and all(m.startswith('pattern:') for m in e.get('methods') or []) \
                and (e['src'], e['dst']) not in mem and only_as_maker(txt(e), nm(e['dst'])):
            drop3.add((e['src'], e['dst'])); log['L3'].append([nm(e['src']), nm(e['dst']), txt(e)[:160]])
    E = [e for e in E if not ((e['src'], e['dst']) in drop3 and (e['rel'] == 'TACH_NHOM_SOLO' or e.get('methods') == ['derived:tach_nhom_solo']))]

    # L4
    deg = {}
    for e in E:
        deg[e['src']] = deg.get(e['src'], 0) + 1
        deg[e['dst']] = deg.get(e['dst'], 0) + 1
    keep = []
    for r in nodes:
        if r['node_id'] not in deg:
            log['L4'].append([r['name'], r['type']]); continue
        r = {**r, 'degree': deg[r['node_id']], 'phien_ban': a.dst}
        keep.append(r)

    # ghi
    for f in S.iterdir():
        if f.is_file() and not f.name.startswith(('nodes_', 'edges_')):
            shutil.copy(f, D / f.name.replace(a.src, a.dst))
    with open(D / f'nodes_{a.dst}.csv', 'w', encoding='utf-8', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=fields); w.writeheader(); w.writerows(keep)
    shutil.copy(S / f'nodes_truoc_cat_{a.src}.csv', D / f'nodes_truoc_cat_{a.dst}.csv')
    with open(D / f'edges_{a.dst}.jsonl', 'w', encoding='utf-8') as fo:
        for e in E:
            fo.write(json.dumps(e, ensure_ascii=False) + '\n')
    json.dump(log, open(D / f'sua_canh_cuoi_{a.dst}.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print({k: len(v) for k, v in log.items()}, 'nodes', len(keep), 'edges', len(E))


if __name__ == '__main__':
    main()
