import re

TYPE_NOUNS = ('giải thưởng', 'giải', 'album', 'liveshow', 'chương trình', 'cuộc thi', 'ca khúc', 'bài hát', 'bài', 'nhóm nhạc', 'nhóm', 'ban nhạc',
              'trung tâm', 'công ty', 'hãng đĩa', 'hãng', 'dòng nhạc', 'nhạc')
RE_DUP_NOUN = re.compile(r'(?i)(?<!\w)(' + '|'.join(sorted((re.escape(n) for n in TYPE_NOUNS), key=len, reverse=True)) + r')\s+(?=\1(?!\w))')
RE_VOCATIVE_OPEN = re.compile(r'^(\W*)[A-ZĐÀ-Ỹ][\wÀ-ỹ.\-]*(?:\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ.\-]*)*\s+(?:ơi|à)\s*[,!]\s*')
DATE_FIELDS = ('phat_hanh', 'ngay_sinh', 'ngay_mat', 'nam_hoat_dong')
RE_TIME_ASK = re.compile(r'(?i)(?<!\w)(?:năm nào|năm bao nhiêu|khi nào|bao giờ|lúc nào|ngày nào|thời gian nào|năm mấy)(?!\w)')
ROLE_VERB = {('dong_nhac', 'NHAC_SI'): 'sáng tác theo', ('dong_nhac', None): 'thuộc'}


def with_noun(noun, name):
    n = (name or '').strip()
    return n if n.lower().startswith(noun.lower() + ' ') or n.lower() == noun.lower() else f'{noun} {n}'


def dedupe_type_noun(text):
    return RE_DUP_NOUN.sub('', text or '')


def drop_vocative(text):
    t = text or ''
    m = RE_VOCATIVE_OPEN.match(t)
    if not m:
        return t
    rest = t[m.end():]
    return m.group(1) + rest[:1].upper() + rest[1:]


def role_of(i, D):
    subs = set((D['node'].get(i) or {}).get('subtypes') or [])
    if 'NHAC_SI' in subs and not ({'CA_SI', 'RAPPER'} & subs):
        return 'NHAC_SI'
    return None


def verb(rel, subject, D):
    return ROLE_VERB.get((rel, role_of(subject, D))) or ROLE_VERB.get((rel, None))


RE_FILLER_SENT = re.compile(r'(?m)(?:(?<=[.!?])\s+|^)(?:Đó là (?:thông tin|tất cả|những gì)[^.!?\n]{0,40}[.!?]?(?=\s|$)|(?:Đó là|Người được hỏi là)\s+[A-ZĐÀ-Ỹ][^.!?\n]{0,40}[.!?]?(?=\s|$))|(?:(?<=[.!?])\s+|^)[A-ZĐÀ-Ỹ][^.!?\n]{0,40}\s+là người được hỏi[.!?]?')
RE_FILLER_TAIL = re.compile(r',\s*(?:(?:đó là|tức là)\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ.\-]*(?:\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ.\-]*)*|[A-ZĐÀ-Ỹ][\wÀ-ỹ.\-]*(?:\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ.\-]*)*\s+là người được hỏi)\s*(?=[.!?])')


def drop_filler(text):
    t = RE_FILLER_TAIL.sub('', text or '')
    t = RE_FILLER_SENT.sub('', t)
    return re.sub(r'[ \t]{2,}', ' ', t).strip()


RE_IDENTITY = re.compile(r'(?m)(?:^|(?<=[.!?] ))([ \t]*)([^\s•\-.!?\n][^.!?\n]{0,79}?)\s+là\s+([^.!?\n]{1,80}?)\s*[.!?][ \t]*')
RE_PRONOUN_SUBJ = re.compile(r'(?i)^(?:anh|chị|cô|ông|bà|em|bạn|cậu|nhóm|họ)(?:\s+(?:ấy|ta|này))?$')


def drop_identity(text, names=()):
    """Bỏ câu đồng nhất vô nghĩa «X là X.» (hoặc «<đại từ> là <tên đang nói tới>.»): chung cho mọi nguồn câu."""
    keys = {re.sub(r'\s+', ' ', n).strip().lower() for n in names if n}

    def norm(x):
        return re.sub(r'\s+', ' ', re.sub(r'[«»"\'*]', '', x)).strip().lower()

    def cut(m):
        a, b = norm(m.group(2)), norm(m.group(3))
        return m.group(1) if a == b or (b in keys and RE_PRONOUN_SUBJ.match(a)) else m.group(0)
    out = RE_IDENTITY.sub(cut, text or '')
    return re.sub(r'(?m)[ \t]+$', '', out) if out != (text or '') else out


def finalize(text):
    return drop_filler(dedupe_type_noun(drop_vocative(drop_identity(text))))


RE_HAS_TIME = re.compile(r'(?<!\d)(?:19|20)\d\d(?!\d)|tháng \d')


def value_only(text, question):
    if not RE_TIME_ASK.search(question or '') or not text:
        return text
    parts = [p.strip() for p in re.split(r'(?<=[.!?])\s+|\n+', text) if p.strip()]
    keep = [parts[0]] + [p for p in parts[1:] if not p.startswith('•') and RE_HAS_TIME.search(p)]
    keep = [re.sub(r'[:;,]\s*$', '.', p) for p in keep]
    return ' '.join(dict.fromkeys(keep))
