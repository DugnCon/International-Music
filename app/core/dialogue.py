import contextvars
from app import domain as DOM
import os
from app.nlu import text_normalizer as NORM
from app.core import name_context as NCTX
import pickle
import threading
import json
import math
import re
from app.nlu import type_nouns as DTL
import time
import unicodedata
from pathlib import Path
from app.core import input_guard as GUARD
from app.nlu.relation_meaning import MEANING, VERB, UNIT, WORK, RANK, ASK_RANK, valid_direction, asked_rank, is_group_number
T_FOUND, MARGIN = (0.5, 0.15)
LOG = Path(__file__).resolve().parent.parent.parent / 'logs' / 'hoi_dap.jsonl'
D = {}
TRACE = {}
STATE = {}

def strip_accents(s):
    s = unicodedata.normalize('NFD', (s or '').lower()).replace('đ', 'd')
    return re.sub('[\\u0300-\\u036f]', '', s)
_LAST_SYLLABLE = re.compile('(?<=[bcdđghklmnpqrstvx])([yỳýỷỹỵ])(?!\\w)')
_Y2I = dict(zip('yỳýỷỹỵ', 'iìíỉĩị'))
# Domain switch: ONE source, app.domain.INTL (APP_DOMAIN=intl). It turns on the English-name rules below; with the switch off every
# function behaves exactly as before. No auto-detection from the graph, so prompts / scope text and name rules can never disagree.
from app import domain as _DOM
INTL = _DOM.INTL
# Stage-name spellings: a letter-like symbol between letters stands for that letter (P!nk = Pink, Ke$ha = Kesha, A$AP = ASAP).
_RE_LEET = re.compile(r'(?<=[^\W\d_])([!$@])(?=[^\W\d_])')
_LEET = {'!': 'i', '$': 's', '@': 'a'}
# English function words: never a partial-name token in the English index ("the" would otherwise point at every "The X" band).
EN_FUNCTION = frozenset('the and of a an n at in on for to with'.split())

def canon(s):
    s = GUARD.fix_start(s).lower()
    if INTL:
        s = _RE_LEET.sub(lambda m: _LEET[m.group(1)], s)
    else:
        s = _LAST_SYLLABLE.sub(lambda m: _Y2I[m.group(1)], s)
    s = re.sub('(?<=\\w)[\\-.](?=\\w)', '', s)
    return re.sub('\\s+', ' ', re.sub('[^\\w\\s]', ' ', s)).strip()
orig = lambda t: re.sub('\\s*\\(.*?\\)\\s*$', '', t or '').strip()

def clip(t, n):
    t = str(t or '')
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0].rstrip(' ,;:–-(') + '…'

def _lower_first(v):
    v = str(v or '')
    return v[:1].lower() + v[1:] if v[:2].istitle() or (len(v) > 1 and v[1:2].islower()) else v

def has_accents(s):
    s = (s or '').lower()
    return strip_accents(s) != s
STOP = set(canon('ai gì nào sao đâu bao nhiêu mấy là của và với cho có không chưa đã được bởi những các mọi một hai ba người bài hát\nnhạc sĩ ca sĩ nhóm công ty giải cuộc thi dòng thể loại album tiết mục học trò thầy sáng tác viết trình bày song ca hợp tác thì còn\nthế vậy nhỉ nhé ạ ơi đó này ấy kia nó họ anh chị cô ông bà em bạn mình tôi tớ cả cùng nhau từng đang sẽ rồi hay hoặc nhiều ít\nhơn nhất ra vào lúc khi năm sinh nghề tên gọi giới thiệu về kể biết hỏi muốn xem cho tìm tra').split())

class LRU:

    def __init__(self, n=1000):
        from collections import OrderedDict
        self.n, self.d, self.keyname = (n, OrderedDict(), threading.Lock())
        self.dup = self.slide = 0

    def get(self, k):
        if CACHE_OFF.get() or os.environ.get('EVAL_NO_CACHE') == '1':
            return None
        with self.keyname:
            if k in self.d:
                self.d.move_to_end(k)
                self.dup += 1
                return self.d[k]
            self.slide += 1
        return None

    def put(self, k, v):
        with self.keyname:
            self.d[k] = v
            self.d.move_to_end(k)
            while len(self.d) > self.n:
                self.d.popitem(last=False)
CACHE_OFF = contextvars.ContextVar('CACHE_TAT', default=False)
CACHE_Q = LRU(int(os.environ.get('CACHE_CYPHER', '1000')))

def cached_query(q_raw):

    def q(cy, **kw):
        try:
            k = (cy, json.dumps(kw, sort_keys=True, ensure_ascii=False, default=str))
        except Exception:
            return q_raw(cy, **kw)
        v = CACHE_Q.get(k)
        if v is None:
            v = q_raw(cy, **kw)
            CACHE_Q.put(k, v)
        return [dict(r) for r in v]
    q.orig = q_raw
    return q

RE_VI_ONLY = re.compile('[ăâđêôơưảạằắẳẵặầấẩẫậẻẽẹềếểễệỉĩịỏọồốổỗộờớởỡợủũụừứửữựỳỷỹỵ]', re.I)


def _detect_domain(names):
    """Kept for callers: the domain comes from app.domain only (APP_DOMAIN). A graph whose ids are mostly "en:" while APP_DOMAIN is
    not 'intl' is logged, not switched on silently (the old auto-switch left prompts in VN while name rules went intl)."""
    names = list(names or [])
    if not INTL and names and sum(1 for r in names if str(r.get('id') or '').startswith('en:')) > 0.5 * len(names):
        print('CANH BAO: do thi co id "en:" nhung APP_DOMAIN != intl; chay voi APP_DOMAIN=intl de bat luat ten tieng Anh')
    return INTL


# Đuôi loại hình công ty trong tên hãng đĩa: người dùng gọi tắt («Def Jam», «Big Machine») – bỏ đuôi thành khoá phụ của cùng nút.
RE_LABEL_SUFFIX = re.compile(r'(?i)\s+(?:records|recordings|record label|music group|music|entertainment|label group|group|inc\.?|company|co\.?|ltd\.?)$')


def label_short_names(forms):
    """Tên gọi tắt của hãng đĩa: bỏ đuôi loại hình (Records, Recordings, Entertainment, Music Group …). Chỉ nhận phần còn lại đủ dài
    (≥ 2 từ, hoặc 1 từ ≥ 5 chữ không phải từ chức năng) để «Big Machine Records» → «Big Machine» mà «XL Recordings» không thành «XL»."""
    out = []
    for x in forms:
        y = RE_LABEL_SUFFIX.sub('', (x or '').strip()).strip()   # bỏ MỘT đuôi («Universal Music Group» → «Universal Music», không tới «Universal»)
        k = canon(y)
        if y and k != canon(x or '') and (len(k.split()) >= 2 or (len(k) >= 5 and k not in EN_FUNCTION)):
            out.append(y)
            D.setdefault('_label_short', set()).add(k)
            if ' ' not in k:   # một từ («Columbia», «Republic») dễ trùng từ thường: chỉ là tên hãng khi có dấu hiệu (như khoá bỏ «The»)
                D.setdefault('_weak_the', set()).add(k)
    return out


def en_variants(forms, person=False):
    """Alternate index keys for English names, so the ways people type a name reach the same node:
    symbols inside a name as space or nothing (Jay-Z → "jay z" / "jayz", AC/DC → "acdc", will.i.am → "will i am"),
    "&" / "+" ↔ "and" (Simon & Garfunkel → "simon and garfunkel"), and for artists a leading "The" dropped (The Beatles → "Beatles").
    The "The"-less key is not added when what remains is a single English function word."""
    out = []
    for x in forms:
        if not x:
            continue
        v = {re.sub(r'(?<=\w)[-./](?=\w)', ' ', x), re.sub(r'(?<=\w)[-./](?=\w)', '', x),
             re.sub(r'\s*[&+]\s*', ' and ', x), re.sub(r'\s+and\s+', ' & ', x, flags=re.I)}
        out += [y for y in v if y != x]
        if person:
            # tên viết tắt có dấu chấm / gạch (D.O., B.o.B) bỏ ký hiệu thành một từ ngắn trùng từ thường («do», «bob»): chỉ nhận khi có dấu hiệu tên
            for y in v:
                k = canon(y)
                if y != x and '.' in x and k and ' ' not in k and len(k) <= 4:
                    D.setdefault('_weak_the', set()).add(k)
    if person:
        for x in list(forms) + out:
            m = re.match(r'(?i)the\s+(.+)$', (x or '').strip())
            if m and canon(m.group(1)) and canon(m.group(1)) not in EN_FUNCTION and len(canon(m.group(1))) >= 3:
                out.append(m.group(1))
                if ' ' not in canon(m.group(1)) and len(canon(m.group(1))) < 6:
                    # short "The"-less keys are ordinary words (band, who, game, cure): read as a name only with a cue
                    D.setdefault('_weak_the', set()).add(canon(m.group(1)))
    return out


ALIAS_FILE_INTL = Path(__file__).resolve().parents[1] / 'data' / 'ten_khac_intl.json'


def _intl_aliases(node, full, no, tok, tokk):
    """Đồ thị quốc tế: tên khác của nghệ sĩ làm khoá tên – cùng cơ chế ô hồ sơ ten_khai_sinh / nghe_danh của app nhạc Việt, nguồn là
    data/ten_khac_intl.json (scripts/sinh_ten_khac_intl.py: hộp thông tin other_names / alias / birth_name + tên in đậm câu mở đầu
    của chính bài Wikipedia). Quy tắc chung, không theo từng nghệ sĩ:
      - khoá tên đầy đủ: tên khác ≥ 2 từ, hoặc một từ có ký hiệu bên trong (J.Lo, JAŸ-Z) – như VN, tên một từ trơn (Hova, Live)
        dễ trùng từ thường nên không nhận; khoá đã là tên của nút khác thì không lấy (không giành tên người khác);
      - từ rút gọn của chính tên chính (≥ 3 chữ, là tiền tố một từ của tên chính: «Queen Bey» → «bey» của Beyoncé) thành khoá từng phần
        như một từ của tên, để «bey» gợi cả Beyoncé lẫn Yasiin Bey và bước chọn tên trùng quyết định (rõ thì chọn, sát thì hỏi lại);
      - chữ viết tắt đầu từ của tên 2–4 từ (Michael Jackson → MJ) vào bảng viết_tắt_đầu (name_recognizer.abbreviations, rule 0.2: chỉ
        nhận từ gõ HOA toàn bộ, không phải từ viết tắt thông dụng tiếng Anh / teencode như DJ, TV, MV), giữ những nút
        có độ nổi bật (pr) không kém nút đứng đầu quá TI_NOTABLE lần – chọn rõ / hỏi lại theo luật trùng tên như mọi tên."""
    try:
        data = json.loads(ALIAS_FILE_INTL.read_text(encoding='utf-8'))
    except Exception:
        data = {}
    for i, rec in data.items():
        n = node.get(i)
        if not n or n['type'] not in ('NGUOI', 'NHOM_NHAC'):
            continue
        main_toks = [w for w in canon(orig(n['name'])).split() if len(w) > 1]
        for t in dict.fromkeys(v for f in ('nghe_danh', 'ten_khai_sinh') for v in rec.get(f) or []):
            t = orig(t.strip(' ."\'“”«»'))
            if not t or not (len(t.split()) >= 2 or re.search(r'\w[-.]\w', t)):
                continue
            took = False
            for x in dict.fromkeys([t] + en_variants([t], True)):
                k = canon(x)
                if not k or len(k.replace(' ', '')) < 3 or (full.get(k) and i not in full[k]):
                    continue
                full.setdefault(k, set()).add(i)
                no.setdefault(strip_accents(k), set()).add(i)
                took = True
            if took and t not in (n.get('aliases') or []):
                n['aliases'] = list(n.get('aliases') or []) + [t]   # tên khác là một dạng tên của nút (own_token, bio_guard đọc aliases)
        for t in rec.get('nghe_danh') or []:
            if any(len(w) >= 3 and any(m != w and m.startswith(w) for m in main_toks) for w in canon(orig(t)).split()) and t not in (n.get('aliases') or []):
                n['aliases'] = list(n.get('aliases') or []) + [t]
        for t in rec.get('nghe_danh') or []:
            for w in canon(orig(t)).split():
                if len(w) >= 3 and w not in STOP and w not in EN_FUNCTION and any(m != w and m.startswith(w) for m in main_toks):
                    tok.setdefault(w, set()).add(i)
                    tokk.setdefault(strip_accents(w), set()).add(i)
    ini = {}
    for i, n in node.items():
        if n['type'] not in ('NGUOI', 'NHOM_NHAC') or str(i).startswith(('stub:', 'txt:')):
            continue
        ws = [w for w in re.findall(r'[a-z0-9]+', strip_accents(canon(orig(n['name'])))) if w not in EN_FUNCTION]
        if 2 <= len(ws) <= 4:
            ini.setdefault(''.join(w[0] for w in ws), []).append(i)
    vt = D.setdefault('viet_tat_dau', {})
    for k, ids in ini.items():
        if k in (D.get('viet_tat') or {}) or k in full or k in no:
            continue
        top = max((node[i].get('pr') or 0) for i in ids)
        keep = [i for i in ids if top > 0 and (node[i].get('pr') or 0) * TI_NOTABLE >= top]
        if keep and len(keep) <= 6:
            vt[k] = set(keep)


def init(**kw):
    D.update(kw)
    if kw.get('q') is not None and (not hasattr(kw['q'], 'orig')):
        D['q'] = cached_query(kw['q'])
    q = D['q']
    origin, target = ({}, {})
    D['edge_pairs'] = set()
    for r in q('MATCH (a:Entity)-[e]->(b:Entity) RETURN DISTINCT type(e) AS t, a.type AS ta, b.type AS tb'):
        origin.setdefault(r['t'], set()).add(r['ta'])
        target.setdefault(r['t'], set()).add(r['tb'])
        D['edge_pairs'].add((r['t'], r['ta'], r['tb']))
    D['hop_le'] = valid_direction(origin, target)
    D['edge_src_types'], D['edge_dst_types'] = origin, target
    full, no, tok, tokk, node = ({}, {}, {}, {}, {})
    _detect_domain(D['NAMES'])
    for r in D['NAMES']:
        node[r['id']] = r
        name_ = [r['name'], orig(r['name'])] + [y for x in r.get('aliases') or [] for y in (x, orig(x))]
        if r['type'] in ('GIAI_THUONG', 'CUOC_THI', 'CONG_TY', 'NHOM_NHAC'):
            for x in list(name_):
                b_ = PREFIX_TO_REF.sub('', x).strip() if PREFIX_TO_REF.match(x) else ''
                if b_ and b_ != x and all((w[:1].isupper() or w[:1].isdigit() for w in b_.split())):
                    name_.append(b_)
        abbr_ = [re.sub(r'(?<=\w)[-.](?=\w)', '', x) for x in name_ if x and re.search(r'\w[-.]\w', x)]
        name_ += abbr_
        for x in abbr_:
            if len(x.split()) == 1 and 3 <= len(x) <= 6:
                D.setdefault('viet_tat', {}).setdefault(strip_accents(canon(x)), set()).add(r['id'])
        if INTL:
            name_ += en_variants(name_, r['type'] in ('NGUOI', 'NHOM_NHAC'))
            if r['type'] == 'CONG_TY':
                name_ += [y for y in label_short_names(name_)]
                D.setdefault('_label_short_of', {}).setdefault(r['id'], set()).update(canon(y) for y in label_short_names(name_))
        for t in dict.fromkeys(name_):
            if not t or len(t.strip()) < 2:
                continue
            k = canon(t)
            full.setdefault(k, set()).add(r['id'])
            no.setdefault(strip_accents(k), set()).add(r['id'])
            if r['type'] in ('NGUOI', 'NHOM_NHAC'):
                if INTL and RE_VI_ONLY.search(t):
                    continue  # a Vietnamese reading ("Trương Quốc Vinh") matches as a whole, its syllables are not partial names
                for w in k.split():
                    if w not in STOP and len(w) > 1 and not (INTL and w in EN_FUNCTION):
                        tok.setdefault(w, set()).add(r['id'])
                        tokk.setdefault(strip_accents(w), set()).add(r['id'])
    D['bai_canh'] = {}
    D['bai_1_tu'] = set()   # khoá của tên tác phẩm một từ ("Diamonds"): chỉ nhận khi có ngữ cảnh / khớp đúng (name_recognizer._drop_bare_stub)
    # tên tác phẩm trên cạnh: danh sách works (đồ thị quốc tế, giữ nguyên tên có dấu phẩy) hoặc chuỗi bai tách theo ; / ,
    # cạnh sản xuất (SAN_XUAT_CHO) cũng mang tên tác phẩm → cũng dựng nút bài để hỏi «ai sản xuất bài X»
    for r in q("MATCH (a:Entity)-[e]->(b:Entity) WHERE ((e.bai IS NOT NULL AND e.bai <> '') OR e.works IS NOT NULL) AND type(e) IN $rels "
               "RETURN a.node_id AS a, type(e) AS t, b.node_id AS b, e.bai AS bai, e.works AS works", rels=['SANG_TAC', 'SONG_CA', 'HOP_TAC'] + (['SAN_XUAT_CHO'] if INTL else [])):
        titles = [str(w) for w in r['works']] if isinstance(r.get('works'), list) and r['works'] else \
            re.split('\\s*[;/]\\s*|,\\s+', re.sub('^\\s*(?:LK|liên khúc)\\s+', '', r['bai'] or '', flags=re.I))
        for t in titles:
            t = t.strip(' «»"\'“”')
            k = canon(t)
            if not k:
                continue
            if len(k.split()) < 2:
                if not INTL:   # VN: giữ như cũ, tên tác phẩm một từ không thành nút
                    continue
                # tên một từ: bỏ từ chức năng / từ quá ngắn; giữ lại nhưng chỉ nhận khi câu có ngữ cảnh hoặc khớp đúng tên
                if len(k) < 3 or k in STOP or strip_accents(k) in STOP or (INTL and k in EN_FUNCTION) or RE_VI_ONLY.search(t):
                    continue
                D['bai_1_tu'].add(k)
            ids = full.get(k, set())
            if any(node[i]['type'] in ('NGUOI', 'NHOM_NHAC') for i in ids):
                continue
            if INTL and any(node[i]['type'] != 'BAI_HAT' for i in ids):
                continue   # khoá đã là tên một nút khác (thể loại 'soul', hãng 'Angel Records' …): không dựng nút bài trùng tên
            bid = next((i for i in ids if node[i]['type'] == 'BAI_HAT'), None)
            if not bid:
                bid = 'bai:' + k
                if bid not in node:
                    node[bid] = {'id': bid, 'name': t, 'type': 'BAI_HAT', 'aliases': [], 'pr': 0.0}
                    full.setdefault(k, set()).add(bid)
                    no.setdefault(strip_accents(k), set()).add(bid)
            D['bai_canh'].setdefault(bid, []).append(r)
    if INTL:
        # khoá tên tắt của hãng chỉ giữ khi trỏ đúng MỘT nút: «Capitol» (Capitol Records / Capitol Music Group) hay «Young Money»
        # (hãng / nhóm) va chạm → bỏ khoá tắt, người dùng gõ tên đầy đủ hoặc được hỏi lại như mọi tên trùng
        for i_, ks_ in (D.get('_label_short_of') or {}).items():
            for k_ in ks_:
                if len(full.get(k_, ())) > 1:
                    full[k_].discard(i_)
                    no.get(strip_accents(k_), set()).discard(i_)
    D.update(full=full, khong=no, tok=tok, tokk=tokk, node=node)
    D['TT'] = D.get('TT') or {}
    for i, tt in D['TT'].items():
        if i not in node or node[i]['type'] not in ('NGUOI', 'NHOM_NHAC'):
            continue
        for t in re.split('\\s*[,;/]\\s*|\\s+hoặc\\s+', ' ; '.join((str(tt.get(f) or '') for f in ('ten_khai_sinh', 'nghe_danh')))):
            t = orig(t.strip(' ."\'“”«»'))
            if len(t.split()) < 2:
                continue
            k = canon(t)
            full.setdefault(k, set()).add(i)
            no.setdefault(strip_accents(k), set()).add(i)
    if INTL:
        _intl_aliases(node, full, no, tok, tokk)
    concat = {}
    for t in D['TT'].values():
        for x in (t.get('que_the_loai') or '').split(';'):
            if x.strip():
                concat[canon(x)] = x.strip()
    for k in LINE_JOIN:
        concat.setdefault(k, k.title())
    D['NOI'] = concat
    from app.retrieval import bio_guard as BG
    dv, conflicts = {}, []
    for d in D.get('DOAN') or []:
        prof = D['TT'].get(d['node_id']) or {}
        text, found = BG.clean_passage(d['doan'], prof, [D['node'].get(d['node_id'], {}).get('name')] + list(D['node'].get(d['node_id'], {}).get('aliases') or [])) if prof else (d['doan'], [])
        conflicts += [{'node_id': d['node_id'], 'muc': d['muc'], **f} for f in found]
        if text:
            dv.setdefault(d['node_id'], []).append((d['muc'], text, d.get('thu_tu', 0), _tokens(text)))
    D['XUNG_DOT_TIEU_SU'] = conflicts
    df = {}
    for L in dv.values():
        for _, _, _, tk in L:
            for t in set(tk):
                df[t] = df.get(t, 0) + 1
    n = max(1, sum((len(L) for L in dv.values())))
    D['DV'], D['IDF'] = (dv, {t: math.log(1 + n / c) for t, c in df.items()})
    D['VAN'] = ' '.join((d['doan'] for d in D.get('DOAN') or []))
    D['khoa_mo'] = [(strip_accents(k), i) for k, v in full.items() if len(k) > 3 for i in v]
_COMMON_WORD = {}

NAME_LICENSE = contextvars.ContextVar('NAME_LICENSE', default=frozenset())
# A one-word artist name that is also an ordinary word (Queen, Heart, Can, Seal, Kiss) is read as a name only with a cue in the
# question: written with a capital / mixed case / symbol, quoted, or next to a music noun ("ban nhạc Queen", "Can là ban nhạc").
# the noun must fit the name's type: "nhóm nhạc Han(quốc)" does not license the singer Han
_NOUN_PERSON = 'ca si|ca sy|nhac si|nghe si|rapper|danh ca|giong ca|singer'
_NOUN_GROUP = 'ban nhac|nhom nhac|nhom|ban|band|nghe si'
_RE_NOUN_BEFORE = {t: re.compile(r'(?:^|\s)(?:' + p + r')\s*$') for t, p in (('NGUOI', _NOUN_PERSON), ('NHOM_NHAC', _NOUN_GROUP))}
_RE_NOUN_AFTER = {t: re.compile(r'^\s*(?:la\s+)?(?:mot\s+)?(?:' + p + r')(?:\s|$|[?.,!])') for t, p in (('NGUOI', _NOUN_PERSON), ('NHOM_NHAC', _NOUN_GROUP))}


def _single_names():
    if '_single_names' not in D:
        D['_single_names'] = {k for k, ids in (D.get('full') or {}).items()
                              if ' ' not in k and any(D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC') for i in ids)}
    return D['_single_names']


def name_license(text):
    """Canon keys of the one-word artist names in `text` that carry a name cue (see NAME_LICENSE). English domain only."""
    if not INTL or not text or not D.get('full'):
        return frozenset()
    names, out = _single_names(), set()
    stop_kd = {strip_accents(x) for x in STOP}
    for m in re.finditer(r'[^\s«»"“”\'(),;:?]+', text):
        w = m.group(0).rstrip('.!')
        k = canon(w)
        if not k or ' ' in k or k not in names:
            continue
        before, after = text[:m.start()], text[m.start() + len(w):]
        initial = not before.strip() or bool(re.search(r'[.!?]\s*$', before))
        # chỉ dấu ngoặc MỞ: «"Clean" do ai viết» – dấu " sau Clean là ngoặc đóng, không đánh dấu «do» là tên
        quoted = bool(re.search(r'[«“]\s*$', before)) or bool(re.search(r'["\']\s*$', before) and before.count(before.rstrip()[-1]) % 2 == 1)
        marked = any(c.isupper() for c in w[1:]) or bool(re.search(r'[!$@]', w))
        cap = w[:1].isupper() and not (initial and (k in STOP or strip_accents(k) in stop_kd or RE_VI_ONLY.search(w)))
        types = {D['node'].get(i, {}).get('type') for i in D['full'].get(k, ())} & set(_RE_NOUN_BEFORE)
        noun = any(_RE_NOUN_BEFORE[t].search(strip_accents(before)) or _RE_NOUN_AFTER[t].match(strip_accents(after)) for t in types)
        if quoted or marked or cap or noun:
            out.add(k)
    return frozenset(out)


TITLE_LICENSE = contextvars.ContextVar('TITLE_LICENSE', default=frozenset())


def title_license(text):
    """Canon keys of one-word work titles (D['bai_1_tu'], e.g. "Diamonds") written in `text` exactly as the title — same letters and
    case, capitalised, at least 4 letters — whose key names that one work and nothing else. At the start of a sentence (where any word
    is capitalised) the word must also not be shaped like a Vietnamese syllable."""
    one = D.get('bai_1_tu')
    if not one or not text:
        return frozenset()
    out = set()
    for m in re.finditer(r"[^\s«»\"“”(),;:?]+", text):
        w = m.group(0).rstrip('.!\'')
        k = canon(w)
        if k not in one or len(w) < 4 or not w[:1].isupper():
            continue
        ids = D['full'].get(k, set())
        if len(ids) != 1 or not str(next(iter(ids))).startswith('bai:') or orig(D['node'][next(iter(ids))]['name']).strip() != w:
            continue
        before = text[:m.start()]
        initial = not before.strip() or bool(re.search(r'[.!?]\s*$', before))
        if initial and RE_VI_SYLLABLE.fullmatch(strip_accents(k)):
            continue
        out.add(k)
    return frozenset(out)


def licensed(k):
    return INTL and k in NAME_LICENSE.get()


# shape of one unaccented Vietnamese syllable (onset, vowel cluster, final): can, han, kai, chen, him — but not queen, seal, drake
RE_VI_SYLLABLE = re.compile('(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnprstvx])?'
                            '(?:uye|uya|uoi|uou|oai|oay|oeo|uay|ieu|yeu|ai|ao|au|ay|eo|eu|ia|iu|oa|oe|oi|ua|ue|ui|uo|uu|uy|ie|ye|[aeiouy])'
                            '(?:ng|nh|ch|[cmnpt])?')


def vi_syllable_clash(span, text):
    """English domain, one-word artist mention without a name cue (capital, quote, music noun): dropped when it is a short
    "The"-less key that is an ordinary word ("band" ≠ The Band), or when the question is typed without accents and the word is
    shaped like a Vietnamese syllable ("can" = cần, "han" = Hàn)."""
    k = canon(span)
    if not INTL or ' ' in k or licensed(k):
        return False
    return k in D.get('_weak_the', ()) or (not has_accents(text) and bool(RE_VI_SYLLABLE.fullmatch(strip_accents(k))))


def is_common_word(t):
    if INTL:
        k_ = canon(t or '')
        # a licensed name, or a one-word artist name that cannot be a Vietnamese word (queen, drake, abba): in a Vietnamese question it
        # is the name even when the (English) passage store uses it as an ordinary word
        if k_ in NAME_LICENSE.get() or (D.get('full') and k_ in _single_names() and not RE_VI_ONLY.search(k_)
                                        and not RE_VI_SYLLABLE.fullmatch(strip_accents(k_)) and k_ not in D.get('_weak_the', ())):
            return False
    k = (t or '').lower()
    if k not in _COMMON_WORD:
        if len(_COMMON_WORD) > 50000:
            _COMMON_WORD.clear()
        _COMMON_WORD[k] = _is_common_word(t)
    return _COMMON_WORD[k]
_COUNT_TEXT = {}

def _corpus_counts():
    if 'x' not in _COUNT_TEXT:
        from collections import Counter
        award, off = (Counter(), Counter())
        for passage in re.split('[.!?;:,()\\[\\]«»\\"“”]', D.get('VAN') or ''):
            w = re.findall('[^\\W\\d_]+', passage)
            for k in range(len(w)):
                for n in (1, 2):
                    if k + n <= len(w):
                        c = ' '.join(w[k:k + n])
                        cl = c.lower()
                        off[cl] += 1
                        if c == cl:
                            award[cl] += 1
        _COUNT_TEXT['x'] = (award, off)
    return _COUNT_TEXT['x']

def _is_common_word(t):
    if not D.get('VAN') or not 1 <= len(t.split()) <= 2:
        return False
    award_, off_ = _corpus_counts()
    k = ' '.join(t.lower().split())
    award, all_ = (award_.get(k, 0), off_.get(k, 0))
    return award >= 20 and award >= 0.5 * all_

def candidates(mention, focus=()):
    k = canon(mention)
    kb = strip_accents(k)
    opening = has_accents(mention)
    sc = {}
    for i in D['full'].get(k, ()):
        sc[i] = 1.0
    toks = [w for w in k.split() if w not in STOP]
    if toks:
        ids = set.intersection(*[D['tok'].get(w, set()) for w in toks])
        for i in ids:
            sc.setdefault(i, 0.85 if len(k.split()) == 1 else 0.8)
    if not opening:
        for i in D['khong'].get(kb, ()):
            sc.setdefault(i, 0.6)
        tb = [strip_accents(w) for w in toks]
        if tb:
            for i in set.intersection(*[D['tokk'].get(w, set()) for w in tb]):
                sc.setdefault(i, 0.5)
    for i in sc:
        if i in focus:
            sc[i] += 0.1
    nd = D['node']
    m_job = re.match('(?i)^(?:ca sĩ|nhạc sĩ|nghệ sĩ|rapper|danh ca)\\s+(.+)$', mention.strip())
    if m_job and len(m_job.group(1).split()) >= 2:
        person_ = [(i, s) for i, s in candidates(m_job.group(1), focus) if nd.get(i, {}).get('type') == 'NGUOI' and s >= 0.85]
        tp_ = [i for i, s in sc.items() if s >= 1.0]
        if person_ and tp_ and all((str(i).startswith(('bai:', 'stub:')) or nd.get(i, {}).get('type') in WORK for i in tp_)):
            for i, s in person_:
                sc[i] = max(sc.get(i, 0), 1.0 if s >= 1.0 else s)
            for i in tp_:
                sc[i] = 0.7
    if not sc and len(k.split()) >= 2:
        for i in fuzzy_find(kb):
            sc[i] = 0.55
    return sorted(sc.items(), key=lambda x: (-x[1], -nd[x[0]]['pr']))

def link_strength(i, other):
    if not D.get('q'):
        return 0
    r = D['q']("MATCH (a:Entity {node_id:$i}) UNWIND $k AS kid MATCH (b:Entity {node_id:kid}) RETURN sum(CASE WHEN EXISTS { (a)--(b) } THEN 2 WHEN EXISTS { (a)--(x:Entity)--(b) WHERE x.type IN ['BAI_HAT', 'ALBUM'] } THEN 1 ELSE 0 END) AS c", i=i, k=list(other))
    return r[0].get('c') or 0 if r else 0

def fuzzy_find(kb, threshold=88):
    if '_khoa_mo2' not in D:
        D['_khoa_mo2'] = [k for k in D['khong'] if len(k.split()) >= 2]
    from rapidfuzz import fuzz, process
    kq = process.extract(kb, D['_khoa_mo2'], scorer=fuzz.ratio, limit=2, score_cutoff=threshold)
    if not kq or (len(kq) > 1 and kq[1][1] > kq[0][1] - 3):
        return []
    from rapidfuzz.distance import Levenshtein
    a_, b_ = (kb.split(), kq[0][0].split())
    skew = [Levenshtein.distance(x, y) for x, y in zip(a_, b_)] if len(a_) == len(b_) else [9]
    if sum((1 for d in skew if d)) > 1 or max(skew) > 1:
        return []
    return [i for i in D['khong'][kq[0][0]] if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC')]

def unknown_runs(w):
    out, a = [], None
    for i, t in enumerate(list(w) + ['.']):
        ok = bool(re.match(r'^[^\W\d_][\w\-\.]*$', t)) and _outside_vocab(t)
        if ok and a is None:
            a = i
        elif not ok and a is not None:
            if i - a >= 2:
                out.append((a, i))
            a = None
    return out


def _profile_place_words():
    from app.retrieval import profile
    return profile.place_words()
RE_PHRASE_ORDER = re.compile('(?i)(?:người|ca sĩ|nhạc sĩ|nghệ sĩ|rapper|nhóm|bài|cô|anh|chị|ông|bà)\\s+(?:đầu tiên|ban đầu|lúc đầu|thứ (?:nhất|hai|ba|tư|[1-9])|lúc nãy|vừa nãy|hồi nãy|trước đó|lúc trước|cuối cùng|còn lại|kia)')
RE_PREV_JOIN = re.compile('(?i)(?:^|\\s)(?:ở|tại|quê|quê ở|quê quán|sinh ở|sinh tại|sinh ra ở|đến từ|xuất thân từ|người|o|tai|que)$')

# "K.O", "H.A.T", "Mr.A": short letter groups joined by dots mark an abbreviated stage name; only after removing the dots does it
# collide with common words ("ko" = không, "hat" = hát), so the short-common-word filter must not drop it
RE_DOTTED_NAME = re.compile(r'[A-Za-zĐđ]{1,4}(?:\.[A-Za-zĐđ]{1,4})+\.?')  # recognition runs on lower-cased text, so no capital test


def _max_name_tokens():
    """Longest name in the name index (some contest / show names have 9–18 words); spans longer than the old fixed 8 were never tried."""
    if '_max_name_tokens' not in D:
        if not D.get('full'):
            return 8  # index not loaded yet: do not cache the fallback
        D['_max_name_tokens'] = min(20, max(8, max(len(k.split()) for k in D['full'])))
    return D['_max_name_tokens']


def _bare_pronoun_at(text):
    """Đại từ một tiếng (ổng, bả, ảnh, cổ, họ) đứng đầu `text`, trừ khi nó là một tiếng của từ ghép (ảnh hưởng, cổ điển, họ tên…):
    dùng chung bảng question_frame._COMPOUND."""
    from app.nlu import question_frame as QF_
    m = QF_.RE_REFERENCE.match(text or '')
    return m if m and m.group(0).lower() in ('ổng', 'bả', 'ảnh', 'cổ', 'họ') else None


def find_mentions(qs, mismatch=None):
    if not INTL:
        return _find_mentions(qs, mismatch)
    tok_ = NAME_LICENSE.set(NAME_LICENSE.get() | name_license(qs))
    try:
        return _find_mentions(qs, mismatch)
    finally:
        NAME_LICENSE.reset(tok_)


# English domain: a letter-like symbol inside a word stays in the token (P!nk, Ke$ha), canon turns it into the letter
RE_WORD_INTL = '[\\w\\-\\.]+(?:[!$@&][\\w\\-\\.]+)*|«[^»]+»|\\"[^\\"]+\\"|“[^”]+”|[,;/&()]'


def _find_mentions(qs, mismatch=None):
    w = [x.rstrip('.') if not x.startswith(('«', '"', '“')) else x for x in re.findall(RE_WORD_INTL if INTL else '[\\w\\-\\.]+(?:&[\\w\\-\\.]+)*|«[^»]+»|\\"[^\\"]+\\"|“[^”]+”|[,;/&()]', qs)]
    w = [x for x in w if x]
    out, used = ([], set())
    blocked = []

    def split_names(tk):
        if not tk:
            return True
        return any((canon(' '.join(tk[:j])) in D['full'] and split_names(tk[j:]) for j in range(len(tk), 0, -1)))
    for a_, b_ in unknown_runs(w):
        tk = w[a_:b_]
        c = ' '.join(tk)
        if candidates(c) or (len(tk) >= 3 and split_names(tk)) or (is_common_word(tk[0]) and candidates(' '.join(tk[1:]))):
            continue
        blocked.append((a_, b_))
        if mismatch is not None:
            mismatch.append(c)
    no_punct = not has_accents(qs)
    phrase_intent = []
    if no_punct:
        qb_ = strip_accents(qs)
        for _, p_ in LEX:
            phrase_intent += [m_.span() for m_ in re.finditer(strip_accents(f'(?<!\\w)(?:{p_})(?!\\w)'), qb_, re.I) if ' ' in m_.group(0)]
    block = []
    for t_ in BLOCK_NAME.get() or ():
        tk_ = t_.split()
        for a_ in range(len(w) - len(tk_) + 1):
            if [x.lower() for x in w[a_:a_ + len(tk_)]] == [x.lower() for x in tk_]:
                block.append((a_, a_ + len(tk_)))
    for L in range(_max_name_tokens(), 0, -1):
        for i in range(len(w) - L + 1):
            if any((j in used for j in range(i, i + L))) or any((a_ <= i and i + L <= b_ and ((i, i + L) != (a_, b_)) for a_, b_ in blocked)):
                continue
            if RE_PHRASE_ORDER.fullmatch(' '.join(w[i:i + L])):
                used.update(range(i, i + L))
                continue
            if any((i < b_ and a_ < i + L and (not (a_ <= i and i + L <= b_)) for a_, b_ in block)):
                continue
            if any((x in ',;/&()' for x in w[i:i + L])):
                continue
            span = ' '.join(w[i:i + L]).strip('«»"“”')
            k = canon(span)
            if not k or all((t in STOP for t in k.split())):
                continue
            if no_punct and k not in D['full'] and (any((a_ < y2 and y1 < a_ + len(k) for m_ in re.finditer(f'(?<!\\w){re.escape(strip_accents(k))}(?!\\w)', qb_) for a_ in [m_.start()] for y1, y2 in phrase_intent))):
                continue
            bonus = work_bonus(k, w, i)
            subject_pos = i == 0 and k in D['full'] and L < len(w) and canon(w[i + 1]) in query_vocab() and _outside_vocab(k)
            if L == 1 and w[i][:1] not in '«"“' and (len(k) < 6) and (not _outside_vocab(k) or is_common_word(k)) and not _type_noun_before(w, i) and not bonus and not subject_pos \
                    and not licensed(k) \
                    and not (RE_DOTTED_NAME.fullmatch(w[i]) and k in D['full']):
                continue
            if L == 1 and i == 0 and (k in STOP):
                continue
            if INTL and L == 1 and '.' not in w[i] and not w[i].isupper() and k in D['full'] \
                    and all(RE_DOTTED_NAME.fullmatch(orig(D['node'][i_]['name']) or '') for i_ in D['full'][k] if i_ in D['node']):
                # tên viết tắt có dấu chấm (T.O.P, M.I.A) chỉ khớp khi gõ có chấm hoặc viết hoa toàn bộ; «Top 5 …» là từ thường
                continue
            tk = k.split()
            if (tk[0] in STOP or tk[-1] in STOP) and k not in D['full'] and (has_accents(qs) or strip_accents(k) not in D['khong']):
                continue
            # tên thể loại khớp đúng («nhạc rock», «nhạc đồng quê») là cụm từ thường nhưng vẫn là tên nút: không lọc như cụm thường
            genre_ = DOM.INTL and L >= 2 and any(D['node'].get(i_, {}).get('type') == 'DONG_NHAC' for i_ in D['full'].get(k, ()))
            if i > 0 and L >= 2 and tk[0] in STOP and is_common_word(canon(w[i - 1]) + ' ' + tk[0]) and not genre_:
                continue
            penalty = (not has_accents(span) and k not in D['full'] and not any(_outside_vocab(x) for x in w[i:i + L])) \
                or (L >= 2 and has_accents(span) and all(is_common_word(' '.join(tk[j:j + 2])) for j in range(L - 1)) and not genre_)
            if penalty and not bonus:
                continue
            if penalty:
                from app.nlu import rule_trace as RT
                RT.hit('D.2', note=k)
            hit = k in D['full'] or ((not has_accents(qs) or (L >= 2 and (not has_accents(span)))) and strip_accents(k) in D['khong'])
            if not hit and 2 <= L <= 4 and (len(k.replace(' ', '')) >= 5) and (tk[0] not in STOP) and (tk[-1] not in STOP) and (all((_outside_vocab(x) for x in w[i:i + L])) or not has_accents(span)):
                hit = bool(fuzzy_find(strip_accents(k)))
            if hit and i > 0 and RE_PREV_JOIN.search(' '.join(w[max(0, i - 3):i])) and (k in D.get('NOI', {}) or strip_accents(k) in {strip_accents(x) for x in D.get('NOI', {})} or strip_accents(k) in _profile_place_words()):
                used.update(range(i, i + L))
                if mismatch is not None:
                    mismatch[:] = [c for c in mismatch if canon(c) != k]
                continue
            if hit and INTL and L >= 2 and tk[0] in STOP and i + 1 + L <= len(w) and canon(' '.join(w[i + 1:i + 1 + L])) in D['full'] \
                    and os.environ.get('INTL_NHAN_DAU_CUM', '1') != '0':
                # đợt O: tên bắt đầu bằng danh từ chung («nhạc pop» = nhãn Việt của pop music) chồng lên một tên cùng độ dài bắt đầu ngay sau
                # danh từ đó («dòng nhạc pop rock» → «pop rock»): «nhạc» ở đây thuộc «dòng nhạc», nhường cho tên bên phải
                continue
            if hit:
                out.append((i, span))
                used.update(range(i, i + L))
                if mismatch is not None:
                    mismatch[:] = [c for c in mismatch if canon(c) not in k]
    out.sort()
    if out and out[0][0] == 0 and (len(out[0][1].split()) == 1) and (len(w) > 1):
        after = ' '.join(w[1:3]).lower()
        block_after = [t for t in BLOCK_NAME.get() or () if ' '.join(w[1:1 + len(t.split())]).lower() == t.lower()]
        list_next = len(out) > 1 and out[1][0] == 1 or bool(block_after) or bool(re.match('(?:anh|chị|cô|ông|bà|em|bạn) (?:ấy|ta|kia)\\b|nhóm (?:đó|này|ấy)\\b', after)) or (bool(_bare_pronoun_at(after)) if DOM.INTL else bool(re.match('(?:ổng|bả|ảnh|cổ|họ)\\b', after)))
        uv0 = candidates(out[0][1])
        only_item = bool(uv0) and all((str(i).startswith(('stub:', 'bai:')) or D['node'].get(i, {}).get('type') in WORK for i, _ in uv0))
        use_ = [i for i, sc_ in uv0 if sc_ >= 1.0]
        w1 = w[1] if len(w) > 1 else ''
        join_award = bool(use_) and all((str(i).startswith('stub:') for i in use_)) and (canon(w1) not in STOP) and not _outside_vocab(w1)
        if list_next and is_common_word(out[0][1]) or is_common_word(' '.join(w[0:2])) or (len(out) > 1 and only_item and is_common_word(out[0][1])) or join_award:
            out = out[1:]
    if mismatch:
        aux = {canon(t) for _, s_ in out for t in s_.split()}
        mismatch[:] = [c for c in mismatch if len([t for t in c.split() if canon(t) not in aux and not t.isdigit()]) >= 2]
    return [s for _, s in sorted(out)]
_QVOCAB = []
WORK_CUE = ('bài', 'bài hát', 'ca khúc', 'album', 'hát', 'biểu diễn', 'trình bày')
WORK_TYPES = frozenset({'BAI_HAT', 'ALBUM'})
import contextvars as _cvw
WAIT_TYPE = _cvw.ContextVar('CHO_LOAI', default=frozenset())


def work_cue_before(w, i, cues=WORK_CUE):
    prev = [canon(x) for x in w[max(0, i - 2):i]]
    plain = {strip_accents(c) for c in cues}
    for n in (2, 1):
        t = ' '.join(prev[-n:]) if len(prev) >= n else None
        if t and (t in cues or strip_accents(t) in plain):
            return True
    return False


def work_bonus(k, w, i, wait=None):
    ids = D['full'].get(k) or (D['khong'].get(strip_accents(k)) if not has_accents(k) else None) or set()
    if not any(D['node'].get(x, {}).get('type') in WORK_TYPES for x in ids):
        return False
    wait = WAIT_TYPE.get() if wait is None else wait
    ok = work_cue_before(w, i) or bool(set(wait) & WORK_TYPES)
    if ok:
        from app.nlu import rule_trace as RT
        RT.hit('D.1', note=k)
    return ok


def query_vocab():
    if not _QVOCAB:
        from app.nlu import wh_words as WH_
        from app.nlu import question_frame as QF_
        from app.core import pipeline as PL_
        src = [p for _, p in LEX] + [p for p, _, _ in WH_.WH_TABLE] + [QF_.RE_REFERENCE.pattern, QF_.RE_ORDER.pattern, PL_.RE_PUSHBACK_TD.pattern] + [v[2] for v in TT_YN.values()]
        words = set(STOP) | set(QF_.ADDRESS)
        for p in src:
            words |= {x.lower() for x in re.findall(r'[^\W\d_]+', p)}
        _QVOCAB.append(words)
        _QVOCAB.append({strip_accents(x) for x in words})
    return _QVOCAB[0]


def _outside_vocab(x):
    k = canon(x)
    if not k or k.isdigit():
        return False
    query_vocab()
    return k not in _QVOCAB[0] if has_accents(k) else k not in _QVOCAB[1]


def _type_noun_before(w, i):
    prev = ' '.join(x.lower() for x in w[max(0, i - 2):i])
    if INTL and not has_accents(prev):  # unaccented typing ("ban nhac Can") counts as well
        return any(re.search('(?:^|\\s)(?:' + strip_accents(p) + ')$', strip_accents(prev)) for p, t in NOUN_TYPE_PREV if t & {'NHOM_NHAC', 'NGUOI', 'CONG_TY'} and p)
    return any(re.search('(?:^|\\s)(?:' + p + ')$', prev) for p, t in NOUN_TYPE_PREV if t & {'NHOM_NHAC', 'NGUOI', 'CONG_TY'} and p)


WH_WORD = set('cho toi minh em xin hoi thong tin ve cua la ai gi nao nhu the sao biet ke gioi thieu nguoi nghe si ca si nhac si ban\nnhom bai hat do voi va hay nhe a oi duoc khong co mot cac nhung tieu su chut di vay thi thuc'.split())
NOUN_TYPE_PREV = [('công ty|hãng đĩa|hãng|trung tâm|tập đoàn|cty', {'CONG_TY'}), ('nhóm nhạc|ban nhạc|nhóm|ban|band', {'NHOM_NHAC'}), (DTL.pat('BAI_HAT', sp=' '), {'BAI_HAT'}), ('album|đĩa|tuyển tập', {'ALBUM'}), ('cuộc thi|chương trình|gameshow', {'CUOC_THI'}), ('giải thưởng', {'GIAI_THUONG'}), ('giải', {'GIAI_THUONG', 'CUOC_THI'}), ('thể loại|dòng nhạc', {'DONG_NHAC'}), ('ca sĩ|nhạc sĩ|rapper|nghệ sĩ|người|anh|chị|cô|ông|bà', {'NGUOI'})]
PREFIX_TO_REF = re.compile('(?i)^(?:trung tâm|công ty(?: giải trí| tnhh| cổ phần)?|hãng đĩa|hãng phim|hãng|tập đoàn|nhóm nhạc|nhóm|ban nhạc|ban|cuộc thi|chương trình|giải thưởng|giải)\\s+')

def shares_org_name(mention):
    if '_loi_tc' not in D:
        lt = {}
        for i, n in D['node'].items():
            if n['type'] in ('CONG_TY', 'CUOC_THI', 'GIAI_THUONG', 'NHOM_NHAC'):
                name_val = orig(n['name'])
                err = PREFIX_TO_REF.sub('', name_val)
                if err != name_val and len(err.split()) >= 1:
                    lt.setdefault(canon(err), []).append(i)
        D['_loi_tc'] = lt
    return D['_loi_tc'].get(canon(mention), [])

def noun_type(qs, mention):
    k = canon(qs)
    m = canon(mention)
    vt = k.find(m) if m else -1
    before = k[max(0, vt - 30):vt] if vt > 0 else ''
    for p_, t in NOUN_TYPE_PREV:
        if re.search('(?:^|\\s)(?:' + '|'.join((strip_accents(canon(x)) for x in p_.split('|'))) + ')\\s*$', strip_accents(before)):
            return t
    return None

def expected_type(qs, mention, pt=None):
    k = canon(qs)
    m = canon(mention)
    vt = k.find(m) if m else -1
    before = k[max(0, vt - 30):vt] if vt > 0 else ''
    for p_, t in NOUN_TYPE_PREV:
        if re.search('(?:^|\\s)(?:' + '|'.join((strip_accents(canon(x)) for x in p_.split('|'))) + ')\\s*$', strip_accents(before)):
            return t
    yns = [y for y in [(pt or {}).get('y_nghia')] + list((pt or {}).get('yn_ung_vien') or []) if y in MEANING]
    if yns:
        typ = {t for y in yns for c in MEANING[y][1] for t in D.get('hop_le', {}).get(c, ())}
        if typ:
            return typ
    return {'NGUOI', 'NHOM_NHAC'}
AWARD_REL = ('DOAT_GIAI', 'DE_CU_GIAI', 'DAT_GIAI_CUOC_THI')
ATTR_CONTRACT = {'ky': 'ký hợp đồng', 'cham_dut': 'đã chấm dứt hợp đồng', 'cong_tac': 'cộng tác'}

def award_details(times_json, year_edge=None, only_nominate=False):
    try:
        L = json.loads(times_json or '[]')
    except ValueError:
        return ''
    theo = {}
    if only_nominate:
        L = [m for m in L if m.get('ket_qua') == 'đề cử']
    for m in L:
        hm = re.sub('^\\s*(?:19|20)\\d\\d\\s*[:–\\-]?\\s*', '', (m.get('hang_muc') or '').replace('|', ' '))
        k = (clip(re.sub('\\s+', ' ', hm).strip(), 60), m.get('ket_qua') == 'đề cử')
        theo.setdefault(k, []).append(str(m['nam']) if m.get('nam') else '')
    ph = []
    for (hm, ok), ns in theo.items():
        ns = sorted({n for n in ns if n})
        ph.append((', '.join(ns) + (': ' if ns and hm else '') + hm + (' (đề cử)' if ok else '')).strip(': '))
    if not ph and year_edge and (not only_nominate):
        ph = [', '.join(sorted({str(n) for n in (year_edge if isinstance(year_edge, list) else [year_edge])}))]
    return clip('; '.join((x for x in ph if x)), 220)

def contest_of(r):
    return '' if not r[5] else f' ({r[5]})' if r[0] in AWARD_REL else f' («{r[5]}»)'

def _source_page(g):
    t = re.split('\\s*\\(|:\\s*«|,\\s', g or '', maxsplit=1)[0].strip()
    return f'theo trang {t}' if t and t != '?' else 'theo dòng nguồn'

def year_marker(r):
    out = []
    if r.get('nst'):
        out.append(f'sáng tác năm {r['nst']} ({_source_page(r.get('gst'))})')
    if r.get('nsk'):
        out.append(f'sáng tác khoảng {r['nsk']} ({_source_page(r.get('gst'))})')
    if r.get('nbd'):
        out.append(f'biểu diễn năm {r['nbd']}' + (f' trong {r['ctbd']}' if r.get('ctbd') else '') + f' ({_source_page(r.get('gbd'))})')
    if r.get('nph'):
        out.append(f'phát hành năm {r['nph']} ({_source_page(r.get('gph'))})')
    return ('; ' if out else '') + '; '.join(out)
NC_OFF = contextvars.ContextVar('NC_TAT', default=False)
HOUR = contextvars.ContextVar('GIO', default=None)
LLM_LOG = contextvars.ContextVar('LLM_LOG', default=None)
STEP_LLM = contextvars.ContextVar('BUOC_LLM', default='khac')
T_ON_HEAD = contextvars.ContextVar('T_BAT_DAU', default=0.0)
REWRITE_MAX = int(os.environ.get('VIET_LAI_TOI_DA', '1'))
REWRITE_PREV_SEC = float(os.environ.get('VIET_LAI_TRUOC_GIAY', '3.5'))

def may_rewrite():
    lg = LLM_LOG.get()
    if lg is None:
        return True
    done = sum((1 for c in lg if c.get('buoc') == 'viet_lai'))
    return done < REWRITE_MAX and (not T_ON_HEAD.get() or time.time() - T_ON_HEAD.get() < REWRITE_PREV_SEC)

class timed:

    def __init__(self, step):
        self.step = step

    def __enter__(self):
        self.t = time.time()
        return self

    def __exit__(self, *a):
        g = HOUR.get()
        if g is not None:
            g[self.step] = round(g.get(self.step, 0.0) + time.time() - self.t, 3)
        return False

def log_context(messages, resp=None):
    ms = list(messages or [])
    he = sum(len(m.get('content') or '') for m in ms if m.get('role') == 'system')
    text_line = len((ms[-1].get('content') or '')) if ms and ms[-1].get('role') != 'system' else 0
    vd = sum(len(m.get('content') or '') for m in ms[1:-1] if m.get('role') != 'system')
    x = {'ky_tu_he': he, 'ky_tu_vi_du': vd, 'ky_tu_dong': text_line, 'ky_tu': he + vd + text_line, 'so_tin': len(ms), 'token': (resp or {}).get('prompt_eval_count')}
    lg = LLM_LOG.get()
    if lg:
        lg[-1].update(x)
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'logs', 'ngu_canh.jsonl'), 'a') as f:
            f.write(json.dumps({'t': time.strftime('%H:%M:%S'), 'buoc': STEP_LLM.get(), **x, 'messages': ms}, ensure_ascii=False) + '\n')
    except Exception:
        pass

def log_llm(resp, sec, reason=None, step=None):
    b = step or STEP_LLM.get()
    r = resp or {}
    x = {'buoc': b, 'giay': round(sec, 3), 'ly_do': reason}
    for k in ('load_duration', 'prompt_eval_duration', 'eval_duration'):
        x[k.replace('_duration', '_ms')] = round((r.get(k) or 0) / 1000000.0, 1)
    for k in ('prompt_eval_count', 'eval_count'):
        x[k] = r.get(k)
    lg = LLM_LOG.get()
    if lg is not None:
        lg.append(x)
    g = HOUR.get()
    if g is not None:
        g['llm_' + b] = round(g.get('llm_' + b, 0.0) + sec, 3)
    if x['load_ms'] > 1000:
        print(f'CẢNH BÁO: Ollama nạp lại model ({x['load_ms']} ms) ở bước {b}', flush=True)
    return x
BLOCK_NAME = contextvars.ContextVar('KHOI_TEN', default=())
FILTER_SEASON = contextvars.ContextVar('LOC_MUA', default=None)
FULL = contextvars.ContextVar('DAY_DU', default=False)
RE_FULL = re.compile('(?i)liệt kê|kể (?:hết|ra|tên|đầy đủ)|tất cả|toàn bộ|(?:những|các) (?:ai|bài|ca khúc|tác phẩm|album|giải|người|nghệ sĩ|ca sĩ|nhạc sĩ|thể loại|cuộc thi|thành viên)\\b|\\bnào\\s*\\??\\s*$|đầy đủ|hết\\s*(?:đi|nhé|nha)?\\s*\\??\\s*$')
CTT = {}

def _season_pattern(qs):
    m = re.search('(?i)\\bm[uù]a\\s*(\\d{1,2})\\b', strip_accents(canon(qs)))
    if m:
        return '\\bmua\\s*0?' + m.group(1) + '\\b'
    y = re.search('\\b(?:nam\\s*)?((?:19|20)\\d\\d)\\b', strip_accents(canon(qs)))
    return '\\b' + y.group(1) + '\\b' if y and re.search('(?i)cuộc thi|mùa|giải|năm\\s*(?:19|20)\\d\\d|hlv|huấn luyện|thi\\b|quán quân|á quân|vô địch|thứ hạng|hạng (?:nhất|nhì|ba)|top\\s*\\d', qs) else None

def fetch(x, yn):
    nd = D['node'].get(x)
    if not nd:
        return []
    rows = []
    if not x.startswith('bai:'):
        for t, d in MEANING[yn][1]:
            if nd['type'] not in D['hop_le'].get((t, d), ()):
                continue
            pat = {'>': f'(n)-[e:{t}]->(m)', '<': f'(m)-[e:{t}]->(n)', '~': f'(n)-[e:{t}]-(m)'}[d]
            for r in D['q'](f"MATCH {pat} WHERE n.node_id=$x RETURN DISTINCT m.node_id AS id, m.name AS name, m.type AS type, coalesce(e.bai,'') AS bai, e.lan_json AS lan, e.nam AS nam, e.nam_sang_tac AS nst, e.nguon_nam_sang_tac AS gst, e.nam_phat_hanh AS nph, e.nguon_nam_phat_hanh AS gph, e.nam_sang_tac_khoang AS nsk, e.trang_thai AS tt, e.nam_bieu_dien AS nbd, e.chuong_trinh_bieu_dien AS ctbd, e.nguon_nam_bieu_dien AS gbd, e.dong_sang_tac AS dst, e.dong_tac_gia AS dtg, e.nguoi_viet_loi AS nvl, e.nguoi_tho AS nt, e.nguoi_loi_vong_co AS nvc, e.lien_khuc AS lk, e.bai_lien_khuc AS blk, e.hinh_thuc AS hf, properties(e).thu_hang AS th, properties(e).cuoc_thi AS ctt, coalesce(m.pagerank,0) AS pr ORDER BY pr DESC", x=x):
                ct = award_details(r.get('lan'), r.get('nam')) if t in AWARD_REL else r['bai'] + year_marker(r)
                kg = re.search('((?:19|20)\\d\\d\\s*[–-]\\s*(?:19|20)\\d\\d)', r['name'] or '') if t in AWARD_REL else None
                if kg:
                    ct = f'giai đoạn {kg.group(1)}' + (f'; {ct}' if ct else '')
                if t in ('SANG_TAC', 'SANG_TAC_BAI'):
                    more = ([f'đồng sáng tác nhạc với {', '.join(r['dst'][:3])}'] if r.get('dst') else []) + ([f'đồng tác giả: {', '.join(r['dtg'][:3])} (nguồn không ghi rõ ai viết nhạc, ai viết lời)'] if r.get('dtg') else []) + ([f'lời vọng cổ: {', '.join(r['nvc'][:3])}'] if r.get('nvc') else []) + ([f'lời: {', '.join(r['nvl'][:3])}'] if r.get('nvl') else []) + ([f'thơ: {', '.join(r['nt'][:3])}'] if r.get('nt') else []) + ([f'trong liên khúc «{re.sub('(?i)^\\s*(?:LK|liên khúc)\\s*:?\\s*', '', r['blk'])[:60]}»'] if r.get('lk') and r.get('blk') else [])
                    ct = '; '.join([ct] + more) if ct and more else ct or '; '.join(more)
                if t == 'DAT_GIAI_CUOC_THI':
                    ct = '; '.join((x for x in [RANK.get(r.get('th') or '', ''), ct] if x))
                    rows.append((t, d, r['id'], r['name'], r['type'], ct, {'thu_hang': r.get('th'), 'lan': r.get('lan')}))
                    continue
                if t == 'SONG_CA' and r.get('hf'):
                    hf_ = r['hf'] if isinstance(r['hf'], str) else (r['hf'] or [''])[0]
                    rows.append((t, d, r['id'], r['name'], r['type'], ct, {'hinh_thuc': hf_}))
                    continue
                if r.get('ctt'):
                    CTT[x, r['id']] = r['ctt']
                if t == 'TRUC_THUOC' and r.get('tt') in ATTR_CONTRACT:
                    ct = (ct + '; ' if ct else '') + ATTR_CONTRACT[r['tt']]
                if t in ('THANH_VIEN', 'CUU_THANH_VIEN') and r.get('tt'):
                    ct = (ct + '; ' if ct else '') + {'dang': 'đang là thành viên', 'da_roi': 'đã rời nhóm', 'cuu': 'đã rời nhóm'}.get(r['tt'], str(r['tt']))
                nm_ = r['name']
                if INTL and r.get('type') == 'DONG_NHAC' and r['id'] in D['node'] and os.environ.get('INTL_TEN_VIET_CT', '1') != '0':
                    nm_ = D['node'][r['id']]['name']   # đợt O: thể loại hiển thị bằng nhãn Việt (domain.ten_hien_thi), không phải tên Anh của Neo4j
                rows.append((t, d, r['id'], nm_, r['type'], ct, r.get('lan')))
    if yn == 'tac_pham' and nd['type'] in ('NGUOI', 'NHOM_NHAC'):
        rows += songs_of(x)
    for c in D['bai_canh'].get(x, []):
        name_val = lambda i: D['node'][i]['name']
        if yn == 'tac_gia' and c['t'] == 'SANG_TAC':
            rows.append(('SANG_TAC_BAI', '<', c['a'], name_val(c['a']), D['node'][c['a']]['type'], '', None))
        if yn == 'san_xuat' and c['t'] == 'SAN_XUAT_CHO':
            rows.append(('SAN_XUAT', '<', c['a'], name_val(c['a']), D['node'][c['a']]['type'], '', None))
        if yn == 'nguoi_hat' and c['t'] != 'SAN_XUAT_CHO':   # cạnh sản xuất không nói ai hát
            for i in [c['b']] if c['t'] == 'SANG_TAC' else [c['a'], c['b']]:
                rows.append(('TRINH_BAY', '<', i, name_val(i), D['node'][i]['type'], '', None))
    season = FILTER_SEASON.get()
    if season:
        matching = [r for r in rows if re.search(season, strip_accents(canon(' '.join((str(v) for v in r[5:] if v)) + ' ' + str(CTT.get((x, r[2])) or ''))))]
        if matching:
            rows = matching
            TRACE['loc_mua'] = season
    seen, out = (set(), [])
    for r in rows:
        if (r[0], r[1], r[2]) not in seen:
            seen.add((r[0], r[1], r[2]))
            out.append(r)
    return out

def _song_node(song_title):
    i = 'bai:' + canon(song_title)
    if i not in D['node']:
        i2 = 'bai:' + song_title.strip().lower()
        i = i2 if i2 in D['node'] else i
        D['node'].setdefault(i, {'id': i, 'name': song_title.strip(), 'type': 'BAI_HAT', 'aliases': [], 'pr': 0.0})
    return i

def songs_of(x):
    rows = []
    for r in D['q']('MATCH (n:Entity {node_id:$x})-[:SANG_TAC_BAI]->(m) RETURN m.node_id AS id, m.name AS name, m.type AS type', x=x) or []:
        rows.append(('SANG_TAC_BAI', '>', r['id'], r['name'], r['type'], 'sáng tác', None))
    for r in D['q']("MATCH (n:Entity {node_id:$x})-[e]-(m) WHERE type(e) IN ['SONG_CA','HOP_CA','SANG_TAC'] AND coalesce(e.bai,'') <> '' RETURN type(e) AS t, startNode(e) = n AS ra, e.bai AS bai, m.name AS m", x=x) or []:
        ds_ = r['bai'] if isinstance(r['bai'], list) else [b for b in re.split('\\s*;\\s*', str(r['bai'])) if b]
        for b in ds_:
            b = re.sub('^[«\\"\']|[»\\"\']$', '', str(b).strip())
            if not b:
                continue
            writer = r['t'] == 'SANG_TAC' and r['ra']
            ct_ = f'viết cho {orig(r['m'])}' if writer else f'do {orig(r['m'])} viết' if r['t'] == 'SANG_TAC' else f'{('song ca' if r['t'] == 'SONG_CA' else 'hợp ca')} với {orig(r['m'])}'
            rows.append(('SANG_TAC_BAI' if writer else 'TRINH_BAY', '>', _song_node(b), b, 'BAI_HAT', ct_, None))
    for r in D['q']("MATCH (n:Entity {node_id:$x})-[:TRINH_BAY]->(a)<-[:THUOC_ALBUM]-(s) WHERE a.type = 'ALBUM' RETURN s.node_id AS id, s.name AS name, s.type AS type, a.name AS al", x=x) or []:
        rows.append(('TRINH_BAY', '>', r['id'], r['name'], r['type'], f'trong album «{orig(r['al'])}»', None))
    return rows

def display_name(x):
    nd = D['node'][x]
    t = orig(nd['name'])
    return f'«{t}»' if nd['type'] in WORK else t

def name_list(rows, k=40):
    k = max(k, 80) if FULL.get() else k
    names = list(dict.fromkeys((orig(r[3]) + (contest_of(r) if len(rows) <= 3 or (r[0] in AWARD_REL and r[1] == '>') or r[0] == 'DAT_GIAI_CUOC_THI' else '') for r in rows)))
    return ', '.join(names[:k]) + (f' và {len(names) - k} khác' if len(names) > k else '')
HF_LABEL = {'song_ca': 'song ca (hai người) với', 'hop_ca': 'hát chung trong tiết mục nhiều người (hợp ca) với', 'featuring': 'góp giọng (featuring) với'}

def _form(r):
    return (r[6] or {}).get('hinh_thuc') if r[0] == 'SONG_CA' and isinstance(r[6], dict) else None

def _is_group_singing(r):
    return is_group_number(r[0], _form(r))

def _parts(rows, only_count=False):
    ph = []
    person_t = ('NGUOI', 'NHOM_NHAC')
    k_ = lambda r: ('HOP_CA', '~', None, None) if _is_group_singing(r) else (r[0], r[1], _form(r), None if r[4] in person_t else r[4])
    team = sorted(dict.fromkeys((k_(r) for r in rows)), key=lambda k: k[0] == 'HOP_CA')
    for t, d, hf, _ in team:
        g = [r for r in rows if k_(r) == (t, d, hf, _)]
        dv = {UNIT.get(r[4], 'mục') for r in g}
        dv = dv.pop() if len(dv) == 1 else 'nghệ sĩ' if dv <= {'người', 'nhóm'} else 'mục'
        v = HF_LABEL.get(hf) or VERB[t, d]
        if DOM.INTL and (only_count or len(g) > 1) and v.endswith(' ' + dv):
            v = v[:-len(dv)].rstrip()   # «thuộc dòng nhạc 2 dòng nhạc» → «thuộc 2 dòng nhạc» (cùng luật catalog_answers)
        if only_count:
            ph.append(f'{v} {len(g)} {dv}')
        elif len(g) == 1:
            ph.append(f'{v} {name_list(g)}')
        else:
            ph.append(f'{v} {len(g)} {dv}: {name_list(g)}')
    return ph

def list_sentence(x, rows, only_count=False):
    return display_name(x) + ' ' + '; '.join(_parts(rows, only_count)) + '.'
NAME_MEANING = {'dong_nghiep': 'người trong ngành có quan hệ làm việc', 'tac_gia': 'người sáng tác', 'viet_cho': 'người được viết bài', 'sang_tac_bai': 'bài sáng tác', 'hop_tac': 'người / nhóm hợp tác', 'nguoi_hat': 'người trình bày', 'tac_pham': 'tác phẩm đã trình bày', 'hat_cung': 'người hát cùng', 'hoc_tro': 'học trò', 'thay': 'thầy / huấn luyện viên', 'nhom': 'nhóm nhạc / thành viên', 'cong_ty': 'công ty / hãng đĩa ký hợp đồng', 'hang_dia': 'hãng đĩa phát hành', 'giai': 'giải thưởng', 'cuoc_thi': 'cuộc thi', 'dong_nhac': 'dòng nhạc', 'gia_dinh': 'người thân', 'san_xuat': 'sản xuất', 'album': 'album', 'cung_nhom': 'người cùng nhóm nhạc', 'truyen_cam_hung': 'nghệ sĩ truyền cảm hứng', 'anh_huong_tu': 'nghệ sĩ truyền cảm hứng', 'truyen_cam_hung_cho': 'nghệ sĩ chịu ảnh hưởng', 'tranh_chap_hang': 'hãng đĩa từng tranh chấp', 'tach_nhom_solo': 'nhóm đã rời để hát solo', 'lap_hang': 'hãng đĩa tự thành lập'}

def describe(x):
    nd = D['node'][x]
    vt = D['VAI_TRO'].get(x) or {}
    ph = [D['nghe_vi']({'type': nd['type'], 'subtypes': nd.get('subtypes') or []}) if nd['type'] in ('NGUOI', 'NHOM_NHAC') else UNIT.get(nd['type'], '')]
    if vt.get('nam') and vt.get('the_he') != '?':
        ph.append(f'sinh {vt['nam']}')
    if vt.get('ho_dong_nhac'):
        ph.append(vt['ho_dong_nhac'][0])
    return {'id': x, 'chon_id': x, 'nhan': nd['name'], 'mo_ta': ', '.join((p for p in ph if p))}

def pick_with_llm(qs, m, ids, st):
    code = {f'U{k + 1}': i for k, i in enumerate(ids)}
    text_line = []
    for k, i in code.items():
        d = describe(i)
        lq = []
        for yn in ('hat_cung', 'viet_cho', 'tac_gia', 'nhom', 'cong_ty', 'hoc_tro'):
            rr = fetch(i, yn)
            if rr:
                lq.append(f'{NAME_MEANING.get(yn, yn)}: {name_list(rr, 3)}')
        text_line.append(f'{k}: {d['nhan']} ({d['mo_ta'] or UNIT.get(D['node'][i]['type'], '')})' + (f'; {'; '.join(lq[:3])}' if lq else ''))
    before = '\n'.join((f'- {h['q']}' for h in st['history'][-3:])) or '(không có)'
    sysm = 'Bạn chọn thực thể mà người dùng đang nói tới. Chỉ trả JSON {"chon": "<một mã trong danh sách>" hoặc "CHUA_RO"}. Chọn một mã khi câu hỏi (hoặc các câu trước) cho đủ dấu hiệu; nếu nhiều ứng viên đều hợp thì trả CHUA_RO. Không giải thích.'
    u = f'Câu hỏi: {qs}\nCụm tên: «{m}»\nCâu trước:\n{before}\nỨng viên:\n' + '\n'.join(text_line)
    out = D['goi_llm']([{'role': 'system', 'content': sysm}, {'role': 'user', 'content': u}], 40, json_mode=True)
    try:
        c = json.loads(re.search('\\{.*\\}', out or '', re.S).group(0)).get('chon')
    except Exception:
        TRACE['chon_llm'] = 'loi'
        return None
    TRACE['chon_llm'] = c
    return code.get(c)

def description_text(x):
    m = describe(x)
    tt = D.get('TT', {}).get(x) or {}
    portion = [m['nhan'], m['mo_ta']] + [str(v) for k, v in tt.items() if k in ('ngay_sinh', 'noi_sinh', 'que_quan', 'que_the_loai', 'ten_khai_sinh')]
    for y in ('dong_nhac', 'cuoc_thi', 'nhom', 'cong_ty'):
        try:
            portion += [D['node'][r[2]]['name'] for r in fetch(x, y)[:12] if r[2] in D['node']]
        except Exception:
            pass
    t = strip_accents(canon(' '.join(portion)))
    return set(re.findall('[\\w\\-]+', t)) | {n[-2:] for n in re.findall('\\b(?:19|20)\\d\\d\\b', t)}

def pick_by_description(qs, cands):
    word = {w for w in re.findall('[\\w\\-]+', strip_accents(canon(qs))) if len(w) > 1 and w not in WH_WORD and (w not in STOP)}
    if not word or not cands:
        return None
    score_ = sorted(((len(word & description_text(i)), i) for i in cands), reverse=True)
    return score_[0][1] if score_[0][0] > 0 and (len(score_) == 1 or score_[0][0] > score_[1][0]) else None
GENDER_WORD = {'nam': 'nam ', 'nu': 'nữ '}
TT_YN = {'dan_toc': ('dân tộc', ['dan_toc'], 'dân tộc|người dân tộc', 'mở đầu|tiểu sử'), 'quoc_tich': ('quốc tịch', ['quoc_tich'], 'quốc tịch|người nước nào|mang quốc tịch|công dân nước', 'mở đầu|tiểu sử'),
         'ngon_ngu': ('ngôn ngữ của bài hát / album', ['ngon_ngu'], 'ngôn ngữ|tiếng gì|bằng tiếng|hát tiếng', 'mở đầu|phát hành'),
         'thanh_vien_cu': ('thành viên cũ, cựu thành viên của nhóm', ['thanh_vien_cu'], 'thành viên cũ|cựu thành viên|rời nhóm|từng ở nhóm', 'thành viên|lịch sử'),
         'vai_dien': ('vai diễn trong phim, kịch, nhạc kịch', ['vai_dien'], 'vai diễn|đóng vai|đóng phim|vai gì|diễn xuất', 'diễn xuất|điện ảnh|phim'),
         'nguoi_sang_lap': ('người sáng lập nhóm / công ty / trung tâm', ['nguoi_sang_lap'], 'sáng lập|thành lập bởi|ai lập|người lập|ai thành lập', 'lịch sử|thành lập|mở đầu'),'ten_that': ('tên thật, tên khai sinh', ['ten_khai_sinh'], 'tên thật|tên khai sinh|tên đầy đủ|tên gốc|họ tên', 'mở đầu|tiểu sử'), 'nghe_danh': ('nghệ danh, biệt danh, danh xưng, bút danh, tên khác', ['nghe_danh', 'biet_danh'], 'nghệ danh|biệt danh|tên khác|bút danh|còn được gọi|vì sao (?:có )?tên', 'mở đầu|tiểu sử|nghệ danh'), 'ngay_sinh': ('ngày sinh, năm sinh', ['ngay_sinh'], 'sinh năm|năm sinh|ngày sinh|sinh ngày|sinh khi nào|sinh vào|tuổi gì', 'mở đầu|tiểu sử'), 'tuoi': ('tuổi, bao nhiêu tuổi, hưởng thọ (suy ra từ năm sinh, năm mất)', ['ngay_sinh', 'ngay_mat'], 'bao nhiêu tuổi|mấy tuổi|hưởng thọ|thọ bao nhiêu|lớn tuổi|tuổi đời', 'mở đầu|tiểu sử'), 'noi_sinh': ('nơi sinh, quê quán', ['noi_sinh', 'que_quan', 'que_the_loai'], 'sinh ở|sinh ra ở|sinh tại|nơi sinh|quê|người ở đâu|người tỉnh nào|đến từ đâu|gốc|xuất thân', 'mở đầu|tiểu sử'), 'qua_doi': ('ngày mất, nơi mất, nguyên nhân qua đời', ['ngay_mat', 'noi_mat', 'nguyen_nhan_mat'], 'mất năm|mất ngày|qua đời|từ trần|chết|mất khi nào|mất ở|còn sống|đã mất|nguyên nhân|vì sao mất|bệnh gì', 'qua đời|cuộc đời|những năm cuối|mở đầu|tiểu sử'), 'phat_hanh': ('ngày phát hành, hãng, thể loại, thời lượng của bài hát / album', ['phat_hanh', 'hang', 'the_loai', 'thoi_luong'], 'phát hành|ra đời|thời lượng|dài bao nhiêu|năm nào ra|ra mắt khi nào|ra mắt năm', 'mở đầu|phát hành|hoàn cảnh ra đời|lịch sử'), 'nam_hoat_dong': ('thời điểm bắt đầu và quá trình hoạt động nghệ thuật, ra mắt', ['nam_hoat_dong'], 'năm hoạt động|ra mắt|debut|bắt đầu (?:sự nghiệp|đi hát|ca hát|hoạt động|sáng tác)|vào nghề|hoạt động từ|tham gia (?:showbiz|làng nhạc|làng giải trí|nghệ thuật)|showbiz|năm nào|khi nào|bao giờ|từ năm', 'sự nghiệp|tiểu sử|cuộc đời|mở đầu'), 'hoc_van': ('học vấn, trường đã học, đào tạo', ['hoc_van'], 'học (?:ở|tại|trường)|tốt nghiệp|học vấn|đào tạo|nhạc viện|học hành', 'tiểu sử|cuộc đời|học'), 'danh_hieu': ('danh hiệu nhà nước (NSND, NSƯT)', ['danh_hieu'], 'danh hiệu|nghệ sĩ nhân dân|nghệ sĩ ưu tú|nsnd|nsưt', 'danh hiệu|giải thưởng|vinh danh|mở đầu'), 'vo_chong': ('vợ / chồng, hôn nhân', ['vo_chong'], '\\bvợ\\b|\\bchồng\\b|kết hôn|lập gia đình|cưới|hôn nhân|ly hôn', 'đời tư|gia đình|cuộc sống|hôn nhân|tiểu sử'), 'con_cai': ('con cái', ['con'], 'con cái|có con|mấy (?:người )?con|bao nhiêu (?:người )?con|con (?:trai|gái)|con của|(?:những|các) (?:người )?con|người con', 'đời tư|gia đình|cuộc sống|tiểu sử'), 'cha_me': ('cha mẹ', ['cha_me'], 'bố mẹ|cha mẹ|(?:bố|cha|mẹ|ba|má) (?:của|là ai|ruột)', 'đời tư|gia đình|tiểu sử|thân thế'), 'nhac_cu': ('nhạc cụ chơi được', ['nhac_cu'], 'nhạc cụ|chơi đàn|chơi (?:guitar|piano|violin|trống|sáo)', 'tiểu sử|sự nghiệp'), 'hien_tai': ('tình hình hiện tại: còn hoạt động không, hoạt động gần nhất', ['nam_hoat_dong', 'nghe_nghiep'], 'hiện tại|hiện nay|bây giờ|dạo này|gần đây|hiện đang|giờ (?:ra sao|thế nào|như nào|sao rồi)|thế nào rồi|ra sao rồi', 'sự nghiệp|gần đây'), 'nghe': ('nghề nghiệp', ['nghe_nghiep'], 'làm nghề|nghề gì|nghề nghiệp|làm gì|công việc', 'mở đầu'), 'noi_bat': ('bài hát / tác phẩm nổi tiếng, tiêu biểu', ['tac_pham_noi_bat'], 'nổi tiếng|nổi bật|bài hit|bản hit|\\bhit\\b|thành công nhất|tiêu biểu|đình đám', 'sự nghiệp|sáng tác|mở đầu|đón nhận'), 'tieu_su': ('tiểu sử, sự nghiệp, đời tư, câu chuyện, sự kiện liên quan', [], 'tiểu sử|sự nghiệp|đời tư|cuộc đời|scandal|lùm xùm|ồn ào|tai tiếng|kể về|chuyện gì|thế nào|ra sao|vì sao|tại sao', 'tiểu sử|sự nghiệp|đời tư|cuộc đời|mở đầu')}
ATTRIBUTE = {k: v[0] for k, v in TT_YN.items()}
NAME_FIELD = {'cha': 'cha', 'me': 'mẹ', 'biet_danh': 'biệt danh / danh xưng', 'nguyen_nhan_mat': 'nguyên nhân mất', 'vai_dien': 'vai diễn', 'nguoi_sang_lap': 'người sáng lập', 'nguoi_than': 'người thân', 'thanh_vien_cu': 'thành viên cũ', 'ten_khai_sinh': 'tên khai sinh', 'nghe_danh': 'nghệ danh / tên khác', 'ngay_sinh': 'ngày sinh', 'noi_sinh': 'nơi sinh', 'que_quan': 'quê quán', 'que_the_loai': 'quê / xuất thân (thể loại Wikipedia)', 'ngay_mat': 'ngày mất', 'noi_mat': 'nơi mất', 'nam_hoat_dong': 'năm hoạt động', 'hoc_van': 'học vấn', 'danh_hieu': 'danh hiệu', 'vo_chong': 'vợ / chồng', 'con': 'con', 'cha_me': 'cha mẹ', 'nhac_cu': 'nhạc cụ', 'nghe_nghiep': 'nghề nghiệp', 'tac_pham_noi_bat': 'tác phẩm nổi bật', 'phat_hanh': 'phát hành', 'hang': 'hãng', 'the_loai': 'thể loại', 'thoi_luong': 'thời lượng', 'dan_toc': 'dân tộc', 'quoc_tich': 'quốc tịch'}

def all_attributes(x):
    tt = D['TT'].get(x, {})
    from app.nlu import info_tiers as TIERS_
    keep_ = set(TIERS_.drop_merged([k for k in tt if not str(k).startswith('_')]))   # '_khac', '_gioi_than' … không phải trường hiển thị
    out = {NAME_FIELD.get(k, k.replace('_', ' ')): v for k, v in tt.items() if k in keep_}
    out.update(tt.get('_khac', {}))
    return out

def matched_attributes(x, qs):
    q = ' ' + ' '.join(_tokens(qs)) + ' '
    return {k: v for k, v in all_attributes(x).items() if k and all((f' {t} ' in q for t in _tokens(k))) and (len(_tokens(k)) >= 1) and (strip_accents(k) not in {strip_accents(w) for w in STOP})}

def _tokens(s):
    return re.findall('\\w+', strip_accents(s))

# Đồ thị quốc tế: đoạn văn là tiếng Anh (app/data/doan_van_intl.jsonl, mục theo tên mục enwiki), nên cụm tiếng Việt của TT_YN (mục ưu tiên,
# chủ đề trong gate_passages) không khớp. Bảng chung theo THUỘC TÍNH (không theo nghệ sĩ): (mục enwiki ưu tiên, mẫu chủ đề trong đoạn,
# từ khoá cộng vào truy vấn BM25).
EN_ATTR_CUE = {
    'noi_sinh': ('early life|childhood|biography|background', r'\bborn\b|\braised\b|\bgrew up\b|\bnative of\b|\bhometown\b', 'born raised grew native hometown'),
    'ngay_sinh': ('early life|childhood|biography', r'\bborn\b|\bbirth', 'born birth'),
    'tuoi': ('early life|childhood|biography', r'\bborn\b|\bbirth|\bdied\b', 'born birth'),
    'ten_that': ('early life|biography', r'\bborn\b|\bbirth name\b|\breal name\b|\bknown professionally\b', 'born birth name real professionally'),
    'nghe_danh': ('early life|biography|name', r'\bknown (?:professionally )?as\b|\bnickname|\bstage name\b|\bdubbed\b|\bnamed\b', 'known professionally nickname stage name dubbed'),
    'qua_doi': ('death|illness|later life|final years|later years', r'\bdied\b|\bdeath\b|\bpassed away\b|\bkilled\b|\bfuneral\b', 'died death passed killed funeral'),
    'hoc_van': ('early life|education|childhood', r'\bschool\b|\bcollege\b|\buniversity\b|\bgraduat|\bstudied\b|\battended\b|\bconservatory\b', 'school college university graduated studied attended'),
    'vo_chong': ('personal life|relationships|marriage|family', r'\bmarried\b|\bmarriage\b|\bwife\b|\bhusband\b|\bdivorc|\bspouse\b|\bengaged\b', 'married marriage wife husband divorced spouse'),
    'con_cai': ('personal life|family', r'\bsons?\b|\bdaughters?\b|\bchild(?:ren)?\b|\bgave birth\b', 'son daughter children child birth'),
    'cha_me': ('early life|childhood|family', r'\bfather\b|\bmother\b|\bparents\b|\bson of\b|\bdaughter of\b', 'father mother parents'),
    'nam_hoat_dong': ('career|early career|beginnings|formation|history|origins', r'\bdebut|\bbegan\b|\bformed\b|\bcareer\b|\bstarted\b|\bfounded\b', 'debut began formed career started'),
    'nhac_cu': ('musicianship|equipment|artistry|style|instruments', r'\bguitar|\bpiano\b|\bdrums?\b|\bbass\b|\bkeyboard|\binstrument|\bplays?\b|\bplaying\b', 'guitar piano drums bass keyboards instrument plays'),
    'nghe': ('early life|career|lead', r'\bsinger|\bsongwriter|\brapper|\bproducer|\bmusician|\bactor|\bactress|\bcomposer', 'singer songwriter rapper producer musician'),
}


def find_passage(x, qs, yn=None, k=3, more=''):
    L = D.get('DV', {}).get(x, [])
    if not L:
        return []
    drop = set(_tokens(D['node'][x]['name'])) | {strip_accents(w) for w in STOP}
    en_ = EN_ATTR_CUE.get(yn) if INTL else None
    qt = [t for t in _tokens(qs + ' ' + more + (' ' + en_[2] if en_ else '')) if t not in drop and len(t) > 1]
    priority = TT_YN.get(yn, (None, None, None, None))[3] if yn in TT_YN else None
    if en_:   # quốc tế: tên mục enwiki tương ứng
        priority = '|'.join(x_ for x_ in (priority, en_[0]) if x_)
    out = []
    for item, d, tt, tk in L:
        tf = {}
        for t in tk:
            tf[t] = tf.get(t, 0) + 1
        sc = sum((D['IDF'].get(t, 0) * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(tk) / 80)) for t in set(qt) if t in tf))
        if priority and re.search(priority, item, re.I):
            sc += 1.5
        if tt == 0:
            sc += 0.5
        if yn in ('nam_hoat_dong', 'qua_doi', 'ngay_sinh', 'phat_hanh') and re.search('\\b(?:1[89]|20)\\d\\d\\b', d):
            sc += 1.5
        out.append((sc, tt, item, d))
    out.sort(key=lambda z: (-z[0], z[1]))
    return [(m, d) for sc, _, m, d in out[:k] if sc > 0.5]

def _number(s):
    return set(re.findall('\\d{3,4}|\\d{1,2}[/.]\\d{1,2}', s))
_PUNCTUATION = set(canon('Năm Trong Ngoài Theo Sau Trước Từ Khi Bài Ca Nhạc Album Giải Chương Cuộc Nhóm Ban Công Trung Đài Bên Cùng Với\nVào Đến Tại Ở Là Có Được Nhưng Và Còn Đây Đó Ngày Tháng Lần Mùa Hãng Ông Bà Anh Chị Cô Em Ca sĩ Nhạc sĩ').split())

def names_in(txt):
    out, cur = (set(), [])
    for w in re.findall("[\\w\\-\\.']+|[^\\w\\s]", txt) + ['.']:
        w = w.rstrip('.') if len(w) > 1 else w
        if w and (w[0].isupper() or (cur and w[0].isdigit())):
            cur.append(w)
            continue
        while cur and canon(cur[0]) in _PUNCTUATION:
            cur = cur[1:]
        if len(cur) >= 2:
            out.add(' '.join(cur))
        cur = []
    out |= {x.strip() for x in re.findall('«([^»]{2,80})»|“([^”]{2,80})”', txt) for x in x if x}
    return out

def verify(out, origin):
    n = ' ' + canon(origin) + ' '
    wrong = [t for t in names_in(out) if canon(t) not in n]
    wrong += sorted(_number(out) - _number(origin))
    for m in re.finditer('(?<!\\w)(huyện|xã|thị xã|thị trấn|quận|phường|làng|thôn|ấp)\\s+((?:(?:[A-ZĐ]|[ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ])[\\wÀ-ỹ]*\\s?){1,4})', out):
        if canon(m.group(0)) not in n:
            wrong.append(m.group(0).strip())
    return wrong

def _transparency_marker(out, facts, doans, X):
    ys = sorted(set(re.findall('(?<!\\d)(1[89]\\d\\d|20[0-2]\\d)(?!\\d)', out)))
    if not ys:
        return out
    text_line = []
    for y in ys:
        kh = [m.group(0) for f in facts for m in re.finditer('(?:19|20)\\d\\d\\s*[–-]\\s*(?:19|20)\\d\\d', f) if y in m.group(0)]
        if kh and (not any((k_.replace(' ', '') in out.replace(' ', '') for k_ in kh))) and (not any((re.search('(?<![\\d–-])' + y + '(?![\\d–-])', f) for f in facts))):
            return None
        f = next((f for f in facts if y in f), None)
        if f and 'theo trang' in f:
            m = re.search('((?:sáng tác|phát hành / biểu diễn|sáng tác khoảng)[^;«»]*?' + y + '[^;)]*\\))', f)
            text_line.append(m.group(1) if m else f'{y} ({re.search('theo trang [^)]+', f).group(0)})')
        elif f:
            text_line.append(f'{y}: theo dữ liệu quan hệ trong đồ thị của {X}')
        else:
            item = next((m for m, d in doans if y in d), None)
            text_line.append(f'{y}: theo trang Wikipedia {X}' + (f', mục «{item}»' if item else ''))
    return out + '\nMốc thời gian và nguồn: ' + '; '.join(dict.fromkeys(text_line)) + '.'

def write(qs, X, scope_except, facts, doans, llm_ok, tmpl, needs_name=()):
    if not llm_ok or not (facts or doans):
        TRACE['kiem_chung'] = 'khuon'
        return (tmpl, False)
    ctx = [GUARD.clean(f, 400) for f in facts] + [f'[mục {m}] {GUARD.clean(d, 900)}' for m, d in doans]
    origin = ' '.join(ctx) + ' ' + qs + ' ' + X
    sysm = DOM.ap(f"Bạn trả lời câu hỏi về nghệ sĩ nhạc Việt CHỈ dựa vào DỮ KIỆN. Phạm trù câu hỏi: {scope_except}. Trả lời chi tiết 2–5 câu, đúng phạm trù đó, không kể sang chủ đề khác. Luôn dùng tên đầy đủ, không dùng đại từ. Không suy đoán, không thêm lời khen; dữ kiện không có điều được hỏi thì nói 'Mình chưa có thông tin về …'. Không ghi số nguồn; không nhắc tới dữ liệu, đồ thị, hộp thông tin, Wikipedia hay cách lấy thông tin.\n") + GUARD.INSTRUCTION_SAFETY  # lĩnh vực theo APP_DOMAIN (app/domain.py)
    u = f'Câu hỏi: {qs}\nĐối tượng: {X}\n' + GUARD.wrap_facts(ctx)
    msgs = [{'role': 'system', 'content': sysm}, {'role': 'user', 'content': u}]
    for times in range(2):
        out = D['goi_llm'](msgs, 420)
        if not out or out.strip().startswith(('{', '[')):
            break
        out = GUARD.check_output(re.sub('\\s*\\[\\d+\\](?:\\[\\d+\\])*', '', out))
        out = re.sub('\\s*[\\[(]mục(?:\\s[^\\])]{0,60})?[\\])]', '', out)
        out = GUARD.drop_opinions(out, ctx).strip()
        wrong = verify(out, origin)
        missing = bool(needs_name) and (not any((canon(orig(t)) in canon(out) for t in needs_name)))
        TRACE.setdefault('kiem_chung_lan', []).append({'lan': times + 1, 'sai': wrong[:8], 'thieu_ten': missing})
        if out and (not wrong) and (not missing):
            TRACE['kiem_chung'] = 'dat' if times == 0 else 'dat_sau_sinh_lai'
            mm = _transparency_marker(out, facts, doans, X)
            if mm is None:
                TRACE['kiem_chung'] = 'khuon_khoang_nam'
                return (tmpl, False)
            return (mm, True)
        msgs = msgs + [{'role': 'assistant', 'content': out}, {'role': 'user', 'content': 'Câu trả lời có tên hoặc số không có trong DỮ KIỆN: ' + ', '.join(map(str, wrong[:8])) + '. Viết lại, CHỈ dùng tên và số có trong DỮ KIỆN.'}]
    TRACE['kiem_chung'] = 'khuon_sau_sinh_lai'
    return (tmpl, False)
LEX = [('vai_tro_cuoc_thi', 'giám khảo|ban giám khảo|ghế nóng|huấn luyện viên (?:chương trình|cuộc thi|ở|tại)|hlv (?:chương trình|cuộc thi|ở|tại)|(?:làm|là) (?:hlv|huấn luyện viên|cố vấn)|đi thi|dự thi|từng thi|thí sinh (?:chương trình|cuộc thi)'), ('thay', 'học trò của ai|thầy|huấn luyện viên của|hlv của|ai (?:từng )?(?:dìu dắt|huấn luyện)'), ('hoc_tro', 'học trò|thí sinh|dìu dắt|huấn luyện'), ('tac_gia', 'ai (?:sáng tác|viết|soạn)|tác giả|(?:sáng tác|viết) bởi|hát (?:bài|nhạc) của|nhạc sĩ nào'), ('viet_cho', '(?:sáng tác|viết|soạn)(?: được)?(?: bài)? (?:cho|những|các|gì|bài nào|bao nhiêu|mấy)|(?:sáng tác|viết|soạn) (?:bài|ca khúc|nhạc phẩm)(?: hát)?\\s+(?!gì|nào)\\S'), ('nguoi_hat', 'ai (?:hát|trình bày|thể hiện)|ca sĩ nào (?:hát|trình bày)'), ('tac_pham', '(?:hát|trình bày|thể hiện|biểu diễn) (?:những|các|bài gì|gì)|(?:hát|trình bày|thể hiện) (?:bài|ca khúc)(?! (?:của|cho|do))'), ('hat_cung', 'song ca|hát cùng|hát chung|hợp tác|kết hợp'), ('nhom', 'nhóm|thành viên|ban nhạc'), ('hang_dia', 'hãng đĩa|hãng thu âm|hãng băng đĩa|phát hành (?:qua|bởi|tại|sản phẩm)|label'), ('cong_ty', 'công ty|hãng|trung tâm|ký hợp đồng|quản lý|trực thuộc'), ('giai', 'giải|' + '|'.join((p for k, p in ASK_RANK if k != 'top'))), ('cuoc_thi', 'cuộc thi|thi gì|thi ở|chương trình|tham gia'), ('dong_nhac', 'dòng nhạc|thể loại'), ('dong_nghiep', '(?:anh chị em|anh em|chị em|người|bạn bè?)\\s+(?:trong|cùng)\\s+(?:ngành|nghề|giới|làng nhạc|showbiz)|đồng nghiệp|người trong (?:ngành|giới)|quan hệ (?:trong|với) (?:ngành|giới)'), ('gia_dinh', 'người thân|gia đình|ruột thịt|(?:anh em|chị em)(?!\\s+(?:trong|cùng)\\s+(?:ngành|nghề|giới|làng|showbiz))|họ hàng'), ('san_xuat', 'sản xuất'), ('album', 'album'), ('tac_pham', '(?:những|các|mấy|bao nhiêu)\\s+(?:bài hát|bài nhạc|bài|ca khúc|tác phẩm|sản phẩm âm nhạc)\\b|(?:bài hát|bài nhạc|ca khúc|tác phẩm)\\s+(?:nào|gì)'), ('viet_cho', '(?:những|các|mấy)\\s+(?:bài hát|bài nhạc|bài|ca khúc|tác phẩm|sáng tác)\\b|(?:bài hát|bài nhạc|ca khúc|tác phẩm|sáng tác)\\s+(?:nào|gì)')]


def _drop_alts(pattern, alts):
    """Bỏ các nhánh (theo đúng chuỗi) khỏi một mẫu dạng a|b|c ở cấp ngoài cùng."""
    parts, depth, cur = [], 0, ''
    for ch in pattern:
        depth += ch == '(' and 1 or ch == ')' and -1 or 0
        if ch == '|' and depth == 0:
            parts.append(cur)
            cur = ''
        else:
            cur += ch
    parts.append(cur)
    return '|'.join(p for p in parts if p not in set(alts))


if INTL:
    # Đồ thị quốc tế có quan hệ riêng cho các cách nói này (lap_hang, tach_nhom_solo, tranh_chap_hang, năm trên cạnh): bỏ nhánh mẫu
    # thuộc tính VN đang "cướp" chúng – một bảng, áp chung cho cả lớp câu.
    _TT_DROP = {'nguoi_sang_lap': ('sáng lập', 'ai lập', 'người lập', 'ai thành lập'), 'thanh_vien_cu': ('rời nhóm',),
                'tieu_su': ('lùm xùm', 'ồn ào'), 'nam_hoat_dong': ('năm nào', 'khi nào', 'bao giờ', 'từ năm')}
    for _k, _alts in _TT_DROP.items():
        if _k in TT_YN:
            _v = list(TT_YN[_k])
            _v[2] = _drop_alts(_v[2], _alts)
            if _k == 'nguoi_sang_lap':   # người sáng lập NHÓM; người lập HÃNG là quan hệ LAP_HANG
                _v[2] = '|'.join(x for x in (_v[2], r'người sáng lập (?:nhóm|ban nhạc)|ai (?:thành|sáng) lập (?:nhóm|ban nhạc)') if x)
            TT_YN[_k] = tuple(_v)
if INTL and 'vo_chong' in TT_YN:
    # «hai vợ chồng họ / cặp vợ chồng này» là cụm chỉ người (đại từ số nhiều), không phải câu hỏi vợ / chồng; thêm «lấy ai», «bạn đời»
    _v = list(TT_YN['vo_chong'])
    _v[2] = (r'(?<!hai )(?<!cặp )\bvợ\b(?!\s+chồng\s+(?:họ|này|đó|ấy)\b)|(?<!hai vợ )(?<!cặp vợ )\bchồng\b(?!\s+(?:họ|này|đó|ấy)\b)'
             r'|kết hôn|lập gia đình|cưới|hôn nhân|ly hôn|lấy (?!cảm)(?:ai|vợ|chồng)|bạn đời')
    TT_YN['vo_chong'] = tuple(_v)
LEX = [(k, v[2]) for k, v in TT_YN.items() if k not in ('noi_bat', 'tieu_su', 'nghe')] + LEX + [(k, TT_YN[k][2]) for k in ('noi_bat', 'nghe', 'tieu_su')]
if INTL:
    # cách nói các quan hệ của đồ thị quốc tế (cho luật 2.2c / 4.5a / K.11 thấy được) và gỡ nhánh VN trùng nghĩa với chúng:
    # «hợp tác / kết hợp» là quan hệ hợp tác (không phải song ca), «quản lý / trung tâm» không phải hãng đĩa
    LEX = [(k, _drop_alts(p_, ('hợp tác', 'kết hợp')) if k == 'hat_cung' else _drop_alts(p_, ('quản lý', 'trung tâm')) if k == 'cong_ty' else p_) for k, p_ in LEX]
    # «idol / thần tượng / fan của» không mang chiều (chiều do VERB_SUBJECT / vị trí từ hỏi quyết định); «rời nhóm» trần là thành viên
    # (đến năm), chỉ thành tách nhóm khi có tín hiệu solo; «người sáng lập» trần là người lập nhóm (TT_YN nguoi_sang_lap), lập HÃNG phải
    # có danh từ hãng / label / công ty / imprint trong cửa sổ 3 từ
    LEX += [('anh_huong_tu', r'chịu ảnh hưởng|lấy cảm hứng|bị ảnh hưởng|hâm mộ|ngưỡng mộ'),
            ('truyen_cam_hung_cho', r'(?:ảnh hưởng|truyền cảm hứng)\s+(?:đến|tới|lên|cho)'),
            ('lap_hang', r'(?:thành lập|sáng lập|đồng sáng lập|lập ra|lập|mở)(?:\s+\S+){0,3}?\s+(?:hãng|label|công ty|imprint)|(?:hãng|label|imprint)\s+riêng|(?:người|ai)\s+(?:thành|sáng)\s+lập(?:\s+\S+){0,2}?\s+(?:hãng|label|công ty|imprint)'),
            ('tach_nhom_solo', r'(?:đi|ra|hát|hoạt động|sự nghiệp)\s+solo|ra riêng|tách (?:khỏi )?nhóm|rời (?:nhóm|ban nhạc)\S*(?:\s+\S+){0,3}\s+(?:để\s+)?(?:đi |hát |ra |theo đuổi (?:sự nghiệp )?)?(?:solo|riêng)'),
            ('tranh_chap_hang', r'(?<!sự )(?<!điều )(?<!\w)kiện(?!\s+toàn)|tranh chấp|lùm xùm với hãng'),
            ('san_xuat', r'producer|produce|làm beat|beatmaker'),
            ('cong_ty', r'hãng đĩa|hãng thu âm|label|ký với|đầu quân'),
            ('hop_tac', r'hợp tác|kết hợp|(?<!\w)(?:feat|featuring|collab)(?!\w)|góp giọng'),
            # khoá giả (relation_catalog.THAY_KHI_AN): cách nói không có dữ liệu trên đồ thị quốc tế
            ('cover', r'(?<!\w)cover(?!\w)|hát lại|làm lại bài'), 
            ('quan_ly', r'công ty quản lý|người quản lý|(?<!\w)manager(?!\w)')]

def _match(p, qs):
    p = f'(?<!\\w)(?:{p})(?!\\w)'
    return bool(re.search(p, qs, re.I)) or (not has_accents(qs) and bool(re.search(strip_accents(p), strip_accents(qs), re.I)))
ATTR_TYPE = {'nguoi_sang_lap': {'NHOM_NHAC', 'CONG_TY'}, 'ngon_ngu': WORK, 'thanh_vien_cu': {'NHOM_NHAC'}, 'vai_dien': {'NGUOI'}, 'dan_toc': {'NGUOI'}, 'quoc_tich': {'NGUOI', 'NHOM_NHAC'}, 'phat_hanh': WORK, 'ten_that': {'NGUOI'}, 'ngay_sinh': {'NGUOI'}, 'qua_doi': {'NGUOI'}, 'vo_chong': {'NGUOI'}, 'con_cai': {'NGUOI'}, 'cha_me': {'NGUOI'}, 'hoc_van': {'NGUOI'}, 'danh_hieu': {'NGUOI', 'NHOM_NHAC'}, 'nhac_cu': {'NGUOI'}}

def has_attribute(x, yn):
    tr = TT_YN[yn][1]
    try:
        p = D['q']('MATCH (a:Entity {node_id:$x}) RETURN properties(a) AS p', x=x)
    except Exception:
        return True
    p = p[0]['p'] if p else {}
    return any((p.get(f) or p.get('tt_' + f) for f in tr))

def valid_attribute(x, yn):
    t = D['node'][x]['type']
    return t in ATTR_TYPE.get(yn, {'NGUOI', 'NHOM_NHAC'})
WH_WORD_WEAK = re.compile('(?i)(?<!\\w)(?:ở|tại|đâu|nào|gì|khi|bao giờ|bao nhiêu|năm|từ|là|có|không|chưa|ai)(?!\\w)')

def specificity(p, qs):
    best = 0
    for m in re.finditer(f'(?<!\\w)(?:{p})(?!\\w)', qs, re.I):
        best = max(best, len(WH_WORD_WEAK.sub('', m.group(0)).strip()))
    if not best and (not has_accents(qs)):
        for m in re.finditer(strip_accents(f'(?<!\\w)(?:{p})(?!\\w)'), strip_accents(qs), re.I):
            best = max(best, len(WH_WORD_WEAK.sub('', m.group(0)).strip()))
    return best

def rule_parse(qs):
    q_raw = qs
    for m_ in sorted(find_mentions(qs), key=len, reverse=True):
        if len(m_.split()) >= 2:
            qs = re.sub(re.escape(m_), ' X ', qs, flags=re.I)
    name_ = [m_ for m_ in find_mentions(q_raw)]
    for tmpl in ['(?i)(?<!\\w)(?:sinh|sanh)(?: năm| nam)?\\s+(?:19|20)\\d\\d(?!\\d)'] + [f'(?i)(?<!\\w)(?:nhóm(?: nhạc)?|ban nhạc|ca sĩ|nhạc sĩ|rapper|nghệ sĩ|bài(?: hát)?|album|công ty|hãng)\\s+(?={re.escape(m_)}|X\\b)' for m_ in name_ or ['X']]:
        q_mt = re.sub(tmpl, ' ', qs)
        if q_mt != qs and [k for k, p in LEX if _match(p, q_mt)]:
            qs = q_mt
    ds_yn = [k for k, p in LEX if _match(p, qs)]
    ds_yn.sort(key=lambda k: -specificity(dict(LEX)[k], qs))
    yn = ds_yn[0] if ds_yn else None
    form = 'dem' if _match('bao nhiêu|mấy (?!tuổi)|số lượng', qs) else 'co_khong' if _match('\\bcó\\b.*\\bkhông\\s*\\??$|phải không|đúng không|có phải|chưa\\s*\\??$|(?:à|hả|ư|chứ|sao)\\s*\\??\\s*$', qs) else 'so_sanh' if _match('(?:nhiều|ít)\\b.*\\bhơn|hơn ai', qs) else 'chung' if _match('\\bcả\\b.*\\b(?:và|lẫn)\\b|\\bchung\\b', qs) else 'gioi_thieu' if _match('là ai|giới thiệu|kể về|tiểu sử|là gì|cho (?:mình|tôi|em) biết về|thông tin (?:về|của)|tìm hiểu về|nói về', qs) and (not yn) else 'noi' if _match('liên quan|quen|kết nối|nối', qs) else 'liet_ke'
    return {'intent': 'query', 'resolved': {}, 'thuc_the': [], 'y_nghia': yn, 'dang': form, 'ds_yn': ds_yn}
SCOPE = 'Mình có thể kể về nghệ sĩ, bài hát, nhóm nhạc Việt Nam: tiểu sử, sự nghiệp, đời tư, ai sáng tác cho ai, ai hát bài nào, ai hát cùng ai, thầy trò ở cuộc thi, công ty, giải thưởng. Thông tin của mình cập nhật tới tháng 11/2026.'
SCOPE = DOM.SCOPE or SCOPE  # câu phạm vi theo lĩnh vực (APP_DOMAIN, app/domain.py); 'vn' giữ câu gốc
FOLDER_ST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'data', 'hoi_thoai_state')

def _state_file(cid):
    return os.path.join(FOLDER_ST, re.sub('[^\\w\\-]', '_', cid or '_')[:80] + '.pkl')

def state_of(cid):
    k = cid or '_'
    if k not in STATE and cid and D.get('luu_dia'):
        try:
            with open(_state_file(cid), 'rb') as f:
                STATE[k] = pickle.load(f)
        except Exception:
            pass
    return STATE.setdefault(k, {'history': [], 'focus': [], 'last': None, 'pending': None, 'fail': 0})

def _result(tl, branch, **kw):
    d = {'tra_loi': tl, 'cong_cu': branch, 'args': {}, 'su_kien': [], 'nguon': [], 'muc': None, 'muc_do': 'ngan', 'wiki_moi': None, 'du_lieu': {}, 'via': 'luat', 'thuc_the': [], 'kiem_chung': None, 'doi_chieu': None, 'cong_cu_slm': None}
    d.update(kw)
    return d

def _write_log(rec):
    try:
        LOG.parent.mkdir(exist_ok=True)
        with open(LOG, 'a') as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + '\n')
    except Exception:
        pass
LINE_JOIN = {'thành phố hồ chí minh': 'sài gòn', 'sài gòn': 'thành phố hồ chí minh', 'hồ chí minh': 'thành phố hồ chí minh', 'tp hồ chí minh': 'thành phố hồ chí minh', 'tphcm': 'thành phố hồ chí minh', 'tp hcm': 'thành phố hồ chí minh', 'hcm': 'thành phố hồ chí minh', 'huế': 'thừa thiên huế', 'thừa thiên huế': 'huế'}
CUE_SINH = 'sinh(?: ra)?(?: ở| tại)?|nơi sinh(?: là| ở)?'
CUE_HOMETOWN = 'quê(?: quán| gốc| nội| ngoại)?(?: là| ở| tại)?|nguyên quán|xuất thân(?: từ| ở)?|đến từ|gốc(?: ở| người)?|người|ở|tại'
RE_NAME_IS = re.compile('(?<!\\w)(?:có |mang |cùng )?tên(?: là| gọi là)?\\s+(?!thật|khai sinh|đầy đủ|gốc|khác|riêng|thường gọi)[\\"“\']?([^\\"”\'?,.]+?)[\\"”\']?\\s*(?:[?,.]|$)', re.I)

def find_place(qs):
    k = canon(qs)
    kb = strip_accents(k)
    punctuation = '(?:ca sĩ|nhạc sĩ|nghệ sĩ|rapper|người|nhóm nhạc|nhóm)'
    for name_val in sorted(D.get('NOI', {}), key=len, reverse=True):
        for cue, typ in ((CUE_SINH, 'sinh'), (CUE_HOMETOWN, 'que')):
            pat = f'(?<!\\w)(?:{cue})\\s+(?:tỉnh |thành phố |tp |thị xã |huyện )?{re.escape(name_val)}(?!\\w)'
            if re.search(pat, k) or re.search(strip_accents(pat), kb):
                return (name_val, typ)
        pat2 = f'^\\s*{re.escape(name_val)}\\s+(?:có|thì có)\\s+(?:những\\s+|các\\s+|mấy\\s+)?{punctuation}'
        if re.search(pat2, k) or re.search(strip_accents(pat2), kb):
            return (name_val, 'que')
    return None
TI_NOTABLE = 3.0
RE_ASK_SONG = re.compile('(?i)(?<!\\w)(?:bài(?: hát| nhạc)?|ca khúc|tác phẩm|nhạc phẩm)(?!\\w)')
RE_VP_PENDING = re.compile('(?i)(?<!\\w)(?:viết|sáng tác|soạn)\\s+(?:(?:bài(?: hát| nhạc)?|nhạc|ca khúc|nhạc phẩm)\\s+)?(?:riêng\\s+)?cho(?!\\w)')
RE_ASK_PERSON_TARGET = re.compile('(?i)(?<!\\w)(?:những ai|ai|những người|người nào|nghệ sĩ nào|ca sĩ nào|nhạc sĩ nào|rapper nào|nhóm nào|bao nhiêu người|mấy người|(?:các|những) (?:ca sĩ|nghệ sĩ|nhạc sĩ|nhóm))(?!\\w)')
RE_ASK_WORK = re.compile('(?i)(?<!\\w)(?:bài(?: hát| nhạc)?|ca khúc|tác phẩm|nhạc phẩm|album|đĩa nhạc|single)(?!\\w)')

def target_type(qs, mentions=()):
    k = qs
    for m in sorted(dict.fromkeys(mentions or ()), key=len, reverse=True):
        uv = candidates(m)
        is_work = bool(uv) and D['node'].get(uv[0][0], {}).get('type') in WORK
        k = re.sub(('(?i)(?:(?:bài(?: hát)?|ca khúc|album|nhạc phẩm)\\s+)?' if is_work else '(?i)') + re.escape(m), ' X ', k)
    k = RE_VP_PENDING.sub(' cho ', k)
    person, tp = (bool(RE_ASK_PERSON_TARGET.search(k)), bool(RE_ASK_WORK.search(k)))
    if person and (not tp):
        return {'NGUOI', 'NHOM_NHAC'}
    if tp and (not person):
        return set(WORK)
    return None

def composed_songs(rows):
    out = {}
    for r in rows:
        if r[0] in ('SANG_TAC_BAI', 'SANG_TAC_TIET_MUC'):
            name_ = [orig(r[3])]
        elif r[0] == 'SANG_TAC':
            name_ = [t.strip() for t in re.split(',(?![^(«]*[)»])', re.split(';', r[5] or '')[0])]
        else:
            continue
        for t in name_:
            if t and len(t) <= 60 and (len(t.split()) <= 9) and (not re.search('(?i)\\b(?:song ca|cùng|trình bày|thể hiện)\\b', t)):
                out.setdefault(strip_accents(canon(t)), t)
    return list(out.values())
TYPE_POSITION = [('thành viên (?:của|trong|thuộc)(?: nhóm)?|(?:gia nhập|rời|ở|trong) nhóm', {'NHOM_NHAC'}), ('trực thuộc|ký hợp đồng với|thuộc (?:công ty|hãng|trung tâm)', {'CONG_TY'}), ('thuộc (?:dòng nhạc|thể loại)', {'DONG_NHAC'}), ('(?:tham gia|dự thi|thi) (?:cuộc thi)?', {'CUOC_THI'})]

def clearly_notable(sat):
    if len(sat) < 2:
        return None
    page = [i for i in sat if not str(i).startswith('stub:')]
    if len(page) != 1:
        return None
    p = page[0]
    nd = D['node']
    if not (nd[p].get('pr') or 0):
        deg = {i: D['q']('MATCH (a:Entity {node_id:$i})-[e]-() RETURN count(e) AS n', i=i)[0]['n'] for i in sat}
        child = max((deg[i] for i in sat if i != p))
        return p if deg[p] >= 2 * max(child, 1) else None
    child = max((nd[i].get('pr') or 0 for i in sat if i != p))
    return p if (nd[p].get('pr') or 0) >= TI_NOTABLE * max(child, 1e-06) else None

def candidate_context(i):
    d = describe(i)
    lq = []
    for yn, label in (('viet_cho', 'viết bài cho'), ('hat_cung', 'hát cùng'), ('nhom', 'nhóm'), ('cong_ty', 'công ty'), ('hoc_tro', 'học trò'), ('tac_gia', 'hát bài của')):
        person = yn in ('viet_cho', 'hat_cung', 'hoc_tro', 'tac_gia')
        name_val = list(dict.fromkeys((re.sub('\\s*\\([^)]*\\)$', '', D['node'][r[2]]['name']) for r in fetch(i, yn) or [] if r[2] in D['node'] and (not person or D['node'][r[2]]['type'] in ('NGUOI', 'NHOM_NHAC')))))
        if name_val:
            lq.append(f'{label} {', '.join(name_val[:3])}' + (f' và {len(name_val) - 3} người khác' if len(name_val) > 3 else ''))
        if len(lq) >= 2:
            break
    ambig = d['mo_ta'] or UNIT.get(D['node'][i]['type'], '')
    tt = D.get('TT', {}).get(i) or {}
    ct = []
    ks = str(tt.get('ten_khai_sinh') or '').strip()
    if ks and canon(ks) != canon(orig(d['nhan'])):
        ct.append(f'tên khai sinh {ks}')
    sinh = ' '.join((x for x in (str(tt.get('ngay_sinh') or '').strip(), 'tại ' + str(tt.get('noi_sinh')).strip() if tt.get('noi_sinh') else '') if x))
    if sinh:
        ct.append('sinh ' + sinh)
    if tt.get('nam_hoat_dong'):
        ct.append(f'hoạt động {tt['nam_hoat_dong']}')
    if tt.get('tac_pham_noi_bat'):
        ct.append(f'nổi bật với {clip(str(tt['tac_pham_noi_bat']), 90)}')
    return f'• **{d['nhan']}**' + (f' – {ambig}' if ambig else '') + (f'; {'; '.join(ct)}' if ct else '') + (f'; {'; '.join(lq)}' if lq else '')

def _candidate_list(ids, opening):
    opening = re.sub('\\s*Bạn hỏi về:?\\s*$', '', opening).rstrip(':. ')
    return opening + ':\n' + '\n'.join((candidate_context(i) for i in ids)) + '\nBạn hỏi về người nào? Hãy gõ tên đầy đủ hoặc một chi tiết để phân biệt (nghề, năm sinh, bài hát…).'
VEC_VAR_ASK = float(os.environ.get('VEC_BIEN_HOI', '0.02'))

def pick_entity(qs, m, uv, pt, st, other_=(), lg=None, llm_ok=False, qs_understand=None, context=None):
    lg = lg if lg is not None else {'buoc': {}}
    qs_understand = qs_understand or qs
    yn = pt.get('y_nghia')
    top = uv[0][1]
    if top < T_FOUND:
        return ('bo', None)
    sat = [i for i, s in uv if round(top - s, 4) <= MARGIN]
    cand_ = [y for y in [yn] + pt.get('yn_ung_vien', []) if y]
    if len(sat) > 1 and cand_:
        hl = [i for i in sat if any((y in MEANING and is_valid(i, y) or (y in TT_YN and valid_attribute(i, y)) for y in cand_))]
        sat = hl or sat
    if len(sat) == 1:
        birth_swap = shares_org_name(m) if not yn and (not noun_type(qs, m)) and (D['node'][sat[0]]['type'] in ('NGUOI', 'NHOM_NHAC')) else []
        if birth_swap:
            return ('sinh_doi', [sat[0]] + birth_swap[:3])
        return ('chon', sat[0])
    lm = expected_type(qs, m) if re.search('(?i)(?:anh|chị|cô|ông|bà|ca sĩ|nhạc sĩ|rapper|nhóm|ban nhạc|công ty|cuộc thi|bài|album)\\s+' + re.escape(m), qs) else None
    if lm:
        dn_ = [i for i in sat if D['node'][i]['type'] == 'DONG_NHAC']
        if lm == {'NGUOI'} and dn_ and (not any((D['node'][i]['type'] in lm for i in sat))):
            sat = dn_
        sat = [i for i in sat if D['node'][i]['type'] in lm] or sat
        if len(sat) == 1:
            return ('chon', sat[0])
    lv = next((l_ for p_, l_ in TYPE_POSITION if re.search(f'(?i)(?<!\\w)(?:{p_})\\s+{re.escape(m)}(?!\\w)', qs)), None)
    if lv:
        sat = [i for i in sat if D['node'][i]['type'] in lv] or sat
        if len(sat) == 1:
            return ('chon', sat[0])
    mn = re.search('(?i)(nhạc sĩ|nhac si|ca sĩ|ca si|rapper|nhà sản xuất)\\s+' + re.escape(m), qs) or re.search('(?i)' + re.escape(m) + '\\s+(nhạc sĩ|nhac si|ca sĩ|ca si|rapper|nhà sản xuất)(?!\\w)', qs)
    if mn:
        ng = {'nhạc sĩ': 'NHAC_SI', 'nhac si': 'NHAC_SI', 'ca sĩ': 'CA_SI', 'ca si': 'CA_SI', 'rapper': 'RAPPER', 'nhà sản xuất': 'NHA_SAN_XUAT'}[mn.group(1).lower()]
        sat = [i for i in sat if ng in (D['node'][i].get('subtypes') or [])] or sat
        if len(sat) > 1:
            job_ = mn.group(1).lower()
            main_ = [i for i in sat if re.search(f'\\((?:[^)]*\\b)?{job_}', D['node'][i]['name'].lower())] or [i for i in sat if (D['node'][i].get('subtypes') or [None])[0] == ng]
            sat = main_ if len(main_) == 1 else sat
        if len(sat) == 1:
            return ('chon', sat[0])
    ng_ = [i for i in sat if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
    if (pt.get('dang') == 'gioi_thieu' or not yn) and len(ng_) == 1 and (len(ng_) < len(sat)):
        return ('chon', ng_[0])
    from app.retrieval import profile as PROF
    x_mt, kq_mt = PROF.pick_by_description(qs, m, sat, list(other_))
    if x_mt:
        lg['buoc']['5'] = f'KHỚP MÔ TẢ -> {x_mt} {kq_mt[x_mt]['khop']}'
        return ('chon', x_mt)
    if other_:
        dm = {i: link_strength(i, list(other_)) for i in sat}
        high = max(dm.values())
        nv = [i for i in sat if dm[i] == high] if high > 0 else []
        if len(nv) == 1:
            lg['buoc']['5'] = f'NỐI VỚI {other_} -> {nv[0]}'
            return ('chon', nv[0])
    dg = [i for i in sat if i in ((st.get('nc') or {}).get('da_giai') or [])]
    if len(dg) == 1:
        return ('chon', dg[0])
    foc = [i for i in sat if i in (st.get('focus') or [])]
    if len(foc) == 1:
        return ('chon', foc[0])
    if yn in MEANING and pt.get('dang') not in ('gioi_thieu', 'noi'):
        gt = {i: frozenset((r[2] for y in [yn] + pt.get('yn_ung_vien', []) if y in MEANING for r in fetch(i, y))) for i in sat[:12]}
        has_dl = [i for i in sat if gt.get(i)]
        if len(has_dl) == 1:
            return ('chon', has_dl[0])
        sat = has_dl or sat
    elif yn in TT_YN and pt.get('dang') not in ('gioi_thieu', 'noi'):
        has_dl = [i for i in sat[:12] if has_attribute(i, yn)]
        if len(has_dl) == 1:
            return ('chon', has_dl[0])
        sat = has_dl or sat
    nb = clearly_notable(sat)
    if nb:
        lg['buoc']['5'] = f'NỔI BẬT RÕ {nb} (trùng tên {[i for i in sat if i != nb]})'
        st.setdefault('_trung_ten', []).append((nb, [i for i in sat if i != nb]))
        return ('chon', nb)
    if llm_ok and os.environ.get('LLM_CHON') == '1' and (1 < len(sat) <= 8):
        x_llm = pick_with_llm(qs_understand, m, sat, st)
        if x_llm:
            return ('chon', x_llm)
    if context and len(sat) >= 2:
        from app.retrieval import vector_client
        cs = vector_client.candidate_scores(context, m, sat[:8])
        if cs and len(cs) >= 2:
            arrange = sorted(cs.items(), key=lambda x: -x[1])
            lg['buoc']['5f'] = {i: round(v, 3) for i, v in arrange[:4]}
            if arrange[0][1] - arrange[1][1] >= VEC_VAR_ASK:
                return ('chon', arrange[0][0])
    return ('hoi_lai', sat)

def _answer(qs, ids, pt, st, lg, t0, llm_ok, merge=False):
    yn, form = (pt.get('y_nghia'), pt.get('dang') or 'liet_ke')
    if merge:
        portion = [f'• {D['node'][i]['name']}: ' + _one(qs, [i], yn, form, False, pt.get('yn_ung_vien', ()))['tra_loi'] for i in ids]
        r = _result('Có vài người trùng tên:\n' + '\n'.join(portion), 'gop', thuc_the=[_entity(i) for i in ids])
    else:
        r = _one(qs, ids, yn, form, llm_ok, pt.get('yn_ung_vien', ()))
    for nb_, tt_ in st.pop('_trung_ten', []):
        if r.get('tra_loi') and nb_ in D['node']:
            LABEL_L = {'NGUOI': 'người', 'NHOM_NHAC': 'nhóm', 'BAI_HAT': 'bài', 'ALBUM': 'album', 'CONG_TY': 'công ty'}
            l0 = LABEL_L.get(D['node'][nb_]['type'], 'mục')
            lk = {LABEL_L.get(D['node'].get(i, {}).get('type'), 'mục') for i in tt_}
            other_l = lk.pop() if len(lk) == 1 else 'mục'
            r['tra_loi'] += f'\n\n(Đây là {l0} «{orig(D['node'][nb_]['name'])}» có trang Wikipedia; dữ liệu còn {len(tt_)} {other_l} khác cùng tên – nếu bạn hỏi {other_l} đó, hãy thêm một chi tiết để phân biệt.)'
            r.setdefault('trung_ten', []).extend(tt_)
    look = [m.get('id') for m in (r.get('muc') or [])[:3] if m.get('id') in D['node']]
    st['focus'] = list(dict.fromkeys(ids + st['focus'][:7] + look))[:10]
    st['last'] = ids[0]
    st['fail'] = 0
    st['history'] = (st['history'] + [{'q': qs, 'q_hieu': qs, 'a': r['tra_loi'], 'ids': ids, 'pt': pt, 'ung_vien': st.get('_uv', [])}])[-50:]
    r['hieu'] = qs
    r['phan_tich'] = {k: pt.get(k) for k in ('intent', 'y_nghia', 'dang')}
    r['tam'] = {'loai': 'nguoi', 'ds': [{'id': i, 'ten': orig(D['node'][i]['name'])} for i in ids[:2]]}
    TRACE['t']['tong'] = round(time.time() - t0, 3)
    _write_log({**lg, 'nhanh': r.get('cong_cu'), 'ids': ids, 'yn': yn, 'dang': form, 'so_ket_qua': len((r.get('dap_an') or {}).get('ids') or []), 'ms': round(time.time() - t0, 2)})
    return r

def _entity(i):
    n = D['node'][i]
    return {'id': i, 'name': n['name'], 'type': n['type']}

def _items(rows):
    return [{'id': r[2], 'ten': r[3], 'phu': [r[5]] if r[5] else []} for r in rows if not str(r[2]).startswith('bai:')][:60]

def is_valid(x, yn):
    t = D['node'][x]['type']
    return any((t in D['hop_le'].get(c, ()) for c in MEANING[yn][1])) or (x.startswith('bai:') and yn in ('tac_gia', 'nguoi_hat'))

def pick_meaning(x, cands):
    hl = [y for y in cands if y in MEANING and is_valid(x, y)]
    has = [y for y in hl if fetch(x, y)]
    if has:
        return has[0]
    if hl:
        return hl[0]
    all_ = [y for y in MEANING if is_valid(x, y)]
    return all_[0] if len(all_) == 1 else None
_GHI = re.compile('(?i)\\b(create|merge|delete|detach|set|remove|drop|call|load|foreach|apoc|gds|dbms|db\\.)\\b')

def text2cypher(qs, ids):
    rels = sorted({t for t, _ in D['hop_le']})
    ambig = '\n'.join((f'- (a)-[:{t}]->(b): a {VERB.get((t, '>'), VERB.get((t, '~'), t))} b' for t in rels))
    name_val = {f'${k}': D['node'][i]['name'] for k, i in zip(('x', 'y'), ids)}
    sysm = 'Viết MỘT câu Cypher CHỈ ĐỌC cho Neo4j trả lời câu hỏi. Node: (:Entity {node_id, name, type}); type thuộc NGUOI, NHOM_NHAC, BAI_HAT, ALBUM, CONG_TY, GIAI_THUONG, CUOC_THI, DONG_NHAC, TIET_MUC. Quan hệ:\n' + ambig + '\nThực thể trong câu đã được gắn sẵn: dùng tham số ' + ', '.join((f'{k} (= node_id của {v})' for k, v in name_val.items())) + ', ví dụ MATCH (n:Entity {node_id: $x}). Trả về cột id = m.node_id, name = m.name. Chỉ trả JSON {"cypher": "..."}.'
    out = D['goi_llm']([{'role': 'system', 'content': sysm}, {'role': 'user', 'content': qs}], 220, json_mode=True)
    try:
        cy = json.loads(re.search('\\{.*\\}', out, re.S).group(0))['cypher'].strip().rstrip(';')
    except Exception:
        TRACE['text2cypher'] = 'loi_json'
        return None
    use = set(re.findall(':([A-Z_]{3,})\\b', cy)) - {'Entity'}
    if _GHI.search(cy) or 'RETURN' not in cy.upper() or (not cy.upper().startswith(('MATCH', 'OPTIONAL MATCH', 'WITH'))) or (not use <= set(rels)):
        TRACE['text2cypher'] = {'cypher': cy, 'hop_le': False}
        return None
    if not re.search('(?i)\\blimit\\s+\\d+', cy):
        cy += ' LIMIT 50'
    try:
        rows = D['q'](cy, **{k: i for k, i in zip(('x', 'y'), ids)})
    except Exception as ex:
        TRACE['text2cypher'] = {'cypher': cy, 'loi': str(ex)[:120]}
        return None
    TRACE['text2cypher'] = {'cypher': cy, 'so_dong': len(rows)}
    return [r for r in rows if r.get('name')]

def current_status(x, gt):
    X = orig(D['node'][x]['name'])
    contract = gt.get('nam_hoat_dong') or ''
    child = re.search('(?i)nay|hiện tại|present', contract) or re.search('(?:19|20)\\d\\d\\s*[-–—]\\s*$', contract.strip())
    text_line = [f'{X} ' + (f'vẫn đang hoạt động (năm hoạt động: {contract})' if child else f'có năm hoạt động: {contract}' if contract else 'chưa có ghi chép năm hoạt động') + (f'; nghề nghiệp: {gt['nghe_nghiep']}' if gt.get('nghe_nghiep') else '') + '.']
    rows = D['q']("MATCH (a:Entity {node_id:$x})-[e]-(b) WHERE coalesce(e.nam_phat_hanh, e.nam_bieu_dien) IS NOT NULL RETURN coalesce(e.bai, b.name) AS bai, coalesce(e.nam_phat_hanh, e.nam_bieu_dien) AS n, e.chuong_trinh_bieu_dien AS ct, CASE WHEN e.nam_phat_hanh IS NOT NULL THEN 'phát hành' ELSE 'biểu diễn' END AS loai ORDER BY n DESC LIMIT 12", x=x)
    done, attach = (set(), [])
    for r in rows:
        k = orig(str(r['bai']))
        if k.lower() in done:
            continue
        done.add(k.lower())
        attach.append(f'«{k}» ({r['loai']} {r['n']}' + (f', {r['ct']}' if r.get('ct') else '') + ')')
        if len(attach) >= 4:
            break
    if attach:
        text_line.append('Hoạt động gần nhất có ghi năm trong dữ liệu: ' + '; '.join(attach) + '.')
    text_line.append('Dữ liệu lấy từ Wikipedia tiếng Việt (bản 11/2026), nên không có tin tức sau thời điểm đó.')
    return ' '.join(text_line)

RE_ASK_TIME = re.compile('(?i)(?<!\\w)(?:năm nào|năm bao nhiêu|khi nào|bao giờ|lúc nào|thời gian nào|năm mấy|từ năm|từ khi)(?!\\w)')
RE_HAS_TIME = re.compile('(?<!\\d)(?:1[89]|20)\\d\\d(?!\\d)|\\d{1,2}\\s*tuổi|thập niên')
PASSAGE_MIN = float(os.environ.get('DOAN_NGUONG', '0.5'))


def gate_passages(qs, doans, yn):
    if not doans:
        return doans, []
    keep = list(doans)
    topic = (TT_YN.get(yn) or ('', [], ''))[2]
    if INTL and topic and yn in EN_ATTR_CUE:   # đoạn tiếng Anh: chủ đề tiếng Việt hoặc mẫu tiếng Anh của thuộc tính
        topic = f'{topic}|{EN_ATTR_CUE[yn][1]}'
    if topic and yn not in ('tieu_su', 'hien_tai'):
        try:
            keep = [d for d in keep if re.search(topic, (d[1] or '').lower()) or re.search(strip_accents(topic), strip_accents((d[1] or '').lower()))]
        except re.error:
            pass
    if RE_ASK_TIME.search(qs or '') or yn in ('nam_hoat_dong', 'ngay_sinh', 'qua_doi', 'phat_hanh'):
        keep = [d for d in keep if RE_HAS_TIME.search(d[1] or '')]
    from app.retrieval import vector_client as VC
    vs = VC.embed([qs] + [(d[1] or '')[:500] for d in keep], timeout=5) if keep else None
    scores = [round(VC.cos(vs[0], v), 3) for v in vs[1:]] if vs else []
    if vs:
        keep = [d for d, sc in zip(keep, scores) if sc >= PASSAGE_MIN]
    return keep, scores


def answer_attribute(qs, x, yn, form, llm_ok, ents):
    X = display_name(x)
    tt = D['TT'].get(x, {})
    ambig, field = (TT_YN[yn][0], TT_YN[yn][1])
    gt = {f: tt[f] for f in field if tt.get(f)}
    if yn == 'ngay_sinh' and (not gt) and (D['VAI_TRO'].get(x) or {}).get('nam'):
        gt['ngay_sinh'] = str(D['VAI_TRO'][x]['nam'])
    facts = [f'{NAME_FIELD.get(f, f).capitalize()} của {orig(D['node'][x]['name'])}: {v}' for f, v in gt.items()]
    facts += [f'{k.capitalize()}: {v}' for k, v in matched_attributes(x, qs).items() if v not in gt.values()]
    if yn in ('vo_chong', 'con_cai', 'cha_me') and (not gt):
        facts += [f'{orig(D['node'][x]['name'])} là người thân của {orig(r[3])}' for r in fetch(x, 'gia_dinh')]
    doans = find_passage(x, qs, yn, 2 if gt else 3)
    if not facts and doans:
        doans, sc_ = gate_passages(qs, doans, yn)
        TRACE['luoi_do_doan'] = {'diem': sc_, 'giu': len(doans)}
    if facts:
        tmpl = '; '.join(facts) + '.'
    elif doans:
        tmpl = doans[0][1][:450].rsplit(' ', 1)[0] + '…'
    else:
        year = (D['VAI_TRO'].get(x) or {}).get('nam')
        return _result(f'Phần {ambig} của {X} mình chưa có thông tin.', 'thuoc_tinh', thuc_the=ents, dap_an={'gia_tri': {}, 'trang_thai': 'CHUA_GHI_NHAN'})
    scope = ambig + (" – câu đầu trả lời 'Có.' hoặc 'Không.'" if form == 'co_khong' else '')
    if gt and yn not in ('tieu_su', 'noi_bat', 'vo_chong', 'con_cai', 'cha_me') and (form != 'co_khong'):
        TRACE['kiem_chung'] = 'khuon_truong'
        tl = f'{orig(D['node'][x]['name'])} – ' + '; '.join((f'{NAME_FIELD.get(f, f)}: {v}' for f, v in gt.items())) + '.'
        if yn == 'hien_tai':
            tl = current_status(x, gt)
        return _result(tl, 'thuoc_tinh', thuc_the=ents, dap_an={'gia_tri': gt}, nguon_doan=[m for m, _ in doans])
    tl, _ = write(qs, X, scope, facts, doans, llm_ok, tmpl)
    return _result(tl, 'thuoc_tinh', thuc_the=ents, dap_an={'gia_tri': gt}, nguon_doan=[m for m, _ in doans])
SUMMARY_ATTR = ['ten_khai_sinh', 'nghe_danh', 'ngay_sinh', 'noi_sinh', 'que_quan', 'que_the_loai', 'ngay_mat', 'nam_hoat_dong', 'nghe_nghiep', 'danh_hieu', 'hoc_van', 'tac_pham_noi_bat', 'phat_hanh', 'hang', 'the_loai']

def introduce(qs, x, llm_ok, ents):
    nd = D['node'][x]
    name_val = orig(nd['name'])
    tt = D['TT'].get(x, {})
    X = display_name(x)
    facts = [f'{NAME_FIELD[f].capitalize()}: {tt[f]}' for f in SUMMARY_ATTR if tt.get(f)]
    facts += [f'{k.capitalize()}: {v}' for k, v in list(tt.get('_khac', {}).items())[:10]]
    if not tt.get('nghe_nghiep'):
        facts.insert(0, f'Loại: {describe(x)['mo_ta']}')
    qh = []
    for yn in ('tac_gia', 'viet_cho', 'hat_cung', 'hoc_tro', 'thay', 'nhom', 'cong_ty', 'giai'):
        if is_valid(x, yn):
            rows = fetch(x, yn)
            if rows:
                qh.append(list_sentence(x, rows[:4]).rstrip('.') + (f' (tổng {len({r[2] for r in rows})})' if len(rows) > 4 else ''))
    facts += qh[:5]
    doans = [(m, d) for m, d, tt_, _ in sorted(D.get('DV', {}).get(x, []), key=lambda z: z[2])[:2]]
    template_ = [name_val + (f' (tên khai sinh {tt['ten_khai_sinh']})' if tt.get('ten_khai_sinh') else '') + (f', sinh {tt['ngay_sinh']}' if tt.get('ngay_sinh') else '') + (f' tại {tt['noi_sinh']}' if tt.get('noi_sinh') else '') + f', là {GENDER_WORD.get(NCTX.GENDER.get(x), '') if D['node'][x]['type'] == 'NGUOI' else ''}{_lower_first(tt.get('nghe_nghiep') or describe(x)['mo_ta'])}' + (f', hoạt động {tt['nam_hoat_dong']}' if tt.get('nam_hoat_dong') else '') + '.']
    template_ += [q + '.' for q in qh[:3]]
    tl, _ = write(qs, X, 'giới thiệu tổng quát (đoạn 4–6 câu như mở đầu bài bách khoa: là ai, nghề, xuất thân, sự nghiệp, quan hệ âm nhạc tiêu biểu)', facts, doans, llm_ok, ' '.join(template_))
    return _result(tl, 'gioi_thieu', thuc_the=ents)

def _about(rows, label, only_count, k=8):
    n = len({r[2] for r in rows})
    return f'{n} {label}' + ('' if only_count else f': {name_list(rows, k)}')

def answer_company(qs, x, yn, form, ents):
    X = display_name(x)
    is_subj = D['node'][x]['type'] == 'CONG_TY'
    only_count = form == 'dem'
    direction = '<' if is_subj else '>'
    is_direct = [r for r in (fetch(x, 'cong_ty') if is_valid(x, 'cong_ty') else []) if r[1] == direction]
    rank = [r for r in (fetch(x, 'hang_dia') if is_valid(x, 'hang_dia') else []) if r[1] == direction]
    if not is_direct and (not rank):
        return _result(f'Có thông tin về {X} nhưng chưa có dữ liệu về công ty / trung tâm hay hãng đĩa.' if form != 'co_khong' else f'Không. Dữ liệu chưa ghi công ty / hãng đĩa nào của {X}.', 'quan_he', thuc_the=ents, dap_an={'ids': [], 'so': 0, 'co': False})
    id_direct = {r[2] for r in is_direct}
    rank_k = [r for r in rank if r[2] not in id_direct]
    if is_subj:
        ph = [_about(g, label, only_count) for t, label in (('TRUC_THUOC', 'nghệ sĩ trực thuộc / ký hợp đồng'), ('CONG_TAC_TAI', 'người công tác')) for g in [[r for r in is_direct if r[0] == t]] if g]
        c_direct = f'{X} có ' + '; '.join(ph) + '.' if ph else f'Dữ liệu không ghi nghệ sĩ nào trực thuộc / ký hợp đồng với {X}.'
        c_rank = lambda L, other: _about(L, f'nghệ sĩ{(' khác' if other else '')} phát hành sản phẩm qua {X} (chỉ phát hành, không phải trực thuộc)', only_count)
    else:
        ph = [f'{label} {(_about(g, 'công ty', True) if only_count else name_list(g))}' for t, label in (('TRUC_THUOC', 'trực thuộc / ký hợp đồng với'), ('CONG_TAC_TAI', 'công tác tại')) for g in [[r for r in is_direct if r[0] == t]] if g]
        c_direct = f'{X} ' + '; '.join(ph) + '.' if ph else f'Dữ liệu không ghi {X} trực thuộc / ký hợp đồng với công ty nào.'
        c_rank = lambda L, other: f'{X} phát hành sản phẩm qua ' + (_about(L, 'hãng', True) if only_count else name_list(L)) + ' (chỉ phát hành, không phải trực thuộc)'
    if yn == 'hang_dia':
        primary, aux = (rank, [r for r in is_direct if r[2] not in {h[2] for h in rank}])
        tl = (('Có ' if is_subj else '') + c_rank(rank, False) + '.' if rank else f'Dữ liệu không ghi sản phẩm nào phát hành qua {X}.' if is_subj else f'Dữ liệu không ghi {X} phát hành sản phẩm qua hãng đĩa nào.') + (' Riêng phần trực thuộc: ' + c_direct if ph else '')
    else:
        primary, aux = (is_direct, rank_k)
        tl = c_direct + ((' Ngoài ra, ' if ph else ' Có ' if is_subj else ' ') + c_rank(rank_k, bool(ph)) + '.' if rank_k else '')
    reply = {'ids': [r[2] for r in primary + aux], 'so': len({r[2] for r in primary})}
    if form == 'co_khong':
        tl = ('Có. ' if primary else 'Không. ') + tl
        reply['co'] = bool(primary)
    return _result(tl, 'quan_he', thuc_the=ents, muc=_items(primary + aux), dap_an=reply, muc_do='ngan')
RANK_VERB = {'quan_quan': 'là quán quân', 'a_quan': 'là á quân', 'hang_ba': 'đạt hạng ba', 'top': 'vào top', 'giai_phu': 'đạt giải phụ'}

def _contest_list(rows, k=40):
    name_val = list(dict.fromkeys((orig(r[3]) + contest_of(r) for r in rows)))
    return ', '.join(name_val[:k]) + (f' và {len(name_val) - k} khác' if len(name_val) > k else '')

def answer_rank(qs, x, rows, h, ents):
    is_subj = D['node'][x]['type'] == 'CUOC_THI'
    dg = [r for r in rows if r[0] == 'DAT_GIAI_CUOC_THI' or (r[0] == 'DOAT_GIAI' and (is_subj or r[4] == 'CUOC_THI'))]
    if not dg:
        return None
    X = display_name(x)
    nh = RANK[h]
    rank_r = lambda r: r[6].get('thu_hang') if isinstance(r[6], dict) else None
    dup = [r for r in dg if rank_r(r) == h]
    other = [r for r in dg if rank_r(r) and rank_r(r) != h]
    unclear = [r for r in dg if not rank_r(r)]
    if dup:
        tl = f'{nh.capitalize()} của {X}: {name_list(dup)}.' if is_subj else f'{X} {RANK_VERB[h]} tại {name_list(dup)}.'
    else:
        tl = f'Dữ liệu không ghi rõ {nh} của {X}.' if is_subj else f'Dữ liệu không ghi {X} {RANK_VERB[h]} ở cuộc thi nào.'
        if other:
            tl += f' Thứ hạng khác có ghi: {_contest_list(other)}.'
        if unclear:
            tl += (f' Những người đạt giải tại {X} (nguồn không ghi thứ hạng): ' if is_subj else f' {X} đạt giải tại (nguồn không ghi thứ hạng): ') + _contest_list(unclear) + '.'
    return _result(tl, 'quan_he', thuc_the=ents, muc=_items(dup or dg), dap_an={'ids': [r[2] for r in dup], 'so': len({r[2] for r in dup})}, muc_do='ngan')

def answer_duet_count(qs, x, rows, ents):
    X = display_name(x)
    only_sc = _match('song ca|featuring|feat|góp giọng', qs) and (not _match('hát cùng|hát chung|hợp tác|kết hợp|biểu diễn', qs))
    primary = [r for r in rows if not _is_group_singing(r) and (r[0] == 'SONG_CA' or not only_sc)]
    aux = [r for r in rows if r not in primary]
    pv = 'song ca' if only_sc else 'song ca / hợp tác biểu diễn'
    n = len({r[2] for r in primary})
    m = len({r[2] for r in aux})
    tl = (f'{X} đã {pv} với {n} người' if primary else f'Mình chưa thấy ghi nhận {X} {pv} với ai') + (f' và hát chung trong tiết mục nhiều người với {m} người.' if aux else '.')
    return _result(tl, 'quan_he', thuc_the=ents, muc=_items(primary + aux), dap_an={'ids': [r[2] for r in primary], 'so': n})

def connection_meaning(x, y, qs=''):
    rate = D['node'].get(y, {}).get('type')
    fits = [k for k in MEANING if is_valid(x, k)]
    for k in fits:
        if any((r[2] == y for r in fetch(x, k))):
            return k
    same_type = [k for k in fits if any((D['node'].get(r[2], {}).get('type') == rate for r in fetch(x, k)))]
    if len(same_type) > 1 and qs:
        priority = ['nguoi_hat', 'tac_pham', 'hat_cung'] if re.search('(?i)(?<!\\w)(?:hát|trình bày|thể hiện|song ca)(?!\\w)', qs) else ['tac_gia', 'viet_cho'] if re.search('(?i)(?<!\\w)(?:của|sáng tác|viết|soạn|tác giả)(?!\\w)', qs) else []
        same_type = [k for k in priority if k in same_type] or same_type
    return same_type[0] if len(same_type) == 1 or qs else None

def shortest_path(a, b, max_=3):
    try:
        rs = D['q'](f"MATCH p = shortestPath((x:Entity {{node_id:$a}})-[*..{max_}]-(y:Entity {{node_id:$b}})) WHERE all(r IN relationships(p) WHERE type(r) <> 'HOP_TAC' AND coalesce(r.do_tin, '') <> 'yeu') AND none(n IN nodes(p)[1..-1] WHERE n.type = 'DONG_NHAC') RETURN [r IN relationships(p) | [startNode(r).name, type(r), endNode(r).name]] AS cs", a=a, b=b)
    except Exception:
        rs = None
    if not rs:
        return None
    return [(orig(x), t, orig(y)) for x, t, y in rs[0]['cs']]

def pair_query(a, b, qs='', yn=None):
    from app.nlu import constraint_matcher as CM
    rs = D['q']('MATCH (x:Entity {node_id:$a})-[e]-(y:Entity {node_id:$b}) RETURN type(e) AS t, startNode(e) = x AS ra, properties(e) AS p', a=a, b=b) or []
    typ = {t for t, _ in MEANING[yn][1]} if yn in MEANING else None
    consider = [r for r in rs if not typ or r['t'] in typ] or rs
    rb = CM.constraints_of(qs)

    def union(r):
        p = r['p'] or {}
        if rb.get('vai_tro') and p.get('vai_tro') is not None and (rb['vai_tro'] not in str(p['vai_tro'])):
            return False
        if rb.get('hang') and p.get('thu_hang') is not None and (p['thu_hang'] != rb['hang']):
            return False
        return True
    match_ = [r for r in consider if union(r)]
    return {'co': bool(match_), 'khop': match_, 'lech': [r for r in consider if not union(r)], 'canh': rs, 'duong': None if rs else shortest_path(a, b)}

def edge_sentence(a, b, r):
    from app.core import pipeline as PIPE
    from app.nlu import info_tiers as TIERS
    x, y = (a, b) if r['ra'] else (b, a)
    ct = TIERS.edge_details(r['t'], r['p'])
    label, rate = (PIPE.LABEL.get(r['t'], r['t'].lower()), display_name(y))
    ending = label.split()[-1] if label else ''
    if ending and rate.lower().startswith(ending.lower() + ' '):
        label = label[:-len(ending)].strip()
    return f'{display_name(x)} {label} {rate}' + (f' ({ct})' if ct else '')

def _pair_detail_lines(a, b, rs):
    from app.core import pipeline as PIPE_
    dl_ = PIPE_.pair_details(a, b, rs)
    return (' ' + ' '.join(dl_)) if dl_ else ''


def _key_edges(key):
    from app.nlu import relation_catalog as CAT_
    e_ = CAT_.CATALOG.get(CAT_.base_key(key) or '') or {}
    return [{'t': p_[0][0], 'ra': True, 'p': {}} for p_ in e_.get('duong') or [] if len(p_) == 1]


def answer_pair(qs, ids, yn, ents):
    a, b = (ids[0], ids[1])
    kq = pair_query(a, b, qs, yn)
    if kq['co']:
        dl_ = _pair_detail_lines(a, b, [{'t': r['t'], 'ra': r['ra'], 'p': r.get('p') or {}} for r in kq['khop'][:3]])
        return _result('Có. ' + '; '.join((edge_sentence(a, b, r) for r in kq['khop'][:3])) + '.' + dl_, 'quan_he', thuc_the=ents, dap_an={'co': True})
    if kq['lech']:
        return _result('Không. Thực tế: ' + '; '.join((edge_sentence(a, b, r) for r in kq['lech'][:3])) + '.', 'quan_he', thuc_the=ents, dap_an={'co': False})
    return None

def _split_values(v):
    return [x for x in re.split('\\s*(?:,|;|\\bvà\\b)\\s*', re.sub('<[^>]+>', '', str(v))) if x.strip()]
NO_PAIR = {'hat_cung': 'không song ca hay hát chung với nhau', 'gia_dinh': 'không phải người thân của nhau', 'hoc_tro': 'không có quan hệ thầy – trò', 'thay': 'không có quan hệ thầy – trò', 'nhom': 'không cùng nhóm nhạc', 'viet_cho': 'không viết bài cho nhau', 'tac_gia': 'không viết bài cho nhau', 'dong_nghiep': 'không có quan hệ làm việc trực tiếp nào với nhau'}

def _one(qs, ids, yn, form, llm_ok, cands=()):
    if form in ('chung', 'so_sanh', 'noi') and len(ids) < 2:
        form = 'liet_ke'
    if not yn and (not cands) and (len(ids) == 1) and matched_attributes(ids[0], qs) and (form not in ('gioi_thieu', 'co_khong')):
        yn = 'tieu_su'
    if yn not in ATTRIBUTE:
        yn = pick_meaning(ids[0], [y for y in [yn, *cands] if y]) or (yn if yn in MEANING and is_valid(ids[0], yn) else None)
    x = ids[0]
    X = display_name(x)
    ents = [_entity(i) for i in ids]
    nd = D['node'][x]
    if form == 'co_khong' and len(ids) >= 2 and (yn is None or yn in MEANING):
        r_pair = answer_pair(qs, ids, yn, ents)
        if r_pair:
            return r_pair
    if form == 'noi' and len(ids) >= 2:
        return D['cu_ask'](qs, 'duong_noi', ids[:2])
    tt = D['TT'].get(x, {})
    if yn in TT_YN and (not valid_attribute(x, yn)):
        yn = next((y for y in cands if y != yn and (y in TT_YN and valid_attribute(x, y) or (y in MEANING and is_valid(x, y)))), None)
        if yn in MEANING:
            return _one(qs, ids, yn, form, llm_ok, ())
    if yn in TT_YN and yn != 'tieu_su':
        return answer_attribute(qs, x, yn, form, llm_ok, ents)
    if form == 'co_khong' and (not yn) and (len(ids) == 1):
        job = tt.get('nghe_nghiep') or describe(x)['mo_ta']
        contract = f', hoạt động {tt['nam_hoat_dong']}' if tt.get('nam_hoat_dong') else ''
        tmpl = f'Có. {orig(nd['name'])} là {job}{contract}.'
        doans = find_passage(x, qs, 'tieu_su', 2)
        tl, _ = write(qs, X, "câu hỏi có/không về hoạt động của nghệ sĩ; câu đầu phải là 'Có.' hoặc 'Không.'", [tmpl], doans, llm_ok, tmpl)
        return _result(tl, 'gioi_thieu', thuc_the=ents, dap_an={'co': True})
    if not yn and len(ids) >= 2 and (form == 'co_khong'):
        yn = connection_meaning(ids[0], ids[1], qs)
        if yn:
            return _one(qs, ids, yn, form, llm_ok, ())
    if not yn and len(ids) >= 2:
        return D['cu_ask'](qs, 'duong_noi', ids[:2])
    if not yn or yn == 'tieu_su':
        kh = matched_attributes(x, qs)
        if kh and form != 'gioi_thieu':
            facts = [f'{k.capitalize()} của {orig(nd['name'])}' + (f' ({len(_split_values(v))} người / mục)' if form == 'dem' and len(_split_values(v)) > 1 else '') + f': {v}' for k, v in kh.items()]
            doans = find_passage(x, qs, None, 2)
            tl, _ = write(qs, X, ', '.join(kh) + f' của {orig(nd['name'])}', facts, doans, llm_ok, '; '.join(facts) + '.')
            return _result(tl, 'thuoc_tinh', thuc_the=ents, dap_an={'gia_tri': kh})
        if llm_ok and (not yn) and (form in ('liet_ke', 'dem')) and re.search('(?i)những ai|\\bai\\b|\\bnào\\b|bao nhiêu|mấy', qs):
            rows_c = text2cypher(qs, ids)
            if rows_c:
                name_ = list(dict.fromkeys((orig(r['name']) for r in rows_c)))
                tl = (f'Có {len(name_)} kết quả: ' if form == 'dem' or len(name_) > 1 else '') + ', '.join(name_[:12]) + (f' và {len(name_) - 12} khác.' if len(name_) > 12 else '.')
                return _result(tl, 'text2cypher', thuc_the=ents, muc=[{'id': r.get('id'), 'ten': r['name'], 'phu': []} for r in rows_c if r.get('id')][:60], dap_an={'ids': [r.get('id') for r in rows_c if r.get('id')], 'so': len(name_)})
        doans = find_passage(x, qs, 'tieu_su', 4) if yn == 'tieu_su' or form != 'gioi_thieu' else []
        if doans and form != 'gioi_thieu':
            tmpl = doans[0][1][:500].rsplit(' ', 1)[0] + '…'
            ib = [f'{k.capitalize()}: {v}' for k, v in list(all_attributes(x).items())[:14]]
            tl, _ = write(qs, X, TT_YN['tieu_su'][0] + ' – chỉ điều câu hỏi nhắc tới', ib, doans, llm_ok, tmpl)
            return _result(tl, 'tieu_su', thuc_the=ents, nguon_doan=[m for m, _ in doans])
        return introduce(qs, x, llm_ok, ents)
    if yn in ('cong_ty', 'hang_dia') and len(ids) == 1:
        return answer_company(qs, x, yn, form, ents)
    rows = fetch(x, yn)
    h = asked_rank(qs) if yn in ('giai', 'cuoc_thi') and len(ids) == 1 else None
    if h:
        r_ = answer_rank(qs, x, rows + (fetch(x, 'giai') if yn == 'cuoc_thi' else []), h, ents)
        if r_:
            return r_
    if yn == 'hat_cung' and form == 'dem' and (len(ids) == 1) and rows:
        return answer_duet_count(qs, x, rows, ents)
    if yn == 'giai' and re.search('đề cử', qs, re.I) and (not re.search('đoạt|giành|thắng|nhận', qs, re.I)):
        win = [r for r in rows if r[0] == 'DOAT_GIAI']
        rows = [('DE_CU_GIAI', r[1], r[2], r[3], r[4], award_details(r[6], only_nominate=True) if r[0] == 'DOAT_GIAI' else r[5], r[6]) for r in rows if r[0] == 'DE_CU_GIAI' or (r[0] == 'DOAT_GIAI' and '"đề cử"' in (r[6] or ''))]
        if not rows and win:
            return _result(f'Dữ liệu chưa ghi lần được đề cử nào của {X}. Các giải {X} đã đoạt: {name_list(win)}.', 'quan_he', thuc_the=ents, muc=_items(win), dap_an={'ids': [r[2] for r in win], 'so': len(win)})
    elif yn == 'giai' and re.search('đoạt|giành|thắng|nhận', qs, re.I):
        rows = [r for r in rows if r[0] in ('DOAT_GIAI', 'DAT_GIAI_CUOC_THI')]
    elif yn == 'viet_cho' and len(ids) == 1 and RE_ASK_SONG.search(RE_VP_PENDING.sub(' cho ', qs)) and (target_type(qs, find_mentions(qs)) != {'NGUOI', 'NHOM_NHAC'}):
        track = composed_songs(rows)
        if track:
            if form == 'dem':
                tl = f'{X} sáng tác **{len(track)} bài** có trong dữ liệu: {', '.join(track[:40])}' + (f' và {len(track) - 40} bài khác' if len(track) > 40 else '') + '.'
            else:
                tl = f'Các bài {X} sáng tác ({len(track)} bài):\n' + '\n'.join((f'• {b}' for b in track[:60])) + (f'\n… và {len(track) - 60} bài khác.' if len(track) > 60 else '')
            return _result(tl, 'quan_he', thuc_the=ents, dap_an={'ten': track, 'so': len(track)})
    elif yn == 'cuoc_thi' and re.search('đạt giải|đoạt|giành|thắng|quán quân|á quân|vô địch|xếp hạng|đạt hạng', qs, re.I):
        rows = [r for r in rows if r[0] == 'DAT_GIAI_CUOC_THI'] or rows
    elif yn in ('tac_pham', 'nguoi_hat') and len(ids) >= 2 and (form in ('liet_ke', 'dem')) and (D['node'].get(ids[1], {}).get('type') == 'NGUOI') and (D['node'][x]['type'] == 'NGUOI'):
        y = ids[1]
        Y = display_name(y)
        rows_y = fetch(y, 'viet_cho')
        of_y = {strip_accents(canon(t)) for t in composed_songs(rows_y)}
        for_x = [t.strip() for r in rows_y if r[0] == 'SANG_TAC' and r[2] == x for t in re.split(',(?![^(«]*[)»])', re.split(';', r[5] or '')[0]) if t.strip()]
        track = list(dict.fromkeys(for_x + [orig(r[3]) for r in rows if strip_accents(canon(orig(r[3]))) in of_y]))
        if track:
            tl = f'{X} trình bày **{len(track)} bài** của {Y}: {', '.join(track[:60])}' + (f' và {len(track) - 60} bài khác' if len(track) > 60 else '') + '.'
        else:
            tl = f'Không có bài nào của {Y} trong các bài {X} trình bày.'
        return _result(tl, 'quan_he', thuc_the=ents, dap_an={'ten': track, 'so': len(track)})
    if yn == 'viet_cho' and len(ids) == 1:
        ld_ = target_type(qs, find_mentions(qs))
        rows_ = [r for r in rows if r[4] in ld_] if ld_ else rows
        rows = rows_ or rows
    reply = {'ids': [r[2] for r in rows], 'so': len({r[2] for r in rows})}
    if form in ('chung', 'co_khong', 'so_sanh') and len(ids) >= 2:
        y = ids[1]
        Y = display_name(y)
        rows_y = fetch(y, yn)
        if form == 'chung':
            intersect = [r for r in rows if r[2] in {s[2] for s in rows_y}]
            tl = f'{NAME_MEANING[yn].capitalize()} chung của {X} và {Y}: {name_list(intersect)}.' if intersect else f'Dữ liệu không ghi {NAME_MEANING[yn]} chung của {X} và {Y}.'
            return _result(tl, 'quan_he', thuc_the=ents, muc=_items(intersect), dap_an={'ids': [r[2] for r in intersect], 'so': len(intersect)})
        if form == 'so_sanh':
            if yn == 'hat_cung':
                rows, rows_y = ([r for r in rows if not _is_group_singing(r)], [r for r in rows_y if not _is_group_singing(r)])
            a, b = (len({r[2] for r in rows}), len({r[2] for r in rows_y}))
            further = X if a > b else Y if b > a else None
            tl = f'{X}: {a} {NAME_MEANING[yn]}; {Y}: {b}. ' + (f'{further} nhiều hơn.' if further else 'Hai bên bằng nhau.')
            return _result(tl, 'quan_he', thuc_the=ents, dap_an={'so': max(a, b), 'ids': [ids[0] if a >= b else ids[1]]})
        hit = [r for r in rows if r[2] == y]
        if hit:
            r0 = hit[0]
            return _result(f'Có. {X} {HF_LABEL.get(_form(r0)) or VERB[r0[0], r0[1]]} {Y}' + (f' («{r0[5]}»).' if r0[5] else '.') + _pair_detail_lines(x, y, _key_edges(yn)), 'quan_he', thuc_the=ents, dap_an={'co': True})
        from app.nlu import relation_catalog as CAT_
        from app.retrieval import catalog_query as CQ_
        alt_ = CQ_.confirm(CAT_.base_key(yn), x, y) if CAT_.base_key(yn) else None
        if alt_:
            from app.core.catalog_answers import performance_note as PN_
            via_ = [n_ for v in alt_['via'] for m in v['mid'] if m[1] for n_ in [PN_(m[1], D['node'].get(y, {}).get('name'))] if n_]
            return _result(f'Có. {X} {CAT_.WORDING.get(CAT_.base_key(yn), ("có liên hệ với",))[0]} {Y}' + (f' ({"; ".join(dict.fromkeys(via_))}).' if via_ else '.') + _pair_detail_lines(x, y, _key_edges(yn)),
                           'quan_he', thuc_the=ents, dap_an={'co': True})
        weak_ = CQ_.confirm(CAT_.base_key(yn), x, y, chi_cao=False) if CAT_.base_key(yn) else None
        if weak_:
            via_ = [orig(m[1]) for v in weak_['via'] for m in v['mid'] if m[1]]
            return _result(f'Chưa xác nhận được. {X} có biểu diễn tiết mục {", ".join(dict.fromkeys(via_))}, nhưng việc tiết mục này là bài {Y} mới chỉ dựa vào trùng tên, chưa đủ bằng chứng.',
                           'quan_he', thuc_the=ents, dap_an={'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'do_tin_cay': 'thap'})
        real_ = list(dict.fromkeys((orig(r[3]) for r in rows)))
        add_ = f' {NAME_MEANING[yn][:1].upper() + NAME_MEANING[yn][1:]} của {X}: {', '.join(real_[:8])}' + (f' và {len(real_) - 8} khác' if len(real_) > 8 else '') + '.' if real_ else ''
        if D['node'][x]['type'] in ('NGUOI', 'NHOM_NHAC') and D['node'][y]['type'] in ('NGUOI', 'NHOM_NHAC') and (yn in NO_PAIR):
            return _result(f'Không. {X} và {Y} {NO_PAIR[yn]}.' + add_, 'quan_he', thuc_the=ents, dap_an={'co': False})
        return _result(f'Không. {Y} không phải {NAME_MEANING[yn]} của {X}.' + add_, 'quan_he', thuc_the=ents, dap_an={'co': False})
    if not rows:
        return _result(f'Có thông tin về {X} nhưng chưa có dữ liệu về {NAME_MEANING[yn]}.' if form != 'co_khong' else f'Không. Dữ liệu chưa ghi {NAME_MEANING[yn]} của {X}.', 'quan_he', thuc_the=ents, dap_an={'ids': [], 'so': 0, 'co': False})
    if form == 'dem':
        team = len({(r[0], r[1]) for r in rows})
        tl = list_sentence(x, rows, only_count=True)
        if team > 1:
            tl = f'Tổng cộng {reply['so']} {NAME_MEANING[yn]} của {X}: ' + tl[len(X) + 1:]
        return _result(tl, 'quan_he', thuc_the=ents, muc=_items(rows), dap_an=reply)
    tl = list_sentence(x, rows)
    if form == 'co_khong':
        tl = 'Có. ' + tl
        reply['co'] = True
    elif llm_ok and nd['type'] in ('NGUOI', 'NHOM_NHAC', 'BAI_HAT', 'ALBUM'):
        facts = [f'{orig(D['node'][x]['name'])} {HF_LABEL.get(_form(r)) or VERB[r[0], r[1]]} {orig(r[3])}' + ((f' ({r[5]})' if r[0] in AWARD_REL else f' (bài «{r[5]}»)') if r[5] else '') for r in rows[:25]]
        if len(rows) > 25:
            facts.append(f'Tổng cộng {reply['so']} mục; trên đây là 25 mục tiêu biểu nhất.')
        doans = find_passage(x, qs, None, 2, more=' '.join((orig(r[3]) for r in rows[:6])))
        tl, _ = write(qs, X, NAME_MEANING[yn] + f' của {orig(nd['name'])}', facts, doans, llm_ok, tl, needs_name=[r[3] for r in rows[:6]])
    return _result(tl, 'quan_he', thuc_the=ents, muc=_items(rows), dap_an=reply, muc_do='ngan')
