from app import domain as DOM
import json
import os
import re

from app.core import dialogue as DLG
from app.nlu import name_recognizer as NR

D = DLG.D
BUDGET = int(os.environ.get('NGAN_SACH_HIEU', '1500'))
NUM_KEY = int(os.environ.get('SO_KHOA_DANH_MUC', '8'))
NUM_EXAMPLE = int(os.environ.get('SO_VI_DU', '3'))

SYS = ('Phân tích câu hỏi về nhạc Việt, chỉ trả MỘT JSON {"y":[...],"hv":"..."}. Mỗi phần tử y là một ý hỏi: '
       's = id chủ thể, o = id đối tượng, r = khoá quan hệ, t = loại câu, lm = loại thực thể được hỏi tới, c = ràng buộc, ch = cụm hỏi. Luật:\n'
       '1. id CHỈ lấy trong ỨNG VIÊN hoặc TRẠNG THÁI; tên không có trong đó thì bỏ trống.\n'
       '2. Mỗi ý hỏi một mục; tên sau «với / cho / của» là o.\n'
       '3. t: yes_no | quan_he | count | list | value | intro | compare | loc | other (loc = lọc danh sách theo điều kiện, c dùng ten_chua / ho / nam_sinh / que / nghe).\n'
       '4. lm: nguoi | nhom | bai_hat | album | cuoc_thi | giai | cong_ty | bat_ky.\n'
       '5. r chỉ chọn khoá ĐÚNG NGHĨA trong DANH MỤC; không có thì r = ngoai_danh_muc và ch = cụm được hỏi.\n'
       '6. hv: hoi | khang_dinh | phan_doi | xac_nhan | xa_giao.\n'
       '7. Thêm "npv":true nếu câu không hỏi về âm nhạc / nghệ sĩ.\n'
       '8. Bỏ mọi khoá rỗng; không giải thích.')
SYS = DOM.ap(SYS)  # lĩnh vực theo APP_DOMAIN (app/domain.py)

DESCRIPTION_SHORT = {
    'tac_gia': 'ai viết bài cho X; bài X của ai', 'viet_cho': 'X viết bài cho ai (người hát)', 'sang_tac_bai': 'X sáng tác những bài nào', 'hop_tac': 'X hợp tác với ai (hồ sơ)',
    'nguoi_hat': 'ai hát / trình bày bài X', 'tac_pham': 'X hát / trình bày bài, album nào',
    'hat_cung': 'X song ca / hát cùng / hợp ca với ai', 'hoc_tro': 'học trò / thí sinh của X',
    'thay': 'thầy / HLV của X', 'nhom': 'nhóm của X; thành viên nhóm X', 'cong_ty': 'công ty / trung tâm của X',
    'hang_dia': 'hãng đĩa phát hành của X', 'giai': 'giải thưởng / thứ hạng của X', 'vai_tro_cuoc_thi': 'X làm giám khảo / HLV / thí sinh',
    'cuoc_thi': 'cuộc thi X tham gia; ai thi X', 'dong_nhac': 'dòng nhạc / thể loại của X', 'gia_dinh': 'người thân, gia đình của X',
    'san_xuat': 'X sản xuất gì; ai sản xuất X', 'album': 'album chứa bài; bài trong album', 'dong_nghiep': 'X hợp tác / làm việc với ai nói chung (hát chung, viết bài, sản xuất, thầy – trò)',
    'ten_that': 'tên thật, tên khai sinh', 'nghe_danh': 'nghệ danh, biệt danh', 'ngay_sinh': 'ngày / năm sinh, tuổi',
    'noi_sinh': 'nơi sinh, quê quán', 'qua_doi': 'ngày / nơi mất', 'phat_hanh': 'ngày phát hành bài / album',
    'nam_hoat_dong': 'năm bắt đầu / quá trình hoạt động', 'hoc_van': 'trường đã học', 'danh_hieu': 'danh hiệu NSND, NSƯT',
    'vo_chong': 'vợ / chồng', 'con_cai': 'con cái', 'cha_me': 'cha mẹ', 'nhac_cu': 'nhạc cụ chơi được',
    'hien_tai': 'tình hình hiện nay', 'nghe': 'nghề nghiệp', 'noi_bat': 'bài nổi tiếng nhất', 'tieu_su': 'tiểu sử, đời tư, sự kiện',
    'gioi_thieu': 'giới thiệu chung', 'ngoai_danh_muc': 'không khoá nào đúng nghĩa (kèm ch)'}
if DOM.INTL:   # đồ thị quốc tế: «hãng đĩa» thay «công ty / trung tâm», thêm 4 khoá quốc tế (app/nlu/prompt_intl.py)
    from app.nlu import prompt_intl as PI
    DESCRIPTION_SHORT.update(PI.MO_TA_NGAN)
    SYS = SYS.replace('lm: nguoi | nhom | bai_hat | album | cuoc_thi | giai | cong_ty | bat_ky', 'lm: nguoi | nhom | cong_ty | dong_nhac | bat_ky')

EXAMPLE = [
    {'cau': 'Thu Lam sinh năm nào?', 'ung': ['e1 | Thu Lam | người'], 'ra': {'y': [{'s': 'e1', 'r': 'ngay_sinh', 't': 'value', 'lm': 'nguoi'}]}},
    {'cau': 'Tên thật của Khôi Vũ là gì, quê ở đâu?', 'ung': ['e1 | Khôi Vũ | người'], 'ra': {'y': [{'s': 'e1', 'r': 'ten_that', 't': 'value', 'lm': 'nguoi'}, {'s': 'e1', 'r': 'noi_sinh', 't': 'value', 'lm': 'nguoi'}]}},
    {'cau': 'Diệp Anh đã song ca với những ai?', 'ung': ['e1 | Diệp Anh | người'], 'ra': {'y': [{'s': 'e1', 'r': 'hat_cung', 't': 'list', 'lm': 'nguoi'}]}},
    {'cau': 'Những nhạc sĩ nào viết bài cho Thu Lam?', 'ung': ['e1 | Thu Lam | người'], 'ra': {'y': [{'s': 'e1', 'r': 'tac_gia', 't': 'list', 'lm': 'nguoi'}]}},
    {'cau': 'Hải Long viết bài cho ai?', 'ung': ['e1 | Hải Long | người'], 'ra': {'y': [{'s': 'e1', 'r': 'viet_cho', 't': 'list', 'lm': 'nguoi'}]}},
    {'cau': 'Nhóm Mây Lam có mấy thành viên?', 'ung': ['e1 | Nhóm Mây Lam | nhóm'], 'ra': {'y': [{'s': 'e1', 'r': 'nhom', 't': 'count', 'lm': 'nhom'}]}},
    {'cau': 'Kha Vĩ có những bài hát nào?', 'ung': ['e1 | Kha Vĩ | người'], 'ra': {'y': [{'s': 'e1', 'r': 'tac_pham', 't': 'list', 'lm': 'nguoi'}]}},
    {'cau': 'Thu Lam có song ca với Diệp Anh không?', 'ung': ['e1 | Thu Lam | người', 'e2 | Diệp Anh | người'], 'ra': {'y': [{'s': 'e1', 'o': 'e2', 'r': 'hat_cung', 't': 'yes_no', 'lm': 'nguoi'}]}},
    {'cau': 'Hải Long có phải thầy của Kha Vĩ không?', 'ung': ['e1 | Hải Long | người', 'e2 | Kha Vĩ | người'], 'ra': {'y': [{'s': 'e2', 'o': 'e1', 'r': 'thay', 't': 'yes_no', 'lm': 'nguoi'}]}},
    {'cau': 'Khôi Vũ với Phạm Kiều Vân có quan hệ gì?', 'ung': ['e1 | Khôi Vũ | người', 'e2 | Phạm Kiều Vân | người'], 'ra': {'y': [{'s': 'e1', 'o': 'e2', 't': 'quan_he', 'lm': 'nguoi'}]}},
    {'cau': 'Ai đã hát cùng cả Thu Lam và Kha Vĩ?', 'ung': ['e1 | Thu Lam | người', 'e2 | Kha Vĩ | người'], 'ra': {'y': [{'r': 'hat_cung', 't': 'list', 'lm': 'nguoi'}]}},
    {'cau': 'Thu Lam, Khôi Vũ và Diệp Anh liên quan gì với nhau?', 'ung': ['e1 | Thu Lam | người', 'e2 | Khôi Vũ | người', 'e3 | Diệp Anh | người'], 'ra': {'y': [{'t': 'quan_he', 'lm': 'nguoi'}]}},
    {'cau': 'Thu Lam và Diệp Anh, ai đoạt nhiều giải hơn?', 'ung': ['e1 | Thu Lam | người', 'e2 | Diệp Anh | người'], 'ra': {'y': [{'s': 'e1', 'o': 'e2', 'r': 'giai', 't': 'compare', 'lm': 'nguoi'}]}},
    {'cau': 'Ai viết nhiều bài nhất cho Kha Vĩ?', 'ung': ['e1 | Kha Vĩ | người'], 'ra': {'y': [{'s': 'e1', 'r': 'tac_gia', 't': 'value', 'lm': 'nguoi', 'c': {'xep_hang': 'nhat'}}]}},
    {'cau': 'Bài nổi tiếng nhất của Hải Long là bài nào?', 'ung': ['e1 | Hải Long | người'], 'ra': {'y': [{'s': 'e1', 'r': 'sang_tac_bai', 't': 'value', 'lm': 'nguoi', 'c': {'xep_hang': 'nhat'}}]}},
    {'cau': 'Khôi Vũ sinh năm nào và đã song ca với ai?', 'ung': ['e1 | Khôi Vũ | người'], 'ra': {'y': [{'s': 'e1', 'r': 'ngay_sinh', 't': 'value', 'lm': 'nguoi'}, {'s': 'e1', 'r': 'hat_cung', 't': 'list', 'lm': 'nguoi'}]}},
    {'cau': 'Thu Lam có nuôi thú cưng không?', 'ung': ['e1 | Thu Lam | người'], 'ra': {'y': [{'s': 'e1', 'r': 'ngoai_danh_muc', 'ch': 'thú cưng', 't': 'yes_no', 'lm': 'nguoi'}]}},
    {'cau': 'Diệp Anh lái xe gì?', 'ung': ['e1 | Diệp Anh | người'], 'ra': {'y': [{'s': 'e1', 'r': 'ngoai_danh_muc', 'ch': 'xe đang lái', 't': 'value', 'lm': 'nguoi'}]}},
    {'cau': 'Người đó sinh năm bao nhiêu?', 'ung': [], 'tt': ['Đang nói về: e1 | Hải Long | người'], 'ra': {'y': [{'s': 'e1', 'r': 'ngay_sinh', 't': 'value', 'lm': 'nguoi'}]}},
    {'cau': 'Anh ấy có hợp tác với Diệp Anh không?', 'ung': ['e2 | Diệp Anh | người'], 'tt': ['Đang nói về: e1 | Khôi Vũ | người'], 'ra': {'y': [{'s': 'e1', 'o': 'e2', 'r': 'dong_nghiep', 't': 'yes_no', 'lm': 'nguoi'}]}},
    {'cau': 'Còn người thứ hai thì sao, quê ở đâu?', 'ung': [], 'tt': ['Danh sách vừa hiển thị: 1. Thu Lam; 2. Kha Vĩ'], 'ra': {'y': [{'r': 'noi_sinh', 't': 'value', 'lm': 'nguoi'}]}},
    {'cau': 'Sai rồi, bạn kiểm tra lại đi.', 'ung': [], 'ra': {'y': [], 'hv': 'phan_doi'}},
    {'cau': 'Mình nghĩ Thu Lam không phải học trò của Hải Long.', 'ung': ['e1 | Thu Lam | người', 'e2 | Hải Long | người'], 'ra': {'y': [{'s': 'e1', 'o': 'e2', 'r': 'thay', 't': 'yes_no', 'lm': 'nguoi'}], 'hv': 'khang_dinh'}},
    {'cau': 'Cảm ơn bạn nhé!', 'ung': [], 'ra': {'y': [], 'hv': 'xa_giao'}},
    {'cau': 'Hôm nay giá vàng bao nhiêu?', 'ung': [], 'ra': {'y': [], 'npv': True}},
    {'cau': 'Những ca sĩ nào tên Lam sinh năm 1990?', 'ung': [], 'ra': {'y': [{'t': 'loc', 'lm': 'nguoi', 'c': {'ten_chua': 'Lam', 'nam_sinh': '1990'}}]}},
    {'cau': 'Nghệ sĩ nào quê Hà Vũ?', 'ung': [], 'ra': {'y': [{'t': 'loc', 'lm': 'nguoi', 'c': {'que': 'Hà Vũ'}}]}},
    {'cau': 'Ai là quán quân Giọng Hát Sao Mai Xanh 2010?', 'ung': ['e1 | Giọng Hát Sao Mai Xanh | cuộc thi'], 'ra': {'y': [{'s': 'e1', 'r': 'giai', 't': 'list', 'lm': 'cuoc_thi', 'c': {'nam': '2010', 'hang': 'quan_quan'}}]}},
    {'cau': 'Diệp Anh từng làm giám khảo chương trình nào?', 'ung': ['e1 | Diệp Anh | người'], 'ra': {'y': [{'s': 'e1', 'r': 'vai_tro_cuoc_thi', 't': 'list', 'lm': 'nguoi'}]}},
    {'cau': 'Khôi Vũ có anh chị em nào không?', 'ung': ['e1 | Khôi Vũ | người'], 'ra': {'y': [{'s': 'e1', 'r': 'gia_dinh', 't': 'list', 'lm': 'nguoi'}]}},
    {'cau': 'Bài Phố Sương của ai?', 'ung': ['e1 | Phố Sương | bài hát'], 'ra': {'y': [{'s': 'e1', 'r': 'tac_gia', 't': 'list', 'lm': 'bai_hat'}]}},
    {'cau': 'Kha Vĩ là ai?', 'ung': ['e1 | Kha Vĩ | người'], 'ra': {'y': [{'s': 'e1', 'r': 'gioi_thieu', 't': 'intro', 'lm': 'nguoi'}]}},
    {'cau': 'Hải Long là bố của Thu Lam mà?', 'ung': ['e1 | Hải Long | người', 'e2 | Thu Lam | người'], 'ra': {'y': [{'s': 'e1', 'o': 'e2', 'r': 'gia_dinh', 't': 'yes_no', 'lm': 'nguoi'}], 'hv': 'khang_dinh'}},
]
ALWAYS_HAS = ['gioi_thieu', 'ngoai_danh_muc']
TYPE_NAME = {'NGUOI': 'người', 'NHOM_NHAC': 'nhóm', 'BAI_HAT': 'bài hát', 'ALBUM': 'album', 'CUOC_THI': 'cuộc thi', 'GIAI_THUONG': 'giải',
            'CONG_TY': 'công ty', 'DONG_NHAC': 'dòng nhạc', 'TIET_MUC': 'tiết mục', 'SU_KIEN': 'sự kiện'}
RE_EXPAND = re.compile('(?i)(?<!\\w)(?:kể thêm|nói thêm|chi tiết hơn|cụ thể hơn|liệt kê (?:hết|đầy đủ|ra)|kể hết|đầy đủ hơn|thêm nữa|còn gì nữa)(?!\\w)')
EDGE_REPORT = []


def _vocab():
    from app.nlu import question_frame as QF
    v = QF.vocabulary()
    v['ngoai_danh_muc'] = DESCRIPTION_SHORT['ngoai_danh_muc']
    return v


def key_phrasings():
    if '_hg_cach' in D:
        return D['_hg_cach']
    from app.retrieval import vector_client
    v = _vocab()
    way = {}
    for k in v:
        if k == 'ngoai_danh_muc':
            continue
        cs = [f'{v[k]}']
        cs += vector_client.PHRASING.get(k, [])
        for t, _ in (DLG.MEANING.get(k) or ('', []))[1]:
            cs += vector_client.PHRASING.get(t, [])
        for f in (DLG.TT_YN.get(k) or ('', []))[1]:
            cs += vector_client.PHRASING.get(f, [])
        way[k] = list(dict.fromkeys(cs))[:14]
    D['_hg_cach'] = way
    return way


def ranked(q):
    from app.retrieval import vector_client
    way = key_phrasings()
    keyname = list(way)
    phang = [(k, c) for k in keyname for c in way[k]]
    sentence = vector_client.mask_names(q)
    sc = vector_client.passage_scores(sentence, [c for _, c in phang] + [vector_client.mask_names(x['cau']) for x in EXAMPLE], max_=1000)
    if not sc:
        return keyname, EXAMPLE[:NUM_EXAMPLE], None
    score_ = {}
    for (k, _), x in zip(phang, sc[:len(phang)]):
        if x is not None:
            score_[k] = max(score_.get(k, -9), x)
    sv = sc[len(phang):]
    k_sort = sorted(keyname, key=lambda k: -score_.get(k, -9))
    clause = [m.strip() for m in re.split(r'[?;,]|\s+(?:và|còn)\s+', q) if len(m.split()) >= 2]
    if len(clause) >= 2:
        theo = []
        for m in clause[:4]:
            s_m = vector_client.passage_scores(vector_client.mask_names(m), [c for _, c in phang], max_=1000) or []
            d_m = {}
            for (k, _), x in zip(phang, s_m):
                if x is not None:
                    d_m[k] = max(d_m.get(k, -9), x)
            theo.append(sorted(keyname, key=lambda k: -d_m.get(k, -9)))
        tron = []
        for j in range(len(keyname)):
            for xs in theo:
                if xs[j] not in tron:
                    tron.append(xs[j])
        k_sort = tron
    v_sort = [x for _, x in sorted(zip(sv, EXAMPLE), key=lambda z: -(z[0] or -9))]
    return k_sort, v_sort, score_


def _type_name(i):
    return TYPE_NAME.get(D['node'].get(i, {}).get('type'), 'khác')


def candidate_lines(q, q_raw, code):
    out = []
    for t in dict.fromkeys([q_raw or q, q]):
        for m in NR.recognize(t):
            for i, _ in m['ids'][:3]:
                if i in D['node'] and i not in code:
                    code[i] = f'e{len(code) + 1}'
                    out.append(f'{code[i]} | {DLG.orig(D["node"][i]["name"])} | {_type_name(i)}')
    return out


def state_lines(st, code):
    out = []
    ref = next((i for i in st.get('chu_the_gon') or [] if i in D['node']), None)
    if ref:
        if ref not in code:
            code[ref] = f'e{len(code) + 1}'
        out.append(f'Đang nói về: {code[ref]} | {DLG.orig(D["node"][ref]["name"])} | {_type_name(ref)}')
    ls = list(reversed((st.get('luot_ct') or [])[-3:]))
    l_ = next((x for x in ls if x.get('ds')), None)
    if l_:
        out.append('Danh sách vừa hiển thị: ' + '; '.join(f'{j + 1}. {DLG.orig(D["node"][i]["name"])}' for j, i in enumerate(l_['ds'][:10]) if i in D['node']))
    tr = (st.get('nlu_truoc') or [])
    if tr:
        out.append(f'Loại câu lượt trước: {tr[-1].get("type")}')
    return out


def _user(sentence, cands, tt, keyname):
    return (('DANH MỤC: ' + '; '.join(f'{k} = {DESCRIPTION_SHORT.get(k, k)[:40]}' for k in keyname) + '\n' if keyname else '')
            + ('TRẠNG THÁI:\n' + '\n'.join(tt) + '\n' if tt else '')
            + 'ỨNG VIÊN:\n' + ('\n'.join(cands) or '(không)') + f'\nCÂU: {sentence}')


def build(q, q_raw, st):
    k_sort, v_sort, score_ = ranked(q_raw or q)
    code = {}
    cands = candidate_lines(q, q_raw, code)
    tt = state_lines(st, code)
    num_k, num_v = NUM_KEY, NUM_EXAMPLE
    sentence = q if not q_raw or q_raw == q else f'{q} (gốc: {q_raw})'

    def use(sk, sv, tt_):
        keyname = [k for k in k_sort[:sk] if k not in ALWAYS_HAS] + ALWAYS_HAS
        vd = v_sort[:sv]
        msgs = [{'role': 'system', 'content': SYS}]
        for x in vd:
            msgs += [{'role': 'user', 'content': _user(x['cau'], x['ung'], x.get('tt') or [], None)},
                     {'role': 'assistant', 'content': json.dumps(x['ra'], ensure_ascii=False)}]
        msgs.append({'role': 'user', 'content': _user(sentence, cands, tt_, keyname)})
        return msgs, keyname
    cat = []
    msgs, keyname = use(num_k, num_v, tt)
    long_ = sum(len(m['content']) for m in msgs[1:])
    step = [('bot_vi_du', lambda: num_v > 2), ('bot_vi_du', lambda: num_v > 1), ('rut_danh_sach', lambda: any(len(x) > 200 for x in tt)),
            ('bot_vi_du', lambda: num_v > 0), ('bot_khoa', lambda: num_k > 6)]
    for name_val, condition in step:
        if long_ <= BUDGET:
            break
        if not condition():
            continue
        if name_val == 'bot_vi_du':
            num_v -= 1
        elif name_val == 'rut_danh_sach':
            tt = [x[:200] for x in tt]
        else:
            num_k -= 2
        cat.append(name_val)
        msgs, keyname = use(num_k, num_v, tt)
        long_ = sum(len(m['content']) for m in msgs[1:])
    if long_ > BUDGET:
        cat.append('van_vuot')
    if cat:
        EDGE_REPORT.append({'q': q, 'cat': cat, 'dai': long_})
        print('CẢNH BÁO ngân sách hiểu câu:', cat, long_, flush=True)
    return msgs, code, {'khoa': keyname, 'vi_du': [x['cau'] for x in v_sort[:num_v]], 'diem_khoa': score_, 'cat': cat, 'ky_tu_dong': long_}


def to_long(d, inverse):
    if not isinstance(d, dict):
        return None
    ys = d.get('y') if isinstance(d.get('y'), list) else d.get('sub_questions') or []
    sub = []
    for x in ys:
        if not isinstance(x, dict):
            continue
        g = lambda k: inverse.get(str(x.get(k)).strip(), None) if x.get(k) else None
        sub.append({'subject': g('s'), 'object': g('o'), 'relation': x.get('r'), 'type': x.get('t') or 'other',
                    'loai_mong_doi': x.get('lm'), 'constraints': x.get('c') if isinstance(x.get('c'), dict) else {},
                    'cum_hoi': x.get('ch')})
    hv = d.get('hv') if d.get('hv') in ('hoi', 'khang_dinh', 'phan_doi', 'xac_nhan', 'xa_giao') else 'hoi'
    return {'sub_questions': sub, 'hanh_vi': hv, 'ngoai_pham_vi': bool(d.get('npv')), 'chao': hv == 'xa_giao' and not sub,
            'phan_doi': hv == 'phan_doi', 'mo_rong': False}
