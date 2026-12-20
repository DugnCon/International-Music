import json
import math
import os
import re
from collections import Counter
from pathlib import Path
from app.core import dialogue as DLG
from app.nlu import info_tiers as TIERS
D = DLG.D
QH = {k: v for k, v in json.loads((Path(__file__).parent.parent / 'data' / 'quan_he_mo_ta.json').read_text()).items() if not k.startswith('_')}
_QH_INTL = Path(__file__).parent.parent / 'data' / 'quan_he_mo_ta_intl.json'
if os.environ.get('APP_DOMAIN') == 'intl' and _QH_INTL.exists():
    # lớp phủ quốc tế: các quan hệ / thuộc tính chỉ đồ thị quốc tế có (TRUYEN_CAM_HUNG, TRANH_CHAP_HANG, …) và cách nói sửa cho intl
    QH.update({k: v for k, v in json.loads(_QH_INTL.read_text()).items() if not k.startswith('_')})
ATTR_COLUMN = {'ngay_sinh': 'tt_ngay_sinh', 'noi_sinh': 'tt_noi_sinh', 'que_quan': 'tt_que_quan', 'ten_khai_sinh': 'tt_ten_khai_sinh', 'nghe_nghiep': 'tt_nghe_nghiep', 'nam_hoat_dong': 'tt_nam_hoat_dong'}

def _expand(p, after=0):
    p = p.replace('\\b', '')

    def split_outer(x):
        out, pair, cur = ([], 0, '')
        for ch in x:
            if ch == '(':
                pair += 1
            elif ch == ')':
                pair -= 1
            if ch == '|' and pair == 0:
                out.append(cur)
                cur = ''
            else:
                cur += ch
        return out + [cur]
    kq = []
    for a in split_outer(p):
        m = re.search('\\(\\?:([^()]*)\\)(\\??)', a)
        if not m or after > 3:
            kq.append(re.sub('[()?:\\\\]', '', a))
            continue
        choose = m.group(1).split('|') + ([''] if m.group(2) else [])
        for l_ in choose:
            kq += _expand(a[:m.start()] + l_ + a[m.end():], after + 1)
    return [re.sub('\\s+', ' ', x).strip() for x in kq if x.strip()]
for _k, _v in DLG.TT_YN.items():
    if _k in QH or not _v[1] or _k == 'tieu_su':
        continue
    QH[_k] = {'loai': 'thuoc_tinh', 'chu_the': ['NGUOI', 'NHOM_NHAC'], 'cach_noi': _expand(_v[2]) + [_v[0]], 'truong': list(_v[1])}
ATTR_COLUMN.update({k: [f'tt_{f}' for f in v['truong']] for k, v in QH.items() if v.get('truong')})
A, B, C, DD, E = (1.0, 1.0, 0.6, 0.4, 0.8)
USE = set('ai gì nào nào không ko k chưa có là của và với thì mà nhỉ nhé nha ạ à ơi vậy thế còn đi bạn mình cho hỏi biết những các một được bao nhiêu mấy đâu sao như nào hả hở chứ đó này kia ấy rồi r v vs'.split())
USE = {DLG.strip_accents(w) for w in USE}

def constraints_of(q):
    k = DLG.canon(q)
    r = {}
    if (m := re.search('\\b(19|20)\\d\\d\\b', k)):
        r['nam'] = m.group(0)
    if (m := re.search('mùa\\s*(\\d+)', k)):
        r['mua'] = m.group(1)
    for x, v in (('quán quân', 'quan_quan'), ('á quân', 'a_quan'), ('vô địch', 'quan_quan'), ('về nhất', 'quan_quan')):
        if x in k:
            r['hang'] = v
    for x, v in (('hlv', 'hlv'), ('huấn luyện', 'hlv'), ('giám khảo', 'giam_khao'), ('ghế nóng', 'giam_khao'), ('thí sinh', 'thi_sinh')):
        if x in k:
            r['vai_tro'] = v
    return r


PLACE_PREFIX = re.compile(r'^(?:thành phố|tp\.?|tỉnh|thị xã|thị trấn|quận|huyện|xã|phường|làng)\s+', re.I)
NGHE_ALIAS = {'ca si': 'ca sĩ', 'nhac si': 'nhạc sĩ', 'nghe si': 'nghệ sĩ', 'nha san xuat': 'nhà sản xuất', 'rapper': 'rapper'}


def _plain(t):
    return DLG.strip_accents(DLG.canon(str(t or '').replace('_', ' '))).strip()


def place_parts(text):
    parts = []
    for p in re.split(r'[,;()/]|\s+-\s+', str(text or '')):
        p = PLACE_PREFIX.sub('', p.strip()).strip(' .')
        if p and not re.fullmatch(r'[\d\s]+', p):
            parts.append(p)
    return parts


def value_index():
    if '_gia_tri_idx' in D:
        return D['_gia_tri_idx']
    idx = {'nghe': {}, 'dong_nhac': {}, 'noi': {}}
    for r in D['q']("MATCH (n:Entity) WHERE n.tt_nghe_nghiep IS NOT NULL RETURN n.tt_nghe_nghiep AS v") or []:
        for p in re.split(r'[,;/]|\s+và\s+', str(r['v'] or '')):
            p = p.strip().lower()
            if 2 <= len(p) <= 40:
                idx['nghe'].setdefault(_plain(p), p)
    for r in D['q']("MATCH (g:Entity {type:'DONG_NHAC'}) RETURN g.node_id AS id, g.name AS name") or []:
        label = DLG.orig(r['name'])
        idx['dong_nhac'].setdefault(_plain(label), (r['id'], label))
    for r in D['q']("MATCH (n:Entity) WHERE n.type IN ['NGUOI','NHOM_NHAC'] RETURN n.tt_noi_sinh AS a, n.tt_que_the_loai AS b, n.tt_que_quan AS c, n.tt_noi_mat AS d") or []:
        for v in (r['a'], r['b'], r['c'], r['d']):
            for p in place_parts(v):
                idx['noi'].setdefault(_plain(p), p)
    D['_gia_tri_idx'] = idx
    return idx


def link_value(text, cats=('nghe', 'dong_nhac', 'noi')):
    t = re.sub(r'^(?:nhạc|dòng nhạc|thể loại|nghề)\s+', '', str(text or '').strip().lower().replace('_', ' '))
    k = _plain(t)
    k = _plain(NGHE_ALIAS.get(k, t))
    if not k:
        return None
    idx = value_index()
    for c in cats:
        v = idx[c].get(k)
        if v:
            return {'loai': c, 'khoa': k, 'nhan': v[1] if c == 'dong_nhac' else v, 'id': v[0] if c == 'dong_nhac' else None}
    try:
        from rapidfuzz import process, fuzz
    except Exception:
        return None
    for c in cats:
        m = process.extractOne(k, list(idx[c]), scorer=fuzz.ratio, score_cutoff=88) if len(k) >= 4 else None
        if m:
            v = idx[c][m[0]]
            return {'loai': c, 'khoa': m[0], 'nhan': v[1] if c == 'dong_nhac' else v, 'id': v[0] if c == 'dong_nhac' else None}
    return None


def genre_in_text(text):
    if not re.search(r'(?i)(?<!\w)(?:nhạc|dòng nhạc|thể loại)(?!\w)', text or ''):
        return None
    words = re.findall(r'[\w&\-]+', text or '')
    idx = value_index()['dong_nhac']
    for L in (4, 3, 2, 1):
        for i in range(len(words) - L + 1):
            k = _plain(' '.join(words[i:i + L]))
            if len(k) >= 3 and k in idx:
                return {'loai': 'dong_nhac', 'khoa': k, 'nhan': idx[k][1], 'id': idx[k][0]}
    return None


def place_match(query, values):
    q = _plain(PLACE_PREFIX.sub('', str(query or '').strip()))
    if not q:
        return False
    for v in values:
        for p in place_parts(v):
            if re.search(r'(?<!\w)' + re.escape(q) + r'(?!\w)', _plain(p)):
                return True
    return False


def nghe_match(label, value):
    k = _plain(label)
    return bool(k) and any(re.search(r'(?<!\w)' + re.escape(k) + r'(?!\w)', _plain(p)) for p in re.split(r'[,;/]', str(value or '')))
