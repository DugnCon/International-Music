"""Cổng hồi quy cho app hỏi đáp QUỐC TẾ (APP_DOMAIN=intl) – chạy TRƯỚC khi khởi động lại 8768, giống scripts/cong_hoi_quy.py của VN.

Khác bản VN: chạy qua HTTP trên một cổng cho trước (app thử dựng từ cùng cây mã, vd cổng tạm 8781 – KHÔNG gọi 8765 / 8768 khi đang thử),
TUẦN TỰ (endpoint LLM dùng chung). Mỗi ca chấm như tests/intl/run_regression.py (văn bản + khung + id đáp án nếu ca có ghi), rồi so lượt
cuối với MỐC tests/intl/moc_intl.json:
  - CHẶN (thoát 1) khi một ca ĐẠT trong mốc mà nay: trượt, hoặc khung lượt cuối đổi (relation / khoá danh mục / type / subject / object),
    hoặc tập id nút đáp án đổi. Ca on_dinh=false (dao động giữa hai lần tạo mốc) chỉ được miễn đổi khung / id (cảnh báo) – nếu trượt
    kỳ vọng thì vẫn chặn;
  - ca SAI trong mốc mà nay đạt → cập nhật mốc (sai → đúng); ca mới → thêm vào mốc;
  - bị chặn thì KHÔNG ghi mốc (mốc không bao giờ bị nới); luôn ghi một dòng vào tests/intl/lich_su_loi_intl.jsonl (lớp → số ca trượt).

  python3 scripts/cong_hoi_quy_intl.py --cong 8781 --tao-moc                  # lần đầu: tạo mốc
  python3 scripts/cong_hoi_quy_intl.py --cong 8781 --tao-moc --ra /tmp/moc2.json   # tạo mốc lần hai (không ghi đè)
  python3 scripts/cong_hoi_quy_intl.py --moc-lan-hai /tmp/moc2.json           # đánh dấu ca dao động (on_dinh=false)
  python3 scripts/cong_hoi_quy_intl.py --cong 8781                            # cổng: so với mốc, chặn đúng → sai
Mặc định chạy cases.json + dictionary_cases.json (bộ có kiểm tự động); --tep để chọn bộ khác. Mốc gắn với đồ thị đang nạp: nạp đồ thị mới
thì tạo lại mốc (và soát danh sách 'khong' của ca, xem tests/intl/README.md).
"""
import argparse
import collections as C
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / 'tests' / 'intl'
sys.path.insert(0, str(DIR))
import run_regression as RR  # noqa: E402

MOC = DIR / 'moc_intl.json'
LICH_SU = DIR / 'lich_su_loi_intl.jsonl'
O_CHINH = ('relation', 'catalog', 'type', 'subject', 'object')


def khung_chinh(k):
    return [{o: x.get(o) for o in O_CHINH} for x in k or []]


def chay(cases, url):
    RR.URL = url
    out = {}
    for n, c in enumerate(cases, 1):
        cid = 'cong-' + uuid.uuid4().hex[:8]
        turns = []
        for t, q in enumerate(c['hoi'], 1):
            r, dt = RR.ask(q, cid)
            turns.append({'q': q, 'a': r.get('tra_loi'), 'cong_cu': r.get('cong_cu'), 'loi': r.get('loi'), 'vet': RR._vet_gon(r.get('vet') or {}, r, t)})
        last = turns[-1]
        why = RR.check(c['kiem'], {'tra_loi': last['a'], 'cong_cu': last['cong_cu'], 'loi': last['loi'], 'vet': last['vet']})
        out[c['id']] = {'lop': c['lop'], 'q': last['q'], 'dat': not why, 'ly_do': why, 'khung': khung_chinh(last['vet']['khung']),
                        'ids': last['vet']['dap_an_ids'], 'a': (last['a'] or '')[:300]}
        print(f'[{n}/{len(cases)}] {"ĐẠT " if not why else "TRƯỢT"} {c["id"]} {why if why else ""}', flush=True)
    return out


def so(m, t):
    """Khác biệt lượt cuối so với mốc (danh sách rỗng = như mốc)."""
    d = []
    if m['dat'] and not t['dat']:
        d.append(('dat', True, False, t['ly_do']))
    if m.get('khung') is not None and m['khung'] != t['khung']:
        d.append(('khung', m['khung'], t['khung']))
    if m.get('ids') is not None and set(m['ids']) != set(t['ids']):
        d.append(('ids', len(m['ids']), len(t['ids'])))
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cong', type=int, default=8781, help='cổng app thử (không dùng 8765)')
    ap.add_argument('--tep', nargs='*', default=['cases.json', 'dictionary_cases.json'])
    ap.add_argument('--tao-moc', action='store_true')
    ap.add_argument('--ra', help='ghi mốc vào tệp khác (tạo mốc lần hai)')
    ap.add_argument('--moc-lan-hai', help='mốc lần hai: ca khác nhau giữa hai mốc được đánh dấu on_dinh=false')
    a = ap.parse_args()
    if a.cong == 8765:
        raise SystemExit('8765 là app VN – cổng intl không chạy trên đó')
    if a.moc_lan_hai:
        m1 = json.loads(MOC.read_text(encoding='utf-8'))
        m2 = json.loads(Path(a.moc_lan_hai).read_text(encoding='utf-8'))['ca']
        for k, v in m1['ca'].items():
            if k in m2:
                v['on_dinh'] = v.get('on_dinh', True) and not so(v, m2[k]) and not so(m2[k], v)
        MOC.write_text(json.dumps(m1, ensure_ascii=False, indent=1), encoding='utf-8')
        print('ca dao động:', [k for k, v in m1['ca'].items() if v.get('on_dinh') is False])
        return
    t0 = time.time()
    cases = [c for f in a.tep for c in json.load(open(DIR / f, encoding='utf-8'))]
    res = chay(cases, f'http://127.0.0.1:{a.cong}/api/tc/hoi')
    if a.tao_moc:
        moc = {'tao_luc': time.strftime('%Y-%m-%d %H:%M'), 'tep': a.tep, 'ca': {k: {**v, 'on_dinh': True} for k, v in res.items()}}
        out = Path(a.ra) if a.ra else MOC
        out.write_text(json.dumps(moc, ensure_ascii=False, indent=1), encoding='utf-8')
        print(f'đã ghi mốc {out}: {sum(v["dat"] for v in res.values())}/{len(res)} ca đạt ({time.time() - t0:.0f}s)')
        return
    moc = json.loads(MOC.read_text(encoding='utf-8')) if MOC.exists() else {'ca': {}}
    chan, dao_dong, len_dung, moi = [], [], [], []
    for k, t in res.items():
        m = moc['ca'].get(k)
        if m is None:
            moc['ca'][k] = {**t, 'on_dinh': True}
            moi.append(k)
            continue
        d = so(m, t)
        if not m['dat'] and t['dat']:
            moc['ca'][k] = {**t, 'on_dinh': m.get('on_dinh', True)}
            len_dung.append(k)
        elif m['dat'] and d:
            # ca dao động (on_dinh=false) chỉ được miễn đổi khung / đổi id; trượt kỳ vọng (đạt → trượt) vẫn CHẶN
            hard_ = m.get('on_dinh') is not False or any(x[0] == 'dat' for x in d)
            (chan if hard_ else dao_dong).append((k, t['q'], d))
    lop = C.Counter(t['lop'] for t in res.values() if not t['dat'])
    with open(LICH_SU, 'a', encoding='utf-8') as f:
        f.write(json.dumps({'t': time.strftime('%Y-%m-%d %H:%M'), 'cong': a.cong, 'dat': sum(t['dat'] for t in res.values()), 'tong': len(res),
                            'truot_theo_lop': dict(lop), 'chan': [k for k, _, _ in chan]}, ensure_ascii=False) + '\n')
    if not chan:
        MOC.write_text(json.dumps(moc, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'\nThời gian {time.time() - t0:.0f}s; đạt {sum(t["dat"] for t in res.values())}/{len(res)}; trượt theo lớp: {dict(lop)}')
    for k in moi:
        print('MỚI (thêm vào mốc):', k)
    for k in len_dung:
        print('SAI→ĐÚNG, đã cập nhật mốc:', k)
    for k, q, d in dao_dong:
        print('DAO ĐỘNG (ca không ổn định, chỉ cảnh báo):', k, q, d)
    for k, q, d in chan:
        print('CHẶN đúng→sai / đổi khung / đổi đáp án:', k, q, d)
    sys.exit(1 if chan else 0)


if __name__ == '__main__':
    main()
