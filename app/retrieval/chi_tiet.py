"""Chi tiết của một quan hệ (bài, năm, mùa, vai, hạng, chương trình, album…) theo khai báo chi_tiet của khoá trong danh mục.

Ba nguồn, đọc theo khai báo, không có hàm riêng cho từng khoá:
  thuoc_tinh – thuộc tính trên cạnh (kể cả trường JSON 'lan_json:<trường>');
  duong      – nút trung gian qua đường nối hai đầu (a)…(w)…(b), lấy 5 nút nổi bật + tổng số;
  bang_chung – văn bản bằng chứng của cạnh, nhận tên tác phẩm khớp trọn tên nút qua bộ dò span;
  cau        – dự phòng cuối: câu đồng nhắc (A, B) trong bảng dựng sẵn data/cau_dong_nhac.sqlite (scripts/dung_cau_dong_nhac.py),
               chỉ dùng khi các nguồn trên không cho chi tiết nào; hiển thị 'nguồn ghi: …' kèm trang + mục, ghi logs/trich_sot.jsonl.
"""
import functools
import json
import os
import re
import sqlite3
import time

from app import domain as DOM
from app.nlu import relation_catalog as CAT

TOP = 5
DS_TACH = re.compile(r'\s*;\s*|\s+/\s+')
RE_MUA = re.compile(r'(?i)mùa\s*(?:thứ\s*)?(\d+)')
RE_TRICH = re.compile(r'«([^»]{2,80})»|"([^"]{2,80})"|“([^”]{2,80})”')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB_CAU = os.path.join(ROOT, 'data', 'cau_dong_nhac.sqlite')
BS = 'bs_'
LOG_TRICH = os.path.join(ROOT, 'logs', 'trich_sot.jsonl')
CAU_TOI_DA, CAU_QUET, CAU_CAP_TOI_DA = 3, 30, 3
RE_NAM = re.compile(r'(?<!\d)((?:19|20)\d{2})(?!\d)')
RE_DAI_TU = re.compile(r'(?i)^(?:hai người|cả hai|họ|bộ đôi|cặp đôi|cô|anh|chị|ông|bà|nàng|chàng)(?: ấy| này)?(?!\w)')
# Danh từ loại đứng ngay trước tên trong ngoặc kép → tên tác phẩm dù chưa có nút (bổ sung cho bảng danh từ loại của bộ dò).
DANH_TU_TAC_PHAM = {'BAI_HAT': r'bài hát|ca khúc|bài|đĩa đơn|liên khúc|nhạc phẩm|tình khúc|single', 'ALBUM': r'album|đĩa|tuyển tập|mini album|EP'}


def _q(cypher, **kw):
    from app.core import dialogue as DLG
    return DLG.D['q'](cypher, **kw) or []


def _ds(v):
    if v is None or v == '':
        return []
    if isinstance(v, (list, tuple)):
        return [x for x in v if x not in (None, '')]
    s = str(v).strip()
    if s.startswith('[') and s.endswith(']'):
        import ast
        for parse in (json.loads, ast.literal_eval):
            try:
                v = parse(s)
                if isinstance(v, (list, tuple)):
                    return [x for x in v if x not in (None, '')]
            except (ValueError, SyntaxError):
                pass
    return [s]


def _them(out, ten, gt, nguon):
    d = out.setdefault(ten, {'gt': [], 'tong': 0, 'nguon': []})
    for v in gt:
        v = str(v).strip(' «»"“”')
        if v and v not in d['gt']:
            d['gt'].append(v)
    d['tong'] = max(d['tong'], len(d['gt']))
    if gt and nguon not in d['nguon']:
        d['nguon'].append(nguon)


def _chuan(ten, prop, v):
    from app.retrieval import catalog_query as CQ
    if ten == 'nam':
        return [str(y) for y in sorted(CQ._years(v))]
    if ten == 'mua':
        if prop == 'mua':
            return [re.search(r'\d+', str(x)).group(0) for x in _ds(v) if re.search(r'\d+', str(x))]
        return RE_MUA.findall(str(v))
    if ten == 'vai_tro':
        return [CQ.ROLE_TEXT.get(x, str(x).replace('_', ' ')) for x in _ds(v)]
    if ten == 'thu_hang':
        if prop == 'thu_hang':
            return [CQ.RANK_TEXT.get(x, str(x).replace('_', ' ')) for x in _ds(v)]
        return [CQ.RANK_TEXT[c] for c, p in CQ.RANK if re.search(p, str(v).lower())][:1]
    if ten == 'quan_he':
        return [str(x).replace('_', ' ') for x in _ds(v) if str(x) not in ('khac',)]
    if ten in ('bai', 'album', 'chuong_trinh', 'cuoc_thi', 'hang_muc'):
        return [x for s in _ds(v) for x in DS_TACH.split(str(s)) if x.strip()]
    return [str(x) for x in _ds(v)]


def _gia_tri_canh(p, prop):
    if prop.startswith('lan_json:'):
        f = prop.split(':', 1)[1]
        try:
            lan = json.loads(p.get('lan_json') or '[]')
        except (TypeError, ValueError):
            return []
        return [x.get(f) for x in lan if isinstance(x, dict) and x.get(f) not in (None, '')]
    return _ds(p.get(prop))


def tu_thuoc_tinh(c, edges, dich=None):
    out = []
    for e in edges:
        p = e.get('p') or {}
        for prop in c['truy_van']:
            if prop == '@nam_theo_mua':
                continue
            for v in _gia_tri_canh(p, prop):
                out += _chuan(c['ten'], prop, v)
        # Thuộc tính bổ sung offline 'bs_<chi tiết>' (scripts/bo_sung_chi_tiet_canh.py) tương đương thuộc tính gốc cùng tên chi tiết.
        for v in _ds(p.get(BS + c['ten'])):
            out += _chuan(c['ten'], c['ten'], v)
    if not out and '@nam_theo_mua' in c['truy_van'] and dich:
        from app.retrieval import catalog_query as CQ
        sy = CQ.season_years(dich)
        out = [str(sy[str(m)]) for e in edges for m in _ds((e.get('p') or {}).get('mua')) if sy.get(str(m))]
    return list(dict.fromkeys(out))


def _van_ban(p, props):
    parts = []
    for k in props:
        v = p.get(k)
        if not v:
            continue
        if k == 'provenance_json':
            try:
                parts += [str(x.get('evidence') or '') for x in json.loads(v) if isinstance(x, dict)]
            except (TypeError, ValueError):
                pass
        else:
            parts.append(str(v))
    return list(dict.fromkeys(x for x in parts if x.strip()))


def _ten_tac_pham(text, loai, bo_ten, goi_y=False):
    """Tên tác phẩm trong text: span khớp trọn tên một nút thuộc loại (bộ dò span); goi_y=True nhận thêm tên trong ngoặc kép
    đứng ngay sau danh từ loại tác phẩm ('ca khúc "X"') dù X chưa có nút."""
    from app.core import dialogue as DLG
    out = []
    quoted = {DLG.canon(''.join(g)) for g in RE_TRICH.findall(text)}
    for span in DLG.find_mentions(text):
        k = DLG.canon(span)
        if k not in quoted and (len(k.split()) < 2 or DLG.is_common_word(k)):
            continue
        ids = [i for i in DLG.D['full'].get(k, ()) if DLG.D['node'].get(i, {}).get('type') in loai]
        if ids and k not in bo_ten and DLG.canon(DLG.D['node'][ids[0]]['name']) == k:
            out.append(DLG.orig(DLG.D['node'][ids[0]]['name']))
    if goi_y:
        dt = '|'.join(p for t, p in DANH_TU_TAC_PHAM.items() if t in loai)
        if dt:
            for m in re.finditer(rf'(?i)(?<!\w)(?:{dt})\s+(?:{RE_TRICH.pattern})', text):
                ten = next(g for g in m.groups() if g).strip()
                if DLG.canon(ten) not in bo_ten and DLG.canon(ten) not in {DLG.canon(x) for x in out}:
                    out.append(ten)
    return list(dict.fromkeys(out))


def tu_bang_chung(c, edges, bo=()):
    from app.core import dialogue as DLG
    loai = set(c['truy_van'].get('loai') or ())
    bo_ten = {DLG.canon(DLG.D['node'][i]['name']) for i in bo if i in DLG.D['node']}
    out = []
    for e in edges:
        for text in _van_ban(e.get('p') or {}, c['truy_van'].get('thuoc_tinh') or ()):
            out += _ten_tac_pham(text, loai, bo_ten)
    return list(dict.fromkeys(out))


def _cau_cap(a, b):
    """Các câu đồng nhắc cặp (a, b) trong bảng dựng sẵn, theo tầng (câu thường trước câu danh sách; câu trong trang của a / b trước
    trang khác), trong tầng: câu có tên trong ngoặc kép, câu ngắn trước."""
    if not os.path.exists(DB_CAU):
        return []
    a, b = sorted((a, b))
    con = sqlite3.connect(f'file:{DB_CAU}?mode=ro', uri=True)
    try:
        rows = con.execute('SELECT c.id, c.page_id, c.trang, c.muc, c.cau_idx, c.cau, c.truoc, c.sau, c.loai FROM cap p JOIN cau c ON c.id = p.cau_id '
                           'WHERE p.node_a = ? AND p.node_b = ?', (a, b)).fetchall()
    finally:
        con.close()
    rows = [dict(zip(('id', 'page_id', 'trang', 'muc', 'cau_idx', 'cau', 'truoc', 'sau', 'loai'), r)) for r in rows]
    for r in rows:
        r['tang'] = (r['loai'] == 'danh_sach', str(r['page_id']) not in {x.split(':', 1)[-1] for x in (a, b) if re.match(r'[a-z]{2}:', x)})
    rows.sort(key=lambda r: (r['tang'], not RE_TRICH.search(r['cau']), len(r['cau'])))
    return rows[:CAU_QUET]


@functools.lru_cache(maxsize=4096)
def _chi_tiet_van_ban(text, ten, loai, bo_ten):
    if ten in ('bai', 'album', 'chuong_trinh'):
        return tuple(_ten_tac_pham(text, set(loai), set(bo_ten), goi_y=ten != 'chuong_trinh'))
    if ten == 'thu_hang':
        from app.retrieval import catalog_query as CQ
        return tuple(CQ.RANK_TEXT[c] for c, p in CQ.RANK if re.search(p, text.lower()))[:1]
    if ten == 'nam':
        return tuple(dict.fromkeys(RE_NAM.findall(text)))
    if ten == 'mua':
        return tuple(dict.fromkeys(RE_MUA.findall(text)))
    return ()


def tu_cau(decl, x):
    """Dự phòng cuối theo bảng câu đồng nhắc. decl: các khai báo nguồn 'cau' (theo thứ tự; khai báo đầu là chi tiết chính).
    Mỗi câu: lấy chi tiết từ chính câu; không có thì từ câu sau bắt đầu bằng đại từ, hoặc câu trước khi chính câu bắt đầu bằng đại từ
    (ngữ cảnh, không tính nút). Chi tiết phụ chỉ lấy từ câu đã cho chi tiết chính. Tối đa CAU_TOI_DA câu, chỉ từ tầng tốt nhất
    có câu cho chi tiết (xem _cau_cap). Trả {ten: (gt, trich, cau_ids)} với trich = [(page_id, trang, muc)]."""
    from app.core import dialogue as DLG
    if not decl:
        return {}
    bo_ten = tuple(sorted({DLG.canon(DLG.D['node'][i]['name']) for i in (x['nguon'], x['dich']) if i in DLG.D['node']}))
    chinh = decl[0]['ten']
    dung = []
    for r in _cau_cap(x['nguon'], x['dich']):
        if len(dung) >= CAU_TOI_DA or (dung and r['tang'] > dung[0][0]['tang']):
            break
        van = [r['cau']]
        if r['sau'] and RE_DAI_TU.match(r['sau']):
            van.append(r['sau'])
        if r['truoc'] and RE_DAI_TU.match(r['cau']):
            van.append(r['truoc'])
        got = {}
        for c in decl:
            for t in van:
                v = _chi_tiet_van_ban(t, c['ten'], tuple(c['truy_van'].get('loai') or ()), bo_ten)
                if v:
                    got[c['ten']] = list(v)
                    break
        if got.get(chinh):
            dung.append((r, got))
    out = {}
    for r, got in dung:
        for ten, v in got.items():
            gt, tr, ids = out.setdefault(ten, ([], [], []))
            gt += [y for y in v if y not in gt]
            if (r['page_id'], r['trang'], r['muc']) not in tr:
                tr.append((r['page_id'], r['trang'], r['muc']))
            ids.append({'page_id': r['page_id'], 'muc': r['muc'], 'cau_id': r['id']})
    return {ten: (gt[:CAU_TOI_DA], tr, ids) for ten, (gt, tr, ids) in out.items()}


def ghi_trich_sot(key, x, ten, d):
    """Một dòng mỗi lần dùng bảng câu đồng nhắc: cặp, loại cạnh, chi tiết, page_id, mục (để đếm theo loại cạnh và sửa bộ trích theo lớp)."""
    try:
        os.makedirs(os.path.dirname(LOG_TRICH), exist_ok=True)
        with open(LOG_TRICH, 'a', encoding='utf-8') as f:
            for pid, _, muc in d.get('trich') or []:
                f.write(json.dumps({'t': time.strftime('%Y-%m-%d %H:%M:%S'), 'khoa': key, 'cap': [x['nguon'], x['dich']],
                                    'loai_canh': sorted({e['rel'] for e in x.get('edges') or []}), 'chi_tiet': ten, 'gt': d['gt'],
                                    'page_id': pid, 'section': muc}, ensure_ascii=False) + '\n')
    except OSError:
        pass


def tu_duong(c, nguon, dich_ids):
    """Nút trung gian theo mẫu đường; trả {dich: (top5, tong)}. nguon / dich theo chiều khoá."""
    if not dich_ids:
        return {}
    mau = c['truy_van']['mau']
    rows = _q(f"UNWIND $bs AS bid MATCH (a:Entity {{node_id: $a}}), (b:Entity {{node_id: bid}}) MATCH p = {mau} "
              "WHERE w.type IN $loai AND w <> a AND w <> b AND all(r IN relationships(p) WHERE coalesce(r.trang_thai_duyet, 'chap_nhan') = 'chap_nhan') "
              "WITH bid, w, coalesce(w.pagerank, 0) AS pr, w.tt_phat_hanh AS ph RETURN bid, collect(DISTINCT {ten: w.name, pr: pr, ph: ph}) AS ws",
              a=nguon, bs=list(dich_ids), loai=c['truy_van']['loai'])
    from app.core import dialogue as DLG
    from app.retrieval import catalog_query as CQ
    out = {}
    for r in rows:
        ws = sorted(r['ws'], key=lambda w: (-(w['pr'] or 0), -max(CQ._years(w['ph']) or {0})))
        out[r['bid']] = ([DLG.orig(w['ten']) + (f' ({min(CQ._years(w["ph"]))})' if CQ._years(w['ph']) else '') for w in ws[:TOP]], len(ws))
    return out


def tinh(key, cap, chi=None):
    """cap: danh sách {'nguon', 'dich', 'edges': [{'rel', 'p'}]} theo chiều khoá. Gắn 'ct' = {ten: {gt, tong, nguon}} vào mỗi cặp.
    chi: chỉ tính các chi tiết có tên trong tập này (None = tất cả)."""
    e = CAT.CATALOG.get(CAT.base_key(key) or key) or {}
    decl = [c for c in e.get('chi_tiet') or [] if not chi or c['ten'] in chi]
    for x in cap:
        x.setdefault('ct', {})
    for c in decl:
        if c['nguon'] == 'thuoc_tinh':
            for x in cap:
                _them(x['ct'], c['ten'], tu_thuoc_tinh(c, x['edges'], x['dich']), 'thuoc_tinh')
        elif c['nguon'] == 'bang_chung':
            for x in cap:
                if not (x['ct'].get(c['ten']) or {}).get('gt'):
                    _them(x['ct'], c['ten'], tu_bang_chung(c, x['edges'], (x['nguon'], x['dich'])), 'bang_chung')
        elif c['nguon'] == 'duong':
            by_src = {}
            for x in cap:
                if x['nguon'] and x['dich'] and not str(x['dich']).startswith('txt:') and not (c.get('mac_dinh') and (x['ct'].get(c['ten']) or {}).get('gt')):
                    by_src.setdefault(x['nguon'], []).append(x)
            for src, xs in by_src.items():
                got = tu_duong(c, src, [x['dich'] for x in xs])
                for x in xs:
                    ws, n = got.get(x['dich'], ([], 0))
                    _them(x['ct'], c['ten'], ws, 'duong')
                    if ws:
                        x['ct'][c['ten']]['tong'] = max(x['ct'][c['ten']]['tong'], n)
    cau = [c for c in decl if c['nguon'] == 'cau']
    if cau and len(cap) <= CAU_CAP_TOI_DA:
        for x in cap:
            if any(v['gt'] for v in x['ct'].values()) or not x.get('nguon') or not x.get('dich') or str(x['dich']).startswith('txt:'):
                continue
            for ten, (gt, tr, _) in tu_cau(cau, x).items():
                _them(x['ct'], ten, gt, 'cau')
                x['ct'][ten]['trich'] = tr
                ghi_trich_sot(e.get('khoa'), x, ten, x['ct'][ten])
    for x in cap:
        x['khoa'] = e.get('khoa')
        x['ct'] = {k: v for k, v in x['ct'].items() if v['gt']}
    return cap


def canh_giua(key, a, b):
    """Các cạnh một bước của khoá giữa a và b (đọc từ đường một bước trong khai báo); trả (nguon, dich, edges) theo chiều khoá."""
    e = CAT.CATALOG.get(CAT.base_key(key) or key) or {}
    types = [p[0][0] for p in e.get('duong') or [] if len(p) == 1]
    if not types:
        return a, b, []
    rows = _q(f"MATCH (a:Entity {{node_id: $a}})-[r:{'|'.join(types)}]-(b:Entity {{node_id: $b}}) WHERE coalesce(r.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' "
              "RETURN type(r) AS rel, properties(r) AS p, startNode(r).node_id AS s", a=a, b=b)
    edges = [{'rel': r['rel'], 'p': r['p'] or {}, 's': r['s']} for r in rows]
    if edges and not e.get('doi_xung') and all(x['s'] == b for x in edges):
        return b, a, edges
    return a, b, edges


def cho_cap(key, a, b, chi=None):
    src, dst, edges = canh_giua(key, a, b)
    x = {'nguon': src, 'dich': dst, 'edges': edges}
    tinh(key, [x], chi=chi)
    x['co_canh'] = bool(edges)
    return x


def chinh(key):
    e = CAT.CATALOG.get(CAT.base_key(key) or key) or {}
    return next((c['ten'] for c in e.get('chi_tiet') or []), None)


RE_CHU_VIET = re.compile('[ăđơưĂĐƠƯạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]', re.I)


def mo_ta(ct, bo=(), so_tp=3, don_vi=None, tung_dong=False):
    """Chuỗi chi tiết: 'bài X (2015), Y và 3 bài khác; năm 2015; mùa 2' (tung_dong=True: danh sách từng chi tiết)."""
    parts = []
    don_vi = don_vi or DOM.NHAN_BAI
    for ten, d in ct.items():
        if ten in bo or not d['gt']:
            continue
        nhan = CAT.CHI_TIET_TEN.get(ten, (ten,))[0]
        if ten == 'khia_canh':
            # ghi chú khía cạnh ảnh hưởng là câu tiếng Anh thô của nguồn («cited Lil Wayne as influence»): chỉ nêu khi là chữ Việt hoặc đúng
            # tên một tác phẩm / nút đã biết
            from app.core import dialogue as DLG_
            if DOM.INTL:
                # loại của giá trị quyết định cách nêu, không chỉ «trùng tên một nút»: tên TÁC PHẨM (nút bài / album, hoặc bài ghi trên
                # cạnh 'bai:…') nêu như tác phẩm («tác phẩm Bleach»), không gắn nhãn «khía cạnh»; chữ tiếng Anh trùng tên nút KHÁC loại
                # (người / nhóm / hãng: «legacy») là ghi chú thô của nguồn nên bỏ; chữ Việt giữ là khía cạnh
                full_ = DLG_.D.get('full') or {}
                is_work = lambda i: str(i).startswith(('bai:', 'stub:')) or DLG_.D['node'].get(i, {}).get('type') in DLG_.WORK
                # tên riêng tiếng Anh viết hoa: chữ thường («pop», «legacy») là danh từ chung dù trùng tên một bài ghi trên cạnh
                works_ = [str(v) for v in d['gt'] if not RE_CHU_VIET.search(str(v)) and any(c.isupper() for c in str(v))
                          and (ids_ := full_.get(DLG_.canon(str(v)))) and all(is_work(i) for i in ids_)]
                da_neu = {DLG_.canon(str(w)) for k_ in ('bai', 'album') for w in ((ct.get(k_) or {}).get('gt') or [])}
                works_ = [w for w in dict.fromkeys(works_) if DLG_.canon(w) not in da_neu]   # tác phẩm đã nêu ở chi tiết bài / album
                # «chữ Việt» = có chữ cái chỉ tiếng Việt mới có (ă đ ơ ư, dấu nặng / hỏi / ngã trên nguyên âm); has_accents nhận cả é / ö / à
                # của tiếng Pháp / Đức («Préliminaires», «Köln Concert», «à la the Kinks») nên ghi chú nước ngoài lọt thành «khía cạnh»
                vs_ = [v for v in d['gt'] if RE_CHU_VIET.search(str(v))]
                if works_:
                    parts.append(f'{DOM.NHAN_BAI} ' + ', '.join(works_[:so_tp]))
            else:
                vs_ = [v for v in d['gt'] if DLG_.has_accents(str(v)) or DLG_.canon(str(v)) in (DLG_.D.get('full') or {})]
            if not vs_:
                continue
            d = {**d, 'gt': vs_}
        if ten in ('bai', 'album'):
            vs = d['gt'][:so_tp]
            con = d['tong'] - len(vs)
            parts.append(f'{nhan} ' + ', '.join(vs) + (f' và {con} {nhan if ten == "album" else don_vi} khác' if con > 0 else ''))
        elif ten == 'vai_tro' or ten == 'thu_hang' or ten == 'quan_he' or ten == 'trang_thai':
            from app.nlu import info_tiers as IT_
            parts.append(', '.join(dict.fromkeys(IT_.VALUE.get(ten, {}).get(v, v) if isinstance(v, str) else str(v) for v in d['gt'][:3])))
        else:
            parts.append(f'{nhan} ' + ', '.join(d['gt'][:4]) + (f' và {len(d["gt"]) - 4} {nhan} khác' if len(d['gt']) > 4 else ''))
    parts = [p for p in parts if p]
    return parts if tung_dong else '; '.join(parts)


def noi_ghi(trich, toi_da=2):
    """'trang X, mục Y' cho các câu nguồn của chi tiết lấy từ bảng câu đồng nhắc (bỏ ngoặc kép trong tên trang / mục để bộ định dạng
    câu trả lời không đổi dấu)."""
    bo = lambda v: re.sub(r'["“”«»]', '', str(v)).strip()
    ds = [f'trang {bo(t)}, mục {bo(m.split(" > ")[-1])}' for _, t, m in trich[:toi_da]]
    return '; '.join(ds) + (f' và {len(trich) - toi_da} chỗ khác' if len(trich) > toi_da else '')


def cau_thieu(ten, cau):
    nhan = CAT.CHI_TIET_TEN.get(ten, (ten,))[0]
    from app import domain as DOM_
    if DOM_.INTL:   # nói như người kể chuyện, không nhắc «nguồn»
        return f'mình mới biết {cau}, còn {nhan} thì chưa rõ'
    return f'nguồn chỉ ghi {cau}, chưa ghi {nhan} cụ thể'


def ban_ghi(x):
    """Bản ghi gọn để đẩy vào ngăn bằng chứng (dùng cho câu hỏi tiếp về một chi tiết)."""
    return {'khoa': x.get('khoa'), 'a': x['nguon'], 'b': x['dich'], 'ct': x.get('ct') or {},
            'canh': [{'rel': e['rel'], 's': e.get('s')} for e in x.get('edges') or []]}
