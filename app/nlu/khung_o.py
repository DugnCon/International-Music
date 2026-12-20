import contextvars
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CFG_PATH = ROOT / 'app' / 'data' / 'so_huu_o.json'
LOG_PATH = ROOT / 'logs' / 'vi_pham_o.jsonl'
VET = contextvars.ContextVar('VET_O', default=None)
_CFG = {}


class ViPhamO(Exception):
    pass


def cfg():
    if not _CFG:
        _CFG.update(json.loads(CFG_PATH.read_text(encoding='utf-8')))
    return _CFG


def che_do():
    v = os.environ.get('KHUNG_O_CHE_DO')
    if v in ('raise', 'log'):
        return v
    return 'log' if os.environ.get('PORT') else 'raise'


def lop_cua(ma_luat):
    return cfg()['lop_cua_luat'].get(ma_luat, 'llm')


def _empty(v):
    return v in (None, '', [], {}, 'ngoai_danh_muc')


def bat_dau():
    VET.set([])


def vet():
    return list(VET.get() or [])


def _ghi_vet(rec):
    v = VET.get()
    if v is not None:
        v.append(rec)


def _tu_choi(rec):
    _ghi_vet(rec)
    if che_do() == 'raise':
        raise ViPhamO(json.dumps(rec, ensure_ascii=False, default=str))
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(json.dumps({**rec, 't': time.time()}, ensure_ascii=False, default=str) + '\n')
    except Exception:
        pass
    return False


def meta(khung):
    return khung.setdefault('_o', {})


def quyen(o, lop, cu, chu=None):
    rule = cfg()['o'].get(o)
    if rule is None:
        return True, None
    if chu is not None and chu == lop and lop not in rule['chi_khi_trong']:
        return True, None
    if _empty(cu) or cu in (cfg().get('gia_tri_rong') or {}).get(o, ()):
        if lop in rule['ghi_dau'] or lop in rule['sua'] or lop in rule['chi_khi_trong']:
            return True, None
        return False, 'lop_khong_co_quyen_ghi_dau'
    if lop in rule['sua'] or lop == 'nguoi_dung':
        return True, None
    if lop in rule['chi_khi_trong']:
        return False, 'chi_duoc_dien_o_trong'
    return False, 'lop_khong_co_quyen_sua'


def ghi_o(khung, o, gia_tri, lop, ma_luat):
    cu = khung.get(o)
    if cu == gia_tri:
        khung.setdefault(o, gia_tri)
        return True
    m = meta(khung).get(o) or {}
    rec = {'ma_luat': ma_luat, 'o': o, 'cu': cu, 'moi': gia_tri, 'lop': lop}
    ok, why = quyen(o, lop, cu, m.get('nguon'))
    if not ok:
        return _tu_choi({**rec, 'ly_do': why})
    if m.get('khoa') and not _empty(cu) and lop != 'nguoi_dung':
        return _tu_choi({**rec, 'ly_do': 'o_da_khoa', 'nguon_khoa': m.get('nguon')})
    khung[o] = gia_tri
    meta(khung)[o] = {'nguon': lop, 'khoa': lop in cfg()['khoa_khi_nguon'] and not _empty(gia_tri), 'ma_luat': ma_luat}
    _ghi_vet({**rec, 'ly_do': 'ghi'})
    return True


def khoi_tao(khung, lop, ma_luat, nguon_o=None):
    for o, v in list(khung.items()):
        if o.startswith('_') or o not in cfg()['o'] or _empty(v) or o in meta(khung):
            continue
        l_ = (nguon_o or {}).get(o, lop)
        meta(khung)[o] = {'nguon': l_, 'khoa': l_ in cfg()['khoa_khi_nguon'], 'ma_luat': ma_luat}
    return khung


def mo_khoa(khung, o, gia_tri, ma_luat='sua'):
    rec = {'ma_luat': ma_luat, 'o': o, 'cu': khung.get(o), 'moi': gia_tri, 'lop': 'nguoi_dung', 'ly_do': 'mo_khoa'}
    khung[o] = gia_tri
    meta(khung)[o] = {'nguon': 'nguoi_dung', 'khoa': True, 'ma_luat': ma_luat}
    _ghi_vet(rec)
    return True


def ap_thay_doi(truoc, sau, ma_luat):
    lop = lop_cua(ma_luat)
    out = dict(truoc)
    out['_o'] = dict(truoc.get('_o') or {})
    for o in set(truoc) | set(sau):
        if o == '_o':
            continue
        if o.startswith('_'):
            if o in sau:
                out[o] = sau[o]
            else:
                out.pop(o, None)
            continue
        if truoc.get(o) == sau.get(o):
            if o in sau and o not in out:
                out[o] = sau[o]
            continue
        if o not in cfg()['o']:
            if o in sau:
                out[o] = sau[o]
            else:
                out.pop(o, None)
            continue
        ghi_o(out, o, sau.get(o), lop, ma_luat)
    return out
