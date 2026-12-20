from app import domain as DOM
import os
import re
import unicodedata

SYS = ("Bạn là người bạn mê nhạc Việt, trò chuyện tự nhiên, ấm áp. Nhiệm vụ DUY NHẤT: NỐI các câu của CÂU TRẢ LỜI ĐÃ KIỂM bên dưới thành 1–3 câu văn xuôi liền mạch "
       "(thêm từ nối, bỏ lặp chủ ngữ); không diễn đạt lại nội dung, không thêm ý, không hỏi lại người dùng, không mời hỏi tiếp. Nêu rõ tên người được hỏi; giữ NGUYÊN mọi tên người, tên bài, tên chương trình, năm, con số và đúng chữ chỉ loại quan hệ "
       "(song ca, hợp ca, featuring / góp giọng, viết bài, sáng tác, trình bày, giám khảo, huấn luyện viên); không thêm thông tin nào không có trong câu trả lời đã kiểm; "
       "câu trả lời đã kiểm có danh sách trên 5 mục thì giữ danh sách gạch đầu dòng '• ' sau đoạn văn. "
       "Đây là cuộc trò chuyện đang diễn ra: KHÔNG chào, không viết câu dẫn rỗng kiểu 'cụ thể là những bài sau đây', không viết câu chung chung không nêu tên (kiểu 'hai người còn liên hệ qua một vài người khác'). Không dùng các chữ 'dữ liệu', 'hệ thống'. Viết đủ dấu phẩy, dấu chấm, không dùng dấu **.")
SYS = DOM.ap(SYS)  # lĩnh vực theo APP_DOMAIN (app/domain.py)
RELATION = ['song ca', 'hợp ca', 'featuring', 'góp giọng', 'viết bài', 'sáng tác', 'trình bày', 'anh trai', 'chị gái', 'giám khảo', 'huấn luyện viên', 'học trò',
           'thầy', 'đoạt', 'đề cử', 'thành viên', 'sản xuất']
EQUIVALENT = {'featuring': 'góp giọng', 'góp giọng': 'featuring', 'huấn luyện viên': 'hlv'}
CAM = ('dữ liệu', 'hệ thống', '**', 'gián tiếp', 'chặng')
ON = lambda: os.environ.get('VIET_LAI', '1') == '1'


def kd(s):
    s = unicodedata.normalize('NFD', (s or '').replace('đ', 'd').replace('Đ', 'D'))
    return ' ' + re.sub(r'[^\w]+', ' ', ''.join(c for c in s if unicodedata.category(c) != 'Mn').lower()) + ' '


def _item(a):
    m = set(re.findall(r'«([^»]{2,80})»', a))
    m |= {x.strip(' .') for x in re.findall(r'(?m)^\s*•\s*([^«(\n:]+)', a) if not x.strip().lower().startswith(('qua ', 'cùng '))}
    m |= set(re.findall(r'(?<!\d)(?:1[89]|20)\d\d(?!\d)', a))
    return {x for x in m if kd(x).strip()}


def check(a, d):
    err = []
    A, Dn = kd(a), kd(d)
    for x in _item(a):
        if kd(x).strip() not in Dn:
            err.append(f'mất «{x.strip()}»')
    for x in re.findall(r'[«"“]([^»"”]{2,80})[»"”]', d) + re.findall(r'(?<!\d)(?:1[89]|20)\d\d(?!\d)', d):
        if kd(x).strip() not in A:
            err.append(f'thêm «{x}»')
    Ad, Dd = ' ' + re.sub(r'[^\w]+', ' ', a.lower()) + ' ', ' ' + re.sub(r'[^\w]+', ' ', d.lower()) + ' '
    for w in RELATION:
        has_a, has_d = f' {w} ' in Ad, f' {w} ' in Dd
        td = EQUIVALENT.get(w)
        if has_a and not has_d and not (td and f' {td} ' in Dd):
            err.append(f'mất chữ «{w}»')
        if has_d and not has_a and not (td and f' {td} ' in Ad):
            err.append(f'thêm chữ «{w}»')
    opening = lambda t: re.split(r'(?<=[.!?])\s|\n', t.strip(), maxsplit=1)[0].lower()
    aux = lambda t: bool(re.search(r'(?<!\w)(?:không|chưa)(?!\w)', opening(t)))
    if re.match(r'\W*(không|chưa|có|đúng)\b', a, re.I) and aux(a) != aux(d):
        err.append('đổi có / không')
    if re.search(r'(?<!\w)chưa(?!\w)', opening(a)) and not re.search(r'(?<!\w)chưa(?!\w)', opening(d)):
        err.append('đổi «chưa» thành khẳng định')
    n_neg = lambda t: len(re.findall(r'(?i)(?<!\w)chưa(?!\w)', t))
    if n_neg(d) < n_neg(a):
        err.append('mất trạng thái «chưa ghi nhận» của một ý')
    m_ = re.match(r'\W*(không|có|đúng)\b', a, re.I)
    if m_ and not re.match(r'\W*(?:(?:à|dạ|vâng|ừ)\W+)?' + m_.group(1) + r'\b', d, re.I):
        err.append(f'không mở đầu «{m_.group(1)}»')
    if re.search(r'(?m)^\s*•\s*[.,;]?\s*$', d) or re.search(r'•\s*[.,]', d):
        err.append('dòng gạch đầu dòng hỏng')
    name_val = {x.strip().rstrip('.') for x in re.findall(r'(?<![\w])([A-ZĐÀ-Ỹ][\wÀ-ỹ\-]*(?:\.[A-ZĐÀ-Ỹ][\wÀ-ỹ\-]*)*(?:[ \t]+[A-ZĐÀ-Ỹ][\wÀ-ỹ\-]*)+)', a)}
    for t in name_val:
        if re.search(r'(?:^|[.!?]\s+)' + re.escape(t) + r'(?:\s+(?:à|ơi|ạ|nè))?\s*,', d) or re.search(re.escape(t) + r'\s+ạ\b', d):
            err.append(f'gọi «{t}» như người đang trò chuyện')
    if re.search(r',\s*[A-ZĐÀ-Ỹ][\wÀ-ỹ\-]*(?:\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ\-]*)*\s+(?:à|ạ|ơi|nhé|nha)\s*[.!?]?\s*$', d.split('\n')[0]) \
            or any(re.search(r',\s*' + re.escape(t) + r'\s*(?:à|ạ|ơi)\s*[.!?]', d) or re.search(r'(?i)(?:nhé|nha|đâu|thôi|ạ)\s*,\s*' + re.escape(t) + r'\s*[.!?]', d)
                   for t in name_val | set(re.findall(r'(?<=[\w,]\s)([A-ZĐÀ-Ỹ][\wÀ-ỹ\-]+(?:\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ\-]+)*)', a))):
        err.append('gọi tên cuối câu như người đang trò chuyện')
    if re.search(r'([A-ZĐÀ-Ỹ][\wÀ-ỹ\-]*(?:\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ\-]*)+),\s*\1(?![\wÀ-ỹ])', d):
        err.append('lặp tên')
    for t in name_val:
        if re.search(r'(?i)\bbạn\s+(?:nhé\s+|nha\s+|ơi\s+)?' + re.escape(t) + r'(?![\wÀ-ỹ])', d) or re.search(r'(?i)\b(?:nhé|nha|ạ|à|ơi)\s+' + re.escape(t) + r'\s*[.!?]', d):
            err.append(f'gọi «{t}» như người đang trò chuyện')
    for w in ('với bạn', 'của bạn', 'cho bạn', 'bạn là'):
        if w in d.lower() and w not in a.lower():
            err.append(f'thay tên bằng «{w}»')
    if re.search(r',\s*[A-ZĐÀ-Ỹ][\wÀ-ỹ\-]*(?:\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ\-]*)*\s+(?:à|ạ|ơi)\s*[.!?]', d):
        err.append('gọi tên người được hỏi như người đang trò chuyện')
    if '?' in d and '?' not in a:
        err.append('thêm câu hỏi ngược lại người dùng')
    if re.search(r'(?i)(?<!\w)(?:bạn (?:có )?muốn|bạn (?:đang )?hỏi|bạn cần|hỏi thêm|tìm hiểu thêm)(?!\w)', d) and not re.search(r'(?i)(?<!\w)(?:bạn (?:có )?muốn|bạn (?:đang )?hỏi|bạn cần|hỏi thêm|tìm hiểu thêm)(?!\w)', a):
        err.append('thêm lời mời / hỏi lại người dùng')
    lost = [t for t in re.findall(r'(?<!\d)\d+(?!\d)', a) if t not in re.findall(r'(?<!\d)\d+(?!\d)', d)]
    if lost:
        err.append('mất con số ' + ', '.join(lost[:3]))
    for w in CAM:
        if w in d.lower():
            err.append(f'dùng «{w}»')
    if len(d) > 1.5 * len(a) + 150:
        err.append('dài quá so với câu đã kiểm')
    return err


def separate(t):
    text_line = (t or '').split('\n')
    for k, d in enumerate(text_line):
        if d.strip().startswith('•'):
            j = k - 1 if k > 0 and text_line[k - 1].rstrip().endswith(':') else k
            if j == k - 1:
                sentence = re.split(r'(?<=[.!?])\s+', text_line[j].strip())
                if len(sentence) > 1:
                    return '\n'.join(text_line[:j] + [' '.join(sentence[:-1])]).strip(), '\n'.join([sentence[-1]] + text_line[j + 1:]).strip()
            return '\n'.join(text_line[:j]).strip(), '\n'.join(text_line[j:]).strip()
    return (t or '').strip(), ''


def rewrite(q, a, llm_call, num_tok=500):
    if not ON() or not a or len(a) > 2500:
        return a, 'bo_qua'
    text_, ds = separate(a)
    if not ds and len([c for c in re.split(r'(?<=[.!?])\s+', a.strip()) if c.strip()]) <= 1:
        return a, 'mot_cau'
    if ds and not text_:
        return a, 'bo_qua_chi_danh_sach'
    try:
        d = llm_call([{'role': 'system', 'content': SYS}, {'role': 'user', 'content': f'Câu hỏi: {q}\nCâu trả lời đã kiểm:\n{a}' + ('\n\nChỉ viết phần văn xuôi mở đầu (1–3 câu), KHÔNG chép lại danh sách – danh sách sẽ được giữ nguyên bên dưới.' if ds else '')}], num_tok) or ''
    except Exception as ex:
        return a, f'loi_goi: {str(ex)[:80]}'
    d = re.sub(r'(?s)<think>.*?</think>', '', d).strip()
    d = re.sub(r'(?i)^\W*(?:chào bạn|xin chào|chào)\W+', '', d).strip()
    if ds:
        d = separate(d)[0].rstrip().rstrip(':').rstrip() or ''
        if d and not d.endswith(('.', '!', '?')):
            d += '.'
    if not d:
        return a, 'rong'
    d = d[0].upper() + d[1:]
    err = check(text_ if ds else a, d) if not ds else [x for x in check(a, d + '\n' + ds) if not x.startswith('dài quá')] + ([] if len(d) <= 1.6 * max(len(text_), 120) + 150 else ['dài quá so với câu đã kiểm'])
    if err:
        return a, 'giu: ' + '; '.join(err[:4])
    return (d + '\n\n' + ds) if ds else d, 'dung'
