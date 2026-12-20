"""Bản dịch tiếng Việt của câu bằng chứng (câu enwiki trên cạnh đồ thị quốc tế) và cách lồng chúng vào câu trả lời như lời kể tự nhiên.

Bản dịch nằm ở data/intl/dich/vi_*.jsonl, mỗi dòng {"id": md5(câu tiếng Anh)[:16], "vi": "..."}; câu gốc ↔ id ở can_dich_*.jsonl.
Cạnh mang câu gốc trong provenance_json[*].text (và trich / evidence / quote): tính cùng md5[:16] để tra bản dịch.
Tệp dịch có thể đang được ghi thêm: nạp lười, đọc tiếp phần mới khi kích thước tệp tăng (kiểm tối đa mỗi KIEM_LAI giây).
Không có bản dịch thì không nói gì thêm (không in câu tiếng Anh, không gắn nhãn nguồn)."""
import glob
import hashlib
import json
import os
import re
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
KIEM_LAI = float(os.environ.get('DICH_KIEM_LAI', '30'))
_LOCK = threading.Lock()
_VI = {}
_POS = {}
_LAST = [0.0]


def _dirs():
    env = os.environ.get('INTL_DICH_DIR')
    cands = [env] if env else []
    cands += [os.path.join(ROOT, 'data', 'intl', 'dich')]
    return [d for d in cands if d and os.path.isdir(d)]


def _refresh(force=False):
    now = time.time()
    if not force and now - _LAST[0] < KIEM_LAI and _VI:
        return
    with _LOCK:
        if not force and now - _LAST[0] < KIEM_LAI and _VI:
            return
        _LAST[0] = now
        for d in _dirs()[:1]:
            for f in sorted(glob.glob(os.path.join(d, 'vi_*.jsonl'))):
                try:
                    size = os.path.getsize(f)
                except OSError:
                    continue
                pos = _POS.get(f, 0)
                if size < pos:   # tệp bị ghi lại từ đầu
                    pos = 0
                if size == pos:
                    continue
                try:
                    with open(f, 'rb') as fh:
                        fh.seek(pos)
                        data = fh.read(size - pos)
                except OSError:
                    continue
                cut = data.rfind(b'\n')   # chỉ nhận các dòng đã ghi trọn
                if cut < 0:
                    continue
                for line in data[:cut].decode('utf-8', 'ignore').splitlines():
                    try:
                        d_ = json.loads(line)
                    except Exception:
                        continue
                    v = (d_.get('vi') or '').strip()
                    if d_.get('id') and v:
                        _VI[d_['id']] = v
                _POS[f] = pos + cut + 1


def key_of(text):
    return hashlib.md5((text or '').encode('utf-8')).hexdigest()[:16]


def vi(text):
    """Bản dịch của một câu tiếng Anh (đúng nguyên văn đã đưa đi dịch), hoặc None."""
    if not text:
        return None
    _refresh()
    return _VI.get(key_of(text)) or _VI.get(key_of(text.strip()))


def so_ban_dich():
    _refresh()
    return len(_VI)


def _texts_of(props):
    """Các câu gốc trên cạnh, câu tin cậy cao / bước 2 (mẫu câu) trước."""
    out = []
    try:
        prov = json.loads(props.get('provenance_json') or '[]')
    except Exception:
        prov = []
    prov = [p for p in prov if isinstance(p, dict) and p.get('text')]
    prov.sort(key=lambda p: (0 if p.get('confidence') in (None, 'high') else 1, 0 if p.get('step') == 2 else 1))
    out += [p['text'] for p in prov]
    # câu liệt kê một loạt tên («… such as A, B, C, D …») là bằng chứng yếu cho TỪNG cặp (hay nói chiều ngược lại): không kể lại
    out += [props.get(k) for k in ('trich', 'evidence', 'quote') if isinstance(props.get(k), str)]
    return list(dict.fromkeys(t.strip() for t in out if t and t.strip() and not RE_NAME_LIST.search(t)))


RE_NAME_LIST = re.compile(r'(?:[A-Z][\w.\'\-]*(?:\s+[A-Z][\w.\'\-]*)*\s*,\s*){3,}(?:and\s+)?[A-Z]')


_CACHE = {}


def _mentions_both(text, s, t):
    """Câu gốc có nhắc tới cả hai đầu cạnh (một từ ≥ 3 chữ của tên, thường là họ) – câu cụt ngữ cảnh («Four songs were produced by
    Kanye West») không kể lại."""
    from app.core import dialogue as DLG
    low = DLG.strip_accents((text or '').lower())
    def hit(i):
        n = DLG.orig(((DLG.D['node'].get(i) or {}).get('name') or ''))
        n = re.sub(r'\s*\([^)]*\)\s*$', '', n)
        toks = [w for w in re.split(r'[\s\-]+', DLG.strip_accents(n.lower())) if len(w) >= 3 and w not in ('the', 'and')]
        return any(re.search(r'(?<!\w)' + re.escape(w) + r'(?!\w)', low) for w in toks) or (n and DLG.strip_accents(n.lower()) in low)
    return hit(s) and hit(t)


RE_QUOTED = re.compile(r'"([^"]{2,70})"|(?<![\w\'])\'([^\']{2,70}?)\'(?![\w])')


def pair_titles(a, b, toi_da=4):
    """Tên bài / album gắn với cặp a–b: thuộc tính bai của cạnh, rồi tên trong ngoặc kép ở phần trích ngắn (quote / detail) của bằng chứng."""
    from app.core import dialogue as DLG
    try:
        rows = DLG.D['q']('MATCH (x:Entity {node_id:$a})-[r]-(y:Entity {node_id:$b}) RETURN type(r) AS t, properties(r) AS p', a=a, b=b) or []
    except Exception:
        rows = []
    out = []
    for r_ in rows:
        p = dict(r_['p'] or {})
        for v in (p.get('bai') if isinstance(p.get('bai'), list) else [p.get('bai')]):
            if v and isinstance(v, str):
                out.append(v.strip())
        try:
            prov = json.loads(p.get('provenance_json') or '[]')
        except Exception:
            prov = []
        for e in prov:
            if not isinstance(e, dict):
                continue
            for fld in ('detail', 'quote'):
                for m in RE_QUOTED.finditer(str(e.get(fld) or '')):
                    v = (m.group(1) or m.group(2) or '').strip()
                    if len(v) > 2 and v[0] == v[-1] == "'":
                        v = v[1:-1]
                    if v and (v[:1].isalnum() or v.startswith("'")) and len(v.split()) <= 8:
                        out.append(v)
    seen, res = set(), []
    for v in out:
        k = v.lower().strip(" '")
        if k and k not in seen and len(v) <= 70:
            seen.add(k)
            res.append(v)
    return res[:toi_da]


def edge_vi(s, t, rel, toi_da=2):
    """Bản dịch các câu bằng chứng của cạnh (s, t, rel) – không phân biệt chiều lưu cạnh."""
    from app.core import dialogue as DLG
    k = (s, t, rel, toi_da, len(_VI))
    if k in _CACHE:
        return _CACHE[k]
    out = []
    try:
        rows = DLG.D['q']('MATCH (a:Entity {node_id:$s})-[r]-(b:Entity {node_id:$t}) WHERE type(r) = $rel RETURN properties(r) AS p LIMIT 3', s=s, t=t, rel=rel) or []
    except Exception:
        rows = []
    for r_ in rows:
        for txt in _texts_of(dict(r_['p'] or {})):
            if not _mentions_both(txt, s, t):
                continue
            v = vi(txt)
            if v and v not in out:
                out.append(v)
            if len(out) >= toi_da:
                break
        if len(out) >= toi_da:
            break
    if len(_CACHE) > 4000:
        _CACHE.clear()
    _CACHE[k] = out
    return out


# Chữ trong câu trả lời nói ra quan hệ của từng loại cạnh: chỉ lồng bằng chứng của cạnh khi câu / tiêu đề danh sách đang nói đúng quan hệ đó.
VERB = {'TRUYEN_CAM_HUNG': r'ảnh hưởng|cảm hứng|thần tượng|noi gương',
        'HOP_TAC': r'hợp tác|làm việc cùng|kết hợp|góp giọng|song ca|hát cùng|hát chung|cộng tác',
        'SAN_XUAT_CHO': r'sản xuất|nhà sản xuất|producer',
        'SANG_TAC': r'viết|sáng tác|chấp bút',
        'THANH_VIEN': r'thành viên|nhóm|ban nhạc|gia nhập|rời',
        'TACH_NHOM_SOLO': r'solo|đơn ca|sự nghiệp riêng|ra riêng|rời',
        'LAP_HANG': r'lập|sáng lập|thành lập',
        'TRANH_CHAP_HANG': r'tranh chấp|kiện|kiện tụng',
        'TRUC_THUOC': r'hãng|ký|hợp đồng',
        'NGUOI_THAN': r'vợ|chồng|con|cha|mẹ|bố|anh|chị|em|người thân|cưới|kết hôn'}


def _says(rel, text):
    p = VERB.get(rel)
    return bool(p and re.search(r'(?i)(?<!\w)(?:' + p + r')', text or ''))


def _has(text, name):
    from app.core import dialogue as DLG
    if not name:
        return False
    a = DLG.strip_accents((text or '').lower())
    n = DLG.strip_accents(name.lower()).strip()
    return bool(n) and re.search(r'(?<!\w)' + re.escape(n) + r'(?!\w)', a) is not None


def _sentence_end(s):
    s = s.strip()
    return s if s[-1:] in '.!?…' else s + '.'


RE_SPLIT_SENT = re.compile(r'(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bSt\.)(?<!\bJr\.)(?<!\bSr\.)(?<!\bVol\.)(?<!\b[A-Z]\.)(?<=[.!?])\s+(?=[A-ZÀ-Ỹ\u0110])')
SO_MUC = int(os.environ.get('DICH_SO_MUC', '3'))
SO_MUC_QUET = 8   # danh sách dài: chỉ xét 8 mục đầu, lấy tối đa SO_MUC mục có câu bằng chứng đã dịch


def weave(text, edges, name_of, so_muc=SO_MUC, toi_da=6):
    """Lồng bản dịch câu bằng chứng vào câu trả lời:
    - câu văn nêu một quan hệ giữa hai tên (cả hai tên + chữ của quan hệ) → câu dịch đặt ngay sau câu đó;
    - danh sách «X <quan hệ> …:» + các dòng «•» → giữ mỗi mục một dòng; câu dịch cho TỐI ĐA so_muc mục đầu gộp thành một đoạn ngay sau danh sách.
    edges: [{'s','t','rel'}]; name_of(id) → tên hiển thị. Trả về (văn bản mới, các cạnh câu trả lời đã nêu)."""
    matched = []
    if not text or not edges:
        return text, matched
    es = []
    seen = set()
    for e in edges:
        k = (frozenset((e.get('s'), e.get('t'))), e.get('rel'))
        if e.get('s') and e.get('t') and e.get('rel') and k not in seen:
            seen.add(k)
            es.append(e)
    names = {}
    for e in es:
        for i in (e['s'], e['t']):
            if i not in names:
                try:
                    names[i] = name_of(i) or ''
                except Exception:
                    names[i] = ''
    used = set(re.sub(r'\s+', ' ', text).split('\n'))
    used_vi = set()
    total = [0]

    def take(e, n=2):
        if total[0] >= toi_da:
            return []
        out = []
        for v in edge_vi(e['s'], e['t'], e['rel'], n):
            k = v[:60]
            if k in used_vi or v in text:
                continue
            used_vi.add(k)
            out.append(_sentence_end(v))
            total[0] += 1
            if total[0] >= toi_da:
                break
        return out

    lines = text.split('\n')
    out_lines = []
    k = 0
    while k < len(lines):
        ln = lines[k]
        st_ = ln.lstrip()
        if st_.endswith(':') and k + 1 < len(lines) and lines[k + 1].lstrip().startswith('•'):
            # tiêu đề danh sách + các dòng mục
            head = ln
            j = k + 1
            items = []
            while j < len(lines) and lines[j].lstrip().startswith('•'):
                items.append(lines[j])
                j += 1
            out_lines += [head] + items
            anchors = [i for i in names if _has(head, names[i])]
            extra = []
            got_ = 0
            for it in items[:max(so_muc, SO_MUC_QUET)]:
                if got_ >= so_muc:
                    break
                body = it.lstrip()[1:].strip()
                for e in es:
                    if not _says(e['rel'], head):
                        continue
                    a, b = (e['s'], e['t'])
                    pair_ok = (a in anchors and _has(body.split(' – ')[0].split(' (')[0], names[b])) or (b in anchors and _has(body.split(' – ')[0].split(' (')[0], names[a]))
                    if pair_ok:
                        matched.append(e)
                        add_ = take(e, 1)
                        extra += add_
                        got_ += bool(add_)
                        break
            if extra:
                out_lines.append('')
                out_lines.append(' '.join(extra))
                if j < len(lines) and lines[j].strip():
                    out_lines.append('')
            k = j
            continue
        if st_ and not st_.startswith('•'):
            # câu văn: tách câu, sau mỗi câu nêu quan hệ của một cạnh thì chen câu dịch
            parts = RE_SPLIT_SENT.split(ln)
            new = []
            for p in parts:
                new.append(p)
                for e in es:
                    if _has(p, names[e['s']]) and _has(p, names[e['t']]) and _says(e['rel'], p):
                        matched.append(e)
                        add = take(e, 2)
                        if add:
                            new[-1] = _sentence_end(new[-1])
                            new += add
            out_lines.append(' '.join(new))
            k += 1
            continue
        out_lines.append(ln)
        k += 1
    return '\n'.join(out_lines), matched


RE_HOI_NGUON = re.compile(r'(?i)^\W*(?:(?:vậy|thế|ủa|ơ|à|ừ|ok|ồ)\W+)?(?:'
                          r'(?:bạn |mình )?(?:biết |lấy |đọc |thấy )?(?:(?:thông tin|điều|chuyện) (?:này|đó|ấy) )?(?:ở|từ) đâu(?: (?:ra|vậy|thế|thế|vậy bạn|nhỉ))?'
                          r'|(?:sao|làm sao|tại sao|vì sao|bằng cách nào|căn cứ (?:vào )?đâu|dựa (?:vào|trên) (?:đâu|gì))(?: (?:bạn|mà|lại))? (?:biết|nói (?:vậy|thế|như vậy)|khẳng định(?: vậy| thế)?|kết luận(?: vậy| thế)?)'
                          r'|(?:vì sao|tại sao|sao) (?:lại )?(?:nói|bảo) (?:vậy|thế|như vậy|như thế)'
                          r'|(?:có )?bằng chứng (?:nào|gì|đâu)'
                          r'|nguồn (?:nào|ở đâu|đâu|gì)'
                          r'|(?:kể |nói )?(?:chi tiết|cụ thể|rõ) (?:hơn|thêm)(?: (?:được không|đi|nhé|nha|chút|về (?:chuyện|điều) (?:này|đó)))*'
                          r'|kể thêm(?: (?:đi|về (?:chuyện|điều) (?:này|đó)))?'
                          r')\W*(?:vậy|thế|nhỉ|bạn|đi|nhé|nha|được không|không)?\W*$')


def hoi_nguon(q):
    """Câu hỏi tiếp về căn cứ / chi tiết của câu trả lời vừa rồi («từ đâu?», «sao biết?», «vì sao nói vậy?», «chi tiết hơn»)."""
    return bool(RE_HOI_NGUON.search((q or '').strip()))
