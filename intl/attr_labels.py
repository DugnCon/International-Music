"""Normalise the Vietnamese labels of node attributes of the international graph (app/data/thuoc_tinh.json + Neo4j tt_*), driven by
the rule sections of app/data/nhan_vi_intl.json — no per-node or per-name patch, so it is rerun unchanged after every graph reload.

Rules (see the 'ghi_chu' of each section of nhan_vi_intl.json):
  nhac_cu    : drop brand models / software / meta classes (nhac_cu_bo.mau regex + nhac_cu_bo.ds); 'giọng hát' is a voice, not an
               instrument → removed from nhac_cu, the person gets the occupation 'ca sĩ' when no singing occupation is listed;
               English labels translated through the 'nhac_cu' table, wrong-case / old labels through 'nhac_cu_doi';
  nghe_nghiep: rename / translate ('nghe.doi'), drop the generic label when a specific one remains ('chung_chung'), drop labels implied by
               another ('bao_ham', 'ca_si_hon_nghe_si'), 'nhà soạn nhạc' → 'nhạc sĩ sáng tác' outside classical / film / theatre context;
  quoc_tich / quoc_gia: rename ('Anh' → 'Vương quốc Anh'), drop junk (null);
  the_loai (nodes): two DONG_NHAC nodes with the same display label get '<label> (<English name>)' for all but the best-connected one;
               written to nhan_vi_intl.json 'the_loai' and listed in '_the_loai_tu_dong' (rebuilt on every run).
Also prints the labels still English-only after the rules (to extend the tables), so a reload with new artists shows what fell back.

Used two ways:
  - imported by intl/app_attributes.py (chuan_hoa(tt) before writing thuoc_tinh.json; app_attributes then writes Neo4j tt_*);
  - standalone on the current files:  python3 intl/attr_labels.py [--no-neo4j]
    (backs up thuoc_tinh.json and the Neo4j tt_* values it changes under backups/, then rewrites both).
"""
import argparse
import collections as C
import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / 'app' / 'data' / 'nhan_vi_intl.json'
TT = ROOT / 'app' / 'data' / 'thuoc_tinh.json'
VI = re.compile(r'[à-ỹđÀ-ỸĐ]')
SINGER = re.compile(r'(?i)ca sĩ|rapper|giọng ca|ca nhạc sĩ')


def _split(v):
    return [x.strip() for x in (v or '').split(', ') if x.strip()]


def load(path=TABLE):
    d = json.loads(Path(path).read_text(encoding='utf-8'))
    nc = {k.lower(): v for k, v in (d.get('nhac_cu') or {}).items()}
    nc.update({k.lower(): v for k, v in (d.get('nhac_cu_doi') or {}).items() if k != 'ghi_chu'})
    bo = d.get('nhac_cu_bo') or {}
    ng = d.get('nghe') or {}
    return {'raw': d,
            'nc': nc,
            'bo_rx': re.compile(bo['mau']) if bo.get('mau') else None,
            'bo_ds': {x.lower() for x in bo.get('ds') or []},
            'giong': {x.lower() for x in bo.get('giong') or []},
            'doi': {k.lower(): v for k, v in (ng.get('doi') or {}).items()},
            'chung': list(ng.get('chung_chung') or []),
            'bao_ham': ng.get('bao_ham') or {},
            'ca_si_rx': re.compile(ng['ca_si_hon_nghe_si']) if ng.get('ca_si_hon_nghe_si') else None,
            'soan': ng.get('soan_nhac') or {},
            'tu_muon': set(ng.get('tu_muon') or []),
            'qt': {k: v for k, v in (d.get('quoc_tich') or {}).items() if k != 'ghi_chu'}}


def chuan_hoa(tt, R=None, stat=None):
    """normalise tt in place (node id → attributes); returns a Counter of the changes."""
    R = R or load()
    stat = stat if stat is not None else C.Counter()
    for nid, x in tt.items():
        voice = False
        if x.get('nhac_cu'):
            out = []
            for v in _split(x['nhac_cu']):
                lv = v.lower()
                if lv in R['giong']:
                    voice = True
                    stat['nhac_cu: giọng hát → nghề ca sĩ'] += 1
                    continue
                if lv in R['bo_ds'] or (R['bo_rx'] and R['bo_rx'].search(v)):
                    stat['nhac_cu: bỏ (máy / phần mềm / lớp)'] += 1
                    continue
                w = R['nc'].get(lv, v)
                if w != v:
                    stat['nhac_cu: dịch / đổi nhãn'] += 1
                out.append(w)
            out = list(dict.fromkeys(out))
            if out:
                x['nhac_cu'] = ', '.join(out)
            else:
                x.pop('nhac_cu')
        ng = _split(x.get('nghe_nghiep'))
        if ng or voice:
            before = list(ng)
            out = []
            for v in ng:
                w = R['doi'].get(v.lower(), v)
                if w is None:
                    stat['nghe: bỏ'] += 1
                    continue
                if w != v:
                    stat['nghe: đổi / dịch'] += 1
                out.append(w)
            if voice and not any(SINGER.search(v) for v in out):
                out.append('ca sĩ')
                stat['nghe: thêm ca sĩ (từ giọng hát)'] += 1
            if R['ca_si_rx']:
                ca = {m.group(1) for v in out for m in [re.match(r'^ca sĩ (.+)$', v)] if m}
                keep = []
                for v in out:
                    m = R['ca_si_rx'].match(v)
                    if m and m.group(1) in ca:
                        stat['nghe: bỏ nghệ sĩ nhạc X (đã có ca sĩ nhạc X)'] += 1
                        continue
                    keep.append(v)
                out = keep
            s = R['soan']
            if s.get('nhan') in out and not re.search(s.get('giu_khi') or '$^', ', '.join(out) + ' | ' + (x.get('the_loai') or ''), re.I):
                out = [s['thay'] if v == s['nhan'] else v for v in out]
                stat['nghe: nhà soạn nhạc → nhạc sĩ sáng tác'] += 1
            for big, smalls in R['bao_ham'].items():
                if big in out:
                    n0 = len(out)
                    out = [v for v in out if v not in smalls]
                    stat['nghe: bỏ nghề bị bao hàm'] += n0 - len(out)
            out = list(dict.fromkeys(out))
            gen = [v for v in out if v in R['chung']]
            if gen and len(out) > len(gen):
                out = [v for v in out if v not in R['chung']]
                stat['nghe: bỏ nhãn chung chung'] += len(gen)
            if out != before:
                stat['nghe: nút đổi'] += 1
            if out:
                x['nghe_nghiep'] = ', '.join(out)
            else:
                x.pop('nghe_nghiep', None)
        for key in ('quoc_tich', 'quoc_gia'):
            if x.get(key):
                vals = []
                for v in _split(x[key]):
                    w = R['qt'].get(v, v)
                    if w != v:
                        stat[f'{key}: {v} → {w}'] += 1
                    if w:
                        vals.append(w)
                vals = list(dict.fromkeys(vals))
                if vals:
                    x[key] = ', '.join(vals)
                else:
                    x.pop(key)
    return stat


def chua_dich(tt, R=None):
    """labels with no Vietnamese diacritic left after the rules (occupation, instrument) → Counter, for extending the tables."""
    R = R or load()
    out = {'nghe_nghiep': C.Counter(), 'nhac_cu': C.Counter()}
    for x in tt.values():
        for v in _split(x.get('nghe_nghiep')):
            if not VI.search(v) and v not in R['tu_muon']:
                out['nghe_nghiep'][v] += 1
        for v in _split(x.get('nhac_cu')):
            if not VI.search(v) and v.lower() not in {w.lower() for w in R['nc'].values()}:
                out['nhac_cu'][v] += 1
    return out


def the_loai_tu_dong(driver, path=TABLE):
    """disambiguate DONG_NHAC nodes that share a display label; rewrites the auto entries of nhan_vi_intl.json 'the_loai'.
    → list of (label, [english names]) collisions found."""
    d = json.loads(Path(path).read_text(encoding='utf-8'))
    for k in d.get('_the_loai_tu_dong') or []:
        d['the_loai'].pop(k, None)
    tab = {k.lower(): v for k, v in d['the_loai'].items()}

    def disp(en, vi):  # same order as app/domain.nhan_the_loai
        if en and en.strip().lower() in tab:
            return tab[en.strip().lower()]
        if vi and vi.strip():
            return vi.strip()
        m = re.match(r'(?i)^(.+?)\s+music$', (en or '').strip())
        return f'nhạc {m.group(1)}' if m else (en or '').strip()
    with driver.session() as s:
        rows = [dict(r) for r in s.run("MATCH (n:Entity {type:'DONG_NHAC'}) OPTIONAL MATCH (n)-[r]-() "
                                       "RETURN n.name AS en, n.name_vi AS vi, count(r) AS deg")]
    by = C.defaultdict(list)
    for r in rows:
        by[disp(r['en'], r['vi']).lower()].append(r)
    auto, hits = [], []
    for lab, rs in by.items():
        if len(rs) < 2:
            continue
        rs.sort(key=lambda r: -r['deg'])
        hits.append((disp(rs[0]['en'], rs[0]['vi']), [r['en'] for r in rs]))
        for r in rs[1:]:
            d['the_loai'][r['en']] = f"{disp(r['en'], r['vi'])} ({r['en']})"
            auto.append(r['en'])
    d['_the_loai_tu_dong'] = auto
    Path(path).write_text(_dump_table(d), encoding='utf-8')
    return hits


def _dump_table(d):
    return json.dumps(d, ensure_ascii=False, indent=2) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-neo4j', action='store_true')
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT / 'src'))
    from common import neo4j_driver
    drv = None if a.no_neo4j else neo4j_driver()
    if drv:
        print('thể loại trùng nhãn:', the_loai_tu_dong(drv))
    tt = json.loads(TT.read_text(encoding='utf-8'))
    old = json.loads(json.dumps(tt))
    st = chuan_hoa(tt)
    print('thay đổi:', dict(st.most_common()))
    left = chua_dich(tt)
    print('còn chưa dịch:', {k: v.most_common(30) for k, v in left.items()})
    stamp = time.strftime('%Y%m%d_%H%M%S')
    bak = ROOT / 'backups' / f'attr_labels_{stamp}'
    bak.mkdir(parents=True, exist_ok=True)
    shutil.copy(TT, bak / 'thuoc_tinh.json')
    TT.write_text(json.dumps(tt, ensure_ascii=False), encoding='utf-8')
    if drv:
        keys = ('nhac_cu', 'nghe_nghiep', 'quoc_tich', 'quoc_gia')
        ch = [(nid, k, old[nid].get(k), tt[nid].get(k)) for nid in tt for k in keys if old[nid].get(k) != tt[nid].get(k)]
        (bak / 'neo4j_tt_truoc.json').write_text(json.dumps([{'id': n, 'k': 'tt_' + k, 'cu': o} for n, k, o, _ in ch], ensure_ascii=False), encoding='utf-8')
        with drv.session() as s:
            for k in keys:
                put = [{'id': n, 'v': v} for n, kk, _, v in ch if kk == k and v]
                rm = [n for n, kk, _, v in ch if kk == k and not v]
                for i in range(0, len(put), 1000):
                    s.run(f'UNWIND $rows AS r MATCH (n:Entity {{node_id: r.id}}) SET n.`tt_{k}` = r.v', rows=put[i:i + 1000]).consume()
                if rm:
                    s.run(f'MATCH (n:Entity) WHERE n.node_id IN $ids REMOVE n.`tt_{k}`', ids=rm).consume()
        print(f'neo4j: {len(ch)} giá trị tt_* đổi (bản cũ: {bak / "neo4j_tt_truoc.json"})')
        drv.close()
    print('sao lưu:', bak)


if __name__ == '__main__':
    main()
