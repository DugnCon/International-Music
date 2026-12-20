import json
import os
import re
import time
from pathlib import Path

from app import domain as DOM
from app.core import dialogue as DLG
from app.generation import fact_sentences as FS

D = DLG.D
BUDGET_WRITE = int(os.environ.get('NGAN_SACH_VIET', '1500'))
MAX_TEXT = int(os.environ.get('TOI_DA_VAN_BAN', '600'))
SYS_WRITE = ('Bạn nối các CÂU DỮ KIỆN thành một đoạn văn tiếng Việt tự nhiên để trả lời câu hỏi. Luật:\n'
            '1. Giữ đủ mọi dữ kiện; không thêm tên, số, năm nào không có trong các câu.\n'
            "2. Xưng 'mình', gọi người dùng là 'bạn'; giọng thân thiện, ngắn gọn.\n"
            '3. Người nhắc lần đầu gọi tên đầy đủ, sau đó dùng cách gọi ở dòng XƯNG HÔ.\n'
            '4. Chỉ viết đoạn văn: không danh sách, không gạch đầu dòng, không tiêu đề.\n'
            '5. Không chào, không hỏi lại người dùng, không mời nghe thêm.\n'
            "6. Không nhắc 'dữ liệu', 'nguồn', 'đồ thị', 'thông tin được cung cấp'.\n"
            '7. Câu ghi «chưa có thông tin» thì giữ nguyên ý đó.\n'
            '8. Chỉ viết tiếng Việt, đủ dấu câu.')


def M():
    from app.core import pipeline
    return pipeline


def _log(rec):
    try:
        with open(Path(__file__).resolve().parent.parent.parent / 'logs' / 'ke_hoach.jsonl', 'a') as f:
            f.write(json.dumps({'t': time.strftime('%H:%M:%S'), **rec}, ensure_ascii=False, default=str) + '\n')
    except Exception:
        pass


def split_lists(tl):
    text_line = [d.strip() for d in (tl or '').splitlines() if d.strip()]
    text_, ds = [], []
    for k, s in enumerate(text_line):
        after = text_line[k + 1] if k + 1 < len(text_line) else ''
        if s.startswith(('•', '…')) or (s.endswith(':') and after.startswith('•')):
            ds.append(s)
        else:
            text_.append(s)
    return ' '.join(text_).strip(), '\n'.join(ds).strip()


def text_retrieval(x, q):
    from app.retrieval import text_retrieval as TR
    a = x.get('subject')
    if not a:
        return ''
    name_val = [DLG.orig(D['node'][a]['name'])] if a in D['node'] else []
    short = M()._short_name(a) if a in D['node'] else ''
    try:
        kq = TR.find(x.get('cau') or q, link=[a], k=3, name_val=name_val)
    except Exception:
        return ''
    out = []
    for _, passage, _ in kq:
        body = re.sub(r'^[^:()\n]{1,80}\([^)\n]{0,80}\):\s*', '', passage.get('text') or '')
        for c in re.split(r'(?<=[.!?])\s+', body):
            cb = DLG.strip_accents(c.lower())
            if any(DLG.strip_accents(t.lower()) in cb for t in name_val + ([short] if short and len(short) > 2 else [])) and c not in out:
                out.append(c.strip())
    text_ = ''
    for c in out:
        if len(text_) + len(c) + 1 > MAX_TEXT:
            break
        text_ = (text_ + ' ' + c).strip()
    return text_


def status_of(x, r_):
    done = (r_ or {}).get('dap_an') or {}
    if x.get('mo_ho'):
        return 'MO_HO'
    if x.get('relation') == 'ngoai_danh_muc':
        return 'NGOAI_DANH_MUC'
    tt = done.get('trang_thai') or (r_ or {}).get('trang_thai')
    if tt == 'KHONG_CO_BANG_CHUNG_NGUOC':
        return 'KHONG'
    if tt in ('CO', 'CHUA_GHI_NHAN'):
        return tt
    return 'CO' if done.get('co') is True or done.get('ids') or done.get('gia_tri') else 'CHUA_GHI_NHAN' if done.get('co') is False else 'CO'


INTRO_SECTION = {'Bài hát / album tiêu biểu': {'trinh_bay', 'sang_tac_bai', 'album'}, 'Hát cùng': {'hat_cung'}, 'Giải thưởng': {'giai'}, 'Cuộc thi': {'cuoc_thi'}}


def _section_keys(head):
    """Khoá danh mục của một khối giới thiệu (theo tiêu đề). Quốc tế: khối dựng từ FS.INTRO_INTL, tiêu đề có số đếm «(n)» / «– tiêu biểu»."""
    head = head.rstrip(': ').strip()
    if head in INTRO_SECTION:
        return INTRO_SECTION[head]
    if DOM.INTL:
        bare = lambda t: re.sub(r'\s*(?:\([^()]*\)|– tiêu biểu)', '', t).strip()
        return {k for k, _, t, _ in FS.INTRO_INTL if bare(t.format(n='')) == bare(head)}
    return set()


def asked_elsewhere(sub, k, subject):
    from app.nlu import relation_catalog as CAT
    keys, cols = set(), set()
    for j, y in enumerate(sub):
        if j == k or y.get('subject') != subject:
            continue
        for r in [y.get('relation'), y.get('catalog')] + list(y.get('hop_khoa') or []):
            if r:
                keys.add(CAT.base_key(r) or r)
                cols.add(r)
    return keys, cols


def trim_intro(lists, keys):
    blocks = [b for b in (lists or '').split('\n\n') if b.strip()]
    keep = [b for b in blocks if not _section_keys(b.split('\n')[0]) & keys]
    if len(keep) < len(blocks):
        from app.nlu import rule_trace as RT
        RT.hit('F.1', note=str(len(blocks) - len(keep)))
    return '\n\n'.join(keep)


def dedupe_blocks(blocks):
    seen, out = set(), []
    norm = lambda t: re.sub(r'\W+', ' ', DLG.canon(t.strip(' •'))).strip()
    for b in blocks:
        lines = []
        for ln in b.split('\n'):
            key = norm(ln)
            plain = key and not ln.lstrip().startswith('•') and not ln.rstrip().endswith(':')
            if plain and key in seen:
                continue
            if plain:
                seen.add(key)
            lines.append(ln)
        if any(ln.strip() for ln in lines):
            out.append('\n'.join(lines))
    return out


def intro_sentences(i, r_, skip=()):
    tt = (D.get('TT') or {}).get(i) or {}
    gt = {f: tt[f] for f in ('ten_khai_sinh', 'ngay_sinh', 'noi_sinh', 'nghe_nghiep', 'nam_hoat_dong') if tt.get(f) and f not in skip}
    sentence = M().profile_sentences(i, gt) if gt else ''
    if not sentence:
        sentence = split_lists((r_ or {}).get('tra_loi') or '')[0][:300]
    return sentence


def build_plan(sub, rs, q):
    plan = []
    for k_, (x, r_) in enumerate(zip(sub, rs)):
        r_ = r_ or {}
        tl = re.sub(r'\*\*', '', r_.get('tra_loi') or '').strip()
        origin = 'do_thi'
        gt = x['type'] == 'intro' or x.get('relation') == 'gioi_thieu'
        if gt and x.get('subject'):
            text_ = text_retrieval({**x, 'cau': f'tiểu sử {DLG.orig(D["node"][x["subject"]]["name"])}'}, q)
            keys_, cols_ = asked_elsewhere(sub, k_, x['subject'])
            sentence = (intro_sentences(x['subject'], r_, cols_) + (' ' + text_ if text_ else '')).strip()
            plan.append({'cau_con': x.get('cau'), 'trang_thai': 'CO', 'cau_chinh': sentence, 'danh_sach': trim_intro(FS.intro_lists(x['subject']), keys_),
                         'nguon': 'van_ban' if text_ else 'do_thi', 'gioi_thieu': True, 'chu_the': x['subject']})
            continue
        if not tl or r_.get('cong_cu') in ('khong_thay', 'loi'):
            text_ = text_retrieval(x, q)
            if text_:
                tl, origin = text_, 'van_ban'
            elif x.get('subject'):
                tl = FS.none(x.get('cum_hoi') or 'bạn hỏi', x['subject'])
        text_, ds = split_lists(tl)
        plan.append({'cau_con': x.get('cau'), 'trang_thai': status_of(x, r_), 'cau_chinh': text_, 'danh_sach': ds, 'nguon': origin,
                     'chu_the': x.get('subject'), 'nguyen_van': tl})
    return plan


def need_writer(plan):
    if any(p.get('gioi_thieu') for p in plan):
        return 'gioi_thieu'
    if sum(1 for p in plan if p['cau_chinh']) >= 2 and any(p['nguon'] == 'van_ban' for p in plan):
        return 'nhieu_y_co_van_ban'
    return None


def render(plan):
    out = []
    for p in plan:
        block = p.get('nguyen_van') or '\n'.join(x for x in (p['cau_chinh'], p['danh_sach']) if x)
        if block:
            out.append(block)
    return FS.finalize('\n\n'.join(dedupe_blocks(list(dict.fromkeys(out)))))


def write(q, plan, cid=None):
    ids = [p['chu_the'] for p in plan if p.get('chu_the') in D['node']]
    xh = [f'{M().name_of(i)}: {M()._address(i)}' for i in dict.fromkeys(ids)]
    sentence = [p['cau_chinh'] for p in plan if p['cau_chinh']]
    opening = f'Câu hỏi: {q}\nXƯNG HÔ: ' + '; '.join(xh) + '\nCÂU DỮ KIỆN:\n'
    retain, cat = [], []
    for c in sentence:
        if len(opening) + sum(len(x) + 3 for x in retain) + len(c) + 3 > BUDGET_WRITE:
            child = BUDGET_WRITE - len(opening) - sum(len(x) + 3 for x in retain) - 3
            if child > 80:
                retain.append(FS.clip(c, child))
            cat.append(c[:60])
            break
        retain.append(c)
    if cat:
        print('CẢNH BÁO ngân sách viết: cắt', len(cat), 'câu', flush=True)
    user = opening + '\n'.join(f'- {c}' for c in retain)
    msgs = [{'role': 'system', 'content': SYS_WRITE}, {'role': 'user', 'content': user}]
    tk = DLG.STEP_LLM.set('viet')
    try:
        out = D['ollama_chat'](msgs, 350, 0.2, None, None, 'viet_gon')
    except Exception as ex:
        out = ''
        _log({'cid': cid, 'loi_viet': str(ex)[:200]})
    finally:
        DLG.STEP_LLM.reset(tk)
    out = FS.prose_only(re.sub(r'\*\*', '', out or '')) if out else ''
    return out or ' '.join(retain), {'ky_tu': len(user), 'cat': cat}


def answer(sub, rs, q, cid=None, allow_writer=True):
    plan = build_plan(sub, rs, q)
    reason = need_writer(plan) if allow_writer else None
    meta = {}
    if reason:
        text_, meta = write(q, plan, cid)
        try:
            text_ = M().post_check(text_, q, [p['chu_the'] for p in plan if p.get('chu_the')], cid)
        except Exception:
            pass
        ds = '\n\n'.join(p['danh_sach'] for p in plan if p['danh_sach'])
        tl = FS.finalize((text_ + ('\n\n' + ds if ds else '')).strip())
    else:
        tl = render(plan)
    _log({'cid': cid, 'q': q, 'goi_viet': reason, 'ke_hoach': plan, **meta})
    return tl, reason, plan
