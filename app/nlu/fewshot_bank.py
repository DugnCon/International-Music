import re

from app.nlu import role_frame as RF

P = {'e1': 'e1 | Khôi Vũ | ca sĩ', 'e2': 'e2 | Diệp Anh | ca sĩ', 'e4': 'e4 | Thu Lam | ca sĩ', 'e6': 'e6 | Hải Long | nhạc sĩ', 'e7': 'e7 | Kha Vĩ | ca sĩ',
     'e9': 'e9 | Sao Mai Đỏ | nhóm nhạc', 'e12': 'e12 | Ngôi Sao Lam | cuộc thi'}


def _ex(cau, ung, subs, lich=None, tt=None, hanh_vi='hoi'):
    ra = {'hanh_vi': hanh_vi, 'sub_questions': subs} if subs else {'hanh_vi': 'ngoai_pham_vi' if hanh_vi == 'hoi' else hanh_vi, 'sub_questions': []}
    return {'lich': lich or [], 'cau': cau, 'ung': [P[u] for u in ung], 'tt': tt, 'ra': ra}


def L(rel, vai, typ='list', **kw):
    return {'relation': rel, 'vai': vai, 'type': typ, **kw}


NEW = [
    _ex('Ai viết bài cho Diệp Anh?', ['e2'], [L('viet_cho', {'nguoi_viet': '?', 'nguoi_duoc_viet': 'e2'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Diệp Anh được những ai viết bài cho?', ['e2'], [L('viet_cho', {'nguoi_viet': '?', 'nguoi_duoc_viet': 'e2'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Diệp Anh hát bài của những nhạc sĩ nào?', ['e2'], [L('viet_cho', {'nguoi_viet': '?', 'nguoi_duoc_viet': 'e2'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Ai sáng tác cho cô ấy?', ['e2'], [L('viet_cho', {'nguoi_viet': '?', 'nguoi_duoc_viet': 'e2'}, loai_dap_an='NGUOI', phep='liet_ke')], lich=['Diệp Anh là ai?']),
    _ex('Hải Long viết bài cho những ai?', ['e6'], [L('viet_cho', {'nguoi_viet': 'e6', 'nguoi_duoc_viet': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Những ca sĩ nào được Hải Long viết bài cho?', ['e6'], [L('viet_cho', {'nguoi_viet': 'e6', 'nguoi_duoc_viet': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Những ai hát bài do Hải Long viết?', ['e6'], [L('viet_cho', {'nguoi_viet': 'e6', 'nguoi_duoc_viet': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Ông ấy sáng tác cho ca sĩ nào?', ['e6'], [L('viet_cho', {'nguoi_viet': 'e6', 'nguoi_duoc_viet': '?'}, loai_dap_an='NGUOI', phep='liet_ke')], lich=['Hải Long là ai?']),
    _ex('Khôi Vũ song ca với những ai?', ['e1'], [L('hat_cung', {'nguoi_1': 'e1', 'nguoi_2': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Những ai từng hát chung với Khôi Vũ?', ['e1'], [L('hat_cung', {'nguoi_1': 'e1', 'nguoi_2': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Khôi Vũ hợp tác với những ai?', ['e1'], [L('dong_nghiep', {'nguoi_1': 'e1', 'nguoi_2': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Hải Long có viết bài cho Diệp Anh không?', ['e6', 'e2'], [L('viet_cho', {'nguoi_viet': 'e6', 'nguoi_duoc_viet': 'e2'}, 'yes_no', phep='co_khong')]),
    _ex('Diệp Anh có được Hải Long viết bài cho không?', ['e2', 'e6'], [L('viet_cho', {'nguoi_viet': 'e6', 'nguoi_duoc_viet': 'e2'}, 'yes_no', phep='co_khong')]),
    _ex('Diệp Anh có hát bài của Hải Long không?', ['e2', 'e6'], [L('viet_cho', {'nguoi_viet': 'e6', 'nguoi_duoc_viet': 'e2'}, 'yes_no', phep='co_khong')]),
    _ex('Thu Lam có song ca với Kha Vĩ không?', ['e4', 'e7'], [L('hat_cung', {'nguoi_1': 'e4', 'nguoi_2': 'e7'}, 'yes_no', phep='co_khong')]),
    _ex('Kha Vĩ từng hát chung với Thu Lam chưa?', ['e7', 'e4'], [L('hat_cung', {'nguoi_1': 'e7', 'nguoi_2': 'e4'}, 'yes_no', phep='co_khong')]),
    _ex('Ai viết bài cho cả Thu Lam và Kha Vĩ?', ['e4', 'e7'], [L('viet_cho', {'nguoi_viet': '?', 'nguoi_duoc_viet': ['e4', 'e7']}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Thu Lam và Kha Vĩ cùng được những ai viết bài cho?', ['e4', 'e7'], [L('viet_cho', {'nguoi_viet': '?', 'nguoi_duoc_viet': ['e4', 'e7']}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Học trò của Hải Long là những ai?', ['e6'], [L('thay_tro', {'thay': 'e6', 'hoc_tro': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Những ai được Hải Long huấn luyện?', ['e6'], [L('thay_tro', {'thay': 'e6', 'hoc_tro': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Thầy của Diệp Anh là ai?', ['e2'], [L('thay_tro', {'thay': '?', 'hoc_tro': 'e2'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Diệp Anh có những bài hát nào?', ['e2'], [L('trinh_bay', {'nguoi_hat': 'e2', 'tac_pham': '?'}, loai_dap_an='BAI_HAT', phep='liet_ke')]),
    _ex('Nhóm Sao Mai Đỏ gồm những thành viên nào?', ['e9'], [L('thanh_vien', {'thanh_vien': '?', 'nhom': 'e9'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Diệp Anh đoạt những giải thưởng nào?', ['e2'], [L('giai', {'nguoi_nhan': 'e2', 'giai': '?'}, loai_dap_an='GIAI_THUONG', phep='liet_ke')]),
    _ex('Ai viết nhiều bài cho Diệp Anh nhất?', ['e2'], [L('viet_cho', {'nguoi_viet': '?', 'nguoi_duoc_viet': 'e2'}, 'value', loai_dap_an='NGUOI', phep='xep_hang', constraints={'xep_hang': 'nhat'})]),
    _ex('Ai hát chung với Khôi Vũ nhiều bài nhất?', ['e1'], [L('hat_cung', {'nguoi_1': 'e1', 'nguoi_2': '?'}, 'value', loai_dap_an='NGUOI', phep='xep_hang', constraints={'xep_hang': 'nhat'})]),
    _ex('Những ai tên Lam?', [], [{'type': 'loc', 'constraints': {'ten_chua': 'Lam', 'loai': 'nguoi'}}]),
    _ex('Cách làm bánh chưng thế nào?', [], [], hanh_vi='hoi'),
    _ex('Thu Lam sinh năm nào?', ['e4'], [{'subject': 'e4', 'relation': 'ngay_sinh', 'type': 'value', 'loai_dap_an': 'NAM', 'phep': 'gia_tri'}]),
    _ex('Thu Lam được sinh ra vào năm nào?', ['e4'], [{'subject': 'e4', 'relation': 'ngay_sinh', 'type': 'value', 'loai_dap_an': 'NAM', 'phep': 'gia_tri'}]),
    _ex('Năm sinh của cô ấy là bao nhiêu?', ['e4'], [{'subject': 'e4', 'relation': 'ngay_sinh', 'type': 'value', 'loai_dap_an': 'NAM', 'phep': 'gia_tri'}], lich=['Thu Lam là ai?']),
    _ex('Kha Vĩ chào đời ở đâu?', ['e7'], [{'subject': 'e7', 'relation': 'noi_sinh', 'type': 'value', 'loai_dap_an': 'NOI', 'phep': 'gia_tri'}]),
    _ex('Bạn khỏe không?', [], [], hanh_vi='xa_giao'),
    _ex('Không, ý tôi là Diệp Anh', ['e2', 'e1'], [], lich=['Khôi Vũ ký hợp đồng với công ty nào?'], hanh_vi='sua'),
    _ex('Người kia cơ', ['e1', 'e7'], [], lich=['Khôi Vũ và Kha Vĩ có quan hệ gì?', 'Anh ấy sinh năm nào?'], hanh_vi='sua'),
    _ex('Sai rồi, bạn kiểm tra lại đi.', ['e1', 'e7'], [], lich=['Khôi Vũ có song ca với Kha Vĩ không?'], hanh_vi='phan_doi'),
    _ex('Còn Kha Vĩ thì sao?', ['e4', 'e7'], [{'subject': 'e7', 'relation': 'ngay_sinh', 'type': 'value', 'loai_dap_an': 'NAM', 'phep': 'gia_tri', 'hoi_tiep': True}], lich=['Thu Lam sinh năm nào?']),
    _ex('Mùa đó ai làm giám khảo?', ['e12'], [L('cuoc_thi', {'thi_sinh': '?', 'cuoc_thi': 'e12'}, constraints={'vai_tro': 'giam_khao'}, tham_chieu_gia_tri=[{'loai': 'mua', 'chi_dinh': 'đó'}],
                                                 loai_dap_an='NGUOI', phep='liet_ke')], lich=['Thu Lam thi Ngôi Sao Lam mùa nào?']),
    _ex('Khôi Vũ sinh năm nào, từng song ca với ai và có những bài hát nào?', ['e1'],
        [{'subject': 'e1', 'relation': 'ngay_sinh', 'type': 'value', 'phep': 'gia_tri'}, L('hat_cung', {'nguoi_1': 'e1', 'nguoi_2': '?'}, phep='liet_ke'),
         L('trinh_bay', {'nguoi_hat': 'e1', 'tac_pham': '?'}, loai_dap_an='BAI_HAT', phep='liet_ke')]),
]


# Ví dụ cho đồ thị quốc tế (APP_DOMAIN=intl): tên giả kiểu tiếng Anh, đủ 7 quan hệ riêng của đồ thị, gồm cả hai chiều ảnh hưởng và
# câu «X ảnh hưởng đến ai» (chiều hay nhầm nhất). Ví dụ VN có khoá bị ẩn trên đồ thị đang nạp thì bị lọc ở build().
P.update({'i1': 'i1 | Nora Vale | ca sĩ', 'i2': 'i2 | The Copperlines | ban nhạc', 'i3': 'i3 | Jax Marlowe | nhà sản xuất',
          'i4': 'i4 | Halcyon Records | hãng đĩa', 'i5': 'i5 | Ivy Stone | ca sĩ'})
NEW_INTL = [
    _ex('Nora Vale chịu ảnh hưởng từ những ai?', ['i1'], [L('truyen_cam_hung', {'nguoi_chiu_anh_huong': 'i1', 'nguon_cam_hung': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Nora Vale ảnh hưởng đến những ai?', ['i1'], [L('truyen_cam_hung', {'nguoi_chiu_anh_huong': '?', 'nguon_cam_hung': 'i1'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Nora Vale truyền cảm hứng cho bao nhiêu nghệ sĩ?', ['i1'], [L('truyen_cam_hung', {'nguoi_chiu_anh_huong': '?', 'nguon_cam_hung': 'i1'}, 'count', loai_dap_an='SO', phep='dem')]),
    _ex('Idol của Ivy Stone là ai?', ['i5'], [L('truyen_cam_hung', {'nguoi_chiu_anh_huong': 'i5', 'nguon_cam_hung': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('The Copperlines có truyền cảm hứng cho Ivy Stone không?', ['i2', 'i5'], [L('truyen_cam_hung', {'nguoi_chiu_anh_huong': 'i5', 'nguon_cam_hung': 'i2'}, 'yes_no', phep='co_khong')]),
    _ex('Ai produce cho Nora Vale?', ['i1'], [L('san_xuat', {'nha_san_xuat': '?', 'san_pham': 'i1'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Jax Marlowe là producer của những ai?', ['i3'], [L('san_xuat', {'nha_san_xuat': 'i3', 'san_pham': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Label của Nora Vale là gì?', ['i1'], [L('cong_ty', {'nghe_si': 'i1', 'cong_ty': '?'}, loai_dap_an='CONG_TY', phep='liet_ke')]),
    _ex('Ai thành lập Halcyon Records?', ['i4'], [L('lap_hang', {'nguoi_lap': '?', 'hang_dia': 'i4'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Ivy Stone rời nhóm nào để đi solo?', ['i5'], [L('tach_nhom_solo', {'nguoi_tach': 'i5', 'nhom': '?'}, loai_dap_an='NHOM_NHAC', phep='liet_ke')]),
    _ex('The Copperlines từng kiện hãng nào?', ['i2'], [L('tranh_chap_hang', {'nghe_si': 'i2', 'hang_dia': '?'}, loai_dap_an='CONG_TY', phep='liet_ke')]),
]
# Bổ sung (rà soát W4 / app_dictionary_review F4): mỗi khoá quốc tế đủ hai chiều, đếm, năm, có / không và cách nói vay mượn (label, line-up,
# frontman, làm beat, viết hit, đòi master, debut solo, imprint, đồng sáng lập). Tên giả kiểu tiếng Anh, id giả i1… như thiết kế VN (e1…).
P.update({'i6': 'i6 | grunge | dòng nhạc', 'i7': 'i7 | Dex Rowan | nhạc sĩ'})
NEW_INTL += [
    # truyen_cam_hung: A → B = A chịu ảnh hưởng từ B
    _ex('Nora Vale chịu ảnh hưởng từ bao nhiêu nghệ sĩ?', ['i1'], [L('truyen_cam_hung', {'nguoi_chiu_anh_huong': 'i1', 'nguon_cam_hung': '?'}, 'count', loai_dap_an='SO', phep='dem')]),
    _ex('Ivy Stone là fan của những ai?', ['i5'], [L('truyen_cam_hung', {'nguoi_chiu_anh_huong': 'i5', 'nguon_cam_hung': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Ai là fan của The Copperlines?', ['i2'], [L('truyen_cam_hung', {'nguoi_chiu_anh_huong': '?', 'nguon_cam_hung': 'i2'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Ivy Stone có chịu ảnh hưởng từ Nora Vale không?', ['i5', 'i1'], [L('truyen_cam_hung', {'nguoi_chiu_anh_huong': 'i5', 'nguon_cam_hung': 'i1'}, 'yes_no', phep='co_khong')]),
    # san_xuat (SAN_XUAT_CHO): nhà sản xuất → nghệ sĩ
    _ex('Ai làm beat cho Ivy Stone?', ['i5'], [L('san_xuat', {'nha_san_xuat': '?', 'san_pham': 'i5'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Nora Vale có bao nhiêu producer?', ['i1'], [L('san_xuat', {'nha_san_xuat': '?', 'san_pham': 'i1'}, 'count', loai_dap_an='SO', phep='dem')]),
    _ex('Jax Marlowe đã sản xuất cho bao nhiêu nghệ sĩ?', ['i3'], [L('san_xuat', {'nha_san_xuat': 'i3', 'san_pham': '?'}, 'count', loai_dap_an='SO', phep='dem')]),
    _ex('Jax Marlowe là producer của những ban nhạc nào?', ['i3'], [L('san_xuat', {'nha_san_xuat': 'i3', 'san_pham': '?'}, loai_dap_an='NHOM_NHAC', phep='liet_ke')]),
    _ex('Jax Marlowe có sản xuất cho Nora Vale không?', ['i3', 'i1'], [L('san_xuat', {'nha_san_xuat': 'i3', 'san_pham': 'i1'}, 'yes_no', phep='co_khong')]),
    # viet_cho (SANG_TAC): người viết → người hát
    _ex('Dex Rowan viết hit cho những ca sĩ nào?', ['i7'], [L('viet_cho', {'nguoi_viet': 'i7', 'nguoi_duoc_viet': '?'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Có bao nhiêu nhạc sĩ viết bài cho Nora Vale?', ['i1'], [L('viet_cho', {'nguoi_viet': '?', 'nguoi_duoc_viet': 'i1'}, 'count', loai_dap_an='SO', phep='dem')]),
    # cong_ty (TRUC_THUOC): nghệ sĩ → hãng đĩa ký hợp đồng
    _ex('Nora Vale ký với những label nào?', ['i1'], [L('cong_ty', {'nghe_si': 'i1', 'cong_ty': '?'}, loai_dap_an='CONG_TY', phep='liet_ke')]),
    _ex('Halcyon Records có những nghệ sĩ nào?', ['i4'], [L('cong_ty', {'nghe_si': '?', 'cong_ty': 'i4'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Label Halcyon Records có bao nhiêu nghệ sĩ?', ['i4'], [L('cong_ty', {'nghe_si': '?', 'cong_ty': 'i4'}, 'count', loai_dap_an='SO', phep='dem')]),
    _ex('Nora Vale ký với Halcyon Records năm nào?', ['i1', 'i4'], [L('cong_ty', {'nghe_si': 'i1', 'cong_ty': 'i4'}, 'value', loai_dap_an='NAM', phep='gia_tri')]),
    # lap_hang (LAP_HANG): người lập → hãng
    _ex('Jax Marlowe đã thành lập label nào?', ['i3'], [L('lap_hang', {'nguoi_lap': 'i3', 'hang_dia': '?'}, loai_dap_an='CONG_TY', phep='liet_ke')]),
    _ex('Jax Marlowe đồng sáng lập Halcyon Records năm nào?', ['i3', 'i4'], [L('lap_hang', {'nguoi_lap': 'i3', 'hang_dia': 'i4'}, 'value', loai_dap_an='NAM', phep='gia_tri')]),
    _ex('Jax Marlowe có phải người sáng lập Halcyon Records không?', ['i3', 'i4'], [L('lap_hang', {'nguoi_lap': 'i3', 'hang_dia': 'i4'}, 'yes_no', phep='co_khong')]),
    _ex('Nora Vale có imprint riêng không?', ['i1'], [L('lap_hang', {'nguoi_lap': 'i1', 'hang_dia': '?'}, 'yes_no', loai_dap_an='DUNG_SAI', phep='co_khong')]),
    # tach_nhom_solo (TACH_NHOM_SOLO): người rời nhóm → nhóm cũ
    _ex('Ivy Stone debut solo năm nào?', ['i5'], [L('tach_nhom_solo', {'nguoi_tach': 'i5', 'nhom': '?'}, 'value', loai_dap_an='NAM', phep='gia_tri')]),
    _ex('Thành viên nào của The Copperlines ra riêng?', ['i2'], [L('tach_nhom_solo', {'nguoi_tach': '?', 'nhom': 'i2'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Ivy Stone rời The Copperlines năm nào?', ['i5', 'i2'], [L('tach_nhom_solo', {'nguoi_tach': 'i5', 'nhom': 'i2'}, 'value', loai_dap_an='NAM', phep='gia_tri')]),
    # tranh_chap_hang (TRANH_CHAP_HANG): nghệ sĩ → hãng
    _ex('Hãng Halcyon Records từng bị nghệ sĩ nào kiện?', ['i4'], [L('tranh_chap_hang', {'nghe_si': '?', 'hang_dia': 'i4'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Nora Vale có đòi lại master từ Halcyon Records không?', ['i1', 'i4'], [L('tranh_chap_hang', {'nghe_si': 'i1', 'hang_dia': 'i4'}, 'yes_no', phep='co_khong')]),
    # thanh_vien (THANH_VIEN): người → nhóm
    _ex('Line-up của The Copperlines gồm những ai?', ['i2'], [L('thanh_vien', {'thanh_vien': '?', 'nhom': 'i2'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    _ex('Tay guitar của The Copperlines là ai?', ['i2'], [L('thanh_vien', {'thanh_vien': '?', 'nhom': 'i2'}, loai_dap_an='NGUOI', phep='liet_ke', relation_con='tay guitar')]),
    _ex('Ivy Stone là frontman của ban nhạc nào?', ['i5'], [L('thanh_vien', {'thanh_vien': 'i5', 'nhom': '?'}, loai_dap_an='NHOM_NHAC', phep='liet_ke', relation_con='frontman')]),
    _ex('Ivy Stone gia nhập The Copperlines năm nào?', ['i5', 'i2'], [L('thanh_vien', {'thanh_vien': 'i5', 'nhom': 'i2'}, 'value', loai_dap_an='NAM', phep='gia_tri')]),
    # dong_nhac (THUOC_DONG_NHAC)
    _ex('The Copperlines chơi thể loại gì?', ['i2'], [L('dong_nhac', {'nghe_si': 'i2', 'dong_nhac': '?'}, loai_dap_an='DONG_NHAC', phep='liet_ke')]),
    _ex('Những nghệ sĩ grunge nào?', ['i6'], [L('dong_nhac', {'nghe_si': '?', 'dong_nhac': 'i6'}, loai_dap_an='NGUOI', phep='liet_ke')]),
    # khoá thuộc tính gần cách nói của dong_nhac («chơi … gì», «làm … gì»): nhạc cụ / nghề / quốc tịch KHÔNG phải thể loại
    _ex('Ivy Stone chơi nhạc cụ gì?', ['i5'], [{'subject': 'i5', 'relation': 'nhac_cu', 'type': 'list', 'phep': 'liet_ke'}]),
    _ex('Nora Vale làm nghề gì?', ['i1'], [{'subject': 'i1', 'relation': 'nghe', 'type': 'list', 'phep': 'liet_ke'}]),
    _ex('Dex Rowan mang quốc tịch nước nào?', ['i7'], [{'subject': 'i7', 'relation': 'quoc_tich', 'type': 'value', 'phep': 'gia_tri'}]),
    # hai thực thể không có cạnh trực tiếp: quan hệ / đường gián tiếp
    _ex('Nora Vale và Dex Rowan liên quan thế nào?', ['i1', 'i7'], [{'subject': 'i1', 'object': 'i7', 'type': 'quan_he'}]),
]

# Tên giả VN trong ví dụ dùng chung (question_frame.EXAMPLE, NEW) → tên giả kiểu tiếng Anh khi chạy đồ thị quốc tế (cùng id giả, cùng khung).
TEN_INTL = [('Ngôi Sao Lam', 'Star Search Blue'), ('Sao Mai Đỏ', 'The Red Comets'), ('Phạm Kiều Vân', 'Kira Vance'), ('Khôi Vũ', 'Leo Hart'),
            ('Diệp Anh', 'Dana Wilde'), ('Thu Lam', 'Mia Rowe'), ('Hải Long', 'Owen Pike'), ('Kha Vĩ', 'Cal Reyes'), ('Mây Lam', 'Blue Haze'),
            ('Mùa Thu Xa', 'Autumn Away'), ('Phố Sương', 'Misty Street'), ('Lam', 'Rowe')]


def _ten_intl(ex):
    import json
    import re as _re
    t = json.dumps(ex, ensure_ascii=False)
    for a, b in TEN_INTL:
        t = _re.sub(rf'(?<!\w){_re.escape(a)}(?!\w)', b, t)
    return json.loads(t)


def family(ex):
    out = []
    for x in ex['ra'].get('sub_questions') or []:
        rk = RF.role_key(x.get('relation')) or x.get('relation') or x.get('type')
        vai = x.get('vai') or {}
        unk = ''.join(k[:3] for k, v in vai.items() if RF.unknown_of(v))
        out.append(f"{rk}:{x.get('type')}:{unk}")
    return '|'.join(out) or ex['ra'].get('hanh_vi', 'khac')


def masked(ex):
    names = [u.split(' | ')[1] for u in ex['ung']]
    return RF.mask(ex['cau'], names)


def build(examples_old):
    bank = []
    for ex in examples_old:
        ra = dict(ex['ra'])
        ra['sub_questions'] = [RF.legacy_to_role(x) if isinstance(x, dict) else x for x in ra.get('sub_questions') or []]
        bank.append({**ex, 'ra': ra})
    bank += NEW
    from app import domain as DOM
    if DOM.INTL:
        from app.nlu import relation_catalog as RC
        hidden = lambda r: (RC.base_key(r) or r) in RC.KHOA_AN if r else False
        bank = [_ten_intl(ex) for ex in bank if not any(isinstance(x, dict) and hidden(x.get('relation')) for x in ex['ra'].get('sub_questions') or [])] + NEW_INTL
    for ex in bank:
        ex['ho'] = family(ex)
        ex['mau'] = masked(ex)
    return bank
