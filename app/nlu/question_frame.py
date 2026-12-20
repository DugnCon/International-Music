from app import domain as DOM
import json
import os
import re
from app.nlu import type_nouns as TN
import time
import urllib.request
from app.core import dialogue as DLG
from app.nlu import name_recognizer as NR
from app.nlu import khung_o as KO
D = DLG.D
ANSWER_MAX = 800
TYPE = ['yes_no', 'quan_he', 'count', 'list', 'value', 'intro', 'compare', 'loc', 'other']
TYPE_FORM = {'yes_no': 'co_khong', 'quan_he': 'co_khong', 'count': 'dem', 'list': 'liet_ke', 'value': 'liet_ke', 'intro': 'gioi_thieu', 'compare': 'so_sanh', 'loc': 'liet_ke', 'other': 'liet_ke'}
EXAMPLE = [{'lich': ['Cho mình hỏi thêm thông tin về Khôi Vũ'], 'cau': 'Anh đã song ca với những ai nhỉ ? Anh hợp tác với những ai trong ngành, và có hợp tác với Diệp Anh không ?', 'ung': ['e1 | Khôi Vũ | ca sĩ', 'e2 | Diệp Anh | ca sĩ'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': 'e1', 'object': None, 'relation': 'hat_cung', 'type': 'list', 'constraints': {}}, {'subject': 'e1', 'object': None, 'relation': 'dong_nghiep', 'type': 'list', 'constraints': {}}, {'subject': 'e1', 'object': 'e2', 'relation': 'dong_nghiep', 'type': 'yes_no', 'constraints': {}}]}}, {'lich': ['Khôi Vũ là ai?'], 'cau': 'Anh có anh em nào không ? Bố mẹ anh là ai ?', 'ung': ['e1 | Khôi Vũ | ca sĩ'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': 'e1', 'object': None, 'relation': 'gia_dinh', 'type': 'list', 'constraints': {}}, {'subject': 'e1', 'object': None, 'relation': 'cha_me', 'type': 'value', 'constraints': {}}]}}, {'lich': [], 'cau': 'Ai là quán quân Giọng ca Vàng 2010? quê ở đâu?', 'ung': ['e3 | Giọng ca Vàng | cuộc thi'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': 'e3', 'object': None, 'relation': 'giai', 'type': 'list', 'constraints': {'nam': '2010', 'hang': 'quan_quan'}}, {'subject': None, 'object': None, 'relation': 'noi_sinh', 'type': 'value', 'constraints': {}}]}}, {'lich': ['Thu Lam sinh năm nào?'], 'cau': 'Cô ấy có đoạt giải Ánh Sao không?', 'ung': ['e4 | Thu Lam | ca sĩ', 'e5 | Giải Ánh Sao | giải thưởng'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': 'e4', 'object': 'e5', 'relation': 'giai', 'type': 'yes_no', 'constraints': {}}]}}, {'lich': ['Khôi Vũ'], 'cau': 'Anh có quan hệ gì với hải long ? ANh có hợp tác với Kha Vĩ hay không ?', 'ung': ['e1 | Khôi Vũ | ca sĩ', 'e6 | Hải Long | ca sĩ', 'e7 | Kha Vĩ | ca sĩ'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': 'e1', 'object': 'e6', 'relation': None, 'type': 'quan_he', 'constraints': {}}, {'subject': 'e1', 'object': 'e7', 'relation': 'dong_nghiep', 'type': 'yes_no', 'constraints': {}}]}}, {'lich': [], 'cau': 'Hải Long là bố của Diệp Anh đúng không ?', 'ung': ['e6 | Hải Long | ca sĩ', 'e2 | Diệp Anh | ca sĩ'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': 'e6', 'object': 'e2', 'relation': 'gia_dinh', 'relation_con': 'bố', 'type': 'yes_no', 'constraints': {}}]}}, {'lich': [], 'cau': 'Diệp Anh từng làm giám khảo hay huấn luyện viên chương trình nào ?', 'ung': ['e2 | Diệp Anh | ca sĩ'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': 'e2', 'object': None, 'relation': 'vai_tro_cuoc_thi', 'type': 'list', 'constraints': {}}]}}, {'lich': [], 'cau': 'Mình đang tìm hiểu về nhạc sĩ Hải Long, ông ấy viết bài cho những ca sĩ nào, bài nào nổi tiếng nhất và ông có từng đi thi hay đoạt giải gì không ?', 'ung': ['e6 | Hải Long | nhạc sĩ'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': 'e6', 'object': None, 'relation': 'viet_cho', 'type': 'list', 'constraints': {}}, {'subject': 'e6', 'object': None, 'relation': 'viet_cho', 'type': 'value', 'constraints': {'xep_hang': 'nhat'}}, {'subject': 'e6', 'object': None, 'relation': 'vai_tro_cuoc_thi', 'type': 'list', 'constraints': {}}, {'subject': 'e6', 'object': None, 'relation': 'giai', 'type': 'list', 'constraints': {}}]}}, {'lich': [], 'cau': 'Hôm nay thời tiết Hà Nội thế nào ?', 'ung': ['e8 | Hà Nội | bài hát'], 'ra': {'hanh_vi': 'ngoai_pham_vi', 'sub_questions': []}}, {'lich': [], 'cau': 'Thu Lam với Diệp Anh có quan hệ gì không?', 'ung': ['e4 | Thu Lam | ca sĩ', 'e2 | Diệp Anh | ca sĩ'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': 'e4', 'object': 'e2', 'relation': None, 'type': 'quan_he', 'constraints': {}}]}}]
EXAMPLE += [{'lich': [], 'cau': 'Kha Vĩ có hợp ca với Thu Lam không? Kha Vĩ là gì của Diệp Anh?', 'ung': ['e7 | Kha Vĩ | ca sĩ', 'e4 | Thu Lam | ca sĩ', 'e2 | Diệp Anh | ca sĩ'], 'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e7', 'object': 'e4', 'relation': 'hat_cung', 'relation_con': 'hợp ca', 'type': 'yes_no'}, {'subject': 'e7', 'object': 'e2', 'type': 'quan_he'}]}},
          {'lich': [], 'cau': 'Thu Lam và Kha Vĩ có điểm chung gì? Hai người cùng tham gia cuộc thi nào?', 'ung': ['e4 | Thu Lam | ca sĩ', 'e7 | Kha Vĩ | ca sĩ'], 'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e4', 'object': 'e7', 'type': 'compare'}, {'subject': 'e4', 'object': 'e7', 'relation': 'cuoc_thi', 'type': 'list'}]}},
          {'lich': [], 'cau': 'Hải Long viết những bài nào cho Diệp Anh?', 'ung': ['e6 | Hải Long | nhạc sĩ', 'e2 | Diệp Anh | ca sĩ'], 'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e6', 'object': 'e2', 'relation': 'viet_cho', 'type': 'list'}]}}]
EXAMPLE += [{'lich': [], 'cau': 'Ai viết bài cho Thu Lam và Kha Vĩ?', 'ung': ['e4 | Thu Lam | ca sĩ', 'e7 | Kha Vĩ | ca sĩ'], 'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'relation': 'tac_gia', 'type': 'list', 'an_so': 'nguon', 'neo': ['e4', 'e7'], 'loai_dap_an': 'NGUOI', 'phep': 'liet_ke'}]}},
            {'lich': [], 'cau': 'Hải Long viết bài cho những ai? Diệp Anh hát bài nào?', 'ung': ['e6 | Hải Long | nhạc sĩ', 'e2 | Diệp Anh | ca sĩ'], 'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e6', 'relation': 'viet_cho', 'type': 'list', 'an_so': 'dich', 'neo': ['e6'], 'loai_dap_an': 'NGUOI', 'phep': 'liet_ke'}, {'subject': 'e2', 'relation': 'tac_pham', 'type': 'list', 'an_so': 'dich', 'neo': ['e2'], 'loai_dap_an': 'BAI_HAT', 'phep': 'liet_ke'}]}}]
EXAMPLE += [{'lich': [], 'cau': 'Những ca sĩ nào tên Lam sinh năm 1990?', 'ung': ['e1 | Thu Lam | ca sĩ'], 'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'type': 'loc', 'constraints': {'ten_chua': 'Lam', 'nam_sinh': '1990', 'loai': 'nguoi'}}]}}]
EXAMPLE += [{'lich': [], 'cau': 'Thu Lam có nuôi thú cưng không? Cô ấy lái xe gì?', 'ung': ['e4 | Thu Lam | ca sĩ'], 'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e4', 'relation': 'ngoai_danh_muc', 'cum_hoi': 'thú cưng', 'type': 'yes_no'}, {'subject': 'e4', 'relation': 'ngoai_danh_muc', 'cum_hoi': 'xe đang lái', 'type': 'value'}]}}, {'lich': ['Thu Lam là ai?'], 'cau': 'Mình nghĩ Thu Lam không phải học trò của Hải Long.', 'ung': ['e4 | Thu Lam | ca sĩ', 'e6 | Hải Long | nhạc sĩ'], 'ra': {'hanh_vi': 'khang_dinh', 'sub_questions': [{'subject': 'e4', 'object': 'e6', 'relation': 'thay', 'type': 'yes_no'}]}}]
SYS = 'Bạn là bộ PHÂN TÍCH câu hỏi cho chatbot về nghệ sĩ nhạc Việt. Chỉ trả JSON đúng dạng {"sub_questions": [...]}; mỗi câu con có subject (id thực thể làm chủ ngữ, lấy ĐÚNG id trong danh sách ỨNG VIÊN, hoặc null), object (id thực thể tân ngữ hoặc null), relation (một khoá trong DANH MỤC QUAN HỆ hoặc null), type (yes_no | quan_he | count | list | value | intro | compare | loc | other; loc = lọc danh sách nghệ sĩ theo điều kiện, không có chủ thể, constraints dùng ten_chua / nam_sinh / que / nghe / cong_ty / loai), constraints (nam, mua, hang, vai_tro nếu câu nêu), relation_con (loại cụ thể người dùng nêu nếu có, vd «featuring», «hợp ca», «anh trai»), cum_hoi (cụm ngắn chỉ điều được hỏi, lấy từ câu; BẮT BUỘC khi relation = ngoai_danh_muc). loai_mong_doi (nguoi | nhom | bai_hat | album | cuoc_thi | giai | cong_ty | bat_ky): loại của thực thể được nêu tên mà ý đó hỏi tới, suy từ từ hỏi («X là ai» -> nguoi, «bài X của ai» -> bai_hat). relation CHỈ chọn khoá khi đúng nghĩa điều được hỏi; không có khoá nào đúng nghĩa thì relation = ngoai_danh_muc – KHÔNG thay bằng khoá gần nghĩa. CHỈ ghi khoá khi có giá trị: bỏ khoá null / false / {} / [] (code tự điền mặc định); không chép lại câu hỏi. Thêm khoá ngoai_pham_vi (true nếu câu KHÔNG hỏi về âm nhạc / nghệ sĩ Việt). Nếu một tên có nhiều ứng viên ngang nhau mà câu không đủ phân biệt, đặt subject = null và mo_ho = [các id ứng viên]. Quy tắc: tách mỗi ý hỏi thành một câu con; đại từ / từ xưng hô (anh, chị, cô ấy, ông ấy…) ở vị trí chủ ngữ = người đang được nói tới trong lịch sử; tên đứng sau \'với / của / cho\' là tân ngữ; relation chỉ là LOẠI quan hệ, chiều do an_so quyết định (an_so = vế được hỏi); câu CÓ / KHÔNG giữa hai thực thể: relation = VAI CỦA OBJECT đối với subject (\'A có phải thầy của B không\' → subject B, object A, relation thay; \'A có viết bài cho B không\' → subject A, object B, relation sang_tac vì B là người A viết bài cho); câu hỏi \'A với B có quan hệ gì / quan hệ thế nào\' = type quan_he, relation = null, BẮT BUỘC có cả subject và object; \'anh em / anh chị em / em trai / chị gái / bố mẹ / vợ chồng / con\' = gia_dinh (người thân); CHỈ \'anh em trong ngành / trong nghề / đồng nghiệp\' mới là dong_nghiep; \'làm giám khảo / HLV / đi thi / dự thi ở chương trình nào\' = vai_tro_cuoc_thi (KHÔNG phải \'thay\' – thầy của X), tách riêng khỏi ý \'giải\'; subject / object CHỈ được là id có trong ỨNG VIÊN; câu con không có chủ ngữ thì lấy chủ ngữ câu con trước. ẨN SỐ: mỗi câu con hỏi thực thể có thêm an_so = vế chưa biết của động từ quan hệ: "nguon" nếu điều được hỏi là người / vật LÀM hành động (người viết bài, người hát, thầy), "dich" nếu là người / vật NHẬN hành động (người được viết cho, bài được hát, học trò); neo = danh sách id các thực thể đã biết của ý đó (một hoặc nhiều); loai_dap_an (NGUOI | NHOM_NHAC | BAI_HAT | ALBUM | CUOC_THI | GIAI_THUONG | CONG_TY | NAM | NOI | SO | DUNG_SAI | QUAN_HE | GIOI_THIEU) và phep (liet_ke | gia_tri | dem | co_khong | quan_he | gioi_thieu | xep_hang | canh_giua | so_sanh_tap | so_sanh_gia_tri) theo TỪ HỎI. Ý nêu HAI thực thể đã biết: canh_giua = hỏi cạnh / quan hệ giữa chính hai thực thể đó (subject + object); so_sanh_tap = hai thực thể có CÙNG / CHUNG cái gì không (neo = [A, B], relation = loại cái chung); so_sanh_gia_tri = ai / cái nào HƠN (lớn tuổi hơn, nhiều bài hơn…; neo = [A, B], relation = thuộc tính hoặc quan hệ được so); hai thực thể KHÔNG mặc định là canh_giua. xac_dinh (tuỳ chọn) = thông tin để chọn đúng thực thể trùng tên, vd {\"nghe_si\": id} khi câu nói «bài / album X của <nghệ sĩ>» – khi đó subject là tác phẩm, KHÔNG đặt object. Ý hỏi chung cho nhiều thực thể đã biết (\'ai viết bài cho A, B\') = MỘT câu con có neo = [A, B]. Không giải thích.'
SYS = DOM.ap(SYS)  # lĩnh vực theo APP_DOMAIN (app/domain.py)
if DOM.INTL:   # đồ thị quốc tế: bỏ luật thầy / cuộc thi / giải của đồ thị VN, thêm luật chiều khoá quốc tế (app/nlu/prompt_intl.py)
    from app.nlu import prompt_intl as PI
    SYS = PI.sua_sys(SYS) + '\n' + PI.rules_intl()

def vocabulary():
    from app.nlu.relation_meaning import MEANING, AN
    from app.nlu import role_frame as RF
    v = {k: d[0] for k, d in MEANING.items() if not RF.ROLE_KEYS.get(k, {}).get('noi_bo') and k not in AN}
    v.update({k: d[0] for k, d in DLG.TT_YN.items()})
    v['gioi_thieu'] = 'giới thiệu chung, tiểu sử tổng quát'
    v['ngoai_danh_muc'] = 'điều được hỏi KHÔNG có khoá nào ở trên đúng nghĩa (kèm cum_hoi)'
    return v

def compact(x):
    if isinstance(x, dict):
        return {k: compact(v) for k, v in x.items() if v not in (None, False, {}, [], '')}
    if isinstance(x, list):
        return [compact(v) for v in x]
    return x

def catalog():
    return 'DANH MỤC QUAN HỆ (khoá relation):\n' + '\n'.join((f'- {k}: {v[:90]}' for k, v in vocabulary().items()))

def _message(schedule, sentence, cands, subject=None, state=None, raw_question=None):
    if state is not None:
        ls = '\n'.join(state) or '(không)'
    else:
        ls = '(không)'
        if schedule:
            ls = f'Người dùng hỏi: {schedule[0]}' + (f'\nTrợ lý đã trả lời: {schedule[1]}' if len(schedule) > 1 and schedule[1] else '')
    sentence_ = f'{sentence}' if not raw_question or raw_question == sentence else f'{sentence}\nCÂU GỐC (chưa chuẩn hoá): {raw_question}'
    return f'LƯỢT TRƯỚC:\n{ls}\n' + f'ỨNG VIÊN THỰC THỂ (id | tên | mô tả):\n' + ('\n'.join(cands) or '(không)') + f'\nCÂU HỎI: {sentence_}'

def state_lines(st, code=None):
    code = code or {}
    out = []
    ls_ = list(reversed((st.get('luot_ct') or [])[-3:]))
    k_ds = next((k for k, l in enumerate(ls_) if l.get('ds')), None)
    for k, l in enumerate(ls_):
        tt = '; '.join((f'{x['ten']} [{code.get(x['id'], x['id'])}] ({x['vai']})' for x in l.get('thuc_the') or []))
        out.append(f'Lượt {k + 1}: hỏi «{(l.get('q') or '')[:120]}»' + (f' | thực thể: {tt}' if tt else ''))
        if l.get('ds') and k == k_ds:
            out.append(f'  danh sách lượt {k + 1} vừa hiển thị: ' + '; '.join((f'{j + 1}. {DLG.orig(D['node'][i]['name'])}' for j, i in enumerate(l['ds'][:40]) if i in D['node'])))
    return out
ADDRESS = {'anh', 'chị', 'em', 'cô', 'chú', 'ông', 'bà', 'mình', 'bạn', 'ấy'}
_STOP_KD = {}

def is_stopword(k):
    if 'x' not in _STOP_KD:
        _STOP_KD['x'] = {DLG.strip_accents(w) for w in set(DLG.STOP) | ADDRESS} | {'ko', 'k', 'khg', 'hok', 'dc', 'duoc', 'nhe', 'nha', 'a', 'ha', 'ah'}
    return k in ADDRESS or k in DLG.STOP or DLG.strip_accents(k) in _STOP_KD['x']
NUM_CANDIDATE, NUM_CLARIFY = (8, 5)

def degree(i):
    return NR._degree(i)

def candidate_score(sc, i):
    return NR.candidate_score(sc, i)

def scored_candidates(texts):
    return NR.scored_candidates(texts, is_stopword)

def candidates(texts):
    out = {}
    show = [i for i, _ in scored_candidates(texts[:1])]
    before = [i for i, _ in scored_candidates(texts[1:])] if len(texts) > 1 else []
    for i in list(dict.fromkeys(show + [i for i in before if i not in show]))[:max(NUM_CANDIDATE, len(show[:NUM_CANDIDATE]))]:
        out[i] = f'{i} | {DLG.orig(D['node'][i]['name'])} | {DLG.describe(i).get('mo_ta') or D['node'][i]['type']}'
    return out

def top_songs(i, k=2):
    rs = D['q']("MATCH (a:Entity {node_id:$i})-[r]-(b) WHERE b.type = 'BAI_HAT' AND type(r) IN ['TRINH_BAY', 'SANG_TAC_BAI', 'SONG_CA'] RETURN DISTINCT b.name AS n, coalesce(b.pagerank, 0) AS pr ORDER BY pr DESC LIMIT $k", i=i, k=k) or []
    return [DLG.orig(r['n']) for r in rs]

def clarify_line(i):
    vt = D['VAI_TRO'].get(i) or {}
    nd = D['node'][i]
    job = D['nghe_vi']({'type': nd['type'], 'subtypes': nd.get('subtypes') or []}) if nd['type'] in ('NGUOI', 'NHOM_NHAC') else DLG.UNIT.get(nd['type'], '')
    ph = [p for p in (job, f'sinh {vt['nam']}' if vt.get('nam') and vt.get('the_he') != '?' else '') if p]
    if nd['type'] in ('BAI_HAT', 'ALBUM', 'TIET_MUC'):
        rows = D['q']("MATCH (w:Entity {node_id:$i})<-[e:TRINH_BAY|SANG_TAC_BAI|BIEU_DIEN]-(p:Entity) RETURN type(e) AS t, p.name AS n, coalesce(p.pagerank, 0) AS pr ORDER BY pr DESC LIMIT 6", i=i) or []
        writer = list(dict.fromkeys(DLG.orig(r['n']) for r in rows if r['t'] == 'SANG_TAC_BAI'))[:2]
        singer = list(dict.fromkeys(DLG.orig(r['n']) for r in rows if r['t'] != 'SANG_TAC_BAI'))[:2]
        who = ([f'sáng tác: {", ".join(writer)}'] if writer else []) + ([f'trình bày: {", ".join(singer)}'] if singer else [])
        return f'• {DLG.orig(nd["name"])} – {job}' + (f' ({"; ".join(who)})' if who else '')
    track = top_songs(i)
    return f'• {DLG.orig(nd['name'])}' + (f' – {', '.join(ph)}' if ph else '') + (f'; bài: {', '.join(track)}' if track else '')

def clarify_question(ids, opening='Bạn đang hỏi về ai trong số này?'):
    ids = sorted(dict.fromkeys((i for i in ids if i in D['node'])), key=lambda i: -degree(i))[:NUM_CLARIFY]
    return opening + '\n' + '\n'.join((clarify_line(i) for i in ids))

def bare_ambiguous_name(q):
    ms = NR.recognize(q)
    child = re.sub('[\\W_]+', ' ', q).strip().lower()
    if len(ms) != 1 or DLG.canon(ms[0]['span']) != DLG.canon(child):
        return None
    uv = [(i, sc) for i, sc in ms[0]['ids'] if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
    if len(uv) < 2:
        return None
    top = max((sc for _, sc in uv))
    use = [i for i, sc in uv if sc >= 1.0]
    if len(use) == 1 and degree(use[0]) >= 5:
        return None
    cands = [i for i, sc in uv if sc >= min(top, 0.85)]
    return cands if len(cands) >= 2 else None

def parse_json(out):
    t = re.sub('(?s)<think>.*?</think>|```(?:json)?', '', out or '')
    a, b = (t.find('{'), t.rfind('}'))
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(t[a:b + 1])
    except Exception:
        try:
            return json.loads(re.sub(',\\s*([}\\]])', '\\1', t[a:b + 1]))
        except Exception:
            return None
NUM_TOK_UNDERSTAND = int(os.environ.get('NLU_NUM_PREDICT', '300'))
CACHE_UNDERSTAND = DLG.LRU(1000)

def call_model(msgs, timeout=None, reason=None, num_tok=None):
    url = os.environ.get('LLM_BASE_URL', 'http://127.0.0.1:11435/v1')
    model = os.environ.get('NLU_MODEL') or os.environ.get('LLM_MODEL', 'hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M')
    to = timeout or float(os.environ.get('NLU_TIMEOUT', '15'))
    if os.environ.get('LLM_GOC', '1') == '1' and D.get('ollama_chat'):
        tk = DLG.STEP_LLM.set('hieu_cau')
        try:
            return D['ollama_chat'](msgs, num_tok or NUM_TOK_UNDERSTAND, 0, None, to, reason)
        finally:
            DLG.STEP_LLM.reset(tk)
    if os.environ.get('LLM_GOC', '1') == '1':
        body = json.dumps({'model': model, 'messages': msgs, 'stream': False, 'think': False, 'keep_alive': os.environ.get('LLM_KEEP_ALIVE', '60m'), 'options': {'num_ctx': int(os.environ.get('LLM_NUM_CTX', '8192')), 'num_predict': 700, 'temperature': 0, 'top_k': 1, 'seed': int(os.environ.get('LLM_SEED', '20261214'))}}).encode()
        r = json.loads(urllib.request.urlopen(urllib.request.Request(re.sub('/v1/?$', '', url) + '/api/chat', body, {'Content-Type': 'application/json'}), timeout=to).read())
        return r['message']['content']
    body = json.dumps({'model': model, 'messages': msgs, 'temperature': 0, 'max_tokens': 700, 'reasoning_effort': os.environ.get('LLM_REASONING', 'none')}).encode()
    r = json.loads(urllib.request.urlopen(urllib.request.Request(url + '/chat/completions', body, {'Content-Type': 'application/json'}), timeout=to).read())
    return r['choices'][0]['message']['content']

def resolve_id(id_mh, sentence, q, pt, st, ctx, other=(), types=None):
    if not id_mh or id_mh not in D['node']:
        return None
    name_val = DLG.orig(D['node'][id_mh]['name'])
    uv = DLG.candidates(name_val, st.get('focus') or [])
    if not uv:
        return ('chon', id_mh)
    if types:
        typed_ = [i for i, sc in uv if sc >= 1.0 and D['node'].get(i, {}).get('type') in types]
        if typed_ == [id_mh]:
            return ('chon', id_mh)
    qs = sentence if name_val.lower() in sentence.lower() else q if name_val.lower() in q.lower() else f'{name_val} {sentence}'
    kq, v = DLG.pick_entity(qs, name_val, uv, pt, st, list(other), None, False, qs, context=ctx)
    return ('chon', v) if kq == 'chon' else ('hoi_lai', v) if kq in ('hoi_lai', 'sinh_doi') else None
SYS_WITH_CONTEXT = " Khoá hanh_vi (BẮT BUỘC, một giá trị): hoi (hỏi về âm nhạc / nghệ sĩ) | khang_dinh (người dùng tự nêu một nhận định, không hỏi; khi đó sub_questions = câu hỏi có / không kiểm chứng nhận định đó) | phan_doi (người dùng nói câu trả lời trước SAI hoặc bảo kiểm lại; sub_questions = câu hỏi lượt trước) | xa_giao (chào / cảm ơn / hỏi thăm trợ lý / tâm sự, không hỏi kiến thức; sub_questions = []) | sua (người dùng sửa người / vật mà lượt trước đã hiểu, chỉ ra người đúng hoặc nói người kia; sub_questions = []) | ngoai_pham_vi (hỏi kiến thức KHÔNG thuộc âm nhạc / nghệ sĩ Việt; sub_questions = []). Cờ mo_rong = true nếu người dùng xin kể thêm / liệt kê đầy đủ / chi tiết hơn điều vừa nói (sub_questions = câu hỏi lượt trước, constraints.day_du = true). Câu trả lời ngắn chọn một người trong danh sách lượt trước ('người thứ hai', 'Phạm Kiều Vân ấy') = câu hỏi lượt trước với subject là người được chọn. Câu hỏi về điểm CHUNG / giao của nhiều thực thể ('ai viết bài cho cả A, B và C', 'A và B cùng hát với ai') = MỘT câu con với subject = null, object = null, relation và type của câu. Mỗi câu con có thêm (chỉ ghi khi có): tham_chieu_luot (1–3: ý đó nói về thực thể / danh sách của lượt nào trong LƯỢT TRƯỚC); chi_so_danh_sach (số thứ tự trong danh sách lượt đó khi người dùng nói 'người thứ 3', 'bài thứ hai', 'người cuối' = -1); tham_chieu_gia_tri = [{\"loai\": mua | nam | cuoc_thi, \"chi_dinh\": từ chỉ định}] khi câu dùng lại giá trị của lượt trước ('mùa đó', 'năm ấy', 'cuộc thi đó'); hoi_tiep = true khi câu là câu hỏi tiếp lược bớt, dùng lại quan hệ của lượt trước ('Còn X thì sao?', 'thế còn bài nào?'): khi đó vẫn điền relation của lượt trước và thực thể mới; phep so_sanh_gia_tri (ai / bên nào HƠN, NHẤT giữa các thực thể đã nêu) kèm neo = các id và tieu_chi = khoá thuộc tính hoặc quan hệ được so (ngay_sinh khi so tuổi, giai khi so giải, tac_pham khi so số bài…). 'Người / bài thứ N' luôn là mục thứ N của danh sách vừa hiển thị: đặt chi_so_danh_sach = N, subject = null (không ghép với chủ thể cũ)."
SYS_WITH_CONTEXT = DOM.ap(SYS_WITH_CONTEXT)  # lĩnh vực theo APP_DOMAIN (app/domain.py)
if DOM.INTL:
    SYS_WITH_CONTEXT = PI.sua_sys(SYS_WITH_CONTEXT)

SYS_ROLE = ('Bạn là bộ PHÂN TÍCH câu hỏi cho chatbot về nghệ sĩ nhạc Việt. Chỉ trả JSON đúng dạng {"sub_questions": [...]}. Tách mỗi ý hỏi thành một câu con. '
            'Với khoá QUAN HỆ (có [vai: …] trong danh mục): ghi relation = khoá và vai = {tên_vai: id}: điền id thực thể vào ĐÚNG tên vai theo NGHĨA câu (ai làm hành động, ai nhận); '
            'vai được hỏi ghi "?"; nhiều thực thể cùng một vai ghi danh sách id; hai vai đều có id khi câu hỏi CÓ / KHÔNG giữa hai thực thể. Vai không phụ thuộc thứ tự chữ trong câu: '
            '"Ai viết bài cho X", "X được ai viết bài cho", "X hát bài của ai" cùng một khung. Với khoá THUỘC TÍNH, gioi_thieu, ngoai_danh_muc: ghi subject = id thực thể được hỏi. '
            'type (yes_no | quan_he | count | list | value | intro | compare | loc | other); loai_dap_an (NGUOI | NHOM_NHAC | BAI_HAT | ALBUM | CUOC_THI | GIAI_THUONG | CONG_TY | NAM | NOI | SO | DUNG_SAI | QUAN_HE | GIOI_THIEU); '
            'phep (liet_ke | gia_tri | dem | co_khong | quan_he | gioi_thieu | xep_hang | canh_giua | so_sanh_tap | so_sanh_gia_tri); constraints (nam, mua, hang, vai_tro nếu câu nêu); '
            'relation_con (loại cụ thể người dùng nêu, vd «featuring», «hợp ca», «anh trai»); cum_hoi (BẮT BUỘC khi relation = ngoai_danh_muc). '
            'Câu hỏi "A với B có quan hệ gì" = type quan_he, relation null, subject A, object B. Không có khoá nào đúng nghĩa thì relation = ngoai_danh_muc, KHÔNG thay bằng khoá gần nghĩa. '
            'id CHỈ lấy trong ỨNG VIÊN; đại từ (anh ấy, cô ấy, ông ấy…) = thực thể đang được nói tới trong LƯỢT TRƯỚC. '
            'Nếu một tên có nhiều ứng viên ngang nhau mà câu không đủ phân biệt, ghi mo_ho = [các id]. '
            'type loc = lọc danh sách nghệ sĩ theo điều kiện (tên chứa, năm sinh, quê, nghề, công ty), KHÔNG có relation, constraints dùng ten_chua / nam_sinh / que / nghe / cong_ty / loai. '
            'Câu KHÔNG hỏi về âm nhạc / nghệ sĩ (nấu ăn, thời tiết, thể thao, lập trình…): hanh_vi = ngoai_pham_vi, sub_questions = []. '
            'Hỏi "nhiều nhất / nổi tiếng nhất / ít nhất": thêm constraints.xep_hang = "nhat" (hoặc "it_nhat"), phep = xep_hang. '
            'Câu hỏi quan hệ / điểm chung giữa NHIỀU thực thể ("A, B và C có quan hệ gì", "ai viết cho cả A và B") = MỘT câu con có neo = [các id], không tách thành từng cặp. '
            'Câu trần thuật người dùng tự khẳng định (không hỏi) thì hanh_vi = khang_dinh và sub_questions = câu có / không kiểm chứng điều đó. '
            '"Người / bài thứ N" trong danh sách lượt trước: tham_chieu_luot = số lượt, chi_so_danh_sach = N, không ghi subject. Bỏ mọi khoá rỗng; không giải thích.')
SYS_ROLE = DOM.ap(SYS_ROLE)  # lĩnh vực theo APP_DOMAIN (app/domain.py)
if DOM.INTL:
    SYS_ROLE = PI.SYS_ROLE
ROLE_FRAME = lambda: os.environ.get('ROLE_FRAME', '1') == '1'
RE_WH_CLAUSE = re.compile('(?i)(?<!\\w)(?:ai|gì|nào|đâu|bao nhiêu|mấy|bao giờ|khi nào|lúc nào|thế nào|ra sao)(?!\\w)|(?:không|chưa)\\s*\\??\\s*$')
RE_CLAUSE_WH = re.compile('\\?|[;]|,\\s+(?=\\S+\\s+\\S+\\s+\\S+)|\\s+(?:và|còn|rồi|với lại)\\s+(?=\\S+\\s+\\S+\\s+\\S+)')


def key_supported(rel, sentence, names, top=3):
    if not ROLE_FRAME():
        return False
    from app.nlu import role_frame as RF
    try:
        sel = RF.select_keys(RF.mask(sentence, names), k=top)
    except Exception:
        return False
    return bool(sel) and rel in sel[0]


RE_ASK_CMD = re.compile('(?i)^\\s*(?:cho (?:mình|tôi|em|tớ) (?:biết|hỏi|xin)|kể (?:tên|ra)?|liệt kê|hãy kể)(?!\\w)')


def _is_clause(c):
    c = c.strip()
    return len(c.split()) >= 2 and bool(RE_WH_CLAUSE.search(c + ' ?' if c.endswith(('không', 'chưa')) else c) or RE_ASK_CMD.search(c))


def wh_clauses(q):
    parts, seps, pos = [], [], 0
    for m in RE_CLAUSE_WH.finditer(q or ''):
        parts.append((q[pos:m.start()], m.group(0)))
        pos = m.end()
    parts.append(((q or '')[pos:], ''))
    out, carry = [], ''
    for text, sep in parts:
        seg = (carry + text).strip()
        if not seg:
            carry = ''
            continue
        if _is_clause(seg) or sep.strip() in ('?', ';') or not sep:
            if _is_clause(seg):
                out.append(seg)
            carry = ''
        else:
            carry = seg + ' ' + sep.strip() + ' '
    return out


def _fs_bank():
    if '_fs_bank' not in D:
        from app.nlu import fewshot_bank as FB
        D['_fs_bank'] = FB.build(EXAMPLE + EXAMPLE_SUBJ)
    return D['_fs_bank']


def clause_types(q, q_raw):
    from app.nlu import wh_words as WH
    named = named_frame(q, q_raw)
    anchors = {D['node'][i or c[0]]['type'] for _, i, c in named if (i or c) and (i or c[0]) in D['node']}
    w = WH.wh_of(q_raw or q, [sp for sp, _, _ in named])
    ans = WH.ANSWER_TYPES.get((w or {}).get('loai_dap_an')) if w and w.get('phep') in ('liet_ke', 'xep_hang') else None
    if ans:
        from app.nlu import rule_trace as RT
        RT.hit('1.1')
    return anchors, ans


def role_catalog(mq, anchor_types=None, ans_types=None, top=8):
    from app.nlu import role_frame as RF
    sel = None
    try:
        sel = RF.select_keys(mq, k=60)
    except Exception:
        sel = None
    keys = sel[0] if sel else list(RF.ROLE_KEYS) + list(DLG.TT_YN) + ['gioi_thieu']
    if ans_types:
        kept = [k for k in keys if k not in RF.ROLE_KEYS or RF.fits_types(k, anchor_types, ans_types)]
        if any(k in RF.ROLE_KEYS for k in kept):
            from app.nlu import rule_trace as RT
            if len(kept) < len(keys):
                RT.hit('1.3')
            keys = kept
    keys = keys[:top]
    lines = []
    voc = vocabulary()
    for k in keys:
        if k in RF.ROLE_KEYS and RF.ROLE_KEYS[k].get('noi_bo'):
            continue
        if k in RF.ROLE_KEYS:
            lines.append(RF.catalog_line(k))
        elif k in voc:
            lines.append(f'- {k}: {voc[k][:90]}')
    for k, e in RF.ROLE_KEYS.items():
        if e.get('phep') and (not ans_types or RF.fits_types(k, anchor_types, ans_types)):
            lines.append(RF.catalog_line(k).replace(f'- {k} ', f'- {k} (phép {e["phep"]}) ', 1))
    for k in ('gioi_thieu', 'ngoai_danh_muc'):
        if k not in keys:
            lines.append(f'- {k}: {voc[k][:90]}')
    return 'DANH MỤC (khoá relation):\n' + '\n'.join(lines), (sel[1] if sel else None)


EXAMPLE += [{'lich': [], 'cau': 'Thu Lam và Diệp Anh có cùng dòng nhạc không?', 'ung': ['e4 | Thu Lam | ca sĩ', 'e2 | Diệp Anh | ca sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'neo': ['e4', 'e2'], 'relation': 'dong_nhac', 'type': 'yes_no', 'phep': 'so_sanh_tap', 'loai_dap_an': 'DUNG_SAI'}]}},
            {'lich': [], 'cau': 'Ai lớn tuổi hơn, Kha Vĩ hay Thu Lam?', 'ung': ['e7 | Kha Vĩ | ca sĩ', 'e4 | Thu Lam | ca sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'neo': ['e7', 'e4'], 'relation': 'ngay_sinh', 'type': 'value', 'phep': 'so_sanh_gia_tri', 'tieu_chi': 'ngay_sinh', 'loai_dap_an': 'NGUOI'}]}},
            {'lich': [], 'cau': 'Khôi Vũ và Diệp Anh, ai đoạt nhiều giải hơn?', 'ung': ['e1 | Khôi Vũ | ca sĩ', 'e2 | Diệp Anh | ca sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'neo': ['e1', 'e2'], 'relation': 'giai', 'type': 'value', 'phep': 'so_sanh_gia_tri', 'tieu_chi': 'giai', 'loai_dap_an': 'NGUOI'}]}},
            {'lich': [], 'cau': 'Khôi Vũ có hát cùng Kha Vĩ không?', 'ung': ['e1 | Khôi Vũ | ca sĩ', 'e7 | Kha Vĩ | ca sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e1', 'object': 'e7', 'relation': 'hat_cung', 'type': 'yes_no', 'phep': 'canh_giua'}]}},
            {'lich': [], 'cau': 'Những ca sĩ nào hát dòng nhạc Bolero Xanh?', 'ung': ['e9 | Bolero Xanh | dòng nhạc'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e9', 'relation': 'dong_nhac', 'type': 'list', 'an_so': 'nguon', 'neo': ['e9'], 'loai_dap_an': 'NGUOI', 'phep': 'liet_ke'}]}},
            {'lich': [], 'cau': 'Hải Long có viết bài cho Diệp Anh không? Diệp Anh có hát bài của Kha Vĩ không?', 'ung': ['e6 | Hải Long | nhạc sĩ', 'e2 | Diệp Anh | ca sĩ', 'e7 | Kha Vĩ | nhạc sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e6', 'object': 'e2', 'relation': 'viet_cho', 'type': 'yes_no', 'phep': 'canh_giua'}, {'subject': 'e2', 'object': 'e7', 'relation': 'tac_gia', 'type': 'yes_no', 'phep': 'canh_giua'}]}},
            {'lich': [], 'cau': 'Hải Long có phải huấn luyện viên của Thu Lam không? Thu Lam có phải học trò của Kha Vĩ không?', 'ung': ['e6 | Hải Long | ca sĩ', 'e4 | Thu Lam | ca sĩ', 'e7 | Kha Vĩ | nhạc sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e4', 'object': 'e6', 'relation': 'thay', 'type': 'yes_no', 'phep': 'canh_giua'}, {'subject': 'e7', 'object': 'e4', 'relation': 'hoc_tro', 'type': 'yes_no', 'phep': 'canh_giua'}]}},
            {'lich': [], 'cau': 'Thu Lam và Diệp Anh song ca những bài nào? Ai là thầy của Thu Lam?', 'ung': ['e4 | Thu Lam | ca sĩ', 'e2 | Diệp Anh | ca sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e4', 'object': 'e2', 'relation': 'hat_cung', 'type': 'list', 'loai_dap_an': 'BAI_HAT', 'phep': 'canh_giua'}, {'subject': 'e4', 'relation': 'thay', 'type': 'list', 'an_so': 'nguon', 'neo': ['e4'], 'loai_dap_an': 'NGUOI', 'phep': 'liet_ke'}]}},
            {'lich': [], 'cau': 'Ca sĩ nào từng hát nhạc của Hải Long?', 'ung': ['e6 | Hải Long | nhạc sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e6', 'relation': 'viet_cho', 'type': 'list', 'an_so': 'dich', 'neo': ['e6'], 'loai_dap_an': 'NGUOI', 'phep': 'liet_ke'}]}},
            {'lich': [], 'cau': 'Album Mùa Thu Xa của Thu Lam phát hành năm nào?', 'ung': ['e10 | Mùa Thu Xa | album', 'e11 | Mùa Thu Xa | bài hát', 'e4 | Thu Lam | ca sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e10', 'relation': 'phat_hanh', 'type': 'value', 'xac_dinh': {'nghe_si': 'e4'}, 'loai_dap_an': 'NAM', 'phep': 'gia_tri'}]}},
            {'lich': ['Hải Long sáng tác dòng nhạc gì?'], 'cau': 'Kha Vĩ hát những bài nào của ông ấy?', 'ung': ['e7 | Kha Vĩ | ca sĩ', 'e6 | Hải Long | nhạc sĩ'],
             'ra': {'hanh_vi': 'hoi', 'sub_questions': [{'subject': 'e7', 'object': 'e6', 'relation': 'tac_pham', 'type': 'list', 'loai_dap_an': 'BAI_HAT', 'phep': 'liet_ke'}]}}]
EXAMPLE_SUBJ = [{'lich': [], 'tt': ['Lượt 1: hỏi «Thu Lam hợp tác với những ai?» | thực thể: Thu Lam [e4] (chủ thể)', '  danh sách lượt 1 vừa hiển thị: 1. Kha Vĩ; 2. Hải Long; 3. Diệp Anh'], 'cau': 'Còn người thứ hai thì sao, sinh năm nào?', 'ung': ['e4 | Thu Lam | ca sĩ'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': None, 'object': None, 'relation': 'ngay_sinh', 'type': 'value', 'constraints': {}, 'tham_chieu_luot': 1, 'chi_so_danh_sach': 2}]}}, {'lich': [], 'tt': ['Lượt 1: hỏi «Khôi Vũ song ca với ai?» | thực thể: Khôi Vũ [e1] (chủ thể)', '  danh sách lượt 1 vừa hiển thị: 1. Diệp Anh; 2. Thu Lam; 3. Kha Vĩ', 'Lượt 2: hỏi «Khôi Vũ là ai?» | thực thể: Khôi Vũ [e1] (chủ thể)'], 'cau': 'Người thứ 3 thì sao?', 'ung': ['e1 | Khôi Vũ | ca sĩ'], 'ra': {'ngoai_pham_vi': False, 'sub_questions': [{'subject': None, 'object': None, 'relation': 'gioi_thieu', 'type': 'intro', 'constraints': {}, 'tham_chieu_luot': 1, 'chi_so_danh_sach': 3}]}}]
STATS_JSON = {'goi': 0, 'hong_lan1': 0, 'hong_ca_hai': 0}

def _log_json(q, times, ok):
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'logs', 'nlu_json.jsonl'), 'a') as f:
            f.write(json.dumps({'q': q, 'lan': times, 'ok': ok}, ensure_ascii=False) + '\n')
    except Exception:
        pass
THEY_REL = {'hat_cung': 'hat', 'dong_nghiep': 'hat', 'hop_tac': 'hat', 'viet_cho': 'tp', 'sang_tac_bai': 'tp', 'tac_gia': 'tp', 'tac_pham': 'tp', 'nguoi_hat': 'tp', 'thay': 'tt', 'hoc_tro': 'tt', 'noi_sinh': 'que', 'que_quan': 'que', 'giai': 'giai', 'cuoc_thi': 'thi', 'vai_tro_cuoc_thi': 'thi', 'hien_tai': 'hd', 'nam_hoat_dong': 'hd'}
RE_CLAUSE = re.compile('\\?|[,;]|\\s+(?:và|hay|với lại|còn|rồi)\\s+(?=\\S+\\s+\\S+)')
WORD_COMMON = {'bao giờ', 'khi nào', 'năm nào', 'chi tiết', 'thông tin', 'thế nào', 'ra sao', 'gần đây', 'tham gia', 'chương trình'}

def missed_clauses(q, r):
    sub = (r or {}).get('sub') or []
    if not sub or any((x['type'] == 'intro' or x['relation'] == 'gioi_thieu' for x in sub)):
        return []
    they = lambda k: THEY_REL.get(k, k)
    has = {they(x['relation']) for x in sub if x.get('relation')}
    missed = []
    for c in [c.strip() for c in RE_CLAUSE.split(q or '') if c and len(c.split()) >= 3]:
        rels = []
        for k, p in DLG.LEX:
            try:
                m_ = [m.group(0) for m in re.finditer(p, c.lower())]
            except re.error:
                m_ = []
            if any((x.strip() not in WORD_COMMON for x in m_ if x.strip())):
                rels.append(k)
        rels = [k for k in rels if k not in ('noi_bat', 'tieu_su', 'nghe')]
        if rels and (not any((they(k) in has for k in rels))):
            missed.append((c, {they(k) for k in rels}))
    return missed[:2]

def needs_object(x):
    return bool(x.get('subject')) and (not x.get('object')) and (x['type'] == 'quan_he' or (x['type'] == 'yes_no' and x.get('relation') in DLG.MEANING))

def _frame_issues(r, q, q_raw):
    out = []
    if r.get('_id_ngoai'):
        out.append('subject / object CHỈ được là id có trong ỨNG VIÊN (' + ', '.join(r['_id_ngoai'][:3]) + ' không có trong danh sách)')
    missing = [x['cau'] for x in r.get('sub') or [] if needs_object(x)]
    if missing:
        out.append('ý ' + '; '.join((f'«{c}»' for c in missing)) + " hỏi quan hệ giữa HAI thực thể: phải điền object là id của thực thể thứ hai trong ỨNG VIÊN (tên đứng sau 'với')")
    out += list(r.get('_vai_loi') or [])
    fctx = r.get('_fctx')
    if fctx is not None:
        from app.nlu import frame_check as FC
        out += [h for h in FC.hints(fctx) if h not in out]
    out += [h for h in catalog_hints(r, q, q_raw) if h not in out]
    return out


def _settle(r):
    from app.nlu import frame_check as FC
    for x in r.get('sub') or []:
        if needs_object(x):
            KO.ghi_o(x, 'thieu_doi_tuong', True, 'bang_hu_tu', 'thieu_doi_tuong')
    if r.get('_id_ngoai'):
        r['id_ngoai_hoi_lai'] = True
    fctx = r.get('_fctx')
    if fctx is not None and any(c.get('sua') for c in fctx.conflicts):
        F = FC.resolve({'act': {k: r.get(k) for k in ('hanh_vi', 'chao', 'ngoai_pham_vi', 'phan_doi')}, 'sub': r.get('sub') or []}, fctx)
        r['sub'] = F['sub']
        for k in ('hanh_vi', 'chao', 'ngoai_pham_vi', 'phan_doi'):
            r[k] = F['act'].get(k, r.get(k))
        r['_uu_tien'] = fctx.notes
    return r


def catalog_hints(r, q, q_raw=None):
    out = []
    for x in r.get('sub') or []:
        clause = x.get('cau') or q
        from app.nlu import relation_catalog as CAT
        base = CAT.base_key(x.get('relation')) if x.get('relation') else None
        anchor = x.get('subject') or next(iter(x.get('neo') or []), None)
        a_type = D['node'].get(anchor, {}).get('type') if anchor else None
        ans = CAT.ANSWER_TYPE.get(WH.normalize_answer_type(x.get('loai_dap_an')) or '')
        if base and a_type and ans and not CAT.fits(base, a_type, ans) and not CAT.repair(base, a_type, ans):
            ok = [k for k in CAT.CATALOG if CAT.fits(k, a_type, ans)]
            out.append(f'ý «{clause[:60]}»: quan hệ {x["relation"]} không nối loại {a_type} với {"/".join(sorted(ans))}'
                       + (f' -> chọn một trong: {", ".join(ok[:5])}' if ok else ''))
    return out


def understand_message(q, st, q_raw=None):
    from app.nlu import text_normalizer as NORM_
    mh = bare_ambiguous_name(q_raw or q) or bare_ambiguous_name(NORM_.strip_fillers(q_raw or q, min_words=1))
    if mh:
        return {'chao': False, 'ngoai_pham_vi': False, 'phan_doi': False, 'mo_rong': False, 'ung_vien': [DLG.orig(D['node'][i]['name']) for i in mh[:NUM_CANDIDATE]], 'sub': [{'cau': q, 'subject': None, 'object': None, 'relation': None, 'type': 'intro', 'dang': 'gioi_thieu', 'constraints': {}, 'mo_ho': mh}]}
    r = _understand_once(q, st, q_raw)
    if r and not r.get('_goi_lai'):
        music = _frame_issues(r, q, q_raw)
        if music:
            r2 = _understand_once(q, st, q_raw, music='; '.join(music) + '.', reason='kiem_khung', num_times=1, apply_rules=True)
            if r2 and (len(r2.get('sub') or []) >= len(r.get('sub') or []) or (not r.get('sub') and (r2.get('chao') or r2.get('ngoai_pham_vi')))):
                r2['ung_vien'] = r.get('ung_vien')
                r2['_goi_lai_vi'] = music
                r = r2
            _settle(r)
    elif r:
        _settle(r)
    if r and not r.get('sub') and not r.get('chao') and not r.get('phan_doi'):
        x_ = entity_only_subquestion(q, q_raw)
        if x_:
            r['ngoai_pham_vi'] = False
            x_['hanh_vi'] = r.get('hanh_vi') or 'hoi'
            from app.nlu import frame_check as FC
            fc_ = FC.Ctx(q, q_raw, st)
            r['sub'] = FC.resolve(FC.check([x_], {'hanh_vi': 'hoi'}, fc_, stages=('loai_vai', 'dac_trung')), fc_)['sub']
    pair_all_ = [y for y in (r or {}).get('sub') or [] if DOM.INTL and y.get('type') == 'quan_he' and y.get('subject') and y.get('object')]
    for c, they_c in missed_clauses(q_raw or q, r) if r else []:
        if pair_all_ and not NR.named_ids(c) and not ((pronoun_features(c) or {}).get('tap') is False):
            # vế sót không nêu tên ai («ai sản xuất cho ai») trong câu hỏi quan hệ giữa HAI người: câu cặp (mọi quan hệ, cả chiều) đã trả lời
            from app.nlu import rule_trace as RT
            RT.hit('1.y_sot_cap', note=c[:40])
            continue
        rd = _understand_once(c + ' ?', st, c + ' ?', reason='y_sot', num_times=1)
        more = [x for x in (rd or {}).get('sub') or [] if x.get('relation') and THEY_REL.get(x['relation'], x['relation']) in they_c]
        for x in more:
            if not x.get('subject') and r['sub'] and (x['type'] != 'count'):
                    KO.ghi_o(x, 'subject', r['sub'][0].get('subject'), 'chu_the_chung', 'y_them')
            covered = any(DLG.canon(y.get('cau') or '') == DLG.canon(x.get('cau') or '') and (y.get('object') or None) == (x.get('object') or None) for y in r['sub'])
            if x.get('subject') and x.get('thieu_tham_chieu'):
                x['thieu_tham_chieu'] = False
            if not covered and not any(((y['subject'], y['relation']) == (x['subject'], x['relation']) for y in r['sub'])):
                r['sub'].append(x)
        r.setdefault('_y_sot', []).append({'menh_de': c, 'them': [x.get('relation') for x in more]})
    if r and r.get('sub') and ROLE_FRAME():
        wc = wh_clauses(q_raw or q)
        if len(wc) > len(r['sub']):
            added = []
            for c in wc:
                if pair_all_ and not NR.named_ids(c) and not ((pronoun_features(c) or {}).get('tap') is False):
                    continue
                rd = _understand_once(c.rstrip(' ?') + ' ?', st, c.rstrip(' ?') + ' ?', reason='tach_tu_hoi', num_times=1, apply_rules=True)
                for x in (rd or {}).get('sub') or []:
                    # câu «A với B có quan hệ gì» (type quan_he) không có khoá relation nhưng vẫn là một ý (quốc tế)
                    pair_q_ = DOM.INTL and x.get('type') == 'quan_he' and x.get('subject') and x.get('object')
                    if (not x.get('relation') and not pair_q_) or x.get('relation') in ('gioi_thieu',) and any(y['relation'] == 'gioi_thieu' for y in r['sub']):
                        continue
                    if not x.get('subject') and r['sub'] and x['type'] != 'count' and not x.get('neo') and not x.get('tu_y_truoc'):
                                    KO.ghi_o(x, 'subject', r['sub'][0].get('subject'), 'chu_the_chung', 'y_them')
                    if DOM.INTL and any(DLG.canon(y.get('cau') or '') == DLG.canon(x.get('cau') or '') and y.get('relation') == x.get('relation')
                                        and y.get('type') == x.get('type') for y in r['sub'] + added):
                        continue   # cùng vế, cùng quan hệ đã có (chỉ khác chủ thể do giải đại từ lại theo vế tách riêng) → giữ ý đã có
                    if pair_q_ and any(y.get('type') == 'quan_he' and {y.get('subject'), y.get('object')} == {x['subject'], x['object']} for y in r['sub'] + added):
                        continue
                    if not any((y.get('relation'), y.get('subject'), y.get('object')) == (x.get('relation'), x.get('subject'), x.get('object')) for y in r['sub'] + added):
                        added.append(x)
            if added:
                r['sub'] = r['sub'] + added[:len(wc) - len(r['sub'])]
            r['_tach_tu_hoi'] = {'menh_de': wc, 'them': [x.get('relation') for x in added]}
    if r and len(r.get('sub') or []) > 1:
        from app.nlu import frame_check as FC
        r['sub'] = FC.run('loai_vai', {'act': {}, 'sub': r['sub']}, FC.Ctx(q, q_raw, st, named=[], feats={'ten': [], 'nguoi': [], 'wh': None, 'loc': {}}), only={'K.8', 'K.7'})['sub']
    if r:
        r.pop('_fctx', None)
    return r

COMPACT = lambda: os.environ.get('LUONG_GON') == '1'
NUM_TOK_COMPACT = int(os.environ.get('NLU_NUM_PREDICT_GON', '250'))

def _understand_once_compact(q, st, q_raw=None, music=None, reason=None, num_times=2):
    from app.nlu import compact_nlu as CNLU
    lt = st.get('luot_truoc') or {}
    with DLG.timed('ung_vien'):
        msgs, code, meta = CNLU.build(q, q_raw, st)
    if music:
        msgs[-1]['content'] += f'\nLƯU Ý: {music}'
    inverse = {v: k for k, v in code.items()}
    k_count = json.dumps(['gon', msgs[-1]['content'], [m['content'] for m in msgs[1:-1]]], ensure_ascii=False)
    d_count = CACHE_UNDERSTAND.get(k_count)
    d, recall = (None, False)
    STATS_JSON['goi'] += 1
    for times in range(0 if d_count is not None else num_times):
        try:
            d = CNLU.to_long(parse_json(call_model(msgs if times == 0 else msgs + [{'role': 'user', 'content': 'Chỉ trả về MỘT JSON hợp lệ.'}], reason=reason if times == 0 else 'json_hong', num_tok=NUM_TOK_COMPACT)), inverse)
        except Exception:
            d = None
        if isinstance(d, dict) and (d.get('sub_questions') or d.get('ngoai_pham_vi') or d.get('hanh_vi') in ('xa_giao', 'phan_doi', 'xac_nhan')):
            _log_json(q, times + 1, True)
            break
        STATS_JSON['hong_lan1' if times == 0 else 'hong_ca_hai'] += 1
        d, recall = (None, True)
    if d_count is not None:
        d = json.loads(json.dumps(d_count))
    if d is None:
        _log_json(q, 2, False)
        return None
    CACHE_UNDERSTAND.put(k_count, json.loads(json.dumps(d)))
    out = {k: bool(d.get(k)) for k in ('chao', 'ngoai_pham_vi', 'phan_doi')}
    out['hanh_vi'] = d.get('hanh_vi') or 'hoi'
    out['mo_rong'] = bool(CNLU.RE_EXPAND.search(q_raw or q)) and not NR.named_ids(q_raw or q)
    out['_goi_lai'] = recall
    out['_json'] = d
    out['_ngu_canh'] = meta
    out['_id_ngoai'] = []
    CAND_SENTENCE.set(tuple(dict.fromkeys(NR.named_ids(q_raw or q, only_clear=False) + NR.named_ids(q, only_clear=False))))
    with DLG.timed('chon_thuc_the'):
        out['sub'] = resolve_subquestions(q, d, st, lt, q_raw)
    from app.nlu import frame_check as FC
    _validate(out, FC.Ctx(q, q_raw, st, inverse))
    out['ung_vien'] = [DLG.orig(D['node'][i]['name']) + f' [{i}]' for i in code if i in D['node']]
    return out

def _understand_once(q, st, q_raw=None, music=None, reason=None, num_times=2, seed=None, apply_rules=False):
    from app.nlu import text_normalizer as NORM
    lt = st.get('luot_truoc') or {}
    schedule = [lt.get('q') or '', (lt.get('a') or '')[:ANSWER_MAX]] if lt else []
    if COMPACT():
        return _understand_once_compact(q, st, q_raw, music, reason, num_times)
    with DLG.timed('ung_vien'):
        uv = candidates([q] + schedule)
        if q_raw and q_raw != q:
            for k_, v_ in candidates([q_raw]).items():
                if k_ not in uv:
                    uv = {k_: v_, **uv}
            uv = dict(list(uv.items())[:NUM_CANDIDATE + 2])
    ct = next((i for i in st.get('chu_the_gon') or [] if i in D['node']), None)
    if ct and ct not in uv:
        uv[ct] = f'{ct} | {DLG.orig(D['node'][ct]['name'])} | {DLG.describe(ct).get('mo_ta') or D['node'][ct]['type']}'
    msgs = [{'role': 'system', 'content': SYS + SYS_WITH_CONTEXT + '\n\n' + catalog()}]
    for v in EXAMPLE + EXAMPLE_SUBJ:
        msgs += [{'role': 'user', 'content': _message(v['lich'], v['cau'], v['ung'], state=v.get('tt'))}, {'role': 'assistant', 'content': json.dumps(compact(v['ra']), ensure_ascii=False)}]
    for i in list(dict.fromkeys(it['node_id'] for it in (st.get('focus_stack') or [])[:12])):
        if True:
            if i in D['node'] and i not in uv:
                uv[i] = f'{i} | {DLG.orig(D['node'][i]['name'])} | {DLG.describe(i).get('mo_ta') or D['node'][i]['type']}'
    code = {i: f'e{k + 1}' for k, i in enumerate(uv)}
    inverse = {v: k for k, v in code.items()}
    tt_ = state_lines(st, code)
    line_cand = [code[i] + ' | ' + v.split(' | ', 1)[1] for i, v in uv.items()]
    role_info = None
    if ROLE_FRAME():
        from app.nlu import role_frame as RF
        names_ = [(v.split(' | ')[1], [i]) for i, v in uv.items()]
        mq = RF.mask(q_raw or q, names_)
        at_, ans_ = clause_types(q, q_raw)
        cat_text, role_info = role_catalog(mq, at_, ans_)
        if DOM.INTL:   # luật chiều / phân biệt cho các khoá quốc tế có mặt trong danh mục đã chọn
            rl_ = PI.rules_intl({k for k in RF.ROLE_KEYS if f'- {k} ' in cat_text})
            cat_text += ('\n' + rl_) if rl_ else ''
        exs = RF.select_examples(mq, _fs_bank(), k=4, seed=seed)
        msgs = [{'role': 'system', 'content': SYS_ROLE + SYS_WITH_CONTEXT + '\n\n' + cat_text}]
        for v in exs:
            msgs += [{'role': 'user', 'content': _message(v['lich'], v['cau'], v['ung'], state=v.get('tt'))}, {'role': 'assistant', 'content': json.dumps(compact(v['ra']), ensure_ascii=False)}]
        named_now = named_frame(q, q_raw)
        if named_now and not pronoun_span(q_raw or q) and not RE_ORDER.search(q_raw or q):
            focus_ = [code[i] for i in (st.get('focus') or []) if i in code][:3]
            tt_ = [f'Tiêu điểm: {", ".join(focus_)}'] if focus_ else []
    from app.nlu import wh_words as WH
    from app.nlu import frame_check as FC
    fctx = FC.Ctx(q, q_raw, st, {}, apply_rules)
    wh_ = WH.feature_lines(q_raw or q, [sp for sp, _, _ in fctx.named])
    ft_ = FC.feature_lines(fctx.feats)
    msgs.append({'role': 'user', 'content': _message([], q, line_cand, None, state=tt_, raw_question=q_raw) + ('\nTỪ HỎI: ' + ' | '.join(wh_) if wh_ else '')
                 + ('\nĐẶC TRƯNG: ' + ' | '.join(ft_) if ft_ else '') + (f'\nLƯU Ý: {music}' if music else '')})
    d = None
    STATS_JSON['goi'] += 1
    k_count = json.dumps([q, q_raw, music, tt_, list(uv), ct, seed, ROLE_FRAME()], ensure_ascii=False)
    d_count = CACHE_UNDERSTAND.get(k_count)
    recall = False
    for times in range(0 if d_count is not None else num_times):
        try:
            d = parse_json(call_model(msgs if times == 0 else msgs + [{'role': 'user', 'content': 'Chỉ trả về MỘT đối tượng JSON hợp lệ đúng dạng trên.'}], reason=reason if times == 0 else 'json_hong'))
        except Exception:
            d = None
        if isinstance(d, dict) and (d.get('sub_questions') or any((d.get(k) for k in ('ngoai_pham_vi', 'chao', 'phan_doi', 'mo_rong'))) or d.get('hanh_vi') in ('xa_giao', 'phan_doi', 'xac_nhan', 'ngoai_pham_vi', 'sua')):
            _log_json(q, times + 1, True)
            break
        STATS_JSON['hong_lan1' if times == 0 else 'hong_ca_hai'] += 1
        d = None
        recall = True
    if d_count is not None:
        d = json.loads(json.dumps(d_count))
    if d is None:
        _log_json(q, 2, False)
        return None
    CACHE_UNDERSTAND.put(k_count, json.loads(json.dumps(d)))
    for x in d.get('sub_questions') or []:
        if isinstance(x, dict):
            for k in ('subject', 'object'):
                if isinstance(x.get(k), list):
                    ids_ = [inverse.get(v.strip(), v.strip()) for v in x[k] if isinstance(v, str) and v.strip()]
                    KO.ghi_o(x, 'neo', list(dict.fromkeys([inverse.get(v, v) for v in (x.get('neo') or []) if isinstance(v, str)] + ids_)), 'giai_ma', 'giai_ma_llm')
                    x[k] = ids_[0] if len(ids_) == 1 else None
                if isinstance(x.get(k), str):
                    v_ = x[k].strip()
                    x[k] = None if v_.lower() in ('null', 'none', '') else inverse.get(v_, v_)
            if isinstance(x.get('relation'), str) and x['relation'].strip().lower() in ('null', 'none', ''):
                KO.ghi_o(x, 'relation', None, 'giai_ma', 'giai_ma_llm')
            if isinstance(x.get('mo_ho'), list):
                KO.ghi_o(x, 'mo_ho', [inverse.get(v, v) for v in x['mo_ho'] if isinstance(v, str)], 'giai_ma', 'giai_ma_llm')
            if isinstance(x.get('neo'), str):
                KO.ghi_o(x, 'neo', [x['neo']], 'giai_ma', 'giai_ma_llm')
            if isinstance(x.get('neo'), list):
                KO.ghi_o(x, 'neo', [inverse.get(v.strip(), v.strip()) for v in x['neo'] if isinstance(v, str) and v.strip()], 'giai_ma', 'giai_ma_llm')
            if isinstance(x.get('xac_dinh'), dict):
                x['xac_dinh'] = {k: (inverse.get(v.strip(), v.strip()) if isinstance(v, str) else v) for k, v in x['xac_dinh'].items() if v not in (None, '', 'null')}
    fctx.inverse = inverse
    role_issues, role_fixes = FC.normalize(d, fctx) if ROLE_FRAME() else ([], [])
    hv_ = d.get('hanh_vi') if d.get('hanh_vi') in ACT else 'hoi'
    out = {'mo_rong': bool(d.get('mo_rong'))}
    out['hanh_vi'] = hv_
    out['ngoai_pham_vi'] = hv_ == 'ngoai_pham_vi' or (bool(d.get('ngoai_pham_vi')) and hv_ not in ('xa_giao', 'phan_doi'))
    out['phan_doi'] = hv_ == 'phan_doi' or bool(d.get('phan_doi'))
    out['chao'] = not d.get('sub_questions') and (hv_ == 'xa_giao' or bool(d.get('chao'))) and not out['ngoai_pham_vi']
    out['_vai_loi'], out['_vai_sua'], out['_khoa_chon'] = role_issues, role_fixes, role_info
    out['_goi_lai'] = recall
    out['_json'] = d
    valid = set(uv) | {it['node_id'] for it in st.get('focus_stack') or []}
    out['_id_ngoai'] = [v for x in d.get('sub_questions') or [] if isinstance(x, dict) for v in (x.get('subject'), x.get('object')) if isinstance(v, str) and v and (v not in valid)]
    CAND_SENTENCE.set(tuple(dict.fromkeys(NR.named_ids(q_raw or q, only_clear=False) + NR.named_ids(q, only_clear=False))))
    with DLG.timed('chon_thuc_the'):
        out['sub'] = resolve_subquestions(q, d, st, lt, q_raw)
    _validate(out, fctx)
    out['ung_vien'] = [v.split(' | ')[1] + ' [' + v.split(' | ')[0] + ']' for v in uv.values()]
    return out


def _validate(out, fctx):
    from app.nlu import frame_check as FC
    fctx.conflicts = [c for c in fctx.conflicts if c.get('ma') == '2.9']
    F = FC.check(out['sub'], {k: out.get(k) for k in ('hanh_vi', 'chao', 'ngoai_pham_vi', 'phan_doi', 'mo_rong')} | {'hoi_tiep': (out.get('_json') or {}).get('hoi_tiep')}, fctx)
    out['sub'] = F['sub']
    for k in ('hanh_vi', 'chao', 'ngoai_pham_vi', 'phan_doi'):
        out[k] = F['act'].get(k, out.get(k))
    if any(x.get('ke_thua') for x in out['sub']):
        out['ngoai_pham_vi'] = out['chao'] = False
    out['_fctx'] = fctx
    out['_xung_dot'] = [{k: v for k, v in c.items() if k != 'sua'} for c in fctx.conflicts]
    return out
from app.nlu import wh_words as WH
import contextvars as _cv
CAND_SENTENCE = _cv.ContextVar('UV_CAU', default=())
CHOOSE_NAME = _cv.ContextVar('CHON_TEN', default=None)
_RE_ORDER_DAU = re.compile('(?i)(?<!\\w)(?:thứ\\s*(?:nhất|hai|ba|tư|năm|sáu|bảy|tám|chín|mười|\\d+)|cuối(?: cùng)?|đầu tiên|số\\s*\\d+)(?!\\w)')

class _AccentAware:
    def __init__(self, accented, plain):
        self.a, self.p, self.pattern = accented, plain, accented.pattern

    def _rx(self, t):
        return self.a if DLG.has_accents(t or '') else self.p

    def search(self, t, *a):
        return self._rx(t).search(t or '', *a)

    def finditer(self, t, *a):
        return self._rx(t).finditer(t or '', *a)

    def sub(self, r, t, *a):
        return self._rx(t).sub(r, t or '', *a)


RE_ORDER = _AccentAware(_RE_ORDER_DAU, re.compile('(?i)(?<!\\w)(?:thu\\s*(?:nhat|hai|ba|tu|nam|sau|bay|tam|chin|muoi|\\d+)|cuoi(?: cung)?|dau tien|so\\s*\\d+)(?!\\w)'))
# Đại từ một tiếng kiểu miền Nam (ảnh = anh ấy, cổ = cô ấy, …) và «họ» cũng là một tiếng của từ ghép thường gặp («ảnh hưởng», «hình ảnh»,
# «cổ điển», «vọng cổ», «họ tên», «họ hàng»): tiếng đứng trong từ ghép đó không phải đại từ. Một bảng chung cho cả lớp, không vá từng câu.
_COMPOUND = {'ảnh': (('hình', 'điện', 'nhiếp', 'chụp', 'tấm', 'bức', 'album', 'kỷ', 'phản', 'hậu', 'ánh'),
                     ('hưởng', 'chụp', 'cưới', 'bìa', 'thẻ', 'đại diện', 'nghệ thuật', 'hậu trường', 'minh hoạ', 'minh họa')),
             'cổ': (('vọng', 'tân', 'hoài', 'cổ', 'bảo', 'khảo', 'cầu', 'thượng', 'thái', 'cái'),
                    ('điển', 'động', 'vũ', 'xưa', 'trang', 'truyền', 'phần', 'kim', 'tích', 'đại', 'nhạc', 'tay', 'họng', 'phong')),
             # «họ» chỉ là từ ghép khi đi sau dòng / tên (dòng họ, tên họ); «cùng họ» chỉ mang nghĩa họ tộc khi theo sau là «với»
             # (cùng họ với ai) – «hát cùng họ», «bên họ» là đại từ (xem _bare_pronoun)
             'họ': (('dòng', 'tên'), ('tên', 'hàng', 'ngoại', 'nội', 'tộc', 'đạo')),
             'bả': ((), ('vai',)), 'ổng': ((), ())}


def _bare_pronoun(w):
    before, after = _COMPOUND.get(w, ((), ()))
    lb = ''.join(f'(?<!{b} )' for b in before) + ('(?!(?<=cùng )họ\\s+với(?!\\w))' if w == 'họ' else '')
    la = f'(?!\\s+(?:{"|".join(after)})(?!\\w))' if after else ''
    return f'{lb}{w}{la}'


RE_REFERENCE = re.compile('(?i)(?<!\\w)(?:(?:người|anh|chị|cô|chú|bác|ông|bà|em|bạn|cậu|dì|mợ|thím|dượng|chàng|nàng|nhóm|ban nhạc|bài|ca khúc|album) (?:ấy|đó|này|kia|ta)|hai người(?: (?:ấy|đó|này|kia))?|cả hai|bọn họ|'
                          + '|'.join(_bare_pronoun(w) for w in ('họ', 'ổng', 'bả', 'ảnh', 'cổ')) + '|nó|hắn|ẻm)(?!\\w)')
# nhạc Việt: giữ nguyên biểu thức cũ (bảng từ ghép _COMPOUND chỉ áp cho miền quốc tế)
RE_REFERENCE_VN = re.compile('(?i)(?<!\\w)(?:(?:người|anh|chị|cô|chú|bác|ông|bà|em|bạn|cậu|dì|mợ|thím|dượng|chàng|nàng|nhóm|ban nhạc|bài|ca khúc|album) (?:ấy|đó|này|kia|ta)|hai người(?: (?:ấy|đó|này|kia))?|cả hai|bọn họ|họ|ổng|bả|ảnh|cổ|nó|hắn|ẻm)(?!\\w)')
if not DOM.INTL:
    RE_REFERENCE = RE_REFERENCE_VN
RE_REFERENCE_KD = re.compile('(?i)(?<!\\w)(?:(?:nguoi|anh|chi|co|chu|bac|ong|ba|em|cau|di|nang|nhom|ban nhac|bai|ca khuc|album) (?:ay|do|nay|kia)|hai nguoi(?: (?:ay|do|nay|kia))?|ca hai|bon ho)(?!\\w)')
RE_PAIR_NP = re.compile(r'(?<!\w)(?:(?:cả )?hai|2|cặp(?: đôi)?|bộ đôi|đôi|vợ chồng)(?!\w)')
RE_PERSON_NP = re.compile(r'(?<!\w)(?:vợ chồng|anh em|chị em|người|ca sĩ|nghệ sĩ|nhạc sĩ|bạn|cặp đôi|bộ đôi)(?!\w)')
RE_PLURAL_NP = re.compile(r'(?i)(?<!\w)(?:(?:cả )?hai|cặp(?: đôi)?|bộ đôi)?\s*(?:vợ chồng|anh em|chị em)\s+(?:họ|này|đó|ấy|kia)(?!\w)|(?<!\w)(?:(?:cả )?hai|cặp|bộ đôi)\s+(?:vợ chồng|anh em|chị em)(?!\w)')
DT_FEMALE = {'chị', 'cô', 'bà', 'nàng', 'bả', 'cổ', 'dì', 'mợ', 'thím'}
DT_MALE = {'anh', 'ông', 'chú', 'chàng', 'ổng', 'ảnh', 'cậu', 'dượng', 'hắn'}
DT_ELDER = {'ông', 'bà'}
ELDER_BEFORE = 1960
RE_PRON_SET = re.compile('(?i)(?<!\\w)(?:bọn họ|họ|hai người(?: (?:ấy|đó|này|kia))?|cả hai)(?!\\w)')


def pronoun_span(sentence):
    t = sentence or ''
    m = RE_REFERENCE.search(t)
    if not m and not DLG.has_accents(t):
        m = RE_REFERENCE_KD.search(t)
    return m


def pronoun_features(sentence):
    m = pronoun_span(sentence)
    if not m:
        return None
    w = m.group(0).lower()
    if not DLG.has_accents(w):
        w = {'nguoi': 'người', 'anh': 'anh', 'chi': 'chị', 'co': 'cô', 'chu': 'chú', 'bac': 'bác', 'ong': 'ông', 'ba': 'bà', 'em': 'em', 'cau': 'cậu', 'di': 'dì', 'nang': 'nàng',
             'nhom': 'nhóm', 'ban': 'ban', 'bai': 'bài', 'ca': 'ca', 'album': 'album', 'hai': 'hai', 'bon': 'bọn'}.get(w.split()[0], w.split()[0]) + ' ' + ' '.join(w.split()[1:])
        if w.startswith(('hai ', 'ca hai', 'bọn')) or w.split()[0] in ('hai', 'bọn'):
            return {'tu': w, 'tap': True, 'gioi': None, 'gia': False, 'loai': {'NGUOI', 'NHOM_NHAC'}}
    opening = w.split()[0]
    both = re.search(r'(?i)(?<!\w)(?:anh|chị|cô)\s*(?:/|hay|hoặc)?\s*$', (sentence or '')[:m.start()])
    if RE_PRON_SET.fullmatch(w):
        if DOM.INTL:
            # số lượng / loại lấy từ cụm danh từ đi kèm: «hai vợ chồng họ», «cả hai người đó», «hai anh em» → hai NGƯỜI (không phải nhóm)
            around = (sentence or '')[max(0, m.start() - 24):m.end() + 14].lower()
            pair_ = RE_PAIR_NP.search(around) or re.match(r'(?:cả )?hai\b', w)
            person_ = RE_PERSON_NP.search(around) or w.startswith('hai người')
            if pair_ or person_:
                return {'tu': w, 'tap': True, 'gioi': None, 'gia': False, 'loai': {'NGUOI'} if person_ else {'NGUOI', 'NHOM_NHAC'}, 'n': 2 if pair_ else None}
        return {'tu': w, 'tap': True, 'gioi': None, 'gia': False, 'loai': {'NGUOI', 'NHOM_NHAC'}}
    typ = {'NHOM_NHAC'} if opening in ('nhóm', 'ban') else {'BAI_HAT', 'ALBUM'} if opening in ('bài', 'ca', 'album') else {'NGUOI', 'NHOM_NHAC'} if opening == 'người' else {'NGUOI', 'NHOM_NHAC', 'BAI_HAT', 'ALBUM'} if opening == 'nó' else {'NGUOI'}
    return {'tu': w, 'tap': False, 'gioi': None if both else 'nu' if opening in DT_FEMALE else 'nam' if opening in DT_MALE else None, 'gia': opening in DT_ELDER, 'loai': typ}


PRIOR = _cv.ContextVar('DAI_TU_TRUOC', default=())


def prior_names(full, sentence):
    m = pronoun_span(sentence)
    if not m:
        return [], []
    from app.nlu import name_recognizer as NR_
    core = (sentence or '').rstrip(' ?')
    at = (full or '').find(core) if core else -1
    prefix = (full[:at + m.start()] if at >= 0 else sentence[:m.start()])
    same = sentence[:m.start()]
    obj_role = bool(re.search('(?i)(?<!\\w)(?:của|với|cho|cùng|và|bởi|hay|hoặc)\\s*$', same))
    ids = NR_.named_ids(prefix)
    own = NR_.named_ids(same) if obj_role else []
    return [i for i in ids if i not in own], own


def salient_candidates(sub, st, except_=()):
    from app.core import focus_stack as FST
    out = {}

    def more(i, score, role):
        if i and i in D['node'] and i not in except_ and (i not in out or out[i] < (score, role)):
            out[i] = (score, role)
    for k, i in enumerate(PRIOR.get() or ()):
        more(i, 2.1 + 0.001 * k, 2)
    for k, x in enumerate(sub):
        more(x.get('subject'), 2.0 + 0.01 * k, 2)
        more(x.get('object'), 1.9 + 0.01 * k, 1)
        for i in x.get('thanh_vien') or []:
            more(i, 1.9 + 0.01 * k, 1)
    turn = st.get('luot_so') or 0
    main_prev = FST.main_subject(st.get('focus_stack') or [], turn - 1)
    single = [it['node_id'] for it in st.get('focus_stack') or [] if it.get('vai') == 'dap_an' and it.get('luot_tao') == turn - 1]
    if len(single) == 1:
        main_prev = single[0]
    if len({it['node_id'] for it in st.get('focus_stack') or [] if it['nguon'] == 'neo_cau_hoi' and it.get('luot_dung_cuoi') == turn - 1}) >= 3 and len(single) != 1:
        main_prev = None
    bonus = FST.cfg()['focus']['thuong_trung_tam']
    for i, it in FST.best_per_node(st.get('focus_stack') or []).items():
        more(i, it['do_noi_bat'] + (bonus if i == main_prev else 0), 2 if it.get('vai') == 'chu_the' else 1)
    return out


def _birth_year(i):
    from app.retrieval import profile as PROF
    tt = (D.get('TT') or {}).get(i) or {}
    return PROF.year_of(tt.get('ngay_sinh'))


def pronoun_key(f):
    return f"{f.get('gioi') or '-'}|{int(bool(f.get('tap')))}|{','.join(sorted(f.get('loai') or []))}"


def pronoun_filter(f, i, role_types=None):
    n = D['node'].get(i) or {}
    if n.get('type') not in f['loai'] or (role_types and n.get('type') not in role_types):
        return False
    if n.get('type') == 'NGUOI':
        g = DLG.NCTX.GENDER.get(i)
        if f.get('gioi') and g and g != f['gioi']:
            return False
        ns = _birth_year(i) if f.get('gia') else None
        if ns and int(ns) >= ELDER_BEFORE:
            return False
    return True


def plural_set(st, except_=(), loai=None, n=None):
    from app.core import focus_stack as FST
    stack = st.get('focus_stack') or []
    turn = st.get('luot_so') or 0
    if DOM.INTL and loai:
        # tập theo LOẠI và SỐ LƯỢNG của cụm đại từ: neo câu hỏi lượt gần nhất, thêm đáp án ĐƠN của lượt đó (đáp án «chồng = Jay-Z» cũng là
        # người đang được nói tới; mục của một danh sách dài thì không), rồi neo của lượt trước nữa; không có số thì như cũ (danh sách vừa hiện)
        typ_ = lambda i: (D['node'].get(i) or {}).get('type')
        anc = lambda t: [i for i in dict.fromkeys(it['node_id'] for it in stack if it['nguon'] == 'neo_cau_hoi' and it['luot_dung_cuoi'] == t) if i not in except_ and typ_(i) in loai]
        t1 = turn - 1
        a1 = anc(t1)
        ans_all = list(dict.fromkeys(it['node_id'] for it in stack if it['nguon'] == 'cau_tra_loi' and it.get('luot_tao') == t1))
        small = [i for i in ans_all if i not in except_ and typ_(i) in loai and i not in a1] if len(ans_all) <= 2 else []
        if n:
            for cand in (a1, a1 + small, a1 + small + [i for i in anc(t1 - 1) if i not in a1 + small], a1 + small + [i for t in (t1 - 1, t1 - 2) for i in anc(t) if i not in a1 + small]):
                cand = list(dict.fromkeys(cand))
                if len(cand) >= n:
                    return cand[:n]
        else:
            for t in range(turn - 1, turn - 4, -1):
                a_ = anc(t)
                if len(a_) >= 2:
                    return a_[:6]
                lst = [i for i in FST.last_list([it for it in stack if it.get('ds_id') == t]) if i not in except_ and typ_(i) in loai]
                if len(lst) >= 2:
                    return lst[:6]
    for t in range(turn - 1, turn - 4, -1):
        anchors = list(dict.fromkeys(it['node_id'] for it in stack if it['nguon'] == 'neo_cau_hoi' and it['luot_dung_cuoi'] == t and it['node_id'] not in except_))
        if len(anchors) >= 2:
            return anchors[:6]
        lst = [i for i in FST.last_list([it for it in stack if it.get('ds_id') == t]) if i not in except_]
        if len(lst) >= 2:
            return lst[:6]
    recent = []
    for t in range(turn - 1, turn - 4, -1):
        for it in stack:
            if it['nguon'] == 'neo_cau_hoi' and it['luot_dung_cuoi'] == t and it['node_id'] not in except_ and it['node_id'] not in recent:
                recent.append(it['node_id'])
    kinds = {}
    for i in recent:
        kinds.setdefault((D['node'].get(i) or {}).get('type'), []).append(i)
    for i in recent:
        same = kinds.get((D['node'].get(i) or {}).get('type')) or []
        if len(same) >= 2:
            return same[:2]
    return []


def resolve_pronoun(sentence, sub, st, except_=(), role_types=None):
    from app.core import focus_stack as FST
    from app.nlu import rule_trace as RT
    f = pronoun_features(sentence)
    if not f:
        return None
    same_pron = [x['subject'] for x in sub if x.get('subject') and x.get('tham_chieu') and x['subject'] not in except_
                 and (pronoun_features(x.get('cau') or '') or {}).get('tu') == f['tu']]
    if same_pron and not f['tap']:
        return {'chon': same_pron[-1], 'tu': f['tu']}
    if f['tap']:
        here_ = list(dict.fromkeys(i for i in list(PRIOR.get() or ()) + [i for x in sub for i in [x.get('subject'), x.get('object')] + list(x.get('thanh_vien') or [])] if i and i in D['node'] and i not in except_))
        grp_ = [i for i in here_ if D['node'][i].get('type') == 'NHOM_NHAC']
        two_ = re.search('(?i)(?<!\\w)(?:hai|2|cả hai)\\s+(?:người|bạn|ca sĩ|nghệ sĩ)|cả hai', sentence or '') or (DOM.INTL and f.get('n') == 2)
        ppl_ = [i for i in here_ if D['node'][i].get('type') == 'NGUOI']
        if DOM.INTL and f.get('loai') == {'NGUOI'}:
            grp_ = []
        if len(ppl_) >= 2 and (two_ or not grp_):
            RT.hit('B.so_nhieu', note='cung_tin_nhan')
            return {'tap': ppl_[:2] if two_ else ppl_[:6], 'tu': f['tu']}
        if grp_ and not two_:
            RT.hit('B.so_nhieu', note='nhom')
            return {'chon': grp_[-1], 'tu': f['tu']}
        s_ = plural_set(st, except_, f.get('loai') if DOM.INTL and (f.get('n') or f.get('loai') == {'NGUOI'}) else None, f.get('n'))
        if DOM.INTL and len(s_) < 2 and f.get('loai') == {'NGUOI'}:
            s_ = [i for i in plural_set(st, except_) if (D['node'].get(i) or {}).get('type') == 'NGUOI'][:f.get('n') or 6]
        if len(s_) < 2 and not two_:
            from app.core import focus_stack as FST_
            g_ = [it for it in FST_.best_per_node(st.get('focus_stack') or []).values() if (D['node'].get(it['node_id']) or {}).get('type') == 'NHOM_NHAC' and it['node_id'] not in except_]
            if g_:
                RT.hit('B.so_nhieu', note='nhom_ngan')
                return {'chon': max(g_, key=lambda it: it['do_noi_bat'])['node_id'], 'tu': f['tu']}
        RT.hit('B.so_nhieu')
        return {'tap': s_, 'tu': f['tu']} if len(s_) >= 2 else {'khong': True, 'tu': f['tu']}
    cands = salient_candidates(sub, st, except_)
    ok = {i: v for i, v in cands.items() if pronoun_filter(f, i, role_types)}
    RT.hit('B.loc_cung', note=f'{len(cands)}->{len(ok)}')
    if DOM.INTL and not ok and f.get('gia'):
        # «ông / bà ấy» chỉ gợi tuổi (lớp xưng hô), không phải ràng buộc cứng như giới: nghệ sĩ quốc tế thường được gọi «ông» dù sinh
        # sau mốc ELDER_BEFORE. Không ai hợp đủ thì nới riêng ràng buộc tuổi (giữ giới, loại) trước khi rơi về người gần nhất lệch giới.
        f = {**f, 'gia': False}
        ok = {i: v for i, v in cands.items() if pronoun_filter(f, i, role_types)}
        RT.hit('B.loc_cung', note=f'noi_tuoi:{len(ok)}')
    here = sorted(((v[0], i) for i, v in cands.items() if v[0] >= 1.9 and (D['node'].get(i) or {}).get('type') in f['loai']), reverse=True)
    fit_ = [i for _, i in here if pronoun_filter(f, i)]
    if here and not any(i in ok for _, i in here) and len(fit_) == 1:
        RT.hit('C.3', note='dao_chieu:' + fit_[0])
        return {'chon': fit_[0], 'tu': f['tu'], 'dao_chieu': True}
    if here and not any(i in ok for _, i in here):
        RT.hit('C.3', note=here[0][1])
        return {'xac_nhan': here[0][1], 'tu': f['tu']}
    if not ok:
        near = nearest_violating(f, cands)
        if isinstance(near, list):
            RT.hit('B.mo_ho', note='vi_pham_gan')
            return {'hoi': near, 'tu': f['tu']}
        if near:
            RT.hit('C.2', note=near)
            return {'xac_nhan': near, 'tu': f['tu']}
        return {'khong': True, 'tu': f['tu']}
    turn = st.get('luot_so') or 0
    # Ứng viên hợp giới chỉ là mục hiện kèm (danh sách phụ của lượt trước, không phải đáp án lượt đó chờ) trong khi chủ thể được hỏi
    # của lượt trước cùng loại nhưng lệch giới → người dùng gọi sai giới chủ thể: xác nhận chủ thể (đính chính), không hỏi lại theo mục phụ.
    anchors_ = {it['node_id'] for it in st.get('focus_stack') or [] if it['nguon'] == 'neo_cau_hoi' and it.get('luot_dung_cuoi') == turn - 1}
    if ok and not (anchors_ & set(ok)) and not (set(st.get('loai_dap_an_truoc') or ()) & set(f['loai'])):
        near = nearest_violating(f, {i: v for i, v in cands.items() if i in anchors_})
        if near and not isinstance(near, list):
            RT.hit('C.2', note='chu_the_lech_gioi:' + near)
            return {'xac_nhan': near, 'tu': f['tu']}
    key = pronoun_key(f)
    chain = (st.get('chuoi_tham_chieu') or {}).get(key)
    if chain and chain.get('id') in ok:
        newer = [i for i in ok if i != chain['id'] and any(it['node_id'] == i and it['nguon'] == 'neo_cau_hoi' and it['luot_tao'] > chain.get('luot', 0)
                                                           for it in st.get('focus_stack') or [])]
        # someone fitting the pronoun was named earlier in THIS message (sub-questions / PRIOR, not yet in the focus stack):
        # "Sơn Tùng sáng tác bài nào? Anh ấy …" → Sơn Tùng, not the person the chain carried from the previous turn
        in_msg = set(PRIOR.get() or ()) | {i for x in sub for i in [x.get('subject'), x.get('object')] + list(x.get('thanh_vien') or []) if i}
        newer += [i for i in ok if i != chain['id'] and i in in_msg]
        if not newer:
            RT.hit('B.chuoi', note=chain['id'])
            return _chosen(st, key, chain['id'], f, ok, turn)
    ranked = sorted(ok.items(), key=lambda kv: -kv[1][0])
    gap = FST.cfg()['dai_tu']['nguong_mo_ho']
    close = [i for i, v in ranked if ranked[0][1][0] - v[0] < gap]
    if DOM.INTL and len(close) >= 2 and f.get('gioi'):
        # giới chưa rõ là khớp MỀM: đúng một ứng viên sát điểm có giới đã biết khớp đại từ, các ứng viên sát điểm còn lại đều chưa rõ giới
        # → chọn ứng viên đã xác nhận (không hỏi lại «Stevie Nicks hay Danny Kirwan» chỉ vì thiếu nhãn giới của người kia)
        known_ = [i for i in close if DLG.NCTX.GENDER.get(i) == f['gioi']]
        if len(known_) == 1 and all(i in known_ or not DLG.NCTX.GENDER.get(i) for i in close):
            RT.hit('B.mo_ho', note='gioi_xac_nhan:' + known_[0])
            return _chosen(st, key, known_[0], f, ok, turn)
    if DOM.INTL and len(close) >= 2:
        # Hoà điểm giữa một chủ thể người dùng đã hỏi tới (neo câu hỏi, vai chủ thể, còn trong cửa sổ hội thoại) và các mục chỉ được
        # HIỆN trong danh sách trả lời (chưa ai hỏi tới): đại từ trỏ về chủ đề hội thoại, mục danh sách chưa thành tiền ngữ.
        stack_ = st.get('focus_stack') or []
        anchor_ = [i for i in close if any(it['node_id'] == i and it['nguon'] == 'neo_cau_hoi' and it.get('vai') == 'chu_the' for it in stack_)]
        if len(anchor_) == 1 and not any(it['node_id'] in close and it['node_id'] != anchor_[0] and it['nguon'] == 'neo_cau_hoi' for it in stack_):
            RT.hit('B.mo_ho', note='chu_de:' + anchor_[0])
            return _chosen(st, key, anchor_[0], f, ok, turn)
    if len(close) >= 2:
        RT.hit('B.mo_ho')
        return {'hoi': close[:6], 'tu': f['tu']}
    return _chosen(st, key, ranked[0][0], f, ok, turn)


def nearest_violating(f, cands):
    from app.core import focus_stack as FST
    same_kind = sorted(((v[0], i) for i, v in cands.items() if (D['node'].get(i) or {}).get('type') in f['loai']), reverse=True)
    if not same_kind:
        return None
    gap = FST.cfg()['dai_tu']['nguong_mo_ho']
    close = [i for sc, i in same_kind if same_kind[0][0] - sc < gap]
    if len(close) >= 2:
        return close[:6]
    return same_kind[0][1]


def _chosen(st, key, i, f, ok, turn):
    st.setdefault('chuoi_tham_chieu', {})[key] = {'id': i, 'luot': turn}
    st['giai_gan_nhat'] = {'tu': f['tu'], 'id': i, 'luot': turn, 'khoa': key, 'ung_vien': [j for j, _ in sorted(ok.items(), key=lambda kv: -kv[1][0]) if j != i][:4]}
    return {'chon': i, 'tu': f['tu']}


RE_ASK_PERSON = re.compile('(?i)(?<!\\w)(?:ai|những ai|người nào|(?:nhạc sĩ|ca sĩ|nghệ sĩ|rapper|nhóm nhạc|nhóm)\\s+nào)(?!\\w)')
RE_ASK_PERSON_KD = re.compile(DLG.strip_accents(RE_ASK_PERSON.pattern))
TYPE_SET = ('list', 'count', 'other', 'yes_no')
RE_SET_CUE = re.compile(r'(?i)(?<!\w)(?:cùng|chung|với nhau|lẫn nhau|nhau|cả|đều)(?!\w)')

def named_frame(q, q_raw):
    out, done = [], set()
    for t in [q_raw, q] if q_raw and q_raw != q else [q]:
        pr = [(m_.start(), m_.end()) for m_ in RE_REFERENCE.finditer(t)] + ([(m_.start(), m_.end()) for m_ in RE_REFERENCE_KD.finditer(t)] if not DLG.has_accents(t) else [])
        for m in NR.recognize(t):
            k = DLG.strip_accents(DLG.canon(m['span']))
            k0 = t.lower().find(m['span'].lower())
            if k0 >= 0 and any(a <= k0 and k0 + len(m['span']) <= b for a, b in pr):
                continue
            if k in done:
                continue
            done.add(k)
            out.append((m['span'], m['id'], [i for i, sc in m['ids'] if sc >= m['ids'][0][1] - 0.15][:6]))
    return out

def _in_clause(span, sentence, q):
    if DLG.canon(sentence) == DLG.canon(q):
        return True
    return DLG.strip_accents(DLG.canon(span)) in DLG.strip_accents(DLG.canon(sentence))



def _anchor_types(rel):
    hl = D.get('hop_le') or {}
    return set().union(*[hl.get((t, d), set()) for t, d in DLG.MEANING[rel][1]]) if DLG.MEANING.get(rel) and DLG.MEANING[rel][1] else set()


def relation_for_anchor_type(rel, anchor_type):
    ok = _anchor_types(rel)
    if not anchor_type or not ok or anchor_type in ok:
        return rel
    edges = {t for t, _ in DLG.MEANING[rel][1]}
    alt = sorted((k for k, v in DLG.MEANING.items() if k != rel and edges & {t for t, _ in v[1]} and anchor_type in _anchor_types(k)),
                 key=lambda k: -len(edges & {t for t, _ in DLG.MEANING[k][1]}) + 0.01 * len(DLG.MEANING[k][1]))
    return alt[0] if alt else rel


SUBTYPE_WORD = [('NHAC_SI', r'nhạc sĩ|người (?:viết|sáng tác)|tác giả'), ('CA_SI', r'ca sĩ|giọng ca|người hát'), ('RAPPER', r'rapper'),
                ('NHA_SAN_XUAT', r'nhà sản xuất|producer')] + ([('DJ', r'(?<!\w)(?:dj|disc jockey)(?!\w)')] if DOM.INTL else [])


def asked_subtypes(sentence):
    m = re.search(r'(?i)((?:những|các)?\s*[\wÀ-ỹ ]{2,25}?)\s+nào', sentence or '')
    head = (m.group(1) if m else '') + ' ' + ' '.join(re.findall(r'(?i)(?:những|các)\s+([\wÀ-ỹ ]{2,20})', sentence or ''))
    if DOM.INTL:   # «Ai là DJ chịu ảnh hưởng từ …»: danh từ nghề đứng sau «ai là» cũng là loại đáp án
        head += ' ' + ' '.join(re.findall(r'(?i)(?<!\w)ai\s+là\s+([\wÀ-ỹ ]{2,20})', sentence or ''))
    return [c for c, p in SUBTYPE_WORD if re.search('(?i)' + p, head)]


def catalog_frame(rel, unknown, anchor, x, type_expected, sentence):
    from app.nlu import relation_catalog as CAT
    base = CAT.base_key(rel) if rel else None
    if not base or not anchor or anchor not in D['node']:
        return None
    a_type = D['node'][anchor].get('type')
    obj = x.get('object')
    ans = ({D['node'][obj]['type']} if obj in D['node'] else set(CAT.ANSWER_TYPE.get(WH.normalize_answer_type(x.get('loai_dap_an')) or '', set())))
    if not CAT.fits(base, a_type, ans or None):
        fixed = CAT.repair(base, a_type, ans or None)
        if not fixed:
            return None
        base = fixed
    side = CAT.unknown_side(base, a_type, unknown, rel if CAT.base_key(rel) == base else None,
                            D['node'][anchor].get('subtypes') or (), asked_subtypes(sentence))
    out_rel = CAT.directed_key(base, side)
    if out_rel == base and base not in DLG.MEANING:
        out_rel = next((k for k, v in CAT.MEANING_KEY.items() if v[0] == base and k in DLG.MEANING), rel)
    elif CAT.base_key(rel) == base and out_rel == base and (base, side) not in CAT.DIRECTED_KEY:
        out_rel = rel
    return {'rel': out_rel, 'an_so': side, 'catalog': base}


def _work_linked(w, artist):
    return bool(D['q']('MATCH (w:Entity {node_id: $w})-[]-(a:Entity {node_id: $a}) RETURN 1 LIMIT 1', w=w, a=artist))


def apply_determiner(x):
    from app.nlu import relation_catalog as CAT
    s_, o_ = x.get('subject'), x.get('object')
    ts, to = D['node'].get(s_, {}).get('type'), D['node'].get(o_, {}).get('type')
    attr = x.get('relation') in DLG.TT_YN or x.get('relation') in FIELD_PROFILE
    if not attr and (x.get('loai_dap_an') or '') in ('NAM',) and x['type'] in ('value', 'other') and (ts in CAT.WORK or to in CAT.WORK):
        KO.ghi_o(x, 'relation', 'phat_hanh', 'bang_hu_tu', 'xac_dinh')
        KO.ghi_o(x, 'type', 'value', 'bang_hu_tu', 'xac_dinh')
        attr = True
    if attr and o_:
        if ts in CAT.WORK and to in CAT.PERSON:
            x.setdefault('xac_dinh', {})['nghe_si'] = o_
            KO.ghi_o(x, 'object', None, 'bang_hu_tu', 'xac_dinh')
        elif ts in CAT.PERSON and to in CAT.WORK:
            x.setdefault('xac_dinh', {})['nghe_si'] = s_
            KO.ghi_o(x, 'subject', o_, 'bang_hu_tu', 'xac_dinh')
            KO.ghi_o(x, 'object', None, 'bang_hu_tu', 'xac_dinh')
    artist = (x.get('xac_dinh') or {}).get('nghe_si')
    s_ = x.get('subject')
    if artist in D['node'] and s_ in D['node'] and D['node'][s_].get('type') in CAT.WORK and not _work_linked(s_, artist):
        key = DLG.canon(DLG.orig(D['node'][s_]['name']))
        same = [i for i, n in D['node'].items() if n.get('type') in CAT.WORK and DLG.canon(DLG.orig(n.get('name') or '')) == key and i != s_]
        hit = [i for i in same if _work_linked(i, artist)]
        if len(hit) == 1:
            KO.ghi_o(x, 'subject', hit[0], 'bang_hu_tu', 'xac_dinh')
    if x.get('object') == x.get('subject'):
        KO.ghi_o(x, 'object', None, 'bang_hu_tu', 'xac_dinh')


def _clause_naming(ids, sentence, named):
    parts = [p for p in re.split(r'(?<=[?!])\s*|\?\s*\.\s*', sentence or '') if p.strip()]
    if len(parts) <= 1:
        return sentence or ''
    spans = [sp.lower() for sp, clear, ids_ in named if clear in ids or set(ids_ or []) & set(ids)]
    return ' '.join(p for p in parts if sum(1 for sp in set(spans) if sp in p.lower()) >= 2)


def merge_split_anchors(sub, q):
    if _RE_COMPARE().search(q or ''):
        return sub
    one = [x for x in sub if x.get('subject') and not x.get('object') and not x.get('thanh_vien') and x['type'] in ('list', 'count') and x.get('relation')]
    groups = {}
    for x in one:
        groups.setdefault((x['relation'], x['type'], DLG.canon(x.get('cau') or q)), []).append(x)
    for (rel, t, c), xs in groups.items():
        ids = list(dict.fromkeys(x['subject'] for x in xs))
        if len(ids) < 2 or not all(D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC') for i in ids):
            continue
        keep = dict(xs[0], subject=None, object=None, thanh_vien=ids[:6], tap_phep=WH.set_mode(xs[0].get('cau') or q),
                    thuc_the_neu=[{'id': i, 'vai': 'thanh_vien_tap'} for i in ids[:6]])
        sub = [keep if y is xs[0] else y for y in sub if y is xs[0] or y not in xs]
    return sub




def resolve_subquestions(q, d, st, lt, q_raw=None):
    from app.nlu import role_frame as RF
    region = set(vocabulary())
    ds = [x for x in d.get('sub_questions') or [] if isinstance(x, dict)][:5]
    ctx = ' '.join([q, lt.get('q') or '', (lt.get('a') or '')[:ANSWER_MAX]])
    sub = []
    passage = [d_.strip() + ' ?' for d_ in re.split('\\?+', q) if len(d_.split()) >= 2]
    named = named_frame(q, q_raw)
    all_cand = {i for _, _, ids in named for i in ids}
    for k_, x in enumerate(ds):
        t = x.get('type') if x.get('type') in TYPE else 'other'
        rel = x.get('relation') if x.get('relation') in region and t != 'quan_he' else None
        if DOM.INTL and t == 'yes_no' and x.get('relation') == 'hop_tac' and (x.get('_o') or {}).get('relation', {}).get('ma_luat') == 'N.8':
            rel = 'hop_tac'   # vế «X có hát cùng / hợp tác với Y không» (frame_check N.8): khoá nội bộ hop_tac là câu có / không X–Y
        sentence = (x.get('cau') or '').strip() or (passage[k_] if len(passage) == len(ds) else q)
        if DOM.INTL and len(ds) > 1 and DLG.canon(sentence) == DLG.canon(q):
            # LLM chép cả tin nhắn làm «cau» cho mọi ý (câu nhiều vế nối bằng dấu phẩy / «và», không có «?»): ý xếp hạng («ai ở lâu
            # nhất») lấy đúng vế có từ «nhất» (tách theo từ hỏi), để ý đó không bị coi là trùng ý liệt kê cùng câu
            wc_ = wh_clauses(q_raw or q)
            most_ = [c_ for c_ in wc_ if RE_MOST_WORD.search(c_)]
            if len(wc_) > 1 and len(most_) == 1 and (x.get('phep') == 'xep_hang' or (isinstance(x.get('constraints'), dict) and x['constraints'].get('xep_hang'))):
                sentence = most_[0].rstrip(' ?') + ' ?'
        rel_orig = None
        if t == 'other' and not x.get('object') and (rel is None or rel == 'gioi_thieu') and ('gioi_thieu' in (x.get('type'), x.get('phep'), x.get('relation')) or WH.normalize_answer_type(x.get('loai_dap_an')) == 'GIOI_THIEU'):
            t = 'intro'
        if t == 'intro':
            rel = 'gioi_thieu'
        elif x.get('relation') == 'gioi_thieu' and t in ('other', 'value', 'list'):
            t, rel = 'intro', 'gioi_thieu'
        own_sentence = len(ds) == 1 or DLG.canon(sentence) != DLG.canon(q)
        check_sentence = sentence if own_sentence else ''
        for sp_, _, _ in named:
            check_sentence = re.sub('(?i)' + re.escape(sp_), ' ', check_sentence)
        check_sentence = RE_REFERENCE.sub(' ', check_sentence)
        if t == 'yes_no' and RE_WH_WORD.search(check_sentence):
            t = 'list' if wh_target_type(check_sentence) else 'value'
        pt = {'intent': 'query', 'y_nghia': None if rel == 'gioi_thieu' else rel, 'dang': TYPE_FORM[t], 'yn_ung_vien': []}
        ambig = []
        type_expected = expected_types(x, t, rel, sentence)
        ambig_code = []
        named_c = []
        all_sentence = len(ds) > 1 and DLG.canon(sentence) == DLG.canon(q)
        clear_head = [typed_choice(sp_, q, q_raw, type_expected)[0] for sp_, _, _ in named if _in_clause(sp_, sentence, q) or len(ds) == 1]
        for span, clear, ids in named:
            if not _in_clause(span, sentence, q) and len(ds) > 1:
                continue
            clear_t, ambig_t = typed_choice(span, q, q_raw, type_expected, [i for i in clear_head if i and i not in ids])
            if clear_t is None and ambig_t and rel in DLG.MEANING:
                nar_ = [i for i in ambig_t if D['node'].get(i, {}).get('type') in _anchor_types(rel)]
                if len(nar_) == 1:
                    from app.nlu import rule_trace as RT
                    RT.hit('3.3', 'subject', k_)
                    clear_t, ambig_t = nar_[0], []
                elif nar_:
                    ambig_t = nar_
            if clear_t is None and ambig_t:
                ambig_code = ambig_code or ambig_t
            pick = next((v for v in (x.get('subject'), x.get('object')) if v in ids and (clear_t is None and not ambig_t or v == clear_t)), None) or (None if all_sentence else clear_t)
            if pick and pick not in named_c:
                named_c.append(pick)
        reference = bool(RE_ORDER.search(sentence) or pronoun_span(sentence) or (x.get('tham_chieu_luot') not in (None, '', 0) and not named_c))
        s_mh, o_mh = x.get('subject'), x.get('object')
        f_dt = pronoun_features(sentence) if not RE_ORDER.search(sentence) else None
        if f_dt and not f_dt['tap'] and not named_c:
            o_mh = None
        clear_span = {sp_: typed_choice(sp_, q, q_raw, type_expected, [i for i in clear_head if i and i not in ids_])[0] for sp_, _, ids_ in named}
        swap = lambda v: next((r_ for sp_, _, ids_ in named for r_ in [clear_span.get(sp_)] if v in ids_ and r_ and r_ != v), v)
        s_mh, o_mh = (swap(s_mh) if s_mh else s_mh), (swap(o_mh) if o_mh else o_mh)
        if s_mh and (s_mh not in all_cand or (ambig_code and s_mh not in named_c)) and (named_c or ambig_code) and not reference:
            s_mh = None
        own = len(ds) > 1 and DLG.canon(sentence) != DLG.canon(q)
        if own and s_mh and s_mh in all_cand and s_mh not in named_c:
            s_mh = referent(sub, st, sentence, named_c) if reference else None
        if own and o_mh and o_mh in all_cand and o_mh not in named_c:
            o_mh = None
        if o_mh and o_mh not in all_cand and named_c:
            o_mh = None
        unknown = x.get('an_so') if x.get('an_so') in ('nguon', 'dich') else None
        cat_ = catalog_frame(rel, unknown, s_mh or next(iter(x.get('neo') or []), None) or (named_c[0] if len(named_c) == 1 else None), x, type_expected, sentence)
        if cat_:
            rel, unknown = cat_['rel'], cat_['an_so']
        person_c = [i for i in named_c if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
        compare = t == 'compare' or bool(_RE_COMPARE().search(sentence))
        member = []
        anchors_llm = [i for i in (x.get('neo') or []) if i in named_c and D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
        # a yes/no pair from the LLM is only a pair when exactly two people are named; with 3+ people it drops the others
        explicit_pair = t == 'yes_no' and x.get('subject') and x.get('object') and len(person_c) == 2
        clause_ = _clause_naming(person_c, sentence, named)
        set_cue = RE_ASK_PERSON.search(clause_) or (len(person_c) >= 3 and RE_SET_CUE.search(clause_))
        if len(person_c) >= 2 and not explicit_pair and (compare or (t in TYPE_SET and set_cue) or (t == 'quan_he' and len(person_c) >= 3) or (t == 'value' and len(person_c) >= 3 and set_cue)):
            member = person_c[:6]
        elif len(anchors_llm) >= 2 and t in ('list', 'count', 'value') and not x.get('object') and not compare:
            member = anchors_llm[:6]
        if x.get('phep') in ('so_sanh_tap', 'so_sanh_gia_tri'):
            two_ = list(dict.fromkeys([i for i in (x.get('neo') or []) if i in named_c] + [i for i in (x.get('subject'), x.get('object')) if i in named_c] + person_c))
            if len(two_) >= 2:
                member = two_[:4]
        from_list = None
        if not named_c and (not s_mh or RE_ORDER.search(sentence)):
            if RE_ORDER.search(sentence):
                from app.nlu import rule_trace as RT
                RT.hit('3.2', 'subject', k_)
                from_list = by_index(st, _ordinal(sentence) or x.get('chi_so_danh_sach'), x.get('tham_chieu_luot'), order_kind(sentence))
            elif reference and not sub and not pronoun_span(sentence):
                from_list = turn_subject(st, x.get('tham_chieu_luot') or 1)
        if not from_list and not s_mh and not ambig and t != 'count' and len(named_c) == 1 and not member:
            from_list = named_c[0]
        if member and not compare:
            kq_s = None
        else:
            resolved = s_mh and s_mh in set(clear_span.values())
            if ambig_code and not from_list and (not s_mh or s_mh in ambig_code or s_mh not in all_cand):
                s_mh, resolved = None, False
            kq_s = ('chon', from_list) if from_list else ('chon', s_mh) if resolved else resolve_id(s_mh or (ambig[0] if ambig else None), sentence, q, pt, st, ctx,
                                                                                                   types=_anchor_types(rel) if rel in DLG.MEANING else None)
        ambiguous = kq_s[1] if kq_s and kq_s[0] == 'hoi_lai' else []
        if not ambiguous and ambig_code and not (kq_s and kq_s[0] == 'chon' and kq_s[1]) and not from_list:
            ambiguous = ambig_code
        s_id = kq_s[1] if kq_s and kq_s[0] == 'chon' else sub[-1]['subject'] if sub and (not ambiguous) and (not s_mh) and (not member) and (t != 'count') else None
        missing_ref, dt_ask, ghi_dt = False, [], None
        prior_, own_ = prior_names(q_raw or q, sentence)
        tok_ = PRIOR.set(tuple(prior_))
        try:
            kq_dt = resolve_pronoun(sentence, sub, st, tuple(i for i in named_c if i not in prior_ or i in own_), _anchor_types(rel) if rel in DLG.MEANING else None) if not member and not RE_ORDER.search(sentence) else None
        finally:
            PRIOR.reset(tok_)
        defer_, f_defer = None, None
        if DOM.INTL and not named_c and not member and sub and not RE_ORDER.search(sentence):
            # Đại từ / cụm «người … đó» trỏ tới ĐÁP ÁN của một ý trước trong cùng tin nhắn («chồng cô ấy là ai, anh ta lập hãng nào»;
            # «ai lớn tuổi hơn, và người lớn tuổi hơn đó …»): đáp án chưa có lúc hiểu câu → để trống chủ thể, ghi ràng buộc (giới, loại,
            # ý nào), vòng thực thi điền sau khi ý trước có kết quả. Chỉ khi không có ứng viên hợp đại từ đã nêu trong tin nhắn này.
            f_p = pronoun_features(sentence)
            in_msg_ = set(prior_) | {i for y in sub for i in (y.get('subject'), y.get('object')) if i}
            if f_p and not f_p['tap'] and kq_dt is not None and not kq_dt.get('tap') and (
                    kq_dt.get('xac_nhan') or kq_dt.get('khong') or kq_dt.get('hoi') or (kq_dt.get('chon') and kq_dt['chon'] not in in_msg_)):
                f_defer = f_p
            elif kq_dt is None and RE_DESC_REF.search(sentence):
                f_defer = {'tu': RE_DESC_REF.search(sentence).group(0).lower(), 'tap': False, 'gioi': None, 'gia': False, 'loai': {'NGUOI', 'NHOM_NHAC'}}
            if f_defer:
                defer_ = next((j_ for j_ in range(len(sub) - 1, -1, -1) if asks_entity(sub[j_], f_defer)), None)
            if defer_ is not None:
                from app.nlu import rule_trace as RT
                RT.hit('B.y_truoc', 'subject', k_, note=f'{f_defer["tu"]}->y{defer_}')
                kq_dt, s_id, ambiguous, s_mh = None, None, [], None
        dt_confirm = kq_dt.get('xac_nhan') if kq_dt else None
        keep_obj_ = None
        if dt_confirm and s_id and s_id != dt_confirm and s_id in named_c:
            pm_ = pronoun_span(sentence)
            sp_ = next((sp for sp, clear, ids in named if s_id in ids), None)
            if pm_ and sp_ and sentence.find(sp_) > pm_.start():
                keep_obj_, s_id = s_id, None
        if kq_dt is not None:
            ref_ = kq_dt.get('chon')
            if kq_dt.get('tap') and not named_c:
                from app.nlu import wh_words as WH_
                if is_pair_frame(t, rel) or compare or (len(kq_dt['tap']) == 2 and (WH_.wh_of(sentence) or {}).get('phep') in ('co_khong', 'quan_he')):
                    s_id, o_mh, ambiguous = kq_dt['tap'][0], kq_dt['tap'][1], []
                else:
                    s_id, member, ambiguous = None, kq_dt['tap'], []
            elif kq_dt.get('hoi') and not named_c:
                s_id, ambiguous, dt_ask = None, [], kq_dt['hoi']
            elif ref_ and not named_c and s_id != ref_:
                s_id, ambiguous = ref_, []
            if ref_ and kq_dt.get('noi_long') and s_id == ref_:
                ghi_dt = f'Mình hiểu "{kq_dt["tu"]}" là {DLG.orig(D["node"][ref_]["name"])}.'
            if named_c and s_id and s_id not in named_c and not kq_dt.get('tap'):
                if ref_:
                    s_id = ref_
                elif kq_dt.get('hoi'):
                    s_id = None
            if kq_dt.get('hoi') and named_c:
                dt_ask = kq_dt['hoi']
            elif not ref_ and not kq_dt.get('tap') and not kq_dt.get('hoi'):
                s_text = next((sp for sp, clear, ids in named if s_id in ids and not _grammar_object(sp, sentence)), None) if s_id else None
                if not s_text:
                    missing_ref, s_id, ambiguous = True, None, []
        obj_ask = []
        vai_full = isinstance(x.get('_vai'), dict) and any(isinstance(v, str) and v.strip() == '?' for v in x['_vai'].values())
        if s_id and not member and not o_mh and not vai_full and x.get('type') in ('yes_no', 'quan_he', 'compare'):
            for m_p in RE_REFERENCE.finditer(sentence or ''):
                if not re.search(r'(?i)(?<!\w)(?:của|với|cho|cùng|và|bởi)\s*$', (sentence or '')[:m_p.start()]):
                    continue
                kq_p = resolve_pronoun(m_p.group(0), sub, st, (s_id,)) or {}
                if kq_p.get('chon') and kq_p['chon'] != s_id:
                    o_mh = kq_p['chon']
                    clear_span[m_p.group(0)] = o_mh
                elif kq_p.get('hoi'):
                    obj_ask = [i for i in kq_p['hoi'] if i != s_id]
                break
        kq_o = (('chon', o_mh) if o_mh in set(clear_span.values()) else resolve_id(o_mh, sentence, q, pt, st, ctx, [s_id] if s_id else [])) if o_mh and not (member and not compare) else None
        o_id = kq_o[1] if kq_o and kq_o[0] == 'chon' and (kq_o[1] != s_id) else None
        if keep_obj_ and not o_id:
            o_id = keep_obj_
        if compare and member:
            s_id, o_id = member[0], member[1]
        if not member and is_pair_frame(t, rel):
            s_id, o_id = fill_pair_slots(s_id, o_id, sentence, named, named_c, sub, st)
        if s_id and not dt_confirm:
            dt_ask = []
        if obj_ask and not o_id:
            dt_ask = obj_ask
        if dt_confirm:
            dt_ask = [dt_confirm]
            if s_id and s_id not in named_c:
                s_id = None
        if not s_id and not member and not reference and not ambiguous and named_c and t not in ('loc',) and not (t == 'count' and len(named_c) == 1 and not x.get('subject')):
            s_id = next((i for i in named_c if i != o_id), None)
        if s_id and not o_id and not member and t not in ('intro', 'loc'):
            child = [i for i in named_c if i != s_id and (not type_expected or D['node'].get(i, {}).get('type') in type_expected or D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC'))]
            if child and (x.get('object') or len(named_c) >= 2):
                o_id = child[0]
        if o_id and not ambiguous and not member:
            for sp_, _, ids_ in named:
                if o_id in ids_ and clear_span.get(sp_) is None:
                    _, ambig_o = typed_choice(sp_, q, q_raw, type_expected, [s_id] if s_id else [])
                    if len(ambig_o) >= 2:
                        lk = [c for c in ambig_o if s_id and linked(s_id, c)]
                        degree_ = {c: degree(c) for c in ambig_o}
                        good = max(ambig_o, key=lambda c: degree_[c])
                        if len(lk) == 1:
                            o_id = lk[0]
                        elif degree_[good] >= 3 * max(1, max(v for c, v in degree_.items() if c != good)):
                            o_id = good
                        else:
                            ambiguous = ambig_o
                    break
        if s_id and o_id and not linked(s_id, o_id):
            name_s = next((ids for _, _, ids in named if s_id in ids), [s_id])
            name_o = next((ids for _, _, ids in named if o_id in ids), [o_id])
            pair_ = next(((a_, b_) for a_ in name_s[:5] for b_ in name_o[:5] if a_ != b_ and (a_, b_) != (s_id, o_id) and linked(a_, b_)), None)
            if pair_:
                s_id, o_id = pair_
        if rel == 'ngoai_danh_muc' and s_id and o_id and all(D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC') for i in (s_id, o_id)):
            edge_type = direct_edge_types(s_id, o_id)
            if edge_type:
                if t == 'yes_no':
                    rel = relation_of_edges(edge_type)
                else:
                    rel, t = None, 'quan_he'
        if s_id and not o_id and rel in DLG.MEANING and not member:
            rel = relation_for_anchor_type(rel, D['node'].get(s_id, {}).get('type'))
        if DOM.INTL and rel and rel not in (DLG.TT_YN or {}) and rel not in ('gioi_thieu', 'ngoai_danh_muc') and t in ('value', 'list', 'other', 'count'):
            # «MJ sinh năm nào?» sau câu hỏi thành viên: LLM chép khoá quan hệ của lượt trước dù câu chỉ hỏi một THUỘC TÍNH hồ sơ
            # (câu không có cách nói / danh từ vai của khoá đó) → hỏi thuộc tính
            attr_ = [k for k in ATTR_ASK if k in DLG.TT_YN and re.search(r'(?i)(?<!\w)(?:' + DLG.TT_YN[k][2] + r')(?!\w)', check_sentence or sentence)]
            if len(attr_) == 1:
                from app.nlu import frame_check as FC_
                if FC_._lex_fits_family(rel, sentence) is not True and not FC_._role_words_fit(rel, sentence):
                    from app.nlu import rule_trace as RT
                    RT.hit('2.thuoc_tinh', 'relation', k_, note=f'{rel}->{attr_[0]}')
                    rel, t, unknown = attr_[0], 'value', None
        rb = {k: v for k, v in (x.get('constraints') or {}).items() if v not in (None, '', [])} if isinstance(x.get('constraints'), dict) else {}
        if DOM.INTL:
            rb = {k: v for k, v in rb.items() if constraint_in_text(k, v, sentence, q_raw or q)}
        if t in ('list', 'count', 'value'):
            ask_person = bool(RE_ASK_PERSON.search(check_sentence) or RE_ASK_PERSON_KD.search(DLG.strip_accents(check_sentence)))
            if ask_person:
                rb['hoi_nguoi'] = True
            ld_ = wh_target_type(check_sentence) or (asked_work_type(sentence) if rel in ('tac_pham', 'sang_tac_bai') and not ask_person else None)
            if ld_:
                rb['loai_dich'] = ld_
        cond_filter = filter_conditions(sentence) if not member else {}
        if cond_filter and (s_id or o_id):
            gt_ = DLG.strip_accents(' '.join(map(str, cond_filter.values())).lower())
            if not all(DLG.strip_accents(sp.lower()) in gt_ for sp, clear, ids in named if _in_clause(sp, sentence, q)):
                cond_filter = {}
        pron_subj = bool(kq_dt and (kq_dt.get('chon') or kq_dt.get('tap')))
        named_here_ = bool(s_id) and any(s_id in (ids or []) and _in_clause(sp, sentence, q) for sp, _, ids in named)
        if t == 'loc' and not cond_filter and (s_id or member) and (pron_subj or (reference and rel in DLG.MEANING) or (DOM.INTL and named_here_)):
            # quốc tế: câu nêu rõ tên thực thể mà LLM gắn loại «lọc danh sách» («Những ai gia nhập Linkin Park sau năm 2000»): là câu quan hệ
            # quanh thực thể đó (năm thành ràng buộc trên cạnh), không phải lọc toàn bộ nghệ sĩ theo năm sinh
            from app.nlu import rule_trace as RT
            RT.hit('3.4', 'type', k_)
            t = 'list'
            if rel not in DLG.MEANING:
                try:
                    sel_ = RF.select_keys(RF.mask(sentence, [(sp, ids_) for sp, _, ids_ in named]), k=20)
                except Exception:
                    sel_ = None
                at_, ans_ = {D['node'][s_id]['type']} if s_id in D['node'] else set(), clause_types(sentence, sentence)[1]
                fit_ = [k_ for k_ in (sel_[0] if sel_ else []) if k_ in RF.ROLE_KEYS and RF.fits_types(k_, at_, ans_)] if ans_ else []
                k_best = fit_[0] if fit_ else (sel_[0][0] if sel_ and sel_[0] and sel_[1].get(sel_[0][0], 0) >= 0.55 else None)
                rel = RF.key_for(k_best, 'dich') if k_best in RF.ROLE_KEYS else (k_best or 'ngoai_danh_muc')
        if t == 'loc' or cond_filter:
            t, rb, s_id, o_id, ambiguous = 'loc', {**cond_filter, **{k: v for k, v in rb.items() if k in COND_FILTER}}, None, None, []
        rank_ = bool(x.get('phep') == 'xep_hang' or rb.get('xep_hang'))
        if any(((y['subject'], y['object'], y['relation'], y['type'], tuple(y.get('thanh_vien') or ())) == (s_id, o_id, rel, t, tuple(member)) and (not ambiguous or y.get('mo_ho') == ambiguous)
               and (not own_sentence or DLG.canon(y.get('cau') or '') == DLG.canon(sentence))
               and (not DOM.INTL or (bool(y.get('phep') == 'xep_hang' or (y.get('constraints') or {}).get('xep_hang')) == rank_ and DLG.canon(y.get('cau') or '') == DLG.canon(sentence)))
               for y in sub)):
            continue
        role = [{'id': i, 'vai': 'chu_the' if i == s_id else 'doi_tuong' if i == o_id else 'thanh_vien_tap'} for i in named_c]
        sub.append({'cau': sentence, 'subject': s_id, 'object': o_id, 'relation': rel, 'type': t, 'dang': TYPE_FORM[t], 'constraints': rb, 'mo_ho': ambiguous,
                    'thuc_the_neu': role, 'tham_chieu': reference, 'thanh_vien': [] if compare else member,
                    'relation_con': (x.get('relation_con') or '').strip() or (subtype_word(check_sentence, s_id, o_id) if own_sentence else None), 'cum_hoi': ((x.get('cum_hoi') or '').strip() if rel_orig is None else '') or (asked_phrase(out_of_catalog_clause(sentence, x.get('cum_hoi')) if len(ds) > 1 else sentence, [sp for sp, _, _ in named]) if rel == 'ngoai_danh_muc' else None), 'relation_goc': rel_orig,
                    'hanh_vi': norm_act(d.get('hanh_vi')), 'loai_mong_doi': sorted(type_expected) if type_expected else None,
                    'thieu_tham_chieu': missing_ref and not dt_confirm, 'dai_tu_hoi': dt_ask, 'dai_tu_xac_nhan': bool(dt_confirm), 'ghi_dai_tu': ghi_dt,
                    'an_so': unknown, 'catalog': (cat_ or {}).get('catalog'), 'loai_phu': asked_subtypes(sentence), 'loai_dap_an': WH.normalize_answer_type(x.get('loai_dap_an')), 'phep': x.get('phep') if isinstance(x.get('phep'), str) else None,
                    'tap_phep': WH.set_mode(sentence) if len(member) >= 2 else None, 'xac_dinh': dict(x['xac_dinh']) if isinstance(x.get('xac_dinh'), dict) else {},
                    'khoa_an': dict(x['khoa_an']) if isinstance(x.get('khoa_an'), dict) else None, 'vai_nguon': _source_role_ids(x, sentence, [(sp, ids_) for sp, _, ids_ in named], s_id, o_id)})
        np_ = RE_PLURAL_NP.search(sentence) if DOM.INTL and sub[-1].get('relation_con') else None
        if np_ and DLG.strip_accents(sub[-1]['relation_con'].lower()) in DLG.strip_accents(np_.group(0).lower()):
            sub[-1]['relation_con'] = None   # «hai vợ chồng họ» là cụm chỉ người, không phải câu hỏi quan hệ vợ / chồng
        if defer_ is not None:
            sub[-1].update({'tu_y_truoc': defer_, 'tu_y_truoc_cau': sub[defer_].get('cau'), 'dai_tu_dt': {**f_defer, 'loai': sorted(f_defer['loai'])}})
    return sub


RE_DESC_REF = re.compile(r'(?i)(?<!\w)(?:người|nghệ sĩ|ca sĩ|nhạc sĩ|nhà sản xuất|rapper|bên)\s+(?:[\wÀ-ỹ]+\s+){1,4}?(?:đó|ấy|này|kia)(?!\w)')
_KIN_GENDER = ((r'(?<!\w)(?:chồng|cha|bố|ba|anh trai|em trai|con trai|ông)(?!\w)', 'nam'), (r'(?<!\w)(?:vợ|mẹ|má|chị gái|em gái|con gái|bà)(?!\w)', 'nu'))


def asks_entity(y, f):
    """Ý y hỏi ra một thực thể (người / nhóm) hợp đặc trưng đại từ f – ứng viên tiền ngữ cho đại từ ở ý sau trong cùng tin nhắn.
    Giới của đáp án đoán được từ danh từ quan hệ trong ý (chồng → nam, vợ → nữ): lệch giới đại từ thì không phải tiền ngữ."""
    from app.nlu import relation_catalog as CAT
    if not isinstance(y, dict) or y.get('type') not in ('value', 'list', 'count', 'other', 'compare'):
        return False
    ans = set(CAT.ANSWER_TYPE.get(WH.normalize_answer_type(y.get('loai_dap_an')) or '', set()))
    if (y.get('constraints') or {}).get('hoi_nguoi') or y.get('phep') in ('so_sanh_gia_tri',):
        ans |= {'NGUOI', 'NHOM_NHAC'}
    if not ans & set(f.get('loai') or ()):
        return False
    if y.get('phep') == 'so_sanh_gia_tri' or y.get('type') == 'compare':
        return True
    if y.get('relation') in (DLG.TT_YN or {}) and not (y.get('constraints') or {}).get('hoi_nguoi') and y.get('relation') not in ('vo_chong', 'con_cai', 'cha_me'):
        return False
    words = ' '.join([y.get('cau') or '', y.get('relation_con') or ''])
    pred = next((g for p_, g in _KIN_GENDER if re.search('(?i)' + p_, words)), None)
    if f.get('gioi') and pred and pred != f['gioi']:
        return False
    return True

RE_WH_WORD = re.compile('(?i)(?<!\\w)(?:gì|nào|bao giờ|khi nào|ở đâu|bao nhiêu|mấy|ai)(?!\\w)')
ATTR_ASK = ('ngay_sinh', 'tuoi', 'qua_doi', 'noi_sinh', 'quoc_tich', 'ten_that')
RE_MOST_WORD = re.compile(r'(?i)(?<!\w)nhất(?!\w)')
RE_THAT_VALUE = re.compile(r'(?i)(?<!\w)(?:năm|mùa|lúc|thời điểm|khi) (?:đó|ấy|này)(?!\w)')
_FREE_CONS = {'nam', 'nam_sinh', 'mua', 'que', 'hang', 'cong_ty', 'ten_chua', 'noi', 'quoc_tich'}


def constraint_in_text(k, v, sentence, q):
    """Ràng buộc giá trị LLM trả (năm, mùa, nơi, hãng, tên…) phải có trong chính câu người dùng (vế hoặc cả tin nhắn); không thì là giá trị
    mô hình chép từ lịch sử / ý khác (vd. năm sinh 1981 gắn vào ý «rời nhóm năm nào») → bỏ. «năm đó / mùa đó» (tham chiếu giá trị) thì giữ."""
    if k not in _FREE_CONS or isinstance(v, bool):
        return True
    text = DLG.strip_accents(' '.join([sentence or '', q or '']).lower())
    if RE_THAT_VALUE.search(' '.join([sentence or '', q or ''])) and k in ('nam', 'mua', 'nam_sinh'):
        return True
    vals = v if isinstance(v, (list, tuple)) else [v]
    for v_ in vals:
        t_ = DLG.strip_accents(str(v_).lower()).strip()
        if not t_:
            continue
        nums = re.findall(r'\d+', t_)
        if nums:
            if not any(re.search(r'(?<!\d)' + n_ + r'(?!\d)', text) for n_ in nums):
                return False
        elif t_ not in text:
            return False
    return True


def _source_role_ids(x, sentence=None, spans=(), s_id=None, o_id=None):
    """Id điền ở vai ĐẦU NGUỒN của khung vai (vd. nha_san_xuat của khoá san_xuat) khi khoá có hướng: giữ chiều câu hỏi cho câu có / không giữa
    hai thực thể mà khoá nghĩa (san_xuat, nhom, cong_ty…) gồm cả hai chiều cạnh. [] nếu khoá đối xứng.
    LLM không trả khung vai: đọc vai từ giới từ trong câu (role_frame.preposition_roles: «A sản xuất CHO B» → B là sản phẩm, nên A là đầu
    nguồn; «chịu ảnh hưởng TỪ B» → B là nguồn cảm hứng) – cùng bảng giới từ luật P.x dùng để soát khung của LLM."""
    from app.nlu import role_frame as RF
    vai = x.get('_vai') if isinstance(x.get('_vai'), dict) else x.get('vai') if isinstance(x.get('vai'), dict) else None
    rk = RF.role_key(x.get('relation'))
    if not rk or RF.ROLE_KEYS[rk].get('doi_xung'):
        return []
    src_role, dst_role = RF.ROLE_KEYS[rk]['vai']
    got = RF._ids(vai.get(src_role)) if vai else []
    # khung vai tách được hai neo (đúng một neo ở vai nguồn) thì dùng; LLM để trống vai nguồn hoặc dồn cả hai neo vào một vai
    # («nha_san_xuat: ?, san_pham: [A, B]») thì đọc chiều từ giới từ
    if vai and (len({s_id, o_id} & set(got)) == 1 or not (s_id and o_id)):
        return got
    if not (sentence and spans and s_id and o_id):
        return got
    roles = {i: role for sp, (role, ids) in RF.preposition_roles(rk, sentence, spans).items() for i in ids if i in (s_id, o_id)}
    if not roles:
        return got
    i, role = next(iter(roles.items()))
    other = o_id if i == s_id else s_id
    return [i] if role == src_role else [other] if role == dst_role else []

def wh_target_type(sentence):
    from app.nlu.relation_meaning import UNIT
    c = (sentence or '').lower()
    pair = [(rate, p) for rate, p in RE_TYPE_PREV] + [(rate, re.escape(dv)) for rate, dv in UNIT.items() if rate not in ('NGUOI', 'NHOM_NHAC')]
    good = None
    for rate, p in pair:
        m = re.search('(?<!\\w)(?:' + p + ')\\s+(?:\\w+\\s+)?(?:nào|gì)(?!\\w)', c)
        if m and (good is None or m.start() < good[1]):
            good = (rate, m.start())
    return good[0] if good else None

_WORD_FUNCTION = set()


def _phrase_tokens(ph):
    if not _WORD_FUNCTION:
        from app.nlu.relation_meaning import VERB
        tally = {}
        for (t, _), v in VERB.items():
            for w in set(DLG.strip_accents(v.lower()).replace('/', ' ').split()):
                tally.setdefault(w, set()).add(t)
        _WORD_FUNCTION.update(w for w, ts in tally.items() if len(ts) >= 3)
        _WORD_FUNCTION.add('')
    return {w for w in DLG.strip_accents((ph or '').lower()).replace('/', ' ').replace('(', ' ').replace(')', ' ').split() if w not in _WORD_FUNCTION}




def direct_neighbors_of(a, ids):
    if not a or not ids:
        return set()
    return {r['b'] for r in D['q']("MATCH (x:Entity {node_id:$a})-[e]-(y:Entity) WHERE y.node_id IN $ids AND type(e) <> 'THUOC_CONG_DONG' RETURN DISTINCT y.node_id AS b", a=a, ids=list(ids)) or []}

def linked(a, b):
    return bool(D['q']("MATCH (x:Entity {node_id:$a})-[e]-(y:Entity {node_id:$b}) WHERE type(e) <> 'THUOC_CONG_DONG' RETURN 1 LIMIT 1", a=a, b=b)
                or D['q']("MATCH (x:Entity {node_id:$a})-[e]-(c:Entity)-[f]-(y:Entity {node_id:$b}) WHERE NOT type(e) IN ['THUOC_CONG_DONG', 'THUOC_DONG_NHAC'] AND NOT type(f) IN ['THUOC_CONG_DONG', 'THUOC_DONG_NHAC'] RETURN 1 LIMIT 1", a=a, b=b))

def direct_edge_types(a, b):
    return {r['t'] for r in D['q']("MATCH (x:Entity {node_id:$a})-[e]-(y:Entity {node_id:$b}) WHERE NOT type(e) IN ['HOP_TAC', 'THUOC_CONG_DONG'] RETURN DISTINCT type(e) AS t", a=a, b=b) or []}

def relation_of_edges(edge_type):
    cands = [(k, {t for t, _ in v[1]}) for k, v in DLG.MEANING.items() if {t for t, _ in v[1]} & set(edge_type)]
    return min(cands, key=lambda kv: len(kv[1]))[0] if cands else None

def subtype_word(sentence, s_id, o_id):
    from app.retrieval import graph_query as GQ
    try:
        h = GQ.subtype_ask(sentence, DLG.orig(D['node'][s_id]['name']) if s_id in D['node'] else None, DLG.orig(D['node'][o_id]['name']) if o_id in D['node'] else None)
    except Exception:
        return None
    return h['tu'] if h['hat'] or h['than'] else None

RE_ASK_WORK = re.compile('(?i)(?<!\\w)' + TN.pat('BAI_HAT') + '\\s+(?:\\w+\\s+)?(?:nào|gì)(?!\\w)')


def merge_cloned_pairs(sub):
    pair = [x for x in sub if x['type'] == 'quan_he' and x['subject'] and x['object']]
    if len(pair) < 2 or len(pair) != len(sub):
        return sub
    # chỉ gộp các cặp LLM nhân bản từ CÙNG một vế; hai vế «?» riêng («… với Y ? … hát cùng Z không ?») là hai câu hỏi riêng,
    # không gộp người đang nói + Y + Z thành câu tập 3 neo
    if len({DLG.canon(x.get('cau') or '').rstrip(' ?') for x in pair}) > 1:
        return sub
    tv = list(dict.fromkeys(i for x in pair for i in (x['subject'], x['object'])))
    if len(tv) < 3:
        return sub
    return [{**pair[0], 'subject': None, 'object': None, 'thanh_vien': tv[:6], 'thuc_the_neu': [{'id': i, 'vai': 'thanh_vien_tap'} for i in tv[:6]]}]
TYPE_EXPECTED = {'nguoi': {'NGUOI'}, 'nhom': {'NHOM_NHAC'}, 'bai_hat': {'BAI_HAT'}, 'album': {'ALBUM'}, 'cuoc_thi': {'CUOC_THI'}, 'giai': {'GIAI_THUONG'}, 'cong_ty': {'CONG_TY'}}
RE_TYPE_PREV = [(t, TN.pat(t)) for t in ('BAI_HAT', 'ALBUM', 'CUOC_THI', 'GIAI_THUONG', 'CONG_TY', 'NHOM_NHAC')]
RE_ASK_PERSON_IS = re.compile('(?i)(?<!\\w)(?:là ai|là người nào|tiểu sử|cho (?:mình|tôi|em) hỏi)(?!\\w)')

def expected_types(x, t, rel, sentence):
    lm = x.get('loai_mong_doi')
    if isinstance(lm, str) and lm in TYPE_EXPECTED:
        return set(TYPE_EXPECTED[lm])
    c = (sentence or '').lower()
    for rate, p in RE_TYPE_PREV:
        if re.search('(?<!\\w)' + p + '\\s+[«"“]?\\w', c) and not re.search(p + '\\s+(?:nào|gì|của|cho|với|do|mà|đó|này|ấy)(?!\\w)', c):
            return {rate}
    if RE_ASK_PERSON_IS.search(c) or t == 'intro' or rel == 'gioi_thieu':
        return {'NGUOI', 'NHOM_NHAC'}
    if t in ('compare', 'quan_he') and not rel:
        return {'NGUOI', 'NHOM_NHAC'}
    if rel in DLG.MEANING:
        hl = D.get('hop_le') or {}
        rate = set().union(*[hl.get((tt, h), set()) for tt, h in DLG.MEANING[rel][1]]) if DLG.MEANING[rel][1] else set()
        return rate or None
    return None

TYPE_NOUN = [(TN.pat(t), ({'NGUOI', 'NHOM_NHAC'} if t == 'NGUOI' else {t})) for t in ('BAI_HAT', 'ALBUM', 'NHOM_NHAC', 'GIAI_THUONG', 'CUOC_THI', 'TIET_MUC', 'DONG_NHAC', 'NGUOI', 'CONG_TY')]


def type_noun_before(span, sentence):
    k = (sentence or '').lower().find((span or '').lower())
    if k <= 0:
        return None
    head = sentence[:k].lower().rstrip()
    for pat, types in TYPE_NOUN:
        if re.search(r'(?<!\w)(?:' + pat + r')$', head):
            return types
    return None


def typed_choice(span, q, q_raw, typ, other=()):
    import math
    m = next((m for t in (q_raw, q) if t for m in NR.recognize(t) if m['span'] == span), None)
    if not m or not m['ids']:
        return None, []
    chosen = (CHOOSE_NAME.get() or {}).get(DLG.strip_accents(DLG.canon(span)))
    if chosen and chosen in {i for i, _ in m['ids']}:
        return chosen, []
    tk = DLG.strip_accents(DLG.canon(span))
    exact = lambda i: DLG.strip_accents(DLG.canon(DLG.orig(D['node'][i]['name']))) == tk
    fits = lambda i: 1.0 if not typ or D['node'].get(i, {}).get('type') in typ or exact(i) else 0.3
    name_main = lambda i: 1.0 if f' {tk} ' in ' ' + DLG.strip_accents(DLG.canon(DLG.orig(D['node'][i]['name']))) + ' ' else 0.7
    sc = sorted(((i, s * fits(i) * name_main(i)) for i, s in m['ids']), key=lambda z: -z[1])
    use = [(i, s) for i, s in sc if fits(i) == 1.0] or sc
    noun_t = type_noun_before(span, q_raw or q)
    if noun_t:
        use = [(i, s) for i, s in use if D['node'].get(i, {}).get('type') in noun_t] or use
    top = use[0][1]
    sat = [i for i, s in use if s >= top - RANGE_CLARIFY]
    if len(sat) == 1:
        return sat[0], []
    if other:
        lk = {i: DLG.link_strength(i, list(other)) for i in sat}
        good = max(lk.values())
        if good > 0 and sum(1 for v in lk.values() if v == good) == 1:
            return max(lk, key=lk.get), []
    degree_ = sorted(((degree(i), i) for i in sat), reverse=True)
    if len(degree_) >= 2 and degree_[0][0] >= 10 * max(1, degree_[1][0]):
        return degree_[0][1], []
    from app.retrieval import vector_client
    cs = vector_client.candidate_scores(q_raw or q, span, sat[:8]) if vector_client.enabled() else None
    if cs and len(cs) >= 2:
        xs = sorted(cs.items(), key=lambda z: -z[1])
        if xs[0][1] - xs[1][1] >= THRESHOLD_COS_CLARIFY:
            return xs[0][0], []
        return None, [i for i, _ in xs][:NUM_CLARIFY]
    if top >= 1.0 and degree(sat[0]) >= 3 * max(1, max(degree(i) for i in sat[1:])):
        return sat[0], []
    arrange = sorted(sat, key=lambda i: -(dict(use)[i] * (1 + math.log1p(degree(i)))))
    return None, arrange[:NUM_CLARIFY]
RANGE_CLARIFY = 0.1
THRESHOLD_COS_CLARIFY = float(os.environ.get('NGUONG_COS_HOI_LAI', '0.05'))

RE_POSITION_OBJECT = re.compile('(?i)(?:^|\\s)(?:với|cho|của|cùng|và|lẫn|tới|đến|voi|cua|cung|va)\\s*$')

def is_pair_frame(t, rel):
    return t == 'quan_he' or (t == 'yes_no' and rel in DLG.MEANING)

def _grammar_object(span, sentence):
    c = DLG.strip_accents((sentence or '').lower())
    k = c.find(DLG.strip_accents(span.lower()))
    return k > 0 and bool(RE_POSITION_OBJECT.search(DLG.strip_accents(c[:k])))

def referent(sub, st, sentence=None, except_=()):
    if sentence and pronoun_span(sentence) and not RE_ORDER.search(sentence):
        kq = resolve_pronoun(sentence, sub, st, except_) or {}
        return kq.get('chon')
    if sub and sub[-1].get('subject'):
        return sub[-1]['subject']
    return next((i for i in st.get('chu_the_gon') or [] if i in D['node']), None)

def fill_pair_slots(s_id, o_id, sentence, named, named_c, sub, st):
    name_c = {clear or (ids[0] if ids else None): sp for sp, clear, ids in named}
    if len(named_c) == 1:
        e = named_c[0]
        sp = name_c.get(e) or next((sp for sp, clear, ids in named if e in ids), '')
        if sp and _grammar_object(sp, sentence) and (s_id in (None, e)) and o_id in (None, e):
            s_id, o_id = None, e
    if s_id and o_id == s_id:
        o_id = None
    not_yet = [e for e in named_c if e not in (s_id, o_id)]
    if s_id and not o_id and not_yet:
        o_id = not_yet.pop(0)
    elif o_id and not s_id and not_yet:
        s_id = not_yet.pop(0)
    elif not s_id and not o_id and len(not_yet) >= 2:
        s_id, o_id = not_yet[0], not_yet[1]
    if s_id and not o_id:
        y = next((i for i in [referent(sub, st, sentence, (s_id,))] + ([] if pronoun_span(sentence or '') else list(st.get('chu_the_gon') or [])) if i and i != s_id and i in D['node']), None)
        if y:
            sp_s = name_c.get(s_id) or next((sp for sp, clear, ids in named if s_id in ids), '')
            s_id, o_id = (y, s_id) if (sp_s and _grammar_object(sp_s, sentence)) else (s_id, y)
    elif o_id and not s_id:
        y = referent(sub, st, sentence, (o_id,))
        if y and y != o_id:
            s_id = y
    return s_id, o_id
COND_FILTER = ('ten_chua', 'ho', 'nam_sinh', 'nam_mat', 'nam_hoat_dong', 'que', 'nghe', 'dong_nhac', 'cong_ty', 'loai')
RE_COND_FILTER = [('ten_chua', '(?<!\\w)tên\\s+(?:là\\s+)?([^\\W\\d_]{2,})'), ('ho', '(?<!\\w)họ\\s+(?:là\\s+)?([^\\W\\d_]{2,})')]
RE_PLACE_CUE = re.compile('(?i)(?<!\\w)(?:quê(?: ở| tại)?|sinh ra ở|sinh ở|sinh tại|người|que(?: o| tai)?|sinh ra o|sinh o|sinh tai|nguoi)\\s+')
DATE_FILTER = {'nam_sinh': 'ngay_sinh', 'nam_mat': 'qua_doi', 'nam_hoat_dong': 'nam_hoat_dong'}
RE_YEAR_AFTER = '\\s*(?:năm|vào năm|vào|nam|vao nam|vao)?\\s*((?:1[89]|20)\\d\\d)(?!\\d)'


def _date_patterns():
    if '_date_filter_rx' not in D:
        out = []
        for k, attr in DATE_FILTER.items():
            alts = [a for a in (DLG.TT_YN.get(attr) or ('', [], ''))[2].split('|') if a and not re.search(r'tuổi|khi nào|bao nhiêu|mấy|nguyên nhân|vì sao|còn sống|ở$', a)]
            if alts:
                body = '|'.join(alts)
                out.append((k, re.compile('(?i)(?<!\\w)(?:' + body + ')' + RE_YEAR_AFTER), re.compile('(?i)(?<!\\w)(?:' + DLG.strip_accents(body) + ')' + RE_YEAR_AFTER)))
        D['_date_filter_rx'] = out
    return D['_date_filter_rx']


def surnames():
    if '_ho_data' not in D:
        from collections import Counter
        c = Counter()
        for i, n in D['node'].items():
            if n.get('type') != 'NGUOI':
                continue
            full = ((D.get('TT') or {}).get(i) or {}).get('ten_khai_sinh') or ''
            for v in (full if isinstance(full, list) else [full]):
                tk = DLG.canon(str(v)).split()
                if len(tk) >= 2:
                    c[DLG.strip_accents(tk[0])] += 1
        D['_ho_data'] = {k for k, v in c.items() if v >= 3}
    return D['_ho_data']


def _place_after(sentence):
    from app.nlu import constraint_matcher as CM
    idx = CM.value_index()['noi']
    for m in RE_PLACE_CUE.finditer(sentence or ''):
        toks = re.findall(r'[^\s?,.!;]+', sentence[m.end():])[:4]
        for n in range(len(toks), 0, -1):
            cand = ' '.join(toks[:n])
            if CM._plain(cand) in idx and not DLG.is_common_word(DLG.canon(cand)) or (n >= 2 and CM._plain(cand) in idx):
                return cand
    return None


RE_ASK_LIST = re.compile('(?i)(?<!\\w)(?:những ai|ai|có ai|nghệ sĩ nào|ca sĩ nào|nhạc sĩ nào|người nào|những (?:nghệ sĩ|ca sĩ|nhạc sĩ|người) nào|liệt kê)(?!\\w)')
RE_ASK_LIST_KD = re.compile(DLG.strip_accents(RE_ASK_LIST.pattern))

def filter_conditions(sentence):
    from app.nlu import rule_trace as RT
    if not (RE_ASK_LIST.search(sentence or '') or RE_ASK_LIST_KD.search(DLG.strip_accents(sentence or ''))):
        return {}
    out = {}
    kd = DLG.strip_accents(sentence or '')
    for k, p in RE_COND_FILTER:
        m = re.search(p, sentence or '', re.I) or (None if DLG.has_accents(sentence or '') else re.search(DLG.strip_accents(p), kd, re.I))
        if m and k == 'ho' and DLG.strip_accents(m.group(1).lower()) not in surnames():
            RT.hit('3.5')
            continue
        if m:
            out[k] = m.group(1).strip()
    accented = DLG.has_accents(sentence or '')
    for k, rx, rx_kd in _date_patterns():
        m = rx.search(sentence or '') or (None if accented else rx_kd.search(kd))
        if m:
            RT.hit('3.6', 'constraints', note=k)
            out[k] = m.group(1)
    place = _place_after(sentence)
    if place:
        out['que'] = place
    return out

def asked_work_type(sentence):
    return 'ALBUM' if re.search('(?i)(?<!\\w)' + TN.pat('ALBUM') + '(?!\\w)', sentence or '') and not re.search('(?i)(?<!\\w)' + TN.pat('BAI_HAT') + '(?!\\w)', sentence or '') else 'BAI_HAT'
FAMILY_FIELD = {'vo_chong': 'vợ chồng', 'con_cai': 'con', 'cha_me': 'cha mẹ'}
FIELD_PROFILE = ('ten_that', 'nghe_danh', 'ngay_sinh', 'noi_sinh', 'qua_doi', 'hoc_van', 'danh_hieu', 'vo_chong', 'con_cai', 'cha_me', 'nhac_cu', 'dan_toc', 'quoc_tich', 'vai_dien', 'nguoi_sang_lap', 'thanh_vien_cu', 'ngon_ngu')

def asked_phrase(sentence, name_val):
    c = re.sub('[?!.]+', ' ', sentence or '')
    c = re.sub('(?i)^\\W*(?:cho (?:mình|tôi|em) hỏi|bạn ơi|vậy|thế|còn)\\W+', '', c)
    vt = None
    for t_ in sorted(name_val, key=len, reverse=True):
        m = re.search('(?i)' + re.escape(t_), c)
        if m:
            vt = m
            break
    if not vt:
        return 'dong_tu|' + re.sub('\\s+', ' ', c).strip(' ,')
    before, after = c[:vt.start()].strip(' ,'), c[vt.end():].strip(' ,')
    m = re.match('(?i)^(.{2,40}?)\\s+của$', before)
    if m:
        return 'danh_tu|' + re.sub('(?i)^(?:nhóm|ca sĩ|nhạc sĩ|nghệ sĩ)\\s*$', '', m.group(1)).strip()
    after = re.sub('(?i)\\s+(?:vậy|thế|nhỉ|nhé|ạ|hả|à)$', '', after)
    return 'dong_tu|' + after
RE_WH_WORD_SWAP = re.compile('(?i)(?<!\\w)(?:ai|những ai|người nào|(?:nhạc sĩ|ca sĩ|nghệ sĩ|rapper|nhóm)\\s+nào|(?:những )?bài (?:nào|gì))(?!\\w)')

def catalog_keyword(c):
    good = None
    for k, p_ in DLG.LEX:
        if k in ('noi_bat', 'tieu_su', 'nghe', 'hien_tai'):
            continue
        try:
            m = re.search('(?<!\\w)(?:' + p_ + ')(?!\\w)', (c or '').lower())
        except re.error:
            continue
        if m and (good is None or len(m.group(0)) > good[1]):
            good = (k, len(m.group(0)))
    return good[0] if good and good[0] in vocabulary() else None

def out_of_catalog_clause(q, phrase=None):
    passage = [d.strip() for d in re.split('[,;?]|\\s+và\\s+', q or '') if len(d.split()) >= 2]
    outside = [d for d in passage if not catalog_keyword(d)]
    if phrase:
        word = set(DLG.canon(phrase).split())
        outside.sort(key=lambda d: -len(word & set(DLG.canon(d).split())))
    return outside[0] if outside else q
RE_COUNT_SENTENCE = re.compile('(?i)(?<!\\w)(?:cho (?:mình|tôi|em|tớ) (?:hỏi|biết)(?: về| thông tin)?|bạn (?:ơi|có biết|biết)|về|thông tin|là ai|là gì|thế nào|đi|nhé|nha|với|ạ|à|ha|vậy|thì sao)(?!\\w)')

def entity_only_subquestion(q, q_raw):
    sentence = q_raw or q
    typ = {'NGUOI', 'NHOM_NHAC'}
    for sp, clear, ids in named_frame(q, q_raw):
        clear_t, ambig_t = typed_choice(sp, q, q_raw, typ)
        if not clear_t and not ambig_t:
            continue
        child = re.sub(re.escape(sp), ' ', sentence, flags=re.I)
        child = re.sub('[?!.,]+', ' ', RE_COUNT_SENTENCE.sub(' ', child)).strip()
        gt = not child
        if not gt and not clear_t:
            continue
        kw = None
        return {'cau': q, 'subject': clear_t, 'object': None, 'relation': 'gioi_thieu' if gt else kw or 'ngoai_danh_muc', 'type': 'intro' if gt else 'list' if kw else 'value',
                'dang': 'gioi_thieu' if gt else 'liet_ke', 'constraints': {}, 'mo_ho': ambig_t if not clear_t else [],
                'thuc_the_neu': [{'id': clear_t, 'vai': 'chu_the'}] if clear_t else [], 'tham_chieu': False, 'thanh_vien': [], 'relation_con': None,
                'cum_hoi': None if gt or kw else asked_phrase(sentence, [sp]), 'relation_goc': None, 'loai_mong_doi': sorted(typ),
                **({'constraints': {'loai_dich': asked_work_type(sentence)}} if kw in ('tac_pham', 'sang_tac_bai') else {})}
    return None
ACT = ('hoi', 'khang_dinh', 'phan_doi', 'xac_nhan', 'xa_giao', 'ngoai_pham_vi', 'sua')


def norm_act(v):
    import difflib as _dl
    v = v if isinstance(v, str) else ''
    return v if v in ACT else next(iter(_dl.get_close_matches(v, ACT, n=1, cutoff=0.8)), 'hoi')
NUM_ORDER = {'nhất': 1, 'đầu tiên': 1, 'hai': 2, 'ba': 3, 'tư': 4, 'bốn': 4, 'năm': 5, 'sáu': 6, 'bảy': 7, 'tám': 8, 'chín': 9, 'mười': 10, 'cuối': -1, 'cuối cùng': -1}
NUM_ORDER.update({DLG.strip_accents(k): v for k, v in list(NUM_ORDER.items())})

def _ordinal(sentence):
    m = RE_ORDER.search(sentence or '')
    if not m:
        return None
    t = m.group(0).lower()
    n = re.search('\\d+', t)
    if n:
        return int(n.group(0))
    return next((v for k, v in sorted(NUM_ORDER.items(), key=lambda kv: -len(kv[0])) if k in t), None)

def _RE_COMPARE():
    from app.core import pipeline
    return pipeline.RE_COMPARE

def turn_subject(st, turn):
    from app.core import focus_stack as FST
    try:
        k = int(turn)
    except (TypeError, ValueError):
        k = 1
    now = st.get('luot_so') or 0
    for t in [now - k] + [now - j for j in range(1, 4)]:
        s_ = FST.main_subject(st.get('focus_stack') or [], t)
        if s_:
            return s_
    return None

ORDER_NOUN = [(TN.pat('BAI_HAT'), {'BAI_HAT', 'TIET_MUC'}), (TN.pat('ALBUM'), {'ALBUM'}), (TN.pat('NHOM_NHAC'), {'NHOM_NHAC'}),
              ('(?:người|ca sĩ|nhạc sĩ|nghệ sĩ|bạn)', {'NGUOI', 'NHOM_NHAC'}), (TN.pat('GIAI_THUONG'), {'GIAI_THUONG', 'CUOC_THI'}), (TN.pat('CUOC_THI'), {'CUOC_THI'})]


def order_kind(sentence):
    for p_, types in ORDER_NOUN:
        if re.search('(?i)(?<!\\w)' + p_ + '\\s+(?:thứ|đầu|cuối|số)', sentence or ''):
            return types
    return None


def by_index(st, index, turn=None, kind=None):
    from app.core import focus_stack as FST
    try:
        k = int(index)
    except (TypeError, ValueError):
        return None
    kind = kind or (set(st.get('loai_dap_an_truoc') or []) or None)
    stack = st.get('focus_stack') or []
    rows = {}
    for it in stack:
        if it['nguon'] == 'danh_sach_hien_thi' and it.get('ds_id') is not None:
            rows.setdefault(it['ds_id'], {})[it['thu_tu']] = it
    for ds_id in sorted(rows, reverse=True):
        r = rows[ds_id]
        if kind and not any(it['loai'] in kind for it in r.values()):
            continue
        n = max(r)
        pos = k if k > 0 else n + 1 + k
        it = r.get(pos)
        if it and (not kind or it['loai'] in kind):
            from app.nlu import rule_trace as RT
            RT.hit('A.thu_tu', note=f'{ds_id}:{pos}')
            return it['node_id']
        return None
    return None
