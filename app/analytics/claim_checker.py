import csv
import json
import os
import re
import unicodedata
import collections as C
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NUM = '\\d+(?:[.,]\\d+)*'
U_PERSON = '(?:người|nghệ sĩ|ca sĩ|nhạc sĩ|thành viên|học trò|thí sinh|nhóm nhạc|nhóm|ban nhạc|nhà sản xuất|tác phẩm|HLV|cụm)'
U_EDGE = '(?:cạnh|mối quan hệ|quan hệ|mối|liên kết|kết nối)'
REL_WORDS = '(?:sáng tác cho|song ca|thầy–trò/HLV–thí sinh|hợp tác|thành viên nhóm|người thân|trực thuộc)'
UPPER = 'A-ZÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ'

def strip_accents(s):
    s = unicodedata.normalize('NFD', (s or '').lower()).replace('đ', 'd')
    return re.sub('[̀-ͯ]', '', s)

def nfc(s):
    return unicodedata.normalize('NFC', s or '')

def _num(m):
    if re.fullmatch('\\d{1,3}(?:[.,]\\d{3})+', m):
        return re.sub('[.,]', '', m)
    return m.replace(',', '.')
_IDX = None

def _name_index():
    global _IDX
    if _IDX is None:
        s2n = C.defaultdict(set)
        vv = json.load(open(os.path.join(ROOT, 'app/data/sna.json')))['phien_ban']
        for r in csv.DictReader(open(os.path.join(ROOT, f'data/clean/{vv}/nodes_{vv}.csv'))):
            if r['type'] not in ('NGUOI', 'NHOM_NHAC'):
                continue
            for a in [r['name']] + (r.get('aliases') or '').split('|'):  # tệp nút quốc tế không có cột aliases
                b = nfc(re.sub('\\s*\\(.*?\\)\\s*$', '', a or '').strip())
                if not b or not b[:1].isupper() or re.search('\\s[-–—]\\s|[:/]', b) or (len(b.split()) > 6) or (len(b) < 2):
                    continue
                s2n[b].add(r['node_id'])
        surf = sorted(s2n, key=len, reverse=True)
        _IDX = (s2n, surf)
    return _IDX

def _name():
    return [s for s in _name_index()[1] if len(s.split()) >= 2]

def names_in(text, spans=False):
    s2n, surf = _name_index()
    t = nfc(text)
    out, used = ([], [])
    for n in surf:
        if n not in t:
            continue
        for m in re.finditer('(?<![\\w])' + re.escape(n) + '(?![\\w])', t):
            if any((a < m.end() and m.start() < b for a, b in used)):
                continue
            used.append((m.start(), m.end()))
            out.append((n, m.start(), m.end()))
    out.sort(key=lambda x: x[1])
    return out if spans else [n for n, _, _ in out]

def _nodes_in(facts_text):
    s2n, _ = _name_index()
    ids = set()
    for n in names_in(facts_text):
        ids |= s2n[n]
    return ids

def wrong_names(text, facts):
    s2n, _ = _name_index()
    ok_ids = _nodes_in(' \n '.join(facts))
    bad = []
    for n in names_in(re.sub('\\[[\\d,\\s\\]\\[]+\\]', ' ', text)):
        if not s2n[n] & ok_ids:
            bad.append(n)
    return sorted(set(bad))

def _mask(s, facts_text=None):
    blank = lambda m: ' ' * (m.end() - m.start())
    s = nfc(s)
    s = re.sub('\\[[\\d,\\s\\]\\[]+\\]', blank, s)
    s = re.sub('(?:và|còn lại)\\s+\\d+\\s+(?:mục|người|nghệ sĩ|ca sĩ|nhạc sĩ|học trò|thí sinh)[^.\\n\\d]{0,12}?khác', blank, s)
    s = re.sub('còn lại\\s+\\d+\\s+(?:người|nghệ sĩ|ca sĩ|nhạc sĩ|học trò|thí sinh)', blank, s)
    s = re.sub('(?:19|20)\\d{2}\\s*[–-]\\s*(?:19|20)\\d{2}|năm\\s+(?:19|20)\\d{2}|\\((?:19|20)\\d{2}\\)|thập niên\\s+\\d+|\\(?(?:mùa|season)\\s*\\d+\\)?', blank, s)
    for n, a, b in names_in(s, spans=True):
        if re.search('\\d', n):
            s = s[:a] + ' ' * (b - a) + s[b:]
    s = re.sub('\\b(?=\\w*[^\\W\\d_])(?=\\w*\\d)\\w+\\b', blank, s)
    if facts_text is not None:
        for m in re.finditer('[\\"“]([^\\"”]{2,80})[\\"”]', s):
            if m.group(1) in facts_text:
                s = s[:m.start()] + ' ' * (m.end() - m.start()) + s[m.end():]
    return s

def _previous_name(spans, pos, s, maxd=60):
    best = None
    for n, a, b in spans:
        if b <= pos and pos - b <= maxd and (not re.search('[.;\\n]', s[b:pos])):
            best = n
    return best

def _facts_index(facts):
    s2n, _ = _name_index()
    raw = nfc(' \n '.join(facts))
    t = _mask(raw)
    idx = {k: set() for k in ('all', 'nguoi', 'canh', 'cap', 'pct', 'buoc', 'gap', 'hang', 'cd')}
    for m in re.finditer(NUM, t):
        idx['all'].add(_num(m.group(0)))
    for m in re.finditer(f'({NUM})\\s*{U_PERSON}', t):
        idx['nguoi'].add(_num(m.group(1)))
    for m in re.finditer(f'\\(({NUM})(?:\\)|\\s|,)', t):
        idx['nguoi'].add(_num(m.group(1)))
    for m in re.finditer(f'(?:gồm|có|[Tt]ổng cộng[^\\d\\n]{{0,40}}?)\\s*({NUM})', t):
        idx['nguoi'].add(_num(m.group(1)))
    for m in re.finditer(f'({NUM})\\s*{U_EDGE}', t):
        idx['canh'].add(_num(m.group(1)))
    for m in re.finditer(f'{REL_WORDS}\\s+({NUM})', t):
        idx['canh'].add(_num(m.group(1)))
    for m in re.finditer(f'({NUM})\\s*cặp', t):
        idx['cap'].add(_num(m.group(1)))
    for m in re.finditer(f'({NUM})\\s*%', t):
        idx['pct'].add(_num(m.group(1)))
    for m in re.finditer(f'({NUM})\\s*bước', t):
        idx['buoc'].add(_num(m.group(1)))
    for m in re.finditer(f'gấp\\s*({NUM})', t):
        idx['gap'].add(_num(m.group(1)))
    for m in re.finditer('#(\\d+)', raw):
        idx['cd'].add(m.group(1))
    spans = names_in(raw, spans=True)
    attach = C.defaultdict(lambda: C.defaultdict(set))
    for m in re.finditer('(?:\\(#|hạng\\s+)(\\d+)', raw):
        idx['hang'].add(m.group(1))
        n = _previous_name(spans, m.start(), raw, 40)
        if n:
            for i in s2n[n]:
                attach[i]['hang'].add(m.group(1))
    for m in re.finditer(f'\\(({NUM})\\s*({U_PERSON}|{U_EDGE}|cặp)?', raw):
        n = _previous_name(spans, m.start(), raw, 3)
        if n:
            typ = 'canh' if m.group(2) and re.fullmatch(U_EDGE, m.group(2)) else 'cap' if m.group(2) == 'cặp' else 'nguoi'
            for i in s2n[n]:
                attach[i][typ].add(_num(m.group(1)))
    idx['gan'] = attach
    return idx

def wrong_numbers(text, facts):
    s2n, _ = _name_index()
    idx = _facts_index(facts)
    raw_facts = nfc(' \n '.join(facts))
    t = _mask(text, raw_facts)
    spans = names_in(t, spans=True)
    bad, used = ([], set())

    def assign_names(pos, typ):
        n = _previous_name(spans, pos, t)
        if not n:
            return None
        sets = [idx['gan'][i][typ] for i in s2n[n] if idx['gan'][i][typ]]
        return set().union(*sets) if sets else None
    for m in re.finditer('#(\\d+)', t):
        used.add(m.start(1))
        if re.search('(?:cộng đồng|cụm|Cộng đồng|Cụm)\\s*$', t[max(0, m.start() - 14):m.start()]):
            if m.group(1) not in idx['cd']:
                bad.append(m.group(0))
            continue
        g = assign_names(m.start(), 'hang')
        if g is not None and m.group(1) not in g or (g is None and m.group(1) not in idx['hang']):
            bad.append(m.group(0))
    for m in re.finditer('hạng\\s+(\\d+)', t):
        used.add(m.start(1))
        g = assign_names(m.start(), 'hang')
        if g is not None and m.group(1) not in g or (g is None and m.group(1) not in idx['hang']):
            bad.append(m.group(0))
    for kind, pat in (('cap', f'({NUM})\\s*cặp'), ('nguoi', f'({NUM})\\s*{U_PERSON}'), ('canh', f'({NUM})\\s*{U_EDGE}'), ('pct', f'({NUM})\\s*%'), ('buoc', f'({NUM})\\s*bước'), ('gap', f'gấp\\s*({NUM})')):
        for m in re.finditer(pat, t):
            if m.start(1) in used:
                continue
            used.add(m.start(1))
            x = _num(m.group(1))
            g = assign_names(m.start(1), kind) if kind in ('nguoi', 'canh', 'cap') else None
            if g is not None:
                if x not in g:
                    bad.append(m.group(0).strip())
            elif x not in idx[kind]:
                bad.append(m.group(0).strip())
    for m in re.finditer(NUM, t):
        if m.start() in used:
            continue
        x = _num(m.group(0))
        try:
            small = float(x) <= 10
        except ValueError:
            small = False
        if not small and x not in idx['all']:
            bad.append(m.group(0))
    return bad
BULLET = re.compile('^\\s*(?:[-•]|\\*(?!\\*)|\\d+[.)])\\s')

def is_bullet(line):
    return bool(BULLET.match(line))

def split_sentences(line):
    return [line] if is_bullet(line) else re.split('(?<=[.!?])\\s+(?=[\\*\\"“' + UPPER + '])', line)

def filter_items(text, facts, ham_error=None):
    ham_error = ham_error or (lambda p: wrong_numbers(p, facts) + wrong_names(p, facts))
    out, drop = ([], [])
    for line in text.split('\n'):
        keep = []
        for p in split_sentences(line):
            e = ham_error(p)
            if e:
                drop += e
            else:
                keep.append(p)
        if keep or not line.strip():
            out.append(' '.join(keep))
    return (re.sub('\\n{3,}', '\n\n', '\n'.join(out)).strip(), drop)
