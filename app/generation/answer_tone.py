from app import domain as DOM
import re
TECHNICAL = re.compile('theo trang|nguồn|tổng\\s*\\d|đồ thị|hộp thông tin|không phải lượt nghe|PageRank|mức độ kết nối|ô thể loại|được tính|bản dump|đếm quan hệ|Wikipedia|khuôn|chỉ tính|nêu \\d+ đường', re.I)
SENTENCE_METHOD = re.compile('^(?:Thể loại của từng|Xét \\d+|Dữ liệu lấy từ|Danh sách xếp theo|Số liệu|Cách đếm|Ghi chú|Khoảng cách ngắn nhất|Theo hộp thông tin trang|Mốc thời gian và nguồn)', re.I)

def _strip_source_brackets(t):
    t = re.sub('«([^«»;]*?)[\\"”]?\\s*;[^«»]*»', '«\\1»', t)
    t = re.sub('«\\s*([^«»]*?)[\\"”]\\s*»', '«\\1»', t)
    t = re.sub('\\s*\\[trích:[^\\]]*\\]', '', t)
    t = re.sub('\\s*\\[\\d+\\](?:\\[\\d+\\])*', '', t)
    t = re.sub('\\s*—\\s*([^→\\n]+?)\\s*→\\s*', ' \\1 ', t)

    def brackets(m):
        inside = m.group(0).strip()[1:-1]
        retain = [v.strip() for v in inside.split(';') if v.strip() and (not TECHNICAL.search(v))]
        return f' ({'; '.join(retain)})' if retain else ''
    for _ in range(2):
        t = re.sub('\\s*\\((?:[^()]|\\([^()]*\\))*\\)', brackets, t)
    t = re.sub('\\s*theo mức độ kết nối trong mạng quan hệ', '', t)
    t = re.sub('\\s*\\(\\s*«[^()]*»\\s*\\)', lambda m: ' ' + m.group(0).strip()[1:-1], t)
    return t

def _split_sentences(passage):
    return [c for c in re.split('(?<=[.!?])\\s+(?=[A-ZÀ-Ỹ0-9«])', passage) if c.strip()]

def tidy(text):
    t = _strip_source_brackets(text or '')
    t = t.replace('**', '')
    concat, ghi = ([], [])
    for text_line in t.split('\n'):
        d = text_line.strip()
        if not d:
            concat.append('')
            continue
        if d.startswith(('•', '-', '*')) or re.match('^\\d+[.)]\\s', d):
            if SENTENCE_METHOD.search(re.sub('^\\S+\\s+', '', d)):
                ghi.append(re.sub('^\\S+\\s+', '', d))
            else:
                concat.append(d)
            continue
        retain = []
        for c in _split_sentences(d):
            (ghi if SENTENCE_METHOD.search(c) or re.search('lấy từ|không được tính', c) else retain).append(c)
        if retain:
            concat.append(' '.join(retain))
    out = re.sub('\\n{3,}', '\n\n', '\n'.join(concat)).strip()
    out = re.sub('[ \\t]+([,.;:])', '\\1', out)
    return (out, ' '.join(ghi).strip())

def _merge_lists(text, max_, chat):
    text_line = text.split('\n')
    out, i = ([], 0)
    while i < len(text_line):
        if re.match('^\\s*(?:[•*-]|\\d+[.)])\\s+', text_line[i]):
            j = i
            while j < len(text_line) and re.match('^\\s*(?:[•*-]|\\d+[.)])\\s+', text_line[j]):
                j += 1
            item = [re.sub('^\\s*(?:[•*-]|\\d+[.)])\\s+', '', x).strip().rstrip('.') for x in text_line[i:j]]
            if len(item) >= 2 and max((len(m.split()) for m in item)) <= 5 and (not any(('(' in m for m in item))):
                opening = item[:max_]
                child = len(item) - len(opening)
                sentence = ', '.join(opening[:-1]) + (' và ' + opening[-1] if len(opening) > 1 and (not child) else ', ' + opening[-1] if len(opening) > 1 else opening[0])
                if child:
                    sentence += f' và {child} {('cái tên' if chat else '')} khác'.replace('  ', ' ')
                if out and out[-1].rstrip().endswith(':'):
                    out[-1] = out[-1].rstrip()[:-1] + ': ' + sentence + '.'
                else:
                    out.append(sentence + '.')
            else:
                out.extend(text_line[i:j])
            i = j
        else:
            out.append(text_line[i])
            i += 1
    return re.sub(':\\s*$', '.', '\n'.join(out), flags=re.M)

def clean_markup(text):
    t = re.sub('\\s*\\[trích:[^\\]]*\\]', '', text or '')
    t = re.sub('\\s*\\[\\d+\\](?:\\[\\d+\\])*', '', t)
    t = re.sub('\\s*—\\s*([^→\\n]+?)\\s*→\\s*', ' \\1 ', t)
    return t.replace('**', '').strip()

def lookup(r):
    if not r.get('tra_loi'):
        return r
    concat, ghi = tidy(r['tra_loi'])
    r['tra_loi_khuon'] = r['tra_loi']
    r['tra_loi'] = _merge_lists(concat, 8, False)
    if ghi:
        r['ghi_chu'] = ghi
    return r
SPEECH = [('\\bDữ liệu (?:hiện có )?(?:không|chưa) ghi\\b', 'Mình chưa có thông tin về'), (';?\\s*hộp thông tin chỉ có:\\s*', '. Mình chỉ biết '), ('\\s+khớp\\.', '.'), ('\\bTiêu biểu nhất:', 'Tiêu biểu có'), ('\\s+–\\s+(nơi sinh|quê quán|nghề nghiệp|quê / xuất thân):\\s*', ' có \\1 là '), (';\\s*(nơi sinh|quê quán|nghề nghiệp|quê / xuất thân):\\s*', ', \\1 là ')]

def rule_chat(text):
    concat, _ = tidy(text)
    concat = _merge_lists(concat, 5, True)
    for a, b in SPEECH:
        concat = re.sub(a, b, concat)
    concat = re.sub('(?<!\\.)\\.\\s+\\.(?!\\.)', '.', concat)
    return re.sub('\\n{2,}', '\n\n', concat).strip()
REFUSE = re.compile('(?i)chưa có thông tin|không có thông tin|không có dữ liệu|chưa rõ|không liệt kê|chưa liệt kê|không biết')
MORE = re.compile('(?i)một số (?:người|nghệ sĩ|bài|cái tên|nhóm)?\\s*(?:khác|nữa|còn lại)|và nhiều (?:người|nghệ sĩ) khác|cùng nhiều')

def check_rewrite(out, concat, name_inside, std):
    err = []
    num_orig = set(re.findall('(?<![\\d.])\\d{1,4}(?![\\d.])', concat))
    num_out = set(re.findall('(?<![\\d.])\\d{1,4}(?![\\d.])', out))
    missing_num = sorted(num_orig - num_out)
    if missing_num:
        err.append('thiếu số ' + ', '.join(missing_num[:5]))
    c_out = std(out)
    name_val = [t for t in dict.fromkeys(name_inside(concat)) if len(t) > 2][:6]
    missing_name = [t for t in name_val if std(t) not in c_out]
    if missing_name:
        err.append('thiếu tên ' + ', '.join(missing_name[:4]))
    if REFUSE.search(out) and (not REFUSE.search(concat)):
        err.append('từ chối dù có dữ liệu')
    if MORE.search(out) and (not re.search('(?i)\\bkhác\\b|còn lại', concat)):
        err.append('nói còn người khác khi danh sách đã đủ')
    return err
SYSTEM_CHAT = "Bạn là người bạn am hiểu nhạc Việt, đang trò chuyện. Viết lại THÔNG TIN thành câu trả lời tự nhiên bằng tiếng Việt, 1–4 câu, như một người kể lại cho bạn mình nghe. Quy tắc:\n- Chỉ dùng tên, tên bài, con số và năm có trong THÔNG TIN; không thêm điều gì mới, không khen.\n- Giữ đúng vai trò như THÔNG TIN nói (ai viết bài cho ai, ai hát, ai song ca với ai); không đổi nghề của ai, không đảo chiều quan hệ.\n- Câu hỏi đã được làm rõ: dùng đúng tên người trong câu hỏi, không dùng đại từ thay cho tên ở câu đầu.\n- Không gạch đầu dòng, không chữ đậm, không ngoặc ghi nguồn, không nhắc 'dữ liệu', 'đồ thị', 'hộp thông tin', 'Wikipedia'.\n- Giữ MỌI con số trong THÔNG TIN, viết bằng chữ số (12, không viết 'mười hai'). Trả lời đủ mọi ý của câu hỏi.\n- Danh sách đã có 'và N khác' thì giữ 'và N người khác'; danh sách đủ thì nêu hết, không thêm 'một số người khác'.\n- THÔNG TIN đã có câu trả lời thì không được nói 'chưa có thông tin'.\n- THÔNG TIN nói chưa có thông tin về điều gì thì nói ngắn gọn là mình chưa có thông tin về điều đó.\n- Trả lời thẳng vào câu hỏi ngay câu đầu. Không lặp lại câu hỏi, không chào."
SYSTEM_CHAT = DOM.ap(SYSTEM_CHAT)  # lĩnh vực theo APP_DOMAIN (app/domain.py)

def chat_prompt(question, content, before=()):
    u = ''
    if before:
        u += 'Vài lượt trước (chỉ để hiểu mạch, không nhắc lại):\n' + '\n'.join((f'- Hỏi: {q}' for q in list(before)[-3:])) + '\n\n'
    u += f'Câu hỏi: {question}\n\nTHÔNG TIN:\n{content[:1800]}'
    return [{'role': 'system', 'content': SYSTEM_CHAT}, {'role': 'user', 'content': u}]
GUEST_SPEECH = [('\\bDữ liệu (?:hiện có )?(?:không|chưa) ghi rõ\\b', 'Mình chưa có thông tin rõ về'), ('\\bDữ liệu (?:hiện có )?(?:không|chưa) ghi\\b', 'Mình chưa có thông tin về'), ('\\bDữ liệu (?:hiện có )?chưa có\\b', 'Mình chưa có'), ('\\bDữ liệu chỉ ghi\\b', 'Mình chỉ biết'), ('\\bdữ liệu (?:hiện có )?chưa ghi\\b', 'chưa có thông tin về'), ('\\bchưa có dữ liệu về\\b', 'chưa có thông tin về'), ('(?i)\\bcó thông tin về ([^.;]+?) nhưng chưa có thông tin về ([^.;(]+?)\\s*([.;(]|$)', 'Mình chưa có thông tin về \\2 của \\1\\3'), ('\\s*theo dữ liệu Wikipedia\\b', ''), ('\\s*theo dữ liệu quan hệ trong đồ thị của [^.;,]+', ''), ('\\bCó \\*\\*(\\d+) ([^*]+)\\*\\* khớp\\.', 'Có \\1 \\2.'), ('\\bCó (\\d+ [^.]+?) khớp\\.', 'Có \\1.'), ('\\bTiêu biểu nhất\\s*:', 'Tiêu biểu:'), ('\\bTheo năm sinh, muộn nhất:\\s*', 'Trẻ nhất là '), ('\\bTheo năm sinh, sớm nhất:\\s*', 'Lớn tuổi nhất là '), (',\\s*(sớm|muộn) nhất:\\s*', ', \\1 nhất là '), (',\\s*(?:lớn|nhiều) nhất:\\s*', ', nhiều nhất là '), (',\\s*(?:nhỏ|ít) nhất:\\s*', ', ít nhất là '), ('\\s*\\((?:[^()]*?\\b(?:không tính|chỉ tính|ký hợp đồng / công tác)\\b[^()]*)\\)', ''), ('\\s*\\(/[^()]*/\\)', ''), ('(?i)chưa có thông tin về thông tin này', 'chưa có thông tin này'), ('(?i)\\btheo dữ (?:liệu|kiện)(?: hiện có)?(?:,| thì)\\s*', ''), ('(?i)\\btrong dữ liệu(?: được cung cấp| hiện có)?\\b', ''), ('(?i)\\bdữ liệu (?:được )?cung cấp\\b', 'thông tin mình có'), ('(?i)\\bbạn chưa cung cấp\\b', 'mình chưa có'), ('(?:(?<=^)|(?<=[.!?]\\s))Tôi\\b(?=\\s+(?:đã|chưa|không|có|biết|nghĩ|tìm|xin|sẽ|đang|muốn|thấy|là|rất|cũng|chỉ|mới|vừa|hiểu|nhớ|e|tiếc))', 'Mình'), ('(?<=\\s)tôi(?=\\s+(?:đã|chưa|không|có|biết|nghĩ|tìm|xin|sẽ|đang|muốn|thấy|rất|cũng|chỉ|mới|vừa|hiểu|nhớ|e|tiếc))', 'mình'), ('(?i)\\s*(?:trong|theo) (?:các )?dữ kiện(?: này| được cung cấp| hiện có)?', ''), ('(?i)\\bdữ kiện chỉ ghi(?: rõ)?\\b', 'mình chỉ biết'), ('(?i)\\bkhông có dữ (?:liệu|kiện) nào (?:nói|cho thấy|ghi)\\b', 'mình chưa thấy thông tin nào cho thấy'), ('(?i)\\btrong danh sách mình có,?\\s*', ''), ('(?i)\\bdữ liệu hiện (?:tại|có) chỉ ghi nhận\\b', 'mình chỉ biết'), ('(?i)\\bdữ liệu hiện (?:tại|có)\\b', 'mình'), ('(?i)\\bMình chưa có thông tin (?:rõ )?về ([^.;\\n]+?)\\.', 'Phần \\1 mình chưa có thông tin.')]

def customer_voice(text):
    if not text:
        return (text, '')
    concat, ghi = tidy(text)
    for a, b in GUEST_SPEECH:
        concat = re.sub(a, b, concat)
    concat = re.sub('\\(\\s*\\)', '', concat)
    concat = re.sub('\\s+([,.;:])', '\\1', concat)
    concat = re.sub('(?<!\\.)\\.\\s+\\.(?!\\.)', '.', concat)
    concat = re.sub('(^|[.!?]\\s+)([a-zà-ỹ])', lambda m: m.group(1) + m.group(2).upper(), concat)
    concat = clean_markup(re.sub('\\n{3,}', '\n\n', concat)).strip()
    concat = '\n'.join(('   • ' + d.lstrip()[2:] if d.lstrip().startswith('• ') else d for d in concat.splitlines()))
    return (concat, ghi)
