import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.request
from pathlib import Path
from app.core import dialogue as DLG
FOLDER = Path(__file__).resolve().parent.parent / 'data'
FILE_Y = FOLDER / 'emb_y_hoi.json'
MODEL = os.environ.get('VEC_MODEL', 'bge-m3')
_KEY = threading.Lock()
_SUSPECT = {'den': 0.0}
_COUNT_SENTENCE = {}
_Y = None
STATS = {'goi': 0, 'giay': 0.0, 'loi': 0}

def enabled():
    return os.environ.get('VEC') == '1'

def _remote_url():
    return os.environ.get('VEC_REMOTE', 'http://127.0.0.1:11437')

def remote(path, d, timeout=None):
    if time.time() < _SUSPECT['den']:
        return None
    t0 = time.time()
    try:
        req = urllib.request.Request(_remote_url() + path, json.dumps(d, ensure_ascii=False).encode(), {'Content-Type': 'application/json'})
        out = json.loads(urllib.request.urlopen(req, timeout=timeout or float(os.environ.get('VEC_TIMEOUT', '3'))).read())
    except Exception as ex:
        STATS['loi'] += 1
        if 'refused' in str(ex) or 'Name or service' in str(ex):
            _SUSPECT['den'] = time.time() + 60
        return None
    STATS['goi'] += 1
    STATS['giay'] += time.time() - t0
    return out.get('scores')

def passage_scores(q, texts, max_=None):
    if not enabled() or not texts:
        return None
    return remote('/score', {'q': q, 'passages': list(texts), 'toi_da': max_ or MAX_LEAK})

def _url():
    return os.environ.get('VEC_URL') or os.environ.get('LLM_BASE_URL', 'http://127.0.0.1:11435/v1').replace('/v1', '') + '/api/embed'

def embed(texts, timeout=None):
    if not texts:
        return []
    if time.time() < _SUSPECT['den']:
        return None
    t0 = time.time()
    try:
        body = json.dumps({'model': MODEL, 'input': list(texts)}).encode()
        req = urllib.request.Request(_url(), body, {'Content-Type': 'application/json'})
        out = json.loads(urllib.request.urlopen(req, timeout=timeout or float(os.environ.get('VEC_TIMEOUT', '2'))).read())['embeddings']
    except Exception as ex:
        STATS['loi'] += 1
        if 'refused' in str(ex) or 'Name or service' in str(ex):
            _SUSPECT['den'] = time.time() + 60
        return None
    STATS['goi'] += 1
    STATS['giay'] += time.time() - t0
    return [_canon(v) for v in out]

def _canon(v):
    n = math.sqrt(sum((x * x for x in v))) or 1.0
    return [x / n for x in v]

def cos(a, b):
    return sum((x * y for x, y in zip(a, b)))
PHRASING = {'SONG_CA': ['X song ca với ai', 'X hát song ca với Y', 'X hát cặp với ai', 'X hát đôi với ai', 'ai từng hát với X', 'X và Y có hát chung bài nào không', 'X hát cùng ai', 'X song ca những bài nào với Y'], 'HOP_CA': ['X hợp ca với ai', 'X hát tập thể cùng những ai', 'X đồng ca với Y', 'X góp mặt trong tiết mục chung với ai', 'X hát chung trong tiết mục nhiều người với ai'], 'HOP_TAC': ['X hợp tác với ai', 'X kết hợp với Y', 'X collab với ai', 'X feat với ai', 'X làm việc chung với Y', 'X góp giọng trong bài của ai', 'X bắt tay với nghệ sĩ nào'], 'BIEU_DIEN': ['X biểu diễn cùng ai', 'ai từng đứng chung sân khấu với X', 'X diễn chung với Y', 'X đi show cùng ai', 'X lưu diễn cùng ai', 'X biểu diễn trong chương trình nào'], 'SANG_TAC': ['X viết bài cho ai', 'X sáng tác cho ca sĩ nào', 'ai hát nhạc của X', 'X là nhạc sĩ của Y à', 'X đã viết nhạc cho những ai', 'bài của X được ai hát', 'X hát nhạc của nhạc sĩ nào', 'ai viết bài cho X'], 'SANG_TAC_BAI': ['ai sáng tác bài X', 'bài X do ai viết', 'tác giả bài X là ai', 'X sáng tác những bài nào', 'X viết được bao nhiêu bài', 'nhạc sĩ nào viết X', 'X có những sáng tác nào', 'bài X của ai'], 'TRINH_BAY': ['X hát những bài nào', 'ai hát bài X', 'bài X do ca sĩ nào trình bày', 'X thể hiện bài gì', 'X có những bài hát nào', 'bài hit của X', 'ca sĩ nào hát X'], 'SAN_XUAT': ['ai sản xuất bài X', 'X là producer của bài nào', 'ai phối khí bài X', 'X làm nhạc cho ai', 'nhà sản xuất của X là ai'], 'THAY_TRO': ['X là học trò của ai', 'ai dìu dắt X', 'thầy của X là ai', 'X ở đội của ai', 'X huấn luyện những thí sinh nào', 'học trò của X là ai', 'X dạy hát cho ai', 'X ra lò từ đội của ai'], 'NGUOI_THAN': ['X là gì của Y', 'X có anh chị em nào làm nghệ sĩ không', 'người thân của X là ai', 'X và Y có họ hàng không', 'em trai của X là ai', 'gia đình X có ai đi hát'], 'THUOC_ALBUM': ['bài X nằm trong album nào', 'album X gồm những bài nào', 'bài X thuộc đĩa nào'], 'DOAT_GIAI': ['X đoạt giải gì', 'X nhận được giải thưởng nào', 'X thắng giải gì', 'X được vinh danh ở giải nào', 'X giành bao nhiêu giải', 'X ẵm giải gì', 'ai đoạt giải X'], 'DE_CU_GIAI': ['X được đề cử giải gì', 'X lọt đề cử ở đâu', 'X có đề cử nào', 'X vào đề cử giải X bao nhiêu lần'], 'THAM_GIA_CUOC_THI': ['X tham gia cuộc thi nào', 'X đi thi gì', 'X từng dự thi chương trình nào', 'X làm giám khảo chương trình nào', 'X ngồi ghế nóng ở đâu', 'X làm huấn luyện viên chương trình nào', 'ai tham gia cuộc thi X', 'X ra lò từ cuộc thi nào'], 'DAT_GIAI_CUOC_THI': ['ai là quán quân X', 'X đạt giải gì ở cuộc thi', 'X vô địch cuộc thi nào', 'á quân X là ai', 'ai thắng cuộc thi X năm 2012', 'X về nhất cuộc thi nào', 'X đứng thứ mấy ở cuộc thi'], 'THANH_VIEN': ['X là thành viên nhóm nào', 'nhóm X gồm những ai', 'X ở ban nhạc nào', 'thành viên của X là ai', 'X có mấy thành viên', 'X từng ở nhóm nhạc nào', 'ai rời nhóm X'], 'TRUC_THUOC': ['X thuộc công ty nào', 'ai quản lý X', 'X ký hợp đồng với công ty nào', 'X trực thuộc trung tâm nào', 'X về đội công ty nào', 'công ty X có những nghệ sĩ nào', 'X đầu quân cho công ty nào'], 'THUOC_HANG_DIA': ['X phát hành đĩa qua hãng nào', 'hãng đĩa của X là gì', 'X ra album với hãng thu âm nào', 'hãng X phát hành cho ai'], 'TRUYEN_CAM_HUNG': ['X chịu ảnh hưởng từ ai', 'ai truyền cảm hứng cho X', 'X lấy cảm hứng từ ai', 'thần tượng của X là ai', 'X truyền cảm hứng cho những ai', 'ai chịu ảnh hưởng từ X'], 'TRANH_CHAP_HANG': ['X có kiện hãng đĩa nào không', 'X tranh chấp với hãng nào', 'X có tranh chấp bản quyền với hãng thu âm nào', 'hãng X từng bị nghệ sĩ nào kiện'], 'TACH_NHOM_SOLO': ['X rời nhóm đi solo khi nào', 'X tách khỏi nhóm nào để hát solo', 'thành viên nào của X tách nhóm đi solo', 'ai rời nhóm X để hát solo'], 'LAP_HANG': ['X lập hãng đĩa nào', 'X thành lập hãng thu âm nào', 'ai sáng lập hãng X', 'X có hãng đĩa riêng không'], 'THUOC_DONG_NHAC': ['X hát dòng nhạc gì', 'X theo thể loại nào', 'phong cách âm nhạc của X là gì', 'X hát bolero hay nhạc trẻ', 'X có hát nhạc vàng không', 'những ai hát dòng nhạc X'], 'ngay_sinh': ['X sinh năm nào', 'X bao nhiêu tuổi', 'năm sinh của X', 'X sinh ngày nào', 'X tuổi con gì', 'X năm nay mấy tuổi'], 'noi_sinh': ['X sinh ở đâu', 'X sinh ra tại đâu', 'nơi sinh của X', 'X chào đời ở tỉnh nào'], 'que_quan': ['quê X ở đâu', 'X người tỉnh nào', 'X quê ở đâu', 'X xuất thân từ đâu', 'X là người miền nào', 'X gốc ở đâu'], 'ten_khai_sinh': ['tên thật của X là gì', 'tên khai sinh của X', 'X tên đầy đủ là gì', 'họ tên thật của X'], 'ten_that': ['tên thật của X là gì', 'X tên thật là gì', 'tên cúng cơm của X'], 'nghe_danh': ['nghệ danh của X là gì', 'biệt danh của X', 'vì sao X có tên như vậy', 'X còn được gọi là gì'], 'nghe_nghiep': ['X làm nghề gì', 'X là ca sĩ hay nhạc sĩ', 'công việc của X là gì', 'X đang làm gì'], 'nghe': ['X làm nghề gì', 'nghề nghiệp của X', 'X làm công việc gì'], 'nam_hoat_dong': ['X hoạt động từ năm nào', 'X ra mắt năm nào', 'X debut khi nào', 'X vào nghề bao lâu rồi', 'X đi hát từ khi nào', 'nhóm X thành lập năm nào'], 'hien_tai': ['X dạo này ra sao', 'X bây giờ làm gì', 'X hiện nay còn hát không', 'gần đây X thế nào'], 'gioi_thieu': ['X là ai', 'giới thiệu về X', 'kể về X', 'thông tin về X', 'tiểu sử của X', 'cho mình biết về X'], 'qua_doi': ['X mất năm nào', 'X qua đời khi nào', 'X còn sống không', 'X mất ở đâu', 'X từ trần năm bao nhiêu'], 'phat_hanh': ['bài X phát hành năm nào', 'bài X ra đời khi nào', 'album X ra mắt năm nào', 'bài X dài bao nhiêu phút'], 'hoc_van': ['X học trường nào', 'X tốt nghiệp ở đâu', 'X học nhạc viện không', 'X được đào tạo ở đâu', 'X học hành thế nào'], 'danh_hieu': ['X có danh hiệu gì', 'X là nghệ sĩ nhân dân không', 'X được phong nghệ sĩ ưu tú chưa', 'X là NSND hay NSƯT'], 'vo_chong': ['vợ X là ai', 'chồng X là ai', 'X lấy ai', 'X lên xe hoa với ai', 'X kết hôn với Y', 'X cưới ai', 'X đã lập gia đình chưa', 'người yêu của X là ai', 'X ly hôn chưa'], 'con_cai': ['X có mấy con', 'con của X là ai', 'X có con chưa', 'con trai X tên gì'], 'cha_me': ['bố mẹ X là ai', 'bố của X là ai', 'mẹ X là ai', 'X là con của ai'], 'nhac_cu': ['X chơi nhạc cụ gì', 'X biết chơi đàn không', 'X chơi guitar hay piano'], 'noi_bat': ['bài nổi tiếng nhất của X', 'X có bài hit nào', 'bài thành công nhất của X', 'X nổi tiếng với bài gì']}
GROUP_HAS_KEY = {'danh_tinh': ['ten_khai_sinh', 'ten_that', 'nghe_danh'], 'sinh': ['ngay_sinh', 'noi_sinh', 'que_quan'], 'mat': ['qua_doi'], 'gia_dinh': ['vo_chong', 'con_cai', 'cha_me', 'NGUOI_THAN'], 'nghe_su_nghiep': ['nghe_nghiep', 'nghe', 'nam_hoat_dong', 'hien_tai', 'nhac_cu', 'noi_bat'], 'hoc_van_danh_hieu': ['hoc_van', 'danh_hieu']}

def _phrasing_domain():
    """Lớp phủ cách nói theo lĩnh vực: quốc tế đọc thêm app/data/phrasing_intl.json (thay mục cùng khoá)."""
    from app import domain as DOM
    if not DOM.INTL:
        return PHRASING
    try:
        extra = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'phrasing_intl.json'), encoding='utf-8')).get('phrasing') or {}
    except Exception:
        extra = {}
    return {**PHRASING, **extra}


def phrasings():
    from app.nlu import constraint_matcher
    out = {}
    ph = _phrasing_domain()
    for k, v in constraint_matcher.QH.items():
        out[k] = list(dict.fromkeys(ph.get(k, []) + [f'X {c}' for c in v.get('cach_noi', [])[:12]]))
    return out

def _hash(s):
    return hashlib.sha1(s.encode()).hexdigest()[:16]

def intent_index():
    return None

def mask_names(q, name_val=()):
    ms = sorted(dict.fromkeys(list(name_val) + list(DLG.find_mentions(q))), key=len, reverse=True)
    out, label = (q, iter(['X', 'Y', 'Z', 'W'] + ['V'] * 10))
    for m in ms:
        if m and re.search(re.escape(m), out, re.I):
            out = re.sub(re.escape(m), next(label), out, flags=re.I)
    return out

def sentence_vector(sentence_mode):
    if sentence_mode in _COUNT_SENTENCE:
        return _COUNT_SENTENCE[sentence_mode]
    v = embed([sentence_mode])
    if v is None:
        return None
    _COUNT_SENTENCE[sentence_mode] = v[0]
    if len(_COUNT_SENTENCE) > 5000:
        _COUNT_SENTENCE.clear()
    return v[0]

def intent_scores(q, name_val=(), poem=False):
    if not enabled():
        return None
    s = remote('/intent', {'q': mask_names(q, name_val), 'phrasings': phrasings()}, timeout=30)
    if not s:
        return None
    if poem:
        return s
    tb = sum(s.values()) / len(s)
    mx = max(s.values())
    return {k: max(0.0, (x - tb) / (mx - tb)) if mx > tb else 0.0 for k, x in s.items()}
COUNTER = FOLDER / 'chi_muc' / 'bo_dem'
DIRECTION = 1024
_COUNT = {}
MAX_LEAK = int(os.environ.get('VEC_LO', '48'))

def passage_vectors(texts, max_=None):
    return [None] * len(texts)

def _hash_full(t):
    return hashlib.sha1(t.encode()).hexdigest()
VEC_VAR = float(os.environ.get('VEC_BIEN', '0.02'))

def profile_text(i):
    try:
        t = DLG.candidate_context(i)
    except Exception:
        t = DLG.orig(DLG.D['node'][i]['name']) if i in DLG.D.get('node', {}) else str(i)
    return re.sub('[*•]+', '', str(t)).strip()[:600]

def candidate_scores(q, m, ids):
    if not enabled() or len(ids) < 2:
        return None
    sentence = re.sub(re.escape(m), 'X', q, flags=re.I) if m else q
    sc = passage_scores(sentence, [profile_text(i) for i in ids])
    if not sc:
        return None
    out = {i: x for i, x in zip(ids, sc) if x is not None}
    return out if len(out) >= 2 else None
_WORD_Y = None

def description_context(q, m):
    global _WORD_Y
    from app.nlu import info_tiers as TIERS
    if _WORD_Y is None:
        _WORD_Y = set().union(*[TIERS.keywords(c) for cs in phrasings().values() for c in cs])
    sentence = q
    for x in sorted(set([m] + list(DLG.find_mentions(q))), key=len, reverse=True):
        sentence = re.sub(re.escape(x), ' ', sentence, flags=re.I) if x else sentence
    return TIERS.keywords(sentence) - _WORD_Y - {'x', 'y'}

def vector_boost(cos_score):
    if not cos_score:
        return {}
    mx = max(cos_score.values())
    return {i: max(-1.0, (x - mx) / VEC_VAR) for i, x in cos_score.items()}
