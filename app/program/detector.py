import re
from . import schema as SCHEMA
TYPE_LABEL = ('NGUOI', 'NHOM_NHAC', 'DONG_NHAC', 'CONG_TY', 'CUOC_THI', 'GIAI_THUONG')
WORD_CALL = {'rap': ['Hip hop'], 'hiphop': ['Hip hop'], 'hip-hop': ['Hip hop'], 'rnb': ['R&B'], 'r&b': ['R&B'], 'trữ tình': ['Nhạc trữ tình'], 'tiền chiến': ['Nhạc tiền chiến'], 'nhạc cách mạng': ['Nhạc đỏ'], 'điện tử': ['Nhạc điện tử'], 'nhạc rock': ['Rock'], 'nhạc pop': ['Pop'], 'nhạc trịnh': ['Tình khúc 1954–1975'], 'thiếu nhi': ['Nhạc thiếu nhi'], 'dân gian': ['Dân ca']}
NO_LABEL = {'ca', 'nhóm', 'ban', 'thể', 'dòng', 'có', 'những', 'ai', 'bao', 'kể', 'nhạc', 'người', 'mình', 'cho', 'so', 'còn', 'thế', 'vậy', 'các', 'top', 'liệt', 'đếm', 'tôi', 'em', 'anh', 'chị', 'bạn', 'nào', 'gì', 'là', 'và', 'với', 'hay', 'hát', 'nam', 'nữ', 'việt', 'vn'}
IDX = {}
NOUN_TYPE = '(?:nhóm nhạc|ban nhạc|nhóm|ban|band|thể loại|dòng nhạc|dòng|nhạc|ca sĩ|nhạc sĩ|nghệ sĩ|rapper|công ty|hãng đĩa|hãng|cuộc thi|giải thưởng|giải|nhom nhac|ban nhac|nhom|the loai|dong nhac|dong|ca si|nhac si|nghe si|cong ty|hang dia|hang|cuoc thi|giai thuong|giai)'

def _keyfn(s):
    return re.sub('\\s+', ' ', (s or '').lower().replace('–', '-')).strip()

def build():
    IDX.clear()
    for i, n in SCHEMA.LD['node'].items():
        if n['type'] not in TYPE_LABEL:
            continue
        if n['type'] == 'DONG_NHAC' and (not SCHEMA.neighbors(i, 'dong_nhac', '<')):
            continue
        for a in {SCHEMA.base_name(n['name'])} | {SCHEMA.base_name(x) for x in n['al'] or [] if x}:
            if len(a) < 2:
                continue
            for k in {_keyfn(a), SCHEMA.strip_accents(_keyfn(a))}:
                IDX.setdefault(k, []).append(i)
    name_ans = {SCHEMA.base_name(n['name']): i for i, n in SCHEMA.LD['node'].items() if n['type'] == 'DONG_NHAC'}
    for k, v in WORD_CALL.items():
        for g in v:
            if g in name_ans:
                for kk in {_keyfn(k), SCHEMA.strip_accents(_keyfn(k))}:
                    IDX.setdefault(kk, []).insert(0, name_ans[g])
RE_WORD = re.compile("[\\w&+\\-']+(?:\\.[\\w&+\\-']+)*", re.U)
HINT_TYPE = [(re.compile('(?i)(?:nhóm|ban|band|boyband|girlgroup)(?:\\s+nhạc)?\\s*$'), 'NHOM_NHAC'), (re.compile('(?i)(?:thể loại|dòng nhạc|dòng|nhạc|làm|chơi|hát)\\s*$'), 'DONG_NHAC'), (re.compile('(?i)(?:ca sĩ|nhạc sĩ|rapper|nghệ sĩ|người)\\s*$'), 'NGUOI')]

def label(qs):
    toks = [(m.group(0), m.start(), m.end()) for m in RE_WORD.finditer(qs)]
    done, out = ([False] * len(toks), [])
    for n in range(min(6, len(toks)), 0, -1):
        for s in range(0, len(toks) - n + 1):
            if any(done[s:s + n]):
                continue
            a, b = (toks[s][1], toks[s + n - 1][2])
            passage = qs[a:b]
            k = _keyfn(passage)
            accented = SCHEMA.strip_accents(k) != k
            cands = IDX.get(k) or ([] if accented else IDX.get(SCHEMA.strip_accents(k)))
            if not cands:
                continue
            if accented and (not IDX.get(k)):
                continue
            if n > 1 and (not toks[s][0][:1].isupper()) and (not any((SCHEMA.LD['node'][i]['type'] == 'DONG_NHAC' for i in cands))) and (re.match(NOUN_TYPE + '\\s', k) or re.match(NOUN_TYPE + '\\s', SCHEMA.strip_accents(k))):
                continue
            if re.fullmatch(NOUN_TYPE, k) or re.fullmatch(NOUN_TYPE, SCHEMA.strip_accents(k)):
                continue
            type_cand = {SCHEMA.LD['node'][i]['type'] for i in cands}
            if n == 1 and 'DONG_NHAC' in type_cand and (not toks[s][0][:1].isupper()):
                cands = [i for i in cands if SCHEMA.LD['node'][i]['type'] == 'DONG_NHAC']
                type_cand = {'DONG_NHAC'}
            if n == 1:
                w = toks[s][0]
                if w.lower() in NO_LABEL and (not (w[:1].isupper() and len(w) > 3 and (s > 0))):
                    continue
                if not (w[:1].isupper() or any((c.isdigit() for c in w)) or type_cand == {'DONG_NHAC'} or w.isupper()):
                    continue
            before = qs[max(0, a - 24):a]
            priority = next((t for p, t in HINT_TYPE if p.search(before) and t in type_cand), None)
            cands = sorted(set(cands), key=lambda i: (SCHEMA.LD['node'][i]['type'] != priority, -(SCHEMA.LD['node'][i]['pr'] or 0)))
            i = cands[0]
            out.append({'id': i, 'loai': SCHEMA.LD['node'][i]['type'], 'ten': SCHEMA.base_name(SCHEMA.LD['node'][i]['name']), 'doan': passage, 'vi_tri': a, 'ung_vien': cands[:4]})
            for j in range(s, s + n):
                done[j] = True
    return sorted(out, key=lambda x: x['vi_tri'])
