import re
from app import domain as DOM

from app.core import dialogue as DLG
from app.generation import fact_sentences as FS
from app.nlu import relation_catalog as CAT
from app.retrieval import catalog_query as CQ
from app.retrieval import chi_tiet as CT

NOUN = {'NGUOI': 'nghệ sĩ', 'NHOM_NHAC': 'nhóm nhạc', 'BAI_HAT': 'bài hát', 'ALBUM': 'album', 'TIET_MUC': 'tiết mục', 'CUOC_THI': 'cuộc thi',
        'GIAI_THUONG': 'giải thưởng', 'CONG_TY': 'hãng đĩa' if DOM.INTL else 'công ty', 'DONG_NHAC': 'dòng nhạc'}
SUBTYPE_NOUN = {'CA_SI': 'ca sĩ', 'NHAC_SI': 'nhạc sĩ', 'RAPPER': 'rapper', 'NHA_SAN_XUAT': 'nhà sản xuất'}
# «ca sĩ» trong câu hỏi = người / nhóm trình diễn: nhóm nhạc và người có nghề trình diễn khác (rapper, DJ) đều là đáp án, không bị lọc
PERFORMER = {'CA_SI': {'CA_SI', 'RAPPER', 'DJ'}}
if DOM.INTL:
    SUBTYPE_NOUN['DJ'] = 'DJ'
# «người Mỹ / người Anh …» trong câu: lọc theo quốc tịch hồ sơ. Tên nước viết hoa ngay sau «người» (phân biệt «người Anh» với đại từ «anh»);
# so với từ trong nhãn quốc tịch («Anh» ⊂ «Vương quốc Anh»); vài cách gọi khác của cùng nước quy về nhãn dữ liệu.
NATION_ALIAS = {'Mỹ': 'Hoa Kỳ', 'Hàn': 'Hàn Quốc', 'Nhật': 'Nhật Bản', 'Trung': 'Trung Quốc', 'Brazil': 'Brasil', 'Mexico': 'México'}
RE_NATION = re.compile(r'(?<!\w)người\s+(\w+(?:\s+\w+)?)')


_GENERIC_LABEL_WORDS = {'not', 'on', 'label', 'labels', 'independent', 'indie', 'record', 'records', 'self', 'released', 'unsigned', 'none', 'various'}


def placeholder_label(i):
    """Nút hãng đĩa giữ chỗ trong hộp thông tin («not on label», «Independent record label»): tên viết thường hoặc chỉ gồm từ chung
    của khái niệm hãng đĩa, không phải tên riêng → không liệt kê như một hãng."""
    n = DLG.D['node'].get(i) or {}
    if n.get('type') != 'CONG_TY':
        return False
    name = DLG.orig(n.get('name') or '')
    return bool(name) and (name[:1].islower() or set(DLG.canon(name).split()) <= _GENERIC_LABEL_WORDS)


NATION_FIELDS = ('quoc_tich', 'quoc_gia')   # người ghi quốc tịch, nhóm nhạc ghi quốc gia
_NATION_WORDS = {}


def _nation_text(i):
    v = (DLG.D.get('TT') or {}).get(i) or {}
    return ' | '.join(str(v.get(f) or '') for f in NATION_FIELDS)


def _nation_known(want):
    """Tên nước có xuất hiện trong nhãn quốc tịch / quốc gia của bất kỳ nút nào không (dựng một lần trên TOÀN bộ hồ sơ)."""
    if not _NATION_WORDS:
        words = set()
        for i in (DLG.D.get('TT') or {}):
            words |= set(re.findall(r'\w+(?:\s+\w+)?', _nation_text(i)))
            words |= set(re.findall(r'\w+', _nation_text(i)))
        _NATION_WORDS['w'] = words
    return want in _NATION_WORDS['w']


def nation_filter(items, sentence):
    """(items đã lọc, tên nước) nếu câu nêu «người <Nước>»; nước không khớp nhãn nào thì không lọc. Đọc cả quoc_tich (người) lẫn
    quoc_gia (nhóm nhạc)."""
    m = RE_NATION.search(sentence or '')
    if not m or not DOM.INTL or not m.group(1)[:1].isupper():   # «người Anh» (viết hoa) là quốc tịch; «người anh» là đại từ / họ hàng
        return items, None
    w2 = m.group(1).split()
    name_ = ' '.join(w2[:2]) if len(w2) > 1 and w2[1][:1].isupper() else w2[0]
    want = NATION_ALIAS.get(name_, name_)
    if not _nation_known(want):
        return items, None
    hit = lambda i: re.search(r'(?<!\w)' + re.escape(want) + r'(?!\w)', _nation_text(i))
    return [it for it in items if hit(it['id'])], name_
AGE_PHRASE = r'tuổi|sinh|già|trẻ'
COMPARE_DIR = [(r'lớn tuổi (?:hơn|nhất)|nhiều tuổi (?:hơn|nhất)|già (?:hơn|nhất)|sinh (?:trước|sớm)|lâu năm', 'min'), (r'trẻ (?:hơn|nhất)|ít tuổi (?:hơn|nhất)|nhỏ tuổi (?:hơn|nhất)|sinh sau|sinh muộn', 'max'),
               (r'sớm (?:hơn|nhất)|trước hơn', 'min'), (r'muộn (?:hơn|nhất)|gần đây (?:hơn|nhất)|sau hơn', 'max'), (r'ít\b[^?]{0,30}(?:hơn|nhất)', 'min'),
               (r'nhiều\b[^?]{0,30}(?:hơn|nhất)|hơn|nhất', 'max')]
DEATH_DIR = [(r'(?:mất|qua đời|từ trần) (?:trước|sớm hơn|sớm nhất)', 'min'), (r'(?:mất|qua đời|từ trần) (?:sau|muộn hơn|muộn nhất)', 'max')]
YEAR_FIELD = {'ngay_sinh': 'ngay_sinh', 'nam_sinh': 'ngay_sinh', 'qua_doi': 'ngay_mat', 'nam_hoat_dong': 'nam_hoat_dong'}


def _M():
    from app.core import pipeline as PIPE
    return PIPE


def _name(i):
    return _M().name_of(i)


def _noun(types, subtypes=()):
    if subtypes:
        return ' / '.join(SUBTYPE_NOUN.get(s, s) for s in subtypes)
    names = list(dict.fromkeys(NOUN.get(t, t.lower()) for t in sorted(types)))
    if DOM.INTL and set(types) == {'NHOM_NHAC'}:
        return 'nhóm nhạc'   # «rời 1 nhóm nhạc», không «rời 1 nghệ sĩ»
    if set(types) <= CAT.PERSON:
        return 'nghệ sĩ'
    return ' / '.join(names)


def _drop_covered_roles(extra):
    """Bỏ nhãn vai chung đã có nhãn cụ thể hơn trong cùng dòng: «vợ / chồng» (cột hồ sơ, gộp hai vai) khi đã có «vợ» (vai suy từ cạnh);
    so theo từng phương án tách bằng « / », không phân biệt hoa thường."""
    norm = lambda s: DLG.strip_accents(str(s).lower()).strip()
    alts = [[norm(a) for a in re.split(r'\s*/\s*', x)] for x in extra]
    out = []
    specific = {norm(w): norm(g) for g, ws in KIN_GENERIC.items() for w in ws}
    have = {a[0] for a in alts if len(a) == 1}
    for k, x in enumerate(extra):
        if len(alts[k]) > 1 and any(j != k and len(alts[j]) == 1 and alts[j][0] in alts[k] for j in range(len(extra))):
            continue
        if len(alts[k]) == 1 and any(specific.get(h) == alts[k][0] for h in have):
            continue   # «con» khi đã có «con trai» / «con gái»
        out.append(x)
    return out


KIN_BY_GENDER = {'vo_chong': {'nu': 'vợ', 'nam': 'chồng'}, 'cha_me': {'nu': 'mẹ', 'nam': 'cha'}, 'con': {'nu': 'con gái', 'nam': 'con trai'}}
# nhãn chung đã có nhãn theo giới cụ thể hơn trong cùng dòng («con» của cạnh NGUOI_THAN khi cột hồ sơ đã cho «con trai»)
KIN_GENERIC = {'con': ('con trai', 'con gái')}


def _kin_word(cot, i, gioi=None):
    """Nhãn vai của một mục lấy từ cột hồ sơ gộp hai vai («vợ / chồng», «cha / mẹ», «con»): chọn một chữ theo giới tính của CHÍNH người
    được liệt kê. `gioi` là giới tính ghi kèm giá trị trong hồ sơ (catalog_query.profile_items: cột cha / me, _gioi_than – có cả cho
    giá trị chữ txt:… không phải nút); không có thì dùng giới tính của nút (PROF.gender); không rõ thì trả None để giữ nhãn chung."""
    if cot not in KIN_BY_GENDER:
        return None
    if not gioi and not str(i).startswith('txt:'):
        from app.retrieval import profile as PROF
        gioi = PROF.gender(i)
    return KIN_BY_GENDER[cot].get(gioi)


_PERIOD_RELS = None


def _period_rels():
    global _PERIOD_RELS
    if _PERIOD_RELS is None:
        rows = DLG.D['q']('MATCH ()-[r]->() WHERE r.tu_nam IS NOT NULL OR r.tu IS NOT NULL RETURN DISTINCT type(r) AS t') or []
        _PERIOD_RELS = frozenset(r['t'] for r in rows)
    return _PERIOD_RELS


def _period(it):
    """Khoảng thời gian ghi trên cạnh của mục (tu_nam / den_nam, vd. thời gian là thành viên): '1967–1970', 'từ 2018', 'đến 1974'.
    Năm bắt đầu và năm rời là hai mốc của MỘT khoảng, không trộn với các năm sự kiện khác («1967, 1987») như tập năm chung."""
    yr = lambda v: int(v) if str(v or '').strip().isdigit() else None
    # chỉ đường MỘT bước (đường ghép như cung_nhom nối cạnh của cả hai người: năm của người hỏi lẫn vào) và chỉ loại cạnh có KHOẢNG
    # (loại cạnh có ghi năm bắt đầu ở đâu đó trong đồ thị: THANH_VIEN, TRUC_THUOC); cạnh sự kiện chỉ có một mốc (TACH_NHOM_SOLO: năm
    # rời = năm sự kiện) giữ cách nêu năm cũ
    es = [e for v in it['via'] if len(v.get('path') or ()) == 1 for e in v['edges'] if e.get('rel') in _period_rels()]
    starts = [y for e in es for y in [yr(e['p'].get('tu_nam') or e['p'].get('tu'))] if y]
    ends = [y for e in es for y in [yr(e['p'].get('den_nam') or e['p'].get('den'))] if y]
    s, t = (min(starts) if starts else None), (max(ends) if ends else None)
    if s and t:
        return str(s) if s == t else f'{s}–{t}'
    return f'từ {s}' if s else f'đến {t}' if t else None


def _detail(it, want_years=None, anchor=None):
    songs, years, extra = [], set(), []
    ct = it.get('ct')
    for v in it['via']:
        if v.get('nguon') == 'ho_so':
            if not it.get('_mot_cot'):
                extra.append(v.get('ghi_chu') or (_kin_word(v.get('cot'), it['id'], v.get('gioi')) if DOM.INTL else None) or v['nhan'])
            elif v.get('ghi_chu'):
                extra.append(v['ghi_chu'])
        via_tm = {tuple(m) for i, m in enumerate(v['mid']) if any(e.get('rel') == CAT.DUONG_TIET_MUC for e in v['edges'][i:i + 2])}
        if v.get('qua_tiet_muc'):
            note_ = performance_note(v['qua_tiet_muc'], it.get('name'))
            if note_:
                extra.append(note_)
        for mid_id, mid_name in v['mid']:
            if mid_name and (mid_id, mid_name) in via_tm:
                note_ = performance_note(mid_name, it.get('name'))
                if note_:
                    extra.append(note_)
            elif mid_name:
                songs.append(DLG.orig(mid_name))
        for e in v['edges']:
            p = e['p']
            if ct is None:
                if p.get('bai'):
                    songs.append(str(p['bai']).strip(' «»"'))
                years |= CQ._years([p.get(k) for k in ('nam_phat_hanh', 'nam_bieu_dien', 'nam_sang_tac', 'nam')])
                if p.get('mua'):
                    extra.append('mùa ' + ', '.join(map(str, p['mua'] if isinstance(p['mua'], list) else [p['mua']])))
                if p.get('thu_hang') in CQ.RANK_TEXT:
                    extra.append(CQ.RANK_TEXT[p['thu_hang']])
                if isinstance(p.get('vai_tro'), str) and p['vai_tro'] in CQ.ROLE_TEXT:
                    extra.append(CQ.ROLE_TEXT[p['vai_tro']])
            if e.get('rel') == 'NGUOI_THAN' and anchor:
                role = _M().kin_role(it['id'], anchor, p)
                if role:
                    extra.append(role)
    total = 0
    if ct is not None:
        songs += (ct.get('bai') or {}).get('gt') or []
        total = (ct.get('bai') or {}).get('tong') or 0
        years = {int(y) for y in (ct.get('nam') or {}).get('gt') or [] if str(y).isdigit()}
        # dòng của một mục người / bài: không chen tên chương trình truyền hình vào (chi tiết đó hỏi tiếp mới nêu)
        more = CT.mo_ta(ct, bo=('bai', 'nam', 'quan_he') + (() if it.get('type') in PROGRAM_TYPES else ('chuong_trinh',)) + tuple(it.get('_bo_ct') or ()))
        if more:
            extra.insert(0, more)
    own = DLG.strip_accents(DLG.canon(_name(it['id']) if it['id'] in DLG.D['node'] else DLG.orig(it['name'])))
    songs = list(dict.fromkeys(s for s in songs if s and DLG.strip_accents(DLG.canon(s)) != own))
    total = max(total, len(songs))
    shown = songs[:SO_TAC_PHAM if ct is not None else 2]
    wanted = {int(y) for y in (want_years or ()) if str(y).isdigit()}
    hit = sorted(years & wanted) if wanted else []
    year = ', '.join(str(y) for y in (hit or sorted(years)[:3])) or None
    if DOM.INTL and not wanted:
        year = _period(it) or year
    song_txt = ', '.join(shown) + (f' và {total - len(shown)} {DOM.NHAN_BAI} khác' if ct is not None and total > len(shown) else '') if shown else None
    line = FS.edge_detail(_name(it['id']) if it['id'] in DLG.D['node'] else DLG.orig(it['name']), song_txt, year)
    extra = list(dict.fromkeys(x for x in extra if x))
    if len(extra) > 1 and 'người thân' in extra:
        extra.remove('người thân')
    src = {v.get('nguon', 'canh') for v in it['via']}
    tag = 'cạnh + hồ sơ' if src == {'canh', 'ho_so'} else 'hồ sơ' if src == {'ho_so'} else None
    if DOM.INTL:
        extra = _drop_covered_roles(extra)
        if tag:
            # nguồn của mục (cạnh đồ thị / cột hồ sơ) là thông tin gỡ lỗi: ghi vào vết luật, không in ra câu trả lời
            from app.nlu import rule_trace as RT
            RT.hit('X.nguon_muc', slot=str(it['id']), note=tag)
            tag = None
    extra = extra[:2] + ([f'chưa ghi {it["_thieu"]} cụ thể'] if it.get('_thieu') and not DOM.INTL else []) + ([tag] if tag else [])
    return line + (f' ({", ".join(extra)})' if extra else '')


PROGRAM_TYPES = {'CHUONG_TRINH', 'TIET_MUC', 'CUOC_THI', 'SU_KIEN'}


def keep_answer_type(items, want, targets=()):
    """Lọc mục danh sách theo loại đáp án: chương trình / tiết mục / cuộc thi / sự kiện chỉ giữ khi câu hỏi chờ đúng loại đó
    (want), hoặc khi khoá quan hệ chỉ trỏ tới các loại đó (vd. cuộc thi). Không rõ loại đáp án mà lọc xong rỗng thì giữ nguyên."""
    want, targets = set(want or ()), set(targets or ())
    expected = want or (targets - PROGRAM_TYPES) or targets
    if not expected:
        return items
    typ = lambda it: it.get('type') or DLG.D['node'].get(it.get('id'), {}).get('type')
    out = [it for it in items if typ(it) not in PROGRAM_TYPES - expected]
    return out if out or want else items


SO_TAC_PHAM = 3
SO_GAN_CHI_TIET = 40


_HAS_DETAIL = {}


def key_has_detail(base, main):
    """Khoá có ghi chi tiết chính (vd. trạng thái hợp đồng) trên ÍT NHẤT một cạnh của đồ thị không; không có ở đâu cả thì không nhắc
    «chưa ghi … cụ thể» ở từng dòng (đó là đặc điểm của cả nguồn dữ liệu, không phải thiếu sót của từng mục)."""
    k = (base, main)
    if k not in _HAS_DETAIL:
        e = CAT.CATALOG.get(base) or {}
        props = [p for c in e.get('chi_tiet') or [] if c['ten'] == main and c['nguon'] == 'thuoc_tinh' for p in c['truy_van'] if ':' not in p and not p.startswith('@')]
        if not props:
            _HAS_DETAIL[k] = True
        else:
            rows = DLG.D['q']('MATCH ()-[r]->() WHERE type(r) IN $t AND any(p IN $ps WHERE r[p] IS NOT NULL) RETURN 1 AS c LIMIT 1', t=list(e.get('loai_canh') or []), ps=props) or []
            _HAS_DETAIL[k] = bool(rows)
    return _HAS_DETAIL[k]


def attach_details(base, a, unknown, items):
    """Gắn chi tiết (theo khai báo chi_tiet của khoá) cho các mục hiển thị; đẩy bản ghi chi tiết vào ngăn bằng chứng."""
    cap = []
    for it in items[:SO_GAN_CHI_TIET]:
        edges = [ed for v in it['via'] for ed in v['edges']]
        edges += [{'rel': None, 'p': {'nam_nut': p.get('nam_nut')}} for p in it.get('props') or [] if p.get('nam_nut')]
        x = {'nguon': a if unknown == 'dich' else it['id'], 'dich': it['id'] if unknown == 'dich' else a, 'edges': edges, '_it': it}
        cap.append(x)
    CT.tinh(base, cap)
    main = CT.chinh(base)
    for x in cap:
        x['_it']['ct'] = x['ct']
        if main and main != 'nam' and main not in x['ct'] and x['edges'] and not str(x['_it']['id']).startswith('txt:') and (not DOM.INTL or key_has_detail(base, main)):
            x['_it']['_thieu'] = CAT.CHI_TIET_TEN.get(main, (main,))[0]
    _M().record_details([CT.ban_ghi(x) for x in cap])
    return cap


def performance_note(tm_name, song_name):
    parts = re.split(r'\s+[–—-]\s+', DLG.orig(tm_name or ''), maxsplit=1)
    base, show = parts[0], (parts[1] if len(parts) > 1 else '')
    same = DLG.strip_accents(DLG.canon(base)) == DLG.strip_accents(DLG.canon(DLG.orig(song_name or '')))
    if not same:
        return f'biểu diễn trong {DLG.orig(tm_name)}'
    return f'biểu diễn trong {show}' if show else None


def _want_years(cons):
    v = (cons or {}).get('nam')
    return [y for y in re.findall(r'(?:1[89]|20)\d\d', str(v or ''))]


def _unit_of(items):
    types = {DLG.D['node'].get(it['id'], {}).get('type') for it in items}
    return {'BAI_HAT': 'bài', 'ALBUM': 'album', 'GIAI_THUONG': 'giải', 'CUOC_THI': 'cuộc thi', 'CONG_TY': 'hãng đĩa' if DOM.INTL else 'công ty'}.get(next(iter(types)) if len(types) == 1 else None, 'người' if types <= {'NGUOI', 'NHOM_NHAC'} else 'tác phẩm')


def _evidence(anchor, items, keys):
    M = _M()
    arc = [{'s': e['s'], 't': e['t'], 'rel': e['rel'], 'nguon': 'canh'} for it in items[:40] for v in it['via'] for e in v['edges'] if e.get('s') and e.get('t')]
    arc += [{'s': anchor, 't': it['id'], 'rel': 'HO_SO:' + v['cot'], 'nguon': 'ho_so'} for it in items[:40] for v in it['via'] if v.get('nguon') == 'ho_so']
    M.record_evidence(arc=arc, neo=[anchor], asked=keys)


def _cons_text(cons):
    parts = []
    if cons.get('vai_tro'):
        parts.append(CQ.ROLE_TEXT.get(cons['vai_tro'], cons['vai_tro']))
    if cons.get('mua'):
        parts.append(f'mùa {cons["mua"]}')
    if cons.get('nam'):
        parts.append(CQ.bounds_text(cons['nam_so']) if cons.get('nam_so') else f'năm {cons["nam"]}')
    return ', '.join(parts)


def applies(x):
    base = x.get('catalog') or CAT.base_key(x.get('relation'))
    a = x.get('subject')
    if not base or base not in CAT.CATALOG or not a or a not in DLG.D['node'] or x.get('object') or x.get('thanh_vien') or x['type'] not in ('list', 'count', 'value', 'other'):
        return None
    # nút bài dựng từ tên tác phẩm ghi trên cạnh ('bai:…', dialogue.D['bai_canh']) không có trong đồ thị: Cypher danh mục không thấy nó,
    # để luồng dialogue.fetch (đọc bai_canh) trả lời
    if DOM.INTL and str(a).startswith('bai:'):   # nhạc Việt: giữ như cũ
        return None
    e = CAT.CATALOG[base]
    a_type = DLG.D['node'][a]['type']
    unknown = CAT.unknown_side(base, a_type, x.get('an_so'), x.get('relation'), DLG.D['node'][a].get('subtypes') or (), x.get('loai_phu') or ())
    if (unknown == 'dich' and a_type not in e['nguon']) or (unknown == 'nguon' and a_type not in e['dich']):
        alt = next((k for k in CAT.CATALOG if k != base and k not in CAT.KHOA_AN and CAT.CATALOG[k]['ho'] == e['ho'] and a_type in (CAT.CATALOG[k]['dich'] if unknown == 'nguon' else CAT.CATALOG[k]['nguon'])), None)
        if not alt:
            return None
        from app.nlu import rule_trace as RT
        RT.hit('6.4', 'relation')
        base, e = alt, CAT.CATALOG[alt]
    cons = CQ.normalize_constraints(x.get('constraints'))
    for k, v in CQ.constraints_from_text(x.get('cau') or '').items():
        cons.setdefault(k, v)
    cons = {k: v for k, v in cons.items() if k in e['rang_buoc'] or (k == 'nam_so' and 'nam' in e['rang_buoc'])}
    if 'nam' not in cons:
        cons.pop('nam_so', None)
    inverse = unknown == 'nguon' and a_type not in CAT.PERSON
    composed_only = False
    want0 = CAT.ANSWER_TYPE.get(x.get('loai_dap_an') or '', set())
    targets0 = e['nguon'] if unknown == 'nguon' else e['dich']
    narrow = bool(want0) and bool(want0 & targets0) and not (targets0 <= want0) and not (targets0 <= CAT.PERSON)
    # quốc tế: câu hỏi tiếp kế thừa quan hệ (luật 4.5) trả lời bằng danh mục như câu gốc (không rơi về luồng viết tự do)
    # quốc tế: câu tiếp kế thừa quan hệ, và câu ĐẾM (đếm theo đúng một chiều đọc từ câu – an_so do C.1 / vai chủ ngữ quyết định – thay vì
    # luồng cũ cộng cả hai chiều cạnh) trả lời bằng danh mục
    if not (inverse or cons or narrow) and not e.get('luon_ap') and not x.get('_ep_danh_muc') and not (DOM.INTL and (x.get('ke_thua') or x['type'] == 'count' or (x['type'] == 'value' and x.get('loai_dap_an') == 'NAM'))):
        want = want0
        if not want or not any(len(p) > 1 for p in e['duong']):
            return None
        items = CQ.fetch(base, a, unknown, sorted(want))
        composed_only = bool(items) and all(len(v['path']) > 1 for it in items for v in it['via'])
        if not composed_only:
            return None
    if e.get('luon_ap') and not (inverse or cons):
        from app.nlu import rule_trace as RT
        RT.hit('6.3')
    if base in ('cung_nhom', 'lam_chung_bai', 'sang_tac_bai'):
        from app.nlu import rule_trace as RT
        RT.hit('1.4', note=base)
    return {'base': base, 'unknown': unknown, 'cons': cons, 'entry': e, 'a_type': a_type}


def _path_groups(e, items):
    spec = e.get('nhom_duong') or []
    if not spec:
        return []
    out = {label: [] for _, label in spec}
    for it in items:
        kinds = {tuple(t for t, _ in v['path']) for v in it['via']}
        kinds |= {(t, CAT.DUONG_TIET_MUC) for v in it['via'] if v.get('qua_tiet_muc') for t, _ in v['path'][:1]}
        label = next((lb for p, lb in spec if p in kinds or tuple(reversed(p)) in kinds), spec[-1][1])
        out[label].append(it)
    return [(lb, its) for lb, its in out.items() if its]


def _weight(it):
    works = set()
    for v in it['via']:
        for mid_id, mid_name in v['mid']:
            works.add(mid_id or mid_name)
        for ed in v['edges']:
            if ed['p'].get('bai'):
                for b_ in str(ed['p']['bai']).split(','):
                    works.add(DLG.strip_accents(b_.strip(' «»"').lower()))
    works.discard(None)
    return len(works) or len(it['via'])


def catalog_tier1(x):
    plan = applies(x)
    if not plan:
        return None
    a, base, unknown, e = x['subject'], plan['base'], plan['unknown'], plan['entry']
    targets = e['nguon'] if unknown == 'nguon' else e['dich']
    want = (set(x.get('loai_dap_an_tap') or ()) or CAT.ANSWER_TYPE.get(x.get('loai_dap_an') or '', set())) & set(targets)
    res = CQ.run(base, a, unknown, plan['cons'], sorted(want or targets), cols=x.get('_cot'), edge_filter=x.get('_loc_canh'))
    items = keep_answer_type(res['ket_qua'], want, targets)
    if DOM.INTL:
        items = [it for it in items if not placeholder_label(it['id'])]
    tong_truoc = len(items)
    if x.get('loai_tru'):   # «ngoài A ra, còn ai …» / «còn ai khác»: bỏ các mục đã nêu khỏi đáp án
        items = [it for it in items if it['id'] not in set(x['loai_tru'])]
    if x.get('chi_trong'):   # «ai trong số họ …»: chỉ giữ mục thuộc danh sách vừa hiển thị
        items = [it for it in items if it['id'] in set(x['chi_trong'])]
    items, nation_ = nation_filter(items, x.get('cau') or '')
    if DOM.INTL and x.get('_gioi_ho_so'):
        # «mẹ của X» trên cột gộp cha_me: bỏ giá trị hồ sơ có giới tính ghi kèm khác vai được hỏi (không rõ giới tính thì giữ)
        items = [it for it in items if not any(v.get('nguon') == 'ho_so' and v.get('gioi') and v['gioi'] != x['_gioi_ho_so'] for v in it['via'])]
    for it in items:
        it['_mot_cot'] = bool(x.get('_cot'))
        if DOM.INTL and x.get('_bo_ct'):
            it['_bo_ct'] = tuple(x['_bo_ct'])
    subtypes = [s for s in (x.get('loai_phu') or []) if s in SUBTYPE_NOUN]
    if subtypes:
        want_st = set().union(*[PERFORMER.get(s, {s}) if DOM.INTL else {s} for s in subtypes])
        keep_group = DOM.INTL and 'CA_SI' in subtypes   # «ca sĩ» gồm cả nhóm nhạc; «DJ», «rapper» thì không
        nghe_ = lambda i: DLG.strip_accents(str(((DLG.D.get('TT') or {}).get(i) or {}).get('nghe_nghiep') or '').lower())
        # nghề: nhãn loại phụ của nút HOẶC chữ nghề trong hồ sơ (loại phụ có thể thiếu: DJ chỉ ghi ở nghe_nghiep)
        by_text = lambda i: DOM.INTL and any(re.search(r'(?<!\w)' + re.escape(DLG.strip_accents(SUBTYPE_NOUN.get(s_, s_).lower())) + r'(?!\w)', nghe_(i)) for s_ in want_st)
        narrowed = [it for it in items if set(DLG.D['node'].get(it['id'], {}).get('subtypes') or []) & want_st or by_text(it['id'])
                    or (keep_group and DLG.D['node'].get(it['id'], {}).get('type') == 'NHOM_NHAC')]
        items = narrowed or items
        if not narrowed:
            subtypes = []
    A = _name(a)
    keys = sorted({t for path in e['duong'] for t, _ in path})
    _evidence(a, items, keys)
    cap = attach_details(base, a, unknown, items)
    verb = CAT.WORDING.get(base, ('liên quan tới', 'liên quan tới'))[0]
    if items and (x.get('phep') == 'xep_hang' or (x.get('constraints') or {}).get('xep_hang')):
        from app.nlu import rule_trace as RT
        scored = sorted(((_weight(it), it) for it in items), key=lambda t: (-t[0], -(t[1].get('pr') or 0)))
        best = scored[0][0]
        win = [it for w_, it in scored if w_ == best]
        RT.hit('R.2', note=f'{base}:{best}')
        unit = 'bài' if any(v.get('mid') or any(ed['p'].get('bai') for ed in v['edges']) for it in items for v in it['via']) else 'lần'
        who = FS.join_words([_name(it['id']) if it['id'] in DLG.D['node'] else DLG.orig(it['name']) for it in win])
        head = (f'Theo dữ liệu hiện có, {who} {verb} {A} nhiều nhất ({best} {unit})' if unknown == 'nguon'
                else f'Theo dữ liệu hiện có, {A} {verb} {who} nhiều nhất ({best} {unit})')
        tl = FS.list_block(head, [f'{_detail(it, None, a)}: {w_} {unit}' for w_, it in scored[:RANK_K]])
        return {'tra_loi': tl, 'cong_cu': 'xep_hang', 'mau': True, 'dap_an': {'co': True, 'ids': [it['id'] for it in win if it['id'] in DLG.D['node']], 'so': len(win)},
                'thuc_the': [{'id': a, 'name': A}]}
    noun = _noun({it['type'] for it in items} or set(want or targets), subtypes)
    relaxed = (f'Mình không thấy ghi nhận khớp đủ điều kiện ({CQ.describe_relaxed(res["da_noi"])}), nên nới điều kiện đó. ' if res['da_noi'] else '')
    ctext = _cons_text(res['con_ap'])
    if not items and x.get('loai_tru') and tong_truoc:
        ten_ = ', '.join(_name(i) for i in x['loai_tru'][:3] if i in DLG.D['node']) + (' …' if len(x['loai_tru']) > 3 else '')
        return {'tra_loi': f'Ngoài {ten_}, mình chưa thấy ghi nhận thêm ai: đó là toàn bộ {tong_truoc} mục mình có.', 'cong_cu': 'quan_he', 'mau': True,
                'dap_an': {'co': False, 'ids': [], 'so': 0, 'trang_thai': 'CHUA_GHI_NHAN'}, 'thuc_the': [{'id': a, 'name': A}]}
    if not items:
        tail = f' ({_cons_text(plan["cons"])})' if plan['cons'] else ''
        tl = (f'Mình chưa thấy ghi nhận {noun} nào {verb} {A}{tail}.' if unknown == 'nguon' else f'Mình chưa thấy ghi nhận {A} {verb} {noun} nào{tail}.')
        if plan['cons'].get('thu_hang') and unknown != 'nguon':
            # the rank filter emptied the list: say so and show what the person did take part in, instead of implying "never took part"
            rest = {k: v for k, v in plan['cons'].items() if k != 'thu_hang'}
            tail_ = f' ({_cons_text(rest)})' if _cons_text(rest) else ''
            tl = f'Mình chưa thấy ghi nhận {A} đạt {CQ.RANK_TEXT.get(plan["cons"]["thu_hang"], plan["cons"]["thu_hang"])} ở {noun} nào{tail_}.'
            res2 = CQ.run(base, a, unknown, rest, sorted(want or targets), cols=x.get('_cot'), edge_filter=x.get('_loc_canh'))
            other = keep_answer_type(res2['ket_qua'], want, targets)
            if other:
                tl += '\n' + FS.list_block(f'{A} có {verb} {len(other)} {noun}', [_detail(it, None, a) for it in other[:8]])
        return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'ids': [], 'so': 0, 'trang_thai': 'CHUA_GHI_NHAN'}, 'thuc_the': [{'id': a, 'name': A}]}
    n = len(items)
    if unknown != 'nguon' and noun and verb.endswith(' ' + noun):
        verb = verb[:-len(noun)].rstrip()  # «thuộc dòng nhạc 3 dòng nhạc» → «thuộc 3 dòng nhạc»
    if res['con_ap'].get('thu_hang') and unknown == 'nguon':
        lead = CQ.RANK_TEXT[res['con_ap']['thu_hang']].capitalize() + f' {A}' + (f' {ctext}' if ctext else '')
    elif unknown == 'nguon':
        lead = f'{n} {noun} {verb} {A}' + (f' ({ctext})' if ctext else '')
    else:
        lead = f'{A} {verb} {n} {noun}' + (f' ({ctext})' if ctext else '')
    if x.get('_ngoai_nhom'):
        lead = 'Ngoài những người cùng nhóm, ' + lead
    elif x.get('loai_tru'):
        lead = f'Ngoài {", ".join(_name(i) for i in x["loai_tru"][:3] if i in DLG.D["node"])}{" …" if len(x["loai_tru"]) > 3 else ""}, ' + lead[:1].lower() + lead[1:]
    elif x.get('chi_trong'):
        lead = f'Trong những người vừa nêu, ' + lead[:1].lower() + lead[1:]
    if nation_:
        lead += f' (người {nation_})'
    main_path = tuple(e['duong'][0]) if e.get('duong') else None
    only_side = [it for it in items if main_path and not any(tuple(v['path']) == main_path or v.get('nguon') == 'ho_so' for v in it['via'])]
    if x['type'] == 'count' and DOM.INTL and len(e.get('duong') or []) > 1 and only_side and len(only_side) < n:
        # đếm theo ĐƯỜNG CHÍNH của khoá (thành viên = cạnh THANH_VIEN); người chỉ nối qua đường phụ (tách nhóm đi solo) nêu riêng,
        # không cộng chung thành «6 nhóm nhạc / thành viên»
        main_items = [it for it in items if it not in only_side]
        k_ = len(main_items)
        head = (f'Theo những gì mình ghi nhận, có {k_} {noun} {verb} {A}' if unknown == 'nguon' else f'Theo những gì mình ghi nhận, {A} {verb} {k_} {noun}') + (f' ({ctext})' if ctext else '')
        tl = relaxed + FS.list_block(head, FS.capped([_detail(it, _want_years(res['con_ap'] or plan['cons']), a) for it in main_items], k_, _unit_of(main_items), 10))
        from app.nlu.relation_meaning import VERB as RVERB
        t2 = e['duong'][1][0][0]
        v2 = RVERB.get((t2, '>'), t2.lower())
        tl += '\n' + FS.list_block(f'Ngoài ra {len(only_side)} {noun} {v2} {A}' if unknown == 'nguon' else f'Ngoài ra {A} {v2} {len(only_side)} {noun}',
                                    [_detail(it, None, a) for it in only_side[:10]])
    elif x['type'] == 'count':
        head = (f'Theo những gì mình ghi nhận, có {n} {noun} {verb} {A}' if unknown == 'nguon' else f'Theo những gì mình ghi nhận, {A} {verb} {n} {noun}') + (f' ({ctext})' if ctext else '')
        tl = relaxed + FS.list_block(head, FS.capped([_detail(it, _want_years(res['con_ap'] or plan['cons']), a) for it in items], len(items), _unit_of(items), 10))
    elif n == 1 and res['con_ap'].get('thu_hang'):
        tl = relaxed + f'{lead}: {_detail(items[0], _want_years(res['con_ap'] or plan['cons']), a)}.'
    else:
        groups = _path_groups(e, items)
        if len(groups) > 1:
            blocks = []
            for label, its in groups:
                nn = _noun({it['type'] for it in its})
                head = f'{len(its)} {nn} {label} {A}' if unknown == 'nguon' else f'{A} {label}: {len(its)} {nn}'
                blocks.append(FS.list_block(head, FS.capped([_detail(it, _want_years(res['con_ap'] or plan['cons']), a) for it in its], len(its), _unit_of(its), 30)))
            tl = relaxed + f'{lead}, theo {len(groups)} nhóm:\n\n' + '\n\n'.join(blocks)
        else:
            tl = relaxed + FS.list_block(lead, FS.capped([_detail(it, _want_years(res['con_ap'] or plan['cons']), a) for it in items], len(items), _unit_of(items), 30))
    src = {it['id']: it.get('nguon') or ['canh'] for it in items}
    out = {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [it['id'] for it in items if it['id'] in DLG.D['node']], 'so': n, 'nguon': src},
           'thuc_the': [{'id': a, 'name': A}]}
    if DOM.INTL and x.get('_cot'):
        # giới tính của từng mục (ghi kèm cột hồ sơ, hoặc của nút) cho tiêu đề «Vợ / Chồng / Cha / Mẹ của X» ở profile_tier1
        from app.retrieval import profile as PROF
        out['_gioi_muc'] = [next((v['gioi'] for v in it['via'] if v.get('gioi')), None)
                            or (None if str(it['id']).startswith('txt:') else PROF.gender(it['id'])) for it in items]
    return out


def duet_songs_tier1(x):
    a = x.get('subject')
    if x.get('relation') != 'hat_cung' or (x.get('constraints') or {}).get('loai_dich') != 'BAI_HAT' or not a or x.get('object') or a not in DLG.D['node']:
        return None
    rs = DLG.D['q']("MATCH (a:Entity {node_id:$a})-[e:SONG_CA|HOP_CA]-(b:Entity) RETURN b.node_id AS b, type(e) AS t, e.bai AS bai, e.hinh_thuc AS hf, e.nam AS nam", a=a) or []
    songs, arc = {}, []
    for r in rs:
        for name in [t.strip() for t in re.split(r';', str(r['bai'] or '')) if t.strip()]:
            k = DLG.strip_accents(DLG.canon(name))
            it = songs.setdefault(k, {'ten': name, 'voi': [], 'nam': r['nam']})
            if r['b'] not in it['voi']:
                it['voi'].append(r['b'])
        if r['bai']:
            arc.append({'s': a, 't': r['b'], 'rel': r['t']})
    A = _name(a)
    _M().record_evidence(arc=arc, neo=[a], asked=['SONG_CA', 'HOP_CA'])
    if not songs:
        return {'tra_loi': f'Mình chưa thấy ghi nhận tên bài nào {A} hát chung với người khác.', 'cong_cu': 'quan_he', 'mau': True,
                'dap_an': {'co': False, 'ids': [], 'trang_thai': 'CHUA_GHI_NHAN'}, 'thuc_the': [{'id': a, 'name': A}]}
    items = [f"{it['ten']} (với {', '.join(_name(b) for b in it['voi'])})" for it in songs.values()]
    tl = FS.list_block(f'{A} hát chung {len(items)} bài', FS.capped(items, len(items), 'bài', 30))
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': list(dict.fromkeys(b for it in songs.values() for b in it['voi'])), 'so': len(items)},
            'thuc_the': [{'id': a, 'name': A}]}


def key_verb(base, unknown):
    """Động từ «X … A» khi X là vế chưa biết (unknown) của khoá base: X ở vế nguồn (hoặc khoá đối xứng) đọc WORDING[0], vế đích đọc WORDING[1]."""
    e = CAT.CATALOG.get(base) or {}
    w = CAT.WORDING.get(base) or ('liên quan tới', 'liên quan tới')
    return w[0] if e.get('doi_xung') or unknown != 'dich' else w[1]


def near_common(members, asked, unknown=None, limit=5):
    """Khi KHÔNG ai nối được với mọi thành viên bằng đúng quan hệ hỏi (asked thuộc họ CAT.HO_SANG_TAO): tìm người nối được với mọi thành viên
    qua các khoá CÙNG HỌ (vd. sản xuất cho A, viết bài cho B). Trả danh sách dòng «X sản xuất cho A và viết bài cho B»; ưu tiên người có nhiều
    thành viên nối bằng đúng quan hệ hỏi, rồi độ nổi bật. Chỉ dùng cho đồ thị quốc tế."""
    base = CAT.base_key(asked)
    if not DOM.INTL or base not in CAT.HO_SANG_TAO or len(members) < 2:
        return []
    unknown = unknown if unknown in ('nguon', 'dich') else (CAT.MEANING_KEY.get(asked, (None, None))[1] or 'nguon')
    links, pr = {}, {}
    for k in CAT.HO_SANG_TAO:
        if k not in CAT.CATALOG:
            continue
        side = 'nguon' if CAT.CATALOG[k]['doi_xung'] else unknown
        for a in members:
            for it in CQ.fetch(k, a, side, answer_types=sorted(CAT.PERSON)):
                if it['id'] in members or it['id'] not in DLG.D['node']:
                    continue
                links.setdefault(it['id'], {}).setdefault(a, []).append(k)
                pr[it['id']] = it.get('pr') or 0
    order = {k: n for n, k in enumerate((base,) + tuple(k for k in CAT.HO_SANG_TAO if k != base))}
    out = []
    for xid, by in links.items():
        if len(by) < len(members) or all(base in by[a] for a in members):
            continue   # chưa nối đủ mọi thành viên, hoặc đã nối đủ bằng đúng quan hệ hỏi (thuộc đáp án chặt, không phải «gần nhất»)
        parts = []
        for a in members:
            k = min(by[a], key=lambda k_: order[k_])
            parts.append((key_verb(k, unknown), a))
        n_exact = sum(base in by[a] for a in members)
        out.append((-n_exact, -pr.get(xid, 0), _name(xid), xid, parts))
    out.sort(key=lambda r: r[:3])
    lines = []
    for *_, xid, parts in out[:limit]:
        txt, prev = [], None
        for v, a in parts:
            txt.append(f'{_name(a)}' if v == prev else f'{v} {_name(a)}')
            prev = v
        lines.append(f'{_name(xid)} ' + ' và '.join(txt))
    if lines:
        from app.nlu import rule_trace as RT
        RT.hit('X.gan_nhat', note=f'{base}:{len(out)}')
    return lines


def near_block(members, asked, unknown=None):
    """Khối văn bản «Gần nhất …» nối sau câu trả lời chặt rỗng; '' nếu không có ai."""
    lines = near_common(members, asked, unknown)
    if not lines:
        return ''
    base = CAT.base_key(asked)
    verb = key_verb(base, unknown if unknown in ('nguon', 'dich') else 'nguon')
    return FS.list_block(f'Gần nhất (không phải cùng «{verb}» mọi người được hỏi, mà qua quan hệ sáng tác / sản xuất / hợp tác gần)', lines)


def compare_set_tier1(x):
    members = [i for i in (x.get('thanh_vien') or [x.get('subject'), x.get('object')]) if i in DLG.D['node']][:2]
    base = CAT.base_key(x.get('relation')) or x.get('catalog')
    if base == 'giai' and re.search(r'cuộc thi', (x.get('cau') or '').lower()):
        base = 'cuoc_thi'  # "cùng đạt giải ở một cuộc thi": contest prizes are DAT_GIAI_CUOC_THI, not award edges
    if len(members) < 2 or not base or base not in CAT.CATALOG:
        return None
    a, b = members
    e = CAT.CATALOG[base]
    unknown = 'dich' if DLG.D['node'][a]['type'] in e['nguon'] else 'nguon'
    if DOM.INTL and x.get('an_so') in ('nguon', 'dich') and DLG.D['node'][a]['type'] in (e['nguon'] & e['dich']) and not e['doi_xung']:
        unknown = x['an_so']   # khoá người → người có hướng (sản xuất, ảnh hưởng): vế chung là vế câu hỏi chỉ ra («chung nhà sản xuất» = nguồn)
    kq = CQ.common(base, a, b, unknown)
    A, B = _name(a), _name(b)
    if DOM.INTL:
        verb = CAT.WORDING.get(base, ('liên quan tới', 'liên quan tới'))[1 if unknown == 'nguon' and not e['doi_xung'] else 0]
        seen_ = {it.get('type') for it in kq['chung'] + kq['rieng_a'] + kq['rieng_b'] if it.get('type')}
        noun = _noun(seen_ or (e['dich'] if unknown == 'dich' else e['nguon']))
    else:   # nhạc Việt: giữ như cũ
        verb = CAT.WORDING.get(base, ('liên quan tới',))[0]
        noun = _noun(e['dich'] if unknown == 'dich' else e['nguon'])
    names = lambda its: ', '.join((_name(it['id']) if it['id'] in DLG.D['node'] else DLG.orig(it['name'])) for it in its[:6]) + (f' và {len(its) - 6} {noun} khác' if len(its) > 6 else '')
    arc = [{'s': ed['s'], 't': ed['t'], 'rel': ed['rel']} for it in kq['chung'][:12] for v in it['via'] for ed in v['edges'] if ed.get('s') and ed.get('t')]
    _M().record_evidence(arc=arc, neo=[a, b], asked=sorted({t for path in e['duong'] for t, _ in path}))
    if kq['chung']:
        head = 'Có, ' if x['type'] == 'yes_no' else ''
        tl = f'{head}{A} và {B} cùng {verb} {names(kq["chung"])}.'
        return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [it['id'] for it in kq['chung']], 'trang_thai': 'CO'},
                'thuc_the': [{'id': a, 'name': A}, {'id': b, 'name': B}]}
    side = []
    if kq['rieng_a']:
        side.append(f'{A} {verb} {names(kq["rieng_a"])}')
    if kq['rieng_b']:
        side.append(f'{B} {verb} {names(kq["rieng_b"])}')
    tl = f'Không, mình chưa thấy {A} và {B} có {noun} chung.' + (' ' + '; '.join(side) + '.' if side else '')
    if DOM.INTL:
        near_ = near_block([a, b], base, unknown)   # đáp án chặt rỗng: người gần nhất qua quan hệ cùng họ, ghi rõ nhãn
        if near_:
            tl += '\n\n' + near_
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'ids': [], 'trang_thai': 'CHUA_GHI_NHAN'},
            'thuc_the': [{'id': a, 'name': A}, {'id': b, 'name': B}]}


def _year_value(i, field):
    from app.retrieval import profile as PROF
    tt = (DLG.D.get('TT') or {}).get(i) or {}
    y = PROF.year_of(tt.get(field))
    if not y and field == 'ngay_sinh':
        y = (DLG.D.get('VAI_TRO', {}).get(i) or {}).get('nam')
    try:
        return int(y) if y else None
    except (TypeError, ValueError):
        return None


RE_DATE_DMY = re.compile(r'(?<!\d)(\d{1,2})\s+tháng\s+(\d{1,2})\s*,?\s+năm\s+(\d{4})(?!\d)')
RE_DATE_MY = re.compile(r'(?<!\d)tháng\s+(\d{1,2})\s*,?\s+năm\s+(\d{4})(?!\d)')
RE_DATE_NUM = re.compile(r'(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?!\d)')
RE_DATE_ISO = re.compile(r'(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)')
DATE_VERB = {'ngay_sinh': 'sinh', 'ngay_mat': 'mất'}


def _date_value(i, field):
    """(năm, tháng, ngày) cắt theo độ chi tiết hồ sơ ghi được: (y, m, d) / (y, m) / (y,) – hoặc None. Đọc «16 tháng 8 năm 1958»,
    «tháng 4 năm 1990», «16/8/1958», «1958-08-16»; chỉ có năm thì rơi về _year_value (kể cả năm suy từ vai trò)."""
    v = str(((DLG.D.get('TT') or {}).get(i) or {}).get(field) or '')
    m = RE_DATE_DMY.search(v)
    if m:
        d_, mo, y = map(int, m.groups())
        if 1 <= mo <= 12 and 1 <= d_ <= 31:
            return (y, mo, d_)
    m = RE_DATE_ISO.search(v)
    if m:
        y, mo, d_ = map(int, m.groups())
        if 1 <= mo <= 12 and 1 <= d_ <= 31:
            return (y, mo, d_)
    m = RE_DATE_NUM.search(v)
    if m:
        d_, mo, y = map(int, m.groups())
        if 1 <= mo <= 12 and 1 <= d_ <= 31:
            return (y, mo, d_)
    m = RE_DATE_MY.search(v)
    if m and 1 <= int(m.group(1)) <= 12:
        return (int(m.group(2)), int(m.group(1)))
    y = _year_value(i, field)
    return (y,) if y else None


def _date_text(t):
    return (f'ngày {t[2]} tháng {t[1]} năm {t[0]}' if len(t) == 3 else f'tháng {t[1]} năm {t[0]}' if len(t) == 2 else f'năm {t[0]}')


def _counted_role(base, q):
    """(vế, danh từ vai) khi câu so sánh nêu danh từ vai của khoá người → người có hướng (role_frame.ROLE_KEYS[..].danh_tu), vd «nhà sản xuất»
    → ('nguon', 'nhà sản xuất'); None nếu không nêu."""
    from app.nlu import role_frame as RF
    rk = RF.ROLE_KEYS.get(base) or {}
    if rk.get('doi_xung') or not rk.get('vai'):
        return None
    src = rk['vai'][0]
    for role, nouns in (rk.get('danh_tu') or {}).items():
        n = next((n for n in nouns if re.search(r'(?<!\w)' + re.escape(n) + r'(?!\w)', q)), None)
        if n:
            return ('nguon' if role == src else 'dich', n)
    return None


def compare_value_tier1(x):
    members = [i for i in (x.get('thanh_vien') or [x.get('subject'), x.get('object')]) if i in DLG.D['node']][:4]
    if len(members) < 2:
        return None
    from app.nlu import rule_trace as RT
    RT.hit('6.5')
    q = (x.get('cau') or '').lower()
    m = next(((re.search(p, q), d) for p, d in COMPARE_DIR if re.search(p, q)), (None, 'max'))
    phrase, direction = (m[0].group(0) if m[0] else 'hơn'), m[1]
    rel = x.get('relation_goc') if x.get('relation') == 'ngoai_danh_muc' and x.get('relation_goc') else x.get('relation')
    if DOM.INTL:
        md = re.search(DEATH_DIR[0][0], q) or re.search(DEATH_DIR[1][0], q)
        if md and not YEAR_FIELD.get(rel) and not CAT.base_key(rel):
            # «ai mất / qua đời trước (sau)»: so ngày mất, chiều theo trước / sau
            rel, phrase, direction = 'qua_doi', md.group(0), (DEATH_DIR[0][1] if re.search(DEATH_DIR[0][0], q) else DEATH_DIR[1][1])
    field = YEAR_FIELD.get(rel) or ('ngay_sinh' if re.search(AGE_PHRASE, phrase + ' ' + q) and not CAT.base_key(rel) else None)
    coarse = None   # (độ chi tiết dùng để so, ai thiếu ngày đầy đủ) khi phải so thô hơn ngày / tháng / năm
    shown = {}
    if field and DOM.INTL and field in DATE_VERB:
        # so NGÀY đầy đủ khi hồ sơ có; ai thiếu ngày / tháng thì cả nhóm so ở độ chi tiết chung (tháng / năm) và nói rõ
        dates = {i: _date_value(i, field) for i in members}
        got = {i: t for i, t in dates.items() if t}
        prec = min((len(t) for t in got.values()), default=3)
        vals = {i: (t[:prec] if t else None) for i, t in dates.items()}
        shown = {i: f'{DATE_VERB[field]} {_date_text(t)}' for i, t in got.items()}
        if prec < 3 and len(got) >= 2:
            coarse = (('năm', 'tháng')[prec - 1], [i for i, t in got.items() if len(t) < 3])
        unit = DATE_VERB[field]
        RT.hit('X.so_ngay', note=('ngay', 'thang', 'nam')[3 - prec] if got else 'thieu')
    elif field:
        vals = {i: _year_value(i, field) for i in members}
        unit = {'ngay_sinh': 'sinh năm', 'ngay_mat': 'mất năm', 'nam_hoat_dong': 'bắt đầu hoạt động năm'}[field]
    else:
        base = CAT.base_key(rel)
        if DOM.INTL and (not base or base not in CAT.CATALOG):
            # khung mất khoá (LLM ghi loại so_sanh_tap / tieu_chi rồi bước chuẩn hoá bỏ quan hệ) mà câu có ĐỘNG TỪ / giới từ của đúng một
            # khoá có hướng gắn vào các vế («A hay B ẢNH HƯỞNG TỚI nhiều nghệ sĩ hơn»): so theo khoá đó thay vì nói không có thước đo
            from app.nlu import frame_check as FC
            from app.nlu import question_frame as QF
            from app.nlu import role_frame as RF
            spans_ = [(sp, ids) for sp, _, ids in QF.named_frame(x.get('cau') or '', x.get('cau') or '')]
            hit_ = [k for k in CAT.CATALOG if k not in CAT.KHOA_AN and RF.role_key(k) and not CAT.CATALOG[k]['doi_xung']
                    and all(DLG.D['node'][i]['type'] in (CAT.CATALOG[k]['nguon'] | CAT.CATALOG[k]['dich']) for i in members)
                    and any(FC.side_from_text(k, i, x.get('cau') or '', spans_) for i in members)]
            if len(hit_) == 1:
                RT.hit('6.5', note='khoa_tu_dong_tu:' + hit_[0])
                base = hit_[0]
        if not base or base not in CAT.CATALOG:
            names_ = ', '.join(_name(i) for i in members[:-1]) + ' và ' + _name(members[-1])
            return {'tra_loi': f'Mình không có thước đo để so ai {phrase} giữa {names_}: dữ liệu của mình chỉ ghi quan hệ và thông tin hồ sơ, không có số liệu về mức độ nổi tiếng hay đánh giá.',
                    'cong_cu': 'so_sanh', 'mau': True, 'dap_an': {'co': False, 'ids': [], 'trang_thai': 'KHONG_THUOC_DO'},
                    'thuc_the': [{'id': i, 'name': _name(i)} for i in members]}
        e = CAT.CATALOG[base]
        won = lambda it: base != 'giai' or any(ed.get('rel') != 'DE_CU_GIAI' for v in it.get('via') or [] for ed in v.get('edges') or [])
        side_ = lambda i: 'dich' if DLG.D['node'][i]['type'] in e['nguon'] else 'nguon'
        role_ = _counted_role(base, q) if DOM.INTL else None
        if role_:
            # khoá người → người có hướng: «ai có nhiều NHÀ SẢN XUẤT hơn» đếm vế nhà sản xuất (nguồn), không phải người được sản xuất cho
            side_ = lambda i, r=role_: r[0]
        elif DOM.INTL and not e['doi_xung'] and any(DLG.D['node'][i]['type'] in e['nguon'] and DLG.D['node'][i]['type'] in e['dich'] for i in members):
            # khoá có hướng mà loại nút neo nằm ở CẢ HAI vế (người → người: ảnh hưởng, sản xuất, viết cho): vế đếm không suy được từ loại nút.
            # Đọc vai của các vế so sánh từ câu (giới từ / vị trí chủ ngữ: «A hay B ẢNH HƯỞNG TỚI nhiều nghệ sĩ hơn» → A, B là nguồn cảm
            # hứng → đếm người chịu ảnh hưởng); câu không chỉ ra thì theo khoá có hướng của khung (truyen_cam_hung_cho → vế nguồn).
            from app.nlu import frame_check as FC
            from app.nlu import question_frame as QF
            spans_ = [(sp, ids) for sp, _, ids in QF.named_frame(x.get('cau') or '', x.get('cau') or '')]
            sides_ = {FC.side_from_text(base, i, x.get('cau') or '', spans_) for i in members} - {None}
            mk_ = CAT.MEANING_KEY.get(x.get('relation')) or (None, None)
            fixed_ = next(iter(sides_)) if len(sides_) == 1 else (mk_[1] if mk_[0] == base and mk_[1] in ('nguon', 'dich') else None)
            if fixed_:
                RT.hit('6.5', note='ve_dem:' + fixed_)
                side_ = lambda i, s=fixed_: s
        vals = {i: len([it for it in CQ.fetch(base, i, side_(i)) if won(it)]) for i in members}
        counted_src_ = DOM.INTL and not role_ and not e['doi_xung'] and all(side_(i) == 'nguon' for i in members) and DLG.D['node'][members[0]]['type'] in e['dich']
        unit = f'có {{v}} {role_[1]}' if role_ else (f'{CAT.WORDING.get(base, ("", "liên quan tới"))[1]} {{v}} {_noun(e["nguon"])}' if counted_src_   # đếm vế nguồn: neo ở vế đích
                                                     else f'{"đoạt" if base == "giai" else CAT.WORDING.get(base, ("có",))[0]} {{v}} {_noun(e["dich"])}')
    known = {i: v for i, v in vals.items() if v is not None}
    missing = [i for i in members if i not in known]
    tail = (' Mình chưa có thông tin của ' + ', '.join(_name(i) for i in missing) + '.') if missing else ''
    if len(known) < 2:
        return {'tra_loi': 'Mình chưa đủ thông tin để so sánh.' + tail, 'cong_cu': 'so_sanh', 'mau': True, 'dap_an': {'co': False, 'ids': []},
                'thuc_the': [{'id': i, 'name': _name(i)} for i in members]}
    best = (min if direction == 'min' else max)(known.values())
    win = [i for i, v in known.items() if v == best]
    from app.core import pipeline as PL
    b_ = PL.EVIDENCE.get()
    if b_ is not None:
        for i in members:
            if i not in b_.setdefault('neo', []):
                b_['neo'].append(i)
        b_['gia_tri'] = {i: (shown[i] if i in shown else f'{unit} {v}' if field else unit.format(v=v)) for i, v in known.items()}
    detail = ', '.join(f'{_name(i)} {shown[i]}' if i in shown else f'{_name(i)} {unit} {v}' if field else f'{_name(i)} {unit.format(v=v)}' for i, v in known.items())
    src = '' if field else ' theo những gì mình ghi nhận'
    if len(win) == len(known):
        tl = f'Không ai {phrase}{src}: {detail}.'
        if coarse:
            tl = f'Mình chưa xác định được ai {phrase}: hồ sơ chưa ghi ngày {DATE_VERB[field]} đầy đủ của ' + ', '.join(_name(i) for i in coarse[1]) \
                 + f', nên chỉ so được theo {coarse[0]} và kết quả bằng nhau ({detail}).'
    else:
        tl = f'{" và ".join(_name(i) for i in win)} {phrase}{src} ({detail}).'
        if coarse:
            tl += f' (Hồ sơ chưa ghi ngày {DATE_VERB[field]} đầy đủ của ' + ', '.join(_name(i) for i in coarse[1]) + f' nên mình so theo {coarse[0]}.)'
    if x.get('khang_dinh') == 'so_sanh':
        claimed = x.get('subject') or members[0]
        verdict = 'Đúng' if claimed in win and len(win) < len(known) else 'Không đúng'
        RT.hit('E.3', note=verdict)
        tl = f'{verdict}. {tl}'
    return {'tra_loi': tl + tail, 'cong_cu': 'so_sanh', 'mau': True, 'dap_an': {'co': True, 'ids': win},
            'thuc_the': [{'id': i, 'name': _name(i)} for i in members]}


def union_tier1(x):
    keys = [k for k in x.get('hop_khoa') or [] if k in CAT.CATALOG]
    if not keys:
        return None
    a = x.get('subject')
    parts, ids, used = [], [], []
    for k in keys:
        at = DLG.D['node'][a]['type']
        side = (x.get('hop_ben') or {}).get(k) or CAT.unknown_side(k, at, None)
        for sd in (('dich', 'nguon') if side == 'ca_hai' else (side,)):
            r = catalog_tier1({**x, 'relation': CAT.directed_key(k, sd), 'catalog': k, 'an_so': sd, 'hop_khoa': None, 'type': 'list', '_ep_danh_muc': True})
            got = list((((r or {}).get('dap_an') or {}).get('nguon') or {}).keys()) or ((r or {}).get('dap_an') or {}).get('ids') or []
            if r and got:
                parts.append(r['tra_loi'])
                ids += [i_ for i_ in got if i_ not in ids]
                if k not in used:
                    used.append(k)
    if not parts:
        return None
    lead = f'{_name(a)} có {len(ids)} {_noun({DLG.D["node"][i]["type"] for i in ids if i in DLG.D["node"]})} liên quan, theo {len(used)} loại quan hệ:'
    if DOM.INTL and len(parts) == 1:
        lead = ''   # chỉ một loại quan hệ có kết quả: khối của chính loại đó đã có câu dẫn, không thêm «theo 1 loại quan hệ»
    return {'tra_loi': (lead + '\n\n' if lead else '') + '\n\n'.join(parts), 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [i for i in ids if i in DLG.D['node']], 'so': len(ids), 'khoa': used},
            'thuc_the': [{'id': a, 'name': _name(a)}]}


def profile_tier1(x):
    hit = CAT.COT_HOI.get(x.get('relation'))
    a = x.get('subject')
    if not hit or not a or a not in DLG.D['node'] or x.get('object') or x['type'] not in ('value', 'list', 'count', 'other'):
        return None
    key, t = hit
    words = t['khop_canh']
    M = _M()
    asked_word = None
    if t['cot'] == 'cha_me':
        q_ = (x.get('cau') or '').lower()
        has_me, has_cha = bool(re.search(r'(?<!\w)(?:mẹ|má)(?!\w)', q_)), bool(re.search(r'(?<!\w)(?:cha|bố)(?!\w)', q_))
        if has_me != has_cha:
            asked_word = 'Mẹ' if has_me else 'Cha'
            words = ('mẹ',) if has_me else ('cha',)

    def edge_ok(it):
        if t['loc_canh']:
            return any(all(e['p'].get(k) == v for k, v in t['loc_canh'].items()) for v_ in it['via'] for e in v_['edges'])
        if '*' in words:
            return True
        roles = [M.kin_role(it['id'], a, e['p']) or '' for v in it['via'] for e in v['edges'] if e.get('rel') == 'NGUOI_THAN']
        return any(w in r for r in roles for w in words)
    an_so = x.get('an_so')
    if DOM.INTL and t['ben'] in ('nguon', 'dich'):
        # cột hồ sơ nằm ở vế t['ben'] của khoá (thanh_vien_cu: cột của NHÓM = vế đích), nên ẩn số là vế kia. Không truyền thì khoá có
        # loại nút ở cả hai vế (NHOM_NHAC ∈ nguồn và đích của thanh_vien) rơi về chiều mặc định 'dich' và hỏi ngược «X là thành viên của ai»
        an_so = 'nguon' if t['ben'] == 'dich' else 'dich'
    r = catalog_tier1({**x, 'relation': key, 'catalog': key, 'type': 'list' if x['type'] in ('value', 'other') else x['type'], '_ep_danh_muc': True,
                       '_cot': [t['cot']], '_loc_canh': edge_ok, 'loai_dap_an': None, 'an_so': an_so,
                       # chi tiết đã là điều kiện lọc của cột (trang_thai = da_roi của «thành viên cũ») thì không lặp ở từng dòng
                       '_bo_ct': tuple(t['loc_canh']) if DOM.INTL else (),
                       # «mẹ / cha của X»: giữ đúng vai được hỏi trong cột gộp cha_me (giới tính ghi kèm từng giá trị)
                       '_gioi_ho_so': ('nu' if asked_word == 'Mẹ' else 'nam') if DOM.INTL and asked_word else None})
    gs_ = (r or {}).pop('_gioi_muc', None) or []
    if not r or not ((r.get('dap_an') or {}).get('so') or 0):
        return None
    lines = [ln.strip(' •') for ln in r['tra_loi'].split('\n')[1:] if ln.strip().startswith('•')]
    word = asked_word or t['nhan'].capitalize()
    known = {g_ for g_ in gs_ if g_}
    if t['cot'] == 'vo_chong':
        g = DLG.NCTX.GENDER.get(a)
        word = 'Chồng' if g == 'nu' else 'Vợ' if g == 'nam' else 'Vợ / chồng'
        if DOM.INTL and known:
            # theo giới tính của chính người được liệt kê (không đoán từ giới tính của X): biết hết và cùng giới → «Vợ» / «Chồng»;
            # khác giới nhau hoặc trái với cách đoán theo X → «Vợ / chồng»
            by_val = {'nu': 'Vợ', 'nam': 'Chồng'}
            if len(known) == 1 and None not in gs_:
                word = by_val[next(iter(known))]
            elif len(known) > 1 or by_val[next(iter(known))] != word:
                word = 'Vợ / chồng'
    elif DOM.INTL and not asked_word and t['cot'] in ('cha_me', 'con') and known and None not in gs_:
        word = ({'cha_me': {'nam': 'Cha', 'nu': 'Mẹ'}, 'con': {'nam': 'Con trai', 'nu': 'Con gái'}}[t['cot']][next(iter(known))]
                if len(known) == 1 else 'Cha mẹ' if t['cot'] == 'cha_me' else word)
    if DOM.INTL:   # nhãn vai trùng chính dòng dẫn («Chồng của Beyoncé là Jay-Z (chồng)») là lặp
        lines = [re.sub(r'\s*\(' + re.escape(word.lower()) + r'\)', '', ln) for ln in lines]
    r['tra_loi'] = f'{word} của {_name(a)} là {lines[0]}.' if len(lines) == 1 else FS.list_block(f'{word} của {_name(a)} ({len(lines)})', lines)
    return r


RANK_K = 5


def _one_hop(key, side_from):
    e = CAT.CATALOG.get(key) or {}
    out = []
    for path in e.get('duong') or []:
        if len(path) != 1:
            return None
        t, d = path[0]
        if d == '~':
            out.append(f'-[:{t}]-')
        elif side_from == 'nguon':
            out.append(f'-[:{t}]->')
        else:
            out.append(f'<-[:{t}]-')
    return out


def set_expr(anchor):
    at = DLG.D['node'].get(anchor, {}).get('type')
    if at not in CAT.TAP_NEO:
        return []
    keys = []
    for k, e in CAT.CATALOG.items():
        if at in e['dich'] and 'NGUOI' in e['nguon'] and 'NGUOI' not in e['dich']:
            keys.append((k, 'dich'))
        elif at in e['nguon'] and 'NGUOI' in e['dich'] and 'NGUOI' not in e['nguon']:
            keys.append((k, 'nguon'))
    return keys


def rank_tier1(x):
    if x.get('phep') != 'xep_hang' and (x.get('constraints') or {}).get('xep_hang') is None:
        return None
    g = x.get('subject')
    if not g or g not in DLG.D['node'] or DLG.D['node'][g]['type'] == 'NGUOI' or x.get('object'):
        return None
    from app.nlu import rule_trace as RT
    tap = [(k, sd) for k, sd in set_expr(g) if _one_hop(k, sd)]
    rel = x.get('relation')
    do_key = CAT.base_key(rel) if rel else None
    col = rel if rel in DLG.NAME_FIELD else None
    if not tap or not (do_key in CAT.CATALOG or col):
        RT.hit('R.1', note='khong_lap_duoc')
        return {'tra_loi': 'Mình chưa hỗ trợ xếp hạng kiểu này: chưa lắp được tập nghệ sĩ hoặc thước đo từ câu hỏi.', 'cong_cu': 'xep_hang', 'mau': True,
                'dap_an': {'co': False, 'ids': [], 'trang_thai': 'CHUA_HO_TRO'}, 'thuc_the': [{'id': g, 'name': _name(g)}]}
    members = []
    for k, sd in tap:
        for pat in _one_hop(k, sd):
            rows = DLG.D['q'](f"MATCH (g:Entity {{node_id:$g}}){pat}(p:Entity) WHERE p.type IN ['NGUOI', 'NHOM_NHAC'] RETURN DISTINCT p.node_id AS p", g=g) or []
            members += [r['p'] for r in rows if r['p'] not in members]
    if not members:
        return None
    counts = {}
    mtypes = CAT.measure_types(x.get('cau') or '')
    if mtypes:
        pats = []
        for k, e_ in CAT.CATALOG.items():
            if set(mtypes) & set(e_['dich']) and 'NGUOI' in e_['nguon']:
                for path in e_.get('duong') or []:
                    if len(path) == 1:
                        t_, d_ = path[0]
                        pats.append(f'-[:{t_}]-' if d_ == '~' else f'-[:{t_}]->')
        seen = {}
        for pat in dict.fromkeys(pats):
            if True:
                for r in DLG.D['q'](f"UNWIND $ps AS pid MATCH (p:Entity {{node_id: pid}}){pat}(y:Entity) WHERE y.type IN $t RETURN pid AS p, collect(DISTINCT y.node_id) AS ys", ps=members, t=mtypes) or []:
                    seen.setdefault(r['p'], set()).update(r['ys'])
        counts = {p_: len(v) for p_, v in seen.items()}
        noun = _noun(set(mtypes))
        do_key = None
        col = None
        RT.hit('R.1', note='dai_luong:' + ','.join(mtypes))
    elif do_key in CAT.CATALOG and _one_hop(do_key, 'nguon'):
        for pat in _one_hop(do_key, 'nguon'):
            for r in DLG.D['q'](f"UNWIND $ps AS pid MATCH (p:Entity {{node_id: pid}}){pat}(y:Entity) WHERE coalesce(y.type, '') <> '' RETURN pid AS p, count(DISTINCT y) AS c", ps=members) or []:
                counts[r['p']] = counts.get(r['p'], 0) + r['c']
        noun = _noun(CAT.CATALOG[do_key]['dich'])
    elif col:
        for p_ in members:
            v = ((DLG.D.get('TT') or {}).get(p_) or {}).get(col)
            if v:
                counts[p_] = len(DLG._split_values(v))
        noun = DLG.NAME_FIELD.get(col, col.replace('_', ' '))
    else:
        return {'tra_loi': 'Mình chưa hỗ trợ xếp hạng kiểu này.', 'cong_cu': 'xep_hang', 'mau': True, 'dap_an': {'co': False, 'ids': [], 'trang_thai': 'CHUA_HO_TRO'}}
    RT.hit('R.1', note=f'{len(members)}:{do_key or col}')
    top = sorted(((c, p_) for p_, c in counts.items() if c), key=lambda t: (-t[0], _name(t[1])))[:RANK_K]
    G = _name(g)
    if not top:
        return {'tra_loi': f'Theo những gì mình ghi nhận, mình chưa thấy nghệ sĩ nào thuộc {G} có {noun}.', 'cong_cu': 'xep_hang', 'mau': True,
                'dap_an': {'co': False, 'ids': [], 'trang_thai': 'CHUA_GHI_NHAN'}, 'thuc_the': [{'id': g, 'name': G}]}
    best = top[0][0]
    win = [p_ for c, p_ in top if c == best]
    head = f'Theo những gì mình ghi nhận, trong {len(members)} nghệ sĩ thuộc {G}, ' + FS.join_words([_name(p_) for p_ in win]) + f' có nhiều {noun} nhất ({best})'
    tl = FS.list_block(head, [f'{_name(p_)}: {c}' for c, p_ in top])
    return {'tra_loi': tl, 'cong_cu': 'xep_hang', 'mau': True, 'dap_an': {'co': True, 'ids': [p_ for _, p_ in top], 'so': len(top)},
            'thuc_the': [{'id': g, 'name': G}]}
