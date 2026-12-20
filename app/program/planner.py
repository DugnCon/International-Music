from app import domain as DOM
import json
import re
from app.nlu import relation_meaning as RM
from . import tools as TOOLS
from . import schema as SCHEMA
NAME_TYPE = [('nhà sản xuất', 'NGUOI', 'NHA_SAN_XUAT'), ('ca sĩ|giọng ca', 'NGUOI', 'CA_SI'), ('nhạc sĩ|người sáng tác', 'NGUOI', 'NHAC_SI'), ('rapper|rappers', 'NGUOI', 'RAPPER'), ('nghệ sĩ|người|ai', 'NGUOI', None), ('nhóm nhạc|ban nhạc|boyband|boy band|girlgroup|girl group|nhóm|ban|band', 'NHOM_NHAC', None), ('thể loại|dòng nhạc|loại nhạc|dòng', 'DONG_NHAC', None), ('công ty|hãng đĩa|hãng|trung tâm', 'CONG_TY', None), ('cuộc thi', 'CUOC_THI', None), ('giải thưởng|giải', 'GIAI_THUONG', None)]
RE_SET = re.compile('(?i)(?:\\bai\\b|người nào|bao nhiêu|mấy|những|các|nào|liệt kê|kể tên|danh sách|tất cả|top|đếm|số lượng|gợi ý|vài|đại diện|tiêu biểu|nổi bật|nổi tiếng|hay nhất)')
RE_COUNT = re.compile('(?i)bao nhiêu|\\bmấy\\b|số lượng|đếm|tổng số|tổng cộng')
VERB_NUM = [(('hat_cung', ''), 'song ca|hát cùng|kết hợp|featuring|\\bfeat\\b|hợp tác'), (('viet_cho', '>'), 'sáng tác|viết|soạn'), (('hoc_tro', ''), 'học trò|thí sinh|dìu dắt'), (('giai', '>'), 'giải|đoạt|đề cử'), (('nhom', '>'), 'nhóm nhạc|ban nhạc')]
RE_MOST = re.compile('(?i)nhất|\\btop\\b|hàng đầu|đứng đầu')
ADJECTIVE = [('sớm|lâu đời|đầu tiên|cũ|già|lớn tuổi', 'min', 'nam'), ('muộn|mới nhất|trẻ|gần đây', 'max', 'nam'), ('ít(?: người| nghệ sĩ| thành viên)?', 'min', 'so'), ('đông|nhiều(?: người| nghệ sĩ| ca sĩ| thành viên| nhóm)?', 'max', 'so'), ('nổi tiếng|tiêu biểu|nổi bật|hàng đầu|đại diện|hay|lớn|nổi', 'max', 'muc_ket_noi')]
KEY_DEFAULT = {'DONG_NHAC': 'so:dong_nhac:<', 'CONG_TY': 'so:cong_ty:<', 'CUOC_THI': 'so:cuoc_thi:<'}
KEY_YEAR = {'NHOM_NHAC': 'nam_ra_doi', 'CONG_TY': 'nam_ra_doi', 'NGUOI': 'nam_sinh'}
KEY_NUM = {'DONG_NHAC': 'so:dong_nhac:<', 'NHOM_NHAC': 'so:nhom:<', 'CONG_TY': 'so:cong_ty:<', 'CUOC_THI': 'so:cuoc_thi:<', 'NGUOI': 'so:hat_cung'}
RE_COMPARE = re.compile('(?i)so sánh|so với|hơn|cái nào|bên nào|nhóm nào hơn|khác gì|khác nhau|giống|(?:nào|ai)\\s.{0,25}\\b(?:trước|sau)\\b')
RE_INTERSECT = re.compile('(?i)\\bvừa\\b.*\\bvừa\\b|\\bcả\\b.+\\b(?:và|lẫn)\\b|đồng thời|\\blẫn\\b')
RE_OR = re.compile('(?i)\\bhoặc\\b|\\bhay là\\b')
RE_SAME = re.compile('(?i)\\b(?:cùng|giống)\\s+(thể loại|dòng nhạc|dòng|nhóm|ban|công ty|hãng đĩa|hãng|cuộc thi)(?:\\s+(?:nhạc|với))?')
SAME_MEANING = {'thể loại': ['dong_nhac'], 'dòng nhạc': ['dong_nhac'], 'dòng': ['dong_nhac'], 'nhóm': ['nhom', 'cong_ty'], 'ban': ['nhom', 'cong_ty'], 'công ty': ['cong_ty'], 'hãng': ['cong_ty'], 'hãng đĩa': ['hang_dia'], 'cuộc thi': ['cuoc_thi']}
RE_LABEL = 'hãng đĩa|hãng thu âm|hãng băng đĩa|phát hành'
RE_JOIN_END = re.compile('(?i)liên quan|liên hệ|kết nối|nối với nhau|quan hệ|với nhau|quen nhau|biết nhau|điểm chung')
ASK_ATTR = [('thành lập|ra đời|lập ra|được lập|lập nhóm|thành lập', ['nam_thanh_lap', 'nam_bat_dau_hoat_dong']), ('sáng lập|ai lập|người lập|chủ (?:nhân|sở hữu)', ['nguoi_sang_lap']), ('tan rã|giải tán|giải thể|\\btan\\b|ngừng hoạt động|chia tay', ['con_hoat_dong', 'nam_giai_the', 'nam_ket_thuc_hoat_dong']), ('còn (?:hoạt động|hát|diễn|chơi|tồn tại)|còn không|vẫn còn', ['con_hoat_dong', 'nam_hoat_dong']), ('hoạt động|năm hoạt động|từ năm nào', ['nam_hoat_dong']), ('hãng|label|công ty', ['hang']), ('đến từ|ở đâu|quê|xuất thân', ['noi'])]
ASK_REL = [('thành viên|gồm (?:những )?ai|có (?:những )?ai|những ai|bao nhiêu người|mấy người|nghệ sĩ nào|ca sĩ nào|ai (?:đang )?(?:ở|thuộc)|dưới trướng', {'NHOM_NHAC': ('nhom', '<'), 'CONG_TY': ('cong_ty', '<'), 'CUOC_THI': ('cuoc_thi', '<')}), ('(?:ở|thuộc|trong|của|thành viên)\\s+(?:nhóm|ban)(?: nhạc)?(?: nào| gì)?|nhóm nào|ban nào', {'NGUOI': ('nhom', '>')}), ('thể loại|dòng nhạc|nhạc gì|chơi gì|hát gì|làm nhạc gì|loại nhạc', {'NHOM_NHAC': ('dong_nhac', '>'), 'NGUOI': ('dong_nhac', '>')}), (RE_LABEL, {'NHOM_NHAC': ('hang_dia', '>'), 'NGUOI': ('hang_dia', '>')}), ('công ty|hãng', {'NHOM_NHAC': ('cong_ty', '>'), 'NGUOI': ('cong_ty', '>')})]
RE_DESCRIPTION = re.compile('(?i)kể .{0,25}\\bvề\\b|nghe về|cho (?:tôi|mình|em|tớ) biết|tìm hiểu|là gì|là ai|là nhóm gì|là ban gì|giới thiệu|kể (?:sơ )?(?:qua|về)|biết về|thông tin|nguồn gốc|bắt nguồn|xuất xứ|khác gì|là thể loại gì|là dòng nhạc gì')
RE_GENDER = [(re.compile('(?i)\\bnữ\\b|girlgroup|girl group'), 'nữ'), (re.compile('(?i)(?<!việt )(?<!miền )(?<!phương )(?<!hà )(?<!quảng )\\bnam\\b(?!\\s*(?:bộ|định|trung|kỳ|mỹ|phi|á|hàn|cực))|boyband|boy band'), 'nam')]
RE_REMAINING = [(re.compile('(?i)còn hoạt động|đang hoạt động|vẫn hoạt động'), True), (re.compile('(?i)đã tan rã|đã giải tán|ngừng hoạt động|không còn hoạt động'), False)]
JOIN = []
CONDITION_OLD = None
# Quan hệ của đồ thị quốc tế theo động từ trong câu hỏi tập (không nêu tên): (mẫu, ý nghĩa, chiều nhìn từ loại đáp án). Dùng cho khoá đếm
# của «… nhiều nhất» và cho lọc theo năm trên cạnh («rời nhóm trước 1975», «hãng được lập sau 2010»). Mẫu đứng trước thắng mẫu sau.
VERB_REL_INTL = {
    'NGUOI': [('chịu ảnh hưởng|lấy cảm hứng|bị ảnh hưởng', 'anh_huong_tu', ''),
              ('truyền cảm hứng|ảnh hưởng (?:đến|tới|lên|cho)|là thần tượng|là idol', 'truyen_cam_hung_cho', ''),
              ('rời nhóm|rời ban|tách nhóm|tách khỏi|đi solo|hát solo|solo', 'tach_nhom_solo', '>'),
              ('thành lập|sáng lập|lập hãng|lập ra', 'lap_hang', '>'), ('tranh chấp|(?<!sự )(?<!điều )kiện(?! toàn)', 'tranh_chap_hang', '>'),
              ('sản xuất|producer', 'san_xuat', '>'), ('viết bài|viết nhạc|sáng tác', 'viet_cho', '>'), ('ký hợp đồng|ký với|đầu quân', 'cong_ty', '>'),
              ('gia nhập|vào nhóm|vào ban', 'nhom', '>')],
    'CONG_TY': [('thành lập|sáng lập|lập ra|được lập', 'lap_hang', '<'), ('tranh chấp|(?<!sự )(?<!điều )kiện(?! toàn)', 'tranh_chap_hang', '<'), ('ký hợp đồng|ký với|nghệ sĩ|ca sĩ', 'cong_ty', '<')],
    'NHOM_NHAC': [('rời nhóm|tách nhóm|tách khỏi|solo', 'tach_nhom_solo', '<'), ('gia nhập|thành viên', 'nhom', '<')],
    'DONG_NHAC': [('nghệ sĩ|ca sĩ|ban nhạc|nhóm', 'dong_nhac', '<')],
}


def far_types(meaning, direction):
    """Loại nút ở đầu kia của ý nghĩa quan hệ theo chiều (đọc chữ ký cạnh của đồ thị đang nạp)."""
    out = set()
    for t, d in RM.MEANING.get(meaning, ('', []))[1]:
        if d != '~' and direction and d != direction:
            continue
        out |= set(SCHEMA.LD.get('sig', {}).get((t, direction or d if d != '~' else '>'), set()))
    return out


def verb_relation(qs, typ):
    """(ý nghĩa, chiều) của động từ quan hệ trong câu tập theo loại đáp án typ; None nếu không có / ý nghĩa bị ẩn ở đồ thị đang nạp."""
    if not DOM.INTL:
        return None
    for p_, yn, ch in VERB_REL_INTL.get(typ, ()):
        if yn in RM.MEANING and yn not in RM.AN and has('(?<!\\w)(?:' + p_ + ')(?!\\w)', qs):
            return (yn, ch or None)
    return None

def unaccented(qs):
    return SCHEMA.strip_accents(qs) == qs

def has(p, qs):
    if re.search('(?i)' + p, qs):
        return True
    return unaccented(qs) and bool(re.search('(?i)' + SCHEMA.strip_accents(p), qs))

def _position(p, qs):
    pp = SCHEMA.strip_accents(p) if unaccented(qs) else p
    return [(m.start(), m.end()) for m in re.finditer('(?i)(?<!\\w)(?:' + pp + ')(?!\\w)', qs)]

def _target(qs, ents):
    cands = []
    for p, typ, job in NAME_TYPE:
        for a, b in _position(p, qs):
            if any((abs(e['vi_tri'] - b) <= 2 and e['loai'] == typ for e in ents)):
                continue
            if any((e['vi_tri'] <= a < e['vi_tri'] + len(e['doan']) for e in ents)):
                continue
            cands.append((a, b, typ, job))
    cands.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    out, all_ = ([], -1)
    for a, b, typ, job in cands:
        if a >= all_:
            out.append((a, typ, job))
            all_ = b
    return out

def edge_condition(qs, yn, eid):
    condition = {}
    if yn == 'giai' and has('(?<!\\w)(?:đoạt|thắng|giành|nhận giải|vô địch|quán quân)(?!\\w)', qs):
        condition['che_do'] = 'doat'
    elif yn == 'giai' and has('(?<!\\w)(?:đề cử|được đề cử|de cu)(?!\\w)', qs):
        condition['che_do'] = 'de_cu'
    name_ = SCHEMA.base_name(SCHEMA.LD['node'].get(eid, {}).get('name') or '')
    for m in re.finditer('(?<!\\d)((?:19|20)\\d\\d)(?!\\d)', qs):
        if m.group(1) in name_ or re.search('(?i)(?:trước|sau|truoc)\\s+(?:năm\\s+|nam\\s+)?$', qs[:m.start()]):
            continue
        condition['nam'] = int(m.group(1))
        break
    return condition

def _pick_relation(goal_type, type_e, qs):
    ds = SCHEMA.link_two_types(goal_type, type_e)
    if not ds:
        return None
    try:
        from app.core import dialogue as DLG
        for yn, tmpl in DLG.LEX:
            if yn in [d[0] for d in ds] and re.search(tmpl, qs, re.I):
                return next((d for d in ds if d[0] == yn))
    except Exception:
        pass
    return next((d for d in ds if d[0] != 'hang_dia'), ds[0])

def _key(except_similar, typ, qs=''):
    if typ == 'CONG_TY' and except_similar != 'nam' and has(RE_LABEL, qs) and 'hang_dia' not in RM.AN:   # đồ thị không có THUOC_HANG_DIA: hãng = cong_ty
        return 'so:hang_dia:<'
    return {'nam': KEY_YEAR.get(typ), 'so': KEY_NUM.get(typ), 'muc_ket_noi': KEY_DEFAULT.get(typ, 'muc_ket_noi')}[except_similar]
RE_WORD_FIX = re.compile('(?i)\\bà nhầm\\b|\\bnhầm rồi\\b|\\bý (?:mình|tôi|em|tớ) là\\b|\\bkhông phải\\b.{0,20}\\bmà là\\b')
RE_ENUMERATE = re.compile('(?i)danh sách|liệt kê|tất cả|toàn bộ|hệ thống có|những .{0,12} nào có')

def _clean(qs, ents):
    m = RE_WORD_FIX.search(qs)
    if m:
        after = {e['loai'] for e in ents if e['vi_tri'] > m.start()}
        ents = [e for e in ents if e['vi_tri'] > m.start() or e['loai'] not in after]
    out, done = ([], set())
    for e in ents:
        if e['id'] not in done:
            out.append(e)
            done.add(e['id'])
    return out

def _single_entity(qs, e):
    out, done = ([], set())
    for p, ds in ASK_ATTR:
        if has(p, qs):
            for tt in ds:
                if e['loai'] in SCHEMA.ATTRIBUTE[tt][1] and tt not in done:
                    done.add(tt)
                    out.append([{'op': 'tim', 'id': e['id']}, {'op': 'hoi_thuoc_tinh', 'thuoc_tinh': tt}])
    for p, m in ASK_REL:
        if has(p, qs) and e['loai'] in m and (not out):
            yn, ch = m[e['loai']]
            out.append([{'op': 'tim', 'id': e['id']}, {'op': 'lien_ket', 'y_nghia': yn, 'chieu': ch}] + ([{'op': 'dem'}] if has(RE_COUNT.pattern[4:], qs) else []))
    if out:
        return out
    if has(RE_DESCRIPTION.pattern[4:], qs) or len(re.findall('\\w+', qs)) <= len(e['doan'].split()) + 3:
        return [[{'op': 'tim', 'id': e['id']}, {'op': 'mo_ta'}]]
    return []

def plan(qs, ents, base=None):
    cts = _plan(qs, ents, base)
    if cts and re.search('(?i)(?<!\\w)nghệ sĩ(?!\\w)', qs) and (not re.search('(?i)(?<!\\w)(?:ca sĩ|nhạc sĩ|rapper|nhà sản xuất)(?!\\w)', qs)):
        count_ = [c for c in cts if any((b.get('op') == 'dem' for b in c))]
        if not count_ and any((b.get('op') == 'tim' for c in cts for b in c)):
            return []
        cts = [[{**b, 'loai': 'NGHE_SI'} if b.get('op') == 'tim_tat_ca' and b.get('loai') == 'NGUOI' and (not b.get('nghe')) else b for b in c] for c in cts]
    return cts

def _plan(qs, ents, base=None):
    ents = _clean(qs, ents)
    person = [e for e in ents if e['loai'] == 'NGUOI']
    if person and has('năm nào|khi nào|bao giờ|từ năm|vào năm|năm bao nhiêu|năm mấy|thời điểm', qs):
        return []
    if len(person) >= 3 and has(RE_JOIN_END.pattern[4:], qs):
        ct, cur = ([{'op': 'tim', 'id': person[0]['id']}], 0)
        for e in person[1:8]:
            ct.append({'op': 'tim', 'id': e['id']})
            ct.append({'op': 'hop', 'vao': [cur, len(ct) - 1]})
            cur = len(ct) - 1
        return [ct + [{'op': 'lien_quan_nhom', 'vao': [cur]}]]
    target = _target(qs, ents)
    primary = [e for e in ents if e['loai'] in ('NHOM_NHAC', 'DONG_NHAC', 'CONG_TY', 'CUOC_THI')]
    same_type = [e for e in ents if e['loai'] != 'NGUOI']
    if len(same_type) >= 2 and same_type[0]['loai'] == same_type[1]['loai'] and has(RE_COMPARE.pattern[4:], qs):
        a, b = (same_type[0], same_type[1])
        ct = [{'op': 'tim', 'id': a['id']}, {'op': 'tim', 'id': b['id']}, {'op': 'hop', 'vao': [0, 1]}]
        for p_, order, kt in ADJECTIVE[:2] + [('trước|sau', 'min', 'nam')]:
            if kt == 'nam' and has('(?<!\\w)(?:' + p_ + ')', qs) and KEY_YEAR.get(a['loai']):
                return [ct + [{'op': 'so_sanh', 'khoa': KEY_YEAR[a['loai']]}]]
        d = [x for x in target if x[1] != a['loai']]
        if d:
            qh = SCHEMA.link_two_types(a['loai'], d[0][1])
            if qh:
                k_ = _key('so', 'CONG_TY', qs) + f':{d[0][1]}' if a['loai'] == 'CONG_TY' else f'so:{qh[0][0]}:{qh[0][1]}:{d[0][1]}'
                return [ct + [{'op': 'so_sanh', 'khoa': k_}]]
        if has('nhiều|ít|đông|số lượng', qs) and a['loai'] in KEY_NUM:
            return [ct + [{'op': 'so_sanh', 'khoa': _key('so', a['loai'], qs)}]]
        return [ct + [{'op': 'mo_ta'}]]
    has_set = has(RE_SET.pattern[4:], qs) or has(RE_COUNT.pattern[4:], qs) or has(RE_MOST.pattern[4:], qs)
    m_same0 = RE_SAME.search(qs) or (unaccented(qs) and re.search(SCHEMA.strip_accents(RE_SAME.pattern), qs, re.I))
    if len(primary) == 1 and (not person) and (not m_same0) and (not target or target[0][1] == primary[0]['loai'] or (target[0][1] == 'NGUOI' and (not target[0][2]) and (primary[0]['loai'] == 'NHOM_NHAC'))):
        ct = _single_entity(qs, primary[0])
        if ct:
            return ct
    if target and has_set:
        _, typ, job = target[0]
        neo = [e for e in ents if e['loai'] == typ]
        if RM.asked_rank(qs) and any((e['loai'] == 'CUOC_THI' for e in ents)):
            return []
        if len(person) == 1 and len(ents) == 1 and (typ in ('CONG_TY', 'GIAI_THUONG', 'CUOC_THI')):
            return []
        if neo and (not (typ == 'DONG_NHAC' and has('nhánh|\\bhọ\\b|\\bnhư\\b|giống|cùng loại', qs))) and (not (RE_SAME.search(qs) or (unaccented(qs) and re.search(SCHEMA.strip_accents(RE_SAME.pattern), qs, re.I)))):
            return []
        if typ == 'NGUOI' and CONDITION_OLD and CONDITION_OLD(qs) and (not [e for e in ents if e['loai'] != 'NGUOI']):
            return []
        ct = [dict(b) for b in base] if base else [{'op': 'tim_tat_ca', 'loai': typ, **({'nghe': job} if job else {})}]
        cur = len(ct) - 1
        if base and job:
            ct.append({'op': 'loc_nghe', 'nghe': job, 'vao': [cur]})
            cur = len(ct) - 1
        q_gender = qs
        for e in ents:
            q_gender = q_gender.replace(e['doan'], ' ')
        for _, l2, n2 in target[1:]:
            if l2 == 'NGUOI' and n2 and (n2 != job) and (typ == 'NGUOI'):
                ct.append({'op': 'loc_nghe', 'nghe': n2, 'vao': [cur]})
                cur = len(ct) - 1
        m_same = RE_SAME.search(qs) or (unaccented(qs) and re.search(SCHEMA.strip_accents(RE_SAME.pattern), qs, re.I))
        if typ == 'DONG_NHAC' and has('nhánh|\\bhọ\\b|\\bnhư\\b|giống|cùng loại|thuộc dòng', qs):
            hos = list(dict.fromkeys((h[0] for e in ents if e['loai'] == 'DONG_NHAC' for h in [SCHEMA.attribute(e['id'], 'ho')] if h)))
            for h in hos[:1]:
                ct.append({'op': 'loc_thuoc_tinh', 'thuoc_tinh': 'ho', 'phep': '=', 'gia_tri': h, 'vao': [cur]})
                cur = len(ct) - 1
        filt = [e for e in ents if e['loai'] != typ or m_same]
        group_filter = []
        for e in filt:
            if m_same and e['loai'] == typ:
                name_q = m_same.group(1).lower()
                yns = SAME_MEANING.get(name_q) or SAME_MEANING.get({SCHEMA.strip_accents(k): k for k in SAME_MEANING}.get(name_q, ''), ['dong_nhac'])
                if typ == 'DONG_NHAC':
                    they = SCHEMA.attribute(e['id'], 'ho')
                    if they:
                        ct.append({'op': 'loc_thuoc_tinh', 'thuoc_tinh': 'ho', 'phep': '=', 'gia_tri': they[0], 'vao': [cur]})
                        cur = len(ct) - 1
                    continue
                orig_cur, branch = (cur, [])
                for yn in yns:
                    ct += [{'op': 'tim', 'id': e['id']}, {'op': 'lien_ket', 'y_nghia': yn, 'chieu': '>'}]
                    ct.append({'op': 'loc_quan_he', 'y_nghia': yn, 'chieu': '>', 'vao': [orig_cur, len(ct) - 1]})
                    branch.append(len(ct) - 1)
                cur = branch[0]
                for b in branch[1:]:
                    ct.append({'op': 'hop', 'vao': [cur, b]})
                    cur = len(ct) - 1
                ct.append({'op': 'tim', 'id': e['id']})
                ct.append({'op': 'bo', 'vao': [cur, len(ct) - 1]})
                cur = len(ct) - 1
                continue
            qh = _pick_relation(typ, e['loai'], qs)
            if not qh:
                continue
            ct.append({'op': 'tim', 'id': e['id']})
            ct.append({'op': 'loc_quan_he', 'y_nghia': qh[0], 'chieu': qh[1], 'vao': [cur, len(ct) - 1], **edge_condition(qs, qh[0], e['id'])})
            group_filter.append(len(ct) - 1)
            cur = len(ct) - 1
        if len(group_filter) >= 2 and has(RE_OR.pattern[4:], qs) and (not has(RE_INTERSECT.pattern[4:], qs)):
            a, b = (group_filter[0], group_filter[1])
            ct[b]['vao'] = [0, ct[b]['vao'][1]]
            ct.append({'op': 'hop', 'vao': [a, b]})
            cur = len(ct) - 1
        for p, g in RE_GENDER:
            hit = re.search('(?:' + SCHEMA.strip_accents(p.pattern.replace('(?i)', '')) + ')(?!\\s*\\d)', q_gender, re.I) if unaccented(qs) else p.search(q_gender)
            if hit and typ in ('NHOM_NHAC', 'NGUOI'):
                ct.append({'op': 'loc_thuoc_tinh', 'thuoc_tinh': 'gioi', 'phep': '=', 'gia_tri': g, 'vao': [cur]})
                cur = len(ct) - 1
                break
        for p, v in RE_REMAINING:
            if p.search(qs) or (unaccented(qs) and re.search(SCHEMA.strip_accents(p.pattern), qs, re.I)):
                ct.append({'op': 'loc_thuoc_tinh', 'thuoc_tinh': 'con_hoat_dong', 'phep': '=', 'gia_tri': v, 'vao': [cur]})
                cur = len(ct) - 1
                break
        concat = next((n for n in sorted(JOIN, key=len, reverse=True) if has('(?<!\\w)' + re.escape(n) + '(?!\\w)', q_gender)), None)
        if concat and typ in ('NHOM_NHAC', 'NGUOI'):
            ct.append({'op': 'loc_thuoc_tinh', 'thuoc_tinh': 'noi', 'phep': 'chua', 'gia_tri': concat, 'vao': [cur]})
            cur = len(ct) - 1
        vr_ = verb_relation(qs, typ)
        from app.retrieval import catalog_query as CQ_
        bnd_ = [(op_, y_) for op_, y_, _ in CQ_.year_bounds(qs)] if DOM.INTL else []
        yr_ = bnd_[0] if bnd_ else None
        m_year = re.search('(?i)(trước|sau|truoc)\\s+(?:năm\\s+|nam\\s+)?((?:19|20)\\d\\d)', qs)
        if vr_ and yr_ and not has('(?<!\\w)(?:sinh|ra đời)(?!\\w)', qs):
            # năm gắn với quan hệ trong câu (năm trên cạnh), không phải năm sinh / năm thành lập của phần tử
            ct.append({'op': 'loc_canh_nam', 'y_nghia': vr_[0], 'chieu': vr_[1], 'phep': yr_[0], 'nam': yr_[1], 'vao': [cur],
                       **({'them_can': [list(b) for b in bnd_[1:]]} if len(bnd_) > 1 else {})})
            cur = len(ct) - 1
        elif yr_ and typ in KEY_YEAR:
            for op_, y_ in bnd_:   # mọi cận (từ … đến …): mỗi cận một bước lọc trên cùng thuộc tính năm
                ct.append({'op': 'loc_thuoc_tinh', 'thuoc_tinh': KEY_YEAR[typ], 'phep': op_, 'gia_tri': y_, 'vao': [cur]})
                cur = len(ct) - 1
        elif m_year and typ in KEY_YEAR:
            ct.append({'op': 'loc_thuoc_tinh', 'thuoc_tinh': KEY_YEAR[typ], 'phep': '>' if m_year.group(1).lower() == 'sau' else '<', 'gia_tri': int(m_year.group(2)), 'vao': [cur]})
            cur = len(ct) - 1
        clear = has('bao nhiêu|số lượng|đếm|danh sách|liệt kê|tất cả|toàn bộ|kể tên', qs)
        pipeline = clear or has('\\bmấy\\b|nhất|những .{0,20}nào|các .{0,20}nào|\\bnào\\b', qs)
        verb_phrase = (vr_ if vr_ and has(RE_MOST.pattern[4:], qs) else None) or (next((y for y, p_ in VERB_NUM if has(p_, qs)), None) if typ == 'NGUOI' and has(RE_MOST.pattern[4:], qs) else None)
        if len(ct) == 1 and (not base) and (not pipeline or (typ == 'NGUOI' and (not clear) and (not verb_phrase))):
            return []
        ask_list = has('là những ai|là ai|những ai|kể (?:đại|tên|ra)?|liệt kê|danh sách', qs)
        if has(RE_COUNT.pattern[4:], qs) and (not ask_list):
            return [ct + [{'op': 'dem', 'vao': [cur]}]]
        for p, order, kt in ADJECTIVE:
            if (has(RE_MOST.pattern[4:], qs) or kt == 'nam') and has('(?<!\\w)(?:' + p + ')', qs):
                k = _key(kt, typ, qs)
                if kt == 'so' and (typ == 'NGUOI' or vr_) and verb_phrase and (not group_filter):
                    k = f'so:{verb_phrase[0]}:{verb_phrase[1]}' if verb_phrase[1] else f'so:{verb_phrase[0]}'
                    far_ = far_types(verb_phrase[0], verb_phrase[1]) if vr_ else set()
                    if verb_phrase[1] and len(far_) == 1 and not far_ <= SCHEMA.TYPE_COUNT:
                        k += ':' + next(iter(far_))   # đếm đúng loại ở đầu kia (hãng đĩa), không mặc định người / nhóm
                if kt == 'so' and group_filter and (not has('nhiều\\s+(?:người|nghệ sĩ|ca sĩ|thành viên|nhóm)|ít\\s+(?:người|nghệ sĩ|thành viên)', qs)):
                    f_ = ct[group_filter[-1]]
                    k = f'lan:{f_['y_nghia']}:{f_['chieu']}:{('doat' if f_['y_nghia'] == 'giai' and has('đoạt|thắng|giành|nhận giải|vô địch|quán quân', qs) else '')}:{ct[f_['vao'][1]]['id']}'
                if k:
                    return [ct + [{'op': 'xep_hang', 'khoa': k, 'thu_tu': order, 'k': 10, 'vao': [cur]}]]
        k = 60 if has(RE_ENUMERATE.pattern[4:], qs) else 30 if any(b.get('op') == 'loc_canh_nam' for b in ct) else 12
        return [ct + [{'op': 'xep_hang', 'khoa': _key('muc_ket_noi', typ, qs) if typ == 'CONG_TY' else KEY_DEFAULT.get(typ, 'muc_ket_noi'), 'thu_tu': 'max', 'k': k, 'vao': [cur]}]]
    if len(primary) >= 1 and (not person):
        return _single_entity(qs, primary[0])
    return []
EXAMPLE = [('Có bao nhiêu nhạc sĩ thuộc dòng Jazz?', [{'op': 'tim_tat_ca', 'loai': 'NGUOI', 'nghe': 'NHAC_SI'}, {'op': 'tim', 'id': '<id Jazz>'}, {'op': 'loc_quan_he', 'y_nghia': 'dong_nhac', 'chieu': '>', 'vao': [0, 1]}, {'op': 'dem'}]), ('Công ty nào có nhiều nghệ sĩ nhất?', [{'op': 'tim_tat_ca', 'loai': 'CONG_TY'}, {'op': 'xep_hang', 'khoa': 'so:cong_ty:<', 'thu_tu': 'max', 'k': 5}])]

def plan_llm(qs, ents, llm_call):
    tt = '\n'.join((f'- {e['id']}: {e['ten']} ({SCHEMA.TYPE.get(e['loai'], e['loai'])})' for e in ents)) or '(không có)'
    sysm = DOM.ap('Bạn dịch câu hỏi về âm nhạc Việt Nam thành CHƯƠNG TRÌNH chạy trên đồ thị tri thức. KHÔNG trả lời câu hỏi. Chỉ trả JSON {"chuong_trinh": [ {"op": ..., ...}, ... ]} hoặc {"chuong_trinh": null} nếu câu không hỏi về tập / nhóm nhạc / thể loại.\nMỗi bước dùng kết quả bước liền trước; phép cần hai tập thì ghi "vao": [chỉ số bước].\nCác phép:\n') + TOOLS.describe_registry() + '\nLoại: ' + ', '.join(SCHEMA.TYPE) + '\nNghề: ' + ', '.join(SCHEMA.JOB) + "\nÝ nghĩa quan hệ (y_nghia), chiều '>' = tập hiện tại là đầu nguồn:\n" + '\n'.join((f'- {k}: {v[0]}' for k, v in RM.MEANING.items())) + '\nThuộc tính: ' + ', '.join((f'{k} ({v[0]})' for k, v in SCHEMA.ATTRIBUTE.items())) + '\nKhoá xếp hạng: thuộc tính, hoặc so:<y_nghia>:<chiều> = số hàng xóm theo quan hệ.\nChỉ dùng id trong danh sách thực thể. Ví dụ:\n' + '\n'.join((f'Câu: {c}\n{json.dumps({'chuong_trinh': p}, ensure_ascii=False)}' for c, p in EXAMPLE))
    out = llm_call([{'role': 'system', 'content': sysm}, {'role': 'user', 'content': f'Thực thể đã nhận:\n{tt}\nCâu: "{qs}"'}], 400, json_mode=True)
    try:
        ct = json.loads(re.search('\\{.*\\}', out, re.S).group(0)).get('chuong_trinh')
    except Exception:
        return []
    return [ct] if isinstance(ct, list) and ct else []
