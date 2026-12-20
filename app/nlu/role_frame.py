from app import domain as DOM
import json
import random
from pathlib import Path
import re
from app.nlu import type_nouns as TN

from app.core import dialogue as DLG
from app.nlu import relation_catalog as RC

D = DLG.D
PERSON = {'NGUOI', 'NHOM_NHAC'}
WORK = {'BAI_HAT', 'ALBUM', 'TIET_MUC'}

ROLE_KEYS = {
    'viet_cho': {'vai': ('nguoi_viet', 'nguoi_duoc_viet'), 'loai': (PERSON, PERSON), 'khoa': {'nguon': 'tac_gia', 'dich': 'viet_cho'},
                 'danh_tu': {'nguoi_viet': ('nhạc sĩ', 'người viết', 'tác giả', 'người sáng tác', 'nhạc'), 'nguoi_duoc_viet': ('ca sĩ', 'người hát', 'người được viết')},
                 'gioi_tu': {'cho': 'nguoi_duoc_viet', 'do': 'nguoi_viet', 'của': 'nguoi_viet'},
                 'noi': ('{A} viết bài cho {B}', '{A} sáng tác cho {B}', '{B} hát bài của {A}', '{B} hát nhạc của nhạc sĩ {A}', '{B} được {A} viết bài cho', 'bài do {A} viết được {B} hát')},
    'sang_tac_bai': {'vai': ('nguoi_viet', 'bai'), 'loai': (PERSON, {'BAI_HAT', 'TIET_MUC'}), 'khoa': {'nguon': 'tac_gia', 'dich': 'sang_tac_bai'},
                     'danh_tu': {'nguoi_viet': ('nhạc sĩ', 'người viết', 'tác giả', 'người sáng tác'), 'bai': tuple(TN.nouns('BAI_HAT'))},
                     'gioi_tu': {'của': 'nguoi_viet', 'do': 'nguoi_viet'}, 'chu_so_huu': {'BAI_HAT', 'TIET_MUC'},
                     'noi': ('{A} sáng tác / viết bài {B}', 'ai sáng tác / viết bài {B}', 'bài {B} của nhạc sĩ nào', 'bài {B} của ai', '{A} viết những bài nào')},
    'trinh_bay': {'vai': ('nguoi_hat', 'tac_pham'), 'loai': (PERSON, WORK), 'khoa': {'nguon': 'nguoi_hat', 'dich': 'tac_pham'},
                  'danh_tu': {'nguoi_hat': ('ca sĩ', 'người hát', 'người trình bày', 'người thể hiện'), 'tac_pham': tuple(TN.nouns('BAI_HAT', 'ALBUM', 'TIET_MUC'))},
                  'gioi_tu': {'do': 'nguoi_hat', 'của': 'nguoi_hat'}, 'chu_so_huu': {'ALBUM'},
                  'noi': ('{A} hát / trình bày {B}', '{B} do {A} hát', '{B} được {A} thể hiện', '{A} có những bài hát nào', 'ai hát bài {B}',
                          '{A} có những album nào', 'album {B} của ai', 'ai thực hiện / phát hành album {B}')},
    'hat_cung': {'vai': ('nguoi_1', 'nguoi_2'), 'loai': (PERSON, PERSON), 'doi_xung': True, 'khoa': {None: 'hat_cung'}, 'dap_an_phu': {'BAI_HAT'},
                 'danh_tu': {}, 'gioi_tu': {},
                 'noi': ('{A} song ca với {B}', '{A} hát chung / hát cùng / hợp ca với {B}', '{B} từng song ca cùng {A}')},
    'hop_tac': {'vai': ('ben_1', 'ben_2'), 'loai': (PERSON, PERSON), 'doi_xung': True, 'khoa': {None: 'hop_tac'}, 'noi_bo': True,
                'danh_tu': {}, 'gioi_tu': {},
                'noi': ('{A} có quan hệ hợp tác với {B} (ghi trong hồ sơ nghệ sĩ)',)},
    'dong_nghiep': {'vai': ('nguoi_1', 'nguoi_2'), 'loai': (PERSON, PERSON), 'doi_xung': True, 'khoa': {None: 'dong_nghiep'}, 'phep': 'lay_hop',
                    'danh_tu': {}, 'gioi_tu': {},
                    'noi': ('{A} hợp tác / làm việc / kết hợp với {B} (nói chung, không nói rõ là hát)', '{A} và {B} là đồng nghiệp')},
    'thay_tro': {'vai': ('thay', 'hoc_tro'), 'loai': ({'NGUOI'}, PERSON), 'khoa': {'nguon': 'thay', 'dich': 'hoc_tro'},
                 'danh_tu': {'thay': ('thầy', 'huấn luyện viên', 'hlv', 'cố vấn', 'người dìu dắt'), 'hoc_tro': ('học trò', 'thí sinh', 'trò')},
                 'gioi_tu': {},
                 'noi': ('{A} là thầy / HLV của {B}', '{B} là học trò của {A}', '{B} được {A} huấn luyện / dìu dắt', '{B} ở đội của {A}')},
    'thanh_vien': {'vai': ('thanh_vien', 'nhom'), 'loai': ({'NGUOI'}, {'NHOM_NHAC'}), 'khoa': {'nguon': 'nhom', 'dich': 'nhom', None: 'nhom'},
                   'danh_tu': {'thanh_vien': ('thành viên',), 'nhom': ('nhóm', 'ban nhạc', 'nhóm nhạc')},
                   'gioi_tu': {},
                   'noi': ('{A} là thành viên nhóm {B}', 'nhóm {B} gồm {A}', '{B} có những thành viên nào')},
    'cong_ty': {'vai': ('nghe_si', 'cong_ty'), 'loai': (PERSON, {'CONG_TY'}), 'khoa': {None: 'cong_ty'},
                'danh_tu': {'cong_ty': ('công ty', 'trung tâm', 'hãng') + (('hãng đĩa', 'hãng thu âm', 'label', 'công ty thu âm') if DOM.INTL else ())}, 'gioi_tu': {},
                'noi': ('{A} trực thuộc / ký hợp đồng với {B}', 'công ty {B} có những nghệ sĩ nào') + (('{A} ký với hãng đĩa / hãng thu âm nào',
                        'hãng đĩa {B} có những nghệ sĩ nào') if DOM.INTL else ())},
    'hang_dia': {'vai': ('nghe_si', 'hang_dia'), 'loai': (PERSON | WORK, {'CONG_TY'}), 'khoa': {None: 'hang_dia'},
                 'danh_tu': {'hang_dia': ('hãng đĩa', 'hãng')}, 'gioi_tu': {'qua': 'hang_dia'},
                 'noi': ('{A} phát hành qua hãng đĩa {B}',)},
    'giai': {'vai': ('nguoi_nhan', 'giai'), 'loai': (PERSON | WORK, {'GIAI_THUONG', 'CUOC_THI'}), 'khoa': {None: 'giai'},
             'danh_tu': {'giai': ('giải', 'giải thưởng'), 'nguoi_nhan': ('người đoạt', 'người nhận', 'chủ nhân')}, 'gioi_tu': {'cho': 'nguoi_nhan'},
             'noi': ('{A} đoạt / nhận / được trao / được đề cử giải {B}', 'giải {B} trao cho {A}', 'ai vô địch / quán quân {B}')},
    'cuoc_thi': {'vai': ('thi_sinh', 'cuoc_thi'), 'loai': (PERSON, {'CUOC_THI'}), 'khoa': {None: 'cuoc_thi'},
                 'danh_tu': {'cuoc_thi': ('cuộc thi', 'chương trình')}, 'gioi_tu': {},
                 'noi': ('{A} thi / tham gia / đạt giải cuộc thi {B}', 'ai tham gia {B}')},
    'vai_tro_cuoc_thi': {'vai': ('nguoi', 'cuoc_thi'), 'loai': (PERSON, {'CUOC_THI'}), 'khoa': {None: 'vai_tro_cuoc_thi'}, 'phep': 'rang_buoc_vai',
                         'danh_tu': {}, 'gioi_tu': {},
                         'noi': ('{A} làm giám khảo / HLV / cố vấn / thí sinh ở {B}',)},
    'dong_nhac': {'vai': ('nghe_si', 'dong_nhac'), 'loai': (PERSON | WORK, {'DONG_NHAC'}), 'khoa': {None: 'dong_nhac'},
                  'danh_tu': {'dong_nhac': ('dòng nhạc', 'thể loại')}, 'gioi_tu': {},
                  'noi': ('{A} hát / thuộc dòng nhạc {B}', 'ai hát dòng nhạc {B}')},
    'gia_dinh': {'vai': ('nguoi_1', 'nguoi_2'), 'loai': ({'NGUOI'}, {'NGUOI'}), 'doi_xung': True, 'khoa': {None: 'gia_dinh'},
                 'danh_tu': {}, 'gioi_tu': {},
                 'noi': ('{A} là người thân (bố, mẹ, anh, chị, em, vợ, chồng, con) của {B}',)},
    'san_xuat': {'vai': ('nha_san_xuat', 'san_pham'), 'loai': (PERSON, WORK | PERSON), 'khoa': {None: 'san_xuat'},
                 'danh_tu': {'nha_san_xuat': ('nhà sản xuất', 'producer')}, 'gioi_tu': {'cho': 'san_pham', 'do': 'nha_san_xuat'},
                 'noi': ('{A} sản xuất {B}', '{B} do {A} sản xuất') + (('{A} làm producer cho {B}', 'ai sản xuất cho ca sĩ {B}') if DOM.INTL else ())},
    'cung_nhom': {'vai': ('nguoi_1', 'nguoi_2'), 'loai': ({'NGUOI'}, {'NGUOI'}), 'doi_xung': True, 'khoa': {None: 'cung_nhom'},
                  'danh_tu': {}, 'gioi_tu': {},
                  'noi': ('{A} cùng nhóm nhạc với {B}', 'ai cùng nhóm với {A}', '{A} và {B} chung một nhóm', 'đồng đội trong nhóm của {A}')},
    'lam_chung_bai': {'vai': ('nguoi_1', 'nguoi_2'), 'loai': (PERSON, PERSON), 'doi_xung': True, 'dap_an': WORK, 'khoa': {None: 'tac_pham'}, 'phep': 'canh_giua',
                      'danh_tu': {}, 'gioi_tu': {},
                      'noi': ('{A} và {B} làm chung / có chung bài nào (viết, hát, sản xuất)', 'bài nào có cả {A} và {B}', '{A} hát bài gì của {B}', 'bài chung của {A} với {B}')},
    'album': {'vai': ('bai', 'album'), 'loai': ({'BAI_HAT'}, {'ALBUM'}), 'khoa': {None: 'album'},
              'danh_tu': {'album': ('album', 'đĩa')}, 'gioi_tu': {},
              'noi': ('bài {A} nằm trong album {B}', 'album {B} gồm bài {A}')},
    # Đồ thị quốc tế. TRUYEN_CAM_HUNG: A → B = A chịu ảnh hưởng từ B; ẩn số nguồn = người chịu ảnh hưởng, ẩn số đích = nguồn cảm hứng.
    'truyen_cam_hung': {'vai': ('nguoi_chiu_anh_huong', 'nguon_cam_hung'), 'loai': (PERSON, PERSON),
                        'khoa': {'nguon': 'truyen_cam_hung_cho', 'dich': 'anh_huong_tu'},
                        'danh_tu': {'nguon_cam_hung': ('thần tượng', 'nguồn cảm hứng', 'người truyền cảm hứng', 'hình mẫu'),
                                    'nguoi_chiu_anh_huong': ('người chịu ảnh hưởng', 'hậu bối', 'người kế thừa')},
                        'gioi_tu': {'từ': 'nguon_cam_hung', 'cho': 'nguoi_chiu_anh_huong', 'bởi': 'nguon_cam_hung',
                                    'đến': 'nguoi_chiu_anh_huong', 'tới': 'nguoi_chiu_anh_huong', 'lên': 'nguoi_chiu_anh_huong'},
                        'noi': ('{A} chịu ảnh hưởng từ {B}', '{A} lấy cảm hứng từ {B}', '{B} truyền cảm hứng cho {A}', '{A} coi {B} là thần tượng',
                                'ai ảnh hưởng tới {A}', '{B} ảnh hưởng đến những ai')},
    'tranh_chap_hang': {'vai': ('nghe_si', 'hang_dia'), 'loai': (PERSON, {'CONG_TY'}), 'khoa': {None: 'tranh_chap_hang'},
                        'danh_tu': {'hang_dia': ('hãng đĩa', 'hãng thu âm', 'hãng', 'label', 'công ty thu âm')}, 'gioi_tu': {'với': 'hang_dia'},
                        'noi': ('{A} tranh chấp / kiện / kiện tụng với hãng đĩa {B}', '{A} có tranh chấp bản quyền / hợp đồng với hãng nào',
                                'hãng {B} từng kiện nghệ sĩ nào')},
    'tach_nhom_solo': {'vai': ('nguoi_tach', 'nhom'), 'loai': ({'NGUOI'}, {'NHOM_NHAC'}), 'khoa': {None: 'tach_nhom_solo'},
                       'danh_tu': {'nhom': ('nhóm', 'ban nhạc', 'nhóm nhạc'), 'nguoi_tach': ('thành viên',)}, 'gioi_tu': {'khỏi': 'nhom'},
                       'noi': ('{A} tách / rời nhóm {B} để hát solo', '{A} rời nhóm đi solo khi nào', 'thành viên nào của {B} tách nhóm đi solo',
                               '{A} bắt đầu sự nghiệp solo sau khi rời {B}')},
    'lap_hang': {'vai': ('nguoi_lap', 'hang_dia'), 'loai': (PERSON, {'CONG_TY'}), 'khoa': {None: 'lap_hang'},
                 'danh_tu': {'hang_dia': ('hãng đĩa', 'hãng thu âm', 'hãng', 'label', 'công ty thu âm'), 'nguoi_lap': ('người sáng lập', 'nhà sáng lập')},
                 'gioi_tu': {},
                 'noi': ('{A} thành lập / sáng lập hãng đĩa {B}', '{A} lập hãng thu âm nào', 'ai sáng lập hãng {B}', '{A} mở label riêng năm nào')},
}
MEANING_TO_ROLE = {'tac_gia': 'viet_cho', 'viet_cho': 'viet_cho', 'sang_tac': 'viet_cho', 'so_huu_album': 'trinh_bay', 'nguoi_hat': 'trinh_bay', 'tac_pham': 'trinh_bay', 'hoc_tro': 'thay_tro', 'thay': 'thay_tro', 'nhom': 'thanh_vien',
                   'anh_huong_tu': 'truyen_cam_hung', 'truyen_cam_hung_cho': 'truyen_cam_hung'}
FIXED_UNKNOWN = {'tac_gia': 'nguon', 'viet_cho': 'dich', 'nguoi_hat': 'nguon', 'tac_pham': 'dich', 'thay': 'nguon', 'hoc_tro': 'dich', 'anh_huong_tu': 'dich', 'truyen_cam_hung_cho': 'nguon'}


RANK_KEYS = [k for k, e in ROLE_KEYS.items() if not e.get('phep')]


ROLE_KEYS_ALL = {}


def an_khoa_khong_canh(edge_types):
    """Ẩn khoá vai mà không loại cạnh nào của nó có trong đồ thị đang nạp: gỡ khỏi ROLE_KEYS (từ vựng LLM, kho vector, few-shot) và
    MEANING. Khoá vai bị ẩn khi mọi khoá danh mục nó trỏ tới đều ẩn và không còn nghĩa (MEANING) nào của nó có cạnh."""
    from app.nlu import relation_meaning as RM
    hidden_cat = RC.an_khoa_khong_canh(edge_types)
    if not hidden_cat:
        return []
    RM.an_nghia_khong_canh(edge_types)
    gone = []
    ROLE_KEYS_ALL.update(ROLE_KEYS)   # bảng đầy đủ (cả khoá bị ẩn): để biết một danh từ vai có thuộc riêng một khoá không
    for rk, e in list(ROLE_KEYS.items()):
        if rk in RC.CATALOG:   # khoá vai trùng tên khoá danh mục: theo đúng khoá đó
            dead = rk in hidden_cat
        else:                  # khoá phép (dong_nghiep, vai_tro_cuoc_thi, lam_chung_bai): theo khoá danh mục / nghĩa nó trỏ tới
            cats = {RC.base_key(k) for k in e['khoa'].values()} - {None}
            means = set(e['khoa'].values()) | {rk} | {m for m, r in MEANING_TO_ROLE.items() if r == rk}
            dead = not (cats - hidden_cat) and not any(k in RM.MEANING and k not in RM.AN for k in means)
        if dead:
            gone.append(rk)
            ROLE_KEYS.pop(rk)
    RANK_KEYS[:] = [k for k, e in ROLE_KEYS.items() if not e.get('phep')]
    return gone


def role_key(rel):
    if rel in ROLE_KEYS:
        return rel
    rk = MEANING_TO_ROLE.get(rel)
    return rk if rk in ROLE_KEYS else None   # khoá vai đã ẩn (an_khoa_khong_canh) thì không trả về


def key_for(rk, unknown):
    k = ROLE_KEYS[rk]['khoa']
    return k.get(unknown) or k.get(None) or k.get('dich') or rk


def catalog_line(rk):
    e = ROLE_KEYS[rk]
    a, b = e['vai']
    return f'- {rk} [vai: {a} → {b}]: ' + ' ; '.join(e['noi'])[:220]


def _ids(v):
    if isinstance(v, list):
        return [x for x in v if isinstance(x, str) and x and x not in ('?', 'null')]
    if isinstance(v, str) and v and v not in ('?', 'null', 'none'):
        return [v]
    return []


def unknown_of(v):
    return v is None or v == '?' or (isinstance(v, str) and v.strip() in ('?', '', 'null', 'none')) or v == []


def to_legacy(x):
    vai = x.get('vai')
    rk = role_key(x.get('relation'))
    if not isinstance(vai, dict) or not rk:
        return x
    a, b = ROLE_KEYS[rk]['vai']
    va, vb = vai.get(a), vai.get(b)
    ia, ib = _ids(va), _ids(vb)
    sym = ROLE_KEYS[rk].get('doi_xung')
    y = dict(x)
    y.pop('vai', None)
    y['_vai'] = {a: va, b: vb}
    if sym and y.get('type') == 'yes_no' and len(ia + ib) == 2:
        ia, ib = (ia + ib)[:1], (ia + ib)[1:]
    if ia and ib:
        y['relation'] = key_for(rk, 'dich') if not sym else key_for(rk, None)
        y['subject'], y['object'] = ia[0], ib[0]
        y.pop('an_so', None)
        if len(ia) + len(ib) > 2:
            y['neo'] = ia + ib
        return y
    known = ia or ib
    if sym:
        y['relation'] = key_for(rk, None)
        y['neo'] = known
        y['subject'] = known[0] if len(known) == 1 else y.get('subject')
        if len(known) > 1:
            y['subject'] = None
        return y
    unknown = 'nguon' if ia == [] and unknown_of(va) and ib else 'dich' if ib == [] and unknown_of(vb) and ia else None
    y['an_so'] = unknown
    y['relation'] = key_for(rk, unknown)
    y['neo'] = known
    y['subject'] = known[0] if len(known) == 1 else None
    y['object'] = None
    return y


def legacy_to_role(x):
    rel = x.get('relation')
    rk = role_key(rel)
    if not rk:
        return x
    a, b = ROLE_KEYS[rk]['vai']
    sym = ROLE_KEYS[rk].get('doi_xung')
    y = {k: v for k, v in x.items() if k not in ('subject', 'object', 'an_so', 'neo')}
    y['relation'] = rk
    s, o, neo = x.get('subject'), x.get('object'), x.get('neo') or ([x['subject']] if x.get('subject') else [])
    if s and o:
        if sym or rel not in FIXED_UNKNOWN or FIXED_UNKNOWN[rel] == 'dich':
            y['vai'] = {a: s, b: o}
        else:
            y['vai'] = {a: o, b: s}
        return y
    ids = neo if len(neo) != 1 else neo[0]
    if sym:
        y['vai'] = {a: ids, b: '?'}
        return y
    unknown = x.get('an_so') or FIXED_UNKNOWN.get(rel) or 'dich'
    y['vai'] = {a: '?', b: ids} if unknown == 'nguon' else {a: ids, b: '?'}
    return y


def _vec_cache():
    if '_rf_vec' not in D:
        D['_rf_vec'] = {}
    return D['_rf_vec']


def _embed_many(texts):
    from app.retrieval import vector_client as VC
    cache = _vec_cache()
    need = [t for t in dict.fromkeys(texts) if t not in cache]
    for k in range(0, len(need), 64):
        out = VC.embed(need[k:k + 64], timeout=20)
        if not out:
            return None
        cache.update(zip(need[k:k + 64], out))
    return [cache[t] for t in texts]


def _top_alternatives(pattern):
    """Split a regex on '|' at paren depth 0 only."""
    out, depth, cur = [], 0, ''
    for ch in pattern:
        depth += (ch == '(') - (ch == ')')
        if ch == '|' and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    return out + [cur]


def key_texts():
    from app.retrieval import vector_client as VC
    from app.nlu.relation_meaning import MEANING
    out = {}
    for rk, e in ROLE_KEYS.items():
        if not e.get('phep'):
            out[rk] = [p.replace('{A}', 'X').replace('{B}', 'Y') for p in e['noi']]
    for k, (desc, edges) in MEANING.items():
        rk = role_key(k) or k
        if rk in out:
            for t, _ in edges:
                out[rk] += VC.PHRASING.get(t, [])
    for k, d in DLG.TT_YN.items():
        # only plain-word alternatives: splitting a regex on '|' breaks groups like "(?:bố|cha) (?:của|là ai)" into junk ("X là ai")
        alts = [a_.strip() for a_ in (re.sub(r'\\b', '', x_) for x_ in _top_alternatives(str(d[2] or ''))) if not re.search(r'[\\()?:\[\]*+]', a_)]
        out.setdefault(k, []).extend([d[0]] + VC.PHRASING.get(k, []) + [f'X {a_}' for a_ in alts if len(a_) >= 3][:8])
    out['gioi_thieu'] = VC.PHRASING.get('gioi_thieu', ['X là ai'])
    if che_loai():
        return _texts_loai(out)
    lim = {k: 12 for k in out}
    try:
        import json as _j
        from pathlib import Path as _P
        rv = _j.loads((_P(__file__).resolve().parents[1] / 'data' / 'cach_noi_khoa.json').read_text(encoding='utf-8'))
        if rv.get('da_duyet') is True:
            for k, ps in (rv.get('khoa') or {}).items():
                if k in out:
                    out[k] += [p for p in ps if p and not p.startswith('LOI')]
                    lim[k] = 40
    except Exception:
        pass
    try:
        import json as _j
        from pathlib import Path as _P
        cd = _j.loads((_P(__file__).resolve().parents[1] / 'data' / 'cach_noi_khoa_cho_duyet.json').read_text(encoding='utf-8'))
        for k, ps in (cd.get('khoa') or {}).items():
            if k in out:
                out[k] += [p for p in ps if p]
                lim[k] = 40
    except Exception:
        pass
    if not globals().get('_EXPANDED_OFF'):
        try:
            import json as _j
            from pathlib import Path as _P
            ex = _j.loads((_P(__file__).resolve().parents[1] / 'data' / 'relation_phrasings_expanded.json').read_text(encoding='utf-8'))
            for k, ps in (ex.get('khoa') or {}).items():
                if k in out:
                    # keep the existing phrasings within their old cap, then add the expanded ones (scripts/expand_relation_phrasings.py)
                    out[k] = list(dict.fromkeys(out[k]))[:lim.get(k, 12)] + [p for p in ps if p]
                    lim[k] = len(out[k])
        except Exception:
            pass
    return {k: list(dict.fromkeys(v))[:lim.get(k, 12)] for k, v in out.items()}


RE_X = re.compile(r'(?<![\w\[])X(?![\w\]])')
RE_Y = re.compile(r'(?<![\w\[])Y(?![\w\]])')


def _bank_loai():
    """Kho câu che theo loại: {khoá: [câu]}. Câu viết tay ở nhiều khoá bỏ phiếu cho mọi khoá trong danh sách; nhóm kNN chỉ cho khoá nguồn."""
    if '_rf_bank_loai' in D:
        return D['_rf_bank_loai']
    from pathlib import Path as _P
    bank = {}
    try:
        rv = json.loads((_P(__file__).resolve().parents[1] / 'data' / FILE_CHUA_DUYET).read_text(encoding='utf-8'))
        for k, rows in (rv.get('khoa') or {}).items():
            for r in rows:
                if not r.get('cau'):
                    continue
                if r.get('linh_vuc') and r['linh_vuc'] != DOM.DOMAIN:
                    continue   # câu gắn riêng một lĩnh vực (vd. câu VN không có nghĩa trên đồ thị quốc tế) chỉ dùng ở lĩnh vực đó
                # Chỉ câu viết tay ở nhiều khoá bỏ phiếu cho mọi khoá; dung_chung theo kNN chỉ để báo cáo.
                hand = r.get('dung_chung_theo') == 'viet_o_nhieu_khoa'
                for kk in dict.fromkeys([k] + (list(r.get('dung_chung') or []) if hand else [])):
                    bank.setdefault(kk, []).append(nhan_runtime(r['cau']))
    except Exception:
        bank = {}
    D['_rf_bank_loai'] = bank
    return bank


def _texts_loai(out):
    bank = _bank_loai()
    res = {}
    for k, ts in out.items():
        if bank.get(k):
            res[k] = list(dict.fromkeys(bank[k]))
        elif DOM.INTL:
            # khoá không có câu trong kho (gioi_thieu, khoá thuộc tính): che X theo MỌI loại neo người / nhóm – chỉ [NGUOI] thì câu nêu một
            # nhóm («[NHOM] là ai») gần câu quan hệ có [NHOM] hơn câu giới thiệu và bị đọc thành danh sách quan hệ
            res[k] = list(dict.fromkeys(RE_Y.sub('[NGUOI_2]', RE_X.sub(lab, t)) for t in ts[:12] for lab in ('[NGUOI]', '[NHOM]')))
        else:
            res[k] = list(dict.fromkeys(RE_Y.sub('[NGUOI_2]', RE_X.sub('[NGUOI]', t)) for t in ts))[:12]
    return res


def select_keys(masked_q, k=10, khong_dau=None):
    texts = key_texts()
    if khong_dau is None:
        khong_dau = not DLG.has_accents(masked_q or '')
    if khong_dau:
        strip = bo_dau if che_loai() else DLG.strip_accents
        texts = {key: list(dict.fromkeys(strip(t) for t in ts)) for key, ts in texts.items()}
    flat = [(key, t) for key, ts in texts.items() for t in ts]
    vs = _embed_many([masked_q] + [t for _, t in flat])
    if not vs:
        return None
    from app.retrieval.vector_client import cos
    qv = vs[0]
    best = {}
    for (key, _), v in zip(flat, vs[1:]):
        best[key] = max(best.get(key, -1), cos(qv, v))
    ranked = sorted(best, key=lambda x: -best[x])
    return ranked[:k], {x: round(best[x], 3) for x in ranked[:k]}


K_MIN, K_GAP = 2, 0.08


def select_examples(masked_q, bank, k=3, seed=None):
    vs = _embed_many([masked_q] + [ex['mau'] for ex in bank])
    if not vs:
        return bank[:k]
    from app.retrieval.vector_client import cos
    qv = vs[0]
    sim = {i: cos(qv, vs[i + 1]) for i in range(len(bank))}
    scored = sorted(range(len(bank)), key=lambda i: -sim[i])
    top = sim[scored[0]] if scored else 0
    chosen, fams = [], set()
    for i in scored:
        if len(chosen) >= K_MIN and sim[i] < top - K_GAP:
            break
        if bank[i]['ho'] in fams and len(chosen) < k - 1:
            continue
        chosen.append(bank[i])
        fams.add(bank[i]['ho'])
        if len(chosen) >= k:
            break
    if seed is not None:
        random.Random(seed).shuffle(chosen)
    return chosen


def fits_types(rk, anchor_types, ans_types):
    e = ROLE_KEYS.get(rk)
    if not e:
        return True
    if e.get('dap_an'):
        return (not ans_types or bool(set(ans_types) & e['dap_an'])) and (not anchor_types or set(anchor_types) <= e['loai'][0])
    for i, j in ((0, 1), (1, 0)):
        if (not anchor_types or set(anchor_types) & e['loai'][i]) and (not ans_types or set(ans_types) & e['loai'][j]):
            return True
    if e.get('dap_an_phu') and ans_types and set(ans_types) & e['dap_an_phu'] and (not anchor_types or set(anchor_types) & e['loai'][0]):
        return True
    return False


def fit_answer(x, ans_types, rank=()):
    rk = role_key(x.get('relation'))
    vai = x.get('vai')
    if not rk or not isinstance(vai, dict) or not ans_types or ROLE_KEYS[rk].get('dap_an') or set(ans_types) & (ROLE_KEYS[rk].get('dap_an_phu') or set()):
        return x, None
    e = ROLE_KEYS[rk]
    unk = [r for r in e['vai'] if unknown_of(vai.get(r))]
    known = [r for r in e['vai'] if not unknown_of(vai.get(r))]
    if len(unk) != 1 or len(known) != 1:
        return x, None
    u, k = unk[0], known[0]
    iu, ik = e['vai'].index(u), e['vai'].index(k)
    if set(ans_types) & e['loai'][iu]:
        return x, None
    at = {D['node'][i]['type'] for i in _ids(vai.get(k)) if i in D['node']}
    if not e.get('doi_xung') and set(ans_types) & e['loai'][ik] and (not at or at & e['loai'][iu]):
        return {**x, 'vai': {u: vai.get(k), k: '?'}}, 'doi_chieu_theo_loai_dap_an'
    for k2 in rank or ():
        e2 = ROLE_KEYS.get(k2)
        if not e2 or k2 == rk or e2.get('dap_an'):
            continue
        for i, j in ((0, 1), (1, 0)):
            if (not at or at & e2['loai'][i]) and set(ans_types) & e2['loai'][j]:
                return {**x, 'relation': k2, 'vai': {e2['vai'][i]: vai.get(k), e2['vai'][j]: '?'}}, 'doi_khoa_theo_loai_dap_an'
    return x, None


def _span_of(n):
    return n[0] if isinstance(n, (tuple, list)) else n


def mask(q, names):
    if che_loai():
        return mask_loai(q, names)
    t = q
    for n in sorted({_span_of(n) for n in names if n and _span_of(n)}, key=len, reverse=True):
        t = re.sub(re.escape(n), 'X', t, flags=re.I)
    return t


# Che tên theo loại nút (bật bằng CACH_NOI_CHE_LOAI=1, chờ duyệt kho cach_noi_khoa_chua_duyet.json).
NHAN_LOAI = {'NGUOI': 'NGUOI', 'NHOM_NHAC': 'NHOM', 'BAI_HAT': 'BAI_HAT', 'ALBUM': 'ALBUM', 'CONG_TY': 'CONG_TY', 'CUOC_THI': 'CUOC_THI',
             'GIAI_THUONG': 'GIAI', 'DONG_NHAC': 'DONG_NHAC', 'TIET_MUC': 'TIET_MUC'}
# Nhãn trong kho mà đồ thị không tách thành loại nút riêng: khi so khớp quy về nhãn của loại nút.
NHAN_GOP = {'HANG_DIA': 'CONG_TY'}
NHAN_KHONG_RO = 'TEN'
RE_NHAN = re.compile(r'\[([A-Z][A-Z0-9_]*?)(_2)?\]')
FILE_CHUA_DUYET = 'cach_noi_khoa_chua_duyet.json'
# Đồ thị quốc tế: kho ĐÃ DUYỆT riêng (scripts/duyet_cach_noi_intl.py – bỏ câu VN / khoá ẩn / sai chiều / lấn khoá khác, thêm cách nói còn thiếu);
# VN giữ kho chưa duyệt như cũ.
FILE_DUYET_INTL = 'cach_noi_khoa_intl_duyet.json'
if DOM.INTL and (Path(__file__).resolve().parents[1] / 'data' / FILE_DUYET_INTL).exists():
    FILE_CHUA_DUYET = FILE_DUYET_INTL


def che_loai():
    import os
    return os.environ.get('CACH_NOI_CHE_LOAI') == '1'


def nhan_cua_loai(t):
    return NHAN_LOAI.get(t, t) if t else NHAN_KHONG_RO


def nhan_runtime(text):
    return RE_NHAN.sub(lambda m: f'[{NHAN_GOP.get(m.group(1), m.group(1))}{m.group(2) or ""}]', text)


def bo_dau(text):
    """Bỏ dấu + chữ thường, giữ nguyên nhãn loại [NGUOI] ..."""
    out, k = [], 0
    for m in RE_NHAN.finditer(text):
        out += [DLG.strip_accents(text[k:m.start()]), m.group(0)]
        k = m.end()
    return ''.join(out + [DLG.strip_accents(text[k:])])


def _ids_of_names(q, names):
    """(span, ids) cho mỗi tên; tên chỉ là chuỗi thì tra lại trên lưới span của câu (name_recognizer)."""
    rec = None
    out = []
    for n in names:
        if isinstance(n, (tuple, list)):
            sp, ids = n[0], n[-1]
            ids = [ids] if isinstance(ids, str) else list(ids or [])
        else:
            sp, ids = n, []
            if sp:
                if rec is None:
                    rec = {}
                    try:
                        from app.nlu import name_recognizer as NR
                        for m in NR.recognize(q):
                            rec.setdefault(DLG.strip_accents(DLG.canon(m['span'])), [i for i, _ in m['ids']])
                    except Exception:
                        pass
                ids = rec.get(DLG.strip_accents(DLG.canon(sp)), [])
        if sp:
            out.append((sp, ids))
    return out


def mask_loai(q, names):
    """Thay mỗi tên bằng nhãn loại nút; đánh số theo vị trí THỰC THỂ CÒN LẠI sau khi thay (tên dài trước),
    thực thể đầu của một loại là [L], các thực thể sau cùng loại là [L_2]."""
    nodes = D.get('node') or {}
    typ = {}
    for sp, ids in _ids_of_names(q, names):
        if sp.lower() not in {s.lower() for s in typ}:
            typ[sp] = nhan_cua_loai(next((nodes[i]['type'] for i in ids if i in nodes and nodes[i].get('type')), None))
    t, tok_type = q, {}
    for k, sp in enumerate(sorted(typ, key=len, reverse=True)):
        tok = '\x00' + chr(0xE000 + k) + '\x00'
        t2 = re.sub(re.escape(sp), tok, t, flags=re.I)
        if t2 != t:
            tok_type[tok] = typ[sp]
            t = t2
    count, label = {}, {}
    for m in re.finditer('\x00[\ue000-\uf8ff]\x00', t):
        tok = m.group(0)
        if tok not in label:
            nh = tok_type[tok]
            count[nh] = count.get(nh, 0) + 1
            label[tok] = f'[{nh}]' if count[nh] == 1 else f'[{nh}_2]'
    for tok, nh in label.items():
        t = t.replace(tok, nh)
    return t


def type_ok(rk, role_idx, i):
    allowed = ROLE_KEYS[rk]['loai'][role_idx]
    return D['node'].get(i, {}).get('type') in allowed


def check_types(x):
    vai = x.get('_vai')
    rk = role_key(x.get('relation'))
    if not isinstance(vai, dict) or not rk:
        return x, None
    a, b = ROLE_KEYS[rk]['vai']
    ia, ib = _ids(vai.get(a)), _ids(vai.get(b))
    bad = [i for i in ia if not type_ok(rk, 0, i)] + [i for i in ib if not type_ok(rk, 1, i)]
    if not bad:
        return x, None
    swapped = {a: vai.get(b), b: vai.get(a)}
    if all(type_ok(rk, 0, i) for i in _ids(swapped[a])) and all(type_ok(rk, 1, i) for i in _ids(swapped[b])) and not ROLE_KEYS[rk].get('doi_xung'):
        y = to_legacy({**{k: v for k, v in x.items() if k != '_vai'}, 'relation': rk, 'vai': swapped})
        return y, 'doi_vai_theo_loai'
    return x, 'sai_loai'


def _find_span(low, sp):
    """(đầu, cuối) của tên trong câu (chữ thường). Tên nhận dạng ở dạng chuẩn hoá (canon bỏ ký hiệu: «guns n roses» cho «Guns N' Roses»,
    «acdc»…) nên khi không thấy nguyên văn thì so theo các từ của tên, cho phép ký hiệu chen giữa."""
    k = low.find((sp or '').lower())
    if k >= 0:
        return k, k + len(sp)
    ws = re.findall(r'\w+', (sp or '').lower())
    if not ws:
        return -1, -1
    m = re.search(r'(?<!\w)' + r'[\W_]*'.join(re.escape(w) for w in ws) + r'(?!\w)', low)
    return (m.start(), m.end()) if m else (-1, -1)


# Vai của tên đứng NGAY TRƯỚC động từ chủ động (vị trí chủ ngữ), theo từng khoá có hướng người → người: một bảng chung cho cả lớp câu
# («X ảnh hưởng đến ai» → X là nguồn cảm hứng; «X có sản xuất cho Y» → X là nhà sản xuất). «do / bởi / được ai <động từ>» = ẩn số ở vai
# chủ ngữ → neo còn lại ở vai kia («Album của Adele do ai sản xuất»). Chỉ dùng ở preposition_roles (luật 2.9 + chiều câu có / không).
VERB_SUBJECT = {
    'truyen_cam_hung': [(r'(?:có\s+|đã\s+|từng\s+)*(?:ảnh\s+hưởng|truyền\s+cảm\s+hứng)\s+(?:đến|tới|lên|cho)', 'nguon_cam_hung'),
                        (r'(?:có\s+|đã\s+|từng\s+|bị\s+)*(?:chịu\s+ảnh\s+hưởng|lấy\s+cảm\s+hứng|hâm\s+mộ|ngưỡng\s+mộ|là\s+fan)', 'nguoi_chiu_anh_huong')],
    'san_xuat': [(r'(?:có\s+|đã\s+|từng\s+)*(?:sản\s+xuất|produce|làm\s+(?:producer|beat))(?:\s+(?:nhạc|bài|album))?\s+cho', 'nha_san_xuat'),
                 (r'(?:có\s+|đã\s+|từng\s+)*(?:làm\s+nhạc|phối\s+khí|ho[àa]\s+âm)(?:\s+(?:bài|album))?\s+cho', 'nha_san_xuat'),
                 (r'là\s+(?:producer|nhà\s+sản\s+xuất)\s+(?:của|cho)', 'nha_san_xuat')],
    'viet_cho': [(r'(?:có\s+|đã\s+|từng\s+)*(?:viết|sáng\s+tác|soạn)\s+(?:bài\s+|nhạc\s+|hit\s+)?cho', 'nguoi_viet'),
                 (r'(?:có\s+|đã\s+|từng\s+)*(?:chấp\s+bút|viết\s+lời|đặt\s+bút)(?:\s+(?:bài|nhạc))?\s+cho', 'nguoi_viet')],
}
# Bị động / biến thể: tên đứng SAU «được / bị» rồi tới động từ, hoặc SAU «chịu ảnh hưởng bởi / từ» → vai nguồn cảm hứng
# («X được Y truyền cảm hứng», «X chịu ảnh hưởng bởi Y»). (mẫu trước tên, mẫu sau tên, vai)
VERB_PASSIVE = {
    'truyen_cam_hung': [(r'(?:được|bị)\s*$', r'\s*(?:truyền\s+cảm\s+hứng|ảnh\s+hưởng)(?!\s+(?:đến|tới|lên|cho)(?!\w))', 'nguon_cam_hung'),
                        (r'chịu\s+(?:sự\s+)?ảnh\s+hưởng\s+(?:bởi|từ|của)\s*$', r'', 'nguon_cam_hung')],
}
_WH_SUBJ = r'(?:do|bởi|được)\s+(?:ai|những\s+ai|người\s+nào|nhà\s+sản\s+xuất\s+nào|nghệ\s+sĩ\s+nào)\s+'
_VERB_WH = {'truyen_cam_hung': r'(?:ảnh\s+hưởng|truyền\s+cảm\s+hứng)', 'san_xuat': r'(?:sản\s+xuất|produce)', 'viet_cho': r'(?:viết|sáng\s+tác|soạn)'}


def subject_roles(rk, low, placed):
    """{span: (vai, ids)} từ vị trí chủ ngữ (VERB_SUBJECT) và mẫu «do / bởi ai <động từ>» cho khoá rk."""
    out = {}
    e = ROLE_KEYS.get(rk) or {}
    for k, end_, sp, ids in placed:
        after = low[end_:]
        for pat, role in VERB_SUBJECT.get(rk, ()):
            if re.match(r'\s*' + pat + r'(?!\w)', after):
                out[sp] = (role, ids)
                break
        if DOM.INTL and sp not in out:
            for pre, post, role in VERB_PASSIVE.get(rk, ()):
                if re.search(r'(?<!\w)' + pre, low[:k]) and re.match(post, after):
                    out[sp] = (role, ids)
                    break
    if not out and rk in _VERB_WH and re.search(_WH_SUBJ + _VERB_WH[rk], low) and len(placed) == 1:
        src = VERB_SUBJECT[rk][0][1]
        other = next(r for r in e['vai'] if r != src)
        out[placed[0][2]] = (other, placed[0][3])
    return out


def _all_preps():
    """Giới từ đọc vai: «của» (đọc qua danh từ vai) cùng mọi giới từ khai báo trong gioi_tu của ROLE_KEYS (cho, do, qua, từ, bởi, với,
    khỏi …) – dựng từ bảng, thêm khoá mới không phải sửa biểu thức."""
    ps = {'của'} | {p for e in ROLE_KEYS.values() for p in (e.get('gioi_tu') or {})}
    return '|'.join(sorted((re.escape(p) for p in ps), key=len, reverse=True))


def preposition_roles(rk, sentence, spans):
    e = ROLE_KEYS.get(rk) or {}
    out = {}
    low = (sentence or '').lower()
    find_ = _find_span if DOM.INTL else (lambda low_, sp_: (low_.find(sp_.lower()), low_.find(sp_.lower()) + len(sp_)))   # nhạc Việt: như cũ
    placed = sorted(((k_, e_, sp, ids) for sp, ids in spans for k_, e_ in [find_(low, sp)] if k_ >= 0), key=lambda t: t[0])
    prev_end, prev_role = None, None
    for k, end_, sp, ids in placed:
        gap = low[prev_end:k] if prev_end is not None else None
        if prev_role and gap is not None and re.fullmatch(r'\s*(?:,|và|lẫn|,\s*và|cùng)\s*', gap):
            out[sp] = (prev_role, ids)
            prev_end = end_
            continue
        prev_role = None
        prev_end = end_
        before = low[:k].rstrip()
        m = re.search(r'(?<!\w)(' + (_PREPS if DOM.INTL else 'cho|do|của|qua') + r')(?:\s+cả)?\s*$', before)
        if not m:
            continue
        prep = m.group(1)
        if prep in e.get('gioi_tu', {}):
            out[sp] = (e['gioi_tu'][prep], ids)
            prev_role = e['gioi_tu'][prep]
            continue
        if prep == 'của':
            head = before[:m.start()].rstrip()
            for role, nouns in e.get('danh_tu', {}).items():
                if any(re.search(r'(?<!\w)' + re.escape(n) + r'$', head) for n in nouns):
                    other = [r for r in e['vai'] if r != role]
                    if other:
                        out[sp] = (other[0], ids)
                        prev_role = other[0]
                    break
    for sp, v in (subject_roles(rk, low, placed) if DOM.INTL else {}).items():
        out.setdefault(sp, v)
    return out


def check_prepositions(x, sentence, spans):
    vai = x.get('_vai')
    rk = role_key(x.get('relation'))
    if not isinstance(vai, dict) or not rk or ROLE_KEYS[rk].get('doi_xung'):
        return x, None
    want = preposition_roles(rk, sentence, spans)
    if not want:
        return x, None
    a, b = ROLE_KEYS[rk]['vai']
    have = {i: r for r in (a, b) for i in _ids(vai.get(r))}
    conflict = [(sp, role) for sp, (role, ids) in want.items() if any(i in have and have[i] != role for i in ids) or (not any(i in have for i in ids) and unknown_of(vai.get(role)))]
    if not conflict:
        return x, None
    new = {a: _ids(vai.get(a)), b: _ids(vai.get(b))}
    for sp, (role, ids) in want.items():
        idx = next((i for i in ids if i in have), ids[0] if len(ids) == 1 else None)
        if not idx:
            continue
        other = b if role == a else a
        new[other] = [i for i in new[other] if i != idx]
        if idx not in new[role]:
            new[role].append(idx)
    new = {r: (v[0] if len(v) == 1 else v) if v else '?' for r, v in new.items()}
    y = to_legacy({**{k: v for k, v in x.items() if k != '_vai'}, 'relation': rk, 'vai': new})
    return y, {'mau_thuan_gioi_tu': conflict}


_PREPS = _all_preps()
