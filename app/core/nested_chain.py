"""Câu hỏi NHIỀU BƯỚC LỒNG TRONG MỘT CÂU (app quốc tế, đợt Q).

Gốc lỗi: khung câu hỏi (question_frame.py → frame_check.py → pipeline) chỉ có MỘT bước «chủ thể → quan hệ → ?»: mỗi câu con giữ đúng
một subject / relation. Cụm danh từ lồng «chồng của X», «nhóm mà X từng là thành viên», «người đã truyền cảm hứng cho X» không có ô
nào để ghi bước giữa – LLM ghi nó vào constraints (vd ten_chua = «chồng của e1») rồi bị lọc bỏ (constraint_in_text), còn subject gắn
vào tên duy nhất trong câu (X). Kết quả: trả lời bước NGOÀI cho chính X (hãng của Beyoncé thay vì của chồng cô).

Cách làm (luật chung, không theo tên): nhận dạng các cụm danh từ lồng tiếng Việt quanh một tên đã nhận ra, giải TỪ TRONG RA NGOÀI trên
đồ thị (catalog_query.run, cùng danh mục quan hệ của app), thay cụm bằng thực thể tìm được rồi lặp; khi phần còn lại chỉ còn là câu hỏi
một bước thì giao cho luồng thường (pipeline._one_turn) với tên đã thay. Bước giữa ra nhiều nút thì hỏi bước ngoài theo từng nút (có
giới hạn). Mỗi bước giữa ghi cạnh vào bằng chứng của lượt (pipeline.record_evidence) để tab Nguồn hiện đủ đường đi, và câu trả lời nêu
rõ bước giữa trước. Bật / tắt bằng CHUOI_BUOC (mặc định 1); chỉ chạy khi DOM.INTL.
"""
import os
import re

from app import domain as DOM
from app.core import dialogue as DLG

D = DLG.D
MAX_MID = 10       # số nút tối đa mỗi bước giữa được đi tiếp
MAX_SHOW = 10      # số tên tối đa nêu trong câu bước giữa
MAX_HOPS = 4       # độ sâu: số bước lồng tối đa giải trong một câu
MAX_CALLS = 4      # số lần hỏi bước ngoài tối đa (tổ hợp các nút; mỗi lần có thể gọi LLM)
PH = '⟦{}⟧'          # ⟦k⟧ – chỗ của một tập thực thể đã biết
RE_PH = re.compile('⟦(\\d+)⟧')


def bat():
    return DOM.INTL and os.environ.get('CHUOI_BUOC', '1') == '1'


# ---------------------------------------------------------------- từ vựng
# loại đáp án theo danh từ đầu cụm
P = ('NGUOI', 'NHOM_NHAC')
HEAD_TYPES = [
    (r'nhóm nhạc|nhóm|ban nhạc|ban', ('NHOM_NHAC',)),
    (r'hãng đĩa|hãng thu âm|hãng|công ty|nhãn đĩa', ('CONG_TY',)),
    (r'nhà sản xuất|người|nghệ sĩ|ca sĩ|nhạc sĩ|rapper', P),
]
HEAD = r'(?:những\s+|các\s+)?(?:' + '|'.join(h for h, _ in HEAD_TYPES) + r')'
TYPE_WORD = r'(?:(?P<tw>nhóm nhạc|nhóm|ban nhạc|ca sĩ|nghệ sĩ|rapper|nhạc sĩ|nhà sản xuất|hãng đĩa|hãng|công ty)\s+)?'
AUX = r'(?:(?:đã\s+từng|đã|từng|đang|có|cũng|vốn)\s+)*'


def head_types(head):
    h = re.sub(r'^(?:những|các)\s+', '', (head or '').lower().strip())
    for pat, ty in HEAD_TYPES:
        if re.fullmatch(pat, h):
            return ty
    return None


# Danh từ quan hệ «<N> của X»: (mẫu, khoá danh mục, ẩn số khi X là chủ sở hữu, loại đáp án, lọc người thân, giới)
# Chiều theo relation_catalog: thanh_vien NGUOI→NHOM; san_xuat nhà sản xuất→nghệ sĩ; truyen_cam_hung A→B = A chịu ảnh hưởng từ B;
# lap_hang người lập→hãng; cong_ty nghệ sĩ→hãng; viet_cho người viết→người được viết.
NOUN_REL = [
    (r'người chồng|chồng', 'gia_dinh', 'dich', ('NGUOI',), 'vo_chong', 'nam'),
    (r'người vợ|vợ', 'gia_dinh', 'dich', ('NGUOI',), 'vo_chong', 'nu'),
    (r'bạn đời|người bạn đời|vợ\s*/\s*chồng|vợ hoặc chồng|vợ chồng', 'gia_dinh', 'dich', ('NGUOI',), 'vo_chong', None),
    (r'bố|cha|ba ruột|bố ruột|cha ruột|người cha', 'gia_dinh', 'dich', ('NGUOI',), 'cha_me', 'nam'),
    (r'mẹ|mẹ ruột|người mẹ', 'gia_dinh', 'dich', ('NGUOI',), 'cha_me', 'nu'),
    (r'bố mẹ|cha mẹ|phụ huynh', 'gia_dinh', 'dich', ('NGUOI',), 'cha_me', None),
    (r'con trai', 'gia_dinh', 'dich', ('NGUOI',), 'con', 'nam'),
    (r'con gái', 'gia_dinh', 'dich', ('NGUOI',), 'con', 'nu'),
    (r'các con|những người con|con cái|con', 'gia_dinh', 'dich', ('NGUOI',), 'con', None),
    (r'anh chị em|anh em ruột|chị em ruột|anh trai|chị gái|em trai|em gái', 'gia_dinh', 'dich', ('NGUOI',), 'anh_chi_em', None),
    (r'người thân|gia đình', 'gia_dinh', 'dich', ('NGUOI',), None, None),
    (r'(?:các\s+|những\s+)?thành viên(?:\s+cũ)?', 'thanh_vien', 'nguon', P, None, None),
    (r'nhóm nhạc|nhóm cũ|nhóm|ban nhạc', 'thanh_vien', 'dich', ('NHOM_NHAC',), None, None),
    (r'(?:người|nhà)\s+(?:sáng lập|thành lập)', 'lap_hang', 'nguon', P, None, None),
    (r'hãng đĩa riêng|hãng riêng', 'lap_hang', 'dich', ('CONG_TY',), None, None),
    (r'hãng đĩa|hãng thu âm|hãng|công ty quản lý|công ty|nhãn đĩa', 'cong_ty', 'dich', ('CONG_TY',), None, None),
    (r'(?:các\s+|những\s+)?(?:nhà sản xuất|người sản xuất|producer)', 'san_xuat', 'nguon', P, None, None),
    (r'(?:các\s+|những\s+)?(?:người viết bài|nhạc sĩ sáng tác|người sáng tác)', 'viet_cho', 'nguon', P, None, None),
    (r'(?:các\s+|những\s+)?(?:thần tượng|hình mẫu|nguồn cảm hứng|người truyền cảm hứng|người có ảnh hưởng)', 'truyen_cam_hung', 'dich', P, None, None),
    (r'(?:các\s+|những\s+)?(?:người thầy|thầy|người dìu dắt|huấn luyện viên)', 'thay_tro', 'nguon', P, None, None),
    (r'(?:các\s+|những\s+)?(?:học trò)', 'thay_tro', 'dich', P, None, None),
    (r'(?:các\s+|những\s+)?(?:cộng sự|đối tác|người hợp tác)', 'hop_tac', 'dich', P, None, None),
]

# Động từ trong mệnh đề định ngữ: (mẫu, khoá, ẩn số khi X LÀM hành động («<đầu> mà X V»), ẩn số khi đầu cụm làm hành động lên X
# («<đầu> (đã) V X»), lọc người thân). None = không dùng ở dạng đó.
VERB_REL = [
    (r'là thành viên(?:\s+của)?|là thành viên|gia nhập|tham gia|hát trong|hoạt động trong|góp mặt trong|ở', 'thanh_vien', 'dich', None, None),
    (r'rời(?:\s+khỏi)?(?:\s+nhóm)?(?:\s+để)?(?:\s+đi)?(?:\s+solo)?|tách(?:\s+khỏi)?', 'tach_nhom_solo', 'dich', 'nguon', None),
    (r'ký hợp đồng với|ký hợp đồng|ký với|ký|trực thuộc|phát hành qua|thu âm cho', 'cong_ty', 'dich', 'nguon', None),
    (r'đồng sáng lập|sáng lập|thành lập(?:\s+nên|\s+ra)?|lập ra|lập', 'lap_hang', 'dich', 'nguon', None),
    (r'chịu ảnh hưởng(?:\s+từ|\s+của|\s+bởi)?|lấy cảm hứng từ|thần tượng|ngưỡng mộ|hâm mộ|học hỏi từ', 'truyen_cam_hung', 'dich', 'nguon', None),
    (r'truyền cảm hứng cho|ảnh hưởng (?:tới|đến|lên)|là nguồn cảm hứng của|là thần tượng của', 'truyen_cam_hung', 'nguon', 'dich', None),
    (r'sản xuất cho|làm nhạc cho|sản xuất nhạc cho|sản xuất', 'san_xuat', 'dich', 'nguon', None),
    (r'viết bài cho|sáng tác cho|viết nhạc cho|viết cho', 'viet_cho', 'dich', 'nguon', None),
    (r'hợp tác với|cộng tác với|kết hợp với|làm việc với|hợp tác cùng', 'hop_tac', 'dich', 'dich', None),
    (r'tranh chấp với|kiện', 'tranh_chap_hang', 'dich', 'nguon', None),
    (r'kết hôn với|cưới|lấy', 'gia_dinh', 'dich', 'dich', 'vo_chong'),
]

KIN_EDGE = {'vo_chong': ('vo_chong',), 'anh_chi_em': ('anh_chi_em',)}
STOP = set('ai là gì những nào vậy thế nhỉ ạ nhé cho mình tôi em biết hỏi bạn kể liệt kê tên chính người đó đấy này hết tất cả các hãy giúp xem với ơi của đâu được rồi thì nha nhá'.split())
RE_CONFIRM = re.compile(r'(?i)(?<!\w)(?:có phải|phải không|đúng không|chính là)(?!\w)')
RE_CONJ_AFTER = re.compile(r'(?i)^\s*(?:,|và|với|hay|hoặc|lẫn|cùng)\s*' + RE_PH.pattern)


def _alts(table):
    return '|'.join(sorted({p for p, *_ in table}, key=len, reverse=True))


def _verb_spec(v):
    v = re.sub(r'\s+', ' ', v.lower().strip())
    for row in VERB_REL:
        if re.fullmatch(row[0], v):
            return row
    return None


def _noun_spec(n):
    n = re.sub(r'\s+', ' ', n.lower().strip())
    for row in NOUN_REL:
        if re.fullmatch(row[0], n):
            return row
    return None


ARG = TYPE_WORD + r'(?P<arg>' + RE_PH.pattern.replace('(\\d+)', '\\d+') + r')'
MOD = r'(?:\s+(?P<mod>chính|nổi tiếng nhất|nổi bật nhất|nổi tiếng|nổi bật|cũ|hiện tại|sáng lập))?'
RE_NOUN = re.compile(r'(?i)(?<!\w)(?P<noun>' + _alts(NOUN_REL) + r')' + MOD + r'\s+(?:(?P<cua>của)\s+)?' + ARG)
TAIL = r'(?:\s+(?:trước đây|trước kia|ngày trước|hồi trước|lúc trước|đó|ấy|kia|nhất))?'
RE_REL_OBJ = re.compile(r'(?i)(?<!\w)(?P<head>' + HEAD + r')\s+(?:mà|do|được)\s+' + ARG + r'\s+' + AUX + r'(?P<verb>' + _alts(VERB_REL) + r')(?!\w)' + TAIL)
RE_REL_AGENT = re.compile(r'(?i)(?<!\w)(?P<head>' + HEAD + r')\s+(?:mà\s+)?' + AUX + r'(?P<verb>' + _alts(VERB_REL) + r')\s+' + ARG)


# Từ chỉ BỔ NGHĨA cho câu một bước (so sánh nhất, mốc thời gian, động từ yêu cầu «kể về / giới thiệu») – không phải một khung hỏi
# thật về ⟦k⟧: «Nghệ sĩ hợp tác với Drake nhiều nhất là ai», «Ca sĩ hợp tác với Rihanna năm 2016 là ai», «Kể về gia đình của Beyoncé».
MOD_ONLY = set(('nhiều ít nhất nổi tiếng lớn thành công đầu tiên gần đây mới cuối cùng hiện nay năm thập niên tháng trong vào từ đến khoảng '
                'kể về giới thiệu thông tin chi tiết sơ lược nói rõ').split())


def _modifier_only(rest):
    t = RE_PH.sub(' ', rest).lower()
    t = re.sub(r'[^\w\s]', ' ', t)
    ws = [w for w in t.split() if w not in STOP]
    return bool(ws) and all(w in MOD_ONLY or w.isdigit() or re.fullmatch(r'\d+s?', w) for w in ws)


def _trivial(rest):
    """Phần câu còn lại (sau khi bỏ cụm vừa giải) chỉ là «… là ai / là gì» → câu một bước, không cần nối."""
    t = RE_PH.sub(' ', rest).lower()
    t = re.sub(r'[^\w\s]', ' ', t)
    return not [w for w in t.split() if w not in STOP]


def _items(key, anchor, unknown, types, kin, gender):
    from app.nlu import relation_catalog as CAT
    from app.retrieval import catalog_query as CQ
    r = CQ.run(key, anchor, unknown, answer_types=list(types) if types and key != 'gia_dinh' else None)
    out = []
    for it in r['ket_qua']:
        if types and it.get('type') not in types and not str(it['id']).startswith('txt:'):
            continue
        if it['id'] == anchor:
            continue
        if kin:
            cols = {v.get('cot') for v in it.get('via') or []}
            qh = {(e.get('p') or {}).get('quan_he') for v in it.get('via') or [] for e in v.get('edges') or []}
            if kin not in cols and not (set(KIN_EDGE.get(kin, ())) & qh):
                continue
        if gender:
            gv = {v.get('gioi') for v in it.get('via') or [] if v.get('gioi') and (not kin or v.get('cot') == kin)}
            g = DLG.NCTX.GENDER.get(it['id']) if it['id'] in D['node'] else None
            g = g or (next(iter(gv)) if len(gv) == 1 else None)
            if g and g != gender:
                continue
        out.append(it)
    return out


def _edges(it):
    seen, out = set(), []
    for v in it.get('via') or []:
        for e in v.get('edges') or []:
            k = (e.get('s'), e.get('t'), e.get('rel'))
            if all(k) and k not in seen:
                seen.add(k)
                out.append({'s': k[0], 't': k[1], 'rel': k[2]})
    return out


def _unk_by_type(key, types, unk):
    """Đợt T (lỗi B): «<đầu> mà / do / được X V» – X là người làm V nhưng động từ như «ký hợp đồng» đi được cả hai chiều (hãng ký nghệ
    sĩ / nghệ sĩ ký với hãng), nên ẩn số cố định sp[2] ('dich') sai khi X là đầu mút ĐÍCH của khoá («nghệ sĩ được Def Jam ký» → ẩn số là
    nghệ sĩ = 'nguon'). Chọn ẩn số theo loại của danh từ đầu cụm so với cặp loại (cap_loai) của khoá trong danh mục: đầu cụm chỉ khớp loại
    nguồn → 'nguon', chỉ khớp loại đích → 'dich'; khớp cả hai (khoá người–người) hay không rõ → giữ mặc định. Cờ CHUOI_AN_LOAI."""
    if os.environ.get('CHUOI_AN_LOAI', '1') != '1' or not types:
        return unk
    from app.nlu import relation_catalog as CAT
    e = CAT.CATALOG.get(key) or {}
    src = {a for a, _ in e.get('cap_loai') or []}
    dst = {b for _, b in e.get('cap_loai') or []}
    ty = set(types)
    if ty <= src and not ty & dst:
        return 'nguon'
    if ty <= dst and not ty & src:
        return 'dich'
    return unk


def _find(text):
    """Cụm lồng có đối số là thực thể đã biết, ưu tiên cụm nằm sâu nhất (bắt đầu muộn nhất)."""
    cands = []
    for kind, rx in (('noun', RE_NOUN), ('rel_obj', RE_REL_OBJ), ('rel_agent', RE_REL_AGENT)):
        for m in rx.finditer(text):
            if kind == 'noun':
                sp = _noun_spec(m.group('noun'))
                if not sp:
                    continue
                key, unk, types, kin, gender = sp[1], sp[2], sp[3], sp[4], sp[5]
                if not m.group('cua') and key != 'gia_dinh' and not (key == 'thanh_vien' and unk == 'nguon' and m.group('tw')):
                    continue   # «nhóm The Beatles», «hãng Def Jam» là tên kèm loại, không phải «nhóm của …»; chỉ người thân bỏ được «của»
                if not m.group('cua') and re.fullmatch(r'vợ\s+chồng', m.group('noun').strip(), re.I) and os.environ.get('CHUOI_VO_CHONG_CAP', '1') == '1':
                    continue   # «(hai) vợ chồng X / họ» là CẶP vợ chồng X, không phải «vợ / chồng của X»; chỉ «vợ chồng của X» mới là bước quan hệ
            else:
                sp = _verb_spec(m.group('verb'))
                if not sp:
                    continue
                unk = sp[2] if kind == 'rel_obj' else sp[3]
                if unk is None:
                    continue
                key, kin, gender = sp[1], sp[4], None
                types = head_types(m.group('head'))
                if types is None:
                    continue
                if kind == 'rel_obj':
                    unk = _unk_by_type(key, types, unk)
                if key == 'thanh_vien' and kind == 'rel_obj':
                    types = ('NHOM_NHAC',)
            if RE_CONJ_AFTER.match(text[m.end():]):
                continue   # «… cho A và B»: câu tập hợp, để luồng thường (giao / chung) xử lý
            cands.append((m.start(), -m.end(), kind, m, key, unk, types, kin, gender))
    if not cands:
        return None
    cands.sort(key=lambda c: (-c[0], c[1]))
    return cands[0]


TEN = {}   # tên hiển thị của giá trị hồ sơ chưa nối được vào nút (id «txt:…»)


def _name(i):
    from app.core import pipeline as PL
    return PL.name_of(i) if i in D['node'] else TEN.get(i) or str(i).split(':', 1)[-1]


def _join(names):
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' và ' + names[-1]


def _surface(s, slots, pick=None):
    def rep(m):
        k = int(m.group(1))
        ids = [pick[k]] if pick and k in pick else slots[k]['ids']
        return _join([_name(i) for i in ids[:3]])
    return RE_PH.sub(rep, s)


def _cap(s):
    s = s.strip()
    return s[:1].upper() + s[1:]


def _locate(span, text):
    """Vị trí tên trong câu: span của bộ nhận tên có thể đã bỏ dấu / bỏ ký tự («destiny s child») – so theo từng ký tự đã bỏ dấu."""
    mm = re.search(r'(?<!\w)' + re.escape(span) + r'(?!\w)', text, re.I)
    if mm:
        return mm
    flat = ''.join((DLG.strip_accents(ch) or ch)[:1] for ch in text).lower()
    toks = [t for t in re.split(r'\W+', DLG.strip_accents(span).lower()) if t]
    if not toks or len(flat) != len(text):
        return None
    return re.search(r'(?<!\w)' + r'\W*'.join(map(re.escape, toks)) + r'(?!\w)', flat)


def _pronouns(text, cid, mo_truoc=()):
    """Đại từ / cụm chỉ định («cô ấy», «anh ấy», «họ», «nhóm đó», «người này» …) làm điểm neo của cụm lồng (đợt S).

    Gốc lỗi: parse() chỉ neo vào tên nhận ra trong câu, mà móc chuỗi chạy TRƯỚC _one_turn – nơi pipeline giải đại từ – nên câu lồng
    chỉ có đại từ không có điểm neo (hoặc neo nhầm vào tên khác). Ở đây giải bằng ĐÚNG cơ chế của pipeline: QF.resolve_pronoun (tiêu
    điểm gần nhất cùng loại nút người / nhóm, khớp giới NCTX.GENDER, chuỗi tham chiếu st['chuoi_tham_chieu']) trên một BẢN SAO trạng
    thái ở lượt sắp tới (luot_so + 1, ngăn tiêu điểm đã suy giảm như đầu _one_turn). Chỉ nhận kết quả chắc chắn ('chon' một nút /
    'tap' một tập); mơ hồ ('hoi'), cần xác nhận hay không có → trả None để luồng thường xử lý (hỏi lại theo hành vi sẵn có).
    Trả (text, [(k_tu, ids, f)], st_moi) hoặc None nếu có đại từ không giải chắc được; [] khi câu không có đại từ."""
    from app.nlu import question_frame as QF
    from app.core import focus_stack as FST
    if not QF.pronoun_span(RE_PH.sub(' ', text)):
        return text, [], None
    st0 = DLG.STATE.get(cid or '_') or {}
    turn = (st0.get('luot_so') or 0) + 1
    st = {**st0, 'luot_so': turn, 'focus_stack': FST.decay(list(st0.get('focus_stack') or []), turn),
          'chuoi_tham_chieu': dict(st0.get('chuoi_tham_chieu') or {})}
    if mo_truoc:
        # dò trước cho tin nhiều câu: các câu đầu sẽ được trả lời thành một lượt (tên ở đó thành neo câu hỏi của lượt ấy) – mô phỏng
        # đúng trình tự đó trên bản sao để đại từ ở câu cuối được giải như lúc chạy thật
        items = FST.items_for_turn([{'subject': i} for i in mo_truoc], [], [], [], turn, lambda j: D['node'].get(j, {}).get('type'),
                                   lambda j: DLG.NCTX.GENDER.get(j))
        turn += 1
        st['focus_stack'] = FST.decay(FST.push(st['focus_stack'], items), turn)
        st['luot_so'] = turn
        st['loai_dap_an_truoc'] = []
    out = []
    for _ in range(4):
        m = QF.RE_REFERENCE.search(text)
        if not m:
            break
        f = QF.pronoun_features(text[m.start():])
        r = QF.resolve_pronoun(text[m.start():], [], st)
        if not r or not f:
            return None
        ids = [r['chon']] if r.get('chon') else list(r.get('tap') or [])
        if r.get('tap') and f.get('tap') and not f.get('n') and 'NHOM_NHAC' in (f.get('loai') or ()):
            # «họ» trống (không kèm «hai / vợ chồng / người»): khi lượt trước hỏi về đúng MỘT nhóm nhạc thì «họ» là nhóm đó (nhóm là chủ
            # thể số nhiều đang bàn) – không phải danh sách mục phụ vừa hiện trong câu trả lời giới thiệu
            anc = list(dict.fromkeys(it['node_id'] for it in st.get('focus_stack') or []
                                     if it['nguon'] == 'neo_cau_hoi' and it.get('luot_dung_cuoi') == turn - 1))
            if len(anc) == 1 and (D['node'].get(anc[0]) or {}).get('type') == 'NHOM_NHAC':
                ids = anc
        ids = [i for i in ids if i in D['node']]
        if not ids or r.get('xac_nhan') or r.get('hoi') or r.get('khong'):
            return None
        out.append((m.group(0), ids, f))
        text = text[:m.start()] + '\x00' + str(len(out) - 1) + '\x00' + text[m.end():]
    return text, out, st


def parse(q, cid=None, mo_truoc=()):
    """Trả {'text': câu với ⟦k⟧, 'slots': [...], 'dai_tu': [...]} khi câu có ít nhất một tên đã nhận ra hoặc một đại từ giải chắc
    được (đợt S); không thì None."""
    from app.nlu import name_recognizer as NR
    if os.environ.get('CHUOI_KIEM_TEN', '1') == '1':
        # Đợt T (lỗi G): parse lấy luôn ứng viên đầu (m['id'], đã chọn tạm theo độ nổi) nên tên rút gọn trùng nhiều người («Tim» →
        # Timbaland) và tên gõ sai bị đoán ngầm – bỏ qua đúng hai khâu kiểm của luồng thường (_ambiguous_name, fuzzy_fix). Gặp cùng điều
        # kiện ấy thì trả None để luồng thường hỏi lại / sửa tên như với câu một bước.
        from app.core import pipeline as PL
        if PL._ambiguous_name(q):
            return None
        try:
            fx = PL.fuzzy_fix(q)
        except Exception:
            fx = {}
        if fx.get('hoi') or fx.get('khong_ro'):
            return None
        for span_, name_ in fx.get('thay') or []:
            q = re.sub(re.escape(span_), name_, q, count=1)
    text, slots = q, []
    ms = [m for m in NR.recognize(q) if m.get('id') and m.get('span')]
    for m in sorted(ms, key=lambda m: -len(m['span'])):
        mm = _locate(m['span'], text)
        if not mm:
            continue
        slots.append({'ids': [m['id']], 'goc': True})
        text = text[:mm.start()] + PH.format(len(slots) - 1) + text[mm.end():]
    dt, st_dt = [], None
    if os.environ.get('CHUOI_DAI_TU', '1') == '1':
        res = _pronouns(text, cid, mo_truoc)
        if res is None:
            return None    # đại từ mơ hồ / chưa rõ: để luồng thường giải (và hỏi lại) như cũ
        text, prs, st_dt = res
        for k_, (tu, ids, f) in enumerate(prs):
            slots.append({'ids': ids, 'goc': True, 'dai_tu': tu})
            text = text.replace('\x00' + str(k_) + '\x00', PH.format(len(slots) - 1))
            dt.append({'tu': tu, 'ids': ids, 'khoa': QF_key(f)})
    return {'text': text, 'slots': slots, 'dai_tu': dt, 'st_dai_tu': st_dt} if slots else None


def QF_key(f):
    from app.nlu import question_frame as QF
    return QF.pronoun_key(f)


def plan(q, cid=None, mo_truoc=()):
    """Giải các bước lồng trên đồ thị. Trả None nếu câu không có cụm lồng nhiều bước (để luồng thường xử lý)."""
    from app.nlu import relation_catalog as CAT
    if RE_CONFIRM.search(q):
        return None
    p = parse(q, cid, mo_truoc)
    if not p:
        return None
    text, slots, steps, final = p['text'], p['slots'], [], False
    for _ in range(MAX_HOPS):
        c = _find(text)
        if not c:
            break
        _, _, kind, m, key, unk, types, kin, gender = c
        rest = text[:m.start()] + PH.format(len(slots)) + text[m.end():]
        if not steps and _modifier_only(rest):
            break          # câu một bước kèm bổ nghĩa: để luồng thường (không biến «nhiều nhất / năm 2016» thành câu ngoài)
        if _trivial(rest):
            if not steps:
                break      # câu một bước («chồng của X là ai»): để luồng thường
            final = True   # bước cuối của chuỗi chính là điều được hỏi: giải luôn trên đồ thị, không đưa lại cho luồng một bước
        k_arg = int(RE_PH.search(m.group('arg')).group(1))
        top1 = kind == 'noun' and (m.groupdict().get('mod') or '').lower() in ('chính', 'nổi tiếng nhất', 'nổi bật nhất')
        parents = [i for i in slots[k_arg]['ids'] if i in D['node']][:MAX_MID]
        step = {'cum': m.group(0), 'arg': k_arg, 'khoa': key, 'an_so': unk, 'kieu': kind, 'cha': parents, 'con': {}, 'canh': [], 'an': key in CAT.KHOA_AN}
        kids = []
        if not step['an']:
            for a in parents:
                its = _items(key, a, unk, types, kin, gender)
                if top1 and its:
                    its = sorted(its, key=lambda it: -(it.get('pr') or 0))[:1]   # «thành viên chính / nổi tiếng nhất»: nút nổi bật nhất
                step['con'][a] = [it['id'] for it in its]
                for it in its:
                    TEN[it['id']] = it.get('name') or TEN.get(it['id'])
                    step['canh'] += [e for e in _edges(it) if e not in step['canh']]
                    if it['id'] not in kids:
                        kids.append(it['id'])
        step['ds'] = kids
        steps.append(step)
        slots.append({'ids': [i for i in kids if i in D['node']], 'txt': [i for i in kids if i not in D['node']], 'buoc': len(steps) - 1})
        text = rest
        if final or not slots[-1]['ids']:
            break
    if not steps:
        return None
    return {'text': text, 'slots': slots, 'steps': steps, 'final': final, 'dai_tu': p.get('dai_tu') or [], 'st_dai_tu': p.get('st_dai_tu')}


def _commit_pronouns(pl, cid):
    """Câu đã đi theo chuỗi: ghi kết quả giải đại từ vào trạng thái thật (chuỗi tham chiếu / lần giải gần nhất) như pipeline làm."""
    if not pl.get('dai_tu') or not pl.get('st_dai_tu'):
        return
    st = DLG.state_of(cid)
    sd = pl['st_dai_tu']
    st.setdefault('chuoi_tham_chieu', {}).update(sd.get('chuoi_tham_chieu') or {})
    if sd.get('giai_gan_nhat'):
        st['giai_gan_nhat'] = sd['giai_gan_nhat']


def step_sentence(st, slots, cap=MAX_SHOW):
    """«Chồng của Beyoncé là Jay-Z.» / «Nhóm mà Beyoncé từng là thành viên: • Destiny's Child • The Carters»."""
    lines = []
    for a in st['cha']:
        surf = _cap(RE_PH.sub(lambda m: _name(a) if int(m.group(1)) == st['arg'] else _surface(m.group(0), slots), st['cum']))
        kids = st['con'].get(a) or []
        if not kids:
            continue
        names = [_name(i) for i in kids[:cap]]
        more = f'\n(và {len(kids) - cap} mục khác)' if len(kids) > cap else ''
        if len(names) == 1:
            lines.append(f'{surf} là {names[0]}.')
        else:
            lines.append(f'{surf} ({len(kids)}):\n' + '\n'.join('• ' + n for n in names) + more)
    return '\n'.join(lines)


def _empty_sentence(st, slots):
    surf = RE_PH.sub(lambda m: _surface(m.group(0), slots), st['cum'])
    return f'Mình chưa thấy ghi nhận {surf} nên chưa trả lời tiếp được phần còn lại của câu hỏi.'


def path_records(pl):
    """Đường đi (gốc → … → nút giữa cuối) cho bằng chứng: mỗi cạnh của bước giữa đã giải."""
    out = []
    for st in pl['steps']:
        for a in st['cha']:
            for b in st['con'].get(a) or []:
                es = [e for e in st['canh'] if {e['s'], e['t']} == {a, b}]
                if not es or b not in D['node']:
                    continue
                e = es[0]
                out.append({'nodes': [{'id': a, 'name': D['node'][a]['name'], 'type': D['node'][a]['type']},
                                      {'id': b, 'name': D['node'][b]['name'], 'type': D['node'][b]['type']}],
                            'rels': [{'rel': e['rel'], 's': e['s'], 't': e['t'], 'bai': ''}], 'buoc': 1, 'chuoi': True})
    return out


def _combos(text, slots):
    """Các cách gán một nút cho mỗi chỗ ⟦k⟧ còn trong câu ngoài (tối đa MAX_CALLS)."""
    ks = list(dict.fromkeys(int(k) for k in RE_PH.findall(text)))
    out = [{}]
    for k in ks:
        out = [{**c, k: i} for c in out for i in slots[k]['ids'][:MAX_MID]]
    return out[:MAX_CALLS], ks


def _run_multi(q, cid, use_llm=True):
    """Một tin nhắn NHIỀU CÂU HỎI mà câu cuối là câu lồng nhiều bước («Justin Bieber là ai ? Ai sản xuất cho nhóm mà người truyền cảm
    hứng cho anh ấy từng là thành viên ?»). Gốc lỗi: cả tin đi vào plan()/luồng thường như một câu – câu lồng mất chuỗi, đại từ ở câu sau
    không neo được vào tên ở câu TRƯỚC TRONG CÙNG TIN. Cách làm: tách theo ranh giới câu (pipeline.split_sentences); các câu đầu trả lời
    bằng luồng thường như một lượt; câu cuối giải đại từ với tên ở các câu trước làm tiền ngữ ưu tiên (QF.PRIOR – cơ chế «tên nêu trước
    trong cùng tin» sẵn có của resolve_pronoun) rồi chạy chuỗi. Chỉ đi đường này khi câu cuối thật sự là chuỗi lồng; không thì None."""
    from app.core import pipeline as PL
    from app.nlu import name_recognizer as NR, question_frame as QF
    sents = PL.split_sentences(q)
    if len(sents) < 2 or os.environ.get('CHUOI_NHIEU_CAU', '1') != '1':
        return None
    head, last = ' '.join(sents[:-1]), sents[-1]
    prior = tuple(NR.named_ids(head))
    tok = QF.PRIOR.set(prior)
    try:
        pl0 = plan(last, cid, prior)
        if not pl0 or plan(head, cid):
            return None
    except Exception as ex_:
        print('chuoi_buoc nhieu cau loi:', str(ex_)[:200], flush=True)
        return None
    finally:
        QF.PRIOR.reset(tok)
    from app.nlu import rule_trace as RT
    RT.hit('S.nhieu_cau', note=f'{len(sents)} câu')
    PL.Q_RAW.set(head)
    r1 = PL._one_turn(head, cid, use_llm) or {}
    PL.Q_RAW.set(last)
    tok = QF.PRIOR.set(prior)
    try:
        r2 = run(last, cid, use_llm)
    finally:
        QF.PRIOR.reset(tok)
    if r2 is None:
        r2 = PL._one_turn(last, cid, use_llm) or {}
    PL.Q_RAW.set(q)
    r = dict(r2)
    t1, t2 = (r1.get('tra_loi') or '').strip(), (r2.get('tra_loi') or '').strip()
    r['tra_loi'] = '\n\n'.join(x for x in (t1, t2) if x)
    seen = set()
    r['thuc_the'] = [x for x in (r1.get('thuc_the') or []) + (r2.get('thuc_the') or [])
                     if isinstance(x, dict) and not (x.get('id') in seen or seen.add(x.get('id')))]
    r.setdefault('vet', {})['nhieu_cau'] = {'cau': sents, 'cau_dau': {'cong_cu': r1.get('cong_cu'), 'via': r1.get('via')}}
    return r


def _ghi_tieu_diem(st, cid, pl, subj, ans_ids, r, others=None, loai_tru=()):
    """Đợt T (lỗi A): nhánh chuỗi tự trả lời (bước cuối giải trên đồ thị, bước giữa rỗng, nhiều câu ngoài hỏi trên cid phụ) không đi qua
    phần cuối _one_turn nên tiêu điểm (focus_stack), chu_the_gon, nlu_truoc không đổi – lượt sau «anh ấy / họ» giải về chủ thể CŨ. Ghi
    như _one_turn: các nút mà câu (bước cuối) hỏi về làm neo câu hỏi (≥2 nút → vai thành viên của một tập), tên gốc còn lại làm đối
    tượng, đáp án (≤4) làm câu trả lời, danh sách dài làm danh sách hiển thị. Cờ CHUOI_TIEU_DIEM."""
    if os.environ.get('CHUOI_TIEU_DIEM', '1') != '1':
        return
    from app.core import pipeline as PL
    subj = [i for i in dict.fromkeys(subj) if i in D['node']][:MAX_MID]
    if others is None:
        others = [i for s in pl['slots'] if s.get('goc') for i in s['ids']]
    roots = [i for i in dict.fromkeys(others) if i in D['node'] and i not in subj]
    if not subj:
        subj, roots = roots[:1], roots[1:]
    if not subj:
        return
    x = {'subject': subj[0], 'object': roots[0] if roots else None, 'relation': pl['steps'][-1]['khoa'], 'type': 'list'}
    if len(subj) >= 2:
        x['thanh_vien'] = subj
    ans = [i for i in dict.fromkeys(ans_ids) if i in D['node'] and i not in subj and i not in roots and i not in loai_tru]
    PL.record_focus(st, cid, [x], ans if len(ans) <= 4 else [], ans if len(ans) > 4 else [], r)
    st['nlu_truoc'] = []      # khung một bước của lượt trước không còn là câu vừa hỏi (như nhánh phân tích mạng)
    st['chu_the_gon'] = [i for i in subj if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC')][:2] or subj[:2]
    st['focus'] = list(dict.fromkeys(subj + roots + st.get('focus', [])))[:10]


def run(q, cid, use_llm=True):
    """Trả lời câu nhiều bước lồng; None nếu câu không thuộc lớp này (luồng thường xử lý)."""
    if not bat():
        return None
    st0 = DLG.state_of(cid)
    if st0.get('cho_slot'):
        # Đợt T (lỗi F): đang chờ chọn tên mà người dùng gõ một câu hỏi mới (cùng điều kiện _one_turn dùng: pending có ứng viên và
        # _new_question) – trước đây trả None nên câu nhiều bước mới bị luồng một bước xử lý. Bỏ chờ như _one_turn rồi chạy chuỗi.
        from app.core import pipeline as PL
        pend_ = st0['cho_slot']
        if not (os.environ.get('CHUOI_BO_CHO', '1') == '1' and pend_.get('ung') and PL._new_question(PL.Q_RAW.get() or q)):
            return None
        from app.nlu import rule_trace as RT
        RT.hit('0.10', note='chuoi')
        st0.pop('cho_slot', None)
    r_multi = _run_multi(q, cid, use_llm)
    if r_multi is not None:
        return r_multi
    try:
        pl = plan(q, cid)
    except Exception as ex_:
        print('chuoi_buoc loi:', str(ex_)[:200], flush=True)
        return None
    if not pl:
        return None
    from app.core import pipeline as PL
    from app.nlu import rule_trace as RT
    slots, steps = pl['slots'], pl['steps']
    RT.hit('Q.chuoi', note=' > '.join(f"{s['khoa']}:{s['an_so']}" for s in steps))
    for d_ in pl.get('dai_tu') or []:
        RT.hit('S.chuoi_dai_tu', note=f"{d_['tu']}->{','.join(d_['ids'][:3])}")
    _commit_pronouns(pl, cid)
    roots = [i for s in slots if s.get('goc') for i in s['ids']]
    for s_ in steps:
        PL.record_evidence(arc=s_['canh'], neo=s_['cha'])
    PL.record_evidence(pathway=path_records(pl), neo=roots)
    intro = '\n'.join(x for x in (step_sentence(s_, slots, cap=40 if (pl['final'] and s_ is steps[-1]) else MAX_SHOW) for s_ in steps) if x)
    last = steps[-1]
    nd = lambda ids: [{'id': i, 'name': _name(i)} for i in ids]
    meta = [{'buoc': k + 1, 'tu': nd(s_['cha']), 'quan_he': s_['khoa'], 'an_so': s_['an_so'], 'cum': _surface(s_['cum'], slots),
             'den': nd(s_['ds'][:MAX_MID]), 'so_den': len(s_['ds']),
             'canh': [{'s': e['s'], 't': e['t'], 'rel': e['rel']} for e in s_['canh'][:40]]} for k, s_ in enumerate(steps)]
    ent = [{'id': i, 'name': _name(i)} for i in roots] + [{'id': i, 'name': _name(i)} for s_ in steps for i in s_['ds'][:MAX_MID] if i in D['node']]
    if pl['final'] and (steps[-1]['ds'] if os.environ.get('CHUOI_FINAL_TXT', '1') == '1' else slots[-1]['ids']):
        # Đợt T (lỗi E): bước cuối chỉ ra giá trị hồ sơ chưa nối nút (id «txt:») vẫn là có đáp án – trước đây xét slots[-1]['ids'] (chỉ
        # nút) nên rơi xuống nhánh «chưa có thêm thông tin»
        meta[-1]['den'] = nd(steps[-1]['ds'][:40])
        st = DLG.state_of(cid)
        r = {'tra_loi': intro, 'cong_cu': 'quan_he', 'via': 'chuoi_buoc', 'mau': True, 'thuc_the': ent, 'chuoi_buoc': meta, 'so_buoc': len(meta),
             'cau_da_hieu': ' → '.join(f"{b['cum']}: {_join([x['name'] for x in b['den'][:3]])}" for b in meta),
             'dap_an': {'co': True, 'trang_thai': 'CO', 'ids': [i for i in steps[-1]['ds'] if i in D['node']]}}
        st['luot_so'] = st.get('luot_so', 0) + 1
        PL.VET[cid] = {'q': q}
        _ghi_tieu_diem(st, cid, pl, last['cha'], steps[-1]['ds'], r)
        r = PL._finish_turn(st, cid, q, r)
        r.setdefault('vet', {})['chuoi_buoc'] = {'so_buoc': len(meta), 'buoc': meta, 'cau_ngoai': []}
        return r
    if not slots[-1]['ids']:
        if slots[-1].get('txt'):
            tl = intro + '\n\n' + f'Mình chưa có thêm thông tin về {_join([_name(i) for i in slots[-1]["txt"][:3]])} để trả lời tiếp phần còn lại của câu hỏi.'
        else:
            tl = (intro + '\n\n' if intro else '') + _empty_sentence(last, slots)
        st = DLG.state_of(cid)
        r = {'tra_loi': tl, 'cong_cu': 'quan_he', 'via': 'chuoi_buoc', 'mau': True, 'thuc_the': ent, 'chuoi_buoc': meta, 'so_buoc': len(meta),
             'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}}
        st['luot_so'] = st.get('luot_so', 0) + 1
        PL.VET[cid] = {'q': q}
        _ghi_tieu_diem(st, cid, pl, last['cha'], [], r)
        r = PL._finish_turn(st, cid, q, r)
        r.setdefault('vet', {})['chuoi_buoc'] = {'so_buoc': len(meta), 'buoc': meta, 'cau_ngoai': []}
        return r
    combos, ks = _combos(pl['text'], slots)
    outer_qs = [RE_PH.sub(lambda m: _name(c[int(m.group(1))]) if int(m.group(1)) in c else _surface(m.group(0), slots), pl['text']) for c in combos]
    parts, rs = [], []
    single = len(outer_qs) == 1
    for k_, oq in enumerate(outer_qs):
        cid_ = cid if single else f'{cid or "_"}__chuoi{k_}'
        PL.Q_RAW.set(oq)
        try:
            r_ = PL._one_turn(oq, cid_, use_llm)
        finally:
            if not single:
                DLG.STATE.pop(cid_, None)
                PL.VET.pop(cid_, None)
        rs.append(r_)
        t_ = (r_ or {}).get('tra_loi') or ''
        if not t_ or (r_.get('cong_cu') == 'lam_ro' and not single):
            continue
        if not single:
            nm = [_name(combos[k_][k]) for k in ks]
            if not all(DLG.strip_accents(n.lower()) in DLG.strip_accents(t_.lower()) for n in nm):
                t_ = f'Về {_join(nm)}:\n' + t_
        parts.append(t_.strip())
    PL.Q_RAW.set(q)
    # Đợt T (lỗi C): base lấy từ câu trả lời đầu KHÔNG phải hỏi lại (rs[0] có thể là lam_ro của một câu con, kéo cong_cu='lam_ro' cho cả
    # lượt); vết của lượt là của câu người dùng (q), câu con giữ trong vet['chuoi_buoc']['cau_ngoai']
    ok_ = [r_ for r_ in rs if r_ and r_.get('tra_loi') and r_.get('cong_cu') != 'lam_ro']
    base = dict((ok_ or rs or [{}])[0] or {})
    if not single:
        base['vet'] = {'q': q}
    # Đợt T (lỗi D): số mục chưa trả lời tính theo TỔ HỢP mọi chỗ ⟦k⟧ (trước đây chỉ khi còn đúng một chỗ – câu ngoài còn tên gốc
    # «… với Elton John» thì không báo cắt bớt)
    total_ = 1
    for k in ks:
        total_ *= max(1, len(slots[k]['ids']))
    more = total_ - len(combos) if os.environ.get('CHUOI_BAO_CAT', '1') == '1' else (sum(len(slots[k]['ids']) for k in ks) - len(combos) if len(ks) == 1 else 0)
    tail = f'\n\n(Mình mới trả lời cho {len(combos)} mục đầu; còn {more} mục khác.)' if more > 0 else ''
    base['tra_loi'] = (intro + '\n\n' if intro else '') + '\n\n'.join(parts) + tail
    base['thuc_the'] = ent + [x for r_ in rs for x in (r_ or {}).get('thuc_the') or [] if isinstance(x, dict)]
    seen = set()
    base['thuc_the'] = [x for x in base['thuc_the'] if not (x.get('id') in seen or seen.add(x.get('id')))]
    ids_ = [i for r_ in rs for i in (((r_ or {}).get('dap_an') or {}).get('ids') or [])]
    base['dap_an'] = {**(base.get('dap_an') or {}), 'ids': list(dict.fromkeys(ids_))}
    k0 = next((k for k in ks if slots[k].get('buoc') is not None), ks[0] if ks else None)   # chỗ do bước giữa sinh ra, không phải tên gốc
    meta.append({'buoc': len(meta) + 1, 'tu': nd([c[k0] for c in combos] if k0 is not None else []), 'quan_he': 'cau_ngoai', 'an_so': None,
                 'cum': ' | '.join(outer_qs), 'den': nd([i for i in base['dap_an']['ids'] if i in D['node']][:MAX_SHOW]),
                 'so_den': len(base['dap_an']['ids']), 'canh': []})
    base['chuoi_buoc'] = meta
    base['so_buoc'] = len(meta)
    base['cau_da_hieu'] = ' → '.join(f"{b['cum']}: {_join([x['name'] for x in b['den'][:3]]) if b['den'] else '(chưa có)'}" for b in meta[:-1]) + ' → ' + ' | '.join(outer_qs)
    bc_ = PL.EVIDENCE.get()
    if bc_ and (bc_['canh'] or bc_['duong']):
        base['bang_chung'] = bc_
    st = DLG.state_of(cid)
    if single:
        h_ = st.get('history') or []
        if h_:
            h_[-1] = {**h_[-1], 'q': q, 'a': base['tra_loi']}
        st['luot_truoc'] = {'q': q, 'a': base['tra_loi'][:800]}
    else:
        st['luot_so'] = st.get('luot_so', 0) + 1
        # nhiều câu ngoài: «họ» ở lượt sau là tập nút của bước giữa (các thành viên); tên còn lại trong câu ngoài («… với Elton John»)
        # không gộp vào tập đó và không tính là đáp án
        _ghi_tieu_diem(st, cid, pl, slots[k0]['ids'] if k0 is not None else [], base['dap_an']['ids'], base, others=[],
                       loai_tru=[i for k in ks if k != k0 for i in slots[k]['ids']])
        st.setdefault('history', []).append({'q': q, 'a': base['tra_loi'], 'ids': [x['id'] for x in ent]})
        st['history'] = st['history'][-6:]
        st['luot_truoc'] = {'q': q, 'a': base['tra_loi'][:800]}
    base.setdefault('vet', {})['chuoi_buoc'] = {'so_buoc': len(meta), 'buoc': meta, 'cau_ngoai': outer_qs}
    base['vet']['q'] = q
    return base
