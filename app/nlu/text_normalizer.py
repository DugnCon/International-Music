import re
import unicodedata
ABBREV = {'k': 'không', 'ko': 'không', 'kh': 'không', 'khg': 'không', 'hok': 'không', 'hông': 'không', 'hem': 'không', 'kô': 'không', 'bn': 'bao nhiêu', 'bnhieu': 'bao nhiêu', 'bnh': 'bao nhiêu', 'r': 'rồi', 'rùi': 'rồi', 'j': 'gì', 'gi': 'gì', 'z': 'vậy', 'v': 'vậy', 'dz': 'vậy', 'dc': 'được', 'đc': 'được', 'dk': 'được', 'đk': 'được', 'ntn': 'như thế nào', 'tn': 'thế nào', 'sao z': 'sao vậy', 'cty': 'công ty', 'ct': 'công ty', 'hd': 'hợp đồng', 'hđ': 'hợp đồng', 'qq': 'quán quân', 'hlv': 'huấn luyện viên', 'vs': 'với', 'w': 'với', 'duet': 'song ca', 'ft': 'featuring', 'feat': 'featuring', 'bh': 'bài hát', 'ns': 'nhạc sĩ', 'nsi': 'nhạc sĩ', 'nsĩ': 'nhạc sĩ', 'cs': 'ca sĩ', 'csi': 'ca sĩ', 'csĩ': 'ca sĩ', 'sg': 'Sài Gòn', 'hn': 'Hà Nội', 'hcm': 'Thành phố Hồ Chí Minh', 'tphcm': 'Thành phố Hồ Chí Minh', 'ae': 'anh em', 'mng': 'mọi người', 'mn': 'mọi người', 'ng': 'người', 'ns.': 'nhạc sĩ', 'tgia': 'tác giả', 'sn': 'sinh năm', 'qtich': 'quốc tịch'}
ONE_CHAR = {'k', 'r', 'j', 'z', 'v', 'w'}
RE_ACCENTED = re.compile('[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]', re.I)
D = {'tat': {}, 'lien': {}, 'ten': set()}

def strip_accents(s):
    s = unicodedata.normalize('NFD', (s or '').lower())
    return unicodedata.normalize('NFC', ''.join((c for c in s if unicodedata.category(c) != 'Mn'))).replace('đ', 'd')

def build(nodes):
    from app.core import dialogue as DLG
    off, link, real_name = ({}, {}, set())
    for i, n in nodes.items():
        g = re.sub('\\s*\\(.*\\)$', '', n.get('name') or '').strip()
        if g:
            real_name.add(strip_accents(g))
            if getattr(DLG, 'INTL', False):
                # English domain: "jay z" (Jay-Z), "ac dc" are a name, so "z" / "v" inside them are not teen-code for "vậy"
                real_name.add(strip_accents(re.sub(r'(?<=\w)[-./](?=\w)', ' ', g)))
        if n.get('type') not in ('NGUOI', 'NHOM_NHAC', 'CONG_TY', 'CUOC_THI', 'GIAI_THUONG', 'DONG_NHAC'):
            continue
        name_val = re.sub('\\s*\\(.*\\)$', '', n.get('name') or '').strip()
        w = re.findall('[\\w\\-]+', strip_accents(name_val))
        if len(w) >= 3:
            off.setdefault(''.join((x[0] for x in w)), set()).add(name_val)
        if len(w) >= 2:
            link.setdefault(''.join(w), set()).add(name_val)
    D['tat'] = {k: next(iter(v)) for k, v in off.items() if len(v) == 1 and len(k) >= 3}
    D['lien'] = {k: next(iter(v)) for k, v in link.items() if len(v) == 1 and len(k) >= 4}
    D['ten'] = real_name

def inside_longer_name(toks):
    w = [strip_accents(re.sub('^[^\\w]+|[^\\w]+$', '', t)) for t in toks]
    retain = set()
    for n in range(min(8, len(w)), 1, -1):
        for a in range(len(w) - n + 1):
            if ' '.join(w[a:a + n]) in D.get('ten', ()):
                retain.update(range(a, a + n))
    return retain

RE_LEAD_FILLER = re.compile('(?i)(^|(?<=[?!.;]\\s))\\s*(?:(?:bạn|ad|admin|bot|ơi)\\s+(?:ơi|à|này)\\s*,?\\s*|cho\\s+(?:mình|tôi|em|tớ|tui|anh|chị)\\s+(?:hỏi|biết)(?:\\s+(?:chút|xíu|một chút|với|thử|thêm))?(?:\\s+là)?\\s*,?\\s*|xin\\s+hỏi\\s*,?\\s*|(?:mình|tôi|em)\\s+(?:muốn|cần)\\s+hỏi(?:\\s+là)?\\s*,?\\s*)+')
RE_TAIL_FILLER = re.compile('(?i)(?:\\s*,?\\s+(?:vậy|thế|nhỉ|nhé|nha|ạ|à|hả|hở|hen|ha|đi|với ạ|vậy ạ|thế ạ|vậy nhỉ|thế nhỉ|vậy bạn|nhỉ bạn|bạn nhỉ|bạn ơi|ạ bạn))+(?=\\s*(?:[?!.;]|$))')


def strip_fillers(t, min_words=2):
    t2 = RE_TAIL_FILLER.sub('', RE_LEAD_FILLER.sub(lambda m: m.group(1), t or ''))
    t2 = re.sub('\\s+', ' ', t2).strip()
    if t2 and t2[:1].islower() and (t or '')[:1].isupper():
        t2 = t2[:1].upper() + t2[1:]
    return t2 if len(re.findall('\\w+', t2)) >= min_words else (t or '')


def normalize(qs):
    qs = strip_fillers(qs)
    ghi, out = ([], [])
    toks = re.findall('\\S+', qs or '')
    retain = inside_longer_name(toks)
    for j, tk in enumerate(toks):
        m = re.match('^([^\\w]*)([\\w\\-.đĐ]+?)([^\\w]*)$', tk)
        if not m or j in retain:
            out.append(tk)
            continue
        opening, w, suffix = m.groups()
        wl = w.lower()
        wb = strip_accents(w)
        new = None
        if w == wl and wl in ABBREV and (wl not in ONE_CHAR or j > 0):
            new = ABBREV[wl]
        if new and new != w:
            ghi.append(f'{w} → {new}')
            out.append(opening + new + suffix)
        else:
            out.append(tk)
    sentence = ' '.join(out)
    return (sentence, ghi)

def alias_of(word):
    wb = strip_accents(re.sub('[^\\w\\-]', '', word or ''))
    if not wb or wb in D['ten']:
        return None
    if wb in D['lien']:
        return D['lien'][wb]
    if wb in D['tat'] and len(wb) >= 3:
        return D['tat'][wb]
    return None
