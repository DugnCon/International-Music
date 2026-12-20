from app import domain as DOM
import re
MEANING = {'tac_gia': ('ai sáng tác / viết bài cho X; X hát nhạc của ai; bài X của ai', [('SANG_TAC', '<'), ('SANG_TAC_BAI', '<'), ('SANG_TAC_TIET_MUC', '<')]), 'viet_cho': ('X viết bài cho ai, ca sĩ nào hát nhạc của X', [('SANG_TAC', '>')]), 'sang_tac_bai': ('X sáng tác / viết những bài nào', [('SANG_TAC_BAI', '>'), ('SANG_TAC_TIET_MUC', '>')]), 'nguoi_hat': ('ai hát / trình bày / thể hiện bài, album hay tiết mục X', [('TRINH_BAY', '<'), ('BIEU_DIEN', '<')]), 'tac_pham': ('X hát / trình bày / biểu diễn những bài, album, tiết mục nào', [('TRINH_BAY', '>'), ('BIEU_DIEN', '>')]), 'hat_cung': ('X song ca, hát cùng, hợp ca với ai (chỉ khi câu nói rõ là hát)', [('SONG_CA', '~'), ('HOP_CA', '~')]), 'hoc_tro': ('học trò, thí sinh do X dìu dắt / huấn luyện', [('THAY_TRO', '>')]), 'thay': ('thầy, huấn luyện viên, người dìu dắt X', [('THAY_TRO', '<')]), 'nhom': ('X là thành viên nhóm nào; nhóm X gồm những ai', [('THANH_VIEN', '>'), ('THANH_VIEN', '<')] + ([('TACH_NHOM_SOLO', '>'), ('TACH_NHOM_SOLO', '<')] if DOM.INTL else [])), 'cong_ty': ('công ty, hãng đĩa, hãng thu âm (label) X trực thuộc / ký hợp đồng / công tác; hãng X có những nghệ sĩ nào' if DOM.INTL else 'công ty, trung tâm X trực thuộc / ký hợp đồng / công tác; công ty X có những nghệ sĩ trực thuộc nào', [('TRUC_THUOC', '>'), ('CONG_TAC_TAI', '>'), ('TRUC_THUOC', '<'), ('CONG_TAC_TAI', '<')]), 'hang_dia': ('hãng đĩa phát hành sản phẩm của X; hãng X phát hành sản phẩm của những ai', [('THUOC_HANG_DIA', '>'), ('THUOC_HANG_DIA', '<')]), 'giai': ('X đoạt / được đề cử giải gì, đạt giải / thứ hạng gì ở cuộc thi; ai đoạt giải X, ai vô địch cuộc thi X', [('DOAT_GIAI', '>'), ('DOAT_GIAI', '<'), ('DE_CU_GIAI', '>'), ('DE_CU_GIAI', '<'), ('DAT_GIAI_CUOC_THI', '>'), ('DAT_GIAI_CUOC_THI', '<')]), 'vai_tro_cuoc_thi': ('X làm giám khảo / huấn luyện viên (HLV) / cố vấn / thí sinh ở cuộc thi, chương trình nào (X đi thi / ngồi ghế nóng ở đâu)', [('THAM_GIA_CUOC_THI', '>')]), 'cuoc_thi': ('X thi / tham gia / đạt giải cuộc thi nào; ai tham gia cuộc thi X', [('THAM_GIA_CUOC_THI', '>'), ('THAM_GIA_CUOC_THI', '<'), ('DAT_GIAI_CUOC_THI', '>'), ('DAT_GIAI_CUOC_THI', '<')]), 'dong_nhac': ('X thuộc dòng nhạc / thể loại nào; ai thuộc dòng nhạc X', [('THUOC_DONG_NHAC', '>'), ('THUOC_DONG_NHAC', '<')]), 'gia_dinh': ('người thân, gia đình của X', [('NGUOI_THAN', '~')]), 'san_xuat': ('X sản xuất gì / sản xuất cho ai (producer); ai sản xuất cho X' if DOM.INTL else 'X sản xuất gì; ai sản xuất X', [('SAN_XUAT', '>'), ('SAN_XUAT', '<'), ('SAN_XUAT_CHO', '>'), ('SAN_XUAT_CHO', '<')]), 'album': ('bài X thuộc album nào; album X gồm bài nào', [('THUOC_ALBUM', '>'), ('THUOC_ALBUM', '<')]), 'cung_nhom': ('ai cùng nhóm nhạc với X; X và Y có chung nhóm không', [('THANH_VIEN', '>'), ('THANH_VIEN', '<')]), 'so_huu_album': ('album X là của nghệ sĩ nào; X thực hiện những album nào', [('TRINH_BAY', '<'), ('TRINH_BAY', '>')]), 'dong_nghiep': ('X hợp tác / làm việc / kết hợp với ai nói chung; đồng nghiệp trong ngành (hát cùng, viết bài cho / hát bài của, sản xuất, thầy – trò, cùng nhóm)', [('SONG_CA', '~'), ('HOP_CA', '~'), ('HOP_TAC', '~'), ('SANG_TAC', '>'), ('SANG_TAC', '<'), ('THAY_TRO', '>'), ('THAY_TRO', '<'), ('THANH_VIEN', '>'), ('SAN_XUAT', '>'), ('SAN_XUAT', '<')])}
MEANING.update({
    'anh_huong_tu': ('X chịu ảnh hưởng / lấy cảm hứng từ ai; ai truyền cảm hứng cho X; thần tượng âm nhạc của X', [('TRUYEN_CAM_HUNG', '>')]),
    'truyen_cam_hung_cho': ('X truyền cảm hứng / ảnh hưởng tới ai; ai chịu ảnh hưởng từ X, ai coi X là thần tượng', [('TRUYEN_CAM_HUNG', '<')]),
    'tranh_chap_hang': ('X tranh chấp / kiện / kiện tụng với hãng đĩa nào (bản quyền, hợp đồng); hãng X tranh chấp với nghệ sĩ nào',
                        [('TRANH_CHAP_HANG', '>'), ('TRANH_CHAP_HANG', '<')]),
    'tach_nhom_solo': ('X tách / rời nhóm nào để hoạt động solo, khi nào; thành viên nào của nhóm X tách ra hát solo',
                       [('TACH_NHOM_SOLO', '>'), ('TACH_NHOM_SOLO', '<')]),
    'lap_hang': ('X thành lập / sáng lập hãng đĩa nào, năm nào; ai thành lập hãng X', [('LAP_HANG', '>'), ('LAP_HANG', '<')])})
VERB = {('SAN_XUAT_CHO', '>'): 'sản xuất cho', ('SAN_XUAT_CHO', '<'): 'được sản xuất bởi', ('SANG_TAC', '>'): 'viết bài cho', ('SANG_TAC', '<'): 'hát bài của', ('SANG_TAC_BAI', '>'): 'sáng tác', ('SANG_TAC_BAI', '<'): 'được sáng tác bởi', ('SANG_TAC_TIET_MUC', '>'): 'sáng tác tiết mục', ('SANG_TAC_TIET_MUC', '<'): 'được sáng tác bởi', ('TRINH_BAY', '>'): 'trình bày', ('TRINH_BAY', '<'): 'được trình bày bởi', ('BIEU_DIEN', '>'): 'biểu diễn', ('BIEU_DIEN', '<'): 'được biểu diễn bởi', ('SONG_CA', '~'): 'song ca với', ('HOP_CA', '~'): 'hát chung trong tiết mục nhiều người (hợp ca) với', ('HOP_TAC', '~'): 'thường được nhắc cùng', ('NGUOI_THAN', '~'): 'là người thân của', ('THAY_TRO', '>'): 'là thầy / huấn luyện viên của', ('THAY_TRO', '<'): 'là học trò của', ('THANH_VIEN', '>'): 'là thành viên của', ('THANH_VIEN', '<'): 'có thành viên', ('TRUC_THUOC', '>'): 'ký hợp đồng với', ('TRUC_THUOC', '<'): 'có nghệ sĩ', ('CONG_TAC_TAI', '>'): 'công tác tại', ('CONG_TAC_TAI', '<'): 'có người công tác là', ('THUOC_HANG_DIA', '>'): 'phát hành qua', ('THUOC_HANG_DIA', '<'): 'phát hành sản phẩm của', ('DOAT_GIAI', '>'): 'đoạt', ('DOAT_GIAI', '<'): 'được trao cho', ('DE_CU_GIAI', '>'): 'được đề cử', ('DE_CU_GIAI', '<'): 'đề cử cho', ('DAT_GIAI_CUOC_THI', '>'): 'đạt giải tại', ('DAT_GIAI_CUOC_THI', '<'): 'có người đạt giải là', ('THAM_GIA_CUOC_THI', '>'): 'tham gia', ('THAM_GIA_CUOC_THI', '<'): 'có người tham gia là', ('THUOC_DONG_NHAC', '>'): 'thuộc dòng nhạc', ('THUOC_DONG_NHAC', '<'): 'gồm', ('SAN_XUAT', '>'): 'sản xuất', ('SAN_XUAT', '<'): 'được sản xuất bởi', ('THUOC_ALBUM', '>'): 'thuộc album', ('THUOC_ALBUM', '<'): 'gồm các bài', ('TRUYEN_CAM_HUNG', '>'): 'chịu ảnh hưởng từ', ('TRUYEN_CAM_HUNG', '<'): 'truyền cảm hứng cho', ('TRANH_CHAP_HANG', '>'): 'tranh chấp với hãng', ('TRANH_CHAP_HANG', '<'): 'có tranh chấp với', ('TACH_NHOM_SOLO', '>'): 'đi solo sau khi rời', ('TACH_NHOM_SOLO', '<'): 'có thành viên tách ra hát solo là', ('LAP_HANG', '>'): 'thành lập hãng', ('LAP_HANG', '<'): 'được thành lập bởi'}
UNIT = {'NGUOI': 'người', 'NHOM_NHAC': 'nhóm', 'BAI_HAT': 'bài', 'ALBUM': 'album', 'CONG_TY': 'hãng đĩa' if DOM.INTL else 'công ty', 'GIAI_THUONG': 'giải', 'CUOC_THI': 'cuộc thi', 'DONG_NHAC': 'dòng nhạc', 'TIET_MUC': 'tiết mục', 'SU_KIEN': 'sự kiện'}
WORK = {'BAI_HAT', 'ALBUM', 'TIET_MUC'}
RANK = {'quan_quan': 'quán quân', 'a_quan': 'á quân', 'hang_ba': 'hạng ba', 'top': 'vào top', 'giai_phu': 'giải phụ'}
ASK_RANK = [('quan_quan', 'quán quân|vô địch|giải nhất|thắng cuộc|chiến thắng|người thắng'), ('a_quan', 'á quân|giải nhì|hạng nhì'), ('hang_ba', 'hạng ba|giải ba|quý quân'), ('top', '\\btop\\b|lọt vào')]

def asked_rank(qs):
    for k, p in ASK_RANK:
        if re.search('(?i)(?<!\\w)(?:' + p + ')(?!\\w)', qs or ''):
            return k
    return None

def is_group_number(rel, form=None):
    return rel == 'HOP_CA' or (rel == 'SONG_CA' and form == 'hop_ca')

def valid_direction(head_source, head_target):
    out = {}
    for t, d in VERB:
        out[t, d] = head_source.get(t, set()) | head_target.get(t, set()) if d == '~' else head_source.get(t, set()) if d == '>' else head_target.get(t, set())
    return out

VERB_HEADS = {'SANG_TAC': ('viết', 'sáng tác', 'soạn'), 'SANG_TAC_BAI': ('viết', 'sáng tác', 'soạn'), 'TRINH_BAY': ('hát', 'trình bày', 'thể hiện'),
              'THAY_TRO': ('dạy', 'huấn luyện', 'dìu dắt', 'dẫn dắt')}


def _from_catalog():
    from app.nlu import relation_catalog as CAT
    MEANING.pop('so_huu_album', None)
    MEANING['hop_tac'] = ('X hợp tác với ai (quan hệ hợp tác ghi trong hộp thông tin)', [('HOP_TAC', '~')])
    d = MEANING['dong_nghiep'][0]
    MEANING['dong_nghiep'] = ('(phép lấy hợp) ' + d, CAT.lay_hop_edges())
    MEANING['vai_tro_cuoc_thi'] = ('(khoá cuoc_thi + ràng buộc vai) ' + MEANING['vai_tro_cuoc_thi'][0], MEANING['vai_tro_cuoc_thi'][1])


AN = set()


def an_nghia_khong_canh(edge_types):
    """Đánh dấu (AN) các nghĩa mà không loại cạnh nào của nó có trong đồ thị (đồng bộ với relation_catalog.an_khoa_khong_canh).
    KHÔNG xoá khỏi MEANING: nhiều nhánh trả lời (giới thiệu, chân dung) vẫn tra MEANING theo tên khoá; chỉ từ vựng LLM bỏ khoá ẩn."""
    from app.nlu import relation_catalog as CAT
    have = set(edge_types or ())
    if not have:
        return []
    gone = [k for k, (_, edges) in MEANING.items() if edges and not ({t for t, _ in edges} & have)]
    AN.clear()
    AN.update(gone)
    if 'dong_nghiep' in MEANING:   # phép lấy hợp: chỉ còn các cạnh của khoá chưa bị ẩn
        MEANING['dong_nghiep'] = (MEANING['dong_nghiep'][0], [x for x in CAT.lay_hop_edges() if x[0] in have])
    return gone


_from_catalog()
