import collections
import re
import unicodedata

from app.nlu import relation_catalog as CAT

RANK = [('quan_quan', r'quán quân|vô địch|giải nhất|chiến thắng|thắng cuộc|(?<!\w)thắng(?!\w)'), ('a_quan', r'á quân|giải nhì|về nhì'), ('hang_ba', r'hạng ba|giải ba|quý quân'),
        ('top', r'\btop\b|chung kết'), ('giai_phu', r'giải phụ|giải phụ')]
ROLE = [('giam_khao', r'giám khảo|ghế nóng'), ('hlv', r'huấn luyện viên|\bhlv\b|\bhuấn luyện\b'), ('co_van', r'cố vấn'), ('thi_sinh', r'thí sinh|dự thi|đi thi|tham gia thi|(?:từng|đã|có|được)\s+thi(?!\w)')]
RANK_TEXT = {'quan_quan': 'quán quân', 'a_quan': 'á quân', 'hang_ba': 'hạng ba', 'top': 'top', 'giai_phu': 'giải phụ'}
ROLE_TEXT = {'giam_khao': 'giám khảo', 'hlv': 'huấn luyện viên', 'co_van': 'cố vấn', 'thi_sinh': 'thí sinh'}
RELAX_ORDER = ['mua', 'nam', 'trang_thai', 'cuoc_thi']
# Ràng buộc năm dạng khoảng («sau năm 2000», «trước 1975», «từ 2010», «2015 trở đi»): cons['nam'] = năm mốc, cons['nam_so'] = phép so.
# Không có nam_so = đúng năm đó (như cũ). Khoảng năm không bị nới khi rỗng: «không có ai sau 2000» là câu trả lời đúng.
_YEAR = r'((?:19|20)\d\d)(?!\d)(?!\s*(?:bản|người|đô|usd|triệu|nghìn|ngàn|lượt|bài|album|ca khúc|USD|\$))'
# khoảng hai đầu: «từ (năm) A đến / tới (năm) B», «giữa A và B», «A–B»
_RE_YEAR_SPAN = re.compile(r'(?i)(?<!\w)(?:từ|giữa|between|from)\s+(?:năm\s+)?' + _YEAR + r'\s*(?:đến|tới|và|-|–|to|and)\s*(?:năm\s+)?' + _YEAR
                           + r'|(?<![\d\w])' + _YEAR + r'\s*[-–]\s*' + _YEAR)
# một đầu; «đến / tới / từ» dễ là số lượng («bán tới 2000 bản») nên năm theo sau không được là danh từ đơn vị (lookahead trong _YEAR)
_RE_YEAR_CMP = re.compile(r'(?i)(?<!\w)(sau|trước|kể từ|từ|đến|tới|after|before|since|until)\s+(?:(?:năm|nam|the|thập niên)\s+)?' + _YEAR
                          + r'|(?<!\d)' + _YEAR + r'\s+(trở (?:đi|về sau)|trở về trước|về sau)')
_YEAR_OP = {'sau': '>', 'after': '>', 'trước': '<', 'before': '<', 'từ': '>=', 'kể từ': '>=', 'since': '>=', 'đến': '<=', 'tới': '<=', 'until': '<=',
            'trở đi': '>=', 'trở về sau': '>=', 'về sau': '>=', 'trở về trước': '<='}
YEAR_OP_TEXT = {'>': 'sau năm', '<': 'trước năm', '>=': 'từ năm', '<=': 'đến năm'}


def year_bounds(text):
    """Mọi cận năm trong câu: [(phép so, năm, vị trí)]. Khoảng hai đầu cho hai cận (>=, <=); các cận một đầu còn lại lấy hết, không
    chỉ cận đầu tiên."""
    t = text or ''
    out, taken = [], []
    for m in _RE_YEAR_SPAN.finditer(t):
        a, b = [int(g) for g in m.groups() if g][:2]
        lo, hi = min(a, b), max(a, b)
        out += [('>=', lo, m.start()), ('<=', hi, m.start())]
        taken.append(m.span())
    for m in _RE_YEAR_CMP.finditer(t):
        if any(a_ <= m.start() < b_ for a_, b_ in taken):
            continue
        if m.group(2):
            out.append((_YEAR_OP[m.group(1).lower()], int(m.group(2)), m.start()))
        else:
            out.append((_YEAR_OP[m.group(4).lower()], int(m.group(3)), m.start()))
    return sorted(out, key=lambda b: b[2])


def year_range(text):
    """Cận đầu tiên (phép so, năm) – giữ cho chỗ gọi cũ; chỗ lọc dùng year_bounds để áp đủ mọi cận."""
    b = year_bounds(text)
    return (b[0][0], b[0][1]) if b else None


def bounds_ok(y, bounds):
    return all(year_ok(y, op, v) for op, v in bounds)


def bounds_text(bounds):
    return ' '.join(f'{YEAR_OP_TEXT.get(op, "năm")} {v}' for op, v in bounds)


def year_ok(y, op, v):
    return {'>': y > v, '<': y < v, '>=': y >= v, '<=': y <= v}.get(op, y == v)
_SEASON_YEAR = {}


def _q(cypher, **kw):
    from app.core import dialogue as DLG
    return DLG.D['q'](cypher, **kw) or []


def _plain(s):
    s = unicodedata.normalize('NFD', str(s or '').replace('đ', 'd').replace('Đ', 'D'))
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn').lower().strip()


def normalize_constraints(c):
    out = {}
    for k, v in (c or {}).items():
        if v in (None, '', [], {}):
            continue
        if k in ('nam', 'nam_sinh') and re.search(r'(?:19|20)\d\d', str(v)):
            out['nam'] = int(re.search(r'(?:19|20)\d\d', str(v)).group(0))
        elif k == 'mua' and re.search(r'\d+', str(v)):
            out['mua'] = re.search(r'\d+', str(v)).group(0)
        elif k in ('hang', 'thu_hang'):
            t = str(v).lower()
            code = next((c_ for c_, p in RANK if c_ == t or re.search(p, t)), None)
            if code:
                out['thu_hang'] = code
        elif k == 'vai_tro':
            t = str(v).lower()
            code = next((c_ for c_, p in ROLE if c_ == t or re.search(p, t)), None)
            if code:
                out['vai_tro'] = code
        elif k in ('cuoc_thi', 'trang_thai'):
            out[k] = v
        elif k == 'nam_so' and isinstance(v, (list, tuple)) and all(isinstance(b, (list, tuple)) and len(b) == 2 and b[0] in YEAR_OP_TEXT for b in v):
            out[k] = [tuple(b) for b in v]
    return out


def constraints_from_text(text):
    t = (text or '').lower()
    out = {}
    m = re.search(r'mùa\s*(?:thứ\s*)?(\d+)', t)
    if m:
        out['mua'] = m.group(1)
    from app import domain as DOM
    bnd = [(op, y) for op, y, _ in year_bounds(t)] if DOM.INTL else []
    m = re.search(r'(?<!\d)((?:19|20)\d\d)(?!\d)', t)
    if bnd:
        out['nam_so'], out['nam'] = bnd, bnd[0][1]
    elif m:
        out['nam'] = int(m.group(1))
    code = next((c for c, p in RANK if re.search(p, t)), None)
    if code:
        out['thu_hang'] = code
    code = next((c for c, p in ROLE if re.search(p, t)), None)
    if code:
        out['vai_tro'] = code
    return out


def _years(v):
    if v is None:
        return set()
    vals = v if isinstance(v, (list, tuple)) else [v]
    out = set()
    for x in vals:
        out |= {int(y) for y in re.findall(r'(?:19|20)\d\d', str(x))}
    return out


def _vals(v):
    if v is None:
        return set()
    vals = v if isinstance(v, (list, tuple)) else [v]
    return {_plain(x) for x in vals}


def season_years(contest_id):
    if contest_id in _SEASON_YEAR:
        return _SEASON_YEAR[contest_id]
    rows = _q("MATCH (p:Entity)-[e:THAM_GIA_CUOC_THI|DAT_GIAI_CUOC_THI]->(c:Entity {node_id: $c}) WHERE e.mua IS NOT NULL AND (e.nam_trong_cau IS NOT NULL OR e.nam IS NOT NULL) "
              "RETURN e.mua AS mua, coalesce(e.nam_trong_cau, e.nam) AS nam", c=contest_id)
    votes = collections.defaultdict(collections.Counter)
    for r in rows:
        ms = r['mua'] if isinstance(r['mua'], list) else [r['mua']]
        ys = _years(r['nam'])
        if len(ms) == 1 and len(ys) == 1:
            votes[str(ms[0])][next(iter(ys))] += 1
    _SEASON_YEAR[contest_id] = {m: c.most_common(1)[0][0] for m, c in votes.items()}
    return _SEASON_YEAR[contest_id]


def _match(props_list, cons, contest_id=None):
    if not cons:
        return True
    for k, v in cons.items():
        if k == 'nam_so':
            continue
        ok = False
        for p in props_list:
            p = p or {}
            if k == 'nam' and cons.get('nam_so'):
                ok = any(bounds_ok(y, cons['nam_so']) for y in set().union(*[_years(p.get(f)) for f in CAT.FILTER_PROPS['nam']]))
            elif k == 'nam':
                if v in set().union(*[_years(p.get(f)) for f in CAT.FILTER_PROPS['nam']]):
                    ok = True
                elif contest_id and p.get('mua') is not None:
                    sy = season_years(contest_id)
                    ok = any(sy.get(str(m)) == v for m in (p['mua'] if isinstance(p['mua'], list) else [p['mua']]))
            elif k == 'mua':
                ok = str(v) in {str(x) for x in (p.get('mua') if isinstance(p.get('mua'), list) else [p.get('mua')])}
                if not ok and contest_id and 'nam' not in cons:
                    y = season_years(contest_id).get(str(v))
                    ok = bool(y and y in _years(p.get('nam_trong_cau')))
            elif k in ('thu_hang', 'vai_tro'):
                ok = _plain(v) in _vals(p.get(k))
            elif k == 'cuoc_thi':
                ok = _plain(v) in _plain(p.get('cuoc_thi'))
            elif k == 'trang_thai':
                ok = _plain(v) in _vals(p.get('trang_thai'))
            if ok:
                break
        if not ok:
            return False
    return True


def fetch(key, anchor, unknown, answer_types=None, limit=400, chi_cao=False):
    out = {}
    for spec in CAT.queries(key, unknown, chi_cao):
        types = sorted(set(spec['targets']) & set(answer_types)) if answer_types else spec['targets']
        if not types:
            continue
        rel_cols = ', '.join(f'properties({r}) AS p_{r}, type({r}) AS t_{r}, startNode({r}).node_id AS s_{r}, endNode({r}).node_id AS e_{r}' for r in spec['rels'])
        mid_cols = ''.join(f', {m}.node_id AS id_{m}, {m}.name AS ten_{m}' for m in spec['mids'])
        rows = _q(spec['cypher'] + f' RETURN x.node_id AS x, x.name AS ten, x.type AS loai, coalesce(x.pagerank, 0) AS pr, x.tt_phat_hanh AS x_ph, {rel_cols}{mid_cols} LIMIT $lim',
                  a=anchor, types=types, lim=limit)
        for r in rows:
            item = out.setdefault(r['x'], {'id': r['x'], 'name': r['ten'], 'type': r['loai'], 'pr': r['pr'], 'via': [], 'props': []})
            item['props'].append({**{k: v for r_ in spec['rels'] for k, v in (r.get(f'p_{r_}') or {}).items()}, 'nam_nut': r.get('x_ph')})
            item['via'].append({'path': spec['path'], 'mid': [(r.get(f'id_{m}'), r.get(f'ten_{m}')) for m in spec['mids']],
                                'edges': [{'s': r.get(f's_{r_}'), 't': r.get(f'e_{r_}'), 'rel': r.get(f't_{r_}'), 'p': r.get(f'p_{r_}') or {}} for r_ in spec['rels']]})
    return list(out.values())


_NAME_IDX = {}


def _name_index():
    from app.core import dialogue as DLG
    if not _NAME_IDX:
        for i, n in DLG.D['node'].items():
            _NAME_IDX.setdefault(DLG.strip_accents(DLG.canon(n.get('name') or '')), []).append(i)
    return _NAME_IDX


def link_text(text, types, anchor):
    from app.core import dialogue as DLG
    name = re.sub(r'\s*\([^)]*\)', '', str(text)).strip(' .;')
    note = '; '.join(re.findall(r'\(([^)]*)\)', str(text)))
    ids = [i for i in _name_index().get(DLG.strip_accents(DLG.canon(name)), []) if DLG.D['node'][i].get('type') in types and i != anchor]
    if len(ids) > 1:
        near = {r['y'] for r in _q('MATCH (a:Entity {node_id: $a})--(y:Entity) WHERE y.node_id IN $ids RETURN DISTINCT y.node_id AS y', a=anchor, ids=ids)}
        ids = sorted(ids, key=lambda i: (i not in near, -(DLG.D['node'][i].get('pagerank') or 0)))
    if not ids and name:
        tok = set(DLG.strip_accents(DLG.canon(name)).split())
        nb = [r['y'] for r in _q('MATCH (a:Entity {node_id: $a})--(y:Entity) WHERE y.type IN $t RETURN DISTINCT y.node_id AS y', a=anchor, t=list(types))]
        hit = [i for i in nb if tok and (tok <= set(DLG.strip_accents(DLG.canon(DLG.D['node'][i]['name'])).split())
                                         or set(DLG.strip_accents(DLG.canon(DLG.D['node'][i]['name'])).split()) <= tok)]
        ids = hit if len(hit) == 1 else []
    return (ids[0] if ids else None), name, note


def profile_items(key, anchor, unknown, answer_types=None, cols=None):
    from app.core import dialogue as DLG
    from app import domain as DOM
    e = CAT.CATALOG.get(key) or {}
    tt = (DLG.D.get('TT') or {}).get(anchor) or {}
    # đồ thị quốc tế: giới tính của từng giá trị người thân (intl/app_attributes.py: cột cha / me tách từ P22 / P25, _gioi_than cho
    # vợ chồng / con theo bằng chứng cục bộ) – giá trị thường là chữ (txt:…), không phải nút, nên không tra được giới tính của nút
    kin_g = (tt.get('_gioi_than') or {}) if DOM.INTL else {}
    out = {}
    for t in e.get('thuoc_tinh_bo_sung') or ():
        if (cols and t['cot'] not in cols) or (t['ben'] == 'dich' and unknown != 'nguon') or (t['ben'] == 'nguon' and unknown != 'dich'):
            continue
        if answer_types and not set(t['loai']) & set(answer_types):
            continue
        for part in DLG._split_values(tt.get(t['cot']) or ''):
            i, name, note = link_text(part, t['loai'], anchor)
            if not name or re.match(r'^\d|^(?:tba|không rõ|n/a)$', name.lower()):
                continue
            k = i or 'txt:' + DLG.strip_accents(DLG.canon(name))
            it = out.setdefault(k, {'id': k, 'name': DLG.D['node'][i]['name'] if i else name, 'type': DLG.D['node'][i]['type'] if i else t['loai'][0],
                                    'pr': DLG.D['node'][i].get('pagerank', 0) if i else 0, 'via': [], 'props': []})
            via = {'path': [('HO_SO', t['cot'])], 'mid': [], 'edges': [], 'nguon': 'ho_so', 'nhan': t['nhan'], 'ghi_chu': note, 'cot': t['cot']}
            g_ = kin_g.get(part.strip()) or kin_g.get(name)
            if g_:
                via['gioi'] = g_
            it['via'].append(via)
    return list(out.values())


def merge_sources(items, prof):
    by = {it['id']: it for it in items}
    for p in prof:
        if p['id'] in by:
            by[p['id']]['via'] += p['via']
        else:
            items.append(p)
            by[p['id']] = p
    for it in items:
        it['nguon'] = sorted({v.get('nguon', 'canh') for v in it['via']})
    return items


def collapse_performances(items):
    tms = [it['id'] for it in items if it.get('type') == 'TIET_MUC']
    if not tms:
        return items
    link = {r['t']: (r['b'], r['bn'], r['bt'], r['pr']) for r in _q(f"MATCH (t:Entity)-[r:{CAT.DUONG_TIET_MUC}]->(b:Entity) WHERE t.node_id IN $ids "
                                                                     "AND coalesce(r.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' "
                                                                     "RETURN t.node_id AS t, b.node_id AS b, b.name AS bn, b.type AS bt, coalesce(b.pagerank, 0) AS pr", ids=tms)}
    by = {it['id']: it for it in items}
    out = []
    for it in items:
        tgt = link.get(it['id'])
        if not tgt:
            out.append(it)
            continue
        b, bn, bt, pr = tgt
        song = by.get(b)
        if not song:
            song = {'id': b, 'name': bn, 'type': bt, 'pr': pr, 'via': [], 'props': [], 'nguon': it.get('nguon')}
            by[b] = song
            out.append(song)
        song['via'] += [{**v, 'qua_tiet_muc': it['name']} for v in it['via']]
        song['props'] += it['props']
    seen = set()
    return [x for x in out if not (x['id'] in seen or seen.add(x['id']))]


def run(key, anchor, unknown, constraints=None, answer_types=None, limit=400, cols=None, edge_filter=None):
    cons = normalize_constraints(constraints)
    items = fetch(key, anchor, unknown, answer_types, limit)
    prof = profile_items(key, anchor, unknown, answer_types, cols)
    if edge_filter:
        linked = {p['id'] for p in prof}
        items = [it for it in items if it['id'] in linked or edge_filter(it)]
    items = merge_sources(items, prof)
    items = collapse_performances(items)
    contest_of = lambda it: it['id'] if it['type'] == 'CUOC_THI' else anchor
    relaxed = []
    active = dict(cons)
    while True:
        hit = [it for it in items if _match(it['props'], active, contest_of(it)) or (not it['props'] and not active)]
        if hit or not active:
            break
        drop = next((k for k in RELAX_ORDER if k in active and not (k == 'nam' and active.get('nam_so'))), None)
        if not drop:
            break
        from app.nlu import rule_trace as RT
        RT.hit('6.2', note=drop)
        relaxed.append((drop, active.pop(drop)))
    hit.sort(key=lambda it: -(it.get('pr') or 0))
    return {'ket_qua': hit, 'rang_buoc': cons, 'da_noi': relaxed, 'con_ap': active, 'tong_truoc_loc': len(items)}


def common(key, a, b, unknown='dich', answer_types=None):
    ra = {it['id']: it for it in fetch(key, a, unknown, answer_types)}
    rb = {it['id']: it for it in fetch(key, b, unknown, answer_types)}
    shared = [ra[i] for i in ra if i in rb]
    from app import domain as DOM_
    if DOM_.INTL:
        # mục chung giữ đường đi của CẢ hai vế: trước chỉ giữ via của A nên bằng chứng / bảng đồ thị chỉ vẽ cạnh C–A, thiếu cạnh C–B
        shared = [{**ra[i], 'via': list(ra[i].get('via') or []) + list(rb[i].get('via') or [])} for i in ra if i in rb]
    return {'chung': shared, 'rieng_a': [ra[i] for i in ra if i not in rb], 'rieng_b': [rb[i] for i in rb if i not in ra]}


def confirm(key, a, b, chi_cao=True):
    from app.core import dialogue as DLG
    ta, tb = DLG.D['node'].get(a, {}).get('type'), DLG.D['node'].get(b, {}).get('type')
    e = CAT.CATALOG.get(key)
    if not e or not ta or not tb:
        return None
    side = 'dich' if ta in e['nguon'] and tb in e['dich'] else 'nguon' if ta in e['dich'] and tb in e['nguon'] else None
    if not side:
        return None
    return next((it for it in fetch(key, a, side, [tb], chi_cao=chi_cao) if it['id'] == b), None)


def describe_relaxed(relaxed):
    parts = []
    for k, v in relaxed:
        if k == 'thu_hang':
            parts.append(f'thứ hạng «{RANK_TEXT.get(v, v)}»')
        elif k == 'vai_tro':
            parts.append(f'vai trò «{ROLE_TEXT.get(v, v)}»')
        elif k == 'mua':
            parts.append(f'mùa {v}')
        elif k == 'nam':
            parts.append(f'năm {v}')
        elif k == 'nam_so':
            continue
        else:
            parts.append(str(v))
    return ', '.join(parts)
