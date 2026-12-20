import copy
import json
from pathlib import Path

_CFG = {}
CFG_FILE = Path(__file__).resolve().parent.parent / 'data' / 'hoi_thoai_cau_hinh.json'


def cfg():
    if not _CFG:
        _CFG.update(json.loads(CFG_FILE.read_text(encoding='utf-8')))
    return _CFG


def item(node_id, loai, nguon, turn, noi_bat, gioi_tinh=None, so='so_it', thu_tu=None, ds_id=None, vai=None):
    return {'node_id': node_id, 'loai': loai, 'gioi_tinh': gioi_tinh, 'so': so, 'nguon': nguon, 'luot_tao': turn, 'luot_dung_cuoi': turn,
            'do_noi_bat': round(float(noi_bat), 4), 'thu_tu': thu_tu, 'ds_id': ds_id, 'vai': vai}


def decay(stack, turn):
    c = cfg()['focus']
    out = []
    for it in stack:
        if turn - it['luot_dung_cuoi'] > c['ttl_luot']:
            continue
        out.append({**it, 'do_noi_bat': round(it['do_noi_bat'] * c['he_so_giam'], 4)})
    return out


def topic_shift(stack, new_ids):
    f = cfg()['focus']['he_so_doi_chu_de']
    return [it if it['node_id'] in new_ids else {**it, 'do_noi_bat': round(it['do_noi_bat'] * f, 4)} for it in stack]


def touch(stack, node_id, turn, noi_bat=None):
    out = []
    for it in stack:
        if it['node_id'] == node_id:
            it = {**it, 'luot_dung_cuoi': turn, 'do_noi_bat': max(it['do_noi_bat'], noi_bat if noi_bat is not None else it['do_noi_bat'])}
        out.append(it)
    return out


def refresh_message(stack, ids, turn):
    """Mọi thực thể nêu trong CÙNG một tin nhắn (kể cả khi tin được tách thành nhiều lượt con) có độ nổi bật như nhau ở lượt cuối."""
    ids = set(ids)
    top = max((it['do_noi_bat'] for it in stack if it['node_id'] in ids and it['nguon'] == 'neo_cau_hoi'), default=None)
    if top is None:
        return stack
    out = [{**it, 'luot_dung_cuoi': turn, 'do_noi_bat': top} if it['node_id'] in ids and it['nguon'] == 'neo_cau_hoi' else it for it in stack]
    out.sort(key=lambda it: (-it['do_noi_bat'], -it['luot_dung_cuoi']))
    return out


def push(stack, items):
    out = [dict(x) for x in stack]
    for new in items:
        same = [k for k, it in enumerate(out) if it['node_id'] == new['node_id'] and it['nguon'] == new['nguon'] and it.get('ds_id') == new.get('ds_id') and it.get('thu_tu') == new.get('thu_tu')]
        if same:
            k = same[0]
            out[k] = {**out[k], **{f: new[f] for f in ('luot_dung_cuoi', 'thu_tu', 'vai', 'gioi_tinh', 'so')},
                      'do_noi_bat': max(out[k]['do_noi_bat'], new['do_noi_bat'])}
        else:
            out.append(dict(new))
    out.sort(key=lambda it: (-it['do_noi_bat'], -it['luot_dung_cuoi']))
    return out[:cfg()['focus']['toi_da_muc']]


def best_per_node(stack):
    best = {}
    for it in stack:
        b = best.get(it['node_id'])
        if b is None or it['do_noi_bat'] > b['do_noi_bat']:
            best[it['node_id']] = it
    return best


def last_list(stack, kind=None):
    lists = {}
    for it in stack:
        if it['nguon'] == 'danh_sach_hien_thi' and it.get('ds_id') is not None:
            lists.setdefault(it['ds_id'], []).append(it)
    for ds_id in sorted(lists, reverse=True):
        rows = sorted(lists[ds_id], key=lambda it: it['thu_tu'])
        if kind:
            typed = [it for it in rows if it['loai'] in kind]
            if typed:
                return [it['node_id'] for it in typed]
            continue
        return [it['node_id'] for it in rows]
    return []


def main_subject(stack, turn):
    rows = [it for it in stack if it['nguon'] == 'neo_cau_hoi' and it.get('vai') == 'chu_the' and it['luot_dung_cuoi'] == turn]
    return rows[0]['node_id'] if rows else None


def snapshot(stack, k=8):
    return [{f: it[f] for f in ('node_id', 'nguon', 'do_noi_bat', 'luot_tao', 'luot_dung_cuoi', 'thu_tu', 'vai')} for it in stack[:k]]


def clone(stack):
    return copy.deepcopy(stack)


def items_for_turn(sub, ans_ids, ds_ids, value_ids, turn, node_type, gender, ds_id=None):
    nb = cfg()['focus']['noi_bat_dau']
    out = []

    def add(i, nguon, key, vai=None, thu_tu=None, dsid=None):
        if i and node_type(i):
            out.append(item(i, node_type(i), nguon, turn, nb[key], gender(i), 'so_it', thu_tu, dsid, vai))
    for x in sub or []:
        if len(x.get('thanh_vien') or []) >= 2 and x.get('subject') in x['thanh_vien']:
            add(x.get('subject'), 'neo_cau_hoi', 'neo_thanh_vien', 'thanh_vien')
        else:
            add(x.get('subject'), 'neo_cau_hoi', 'neo_chu_the', 'chu_the')
        add(x.get('object'), 'neo_cau_hoi', 'neo_doi_tuong', 'doi_tuong')
        for i in x.get('thanh_vien') or []:
            add(i, 'neo_cau_hoi', 'neo_thanh_vien', 'thanh_vien')
    ans = [i for i in ans_ids or [] if i]
    for i in ans[:4]:
        add(i, 'cau_tra_loi', 'cau_tra_loi_don' if len(ans) == 1 else 'cau_tra_loi', 'dap_an')
    for k, i in enumerate(ds_ids or []):
        add(i, 'danh_sach_hien_thi', 'danh_sach_hien_thi', 'muc', k + 1, turn if ds_id is None else ds_id)
    for i in value_ids or []:
        add(i, 'gia_tri', 'gia_tri', 'gia_tri')
    return out


def same_topic(stack, new_ids, linked):
    tops = [it['node_id'] for it in stack if it['nguon'] == 'neo_cau_hoi'][:3]
    if not tops:
        return True
    return any(n in tops or any(linked(n, t) for t in tops) for n in new_ids)
