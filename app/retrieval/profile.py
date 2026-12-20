import json
import os
import re
from app.core import dialogue as DLG
D = DLG.D
_JOIN_WORD = None
W = {'năm sinh': (2.0, -3.0), 'năm mất': (2.0, -3.0), 'nơi sinh / quê': (1.5, -1.5), 'nghề': (0.5, -0.5), 'giới tính': (0.3, -2.0), 'năm sự kiện': (0.5, 0.0), 'người liên quan': (2.0, 0.0)}
JOB = {'ca sĩ': 'CA_SI', 'ca si': 'CA_SI', 'nhạc sĩ': 'NHAC_SI', 'nhac si': 'NHAC_SI', 'rapper': 'RAPPER', 'nhà sản xuất': 'NHA_SAN_XUAT', 'nhạc công': 'NHAC_CONG', 'diễn viên': 'DIEN_VIEN', 'người mẫu': 'NGUOI_MAU', 'danh hài': 'DANH_HAI', 'mc': 'MC'}
JOB_VI = {'CA_SI': 'ca sĩ', 'NHAC_SI': 'nhạc sĩ', 'RAPPER': 'rapper', 'NHA_SAN_XUAT': 'nhà sản xuất', 'NHAC_CONG': 'nhạc công', 'DIEN_VIEN': 'diễn viên', 'NGUOI_MAU': 'người mẫu', 'DANH_HAI': 'danh hài', 'MC': 'MC', 'NGHE_SI': 'nghệ sĩ'}
PREPOSITION = {'anh': 'nam', 'ông': 'nam', 'chàng': 'nam', 'chú': 'nam', 'chị': 'nu', 'cô': 'nu', 'bà': 'nu', 'nàng': 'nu'}

def year_of(s):
    m = re.search('(?<!\\d)(1[89]\\d\\d|20[0-3]\\d)(?!\\d)', str(s or ''))
    return int(m.group(1)) if m else None

def _unaccent(s):
    return DLG.strip_accents(DLG.canon(s or ''))

def _place(s):
    out = set()
    for p in re.split('[,;()]', str(s or '')):
        w = re.sub('\\s*\\b(?:viet nam|vietnam|nay la.*)$', '', _unaccent(p)).strip()
        w = re.sub('^(?:thi xa|thanh pho|tp|tinh|huyen|quan|xa|phuong|lang)\\s+', '', w).strip()
        if len(w) > 2:
            out.add(w)
    return out

def _same_place(a, b):
    return any((x == y or re.search(f'(?<!\\w){re.escape(x)}(?!\\w)', y) or re.search(f'(?<!\\w){re.escape(y)}(?!\\w)', x) for x in a for y in b))

def gender(i):
    return DLG.NCTX.GENDER.get(i)

def place_words():
    global _JOIN_WORD
    if _JOIN_WORD is None:
        _JOIN_WORD = set()
        for tt in (D.get('TT') or {}).values():
            _JOIN_WORD |= _place(tt.get('noi_sinh')) | _place(tt.get('que_quan'))
        _JOIN_WORD = {w for w in _JOIN_WORD if 3 <= len(w) <= 30}
    return _JOIN_WORD

def profile(i):
    tt = (D.get('TT') or {}).get(i) or {}
    n = D['node'].get(i) or {}
    hs = {'năm sinh': year_of(tt.get('ngay_sinh')) or year_of((re.search('\\((?:[^)]*\\bsinh\\s+)(\\d{4})', n.get('name') or '') or [None, None])[1]), 'năm mất': year_of(tt.get('ngay_mat')), 'nơi sinh / quê': _place(tt.get('noi_sinh')) | _place(tt.get('que_quan')), '_noi_sinh': _place(tt.get('noi_sinh')), '_que': _place(tt.get('que_quan')) | _place(tt.get('que_the_loai')), 'nghề': set(n.get('subtypes') or []) | {code for word, code in JOB.items() if re.search(f'(?i)(?<!\\w){re.escape(word)}(?!\\w)', str(tt.get('nghe_nghiep') or ''))}, 'giới tính': gender(i), 'năm sự kiện': set(), 'người liên quan': set(), '_gia_tri': {'năm sinh': tt.get('ngay_sinh'), 'năm mất': tt.get('ngay_mat'), 'nơi sinh / quê': '; '.join((x for x in (f'sinh ở {tt['noi_sinh']}' if tt.get('noi_sinh') else '', f'quê {tt['que_quan']}' if tt.get('que_quan') else '') if x)) or None}}
    if D.get('q'):
        rs = D['q']('MATCH (a:Entity {node_id:$i})-[e]-(b) RETURN b.node_id AS b, properties(e) AS p', i=i) or []
        for r in rs:
            hs['người liên quan'].add(r['b'])
            p_ = r.get('p') or {}
            for y in (p_.get('nam_phat_hanh'), p_.get('nam_bieu_dien'), p_.get('nam')):
                if year_of(y):
                    hs['năm sự kiện'].add(year_of(y))
            for y in re.findall('"nam":\\s*(\\d{4})', str(p_.get('lan') or '')):
                hs['năm sự kiện'].add(int(y))
    return hs
ORIG_JOIN = {}

def places_in(q, m=None):
    tk = re.findall('[\\w\\-]+', q or '')
    name_stats = set(re.findall('[\\w\\-]+', ' '.join([m or ''] + DLG.find_mentions(q or ''))))
    tv = place_words()
    out = set()
    ORIG_JOIN.clear()
    for a in range(len(tk)):
        if not tk[a][:1].isupper() or tk[a] in name_stats:
            continue
        for b in range(min(len(tk), a + 5), a, -1):
            w = _unaccent(' '.join(tk[a:b]))
            if w in tv:
                out.add(w)
                ORIG_JOIN[w] = ' '.join(tk[a:b])
                break
    return out

def claims_in(q, m=None, other_ids=()):
    qb = _unaccent(q)
    name_b = _unaccent(m) if m else ''
    qb_drop_name = qb.replace(name_b, ' ') if name_b else qb
    y = {'năm sinh': None, 'năm mất': None, 'năm': [], 'nơi sinh / quê': set(), 'nghề': set(), 'giới tính': None, 'người liên quan': set(other_ids)}
    for mm in re.finditer('(?<!\\d)(1[89]\\d\\d|20[0-3]\\d)(?!\\d)', qb_drop_name):
        before = qb_drop_name[max(0, mm.start() - 22):mm.start()]
        if re.search('\\b(?:sinh|sanh|ra doi|tuoi)\\b[^\\d]*$', before):
            y['năm sinh'] = int(mm.group(1))
        elif re.search('\\b(?:mat|qua doi|tu tran|tat)\\b[^\\d]*$', before):
            y['năm mất'] = int(mm.group(1))
        elif not re.search('\\b(?:truoc|sau|tu|den)\\s+(?:nam\\s+)?$', before):
            y['năm'].append(int(mm.group(1)))
    y['nơi sinh / quê'] = places_in(q, m)
    y['_noi_loai'] = None
    if y['nơi sinh / quê']:
        w0 = next(iter(y['nơi sinh / quê']))
        orig_ = ORIG_JOIN.get(w0, w0)
        before = q[:max(0, q.find(orig_))].lower()[-25:]
        y['_noi_loai'] = 'sinh' if re.search('sinh(?: ra)?\\s*(?:ở|tại)?\\s*$', before) else 'que' if re.search('(?:quê(?: quán| gốc)?|gốc)\\s*(?:ở|tại|là)?\\s*$', before) else None
    if m:
        for word, code in JOB.items():
            if re.search(f'(?i)(?<!\\w){re.escape(word)}\\s+{re.escape(m)}', q) or re.search(f'(?i){re.escape(m)}\\s+(?:có )?(?:phải )?(?:là|làm)\\s+(?:một\\s+)?(?:nữ\\s+|nam\\s+)?{re.escape(word)}(?!\\w)', q):
                y['nghề'].add(code)
        g = re.search(f'(?i)(?<!\\w)({'|'.join(PREPOSITION)})\\s+{re.escape(m)}', q)
        if g:
            y['giới tính'] = PREPOSITION[g.group(1).lower()]
    return y

def match_count(y, hs):
    matching, mt, score_ = ([], [], 0.0)
    gt = hs.get('_gia_tri', {})
    for f in ('năm sinh', 'năm mất'):
        if y.get(f) and hs.get(f):
            ok = y[f] == hs[f]
            (matching if ok else mt).append((f, y[f], gt.get(f) or hs[f]))
            score_ += W[f][0 if ok else 1]
    for n in y.get('năm', []):
        if hs.get('năm sinh') == n:
            matching.append(('năm sinh', n, gt.get('năm sinh') or n))
            score_ += W['năm sinh'][0]
        elif n in hs.get('năm sự kiện', ()):
            matching.append(('năm sự kiện', n, n))
            score_ += W['năm sự kiện'][0]
    type_join = y.get('_noi_loai')
    set_ = hs.get('_noi_sinh') if type_join == 'sinh' and hs.get('_noi_sinh') else hs.get('_que') if type_join == 'que' and hs.get('_que') else hs.get('nơi sinh / quê')
    if y.get('nơi sinh / quê') and set_:
        ok = _same_place(y['nơi sinh / quê'], set_)
        f_ = {'sinh': 'nơi sinh', 'que': 'quê'}.get(type_join, 'nơi sinh / quê')
        (matching if ok else mt).append((f_, ', '.join(sorted((ORIG_JOIN.get(w, w) for w in y['nơi sinh / quê']))), gt.get('nơi sinh / quê')))
        score_ += W['nơi sinh / quê'][0 if ok else 1]
    if y.get('nghề') and hs.get('nghề'):
        ok = bool(y['nghề'] & hs['nghề'])
        vi = lambda xs: ', '.join(sorted((JOB_VI.get(x, x.lower()) for x in xs)))
        (matching if ok else mt).append(('nghề', vi(y['nghề']), vi(hs['nghề'])))
        score_ += W['nghề'][0 if ok else 1]
    if y.get('giới tính') and hs.get('giới tính'):
        ok = y['giới tính'] == hs['giới tính']
        (matching if ok else mt).append(('giới tính', y['giới tính'], hs['giới tính']))
        score_ += W['giới tính'][0 if ok else 1]
    lq = set(y.get('người liên quan') or ())
    if lq and hs.get('người liên quan') is not None:
        shared = lq & hs['người liên quan']
        jac_lq = len(shared) / len(lq)
        if shared:
            matching.append(('người liên quan', len(shared), len(lq)))
        score_ += W['người liên quan'][0] * jac_lq
    num = len(matching) + len(mt)
    return {'diem': round(score_, 2), 'khop': matching, 'mau_thuan': mt, 'jaccard': round(len(matching) / num, 2) if num else None}

def pick_by_description(q, m, sat, other_ids=(), var=1.0):
    y = claims_in(q, m, other_ids)
    has_desc = bool(y['năm sinh'] or y['năm mất'] or y['năm'] or y['nơi sinh / quê'] or y['nghề'] or y['giới tính'] or y['người liên quan'])
    kq = {i: match_count(y, profile(i)) for i in sat[:12]} if has_desc else {}
    if kq:
        arrange = sorted(kq, key=lambda i: -kq[i]['diem'])
        if kq[arrange[0]]['diem'] > 0 and (len(arrange) == 1 or kq[arrange[0]]['diem'] - kq[arrange[1]]['diem'] >= var):
            return (arrange[0], kq)
    from app.retrieval import vector_client
    if not vector_client.enabled() or not vector_client.description_context(q, m):
        return (None, kq)
    cs = vector_client.candidate_scores(q, m, sat[:12])
    if not cs:
        return (None, kq)
    ph = vector_client.vector_boost(cs)
    total = {i: (kq[i]['diem'] if i in kq else 0.0) + ph.get(i, -1.0) for i in sat[:12]}
    arrange = sorted(total, key=lambda i: -total[i])
    for i in sat[:12]:
        kq.setdefault(i, {'diem': 0.0, 'khop': [], 'mau_thuan': []})['vec'] = round(cs.get(i, 0), 3)
    if len(arrange) >= 2 and total[arrange[0]] - total[arrange[1]] >= var and (kq[arrange[0]]['diem'] >= max((v['diem'] for v in kq.values()))):
        return (arrange[0], kq)
    return (None, kq)
NAME_DT = {'năm sinh': 'sinh năm', 'năm mất': 'mất năm', 'nơi sinh / quê': 'sinh / quê ở', 'nơi sinh': 'sinh ở', 'quê': 'quê ở', 'nghề': 'là', 'giới tính': 'giới tính'}

RE_CONFIRM_END = re.compile(r'(?i)(?:phải không|đúng không|có phải không|phải chăng|(?<!\w)(?:à|mà|chứ|hả|nhỉ))\W*$')


def assertive_part(q):
    from app.nlu import question_frame as QF
    keep = []
    for m in re.finditer(r'[^?.!]+[?.!]*', q or ''):
        c = m.group(0).strip()
        if not c:
            continue
        if RE_CONFIRM_END.search(c):
            keep.append(c)
        elif not c.endswith('?') and not QF.RE_WH_WORD.search(c) and not re.search(r'(?i)(?<!\w)(?:không|chưa)\W*$', c):
            keep.append(c)
    return ' '.join(keep)


def rebut(q, pick, ms=()):
    text_line, vet = ([], {})
    q = assertive_part(q)
    if not q:
        return (text_line, vet)
    for i in pick[:2]:
        n = D['node'].get(i) or {}
        if n.get('type') not in ('NGUOI', 'NHOM_NHAC'):
            continue
        name_ = DLG.orig(n.get('name') or '')
        m = next((x for x in ms if _unaccent(x) and _unaccent(x) in _unaccent(name_)), name_)
        y = claims_in(q, m, [j for j in pick if j != i])
        y['người liên quan'] = set()
        kq = match_count(y, profile(i))
        if not (kq['khop'] or kq['mau_thuan']):
            continue
        vet[name_] = kq
        for f, a, b in kq['mau_thuan']:
            text_line.append(f'KIỂM CHỨNG: người dùng nói {name_} {NAME_DT.get(f, f)} {a} – CHƯA ĐÚNG; đúng là: {b}. Phải nói nhẹ nhàng là chưa đúng và nêu giá trị đúng.')
        for f, a, b in kq['khop']:
            if f in NAME_DT and f != 'giới tính':
                text_line.append(f'KIỂM CHỨNG: người dùng nói {name_} {NAME_DT[f]} {a} – ĐÚNG ({b}).')
    return (text_line, vet)

def address_term(i):
    n = D['node'].get(i) or {}
    if n.get('type') == 'NHOM_NHAC':
        return 'nhóm'
    if n.get('type') != 'NGUOI':
        return None
    g = gender(i)
    tt = (D.get('TT') or {}).get(i) or {}
    ns = year_of(tt.get('ngay_sinh'))
    if not g:
        return None
    fake = ns is not None and ns < 1960 or (ns is None and bool(tt.get('ngay_mat')))
    return ('ông' if fake else 'anh') if g == 'nam' else 'bà' if fake else 'chị'
