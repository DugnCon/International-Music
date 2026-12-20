from app import domain as DOM
import math
import re

from app.core import dialogue as DLG

LQ = ['HOP_TAC', 'THUOC_CONG_DONG']
PERSON = ('NGUOI', 'NHOM_NHAC')
# HOP_TAC from infobox "associated acts" is a weak hint; HOP_TAC read from prose (co-writing, poem set to music, producing…) is a real relation
INFOBOX_METHODS = ['infobox', 'dump_full_ib']
# phương pháp trích cạnh xếp theo TIỀN TỐ trước ':' ('infobox:associated_acts' là infobox) – đồ thị quốc tế ghi kèm tên trường
LQ_COND = ("NOT (type(e) IN $lq AND NOT (type(e) = 'HOP_TAC' AND any(m IN coalesce(e.methods, []) WHERE NOT split(m, ':')[0] IN $ib)))")


def method_kind(m):
    return str(m or '').split(':')[0]
TYPE_COMMON_POINT = ['CUOC_THI', 'GIAI_THUONG', 'DONG_NHAC', 'CONG_TY', 'SU_KIEN']
HAS, NO, NOT_YET = 'CO', 'KHONG_CO_BANG_CHUNG_NGUOC', 'CHUA_GHI_NHAN'
P_EDGE = "{.bai, .nam, .nam_phat_hanh, .nam_bieu_dien, .nam_sang_tac, .hinh_thuc, .quan_he, .cha_me, .vai_tro, .mua, .hang_muc, .thu_hang, .chuong_trinh, .so_nguoi, .phan, .methods}"
if DOM.INTL:   # năm vào / rời nhóm, năm ký hãng trên cạnh của đồ thị quốc tế
    P_EDGE = P_EDGE[:-1] + ', .tu_nam, .den_nam}'


def _M():
    from app.core import pipeline
    return pipeline


def _q(c, **k):
    return _M().D['q'](c, **k) or []


def kind_edge(relation):
    if relation and DLG.MEANING.get(relation):
        return _M()._edge_types_for(relation)
    return None


def _cond(h, e='e', x='x'):
    ok = f"coalesce({e}.trang_thai_duyet, 'chap_nhan') = 'chap_nhan'"
    if not h:
        return f'NOT type({e}) IN $lq AND {ok}'
    ps = [f"(type({e}) = '{t}'" + (f' AND startNode({e}) = {x}' if d == '>' else f' AND endNode({e}) = {x}' if d == '<' else '') + ')' for t, d in h.items()]
    return '(' + ' OR '.join(ps) + f') AND {ok}'


def weak_edge(e):
    if e['rel'] not in LQ:
        return False
    return not (e['rel'] == 'HOP_TAC' and any(method_kind(m) not in INFOBOX_METHODS for m in ((e.get('p') or {}).get('methods') or [])))


def _valid(r, h, a):
    if not h:
        return True
    d = h.get(r['rel'])
    return d is not None and (d == '~' or (d == '>') == (r['s'] == a))


_WORD = {}


def _vocab():
    if not _WORD:
        sing, kin = set(), set()
        for r in _q("MATCH ()-[e:SONG_CA|HOP_CA]->() RETURN DISTINCT type(e) AS t, e.hinh_thuc AS h"):
            v = r['h'] if isinstance(r['h'], str) else ('hop_ca' if r['t'] == 'HOP_CA' else None)
            if v and re.fullmatch(r'[a-z_]+', v):
                sing.add(v)
        for r in _q("MATCH ()-[e:NGUOI_THAN]->() RETURN DISTINCT e.quan_he AS q, e.loai_cu AS l"):
            for v in [r['q']] + list(r['l'] or []):
                if isinstance(v, str) and v.lower() not in ('khac', 'nguoi_than'):
                    kin |= set(v.lower().split('_'))
        _WORD['hat'] = sorted(sing)
        _WORD['than'] = sorted(kin)
    return _WORD


def _unaccented(s):
    return ' ' + re.sub(r'[^\w]+', ' ', DLG.strip_accents((s or '').lower())) + ' '


def _of_num(sentence, name_a, name_b):
    c = _unaccented(sentence)
    vt = []
    for t in (name_a, name_b):
        k = _unaccented(DLG.orig(t or '')).strip()
        i = c.find(' ' + k + ' ') if k else -1
        if i >= 0:
            vt.append((i, i + len(k) + 1))
    if len(vt) == 2:
        (i1, j1), (i2, j2) = sorted(vt)
        if j1 <= i2:
            return c[j1:i2 + 1]
    return c


def _word_orig(sentence, unaccented_words):
    ws = re.findall(r'\w+', sentence or '')
    n = len(unaccented_words.split())
    for k in range(len(ws) - n + 1):
        c = ' '.join(ws[k:k + n])
        if _unaccented(c).strip() == unaccented_words:
            return c
    return unaccented_words


def subtype_ask(sentence, name_a=None, name_b=None, relation_sub=None):
    v = _vocab()
    origin = relation_sub or sentence
    all_sentence = _unaccented(sentence)
    for t in (name_a, name_b):
        k = _unaccented(DLG.orig(t or '')).strip()
        if k:
            all_sentence = all_sentence.replace(' ' + k + ' ', ' ')
    for w in ([_unaccented(relation_sub)] if relation_sub else [_of_num(sentence, name_a, name_b), all_sentence]):
        sing = next((x for x in v['hat'] if ' ' + x.replace('_', ' ') + ' ' in w), None)
        kin = [x for x in v['than'] if ' ' + x + ' ' in w]
        if sing or kin:
            break
    word = relation_sub or (_word_orig(origin, sing.replace('_', ' ')) if sing else _word_orig(origin, kin[0]) if kin else None)
    return {'hat': sing, 'than': kin, 'tu': word}


def subtype_edge(rel, p):
    if rel == 'HOP_CA':
        return 'hop_ca'
    h = (p or {}).get('hinh_thuc')
    return h if isinstance(h, str) else 'song_ca'


def _std_edge(rows, a=None):
    return [{'s': r['s'], 't': r['t'], 'rel': r['rel'], 'p': r.get('p') or {}} for r in rows]


# Nút bài dựng từ tên tác phẩm ghi trên cạnh ('bai:…', dialogue.D['bai_canh']) không có trong đồ thị: quan hệ của nó đọc từ chính các
# cạnh mang tên bài. Cạnh (a)-[SANG_TAC {bai}]->(b): a là người viết bài (SANG_TAC_BAI), b là người hát (TRINH_BAY);
# SONG_CA / HOP_CA / HOP_TAC {bai}: cả hai là người hát.
_STUB_ROLE = {'SANG_TAC': (('SANG_TAC_BAI', 'a'), ('TRINH_BAY', 'b')), 'SONG_CA': (('TRINH_BAY', 'a'), ('TRINH_BAY', 'b')),
              'HOP_CA': (('TRINH_BAY', 'a'), ('TRINH_BAY', 'b')), 'HOP_TAC': (('TRINH_BAY', 'a'), ('TRINH_BAY', 'b')),
              'SAN_XUAT_CHO': (('SAN_XUAT', 'a'),)}   # (a)-[SAN_XUAT_CHO {works}]->(b): a sản xuất tác phẩm (không suy ra người hát)
_STUB_ASK = {'SANG_TAC_BAI': ('SANG_TAC_BAI', 'SANG_TAC', 'SANG_TAC_TIET_MUC'), 'TRINH_BAY': ('TRINH_BAY', 'BIEU_DIEN', 'SONG_CA', 'HOP_CA'),
             'SAN_XUAT': ('SAN_XUAT', 'SAN_XUAT_CHO')}


def _song_stub(a, h, typ, limit):
    M = _M()
    by = {}
    for c in M.D.get('bai_canh', {}).get(a, []):
        for rel, end in _STUB_ROLE.get(c['t'], ()):
            if h and not any(t in h and h[t] in ('<', '~') for t in _STUB_ASK[rel]):
                continue
            i = c[end]
            if typ and M.D['node'].get(i, {}).get('type') not in typ:
                continue
            r = by.setdefault(i, {'id': i, 'loai': M.D['node'].get(i, {}).get('type'), 'canh': [], 'pr': M.D['node'].get(i, {}).get('pr', 0)})
            if not any(e['rel'] == rel for e in r['canh']):
                r['canh'].append({'s': i, 't': a, 'rel': rel, 'p': {}})
    return sorted(by.values(), key=lambda r: -(r['pr'] or 0))[:limit]


def _one_anchor(a, h, typ, subtype, only_ids, limit):
    if DOM.INTL and str(a).startswith('bai:'):   # nhạc Việt: giữ như cũ (truy vấn Neo4j, nút bài dựng từ cạnh không có cạnh riêng)
        return _song_stub(a, h, typ, limit)
    rows = _q(f"MATCH (x:Entity {{node_id:$a}})-[e]-(y:Entity) WHERE y <> x AND {_cond(h)} AND {LQ_COND} AND ($l IS NULL OR y.type IN $l) "
              f"AND ($chi IS NULL OR y.node_id IN $chi) "
              f"RETURN y.node_id AS id, y.type AS ty, collect({{s: startNode(e).node_id, t: endNode(e).node_id, rel: type(e), p: e {P_EDGE}}}) AS canh, "
              f"coalesce(y.pagerank, 0) AS pr ORDER BY pr DESC LIMIT $n", a=a, lq=LQ, ib=INFOBOX_METHODS, l=typ, chi=only_ids, n=limit)
    kq = []
    for r in rows:
        cs = r['canh']
        if subtype:
            cs = [e for e in cs if e['rel'] in ('SONG_CA', 'HOP_CA') and subtype_edge(e['rel'], e['p']) == subtype]
        if cs:
            kq.append({'id': r['id'], 'loai': r['ty'], 'canh': cs, 'pr': r['pr']})
    return kq


def _two_anchor(a, b, h, typ, subtype, find_common):
    off = _std_edge(_q(f"MATCH (x:Entity {{node_id:$a}})-[e]-(y:Entity {{node_id:$b}}) WHERE type(e) <> 'THUOC_CONG_DONG' AND coalesce(e.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' "
                        f"RETURN startNode(e).node_id AS s, endNode(e).node_id AS t, type(e) AS rel, e {P_EDGE} AS p", a=a, b=b))
    is_direct = [e for e in off if not weak_edge(e)]
    matching = [e for e in is_direct if _valid(e, h, a)]
    if subtype:
        matching = [e for e in matching if e['rel'] not in ('SONG_CA', 'HOP_CA') or subtype_edge(e['rel'], e['p']) == subtype]
    shared = []
    if find_common and (typ or h):
        cy = (f"MATCH (x:Entity {{node_id:$a}})-[e]-(c:Entity)-[f]-(y:Entity {{node_id:$b}}) WHERE c <> x AND c <> y AND {{DK}} AND NOT type(e) IN $lq "
              f"AND NOT type(f) IN $lq AND ($l IS NULL OR c.type IN $l) "
              f"RETURN c.node_id AS id, c.type AS ty, collect(DISTINCT {{s: startNode(e).node_id, t: endNode(e).node_id, rel: type(e), p: e {P_EDGE}}}) AS ea, "
              f"collect(DISTINCT {{s: startNode(f).node_id, t: endNode(f).node_id, rel: type(f), p: f {P_EDGE}}}) AS eb, coalesce(c.pagerank, 0) AS pr "
              f"ORDER BY pr DESC LIMIT 60")
        rows = _q(cy.replace('{DK}', _cond(h)), a=a, b=b, lq=LQ, l=typ)
        if not rows and h and typ:
            rows = _q(cy.replace('{DK}', _cond(None)), a=a, b=b, lq=LQ, l=typ)
        shared = [{'id': r['id'], 'loai': r['ty'], 'canh': r['ea'] + r['eb'], 'ea': r['ea'], 'eb': r['eb'], 'pr': r['pr']} for r in rows]
    return is_direct, matching, shared, off


def _set(ids, h, only_direct=False):
    n = len(ids)
    if only_direct:
        tt = _q("MATCH (a:Entity)-[e]->(b:Entity) WHERE a.node_id IN $m AND b.node_id IN $m AND " + LQ_COND + " AND coalesce(e.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' RETURN a.node_id AS s, b.node_id AS t, type(e) AS rel, properties(e) AS p", m=list(ids), lq=LQ, ib=INFOBOX_METHODS)
        return [], [], [], tt
    h = h or _M()._edge_types_for('dong_nghiep')
    condition = ' OR '.join(f"(type(e) = '{t}' AND " + ("startNode(e) = c" if d == '<' else "endNode(e) = c" if d == '>' else 'true') + ')' for t, d in h.items())
    rows = _q(f"MATCH (c:Entity)-[e]-(x:Entity) WHERE x.node_id IN $m AND NOT c.node_id IN $m AND c.type IN ['NGUOI', 'NHOM_NHAC'] AND ({condition}) "
              "WITH c, collect(DISTINCT x.node_id) AS xs, collect(e) AS es RETURN c.node_id AS c, xs, "
              "[r IN es | coalesce(r.nam_phat_hanh, r.nam_bieu_dien, r.nam, '')] AS nam, "
              "[r IN es | {s: startNode(r).node_id, t: endNode(r).node_id, rel: type(r)}] AS canh, coalesce(c.pagerank, 0) AS pr "
              "ORDER BY size(xs) DESC, pr DESC LIMIT 200", m=list(ids))
    shared = [r for r in rows if len(r['xs']) == n]
    by_pair = []
    if not shared or n >= 3:
        for k, x in enumerate(ids):
            for y in ids[k + 1:]:
                cs = [r['c'] for r in rows if x in r['xs'] and y in r['xs'] and len(r['xs']) < n]
                if cs:
                    by_pair.append(((x, y), cs))
    tt = _q("MATCH (a:Entity)-[e]->(b:Entity) WHERE a.node_id IN $m AND b.node_id IN $m AND " + LQ_COND + " AND coalesce(e.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' RETURN a.node_id AS s, b.node_id AS t, type(e) AS rel, properties(e) AS p", m=list(ids), lq=LQ, ib=INFOBOX_METHODS)
    return rows, shared, by_pair, tt


def deg(ids):
    if not ids:
        return {}
    return {r['id']: r['d'] for r in _q("MATCH (c:Entity) WHERE c.node_id IN $ids RETURN c.node_id AS id, COUNT { (c)--() } AS d", ids=list(ids))}


def feature(d):
    return 1.0 / math.log(2 + (d or 0))


def path_best(a, b, k=2, multi_hop=False):
    M = _M()
    rows = _q("MATCH (x:Entity {node_id:$a})-[r1]-(m:Entity)-[r2]-(y:Entity {node_id:$b}) WHERE m <> x AND m <> y AND m.type IN ['NGUOI', 'NHOM_NHAC'] "
              "AND type(r1) IN $rels AND type(r2) IN $rels "
              "RETURN m.node_id AS m, m.name AS ten, m.type AS ty, collect(DISTINCT {rel: type(r1), s: startNode(r1).node_id, t: endNode(r1).node_id, bai: coalesce(r1.bai, '')})[0] AS e1, "
              "collect(DISTINCT {rel: type(r2), s: startNode(r2).node_id, t: endNode(r2).node_id, bai: coalesce(r2.bai, '')})[0] AS e2 LIMIT 40", a=a, b=b, rels=M.path_rels())
    ps = []
    for r in rows:
        rels = [dict(r['e1']), dict(r['e2'])]
        for x in rels:
            x['nhan'] = M.path_label(x['rel'])
        ps.append({'nodes': [{'id': a, 'name': M.name_of(a), 'type': 'NGUOI'}, {'id': r['m'], 'name': r['ten'], 'type': r['ty']}, {'id': b, 'name': M.name_of(b), 'type': 'NGUOI'}],
                   'rels': rels, 'buoc': 2})
    if not ps and multi_hop:
        ps = path_multi_hop(a, b)
    if not ps:
        return []
    d = deg({n['id'] for p in ps for n in p['nodes'][1:-1]})
    for p in ps:
        mid = [n['id'] for n in p['nodes'][1:-1]]
        p['diem'] = round(sum(feature(d.get(i)) for i in mid) / max(1, len(mid)) + (0.2 if all(x.get('bai') for x in p['rels']) else 0), 4)
    return sorted(ps, key=lambda p: -p['diem'])[:k]


REL_PERSON_PERSON = ['SANG_TAC', 'SONG_CA', 'HOP_CA', 'THAY_TRO', 'NGUOI_THAN', 'THANH_VIEN', 'SAN_XUAT_CHO', 'TRUYEN_CAM_HUNG']


def path_multi_hop(a, b, max_=4, k=2):
    M = _M()
    rels = REL_PERSON_PERSON
    if DOM.INTL:   # quốc tế: mọi loại cạnh của khoá danh mục đang hiện (pipeline.path_rels), tối đa 3 bước
        rels, max_ = M.path_rels(), min(max_, 3)
    try:
        rows = _q(f"MATCH (x:Entity {{node_id:$a}}), (y:Entity {{node_id:$b}}) MATCH p = allShortestPaths((x)-[*..{max_}]-(y)) "
                  "WHERE all(r IN relationships(p) WHERE type(r) IN $rels) AND all(n IN nodes(p)[1..-1] WHERE n.type IN ['NGUOI', 'NHOM_NHAC']) "
                  "RETURN [n IN nodes(p) | {id: n.node_id, name: n.name, type: n.type}] AS nodes, "
                  "[r IN relationships(p) | {rel: type(r), s: startNode(r).node_id, t: endNode(r).node_id, bai: coalesce(r.bai, '')}] AS rels LIMIT 30",
                  a=a, b=b, rels=rels)
    except Exception:
        return []
    out, done = [], set()
    for r in rows:
        keyname = tuple(n['id'] for n in r['nodes'][1:-1])
        if keyname in done:
            continue
        done.add(keyname)
        for x in r['rels']:
            x['nhan'] = M.path_label(x['rel'])
        r['buoc'] = len(r['rels'])
        out.append(r)
    return out[:12]


def _value(p, k):
    v = (p or {}).get(k)
    if isinstance(v, list):
        return {str(x) for x in v if x not in (None, '')}
    return {str(v)} if v not in (None, '') else set()


def common_point(a, b, k=5):
    rows = _q(f"MATCH (x:Entity {{node_id:$a}})-[e]-(c:Entity)-[f]-(y:Entity {{node_id:$b}}) WHERE c.type IN $ld AND NOT type(e) IN $lq AND NOT type(f) IN $lq "
              f"RETURN c.node_id AS id, c.type AS ty, collect(DISTINCT {{s: startNode(e).node_id, t: endNode(e).node_id, rel: type(e), p: e {P_EDGE}}}) AS ea, "
              f"collect(DISTINCT {{s: startNode(f).node_id, t: endNode(f).node_id, rel: type(f), p: f {P_EDGE}}}) AS eb, COUNT {{ (c)--() }} AS deg",
              a=a, b=b, ld=TYPE_COMMON_POINT + (['NGUOI', 'NHOM_NHAC'] if DOM.INTL else []), lq=LQ)
    out = []
    for r in rows:
        if r['ty'] in ('NGUOI', 'NHOM_NHAC'):
            # người / nhóm chung chỉ tính khi cả hai nối tới họ bằng CÙNG loại quan hệ, CÙNG chiều (cùng chịu ảnh hưởng từ C, cùng được C sản
            # xuất cho); khác loại / khác chiều là đường nối gián tiếp, đã có ở 'duong'
            if r['id'] in (a, b) or not any(e['rel'] == f['rel'] and (e['s'] == a) == (f['s'] == b) for e in r['ea'] for f in r['eb']):
                continue
            same_ = {(e['rel'], e['s'] == a) for e in r['ea']} & {(f['rel'], f['s'] == b) for f in r['eb']}
            r = {**r, 'ea': [e for e in r['ea'] if (e['rel'], e['s'] == a) in same_], 'eb': [f for f in r['eb'] if (f['rel'], f['s'] == b) in same_]}
        matching = 0
        for kk in ('vai_tro', 'mua', 'nam', 'nam_bieu_dien', 'hang_muc'):
            if any(_value(e['p'], kk) & _value(f['p'], kk) for e in r['ea'] for f in r['eb']):
                matching += 1
        same_type = bool({e['rel'] for e in r['ea']} & {f['rel'] for f in r['eb']})
        out.append({'id': r['id'], 'loai': r['ty'], 'ea': r['ea'], 'eb': r['eb'], 'deg': r['deg'], 'khop': matching,
                    'diem': round(feature(r['deg']) * (1 + 0.5 * matching) * (1.0 if same_type else 0.6), 4)})
    return sorted(out, key=lambda x: -x['diem'])[:k]


def graph_query(neo, relation=None, goal_type=None, op='liet_ke', subtype=None, arc=None, only_ids=None, ghi=True, limit=200,
             find_common=True, indirect=False, num_score=0, always_hide=False, multi_hop=False, only_direct=False):
    M = _M()
    neo = [(i, v) for i, v in neo if i]
    ids = [i for i, _ in neo]
    h = dict(arc) if arc else kind_edge(relation)
    typ = sorted([goal_type] if isinstance(goal_type, str) else goal_type) if goal_type else None
    out = {'neo': ids, 'quan_he': relation, 'loai_dich': typ, 'phep': op, 'ket_qua': [], 'truc_tiep': [], 'khop': [], 'chung': [],
           'theo_cap': [], 'tap': [], 'duong': [], 'diem': [], 'trang_thai': NOT_YET, 'so': 0}
    edge_bc = []
    if len(ids) == 1:
        kq = _one_anchor(ids[0], h, typ, subtype, only_ids, limit)
        out['ket_qua'] = kq
        edge_bc = [e for r in kq[:40] for e in r['canh']]
        out['trang_thai'] = HAS if kq else NOT_YET
    elif len(ids) == 2 and not all(v == 'thanh_vien' for _, v in neo):
        a, b = ids
        is_direct, matching, shared, off = _two_anchor(a, b, h, typ, subtype, find_common)
        out.update(truc_tiep=is_direct, khop=matching, chung=shared)
        song_edge = [e for e in matching if (e['p'] or {}).get('bai')] if typ and 'BAI_HAT' in typ else []
        out['ket_qua'] = ([{'bai': e['p']['bai'], 'canh': [e]} for e in song_edge] + shared) if typ else shared
        edge_bc = off + [e for r in shared[:30] for e in r['canh']]
        out['trang_thai'] = HAS if out['ket_qua'] or matching else NO if is_direct else NOT_YET
        if indirect and (always_hide or (not matching and not out['ket_qua'])) and all(M.D['node'].get(i, {}).get('type') in PERSON for i in ids):
            out['duong'] = path_best(a, b, multi_hop=multi_hop)
        if num_score and (always_hide or op == 'compare' or (not out['ket_qua'] and not matching)):
            out['diem'] = common_point(a, b, num_score)
    else:
        rows, shared, by_pair, tt = _set(ids, h, only_direct)
        out.update(tap=rows, chung=shared, theo_cap=by_pair, truc_tiep=tt)
        out['ket_qua'] = shared
        edge_bc = [e for r in shared[:10] for e in r['canh']] + [e for _, cs in by_pair[:6] for r in rows if r['c'] in cs[:4] for e in r['canh']] + tt
        out['trang_thai'] = HAS if shared else NOT_YET
    out['so'] = len(out['ket_qua'])
    out['bang_chung'] = {'canh': [{'s': e['s'], 't': e['t'], 'rel': e['rel']} for e in edge_bc],
                         'duong': out['duong'],
                         'diem': [{'s': e['s'], 't': e['t'], 'rel': e['rel']} for d in out['diem'] for e in d['ea'] + d['eb']],
                         'neo': ids, 'hoi': sorted(h) if h else []}
    if ghi:
        ev = out['bang_chung']
        M.record_evidence(arc=ev.get('canh', ()), pathway=ev.get('duong', ()), score_=ev.get('diem', ()), neo=ev.get('neo', ()), asked=ev.get('hoi', ()))
    return out


YEAR_KEYS = ('nam', 'nam_phat_hanh', 'nam_sang_tac', 'nam_bieu_dien')


def per_anchor(anchors, relation, answer_types=None, limit=80):
    h = kind_edge(relation)
    if not h or len(anchors) < 2:
        return []
    rows = _q(f"""MATCH (a:Entity)-[r]-(x:Entity) WHERE a.node_id IN $neo AND {_cond(h, 'r', 'a')} AND NOT x.node_id IN $neo
                 {'AND x.type IN $types' if answer_types else ''}
                 WITH x, a, r
                 WITH x, collect(DISTINCT a.node_id) AS cho, collect({{a: a.node_id, rel: type(r), s: startNode(r).node_id, t: endNode(r).node_id, p: r{P_EDGE}}}) AS rs
                 RETURN x.node_id AS xid, cho, size(cho) = size($neo) AS giao, rs, coalesce(x.pagerank, 0) AS pr
                 ORDER BY giao DESC, size(cho) DESC, pr DESC LIMIT $lim""",
              neo=list(anchors), types=sorted(answer_types or []), lim=limit)
    out = []
    for r in rows:
        det = {}
        for e in r['rs']:
            p = e.get('p') or {}
            song = p.get('bai')
            year = next((p.get(k) for k in YEAR_KEYS if p.get(k)), None)
            det.setdefault(e['a'], []).append((song, year))
        out.append({'x': r['xid'], 'cho': list(r['cho']), 'giao': bool(r['giao']), 'chi_tiet': det,
                    'canh': [{'s': e['s'], 't': e['t'], 'rel': e['rel']} for e in r['rs']]})
    return out
