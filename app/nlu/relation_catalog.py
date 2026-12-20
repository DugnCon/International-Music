from app import domain as DOM
from app.nlu import type_nouns as TN
PERSON = frozenset({'NGUOI', 'NHOM_NHAC'})
WORK = frozenset({'BAI_HAT', 'ALBUM', 'TIET_MUC'})


P = ('NGUOI', 'NHOM_NHAC')


def _pairs(srcs, dsts):
    return [(a, b) for a in srcs for b in dsts]


def K(khoa, loai_canh, cap_loai, vai_nguon, vai_dich, duong, doi_xung=False, rang_buoc_cho_phep=(), thuoc_tinh_bo_sung=(), mo_ta='', ho=None, luon_ap=False, nhom_duong=(), cap_canh_ghep=None):
    return {'khoa': khoa, 'loai_canh': list(loai_canh), 'cap_loai': list(cap_loai), 'vai_nguon': vai_nguon, 'vai_dich': vai_dich, 'doi_xung': doi_xung,
            'rang_buoc_cho_phep': list(rang_buoc_cho_phep), 'thuoc_tinh_bo_sung': list(thuoc_tinh_bo_sung), 'duong': duong, 'mo_ta': mo_ta, 'ho': ho or khoa,
            'luon_ap': luon_ap, 'nhom_duong': list(nhom_duong), 'cap_canh_ghep': cap_canh_ghep or {}}


def T(cot, ben, loai, nhan, hoi=None, khop_canh=(), loc_canh=None):
    return {'cot': cot, 'ben': ben, 'loai': loai, 'nhan': nhan, 'hoi': hoi or cot, 'khop_canh': tuple(khop_canh), 'loc_canh': loc_canh or {}}


CHI_TIET_TEN = {'bai': (DOM.NHAN_BAI, ('BAI_HAT',)), 'album': ('album', ('ALBUM',)), 'nam': ('năm', ('NAM',)), 'mua': ('mùa', ('MUA',)),
                'chuong_trinh': ('chương trình', ('CUOC_THI',)), 'cuoc_thi': ('cuộc thi', ('CUOC_THI',)), 'vai_tro': ('vai trò', ('VAI_TRO',)),
                'thu_hang': ('thứ hạng', ('THU_HANG', 'GIAI_THUONG')), 'hang_muc': ('hạng mục', ('GIAI_THUONG',)), 'nhom': ('nhóm', ('NHOM_NHAC',)),
                'quan_he': ('quan hệ', ('QUAN_HE',)), 'trang_thai': ('trạng thái', ()), 'khia_canh': ('khía cạnh', ())}
LOAI_TAC_PHAM = ('BAI_HAT', 'TIET_MUC', 'ALBUM')
CANH_BANG_CHUNG = ('evidence', 'provenance_json', 'trich')


def C(ten, nguon, truy_van):
    nhan, dap_an = CHI_TIET_TEN[ten]
    return {'ten': ten, 'nguon': nguon, 'truy_van': truy_van, 'nhan': nhan, 'dap_an': dap_an}


def D_(mau, loai=LOAI_TAC_PHAM):
    return {'mau': mau, 'loai': list(loai)}


BC = {'thuoc_tinh': list(CANH_BANG_CHUNG), 'loai': list(LOAI_TAC_PHAM)}
NAM_CANH = ['nam_phat_hanh', 'nam_bieu_dien', 'nam_sang_tac', 'nam', 'nam_trong_cau', 'nam_phat_hanh_bai', 'tu_nam', 'lan_json:nam', 'nam_nut', 'year', 'tu']  # year / tu: cạnh đồ thị quốc tế
# 'works' (list on edges of the international graph) is read as the same detail as 'bai' (title string of the Vietnamese graph)
CHI_TIET = {
    'trinh_bay': [C('nam', 'thuoc_tinh', NAM_CANH), C('album', 'thuoc_tinh', ['album']), C('album', 'duong', D_('(b)-[:THUOC_ALBUM]->(w)', ['ALBUM'])),
                  C('chuong_trinh', 'thuoc_tinh', ['chuong_trinh', 'chuong_trinh_bieu_dien'])],
    'sang_tac_bai': [C('nam', 'thuoc_tinh', NAM_CANH), C('album', 'thuoc_tinh', ['album'])],
    'viet_cho': [C('bai', 'thuoc_tinh', ['bai', 'bai_lien_khuc', 'works']), C('bai', 'duong', D_('(a)-[:SANG_TAC_BAI]->(w)<-[:TRINH_BAY]-(b)')),
                 C('bai', 'bang_chung', BC), C('nam', 'thuoc_tinh', NAM_CANH), C('chuong_trinh', 'thuoc_tinh', ['chuong_trinh_bieu_dien'])],
    'hat_cung': [C('bai', 'thuoc_tinh', ['bai', 'bai_lien_khuc']), C('bai', 'duong', D_('(a)-[:TRINH_BAY|BIEU_DIEN]->(w)<-[:TRINH_BAY|BIEU_DIEN]-(b)')),
                 C('bai', 'bang_chung', BC), C('nam', 'thuoc_tinh', NAM_CANH), C('chuong_trinh', 'thuoc_tinh', ['chuong_trinh_bieu_dien'])],
    'hop_tac': [C('bai', 'bang_chung', BC)],
    'thay_tro': [C('cuoc_thi', 'thuoc_tinh', ['cuoc_thi']), C('cuoc_thi', 'duong', D_('(a)-[:THAM_GIA_CUOC_THI]->(w)<-[:THAM_GIA_CUOC_THI|DAT_GIAI_CUOC_THI]-(b)', ['CUOC_THI'])),
                 C('mua', 'thuoc_tinh', ['mua', 'cuoc_thi']), C('nam', 'thuoc_tinh', NAM_CANH)],
    'thanh_vien': [C('trang_thai', 'thuoc_tinh', ['trang_thai']), C('nam', 'thuoc_tinh', NAM_CANH)],
    'cung_nhom': [C('nhom', 'duong', D_('(a)-[:THANH_VIEN]->(w)<-[:THANH_VIEN]-(b)', ['NHOM_NHAC']))],
    'cong_ty': [C('trang_thai', 'thuoc_tinh', ['trang_thai']), C('nam', 'thuoc_tinh', NAM_CANH)],
    'hang_dia': [C('album', 'duong', D_('(a)-[:TRINH_BAY]->(w)-[:THUOC_HANG_DIA]->(b)', ['ALBUM', 'BAI_HAT'])), C('nam', 'thuoc_tinh', NAM_CANH)],
    'giai': [C('hang_muc', 'thuoc_tinh', ['hang_muc', 'lan_json:hang_muc']), C('nam', 'thuoc_tinh', NAM_CANH), C('bai', 'thuoc_tinh', ['lan_json:tac_pham'])],
    'cuoc_thi': [C('vai_tro', 'thuoc_tinh', ['vai_tro']), C('mua', 'thuoc_tinh', ['mua']), C('nam', 'thuoc_tinh', NAM_CANH + ['@nam_theo_mua']),
                 C('thu_hang', 'thuoc_tinh', ['thu_hang', 'lan_json:hang_muc'])],
    'dong_nhac': [],
    'gia_dinh': [C('quan_he', 'thuoc_tinh', ['quan_he'])],
    'san_xuat': [C('bai', 'thuoc_tinh', ['bai', 'works']), C('bai', 'duong', D_('(a)-[:SAN_XUAT]->(w)<-[:TRINH_BAY]-(b)')), C('nam', 'thuoc_tinh', NAM_CANH)],
    'album': [C('nam', 'thuoc_tinh', ['nam_nut'])],
    'truyen_cam_hung': [C('nam', 'thuoc_tinh', NAM_CANH), C('khia_canh', 'thuoc_tinh', ['detail'])],
    'tranh_chap_hang': [C('nam', 'thuoc_tinh', NAM_CANH)],
    'tach_nhom_solo': [C('nam', 'thuoc_tinh', NAM_CANH)],
    'lap_hang': [C('nam', 'thuoc_tinh', NAM_CANH)],
}
DUONG_MAC_DINH = D_('(a)-[r1]-(w)-[r2]-(b)')
CAU_CHI_TIET = ('bai', 'album', 'nam', 'mua')
CAU_LOAI = {'bai': ('BAI_HAT', 'TIET_MUC'), 'album': ('ALBUM',)}


# đồ thị quốc tế ghi năm vào / rời nhóm, năm ký hãng, năm sản xuất trên cạnh → lọc được theo năm (VN giữ như cũ)
_NAM_INTL = ['nam'] if DOM.INTL else []
DANH_MUC = [
    K('trinh_bay', ['TRINH_BAY', 'BIEU_DIEN', 'CUA_BAI'], _pairs(P, ('BAI_HAT', 'ALBUM', 'TIET_MUC')) + [('NGUOI', 'SU_KIEN')], 'nguoi_hat', 'tac_pham',
      [[('TRINH_BAY', '>')], [('BIEU_DIEN', '>')], [('BIEU_DIEN', '>'), ('CUA_BAI', '>')]], rang_buoc_cho_phep=['nam'],
      mo_ta='người hát → bài / album / tiết mục (phân biệt bằng loại đáp án); qua tiết mục → bài gốc',
      cap_canh_ghep={'CUA_BAI': [('TIET_MUC', 'BAI_HAT')]},
      nhom_duong=[(('TRINH_BAY',), 'trình bày'), (('BIEU_DIEN', 'CUA_BAI'), 'biểu diễn trong tiết mục'), (('BIEU_DIEN',), 'biểu diễn')]),
    K('sang_tac_bai', ['SANG_TAC_BAI', 'SANG_TAC_TIET_MUC'], _pairs(P, ('BAI_HAT',)) + [('NGUOI', 'TIET_MUC')], 'nguoi_viet', 'bai',
      [[('SANG_TAC_BAI', '>')], [('SANG_TAC_TIET_MUC', '>')]], rang_buoc_cho_phep=['nam'], mo_ta='người sáng tác → bài hát / tiết mục', ho='sang_tac', luon_ap=True),
    K('viet_cho', ['SANG_TAC', 'SANG_TAC_BAI', 'TRINH_BAY'], _pairs(P, P), 'nguoi_viet', 'nguoi_duoc_viet',
      [[('SANG_TAC', '>')], [('SANG_TAC_BAI', '>'), ('TRINH_BAY', '<')]], rang_buoc_cho_phep=['nam'], mo_ta='người viết bài → người hát bài đó', ho='sang_tac'),
    K('hat_cung', ['SONG_CA', 'HOP_CA'], _pairs(P, P), 'nguoi_1', 'nguoi_2', [[('SONG_CA', '~')], [('HOP_CA', '~')]], doi_xung=True,
      rang_buoc_cho_phep=['nam'], mo_ta='hai người hát chung'),
    K('hop_tac', ['HOP_TAC'], _pairs(P, P), 'ben_1', 'ben_2', [[('HOP_TAC', '~')]], doi_xung=True, mo_ta='hợp tác (theo hộp thông tin)'),
    K('thay_tro', ['THAY_TRO'], [('NGUOI', 'NGUOI'), ('NGUOI', 'NHOM_NHAC')], 'thay', 'hoc_tro', [[('THAY_TRO', '>')]],
      rang_buoc_cho_phep=['cuoc_thi', 'mua'], mo_ta='thầy / HLV → học trò / thí sinh'),
    # TACH_NHOM_SOLO (người rời nhóm để hát solo, đồ thị quốc tế) = từng là thành viên: tính vào thành viên (cũ)
    K('thanh_vien', ['THANH_VIEN', 'TACH_NHOM_SOLO'], [('NGUOI', 'NHOM_NHAC')], 'thanh_vien', 'nhom', [[('THANH_VIEN', '>')], [('TACH_NHOM_SOLO', '>')]], rang_buoc_cho_phep=['trang_thai'] + _NAM_INTL,
      thuoc_tinh_bo_sung=[T('thanh_vien_cu', 'dich', P, 'thành viên cũ', loc_canh={'trang_thai': 'da_roi'})], mo_ta='người → nhóm nhạc'),
    K('cung_nhom', ['THANH_VIEN'], [('NGUOI', 'NGUOI')], 'nguoi_1', 'nguoi_2', [[('THANH_VIEN', '>'), ('THANH_VIEN', '<')]], doi_xung=True,
      mo_ta='người → người cùng nhóm nhạc', luon_ap=True),
    K('cong_ty', ['TRUC_THUOC', 'CONG_TAC_TAI'], _pairs(P, ('CONG_TY',)), 'nghe_si', 'cong_ty', [[('TRUC_THUOC', '>')], [('CONG_TAC_TAI', '>')]],
      rang_buoc_cho_phep=['trang_thai'] + _NAM_INTL, mo_ta='nghệ sĩ → công ty / trung tâm', luon_ap=True),
    K('hang_dia', ['THUOC_HANG_DIA'], _pairs(P + ('BAI_HAT', 'ALBUM'), ('CONG_TY',)), 'nghe_si', 'hang_dia', [[('THUOC_HANG_DIA', '>')]],
      thuoc_tinh_bo_sung=[T('hang', 'nguon', ('CONG_TY',), 'hãng', khop_canh=('*',))], mo_ta='nghệ sĩ / tác phẩm → hãng đĩa', luon_ap=True),
    K('giai', ['DOAT_GIAI', 'DE_CU_GIAI'], _pairs(P, ('GIAI_THUONG',)), 'nguoi_nhan', 'giai', [[('DOAT_GIAI', '>')], [('DE_CU_GIAI', '>')]],
      rang_buoc_cho_phep=['nam'], mo_ta='nghệ sĩ → giải thưởng'),
    K('cuoc_thi', ['THAM_GIA_CUOC_THI', 'DAT_GIAI_CUOC_THI'], _pairs(P, ('CUOC_THI',)), 'nguoi', 'cuoc_thi',
      [[('THAM_GIA_CUOC_THI', '>')], [('DAT_GIAI_CUOC_THI', '>')]], rang_buoc_cho_phep=['vai_tro', 'mua', 'thu_hang', 'nam'],
      mo_ta='nghệ sĩ → cuộc thi (vai: giám khảo / HLV / thí sinh, mùa, thứ hạng)'),
    K('dong_nhac', ['THUOC_DONG_NHAC'], _pairs(P + ('BAI_HAT', 'ALBUM'), ('DONG_NHAC',)), 'nghe_si', 'dong_nhac', [[('THUOC_DONG_NHAC', '>')]],
      mo_ta='nghệ sĩ / tác phẩm → dòng nhạc'),
    K('gia_dinh', ['NGUOI_THAN'], [('NGUOI', 'NGUOI')], 'nguoi_1', 'nguoi_2', [[('NGUOI_THAN', '~')]], doi_xung=True,
      thuoc_tinh_bo_sung=[T('vo_chong', '*', ('NGUOI',), 'vợ / chồng', khop_canh=('vợ', 'chồng')), T('con', '*', ('NGUOI',), 'con', hoi='con_cai', khop_canh=('con',)),
                          T('cha_me', '*', ('NGUOI',), 'cha / mẹ', khop_canh=('cha', 'mẹ', 'bố')), T('nguoi_than', '*', ('NGUOI',), 'người thân', khop_canh=('*',))],
      mo_ta='người thân', luon_ap=True),
    K('san_xuat', ['SAN_XUAT', 'SAN_XUAT_CHO', 'TRINH_BAY'], _pairs(P, ('BAI_HAT', 'ALBUM')) + [('NGUOI', 'NGUOI')], 'nha_san_xuat', 'san_pham',
      [[('SAN_XUAT', '>')], [('SAN_XUAT_CHO', '>')], [('SAN_XUAT', '>'), ('TRINH_BAY', '<')]], rang_buoc_cho_phep=_NAM_INTL, mo_ta='nhà sản xuất → tác phẩm / nghệ sĩ'),
    K('album', ['THUOC_ALBUM'], [('BAI_HAT', 'ALBUM')], 'bai', 'album', [[('THUOC_ALBUM', '>')]], mo_ta='bài hát → album'),
    # Đồ thị quốc tế: chiều cạnh TRUYEN_CAM_HUNG là A → B = A chịu ảnh hưởng / lấy cảm hứng từ B (nguồn = người chịu ảnh hưởng).
    K('truyen_cam_hung', ['TRUYEN_CAM_HUNG'], _pairs(P, P), 'nguoi_chiu_anh_huong', 'nguon_cam_hung', [[('TRUYEN_CAM_HUNG', '>')]],
      rang_buoc_cho_phep=['nam'], mo_ta='nghệ sĩ A chịu ảnh hưởng / lấy cảm hứng từ nghệ sĩ B (A → B)'),
    K('tranh_chap_hang', ['TRANH_CHAP_HANG'], _pairs(P, ('CONG_TY',)), 'nghe_si', 'hang_dia', [[('TRANH_CHAP_HANG', '>')]],
      rang_buoc_cho_phep=['nam'], mo_ta='nghệ sĩ → hãng đĩa / hãng thu âm từng tranh chấp, kiện tụng (bản quyền, hợp đồng)'),
    K('tach_nhom_solo', ['TACH_NHOM_SOLO'], [('NGUOI', 'NHOM_NHAC')], 'nguoi_tach', 'nhom', [[('TACH_NHOM_SOLO', '>')]],
      rang_buoc_cho_phep=['nam'], mo_ta='người rời nhóm để hoạt động solo → nhóm cũ (kèm năm)'),
    K('lap_hang', ['LAP_HANG'], _pairs(P, ('CONG_TY',)), 'nguoi_lap', 'hang_dia', [[('LAP_HANG', '>')]],
      rang_buoc_cho_phep=['nam'], mo_ta='nghệ sĩ → hãng đĩa do mình thành lập (kèm năm)'),
]
for _e in DANH_MUC:
    _e['nguon'] = frozenset(a for a, _ in _e['cap_loai'])
    _e['dich'] = frozenset(b for _, b in _e['cap_loai'])
    if _e['doi_xung']:
        _e['nguon'] = _e['dich'] = _e['nguon'] | _e['dich']
    _e['rang_buoc'] = _e['rang_buoc_cho_phep']
    _e['chi_tiet'] = list(CHI_TIET.get(_e['khoa'], []))
    hai_nguoi = all(a in PERSON and b in PERSON for a, b in _e['cap_loai'])
    if hai_nguoi and not any(c['ten'] == 'bai' and c['nguon'] == 'duong' for c in _e['chi_tiet']) and _e['khoa'] != 'cung_nhom':
        _e['chi_tiet'].append({**C('bai', 'duong', DUONG_MAC_DINH), 'mac_dinh': True})
    # Dự phòng cuối, sau mọi nguồn đã khai báo: câu đồng nhắc (A, B) trong bảng dựng sẵn data/cau_dong_nhac.sqlite.
    _e['chi_tiet'] += [C(t, 'cau', {'loai': list(CAU_LOAI.get(t, ()))}) for t in dict.fromkeys(c['ten'] for c in _e['chi_tiet']) if t in CAU_CHI_TIET]
CATALOG = {e['khoa']: e for e in DANH_MUC}
PHEP = {
    'lay_hop': {'khoa': ['hat_cung', 'viet_cho', 'thay_tro', 'san_xuat', 'hop_tac', 'cung_nhom'], 'nhan_cu': 'dong_nghiep',
                'mo_ta': 'hợp tác / làm việc nói chung = hợp các khoá người–người'},
    'rang_buoc_vai': {'khoa': 'cuoc_thi', 'rang_buoc': 'vai_tro', 'nhan_cu': 'vai_tro_cuoc_thi', 'mo_ta': 'cuoc_thi + ràng buộc vai trên thuộc tính cạnh'},
    'canh_giua': {'qua': 'BAI_HAT', 'nhan_cu': 'lam_chung_bai', 'mo_ta': 'bài chung giữa A và B'},
}
PHEP_CU = {v['nhan_cu']: k for k, v in PHEP.items()}
COT_HOI = {t['hoi']: (k, t) for k, e in CATALOG.items() for t in e['thuoc_tinh_bo_sung']}
ALIAS = {'sang_tac': 'viet_cho', 'so_huu_album': 'trinh_bay'}
CHO_QUYET_DINH = set()
TAP_NEO = frozenset({'DONG_NHAC', 'CUOC_THI', 'CONG_TY', 'NHOM_NHAC', 'GIAI_THUONG'})
DUONG_TIET_MUC = 'CUA_BAI'
BO_QUA = {'THUOC_CONG_DONG'}
DUONG_GHEP = ('cung_nhom', 'lam_chung_bai')


def lay_hop_edges():
    out = {}
    for k in PHEP['lay_hop']['khoa']:
        for path in CATALOG[k]['duong']:
            if len(path) == 1:
                t, d = path[0]
                if d == '~':
                    out[(t, '~')] = 1
                else:
                    out[(t, '>')] = out[(t, '<')] = 1
    return list(out)


def khoa_cua_canh(rel, ta, tb):
    for e in DANH_MUC:
        if [rel] in [[t for t, _ in p] for p in e['duong']] and ((ta, tb) in e['cap_loai'] or (e['doi_xung'] and (tb, ta) in e['cap_loai'])):
            return e['khoa'], True
        if [rel] in [[t for t, _ in p] for p in e['duong']] and (tb, ta) in e['cap_loai']:
            return e['khoa'], False
    return None, None


def chi_tiet_hoi(key, loai_dap_an):
    e = CATALOG.get(base_key(key) or key) or {}
    return next((c['ten'] for c in e.get('chi_tiet') or [] if loai_dap_an in c['dap_an']), None)


def chua_thuoc_khoa(edge_types):
    have = {t for e in DANH_MUC for t in e['loai_canh']}
    return sorted(set(edge_types) - have - BO_QUA - CHO_QUYET_DINH)


KHOA_AN = set()


def an_khoa_khong_canh(edge_types):
    """Ẩn các khoá danh mục không có cạnh nào trong đồ thị đang nạp (vd. đồ thị quốc tế không có bài hát / cuộc thi / giải).
    Khoá ẩn vẫn nằm trong CATALOG (truy vấn trả rỗng, không vỡ chỗ tra trực tiếp) nhưng bị loại khỏi PHEP['lay_hop'] và KHOA_AN
    cho tầng hiểu câu (role_frame / relation_meaning) gỡ khỏi từ vựng LLM và kho vector."""
    have = set(edge_types or ())
    if not have:
        return set()
    KHOA_AN.clear()
    KHOA_AN.update(e['khoa'] for e in DANH_MUC if not (set(e['loai_canh']) & have))
    PHEP['lay_hop']['khoa'] = [k for k in PHEP['lay_hop']['khoa'] if k not in KHOA_AN]
    return set(KHOA_AN)


def dong_bo_cap_loai(pairs):
    """Bổ sung vào cap_loai của mỗi khoá các cặp loại nút (nguồn, đích) mà đồ thị đang nạp thực có trên các cạnh một bước của khoá đó
    (vd. đồ thị quốc tế: SAN_XUAT_CHO người → nhóm nhạc). Thiếu cặp thì side_of đoán sai vế được hỏi (hỏi «ai sản xuất cho nhóm X» thành
    «nhóm X sản xuất cho ai»). pairs: {(loại cạnh, loại nguồn, loại đích)}. Trả danh sách (khoá, cặp thêm)."""
    added = []
    for e in DANH_MUC:
        one = {p[0][0] for p in e['duong'] if len(p) == 1 and p[0][1] == '>'}
        for t, ta, tb in sorted(pairs or ()):
            if t in one and (ta, tb) not in e['cap_loai'] and ta and tb:
                e['cap_loai'].append((ta, tb))
                added.append((e['khoa'], (ta, tb)))
        e['nguon'] = frozenset(a for a, _ in e['cap_loai'])
        e['dich'] = frozenset(b for _, b in e['cap_loai'])
        if e['doi_xung']:
            e['nguon'] = e['dich'] = e['nguon'] | e['dich']
    return added


# Khoá thay thế khi khoá bị ẩn (đồ thị đang nạp không có loại cạnh của nó, vd. đồ thị quốc tế không có SONG_CA / SANG_TAC_BAI):
# câu hỏi được trả lời bằng quan hệ gần nghĩa nhất mà đồ thị có, kèm câu báo rõ là chưa có dữ liệu loại đó – thay vì lấy khoá gần nhất
# theo vector (dễ ra người thân / chiều ngược). 'nguoi' = câu hỏi về người / nhóm, 'bai' = câu nêu tên một bài (nút bài lấy từ tác phẩm
# trên cạnh). 'nhan' = tên loại dữ liệu còn thiếu để báo cho người dùng.
#
# Giá trị bắt đầu bằng '@' là chế độ trả lời, không phải khoá thay (frame_check 2.2 gắn x['khoa_an'], pipeline.hidden_key_tier1 trả lời):
#   '@bao'           = KHÔNG đổi sang quan hệ khác: nói rõ dữ liệu chưa có loại này (kèm dữ kiện liên quan nếu có, ghi rõ là quan hệ khác);
#   '@tac_pham_canh' = liệt kê tác phẩm ghi trên các cạnh viết bài / sản xuất của người đó (cả hai chiều, ghi rõ từng chiều),
#                      hoặc nói chưa có dữ liệu.
THAY_KHI_AN = {
    'hat_cung': {'nguoi': 'dong_nghiep', 'nhan': 'song ca / hát cùng'},
    'sang_tac_bai': {'nguoi': 'viet_cho', 'bai': 'tac_gia'},  # tác phẩm đọc từ cạnh viết bài: trả lời thẳng, không cần câu báo
    'trinh_bay': {'nguoi': '@tac_pham_canh', 'bai': '@bao', 'nhan': 'người trình bày (ca sĩ hát)'},
    'giai': {'nguoi': '@bao', 'nhan': 'giải thưởng'},
    'cuoc_thi': {'nguoi': '@bao', 'nhan': 'cuộc thi / chương trình thi'},
    'thay_tro': {'nguoi': '@bao', 'nhan': 'quan hệ thầy trò / huấn luyện viên'},
    'album': {'nguoi': '@tac_pham_canh', 'bai': '@bao', 'nhan': 'thông tin album (bài nào thuộc album nào)'},
    'hang_dia': {'nguoi': 'cong_ty'},  # đồ thị quốc tế: hãng đĩa ghi bằng cạnh TRUC_THUOC → CONG_TY
}


# Khoá GIẢ (không có trong CATALOG, chỉ có cách nói trong dialogue.LEX): những cách nói mà đồ thị quốc tế không có dữ liệu (cover, featuring,
# công ty quản lý). Trả lời như khoá ẩn chế độ '@bao' (nói rõ chưa có dữ liệu loại đó, KHÔNG trả lời «Chưa» như thể đã kiểm), rồi nêu quan hệ
# gần nhất 'gan' và ghi rõ đó là quan hệ khác – cùng mẫu với song ca ở trên.
if DOM.INTL:
    THAY_KHI_AN.update({
        'cover': {'nguoi': '@bao', 'nhan': 'bản cover (ai hát lại bài của ai)'},   # không có quan hệ gần nghĩa: viết bài ≠ hát lại
        'featuring': {'nguoi': '@bao', 'nhan': 'featuring / góp giọng', 'gan': 'hop_tac'},
        'quan_ly': {'nguoi': '@bao', 'nhan': 'công ty quản lý (dữ liệu chỉ ghi hãng đĩa)', 'gan': 'cong_ty'},
    })


def pseudo_key(k):
    return k in THAY_KHI_AN and k not in CATALOG and k not in MEANING_KEY


def thay_khoa_an(key, co_bai=False):
    """(khoá thay, nhãn dữ liệu thiếu) cho khoá (hoặc nghĩa) đã ẩn; (None, None) nếu khoá không ẩn / không khai báo khoá thay / khoá thay
    cũng ẩn. co_bai: câu nêu tên một bài."""
    k = base_key(key) or key
    d = THAY_KHI_AN.get(k)
    if (k not in KHOA_AN and not pseudo_key(k)) or not d:
        return None, None
    t = d.get('bai') if co_bai and d.get('bai') else d.get('nguoi')
    if t and t.startswith('@'):   # chế độ trả lời (báo thiếu / tác phẩm trên cạnh), không phải khoá thay
        return t, d.get('nhan')
    return (t, d.get('nhan')) if t and (base_key(t) or t) not in KHOA_AN else (None, None)


def kiem_danh_muc():
    errs = []
    for e in DANH_MUC:
        in_paths = {t for p in e['duong'] for t, _ in p}
        if in_paths != set(e['loai_canh']):
            errs.append((e['khoa'], 'loai_canh khác đường', sorted(in_paths ^ set(e['loai_canh']))))
        for f in ('khoa', 'loai_canh', 'cap_loai', 'vai_nguon', 'vai_dich', 'doi_xung', 'rang_buoc_cho_phep', 'thuoc_tinh_bo_sung'):
            if f not in e:
                errs.append((e['khoa'], 'thiếu', f))
    return errs


MEANING_KEY = {'tac_gia': ('viet_cho', 'nguon'), 'viet_cho': ('viet_cho', 'dich'), 'nguoi_hat': ('trinh_bay', 'nguon'), 'tac_pham': ('trinh_bay', 'dich'),
               'hoc_tro': ('thay_tro', 'dich'), 'thay': ('thay_tro', 'nguon'), 'nhom': ('thanh_vien', None), 'cong_ty': ('cong_ty', None),
               'hang_dia': ('hang_dia', None), 'giai': ('giai', None), 'vai_tro_cuoc_thi': ('cuoc_thi', 'dich'), 'cuoc_thi': ('cuoc_thi', None),
               'dong_nhac': ('dong_nhac', None), 'gia_dinh': ('gia_dinh', None), 'san_xuat': ('san_xuat', None), 'album': ('album', None),
               'hat_cung': ('hat_cung', None), 'sang_tac_bai': ('sang_tac_bai', None), 'cung_nhom': ('cung_nhom', None), 'hop_tac': ('hop_tac', None),
               'sang_tac': ('viet_cho', 'dich'), 'so_huu_album': ('trinh_bay', 'nguon'),
               'truyen_cam_hung': ('truyen_cam_hung', None), 'anh_huong_tu': ('truyen_cam_hung', 'dich'), 'truyen_cam_hung_cho': ('truyen_cam_hung', 'nguon'),
               'tranh_chap_hang': ('tranh_chap_hang', None), 'tach_nhom_solo': ('tach_nhom_solo', None), 'lap_hang': ('lap_hang', None)}
DIRECTED_KEY = {('viet_cho', 'nguon'): 'tac_gia', ('viet_cho', 'dich'): 'viet_cho', ('trinh_bay', 'nguon'): 'nguoi_hat', ('trinh_bay', 'dich'): 'tac_pham',
                ('thay_tro', 'nguon'): 'thay', ('thay_tro', 'dich'): 'hoc_tro',
                ('truyen_cam_hung', 'dich'): 'anh_huong_tu', ('truyen_cam_hung', 'nguon'): 'truyen_cam_hung_cho'}
WORDING = {
    'viet_cho': ('viết bài cho', 'hát bài của'), 'sang_tac_bai': ('sáng tác', 'được sáng tác bởi'),
    'trinh_bay': ('trình bày', 'được trình bày bởi'), 'hat_cung': ('hát cùng', 'hát cùng'), 'thay_tro': ('là thầy / HLV của', 'là học trò / thí sinh của'),
    'thanh_vien': ('là thành viên của', 'có thành viên'), 'cong_ty': ('ký hợp đồng với', 'có nghệ sĩ ký hợp đồng') if DOM.INTL else ('trực thuộc', 'có nghệ sĩ trực thuộc'), 'hang_dia': ('phát hành qua hãng', 'phát hành sản phẩm của'),
    'giai': ('đoạt / được đề cử', 'được trao cho'), 'cuoc_thi': ('tham gia', 'có'), 'dong_nhac': ('thuộc dòng nhạc', 'gồm'), 'gia_dinh': ('có người thân là', 'là người thân của'),
    'san_xuat': ('sản xuất cho', 'được sản xuất bởi') if DOM.INTL else ('sản xuất', 'được sản xuất bởi'), 'album': ('thuộc album', 'gồm bài'), 'cung_nhom': ('cùng nhóm với', 'cùng nhóm với'),
    'hop_tac': ('hợp tác với', 'hợp tác với'), 'truyen_cam_hung': ('chịu ảnh hưởng từ', 'truyền cảm hứng cho'),
    'tranh_chap_hang': ('tranh chấp với', 'có tranh chấp với nghệ sĩ'), 'tach_nhom_solo': ('đi solo sau khi rời', 'có thành viên tách ra hát solo'),
    'lap_hang': ('thành lập', 'được thành lập bởi')}
# Họ quan hệ SÁNG TẠO người ↔ người (làm nhạc cho / cùng nghệ sĩ khác). Câu «ai <quan hệ> cho cả A và B» rỗng theo đúng quan hệ hỏi
# thì xét các khoá còn lại trong họ để nêu «Gần nhất» (ghi rõ không phải quan hệ được hỏi). Khai báo theo loại quan hệ, không theo thực thể.
HO_SANG_TAO = ('san_xuat', 'viet_cho', 'hop_tac', 'hat_cung')
# từ hỏi «ai» (loai_dap_an NGUOI) gồm cả nhóm nhạc: «X chịu ảnh hưởng từ những ai» → người lẫn ban nhạc (WH.ANSWER_TYPES cũng vậy)
ANSWER_TYPE = {'NGUOI': {'NGUOI', 'NHOM_NHAC'} if DOM.INTL else {'NGUOI'}, 'NHOM_NHAC': {'NHOM_NHAC'}, 'BAI_HAT': {'BAI_HAT'}, 'ALBUM': {'ALBUM'}, 'CUOC_THI': {'CUOC_THI'},
               'GIAI_THUONG': {'GIAI_THUONG'}, 'CONG_TY': {'CONG_TY'}, 'DONG_NHAC': {'DONG_NHAC'}}
# năm lọc: đủ các khoá năm trên cạnh, gồm tu_nam / year / tu của đồ thị quốc tế (cùng bộ với NAM_CANH dùng để hiển thị)
FILTER_PROPS = {'nam': ('nam', 'nam_phat_hanh', 'nam_bieu_dien', 'nam_sang_tac', 'nam_phat_hanh_bai', 'nam_trong_cau', 'nam_nut') + (('tu_nam', 'year', 'tu') if DOM.INTL else ()),
                'mua': ('mua',), 'thu_hang': ('thu_hang',), 'vai_tro': ('vai_tro',), 'cuoc_thi': ('cuoc_thi',), 'trang_thai': ('trang_thai',)}


def entry(key):
    key = ALIAS.get(key, key) if key not in MEANING_KEY else key
    return CATALOG.get(MEANING_KEY.get(key, (key, None))[0])


def base_key(key):
    key = ALIAS.get(key, key) if key not in MEANING_KEY else key
    return MEANING_KEY.get(key, (key, None))[0] if (key in MEANING_KEY or key in CATALOG) else None


def side_of(key, anchor_type):
    e = entry(key)
    if not e or not anchor_type:
        return None
    in_src, in_dst = anchor_type in e['nguon'], anchor_type in e['dich']
    if in_src and not in_dst:
        return 'nguon'
    if in_dst and not in_src:
        return 'dich'
    return None


def side_by_role(key, anchor_subtypes=(), asked_subtypes=()):
    roles = (entry(key) or {}).get('vai_phu') or {}
    if not roles:
        return None
    asked = [s for s, r in roles.items() if r in set(asked_subtypes or ())]
    return asked[0] if len(asked) == 1 else None


def unknown_side(key, anchor_type, an_so=None, asked_key=None, anchor_subtypes=(), asked_subtypes=()):
    side = side_of(key, anchor_type)
    if side:
        return 'dich' if side == 'nguon' else 'nguon'
    by_role = side_by_role(key, anchor_subtypes, asked_subtypes)
    if by_role:
        return by_role
    if an_so in ('nguon', 'dich'):
        return an_so
    fixed = MEANING_KEY.get(asked_key or key, (None, None))[1]
    return fixed or 'dich'


def directed_key(key, unknown):
    b = base_key(key)
    return DIRECTED_KEY.get((b, unknown), key)


def fits(key, anchor_type, answer_types=None):
    e = entry(key)
    if not e or anchor_type not in (e['nguon'] | e['dich']):
        return False
    if not answer_types:
        return True
    other = e['dich'] if side_of(key, anchor_type) == 'nguon' else e['nguon'] if side_of(key, anchor_type) == 'dich' else (e['nguon'] | e['dich'])
    return bool(other & set(answer_types))


def repair(key, anchor_type, answer_types):
    if fits(key, anchor_type, answer_types):
        return key
    cands = [k for k in CATALOG if fits(k, anchor_type, answer_types) and side_of(k, anchor_type)]
    return cands[0] if len(cands) == 1 else None


def path_pattern(path, reverse=False):
    steps = list(reversed(path)) if reverse else list(path)
    out, rels = [], []
    for i, (t, d) in enumerate(steps):
        d2 = {'>': '<', '<': '>'}.get(d, d) if reverse else d
        r = f'r{i}'
        rels.append(r)
        left, right = ('<-', '-') if d2 == '<' else ('-', '->') if d2 == '>' else ('-', '-')
        node = 'x' if i == len(steps) - 1 else f'm{i}'
        out.append(f'{left}[{r}:{t}]{right}({node}:Entity)')
    return ''.join(out), rels


def queries(key, unknown, chi_cao=False):
    e = entry(key)
    if not e:
        return []
    targets = e['nguon'] if unknown == 'nguon' else e['dich']
    qs = []
    for path in e['duong']:
        pat, rels = path_pattern(path, reverse=(unknown == 'nguon'))
        mids = [f'm{i}' for i in range(len(path) - 1)]
        ok = ' AND '.join(f"coalesce({r}.trang_thai_duyet, 'chap_nhan') = 'chap_nhan'" + (f" AND coalesce({r}.do_tin_cay, 'cao') = 'cao'" if chi_cao else '') for r in rels)
        qs.append({'cypher': f'MATCH (a:Entity {{node_id: $a}}){pat} WHERE x.type IN $types AND x <> a AND {ok}',
                   'rels': rels, 'mids': mids, 'path': path, 'targets': sorted(targets)})
    return qs


DAI_LUONG = [(TN.pat(t), [t]) for t in ('BAI_HAT', 'ALBUM', 'GIAI_THUONG', 'CUOC_THI')]


def measure_types(text):
    import re as _re
    from app.core import dialogue as _D
    t = _D.strip_accents((text or '').lower())
    for pat, types in DAI_LUONG:
        p_ = _D.strip_accents(pat)
        if _re.search(r'(?<!\w)(?:nhieu|it)\s+(?:nhat\s+)?(?:' + p_ + r')(?!\w)', t):
            return types
    return None
