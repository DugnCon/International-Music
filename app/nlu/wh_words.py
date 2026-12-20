import re

from app.core import dialogue as DLG
from app.nlu import type_nouns as TN

WH_TABLE = [
    (r'(?<!\w)(?:đã|từng)\s(?:(?!(?<!\w)(?:nào|gì|ai)(?!\w)).)*\schưa\s*[?.!]*\s*$|bao\s+giờ\s+chưa', 'DUNG_SAI', 'co_khong'),
    (r'(?<!\w)(?:có|đã|từng|được)\s(?:(?!(?:ở|quê|tại|từ|nơi|chỗ|về|đi|đến|ra)\s+đâu).)*\sđâu\s*[?.!]*\s*$', 'DUNG_SAI', 'phan_bac'),
    (r'là\s+(?:gì|ai)\s+của|có\s+quan\s+hệ\s+(?:gì|thế\s+nào|ra\s+sao|như\s+thế\s+nào)|quan\s+hệ\s+(?:gì|thế\s+nào|ra\s+sao|như\s+thế\s+nào)', 'QUAN_HE', 'quan_he'),
    (r'là\s+ai\s*[?.!]*\s*$', 'GIOI_THIEU', 'gioi_thieu'),
    (r'(?:' + TN.pat('BAI_HAT') + r'|sáng\s+tác)\s+(?:nào|gì)', 'BAI_HAT', 'liet_ke'),
    (TN.pat('ALBUM') + r'\s+(?:nào|gì)', 'ALBUM', 'liet_ke'),
    (TN.pat('CUOC_THI') + r'\s+(?:nào|gì)', 'CUOC_THI', 'liet_ke'),
    (TN.pat('GIAI_THUONG') + r'\s+(?:nào|gì)', 'GIAI_THUONG', 'liet_ke'),
    (TN.pat('CONG_TY') + r'\s+(?:nào|gì)', 'CONG_TY', 'liet_ke'),
    (TN.pat('NHOM_NHAC') + r'\s+nào', 'NHOM_NHAC', 'liet_ke'),
    (TN.pat('DONG_NHAC') + r'\s+(?:nào|gì)', 'DONG_NHAC', 'liet_ke'),
    (r'mùa\s+(?:nào|mấy|thứ\s+mấy|bao\s+nhiêu)', 'MUA', 'gia_tri'),
    (r'(?:thứ\s+hạng|hạng|đứng\s+thứ)\s+(?:mấy|nào|gì|bao\s+nhiêu)', 'THU_HANG', 'gia_tri'),
    (r'(?:vai\s+trò|vai|tư\s+cách)\s+(?:gì|nào)', 'VAI_TRO', 'gia_tri'),
    (r'bao\s+nhiêu|(?<!\w)mấy(?!\w)', 'SO', 'dem'),
    (r'năm\s+nào|năm\s+bao\s+nhiêu|khi\s+nào|lúc\s+nào|(?<!có\s)bao\s+giờ', 'NAM', 'gia_tri'),
    (r'ở\s+đâu|nơi\s+nào|chỗ\s+nào|tỉnh\s+nào|quê\s+đâu|(?<!\w)đâu\s*[?.!]*\s*$', 'NOI', 'gia_tri'),
    (r'những\s+ai|(?<!\w)ai(?!\w)|người\s+nào|' + TN.pat('NGUOI') + r'\s+nào', 'NGUOI', 'liet_ke'),
    (r'^\s*(?:hãy\s+)?(?:liệt\s+kê|kể\s+tên|kể)\b.*?(?:các|những|vài|mấy)\s+' + TN.pat('BAI_HAT'), 'BAI_HAT', 'liet_ke'),
    (r'^\s*(?:hãy\s+)?(?:liệt\s+kê|kể\s+tên|kể)\b.*?(?:các|những|vài|mấy)\s+(?:ca\s+sĩ|nhạc\s+sĩ|nghệ\s+sĩ|người|rapper)', 'NGUOI', 'liet_ke'),
    (r'(?<!\w)có\s.*\s(?:không|chưa)\s*[?.!]*\s*$|phải\s+không|đúng\s+không|hay\s+không|(?<!\w)(?:à|hả|chứ|nhỉ)\s*[?.!]*\s*$', 'DUNG_SAI', 'co_khong'),
    (r'(?<!\w)hơn\s+[^\W\d_].*$', 'DUNG_SAI', 'xac_nhan_so_sanh'),
]
_RE = [(re.compile(r'(?i)(?<!\w)(?:' + p + r')(?!\w)'), t, op) for p, t, op in WH_TABLE]
_RE_KD = [(re.compile(r'(?i)(?<!\w)(?:' + DLG.strip_accents(p) + r')(?!\w)'), t, op) for p, t, op in WH_TABLE]
RE_RANK = re.compile(r'(?i)(?<!\w)nhất(?!\w)')
OP_TYPES = {'liet_ke': ('list', 'value', 'other', 'loc', 'compare', 'quan_he'), 'gia_tri': ('value', 'list', 'other', 'intro'), 'dem': ('count',),
            'co_khong': ('yes_no', 'quan_he'), 'quan_he': ('quan_he', 'yes_no'), 'gioi_thieu': ('intro', 'other', 'value'), 'xep_hang': ('value', 'list', 'compare'),
            'phan_bac': ('yes_no',), 'xac_nhan_so_sanh': ('value', 'yes_no', 'compare')}
ANSWER_TYPES = {'DONG_NHAC': {'DONG_NHAC'}, 'NGUOI': {'NGUOI', 'NHOM_NHAC'}, 'NHOM_NHAC': {'NHOM_NHAC', 'NGUOI'}, 'BAI_HAT': {'BAI_HAT', 'ALBUM', 'TIET_MUC'}, 'ALBUM': {'ALBUM', 'BAI_HAT'},
                'CUOC_THI': {'CUOC_THI'}, 'GIAI_THUONG': {'GIAI_THUONG', 'CUOC_THI'}, 'CONG_TY': {'CONG_TY'}}
RE_ALL = re.compile(r'(?i)(?<!\w)(?:cả|chung|cùng)(?!\w)')
RE_EACH = re.compile(r'(?i)(?<!\w)(?:mỗi\s+người|từng\s+người|mỗi\s+bạn|mỗi\s+nghệ\s+sĩ|từng\s+nghệ\s+sĩ|lần\s+lượt|riêng\s+từng)(?!\w)')
RE_PASSIVE = re.compile(r'(?i)(?<!\w)(?:được|bởi|do)(?!\w)')


def wh_of(clause, names=()):
    text = clause or ''
    for n in sorted(names, key=len, reverse=True):
        text = re.sub(r'(?i)' + re.escape(n), ' ', text)
    table = _RE if DLG.has_accents(text) else _RE_KD
    if table is _RE_KD:
        from app.nlu import rule_trace as RT
        RT.hit('1.2', note='khong_dau')
    hits = [(rx.search(text), typ, op) for rx, typ, op in table]
    hits = [(m, typ, op) for m, typ, op in hits if m]
    for k, (m, typ, op) in enumerate(hits):
        wider = [h for h in hits if h[0].start() <= m.start() and h[0].end() >= m.end() and (h[0].end() - h[0].start()) > (m.end() - m.start())]
        if wider:
            from app.nlu import rule_trace as RT
            RT.hit('1.2', note='rong')
            hits[k] = max(wider, key=lambda h: h[0].end() - h[0].start())
    for m, typ, op in hits[:1]:
        if m:
            return {'tu': m.group(0).strip(), 'loai_dap_an': typ, 'phep': 'xep_hang' if RE_RANK.search(text) and op == 'liet_ke' else op, 'vi_tri': m.start()}
    if RE_RANK.search(text):
        return {'tu': 'nhất', 'loai_dap_an': 'THUC_THE', 'phep': 'xep_hang', 'vi_tri': RE_RANK.search(text).start()}
    return None


def set_mode(clause):
    if RE_EACH.search(clause or ''):
        return 'tung_neo'
    if RE_ALL.search(clause or ''):
        return 'giao'
    return 'giao_roi_tung_neo'


def _mask(clause, spans):
    low = (clause or '').lower()
    for sp in sorted(spans, key=len, reverse=True):
        k = low.find(sp.lower())
        while sp and k >= 0:
            low = low[:k] + '#' * len(sp) + low[k + len(sp):]
            k = low.find(sp.lower())
    return low








def unknown_types(relation):
    out = set()
    src, dst = DLG.D.get('edge_src_types') or {}, DLG.D.get('edge_dst_types') or {}
    for t, d in (DLG.MEANING.get(relation) or ('', []))[1]:
        if d in ('>', '~'):
            out |= dst.get(t, set())
        if d in ('<', '~'):
            out |= src.get(t, set())
    return out


def feature_lines(q, names=()):
    out = []
    for part in [p.strip() for p in re.split(r'[?]+', q or '') if p.strip()]:
        w = wh_of(part, names)
        if w:
            out.append(f'«{part[:60]}»: từ hỏi «{w["tu"]}» -> loai_dap_an {w["loai_dap_an"]}, phep {w["phep"]}')
    return out


def conflicts(sub, clause, names=()):
    w = wh_of(clause, names)
    if not w:
        return []
    out = []
    t = sub.get('type')
    if t and w['phep'] in OP_TYPES and t not in OP_TYPES[w['phep']]:
        out.append(f'từ hỏi «{w["tu"]}» -> phep {w["phep"]}, không phải type {t}')
    rel = sub.get('relation')
    want = ANSWER_TYPES.get(w['loai_dap_an'])
    have = unknown_types(rel) if rel and w['phep'] in ('liet_ke', 'xep_hang') else set()
    if want and have and not (want & have):
        out.append(f'từ hỏi «{w["tu"]}» hỏi {w["loai_dap_an"]} nhưng quan hệ {rel} trả về {"/".join(sorted(have))}: chọn quan hệ có ẩn số đúng loại')
    lda = (sub.get('loai_dap_an') or '').upper()
    if lda and w['loai_dap_an'] in ANSWER_TYPES and lda not in ANSWER_TYPES[w['loai_dap_an']] and lda not in ('THUC_THE',):
        out.append(f'từ hỏi «{w["tu"]}» -> loai_dap_an {w["loai_dap_an"]}, không phải {lda}')
    return out


def normalize_answer_type(v):
    v = (v or '').strip().upper()
    return v if re.fullmatch(r'[A-Z_]{2,20}', v) else None


def anchor_names(ids):
    return [DLG.orig(DLG.D['node'][i]['name']) for i in ids if i in DLG.D['node']]
