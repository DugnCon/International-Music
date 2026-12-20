import re
import time
from . import planner as PLAN
from . import schema as SCHEMA
from . import detector as DET
from . import executor as EXEC
from . import answerer as ANS
D = {}
RE_AMONG = re.compile('(?i)(?<!\\w)(?:trong (?:số )?(?:đó|này|ấy|những người (?:đó|này))|trong số họ|ở trên|trong (?:mấy|những|các|bấy nhiêu) (?:người|bạn|ca sĩ|nghệ sĩ|học trò|thành viên|nhóm|mục|cái tên)(?: (?:đó|này|ấy|trên|vừa rồi|kia))?)(?!\\w)')

def init(q, root, tt, st_of, llm_call, llm_url, related_group, concat, condition_old=None):
    SCHEMA.build(q, root, tt)
    DET.build()
    ANS.D['lien_quan_nhom'] = related_group
    PLAN.JOIN[:] = [n for n in concat if len(n) >= 3]
    PLAN.CONDITION_OLD = condition_old
    D.update(st_of=st_of, goi_llm=llm_call, llm_url=llm_url)

def _llm_hint(qs, ents):
    if any((e['loai'] == 'NGUOI' for e in ents)) and sum((e['loai'] == 'NGUOI' for e in ents)) < 3:
        return False
    has_set = PLAN.has(PLAN.RE_SET.pattern[4:], qs) or PLAN.has(PLAN.RE_COUNT.pattern[4:], qs) or PLAN.has(PLAN.RE_MOST.pattern[4:], qs)
    return bool(PLAN._target(qs, ents) and has_set or any((e['loai'] in ('NHOM_NHAC', 'DONG_NHAC') for e in ents)))

def _previous_set(ct):
    if ct[-1]['op'] in ('dem', 'xep_hang', 'so_sanh', 'hoi_thuoc_tinh', 'lien_quan_nhom'):
        return ct[:-1]
    if ct[-1]['op'] == 'mo_ta' and ct[0]['op'] == 'tim':
        typ = SCHEMA.LD['node'][ct[0]['id']]['type']
        for _, m in PLAN.ASK_REL:
            if typ in m:
                return [ct[0], {'op': 'lien_ket', 'y_nghia': m[typ][0], 'chieu': m[typ][1]}]
    return ct

def handle(qs, cid=None, use_llm=True):
    t0 = time.time()
    st = D['st_of'](cid)
    ctx = st.setdefault('ct', {'the': {}, 'truoc': None, 'nhom': []})
    ents = DET.label(qs)
    ents.sort(key=lambda e: e['vi_tri'])
    cts, via = ([], 'luat')
    last_time = st['history'][-1].get('kieu') == 'chuong_trinh' if st['history'] else False
    if not cts and RE_AMONG.search(qs) and ctx['truoc'] and last_time:
        cts = PLAN.plan(qs, ents, base=_previous_set(ctx['truoc'][0]))
    set_ids = (st.get('nc') or {}).get('tap_ids') or []
    if not cts and RE_AMONG.search(qs) and set_ids:
        cts = PLAN.plan(qs, ents, base=[{'op': 'tap_cho_truoc', 'ids': set_ids[:300]}])
    if not cts:
        cts = PLAN.plan(qs, ents)
    if not cts and use_llm and D.get('llm_url') and _llm_hint(qs, ents):
        cts, via = (PLAN.plan_llm(qs, ents, D['goi_llm']), 'llm')
    if not cts:
        return None
    use_ = {b['id'] for c in cts for b in c if b['op'] == 'tim'}
    from app.core import dialogue as DLG
    lk_ = [e.get('id') for e in ents if e.get('id')]
    for m_ in DLG.find_mentions(qs):
        uv_ = DLG.candidates(m_)
        if uv_ and uv_[0][1] >= 1.0 and (not (len(uv_) > 1 and uv_[1][1] >= 1.0)):
            lk_.append(uv_[0][0])
    skip = [i for i in dict.fromkeys(lk_) if i not in use_ and (not str(i).startswith(('stub:', 'bai:'))) and ((DLG.D['node'].get(i) or {}).get('type') in ('BAI_HAT', 'ALBUM', 'NGUOI', 'NHOM_NHAC', 'CUOC_THI', 'CONG_TY'))]
    link_common = set(lk_[len([e for e in ents if e.get('id')]):])
    if any((str(i).startswith('stub:') and i not in link_common for i in use_)):
        return None
    if skip and (not RE_AMONG.search(qs)):
        return None
    try:
        kqs = [EXEC.run(c)[0] for c in cts]
    except (EXEC.ProgramError, KeyError, TypeError, IndexError) as ex:
        print('chuong_trinh loi:', ex, cts)
        return None
    out = ANS.write(qs, cts, kqs)
    if not out:
        return None
    tl, facts, extra = out
    use_id = list(dict.fromkeys((b['id'] for c in cts for b in c if b['op'] == 'tim')))
    for i in use_id:
        ctx['the'][SCHEMA.LD['node'][i]['type']] = i
    person = [i for i in use_id if SCHEMA.LD['node'][i]['type'] == 'NGUOI']
    if len(person) >= 2:
        ctx['nhom'] = person
    ctx['truoc'] = cts
    foc = [i for i in use_id if SCHEMA.LD['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC')]
    st['focus'] = list(dict.fromkeys(foc + st['focus']))[:10]
    st['history'] = (st['history'] + [{'q': qs, 'q_hieu': qs, 'a': tl, 'ids': foc[:1], 'pt': {'y_nghia': None}, 'ung_vien': [], 'kieu': 'chuong_trinh'}])[-50:]
    return {'tra_loi': tl, 'cong_cu': 'chuong_trinh', 'phep': cts[0][-1]['op'], 'chuong_trinh': cts, 'hieu': ANS.understand(cts[0]) or qs, 'args': {}, 'su_kien': facts, 'nguon': [], 'muc': None, 'muc_do': 'ngan', 'via': via, 'du_lieu': {'paths': ANS.D.get('_paths') or []}, 'thuc_the': [{'id': i, 'name': SCHEMA.LD['node'][i]['name'], 'type': SCHEMA.LD['node'][i]['type']} for i in use_id[:8]], 'dap_an': {'ids': extra}, 'ms': round(time.time() - t0, 3)}
