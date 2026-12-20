import json
import os
import re
import sqlite3
import zlib
from functools import lru_cache

from app import domain as DOM
from app.core import dialogue as DLG

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ON = lambda: os.environ.get('LUONG_NGUON', '1') == '1'
MAX = 2


def _M():
    from app.core import pipeline
    return pipeline


@lru_cache(maxsize=1)
def _db():
    return sqlite3.connect(os.path.join(ROOT, 'data', 'viwiki.sqlite'), check_same_thread=False)


# intl (APP_DOMAIN=intl): trang nguồn là trang enwiki của nút en:<QID>; câu lấy từ kho đoạn văn app/data/doan_van_intl.jsonl
# (intl/build_doan_van.py, từ bản dump cục bộ, mỗi đoạn đã tách câu) – không có viwiki.sqlite / page_id số.
F_INTL = os.path.join(ROOT, 'app', 'data', 'doan_van_intl.jsonl')


@lru_cache(maxsize=1)
def _intl_store():
    by_q = {}
    if os.path.exists(F_INTL):
        for line in open(F_INTL, encoding='utf-8'):
            d = json.loads(line)
            by_q.setdefault(d['qid'], {'title': d.get('title'), 'cau': []})['cau'] += d.get('cau') or []
    return by_q


def _ok_sentence(c):
    c = c.strip()
    return 30 <= len(c) <= 320 and len(c.split()) >= 8 and c[-1] in '.!?' and not c.startswith(('"', '«', '“', '('))


@lru_cache(maxsize=256)
def sentence_page(page_id):
    if DOM.INTL and isinstance(page_id, str):
        return tuple(c.strip() for c in ((_intl_store().get(page_id) or {}).get('cau') or ()) if _ok_sentence(c))
    try:
        row = _db().execute('SELECT wikitext_z FROM pages WHERE page_id=?', (int(page_id),)).fetchone()
    except Exception:
        return ()
    if not row or not row[0]:
        return ()
    try:
        txt = zlib.decompress(row[0]).decode()
    except Exception:
        txt = row[0] if isinstance(row[0], str) else ''
    import mwparserfromhell as mw
    txt = re.sub(r'(?s)\{\|.*?\|\}', ' ', txt)
    txt = re.sub(r'(?s)<ref[^>]*?/>|<ref.*?</ref>', ' ', txt)
    try:
        txt = mw.parse(txt).strip_code()
    except Exception:
        pass
    out = []
    for text_line in txt.splitlines():
        text_line = text_line.strip()
        if len(text_line) < 40 or text_line.startswith(('*', '|', '!', '=', 'Thể loại')):
            continue
        out += [c.strip() for c in re.split(r'(?<=[.!?])\s+(?=[A-ZĐÀ-Ỹ"«])', text_line)
                if 30 <= len(c.strip()) <= 320 and len(c.split()) >= 8 and c.strip()[-1] in '.!?' and not c.strip().startswith(('"', '«', '“', '('))]
    return tuple(out)


def _page_of(i):
    """page_id của trang nguồn: thuộc tính page_id của nút nếu đồ thị có, không thì số trong id dạng 'vi:123'. Id Wikidata ('en:Q42')
    không phải page_id của kho viwiki.sqlite → None (không tra nhầm trang VN có cùng số)."""
    p = ((_M().D.get('node') or {}).get(i) or {}).get('page_id')
    if p is not None and str(p).isdigit():
        return int(p)
    if DOM.INTL:   # en:<QID> → QID khi kho đoạn văn quốc tế có trang đó
        m = re.match(r'en:(Q\d+)$', i or '')
        return m.group(1) if m and m.group(1) in _intl_store() else None
    m = re.match(r'[a-z]{2}:(\d+)$', i or '')
    return int(m.group(1)) if m else None


def _name(i):
    M = _M()
    return DLG.orig(M.name_of(i)) if i else ''


def _has_name(sentence, name_val):
    k = DLG.strip_accents(name_val.lower()).strip()
    if not k:
        return False
    kd = DLG.strip_accents(sentence.lower())
    for m in re.finditer(r'(?<![\w])' + re.escape(k) + r'(?![\w])', kd):
        before = sentence[:m.start()].rstrip()
        prev_word = re.findall(r'[\wÀ-ỹ]+$', before)
        if prev_word and prev_word[0][:1].isupper() and before.endswith(prev_word[0]) and not re.search(r'[.!?:;,(]\s*' + re.escape(prev_word[0]) + r'$', before) and before != prev_word[0]:
            continue
        return True
    return False


def sentence_edge(arc):
    M = _M()
    out = []
    for e in arc[:12]:
        for r in M.D['q']("MATCH (a:Entity {node_id:$s})-[e]->(b:Entity {node_id:$t}) WHERE type(e) = $rel RETURN e.evidence AS ev, e.trich AS tr, e.provenance_json AS pj LIMIT 1",
                          s=e['s'], t=e['t'], rel=e['rel']) or []:
            for c in (r['ev'], r['tr']):
                c = (c or '').strip()
                if c and ' | ' not in c and 30 <= len(c) <= 400 and len(c.split()) >= 8 and c[-1] in '.!?' and not c.startswith(('"', '«', '“', '(')):
                    missing = [i for i in (e['s'], e['t']) if not _has_name(c, _name(i))]
                    if any(DLG.strip_accents(_name(i).lower()) in DLG.strip_accents(c.lower()) for i in missing):
                        continue
                    out.append((c, _page_of(missing[0]) if len(missing) == 1 else None, (e['s'], e['t'])))
                    break
    return out


@lru_cache(maxsize=1)
def _count_name():
    M = _M()
    tally = {}
    for i, n in M.D['node'].items():
        if n.get('type') in ('NGUOI', 'NHOM_NHAC'):
            k = DLG.strip_accents(DLG.orig(n.get('name') or '').lower()).strip()
            tally[k] = tally.get(k, 0) + 1
    return tally


def _dup_name(name_val):
    return _count_name().get(DLG.strip_accents(name_val.lower()).strip(), 0)


def sentence_pair(a, b):
    out = []
    for x, y in ((a, b), (b, a)):
        p = _page_of(x)
        name_y = _name(y)
        if not p or not name_y:
            continue
        if _dup_name(name_y) > 1:
            continue
        for c in sentence_page(p):
            if _has_name(c, name_y):
                out.append((c, p, (a, b)))
                if sum(1 for _, pp, _ in out if pp == p) >= 2:
                    break
    return out


RE_LEAD_TIME = re.compile(r'(?i)^\W*(?:(?:vào|trong|đến|từ|cuối|đầu|giữa)\s+)?(?:năm|tháng|ngày|thập niên|mùa)\b[^,]{0,40},\s*')
if DOM.INTL:   # câu enwiki: "In 1982, …", "By the late 1970s, …", "During the tour, …"
    RE_LEAD_TIME = re.compile(r'(?i)^\W*(?:in|by|during|from|on|since|after|before|throughout|at|around)\b[^,]{0,50},\s*')


def leads_with(sentence, name_val):
    body = RE_LEAD_TIME.sub('', re.sub(r'^[^:()]{1,80}\([^)]{0,80}\):\s*', '', sentence.strip()))
    return DLG.strip_accents(body.lower()).startswith(DLG.strip_accents(name_val.lower()).strip())


def sentence_mentions(anchor, others, limit=8, as_subject=False):
    a_name = _name(anchor)
    if not a_name or _dup_name(a_name) > 1:
        a_name = None
    out = []
    names = [(o, _name(o)) for o in others[:limit] if _name(o) and _dup_name(_name(o)) <= 1]
    pages = ([(_page_of(anchor), None)] if _page_of(anchor) else []) + [(_page_of(o), o) for o, _ in names if _page_of(o)]
    for p, owner in pages:
        for c in sentence_page(p):
            if owner is None:
                hit = next((o for o, n in names if _has_name(c, n)), None)
            else:
                hit = owner if a_name and _has_name(c, a_name) and (not as_subject or leads_with(c, a_name)) else None
            if hit:
                out.append((c, p, (anchor, hit)))
                break
        if len(out) >= MAX * 2:
            break
    return out


RE_CONTEXT_BOUND = re.compile(r'(?i)^\W*(?:cùng (?:giai đoạn|năm|thời gian|thời điểm|lúc|tháng)|đây là|điều này|sau đó|trước đó|từ đó|nhờ đó|do đó|vì vậy|ngoài ra|bên cạnh đó|trong đó|tuy nhiên|năm sau|một ngày sau đó|tất cả|cũng trong)\b'
                              r'|(?<!\w)(?:của|với|cho) (?:anh|chị|cô|ông|bà|họ)(?!\s*(?:ấy|ta|trai|gái|em|chị|cả)\b)(?=[\s,.;])')


if DOM.INTL:   # câu enwiki chỉ đọc được trong ngữ cảnh: đại từ sở hữu / chỉ định, từ nối mở đầu
    RE_CONTEXT_BOUND = re.compile(r'^\W*(?:This|These|That|Those|It|Its|His|Her|Their|However|Meanwhile|Later|Afterwards|Also|Additionally|'
                                  r'Furthermore|Moreover|Nevertheless|Subsequently|Consequently|Thus|Then|There|Both|Each|All|Such|'
                                  r'The (?:following|next|same|previous|latter|former|album|song|single|record|tour|band|group|duo|pair)|'
                                  r'After (?:that|this)|In (?:addition|turn|response|the same))\b')


RE_NAME_LIST = re.compile(r'(?:[A-ZĐÀ-Ỹ][\wÀ-ỹ.\-]*(?:\s+[A-ZĐÀ-Ỹ][\wÀ-ỹ.\-]*)*\s*,\s*){3,}[A-ZĐÀ-Ỹ]')


def excerpt(r, bc):
    neo = [i for i in (bc or {}).get('neo') or [] if i]
    if (bc or {}).get('tap'):
        return []
    cands = []
    if len(neo) == 2:
        cands += [(c, p, pr, 'edge') for c, p, pr in sentence_edge([e for e in (bc.get('canh') or []) if {e['s'], e['t']} == set(neo)])]
        cands += [(c, p, pr, 'pair') for c, p, pr in sentence_pair(*neo)]
    else:
        cands += [(c, p, pr, 'edge') for c, p, pr in sentence_edge(bc.get('canh') or [])]
    if len(cands) < MAX and neo:
        others = list(dict.fromkeys(i for e in (bc.get('canh') or []) for i in (e['s'], e['t']) if i not in neo))
        if len(neo) == 2:
            cands += [(c, p, pr, 'pair') for c, p, pr in sentence_mentions(neo[0], [neo[1]] + others)]
        else:
            cands += [(c, p, pr, 'mention') for c, p, pr in sentence_mentions(neo[0], others, as_subject=True)]
    tl = DLG.strip_accents((r.get('tra_loi') or '').lower())
    out, done = [], set()
    for c, p, pair, kind in cands:
        k = DLG.strip_accents(c.lower())[:80]
        if k in done or k[:60] in tl or RE_CONTEXT_BOUND.search(c) or (kind == 'pair' and RE_NAME_LIST.search(c)):
            continue
        done.add(k)
        out.append((c, p, pair, kind))
        if len(out) >= MAX:
            break
    return out


def attach(r, bc):
    if not ON() or not r.get('tra_loi'):
        return r
    try:
        ds = excerpt(r, bc)
    except Exception as ex:
        print('nguon_wiki loi:', ex)
        return r
    if not ds:
        return r
    M = _M()

    def page_title(p):
        i = (f'en:{p}' if DOM.INTL and isinstance(p, str) else f'vi:{p}') if p else None
        return DLG.orig(M.name_of(i)) if i and i in M.D['node'] else None

    def clear_subject_phrase(c, p):
        t = page_title(p)
        if not t:
            return c
        if DOM.INTL:   # câu enwiki mở đầu bằng đại từ chủ ngữ của trang ("He joined …", "They signed …") → tên trang
            # đại từ phải hợp loại / giới của trang: nhóm, hãng → They / It; người → He / She theo giới (gioi_tinh) – «She left…» trên trang
            # một ban nhạc nói về một thành viên, không phải ban nhạc. Bỏ chú thích loại trong tên trang («Queen (band)» → «Queen»).
            i_ = f'en:{p}' if isinstance(p, str) else None
            ty_ = (M.D['node'].get(i_) or {}).get('type') if i_ else None
            g_ = DLG.NCTX.GENDER.get(i_) if i_ and hasattr(DLG, 'NCTX') else None
            pro_ = ('They|It' if ty_ in ('NHOM_NHAC', 'CONG_TY') else 'He' if g_ == 'nam' else 'She' if g_ == 'nu' else 'He|She' if ty_ == 'NGUOI' else None)
            if not pro_:
                return c
            t = re.sub(r'\s*\([^()]*\)\s*$', '', t)
            return re.sub(rf'^(?:{pro_})(?=\s)', t, c, count=1)
        c = re.sub(r'^(?:Anh|Chị|Cô|Ông|Bà|Họ|Nhóm)(?=\s)', t, c, count=1)
        return re.sub(r'(,\s+)(?:anh|chị|cô|ông|bà|họ)(?=\s+(?:cùng|đã|là|được|có|từng|tiếp|còn|sẽ|vẫn|cũng|không|đang|bắt đầu|ra mắt|phát hành|tham gia|trở thành)\b)', lambda m: m.group(1) + t, c)
    tl = r['tra_loi'].rstrip()
    used = []

    def bullets_around(lines, k):
        a = k
        while a > 0 and lines[a - 1].lstrip().startswith('•'):
            a -= 1
        b = k
        while b + 1 < len(lines) and lines[b + 1].lstrip().startswith('•'):
            b += 1
        return b - a + 1
    for c, p, pair, kind in ds:
        if DOM.INTL:
            # quốc tế: chỉ nói lại câu nguồn khi đã có bản dịch tiếng Việt, lồng như lời kể (không nhãn «Nguồn», không câu tiếng Anh)
            from app.retrieval import dich_bang_chung as DB_
            c_vi = DB_.vi(c)
            if not c_vi:
                continue
            c = c_show = DB_._sentence_end(c_vi)
        else:
            c = clear_subject_phrase(c, p)
            c_show = ('Nguồn ghi: ' if not used else '') + c
        name_val = [_name(i) for i in pair if i]
        text_line = tl.split('\n')
        fits = lambda d: not d.rstrip().endswith(':') and (kind == 'edge' or not d.lstrip().startswith('•'))
        vt = next((k for k, d in enumerate(text_line) if fits(d) and name_val and all(_has_name(d, t_) for t_ in name_val)), None)
        anchors = set((bc or {}).get('neo') or [])
        side = [_name(i) for i in pair if i and i not in anchors] or name_val
        if vt is None:
            vt = next((k for k, d in enumerate(text_line) if fits(d) and any(_has_name(d, t_) for t_ in side)), None)
        if vt is None:
            if kind == 'pair' or not all(_has_name(c, t_) for t_ in name_val):
                continue
            tl += '\n\n' + c_show
        elif text_line[vt].lstrip().startswith('•'):
            if bullets_around(text_line, vt) > 2:
                continue
            text_line[vt] = text_line[vt].rstrip().rstrip('.') + '. ' + c_show
            tl = '\n'.join(text_line)
        else:
            k = vt
            while k + 1 < len(text_line) and text_line[k + 1].strip() and not text_line[k + 1].lstrip().startswith('•'):
                k += 1
            text_line[k] = text_line[k].rstrip() + ' ' + c_show
            tl = '\n'.join(text_line)
        used.append((c, p))
    if DOM.INTL:
        def url_of(p):
            return 'https://en.wikipedia.org/wiki/' + (_intl_store().get(p) or {}).get('title', '').replace(' ', '_') if isinstance(p, str) and p in _intl_store() else None
        return {**r, 'tra_loi': tl, 'nguon_wiki': [{'cau': c, 'page_id': p, 'trang': page_title(p), 'url': url_of(p)} for c, p in used]}
    return {**r, 'tra_loi': tl, 'nguon_wiki': [{'cau': c, 'page_id': p, 'trang': page_title(p)} for c, p in used]}
