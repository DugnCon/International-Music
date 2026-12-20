"""Adapter: map the international graph's edge properties onto the property names the QA app reads (rerunnable, idempotent).

The intl builder writes  works (list of song / album titles), year, tu / den (ISO dates)  on edges; the app (Cypher in
catalog_answers, pipeline, server, chi_tiet …) reads  bai (titles joined with '; ', split by chi_tiet.DS_TACH), nam,
tu_nam, den_nam.  Derived properties are recomputed from the source properties every run, the source ones are kept.

Run after every (re)load of the intl graph into Neo4j (bolt from .env / NEO4J_URI):
    python3 intl/prepare_app_graph.py
then intl/app_attributes.py, then intl/network_props.py (it reads thuoc_tinh.json written by app_attributes), then restart the app.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from common import neo4j_driver  # noqa: E402

STEPS = [
    # works → bai: one string, titles separated by '; ' (same separator the app splits on)
    ('bai', "MATCH ()-[e]->() WHERE e.works IS NOT NULL AND size(e.works) > 0 "
            "SET e.bai = reduce(s = '', w IN e.works | s + CASE s WHEN '' THEN '' ELSE '; ' END + w) RETURN count(e) AS n"),
    # year (int) → nam when the edge has no nam of its own
    ('nam', "MATCH ()-[e]->() WHERE e.year IS NOT NULL AND e.nam IS NULL SET e.nam = e.year RETURN count(e) AS n"),
    # tu / den ISO dates → tu_nam / den_nam (only a leading 4-digit year counts; junk like 'http://www' is skipped)
    ('tu_nam', "MATCH ()-[e]->() WHERE e.tu IS NOT NULL AND toString(e.tu) =~ '(1[89]|20)\\\\d\\\\d.*' "
               "SET e.tu_nam = toInteger(substring(toString(e.tu), 0, 4)) RETURN count(e) AS n"),
    ('den_nam', "MATCH ()-[e]->() WHERE e.den IS NOT NULL AND toString(e.den) =~ '(1[89]|20)\\\\d\\\\d.*' "
                "SET e.den_nam = toInteger(substring(toString(e.den), 0, 4)) RETURN count(e) AS n"),
    # left the group to go solo = former member: same status value as THANH_VIEN {trang_thai: 'da_roi'}
    ('trang_thai', "MATCH ()-[e:TACH_NHOM_SOLO]->() WHERE e.trang_thai IS NULL SET e.trang_thai = 'da_roi' RETURN count(e) AS n"),
]


# detail → bai (đồ thị core_final không còn works / bai; tên tác phẩm nằm trong detail, lẫn với mô tả «2010 debut album», «songs»,
# «American Recordings era»). Luật chung, không theo tên: lấy các đoạn trong ngoặc kép / «»; không có thì đoạn trong ngoặc cuối
# câu mô tả («… produce the record (The Unforgettable Fire)»); không có nữa thì cả detail nếu nó có dạng tên tác phẩm: ≤ 8 từ, từ đầu
# viết hoa / chữ số, ≥ 60 % từ (bỏ hư từ) viết hoa và từ cuối viết hoa (tên tác phẩm không kết thúc bằng danh từ thường như album / era).
DETAIL_RELS = ('SANG_TAC', 'SAN_XUAT_CHO')
_SMALL = {'a', 'an', 'the', 'of', 'and', 'or', 'in', 'on', 'at', 'to', 'for', 'with', 'by', 'from', 'my', 'me', 'you', 'is', 'it', '&'}
import re  # noqa: E402


def _title_like(t):
    t = re.sub(r'\s*\betc\.?$', '', t.strip(' .,;:'))
    ws = t.split()
    if not ws or len(ws) > 8 or not (ws[0][:1].isupper() or ws[0][:1].isdigit() or ws[0][:1] in '\'"('):
        return None
    big = [w for w in ws if w.lower() not in _SMALL]
    cap = [w for w in big if w[:1].isupper() or w[:1].isdigit() or w[:1] in '(\'"']
    last = ws[-1].strip('()"\'')
    if not big or len(cap) < 0.6 * len(big) or not (last[:1].isupper() or last[:1].isdigit()):
        return None
    if re.fullmatch(r'(?:19|20)\d\d(?:s)?', t) or (re.fullmatch(r'(?:19|20)\d\d(?:s)?', ws[0]) and len(ws) > 1 and ws[1][:1].islower()):
        return None   # «2006 releases …», «1990s work»: năm + mô tả
    return t


def titles_from_detail(d):
    d = str(d or '').strip()
    if not d:
        return []
    q = [x.strip() for x in re.findall(r'["“«]([^"”»]{2,80})["”»]', d)]
    if q:
        return list(dict.fromkeys(x for x in q if x))
    work_ = r'\b(?:albums?|records?|singles?|songs?|LPs?|EPs?|tracks?|soundtracks?)\b'
    m = re.search(r'\(([^()]{2,80})\)\s*$', d)
    if m and re.search(work_, d[:m.start()], re.I):   # «… produce the record (The Unforgettable Fire)»
        t = _title_like(m.group(1))
        if t:
            return [t]
    m = re.search(work_ + r'\s+(?:on|from|for|of|called|titled)\s+(.+)$', d, re.I)   # «songs on Dead Ringer»
    if m:
        t = _title_like(m.group(1))
        return [t] if t else []
    t = _title_like(d)
    return [t] if t else []


def detail_titles(s, write):
    rows = list(s.run("MATCH ()-[e]->() WHERE type(e) IN $rels AND e.detail IS NOT NULL AND e.works IS NULL "
                      "AND (e.bai IS NULL OR e.bai_nguon = 'detail') RETURN elementId(e) AS id, e.detail AS d", rels=list(DETAIL_RELS)))
    upd = [(r['id'], '; '.join(titles_from_detail(r['d']))) for r in rows]
    upd = [(i, b) for i, b in upd if b]
    if write:
        s.run("UNWIND $u AS x MATCH ()-[e]->() WHERE elementId(e) = x[0] SET e.bai = x[1], e.bai_nguon = 'detail'", u=upd)
    return len(rows), upd


def main():
    dry = '--thu' in sys.argv   # chỉ đếm / in mẫu, không ghi
    d = neo4j_driver()
    print('neo4j:', os.environ.get('NEO4J_URI'), '(thử, không ghi)' if dry else '')
    with d.session() as s:
        if not dry:
            for name, cy in STEPS:
                print(f'{name}: {s.run(cy).single()["n"]} cạnh')
        n, upd = detail_titles(s, not dry)
        print(f'bai từ detail: {len(upd)} / {n} cạnh có detail')
        if dry:
            import random
            for i, b in random.Random(1).sample(upd, min(40, len(upd))):
                print('   ', b)
    d.close()


if __name__ == '__main__':
    main()
