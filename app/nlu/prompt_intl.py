"""Câu nhắc hệ thống của tầng hiểu câu cho đồ thị quốc tế (APP_DOMAIN=intl). Chỉ được đọc khi DOM.INTL; ứng dụng VN không import module này.

Bản VN (question_frame.SYS / SYS_ROLE / SYS_WITH_CONTEXT, compact_nlu.SYS) dạy luật của đồ thị nhạc Việt: thầy – trò, vai trò ở cuộc thi,
giải thưởng, song ca, «công ty / trung tâm». Đồ thị quốc tế không có các loại cạnh đó (khoá ẩn) mà có 4 khoá riêng (truyen_cam_hung,
tranh_chap_hang, tach_nhom_solo, lap_hang) với chiều hay bị nhầm. Ở đây:
  - SYS_ROLE: viết lại cho quốc tế, kèm luật chiều / phân biệt các khoá quốc tế (rules_intl());
  - sua_sys(): bỏ các câu luật VN (thầy, cuộc thi, giải) khỏi SYS / SYS_WITH_CONTEXT bằng bảng thay cụm (một bảng, không sửa từng câu hỏi);
  - MO_TA_NGAN: mô tả ngắn các khoá cho luồng gọn (compact_nlu, LUONG_GON=1).
Luật chiều lấy từ relation_catalog / role_frame (tên vai), không ghi tay theo nghệ sĩ.
"""

# Luật phân biệt / chiều cho các khoá của đồ thị quốc tế. Mỗi mục: (khoá vai, câu luật). Chỉ đưa vào câu nhắc khoá còn hiện (không ẩn).
RULES = [
    ('truyen_cam_hung', 'truyen_cam_hung [vai: nguoi_chiu_anh_huong → nguon_cam_hung]: nguoi_chiu_anh_huong là người CHỊU ảnh hưởng / lấy cảm hứng / '
                        'là fan / coi người kia là thần tượng (idol); nguon_cam_hung là người ẢNH HƯỞNG ĐẾN / TRUYỀN cảm hứng cho người khác. '
                        '"X chịu ảnh hưởng từ ai", "idol của X", "X là fan của ai" → nguoi_chiu_anh_huong = X; '
                        '"X ảnh hưởng đến / tới ai", "X truyền cảm hứng cho ai", "ai là fan của X" → nguon_cam_hung = X.'),
    ('san_xuat', 'san_xuat [vai: nha_san_xuat → san_pham]: "ai sản xuất / produce / làm beat cho X", "producer của X" → san_pham = X; '
                 '"X sản xuất cho ai", "X là producer của ai" → nha_san_xuat = X.'),
    ('viet_cho', 'viet_cho [vai: nguoi_viet → nguoi_duoc_viet]: "ai viết bài / viết hit cho X", "X hát bài của ai" → nguoi_duoc_viet = X; '
                 '"X viết bài cho ai", "X là songwriter cho ai" → nguoi_viet = X.'),
    ('cong_ty', 'cong_ty = hãng đĩa / label nghệ sĩ KÝ HỢP ĐỒNG ("label của X", "hãng đĩa của X", "X ký với hãng nào", "hãng Y có nghệ sĩ nào").'),
    ('lap_hang', 'lap_hang CHỈ khi câu nói THÀNH LẬP / SÁNG LẬP / LẬP / MỞ / đồng sáng lập hãng (imprint, label riêng do X lập); '
                 '"label / hãng đĩa của X" không có động từ lập = cong_ty.'),
    ('tranh_chap_hang', 'tranh_chap_hang = nghệ sĩ kiện / tranh chấp / đòi master, bản quyền với hãng đĩa (vai nghe_si → hang_dia).'),
    ('tach_nhom_solo', 'tach_nhom_solo = rời / tách nhóm ĐỂ hát solo, ra riêng, debut solo (vai nguoi_tach → nhom); '
                       'chỉ hỏi thành viên / line-up / đội hình / frontman / hát chính / tay guitar, tay trống, tay bass của nhóm = thanh_vien.'),
    ('thanh_vien', 'thanh_vien [vai: thanh_vien → nhom]: "thành viên / line-up / tay guitar của nhóm Y" → nhom = Y, thanh_vien = "?"; '
                   '"X ở ban nhạc nào", "X là frontman của nhóm nào" → thanh_vien = X.'),
]

SYS_ROLE = ('Bạn là bộ PHÂN TÍCH câu hỏi cho chatbot về nhạc sĩ, ca sĩ, nhóm nhạc quốc tế. Chỉ trả JSON đúng dạng {"sub_questions": [...]}. Tách mỗi ý hỏi thành một câu con. '
            'Với khoá QUAN HỆ (có [vai: …] trong danh mục): ghi relation = khoá và vai = {tên_vai: id}: điền id thực thể vào ĐÚNG tên vai theo NGHĨA câu (ai làm hành động, ai nhận); '
            'vai được hỏi ghi "?"; nhiều thực thể cùng một vai ghi danh sách id; hai vai đều có id khi câu hỏi CÓ / KHÔNG hoặc hỏi NĂM giữa hai thực thể. Vai không phụ thuộc thứ tự chữ trong câu: '
            '"Ai chịu ảnh hưởng từ X", "X truyền cảm hứng cho ai", "X ảnh hưởng đến những ai" cùng một khung (nguon_cam_hung = X). Với khoá THUỘC TÍNH, gioi_thieu, ngoai_danh_muc: ghi subject = id thực thể được hỏi. '
            'type (yes_no | quan_he | count | list | value | intro | compare | loc | other); loai_dap_an (NGUOI | NHOM_NHAC | BAI_HAT | ALBUM | CONG_TY | DONG_NHAC | NAM | NOI | SO | DUNG_SAI | QUAN_HE | GIOI_THIEU); '
            'phep (liet_ke | gia_tri | dem | co_khong | quan_he | gioi_thieu | xep_hang | canh_giua | so_sanh_tap | so_sanh_gia_tri); constraints (nam nếu câu nêu); '
            'relation_con (loại cụ thể người dùng nêu, vd «featuring», «tay guitar», «anh trai»); cum_hoi (BẮT BUỘC khi relation = ngoai_danh_muc). '
            'Câu hỏi "A với B có quan hệ gì / liên quan thế nào" = type quan_he, relation null, subject A, object B. Không có khoá nào đúng nghĩa thì relation = ngoai_danh_muc, KHÔNG thay bằng khoá gần nghĩa '
            '(cover, featuring, công ty quản lý, giải thưởng không phải là quan hệ trong danh mục). '
            'Hỏi ai viết / sáng tác một BÀI cụ thể ("ai viết bài X", "X do ai sáng tác") = relation tac_gia, subject = id bài; ai sản xuất bài X = san_xuat. '
            'Nhạc cụ, nghề, quốc tịch, năm sinh, quê là khoá THUỘC TÍNH (nhac_cu, nghe, quoc_tich, ngay_sinh, noi_sinh), KHÔNG phải dong_nhac; dong_nhac chỉ khi hỏi thể loại / dòng nhạc / genre. '
            'id CHỈ lấy trong ỨNG VIÊN; đại từ (anh ấy, cô ấy, ông ấy, họ…) = thực thể đang được nói tới trong LƯỢT TRƯỚC. '
            'Nếu một tên có nhiều ứng viên ngang nhau mà câu không đủ phân biệt, ghi mo_ho = [các id]. '
            'type loc = lọc danh sách nghệ sĩ theo điều kiện (tên chứa, năm sinh, quốc tịch, nghề, hãng đĩa), KHÔNG có relation, constraints dùng ten_chua / nam_sinh / que / nghe / cong_ty / loai. '
            'Câu KHÔNG hỏi về âm nhạc / nghệ sĩ (nấu ăn, thời tiết, thể thao, lập trình…): hanh_vi = ngoai_pham_vi, sub_questions = []. '
            'Hỏi "nhiều nhất / nổi tiếng nhất / ít nhất": thêm constraints.xep_hang = "nhat" (hoặc "it_nhat"), phep = xep_hang. '
            'Câu hỏi quan hệ / điểm chung giữa NHIỀU thực thể ("A, B và C có quan hệ gì", "ai chịu ảnh hưởng từ cả A và B") = MỘT câu con có neo = [các id], không tách thành từng cặp. '
            'Câu trần thuật người dùng tự khẳng định (không hỏi) thì hanh_vi = khang_dinh và sub_questions = câu có / không kiểm chứng điều đó. '
            '"Người / nhóm thứ N" trong danh sách lượt trước: tham_chieu_luot = số lượt, chi_so_danh_sach = N, không ghi subject. Bỏ mọi khoá rỗng; không giải thích.')

# Cụm luật VN trong SYS / SYS_WITH_CONTEXT → cụm quốc tế (cụm không có trong văn bản thì bỏ qua). Thứ tự: cụm dài trước.
THAY_SYS = [
    ("câu CÓ / KHÔNG giữa hai thực thể: relation = VAI CỦA OBJECT đối với subject ('A có phải thầy của B không' → subject B, object A, relation thay; "
     "'A có viết bài cho B không' → subject A, object B, relation sang_tac vì B là người A viết bài cho)",
     "câu CÓ / KHÔNG giữa hai thực thể: relation = VAI CỦA OBJECT đối với subject ('A có viết bài cho B không' → subject A, object B, relation sang_tac "
     "vì B là người A viết bài cho; 'A có chịu ảnh hưởng từ B không' → subject A, object B, relation anh_huong_tu)"),
    ("CHỈ 'anh em trong ngành / trong nghề / đồng nghiệp' mới là dong_nghiep; 'làm giám khảo / HLV / đi thi / dự thi ở chương trình nào' = vai_tro_cuoc_thi "
     "(KHÔNG phải 'thay' – thầy của X), tách riêng khỏi ý 'giải'; ",
     "CHỈ 'anh em trong ngành / trong nghề / đồng nghiệp' mới là dong_nghiep; "),
    ("người / vật LÀM hành động (người viết bài, người hát, thầy)", "người / vật LÀM hành động (người viết bài, nhà sản xuất, người truyền cảm hứng)"),
    ("người / vật NHẬN hành động (người được viết cho, bài được hát, học trò)", "người / vật NHẬN hành động (người được viết cho, người được sản xuất cho, người chịu ảnh hưởng)"),
    ('constraints (nam, mua, hang, vai_tro nếu câu nêu)', 'constraints (nam nếu câu nêu)'),
    ('relation_con (loại cụ thể người dùng nêu nếu có, vd «featuring», «hợp ca», «anh trai»)', 'relation_con (loại cụ thể người dùng nêu nếu có, vd «featuring», «tay guitar», «anh trai»)'),
    ('loai_mong_doi (nguoi | nhom | bai_hat | album | cuoc_thi | giai | cong_ty | bat_ky)', 'loai_mong_doi (nguoi | nhom | cong_ty | dong_nhac | bat_ky)'),
    ('{\\"loai\\": mua | nam | cuoc_thi, \\"chi_dinh\\": từ chỉ định}', '{\\"loai\\": nam, \\"chi_dinh\\": từ chỉ định}'),
    ('{"loai": mua | nam | cuoc_thi, "chi_dinh": từ chỉ định}', '{"loai": nam, "chi_dinh": từ chỉ định}'),
    ("('mùa đó', 'năm ấy', 'cuộc thi đó')", "('năm ấy', 'năm đó')"),
    ('giai khi so giải, tac_pham khi so số bài…', 'truyen_cam_hung khi so số người chịu ảnh hưởng, san_xuat khi so số nghệ sĩ được sản xuất…'),
]

MO_TA_NGAN = {
    'cong_ty': 'hãng đĩa / label X ký hợp đồng; nghệ sĩ của hãng X',
    'nhom': 'nhóm / ban nhạc của X; thành viên, line-up của nhóm X',
    'san_xuat': 'X sản xuất cho ai; ai sản xuất / produce cho X',
    'dong_nghiep': 'X hợp tác / làm việc với ai nói chung (viết bài, sản xuất)',
    'truyen_cam_hung': 'ảnh hưởng / cảm hứng giữa hai nghệ sĩ', 'anh_huong_tu': 'X chịu ảnh hưởng từ ai; idol của X',
    'truyen_cam_hung_cho': 'X ảnh hưởng đến / truyền cảm hứng cho ai',
    'tranh_chap_hang': 'X kiện / tranh chấp với hãng đĩa nào', 'tach_nhom_solo': 'X rời nhóm nào để hát solo; ai tách nhóm X',
    'lap_hang': 'X thành lập / sáng lập hãng đĩa nào; ai lập hãng X',
}


def rules_intl(visible=None):
    """Khối luật chiều của các khoá quốc tế còn hiện (visible = tập khoá vai đang có; None = tất cả)."""
    ls = [t for k, t in RULES if visible is None or k in visible]
    return ('LUẬT KHOÁ (đồ thị quốc tế):\n- ' + '\n- '.join(ls)) if ls else ''


def sua_sys(text):
    for a, b in THAY_SYS:
        text = text.replace(a, b)
    return text
