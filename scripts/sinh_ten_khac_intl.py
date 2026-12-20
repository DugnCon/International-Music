"""Tên khác của nghệ sĩ quốc tế (nguồn chung, không phải danh sách tay) → app/data/ten_khac_intl.json.

Cùng cơ chế với app nhạc Việt (dialogue.init đọc ô hồ sơ ten_khai_sinh / nghe_danh làm khoá tên): với đồ thị quốc tế các ô đó lấy từ
chính bài Wikipedia của nghệ sĩ trong bản dump cục bộ (data/intl/enwiki_intl.sqlite, chỉ đọc):
  - hộp thông tin: other_names / alias / aliases  → nghe_danh;  birth_name → ten_khai_sinh
  - câu mở đầu: các cụm in đậm '''…''' của đoạn đầu (tên khai sinh, nghệ danh, «King of Pop») → nghe_danh (trừ chính tên trang)

Chạy:  python3 scripts/sinh_ten_khac_intl.py [--db data/intl/enwiki_intl.sqlite]
Đầu ra: {node_id: {"nghe_danh": [...], "ten_khai_sinh": [...]}} chỉ cho nút NGUOI / NHOM_NHAC có qid trong app/data/thuoc_tinh.json.
"""
import argparse
import json
import re
import sqlite3
import zlib
from pathlib import Path
from pathlib import Path as _Path
_ROOT = _Path(__file__).resolve().parents[1]

ROOT = Path(__file__).resolve().parents[1]
DB = str(_ROOT / 'data/intl/enwiki_intl.sqlite')
OUT = ROOT / 'app' / 'data' / 'ten_khac_intl.json'
FIELD = {'other_names': 'nghe_danh', 'alias': 'nghe_danh', 'aliases': 'nghe_danh', 'birth_name': 'ten_khai_sinh'}


def _strip_templates(s, keep=('hlist', 'flatlist', 'plainlist', 'ubl', 'unbulleted list', 'nowrap', 'lang')):
    """Bỏ {{…}} lồng nhau; giữ nội dung các khuôn danh sách (hlist, flatlist …) và ngôn ngữ."""
    out, i = [], 0
    while i < len(s):
        if s.startswith('{{', i):
            depth, j = 0, i
            while j < len(s):
                if s.startswith('{{', j):
                    depth += 1
                    j += 2
                elif s.startswith('}}', j):
                    depth -= 1
                    j += 2
                    if depth == 0:
                        break
                else:
                    j += 1
            inner = s[i + 2:j - 2]
            name = inner.split('|', 1)[0].strip().lower()
            if name in keep and '|' in inner:
                body = inner.split('|', 1)[1]
                if name == 'lang':
                    body = body.split('|', 1)[1] if '|' in body else body
                out.append(' ; ' + _strip_templates(body).replace('|', ' ; ') + ' ; ')
            i = j
        else:
            out.append(s[i])
            i += 1
    return ''.join(out)


def clean(v):
    v = re.sub(r'<!--.*?-->', '', v, flags=re.S)
    v = re.sub(r'<ref[^>]*/>', '', v)
    v = re.sub(r'<ref[^>]*>.*?</ref>', '', v, flags=re.S)
    v = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', v)   # liên kết trước khuôn: «[[Third Ward, Houston|Third Ward]]» không bị tách ở «|»
    v = _strip_templates(v)
    v = re.sub(r'<br\s*/?>|\n\s*[*#]', ' ; ', v)
    v = re.sub(r"'{2,}", '', v)
    v = re.sub(r'<[^>]+>', '', v)
    parts = re.split(r'\s*[;,]\s*|\s+or\s+', v)
    out = []
    for p in parts:
        p = re.sub(r'\s*\([^)]*\)\s*', ' ', p).strip(' .:"\'“”*')
        p = re.sub(r'\s+', ' ', p)
        # bỏ mảnh định dạng (File:…, 12px, frameless – chữ thường hết) còn sót của khuôn ảnh trong ô
        if 2 <= len(p) <= 40 and not re.search(r'[{}\[\]=|<>:]|^\d+px$', p) and re.search(r'[A-Za-zÀ-ÿ]', p) and p != p.lower():
            out.append(p)
    return out


def infobox_fields(txt):
    got = {}
    for m in re.finditer(r'\n\s*\|\s*(other_names|alias|aliases|birth_name)\s*=\s*', txt):
        start, depth, j = m.end(), 0, m.end()
        while j < len(txt):          # giá trị kéo tới dòng «|» / «}}» kế tiếp ở mức ngoài cùng
            two = txt[j:j + 2]
            if two in ('{{', '[['):
                depth, j = depth + 1, j + 2
            elif two in ('}}', ']]'):
                if depth == 0:
                    break
                depth, j = depth - 1, j + 2
            elif txt[j] == '\n' and depth == 0 and re.match(r'\n\s*(?:\||\}\})', txt[j:j + 6]):
                break
            else:
                j += 1
        got.setdefault(FIELD[m.group(1)], []).extend(clean(txt[start:j]))
    return got


def lead_bold(txt, title):
    """Cụm in đậm của đoạn mở đầu (sau hộp thông tin): «'''Michael Joseph Jackson''' … dubbed the '''King of Pop'''»."""
    body = _strip_templates(re.sub(r'<!--.*?-->', '', txt, flags=re.S))
    body = re.sub(r'<ref[^>]*/>|<ref[^>]*>.*?</ref>', '', body, flags=re.S)
    k = body.find("'''")
    if k < 0:
        return []
    para = body[k:].split('\n\n', 1)[0][:1200]
    out = []
    for b in re.findall(r"'''(.+?)'''", para):
        b = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', b).strip(' "\'')
        b = re.sub(r"''", '', b)
        if b and b.lower() != (title or '').lower() and 2 <= len(b) <= 40 and not re.search(r'[{}\[\]=|<>]', b) and b != b.lower() and b[0].isalnum():
            out.append(b)
    return out


# ---------- Bộ lọc tên khác rác (chung, lấy từ dữ liệu cục bộ, không danh sách tay theo thực thể) ----------
# Một «tên khác» bị bỏ khi nó thực ra là: nơi chốn / nghề / thể loại / nhạc cụ (giá trị của chính các ô hộp thông tin đó ở mọi trang
# trong dump, cộng nhãn Wikidata cục bộ có P31 thuộc lớp quốc gia / nghề / thể loại, cộng nút DONG_NHAC của đồ thị), từ thường đơn lẻ
# (có trong từ điển tiếng Anh hệ thống, không là một từ của tên chính), hậu tố (Jr, III), mảnh HTML; hoặc dùng chung cho >1 thực thể.
LEX_FIELDS = {'birth_place': 'noi', 'death_place': 'noi', 'origin': 'noi', 'location': 'noi', 'residence': 'noi',
              'resting_place': 'noi', 'country': 'noi', 'nationality': 'noi', 'citizenship': 'noi',
              'occupation': 'nghe', 'occupations': 'nghe', 'instrument': 'nghe', 'instruments': 'nghe',
              'genre': 'the_loai', 'genres': 'the_loai'}
P31_LOP = {'noi': {'Q6256', 'Q3624078', 'Q7275', 'Q515', 'Q1549591', 'Q35657', 'Q3336843', 'Q5119', 'Q1637706', 'Q107390',
                   'Q34876', 'Q10864048', 'Q82794', 'Q2221906', 'Q486972', 'Q1093829', 'Q15284', 'Q200250', 'Q1907114'},
           'nghe': {'Q28640', 'Q12737077', 'Q66715801', 'Q4164871', 'Q34379'},
           'the_loai': {'Q188451', 'Q38033430', 'Q107357104', 'Q28820001'}}
NODES_PR4 = str(_ROOT / 'data/clean/intl_loc_core_pr4/nodes_intl_loc_core_pr4.csv')
SUFFIX = re.compile(r'^(?:jr|sr|[ivx]{1,4}|\d+(?:st|nd|rd|th)?)$', re.I)


def norm(s):
    return re.sub(r'\s+', ' ', re.sub(r'[.’\'’]', '', s or '')).strip().casefold()


def _split_vals(v):
    v = re.sub(r'<!--.*?-->|<ref[^>]*/>|<ref[^>]*>.*?</ref>', '', v, flags=re.S)
    v = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', v)
    v = _strip_templates(v)
    v = re.sub(r'<br\s*/?>|\n\s*[*#]|<[^>]+>', ' ; ', v)
    for p in re.split(r'\s*[;,/]\s*|\s+(?:and|or)\s+', re.sub(r"'{2,}", '', v)):
        p = re.sub(r'\s*\([^)]*\)\s*', ' ', p).strip(' .:"\'“”*')
        if 2 <= len(p) <= 40 and len(p.split()) <= 4 and re.search(r'[A-Za-zÀ-ÿ]', p) and not re.search(r'[{}\[\]=|<>]', p):
            yield p


def build_lexicon(db):
    """Từ vựng nơi chốn / nghề / thể loại. Giá trị ô hộp thông tin chỉ nhận khi gặp ở ≥ 2 trang (một trang lỗi định dạng không
    đủ để biến một tên riêng thành «địa danh»); nhãn Wikidata theo lớp P31 và nút DONG_NHAC của đồ thị nhận thẳng."""
    lex = {'noi': set(), 'nghe': set(), 'the_loai': set()}
    seen = {}
    rx = re.compile(r'\n\s*\|\s*(' + '|'.join(LEX_FIELDS) + r')\s*=\s*([^\n]*)')
    for (q, z) in db.execute('SELECT qid, wikitext_z FROM pages'):
        txt = zlib.decompress(z).decode('utf-8', 'ignore')
        for m in rx.finditer(txt):
            for p in _split_vals(m.group(2)):
                seen.setdefault((LEX_FIELDS[m.group(1)], norm(p)), set()).add(q)
    for (k, v), qs in seen.items():
        if len(qs) >= 2:
            lex[k].add(v)
    for label, p31 in db.execute('SELECT label, p31 FROM labels'):
        cls = set(json.loads(p31 or '[]'))
        for k, lop in P31_LOP.items():
            if label and cls & lop:
                lex[k].add(norm(label))
    try:
        import csv
        for r in csv.DictReader(open(NODES_PR4, encoding='utf-8')):
            if r['type'] == 'DONG_NHAC':
                lex['the_loai'].add(norm(r['name']))
    except OSError:
        pass
    nv = json.load(open(ROOT / 'app' / 'data' / 'nhan_vi_intl.json', encoding='utf-8'))
    lex['the_loai'] |= {norm(k) for k in nv.get('the_loai', {}) if k != 'ghi_chu'}
    lex['nghe'] |= {norm(k) for k in nv.get('nhac_cu', {}) if k != 'ghi_chu'}
    lex['nghe'] |= {norm(k) for k in (nv.get('nghe', {}).get('doi') or {})}
    # dạng số ít của nghề / nhạc cụ số nhiều («Vocals» → «vocal»)
    lex['nghe'] |= {w[:-1] for w in lex['nghe'] if w.endswith('s') and len(w) > 4}
    return lex


def word_stats(db):
    """Đếm mỗi từ trong toàn bộ văn bản dump: viết thường vs viết hoa đầu. Từ thường của tiếng Anh («sex», «job», «can») xuất hiện
    chủ yếu ở dạng viết thường; biệt danh / tên riêng («Biggie», «Puffy», «Ye») thì không."""
    low, cap = {}, {}
    for (z,) in db.execute('SELECT wikitext_z FROM pages'):
        txt = zlib.decompress(z).decode('utf-8', 'ignore')
        txt = re.sub(r'<ref[^>]*/>|<ref[^>]*>.*?</ref>|https?://\S+|\{\{[Cc]ite[^}]*\}\}', ' ', txt, flags=re.S)   # bỏ URL / trích dẫn
        for w in re.findall(r'(?<![\w-])[A-Za-z]{2,}(?![\w-])', txt):
            d = low if w.islower() else cap if w[0].isupper() and w[1:].islower() else None
            if d is not None:
                k = w.lower()
                d[k] = d.get(k, 0) + 1
    return low, cap


FUNC_END = re.compile(r'(?:^|\s)(?:the|of|and|from|a|an|in|&)$')          # mảnh bị cắt cụt («It Crawled from the»)


def repair(alias):
    """Sửa mảnh định dạng còn sót; None = rác không cứu được."""
    v = re.sub(r'&(?:nbsp|ndash|mdash|thinsp|#\d+);?', ' ', alias)
    v = re.sub(r'\s*\u2022.*$', '', v)                       # «Kin Kane • Gene …»: lấy mục đầu
    if v.count('(') > v.count(')'):
        v = v[:v.rfind('(')]
    if v.count('"') % 2:
        v = v.replace('"', ' ')                       # ngoặc kép lẻ của biệt danh bị tách («Nick "The Greek»)
    if v.count(')') > v.count('(') or v.count('\u201c') != v.count('\u201d'):
        return None
    v = re.sub(r'\s+', ' ', v).strip(' ,;:-')
    if not v or FUNC_END.search(v) or not re.search(r'[A-Za-zÀ-ÿ]', v):
        return None
    return v


def junk_reason(alias, title, lex, low, cap):
    a = norm(alias)
    if not a:
        return 'rong'
    if SUFFIX.match(a):
        return 'hau_to'
    ttoks = set(norm(title).split())
    if set(a.split()) <= ttoks:
        return None                                       # chỉ gồm từ của tên chính («Jam» của The Jam): vô hại
    for k in ('the_loai', 'noi', 'nghe'):
        if a in lex[k]:
            return k
    toks = a.split()
    common = lambda w: low.get(w, 0) >= 20 and low.get(w, 0) >= 2 * cap.get(w, 0)
    # cụm nghề «Electric guitarist», «Lead vocalist»: từ cuối là danh từ nghề (một từ, có trong từ vựng nghề), các từ trước là từ thường
    if 2 <= len(toks) <= 3 and toks[-1] in lex['nghe'] and toks[-1] not in lex['the_loai'] \
            and all(w not in ('the', 'a', 'an', 'of') and low.get(w, 0) >= 20 for w in toks[:-1]):
        return 'nghe'
    if len(toks) == 1 and alias.isalpha() and alias == alias.capitalize():
        if common(a):
            return 'tu_thuong'
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=DB)
    a = ap.parse_args()
    tt = json.load(open(ROOT / 'app' / 'data' / 'thuoc_tinh.json', encoding='utf-8'))
    db = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
    lex = build_lexicon(db)
    low, cap = word_stats(db)
    print('từ vựng lọc:', {k: len(v) for k, v in lex.items()}, 'từ đếm', len(low))
    # một trang lưu cho nhiều qid (trang nhóm chuyển hướng về trang người): chỉ giao cho qid có nhãn Wikidata trùng tên trang
    by_title = {}
    for q, t in db.execute('SELECT qid, title FROM pages'):
        by_title.setdefault(t, []).append(q)
    label = dict(db.execute('SELECT qid, label FROM labels'))
    owner_of = {t: ([q for q in qs if (label.get(q) or '').casefold() == t.casefold()] or [None])[0] for t, qs in by_title.items() if len(qs) > 1}
    bo = {}
    out = {}
    for nid, p in tt.items():
        q = (p or {}).get('qid')
        if not q or not str(nid).startswith('en:'):
            continue
        r = db.execute('SELECT title, wikitext_z FROM pages WHERE qid = ?', (q,)).fetchone()
        if not r:
            continue
        if r[0] in owner_of and owner_of[r[0]] != q:
            bo.setdefault('trang_cua_qid_khac', []).append((nid, r[0]))
            continue
        txt = zlib.decompress(r[1]).decode('utf-8', 'ignore')
        if not re.search(r'\{\{\s*Infobox (?:musical artist|person|singer|band)', txt, re.I):
            continue                  # chỉ trang nghệ sĩ / nhóm (hộp thông tin người / nhạc sĩ / ban nhạc)
        got = infobox_fields(txt)
        got.setdefault('nghe_danh', []).extend(lead_bold(txt, r[0]))
        rec = {}
        for f, vs in got.items():
            keep = []
            for v0 in dict.fromkeys(vs):
                v = repair(v0)
                if v is None:
                    bo.setdefault('html', []).append((nid, v0))
                    continue
                if v.lower() == r[0].lower() or v in keep:
                    continue
                why = junk_reason(v, r[0], lex, low, cap)
                if why:
                    bo.setdefault(why, []).append((nid, v))
                else:
                    keep.append(v)
            if keep:
                rec[f] = keep[:12]
        if rec:
            out[nid] = rec
    # tên dùng chung cho >1 thực thể: bỏ ở mọi nơi, trừ khi đúng một thực thể có nó là tên khai sinh (tên riêng của người đó;
    # nơi kia thường là chữ đậm trên trang nhóm / trang liên quan)
    holders = {}
    for nid, rec in out.items():
        for f, vs in rec.items():
            for v in vs:
                holders.setdefault(norm(v), {}).setdefault(nid, set()).add(f)
    for key, h in holders.items():
        if len(h) < 2:
            continue
        birth = [n for n, fs in h.items() if 'ten_khai_sinh' in fs]
        owner = birth[0] if len(birth) == 1 else None
        for nid in h:
            if nid == owner or nid not in out:
                continue
            for f in list(out[nid]):
                drop = [v for v in out[nid][f] if norm(v) == key]
                out[nid][f] = [v for v in out[nid][f] if norm(v) != key]
                bo.setdefault('dung_chung', []).extend((nid, v) for v in drop)
                if not out[nid][f]:
                    del out[nid][f]
            if not out[nid]:
                del out[nid]
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=0, sort_keys=True), encoding='utf-8')
    log = ROOT / 'reports' / 'ten_khac_intl_bo.json'
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(json.dumps({k: v for k, v in sorted(bo.items())}, ensure_ascii=False, indent=0), encoding='utf-8')
    print('ghi', OUT, len(out), 'nút,', sum(len(vs) for r in out.values() for vs in r.values()), 'mục')
    print('bỏ:', {k: len(v) for k, v in sorted(bo.items())}, 'trên', len({n for v in bo.values() for n, _ in v}), 'thực thể →', log)


if __name__ == '__main__':
    main()
