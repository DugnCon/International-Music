from app import domain as DOM
import json
import re
from app.core import dialogue as DLG
D = DLG.D
GROUP = {'danh_tinh': {'cot': ['ten_khai_sinh', 'nghe_danh', 'dan_toc', 'quoc_tich'], 'canh': {}}, 'sinh': {'cot': ['ngay_sinh', 'noi_sinh', 'que_quan', 'que_the_loai'], 'canh': {}}, 'mat': {'cot': ['ngay_mat', 'noi_mat'], 'canh': {}}, 'gia_dinh': {'cot': ['vo_chong', 'con', 'cha_me'], 'canh': {'NGUOI_THAN': '~'}}, 'nghe_su_nghiep': {'cot': ['nghe_nghiep', 'nam_hoat_dong', 'nhac_cu', 'tac_pham_noi_bat', 'thanh_vien_cu'], 'canh': {}}, 'hoc_van_danh_hieu': {'cot': ['hoc_van', 'danh_hieu'], 'canh': {}}, 'sang_tac': {'cot': [], 'canh': {'SANG_TAC': '~', 'SANG_TAC_BAI': '~', 'SANG_TAC_TIET_MUC': '~'}, 'theo_bai': True}, 'trinh_bay': {'cot': [], 'canh': {'TRINH_BAY': '~', 'BIEU_DIEN': '~', 'SAN_XUAT': '~'}, 'theo_bai': True}, 'hat_cung': {'cot': [], 'canh': {'SONG_CA': '~', 'HOP_CA': '~', 'BIEU_DIEN': '~'}, 'theo_bai': True}, 'lien_quan': {'cot': [], 'canh': {'HOP_TAC': '~'}}, 'giai_thuong': {'cot': ['danh_hieu'], 'canh': {'DOAT_GIAI': '~', 'DE_CU_GIAI': '~', 'DAT_GIAI_CUOC_THI': '~'}}, 'cuoc_thi': {'cot': [], 'canh': {'THAM_GIA_CUOC_THI': '~', 'DAT_GIAI_CUOC_THI': '~'}}, 'thay_tro': {'cot': [], 'canh': {'THAY_TRO': '~'}}, 'to_chuc': {'cot': ['hang', 'thanh_vien_cu'], 'canh': {'THANH_VIEN': '~', 'TRUC_THUOC': '~', 'CONG_TAC_TAI': '~', 'THUOC_HANG_DIA': '~'}}, 'the_loai': {'cot': ['the_loai'], 'canh': {'THUOC_DONG_NHAC': '~'}}, 'phat_hanh': {'cot': ['phat_hanh', 'hang', 'the_loai', 'thoi_luong', 'ngon_ngu'], 'canh': {'TRINH_BAY': '~', 'SANG_TAC_BAI': '~', 'THUOC_ALBUM': '~', 'CUA_BAI': '~', 'SAN_XUAT': '~'}, 'theo_bai': True}, 'gioi_thieu': {'cot': None, 'canh': None}, 'tieu_su': {'cot': None, 'canh': {}, 'doan': True}}
Y_GROUP = {'SONG_CA': 'hat_cung', 'HOP_CA': 'hat_cung', 'HOP_TAC': 'lien_quan', 'BIEU_DIEN': 'hat_cung', 'SANG_TAC': 'sang_tac', 'SANG_TAC_BAI': 'sang_tac', 'SANG_TAC_TIET_MUC': 'sang_tac', 'TRINH_BAY': 'trinh_bay', 'SAN_XUAT': 'trinh_bay', 'THUOC_ALBUM': 'phat_hanh', 'CUA_BAI': 'phat_hanh', 'THAY_TRO': 'thay_tro', 'NGUOI_THAN': 'gia_dinh', 'DOAT_GIAI': 'giai_thuong', 'DE_CU_GIAI': 'giai_thuong', 'THAM_GIA_CUOC_THI': 'cuoc_thi', 'DAT_GIAI_CUOC_THI': 'cuoc_thi', 'THANH_VIEN': 'to_chuc', 'TRUC_THUOC': 'to_chuc', 'CONG_TAC_TAI': 'to_chuc', 'THUOC_HANG_DIA': 'to_chuc', 'THUOC_DONG_NHAC': 'the_loai', 'ngay_sinh': 'sinh', 'noi_sinh': 'sinh', 'que_quan': 'sinh', 'ten_khai_sinh': 'danh_tinh', 'ten_that': 'danh_tinh', 'nghe_danh': 'danh_tinh', 'nghe_nghiep': 'nghe_su_nghiep', 'nghe': 'nghe_su_nghiep', 'nam_hoat_dong': 'nghe_su_nghiep', 'hien_tai': 'nghe_su_nghiep', 'nhac_cu': 'nghe_su_nghiep', 'noi_bat': 'nghe_su_nghiep', 'qua_doi': 'mat', 'hoc_van': 'hoc_van_danh_hieu', 'danh_hieu': 'hoc_van_danh_hieu', 'vo_chong': 'gia_dinh', 'con_cai': 'gia_dinh', 'cha_me': 'gia_dinh', 'phat_hanh': 'phat_hanh', 'gioi_thieu': 'gioi_thieu', 'tieu_su': 'tieu_su', 'tac_gia': 'sang_tac', 'sang_tac': 'sang_tac', 'nguoi_hat': 'trinh_bay', 'tac_pham': 'trinh_bay', 'hat_cung': 'hat_cung', 'hoc_tro': 'thay_tro', 'thay': 'thay_tro', 'nhom': 'to_chuc', 'cong_ty': 'to_chuc', 'hang_dia': 'to_chuc', 'giai': 'giai_thuong', 'cuoc_thi': 'cuoc_thi', 'vai_tro_cuoc_thi': 'cuoc_thi', 'dong_nhac': 'the_loai', 'gia_dinh': 'gia_dinh', 'san_xuat': 'trinh_bay', 'album': 'phat_hanh', 'dong_nghiep': 'hat_cung'}
P_EDGE = {'SANG_TAC': ['bai', 'nam_sang_tac', 'nam_sang_tac_khoang', 'nam_phat_hanh', 'nam_bieu_dien', 'chuong_trinh_bieu_dien', 'lien_khuc', 'dong_sang_tac', 'dong_tac_gia', 'nguoi_viet_loi', 'nguoi_tho'], 'SANG_TAC_BAI': ['nam_sang_tac', 'nam_sang_tac_khoang', 'nam_phat_hanh_bai', 'phan'], 'SANG_TAC_TIET_MUC': ['bai'], 'TRINH_BAY': ['nam_phat_hanh', 'nam'], 'BIEU_DIEN': ['chuong_trinh'], 'SONG_CA': ['hinh_thuc', 'bai', 'nam_phat_hanh', 'nam_bieu_dien', 'chuong_trinh_bieu_dien', 'lien_khuc'], 'HOP_CA': ['hinh_thuc', 'bai', 'nam_phat_hanh', 'nam_bieu_dien', 'chuong_trinh_bieu_dien', 'lien_khuc'], 'HOP_TAC': ['bai', 'nam_phat_hanh', 'nam_bieu_dien', 'chuong_trinh_bieu_dien'], 'DOAT_GIAI': ['cac_lan', 'nam', 'hang_muc'], 'DE_CU_GIAI': ['cac_lan', 'nam', 'hang_muc'], 'THAM_GIA_CUOC_THI': ['vai_tro', 'mua', 'nam', 'nam_trong_cau'], 'DAT_GIAI_CUOC_THI': ['thu_hang', 'mua', 'cac_lan', 'nam'], 'THAY_TRO': ['cuoc_thi', 'boi_canh'], 'THANH_VIEN': ['trang_thai', 'sang_lap'], 'TRUC_THUOC': ['trang_thai', 'tu_nam', 'den_nam', 'lich_su'], 'CONG_TAC_TAI': ['trang_thai', 'tu_nam', 'den_nam', 'lich_su'], 'NGUOI_THAN': ['quan_he'], 'SAN_XUAT': ['bai']}
LABEL_P = {'nam_phat_hanh': 'năm phát hành', 'nam_phat_hanh_bai': 'năm phát hành bài', 'nam_trong_cau': 'năm', 'nam_bieu_dien': 'năm biểu diễn', 'nam_sang_tac': 'năm sáng tác', 'nam_sang_tac_khoang': 'khoảng năm sáng tác', 'nam': 'năm', 'bai': DOM.NHAN_BAI, 'cac_lan': 'các lần', 'hang_muc': 'hạng mục', 'vai_tro': 'vai trò', 'trang_thai': 'trạng thái', 'tu_nam': 'từ năm', 'den_nam': 'đến năm', 'hinh_thuc': 'hình thức', 'chuong_trinh': 'chương trình', 'chuong_trinh_bieu_dien': 'chương trình biểu diễn', 'mua': 'mùa', 'thu_hang': 'thứ hạng', 'ghi_chu': 'ghi chú', 'cuoc_thi': 'cuộc thi', 'boi_canh': 'bối cảnh', 'quan_he': 'quan hệ', 'lich_su': 'lịch sử', 'dong_sang_tac': 'đồng sáng tác', 'dong_tac_gia': 'đồng tác giả', 'nguoi_viet_loi': 'lời', 'nguoi_tho': 'thơ', 'phan': 'phần'}
VALUE = {'thu_hang': {'quan_quan': 'quán quân', 'a_quan': 'á quân', 'hang_ba': 'hạng ba', 'top': 'vào top', 'giai_phu': 'giải phụ'}, 'vai_tro': {'thi_sinh': 'thí sinh', 'hlv': 'HLV (huấn luyện viên)', 'giam_khao': 'giám khảo', 'co_van': 'cố vấn', 'khach_moi': 'khách mời', 'dan_chuong_trinh': 'dẫn chương trình', 'mc': 'dẫn chương trình'}, 'hinh_thuc': {'song_ca': 'song ca', 'hop_ca': 'hợp ca', 'featuring': 'góp giọng (featuring)'}, 'trang_thai': {'dang': 'đang là thành viên', 'da_roi': 'đã rời nhóm', 'cuu': 'đã rời nhóm', 'ky': 'ký hợp đồng / trực thuộc', 'cham_dut': 'đã chấm dứt hợp đồng', 'cong_tac': 'cộng tác'}, 'quan_he': {'anh_chi_em': 'anh / chị / em (cùng nhà)', 'vo_chong': 'vợ chồng', 'cha_con': 'cha / mẹ – con', 'me_con': 'mẹ – con', 'cha_me_con': 'cha / mẹ – con', 'ho_hang': 'họ hàng', 'khac': 'họ hàng / người thân khác'}, 'boi_canh': {'cuoc_thi': 'trong cuộc thi', 'ngoai_cuoc_thi': 'ngoài cuộc thi'}, 'phan': {'phan_nhac': 'viết phần nhạc', 'phan_loi': 'viết phần lời', 'nhac': 'viết phần nhạc', 'loi': 'viết phần lời', 'ca_hai': 'viết cả nhạc và lời'}}
YES_NO = {'sang_lap': ('thành viên sáng lập', None), 'lien_khuc': ('trong liên khúc', None)}
LABEL_ATTR = {'cha': 'cha', 'me': 'mẹ', 'ten_khai_sinh': 'tên khai sinh', 'nghe_danh': 'nghệ danh', 'ngay_sinh': 'ngày sinh', 'noi_sinh': 'nơi sinh', 'que_quan': 'quê quán', 'que_the_loai': 'quê (thể loại)', 'ngay_mat': 'ngày mất', 'noi_mat': 'nơi mất', 'vo_chong': 'vợ / chồng', 'con': 'con', 'cha_me': 'cha mẹ', 'nghe_nghiep': 'nghề', 'nam_hoat_dong': 'năm hoạt động', 'hoc_van': 'học vấn', 'danh_hieu': 'danh hiệu', 'nhac_cu': 'nhạc cụ', 'tac_pham_noi_bat': 'tác phẩm nổi bật', 'the_loai': 'thể loại', 'dan_toc': 'dân tộc', 'quoc_tich': 'quốc tịch', 'hang': 'hãng', 'thanh_vien_cu': 'thành viên cũ', 'phat_hanh': 'phát hành', 'thoi_luong': 'thời lượng', 'ngon_ngu': 'ngôn ngữ'}
ORDER_COLUMN = ['ngay_sinh', 'noi_sinh', 'que_quan', 'que_the_loai', 'ten_khai_sinh', 'nghe_nghiep', 'nam_hoat_dong']
# cột gộp → các cột tách của nó (đồ thị quốc tế, intl/app_attributes.py: cha_me = cha (P22) ∪ me (P25)). Khi nút có cột tách thì
# các bảng liệt kê mọi cột tt_* chỉ nêu cột tách («cha: …», «mẹ: …»), không lặp lại cột gộp; nút không có cột tách giữ nguyên.
SPLIT_COLUMN = {'cha_me': ('cha', 'me')}


def drop_merged(cols):
    have = set(cols)
    return [c for c in cols if not (c in SPLIT_COLUMN and have & set(SPLIT_COLUMN[c]))]
BUDGET = {'gioi_thieu': {'moi_loai': 8, 'tong': 70, 'phu': 12}, 'khong_ro': {'moi_loai': 3, 'tong': 20, 'phu': 8}, 'co_khong': {'moi_loai': 8, 'tong': 16}, 'liet_ke': {'moi_loai': 40, 'tong': 120}, 'thuong': {'moi_loai': 40, 'tong': 60}}

def group_of(y):
    return Y_GROUP.get(y)

def asked_groups(q, rel_match=(), r0=None, separate=None):
    g = [group_of(r) for r in rel_match or []]
    pt = (r0 or {}).get('phan_tich') or {}
    g.append(group_of(pt.get('y_nghia')))
    for passage in (separate(q) if separate else []) or [q]:
        try:
            pl = DLG.rule_parse(passage)
        except Exception:
            continue
        g.append(group_of(pl.get('y_nghia')))
        for y in (pl.get('ds_yn') or [])[1:]:
            if y in DLG.TT_YN and y not in ('tieu_su', 'nam_hoat_dong', 'hien_tai') and (DLG.specificity(DLG.TT_YN[y][2], passage) > 0):
                g.append(group_of(y))
    return [x for x in dict.fromkeys(g) if x]

def columns(nhoms):
    if any((GROUP[n]['cot'] is None for n in nhoms)):
        return None
    return list(dict.fromkeys((c for n in nhoms for c in GROUP[n]['cot'])))

def edges(nhoms, yn=None):
    out = {}
    for n in nhoms:
        for t, h in (GROUP[n]['canh'] or {}).items():
            out[t] = h
    try:
        from app.nlu import relation_meaning as RM
        if yn in RM.MEANING and group_of(yn) in nhoms:
            ch = {}
            for t, h in RM.MEANING[yn][1]:
                ch[t] = h if t not in ch or ch[t] == h else '~'
            for t, h in ch.items():
                if t in out:
                    out[t] = h
    except Exception:
        pass
    return out

def _value(v):
    if isinstance(v, list):
        return ', '.join(map(str, v)) + (f' ({len(v)} lần)' if len(v) > 1 else '')
    if isinstance(v, str) and v.startswith('['):
        try:
            return ', '.join(map(str, json.loads(v.replace("'", '"'))))
        except Exception:
            return v
    return str(v)

def property_label(k):
    return LABEL_P.get(k) or k.replace('_', ' ')

def property_value(v, k=None):
    if k in YES_NO:
        return YES_NO[k][0] if v in (True, 'True', 'true', 1) else YES_NO[k][1] or ''
    vs = v if isinstance(v, list) else None
    if vs is None and isinstance(v, str) and v.startswith('['):
        try:
            vs = json.loads(v.replace("'", '"'))
        except Exception:
            vs = None
    table = VALUE.get(k, {})
    off = {m: c for d in VALUE.values() for m, c in d.items()}
    swap = lambda x: table.get(str(x)) or (off.get(str(x)) if re.fullmatch('[a-z]+(?:_[a-z]+)+', str(x)) else None) or (str(x).replace('_', ' ') if re.fullmatch('[a-z]+(?:_[a-z]+)+', str(x)) else str(x))
    if vs is not None:
        return ', '.join((swap(x) for x in vs if x not in (None, '')))
    g = _value(v)
    return swap(g) if g in table or re.fullmatch('[a-z]+(?:_[a-z]+)+', g or '') else g

def edge_details(t, pp):
    pp = dict(pp or {})
    try:
        times = json.loads(pp.get('lan_json') or 'null')
        times = times if isinstance(times, list) else [times] if times else []
        if times:
            pp['cac_lan'] = '; '.join((f'{x.get('nam') or '?'} {x.get('hang_muc') or ''}'.strip() for x in times if isinstance(x, dict)))
    except Exception:
        pass
    ph = []
    year_ = []
    for k in P_EDGE.get(t, []):
        v = pp.get(k)
        if v in (None, '', [], False, 'False'):
            continue
        if t == 'DOAT_GIAI' and k in ('nam', 'hang_muc') and pp.get('cac_lan'):
            continue
        if k in YEAR_MERGE:
            year_ += re.findall('(?<!\\d)(?:1[89]|20)\\d\\d(?!\\d)', str(v))
            continue
        if k == 'hinh_thuc' and (t, str(v)) in (('HOP_CA', 'hop_ca'), ('SONG_CA', 'song_ca')):
            continue
        g = property_value(v, k)
        if not g:
            continue
        if k == 'bai':
            g = re.sub('(?i)(?:^|;\\s*)[!|]?\\s*(?:scope|style|class|rowspan|colspan)\\s*=\\s*"[^"]*"\\s*\\|\\s*', '', g).strip(' "|!')
            ph.append(f'bài «{g}»')
        elif k in YES_NO or k == 'phan':
            ph.append(g)
        else:
            ph.append(f'{property_label(k)} {g}'.strip() if k != 'cac_lan' else g)
    if year_:
        ph.append('năm ' + ', '.join(str(n) for n in sorted({int(x) for x in year_})))
    return ', '.join(dict.fromkeys(ph))
YEAR_MERGE = ('nam', 'nam_phat_hanh', 'nam_phat_hanh_bai', 'nam_bieu_dien', 'nam_sang_tac', 'nam_trong_cau')
# đồ thị quốc tế: năm ghi trên các cạnh mới (nam / year) và năm vào – rời nhóm (tu_nam / den_nam) – để câu cặp / có-không («X vào
# nhóm Y năm nào», «X tách nhóm năm nào») nêu năm như câu danh sách
if DOM.INTL:
    P_EDGE.update({'SAN_XUAT_CHO': ['nam'], 'TRUYEN_CAM_HUNG': ['nam'], 'TRANH_CHAP_HANG': ['nam'], 'TACH_NHOM_SOLO': ['nam'], 'LAP_HANG': ['nam']})
    P_EDGE['THANH_VIEN'] = P_EDGE['THANH_VIEN'] + ['tu_nam', 'den_nam']

def attribute_lines(i, column_=None, label=None):
    n = D['q']('MATCH (a:Entity {node_id:$i}) RETURN properties(a) AS p', i=i)
    if not n:
        return []
    p = n[0]['p']
    has = [k[3:] for k in p if k.startswith('tt_') and k != 'tt_khac' and p.get(k)]
    if column_ is not None:
        has = [c for c in has if c in column_]
    has = drop_merged(has)
    has.sort(key=lambda c: (ORDER_COLUMN.index(c) if c in ORDER_COLUMN else len(ORDER_COLUMN), c))
    ph = [f'{LABEL_ATTR.get(c, c.replace('_', ' '))}: {DLG.clip(str(p['tt_' + c]), 200)}' for c in has]
    typ = DLG.describe(i).get('mo_ta') or ''
    name_val = label or DLG.orig(D['node'][i]['name'])
    if not ph and (not typ):
        return []
    return [f'{name_val} [{typ}]' + (' | ' + '; '.join(ph) if ph else '')]

def _canon_song(t):
    t = re.sub('(?i)^\\s*(?:lk|liên khúc)\\s*[:\\-]?\\s*', '', DLG.orig(str(t or ''))).strip(' «»"\'“”')
    return DLG.strip_accents(DLG.canon(t))

def song_events(x):
    nd = D['node'].get(x)
    if not nd:
        return []
    name_val = DLG.orig(nd['name'])
    keyname = _canon_song(name_val)
    out = []
    if not str(x).startswith('bai:'):
        rs = D['q']('MATCH (a)-[e]-(b:Entity {node_id:$x}) RETURN type(e) AS t, a.name AS a, properties(e) AS p', x=x) or []
        for r in rs:
            p = r['p'] or {}
            for k, typ in (('nam_phat_hanh_bai', 'phat_hanh'), ('nam_phat_hanh', 'phat_hanh'), ('nam', 'phat_hanh'), ('nam_sang_tac', 'sang_tac'), ('nam_sang_tac_khoang', 'sang_tac'), ('nam_bieu_dien', 'bieu_dien')):
                if p.get(k) and (not (k == 'nam' and r['t'] not in ('TRINH_BAY',))):
                    out.append({'loai': typ, 'nam': str(p[k]), 'canh': r['t'], 'nguoi': [DLG.orig(r['a'])], 'nguon': p.get('nguon_' + k) or '', 'khoang': k.endswith('khoang')})
        tt = D['q']('MATCH (a:Entity {node_id:$x}) RETURN a.tt_phat_hanh AS ph', x=x) or []
        if tt and tt[0].get('ph'):
            year_ = re.findall('(?<!\\d)(?:19|20)\\d\\d(?!\\d)', str(tt[0]['ph']))
            if year_:
                out.append({'loai': 'phat_hanh', 'nam': year_[0], 'canh': '', 'nguoi': [], 'nguon': 'hộp thông tin', 'khoang': False})
    for c in D.get('bai_canh', {}).get(x, []):
        rs = D['q'](f'MATCH (a:Entity {{node_id:$a}})-[e:{c['t']}]->(b:Entity {{node_id:$b}}) RETURN properties(e) AS p', a=c['a'], b=c['b']) or []
        for r in rs:
            p = r['p'] or {}
            if keyname not in {_canon_song(t) for t in (p['works'] if isinstance(p.get('works'), list) else re.split('\\s*[;/]\\s*|,\\s+', str(p.get('bai') or '')))}:
                continue
            ai = [DLG.orig(D['node'][c['a']]['name']), DLG.orig(D['node'][c['b']]['name'])]
            for k, typ in (('nam_phat_hanh', 'phat_hanh'), ('nam_sang_tac', 'sang_tac'), ('nam_sang_tac_khoang', 'sang_tac'), ('nam_bieu_dien', 'bieu_dien')):
                if p.get(k):
                    out.append({'loai': typ, 'nam': str(p[k]), 'canh': c['t'], 'nguoi': ai, 'nguon': p.get('nguon_' + k) or '', 'khoang': k.endswith('khoang'), 'chuong_trinh': p.get('chuong_trinh_bieu_dien') if typ == 'bieu_dien' else None})
    seen, kq = (set(), [])
    for s in out:
        k = (s['loai'], s['nam'], s['canh'], tuple(s['nguoi']))
        if k not in seen:
            seen.add(k)
            kq.append(s)
    return kq
ROLE_EDGE = {'SANG_TAC': '{0} viết, {1} hát', 'SONG_CA': '{0} và {1} hát', 'HOP_CA': '{0} và {1} hát', 'HOP_TAC': '{0} hợp tác với {1}', 'SANG_TAC_BAI': '{0} sáng tác', 'TRINH_BAY': '{0} trình bày', 'THUOC_ALBUM': '', 'SAN_XUAT': '{0} sản xuất'}
NAME_TYPE_YEAR = {'phat_hanh': 'phát hành', 'sang_tac': 'sáng tác', 'bieu_dien': 'biểu diễn'}

def describe_event(s):
    ai = ROLE_EDGE.get(s['canh'], '{0}').format(*s['nguoi'] + ['', '']).strip(' ,') if s['nguoi'] else ''
    return f'{NAME_TYPE_YEAR[s['loai']]} {('khoảng ' if s.get('khoang') else '')}năm {s['nam']}' + (f' trong {s['chuong_trinh']}' if s.get('chuong_trinh') else '') + (f' ({ai})' if ai else '')

def song_lines(x):
    name_val = DLG.orig(D['node'][x]['name']) if x in D['node'] else str(x)
    sk = song_events(x)
    has_person = {(s['loai'], s['nam']) for s in sk if s['nguoi']}
    sk = [s for s in sk if s['nguoi'] or (s['loai'], s['nam']) not in has_person]
    return [f'«{name_val}» | {describe_event(s)}' for s in sk][:12]
W = {'lex': 1.0, 'quan_he': 0.8, 'thuc_the': 1.2, 'rang_buoc': 0.6, 'nhom': 0.5}
THRESHOLD_RELATIVE = 0.35
K = {'co_khong': 4, 'thuong': 10, 'gioi_thieu': 10, 'liet_ke': 40, 'liet_ke_co_khung': 12}
_USE = None

def keywords(s):
    global _USE
    if _USE is None:
        _USE = {DLG.strip_accents(w) for w in DLG.STOP} | set('co khong la ai gi nao bao nhieu may cua va voi cho thi ma nhi nhe a oi vay the con di ban minh'.split())
    return {w for w in re.findall('[\\w\\-]+', DLG.strip_accents(DLG.canon(s or ''))) if len(w) > 1 and w not in _USE}

def group_of_type(t):
    if t == 'bai':
        return {n for n, v in GROUP.items() if v.get('theo_bai')}
    if t.startswith('tt:'):
        return {n for n, v in GROUP.items() if v['cot'] and t[3:] in v['cot']}
    return {n for n, v in GROUP.items() if v['canh'] and t in v['canh']}

def score_lines(cands, sentence, drop_name=(), relation=None, other=(), alias=(), head_new=(), nhoms=(), w=None):
    import math
    w = w or W
    drop = set().union(*[keywords(t) for t in drop_name]) if drop_name else set()
    q = keywords(sentence) - drop
    toks = [keywords(u['dong']) - drop for u in cands]
    n = max(1, len(cands))
    df = {}
    for tk in toks:
        for t in tk:
            df[t] = df.get(t, 0) + 1
    idf = lambda t: math.log(1 + n / (df.get(t, 0) + 0.5))
    tmpl = sum((idf(t) for t in q)) or 1.0
    name_k = [DLG.strip_accents(DLG.canon(x)) for x in alias if x]
    new = [DLG.strip_accents(DLG.canon(x)) for x in head_new if x]
    nh = set(nhoms or ())
    score_, ct = ([], [])
    for u, tk in zip(cands, toks):
        db = DLG.strip_accents(DLG.canon(u['dong']))
        c = {'lex': sum((idf(t) for t in q & tk)) / tmpl, 'quan_he': (relation or {}).get(u['t'], 0.0), 'thuc_the': 1.0 if u.get('b') and u['b'] in other or any((x and x in db and (x not in DLG.strip_accents(DLG.canon(str(u.get('chu_ten') or '')))) for x in name_k)) else 0.0, 'rang_buoc': sum((1 for x in new if x in db)) / len(new) if new else 0.0, 'nhom': 1.0 if group_of_type(u['t']) & nh else 0.0}
        score_.append(sum((w[k] * v for k, v in c.items())))
        ct.append(c)
    return (score_, ct)

def pick_lines(cands, score_, k, threshold=THRESHOLD_RELATIVE, keep_new_text=()):
    if not cands:
        return []
    order = sorted(range(len(cands)), key=lambda j: -score_[j])
    high = score_[order[0]]
    pick = [j for j in order if score_[j] > 0 and score_[j] >= threshold * high][:k]
    for x in keep_new_text:
        if not any((cands[j]['chu'] == x for j in pick)):
            good = next((j for j in order if cands[j]['chu'] == x and score_[j] > 0), None)
            if good is not None:
                pick.append(good)
    return sorted(set(pick), key=lambda j: -score_[j])

def win_years(p):
    out = set()
    try:
        times = json.loads((p or {}).get('lan_json') or 'null')
        for x in times if isinstance(times, list) else [times] if times else []:
            if isinstance(x, dict) and x.get('nam'):
                out.add(str(x['nam'])[:4])
    except Exception:
        pass
    for k in ('nam', 'nam_trong_cau'):
        v = (p or {}).get(k)
        for y in v if isinstance(v, list) else [v] if v else []:
            out.add(str(y)[:4])
    return {y for y in out if re.fullmatch('(?:19|20)\\d\\d', y)}

def drop_conflicting_years(p_join, year_win):
    if not year_win:
        return p_join
    p = dict(p_join or {})
    for k in ('nam', 'nam_trong_cau'):
        v = p.get(k)
        ys = {str(y)[:4] for y in (v if isinstance(v, list) else [v] if v else [])}
        if ys and (not ys & year_win):
            p.pop(k, None)
    return p
