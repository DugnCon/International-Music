"""Lĩnh vực của ứng dụng (biến môi trường APP_DOMAIN): 'vn' (mặc định, nhạc Việt) hoặc 'intl' (nhạc sĩ, ca sĩ quốc tế).

Mọi câu nhắc hệ thống, câu phạm vi, câu xã giao và nhãn giao diện có ghi lĩnh vực đều đi qua ap(): với 'vn' trả nguyên văn
(ứng dụng nhạc Việt không đổi một ký tự); với 'intl' thay các cụm chỉ lĩnh vực theo bảng THAY (cụm dài thay trước) — một bảng
chung, không sửa từng câu một. Những gì đồ thị quốc tế không có (cuộc thi, giải thưởng, song ca) được thay bằng quan hệ nó có.
"""
import os
import re

DOMAIN = (os.environ.get('APP_DOMAIN') or 'vn').strip().lower()
INTL = DOMAIN == 'intl'

# Câu phạm vi đầy đủ (DLG.SCOPE) theo lĩnh vực; 'vn' = None → giữ câu gốc của dialogue.SCOPE.
SCOPE = {
    'intl': 'Mình có thể kể về nhạc sĩ, ca sĩ, nhóm nhạc quốc tế: ai viết bài / sản xuất cho ai, ai chịu ảnh hưởng của ai, '
            'thành viên nhóm, ai tách nhóm hát solo, hãng đĩa, ai lập hãng, tranh chấp với hãng đĩa, người thân, thể loại, tiểu sử.',
}.get(DOMAIN)

# Bảng thay cụm (thứ tự: cụm dài / cụ thể trước cụm ngắn). Áp cho mọi văn bản đi qua ap().
THAY = {
    'intl': [
        # lời chào (server.py) và câu xã giao (tu_nhien.py): đồ thị quốc tế không có thầy trò / cuộc thi / bài hát
        ('ai viết bài cho ai, ai hát cùng ai, thầy trò ở các cuộc thi, nhóm nhạc, công ty',
         'ai viết / sản xuất cho ai, ai chịu ảnh hưởng của ai, nhóm nhạc, ai tách nhóm hát solo, hãng đĩa'),
        ('ca sĩ, nhạc sĩ, bài hát, ai hát cùng ai, ai viết bài cho ai, giải thưởng, cuộc thi…',
         'ca sĩ, nhạc sĩ, nhóm nhạc, ai viết / sản xuất cho ai, ai chịu ảnh hưởng của ai, hãng đĩa…'),
        ('tiểu sử nghệ sĩ, bài hát của họ', 'tiểu sử nghệ sĩ, nhóm nhạc và hãng đĩa của họ'),
        ('nghệ sĩ, bài hát, các lần song ca, giải thưởng', 'nghệ sĩ, nhóm nhạc, ai viết / sản xuất cho ai, ảnh hưởng, hãng đĩa'),
        ('ca sĩ, nhạc sĩ hay bài hát nào', 'ca sĩ, nhạc sĩ hay nhóm nhạc nào'),
        ('nghệ sĩ hay bài hát nào', 'nghệ sĩ hay nhóm nhạc nào'),
        ('tìm hiểu ai hay bài nào trước', 'tìm hiểu nghệ sĩ hay nhóm nhạc nào trước'),
        # thẻ "Điều thú vị trong mạng" (index.html; dữ liệu app/data/kham_pha_intl.json sinh bằng analysis/explore_intl.py)
        (', bài «${esc(x.bai)}»', ', «${esc(x.bai)}»'),
        ('Đồ thị đoán trước được hợp tác', 'Đồ thị đoán ra quan hệ bị giấu'),
        ('Chỉ dùng dữ liệu đến ${d.moc}: 20 cặp được đoán đầu tiên có <b>${fmt(d.p_at_20,0)}%</b> thật sự hợp tác về sau',
         'Giấu ngẫu nhiên ${d.moc}% quan hệ: 20 cặp được đoán đầu tiên có <b>${fmt(d.p_at_20,0)}%</b> đúng là quan hệ bị giấu'),
        ('Cây thầy – trò', 'Cây ảnh hưởng'),
        ('${x.hoc_tro} học trò, ${x.hau_due} người qua các đời', '${x.hoc_tro} nghệ sĩ chịu ảnh hưởng trực tiếp, ${x.hau_due} người qua các thế hệ'),
        ('Nhiều giải nhất', 'Sản xuất cho nhiều nghệ sĩ nhất'),
        ('${x.so_chuoi} giải khác nhau', '${x.so_chuoi} nghệ sĩ'),
        ('ai hát cùng ai, ai viết bài cho ai, giải thưởng, cuộc thi…', 'ai viết bài / sản xuất cho ai, ai chịu ảnh hưởng của ai, hãng đĩa…'),
        # mô tả chỉ số mạng trên giao diện: đồ thị quốc tế không có song ca / thầy – trò
        ('Nghệ sĩ có quan hệ trực tiếp (song ca, sáng tác, thầy – trò…)', 'Nghệ sĩ có quan hệ trực tiếp (sáng tác, sản xuất, ảnh hưởng, thành viên…)'),
        ('Cộng dồn số lần cộng tác (song ca nhiều bài được tính nhiều lần)', 'Cộng dồn số lần cộng tác (viết / sản xuất nhiều bài được tính nhiều lần)'),
        ('họ từng hợp tác với ai hay đoạt giải gì', 'họ chịu ảnh hưởng của ai hay ký với hãng đĩa nào'),
        ('các lần song ca, giải thưởng', 'ai viết / sản xuất cho ai, ảnh hưởng, hãng đĩa'),
        ('ai hát cùng ai, thầy trò ở cuộc thi, công ty, giải thưởng', 'ai sản xuất cho ai, ai chịu ảnh hưởng của ai, hãng đĩa'),
        ('cuộc thi hay giải thưởng nhạc Việt', 'hãng đĩa hay thể loại nhạc quốc tế'),
        ('âm nhạc / nghệ sĩ Việt', 'âm nhạc / nhạc sĩ, ca sĩ quốc tế'),
        ('mạng nghệ sĩ âm nhạc Việt Nam', 'mạng nhạc sĩ, ca sĩ quốc tế'),
        ('âm nhạc Việt Nam', 'âm nhạc quốc tế'),
        ('nghệ sĩ nhạc Việt', 'nhạc sĩ, ca sĩ quốc tế'),
        ('nhóm nhạc Việt Nam', 'nhóm nhạc quốc tế'),
        ('Một thế kỷ nhạc Việt', 'Nhạc quốc tế'),
        ('vũ trụ nhạc Việt', 'mạng nhạc quốc tế'),
        ('nhạc Việt', 'nhạc quốc tế'),
        ('Nhạc Việt', 'Nhạc quốc tế'),
    ],
}.get(DOMAIN, [])
_RX = re.compile('|'.join(re.escape(a) for a, _ in THAY)) if THAY else None
_TO = dict(THAY)

# Nhãn chi tiết 'bai' trên cạnh: đồ thị quốc tế ghi lẫn bài hát và album trong cùng danh sách works → 'tác phẩm'.
NHAN_BAI = 'tác phẩm' if INTL else 'bài'


def ap(text):
    """Văn bản theo lĩnh vực; 'vn' trả nguyên văn. Nhận cả chuỗi lẫn list / tuple chuỗi."""
    if _RX is None or text is None:
        return text
    if isinstance(text, (list, tuple)):
        return type(text)(ap(t) for t in text)
    return _RX.sub(lambda m: _TO[m.group(0)], text)


# ---- Nhãn tiếng Việt cho giá trị / nút của đồ thị quốc tế (thể loại, nhạc cụ) – app/data/nhan_vi_intl.json ----
_NHAN = {}
_RE_NGUOI_CHOI = re.compile(r'(?i)^(?:nghệ sĩ|người chơi|người chơi đàn|nhạc công|tay)\s+')


def _bang():
    if not _NHAN:
        import json
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'nhan_vi_intl.json')
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            d = {}
        _NHAN['nhac_cu'] = {k.lower(): v for k, v in (d.get('nhac_cu') or {}).items()}
        _NHAN['the_loai'] = {k.lower(): v for k, v in (d.get('the_loai') or {}).items()}
    return _NHAN


def nhan_nhac_cu(en, vi=None):
    """Nhãn hiển thị của một nhạc cụ: bảng → nhãn Việt (bỏ tiền tố chỉ NGƯỜI chơi: 'nghệ sĩ guitar' là nghề, không phải nhạc cụ) → nhãn Anh."""
    b = _bang()['nhac_cu']
    if en and en.strip().lower() in b:
        return b[en.strip().lower()]
    v = _RE_NGUOI_CHOI.sub('', (vi or '').strip())
    return v or (en or '').strip()


def nhan_the_loai(en, vi=None):
    """Nhãn hiển thị của một thể loại: bảng → name_vi / nhãn Việt → 'X music' đọc là 'nhạc X' → nhãn Anh."""
    b = _bang()['the_loai']
    if en and en.strip().lower() in b:
        return b[en.strip().lower()]
    if vi and vi.strip():
        return vi.strip()
    m = re.match(r'(?i)^(.+?)\s+music$', (en or '').strip())
    return f'nhạc {m.group(1)}' if m else (en or '').strip()


def ten_hien_thi(rows):
    """Đồ thị quốc tế: nút thể loại (DONG_NHAC) hiển thị bằng nhãn Việt (nhan_the_loai); tên Anh giữ làm bí danh để vẫn nhận ra khi người
    dùng gõ tên Anh. Lĩnh vực 'vn' trả nguyên. rows: danh sách dict có id / name / type / aliases / name_vi."""
    if not INTL:
        return rows
    out = []
    for r in rows:
        if r.get('type') == 'DONG_NHAC':
            v = nhan_the_loai(r.get('name'), r.get('name_vi'))
            if v and v != r.get('name'):
                # đợt O (cờ INTL_NHAC_X): nhãn Việt lấy từ bảng / name_vi («nhạc đồng quê») thì cách gọi lai «nhạc country» (X music → nhạc X)
                # vẫn là bí danh, để «có hát nhạc country không» liên kết được nút thể loại
                m_ = re.match(r'(?i)^(.+?)\s+music$', (r.get('name') or '').strip())
                lai = [f'nhạc {m_.group(1).strip()}'] if m_ and os.environ.get('INTL_NHAC_X', '1') != '0' else []
                r = {**r, 'name': v, 'name_en': r.get('name'), 'aliases': list(dict.fromkeys(list(r.get('aliases') or []) + [r.get('name')] + lai))}
        out.append(r)
    return out
