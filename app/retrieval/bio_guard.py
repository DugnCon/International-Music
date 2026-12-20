import re
import unicodedata

BIO_CLAIM = {
    'noi_sinh': re.compile(r'(?<!\w)[Ss]inh(?!\s*(?:hoạt|viên|nhật|sống|động|lực|thái|nhai))\b[^.;]{0,30}?\b(?:tại|ở)\s+[A-ZĐÀ-Ỹ]|quê (?:ở|quán|gốc)|người gốc|gốc người'),
    'ngay_sinh': re.compile(r'(?i)(?<!\w)sinh (?:năm|ngày|vào)|\(\s*sinh\s|(?<!\w)sinh\s+\d|năm sinh'),
    'ngay_mat': re.compile(r'(?i)mất (?:năm|ngày|vào)|qua đời|từ trần|tạ thế'),
}
FIELD_OF = {'noi_sinh': ('noi_sinh', 'que_quan'), 'ngay_sinh': ('ngay_sinh',), 'ngay_mat': ('ngay_mat',)}
RE_SENT = re.compile(r'(?<=[.!?])\s+')
RE_OTHER = re.compile(r'(?i)(?<!\w)(?:mẹ|cha|bố|vợ|chồng|con (?:gái|trai)|anh trai|em (?:gái|trai)|chị gái|ông (?:nội|ngoại)|bà (?:nội|ngoại)|người con|gia đình có|kết hôn với|lập gia đình với)(?!\w)')
RE_NOT_BIRTH = re.compile(r'(?i)(?:nữ|học|thiếu|thí|phục|giáng|con|cháu|đã|hồi|chủng|tập|sơ|tân|hy|giáo)\s+$')
RE_NAME = re.compile(r'(?<![\w.])[A-ZĐÀ-Ỹ][\wÀ-ỹ]*(?:\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ]*)+')
PRONOUN = {'anh', 'chị', 'cô', 'ông', 'bà', 'cậu', 'nàng', 'họ', 'nhóm', 'ban'}
PLACE_ALIAS = {'ho chi minh': ('tp.hcm', 'tphcm', 'tp hcm', 'sai gon', 'thanh pho ho chi minh'), 'sai gon': ('tp.hcm', 'tphcm', 'ho chi minh'),
               'ha noi': ('thu do',), 'hue': ('thua thien',), 'thua thien': ('hue',)}
RE_YEAR = re.compile(r'(?<!\d)(1[89]\d\d|20\d\d)(?!\d)')


def _plain(s):
    s = unicodedata.normalize('NFD', str(s or '').replace('đ', 'd').replace('Đ', 'D'))
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn').lower()


def _place_words(v):
    out = []
    for w in re.split(r'\s*(?:[,;/()]|\s-\s|–)\s*', _plain(v)):
        w = re.sub(r'^(?:khu|thanh pho|tinh|huyen|xa|thi xa|quan|phuong|lang|thon)\s+', '', w.strip())
        if len(w) >= 3:
            out.append(w)
            out += [a for k, al in PLACE_ALIAS.items() if k in w for a in al]
    return out


def about_subject(prefix, names):
    plain_names = [_plain(n) for n in names if n]
    for m in RE_NAME.finditer(prefix):
        words = m.group(0).split()
        if words[0].lower() in PRONOUN:
            words = words[1:]
        cand = _plain(' '.join(words))
        if len(words) >= 2 and not any(cand in n or n in cand for n in plain_names):
            return False
    return True


def conflict(sentence, kind, profile):
    vals = [profile.get(f) for f in FIELD_OF[kind] if profile.get(f)]
    if not vals:
        return None
    s = _plain(sentence)
    if kind == 'noi_sinh':
        words = [w for v in vals for w in _place_words(v)]
        return None if any(w in s for w in words) else vals[0]
    years = {y for v in vals for y in RE_YEAR.findall(str(v))}
    said = set(RE_YEAR.findall(sentence))
    return vals[0] if years and said and not (said & years) else None


def _claim(sent, k, profile, names):
    if not any(profile.get(f) for f in FIELD_OF[k]):
        return False
    for m in BIO_CLAIM[k].finditer(sent):
        pre = sent[:m.start()]
        if RE_NOT_BIRTH.search(pre) or RE_OTHER.search(pre) or not about_subject(pre, names):
            continue
        return True
    return False


def clean_passage(text, profile, names=()):
    names = list(names) + [profile.get(f) for f in ('ten_khai_sinh', 'nghe_danh') if isinstance(profile.get(f), str)]
    keep, found = [], []
    for sent in RE_SENT.split(text or ''):
        claims = [k for k in BIO_CLAIM if _claim(sent, k, profile, names)]
        if not claims:
            keep.append(sent)
            continue
        for k in claims:
            v = conflict(sent, k, profile)
            if v:
                found.append({'truong': k, 'cau': sent.strip(), 'ho_so': v})
    return ' '.join(keep).strip(), found
