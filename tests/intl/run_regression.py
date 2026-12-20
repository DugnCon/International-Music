"""Chạy bộ hồi quy intl (tests/intl/cases.json) trên app 8768, TUẦN TỰ (endpoint LLM dùng chung), rồi báo đạt / trượt theo lớp và thời gian
từng bước (r['vet']['gio'] do pipeline ghi: hieu_cau_tong, phan_tich_mang, tang1, truy_hoi_tong … và tổng thời gian gọi).

Ô kiểm của một ca ('kiem'), chấm trên lượt CUỐI:
  văn bản  : co_mot / co_het / khong / mo_dau / cong_cu (như cũ);
  khung    : 'khung' = [{relation, catalog, type, subject, object, phep, an_so}] – kiểu cổng VN, chỉ ô có ghi được so ('relation' khớp relation
             hoặc khoá danh mục; giá trị danh sách = một trong các giá trị);
  đáp án   : 'ids' (đúng tập id nút), 'ids_co' (phải có), 'ids_khong' (không được có) – id lấy từ focus_sau của lượt + dap_an.ids.
Cổng chặn trước khi khởi động lại: scripts/cong_hoi_quy_intl.py (so với mốc, chặn đúng → sai).

  python3 tests/intl/run_regression.py --nhan truoc            # chạy, lưu tests/intl/ket_qua/truoc.json
  python3 tests/intl/run_regression.py --nhan sau --lop mang   # chỉ một lớp (tiền tố)
  python3 tests/intl/run_regression.py --so truoc sau           # so hai lần chạy (không gọi app)
"""
import argparse
import collections as C
import json
import re
import sys
import time
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
URL = 'http://127.0.0.1:8768/api/tc/hoi'


def ask(q, cid, timeout=300):
    req = urllib.request.Request(URL, data=json.dumps({'cau_hoi': q, 'conv_id': cid, 'llm': True}).encode(), headers={'Content-Type': 'application/json'})
    t = time.time()
    try:
        r = json.load(urllib.request.urlopen(req, timeout=timeout))
    except Exception as ex:
        return {'tra_loi': '', 'loi': str(ex)[:200]}, time.time() - t
    return r, time.time() - t


def _vet_gon(v, r=None, turn=None):
    """Vết rút gọn để lần nguyên nhân: mã luật đã chạy (rule_trace), khung cuối mỗi ý (quan hệ, khoá danh mục, loại, phép, neo) và id nút đáp án
    (như cổng VN scripts/cong_hoi_quy.dap_an: nút lượt này tạo ra trong focus_sau từ câu trả lời / danh sách hiển thị, cộng dap_an.ids)."""
    sub = ((v.get('nlu') or {}).get('sub') or [])
    ids = {it.get('node_id') for it in v.get('focus_sau') or [] if isinstance(it, dict) and (turn is None or it.get('luot_tao') == turn)
           and it.get('nguon') in ('cau_tra_loi', 'danh_sach_hien_thi')}
    ids |= set(((r or {}).get('dap_an') or {}).get('ids') or [])
    return {'luat': [x.get('ma') for x in v.get('luat') or [] if isinstance(x, dict)],
            'khung': [{k: x.get(k) for k in ('relation', 'catalog', 'type', 'phep', 'subject', 'object', 'an_so', 'thanh_vien', 'ke_thua')} for x in sub if isinstance(x, dict)],
            'dap_an_ids': sorted(i for i in ids if i), 'tang1': v.get('tang1_y'), 'via': v.get('via')}


O_KHUNG = ('relation', 'type', 'subject', 'object', 'catalog', 'phep', 'an_so')


def check_khung(mong, khung):
    """Kiểu VN: mỗi ý mong đợi (chỉ các ô có ghi) phải khớp ý cùng vị trí. 'relation' khớp khi bằng relation hoặc khoá danh mục (catalog)
    của ý; giá trị là danh sách = một trong các giá trị."""
    why = []
    for i, a in enumerate(mong):
        b = khung[i] if i < len(khung) else {}
        for o in O_KHUNG:
            if o not in a:
                continue
            ok_vals = a[o] if isinstance(a[o], list) else [a[o]]
            got = [b.get(o)] + ([b.get('catalog')] if o == 'relation' else [])
            if not any(g in ok_vals for g in got):
                why.append(f'khung[{i}].{o}={b.get(o)!r}≠{a[o]!r}')
    if len(khung) < len(mong):
        why.append(f'so_y={len(khung)}<{len(mong)}')
    return why


def check_ids(kiem, ids):
    """id nút đáp án: 'ids' = đúng tập này; 'ids_co' = phải có đủ; 'ids_khong' = không được có."""
    why, s = [], set(ids or [])
    if kiem.get('ids') is not None and s != set(kiem['ids']):
        why.append(f'ids={sorted(s)[:6]}≠{sorted(kiem["ids"])[:6]}')
    if kiem.get('ids_co') and not set(kiem['ids_co']) <= s:
        why.append('thieu_id:' + ','.join(sorted(set(kiem['ids_co']) - s)[:4]))
    bad = sorted(set(kiem.get('ids_khong') or []) & s)
    if bad:
        why.append('co_id_sai:' + ','.join(bad[:4]))
    return why


def check(kiem, r):
    """Danh sách lý do trượt (rỗng = đạt)."""
    a = (r.get('tra_loi') or '')
    al = a.lower()
    why = []
    if r.get('loi'):
        return ['loi_may_chu: ' + r['loi']]
    if not a.strip():
        why.append('tra_loi_rong')
    if kiem.get('co_mot') and not any(s.lower() in al for s in kiem['co_mot']):
        why.append('thieu_dap_an')
    if kiem.get('co_het') and not all(s.lower() in al for s in kiem['co_het']):
        why.append('thieu_mot_phan')
    bad = [s for s in kiem.get('khong') or [] if s.lower() in al]
    if bad:
        why.append('co_ten_sai:' + ','.join(bad[:3]))
    if kiem.get('cong_cu') and r.get('cong_cu') not in kiem['cong_cu']:
        why.append(f'cong_cu={r.get("cong_cu")}')
    if kiem.get('mo_dau') and not re.match(kiem['mo_dau'], a.strip()):
        why.append('mo_dau_sai')
    v = r.get('vet') or {}
    if kiem.get('khung'):
        why += check_khung(kiem['khung'], v.get('khung') or [])
    why += check_ids(kiem, v.get('dap_an_ids'))
    return why


def lop_goc(l):
    return re.sub(r'_(?:xuoi|nguoc)$', '', l)


def run(args):
    cases = json.load(open(HERE / (args.tep or 'cases.json'), encoding='utf-8'))
    if args.lop:
        cases = [c for c in cases if c['lop'].startswith(args.lop)]
    if args.id:
        cases = [c for c in cases if c['id'] in args.id]
    out = []
    t0 = time.time()
    for k, c in enumerate(cases, 1):
        cid = 'w12-' + uuid.uuid4().hex[:8]
        turns = []
        for n_, q in enumerate(c['hoi'], 1):
            r, dt = ask(q, cid)
            turns.append({'q': q, 'a': r.get('tra_loi'), 'cong_cu': r.get('cong_cu'), 'via': r.get('via'), 'giay': round(dt, 2),
                          'gio': (r.get('vet') or {}).get('gio') or {}, 'loi': r.get('loi'), 'vet': _vet_gon(r.get('vet') or {}, r, n_)})
        last = turns[-1]
        why = check(c['kiem'], {'tra_loi': last['a'], 'cong_cu': last['cong_cu'], 'loi': last['loi'], 'vet': last['vet']})
        out.append({**c, 'luot': turns, 'dat': not why, 'ly_do': why})
        if args.verbose or why:
            print(f'[{k}/{len(cases)}] {"ĐẠT " if not why else "TRƯỢT"} {c["id"]} {c["hoi"][-1]!r} → {(last["a"] or "")[:110]!r} {why}', flush=True)
    res = {'nhan': args.nhan, 'thoi_diem': time.strftime('%Y-%m-%d %H:%M:%S'), 'tong_giay': round(time.time() - t0, 1), 'ca': out}
    (HERE / 'ket_qua').mkdir(exist_ok=True)
    (HERE / 'ket_qua' / f'{args.nhan}.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    report(res)


def report(res):
    by = C.defaultdict(lambda: [0, 0])
    for c in res['ca']:
        by[lop_goc(c['lop'])][0] += c['dat']
        by[lop_goc(c['lop'])][1] += 1
    tot = sum(v[0] for v in by.values()), sum(v[1] for v in by.values())
    print(f'\n== {res["nhan"]} ({res["thoi_diem"]}, {res["tong_giay"]} s): đạt {tot[0]}/{tot[1]} = {100 * tot[0] / max(1, tot[1]):.1f}%')
    for l, (a, n) in sorted(by.items()):
        print(f'  {l:28s} {a:3d}/{n:<3d} {100 * a / n:5.1f}%')
    steps = C.defaultdict(list)
    wall = [t['giay'] for c in res['ca'] for t in c['luot']]
    for c in res['ca']:
        for t in c['luot']:
            for k, v in (t.get('gio') or {}).items():
                if isinstance(v, (int, float)):
                    steps[k].append(v)
    wall.sort()
    if wall:
        print(f'  thời gian mỗi lượt (giây, gọi HTTP): tb {sum(wall) / len(wall):.2f} | trung vị {wall[len(wall) // 2]:.2f} | p90 {wall[int(len(wall) * 0.9)]:.2f} | max {wall[-1]:.2f}')
    for k, v in sorted(steps.items(), key=lambda kv: -sum(kv[1])):
        print(f'    bước {k:22s} tb {sum(v) / len(v):6.3f} s  (n={len(v)}, tổng {sum(v):7.1f} s)')


def compare(a, b):
    A = json.load(open(HERE / 'ket_qua' / f'{a}.json', encoding='utf-8'))
    B = json.load(open(HERE / 'ket_qua' / f'{b}.json', encoding='utf-8'))
    report(A)
    report(B)
    pa = {c['id']: c for c in A['ca']}
    up = [c['id'] for c in B['ca'] if c['dat'] and c['id'] in pa and not pa[c['id']]['dat']]
    down = [c['id'] for c in B['ca'] if not c['dat'] and c['id'] in pa and pa[c['id']]['dat']]
    print(f'\nĐạt mới ({len(up)}): {", ".join(up)}')
    print(f'Hỏng mới ({len(down)}): {", ".join(down)}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--nhan', default=time.strftime('chay_%m%d_%H%M'))
    ap.add_argument('--tep', help='tệp ca khác cases.json, vd heldout_bb.json (bộ giữ ngoài, chấm tay theo dap_an)')
    ap.add_argument('--url', help='địa chỉ /api/tc/hoi khác (vd. bản cũ chạy cổng tạm)')
    ap.add_argument('--lop')
    ap.add_argument('--id', nargs='*')
    ap.add_argument('--so', nargs=2)
    ap.add_argument('-v', '--verbose', action='store_true')
    a = ap.parse_args()
    if a.url:
        URL = a.url
    if a.so:
        compare(*a.so)
    else:
        run(a)
