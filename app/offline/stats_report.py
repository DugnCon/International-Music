import collections
import json
import math
import re
import sys
from pathlib import Path
ORIG = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ORIG))
from app import server
import os
BAN = os.environ.get('STATS_BAN', 'v33c')  # thư mục reports/<BAN> (vai_tro.md, sna.md); intl: intl_app
q = server.q

def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(100 * p, 1), round(100 * (c - h), 1), round(100 * (c + h), 1)]

def markdown_table(text, title):
    i = text.find(title)
    if i < 0:
        return []
    text_line = []
    for l in text[i:].splitlines()[1:]:
        if l.startswith('|'):
            text_line.append(l)
        elif text_line:
            break
    out, col = ([], None)
    for l in text_line:
        o = [x.strip() for x in l.strip('|').split('|')]
        if col is None:
            col = o
            continue
        if set(''.join(o)) <= set('-: '):
            continue
        out.append(dict(zip(col, o)))
        if len(out) > 40:
            break
    return out

def main():
    import networkx as nx
    kq = {'ban': BAN}
    kq['nut'] = q('MATCH (n:Entity) RETURN n.type AS loai, count(*) AS so ORDER BY so DESC')
    kq['canh'] = q('MATCH ()-[r]->() RETURN type(r) AS loai, count(*) AS so ORDER BY so DESC')
    ed = q("MATCH (a:Entity)-[r]-(b:Entity) WHERE type(r) IN $rels AND a.type IN ['NGUOI','NHOM_NHAC'] AND b.type IN ['NGUOI','NHOM_NHAC'] AND a.node_id < b.node_id RETURN DISTINCT a.node_id AS a, b.node_id AS b", rels=server.PERSON_REL)
    G = nx.Graph()
    G.add_edges_from(((e['a'], e['b']) for e in ed))
    L = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    deg = sorted((d for _, d in L.degree()), reverse=True)
    n = len(deg)
    good = sum(deg)
    gini = sum(((2 * (i + 1) - n - 1) * x for i, x in enumerate(sorted(deg)))) / (n * good)
    tally = collections.Counter(deg)
    kq['lop_nguoi'] = {'nut': G.number_of_nodes(), 'canh': G.number_of_edges(), 'thanh_phan': nx.number_connected_components(G), 'tplt_nut': L.number_of_nodes(), 'tplt_canh': L.number_of_edges(), 'bac_tb': round(good / n, 2), 'bac_trung_vi': sorted(deg)[n // 2], 'bac_max': deg[0], 'bac_1': tally.get(1, 0), 'gini': round(gini, 3), 'top1_phan_tram_dau_mut': round(100 * sum(deg[:max(1, n // 100)]) / good, 1), 'mat_do': round(nx.density(L), 4), 'transitivity': round(nx.transitivity(L), 3), 'dong_loai_bac': round(nx.degree_assortativity_coefficient(L), 3), 'phan_bo_bac': [[k, tally[k]] for k in sorted(tally)]}
    kq['vai_tro'] = collections.Counter((v.get('vai_tro_mang') for v in server.SNA['node'].values() if v.get('vai_tro_mang'))).most_common()
    md = (ORIG / 'reports' / BAN / 'vai_tro.md').read_text() if (ORIG / 'reports' / BAN / 'vai_tro.md').exists() else ''
    kq['cong_dong_thuoc_tinh'] = markdown_table(md, '## 1. Cộng đồng có tập trung')
    kq['lien_the_he'] = markdown_table(md, '## 2. Cạnh nối khác thế hệ')
    kq['betweenness_da_dang'] = markdown_table(md, '## 3. Betweenness cao')
    sna = (ORIG / 'reports' / BAN / 'sna.md').read_text() if (ORIG / 'reports' / BAN / 'sna.md').exists() else ''
    m = re.search('Rich-club.*?: (.*)', sna)
    kq['rich_club'] = m.group(1).strip() if m else ''
    kq['danh_gia_do_thi'] = {'cau_hinh': 'Bản dữ liệu v37 (data/clean/v37), đo 15/12/2026; test12 (200 trang) / test13 (337 trang) niêm phong, nhãn đã phản biện, gộp nhóm, quy ước v3, không tính giải thưởng; micro gộp 7 quan hệ', 'bo': [{'bo': 'test12', 'tp': 1549, 'fp': 164, 'fn': 361, 'p': 90.4, 'r': 81.1, 'f1': 85.5, 'ktc': None, 'recall_phu': 83.8, 'macro_f1': 80.3}, {'bo': 'test13', 'tp': 2938, 'fp': 327, 'fn': 689, 'p': 90.0, 'r': 81.0, 'f1': 85.3, 'ktc': None, 'recall_phu': 84.1, 'macro_f1': 81.7}], 'quan_he': [['1. Sáng tác', 'SANG_TAC', [83, 76, 79], [88, 76, 81]], ['2. Hợp tác biểu diễn', 'SONG_CA', [96, 85, 90], [88, 84, 86]], ['2. Hợp tác biểu diễn', 'MEMBERSHIP', [100, 71, 83], [93, 55, 69]], ['3. Trực thuộc quản lý', 'CONTRACT', [93, 42, 58], [96, 61, 75]], ['4. Thầy – trò trong cuộc thi', 'HLV_CUA', [75, 60, 67], [83, 71, 77]], ['Hộp thông tin', 'THUOC_DONG_NHAC', [100, 91, 95], [99, 93, 96]], ['Hộp thông tin', 'THUOC_HANG_DIA', [93, 88, 90], [97, 80, 88]]], 'nguon': 'reports/v37/bao_cao_chi_so_v37_khong_giai.pdf', 'dev': {'p': 92.4, 'r': 81.3, 'ghi': '10 bộ dev test2–11, dùng để chọn luật'}}
    contract = [('Nhận tên, câu theo khuôn: luật', 175, 180, 'bộ sinh từ đồ thị'), ('Nhận tên, câu theo khuôn: LLM chọn ứng viên', 158, 180, 'kém hơn luật'), ('Nhận tên, câu khó: luật', 49, 70, 'đã thành dev'), ('Câu trả lời đủ ý: chỉ luật', 45, 69, ''), ('Câu trả lời đủ ý: chia mảnh + Qwen 4B', 52, 69, 'bộ đã thành dev'), ('Chủ thể @1', 103, 120, ''), ('Quan hệ @1', 90, 120, ''), ('Quan hệ @3', 102, 120, ''), ('Giải tham chiếu (người đúng có trong ứng viên)', 48, 51, 'học = tay'), ('Ngữ cảnh, bộ giữ riêng 2: tắt cổng', 42, 72, ''), ('Ngữ cảnh, bộ giữ riêng 2: lớp mới', 47, 72, 'McNemar p = 0,41: chưa có ý nghĩa'), ('Suy giới tính từ câu mở đầu', 483, 486, 'đối chiếu nhãn thể loại')]
    kq['danh_gia_hoi_dap'] = [{'ten': t, 'k': k, 'n': n, 'wilson': wilson(k, n), 'ghi': g} for t, k, n, g in contract]
    kq['mcnemar'] = {'chi_cu': 9, 'chi_moi': 14, 'p': 0.405, 'bo': 'eval/context_holdout_2 (72 hội thoại)'}
    kq['ngay'] = '2026-12-09'
    from app import domain as DOM
    if DOM.INTL:  # số liệu đánh giá trên là của đồ thị nhạc Việt (test12/13, bộ hỏi đáp) – không gắn cho đồ thị quốc tế
        for k in ('danh_gia_do_thi', 'danh_gia_hoi_dap', 'mcnemar'):
            kq.pop(k, None)
    (ORIG / 'app' / 'data' / 'thong_ke.json').write_text(json.dumps(kq, ensure_ascii=False, indent=1))
    print('ghi app/data/thong_ke.json:', {k: len(v) if isinstance(v, list) else '…' for k, v in kq.items()})
if __name__ == '__main__':
    main()
