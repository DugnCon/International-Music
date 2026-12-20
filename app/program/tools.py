import json
from app.nlu import relation_meaning as RM
from . import schema as SCHEMA
NUM = {}

PARAM_NAMES = {'loai': 'typ', 'nghe': 'job', 'y_nghia': 'meaning', 'chieu': 'direction', 'nam': 'year', 'thuoc_tinh': 'prop', 'phep': 'op', 'gia_tri': 'val', 'khoa': 'keyname', 'thu_tu': 'order', 'che_do': 'mode'}


def tool(name_val, description, param=None, into=0):

    def cond(f):
        NUM[name_val] = {'ham': f, 'mo_ta': description, 'tham_so': param or {}, 'vao': into}
        return f
    return cond

def entity_set(ids, description, more=None):
    return {'kieu': 'tap', 'ids': list(dict.fromkeys(ids)), 'mo_ta': description, 'them': more or {}}

def _name(i):
    return SCHEMA.base_name(SCHEMA.LD['node'][i]['name']) if i in SCHEMA.LD['node'] else i

def sort_key(nid, keyname):
    if keyname.startswith('lan:'):
        _, yn, ch, mode, target = keyname.split(':', 4)
        n = 0
        for x, e in SCHEMA.neighbors(nid, yn, ch or None):
            if x != target or (mode == 'doat' and e.get('rel') == 'DE_CU_GIAI'):
                continue
            try:
                ls = json.loads(e.get('lan') or '[]')
            except Exception:
                ls = []
            if mode == 'doat':
                ls = [m for m in ls if m.get('ket_qua') != 'đề cử']
            n += max(1, len(ls)) if ls or mode != 'doat' or (not e.get('lan')) else 0
        return (n, 'đếm số lần trong đồ thị (mỗi năm / hạng mục ghi trên cạnh là một lần' + (', chỉ tính lần đoạt)' if mode == 'doat' else ')'))
    if keyname.startswith('so:'):
        _, yn, ch, typ = (keyname.split(':') + [None, None])[:4]
        typ = {typ} if typ else SCHEMA.TYPE_COUNT
        k = {x for x, e in SCHEMA.neighbors(nid, yn, ch or None) if SCHEMA.LD['node'].get(x, {}).get('type') in typ and (not (yn == 'hat_cung' and RM.is_group_number(e.get('rel'), e.get('hf'))))}
        return (len(k), 'đếm quan hệ trong đồ thị (chỉ tính ' + ', '.join((SCHEMA.TYPE[t] for t in sorted(typ))) + ')')
    return SCHEMA.attribute(nid, keyname)

def describe_key(keyname):
    if keyname.startswith('lan:'):
        _, yn, ch, mode, target = keyname.split(':', 4)
        return f'số lần {('đoạt' if mode == 'doat' else {'giai': 'đoạt / được đề cử / đạt'}.get(yn, yn))} {_name(target)}'
    if keyname.startswith('so:'):
        _, yn, ch, typ = (keyname.split(':') + [None, None])[:4]
        if typ and ch == '>' and yn in ('lap_hang', 'tranh_chap_hang', 'cong_ty'):
            return {'lap_hang': 'số hãng đĩa đã thành lập', 'tranh_chap_hang': 'số hãng đĩa từng tranh chấp', 'cong_ty': 'số hãng đĩa đã ký hợp đồng'}[yn]
        if typ:
            return {'dong_nhac': f'số {SCHEMA.TYPE[typ]} thuộc thể loại', 'cong_ty': f'số {SCHEMA.TYPE[typ]} trực thuộc (không tính phát hành qua hãng)', 'hang_dia': f'số {SCHEMA.TYPE[typ]} phát hành sản phẩm qua hãng', 'nhom': f'số {SCHEMA.TYPE[typ]} thành viên', 'cuoc_thi': f'số {SCHEMA.TYPE[typ]} tham gia'}.get(yn, f'số {SCHEMA.TYPE[typ]}')
        return {'dong_nhac': 'số nghệ sĩ / nhóm' if ch == '<' else 'số thể loại', 'nhom': 'số thành viên' if ch == '<' else 'số nhóm đã tham gia', 'tac_gia': 'số người viết bài cho', 'viet_cho': 'số người được viết bài', 'hat_cung': 'số người từng song ca / featuring / hợp tác biểu diễn (không tính hợp ca)', 'cong_ty': 'số nghệ sĩ / nhóm trực thuộc (ký hợp đồng / công tác; không tính phát hành qua hãng)' if ch == '<' else 'số công ty trực thuộc', 'hang_dia': 'số nghệ sĩ / nhóm phát hành sản phẩm qua hãng' if ch == '<' else 'số hãng đĩa phát hành', 'cuoc_thi': 'số người tham gia / đạt giải' if ch == '<' else 'số cuộc thi', 'hoc_tro': 'số học trò / thí sinh đã dìu dắt', 'thay': 'số thầy / huấn luyện viên', 'giai': 'số giải đoạt / được đề cử', 'truyen_cam_hung_cho': 'số nghệ sĩ / nhóm chịu ảnh hưởng', 'anh_huong_tu': 'số nguồn ảnh hưởng được ghi nhận', 'san_xuat': 'số nghệ sĩ / nhóm được sản xuất cho' if ch == '>' else 'số nhà sản xuất', 'tach_nhom_solo': 'số nhóm đã rời để đi solo' if ch == '>' else 'số thành viên tách đi solo', 'lap_hang': 'số hãng đĩa đã lập' if ch == '>' else 'số người sáng lập', 'tranh_chap_hang': 'số hãng đĩa từng tranh chấp' if ch == '>' else 'số nghệ sĩ từng tranh chấp'}.get(yn, f'số quan hệ «{yn}»')
    return SCHEMA.ATTRIBUTE.get(keyname, (keyname,))[0]

@tool('tim', 'một thực thể đã nhận dạng trong câu', {'id': ('node_id', True, 'thực thể')})
def find(id):
    return entity_set([id], _name(id))

@tool('tap_cho_truoc', 'tập kết quả của lượt trước ("trong số đó"), từ bất kỳ luồng trả lời nào', {'ids': ('ids', True, 'các node_id')})
def given_set(ids):
    return entity_set([i for i in ids if i in SCHEMA.LD['node']], 'những người / mục vừa nêu')

@tool('tim_tat_ca', 'mọi thực thể một loại (lọc nghề nếu có)', {'loai': ('loai', True, 'NGUOI|NHOM_NHAC|DONG_NHAC|…'), 'nghe': ('nghe', False, 'CA_SI|NHAC_SI|RAPPER|…')})
def find_all(typ, job=None):
    type_ = {'NGUOI', 'NHOM_NHAC'} if typ == 'NGHE_SI' else {typ}
    ids = [i for i, n in SCHEMA.LD['node'].items() if n['type'] in type_ and (not job or job in (n['st'] or []))]
    if typ == 'DONG_NHAC':
        ids = [i for i in ids if SCHEMA.neighbors(i, 'dong_nhac', '<')]
    return entity_set(ids, SCHEMA.JOB.get(job) or ('nghệ sĩ' if typ == 'NGHE_SI' else SCHEMA.TYPE.get(typ, typ)), {'loai': typ, 'nghe': job})

@tool('loc_nghe', 'giữ người có nghề này (ghép nhiều lần = vừa … vừa …)', {'nghe': ('nghe', True, '')}, into=1)
def filter_profession(T, job):
    return entity_set([i for i in T['ids'] if job in (SCHEMA.LD['node'][i]['st'] or [])], f'{T['mo_ta']}, {SCHEMA.JOB.get(job, job)}', {**T['them'], 'loc': T['them'].get('loc', []) + [('nghe', SCHEMA.JOB.get(job, job))]})

@tool('lien_ket', 'đi theo một quan hệ từ tập hiện tại (hàng xóm)', {'y_nghia': ('y_nghia', True, 'khoá ý nghĩa quan hệ'), 'chieu': ('chieu', False, '> | <')}, into=1)
def linked(T, meaning, direction=None):
    out, origin = ([], {})
    for i in T['ids']:
        for j, e in SCHEMA.neighbors(i, meaning, direction):
            if j not in T['ids']:
                out.append(j)
                origin.setdefault(j, []).append(e)
    return entity_set(out, f'{RM.MEANING[meaning][0].split(';')[0]} của {T['mo_ta']}', {'nguon_canh': origin, 'y_nghia': meaning, 'chieu': direction, 'tu': T['ids']})

def edge_year(e, mode=None):
    try:
        ls = json.loads(e.get('lan') or '[]')
    except Exception:
        ls = []
    if mode == 'doat':
        ls = [m for m in ls if m.get('ket_qua') != 'đề cử']
    ns = {m.get('nam') for m in ls if isinstance(m, dict)}
    for k in ('nam', 'nam_phat_hanh', 'nam_bieu_dien'):
        if e.get(k):
            ns.add(e[k])
    out = set()
    for n in ns:
        try:
            out.add(int(str(n)[:4]))
        except (TypeError, ValueError):
            pass
    return out

def matching_edges(e, mode=None, year=None):
    if mode == 'doat' and e.get('rel') == 'DE_CU_GIAI':
        return False
    if mode == 'de_cu':
        try:
            ls = json.loads(e.get('lan') or '[]')
        except Exception:
            ls = []
        nom_ = [m for m in ls if isinstance(m, dict) and m.get('ket_qua') == 'đề cử']
        if e.get('rel') != 'DE_CU_GIAI' and (not nom_):
            return False
        if year is not None:
            return int(year) in ({int(str(m['nam'])[:4]) for m in nom_ if str(m.get('nam') or '')[:4].isdigit()} or edge_year(e))
        return True
    if year is not None:
        return int(year) in edge_year(e, mode)
    return True

@tool('loc_quan_he', 'giữ phần tử có quan hệ tới (ít nhất một) thực thể của tập thứ hai', {'y_nghia': ('y_nghia', True, ''), 'chieu': ('chieu', False, ''), 'che_do': ('any', False, 'doat = chỉ lần đoạt (không tính đề cử) | de_cu = chỉ lần được đề cử'), 'nam': ('any', False, 'chỉ lần có năm này (ghi trên cạnh)')}, into=2)
def filter_relation(T, U, meaning, direction=None, mode=None, year=None):
    u = set(U['ids'])
    retain = [i for i in T['ids'] if any((j in u and matching_edges(e, mode, year) for j, e in SCHEMA.neighbors(i, meaning, direction)))]
    condition = {'doat': ' – chỉ lần đoạt', 'de_cu': ' – chỉ lần được đề cử'}.get(mode, '') + (f' – năm {year}' if year is not None else '')
    return entity_set(retain, f'{T['mo_ta']} ({meaning}: {U['mo_ta']}{condition})', {**T['them'], 'loc': T['them'].get('loc', []) + [(meaning, U['mo_ta'] + condition)]})

@tool('loc_canh_nam', 'giữ phần tử có cạnh quan hệ (ý nghĩa, chiều) mang năm thoả phép so (> < >= <= =) với năm cho trước',
      {'y_nghia': ('y_nghia', True, ''), 'chieu': ('chieu', False, ''), 'phep': ('phep', True, '> | < | >= | <= | ='), 'nam': ('nam', True, 'năm 4 chữ số'),
       'them_can': ('any', False, 'các cận năm khác [[phép, năm]] – cùng một cạnh phải thoả mọi cận')}, into=1)
def filter_edge_year(T, meaning, direction=None, op='=', year=None, them_can=None):
    from app.retrieval import catalog_query as CQ
    kept, years = [], {}
    for i in T['ids']:
        bounds = [(op, int(year))] + [(o_, int(v_)) for o_, v_ in (them_can or [])]
        hit = [(j, y) for j, e in SCHEMA.neighbors(i, meaning, direction) for y in edge_year(e) if CQ.bounds_ok(y, bounds)]
        if hit:
            kept.append(i)
            years[i] = sorted(set(hit), key=lambda t: t[1])
    word = CQ.bounds_text([(op, int(year))] + [(o_, int(v_)) for o_, v_ in (them_can or [])])
    return entity_set(kept, T['mo_ta'], {**T['them'], 'loc': T['them'].get('loc', []) + [(meaning, word)], 'nam_canh': years})


@tool('loc_thuoc_tinh', 'lọc theo thuộc tính', {'thuoc_tinh': ('thuoc_tinh', True, ''), 'phep': ('phep', True, '= | chua | < | > | co'), 'gia_tri': ('any', False, '')}, into=1)
def filter_attribute(T, prop, op, val=None):

    def ok(i):
        v = SCHEMA.attribute(i, prop)
        if v is None:
            return False
        v = v[0]
        if op == 'co':
            return True
        if op == '=':
            return v == val
        if op == 'chua':
            return SCHEMA.strip_accents(str(val)).lower() in SCHEMA.strip_accents(str(v)).lower()
        try:
            return {'<': v < val, '>': v > val, '<=': v <= val, '>=': v >= val}[op]
        except TypeError:
            return False
    retain = [i for i in T['ids'] if ok(i)]
    ambig = {'=': 'là', 'chua': 'có', '<': 'trước', '>': 'sau', '<=': 'đến', '>=': 'từ', 'co': 'có ghi'}[op]
    return entity_set(retain, T['mo_ta'], {**T['them'], 'loc': T['them'].get('loc', []) + [(prop, f'{ambig} {(val if val is not None else '')}'.strip())], 'khoa_hien': T['them'].get('khoa_hien', []) + [prop]})

@tool('giao', 'giao hai tập (vừa … vừa …)', into=2)
def intersect(T, U):
    u = set(U['ids'])
    return entity_set([i for i in T['ids'] if i in u], f'{T['mo_ta']} và {U['mo_ta']}', T['them'])

@tool('hop', 'hợp hai tập (… hoặc …)', into=2)
def union(T, U):
    return entity_set(T['ids'] + U['ids'], f'{T['mo_ta']} hoặc {U['mo_ta']}', T['them'])

@tool('bo', 'bỏ các phần tử của tập thứ hai khỏi tập thứ nhất', into=2)
def exclude(T, U):
    u = set(U['ids'])
    return entity_set([i for i in T['ids'] if i not in u], T['mo_ta'], T['them'])

@tool('dem', 'đếm số phần tử', into=1)
def count(T):
    return {'kieu': 'so', 'so': len(T['ids']), 'tap': T}

@tool('xep_hang', 'xếp theo một khoá, lấy k phần tử đầu', {'khoa': ('khoa', True, 'thuộc tính hoặc so:<ý nghĩa>:<chiều>'), 'thu_tu': ('thu_tu', False, 'max | min'), 'k': ('int', False, '')}, into=1)
def rank(T, keyname, order='max', k=10):
    has, missing = ([], 0)
    for i in T['ids']:
        v = sort_key(i, keyname)
        if v is None or v[0] is None:
            missing += 1
        else:
            has.append((v[0], i, v[1]))
    has.sort(key=lambda x: (x[0], SCHEMA.LD['node'][x[1]]['pr']), reverse=order != 'min')
    if order == 'min':
        has.sort(key=lambda x: (x[0], -SCHEMA.LD['node'][x[1]]['pr']))
    return {'kieu': 'xep', 'ds': has[:k], 'tong': len(T['ids']), 'thieu': missing, 'khoa': keyname, 'thu_tu': order, 'tap': T}

@tool('hoi_thuoc_tinh', 'giá trị một thuộc tính của từng phần tử (kèm nguồn)', {'thuoc_tinh': ('thuoc_tinh', True, '')}, into=1)
def ask_attribute(T, prop):
    return {'kieu': 'gia_tri', 'thuoc_tinh': prop, 'ds': [(i, SCHEMA.attribute(i, prop)) for i in T['ids'][:8]], 'tap': T}

@tool('so_sanh', 'so sánh các phần tử theo một khoá', {'khoa': ('khoa', True, '')}, into=1)
def compare(T, keyname):
    return {'kieu': 'so_sanh', 'khoa': keyname, 'ds': [(i, sort_key(i, keyname)) for i in T['ids'][:6]], 'tap': T}

@tool('mo_ta', 'giới thiệu thực thể (thể loại, nhóm nhạc); người: dùng luồng giới thiệu cũ', into=1)
def describe(T):
    return {'kieu': 'mo_ta', 'ids': T['ids'][:3], 'tap': T}

@tool('lien_quan_nhom', 'quan hệ trong một nhóm ≥ 2 người: trực tiếp, đường nối từng cặp, người chung', into=1)
def group_relations(T):
    return {'kieu': 'nhom_nguoi', 'ids': T['ids'][:8], 'tap': T}

def describe_registry():
    out = []
    for k, v in NUM.items():
        ts = ', '.join((f'{t}{('' if b else '?')}: {style}' for t, (style, b, _) in v['tham_so'].items()))
        out.append(f'- {k}({'tập, ' * v['vao']}{ts}): {v['mo_ta']}')
    return '\n'.join(out)
