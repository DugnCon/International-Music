from app import domain as DOM
import collections
import json
import os
import time
import contextvars
import re
from app.nlu import type_nouns as DTL
from pathlib import Path
from app.core import dialogue as DLG
from app.core import tu_nhien as TN
D = DLG.D
LABEL = {'SAN_XUAT_CHO': 'sản xuất cho', 'SANG_TAC': 'viết bài cho', 'SANG_TAC_BAI': 'sáng tác bài', 'TRINH_BAY': 'trình bày', 'SONG_CA': 'song ca với', 'HOP_CA': 'hợp ca với', 'HOP_TAC': 'hợp tác với', 'BIEU_DIEN': 'biểu diễn cùng', 'THAY_TRO': 'là thầy / HLV của', 'NGUOI_THAN': 'là người thân của', 'SAN_XUAT': 'sản xuất', 'SANG_TAC_TIET_MUC': 'sáng tác tiết mục', 'THUOC_ALBUM': 'thuộc album', 'CUA_BAI': 'của bài', 'DOAT_GIAI': 'đoạt giải', 'DE_CU_GIAI': 'được đề cử giải', 'THAM_GIA_CUOC_THI': 'tham gia cuộc thi', 'DAT_GIAI_CUOC_THI': 'đạt giải tại cuộc thi', 'THANH_VIEN': 'là thành viên của', 'TRUC_THUOC': 'trực thuộc', 'THUOC_HANG_DIA': 'phát hành qua', 'CONG_TAC_TAI': 'công tác tại', 'THUOC_DONG_NHAC': 'thuộc dòng nhạc', 'THUOC_CONG_DONG': 'thuộc cộng đồng', 'TRUYEN_CAM_HUNG': 'chịu ảnh hưởng từ', 'TRANH_CHAP_HANG': 'tranh chấp với hãng', 'TACH_NHOM_SOLO': 'đi solo sau khi rời', 'LAP_HANG': 'thành lập hãng'}
LABEL_REVERSE = {'SAN_XUAT_CHO': 'được sản xuất bởi', 'SANG_TAC': 'hát bài do người này viết', 'SANG_TAC_BAI': 'được sáng tác bởi', 'TRINH_BAY': 'được trình bày bởi', 'THAY_TRO': 'là học trò của', 'SAN_XUAT': 'được sản xuất bởi', 'SANG_TAC_TIET_MUC': 'có tiết mục do người này sáng tác', 'THUOC_ALBUM': 'có bài', 'CUA_BAI': 'có', 'DOAT_GIAI': 'được trao cho', 'DE_CU_GIAI': 'đề cử', 'THAM_GIA_CUOC_THI': 'có người tham gia', 'DAT_GIAI_CUOC_THI': 'có người đạt giải', 'THANH_VIEN': 'có thành viên', 'TRUC_THUOC': 'có nghệ sĩ trực thuộc', 'THUOC_HANG_DIA': 'phát hành sản phẩm của', 'CONG_TAC_TAI': 'có người công tác', 'THUOC_DONG_NHAC': 'có', 'TRUYEN_CAM_HUNG': 'truyền cảm hứng cho', 'TRANH_CHAP_HANG': 'có tranh chấp với', 'TACH_NHOM_SOLO': 'có thành viên tách ra hát solo', 'LAP_HANG': 'được thành lập bởi'}
PIPELINE = {'quan_he': ['SONG_CA', 'HOP_CA', 'BIEU_DIEN', 'SANG_TAC', 'THAY_TRO', 'NGUOI_THAN'], 'tac_pham': ['TRINH_BAY', 'SANG_TAC_BAI', 'SAN_XUAT', 'SANG_TAC_TIET_MUC', 'THUOC_ALBUM', 'CUA_BAI', 'SANG_TAC'], 'cuoc_thi': ['DOAT_GIAI', 'DE_CU_GIAI', 'THAM_GIA_CUOC_THI', 'DAT_GIAI_CUOC_THI', 'THAY_TRO'], 'to_chuc': ['THANH_VIEN', 'TRUC_THUOC', 'THUOC_HANG_DIA', 'CONG_TAC_TAI']}
LABEL_ATTR = {'cha': 'cha', 'me': 'mẹ', 'ngay_mat': 'ngày mất', 'noi_mat': 'nơi mất', 'hoc_van': 'học vấn', 'vo_chong': 'vợ / chồng', 'con': 'con', 'cha_me': 'cha mẹ', 'danh_hieu': 'danh hiệu', 'nhac_cu': 'nhạc cụ', 'dan_toc': 'dân tộc', 'quoc_tich': 'quốc tịch', 'ngon_ngu': 'ngôn ngữ', 'nghe_danh': 'nghệ danh', 'tac_pham_noi_bat': 'tác phẩm nổi bật', 'the_loai': 'thể loại', 'hang': 'hãng', 'phat_hanh': 'phát hành', 'thoi_luong': 'thời lượng', 'thanh_vien_cu': 'thành viên cũ'}

def name_of(i):
    return DLG.orig(D['node'][i]['name']) if i in D['node'] else str(i)
from app.nlu import info_tiers as TIERS
from app.generation import fact_sentences as FS
from app.nlu import name_recognizer as NR
from app.retrieval import graph_query as GQ

def profile_lines(i, col=None):
    return TIERS.attribute_lines(i, col)

def edge_lines(i, edge_type, limit=40, direction=None, with_type=False):
    if not edge_type:
        return []
    rs = D['q']('MATCH (a:Entity {node_id:$i})-[r]-(b) WHERE type(r) IN $t RETURN type(r) AS t, startNode(r) = a AS ra, b.node_id AS bid, b.name AS bten, b.type AS bt, properties(r) AS p, coalesce(b.pagerank, 0) AS pr ORDER BY pr DESC LIMIT 3000', i=i, t=list(edge_type))
    out, year_dg = ([], {})
    for r in rs:
        h_ = (direction or {}).get(r['t'], '~')
        if h_ == '>' and (not r['ra']) or (h_ == '<' and r['ra']):
            continue
        pp_ = r['p']
        if r['t'] == 'THAM_GIA_CUOC_THI':
            pp_ = TIERS.drop_conflicting_years(pp_, year_dg.setdefault(r['bid'], _award_years(i, r['bid'])))
        p = TIERS.edge_details(r['t'], pp_)
        nh = LABEL.get(r['t'], r['t']) if r['ra'] or r['t'] not in LABEL_REVERSE else LABEL_REVERSE[r['t']]
        a, b = (name_of(i), DLG.orig(r['bten'])) if r['ra'] or r['t'] in LABEL_REVERSE else (DLG.orig(r['bten']), name_of(i))
        if r['t'] == 'NGUOI_THAN':
            x_, y_ = (i, r['bid']) if r['ra'] else (r['bid'], i)
            nh, a, b = (f'là {kin_role(x_, y_, pp_)} của', name_of(x_), name_of(y_))
        if r['t'] == 'THUOC_HANG_DIA' and (not r['ra']) and (r['bt'] in ('BAI_HAT', 'ALBUM')):
            nh, b = ('phát hành bài' if r['bt'] == 'BAI_HAT' else 'phát hành album', f'«{DLG.orig(r['bten'])}»')
        last_ = nh.split()[-1] if nh else ''
        if last_ and b.lower().startswith(last_.lower() + ' '):
            nh = nh[:-len(last_)].strip()
        d_ = f'{a} | {nh} | {b}' + (f' | {p[:400]}' if p else '')
        out.append((r['bid'], d_, r['t']) if with_type else (r['bid'], d_))
    return out

def _award_years(a, b):
    rs = D['q']('MATCH (x:Entity {node_id:$a})-[e:DAT_GIAI_CUOC_THI]-(y:Entity {node_id:$b}) RETURN properties(e) AS p', a=a, b=b) or []
    return set().union(*[TIERS.win_years(r['p']) for r in rs]) if rs else set()

def candidate_lines(i):
    if i not in D['node']:
        return []
    out, tn = ([], name_of(i))
    n = D['q']('MATCH (a:Entity {node_id:$i}) RETURN properties(a) AS p', i=i)
    p = n[0]['p'] if n else {}
    keep_ = set(TIERS.drop_merged([k[3:] for k in p if k.startswith('tt_')]))
    for k, v in sorted(p.items()):
        if k.startswith('tt_') and k != 'tt_khac' and v and k[3:] in keep_:
            c = k[3:]
            out.append({'dong': f'{tn} | {TIERS.LABEL_ATTR.get(c, c.replace('_', ' '))}: {str(v)[:200]}', 't': 'tt:' + c, 'b': None, 'chu': i, 'chu_ten': tn})
    off_ = sorted({t for v in TIERS.GROUP.values() for t in v['canh'] or {}} | set(LABEL))
    for b, d, t in edge_lines(i, off_, with_type=True):
        out.append({'dong': d, 't': t, 'b': b, 'chu': i, 'chu_ten': tn})
    if D['node'][i]['type'] in ('BAI_HAT', 'ALBUM') or str(i).startswith('bai:'):
        out += [{'dong': d, 't': 'bai', 'b': None, 'chu': i, 'chu_ten': tn} for d in TIERS.song_lines(i)]
    return out
IDS_COND = contextvars.ContextVar('IDS_DK', default=None)
WRITE_MSGS = {}
FULL_ATTR = lambda: os.environ.get('DAY_DU_TT', '0') == '1'
BUDGET_BLOCK = lambda: int(os.environ.get('NGAN_SACH_KHOI', '3000'))
Y_SUB = contextvars.ContextVar('Y_SUB', default=())
STREAM_CB = contextvars.ContextVar('STREAM_CB', default=None)
T_TL = contextvars.ContextVar('T_TL', default=0.0)
T_TURN = contextvars.ContextVar('T_LUOT', default=0.0)
BUDGET_ATTR = lambda: int(os.environ.get('NGAN_SACH_TT', '20000'))

def full_facts(ids, edge_ask=(), budget=20000):
    edge_ask = set(edge_ask or ())
    block = []
    cond_ = set(IDS_COND.get() or ())
    for i in ids:
        if i not in D['node']:
            continue
        theo = {}
        cond_.add(i)
        for u_ in candidate_lines(i):
            if u_.get('b'):
                cond_.add(u_['b'])
            theo.setdefault(u_['t'] if not u_['t'].startswith('tt:') else 'tt', []).append(u_)
        for t, us in sorted(theo.items(), key=lambda kv: (kv[0] != 'tt', kv[0] not in edge_ask)):
            nh_ = us[0]['dong'].split(' | ')[1] if t != 'tt' and len(us[0]['dong'].split(' | ')) > 2 else ''
            block.append([i, t, t == 'tt' or t in edge_ask, [u_['dong'] for u_ in us], [u_['dong'].split(' | ')[2] if len(u_['dong'].split(' | ')) > 2 else u_['dong'] for u_ in us], nh_])
    IDS_COND.set(cond_)
    long_ = lambda: sum((len(d) + 1 for k in block for d in (k[3] if k[3] is not None else [k[6]])))
    for item in (False, True):
        for k in sorted(block, key=lambda k: -len(''.join(k[3] or []))):
            if long_() <= budget:
                break
            if k[1] != 'tt' and k[2] == item and (k[3] is not None):
                name_ = list(dict.fromkeys(k[4]))
                k[3] = None
                k.append(f'{name_of(k[0])} | {k[5]} | ' + '; '.join(name_) + f' ({len(name_)} mục)')
    out = []
    for k in block:
        out += k[3] if k[3] is not None else [k[6]]
    total = 0
    for j, d in enumerate(out):
        total += len(d) + 1
        if total > budget:
            return out[:j] + [f'(còn {len(out) - j} dòng dữ kiện nữa chưa gửi vì quá dài)']
    return out
NUM_PASSAGE = {'co_khong': 2, 'gioi_thieu': 4, 'khong_ro': 6, 'nhom': 4}
CACHE_TRUY = DLG.LRU(1000)
TRUY_PREV = {}
_POOL = None

def _pool():
    global _POOL
    if _POOL is None:
        from concurrent.futures import ThreadPoolExecutor
        _POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix='truy')
    return _POOL

def _cached_retrieval(qh, pick, ms, xl=True):
    from app.retrieval import text_retrieval as TR
    k = (qh, tuple(pick), bool(xl))
    v = CACHE_TRUY.get(k)
    if v is None:
        v = TR.find(qh, link=list(pick), k=12, name_val=[name_of(i) for i in pick] + list(ms), sort_again_last=xl)
        CACHE_TRUY.put(k, v)
    return v

def prefetch_retrieval(cid, q, ids):
    from app.retrieval import text_retrieval as TR
    if not TR.enabled() or not ids:
        return
    ctx = contextvars.copy_context()
    TRUY_PREV[cid] = (tuple(ids), _pool().submit(ctx.run, _cached_retrieval, q, list(ids), NR.spans(q), True))

def retrieved_passages(qh, pick, ms, style, num_ideas=1, cid=None, xl=True):
    from app.retrieval import text_retrieval as TR
    if not TR.enabled():
        return []
    k = min(8, NUM_PASSAGE.get(style, 4) * num_ideas)
    try:
        tr_ = TRUY_PREV.pop(cid, None) if cid else None
        if tr_ and tr_[0] == tuple(pick):
            kq = tr_[1].result(timeout=30)[:k + 4]
        else:
            kq = _cached_retrieval(qh, pick, ms, xl)[:k + 4]
    except Exception as ex:
        print('truy_hoi loi:', ex)
        return []
    name_ask = [DLG.strip_accents(DLG.canon(name_of(i))) for i in pick if i in D['node']]
    from app.retrieval import bio_guard as BG
    kq_clean = []
    for sc_, d, x_ in kq:
        t_ = d.get('text') or ''
        for i in pick:
            prof_ = (D.get('TT') or {}).get(i) or {}
            if prof_ and i in D['node']:
                t_, _ = BG.clean_passage(t_, prof_, [DLG.orig(D['node'][i]['name'])] + list(D['node'][i].get('aliases') or []))
        if t_:
            kq_clean.append((sc_, {**d, 'text': t_}, x_))
    kq = kq_clean
    out = []
    for _, d, _ in kq:
        if d['nguon'] in ('ho_so', 'canh:HOP_TAC'):
            continue
        t = d['text']
        if d['nguon'].startswith('canh:'):
            sentence_ = [c.strip() for c in re.split('(?<=[.)])\\s+(?=[A-ZĐÀ-Ỹ])', t) if c.strip()]
            t = ' '.join((c for c in sentence_ if any((x and x in DLG.strip_accents(DLG.canon(c)) for x in name_ask))))
        elif d['nguon'] == 'wiki' and pick and not set(d.get('ids') or ()) & set(pick):
            body_ = re.sub('^[^:()]{1,80}\\([^)]{0,80}\\):\\s*', '', t)
            sentence_ = [c.strip() for c in re.split('(?<=[.!?])\\s+(?=[A-ZĐÀ-Ỹ"“])', body_) if c.strip()]
            t = ' '.join((c for c in sentence_ if any((x and DLG.strip_accents(DLG.canon(c)).startswith(x) for x in name_ask))))
        if t and t not in out:
            out.append(t)
    out = out[:k]
    if cid:
        _trace(cid, truy_hoi=[(s_, d['nguon'], d['text'][:80], c_) for s_, d, c_ in kq[:k]])
    return out
THRESHOLD_COS_ALONE = float(os.environ.get('TRUY_NGUONG', '0.6'))

def answer_from_retrieval(q, qh, r0, cid):
    from app.retrieval import text_retrieval as TR
    if not TR.enabled() or not D.get('goi_llm') or (not re.search('\\?|(?<!\\w)(?:ai|gì|nào|bao nhiêu|mấy|đâu|khi nào|không)(?!\\w)', q.lower())):
        return None
    try:
        kq = TR.find(qh, k=8, mask=False)
    except Exception:
        return None
    cos_ = max((c_.get('cos', 0) for _, _, c_ in kq), default=0)
    _trace(cid, truy_hoi_mot_minh={'cos': cos_, 'doan': [(d['nguon'], d['text'][:80]) for _, d, _ in kq]})
    if not kq or cos_ < THRESHOLD_COS_ALONE:
        return None
    table = [d['text'] for _, d, _ in kq]
    u = f'Câu hỏi: {q}\nDữ kiện (các đoạn liên quan nhất tìm được):\n' + '\n'.join(table)
    out = D['goi_llm']([{'role': 'system', 'content': SYS_PIPELINE}, {'role': 'user', 'content': u}], 650)
    _trace(cid, gui_mo_hinh=u, mo_hinh_viet=out)
    if not out or not out.strip() or errors_of(out, table, q, None, [], set()):
        return None
    out = FS.finalize(re.sub('^(?:Chào bạn|Xin chào|Chào)[!,.]?\\s*', '', sanitize(out)).strip())
    return {**r0, 'tra_loi': out, 'via': 'manh', 'cong_cu': 'truy_hoi', 'manh': [], '_ids': [], '_ids_hoi': [], '_kieu': 'khong_ro'}
RE_FOUNDING = re.compile('(?i)(?:là|người|thành viên)\\s+(?:đồng\\s+)?(?:sáng lập|thành lập)|(?:sáng lập|lập ra|thành lập)\\s+(?:nên\\s+)?(?:nhóm|ban nhạc|ban)')

def wrong_subject(out, pick):
    person = [i for i in pick if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
    thing = [i for i in pick if D['node'].get(i, {}).get('type') not in ('NGUOI', 'NHOM_NHAC') and i in D['node']]
    if not person or not thing:
        return []
    wrong = []
    for j in thing:
        rs = D['q']('MATCH (a:Entity {node_id:$j}) RETURN properties(a) AS p', j=j) or []
        gt = [DLG.strip_accents(DLG.canon(str(v))) for k_, v in ((rs[0]['p'] if rs else {}) or {}).items() if k_.startswith('tt_') and v and (len(str(v)) >= 6)]
        tj = DLG.strip_accents(DLG.canon(name_of(j)))
        call = [g for i in person for g in (_short_name(i), DLG.strip_accents(DLG.canon(name_of(i))))]
        for c in split_sentences(out):
            cb = DLG.strip_accents(DLG.canon(c))
            if tj in cb or not any((v and (v in cb or v.split(',')[0].strip() in cb) for v in gt)):
                continue
            if any((g and g in cb for g in call)) or re.match('(?i)\\W*(?:anh|chị|ông|bà|cô|nhóm)\\b', c):
                wrong.append(c)
    return wrong

def contradicts_graph(out, pick):
    wrong = []
    for i in pick[:3]:
        if D['node'].get(i, {}).get('type') != 'NGUOI':
            continue
        rs = D['q']('MATCH (a:Entity {node_id:$i})-[e:THANH_VIEN]->() RETURN e.sang_lap AS s', i=i) or []
        if not rs or any((r['s'] in (True, 'True', 'true') for r in rs)) or (not all((r['s'] in (False, 'False', 'false') for r in rs))):
            continue
        call = {_short_name(i), DLG.strip_accents(DLG.canon(_short_display_name(i))), DLG.strip_accents(DLG.canon(name_of(i)))}
        for c in split_sentences(out):
            cb = DLG.strip_accents(DLG.canon(c))
            if RE_FOUNDING.search(c) and (any((g and g in cb for g in call)) or re.match('(?i)\\W*(?:anh|chị|ông|bà|cô)\\b', c)):
                wrong.append(c)
    return wrong

def object_only_ids(q, pick):
    out = set()
    for i in pick[1:]:
        if D['node'].get(i, {}).get('type') not in ('NGUOI', 'NHOM_NHAC'):
            continue
        name_ = [name_of(i)] + [m_['span'] for m_ in NR.recognize(q) if m_['ids'] and m_['ids'][0][0] == i]
        if any((re.search('(?i)(?:với|cùng|cho|của)\\s+' + re.escape(t), q) for t in name_)) and (not any((re.search('(?i)(?:^|[?.!,]\\s*)' + re.escape(t) + '\\s+(?:có|đã|từng|hát|là)', q) for t in name_))):
            out.add(i)
    return out

def edge_relations():
    from app.nlu import constraint_matcher
    return {r for r, v in constraint_matcher.QH.items() if v['loai'] == 'canh'}

def scoring_context(q, qh, pick, ms, r0, new):
    from app.nlu import constraint_matcher
    g = {}
    for yn_ in Y_NLU.get():
        for r_ in [t for t, _ in DLG.MEANING[yn_][1]] if yn_ in DLG.MEANING else [yn_]:
            if r_ in constraint_matcher.QH:
                g[r_] = 1.0
    qh_ = {}
    for r_, v in g.items():
        if constraint_matcher.QH[r_]['loai'] == 'canh':
            qh_[r_] = max(qh_.get(r_, 0.0), v)
        else:
            col = constraint_matcher.ATTR_COLUMN.get(r_) or []
            for c in [col] if isinstance(col, str) else col:
                qh_['tt:' + c[3:]] = max(qh_.get('tt:' + c[3:], 0.0), v)
    yns = [((r0 or {}).get('phan_tich') or {}).get('y_nghia')] + list(Y_NLU.get())
    for yn in dict.fromkeys((y for y in yns if y)):
        if yn in DLG.MEANING:
            for t, _ in DLG.MEANING[yn][1]:
                qh_[t] = 1.0
        elif yn in DLG.TT_YN:
            for c in DLG.TT_YN[yn][1]:
                qh_['tt:' + c] = 1.0
    for t, v in list(qh_.items()):
        if t in ('SANG_TAC', 'SANG_TAC_BAI', 'TRINH_BAY') or t == 'tt:phat_hanh':
            qh_['bai'] = max(qh_.get('bai', 0.0), v)
    name_ = [name_of(i) for i in pick] + list(ms)
    opening = [x for x in new if re.fullmatch('(?:19|20)\\d\\d', x) or x in ('quán quân', 'á quân', 'hlv', 'giám khảo', 'thí sinh')]
    return {'quan_he': qh_, 'ten': name_, 'dau_moi': opening}
ROLE = [('hát|ca sĩ|trình bày|thể hiện', ['trình bày', 'song ca']), ('viết|sáng tác|nhạc sĩ|tác giả', ['sáng tác bài', 'viết bài cho']), ('sản xuất', ['sản xuất']), ('em trai|anh trai|chị|em gái|vợ|chồng|con|bố|mẹ|người thân', ['người thân']), ('thành viên|nhóm', ['thành viên']), ('học trò|thầy|dạy|hlv|huấn luyện', ['là thầy / hlv của'])]

def clues(q):
    k = DLG.canon(q)
    return re.findall('\\b(?:19|20)\\d\\d\\b', k) + [x for x in ('quán quân', 'á quân', 'hlv', 'giám khảo', 'thí sinh') if x in k] + [n for p, ns in ROLE if re.search(p, k) for n in ns]

def best(text_line, new):
    dm = [(sum((1 for x in new if x in DLG.canon(d[1]))), d) for d in text_line]
    high = max((c for c, _ in dm), default=0)
    return [d for c, d in dm if c == high] if high > 0 else text_line

def prioritize(text_line, new):
    dm = [(sum((1 for x in new if x in DLG.canon(d[1]))), d) for d in text_line]
    return [d for _, d in sorted(dm, key=lambda x: -x[0])]
SYS_PIPELINE = "Bạn là bạn trò chuyện am hiểu nhạc Việt. Xưng 'mình', gọi người dùng là 'bạn', giọng vui vẻ, thân thiện, tự nhiên như nói chuyện; câu ngắn, không trịnh trọng. Trả lời đúng điều được hỏi, chỉ dựa trên các dòng dữ kiện bên dưới: hỏi mấy lần / mấy mùa thì đếm, hỏi năm thì nêu năm, câu có nhiều ý thì trả lời ĐỦ từng ý theo thứ tự. Trả lời ĐÚNG điều được hỏi, kèm chi tiết gắn với CHÍNH điều đó (bài hát, năm, chương trình, vai trò); KHÔNG kể các quan hệ / thông tin khác không được hỏi (trừ câu xin giới thiệu); KHÔNG lặp lại một ý hai lần; không mở đầu mọi câu bằng tên người – câu sau dùng 'anh / chị / ông / bà'. Danh sách thì kể tới 10–12 tên (nổi bật trước, kèm bài / năm nếu có) và nói tổng số; người dùng hỏi LIỆT KÊ / 'những … nào' / 'tất cả' thì kể ĐỦ mọi mục có trong các dòng, không cắt bớt. Chỉ khi câu hỏi dạng có / không thì mới mở đầu bằng 'Có' hoặc 'Không'. Ý nào không có dòng dữ kiện thì nói đúng MỘT câu 'Phần <điều được hỏi> mình chưa có thông tin.' – không bỏ im lặng, không hỏi người dùng có muốn nghe thêm không. Câu hỏi về BÀI HÁT / album: luôn nêu TÊN người (không dùng anh / chị / ông / bà). Mỗi người giữ MỘT cách gọi trong cả câu trả lời (theo các dòng XƯNG HÔ). Không bao giờ trách người dùng, không nhắc tới 'dữ liệu', 'bảng', 'dòng', 'nguồn', 'đồ thị'. Không bịa tên, năm, số. Đây là cuộc trò chuyện đang diễn ra: KHÔNG chào lại, vào thẳng câu trả lời; độ dài theo lượng thông tin có (thường 3–8 câu, người dùng xin 'chi tiết / liệt kê / thêm' thì viết đầy đủ hơn). Chỉ viết tiếng Việt. Xưng hô: nghệ sĩ sinh sau 1960 gọi 'anh' / 'chị' (nam / nữ), sinh trước 1960 gọi 'ông' / 'bà', nhóm nhạc gọi 'nhóm' / 'họ'. Không dùng các chữ 'dữ kiện', 'dữ liệu', 'thông tin được cung cấp' — cứ nói như mình biết hay chưa biết. Các dòng 'KIỂM CHỨNG' là sự thật đã tra: nếu câu của người dùng có giả định SAI so với chúng (nhầm hai người là một, nhầm quan hệ, nhầm loại) thì nói thẳng nhưng nhẹ nhàng là chưa đúng và sửa lại cho đúng; nếu người dùng nói đúng thì xác nhận. Không chiều theo người dùng khi họ sai, không tự thêm mức quan hệ (ví dụ 'anh em họ') mà dòng không ghi; không gợi ý điều trái với các dòng KIỂM CHỨNG. Nếu chỉ có ít dòng thì nói thật là mình mới biết chừng đó, KHÔNG nói 'còn nhiều bài / tác phẩm khác'. Chỉ nói 'Không' dứt khoát khi dòng KIỂM CHỨNG ghi có bằng chứng ngược lại (ví dụ quan hệ thật khác với điều người dùng nói); dòng KIỂM CHỨNG ghi CHƯA thấy ghi nhận thì nói 'mình chưa thấy ghi nhận …' và mời người dùng nêu tên bài / chương trình để kiểm thêm – không khẳng định là không có. Viết đủ dấu câu (dấu chấm cuối mỗi câu). Trình bày: câu hỏi có nhiều ý thì mỗi ý trả lời thành một đoạn RIÊNG (xuống dòng giữa các đoạn); nhiều mục CÙNG một quan hệ (từ 2 mục) thì viết MỘT dòng dẫn cho quan hệ đó kết thúc bằng dấu hai chấm rồi mỗi mục một dòng bắt đầu bằng '• ' (kèm năm / bài trong ngoặc nếu có); quan hệ khác thì dòng dẫn khác; không gộp các mục bằng dấu phẩy, không lặp lại cả câu cho từng mục. Không hỏi người dùng có muốn nghe / kể thêm không. Hỏi 'hiện / hiện đang / bây giờ' mà các dòng không ghi thời điểm hiện tại: đừng chỉ nói chưa biết – trả lời bằng những gì đã biết (nghề, năm hoạt động, các bài / hợp tác kèm năm, gần nhất trước) và nói rõ đó là những gì mình biết tới nay."
SYS_PIPELINE = DOM.ap(SYS_PIPELINE)  # lĩnh vực theo APP_DOMAIN (app/domain.py)
SYS_CHAT = "Bạn là bạn trò chuyện am hiểu nhạc Việt. Xưng 'mình', gọi người dùng là 'bạn', vui vẻ, thân thiện, ngắn gọn (1–3 câu). Đáp lại tự nhiên lời chào / tâm sự / câu xã giao, rồi khéo léo gợi ý họ hỏi về ca sĩ, nhạc sĩ, bài hát, nhóm nhạc, cuộc thi hay giải thưởng nhạc Việt. Không bịa thông tin cụ thể về nghệ sĩ. Chỉ chào khi người dùng chào. Chỉ viết tiếng Việt."
SYS_CHAT = DOM.ap(SYS_CHAT)  # lĩnh vực theo APP_DOMAIN (app/domain.py)

def sanitize(t):
    t = re.sub('Không\\s*客气', 'Không có gì', t or '')
    t = re.sub('[\\u3040-\\u30ff\\u3400-\\u9fff\\uac00-\\ud7af]+', '', t)
    return t.strip()
AWARD_HEAD = {'anh', 'chị', 'em', 'bạn', 'mình', 'có', 'không', 'ngoài', 'bên', 'còn', 'ví', 'giả', 'chắc', 'rõ', 'đúng', 'vâng', 'dạ', 'ông', 'bà', 'cô', 'họ', 'nhóm', 'bài', 'giải', 'năm', 'ngoài ra', 'tuy', 'nhưng', 'và', 'về', 'theo', 'trong', 'tại', 'sau'}
RE_PUNCTUATION_NEW = '(?:Anh|Chị|Ông|Bà|Mình|Em|Nhóm|Bạn|Trong|Ngoài ra|Còn|Tuy nhiên|Nhưng|Cô|Họ|Bài|Năm)'
WORD_SWAP_DROP_CTX = set('là gồm như bài ca khúc album với của cho và về tên có hát trình bày sáng tác viết nghe thì mà hoặc hay cùng cả như là bao gồm nhất trong ngoài từ đến tới qua bởi'.split())

def drop_sentences(t, wrong):
    outgoing = []
    for text_line in (t or '').splitlines():
        retain = [c for c in split_sentences(text_line) if c not in wrong and c.strip() not in wrong]
        if retain:
            outgoing.append(' '.join(retain))
        elif not text_line.strip() and outgoing and outgoing[-1]:
            outgoing.append('')
    return '\n'.join(outgoing).strip()

def capitalized_names(t):
    out, cur = ([], [])
    for w in re.findall('[\\w\\-&/]+|[^\\w\\s]', t or ''):
        if w[:1].isupper() or (cur and w[:1].isdigit()):
            cur.append(w)
        elif cur:
            out.append(' '.join(cur))
            cur = []
    if cur:
        out.append(' '.join(cur))
    return out

def split_sentences(t):

    def _cut(m_):
        return m_.group(0) if m_.group(1).lower() in WORD_SWAP_DROP_CTX else m_.group(1) + '. '
    t = re.sub(f'(?<![\\w\\-])([a-zà-ỹđ0-9][\\w\\-]*[)»\\"]?)\\s+(?={RE_PUNCTUATION_NEW}\\s)', _cut, t or '')
    return [c.strip() for c in re.split('(?<=[.!?])\\s+|\\n+', t) if c.strip()]

def _split_item(x):
    item, pair, cur = ([], 0, '')
    for ch in x:
        if ch in '(«“':
            pair += 1
        elif ch in ')»”' and pair:
            pair -= 1
        if pair == 0 and ch == ',':
            item.append(cur)
            cur = ''
            continue
        cur += ch
    item.append(cur)
    item = [m.strip() for m in item if m.strip()]
    if item and ' và ' in item[-1] and ('(' not in item[-1].rsplit(' và ', 1)[1]):
        opening, ending = item[-1].rsplit(' và ', 1)
        item[-1:] = [opening.strip(), ending.strip()]
    return [m for m in item if m]
RE_LIST_LEAD = re.compile('^(?P<dan>.{3,160}(?:\\b(?:là|gồm|gồm có|bao gồm|như|với|có)|:))\\s+(?P<ds>.+?)[.!]?$')
RE_LEAD_ADDRESS = re.compile('(?i)(?:nơi sinh|quê(?: quán)?|quê / xuất thân|xuất thân|nơi mất|sinh(?: ra)?(?: ở| tại)?|địa chỉ|nơi ở|sống ở|mất (?:ở|tại))\\s*:?\\s*$')

def is_address(lead, item):
    if RE_LEAD_ADDRESS.search(lead or ''):
        return True
    from app.retrieval import profile as PROF
    tv = PROF.place_words()
    dd = sum((1 for m_ in item if DLG.strip_accents(DLG.canon(re.sub('^(?:thị xã|thành phố|tỉnh|huyện|xã|phường|quận)\\s+', '', m_, flags=re.I))) in tv or re.search('(?i)việt nam|hoa kỳ|pháp|liên bang đông dương', m_)))
    return dd >= max(2, 0.5 * len(item))
MAX_ITEM = 200
RE_FRAGMENT = re.compile('(?i)^(?:và|năm|vào năm|bài|album|hạng mục|mùa)\\b|^\\(?\\d{4}\\)?$')

def is_fragment(item):
    return any((RE_FRAGMENT.search(x.strip()) for x in item))

def to_list(c):
    m = RE_LIST_LEAD.match(c)
    if not m or ',' not in m.group('ds') or m.group('dan').count('«') != m.group('dan').count('»') or (m.group('dan').count('(') != m.group('dan').count(')')) or (m.group('dan').count(',') >= 2):
        return [c]
    item = _split_item(m.group('ds'))
    child = None
    if item and re.match('^(?:\\d+|nhiều)\\s+(?:mục |người |bài |giải |nghệ sĩ )?khác$', item[-1]):
        child = item.pop()
    qh_ = m.group('dan').rstrip().endswith(':') or _same_relation(m.group('dan').rstrip(' :').split())
    if is_fragment(item) or len(item) < (2 if qh_ else 3) or any((len(x.split()) > (12 if qh_ else 6) for x in item)) or is_address(m.group('dan'), item) or (not qh_ and any((re.search('(?i)(?<!\\w)(?:sinh|tại|ngày|tháng|năm \\d|là|ở)(?!\\w)', x) for x in item))):
        return [c]
    lead = m.group('dan').rstrip(' :') + ':'
    return [lead[:1].upper() + lead[1:]] + ['• ' + x.rstrip(' .') for x in item] + ([f'… và {child.replace(' khác', '')} mục khác.'] if child else [])

def _split_outer_pair(x, opening):
    portion, pair, cur = ([], 0, '')
    for ch in x:
        if ch in '(«“':
            pair += 1
        elif ch in ')»”' and pair:
            pair -= 1
        if pair == 0 and ch == opening:
            portion.append(cur)
            cur = ''
            continue
        cur += ch
    return [p_.strip() for p_ in portion + [cur] if p_.strip()]

def render_list(text_line):
    draw = _split_outer_pair(text_line.rstrip('. '), ';')
    outgoing, swap = ([], False)
    for v in draw:
        m = re.match('^(?P<dan>[^:]{2,160}?):\\s+(?P<ds>.+)$', v)
        item = _split_item(m.group('ds')) if m else []
        if m and len(item) >= 2 and all((len(x.split()) <= 14 for x in item)) and (not is_address(m.group('dan'), item)) and (not is_fragment(item)):
            child = item.pop() if re.match('^(?:\\d+|nhiều)\\s+(?:\\w+\\s)?khác$', item[-1]) else None
            lead = m.group('dan').strip()
            outgoing.append(lead[:1].upper() + lead[1:] + ':')
            outgoing += ['• ' + x.rstrip(' .') for x in item[:MAX_ITEM]]
            if child:
                outgoing.append(f'… và {re.match('[^ ]+', child).group()} mục khác.')
            swap = True
        else:
            v = v[:1].upper() + v[1:]
            outgoing.append(v if re.search('[.!?…»\\")]$', v) else v + '.')
    return outgoing if swap else []
WORD_AUX = set('anh chi ong ba em minh ban co la va voi cua cho da cung con nhu nhung cac mot nay do thi ma o tai vao nam bai'.split())

def merge_duplicate_items(text_line):
    out, position = ([], {})
    for d in text_line:
        m = re.match('^(\\s*• )(.+?)\\s*(?:\\(([^()]*)\\))?\\s*\\.?$', d)
        if not m:
            out.append(d)
            continue
        k = (m.group(1), DLG.strip_accents(DLG.canon(m.group(2))))
        if k in position:
            j, name_, ph = position[k]
            if m.group(3) and m.group(3) not in ph:
                ph.append(m.group(3))
            out[j] = f'{m.group(1)}{name_}' + (f' ({', '.join(ph)})' if ph else '')
            out.append(None)
        else:
            position[k] = (len(out), m.group(2), [m.group(3)] if m.group(3) else [])
            out.append(d)
    kq = []
    for j, d in enumerate(out):
        if d is None:
            continue
        if d.rstrip().endswith(':') and (not d.lstrip().startswith('•')):
            after = []
            for x in out[j + 1:]:
                if x is not None and (not x.lstrip().startswith('•')):
                    break
                after.append(x)
            if after and all((x is None for x in after)):
                continue
        kq.append(d)
    return kq

def drop_repeats(text_line):
    outgoing, done = ([], set())
    for d in text_line:
        word = [w for w in re.findall('\\w+', DLG.strip_accents(d.lower())) if w not in WORD_AUX and len(w) > 1]
        new_name = [w for w in ' '.join(capitalized_names(d)[1:] if d[:1].isupper() else capitalized_names(d)).split() + re.findall('\\d+', d) if any((p_ not in done for p_ in re.findall('\\w+', DLG.strip_accents(w.lower())) if len(p_) > 1 or p_.isdigit()))]
        if not d.startswith('• ') and (not d.rstrip().endswith(':')) and (len(word) >= 6) and (not new_name) and (sum((1 for w in word if w in done)) >= 0.85 * len(word)):
            continue
        outgoing.append(d)
        done.update(word)
    return outgoing

def _relation_labels():
    if '_nhan_qh' not in D:
        v = {DLG.strip_accents(x.lower()) for x in list(LABEL.values()) + list(LABEL_REVERSE.values())}
        v |= {DLG.strip_accents(x) for x in ('phat hanh', 'phat hanh bai', 'phat hanh album', 'phat hanh san pham cua', 'trinh bay bai', 'sang tac bai', 'viet bai', 'hat bai', 'hat cung', 'dong vai', 'doat', 'doat giai', 'nhan giai', 'co bai', 'gom', 'hat')}
        v |= {x + ' bai' for x in list(v)}
        D['_nhan_qh'] = {x for x in v if x not in ('co', 'hat', 'co bai')}
    return D['_nhan_qh']

def _same_relation(w):
    t = DLG.strip_accents(' '.join(w).lower().rstrip(' ,:'))
    return any((t.endswith(' ' + n) and len(t) > len(n) + 1 for n in _relation_labels()))

def merge_patterns(text_line, min_=3):
    outgoing, i = ([], 0)
    while i < len(text_line):
        if text_line[i].startswith('• ') or text_line[i].endswith(':'):
            outgoing.append(text_line[i])
            i += 1
            continue
        w0 = text_line[i].split()
        best_j, best_k = (i + 1, 0)
        for k in range(min(len(w0) - 1, 10), 1, -1):
            j = i + 1
            while j < len(text_line) and (not text_line[j].startswith('• ')) and (not text_line[j].endswith(':')) and (text_line[j].split()[:k] == w0[:k]) and (len(text_line[j].split()) > k):
                j += 1
            ok_ = j - i >= 2 and _same_relation(w0[:k]) or (j - i >= min_ and k >= 4 and any((x[:1].islower() for x in w0[1:k])))
            if ok_ and j > best_j:
                best_j, best_k = (j, k)
        if best_k:
            outgoing.append(' '.join(w0[:best_k]).rstrip(',') + ':')
            outgoing += ['• ' + ' '.join(d.split()[best_k:]).rstrip('.') for d in text_line[i:best_j]]
            i = best_j
        else:
            outgoing.append(text_line[i])
            i += 1
    return outgoing
RE_NEW_ADD = re.compile('(?i)(?:^|(?<=[.!?\\n]))\\s*[^.!?\\n]*(?:bạn|cậu|anh|chị|em)\\s+(?:có\\s+)?(?:muốn|cần)\\s+(?:mình|tôi|biết|nghe|tìm hiểu|xem)[^.!?\\n]*(?:thêm|nữa|chi tiết|không)[^.!?\\n]*[?!.]?')

def drop_offers(t):
    out = RE_NEW_ADD.sub('', t or '').strip()
    return out if len(out) >= 10 else t or ''

def missing_punctuation(t):
    return any((len(d.split()) >= 18 and (not re.search('[,.;:!?]', d)) for d in (t or '').splitlines()))

def missing_commas(t):
    return sum((1 for d in (t or '').splitlines() for c in re.split('(?<=[.!?])\\s+', d) if len(c.split()) >= 14 and ',' not in c))


def restore_list_commas(out, facts):
    """Mô hình nhỏ hay bỏ dấu phẩy giữa các mục đã có dấu phẩy trong dữ kiện («là ca sĩ nhạc sĩ rapper nhà sản xuất», «Chicago Illinois»);
    câu ngắn (< 14 từ) không bị missing_commas bắt. Luật chung: mục = phần tử 1–4 từ của mọi danh sách «a, b, c» trong dữ kiện đã gửi mô hình;
    trong câu viết ra, một chuỗi ≥ 2 mục liền nhau chỉ cách bằng khoảng trắng được nối lại bằng dấu phẩy. Không thêm / bớt chữ nào."""
    items = set()
    for d in facts or ():
        for seg in re.split(r'[|\[\]();:\n]', str(d)):
            ps = [p.strip(' .«»"') for p in seg.split(',')]
            if len(ps) >= 2:
                items.update(p for p in ps if p and 1 <= len(p.split()) <= 4 and not re.search(r'\d', p))
    if not items or not out:
        return out
    alt = '|'.join(re.escape(x) for x in sorted(items, key=len, reverse=True))
    one = re.compile(rf'(?<!\w)(?:{alt})(?!\w)')
    run = re.compile(rf'(?<!\w)(?:{alt})(?:[ \t]+(?:{alt}))+(?!\w)')

    def _fix(m):
        parts = [x.group(0) for x in one.finditer(m.group(0))]
        return ', '.join(parts) if ' '.join(parts) == re.sub(r'\s+', ' ', m.group(0)) else m.group(0)
    return run.sub(_fix, out)

def merge_lead_lines(text_line):
    outgoing, lead = ([], None)
    for d in text_line:
        if d.startswith('• '):
            outgoing.append(d)
            continue
        if lead and d == lead:
            continue
        if lead and d.startswith(lead[:-1] + ' ') and (len(d) - len(lead) < 80):
            outgoing.append('• ' + d[len(lead):].strip().rstrip('.'))
            continue
        outgoing.append(d)
        lead = d if d.endswith(':') else None
    return outgoing

def indent_items(t):
    return '\n'.join(('   • ' + d.lstrip()[2:] if d.lstrip().startswith('• ') else d for d in (t or '').splitlines()))

def fix_sentence_starts(t):
    outgoing = []
    for text_line in (t or '').splitlines():
        text_line = text_line.strip()
        if not text_line:
            continue
        if re.match('^[•\\-–*]\\s+', text_line):
            outgoing.append('• ' + re.sub('^[•\\-–*]\\s+', '', text_line))
            continue
        draw_list = render_list(text_line)
        if draw_list:
            outgoing += draw_list
            continue
        passage = []

        def _expand_paragraph(passage):
            g, cur = (merge_patterns(passage, min_=99), [])
            for x in g:
                if x.startswith('• ') or x.endswith(':'):
                    if cur:
                        outgoing.append(' '.join(cur))
                        cur = []
                    outgoing.append(x)
                else:
                    cur.append(x)
            if cur:
                outgoing.append(' '.join(cur))
        for c in split_sentences(text_line):
            c = re.sub('\\s+([,.;:!?])', '\\1', c).strip()
            if not c:
                continue
            c = c[:1].upper() + c[1:]
            ds = to_list(c)
            if len(ds) > 1:
                if passage:
                    _expand_paragraph(passage)
                    passage = []
                outgoing += ds
                continue
            if not re.search('[.!?…»\\"):]$', c):
                c += '.'
            passage.append(c)
        if passage:
            _expand_paragraph(passage)
    outgoing2 = []
    for k_, d_ in enumerate(outgoing):
        item_ = _split_item(d_.rstrip('. ')) if k_ and outgoing[k_ - 1].endswith(':') and (not d_.startswith('• ')) else []
        if len(item_) >= 3 and all((len(x.split()) <= 12 for x in item_)) and (not is_address(outgoing[k_ - 1], item_)):
            sub_ = None
            if re.match('^(?:\\d+|nhiều)\\s+(?:\\w+\\s)?khác$', item_[-1]):
                sub_ = item_.pop()
            outgoing2 += ['• ' + x for x in item_[:MAX_ITEM]]
            enough_ = len(item_) - MAX_ITEM + (int(re.match('\\d+', sub_).group()) if sub_ and sub_[:1].isdigit() else 0)
            if enough_ > 0:
                outgoing2.append(f'… và {enough_} mục khác.')
        else:
            outgoing2.append(d_)
    outgoing = outgoing2
    out_, i = ([], 0)
    while i < len(outgoing):
        out_.append(outgoing[i])
        if outgoing[i].endswith(':') and i + 1 < len(outgoing) and (not outgoing[i + 1].startswith('• ')):
            opening = ' '.join(outgoing[i + 1].split()[:2]).lower()
            j = i + 1
            while j < len(outgoing) and (not outgoing[j].startswith('• ')) and (' '.join(outgoing[j].split()[:2]).lower() == opening) and (len(outgoing[j]) <= 160):
                j += 1
            if j - (i + 1) >= 2:
                out_ += ['• ' + x.rstrip('.') for x in outgoing[i + 1:j]]
                i = j
                continue
        i += 1
    out_ = merge_lead_lines(drop_repeats(merge_duplicate_items(merge_patterns(out_))))
    for k_ in range(len(out_) - 1):
        d_ = out_[k_]
        if out_[k_ + 1].startswith('• ') and (not d_.startswith('• ')) and d_.endswith('.') and (_same_relation(d_[:-1].split()) or re.search('(?i)(?:với|cho|gồm|là|như|sau|bài|của)$', d_[:-1])):
            out_[k_] = d_[:-1] + ':'
    return '\n'.join(out_).strip()

def unknown_names(out, available):
    is_, cur = ([], [])
    for w in re.findall("[\\w\\-’'.]+|[^\\w\\s]", out) + ['.']:
        if w[:1].isalpha() and w[:1].isupper():
            cur.append(w.strip('.'))
            continue
        word = list(cur)
        while word and word[0].lower() in AWARD_HEAD:
            word = word[1:]
        if len(word) >= 2:
            k = DLG.strip_accents(DLG.canon(' '.join(word)))
            if k and k not in available:
                is_.append(' '.join(word))
        cur = []
    return is_

def small_talk(q, cid):
    tt = summarize_history(DLG.STATE.get(cid) or {}, 2)
    msgs = [{'role': 'system', 'content': SYS_CHAT + (f' (Trước đó hai bên đã nói về:\n{tt}\n— chỉ để biết, KHÔNG tự kể thêm về những người đó nếu người dùng không hỏi.)' if tt else '')}]
    out = D['goi_llm'](msgs + [{'role': 'user', 'content': q}], 160)
    out = sanitize(out)
    if out and (not re.search('(?i)\\b(?:chào|hello|hi|xin chào)\\b', q)):
        out = re.sub('^(?:Chào bạn|Xin chào|Chào)[!,.]?\\s*', '', out).strip()
        out = out[:1].upper() + out[1:]
    return out or None
REL_RELATIVE = {'anh_chi_em': 'anh / chị / em (cùng nhà)', 'vo_chong': 'vợ chồng', 'cha_con': 'cha / mẹ – con', 'me_con': 'mẹ – con', 'ho_hang': 'họ hàng', 'cha_me_con': 'cha / mẹ – con'}
# mã quan hệ cha / mẹ – con: VN ghi cha_con / me_con, đồ thị quốc tế ghi cha_me_con (cha_me = id của cha / mẹ). Mọi chỗ đọc mã đi qua bộ này.
KIN_PARENT = ('cha_con', 'me_con', 'cha_me_con')
KIN_SYNONYM = {'bo': 'cha', 'ba': 'cha', 'ma': 'me', 'u': 'me'}

def _short_name(i):
    t = DLG.strip_accents(DLG.canon(name_of(i))).split()
    return ' '.join(t[:2]) if len(t) >= 2 else t[0] if t else ''

def _edge_types_for(rel):
    h = {}
    for t, d in (DLG.MEANING.get(rel) or ('', []))[1]:
        h[t] = d if t not in h or h[t] == d else '~'
    return h
ALL_EDGES = lambda: sorted({t for v in TIERS.GROUP.values() for t in v['canh'] or {}} | set(LABEL))
NUM_TOK = {'yes_no': 200, 'quan_he': 200, 'value': 200, 'count': 200, 'compare': 300, 'other': 300, 'list': 500, 'intro': 550}

def block_budget():
    if GT_NLU.get():
        return int(os.environ.get('NGAN_SACH_KHOI_GT', '8000'))
    if any((t in ('list', 'count', 'compare', 'other') for t, _, _, _ in Y_SUB.get())):
        return int(os.environ.get('NGAN_SACH_KHOI_DS', '6000'))
    return BUDGET_BLOCK()

def writer_tokens(intro=False):
    ys = [t for t, _, _, rel in Y_SUB.get()] or ['other']
    n = sum((NUM_TOK.get('intro' if t == 'other' and intro else t, 300) for t in ys))
    return min(1300, max(n, 550 if intro else 0))

def facts_by_intent(subs, kc=()):
    out, enough = ([], True)
    for t, s_, o_, rel in subs:
        if t in ('yes_no', 'quan_he') and s_ and o_:
            out += [f'{name_of(i)} | {DLG.describe(i).get('mo_ta') or ''}'.rstrip(' |') for i in (s_, o_) if i in D['node']]
            if not any((name_of(s_) in d and name_of(o_) in d for d in kc)):
                out += [d for b, d in edge_lines(s_, [x for x in ALL_EDGES() if x != 'HOP_TAC']) if b == o_]
        elif t in ('list', 'count') and s_ and rel and _edge_types_for(rel):
            h = _edge_types_for(rel)
            out += [d for _, d in edge_lines(s_, list(h), direction=h)][:40]
        else:
            enough = False
    return (list(dict.fromkeys(out)), enough)

def dedupe_passages(ds):
    out, drop = ([], [])
    for d in ds:
        w = set(DLG.strip_accents(DLG.canon(d)).split())
        if any((len(w & w2) >= 0.8 * len(w | w2) or DLG.strip_accents(DLG.canon(d)) in DLG.strip_accents(DLG.canon(d2)) for d2, w2 in zip(out, drop))):
            continue
        out.append(d)
        drop.append(w)
    return out

def _vague_link(q):
    """intl: từ nối mơ hồ giữa hai người («quen nhau», «dính dáng», không dấu cũng nhận) – cùng bảng với luật N.6 của frame_check."""
    from app.nlu import frame_check as FC_
    return bool(FC_._VAGUE_LINK.search(DLG.strip_accents(DLG.canon(q or ''))))

def verify(pick, q=''):
    text_line, pair = ([], [])
    ids = [i for i in dict.fromkeys(pick) if i in D['node']][:4]
    for k, a in enumerate(ids):
        for b in ids[k + 1:]:
            rs = [r for r in D['q']('MATCH (x:Entity {node_id:$a})-[e]-(y:Entity {node_id:$b}) RETURN type(e) AS t, startNode(e) = x AS ra, properties(e) AS p', a=a, b=b) or [] if not GQ.weak_edge({'rel': r['t'], 'p': r['p']})]
            qb = DLG.strip_accents(DLG.canon(q))
            na, nb = (_short_name(a), _short_name(b))
            unify = bool(re.search(f'(?:{re.escape(na)}|{re.escape(nb)})[\\w\\s\\-]*?\\b(?:sao lai|la|chinh la|cung la)\\s+(?:{re.escape(nb)}|{re.escape(na)})', qb))
            if unify and D['node'][a]['type'] == D['node'][b]['type'] == 'NGUOI':
                text_line.append(f'KIỂM CHỨNG: {name_of(a)} và {name_of(b)} là HAI NGƯỜI KHÁC NHAU.')
            if not rs and (not {D['node'][a]['type'], D['node'][b]['type']} <= {'NGUOI', 'NHOM_NHAC'}):
                continue
            if not rs:
                text_line.append(f'KIỂM CHỨNG: CHƯA thấy ghi nhận quan hệ trực tiếp nào giữa {name_of(a)} và {name_of(b)} (chưa ghi nhận, KHÔNG phải bằng chứng là không có).')
                ps_ = indirect_paths(a, b) if any((t_ == 'quan_he' for t_, _, _, _ in Y_SUB.get())) or re.search('(?i)quan hệ|liên quan|liên hệ', q or '') \
                    or (DOM.INTL and _vague_link(q)) else []
                if ps_:
                    record_paths(ps_)
                    text_line.append('KIỂM CHỨNG: hai bên chỉ liên hệ GIÁN TIẾP – nói rõ trong câu trả lời: ' + '; còn '.join((path_sentence(p) for p in ps_)) + '.')
                pair.append((a, b, set()))
                continue
            typ = set()
            for r in rs:
                x, y = (a, b) if r['ra'] else (b, a)
                ct = ''
                if r['t'] == 'NGUOI_THAN':
                    ct = f' ({REL_RELATIVE.get(r['p'].get('quan_he'), r['p'].get('quan_he') or '')})'
                    ev = (r['p'].get('evidence') or '')[:160]
                    ct += f'; trích: «{ev}»' if ev else ''
                elif r['p'].get('bai'):
                    ct = f' (bài: {r['p']['bai']})'
                text_line.append(f'KIỂM CHỨNG: {name_of(x)} | {LABEL.get(r['t'], r['t'])} | {name_of(y)}{ct}')
                typ.add(r['t'])
            pair.append((a, b, typ))
    return (list(dict.fromkeys(text_line)), pair)

def _short_display_name(i):
    tt = (D.get('TT') or {}).get(i) or {}
    return (tt.get('ten_goi') or '').strip() or DLG.orig(D['node'][i]['name'])
TYPE_ASK = [(re.compile('(?i)(?<!\\w)(?:' + DTL.pat('BAI_HAT', 'ALBUM') + '|sáng tác)(?!\\w)'), {'BAI_HAT', 'ALBUM'}), (re.compile('(?i)(?<!\\w)(?:ai|người nào|nghệ sĩ|ca sĩ|nhạc sĩ|rapper|nhóm nào)(?!\\w)'), {'NGUOI', 'NHOM_NHAC'})]

def answer_frame(r0, pick, q=''):
    done = r0.get('dap_an') or {}
    if r0.get('cong_cu') == 'nhieu_yeu_cau' and r0.get('tach'):
        y_ = [(t['cau'], FS.clip_items(re.sub('\\*\\*', '', t.get('tra_loi') or '').strip(), 420)) for t in r0['tach'] if t.get('tra_loi') and t.get('cong_cu') in ('quan_he', 'thuoc_tinh', 'chuong_trinh', 'thoi_gian')]
        return {'tach': y_} if y_ else None
    if r0.get('cong_cu') not in ('quan_he', 'chuong_trinh', 'thuoc_tinh') or not done:
        return None
    tt = [x.get('id') for x in r0.get('thuc_the') or [] if isinstance(x, dict)]
    if tt and (not set(tt) & set(pick)):
        return None
    form = (r0.get('phan_tich') or {}).get('dang')
    if form == 'gioi_thieu':
        return None
    if isinstance(done.get('gia_tri'), dict) and done['gia_tri']:
        return {'gia_tri': {k: str(v) for k, v in done['gia_tri'].items() if v}, 'cau': r0.get('tra_loi') or ''}
    if done.get('trang_thai') == 'CHUA_GHI_NHAN':
        return None
    if isinstance(done.get('co'), bool):
        return {'co': done['co']}
    if done.get('ten') and isinstance(done['ten'], list):
        return {'ten': list(done['ten']), 'so': done.get('so') or len(done['ten']), 'du': True, 'tu_luat': True, 'dan': (r0.get('tra_loi') or '').split(':')[0].replace('**', '').strip() + ':'}
    if form == 'dem' and isinstance(done.get('so'), int):
        ids_ = [i for i in done.get('ids') or [] if i in D['node']]
        return {'so': done['so'], 'dem_ten': [name_of(i) for i in ids_]}
    ids = [i for i in done.get('ids') or [] if i in D['node']]
    person_ = [i for i in pick if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
    if len(person_) >= 2 and form not in ('chung', 'so_sanh'):
        return None
    type_ = [l for p_, l in TYPE_ASK if p_.search(q or '')]
    if type_ and len(type_) == 1:
        ids = [i for i in ids if D['node'][i]['type'] in type_[0]] or ids
    if ids and form in (None, 'liet_ke', 'chung'):
        return {'ten': [name_of(i) for i in ids], 'so': len(ids), 'du': bool(DLG.RE_FULL.search(q or ''))}
    return None
RE_EXPAND_HEAD = re.compile('^Liệt kê đầy đủ, chi tiết:')
RE_CAN_MODEL = re.compile('(?i)(?<!\\w)(?:vì sao|tại sao|thế nào|ra sao|như thế nào|so với|hơn|kém|khác nhau|giống nhau|giải thích|kể (?:về|thêm)|chi tiết|cụ thể|nói rõ|giới thiệu|là ai|là gì|thông tin|tiểu sử)(?!\\w)')
UNIT_TEMPLATE = {'NGUOI': 'người', 'NHOM_NHAC': 'nhóm', 'BAI_HAT': 'bài', 'ALBUM': 'album', 'GIAI_THUONG': 'giải', 'CUOC_THI': 'cuộc thi', 'CONG_TY': 'hãng đĩa' if DOM.INTL else 'công ty'}

def _address(i):
    from app.retrieval import profile as PROF
    t = D['node'].get(i, {}).get('type')
    if t in ('BAI_HAT', 'ALBUM') or str(i).startswith('bai:'):
        return f'{('album' if t == 'ALBUM' else 'bài')} «{name_of(i)}»'
    return name_of(i)

def _capitalize(c):
    return c[:1].upper() + c[1:] if c else c

def _list(item):
    return '\n'.join(('• ' + m for m in item))
SENTENCE_FIELD = {'ngay_sinh': '{S} sinh {ngay}.', 'noi_sinh': '{S} sinh tại {v}.', 'que_quan': 'Quê của {S} ở {v}.', 'que_the_loai': '{S} là người {v} (theo phân loại trên Wikipedia).', 'ten_khai_sinh': '{S} tên thật là {v}.', 'phat_hanh': '{S} phát hành {ngay}.', 'nghe_danh': '{S} còn được gọi là {v}.', 'ngay_mat': '{S} mất {ngay}.', 'noi_mat': '{S} mất tại {v}.', 'cha_me': 'Cha mẹ của {S} là {v}.', 'con': 'Con của {S}: {v}.', 'nghe_nghiep': '{S} là {v}.', 'nam_hoat_dong': '{S} hoạt động nghệ thuật trong giai đoạn {v}.', 'hoc_van': '{S} học tại {v}.', 'danh_hieu': '{S} được phong {v}.', 'nhac_cu': '{S} chơi {v}.', 'tac_pham_noi_bat': 'Các tác phẩm nổi bật của {S}: {v}.', 'the_loai': '{S} thuộc thể loại {v}.', 'phat_hanh': '{S} phát hành {ngay}.', 'hang': '{S} phát hành qua {v}.', 'thoi_luong': '{S} dài {v}.', 'ngon_ngu': '{S} được hát bằng {v}.', 'dan_toc': '{S} là người dân tộc {v}.', 'quoc_tich': '{S} mang quốc tịch {v}.'}
NOUN_COUNT = {'con': 'người con', 'nhac_cu': 'nhạc cụ', 'tac_pham_noi_bat': 'tác phẩm nổi bật', 'danh_hieu': 'danh hiệu', 'the_loai': 'thể loại', 'nghe_nghiep': 'nghề', 'hang': 'hãng'}

def _date(v):
    v = v.strip()
    if re.match('^\\d{1,2}\\s+tháng', v):
        return 'ngày ' + v
    if re.fullmatch('(?:19|20)\\d\\d', v):
        return 'năm ' + v
    return v if re.match('(?i)^(?:ngày|năm|tháng)', v) else 'vào ' + v



def age_sentence(i, born):
    import datetime
    from app.retrieval import profile as PROF
    by = PROF.year_of(born)
    if not by:
        return None
    by = int(by)
    died = PROF.year_of(((D.get('TT') or {}).get(i) or {}).get('ngay_mat'))
    S = _capitalize(_address(i))
    if died:
        return f'{S} mất năm {died}, hưởng thọ khoảng {int(died) - by} tuổi.'
    today = datetime.date.today()
    m = re.search(r'(\d{1,2})\s*tháng\s*(\d{1,2})', str(born))
    age = today.year - by
    if m:
        d_, mo_ = int(m.group(1)), int(m.group(2))
        if (today.month, today.day) < (mo_, d_):
            age -= 1
        return f'Tính đến nay (năm {today.year}), {_address(i)} {age} tuổi.'
    return f'Năm {today.year}, {_address(i)} khoảng {age} tuổi.'


YEAR_FIELD_LABEL = {'phat_hanh': 'phát hành', 'ngay_sinh': 'sinh', 'qua_doi': 'mất', 'nam_hoat_dong': 'bắt đầu hoạt động'}


def field_sentence(i, f, v, tally=False):
    S = _address(i)
    v = re.sub('<[^>]+>', '', str(v)).strip()
    item = DLG._split_values(v)
    if tally and len(item) > 1:
        return f'{_capitalize(S)} có {len(item)} {NOUN_COUNT.get(f, DLG.NAME_FIELD.get(f, f))}:\n' + _list(item)
    if f == 'vo_chong':
        g = DLG.NCTX.GENDER.get(i)
        word = 'Chồng' if g == 'nu' else 'Vợ' if g == 'nam' else 'Người bạn đời'
        return f'{word} của {S} là {v}.' if len(item) <= 1 else f'{word} của {S}: {v}.'
    tmpl = SENTENCE_FIELD.get(f)
    if not tmpl:
        return f'{_capitalize(DLG.NAME_FIELD.get(f, f.replace('_', ' ')))} của {S}: {v}.'
    return _capitalize(tmpl.format(S=S, v=v, ngay=_date(v)))
LEAD_LIST = {'viet_cho': ('{S} đã viết bài cho {n} {dv}', '{S} có {n} {dv} sáng tác'), 'sang_tac_bai': ('{S} đã viết bài cho {n} {dv}', '{S} có {n} {dv} sáng tác'), 'tac_gia': ('Những nhạc sĩ đã viết bài cho {S} ({n})', '{S} được sáng tác bởi {n} {dv}'), 'nguoi_hat': ('Những người đã hát cùng tác phẩm với {S} ({n})', '{S} được trình bày bởi {n} {dv}'), 'tac_pham': ('{S} có {n} {dv}', '{S} có {n} {dv}'), 'hoc_tro': ('Học trò của {S} ({n})', 'Học trò của {S} ({n})'), 'thay': ('Thầy, huấn luyện viên của {S} ({n})', 'Thầy, huấn luyện viên của {S} ({n})'), 'nhom': ('{S} gồm {n} thành viên', '{S} gồm {n} thành viên'), 'cong_ty': ('{S} trực thuộc hoặc ký hợp đồng với {n} {dv}', '{S} có {n} nghệ sĩ trực thuộc'), 'hang_dia': ('{S} phát hành sản phẩm qua {n} {dv}', '{S} phát hành sản phẩm của {n} {dv}'), 'dong_nhac': ('{S} {v} {n} dòng nhạc', '{S} có {n} {dv}'), 'gia_dinh': ('Người thân của {S} ({n})', 'Người thân của {S} ({n})'), 'san_xuat': ('{S} đã sản xuất {n} {dv}', '{S} được sản xuất bởi {n} {dv}'), 'album': ('{S} có {n} {dv}', '{S} có {n} {dv}'), 'dong_nghiep': ('{S} có quan hệ làm việc với {n} người trong ngành', '{S} có quan hệ làm việc với {n} người trong ngành')}
GROUP_SING = [('SONG_CA', 'song ca'), ('FEAT', 'góp giọng (featuring)'), ('HOP_CA', 'hợp ca'), ('BIEU_DIEN', 'biểu diễn cùng')]

def _unit(ids):
    typ = {D['node'][i]['type'] for i in ids if i in D['node']}
    if typ and typ <= {'NGUOI', 'NHOM_NHAC'}:
        return 'người'
    return UNIT_TEMPLATE.get(next(iter(typ)), 'mục') if len(typ) == 1 else 'mục'

def _co_singers_by_type(x, name_):
    rs = D['q']("MATCH (a:Entity {node_id:$x})-[e]-(b) WHERE type(e) IN ['SONG_CA','HOP_CA','BIEU_DIEN'] RETURN type(e) AS t, b.name AS b, e.hinh_thuc AS hf", x=x) or []
    theo = {}
    name_set = {DLG.orig(t) for t in name_}
    for r in rs:
        t = 'HOP_CA' if r['t'] == 'SONG_CA' and str(r.get('hf')) == 'hop_ca' else 'FEAT' if r['t'] == 'SONG_CA' and str(r.get('hf')) == 'featuring' else r['t']
        b = DLG.orig(r['b'])
        if b in name_set:
            theo.setdefault(t, [])
            if b not in theo[t]:
                theo[t].append(b)
    return theo

def true_value(x, y, yn):
    if not y or y not in D['node']:
        return ''
    typ = [t for t, _ in DLG.MEANING[yn][1]] if yn in DLG.MEANING else None
    if not typ:
        return ''
    rs = D['q']('MATCH (a:Entity {node_id:$y})-[e]-(b) WHERE type(e) IN $t AND b.node_id <> $x RETURN type(e) AS t, startNode(e) = a AS ra, b.node_id AS b, properties(e) AS p, coalesce(b.pagerank,0) AS pr ORDER BY pr DESC LIMIT 3', y=y, x=x, t=typ) or []
    sentence = [DLG.edge_sentence(y, r['b'], r) for r in rs[:2]]
    return 'Thực tế: ' + '; '.join(sentence) + '.' if sentence else ''
NO_REL = {'hat_cung': 'không song ca hay hợp tác với nhau', 'gia_dinh': 'không phải người thân của nhau', 'hoc_tro': 'không có quan hệ thầy – trò', 'thay': 'không có quan hệ thầy – trò', 'nhom': 'không cùng nhóm nhạc', 'viet_cho': 'không viết bài cho nhau', 'tac_gia': 'không viết bài cho nhau', 'dong_nghiep': 'không có quan hệ làm việc trực tiếp nào với nhau'}

def answer_template(k, pick, r0):
    if not k:
        return None
    tt = [x.get('id') for x in r0.get('thuc_the') or [] if isinstance(x, dict) and x.get('id') in D['node']]
    x = next((i for i in tt if i in pick), None) or (pick[0] if pick else None)
    yn = (r0.get('phan_tich') or {}).get('y_nghia')
    type_ = {y[0] for y in Y_SUB.get() or ()}
    if 'co' in k and type_ and not type_ & {'yes_no', 'quan_he'}:
        return None
    if 'co' in k:
        sentence = [c for c in split_sentences((r0.get('tra_loi') or '').replace('**', '')) if c.strip()]
        if k['co']:
            bc = next((re.sub('(?i)^\\W*có[.,]\\s*', '', c).strip() for c in sentence if not re.match('(?i)^\\W*có\\W*$', c)), '')
            return 'Có.' + (f'\n{bc}' if bc else '')
        bc = next((re.sub('(?i)^\\W*(?:không[.,]\\s*)?', '', c).strip() for c in sentence if 'Thực tế' in c), '')
        y = next((i for i in tt + list(pick) if i != x), None)
        if not bc and y and (D['node'].get(y, {}).get('type') in ('NGUOI', 'NHOM_NHAC')) and (D['node'].get(x, {}).get('type') in ('NGUOI', 'NHOM_NHAC')):
            return f'Không. {_capitalize(_address(x))} và {_address(y)} {NO_REL.get(yn, 'không có quan hệ trực tiếp nào với nhau')}.'
        if not bc:
            bc = true_value(x, y, yn)
        return 'Không.' + (f'\n{bc}' if bc else '')
    if not x:
        return None
    if 'gia_tri' in k:
        count_ = (r0.get('phan_tich') or {}).get('dang') == 'dem'
        if yn == 'tuoi':
            age_ = age_sentence(x, k['gia_tri'].get('ngay_sinh')) if k['gia_tri'].get('ngay_sinh') else None
            from app.nlu import rule_trace as RT
            RT.hit('6.7')
            return age_ or f'Mình chưa có ghi nhận năm sinh của {_address(x)} nên chưa tính được tuổi.'
        if ANS_TYPE.get() == 'NAM' and k['gia_tri']:
            from app.nlu import rule_trace as RT
            RT.hit('6.8')
            dated_ = {f: v for f, v in k['gia_tri'].items() if re.search(r'(?<!\d)(?:1[89]|20)\d\d(?!\d)', str(v))}
            if not dated_:
                return f'Mình chưa có ghi nhận năm {YEAR_FIELD_LABEL.get(yn, "")} của {_address(x)}.'.replace('năm  của', 'năm của')
            k = {**k, 'gia_tri': dated_}
        text_line = [field_sentence(x, f, v, count_) for f, v in k['gia_tri'].items() if str(v).strip()]
        if 'que_quan' in k['gia_tri'] and 'que_the_loai' in k['gia_tri']:
            text_line = [d for d, f in zip(text_line, k['gia_tri']) if f != 'que_the_loai']
        return '\n'.join(text_line) or None
    if 'ten' in k:
        name_ = list(dict.fromkeys(k['ten']))
        ids_ = [i for i in (r0.get('dap_an') or {}).get('ids') or [] if i in D['node']]
        if not name_:
            return None
        S = _capitalize(_address(x))
        if yn == 'hat_cung' and D['node'][x]['type'] in ('NGUOI', 'NHOM_NHAC'):
            theo = _co_singers_by_type(x, name_)
            if theo:
                ph = [f'{S} {nh} với {len(theo[t])} người:\n' + _list(theo[t]) for t, nh in GROUP_SING if theo.get(t)]
                return '\n'.join(ph)
        is_person = D['node'][x]['type'] in ('NGUOI', 'NHOM_NHAC')
        if yn == 'hang_dia' and (not is_person) and ids_:
            item_ = [f'bài «{DLG.orig(D['node'][i]['name'])}»' if D['node'][i]['type'] == 'BAI_HAT' else f'album «{DLG.orig(D['node'][i]['name'])}»' if D['node'][i]['type'] == 'ALBUM' else f'sản phẩm của {DLG.orig(D['node'][i]['name'])}' for i in dict.fromkeys(ids_)]
            return f'{S} phát hành:\n' + '\n'.join(('• ' + m_ for m_ in item_))
        tmpl = LEAD_LIST.get(yn)
        if not tmpl:
            return None
        from app.generation import wording as WD
        if len(name_) == 1 and is_person and WD.verb(yn, x, D):
            return f'{_capitalize(S)} {WD.verb(yn, x, D)} {WD.with_noun("dòng nhạc", name_[0]) if yn == "dong_nhac" else name_[0]}.'
        lead = (tmpl[0] if is_person else tmpl[1]).format(S=S, n=len(name_), dv=_unit(ids_), v=WD.verb(yn, x, D) or 'thuộc')
        if _unit(ids_) == 'người':
            lead = re.sub('(?<!\\w)sản xuất (?=\\d)', 'sản xuất cho ', lead)
        return f'{_capitalize(lead)}:\n' + _list(name_)
    if 'so' in k:
        name_ = list(dict.fromkeys(k.get('dem_ten') or []))
        ids_ = [i for i in (r0.get('dap_an') or {}).get('ids') or [] if i in D['node']]
        if not name_ or len(name_) != k['so']:
            return None
        person_ = sum((1 for i in ids_ if D['node'][i]['type'] == 'NGUOI'))
        group_ = sum((1 for i in ids_ if D['node'][i]['type'] == 'NHOM_NHAC'))
        dv = f'{k['so']} nghệ sĩ (gồm {person_} người và {group_} nhóm)' if person_ and group_ else f'{k['so']} {_unit(ids_)}'
        tmpl = LEAD_LIST.get(yn)
        if tmpl:
            is_person = D['node'][x]['type'] in ('NGUOI', 'NHOM_NHAC')
            from app.generation import wording as WD
            lead = (tmpl[0] if is_person else tmpl[1]).format(S=_capitalize(_address(x)), n=k['so'], dv=_unit(ids_), v=WD.verb(yn, x, D) or 'thuộc')
        else:
            lead = f'{_capitalize(_address(x))} có {dv}'
        return f'{_capitalize(lead)}:\n' + _list(name_)
    return None
RE_DETAIL_ASK = re.compile('(?i)(?<!\\w)(?:năm nào|năm bao nhiêu|khi nào|bao giờ|lúc nào|thời gian|mùa (?:nào|mấy)|hạng mục|ở (?:đâu|chương trình nào)|vai trò|như thế nào|bài nào cho)(?!\\w)')
RE_JOIN_IDEAS = re.compile('(?i)(?<!\\w)(?:và|còn|thêm|ngoài ra|so sánh|tại sao|thế nào)(?!\\w)')

def use_template(q, num_ideas=None):
    num_ideas = NUM_IDEAS.get() if num_ideas is None else num_ideas
    return num_ideas == 1 and len((q or '').split()) <= 18 and ((q or '').count('?') <= 1) and (not RE_JOIN_IDEAS.search(q or ''))

def route(q, qh, r0, pick, type_add=None, cid=None):
    if os.environ.get('DINH_TUYEN', '1') != '1' or not pick:
        return None
    if not use_template(q) or GT_NLU.get() or RE_CAN_MODEL.search(qh) or RE_CAN_MODEL.search(q):
        return None
    pt_ = r0.get('phan_tich') or {}
    if pt_.get('dang') in ('so_sanh', 'gioi_thieu', 'noi', 'chung'):
        return None
    k = answer_frame(r0, pick, qh)
    if not k:
        return None
    yn = pt_.get('y_nghia')
    if 'gia_tri' not in k and 'co' not in k:
        if RE_DETAIL_ASK.search(q) or yn in ('giai', 'cuoc_thi') or re.search('(?i)giải|đề cử|cuộc thi', q):
            return None
        if r0.get('cong_cu') == 'chuong_trinh' and any((D['node'].get(i, {}).get('type') == 'NGUOI' for i in pick)):
            return None
    tl = answer_template(k, pick, r0)
    if not tl:
        return None
    _trace(cid, dinh_tuyen='mau', khung=k, chu_the=[name_of(i) for i in pick])
    ids_ = [i for i in (r0.get('dap_an') or {}).get('ids') or [] if i in D['node']]
    r = {**r0, 'tra_loi': tl, 'via': 'manh', 'ghi_chu_manh': 'định tuyến: câu mẫu từ tầng 1 (không gọi mô hình)', 'manh': [], '_ids': pick[:4], '_ids_hoi': pick[:3], '_dap_ct': ids_[:40], '_khung': k, '_kieu': 'co_khong' if 'co' in k else 'nhom', 'nhom_hoi': [], '_mau': True, 'tuyen': 'mau'}
    for k_ in ('lam_ro', 'goi_y', 'pending'):
        r.pop(k_, None)
    return r

def split_tiers(q, qh, rel_match, r0, continue_=False, before=None, frame_has=False):
    from app.nlu import constraint_matcher
    nhoms = TIERS.asked_groups(qh, rel_match, r0, lambda _q: [])
    if continue_ and (not rel_match):
        nhoms = list(dict.fromkeys(nhoms + list((before or {}).get('nhom') or [])))
    pt_ = (r0 or {}).get('phan_tich') or {}
    intro_ = GT_NLU.get() and (not rel_match)
    expand_ = bool(DLG.FULL.get())
    if intro_ or (nhoms and (not [n for n in nhoms if n not in ('gioi_thieu', 'tieu_su')]) and ('gioi_thieu' in nhoms)):
        style = 'gioi_thieu'
    elif not nhoms:
        style = 'khong_ro'
    elif (pt_.get('dang') == 'co_khong' or frame_has) and NUM_IDEAS.get() < 2:
        style = 'co_khong'
    else:
        style = 'nhom'
    if style in ('gioi_thieu', 'khong_ro'):
        off = sorted({t for v in TIERS.GROUP.values() for t in v['canh'] or {}})
        return {'nhom': nhoms, 'cot': None, 'canh': off, 'huong': {}, 'ns': TIERS.BUDGET[style], 'kieu': style}
    edge_rel = [r for r in rel_match if constraint_matcher.QH.get(r, {}).get('loai') == 'canh']
    has_long_fill = {TIERS.group_of(r) for r in edge_rel}
    g_edge = TIERS.edges(nhoms, pt_.get('y_nghia'))
    typ = list(edge_rel)
    for n in nhoms:
        if n not in has_long_fill:
            typ += [t for t in TIERS.GROUP[n]['canh'] or {} if t not in typ]
    direction = {t: g_edge.get(t, '~') for t in typ}
    column_ = None if expand_ else TIERS.columns(nhoms)
    ns = TIERS.BUDGET['co_khong' if style == 'co_khong' else 'liet_ke' if DLG.RE_FULL.search(q) or expand_ else 'thuong']
    return {'nhom': nhoms, 'cot': column_, 'canh': typ, 'huong': direction, 'ns': ns, 'kieu': style}

def frame_lines(k):
    if not k:
        return []
    if 'tach' in k:
        return [f'KIỂM CHỨNG (ý {n + 1}: «{c.rstrip(' ?')}»): {t} – trả lời ý này đúng theo dòng này.' for n, (c, t) in enumerate(k['tach'])]
    if 'gia_tri' in k:
        return [f'KIỂM CHỨNG: {k['cau']} – phải nêu giá trị này, không được nói là chưa biết.']
    if 'co' in k:
        return [f'KIỂM CHỨNG: câu trả lời đúng là «{('Có' if k['co'] else 'Không')}» – mở đầu bằng từ đó.']
    if 'ten' not in k:
        ds_ = ', '.join(k.get('dem_ten', [])[:25])
        return [f'KIỂM CHỨNG: số đúng là {k['so']} – phải nêu đúng số này' + (f' (gồm: {ds_}).' if ds_ else '.')]
    ds = ', '.join(k['ten'][:60])
    if k.get('du'):
        return [f'KIỂM CHỨNG: đủ danh sách gồm {k['so']}: {ds}' + (' …' if k['so'] > 60 else '') + " – người dùng hỏi liệt kê: kể ĐỦ từng mục, mỗi mục một dòng '• '."]
    return [f'KIỂM CHỨNG: đủ danh sách gồm {k['so']}: {ds}' + (' …' if k['so'] > 60 else '') + (f" – kể ĐỦ cả {k['so']} tên, mỗi tên một dòng '• '." if k['so'] <= 40 else f" – kể 40 tên đầu, mỗi tên một dòng '• ', và nói tổng số {k['so']}.")]

def missing_point(out, k):
    if not k or not out or 'tach' in k:
        return []
    t = out.strip()
    tb = DLG.strip_accents(DLG.canon(t))
    if 'gia_tri' in k:
        why = []
        for f, v in k['gia_tri'].items():
            if f in ('vo_chong', 'con', 'cha_me', 'danh_hieu'):
                for p_ in _split_outer_pair(re.sub('<[^>]+>', '', v), ','):
                    name_ = DLG.strip_accents(DLG.canon(re.sub('\\s*\\(.*$', '', p_)))
                    if name_ and name_ not in tb:
                        why.append(f'phải nêu {p_.strip()[:60]}')
                continue
            year_ = re.findall('(?<!\\d)(?:1[89]|20)\\d\\d(?!\\d)', v)
            primary = DLG.strip_accents(DLG.canon(re.split('[,;(]', re.sub('<[^>]+>', '', v))[0]))
            if year_ and year_[0] not in t or (not year_ and primary and (primary not in tb)):
                why.append(f'phải nêu {v[:60]}')
        return why
    if 'co' in k:
        opening = DLG.strip_accents(DLG.canon(re.sub('^\\W*(?:dạ|vâng|ừ|à)[,\\s]+', '', t, flags=re.I)))[:12]
        use_ = opening.startswith('co') if k['co'] else opening.startswith(('khong', 'chua'))
        return [] if use_ else [f'phải mở đầu bằng «{('Có' if k['co'] else 'Không')}»']
    why = []
    if re.match('(?i)\\W*(?:chưa đúng|không đúng|không phải|sai rồi|chưa chính xác)', t):
        why.append("câu hỏi không nêu giả định nào: không mở đầu bằng 'chưa đúng / không đúng', trả lời thẳng")
    if ('ten' not in k or k['so'] > 8) and (not re.search(f'(?<!\\d){k['so']}(?!\\d)', t)):
        why.append(f'phải nêu đúng tổng số {k['so']}')
    if k.get('dem_ten') and k['so'] <= 3 and (not any((DLG.strip_accents(DLG.canon(DLG.orig(x))) in tb for x in k['dem_ten']))):
        why.append('phải nêu tên những người được đếm: ' + ', '.join(k['dem_ten']))
    if 'ten' in k:
        dup = sum((1 for x in k['ten'] if DLG.strip_accents(DLG.canon(DLG.orig(x))) in tb))
        can = min(k['so'], 40) if k.get('du') else min(k['so'], 5)
        if dup < can:
            why.append(f'phải nêu ít nhất {can} tên trong danh sách ({dup} tên đã nêu)')
    return why
RE_INTERNAL = re.compile('(?i)kiểm chứng|xưng hô\\s*:|đủ danh sách gồm|phải nêu|trạng thái hội thoại|các câu người dùng đã hỏi|đang nói về:|(?-i:\\b[a-z]+(?:_[a-z]+)+\\s*:)')
RE_ATTACH_ERROR = re.compile('(?i)như (?:bạn|cậu|anh|chị) (?:đã |vừa )?(?:nói|bảo|đề cập|nêu)')

def shorten(r0, max_=420):
    t = r0.get('tra_loi') or ''
    if not raw_rule(r0):
        return t
    out = ''
    for c in re.split('(?<=[.!?])\\s+', t):
        if len(out) + len(c) > max_ and out:
            break
        out = (out + ' ' + c).strip()
    return out

def raw_rule(r0):
    return r0.get('cong_cu') in ('tieu_su', 'gioi_thieu') or len(r0.get('tra_loi') or '') > 700

def leaks_internal(out, pb, q):
    why = []
    if out and RE_INTERNAL.search(out):
        why.append(f'không được chép chữ nội bộ «{RE_INTERNAL.search(out).group(0)}» – nói tự nhiên')
    if out and RE_ATTACH_ERROR.search(out) and (not pb):
        why.append("người dùng không nêu ý nào: không được nói 'như bạn nói'")
    return why

def contradicts_rebuttal(out, pb):
    wrong = [d for d in pb if 'CHƯA ĐÚNG' in d]
    if not wrong or not out:
        return []
    t = out.strip()
    agree = re.match('(?i)\\W*(?:đúng|chính xác|phải|ừ|vâng|có)\\b(?!\\s*(?:không|chưa))', t) and (not re.match('(?i)\\W*(?:đúng là|có lẽ)', t))

    def _head(d):
        v = re.search('đúng là: (.+?)\\. Phải', d).group(1)
        return DLG.strip_accents(DLG.canon(re.sub('^(?:sinh ở|quê)\\s+', '', re.split('[,;]', v)[0])))
    music = any((re.search('đúng là: (.+?)\\. Phải', d) and _head(d) in DLG.strip_accents(DLG.canon(t)) for d in wrong))
    why = []
    if agree:
        why.append('người dùng nói chưa đúng (xem KIỂM CHỨNG): không được mở đầu bằng đồng ý')
    if not music:
        why.append("phải nêu giá trị đúng trong dòng KIỂM CHỨNG 'CHƯA ĐÚNG'")
    if not re.search('(?i)chưa đúng|không đúng|không phải|nhầm|thực ra|mà là|chứ không|sai rồi|chưa chính xác', t):
        why.append('người dùng nói chưa đúng: phải nói rõ là chưa đúng rồi mới nêu giá trị đúng')
    return why

def say_rebuttal(pb):
    portion = []
    for d in pb:
        m = re.match('KIỂM CHỨNG: người dùng nói (.+?) – CHƯA ĐÚNG; đúng là: (.+?)\\. Phải', d)
        if m:
            portion.append(f'chưa đúng: {m.group(1)} – thực ra là {m.group(2)}')
        m = re.match('KIỂM CHỨNG: người dùng nói (.+?) – ĐÚNG \\((.+)\\)\\.', d)
        if m:
            portion.append(f'đúng: {m.group(1)} ({m.group(2)})')
    return 'Mình kiểm lại thì ' + '; '.join(portion) + '.' if portion else ''

def say_verified(kc):
    sentence = []
    for x in kc[:4]:
        x = x.replace('KIỂM CHỨNG: ', '')
        x = re.sub(';\\s*trích:.*$', '', x)
        x = x.replace('HAI NGƯỜI KHÁC NHAU', 'hai người khác nhau').replace('KHÔNG có', 'không có')
        x = re.sub('\\s*\\|\\s*', ' ', x).replace('(anh / chị / em (cùng nhà))', '(anh chị em trong nhà)')
        sentence.append(x.rstrip('.') + '.')
    return ' '.join(sentence)
ATTR_JOIN = [('ngày sinh', 'năm sinh|ngày sinh|sinh năm|tuổi'), ('quê quán', 'quê'), ('quê (thể loại)', 'quê'), ('nơi sinh', 'nơi sinh|sinh ra ở|sinh tại'), ('tên khai sinh', 'tên thật|tên khai sinh'), ('nghề', 'nghề')]
ASSERT_REL = [('(?i)(?:đạt|đoạt|giành|nhận|thắng)[^.]{0,20}(?:giải|á quân|quán quân|danh hiệu)|á quân|quán quân|hoa hậu', 'giải', ['đoạt giải', 'đạt giải tại cuộc thi', 'được đề cử']), ('(?i)(?:dòng nhạc|thể loại|trường phái)', 'dòng nhạc|thể loại|trường phái', ['thuộc dòng nhạc']), ('(?i)(?:là thành viên|thành viên của|nhóm nhạc của)', 'nhóm|thành viên', ['là thành viên của', 'có thành viên']), ('(?i)(?:làm hlv|huấn luyện viên|giám khảo)', 'hlv|huấn luyện|giám khảo', ['tham gia cuộc thi', 'là thầy / HLV của', 'là học trò của', 'có người tham gia']), ('(?i)(?<!\\w)(?:mẹ|bố|cha|vợ|chồng|con (?:trai|gái)|anh trai|em trai|chị gái|em gái|anh ruột|chị ruột|em ruột|bà nội|ông nội|cháu)(?!\\w)', 'gia đình|người thân|mẹ|bố|cha|vợ|chồng|con', ['là người thân của']), ('(?i)(?:hay |thường |dễ )?(?:bị )?nhầm (?:lẫn )?với', 'nhầm', ['trùng tên'])]
RE_NEGATION = re.compile('(?i)(?<!\\w)(?:không|chưa|chẳng)(?!\\w)(?!\\s*(?:\\?|$))')
RE_ASSERT_REL = re.compile('(?i)anh em|chị em|người thân|ruột|vợ|chồng|hợp tác|song ca|hát chung|kết hợp|cùng nhóm|họ hàng')

def errors_of(out, table, q, prev_a, pair, type_text=None):
    available = DLG.strip_accents(DLG.canon('\n'.join(table) + ' ' + q + ' ' + (prev_a or '')))
    num_has = set(re.findall('\\d+', '\n'.join(table) + ' ' + q))
    num_line = len([x for x in table if not x.startswith('KIỂM CHỨNG') and ' | là | ' not in x])
    table_txt = '\n'.join(table)
    name_table = list(dict.fromkeys((d.split(' [')[0] for d in table if ' [' in d.split(' | ')[0])))
    err = []
    for a, b, _ in pair:
        ta, tb = (DLG.strip_accents(DLG.canon(q)), None)
        na, nb = (_short_name(a), _short_name(b))
        if re.search(f'(?:{re.escape(na)}|{re.escape(nb)})[\\w\\s\\-]*?\\b(?:sao lai|la|chinh la|cung la)\\s+(?:{re.escape(nb)}|{re.escape(na)})', ta) and re.match('(?i)\\W*(?:đúng|có|phải|chính xác|ừ)\\b', out.strip()):
            err.append((out.strip().split('.')[0] + '.', [f'người dùng nói SAI: {name_of(a)} và {name_of(b)} là hai thực thể khác nhau, phải nói là chưa đúng']))
    for sentence in split_sentences(out):
        why = []
        cb_ = DLG.strip_accents(DLG.canon(sentence))
        for nm, kh, word in [(n_, k_, t_) for n_ in name_table for k_, t_ in ATTR_JOIN]:
            if re.search(f'(?i)chưa (?:biết|có thông tin|rõ)[^.]*\\b(?:{word})', sentence) and DLG.strip_accents(DLG.canon(nm)) in cb_ and any((DLG.strip_accents(DLG.canon(nm)) in DLG.strip_accents(DLG.canon(d)) and kh in d for d in table)):
                why.append(f'có {kh} của {nm} trong dữ kiện, không được nói là chưa biết')
        for word_, kh_, label_ in ASSERT_REL:
            m_kd = re.search(word_, sentence)
            name_after = capitalized_names(sentence[m_kd.end():m_kd.end() + 60]) if m_kd else []
            has_name = bool(name_after) and all((DLG.strip_accents(DLG.canon(x)) in available for x in name_after))
            if m_kd and (not has_name) and (not RE_NEGATION.search(sentence)) and (not any((n_ in table_txt for n_ in label_))):
                why.append(f'nói về «{m_kd.group(0)}» nhưng không có dòng nào loại đó')
            if re.search(f'(?i)chưa (?:biết|có thông tin|rõ)(?:(?!nhưng|tuy|song|còn|mà)[^.,;])*(?:{kh_})', sentence) and any((n_ in table_txt for n_ in label_)):
                why.append(f'có dòng «{label_[0]}» trong dữ kiện, không được nói là chưa biết')
        if num_line <= 6 and re.search('(?i)còn (?:rất )?(?:nhiều|vài|một vài|một số|những) .{0,25}(?:khác|nữa)', sentence):
            why.append('không có thêm dòng nào: phải nói là mình mới biết chừng đó')
        if re.search('(?i)kiểm chứng|dữ kiện|dữ liệu|dòng (?:trên|dưới)|đã ghi|ghi rõ|mình nhầm|câu trả lời trước', sentence):
            why.append('không được nói về cách lấy thông tin hay việc sửa lỗi')
        why += [f'tên «{x}» không có' for x in unknown_names(sentence, available)]
        if sentence.lstrip().startswith('•'):
            item_ = re.sub('\\s*\\([^)]*\\)', '', sentence.strip().lstrip('•').strip(' .;'))
            item_ = re.split('\\s+(?:–|-|:)\\s+', item_)[0]
            if len(item_) >= 3 and DLG.strip_accents(DLG.canon(item_)) not in available:
                why.append(f'mục «{item_}» không có')
        for t in re.findall('[\\"“«\']([^\\"”»\']{2,60})[\\"”»\']', sentence):
            if DLG.strip_accents(DLG.canon(t)) not in available:
                why.append(f'tên bài «{t}» không có')
        why += [f'số {x} không có' for x in re.findall('\\d{2,}', sentence) if x not in num_has]
        if re.search('(?i)(?<!phải )(?<!không )(?:anh em họ|chị em họ|trong họ|họ hàng)', sentence) and (not RE_NEGATION.search(sentence)) and ('ho hang' not in available):
            why.append('không phải họ hàng')
        cb = DLG.strip_accents(DLG.canon(sentence))
        if type_text and type_text <= {'NGUOI'} and re.search('(?i)\\b(?:nhóm (?:này|đó|nhạc này)|của nhóm|ban nhạc này)\\b', sentence):
            why.append('đây là một người, không phải nhóm')
        for a, b, typ in pair:
            if _short_name(a) in cb and _short_name(b) in cb or (_short_name(a) in cb and re.search('(?i)\\bhọ\\b|hai người', sentence)):
                if typ and RE_NEGATION.search(sentence) and RE_ASSERT_REL.search(sentence):
                    why.append(f'{name_of(a)} và {name_of(b)} CÓ quan hệ ({', '.join((LABEL.get(t, t) for t in typ))})')
                if not typ and RE_ASSERT_REL.search(sentence) and (not RE_NEGATION.search(sentence)):
                    why.append(f'{name_of(a)} và {name_of(b)} KHÔNG có quan hệ trực tiếp')
        if why:
            err.append((sentence, why))
    return err
LIGHT = ('không được nói về cách lấy', 'không có thêm dòng nào', 'đây là một người')

def severe(why):
    return [x for x in why if not x.startswith(LIGHT)]

def find(p, q):
    pat = p.pattern if hasattr(p, 'pattern') else p
    if DLG.has_accents(q):
        return re.search(pat, q, re.I)
    return re.search(pat, q, re.I) or re.search(DLG.strip_accents(pat), DLG.strip_accents(q.lower()), re.I)

def summarize_history(st, n=3):
    out = []
    for h in st.get('history', [])[-n:]:
        ai_ = ', '.join((name_of(i) for i in (h.get('ids') or [])[:2] if i in D['node']))
        out.append(f'- hỏi: {h.get('q_hieu') or h.get('q')}' + (f' (về {ai_})' if ai_ else ''))
    return '\n'.join(out)
RE_DETAIL = re.compile('(?i)chi tiết|cụ thể|liệt kê|kể (?:hết|thêm|ra)|đầy đủ|thêm (?:đi|nữa|không)|những (?:ai|bài|gì)|tất cả')
RE_ASK_RELATION = re.compile('(?i)(?<!\\w)(?:hợp tác|song ca|hát chung|hát cùng|kết hợp|featuring|feat|làm việc|quen|liên quan|quan hệ|người thân|anh em|chị em|họ hàng|là gì của|viết bài cho|sáng tác cho|cùng nhóm|thầy|học trò)(?!\\w)')
RE_NEGATION_SENTENCE = re.compile('(?i)(?<!\\w)(?:không|chưa từng|chưa hề|chẳng)(?!\\w)')

def complete_list(tl, block):
    if not block:
        return tl
    text_line = tl.splitlines()
    launch = []
    i = 0
    while i < len(text_line):
        if text_line[i].startswith('• '):
            j = i
            while j < len(text_line) and text_line[j].startswith('• '):
                j += 1
            launch.append([i, j])
            i = j
        else:
            i += 1
    more = []
    for lead, item in block:
        item_name = [DLG.strip_accents(DLG.canon(re.sub('\\s*\\(.*\\)$', '', m_))) for m_ in item]
        good, score_ = (None, 0)
        for k, (a_, b_) in enumerate(launch):
            dup = sum((1 for d in text_line[a_:b_] if any((t and t in DLG.strip_accents(DLG.canon(d)) for t in item_name))))
            if dup > score_:
                good, score_ = (k, dup)
        if good is not None and score_ >= 1:
            a_, b_ = launch[good]
            if b_ - a_ < 0.9 * len(item):
                text_line[a_:b_] = ['• ' + m_ for m_ in item] + [''] * 0
                skew = len(item) - (b_ - a_)
                launch[good] = [a_, a_ + len(item)]
                for c_ in launch[good + 1:]:
                    c_[0] += skew
                    c_[1] += skew
        else:
            more += [lead] + ['• ' + m_ for m_ in item]
    return '\n'.join(text_line + more).strip()
RE_REL_SENTENCE = re.compile('(?i)(?<!\\w)(?:hợp tác|song ca|hợp ca|hát cùng|hát chung|biểu diễn cùng|góp giọng|viết bài cho|sáng tác cho|học trò|là thầy|huấn luyện viên của|thành viên|có liên quan|người thân)(?!\\w)')
RE_INDIRECT = re.compile('(?i)gián tiếp|→|thông qua|nối qua|liên hệ qua|những nghệ sĩ khác')
RE_ATTACH_USE = re.compile('(?im)^(\\W*)(?:chưa đúng|không đúng|đúng là|đúng vậy|đúng rồi|bạn nói đúng|bạn nói chưa đúng)\\s*[,.:!]?\\s*')
RE_LABEL_POEM = re.compile('(?i)[,;]?\\s*\\(?hình thức (?:hợp ca|song ca|featuring)(?:\\s*\\(tiết mục nhiều người\\))?\\)?|\\s*\\(tiết mục nhiều người\\)')
_EDGE_PAIR = {}
VERB_EDGE = [('song ca', {'SONG_CA'}), ('hợp ca|hát chung|hát cùng', {'HOP_CA', 'SONG_CA'}), ('góp giọng|featuring', {'SONG_CA'}), ('biểu diễn cùng', {'BIEU_DIEN', 'SONG_CA', 'HOP_CA'}), ('có liên quan|nhắc cùng', {'HOP_TAC'}), ('hợp tác', {'SONG_CA', 'HOP_CA', 'BIEU_DIEN', 'SAN_XUAT', 'SANG_TAC'}), ('viết bài cho|sáng tác cho', {'SANG_TAC'}), ('học trò|là thầy|huấn luyện viên', {'THAY_TRO'}), ('thành viên', {'THANH_VIEN'}), ('người thân', {'NGUOI_THAN'})]

def sentence_type(c):
    vt = [(m.start(), l) for p_, l in VERB_EDGE for m in [re.search(f'(?i)(?<!\\w)(?:{p_})(?!\\w)', c)] if m]
    return min(vt)[1] if vt else None

def has_edge(a, b, typ=None):
    k = frozenset((a, b))
    if k not in _EDGE_PAIR:
        _EDGE_PAIR[k] = {r['t'] for r in D['q']('MATCH (x:Entity {node_id:$a})-[e]-(y:Entity {node_id:$b}) RETURN DISTINCT type(e) AS t', a=a, b=b) or []}
        if len(_EDGE_PAIR) > 20000:
            _EDGE_PAIR.clear()
    return bool(_EDGE_PAIR[k] & typ) if typ else bool(_EDGE_PAIR[k])

def _people_in(c):
    out = []
    for m_ in NR.spans(c):
        uv_ = DLG.candidates(m_)
        if uv_ and uv_[0][1] >= 1.0 and (D['node'].get(uv_[0][0], {}).get('type') in ('NGUOI', 'NHOM_NHAC')) and (not (len(uv_) > 1 and uv_[1][1] >= 1.0)):
            out.append(uv_[0][0])
    return list(dict.fromkeys(out))

def _item_candidates(c):
    name_ = re.sub('^\\W*•\\s*', '', c).split('(')[0].strip(' .,;')
    try:
        return [i for i, sc in DLG.candidates(name_) if sc >= 1.0 and D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')] if name_ else []
    except Exception:
        return []
NUM_TEXT = {'một': 1, 'hai': 2, 'ba': 3, 'bốn': 4, 'tư': 4, 'năm': 5, 'sáu': 6, 'bảy': 7, 'tám': 8, 'chín': 9, 'mười': 10}
FLOW_WORD = 'bài hát|bài|ca khúc|album|người|giải|nhóm|thành viên|học trò|lần|mục|nghệ sĩ|ca sĩ|nhạc sĩ|công ty|đĩa|mùa|tác phẩm|cuộc thi|dòng nhạc|người con|con|hãng|đề cử|tiết mục|chương trình'
RE_NUM_TEXT = re.compile(f'(?i)(?<!\\w)({'|'.join(NUM_TEXT)})\\s+(?=(?:{FLOW_WORD})(?!\\w))')
RE_NUM = re.compile('(?<![\\w\\-.])\\d+(?![\\w\\-])')
RE_NEGATION_KS = re.compile('(?i)(?<!\\w)(?:không|chưa|chẳng)(?!\\s+chỉ)(?!\\w)')
HK_COUNT = {'ok': 0, 'viet_lai': 0, 'cau_mau': 0, 'cat': 0}

def digitize(t):
    return RE_NUM_TEXT.sub(lambda m: str(NUM_TEXT[m.group(1).lower()]) + ' ', t or '')

def _ids_for_name(m):
    return NR.ids_for_name(m)

def _sentence_entities(c, wl):
    out = []
    for m_ in NR.spans(c):
        ids_ = _ids_for_name(m_)
        if ids_:
            out.append((m_, next((i for i in ids_ if i in wl), ids_[0]), ids_))
    return out

def violations(tl, wl, num_ok, fact='', primary=None):
    condition = DLG.strip_accents(DLG.canon(fact))
    err, lead = ([], None)
    for d in digitize(tl).splitlines():
        s_ = d.strip()
        if not s_:
            continue
        if s_.lstrip('• ').strip() != s_ and lead:
            why = []
            for m_, x, ids_ in _sentence_entities(s_, wl):
                if not any((i in wl for i in ids_)) and DLG.strip_accents(DLG.canon(m_)) not in condition:
                    why.append(f'tên «{m_}» không có trong dữ kiện')
                elif D['node'].get(x, {}).get('type') in ('NGUOI', 'NHOM_NHAC') and x != lead and (not any((has_edge(lead, i) for i in ids_))):
                    why.append(f'{name_of(lead)} và {m_} không có quan hệ nào trong đồ thị')
            why += [f'số {n} không có trong dữ kiện' for n in RE_NUM.findall(s_) if n not in num_ok]
            if why:
                err.append((s_, why))
            continue
        lead = None
        for c in split_sentences(s_):
            why = []
            tt = _sentence_entities(c, wl)
            for m_, x, ids_ in tt:
                if not any((i in wl for i in ids_)) and DLG.strip_accents(DLG.canon(m_)) not in condition:
                    why.append(f'tên «{m_}» không có trong dữ kiện')
            item_count = None
            if ':' in c:
                item_count = len([x for x in re.split(',|\\s+và\\s+', c.split(':', 1)[1]) if x.strip(' .')])
            why += [f'số {n} không có trong dữ kiện' for n in RE_NUM.findall(c) if n not in num_ok and (not (item_count and n == str(item_count)))]
            person = [(m_, x, ids_) for m_, x, ids_ in tt if D['node'].get(x, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
            m_qh = RE_REL_SENTENCE.search(c)
            prev_rel = [x for m_, x, ids_ in person if m_qh and 0 <= c.find(m_) < m_qh.start()]
            neo = prev_rel[0] if prev_rel else primary
            other = [(m_, ids_) for m_, x, ids_ in person if x != neo and neo not in ids_]
            if neo and RE_REL_SENTENCE.search(c) and (not RE_INDIRECT.search(c)):
                if c.rstrip().endswith(':') and (not other):
                    lead = neo
                for m_, ids_ in other:
                    has_ = any((has_edge(neo, i) for i in ids_))
                    if RE_NEGATION_KS.search(c) and has_:
                        why.append(f'mâu thuẫn: nói {name_of(neo)} và {m_} không có quan hệ nhưng đồ thị có')
                    elif not RE_NEGATION_KS.search(c) and (not has_):
                        why.append(f'{name_of(neo)} và {m_} không có quan hệ nào trong đồ thị')
            if why:
                err.append((c, why))
    return err

def _log_postcheck(cid, q, vp, action):
    HK_COUNT[action] = HK_COUNT.get(action, 0) + 1
    try:
        with open(Path(__file__).resolve().parent.parent.parent / 'logs' / 'hau_kiem.jsonl', 'a') as f:
            f.write(json.dumps({'cid': cid, 'q': q, 'hanh_dong': action, 'vi_pham': vp}, ensure_ascii=False) + '\n')
    except Exception:
        pass

def check_and_fix(r, q, cid, wl, num_ok, fact, primary, tmpl):
    tl = r.get('tra_loi') or ''
    vp = violations(tl, wl, num_ok, fact, primary)
    if not vp:
        _log_postcheck(cid, q, [], 'ok')
        return r
    msgs = WRITE_MSGS.get(cid)
    if not msgs or r.get('_mau'):
        _log_postcheck(cid, q, vp, 'ok')
        return r
    fix = '; '.join((f'«{c[:80]}»: {', '.join(l)}' for c, l in vp))
    out2 = D['goi_llm'](msgs + [{'role': 'assistant', 'content': tl}, {'role': 'user', 'content': f'Câu trả lời có chỗ SAI so với dữ kiện: {fix}. Viết lại theo đúng dữ kiện, giữ các ý đúng, trả lời đủ mọi ý; điều gì không có thì nói mình chưa biết. Chỉ viết câu trả lời mới, không nhắc tới việc sửa.'}], 900) or ''
    out2 = FS.finalize(sanitize(out2)) if out2.strip() else ''
    vp2 = violations(out2, wl, num_ok, fact, primary) if out2 else [('', ['rỗng'])]
    if not vp2:
        _log_postcheck(cid, q, vp, 'viet_lai')
        return {**r, 'tra_loi': out2}
    if tmpl and (not violations(tmpl, wl, num_ok, fact, primary)):
        _log_postcheck(cid, q, vp + vp2, 'cau_mau')
        return {**r, 'tra_loi': tmpl}
    child = drop_sentences(tl, {c for c, _ in vp})
    _log_postcheck(cid, q, vp, 'cat')
    return {**r, 'tra_loi': child if len(child.strip()) >= 20 else tmpl or tl}

def post_check(tl, q, ids, cid=None):
    from app.retrieval import profile as PROF
    primary = next((i for i in ids if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')), None)
    text_line, cat, lead = ([], [], None)
    for d in tl.splitlines():
        s_ = d.strip()
        if not s_:
            text_line.append(d)
            continue
        if s_.startswith('•'):
            if lead:
                uv_ = _item_candidates(s_)
                if uv_ and (not any((has_edge(lead[0], x, lead[1]) for x in uv_))) and (os.environ.get('HK_CU') == '1'):
                    cat.append(s_)
                    continue
            text_line.append(d)
            continue
        lead = None
        retain = []
        for c in split_sentences(s_):
            if not RE_REL_SENTENCE.search(c) or RE_NEGATION_SENTENCE.search(c) or RE_INDIRECT.search(c):
                retain.append(c)
                continue
            name_ = _people_in(c)
            chars = name_[0] if name_ and c.lstrip().startswith(DLG.orig(D['node'][name_[0]]['name'])[:3]) else primary if re.match('(?i)\\W*(?:anh|chị|ông|bà|cô|em|nhóm|họ)\\b', c) else name_[0] if name_ else None
            other = [t for t in name_ if t != chars]
            type_ = sentence_type(c)
            if chars and other and (not all((has_edge(chars, t, type_) for t in other))) and (os.environ.get('HK_CU') == '1'):
                cat.append(c)
                continue
            if chars and c.rstrip().endswith(':') and (not other):
                lead = (chars, type_)
            retain.append(c)
        if retain:
            text_line.append(' '.join(retain))
    out = '\n'.join(text_line).strip()
    if RE_ATTACH_USE.search(out):
        try:
            ms_ = NR.spans(q)
        except Exception:
            ms_ = []
        try:
            pb, _ = PROF.rebut(q, ids, ms_)
        except Exception:
            pb = []
        if not pb:
            out = RE_ATTACH_USE.sub(lambda m: m.group(1), out)
            out = '\n'.join((l[:1].upper() + l[1:] if l else l for l in out.splitlines()))
    out = RE_LABEL_POEM.sub('', out)
    if cid and cat:
        _trace(cid, hau_kiem_cat=cat)
    return out or tl

def pair_negation(r, q, cid):
    if os.environ.get('CAP_DUT_KHOAT', '0') != '1':
        return r
    pair = VET.get(cid, {}).get('cap_khong') or []
    done = {frozenset(c) for c in VET.get(cid, {}).get('tang1_cap') or []}
    tl = r.get('tra_loi') or ''
    if not pair or not tl or (not RE_ASK_RELATION.search(q)) or (r.get('cong_cu') == 'lam_ro') or (r.get('via') == 'mau_cap'):
        return r
    more = [f'Mình chưa thấy ghi nhận {name_of(a)} và {name_of(b)} có quan hệ trực tiếp nào.' for a, b in pair[:6] if frozenset((a, b)) not in done]
    if more:
        r = {**r, 'tra_loi': (tl.rstrip() + '\n\n' + ' '.join(more)).strip()}
    return r

def answer(q, cid, use_llm=True):
    from app.nlu import text_normalizer as NORM
    from app.core import dialogue_state as DSTATE
    t_turn = time.time()
    DLG.HOUR.set({})
    DLG.LLM_LOG.set([])
    DLG.STEP_LLM.set('khac')
    T_TURN.set(t_turn)
    PATH_TURN.set([])
    EVIDENCE.set({'canh': [], 'duong': [], 'diem': [], 'neo': [], 'hoi': []})
    JOIN_ADD.set([])
    DLG.T_ON_HEAD.set(t_turn)
    q = re.sub('([^\\W\\d_])\\1{2,}', '\\1', q)
    Q_RAW.set(q)
    FRAME_TYPES.set(())
    from app.nlu import rule_trace as RT
    RT.start()
    try:
        with DLG.timed('chuan_hoa'):
            q = NORM.normalize(q)[0]
    except Exception:
        pass
    try:
        r = None
        if DOM.INTL:
            # câu nhiều bước lồng («chồng của X đã lập hãng nào», «ai sản xuất cho nhóm mà X từng ở»): giải bước giữa trên đồ thị rồi
            # hỏi bước ngoài theo từng nút (app/core/nested_chain.py, cờ CHUOI_BUOC); câu không thuộc lớp này trả None → luồng thường
            from app.core import nested_chain as NC
            r = NC.run(q, cid, use_llm)
        if r is None:
            r = _one_turn(q, cid, use_llm)
        if isinstance(r, dict) and r.get('tra_loi'):
            r['tra_loi'] = indent_items(re.sub('\\*\\*', '', r['tra_loi']))
        if isinstance(r, dict):
            r.setdefault('vet', {})
            r['vet']['luat'] = RT.hits()
            xd_ = RT.slot_conflicts()
            if xd_:
                r['vet']['luat_xung_dot'] = xd_
                RT.save_conflict(Q_RAW.get(), ((r['vet'].get('nlu') or {}).get('sub')), xd_)
        return r
    finally:
        DLG.NC_OFF.set(False)
        if cid in DLG.STATE:
            DSTATE.trim_state(DLG.STATE[cid])
NLU_SAN = {}
RELATED = 'HOP_TAC'
RE_PUSHBACK_TD = re.compile('(?i)(?<!\\w)(?:sai|không đúng|ko đúng|k đúng|nhầm|check (?:kỹ |kĩ )?lại|kiểm tra (?:kỹ |kĩ )?lại|xem (?:kỹ |kĩ )?lại|coi (?:kỹ |kĩ )?lại|(?:có |bạn )?chắc (?:không|chưa|chứ|ko|k)|thật (?:không|ko|à|chứ)|có thật (?:là )?vậy|đúng (?:không|ko) (?:đấy|đó|vậy))(?!\\w)')
RE_ITEM_HAS = re.compile('(?i)^\\W*(?:có mà|có chứ|có nhé|có|đúng|chắc chắn(?: là)?(?: có)?)(?!\\w)')
RE_ITEM_NO = re.compile('(?i)^\\W*(?:không|sai|làm gì có|đâu có)(?!\\w)')
RE_SAME_POLARITY = re.compile('(?i)^\\W*(?:không à|không hả|vậy à|thế à|có à|có hả)\\W*$')

def is_pushback(q, st):
    if not st.get('nlu_truoc'):
        return False
    if RE_PUSHBACK_TD.search(q):
        return True
    polarity = st.get('cuc_truoc')
    if polarity is None or len(q.split()) > 8 or RE_SAME_POLARITY.match(q):
        return False
    return bool(RE_ITEM_HAS.match(q)) if polarity is False else bool(RE_ITEM_NO.match(q))

def pushback_template(sub, rs, st):
    if not sub or len(sub) != len(rs) or (not all((has_tier1_answer(x, r_) or is_pair(x) for x, r_ in zip(sub, rs)))):
        return None
    keyname = json.dumps([(x['subject'], x['object'], x['relation'], x['type']) for x in sub])
    tally = st.setdefault('phan_doi_dem', {})
    tally[keyname] = tally.get(keyname, 0) + 1
    out = []
    for x, r_ in zip(sub, rs):
        tt_ = (r_.get('dap_an') or {}).get('trang_thai') or r_.get('trang_thai')
        if tt_ == 'CHUA_GHI_NHAN':
            X, Y, phrase = (name_of(x['subject']), name_of(x['object']), relation_phrase(x['relation'] if x['type'] == 'yes_no' else None))
            if tally[keyname] >= 2:
                out.append(f'Mình vẫn chưa có thông tin về việc {X} {phrase} {Y}. Nếu bạn nhớ tên bài cụ thể thì nói mình kiểm theo bài, hoặc bạn hỏi mình điều khác cũng được nhé.')
            else:
                out.append(f'Mình đã kiểm lại nhưng vẫn chưa thấy ghi nhận {X} {phrase} {Y}. Bạn nhớ tên bài nào không? Mình kiểm theo tên bài nhé.')
        else:
            tl = recheck_text(x, r_)
            out.append(('Mình đã kiểm lại: ' if tally[keyname] < 2 else 'Mình kiểm lại lần nữa vẫn thấy như vậy: ') + tl[0].upper() + tl[1:])
    return '\n\n'.join(dict.fromkeys(out))

def recheck_text(x, r_):
    from app.nlu import question_frame as QF
    tl = re.sub('\\*\\*', '', (r_ or {}).get('tra_loi') or '').strip()
    if x.get('relation') in DLG.TT_YN or x.get('relation') in QF.FIELD_PROFILE or not (x.get('subject') and x.get('object')):
        tl2 = re.sub('(?i)^\\W*(?:có|không)\\s*[.,]\\s*', '', tl).strip()
        tl = tl2 or tl
    return tl or 'thông tin vẫn như mình vừa nói.'


def polarity_of(sub, rs):
    v = [((r_ or {}).get('dap_an') or {}).get('co') for x, r_ in zip(sub, rs) if x['type'] in ('yes_no', 'quan_he')]
    v = [c for c in v if isinstance(c, bool)]
    if not v or len(v) != len([x for x in sub if x['type'] in ('yes_no', 'quan_he')]):
        return None
    return all(v) if all(v) or not any(v) else None
HAS, NO_REVERSE, NOT_YET = ('CO', 'KHONG_CO_BANG_CHUNG_NGUOC', 'CHUA_GHI_NHAN')
ASK_PHRASE = {'hat_cung': 'từng song ca hay hát chung với', 'gia_dinh': 'là người thân của', 'dong_nghiep': 'từng làm việc cùng', None: 'có quan hệ trực tiếp nào với'}

def relation_phrase(rel):
    if rel in ASK_PHRASE:
        return ASK_PHRASE[rel]
    from app.nlu.relation_meaning import VERB
    for t, h in (DLG.MEANING.get(rel) or ('', []))[1]:
        if (t, h) in VERB:
            return VERB[t, h]
    return 'có quan hệ với'

def _birth_year(i):
    from app.retrieval import profile as PROF
    return PROF.year_of(((D.get('TT') or {}).get(i) or {}).get('ngay_sinh'))

def kin_role(x, y, p):
    from app.retrieval import profile as PROF
    qh = (p or {}).get('quan_he')
    if qh in KIN_PARENT and (p or {}).get('cha_me'):
        # role of x relative to y: cha_me holds the parent's node_id, so the side matters ("con" must not match the parent)
        if x != p['cha_me']:
            return 'con'
        # data convention (checked 16/12): cha_con = father, me_con = mother
        return 'mẹ' if qh == 'me_con' or PROF.gender(x) == 'nu' else 'cha'
    if qh == 'vo_chong':
        g = PROF.gender(x)
        return 'chồng' if g == 'nam' else 'vợ' if g == 'nu' else 'vợ / chồng'
    if qh != 'anh_chi_em':
        return ((REL_RELATIVE.get(qh) or 'người thân') if DOM.INTL else REL_RELATIVE.get(qh)) if qh and qh != 'khac' else 'người thân'
    nx, ny, g = (_birth_year(x), _birth_year(y), PROF.gender(x))
    if nx and ny and (nx != ny) and (g in ('nam', 'nu')):
        return ('anh trai' if g == 'nam' else 'chị gái') if nx < ny else 'em trai' if g == 'nam' else 'em gái'
    if nx and ny and nx != ny:
        return 'anh / chị' if nx < ny else 'em'
    return 'anh chị em ruột / cùng nhà'

def edge_sentence(a, r, b, plain=False):
    x, y = (a, b) if r['ra'] else (b, a)
    if r['t'] == 'NGUOI_THAN':
        return (name_of(x), f'là {kin_role(x, y, r['p'])} của {name_of(y)}')
    ct = '' if plain else TIERS.edge_details(r['t'], r['p'] or {})
    return (name_of(x), f'{LABEL.get(r['t'], r['t'].lower())} {name_of(y)}' + (f' ({FS.clip(ct, 140)})' if ct else ''))

def _singing_subtype(r):
    hf = str((r['p'] or {}).get('hinh_thuc') or '')
    if r['t'] == 'HOP_CA' or hf == 'hop_ca':
        return 'hợp ca'
    return 'featuring' if hf == 'featuring' else 'song ca'

def _outcome(tl, tt_):
    return {'tra_loi': tl, 'trang_thai': tt_, 'dap_an': {'co': tt_ == HAS, 'trang_thai': tt_, 'ids': []}}

def _unpron(sentence):
    from app.nlu import question_frame as QF
    return QF.RE_REFERENCE.sub(' ', sentence or '')


def compare_subtype(a, b, rs, rel, sentence, relation_sub=None):
    X, Y = (name_of(a), name_of(b))
    asked = GQ.subtype_ask(_unpron(sentence), X, Y, relation_sub)
    kin = [r for r in rs if r['t'] == 'NGUOI_THAN']
    if kin and (asked['than'] or (relation_sub and rel == 'gia_dinh')):
        concat = (asked['tu'] or ' '.join(asked['than'])).replace('_', ' ')
        p_ = kin[0]['p'] or {}
        x_, y_ = (a, b) if kin[0]['ra'] or not (p_.get('directed') in (True, 'True')) else (a, b)
        that = kin_role(x_, y_, p_)
        if p_.get('quan_he') in (None, 'khac'):
            return _outcome(f'{X} và {Y} là người thân, nhưng mình chưa thấy ghi rõ {X} có phải {concat} của {Y} không.', NOT_YET)
        # từ đồng nghĩa xưng hô (bố / ba = cha, má = mẹ) quy về một dạng trước khi so
        syn_ = (lambda ws: {KIN_SYNONYM.get(w, w) for w in ws}) if DOM.INTL else (lambda ws: ws)   # nhạc Việt: so như cũ
        t_ask, t_that = syn_(set(DLG.strip_accents(concat.lower()).split()) - {'ruot'}), syn_(set(DLG.strip_accents(that.lower()).split()))
        # "anh chị em" / "vợ chồng" asked generically matches the gendered role (anh / chị / em, chồng / vợ)
        generic_ = {'anh_chi_em': {'anh', 'chi', 'em'}, 'vo_chong': {'vo', 'chong'}}.get(p_.get('quan_he'))
        sibling_generic = bool(generic_) and len(t_ask) >= 2 and t_ask <= generic_
        if t_ask and (t_ask <= t_that or sibling_generic):
            return _outcome(f'Đúng, {X} là {that} của {Y}.', HAS)
        return _outcome(f'Không, {X} không phải {concat} mà là {that} của {Y}.', NO_REVERSE)
    sing = [r for r in rs if r['t'] in ('SONG_CA', 'HOP_CA')]
    if asked['hat'] and sing:
        has_ = [r for r in sing if GQ.subtype_edge(r['t'], r['p']) == asked['hat']]
        if has_:
            c, v = edge_sentence(a, has_[0], b)
            return _outcome(f'Có, {c} {v}.', HAS)
        c, v = edge_sentence(a, sing[0], b)
        return _outcome(f'Không, {X} và {Y} không {asked["tu"]} mà {_singing_subtype(sing[0])} với nhau' + (f' ({v.split('(', 1)[1]}' if '(' in v else '') + '.', NO_REVERSE)
    return None
PATH_TURN = contextvars.ContextVar('DUONG_LUOT', default=None)
REL_PATH = ['SANG_TAC', 'SONG_CA', 'HOP_CA']
# Đồ thị quốc tế: đường gián tiếp đi qua MỌI loại cạnh của các khoá danh mục đang hiện (relation_catalog, đã bỏ khoá ẩn) và thực có trên
# đồ thị — không chỉ SANG_TAC. Xét theo tầng nút trung gian: tầng 0 chỉ qua người / nhóm (quan hệ người–người, tới 3 bước); hết đường mới
# cho qua hãng đĩa (tầng 1) rồi dòng nhạc (tầng 2), tối đa 2 bước (nút chung rất rộng, đường dài qua đó vô nghĩa).
PATH_TIERS_INTL = ((('NGUOI', 'NHOM_NHAC'), 3), (('NGUOI', 'NHOM_NHAC', 'CONG_TY'), 2), (('NGUOI', 'NHOM_NHAC', 'CONG_TY', 'DONG_NHAC'), 2))
PATH_LABEL_INTL = {'TRUC_THUOC': 'ký hợp đồng với'}


def path_rels():
    """Loại cạnh dùng cho đường gián tiếp. VN: REL_PATH như cũ. Quốc tế: hợp loai_canh của các khoá danh mục không ẩn, giao với loại cạnh
    thực có trên đồ thị đang nạp (D['edge_src_types']); tính lúc gọi vì khoá ẩn chỉ biết sau khi nạp đồ thị."""
    if not DOM.INTL:
        return REL_PATH
    from app.nlu import relation_catalog as RC_
    have = set(D.get('edge_src_types') or ())
    rels = {t for e in RC_.DANH_MUC if e['khoa'] not in RC_.KHOA_AN for t in e['loai_canh']}
    return sorted(rels & have if have else rels)


def path_label(rel):
    return (PATH_LABEL_INTL.get(rel) if DOM.INTL else None) or LABEL.get(rel, rel.lower())


def _indirect_paths_intl(a, b, k=2, tiers=PATH_TIERS_INTL):
    """Đường gián tiếp quốc tế: theo tầng (PATH_TIERS_INTL), dừng ở tầng đầu có đường. Xếp: ít bước trước, rồi nút trung gian càng ít nối
    càng cụ thể (1/log(2+bậc), như graph_query.feature) — một hãng lớn nối hàng trăm nghệ sĩ là liên hệ yếu."""
    rels = path_rels()
    for mids, max_ in tiers:
        try:
            rows = D['q'](f"MATCH (x:Entity {{node_id:$a}}), (y:Entity {{node_id:$b}}) MATCH p = allShortestPaths((x)-[*..{max_}]-(y)) WHERE all(r IN relationships(p) WHERE type(r) IN $rels) AND all(n IN nodes(p)[1..-1] WHERE n.type IN $mids) RETURN [n IN nodes(p) | {{id: n.node_id, name: n.name, type: n.type}}] AS nodes, [r IN relationships(p) | {{rel: type(r), s: startNode(r).node_id, t: endNode(r).node_id, bai: coalesce(r.bai, '')}}] AS rels LIMIT 60", a=a, b=b, rels=rels, mids=list(mids)) or []
        except Exception as ex_:
            print('duong gian tiep loi:', a, b, mids, str(ex_)[:200], flush=True)
            rows = []
        rows = [r for r in rows if len(r['nodes']) >= 3]
        if not rows:
            continue
        d_ = GQ.deg({n['id'] for r in rows for n in r['nodes'][1:-1]})
        out, done = ([], set())
        for r in sorted(rows, key=lambda r: (len(r['rels']), -sum(GQ.feature(d_.get(n['id'])) for n in r['nodes'][1:-1]) / max(1, len(r['nodes']) - 2))):
            keyname = tuple((n['id'] for n in r['nodes'][1:-1]))
            if keyname in done:
                continue
            done.add(keyname)
            for x in r['rels']:
                x['nhan'] = path_label(x['rel'])
            r['buoc'] = len(r['rels'])
            out.append(r)
            if k and len(out) >= k:
                break
        return out
    return []


def indirect_paths(a, b, k=2, max_=2):
    if DOM.INTL:
        return _indirect_paths_intl(a, b, k)
    try:
        rows = D['q'](f"MATCH (x:Entity {{node_id:$a}}), (y:Entity {{node_id:$b}}) MATCH p = allShortestPaths((x)-[*..{max_}]-(y)) WHERE all(r IN relationships(p) WHERE type(r) IN $rels) AND none(n IN nodes(p)[1..-1] WHERE n.type IN ['DONG_NHAC', 'CUOC_THI']) RETURN [n IN nodes(p) | {{id: n.node_id, name: n.name, type: n.type}}] AS nodes, [r IN relationships(p) | {{rel: type(r), s: startNode(r).node_id, t: endNode(r).node_id, bai: coalesce(r.bai, '')}}] AS rels LIMIT 60", a=a, b=b, rels=REL_PATH) or []
    except Exception:
        return []
    out, done = ([], set())

    def _priority(r):
        ts = [x['rel'] for x in r['rels']]
        typ = 0 if all((t in ('SONG_CA', 'HOP_CA') for t in ts)) else 1 if all((t == 'SANG_TAC' for t in ts)) else 2
        return (typ, -sum((D['node'].get(n['id'], {}).get('pr', 0) for n in r['nodes'][1:-1])))
    for r in sorted(rows, key=_priority):
        keyname = tuple((n['id'] for n in r['nodes'][1:-1]))
        if keyname in done:
            continue
        done.add(keyname)
        for x in r['rels']:
            x['nhan'] = LABEL.get(x['rel'], x['rel'].lower())
        r['buoc'] = len(r['rels'])
        out.append(r)
        if k and len(out) >= k:
            break
    return out

def path_sentence(p):
    ns, rs = (p['nodes'], p['rels'])
    name_ = lambda i: name_of(i) if i in D['node'] else next((DLG.orig(n['name']) for n in ns if n['id'] == i), i)
    song_ = lambda x: f' (bài «{DLG.orig(x['bai'])}»)' if x.get('bai') else ''
    if DOM.INTL:   # tác phẩm trên cạnh quốc tế là danh sách «a; b» có thể lặp: bỏ mục trùng (giữ khuôn «bài «…»» để bước làm gọn câu nhận ra)
        song_ = lambda x: f' (bài «{"; ".join(dict.fromkeys(w.strip() for w in DLG.orig(x["bai"]).split(";") if w.strip()))}»)' if x.get('bai') else ''
    if len(rs) == 2 and rs[0]['rel'] == rs[1]['rel']:
        m = ns[1]['id']
        a, b = (ns[0]['id'], ns[2]['id'])
        if rs[0]['s'] == m and rs[1]['s'] == m:
            return f'{name_(m)} {rs[0]['nhan']} cả {name_(a)}{song_(rs[0])} và {name_(b)}{song_(rs[1])}'
        if rs[0]['t'] == m and rs[1]['t'] == m and (rs[0]['rel'] in LABEL):
            return f'cả {name_(a)} và {name_(b)} đều {rs[0]['nhan']} {name_(m)}'
    return ', '.join((f'{name_(x['s'])} {x['nhan']} {name_(x['t'])}{song_(x)}' for x in rs))

def path_lines(ps):
    out = []
    for p in ps:
        if len(p.get('nodes') or []) < 3:
            continue
        between = [name_of(n['id']) if n['id'] in D['node'] else DLG.orig(n['name']) for n in p['nodes'][1:-1]]
        through = ' và '.join(between)
        c = path_sentence(p)
        out.append(f'• Qua {through}: {c[0].upper() + c[1:]}.')
    return out

def record_paths(ps):
    d = PATH_TURN.get()
    if d is not None:
        d += [p for p in ps if p not in d]
EVIDENCE = contextvars.ContextVar('BANG_CHUNG', default=None)
JOIN_ADD = contextvars.ContextVar('NOI_THEM', default=None)

def record_evidence(arc=(), pathway=(), score_=(), neo=(), asked=(), is_set=False):
    b = EVIDENCE.get()
    if b is None:
        return
    if is_set:
        b['tap'] = True
    for k in ('diem', 'neo', 'hoi'):
        b.setdefault(k, [])
    for e in arc:
        e = {'s': e['s'], 't': e['t'], 'rel': e['rel']}
        if e['s'] and e['t'] and e not in b['canh']:
            b['canh'].append(e)
    for e in score_:
        e = {'s': e['s'], 't': e['t'], 'rel': e['rel']}
        if e['s'] and e['t'] and e not in b['diem'] and e not in b['canh']:
            b['diem'].append(e)
    for i in neo:
        if i and i not in b['neo']:
            b['neo'].append(i)
    for t in asked:
        if t not in b['hoi']:
            b['hoi'].append(t)
    for p in pathway:
        if p not in b['duong']:
            b['duong'].append(p)
    record_paths(list(pathway))

def record_details(entries):
    b = EVIDENCE.get()
    if b is None:
        return
    have = b.setdefault('chi_tiet', [])
    for x in entries:
        old = next((y for y in have if (y['khoa'], y['a'], y['b']) == (x['khoa'], x['a'], x['b'])), None)
        if old:
            for k, v in (x.get('ct') or {}).items():
                old['ct'].setdefault(k, v)
        else:
            have.append(x)

def _as_r(e, a):
    return {'t': e['rel'], 'ra': e['s'] == a, 'p': e.get('p') or {}}

def point_sentence(a, b, d):
    from app.nlu.relation_meaning import VERB
    C = name_of(d['id']) if d['id'] in D['node'] else d['id']
    text_line = lambda e, x: VERB.get((e['rel'], '>' if e['s'] == x else '<')) or LABEL.get(e['rel'], e['rel'].lower())
    and_, vb = text_line(d['ea'][0], a), text_line(d['eb'][0], b)
    common_ = {}
    for k in ('vai_tro', 'mua', 'nam', 'hang_muc'):
        g = set().union(*[GQ._value(e['p'], k) for e in d['ea']]) & set().union(*[GQ._value(f['p'], k) for f in d['eb']])
        if g:
            common_[k] = sorted(g) if len(g) > 1 else next(iter(g))
    ct = TIERS.edge_details(d['ea'][0]['rel'], common_) if common_ else ''
    if and_ == vb:
        return f'cùng {and_} {C}' + (f' ({ct})' if ct else '')
    return f'{name_of(a)} {and_} {C}, còn {name_of(b)} {vb} {C}'

def points_off_paths(points, kq, n_paths=2):
    """intl: đường gián tiếp đi qua mọi loại cạnh nên nút trung gian của đường thường cũng là «điểm chung» cùng loại, cùng chiều
    (Qua Lizzo: Lizzo chịu ảnh hưởng từ cả A và B  ==  cùng truyền cảm hứng cho Lizzo) – bỏ điểm chung đã nằm trên n_paths đường đang nêu.
    points phải thẳng hàng với kq['diem'] (points = [point_sentence(.., d) for d in kq['diem']]); khác thì giữ nguyên."""
    if not DOM.INTL or len(points) != len(kq.get('diem') or []):
        return points
    shown_ = {n['id'] for p in (kq.get('duong') or [])[:n_paths] for n in (p.get('nodes') or [])[1:-1]}
    return [s_ for s_, d_ in zip(points, kq['diem']) if d_['id'] not in shown_]


def hidden_lines(kq, points):
    points = points_off_paths(points, kq)
    text_line = [l.lstrip('• ').rstrip('.') for l in FS.paths(kq['duong'][:2])] + points[:2]
    return ('\n\n' + FS.list_block('Ngoài ra, hai người còn có liên hệ khác', text_line)) if text_line else ''

KIN_FIELD_ROLE = {'con': 'con', 'cha_me': 'cha / mẹ', 'vo_chong': 'vợ / chồng'}
KIN_ASK_GROUP = [('vo_chong', r'vợ|chồng|kết hôn|cưới|hôn nhân'), ('cha_con', r'\bcon\b|cha|bố|mẹ|\bba\b|\bmá\b')]


def _name_forms(i):
    nd = D['node'].get(i) or {}
    fs = {DLG.orig(nd.get('name') or ''), *(nd.get('aliases') or [])}
    return [DLG.canon(f) for f in fs if f and len(DLG.canon(f)) >= 3]


def profile_kin(a, b):
    out = []
    for h, o in ((a, b), (b, a)):
        tt = (D.get('TT') or {}).get(h) or {}
        forms = _name_forms(o)
        for f in KIN_FIELD_ROLE:
            v = tt.get(f)
            if v and any(re.search(r'(?<!\w)' + re.escape(n) + r'(?!\w)', DLG.canon(str(v))) for n in forms):
                out.append((h, f, str(v), o))
    return out


def profile_kin_answer(a, b, sentence, relation_sub):
    found = profile_kin(a, b)
    if not found:
        return None
    from app.retrieval import profile as PROF
    h, f, v, o = found[0]
    g_ = PROF.gender(o)
    if DOM.INTL:
        # giới tính ghi kèm giá trị trong hồ sơ của h (intl/app_attributes.py: cột cha / me, _gioi_than) đứng trước giới tính của nút o
        kg = ((D.get('TT') or {}).get(h) or {}).get('_gioi_than') or {}
        forms = set(_name_forms(o))
        g_ = next((gv for lab_, gv in kg.items() if DLG.canon(lab_) in forms), None) or g_
    role_ = ({'vo_chong': {'nu': 'vợ', 'nam': 'chồng'}, 'cha_me': {'nu': 'mẹ', 'nam': 'cha'}, **({'con': {'nu': 'con gái', 'nam': 'con trai'}} if DOM.INTL else {})}
             .get(f, {}).get(g_) or KIN_FIELD_ROLE[f])
    fact = f'{name_of(o)} là {role_} của {name_of(h)}'
    src = f' (hồ sơ của {name_of(h)} ghi {DLG.NAME_FIELD.get(f, f)}: {v})'
    group = next((g for g, pat in KIN_ASK_GROUP if relation_sub and re.search(pat, DLG.canon(relation_sub))), None)
    found_group = 'vo_chong' if f == 'vo_chong' else 'cha_con'
    if group and group != found_group:
        return _outcome(f'Không, theo hồ sơ thì {fact}{src}.', NO_REVERSE)
    return _outcome(f'Có, theo hồ sơ thì {fact}{src}.', HAS)


def claim_of(sentence):
    from app.nlu import wh_words as WH_
    return {'phan_bac': 'phu_dinh', 'xac_nhan_so_sanh': 'so_sanh'}.get((WH_.wh_of(sentence or '') or {}).get('phep'))


SHARED_LIMIT = 3


def shared_works(a, b, limit=SHARED_LIMIT):
    from app.nlu.relation_meaning import VERB
    rows = D['q']("MATCH (x:Entity {node_id:$a})-[r1]-(w:Entity)-[r2]-(y:Entity {node_id:$b}) WHERE w.type IN ['BAI_HAT', 'ALBUM'] "
                  "AND coalesce(r1.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' AND coalesce(r2.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' "
                  "RETURN w.node_id AS w, w.name AS n, type(r1) AS t1, startNode(r1) = x AS d1, type(r2) AS t2, startNode(r2) = y AS d2, coalesce(w.pagerank, 0) AS pr "
                  "ORDER BY pr DESC LIMIT 20", a=a, b=b) or []
    out, seen = [], set()
    for r in rows:
        if r['w'] in seen:
            continue
        seen.add(r['w'])
        va = VERB.get((r['t1'], '>' if r['d1'] else '<'), r['t1'].lower())
        vb = VERB.get((r['t2'], '>' if r['d2'] else '<'), r['t2'].lower())
        out.append({'id': r['w'], 'dong': f'{DLG.orig(r["n"])} ({name_of(a)} {va}, {name_of(b)} {vb})',
                    'canh': [{'s': a, 't': r['w'], 'rel': r['t1']}, {'s': b, 't': r['w'], 'rel': r['t2']}]})
        if len(out) >= limit:
            break
    return out


DETAIL_OF_TYPE = {'BAI_HAT': 'bai', 'TIET_MUC': 'bai', 'ALBUM': 'album'}


def direct_works(a, b, rs, typ):
    """Tác phẩm loại typ ghi trong chi tiết các cạnh trực tiếp giữa a và b (khi không có nút tác phẩm chung): ['X (A hợp ca với B, 2016)']."""
    from app.nlu import relation_catalog as CAT
    from app.retrieval import chi_tiet as CT
    want = DETAIL_OF_TYPE.get(typ)
    if not want:
        return []
    ta, tb = (D['node'].get(i, {}).get('type') for i in (a, b))
    out, done, recs = [], set(), []
    for r in rs:
        key, _ = CAT.khoa_cua_canh(r['t'], ta, tb) if r['ra'] else CAT.khoa_cua_canh(r['t'], tb, ta)
        if not key or key in done:
            continue
        done.add(key)
        x = CT.cho_cap(key, a, b)
        d = (x.get('ct') or {}).get(want)
        if not (x['co_canh'] and d and d['gt']):
            continue
        recs.append(CT.ban_ghi(x))
        c, v = edge_sentence(a, r, b, plain=True)
        nam = ', '.join(((x['ct'].get('nam') or {}).get('gt') or [])[:2])
        if d.get('trich') and d['nguon'] == ['cau']:  # lấy từ bảng câu đồng nhắc: nêu thẳng chi tiết, không kèm nhãn nguồn
            out += list(d['gt'])
            continue
        out += [f'{w} ({c} {v}' + (f', {nam}' if nam else '') + ')' for w in d['gt']]
    record_details(recs)
    return list(dict.fromkeys(out))


def pair_details(a, b, rs):
    """Chi tiết của từng khoá quan hệ giữa a và b (theo khai báo chi_tiet): dòng chi tiết, hoặc câu 'nguồn chỉ ghi …' khi thiếu chi tiết chính."""
    from app.nlu import relation_catalog as CAT
    from app.retrieval import chi_tiet as CT
    ta, tb = (D['node'].get(i, {}).get('type') for i in (a, b))
    lines, done, recs = [], set(), []
    for r in rs:
        key, _ = CAT.khoa_cua_canh(r['t'], ta, tb) if r['ra'] else CAT.khoa_cua_canh(r['t'], tb, ta)
        if not key or key in done:
            continue
        done.add(key)
        x = CT.cho_cap(key, a, b)
        if not x['co_canh']:
            continue
        recs.append(CT.ban_ghi(x))
        c, v = edge_sentence(a, r, b, plain=True)
        main = CT.chinh(key)
        txt = CT.mo_ta(x['ct'], bo=('quan_he',))
        if main and main not in x['ct']:
            if DOM.INTL:   # không nói «nguồn chỉ ghi …, chưa ghi … cụ thể»: câu bằng chứng (đã dịch) được lồng sau câu nêu quan hệ
                if txt:
                    lines.append(f'{c} {v}: {txt}.')
                continue
            t_ = CT.cau_thieu(main, f'{c} {v}')
            lines.append(t_[:1].upper() + t_[1:] + (f', nhưng có ghi {txt}' if txt else '') + '.')
        elif txt:
            lines.append('\n' + FS.list_block(f'Chi tiết ({c} {v})', CT.mo_ta(x['ct'], bo=('quan_he',), tung_dong=True)) + '\n')
    record_details(recs)
    return lines


def pair_via_catalog(a, b, rel):
    """Yes/no about two entities for a catalog relation that does not link them directly:
    - multi-hop key (cung_nhom = person → group ← person): is there a path from a to b, and through what;
    - one-hop key whose target is another type (thanh_vien / cuoc_thi / cong_ty asked about two people): do they share a target.
    Returns None when the key does not apply (the direct-edge logic answers then); a "not found" answer states the asked reading."""
    from app.nlu import relation_catalog as CAT
    from app.retrieval import catalog_query as CQ
    base = CAT.base_key(rel) if rel else None
    e = CAT.CATALOG.get(base) if base else None
    ta, tb = D['node'].get(a, {}).get('type'), D['node'].get(b, {}).get('type')
    if not e or not ta or not tb:
        return None
    X, Y = name_of(a), name_of(b)
    verb = (CAT.WORDING.get(base) or ('liên quan tới',))[0]
    tt = [{'id': i, 'name': name_of(i)} for i in (a, b)]
    if all(len(p) >= 2 for p in e['duong']) and ta in e['nguon'] and tb in e['dich']:
        hit = [it for it in CQ.fetch(base, a, 'dich', [tb]) if it['id'] == b]
        if not hit:
            return {'tra_loi': f'Chưa. Mình chưa thấy ghi nhận {X} {verb} {Y}.', 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': 'CHUA_GHI_NHAN',
                    'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}, 'thuc_the': tt}
        mids = list(dict.fromkeys(DLG.orig(nm) for v in hit[0]['via'] for _, nm in v.get('mid') or []))
        record_evidence(arc=[{'s': ed['s'], 't': ed['t'], 'rel': ed['rel']} for v in hit[0]['via'] for ed in v['edges'] if ed.get('s')], neo=[a, b])
        tl = f'Có, {X} {verb} {Y}' + (f' ({", ".join(mids[:4])})' if mids else '') + '.'
        return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': 'CO', 'dap_an': {'co': True, 'trang_thai': 'CO', 'ids': [b]}, 'thuc_the': tt}
    if ta == tb and ta in e['nguon'] and ta not in e['dich']:
        kq = CQ.common(base, a, b, 'dich')
        if not kq['chung']:
            from app.core import catalog_answers as CA
            noun = CA._noun(e['dich'])
            return {'tra_loi': f'Chưa. Mình chưa thấy ghi nhận {X} và {Y} cùng {verb} {noun} nào.', 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': 'CHUA_GHI_NHAN',
                    'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}, 'thuc_the': tt}
        names = ', '.join((name_of(it['id']) if it['id'] in D['node'] else DLG.orig(it['name'])) for it in kq['chung'][:6])
        record_evidence(arc=[{'s': ed['s'], 't': ed['t'], 'rel': ed['rel']} for it in kq['chung'][:6] for v in it['via'] for ed in v['edges'] if ed.get('s')], neo=[a, b])
        return {'tra_loi': f'Có, {X} và {Y} cùng {verb} {names}.', 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': 'CO',
                'dap_an': {'co': True, 'trang_thai': 'CO', 'ids': [it['id'] for it in kq['chung']]}, 'thuc_the': tt}
    return None


def pair_tier1(a, b, rel, sentence, style, relation_sub=None, src=None):
    if style == 'yes_no' and not relation_sub:
        r_ = pair_via_catalog(a, b, rel)
        if r_:
            return r_
    ask_common = style in ('quan_he', 'compare') or not rel
    person2 = all(D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC') for i in (a, b))
    kq = GQ.graph_query([(a, 'chu_the'), (b, 'doi_tuong')], None if ask_common else rel, op=style, find_common=False,
                     indirect=person2, num_score=(5 if style == 'compare' else 2) if person2 else 0,
                     always_hide=person2, multi_hop=person2)
    X, Y, phrase = (name_of(a), name_of(b), relation_phrase(rel if style == 'yes_no' else None))
    if person2 and rel in DLG.MEANING and all(t_ in ('TRINH_BAY', 'BIEU_DIEN', 'SANG_TAC_BAI', 'SANG_TAC_TIET_MUC', 'SAN_XUAT', 'THUOC_ALBUM') for t_, _ in DLG.MEANING[rel][1]):
        phrase = 'có bài hát / tác phẩm chung với'
    if DOM.INTL and style == 'yes_no' and rel == 'hop_tac':
        phrase = 'hát chung hay hợp tác với'   # câu có / không «X có hát cùng / hợp tác với Y không» (frame_check N.8)
    tt = [{'id': i, 'name': name_of(i)} for i in (a, b)]
    rs = [_as_r(e, a) for e in kq['truc_tiep']]
    constraint_matcher = [_as_r(e, a) for e in kq['khop']] if not ask_common else rs
    if DOM.INTL and style == 'yes_no' and src and len({a, b} & set(src)) == 1:
        # câu có / không theo một chiều (vai đầu nguồn trong khung): cạnh ngược chiều không xác nhận câu hỏi (A sản xuất cho B ≠ B sản xuất cho A);
        # nó vẫn nằm trong rs nên được nêu ở câu «Không, …; B … A»
        from app.nlu import relation_catalog as CAT_
        sym_ = {t_ for e_ in CAT_.DANH_MUC if e_['doi_xung'] for t_ in e_['loai_canh']}
        constraint_matcher = [r for r in constraint_matcher if r['t'] in sym_ or r['ra'] == (a in src)]
    other_ = [r for r in rs if r not in constraint_matcher]
    lc = compare_subtype(a, b, constraint_matcher or rs, rel, sentence, relation_sub)
    if not lc and rel == 'gia_dinh' and style == 'yes_no' and not [r for r in rs if r['t'] == 'NGUOI_THAN']:
        lc = profile_kin_answer(a, b, sentence, relation_sub)
    points = [point_sentence(a, b, d) for d in kq['diem']]
    if lc:
        dl_ = pair_details(a, b, constraint_matcher or rs) if (lc.get('dap_an') or {}).get('co') else []
        return {**lc, 'tra_loi': lc['tra_loi'] + (' ' + ' '.join(dl_) if dl_ else '') + hidden_lines(kq, points), 'cong_cu': 'quan_he', 'mau': True, 'thuc_the': tt}
    if ask_common and person2 and not [r for r in rs if r['t'] == 'NGUOI_THAN']:
        kin_ = profile_kin_answer(a, b, sentence, None)
        if kin_ and (kin_.get('dap_an') or {}).get('co', True):
            kin_line = re.sub(r'^\W*(?:Có|Đúng)[,.]?\s*', '', kin_['tra_loi']).strip()
            kin_line = kin_line[:1].upper() + kin_line[1:]
            if constraint_matcher or rs:
                cs = list(dict.fromkeys((f'{c} {v}' for c, v in (edge_sentence(a, r, b) for r in (constraint_matcher or rs)))))
                kin_line += ' Ngoài ra, ' + '; '.join(cs[:4]) + '.'
            return {'tra_loi': kin_line + hidden_lines(kq, points), 'cong_cu': 'quan_he', 'mau': True, 'thuc_the': tt, 'dap_an': {'co': True, 'trang_thai': 'CO'}}
    shared_work = D['q']("MATCH (x:Entity {node_id:$a})-[:TRINH_BAY|SANG_TAC_BAI|BIEU_DIEN]->(w:Entity)<-[:TRINH_BAY|SANG_TAC_BAI|BIEU_DIEN]-(y:Entity {node_id:$b}) "
                         "WHERE w.type IN ['BAI_HAT', 'ALBUM'] RETURN w.node_id AS w LIMIT 1", a=a, b=b) if person2 and rel == 'hat_cung' and not constraint_matcher else []
    if not constraint_matcher and style == 'yes_no' and rel in ('hat_cung', 'dong_nghiep', 'hop_tac') and not relation_sub and not (shared_work and rel == 'hat_cung') and weak_partners(a, b):
        record_evidence(arc=[{'s': a, 't': b, 'rel': 'HOP_TAC'}], neo=[a, b])
        dl_ = [l_ for l_ in pair_details(a, b, [{'t': 'HOP_TAC', 'ra': True, 'p': {}}]) if l_.strip().startswith('Chi tiết')]
        src_, bai_ = weak_partner_source(a, b)
        what_ = f' trong «{DLG.orig(bai_[0])}»' if bai_ else ''
        tail_ = '; mình chưa thấy ghi nhận bài song ca hay hát chung cụ thể' if rel == 'hat_cung' else ''
        return {'tra_loi': f'Có, {src_}, {X} và {Y} có hợp tác với nhau{what_}{tail_}.' + (' ' + ' '.join(dl_) if dl_ else '') + hidden_lines(kq, points),
                'cong_cu': 'quan_he', 'mau': True, 'thuc_the': tt, 'dap_an': {'co': True, 'trang_thai': 'CO'}}
    if not constraint_matcher and style == 'yes_no' and rel == 'dong_nghiep':
        staff_ = ('giam_khao', 'hlv', 'co_van')
        co_ = [d for d in kq['diem'] if D['node'].get(d['id'], {}).get('type') == 'CUOC_THI'
               and set().union(*[GQ._value(e['p'], 'vai_tro') for e in d['ea']]) & set(staff_) and set().union(*[GQ._value(e['p'], 'vai_tro') for e in d['eb']]) & set(staff_)]
        if co_:
            from app.nlu import rule_trace as RT
            RT.hit('6.6')
            record_evidence(arc=[{'s': e['s'], 't': e['t'], 'rel': e['rel']} for d in co_ for e in d['ea'] + d['eb']], neo=[a, b])
            return {'tra_loi': f'Có, {X} và {Y} ' + '; '.join(point_sentence(a, b, d) for d in co_[:3]) + '.', 'cong_cu': 'quan_he', 'mau': True,
                    'trang_thai': HAS, 'dap_an': {'co': True, 'trang_thai': HAS, 'ids': [b]}, 'thuc_the': tt}
    if constraint_matcher:
        dl_ = pair_details(a, b, constraint_matcher)
        cs = list(dict.fromkeys((f'{c} {v}' for c, v in (edge_sentence(a, r, b, plain=bool(dl_)) for r in constraint_matcher))))
        kin_ = [r for r in constraint_matcher if r['t'] == 'NGUOI_THAN']
        if style == 'yes_no' and rel == 'gia_dinh' and kin_ and not GQ.subtype_ask(_unpron(sentence), X, Y, relation_sub)['than'] and not relation_sub:
            tl = f'Có, {X} là {kin_role(a, b, kin_[0]["p"])} của {Y}.'
        else:
            tl = ' '.join((c_ + '.' for c_ in cs[:6])) if style in ('quan_he', 'compare') else ('Không đúng, ' if claim_of(sentence) == 'phu_dinh' else 'Có, ') + '; '.join(cs[:4]) + '.'
        if style == 'compare' and points:
            tl += '\n\n' + FS.list_block('Hai người còn có điểm chung', points)
        if dl_:
            tl += ('\n' if style in ('quan_he', 'compare') else ' ') + ('\n'.join(dl_) if style in ('quan_he', 'compare') else ' '.join(dl_))
        tl += hidden_lines(kq, points if style != 'compare' else [])
        return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': HAS, 'dap_an': {'co': True, 'trang_thai': HAS, 'ids': [b]}, 'thuc_the': tt}
    if other_ and rel == 'gia_dinh':
        cs = list(dict.fromkeys((f'{c} {v}' for c, v in (edge_sentence(a, r, b) for r in other_))))
        tl = f'Mình chưa thấy ghi nhận {X} {phrase} {Y}. Hai người có quan hệ khác: ' + '; '.join(cs[:4]) + '.'
        tl += hidden_lines(kq, points)
        return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': NOT_YET, 'dap_an': {'co': False, 'trang_thai': NOT_YET, 'ids': []}, 'thuc_the': tt}
    shared_first = shared_works(a, b) if other_ and person2 and style == 'yes_no' else []
    if other_ and not shared_first:  # with shared works the answer below names them instead of a flat "Không"
        c0, v0 = edge_sentence(a, other_[0], b)
        that = f'{c0} {v0}' if c0 != X else v0
        if DOM.INTL and style == 'yes_no' and rel == 'hop_tac':
            tl = f'Chưa. Mình chưa thấy ghi nhận {X} {phrase} {Y}; hai người chỉ có quan hệ khác: {c0} {v0}.' + hidden_lines(kq, points)
            return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': NO_REVERSE, 'dap_an': {'co': False, 'trang_thai': NO_REVERSE, 'ids': []}, 'thuc_the': tt}
        tl = f'Không, {X} không {phrase.replace('từng ', '').replace('là ', 'phải ', 1) if phrase.startswith('là ') else phrase.replace('từng ', '')} {Y}; {c0} {v0}.'
        tl += hidden_lines(kq, points)
        return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': NO_REVERSE, 'dap_an': {'co': False, 'trang_thai': NO_REVERSE, 'ids': []}, 'thuc_the': tt}
    ps = kq['duong']
    if style == 'compare':
        tl = (FS.list_block(f'Điểm chung của {X} và {Y}', points) if points else f'Mình chưa thấy ghi nhận điểm chung nào giữa {X} và {Y}.')
        if ps:
            tl += '\n\nHai người cũng có liên hệ qua những nghệ sĩ khác:\n' + '\n'.join(FS.paths(ps))
        return {'tra_loi': tl, 'duong': ps, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': HAS if points else NOT_YET, 'dap_an': {'co': bool(points), 'trang_thai': HAS if points else NOT_YET, 'ids': [d['id'] for d in kq['diem']]}, 'thuc_the': tt}
    shared = shared_first or (shared_works(a, b) if person2 and style == 'yes_no' else [])
    claim_ = claim_of(sentence)
    if shared:
        from app.nlu import rule_trace as RT
        RT.hit('E.2', note=str(len(shared)))
        record_evidence(arc=[{'s': e['s'], 't': e['t'], 'rel': e['rel']} for w_ in shared for e in w_['canh']], neo=[a, b])
        sing_ = {'TRINH_BAY', 'BIEU_DIEN', 'SONG_CA', 'HOP_CA'}
        both_ = [w_ for w_ in shared if {e['s'] for e in w_['canh'] if e['rel'] in sing_} >= {a, b}]
        if both_ and rel in ('hat_cung', 'dong_nghiep'):
            RT.hit('E.2b', note=str(len(both_)))
            tl = FS.list_block(('Không đúng, ' if claim_ == 'phu_dinh' else 'Có, ') + f'{X} và {Y} cùng thể hiện', [w_['dong'] for w_ in both_])
            tl += hidden_lines(kq, points)
            return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': HAS, 'dap_an': {'co': True, 'trang_thai': HAS, 'ids': [w_['id'] for w_ in both_]}, 'thuc_the': tt}
        tl = 'Chưa hẳn. ' + f'Mình chưa thấy ghi nhận {X} {phrase} {Y} trực tiếp, nhưng hai người có chung tác phẩm:'
        tl = FS.list_block(tl, [w_['dong'] for w_ in shared])
    else:
        tl = ('Đúng. ' if claim_ == 'phu_dinh' else 'Chưa. ') + f'Mình chưa thấy ghi nhận {X} {phrase} {Y}.'
    if ps:
        tl += ('\n\n' if shared else ' ') + 'Hai người có liên hệ qua những nghệ sĩ khác:\n' + '\n'.join(FS.paths(ps))
    points = points_off_paths(points, kq)
    if points:
        tl += '\n\n' + FS.list_block('Hai người còn có điểm chung', points)
    if not ps and not points and not shared:
        tl += ' Nếu bạn nhớ tên bài hay chương trình nào thì nói mình để kiểm thêm nhé.'
    return {'tra_loi': tl, 'duong': ps or ([{'qua': w_['id']} for w_ in shared] if shared else []), 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': NOT_YET, 'dap_an': {'co': False, 'trang_thai': NOT_YET, 'ids': []}, 'thuc_the': tt}
SET_DEFAULT = 'dong_nghiep'
VERB_SET = {'dong_nghiep': 'từng hợp tác (hát chung, viết bài, dạy, sản xuất) với', 'hat_cung': 'từng hát chung với', 'tac_gia': 'viết bài cho', 'thay': 'là thầy / huấn luyện viên của', 'hoc_tro': 'là học trò của'}

def _set_verb(rel):
    h = _edge_types_for(rel)
    from app.nlu.relation_meaning import VERB
    t, d = next(iter(h.items()))
    swap = {'>': '<', '<': '>', '~': '~'}[d]
    if rel in VERB_SET:
        return VERB_SET[rel]
    return VERB.get((t, swap)) or VERB.get((t, '~')) or 'có quan hệ với'

def _anchor_verb(rel):
    from app.nlu.relation_meaning import VERB
    t, d = next(iter(_edge_types_for(rel).items()))
    return VERB.get((t, d)) or VERB.get((t, '~')) or 'có quan hệ với'


RE_MUTUAL = re.compile(r'(?i)(?<!\w)(?:với nhau|lẫn nhau|của nhau|nhau)(?!\w)')
RE_YN_END = re.compile(r'(?i)(?:không|chưa|phải không|đúng không|hay không)\s*[?.!]*\s*$')
KIN_KEYS = ('gia_dinh', 'con_cai', 'cha_me', 'vo_chong')


def kin_set_tier1(members, sentence):
    """Family question about several people: "con của A và B" → common children (cha_me = each member); otherwise relatives shared by all."""
    names = FS.join_names(list(members))
    if re.search(r'(?i)(?<!\w)con(?!\w)', sentence or ''):
        rs = D['q']("MATCH (m:Entity)-[e:NGUOI_THAN]-(c:Entity) WHERE m.node_id IN $ms AND e.quan_he IN $kin_parent AND e.cha_me = m.node_id "
                    "WITH c, count(DISTINCT m) AS k WHERE k = $n RETURN c.node_id AS c", ms=list(members), n=len(members), kin_parent=list(KIN_PARENT)) or []
        ids = [r['c'] for r in rs]
        tl = FS.list_block(f'Con chung của {names} ({len(ids)})', [name_of(i) for i in ids]) if ids else f'Mình chưa thấy ghi nhận con chung của {names}.'
    else:
        rs = D['q']("MATCH (m:Entity)-[e:NGUOI_THAN]-(c:Entity) WHERE m.node_id IN $ms AND NOT c.node_id IN $ms "
                    "WITH c, count(DISTINCT m) AS k WHERE k = $n RETURN c.node_id AS c", ms=list(members), n=len(members)) or []
        ids = [r['c'] for r in rs]
        tl = FS.list_block(f'Người thân chung của {names} ({len(ids)})', [name_of(i) for i in ids]) if ids else f'Mình chưa thấy người thân chung của {names}.'
    inner = mutual_lines(members, ['NGUOI_THAN'])
    if inner:
        tl += '\n\n' + FS.list_block('Giữa chính các thành viên', inner)
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': bool(ids), 'ids': ids}, 'thuc_the': [{'id': i, 'name': name_of(i)} for i in members]}


def mutual_lines(members, rels):
    rs = D['q']("MATCH (a:Entity)-[e]->(b:Entity) WHERE a.node_id IN $ms AND b.node_id IN $ms AND type(e) IN $rels RETURN a.node_id AS a, b.node_id AS b, type(e) AS t, properties(e) AS p",
                ms=list(members), rels=list(rels)) or []
    out, seen = [], set()
    for r in rs:
        k = (frozenset((r['a'], r['b'])), r['t'], (r['p'] or {}).get('quan_he'))
        if k in seen:  # some symmetric edges are stored in both directions
            continue
        seen.add(k)
        c, v = edge_sentence(r['a'], {'t': r['t'], 'ra': True, 'p': r['p']}, r['b'])
        out.append(f'{c} {v}')
    return out


def set_tier1(members, rel, sentence='', mode=None, an_so=None):
    from app.nlu import wh_words as WH
    from app.core import catalog_answers as CA
    if rel in KIN_KEYS:
        return kin_set_tier1(members, sentence)
    asked_rel = rel if rel and DLG.MEANING.get(rel) else None
    yn = bool(RE_YN_END.search(sentence or ''))
    person_rels = {'SONG_CA', 'HOP_CA', 'HOP_TAC', 'SANG_TAC', 'THAY_TRO', 'NGUOI_THAN', 'SAN_XUAT_CHO', 'TRUYEN_CAM_HUNG'}
    if asked_rel and len(members) >= 3 and RE_MUTUAL.search(sentence or '') and set(_edge_types_for(asked_rel)) <= person_rels:
        # "A, B và C có … với nhau không": the relation among the members themselves, pair by pair
        inner = mutual_lines(members, list(_edge_types_for(asked_rel)))
        names = FS.join_names(list(members))
        if inner:
            tl = ('Có. ' if yn else '') + FS.list_block(f'Giữa {names}', inner)
        else:
            tl = f'{"Không. " if yn else ""}Mình chưa thấy ghi nhận {names} {_set_verb(asked_rel)} nhau.'
        return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': bool(inner), 'ids': list(members)}, 'thuc_the': [{'id': i, 'name': name_of(i)} for i in members]}
    rel = rel if rel and DLG.MEANING.get(rel) and rel not in ('nhom', 'gia_dinh') else SET_DEFAULT
    mode = mode or WH.set_mode(sentence)
    w = WH.wh_of(sentence, [name_of(m) for m in members])
    want = WH.ANSWER_TYPES.get((w or {}).get('loai_dap_an'))
    kq = GQ.graph_query([(m, 'thanh_vien') for m in members], rel)
    shared, by_pair, tt = kq['chung'], kq['theo_cap'], kq['truc_tiep']
    direct = list(dict.fromkeys(FS.edge(r['s'], {'t': r['rel'], 'ra': True, 'p': r['p']}, r['t']).rstrip('.') for r in tt))
    rows = GQ.per_anchor(members, rel, want, limit=150)
    record_evidence(arc=[e for r in rows[:60] for e in r['canh']], neo=members, asked=list(_edge_types_for(rel)), is_set=True)
    verb_ = _set_verb(rel)
    if DOM.INTL and verb_ == 'có quan hệ với' and CA.CAT.base_key(rel) in CA.CAT.CATALOG:
        # khoá gộp hai chiều (vd. san_xuat: SAN_XUAT > / <) không có động từ chung: đọc theo vế được hỏi trong danh mục
        verb_ = CA.key_verb(CA.CAT.base_key(rel), an_so or CA.CAT.MEANING_KEY.get(rel, (None, None))[1] or 'nguon')
    each = FS.per_anchor_block(members, rows, lambda a: _anchor_verb(rel), verb_, header=mode != 'tung_neo') if rows or mode == 'tung_neo' else ''
    same_group = bool(D['q']("MATCH (m:Entity)-[:THANH_VIEN]->(g:Entity) WHERE m.node_id IN $ms WITH g, count(DISTINCT m) AS c WHERE c = $n RETURN g.node_id AS g LIMIT 1", ms=list(members), n=len(members)))
    if mode == 'tung_neo':
        tl = each
    elif rows:
        tl = FS.tiered_set_block(members, rows, verb_, lambda a: verb_, direct[:8], same_group)
    else:
        tl = FS.set_block(members, [(r['c'], r['nam']) for r in shared[:15]], by_pair[:6] if mode == 'giao' else [], direct[:8], verb_)
        if each:
            tl = tl + '\n\n' + each
    co_ = bool(shared) or any(r.get('giao') for r in rows)
    if DOM.INTL and not co_ and mode != 'tung_neo':
        near_ = CA.near_block(members, asked_rel or rel, an_so)   # đáp án chặt rỗng: nêu người gần nhất qua quan hệ cùng họ, ghi rõ nhãn
        if near_:
            head_, _, rest_ = tl.partition('\n\n')
            tl = head_ + '\n\n' + near_ + ('\n\n' + rest_ if rest_ else '')
    if yn and not tl.startswith(('Có', 'Không')):
        tl = ('Có. ' if co_ else 'Không. ') + tl
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': bool(shared), 'ids': [r['c'] for r in shared]}, 'thuc_the': [{'id': i, 'name': name_of(i)} for i in members]}

def _role_verb(e, x):
    from app.nlu.relation_meaning import VERB
    return VERB.get((e['rel'], '>' if e['s'] == x else '<')) or VERB.get((e['rel'], '~')) or LABEL.get(e['rel'], e['rel'].lower())

def roles_asked(sentence):
    lab = TIERS.VALUE.get('vai_tro') or {}
    low = DLG.strip_accents((sentence or '').lower())
    out = set()
    for code, label in lab.items():
        forms = {DLG.strip_accents(label.lower()), code.replace('_', ' ')} | {DLG.strip_accents(x.strip().lower()) for x in re.findall(r'\(([^)]+)\)', label)}
        forms |= {DLG.strip_accents(re.sub(r'\s*\(.*?\)', '', label).strip().lower())}
        if any(f and re.search(r'(?<!\w)' + re.escape(f) + r'(?!\w)', low) for f in forms):
            out.add(code)
    return out


def work_detail_expected(rel):
    """Quan hệ có khai báo chi tiết tác phẩm ('bai') không. Không có (vd. ảnh hưởng, tranh chấp hãng) thì thiếu bài là bình thường,
    không ghi «chưa ghi bài cụ thể» sau từng tên (VN giữ như cũ)."""
    if not DOM.INTL:
        return True
    from app.nlu import relation_catalog as CAT_
    e = CAT_.entry(rel) or {}
    return any(c['ten'] == 'bai' and c['nguon'] in ('thuoc_tinh', 'duong') and not c.get('mac_dinh') for c in e.get('chi_tiet') or [])


def people_tier1(a, rel, tally=False, sentence=''):
    from app.nlu.relation_meaning import VERB
    kq = GQ.graph_query([(a, 'chu_the')], rel, ['NGUOI', 'NHOM_NHAC'], limit=60)
    roles = roles_asked(sentence)
    if roles and any((e.get('p') or {}).get('vai_tro') for r in kq['ket_qua'] for e in r['canh']):
        kq = {**kq, 'ket_qua': [r for r in kq['ket_qua'] if any((e.get('p') or {}).get('vai_tro') in roles for e in r['canh'])]}
        keep = {r['id'] for r in kq['ket_qua']} | {a}
        b_ = EVIDENCE.get()
        if b_ is not None:
            b_['canh'] = [e for e in b_.get('canh') or [] if e['s'] in keep and e['t'] in keep]
    X = name_of(a)
    h = _edge_types_for(rel)
    seen = collections.Counter((e['rel'], '>' if e.get('s') == a else '<') for r in kq['ket_qua'] for e in r['canh'] if e.get('rel'))
    t0, d0 = seen.most_common(1)[0][0] if seen else next(iter(h.items()))
    verb_phrase = VERB.get((t0, d0)) or VERB.get((t0, '~')) or LABEL.get(t0, t0.lower())
    weak = [i for i in weak_partners(a) if i not in {r['id'] for r in kq['ket_qua']}] if rel == 'dong_nghiep' and not roles else []
    if weak:
        b_ = EVIDENCE.get()
        if b_ is not None:
            b_.setdefault('canh', []).extend({'s': a, 't': i, 'rel': 'HOP_TAC'} for i in weak[:20])
    weak_block = FS.list_block(f'Theo hộp thông tin, {X} còn hợp tác với {len(weak)} người', FS.capped([name_of(i) for i in weak], len(weak), 'người', 12)) if weak else ''
    if not kq['ket_qua']:
        if weak and not tally:
            return {'tra_loi': weak_block, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': weak, 'so': len(weak)}, 'thuc_the': [{'id': a, 'name': X}]}
        return {'tra_loi': f'Mình chưa thấy ghi nhận {X} {verb_phrase} ai.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'ids': [], 'so': 0}, 'thuc_the': [{'id': a, 'name': X}]}
    det = edge_details_by_item(kq['ket_qua'][:40])

    def text_line(r):
        ct_ = det.get(r['id'])
        if ct_ is None:
            track = list(dict.fromkeys(str((e['p'] or {}).get('bai')).strip(' «»"') for e in r['canh'] if (e['p'] or {}).get('bai')))[:2]
            year = FS.years([(e['p'] or {}).get(k) for e in r['canh'] for k in ('nam_phat_hanh', 'nam_bieu_dien', 'nam') if (e['p'] or {}).get(k)])
            return FS.edge_detail(name_of(r['id']), ', '.join(track) or None, year or None)
        from app.retrieval import chi_tiet as CT
        txt = CT.mo_ta(ct_, bo=('quan_he',))
        # neo là chính một bài (nút bài / tác phẩm): không có 'bài cụ thể' nào để ghi thêm
        work_anchor_ = DOM.INTL and (str(a).startswith('bai:') or D['node'].get(a, {}).get('type') in ('BAI_HAT', 'ALBUM', 'TIET_MUC'))
        return name_of(r['id']) + (f' – {txt}' if txt else '' if work_anchor_ or not work_detail_expected(rel) else ' (chưa ghi bài / chi tiết cụ thể)')
    n = len(kq['ket_qua'])
    unit = _unit([r['id'] for r in kq['ket_qua']])
    unit = 'nhóm' if unit == 'người' and all(D['node'].get(r['id'], {}).get('type') == 'NHOM_NHAC' for r in kq['ket_qua']) else unit
    lead = f'{X} có {n} người làm ' + ', '.join(TIERS.VALUE['vai_tro'][c] for c in sorted(roles)) if roles and kq['ket_qua'] else f'{X} {verb_phrase} {n} {unit}'
    def kind(e):
        d = '>' if e.get('s') == a else '<'
        return (e['rel'], '~') if (e['rel'], '~') in VERB else (e['rel'], d)
    groups = collections.OrderedDict()
    for r in kq['ket_qua']:
        for k in dict.fromkeys(kind(e) for e in r['canh'] if e.get('rel')):
            groups.setdefault(k, []).append({**r, 'canh': [e for e in r['canh'] if e.get('rel') and kind(e) == k]})
    if len(groups) > 1 and not roles and not tally:
        blocks = [FS.list_block(f'{X} {VERB.get(k) or LABEL.get(k[0], k[0].lower())} {len(rs)} {_unit([x["id"] for x in rs])}', FS.capped([text_line(x) for x in rs], len(rs), _unit([x["id"] for x in rs]), 15))
                  for k, rs in sorted(groups.items(), key=lambda kv: -len(kv[1]))]
        tl = f'{X} có quan hệ làm việc với {n} {unit}.\n\n' + '\n\n'.join(blocks)
    else:
        tl = lead + '.' if tally else FS.list_block(lead, FS.capped([text_line(r) for r in kq['ket_qua']], n, unit, 30))
    if weak_block and not tally:
        tl += '\n\n' + weak_block
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [r['id'] for r in kq['ket_qua']], 'so': n}, 'thuc_the': [{'id': a, 'name': X}]}

def edge_details_by_item(results):
    """Chi tiết theo khai báo của khoá cho từng mục kết quả (cạnh trực tiếp giữa neo và mục); đẩy bản ghi vào ngăn bằng chứng."""
    from app.nlu import relation_catalog as CAT
    from app.retrieval import chi_tiet as CT
    groups = {}
    for r in results:
        for e in r.get('canh') or []:
            if not e.get('rel') or e.get('s') not in D['node'] or e.get('t') not in D['node']:
                continue
            k_, same = CAT.khoa_cua_canh(e['rel'], D['node'][e['s']]['type'], D['node'][e['t']]['type'])
            if not k_:
                continue
            src, dst = (e['s'], e['t']) if same else (e['t'], e['s'])
            x = groups.setdefault(k_, {}).setdefault((src, dst), {'nguon': src, 'dich': dst, 'edges': [], '_id': r['id']})
            x['edges'].append({'rel': e['rel'], 'p': e.get('p') or {}, 's': e['s']})
    out = {}
    for k_, caps in groups.items():
        cap = CT.tinh(k_, list(caps.values()))
        record_details([CT.ban_ghi(x) for x in cap])
        for x in cap:
            d = out.setdefault(x['_id'], {})
            for t, v in x['ct'].items():
                d.setdefault(t, v)
    return out

def choose_candidate(pend, q):
    from app.nlu import question_frame as QF
    cands = [i for i in pend['ung'] if i in D['node']]
    if not cands:
        return None
    kd = lambda t: set(re.findall(r'\w+', DLG.strip_accents((t or '').lower())))
    word = kd(q) - set((pend.get('ten') or '').split()) - {'ay', 'do', 'nhe', 'a', 'minh', 'hoi', 'la', 'y', 'nguoi'}
    if ('?' in q or QF.RE_WH_WORD.search(q)) and len(q.split()) > 6:
        return None
    label = [i for m_ in NR.recognize(q) for i, sc in m_['ids'] if i in cands and sc >= 0.99]
    if len(set(label)) == 1 and (word or len(cands) == 1):
        return label[0]
    if word:
        score_ = {i: len(word & kd(QF.clarify_line(i) + ' ' + name_of(i))) for i in cands}
        good = max(score_.values())
        if good > 0 and sum(1 for v in score_.values() if v == good) == 1:
            return max(score_, key=score_.get)
        return None if len(word) > 3 else None
    return max(cands, key=lambda i: QF.degree(i))

def slot_value(pend, q):
    from app.nlu import question_frame as QF
    ms = NR.recognize(q)
    child = q
    for m_ in ms:
        child = child.replace(m_['span'], ' ')
    if '?' in q or QF.RE_WH_WORD.search(child) or len(re.findall(r'\w+', child)) > 4:
        return None
    if pend.get('ung'):
        return choose_candidate(pend, q)
    allowed = tuple(pend.get('loai_thieu') or ('NGUOI', 'NHOM_NHAC'))
    for m_ in ms:
        done_ = (QF.CHOOSE_NAME.get() or {}).get(DLG.strip_accents(DLG.canon(m_['span'])))
        ids_ = [done_] if done_ else [m_.get('id')] + [j for j, _ in m_.get('ids') or []]
        i = next((j for j in ids_ if j and D['node'].get(j, {}).get('type') in allowed), None)
        if i:
            return i
    return None

def fill_slot(pend, gt):
    from app.nlu import khung_o as KO
    khung = [dict(x) for x in pend['khung']]
    for k, o in pend['o']:
        if 0 <= k < len(khung):
            KO.ghi_o(khung[k], o, gt, 'nguoi_dung', 'cho_slot')
            KO.ghi_o(khung[k], 'mo_ho', [], 'nguoi_dung', 'cho_slot')
            khung[k]['thieu_tham_chieu'] = False
            KO.ghi_o(khung[k], 'dai_tu_hoi', [], 'nguoi_dung', 'cho_slot')
    for x in khung:
        if x.get('subject') and x.get('subject') == x.get('object'):
            KO.ghi_o(x, 'object', None, 'nguoi_dung', 'cho_slot')
    return khung

def duet_songs_tier1(a, relation_sub=None):
    asked = GQ.subtype_ask(relation_sub or '', relation_sub=relation_sub)['hat'] if relation_sub else None
    kq = GQ.graph_query([(a, 'chu_the')], 'hat_cung', ghi=False)
    track, use_ = {}, set()
    for r in kq['ket_qua']:
        for e in r['canh']:
            v = GQ.subtype_edge(e['rel'], e['p'])
            if asked and not (v == asked or (asked == 'song_ca' and v != 'hop_ca')):
                continue
            for b_ in re.split('\\s*;\\s*|\\s+/\\s+', str((e['p'] or {}).get('bai') or '')):
                b_ = b_.strip(' «»"')
                if b_:
                    track.setdefault(b_, []).append(name_of(r['id']))
                    use_.add(r['id'])
    if use_:
        GQ.graph_query([(a, 'chu_the')], 'hat_cung', only_ids=sorted(use_))
    X = name_of(a)
    if not track:
        return {'tra_loi': f'Mình chưa thấy ghi tên bài nào {X} hát cùng người khác.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'ids': []}, 'thuc_the': [{'id': a, 'name': X}]}
    text_line = [f'{b_} (với {FS.join_words(list(dict.fromkeys(ns)))})' for b_, ns in track.items()]
    return {'tra_loi': FS.list_block(f'Những bài {X} hát cùng người khác ({len(text_line)} bài)', text_line[:30]), 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [], 'so': len(text_line)}, 'thuc_the': [{'id': a, 'name': X}]}

def subtype_list_tier1(a, relation_sub, tally=False):
    asked = GQ.subtype_ask(relation_sub, relation_sub=relation_sub)['hat']
    kq = GQ.graph_query([(a, 'chu_the')], 'hat_cung')
    team = {}
    for r in kq['ket_qua']:
        for e in r['canh']:
            v = GQ.subtype_edge(e['rel'], e['p'])
            team.setdefault(v, {}).setdefault(r['id'], []).append(e)
    label = lambda v: 'góp giọng (featuring)' if v == 'featuring' else _singing_subtype({'t': 'HOP_CA' if v == 'hop_ca' else 'SONG_CA', 'p': {'hinh_thuc': v}})
    X = name_of(a)

    def text_line(i, es):
        track = list(dict.fromkeys(str((e['p'] or {}).get('bai')).strip(' «»"') for e in es if (e['p'] or {}).get('bai')))
        return name_of(i) + (f' «{"», «".join(track[:2])}»' if track else '')
    merge = ['song_ca'] + [v for v in team if v not in ('song_ca', 'hop_ca')] if asked == 'song_ca' else [asked]
    primary = {}
    for v in merge:
        for i, es in (team.get(v) or {}).items():
            primary.setdefault(i, []).extend(es)
    if tally:
        tl = (f'{X} {label(asked)} với {len(primary)} người' + (' (' + '; '.join(f'{label(v)} {len(team[v])}' for v in merge if team.get(v)) + ')' if len([v for v in merge if team.get(v)]) > 1 else '') + '.') if primary else f'Mình chưa thấy ghi nhận {X} {label(asked)} với ai.'
    elif primary:
        tl = '\n'.join(FS.list_block(f'{X} {label(v)} với {len(team[v])} người', [text_line(i, es) for i, es in team[v].items()][:30]) for v in merge if team.get(v))
    else:
        tl = f'Mình chưa thấy ghi nhận {X} {label(asked)} với ai.'
    other = [(v, ids) for v, ids in team.items() if v not in merge and ids]
    if other:
        tl += '\n\nNgoài ra, ' + '; '.join(f'{X} {label(v)} với {len(ids)} người ({FS.join_words([name_of(i) for i in list(ids)[:8]])}' + (', …' if len(ids) > 8 else '') + ')' for v, ids in other) + '.'
    weak = [i for i in weak_partners(a) if i not in primary and not any(i in ids for _, ids in other)]
    if weak and not tally:
        tl += f'\n\n{"" if DOM.INTL else "Theo hộp thông tin, "}{X} còn hợp tác biểu diễn với: ' + FS.join_words([name_of(i) for i in weak[:12]]) + ('…' if len(weak) > 12 else '') + '.'
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': bool(primary or weak), 'ids': list(primary) + weak, 'so': len(primary)}, 'thuc_the': [{'id': a, 'name': X}]}


def weak_partners(a, b=None):
    rows = D['q']('MATCH (x:Entity {node_id:$a})-[e:HOP_TAC]-(y:Entity) WHERE $b IS NULL OR y.node_id = $b RETURN DISTINCT y.node_id AS y', a=a, b=b) or []
    return [r['y'] for r in rows if r['y'] in D['node']]


def weak_partner_source(a, b):
    """HOP_TAC comes from infoboxes (associated acts) and from prose sentences; only cite the infobox when an edge really came from it."""
    rows = D['q']('MATCH (x:Entity {node_id:$a})-[e:HOP_TAC]-(y:Entity {node_id:$b}) RETURN e.methods AS m, e.bai AS bai', a=a, b=b) or []
    infobox = any(GQ.method_kind(m) in GQ.INFOBOX_METHODS for r in rows for m in (r['m'] or []))
    return ('theo hộp thông tin' if infobox else 'theo Wikipedia'), [r['bai'] for r in rows if r['bai']]

def two_anchor_tier1(x):
    from app.nlu.relation_meaning import UNIT
    a, b = x['subject'], x['object']
    rel = x['relation'] if DLG.MEANING.get(x['relation']) else None
    rb = x.get('constraints') or {}
    typ = rb.get('loai_dich')
    X, Y = name_of(a), name_of(b)
    asked = GQ.subtype_ask(x.get('cau') or '', X, Y, x.get('relation_con'))
    person2 = all(D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC') for i in (a, b))
    kq = GQ.graph_query([(a, 'chu_the'), (b, 'doi_tuong')], rel, typ, op=x['type'], subtype=asked['hat'], indirect=person2, num_score=2 if person2 else 0, multi_hop=person2 and not typ)
    dv = UNIT.get(typ, 'kết quả') if typ else 'người' if all(D['node'].get(r.get('id'), {}).get('type') in ('NGUOI', 'NHOM_NHAC') for r in kq['ket_qua'] if r.get('id')) else 'mục'
    text_line, ids = [], []
    for r in kq['ket_qua']:
        if r.get('bai'):
            e = r['canh'][0]
            for b_ in re.split('\\s*;\\s*|\\s+/\\s+', str(r['bai'])):
                b_ = b_.strip(' «»"')
                year_ = FS.years([(e['p'] or {}).get(k) for k in ('nam_phat_hanh', 'nam_bieu_dien', 'nam') if (e['p'] or {}).get(k)])
                if b_:
                    text_line.append(f'{b_} ({name_of(e["s"])} {LABEL.get(e["rel"], e["rel"].lower())} {name_of(e["t"])}' + (f', {year_}' if year_ else '') + ')')
            continue
        ids.append(r['id'])
        and_ = list(dict.fromkeys(_role_verb(e, a) for e in r.get('ea') or []))[:2]
        vb = list(dict.fromkeys(_role_verb(e, b) for e in r.get('eb') or []))[:2]
        year_ = FS.years([(e['p'] or {}).get(k) for e in r['canh'] for k in ('nam_phat_hanh', 'nam_bieu_dien', 'nam', 'nam_sang_tac') if (e['p'] or {}).get(k)])
        ct = [f'{X} {FS.join_words(and_)}'] if and_ else []
        ct += [f'{Y} {FS.join_words(vb)}'] if vb else []
        ct += [year_] if year_ else []
        text_line.append(name_of(r['id']) + (f' ({", ".join(ct)})' if ct else ''))
    by_title = {}
    for t_ in text_line:
        k_ = DLG.strip_accents(DLG.canon(re.sub(r'\s*\(.*$', '', t_)))
        if k_ not in by_title or ('song ca' not in by_title[k_] and 'song ca' in t_) or len(t_) > len(by_title[k_]) and 'song ca' not in by_title[k_]:
            by_title[k_] = t_
    parts_ = lambda k_: [DLG.strip_accents(DLG.canon(p_)) for p_ in re.split(r'\s+/\s+', k_)] if ' / ' in k_ else []
    titles_ = {DLG.strip_accents(DLG.canon(re.sub(r'\s*\(.*$', '', t_))): re.sub(r'\s*\(.*$', '', t_) for t_ in by_title.values()}
    by_title = {k_: t_ for k_, t_ in by_title.items() if not (parts_(titles_[k_]) and all(p_ in by_title for p_ in parts_(titles_[k_])))}
    text_line = list(dict.fromkeys(by_title.values()))
    tt = [{'id': i, 'name': name_of(i)} for i in (a, b)]
    if kq['khop'] and (x['type'] == 'value' or not typ):
        text_line = []
    if not text_line and kq['khop']:
        cs = list(dict.fromkeys(f'{c} {v}' for c, v in (edge_sentence(a, _as_r(e, a), b) for e in kq['khop'])))
        return {'tra_loi': ' '.join(c_ + '.' for c_ in cs[:6]), 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': GQ.HAS, 'dap_an': {'co': True, 'ids': [b], 'so': len(cs)}, 'thuc_the': tt}
    if text_line:
        if x['type'] == 'count':
            tl = f'{X} và {Y} có {len(text_line)} {dv} chung.'
        else:
            tl = FS.list_block(f'{X} và {Y} có {len(text_line)} {dv} chung', text_line[:30])
        return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': GQ.HAS, 'dap_an': {'co': True, 'ids': ids, 'so': len(text_line)}, 'thuc_the': tt}
    if typ and kq['truc_tiep']:
        tw = direct_works(a, b, [_as_r(e, a) for e in kq['truc_tiep']], typ)
        if tw:
            tl = FS.list_block(f'{X} và {Y} có {len(tw)} {dv} chung', tw[:30])
            return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': GQ.HAS, 'dap_an': {'co': True, 'ids': [], 'so': len(tw)}, 'thuc_the': tt}
    tl = f'Mình chưa thấy ghi nhận {dv} nào gắn với cả {X} và {Y}.' if typ else f'Mình chưa thấy ghi nhận {X} và {Y} có liên hệ trực tiếp.'
    is_direct = list(dict.fromkeys(f'{c} {v}' for c, v in (edge_sentence(a, _as_r(e, a), b) for e in kq['truc_tiep'])))
    if is_direct:
        dl_ = pair_details(a, b, [_as_r(e, a) for e in kq['truc_tiep']])
        tl += ' Giữa hai người mình chỉ thấy: ' + '; '.join(is_direct[:4]) + '.' + (' ' + ' '.join(dl_) if dl_ else '')
    elif kq['duong']:
        tl += ' Hai người có liên hệ qua những nghệ sĩ khác:\n' + '\n'.join(FS.paths(kq['duong'][:1]))
    points = points_off_paths([point_sentence(a, b, d) for d in kq['diem']], kq, 0 if is_direct else 1)
    if points and not is_direct:
        tl += '\n\n' + FS.list_block('Hai người còn có điểm chung', points)
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'trang_thai': GQ.NOT_YET, 'dap_an': {'co': False, 'ids': [], 'so': 0}, 'thuc_the': tt}

def out_of_catalog_tier1(x):
    phrase = x.get('cum_hoi') or 'bạn hỏi'
    lq = FS.related_field(x['subject'], x.get('relation_goc')) if x.get('subject') and x.get('relation_goc') else ''
    return {'tra_loi': FS.none(phrase, x.get('subject')) + (' ' + lq if lq else ''), 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'trang_thai': NOT_YET, 'ids': []}, 'thuc_the': [{'id': x['subject'], 'name': name_of(x['subject'])}] if x.get('subject') else []}
UNIT_TYPE = {'BAI_HAT': 'bài hát', 'ALBUM': 'album', 'TIET_MUC': 'tiết mục'}

# Tác phẩm ghi trên cạnh người–người (danh sách works / chuỗi bai): (loại cạnh, người hỏi ở đầu nguồn?) →
# (tiêu đề nhóm, cách ghi người kia, cụm dùng khi đếm)
EDGE_WORK_GROUP = [
    (('SANG_TAC', False), 'Bài người khác viết cho {X}', '{Y} viết', 'do người khác viết cho {X}'),
    (('SAN_XUAT_CHO', False), 'Tác phẩm của {X} do người khác sản xuất', '{Y} sản xuất', 'do người khác sản xuất cho {X}'),
    (('SANG_TAC', True), '{X} viết cho người khác', 'cho {Y}', '{X} viết cho người khác'),
    (('SAN_XUAT_CHO', True), '{X} sản xuất cho người khác', 'cho {Y}', '{X} sản xuất cho người khác'),
]
EDGE_WORK_CAP = 12


def _edge_work_titles(w, bai):
    xs = w if isinstance(w, list) else re.split(r'\s*;\s*', str(bai)) if bai else []
    return [t for t in dict.fromkeys(re.sub('^[«"\'“]|[»"\'”]$', '', str(t).strip()) for t in xs) if t]


def edge_works(a):
    """Tác phẩm (bài / album) ghi trên các cạnh viết bài / sản xuất của a, cả hai chiều: {(loại cạnh, a là nguồn): {tên: [người kia]}}."""
    rows = D['q']("MATCH (n:Entity {node_id:$a})-[e:SANG_TAC|SAN_XUAT_CHO]-(m:Entity) WHERE m <> n AND (e.works IS NOT NULL OR coalesce(e.bai, '') <> '') "
                  "AND coalesce(e.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' "
                  "RETURN type(e) AS t, startNode(e) = n AS ra, m.node_id AS mid, e.works AS w, e.bai AS bai, coalesce(m.pagerank, 0) AS pr ORDER BY pr DESC", a=a) or []
    out = {}
    for r in rows:
        g = out.setdefault((r['t'], bool(r['ra'])), {})
        for t in _edge_work_titles(r['w'], r['bai']):
            if r['mid'] not in g.setdefault(t, []):
                g[t].append(r['mid'])
    return out


def edge_works_tier1(a, tally=False):
    """Câu hỏi «X có những bài nào / bao nhiêu bài» khi đồ thị không có cạnh trình bày (người → bài): liệt kê tác phẩm ghi trên các cạnh
    viết bài / sản xuất của X, tách theo chiều (người khác viết / sản xuất cho X, X viết / sản xuất cho người khác); không có thì nói rõ."""
    X = name_of(a)
    groups = edge_works(a)
    base = {'cong_cu': 'quan_he', 'mau': True, 'thuc_the': [{'id': a, 'name': X}]}
    if not any(groups.values()):
        return {**base, 'tra_loi': f'Mình chưa có dữ liệu bài hát của {X}: dữ liệu chưa ghi người trình bày bài hát, và các quan hệ viết bài / '
                                   f'sản xuất của {X} không kèm tên tác phẩm.', 'dap_an': {'co': False, 'trang_thai': NOT_YET, 'ids': [], 'so': 0}}
    record_evidence(arc=[{'s': a if ra else m, 't': m if ra else a, 'rel': t} for (t, ra), g in groups.items() for ms in g.values() for m in ms[:3]][:60], neo=[a])
    titles = list(dict.fromkeys(w for g in groups.values() for w in g))
    note = f'Dữ liệu chưa ghi người trình bày bài hát; đây là các tác phẩm (bài hát / album) gắn với {X} trên quan hệ viết bài và sản xuất.'
    if tally:
        parts = [f'{len(groups[k])} {cnt.format(X=X)}' for k, _, _, cnt in EDGE_WORK_GROUP if groups.get(k)]
        return {**base, 'tra_loi': f'{note}\n{X} gắn với {len(titles)} tác phẩm: ' + '; '.join(parts) + '.', 'dap_an': {'co': True, 'ids': [], 'so': len(titles)}}
    blocks = []
    for k, head, who, _ in EDGE_WORK_GROUP:
        g = groups.get(k)
        if not g:
            continue
        items = [f'{w} ({who.format(Y=", ".join(name_of(m) for m in ms[:3]) + (" …" if len(ms) > 3 else ""))})' for w, ms in list(g.items())[:EDGE_WORK_CAP]]
        more = f'\n   • và {len(g) - EDGE_WORK_CAP} tác phẩm khác' if len(g) > EDGE_WORK_CAP else ''
        blocks.append(f'{head.format(X=X)} ({len(g)}):\n' + '\n'.join('   • ' + t for t in items) + more)
    return {**base, 'tra_loi': note + '\n\n' + '\n\n'.join(blocks), 'dap_an': {'co': True, 'ids': [], 'so': len(titles)}}


def hidden_key_tier1(x):
    """Ý hỏi theo một quan hệ mà đồ thị đang nạp không có loại cạnh nào (relation_catalog.THAY_KHI_AN, chế độ '@…'):
    'tac_pham_canh' → tác phẩm trên cạnh viết bài / sản xuất (edge_works_tier1); 'bao' → nói rõ dữ liệu chưa ghi loại quan hệ đó, KHÔNG trả
    lời bằng quan hệ khác; dữ kiện liên quan (vd. ai viết / sản xuất bài đó) chỉ nêu thêm, ghi rõ là quan hệ khác."""
    ka = x.get('khoa_an') or {}
    ends = [i for i in (x.get('subject'), x.get('object')) if i in D['node']]
    work = next((i for i in ends if D['node'][i].get('type') in ('BAI_HAT', 'ALBUM')), None)
    person = next((i for i in ends if D['node'][i].get('type') in ('NGUOI', 'NHOM_NHAC')), None)
    if ka.get('che_do') == 'tac_pham_canh' and person and not work:
        return edge_works_tier1(person, x.get('type') == 'count')
    s = work or person or (ends[0] if ends else None)
    s_type = D['node'].get(s, {}).get('type') if s else None
    nhan = ka.get('nhan') or 'loại thông tin này'
    what = f' của {UNIT_TYPE.get(s_type, "bài")} {name_of(s)}' if s_type in ('BAI_HAT', 'ALBUM') else f' của {name_of(s)}' if s else ''
    text = f'Mình chưa có thông tin về {nhan}{what}.'
    rel_lines = []
    if s_type in ('BAI_HAT', 'ALBUM'):
        verb = {'SANG_TAC': 'viết', 'SAN_XUAT_CHO': 'sản xuất'}
        by = {}
        for c in D.get('bai_canh', {}).get(s, []):
            if c['t'] in verb and c['a'] in D['node'] and c['b'] in D['node'] and c['b'] not in by.get((c['t'], c['a']), []):
                by.setdefault((c['t'], c['a']), []).append(c['b'])
        for (t, a_), bs in by.items():
            rel_lines.append(f'{name_of(a_)} {verb[t]} bài này cho {", ".join(name_of(b) for b in bs)}')
            record_evidence(arc=[{'s': a_, 't': b, 'rel': t} for b in bs])
    if rel_lines:
        text += f'\nThông tin liên quan mình có (quan hệ viết bài / sản xuất, không phải {nhan}):\n' + '\n'.join('   • ' + l for l in rel_lines[:8])
    elif ka.get('gan') and person:
        # khoá giả (cover / featuring / quản lý): nêu quan hệ gần nhất mình có, ghi rõ đó là quan hệ khác
        from app.core import catalog_answers as CA_
        from app.nlu import relation_catalog as CAT_
        r_g = CA_.catalog_tier1({**x, 'relation': ka['gan'], 'catalog': ka['gan'], 'khoa_an': None, 'object': None, 'type': 'list', '_ep_danh_muc': True,
                                 'an_so': x.get('an_so') if x.get('an_so') in ('nguon', 'dich') else None})
        if r_g and ((r_g.get('dap_an') or {}).get('so') or 0):
            text += f'\nThông tin gần nhất mình có (quan hệ «{CAT_.WORDING.get(ka["gan"], (ka["gan"],))[0]}», không phải {nhan}):\n' + r_g['tra_loi']
    return {'tra_loi': text, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'trang_thai': NOT_YET, 'ids': [], 'so': 0},
            'thuc_the': [{'id': i, 'name': name_of(i)} for i in ends]}


def works_tier1(a, typ='BAI_HAT', rel='tac_pham', tally=False):
    from app.nlu import relation_catalog as CAT_
    if 'trinh_bay' in CAT_.KHOA_AN and rel != 'sang_tac_bai':
        return edge_works_tier1(a, tally)   # đồ thị không có cạnh người → bài: đọc tác phẩm trên cạnh viết bài / sản xuất
    type_ = ['BAI_HAT', 'ALBUM'] if typ == 'BAI_HAT' else [typ]
    kq_ = GQ.graph_query([(a, 'chu_the')], arc={'TRINH_BAY': '>', 'SANG_TAC_BAI': '>', 'SAN_XUAT': '>', 'BIEU_DIEN': '>'}, goal_type=type_, limit=400, ghi=False)
    rs = [{'s': r['id'], 'ts': list(dict.fromkeys(e['rel'] for e in r['canh'])), 'nam': [v for e in r['canh'] for v in [(e['p'] or {}).get('nam_phat_hanh') or (e['p'] or {}).get('nam') or (e['p'] or {}).get('nam_sang_tac')] if v], 'pr': r['pr']} for r in kq_['ket_qua']]
    if rel == 'sang_tac_bai' and any('SANG_TAC_BAI' in r['ts'] for r in rs):
        rs = [r for r in rs if 'SANG_TAC_BAI' in r['ts']]
    elif rel == 'sang_tac_bai':
        return {'tra_loi': f'Mình chưa thấy ghi nhận bài nào do {name_of(a)} sáng tác.', 'cong_cu': 'quan_he', 'mau': True,
                'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}, 'thuc_the': [{'id': a, 'name': name_of(a)}]}
    more = []
    if typ == 'BAI_HAT' and rel != 'sang_tac_bai':
        has = {DLG.strip_accents(DLG.canon(name_of(r['s']))) for r in rs}
        hc_ = GQ.graph_query([(a, 'chu_the')], 'hat_cung', ghi=False)
        line_hc = [{'b': e['p']['bai'], 'y': r['id'], 'nam': e['p'].get('nam_phat_hanh') or e['p'].get('nam_bieu_dien') or e['p'].get('nam')} for r in hc_['ket_qua'] for e in r['canh'] if (e['p'] or {}).get('bai')]
        for r in line_hc:
            for b_ in re.split('\\s*;\\s*|\\s+/\\s+', str(r['b'])):
                k_ = DLG.strip_accents(DLG.canon(b_))
                if k_ and k_ not in has:
                    has.add(k_)
                    more.append((b_.strip(' «»"'), r['y'], r['nam']))
    dv = 'bài hát và album' if len(type_) > 1 else UNIT_TYPE.get(typ, 'tác phẩm')
    if not rs and not more:
        other = D['q']("MATCH (x:Entity {node_id:$a})-[:TRINH_BAY|SANG_TAC_BAI|BIEU_DIEN]->(s:Entity) WHERE s.type <> $l RETURN s.type AS t, count(DISTINCT s) AS n", a=a, l=typ) or []
        more = '; '.join(f"{r['n']} {UNIT_TYPE.get(r['t'], 'tác phẩm')}" for r in other if r['n'])
        return {'tra_loi': FS.none(f'danh sách {dv} riêng của {name_of(a)}') + (f' Mình chỉ có {more} (bạn có thể hỏi riêng về {"album" if typ != "ALBUM" else "bài hát"}).' if more else ''), 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'ids': [], 'so': 0}, 'thuc_the': [{'id': a, 'name': name_of(a)}]}
    if rel == 'viet_cho':
        kq_ = GQ.graph_query([(a, 'chu_the')], arc={'SANG_TAC_BAI': '>'}, goal_type=type_, only_ids=[r['s'] for r in rs[:40]])
    else:
        kq_ = GQ.graph_query([(a, 'chu_the')], arc={'TRINH_BAY': '>', 'SANG_TAC_BAI': '>', 'SAN_XUAT': '>', 'BIEU_DIEN': '>'}, goal_type=type_, only_ids=[r['s'] for r in rs[:40]])
    if more:
        GQ.graph_query([(a, 'chu_the')], 'hat_cung', only_ids=list(dict.fromkeys(y_ for _, y_, _ in more))[:20])
    if tally:
        num_albums = sum(1 for r in rs if D['node'].get(r['s'], {}).get('type') == 'ALBUM')
        count_ = ' và '.join(x for x in ((f'{len(rs) - num_albums + len(more)} bài hát' if len(rs) - num_albums + len(more) else ''), (f'{num_albums} album' if num_albums else '')) if x)
        return {'tra_loi': f'{name_of(a)} có {count_}.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [r['s'] for r in rs], 'so': len(rs) + len(more)}, 'thuc_the': [{'id': a, 'name': name_of(a)}]}
    role = {'TRINH_BAY': 'trình bày', 'SANG_TAC_BAI': 'sáng tác', 'SAN_XUAT': 'sản xuất', 'BIEU_DIEN': 'biểu diễn'}

    def line_(r):
        contract = [role[t] for t in ('SANG_TAC_BAI', 'TRINH_BAY', 'BIEU_DIEN', 'SAN_XUAT') if t in r['ts']]
        ct = [FS.join_words(contract)] if len(contract) > 1 or rel == 'viet_cho' else []
        if FS.years(r['nam']):
            ct.append(FS.years(r['nam']))
        return name_of(r['s']) + (f' ({", ".join(ct)})' if ct else '')
    rs.sort(key=lambda r: (not re.match(r'[a-z]{2}:', str(r['s'])),  # node có trang wiki (vi:<page_id> / en:<QID>) trước nút phụ
             -(D['node'].get(r['s'], {}).get('pr') or 0)))
    type_s = {r['s']: D['node'].get(r['s'], {}).get('type') for r in rs}
    song_ = [line_(r) for r in rs if type_s[r['s']] not in ('ALBUM', 'TIET_MUC')] + [f'{b_} (hát cùng {name_of(y_)}' + (f', {FS.years(year_)}' if FS.years(year_) else '') + ')' for b_, y_, year_ in more]
    alb_ = [line_(r) for r in rs if type_s[r['s']] == 'ALBUM']
    act_ = [line_(r) for r in rs if type_s[r['s']] == 'TIET_MUC']
    MAX = 30
    portion, opening = [], []
    for name_, ds_, dv_ in (('Bài hát', song_, 'bài hát'), ('Album', alb_, 'album'), ('Tiết mục', act_, 'tiết mục')):
        if ds_:
            opening.append(f'{len(ds_)} {dv_}')
            portion.append(FS.list_block(name_ + (f' (nổi bật nhất {MAX} / {len(ds_)})' if len(ds_) > MAX else ''), ds_[:MAX]))
    tl = f'{name_of(a)} có ' + ' và '.join(opening) + '.\n\n' + '\n\n'.join(portion)
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [r['s'] for r in rs]}, 'thuc_the': [{'id': a, 'name': name_of(a)}]}
MAX_FILTER = 20

def filter_tier1(rb, sentence=''):
    from app.nlu import constraint_matcher as CM
    from app.nlu import question_frame as QF
    rb = {**{k: v for k, v in (rb or {}).items() if v not in (None, '', [])}, **QF.filter_conditions(sentence or '')}
    type_key = {'nguoi': ['NGUOI'], 'nhom': ['NHOM_NHAC'], 'bai_hat': ['BAI_HAT'], 'album': ['ALBUM']}
    typ = type_key.get(str(rb.get('loai') or ''), ['NGUOI', 'NHOM_NHAC'])
    ts, description = {'loai': typ}, []
    if rb.get('ten_chua'):
        description.append(f'tên «{rb["ten_chua"]}»')
    if rb.get('ho'):
        description.append(f'họ «{rb["ho"]}»')
    from app.retrieval import catalog_query as CQ_
    m_sinh_ = re.search(r'(?i)(?<!\w)sinh(?!\w)', sentence or '') if DOM.INTL else None
    # chỉ các cận năm thuộc mệnh đề «sinh …» (ngay sau chữ «sinh», không vượt dấu phẩy / «và»), không lấy cận của mệnh đề khác
    rng_ = [(op_, y_) for op_, y_, pos_ in CQ_.year_bounds(sentence or '')
            if m_sinh_ and pos_ >= m_sinh_.end() and not re.search(r'[,;]|(?<!\w)(?:và|nhưng|còn)(?!\w)', (sentence or '')[m_sinh_.end():pos_])] if m_sinh_ else []
    if rng_:
        # «sinh sau năm 2000», «sinh từ 1990 đến 1995»: so năm sinh theo mọi cận, không so chuỗi
        ts['nam_so'] = rng_
        description.append('sinh ' + CQ_.bounds_text(rng_))
    elif rb.get('nam_sinh'):
        ts['nam'] = str(rb['nam_sinh'])[:4]
        description.append(f'sinh năm {ts["nam"]}')
    if rb.get('nam_mat'):
        ts['nam_mat'] = str(rb['nam_mat'])[:4]
        description.append(f'mất năm {ts["nam_mat"]}')
    if rb.get('nam_hoat_dong'):
        ts['nam_hoat_dong'] = str(rb['nam_hoat_dong'])[:4]
        description.append(f'bắt đầu hoạt động năm {ts["nam_hoat_dong"]}')
    if rb.get('que'):
        ts['que'] = str(rb['que'])
        description.append(f'quê / nơi sinh {rb["que"]}')
    genre = CM.genre_in_text(sentence or '')
    for k_ in ('nghe', 'loai', 'dong_nhac'):
        v_ = rb.get(k_)
        if not v_ or (k_ == 'loai' and str(v_) in type_key):
            continue
        lk = CM.link_value(v_, ('nghe', 'dong_nhac'))
        if lk:
            from app.nlu import rule_trace as RT
            RT.hit('6.1', note=lk.get('loai'))
        if lk and lk['loai'] == 'nghe' and 'nghe' not in ts:
            ts['nghe'] = lk['nhan']
            description.append(f'nghề {lk["nhan"]}')
        elif lk and lk['loai'] == 'dong_nhac' and not genre:
            genre = lk
    for w_ in re.findall(r'(?i)(?<!\w)(ca sĩ|nhạc sĩ|rapper|nhà sản xuất)(?!\w)', sentence or '')[:1]:
        if 'nghe' not in ts and rb.get('loai') not in ('nhom',):
            ts['nghe'] = w_.lower()
            description.append(f'nghề {w_.lower()}')
    genre_ids = None
    if genre:
        genre_ids = {r['n'] for r in D['q']('MATCH (n:Entity)-[:THUOC_DONG_NHAC]->(g:Entity {node_id:$g}) RETURN n.node_id AS n', g=genre['id']) or []}
        description.append(f'thuộc dòng nhạc {genre["nhan"]}')
    if rb.get('cong_ty'):
        ts['ct'] = DLG.strip_accents(str(rb['cong_ty']).lower())
        description.append(f'thuộc {rb["cong_ty"]}')
    if not description:
        return {'tra_loi': 'Bạn muốn lọc theo điều kiện nào (tên, năm sinh, năm mất, quê, nghề, dòng nhạc, công ty)?', 'cong_cu': 'lam_ro', 'mau': True}
    rows = D['q']('MATCH (n:Entity) WHERE n.type IN $loai RETURN n.node_id AS id, n.name AS name, n.tt_ngay_sinh AS ns, n.tt_ngay_mat AS nm, n.tt_nam_hoat_dong AS hd, n.tt_noi_sinh AS noi, '
                  'n.tt_que_the_loai AS que, n.tt_que_quan AS qq, n.tt_nghe_nghiep AS nghe, coalesce(n.pagerank, 0) AS pr', loai=typ) or []
    ct_ids = None
    if rb.get('cong_ty'):
        ct_ids = {r['n'] for r in D['q']('MATCH (n:Entity)-[:TRUC_THUOC|CONG_TAC_TAI|THUOC_HANG_DIA]->(c:Entity) RETURN n.node_id AS n, c.name AS c') or [] if ts['ct'] in DLG.strip_accents((r['c'] or '').lower())}

    def ok(r):
        name_ = DLG.canon(DLG.orig(r['name'])).split() or ['']
        match_ = lambda x, w: (DLG.canon(x) == w) if DLG.has_accents(x) else (DLG.strip_accents(DLG.canon(x)) == DLG.strip_accents(w))
        if rb.get('ten_chua') and not match_(str(rb['ten_chua']), name_[-1]):
            return False
        if rb.get('ho') and not match_(str(rb['ho']), name_[0]):
            return False
        if 'nam' in ts and ts['nam'] not in str(r['ns'] or ''):
            return False
        if 'nam_so' in ts:
            ys_ = [int(y) for y in re.findall(r'(?<!\d)(?:1[89]|20)\d\d(?!\d)', str(r['ns'] or ''))][:1]
            if not ys_ or not CQ_.bounds_ok(ys_[0], ts['nam_so']):
                return False
        if 'nam_mat' in ts and ts['nam_mat'] not in str(r['nm'] or ''):
            return False
        if 'nam_hoat_dong' in ts and ts['nam_hoat_dong'] not in str(r['hd'] or '')[:12]:
            return False
        if 'que' in ts and not CM.place_match(ts['que'], (r['noi'], r['que'], r['qq'])):
            return False
        if 'nghe' in ts and not CM.nghe_match(ts['nghe'], r['nghe']):
            return False
        if genre_ids is not None and r['id'] not in genre_ids:
            return False
        if ct_ids is not None and r['id'] not in ct_ids:
            return False
        return True
    kq = sorted((r for r in rows if ok(r) and r['id'] in D['node']), key=lambda r: -r['pr'])
    cond_ = ', '.join(description)
    if not kq:
        return {'tra_loi': f'Mình chưa thấy nghệ sĩ nào có {cond_}.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'ids': [], 'so': 0}}
    if genre:
        record_evidence(arc=[{'s': r['id'], 't': genre['id'], 'rel': 'THUOC_DONG_NHAC'} for r in kq[:MAX_FILTER]], neo=[genre['id']])

    def text_line(r):
        year_ = re.findall('(?:1[89]|20)\\d\\d', str(r['ns'] or ''))
        ph = [p_ for p_ in (str(r['nghe'] or '').split(',')[0].strip().lower(), f'sinh {year_[0]}' if year_ else '') if p_]
        return name_of(r['id']) + (f' ({", ".join(ph)})' if ph else '')
    tl = FS.list_block(f'Có {len(kq)} nghệ sĩ {cond_}' + (f', {MAX_FILTER} người nổi bật nhất' if len(kq) > MAX_FILTER else ''), [text_line(r) for r in kq[:MAX_FILTER]])
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [r['id'] for r in kq[:MAX_FILTER]], 'so': len(kq)}, 'thuc_the': []}
REL_GROUP = ['SONG_CA', 'HOP_CA', 'SANG_TAC', 'BIEU_DIEN', 'THAY_TRO', 'SAN_XUAT', 'NGUOI_THAN', 'THANH_VIEN']

def group_tier1(members):
    kq = GQ.graph_query([(m, 'thanh_vien') for m in members], arc={t: '~' for t in ('SONG_CA', 'HOP_CA', 'SANG_TAC', 'THAY_TRO', 'SAN_XUAT')})
    tt = [r for r in kq['truc_tiep'] if r['rel'] in REL_GROUP]
    is_direct = list(dict.fromkeys(FS.edge(r['s'], {'t': r['rel'], 'ra': True, 'p': r['p']}, r['t']).rstrip('.') for r in tt))
    rows = [r for r in kq['tap'] if len(r['xs']) >= 2][:12]
    name_member = FS.join_names(members)
    out = []
    out.append(FS.list_block(f'Quan hệ trực tiếp giữa {name_member}', is_direct[:10]) if is_direct else f'Mình chưa thấy ghi nhận quan hệ trực tiếp nào giữa {name_member}.')
    if rows:
        out.append(FS.list_block('Những người cùng hợp tác với từ hai người trong nhóm', [f'{name_of(r["c"])}: với {FS.join_names([i for i in members if i in r["xs"]])}' for r in rows]))
    return {'tra_loi': '\n\n'.join(out), 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': bool(is_direct or rows), 'ids': [r['c'] for r in rows]}, 'thuc_the': [{'id': i, 'name': name_of(i)} for i in members]}
RE_GENERIC_SENTENCE = re.compile('(?i)(?<!\\w)(?:có bao nhiêu|bao nhiêu|mấy|những ai|ai|nghệ sĩ nào|ca sĩ nào|nhạc sĩ nào|nhóm nào|bài nào|những bài|liệt kê|top|nhiều nhất|ít nhất|đầu tiên)(?!\\w)')

def unresolved_names(sentence):
    done = {DLG.strip_accents(t) for m in NR.recognize(sentence) for t in DLG.canon(m['span']).split()}
    ws = re.findall('[\\w\\-\\.]+', sentence or '')
    out = []
    for k, w in enumerate(ws):
        c = DLG.canon(w)
        if not c or DLG.strip_accents(c) in done or c in DLG.STOP or c.isdigit():
            continue
        mix_between = k > 0 and w[:1].isupper() and not ws[k - 1].endswith(('.', '?', '!'))
        mix_times = any(ch.isupper() for ch in w[1:]) and any(ch.islower() for ch in w)
        if (mix_between or mix_times) and not DLG.is_common_word(c):
            out.append(w)
    return out

def cap_runs(text):
    """[(vị trí, cụm)] các cụm từ viết hoa liên tiếp (chữ cái đầu là chữ hoa theo Unicode – đúng cả chữ Việt có dấu)."""
    out, cur, start = [], [], None
    for m in re.finditer(r'[\w\-\.]+', text or ''):
        w = m.group(0)
        if w[:1].isupper() and (not cur or text[prev_end:m.start()].strip() == ''):
            if not cur:
                start = m.start()
            cur.append(w)
        else:
            if cur:
                out.append((start, ' '.join(cur)))
            cur = [w] if w[:1].isupper() else []
            start = m.start() if cur else None
        prev_end = m.end()
    if cur:
        out.append((start, ' '.join(cur)))
    return out


def _name_run(text, words):
    """Cụm tên đầy đủ trong câu chứa các từ chưa nhận ra (gồm cả từ viết hoa đứng đầu câu: «Sơn Tùng M-TP»)."""
    runs = [r for _, r in cap_runs(text)]
    hit = [r for r in runs if any(w in r.split() for w in words)]
    return ', '.join(dict.fromkeys(hit)) or ' '.join(words)


def unknown_caps(text):
    """Từ viết hoa (kể cả đầu câu: «Messi sinh năm nào») không khớp tên nào và không phải từ thường / từ hỏi."""
    done = ' '.join(DLG.strip_accents(DLG.canon(m['span'])) for m in NR.recognize(text or ''))
    out = []
    for _, run in cap_runs(text):
        for w in run.split():
            c = DLG.canon(w)
            if c and c not in DLG.STOP and not DLG.is_common_word(c) and DLG.strip_accents(c) not in done.split():
                out.append(w)
    return out


def unknown_name_answer(names, text=''):
    return {'tra_loi': f'«{_name_run(text, names)}» nằm ngoài phạm vi tra cứu của mình: mình chỉ tra cứu nhạc sĩ, ca sĩ, nhóm nhạc quốc tế. ' + DLG.SCOPE,
            'cong_cu': 'ngoai_pham_vi', 'via': 'ten_ngoai'}


def out_of_domain_names(text):
    """Đồ thị quốc tế: câu nêu một cụm tên riêng viết bằng chữ Việt có dấu riêng (ă â đ ê ô ơ ư, dấu thanh Việt) mà không khớp nút nào
    («Sơn Tùng M-TP», «Mỹ Tâm», «Đen Vâu») = nghệ sĩ Việt, ngoài phạm vi: trả câu phạm vi, không gợi ý tên gần giống (Binz → Bono).
    Cụm viết hoa ≥ 2 từ (hoặc 1 từ không đứng đầu câu) để chữ đầu câu («Những …») không bị tính."""
    done = ' '.join(DLG.strip_accents(DLG.canon(m['span'])) for m in NR.recognize(text or ''))
    vi_ = []
    from app.nlu import type_nouns as TN_
    domain_ = set(query_vocab()) | {w for ws in TN_.LEX.values() for x in ws for w in DLG.canon(x).split()}
    for pos_, run in cap_runs(text):
        toks = run.split()
        # chỉ tính các tiếng chữ Việt KHÔNG phải từ của chính miền hỏi (giải, nhạc, ban, hãng, năm …): «Giải Grammy» là tên giải, không phải tên
        # người; tiếng đầu câu viết hoa vì là đầu câu thì cũng phải qua bộ lọc này
        vi_toks = [w for w in toks if DLG.RE_VI_ONLY.search(w) and DLG.canon(w) not in domain_ and DLG.strip_accents(DLG.canon(w)) not in domain_]
        if not vi_toks or (len(toks) < 2 and (pos_ == 0 or DLG.is_common_word(DLG.canon(run)))):
            continue
        if DLG.strip_accents(DLG.canon(run)) in known_places() or re.search(r'(?i)(?<!\w)(?:ở|tại|sang|đến|tới|về|từ|quê|người)\s*$', (text or '')[:pos_]):
            continue   # địa danh («biểu diễn ở Việt Nam», «quê Hà Nội») không phải tên nghệ sĩ
        if DLG.strip_accents(DLG.canon(run)) in done or any(DLG.strip_accents(DLG.canon(t)) in done.split() for t in toks if len(t) > 3):
            continue
        vi_.append(run)
    if not vi_:
        return None
    return {'tra_loi': f'«{", ".join(vi_)}» có vẻ là nghệ sĩ Việt Nam, nằm ngoài phạm vi tra cứu của mình (chỉ gồm nhạc sĩ, ca sĩ, nhóm nhạc quốc tế). ' + DLG.SCOPE,
            'cong_cu': 'ngoai_pham_vi', 'via': 'ten_viet'}


def no_subject_question(x, q, st):
    sentence = x.get('cau') or q
    name_val = unresolved_names(sentence)
    if name_val:
        return f'Mình chưa nhận ra «{" ".join(name_val)}». Bạn ghi rõ tên đầy đủ (có dấu) của nghệ sĩ / bài hát giúp mình nhé.'
    if x.get('tham_chieu'):
        return 'Mình chưa rõ bạn đang nói tới ai. Bạn nêu tên người / bài hát giúp mình nhé.'
    if not RE_GENERIC_SENTENCE.search(sentence):
        return 'Mình chưa rõ bạn đang hỏi về ai. Bạn nêu tên nghệ sĩ / bài hát giúp mình nhé.'
    return None
ROLE_SUBJ = {'giam_khao': 'giám khảo', 'hlv': 'huấn luyện viên (HLV)', 'thi_sinh': 'thí sinh', 'co_van': 'cố vấn', 'dan_chuong_trinh': 'dẫn chương trình'}

def contest_roles_tier1(a):
    rs = D['q']('MATCH (x:Entity {node_id:$a})-[e:THAM_GIA_CUOC_THI]->(c:Entity) RETURN c.node_id AS c, e.vai_tro AS v, e.mua AS m', a=a) or []
    dg = {r['c']: r for r in D['q']('MATCH (x:Entity {node_id:$a})-[e:DAT_GIAI_CUOC_THI]->(c:Entity) RETURN c.node_id AS c, e.thu_hang AS h, e.mua AS m', a=a) or []}
    theo = {}
    for r in rs:
        k = (ROLE_SUBJ.get(r['v'] or '', (r['v'] or 'tham gia').replace('_', ' ')), r['c'])
        theo.setdefault(k, set()).update((str(x) for x in r['m'] or []))
    if not theo:
        return {'tra_loi': f'Phần vai trò ở các cuộc thi của {name_of(a)} mình chưa có thông tin.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}, 'thuc_the': [{'id': a, 'name': name_of(a)}]}
    from app.nlu.relation_meaning import RANK
    text_line = []
    for (role, c), season in sorted(theo.items(), key=lambda kv: (kv[0][0] != 'huấn luyện viên (HLV)', kv[0][0] != 'giám khảo', kv[0][0])):
        ms = sorted(season, key=lambda x: int(x) if x.isdigit() else 99)
        h = dg.get(c)
        text_line.append(f'• {role} {name_of(c)}' + (f' (mùa {', '.join(ms)})' if ms else '') + (f' – {RANK.get(h['h'], h['h'])}' if h and h.get('h') else ''))
    return {'tra_loi': f'{name_of(a)} từng tham gia các cuộc thi với vai trò:\n' + '\n'.join(text_line), 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [c for _, c in theo]}, 'thuc_the': [{'id': a, 'name': name_of(a)}]}
_LEX_D = {}

def relation_keywords(rel):
    if not _LEX_D:
        for k, p in DLG.LEX:
            _LEX_D[k] = _LEX_D[k] + '|' + p if k in _LEX_D else p
    return _LEX_D.get(rel)
def _first_name_in(t):
    m = re.search('(?m)^\\s*•\\s*([^(«\\n]+)', t or '')
    return (m.group(1) if m else (t or '').split('.')[0]).strip()[:60]
RE_NOT_YET_ATTR = re.compile('(?i)chưa có thông tin|chưa thấy ghi nhận|chưa biết')

def is_extra_intent(x, r_, q):
    p = relation_keywords(x.get('relation'))
    if not p or x.get('type') in ('intro', 'quan_he') or x.get('relation') in ('gioi_thieu',) or (r_ or {}).get('mau'):
        return False
    try:
        has_stats = re.search(p, (x.get('cau') or q).lower()) or re.search(p, q.lower())
    except re.error:
        return False
    return not has_stats and bool(RE_NOT_YET_ATTR.search((r_ or {}).get('tra_loi') or ''))
RE_OTHER_MORE = re.compile(r'(?i)(?<!\w)(?:(?:ai|người|nghệ sĩ|nhóm|hãng)(?:\s+\w+)?\s+khác|khác\s+nữa|ai\s+nữa|còn\s+nữa)(?!\w)')
RE_THAT_PERSON = re.compile('(?i)(?<!\\w)(?:người đó|người này|người ấy|họ|anh ấy|chị ấy|cô ấy|ông ấy|bà ấy|bạn ấy)(?!\\w)')
if DOM.INTL:
    RE_THAT_PERSON = re.compile('(?i)(?<!\\w)(?:người đó|người này|người ấy|người kia|người còn lại|họ|anh ấy|chị ấy|cô ấy|ông ấy|bà ấy|bạn ấy|anh ta|cô ta|chị ta|ông ta|bà ta|hắn)(?!\\w)')

def _max_year(v):
    m = re.findall('(?:19|20)\\d\\d', str(v or ''))
    return max((int(x) for x in m)) if m else None

def activity_tier1(a):
    tt = (D.get('TT') or {}).get(a) or {}
    rs = D['q']("MATCH (x:Entity {node_id:$a})-[e]-(y:Entity) WHERE type(e) IN ['TRINH_BAY','SONG_CA','HOP_CA','SANG_TAC','SANG_TAC_BAI','DOAT_GIAI','BIEU_DIEN'] RETURN type(e) AS t, startNode(e) = x AS ra, y.node_id AS b, properties(e) AS p", a=a) or []
    good = None
    for r in rs:
        p = r['p'] or {}
        n = max([x for x in (_max_year(p.get('nam_phat_hanh')), _max_year(p.get('nam')), _max_year(p.get('nam_bieu_dien')), _max_year(p.get('nam_phat_hanh_bai'))) if x] or [0])
        if n and (not good or n > good[0]):
            good = (n, r)
    sentence = [f'Theo những gì mình biết tới nay, {name_of(a)}']
    if tt.get('nam_hoat_dong'):
        sentence[0] += f' hoạt động từ {str(tt['nam_hoat_dong']).strip()}'
    if good:
        n, r = good
        c, v = edge_sentence(a, r, r['b'])
        sentence.append(f'hoạt động gần nhất mình biết là năm {n}: {c} {v}')
    if len(sentence) == 1 and (not tt.get('nam_hoat_dong')):
        return {'tra_loi': f'Phần hoạt động hiện nay của {name_of(a)} mình chưa có thông tin.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}, 'thuc_the': [{'id': a, 'name': name_of(a)}]}
    return {'tra_loi': '; '.join(sentence) + '.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [a]}, 'thuc_the': [{'id': a, 'name': name_of(a)}]}
RE_MOST = re.compile('(?i)(?<!\\w)(?:nổi tiếng nhất|nhiều nhất|hay nhất|nổi bật nhất|được biết đến nhiều nhất|thành công nhất|nhất)(?!\\w)')
RE_COMPARE = re.compile('(?i)so sánh|(?<!\\w)(?:nhiều|ít|cao|sớm|lâu|trẻ|lớn|già)(?!\\w)[^?.,;]{0,40}?(?<!\\w)hơn(?!\\w)')

def _count_wins(p):
    try:
        l = json.loads(p.get('lan_json') or '[]')
        if l:
            return (len(l), sorted({str(x.get('nam')) for x in l if x.get('nam')}))
    except Exception:
        pass
    n = p.get('nam') or []
    n = n if isinstance(n, list) else [n]
    return (max(1, len(n)), sorted((str(x) for x in n if x)))

def compare_tier1(person, award, rel):
    tally = []
    for i in person:
        if award:
            rs = D['q']('MATCH (x:Entity {node_id:$a})-[e:DOAT_GIAI]->(g:Entity {node_id:$g}) RETURN properties(e) AS p', a=i, g=award) or []
            n, year = _count_wins(rs[0]['p']) if rs else (0, [])
            tally.append((i, n, f'{', '.join(year)}' if year else ''))
        else:
            typ = {'giai': 'DOAT_GIAI', 'hoc_tro': 'THAY_TRO', 'hat_cung': 'SONG_CA', 'sang_tac_bai': 'SANG_TAC_BAI', 'viet_cho': 'SANG_TAC', 'tac_pham': 'TRINH_BAY'}.get(rel)
            if not typ:
                return None
            n = (D['q'](f'MATCH (x:Entity {{node_id:$a}})-[e:{typ}]-(y) RETURN count(DISTINCT y) AS c', a=i) or [{'c': 0}])[0]['c']
            tally.append((i, n, ''))
    if len(tally) < 2:
        return None
    thing = f'đoạt {name_of(award)}' if award else {'giai': 'đoạt giải', 'hoc_tro': 'có học trò', 'hat_cung': 'song ca với người khác', 'sang_tac_bai': 'sáng tác bài', 'viet_cho': 'viết bài cho người khác', 'tac_pham': 'trình bày bài'}.get(rel, '')
    clean = 'lần' if award or rel == 'giai' else 'người' if rel in ('hoc_tro', 'hat_cung') else 'bài'
    only = '; '.join((f'{name_of(i)}: {n} {clean}' + (f' ({year})' if year else '') for i, n, year in tally))
    count_s = sorted(tally, key=lambda x: -x[1])
    if count_s[0][1] == count_s[1][1]:
        kl = f'Hai bên bằng nhau: mỗi người {thing} {count_s[0][1]} {clean}.' if len(tally) == 2 else f'Bằng nhau ở mức {count_s[0][1]} {clean}.'
    else:
        kl = f'{name_of(count_s[0][0])} {thing} nhiều hơn: {count_s[0][1]} so với {count_s[1][1]} {clean}.'
    return {'tra_loi': f'{kl} Cụ thể – {only}.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [count_s[0][0]]}, 'thuc_the': [{'id': i, 'name': name_of(i)} for i in person]}

def superlative_tier1(a, rel):
    X = name_of(a)
    if rel in ('viet_cho', 'sang_tac_bai', 'tac_pham', 'nguoi_hat', 'noi_bat', 'tieu_su', None):
        theo = {}
        for r in D['q']("MATCH (x:Entity {node_id:$a})-[e:SANG_TAC]->(y:Entity) WHERE coalesce(e.bai,'') <> '' RETURN e.bai AS b, y.node_id AS y", a=a) or []:
            theo.setdefault(DLG.orig(r['b']).strip().lower(), [DLG.orig(r['b']).strip(), set()])[1].add(r['y'])
        for r in D['q']("MATCH (x:Entity {node_id:$a})-[:SANG_TAC_BAI|TRINH_BAY]->(s:Entity) WHERE s.type = 'BAI_HAT' OPTIONAL MATCH (s)<-[:TRINH_BAY]-(p:Entity) RETURN s.name AS b, collect(DISTINCT p.node_id) AS ps, COUNT { (s)--() } AS d", a=a) or []:
            k = DLG.orig(r['b']).strip().lower()
            theo.setdefault(k, [DLG.orig(r['b']).strip(), set()])[1].update(r['ps'] or [])
            theo[k].append(r['d'])
        if not theo:
            return None
        best = sorted(theo.values(), key=lambda v: (-len(v[1]), -(v[2] if len(v) > 2 else 0)))[0]
        if len(best[1]) <= 1 and len(theo) > 1:
            return {'tra_loi': f'Mình chưa xếp được bài nổi tiếng nhất của {X}: các bài mình biết đều chỉ có một ca sĩ thể hiện, không có tín hiệu để so.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'ids': []}}
        singers_ = [i for i in best[1] if i in D['node']]
        whole = [name_of(i) for i in singers_[:8]]
        more_ = f' và {len(singers_) - 8} người khác' if len(singers_) > 8 else ''
        return {'tra_loi': f'Tính theo số ca sĩ thể hiện, bài của {X} được nhiều ca sĩ hát nhất là «{best[0]}» ({len(singers_)} ca sĩ' + (f': {', '.join(whole)}{more_}' if whole else '') + ').', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': singers_[:8]}}
    if rel == 'tac_gia':
        songs = {}
        for r in D['q']("MATCH (y:Entity)-[e:SANG_TAC]->(x:Entity {node_id:$a}) WHERE y.type IN ['NGUOI','NHOM_NHAC'] RETURN y.node_id AS y, collect(coalesce(e.bai, '')) AS bs", a=a) or []:
            for b_ in r['bs']:
                for t_ in re.split('\\s*[,;]\\s*', b_ or ''):
                    if t_.strip():
                        songs.setdefault(r['y'], set()).add(DLG.strip_accents(DLG.orig(t_)).strip().lower())
                songs.setdefault(r['y'], set())
        for r in D['q']("MATCH (y:Entity)-[:SANG_TAC_BAI]->(s:Entity {type:'BAI_HAT'})<-[:TRINH_BAY]-(x:Entity {node_id:$a}) WHERE y <> x AND y.type IN ['NGUOI','NHOM_NHAC'] RETURN y.node_id AS y, collect(DISTINCT s.name) AS bs", a=a) or []:
            songs.setdefault(r['y'], set()).update(DLG.strip_accents(DLG.orig(b_)).strip().lower() for b_ in r['bs'])
        rs = sorted(({'y': y, 'n': max(1, len(v))} for y, v in songs.items() if y in D['node']), key=lambda r: (-r['n'], -D['node'][r['y']].get('pr', 0)))[:3]
    if rel == 'hat_cung':
        rs = D['q']('MATCH (x:Entity {node_id:$a})-[e:SONG_CA|HOP_CA]-(y:Entity) RETURN y.node_id AS y, count(DISTINCT coalesce(e.bai, id(e))) AS n ORDER BY n DESC LIMIT 3', a=a) or []
    if rel in ('tac_gia', 'hat_cung'):
        if not rs:
            return None
        if len(rs) > 1 and rs[0]['n'] == rs[1]['n']:
            ngang = [name_of(r['y']) for r in rs if r['n'] == rs[0]['n']]
            return {'tra_loi': f'Tính theo số bài mình ghi nhận được thì không có ai nổi trội. {' và '.join(ngang)} ngang nhau, mỗi người {('viết cho' if rel == 'tac_gia' else 'hát chung với')} {X} {rs[0]['n']} bài.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [r['y'] for r in rs if r['n'] == rs[0]['n']]}}
        tc = f'viết nhiều bài nhất cho {X}' if rel == 'tac_gia' else f'hát chung với {X} nhiều bài nhất'
        rest = '; '.join(f'{name_of(r["y"])} {r["n"]} bài' for r in rs[1:])
        return {'tra_loi': f'Tính theo số bài mình ghi nhận được, người {tc} là {name_of(rs[0]['y'])} ({rs[0]['n']} bài)' + (f'; tiếp theo là {rest}' if rest else '') + '.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [rs[0]['y']]}}
    return None
_SEASON_YEAR = {}
RANK_ASK = [('quan_quan', 'quán quân|vô địch|giải nhất|người thắng|chiến thắng'), ('a_quan', 'á quân|giải nhì'), ('hang_ba', 'hạng ba|giải ba|quý quân')]

def year_season_map(c):
    if c in _SEASON_YEAR:
        return _SEASON_YEAR[c]
    table = {}
    for r in D['q']('MATCH (x:Entity)-[e:DAT_GIAI_CUOC_THI|THAM_GIA_CUOC_THI]->(c:Entity {node_id:$c}) RETURN e.mua AS m, e.lan_json AS l, type(e) AS t', c=c) or []:
        season = [str(x) for x in r['m'] or []]
        try:
            times = json.loads(r['l'] or '[]')
        except Exception:
            times = []
        for x in times:
            year = x.get('nam') or _max_year(x.get('hang_muc'))
            m_ = re.search('mùa(?: thứ)?\\s*(\\d+)', str(x.get('hang_muc') or ''))
            season_x = m_.group(1) if m_ else season[0] if len(season) == 1 else None
            if year and season_x:
                table.setdefault(str(year), set()).add(season_x)
    _SEASON_YEAR[c] = {n: sorted(m) for n, m in table.items()}
    try:
        f = Path(__file__).resolve().parent.parent / 'data' / 'nam_mua_cuoc_thi.json'
        old = json.load(open(f)) if f.exists() else {}
        old[c] = {'ten': name_of(c), 'nam_mua': _SEASON_YEAR[c]}
        json.dump(old, open(f, 'w'), ensure_ascii=False, indent=1)
    except Exception:
        pass
    return _SEASON_YEAR[c]

def contest_rank_tier1(c, sentence, rb):
    rank = rb.get('hang') or next((k for k, p in RANK_ASK if re.search(p, sentence or '', re.I)), None)
    if not rank:
        return None
    year = str(rb.get('nam') or _max_year(sentence) or '') or None
    m_ = re.search('mùa\\s*(\\d+)', sentence or '')
    season = set([str(rb.get('mua'))] if rb.get('mua') else [m_.group(1)] if m_ else year_season_map(c).get(year, []) if year else [])
    rs = D['q']('MATCH (x:Entity)-[e:DAT_GIAI_CUOC_THI]->(c:Entity {node_id:$c}) RETURN x.node_id AS x, e.thu_hang AS h, e.mua AS m, e.lan_json AS l', c=c) or []

    def union(r):
        ms = {str(v) for v in r['m'] or []}
        try:
            ns = {str(x.get('nam')) for x in json.loads(r['l'] or '[]') if x.get('nam')}
        except Exception:
            ns = set()
        return not season and (not year) or bool(ms & season) or (year in ns if year else False)
    from app.nlu.relation_meaning import RANK
    inside = [r for r in rs if union(r)]
    use = [r for r in inside if r['h'] == rank]
    name_season = (f'mùa {', '.join(sorted(season))}' if season else '') + (f' (năm {year})' if year else '')
    label = RANK.get(rank, rank)
    if use:
        ds = [name_of(r['x']) for r in use]
        return {'tra_loi': f'{label.capitalize()} {name_of(c)} {name_season.strip()} là {', '.join(ds)}.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': [r['x'] for r in use]}, 'thuc_the': [{'id': c, 'name': name_of(c)}]}
    other = [f'{RANK.get(r['h'], r['h'])} là {name_of(r['x'])}' for r in inside if r['h']]
    return {'tra_loi': f'Phần {label} {name_of(c)} {name_season.strip()} mình chưa có thông tin.' + (f' Mùa này mình chỉ biết {'; '.join(other)}.' if other else ''), 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}, 'thuc_the': [{'id': c, 'name': name_of(c)}]}
GROUP_HOMETOWN = ('noi_sinh', 'que_quan', 'que_the_loai')

DATE_FIELD_LABEL = {'phat_hanh': 'phát hành', 'ngay_sinh': 'sinh', 'ngay_mat': 'mất', 'nam_hoat_dong': 'bắt đầu hoạt động'}


def profile_sentences(i, gt):
    if ANS_TYPE.get() == 'NAM' and gt and not any(f in GROUP_HOMETOWN for f in gt):
        from app.nlu import rule_trace as RT
        RT.hit('6.8')
        dated_ = {f: v for f, v in gt.items() if v and re.search(r'(?<!\d)(?:1[89]|20)\d\d(?!\d)', str(v))}
        if not dated_:
            lab_ = next((DATE_FIELD_LABEL[f] for f in gt if f in DATE_FIELD_LABEL), '')
            return f'Mình chưa có ghi nhận năm {lab_} của {_address(i)}.'.replace('năm  của', 'năm của')
        gt = dated_
    out, hometown = ([], [])
    for f, v in gt.items():
        if not v:
            continue
        if f in GROUP_HOMETOWN:
            for p in re.split('[;]\\s*', str(v)):
                p = p.strip(' .')
                if p and (not any((DLG.strip_accents(p.lower()) in DLG.strip_accents(x.lower()) or DLG.strip_accents(x.lower()) in DLG.strip_accents(p.lower()) for _, x in hometown))):
                    hometown.append((f, p))
        else:
            out.append(field_sentence(i, f, v))
    if hometown:
        sinh = [p for f, p in hometown if f == 'noi_sinh']
        orig = [p for f, p in hometown if f != 'noi_sinh']
        S = _capitalize(_address(i))
        out.append(f'{S} sinh tại {sinh[0]}' + (f', quê {', '.join(orig)}.' if orig else '.') if sinh else f'{S} quê {', '.join(orig)}.')
    return ' '.join(out)

def kin_tier1(a):
    rs = D['q']('MATCH (x:Entity {node_id:$a})-[e:NGUOI_THAN]-(y:Entity) RETURN y.node_id AS b, startNode(e) = x AS ra, properties(e) AS p', a=a) or []
    sentence = [f'{name_of(r['b'])} là {kin_role(r['b'], a, r['p'])} của {name_of(a)}.' for r in rs]
    tt = (D.get('TT') or {}).get(a) or {}
    for f in ('vo_chong', 'con', 'cha_me', 'nguoi_than'):
        if tt.get(f):
            sentence.append(field_sentence(a, f, tt[f]))
    if sentence:
        return {'tra_loi': ' '.join(dict.fromkeys(sentence)), 'cong_cu': 'quan_he', 'dap_an': {'co': True, 'ids': [r['b'] for r in rs]}, 'mau': True, 'thuc_the': [{'id': a, 'name': name_of(a)}]}
    return {'tra_loi': f'Mình chưa thấy ghi nhận {name_of(a)} có anh chị em hay người thân nào trong giới nghệ sĩ.', 'cong_cu': 'quan_he', 'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}, 'mau': True, 'thuc_the': [{'id': a, 'name': name_of(a)}]}

def is_pair(x):
    if not x.get('subject') or not x.get('object'):
        return False
    if x['type'] == 'quan_he':
        return True
    nn = ('NGUOI', 'NHOM_NHAC')
    if x['type'] == 'compare':
        return (D['node'].get(x['subject'], {}).get('type') in nn) and (D['node'].get(x['object'], {}).get('type') in nn)
    return x['type'] == 'yes_no' and x.get('relation') in DLG.MEANING and (D['node'].get(x['subject'], {}).get('type') in nn) and (D['node'].get(x['object'], {}).get('type') in nn)

def relation_tier1(a, b):
    rs = [r for r in D['q']('MATCH (x:Entity {node_id:$a})-[e]-(y:Entity {node_id:$b}) RETURN type(e) AS t, startNode(e) = x AS ra, properties(e) AS p', a=a, b=b) or [] if not GQ.weak_edge({'rel': r['t'], 'p': r['p']})]
    sentence = []
    for r in rs:
        x, y = (a, b) if r['ra'] else (b, a)
        if r['t'] == 'NGUOI_THAN':
            ct = kin_role(x, y, r['p'])
        else:
            ct = TIERS.edge_details(r['t'], r['p'] or {})
        sentence.append(f'{name_of(x)} {LABEL.get(r['t'], r['t'].lower())} {name_of(y)}' + (f' ({FS.clip(ct, 160)})' if ct else '') + '.')
    sentence = list(dict.fromkeys(sentence))
    tt = [{'id': i, 'name': name_of(i)} for i in (a, b)]
    if sentence:
        return {'tra_loi': ' '.join(sentence[:8]), 'cong_cu': 'quan_he', 'dap_an': {'co': True, 'ids': [b]}, 'thuc_the': tt}
    tl = f'Không, {name_of(a)} và {name_of(b)} không có quan hệ trực tiếp nào.'
    d_ = DLG.shortest_path(a, b)
    if d_ and len(d_) >= 2:
        tl += ' Hai người có liên hệ qua: ' + ' → '.join((f'{x} {LABEL.get(t, t.lower())} {y}' for x, t, y in d_)) + '.'
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'dap_an': {'co': False, 'ids': []}, 'thuc_the': tt}
TYPE_TEMPLATE = ('quan_he', 'yes_no', 'value', 'count')
COMPACT = lambda: os.environ.get('LUONG_GON') == '1'
VIA_TEMPLATE = ('mau_cap', 'mau_phan_doi', 'mau_nhom', 'mau_so_sanh')

def drop_attached_list(tl):
    if re.search('(?i)gián tiếp|điểm chung|liên hệ qua|liên hệ khác|hai người còn liên hệ|chung tác phẩm', tl or ''):
        return tl
    m = re.search('(?s)^(.*?[.!?])\\s*[^.!?\\n]*:\\s*\\n\\s*•.*$', tl or '')
    return m.group(1).strip() if m and len(m.group(1).strip()) >= 15 else tl or ''

def has_tier1_answer(x, r_):
    r_ = r_ or {}
    tl = re.sub('\\*\\*', '', r_.get('tra_loi') or '').strip()
    done = r_.get('dap_an') or {}
    if tl and r_.get('mau'):
        return True
    if not tl or not x.get('subject') or r_.get('cong_cu') in (None, 'lam_ro', 'khong_thay', 'loi', 'gop', 'chuong_trinh'):
        return False
    t = x['type']
    if t == 'quan_he':
        return bool(x.get('object'))
    if t == 'yes_no':
        return isinstance(done.get('co'), bool)
    if t == 'count':
        return isinstance(done.get('so'), int)
    if t == 'value':
        return r_.get('cong_cu') in ('thuoc_tinh', 'thoi_gian') or bool(done.get('gia_tri'))
    return False

def pair_template(sub, rs):
    if not sub or len(sub) != len(rs):
        return None
    out = []
    for x, r_ in zip(sub, rs):
        if x['type'] not in TYPE_TEMPLATE and (not (r_ or {}).get('mau')) or not has_tier1_answer(x, r_):
            return None
        tl = re.sub('\\*\\*', '', r_['tra_loi']).strip()
        gt = (r_.get('dap_an') or {}).get('gia_tri')
        if x['type'] == 'value' and isinstance(gt, dict) and gt:
            try:
                tl = profile_sentences(x['subject'], gt) or tl
            except Exception:
                pass
        out.append(drop_attached_list(tl) if x['type'] in ('yes_no', 'quan_he') else tl)
    return dedupe_paragraphs(out)

def dedupe_paragraphs(parts):
    k = lambda t: re.sub(r'[^\w]+', ' ', DLG.strip_accents((t or '').lower())).replace(' co ', ' ').strip()
    retain, joined, closed = [], '', set()
    for p in (x for part in parts for x in re.split(r'\n\s*\n', part or '') if x.strip()):
        text_line = [d.strip() for d in p.splitlines() if d.strip().startswith('•')]
        if text_line and all(k(d) in closed for d in text_line):
            continue
        if not text_line and k(p) and k(p) in joined:
            continue
        retain.append(p.strip())
        joined += ' ' + k(p)
        closed |= {k(d) for d in text_line}
    return '\n\n'.join(retain)

RE_YES_PICK = re.compile('(?i)^\\W*(?:ừ|ừm|uh|ok|oke|okay|đúng|đúng rồi|phải|phải rồi|chuẩn|có|vâng|dạ|yes)\\b')
RE_PICK_NUM = re.compile('(?i)(?<!\\w)(?:số|thứ|cái|người)?\\s*(1|2|3|một|hai|ba|nhất|đầu tiên)(?!\\w)')
PICK_NUM = {'1': 0, 'một': 0, 'nhất': 0, 'đầu tiên': 0, '2': 1, 'hai': 1, '3': 2, 'ba': 2}
# Đợt T (lỗi H, chỉ quốc tế, cờ CHON_SO_CHAT): số thứ tự bằng CHỮ chỉ là lựa chọn khi có «số / thứ / người / cái» đứng trước hoặc cả
# câu chỉ là con số ấy – «ba» (= bố) trong «Ba anh ấy?», «nhất» trong «… nhiều nhất» không phải «người thứ 3 / thứ nhất»; «có» chỉ là
# đồng ý khi cả câu là từ xác nhận («Có ai khác không» là câu hỏi mới, không phải chọn người đầu).
RE_PICK_NUM_INTL = re.compile('(?i)^\\W*(?:(?:chọn|là|lấy)\\s+)?(?:(?:số|thứ|cái|người)(?:\\s+(?:số|thứ))?\\s*(1|2|3|một|hai|ba|nhất|đầu tiên)|(1|2|3|một|hai|ba|đầu tiên))(?!\\w)\\W*(?:ạ|nhé|nha|đi|nhá)?\\W*$'
                              '|(?<!\\w)(?:(?:số|thứ|cái|người)(?:\\s+(?:số|thứ))?\\s*(1|2|3|một|hai|ba|nhất|đầu tiên)|(1|2|3))(?!\\w)')
RE_YES_ONLY = re.compile('(?i)^\\W*(?:ừ|ừm|uh|ok|oke|okay|đúng|phải|chuẩn|có|vâng|dạ|yes)(?:[\\s,.!]+(?:ừ|ừm|ok|đúng|phải|chuẩn|có|vâng|dạ|ạ|nhé|nha|rồi|đó|đấy|vậy|người đó|người này))*\\W*$')


def _pick_strict():
    return DOM.INTL and os.environ.get('CHON_SO_CHAT', '1') == '1'


def _fuzzy_spans(text, done):
    from app.nlu import name_recognizer as NR_
    covered = ' '.join(DLG.strip_accents(DLG.canon(m['span'])) for m in done)
    words = list(re.finditer('[\\w\\-]+', text))
    for L in (3, 2, 1):
        for i in range(len(words) - L + 1):
            span = text[words[i].start():words[i + L - 1].end()]
            tk = [DLG.canon(w.group(0)) for w in words[i:i + L]]
            if not all(w.group(0)[:1].isupper() or any(c.isupper() for c in w.group(0)[1:]) for w in words[i:i + L]):
                continue
            if any(t in DLG.STOP for t in tk) or (L == 1 and (DLG.is_common_word(tk[0]) or tk[0] in D['full'] or (DOM.INTL and NR_.is_role_noun(tk[0])))):
                continue   # quốc tế: danh từ vai / từ mượn («Idol», «Label») không đem dò tên gần giống
            if f' {DLG.strip_accents(DLG.canon(span))} ' in f' {covered} ':
                continue
            yield span


_PLACES = []


def known_places():
    if not _PLACES:
        got = set()
        for tt in (DLG.D.get('TT') or {}).values():
            for f_ in ('noi_sinh', 'que_quan', 'noi_mat'):
                for v in (tt.get(f_) if isinstance(tt.get(f_), list) else [tt.get(f_)]):
                    for part in re.split(r'[,;()]', str(v or '')):
                        if part.strip():
                            got.add(DLG.strip_accents(DLG.canon(part.strip())))
        _PLACES.append(got)
    return _PLACES[0]


def query_vocab():
    return DLG.query_vocab()


def capital_runs(text):
    vocab = query_vocab()
    runs, cur = [], []
    for mw in re.finditer('[\\w\\-]+', text):
        w = mw.group(0)
        k = DLG.canon(w)
        cand = DLG._outside_vocab(w)
        joined = cur and not re.search(r'[^\s]', text[cur[-1].end():mw.start()])
        if cand and (not cur or joined):
            cur.append(mw)
            continue
        if len(cur) >= 2:
            runs.append(cur)
        cur = [mw] if cand else []
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def fuzzy_fix(text):
    from app.nlu import name_recognizer as NR_
    ms = NR.recognize(text)
    spans_ = [DLG.strip_accents(DLG.canon(m['span'])) for m in ms]
    for toks in capital_runs(text):
        run = text[toks[0].start():toks[-1].end()]
        rk = DLG.strip_accents(DLG.canon(run))
        weak = [m for m in ms if DLG.strip_accents(DLG.canon(m['span'])) == rk and max((sc for _, sc in m['ids']), default=0) < 1.0]
        if rk in spans_ and not weak:
            continue
        if not weak and (NR_.fuzzy_scored(run) or any(f' {rk} ' in f' {sp} ' for sp in spans_)) or any(sc >= 1.0 for _, sc in DLG.candidates(run)) or rk in known_places():
            continue
        inside = weak or [m for m in ms if f' {DLG.strip_accents(DLG.canon(m["span"]))} ' in f' {rk} ' and max((sc for _, sc in m['ids']), default=0) < 1.0]
        if inside:
            from rapidfuzz.distance import Levenshtein as LV_, OSA as OSA_
            # quốc tế: từ dài (≥ 6 chữ) cho phép tới NR.LATIN_MAX_DIST lỗi theo OSA (đảo chữ = 1 lỗi), cùng ngưỡng với dò tên mờ
            # (2 lỗi chỉ cho từ dài ≥ 7 chữ, ngắn hơn giữ 1 lỗi như cũ – không nới gấp đôi cho mọi từ)
            tok_ok = (lambda t, n: (OSA_.distance(t, n) <= (NR_.LATIN_MAX_DIST if len(t) >= 7 else 1))) if DOM.INTL else (lambda t, n: LV_.distance(t, n) <= 1)
            def fits(i):
                syl = DLG.strip_accents(DLG.canon(DLG.orig(D['node'][i]['name']))).split()
                return all(any(n.startswith(t) or (len(t) >= 3 and tok_ok(t, n)) for n in syl) for t in rk.split())
            cands = [i for m_ in inside for i, _ in m_['ids'] if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
            if any(fits(i) for i in cands):
                continue
            run_syl = set(rk.split())
            opts = [i for i in cands if len(run_syl & set(DLG.strip_accents(DLG.canon(DLG.orig(D['node'][i]['name']))).split())) >= 2][:3]
            full_ = run
            from app.nlu import rule_trace as RT
            RT.hit('0.7', note=run)
            return {'hoi': opts, 'span': run} if opts else {'khong_ro': full_}
    ms = [m for m in ms]
    for m in ms:
        if m.get('kieu') == 'mo' and m.get('id') and NR_.is_latin_name(m['id']):
            return {'thay': [(m['span'], DLG.orig(D['node'][m['id']]['name']))]}
    for span in _fuzzy_spans(text, ms):
        sure, opts = NR_.fuzzy_decision(span)
        opts = [i for i in opts if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC') and NR_.is_latin_name(i)]
        if sure and sure in opts:
            return {'thay': [(span, DLG.orig(D['node'][sure]['name']))]}
        if opts:
            return {'hoi': opts[:3], 'span': span}
    return {}


STACK_BEFORE = contextvars.ContextVar('STACK_BEFORE', default=None)


def record_focus(st, cid, sub, ans_ids, ds_ids, r):
    from app.core import focus_stack as FST
    from app.nlu import relation_catalog as CAT_
    vals = [i for i in [(st.get('gia_tri_truoc') or {}).get('cuoc_thi')] if i]
    items = FST.items_for_turn(sub, ans_ids, ds_ids, vals, st.get('luot_so') or 0, lambda i: D['node'].get(i, {}).get('type'), lambda i: DLG.NCTX.GENDER.get(i))
    st['focus_stack'] = FST.push(st.get('focus_stack') or [], items)
    ans_t = set()
    for x in sub or []:
        ans_t |= set(CAT_.ANSWER_TYPE.get(x.get('loai_dap_an') or '', set()))
    ids_ = [i for i in (r.get('dap_an') or {}).get('ids') or [] if i in D['node']]
    if ids_ and not ans_t:
        ans_t = {D['node'][i]['type'] for i in ids_}
    st['loai_dap_an_truoc'] = sorted(ans_t)
    _trace(cid, focus_truoc=STACK_BEFORE.get(), focus_sau=FST.snapshot(st['focus_stack']),
           ke_thua=[{'o': x.get('ke_thua_o'), 'tu_luot': x.get('ke_thua_luot')} for x in sub or [] if x.get('ke_thua')],
           chuoi_tham_chieu=st.get('chuoi_tham_chieu'), loai_dap_an_truoc=st['loai_dap_an_truoc'])


def correct_reference(st, text):
    from app.nlu import question_frame as QF_
    prev = [dict(x) for x in st.get('nlu_truoc') or []]
    turn = st.get('luot_so') or 0
    gg = st.get('giai_gan_nhat') or {}
    old = gg.get('id') if gg.get('luot') == turn - 1 else None
    if not old:
        old = next((x.get('subject') for x in prev if x.get('subject')), None)
    if not old:
        return None
    t_old = D['node'].get(old, {}).get('type')
    named = [i for i in NR.named_ids(text) if i in D['node'] and i != old]
    new = next((i for i in named if D['node'][i]['type'] == t_old), None)
    if not new and gg.get('id') == old:
        new = next((i for i in gg.get('ung_vien') or [] if i != old), None)
    if not new:
        return None
    from app.nlu import khung_o as KO
    for x in prev:
        for k in ('subject', 'object'):
            if x.get(k) == old:
                KO.mo_khoa(x, k, new, 'sua')
        if x.get('thanh_vien'):
            KO.mo_khoa(x, 'thanh_vien', [new if i == old else i for i in x['thanh_vien']], 'sua')
        KO.mo_khoa(x, 'mo_ho', [], 'sua')
        x['thieu_tham_chieu'] = False
        KO.mo_khoa(x, 'dai_tu_hoi', [], 'sua')
    for key, ch in (st.get('chuoi_tham_chieu') or {}).items():
        if ch.get('id') == old:
            ch['id'], ch['luot'] = new, turn
    if gg.get('id') == old:
        st['giai_gan_nhat'] = {**gg, 'id': new, 'luot': turn}
    from app.nlu import rule_trace as RT_
    RT_.hit('B.sua', note=f'{old}->{new}')
    return {'sub': prev, 'ghi': {'cu': old, 'moi': new}}


def _new_question(reply):
    """Câu trả lời khi đang chờ chọn tên là một câu hỏi mới: có vế hỏi riêng và đủ dài (≥5 chữ), không phải chỉ nêu tên / số thứ tự."""
    from app.nlu import question_frame as QF
    return len((reply or '').split()) >= 5 and bool(QF.wh_clauses(reply or ''))


def match_pending(pend, reply):
    if pend.get('ung'):
        got = pick_option(reply, pend['ung'])
        if got:
            return got
    return slot_value(pend, reply) if pend.get('loai') != 'ten_go_sai' else None


def pick_option(reply, opts):
    if not opts:
        return None
    strict_ = _pick_strict()
    m = (RE_PICK_NUM_INTL if strict_ else RE_PICK_NUM).search(reply or '')
    g_ = (next((x for x in m.groups() if x), '') if m else '').lower()
    if m and len((reply or '').split()) <= 4 and PICK_NUM.get(g_, 9) < len(opts):
        return opts[PICK_NUM[g_]]
    named = [i for i in NR.named_ids(reply or '', only_clear=False) if i in opts]
    if named:
        return named[0]
    if (RE_YES_ONLY.match(reply or '') if strict_ else RE_YES_PICK.search(reply or '')) and len((reply or '').split()) <= 4:
        return opts[0]
    return None


def _ambiguous_name(text):
    """Đợt O (chỉ quốc tế, cờ INTL_GIU_TEN_NEU, mặc định bật): tên nêu trong câu mà KHÔNG xác định được một người – nhiều nghệ sĩ / nhóm cùng
    điểm cao nhất («Tim», «Justin», «May») – và câu không có đại từ. Trả (span, [id …]) của tên đầu tiên như vậy, không có thì None."""
    if not DOM.INTL or os.environ.get('INTL_GIU_TEN_NEU', '1') == '0' or not text:
        return None
    from app.nlu import question_frame as QF
    if QF.pronoun_span(text):
        return None
    for m_ in NR.recognize(text):
        # m_['id'] có thể đã được chọn tạm theo độ nổi 3× (Timbaland cho «Tim»): vẫn coi là mơ hồ khi nhiều người cùng điểm cao nhất
        ppl = [(i, sc) for i, sc in m_.get('ids') or [] if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
        if len(ppl) < 2:
            continue
        top = max(sc for _, sc in ppl)
        ids = [i for i, sc in ppl if sc >= top - 1e-9]
        if len(ids) >= 2 and os.environ.get('INTL_TEN_CHINH', '1') != '0':
            from app.nlu import phan_dinh_sat_diem as SD_
            cls_ = {i: SD_._alias_class(i, m_['span']) for i in ids}
            if any(v == 1 for v in cls_.values()):   # khớp một phần tên chính có mặt: bỏ ứng viên chỉ khớp qua bí danh (như sát điểm bước 0)
                ids = [i for i in ids if cls_[i] >= 1]
        if len(ids) >= 2:
            return m_['span'], ids
    return None


def _one_turn(q, cid, use_llm=True):
    from app.nlu import question_frame as QF
    PARTIAL_NOTE.set(None)
    st = DLG.state_of(cid)
    st.setdefault('focus', [])
    from app.core import focus_stack as FST
    st['luot_so'] = st.get('luot_so', 0) + 1
    STACK_BEFORE.set(FST.snapshot(st.get('focus_stack') or []))
    st['focus_stack'] = FST.decay(st.get('focus_stack') or [], st['luot_so'])
    pending_ = st.pop('cho_slot', None)
    if DOM.INTL and pending_ and pending_.get('ung') and _new_question(Q_RAW.get() or q):
        # đang chờ chọn tên mà người dùng gõ cả một câu hỏi mới (dù có nhắc một ứng viên): bỏ câu đang chờ, xử lý câu mới
        from app.nlu import rule_trace as RT
        RT.hit('0.10')
        _trace(cid, bo_cho={'cau_cho': pending_.get('q')})
        pending_ = None
    DLG.WAIT_TYPE.set(frozenset((pending_ or {}).get('loai_thieu') or ()))
    got_ = match_pending(pending_, Q_RAW.get() or q) if pending_ else None
    if pending_ and pending_.get('loai') == 'ten_go_sai':
        if got_:
            q = re.sub(re.escape(pending_['span']), DLG.orig(D['node'][got_]['name']), pending_['q'], count=1)
            Q_RAW.set(q)
            _trace(cid, ten_mo_chon={'span': pending_['span'], 'chon': got_})
        pending_ = None
    if DOM.INTL and not pending_ and st.get('canh_vua_noi'):
        from app.retrieval import dich_bang_chung as DB_
        if DB_.hoi_nguon(Q_RAW.get() or q) and not NR.named_ids(Q_RAW.get() or q):
            r_src = evidence_followup(st.get('canh_vua_noi') or [])
            if r_src:
                from app.nlu import rule_trace as RT
                RT.hit('8.nguon', note=str(len(st['canh_vua_noi'])))
                return _finish_turn(st, cid, q, r_src)
    if DOM.INTL and not pending_:
        oos_ = out_of_domain_names(Q_RAW.get() or q)
        if oos_:
            return _finish_turn(st, cid, q, oos_)
    if use_llm and not pending_:
        fx = fuzzy_fix(Q_RAW.get() or q)
        if fx.get('thay'):
            for span, name_ in fx['thay']:
                q = re.sub(re.escape(span), name_, q, count=1)
                Q_RAW.set(re.sub(re.escape(span), name_, Q_RAW.get() or q, count=1))
            _trace(cid, ten_mo_sua=fx['thay'])
        elif fx.get('khong_ro'):
            _trace(cid, ten_khong_co={'span': fx['khong_ro']})
            note_ = f'Tên {fx["khong_ro"]} không có trong danh sách nghệ sĩ của mình'
            rest_ = [c_ for c_ in QF.wh_clauses(q) if DLG.strip_accents(DLG.canon(fx['khong_ro'].split()[-1])) not in DLG.strip_accents(DLG.canon(c_))]
            from app.nlu import rule_trace as RT
            RT.hit('7.7')
            if rest_ and len(rest_) < len(QF.wh_clauses(q)):
                RT.hit('0.8')
                PARTIAL_NOTE.set(note_ + '.')
                q = ' '.join(rest_)
                Q_RAW.set(q)
            else:
                return _finish_turn(st, cid, q, {'tra_loi': note_ + ', nên chưa kiểm được ý liên quan tới tên này. Bạn kiểm tra lại tên giúp mình nhé.', 'cong_cu': 'khong_thay', 'via': 'ten_mo'})
        elif fx.get('hoi'):
            st['cho_slot'] = {'loai': 'ten_go_sai', 'q': Q_RAW.get() or q, 'span': fx['span'], 'ung': fx['hoi'], 'khung': [], 'o': [], 'ten': None}
            _trace(cid, ten_mo_hoi={'span': fx['span'], 'ung': fx['hoi']})
            tl_ = QF.clarify_question(fx['hoi'], opening=f'Mình chưa nhận ra «{fx["span"]}». Ý bạn là:')
            return _finish_turn(st, cid, q, {'tra_loi': tl_, 'cong_cu': 'lam_ro', 'via': 'ten_mo', 'thuc_the': [{'id': i, 'name': name_of(i)} for i in fx['hoi']]})
    q_raw_ = q
    lt = st.get('luot_truoc') or {}
    VET[cid] = {'q': q}
    IDS_COND.set(set())
    WRITE_MSGS.pop(cid, None)
    QF.CHOOSE_NAME.set(st.setdefault('chon_ten', {}))
    frame_fill = None
    if pending_:
        gt_ = got_
        if gt_:
            frame_fill = fill_slot(pending_, gt_)
            if pending_.get('ten'):
                st['chon_ten'][pending_['ten']] = gt_
            q = pending_['q']
            Q_RAW.set(q)
            q_raw_ = q
            from app.nlu import frame_check as FC_
            fctx_ = FC_.Ctx(q, q, st)
            frame_fill = FC_.resolve(FC_.check(frame_fill, {'hanh_vi': 'hoi'}, fctx_, stages=('loai_vai', 'dac_trung')), fctx_)['sub']
            f_dt_ = QF.pronoun_features(q) if pending_.get('loai') == 'dai_tu' else None
            if f_dt_:
                st.setdefault('chuoi_tham_chieu', {})[QF.pronoun_key(f_dt_)] = {'id': gt_, 'luot': st.get('luot_so') or 0}
            _trace(cid, dien_o={'gia_tri': gt_, 'o': pending_['o'], 'cau_cho': q})
    if not frame_fill and not pending_ and DOM.INTL:   # chưa đánh giá trên đồ thị VN: chỉ bật cho lĩnh vực quốc tế
        # câu phân tích mạng (cộng đồng, vai trò / ảnh hưởng trong mạng, ai là cầu nối…): trả lời từ chỉ số mạng trên nút, không qua LLM
        from app.core import network_answers as NA
        with DLG.timed('phan_tich_mang'):
            r_net = NA.answer(Q_RAW.get() or q, st)
        if r_net:
            from app.nlu import rule_trace as RT
            RT.hit('M.1', note=r_net.get('via'))
            x_net = [{'subject': t['id'], 'object': None, 'relation': None, 'type': 'value'} for t in r_net.get('thuc_the') or []]
            record_focus(st, cid, x_net, (r_net.get('dap_an') or {}).get('ids') or [], (r_net.get('dap_an') or {}).get('ids') or [], r_net)
            st['nlu_truoc'] = []
            return _finish_turn(st, cid, q_raw_, r_net)
    pd_td = is_pushback(Q_RAW.get() or q, st) and not NR.named_ids(Q_RAW.get() or q)
    with DLG.timed('hieu_cau_tong'):
        if frame_fill:
            pd_td = False
            res = {'chao': False, 'ngoai_pham_vi': False, 'phan_doi': False, 'mo_rong': False, 'hanh_vi': 'cung_cap', 'sub': frame_fill, 'ung_vien': []}
        else:
            res = QF.understand_message(q, st, Q_RAW.get() or q) if use_llm else None
            if res is not None and pd_td and not res.get('phan_doi'):
                from app.nlu import rule_trace as RT
                RT.hit('5.2', 'hanh_vi', note='dac_trung')
                res = {**res, 'phan_doi': True, 'hanh_vi': 'phan_doi', 'chao': False, 'ngoai_pham_vi': False}
    _trace(cid, nlu=res, ung_vien=(res or {}).get('ung_vien'))
    if res and res.get('sub') and not res.get('phan_doi'):
        new_named = [i for i in NR.named_ids(Q_RAW.get() or q) if i in D['node']]
        if new_named and not QF.pronoun_span(Q_RAW.get() or q) and not FST.same_topic(st.get('focus_stack') or [], new_named, QF.linked):
            st['focus_stack'] = FST.topic_shift(st.get('focus_stack') or [], new_named)
            from app.nlu import rule_trace as RT_
            RT_.hit('A.doi_chu_de', note=','.join(new_named[:3]))
            _trace(cid, doi_chu_de=new_named[:3])
    if res and res.get('hanh_vi') == 'sua' and st.get('nlu_truoc'):
        fixed_ = correct_reference(st, Q_RAW.get() or q)
        if fixed_:
            _trace(cid, sua_tham_chieu=fixed_['ghi'])
            res = {**res, 'sub': fixed_['sub'], 'hanh_vi': 'hoi', 'chao': False, 'ngoai_pham_vi': False, 'phan_doi': False}
    ACT_TURN.set((res or {}).get('hanh_vi') or ('phan_doi' if pd_td else 'hoi'))
    if res is None:
        amb_ = _ambiguous_name(Q_RAW.get() or q)
        if amb_:
            # đợt O: LLM không trả được khung (JSON hỏng) mà câu có một tên rút gọn trùng nhiều nghệ sĩ: hỏi lại tên đó (như sửa lỗi gõ – chọn
            # xong thì thay tên đầy đủ vào câu cũ và hỏi lại), không trả «chưa hiểu» và không lấp bằng tiêu điểm cũ
            from app.nlu import rule_trace as RT
            RT.hit('0.12', 'subject', note='nlu_hong:' + amb_[0])
            from app.nlu import phan_dinh_sat_diem as SD_
            ung_ = amb_[1]
            if SD_.bat():   # thu hẹp như luồng sát điểm (tiêu điểm, nguồn tên chính / bí danh); chỉ thu hẹp, vẫn hỏi lại vì không có khung câu
                _, path_ = SD_.phan_dinh({'mo_ho': list(ung_), 'type': 'intro'}, 'subject', Q_RAW.get() or q, st)
                ung_ = path_.get('con_lai') or ([path_['chon']] if path_.get('chon') else ung_)
            if ung_:
                st['cho_slot'] = {'loai': 'ten_go_sai', 'q': Q_RAW.get() or q, 'span': amb_[0], 'ung': ung_, 'khung': [], 'o': [], 'ten': None}
                _trace(cid, ten_neu_mo_ho={'span': amb_[0], 'ung': ung_[:8], 'ly_do': 'nlu_hong'})
                return _finish_turn(st, cid, q_raw_, {'tra_loi': QF.clarify_question(ung_), 'cong_cu': 'lam_ro', 'via': 'manh', 'thuc_the': [{'id': i, 'name': name_of(i)} for i in ung_[:5]]})
        return _finish_turn(st, cid, q_raw_, {'tra_loi': 'Mình chưa hiểu rõ câu hỏi. Bạn nói lại giúp mình, nêu rõ tên nghệ sĩ, bài hát hoặc điều bạn muốn biết nhé.', 'cong_cu': 'lam_ro', 'via': 'manh'})
    if res['chao'] and (not res['sub']):
        tn_ = (TN.small_talk(q) or TN.xa_giao_chung()) if TN.bat() else None  # luồng tự nhiên: câu xã giao viết tay, không gọi LLM
        return _finish_turn(st, cid, q_raw_, {'tra_loi': tn_ or small_talk(q, cid) or 'Bạn cứ hỏi nhé, mình nghe đây!', 'cong_cu': 'chao', 'via': 'tu_nhien' if tn_ else 'tro_chuyen'})
    if res['ngoai_pham_vi'] and (not res['sub']):
        named_ = [i for m_ in NR.recognize(Q_RAW.get() or q) for i, sc_ in m_['ids'] if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')
                  or (sc_ >= 1.0 and D['node'].get(i, {}).get('type') in ('BAI_HAT', 'ALBUM') and not str(i).startswith(('bai:', 'stub:')))]
        x_ = QF.entity_only_subquestion(q, Q_RAW.get() or q) if named_ else None
        if x_:
            from app.nlu import rule_trace as RT
            RT.hit('5.5')
            _trace(cid, ngoai_pham_vi_bi_chan={'ung_vien': named_[:3]})
            x_['hanh_vi'] = 'hoi'
            res = {**res, 'ngoai_pham_vi': False, 'sub': [x_]}
        else:
            tn_ = TN.small_talk(q) if TN.bat() else None
            if tn_:
                return _finish_turn(st, cid, q_raw_, {'tra_loi': tn_, 'cong_cu': 'chao', 'via': 'tu_nhien'})
            return _finish_turn(st, cid, q_raw_, {'tra_loi': DOM.ap('Mình là trợ lý tra cứu âm nhạc Việt Nam nên chưa trả lời được câu này. ') + DLG.SCOPE, 'cong_cu': 'ngoai_pham_vi', 'via': 'manh'})
    stub_work = lambda i: D['node'].get(i, {}).get('type') in ('BAI_HAT', 'ALBUM', 'TIET_MUC') and str(i).startswith(('bai:', 'stub:'))
    # intl: câu con thiếu tham chiếu («bài đó ai viết» ở lượt đầu) đi tiếp tới bước hỏi lại đại từ, không bị coi là ngoài phạm vi
    ref_gap_ = lambda x: DOM.INTL and x.get('thieu_tham_chieu') and not x.get('subject')
    if res['sub'] and not QF.filter_conditions(Q_RAW.get() or q) and all(x['relation'] == 'ngoai_danh_muc' and not x.get('khoa_an') and (not x['subject'] or stub_work(x['subject'])) and not x.get('object') and not ref_gap_(x) for x in res['sub']) \
            and not any(D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC') or (sc_ >= 1.0 and not stub_work(i) and D['node'].get(i, {}).get('type') in ('BAI_HAT', 'ALBUM'))
                        for m_ in NR.recognize(Q_RAW.get() or q) for i, sc_ in m_['ids'][:3]):
        from app.nlu import rule_trace as RT
        RT.hit('5.3')
        _trace(cid, ngoai_pham_vi_cau_truc={'ly_do': 'ngoai_danh_muc_chi_co_nut_phu_tac_pham'})
        return _finish_turn(st, cid, q_raw_, {'tra_loi': DOM.ap('Mình là trợ lý tra cứu âm nhạc Việt Nam nên chưa trả lời được câu này. ') + DLG.SCOPE, 'cong_cu': 'ngoai_pham_vi', 'via': 'manh'})
    sub, _pd = ([x for x in res['sub'] if x['relation'] != 'ngoai_danh_muc' or x['subject'] or ref_gap_(x)], None)
    if sub and all(not x.get('subject') and not x.get('object') and not x.get('thanh_vien') and x.get('type') != 'loc' and not x.get('mo_ho')
                   and not x.get('dai_tu_hoi') and not x.get('chi_so_danh_sach') for x in sub):
        # LLM bỏ trống chủ thể ở MỌI ý (thường gặp ở câu nhiều vế «X có mấy người con, là ai?») mà câu nêu rõ đúng một nghệ sĩ: các ý cùng
        # nói về nghệ sĩ đó
        named_all_ = list(dict.fromkeys(i for i in NR.named_ids(Q_RAW.get() or q) if i in D['node']))
        one_ = [i for i in named_all_ if D['node'][i].get('type') in ('NGUOI', 'NHOM_NHAC')]
        # chỉ khi câu nêu đúng MỘT thực thể (mọi loại): «Bài Shake It Off của Taylor Swift do ai sản xuất» nói về bài, không về người
        if DOM.INTL and len(one_) == 1 and len(named_all_) == 1 and not QF.pronoun_span(Q_RAW.get() or q):
            from app.nlu import khung_o as KO
            from app.nlu import rule_trace as RT
            for x in sub:
                KO.ghi_o(x, 'subject', one_[0], 'chu_the_chung', 'chu_the_mot_ten')
            RT.hit('K.12', 'subject', note=one_[0])
    new_name = bool(NR.named_ids(Q_RAW.get() or q)) and any(x.get('subject') for x in res['sub'])
    if (res['phan_doi'] or pd_td or contradicts_previous(res, st, Q_RAW.get() or q)) and st.get('nlu_truoc') and not new_name:
        DLG.CACHE_OFF.set(True)
        from app.nlu import rule_trace as RT
        RT.hit('5.2', note='td' if pd_td and not res['phan_doi'] else 'llm')
        sub, _pd = (st['nlu_truoc'], lt.get('q') or '')
        st['_phan_doi'] = q
    _mr = res['mo_rong'] and (not _pd)
    if not sub:
        return _finish_turn(st, cid, q_raw_, {'tra_loi': 'Mình chưa hiểu rõ câu hỏi. Bạn nói lại giúp mình, nêu rõ tên nghệ sĩ, bài hát hoặc điều bạn muốn biết nhé.', 'cong_cu': 'lam_ro', 'via': 'manh'})
    if DOM.INTL and not _pd and sub:
        sub = split_among_clause(sub, Q_RAW.get() or q, st, cid)
    amb_ = _ambiguous_name(Q_RAW.get() or q) if sub and not _pd and not frame_fill else None
    if amb_:
        # đợt O: câu NÊU một tên rút gọn trùng nhiều nghệ sĩ («Tim là ai ?») mà LLM điền chủ thể là một người không mang tên đó và cũng không
        # được nêu trong câu (thường là tiêu điểm lượt trước): chủ thể nêu rõ không bao giờ bị thay bằng tiêu điểm cũ → để trống, ghi mo_ho =
        # các ứng viên của tên, rồi đi luồng sát điểm / hỏi lại như mọi tên mơ hồ
        named_q_ = {i for m_ in NR.recognize(Q_RAW.get() or q) if m_['span'] != amb_[0] for i, _ in m_.get('ids') or []}
        placed_ = any(x.get('mo_ho') or x.get('subject') in amb_[1] or x.get('object') in amb_[1] or set(x.get('thanh_vien') or []) & set(amb_[1]) for x in sub)
        for x in ([] if placed_ else sub):   # tên mơ hồ đã nằm trong khung (ô nào đó / mo_ho) thì không đụng
            s_ = x.get('subject')
            if s_ and s_ not in named_q_ and s_ not in amb_[1] and not x.get('mo_ho') and not x.get('thanh_vien'):
                from app.nlu import rule_trace as RT
                RT.hit('0.12', 'subject', note=f'{amb_[0]}:{s_}')
                _trace(cid, ten_neu_mo_ho={'span': amb_[0], 'bo_chu_the': s_, 'ung': amb_[1][:8]})
                x['subject'], x['mo_ho'] = None, list(amb_[1])
    ask_dt_ = next((x for x in sub if x.get('dai_tu_hoi')), None)
    if ask_dt_ and not _pd:
        cand_ = [i for i in ask_dt_['dai_tu_hoi'] if i in D['node']]
        st['cho_slot'] = {'q': q_raw_, 'khung': [dict(x) for x in sub], 'loai': 'dai_tu', 'ung': cand_, 'ten': None,
                          'o': [(k, 'subject') for k, x in enumerate(sub) if not x.get('subject') and not x.get('thanh_vien') and x['type'] != 'loc']
                               + [(k, 'object') for k, x in enumerate(sub) if x.get('subject') and not x.get('object') and x.get('dai_tu_hoi')]}
        name_ = [DLG.orig(name_of(i)) for i in cand_]
        dt_ = (QF.pronoun_span(ask_dt_['cau'] or q) or QF.pronoun_span(q))
        g_dt_ = (QF.pronoun_features(ask_dt_['cau'] or q) or {}).get('gioi')
        lech_gioi_ = bool(DOM.INTL and cand_ and g_dt_ and DLG.NCTX.GENDER.get(cand_[0]) and DLG.NCTX.GENDER.get(cand_[0]) != g_dt_)
        if lech_gioi_:
            from app.nlu import rule_trace as RT
            RT.hit('C.2', note='khong_tu_dien_lech_gioi:' + cand_[0])
        if ask_dt_.get('dai_tu_xac_nhan') and len(name_) == 1 and TN.bat() and st['cho_slot'].get('o') and not lech_gioi_:
            # luồng tự nhiên: người được nhắc đã rõ (một ứng viên) → không hỏi lại, điền ô như khi người dùng xác nhận rồi trả lời tiếp;
            # câu nhắc nhẹ về giới (nếu gọi sai) do bước hoàn thiện ở server thêm vào.
            from app.nlu import frame_check as FC_
            sub = fill_slot(st.pop('cho_slot'), cand_[0])
            fctx_ = FC_.Ctx(q, q, st)
            sub = FC_.resolve(FC_.check(sub, {'hanh_vi': 'hoi'}, fctx_, stages=('loai_vai', 'dac_trung')), fctx_)['sub']
            f_dt_ = QF.pronoun_features(ask_dt_['cau'] or q)
            if f_dt_:
                st.setdefault('chuoi_tham_chieu', {})[QF.pronoun_key(f_dt_)] = {'id': cand_[0], 'luot': st.get('luot_so') or 0}
            _trace(cid, dien_o={'gia_tri': cand_[0], 'o': 'dai_tu_tu_nhien', 'cau_cho': q})
        elif ask_dt_.get('dai_tu_xac_nhan') and len(name_) == 1:
            return _finish_turn(st, cid, q_raw_, {'tra_loi': f'"{(dt_.group(0) if dt_ else "người này").lower()}" là {name_[0]} phải không?', 'cong_cu': 'lam_ro', 'via': 'manh', 'lam_ro': None})
        else:
            return _finish_turn(st, cid, q_raw_, {'tra_loi': f'Khi nói "{(dt_.group(0) if dt_ else "người này").lower()}", bạn đang hỏi về ' + (', '.join(name_[:-1]) + ' hay ' + name_[-1]) + '?',
                                                  'cong_cu': 'lam_ro', 'via': 'manh', 'lam_ro': None})
    missing_ref_ = next((x for x in sub if x.get('thieu_tham_chieu') and not x.get('subject')), None)
    if not missing_ref_ and any(x.get('thieu_tham_chieu') for x in sub):
        from app.nlu import rule_trace as RT
        RT.hit('5.6')
    if missing_ref_ and not _pd:
        pronoun = (QF.pronoun_span(missing_ref_['cau'] or q) or QF.pronoun_span(q))
        dt_ = pronoun.group(0) if pronoun else 'người này'
        st['cho_slot'] = {'q': q_raw_, 'khung': [dict(x) for x in sub], 'loai': 'dai_tu', 'ung': None, 'ten': None,
                          'o': [(k, 'subject') for k, x in enumerate(sub) if not x.get('subject') and not x.get('thanh_vien') and x['type'] != 'loc']}
        what_ = 'là bài nào' if DOM.INTL and re.match(r'(?i)(?:bài|ca khúc|album|bai|ca khuc)\b', dt_) else 'ở đây là ai'
        return _finish_turn(st, cid, q_raw_, {'tra_loi': f'"{dt_.lower()}" {what_}? Bạn nêu tên giúp mình, mình sẽ trả lời tiếp câu hỏi này nhé.', 'cong_cu': 'lam_ro', 'via': 'manh', 'lam_ro': None})
    if DOM.INTL:   # tên trùng người ↔ nhóm: điều được hỏi chỉ hợp một loại («Alice Cooper sinh năm nào» → người) thì chọn luôn, không hỏi lại
        from app.nlu import frame_check as FC_
        for x in sub:
            pk_ = FC_.pick_by_type(x, x.get('cau') or q) if x.get('mo_ho') else None
            if pk_:
                x['subject'], x['mo_ho'] = pk_, []
                from app.nlu import rule_trace as RT
                RT.hit('K.16', 'subject', note='hoi_lai:' + pk_)
        from app.nlu import phan_dinh_sat_diem as SD_
        if SD_.bat() and any(x.get('mo_ho') for x in sub):   # tên sát điểm: thử bằng chứng chung (tiêu điểm, vai, nguồn tên, 3×) trước khi hỏi lại
            picked_, paths_ = [], []
            for k_, x in enumerate(sub):
                if not x.get('mo_ho'):
                    continue
                o_ = 'subject' if not x.get('subject') else 'object'
                pk_, path_ = SD_.phan_dinh(x, o_, x.get('cau') or q_raw_, st)
                paths_.append(path_)
                rest_ = path_.get('con_lai') or []
                if not pk_ and 2 <= len(rest_) < len(x['mo_ho']):   # bằng chứng chỉ thu hẹp: hỏi lại trong số ứng viên còn lại
                    x['mo_ho'] = list(rest_)
                if pk_:
                    picked_.append((k_, path_['o'], pk_, path_.get('bo_tam') or []))
            _trace(cid, sat_diem=paths_)
            if picked_:
                from app.nlu import frame_check as FC_
                from app.nlu import khung_o as KO_
                for k_, o_, pk_, tam_ in picked_:   # như người dùng chọn ở câu hỏi lại (fill_slot), rồi kiểm khung lại như nhánh điền ô
                    for t_ in tam_:
                        if t_ != o_:
                            KO_.ghi_o(sub[k_], t_, None, 'nguoi_dung', 'sat_diem')
                    sub = fill_slot({'khung': sub, 'o': [(k_, o_)]}, pk_)
                fctx_ = FC_.Ctx(q, q, st)
                sub = FC_.resolve(FC_.check(sub, {'hanh_vi': 'hoi'}, fctx_, stages=('loai_vai', 'dac_trung')), fctx_)['sub']
    ambig = next((x['mo_ho'] for x in sub if x.get('mo_ho')), None)
    if ambig:
        name_ambig = next((DLG.strip_accents(DLG.canon(m_['span'])) for m_ in NR.recognize(q_raw_) if set(i for i, _ in m_['ids']) & set(ambig)), None)
        st['cho_slot'] = {'q': q_raw_, 'khung': [dict(x) for x in sub], 'loai': 'ten_mo_ho', 'ung': list(ambig), 'ten': name_ambig,
                          'o': [(k, 'subject' if not x.get('subject') else 'object') for k, x in enumerate(sub) if x.get('mo_ho')]
                               + [(k, 'subject') for k, x in enumerate(sub) if not x.get('mo_ho') and not x.get('subject') and not x.get('thanh_vien') and x['type'] != 'loc']}
        return _finish_turn(st, cid, q_raw_, {'tra_loi': QF.clarify_question(ambig), 'cong_cu': 'lam_ro', 'via': 'manh', 'lam_ro': None})
    anchored_ = all((x.get('subject') in D['node']) or (x.get('thanh_vien') and all(i in D['node'] for i in x['thanh_vien']))
                    or (DOM.INTL and (x.get('loc_trong_ds') or x.get('tu_y_truoc') is not None)) for x in sub) if sub else False
    unk_ = (unresolved_names(Q_RAW.get() or q) or unknown_caps(Q_RAW.get() or q)) if DOM.INTL and res.get('id_ngoai_hoi_lai') else []
    if res.get('id_ngoai_hoi_lai') and (not _pd) and not anchored_ and unk_ and not NR.named_ids(Q_RAW.get() or q):
        # tên riêng không có trong dữ liệu, câu không nêu ai khác: nói rõ ngoài phạm vi thay vì bảo người dùng «nêu lại tên»
        return _finish_turn(st, cid, q_raw_, unknown_name_answer(unk_, Q_RAW.get() or q))
    if res.get('id_ngoai_hoi_lai') and (not _pd) and not anchored_:  # the LLM invented ids, but every clause is anchored on real named nodes → answer
        return _finish_turn(st, cid, q_raw_, {'tra_loi': 'Mình chưa rõ bạn đang hỏi về ai. Bạn nêu rõ tên nghệ sĩ / bài hát giúp mình nhé.', 'cong_cu': 'lam_ro', 'via': 'manh', 'lam_ro': None})
    missing = next((x for x in sub if x.get('thieu_doi_tuong')), None)
    if missing:
        st['cho_slot'] = {'q': q_raw_, 'khung': [dict(x, thieu_doi_tuong=False) for x in sub], 'loai': 'o_trong', 'ung': None, 'ten': None,
                          'o': [(k, 'object') for k, x in enumerate(sub) if x.get('thieu_doi_tuong')], 'loai_thieu': missing.get('loai_thieu')}
        if missing.get('loai_thieu'):
            noun_ = ' / '.join({'BAI_HAT': 'bài', 'ALBUM': 'album'}.get(t, t) for t in missing['loai_thieu'])
            return _finish_turn(st, cid, q_raw_, {'tra_loi': f'Mình chưa nhận ra tên {noun_} trong câu. Bạn đang hỏi {noun_} nào? Bạn nêu tên giúp mình nhé.', 'cong_cu': 'lam_ro', 'via': 'manh', 'lam_ro': None})
        return _finish_turn(st, cid, q_raw_, {'tra_loi': f'Bạn muốn hỏi quan hệ giữa {name_of(missing['subject'])} và ai? Bạn nêu rõ tên người thứ hai giúp mình nhé.', 'cong_cu': 'lam_ro', 'via': 'manh', 'lam_ro': None})
    full = _mr or any((x['constraints'].get('day_du') for x in sub))
    group_ = next((x['thanh_vien'] for x in sub if x.get('thanh_vien') and x['type'] == 'quan_he'), [])
    if len(group_) >= 3 and (not _pd):
        r_g = group_tier1(group_[:6])
        st['luot_ct'] = ((st.get('luot_ct') or []) + [{'q': q_raw_[:160], 'thuc_the': [{'id': i, 'ten': DLG.orig(D['node'][i]['name']), 'vai': 'chủ thể'} for i in group_[:6] if i in D['node']], 'ds': []}])[-3:]
        st['nlu_truoc'] = sub
        record_focus(st, cid, sub, [], [], r_g)
        st['chu_the_gon'] = [i for i in group_ if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')][:2]
        others_ = [x for x in sub if not (x.get('thanh_vien') and x['type'] == 'quan_he') and (x.get('cau') or '').strip()]
        if others_ and not st.get('_dang_tach_y'):
            r_g = dict(r_g)
            out_ = _finish_turn(st, cid, q_raw_, {**r_g, 'tra_loi': FS.finalize(r_g['tra_loi']), 'via': 'mau_nhom', '_ids': group_[:6]})
            parts_ = [out_.get('tra_loi') or '']
            st['_dang_tach_y'] = True
            turn0_ = st.get('luot_so') or 0
            try:
                for x in others_:
                    parts_.append((_one_turn(x['cau'], cid, use_llm) or {}).get('tra_loi') or '')
            finally:
                st.pop('_dang_tach_y', None)
            named_ = set(group_) | {it['node_id'] for it in st.get('focus_stack') or [] if it['nguon'] == 'neo_cau_hoi' and it['luot_tao'] >= turn0_}
            st['focus_stack'] = FST.refresh_message(st.get('focus_stack') or [], named_, st.get('luot_so') or 0)
            return {**out_, 'tra_loi': '\n\n'.join(p for p in parts_ if p)}
        return _finish_turn(st, cid, q_raw_, {**r_g, 'tra_loi': FS.finalize(r_g['tra_loi']), 'via': 'mau_nhom', '_ids': group_[:6]})
    person_compare = list(dict.fromkeys((i for x in sub for i in (x['subject'], x['object']) if i and D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC'))))
    from app.nlu import relation_catalog as CAT0_
    if RE_COMPARE.search(Q_RAW.get() or q) and len(person_compare) >= 2 and (not _pd) and not any(x.get('phep') in ('so_sanh_gia_tri', 'so_sanh_tap') for x in sub) \
            and not (DOM.INTL and ('giai' in CAT0_.KHOA_AN or any(x.get('type') == 'compare' for x in sub))):   # so giải: đồ thị không có giải thì bỏ qua
        from app.nlu import rule_trace as RT
        RT.hit('X.so_sanh_cu')
        award_ = next((i for x in sub for i in (x['subject'], x['object']) if i and D['node'].get(i, {}).get('type') == 'GIAI_THUONG'), None) or next((i for i in QF.CAND_SENTENCE.get() if D['node'].get(i, {}).get('type') == 'GIAI_THUONG'), None)
        r_ss = compare_tier1(person_compare[:3], award_, next((x['relation'] for x in sub if x['relation']), 'giai'))
        if r_ss:
            sub = [{**sub[0], 'subject': person_compare[0], 'object': person_compare[1], 'type': 'compare'}]
            return _finish_turn(st, cid, q_raw_, {**r_ss, 'via': 'mau_so_sanh', '_ids': person_compare})
    rs = []
    ids_pre = list(dict.fromkeys((i for x in sub for i in (x['subject'], x['object']) if i)))
    TRUY_PREV.pop(cid, None)
    if ids_pre and (not all((x['type'] in TYPE_TEMPLATE for x in sub))) and not COMPACT():
        prefetch_retrieval(cid, q, ids_pre)
    sig_ = [(frozenset((x.get('subject'), x.get('object'))), x.get('relation'), x.get('relation_con')) for x in sub]
    old_ = st.get('_khung_sig') or []
    tone_ = len(old_) == len(sig_) and all(a_[0] == b_[0] and a_[1] == b_[1] and (not a_[2] or not b_[2] or DLG.strip_accents(a_[2].lower()) == DLG.strip_accents(b_[2].lower())) for a_, b_ in zip(sig_, old_))
    st['_khung_doi'], st['_khung_sig'] = (not tone_ and not _pd), sig_
    t1_ = time.time()
    FRAME_TYPES.set(tuple(x.get('type') for x in sub))
    for k_x, x in enumerate(sub):
        for k_p in range(k_x - 1, -1, -1):
            y_ = chain_prev_answer(x, sub[k_p], rs[k_p] if k_p < len(rs) else None, q)
            if y_ is not x:
                x = sub[k_x] = y_
                break
        if DOM.INTL and x.get('tu_y_truoc') is not None and not x.get('subject') and not x.get('thanh_vien'):
            x, r_b = bind_prev_answer(x, sub, rs, k_x, st, cid)
            sub[k_x] = x
            if r_b:
                rs.append(r_b)
                continue
        from app.nlu import wh_words as WH_
        ANS_TYPE.set(x.get('loai_dap_an') or (WH_.wh_of(x.get('cau') or '') or {}).get('loai_dap_an'))
        DLG.TRACE.clear()
        DLG.TRACE['t'] = {}
        DLG.FILTER_SEASON.set(DLG._season_pattern(q))
        DLG.FULL.set(bool(full))
        DLG.BLOCK_NAME.set(())
        from app.core import catalog_answers as CA
        from app.nlu.relation_catalog import COT_HOI as CAT_COT
        if DOM.INTL and x.get('type') == 'intro' and x.get('subject') and not x.get('object') and x.get('relation') not in (None, 'gioi_thieu', 'ngoai_danh_muc'):
            from app.nlu import relation_catalog as CAT_
            from app.nlu import frame_check as FC_
            if CAT_.base_key(x['relation']) in CAT_.CATALOG and CAT_.base_key(x['relation']) not in CAT_.KHOA_AN \
                    and (FC_._lex_fits_family(x['relation'], x.get('cau') or q) or FC_._role_words_fit(x['relation'], x.get('cau') or q) or x.get('relation_con')):
                # «thành viên của X là ai», «thần tượng của X là ai»: «là ai» hỏi vế kia của quan hệ đã chọn, không phải giới thiệu X.
                # Chỉ khi câu có danh từ / cách nói của chính quan hệ đó (không thì «X là ai» vẫn là giới thiệu); ghi qua cổng ô khung.
                from app.nlu import rule_trace as RT
                from app.nlu import khung_o as KO
                x = sub[k_x] = dict(x)
                if KO.ghi_o(x, 'type', 'list', KO.lop_cua('K.11'), 'K.11'):
                    x['dang'] = 'liet_ke'
                    RT.hit('K.11', 'type', k_x)
        prev_ds_ = [i for i in (((st.get('luot_ct') or [{}])[-1] or {}).get('ds') or []) if i in D['node']] if DOM.INTL and not _pd else []
        if prev_ds_ and x.get('subject') and not x.get('object') and not among_description(x.get('cau') or ''):
            from app.program import dispatcher as PDISP_
            if PDISP_.RE_AMONG.search(x.get('cau') or q):
                # «ai trong số họ / trong số đó …»: đáp án chỉ lấy trong danh sách vừa hiển thị
                x = sub[k_x] = {**x, 'chi_trong': prev_ds_}
            elif x.get('ke_thua') and RE_OTHER_MORE.search(x.get('cau') or q):
                # «còn ai khác (nữa) không»: quan hệ kế thừa, bỏ những mục đã kể
                x = sub[k_x] = {**x, 'loai_tru': list(dict.fromkeys(list(x.get('loai_tru') or []) + prev_ds_))}
        if DOM.INTL and x.get('subject') and not x.get('object') and not x.get('thanh_vien'):
            x = sub[k_x] = collab_outside(x)
        keys_or_ = or_keys(x) if DOM.INTL else None
        if keys_or_:   # «viết bài HAY sản xuất cho ai»: hai khoá nối bằng hay / hoặc / và → hợp kết quả hai khoá
            from app.nlu import rule_trace as RT
            RT.hit('K.hop_khoa_cau', 'relation', k_x, note=','.join(keys_or_))
            x = sub[k_x] = {**x, 'hop_khoa': keys_or_, 'hop_ben': {k: 'dich' for k in keys_or_}, 'type': 'list'}
            if any(y.get('subject') == x['subject'] and y.get('hop_khoa') == keys_or_ for y in sub[:k_x]):
                rs.append({'tra_loi': '', 'cong_cu': 'quan_he', 'mau': True, '_bo_y': True})   # LLM tách «viết bài hay sản xuất» thành hai ý: đã trả lời gộp ở ý trước
                continue
        r_ds = among_filter_tier1(x, prev_ds_) if prev_ds_ else None
        if r_ds:   # «trong số đó, ông nhà sản xuất người Thụy Điển là ai»: lọc trong danh sách vừa hiện theo mô tả (nghề, quốc tịch, giới)
            sub[k_x] = {**x, 'subject': None, 'object': None, 'relation': None, 'loc_trong_ds': True}
            rs.append(r_ds)
            continue
        if x.get('khoa_an'):   # quan hệ đồ thị không có (THAY_KHI_AN chế độ '@…'): báo thiếu / tác phẩm trên cạnh, không đổi quan hệ
            rs.append(hidden_key_tier1(x))
            continue
        r_c = (tenure_rank_tier1(x) if DOM.INTL else None) or (detail_tier1(st, x) if x.get('phep') == 'chi_tiet' else None) or CA.rank_tier1(x) or (CA.union_tier1(x) if x.get('hop_khoa') else None) or (CA.profile_tier1(x) if x.get('relation') in CAT_COT else None) or (CA.compare_value_tier1(x) if x.get('khang_dinh') == 'so_sanh' else CA.compare_set_tier1(x) if x.get('phep') == 'so_sanh_tap' else CA.compare_value_tier1(x) if x.get('phep') == 'so_sanh_gia_tri' else None) or CA.duet_songs_tier1(x) or CA.catalog_tier1(x)
        if r_c:
            rs.append(r_c)
            continue
        if len(x.get('thanh_vien') or []) >= 2:
            rs.append(set_tier1(x['thanh_vien'], x['relation'], x['cau'], x.get('tap_phep'), x.get('an_so') if DOM.INTL else None))
            continue
        if x['type'] == 'loc':
            _trace(cid, loc_dau_vao={'q_raw': Q_RAW.get(), 'cau': x.get('cau'), 'rb': x.get('constraints')})
            rs.append(filter_tier1(x.get('constraints') or {}, Q_RAW.get() or x.get('cau') or q))
            continue
        if x['subject'] and x['object'] and x['type'] in ('list', 'count', 'value') and not is_pair(x) and x['relation'] != 'ngoai_danh_muc':
            rs.append(two_anchor_tier1(x))
            continue
        if x['relation'] in ('tac_pham', 'sang_tac_bai') and x['subject'] and not x['object'] and x['type'] in ('list', 'count') and D['node'].get(x['subject'], {}).get('type') in ('NGUOI', 'NHOM_NHAC') and not GQ.subtype_ask(x.get('relation_con') or '', relation_sub=x.get('relation_con'))['hat'] and not (x.get('constraints') or {}).get('hoi_nguoi'):
            rs.append(works_tier1(x['subject'], (x.get('constraints') or {}).get('loai_dich') or 'BAI_HAT', x['relation'], x['type'] == 'count'))
            continue
        if x['subject'] and not x['object'] and x['type'] in ('list', 'count', 'value') and (x.get('constraints') or {}).get('loai_dich') == 'BAI_HAT' and (x['relation'] in ('hat_cung', 'dong_nghiep') or GQ.subtype_ask(x.get('relation_con') or '', relation_sub=x.get('relation_con'))['hat']):
            rs.append(duet_songs_tier1(x['subject'], x.get('relation_con')))
            continue
        if x['subject'] and not x['object'] and x['type'] in ('list', 'count') and x['relation'] in ('hat_cung', 'dong_nghiep') and GQ.subtype_ask(x.get('relation_con') or '', relation_sub=x.get('relation_con'))['hat']:
            rs.append(subtype_list_tier1(x['subject'], x['relation_con'], x['type'] == 'count'))
            continue
        if x['subject'] and not x['object'] and (x.get('constraints') or {}).get('hoi_nguoi') and DLG.MEANING.get(x['relation']) and x['type'] in ('list', 'count'):
            rs.append(people_tier1(x['subject'], x['relation'], x['type'] == 'count', x.get('cau') or ''))
            continue
        if x['relation'] == 'ngoai_danh_muc':
            rs.append(out_of_catalog_tier1(x))
            continue
        ct_obj = bool(x['object'] and D['node'].get(x['object'], {}).get('type') == 'CUOC_THI')
        that_person = bool(rs and RE_THAT_PERSON.search(x['cau'] or ''))
        if not x['subject'] and (not ct_obj) and (not that_person):
            # câu hỏi TẬP không nêu tên ai («hãng nào có nhiều nghệ sĩ nhất», «ai rời nhóm trước 1975»): thử chương trình tập (planner luật,
            # không LLM) TRƯỚC câu hỏi lại «bạn hỏi về ai»; câu có đại từ / tên chưa nhận ra thì vẫn hỏi lại như cũ
            prog_ = D.get('chuong_trinh') or (lambda *a: None)
            r_ = prog_(x['cau'], cid, False) if DOM.INTL and not x.get('tham_chieu') and not unresolved_names(x.get('cau') or q) else None
            ask_ = no_subject_question(x, Q_RAW.get() or q, st) if not r_ else None
            if ask_:
                return _finish_turn(st, cid, q_raw_, {'tra_loi': ask_, 'cong_cu': 'lam_ro', 'via': 'manh', 'lam_ro': None})
            r_ = r_ or prog_(x['cau'], cid, False)
            rs.append(r_ or {'tra_loi': '', 'cong_cu': 'khong_thay'})
            continue
        if (not x['subject'] or D['node'].get(x['subject'], {}).get('type') in ('CUOC_THI', 'GIAI_THUONG')) and rs and RE_THAT_PERSON.search(x['cau'] or '') and (x['type'] != 'count'):
            ids_tr = [i for i in ((rs[-1] or {}).get('dap_an') or {}).get('ids') or [] if i in D['node']]
            if len(ids_tr) == 1:
                from app.nlu import khung_o as KO
                KO.ghi_o(x, 'subject', ids_tr[0], 'giai_dai_tu', 'nguoi_do')
            elif not ids_tr:
                rs.append({'tra_loi': 'Vì chưa xác định được người đó nên phần này mình chưa có thông tin.', 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}})
                continue
        if x['subject'] and (not x['object']) and x['relation'] == 'hien_tai':
            rs.append(activity_tier1(x['subject']))
            continue
        if x['subject'] and (not x['object']) and (x['type'] in ('value', 'list', 'other')) and ((x.get('constraints') or {}).get('xep_hang') or RE_MOST.search(x['cau'] or '')):
            r_n = superlative_tier1(x['subject'], x['relation'])
            if r_n:
                rs.append(r_n)
                continue
        ct_ = next((i for i in (x['subject'], x['object']) if i and D['node'].get(i, {}).get('type') == 'CUOC_THI'), None)
        if ct_ and x['relation'] in ('giai', 'cuoc_thi', None) and (not x['subject'] or x['subject'] == ct_):
            r_h = contest_rank_tier1(ct_, x['cau'] or q, x.get('constraints') or {})
            if r_h:
                rs.append(r_h)
                continue
        if x['relation'] == 'vai_tro_cuoc_thi' and x['subject'] and (not x['object']):
            rs.append(contest_roles_tier1(x['subject']))
            continue
        if x['relation'] == 'gia_dinh' and x['type'] in ('list', 'count', 'value') and x['subject'] and (not x['object']):
            rs.append(kin_tier1(x['subject']))
            continue
        if is_pair(x):
            rs.append(pair_tier1(x['subject'], x['object'], x['relation'], x['cau'], x['type'], x.get('relation_con'), src=x.get('vai_nguon')))
            continue
        ids = [x['subject']] + ([x['object']] if x['object'] else [])
        pt = {'intent': 'query', 'y_nghia': None if x['relation'] == 'gioi_thieu' else x['relation'], 'dang': x['dang'], 'yn_ung_vien': []}
        try:
            rs.append(DLG._answer(x['cau'], ids, pt, st, {'q': x['cau'], 'buoc': {}}, time.time(), False))
        except Exception as ex:
            print('tang1 loi:', ex)
            rs.append({'tra_loi': '', 'cong_cu': 'loi'})
    if any((r_ or {}).get('_bo_y') for r_ in rs):
        keep_ = [k for k, r_ in enumerate(rs) if not (r_ or {}).get('_bo_y')]
        sub, rs = [sub[k] for k in keep_], [rs[k] for k in keep_]
    for x, r_ in zip(sub, rs):
        gt_ = ((r_ or {}).get('dap_an') or {}).get('gia_tri')
        if x.get('subject') and isinstance(gt_, dict) and gt_ and re.search(' – [^:\\n]{2,30}: ', (r_ or {}).get('tra_loi') or ''):
            try:
                r_['tra_loi'] = profile_sentences(x['subject'], gt_) or r_['tra_loi']
            except Exception:
                pass
    music_ = list(dict.fromkeys(i for x in sub for i in [x.get('subject'), x.get('object')] + list(x.get('thanh_vien') or []) if i and D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')))
    JOIN_ADD.set([])
    if len(music_) >= 3:
        try:
            kq_n = GQ.graph_query([(i, 'thanh_vien') for i in music_[:8]], only_direct=True)
            ask_pair = {frozenset((x['subject'], x['object'])) for x in sub if x.get('subject') and x.get('object')}
            JOIN_ADD.set(list(dict.fromkeys(' '.join(edge_sentence(e['s'], {'t': e['rel'], 'ra': True, 'p': e['p']}, e['t'])) for e in kq_n['truc_tiep']
                                            if frozenset((e['s'], e['t'])) not in ask_pair))[:6])
        except Exception as ex_:
            print('noi them loi:', ex_)
    bc_ = EVIDENCE.get() or {'canh': [], 'duong': []}
    for x, r_ in zip(sub, rs):
        a_ = x.get('subject')
        if not a_:
            continue
        type_ = set(_edge_types_for(x.get('relation'))) if DLG.MEANING.get(x.get('relation')) else set()
        if type_ and not x.get('object') and not any(a_ in (e['s'], e['t']) and e['rel'] in type_ for e in bc_['canh']):
            try:
                GQ.graph_query([(a_, 'chu_the')], x['relation'], limit=12)
            except Exception as ex_:
                print('bang chung y loi:', ex_)
            continue
        if any(a_ in (e['s'], e['t']) for e in bc_['canh']) or bc_['duong'] or bc_.get('diem') or a_ in (bc_.get('neo') or []):
            continue
        ids_ = [i for i in ((r_ or {}).get('dap_an') or {}).get('ids') or [] if i in D['node'] and i != a_][:40]
        try:
            if x.get('object'):
                GQ.graph_query([(a_, 'chu_the'), (x['object'], 'doi_tuong')], x.get('relation'), find_common=False)
            if ids_:
                GQ.graph_query([(a_, 'chu_the')], x.get('relation') if DLG.MEANING.get(x.get('relation')) else None, only_ids=ids_)
        except Exception as ex_:
            print('bang chung loi:', ex_)
    g_ = DLG.HOUR.get()
    if g_ is not None:
        g_['tang1'] = round(g_.get('tang1', 0) + time.time() - t1_, 3)
    _trace(cid, tang1_y=[(x['type'], x['relation'], x['subject'], (r_ or {}).get('mau'), ((r_ or {}).get('tra_loi') or '')[:70]) for x, r_ in zip(sub, rs)])
    if len(sub) > 1:
        extra_ = [is_extra_intent(x, r_, Q_RAW.get() or q) for x, r_ in zip(sub, rs)]
        if any(extra_) and (not all(extra_)):
            _trace(cid, y_thua=[x['relation'] for x, t_ in zip(sub, extra_) if t_])
            sub, rs = ([x for x, t_ in zip(sub, extra_) if not t_], [r_ for r_, t_ in zip(rs, extra_) if not t_])
    VET[cid]['tang1_cap'] = [(x['subject'], x['object']) for x in sub if x['type'] in ('yes_no', 'quan_he') and x['subject'] and x['object']]
    ids_all = list(dict.fromkeys((i for x in sub for i in (x['subject'], x['object']) if i)))
    if not ids_all and (not any(((r_ or {}).get('tra_loi') for r_ in rs))):
        return _finish_turn(st, cid, q_raw_, {'tra_loi': 'Mình chưa tìm thấy nghệ sĩ / bài hát nào trong câu này. Bạn kiểm tra lại tên giúp mình nhé.', 'cong_cu': 'khong_thay', 'via': 'manh'})
    if len(rs) == 1:
        r0 = dict(rs[0])
    else:
        r0 = dict(rs[-1])
        r0.update({'tra_loi': '\n\n'.join(((r_.get('tra_loi') or '').strip() for r_ in rs if (r_.get('tra_loi') or '').strip())), 'cong_cu': 'nhieu_yeu_cau', 'hieu': q, 'tach': [{'cau': x['cau'], 'cau_da_hieu': x['cau'], 'tra_loi': r_.get('tra_loi'), 'cong_cu': r_.get('cong_cu'), 'thuc_the': r_.get('thuc_the'), 'muc': r_.get('muc')} for x, r_ in zip(sub, rs)], 'thuc_the': [t for r_ in rs for t in r_.get('thuc_the') or []][:6]})
    _mc = pushback_template(sub, rs, st) if _pd else pair_template(sub, rs)
    if _pd and not _mc and rs and all((r_ or {}).get('tra_loi') for r_ in rs):
        parts_ = [recheck_text(x, r_) for x, r_ in zip(sub, rs)]
        _mc = 'Mình đã kiểm lại: ' + '\n\n'.join(p_[0].upper() + p_[1:] for p_ in parts_)
    if not _mc and not _pd and len(sub) > 1 and any(x['type'] == 'intro' for x in sub) and all((r_ or {}).get('tra_loi') for r_ in rs) \
            and all(x['type'] == 'intro' or (r_ or {}).get('mau') for x, r_ in zip(sub, rs)):
        gt_ = [(r_.get('tra_loi') or '').split('\n\n')[0].strip() for x, r_ in zip(sub, rs) if x['type'] == 'intro']
        sub_ = [(r_.get('tra_loi') or '').strip() for x, r_ in zip(sub, rs) if x['type'] != 'intro']
        gt_ = [drop_repeated_facts(g_, '\n'.join(sub_)) for g_ in gt_]
        _mc = dedupe_paragraphs(gt_ + sub_)
    if _mc:
        r = {'tra_loi': _mc, 'cong_cu': 'quan_he', 'via': 'mau_phan_doi' if _pd else 'mau_cap', '_ids': ids_all, 'thuc_the': [t for r_ in rs for t in r_.get('thuc_the') or []][:6]}
        if len(rs) == 1 and r0.get('dap_an'):
            r['dap_an'] = r0['dap_an']
        _trace(cid, luat={'cong_cu': 'mau_cap'}, tang1=[r_.get('tra_loi') for r_ in rs])
    elif COMPACT() or (len(sub) > 1 and not _pd and os.environ.get('NHIEU_Y_CODE', '1') == '1'):
        from app.generation import answer_plan as AP
        with DLG.timed('ke_hoach'):
            tl_, reason_, plan_ = AP.answer(sub, rs, q if not _pd else _pd, cid, allow_writer=COMPACT())
        r = {'tra_loi': tl_, 'cong_cu': r0.get('cong_cu') or 'quan_he', 'via': 'ke_hoach' + ('_viet' if reason_ else ''), '_ids': ids_all,
             'thuc_the': [t for r_ in rs for t in r_.get('thuc_the') or []][:6], 'dap_an': r0.get('dap_an')}
        _trace(cid, ke_hoach={'goi_viet': reason_, 'so_y': len(plan_)})
    else:
        NLU_SAN[cid] = {'r0': r0, 'ids': ids_all}
        Y_SUB.set(tuple(((x['type'], x['subject'], x['object'], x['relation']) for x in sub)))
        NUM_IDEAS.set(len(sub))
        Y_NLU.set(tuple((x['relation'] for x in sub if x['relation'] and x['relation'] != 'gioi_thieu')))
        FRAME_TYPES.set(tuple(x.get('type') for x in sub))
        GT_NLU.set(any((x['type'] == 'intro' or x['relation'] == 'gioi_thieu' or (x['type'] == 'other' and (not x['relation']) and x['subject'] and (not x['object'])) for x in sub)))
        tok = DLG.FULL.set(bool(full))
        try:
            r = _answer(q if not _pd else _pd, cid, use_llm, ids_all, 'tu_du', None)
        finally:
            DLG.FULL.reset(tok)
        gt_id = next((x['subject'] for x in sub if (x['type'] == 'intro' or x['relation'] == 'gioi_thieu') and x['subject'] and D['node'].get(x['subject'], {}).get('type') in ('NGUOI', 'NHOM_NHAC')), None)
        intro_tail_ = ''
        if gt_id and len(sub) == 1 and r.get('tra_loi') and r.get('cong_cu') != 'lam_ro':
            ds_ = FS.intro_lists(gt_id)
            if DOM.INTL:   # khối danh sách dựng thẳng từ đồ thị: gắn SAU bước kiểm (kiểm số / tên chỉ cho phần văn xuôi của mô hình,
                intro_tail_ = ds_   # nếu không năm / số đếm của khối bị coi là bịa và cả câu trả lời bị thay bằng khuôn tầng 1)
                r['tra_loi'] = (FS.prose_only(r['tra_loi']) or (r0.get('tra_loi') or '').split('\n')[0]).strip()
            else:
                r['tra_loi'] = ((FS.prose_only(r['tra_loi']) or (r0.get('tra_loi') or '').split('\n')[0]) + ('\n\n' + ds_ if ds_ else '')).strip()
        if r.get('via') == 'manh' and r.get('tra_loi') and (not r.get('_mau')) and (full or (r.get('_khung') or {}).get('tu_luat')):
            k_ = r.get('_khung') or {}
            if k_.get('tu_luat') and k_.get('ten'):
                r['tra_loi'] = complete_list(FS.finalize(r['tra_loi']), [(k_.get('dan') or 'Danh sách đầy đủ:', k_['ten'])])
        if r.get('tra_loi') and r.get('cong_cu') != 'lam_ro':
            with DLG.timed('kiem_sau'):
                r['tra_loi'] = post_check(r['tra_loi'], q, list(r.get('_ids') or r.get('_ids_hoi') or ids_all), cid)
            wl = set(ids_all) | set(IDS_COND.get() or ()) | set(r.get('_ke') or []) | set((r0.get('dap_an') or {}).get('ids') or []) | {x.get('id') for x in (r0.get('thuc_the') or []) + (r0.get('muc') or []) if isinstance(x, dict)} | {i for m_ in NR.spans(q) for i in _ids_for_name(m_)} | {i for h_ in st.get('history', [])[-3:] for i in h_.get('ids') or []} | {i for x in st.get('nlu_truoc') or [] for i in (x['subject'], x['object']) if i}
            tier1 = [r_.get('tra_loi') or '' for r_ in rs]
            num_ok = set(RE_NUM.findall(digitize(' '.join([q, (VET.get(cid) or {}).get('gui_mo_hinh') or '', r0.get('tra_loi') or ''] + tier1)))) | {str(t_.count('• ')) for t_ in tier1} | {str(len((r_.get('dap_an') or {}).get('ids') or [])) for r_ in rs} | {'1'}
            template_ = answer_template(answer_frame(r0, ids_all, q), ids_all, r0) if ids_all else None
            with DLG.timed('kiem_sau'):
                r = check_and_fix(r, q, cid, wl, num_ok, ((VET.get(cid) or {}).get('gui_mo_hinh') or '') + '\n' + '\n'.join(tier1), next((i for i in ids_all if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC')), None), template_ or (r0.get('tra_loi') or None))
        WRITE_MSGS.pop(cid, None)
        if intro_tail_ and r.get('tra_loi') and r.get('cong_cu') != 'lam_ro':
            # văn xuôi (3 câu đầu, dừng ở danh sách) + khối; khuôn thay thế có sẵn danh sách cũng bị cắt ở dòng «•» → khối không lặp
            prose_ = FS.prose_only(r['tra_loi']) or r['tra_loi']
            r['tra_loi'] = prose_.strip() if intro_tail_.split('\n')[0] in prose_ else (prose_ + '\n\n' + intro_tail_).strip()
        has_cond = [r_ for r_ in rs if (r_ or {}).get('mau') and ((r_.get('dap_an') or {}).get('co') is True or r_.get('trang_thai') == HAS)]
        if has_cond and RE_NOT_YET_ATTR.search(r.get('tra_loi') or '') and any(not RE_NOT_YET_ATTR.search(r_.get('tra_loi') or '') and DLG.strip_accents(DLG.canon(_first_name_in(r_['tra_loi']))) not in DLG.strip_accents(DLG.canon(r.get('tra_loi') or '')) for r_ in has_cond):
            _trace(cid, giu_tang1=True)
            r = {**r, 'tra_loi': '\n\n'.join(dict.fromkeys((r_.get('tra_loi') or '').strip() for r_ in rs if (r_.get('tra_loi') or '').strip())), 'via': 'tang1_giu'}
        elif len(sub) > 1 and all((r_ or {}).get('tra_loi') for r_ in rs):
            ktl = DLG.strip_accents(DLG.canon(r.get('tra_loi') or ''))
            line_ = [DLG.strip_accents(DLG.canon(d_)) for d_ in re.split(r'\n+|(?<=[.!?])\s+', r.get('tra_loi') or '')]
            pair_has = lambda a_, b_: any(DLG.strip_accents(DLG.canon(name_of(a_))) in d_ and DLG.strip_accents(DLG.canon(name_of(b_))) in d_ for d_ in line_)
            missed = [x for x, r_ in zip(sub, rs) if r_.get('mau') and (
                (x.get('object') and x.get('subject') and not pair_has(x['subject'], x['object'])) or
                (not x.get('object') and DLG.strip_accents(DLG.canon(_first_name_in(r_['tra_loi'])))[:30] not in ktl))]
            if missed:
                _trace(cid, viet_bo_sot=[x['relation'] for x in missed])
                r = {**r, 'tra_loi': dedupe_paragraphs([(r_.get('tra_loi') or '').strip() for r_ in rs]), 'via': 'tang1_giu'}
        r = pair_negation(r, q, cid)
    if r.get('tra_loi') and r.get('cong_cu') != 'lam_ro':
        r['tra_loi'] = drop_offers(r['tra_loi'])
        if _mr and lt.get('a'):
            old_ = DLG.strip_accents(DLG.canon(lt.get('a') or ''))
            new_ = [t for t in capitalized_names(r['tra_loi']) + re.findall('\\d{4}', r['tra_loi']) if DLG.strip_accents(DLG.canon(t)) not in old_]
            if not new_:
                r['tra_loi'] = f'Đó là toàn bộ thông tin mình có' + (f' về {name_of(ids_all[0])}' if ids_all else '') + ' – mình đã kể hết ở trên rồi.'
        if DOM.INTL:
            r['tra_loi'] = drop_duplicate_lists(r['tra_loi'])
            r['tra_loi'] = re.sub(r'(?<!\w)(hãng|nhóm|bài) (\d+) \1(?!\w)', r'\2 \1', r['tra_loi'])   # «thành lập hãng 2 hãng đĩa»
        add_ = [l for l in (JOIN_ADD.get() or []) if DLG.canon(l).strip(' .') not in DLG.canon(r['tra_loi'])]
        if add_:
            r['tra_loi'] = r['tra_loi'].rstrip() + '\n\n' + FS.list_block('Ngoài ra, giữa những người bạn nhắc', add_)
        r['tra_loi'] = FS.finalize(r['tra_loi'])
        if r.get('cong_cu') not in ('lam_ro', 'chao', 'ngoai_pham_vi', 'khong_thay') and r.get('via') not in ('ghi_nhan', 'mau_phan_doi') and not _pd \
                and ACT_TURN.get() not in ('phan_doi', 'khang_dinh', 'xac_nhan') and not GT_NLU.get() and D.get('goi_llm') \
                and '\n•' not in r['tra_loi'] and '\n\n' not in r['tra_loi'].strip() and r.get('via') not in ('ke_hoach',) \
                and not (DOM.INTL and (r.get('cong_cu') == 'so_sanh' or any(x.get('phep') == 'so_sanh_gia_tri' for x in sub))):   # câu phán so sánh dựng từ số liệu: mô hình nhỏ viết lại hay đổi / gộp bên thắng
            from app.generation import answer_rewriter as AR
            tk_ = DLG.STEP_LLM.set('lam_mem')
            try:
                with DLG.timed('lam_mem'):
                    tl_, ghi_ = AR.rewrite(Q_RAW.get() or q, r['tra_loi'], D['goi_llm'])
            finally:
                DLG.STEP_LLM.reset(tk_)
            _trace(cid, lam_mem=ghi_)
            if ghi_ == 'dung':
                r = {**r, 'tra_loi_kiem': r['tra_loi'], 'tra_loi': FS.finalize(tl_)}
        ghi_dt_ = next((x['ghi_dai_tu'] for x in sub if x.get('ghi_dai_tu')), None)
        if ghi_dt_ and r.get('tra_loi') and r.get('cong_cu') not in ('lam_ro',):
            r = {**r, 'tra_loi': f'({ghi_dt_})\n\n' + r['tra_loi']}
        if DOM.INTL and r.get('cong_cu') not in ('lam_ro', 'chao', 'ngoai_pham_vi', 'khong_thay') and r.get('tra_loi'):
            # câu bằng chứng (đã dịch) của từng quan hệ vừa nêu, lồng như lời kể tiếp theo; không có bản dịch thì không thêm gì
            from app.retrieval import dich_bang_chung as DB_
            try:
                tl_w, matched_ = DB_.weave(r['tra_loi'], list((EVIDENCE.get() or {}).get('canh') or [])[:80], name_of)
                if tl_w != r['tra_loi']:
                    _trace(cid, bang_chung_dich=len(matched_))
                r = {**r, 'tra_loi': tl_w}
                st['canh_vua_noi'] = [{'s': e['s'], 't': e['t'], 'rel': e['rel']} for e in matched_][:12]
                if RE_ASK_WORK.search(Q_RAW.get() or q):
                    # «… qua bài nào?» mà cạnh không ghi thuộc tính bài: tên bài nêu trong phần trích của bằng chứng
                    for x_ in sub:
                        a_, b_ = x_.get('subject'), x_.get('object')
                        if not a_ or not b_ or a_ not in D['node'] or b_ not in D['node']:
                            continue
                        ts_ = [t_ for t_ in DB_.pair_titles(a_, b_) if t_.lower() not in r['tra_loi'].lower()]
                        if ts_:
                            r = {**r, 'tra_loi': r['tra_loi'].rstrip() + '\n\n' + f'{name_of(a_)} và {name_of(b_)} từng cùng góp mặt trong ' + FS.join_words([f'«{t_}»' for t_ in ts_]) + '.'}
                            break
            except Exception as ex_:
                print('dich bang chung loi:', ex_)
        if r.get('cong_cu') not in ('lam_ro', 'chao', 'ngoai_pham_vi', 'khong_thay'):
            from app.retrieval import wiki_source as WS
            bc_w = EVIDENCE.get() or {}
            graph_ok = bool(bc_w.get('canh') or bc_w.get('duong') or r.get('duong') or (r.get('dap_an') or {}).get('ids') or (r.get('dap_an') or {}).get('gia_tri') or r.get('via') in ('mau_cap', 'ke_hoach'))
            if WS.ON() and not graph_ok:
                with DLG.timed('nguon_wiki'):
                    r = WS.attach(r, EVIDENCE.get())
    st['nlu_truoc'] = sub
    st['bang_chung_truoc'] = edge_props((EVIDENCE.get() or {}).get('canh') or [])
    st['chi_tiet_truoc'] = list((EVIDENCE.get() or {}).get('chi_tiet') or [])[:60]
    st['gia_tri_truoc'] = typed_values(r.get('tra_loi') or '', sub)
    if st['gia_tri_truoc'] or st['bang_chung_truoc']:
        from app.nlu import rule_trace as RT
        RT.hit('8.3')
    st['cuc_truoc'] = polarity_of(sub, rs)
    role_ = lambda x: [(x['subject'], 'chủ thể'), (x['object'], 'đối tượng')]
    tt_ = [{'id': i, 'ten': DLG.orig(D['node'][i]['name']), 'vai': v} for x in sub for i, v in role_(x) if i and i in D['node']]
    bc_end = EVIDENCE.get() or {}
    wl_ = set(ids_all) | set(IDS_COND.get() or ()) | set((r.get('dap_an') or {}).get('ids') or []) | {i for e in bc_end.get('canh') or [] for i in (e['s'], e['t'])}
    ds_ = shown_list(r.get('tra_loi') or '', wl_)
    if ds_:
        from app.nlu import rule_trace as RT
        RT.hit('8.2', note=len(ds_))
    asked_ = {t['id'] for t in tt_}
    _ids0 = [i for i in (r.get('dap_an') or {}).get('ids') or [] if i in D['node'] and i not in asked_]
    if DOM.INTL and len(rs) > 1:
        # câu nhiều vế: đáp án của MỌI vế (không chỉ vế cuối) vào tiêu điểm – «chồng cô ấy là ai, …» rồi lượt sau «hai vợ chồng họ»
        for r_ in rs:
            ids_r = [i for i in ((r_ or {}).get('dap_an') or {}).get('ids') or [] if i in D['node'] and i not in asked_]
            if 0 < len(ids_r) <= 4:
                _ids0 = list(dict.fromkeys(_ids0 + ids_r))
    ans_ = _ids0 if _ids0 and r.get('cong_cu') == 'xep_hang' else _ids0 + [i for i in ds_ if i and i in D['node'] and i not in asked_]
    ans_ = list(dict.fromkeys(ans_))
    tt_q = list({t['id']: t for t in tt_}.values())[:6]
    asked_entity_ = any(x.get('type') in ('list', 'value', 'count', 'other') and x.get('relation') not in (None, 'gioi_thieu', 'ngoai_danh_muc') for x in sub)
    if r.get('cong_cu') not in ('lam_ro', 'chao', 'ngoai_pham_vi', 'khong_thay') and asked_entity_ and 0 < len(ans_) <= 4:
        tt_q += [{'id': i, 'ten': DLG.orig(D['node'][i]['name']), 'vai': 'đáp án đơn' if len(ans_) == 1 else 'đáp án'} for i in ans_]
        from app.nlu import rule_trace as RT
        RT.hit('8.1')
    st['luot_ct'] = ((st.get('luot_ct') or []) + [{'q': q_raw_[:160], 'thuc_the': tt_q, 'ds': ds_}])[-3:]
    record_focus(st, cid, sub, ans_ if asked_entity_ else [], ds_, r)
    st['chu_the_gon'] = [i for i in ids_all if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC')][:2] or ids_all[:2]
    st['focus'] = list(dict.fromkeys(ids_all + st.get('focus', [])))[:10]
    st['manh_truoc'] = {'q': q, 'a': r.get('tra_loi'), 'manh': r.get('manh'), 'ids': r.get('_ids', []), 'nhom': r.get('nhom_hoi') or []}
    for k_ in ('_ids', '_ke', '_ids_hoi', '_dap_ct', '_khung', '_kieu', '_mau'):
        r.pop(k_, None)
    return _finish_turn(st, cid, q_raw_, r)
Q_RAW = contextvars.ContextVar('Q_GOC', default=None)
def drop_repeated_facts(par, other):
    other_c = DLG.canon(other)
    sents = re.split('(?<=[.;])\\s+(?=[A-ZÀ-Ỹ])', par)
    keep = []
    for k, s_ in enumerate(sents):
        names = [n_.strip(' .;') for n_ in re.split(r',|;|:', re.sub(r'\([^)]*\)', '', s_)) if 2 <= len(n_.strip().split()) <= 4]
        hit = [n_ for n_ in names if DLG.canon(n_) and DLG.canon(n_) in other_c]
        if k and len(hit) >= 2:
            from app.nlu import rule_trace as RT
            RT.hit('F.1', note='cau_gioi_thieu_trung')
            continue
        keep.append(s_)
    return ' '.join(keep)


RE_ROLE_REF = re.compile('(?i)(?<!\\w)(?:người|nhạc sĩ|ca sĩ|tác giả|nghệ sĩ)\\s+(?:sáng tác|viết|hát|trình bày|thể hiện|đó|ấy|này)(?!\\w)')


RE_DESC_JOB = re.compile(r'(?i)(?<!\w)(nhà sản xuất(?: âm nhạc| thu âm)?|producer|nhạc sĩ(?: sáng tác)?|nhà soạn nhạc|ca sĩ(?: kiêm sáng tác nhạc)?|rapper|DJ|'
                         r'(?:tay|nghệ sĩ) (?:guitar|trống|bass|piano|violin|keyboard|saxophone)|tay ghi-ta|diễn viên|vũ công|người mẫu|nhạc công)(?!\w)')
RE_DESC_GENDER = re.compile(r'(?i)(?<!\w)(ông|anh|chú|bà|cô|chị|nữ|nam)\s+(?=\S)')
RE_DESC_REST = re.compile(r'(?i)(?<!\w)(?:là ai|là những ai|là người nào|ai là|ai|người nào|những ai|là|thì|vậy|còn|và|nào|đâu|có|kia|người|những|các|vị|nhé|nhỉ)(?!\w)')


RE_TENURE = re.compile(r'(?i)(?<!\w)(?:(?:ở|gắn bó|hoạt động|tại vị|trụ)(?:\s+\S+){0,3}?\s+(lâu|ngắn)(?: năm)? nhất|(lâu|ngắn) nhất|(?:gia nhập|vào(?: nhóm)?)(?:\s+\S+){0,2}?\s+(sớm|muộn) nhất|rời(?: nhóm)?(?:\s+\S+){0,2}?\s+(sớm|muộn) nhất)(?!\w)')
NAM_NAY = int(os.environ.get('NAM_HIEN_TAI', time.strftime('%Y')))


def tenure_rank_tier1(x):
    """Xếp hạng theo THUỘC TÍNH CẠNH thành viên (tu_nam / den_nam): «ai ở nhóm X lâu nhất», «ai gia nhập sớm nhất», «rời muộn nhất».
    Chỉ so các thành viên có ghi đủ năm cần cho phép so; người thiếu năm nêu rõ là chưa so được."""
    a = x.get('subject')
    m = RE_TENURE.search(x.get('cau') or '')
    if not a or not m or x.get('object') or D['node'].get(a, {}).get('type') not in ('NHOM_NHAC', 'NGUOI'):
        return None
    if not (x.get('phep') == 'xep_hang' or (x.get('constraints') or {}).get('xep_hang')):
        return None
    group = D['node'][a]['type'] == 'NHOM_NHAC'
    cy = ("MATCH (o:Entity)-[r:THANH_VIEN]->(g:Entity {node_id:$a}) RETURN o.node_id AS i, r.tu_nam AS tu, r.den_nam AS den, r.trang_thai AS tt" if group
          else "MATCH (g:Entity {node_id:$a})-[r:THANH_VIEN]->(o:Entity) RETURN o.node_id AS i, r.tu_nam AS tu, r.den_nam AS den, r.trang_thai AS tt")
    try:
        rows = D['q'](cy, a=a) or []
    except Exception:
        return None
    rows = [r_ for r_ in rows if r_['i'] in D['node']]
    if not rows:
        return None
    kind = 'lau' if m.group(1) == 'lâu' or m.group(2) == 'lâu' else 'ngan' if (m.group(1) or m.group(2)) else 'vao' if m.group(3) else 'roi'
    up = (m.group(3) or m.group(4)) == 'muộn'
    def span(r_):
        den = r_['den'] or (NAM_NAY if r_['tt'] == 'dang' else None)
        return (den - r_['tu']) if r_['tu'] and den and den >= r_['tu'] else None
    val = {'lau': span, 'ngan': span, 'vao': lambda r_: r_['tu'], 'roi': lambda r_: r_['den']}[kind]
    have = [(val(r_), r_) for r_ in rows if val(r_) is not None]
    miss = [r_['i'] for r_ in rows if val(r_) is None]
    A = name_of(a)
    if not have:
        return {'tra_loi': f'Mình chưa có năm gia nhập / rời nhóm của các thành viên {A} nên chưa so được ai ' + {'lau': 'ở lâu nhất', 'ngan': 'ở ngắn nhất', 'vao': 'gia nhập ' + ('muộn' if up else 'sớm') + ' nhất', 'roi': 'rời ' + ('muộn' if up else 'sớm') + ' nhất'}[kind] + '.',
                'cong_cu': 'xep_hang', 'mau': True, 'dap_an': {'co': False, 'ids': [], 'so': 0}}
    rev = kind == 'lau' or (kind in ('vao', 'roi') and up)
    have.sort(key=lambda t: (-t[0] if rev else t[0]))
    best = have[0][0]
    win = [r_ for v, r_ in have if v == best]
    yrs = lambda r_: f"{r_['tu'] or '?'}–{r_['den'] or ('nay' if r_['tt'] == 'dang' else '?')}"
    who = FS.join_words([name_of(r_['i']) for r_ in win]) if hasattr(FS, 'join_words') else ', '.join(name_of(r_['i']) for r_ in win)
    if kind in ('lau', 'ngan'):
        verb = f'gắn bó với {A} ' + ('lâu nhất' if kind == 'lau' else 'ngắn nhất') if group else f'ở {name_of(win[0]["i"])} lâu nhất'
        head = (f'{who} {verb} ({yrs(win[0])}, khoảng {best} năm)' if group else f'{A} {verb} ({yrs(win[0])}, khoảng {best} năm)')
    elif kind == 'vao':
        head = f'{who} gia nhập {A} ' + ('muộn' if up else 'sớm') + f' nhất (năm {best})'
    else:
        head = f'{who} rời {A} ' + ('muộn' if up else 'sớm') + f' nhất (năm {best})'
    lead = 'Trong số thành viên có ghi năm, ' if miss else ''
    tl = lead + head + '.'
    rest = [r_ for v, r_ in have[len(win):len(win) + 3]]
    if rest and kind in ('lau', 'ngan'):
        tl += ' Tiếp theo là ' + ', '.join(f"{name_of(r_['i'])} ({yrs(r_)})" for r_ in rest) + '.'
    if miss:
        ex_ = ', '.join(name_of(i) for i in miss[:3])
        tl += f' Còn {len(miss)} người (như {ex_}) chưa có năm ghi lại nên mình chưa so được.'
    from app.nlu import rule_trace as RT
    RT.hit('R.tham_nien', note=f'{kind}:{best}')
    return {'tra_loi': tl, 'cong_cu': 'xep_hang', 'mau': True, 'dap_an': {'co': True, 'ids': [r_['i'] for r_ in win], 'so': len(win)},
            'thuc_the': [{'id': a, 'name': A}]}


RE_ASK_WORK = re.compile(r'(?i)(?<!\w)(?:bài|ca khúc|album|tác phẩm|single)\s+(?:nào|gì)(?!\w)')
RE_COLLAB = re.compile(r'(?i)(?<!\w)(?:hợp tác|kết hợp|collab|cộng tác|làm việc (?:cùng|chung))(?!\w)')
RE_OUTSIDE_GROUP = re.compile(r'(?i)(?<!\w)(?:ngoài|bên ngoài|ngoại trừ|trừ)\s+(?:các |những )?(?:thành viên )?(?:nhóm|ban nhạc|ban)(?:\s+(?:ra|đó|này|mình|của (?:cô|anh|ông|bà|họ)(?: ấy)?))?(?!\w)')


def collab_outside(x):
    """«(X) có từng hợp tác với ai (ngoài nhóm) không»: hỏi danh sách người hợp tác (khoá hop_tac, không phải hợp mọi quan hệ / đồng
    nghiệp); «ngoài nhóm» → bỏ những người cùng nhóm với X."""
    cau = x.get('cau') or ''
    if not RE_COLLAB.search(cau) or x.get('relation') in ('hop_tac',) and not RE_OUTSIDE_GROUP.search(cau):
        return x
    if x.get('relation') not in (None, 'dong_nghiep', 'hat_cung', 'hop_tac', 'ngoai_danh_muc'):
        return x
    from app.nlu import rule_trace as RT
    y = {**x, 'relation': 'hop_tac', 'catalog': 'hop_tac', 'hop_khoa': None, 'phep': 'liet_ke', '_ep_danh_muc': True}
    if re.search(r'(?i)(?<!\w)(?:ai|những ai|người nào|nghệ sĩ nào)(?!\w)', cau):
        y['type'] = 'list'
    if RE_OUTSIDE_GROUP.search(cau):
        rows = D['q']('MATCH (a:Entity {node_id:$a})-[:THANH_VIEN]-(g:Entity)-[:THANH_VIEN]-(m:Entity) WHERE m.node_id <> $a RETURN DISTINCT m.node_id AS m, g.node_id AS g', a=x['subject']) or []
        y['_ngoai_nhom'] = True
        y['loai_tru'] = list(dict.fromkeys(list(x.get('loai_tru') or []) + [r_['m'] for r_ in rows] + [r_['g'] for r_ in rows]))
    RT.hit('K.hop_tac_cau', 'relation', note=f"{x.get('relation')}->hop_tac" + (':ngoai_nhom' if y.get('loai_tru') else ''))
    return y


OR_VERB = {'viet_cho': r'viết(?: bài| nhạc| lời)?|sáng tác|chấp bút', 'san_xuat': r'sản xuất|phối khí|làm nhạc', 'hop_tac': r'hợp tác|kết hợp|collab'}


def or_keys(x):
    """Khoá hợp khi vế nêu động từ của HAI khoá người → người nối bằng «hay / hoặc / và / lẫn» với một chủ thể đã biết, hỏi vế nhận."""
    if not x.get('subject') or x.get('object') or x.get('thanh_vien') or x.get('hop_khoa') or x.get('type') not in ('list', 'count', 'value', 'other'):
        return None
    if D['node'].get(x['subject'], {}).get('type') not in ('NGUOI', 'NHOM_NHAC'):
        return None
    cau = (x.get('cau') or '').lower()
    hits = sorted(((m.start(), k) for k, p in OR_VERB.items() for m in [re.search(r'(?<!\w)(?:' + p + r')(?!\w)', cau)] if m))
    if len(hits) < 2:
        return None
    (a0, k0), (a1, k1) = hits[0], hits[1]
    if not re.search(r'(?<!\w)(?:hay|hoặc|và|lẫn|cũng như)(?!\w)', cau[a0:a1]) or not re.search(r'(?<!\w)cho(?!\w)', cau[a1:]):
        return None
    return [k0, k1]


def evidence_followup(edges, toi_da=3):
    """«Từ đâu? / sao biết? / chi tiết hơn» sau một câu trả lời: kể lại từng quan hệ vừa nêu kèm câu bằng chứng đã dịch, như lời giải thích."""
    from app.retrieval import dich_bang_chung as DB_
    parts, said = [], 0
    edges = [e for e in edges if e.get('s') in D['node'] and e.get('t') in D['node']]
    with_vi = [e for e in edges if DB_.edge_vi(e['s'], e['t'], e['rel'], 2)]
    edges = with_vi or edges   # ưu tiên quan hệ có câu kể lại được
    for e in edges[:toi_da]:
        if e.get('s') not in D['node'] or e.get('t') not in D['node']:
            continue
        a_, v_ = edge_sentence(e['s'], {'t': e['rel'], 'ra': True, 'p': {}}, e['t'], plain=True)
        vi_ = DB_.edge_vi(e['s'], e['t'], e['rel'], 2)
        if vi_:
            said += 1
            parts.append(f'{a_} {v_}: ' + ' '.join(DB_._sentence_end(v) for v in vi_))
        else:
            parts.append(f'{a_} {v_} – ngoài điều này mình chưa có thêm chi tiết nào.')
    if not parts:
        return None
    if not said:
        a_, v_ = edge_sentence(edges[0]['s'], {'t': edges[0]['rel'], 'ra': True, 'p': {}}, edges[0]['t'], plain=True)
        return {'tra_loi': f'Mình mới biết tới đó thôi: {a_} {v_}' + (' và các quan hệ vừa kể' if len(edges) > 1 else '') + ', ngoài ra mình chưa có thêm chi tiết nào khác.',
                'cong_cu': 'quan_he', 'via': 'bang_chung_dich', 'mau': True}
    lead = 'Mình nói vậy vì ' if said else ''
    tl = (lead + parts[0]) if lead and len(parts) == 1 else ('\n\n'.join(parts))
    if lead and len(parts) > 1:
        tl = 'Mình nói vậy vì:\n\n' + tl
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'via': 'bang_chung_dich', 'mau': True}


def drop_duplicate_lists(text, ty_le=0.8):
    """Câu nhiều vế: bỏ khối danh sách (dòng dẫn + các dòng «•») có tập mục trùng ≥ ty_le (Jaccard) với một khối đã in trước đó
    (vd. cột hồ sơ «Thành viên cũ của X» và khối quan hệ «… là thành viên của X» cùng 18 người); dòng dẫn chung đứng riêng trước khối
    bị bỏ («X có 18 nghệ sĩ liên quan, theo 1 loại quan hệ:») cũng bỏ."""
    paras = (text or '').split('\n\n')
    key = lambda ln: DLG.strip_accents(DLG.canon(re.split(r' \(| – ', ln.strip().lstrip('•').strip())[0]))
    seen, out = [], []
    for p_ in paras:
        items = {key(ln) for ln in p_.split('\n') if ln.strip().startswith('•') and not ln.strip().startswith('• …')}
        if len(items) >= 3 and any(len(items & o) / max(1, len(items | o)) >= ty_le for o in seen):
            from app.nlu import rule_trace as RT
            RT.hit('F.ds_trung', note=str(len(items)))
            if out and out[-1].rstrip().endswith(':') and '•' not in out[-1]:
                out.pop()
            continue
        if len(items) >= 3:
            seen.append(items)
        out.append(p_)
    return '\n\n'.join(out)


def split_among_clause(sub, q, st, cid):
    """Tin nhắn có một vế «trong số đó, <mô tả> là ai» mà LLM chép cả tin nhắn làm «cau» cho mọi ý: tách lại theo vế từ hỏi – vế mô tả thành
    ý lọc trong danh sách vừa hiện, các ý còn lại nhận vế kia; đại từ ở vế kia gắn trễ vào đáp án của ý lọc (không hỏi lại trước khi lọc)."""
    from app.nlu import question_frame as QF_
    prev_ds = [i for i in (((st.get('luot_ct') or [{}])[-1] or {}).get('ds') or []) if i in D['node']]
    full = DLG.canon(q)
    if not prev_ds or not any(DLG.canon(x.get('cau') or '') == full for x in sub):
        return sub
    parts = QF_.wh_clauses(q)
    among = [c for c in parts if among_description(c)]
    rest = [c for c in parts if c not in among]
    if len(among) != 1 or len(rest) != 1:
        return sub
    f_ = QF_.pronoun_features(rest[0])
    head = {'cau': among[0] + ' ?', 'subject': None, 'object': None, 'relation': None, 'type': 'list', 'dang': 'liet_ke', 'constraints': {}, 'mo_ho': [],
            'thanh_vien': [], 'loai_dap_an': 'NGUOI', 'phep': 'liet_ke', 'tham_chieu': True, 'dai_tu_hoi': [], 'hanh_vi': 'hoi', 'loc_trong_ds': True}
    out = [head]
    for x in sub:
        if DLG.canon(x.get('cau') or '') == full:
            if (x.get('constraints') or {}).get('nghe') or (x.get('constraints') or {}).get('quoc_tich') or x.get('relation') in (None, 'cong_ty', 'gioi_thieu'):
                continue   # bản LLM của chính ý lọc
            y = {**x, 'cau': rest[0] + ' ?', 'dai_tu_hoi': [], 'dai_tu_xac_nhan': False, 'thieu_tham_chieu': False}
            if f_ and not f_['tap'] and not NR.named_ids(rest[0]):
                y.update({'subject': None, 'tu_y_truoc': 0, 'tu_y_truoc_cau': head['cau'], 'dai_tu_dt': {**f_, 'loai': sorted(f_['loai'])}})
            out.append(y)
        else:
            out.append(x)
    from app.nlu import rule_trace as RT
    RT.hit('L.tach_ve_trong_ds', note=str(len(out)))
    _trace(cid, tach_ve_trong_ds=[y.get('cau') for y in out])
    return out


def among_description(cau):
    """Mô tả để lọc trong danh sách vừa hiện («trong số đó, ông nhà sản xuất người Thụy Điển là ai»): {'nghe', 'gioi', 'nuoc', 'mo_ta'}
    hoặc None nếu vế còn nói điều gì khác (một quan hệ / thuộc tính) ngoài mô tả + từ hỏi."""
    from app.program import dispatcher as PDISP_
    from app.core import catalog_answers as CA_
    m_a = PDISP_.RE_AMONG.search(cau or '')
    if not m_a or NR.named_ids(cau):
        return None
    rest = (cau[:m_a.start()] + ' ' + cau[m_a.end():])
    job = RE_DESC_JOB.search(rest)
    nat = CA_.RE_NATION.search(rest)
    nat = nat if nat and nat.group(1)[:1].isupper() else None
    if not job and not nat:
        return None
    gm = None
    if job:
        gm = re.search(r'(?i)(?<!\w)(ông|anh|chú|bà|cô|chị)\s+$', rest[:job.start()])
    nat_txt = None
    if nat:
        w2 = nat.group(1).split()
        nat_txt = 'người ' + (' '.join(w2[:2]) if len(w2) > 1 and w2[1][:1].isupper() else w2[0])
    parts = [job.group(0) if job else None, nat_txt]
    left = rest
    for p_ in [p for p in parts if p] + ([gm.group(0)] if gm else []):
        left = left.replace(p_, ' ', 1)
    left = RE_DESC_REST.sub(' ', re.sub(r'[^\w\s]', ' ', left))
    if len(left.split()) > 1:
        return None
    g_ = None
    if gm:
        g_ = 'nam' if gm.group(1).lower() in ('ông', 'anh', 'chú') else 'nu'
    return {'nghe': job.group(0).lower() if job else None, 'gioi': g_, 'nuoc': nat, 'nuoc_txt': nat_txt, 'mo_ta': ' '.join(p for p in parts if p)}


def among_filter_tier1(x, prev_ds):
    """Lọc danh sách vừa hiện theo mô tả: nghề (tt_nghe_nghiep / loại phụ), quốc tịch (tt_quoc_tich, như nation_filter), giới (khớp mềm)."""
    from app.core import catalog_answers as CA_
    from app.nlu import rule_trace as RT
    d_ = among_description(x.get('cau') or '') if DOM.INTL else None
    if not d_:
        return None
    items = [{'id': i} for i in prev_ds if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
    if d_['nuoc']:
        items, _ = CA_.nation_filter(items, d_['nuoc_txt'])
    if d_['nghe']:
        w_ = DLG.strip_accents(d_['nghe'].replace('producer', 'nhà sản xuất'))
        w_ = re.sub(r'^(tay|nghe si) ', '', w_)
        job_ = lambda i: DLG.strip_accents(str(((D.get('TT') or {}).get(i) or {}).get('nghe_nghiep') or '').lower())
        items = [it for it in items if w_ in job_(it['id'])]
    if d_['gioi']:
        items = [it for it in items if DLG.NCTX.GENDER.get(it['id']) in (None, d_['gioi'])]
    ids = [it['id'] for it in items]
    RT.hit('L.trong_ds', note=f"{d_['mo_ta']}:{len(ids)}")
    desc = d_['mo_ta']
    if not ids:
        return {'tra_loi': f'Trong số những người vừa nêu, mình không thấy ai là {desc}.', 'cong_cu': 'quan_he', 'mau': True,
                'dap_an': {'co': False, 'ids': [], 'so': 0, 'trang_thai': 'CHUA_GHI_NHAN'}}
    if len(ids) == 1:
        tl = f'Trong số đó, {desc} là {name_of(ids[0])}.'
    else:
        tl = FS.list_block(f'Trong số đó, có {len(ids)} {desc}', [name_of(i) for i in ids])
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'mau': True, 'dap_an': {'co': True, 'ids': ids, 'so': len(ids)},
            'thuc_the': [{'id': i, 'name': name_of(i)} for i in ids[:6]]}


def bind_prev_answer(x, sub, rs, k_x, st, cid):
    """Gắn trễ đại từ / cụm «người … đó» vào ĐÁP ÁN của ý trước trong cùng tin nhắn (NLU đã để trống chủ thể và ghi ràng buộc
    tu_y_truoc / dai_tu_dt). Lọc đáp án theo đặc trưng đại từ (loại, giới; giới chưa rõ thì cho qua): còn một → chủ thể; còn nhiều → tập;
    không còn ai → nói rõ chưa xác định được. Trả (khung mới, câu trả lời thay thế hoặc None)."""
    from app.nlu import question_frame as QF_
    from app.nlu import khung_o as KO
    from app.nlu import rule_trace as RT
    want = DLG.canon(x.get('tu_y_truoc_cau') or '')
    order = [k for k in range(min(k_x, len(rs)) - 1, -1, -1)]
    pick = next((k for k in order if want and DLG.canon(sub[k].get('cau') or '') == want), None)
    if pick is None:
        pick = next((k for k in order if ((rs[k] or {}).get('dap_an') or {}).get('ids')), None)
    f = dict(x.get('dai_tu_dt') or {})
    f['loai'] = set(f.get('loai') or ('NGUOI', 'NHOM_NHAC'))
    f['gia'] = False
    ids = [i for i in (((rs[pick] or {}).get('dap_an') or {}).get('ids') or [] if pick is not None else []) if i in D['node']]
    ok = [i for i in ids if QF_.pronoun_filter(f, i)]
    _trace(cid, gan_y_truoc={'cau': x.get('cau'), 'y': pick, 'ung': ids[:6], 'hop': ok[:6]})
    if len(ok) == 1:
        y = dict(x)
        KO.ghi_o(y, 'subject', ok[0], 'giai_dai_tu', 'y_truoc')
        y['subject'] = ok[0]
        if y.get('relation') in DLG.MEANING:
            y['relation'] = QF_.relation_for_anchor_type(y['relation'], D['node'][ok[0]].get('type'))
        g_ = DLG.NCTX.GENDER.get(ok[0])
        if f.get('tu') and (not f.get('gioi') or not g_ or g_ == f['gioi']) and QF_.pronoun_features(x.get('cau') or ''):
            st.setdefault('chuoi_tham_chieu', {})[QF_.pronoun_key({**f, 'gia': False})] = {'id': ok[0], 'luot': st.get('luot_so') or 0}
        RT.hit('B.y_truoc', 'subject', k_x, note='gan:' + ok[0])
        return y, None
    if len(ok) >= 2:
        RT.hit('B.y_truoc', 'thanh_vien', k_x, note=f'tap:{len(ok)}')
        return {**x, 'subject': None, 'thanh_vien': ok[:6], 'tap_phep': 'tung_neo'}, None
    RT.hit('B.y_truoc', note='khong_gan')
    who_ = (f.get('tu') or 'người đó')
    return x, {'tra_loi': f'Vì chưa xác định được «{who_}» là ai nên phần này mình chưa trả lời được.', 'cong_cu': 'quan_he', 'mau': True,
               'dap_an': {'co': False, 'trang_thai': 'CHUA_GHI_NHAN', 'ids': []}}


def chain_prev_answer(x, prev, r_prev, q):
    clause = x.get('cau') or ''
    m = RE_ROLE_REF.search(clause)
    if not m or x.get('object') and x['object'] in NR.named_ids(clause):
        return x
    ids = [i for i in ((r_prev or {}).get('dap_an') or {}).get('ids') or [] if i in D['node'] and i not in (prev.get('subject'), prev.get('object'))]
    if len(ids) != 1 or D['node'][ids[0]].get('type') not in ('NGUOI', 'NHOM_NHAC'):
        return x
    if x.get('subject') in NR.named_ids(clause):
        return x
    from app.nlu import frame_check as FC, rule_trace as RT
    # Danh từ vai («người sáng tác») gọi thực thể theo quan hệ ý trước tìm ra nó: khoá ý trước làm gợi ý hoà điểm cho C.1.
    y = {**x, 'subject': ids[0], 'object': None, 'relation': prev.get('catalog') or prev.get('relation'), 'an_so': None, 'catalog': None, 'hop_khoa': None, '_ep_danh_muc': None}
    try:
        F_ = FC.run('loai_vai', {'sub': [y]}, FC.Ctx(clause, clause, {}), only=('C.1',))
        y = F_['sub'][0]
    except Exception as ex_:
        print('noi y loi:', ex_)
    if not (y.get('_ep_danh_muc') or y.get('hop_khoa')):
        return x
    RT.hit('Y.noi', note=ids[0])
    return y

EDGE_PROP = ('bai', 'nam', 'mua', 'vai_tro', 'thu_hang', 'hinh_thuc')


def edge_props(canh):
    es = [{'s': e['s'], 't': e['t'], 'rel': e['rel']} for e in canh[:40] if e.get('s') and e.get('t') and e.get('rel')]
    if not es:
        return []
    try:
        rs = D['q']("UNWIND $es AS e MATCH (a:Entity {node_id:e.s})-[r]-(b:Entity {node_id:e.t}) WHERE type(r) = e.rel "
                    "RETURN e.s AS s, e.t AS t, e.rel AS rel, r.bai AS bai, r.nam AS nam, r.mua AS mua, r.vai_tro AS vai_tro, r.thu_hang AS thu_hang, r.hinh_thuc AS hinh_thuc", es=es) or []
    except Exception:
        return []
    return [{k: v for k, v in dict(r_).items() if v not in (None, '', [])} for r_ in rs]


def typed_values(tl, sub):
    out = {}
    for x in sub or []:
        for k, v in (x.get('constraints') or {}).items():
            if k in ('mua', 'nam') and v not in (None, '', []):
                out.setdefault(k, str(v[0] if isinstance(v, list) else v))
    mua = set(re.findall(r'(?i)(?<!\w)mùa\s+(\d+)(?!\d)', tl or ''))
    if 'mua' not in out and len(mua) == 1:
        out['mua'] = mua.pop()
    nam = set(re.findall(r'(?<!\d)((?:19|20)\d\d)(?!\d)', tl or ''))
    if 'nam' not in out and len(nam) == 1:
        out['nam'] = nam.pop()
    contest = [i for x in sub or [] for i in (x.get('subject'), x.get('object')) if i and D['node'].get(i, {}).get('type') == 'CUOC_THI']
    if contest:
        out['cuoc_thi'] = contest[0]
    return out




DETAIL_LIST_CAP = 12


def detail_tier1(st, x):
    """Trả lời câu hỏi tiếp về một chi tiết của quan hệ lượt trước (khung phep=chi_tiet): đọc chi tiết đã lấy, thiếu thì truy lại theo khai báo,
    vẫn thiếu thì nói rõ nguồn chưa ghi."""
    from app.nlu import relation_catalog as CAT
    from app.retrieval import chi_tiet as CT
    key = CAT.base_key(x.get('relation')) or x.get('relation')
    ten, s_, o_ = x.get('thuoc_tinh'), x.get('subject'), x.get('object')
    if not key or key not in CAT.CATALOG or not ten or not s_:
        return None
    prev = [dict(p, ct=dict(p.get('ct') or {})) for p in st.get('chi_tiet_truoc') or []
            if p.get('khoa') == key and s_ in (p['a'], p['b']) and (not o_ or o_ in (p['a'], p['b']))]
    if not prev and o_:
        x_ = CT.cho_cap(key, s_, o_)
        if x_['co_canh']:
            prev = [CT.ban_ghi(x_)]
    if not prev:
        return None
    nhan = CAT.CHI_TIET_TEN.get(ten, (ten,))[0]
    verb = CAT.WORDING.get(key, ('liên quan tới',))[0]
    nm = lambda i: name_of(i) if i in D['node'] else str(i).split(':', 1)[-1]
    rows = []
    for p in prev[:DETAIL_LIST_CAP]:
        if not p['ct'].get(ten) and p['b'] in D['node']:
            got = CT.cho_cap(key, p['a'], p['b'], chi={ten})['ct'].get(ten)
            if got:
                p['ct'][ten] = got
        rows.append(p)
    record_details(rows)
    record_evidence(arc=[{'s': p['a'], 't': p['b'], 'rel': e['rel']} for p in rows for e in p.get('canh') or [] if e.get('rel')], neo=[s_] + ([o_] if o_ else []))
    vals = [v for p in rows for v in (p['ct'].get(ten) or {}).get('gt') or []]
    other = lambda p: p['b'] if p['a'] == s_ else p['a']
    if len(rows) == 1:
        p = rows[0]
        sent = f'{nm(p["a"])} {verb} {nm(p["b"])}'
        d_ = p['ct'].get(ten)
        if d_ and len(d_['gt']) > 3:
            tl = FS.list_block(f'{sent}, {nhan} ({d_["tong"]})', d_['gt'][:10]) + (f'\n   • … và {d_["tong"] - 10} {nhan} khác' if d_['tong'] > 10 else '')
        elif d_:
            tl = f'{sent} – {CT.mo_ta({ten: d_})}.'
        else:
            rest = CT.mo_ta({k: v for k, v in p['ct'].items() if k != ten})
            t_ = CT.cau_thieu(ten, sent)
            tl = t_[:1].upper() + t_[1:] + (f', nhưng có ghi {rest}' if rest else '') + '.'
    else:
        lines = [f'{nm(other(p))} – ' + (CT.mo_ta({ten: p['ct'][ten]}) if p['ct'].get(ten) else (f'chưa rõ {nhan}' if DOM.INTL else f'nguồn chưa ghi {nhan}')) for p in rows]
        tl = FS.list_block(f'{nhan.capitalize()} theo từng mục ({nm(s_)} {verb if rows[0]["a"] == s_ else CAT.WORDING.get(key, ("", "liên quan tới"))[1]} …)', lines)
        if len(prev) > len(rows):
            tl += f'\n   • … và {len(prev) - len(rows)} mục khác'
    ids = [other(p) for p in rows if other(p) in D['node']]
    return {'tra_loi': tl, 'cong_cu': 'quan_he', 'via': 'chi_tiet', 'mau': True, '_thuoc_tinh': ten,
            'dap_an': {'co': bool(vals), 'ids': ids, 'gia_tri': vals, 'trang_thai': HAS if vals else NOT_YET},
            'thuc_the': [{'id': i, 'name': name_of(i)} for i in [s_] + ids[:5] if i in D['node']]}


def shown_list(tl, wl=()):
    out = []
    key = lambda t: DLG.strip_accents(DLG.canon(re.sub(r'\s*\([^)]*\)', '', DLG.orig(t))))
    wl_names = {}
    for i in wl:
        if i in D['node']:
            wl_names.setdefault(key(D['node'][i]['name']), i)
    for d in (tl or '').splitlines():
        s_ = d.strip()
        if not s_.startswith('•') or s_.startswith('• …'):
            continue
        name_ = re.split('\\s*[(\\[–:]|\\s+-\\s+', s_.lstrip('• ').strip())[0].strip(' .,;«»')
        k_ = key(name_)
        x = wl_names.get(k_)
        if not x and name_:
            ids_ = _ids_for_name(name_)
            if not ids_:
                for m_ in NR.spans(s_):
                    ids_ = _ids_for_name(m_)
                    if ids_:
                        break
            x = next((i for i in ids_ if i in wl), ids_[0]) if ids_ else None
        out.append(x)
        if len(out) >= 60:
            break
    return out
NUM_IDEAS = contextvars.ContextVar('SO_Y', default=1)
PARTIAL_NOTE = contextvars.ContextVar('PARTIAL_NOTE', default=None)
Y_NLU = contextvars.ContextVar('Y_NLU', default=())
GT_NLU = contextvars.ContextVar('GT_NLU', default=False)
FRAME_TYPES = contextvars.ContextVar('FRAME_TYPES', default=())
ANS_TYPE = contextvars.ContextVar('ANS_TYPE', default=None)

RE_NEGATION_UNACC = re.compile('(?i)(?<!\\w)(?:không|chưa từng|chưa hề|chưa bao giờ|chẳng|đâu có|làm gì có|không hề)(?!\\w)')

def contradicts_previous(res, st, q):
    polarity = st.get('cuc_truoc')
    if not isinstance(polarity, bool) or not res or not res.get('sub') or not st.get('nlu_truoc'):
        return False
    if res.get('hanh_vi') != 'khang_dinh' and '?' in (q or ''):
        return False
    pair_prev = {frozenset((x['subject'], x['object'])) for x in st['nlu_truoc'] if x.get('subject') and x.get('object')}
    pair = {frozenset((x['subject'], x['object'])) for x in res['sub'] if x.get('subject') and x.get('object')}
    if not pair or not pair <= pair_prev:
        return False
    return (not RE_NEGATION_UNACC.search(q or '')) != polarity

def _norm_rep(t):
    return re.sub('\\s+', ' ', DLG.strip_accents(re.sub('[^\\w\\s]', ' ', (t or '').lower()))).strip()

def _log_feedback(cid, q, st, r, reason):
    try:
        with open(Path(__file__).resolve().parent.parent.parent / 'logs' / 'phan_hoi.jsonl', 'a') as f:
            f.write(json.dumps({'t': time.strftime('%Y-%m-%d %H:%M:%S'), 'cid': cid, 'ly_do': reason, 'q': q, 'truoc': (st.get('luot_truoc') or {}), 'nlu_truoc': [{k: x.get(k) for k in ('subject', 'object', 'relation', 'type')} for x in st.get('nlu_truoc') or []], 'tra_loi': r.get('tra_loi')}, ensure_ascii=False, default=str) + '\n')
    except Exception:
        pass
THRESHOLD_REPEAT = 0.9
ACT_TURN = contextvars.ContextVar('HANH_VI_LUOT', default='hoi')
SENTENCE_RECORD = 'Mình ghi nhận ý của bạn. Theo những gì mình có thì kết quả vẫn như mình vừa nói; thông tin của mình về phần này có thể còn thiếu, nên hiện mình chưa có bằng chứng để xác nhận điều bạn nói. Nếu bạn nhớ tên bài hay chương trình cụ thể, bạn nói để mình kiểm theo đó nhé.'

def _finish_turn(st, cid, q_raw_, r):
    import difflib
    r.setdefault('ngu_canh', 'nlu')
    note_ = PARTIAL_NOTE.get()
    if note_ and isinstance(r.get('tra_loi'), str) and note_ not in r['tra_loi']:
        r['tra_loi'] = note_ + '\n\n' + r['tra_loi']
        PARTIAL_NOTE.set(None)
    if isinstance(r.get('thuc_the'), list):
        seen_ = set()
        r['thuc_the'] = [x for x in r['thuc_the'] if not (isinstance(x, dict) and x.get('id') and (x['id'] in seen_ or seen_.add(x['id'])))]
    first_ = next((x.get('id') for x in r.get('thuc_the') or [] if isinstance(x, dict) and x.get('id') in D['node']), None)
    if first_ and isinstance(r.get('tra_loi'), str) and r.get('cong_cu') != 'lam_ro':
        from app.generation import wording as WD_
        r['tra_loi'] = WD_.drop_identity(r['tra_loi'], [name_of(first_), DLG.orig(name_of(first_))])
        r['tra_loi'] = re.sub(r'^(\W*)(?:Anh|Chị|Cô|Ông|Bà) (?:ấy|ta)(?=\s)', lambda m: m.group(1) + name_of(first_), r['tra_loi'], count=1)
    if isinstance(r.get('tra_loi'), str) and r.get('cong_cu') not in ('lam_ro', 'chao', 'ngoai_pham_vi'):
        from app.generation import wording as WD
        r['tra_loi'] = WD.finalize(r['tra_loi'])
        if tuple(FRAME_TYPES.get() or ()) == ('value',):
            r['tra_loi'] = WD.value_only(r['tra_loi'], q_raw_)
    prev_ = (st.get('luot_truoc') or {}).get('a') or ''
    from app.nlu import question_frame as QF_
    declarative_ = '?' not in (q_raw_ or '') and not QF_.RE_WH_CLAUSE.search(q_raw_ or '')
    if r.get('tra_loi') and prev_ and r.get('cong_cu') not in ('lam_ro', 'chao', 'ngoai_pham_vi') and not st.get('_khung_doi') and (st.get('_phan_doi') == q_raw_ or ACT_TURN.get() in ('phan_doi', 'khang_dinh', 'xac_nhan') or declarative_):
        new_ = re.sub('^[^:\\n]{0,50}:\\s*', '', r['tra_loi'][:800])
        if max(difflib.SequenceMatcher(None, _norm_rep(prev_), _norm_rep(x)).ratio() for x in (r['tra_loi'][:800], new_)) >= THRESHOLD_REPEAT:
            _log_feedback(cid, q_raw_, st, r, 'lap_lai')
            r = {**r, 'tra_loi': SENTENCE_RECORD, 'via': 'ghi_nhan'}
        elif st.get('_phan_doi') == q_raw_:
            _log_feedback(cid, q_raw_, st, r, 'phan_doi')
    bc_ = EVIDENCE.get()
    if bc_ and (bc_['canh'] or bc_['duong'] or bc_.get('diem') or bc_.get('neo')) and r.get('cong_cu') not in ('lam_ro', 'chao', 'ngoai_pham_vi'):
        r['bang_chung'] = bc_
    ps_ = PATH_TURN.get()
    if ps_ and r.get('tra_loi') and (r.get('cong_cu') != 'lam_ro'):
        name_ans = DLG.strip_accents(DLG.canon(r['tra_loi']))
        ps_ = [p for p in ps_ if all((DLG.strip_accents(DLG.canon(DLG.orig(n['name']))) in name_ans for n in p['nodes'][1:-1]))]
        if ps_:
            r['du_lieu'] = {**(r.get('du_lieu') or {}), 'paths': ps_}
    if r.get('tra_loi'):
        st['luot_truoc'] = {'q': q_raw_, 'a': r['tra_loi'][:800]}
    st.setdefault('history', []).append({'q': q_raw_, 'a': r.get('tra_loi'), 'ids': list(st.get('chu_the_gon') or [])})
    st['history'] = st['history'][-6:]
    g_ = dict(DLG.HOUR.get() or {})
    if T_TURN.get():
        g_['tong'] = round(time.time() - T_TURN.get(), 3)
    _trace(cid, cuoi=r.get('tra_loi'), via=r.get('via'), ghi_chu=r.get('ghi_chu_manh'), gio=g_, llm=list(DLG.LLM_LOG.get() or []))
    r['vet'] = dict(VET.get(cid, {}))
    try:
        with open(Path(__file__).resolve().parent.parent.parent / 'logs' / 'manh_vet.jsonl', 'a') as f:
            f.write(json.dumps({'cid': cid, **r['vet']}, ensure_ascii=False, default=str) + '\n')
    except Exception:
        pass
    return r
VET = {}

def _trace(cid, **kw):
    VET.setdefault(cid, {}).update(kw)

def rule_resolved_person(r0, call=(), sex=None):
    if r0.get('cong_cu') in ('lam_ro', 'gop', 'khong_thay', 'chao', 'ngoai_pham_vi', None):
        return None
    tt = list(dict.fromkeys((x.get('id') for x in r0.get('thuc_the') or [] if isinstance(x, dict) and x.get('id') in D['node'] and (D['node'][x['id']]['type'] == 'NGUOI'))))
    if len(tt) != 1 or (sex and DLG.NCTX.GENDER.get(tt[0]) and (DLG.NCTX.GENDER[tt[0]] != sex)):
        return None
    return tt[0] if not call or tt[0] in call else None

def _answer(q, cid, use_llm=True, ids_schema=None, type_add=None, clarify_list=None):
    T_TL.set(time.time())
    nlu_ = NLU_SAN.pop(cid, None)
    vet_nlu = (VET.get(cid) or {}).get('nlu')
    keep_ = {k: (VET.get(cid) or {}).get(k) for k in ('ung_vien', 'tang1_cap', 'tang1_y', 'y_thua') if (VET.get(cid) or {}).get(k) is not None}
    VET[cid] = {'q': q, 'ids_luoc': [name_of(i) for i in ids_schema or []], **keep_}
    if vet_nlu:
        VET[cid]['nlu'] = vet_nlu
    if nlu_:
        r0 = nlu_['r0']
        ids_schema = nlu_['ids']
        clarify_list = None
        VET[cid]['ids_luoc'] = [name_of(i) for i in ids_schema]
    else:
        return {'tra_loi': 'Mình chưa hiểu rõ câu hỏi. Bạn nói lại giúp mình nhé.', 'cong_cu': 'lam_ro', 'via': 'manh'}
    _trace(cid, luat={'cong_cu': r0.get('cong_cu'), 'hieu': r0.get('hieu'), 'thuc_the': [x.get('name') for x in r0.get('thuc_the') or []][:3]})
    if clarify_list:
        x_ = rule_resolved_person(r0, clarify_list.get('tap') or (), clarify_list.get('gioi'))
        if not x_:
            return {'tra_loi': DLG._candidate_list(clarify_list['goi'][:4], f'Câu trả lời trước có {clarify_list['so']} người. Bạn hỏi về ai, ví dụ:'), 'cong_cu': 'lam_ro', 'via': 'manh', 'ngu_canh': type_add, 'lam_ro': None}
        ids_schema = [x_]
        _trace(cid, hop_nhat_luat=name_of(x_))
    if not use_llm or r0.get('cong_cu') == 'loc_nguoc':
        return r0
    if r0.get('cong_cu') in ('chao', 'ngoai_pham_vi') or (r0.get('cong_cu') == 'khong_thay' and (not DLG.find_mentions(r0.get('hieu') or q)) and (not re.search('\\?|ai|gì|nào|bao|mấy|đâu|không|ko\\b', q.lower()))):
        tl = small_talk(q, cid)
        return {**r0, 'tra_loi': tl, 'via': 'tro_chuyen', 'goi_y': r0.get('goi_y')} if tl else r0
    qh = r0.get('hieu') or q
    st = DLG.STATE.get(cid) or {}
    before = st.get('manh_truoc') or {}
    kk_raw = []
    ms_raw = DLG.find_mentions(q, kk_raw)
    ms = NR.spans(qh)
    continue_ = False
    from app.nlu import constraint_matcher
    rel_match = []
    for yn_ in Y_NLU.get():
        if yn_ in DLG.MEANING:
            rel_match += [t for t, _ in DLG.MEANING[yn_][1] if t in constraint_matcher.QH]
        elif yn_ in constraint_matcher.QH:
            rel_match.append(yn_)
    rel_match = list(dict.fromkeys(rel_match))[:8]
    edge_ = [r for r in rel_match if constraint_matcher.QH[r]['loai'] == 'canh']
    edge_type = sorted(set(edge_))
    pipeline = (['nguoi'] if any((constraint_matcher.QH[r]['loai'] == 'thuoc_tinh' for r in rel_match)) or not rel_match else []) + [m_ for m_, v in PIPELINE.items() if set(edge_) & set(v)]
    new_name = [DLG.canon(DLG.orig(m)) for m in ms]
    new = clues(qh) + new_name
    pick, clarify, absent = (list(dict.fromkeys((i for i in ids_schema or [] if i in D['node']))), None, None)
    cc0 = r0.get('cong_cu')
    if cc0 == 'lam_ro' and 'có thể là' in (r0.get('tra_loi') or ''):
        return r0
    if not pick and r0.get('thuc_the'):
        pick = [x['id'] for x in r0['thuc_the'] if x.get('id') in D['node']][:3]
    if any((D['node'][i]['type'] in ('GIAI_THUONG', 'CUOC_THI') for i in pick)):
        pipeline = list(dict.fromkeys(pipeline + ['cuoc_thi']))
    if clarify:
        if r0.get('cong_cu') in ('lam_ro', 'gop'):
            return r0
        m, sat = clarify
        return {**r0, 'tra_loi': DLG._candidate_list(sat, f'Có vài người tên {m}:'), 'cong_cu': 'lam_ro', 'lam_ro': None, 'via': 'manh'}
    if not pick:
        return answer_from_retrieval(q, qh, r0, cid) or r0
    if cc0 == 'chuong_trinh' and (r0.get('dap_an') or {}).get('ids') is not None and (re.search('(?i)(?<!\\w)(?:cả|chung|đều|vừa|hoặc|nhiều nhất|ít nhất)(?!\\w)', q) or (re.search('(?i)(?<!\\w)(?:nào|bao nhiêu)(?!\\w)', q) and len([i for i in pick if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC')]) != 1)):
        return r0
    r_template = None if st.get('_phan_doi') else route(q, qh, r0, pick, type_add, cid)
    if r_template:
        return r_template
    name_text = {DLG.canon(DLG.orig(D['node'][i]['name'])) for i in pick}
    new = clues(qh) + [m_ for m_ in new_name if not any((m_ in t_ or t_ in m_ for t_ in name_text))]
    tier = split_tiers(q, qh, rel_match, r0, continue_, before, frame_has=isinstance((r0.get('dap_an') or {}).get('co'), bool))
    nhoms, column_, edge_type, kind_tier = (tier['nhom'], tier['cot'], tier['canh'], tier['kieu'])
    tier3 = kind_tier == 'gioi_thieu'
    target_type_ = None if tier3 else DLG.target_type(qh, ms)
    off = sorted({t2 for v in TIERS.GROUP.values() for t2 in v['canh'] or {}} | {t2 for v in PIPELINE.values() for t2 in v})
    table, add_hs, structured_answer, really_correct = ([], [], [], [])
    if tier3:
        ns = TIERS.BUDGET['gioi_thieu']
        for k_i, i in enumerate(pick):
            if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC'):
                table += profile_lines(i, None)
            elif D['node'][i]['type'] in ('BAI_HAT', 'ALBUM'):
                table += [d for d in profile_lines(i, None) if '|' in d] + TIERS.song_lines(i)
            TT_GT = ['SANG_TAC_BAI', 'TRINH_BAY', 'SONG_CA', 'HOP_CA', 'DOAT_GIAI', 'DE_CU_GIAI', 'THAM_GIA_CUOC_THI', 'DAT_GIAI_CUOC_THI']
            off_ = TT_GT + [t_ for t_ in off if t_ not in TT_GT]
            part_ = [prioritize(edge_lines(i, [t_], direction={'SANG_TAC': '>'}), new) for t_ in off_]
            table += [d for L in part_ for _, d in L[:ns['moi_loai']]][:ns['tong'] if k_i == 0 else ns['phu']]
    else:
        cands = []
        object_phrase = object_only_ids(q, pick)
        for i in pick:
            cands += [u_ for u_ in candidate_lines(i) if i not in object_phrase or u_.get('b') in pick]
        ctx = scoring_context(q, qh, pick, ms, r0, new)
        score_, ct_ = TIERS.score_lines(cands, qh, drop_name=[name_of(i) for i in pick if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC')], relation=ctx['quan_he'], other=set(pick), alias=ctx['ten'], head_new=ctx['dau_moi'], nhoms=nhoms)
        if target_type_:
            score_ = [d_ * (0.3 if u_.get('b') and D['node'].get(u_['b'], {}).get('type') not in target_type_ else 1.0) for d_, u_ in zip(score_, cands)]
        khung_ = answer_frame(r0, pick, qh)
        num_ideas = max(1, NUM_IDEAS.get())
        k_ = TIERS.K['co_khong'] if kind_tier == 'co_khong' else (TIERS.K['liet_ke_co_khung'] if (khung_ or {}).get('ten') else TIERS.K['liet_ke']) if DLG.RE_FULL.search(q) or RE_EXPAND_HEAD.match(q) else TIERS.K['thuong']
        k_ = min(40, k_ * num_ideas)
        fetch = TIERS.pick_lines(cands, score_, k_, keep_new_text=pick)
        sel = [cands[j] for j in fetch]
        for i in pick:
            chosen_column = [u_['t'][3:] for u_ in sel if u_['chu'] == i and u_['t'].startswith('tt:')]
            if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC') or chosen_column:
                table += [d for d in profile_lines(i, chosen_column) if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC') or '|' in d]
        nth_group = {}
        for u_ in sel:
            nth_group.setdefault((u_['chu'], u_['t']), len(nth_group))
        table += [u_['dong'] for u_ in sorted(sel, key=lambda x: nth_group[x['chu'], x['t']]) if not u_['t'].startswith('tt:')]
        _trace(cid, cham=[(round(score_[j], 2), cands[j]['dong'][:90]) for j in fetch[:12]])
        if kind_tier == 'co_khong' and (r0.get('dap_an') or {}).get('co') is False:
            for x_ in pick[1:]:
                j_ = next((j for j in fetch if cands[j]['chu'] == x_ and ct_[j]['quan_he'] > 0 and (not cands[j]['t'].startswith('tt:'))), None)
                if j_ is not None:
                    really_correct.append('KIỂM CHỨNG: dữ kiện đúng – ' + ' '.join((p_.strip() for p_ in cands[j_]['dong'].split('|'))) + ' – nêu điều này sau chữ «Không».')
        edge_ask = {r_ for r_ in rel_match if r_ in edge_relations()}
        if edge_ask:
            ask_ = sorted([(score_[j], (u_['b'], u_['dong'])) for j, u_ in enumerate(cands) if u_['t'] in edge_ask and u_.get('b')], key=lambda x: -x[0])[:40]
            structured_answer += [b for b, _ in best([x for _, x in ask_], new)]
        column_ask = TIERS.columns([n for n in nhoms if TIERS.GROUP[n]['cot']]) or []
        edge_sel = [u_ for u_ in sel if u_.get('b') and D['node'].get(u_['b'], {}).get('type') == 'NGUOI' and (u_['chu'] in pick)]
        if column_ask and kind_tier != 'co_khong' and (not any((D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC') for i in pick))):
            add_hs += [u_['b'] for u_ in edge_sel][:3]
    list_ = [b for i in pick for b, _ in edge_lines(i, edge_type)][:120] if edge_type else []
    list_ += [b for i in pick for b, _ in edge_lines(i, sorted({t for v in PIPELINE.values() for t in v}))][:300] + list(add_hs)
    for b in dict.fromkeys(add_hs):
        if b not in pick:
            table += profile_lines(b, column_ask)
    with DLG.timed('truy_hoi_tong'):
        xl_ = not (Y_SUB.get() and all((t_ in ('yes_no', 'value') for t_, _, _, _ in Y_SUB.get())) and (r0.get('dap_an') or {}))
        truy_ = dedupe_passages(retrieved_passages(qh, pick, ms, kind_tier, max(1, NUM_IDEAS.get()), cid, xl_))
        dap_ = r0.get('dap_an') or {}
        if not GT_NLU.get() and (r0.get('mau') or dap_.get('co') is True or dap_.get('ids') or dap_.get('gia_tri')):
            _trace(cid, bo_doan_van={'ly_do': 'y_da_co_dap_an_do_thi', 'so_doan': len(truy_)})
            truy_ = []
    _trace(cid, tang={'kieu': kind_tier, 'nhom': nhoms, 'dich': sorted(target_type_ or [])})
    NAME_TYPE_ = {'GIAI_THUONG': 'giải thưởng', 'CUOC_THI': 'cuộc thi / chương trình', 'NHOM_NHAC': 'nhóm nhạc', 'CONG_TY': 'công ty', 'BAI_HAT': 'bài hát', 'ALBUM': 'album', 'NGUOI': 'người'}
    table = [f'{name_of(i)} | là | {NAME_TYPE_.get(D['node'][i]['type'], D['node'][i]['type'])}' for i in pick if D['node'][i]['type'] != 'NGUOI'] + table
    full_ = set()
    if FULL_ATTR():
        ds_ = list(dict.fromkeys(list(pick) + [i for i in (before.get('ids') or [])[:1] if i in D['node']]))
        full_ = full_facts(ds_, set(edge_type) | set(rel_match or []), BUDGET_ATTR() - len('\n'.join(truy_)))
        table = [f'{name_of(i)} | là | {NAME_TYPE_.get(D['node'][i]['type'], D['node'][i]['type'])}' for i in pick if D['node'][i]['type'] != 'NGUOI'] + [d for d in table if d.startswith(tuple((f'{name_of(p_)} | chưa từng' for p_ in pick)))] + full_ + truy_
        full_ = set(full_)
    _trace(cid, _dap_ct=structured_answer)
    person_ = [i for i in pick if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC')]
    for g in [i for i in pick if D['node'][i]['type'] in ('GIAI_THUONG', 'CUOC_THI')]:
        for p_ in person_:
            if not D['q']('MATCH (a:Entity {node_id:$a})--(b:Entity {node_id:$b}) RETURN 1 AS x LIMIT 1', a=p_, b=g):
                table.insert(0, f'{name_of(p_)} | chưa từng nhận giải hay tham gia | {name_of(g)}')
    kc, pair = verify(pick, qh)
    _trace(cid, cap_khong=[(a, b) for a, b, typ in pair if not typ])
    if absent:
        from app.nlu import constraint_matcher
        kc = [f'KIỂM CHỨNG: mình CHƯA có thông tin về «{constraint_matcher.QH[absent[1]]['cach_noi'][0]}» của {name_of(absent[0])}.'] + kc
    khung = answer_frame(r0, pick, qh)
    from app.retrieval import profile as PROF
    pb, vet_pb = PROF.rebut(q, pick, ms_raw)
    _trace(cid, phan_bien=vet_pb)
    xh = []
    for text_ in [i for i in pick if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')][:4]:
        dx_ = PROF.address_term(text_)
        xh += [f"XƯNG HÔ: lần đầu gọi đủ tên {name_of(text_)}; các lần sau gọi '{dx_} ấy'" + ('' if _short_display_name(text_) == name_of(text_) else f" hoặc '{dx_} {_short_display_name(text_)}'") + ', KHÔNG tự rút gọn tên.'] if dx_ else [f'XƯNG HÔ: gọi {name_of(text_)} bằng đủ tên «{_short_display_name(text_)}», không tự rút gọn tên, không dùng anh / chị / cô / chú.']
    kc = frame_lines(khung) + really_correct + pb + xh + kc
    theo_y, enough_ideas = facts_by_intent(Y_SUB.get(), kc) if not tier3 else ([], False)
    if enough_ideas:
        table = [d for d in table if ' | là | ' in d or ' | chưa từng ' in d] + theo_y
    elif theo_y:
        table = theo_y + table
    table = [FS.clip_items(d, 420) if d.startswith('Trích tiểu sử') or '] | ' in d[:120] else FS.clip_items(d, 260) for d in dict.fromkeys(table) if d not in kc]
    truy_ = [FS.clip_items(d, 420) for d in truy_ if d not in kc]
    while len('\n'.join(kc + truy_ + table)) > block_budget() and (table or truy_):
        (table if table else truy_).pop()
    full_ = set()
    table = kc + truy_ + table
    if not table:
        return r0
    sysm = SYS_PIPELINE
    from app.core import dialogue_state as DSTATE
    if continue_:
        u = DSTATE.state_lines(st) + '\n' + f'Mình vừa trả lời (rút gọn): {(before.get('a') or '')[:250]}\nCâu này NỐI TIẾP câu trước: nói tiếp / chi tiết hơn đúng ý được hỏi, KHÔNG lặp lại nguyên những gì đã nói.\n'
    elif type_add in ('tinh_luoc', 'noi_tiep') or ids_schema:
        u = DSTATE.state_lines(st) + '\n'
    else:
        u = ''
    pd_ = st.pop('_phan_doi', None) if isinstance(st, dict) else None
    if pd_:
        u += f'Người dùng PHẢN ĐỐI câu trả lời trước: «{pd_}». Kiểm lại đúng câu hỏi dưới đây theo dữ kiện (nhất là dòng KIỂM CHỨNG): nếu dữ kiện có thì xác nhận và sửa lại; nếu không có thì nói rõ mình đã kiểm lại và chưa thấy ghi nhận, có thể thông tin chưa được cập nhật – không cãi, không kể chuyện khác.\n'
    u = u + f'Câu hỏi: {q}\n' + (f'(hiểu là: {qh})\n' if qh != q and r0.get('cong_cu') != 'nhieu_yeu_cau' else '') + 'Dữ kiện (mỗi dòng là một câu đã kiểm; chỉ nối các câu lại cho tự nhiên, không thêm ý):\n' + '\n'.join(FS.row_sentence(d_) for d_ in FS.merge_rows(table))
    gt_ = GT_NLU.get() and (not rel_match)
    if gt_:
        u += "\n\nĐây là câu xin GIỚI THIỆU: chỉ viết MỘT đoạn văn xuôi 2–4 câu, KHÔNG viết danh sách, không gạch đầu dòng (danh sách bài hát, người hát cùng, giải thưởng, cuộc thi được thêm tự động từ dữ liệu); câu đầu gọi tên đầy đủ, các câu sau dùng đại từ; nội dung theo thứ tự: nghề + năm sinh (tên khai sinh, nơi sinh) → tối đa 5 bài nổi bật (kèm năm) → người hát cùng nổi bật (kèm bài) → giải thưởng (gộp các năm của cùng một giải trên một dòng) → vai trò ở cuộc thi (giám khảo / HLV / thí sinh, mùa). Không liệt kê 'hát bài của ai'. Nêu tên và năm cụ thể."
        if DOM.INTL:   # đồ thị quốc tế không có bài hát / song ca / giải / cuộc thi: thứ tự theo dữ kiện nó có (khối danh sách thêm tự động: FS.intro_lists)
            u = u.rsplit('\n\nĐây là câu xin GIỚI THIỆU', 1)[0] + "\n\nĐây là câu xin GIỚI THIỆU: chỉ viết MỘT đoạn văn xuôi 2–4 câu, KHÔNG viết danh sách, không gạch đầu dòng (danh sách nhóm nhạc, hãng đĩa, ảnh hưởng, sản xuất được thêm tự động từ dữ liệu); câu đầu gọi tên đầy đủ, các câu sau dùng đại từ; nội dung theo thứ tự: nghề (các nghề cách nhau bằng dấu phẩy) + năm sinh, nơi sinh (giữ dấu phẩy của địa danh) → năm hoạt động → nhóm nhạc / hãng đĩa chính → thể loại. Nêu tên và năm cụ thể."
    msgs =[{'role': 'system', 'content': sysm}, {'role': 'user', 'content': u}]
    DLG.STEP_LLM.set('viet')
    g_ = DLG.HOUR.get()
    if g_ is not None:
        g_['ghep_khoi'] = round(time.time() - T_TL.get() - g_.get('truy_hoi_tong', 0), 3)
    n_tok = writer_tokens(gt_)
    cb_ = STREAM_CB.get()
    out = D['goi_llm_dong'](msgs, n_tok, cb_) if cb_ and D.get('goi_llm_dong') else D['goi_llm'](msgs, n_tok)
    DLG.STEP_LLM.set('viet_lai')
    if out and missing_punctuation(out):
        out2 = D['goi_llm'](msgs, n_tok)
        _trace(cid, thieu_dau=True, mo_hinh_viet_lai=out2)
        out = out2 if out2 and (not missing_punctuation(out2)) else ''
    if out and missing_commas(out):
        out2 = D['goi_llm'](msgs + [{'role': 'assistant', 'content': out}, {'role': 'user', 'content': 'Viết lại đúng nội dung trên, đủ dấu phẩy giữa các mục và giữa các phần của địa chỉ, dấu chấm cuối câu.'}], n_tok)
        if out2 and missing_commas(out2) < missing_commas(out) and (not missing_punctuation(out2)):
            out = out2
    if DOM.INTL and out:
        out = restore_list_commas(out, table)
    _trace(cid, chu_the=[name_of(i) for i in pick], quan_he=rel_match, manh=pipeline, noi_tiep=continue_, gui_mo_hinh=u, mo_hinh_viet=out)
    if not out or not out.strip():
        if any(('CHƯA ĐÚNG' in d for d in pb)):
            return {**r0, 'tra_loi': (say_rebuttal(pb) + '\n\n' + (r0.get('tra_loi') or '')).strip(), 'via': 'manh_phan_bien'}
        return r0
    ghi = ''
    WRITE_MSGS[cid] = msgs
    err = errors_of(out, table, q, before.get('a'), pair, {D['node'][i]['type'] for i in pick}) if os.environ.get('KIEM_CU') == '1' else []
    if missing_point(out, khung):
        err.append((out.strip()[:80], missing_point(out, khung)))
    if contradicts_rebuttal(out, pb):
        err.append((out.strip()[:80], contradicts_rebuttal(out, pb)))
    if leaks_internal(out, pb, q):
        err.append((out.strip()[:80], leaks_internal(out, pb, q)))
    _trace(cid, loi=[(c[:80], l) for c, l in err], khung=khung)
    if err and (not missing_point(out, khung)) and (not contradicts_rebuttal(out, pb)):
        sentence_wrong = [c for c in split_sentences(out) if [x for _, l in errors_of(c, table, q, before.get('a'), pair, {D['node'][i]['type'] for i in pick}) for x in severe(l)] or leaks_internal(c, pb, q)]
        sub_ = drop_sentences(out, set(sentence_wrong))
        if sentence_wrong and len(sub_) >= 0.6 * len(out.strip()):
            out, err, ghi = (sub_, [], f'kiểm chứng: cắt {len(sentence_wrong)} câu sai, giữ phần đúng')
    if err:
        fix = '; '.join((f'«{c[:80]}»: {', '.join(l)}' for c, l in err))
        out2 = D['goi_llm'](msgs + [{'role': 'assistant', 'content': out}, {'role': 'user', 'content': f"Câu trả lời có chỗ SAI so với dữ kiện: {fix}. Viết lại đúng theo dữ kiện (nhất là các dòng KIỂM CHỨNG), GIỮ NGUYÊN các ý đúng và trả lời ĐỦ mọi ý của câu hỏi; điều gì không có thì nói mình chưa biết. Chỉ viết câu trả lời mới gửi người dùng, KHÔNG nhắc tới việc sửa, lỗi hay 'mình nhầm'."}], n_tok) or ''
        err2 = errors_of(out2, table, q, before.get('a'), pair, {D['node'][i]['type'] for i in pick}) if out2.strip() else [('', ['rỗng'])]
        if out2.strip() and leaks_internal(out2, pb, q):
            err2.append(('', leaks_internal(out2, pb, q)))
        if out2.strip() and contradicts_rebuttal(out2, pb):
            err2.append(('', contradicts_rebuttal(out2, pb)))
        if out2.strip() and missing_point(out2, khung):
            err2.append(('', missing_point(out2, khung)))
        ghi = f'kiểm chứng: {len(err)} lỗi -> viết lại' + (f', còn {len(err2)} lỗi -> cắt câu sai' if err2 else '')
        loi2_heavy = [(c, l) for c, l in err2 if severe(l)]
        if not loi2_heavy and out2.strip():
            out = out2
        else:
            broken = {c for c, _ in loi2_heavy}
            out = drop_sentences(out2, broken)
            if pair and kc:
                out = (say_verified(kc) + ' ' + out).strip()
            has_name = any((_short_name(i) in DLG.strip_accents(DLG.canon(out)) for i in pick))
            if len(out) < 40 or not has_name:
                out = say_verified(kc) if pair and kc else ''
                if not out:
                    return {**r0, 'tra_loi': shorten(r0), 'ghi_chu_manh': ghi + ' -> câu luật'}
            if not out:
                return {**r0, 'tra_loi': shorten(r0), 'ghi_chu_manh': ghi + ' -> câu luật'}
    contra_ = contradicts_graph(out, pick) + wrong_subject(out, pick)
    if contra_:
        out = drop_sentences(out, set(contra_)) or out
        ghi = (ghi + '; ' if ghi else '') + f'cắt {len(contra_)} câu trái đồ thị'
    if leaks_internal(out, pb, q):
        sub_ = drop_sentences(out, {c for c in split_sentences(out) if leaks_internal(c, pb, q)})
        if len(sub_) >= 40 or raw_rule(r0):
            out = sub_ or out
        else:
            return {**r0, 'ghi_chu_manh': (ghi + '; ' if ghi else '') + 'lộ chữ nội bộ -> câu luật'}
    if contradicts_rebuttal(out, pb):
        return {**r0, 'tra_loi': say_rebuttal(pb), 'via': 'manh_phan_bien', 'ghi_chu_manh': (ghi + '; ' if ghi else '') + 'trái phản biện -> câu kiểm chứng'}
    if missing_point(out, khung) and (not raw_rule(r0)):
        return {**r0, 'ghi_chu_manh': (ghi + '; ' if ghi else '') + 'thiếu ý chính -> câu luật'}
    out = re.sub('^(?:Chào bạn|Xin chào|Chào)[!,.]?\\s*', '', sanitize(out)).strip()
    has_idea_cn = any((t_ == 'yes_no' for t_, _, _, _ in Y_SUB.get()))
    if kind_tier != 'co_khong' and (not isinstance((khung or {}).get('co'), bool)) or (Y_SUB.get() and (not has_idea_cn)):
        out = re.sub('^\\s*(?:Có|Không|Vâng|Đúng)\\s*(?:[.!,]|\\n)\\s*', '', out).strip() or out
    out = FS.finalize(out)
    for k_ in ('lam_ro', 'goi_y', 'pending'):
        r0.pop(k_, None)
    if r0.get('cong_cu') in ('lam_ro', 'gop', 'khong_thay'):
        r0['cong_cu'] = 'manh'
    return {**r0, 'tra_loi': out, 'via': 'manh', 'manh': pipeline, 'quan_he_khop': rel_match, 'so_dong': len(table), '_ids': pick[:4], 'kiem_chung': kc, 'ghi_chu_manh': ghi, '_ke': list_, '_ids_hoi': pick[:3], '_dap_ct': structured_answer, '_khung': khung, 'nhom_hoi': nhoms, '_kieu': kind_tier}
RE_PUSHBACK = re.compile('(?i)^\\W*(?:có mà|có chứ|phải mà|sai rồi|bạn sai|bạn nhầm|nhầm rồi|không đúng|chưa đúng|chắc chưa|chắc không|thật (?:không|à|hả)|(?:bạn )?(?:check|kiểm tra|xem|soát) (?:kỹ |lại )?(?:lại|kỹ)?)|(?<!\\w)(?:bạn sai|bạn nhầm|check (?:kỹ )?lại|kiểm tra lại|xem lại đi|sai rồi)(?!\\w)')

def split_intents(q):
    portion = [x.strip() for x in re.split('\\?|\\.\\s|;|\\s+(?:và|còn|với lại|rồi|ngoài ra)\\s+(?=(?:hiện|đang|có|những|sinh|quê|hợp|bài|ai|năm|làm|học|vợ|chồng|giải|thuộc)\\b)', q) if x and len(x.split()) >= 2]
    return portion if len(portion) >= 2 else []
