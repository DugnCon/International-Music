from app import domain as DOM
import json
import os
import re
import sqlite3
import unicodedata
from collections import defaultdict
from app.nlu import relation_meaning as RM
LD = {}
TYPE = {'NGUOI': 'người', 'NHOM_NHAC': 'nhóm nhạc', 'DONG_NHAC': 'thể loại', 'BAI_HAT': 'bài hát', 'ALBUM': 'album', 'CONG_TY': 'công ty', 'GIAI_THUONG': 'giải thưởng', 'CUOC_THI': 'cuộc thi', 'TIET_MUC': 'tiết mục'}
JOB = {'CA_SI': 'ca sĩ', 'NHAC_SI': 'nhạc sĩ', 'RAPPER': 'rapper', 'NHA_SAN_XUAT': 'nhà sản xuất', 'NHAC_CONG': 'nhạc công', 'DIEN_VIEN': 'diễn viên', 'THI_SINH': 'thí sinh', 'DJ': 'DJ'}
THEY_GENRE = {'Trữ tình / Bolero': ['Nhạc vàng', 'Bolero', 'Nhạc trữ tình'], 'Tình khúc / Tiền chiến': ['Tình khúc 1954–1975', 'Nhạc tiền chiến', 'Nhạc phản chiến', 'Tân nhạc', 'Nhạc tình', 'Nhạc hải ngoại'], 'Nhạc đỏ / thiếu nhi': ['Nhạc đỏ', 'Hành khúc', 'Nhạc thiếu nhi'], 'Dân tộc / truyền thống': ['Dân ca', 'Nhạc dân tộc', 'Cải lương', 'Tân cổ giao duyên', 'Ca trù', 'Dân gian đương đại', 'World music'], 'Cổ điển / thính phòng': ['Nhạc giao hưởng', 'Opera', 'Nhạc thính phòng', 'Classical crossover', 'Nhạc cổ điển', 'Thánh ca', 'New age', 'Nhạc kịch', 'Nhạc phim'], 'Pop / V-pop': ['V-pop', 'Pop', 'Nhạc trẻ', 'Ballad', 'Nhạc nhẹ', 'Dance', 'Dance-pop', 'J-pop', 'K-pop', 'Nhạc Hoa lời Việt', 'Acoustic', 'Electropop', 'Synth-pop'], 'Rock / Metal / Indie': ['Rock', 'Pop rock', 'Metal', 'Indie', 'Lo-fi'], 'R&B / Soul / Jazz': ['R&B', 'Soul', 'Funk', 'Jazz', 'Blues', 'Country', 'Reggae'], 'Hip hop': ['Hip hop', 'Trap'], 'Điện tử': ['EDM', 'Nhạc điện tử']}
TYPE['NGHE_SI'] = 'nghệ sĩ'

def strip_accents(s):
    s = unicodedata.normalize('NFD', s or '')
    return unicodedata.normalize('NFC', ''.join((c for c in s if unicodedata.category(c) != 'Mn'))).replace('đ', 'd').replace('Đ', 'D')

def base_name(name_val):
    return re.sub('\\s*\\(.*\\)$', '', name_val or '')

def _year(s):
    m = re.search('(1[89]\\d\\d|20\\d\\d)', s or '')
    return int(m.group(1)) if m else None

def _activity(s):
    if not s:
        return (None, None, None)
    ys = [int(y) for y in re.findall('(1[89]\\d\\d|20\\d\\d)', s)]
    this = bool(re.search('(?i)nay|hiện tại|present', s)) or bool(re.search('(?:1[89]\\d\\d|20\\d\\d)\\s*[-–—]\\s*[;,.]?\\s*$', s.strip()))
    return (min(ys) if ys else None, None if this else max(ys) if ys else None, True if this else False if ys else None)

def _attr(n, *k):
    for x in k:
        v = (n.get('tt') or {}).get(x)
        if v:
            return (v, x)
    return (None, None)

def a_birth_year(n):
    v, _ = _attr(n, 'ngay_sinh')
    return (_year(v), 'ngày sinh trong hộp thông tin') if _year(v) else None

def a_death_year(n):
    v, _ = _attr(n, 'ngay_mat')
    return (_year(v), 'ngày mất trong hộp thông tin') if _year(v) else None

def a_place(n):
    v, k = _attr(n, 'que_quan', 'noi_sinh', 'que_the_loai')
    return (v, {'que_quan': 'quê quán', 'noi_sinh': 'nơi sinh', 'que_the_loai': 'thể loại trang'}[k] + ' trong hộp thông tin' if k != 'que_the_loai' else 'thể loại trang') if v else None

def a_founded_year(n):
    ys = sorted({int(m.group(1)) for c in n.get('cat') or [] for m in [re.search('(?:thành lập|[Kk]hởi đầu) năm (\\d{4})', c)] if m})
    return (ys[0], 'thể loại trang «' + n['name'] + '»') if ys else None

def _other(n, *tmpl):
    for k, v in ((n.get('tt') or {}).get('_khac') or {}).items():
        if any((re.search(m, k, re.I) for m in tmpl)) and v:
            return str(v)
    for k, v in (n.get('khac') or {}).items():
        if any((re.search(m, k, re.I) for m in tmpl)) and v:
            return str(v)
    return None

def a_founded_year_ib(n):
    v = _other(n, 'thành lập$|^founded|^foundation|^formation|năm thành lập')
    return (_year(v), f'«{v[:40]}» trong hộp thông tin') if v and _year(v) else None

def a_release_year(n):
    return a_founded_year(n) or a_founded_year_ib(n) or (lambda x: (x[0], 'năm bắt đầu hoạt động – ' + x[1]) if x else None)(a_start(n))

def a_founder(n):
    v = _other(n, 'người (?:thành|sáng) lập|^founder')
    return (v, 'người sáng lập trong hộp thông tin') if v else None

def a_family(n):
    g = base_name(n['name'])
    return (LD['G2HO'][g], 'bảng nhóm thể loại của dự án') if g in LD.get('G2HO', {}) else None

def a_disband_year(n):
    ys = sorted({int(m.group(1)) for c in n.get('cat') or [] for m in [re.search('(?:giải thể|tan rã|[Cc]hấm dứt) năm (\\d{4})', c)] if m})
    return (ys[-1], 'thể loại trang «' + n['name'] + '»') if ys else None

def a_active_years(n):
    v, _ = _attr(n, 'nam_hoat_dong')
    return (v, 'năm hoạt động trong hộp thông tin') if v else None

def a_start(n):
    v, _ = _attr(n, 'nam_hoat_dong')
    d, _, _ = _activity(v)
    return (d, f'năm hoạt động «{v}» trong hộp thông tin') if d else None

def a_end(n):
    v, _ = _attr(n, 'nam_hoat_dong')
    _, c, _ = _activity(v)
    return (c, f'năm hoạt động «{v}» trong hộp thông tin') if c else None

def a_still_active(n):
    v, _ = _attr(n, 'nam_hoat_dong')
    _, _, child = _activity(v)
    return (child, f'năm hoạt động «{v}» trong hộp thông tin') if child is not None else None

def a_gender(n):
    c = ' '.join(n.get('cat') or []).lower()
    g = 'nữ' if re.search('nhóm nhạc nữ|ban nhạc nữ|girl group|\\bnữ (?:ca sĩ|nhạc sĩ|nghệ sĩ|rapper|diễn viên|người mẫu|dj)|(?:ca sĩ|nghệ sĩ) nữ', c) else 'nam' if re.search('nhóm nhạc nam|ban nhạc nam|boyband|boy band|\\bnam (?:ca sĩ|nhạc sĩ|nghệ sĩ|rapper|diễn viên|người mẫu|dj)|(?:ca sĩ|nghệ sĩ) nam', c) else None
    return (g, 'thể loại trang') if g else None

def a_label(n):
    v, _ = _attr(n, 'hang')
    return (v, 'hãng đĩa trong hộp thông tin') if v else None

def a_recorded_genre(n):
    v, _ = _attr(n, 'the_loai')
    return (v, 'thể loại trong hộp thông tin') if v else None

def a_connectivity(n):
    return (round(n.get('pr') or 0, 4), 'mức độ kết nối trong mạng quan hệ (tính từ đồ thị)')
ATTRIBUTE = {'nam_sinh': ('năm sinh', {'NGUOI'}, a_birth_year), 'nam_mat': ('năm mất', {'NGUOI'}, a_death_year), 'noi': ('quê / nơi sinh / nơi xuất thân', {'NGUOI', 'NHOM_NHAC'}, a_place), 'nam_thanh_lap': ('năm thành lập', {'NHOM_NHAC', 'CONG_TY'}, lambda n: a_founded_year(n) or a_founded_year_ib(n)), 'nam_ra_doi': ('năm ra đời (thành lập, không có thì năm bắt đầu hoạt động)', {'NHOM_NHAC', 'CONG_TY'}, a_release_year), 'nguoi_sang_lap': ('người sáng lập', {'NHOM_NHAC', 'CONG_TY'}, a_founder), 'ho': ('họ thể loại', {'DONG_NHAC'}, a_family), 'nam_giai_the': ('năm giải thể / tan rã', {'NHOM_NHAC', 'CONG_TY'}, a_disband_year), 'nam_hoat_dong': ('các năm hoạt động', {'NGUOI', 'NHOM_NHAC'}, a_active_years), 'nam_bat_dau_hoat_dong': ('năm bắt đầu hoạt động', {'NGUOI', 'NHOM_NHAC'}, a_start), 'nam_ket_thuc_hoat_dong': ('năm ngừng hoạt động', {'NGUOI', 'NHOM_NHAC'}, a_end), 'con_hoat_dong': ('còn hoạt động', {'NGUOI', 'NHOM_NHAC'}, a_still_active), 'gioi': ('nam / nữ', {'NHOM_NHAC', 'NGUOI'}, a_gender), 'hang': ('hãng đĩa / công ty', {'NGUOI', 'NHOM_NHAC'}, a_label), 'the_loai_ghi': ('thể loại ghi nguyên văn', {'NGUOI', 'NHOM_NHAC'}, a_recorded_genre), 'muc_ket_noi': ('mức độ kết nối trong mạng', set(TYPE), a_connectivity)}

def attribute(nid, name_val):
    n = LD['node'].get(nid)
    if not n or name_val not in ATTRIBUTE:
        return None
    return ATTRIBUTE[name_val][2](n)
TYPE_COUNT = {'NGUOI', 'NHOM_NHAC'}

def neighbors(nid, meaning, direction=None):
    out = []
    for t, d in RM.MEANING[meaning][1]:
        if direction and d != '~' and (d != direction):
            continue
        for k in ((t, '>'), (t, '<')) if d == '~' else ((t, d),):
            out += LD['adj'][k].get(nid, [])
    return out

def link_two_types(type_a, type_b):
    out = []
    for yn, (_, L) in RM.MEANING.items():
        for direction in ('>', '<'):
            c = 0
            for t, d in L:
                if d != '~' and d != direction:
                    continue
                c += LD['dem_sig'].get((t, direction if d != '~' else '>', type_a, type_b), 0) + (LD['dem_sig'].get((t, '<', type_a, type_b), 0) if d == '~' else 0)
            if c:
                out.append((c, yn, direction))
    return [(yn, ch) for c, yn, ch in sorted(out, reverse=True)]

def build(q, root, tt):
    nodes = q('MATCH (n:Entity) RETURN n.node_id AS id, n.name AS name, n.type AS type, coalesce(n.subtypes, []) AS st, n.aliases AS al, coalesce(n.pagerank, 0) AS pr, n.page_id AS pid, properties(n) AS p')
    db = sqlite3.connect(f'file:{root}/data/viwiki.sqlite?mode=ro', uri=True, check_same_thread=False) if os.path.exists(f'{root}/data/viwiki.sqlite') else None
    tl_json = os.path.join(root, 'app/data/the_loai_trang.json')
    if os.path.exists(tl_json):
        tl = json.load(open(tl_json))
        genre = lambda pid: tl.get(str(pid)) or []
    elif db is not None:

        def genre(pid):
            row = db.execute('SELECT categories FROM pages WHERE page_id=?', (int(pid),)).fetchone()
            return json.loads(row[0]) if row and row[0] else []
    else:
        genre = lambda pid: []
    node = {}
    for r in nodes:
        p = r.pop('p')
        t = dict(tt.get(r['id']) or {})
        for k, v in p.items():
            if k.startswith('tt_') and v and (k[3:] not in t) and (k != 'tt_khac'):
                t[k[3:]] = v
        r['tt'] = t
        if r['type'] in ('NHOM_NHAC', 'DONG_NHAC', 'NGUOI', 'CONG_TY') and r['pid']:
            r['cat'] = genre(r['pid'])
        try:
            r['khac'] = json.loads(p.get('tt_khac') or '{}')
        except Exception:
            r['khac'] = {}
        node[r['id']] = r
    adj = defaultdict(lambda: defaultdict(list))
    sig, tally = (defaultdict(set), defaultdict(int))
    # đồ thị quốc tế: năm của cạnh ghi ở nam / year / tu_nam / tu (năm vào nhóm, năm ký hãng …) → gộp vào 'nam' để lọc / so theo năm
    nam_ = ', coalesce(r.nam, r.year, r.tu_nam, r.tu) AS nam' if DOM.INTL else ''   # nhạc Việt: giữ nguyên truy vấn cũ
    for e in q('MATCH (a:Entity)-[r]->(b:Entity) RETURN a.node_id AS s, b.node_id AS t, type(r) AS rel, r.bai AS bai, r.trang_thai AS tt, r.provenance_json AS prov, coalesce(r.evidence, r.trich) AS trich, r.hinh_thuc AS hf, properties(r).thu_hang AS th, r.lan_json AS lan' + nam_):
        a, b = (node.get(e['s']), node.get(e['t']))
        if not a or not b:
            continue
        adj[e['rel'], '>'][e['s']].append((e['t'], e))
        adj[e['rel'], '<'][e['t']].append((e['s'], e))
        sig[e['rel'], '>'].add(b['type'])
        sig[e['rel'], '<'].add(a['type'])
        tally[e['rel'], '>', a['type'], b['type']] += 1
        tally[e['rel'], '<', b['type'], a['type']] += 1
    LD.update(node=node, adj=adj, sig=sig, dem_sig=tally, db=db, G2HO={g: h for h, gs in THEY_GENRE.items() for g in gs})
    return LD
