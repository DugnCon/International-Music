import math
import re

from app.core import dialogue as DLG

D = DLG.D
_CACHE = DLG.LRU(3000)
SCORE_AMBIG = 0.9
JOIN_NAME = {'va', 'voi', 'cho', 'cua', 'ca', 'lan', 'hay', 'hoac', 'giua'}
TYPE_PERSON = ('NGUOI', 'NHOM_NHAC')


def _degree(i):
    if '_bac' not in D:
        D['_bac'] = {r['id']: r['c'] for r in D['q']('MATCH (n:Entity) RETURN n.node_id AS id, COUNT { (n)--() } AS c')}
    return D['_bac'].get(i, 0)


def _fuzzy_index():
    if '_nt_mo' not in D:
        theo = {}
        for k, ids in D['khong'].items():
            ids_ = [i for i in ids if D['node'].get(i, {}).get('type') in TYPE_PERSON]
            if ids_ and len(k.replace(' ', '')) >= 4:
                theo.setdefault(len(k.split()), {})[k] = ids_
        D['_nt_mo'] = {n: (list(d), d) for n, d in theo.items()}
    return D['_nt_mo']


def fuzzy_ok(key):
    tk = key.split()
    if len(tk) == 1:
        return len(tk[0]) >= 8
    return len(key.replace(' ', '')) >= 6


def _STOP_KD():
    if '_nt_stop' not in D:
        D['_nt_stop'] = {DLG.strip_accents(w) for w in DLG.STOP}
    return D['_nt_stop']


RE_VI_MARK = re.compile('[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]', re.I)
LATIN_MIN = 4
LATIN_MAX_DIST = 2


# dấu CHỈ tiếng Việt dùng (ă, ơ, ư, đ, dấu nặng / hỏi, …): é, è, ê, á, ó, ü… cũng có trong tên Âu (Beyoncé, Céline Dion, Sinéad O'Connor)
RE_VI_ONLY = re.compile('[ăằắẳẵặầấẩẫậđềếểễệồốổỗộơờớởỡợưừứửữựảẻỉỏủỷạẹịọụỵẽĩũỹỳ]', re.I)


def is_latin_name(i):
    if DLG.INTL:   # quốc tế: tên có é / á… vẫn là tên Latin (trước đây «Beyoncé» bị coi là tên Việt nên «Biyonce» không được sửa lỗi gõ)
        return not RE_VI_ONLY.search(DLG.orig(D['node'].get(i, {}).get('name') or ''))
    return not RE_VI_MARK.search(DLG.orig(D['node'].get(i, {}).get('name') or ''))


def _trigrams(k):
    s = f'  {k} '
    return {s[j:j + 3] for j in range(len(s) - 2)}


def _trigram_index():
    if '_nt_tri' not in D:
        idx = {}
        for n, (keys, _) in _fuzzy_index().items():
            for k in keys:
                for g in _trigrams(k):
                    idx.setdefault(g, set()).add(k)
        D['_nt_tri'] = idx
    return D['_nt_tri']


def _name_heads():
    """English domain: first word of each multi-word artist key → 3-letter prefixes of the words that follow it in such names
    ("the" → {"bea", "rol", "who", …}). A function-word-looking first word (the, la, can) that starts a known name is kept."""
    if '_nt_heads' not in D:
        h = {}
        for k, ids in D['khong'].items():
            tk = k.split()
            if len(tk) >= 2 and any(D['node'].get(i, {}).get('type') in TYPE_PERSON for i in ids):
                h.setdefault(tk[0], set()).update(t[:3] for t in tk[1:])
        D['_nt_heads'] = h
    return D['_nt_heads']


def starts_name(tokens):
    """True (English domain only) when tokens[0] begins a known multi-word artist name and a later token fits that name."""
    if not DLG.INTL or len(tokens) < 2:
        return False
    nxt = _name_heads().get(DLG.strip_accents(tokens[0]))
    return bool(nxt) and any(DLG.strip_accents(t)[:3] in nxt for t in tokens[1:])


def partial_token_ids(tok):
    """Chỉ mục tên rút gọn: nghệ sĩ / nhóm có `tok` (đã bỏ dấu) là MỘT CHỮ trong tên hoặc bí danh (theo own_token)."""
    tok = DLG.strip_accents(DLG.canon(tok))
    if len(tok) < 3 or tok in DLG.STOP or (tok in _STOP_KD() and not DLG.licensed(tok)):
        return []
    cache = D.setdefault('_nt_partial', {})
    if tok not in cache:
        cache[tok] = [i for i in D['tokk'].get(tok, ()) if D['node'].get(i, {}).get('type') in TYPE_PERSON and own_token(i, tok)]
    return cache[tok]


def accent_clash_license(text):
    """Đợt O (chỉ quốc tế, cờ INTL_TRUNG_DAU, mặc định bật): chữ KHÔNG dấu, viết hoa, đứng riêng (hai bên không phải chữ viết hoa khác),
    chỉ trùng từ dừng tiếng Việt SAU KHI BỎ DẤU («Tim» ≡ «tìm», «May» ≡ «mấy», «Nam» ≡ «năm») và là MỘT CHỮ trong tên nghệ sĩ / nhóm có thật
    → là tên, không phải từ dừng, khi: câu được gõ CÓ DẤU (người gõ có dấu thì viết «tìm» chứ không viết «Tim»), hoặc cả câu chỉ có chữ đó.
    Trả các khoá canon, gộp vào NAME_LICENSE (bare_tokens / _find_mentions / partial_token_ids / is_common_word đã tôn trọng giấy phép này).
    Câu gõ không dấu («tim bai hat cua Adele») giữ nguyên cách đọc từ dừng."""
    import os
    if not DLG.INTL or not text or os.environ.get('INTL_TRUNG_DAU', '1') == '0':
        return frozenset()
    words = list(re.finditer(r"[^\W\d_]+(?:['\-][^\W\d_]+)*", text))
    if not words or not (len(words) == 1 or RE_VI_MARK.search(text)):
        return frozenset()
    stop_kd = _STOP_KD()

    def proper(w_):   # chữ viết hoa không phải từ dừng (từ dừng viết hoa đầu câu như «Còn», «Thế» không tính)
        k_ = DLG.canon(w_)
        return w_[:1].isupper() and k_ not in DLG.STOP and (DLG.has_accents(k_) or DLG.strip_accents(k_) not in stop_kd)

    out = set()
    for j, m in enumerate(words):
        w = m.group(0)
        if not w[:1].isupper() or DLG.has_accents(w) or w.isupper() and len(w) > 1 and len(words) > 1:
            continue
        k = DLG.canon(w)
        if len(k) < 3 or k in DLG.STOP or DLG.strip_accents(k) not in stop_kd:
            continue
        if any(proper(words[x].group(0)) for x in (j - 1, j + 1) if 0 <= x < len(words)):
            continue   # một phần của tên riêng nhiều chữ («Việt Nam», «Tim McGraw» – tên đủ đã được nhận theo đường khớp cả tên)
        if any(D['node'].get(i, {}).get('type') in TYPE_PERSON and own_token(i, k) for i in D['tokk'].get(k, ())):
            out.add(k)
    if out:
        from app.nlu import rule_trace as RT
        RT.hit('0.11', note=','.join(sorted(out)))
    return frozenset(out)


def edge_function_word(key):
    tk = DLG.canon(key).split()
    return len(tk) >= 2 and (tk[0] in DLG.STOP or DLG.strip_accents(tk[0]) in _STOP_KD()) and not starts_name(tk)


def fuzzy_scored(key):
    from rapidfuzz.distance import Levenshtein, OSA
    if edge_function_word(key):
        from app.nlu import rule_trace as RT
        RT.hit('0.5')
        return []
    accented_ = DLG.has_accents(key)
    key = DLG.strip_accents(DLG.canon(key))
    n = len(key.split())
    if n not in _fuzzy_index() or len(key.replace(' ', '')) < LATIN_MIN:
        return []
    if DLG.INTL and all(partial_token_ids(t) for t in key.split()):
        # đợt L: mỗi chữ đã TRÙNG ĐÚNG một chữ trong tên nghệ sĩ có thật («Taylor» ∈ Taylor Swift / Taylor Hawkins / James Taylor,
        # «Justin» ∈ Justin Bieber / Justin Timberlake) → đây là TÊN RÚT GỌN (mơ hồ), không phải lỗi gõ; sửa lỗi gõ chỉ khi
        # không có chữ khớp đúng (trước đây «Taylor» → «Tablo», «Justin» → «Justice» vì cách 2 lỗi)
        from app.nlu import rule_trace as RT
        RT.hit('0.9', note=key)
        return []
    keys, d = _fuzzy_index()[n]
    keyset = set(keys)
    grams = _trigrams(key)
    hits = {}
    for g in grams:
        for k in _trigram_index().get(g, ()):
            if k in keyset:
                hits[k] = hits.get(k, 0) + 1
    out = {}
    for k, shared in hits.items():
        if shared < max(1, len(grams) // 4):
            continue
        # đồ thị quốc tế: lỗi gõ hay gặp nhất là đảo hai chữ cạnh nhau («Shereen» / «Sheeran»): khoảng cách Damerau (OSA) tính đảo chữ là
        # một lỗi, Levenshtein tính hai → cùng ngưỡng LATIN_MAX_DIST nhưng nhận đúng lớp lỗi đảo chữ
        dist = (OSA.distance(key, k) if DLG.INTL else Levenshtein.distance(key, k))
        if dist == 0:
            continue
        for i in d[k]:
            latin = is_latin_name(i) and len(k.replace(' ', '')) >= LATIN_MIN
            if latin and accented_:
                from app.nlu import rule_trace as RT
                RT.hit('0.4')
                continue
            limit = LATIN_MAX_DIST if latin else (1 if fuzzy_ok(key) else 0)
            if DLG.INTL and latin and len(key.replace(' ', '')) <= 5:
                # quốc tế: ngưỡng sai theo độ dài (kiểu fuzziness AUTO: 3–5 chữ → 1 lỗi). Hai lỗi trên tên 4–5 chữ đổi hẳn tên
                # («John» → «JoJo», «Sean» → «Sia»); tên ngắn gõ sai một chữ vẫn nhận («Eminen» dài 6 vẫn được 2)
                limit = min(limit, 1)
            if dist <= limit and (i not in out or dist < out[i]):
                out[i] = dist
    return sorted(out.items(), key=lambda x: (x[1], -_degree(x[0])))


def fuzzy(key):
    sc = fuzzy_scored(key)
    if not sc:
        return []
    best = sc[0][1]
    ids = [i for i, dist in sc if dist == best]
    if len(ids) == 1:
        return ids
    ids.sort(key=lambda i: -_degree(i))
    return ids[:1] if _degree(ids[0]) >= 3 * max(1, _degree(ids[1])) else []


def fuzzy_options(key, k=3):
    return [i for i, _ in fuzzy_scored(key)[:k]]


def fuzzy_decision(key):
    sc = fuzzy_scored(key)
    if not sc:
        return None, []
    best = sc[0][1]
    top = [i for i, dist in sc if dist == best]
    sure = len(top) == 1 and (best == 1 or len(DLG.strip_accents(DLG.canon(key)).replace(' ', '')) >= 6) and (len(sc) == 1 or sc[1][1] > best)
    if not sure and len(top) > 1 and _degree(top[0]) >= 3 * max(1, max(_degree(i) for i in top[1:])) and best == 1:
        sure = True
    return (top[0] if sure else None), [i for i, _ in sc[:3]]


def own_token(i, token):
    kk = DLG.strip_accents(DLG.canon(token))
    n_ = D['node'].get(i, {})
    if n_.get('type') not in TYPE_PERSON:
        return True
    forms = [DLG.orig(n_.get('name') or '')] + [a_ for a_ in n_.get('aliases') or [] if isinstance(a_, str)]
    forms = [re.sub(r'\s*\([^)]*\)', '', f_) for f_ in forms]
    if DLG.INTL:
        forms += DLG.en_variants(forms, True)  # "acdc" is a whole form of AC/DC
    return any(kk in DLG.strip_accents(DLG.canon(f_)).split() for f_ in forms if len(f_.split()) <= 3)


def _scored(mention):
    uv = dict(DLG.candidates(mention))
    k = DLG.canon(mention)
    style = 'co_dau' if DLG.has_accents(mention) else 'khong_dau'
    if style == 'khong_dau':
        for i in D['khong'].get(DLG.strip_accents(k), ()):
            uv[i] = max(uv.get(i, 0), 1.0)
        tb = [DLG.strip_accents(w) for w in k.split() if w not in DLG.STOP]
        if tb:
            for i in set.intersection(*[D['tokk'].get(w, set()) for w in tb]):
                if i in uv:
                    uv[i] = max(uv[i], 0.85 if len(k.split()) == 1 else 0.8)
    if len(k.split()) == 1:
        n_uv = len(uv)
        uv = {i: v for i, v in uv.items() if own_token(i, k)}
        if len(uv) < n_uv:
            from app.nlu import rule_trace as RT
            RT.hit('0.3')
    function = any((t in DLG.STOP or DLG.strip_accents(t) in _STOP_KD()) and not w[:1].isupper() and not DLG.licensed(t) for t, w in zip(k.split(), mention.split()))
    if function and DLG.INTL and (starts_name(k.split()) or DLG.strip_accents(k) in D['khong']):
        function = False
    if (not uv or max(uv.values()) < 1.0) and not function:
        for i in (fuzzy(k) if len(k.split()) >= 2 or not uv else []):
            if uv.get(i, 0) < SCORE_AMBIG:
                uv[i] = SCORE_AMBIG
                style = 'mo'
    return sorted(uv.items(), key=lambda x: (-x[1], -D['node'][x[0]].get('pr', 0))), style


def _mix_loan(w):
    r = w[1:]
    return (w[:1].islower() and any(c.isupper() for c in r)) or (any(c.isupper() for c in r) and any(c.islower() for c in r))


def normalize_case(text):
    ws = re.findall(r'[^\W\d_]+', text or '')
    if not any(_mix_loan(w) for w in ws):
        return text
    return text.lower()


def title_messy(text):
    return re.sub(r'[^\W\d_]+', lambda m: m.group(0)[:1].upper() + m.group(0)[1:].lower() if _mix_loan(m.group(0)) else m.group(0), text)


def bare_tokens(text, done):
    out = []
    aux = {DLG.strip_accents(t) for m in done for t in DLG.canon(m['span']).split()}
    for mw in re.finditer(r'[\w\-]+', text):
        w = mw.group(0)
        k = DLG.canon(w)
        if len(k) < 3 or ((k in DLG.STOP or DLG.strip_accents(k) in _STOP_KD()) and not DLG.licensed(k)) or DLG.strip_accents(k) in aux:
            continue
        if not CASE_FOLD and not w[:1].isupper():
            continue
        if CASE_FOLD and not DLG.licensed(k) and (DLG.is_common_word(k) or (not DLG.has_accents(k) and DLG.strip_accents(k) in _common_kd())):
            from app.nlu import rule_trace as RT
            RT.hit('0.6')
            continue
        if not CASE_FOLD:
            initial = not text[:mw.start()].strip() or re.search(r'[.!?]\s*$', text[:mw.start()])
            if initial and RE_VI_MARK.search(w) and not any(c.isupper() for c in w[1:]):
                continue
        uv = [(i, s) for i, s in DLG.candidates(w) if D['node'].get(i, {}).get('type') in TYPE_PERSON and own_token(i, k)]
        if uv:
            out.append(_mention(w, uv[:12], 'khong_dau'))
    return out


def _is_place(x):
    from app.nlu import constraint_matcher as CM
    try:
        return CM._plain(x) in CM.value_index()['noi']
    except Exception:
        return False


def _common_kd():
    if '_common_kd' not in D:
        award, off = DLG._corpus_counts()
        D['_common_kd'] = {DLG.strip_accents(k) for k, v in award.items() if ' ' not in k and v >= 20 and v >= 0.5 * off.get(k, 0)}
    return D['_common_kd']


def upper_initials(text):
    """Từ gõ HOA toàn bộ 2–4 chữ là chữ đầu của tên nghệ sĩ («MJ»): ghi vào giấy phép tên (NAME_LICENSE) trước khi gập chữ thường, để
    abbreviations còn nhận ra sau bước gập (CASE_FOLD làm mất dấu hiệu viết hoa)."""
    vt = D.get('viet_tat_dau') or {}
    return frozenset(w.lower() for w in re.findall(r'(?<![\w.])[A-Z]{2,4}(?![\w.])', text) if w.lower() in vt)


def NORM_ABBREV():
    from app.nlu import text_normalizer as NORM
    return NORM.ABBREV


def abbreviations(text, done):
    out = []
    covered = ' '.join(DLG.strip_accents(DLG.canon(m['span'])) for m in done)
    for mw in re.finditer(r'[\w\-\.]+', text or ''):
        w_ = mw.group(0)
        if DLG.has_accents(w_) or (not re.search(r'[-.]', w_) and not w_.isupper() and (DLG.is_common_word(DLG.canon(w_)) or not DLG._outside_vocab(w_))):
            continue
        k = DLG.strip_accents(DLG.canon(re.sub(r'(?<=\w)[-.](?=\w)', '', w_)))
        ids = (D.get('viet_tat') or {}).get(k)
        if not ids and DLG.INTL and (w_.isupper() or k in DLG.NAME_LICENSE.get()) and 2 <= len(w_) <= 4 and w_.isalpha() \
                and w_.lower() not in _english_common() and w_.lower() not in NORM_ABBREV():
            ids = (D.get('viet_tat_dau') or {}).get(k)   # chữ đầu tên 2–4 từ (MJ): xem dialogue._intl_aliases
        if ids and f' {k} ' not in f' {covered} ':
            from app.nlu import rule_trace as RT
            RT.hit('0.2')
            out.append(_mention(mw.group(0), [(i, 1.0) for i in ids], 'khong_dau'))
    return out


RE_SENT_END = re.compile(r'(?<=[?!;])\s+|(?<=[^\W\d][.])\s+(?=\S)')


def _punct_names():
    """English domain: lower-cased graph names with a sentence mark inside ("panic! at the disco", "go! discs")."""
    if '_nt_punct' not in D:
        D['_nt_punct'] = sorted({f.lower() for n in D['node'].values() for f in [DLG.orig(n.get('name') or '')] + list(n.get('aliases') or [])
                                 if isinstance(f, str) and re.search(r'[?!;.]\s+\S', f)}, key=len, reverse=True)
    return D['_nt_punct']


def split_sentences(text):
    """Split at sentence ends, except (English domain) inside a known name that contains one ("Panic! at the Disco")."""
    if not DLG.INTL:
        return RE_SENT_END.split(text)
    low = text.lower()
    keep = [(m.start(), m.end()) for f in _punct_names() if f in low for m in re.finditer(re.escape(f), low)]
    out, a = [], 0
    for m in RE_SENT_END.finditer(text):
        if any(x <= m.start() < y for x, y in keep):
            continue
        out.append(text[a:m.start()])
        a = m.end()
    return out + [text[a:]]


_HIT_CACHE = {}


CASE_FOLD = True


def _restore_case(m, text, low):
    sp = m.get('span') or ''
    k = low.find(sp.lower())
    return {**m, 'span': text[k:k + len(sp)]} if k >= 0 else m


def recognize(text, ambig=True):
    from app.nlu import rule_trace as RT
    tl = DLG.title_license(text or '')
    if tl - DLG.TITLE_LICENSE.get():
        tok_ = DLG.TITLE_LICENSE.set(DLG.TITLE_LICENSE.get() | tl)
        try:
            return recognize(text, ambig)
        finally:
            DLG.TITLE_LICENSE.reset(tok_)
    if DLG.INTL:
        # name cues (capitals, quotes, music nouns) are read from the text as typed, before case folding loses them
        lic = (DLG.name_license(text or '') - noun_heads(text or '')) | noun_license(text or '') | upper_initials(text or '') | accent_clash_license(text or '')
        if lic - DLG.NAME_LICENSE.get():
            tok_ = DLG.NAME_LICENSE.set(DLG.NAME_LICENSE.get() | lic)
            try:
                return recognize(text, ambig)
            finally:
                DLG.NAME_LICENSE.reset(tok_)
    if CASE_FOLD:
        low = (text or '').lower()
        if low != (text or '') and len(low) == len(text or ''):
            return [_restore_case(m, text, low) for m in recognize(low, ambig)]
    k_ = (text or '', ambig, DLG.NAME_LICENSE.get(), DLG.TITLE_LICENSE.get())
    if k_ in _HIT_CACHE:
        for h in _HIT_CACHE[k_]:
            RT.hit(h['ma'], h.get('o'), h.get('y'), h.get('ghi'))
        return _recognize_impl(text, ambig)
    n0 = len(RT.hits())
    out = _recognize_impl(text, ambig)
    if len(_HIT_CACHE) > 5000:
        _HIT_CACHE.clear()
    _HIT_CACHE[k_] = RT.hits()[n0:]
    return out


def _recognize_impl(text, ambig=True):
    from app.nlu import rule_trace as RT
    text = text or ''
    ck = (text, ambig, DLG.NAME_LICENSE.get(), DLG.TITLE_LICENSE.get())
    v = _CACHE.get(ck)
    if v is not None:
        return v
    parts = [p_ for p_ in split_sentences(text) if p_.strip()]
    if len(parts) > 1:
        RT.hit('0.1')
        out, seen = [], set()
        for p_ in parts:
            for m in recognize(p_, ambig):
                k_ = DLG.strip_accents(DLG.canon(m['span']))
                if k_ not in seen:
                    seen.add(k_)
                    out.append(m)
        _CACHE.put(ck, out)
        return out
    var = [text] + ([text.lower(), title_messy(text)] if normalize_case(text) != text else [])
    merge = []
    for t in var:
        out = []
        for m in DLG.find_mentions(t):
            uv, style = _scored(m)
            if uv:
                out.append(_mention(m, uv, style))
        merge += _fuzzy_extra(t, out) if ambig and len(t) <= 300 else out
        if ambig and len(t) <= 120:
            merge += bare_tokens(t, merge)
    merge += abbreviations(text, merge)
    out = _merge(text, merge)
    out = [m for m in (_drop_bare_stub(m, text) for m in out) if m.get('ids') and not _not_a_name(m, text)]
    out = _by_context(out)
    _CACHE.put(ck, out)
    return out


CONTEXT_MID = ['NHOM_NHAC', 'CUOC_THI', 'BAI_HAT', 'ALBUM', 'NGUOI', 'CONG_TY']


def _by_context(ms):
    """A name with several equally scored candidates ("Khánh Ngọc" 1936 / 1983) is settled by the other, already clear names of the
    same question: keep the only candidate linked to them in the graph (directly or through one group / contest / song / person).
    No link, or several linked candidates → stay ambiguous (ask back as before)."""
    clear = [m['id'] for m in ms if m.get('id')]
    if not clear or 'q' not in D:
        return ms
    out = []
    for m in ms:
        if m.get('id') or len(m.get('ids') or []) < 2:
            out.append(m)
            continue
        top = m['ids'][0][1]
        cands = [i for i, sc in m['ids'] if sc >= top - 1e-9 and i not in clear]
        if len(cands) < 2:
            out.append(m)
            continue
        rows = D['q']("MATCH (c:Entity)-[]-(o:Entity) WHERE c.node_id IN $cs AND o.node_id IN $os RETURN c.node_id AS c, count(*) AS k", cs=cands, os=clear) or []
        if not rows:
            rows = D['q']("MATCH (c:Entity)-[]-(x:Entity)-[]-(o:Entity) WHERE c.node_id IN $cs AND o.node_id IN $os AND x.type IN $mid AND NOT x.node_id IN $cs "
                          "RETURN c.node_id AS c, count(DISTINCT x) AS k", cs=cands, os=clear, mid=CONTEXT_MID) or []
        linked = [r['c'] for r in rows if r['k'] > 0]
        if len(set(linked)) == 1:
            from app.nlu import rule_trace as RT
            RT.hit('3.4', 'subject', note=f"{m['span']}→{linked[0]}")
            m = {**m, 'id': linked[0], 'ids': [x for x in m['ids'] if x[0] == linked[0]] + [x for x in m['ids'] if x[0] != linked[0]]}
        out.append(m)
    return out


def _not_a_name(m, text):
    """English domain: a one-word mention whose candidates are all artists but which reads as an ordinary / Vietnamese word."""
    if DLG.INTL and (dotted_word(m) or noun_partial(m)):
        return True
    return DLG.INTL and all(D['node'].get(i, {}).get('type') in TYPE_PERSON for i, _ in m['ids']) and DLG.vi_syllable_clash(m['span'], text)


# Từ thường tiếng Anh: mục viết thường (hoặc viết tắt viết hoa toàn bộ, «DJ») của từ điển hệ thống – KHÔNG phải danh sách tay. Dùng cho luật
# va chạm tên – danh từ (noun_partial): «idol» ⊂ Billy Idol, «band» ⊂ The Band, «label», «hit»… Thiếu từ điển thì chỉ còn danh từ loại (type_nouns).
EN_DICT_FILES = ('/usr/share/dict/american-english', '/usr/share/dict/british-english')
# từ đứng ngay sau một danh từ chung tiếng Việt (sở hữu / chỉ định / hỏi): «Idol của X», «band nào», «label riêng» → từ trước nó là danh từ đầu
# ngữ, không phải tên riêng (tên riêng không đi với «nào / này / đó»)
_RE_NOUN_HEAD_AFTER = re.compile(r'^\s*(?:của|nào|gì|này|đó|ấy|kia|riêng)(?!\w)', re.I)


def _english_common():
    if '_en_common' not in D:
        ws = set()
        for f in EN_DICT_FILES:
            try:
                with open(f, encoding='utf-8', errors='ignore') as fh:
                    for line in fh:
                        w = line.strip()
                        if w and "'" not in w and (w.islower() or (w.isupper() and len(w) <= 4)):
                            ws.add(w.lower())
            except OSError:
                continue
        D['_en_common'] = ws
    return D['_en_common']


def _domain_vocab():
    """Từ tiếng Anh mà CÂU HỎI của miền này dùng như từ thường – đọc từ dữ liệu cách nói (kho câu che loại đang nạp, dialogue.LEX,
    danh từ vai role_frame, ví dụ few-shot quốc tế), không ghi tay: «idol», «label», «fan», «producer», «genre», «hit», «imprint»…"""
    if '_vocab_mien' not in D:
        texts = []
        try:
            from app.nlu import role_frame as RF_
            texts += [t for ts in RF_._bank_loai().values() for t in ts]
            texts += [w for e in RF_.ROLE_KEYS.values() for ws in (e.get('danh_tu') or {}).values() for w in ws]
        except Exception:
            pass
        texts += [p_ for _, p_ in DLG.LEX]
        try:
            from app.nlu import fewshot_bank as FB_
            texts += [ex['cau'] for ex in FB_.NEW_INTL]
        except Exception:
            pass
        toks = {w for t in texts for w in re.findall(r'[a-z][a-z\-]{2,}', re.sub(r'\[[A-Z_0-9]+\]', ' ', str(t).lower()))}
        D['_vocab_mien'] = toks & _english_common()
    return D['_vocab_mien']


def is_role_noun(token):
    """Từ đơn là danh từ chung CỦA MIỀN HỎI: danh từ chỉ loại (type_nouns.LEX) hoặc từ tiếng Anh vừa là từ thường (từ điển hệ thống) vừa
    được dữ liệu cách nói dùng như từ thường (_domain_vocab). Từ điển một mình không đủ: «swift», «wonder», «cash» là từ thường nhưng câu
    hỏi chỉ dùng chúng làm họ tên («swift sinh năm nào») – không bị đọc thành danh từ."""
    from app.nlu import type_nouns as TN_
    if '_role_nouns' not in D:
        D['_role_nouns'] = {DLG.canon(w) for ws in TN_.LEX.values() for w in ws if ' ' not in w}
    t = DLG.canon(token or '')
    return t in D['_role_nouns'] or (len(t) >= 3 and t in _domain_vocab())


def _name_tokens():
    """Các từ (canon) nằm trong tên nhiều từ của nút người / nhóm / hãng – chỗ một danh từ chung có thể khớp một phần tên."""
    if '_name_tokens' not in D:
        D['_name_tokens'] = {t for n in D.get('node', {}).values() for t in DLG.canon(DLG.orig(n.get('name') or '')).split()
                             if len(DLG.canon(DLG.orig(n.get('name') or '')).split()) > 1}
    return D['_name_tokens']


def noun_license(text):
    """Dấu hiệu tên riêng, đọc trên câu NHƯ NGƯỜI DÙNG GÕ (trước khi recognize hạ chữ thường), cho danh từ chung là một phần tên nhiều từ:
    viết hoa («Còn Swift thì sao», «Swift ký với ai») hoặc có danh từ loại ngay trước («ca sĩ swift»); KHÔNG tính khi ngay sau là
    «của / nào / gì / này / đó / riêng» («Idol của X», «Band nào …»: danh từ đầu ngữ). Trả các khoá canon, gộp vào NAME_LICENSE
    (nên cũng vào khoá bộ nhớ đệm của nhận tên)."""
    if not DLG.INTL or not text:
        return frozenset()
    toks, out = _name_tokens(), set()
    from app.nlu import question_frame as QF
    for m in re.finditer(r"[^\s«»\"“”'(),;:?!.]+", text):
        w = m.group(0)
        k = DLG.canon(w)
        if not k or ' ' in k or k not in toks or not is_role_noun(k):
            continue
        if _RE_NOUN_HEAD_AFTER.match(text[m.end():]):
            continue
        if w[:1].isupper() or QF.type_noun_before(w, text[:m.end()]):
            out.add(k)
    return frozenset(out)


def noun_heads(text):
    """Danh từ chung (is_role_noun) đứng ngay trước «của / nào / gì / này / đó / riêng» trong câu gõ («Band nào …», «Label của X»): danh từ đầu
    ngữ, nên viết hoa đầu câu cũng không phải dấu hiệu tên riêng (bỏ khỏi NAME_LICENSE)."""
    if not DLG.INTL or not text:
        return frozenset()
    return frozenset(DLG.canon(m.group(0)) for m in re.finditer(r"[^\s«»\"“”'(),;:?!.]+", text)
                     if is_role_noun(m.group(0)) and _RE_NOUN_HEAD_AFTER.match(text[m.end():]))


def noun_partial(m, text=None):
    """Một từ là danh từ chung (is_role_noun: «idol», «label», «band», «producer» …) chỉ khớp MỘT PHẦN tên («Idol» ⊂ Billy Idol): đọc là danh
    từ, không phải tên – trừ khi câu gõ có dấu hiệu tên riêng (noun_license: viết hoa, danh từ loại đứng trước; không tính khi sau nó là
    «của / nào …»). Gõ đủ tên («Billy Idol», «The Band») là khớp cả tên, vẫn nhận. Một luật cho cả lớp va chạm tên – danh từ, không danh sách."""
    sp = DLG.canon(m.get('span') or '')
    if not sp or ' ' in sp:
        return False
    if not is_role_noun(sp) or DLG.licensed(sp):
        return False
    whole = lambda i: sp in {DLG.canon(DLG.orig(D['node'][i]['name']))} | {DLG.canon(a) for a in D['node'][i].get('aliases') or [] if isinstance(a, str)}
    return not any(whole(i) for i, _ in m.get('ids') or [] if i in D['node'])


def dotted_word(m):
    """Tên viết tắt có dấu chấm (T.O.P, M.I.A, N.W.A) chỉ là tên khi câu gõ có dấu chấm; một từ không chấm trùng chữ («Top 5 …», «mia»)
    là từ thường. Áp cho mọi đường nhận tên (khớp đúng, mờ, viết tắt)."""
    sp = (m.get('span') or '').strip()
    if not sp or '.' in sp or ' ' in sp or (sp.isupper() and len(sp) > 1):   # «NWA», «TOP» viết hoa toàn bộ vẫn là tên
        return False
    names = [DLG.orig(D['node'][i]['name']) for i, _ in m.get('ids') or [] if i in D['node']]
    return bool(names) and all(DLG.RE_DOTTED_NAME.fullmatch(n or '') for n in names)


def _exact_unique_title(m, text, k):
    """A one-word work title without a cue (quote / «bài», «ca khúc», «album» before it) is still read as the work when the question
    writes it exactly as the title and the key names only that work (dialogue.title_license, read from the text as typed)."""
    return DLG.canon(m['span']) in DLG.TITLE_LICENSE.get()


def _drop_bare_stub(m, text):
    if len(m['span'].split()) > 1 or not any(str(i).startswith('bai:') for i, _ in m['ids']):
        return m
    from app.nlu import question_frame as QF
    k = text.find(m['span'])
    quoted = k > 0 and text[k - 1] in '«"“\''
    if quoted or QF.type_noun_before(m['span'], text) or _exact_unique_title(m, text, k):
        return m
    keep = [(i, s) for i, s in m['ids'] if not str(i).startswith('bai:')]
    return {**m, 'ids': keep, 'id': m.get('id') if m.get('id') in {i for i, _ in keep} else (keep[0][0] if len(keep) == 1 else None)}


def _merge(text, ms):
    kb = lambda m: DLG.strip_accents(DLG.canon(m['span']))
    ms = sorted(ms, key=lambda m: (-len(kb(m)), -(m['ids'][0][1] if m['ids'] else 0)))
    retain = []
    for m in ms:
        k = kb(m)
        if any(k == kb(x) or f' {k} ' in f' {kb(x)} ' for x in retain):
            continue
        retain.append(m)
    tb = DLG.strip_accents(DLG.canon(text))
    return sorted(retain, key=lambda m: tb.find(kb(m)))


_SURNAME = {}


def _surname_people(tok):
    """Người có HỌ (từ cuối tên) đúng bằng tok, bậc ≥ 3, sắp theo bậc giảm dần."""
    if not _SURNAME:
        for i, n in D['node'].items():
            if n.get('type') == 'NGUOI':
                w = re.sub(r'\s*\([^)]*\)\s*$', '', DLG.orig(n.get('name') or '')).split()
                if len(w) >= 2:
                    _SURNAME.setdefault(DLG.strip_accents(w[-1].lower()), []).append(i)
        _SURNAME['__'] = []
    return sorted((i for i in _SURNAME.get(DLG.strip_accents((tok or '').lower()), []) if _degree(i) >= 3), key=lambda i: -_degree(i))


def _surname_vs_group(m, uv, clear):
    """«Jackson / Smith …»: một từ trần trùng HỌ của nghệ sĩ và lõi tên một nhóm («The Jacksons», «The Smiths») – không chọn thẳng nhóm,
    đưa cả nhóm lẫn những người mang họ đó vào nhánh mơ hồ (lọc theo loại được hỏi / hỏi lại)."""
    if not DLG.INTL or not clear or D['node'].get(clear, {}).get('type') != 'NHOM_NHAC' or len((m or '').split()) != 1:
        return None
    core = DLG.strip_accents(re.sub(r'^the\s+', '', DLG.orig(D['node'][clear].get('name') or '').lower()))
    tok = DLG.strip_accents((m or '').lower())
    if core not in (tok, tok + 's', tok + 'es'):
        return None
    ppl = _surname_people(tok)
    if not ppl:
        return None
    return [clear] + ppl[:4]


def _mention(m, uv, style):
    top = uv[0][1]
    same = [i for i, s in uv if s >= top - 1e-9]
    person = [i for i in same if D['node'].get(i, {}).get('type') in TYPE_PERSON]
    if len(person) == 1 and len(same) > 1 and all(D['node'].get(i, {}).get('type') not in TYPE_PERSON for i in same if i != person[0]) and _degree(person[0]) >= 3:
        same = person + [i for i in same if i != person[0]]
        clear = person[0]
    else:
        clear = same[0] if len(same) == 1 or _degree(same[0]) >= 3 * max(1, max(_degree(i) for i in same[1:])) else None
    amb_ = _surname_vs_group(m, uv, clear)
    if amb_:
        top_ = uv[0][1]
        uv = [(i, top_) for i in amb_] + [(i, sc) for i, sc in uv if i not in amb_]
        clear = None
    return {'span': m, 'ids': uv, 'kieu': style, 'id': clear}


def _fuzzy_extra(text, done):
    ms_ = list(re.finditer(r'[\w\-]+', text))
    w = [m.group(0) for m in ms_]
    wb = [DLG.strip_accents(DLG.canon(x)) for x in w]
    position = []
    for m in done:
        tk = DLG.strip_accents(DLG.canon(m['span'])).split()
        vt = next((set(range(i, i + len(tk))) for i in range(len(wb) - len(tk) + 1) if wb[i:i + len(tk)] == tk), set())
        position.append(vt)
    sure = set().union(*[vt for m, vt in zip(done, position) if len(vt) >= 2]) if done else set()
    one = set().union(*[vt for m, vt in zip(done, position) if len(vt) == 1]) if done else set()
    qh = set()
    for _, p_ in DLG.LEX:
        try:
            for m_ in re.finditer(p_, text.lower()):
                if ' ' in m_.group(0).strip():
                    qh.update(DLG.canon(m_.group(0)).split())
        except re.error:
            pass
    more = []
    for L in (4, 3, 2, 1):
        for i in range(len(w) - L + 1):
            scope = set(range(i, i + L))
            if scope & sure or (L == 1 and scope & one):
                continue
            tk = [DLG.canon(x) for x in w[i:i + L]]
            if all(t in DLG.STOP for t in tk) or any(t in qh for t in tk):
                continue
            mix = all(x[:1].isupper() or (CASE_FOLD and DLG._outside_vocab(x) and (L >= 2 or (len(x) >= 4 and not DLG.is_common_word(DLG.canon(x)) and not _is_place(x)))) for x in w[i:i + L])
            before = text[ms_[i - 1].end():ms_[i].start()] if i else ''
            concat = not i or ',' in before or DLG.strip_accents(w[i - 1].lower()) in JOIN_NAME
            if any((t in DLG.STOP or (DLG.strip_accents(t) in _STOP_KD() and not (CASE_FOLD and DLG.has_accents(t)))) and not w[j][:1].isupper()
                   and not (DLG.INTL and (DLG.licensed(t) or (j == i and starts_name(tk)))) for t, j in zip(tk, range(i, i + L))):
                continue
            if L == 1:
                if not mix or DLG.is_common_word(tk[0]) or tk[0] in D['full']:
                    continue
            else:
                if not (mix or concat):
                    continue
                if not mix and not any(t not in DLG.STOP and (t in D['tok'] or DLG.strip_accents(t) in D['tokk']) for t in tk):
                    continue
            matching = [x for x in (D['full'].get(' '.join(tk), set()) | D['khong'].get(DLG.strip_accents(' '.join(tk)), set())) if D['node'].get(x, {}).get('type') in TYPE_PERSON]
            if matching and L >= 2:
                more.append((i, _mention(' '.join(w[i:i + L]), [(x, 1.0) for x in matching], 'co_dau' if DLG.has_accents(' '.join(tk)) else 'khong_dau'), scope))
                sure |= scope
                continue
            if matching:
                continue
            ids = fuzzy(' '.join(tk))
            if ids:
                more.append((i, _mention(' '.join(w[i:i + L]), [(x, SCORE_AMBIG) for x in ids], 'mo'), scope))
                sure |= scope
    retain = [(min(vt) if vt else 10 ** 6, m) for m, vt in zip(done, position) if not any(vt & p for _, _, p in more)]
    return [m for _, m in sorted(retain + [(i, m) for i, m, _ in more], key=lambda x: x[0])]


def named_ids(text, typ=None, only_clear=True):
    out = []
    for m in recognize(text):
        ids = [m['id']] if m['id'] else ([] if only_clear else [i for i, _ in m['ids'][:1]])
        for i in ids:
            if i and (typ is None or D['node'].get(i, {}).get('type') in typ) and i not in out:
                out.append(i)
    return out


def ids_for_name(name):
    if len(name.split()) == 1 and len(name) < 4:
        return []
    try:
        return [i for i, sc in DLG.candidates(name) if sc >= 1.0]
    except Exception:
        return []


def mentioned(i, text):
    return any(i == m['id'] or i in [x for x, s in m['ids'] if s >= 1.0] for m in recognize(text))


def candidate_score(sc, i):
    return sc * (1 + math.log1p(_degree(i)))


def scored_candidates(texts, is_stopword=lambda k: False):
    from app.nlu import text_normalizer as NORM
    if not NORM.D['tat'] and D.get('node'):
        NORM.build(D['node'])
    best = {}

    def add(i, sc):
        if i in D['node']:
            best[i] = max(best.get(i, 0), candidate_score(sc, i))
    for k_t, t in enumerate(texts):
        t = t or ''
        ms = recognize(t, ambig=k_t == 0)
        matched = {w for m in ms for w in DLG.canon(m['span']).split()}
        for m in ms:
            for i, sc in m['ids'][:24]:
                add(i, sc)
        if k_t:
            continue
        tk_qh = set()
        for _, p_ in DLG.LEX:
            try:
                for m_ in re.finditer(p_, t.lower()):
                    if ' ' in m_.group(0).strip():
                        tk_qh.update(m_.group(0).split())
            except re.error:
                pass
        for w in [w for w in re.findall('[\\w\\-]+', t) if w.lower() not in tk_qh]:
            k = DLG.canon(w)
            if not k or is_stopword(k) or k in matched or len(k) < 3:
                continue
            if w[:1].islower() and DLG.is_common_word(k):
                continue
            for i in D['full'].get(k, ()):
                add(i, 1.0)
            if not DLG.has_accents(w):
                for i in D['khong'].get(DLG.strip_accents(k), ()):
                    add(i, 0.6)
            ids_ = D['tok'].get(k, set()) or (D['tokk'].get(DLG.strip_accents(k), set()) if not DLG.has_accents(w) else set())
            for i in ids_:
                add(i, 0.85 if k in D['tok'] else 0.5)
            b_ = NORM.alias_of(w)
            if b_:
                for i, sc in DLG.candidates(b_)[:3]:
                    add(i, sc)
    return sorted(best.items(), key=lambda x: -x[1])


def spans(text):
    return [m['span'] for m in recognize(text)]
