import copy
import re
from app.nlu import type_nouns as TN

from app.core import dialogue as DLG
from app.nlu import rule_trace as RT

D = DLG.D
STAGES = ('chuan_hoa', 'tham_chieu', 'loai_vai', 'dac_trung')
PRIORITY = {'ten_neu_ro': 4, 'gia_tri_trich': 3, 'dac_trung': 2, 'llm': 1}
REGISTRY = {s: [] for s in STAGES}


def DOM_INTL():
    from app import domain as DOM_
    return DOM_.INTL


def rule(code, stage):
    def deco(fn):
        REGISTRY[stage].append((code, fn))
        fn.code, fn.stage = code, stage
        return fn
    return deco


class Ctx:
    def __init__(self, q, q_raw=None, st=None, inverse=None, apply_rules=False, named=None, feats=None):
        self.q, self.q_raw, self.st = q, q_raw or q, st or {}
        self.text = q_raw or q
        self.inverse = inverse or {}
        self.apply_rules = apply_rules
        if named is None:
            from app.nlu import question_frame as QF
            named = QF.named_frame(q, q_raw)
        self.named = named
        self.spans = [(sp, ids) for sp, _, ids in self.named]
        self.issues, self.fixes, self.conflicts, self.notes = [], [], [], []
        self.feats = feats if feats is not None else features(self.text, self.named, self.st)


def _diff(a, b):
    out = []
    for k in set(a.get('act') or {}) | set(b.get('act') or {}):
        if (a.get('act') or {}).get(k) != (b.get('act') or {}).get(k):
            out.append((k, -1))
    sa, sb = a.get('sub') or [], b.get('sub') or []
    if len(sa) != len(sb):
        out.append(('_so_y', -1))
    for i, (x, y) in enumerate(zip(sa, sb)):
        if not isinstance(x, dict) or not isinstance(y, dict):
            if x != y:
                out.append(('_y', i))
            continue
        for k in set(x) | set(y):
            if k not in ('cau',) and x.get(k) != y.get(k):
                out.append((k, i))
    return out


def run(stage, F, ctx, only=None):
    for code, fn in REGISTRY[stage]:
        if only and code not in only:
            continue
        before = copy.deepcopy(F)
        out = fn(copy.deepcopy(F), ctx)
        if out is None or out == before:
            continue
        out = gate_frames(before, out, code)
        for slot, y in _diff(before, out):
            RT.hit(code, slot, y)
        F = out
    return F


def gate_frames(before, out, code):
    from app.nlu import khung_o as KO
    subs_b, subs_a = before.get('sub') or [], out.get('sub') or []
    if len(subs_b) != len(subs_a):
        for y in subs_a:
            if isinstance(y, dict):
                KO.khoi_tao(y, KO.lop_cua(code), code)
        return out
    gated = []
    for b, a in zip(subs_b, subs_a):
        if not isinstance(a, dict) or not isinstance(b, dict):
            gated.append(a)
            continue
        if '_o' not in b:
            KO.khoi_tao(b, 'llm', 'llm', {'cau': 'tach_y'})
        elif DOM_INTL():
            # bước giải mã đã ghi '_o' cho riêng ô neo (LLM trả neo dạng danh sách): các ô khác LLM điền (vai, relation, …) vẫn chưa có chủ
            # nên mọi luật lớp llm (N.2 giải mã mã e1 / e2 trong vai) bị từ chối «không có quyền sửa» → vai giữ mã chưa giải, mất quan hệ.
            # Gán chủ llm cho đúng các ô còn thiếu chủ (khoi_tao bỏ qua ô đã có chủ).
            KO.khoi_tao(b, 'llm', 'llm', {'cau': 'tach_y'})
        gated.append(KO.ap_thay_doi(b, a, code))
    return {**out, 'sub': gated}


def pure(fn):
    def wrap(F, ctx):
        return fn(copy.deepcopy(F), ctx)
    wrap.__name__ = fn.__name__
    return wrap


def _rf():
    from app.nlu import role_frame as RF
    return RF


def _qf():
    from app.nlu import question_frame as QF
    return QF


def _mq(ctx, x=None):
    RF = _rf()
    return RF.mask((x or {}).get('cau') or ctx.q_raw or ctx.q, ctx.spans)


def _sel(ctx, x=None, k=20):
    try:
        return _rf().select_keys(_mq(ctx, x), k=k)
    except Exception:
        return None


RE_VALUE_REF = re.compile('(?i)(?<!\\w)(mùa|năm|cuộc thi|chương trình)\\s+(?:đó|ấy|này|kia)(?!\\w)')
VALUE_REF_KEY = {'mùa': 'mua', 'năm': 'nam', 'cuộc thi': 'cuoc_thi', 'chương trình': 'cuoc_thi'}
RE_CMP_WORD = re.compile('(?i)(?<!\\w)(?:hơn|nhất)(?!\\w)')
RE_CMP_WHICH = re.compile('(?i)(?<!\\w)(?:ai|người nào|bên nào|nhóm nào|hay|vs|hoặc)(?!\\w)')
RE_AGE = re.compile('(?i)(?<!\\w)(?:tuổi|trẻ|già|sinh trước|sinh sau)(?!\\w)')
COUNT_NOUN = [(TN.pat('BAI_HAT', sp=' '), 'tac_pham'), (TN.pat('ALBUM', sp=' '), 'tac_pham'), ('giải thưởng|giải', 'giai'), ('học trò|thí sinh', 'hoc_tro'),
              ('thành viên', 'nhom'), ('bài sáng tác|sáng tác', 'sang_tac_bai'), ('người hát cùng|bản song ca|song ca', 'hat_cung')]
RE_BOT = re.compile('(?i)(?<!\\w)(?:bạn|em|cậu|bot|ban|cau)(?!\\w)')
PERSON = ('NGUOI', 'NHOM_NHAC')


def _strip(t):
    return DLG.strip_accents(t or '')


def _person(i):
    return D['node'].get(i, {}).get('type') in PERSON


def _named_ids(named, person_only=False):
    ids_ = [(i or (c[0] if len(c) == 1 else None)) for _, i, c in named]
    return list(dict.fromkeys(i for i in ids_ if i and (not person_only or _person(i))))


def features(text, named, st):
    from app.core import pipeline as PL
    QF = _qf()
    from app.nlu import wh_words as WH
    t_kd = _strip(text)
    f = {'ten': _named_ids(named), 'nguoi': _named_ids(named, True)}
    f['wh'] = WH.wh_of(text, [sp for sp, _, _ in named])
    refs = [VALUE_REF_KEY[m.group(1).lower()] for m in RE_VALUE_REF.finditer(text or '')]
    refs += [VALUE_REF_KEY[k] for k in VALUE_REF_KEY if re.search('(?i)(?<!\\w)' + _strip(k) + '\\s+(?:do|ay|nay|kia)(?!\\w)', t_kd) and VALUE_REF_KEY[k] not in refs and not DLG.has_accents(text)]
    f['tham_chieu_gia_tri'] = list(dict.fromkeys(refs))
    f['so_sanh'] = bool(RE_CMP_WORD.search(text) or RE_CMP_WORD.search(t_kd)) and bool(RE_CMP_WHICH.search(text) or RE_CMP_WHICH.search(t_kd)) and len(f['nguoi']) >= 2
    if f['so_sanh']:
        f['tieu_chi'] = 'ngay_sinh' if (RE_AGE.search(text) or RE_AGE.search(t_kd)) else next(
            (rel_ for p_, rel_ in COUNT_NOUN if re.search('(?i)(?:nhiều|ít|nhieu|it)\\s+(?:' + p_ + '|' + _strip(p_) + ')', text)), None)
    f['thu_tu'] = QF._ordinal(text) if QF.RE_ORDER.search(text) else None
    f['phan_bac'] = bool(PL.RE_PUSHBACK_TD.search(text or '') or PL.RE_PUSHBACK_TD.search(t_kd))
    f['loc'] = QF.filter_conditions(text)
    f['huong_tro_ly'] = bool(RE_BOT.search(text or '')) and not named and not f['wh'] and not f['loc']
    f['tinh_luoc'] = elliptical(text, named) and not f['wh']
    return f


def elliptical(text, named):
    QF = _qf()
    t = text or ''
    for sp, _, _ in named:
        t = re.sub('(?i)' + re.escape(sp), ' ', t)
    t = QF.RE_REFERENCE.sub(' ', t)
    t = QF.RE_REFERENCE_KD.sub(' ', DLG.strip_accents(t)) if not DLG.has_accents(text or '') else t
    words = [w for w in re.findall(r'[^\W\d_]+', t.lower())]
    stop = set(DLG.STOP) | set(QF.ADDRESS)
    stop_kd = {DLG.strip_accents(w) for w in stop}
    return bool(re.search(r'[^\W\d_]', text or '')) and all(w in stop or w in stop_kd for w in words)


def feature_lines(f):
    out = []
    if f.get('so_sanh'):
        out.append('câu SO SÁNH giữa các thực thể đã nêu -> phep so_sanh_gia_tri' + (f', tieu_chi {f["tieu_chi"]}' if f.get('tieu_chi') else ''))
    if f.get('tham_chieu_gia_tri'):
        out.append('tham chiếu giá trị lượt trước: ' + ', '.join(f['tham_chieu_gia_tri']) + ' -> tham_chieu_gia_tri')
    if f.get('thu_tu'):
        out.append(f'số thứ tự trong danh sách lượt trước: {f["thu_tu"]} -> chi_so_danh_sach')
    if f.get('phan_bac'):
        out.append('người dùng nói câu trả lời trước sai / bảo kiểm lại -> hanh_vi phan_doi')
    if f.get('loc'):
        out.append('điều kiện lọc: ' + ', '.join(f'{k}={v}' for k, v in f['loc'].items()) + ' -> type loc')
    if f.get('huong_tro_ly'):
        out.append('câu nói với trợ lý, không nêu tên -> hanh_vi xa_giao')
    return out


@rule('3.1', 'chuan_hoa')
def assign_clauses(F, ctx):
    QF = _qf()
    ds = [x for x in F['sub'] if isinstance(x, dict)]
    wc_ = QF.wh_clauses(ctx.text)
    if len(ds) > 1 and len(wc_) == len(ds) and all(not (x.get('cau') or '').strip() or DLG.canon(x['cau']) == DLG.canon(ctx.text) for x in ds):
        for x, c_ in zip(ds, wc_):
            x['cau'] = c_.rstrip(' ?') + ' ?'
    return F


@rule('2.1', 'chuan_hoa')
def constraint_codes(F, ctx):
    for x in F['sub']:
        if isinstance(x, dict) and isinstance(x.get('constraints'), dict):
            for ck_, cv_ in list(x['constraints'].items()):
                if isinstance(cv_, str) and ctx.inverse.get(cv_.strip()) in D['node']:
                    x['constraints'][ck_] = DLG.orig(D['node'][ctx.inverse[cv_.strip()]]['name'])
    return F


@rule('2.2', 'chuan_hoa')
def invented_key(F, ctx):
    RF, QF = _rf(), _qf()
    voc_ = QF.vocabulary()
    for x in F['sub']:
        rel_ = x.get('relation') if isinstance(x, dict) else None
        if isinstance(rel_, str) and rel_ and rel_ not in voc_ and rel_ not in RF.ROLE_KEYS:
            # khoá đã ẩn vì đồ thị không có loại cạnh của nó (vd. đồ thị quốc tế không có SONG_CA): thay bằng khoá thay thế khai báo
            # trong danh mục (song ca → hợp tác), không lấy khoá gần nhất theo vector (dễ ra người thân / viết bài)
            from app.nlu import relation_catalog as CAT_
            ids_all_ = [i[0] if isinstance(i, (list, tuple)) else i for _, ids_ in ctx.spans for i in (ids_ or [])]
            co_bai_ = any(isinstance(i, str) and (i.startswith('bai:') or D['node'].get(i, {}).get('type') == 'BAI_HAT') for i in ids_all_)
            thay_, nhan_ = CAT_.thay_khoa_an(rel_, co_bai_)
            if thay_ and thay_.startswith('@'):
                # chế độ trả lời khai báo trong THAY_KHI_AN: giữ khoá gốc, KHÔNG đổi sang quan hệ khác; pipeline.hidden_key_tier1 trả lời
                x['khoa_an'] = {'khoa': CAT_.base_key(rel_) or rel_, 'goc': rel_, 'che_do': thay_[1:], 'nhan': nhan_}
                ctx.fixes.append({'sua': 'khoa_an_che_do', 'tu': rel_, 'che_do': thay_[1:]})
                continue
            if thay_ and (thay_ in voc_ or thay_ in RF.ROLE_KEYS):
                x['relation'] = thay_
                ctx.fixes.append({'sua': 'khoa_an_thay', 'tu': rel_, 'thanh': thay_})
                from app.core import pipeline as PL_
                if nhan_:
                    PL_.PARTIAL_NOTE.set(f'Dữ liệu hiện có chưa ghi {nhan_}; mình trả lời theo quan hệ gần nhất có trong dữ liệu.')
                continue
            inner_ = sorted((k_ for k_ in list(voc_) + list(RF.ROLE_KEYS) if k_ not in ('ngoai_danh_muc',) and f'_{k_}_' in f'_{rel_}_'), key=len, reverse=True)
            best_ = inner_[0] if inner_ else None
            if not best_:
                sel_ = _sel(ctx, x, k=1)
                best_ = sel_[0][0] if sel_ and sel_[0] and sel_[1].get(sel_[0][0], 0) >= 0.55 else 'ngoai_danh_muc'
            x['relation'] = best_
            ctx.fixes.append({'sua': 'khoa_la_ve_danh_muc', 'tu': rel_, 'thanh': best_})
    return F


# Từ ghép trùng chữ với cách nói của khoá ẩn nhưng khác nghĩa (giải thể ≠ giải thưởng, giai điệu, thay thế ≠ thầy). Một danh sách có dấu;
# bản bỏ dấu dựng từ chính nó để câu gõ không dấu («giai the», «thay the») cũng được loại.
_GIAI_KHAC = r'giải\s+(?:thể|nghệ|tán|thích|trí|quyết|cứu|phóng|toả|tỏa|mã)|hoà giải|hòa giải|giai điệu|thay thế|thay đổi|sự kiện|điều kiện|kiện toàn'
_RE_GIAI_KHAC = re.compile(r'(?i)' + _GIAI_KHAC)
_RE_GIAI_KHAC_KD = re.compile(r'(?i)' + DLG.strip_accents(_GIAI_KHAC))


def _lex_hidden(text):
    """Khoá nghĩa đầu tiên mà CÁCH NÓI của câu (bảng dialogue.LEX) chỉ tới một quan hệ đồ thị không có (relation_catalog.KHOA_AN) và được
    khai báo chế độ trả lời '@…' trong THAY_KHI_AN; None nếu không có."""
    from app.nlu import relation_catalog as CAT_
    t = _RE_GIAI_KHAC.sub(' ', text or '')
    tk = _RE_GIAI_KHAC_KD.sub(' ', DLG.strip_accents(t.lower())) if not DLG.has_accents(t) else None
    for k, pat in DLG.LEX:
        b = CAT_.base_key(k) or (k if CAT_.pseudo_key(k) else None)
        if not b or (b not in CAT_.KHOA_AN and not CAT_.pseudo_key(b)) or not str((CAT_.THAY_KHI_AN.get(b) or {}).get('nguoi') or (CAT_.THAY_KHI_AN.get(b) or {}).get('bai') or '').startswith('@'):
            continue
        if re.search(r'(?i)(?<!\w)(?:' + pat + r')', t) or (tk and re.search(r'(?<!\w)(?:' + DLG.strip_accents(pat.lower()) + r')', tk)):
            return k
    return None


def _lex_fits(rel, text):
    """Cách nói của câu có khớp khoá LLM chọn không: None = khoá không có mẫu cách nói trong LEX (không đánh giá được)."""
    pats = [p for k, p in DLG.LEX if k == rel]
    if not pats:
        return None
    t = text or ''
    tk = DLG.strip_accents(t.lower()) if not DLG.has_accents(t) else None
    return any(re.search(r'(?i)(?<!\w)(?:' + p + r')', t) or (tk and re.search(r'(?<!\w)(?:' + DLG.strip_accents(p.lower()) + r')', tk)) for p in pats)


def _role_words_fit(rel, text):
    """Câu có danh từ vai của khoá rel (role_frame.ROLE_KEYS[khoá].danh_tu, vd. «producer», «nhà sản xuất») – so cả bản bỏ dấu."""
    from app.nlu import relation_catalog as CAT_
    RK = _rf().ROLE_KEYS
    rk = RK.get(CAT_.base_key(rel) or rel) or {}
    # chỉ danh từ RIÊNG của khoá này mới là bằng chứng («producer» chỉ có ở san_xuat); danh từ chung của nhiều khoá («ca sĩ» = người được
    # viết bài lẫn người hát) không đủ để giữ khoá LLM
    ALL = _rf().ROLE_KEYS_ALL or RK
    owners = lambda w: sum(1 for e in ALL.values() if any(w in ws for ws in (e.get('danh_tu') or {}).values()))
    words = [w for ws in (rk.get('danh_tu') or {}).values() for w in ws if owners(w) == 1]
    tk = DLG.strip_accents((text or '').lower())
    return any(re.search(r'(?<!\w)' + re.escape(DLG.strip_accents(w.lower())) + r'(?!\w)', tk) for w in words)


def _lex_fits_family(rel, text):
    """Như _lex_fits nhưng xét mọi khoá cùng khoá danh mục gốc (anh_huong_tu / truyen_cam_hung_cho cùng là truyen_cam_hung): chiều do
    luật khác quyết định, ở đây chỉ hỏi câu có nói tới LOẠI quan hệ đó không."""
    from app.nlu import relation_catalog as CAT_
    b = CAT_.base_key(rel) or rel
    keys = {k for k, _ in DLG.LEX if k == rel or (CAT_.base_key(k) or k) == b}
    res = [_lex_fits(k, text) for k in keys]
    if not any(r is not None for r in res):
        return None
    return any(res)


@rule('2.2b', 'chuan_hoa')
def hidden_by_wording(F, ctx):
    """Từ vựng LLM không còn các khoá mà đồ thị không có cạnh (vd. người trình bày bài hát ở đồ thị quốc tế), nên LLM hay chọn khoá
    GẦN nghĩa còn lại («ai hát bài X» → tác giả). Khi cách nói của câu chỉ rõ quan hệ bị ẩn (bảng LEX) mà khoá LLM chọn không khớp cách
    nói (hoặc trống / ngoài danh mục), ý đó được trả lời theo chế độ khai báo trong THAY_KHI_AN (báo thiếu / tác phẩm trên cạnh) – không
    trả lời bằng quan hệ khác. Khoá LLM không có mẫu cách nói (vd. khoá mới tranh_chap_hang) thì giữ nguyên."""
    from app.nlu import relation_catalog as CAT_
    for x in F['sub']:
        if not isinstance(x, dict) or x.get('khoa_an'):
            continue
        text = _mq(ctx, x)
        k = _lex_hidden(text)
        if not k:
            continue
        rel_ = x.get('relation')
        if rel_ not in (None, '', 'ngoai_danh_muc') and CAT_.base_key(rel_) not in CAT_.KHOA_AN and (_lex_fits(rel_, text) is not False or _role_words_fit(rel_, text)):
            continue   # khoá LLM có cách nói / danh từ vai của chính nó trong câu («producer cho album …» = san_xuat): không để cách nói yếu hơn đè
        ids_all_ = [i[0] if isinstance(i, (list, tuple)) else i for _, ids_ in ctx.spans for i in (ids_ or [])]
        co_bai_ = any(isinstance(i, str) and (i.startswith('bai:') or D['node'].get(i, {}).get('type') == 'BAI_HAT') for i in ids_all_)
        thay_, nhan_ = CAT_.thay_khoa_an(k, co_bai_)
        if thay_ and thay_.startswith('@'):
            x['khoa_an'] = {'khoa': CAT_.base_key(k) or k, 'goc': k, 'che_do': thay_[1:], 'nhan': nhan_, 'llm': rel_, 'gan': (CAT_.THAY_KHI_AN.get(k) or {}).get('gan')}
            ctx.fixes.append({'sua': 'khoa_an_theo_cach_noi', 'tu': rel_, 'khoa': k, 'che_do': thay_[1:]})
    return F


@rule('2.2c', 'chuan_hoa')
def key_by_wording(F, ctx):
    """LLM chọn một khoá quan hệ có mẫu cách nói (bảng LEX) nhưng câu KHÔNG khớp mẫu đó, trong khi câu khớp mẫu của đúng MỘT khoá quan hệ
    khác mà đồ thị có («Ai viết Diamonds?» → LLM chọn san_xuat, cách nói «ai viết» là tac_gia): đổi sang khoá cách nói chỉ ra. Khoá LLM không
    có mẫu (khoá mới như truyen_cam_hung) hoặc câu khớp nhiều khoá thì giữ nguyên."""
    from app.nlu import relation_catalog as CAT_
    from app import domain as DOM_
    if not DOM_.INTL:   # luật thêm cho đồ thị quốc tế, chưa đánh giá trên VN
        return F
    for x in F['sub']:
        if not isinstance(x, dict) or x.get('khoa_an'):
            continue
        rel_ = x.get('relation')
        if not rel_ or not CAT_.base_key(rel_):
            continue
        text = _mq(ctx, x)
        if _lex_fits(rel_, text) is not False:
            continue
        hits = list(dict.fromkeys(k for k, _ in DLG.LEX if CAT_.base_key(k) and CAT_.base_key(k) not in CAT_.KHOA_AN and k != rel_ and _lex_fits(k, text)))
        if len({CAT_.base_key(k) for k in hits}) == 1 and len(hits) == 1:
            x['relation'] = hits[0]
            ctx.fixes.append({'sua': 'khoa_theo_cach_noi', 'tu': rel_, 'thanh': hits[0]})
    return F


@rule('2.12', 'chuan_hoa')
def act_label(F, ctx):
    QF = _qf()
    import difflib
    hv = F['act'].get('hanh_vi') if isinstance(F['act'].get('hanh_vi'), str) else ''
    if hv and hv not in QF.ACT:
        hv2 = next(iter(difflib.get_close_matches(hv, QF.ACT, n=1, cutoff=0.8)), '')
        if hv2:
            F['act']['hanh_vi'] = hv2
    return F


@rule('N.1', 'chuan_hoa')
def legacy_to_roles(F, ctx):
    RF = _rf()
    out = []
    for x in F['sub']:
        if isinstance(x, dict) and not isinstance(x.get('vai'), dict) and RF.role_key(x.get('relation')) and x.get('type') != 'quan_he' and (x.get('subject') or x.get('neo')) and not (x.get('object') and not x.get('subject')):
            x = dict(x)
            for k_ in ('subject', 'object'):
                if isinstance(x.get(k_), str):
                    x[k_] = ctx.inverse.get(x[k_].strip(), x[k_].strip())
            if isinstance(x.get('neo'), list):
                x['neo'] = [ctx.inverse.get(v.strip(), v.strip()) for v in x['neo'] if isinstance(v, str)]
            x = RF.legacy_to_role(x)
            ctx.fixes.append({'sua': 'khung_cu_sang_vai', 'relation': x.get('relation')})
        if isinstance(x, dict) and not isinstance(x.get('vai'), dict) and x.get('relation') in RF.ROLE_KEYS and x['relation'] not in _qf().vocabulary():
            roles_ = RF.ROLE_KEYS[x['relation']]['vai']
            s_, o_ = x.get('subject'), x.get('object')
            if s_ and o_:
                x = {**x, 'vai': {roles_[0]: s_, roles_[1]: o_}}
            elif s_ or x.get('neo'):
                known_ = s_ or x.get('neo')
                x = {**x, 'vai': {roles_[0]: '?', roles_[1]: known_} if x.get('an_so') == 'nguon' else {roles_[0]: known_, roles_[1]: '?'}}
            ctx.fixes.append({'sua': 'dung_vai_tu_subject', 'relation': x.get('relation')})
        out.append(x)
    F['sub'] = out
    return F


@rule('2.3', 'chuan_hoa')
def attribute_roles(F, ctx):
    RF = _rf()
    out = []
    for x in F['sub']:
        if isinstance(x, dict) and isinstance(x.get('vai'), dict) and not RF.role_key(x.get('relation')):
            known_ = [ctx.inverse.get(i.strip(), i.strip()) for v_ in x['vai'].values() for i in (v_ if isinstance(v_, list) else [v_]) if isinstance(i, str) and i.strip() not in ('?', '', 'null')]
            x = {k_: v_ for k_, v_ in x.items() if k_ != 'vai'}
            if known_ and not x.get('subject'):
                x['subject'] = known_[0]
                ctx.fixes.append({'sua': 'vai_cua_khoa_thuoc_tinh_thanh_subject', 'relation': x.get('relation')})
        out.append(x)
    F['sub'] = out
    return F


@rule('N.2', 'chuan_hoa')
def role_ids(F, ctx):
    for x in F['sub']:
        if isinstance(x, dict) and isinstance(x.get('vai'), dict):
            x['vai'] = {k: ([ctx.inverse.get(i.strip(), i.strip()) for i in v if isinstance(i, str)] if isinstance(v, list) else ctx.inverse.get(v.strip(), v.strip()) if isinstance(v, str) else v)
                        for k, v in x['vai'].items()}
    return F


@rule('2.5', 'chuan_hoa')
def fit_answer_roles(F, ctx):
    RF, QF = _rf(), _qf()
    out = []
    for x in F['sub']:
        if isinstance(x, dict) and isinstance(x.get('vai'), dict):
            _, ans_t = QF.clause_types(x.get('cau') or ctx.q, x.get('cau') or ctx.q_raw)
            if ans_t:
                sel_ = _sel(ctx, x)
                x2, f_ = RF.fit_answer(x, ans_t, sel_[0] if sel_ else [])
                if f_:
                    ctx.fixes.append({'cau': x.get('cau'), 'sua': f_, 'tu': x.get('relation'), 'thanh': x2.get('relation')})
                    x = x2
        out.append(x)
    F['sub'] = out
    return F


@rule('2.4', 'chuan_hoa')
def joint_work_single(F, ctx):
    RF, QF = _rf(), _qf()
    out = []
    for x in F['sub']:
        if isinstance(x, dict) and isinstance(x.get('vai'), dict) and RF.role_key(x.get('relation')) == 'lam_chung_bai' \
                and len([i for v_ in x['vai'].values() for i in RF._ids(v_)]) < 2:
            _, ans_t = QF.clause_types(x.get('cau') or ctx.q, x.get('cau') or ctx.q_raw)
            sel_ = _sel(ctx, x)
            known_ = next((v_ for v_ in x['vai'].values() if RF._ids(v_)), None)
            at_ = {D['node'][i]['type'] for i in RF._ids(known_) if i in D['node']}
            alt_ = next((k_ for k_ in (sel_[0] if sel_ else []) if k_ in RF.ROLE_KEYS and k_ != 'lam_chung_bai' and RF.fits_types(k_, at_, ans_t or RF.WORK)), None)
            if alt_ and known_:
                ra, rb_ = RF.ROLE_KEYS[alt_]['vai']
                x = {**x, 'relation': alt_, 'vai': {ra: known_, rb_: '?'} if at_ & RF.ROLE_KEYS[alt_]['loai'][0] else {ra: '?', rb_: known_}}
                ctx.fixes.append({'sua': 'lam_chung_mot_neo', 'thanh': alt_})
            else:
                x = {**x, '_lam_chung_mot_neo': True}
        out.append(x)
    F['sub'] = out
    return F


@rule('N.3', 'chuan_hoa')
def roles_to_slots(F, ctx):
    RF, QF = _rf(), _qf()
    out = []
    for x in F['sub']:
        if not isinstance(x, dict) or not isinstance(x.get('vai'), dict):
            out.append(x)
            continue
        lam_chung = RF.role_key(x.get('relation')) == 'lam_chung_bai' and not x.get('_lam_chung_mot_neo')
        y = RF.to_legacy({k: v for k, v in x.items() if k != '_lam_chung_mot_neo'})
        _, ans_t = QF.clause_types(x.get('cau') or ctx.q, x.get('cau') or ctx.q_raw)
        if ans_t and set(ans_t) & (RF.ROLE_KEYS.get(RF.role_key(x.get('relation')) or '', {}).get('dap_an_phu') or set()) and y.get('subject') and not y.get('object'):
            y = {**y, 'type': 'list', 'constraints': {**(y.get('constraints') or {}), 'loai_dich': 'BAI_HAT'}}
            RT.hit('2.6', 'constraints')
        two_ = [i for v_ in (x.get('vai') or {}).values() for i in RF._ids(v_)] if lam_chung else []
        if lam_chung and len(two_) == 2 and not (y.get('subject') and y.get('object')):
            y = {**y, 'subject': two_[0], 'object': two_[1], 'neo': two_}
        if lam_chung and y.get('subject') and y.get('object'):
            y = {**y, 'relation': 'tac_pham', 'type': 'list', 'phep': 'canh_giua', 'constraints': {**(y.get('constraints') or {}), 'loai_dich': 'BAI_HAT'}}
        y2, t_issue = RF.check_types(y)
        if t_issue == 'doi_vai_theo_loai':
            ctx.fixes.append({'cau': x.get('cau'), 'sua': t_issue})
            y = y2
        elif t_issue:
            ctx.issues.append(f'ý {x.get("relation")}: thực thể điền sai loại cho vai')
        y3, p_issue = RF.check_prepositions(y, ctx.q_raw or ctx.q, ctx.spans)
        if p_issue:
            # một thực thể đã biết + giới từ đánh dấu rõ vai của nó («ai truyền cảm hứng CHO X», «ai sản xuất CHO X»): sửa vai ngay,
            # không chờ lượt hỏi lại LLM (lượt đó cũng có thể chọn sai lần nữa); câu nhiều thực thể vẫn theo cơ chế hỏi lại như cũ
            one_ = DOM_INTL() and len({i for v_ in (y.get('_vai') or {}).values() for i in RF._ids(v_)}) == 1
            if ctx.apply_rules or one_:
                ctx.fixes.append({'cau': x.get('cau'), 'sua': 'vai_theo_gioi_tu', **p_issue})
                RT.hit('2.9', 'vai')
                y = y3
            else:
                ctx.issues.append('vai mâu thuẫn với giới từ: ' + '; '.join(f'tên đứng sau giới từ «{sp}» phải là vai {role}' for sp, role in p_issue['mau_thuan_gioi_tu']))
                ctx.conflicts.append({'ma': '2.9', 'o': 'vai', 'nguon': 'dac_trung', 'goi_y': ctx.issues[-1]})
        out.append(y)
    F['sub'] = out
    return F


@rule('2.5', 'chuan_hoa')
def fit_answer_legacy(F, ctx):
    RF, QF = _rf(), _qf()
    for k_, y in enumerate(F['sub']):
        if not isinstance(y, dict) or not y.get('subject') or y.get('object') or y.get('type') not in ('list', 'value', 'count') or not RF.role_key(y.get('relation')):
            continue
        _, ans_l = QF.clause_types(y.get('cau') or ctx.q, y.get('cau') or ctx.q_raw)
        if not ans_l:
            continue
        sel_ = _sel(ctx, y)
        fx_, f_ = RF.fit_answer(RF.legacy_to_role(y), ans_l, sel_[0] if sel_ else [])
        if f_:
            F['sub'][k_] = {**RF.to_legacy(fx_), 'type': y.get('type')}
            ctx.fixes.append({'sua': f_ + '_khung_cu', 'tu': y.get('relation'), 'thanh': F['sub'][k_].get('relation')})
    return F


@rule('2.7', 'chuan_hoa')
def out_of_catalog_attribute(F, ctx):
    for y in F['sub']:
        if isinstance(y, dict) and (y.get('relation') == 'ngoai_danh_muc' or (y.get('relation') in (None, 'gioi_thieu') and y.get('type') in ('intro', 'other'))) \
                and (y.get('subject') or ctx.spans or _qf().pronoun_span(y.get('cau') or ctx.text)) and y.get('type') in ('value', 'other', 'intro', 'list'):
            cl_ = ((y.get('cau') or ctx.text) + ' ' + (y.get('cum_hoi') or '')).strip()
            for sp_, _ in ctx.spans:
                cl_ = re.sub('(?i)' + re.escape(sp_), ' ', cl_)
            if not cl_:
                continue
            hit_ = [k_ for k_, v_ in DLG.TT_YN.items() if v_[2] and re.search('(?i)' + v_[2], cl_) and k_ not in ('tieu_su', 'hien_tai')]
            if len(hit_) == 1:
                y['relation'], y['type'] = hit_[0], 'value'
                ctx.fixes.append({'sua': 'ngoai_danh_muc_thanh_thuoc_tinh', 'thanh': hit_[0]})
    return F


@rule('2.8', 'chuan_hoa')
def key_by_types(F, ctx):
    RF, QF = _rf(), _qf()
    for k_, y in enumerate(F['sub']):
        if not isinstance(y, dict) or y.get('relation') not in (None, 'ngoai_danh_muc') or y.get('subject') or y.get('neo') or y.get('type') not in ('list', 'value', 'other'):
            continue
        cl_ = y.get('cau') or ctx.q_raw or ctx.q
        here = [(sp, ids) for sp, ids in ctx.spans if _strip(DLG.canon(sp)) in _strip(DLG.canon(cl_))]
        _, ans_ = QF.clause_types(cl_, cl_)
        if len(here) != 1 or not ans_ or not here[0][1]:
            continue
        anchor_ = here[0][1][0]
        at_ = {D['node'][anchor_]['type']} if anchor_ in D['node'] else set()
        owner_ = re.search(r'(?<!\w)c[uủ]a\s+ai(?!\w)', DLG.canon(cl_)) is not None
        if owner_:
            pick_ = sorted([(kk, i_) for i_ in here[0][1] for kk, ee in RF.ROLE_KEYS.items() if D['node'].get(i_, {}).get('type') in (ee.get('chu_so_huu') or ())],
                           key=lambda t: D['node'][t[1]]['type'] != 'BAI_HAT')
            if pick_:
                anchor_ = pick_[0][1]
                at_ = {D['node'][anchor_]['type']}
        try:
            sel_ = RF.select_keys(RF.mask(cl_, [here[0]]), k=80)
        except Exception:
            sel_ = None
        fit_ = [kk for kk in (sel_[0] if sel_ else []) if kk in RF.ROLE_KEYS and not RF.ROLE_KEYS[kk].get('dap_an') and RF.fits_types(kk, at_, ans_)]
        if owner_:
            fit_ = [kk for kk in RF.ROLE_KEYS if at_ & (RF.ROLE_KEYS[kk].get('chu_so_huu') or set())] + fit_
        if not fit_:
            continue
        e_ = RF.ROLE_KEYS[fit_[0]]
        vai_ = {e_['vai'][0]: '?', e_['vai'][1]: anchor_} if at_ & e_['loai'][1] and set(ans_) & e_['loai'][0] else {e_['vai'][0]: anchor_, e_['vai'][1]: '?'}
        F['sub'][k_] = RF.to_legacy({**y, 'relation': fit_[0], 'vai': vai_})
        F['sub'][k_]['mo_ho'] = []
        ctx.fixes.append({'sua': 'khoa_theo_loai_neo_dap_an', 'thanh': fit_[0]})
    return F


@rule('N.4', 'chuan_hoa')
def attribute_list_to_filter(F, ctx):
    attr_keys = set(DLG.TT_YN) | {'noi_sinh', 'que_quan', 'ngay_sinh'}
    for y in F['sub']:
        if isinstance(y, dict) and y.get('relation') in attr_keys and y.get('type') in ('list', 'count') and not y.get('subject') and not y.get('neo') and (y.get('constraints') or {}):
            y['type'], y['relation'] = 'loc', None
    return F


@rule('N.5', 'tham_chieu')
def shared_subject(F, ctx):
    subj = {y.get('subject') for y in F['sub'] if isinstance(y, dict) and y.get('subject')}
    if len(subj) == 1:
        only = next(iter(subj))
        for y in F['sub']:
            if isinstance(y, dict) and not y.get('subject') and not y.get('neo') and y.get('type') not in ('loc',) and not y.get('tham_chieu_luot') and not y.get('chi_so_danh_sach') and y.get('relation') \
                    and not _qf().pronoun_span(y.get('cau') or ''):
                y['subject'] = only
    return F


# từ nối mơ hồ giữa hai người (so trên chuỗi đã bỏ dấu, nên nhận cả câu gõ không dấu)
_VAGUE_LINK = re.compile(r'(?<!\w)(?:quen (?:nhau|biet)|biet nhau|dinh (?:dang|liu|dau)|day mo re ma|lien (?:quan|he)|quan he|ket noi|moc noi'
                         r'|co gi voi nhau|co gi chung|lien can)(?!\w)')


def _named_people(ctx):
    """id người / nhóm đã nhận chắc trong câu (ctx.named: (cụm, id, ứng viên)); ở khâu chuẩn hoá khung LLM chưa có subject / object là id."""
    ids = [j or (c[0] if len(c) == 1 else None) for _, j, c in (ctx.named or [])]
    return list(dict.fromkeys(j for j in ids if j and D['node'].get(j, {}).get('type') in ('NGUOI', 'NHOM_NHAC')))


@rule('N.6', 'chuan_hoa')
def pair_relations(F, ctx):
    out = F['sub']
    for y in out:
        if isinstance(y, dict) and y.get('type') == 'quan_he' and y.get('relation') == 'ngoai_danh_muc':
            y['relation'] = None
        elif DOM_INTL() and isinstance(y, dict) and y.get('type') in ('yes_no', 'other') and y.get('relation') in (None, 'ngoai_danh_muc') \
                and _VAGUE_LINK.search(DLG.strip_accents(DLG.canon(y.get('cum_hoi') or ctx.text or ''))) and len(_named_people(ctx)) >= 2:
            # intl: «A và B quen nhau không / có dính dáng gì / có gì với nhau» – từ nối mơ hồ giữa hai người là câu quan hệ chung
            # (như «A và B có quan hệ gì»): đường gián tiếp + điểm chung, không phải khoá ngoài danh mục rồi trả «chưa biết»
            y.update(type='quan_he', relation=None)
            RT.hit('N.6', 'type', None, note='tu_noi_mo_ho')
    pairs = [y for y in out if isinstance(y, dict) and y.get('type') == 'quan_he' and not y.get('relation')]
    named_ids = list(dict.fromkeys(i for y in pairs for i in [y.get('subject'), y.get('object')] + list(y.get('neo') or []) if i))
    # chỉ gộp các cặp cùng MỘT vế («A, B và C có quan hệ gì» bị LLM tách thành cặp); mỗi vế «?» riêng là một câu hỏi riêng:
    # «Ông ấy có quan hệ thế nào với Y ? Ông ấy có hát cùng Z không ?» không được gộp Y, Z và người đang nói thành câu tập 3 neo
    cau_ = {DLG.canon(y.get('cau') or ctx.text or '').rstrip(' ?') for y in pairs}
    if len(pairs) >= 2 and len(named_ids) >= 3 and len(cau_) == 1:
        merged = {**pairs[0], 'subject': None, 'object': None, 'neo': named_ids, 'thanh_vien': named_ids}
        F['sub'] = [merged] + [y for y in out if y not in pairs]
    return F


@rule('N.7', 'chuan_hoa')
def entityless_out_of_catalog(F, ctx):
    keep = []
    for y in F['sub']:
        if isinstance(y, dict) and y.get('type') == 'loc' and y.get('relation') == 'ngoai_danh_muc':
            y = {**y, 'relation': None}
        if isinstance(y, dict) and y.get('relation') == 'ngoai_danh_muc' and not y.get('subject') and not y.get('neo') and not ctx.spans and y.get('type') != 'loc' and not y.get('tham_chieu_luot') \
                and not (DOM_INTL() and _qf().pronoun_span(ctx.text)):
            # intl: câu có đại từ chỉ («bài đó ai viết», «nhóm đó…») mà không nêu tên thì là câu THIẾU THAM CHIẾU (hỏi lại / lấy từ lượt
            # trước), không phải câu ngoài phạm vi – trước đây bị trả lời «nằm ngoài phạm vi»
            F['act']['ngoai_pham_vi'] = True
            F['act']['hanh_vi'] = 'ngoai_pham_vi'
            continue
        keep.append(y)
    F['sub'] = keep
    return F


# vế «X có hát cùng / hát chung / song ca / hợp tác / kết hợp với Y không ?» (intl): câu CÓ/KHÔNG về quan hệ hợp tác X–Y.
# Đồ thị quốc tế ghi hát chung, song ca, featuring bằng cạnh HOP_TAC; LLM hay gán viet_cho / dong_nghiep / quan_he chung
# rồi câu trả lời mở bằng «Không, X không viết bài cho Y» hoặc không có «Có / Chưa». Áp cho từng vế «?» riêng.
_RE_COLLAB_VERB = re.compile(r'(?<!\w)(?:hat (?:cung|chung|voi)|song ca|hop ca|gop giong|ket hop|hop tac|feat|ft|collab|lam nhac (?:cung|chung|voi)|thu am (?:cung|chung|voi))(?!\w)')
_RE_YN_END = re.compile(r'(?<!\w)(?:khong|chua|ko|k|hong|ha|a)\s*[?.!]*\s*$')
_RE_WH_PERSON = re.compile(r'(?<!\w)(?:ai|nhung ai|nguoi nao|nghe si nao|ca si nao|bai nao|bai gi|nam nao|khi nao|bao gio|the nao|ra sao)(?!\w)')


def collab_clause(text):
    """Vế «X có hát cùng / song ca / hợp tác với Y không ?» – bằng chứng chữ của câu có / không về hop_tac (N.8, 4.5a)."""
    c_ = DLG.strip_accents(DLG.canon(text or '')).lower()
    return bool(c_) and bool(_RE_COLLAB_VERB.search(c_)) and bool(_RE_YN_END.search(c_)) and not _RE_WH_PERSON.search(_RE_YN_END.sub(' ', c_))


@rule('N.8', 'chuan_hoa')
def collab_yes_no(F, ctx):
    if not DOM_INTL():
        return F
    ds_ = [y for y in F['sub'] if isinstance(y, dict)]
    for y in ds_:
        if not collab_clause(y.get('cau') or (ctx.text if len(ds_) == 1 else '')):
            continue
        if y.get('type') not in ('yes_no', 'quan_he', 'other', None) or y.get('relation') in ('hop_tac',) and y.get('type') == 'yes_no':
            continue
        y.update(type='yes_no', relation='hop_tac', phep='co_khong', dang=_qf().TYPE_FORM.get('yes_no', 'co_khong'))
        if isinstance(y.get('vai'), dict):
            y['vai'] = None
        y.pop('_vai', None)
        ctx.fixes.append({'sua': 've_hop_tac_co_khong', 'cau': y.get('cau')})
    return F


def normalize(d, ctx):
    F = {'act': {k: v for k, v in d.items() if k != 'sub_questions'}, 'sub': [x for x in d.get('sub_questions') or []]}
    F = run('chuan_hoa', F, ctx)
    d.clear()
    d.update(F['act'])
    d['sub_questions'] = F['sub']
    return ctx.issues, ctx.fixes


@rule('K.1', 'loai_vai')
def determiner(F, ctx):
    QF = _qf()
    for x in F['sub']:
        QF.apply_determiner(x)
    return F


@rule('K.2', 'loai_vai')
def filter_value_anchor(F, ctx):
    from app.nlu import relation_catalog as CAT
    from app.nlu import name_recognizer as NR
    for x in F['sub']:
        base_l = CAT.base_key(x.get('relation'))
        if x['type'] == 'loc' and not x.get('subject'):
            hits = {i for v in (x.get('constraints') or {}).values() if isinstance(v, str) for i in NR.named_ids(v, only_clear=False)
                    if D['node'].get(i, {}).get('type') not in CAT.PERSON and DLG.canon(DLG.orig(D['node'][i]['name'])) == DLG.canon(v)}
            t_hit = {D['node'][i]['type'] for i in hits}
            keys = [k for k, e_k in CAT.CATALOG.items() if t_hit and t_hit <= (e_k['nguon'] | e_k['dich']) and CAT.PERSON & (e_k['nguon'] | e_k['dich'])]
            if base_l not in keys:
                base_l = keys[0] if len(keys) == 1 else None
            if len(hits) == 1 and base_l:
                x['relation'] = base_l
                x['subject'] = hits.pop()
                x['type'], x['constraints'] = 'list', {}
                x['an_so'] = CAT.unknown_side(base_l, D['node'][x['subject']]['type'], x.get('an_so'))
    return F


@rule('K.6', 'loai_vai')
def filter_from_values(F, ctx):
    from app.nlu import constraint_matcher as CM
    QF = _qf()
    for i, x in enumerate(F['sub']):
        if x.get('subject') or x.get('object') or x.get('thanh_vien') or x.get('mo_ho') or x['type'] not in ('list', 'count', 'yes_no', 'value', 'other') \
                or x.get('tham_chieu') or x.get('phep') in ('so_sanh_gia_tri', 'so_sanh_tap'):
            continue
        cond = dict(QF.filter_conditions(x.get('cau') or ctx.text) or ctx.feats.get('loc') or {})
        g = CM.genre_in_text(x.get('cau') or ctx.text)
        if g and 'dong_nhac' not in cond:
            cond['dong_nhac'] = g['nhan']
        if not cond:
            continue
        F['sub'][i] = {**x, 'type': 'loc', 'dang': 'liet_ke', 'relation': None, 'constraints': {**{k: v for k, v in (x.get('constraints') or {}).items() if k in QF.COND_FILTER}, **cond},
                       'mo_ho': [], 'thieu_tham_chieu': False}
    return F


def _edge_count(anchor, key, side, types):
    from app.retrieval import catalog_query as CQ
    try:
        return len(CQ.fetch(key, anchor, side, sorted(types))) + len(CQ.profile_items(key, anchor, side, sorted(types)))
    except Exception:
        return 0


def _key_scores(text, spans):
    from app.nlu import relation_catalog as CAT
    RF = _rf()
    try:
        sel = RF.select_keys(RF.mask(text, spans), k=80)
    except Exception:
        sel = None
    out = {}
    for k, v in ((sel or ([], {}))[1] or {}).items():
        b = CAT.base_key(k) or k
        out[b] = max(out.get(b, -1), v)
    return out


def _ans_types(clause):
    return _qf().clause_types(clause, clause)[1]


PROVIDERS = {'edge_count': _edge_count, 'key_scores': _key_scores, 'ans_types': _ans_types}


def relation_candidates(anchor_type, ans_types):
    from app.nlu import relation_catalog as CAT
    return [k for k in CAT.CATALOG if CAT.fits(k, anchor_type, ans_types)]


def choose_relation(cands_with_edges, scores, margin, cluster=None, llm=None):
    if not cands_with_edges:
        return None, []
    ranked = sorted(cands_with_edges, key=lambda k: -scores.get(k, -1))
    if len(ranked) == 1:
        return ranked[0], []
    top = scores.get(ranked[0], -1)
    if llm in cands_with_edges and round(top - scores.get(llm, -1), 6) < round(margin, 6):
        return llm, []
    if round(top - scores.get(ranked[1], -1), 6) >= round(margin, 6):
        return ranked[0], []
    return None, ranked


def side_from_text(key, anchor, text, spans):
    """Vế được hỏi của khoá có hướng theo vai của neo đọc từ câu (role_frame.preposition_roles: giới từ + vị trí chủ ngữ): neo ở vai
    nguồn → hỏi vế đích, và ngược lại. None nếu câu không chỉ ra."""
    RF = _rf()
    rk = RF.role_key(key) or (key if key in RF.ROLE_KEYS else None)
    if not rk or RF.ROLE_KEYS[rk].get('doi_xung'):
        return None
    roles = [role for sp, (role, ids) in RF.preposition_roles(rk, text, spans).items() if anchor in ids]
    if len(set(roles)) != 1:
        return None
    return 'dich' if roles[0] == RF.ROLE_KEYS[rk]['vai'][0] else 'nguon'


def key_side(key, anchor_type, llm_key=None, llm_side=None):
    from app.nlu import relation_catalog as CAT
    if CAT.side_of(key, anchor_type):
        return CAT.unknown_side(key, anchor_type, None)
    if CAT.CATALOG[key]['doi_xung']:
        return 'dich'
    if key == llm_key and llm_side in ('nguon', 'dich'):
        return llm_side
    return 'ca_hai'


def object_type_ok(key, s_type, o_type):
    from app.nlu import relation_catalog as CAT
    e = CAT.CATALOG.get(key)
    if not e or not s_type or not o_type:
        return True
    return (s_type in e['nguon'] and o_type in e['dich']) or (s_type in e['dich'] and o_type in e['nguon'])


def wants_work(x, clause):
    from app.core import dialogue as DLG_
    w = DLG_.canon(clause or '').split()
    return (x.get('loai_dap_an') in ('BAI_HAT', 'ALBUM')) or any(DLG_.work_cue_before(w, j) for j in range(1, len(w) + 1))


@rule('D.3', 'loai_vai')
def object_type_filter(F, ctx):
    from app.nlu import relation_catalog as CAT
    for i, x in enumerate(F['sub']):
        base = CAT.base_key(x.get('relation')) if x.get('relation') else None
        s, o = x.get('subject'), x.get('object')
        if not base or not s or not o or s not in D['node'] or o not in D['node']:
            continue
        st_, ot_ = D['node'][s]['type'], D['node'][o]['type']
        if object_type_ok(base, st_, ot_) or not wants_work(x, x.get('cau') or ctx.text):
            continue
        if st_ in CAT.PERSON and ot_ in CAT.PERSON:
            F['sub'][i] = {**x, 'phep': 'canh_giua', 'type': 'list' if x.get('type') in ('quan_he', 'other', 'value') else x.get('type')}
            RT.hit('D.3', 'phep', i, note='hai_nguoi_tac_pham_chung')
            continue
        e = CAT.CATALOG[base]
        other = (e['dich'] if st_ in e['nguon'] else e['nguon']) & {'BAI_HAT', 'ALBUM'}
        if other:
            F['sub'][i] = {**x, 'object': None, 'thieu_doi_tuong': True, 'loai_thieu': sorted(other)}
            RT.hit('D.3', 'object', i, note=f'{ot_}->{",".join(sorted(other))}')
    return F


@rule('P.2', 'loai_vai')
def attribute_of_key(F, ctx):
    from app.nlu import relation_catalog as CAT
    for i, x in enumerate(F['sub']):
        base = CAT.base_key(x.get('relation')) if x.get('relation') else None
        if not base or base not in CAT.CATALOG or not x.get('subject') or x.get('object') or x.get('thanh_vien'):
            continue
        clause = x.get('cau') or ctx.text
        for t in CAT.CATALOG[base]['thuoc_tinh_bo_sung']:
            pat = (DLG.TT_YN.get(t['hoi']) or (None, None, None))[2]
            if pat and re.search('(?i)(?<!\\w)(?:' + pat + ')(?!\\w)', clause):
                F['sub'][i] = x = {**x, 'relation': t['hoi'], 'type': 'value' if x['type'] in ('other', 'value') else x['type']}
                RT.hit('P.2', 'relation', i, note=t['hoi'])
                break
        if x['type'] == 'other' and x.get('relation') in CAT.CATALOG:
            F['sub'][i] = {**x, 'type': 'list', 'dang': 'liet_ke'}
            RT.hit('P.2', 'type', i, note='other_to_list')
    return F


@rule('P.1', 'loai_vai')
def legacy_ops(F, ctx):
    from app.nlu import relation_catalog as CAT
    from app.retrieval import catalog_query as CQ
    for i, x in enumerate(F['sub']):
        op = CAT.PHEP_CU.get(x.get('relation'))
        if op == 'rang_buoc_vai':
            role = CQ.constraints_from_text(x.get('cau') or ctx.text).get('vai_tro')
            F['sub'][i] = {**x, 'relation': 'cuoc_thi', 'phep': x.get('phep') or 'liet_ke',
                           'constraints': {**(x.get('constraints') or {}), **({'vai_tro': role} if role else {})}}
            RT.hit('P.1', 'relation', i, note=f'rang_buoc_vai:{role}')
        elif op == 'lay_hop':
            a = x.get('subject')
            if not a or a not in D['node'] or x.get('object') or x.get('thanh_vien') or x['type'] not in ('list', 'count') \
                    or (x.get('constraints') or {}).get('loai_dich') or x.get('relation_con'):
                continue
            at = D['node'][a]['type']
            keys = [k for k in CAT.PHEP['lay_hop']['khoa'] if CAT.fits(k, at, CAT.PERSON)
                    and PROVIDERS['edge_count'](a, k, CAT.unknown_side(k, at, None), CAT.PERSON) > 0]
            if keys:
                F['sub'][i] = {**x, 'phep': 'lay_hop', 'hop_khoa': keys, 'loai_dap_an_tap': sorted(CAT.PERSON)}
                RT.hit('P.1', 'relation', i, note='lay_hop:' + ','.join(keys))
    return F


ENTITY_TYPES = ('BAI_HAT', 'ALBUM', 'NGUOI', 'NHOM_NHAC', 'CONG_TY', 'GIAI_THUONG', 'CUOC_THI', 'DONG_NHAC', 'TIET_MUC')


# entity types a profile field can itself answer with; asking another entity type means the field is the wrong reading
ATTR_TYPES = {**{k: {'NGUOI'} for k in ('vo_chong', 'cha_me', 'con_cai', 'con', 'nguoi_sang_lap', 'thanh_vien_cu', 'ten_that', 'nghe_danh')},
              'noi_bat': {'BAI_HAT', 'ALBUM'}, 'tac_pham_noi_bat': {'BAI_HAT', 'ALBUM'}, 'hang': {'CONG_TY'}, 'the_loai': {'DONG_NHAC'}, 'danh_hieu': {'GIAI_THUONG'}}


def attr_as_entity(x):
    a = x.get('subject')
    want = (x.get('constraints') or {}).get('loai_dich') or x.get('loai_dap_an')
    if not a or x.get('type') not in ('list', 'count') or want not in ENTITY_TYPES:
        return False
    # "hoạt động trong NHÓM NHẠC nào" (nam_hoat_dong), "học cùng THẦY nào" (hoc_van): the field cannot give that entity type,
    # so it is a graph question even when the field is filled
    if DOM_INTL() and x.get('cau') and want not in set(PROVIDERS['ans_types'](x['cau']) or ()):
        # quốc tế: loại thực thể chỉ do mô hình tự điền (câu không có từ hỏi / danh từ loại nào chỉ loại đó, vd «choi nhac cu gi» ghi
        # loai_dap_an DONG_NHAC theo ví dụ «chơi thể loại gì») thì không biến câu hỏi thuộc tính thành câu hỏi quan hệ
        return False
    if want not in ATTR_TYPES.get(x.get('relation'), ()):
        return True
    return not ((D.get('TT') or {}).get(a) or {}).get(x.get('relation'))


@rule('G.1', 'loai_vai')
def unnamed_anchor(F, ctx):
    named = set(ctx.feats.get('ten') or [])
    if not named or ctx.feats.get('thu_tu') or ctx.feats.get('tinh_luoc'):
        return F
    QF = _qf()
    for i, x in enumerate(F['sub']):
        clause = x.get('cau') or ctx.text
        if x.get('tham_chieu') or x.get('ke_thua') or x.get('chi_so_danh_sach') or QF.RE_REFERENCE.search(clause) or QF.RE_REFERENCE_KD.search(DLG.strip_accents(clause)):
            continue
        drop = [o for o in ('subject', 'object') if x.get(o) and x[o] not in named and (D['node'].get(x[o]) or {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
        if not drop or len(drop) == 2:
            continue
        y = dict(x)
        for o in drop:
            y[o] = None
        if not y.get('subject') and y.get('object'):
            y['subject'], y['object'] = y['object'], None
        if y.get('type') in ('quan_he', 'yes_no') and not y.get('object'):
            y['type'], y['dang'] = 'list', QF.TYPE_FORM.get('list', y.get('dang'))
        F['sub'][i] = y
        RT.hit('G.1', drop[0], i, note='khong_neu_trong_cau')
    return F


@rule('A.1', 'loai_vai')
def attribute_by_lexicon(F, ctx):
    from app.nlu import wh_words as WH
    named = set(ctx.feats.get('ten') or [])
    for i, x in enumerate(F['sub']):
        a = x.get('subject')
        if x.get('relation') not in (None, 'ngoai_danh_muc') or not a or a not in D['node']:
            continue
        clause = x.get('cau') or ctx.text
        tt = (D.get('TT') or {}).get(a) or {}
        lex = [k for k, d in DLG.TT_YN.items() if d[2] and re.search('(?i)(?<!\\w)(?:' + d[2] + ')(?!\\w)', clause)]
        hits = [k for k in lex if any(tt.get(c) for c in (DLG.TT_YN[k][1] or [k]))] or (lex if len(lex) == 1 and x.get('type') in ('count', 'value') else [])
        if len(hits) == 1:
            y = {**x, 'relation': hits[0], 'type': 'value', 'dang': _qf().TYPE_FORM.get('value', x.get('dang'))}
            if y.get('object') and (y['object'] not in named or y['object'] == a):
                y['object'] = None
            F['sub'][i] = y
            RT.hit('A.1', 'relation', i, note=hits[0])
            continue
        w = WH.wh_of(clause) or {}
        if w.get('loai_dap_an') == 'NOI' and not hits and x.get('relation') is None:
            F['sub'][i] = {**x, 'relation': 'ngoai_danh_muc', 'cum_hoi': x.get('cum_hoi') or _qf().asked_phrase(clause, [sp for sp, _ in ctx.spans])}
            RT.hit('A.1', 'relation', i, note='noi_ngoai_danh_muc')
    return F


@rule('C.1', 'loai_vai')
def relation_by_type(F, ctx):
    from app.nlu import relation_catalog as CAT
    from app.core import focus_stack as FST
    margin = FST.cfg()['quan_he']['nguong_noi_troi']
    # Khoá LLM gán cho từng ý trước khi chọn lại: hai ý khác câu cùng neo cùng khoá LLM = LLM chép khoá sang ý sau,
    # khoá đó không còn là bằng chứng cho ý sau (không được ưu tiên hoà điểm, và nhường khoá ý trước đã lấy).
    # Chỉ tính là chép khi toàn bộ khung giống hệt (loại, phép, ràng buộc, loại con), khác mỗi câu.
    llm_in = [((x.get('subject'), CAT.base_key(x.get('relation')) if x.get('relation') else None, x.get('type'), x.get('phep'), x.get('loai_dap_an'),
                repr(sorted((x.get('constraints') or {}).items())), x.get('relation_con') or None), DLG.canon(x.get('cau') or '')) for x in F['sub']]
    for i, x in enumerate(F['sub']):
        a = x.get('subject')
        if DOM_INTL() and x.get('ke_thua') and 'relation' in (x.get('ke_thua_o') or []):
            continue   # quan hệ kế thừa từ lượt trước (luật 4.5): không chọn lại theo số cạnh, không nới thành hợp nhiều khoá
        copied = [j for j in range(i) if llm_in[j][0][1] and llm_in[j][0] == llm_in[i][0] and llm_in[j][1] and llm_in[j][1] != llm_in[i][1]]
        if not a or a not in D['node'] or x.get('object') or x.get('thanh_vien') or x['type'] not in ('list', 'count', 'value', 'other', 'quan_he', 'intro', 'yes_no') \
                or (x.get('relation') in DLG.TT_YN and not attr_as_entity(x)) or x.get('phep') in ('so_sanh_gia_tri', 'so_sanh_tap', 'lay_hop', 'chi_tiet'):
            continue
        if x.get('relation') in DLG.TT_YN:
            RT.hit('C.1', 'relation', i, note='thuoc_tinh_thanh_thuc_the:' + x['relation'])
            F['sub'][i] = x = {**x, 'relation': None}
        base_llm = CAT.base_key(x.get('relation')) if x.get('relation') else None
        if x['type'] == 'yes_no' and base_llm in CAT.CATALOG:
            at0 = D['node'][a]['type']
            side0 = CAT.unknown_side(base_llm, at0, None)
            want0 = CAT.CATALOG[base_llm]['dich'] if side0 == 'dich' else CAT.CATALOG[base_llm]['nguon']
            if PROVIDERS['edge_count'](a, base_llm, side0, want0) > 0:
                F['sub'][i] = {**x, 'type': 'list', 'dang': 'liet_ke', 'catalog': base_llm, 'an_so': side0, '_ep_danh_muc': True}
                RT.hit('C.1', 'type', i, note=f'ton_tai:{base_llm}')
                continue
        ans = set(PROVIDERS['ans_types'](x.get('cau') or ctx.text) or CAT.ANSWER_TYPE.get(x.get('loai_dap_an') or '', set()))
        if not ans:
            continue
        at = D['node'][a]['type']
        cands = relation_candidates(at, ans)
        llm0 = CAT.base_key(x.get('relation')) if x.get('relation') else None
        llm_side = (x.get('an_so') if x.get('an_so') in ('nguon', 'dich') else None) or CAT.MEANING_KEY.get(x.get('relation'), (None, None))[1]
        side_of = {k: key_side(k, at, llm0, llm_side) for k in cands}
        if DOM_INTL():
            for k in cands:
                sd_ = side_from_text(k, a, x.get('cau') or ctx.text, ctx.spans)
                if sd_ and not CAT.side_of(k, at):
                    side_of[k] = sd_   # vai đọc từ giới từ / vị trí chủ ngữ trong câu thắng chiều đoán (khoá người → người hai chiều)
        cnt = lambda k, sd: PROVIDERS['edge_count'](a, k, sd, ans & (CAT.CATALOG[k]['dich'] | CAT.CATALOG[k]['nguon']))
        counts = {k: (cnt(k, 'nguon') + cnt(k, 'dich') if side_of[k] == 'ca_hai' else cnt(k, side_of[k])) for k in cands}
        with_edges = [k for k in cands if counts[k] > 0]
        if not with_edges:
            continue
        from app.nlu import wh_words as WH
        exact = CAT.ANSWER_TYPE.get((WH.wh_of(x.get('cau') or ctx.text) or {}).get('loai_dap_an') or x.get('loai_dap_an') or '')
        primary = [k for k in with_edges if exact and CAT.fits(k, at, exact)]
        if primary and len(primary) < len(with_edges):
            RT.hit('C.1', 'type', i, note='loai_chinh:' + ','.join(primary))
            with_edges = primary
        taken = {F['sub'][j].get('catalog') for j in copied} - {None}
        if copied:
            RT.hit('C.1', 'relation', i, note='khoa_chep:' + ','.join(sorted(taken)))
        scores = PROVIDERS['key_scores'](x.get('cau') or ctx.text, [sp for sp, _ in ctx.spans])
        if DOM_INTL():
            # Cách nói của một cột hồ sơ thuộc khoá danh mục (vo_chong / con_cai / cha_me → gia_dinh, thanh_vien_cu → thanh_vien …) là
            # bằng chứng cho chính khoá cha: «X lấy ai» khớp vo_chong 0.89 nhưng gia_dinh chỉ 0.75 – không gộp thì khoá cha hoà điểm với
            # khoá lạ và câu rơi về hợp mọi quan hệ.
            scores = dict(scores)
            for h_, (pk_, _t) in CAT.COT_HOI.items():
                if h_ in scores and h_ != pk_:
                    scores[pk_] = max(scores.get(pk_, -1), scores[h_])
        if (x['type'] == 'intro' or x.get('relation') == 'gioi_thieu') and round(max(scores.get(k, -1) for k in with_edges) - scores.get('gioi_thieu', -1), 6) < round(margin, 6):
            continue
        llm = CAT.base_key(x.get('relation')) if x.get('relation') and not copied else None
        if llm in CAT.CATALOG and llm not in with_edges:
            llm = next((k for k in with_edges if CAT.CATALOG[k]['ho'] == CAT.CATALOG[llm]['ho']), llm)
        # Khoá LLM chọn không có cạnh nào ở neo (vd. «Can có thành viên nào» mà đồ thị chưa ghi thành viên): không được đổi sang một
        # quan hệ khác chỉ vì nó có cạnh (trả lời sai câu hỏi – người thân thay cho song ca). Cùng nguyên tắc choose_relation: khoá LLM
        # giữ khi điểm nó không kém khoá có cạnh tốt nhất quá ngưỡng nổi trội → trả lời 'chưa ghi nhận' cho đúng quan hệ được hỏi.
        from app import domain as DOM_
        if DOM_.INTL and llm in CAT.CATALOG and llm in cands and llm not in with_edges and not copied \
                and round(max(scores.get(k, -1) for k in with_edges) - scores.get(llm, -1), 6) < round(margin, 6):
            side = side_of[llm] if side_of[llm] != 'ca_hai' else (llm_side or 'dich')
            rel = CAT.directed_key(llm, side)
            F['sub'][i] = {**x, 'type': 'list' if x['type'] in ('other', 'quan_he', 'intro', 'yes_no') else x['type'], 'relation': rel if rel in DLG.MEANING else (llm if llm in DLG.MEANING else rel),
                           'catalog': llm, 'an_so': side, 'loai_dap_an': x.get('loai_dap_an') or sorted(ans)[0], 'hop_khoa': None, '_ep_danh_muc': True}
            RT.hit('C.1', 'relation', i, note=f'llm_khong_canh:{llm}')
            continue
        one, union = choose_relation(with_edges, scores, margin, llm=llm)
        if one and side_of[one] == 'ca_hai':
            one, union = None, [one]
        if one:
            side = side_of[one]
            rel = CAT.directed_key(one, side)
            F['sub'][i] = {**x, 'type': 'list' if x['type'] in ('other', 'quan_he', 'intro', 'yes_no') else x['type'], 'relation': rel if rel in DLG.MEANING else (one if one in DLG.MEANING else rel), 'catalog': one, 'an_so': side,
                           'loai_dap_an': x.get('loai_dap_an') or sorted(ans)[0], 'hop_khoa': None, '_ep_danh_muc': True}
            RT.hit('C.1', 'relation', i, note=f'{"llm" if one == llm else "don"}:{one}<-{llm}')
        else:
            F['sub'][i] = {**x, 'type': 'list' if x['type'] in ('other', 'quan_he', 'intro', 'yes_no') else x['type'], 'hop_khoa': union, 'hop_ben': {k: side_of[k] for k in union},
                           'catalog': union[0], 'loai_dap_an': x.get('loai_dap_an') or sorted(ans)[0]}
            RT.hit('C.1', 'relation', i, note=f'hop:{",".join(union)}<-{llm}')
            try:
                import json as _j
                import time as _t
                with open(RT.LOG / 'hop_quan_he.jsonl', 'a') as f_:
                    f_.write(_j.dumps({'t': _t.time(), 'cau': x.get('cau') or ctx.text, 'loai_neo': at, 'loai_dap_an': sorted(ans), 'khoa': union,
                                       'canh': {k: counts[k] for k in union}, 'diem': {k: scores.get(k) for k in union}, 'llm': llm}, ensure_ascii=False) + '\n')
            except Exception:
                pass
    return F


RE_SET_WORD = re.compile(r'(?i)(?<!\w)(?:cùng|chung|với nhau|lẫn nhau|nhau|cả|đều|ai|những ai|nhóm nào)(?!\w)')
RE_FILTER_AMONG = re.compile(r'(?i)(?<!\w)trong số(?!\w)')


@rule('K.9', 'loai_vai')
def named_set(F, ctx):
    """3+ named people/groups in one clause with a set cue ("cùng, chung, với nhau, cả, ai…"): the clause is about the whole set.
    The LLM tends to keep only two of them (subject/object) or none when it splits the question into per-pair sub-questions."""
    persons = [i for i in _named_ids(ctx.named, True)]
    if len(persons) < 3:
        return F
    out, seen = [], set()
    for x in F['sub']:
        clause = x.get('cau') or ctx.text
        inside = [i for sp, i, c in ctx.named for i in [i or (c[0] if len(c) == 1 else None)] if i in persons and sp.lower() in clause.lower()]
        inside = list(dict.fromkeys(inside))
        # only a clause without anchors, or one where the LLM kept a pair out of the set; a clause anchored on one person
        # ("Thu Phương làm HLV cho ai, trong đó A và B …") is not the set question; comparisons have their own frame
        pair_from_set = x.get('subject') in inside and x.get('object') in inside
        unanchored = not x.get('subject') and not x.get('object')
        one_from_set = len(F['sub']) == 1 and x.get('subject') in inside and not x.get('object')  # single clause: the LLM kept one of the set
        if len(inside) >= 3 and (pair_from_set or unanchored or one_from_set) and RE_SET_WORD.search(clause) and not RE_FILTER_AMONG.search(clause) \
                and x.get('phep') not in ('so_sanh_gia_tri', 'so_sanh_tap', 'canh_giua', 'chi_tiet') \
                and x['type'] in ('yes_no', 'list', 'value', 'other', 'quan_he') and len(x.get('thanh_vien') or []) < len(inside):
            x = {**x, 'thanh_vien': inside[:6], 'subject': None, 'object': None}
        key = (x.get('cau'), x.get('relation'), x['type'], tuple(x.get('thanh_vien') or ()), x.get('subject'), x.get('object'))
        if x.get('thanh_vien') and key in seen:
            continue  # per-pair sub-questions collapse into the single set question
        seen.add(key)
        out.append(x)
    F['sub'] = out
    return F


RE_SING_WITH = re.compile(r'(?i)(?<!\w)(?:hát cùng|hát chung|hát với|song ca|kết hợp|hợp ca|góp giọng|feat|ft)(?!\w)')


@rule('K.10', 'loai_vai')
def pair_with_work(F, ctx):
    """"A hát cùng B bài Z": two people + one work in a clause with a sing-together verb. The LLM often keeps A and the work
    (object = song) and drops B. Rebuild the person pair (relation hat_cung) and keep the asked work in _bai_hoi."""
    for i, x in enumerate(F['sub']):
        clause = x.get('cau') or ctx.text
        if not RE_SING_WITH.search(clause) or x.get('thanh_vien'):
            continue
        ids = list(dict.fromkeys(j for sp, j, c in ctx.named for j in [j or (c[0] if len(c) == 1 else None)] if j and sp.lower() in clause.lower()))
        ppl = [j for j in ids if _person(j)]
        work = [j for j in ids if D['node'].get(j, {}).get('type') in ('BAI_HAT', 'ALBUM')]
        if len(ppl) != 2 or len(work) != 1 or x.get('subject') not in ppl:
            continue
        other = next(j for j in ppl if j != x['subject'])
        if x.get('object') == other:
            continue
        if x.get('object') not in (None, work[0]):
            continue
        F['sub'][i] = {**x, 'object': other, 'relation': 'hat_cung', '_bai_hoi': work[0]}
    return F


@rule('K.8', 'loai_vai')
def set_question(F, ctx):
    for i, x in enumerate(F['sub']):
        if len(x.get('thanh_vien') or []) >= 2 and x.get('relation') in DLG.MEANING and x['type'] in ('yes_no', 'quan_he') and not x.get('object'):
            F['sub'][i] = {**x, 'type': 'list', 'dang': 'liet_ke', 'subject': None, 'tap_phep': x.get('tap_phep') or 'giao'}
    return F


@rule('K.7', 'loai_vai')
def drop_empty_pair(F, ctx):
    from app.nlu import relation_catalog as CAT
    subs = F['sub']
    groups = [(set(y.get('thanh_vien') or []), CAT.base_key(y.get('relation'))) for y in subs if len(y.get('thanh_vien') or []) >= 2]
    # quốc tế: vế cặp có ĐẠI TỪ tân ngữ chưa giải («Taylor Swift với ông ấy có quan hệ gì») không bị xoá im lặng – để bước hỏi lại
    # thiếu đối tượng (thieu_doi_tuong) hỏi người dùng
    obj_pron_ = lambda x: DOM_INTL() and bool(re.search(r'(?i)(?<!\w)(?:với|và|cùng|cho|của)\s+(?:' + _qf().RE_REFERENCE.pattern.replace('(?i)', '') + r')', x.get('cau') or ''))
    keep = [x for x in subs if not (x['type'] == 'quan_he' and x.get('subject') and not x.get('object') and not x.get('thanh_vien') and not obj_pron_(x)
                                     and any(y is not x and y.get('subject') == x['subject'] and y.get('relation') for y in subs))
            and not (x.get('subject') and not x.get('thanh_vien') and any(x['subject'] in g and (b == CAT.base_key(x.get('relation')) or not x.get('relation')) for g, b in groups))]
    if len(keep) < len(subs):
        F['sub'] = keep
    return F


@rule('K.3', 'loai_vai')
def members_work_pair(F, ctx):
    from app.nlu import relation_catalog as CAT
    for x in F['sub']:
        tv = [i for i in x.get('thanh_vien') or [] if i in D['node']]
        base = CAT.base_key(x.get('relation'))
        ans_t = set(CAT.ANSWER_TYPE.get(x.get('loai_dap_an') or '', set()))
        if len(tv) == 2 and x['type'] in ('list', 'count') and ans_t and ans_t <= CAT.WORK and base in CAT.CATALOG \
                and not (ans_t & (CAT.CATALOG[base]['nguon'] | CAT.CATALOG[base]['dich'])):
            x['subject'], x['object'], x['thanh_vien'], x['phep'] = tv[0], tv[1], [], 'canh_giua'
    return F


@rule('K.4', 'loai_vai')
def same_type_pair(F, ctx):
    from app.nlu import relation_catalog as CAT
    for x in F['sub']:
        # list too: WH (stage dac_trung) may turn "X và Y có cùng … nào" into yes_no only after this stage
        if x.get('phep') in ('canh_giua', 'so_sanh_tap', 'so_sanh_gia_tri') or x['type'] not in ('yes_no', 'list') or not (x.get('subject') and x.get('object')):
            continue
        base, ta, tb = CAT.base_key(x.get('relation')), D['node'].get(x['subject'], {}).get('type'), D['node'].get(x['object'], {}).get('type')
        e_ = CAT.CATALOG.get(base) if base else None
        if e_ and ta and ta == tb and not (ta in e_['nguon'] and ta in e_['dich']):
            x['phep'], x['thanh_vien'] = 'so_sanh_tap', [x['subject'], x['object']]
    return F


# Khuôn câu HAI thực thể (đồ thị quốc tế): từ khoá cấu trúc của câu quyết định phép, không để LLM đoán –
#   «A và B liên hệ / nối với nhau qua (những) ai»            → quan_he (cạnh trực tiếp + đường nối gián tiếp, pipeline.pair_tier1)
#   «A và B có điểm (gì) chung / giống nhau / so sánh A và B»  → compare (điểm chung nhiều quan hệ + đường nối); có thước đo («hơn», «nhiều»,
#                                                                «tuổi» …) thì giữ phép so_sanh_gia_tri
#   «A và B (có) chung / cùng <danh từ vai | động từ> …»     → so_sanh_tap trên đúng khoá của danh từ / động từ, an_so = vai được hỏi
#   «ngoài A (ra), còn ai … B»                              → hỏi danh sách về B, loại A khỏi đáp án (loai_tru)
_RE_QUA_AI = re.compile(r'(?i)(?<!\w)(?:(?:liên hệ|nối|kết nối|quen)(?:\s+với\s+nhau)?\s+(?:qua|thông qua)\s+(?:những\s+)?(?:ai|người nào|nghệ sĩ nào)|qua\s+(?:những\s+)?(?:ai|người nào)\s+(?:mà\s+)?(?:liên hệ|quen|nối))(?!\w)')
_RE_DIEM_CHUNG = re.compile(r'(?i)(?<!\w)(?:điểm\s+(?:gì\s+|nào\s+)?(?:chung|giống)|giống\s+nhau|có\s+gì\s+giống|so\s+sánh|khác\s+nhau)(?!\w)')
_RE_THUOC_DO = re.compile(r'(?i)(?<!\w)(?:hơn|nhất|nhiều|ít|tuổi|già|trẻ|sớm|muộn|lâu)(?!\w)')
_RE_CHUNG = re.compile(r'(?i)(?<!\w)(?:có\s+)?(?:chung|cùng)(?!\w)')


def _common_role(after):
    """(khoá, an_so) theo danh từ vai / động từ ngay sau «chung / cùng» (≤ 3 từ), từ bảng role_frame (ROLE_KEYS.danh_tu, VERB_SUBJECT)."""
    from app.nlu import relation_catalog as CAT
    RF = _rf()
    head = after[:60].lower()
    for rk, e in RF.ROLE_KEYS.items():
        base = CAT.base_key(rk) or rk
        if e.get('doi_xung') or base not in CAT.CATALOG or base in CAT.KHOA_AN:
            continue
        src, dst = e['vai']
        for role, nouns in (e.get('danh_tu') or {}).items():
            if any(re.match(r'\s*(?:\S+\s+){0,2}?' + re.escape(n) + r'(?!\w)', head) for n in nouns):
                return base, ('nguon' if role == src else 'dich')
        for pat, role in RF.VERB_SUBJECT.get(rk, ()):
            if re.match(r'\s*(?:\S+\s+){0,1}?' + pat, head):
                return base, ('dich' if role == src else 'nguon')   # hai neo giữ vai «role»: vế được hỏi là vai kia
    return None


@rule('K.14', 'loai_vai')
def two_entity_template(F, ctx):
    from app import domain as DOM_
    if not DOM_.INTL:
        return F
    PERSON_ = ('NGUOI', 'NHOM_NHAC')
    for x in F['sub']:
        if not isinstance(x, dict):
            continue
        pair = [i for i in ([x.get('subject'), x.get('object')] if x.get('subject') and x.get('object') else (x.get('thanh_vien') or [])) if i in D['node']]
        text = x.get('cau') or ctx.q_raw or ctx.q
        low = text.lower()
        m_ngoai = re.search(r'(?i)(?<!\w)ngoài\s+(.+?)\s+(?:ra\b|,|thì|còn)', text)
        prev_ds = [i for i in (((ctx.st.get('luot_ct') or [{}])[-1] or {}).get('ds') or [])] if ctx.st else []
        ex_named = [i for sp, ids in ctx.spans if m_ngoai and sp.lower() in m_ngoai.group(1).lower() for i in (ids or [])]
        befores = _prev_frames(ctx.st) if m_ngoai and prev_ds else []
        if m_ngoai and befores and ex_named and any(i in prev_ds for i in ex_named) and befores[-1].get('subject'):
            # câu tiếp «ngoài X ra còn ai (khác)»: X là một mục của danh sách vừa hiển thị, KHÔNG phải chủ thể mới – giữ khung lượt trước,
            # loại những mục đã kể
            p_ = befores[-1]
            x.update({k_: p_.get(k_) for k_ in ('subject', 'relation', 'catalog', 'an_so', 'loai_dap_an', 'constraints')})
            x.update({'object': None, 'thanh_vien': [], 'type': 'list', 'phep': 'liet_ke', 'ke_thua': True,
                      'loai_tru': list(dict.fromkeys([i for i in ex_named if i in prev_ds] + prev_ds))})
            RT.hit('K.14', 'loai_tru', note='muc_luot_truoc')
            continue
        if m_ngoai and len(pair) == 2:
            ex = [i for sp, ids in ctx.spans if sp.lower() in m_ngoai.group(1).lower() for i in ids if i in pair]
            if len(set(ex)) == 1:
                keep = [i for i in pair if i not in ex][0]
                x.update({'subject': keep, 'object': None, 'thanh_vien': [], 'loai_tru': ex[:1], 'type': 'list' if x.get('type') in ('yes_no', 'quan_he', 'compare', 'other') else x['type'],
                          'phep': 'liet_ke'})
                RT.hit('K.14', 'loai_tru', note=ex[0])
                continue
        if len(pair) != 2 or not all(D['node'][i].get('type') in PERSON_ for i in pair):
            continue
        if _RE_QUA_AI.search(text):
            x.update({'subject': pair[0], 'object': pair[1], 'thanh_vien': [], 'type': 'quan_he', 'relation': None, 'phep': 'canh_giua'})
            RT.hit('K.14', 'type', note='duong_noi')
            continue
        m_ve = re.search(r'(?<!\w)về\s+', low)
        about = _common_role(low[m_ve.end():]) if m_ve else None   # «… khác nhau thế nào VỀ hãng đĩa»: so trên đúng quan hệ được nêu
        if _RE_DIEM_CHUNG.search(text) and not _RE_THUOC_DO.search(_RE_DIEM_CHUNG.sub(' ', low)) and not about:
            x.update({'subject': pair[0], 'object': pair[1], 'thanh_vien': [], 'type': 'compare', 'relation': None, 'phep': None})
            RT.hit('K.14', 'type', note='diem_chung')
            continue
        # mọi «chung / cùng» trong câu (không chỉ cái đầu: «A cùng B có chung nhà sản xuất…»); lấy cái đầu tiên có danh từ / động từ vai
        hit = about if about and _RE_DIEM_CHUNG.search(text) else next((h for h in (_common_role(low[m.end():]) for m in _RE_CHUNG.finditer(low)) if h), None)
        if hit:
            base, side = hit
            from app.nlu import relation_catalog as CAT
            x.update({'thanh_vien': pair, 'subject': pair[0], 'object': pair[1], 'relation': CAT.directed_key(base, side), 'catalog': base, 'an_so': side, 'phep': 'so_sanh_tap'})
            RT.hit('K.14', 'phep', note=f'{base}:{side}')
    return F


def _type_ok(x, text):
    """Hàm kiểm loại neo hợp với điều được hỏi (khoá thuộc tính → ATTR_TYPE; khoá danh mục → loại đáp án theo từ hỏi); None khi không biết."""
    from app.nlu import relation_catalog as CAT
    rel = x.get('relation')
    if rel in DLG.TT_YN and DLG.ATTR_TYPE.get(rel):
        return lambda t: t in DLG.ATTR_TYPE[rel]
    if CAT.base_key(rel) in CAT.CATALOG:
        from app.nlu import wh_words as WH_
        ans = CAT.ANSWER_TYPE.get((WH_.wh_of(x.get('cau') or text) or {}).get('loai_dap_an') or '', set()) \
            or CAT.ANSWER_TYPE.get(x.get('loai_dap_an') or '', set()) or set(PROVIDERS['ans_types'](x.get('cau') or text) or ())
        return (lambda t: CAT.fits(rel, t, ans)) if ans else None
    return None


def pick_by_type(x, text):
    """Tên mơ hồ giữa người và nhóm (mo_ho): đúng MỘT ứng viên hợp loại với điều được hỏi → id đó (để khỏi hỏi lại), ngược lại None."""
    amb = [i for i in (x.get('mo_ho') or []) if i in D['node']]
    if len(amb) < 2 or x.get('object') or not all(D['node'][i].get('type') in ('NGUOI', 'NHOM_NHAC') for i in amb):
        return None
    ok = _type_ok(x, text)
    fit = [i for i in amb if ok and ok(D['node'][i].get('type'))]
    return fit[0] if len(fit) == 1 else None


@rule('K.16', 'loai_vai')
def anchor_type_fit(F, ctx):
    """Tên trùng giữa người và nhóm (Marilyn Manson, Queen / Queen Latifah): ứng viên đã chọn không hợp loại với điều được hỏi (nhóm
    không có năm sinh, «X thuộc ban nhạc nào» hỏi về NGƯỜI) mà cùng cụm tên có đúng MỘT ứng viên hợp loại → chọn ứng viên đó."""
    if not DOM_INTL():
        return F
    from app.nlu import relation_catalog as CAT
    for x in F['sub']:
        s_ = x.get('subject') if isinstance(x, dict) else None
        amb_ = [i for i in (x.get('mo_ho') or []) if i in D['node']] if isinstance(x, dict) and not s_ else []
        if amb_ and not x.get('object'):
            s_ = amb_[0]   # tên mơ hồ (mo_ho) chưa chọn: xét cùng luật loại – chỉ một ứng viên hợp loại thì chọn, khỏi hỏi lại
        if not s_ or s_ not in D['node'] or x.get('object'):
            continue
        rel = x.get('relation')
        st = D['node'][s_].get('type')
        if rel in DLG.TT_YN and DLG.ATTR_TYPE.get(rel):
            ok = lambda t: t in DLG.ATTR_TYPE[rel]
        elif CAT.base_key(rel) in CAT.CATALOG:
            from app.nlu import wh_words as WH_
            # loại đáp án theo TỪ HỎI trước («ban nhạc nào» → NHOM_NHAC), rồi khung LLM, rồi bộ đoán loại rộng
            ans = CAT.ANSWER_TYPE.get((WH_.wh_of(x.get('cau') or ctx.text) or {}).get('loai_dap_an') or '', set()) \
                or CAT.ANSWER_TYPE.get(x.get('loai_dap_an') or '', set()) or set(PROVIDERS['ans_types'](x.get('cau') or ctx.text) or ())
            if not ans:
                continue
            ok = lambda t: CAT.fits(rel, t, ans)
        else:
            continue
        if amb_:
            fit_ = [i for i in amb_ if D['node'][i].get('type') in ('NGUOI', 'NHOM_NHAC') and ok(D['node'][i].get('type'))]
            if len(fit_) == 1 and all(D['node'][i].get('type') in ('NGUOI', 'NHOM_NHAC') for i in amb_):
                x['subject'], x['mo_ho'] = fit_[0], []
                RT.hit('K.16', 'subject', note='mo_ho:' + fit_[0])
            continue
        if ok(st) or st not in ('NGUOI', 'NHOM_NHAC'):
            continue   # chỉ phân xử trùng tên người ↔ nhóm; không bao giờ đổi một tác phẩm / hãng sang nghệ sĩ
        alt = list(dict.fromkeys(i for sp, ids in ctx.spans if s_ in (ids or []) for i in ids if i != s_ and i in D['node']
                                 and D['node'][i].get('type') in ('NGUOI', 'NHOM_NHAC') and ok(D['node'][i].get('type'))))
        if len(alt) == 1:
            x['subject'] = alt[0]
            RT.hit('K.16', 'subject', note=alt[0])
    return F


@rule('T.1', 'tham_chieu')
def carry_subject(F, ctx):
    sub = F['sub']
    for k_, x in enumerate(sub[1:], 1):
        prev = sub[k_ - 1]
        if prev.get('subject') and not x.get('thuc_the_neu') and not x.get('tham_chieu') and not x.get('mo_ho') \
                and x.get('subject') != prev['subject'] and x.get('object') != prev['subject'] and DLG.canon(x['cau']) != DLG.canon(ctx.q):
            x['subject'] = prev['subject']
            x['tham_chieu'] = prev.get('tham_chieu', False)
    return F


@rule('K.5', 'loai_vai')
def family_field(F, ctx):
    QF = _qf()
    for x in F['sub']:
        if x['relation'] in QF.FAMILY_FIELD and x.get('object') and x['type'] in ('yes_no', 'value', 'other') and D['node'].get(x['object'], {}).get('type') in PERSON:
            m_ = re.search(DLG.TT_YN[x['relation']][2], QF.RE_REFERENCE.sub(' ', x['cau']), re.I)
            x['relation_con'] = m_.group(0) if m_ else QF.FAMILY_FIELD[x['relation']]
            x['relation'], x['type'], x['dang'] = 'gia_dinh', 'yes_no', QF.TYPE_FORM['yes_no']
    return F


@rule('T.2', 'tham_chieu')
def ambiguity_by_others(F, ctx):
    resolved = {i for x in F['sub'] for i in (x['subject'], x['object']) if i}
    for x in F['sub']:
        if x.get('mo_ho'):
            c_ = [i for i in x['mo_ho'] if i in resolved]
            if len(c_) == 1:
                x['subject'] = x['subject'] or c_[0]
                x['mo_ho'] = []
    return F


@rule('T.3', 'tham_chieu')
def merge_pairs(F, ctx):
    QF = _qf()
    F['sub'] = QF.merge_split_anchors(QF.merge_cloned_pairs(F['sub']), ctx.q)
    return F


@rule('4.2', 'tham_chieu')
def value_reference(F, ctx):
    keys = list(dict.fromkeys(list(ctx.feats.get('tham_chieu_gia_tri') or []) + [k for x in F['sub'] for k in _llm_value_refs(x)]))
    gv = ctx.st.get('gia_tri_truoc') or {}
    if not keys or not gv:
        return F
    for x in F['sub']:
        for k in keys:
            if k in ('mua', 'nam') and gv.get(k):
                x['constraints'] = {**(x.get('constraints') or {}), k: gv[k]}
                x['gia_tri_tham_chieu'] = True
        if gv.get('cuoc_thi') and ('cuoc_thi' in keys or 'mua' in keys) and not (x.get('subject') and D['node'].get(x['subject'], {}).get('type') == 'CUOC_THI') \
                and not (x.get('object') and D['node'].get(x['object'], {}).get('type') == 'CUOC_THI'):
            if not x.get('subject') or x.get('relation') in ('cuoc_thi', 'vai_tro_cuoc_thi', 'giai', 'thay', 'hoc_tro'):
                x['subject'], x['object'] = gv['cuoc_thi'], None
                x['relation'] = 'cuoc_thi' if x.get('relation') in (None, 'vai_tro_cuoc_thi', 'ngoai_danh_muc') else x['relation']
    return F


def _llm_value_refs(x):
    v = x.get('tham_chieu_gia_tri')
    items = v if isinstance(v, list) else [v] if v else []
    out = []
    for it in items:
        loai = (it.get('loai') if isinstance(it, dict) else it) or ''
        loai = _strip(str(loai)).lower().replace(' ', '_')
        loai = {'mua': 'mua', 'nam': 'nam', 'cuoc_thi': 'cuoc_thi', 'chuong_trinh': 'cuoc_thi'}.get(loai)
        if loai:
            out.append(loai)
    return out


def _singular_ref(ctx):
    f = _qf().pronoun_features(ctx.text)
    return bool(f) and not f.get('tap')


def _prev_frames(st):
    return [y for y in st.get('nlu_truoc') or [] if y.get('subject')]


REL_GROUP = ('relation', 'catalog', 'an_so', 'phep', 'loai_dap_an', 'relation_con', 'hop_khoa', 'hop_ben', 'constraints')
EMPTY_REL = (None, 'ngoai_danh_muc')
MISSING_REL = (None,)


def required_slots(x):
    from app.core import focus_stack as FST
    table = (FST.cfg().get('ke_thua') or {}).get('o_bat_buoc') or {}
    req = list(table.get((x or {}).get('type') or 'other', table.get('other', ['subject', 'relation'])))
    if len((x or {}).get('thanh_vien') or []) >= 2 or len((x or {}).get('neo') or []) >= 2:
        req = [s for s in req if s not in ('subject', 'object')]
    return req


# câu SỬA thực thể của lượt trước («không phải ban nhạc, ý mình là Queen Latifah», «nhầm rồi, mà là …»): giữ quan hệ / loại câu lượt
# trước, chỉ đổi thực thể – như từ nối của câu hỏi tiếp (cùng bảng với program.planner.RE_WORD_FIX)
RE_CORRECTION = re.compile(r'(?i)(?<!\w)(?:à nhầm|nhầm rồi|ý (?:mình|tôi|em|tớ) là|không phải\b.{0,30}\b(?:mà là|ý là)|ý là)(?!\w)')   # «X không phải là Y à?» là câu hỏi, không phải câu sửa


def has_connective(text):
    from app.core import focus_stack as FST
    if DOM_INTL() and RE_CORRECTION.search(text or ''):
        return True
    words = (FST.cfg().get('ke_thua') or {}).get('tu_noi') or []
    t = DLG.canon(text or '')
    if not DLG.has_accents(t):
        words, t = [DLG.strip_accents(w) for w in words], DLG.strip_accents(t)
    return any(re.search('(?<!\\w)' + re.escape(w) + '(?!\\w)', t) for w in words)


def missing_slots(x, p, text, wh=None):
    if not x:
        return []
    conn = has_connective(text)
    miss = [s for s in required_slots(x) if (x.get(s) in MISSING_REL if s == 'relation' else not x.get(s))]
    if DOM_INTL() and RE_CORRECTION.search(text or '') and 'relation' not in miss and x.get('relation') in EMPTY_REL + ('gioi_thieu',):
        miss.append('relation')   # câu sửa không tự nêu quan hệ: lấy quan hệ lượt trước
    if 'relation' in miss and wh and not conn:
        miss.remove('relation')
    if x.get('thieu_tham_chieu') or x.get('dai_tu_hoi'):
        miss = [s for s in miss if s not in ('subject', 'object')]
    if 'relation' not in miss and x.get('relation') == 'gioi_thieu' and p.get('relation') not in EMPTY_REL + ('gioi_thieu',) and conn:
        miss.append('relation')
    return miss


def relation_evidenced(x, text):
    from app.core import focus_stack as FST
    from app.nlu import relation_catalog as CAT
    rel = x.get('relation')
    if rel in EMPTY_REL + ('gioi_thieu',):
        return False
    scores = PROVIDERS['key_scores'](x.get('cau') or text, [])
    own = scores.get(CAT.base_key(rel) or rel, scores.get(rel, -1))
    return round(own - scores.get('gioi_thieu', -1), 6) >= round(FST.cfg()['quan_he']['nguong_noi_troi'], 6)


def fill_missing(x, p, slots, turn, named=()):
    out = dict(x)
    got = []
    if 'relation' in slots:
        for k in REL_GROUP:
            if p.get(k) not in (None, {}, []) and out.get(k) in (None, {}, [], 'ngoai_danh_muc', 'gioi_thieu'):
                out[k] = p[k]
                got.append(k)
        out.setdefault('constraints', {})
        out.setdefault('relation', None)
        if out.get('type') in ('intro', 'other') and p.get('type') not in (None, 'intro'):
            out['type'], out['dang'] = p['type'], p.get('dang')
            got.append('type')
    pair_ = p.get('type') in ('yes_no', 'quan_he') and p.get('subject') and p.get('object')
    if 'relation' in slots and ('object' in required_slots(out) or pair_) and not out.get('object') and p.get('subject') and p.get('object') and out.get('subject') not in (p['subject'], p['object']):
        typ = lambda i: D['node'].get(i, {}).get('type')
        out['object'] = p['object'] if typ(out.get('subject')) == typ(p['subject']) else p['subject']
        got.append('object')
        if pair_ and out.get('type') != p['type']:
            out['type'], out['dang'] = p['type'], p.get('dang')
            got.append('type')
    for s in ('subject', 'object'):
        if s in slots and not out.get(s):
            cand = next((i for i in named if i not in (out.get('subject'), out.get('object'))), None) if s == 'subject' else None
            out[s] = cand or p.get(s)
            if out[s]:
                got.append(s)
    if out.get('subject') and out.get('subject') == out.get('object'):
        out['object'] = None
    out['ke_thua'], out['tham_chieu'] = True, True
    out['ke_thua_o'] = got
    out['ke_thua_luot'] = turn - 1 if turn else None
    return out


@rule('4.5a', 'tham_chieu')
def connective_override(F, ctx):
    before = _prev_frames(ctx.st)
    if not before or len(F['sub']) != 1:
        return F
    x, p = F['sub'][0], before[-1]
    if DOM_INTL() and x.get('relation') and x.get('relation') == p.get('relation') and x.get('subject') == p.get('subject') and not x.get('object') \
            and x.get('an_so') != p.get('an_so') and has_connective(ctx.text) and not ctx.feats.get('ten') and not relation_evidenced(x, ctx.text):
        # câu nối không nêu tên, không có cách nói của quan hệ («Còn ai khác nữa không?»): cùng quan hệ, cùng chủ thể thì chiều (vế hỏi) là
        # chiều của lượt trước – mô hình đoán lại chiều khi câu không có chữ nào chỉ chiều
        F['sub'] = [{**x, **{k: p.get(k) for k in REL_GROUP if k in p}, 'ke_thua': True}]
        RT.hit('4.5a', 'an_so', 0, note=f"{x.get('an_so')}->{p.get('an_so')}")
        return F
    if p.get('relation') in EMPTY_REL + ('gioi_thieu',) or x.get('relation') in EMPTY_REL + ('gioi_thieu', p.get('relation')):
        return F
    evid_ = relation_evidenced(x, ctx.text)
    if evid_ and DOM_INTL():
        # điểm vector có thể «nổi trội» cho câu nối ngắn («Còn ai khác nữa không?»): ở đồ thị quốc tế còn đòi bằng chứng chữ – cách nói
        # (LEX) hoặc danh từ vai của chính khoá đó có trong câu; khoá không có mẫu cách nói thì giữ như cũ
        evid_ = _lex_fits_family(x.get('relation'), ctx.text) is not False or _role_words_fit(x.get('relation'), ctx.text)
    if DOM_INTL() and not evid_ and x.get('relation') == 'hop_tac' and collab_clause(x.get('cau') or ctx.text):
        # đợt L: «Thế còn MJ có hát cùng Justin Bieber không ?» – câu nối nhưng TỰ NÊU quan hệ mới bằng động từ hợp tác (bằng chứng chữ
        # của N.8; hop_tac là khoá nội bộ nên không có mẫu LEX / điểm vector nổi trội) → giữ quan hệ của câu, không kế thừa thuộc tính
        # lượt trước (trước đây sinh thêm dòng «Ngày sinh của Michael Jackson: …»)
        RT.hit('4.5a', 'relation', 0, note='giu_hop_tac_N8')
        evid_ = True
    if not has_connective(ctx.text) or evid_:
        return F
    out = {k: v for k, v in x.items() if k not in REL_GROUP}
    out.update({'relation': None, 'constraints': {}, 'relation_llm': x.get('relation')})
    named_ = {i for _, ids in ctx.spans for i in (ids or [])[:1]}
    from app import domain as DOM_
    if DOM_.INTL and x.get('type') in ('quan_he', 'yes_no', 'compare') and len(named_) <= 1 and not x.get('thanh_vien'):
        # câu tiếp lược bớt chỉ nêu MỘT tên («Rihanna thì sao?»): loại câu cặp của LLM không có căn cứ (không có vế thứ hai trong câu) →
        # để luật 4.5 kế thừa cả loại câu lẫn quan hệ của lượt trước, thay vì ghép tên mới với chủ thể cũ thành câu hỏi cặp
        out.update({'type': 'other', 'object': None})
    F['sub'] = [out]
    RT.hit('4.5a', 'relation', 0, note=str(x.get('relation')))
    return F


@rule('4.5', 'tham_chieu')
def inherit_frame(F, ctx):
    sub, before = F['sub'], _prev_frames(ctx.st)
    if DOM_INTL() and before and len(sub) > 1 and not ctx.feats['ten']:
        # câu nhiều vế tỉnh lược («Ai lớn tuổi hơn, và người lớn tuổi hơn đó …»): vế so sánh thiếu cặp → kế thừa đủ cặp neo lượt trước
        typ_ = lambda i: (D['node'].get(i) or {}).get('type')
        pair_ = list(dict.fromkeys(i for y in before for i in ([y.get('subject'), y.get('object')] + list(y.get('thanh_vien') or [])) if i and typ_(i) in ('NGUOI', 'NHOM_NHAC')))
        out_ = []
        for k_, x in enumerate(sub):
            cmp_ = (x.get('phep') in ('so_sanh_gia_tri', 'so_sanh_tap') or bool(_qf()._RE_COMPARE().search(x.get('cau') or ''))) and x.get('tu_y_truoc') is None
            if cmp_ and 2 <= len(pair_) <= 4 and len(x.get('thanh_vien') or []) < 2 and not (x.get('subject') and x.get('object')) \
                    and all(i in pair_ for i in (x.get('subject'), x.get('object')) if i):
                x = {**x, 'subject': pair_[0], 'object': pair_[1], 'thanh_vien': pair_ if len(pair_) > 2 else [], 'ke_thua': True, 'tham_chieu': True,
                     'phep': x.get('phep') if x.get('phep') in ('so_sanh_gia_tri', 'so_sanh_tap') else 'so_sanh_gia_tri',
                     'ke_thua_o': ['subject', 'object'], 'ke_thua_luot': (ctx.st.get('luot_so') or 1) - 1}
                RT.hit('4.5', 'ke_thua', k_, note='cap_so_sanh_nhieu_ve')
            out_.append(x)
        F['sub'] = out_
        return F
    if not before or len(sub) > 1:
        return F
    p = before[-1]
    if not sub:
        if not has_connective(ctx.text):
            return F
        new_ = [i for i in ctx.feats['ten'] if i not in (p.get('subject'), p.get('object'))]
        sub = [{'cau': ctx.text, 'type': 'other', 'subject': new_[0] if new_ else None, 'object': None, 'relation': None, 'constraints': {}, 'thanh_vien': [], 'hanh_vi': 'hoi',
                **({'mo_ho': [], 'dang': 'liet_ke'} if DOM_INTL() else {})}]
        RT.hit('4.5', 'khung', 0, note='dung_tu_luot_truoc')
    x = sub[0]
    cmp_ = x.get('phep') in ('so_sanh_gia_tri', 'so_sanh_tap') or (not ctx.feats['ten'] and bool(_qf()._RE_COMPARE().search(ctx.text)))
    if DOM_INTL() and cmp_ and len(x.get('thanh_vien') or []) < 2 and not (x.get('subject') and x.get('object')):
        # Câu so sánh tiếp không nêu tên («Ai lớn tuổi hơn?») sau lượt nói về HAI thực thể («Eminem và Dr. Dre có quan hệ gì?»): so sánh
        # cần cả hai vế, bảng ô bắt buộc theo loại câu (value → chỉ subject) chỉ kế thừa một neo. Lấy đủ cặp / tập neo của lượt trước;
        # câu nêu tên mới ngoài cặp đó thì không đoán.
        typ_ = lambda i: (D['node'].get(i) or {}).get('type')
        pair_ = list(dict.fromkeys(i for y in before for i in ([y.get('subject'), y.get('object')] + list(y.get('thanh_vien') or [])) if i and typ_(i) in ('NGUOI', 'NHOM_NHAC')))
        named_ = [i for i in ctx.feats['ten'] if typ_(i) in ('NGUOI', 'NHOM_NHAC')]
        if 2 <= len(pair_) <= 4 and all(i in pair_ for i in named_) and all(i in pair_ for i in (x.get('subject'), x.get('object')) if i):
            F['sub'] = [{**x, 'subject': pair_[0], 'object': pair_[1], 'thanh_vien': pair_ if len(pair_) > 2 else [], 'ke_thua': True, 'tham_chieu': True,
                         'phep': x.get('phep') if x.get('phep') in ('so_sanh_gia_tri', 'so_sanh_tap') else 'so_sanh_gia_tri',
                         'ke_thua_o': ['subject', 'object'], 'ke_thua_luot': (ctx.st.get('luot_so') or 1) - 1, 'hanh_vi': x.get('hanh_vi')}]
            RT.hit('4.5', 'ke_thua', 0, note='cap_so_sanh')
            return F
    miss = missing_slots(x, p, ctx.text, ctx.feats.get('wh'))
    if not miss:
        return F
    if p.get('relation') in EMPTY_REL + ('gioi_thieu',) and p.get('type') != 'quan_he' and 'relation' in miss:
        return F
    new_named = [i for i in ctx.feats['ten'] if i not in (p.get('subject'), p.get('object'))]
    out = fill_missing(x, p, miss, ctx.st.get('luot_so'), new_named)
    RT.hit('4.6' if (x.get('chi_so_danh_sach') or ctx.feats.get('thu_tu')) else '4.5', 'ke_thua', 0, note=','.join(miss))
    F['sub'] = [{**out, 'hanh_vi': x.get('hanh_vi')}]
    return F


@rule('5.1', 'tham_chieu')
def evidence_property(F, ctx):
    """Câu hỏi tiếp về MỘT CHI TIẾT của quan hệ vừa trả lời (bài / năm / mùa / album / chương trình / vai / hạng…), không nêu thực thể mới:
    khung kế thừa hai neo + khoá của lượt trước, ô chưa biết là chi tiết đó. Chi tiết lấy từ loại đáp án của bảng từ hỏi đóng (WH_TABLE)
    đối chiếu khai báo chi_tiet của khoá trong danh mục."""
    QF = _qf()
    from app.nlu import relation_catalog as CAT
    from app.nlu import wh_words as WH
    w = ctx.feats.get('wh') or {}
    prev = [p for p in ctx.st.get('chi_tiet_truoc') or [] if p.get('khoa')]
    if not w or not prev or ctx.feats['ten'] or len(F['sub']) > 1 or _singular_ref(ctx) or ctx.feats.get('thu_tu'):
        return F
    if DOM_INTL() and any(k in DLG.TT_YN and re.search(r'(?i)(?<!\w)(?:' + DLG.TT_YN[k][2] + r')(?!\w)', ctx.text or '') for k in QF.ATTR_ASK):
        # «… sinh năm nào / quê ở đâu»: hỏi THUỘC TÍNH hồ sơ của người, không phải chi tiết (năm) của quan hệ lượt trước
        return F
    x = F['sub'][0] if F['sub'] else {}
    if x.get('phep') == 'chi_tiet':
        return F
    hit = [(k, CAT.chi_tiet_hoi(k, w['loai_dap_an'])) for k in dict.fromkeys(p['khoa'] for p in prev)]
    hit = [(k, t) for k, t in hit if t]
    if len(hit) > 1:
        have = [(k, t) for k, t in hit if any(p['khoa'] == k and p['ct'].get(t) for p in prev)]
        hit = have or hit
    if len(hit) > 1:
        last = {CAT.base_key(y.get('relation')) for y in ctx.st.get('nlu_truoc') or []}
        hit = [(k, t) for k, t in hit if k in last] or hit
    if len(hit) != 1:
        return F
    key, ten = hit[0]
    pairs = [p for p in prev if p['khoa'] == key]
    if len(pairs) == 1:
        s_, o_ = pairs[0]['a'], pairs[0]['b']
        if x.get('subject') == o_:
            s_, o_ = o_, s_
    else:
        common = set.intersection(*[{p['a'], p['b']} for p in pairs])
        if len(common) != 1:
            return F
        s_, o_ = next(iter(common)), None
    ends = {i for p in pairs for i in (p['a'], p['b'])}
    if (x.get('subject') and x['subject'] not in ends) or (x.get('object') and x['object'] not in ends):
        return F
    if o_ is None and x.get('object') and x.get('subject') == s_:
        o_ = x['object']
    typ = next(iter(WH.OP_TYPES.get(w.get('phep')) or ('value',))) if o_ else 'list'
    F['sub'] = [{**x, 'cau': x.get('cau') or ctx.text, 'subject': s_, 'object': o_, 'relation': key, 'type': typ, 'dang': QF.TYPE_FORM.get(typ, x.get('dang')),
                 'phep': 'chi_tiet', 'thuoc_tinh': ten, 'constraints': {}, 'ke_thua': True, 'tham_chieu': True, 'hanh_vi': x.get('hanh_vi') or 'hoi'}]
    RT.hit('5.1', 'thuoc_tinh', 0, note=f'{key}:{ten}')
    return F


@rule('4.4', 'tham_chieu')
def pair_frame(F, ctx):
    QF = _qf()
    sub = F['sub']
    asks_work = (ctx.feats.get('wh') or {}).get('loai_dap_an') == 'BAI_HAT' or any((x.get('loai_dap_an') or '') == 'BAI_HAT' for x in sub)
    if len(sub) != 1 or not asks_work:
        return F
    x = sub[0]
    if x['type'] not in ('list', 'other', 'value', 'yes_no') or x.get('phep') in ('canh_giua', 'chi_tiet'):
        return F
    ids_ = ctx.feats['nguoi']
    pair = None
    if x.get('subject') and _person(x['subject']) and not (x.get('object') and _person(x['object'])):
        others = [i for i in ids_ if i != x['subject']]
        if len(others) == 1:
            pair = (x['subject'], others[0])
    if not pair and not [i for i in ids_ if i != x.get('subject')] and not _singular_ref(ctx):
        before = _prev_frames(ctx.st)
        p = before[-1] if before else {}
        if p.get('subject') and p.get('object') and _person(p['subject']) and _person(p['object']) \
                and (not x.get('subject') or x['subject'] in (p['subject'], p['object'])):
            pair = (p['subject'], p['object'])
    if not pair:
        return F
    F['sub'] = [{**x, 'subject': pair[0], 'object': pair[1], 'relation': 'tac_pham', 'type': 'list', 'dang': QF.TYPE_FORM['list'], 'phep': 'canh_giua',
                 'thanh_vien': [], 'constraints': {'loai_dich': 'BAI_HAT'}, 'an_so': None, 'ke_thua': True, 'tham_chieu': True}]
    return F


def _compare_frame(sub, ctx):
    QF = _qf()
    ids_ = ctx.feats['nguoi'][:4]
    if len(ids_) < 2:
        return None
    rel = next((x.get('tieu_chi') for x in sub if x.get('tieu_chi') in QF.vocabulary()), None) or ctx.feats.get('tieu_chi') \
        or next((x['relation'] for x in sub if x.get('relation') not in (None, 'gioi_thieu', 'ngoai_danh_muc')), None)
    base = dict(sub[0]) if sub else {'cau': ctx.text, 'hanh_vi': 'hoi', 'constraints': {}}
    return [{**base, 'cau': ctx.text, 'subject': ids_[0], 'object': ids_[1], 'thanh_vien': ids_, 'relation': rel or 'ngoai_danh_muc', 'relation_goc': rel,
             'type': 'compare', 'dang': QF.TYPE_FORM.get('compare', base.get('dang')), 'phep': 'so_sanh_gia_tri', 'mo_ho': [], 'an_so': None}]


@rule('4.3', 'dac_trung')
def compare_check(F, ctx):
    sub = F['sub']
    llm_cmp = [x for x in sub if x.get('phep') == 'so_sanh_gia_tri']
    if llm_cmp:
        tc = ctx.feats.get('tieu_chi')
        for x in llm_cmp:
            if (not x.get('relation') or x.get('relation') == 'ngoai_danh_muc') and tc:
                x['relation'] = x['relation_goc'] = tc
        bad = [i for i, x in enumerate(sub) if x.get('phep') == 'so_sanh_gia_tri' and tc and x.get('relation') != tc]
        if bad:
            def fix_tc(F_, bad=bad, tc=tc):
                for i in bad:
                    if i < len(F_['sub']):
                        F_['sub'][i] = {**F_['sub'][i], 'relation': tc, 'relation_goc': tc}
                return F_
            ctx.conflicts.append({'ma': '4.3', 'o': 'relation', 'y': bad[0], 'nguon': 'dac_trung', 'goi_y': f'câu so sánh theo {tc}: tieu_chi / relation = {tc}', 'sua': fix_tc})
        return F
    if not ctx.feats.get('so_sanh'):
        return F
    tap = [i for i, x in enumerate(sub) if x.get('phep') == 'so_sanh_tap']
    if tap:
        def fix_tap(F_, tap=tap):
            for i in tap:
                if i < len(F_['sub']):
                    F_['sub'][i] = {**F_['sub'][i], 'phep': 'so_sanh_gia_tri'}
            return F_
        ctx.conflicts.append({'ma': '4.3', 'o': 'phep', 'y': tap[0], 'nguon': 'dac_trung', 'goi_y': 'câu hỏi AI / BÊN NÀO hơn: phep so_sanh_gia_tri, không phải so_sanh_tap', 'sua': fix_tap})
        return F
    if any(x['type'] in ('yes_no', 'quan_he') for x in sub):
        return F
    c = {'ma': '4.3', 'o': 'phep', 'nguon': 'dac_trung', 'goi_y': 'câu so sánh giữa ' + ', '.join(DLG.orig(D['node'][i]['name']) for i in ctx.feats['nguoi'][:4])
         + ': dùng MỘT câu con phep so_sanh_gia_tri, neo = các id đó, tieu_chi = thuộc tính / quan hệ được so', 'sua': lambda F_: {**F_, 'sub': _compare_frame(F_['sub'], ctx) or F_['sub']}}
    ctx.conflicts.append(c)
    return F


@rule('2.10', 'dac_trung')
def small_talk_check(F, ctx):
    hv = F['act'].get('hanh_vi')
    if ctx.feats.get('huong_tro_ly') and not F['sub'] and hv == 'ngoai_pham_vi':
        ctx.conflicts.append({'ma': '2.10', 'o': 'hanh_vi', 'nguon': 'dac_trung', 'goi_y': 'câu nói với trợ lý (hỏi thăm / xã giao), không hỏi kiến thức -> hanh_vi xa_giao',
                              'sua': lambda F_: {**F_, 'act': {**F_['act'], 'hanh_vi': 'xa_giao', 'chao': True, 'ngoai_pham_vi': False}}})
    return F


@rule('5.4', 'dac_trung')
def filter_check(F, ctx):
    cf_ = ctx.feats.get('loc') or {}
    if not cf_ or F['sub'] or F['act'].get('hanh_vi') != 'ngoai_pham_vi':
        return F
    if not _values_linked(cf_):
        return F
    frame = {'cau': ctx.text, 'subject': None, 'object': None, 'relation': None, 'type': 'loc', 'dang': 'liet_ke', 'constraints': dict(cf_), 'mo_ho': [], 'thuc_the_neu': [],
             'tham_chieu': False, 'thanh_vien': [], 'relation_con': None, 'cum_hoi': None, 'relation_goc': None, 'hanh_vi': 'hoi', 'an_so': None, 'phep': 'liet_ke', 'xac_dinh': {}}
    ctx.conflicts.append({'ma': '5.4', 'o': 'hanh_vi', 'nguon': 'gia_tri_trich', 'goi_y': 'câu có điều kiện lọc nghệ sĩ (' + ', '.join(f'{k}={v}' for k, v in cf_.items()) + ') -> type loc, không phải ngoài phạm vi',
                          'sua': lambda F_: {**F_, 'act': {**F_['act'], 'hanh_vi': 'hoi', 'ngoai_pham_vi': False}, 'sub': [frame]}})
    return F


def _values_linked(cf_):
    from app.nlu import constraint_matcher as CM
    from app.core import pipeline as PL
    for k, v in cf_.items():
        if k in ('nam_sinh', 'nam_mat') or k.startswith('nam_'):
            return True
        if k in ('ten_chua', 'ho'):
            return True
        if k == 'que' and (_strip(DLG.canon(str(v))) in PL.known_places() or CM.place_parts(str(v))):
            return True
        if k in ('nghe', 'dong_nhac', 'cong_ty') and CM.link_value(str(v), ('nghe', 'dong_nhac')):
            return True
    return False


@rule('WH', 'dac_trung')
def wh_check(F, ctx):
    from app.nlu import wh_words as WH
    for i, x in enumerate(F['sub']):
        clause = x.get('cau') or ctx.q
        own = [sp for sp, _ in ctx.spans if sp.lower() in clause.lower()]
        claim = {'phan_bac': 'phu_dinh', 'xac_nhan_so_sanh': 'so_sanh'}.get((WH.wh_of(clause) or {}).get('phep'))
        if claim and x.get('khang_dinh') != claim:
            F['sub'][i] = x = {**x, 'khang_dinh': claim}
            RT.hit('E.1', 'khang_dinh', i, note=claim)
        if (WH.wh_of(clause) or {}).get('phep') in ('co_khong', 'phan_bac') and x.get('type') == 'quan_he' and x.get('relation') in DLG.MEANING and x.get('subject') and x.get('object'):
            F['sub'][i] = x = {**x, 'type': 'yes_no', 'dang': _qf().TYPE_FORM.get('yes_no', x.get('dang'))}
            RT.hit('E.4', 'type', i, note='co_khong')
        for c in WH.conflicts(x, clause, own):
            w = WH.wh_of(clause, own) or {}
            ok = WH.OP_TYPES.get(w.get('phep')) or ()
            fix_t = next(iter(ok), None) if x.get('type') not in ok else None

            def fix(F_, i=i, fix_t=fix_t):
                if fix_t and i < len(F_['sub']):
                    F_['sub'][i] = {**F_['sub'][i], 'type': fix_t, 'dang': _qf().TYPE_FORM.get(fix_t, F_['sub'][i].get('dang'))}
                return F_
            ctx.conflicts.append({'ma': 'WH', 'o': 'type', 'y': i, 'nguon': 'dac_trung', 'goi_y': f'ý «{clause[:60]}»: {c}', 'sua': fix})
    return F


def check(sub, act, ctx, stages=('tham_chieu', 'loai_vai', 'dac_trung')):
    F = {'act': dict(act), 'sub': [dict(x) for x in sub]}
    for s in stages:
        F = run(s, F, ctx)
    return F


def resolve(F, ctx):
    for c in ctx.conflicts:
        if PRIORITY.get(c.get('nguon'), 0) > PRIORITY['llm'] and c.get('sua'):
            before = copy.deepcopy(F)
            F = c['sua'](copy.deepcopy(F))
            for slot, y in _diff(before, F):
                RT.hit(c['ma'], slot, y, note='uu_tien:' + c['nguon'])
            ctx.notes.append({'luat': c['ma'], 'o': c.get('o'), 'thang': c['nguon'], 'thua': 'llm'})
    return F


def hints(ctx):
    return list(dict.fromkeys(c['goi_y'] for c in ctx.conflicts if c.get('goi_y')))
