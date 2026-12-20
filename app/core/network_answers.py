"""Câu hỏi PHÂN TÍCH MẠNG (chỉ số trên nút do intl/network_props.py / app/analytics/sna_to_neo4j.py ghi): X thuộc cộng đồng nào,
vai trò / mức ảnh hưởng của X trong mạng, ai ảnh hưởng nhất / trung tâm nhất / làm cầu nối nhiều nhất, mạng có bao nhiêu cộng đồng.

Dữ liệu: app/data/sna.json (chỉ số từng nút: pagerank, pagerank_anh_huong, betweenness, cong_dong, hang_cong_dong, vai_tro_mang,
he_so_tham_gia …; danh sách cộng đồng), app/data/bao_cao_cong_dong.json (tiêu đề, tóm tắt, liên cụm), app/data/vai_tro_nut.csv
(số cộng đồng láng giềng). Nhận dạng câu bằng luật trên văn bản bỏ dấu, CHỈ khi câu nói rõ về mạng (mạng / cộng đồng / cụm / cầu nối /
vai trò … trong mạng / ảnh hưởng nhất mà không nêu tên ai) – câu quan hệ thường («X chịu ảnh hưởng từ ai») không đi vào đây.
Trả None khi câu không phải câu phân tích mạng → pipeline chạy luồng hiểu câu bình thường.
"""
import csv
import json
import os
import re

from app.core import dialogue as DLG
from app import domain as DOM

D = DLG.D
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DATA = {}
TOP_N = 10
VAI_TRO_GIAI_THICH = {'hub kết nối': 'đầu mối có nhiều quan hệ, trải ra nhiều cộng đồng', 'hub nội cụm': 'trung tâm trong cộng đồng của mình',
                      'nút kết nối': 'cầu nối giữa các cộng đồng', 'thành viên nội cụm': 'phần lớn quan hệ nằm trong cộng đồng của mình',
                      'ngoại vi': 'ở vùng rìa mạng, ít quan hệ'}
# Đồ thị ảnh hưởng của sna_to_neo4j: cạnh XUOI ghi công cho đích, cạnh NGUOC ghi công cho nguồn (người viết bài, thầy). Câu mô tả
# PageRank ảnh hưởng dựng từ cùng cấu hình đó (biến môi trường như sna_to_neo4j, mặc định theo lĩnh vực) để hai nơi không lệch nhau.
_AH_XUOI = set(os.environ.get('SNA_ANH_HUONG_XUOI', 'TRUYEN_CAM_HUNG' if DOM.INTL else '').split(',')) - {''}
_AH_NGUOC = set(os.environ.get('SNA_ANH_HUONG_NGUOC', 'SANG_TAC' if DOM.INTL else 'SANG_TAC,THAY_TRO').split(',')) - {''}
_AH_CHU = {'TRUYEN_CAM_HUNG': 'được nhiều người nhận là nguồn ảnh hưởng', 'SANG_TAC': 'viết bài cho nhiều người', 'THAY_TRO': 'dìu dắt nhiều học trò'}
_AH_MO_TA = ' / '.join(_AH_CHU[t] for t in sorted(_AH_XUOI | _AH_NGUOC) if t in _AH_CHU) or 'được nhiều người ghi nhận'
CHI_SO = {'anh_huong': ('pagerank_anh_huong', 'có ảnh hưởng lớn nhất', 'xếp theo PageRank ảnh hưởng: ' + _AH_MO_TA),
          'trung_tam': ('pagerank', 'trung tâm nhất', 'xếp theo PageRank trên mạng quan hệ người – người'),
          'cau_noi': ('betweenness', 'làm cầu nối nhiều nhất', 'xếp theo độ trung gian (betweenness): nằm trên nhiều đường nối giữa các phần của mạng'),
          'nhieu_quan_he': ('bac_nguoi', 'có nhiều quan hệ trực tiếp nhất', 'xếp theo số người / nhóm có quan hệ trực tiếp')}


def data():
    if not _DATA:
        try:
            _DATA['sna'] = json.load(open(os.path.join(ROOT, 'data', 'sna.json'), encoding='utf-8'))
        except Exception:
            _DATA['sna'] = {'node': {}, 'cong_dong': []}
        try:
            bc = json.load(open(os.path.join(ROOT, 'data', 'bao_cao_cong_dong.json'), encoding='utf-8'))
            _DATA['bao_cao'] = {b['id']: b for b in bc.get('bao_cao') or []}
            _DATA['lien_cum'] = list(bc.get('lien_cum') or [])
        except Exception:
            _DATA['bao_cao'], _DATA['lien_cum'] = {}, []
        _DATA['vai_tro'] = {}
        try:
            for r in csv.DictReader(open(os.path.join(ROOT, 'data', 'vai_tro_nut.csv'), encoding='utf-8')):
                _DATA['vai_tro'][r['node_id']] = r
        except Exception:
            pass
        nodes = _DATA['sna'].get('node') or {}
        _DATA['hang'] = {}
        for k, (f, _, _) in CHI_SO.items():
            order = sorted(nodes, key=lambda i: -(nodes[i].get(f) or 0))
            _DATA['hang'][f] = {i: n + 1 for n, i in enumerate(order)}
        _DATA['cd'] = {c['id']: c for c in _DATA['sna'].get('cong_dong') or []}
        # tệp chỉ số khoá theo node_id: id đổi (gộp nút) thì số liệu lệch âm thầm → báo tỉ lệ id còn khớp đồ thị đang nạp
        if nodes and D.get('node'):
            phu = sum(1 for i in nodes if i in D['node']) / len(nodes)
            _DATA['phu'] = phu
            if phu < 0.95:
                print(f'CANH BAO network_answers: chi {phu:.0%} id trong sna.json con trong do thi – chay lai intl/network_props.py', flush=True)
    return _DATA


def _co_quan_he_nguoi(x):
    """Nút có quan hệ người – người trong đồ thị đang nạp không (để phân biệt «không có quan hệ» với «chỉ số mạng chưa cập nhật id này»)."""
    try:
        return bool(D['q']("MATCH (a:Entity {node_id:$a})--(b:Entity) WHERE b.type IN ['NGUOI', 'NHOM_NHAC'] RETURN b LIMIT 1", a=x))
    except Exception:
        return False


def _thieu_chi_so(x):
    if _co_quan_he_nguoi(x):
        return _ket_qua(f'Mình chưa có số liệu mạng của {_ten(x)} (chỉ số mạng chưa được tính lại cho nút này).', co=False, the=[x])
    return _ket_qua(f'{_ten(x)} chưa có chỉ số mạng: trong dữ liệu {_ten(x)} không có quan hệ người – người nào, nên không thuộc cộng đồng nào.', co=False, the=[x])


# ---- nhận dạng câu (bỏ dấu, chữ thường) ----
# «trên mạng» (không kèm «lưới» / «quan hệ») là «trực tuyến», «mạng xã hội» không phải mạng quan hệ: không tính là từ chỉ mạng.
_NET = r'(?:(?:trong|cua|toan|ca)\s+(?:mang|do thi)|(?:tren|cao nhat|lon nhat)\s+(?:mang luoi|mang quan he|do thi)|mang luoi|toan mang|ca mang|nhat mang)(?!\s*xa hoi)'
# Thuật ngữ phân tích mạng (Việt / Anh): có mặt là câu hỏi chỉ số mạng dù không nói «trong mạng».
_NET_TERM = r'(?<!\w)(?:chi so mang|pagerank|page rank|betweenness|closeness|eigenvector|centrality|do trung gian|do trung tam|hub|k-core|louvain|modularity)(?!\w)'
# «cộng đồng / cụm» theo nghĩa mạng: thuộc / cùng / ở cộng đồng, cộng đồng nào / số mấy; KHÔNG phải «cộng đồng fan / người hâm mộ».
RE_CONG_DONG = re.compile(r'(?:(?<!\w)(?:thuoc|cung|o|trong|chung)\s+(?:mot\s+)?(?:cong dong|cum)(?!\s*(?:fan|nguoi ham mo|ham mo))|(?:cong dong|cum)\s+(?:nao|so|may|gi|cua|#))(?!\w)')
RE_CUNG_CONG_DONG = re.compile(r'(?<!\w)(?:cung|chung)\s+(?:mot\s+)?(?:cong dong|cum)(?!\w)')
# câu có / không về vai trò mạng («X có phải hub / cầu nối / ngoại vi không»)
RE_VAI_TRO_CO_KHONG = re.compile(r'(?<!\w)(?:co phai|phai khong|la)\b.{0,40}?(?<!\w)(hub|cau noi|nut ket noi|ngoai vi|trung tam)(?!\w)')
# câu bị động «chịu / bị ảnh hưởng nhiều nhất», «lấy cảm hứng … nhất»: hỏi người NHẬN ảnh hưởng, không phải xếp hạng ảnh hưởng → không vào đây
RE_BI_DONG_AH = re.compile(r'(?<!\w)(?:chiu|bi|duoc)\s+(?:nhieu\s+)?anh huong|lay cam hung|lay hung')
RE_CONG_DONG_TAP = re.compile(r'(?<!\w)(?:bao nhieu|may|cac|nhung|tong quan)\s+(?:cong dong|cum)|(?:cong dong|cum)\s+(?:nao|gi)\s+(?:lon|dong|nhieu)\s*nhat'
                              r'|(?:cong dong|cum)\s+(?:lon|dong)\s+nhat|cau truc cong dong')
RE_VAI_TRO = re.compile(r'(?<!\w)(?:vai tro|vi tri|vi the|tam quan trong|muc do quan trong|chi so mang|tam anh huong|muc (?:do )?anh huong'
                        r'|anh huong (?:the nao|ra sao|lon khong|co lon|den dau|bao nhieu)|co phai (?:la )?(?:mot )?cau noi|la cau noi|cau noi khong'
                        r'|quan trong (?:the nao|ra sao|khong|nhu the nao))(?!\w)')
RE_TOP = {'anh_huong': re.compile(r'(?:co |tam |muc )?anh huong (?:lon |manh |nhieu |rong )?nhat'),
          'cau_noi': re.compile(r'(?<!\w)(?:cau noi|betweenness|do trung gian)(?!\w)'),
          'trung_tam': re.compile(r'(?:trung tam|quan trong|noi bat|then chot) nhat|(?<!\w)(?:pagerank|page rank|centrality|eigenvector|hub)(?!\w)'),
          'nhieu_quan_he': re.compile(r'nhieu (?:quan he|ket noi|lien ket|moi quan he) nhat')}
RE_THONG_KE = re.compile(r'mang (?:nay |luoi )?(?:co )?(?:bao nhieu|may) (?:nut|nguoi|canh|quan he|thuc the)|the gioi nho|small world|modularity'
                         r'|mat do (?:cua )?mang|(?:do dai|khoang cach) (?:duong di )?trung binh')


def _k(q):
    return re.sub(r'\s+', ' ', DLG.strip_accents((q or '').lower())).strip()


def _ten(i):
    return DLG.orig(D['node'][i]['name']) if i in D['node'] else str(i)


def _ten_cd(c):
    """Tên cộng đồng: tiêu đề báo cáo (hoặc tên tự động), thể loại tiếng Anh trong tên đổi sang nhãn Việt."""
    b = data()['bao_cao'].get(c['id']) or {}
    t = b.get('tieu_de') or c.get('ten') or ''
    head, sep, rest = t.partition(' – ')
    return f'{DOM.nhan_the_loai(head) if DOM.INTL else head}{sep}{rest}'


def _nguoi(text, st):
    """Thực thể người / nhóm câu nhắc tới: tên nêu rõ, nếu không có thì đại từ → người đang được nói tới (đầu ngăn xếp trọng tâm)."""
    from app.nlu import name_recognizer as NR
    from app.nlu import question_frame as QF
    named = [i for i in NR.named_ids(text) if i in D['node']]
    ids = [i for i in named if D['node'][i].get('type') in ('NGUOI', 'NHOM_NHAC')]
    if len(ids) >= 2:
        return None, 'nhieu_ten'   # câu nêu hai người trở lên (đường nối, so sánh): không phải câu chỉ số của một nút
    if ids:
        return ids[0], 'ten'
    if named:
        return None, 'ten_khac'    # chỉ nêu thể loại / hãng …: câu xếp hạng trong phạm vi đó, không phải toàn mạng
    if QF.pronoun_span(text):
        stack = [it for it in (st or {}).get('focus_stack') or [] if D['node'].get(it['node_id'], {}).get('type') in ('NGUOI', 'NHOM_NHAC')]
        if stack:
            return max(stack, key=lambda it: (it.get('do_noi_bat') or 0, it.get('luot_dung_cuoi') or 0))['node_id'], 'dai_tu'
        return None, 'dai_tu_thieu'
    return None, None


def classify(text, st=None):
    """(loại câu, id thực thể) hoặc (None, None). Loại: cong_dong_cua | vai_tro_cua | top:<chi_so> | cac_cong_dong | thong_ke."""
    k = _k(text)
    if not k or re.search(r'mang xa hoi|truc tuyen|online', k):   # «trên mạng xã hội / trực tuyến» không phải mạng quan hệ
        return None, None
    net = bool(re.search(_NET, k)) or bool(re.search(_NET_TERM, k))
    x, how = _nguoi(text, st)
    if how == 'nhieu_ten':
        # hai người «có cùng cộng đồng không»: so cộng đồng mạng của hai nút (câu đường nối / so sánh khác vẫn đi luồng thường)
        return ('cung_cong_dong', None) if RE_CUNG_CONG_DONG.search(k) else (None, None)
    bare = how is None or (how == 'ten_khac' and net)   # câu không nhắc tới ai (hoặc chỉ nêu tên khác nhưng hỏi rõ «trong mạng»)
    if RE_THONG_KE.search(k) and bare:
        return 'thong_ke', None
    if RE_CONG_DONG_TAP.search(k) and bare and not RE_TOP['cau_noi'].search(k):   # «ai là cầu nối giữa các cộng đồng» hỏi người
        return 'cac_cong_dong', None
    if RE_CONG_DONG.search(k) and x:
        return 'cong_dong_cua', x
    # mọi nhánh nêu tên một người đều cần từ chỉ mạng rõ («vai trò» / «vị trí» một mình là vai trò trong nhóm, album …)
    if x and RE_VAI_TRO_CO_KHONG.search(k) and (net or re.search(r'(?<!\w)(?:hub|cau noi|nut ket noi|ngoai vi)(?!\w)', k)):
        return 'vai_tro_co_khong', x
    if x and RE_VAI_TRO.search(k) and (net or re.search(r'cau noi|chi so mang', k)):
        return 'vai_tro_cua', x
    if x and net and re.search(r'anh huong|trung tam|quan trong|cau noi|vai tro|vi tri|xep hang|hang may|dung thu', k):
        return 'vai_tro_cua', x
    if bare and not RE_BI_DONG_AH.search(k) and not re.search(r'(?:the loai|dong nhac|hang dia|hang|cong ty|bai hat|bai|album|nam) nao', k):
        for key in ('cau_noi', 'anh_huong', 'trung_tam', 'nhieu_quan_he'):
            if RE_TOP[key].search(k) and (net or key in ('anh_huong', 'cau_noi') or re.search(r'^ai |nghe si nao|nguoi nao|nhom nao', k)):
                return 'top:' + key, None
    return None, None


# ---- trả lời ----
def _ket_qua(text, ids=(), so=None, co=True, the=None):
    return {'tra_loi': text, 'cong_cu': 'mang', 'mau': True, 'via': 'phan_tich_mang', 'dap_an': {'co': co, 'ids': list(ids), 'so': so if so is not None else len(ids)},
            'thuc_the': [{'id': i, 'name': _ten(i)} for i in (the or [])]}


def cong_dong_cua(x):
    d = data()
    n = d['sna']['node'].get(x)
    if not n or n.get('cong_dong') is None:
        return _thieu_chi_so(x)
    c = d['cd'].get(n['cong_dong']) or {'id': n['cong_dong'], 'so_node': '?', 'dong_nhac': [], 'pagerank_cao': []}
    the_loai = ', '.join(DOM.nhan_the_loai(g) for g in (c.get('dong_nhac') or [])[:3])
    head = f'{_ten(x)} thuộc cộng đồng #{c["id"]} «{_ten_cd(c)}» ({c.get("so_node")} người / nhóm' + (f'; thể loại chính: {the_loai}' if the_loai else '') + ').'
    pos = []
    if n.get('hang_cong_dong'):
        pos.append(f'xếp hạng {n["hang_cong_dong"]} trong cộng đồng theo PageRank')
    if n.get('hat_nhan_cum'):
        pos.append('nằm trong nhóm hạt nhân (k-core) của cộng đồng')
    if n.get('vai_tro_mang'):
        pos.append(f'vai trò: {n["vai_tro_mang"]} ({VAI_TRO_GIAI_THICH.get(n["vai_tro_mang"], "")})'.replace(' ()', ''))
    top = [i for i in c.get('pagerank_cao') or [] if i in D['node']][:5]
    text = head + ('\n' + f'Trong cộng đồng này {_ten(x)} ' + '; '.join(pos) + '.' if pos else '')
    if top:
        text += '\nNhững người / nhóm trung tâm nhất của cộng đồng:\n' + '\n'.join('   • ' + _ten(i) for i in top)
    tom = (d['bao_cao'].get(c['id']) or {}).get('tom_tat')
    if tom:
        text += '\n' + tom
    return _ket_qua(text, ids=top, so=1, the=[x])


def vai_tro_cua(x):
    d = data()
    n = d['sna']['node'].get(x)
    if not n:
        return _thieu_chi_so(x)
    total = len(d['sna']['node'])
    h = d['hang']
    vt = n.get('vai_tro_mang')
    lines = [f'Mức ảnh hưởng (PageRank ảnh hưởng): hạng {h["pagerank_anh_huong"].get(x)}/{total}',
             f'Độ trung tâm (PageRank): hạng {h["pagerank"].get(x)}/{total}',
             f'Vai trò cầu nối (betweenness): hạng {h["betweenness"].get(x)}/{total}',
             f'Quan hệ trực tiếp với {n.get("bac_nguoi", 0)} người / nhóm']
    c = d['cd'].get(n.get('cong_dong'))
    if c:
        lines.append(f'Thuộc cộng đồng #{c["id"]} «{_ten_cd(c)}»' + (f', hạng {n["hang_cong_dong"]} trong cộng đồng' if n.get('hang_cong_dong') else ''))
    so_cd = (d['vai_tro'].get(x) or {}).get('so_cong_dong_lang_gieng')
    if so_cd:
        lines.append(f'Có quan hệ với người thuộc {so_cd} cộng đồng (hệ số tham gia {n.get("he_so_tham_gia")})')
    head = f'Vai trò của {_ten(x)} trong mạng: {vt} – {VAI_TRO_GIAI_THICH.get(vt, "")}.' if vt else f'Chỉ số mạng của {_ten(x)}:'
    return _ket_qua(head + '\n' + '\n'.join('   • ' + l for l in lines), so=1, the=[x])


def top(key, n=None):
    d = data()
    f, nhan, cach = CHI_SO[key]
    nodes = d['sna']['node']
    order = [i for i in sorted(nodes, key=lambda i: -(nodes[i].get(f) or 0)) if i in D['node']][:n or TOP_N]
    if not order:
        return _ket_qua('Mình chưa có số liệu phân tích mạng.', co=False)
    lines = []
    for k_, i in enumerate(order, 1):
        n = nodes[i]
        extra = n.get('vai_tro_mang') or ''
        if key == 'cau_noi':
            so_cd = (d['vai_tro'].get(i) or {}).get('so_cong_dong_lang_gieng')
            extra = f'nối tới {so_cd} cộng đồng' if so_cd else extra
        lines.append(f'{k_}. {_ten(i)}' + (f' ({extra})' if extra else ''))
    text = f'Những người / nhóm {nhan} trong mạng ({cach}):\n' + '\n'.join('   • ' + l for l in lines)
    if key == 'cau_noi' and d['lien_cum']:
        text += '\nCác cặp cộng đồng nối với nhau nhiều nhất:\n' + '\n'.join('   • ' + _de_viet(l) for l in d['lien_cum'][:3])
    return _ket_qua(text, ids=order, so=len(order))


def _de_viet(line):
    return re.sub(r'«([^»–]+?)( – [^»]*)?»', lambda m: f'«{DOM.nhan_the_loai(m.group(1).strip()) if DOM.INTL else m.group(1)}{m.group(2) or ""}»', line)


def cac_cong_dong():
    d = data()
    cs = sorted(d['sna'].get('cong_dong') or [], key=lambda c: -(c.get('so_node') or 0))
    if not cs:
        return _ket_qua('Mình chưa có số liệu cộng đồng của mạng.', co=False)
    lines = [f'#{c["id"]} «{_ten_cd(c)}»: {c.get("so_node")} người / nhóm' for c in cs[:8]]
    text = (f'Mạng quan hệ người – người chia thành {len(cs)} cộng đồng (thuật toán Louvain, modularity Q = {d["sna"].get("Q")}). '
            f'Các cộng đồng lớn nhất:\n' + '\n'.join('   • ' + l for l in lines))
    return _ket_qua(text, so=len(cs))


def thong_ke():
    d = data()
    s = d['sna']
    tg = s.get('the_gioi_nho') or []
    lines = [f'{s.get("so_nguoi_co_canh") or len(s.get("node") or {})} người / nhóm có quan hệ người – người', f'{len(s.get("cong_dong") or [])} cộng đồng (modularity Q = {s.get("Q")})',
             f'lõi k-core lớn nhất k = {s.get("k_max")} ({s.get("so_hat_nhan")} nút)']
    for r in tg if isinstance(tg, list) else []:
        if isinstance(r, dict) and r.get('graph') == 'nguoi':
            lines.append(f'mạng người – người: độ dài đường đi trung bình L = {r.get("L")}, hệ số phân cụm C = {r.get("C")}, '
                         f'σ (so với mạng giữ bậc) = {r.get("sigma_giu_bac")}, ω = {r.get("omega")} → có tính thế giới nhỏ' if r.get('sigma_giu_bac') and float(r['sigma_giu_bac']) > 1
                         else f'mạng người – người: L = {r.get("L")}, C = {r.get("C")}')
    return _ket_qua('Số liệu mạng hiện có:\n' + '\n'.join('   • ' + l for l in lines), so=None)


def vai_tro_co_khong(x, text):
    """«X có phải (là) hub / cầu nối / ngoại vi … không»: Có / Không theo vai_tro_mang, kèm chỉ số như vai_tro_cua."""
    n = data()['sna']['node'].get(x) or {}
    vt = n.get('vai_tro_mang') or ''
    hoi = RE_VAI_TRO_CO_KHONG.search(_k(text)).group(1)
    khop = {'hub': 'hub' in vt, 'cau noi': vt in ('nút kết nối', 'hub kết nối'), 'nut ket noi': vt in ('nút kết nối', 'hub kết nối'),
            'ngoai vi': vt == 'ngoại vi', 'trung tam': vt.startswith('hub')}.get(hoi, False)
    r = vai_tro_cua(x)
    if n:
        r['tra_loi'] = ('Có. ' if khop else 'Không. ') + r['tra_loi']
        r['dap_an']['co'] = khop
    return r


def cung_cong_dong(text):
    """Hai người có cùng cộng đồng mạng không: so cong_dong của hai nút."""
    from app.nlu import name_recognizer as NR
    ids = [i for i in NR.named_ids(text) if D['node'].get(i, {}).get('type') in ('NGUOI', 'NHOM_NHAC')][:2]
    d = data()
    cd = {i: (d['sna']['node'].get(i) or {}).get('cong_dong') for i in ids}
    thieu = [i for i in ids if cd[i] is None]
    if len(ids) < 2 or thieu:
        return _ket_qua('Mình chưa có chỉ số mạng của ' + ', '.join(_ten(i) for i in thieu or ids) + ', nên chưa so được cộng đồng.', co=False, the=ids)
    a, b = ids
    ten = lambda c: f'#{c} «{_ten_cd(d["cd"].get(c) or {"id": c})}»'
    if cd[a] == cd[b]:
        return _ket_qua(f'Có. {_ten(a)} và {_ten(b)} cùng thuộc cộng đồng {ten(cd[a])}.', ids=ids, so=1, the=ids)
    return _ket_qua(f'Không. {_ten(a)} thuộc cộng đồng {ten(cd[a])}, còn {_ten(b)} thuộc cộng đồng {ten(cd[b])}.', co=False, the=ids)


def _so_top(text):
    m = re.search(r'(?<!\w)top\s*(\d{1,2})(?!\d)|(?<!\w)(\d{1,2})\s+(?:nghe si|nguoi|nhom|ten)(?!\w)', _k(text))
    return int(m.group(1) or m.group(2)) if m else None


def answer(text, st=None):
    """Câu trả lời cho câu phân tích mạng, hoặc None."""
    loai, x = classify(text, st)
    if not loai:
        return None
    if loai == 'cong_dong_cua':
        return cong_dong_cua(x)
    if loai == 'cung_cong_dong':
        return cung_cong_dong(text)
    if loai == 'vai_tro_co_khong':
        return vai_tro_co_khong(x, text)
    if loai == 'vai_tro_cua':
        return vai_tro_cua(x)
    if loai.startswith('top:'):
        return top(loai[4:], _so_top(text))
    if loai == 'cac_cong_dong':
        return cac_cong_dong()
    if loai == 'thong_ke':
        return thong_ke()
    return None
