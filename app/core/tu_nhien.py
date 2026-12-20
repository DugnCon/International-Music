"""Luồng hội thoại tự nhiên (bật bằng HOI_THOAI_TU_NHIEN=1; tắt thì giữ nguyên luồng cũ làm bản dự phòng).

Không gọi LLM: mọi câu nói đều lấy từ ngân hàng mẫu viết tay dưới đây, chọn ngẫu nhiên để câu chữ đổi khác giữa các lượt.
Ba việc:
  1. small_talk(q)            – chào hỏi / cảm ơn / tạm biệt / khen / chê … nói như người thật.
  2. phan_bac(q, tra_loi)     – người dùng khẳng định sai (hoặc đúng) một điều có / không: mở đầu bằng câu bác bỏ / đồng tình lịch sự,
                                 phần bằng chứng từ đồ thị giữ nguyên phía sau.
  3. nhac_gioi_tinh(...)      – người dùng gọi sai giới (cô ấy / anh ấy / ông / bà …) so với dữ liệu: nhắc nhẹ rồi vẫn trả lời.
Tất cả đều chung cho mọi nghệ sĩ / câu hỏi, không có luật riêng cho tên nào.
"""
from app import domain as DOM
import os
import random
import re


def bat():
    return os.environ.get('HOI_THOAI_TU_NHIEN', '0') == '1'


def _chon(ds, **kw):
    return random.choice(ds).format(**kw)


# ---------------------------------------------------------------- 1. trò chuyện xã giao
_XA_GIAO = [
    ('chao', r'(?:xin\s+)?chào(?:\s+(?:bạn|cậu|em|anh|chị|bot|nhé|nha|buổi sáng|buổi tối))*|hello|hi|hey|alo|a lô|hế lô',
     ['Chào bạn! Hôm nay bạn muốn nghe kể về ca sĩ, nhạc sĩ hay bài hát nào nè?',
      'Chào bạn nha. Mình đang rảnh, bạn hỏi gì về nhạc Việt cứ hỏi nhé.',
      'Hi bạn! Có nghệ sĩ nào bạn đang tò mò không, mình kể cho nghe.',
      'Chào bạn, rất vui gặp bạn. Bạn muốn tìm hiểu ai hay bài nào trước?']),
    ('cam_on', r'(?:cảm|cám)\s*ơn(?:\s+(?:bạn|nhiều|nha|nhé|nhiều nha|nhiều nhé|bạn nhiều))*|thanks?(?:\s+you)?|tks|thank\s*u',
     ['Không có gì đâu bạn, có gì cứ hỏi tiếp nha.',
      'Dạ không có chi, mình vui vì giúp được bạn.',
      'Có gì đâu, bạn còn muốn biết thêm ai nữa không?',
      'Rất sẵn lòng! Lúc nào cần tra nhạc Việt thì gọi mình nhé.']),
    ('tam_biet', r'tạm biệt|bye(?:\s*bye)?|bai bai|hẹn gặp lại|mình đi đây|đi ngủ đây|ngủ đây|thôi nhé|thôi nha',
     ['Tạm biệt bạn, hẹn gặp lại nha!',
      'Bye bạn, chúc bạn nghe nhạc vui vẻ.',
      'Hẹn gặp lại bạn lần sau nhé, lúc nào cần cứ quay lại.',
      'Chào bạn nha, chúc bạn một ngày thật nhiều bài hay.']),
    ('hoi_tham', r'(?:bạn\s+)?(?:có\s+)?(?:khỏe|khoẻ|ổn)\s+không|dạo này (?:bạn\s+)?(?:thế nào|sao rồi|ra sao)|bạn (?:thế nào|sao rồi)',
     ['Mình vẫn ổn, cảm ơn bạn hỏi thăm! Còn bạn, hôm nay muốn nghe chuyện về ai?',
      'Mình khỏe re nè. Bạn thì sao, có bài nào đang nghe đi nghe lại không?',
      'Ổn lắm bạn ạ, đang chờ bạn hỏi chuyện nhạc đây.']),
    ('la_ai', r'bạn là ai|bạn tên (?:là )?gì|bạn làm (?:được )?(?:gì|những gì)|bạn biết (?:làm )?gì|bạn giúp (?:được )?gì',
     ['Mình là trợ lý tra cứu nhạc Việt: hỏi mình về ca sĩ, nhạc sĩ, bài hát, ai hát cùng ai, ai viết bài cho ai, giải thưởng, cuộc thi… đều được.',
      'Mình là bạn đồng hành mê nhạc Việt nè. Bạn có thể hỏi tiểu sử nghệ sĩ, bài hát của họ, họ từng hợp tác với ai hay đoạt giải gì.',
      'Mình chuyên kể chuyện nhạc Việt: nghệ sĩ, bài hát, các lần song ca, giải thưởng. Bạn thử hỏi một cái tên xem.']),
    ('khen', r'(?:hay|giỏi|tuyệt|xịn|đỉnh|chuẩn|đúng)\s*(?:quá|thật|ghê|lắm|vậy|thế|á|đó)?(?:\s+(?:bạn|ơi|nha|nhé))*|tuyệt vời|good(?:\s+job)?|nice|ok lắm|được đấy',
     ['Hihi, cảm ơn bạn! Còn gì muốn hỏi nữa không nè?',
      'Bạn khen làm mình vui ghê. Hỏi tiếp đi bạn!',
      'Cảm ơn bạn nha, mình sẽ cố gắng hơn nữa.']),
    ('che', r'(?:sai|dở|tệ|chán|kém)\s*(?:rồi|quá|thế|vậy|ghê|lắm)?(?:\s+(?:bạn|ơi|nha|nhé))*|không đúng(?:\s+rồi)?|nhầm rồi',
     ['Ôi, mình xin lỗi nha. Bạn nói rõ chỗ nào chưa đúng để mình xem lại giúp bạn nhé.',
      'Vậy là mình chưa chuẩn rồi, xin lỗi bạn. Bạn chỉ giúp mình tên hoặc chi tiết đúng được không?',
      'Mình xin lỗi vì câu trả lời chưa đúng ý. Bạn hỏi lại cụ thể hơn chút, mình tra kỹ hơn nha.']),
    ('cuoi', r'(?:ha|he|hi|hehe|haha|hihi|kk|kaka|lol|=\)\)|:\)\)?)+',
     ['Hihi, bạn vui ghê. Muốn nghe thêm chuyện về nghệ sĩ nào không?',
      'Haha, vậy là ổn rồi. Hỏi tiếp đi bạn ơi!']),
    ('dong_y', r'(?:ok|oke|okay|ừ|ừm|uh|ờ|được rồi|vậy à|thế à|à|ồ|vâng|dạ|hiểu rồi|biết rồi)(?:\s+(?:bạn|nha|nhé|ạ))*',
     ['Ừa bạn. Có gì muốn hỏi thêm cứ nói nha.',
      'Okie, bạn cần gì thêm thì mình ở đây.',
      'Dạ vâng, bạn muốn tìm hiểu tiếp ai không?']),
]
_XA_GIAO = [(k, re.compile(r'(?i)^\s*(?:' + p + r')\s*[!.?~…]*\s*$'), DOM.ap(ds)) for k, p, ds in _XA_GIAO]


def small_talk(q):
    """Câu xã giao viết tay khi cả câu chỉ là xã giao (không kèm câu hỏi nhạc); None khi không khớp."""
    s = re.sub(r'[\s,]+', ' ', q or '').strip()
    if not s or len(s.split()) > 9:
        return None
    for _, rx, ds in _XA_GIAO:
        if rx.match(s):
            return random.choice(ds)
    return None


_XA_GIAO_CHUNG = [
    'Mình nghe nè! Bạn muốn nói chuyện về nghệ sĩ hay bài hát nào?',
    'Hihi, mình chủ yếu rành chuyện nhạc Việt thôi. Bạn thử hỏi về một ca sĩ bạn thích xem.',
    'Vậy hả bạn. Nếu muốn, mình kể cho bạn nghe về một nghệ sĩ hay bài hát nào đó nhé.',
]
_XA_GIAO_CHUNG = DOM.ap(_XA_GIAO_CHUNG)  # lĩnh vực theo APP_DOMAIN (app/domain.py)


def xa_giao_chung():
    """Câu đáp xã giao chung (viết tay) khi lượt là xã giao nhưng không khớp nhóm nào."""
    return random.choice(_XA_GIAO_CHUNG)


# ---------------------------------------------------------------- 2. phản bác / đồng tình có bằng chứng
# Người dùng khẳng định PHỦ ĐỊNH ("X hát cùng Y đâu", "làm gì có", "X chưa từng …")
RE_KHANG_DINH_KHONG = re.compile(r'(?i)(?:làm gì có|làm sao có|đâu có|có\s+\S+(?:\s+\S+){0,8}\s+đâu|\bđâu\s*[!?.]*\s*$|không hề|chưa (?:bao giờ|từng|hề)|'
                                 r'không phải đâu|mình (?:nghĩ|thấy|nhớ) là không|chắc (?:là )?không)')
# Người dùng khẳng định KHẲNG ĐỊNH ("theo mình biết X có hát …", "mình nhớ là …", "X hát bài Y mà")
RE_KHANG_DINH_CO = re.compile(r'(?i)(?:theo (?:như )?(?:mình|tôi|em|tớ) (?:biết|nhớ)|(?:mình|tôi|em|tớ) (?:nhớ|nghe|đọc|thấy) (?:là|nói|rằng)|nghe nói|chắc chắn (?:là )?|'
                              r'rõ ràng (?:là )?|\bmà\s*[!?.]*\s*$|\bchứ\s*[!?.]*\s*$|đúng không|phải không|đúng chứ|phải chứ)')
RE_DAU_HOI_NOI = re.compile(r'(?i)(?<!\w)(?:ở|tại|từ|về|đi|nơi|chỗ|nơi nào|bắt đầu từ)\s+đâu(?!\w)')
RE_MO_CO_KHONG = re.compile(r'^\s*(Có|Không|Chưa)\s*(?:[.,!:;]|\s[—–-])\s*')

_BAC_CO = [  # dữ liệu nói CÓ, người dùng bảo không
    'Thật ra là có đó bạn ạ. ',
    'Hình như bạn nhớ nhầm chút rồi, mình thấy là có nhé. ',
    'Ồ, chỗ này mình thấy khác bạn một xíu: có đấy. ',
    'Mình nghĩ là có nha bạn, để mình dẫn ra cho bạn xem. ',
]
_BAC_KHONG = [  # dữ liệu nói KHÔNG / CHƯA, người dùng bảo có
    'Hmm, chỗ này chắc bạn nhầm rồi: mình chưa thấy ghi nhận như vậy. ',
    'Mình e là không phải đâu bạn ạ. ',
    'Theo những gì mình tra được thì không như bạn nói đâu. ',
    'Chưa đúng lắm bạn ơi, mình không thấy điều đó. ',
]
_DONG_Y_CO = ['Đúng rồi bạn, có đấy. ', 'Chuẩn luôn, bạn nhớ đúng rồi. ', 'Đúng vậy nè. ']
_DONG_Y_KHONG = ['Đúng như bạn nói, không có đâu. ', 'Bạn nói đúng đó, mình cũng không thấy. ', 'Chuẩn rồi, không có nha. ']


def lap_truong(q):
    """'co' / 'khong' khi người dùng đang khẳng định một điều (không phải hỏi trống); None khi chỉ hỏi."""
    q = RE_DAU_HOI_NOI.sub(' ', q or '')  # 'ở đâu', 'từ đâu' … là hỏi nơi chốn, không phải phủ định
    if RE_KHANG_DINH_KHONG.search(q):
        return 'khong'
    if RE_KHANG_DINH_CO.search(q):
        return 'co'
    return None


RE_CO_KHONG_HOI = re.compile(r'(?i)(?<!\w)(?:có|từng|đã|cùng|chung|với)(?!\w)')
RE_HOI_DANH_SACH = re.compile(r'(?i)(?<!\w)(?:những|nào|bao nhiêu|mấy|gì|ai)(?!\w)')


def phan_bac(q, tra_loi, co=None):
    """Đổi chữ mở đầu 'Có.' / 'Không.' / 'Chưa.' thành câu bác bỏ hoặc đồng tình tự nhiên theo lập trường người dùng.
    Câu trả lời không mở bằng Có / Không: dùng cờ co (đáp án có / không từ đồ thị) nếu câu là một khẳng định có / không
    (không phải câu hỏi danh sách). Phần còn lại (bằng chứng từ đồ thị) giữ nguyên."""
    lt = lap_truong(q)
    if not lt or not (tra_loi or '').strip():
        return tra_loi
    m = RE_MO_CO_KHONG.match(tra_loi)
    if m:
        du_lieu = 'co' if m.group(1) == 'Có' else 'khong'
        than = tra_loi[m.end():].lstrip()
    elif isinstance(co, bool) and not RE_HOI_DANH_SACH.search(q) and RE_CO_KHONG_HOI.search(q):
        du_lieu, than = ('co' if co else 'khong'), tra_loi.lstrip()
    else:
        return tra_loi
    if not than:
        return tra_loi
    if du_lieu == lt:
        mo = random.choice(_DONG_Y_CO if du_lieu == 'co' else _DONG_Y_KHONG)
    else:
        mo = random.choice(_BAC_CO if du_lieu == 'co' else _BAC_KHONG)
    return mo + than


# ---------------------------------------------------------------- 3. nhắc nhẹ khi gọi sai giới
GIOI_CHU = {'nam': 'nam', 'nu': 'nữ'}
DAI_TU_DUNG = {('nam', False): 'anh ấy', ('nu', False): 'cô ấy', ('nam', True): 'ông ấy', ('nu', True): 'bà ấy'}
_NHAC_GIOI = [
    'À, {ten} là {gioi} nhé, nên gọi là {dung} mới đúng nha. Còn điều bạn hỏi thì đây:',
    'Nhỏ xíu thôi: {ten} là nghệ sĩ {gioi}, bạn vừa gọi là "{goi}" đó. Mình trả lời tiếp nè:',
    'Bạn ơi, {ten} là {gioi} chứ không phải {gioi_sai} đâu, {dung} nha. Về câu hỏi của bạn:',
    'Mình đính chính một chút: {ten} là {gioi} nhé, gọi là {dung} mới chuẩn. Còn đây là thông tin bạn cần:',
]
_TRA_GIOI = [
    '{ten} là {gioi} bạn nhé.',
    '{ten} là nghệ sĩ {gioi} đó bạn.',
    'Theo thông tin mình có, {ten} là {gioi} nha.',
]


def nhac_gioi_tinh(ten, gioi_that, goi, gia=False):
    """Câu nhắc nhẹ khi đại từ người dùng (goi) mang giới khác dữ liệu (gioi_that)."""
    if gioi_that not in GIOI_CHU:
        return None
    dung = DAI_TU_DUNG[(gioi_that, bool(gia))]
    return _chon(_NHAC_GIOI, ten=ten, gioi=GIOI_CHU[gioi_that], gioi_sai=GIOI_CHU['nu' if gioi_that == 'nam' else 'nam'], dung=dung, goi=goi)


RE_HOI_GIOI = re.compile(r'(?i)giới tính|\bnam hay (?:là )?nữ\b|\bnữ hay (?:là )?nam\b|\btrai hay (?:là )?gái\b|\bgái hay (?:là )?trai\b|đàn ông hay đàn bà|là con trai hay con gái|là nam (?:à|hả|ư|sao|phải không)|là nữ (?:à|hả|ư|sao|phải không)')


def tra_loi_gioi(ten, gioi, tu_nhien=False):
    if gioi not in GIOI_CHU:
        return None
    if not tu_nhien:
        return f'{ten} là {GIOI_CHU[gioi]}.'
    return _chon(_TRA_GIOI, ten=ten, gioi=GIOI_CHU[gioi])
