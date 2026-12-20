import re
from app import domain as DOM

from app.core import dialogue as DLG

D = DLG.D
RE_WH_WORD = re.compile(r'(?i)(?<!\w)(?:bao nhiêu|mấy|gì|nào|đâu|ai|không|chưa|ra sao|thế nào)(?!\w)')
RE_YEAR = re.compile(r'(?<!\d)(?:1[89]|20)\d\d(?!\d)')


def M():
    from app.core import pipeline
    return pipeline


def years(vs):
    ns = sorted({int(y) for v in (vs if isinstance(vs, (list, tuple, set)) else [vs]) for y in RE_YEAR.findall(str(v or ''))})
    return ', '.join(str(n) for n in ns)


def full_name(i):
    return M().name_of(i)


class Mentions:

    def __init__(self, primary=None):
        self.primary, self.done = primary, set()

    def __call__(self, i, punctuation=False):
        if i == self.primary and i in self.done:
            a = M()._address(i)
            return a[:1].upper() + a[1:] if punctuation else a
        self.done.add(i)
        return full_name(i)


def end(c):
    c = (c or '').strip()
    if not c:
        return c
    c = c[0].upper() + c[1:]
    return c if c[-1] in '.!?:' else c + '.'


def list_block(lead, items):
    items = [re.sub(r'[.\s]+$', '', x.strip().lstrip('•').strip()) for x in items if x and x.strip()]
    lead = re.sub(r'[\s.:]+$', '', (lead or '').strip())
    if not items:
        return end(lead)
    return end(lead)[:-1] + ':\n' + '\n'.join('• ' + x for x in items)


def attribute(i, f, v):
    return end(M().field_sentence(i, f, v))


def profile(i, gt):
    return M().profile_sentences(i, gt)


def edge(a, r, b):
    c, v = M().edge_sentence(a, r, b)
    return end(f'{c} {v}')


def none(phrase, i=None):
    form, _, phrase = (phrase or '').rpartition('|') if '|' in (phrase or '') else ('danh_tu', '', phrase or '')
    phrase = re.sub(r'[\s?.,]+$', '', phrase.strip())
    if RE_WH_WORD.search(phrase):
        form = 'dong_tu'
    if i:
        for name_ in {full_name(i), DLG.orig(D['node'][i]['name']) if i in D['node'] else ''}:
            if name_:
                phrase = re.sub(r'(?i)(?<!\w)' + re.escape(name_) + r'(?!\w)', ' ', phrase)
        phrase = re.sub(r'^\s*(?:là|có|thì)\s+', '', re.sub(r'\s+', ' ', phrase).strip())
    if not phrase or RE_WH_WORD.fullmatch(phrase.strip()) or len(re.findall(r'\w+', phrase)) < 2 and RE_WH_WORD.search(phrase):
        return 'Mình chưa có thông tin để trả lời câu này' + (f' về {full_name(i)}' if i else '') + '.'
    if form == 'dong_tu' and phrase:
        return f'Mình chưa biết {full_name(i) + " " if i else ""}{phrase}.'
    return f'Phần {phrase}' + (f' của {full_name(i)}' if i else '') + ' mình chưa có thông tin.'


def pair_none(a, b, phrase):
    return f'Mình chưa thấy ghi nhận {full_name(a)} {phrase} {full_name(b)}.'


def count(i, n, phrase):
    return end(f'{full_name(i)} {phrase} {n}')


def paths(ps):
    return M().path_lines(ps[:2])


def join_words(ws):
    ws = [w for w in ws if w]
    return ws[0] if len(ws) == 1 else ', '.join(ws[:-1]) + ' và ' + ws[-1] if ws else ''


def join_names(ids):
    ns = [full_name(i) for i in ids]
    return ns[0] if len(ns) == 1 else ', '.join(ns[:-1]) + ' và ' + ns[-1]


def _flat(v):
    if isinstance(v, (list, tuple, set)):
        return ', '.join(dict.fromkeys(str(x).strip() for x in v if str(x).strip()))
    return str(v).strip() if v is not None else ''


def edge_detail(name, song=None, year=None):
    out = name
    song, year = _flat(song), _flat(year)
    if song:
        out += f' – {song}'
    if year:
        out += f' ({year})'
    return out


def capped(items, total=None, unit='người', cap=15):
    items = list(dict.fromkeys(items))
    total = max(total or len(items), len(items))
    shown = items[:cap]
    if total > len(shown):
        shown.append(f'… và {total - len(shown)} {unit} khác')
    return shown


def tiered_set_block(members, rows, verb_phrase, anchor_verb_of, direct, same_group=False, unit='người'):
    n = len(members)
    out = []
    by_k = {}
    for r in rows:
        by_k.setdefault(len(r['cho']), []).append(r)
    top = by_k.get(n, [])
    if top:
        out.append(list_block(f'Những {unit} {verb_phrase} cả {join_names(members)} ({len(top)})', capped([full_name(r['x']) for r in top], len(top), unit)))
    else:
        out.append(f'Mình chưa thấy ghi nhận ai {verb_phrase} cả {join_names(members)}.')
    for k in range(n - 1, 1, -1):
        groups = {}
        for r in by_k.get(k, []):
            groups.setdefault(tuple(m for m in members if m in r['cho']), []).append(r)
        for sub, rs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            out.append(list_block(f'{unit.capitalize()} {verb_phrase} {join_names(list(sub))} ({len(rs)})', capped([full_name(r['x']) for r in rs], len(rs), unit, 10)))
    singles = by_k.get(1, [])
    if singles:
        parts = []
        for a in members:
            rs = [r for r in singles if a in r['cho']]
            if not rs:
                continue
            items = []
            for r in rs:
                det = [d for d in r['chi_tiet'].get(a) or [] if d[0] or d[1]] or [(None, None)]
                items.append(edge_detail(full_name(r['x']), det[0][0], det[0][1]))
            parts.append(list_block(f'Chỉ {anchor_verb_of(a)} riêng {full_name(a)} ({len(rs)})', capped(items, len(rs), unit, 10)))
        if parts:
            out.append('Còn riêng từng người:\n\n' + '\n\n'.join(parts))
    if direct:
        out.append(list_block('Giữa các thành viên trong nhóm' if same_group else f'Giữa {join_names(members)} với nhau', direct))
    return '\n\n'.join(out)


def per_anchor_block(members, rows, verb_of, none_verb, header=True):
    out = []
    for a in members:
        items = []
        for r in rows:
            if a not in r['cho']:
                continue
            det = [d for d in r['chi_tiet'].get(a) or [] if d[0] or d[1]] or [(None, None)]
            for song, year in det[:2]:
                items.append(edge_detail(full_name(r['x']), song, year))
        items = list(dict.fromkeys(items))
        if items:
            out.append(list_block(f'{full_name(a)} {verb_of(a)} {len({r["x"] for r in rows if a in r["cho"]})} người' if len(items) > 1 else f'{full_name(a)} {verb_of(a)}', items[:15]))
        else:
            out.append(f'Mình chưa thấy ghi nhận ai {none_verb} {full_name(a)}.')
    return ('Còn riêng từng người như sau.\n\n' if header else '') + '\n\n'.join(out)


def set_block(members, shared, by_pair, direct, verb_phrase):
    name_member = join_names(members)
    out = []
    if shared:
        out.append(list_block(f'Những người {verb_phrase} cả {name_member}', [full_name(c) + (f' ({years(ns)})' if ns else '') for c, ns in shared]))
    else:
        out.append(f'Mình chưa thấy ghi nhận ai {verb_phrase} cả {name_member}.')
    if by_pair:
        out.append(list_block('Theo từng cặp', [f'{full_name(x)} và {full_name(y)}: ' + ', '.join(full_name(c) for c in cs[:8]) for (x, y), cs in by_pair]))
    if direct:
        out.append(list_block('Giữa chính các thành viên', direct))
    return '\n\n'.join(out)


def related_field(i, rel_orig):
    yn = DLG.TT_YN.get(rel_orig)
    tt = (D.get('TT') or {}).get(i) or {}
    if not yn:
        return ''
    for f in yn[1]:
        if tt.get(f):
            label = M().LABEL_ATTR.get(f) or DLG.NAME_FIELD.get(f, f.replace('_', ' '))
            return f'Mình chỉ biết {label} của {M()._address(i)} là {str(tt[f]).strip(" .")}.'
    return ''


def split_top(text):
    out, buf, depth, k = [], '', 0, 0
    while k < len(text):
        ch = text[k]
        depth += ch in '([«“'
        depth -= ch in ')]»”' and depth > 0
        if depth == 0 and ch in ',;' and k + 1 < len(text) and text[k + 1] == ' ':
            out.append(buf.strip())
            buf = ''
            k += 2
            continue
        buf += ch
        k += 1
    out.append(buf.strip())
    return [x for x in out if x]


HEAD_NOUNS = ('dòng nhạc', 'thể loại', 'nhóm nhạc', 'ban nhạc', 'nhóm', 'hãng đĩa', 'hãng thu âm', 'hãng', 'công ty', 'thành viên',
              'bài hát', 'ca khúc', 'bài', 'album', 'nghệ sĩ', 'người', 'nhạc cụ', 'giải thưởng', 'giải', 'nghề')


def _bullets_after(lines, k):
    out = []
    for x in lines[k + 1:]:
        x = x.strip()
        if not x:
            if out:
                break
            continue
        if not x.startswith('•'):
            break
        out.append(re.sub(r'[.;,\s]+$', '', x.lstrip('• ').strip()))
    return out


def _list_heading(s, items):
    """Dòng đứng ngay trên danh sách '•' thành tiêu đề của danh sách đó. Khi mô hình gói danh sách vào một câu nêu MỘT (hoặc vài) mục
    («Nirvana thuộc dòng nhạc alternative rock.» rồi • alternative rock • grunge), tiêu đề không được mang tên mục: bỏ các mục ở cuối câu
    và đặt số mục trước danh từ chỉ loại («Nirvana thuộc 2 dòng nhạc»). Một luật cho mọi danh sách, không theo quan hệ."""
    if len(items) < 2:
        return s
    body = re.sub(r'[\s.:;,]+$', '', s)
    keys = sorted({DLG.strip_accents(x.lower()) for x in items if x}, key=len, reverse=True)
    cut = False
    while True:
        bare = body.rstrip(' »"”')
        low = DLG.strip_accents(bare.lower())
        hit = next((x for x in keys if low.endswith(x) and (len(low) == len(x) or not low[-len(x) - 1].isalnum())), None)
        if not hit:
            break
        body = re.sub(r'(?:\s*,|\s+(?:và|and))?\s*$', '', bare[:-len(hit)].rstrip(' «"“')).rstrip()
        cut = True
    if not cut or len(body.split()) < 2:
        return s
    low = body.lower()
    noun = next((n_ for n_ in sorted(HEAD_NOUNS, key=len, reverse=True) if low.endswith(' ' + n_)), None)
    if noun:
        body = body[:-len(noun)].rstrip() + f' {len(items)} {noun}'
    return body


def finalize(t):
    text_line = [d.rstrip() for d in (t or '').splitlines()]
    out = []
    for k, d in enumerate(text_line):
        s = d.strip()
        if not s:
            out.append('')
            continue
        if s.startswith('•'):
            out.append('• ' + re.sub(r'[.;,\s]+$', '', s.lstrip('• ').strip()))
            continue
        s = s[0].upper() + s[1:]
        m = re.match(r'^(.{3,120}?):\s+(.+?)[.]?$', s)
        if m and not s.endswith(':'):
            item = split_top(m.group(2))
            if len(item) >= 2 and not re.search(r'[.!?]\s', m.group(2)) and not any(':' in x for x in item) and all(len(x.split()) <= 10 and DLG.strip_accents(x.split()[0].lower()) not in ('co', 'khong', 'dung', 'chua') for x in item):
                out.append(m.group(1) + ':')
                out += ['• ' + x for x in item]
                continue
        after = next((x.strip() for x in text_line[k + 1:] if x.strip()), '')
        if after.startswith('•'):
            if DOM.INTL:
                s = _list_heading(s, _bullets_after(text_line, k))
            s = re.sub(r'[\s.:;,]+$', '', s) + ':'
        elif s[-1] not in '.!?:»)"':
            s += '.'
        out.append(s)
    return _polish(re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip())


def row_sentence(d):
    p = [x.strip() for x in (d or '').split(' | ')]
    if len(p) < 3 or not p[0]:
        return d
    c = f'{p[0]} {p[1]} {p[2]}'.strip() + (f' ({", ".join(x for x in p[3:] if x)})' if any(p[3:]) else '')
    return end(re.sub(r'\s+', ' ', c))


def clip(t, n):
    t = str(t or '')
    if len(t) <= n:
        return t
    c = t[:n].rsplit(' ', 1)[0].rstrip(' ,;:–-')
    while abbrev(c) and ' ' in c:
        c = c.rsplit(' ', 1)[0].rstrip(' ,;:–-')
    return c + '…'


def clip_items(t, n):
    t = str(t or '')
    if len(t) <= n:
        return t
    lines = t.split('\n')
    if len(lines) > 1:
        keep, size = [], 0
        for ln in lines:
            if size + len(ln) + 1 > n and keep:
                break
            keep.append(ln)
            size += len(ln) + 1
        rest = sum(1 for ln in lines[len(keep):] if ln.strip().startswith('•'))
        return '\n'.join(keep) + (f'\n• … và {rest} mục khác' if rest else '')
    head = t[:n]
    cut = max(head.rfind(sep) for sep in ('; ', ', ', '. ', ' – ', ')'))
    return (head[:cut + 1] if cut > n // 2 else clip(t, n)).rstrip(' ,;') + ' …'


RE_NEW = re.compile(r'(?i)(?:^|(?<=[.!?\n]))\s*(?:Nếu bạn (?:biết|nhớ)[^.!?\n]*[.!?]|Bạn nhớ tên bài nào không\?\s*Mình kiểm theo tên bài nhé\.)')


def _polish(t):
    t = re.sub(r'\s*\(theo trang [^()]*\)', '', t)
    t = re.sub(r';\s*phát hành năm ((?:1[89]|20)\d\d)(?=\s*[»)])', r', \1', t)
    for m in list(re.finditer(r'(?m)^[^\n]*?Phần ([^.\n]{2,60}?) (?:của [^.\n]+ )?mình chưa có thông tin\.?[ \t]*$', t)):
        word = [w for w in re.findall(r'\w+', m.group(1).lower()) if len(w) > 1][-2:]
        before = t[:m.start()].lower()
        if len(word) == 2 and any(' '.join(word) in d and d.rstrip().endswith(':') for d in before.splitlines()):
            t = t[:m.start()] + t[m.end():]
    t = re.sub(r'(?m)(?<=\))[ \t]+(?=[A-ZĐÀ-Ỹ])(?![^\n]*:\s*$)', ', ', t)
    t = re.sub(r'(?m)^(anh|chị|ông|bà|cô|em) ', lambda m: m.group(1).capitalize() + ' ', t)
    t = re.sub(r'\s*\(\s*\)', '', t)
    new = list(RE_NEW.finditer(t))
    for m in new[:-1][::-1]:
        t = t[:m.start()] + t[m.end():]
    return t


def prose_only(t):
    text_line = [d.strip() for d in (t or '').splitlines() if d.strip()]
    retain = []
    for k, d in enumerate(text_line):
        if d.startswith('•') or d.endswith(':') or (k + 1 < len(text_line) and text_line[k + 1].startswith('•')):
            break
        retain.append(d)
    sentence = sentences(' '.join(retain).strip())
    return ' '.join(sentence[:NUM_SENTENCE_OPENING]).strip()


_ABBREV = set()


# viết tắt cố định (tiếng Anh) – không phụ thuộc thời điểm nạp nút: «Dr. Dre lập Death Row …» không bị cắt câu sau «Dr.»
_ABBREV_FIXED = {'Dr', 'Mr', 'Mrs', 'Ms', 'St', 'Jr', 'Sr', 'Mt', 'Vol', 'No', 'feat', 'ft', 'vs', 'Co', 'Inc', 'Ltd'}


def abbrev(c):
    m0 = re.search(r'(?<![\w.])([^\W\d_]{1,4})\.$', c or '')
    if DOM.INTL and m0 and m0.group(1) in _ABBREV_FIXED:
        return True
    if not _ABBREV and D.get('node'):
        for n in D.get('node', {}).values():
            for w in re.findall(r'(?<![\w.])([^\W\d_]{1,4})\.\s', (n.get('name') or '') + ' '):
                _ABBREV.add(w)
        _ABBREV.add('')
    m = re.search(r'(?<![\w.])([^\W\d_]{1,4})\.$', c or '')
    return bool(m and m.group(1) in _ABBREV)


def sentences(t):
    out = []
    for c in re.split(r'(?<=[.!?])\s+', t or ''):
        if out and abbrev(out[-1]):
            out[-1] += ' ' + c
        elif c:
            out.append(c)
    return out


def merge_rows(table):
    team, order = {}, []
    for d in table or []:
        p = [x.strip() for x in (d or '').split(' | ')]
        if len(p) < 3 or not p[0]:
            order.append(('dong', d))
            continue
        k = (p[0], p[1])
        if k not in team:
            team[k] = []
            order.append(('nhom', k))
        ct = ', '.join(x for x in p[3:] if x)
        team[k].append(p[2] + (f' ({ct})' if ct else ''))
    out = []
    for style, v in order:
        if style == 'dong':
            out.append(v)
        elif len(team[v]) == 1:
            out.append(' | '.join([v[0], v[1], team[v][0]]))
        else:
            out.append(' | '.join([v[0], v[1], join_words(list(dict.fromkeys(team[v])))]))
    return out


NUM_SENTENCE_OPENING = 3


# Khối danh sách giới thiệu của đồ thị quốc tế, dựng từ danh mục quan hệ (relation_catalog): (khoá, phía của X, tiêu đề, số mục tối đa).
# phía 'nguon' = X là đầu nguồn của cạnh (X → Y), 'dich' = X là đầu đích (Y → X). Chỉ dùng khoá có một bước cạnh, không bị ẩn và có cạnh trên
# đồ thị đang nạp; {n} = tổng số mục (nhiều hơn số mục hiện thì ghi «tiêu biểu»). Thứ tự = thứ tự hiện trong câu trả lời.
INTRO_INTL = [
    ('thanh_vien', 'dich', 'Thành viên ({n})', 12),
    ('thanh_vien', 'nguon', 'Nhóm nhạc', 6),
    ('tach_nhom_solo', 'nguon', 'Đi solo sau khi rời', 4),
    ('tach_nhom_solo', 'dich', 'Thành viên tách ra hát solo ({n})', 8),
    ('cong_ty', 'nguon', 'Hãng đĩa ({n})', 6),
    ('lap_hang', 'nguon', 'Hãng đĩa đã thành lập', 4),
    ('tranh_chap_hang', 'nguon', 'Từng tranh chấp với hãng đĩa', 4),
    ('truyen_cam_hung', 'nguon', 'Chịu ảnh hưởng từ ({n} nghệ sĩ)', 6),
    ('truyen_cam_hung', 'dich', 'Truyền cảm hứng cho ({n} nghệ sĩ)', 6),
    ('san_xuat', 'nguon', 'Sản xuất cho ({n})', 6),
    ('san_xuat', 'dich', 'Được sản xuất bởi ({n})', 6),
    ('viet_cho', 'nguon', 'Viết bài cho ({n})', 6),
    ('viet_cho', 'dich', 'Được viết bài bởi ({n})', 6),
    ('dong_nhac', 'nguon', 'Thể loại', 6),
]
# Năm trên cạnh theo NGHĨA của loại cạnh: THANH_VIEN chỉ có năm vào (tu_nam) / năm rời (den_nam) – không lấy 'nam' chung; TACH_NHOM_SOLO
# ghi năm RỜI nhóm (den_nam / nam_roi / nam) – không bao giờ là năm vào; cạnh khác: năm sự kiện (tu_nam / nam / year).
INTRO_INTL_YEAR = ("CASE type(e) WHEN 'THANH_VIEN' THEN coalesce(e.tu_nam, e.tu) WHEN 'TACH_NHOM_SOLO' THEN null "
                   "ELSE coalesce(e.tu_nam, e.nam, e.year, e.tu) END AS tu, "
                   "CASE type(e) WHEN 'TACH_NHOM_SOLO' THEN coalesce(e.den_nam, e.nam_roi, e.nam, e.year) ELSE coalesce(e.den_nam, e.den) END AS den")


def _span(tu, den, ranged=False):
    """Năm của một mục. ranged (quan hệ có khoảng: thành viên): «1962–1970», «từ 1962», «đến 1991»; khác: các năm ghi trên cạnh."""
    a, b = years(tu), years(den)
    if not ranged:
        return years(list(tu) + list(den))
    if a and b:
        return f'{a.split(", ")[0]}–{b.split(", ")[-1]}' if a != b else a
    return f'từ {a}' if a else f'đến {b}' if b else ''


def _intro_lists_intl(i):
    """Khối quan hệ cho câu «X là ai» trên đồ thị quốc tế (khối VN chỉ có bài hát / song ca / giải / cuộc thi, đồ thị này không có)."""
    from app.nlu import relation_catalog as RC
    have = set(D.get('edge_src_types') or ())
    tt = (D.get('TT') or {}).get(i) or {}
    out = []
    if tt.get('nam_hoat_dong') or tt.get('thanh_lap'):
        out.append(end('Năm hoạt động: ' + str(tt.get('nam_hoat_dong') or tt.get('thanh_lap'))))
    for k, side, title, cap in INTRO_INTL:
        e = RC.CATALOG.get(k)
        if not e or k in RC.KHOA_AN:
            continue
        rels = [p[0][0] for p in e['duong'] if len(p) == 1 and p[0][1] == '>' and (not have or p[0][0] in have)]
        if not rels:
            continue
        pat = '(x)-[e]->(y)' if side == 'nguon' else '(y)-[e]->(x)'
        rows = D['q'](f"MATCH (x:Entity {{node_id:$i}}) MATCH {pat} WHERE type(e) IN $rels AND y.type IN $types "
                      f"RETURN y.node_id AS y, type(e) AS t, {INTRO_INTL_YEAR}, coalesce(y.pagerank, 0) AS pr ORDER BY pr DESC",
                      i=i, rels=rels, types=sorted(e['dich'] if side == 'nguon' else e['nguon'])) or []
        by = {}
        for r in rows:   # một mục mỗi nút (nhiều cạnh cùng cặp: gộp năm, giữ loại cạnh)
            b = by.setdefault(r['y'], {'y': r['y'], 'ts': set(), 'tu': [], 'den': []})
            b['ts'].add(r['t'])
            b['tu'] += [r['tu']] if r['tu'] is not None else []
            b['den'] += [r['den']] if r['den'] is not None else []
            if r['t'] == 'THANH_VIEN':
                b.setdefault('tu_tv', []).extend([r['tu']] if r['tu'] is not None else [])
                b.setdefault('den_tv', []).extend([r['den']] if r['den'] is not None else [])
        rows = list(by.values())
        if k == 'thanh_vien':   # thành viên = THANH_VIEN; người chỉ có TACH_NHOM_SOLO đã nêu ở khối tách nhóm (không đếm hai lần)
            rows = [r for r in rows if 'THANH_VIEN' in r['ts']]
            for r in rows:   # năm của khối thành viên chỉ từ cạnh THANH_VIEN (năm rời để solo nêu ở khối «Đi solo …»)
                r['tu'], r['den'] = r.get('tu_tv', []), r.get('den_tv', [])
        if not rows:
            continue
        rg_ = k == 'thanh_vien'
        items = [full_name(r['y']) + (f' ({_span(r["tu"], r["den"], rg_)})' if _span(r['tu'], r['den'], rg_) else '') for r in rows[:cap]]
        out.append(list_block(title.format(n=len(rows)) + (' – tiêu biểu' if len(rows) > cap else ''), items))
    return out


def intro_lists(i):
    q = D['q']
    name_val = full_name(i)
    out = []
    if DOM.INTL:
        out += _intro_lists_intl(i)
    track = q("MATCH (x:Entity {node_id:$i})-[e:TRINH_BAY|SANG_TAC_BAI]->(s:Entity) WHERE s.type IN ['BAI_HAT', 'ALBUM'] "
            "RETURN s.node_id AS s, collect(DISTINCT type(e)) AS ts, [v IN collect(coalesce(e.nam_phat_hanh, e.nam, e.nam_phat_hanh_bai)) WHERE v IS NOT NULL] AS nam, coalesce(s.pagerank, 0) AS pr ORDER BY pr DESC LIMIT 5", i=i) or []
    if track:
        role = {'TRINH_BAY': 'trình bày', 'SANG_TAC_BAI': 'sáng tác'}
        out.append(list_block('Bài hát / album tiêu biểu', [full_name(r['s']) + (lambda ct: f' ({", ".join(ct)})' if ct else '')(
            ([join_words([role[t] for t in ('SANG_TAC_BAI', 'TRINH_BAY') if t in r['ts']])] if len(r['ts']) > 1 else []) + ([years(r['nam'])] if years(r['nam']) else [])) for r in track]))
    sing = q("MATCH (x:Entity {node_id:$i})-[e:SONG_CA|HOP_CA]-(y:Entity) WHERE y.type IN ['NGUOI', 'NHOM_NHAC'] "
            "RETURN y.node_id AS y, collect(DISTINCT e.bai)[0..2] AS bai, coalesce(y.pagerank, 0) AS pr ORDER BY pr DESC LIMIT 6", i=i) or []
    if sing:
        out.append(list_block('Hát cùng', [full_name(r['y']) + (f' («{clip([b for b in r["bai"] if b][0], 60)}»)' if any(r['bai']) else '') for r in sing]))
    award = q("MATCH (x:Entity {node_id:$i})-[e:DOAT_GIAI]->(g:Entity) RETURN g.node_id AS g, e.nam AS nam, e.lan_json AS lan, coalesce(g.pagerank, 0) AS pr ORDER BY pr DESC LIMIT 6", i=i) or []
    if award:
        def year_g(r):
            try:
                import json
                ns = [x.get('nam') for x in json.loads(r['lan'] or '[]') if isinstance(x, dict)]
            except Exception:
                ns = []
            return years(ns or r['nam'])
        out.append(list_block('Giải thưởng', [full_name(r['g']) + (f' ({year_g(r)})' if year_g(r) else '') for r in award]))
    ct = q("MATCH (x:Entity {node_id:$i})-[e:THAM_GIA_CUOC_THI]->(c:Entity) RETURN c.node_id AS c, collect(DISTINCT e.vai_tro) AS v, collect(e.mua) AS m", i=i) or []
    if ct:
        vt = M().ROLE_SUBJ
        out.append(list_block('Cuộc thi', [full_name(r['c']) + ' (' + ', '.join(dict.fromkeys(vt.get(v, (v or 'tham gia').replace('_', ' ')) for v in ([x for y in r['v'] for x in (y if isinstance(y, list) else [y])] if isinstance(r['v'], list) else [r['v']]) if v) or ['tham gia'])
                                         + (', mùa ' + ', '.join(sorted({str(x) for m in r['m'] for x in (m or [])}, key=lambda z: int(z) if z.isdigit() else 99)) if any(r['m']) else '') + ')' for r in ct[:6]]))
    return '\n\n'.join(out)
