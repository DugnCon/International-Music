"""Kho đoạn văn enwiki cho ứng dụng quốc tế (APP_DOMAIN=intl) – bản quốc tế của app/data/doan_van.jsonl.

Đọc bản dump cục bộ data/intl/enwiki_intl.sqlite (bảng pages: qid, title, rev_id, wikitext_z) – KHÔNG gọi API Wikipedia/Wikidata.
Mỗi trang lấy: phần mở đầu (lead) + các mục EARLY / CAREER / STYLE theo đúng luật phân mục của intl/build_corpus.py
(section_kind: "Musical style and influences", "Career", "1990s", "Early life"…; Personal life / Discography / Awards… bị loại).
Đoạn = một dòng văn xuôi của wikitext (bỏ danh sách, bảng, khuôn mẫu không giữ, chú thích); mỗi đoạn kèm danh sách câu đã tách.

Khoá theo QID (node_id = 'en:<QID>'), nên giữ nguyên qua lần dựng lại đồ thị cuối (id nút của đồ thị quốc tế là en:<QID>).

Ra:
  app/data/doan_van_intl.jsonl  {node_id, qid, title, muc, loai, thu_tu, doan, cau[]}  (cùng khoá node_id/muc/thu_tu/doan với bản VN)
  app/data/trang_intl.json      {QID: {title, rev_id, url}}  – ánh xạ QID → tên trang en / URL en.wikipedia (ảnh, tóm tắt, nguồn)

Dùng:
  python intl/build_doan_van.py                       # mọi trang trong corpus_core_v1/artists.json (1.896 trang lõi)
  python intl/build_doan_van.py --pages ds.txt        # chỉ các QID trong tệp (mỗi dòng một QID); gộp vào kho có sẵn
  python intl/build_doan_van.py --artists FILE.json   # danh sách nghệ sĩ khác (list {qid, ...})
Chạy lại an toàn: ghi tệp tạm rồi đổi tên; --pages thay đúng các trang được nêu, giữ các trang khác.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = Path(os.environ.get('INTL_MAIN', Path(__file__).resolve().parents[1]))            # cây dữ liệu / mã dựng corpus quốc tế
sys.path.insert(0, str(MAIN / 'intl'))
import build_corpus as BC                          # noqa: E402  render / split_sents / section_kind / KEEP_TPL – cùng luật với corpus
import mwparserfromhell as mw                      # noqa: E402

DB = MAIN / 'data' / 'intl' / 'enwiki_intl.sqlite'
ARTISTS = MAIN / 'data' / 'intl' / 'loc' / 'corpus_core_v1' / 'artists.json'
OUT = ROOT / 'app' / 'data' / 'doan_van_intl.jsonl'
PAGES_OUT = ROOT / 'app' / 'data' / 'trang_intl.json'
CHI_MUC = ROOT / 'app' / 'data' / 'chi_muc_intl' / 'doan.jsonl'   # kho truy hồi (text_retrieval, TRUY=1) – chỉ văn bản, KHÔNG vector
ENTITIES = MAIN / 'data' / 'intl' / 'loc' / 'corpus_core_v1' / 'entities.jsonl'
MAX_CHAR = 450                                     # như app/offline/build_index.py: ≤ 3 câu, ≤ 450 ký tự mỗi mẩu
KEEP_KIND = ('EARLY', 'CAREER', 'STYLE')
LEAD = 'Mở đầu'                                    # tên mục mở đầu như bản VN (server /api/bai, dialogue.introduce)


def _clean_code(text):
    """wikitext → Wikicode đã bỏ chú thích, bình luận, bảng, khuôn mẫu không giữ (infobox, cite, hatnote…)."""
    text = re.sub(r'(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->', '', text)
    text = re.sub(r'(?s)\{\|.*?\|\}', '', text)
    code = mw.parse(text, skip_style_tags=True)
    for tp in code.filter_templates(recursive=False):
        if not BC.KEEP_TPL.match(str(tp.name).strip()):
            try:
                code.remove(tp)
            except ValueError:
                pass
    return code


def _paragraphs(text):
    out = []
    for line in str(_clean_code(text)).split('\n'):
        line = line.strip()
        if not line or line.startswith(('|', '{', '}', '!', '*', '#', ':', ';', '[[File:', '[[Image:', '[[Category:', '__')):
            continue
        t = BC.render(line)[0].replace('\xa0', ' ')
        t = re.sub(r'\(\s*(?:[;,]\s*)*\)', '', t)            # ngoặc rỗng sau khi bỏ khuôn phát âm / ngôn ngữ: "( , ; )"
        t = re.sub(r'\(\s*(?:[;,]\s*)+', '(', t)               # "( , ; born 1977)" → "(born 1977)"
        t = re.sub(r'\s*(?:[;,]\s*)+\)', ')', t)
        t = re.sub(r'[ \t]{2,}', ' ', t).replace(' ,', ',').replace(' .', '.').strip()
        if len(t) < 40 or len(t.split()) < 7:
            continue
        sents = [t[b:e].strip() for b, e in BC.split_sents(t)]
        out.append((t, [s for s in sents if len(s) >= 25]))
    return out


def page_passages(qid, title, wt):
    code = mw.parse(wt, skip_style_tags=True)
    rows, k = [], 0
    secs = code.get_sections(levels=[2, 3, 4, 5], include_lead=True, flat=True)
    stack = []
    for j, sec in enumerate(secs):
        hs = sec.filter_headings()
        if j == 0 and not hs:
            head, kind, body = LEAD, 'LEAD', str(sec)
        elif not hs:
            continue
        else:
            head = re.sub(r"'{2,}", '', hs[0].title.strip_code()).strip()   # tên mục không giữ ''nghiêng'' / '''đậm'''
            lvl = hs[0].level
            stack = [x for x in stack if x[0] < lvl]
            parent = stack[-1][1] if stack else None
            kind = BC.section_kind(head, parent)
            stack.append((lvl, kind))
            if kind not in KEEP_KIND:
                continue
            body = str(sec).split('\n', 1)[1] if '\n' in str(sec) else ''
        for para, sents in _paragraphs(body):
            rows.append({'node_id': f'en:{qid}', 'qid': qid, 'title': title, 'muc': head, 'loai': kind, 'thu_tu': k, 'doan': para, 'cau': sents})
            k += 1
    return rows


def write_chi_muc(store, out=CHI_MUC):
    """Mẩu truy hồi dạng app/data/chi_muc/doan.jsonl (nguon 'wiki', nhom 'tieu_su') từ toàn bộ kho đoạn văn: '<tên> (<mục>): câu…'.
    Vector KHÔNG lưu trên máy chủ: dịch vụ vec_vast trên Vast nhúng và giữ bộ đệm theo băm văn bản khi được hỏi (/score)."""
    names = {}
    if ENTITIES.exists():
        for l in open(ENTITIES, encoding='utf-8'):
            e = json.loads(l)
            names[e['qid']] = e['name']
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(out.with_suffix('.jsonl.tmp'), 'w', encoding='utf-8') as f:
        for l in open(store, encoding='utf-8'):
            d = json.loads(l)
            nm = re.sub(r'\s*\(.*\)$', '', names.get(d['qid']) or d['title'])
            cur = []
            for c in d['cau'] or [d['doan']]:
                if cur and (len(' '.join(cur + [c])) > MAX_CHAR or len(cur) >= 3):
                    f.write(json.dumps({'text': f"{nm} ({d['muc']}): " + ' '.join(cur), 'ids': [d['node_id']], 'nhom': 'tieu_su', 'nguon': 'wiki'}, ensure_ascii=False) + '\n')
                    n += 1
                    cur = []
                cur.append(c[:MAX_CHAR])
            if cur:
                f.write(json.dumps({'text': f"{nm} ({d['muc']}): " + ' '.join(cur), 'ids': [d['node_id']], 'nhom': 'tieu_su', 'nguon': 'wiki'}, ensure_ascii=False) + '\n')
                n += 1
    os.replace(out.with_suffix('.jsonl.tmp'), out)
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pages', help='tệp QID (mỗi dòng một QID): chỉ dựng lại các trang này, giữ phần còn lại của kho')
    ap.add_argument('--artists', default=str(ARTISTS))
    ap.add_argument('--out', default=str(OUT))
    ap.add_argument('--pages-out', default=str(PAGES_OUT))
    ap.add_argument('--chi-muc', default=str(CHI_MUC), help="tệp mẩu truy hồi; '' = không ghi")
    ap.add_argument('--chi-muc-only', action='store_true', help='chỉ sinh lại tệp mẩu truy hồi từ kho đoạn văn có sẵn')
    a = ap.parse_args()
    if a.chi_muc_only:
        print(json.dumps({'chi_muc': write_chi_muc(a.out, a.chi_muc)}))
        return
    arts = json.load(open(a.artists, encoding='utf-8'))
    want = [x['qid'] for x in arts]
    only = None
    if a.pages:
        only = {l.strip().split()[0] for l in open(a.pages, encoding='utf-8') if l.strip() and not l.startswith('#')}
        want = [q for q in dict.fromkeys(want + sorted(only)) if q in only]
    db = sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=120)
    out_p, pages_p = Path(a.out), Path(a.pages_out)
    keep_rows, meta = [], {}
    if only is not None and out_p.exists():
        keep_rows = [l for l in open(out_p, encoding='utf-8') if json.loads(l)['qid'] not in only]
        meta = json.load(open(pages_p, encoding='utf-8')) if pages_p.exists() else {}
    n_rows, n_pages, missing = 0, 0, []
    tmp = out_p.with_suffix('.jsonl.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        f.writelines(keep_rows)
        for q in want:
            r = db.execute('SELECT title, rev_id, wikitext_z FROM pages WHERE qid=?', (q,)).fetchone()
            if not r or not r[2]:
                missing.append(q)
                continue
            title, rev, z = r
            meta[q] = {'title': title, 'rev_id': rev, 'url': 'https://en.wikipedia.org/wiki/' + title.replace(' ', '_')}
            rows = page_passages(q, title, zlib.decompress(z).decode())
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
            n_rows += len(rows)
            n_pages += bool(rows)
    os.replace(tmp, out_p)
    tmp2 = pages_p.with_suffix('.json.tmp')
    tmp2.write_text(json.dumps(meta, ensure_ascii=False, indent=0), encoding='utf-8')
    os.replace(tmp2, pages_p)
    n_cm = write_chi_muc(out_p, a.chi_muc) if a.chi_muc else 0
    print(json.dumps({'trang_yeu_cau': len(want), 'trang_co_doan': n_pages, 'doan_moi': n_rows, 'doan_giu': len(keep_rows),
                      'khong_co_trang': missing[:20], 'so_khong_co_trang': len(missing), 'ra': str(out_p), 'manh_truy_hoi': n_cm}, ensure_ascii=False))


if __name__ == '__main__':
    main()
