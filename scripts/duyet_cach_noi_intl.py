"""Duyệt kho cách nói che loại cho đồ thị quốc tế → kho ĐÃ DUYỆT riêng app/data/cach_noi_khoa_intl_duyet.json (app 8768 đọc kho này khi
APP_DOMAIN=intl, CACH_NOI_CHE_LOAI=1 – role_frame.FILE_CHUA_DUYET; VN vẫn đọc cach_noi_khoa_chua_duyet.json như cũ, tệp đó không bị sửa).

Vào: app/data/cach_noi_khoa_chua_duyet.json (kho chưa duyệt, đã có câu tay_intl / tay_intl2 của scripts/add_intl_phrasings.py).
Luật duyệt (luật chung theo khoá / loại nút / chiều, không theo tên nghệ sĩ):
  L1 lĩnh vực   : bỏ câu linh_vuc = vn và câu của khoá ẩn (khoá danh mục không có loại cạnh nào trên đồ thị đang nạp).
  L2 loại nút   : bỏ câu nêu / hỏi loại nút đồ thị không có (BAI_HAT, ALBUM, CUOC_THI…), trừ khoá có danh sách tác phẩm trên cạnh (works).
  L3 nghĩa VN   : bỏ câu mang nghĩa VN của khoá (add_intl_phrasings.VN_SENSE: «trung tâm», «quản lý», «hoà âm phối khí»).
  L4 khoá giả   : bỏ câu khớp cách nói của khoá giả không có dữ liệu (dialogue.LEX: cover / featuring / quan_ly) – câu đó dạy mô hình
                  gán khoá thật (hop_tac, cong_ty) cho điều đồ thị không ghi.
  L5 dấu hiệu   : câu lap_hang phải có động từ lập / sáng lập / mở…, câu cong_ty / tranh_chap_hang không được có (add_intl_phrasings.CAN/CAM).
  L6 chiều loại : câu một neo có chiều xuoi thì loại của neo phải thuộc đầu nguồn của khoá, nguoc thì thuộc đầu đích (relation_catalog.cap_loai).
  L7 chiều động từ: khoá người → người có chiều (truyen_cam_hung, san_xuat, viet_cho): vị trí neo so với động từ / danh từ vai quyết định
                  chiều (CHIEU); câu khớp đúng một chiều mà chiều ghi khác → sai chiều, bỏ. Khớp cả hai chiều → không kết luận.
  L9 dấu hiệu khoá khác: câu khớp cách nói (dialogue.LEX) của một khoá có cạnh KHÁC, không khớp cách nói nào của khoá mình, VÀ ≥ 4/10
                  láng giềng thuộc khoá kia (nhiều hơn khoá mình) → lấn khoá kia («[NGUOI] và [NGUOI_2] có kết hợp với nhau không» ở viet_cho
                  là cách nói của hop_tac), bỏ. Chỉ một trong hai dấu hiệu thì không kết luận (LEX không đủ mọi cách nói của mọi khoá).
  L8 phiếu kNN  : nhúng lại toàn bộ câu còn giữ (Vast, VEC_REMOTE), mỗi câu lấy 10 láng giềng cùng chữ ký nhãn; câu tự sinh (to_hop /
                  hat_giong) mà ≥ 7/10 láng giềng thuộc MỘT khoá khác và ≤ 1 láng giềng cùng khoá → «câu lấn khoá khác», bỏ. Câu viết tay
                  chỉ báo cáo (đọc tay). Cần đường hầm vector; --no-vec bỏ bước này.
Thêm (THEM): các cách nói còn thiếu theo app_dictionary_review.md P1 (tay bass, imprint, hát chính của nhóm …), nguon = tay_intl3.

Chạy từ gốc repo:  python3 scripts/duyet_cach_noi_intl.py [--no-vec]   (in báo cáo; ghi tệp đã duyệt; KHÔNG sửa kho chưa duyệt)
"""
import argparse
import collections as C
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'scripts'))
os.environ.setdefault('APP_DOMAIN', 'intl')
os.environ.setdefault('VEC_REMOTE', 'http://127.0.0.1:11437')
os.environ.setdefault('VEC', '1')

import add_intl_phrasings as AIP  # noqa: E402  (CAN / CAM / VN_SENSE / graph_facts / LABEL_OF / row)
from app.nlu.role_frame import bo_dau, RE_NHAN  # noqa: E402

SRC = ROOT / 'app' / 'data' / 'cach_noi_khoa_chua_duyet.json'
OUT = ROOT / 'app' / 'data' / 'cach_noi_khoa_intl_duyet.json'
HAND = ('tay', 'tay_intl', 'tay_intl2', 'tay_intl3')
NHAN_LOAI = {'NGUOI': 'NGUOI', 'NHOM': 'NHOM_NHAC', 'CONG_TY': 'CONG_TY', 'HANG_DIA': 'CONG_TY', 'DONG_NHAC': 'DONG_NHAC', 'BAI_HAT': 'BAI_HAT',
             'ALBUM': 'ALBUM', 'TIET_MUC': 'TIET_MUC', 'CUOC_THI': 'CUOC_THI', 'GIAI': 'GIAI_THUONG', 'TEN': None}

A = r'\[[A-Z_]+?(?:_2)?\]'
W = r'(?:\S+\s+){0,3}?'
# L7: (khoá, chiều, mẫu). xuoi = neo là đầu nguồn của cạnh (TRUYEN_CAM_HUNG: người chịu ảnh hưởng; SAN_XUAT_CHO: nhà sản xuất; SANG_TAC: người viết).
CHIEU = {
    'truyen_cam_hung': {
        'xuoi': [rf'{A}\s+{W}(?:chịu ảnh hưởng|bị ảnh hưởng|lấy cảm hứng|là fan|hâm mộ|ngưỡng mộ|bị influence|học hỏi|noi gương)',
                 rf'(?:idol|thần tượng|hình mẫu|nguồn cảm hứng|influence|người truyền cảm hứng)\s+(?:\S+\s+){{0,2}}?của\s+{A}',
                 rf'(?:ảnh hưởng|truyền cảm hứng)\s+(?:đến|tới|lên|cho)\s+{A}'],
        'nguoc': [rf'{A}\s+{W}(?:ảnh hưởng|truyền cảm hứng)\s+(?:\S+\s+)?(?:đến|tới|lên|cho)(?!\s*{A})',
                  rf'(?:chịu ảnh hưởng|bị ảnh hưởng|lấy cảm hứng|học hỏi)\s+{W}(?:từ|bởi)\s+{A}',
                  rf'(?:fan|người hâm mộ)\s+(?:\S+\s+)?của\s+{A}',
                  rf'{A}\s+(?:\S+\s+){{0,2}}?là\s+(?:idol|thần tượng|hình mẫu|nguồn cảm hứng)']},
    'san_xuat': {
        'xuoi': [rf'{A}\s+{W}(?:sản xuất|produce|làm beat|làm producer|là producer|là nhà sản xuất)(?!\w)(?!\s+bởi)',
                 rf'(?:được|do)\s+{A}\s+(?:\S+\s+)?(?:sản xuất|làm producer|produce)(?!\w)'],
        'nguoc': [rf'(?:sản xuất|produce|làm beat|làm nhạc|làm producer)\s+(?:\S+\s+){{0,2}}?cho\s+{A}',
                  rf'(?:producer|nhà sản xuất|beatmaker)\s+(?:\S+\s+)?của\s+{A}',
                  rf'{A}\s+{W}(?:được|do)\s+{W}(?:sản xuất|produce|làm beat)(?!\w)',
                  rf'{A}\s+(?:\S+\s+){{0,2}}?làm việc với\s+(?:những |các )?(?:producer|nhà sản xuất)']},
    'viet_cho': {
        'xuoi': [rf'{A}\s+{W}(?:viết|sáng tác)\s+(?:\S+\s+){{0,2}}?cho', rf'{A}\s+(?:\S+\s+){{0,2}}?là\s+(?:songwriter|nhạc sĩ)'],
        'nguoc': [rf'(?:viết|sáng tác)\s+(?:\S+\s+){{0,2}}?cho\s+{A}', rf'{A}\s+(?:\S+\s+){{0,2}}?hát\s+(?:\S+\s+){{0,2}}?(?:của|do)',
                  rf'(?:songwriter|nhạc sĩ|người viết)\s+(?:\S+\s+)?của\s+{A}', rf'{A}\s+(?:\S+\s+){{0,2}}?được\s+(?:\S+\s+){{0,2}}?viết']},
}
KNN_K, LAN_MIN, CUNG_MAX, L9_MIN = 10, 7, 1, 4
# L5: dấu hiệu khoá = add_intl_phrasings.CAN / CAM, thêm «imprint» (nhãn con do nghệ sĩ lập) vào dấu hiệu thành lập
CAN = {k: v + ('|imprint' if k == 'lap_hang' else '') for k, v in AIP.CAN.items()}
CAM = dict(AIP.CAM)


def edge_pairs():
    """(loại cạnh, loại nguồn, loại đích) thực có trên đồ thị – để relation_catalog.dong_bo_cap_loai bổ sung cặp loại như lúc app khởi động."""
    from common import neo4j_driver
    d = neo4j_driver()
    with d.session() as s:
        out = {(r['t'], r['a'], r['b']) for r in s.run('MATCH (a:Entity)-[r]->(b:Entity) RETURN DISTINCT type(r) AS t, a.type AS a, b.type AS b')}
    d.close()
    return out

# Cách nói còn thiếu (app_dictionary_review.md P1). (khoá, câu, phép, chiều, dạng, chi tiết[, loại đáp án]) – cùng dạng ROWS của add_intl_phrasings.
L_, Y_, N_ = 'liet_ke', 'co_khong', 'dem'
X_, R_, H_, S_ = 'xuoi', 'nguoc', 'hai_neo', 'doi_xung'
Q_ = 'cau_hoi'
THEM = [
    ('thanh_vien', 'tay bass của [NHOM] là ai', L_, R_, Q_, None),
    ('thanh_vien', 'ai chơi bass trong [NHOM]', L_, R_, Q_, None),
    ('thanh_vien', 'ai hát chính trong [NHOM]', L_, R_, Q_, None),
    ('thanh_vien', '[NGUOI] là tay trống của ban nhạc nào', L_, X_, Q_, None, 'NHOM_NHAC'),
    ('thanh_vien', '[NGUOI] là tay guitar của nhóm nào', L_, X_, Q_, None, 'NHOM_NHAC'),
    ('thanh_vien', '[NGUOI] chơi bass cho ban nhạc nào', L_, X_, Q_, None, 'NHOM_NHAC'),
    ('thanh_vien', 'line-up hiện tại của [NHOM] gồm những ai', L_, R_, Q_, None),
    ('lap_hang', '[NGUOI] lập imprint nào', L_, X_, Q_, None),
    ('lap_hang', '[NGUOI] có imprint riêng không', Y_, X_, Q_, None, 'CO_KHONG'),
    ('lap_hang', 'imprint riêng của [NGUOI] tên là gì', L_, X_, Q_, None),
    ('lap_hang', 'ai đồng sáng lập [CONG_TY]', L_, R_, Q_, None),
    ('lap_hang', '[NGUOI] mở label riêng năm nào', L_, X_, Q_, 'nam', 'NAM'),
    ('tach_nhom_solo', '[NGUOI] ra riêng năm nào', L_, X_, Q_, 'nam', 'NAM'),
    ('tach_nhom_solo', 'ai trong [NHOM] ra riêng', L_, R_, Q_, None),
    ('tach_nhom_solo', '[NGUOI] debut solo sau khi rời nhóm nào', L_, X_, Q_, None, 'NHOM_NHAC'),
    ('tranh_chap_hang', '[NGUOI] đòi master từ [CONG_TY] năm nào', L_, H_, Q_, 'nam', 'NAM'),
    ('tranh_chap_hang', 'nghệ sĩ nào đòi lại master từ [CONG_TY]', L_, R_, Q_, None),
    ('viet_cho', 'ai viết hit cho [NHOM]', L_, R_, Q_, None),
    ('viet_cho', '[NGUOI] viết hit cho bao nhiêu ca sĩ', N_, X_, Q_, None, 'SO'),
    ('san_xuat', '[NGUOI] làm beat cho bao nhiêu nghệ sĩ', N_, X_, Q_, None, 'SO'),
    ('san_xuat', 'ai làm beat cho [NHOM]', L_, R_, Q_, None),
    ('cong_ty', 'label nào đang giữ [NGUOI]', L_, X_, Q_, None, 'CONG_TY'),
    ('cong_ty', '[NHOM] ký với label nào', L_, X_, Q_, None, 'CONG_TY'),
    # đợt I (ra_soat_tu_dien_logic_app.md B1): vợ / chồng thuộc gia_dinh (NGUOI_THAN, chi tiết vợ / chồng – relation_catalog
    # gia_dinh.thuoc_tinh_bo_sung vo_chong); kho đã duyệt trước đó không có câu hôn nhân nào
    ('gia_dinh', 'vợ của [NGUOI] là ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', 'chồng của [NGUOI] là ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', 'bạn đời của [NGUOI] là ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', '[NGUOI] cưới ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', '[NGUOI] kết hôn với ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', '[NGUOI] từng kết hôn với những ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', '[NGUOI] lấy ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', '[NGUOI] lấy ai làm vợ', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', '[NGUOI] lấy chồng là ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', '[NGUOI] lập gia đình với ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', '[NGUOI] đã ly hôn với ai', L_, S_, Q_, 'vo_chong'),
    ('gia_dinh', '[NGUOI] có vợ chưa', Y_, S_, Q_, 'vo_chong', 'CO_KHONG'),
    ('gia_dinh', '[NGUOI] kết hôn với [NGUOI_2] năm nào', L_, H_, Q_, 'nam', 'NAM'),
    ('gia_dinh', '[NGUOI] và [NGUOI_2] là vợ chồng à', Y_, H_, Q_, 'vo_chong', 'CO_KHONG'),
    ('gia_dinh', '[NGUOI] có phải chồng của [NGUOI_2] không', Y_, H_, Q_, 'vo_chong', 'CO_KHONG'),
    ('gia_dinh', '[NGUOI] có phải vợ của [NGUOI_2] không', Y_, H_, Q_, 'vo_chong', 'CO_KHONG'),
    ('gia_dinh', '[NGUOI] có cưới [NGUOI_2] không', Y_, H_, Q_, 'vo_chong', 'CO_KHONG'),
    ('gia_dinh', '[NGUOI] lấy [NGUOI_2] à', Y_, H_, Q_, 'vo_chong', 'CO_KHONG'),
    # «sáng lập nhóm» = thành viên sáng lập (THANH_VIEN), không phải lap_hang (hãng); «rời [NHOM]» trần = thành viên (đến năm)
    ('thanh_vien', '[NGUOI] là thành viên sáng lập của nhóm nào', L_, X_, Q_, None, 'NHOM_NHAC'),
    ('thanh_vien', '[NGUOI] sáng lập nhóm nào', L_, X_, Q_, None, 'NHOM_NHAC'),
    ('thanh_vien', 'ai sáng lập [NHOM]', L_, R_, Q_, None),
    ('thanh_vien', 'người sáng lập [NHOM] là ai', L_, R_, Q_, None),
    ('thanh_vien', '[NGUOI] rời [NHOM] năm nào', L_, H_, Q_, 'nam', 'NAM'),
    ('thanh_vien', '[NGUOI] rời nhóm nào', L_, X_, Q_, None, 'NHOM_NHAC'),
    ('thanh_vien', '[NGUOI] là cựu thành viên nhóm nào', L_, X_, Q_, None, 'NHOM_NHAC'),
]
AIP.ENDS.setdefault('gia_dinh', ('NGUOI', 'NGUOI'))

# ---- Luật đợt I (mỗi câu thuộc đúng một khoá đúng nghĩa) ----
# L10 câu quan hệ chung: hai neo, không động từ / danh từ quan hệ nào («[A] và [B] có quan hệ gì», «[A] với [B]?», «[A] là gì của [B]»)
#     là câu hỏi quan hệ chung (type quan_he, relation null) – không thuộc khoá cạnh nào, bỏ khỏi mọi khoá.
RE_CHUNG = re.compile(r'^\s*(?:cho (?:mình|tôi) (?:hỏi|biết)\s+)?\[[A-Z_]+\]\s+(?:và|với)\s+\[[A-Z_]+_2\]\s*'
                      r'(?:có\s+)?(?:quan hệ|liên quan)?\s*(?:gì|thế nào|ra sao|như thế nào)?(?:\s+(?:với nhau|của nhau))?\s*(?:không|vậy|nhỉ|à)?\s*\??\s*$'
                      r'|^\s*\[[A-Z_]+\]\s+là\s+gì\s+(?:của|với)\s+\[[A-Z_]+_2\]\s*\??\s*$', re.I)
# L5 thêm: dấu hiệu bắt buộc của khoá; câu thiếu dấu hiệu nhưng mang dấu hiệu của khoá kia thì CHUYỂN sang khoá kia, không thì bỏ.
_GD = (r'(?<!\w)(?:người thân|họ hàng|gia đình|người nhà|bà con|ruột thịt|anh|chị|em|con|cha|bố|mẹ|ông|bà|cháu|vợ|chồng|cưới|kết hôn|'
       r'hôn nhân|ly hôn|bạn đời|ông xã|bà xã|lấy(?! cảm)|nên duyên)(?!\w)')
_SOLO = r'solo|ra riêng|sự nghiệp riêng|hát riêng|đơn ca|độc lập|tách|một mình'
_HANG = r'hãng|label|công ty|imprint|\[CONG_TY\]|\[HANG_DIA\]'
CAN_I = {'gia_dinh': (_GD, None), 'tach_nhom_solo': (_SOLO, ('thanh_vien', r'rời|thôi|ra khỏi')),
         'lap_hang': (_HANG, ('thanh_vien', r'nhóm|ban nhạc|\[NHOM\]'))}


def luat_dot_i(k, s):
    """(hành động, khoá / lý do): ('giu', k) | ('chuyen', khoá mới) | ('bo', lý do)."""
    if RE_CHUNG.search(s):
        return 'bo', 'L10_cau_quan_he_chung'
    if k in CAN_I:
        can, chuyen = CAN_I[k]
        if not re.search(can, s, re.I):
            if chuyen and re.search(chuyen[1], s, re.I):
                return 'chuyen', chuyen[0]
            return 'bo', 'L5_thieu_dau_hieu_dot_i'
    return 'giu', k


def labels(s):
    return [m.group(1) for m in RE_NHAN.finditer(s)]


def node_type(lab):
    return NHAN_LOAI.get(lab, lab)


def lex_pseudo():
    """Cách nói của khoá giả (không có dữ liệu): dialogue.LEX với khoá relation_catalog.pseudo_key."""
    from app.core import dialogue as DLG
    from app.nlu import relation_catalog as RC
    return [(k, p) for k, p in DLG.LEX if RC.pseudo_key(k)]


def chieu_dong_tu(r):
    """Chiều suy từ vị trí neo / động từ (L7); None khi không kết luận được."""
    pats = CHIEU.get(r['khoa'])
    if not pats or r.get('so_neo') != 1:
        return None
    s = r['cau']
    hit = {d for d, ps in pats.items() if any(re.search(p, s, re.I) for p in ps)}
    return next(iter(hit)) if len(hit) == 1 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-vec', action='store_true')
    ap.add_argument('--ap-luat-moi', action='store_true',
                    help='không duyệt lại toàn kho (cần vector Vast): áp luật đợt I + thêm câu THEM còn thiếu lên tệp đã duyệt hiện có')
    a = ap.parse_args()
    if a.ap_luat_moi:
        return ap_luat_moi()
    from app.nlu import relation_catalog as RC
    et, nt = AIP.graph_facts()
    active = {e['khoa'] for e in RC.DANH_MUC if set(e['loai_canh']) & set(et)}
    works = {e['khoa'] for e in RC.DANH_MUC if any(et.get(t) for t in e['loai_canh'])}
    RC.dong_bo_cap_loai(edge_pairs())
    absent_types = {t for t in AIP.LABEL_OF if t not in nt}
    pseudo = lex_pseudo()
    from app.core import dialogue as DLG
    cues = [(RC.base_key(k2) or k2, p) for k2, p in DLG.LEX if (RC.base_key(k2) or k2) in active]   # L9: cách nói (LEX) của các khoá có cạnh
    src = json.loads(SRC.read_text(encoding='utf-8'))
    keep, drop = C.defaultdict(list), []

    def bo(r, k, why, **kw):
        drop.append({'cau': r['cau'], 'khoa': k, 'nguon': r.get('nguon'), 'chieu': r.get('chieu'), 'ly_do': why, **kw})

    rows = [(k, dict(r)) for k, rs in src['khoa'].items() for r in rs if r.get('cau')]
    for t in THEM:
        k, cau, phep, chieu, dang, ct = t[:6]
        r = AIP.row(k, cau, phep, chieu, dang, ct, t[6] if len(t) > 6 else None, 'tay_intl3')
        rows.append((k, r))
    seen = set()
    for k, r in rows:
        s = r['cau']
        if (k, s) in seen:
            bo(r, k, 'trung')
            continue
        seen.add((k, s))
        if r.get('linh_vuc') == 'vn':
            bo(r, k, 'L1_linh_vuc_vn')
            continue
        if k not in active:
            bo(r, k, 'L1_khoa_an')
            continue
        types = {node_type(re.sub(r'_2$', '', x)) for x in labels(s)} | {r.get('loai_dap_an')}
        if types & absent_types and k not in works:
            bo(r, k, 'L2_loai_nut_khong_co', loai=sorted(types & absent_types))
            continue
        if k in AIP.VN_SENSE and re.search(AIP.VN_SENSE[k], s, re.I):
            bo(r, k, 'L3_nghia_vn')
            continue
        ps = [pk for pk, p in pseudo if re.search(rf'(?<!\w)(?:{p})(?!\w)', s, re.I)]
        if ps:
            bo(r, k, 'L4_khoa_gia', khoa_gia=ps)
            continue
        if k in CAN and not re.search(CAN[k], s, re.I):
            bo(r, k, 'L5_thieu_dau_hieu')
            continue
        if k in CAM and re.search(CAM[k], s, re.I):
            bo(r, k, 'L5_dau_hieu_khoa_khac')
            continue
        act, val = luat_dot_i(k, s)
        if act == 'bo':
            bo(r, k, val)
            continue
        if act == 'chuyen':
            r['chuyen_tu'], k = k, val
            r['khoa'] = k
            if (k, s) in seen:
                continue
            seen.add((k, s))
        e = RC.CATALOG[k]
        labs = [node_type(re.sub(r'_2$', '', x)) for x in labels(s)]
        if r.get('so_neo') == 1 and labs and labs[0] and r.get('chieu') in ('xuoi', 'nguoc') and not e['doi_xung']:
            side = e['nguon'] if r['chieu'] == 'xuoi' else e['dich']
            if labs[0] not in side and not (labs[0] == 'NGUOI' and 'NHOM_NHAC' in side):
                bo(r, k, 'L6_loai_neo_sai_chieu', neo=labs[0])
                continue
        oth = [k2 for k2, p in cues if k2 != k and re.search(rf'(?<!\w)(?:{p})(?!\w)', s, re.I)]
        if oth and not any(k2 == k and re.search(rf'(?<!\w)(?:{p})(?!\w)', s, re.I) for k2, p in cues):
            r['_l9'] = sorted(set(oth))   # quyết ở bước phiếu: bỏ khi láng giềng cũng nghiêng về khoá đó
        cd = chieu_dong_tu({**r, 'khoa': k})
        if cd and r.get('chieu') in ('xuoi', 'nguoc') and cd != r['chieu']:
            bo(r, k, 'L7_sai_chieu', chieu_dung=cd)
            continue
        r.setdefault('cau_khong_dau', bo_dau(s))
        keep[k].append(r)

    lean_hand = []
    if not a.no_vec:
        from app.nlu import role_frame as RF
        from app.retrieval.vector_client import cos
        live = [(k, r) for k in sorted(keep) for r in keep[k]]
        texts = [RF.nhan_runtime(r['cau']) for _, r in live]
        vs = RF._embed_many(texts)
        if not vs:
            raise SystemExit('Không nhúng được (đường hầm vector VEC_REMOTE?) – chạy lại với --no-vec')
        grp = C.defaultdict(list)
        for i, t in enumerate(texts):
            grp[tuple(sorted(re.sub(r'_2$', '', x) for x in labels(t)))].append(i)
        gone = set()
        for idx in grp.values():
            keys = sorted({live[i][0] for i in idx})
            for i in idx:
                k, r = live[i]
                nb = sorted((j for j in idx if j != i and texts[j] != texts[i]), key=lambda j: -cos(vs[i], vs[j]))[:KNN_K]
                ph = C.Counter(live[j][0] for j in nb)
                r['tap_ung_vien'], r['phieu'] = keys, dict(ph.most_common())
                top, n_top = (ph.most_common(1) or [(k, 0)])[0]
                l9 = [k2 for k2 in r.pop('_l9', []) if ph.get(k2, 0) >= L9_MIN and ph.get(k, 0) < ph.get(k2, 0)]
                if l9:
                    gone.add(i)
                    bo(r, k, 'L9_dau_hieu_khoa_khac', khoa_kia=l9, phieu=dict(ph.most_common(3)))
                    continue
                if top != k and n_top >= LAN_MIN and ph.get(k, 0) <= CUNG_MAX:
                    if r.get('nguon') in HAND:
                        lean_hand.append((k, r['cau'], dict(ph.most_common(3))))
                    else:
                        gone.add(i)
                        bo(r, k, 'L8_lan_khoa_khac', phieu=dict(ph.most_common(3)))
        for i in gone:
            k, r = live[i]
            keep[k] = [x for x in keep[k] if x is not r]

    out = {'trang_thai': 'da_duyet_intl', 'tao_luc': time.strftime('%Y-%m-%d %H:%M'), 'nguon_kho': SRC.name,
           'ghi_chu': 'Kho cách nói che loại ĐÃ DUYỆT cho đồ thị quốc tế (scripts/duyet_cach_noi_intl.py, luật L1–L8 ở đầu script; đọc tay danh sách '
                      'bi_loai và lan_khoa_viet_tay). App intl đọc tệp này (role_frame.FILE_CHUA_DUYET); VN không đọc. Chạy lại sau mỗi lần nạp đồ thị.',
           'khoa_co_canh': sorted(active), 'khoa_co_tac_pham_tren_canh': sorted(works),
           'khoa': {k: keep[k] for k in sorted(keep)},
           'so_cau': {k: len(v) for k, v in sorted(keep.items())},
           'bi_loai': drop, 'lan_khoa_viet_tay': [{'khoa': k, 'cau': c, 'phieu': p} for k, c, p in lean_hand]}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print('giữ:', out['so_cau'], '| tổng', sum(out['so_cau'].values()))
    print('bỏ:', dict(C.Counter(d['ly_do'] for d in drop)))
    for d in drop:
        if d['ly_do'] not in ('L1_linh_vuc_vn', 'L1_khoa_an', 'trung'):
            print('   -', d['khoa'], '|', d['cau'], '|', d['chieu'], '|', d['ly_do'], {x: d[x] for x in d if x not in ('cau', 'khoa', 'nguon', 'chieu', 'ly_do')})
    print(f'câu viết tay lấn khoá khác (giữ, đọc tay): {len(lean_hand)}')
    for x in lean_hand:
        print('   ?', x)
    print('ghi', OUT)


def ap_luat_moi():
    """Áp luật đợt I lên kho đã duyệt đang dùng, giữ nguyên phiếu kNN của các câu cũ (bước L8/L9 cần vector chỉ có trên Vast)."""
    out = json.loads(OUT.read_text(encoding='utf-8'))
    keep, drop = C.defaultdict(list), out.get('bi_loai') or []
    n_bo, n_chuyen, n_them = C.Counter(), C.Counter(), C.Counter()
    seen = set()
    rows = [(k, r) for k, rs in out['khoa'].items() for r in rs]
    for t in THEM:
        k, cau, phep, chieu, dang, ct = t[:6]
        rows.append((k, AIP.row(k, cau, phep, chieu, dang, ct, t[6] if len(t) > 6 else None, 'tay_intl3')))
    old = {(k, r['cau']) for k, rs in out['khoa'].items() for r in rs}
    for k, r in rows:
        s = r['cau']
        if (k, s) in seen:
            continue
        act, val = luat_dot_i(k, s)
        if act == 'bo':
            drop.append({'cau': s, 'khoa': k, 'nguon': r.get('nguon'), 'chieu': r.get('chieu'), 'ly_do': val})
            n_bo[k] += 1
            seen.add((k, s))
            continue
        if act == 'chuyen':
            r = {**r, 'khoa': val, 'chuyen_tu': k}
            n_chuyen[f'{k}->{val}'] += 1
            seen.add((k, s))
            k = val
            if (k, s) in seen:
                continue
        if k in CAN and not re.search(CAN[k], s, re.I) or k in CAM and re.search(CAM[k], s, re.I):
            drop.append({'cau': s, 'khoa': k, 'nguon': r.get('nguon'), 'chieu': r.get('chieu'), 'ly_do': 'L5_dau_hieu'})
            continue
        seen.add((k, s))
        if (k, s) not in old and not r.get('chuyen_tu'):
            n_them[k] += 1
        r.setdefault('cau_khong_dau', bo_dau(s))
        keep[k].append(r)
    # mỗi câu chỉ ở một khoá: câu trùng chữ ở hai khoá còn sót → báo (đọc tay)
    by = C.defaultdict(list)
    for k, rs in keep.items():
        for r in rs:
            by[r['cau']].append(k)
    trung = {c: ks for c, ks in by.items() if len(ks) > 1}
    out.update({'tao_luc': time.strftime('%Y-%m-%d %H:%M'), 'khoa': {k: keep[k] for k in sorted(keep)},
                'so_cau': {k: len(v) for k, v in sorted(keep.items())}, 'bi_loai': drop,
                'dot_i': 'áp luật L10 / L5 đợt I + câu THEM đợt I (--ap-luat-moi), phiếu kNN của câu cũ giữ nguyên'})
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print('bỏ:', dict(n_bo), '| chuyển:', dict(n_chuyen), '| thêm:', dict(n_them))
    print('giữ:', out['so_cau'], '| tổng', sum(out['so_cau'].values()))
    print('câu trùng nhiều khoá:', trung)


if __name__ == '__main__':
    main()
