"""Phân định tên sát điểm (top1 ≈ top2) bằng bằng chứng chung TRƯỚC khi hỏi lại – luồng riêng, chỉ app quốc tế.

Gọi từ đúng một chỗ: pipeline._one_turn, ngay trước câu hỏi lại «Bạn đang hỏi về ai trong số này?» (ô mo_ho của khung),
khi bat() đúng (DOM.INTL và INTL_SAT_DIEM khác '0'; mặc định BẬT cho intl). Tắt cờ → pipeline đi y như cũ.

Thứ tự bằng chứng (chỉ chọn khi bằng chứng QUYẾT ĐỊNH – đúng một ứng viên còn lại; còn hoà thì trả None để giữ hỏi lại):
  0. lọc cứng: bỏ ứng viên đang chiếm ô kia của cùng khung (subject khi điền object), bỏ ứng viên lệch loại với điều được hỏi
     (frame_check._type_ok, danh từ loại ngay trước tên «nhóm X», «ca sĩ X») hoặc lệch giới với từ xưng hô ngay trước tên
     («cô X», «anh X»); lọc mà hết ứng viên thì bỏ lọc đó.
  a. tiêu điểm hội thoại: ứng viên là chủ thể / đối tượng được hỏi ở lượt gần nhất, rồi là đáp án vừa trả lời, rồi là mục của
     danh sách vừa hiện (focus_stack, chỉ 2 lượt gần nhất) – bậc cao nhất có đúng một ứng viên thì chọn.
  b. khớp vai với khung: khoá quan hệ / thuộc tính được hỏi – giữ ứng viên CÓ cạnh (đúng chiều khi khoá có hướng và biết vế hỏi)
     hoặc cột hồ sơ của khoá đó, bỏ ứng viên không có gì; ô object có subject → ưu tiên ứng viên nối TRỰC TIẾP với subject.
  c. chất lượng nguồn tên: tên gõ trùng ĐỦ tên chính / tên khác lấy từ chính trang nghệ sĩ (ten_khac_intl.json → aliases)
     hoặc là chữ đầu của tên đầy đủ (gõ HOA) thắng khớp một phần (một từ của tên, họ).
  d. độ nổi bật: chỉ khi bậc ứng viên đầu ≥ 3 × ứng viên thứ hai trong số CÒN LẠI (đúng luật 3× sẵn có, không hạ ngưỡng).
Đường quyết định ghi vào rule_trace (mã X.sat_diem) và trả về để pipeline ghi vết.
"""
import os
import re

from app import domain as DOM
from app.core import dialogue as DLG

D = DLG.D
PERSON = ('NGUOI', 'NHOM_NHAC')
TI_NOI_BAT = 3          # luật 3× của name_recognizer._mention / question_frame.typed_choice – không hạ
LUOT_TIEU_DIEM = 2      # chỉ xét tiêu điểm của 2 lượt gần nhất
_FEMALE = {'cô', 'chị', 'bà', 'nàng', 'nữ'}
_MALE = {'anh', 'ông', 'chú', 'chàng', 'cậu'}


def bat():
    return bool(DOM.INTL) and os.environ.get('INTL_SAT_DIEM', '1') != '0'


def _keep(cands, pred):
    """Lọc mà không làm rỗng: không ai qua thì giữ nguyên (lọc đó không có sức phân định)."""
    out = [i for i in cands if pred(i)]
    return out or list(cands)


def _span_of(cands, text):
    from app.nlu import name_recognizer as NR
    for m in NR.recognize(text or ''):
        if set(i for i, _ in m['ids']) & set(cands):
            return m['span']
    return None


def _gender_cue(span, text):
    k = (text or '').lower().find((span or '').lower())
    if k <= 0:
        return None
    w = re.findall(r'\w+', text[:k].lower())
    if not w:
        return None
    return 'nu' if w[-1] in _FEMALE else 'nam' if w[-1] in _MALE else None


# ---------- b. khớp vai: ứng viên có dữ liệu của khoá được hỏi ----------
def _has_data(i, x, slot):
    """Số bằng chứng (cạnh + cột hồ sơ) của khoá được hỏi trên ứng viên i; None khi khung không có khoá để xét."""
    from app.nlu import relation_catalog as CAT
    rel = x.get('relation')
    if not rel or rel in ('gioi_thieu', 'ngoai_danh_muc', 'tieu_su', 'noi_bat', 'nghe'):
        return None
    tt = (D.get('TT') or {}).get(i) or {}
    if rel in DLG.TT_YN:
        cols = DLG.TT_YN[rel][1] or [rel]
        n = sum(1 for c in cols if tt.get(c))
        if rel == 'ngay_sinh' and not n and re.search(r'\(\D*\d{4}', D['node'][i].get('name') or ''):
            n = 1
        par = CAT.COT_HOI.get(rel)          # cột hồ sơ của một khoá quan hệ (vo_chong → gia_dinh): cạnh của khoá cha cũng tính
        if par:
            n += _edges(i, CAT.CATALOG[par[0]], None)
        return n
    base = CAT.base_key(rel)
    e = CAT.CATALOG.get(base) if base else None
    if not e:
        return None
    side = None
    if e.get('doi_xung') is not True and slot == 'subject' and x.get('an_so') in ('nguon', 'dich'):
        side = '>' if x['an_so'] == 'dich' else '<'     # hỏi vế đích → ứng viên đứng ở vế nguồn (đầu cạnh)
    n = _edges(i, e, side)
    n += sum(1 for t in e.get('thuoc_tinh_bo_sung') or () if tt.get(t['cot']))
    return n


def _edges(i, e, side):
    types = list(e.get('loai_canh') or [])
    if not types:
        return 0
    pat = '(a)-[r]->()' if side == '>' else '(a)<-[r]-()' if side == '<' else '(a)-[r]-()'
    rs = D['q'](f"MATCH {pat} WHERE a.node_id = $i AND type(r) IN $t AND coalesce(r.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' RETURN count(r) AS c",
                i=i, t=types) or []
    return int(rs[0]['c']) if rs else 0


def _direct(a, b):
    return bool(D['q']("MATCH (x:Entity {node_id:$a})-[e]-(y:Entity {node_id:$b}) WHERE NOT type(e) IN ['THUOC_CONG_DONG', 'THUOC_DONG_NHAC'] "
                       "AND coalesce(e.trang_thai_duyet, 'chap_nhan') = 'chap_nhan' RETURN 1 LIMIT 1", a=a, b=b))


# ---------- c. chất lượng nguồn tên ----------
def _norm(s):
    return DLG.strip_accents(DLG.canon(DLG.orig(s or '')))


def _alias_class(i, span):
    """2 = tên gõ trùng đủ tên chính / tên khác của chính trang / chữ đầu tên đầy đủ (gõ HOA); 1 = khớp một phần; 0 = không."""
    n = D['node'][i]
    s = _norm(span)
    if not s:
        return 0
    main = _norm(re.sub(r'\s*\([^)]*\)\s*$', '', n.get('name') or ''))
    names = [main] + [_norm(a) for a in n.get('aliases') or []]
    if s in names:
        return 2
    if span.strip().isupper() and len(span.strip()) >= 2:
        ws = [w for w in re.findall(r'[a-z0-9]+', main) if w not in DLG.EN_FUNCTION]
        if 2 <= len(ws) <= 4 and ''.join(w[0] for w in ws) == s.replace(' ', ''):
            return 2
    if any(f' {s} ' in f' {x} ' for x in names):
        # đợt O (cờ INTL_TEN_CHINH): khớp một phần chỉ qua TÊN KHÁC (bí danh «Tim Mosley» của Timbaland) yếu hơn khớp một phần TÊN CHÍNH
        # (Tim McGraw, Tim Curry): người ta gọi tắt theo tên chính
        if os.environ.get('INTL_TEN_CHINH', '1') != '0' and f' {s} ' not in f' {main} ':
            return 0.5
        return 1
    return 0


def phan_dinh(x, slot, text, st):
    """→ (id hoặc None, đường quyết định). None = còn hoà, giữ câu hỏi lại như cũ."""
    from app.nlu import frame_check as FC
    from app.nlu import question_frame as QF
    from app.nlu import name_recognizer as NR
    cands = [i for i in dict.fromkeys(x.get('mo_ho') or []) if i in D['node']]
    path = {'ung_vien': list(cands), 'o': slot, 'buoc': []}
    if len(cands) < 2:
        return None, path
    span = _span_of(cands, text) or ''
    path['ten'] = span

    def step(code, before, after, note=None):
        path['buoc'].append({'b': code, 'con': list(after), **({'ghi': note} if note else {})})
        return after

    # ô subject / object đang giữ CHÍNH một ứng viên của tên mơ hồ mà câu không có đại từ: đó là cách đọc tạm của cùng cụm tên
    # (kế thừa / LLM đoán), không phải một thực thể khác → phân định cho ô subject, bỏ cách đọc tạm ở ô kia
    tam = [o for o in ('subject', 'object') if x.get(o) in cands]
    if tam and not QF.pronoun_span(text or ''):
        slot = path['o'] = 'subject'
        path['bo_tam'] = tam
    # 0. lọc cứng: ô kia (thực thể KHÁC đã chiếm ô subject khi điền object), loại, giới
    other = x.get('subject') if slot == 'object' else None
    if other:
        cands = step('0.o_kia', cands, _keep(cands, lambda i: i != other))
    ok = FC._type_ok(x, text)
    noun_t = QF.type_noun_before(span, text) if span else None
    if ok or noun_t:
        cands = step('0.loai', cands, _keep(cands, lambda i: (not ok or ok(D['node'][i].get('type'))) and (not noun_t or D['node'][i].get('type') in noun_t)))
    g = _gender_cue(span, text) if span else None
    if g:
        opp = 'nam' if g == 'nu' else 'nu'
        cands = step('0.gioi', cands, _keep(cands, lambda i: DLG.NCTX.GENDER.get(i) != opp), g)
    if span and os.environ.get('INTL_TEN_CHINH', '1') != '0':
        # đợt O: ứng viên chỉ khớp MỘT PHẦN qua bí danh («Tim» ⊂ «Tim Mosley» của Timbaland) bị loại khi có ứng viên khớp một phần TÊN
        # CHÍNH (Tim McGraw, Tim Curry): lọc chất lượng khớp tên, trước mọi bằng chứng ngữ cảnh (tiêu điểm, danh sách vừa hiện, độ nổi)
        cls0 = {i: _alias_class(i, span) for i in cands}
        if any(v == 1 for v in cls0.values()) and any(v == 0.5 for v in cls0.values()):
            cands = step('0.ten_chinh', cands, [i for i in cands if cls0[i] >= 1])
    if len(cands) == 1:
        return _done(cands[0], path, '0')

    # a. tiêu điểm hội thoại
    now = st.get('luot_so') or 0
    stack = [it for it in st.get('focus_stack') or [] if it.get('node_id') in cands and now - (it.get('luot_dung_cuoi') or 0) <= LUOT_TIEU_DIEM
             and (it.get('luot_dung_cuoi') or 0) < now]
    for tier, srcs in (('neo', ('neo_cau_hoi',)), ('dap_an', ('cau_tra_loi', 'gia_tri')), ('danh_sach', ('danh_sach_hien_thi',))):
        hit = list(dict.fromkeys(it['node_id'] for it in stack if it.get('nguon') in srcs))
        if hit:
            step('a.' + tier, cands, hit)
            if len(hit) == 1:
                return _done(hit[0], path, 'a.' + tier)
            break           # bậc cao nhất có ≥ 2 ứng viên: tiêu điểm không phân định, xét tiếp trên toàn bộ ứng viên

    # b. khớp vai với khung
    data = {i: _has_data(i, x, slot) for i in cands}
    if all(v is not None for v in data.values()):
        has = [i for i in cands if data[i] > 0]
        step('b.du_lieu', cands, has or cands, ','.join(f'{i}:{data[i]}' for i in cands))
        if has:
            cands = has
            if len(cands) == 1:
                return _done(cands[0], path, 'b.du_lieu')
    if slot == 'object' and x.get('subject') in D['node']:
        lk = [i for i in cands if _direct(x['subject'], i)]
        if lk:
            step('b.noi_truc_tiep', cands, lk)
            if len(lk) == 1:
                return _done(lk[0], path, 'b.noi_truc_tiep')

    path['con_lai'] = list(cands)   # ứng viên còn lại sau lọc cứng + khớp vai: câu hỏi lại chỉ liệt kê những người này
    # c. chất lượng nguồn tên
    if span:
        cls = {i: _alias_class(i, span) for i in cands}
        best = max(cls.values())
        top = [i for i in cands if cls[i] == best]
        step('c.ten', cands, top, ','.join(f'{i}:{cls[i]}' for i in cands))
        if best == 2 and len(top) == 1:
            return _done(top[0], path, 'c.ten')

    # d. độ nổi bật – luật 3× trên ứng viên còn lại
    deg = sorted(((NR._degree(i), i) for i in cands), reverse=True)
    step('d.bac', cands, cands, ','.join(f'{i}:{b}' for b, i in deg))
    if len(deg) >= 2 and deg[0][0] >= TI_NOI_BAT * max(1, deg[1][0]):
        return _done(deg[0][1], path, 'd.bac')
    path['ket'] = 'hoi_lai'
    _hit(path, None)
    return None, path


def _done(i, path, why):
    path['ket'], path['chon'] = why, i
    _hit(path, i)
    return i, path


def _hit(path, i):
    from app.nlu import rule_trace as RT
    RT.hit('X.sat_diem', path.get('o'), note=f"{path.get('ten')}→{i or 'hoi_lai'} [{path.get('ket')}] " + ' | '.join(
        f"{b['b']}:{len(b['con'])}" + (f"({b['ghi']})" if b.get('ghi') else '') for b in path['buoc']))
