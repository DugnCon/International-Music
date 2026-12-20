import json
import os
import re
import zlib
from app.nlu import relation_meaning as RM
from . import tools as TOOLS
from . import schema as SCHEMA
from . import executor as EXEC
try:
    import mwparserfromhell as MW
except ImportError:
    MW = None
D = {}

def _intl_o():
    """Đợt O: luật hiển thị riêng app quốc tế (cờ INTL_TEN_VIET_CT, mặc định bật)."""
    from app import domain as DOM
    return bool(DOM.INTL) and os.environ.get('INTL_TEN_VIET_CT', '1') != '0'


def name_of(i):
    if i not in SCHEMA.LD['node']:
        return str(i)
    if SCHEMA.LD['node'][i].get('type') == 'DONG_NHAC' and _intl_o():
        # thể loại hiển thị bằng nhãn Việt như mọi câu trả lời khác (dialogue.D['node'] đã qua domain.ten_hien_thi: «nhạc pop», «nhạc rock»);
        # SCHEMA.LD giữ tên Anh gốc để lọc / so khớp, chỉ đổi chữ khi viết câu trả lời
        from app.core import dialogue as DLG
        nd = DLG.D.get('node', {}).get(i)
        if nd and nd.get('name'):
            return DLG.orig(nd['name'])
    return SCHEMA.base_name(SCHEMA.LD['node'][i]['name'])

def unit(T):
    th = T.get('them') or {}
    if th.get('nghe'):
        return SCHEMA.JOB.get(th['nghe'], 'người')
    return SCHEMA.TYPE.get(th.get('loai'), 'mục')
NAME_MEANING = {'dong_nhac': 'thuộc dòng nhạc', 'nhom': 'là thành viên / có thành viên', 'cong_ty': 'trực thuộc / ký hợp đồng / công tác tại', 'tac_gia': 'hát bài của', 'viet_cho': 'viết bài cho', 'hat_cung': 'từng hát cùng', 'cuoc_thi': 'tham gia / đạt giải cuộc thi', 'giai': 'đoạt / được đề cử / đạt giải'}
NAME_MEANING_REVERSE = {'cong_ty': 'nghệ sĩ trực thuộc / ký hợp đồng / công tác', 'giai': 'người đoạt / được đề cử / đạt giải', 'cuoc_thi': 'người tham gia / đạt giải'}

def verb(yn, direction):
    if len({x for x, _ in RM.MEANING[yn][1]}) > 1 and yn in NAME_MEANING:
        return NAME_MEANING[yn] if direction != '<' else 'có ' + NAME_MEANING_REVERSE.get(yn, NAME_MEANING[yn])
    t = RM.MEANING[yn][1][0]
    return RM.VERB.get((t[0], direction or (t[1] if t[1] != '~' else '~')), NAME_MEANING.get(yn, yn))

def understand(ct):
    p = []
    for b in ct:
        op = b['op']
        if op == 'tim_tat_ca':
            p.append('mọi ' + (SCHEMA.JOB.get(b.get('nghe')) or SCHEMA.TYPE.get(b['loai'], b['loai'])))
        elif op == 'loc_quan_he':
            u = ct[b['vao'][1]]
            p.append(f'{verb(b['y_nghia'], b.get('chieu'))} {(name_of(u['id']) if u['op'] == 'tim' else 'các mục ở bước ' + str(b['vao'][1]))}')
        elif op == 'loc_canh_nam':
            from app.retrieval import catalog_query as CQ_
            p.append(f'{verb(b['y_nghia'], b.get('chieu'))} … ' + CQ_.bounds_text([(b['phep'], b['nam'])] + [tuple(x) for x in b.get('them_can') or []]))
        elif op == 'loc_thuoc_tinh':
            p.append(f'{SCHEMA.ATTRIBUTE[b['thuoc_tinh']][0]} { {'=': 'là', 'chua': 'có', '<': 'trước', '>': 'sau', '<=': 'đến', '>=': 'từ', 'co': 'có ghi'}[b['phep']]} {('còn' if b.get('gia_tri') is True else 'không còn' if b.get('gia_tri') is False else b.get('gia_tri', ''))}'.strip())
        elif op == 'loc_nghe':
            p.append('là ' + SCHEMA.JOB.get(b['nghe'], b['nghe']))
        elif op == 'dem':
            p.append('đếm')
        elif op == 'xep_hang':
            p.append(f'xếp theo {TOOLS.describe_key(b['khoa'])} ({('lớn nhất' if b.get('thu_tu', 'max') == 'max' else 'nhỏ nhất')})')
        elif op == 'hop' and ct[b['vao'][1]]['op'] == 'loc_quan_he':
            p.append('hoặc')
        elif op == 'bo':
            p.append(f'bỏ {name_of(ct[b['vao'][1]]['id'])}')
        elif op == 'lien_ket' and b.get('y_nghia'):
            origin = ct[b['vao'][0]]
            p.append((f'{name_of(origin['id'])} ' if origin['op'] == 'tim' else '') + verb(b['y_nghia'], b.get('chieu')) + ' …')
    return ' → '.join(p)

def _list(ids, k=12):
    ids = list(ids)
    return ', '.join((name_of(i) for i in ids[:k])) + (f' và {len(ids) - k} khác' if len(ids) > k else '')

def _answer_source(T):
    th = T.get('them') or {}
    if _intl_o():
        return ''   # đợt O: câu ghi nguồn chung (không phải dữ liệu) không đưa vào lời trò chuyện của app quốc tế
    if any((y == 'dong_nhac' for y, _ in th.get('loc', []))) or th.get('loai') == 'DONG_NHAC':
        return 'Thể loại của từng nghệ sĩ / nhóm lấy từ ô thể loại trong hộp thông tin Wikipedia của chính họ; người không ghi thể loại thì không được tính.'
    return ''
LABEL_COUNT = {'nhom': 'thành viên', 'hoc_tro': 'học trò', 'thay': 'thầy / huấn luyện viên', 'hat_cung': 'người hát cùng', 'viet_cho': 'người được viết bài', 'tac_gia': 'người viết bài', 'cong_ty': 'nghệ sĩ trực thuộc', 'giai': 'giải', 'cuoc_thi': 'cuộc thi'}

def write_count(r, ct):
    T = r['tap']
    th = T.get('them') or {}
    if th.get('y_nghia') and th.get('tu') and (len(th['tu']) == 1):
        label = LABEL_COUNT.get(th['y_nghia'], unit(T))
        m_g = re.search('(?i)(?:thành viên|người|ca sĩ|nghệ sĩ|học trò)\\s+(nữ|nam)(?!\\w)', D.get('_qs') or '')
        if m_g:
            from app.core import name_context as NCTX
            g = 'nu' if m_g.group(1).lower() == 'nữ' else 'nam'
            use_ = [i for i in T['ids'] if NCTX.GENDER.get(i) == g]
            clear_ = [i for i in T['ids'] if not NCTX.GENDER.get(i)]
            tl = f'{name_of(th['tu'][0])} có **{len(use_)} {label} {m_g.group(1).lower()}**' + (f': {_list(use_, 40)}' if use_ else '') + '.'
            if clear_:
                tl += f'\nCòn {len(clear_)} {label} chưa rõ giới tính: {_list(clear_, 20)}.'
            return (tl, [], use_[:12])
        return (f'{name_of(th['tu'][0])} có **{r['so']} {label}**: {_list(T['ids'], 40)}.', [], T['ids'][:12])
    return (f'Có **{r['so']} {unit(T)}** khớp. ' + _answer_source(T), [], T['ids'][:12])

def write_rank(r, ct):
    T, k = (r['tap'], r['khoa'])
    dv = unit(T)
    if not r['ds']:
        return (f'Không có {dv} nào khớp' + (f' (có {r['thieu']} {dv} khớp nhưng không ghi {TOOLS.describe_key(k)})' if r['thieu'] else '') + '.', [], [])
    text_line = []
    nam_canh = (T.get('them') or {}).get('nam_canh')
    if nam_canh:   # tập đã lọc theo năm trên cạnh: liệt kê cạnh kèm năm, với mọi khoá xếp
        # tập đã lọc theo năm trên cạnh: liệt kê kèm vế kia của cạnh và năm (đáp án là các cạnh, không chỉ tên)
        loc_ = '; '.join(v for _, v in (T.get('them') or {}).get('loc', [])[-1:])
        text_line.append(f'Có **{r['tong']} {dv}** khớp ({loc_})' + (f', {len(r['ds'])} mục nổi bật nhất:' if r['tong'] > len(r['ds']) else ':'))
        text_line += [f'• {name_of(i)}: ' + ', '.join(f'{name_of(j)} ({y})' for j, y in nam_canh.get(i, [])[:4]) for _, i, _ in r['ds']]
    elif k == 'muc_ket_noi':
        text_line.append(f'Có **{r['tong']} {dv}** khớp. Tiêu biểu nhất theo mức độ kết nối trong mạng quan hệ (không phải lượt nghe):')
        text_line += [f'• {name_of(i)}' for _, i, _ in r['ds']]
    elif not re.search('(?i)nhất|top|hàng đầu|đứng đầu', D.get('_qs', '')):
        text_line.append(f'Có **{r['tong']} {dv}** khớp, xếp theo {TOOLS.describe_key(k)}:')
        text_line.append(', '.join((f'{name_of(i)} ({v}{_add_rank(i, k)})' for v, i, _ in r['ds'])) + ('…' if r['tong'] > len(r['ds']) else '.'))
    else:
        v0, i0, ng0 = r['ds'][0]
        opening = 'nhiều nhất' if r['thu_tu'] == 'max' and k.startswith('so:') else 'ít nhất' if k.startswith('so:') else ('sớm nhất' if r['thu_tu'] == 'min' else 'muộn nhất') if 'nam' in k else 'lớn nhất' if r['thu_tu'] == 'max' else 'nhỏ nhất'
        text_line.append(f'Theo {TOOLS.describe_key(k)}, {opening}: **{name_of(i0)}** ({v0}{_add_rank(i0, k)}; nguồn: {ng0}).')
        if len(r['ds']) > 1:
            text_line.append('Tiếp theo: ' + '; '.join((f'{name_of(i)} ({v}{_add_rank(i, k)})' for v, i, _ in r['ds'][1:8])) + '.')
        text_line.append(f'Xét {r['tong']} {dv}' + (f'; {r['thieu']} {dv} không ghi {TOOLS.describe_key(k)} nên không được xếp.' if r['thieu'] else '.'))
    ng = _answer_source(T)
    if ng:
        text_line.append(ng)
    return ('\n'.join(text_line), [], [i for _, i, _ in r['ds']])

def _add_rank(i, keyname):
    if not keyname.startswith('so:cong_ty:<'):
        return ''
    is_direct = {j for j, _ in SCHEMA.neighbors(i, 'cong_ty', '<')}
    n = len({j for j, _ in SCHEMA.neighbors(i, 'hang_dia', '<') if j not in is_direct and SCHEMA.LD['node'].get(j, {}).get('type') in SCHEMA.TYPE_COUNT})
    return f' trực thuộc; ngoài ra {n} phát hành qua' if n else ' trực thuộc'

def _step_name(ct, j):
    b = ct[j]
    return name_of(b['id']) if b['op'] == 'tim' else None

def add_record_label(ct, kq):
    bs = [i for i, b in enumerate(ct) if b['op'] in ('loc_quan_he', 'lien_ket') and b.get('y_nghia') == 'cong_ty']
    if not bs or kq['kieu'] not in ('tap', 'so', 'xep'):
        return ''
    T = kq if kq['kieu'] == 'tap' else kq['tap']
    ct2 = [dict(b, y_nghia='hang_dia') if i in bs else dict(b) for i, b in enumerate(ct)]
    try:
        kq2 = EXEC.run(ct2)[0]
    except Exception:
        return ''
    T2 = kq2 if kq2['kieu'] == 'tap' else kq2.get('tap') or {'ids': []}
    other = [i for i in T2['ids'] if i not in set(T['ids'])]
    b = ct[bs[0]]
    if b['op'] == 'loc_quan_he':
        X = _step_name(ct, b['vao'][1]) or 'các công ty này'
        pv = f'Phạm vi: {unit(T)} trực thuộc / ký hợp đồng / công tác tại {X} (không tính nghệ sĩ chỉ phát hành sản phẩm qua hãng).'
        return pv + (f' Ngoài ra {len(other)} {unit(T)} khác phát hành sản phẩm qua {X}: {_list(sorted(other, key=lambda j: -(SCHEMA.LD['node'][j]['pr'] or 0)), 8)}.' if other else '')
    X = _step_name(ct, b['vao'][0]) if b.get('vao') else None
    X = X or (_list(b_word) if (b_word := (T.get('them') or {}).get('tu')) else 'mục này')
    if not other:
        return ''
    ds = _list(sorted(other, key=lambda j: -(SCHEMA.LD['node'][j]['pr'] or 0)), 8)
    if b.get('chieu') == '<':
        return f'Ngoài ra {len(other)} nghệ sĩ / nhóm khác phát hành sản phẩm qua {X} (chỉ phát hành, không phải trực thuộc): {ds}.'
    return f'Ngoài ra {X} phát hành sản phẩm qua hãng: {ds} (chỉ phát hành, không phải trực thuộc).'

def _value(v):
    return 'còn hoạt động' if v is True else 'đã ngừng hoạt động' if v is False else str(v)

def write_value(rs, ct):
    i = rs[0]['ds'][0][0] if rs[0]['ds'] else None
    text_line, has = ([f'**{name_of(i)}**'], False)
    for r in rs:
        for j, v in r['ds']:
            if v:
                has = True
                text_line.append(f'• {SCHEMA.ATTRIBUTE[r['thuoc_tinh']][0].capitalize()}: {_value(v[0])} (theo {v[1]}).')
    if not has:
        text_line.append('Dữ liệu chưa ghi ' + ', '.join((SCHEMA.ATTRIBUTE[r['thuoc_tinh']][0] for r in rs)) + ' của mục này.')
    else:
        missing = [SCHEMA.ATTRIBUTE[r['thuoc_tinh']][0] for r in rs if not any((v for _, v in r['ds']))]
        if missing:
            text_line.append('Chưa ghi: ' + ', '.join(missing) + '.')
    return ('\n'.join(text_line), [], [])
EDGE_LABEL = {'TRUC_THUOC': 'trực thuộc', 'THUOC_HANG_DIA': 'phát hành qua hãng', 'CONG_TAC_TAI': 'công tác tại', 'DOAT_GIAI': 'đoạt giải', 'DE_CU_GIAI': 'được đề cử', 'DAT_GIAI_CUOC_THI': 'đạt giải', 'THAM_GIA_CUOC_THI': 'tham gia', 'SONG_CA': 'song ca', 'HOP_CA': 'hợp ca (tiết mục nhiều người)', 'HOP_TAC': 'hợp tác biểu diễn với', 'SANG_TAC': 'sáng tác', 'SANG_TAC_BAI': 'sáng tác bài', 'TRINH_BAY': 'trình bày', 'BIEU_DIEN': 'biểu diễn'}
TT_TV = {'dang': 'đang là thành viên', 'da_roi': 'đã rời', 'khong_ro': 'nguồn không ghi rõ còn hay đã rời'}

def write_link(r, ct):
    th = r['them']
    word, yn, ch = (th['tu'], th['y_nghia'], th.get('chieu'))
    text_line = [f'**{_list(word)}**']
    if not r['ids']:
        text_line.append(f'Dữ liệu chưa ghi quan hệ «{RM.MEANING[yn][0].split(';')[0]}» của mục này.')
    else:
        dt = RM.VERB.get((RM.MEANING[yn][1][0][0], ch or '>'), '')
        for j in r['ids'][:15]:
            es = th['nguon_canh'].get(j) or []
            aux = [TT_TV[e['tt']] for e in es if e.get('tt') in TT_TV]
            if len(set((t for t, _ in RM.MEANING[yn][1]))) > 1:
                aux += ['hợp ca (tiết mục nhiều người)' if RM.is_group_number(t, e.get('hf')) else EDGE_LABEL.get(t, t) for e in es for t in [e.get('rel')] if t]
            aux += [RM.RANK[e['th']] for e in es if e.get('th') in RM.RANK]
            text_line.append(f'• {name_of(j)}' + (f' ({', '.join(dict.fromkeys(aux))})' if aux else ''))
        if len(r['ids']) > 15:
            text_line.append(f'và {len(r['ids']) - 15} mục khác.')
        text_line.insert(1, f'{dt.capitalize() or 'Quan hệ'}:')
    if yn == 'nhom' and ch == '<' and (len(word) == 1):
        k = SCHEMA.LD['node'][word[0]].get('khac') or {}
        show = k.get('thành viên hiện tại') or ''
        old = (SCHEMA.LD['node'][word[0]]['tt'] or {}).get('thanh_vien_cu') or k.get('thành viên cũ') or ''
        if show or (old and 'xem danh sách' not in old):
            text_line.append(f'Theo hộp thông tin trang «{SCHEMA.LD['node'][word[0]]['name']}»: ' + '; '.join((x for x in [f'thành viên hiện tại: {show}' if show else '', f'thành viên cũ: {old}' if old and 'xem danh sách' not in old else ''] if x)) + '.')
        elif r['ids'] and all((any((e.get('tt') == 'da_roi' for e in th['nguon_canh'].get(j) or [])) for j in r['ids'])):
            text_line.append('Dữ liệu chỉ ghi các thành viên đã rời; trang Wikipedia không có danh sách thành viên hiện tại.')
    return ('\n'.join(text_line), [], r['ids'][:15])

def write_compare(r, ct):
    k = r['khoa']
    ds = [(i, v) for i, v in r['ds']]
    text_line = [f'So sánh theo {TOOLS.describe_key(k)}:'] + [f'• {name_of(i)}: {(v[0] if v else 'chưa ghi')}{_add_rank(i, k)}' for i, v in ds]
    has = [(v[0], i) for i, v in ds if v and v[0] is not None]
    if len(has) >= 2:
        is_year = 'nam' in k
        has.sort(reverse=not is_year)
        text_line.append(f'→ {name_of(has[0][1])} {('sớm hơn' if is_year else 'nhiều hơn' if k.startswith('so:') else 'lớn hơn')} ({has[0][0]} so với {has[1][0]}).' if has[0][0] != has[1][0] else '→ Bằng nhau.')
    ng = _answer_source(r['tap'])
    if ng:
        text_line.append(ng)
    return ('\n'.join(text_line), [], [])

def page_intro(title, n=420):
    t = title
    if SCHEMA.LD.get('db') is None:
        if '_md_json' not in SCHEMA.LD:
            f = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'mo_dau_dong_nhac.json')
            SCHEMA.LD['_md_json'] = json.load(open(f)) if os.path.exists(f) else {}
        md, ib = SCHEMA.LD['_md_json'].get(title) or [None, {}]
        return (md, ib or {})
    for _ in range(4):
        row = SCHEMA.LD['db'].execute('SELECT title, wikitext_z, redirect_to FROM pages WHERE ns=0 AND title=?', (t,)).fetchone()
        if not row:
            return (None, {})
        if row[2]:
            t = row[2]
            continue
        wt = zlib.decompress(row[1]).decode()
        break
    else:
        return (None, {})
    if not MW:
        return (None, {})
    code = MW.parse(wt)
    ib = {}
    for tp in code.filter_templates(recursive=False):
        if str(tp.name).strip().lower().startswith('infobox'):
            for p in tp.params:
                v = MW.parse(str(p.value)).strip_code().strip()
                if v:
                    ib[str(p.name).strip()] = re.sub('\\s+', ' ', v)[:200]
            break
    lead = re.sub('<ref[^>/]*/>|<ref[^>]*>.*?</ref>', '', re.split('\\n==[^=]', wt, 1)[0], flags=re.S)
    lc = MW.parse(lead)
    for t in lc.filter_templates(recursive=False):
        try:
            lc.remove(t)
        except ValueError:
            pass
    for w in lc.filter_wikilinks(recursive=False):
        if re.match('(?i)\\s*(?:tập tin|file|hình|image|thể loại|category)\\s*:', str(w.title)):
            try:
                lc.remove(w)
            except ValueError:
                pass
    txt = re.sub('<ref[^>]*/>|<ref.*?</ref>|<[^>]+>', '', lc.strip_code(), flags=re.S)
    txt = re.sub('\\([^()]*\\)\\s*(?=là\\b)', '', txt) if len(txt) > 600 else txt
    txt = re.sub('\\s+', ' ', txt).strip()
    txt = re.sub('\\s*\\((?:[^()]*?\\b(?:từ|là|của|tiếng|viết tắt)\\s*|[\\s,;:–-]*)\\)', '', txt)
    out = ''
    for c in re.split('(?<=[.!?])\\s+', txt):
        if len(out) + len(c) > n and out:
            break
        out += (' ' if out else '') + c
    return (out or None, ib)

def _describe_one(i):
    n = SCHEMA.LD['node'][i]
    if n['type'] == 'DONG_NHAC':
        g = SCHEMA.base_name(n['name'])
        md, ib = page_intro(g)
        text_line = [md + f' (theo trang Wikipedia «{g}»)' if md else f'Bản dump không có trang Wikipedia riêng cho «{g}».']
        ng = '; '.join((x for x in [f'nguồn gốc phong cách: {ib['stylistic_origins']}' if ib.get('stylistic_origins') else '', f'nguồn gốc văn hoá / thời gian: {ib['cultural_origins']}' if ib.get('cultural_origins') else ''] if x))
        if ng:
            text_line.append(f'Hộp thông tin của trang ghi {ng}.')
        into = [j for j, _ in SCHEMA.neighbors(i, 'dong_nhac', '<')]
        top = sorted(set(into), key=lambda j: -(SCHEMA.LD['node'][j]['pr'] or 0))
        text_line.append(f'Trong đồ thị: **{len(set(into))} nghệ sĩ / nhóm** ghi thể loại {g}' + (f', thuộc họ «{SCHEMA.LD['G2HO'][g]}»' if g in SCHEMA.LD['G2HO'] else '') + '.')
        if top:
            text_line.append('Tiêu biểu (kết nối nhiều nhất trong mạng): ' + _list(top, 8) + '.')
        return ('\n'.join(text_line), top[:8])
    if n['type'] == 'NHOM_NHAC':
        g = SCHEMA.attribute(i, 'gioi')
        typ = 'nhóm nhạc nữ' if g and g[0] == 'nữ' else 'nhóm nhạc nam' if g and g[0] == 'nam' else 'ban nhạc' if any(('ban nhạc' in c.lower() for c in n.get('cat') or [])) else 'nhóm nhạc'
        concat = SCHEMA.attribute(i, 'noi')
        text_line = [f'**{name_of(i)}** là {typ}' + (f' đến từ {concat[0]}' if concat else '') + '.']
        tl = [SCHEMA.base_name(SCHEMA.LD['node'][j]['name']) for j, _ in SCHEMA.neighbors(i, 'dong_nhac', '>')]
        ghi = SCHEMA.attribute(i, 'the_loai_ghi')
        if tl or ghi:
            text_line.append(f'• Thể loại: {(ghi[0] if ghi else ', '.join(tl))}.')
        for tt in ('nam_thanh_lap', 'nam_hoat_dong', 'hang'):
            v = SCHEMA.attribute(i, tt)
            if v:
                text_line.append(f'• {SCHEMA.ATTRIBUTE[tt][0].capitalize()}: {v[0]} (theo {v[1]}).')
        tv = SCHEMA.neighbors(i, 'nhom', '<')
        if tv:
            text_line.append('• Thành viên (đồ thị): ' + ', '.join((name_of(j) + (' – đã rời' if e.get('tt') == 'da_roi' else '') for j, e in tv[:10])) + '.')
        fits = (n.get('khac') or {}).get('hợp tác với')
        if fits:
            text_line.append(f'• Từng hợp tác với: {fits}.')
        return ('\n'.join(text_line), [j for j, _ in tv[:10]])
    text_line = [f'**{name_of(i)}** ({SCHEMA.TYPE.get(n['type'], n['type'])}).']
    for tt, (ambig, ap, _) in SCHEMA.ATTRIBUTE.items():
        if n['type'] in ap and tt not in ('muc_ket_noi', 'nam_ra_doi'):
            v = SCHEMA.attribute(i, tt)
            if v:
                text_line.append(f'• {ambig.capitalize()}: {_value(v[0])} (theo {v[1]}).')
    for yn in RM.MEANING:
        k = [j for j, _ in SCHEMA.neighbors(i, yn, '<') if SCHEMA.LD['node'].get(j, {}).get('type') in SCHEMA.TYPE_COUNT]
        if k:
            text_line.append(f'• {verb(yn, '<').capitalize()}: {len(set(k))} nghệ sĩ / nhóm, ví dụ {_list(sorted(set(k), key=lambda j: -(SCHEMA.LD['node'][j]['pr'] or 0)), 6)}.')
    if len(text_line) == 1:
        text_line.append('Dữ liệu chưa có thông tin hay quan hệ nào của mục này.')
    return ('\n'.join(text_line), [])

def write_description(r, ct):
    out, more = ([], [])
    for i in r['ids']:
        t, ids = _describe_one(i)
        if t:
            out.append(t)
            more += ids
    return ('\n\n'.join(out) if out else None, [], more)

def write_group(r, ct):
    tl, facts, extra, paths = D['lien_quan_nhom'](r['ids'], D.get('_qs', ''))
    D['_paths'] = paths
    return (tl, facts, extra)
WRITE = {'so': write_count, 'xep': write_rank, 'so_sanh': write_compare, 'mo_ta': write_description, 'nhom_nguoi': write_group}

def write(qs, cts, kqs):
    D['_qs'] = qs
    D['_paths'] = []
    if all((k['kieu'] == 'gia_tri' for k in kqs)):
        tl, facts, extra = write_value(kqs, cts[0])
    elif kqs[0]['kieu'] == 'tap' and kqs[0]['them'].get('y_nghia'):
        tl, facts, extra = write_link(kqs[0], cts[0])
    elif kqs[0]['kieu'] == 'tap':
        tl, facts, extra = write_rank(TOOLS.rank(kqs[0], 'muc_ket_noi', 'max', 12), cts[0])
    else:
        tl, facts, extra = WRITE[kqs[0]['kieu']](kqs[0], cts[0])
    if not tl:
        return None
    more = add_record_label(cts[0], kqs[0])
    if more:
        tl = tl.rstrip() + '\n' + more
    return (tl, facts, extra)
