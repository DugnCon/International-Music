import json
import os
import re
import sys
import time
import unicodedata
import collections as C
import urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
os.chdir(ROOT)
from common import neo4j_driver
sys.path.insert(0, ROOT)
from app import domain as DOM
from app.core import input_guard as GUARD
from app.analytics import claim_checker as CLAIM
from app.nlu import relation_meaning as RM
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, AliasChoices
DRV = neo4j_driver()
SNA = json.load(open(os.path.join(ROOT, 'app/data/sna.json')))
_BC = os.path.join(ROOT, 'app/data/bao_cao_cong_dong.json')
_bc = json.load(open(_BC)) if os.path.exists(_BC) else {'bao_cao': [], 'lien_cum': []}
REPORT = {b['id']: b for b in _bc['bao_cao']}
LINK_PHRASE = _bc.get('lien_cum', [])
for _b in REPORT.values():
    _b['tom_tat'] = re.sub('\\s*\\[[\\d,\\s\\]\\[]+\\]', '', _b.get('tom_tat') or '')
    _b['diem_chinh'] = [re.sub('\\s*\\[[\\d,\\s\\]\\[]+\\]', '', x) for x in _b.get('diem_chinh') or []]
LLM_URL = os.environ.get('LLM_BASE_URL', '').rstrip('/')
LLM_MODEL = os.environ.get('LLM_MODEL', 'qwen3.5:4b')
# intl (APP_DOMAIN=intl): đồ thị quốc tế không có "công ty quản lý / trung tâm" – TRUC_THUOC là ký hợp đồng với hãng đĩa (P264, infobox
# label). Một bảng nhãn chung cho bảng chân dung (GROUP / LABEL / _HS) và cho index.html phục vụ dưới intl (UI_INTL); 'vn' không đổi.
GROUP_INTL = {'TRUC_THUOC': '3. Hãng đĩa', 'THUOC_HANG_DIA': '3. Hãng đĩa', 'CONG_TAC_TAI': '3. Hãng đĩa', 'TRUYEN_CAM_HUNG': 'Ảnh hưởng âm nhạc', 'LAP_HANG': 'Lập hãng đĩa'}
LABEL_INTL = {'TRUC_THUOC': ('ký hợp đồng với hãng đĩa', 'có nghệ sĩ ký hợp đồng'), 'THUOC_HANG_DIA': ('phát hành qua hãng đĩa', 'phát hành sản phẩm của'), 'CONG_TAC_TAI': ('làm việc tại', 'có người làm việc')}
HS_INTL = {'TRUC_THUOC': ('ký hợp đồng với {n} hãng đĩa', 'có {n} nghệ sĩ ký hợp đồng'), 'THUOC_HANG_DIA': ('phát hành qua {n} hãng đĩa', 'phát hành sản phẩm của {n} nghệ sĩ'), 'CONG_TAC_TAI': ('làm việc tại {n} hãng đĩa', 'có {n} người làm việc')}
UI_INTL = [("'3. Trực thuộc quản lý','Trực thuộc quản lý'", "'3. Hãng đĩa','Hãng đĩa'"), ("TRUC_THUOC:'Trực thuộc công ty'", "TRUC_THUOC:'Ký hợp đồng với hãng đĩa'"), ("TRUC_THUOC:'trực thuộc',CONG_TAC_TAI:'công tác'", "TRUC_THUOC:'ký với hãng đĩa',CONG_TAC_TAI:'làm việc tại'"), ("'Trực thuộc, ký hợp đồng, công tác'", "'Ký hợp đồng với hãng đĩa'"), ("'Nghệ sĩ trực thuộc'", "'Nghệ sĩ ký hợp đồng'"), ("'Công ty và hãng đĩa'", "'Hãng đĩa'"), ('Trực thuộc quản lý', 'Hãng đĩa')]
GROUP = {'SANG_TAC': '1. Sáng tác', 'SANG_TAC_BAI': '1. Sáng tác', 'SANG_TAC_TIET_MUC': '1. Sáng tác', 'SONG_CA': '2. Hợp tác biểu diễn', 'HOP_CA': '2. Hợp tác biểu diễn', 'THANH_VIEN': '2. Hợp tác biểu diễn', 'HOP_TAC': '2. Hợp tác biểu diễn', 'BIEU_DIEN': '2. Hợp tác biểu diễn', 'TRINH_BAY': '2. Hợp tác biểu diễn', 'TRUC_THUOC': '3. Trực thuộc quản lý', 'THUOC_HANG_DIA': '3. Trực thuộc quản lý', 'CONG_TAC_TAI': '3. Trực thuộc quản lý', 'THAY_TRO': '4. Thầy – trò trong cuộc thi', 'THAM_GIA_CUOC_THI': '4. Thầy – trò trong cuộc thi', 'DAT_GIAI_CUOC_THI': '4. Thầy – trò trong cuộc thi', 'THUOC_DONG_NHAC': 'Dòng nhạc (infobox)', 'DOAT_GIAI': 'Giải thưởng', 'DE_CU_GIAI': 'Giải thưởng', 'NGUOI_THAN': 'Người thân', 'SAN_XUAT': 'Sản xuất', 'THUOC_ALBUM': 'Khác', 'MUA_CUA': 'Khác', 'CUA_BAI': 'Khác', 'SAN_XUAT_CHO': 'Hợp tác sản xuất', 'TRUYEN_CAM_HUNG': 'Truyền cảm hứng', 'TRANH_CHAP_HANG': 'Tranh chấp với hãng', 'TACH_NHOM_SOLO': 'Tách nhóm solo', 'LAP_HANG': 'Hãng đĩa'}
LABEL = {'SANG_TAC': ('sáng tác cho', 'hát bài sáng tác bởi'), 'SANG_TAC_BAI': ('sáng tác bài', 'được sáng tác bởi'), 'SANG_TAC_TIET_MUC': ('sáng tác tiết mục', 'tác giả'), 'SONG_CA': ('song ca / hát cùng', 'song ca / hát cùng'), 'HOP_CA': ('hợp ca (tiết mục nhiều người) với', 'hợp ca (tiết mục nhiều người) với'), 'THANH_VIEN': ('thành viên của', 'có thành viên'), 'HOP_TAC': ('hợp tác với', 'hợp tác với'), 'BIEU_DIEN': ('biểu diễn trong', 'người biểu diễn'), 'TRINH_BAY': ('trình bày', 'do … trình bày'), 'TRUC_THUOC': ('trực thuộc / ký với', 'có nghệ sĩ trực thuộc'), 'THUOC_HANG_DIA': ('phát hành qua hãng', 'phát hành sản phẩm của'), 'CONG_TAC_TAI': ('công tác tại', 'có người công tác'), 'THAY_TRO': ('là thầy / HLV của', 'là học trò / thí sinh của'), 'THAM_GIA_CUOC_THI': ('tham gia cuộc thi', 'có người tham gia'), 'THUOC_DONG_NHAC': ('thuộc dòng nhạc', 'có nghệ sĩ'), 'DOAT_GIAI': ('đoạt giải', 'trao cho'), 'DE_CU_GIAI': ('được đề cử', 'đề cử cho'), 'NGUOI_THAN': ('người thân của', 'người thân của'), 'DAT_GIAI_CUOC_THI': ('đạt giải tại cuộc thi', 'có người đạt giải'), 'SAN_XUAT': ('sản xuất', 'do … sản xuất'), 'THUOC_ALBUM': ('thuộc album', 'gồm bài'), 'MUA_CUA': ('là mùa của', 'có mùa'), 'CUA_BAI': ('của bài', 'có'), 'SAN_XUAT_CHO': ('sản xuất cho', 'được sản xuất bởi'), 'TRUYEN_CAM_HUNG': ('chịu ảnh hưởng từ', 'truyền cảm hứng cho'), 'TRANH_CHAP_HANG': ('tranh chấp với hãng', 'có tranh chấp với'), 'TACH_NHOM_SOLO': ('tách nhóm đi solo', 'có thành viên tách đi solo'), 'LAP_HANG': ('thành lập hãng', 'được thành lập bởi')}
if DOM.INTL:
    GROUP.update(GROUP_INTL)
    LABEL.update(LABEL_INTL)
P2P = ['SANG_TAC', 'SONG_CA', 'HOP_CA', 'THANH_VIEN', 'THAY_TRO', 'HOP_TAC', 'NGUOI_THAN', 'TRUC_THUOC', 'THAM_GIA_CUOC_THI', 'DAT_GIAI_CUOC_THI', 'BIEU_DIEN', 'TRINH_BAY', 'SANG_TAC_BAI', 'SAN_XUAT_CHO', 'TRUYEN_CAM_HUNG', 'TACH_NHOM_SOLO', 'TRANH_CHAP_HANG', 'LAP_HANG']

def strip_accents(s):
    s = unicodedata.normalize('NFD', (s or '').lower()).replace('đ', 'd')
    return re.sub('[\\u0300-\\u036f]', '', s)

def q(cy, **kw):
    with DRV.session() as s:
        return [r.data() for r in s.run(cy, **kw)]
NAMES = DOM.ten_hien_thi(q('MATCH (n:Entity) RETURN n.node_id AS id, n.name AS name, n.type AS type, n.aliases AS aliases, n.name_vi AS name_vi, coalesce(n.pagerank, 0) AS pr'))  # intl: thể loại hiển thị bằng nhãn Việt
IDX = []
for r in NAMES:
    for a in [r['name']] + (r['aliases'] or []):
        base = re.sub('\\s*\\(.*?\\)\\s*$', '', a or '').strip()
        if len(base) >= 2:
            IDX.append((strip_accents(base), r))
IDX.sort(key=lambda x: (-len(x[0]), -(x[1]['pr'] or 0)))
ID_SET = {r['id'] for r in NAMES}
app = FastAPI(title=DOM.ap('Chân dung nghệ sĩ – đồ thị tri thức âm nhạc Việt Nam'))
UI_DIR = os.environ.get('UI_DIR', 'app/static')
app.mount('/static', StaticFiles(directory=os.path.join(ROOT, UI_DIR)), name='static')

def _add_eigenvector():
    if any(((x.get('eigenvector') or 0) > 0 for x in SNA['node'].values())):
        return
    try:
        import networkx as nx
        ed = q("MATCH (a:Entity)-[r]-(b:Entity) WHERE type(r) IN $rels AND a.type IN ['NGUOI','NHOM_NHAC'] AND b.type IN ['NGUOI','NHOM_NHAC'] AND a.node_id < b.node_id RETURN a.node_id AS a, b.node_id AS b, count(r) AS w", rels=PERSON_REL)
        G = nx.Graph()
        G.add_weighted_edges_from(((e['a'], e['b'], e['w']) for e in ed))
        L = G.subgraph(max(nx.connected_components(G), key=len))
        ev = nx.eigenvector_centrality_numpy(L, weight='weight')
        for k, v in SNA['node'].items():
            v['eigenvector'] = round(abs(ev.get(k, 0.0)), 5)
    except Exception as e:
        print('eigenvector:', e)

@app.get('/')
def index():
    f = os.path.join(ROOT, UI_DIR, 'index.html')
    if DOM.INTL:  # nhãn giao diện theo lĩnh vực; 'vn' gửi nguyên tệp
        from fastapi.responses import HTMLResponse
        html = DOM.ap(open(f, encoding='utf-8').read())
        for a_, b_ in UI_INTL:
            html = html.replace(a_, b_)
        return HTMLResponse(html, headers={'Cache-Control': 'no-cache'})
    return FileResponse(f, headers={'Cache-Control': 'no-cache'})

@app.get('/api/search')
def search(q_: str=Query('', alias='q'), limit: int=12):
    k = strip_accents(q_.strip())
    if not k:
        return []
    seen, out = (set(), [])
    for key, r in sorted(IDX, key=lambda x: (not x[0].startswith(k), -(x[1]['pr'] or 0), len(x[0]))):
        if k in key and r['id'] not in seen and (r['type'] in ('NGUOI', 'NHOM_NHAC', 'CONG_TY', 'CUOC_THI', 'BAI_HAT', 'DONG_NHAC')):
            seen.add(r['id'])
            out.append({'id': r['id'], 'name': r['name'], 'type': r['type']})
            if len(out) >= limit:
                break
    return out

def node_brief(n):
    return {'id': n['node_id'], 'name': n['name'], 'type': n['type'], 'subtypes': n.get('subtypes') or [], 'url': (n.get('url') or (TRANG_INTL.get(n['node_id'].split(':', 1)[-1]) or {}).get('url')) if DOM.INTL else n.get('url'), 'pagerank': n.get('pagerank'), 'pagerank_hang': n.get('pagerank_hang'), 'cong_dong': n.get('cong_dong'), 'core': n.get('core')}

def evidence_of(r):
    ev = r.get('evidence') or r.get('trich')
    if not ev and r.get('provenance_json'):
        try:
            p = json.loads(r['provenance_json'])
            ev = next((x.get('evidence') or x.get('source') for x in p if x.get('evidence') or x.get('source')), None)
        except Exception:
            ev = None
    return (ev or '')[:220]
ROLE_NAMES = {}
try:
    import csv as _csv
    for _r in _csv.DictReader(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'vai_tro_nut.csv'), encoding='utf-8')):
        ROLE_NAMES[_r['node_id']] = {'nam': _r['nam'], 'the_he': _r['the_he'], 'ho_dong_nhac': [x for x in _r['ho_dong_nhac'].split('; ') if x], 'so_ho_lang_gieng': int(_r['so_ho_lang_gieng']), 'so_the_he_lang_gieng': int(_r['so_the_he_lang_gieng']), 'canh_lien_the_he': int(_r['canh_lien_the_he']), 'so_cong_dong_lang_gieng': int(_r['so_cong_dong_lang_gieng']), 'he_so_tham_gia': float(_r['he_so_tham_gia'])}
except Exception as _ex:
    print('không đọc được vai_tro_nut.csv:', _ex, flush=True)
_PAGE = {}

def page_by_id(pid):
    if not _PAGE:
        for r in q('MATCH (n:Entity) WHERE n.page_id IS NOT NULL AND n.url IS NOT NULL RETURN n.page_id AS p, n.name AS t, n.url AS u'):
            try:
                _PAGE[int(r['p'])] = {'trang': r['t'], 'url': r['u']}
            except (TypeError, ValueError):
                pass
    try:
        return _PAGE.get(int(pid))
    except (TypeError, ValueError):
        return None

_RE_PROV_PAGE = re.compile(r'"page":\s*"(Q\d+)"')
_RE_PROV_TEXT = re.compile(r'"(?:text|quote)":\s*"((?:[^"\\]|\\.)*)"')

def _intl_page(qid):
    """Trang enwiki của QID (app/data/trang_intl.json) → {'trang', 'url'}; không có trang → None."""
    import urllib.parse
    d = TRANG_INTL.get(qid) if qid else None
    if not d or not d.get('title'):
        return None
    return {'trang': d['title'], 'url': d.get('url') or 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(d['title'].replace(' ', '_'))}

def _intl_prov(pj):
    """provenance_json của cạnh intl → danh sách dict; chuỗi bị cắt cụt (JSON hỏng) → nhặt page / text bằng biểu thức."""
    try:
        return [x for x in json.loads(pj or '[]') if isinstance(x, dict)]
    except Exception:
        out = [{'page': p_} for p_ in _RE_PROV_PAGE.findall(pj or '')]
        for m in _RE_PROV_TEXT.finditer(pj or ''):
            try:
                out.append({'text': json.loads('"' + m.group(1) + '"')})
            except Exception:
                pass
        return out

def edge_source_intl(p, s=None, t=None):
    """Nguồn của cạnh đồ thị quốc tế cho tab «Nguồn»: trang enwiki chứa câu bằng chứng (provenance page = QID); cạnh cấu trúc
    (infobox / Wikidata, không ghi trang) → trang Wikipedia của đầu nguồn s (không có thì t); cạnh chỉ từ Wikidata → thêm trang
    Wikidata của s. trich: bản dịch tiếng Việt của câu bằng chứng (dich_bang_chung) nếu có, không thì đoạn trích tiếng Anh ngắn."""
    p = dict(p or {})
    prov = _intl_prov(p.get('provenance_json'))
    pages = []
    for x in prov:
        pg = _intl_page(str(x.get('page') or ''))
        if pg and pg not in pages:
            pages.append(pg)
    if not pages:
        for i_ in (s, t):
            pg = _intl_page((i_ or '').split(':', 1)[-1]) if i_ else None
            if pg:
                pages.append(pg)
                break
        srcs = [str(x.get('source') or '') for x in prov]
        q_s = next((m.group(1) for i_ in (s, t) for m in [re.match(r'en:(Q\d+)$', i_ or '')] if m), None)
        if q_s and (not srcs or all(x.startswith('wikidata') for x in srcs)):
            pages.append({'trang': f'Wikidata {q_s}', 'url': f'https://www.wikidata.org/wiki/{q_s}'})
    texts = [x['text'] for x in prov if isinstance(x.get('text'), str) and x['text'].strip()]
    tr = ''
    try:
        from app.retrieval import dich_bang_chung as DB_
        tr = next((v for v in (DB_.vi(x_) for x_ in DB_._texts_of(p) + texts) if v), '') or ''
    except Exception:
        tr = ''
    if not tr:
        tr = next((x.get('quote') or x.get('text') for x in prov if isinstance(x.get('quote') or x.get('text'), str)), None) or p.get('trich') or p.get('evidence') or ''
    if not tr:   # cạnh cấu trúc: nói rõ nguồn là hộp thông tin / Wikidata thay vì mã thô «infobox:label»
        kinds = []
        for x in prov:
            src_ = str(x.get('source') or '')
            k_ = (f'hộp thông tin (trường {src_.split(":", 1)[1]})' if src_.startswith('infobox:') else
                  f'Wikidata (thuộc tính {src_.split(":", 1)[1]})' if src_.startswith('wikidata:') else
                  'nguồn ngoài' if src_.startswith('external') else '')
            if k_ and k_ not in kinds:
                kinds.append(k_)
        tr = ('Theo ' + ', '.join(kinds)) if kinds else ''
    tr = (tr or '')[:220]
    return {'trang': pages[:3], 'trich': tr} if pages or tr else None

def edge_source(p, s=None, t=None):
    if DOM.INTL:
        return edge_source_intl(p, s, t)
    if not p:
        return None
    page = []
    try:
        for x in json.loads(p.get('provenance_json') or '[]'):
            t = page_by_id(x.get('page_id'))
            if t and t not in page:
                page.append(t)
    except Exception:
        pass
    tr = evidence_of(p)
    return {'trang': page[:3], 'trich': tr} if page or tr else None

def node_source(nid):
    r = q('MATCH (n:Entity {node_id: $x}) RETURN n.name AS t, n.url AS u', x=nid) if nid else []
    return {'trang': [{'trang': r[0]['t'], 'url': r[0]['u']}], 'trich': ''} if r and r[0]['u'] else None
PENDING_IMAGE = os.environ.get('CHO_ANH', '0') == '1'
CLIENT = os.environ.get('CLIENT', '0') == '1'
TECHNICAL = re.compile('PageRank|k-core|betweenness|bậc người|hạt nhân|mật độ|bước|cộng đồng #|modularity|thầy/HLV của \\d+ người', re.I)

def drop_technical(facts):
    return [f for f in facts if not TECHNICAL.search(f)] or facts
_IMAGE = {}

# Trang Wikipedia của nút: 'vn' lấy tên trang từ n.url, hỏi vi.wikipedia (như cũ). intl: nút là en:<QID> → tên trang en theo
# app/data/trang_intl.json (sinh từ bản dump cục bộ bởi intl/build_doan_van.py), hỏi en.wikipedia – trước đây hỏi vi.wikipedia bằng tên en.
WIKI_HOST = 'en' if DOM.INTL else 'vi'
_TRANG_F = os.path.join(ROOT, 'app/data/trang_intl.json')
TRANG_INTL = json.load(open(_TRANG_F, encoding='utf-8')) if DOM.INTL and os.path.exists(_TRANG_F) else {}

def wiki_title(nid, url):
    import urllib.parse
    if DOM.INTL:
        t = (TRANG_INTL.get((nid or '').split(':', 1)[-1]) or {}).get('title')
        if t:
            return t
    return urllib.parse.unquote(url.rsplit('/', 1)[-1]).replace('_', ' ') if url else ''

def wiki_summary_url(title):
    import urllib.parse
    return f'https://{WIKI_HOST}.wikipedia.org/api/rest_v1/page/summary/' + urllib.parse.quote(title.replace(' ', '_'), safe='')

def thumbnail(title):
    import urllib.parse
    if not title:
        return None
    if title not in _IMAGE:
        try:
            req = urllib.request.Request(wiki_summary_url(title), headers={'User-Agent': 'vnmusic-kg-app/1.0'})
            with urllib.request.urlopen(req, timeout=5) as f:
                sm = json.load(f)
            _IMAGE[title] = (sm.get('thumbnail') or {}).get('source')
        except Exception:
            _IMAGE[title] = None
    return _IMAGE[title]
_IMAGE_BIG = {}

@app.get('/api/anh_lon/{nid}')
def large_image(nid: str):
    import urllib.parse
    if nid not in ID_SET:
        raise HTTPException(404, 'không có node')
    if nid not in _IMAGE_BIG:
        r = q('MATCH (n:Entity {node_id:$x}) RETURN n.url AS u', x=nid)
        u = (r[0]['u'] if r else '') or ''
        t = wiki_title(nid, u)
        out = None
        if t:
            try:
                req = urllib.request.Request(wiki_summary_url(t), headers={'User-Agent': 'vnmusic-kg-app/1.0'})
                with urllib.request.urlopen(req, timeout=6) as f:
                    sm = json.load(f)
                og, th = (sm.get('originalimage') or {}, sm.get('thumbnail') or {})
                if og.get('source'):
                    out = {'url': og['source'], 'w': og.get('width'), 'h': og.get('height')}
                    if (og.get('width') or 0) > 1400 and '/thumb/' in (th.get('source') or ''):
                        out['url'] = re.sub('/\\d+px-', '/1280px-', th['source'])
                        out['w'], out['h'] = (1280, round((og.get('height') or 1280) * 1280 / og['width']))
            except Exception:
                out = None
        _IMAGE_BIG[nid] = out
    return _IMAGE_BIG[nid] or {'url': None}

@app.get('/api/anh')
def image(ids: str):
    if not PENDING_IMAGE:
        raise HTTPException(404, 'bản này không tải ảnh')
    from concurrent.futures import ThreadPoolExecutor
    import urllib.parse
    L = [i for i in ids.split(',') if i in ID_SET][:24]
    r = {x['id']: x['u'] for x in q('MATCH (n:Entity) WHERE n.node_id IN $ids RETURN n.node_id AS id, n.url AS u', ids=L)}
    tt = {i: wiki_title(i, u) for i, u in r.items() if u or (DOM.INTL and i.startswith('en:'))}
    tt = {i: t for i, t in tt.items() if t}
    with ThreadPoolExecutor(8) as ex:
        res = dict(zip(tt, ex.map(thumbnail, tt.values())))
    return {i: u for i, u in res.items() if u}
JOB_VI = {'CA_SI': 'ca sĩ', 'NHAC_SI': 'nhạc sĩ', 'NHA_SAN_XUAT': 'nhà sản xuất', 'NGHE_SI': 'nghệ sĩ', 'RAPPER': 'rapper', 'DJ': 'DJ', 'NHAC_CONG': 'nhạc công', 'DIEN_VIEN': 'diễn viên', 'THI_SINH': 'thí sinh', 'HLV': 'HLV', 'MC': 'MC', 'NGUOI_MAU': 'người mẫu'}

def profession_vi(nd):
    if nd.get('type') == 'NHOM_NHAC':
        return 'nhóm nhạc / ban nhạc'
    return ', '.join((JOB_VI.get(x, x.lower().replace('_', ' ')) for x in nd.get('subtypes') or [])) or 'nghệ sĩ'
_HS = {'SANG_TAC': ('viết bài cho {n} ca sĩ', 'hát bài của {n} nhạc sĩ'), 'SONG_CA': ('song ca với {n} người',) * 2, 'HOP_CA': ('hợp ca (tiết mục nhiều người) với {n} người',) * 2, 'HOP_TAC': ('hợp tác với {n} người',) * 2, 'THANH_VIEN': ('là thành viên của {n} nhóm', 'có {n} thành viên'), 'THAY_TRO': ('là thầy/HLV của {n} học trò', 'là học trò của {n} thầy/HLV'), 'THAM_GIA_CUOC_THI': ('tham gia {n} cuộc thi', 'có {n} người tham gia'), 'TRUC_THUOC': ('ký với {n} công ty', 'có {n} nghệ sĩ ký hợp đồng'), 'THUOC_HANG_DIA': ('phát hành qua {n} hãng', 'phát hành sản phẩm của {n} nghệ sĩ'), 'DAT_GIAI_CUOC_THI': ('đạt giải ở {n} cuộc thi', 'có {n} người đạt giải'), 'DOAT_GIAI': ('đoạt {n} giải thưởng', 'trao cho {n} người'), 'DE_CU_GIAI': ('được đề cử {n} giải', 'đề cử {n} người'), 'NGUOI_THAN': ('có {n} người thân là nghệ sĩ',) * 2, 'SANG_TAC_BAI': ('sáng tác {n} bài hát', ''), 'SAN_XUAT_CHO': ('sản xuất cho {n} nghệ sĩ', 'được {n} nhà sản xuất làm việc cùng'), 'TRUYEN_CAM_HUNG': ('chịu ảnh hưởng từ {n} nghệ sĩ', 'truyền cảm hứng cho {n} nghệ sĩ'), 'TRANH_CHAP_HANG': ('tranh chấp với {n} hãng đĩa', 'có tranh chấp với {n} nghệ sĩ'), 'TACH_NHOM_SOLO': ('tách {n} nhóm để hát solo', 'có {n} thành viên tách đi solo'), 'LAP_HANG': ('thành lập {n} hãng đĩa', 'được {n} nghệ sĩ thành lập')}
if DOM.INTL:
    _HS.update(HS_INTL)

def profile(x):
    r = q('MATCH (n:Entity {node_id:$x}) RETURN n.name AS name, n.type AS type, n.subtypes AS subtypes', x=x)
    if not r:
        return ''
    nd = r[0]
    name_val = re.sub('\\s*\\(.*?\\)\\s*$', '', nd['name'])
    vt = ROLE_NAMES.get(x) or {}
    opening = f'{name_val}: {profession_vi(nd)}' + (f', sinh năm {vt['nam']}' if vt.get('nam') and vt.get('the_he') != '?' else '')
    if vt.get('ho_dong_nhac'):
        opening += '; dòng nhạc: ' + ', '.join(vt['ho_dong_nhac'][:3])
    tally = q('MATCH (n:Entity {node_id:$x})-[r]-(m:Entity) RETURN type(r) AS t, startNode(r)=n AS ra, count(DISTINCT m) AS c', x=x)
    ds = [_HS[d['t']][0 if d['ra'] else -1].format(n=d['c']) for d in sorted(tally, key=lambda d: -d['c']) if d['t'] in _HS and _HS[d['t']][0 if d['ra'] else -1]]
    return (opening + '.\nTrong dữ liệu, ' + name_val + ' ' + '; '.join(ds[:7]) + '.' if ds else opening + '.') + '\nDữ liệu chỉ gồm quan hệ âm nhạc; KHÔNG có mốc năm sự nghiệp, đời tư, doanh thu, đánh giá.'

def name_by_id(ids):
    m = {r['n']['node_id']: node_brief(r['n']) for r in q('MATCH (n:Entity) WHERE n.node_id IN $ids RETURN n', ids=list(ids))}
    return [m[i] for i in ids if i in m]

@app.get('/api/node/{nid}')
def portrait(nid: str):
    rows = q('MATCH (n:Entity {node_id: $id}) RETURN n', id=nid)
    if not rows:
        raise HTTPException(404, 'không có node')
    n = rows[0]['n']
    rels = q("MATCH (n:Entity {node_id: $id})-[r]-(m:Entity) WHERE type(r) <> 'THUOC_CONG_DONG' RETURN type(r) AS rel, startNode(r) = n AS out, m AS m, properties(r) AS p", id=nid)
    groups = C.defaultdict(list)
    for r in rels:
        m, p = (r['m'], r['p'])
        groups[GROUP.get(r['rel'], 'Khác')].append({'rel': r['rel'], 'nhan': LABEL.get(r['rel'], (r['rel'], r['rel']))[0 if r['out'] else 1], 'out': r['out'], 'other': node_brief(m), 'bai': p.get('bai') or '', 'trang_thai': p.get('trang_thai') or '', 'hinh_thuc': p.get('hinh_thuc') or '', 'so_nguoi': p.get('so_nguoi'), 'trong_so': p.get('trong_so'), 'cuoc_thi': p.get('cuoc_thi') or '', 'do_tin': p.get('do_tin') or '', 'trich': evidence_of(p), 'nam': p.get('nam'), 'lan': json.loads(p['lan_json']) if p.get('lan_json') else [], 'mua': p.get('mua'), 'tu_nam': p.get('tu_nam'), 'den_nam': p.get('den_nam'), 'thoi_han_nam': p.get('thoi_han_nam'), 'nam_sang_tac': p.get('nam_sang_tac'), 'nam_sang_tac_khoang': p.get('nam_sang_tac_khoang'), 'nguon_nam_sang_tac': p.get('nguon_nam_sang_tac'), 'nam_phat_hanh': p.get('nam_phat_hanh'), 'nguon_nam_phat_hanh': p.get('nguon_nam_phat_hanh'), 'nam_bieu_dien': p.get('nam_bieu_dien'), 'chuong_trinh_bieu_dien': p.get('chuong_trinh_bieu_dien'), 'nguon_nam_bieu_dien': p.get('nguon_nam_bieu_dien'), 'dong_sang_tac': p.get('dong_sang_tac'), 'dong_tac_gia': p.get('dong_tac_gia'), 'nguoi_loi_vong_co': p.get('nguoi_loi_vong_co'), 'nguoi_viet_loi': p.get('nguoi_viet_loi'), 'nguoi_tho': p.get('nguoi_tho'), 'lien_khuc': p.get('lien_khuc'), 'bai_lien_khuc': p.get('bai_lien_khuc'), 'vai_tro': p.get('vai_tro') or '', 'nhom_de': p.get('nhom') or '', 'viet_rieng': p.get('viet_rieng'), 'chuong_trinh': p.get('chuong_trinh') or '', 'thu_hang': p.get('thu_hang')})
    for g in groups.values():
        g.sort(key=lambda x: -(x['other']['pagerank'] or 0))
    top = C.Counter()
    for r in rels:
        if r['rel'] in ('SONG_CA', 'HOP_CA', 'SANG_TAC', 'THANH_VIEN', 'THAY_TRO', 'HOP_TAC') and r['m']['type'] in ('NGUOI', 'NHOM_NHAC'):
            top[r['m']['node_id']] += float(r['p'].get('trong_so') or 1.0)
    names = {r['m']['node_id']: node_brief(r['m']) for r in rels}
    cd = next((c for c in SNA['cong_dong'] if c['id'] == n.get('cong_dong')), None)
    good = SNA['so_nguoi_co_canh']
    met = SNA['node'].get(nid)
    pct = lambda key, v: round(100 * sum((1 for x in SNA['node'].values() if x[key] < v)) / good, 1) if met else None
    quantile = {}
    if met:
        for k in ('pagerank', 'pagerank_anh_huong', 'betweenness', 'closeness', 'eigenvector', 'bac_nguoi', 'bac_trong_so', 'phan_cum', 'core', 'he_so_tham_gia', 'z_noi_cum'):
            ds = sorted((x[k] for x in SNA['node'].values() if isinstance(x.get(k), (int, float))))
            if ds and isinstance(met.get(k), (int, float)):
                quantile[k] = {'gia_tri': met[k], 'phan_vi': round(100 * sum((1 for x in ds if x < met[k])) / len(ds), 1), 'trung_vi': ds[len(ds) // 2], 'max': ds[-1]}
    return {'node': {**node_brief(n), 'aliases': n.get('aliases') or [], 'has_page': n.get('has_page')}, 'chi_so': met and {**met, 'bach_phan_vi_pagerank': pct('pagerank', met['pagerank']), 'bach_phan_vi_betweenness': pct('betweenness', met['betweenness']), 'so_nguoi': good, 'k_max': SNA['k_max'], 'phan_vi': quantile}, 'cong_dong': cd and {**{k: v for k, v in cd.items() if k != 'hat_nhan'}, **{k: REPORT.get(cd['id'], {}).get(k) for k in ('tieu_de', 'tom_tat', 'diem_chinh')}, 'pagerank_cao': name_by_id(cd['pagerank_cao']), 'hat_nhan_ten': [x['name'] for x in name_by_id(cd['hat_nhan'][:12])], 'so_hat_nhan': len(cd['hat_nhan']) if cd['k_core_cum'] >= 2 else 0, 'x_trong_hat_nhan': bool(met and met.get('hat_nhan_cum'))}, 'nhom': dict(sorted(groups.items())), 'so_quan_he': len(rels), 'vai_tro': ROLE_NAMES.get(nid), 'thuoc_tinh': {**(DLG.D.get('TT', {}).get(nid) or {}), **({'gioi_tinh': {'nam': 'Nam', 'nu': 'Nữ'}[NCTX.GENDER[nid]]} if n.get('type') == 'NGUOI' and NCTX.GENDER.get(nid) in ('nam', 'nu') else {})}, 'cong_tac_gan': [{**names[k], 'trong_so': round(w, 2)} for k, w in top.most_common(10)]}

@app.get('/api/ego/{nid}')
def ego(nid: str, limit: int=60, more: str=Query('', alias='them'), fits: int=Query(1, alias='hop')):
    nb = q("MATCH (n:Entity {node_id: $id})-[r]-(m:Entity) WHERE type(r) IN $rels AND m.type IN ['NGUOI','NHOM_NHAC','CONG_TY','CUOC_THI'] RETURN DISTINCT m.node_id AS id, m.name AS name, m.type AS type, coalesce(m.pagerank,0) AS pr, m.cong_dong AS cd ORDER BY pr DESC LIMIT $lim", id=nid, rels=P2P + ['TRUC_THUOC', 'CONG_TAC_TAI'], lim=limit)
    extra = [i for i in more.split(',') if i in ID_SET and i not in {x['id'] for x in nb}][:80]
    if extra:
        nb += q('MATCH (m:Entity) WHERE m.node_id IN $ids RETURN m.node_id AS id, m.name AS name, m.type AS type, coalesce(m.pagerank,0) AS pr, m.cong_dong AS cd', ids=extra)
    if fits >= 2:
        h1 = [x['id'] for x in nb]
        nb += [dict(r, buoc=2) for r in q("MATCH (n:Entity {node_id: $id})-[r1]-(z:Entity)-[r2]-(m:Entity) WHERE z.node_id IN $h1 AND type(r1) IN $rels AND type(r2) IN $rels AND m.type IN ['NGUOI','NHOM_NHAC'] AND NOT m.node_id IN $h1 AND m.node_id <> $id WITH m, count(DISTINCT z) AS qua WHERE qua >= 2 RETURN m.node_id AS id, m.name AS name, m.type AS type, coalesce(m.pagerank,0) AS pr, m.cong_dong AS cd, qua ORDER BY qua DESC, pr DESC LIMIT 30", id=nid, h1=h1, rels=P2P)]
    ids = [nid] + [x['id'] for x in nb]
    me = q('MATCH (n:Entity {node_id: $id}) RETURN n.node_id AS id, n.name AS name, n.type AS type, coalesce(n.pagerank,0) AS pr, n.cong_dong AS cd', id=nid)
    ed = q('MATCH (a:Entity)-[r]->(b:Entity) WHERE a.node_id IN $ids AND b.node_id IN $ids AND type(r) IN $rels RETURN a.node_id AS s, b.node_id AS t, type(r) AS rel, coalesce(r.trong_so, 1.0) AS w, r.bai AS bai, coalesce(r.nam_phat_hanh, r.nam_bieu_dien, r.nam) AS nam, r.mua AS mua, r.vai_tro AS vai_tro, r.quan_he AS qh, r.cuoc_thi AS cuoc_thi, properties(r) AS p', ids=ids, rels=P2P + ['TRUC_THUOC', 'CONG_TAC_TAI', 'THUOC_DONG_NHAC', 'DOAT_GIAI', 'DE_CU_GIAI', 'THUOC_HANG_DIA', 'SAN_XUAT'])
    for e in ed:
        p_ = e.pop('p', None) or {}
        e['trich'] = (evidence_of(p_) or '')[:180]
        e['nhan'] = LABEL.get(e['rel'], (e['rel'].lower(),))[0]
        e['nam'] = e['nam'][0] if isinstance(e['nam'], list) and e['nam'] else e['nam']
        e['mua'] = ', '.join(map(str, e['mua'])) if isinstance(e['mua'], list) else e['mua']
    return {'nodes': me + nb, 'edges': ed, 'nguon_id': nid}
PERSON_REL = ['SANG_TAC', 'SONG_CA', 'HOP_CA', 'THANH_VIEN', 'THAY_TRO', 'HOP_TAC', 'NGUOI_THAN'] + (['SAN_XUAT_CHO', 'TRUYEN_CAM_HUNG', 'TACH_NHOM_SOLO'] if DOM.INTL else [])
_add_eigenvector()

@app.get('/api/goi_y/{nid}')
def suggest_relations(nid: str, k: int=10):
    rows = q("MATCH (a:Entity {node_id: $x})-[r1]-(z:Entity)-[r2]-(b:Entity) WHERE type(r1) IN $rels AND type(r2) IN $rels AND b <> a AND b.type IN ['NGUOI','NHOM_NHAC'] AND z.type IN ['NGUOI','NHOM_NHAC'] AND NOT (a)--(b) WITH b, collect(DISTINCT z) AS zs RETURN b.node_id AS id, b.name AS name, size(zs) AS chung, reduce(t = 0.0, z IN zs | t + 1.0 / log(coalesce(z.bac_nguoi, 1) + 2.0)) AS aa, [z IN zs | z.name][0..4] AS qua ORDER BY aa DESC LIMIT $k", x=nid, rels=PERSON_REL, k=k * 4)
    TT = DLG.D.get('TT', {})
    if (TT.get(nid) or {}).get('ngay_mat'):
        return []
    return [{**r, 'aa': round(r['aa'], 3)} for r in rows if not (TT.get(r['id']) or {}).get('ngay_mat')][:k]

@app.get('/api/tuong_tu/{nid}')
def similar(nid: str):
    ids = (SNA.get('tuong_tu') or {}).get(nid, [])
    if not ids:
        return []
    name_val = {r['id']: r for r in q('MATCH (n:Entity) WHERE n.node_id IN $ids RETURN n.node_id AS id, n.name AS name, n.vai_tro_mang AS vai_tro, n.cong_dong AS cd, n.pagerank_hang AS hang', ids=ids)}
    return [name_val[i] for i in ids if i in name_val]

@app.get('/api/ego_chi_so/{nid}')
def ego_metrics(nid: str):
    import networkx as nx
    al = [r['m'] for r in q("MATCH (n:Entity {node_id: $x})-[r]-(m:Entity) WHERE type(r) IN $rels AND m.type IN ['NGUOI','NHOM_NHAC'] RETURN DISTINCT m.node_id AS m", x=nid, rels=PERSON_REL)]
    if not al:
        return {'so_ke': 0}
    ed = q('MATCH (a:Entity)-[r]-(b:Entity) WHERE a.node_id IN $ids AND b.node_id IN $ids AND a.node_id < b.node_id AND type(r) IN $rels RETURN DISTINCT a.node_id AS a, b.node_id AS b', ids=al, rels=PERSON_REL)
    G = nx.Graph()
    G.add_nodes_from(al + [nid])
    G.add_edges_from(((e['a'], e['b']) for e in ed))
    G.add_edges_from(((nid, m) for m in al))
    n, e = (len(al), len(ed))
    nmax = n * (n - 1) / 2
    eb = nx.betweenness_centrality(G, normalized=False)[nid]
    return {'so_ke': n, 'canh_giua_ke': e, 'mat_do': round(e / nmax, 3) if nmax else 0, 'ego_betweenness': round(eb, 1), 'ego_betweenness_chuan': round(eb / nmax, 3) if nmax else 0, 'thanh_phan_khi_bo_ego': nx.number_connected_components(G.subgraph(al))}

@app.get('/api/cong_dong/{cid}')
def community_article(cid: int):
    cd = next((c for c in SNA['cong_dong'] if c['id'] == cid), None)
    if not cd:
        raise HTTPException(404, 'không có cộng đồng')
    mem = q('MATCH (n:Entity {cong_dong:$c}) RETURN n.node_id AS id, n.name AS name, n.subtypes AS nghe, coalesce(n.pagerank,0) AS pr ORDER BY pr DESC LIMIT 36', c=cid)
    job = C.Counter((x for r in q('MATCH (n:Entity {cong_dong:$c}) RETURN n.subtypes AS s', c=cid) for x in r['s'] or []))
    dn = q('MATCH (n:Entity {cong_dong:$c})-[:THUOC_DONG_NHAC]->(g) RETURN g.name AS g, count(DISTINCT n) AS k ORDER BY k DESC LIMIT 6', c=cid)
    ns = q("MATCH (a:Entity {cong_dong:$c})-[r:SANG_TAC]->(b:Entity {cong_dong:$c}) WITH a, count(DISTINCT b) AS k, collect(DISTINCT b.name)[..4] AS cho, [x IN collect(DISTINCT r.bai) WHERE x <> ''][..3] AS bai RETURN a.node_id AS id, a.name AS name, k, cho, bai ORDER BY k DESC LIMIT 5", c=cid)
    sc = q("MATCH (a:Entity {cong_dong:$c})-[r:SONG_CA]-(b:Entity {cong_dong:$c}) WHERE a.node_id < b.node_id WITH a, b, count(r) AS k, [x IN collect(DISTINCT r.bai) WHERE x <> ''][..2] AS bai RETURN a.name AS a, a.node_id AS ia, b.name AS b, b.node_id AS ib, k, bai ORDER BY k DESC LIMIT 6", c=cid)
    lg = q('MATCH (a:Entity {cong_dong:$c})-[r]-(b:Entity) WHERE type(r) IN $rels AND b.cong_dong IS NOT NULL AND b.cong_dong <> $c WITH b.cong_dong AS cd, count(*) AS k, collect(DISTINCT a.name)[..3] AS qua RETURN cd, k, qua ORDER BY k DESC LIMIT 3', c=cid, rels=PERSON_REL)
    name_val = {c['id']: REPORT.get(c['id'], {}).get('tieu_de') or c['ten'] for c in SNA['cong_dong']}
    return {'id': cid, 'tieu_de': REPORT.get(cid, {}).get('tieu_de') or cd['ten'], 'so_nguoi': cd['so_node'], 'dong_nhac_ds': [d['g'] for d in dn], 'nghe': [[JOB_VI.get(k, k.lower()), v] for k, v in job.most_common(4)], 'thanh_vien': mem, 'nhac_si': ns, 'song_ca': sc, 'lang_gieng': [{'id': x['cd'], 'tieu_de': name_val.get(x['cd'], f'#{x['cd']}'), 'so_lien_ket': x['k'], 'qua': x['qua']} for x in lg]}

@app.get('/api/path')
def path(a: str, b: str, k: int=3):
    if a == b:
        return []
    rows = q("MATCH (x:Entity {node_id: $a}), (y:Entity {node_id: $b}) MATCH p = allShortestPaths((x)-[*..6]-(y)) WHERE all(r IN relationships(p) WHERE type(r) IN $rels) RETURN [n IN nodes(p) | {id: n.node_id, name: n.name, type: n.type}] AS nodes, [r IN relationships(p) | {rel: type(r), s: startNode(r).node_id, bai: coalesce(r.bai, ''), trich: coalesce(r.evidence, r.trich, ''), prov: coalesce(r.provenance_json, '')}] AS rels LIMIT $k", a=a, b=b, rels=P2P, k=k)
    for r in rows:
        r['buoc'] = len(r['rels'])
        for rel in r['rels']:
            rel['nhan'] = LABEL.get(rel['rel'], (rel['rel'],))[0]
    return rows

_REL_TYPES = None


def relation_types():
    """Các loại cạnh có trong đồ thị đang nạp (bỏ cạnh cộng đồng), nhiều cạnh trước – cho bộ lọc quan hệ của «Toàn mạng»."""
    global _REL_TYPES
    if _REL_TYPES is None:
        try:
            _REL_TYPES = [r['rel'] for r in q("MATCH ()-[r]->() WHERE type(r) <> 'THUOC_CONG_DONG' RETURN type(r) AS rel, count(*) AS n ORDER BY n DESC, rel")]
        except Exception:
            return None  # trang tự dùng bảng quan hệ mặc định; lần sau thử lại
    return _REL_TYPES


@app.get('/api/sna')
def sna_overview():
    top = sorted(SNA['node'].items(), key=lambda x: x[1]['pagerank_hang'])[:20]
    names = {r['id']: r for r in NAMES}
    topi = sorted(SNA['node'].items(), key=lambda x: -x[1]['pagerank_anh_huong'])[:10]
    topb = sorted(SNA['node'].items(), key=lambda x: -x[1]['betweenness'])[:10]
    f = lambda L, key: [{'id': k, 'name': names[k]['name'], 'type': names[k]['type'], key: v[key], 'cong_dong': v['cong_dong']} for k, v in L]
    return {'entity_types': sorted({r['type'] for r in names.values() if r.get('type')}), 'relation_types': relation_types(), 'the_gioi_nho': SNA['the_gioi_nho'], 'Q': SNA['Q'], 'k_max': SNA['k_max'], 'so_hat_nhan': SNA['so_hat_nhan'], 'cong_dong': [{k: v for k, v in c.items() if k not in ('hat_nhan', 'pagerank_cao')} | {'tieu_bieu': [names[x]['name'] for x in c['pagerank_cao']]} | {k: REPORT.get(c['id'], {}).get(k) for k in ('tieu_de', 'tom_tat', 'diem_chinh', 'do_quan_trong', 'via')} for c in SNA['cong_dong'][:12]], 'pagerank': f(top, 'pagerank'), 'anh_huong': f(topi, 'pagerank_anh_huong'), 'betweenness': f(topb, 'betweenness')}

NETWORK_ANCHOR_TYPES = ('NGUOI', 'NHOM_NHAC')


@app.get('/api/network_graph')
def network_graph(limit: int=120, community: int=0, layer: str='person', types: str | None=None, seeds: str='', hops: int=1):
    seed_ids = [i for i in dict.fromkeys(x.strip() for x in (seeds or '').split(',')) if i in ID_SET][:10]
    if seed_ids:
        return seed_network(seed_ids, max(1, min(hops, 2)), max(10, min(limit, 240)), {k.strip() for k in types.split(',') if k.strip()} if types is not None else None)
    limit = max(20, min(limit, 240))
    layer = layer if layer in ('person', 'all') else 'person'
    selected = {k.strip() for k in types.split(',') if k.strip()} if types is not None else None
    anchors, extra = list(NETWORK_ANCHOR_TYPES), None
    if layer == 'all' and selected is not None:
        anchors = sorted(selected & set(NETWORK_ANCHOR_TYPES))
        extra = sorted(selected - set(NETWORK_ANCHOR_TYPES))
    related = layer == 'all' and (extra is None or bool(extra))
    ns = []
    if anchors:
        ns = q('MATCH (n:Entity) WHERE n.type IN $anchors AND (($c > 0 AND n.cong_dong = $c) OR ($c <= 0 AND ($all OR n.pagerank IS NOT NULL))) '
               'RETURN n.node_id AS id, n.name AS name, n.type AS type, coalesce(n.pagerank, 0) AS pr, n.cong_dong AS cd, coalesce(n.core, 0) AS core ORDER BY pr DESC, id LIMIT $lim',
               c=community, lim=limit * 2 // 3 if related else limit, anchors=anchors, all=layer == 'all')
    if related:
        ns += q('MATCH (m:Entity) WHERE NOT m.type IN $anchors AND ($types IS NULL OR m.type IN $types) '
                "AND ($c <= 0 OR EXISTS { MATCH (m)-[rc]-(member:Entity) WHERE member.type IN $anchors AND member.cong_dong = $c AND type(rc) <> 'THUOC_CONG_DONG' }) "
                "OPTIONAL MATCH (m)-[r]-(a:Entity) WHERE a.node_id IN $ids AND type(r) <> 'THUOC_CONG_DONG' "
                'WITH m, count(DISTINCT a) AS links ORDER BY links DESC, coalesce(m.degree_v2, 0) DESC, m.name, m.node_id '
                'WITH m.type AS kind, collect({node: m, links: links}) AS cands UNWIND range(0, size(cands) - 1) AS tier '
                'WITH tier, kind, cands[tier].node AS m, cands[tier].links AS links '
                'RETURN m.node_id AS id, m.name AS name, kind AS type, m.pagerank AS pr, m.cong_dong AS cd, m.core AS core ORDER BY tier, links DESC, id LIMIT $lim',
                ids=[n['id'] for n in ns], lim=limit - len(ns), anchors=list(NETWORK_ANCHOR_TYPES), types=extra, c=community)
    ids = [r['id'] for r in ns]
    ed = q("MATCH (a:Entity)-[r]->(b:Entity) WHERE a.node_id IN $ids AND b.node_id IN $ids AND type(r) <> 'THUOC_CONG_DONG' AND ($all OR type(r) IN $rels) AND a.node_id <> b.node_id "
           'RETURN a.node_id AS s, b.node_id AS t, type(r) AS rel, coalesce(r.trong_so, 1.0) AS w, properties(r) AS p', ids=ids, rels=PERSON_REL, all=layer == 'all')
    for e in ed:
        p_ = e.pop('p', None) or {}
        e['nhan'] = LABEL.get(e['rel'], (e['rel'].lower(),))[0]
        e['bai'] = p_.get('bai') or ''
        y_ = p_.get('nam_phat_hanh') or p_.get('nam_bieu_dien') or p_.get('nam')
        e['nam'] = y_[0] if isinstance(y_, list) and y_ else y_
        m_ = p_.get('mua')
        e['mua'] = ', '.join(map(str, m_)) if isinstance(m_, list) else (m_ or '')
        e['vai_tro'] = p_.get('vai_tro') or ''
        e['qh'] = p_.get('quan_he') or ''
        e['cuoc_thi'] = p_.get('cuoc_thi') or ''
        e['trich'] = (evidence_of(p_) or '')[:180]
    return {'nodes': ns, 'edges': ed, 'community': community, 'limit': limit}



def seed_network(seed_ids, hops, limit, types=None):
    """Mạng con quanh các thực thể người dùng chọn: láng giềng trong 1–2 bước (bỏ cạnh cộng đồng), ưu tiên nút nối với nhiều
    thực thể chọn rồi tới bậc cao; bước 2 chỉ đi qua các láng giềng bậc 1 đã giữ để không nổ qua nút trung tâm lớn."""
    ty = sorted(types) if types is not None else None
    cols = 'm.node_id AS id, m.name AS name, m.type AS type, coalesce(m.pagerank, 0) AS pr, m.cong_dong AS cd, coalesce(m.core, 0) AS core, COUNT { (m)--() } AS deg'
    me = q(f'MATCH (m:Entity) WHERE m.node_id IN $ids RETURN {cols}', ids=seed_ids)
    for n in me:
        n.update(seed=True, buoc=0)
    h1 = q("MATCH (s:Entity)-[r]-(m:Entity) WHERE s.node_id IN $ids AND type(r) <> 'THUOC_CONG_DONG' AND NOT m.node_id IN $ids AND ($ty IS NULL OR m.type IN $ty) "
           f'WITH m, count(DISTINCT s) AS hat RETURN {cols}, hat ORDER BY hat DESC, deg DESC, pr DESC LIMIT $lim', ids=seed_ids, ty=ty, lim=limit)
    for n in h1:
        n.update(seed=False, buoc=1)
    nodes = me + h1
    if hops >= 2 and len(nodes) < limit:
        mids = [n['id'] for n in h1[:40]]
        have = [n['id'] for n in nodes]
        h2 = q("MATCH (z:Entity)-[r]-(m:Entity) WHERE z.node_id IN $mids AND type(r) <> 'THUOC_CONG_DONG' AND NOT m.node_id IN $have AND ($ty IS NULL OR m.type IN $ty) "
               f'WITH m, count(DISTINCT z) AS hat RETURN {cols}, hat ORDER BY hat DESC, deg DESC, pr DESC LIMIT $lim', mids=mids, have=have, ty=ty, lim=limit - len(nodes))
        for n in h2:
            n.update(seed=False, buoc=2)
        nodes += h2
    ids = [n['id'] for n in nodes]
    ed = q("MATCH (a:Entity)-[r]->(b:Entity) WHERE a.node_id IN $ids AND b.node_id IN $ids AND type(r) <> 'THUOC_CONG_DONG' AND a.node_id <> b.node_id "
           'RETURN a.node_id AS s, b.node_id AS t, type(r) AS rel, coalesce(r.trong_so, 1.0) AS w, r.bai AS bai LIMIT 3000', ids=ids)
    for e in ed:
        e['nhan'] = LABEL.get(e['rel'], (e['rel'].lower(),))[0]
        e['bai'] = e.get('bai') or ''
    return {'nodes': nodes, 'edges': ed, 'seeds': seed_ids, 'hops': hops, 'limit': limit}

@app.get('/api/thong_ke')
def stats():
    from pathlib import Path
    f = Path(__file__).parent / 'data' / 'thong_ke.json'
    return json.loads(f.read_text()) if f.exists() else {}
TOOLS = {'duong_noi': 'Hai nghệ sĩ liên hệ với nhau thế nào (đường ngắn nhất qua các quan hệ). args: a, b', 'nhac_si_chung': 'Nhạc sĩ sáng tác cho cả A và B. args: a, b', 'hat_nhac_cua': "X là NHẠC SĨ / người viết bài: liệt kê các ca sĩ hát bài do X viết (câu hỏi kiểu 'X viết bài cho ai', 'ai hát nhạc của X'). args: x", 'nhac_si_cua': "X là CA SĨ: liệt kê các nhạc sĩ đã viết bài cho X (câu hỏi kiểu 'ai viết bài cho X', 'X hát nhạc của ai'). args: x", 'song_ca_cua': 'Những người từng song ca / hát cùng X. args: x', 'ban_cua_ban': 'Người chưa từng song ca với X nhưng song ca với ≥ 2 bạn song ca của X (gợi ý kết nối, 2 bước). args: x', 'hoc_tro_cua': 'Học trò / thí sinh của HLV X và nhạc sĩ đã sáng tác cho họ (3 bước). args: x', 'cung_cong_ty': 'Nghệ sĩ cùng công ty / hãng đĩa / TRUNG TÂM BĂNG NHẠC với X. args: x', 'cong_dong_cua': 'X thuộc cộng đồng (cụm mạng Louvain) nào, hạt nhân và người ảnh hưởng nhất trong cộng đồng đó. args: x', 'chan_dung': 'Tóm tắt chân dung X (nghề, chỉ số mạng, quan hệ chính). args: x', 'thay_cua': "Ai là thầy / HLV của X (X là học trò, thí sinh; câu hỏi kiểu 'X là học trò của ai'). args: x", 'toan_mang': 'Câu hỏi BAO QUÁT toàn mạng, không xoay quanh một nghệ sĩ cụ thể (các cộng đồng / nhóm lớn, dòng nhạc, xu hướng, cuộc thi, ai là cầu nối giữa các giới…). args: {}'}

def _lower(s):
    return ' ' + re.sub("[^\\w\\-\\.']+", ' ', GUARD.fix_start(s or '').lower()) + ' '

def find_entity(text, n=2):
    t = ' ' + re.sub("[^\\w\\-\\.']+", ' ', strip_accents(text)) + ' '
    orig = _lower(text)
    found, used = ([], [])
    for key, r in IDX:
        if r['type'] not in ('NGUOI', 'NHOM_NHAC'):
            continue
        i = t.find(' ' + key + ' ')
        while i >= 0 and any((a <= i + 1 < b for a, b in used)):
            i = t.find(' ' + key + ' ', i + 1)
        if i < 0 or r['id'] in [f['id'] for _, f in found]:
            continue
        seg = orig[i + 1:i + 1 + len(key)] if len(orig) == len(t) else key
        if strip_accents(seg) != seg and (not any((_lower(re.sub('\\s*\\(.*?\\)\\s*$', '', a or '')).strip() == seg for a in [r['name']] + (r['aliases'] or [])))):
            continue
        found.append((i, r))
        used.append((i + 1, i + 1 + len(key)))
    found.sort(key=lambda x: x[0])
    return [r for _, r in found][:n]
try:
    from rapidfuzz import fuzz as _fz, process as _pc
except ImportError:
    _fz = _pc = None
_IY = lambda k: re.sub('y', 'i', k)
NAME_AMBIG = [(k, r) for k, r in IDX if r['type'] in ('NGUOI', 'NHOM_NHAC')]
KEYS_AMBIG = [_IY(k) for k, _ in NAME_AMBIG]

def fuzzy_match(name_val, threshold=85):
    k = _IY(re.sub('[^\\w\\s\\-]', ' ', strip_accents(name_val)).strip())
    if len(k) < 3:
        return None
    if _pc:
        res = _pc.extract(k, KEYS_AMBIG, scorer=_fz.ratio, limit=8, score_cutoff=threshold)
        if not res:
            return None
        top = max((x[1] for x in res))
        return NAME_AMBIG[max((x for x in res if x[1] >= top - 4), key=lambda x: (x[1] >= 99.5, NAME_AMBIG[x[2]][1]['pr']))[2]][1]
    import difflib
    m = difflib.get_close_matches(k, KEYS_AMBIG, 1, threshold / 100)
    return NAME_AMBIG[KEYS_AMBIG.index(m[0])][1] if m else None

def fuzzy_in_sentence(qs, n=2):
    w = re.findall('[\\w\\-]+', qs)
    out = []
    for L in (4, 3, 2):
        for i in range(len(w) - L + 1):
            r = fuzzy_match(' '.join(w[i:i + L]), 90)
            if r and r['id'] not in [x['id'] for x in out]:
                out.append(r)
    return out[:n]
INTENT = {'chan_dung': 'giới thiệu, X là ai, làm nghề gì, có hoạt động nghệ thuật / showbiz không', 'hat_nhac_cua': 'X viết bài cho ai, X có sáng tác không', 'nhac_si_cua': 'ai viết bài cho X, X hát nhạc của ai', 'song_ca_cua': 'X song ca / hát cùng ai', 'hoc_tro_cua': 'học trò của X', 'thay_cua': 'thầy / HLV của X', 'cung_cong_ty': 'công ty, hãng đĩa của X', 'duong_noi': 'hai người liên quan thế nào', 'nhac_si_chung': 'nhạc sĩ viết cho cả hai người', 'ban_cua_ban': 'gợi ý người X nên hợp tác', 'cong_dong_cua': 'X thuộc nhóm / cộng đồng nào', 'toan_mang': 'câu hỏi chung, không về một nghệ sĩ'}

def extract_intent(qs, history=()):
    sysm = DOM.ap('Trích xuất từ câu hỏi về âm nhạc Việt Nam. Chỉ trả JSON {"entities": [...], "intent": "..."}.\nentities: tên nghệ sĩ/nhóm nhạc được hỏi, viết như trong câu; nếu câu dùng \'anh ấy/cô ấy/họ/người này\' thì lấy tên từ câu trước.\nintent: một trong\n') + '\n'.join((f'- {k}: {v}' for k, v in INTENT.items())) + '\n' + GUARD.INSTRUCTION_SAFETY
    before = [str(t.get('q', '')) for t in history[-2:] if t.get('q')]
    u = ('Câu trước: ' + ' | '.join(before) + '\n' if before else '') + 'Câu hỏi: ' + qs
    out = call_llm([{'role': 'system', 'content': sysm}, {'role': 'user', 'content': u}], 80, json_mode=True)
    try:
        j = json.loads(re.search('\\{.*\\}', out, re.S).group(0))
        ents = [x for x in j.get('entities') or [] if isinstance(x, str)][:3]
        return {'entities': ents, 'intent': j.get('intent') if j.get('intent') in INTENT else None}
    except Exception:
        return {'entities': [], 'intent': None}
_orig = lambda t: re.sub('\\s*\\(.*?\\)\\s*$', '', t or '').strip()
DUP = {}
for _r in NAMES:
    if _r['type'] in ('NGUOI', 'NHOM_NHAC'):
        DUP.setdefault(strip_accents(_orig(_r['name'])), []).append(_r)
REL_OF = {'hoc_tro_cua': '(n:Entity)-[:THAY_TRO]->()', 'thay_cua': '(n:Entity)<-[:THAY_TRO]-()', 'hat_nhac_cua': '(n:Entity)-[:SANG_TAC]->()', 'nhac_si_cua': '(n:Entity)<-[:SANG_TAC]-()', 'song_ca_cua': '(n:Entity)-[:SONG_CA]-()', 'ban_cua_ban': '(n:Entity)-[:SONG_CA]-()', 'cung_cong_ty': '(n:Entity)-[:TRUC_THUOC|THUOC_HANG_DIA]->()'}

def has_relation(ids, tool):
    pat = REL_OF.get(tool)
    if not pat:
        return list(ids)
    has = {r['id'] for r in q(f'MATCH {pat} WHERE n.node_id IN $ids RETURN DISTINCT n.node_id AS id', ids=list(ids))}
    return [i for i in ids if i in has]

def short_description(x):
    r = q('MATCH (n:Entity {node_id:$x}) OPTIONAL MATCH (n)-[e]-(m) WHERE type(e) IN $ts RETURN n.name AS name, n.type AS type, n.subtypes AS subtypes, type(e) AS t, startNode(e)=n AS ra, count(DISTINCT m) AS c ORDER BY c DESC LIMIT 1', x=x, ts=list(_HS))
    if not r:
        return {'id': x, 'nhan': x, 'mo_ta': ''}
    nd = r[0]
    vt = ROLE_NAMES.get(x) or {}
    ph = [profession_vi(nd)]
    if vt.get('nam') and vt.get('the_he') != '?':
        ph.append(f'sinh {vt['nam']}')
    if vt.get('ho_dong_nhac'):
        ph.append(vt['ho_dong_nhac'][0])
    if nd.get('t') in _HS and nd['c'] and _HS[nd['t']][0 if nd['ra'] else -1]:
        ph.append(_HS[nd['t']][0 if nd['ra'] else -1].format(n=nd['c']))
    return {'id': x, 'nhan': nd['name'], 'mo_ta': ', '.join(ph)}

def clarify_sentence(ids):
    name_val = {_orig(r['name']) for r in q('MATCH (n:Entity) WHERE n.node_id IN $ids RETURN n.name AS name', ids=list(ids))}
    return f'Có {len(ids)} người tên {name_val.pop()}. Bạn hỏi về ai?' if len(name_val) == 1 else 'Bạn đang hỏi về ai?'

def name_candidates(e):
    ids = [r['id'] for r in DUP.get(strip_accents(_orig(e['name'])), [])] + list(e.get('_alt') or [])
    g = GUARD.fix_start(_orig(e['name'])).lower()
    if len(g.split()) == 1:
        more = sorted((r for _, r in NAME_AMBIG if g in GUARD.fix_start(_orig(r['name'])).lower().split() and r['id'] != e['id']), key=lambda r: -r['pr'])
        ids += list(dict.fromkeys((r['id'] for r in more)))[:3]
    return list(dict.fromkeys([e['id']] + ids))

def fuzzy_match_list(name_val, threshold=85):
    r = fuzzy_match(name_val, threshold)
    if not r or not _pc:
        return r
    k = _IY(re.sub('[^\\w\\s\\-]', ' ', strip_accents(name_val)).strip())
    res = _pc.extract(k, KEYS_AMBIG, scorer=_fz.ratio, limit=8, score_cutoff=threshold)
    top = max((x[1] for x in res))
    if top < 99.5:
        alt = [NAME_AMBIG[x[2]][1]['id'] for x in res if x[1] >= top - 4]
        r = dict(r)
        r['_alt'] = list(dict.fromkeys(alt))
    return r

def _split_song(s):
    s = re.sub('^\\s*(?:LK|liên khúc)\\s+', '', s or '', flags=re.I)
    return [t.strip(' «»"\'“”') for t in re.split('\\s*[;/]\\s*|,\\s+', s) if len(t.strip()) >= 2]

def _song_key(t):
    return re.sub('\\s+', ' ', re.sub('[^\\w\\s]', ' ', strip_accents(t))).strip()
SONG_IDX = {}

def _add_song(t, node=None, arc=None):
    k = _song_key(t)
    if len(k.split()) < 2:
        return
    d = SONG_IDX.setdefault(k, {'ten': t, 'node': None, 'canh': []})
    if node:
        d['node'], d['ten'] = (node, t)
    if arc:
        d['canh'].append(arc)
for _r in q("MATCH (b:Entity {type:'BAI_HAT'}) RETURN b.node_id AS id, b.name AS name"):
    _add_song(_r['name'], node=_r['id'])
for _r in q("MATCH (a:Entity)-[e]->(b:Entity) WHERE e.bai IS NOT NULL AND e.bai <> '' AND type(e) IN ['SANG_TAC','SONG_CA','HOP_TAC'] RETURN a.node_id AS a, a.name AS an, type(e) AS t, b.node_id AS b, b.name AS bn, e.bai AS bai"):
    for _t in _split_song(_r['bai']):
        _add_song(_t, arc=_r)
SONG_KEYS = list(SONG_IDX)
PERSON_NAME_KEY = {k for k, _ in NAME_AMBIG}

def find_song(qs):
    cue = re.search('\\bbài\\b|ca khúc|nhạc phẩm|«|\\"|“', qs, re.I)
    if not (cue or re.search('hát|sáng tác|viết|trình bày|thể hiện|tác giả', qs, re.I)):
        return None
    t = ' ' + _song_key(qs) + ' '
    hit = [k for k in SONG_KEYS if ' ' + k + ' ' in t and k not in PERSON_NAME_KEY]
    if hit:
        k = max(hit, key=len)
        if cue or len(k.split()) >= 3:
            return k
    m = re.search('(?:\\bbài(?: hát)?|ca khúc|nhạc phẩm)\\s+[«\\"“\']?(.+?)[»\\"”\']?\\s*(?:là của|là do|do ai|của ai|được|là gì|là bài|ai|\\?|$)', qs, re.I)
    if m and _pc and (len(m.group(1).split()) >= 2):
        res = _pc.extractOne(_song_key(m.group(1)), SONG_KEYS, scorer=_fz.ratio, score_cutoff=85)
        if res:
            return res[0]
    return None

def answer_song(k, qs):
    d = SONG_IDX[k]
    name_val = d['ten']
    work, sing = ({}, {})
    if d['node']:
        for r in q("MATCH (p:Entity)-[e]->(b:Entity {node_id:$x}) WHERE type(e) IN ['SANG_TAC_BAI','TRINH_BAY'] RETURN p.node_id AS id, p.name AS name, type(e) AS t", x=d['node']):
            (work if r['t'] == 'SANG_TAC_BAI' else sing)[r['id']] = r['name']
    for c in d['canh']:
        if c['t'] == 'SANG_TAC':
            work[c['a']] = c['an']
            sing[c['b']] = c['bn']
        else:
            sing[c['a']] = c['an']
            sing[c['b']] = c['bn']
    ds = lambda D: ', '.join((_orig(v) for v in list(D.values())[:5])) + (f' và {len(D) - 5} người khác' if len(D) > 5 else '')
    ask_work = re.search('sáng tác|viết|tác giả|nhạc sĩ|của ai|ai làm', qs, re.I)
    ask_sing = re.search('hát|trình bày|thể hiện|ca sĩ', qs, re.I)
    if work and sing and (set(work) == set(sing)):
        tl = f'«{name_val}» do {ds(work)} sáng tác và trình bày.'
    elif ask_work and (not ask_sing):
        tl = (f'«{name_val}» do {ds(work)} sáng tác.' if work else f'Dữ liệu hiện có chưa ghi người sáng tác «{name_val}».') + (f' Bài do {ds(sing)} trình bày.' if sing else '')
    elif ask_sing and (not ask_work):
        tl = (f'«{name_val}» do {ds(sing)} trình bày.' if sing else f'Dữ liệu hiện có chưa ghi người hát «{name_val}».') + (f' Sáng tác: {ds(work)}.' if work else '')
    else:
        tl = ' '.join(filter(None, [f'«{name_val}» do {ds(work)} sáng tác.' if work else '', f'Người trình bày: {ds(sing)}.' if sing else ''])) or f'Dữ liệu hiện có chưa ghi người sáng tác hay người hát «{name_val}».'
    item = [{'id': i, 'ten': n, 'phu': ['sáng tác' + (', trình bày' if i in sing else '')]} for i, n in work.items()] + [{'id': i, 'ten': n, 'phu': ['trình bày']} for i, n in sing.items() if i not in work]
    ents = [{'id': x['id'], 'name': x['ten'], 'type': 'NGUOI'} for x in item[:2]]
    return _lookup(tl, cong_cu='bai_hat', args={'bai': name_val}, muc=item if len(item) > 1 else None, thuc_the=ents, tam={'loai': 'bai', 'ten': name_val}, su_kien=[tl])
PRON_SONG = re.compile('(?<!\\w)(?:nó|bài (?:hát )?(?:đó|này|ấy|kia)|ca khúc (?:đó|này|ấy))(?!\\w)', re.I)
PRON_PERSON = re.compile('(?<!\\w)(?:anh ấy|cô ấy|chị ấy|ông ấy|bà ấy|em ấy|bạn ấy|anh ta|cô ta|người (?:này|đó|ấy)|ca sĩ (?:này|đó|ấy)|nhạc sĩ (?:này|đó|ấy)|nhóm (?:này|đó|ấy)|ảnh|cổ|ổng|bả|nó)(?!\\w)', re.I)
PRON_THEY = re.compile('(?<!\\w)(?:họ|hai người(?: này| đó| ấy)?|cả hai)(?!\\w)', re.I)

def rewrite_rule(qs, history):
    temp = next((t.get('tam') for t in reversed(history or []) if isinstance(t.get('tam'), dict)), None)
    if not temp:
        return (qs, None)
    if temp.get('loai') == 'bai' and PRON_SONG.search(qs):
        return (PRON_SONG.sub(f'bài «{temp['ten']}»', qs, 1), None)
    ds = [x for x in temp.get('ds') or [] if x.get('id') in ID_SET]
    if temp.get('loai') == 'nguoi' and ds:
        if len(ds) >= 2 and PRON_THEY.search(qs):
            return (PRON_THEY.sub(f'{ds[0]['ten']} và {ds[1]['ten']}', qs, 1), None)
        if len(ds) == 1 and PRON_PERSON.search(qs):
            return (PRON_PERSON.sub(ds[0]['ten'], qs, 1), ds[0]['id'])
    return (qs, None)

def rewrite_llm(qs, history):
    hs = '\n'.join((f'Hỏi: {t.get('q', '')}\nĐáp: {GUARD.clean(str(t.get('a', '')), 200)}' for t in (history or [])[-2:]))
    sysm = 'Viết lại câu hỏi CUỐI thành câu hỏi độc lập, đủ nghĩa khi đứng một mình: thay đại từ (nó, anh ấy, bài đó, họ…) và phần bị lược bằng tên người / tên bài cụ thể lấy từ hội thoại. Không thêm thông tin khác, không trả lời. Chỉ trả JSON {"cau_hoi": "..."}.\n' + GUARD.INSTRUCTION_SAFETY
    out = call_llm([{'role': 'system', 'content': sysm}, {'role': 'user', 'content': hs + '\nCâu hỏi cuối: ' + qs}], 80, json_mode=True)
    try:
        c = GUARD.check_question(json.loads(re.search('\\{.*\\}', out, re.S).group(0)).get('cau_hoi', ''))[0]
        return c if c and (find_entity(c) or find_song(c)) else qs
    except Exception:
        return qs
RE_GREET = re.compile('^\\s*(?:xin\\s+)?(?:chào|hello|hi|hey|alo)\\b|^\\s*(?:bạn|em|bot)\\s+(?:là ai|làm được gì|biết gì|giúp được gì)|hỏi (?:được )?(?:gì|những gì)\\s*\\??\\s*$', re.I)
RE_CAM_ON = re.compile('^\\s*(?:cảm ơn|cám ơn|thanks|thank you|tks|ok(?:e|ay)?|được rồi|hay quá|tuyệt)\\b', re.I)
RE_GOODBYE = re.compile('^\\s*(?:tạm biệt|bye|goodbye|hẹn gặp lại)\\b', re.I)
RE_FIX = re.compile('^\\s*(?:không phải|ko phải|k phải|chứ không phải|nhầm rồi|sai rồi|không,|ý (?:tôi|mình|em|tớ) là|ý là)\\s*,?\\s*', re.I)
TEMPLATE = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'cau_mau_intl.json' if DOM.INTL else 'cau_mau.json')))
KW_QH = 'noi|lien quan|lien he|quen|biet nhau|nhac si|sang tac|viet|song ca|hat|hoc tro|thay|hlv|cong ty|hang|chung|cung|giong|khac|so sanh|goi y|ket noi|ai|gi|nao'
HINT = [('chan_dung', None, 'Giới thiệu về {t}'), ('nhac_si_cua', '(n)<-[:SANG_TAC]-()', 'Ai viết bài cho {t}?'), ('hat_nhac_cua', '(n)-[:SANG_TAC]->()', '{t} viết bài cho ai?'), ('song_ca_cua', '(n)-[:SONG_CA]-()', '{t} song ca với ai?'), ('hoc_tro_cua', '(n)-[:THAY_TRO]->()', 'Học trò của {t} là ai?'), ('thay_cua', '(n)<-[:THAY_TRO]-()', '{t} là học trò của ai?'), ('cung_cong_ty', '(n)-[:TRUC_THUOC|THUOC_HANG_DIA]->()', 'Ai cùng công ty với {t}?')]

def next_suggestions(x, tool):
    r = q('MATCH (n:Entity {node_id:$x}) RETURN n.name AS name', x=x)
    if not r:
        return []
    t = _orig(r[0]['name'])
    out = []
    for tl, pat, tmpl in HINT:
        if tl == tool:
            continue
        c = 1 if not pat else q(f'MATCH {pat} WHERE n.node_id=$x RETURN count(*) AS c', x=x)[0]['c']
        if c:
            out.append((c if pat else 0.5, {'q': tmpl.format(t=t), 'chon_id': x}))
    out.sort(key=lambda z: -z[0])
    return [o for _, o in out[:3]]

def _lookup(tl, **kw):
    d = {'tra_loi': tl, 'cong_cu': None, 'args': {}, 'su_kien': [], 'nguon': [], 'muc': None, 'muc_do': 'ngan', 'wiki_moi': None, 'du_lieu': {}, 'via': 'luat', 'thuc_the': [], 'kiem_chung': None, 'doi_chieu': None, 'cong_cu_slm': None}
    d.update(kw)
    return d
WHOLE_NETWORK_RE = 'toan mang|ca mang|cac cong dong|nhung cong dong|cong dong lon|cong dong nao|cac nhom|nhom nao|cum nao|cac cum|xu huong|dong nhac nao|cac dong nhac|gioi nghe si|tong quan|noi bat nhat|lon nhat|cau noi giua'

def rule_parse(qs):
    e = find_entity(qs)
    b = ' ' + re.sub('[^\\w\\s]', ' ', strip_accents(qs)) + ' '
    ids = [x['id'] for x in e]
    if not ids:
        return ('toan_mang', {})
    if len(ids) >= 2 and re.search('nhac si nao|nhac si chung|ai .*(?:sang tac|viet).* cho ca|(?:sang tac|viet).* cho ca|cung viet cho', b):
        return ('nhac_si_chung', {'a': ids[0], 'b': ids[1]})
    if len(ids) >= 2:
        return ('duong_noi', {'a': ids[0], 'b': ids[1]})
    x = {'x': ids[0]}
    pos_x = b.find(' ' + strip_accents(re.sub('\\s*\\(.*?\\)\\s*$', '', e[0]['name'])) + ' ')
    if re.search('toan mang|ca mang', b):
        return ('toan_mang', {})
    if re.search('(?:hoc tro|thi sinh|hlv|thay) cua ai|(?:hoc tro|thi sinh) cua doi|ai la (?:thay|hlv) cua|(?:thay|hlv) cua .* la ai|o doi (?:cua )?ai|thuoc doi', b):
        return ('thay_cua', x)
    if re.search('hoc tro|thi sinh|doi cua|huan luyen|\\bhlv\\b', b):
        return ('hoc_tro_cua', x)
    if re.search('cung cong ty|cung trung tam|cung hang|cong ty|trung tam (?:bang|bang nhac|asia|thuy nga|van son|lang van|hai au|ca dao)|hang dia|quan ly', b):
        return ('cung_cong_ty', x)
    if re.search('cong dong|\\bcum\\b|nhom anh huong|hat nhan', b):
        return ('cong_dong_cua', x)
    if re.search('goi y|nen hop tac|nen song ca|chua tung|ban cua ban|ket noi moi', b):
        return ('ban_cua_ban', x)
    if re.search('song ca|hat cung|hop tac', b):
        return ('song_ca_cua', x)
    m = re.search('(?:viet|sang tac)(?: bai| nhac| bai hat)? cho|\\bnhac si (?:nao|cua)\\b', b)
    if m:
        return ('nhac_si_cua' if pos_x > m.start() or 'nhac si nao' in b else 'hat_nhac_cua', x)
    m = re.search('\\bhat (?:nhac|bai) cua\\b|\\bthe hien (?:sang tac|bai|nhac) cua\\b|\\btrinh bay (?:bai|nhac) cua\\b', b)
    if m:
        return ('hat_nhac_cua' if pos_x > m.start() else 'nhac_si_cua', x)
    if re.search('\\bai hat\\b|ca si nao hat|\\bca si nao\\b', b):
        return ('hat_nhac_cua', x)
    return ('chan_dung', x)

def run_tool(tool, args):
    x = args.get('x')
    if tool == 'duong_noi':
        if args.get('a') == args.get('b'):
            return (['Hai tên trong câu hỏi là cùng một người.'], {'paths': []})
        ps = path(args['a'], args['b'], 3)
        facts = [f'Khoảng cách ngắn nhất: {ps[0]['buoc']} bước'] if ps else ['Không tìm thấy đường nối trong phạm vi 6 bước.']
        ng = [None]
        done = set()
        for p in ps:
            for i, r in enumerate(p['rels']):
                a_, b_ = (p['nodes'][i], p['nodes'][i + 1])
                s_, t_ = (a_, b_) if r['s'] == a_['id'] else (b_, a_)
                f_ = f'{s_['name']} —{LABEL.get(r['rel'], (r['rel'],))[0]}→ {t_['name']}' + (f' (bài: {r['bai']})' if r['bai'] else '') + (f' [trích: {r['trich'][:120]}]' if r['trich'] else '')
                prov = r.pop('prov', '')
                if f_ in done:
                    continue
                done.add(f_)
                facts.append(f_)
                ng.append(edge_source({'provenance_json': prov, 'trich': r['trich']}))
        return (facts, {'paths': ps, 'nguon': ng})
    if tool == 'nhac_si_chung':
        rows = q('MATCH (c:Entity)-[r1:SANG_TAC]->(a:Entity {node_id: $a}), (c)-[r2:SANG_TAC]->(b:Entity {node_id: $b}) RETURN c.node_id AS id, c.name AS name, coalesce(c.pagerank,0) AS pr, r1.bai AS bai_a, r2.bai AS bai_b, a.name AS an, b.name AS bn, properties(r1) AS p1, properties(r2) AS p2 ORDER BY pr DESC LIMIT 15', a=args['a'], b=args['b'])

        def _merge(x, y):
            if not x or not y:
                return x or y
            return {'trang': (x['trang'] + [t for t in y['trang'] if t not in x['trang']])[:3], 'trich': x['trich'] or y['trich']}
        ng = [None] + [_merge(edge_source(r.pop('p1')), edge_source(r.pop('p2'))) for r in rows]
        total = q('MATCH (c:Entity)-[:SANG_TAC]->(a:Entity {node_id: $a}), (c)-[:SANG_TAC]->(b:Entity {node_id: $b}) RETURN count(DISTINCT c) AS c', a=args['a'], b=args['b'])[0]['c']
        if not total:
            return (['Trong đồ thị không có nhạc sĩ nào sáng tác cho cả hai.'], {'rows': []})
        return ([f'Tổng cộng: {total} nhạc sĩ sáng tác cho cả hai' + (' (bên dưới chỉ nêu một phần)' if total > len(rows) else '')] + [f'{r['name']} sáng tác cho {r['an']} (bài: {r['bai_a'] or '?'}) và cho {r['bn']} (bài: {r['bai_b'] or '?'})' for r in rows], {'rows': rows, 'nguon': ng})
    if tool in ('hat_nhac_cua', 'nhac_si_cua', 'song_ca_cua'):
        cy = {'hat_nhac_cua': 'MATCH (n:Entity {node_id: $x})-[r:SANG_TAC]->(m:Entity)', 'nhac_si_cua': 'MATCH (m:Entity)-[r:SANG_TAC]->(n:Entity {node_id: $x})', 'song_ca_cua': "MATCH (n:Entity {node_id: $x})-[r]-(m:Entity) WHERE type(r) IN ['SONG_CA', 'HOP_CA']"}[tool]
        rows = q(cy + " RETURN n.name AS n, m.node_id AS id, m.name AS name, coalesce(m.pagerank,0) AS pr, coalesce(r.bai,'') AS bai, coalesce(r.so_nguoi, 0) AS k, coalesce(r.trong_so,1.0) AS w, type(r) AS rel, properties(r) AS p ORDER BY pr DESC LIMIT 25", x=x)
        _hf = lambda r: 'hop_ca' if RM.is_group_number(r['rel'], (r.get('p') or {}).get('hinh_thuc')) else next((h for h in [(r.get('p') or {}).get('hinh_thuc')] if isinstance(h, str)), None)
        for r in rows:
            r['hf'] = _hf(r)
        ng = [node_source(x)] + [edge_source(r.pop('p')) for r in rows]
        verb = {'hat_nhac_cua': 'sáng tác cho', 'nhac_si_cua': 'hát bài của', 'song_ca_cua': 'song ca với'}[tool]
        total = q(cy + ' RETURN count(DISTINCT m) AS c', x=x)[0]['c']
        dv = {'hat_nhac_cua': 'ca sĩ / nhóm', 'nhac_si_cua': 'nhạc sĩ', 'song_ca_cua': 'người'}[tool]
        if tool == 'song_ca_cua':
            typ = {}
            for r in q(cy + ' RETURN DISTINCT m.node_id AS id, type(r) AS rel, properties(r) AS p', x=x):
                typ.setdefault(_hf(r) or 'song_ca', set()).add(r['id'])
            hc = typ.pop('hop_ca', set())
            primary = set().union(*typ.values()) if typ else set()
            label = {'song_ca': 'song ca (hai người) với', 'featuring': 'góp giọng (featuring) với'}
            opening = [f'Tổng cộng trong đồ thị: ⟨X⟩ song ca / featuring với {len(primary)} người (không tính hợp ca)' + (f'; ngoài ra hát chung trong tiết mục hợp ca với {len(hc - primary)} người khác' if hc - primary else '') + ' (bên dưới chỉ nêu một phần, ưu tiên PageRank cao)']
            return (opening + [f'{r['n']} {('hát chung trong tiết mục hợp ca với' if r['hf'] == 'hop_ca' else label.get(r['hf'], verb))} {r['name']}' + (f' (bài: {r['bai']})' if r['bai'] else '') + (f' [tiết mục {r['k']} người]' if r['k'] and r['k'] > 2 else '') for r in rows], {'rows': rows, 'nguon': ng})
        return ([f'Tổng cộng trong đồ thị: ⟨X⟩ {verb} {total} {dv} (bên dưới chỉ nêu một phần, ưu tiên PageRank cao)'] + [f'{r['n']} {verb} {r['name']}' + (f' (bài: {r['bai']})' if r['bai'] else '') + (f' [tiết mục {r['k']} người]' if r['k'] and r['k'] > 2 else '') for r in rows], {'rows': rows, 'nguon': ng})
    if tool == 'ban_cua_ban':
        rows = q("MATCH (n:Entity {node_id: $x})-[:SONG_CA]-(f:Entity)-[:SONG_CA]-(m:Entity) WHERE m <> n AND NOT (n)-[:SONG_CA]-(m) AND m.type = 'NGUOI' WITH m, collect(DISTINCT f.name) AS qua, count(DISTINCT f) AS c WHERE c >= 2 RETURN m.node_id AS id, m.name AS name, c, qua[..4] AS qua, coalesce(m.pagerank,0) AS pr ORDER BY c DESC, pr DESC LIMIT 12", x=x)
        total = q("MATCH (n:Entity {node_id: $x})-[:SONG_CA]-(f:Entity)-[:SONG_CA]-(m:Entity) WHERE m <> n AND NOT (n)-[:SONG_CA]-(m) AND m.type = 'NGUOI' WITH m, count(DISTINCT f) AS c WHERE c >= 2 RETURN count(m) AS c", x=x)[0]['c']
        return ([f'Tổng cộng: {total} người được gợi ý (bên dưới chỉ nêu một phần)'] + [f'{r['name']} chưa song ca với ⟨X⟩ nhưng đã song ca với {r['c']} bạn song ca của ⟨X⟩: {', '.join(r['qua'])}' for r in rows], {'rows': rows})
    if tool == 'hoc_tro_cua':
        rows = q("MATCH (n:Entity {node_id: $x})-[t:THAY_TRO]->(s:Entity) OPTIONAL MATCH (c:Entity)-[r:SANG_TAC]->(s) RETURN s.node_id AS id, s.name AS name, coalesce(t.cuoc_thi,'') AS cuoc_thi, coalesce(s.pagerank,0) AS pr, collect(DISTINCT c.name)[..5] AS nhac_si, properties(t) AS p ORDER BY pr DESC LIMIT 20", x=x)
        ng = [node_source(x)] + [edge_source(r.pop('p')) for r in rows]
        total = q('MATCH (n:Entity {node_id: $x})-[:THAY_TRO]->(s:Entity) RETURN count(DISTINCT s) AS c', x=x)[0]['c']
        return ([f'Tổng cộng: ⟨X⟩ là thầy/HLV của {total} người (bên dưới chỉ nêu một phần, ưu tiên PageRank cao)'] + [f'⟨X⟩ là thầy/HLV của {r['name']}' + (f' ({r['cuoc_thi']})' if r['cuoc_thi'] else '') + (f'; nhạc sĩ sáng tác cho {r['name']}: {', '.join(r['nhac_si'])}' if r['nhac_si'] else '') for r in rows], {'rows': rows, 'nguon': ng})
    if tool == 'cung_cong_ty':
        own = q("MATCH (n:Entity {node_id: $x})-[r:TRUC_THUOC|CONG_TAC_TAI|THUOC_HANG_DIA]->(c:Entity) RETURN c.name AS c, type(r) AS rel, coalesce(r.trang_thai,'') AS tt", x=x)
        facts, rows_all = ([], [])
        for rels, label in (('TRUC_THUOC|CONG_TAC_TAI', 'cùng công ty / trung tâm quản lý'), ('THUOC_HANG_DIA', 'cùng hãng phát hành (chỉ phát hành qua hãng, không phải ký quản lý)')):
            cy = f"MATCH (n:Entity {{node_id: $x}})-[:{rels}]->(c:Entity)<-[:{rels}]-(m:Entity) WHERE m <> n AND m.type IN ['NGUOI','NHOM_NHAC'] "
            total = q(cy + 'RETURN count(DISTINCT m) AS c', x=x)[0]['c']
            rows = q(cy + 'OPTIONAL MATCH (n)-[h:SONG_CA|SANG_TAC|HOP_TAC]-(m) RETURN c.name AS cong_ty, m.node_id AS id, m.name AS name, coalesce(m.pagerank,0) AS pr, collect(DISTINCT type(h)) AS hop_tac ORDER BY size(hop_tac) DESC, pr DESC LIMIT 15', x=x)
            facts.append(f'Tổng cộng: {total} nghệ sĩ {label} với ⟨X⟩' + (' (bên dưới chỉ nêu một phần)' if total > len(rows) else ''))
            facts += [f'{r['name']} {label.split(' (')[0]} {r['cong_ty']} với ⟨X⟩' + (f'; đã hợp tác: {', '.join((LABEL[h][0] for h in r['hop_tac']))}' if r['hop_tac'] else '; chưa thấy hợp tác trực tiếp') for r in rows]
            rows_all += rows
        facts = facts[:1] + [f'⟨X⟩ {LABEL[o['rel']][0]} {o['c']}' + (f' (trạng thái: {o['tt']})' if o['tt'] else '') for o in own] + facts[1:]
        if not own:
            facts = ['Trong đồ thị, ⟨X⟩ chưa có quan hệ với công ty / trung tâm / hãng nào.']
        return (facts, {'rows': rows_all})
    if tool == 'thay_cua':
        rows = q("MATCH (t:Entity)-[r:THAY_TRO]->(n:Entity {node_id: $x}) RETURN t.node_id AS id, t.name AS name, coalesce(r.cuoc_thi,'') AS cuoc_thi, coalesce(t.pagerank,0) AS pr, properties(r) AS p ORDER BY pr DESC", x=x)
        ng = [node_source(x)] + [edge_source(r.pop('p')) for r in rows]
        if not rows:
            return (['Trong đồ thị không có ai là thầy / HLV của ⟨X⟩.'], {'rows': []})
        return ([f'Tổng cộng: ⟨X⟩ có {len(rows)} thầy / HLV'] + [f'{r['name']} là thầy/HLV của ⟨X⟩' + (f' ({r['cuoc_thi']})' if r['cuoc_thi'] else '') for r in rows], {'rows': rows, 'nguon': ng})
    if tool == 'cong_dong_cua':
        p = portrait(x)
        cd = p['cong_dong']
        if not cd:
            return (['⟨X⟩ không nằm trong lớp mạng người–người (không có cạnh người–người).'], {})
        return ([f'⟨X⟩ thuộc cộng đồng #{cd['id']} «{cd.get('tieu_de') or cd['ten']}» ({cd['so_node']} người, mật độ {cd['mat_do']})', f'Người có PageRank cao nhất trong cộng đồng: {', '.join((x_['name'] for x_ in cd['pagerank_cao'] if x_.get('name')))}', f'Hạt nhân (k-core {cd['k_core_cum']} trong cụm, {cd['so_hat_nhan']} người; nêu {len(cd['hat_nhan_ten'])} người PageRank cao nhất): {', '.join(cd['hat_nhan_ten'])}' if cd['so_hat_nhan'] else 'Cụm không có nhóm hạt nhân (k-core trong cụm = 1).', f'⟨X⟩ {('NẰM' if cd['x_trong_hat_nhan'] else 'KHÔNG nằm')} trong nhóm hạt nhân của cộng đồng', f'⟨X⟩: PageRank hạng {p['chi_so']['pagerank_hang']}/{p['chi_so']['so_nguoi']}, k-core {p['chi_so']['core']}'] + ([f'Báo cáo cộng đồng #{cd['id']} «{cd['tieu_de']}»: {cd['tom_tat']}'] if cd.get('tom_tat') else []), {'cong_dong': cd})
    p = portrait(x)
    nd, cs = (p['node'], p['chi_so'] or {})
    facts = [f'{nd['name']} – nghề: {profession_vi(nd)}']
    if cs:
        facts.append(f'PageRank hạng {cs['pagerank_hang']}/{cs['so_nguoi']}, bậc người–người {cs['bac_nguoi']}, k-core {cs['core']}, cộng đồng #{cs['cong_dong']}')
        if cs.get('vai_tro_mang'):
            facts.append(f'vai trò trong mạng: {cs['vai_tro_mang']} – {VT_ERROR.get(cs['vai_tro_mang'], '')}; hạng {cs['hang_cong_dong']} trong cộng đồng; quan hệ trực tiếp với {cs['bac_nguoi']} người')
    for g, L in p['nhom'].items():
        facts.append(f'{g}: ' + '; '.join((f'{r['nhan']} {r['other']['name']}' + (f' ({r['bai']})' if r['bai'] else '') for r in L[:6])))
    nx_ = node_source(x)
    return (facts, {'portrait': True, 'nguon': [nx_] + ([None] if cs else []) + [nx_] * (len(facts) - 1 - (1 if cs else 0))})

def _word(s):
    return {w for w in re.findall('\\w+', strip_accents(s)) if len(w) > 1}

def spans_in_sentence(qs):
    b, out, seen = (' ' + re.sub('\\s+', ' ', re.sub('[^\\w\\s–-]', ' ', strip_accents(qs))) + ' ', [], set())
    for cid, bc in sorted(REPORT.items(), key=lambda x: -x[1]['so_node']):
        for part in re.split(' – | · ', bc['tieu_de']):
            part = strip_accents(re.sub('\\s*\\(.*?\\)', '', part)).strip()
            if len(part) >= 4 and part not in ('cum nho',) and (not re.search('sang tac|thanh vien|song ca|thi sinh|hop tac|gia dinh|thay', part)) and (' ' + part + ' ' in b) and (cid not in out) and (part not in seen):
                out.append(cid)
                seen.add(part)
    return out

def whole_network(qs, k_map=3, use_llm=True):
    L = sorted(REPORT.values(), key=lambda b: -b.get('do_quan_trong', 0))
    if not L:
        return (['Chưa có báo cáo cộng đồng (chạy app/analytics/community_report.py).'], {})
    L = [b for b in L if b['so_node'] >= 4] or L
    bq = strip_accents(qs)
    cs = spans_in_sentence(qs)
    ask_sentence_join = re.search('cau noi|noi voi|lien ket|giua|qua nhung ai', bq)
    if len(cs) == 1 and (not ask_sentence_join):
        b = REPORT[cs[0]]
        pre = f'Cộng đồng #{b['id']} «{b['tieu_de']}»'
        facts = [f'{pre}: {b['so_node']} người/nhóm. {b['tom_tat']}'] + [f'{pre} – {x}' for x in b.get('diem_chinh', [])]
        facts += [f'{pre} – {x}' for x in b.get('su_kien', []) if x.startswith(('Loại quan hệ', 'Dòng nhạc', 'Thành phần nghề', 'Người làm cầu nối', 'Cặp cộng tác'))]
        return (facts, {'cong_dong_ids': [b['id']], 'map': None, 'che_do': 'mot_cong_dong'})
    if re.search('(?:nhung|cac) cong dong|cong dong (?:lon|nao)|cac cum|cum nao|tong quan|cau truc cong dong', bq) and (not cs):
        facts = [f'Mạng người–người có {len(SNA['cong_dong'])} cộng đồng Louvain (modularity Q {SNA['Q']}); xếp theo số người giảm dần dưới đây.']
        for b in sorted(REPORT.values(), key=lambda b: -b['so_node'])[:8]:
            qh = next((x.split(': ', 1)[1].split(', ')[0] for x in b.get('su_kien', []) if x.startswith('Loại quan hệ')), '')
            tt = next((x.split(': ', 1)[1] for x in b.get('su_kien', []) if x.startswith('Trung tâm nhất')), '')
            tt = ', '.join((re.sub('\\s*\\(#.*', '', y).strip() for y in tt.split('), ')[:3]))
            facts.append(f'Cộng đồng #{b['id']} «{b['tieu_de']}»: {b['so_node']} người/nhóm; quan hệ nhiều nhất: {qh}; trung tâm nhất: {tt}.')
        return (facts, {'cong_dong_ids': [b['id'] for b in sorted(REPORT.values(), key=lambda b: -b['so_node'])[:8]], 'map': None, 'che_do': 'tong_quan'})
    lc = []
    if cs and (len(cs) >= 2 or ask_sentence_join):
        lc = [x for x in LINK_PHRASE if all((re.search(f'#{c}\\b', x) for c in cs[:2]))] if len(cs) >= 2 else [x for x in LINK_PHRASE if re.search(f'#{cs[0]}\\b', x)][:3]
    if not LLM_URL or not use_llm:
        tq = _word(qs)
        L2 = sorted(L, key=lambda b: (-len(tq & _word(b['tieu_de'] + ' ' + b['tom_tat'] + ' ' + ' '.join(b.get('diem_chinh', [])))), -b.get('do_quan_trong', 0)))[:5 - min(len(lc), 3)]
        return (lc[:3] + [f'Cộng đồng #{b['id']} «{b['tieu_de']}» ({b['so_node']} người): {b['tom_tat']}' for b in L2], {'cong_dong_ids': cs[:2] + [b['id'] for b in L2], 'map': None, 'che_do': 'cau_noi' if lc else 'tu_khoa'})
    team = [L[i::k_map] for i in range(k_map)]
    if LINK_PHRASE:
        team.append([{'id': 0, 'tieu_de': 'Cầu nối giữa các cộng đồng lớn', 'so_node': '–', 'do_quan_trong': 10, 'tom_tat': 'Số cạnh nối giữa từng cặp cộng đồng và những người nối nhiều nhất.', 'diem_chinh': LINK_PHRASE[:15]}])

    def _ids_of(y):
        v = y.get('cong_dong') or []
        v = v if isinstance(v, list) else [v]
        out = []
        for i in v:
            if isinstance(i, (int, float)):
                out.append(int(i))
            else:
                out += [int(x) for x in re.findall('\\d+', str(i))]
        return out

    def _score(y):
        try:
            return float(y.get('diem') or 0)
        except (TypeError, ValueError):
            return 0.0

    def map_one(grp):
        ctx = '\n\n'.join((f'[#{b['id']}] {b['tieu_de']} ({b['so_node']} người, độ quan trọng {b.get('do_quan_trong')}/10)\n{b['tom_tat']}\n' + '\n'.join(('- ' + x for x in b.get('diem_chinh', []))) for b in grp))
        out = call_llm([{'role': 'system', 'content': DOM.ap('Bạn đọc các BÁO CÁO CỘNG ĐỒNG của mạng nghệ sĩ âm nhạc Việt Nam và rút ra các ý giúp trả lời câu hỏi. Chỉ dùng thông tin trong báo cáo. Trả JSON {"y": [{"noi_dung": "một ý ngắn có số liệu/tên", "cong_dong": [id], "diem": 0-100}]}; diem = mức hữu ích cho câu hỏi; không có gì liên quan thì trả {"y": []}.')}, {'role': 'user', 'content': f'Câu hỏi: {qs}\n\nBáo cáo:\n{ctx}'}], 600, json_mode=True)
        try:
            ys = [y for y in json.loads(re.search('\\{.*\\}', out, re.S).group(0)).get('y', []) if isinstance(y, dict) and y.get('noi_dung')]
        except Exception:
            return []
        src = [ctx] + [x for b in grp for x in b.get('su_kien', [])]
        by_id = {b['id']: [b['tom_tat']] + b.get('diem_chinh', []) + b.get('su_kien', []) for b in grp}
        ok = []
        for y in ys:
            y['noi_dung'] = str(y['noi_dung'])
            cid = [i for i in _ids_of(y) if i in by_id]
            src_y = [x for i in cid for x in by_id[i]] if cid else src
            wrong = CLAIM.wrong_numbers(y['noi_dung'], src_y) + CLAIM.wrong_names(y['noi_dung'], src_y)
            if wrong:
                MAP_DROPPED.append({'y': y['noi_dung'], 'loi': wrong})
            else:
                ok.append(y)
        return ok
    from concurrent.futures import ThreadPoolExecutor
    MAP_DROPPED = []
    with ThreadPoolExecutor(len(team)) as ex:
        ys = [y for r in ex.map(map_one, team) for y in r]
    ys = sorted(ys, key=lambda y: -_score(y))
    ys = [y for y in ys if _score(y) > 0][:12]
    if lc:
        ys = [{'noi_dung': x, 'cong_dong': cs[:2], 'diem': 100, 'cau_noi': True} for x in lc] + ys[:4]
    if not ys:
        return ([f'Cộng đồng #{b['id']} «{b['tieu_de']}» ({b['so_node']} người): {b['tom_tat']}' for b in L[:5]], {'cong_dong_ids': [b['id'] for b in L[:5]], 'map': []})
    facts = [y['noi_dung'] + (' (cộng đồng ' + ', '.join((f'#{i}' for i in _ids_of(y) if i)) + ')' if any(_ids_of(y)) else '') for y in ys]
    ids = list(dict.fromkeys((i for y in ys for i in _ids_of(y) if i in REPORT)))
    return (facts, {'cong_dong_ids': ids, 'map': ys, 'map_bo': MAP_DROPPED})

def call_llm_stream_v1(messages, max_tokens=320):
    if not LLM_URL or time.time() < LLM_BROKEN['den']:
        return
    body = {'model': LLM_MODEL, 'messages': messages, 'temperature': 0.3, 'max_tokens': max_tokens, 'stream': True, 'reasoning_effort': os.environ.get('LLM_REASONING', 'none')}
    try:
        req = urllib.request.Request(LLM_URL + '/chat/completions', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as f:
            inside_suspect = False
            for text_line in f:
                text_line = text_line.decode('utf-8', 'ignore').strip()
                if not text_line.startswith('data:'):
                    continue
                d = text_line[5:].strip()
                if d == '[DONE]':
                    break
                t = (json.loads(d).get('choices') or [{}])[0].get('delta', {}).get('content') or ''
                if '<think>' in t:
                    inside_suspect = True
                if inside_suspect:
                    if '</think>' in t:
                        inside_suspect, t = (False, t.split('</think>', 1)[1])
                    else:
                        continue
                if t:
                    yield t
    except Exception as ex:
        LLM_BROKEN['den'] = time.time() + 60
        print('LLM lỗi (luồng):', ex, '– tạm bỏ qua LLM 60 giây', flush=True)
LLM_BROKEN = {'den': 0.0}
LLM_TIMEOUT = float(os.environ.get('LLM_TIMEOUT', '25'))
LLM_NUM_CTX = int(os.environ.get('LLM_NUM_CTX', '8192'))
LLM_SEED = int(os.environ.get('LLM_SEED', '20261214'))
LLM_KEEP_ALIVE = os.environ.get('LLM_KEEP_ALIVE', '-1')
LLM_KEEP_ALIVE = int(LLM_KEEP_ALIVE) if re.fullmatch('-?\\d+', LLM_KEEP_ALIVE) else LLM_KEEP_ALIVE

def ollama_chat(messages, max_tokens=700, temperature=0.2, cb=None, timeout=None, reason=None):
    base = re.sub('/v1/?$', '', LLM_URL or '')
    if os.environ.get('LLM_XAC_DINH') == '1':
        temperature = 0
    opts = {'num_ctx': LLM_NUM_CTX, 'num_predict': max_tokens, 'temperature': temperature, 'seed': LLM_SEED}
    if os.environ.get('LLM_XAC_DINH') == '1':
        opts['top_k'] = 1
    if temperature == 0:
        opts['top_k'] = 1
    body = {'model': LLM_MODEL, 'messages': messages, 'stream': cb is not None, 'think': False, 'keep_alive': LLM_KEEP_ALIVE, 'options': opts}
    req = urllib.request.Request(base + '/api/chat', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout or LLM_TIMEOUT) as f:
        if cb is None:
            d = json.load(f)
            DLG.log_llm(d, time.time() - t0, reason)
            DLG.log_context(messages, d)
            return d['message']['content']
        out, ending = ([], {})
        for text_line in f:
            d = json.loads(text_line.decode('utf-8', 'ignore') or '{}')
            t = (d.get('message') or {}).get('content') or ''
            if t:
                out.append(t)
                try:
                    cb(t)
                except Exception:
                    pass
            if d.get('done'):
                ending = d
                break
        DLG.log_llm(ending, time.time() - t0, reason)
        DLG.log_context(messages, ending)
        return ''.join(out)

def call_llm_stream(messages, max_tokens=700, cb=None):
    if not LLM_URL or time.time() < LLM_BROKEN['den']:
        return None
    if DLG.STEP_LLM.get() == 'viet_lai' and (not DLG.may_rewrite()):
        DLG.log_llm({}, 0.0, 'het_ngan_sach', step='bo_qua_viet_lai')
        return None
    try:
        return re.sub('(?s)<think>.*?</think>', '', ollama_chat(messages, max_tokens, 0.2, cb) or '').strip()
    except Exception as ex:
        LLM_BROKEN['den'] = time.time() + 60
        print('LLM lỗi (dòng):', ex, '– tạm bỏ qua LLM 60 giây', flush=True)
        return None

def call_llm(messages, max_tokens=700, json_mode=False):
    if not LLM_URL or time.time() < LLM_BROKEN['den']:
        return None
    if DLG.STEP_LLM.get() == 'viet_lai' and (not DLG.may_rewrite()):
        DLG.log_llm({}, 0.0, 'het_ngan_sach', step='bo_qua_viet_lai')
        return None
    if os.environ.get('LLM_GOC', '1') == '1' and (not json_mode or os.environ.get('LLM_JSON_GOC', '1') == '1'):
        try:
            return re.sub('(?s)<think>.*?</think>', '', ollama_chat(messages, max_tokens, 0.2) or '').strip()
        except Exception as ex:
            LLM_BROKEN['den'] = time.time() + 60
            print('LLM lỗi:', ex, '– tạm bỏ qua LLM 60 giây', flush=True)
            return None
    body = {'model': LLM_MODEL, 'messages': messages, 'temperature': 0.2, 'max_tokens': max_tokens, 'reasoning_effort': os.environ.get('LLM_REASONING', 'none')}
    if json_mode:
        body['response_format'] = {'type': 'json_object'}
    try:
        req = urllib.request.Request(LLM_URL + '/chat/completions', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
        t0_ = time.time()
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as f:
            out = json.load(f)['choices'][0]['message']['content']
        DLG.log_llm({}, time.time() - t0_, 'api_v1_khong_num_ctx')
        return re.sub('(?s)<think>.*?</think>', '', out).strip()
    except Exception as ex:
        LLM_BROKEN['den'] = time.time() + 60
        print('LLM lỗi:', ex, '– tạm bỏ qua LLM 60 giây', flush=True)
        return None
RE_SINH = re.compile('sinh năm|năm sinh|bao nhiêu tuổi|mấy tuổi|sinh ngày|sinh vào|sinh khi nào|tuổi của', re.I)
RE_TIME = re.compile('năm nào|năm bao nhiêu|khi nào|bao giờ|lúc nào|thời điểm|từ năm|vào năm|bao lâu|mấy năm|năm mấy|ra mắt|debut|bắt đầu sự nghiệp|vào nghề', re.I)
RE_DETAIL = re.compile('chi tiết|đầy đủ|liệt kê|tất cả|kể hết|toàn bộ|danh sách|những ai|các ai|kể về|giới thiệu|tiểu sử|cụ thể|nói rõ', re.I)
FORM = {'co_khong': "Câu hỏi Có/Không. Câu đầu chỉ là 'Có.' hoặc 'Không.', câu sau nêu một lý do lấy từ dữ kiện.", 'dem': "Câu hỏi số lượng. Trả lời bằng con số ở dòng 'Tổng cộng' trong một câu, kèm tối đa 3 tên làm ví dụ.", 'gioi_thieu': 'Viết một đoạn 3–4 câu như mở đầu bài bách khoa: nghề, dòng nhạc, rồi vài mối quan hệ tiêu biểu.', 'noi': 'Nói hai người nối với nhau qua những ai, theo đúng chuỗi trong dữ kiện.', 'chi_tiet': 'Trả lời đầy đủ trong 3–6 câu hoặc gạch đầu dòng.', 'ngan': 'Trả lời 1–2 câu, chỉ đúng điều được hỏi, nêu tối đa 4 tên.', 'toan_mang': 'Tóm tắt 3–5 ý chính, nêu tên cộng đồng khi nhắc tới.'}

def question_form(qs, tool, md):
    if tool == 'toan_mang':
        return 'toan_mang'
    if re.search('bao nhiêu|số lượng|\\bmấy (người|bài|học trò|ca sĩ|nhạc sĩ|nghệ sĩ)', qs, re.I):
        return 'dem'
    if re.search('\\bcó\\b.*\\bkhông\\s*\\??\\s*$|phải không|đúng không|có phải|đã từng .* chưa|chưa\\s*\\??\\s*$', qs, re.I):
        return 'co_khong'
    if tool == 'duong_noi':
        return 'noi'
    if tool == 'chan_dung' and re.search('giới thiệu|kể về|tiểu sử|là ai|thông tin về|chân dung|vị trí', qs, re.I):
        return 'gioi_thieu'
    return 'chi_tiet' if md == 'chi_tiet' else 'ngan'

def detail_level(qs):
    return 'chi_tiet' if RE_DETAIL.search(qs) else 'ngan'

class Question(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    question: str = Field(alias='cau_hoi')
    choose_id: str | None = Field(None, alias='chon_id')
    choose_tool: str | None = Field(None, validation_alias=AliasChoices('chon_tool', 'pick_tool', 'choose_tool'))
    conv_id: str | None = None
    history: list[dict] = Field([], validation_alias=AliasChoices('lich_su', 'history_log', 'history'))
    context: list[str] = Field([], validation_alias=AliasChoices('ngu_canh', 'context'))
    write_llm: bool = Field(True, alias='viet_llm')
    llm: bool = True
ASK_NEW = os.environ.get('HOI_MOI', '1') == '1'

def _legacy_ask(qs, tool, ids):
    r = _ask(Question(cau_hoi=qs, chon_tool=tool, chon_id=(ids or [None])[0], llm=True))
    if tool == 'duong_noi' and isinstance(r, dict) and (r.get('du_lieu') or {}).get('paths'):
        r['tra_loi'] = template_answer('duong_noi', r.get('su_kien') or [], r['du_lieu'])
    return r
REL_PERSON = ['SANG_TAC', 'SONG_CA', 'HOP_CA', 'THANH_VIEN', 'THAY_TRO', 'NGUOI_THAN']

def group_relations(ids, qs):
    nm = {r['id']: r['name'] for r in q('MATCH (m:Entity) WHERE m.node_id IN $ids RETURN m.node_id AS id, m.name AS name, m.type AS type', ids=ids)}
    ids = [i for i in ids if i in nm]
    S = lambda i: nm.get(i, i)
    only_compose = bool(re.search('(?i)viết|sáng tác|nhạc sĩ', qs)) and (not re.search('(?i)liên quan|quan hệ|kết nối', qs))
    only_sing = bool(re.search('(?i)song ca|hát cùng|hát chung', qs)) and (not only_compose)
    text_line, facts, extra, paths = ([], [], [], [])
    tr = q('MATCH (a:Entity)-[r]->(b:Entity) WHERE a.node_id IN $ids AND b.node_id IN $ids AND type(r) IN $rels RETURN a.node_id AS s, b.node_id AS t, type(r) AS rel, r.bai AS bai', ids=ids, rels=REL_PERSON)
    concat = {frozenset((r['s'], r['t'])) for r in tr}
    if not only_compose and (not only_sing):
        text_line.append(f'Quan hệ trực tiếp giữa {', '.join((S(i) for i in ids[:-1]))} và {S(ids[-1])}:')
        done = set()
        for r in tr:
            k = (r['s'], r['t'], r['rel'])
            if k in done:
                continue
            done.add(k)
            f_ = f'{S(r['s'])} {LABEL.get(r['rel'], (r['rel'],))[0]} {S(r['t'])}' + (f' (bài «{r['bai']}»)' if r.get('bai') else '')
            text_line.append('• ' + f_)
            facts.append(f_)
        if not done:
            text_line.append('• Mình chưa thấy ghi nhận quan hệ trực tiếp nào giữa các người này.')
        pair = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:] if frozenset((a, b)) not in concat][:10]
        if pair:
            from app.core import pipeline as PIPE
            for a, b in pair:
                ps = PIPE.indirect_paths(a, b)
                text_line.append(f'Mình chưa thấy ghi nhận {S(a)} và {S(b)} có quan hệ trực tiếp' + (', nhưng có liên hệ qua những nghệ sĩ khác:' if ps else '.'))
                for p in ps:
                    paths.append(p)
                    text_line.append('• ' + PIPE.path_lines([p])[0].lstrip('• '))
                    facts.append(PIPE.path_sentence(p))
    ask_all = bool(re.search('(?i)(?<!\\w)cả(?!\\w)', qs))

    def common_part(rows, verb_phrase, name_role):
        rows = [{**r, 'name': re.sub('\\s*\\(.*?\\)\\s*$', '', r['name'] or '')} for r in rows]
        all_ = [r for r in rows if len(r['xs']) == len(ids)]
        two_ = [r for r in rows if 2 <= len(r['xs']) < len(ids)]
        if all_:
            text_line.append(f'{('Có, ' if ask_all else '')}{len(all_)} {name_role} {verb_phrase} cả {len(ids)} người:')
            for r in all_:
                text_line.append(f'• {r['name']}')
                facts.append(f'{r['name']} {verb_phrase} cả {len(ids)} người')
                extra.append(r['id'])
        elif ask_all:
            text_line.append(f'Không, chưa có {name_role} nào trong đồ thị {verb_phrase} cả {len(ids)} người.')
        if two_:
            d_ = f'{('Ngoài ra, ' if all_ or ask_all else '')}{name_role} {verb_phrase} {('2' if len(ids) == 3 else 'từ 2')} người trong nhóm:'
            text_line.append(d_[0].upper() + d_[1:])
            for r in two_:
                f_ = f'{r['name']}: {', '.join((S(x) for x in r['xs']))}'
                text_line.append('• ' + f_)
                facts.append(f'{r['name']} {verb_phrase} {', '.join((S(x) for x in r['xs']))}')
                extra.append(r['id'])
        if not all_ and (not two_) and (not ask_all):
            text_line.append(f'Chưa có {name_role} nào trong đồ thị {verb_phrase} từ hai người trong nhóm trở lên.')
    if not only_sing:
        rows = q('MATCH (c:Entity)-[r:SANG_TAC]->(x:Entity) WHERE x.node_id IN $ids AND NOT c.node_id IN $ids WITH c, collect(DISTINCT x.node_id) AS xs WHERE size(xs) >= 2 RETURN c.node_id AS id, c.name AS name, xs, coalesce(c.pagerank,0) AS pr ORDER BY size(xs) DESC, pr DESC LIMIT 40', ids=ids)
        common_part(rows, 'viết bài cho', 'nhạc sĩ')
    if not only_compose:
        rows = q("MATCH (c:Entity)-[r]-(x:Entity) WHERE type(r) IN ['SONG_CA', 'HOP_CA'] AND x.node_id IN $ids AND NOT c.node_id IN $ids WITH c, collect(DISTINCT x.node_id) AS xs WHERE size(xs) >= 2 RETURN c.node_id AS id, c.name AS name, xs, coalesce(c.pagerank,0) AS pr ORDER BY size(xs) DESC, pr DESC LIMIT 40", ids=ids)
        common_part(rows, 'từng hát cùng', 'người')
    tl = '\n'.join(text_line)
    return (tl, facts, extra, paths)

def in_answer(tl, focus, extra):
    tb = ' ' + DLG.canon(tl) + ' '
    cands = list(dict.fromkeys(list(extra) + [r['id'] for r in q('MATCH (n:Entity)-[]-(m:Entity) WHERE n.node_id IN $f RETURN DISTINCT m.node_id AS id LIMIT 3000', f=list(focus))]))
    out = []
    for i in cands:
        if i not in ID_SET or i in focus:
            continue
        name_val = DLG.canon(re.sub('\\s*\\(.*\\)$', '', DLG.D['node'].get(i, {}).get('name') or ''))
        if len(name_val) >= 2 and re.search('(?<![\\w])' + re.escape(name_val) + '(?![\\w])', tb):
            out.append((i, name_val))
    retain = []
    focus_name = [DLG.canon(re.sub('\\s*\\(.*\\)$', '', DLG.D['node'].get(f, {}).get('name') or '')) for f in focus]
    for i, name_val in out:
        long_ = [t for t in [t_ for _, t_ in out] + focus_name if t and t != name_val and (name_val in t)]
        child = tb
        for t in long_:
            child = child.replace(' ' + t, ' ')
        if not long_ or re.search('(?<![\\w])' + re.escape(name_val) + '(?![\\w])', child):
            retain.append(i)
    return retain

def ego_ids(focus, per_rel=4, total=32):
    out = []
    for x in focus:
        rows = q("MATCH (n:Entity {node_id:$x})-[r]-(m:Entity) WHERE NOT type(r) IN ['THUOC_CONG_DONG'] AND m.node_id <> $x "
                 "RETURN type(r) AS rel, m.node_id AS id, coalesce(m.pagerank, 0) AS pr ORDER BY pr DESC LIMIT 400", x=x) or []
        per = {}
        for r in rows:
            if r['id'] in out or r['id'] in focus or per.get(r['rel'], 0) >= per_rel:
                continue
            per[r['rel']] = per.get(r['rel'], 0) + 1
            out.append(r['id'])
            if len(out) >= total:
                break
    return out


def graph_panel(focus, extra=(), paths=(), answer_only=False, only_edge=None, score_=frozenset(), asked=frozenset()):
    focus = [i for i in dict.fromkeys(focus) if i in ID_SET][:8] or [i for i in extra if i in ID_SET][:1]
    through = [n['id'] for p in paths for n in p['nodes'][1:-1]]
    ids = list(dict.fromkeys(focus + through + [i for i in extra if i in ID_SET]))[:44]
    if len(ids) == 1 and (not answer_only):
        ids += [r['id'] for r in q("MATCH (n:Entity {node_id:$x})-[r]-(m:Entity) WHERE type(r) IN $rels AND m.type IN ['NGUOI','NHOM_NHAC'] RETURN DISTINCT m.node_id AS id, coalesce(m.pagerank,0) AS pr ORDER BY pr DESC LIMIT 18", x=ids[0], rels=REL_PERSON)]
    if not ids:
        return None
    nodes = q('MATCH (m:Entity) WHERE m.node_id IN $ids RETURN m.node_id AS id, m.name AS name, m.type AS type, coalesce(m.pagerank,0) AS pr, m.cong_dong AS cd', ids=ids)
    ed = q('MATCH (a:Entity)-[r]->(b:Entity) WHERE a.node_id IN $ids AND b.node_id IN $ids AND type(r) IN $rels RETURN a.node_id AS s, b.node_id AS t, type(r) AS rel, r.bai AS bai, properties(r) AS p LIMIT 400', ids=ids, rels=sorted({k[2] for k in only_edge} | {k[2] for k in score_} | {x['rel'] for p in paths for x in p.get('rels') or []}) if only_edge is not None else P2P + ['THUOC_DONG_NHAC', 'CONG_TAC_TAI', 'THUOC_HANG_DIA', 'DOAT_GIAI', 'DE_CU_GIAI', 'DAT_GIAI_CUOC_THI', 'THAM_GIA_CUOC_THI', 'TRINH_BAY', 'SANG_TAC_BAI'])
    tr_ = set(focus)
    pathway = {frozenset((p['nodes'][i]['id'], p['nodes'][i + 1]['id'])) for p in paths for i in range(len(p['nodes']) - 1)}
    out, done = ([], set())
    for r in ed:
        k = (r['s'], r['t'], r['rel'])
        if k in done:
            continue
        if answer_only and (not (r['s'] in tr_ or r['t'] in tr_ or frozenset((r['s'], r['t'])) in pathway)):
            continue
        if only_edge is not None and k not in only_edge and k not in score_ and frozenset((r['s'], r['t'])) not in pathway:
            continue
        done.add(k)
        primary = r['s'] in tr_ or r['t'] in tr_ or frozenset((r['s'], r['t'])) in pathway
        ng = edge_source(r['p'], r['s'], r['t']) if primary and len(out) < 120 else None
        is_score = k in score_ and (only_edge is None or k not in only_edge)
        role_kin = ('anh em ruột' if (r['p'] or {}).get('quan_he') == 'anh_chi_em' else 'người thân') if r['rel'] == 'NGUOI_THAN' else None
        out.append({'s': r['s'], 't': r['t'], 'rel': r['rel'], 'nhan': LABEL.get(r['rel'], (r['rel'],))[0], 'bai': r.get('bai') or '', 'chinh': primary or is_score, 'duong': frozenset((r['s'], r['t'])) in pathway, 'nguon': ng,
                    'diem': is_score, 'hoi': (r['rel'] in asked) and not is_score, 'vai_than': role_kin})
    for n in nodes:
        n['vai'] = 'hoi' if n['id'] in tr_ else 'qua' if n['id'] in through else 'dap'
    return {'nodes': nodes, 'edges': out, 'cypher': "MATCH (a:Entity)-[r]->(b:Entity)\nWHERE a.node_id IN $ids AND b.node_id IN $ids\n  AND type(r) IN ['" + "','".join(P2P[:6]) + "', …]\nRETURN a, r, b"}

class LookupQuestion(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    question: str = Field(alias='cau_hoi')
    conv_id: str | None = None
    choose_id: str | None = Field(None, alias='chon_id')
    llm: bool = True

@app.post('/api/tc/hoi')
def lookup_ask(h: LookupQuestion):
    t0_ = time.time()
    r = shared_answer(Question(cau_hoi=h.question, conv_id=h.conv_id, chon_id=h.choose_id, llm=h.llm))
    if isinstance(r.get('tra_loi'), str):
        t_ = r['tra_loi']
        t_ = re.sub(r'(?i)((?:bài|ca khúc|album|đĩa đơn|chương trình|tiết mục|liveshow|MV)\s+)«\s*([^«»]*?)\s*»', r'\1\2', t_)
        t_ = re.sub(r'\(\s*«\s*([^«»]*?)\s*»\s*\)', r'(\1)', t_)
        t_ = re.sub(r'«\s*»', '', t_)
        t_ = re.sub(r'«\s*([^«»]*?)\s*»', r'(\1)', t_)
        t_ = re.sub(r'[ \t]*\(\s*\)', '', t_)
        t_ = re.sub(r'(?m)(?<=\))[ \t]+(?=[A-ZĐÀ-Ỹ])(?![^\n]*:\s*$)', ', ', t_)
        if t_ != r['tra_loi'] and isinstance(r.get('vet'), dict):
            r['vet'].setdefault('luat', []).append({'ma': '7.4', 'o': None, 'y': None, 'ghi': None})
        r['tra_loi'] = t_
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'logs', 'do_tre.jsonl'), 'a') as f_:
            f_.write(json.dumps({'cid': h.conv_id, 'q': h.question[:120], 'giay': round(time.time() - t0_, 3), 'via': r.get('via'), 'ghi_chu': r.get('ghi_chu_manh')}, ensure_ascii=False) + '\n')
    except Exception:
        pass
    try:
        foc = [x.get('id') for x in r.get('thuc_the') or [] if x.get('id')]
        ex = list((r.get('dap_an') or {}).get('ids') or []) + [m.get('id') for m in r.get('muc') or [] if isinstance(m, dict) and m.get('id')]
        bc = r.get('bang_chung') or {}
        neo = [i for i in bc.get('neo') or [] if i]
        if bc.get('canh') or bc.get('duong') or bc.get('diem') or neo:
            arc = {(e['s'], e['t'], e['rel']) for e in bc.get('canh') or []}
            score_ = {(e['s'], e['t'], e['rel']) for e in bc.get('diem') or []}
            orig_ = list(dict.fromkeys(neo + [i for i in foc if i not in neo])) if neo else foc
            opening = [x for e in (bc.get('canh') or []) + (bc.get('diem') or []) for x in (e['s'], e['t'])]
            r['bang'] = graph_panel(orig_ or opening[:1], [i for i in dict.fromkeys(opening) if i not in orig_][:40], bc.get('duong') or [], answer_only=False, only_edge=arc, score_=score_, asked=set(bc.get('hoi') or []))
            if not (bc.get('canh') or bc.get('duong') or bc.get('diem')) and r.get('bang'):
                keep_ = set(orig_)
                r['bang'] = {**r['bang'], 'nodes': [n_ for n_ in r['bang'].get('nodes') or [] if n_.get('id') in keep_], 'edges': []}
        elif len(foc) >= 2:
            r['bang'] = graph_panel(foc, [], [], answer_only=False, only_edge=set())
        else:
            ex = in_answer(r.get('tra_loi') or '', foc, ex)
            r['bang'] = graph_panel(foc, ex[:36], (r.get('du_lieu') or {}).get('paths') or [], answer_only=True) if foc or ex else None
        vals_ = (r.get('bang_chung') or {}).get('gia_tri') or {}
        if vals_ and r.get('bang'):
            for n_ in r['bang'].get('nodes') or []:
                if n_.get('id') in vals_:
                    n_['gia_tri'] = vals_[n_['id']]
                    n_['name'] = f"{n_['name']} – {vals_[n_['id']]}"
    except Exception as ex_:
        r['bang'] = None
        r['bang_loi'] = str(ex_)[:120]
    if DOM.INTL:
        try:
            _attach_evidence_source(r)
        except Exception as ex_:
            r['nguon_loi'] = str(ex_)[:120]
        try:
            r['cac_buoc'] = _processing_steps(r)
        except Exception as ex_:
            r['cac_buoc'] = None
            r['cac_buoc_loi'] = str(ex_)[:120]
    return r

_STEP_CHAIN_KEYS = ('chuoi_buoc', 'chuoi_long', 'buoc_long', 'chuoi_hop', 'chuoi')

def _find_chain(r, vet):
    """Dò mềm chuỗi bước lồng (đợt Q): r / vet / khung / từng ý nlu.sub có khoá chuoi_buoc|chuoi_long|… là list các bước
    {tu, quan_he|rel|khoa, den:[…]}. Trả list bước đã chuẩn hoá (≥2 bước mới coi là chuỗi lồng) hoặc []."""
    def ok(v):
        return isinstance(v, list) and v and all(isinstance(x, dict) for x in v) and any(('den' in x or 'tu' in x or 'quan_he' in x or 'rel' in x) for x in v)
    pools = [r, vet, vet.get('khung') if isinstance(vet.get('khung'), dict) else {}]
    for s_ in (vet.get('nlu') or {}).get('sub') or []:
        if isinstance(s_, dict):
            pools.append(s_)
    for p_ in pools:
        if not isinstance(p_, dict):
            continue
        for k in _STEP_CHAIN_KEYS:
            v = p_.get(k)
            if isinstance(v, dict):
                v = v.get('buoc') or v.get('steps')
            if ok(v):
                return v
    return []

def _ids_of(v):
    """id các nút trong tu / den của một bước chuỗi (list dict {id,name} | list id | một dict | một id)."""
    if not v:
        return set()
    return {(x.get('id') if isinstance(x, dict) else x) for x in (v if isinstance(v, list) else [v])} - {None}


def _chain_step_rel(st, src_ids):
    """Đợt U – tên quan hệ + chiều của một bước chuỗi lồng, lấy từ CẠNH THẬT của bước (st['canh'] = [{s,t,rel}], kiểu cạnh Neo4j),
    không dùng khoá danh mục (gia_dinh / cong_ty / thanh_vien …) vì đó không phải kiểu cạnh. src_ids = id các nút đầu vào của bước.
    Trả (rel, chieu): rel = 'NGUOI_THAN' hoặc 'THANH_VIEN|TACH_NHOM_SOLO' (nhiều kiểu, kiểu trùng tên khoá lên trước) hoặc None
    khi bước là câu hỏi con hỏi lại cho từng nút (quan_he 'cau_ngoai', không có cạnh); chieu ∈ 'xuoi' (nút đầu vào là nguồn) |
    'nguoc' (nút đầu vào là đích, vd THANH_VIEN người→nhóm khi ẩn số là người) | 'hai' (lẫn cả hai chiều)."""
    khoa = st.get('quan_he') or st.get('rel') or st.get('khoa') or ''
    cs_ = [c for c in (st.get('canh') or []) if isinstance(c, dict) and c.get('rel')]
    if not cs_:
        if khoa == 'cau_ngoai':
            return None, 'xuoi'
        # không có cạnh để đọc: giữ tên đã ghi ở bước (có thể đã là kiểu cạnh), chiều theo ẩn số
        return (khoa or '?'), ('nguoc' if st.get('an_so') == 'nguon' else 'xuoi')
    rels = list(dict.fromkeys(c['rel'] for c in cs_))
    rels.sort(key=lambda x: x.lower() != str(khoa).lower())
    fw = any(c.get('s') in src_ids for c in cs_)
    bw = any(c.get('t') in src_ids and c.get('s') not in src_ids for c in cs_)
    if not src_ids:   # không biết nút đầu vào → theo ẩn số của bước
        fw, bw = st.get('an_so') != 'nguon', st.get('an_so') == 'nguon'
    return '|'.join(rels[:4]), ('hai' if fw and bw else 'nguoc' if bw else 'xuoi')


def _processing_steps(r):
    """intl – «Xem suy luận» dưới mỗi câu trả lời: sáu bước theo đúng thứ tự xử lý
    ① Đọc câu hỏi → ② Nhận diện thực thể → ③ Phân tích ý định → ④ Lập kế hoạch truy vấn → ⑤ Duyệt đồ thị → ⑥ Tổng hợp câu trả lời.
    Số hop lấy từ dữ liệu thật của lượt: cạnh trực tiếp (bang_chung.canh) = 1-hop, đường gián tiếp (bang_chung.duong[*].rels)
    = len(rels)-hop, điểm chung (bang_chung.diem) = 2-hop, giao hai tập (bang_chung.tap) = hai tập kề 1-hop rồi giao,
    chuỗi lồng (đợt Q, dò mềm qua _find_chain) = số bước của chuỗi. Không gửi lời nhắc mô hình hay dữ liệu nội bộ khác.
    Trả list bước {so, buoc, mo_ta, chi_tiet:[str], ms?, nhanh?:[{tieu_de, loai, hop, nhan_hop, giai_thich?, dong:[str], cypher:[str]}],
    dung?, tong_ms? (ở bước cuối)}; loai ∈ thuoc_tinh | 1hop | 2hop | nhop | giao | chuoi (giao diện tô màu theo loai)."""
    vet = r.get('vet') if isinstance(r.get('vet'), dict) else {}
    gio = vet.get('gio') if isinstance(vet.get('gio'), dict) else {}
    bc = r.get('bang_chung') if isinstance(r.get('bang_chung'), dict) else {}
    NODE = DLG.D['node']

    def nm(x):
        if isinstance(x, dict):
            return x.get('name') or x.get('ten') or nm(x.get('id') or x.get('node_id'))
        if isinstance(x, str):
            return (NODE.get(x) or {}).get('name') or x
        return str(x)

    def sec(*keys):
        v = [gio.get(k) for k in keys if isinstance(gio.get(k), (int, float))]
        return sum(v) if v else None

    def ms(v):
        return None if v is None else int(round(max(v, 0) * 1000))

    def lab(rel):
        return LABEL.get(rel, (rel,))[0] if rel else ''

    def hop_label(n):
        return f'{n}-hop'

    def kind(n):
        return 'thuoc_tinh' if n == 0 else '1hop' if n == 1 else '2hop' if n == 2 else 'nhop'

    def arrow(e):
        return f"{nm(e.get('s'))} –[{e.get('rel')}]→ {nm(e.get('t'))}"
    t_read = sec('chuan_hoa', 'phan_tich_mang')
    t_name = sec('ung_vien', 'chon_thuc_the')
    t_nlu = sec('hieu_cau_tong')
    if t_nlu is not None:
        t_nlu -= (t_read or 0) + (t_name or 0)
    t_query = sec('tang1', 'truy_bm25', 'truy_vector', 'truy_rerank', 'truy_hoi_tong')
    t_write = sec('ghep_khoi', 'llm_viet', 'kiem_sau', 'nguon_wiki')
    q_text = str(vet.get('q') or r.get('hieu') or '')[:240]
    steps = [{'so': 1, 'buoc': 'doc_cau', 'mo_ta': 'Đọc câu hỏi', 'chi_tiet': [q_text, f'{len(q_text.split())} từ, chuẩn hoá dấu câu và khoảng trắng'], 'ms': ms(t_read)}]
    # ② nhận diện thực thể
    cand = []
    for s_ in vet.get('ung_vien') or []:
        m_ = re.match(r'^(.*)\s\[([^\]]+)\]$', str(s_))
        cand.append({'ten': m_.group(1), 'id': m_.group(2)} if m_ else {'ten': str(s_), 'id': None})
    subs = [s_ for s_ in (vet.get('nlu') or {}).get('sub') or [] if isinstance(s_, dict)]
    ambiguous = [i for s_ in subs for i in (s_.get('mo_ho') or []) if isinstance(i, str)]
    if r.get('cong_cu') == 'lam_ro' or r.get('lam_ro'):
        opts = [{'ten': c.get('nhan') or nm(c.get('id')), 'id': c.get('chon_id') or c.get('id')} for c in ((r.get('lam_ro') or {}).get('lua_chon') or []) if isinstance(c, dict)]
        if not opts and ambiguous:
            opts = [{'ten': nm(i), 'id': i} for i in dict.fromkeys(ambiguous)]
        opts = opts or cand
        steps.append({'so': 2, 'buoc': 'nhan_ten', 'mo_ta': 'Nhận diện thực thể', 'ms': ms(t_name), 'dung': True,
                      'chi_tiet': [f'Xét {len(cand) or len(opts)} ứng viên; {len(opts)} ứng viên điểm sát nhau → không tự chọn'] + [f"{o['ten']} → {o['id']}" if o.get('id') else o['ten'] for o in opts[:8]]})
        steps.append({'so': 3, 'buoc': 'dung', 'mo_ta': 'Dừng – hỏi lại người dùng', 'dung': True,
                      'chi_tiet': ['Chưa đủ căn cứ chọn một nút → chưa phân tích ý định, chưa truy vấn đồ thị', 'Chờ người dùng chọn một ứng viên']})
        return steps
    chosen = [x for x in r.get('thuc_the') or [] if isinstance(x, dict) and x.get('id')]
    det = [f"«{nm(x)}» → {x['id']}" for x in chosen[:6]] or [f"«{c['ten']}» → {c['id']}" for c in cand[:6] if c.get('id')]
    if cand:
        det.insert(0, f'Xét {len(cand)} ứng viên, chọn {len(chosen) or len(det)}' + (' (khớp tên rõ nhất trong câu)' if len(cand) > len(chosen) else ''))
    steps.append({'so': 2, 'buoc': 'nhan_ten', 'mo_ta': 'Nhận diện thực thể', 'chi_tiet': det or ['Câu không nêu tên riêng'], 'ms': ms(t_name)})
    # ③ phân tích ý định (khung từng ý)
    t1 = [y for y in vet.get('tang1_y') or [] if isinstance(y, (list, tuple)) and len(y) >= 3]
    KIEU = {'yes_no': 'có / không', 'quan_he': 'quan hệ giữa hai bên', 'list': 'danh sách', 'value': 'giá trị thuộc tính', 'intro': 'giới thiệu',
            'gioi_thieu': 'giới thiệu', 'count': 'số lượng', 'path': 'đường nối'}
    frames = []
    for i, s_ in enumerate(subs):
        y_ = t1[i] if i < len(t1) else None
        frames.append({'cau': s_.get('cau') or '', 'chu_the': s_.get('subject') or (y_[2] if y_ else None), 'doi_tuong': s_.get('object'),
                       'quan_he': s_.get('relation') or (y_[1] if y_ else None), 'kieu': s_.get('type') or (y_[0] if y_ else None)})
    if not frames:
        frames = [{'cau': '', 'chu_the': y_[2], 'doi_tuong': None, 'quan_he': y_[1], 'kieu': y_[0]} for y_ in t1]
    if not frames:
        frames = [{'cau': '', 'chu_the': chosen[0]['id'] if chosen else None, 'doi_tuong': chosen[1]['id'] if len(chosen) > 1 else None, 'quan_he': None, 'kieu': r.get('cong_cu')}]
    neo = [x for x in bc.get('neo') or [] if x]
    if bc.get('tap') and len(frames) == 1 and not frames[0]['chu_the'] and len(neo) >= 2:
        frames[0]['dieu_kien'] = neo[:2]
    chain = _find_chain(r, vet)
    tag = 'abcdefgh'
    fd = []
    for i, f_ in enumerate(frames):
        if f_.get('dieu_kien'):
            who = ' và '.join(nm(x) for x in f_['dieu_kien'])
            parts = [f'chủ thể: ? (cần tìm)', f"quan hệ: {f_['quan_he'] or '—'} với cả {who}"]
        else:
            parts = [f"chủ thể: {nm(f_['chu_the']) if f_['chu_the'] else '—'}"]
            if f_['doi_tuong']:
                parts.append(f"đối tượng: {nm(f_['doi_tuong'])}")
            parts.append(f"quan hệ: {f_['quan_he'] or '— (mọi quan hệ)'}")
        parts.append(f"ô cần tìm: {KIEU.get(f_['kieu'], f_['kieu'] or '—')}")
        fd.append((f'({tag[i]}) ' + (f"«{f_['cau']}» – " if f_['cau'] else '') if len(frames) > 1 else '') + ' · '.join(parts))
    if len(frames) > 1:
        fd.insert(0, f'Câu có {len(frames)} ý → tách {len(frames)} nhánh')
    if chain:
        s_ch, prev_ids = '', set()
        for st in chain:
            ids_ = _ids_of(st.get('tu')) or prev_ids
            rel_, ch_ = _chain_step_rel(st, ids_)
            s_ch += ' → hỏi tiếp → ?' if rel_ is None else (f' ←[{rel_}]– ?' if ch_ == 'nguoc' else f' –[{rel_}]– ?' if ch_ == 'hai' else f' –[{rel_}]→ ?')
            prev_ids = _ids_of(st.get('den'))
        t0_ = chain[0].get('tu')
        fd.append('Chuỗi lồng: ' + ((', '.join(nm(x) for x in t0_[:3]) if isinstance(t0_, list) else nm(t0_)) if t0_ else '?') + s_ch)
    steps.append({'so': 3, 'buoc': 'hieu_cau', 'mo_ta': 'Phân tích ý định', 'chi_tiet': fd, 'ms': ms(t_nlu)})
    # ④ kế hoạch + ⑤ duyệt đồ thị, mỗi ý một nhánh
    khoa_rel = {}
    for c in bc.get('chi_tiet') or []:
        if isinstance(c, dict) and c.get('khoa'):
            for e in c.get('canh') or []:
                if isinstance(e, dict) and e.get('rel'):
                    khoa_rel.setdefault(c['khoa'], set()).add(e['rel'])
    canh = [e for e in bc.get('canh') or [] if isinstance(e, dict)]
    duong = [p for p in bc.get('duong') or [] if isinstance(p, dict) and p.get('rels')]
    diem = [e for e in bc.get('diem') or [] if isinstance(e, dict)]
    used = set()
    pair_i = next((k for k, g in enumerate(frames) if g['doi_tuong']), 0)
    plans, walks = [], []
    n_ev = [0]

    def path_line(p):
        ns = p.get('nodes') or []
        out = nm(ns[0]) if ns else '?'
        for j, x in enumerate(p['rels']):
            a, b = (ns[j].get('id') if j < len(ns) else None), (ns[j + 1].get('id') if j + 1 < len(ns) else None)
            fw = not isinstance(x, dict) or x.get('s') in (None, a)
            out += (f" –[{x.get('rel')}]→ " if fw else f" ←[{x.get('rel')}]– ") + (nm(ns[j + 1]) if j + 1 < len(ns) else '?')
        return out
    for i, f_ in enumerate(frames):
        title = (f"({tag[i]}) {f_['cau']}" if f_['cau'] else f'({tag[i]})') if len(frames) > 1 else ''
        a_, b_ = f_['chu_the'], f_['doi_tuong']
        pair = bool(a_ and b_)
        P, W = [], []
        if chain and i == 0:
            n_ = len(chain)
            P.append({'loai': 'chuoi', 'hop': n_, 'nhan_hop': f'{n_}-hop · chuỗi lồng', 'giai_thich': 'Quan hệ lồng nhau → kết quả mỗi bước là đầu vào của bước sau.'})
            prev, lines, cy = [], [], []
            for j, st in enumerate(chain):
                den = st.get('den') if isinstance(st.get('den'), list) else ([st.get('den')] if st.get('den') else [])
                tu = st.get('tu')
                tu_ = (', '.join(nm(x) for x in tu[:3]) if isinstance(tu, list) else nm(tu)) if tu else (', '.join(nm(x) for x in prev[:3]) or '(kết quả bước trước)')
                kq_ = (', '.join(nm(x) for x in den[:4]) + (' …' if len(den) > 4 else '') if den else '∅') + f' · {len(den)} kết quả'
                rel_, ch_ = _chain_step_rel(st, _ids_of(tu) or _ids_of(prev))
                if rel_ is None:
                    # bước là câu hỏi con hỏi lại cho từng nút đầu vào, không phải một cạnh → không sinh MATCH giả
                    cq_ = [x.strip() for x in str(st.get('cum') or '').split(' | ') if x.strip()]
                    cum_ = (cq_[0] + (f' (+{len(cq_) - 1} câu tương tự)' if len(cq_) > 1 else '')) if cq_ else 'phần còn lại của câu'
                    lines.append(f'Hop {j + 1}: {tu_} → hỏi tiếp «{cum_}» → {kq_}')
                else:
                    ar_ = {'xuoi': f'–[{rel_}]→', 'nguoc': f'←[{rel_}]–', 'hai': f'–[{rel_}]–'}[ch_]
                    lines.append(f'Hop {j + 1}: {tu_} {ar_} {kq_}')
                    cy.append({'xuoi': f'MATCH (x{j})-[:{rel_}]->(x{j + 1})', 'nguoc': f'MATCH (x{j})<-[:{rel_}]-(x{j + 1})', 'hai': f'MATCH (x{j})-[:{rel_}]-(x{j + 1})'}[ch_])
                prev = den
            W.append({'loai': 'chuoi', 'hop': n_, 'nhan_hop': f'{n_}-hop · chuỗi lồng', 'dong': lines + [f'Bước cuối còn {len(prev)} kết quả'], 'cypher': cy})
            n_ev[0] += n_
        else:
            rels_k = khoa_rel.get(f_['quan_he']) or set()
            mine = [e for e in canh if id(e) not in used and (not rels_k or e.get('rel') in rels_k) and (not a_ or a_ in (e.get('s'), e.get('t')) or bc.get('tap'))]
            if len(frames) > 1 and not rels_k and f_['kieu'] in ('value', 'intro'):
                mine = []
            for e in mine:
                used.add(id(e))
            n_ev[0] += len(mine)
            my_paths = duong if i == pair_i and (pair or len(frames) == 1) else []
            my_diem = diem if i == pair_i and (pair or len(frames) == 1) else []
            rs = sorted({e.get('rel') for e in mine})
            if bc.get('tap') and mine and len(neo) >= 2:
                adj = {x: {e.get('t') if e.get('s') == x else e.get('s') for e in mine if x in (e.get('s'), e.get('t'))} for x in neo[:2]}
                both = adj[neo[0]] & adj[neo[1]]
                k_ = len((r.get('dap_an') or {}).get('ids') or []) or len(both)
                P.append({'loai': 'giao', 'hop': 1, 'nhan_hop': 'giao hai tập', 'giai_thich': 'Hai điều kiện cùng lúc → lấy tập kề 1-hop của từng nút rồi lấy phần chung.'})
                W.append({'loai': 'giao', 'hop': 1, 'nhan_hop': 'giao hai tập',
                          'dong': [f"Tập A: ? –[{'|'.join(rs)}]→ {nm(neo[0])} · {len(adj[neo[0]])} nút", f"Tập B: ? –[{'|'.join(rs)}]→ {nm(neo[1])} · {len(adj[neo[1]])} nút", f'A ∩ B → {k_} nút: ' + ', '.join(nm(x) for x in list((r.get('dap_an') or {}).get('ids') or both)[:5])],
                          'cypher': [f"MATCH (x)-[:{'|'.join(rs)}]-(a {{node_id:'{neo[0]}'}})", f"MATCH (x)-[:{'|'.join(rs)}]-(b {{node_id:'{neo[1]}'}})", 'RETURN DISTINCT x']})
            elif mine or (pair and (my_paths or my_diem)):
                if pair:
                    P.append({'loai': '1hop', 'hop': 1, 'nhan_hop': '1-hop', 'giai_thich': 'Đã biết cả hai nút → kiểm cạnh nối thẳng giữa hai nút.'})
                    W.append({'loai': '1hop', 'hop': 1, 'nhan_hop': '1-hop',
                              'dong': ([f"Tìm thấy {len(mine)} cạnh trực tiếp {', '.join(rs)}"] + [arrow(e) for e in mine[:5]]) if mine else [f'Không có cạnh trực tiếp {nm(a_)} – {nm(b_)}'],
                              'cypher': [f"MATCH (a {{node_id:'{a_}'}})-[r]-(b {{node_id:'{b_}'}})", 'RETURN type(r)']})
                else:
                    P.append({'loai': '1hop', 'hop': 1, 'nhan_hop': '1-hop', 'giai_thich': 'Một nút + một quan hệ → lấy các nút kề theo quan hệ đó.'})
                    W.append({'loai': '1hop', 'hop': 1, 'nhan_hop': '1-hop',
                              'dong': [f"{nm(a_) if a_ else '?'} –[{'|'.join(rs)}]→ ? · {len(mine)} kết quả"] + [arrow(e) for e in mine[:4]] + ([f'… +{len(mine) - 4}'] if len(mine) > 4 else []),
                              'cypher': [f"MATCH (a {{node_id:'{a_}'}})-[:{'|'.join(rs)}]-(x)", 'RETURN x']})
            by_len = C.OrderedDict()
            for p in my_paths:
                by_len.setdefault(len(p['rels']), []).append(p)
            for L_, ps in by_len.items():
                mids = list(dict.fromkeys(nm(n_) for p in ps for n_ in (p.get('nodes') or [])[1:-1]))
                lead = ('Không có cạnh trực tiếp → mở rộng' if not mine else 'Mở rộng') + f' {hop_label(L_)} qua {len(mids)} nút trung gian'
                P.append({'loai': kind(L_), 'hop': L_, 'nhan_hop': f'{hop_label(L_)} · đường gián tiếp', 'giai_thich': f'Tìm liên hệ gián tiếp: đường dài {L_} cạnh qua nút trung gian.'})
                W.append({'loai': kind(L_), 'hop': L_, 'nhan_hop': f'{hop_label(L_)} · đường gián tiếp', 'dong': [lead] + [path_line(p) for p in ps[:4]],
                          'cypher': [f"MATCH p=(a {{node_id:'{a_}'}})-[*{L_}]-(b {{node_id:'{b_}'}})", 'RETURN p LIMIT 5']})
                n_ev[0] += sum(len(p['rels']) for p in ps)
            if my_diem:
                mid = C.OrderedDict()
                for e in my_diem:
                    x = e.get('t') if e.get('s') in neo else e.get('s')
                    mid.setdefault(x, []).append(e)
                P.append({'loai': '2hop', 'hop': 2, 'nhan_hop': '2-hop · điểm chung', 'giai_thich': 'Tìm nút mà cả hai cùng nối tới (hàng xóm chung).'})
                W.append({'loai': '2hop', 'hop': 2, 'nhan_hop': '2-hop · điểm chung',
                          'dong': [f'{len(mid)} nút chung'] + [f"{nm(neo[0]) if neo else '?'} –[{es[0].get('rel')}]– {nm(x)} –[{es[-1].get('rel')}]– {nm(neo[1]) if len(neo) > 1 else '?'}" for x, es in list(mid.items())[:4]],
                          'cypher': [f"MATCH (a {{node_id:'{neo[0] if neo else a_}'}})-[]-(x)-[]-(b {{node_id:'{neo[1] if len(neo) > 1 else b_}'}})", 'RETURN DISTINCT x']})
                n_ev[0] += len(my_diem)
            if not P:
                be = [e for e in (r.get('bang') or {}).get('edges') or [] if isinstance(e, dict) and a_ and a_ in (e.get('s'), e.get('t')) and e.get('chinh', True)]
                if f_['kieu'] == 'value' or (len(frames) > 1 and f_['kieu'] == 'intro') or not be:
                    P.append({'loai': 'thuoc_tinh', 'hop': 0, 'nhan_hop': '0-hop · thuộc tính', 'giai_thich': 'Hỏi giá trị gắn trên nút → đọc thuộc tính, không đi theo cạnh.'})
                    W.append({'loai': 'thuoc_tinh', 'hop': 0, 'nhan_hop': '0-hop · thuộc tính',
                              'dong': [f"Đọc thuộc tính {f_['quan_he'] or ''} của {nm(a_) if a_ else 'nút'}".replace('  ', ' ')],
                              'cypher': [f"MATCH (n {{node_id:'{a_}'}})", f"RETURN n.{f_['quan_he'] or '*'}"] if a_ else []})
                else:
                    rs2 = sorted({e.get('rel') for e in be})
                    P.append({'loai': '1hop', 'hop': 1, 'nhan_hop': '1-hop · lân cận', 'giai_thich': 'Câu giới thiệu → đọc thuộc tính của nút và các cạnh kề trực tiếp.'})
                    W.append({'loai': '1hop', 'hop': 1, 'nhan_hop': '1-hop · lân cận',
                              'dong': [f'Đọc thuộc tính của {nm(a_)}', f'Lấy {len(be)} cạnh kề ({len(rs2)} loại): ' + ', '.join(rs2[:6])] + [arrow(e) for e in be[:3]],
                              'cypher': [f"MATCH (a {{node_id:'{a_}'}})-[r]-(x)", 'RETURN type(r), x']})
                    n_ev[0] += len(be)
        plans.append({'tieu_de': title, 'muc': P})
        walks.append({'tieu_de': title, 'muc': W})
    hops = list(dict.fromkeys(p_['nhan_hop'] for b in plans for p_ in b['muc']))
    steps.append({'so': 4, 'buoc': 'ke_hoach', 'mo_ta': 'Lập kế hoạch truy vấn', 'chi_tiet': [], 'nhanh': plans, 'nhan': hops})
    steps.append({'so': 5, 'buoc': 'duyet', 'mo_ta': 'Duyệt đồ thị (Neo4j)', 'chi_tiet': [], 'nhanh': walks, 'ms': ms(t_query)})
    # ⑥ tổng hợp
    quoted = sum(1 for e in canh + diem if isinstance(e.get('nguon'), dict) and e['nguon'].get('trich')) + sum(1 for p in duong for x in p['rels'] if isinstance(x, dict) and isinstance(x.get('nguon'), dict) and x['nguon'].get('trich'))
    VIA = {'mau_cap': 'ghép theo khuôn từ dữ kiện đồ thị', 'luat': 'ghép theo khuôn cố định từ đồ thị', 'manh': 'mô hình ngôn ngữ viết từ dữ kiện, đã kiểm lại'}
    n_ans = len((r.get('dap_an') or {}).get('ids') or [])
    n_all = len(canh) + sum(len(p['rels']) for p in duong) + len(diem)
    n_ev[0] = max(n_ev[0], n_all)
    syn = [f'Dùng {n_ev[0]} cạnh làm bằng chứng' + (f', {quoted} cạnh có câu trích nguồn' if quoted else ', không có câu trích'),
           f"Cách viết: {VIA.get(r.get('via'), r.get('via') or '—')}"]
    if n_ans and not any(f_['doi_tuong'] for f_ in frames):
        syn.insert(0, f'{n_ans} đáp án')
    steps.append({'so': 6, 'buoc': 'tong_hop', 'mo_ta': 'Tổng hợp câu trả lời', 'chi_tiet': syn, 'ms': ms(t_write), 'tong_ms': ms(sec('tong'))})
    return steps

def _attach_evidence_source(r):
    """intl: gắn nguon {trang:[{trang,url}], trich} cho từng cạnh trong bang_chung.canh / diem và cạnh của đường gián tiếp
    (bang_chung.duong[*].rels) – lấy từ bảng cạnh r['bang'] nếu đã có, không thì đọc thuộc tính cạnh trong Neo4j.
    Đợt U: khớp ĐÚNG CHIỀU (s→t) trước, chỉ rơi về không định hướng khi chiều đó không có cạnh; khi hai nút có nhiều cạnh cùng
    kiểu (hai chiều, nhiều bài HOP_TAC…) chọn cạnh khớp bai / năm / chi tiết của cạnh trong payload thay vì LIMIT 1 ngẫu nhiên;
    quá ngân sách truy vấn thì ghi r['nguon_bi_cat'] = số cạnh bị bỏ trống nguồn (trước đây bỏ trống không báo).
    Bản sao mới, không sửa đối tượng bằng chứng của lượt (pipeline còn giữ)."""
    bc = r.get('bang_chung')
    if not isinstance(bc, dict):
        return

    def norm(x):
        return re.sub(r'\s+', ' ', str(x or '')).strip().lower()

    def hint(e):   # dấu hiệu phân biệt cạnh song song: bài / năm / chi tiết của cạnh trong payload
        return norm(e.get('bai')), str(e.get('nam') or e.get('year') or ''), norm(e.get('chi_tiet') or e.get('detail'))

    def pick(cands, h):
        """cands = [(hint, giá_trị)] → giá trị khớp hint nhất (bai nặng nhất); không có dấu hiệu nào thì lấy cái đầu."""
        if len(cands) == 1 or not any(h):
            return cands[0][1]
        def sc(c):
            hb, hy, hd = c[0]
            return (2 if h[0] and hb == h[0] else 0) + (1 if h[1] and hy == h[1] else 0) + (1 if h[2] and hd == h[2] else 0)
        return max(cands, key=sc)[1]   # max giữ thứ tự khi hoà
    known = {}   # (s, t, rel) đúng chiều → [(hint, nguon)]
    for e in (r.get('bang') or {}).get('edges') or []:
        if isinstance(e, dict) and e.get('nguon'):
            known.setdefault((e.get('s'), e.get('t'), e.get('rel')), []).append((hint(e), e['nguon']))
    cache, budget, cut = {}, [60], [0]

    def src(s_, t_, rel, e):
        """Thứ tự: bảng cạnh đúng chiều → Neo4j đúng chiều → bảng cạnh ngược chiều → Neo4j không định hướng."""
        if not (s_ and t_ and rel):
            return None
        h = hint(e)
        if known.get((s_, t_, rel)):
            return pick(known[(s_, t_, rel)], h)
        ck = (s_, t_, rel, h)
        if ck not in cache:
            rev = known.get((t_, s_, rel))
            if budget[0] <= 0:
                if rev:
                    return pick(rev, h)
                cut[0] += 1
                return None
            budget[0] -= 1
            rows = q('MATCH (a:Entity {node_id:$s})-[x]->(b:Entity {node_id:$t}) WHERE type(x) = $rel RETURN startNode(x).node_id AS a, endNode(x).node_id AS b, properties(x) AS p LIMIT 25', s=s_, t=t_, rel=rel)
            if not rows and rev:
                cache[ck] = pick(rev, h)
                return cache[ck]
            if not rows:
                rows = q('MATCH (a:Entity {node_id:$s})-[x]-(b:Entity {node_id:$t}) WHERE type(x) = $rel RETURN startNode(x).node_id AS a, endNode(x).node_id AS b, properties(x) AS p LIMIT 25', s=s_, t=t_, rel=rel)
            if rows:
                best = pick([(hint(x['p'] or {}), x) for x in rows], h)
                cache[ck] = edge_source(best['p'], best['a'], best['b'])
            else:
                cache[ck] = None
        return cache[ck]
    new = dict(bc)
    for key in ('canh', 'diem'):
        if bc.get(key):
            new[key] = [{**e, 'nguon': e.get('nguon') or src(e.get('s'), e.get('t'), e.get('rel'), e)} if isinstance(e, dict) else e for e in bc[key]]
    if bc.get('duong'):
        ds = []
        for p_ in bc['duong']:
            if isinstance(p_, dict) and p_.get('rels') and p_.get('nodes'):
                ids_ = [n_.get('id') for n_ in p_['nodes']]
                rels_ = [{**x, 'nguon': x.get('nguon') or src(x.get('s') or (ids_[i] if i < len(ids_) else None), x.get('t') or (ids_[i + 1] if i + 1 < len(ids_) else None), x.get('rel'), x)} if isinstance(x, dict) else x for i, x in enumerate(p_['rels'])]
                p_ = {**p_, 'rels': rels_}
            ds.append(p_)
        new['duong'] = ds
    r['bang_chung'] = new
    if cut[0]:
        r['nguon_bi_cat'] = cut[0]

@app.post('/api/tc/hoi_luong')
def lookup_ask_stream(h: LookupQuestion):
    import contextvars
    import queue
    import threading
    from app.core import pipeline
    rank = queue.Queue()

    def run():
        pipeline.STREAM_CB.set(lambda t: rank.put(('chu', t)))
        try:
            rank.put(('xong', lookup_ask(h)))
        except Exception as ex:
            import traceback
            traceback.print_exc()
            rank.put(('loi', str(ex)[:200]))
    threading.Thread(target=contextvars.copy_context().run, args=(run,), daemon=True).start()

    def lines_of():
        while True:
            typ, v = rank.get()
            if typ == 'chu':
                yield (json.dumps({'loai': 'chu', 't': v}, ensure_ascii=False) + '\n')
            else:
                yield (json.dumps({'loai': typ, 'r': v} if typ == 'xong' else {'loai': 'loi', 't': v}, ensure_ascii=False, default=str) + '\n')
                break
    return StreamingResponse(lines_of(), media_type='application/x-ndjson')

@app.post('/api/ask')
def ask(h: Question):
    if ASK_NEW:
        from app.core import pipeline
        r = pipeline.answer(h.question, h.conv_id, use_llm=bool(h.llm))
        if r.get('cong_cu') not in (None, 'lam_ro', 'chao', 'toan_mang', 'khong_thay', 'meta', 'ngoai_pham_vi', 'chan') and (not r.get('goi_y')):
            x = (r.get('thuc_the') or [{}])[0].get('id')
            if x and (not str(x).startswith('bai:')) and (x in ID_SET):
                try:
                    r['goi_y'] = next_suggestions(x, r.get('cong_cu'))
                except Exception:
                    pass
        return r
    return ask_legacy(h)
LLM_UNDERSTAND = os.environ.get('LLM_HIEU', '1') == '1'
NO_REWRITE = {'lam_ro', 'chao', 'chan', 'meta', 'ngoai_pham_vi', 'toan_mang'}

def shared_answer(h):
    from app.core import pipeline
    r = pipeline.answer(h.question, h.conv_id, use_llm=bool(h.llm))
    if r.get('tra_loi'):
        r['tra_loi_khuon'] = r['tra_loi']
        r['tra_loi'], ghi = TONE.customer_voice(r['tra_loi'])
        if ghi:
            r['ghi_chu'] = ghi
        try:
            r = finish_natural(h.question, r)
        except Exception as ex_:
            r['tu_nhien_loi'] = str(ex_)[:120]
    return r


def finish_natural(q, r):
    """Bước hoàn thiện câu trả lời: (luôn bật) trả lời câu hỏi giới tính từ dữ liệu giới tính; (HOI_THOAI_TU_NHIEN=1) mở đầu phản bác /
    đồng tình tự nhiên khi người dùng khẳng định một điều, và nhắc nhẹ khi người dùng gọi sai giới người đang nói tới."""
    from app.core import tu_nhien as TN
    from app.nlu import question_frame as QF
    tl = r.get('tra_loi')
    if not isinstance(tl, str) or not tl.strip() or r.get('cong_cu') in ('lam_ro', 'chao', 'ngoai_pham_vi') or r.get('lam_ro'):
        return r
    people = list(dict.fromkeys(x['id'] for x in r.get('thuc_the') or [] if isinstance(x, dict) and DLG.D['node'].get(x.get('id'), {}).get('type') == 'NGUOI'))
    one = people[0] if len(people) == 1 else None
    g = NCTX.GENDER.get(one) if one else None
    name = DLG.display_name(one) if one else None
    natural = TN.bat()
    ask_gender = bool(TN.RE_HOI_GIOI.search(q or ''))
    ask_gender = ask_gender and not re.search(r'(?i)(?<!\w)(?:những|bao nhiêu|mấy|các)(?!\w)', q or '')
    if ask_gender and g in TN.GIOI_CHU:
        ans_g = TN.tra_loi_gioi(name, g, natural)
        many = len([x for x in re.split(r'[?!.;]+', q or '') if x.strip()]) > 1
        tl = ans_g + '\n\n' + tl if many else ans_g  # câu nhiều ý: giữ phần trả lời các ý khác
        r['cong_cu'] = 'thuoc_tinh'
        r['dap_an'] = {**(r.get('dap_an') or {}), 'gia_tri': {'gioi_tinh': TN.GIOI_CHU[g]}}
    elif natural:
        tl = TN.phan_bac(q, tl, (r.get('dap_an') or {}).get('co'))
    if natural and g in TN.GIOI_CHU and not ask_gender:
        f = QF.pronoun_features(q)
        if f and not f.get('tap') and f.get('gioi') and f['gioi'] != g:
            note = TN.nhac_gioi_tinh(name, g, f['tu'].strip(), f.get('gia'))
            if note:
                tl = note + '\n' + tl
    r['tra_loi'] = tl
    return r

@app.post('/api/ask_luong')
def ask_stream(h: Question):
    rewrite = os.environ.get('GIONG_VIET_LAI', '0') == '1'
    if rewrite:
        r = ask(Question(**{**h.model_dump(), 'llm': h.llm and LLM_UNDERSTAND, 'viet_llm': False}))
        orig = r.get('tra_loi') or ''
        rule = TONE.rule_chat(orig) if orig else orig
    else:
        r = shared_answer(h)
        orig = rule = r.get('tra_loi') or ''

    def stream():
        yield (json.dumps({'loai': 'ket_qua', 'r': {**r, 'tra_loi': ''}}, ensure_ascii=False) + '\n')
        final, via = (rule, 'luat')
        if rewrite and h.llm and orig and (r.get('cong_cu') not in NO_REWRITE) and (not r.get('lam_ro')):
            concat, _ = TONE.tidy(orig)
            before = [m.get('q') for m in h.history or [] if isinstance(m, dict) and m.get('q')]
            acc = ''
            asked = r.get('cau_da_hieu') or h.question
            for t in call_llm_stream_v1(TONE.chat_prompt(asked, concat, before)):
                acc += t
                yield (json.dumps({'loai': 'chu', 't': t}, ensure_ascii=False) + '\n')
            out = GUARD.check_output(acc.strip()) if acc.strip() else ''
            source_kc = concat + ' ' + asked + ' ' + h.question
            wrong = DLG.verify(out, source_kc) if out else ['rỗng']
            wrong = [x for x in wrong if not (len(x.split()) >= 2 and DLG.canon(' '.join(x.split()[:-1])) in DLG.canon(source_kc))]
            if out and (not wrong):
                wrong = TONE.check_rewrite(out, concat, DLG.names_in, DLG.canon)
            if out and (not wrong):
                final, via = (out, 'llm')
            else:
                print('viết lại bị loại:', wrong[:5], flush=True)
        yield (json.dumps({'loai': 'xong', 'tra_loi': final, 'via': via}, ensure_ascii=False) + '\n')
    return StreamingResponse(stream(), media_type='application/x-ndjson')
QUERY_TEMPLATE = {'duong_noi': ('Hai người nối với nhau thế nào', 'đường ngắn nhất (A)-[*..6]-(B), lấy 3 đường'), 'nhac_si_chung': ('Nhạc sĩ viết cho cả hai', '(n)-[:SANG_TAC]->(A), (n)-[:SANG_TAC]->(B)'), 'hat_nhac_cua': ('Ai hát nhạc của nhạc sĩ này', '(X)-[:SANG_TAC]->(ca sĩ)'), 'nhac_si_cua': ('Ai viết bài cho ca sĩ này', '(nhạc sĩ)-[:SANG_TAC]->(X)'), 'song_ca_cua': ('Ai từng hát cùng', '(X)-[:SONG_CA|HOP_CA]-(y)  (song ca / featuring / hợp ca tách riêng)'), 'ban_cua_ban': ('Gợi ý kết nối mới', '(X)-[:SONG_CA]-(b)-[:SONG_CA]-(y), chưa có (X)-[:SONG_CA]-(y), ít nhất 2 người b'), 'hoc_tro_cua': ('Học trò trong cuộc thi', '(X)-[:HLV_CUA]->(t), (n)-[:SANG_TAC]->(t)'), 'thay_cua': ('Thầy / HLV trong cuộc thi', '(h)-[:HLV_CUA]->(X)'), 'cung_cong_ty': ('Cùng công ty / trung tâm', '(X)-[:KY_HOP_DONG|THUOC_HANG_DIA]->(c)<-[:KY_HOP_DONG|THUOC_HANG_DIA]-(y)'), 'cong_dong_cua': ('Cộng đồng trong mạng', 'cộng đồng Louvain chứa X, hạt nhân k-core của cộng đồng')}

@app.get('/api/tra_cuu')
def lookup(q: str='', tool: str='', x: str='', a: str='', b: str=''):
    if tool:
        args = {'a': a, 'b': b} if tool in ('duong_noi', 'nhac_si_chung') else {'x': x}
    elif q.strip():
        tool, args = rule_parse(q)
    else:
        return {'loi': 'Nhập câu hỏi hoặc chọn một mẫu truy vấn.'}
    if tool not in QUERY_TEMPLATE:
        return {'loi': "Tra cứu cần một hoặc hai nghệ sĩ cụ thể. Ví dụ: 'Ai viết bài cho <tên ca sĩ>?', '<nghệ sĩ A> và <nghệ sĩ B> nối với nhau thế nào?'", 'cong_cu': tool}
    if any((v not in ID_SET for v in args.values() if v)):
        return {'loi': 'Không tìm thấy nghệ sĩ này trong đồ thị.'}
    facts, data = run_tool(tool, args)
    ids = [v for v in args.values() if v]
    name_val = {r['id']: r['name'] for r in NAMES}
    tt = [{'id': i, 'name': name_val.get(i, i)} for i in ids]
    if args.get('x'):
        facts = [f.replace('⟨X⟩', name_val.get(args['x'], '')) for f in facts]
    return {'cong_cu': tool, 'args': args, 'nhan': QUERY_TEMPLATE[tool][0], 'mau': QUERY_TEMPLATE[tool][1], 'thuc_the': tt, 'su_kien': facts, 'muc': make_items(tool, facts, data) or [], 'du_lieu': {'paths': (data or {}).get('paths') or []}, 'nguon': (data or {}).get('nguon') or [], 'tra_loi': template_answer(tool, facts, data)}

def ask_legacy(h: Question):
    qs0, _ = GUARD.check_question(h.question)
    if qs0 and (not find_entity(qs0)):
        if RE_GOODBYE.search(qs0):
            return _lookup(DOM.ap('Tạm biệt bạn! Lúc nào muốn tra cứu nghệ sĩ nhạc Việt cứ quay lại nhé.'), cong_cu='chao')
        if RE_CAM_ON.search(qs0) and len(qs0.split()) <= 5:
            return _lookup('Không có gì! Bạn muốn hỏi thêm về nghệ sĩ nào cứ nhắn nhé.', cong_cu='chao')
        if RE_GREET.search(qs0):
            return _lookup(DOM.ap('Chào bạn! Mình trả lời câu hỏi về nghệ sĩ nhạc Việt từ dữ liệu đã tổng hợp: ai viết bài cho ai, ai hát cùng ai, thầy trò ở các cuộc thi, nhóm nhạc, công ty. Bạn thử hỏi:'), cong_cu='chao', goi_y=[{'q': c} for c in TEMPLATE])
    m_fix = RE_FIX.match(qs0 or '')
    if m_fix and h.history:
        old = str(h.history[-1].get('q', ''))
        e_old = find_entity(old)[:1]
        portion = qs0[m_fix.end():]
        e_new = find_entity(portion)[:1] or ([fuzzy_match(portion)] if fuzzy_match(portion) else [])
        if e_old and e_new and (e_new[0]['id'] != e_old[0]['id']):
            name_old = next((t for t in [e_old[0]['name'], _orig(e_old[0]['name'])] + (e_old[0].get('aliases') or []) if t and t.lower() in old.lower()), None)
            new = _orig(e_new[0]['name'])
            sentence = re.sub(re.escape(name_old), new, old, flags=re.I) if name_old else old + f' (về {new})'
            h2 = h.model_copy(update={'question': sentence, 'choose_id': e_new[0]['id'], 'choose_tool': h.history[-1].get('tool') if h.history[-1].get('tool') in TOOLS else None})
            r = ask(h2)
            r['sua_lai'] = sentence
            return r
        if e_old and (not e_new):
            other = [i for i in name_candidates(e_old[0]) if i != e_old[0]['id']]
            if other:
                return _lookup('Bạn muốn hỏi về người nào?', cong_cu='lam_ro', thuc_the=e_old, lam_ro={'loai': 'thuc_the', 'cau_hoi': old, 'lua_chon': [short_description(i) for i in other[:4]]})
    writer = None
    if qs0 and h.history:
        new, cid = rewrite_rule(qs0, h.history)
        if new == qs0 and LLM_URL and h.llm and (not find_entity(qs0)) and (not find_song(qs0)):
            new = rewrite_llm(qs0, h.history)
        if new != qs0:
            writer = new
            h = h.model_copy(update={'question': new, 'choose_id': h.choose_id or cid})
    qsv = writer or qs0 or ''
    k_song = find_song(qsv) if qsv else None
    if k_song and (not (find_entity(qsv) and (not re.search('\\bbài\\b|ca khúc|nhạc phẩm|«', qsv, re.I)))):
        r = answer_song(k_song, qsv)
    else:
        r = _ask(h)
    if writer:
        r['viet_lai'] = writer
    r['hieu'] = qsv
    if not r.get('tam') and r.get('cong_cu') not in ('lam_ro', 'chao', None):
        a_ = r.get('args') or {}
        ids = [i for i in ([a_.get('x')] if a_.get('x') else [a_.get('a'), a_.get('b')]) if i] or [e['id'] for e in (r.get('thuc_the') or [])[:2]]
        if ids:
            name_val = {x['id']: x['name'] for x in q('MATCH (n:Entity) WHERE n.node_id IN $ids RETURN n.node_id AS id, n.name AS name', ids=ids)}
            r['tam'] = {'loai': 'nguoi', 'ds': [{'id': i, 'ten': _orig(name_val[i])} for i in ids if i in name_val]}
    if r.get('cong_cu') not in (None, 'lam_ro', 'chao', 'toan_mang') and (not r.get('goi_y')):
        x = (r.get('args') or {}).get('x') or (r.get('thuc_the') or [{}])[0].get('id')
        if x:
            try:
                r['goi_y'] = next_suggestions(x, r.get('cong_cu'))
            except Exception:
                pass
    return r

def _ask(h: Question):
    qs, reason = GUARD.check_question(h.question)
    if qs is None:
        return {'tra_loi': reason, 'cong_cu': None, 'args': {}, 'su_kien': [], 'nguon': [], 'muc': None, 'wiki_moi': None, 'du_lieu': {}, 'via': 'chan', 'thuc_the': [], 'kiem_chung': None, 'doi_chieu': None, 'cong_cu_slm': None}
    ents = find_entity(qs)
    md = detail_level(qs)
    qs_raw = qs
    y = None
    if not ents and LLM_URL and h.llm:
        y = extract_intent(qs, h.history)
        ents = [r for r in dict(((x['id'], x) for x in filter(None, map(fuzzy_match_list, y['entities'])))).values()][:2]
    if not ents:
        ents = fuzzy_in_sentence(qs)
    if ents and (not find_entity(qs)):
        qs = qs + ' (về ' + ', '.join((e['name'] for e in ents)) + ')'
    if not ents and h.context:
        ents = [{'id': r['id'], 'name': r['name'], 'type': r['type'], 'aliases': [], 'pr': r['pr']} for r in q('MATCH (n:Entity) WHERE n.node_id IN $ids RETURN n.node_id AS id, n.name AS name, n.type AS type, coalesce(n.pagerank,0) AS pr', ids=[i for i in h.context[:2] if i in ID_SET])]
        if len(ents) == 2 and (not re.search('\\bhọ\\b|hai người|cả hai|hai bạn|hai ca sĩ|hai nghệ sĩ|với nhau', qs, re.I)):
            e0 = dict(ents[0])
            e0['_alt'] = [ents[1]['id']]
            ents = [e0]
        if ents:
            qs = qs + ' (về ' + ', '.join((e['name'] for e in ents)) + ')'
    if not ents and h.choose_id in ID_SET:
        ents = [{'id': r['id'], 'name': r['name'], 'type': r['type'], 'aliases': [], 'pr': r['pr']} for r in q('MATCH (n:Entity {node_id:$x}) RETURN n.node_id AS id, n.name AS name, n.type AS type, coalesce(n.pagerank,0) AS pr', x=h.choose_id)]
    if not ents and (not re.search('cộng đồng|cụm|toàn mạng|cả mạng|mạng lưới|các nghệ sĩ|những nghệ sĩ|dòng nhạc|nhạc vàng|bolero|v-?pop|rock|cầu nối|nhóm nào|ai là', qs, re.I)):
        return _lookup('Bạn muốn hỏi về nghệ sĩ nào? Hãy nêu tên trong câu hỏi, ví dụ:', cong_cu='lam_ro', goi_y=[{'q': c} for c in TEMPLATE])
    if ents and (RE_SINH.search(qs) or RE_TIME.search(qs)):
        e0 = ents[0]
        uv = name_candidates(e0)
        if len(uv) > 1:
            if h.choose_id in uv:
                e0 = q('MATCH (n:Entity {node_id:$x}) RETURN n.node_id AS id, n.name AS name, n.type AS type', x=h.choose_id)[0]
            else:
                return _lookup(clarify_sentence(uv[:4]), cong_cu='lam_ro', thuc_the=ents, lam_ro={'loai': 'thuc_the', 'cau_hoi': qs_raw, 'lua_chon': [short_description(i) for i in uv[:4]]})
        name0 = _orig(e0['name'])
        year = (ROLE_NAMES.get(e0['id']) or {}).get('nam')
        if RE_SINH.search(qs):
            tl = f'{name0} sinh năm {year}.' if year else f'Dữ liệu hiện có chưa ghi năm sinh của {name0}.'
        else:
            ct = [r['c'] for r in q('MATCH (n:Entity {node_id:$x})-[:THAM_GIA_CUOC_THI]->(c:Entity) RETURN DISTINCT c.name AS c LIMIT 3', x=e0['id'])]
            tl = f'Dữ liệu hiện có chưa ghi mốc thời gian này của {name0}' + (f' (chỉ có năm sinh: {year})' if year else '') + '.' + (f' Dữ liệu chỉ ghi {name0} từng tham gia {', '.join(ct)}, không kèm năm.' if ct else '')
        return {'tra_loi': tl, 'cong_cu': 'thoi_gian', 'args': {'x': e0['id']}, 'su_kien': [tl], 'nguon': [None], 'muc': None, 'muc_do': 'ngan', 'wiki_moi': None, 'du_lieu': {}, 'via': 'luat', 'thuc_the': ents, 'kiem_chung': None, 'doi_chieu': None, 'cong_cu_slm': None}
    tool, args, via = (None, {}, 'luat')
    tool_slm = None
    t_rule, a_rule = rule_parse(qs)
    clear = t_rule not in ('chan_dung',) and (t_rule == 'toan_mang' or a_rule.get('x') or (a_rule.get('a') and a_rule.get('b')))
    if clear or not h.llm:
        tool, args = (t_rule, a_rule)
    if LLM_URL and h.llm and (not clear or question_form(qs_raw, None, md) == 'co_khong' or qs != qs_raw):
        y = y or extract_intent(qs_raw, h.history)
        if y['intent']:
            tool, args, via = (y['intent'], {}, 'llm')
            tool_slm = tool
    if tool and tool != 'toan_mang':
        ids = [e['id'] for e in ents]
        for i, k in enumerate(('a', 'b') if tool in ('duong_noi', 'nhac_si_chung') else ('x',)):
            if args.get(k) not in ID_SET:
                args[k] = ids[i] if i < len(ids) else None
    if not tool:
        tool, args = rule_parse(qs)
    if tool != 'toan_mang' and (not (args.get('x') or (args.get('a') and args.get('b')))):
        tool, args = rule_parse(qs)
    if args.get('x') and (re.search('cùng (?:công ty|hãng|trung tâm)|thuộc (?:công ty|hãng)', qs) or any((w[:1].isupper() for w in re.findall('trung tâm\\s+(\\S+)', qs)))):
        tool = 'cung_cong_ty'
    if len(ents) == 1 and re.search('(?:thuộc|nằm (?:ở|trong)|ở)\\s+(?:cộng đồng|cụm)', qs, re.I) and (not re.search('toàn mạng|cả mạng', qs, re.I)):
        tool, args = ('cong_dong_cua', {'x': ents[0]['id']})
    if tool == 'toan_mang' and len(ents) == 1 and re.search('cộng đồng|cụm', qs, re.I) and (not re.search('toàn mạng|cả mạng|các cộng đồng|những cộng đồng', qs, re.I)):
        tool, args = ('cong_dong_cua', {'x': ents[0]['id']})
    if ents and re.search('(?:có|từng|đã) (?:sáng tác|viết bài|viết nhạc|làm nhạc)', qs_raw, re.I) and (not re.search('cho (?:cả )?\\w', qs_raw)):
        tool, args = ('hat_nhac_cua', {'x': ents[0]['id']})
    if len(ents) >= 2 and question_form(qs_raw, None, md) == 'co_khong' and (tool not in ('nhac_si_chung',)):
        tool, args = ('duong_noi', {'a': ents[0]['id'], 'b': ents[1]['id']})
    if ents and re.search('showbiz|giải trí|làng nhạc|ca hát|đi hát|sự nghiệp|hoạt động âm nhạc|nghệ thuật|làm nghề|nghề gì|làm gì', qs, re.I) and (not re.search('học trò|thầy|sáng tác|song ca|nhóm|công ty|hãng|giải|cuộc thi', qs, re.I)):
        tool, args = ('chan_dung', {'x': ents[0]['id']})
    if h.choose_tool in TOOLS:
        tool = h.choose_tool
        args = {'a': ents[0]['id'], 'b': ents[1]['id']} if tool in ('duong_noi', 'nhac_si_chung') and len(ents) >= 2 else {'x': ents[0]['id']} if ents else {}
    elif len(ents) >= 2 and (not h.choose_id):
        enough = ' ' + re.sub('[^\\w\\s]', ' ', strip_accents(qs_raw)) + ' '
        for e in ents:
            for t in [e['name'], _orig(e['name'])] + (e.get('aliases') or []):
                enough = enough.replace(' ' + strip_accents(_orig(t)) + ' ', ' ')
        if not re.search(f'\\b(?:{KW_QH})\\b', enough):
            a_, b_ = (_orig(ents[0]['name']), _orig(ents[1]['name']))
            return _lookup(f'Bạn muốn biết gì về {a_} và {b_}?', cong_cu='lam_ro', thuc_the=ents[:2], lam_ro={'loai': 'y_dinh', 'cau_hoi': qs_raw, 'lua_chon': [{'chon_tool': 'duong_noi', 'nhan': 'Hai người quen nhau qua ai', 'mo_ta': 'chuỗi quan hệ nối hai người'}, {'chon_tool': 'nhac_si_chung', 'nhan': 'Nhạc sĩ viết bài cho cả hai', 'mo_ta': 'những nhạc sĩ chung'}, {'chon_tool': 'chan_dung', 'nhan': f'Giới thiệu {a_}', 'mo_ta': 'chân dung ngắn', 'chon_id': ents[0]['id']}]})
    if tool and tool != 'toan_mang':
        for k in ('a', 'b') if tool in ('duong_noi', 'nhac_si_chung') else ('x',):
            cur = args.get(k)
            e = next((e for e in ents if e['id'] == cur), None)
            if not e:
                continue
            uv = name_candidates(e)
            if len(uv) < 2:
                continue
            if h.choose_id in uv:
                args[k] = h.choose_id
            else:
                ok = has_relation(uv, tool) if k == 'x' else uv
                if len(ok) == 1:
                    args[k] = ok[0]
                elif len(ok) >= 2:
                    return _lookup(clarify_sentence(ok[:4]), cong_cu='lam_ro', thuc_the=ents, lam_ro={'loai': 'thuc_the', 'cau_hoi': qs_raw, 'lua_chon': [short_description(i) for i in ok[:4]]})
            if args[k] != cur:
                nd = q('MATCH (n:Entity {node_id:$x}) RETURN n.node_id AS id, n.name AS name, n.type AS type, coalesce(n.pagerank,0) AS pr', x=args[k])
                ents = [nd[0] if x['id'] == cur else x for x in ents]
    swap = None
    try:
        facts, data = whole_network(qs, use_llm=h.llm) if tool == 'toan_mang' else run_tool(tool, args)
        if tool in ('hat_nhac_cua', 'nhac_si_cua') and facts and re.search('Tổng cộng[^\\d]*\\b0\\b', facts[0]):
            inverse = 'nhac_si_cua' if tool == 'hat_nhac_cua' else 'hat_nhac_cua'
            f2, d2 = run_tool(inverse, args)
            if f2 and (not re.search('Tổng cộng[^\\d]*\\b0\\b', f2[0])):
                ghi = 'Lưu ý: trong đồ thị không có nhạc sĩ nào sáng tác cho ⟨X⟩; dưới đây là chiều ngược lại – các ca sĩ hát bài do ⟨X⟩ viết.' if tool == 'nhac_si_cua' else 'Lưu ý: trong đồ thị ⟨X⟩ không viết bài cho ai; dưới đây là chiều ngược lại – các nhạc sĩ đã viết bài cho ⟨X⟩.'
                swap, tool, facts, data = (f'{tool}->{inverse}', inverse, [ghi] + f2, d2)
                if data.get('nguon'):
                    data['nguon'] = [None] + data['nguon']
    except Exception as ex:
        return {'tra_loi': f'Lỗi khi truy vấn: {ex}', 'cong_cu': tool, 'su_kien': [], 'via': via}
    item = make_items(tool, facts, data)
    w_new = None
    name_val = {e['id']: e['name'] for e in ents}
    tx = name_val.get(args.get('x')) or (q('MATCH (n:Entity {node_id: $x}) RETURN n.name AS n', x=args.get('x'))[0]['n'] if args.get('x') else 'nghệ sĩ')
    tx = _orig(tx) or tx
    if tool != 'toan_mang':
        facts = [f.replace('⟨X⟩', tx) for f in facts]
    reply = None
    rows_name = [r.get('name') for r in (data or {}).get('rows', []) if r.get('name')]
    if md == 'ngan' and item and rows_name and facts and facts[0].startswith('Tổng cộng') and (question_form(qs_raw, tool, md) in ('ngan', 'dem')):
        sentence0 = re.sub('\\s*\\((?:bên dưới|dưới đây)[^)]*\\)', '', facts[0]).split(':', 1)[-1].strip().rstrip('.')
        name4 = [re.sub('\\s*\\(.*?\\)\\s*$', '', t) for t in dict.fromkeys(rows_name)][:4]
        m_n = re.search('\\d+', sentence0)
        n_sub = (int(m_n.group(0)) if m_n else len(rows_name)) - len(name4)
        sentence0 = re.sub('\\s*\\([^)]*\\)', '', re.sub('là thầy/HLV của (\\d+) người', 'có \\1 học trò', sentence0))
        reply = sentence0[:1].upper() + sentence0[1:] + ', gồm ' + ', '.join(name4) + (f' và {n_sub} người khác.' if n_sub > 0 else '.')
        return {'tra_loi': reply, 'cong_cu': tool, 'args': args, 'su_kien': facts[:40], 'nguon': (data or {}).get('nguon'), 'wiki_moi': None, 'muc': item, 'muc_do': md, 'du_lieu': data, 'via': via, 'thuc_the': ents, 'kiem_chung': None, 'doi_chieu': swap, 'cong_cu_slm': tool_slm}
    if LLM_URL and facts and h.llm:
        form = question_form(qs_raw, tool, md)
        sysm = DOM.ap("Bạn trả lời câu hỏi về nghệ sĩ nhạc Việt, CHỈ dựa vào DỮ KIỆN được cho. Viết tiếng Việt tự nhiên, gọi người bằng tên. Không thêm thông tin, năm tháng hay lời khen không có trong dữ kiện; nếu dữ kiện không trả lời được câu hỏi thì nói 'Dữ liệu hiện có chưa ghi thông tin này.'") + " Không mở đầu bằng 'Dựa trên', 'Dữ liệu ghi', 'Chào bạn'." + (' Không nhắc chỉ số mạng hay thuật toán.' if CLIENT else ' Ghi nguồn dạng [n] cuối câu.') + '\nYêu cầu: ' + FORM[form] + ('\nDòng [1] là số người nối giữa hai cộng đồng: nêu nó trước.' if tool == 'toan_mang' and data.get('map') and data['map'][0].get('cau_noi') else '') + '\n' + GUARD.INSTRUCTION_SAFETY
        q_llm = re.sub('showbiz|làng giải trí|giới giải trí|ngành giải trí|làng nhạc|giới nghệ sĩ', 'hoạt động âm nhạc (ca hát, sáng tác, biểu diễn)', qs, flags=re.I)
        u = f'Câu hỏi: {q_llm}\n' + GUARD.wrap_facts(drop_technical(facts[:40]) if CLIENT else facts[:40])
        hs = '\n'.join(filter(None, (profile(e['id']) for e in ents[:2] if e.get('type') != 'TAC_PHAM')))
        u = ('NGỮ CẢNH VỀ NGHỆ SĨ:\n' + GUARD.clean(hs, 900) + '\n\n' if hs else '') + f"Câu hỏi: {q_llm}\nCách hiểu: câu hỏi dạng '{form}'" + (f', hỏi về {', '.join((e['name'] for e in ents[:2]))}' if ents else '') + '\n' + u.split('\n', 1)[1]
        ls = []
        for t in h.history[-2:]:
            qq, aa = (GUARD.check_question(str(t.get('q', '')))[0], GUARD.clean(str(t.get('a', '')), 300))
            if qq and aa:
                ls += [{'role': 'user', 'content': qq}, {'role': 'assistant', 'content': aa}]
        msgs = [{'role': 'system', 'content': sysm}] + ls + [{'role': 'user', 'content': u}]
        reply = call_llm(msgs, {'ngan': 160, 'co_khong': 120, 'dem': 140, 'noi': 220, 'gioi_thieu': 300, 'chi_tiet': 420, 'toan_mang': 500}[form])
        if form in ('co_khong', 'dem'):
            md = 'ngan'
        reply, kc = check_answer(reply, facts[:40], qs, msgs, name_list=[r.get('name') for r in (data or {}).get('rows', []) if r.get('name')], tool=tool)
        reply = GUARD.check_output(reply, [t['url'] for n in (data or {}).get('nguon') or [] if n for t in n.get('trang', [])])
        reply = GUARD.drop_opinions(reply, facts[:40]) or reply
        if reply and item and (form not in ('co_khong',)) and facts and facts[0].startswith('Tổng cộng'):
            m_t = re.search('\\d+', facts[0])
            if m_t and m_t.group(0) not in reply.split('.')[0]:
                reply = re.sub('\\s*\\((?:bên dưới|dưới đây)[^)]*\\)', '', facts[0]).replace('Tổng cộng trong đồ thị: ', '').replace('Tổng cộng: ', '').replace('⟨X⟩', tx) + '. ' + re.sub('^(Trong số đó|Trong đó),?\\s*', '', reply)
        if reply and tool != 'toan_mang':
            name_x = re.sub('\\s*\\(.*?\\)\\s*$', '', tx)
            reply = re.sub('\\b(của|cho|do|với|về) (bà|ông|cô|anh|chị)\\b', lambda m: m.group(1) + ' ' + name_x, reply)
            reply = re.sub('(^|[.!?]\\s+|\\n[-*•]?\\s*)(Bà|Ông|Cô|Anh|Chị)(?= )', lambda m: m.group(1) + name_x, reply)
            reply = re.sub('(?<=[\\s,;])(bà|ông|cô)(?= [a-zà-ỹ])', name_x, reply)
        reply = GUARD.shorten(reply, md == 'ngan')
        f_total = next((f for f in facts if f.startswith('Tổng cộng')), None)
        reply = _remaining(reply, re.search('Tổng cộng[^\\d]*(\\d+)', f_total) if f_total else None, [r.get('name') for r in (data or {}).get('rows', []) if r.get('name')], qs)
        via = 'llm' if reply else via
    else:
        kc = None
    if not reply:
        reply = template_answer(tool, facts, data)
    ng = (data or {}).pop('nguon', None) or []
    ng = (ng + [None] * len(facts))[:len(facts[:40])]
    return {'tra_loi': reply, 'cong_cu': tool, 'args': args, 'su_kien': facts[:40], 'nguon': ng, 'wiki_moi': w_new, 'muc': item, 'muc_do': md, 'du_lieu': data, 'via': via, 'thuc_the': ents, 'kiem_chung': kc, 'doi_chieu': swap, 'cong_cu_slm': tool_slm}
PAT_REMAINING = '(và|còn lại)\\s+(\\d+)\\s+((?:người|nghệ sĩ|ca sĩ|nhạc sĩ|học trò|thí sinh)(?:[^.\\n\\d]{0,12}khác)?)'

def _remaining(txt, m_t, name_list, qs):
    if not txt or not re.search(PAT_REMAINING, txt):
        return txt
    if m_t:
        if name_list:
            bt = CLAIM.strip_accents(txt)
            n_name = len({n for n in name_list if re.search('(?<!\\w)' + re.escape(CLAIM.strip_accents(re.sub('\\s*\\(.*?\\)\\s*$', '', n))) + '(?!\\w)', bt)})
        else:
            n_name = len({n for n in CLAIM.names_in(txt) if CLAIM.strip_accents(n) not in CLAIM.strip_accents(qs)})
        child = int(m_t.group(1)) - n_name
        return re.sub(PAT_REMAINING, (lambda m: f'{m.group(1)} {child} {m.group(3)}') if child > 0 else '', txt)
    return re.sub(PAT_REMAINING, lambda m: f'{m.group(1)} những {m.group(3)}', txt)

def check_answer(txt, facts, qs, msgs, max_tokens=700, name_list=None, tool=None):
    if not txt:
        return (None, None)
    ctx = facts + [qs]
    f_total = next((f for f in facts if f.startswith('Tổng cộng')), None)
    m_t = re.search('Tổng cộng[^\\d]*(\\d+)', f_total) if f_total else None
    txt = _remaining(txt, m_t, name_list, qs)

    def errors(t):
        e = CLAIM.wrong_numbers(t, ctx) + CLAIM.wrong_names(t, ctx)
        for line in t.split('\n') if tool == 'toan_mang' else []:
            ks = set(re.findall('#(\\d+)\\b', re.sub('\\[[\\d,\\s\\]\\[]+\\]', ' ', line)))
            if ks:
                fk = [f for f in facts if any((re.search(f'#{k}\\b', f) for k in ks))]
                if fk:
                    e += [f'{x} (không thuộc cộng đồng #{'/#'.join(sorted(ks))})' for x in CLAIM.wrong_numbers(line, fk + [qs]) if x not in e]
        for m in re.finditer('(?:cộng đồng|cụm)\\s+(?:[^\\s.,;\\n]+\\s+){0,5}?(?:lớn nhất|đông nhất|nhiều (?:người|thành viên) nhất)|(?:lớn nhất|đông nhất)\\s+(?:là|thuộc về)\\s+(?:cộng đồng|cụm)[^.\\n]{0,60}', t):
            big = max(REPORT.values(), key=lambda b: b['so_node']) if REPORT else None
            if big and f'#{big['id']}' not in m.group(0) and (CLAIM.strip_accents(big['tieu_de'].split(' – ')[0]) not in CLAIM.strip_accents(m.group(0))):
                e.append(f"so sánh 'lớn nhất' sai (lớn nhất là #{big['id']} {big['tieu_de']})")
        return e
    wrong = errors(txt)
    kc = {'lan_viet': 1, 'loi_lan_1': wrong}
    if wrong:
        txt2 = call_llm(msgs + [{'role': 'assistant', 'content': txt}, {'role': 'user', 'content': 'Các số liệu / tên sau KHÔNG có trong sự kiện: ' + ', '.join(wrong) + ". Viết lại câu trả lời, chỉ dùng số và tên có trong sự kiện (số lượng tổng lấy từ dòng 'Tổng cộng')."}], max_tokens)
        if txt2:
            txt, kc['lan_viet'] = (txt2, 2)
        wrong = errors(txt)
        if wrong:
            out, drop = ([], [])
            for line in txt.split('\n'):
                parts = CLAIM.split_sentences(line)
                keep = [p for p in parts if not errors(p)]
                drop += [p for p in parts if errors(p)]
                if keep or not line.strip():
                    out.append(' '.join(keep))
            txt = re.sub('\\n{3,}', '\n\n', '\n'.join(out)).strip()
            kc['da_bo'] = drop
            if len(txt) < 20:
                return (None, kc)
            lead = f_total or next((f for f in facts if f.startswith('Khoảng cách')), None)
            if CLAIM.is_bullet(txt.split('\n')[0]) and lead:
                txt = re.sub('\\s*\\((?:bên dưới|dưới đây)[^)]*\\)', '', lead).replace('Tổng cộng trong đồ thị:', 'Tổng cộng:') + f' [{facts.index(lead) + 1}].\n' + txt
    txt = _remaining(txt, m_t, name_list, qs)
    return (txt, kc)
LIST_TOOLS = {'hat_nhac_cua', 'nhac_si_cua', 'song_ca_cua', 'hoc_tro_cua', 'thay_cua', 'nhac_si_chung', 'ban_cua_ban'}

def make_items(tool, facts, data):
    rows = (data or {}).get('rows') or []
    if tool not in LIST_TOOLS or not rows:
        return None
    ng = (data or {}).get('nguon') or []
    off = len(facts) - len(rows)
    out = []
    for i, r in enumerate(rows):
        if tool in ('hat_nhac_cua', 'nhac_si_cua', 'song_ca_cua'):
            aux = [f'«{r['bai']}»' if r.get('bai') else '', f'tiết mục {r['k']} người' if r.get('k') and r['k'] > 2 else '']
        elif tool == 'hoc_tro_cua':
            aux = [r.get('cuoc_thi') or '', 'nhạc sĩ viết cho: ' + ', '.join(r['nhac_si']) if r.get('nhac_si') else '']
        elif tool == 'thay_cua':
            aux = [r.get('cuoc_thi') or '']
        elif tool == 'nhac_si_chung':
            aux = [f'cho {r['an']}: «{r.get('bai_a') or '?'}»', f'cho {r['bn']}: «{r.get('bai_b') or '?'}»']
        else:
            aux = [f'qua {r['c']} bạn song ca: ' + ', '.join(r.get('qua') or [])]
        out.append({'id': r.get('id'), 'ten': r.get('name'), 'phu': [x for x in aux if x], 'n': off + i + 1, 'nguon': ng[off + i] if off + i < len(ng) else None})
    return out

def template_answer(tool, facts, data):
    if not facts:
        return 'Đồ thị chưa có thông tin cho câu hỏi này.'
    if tool == 'toan_mang':
        return '**Tổng quan từ các báo cáo cộng đồng:**\n' + '\n'.join((f'- {f} [{i + 1}]' for i, f in enumerate(facts[:6])))
    if tool == 'duong_noi':
        ps = data.get('paths') or []
        if not ps:
            return facts[0]
        p = ps[0]
        return f'**{p['nodes'][0]['name']}** và **{p['nodes'][-1]['name']}** cách nhau **{p['buoc']} bước** (nêu {len(ps)} đường ngắn nhất).\n' + '\n'.join((f'- {f} [{i + 1}]' for i, f in enumerate(facts[:5])))
    head = {'nhac_si_chung': 'Các nhạc sĩ sáng tác cho cả hai:', 'hat_nhac_cua': 'Ca sĩ hát nhạc của nhạc sĩ này (xếp theo PageRank):', 'nhac_si_cua': 'Nhạc sĩ đã sáng tác cho ca sĩ này:', 'song_ca_cua': 'Những người từng song ca / hát cùng:', 'ban_cua_ban': 'Gợi ý kết nối (bạn của bạn song ca, 2 bước):', 'hoc_tro_cua': 'Học trò / thí sinh và nhạc sĩ đã viết cho họ (3 bước):', 'cung_cong_ty': 'Công ty và nghệ sĩ cùng công ty:', 'cong_dong_cua': 'Vị trí trong cộng đồng:', 'chan_dung': 'Tóm tắt chân dung:'}.get(tool, 'Kết quả:')
    return f'**{head}**\n' + '\n'.join((f'- {f} [{i + 1}]' for i, f in enumerate(facts[:8]))) + (f'\n- … và {len(facts) - 8} mục khác' if len(facts) > 8 else '')
VT_ERROR = {'hub kết nối': 'đầu mối nối nhiều cộng đồng', 'hub nội cụm': 'trung tâm trong cộng đồng của mình', 'nút kết nối': 'cầu nối giữa các cộng đồng', 'thành viên nội cụm': 'phần lớn quan hệ nằm trong cộng đồng của mình', 'ngoại vi': 'ở vùng rìa mạng, ít quan hệ'}

def summary_template(p):
    nd, cs, cd, vt = (p['node'], p['chi_so'] or {}, p['cong_dong'] or {}, p.get('vai_tro') or {})
    name_val = re.sub('\\s*\\(.*?\\)\\s*$', '', nd['name'])
    c1 = f'{name_val} là {profession_vi(nd)}'
    if vt.get('ho_dong_nhac'):
        c1 += ', hoạt động ở dòng nhạc ' + ', '.join(vt['ho_dong_nhac'][:3])
    if vt.get('nam') and vt.get('the_he') != '?':
        c1 += f', sinh năm {vt['nam']}'
    sentence = [c1 + '.']
    if cs and (not CLIENT):
        num = f'{cs['so_nguoi']:,}'.replace(',', '.')
        c2 = f'Trong {num} nghệ sĩ có quan hệ với người khác, {name_val} xếp hạng {cs['pagerank_hang']} theo PageRank' + (f', thuộc cộng đồng «{(cd.get('tieu_de') or cd.get('ten') or '').split(' – ')[0]}» gồm {cd['so_node']} người' if cd else '')
        if cs.get('vai_tro_mang'):
            c2 += f'; vai trò {cs['vai_tro_mang']}, tức {VT_ERROR.get(cs['vai_tro_mang'], '')}'
        sentence.append(c2 + '.')
    qh = []
    for g, L in p['nhom'].items():
        if not g.startswith(('1', '2', '3', '4')):
            continue
        theo = {}
        for r in L:
            theo.setdefault(r['nhan'], []).append(re.sub('\\s*\\(.*?\\)\\s*$', '', r['other']['name']))
        for label, ds in list(theo.items())[:2]:
            qh.append(f'{label} {', '.join(dict.fromkeys(ds[:3]))}')
    if qh:
        sentence.append(f'Về quan hệ, {name_val} ' + '; '.join(qh[:4]) + '.')
    return ' '.join(sentence)

def lead_text(nid, k=3):
    """intl: k câu đầu của phần mở đầu bài enwiki (kho đoạn văn cục bộ, SONG) – tóm tắt ưu tiên văn bản cục bộ, không gọi API."""
    out = []
    for d in sorted((d for d in SONG.get(nid, []) if d.get('loai') == 'LEAD'), key=lambda d: d.get('thu_tu', 0)):
        out += d.get('cau') or [d['doan']]
        if len(out) >= k:
            break
    return ' '.join(out[:k])

@app.get('/api/tomtat/{nid}')
def summarize(nid: str):
    p = portrait(nid)
    nd, cs, cd = (p['node'], p['chi_so'] or {}, p['cong_dong'] or {})
    facts = [f'{nd['name']}: nghề {profession_vi(nd)}']
    if DOM.INTL and lead_text(nid):
        facts.append('Mở đầu bài Wikipedia tiếng Anh: ' + lead_text(nid))
    if cs:
        facts.append(f'PageRank hạng {cs['pagerank_hang']}/{cs['so_nguoi']} (cao hơn {cs['bach_phan_vi_pagerank']}% số người); k-core {cs['core']}/{cs['k_max']}' + ('; thuộc hạt nhân toàn mạng' if cs['hat_nhan'] else ''))
        if cs.get('vai_tro_mang'):
            facts.append(f'vai trò trong mạng: {cs['vai_tro_mang']} – {VT_ERROR.get(cs['vai_tro_mang'], '')}; hạng {cs['hang_cong_dong']} trong cộng đồng; quan hệ trực tiếp với {cs['bac_nguoi']} người')
    if cd:
        inside = cd['x_trong_hat_nhan']
        facts.append(f'{nd['name']} thuộc cộng đồng #{cd['id']} «{cd.get('tieu_de') or cd['ten']}» gồm {cd['so_node']} người; ' + ((f'{nd['name']} nằm trong nhóm hạt nhân của cộng đồng' if inside else f'{nd['name']} KHÔNG nằm trong nhóm hạt nhân của cộng đồng') + f' (hạt nhân có {cd['so_hat_nhan']} người, tiêu biểu: {', '.join(cd['hat_nhan_ten'][:6])})' if cd['so_hat_nhan'] else 'cụm không có nhóm hạt nhân'))
    for g, L in p['nhom'].items():
        if g.startswith(('1', '2', '3', '4', 'Dòng')):
            facts.append(f'{g}: ' + '; '.join((f'{r['nhan']} {r['other']['name']}' + (f' ({r['bai']})' if r['bai'] else '') for r in L[:6])))
    if p['cong_tac_gan']:
        facts.append('Cộng tác gần nhất: ' + ', '.join((x['name'] for x in p['cong_tac_gan'][:5])))
    txt = None
    if LLM_URL:
        sysm = "Viết đoạn chân dung 3–4 câu tiếng Việt về một nghệ sĩ, CHỈ dùng các sự kiện đánh số, ghi nguồn [n] sau mỗi ý. Nêu: nghề và dòng nhạc; vị trí trong mạng (PageRank, cộng đồng, hạt nhân) diễn giải dễ hiểu; 2–3 mối quan hệ tiêu biểu. Không mở đầu bằng 'Dựa trên', không liệt kê khô, văn phong báo chí ngắn gọn. Gọi bằng tên, không dùng đại từ 'bà/ông/anh/chị'; chỉ nói 'thầy/HLV' khi sự kiện ghi 'là thầy / HLV của'; 'phát hành qua hãng' không phải 'trực thuộc quản lý'. KHÔNG dùng tính từ đánh giá không có trong sự kiện (nổi tiếng, kinh điển, huyền thoại, xuất sắc, tiêu biểu nhất…); không dùng đại từ Ông/Bà/Cô/Anh/Chị ở đầu câu."
        if CLIENT:
            facts = drop_technical(facts)
            sysm = sysm.replace('vị trí trong mạng (PageRank, cộng đồng, hạt nhân) diễn giải dễ hiểu; ', '') + ' Không nhắc chỉ số mạng, PageRank, cộng đồng, hạt nhân.'
        msgs = [{'role': 'system', 'content': sysm + '\n' + GUARD.INSTRUCTION_SAFETY}, {'role': 'user', 'content': GUARD.wrap_facts(facts)}]
        txt, _kc = check_answer(call_llm(msgs, 400), facts, nd['name'], msgs, 400)
        txt = GUARD.check_output(txt)
        txt = GUARD.drop_opinions(txt, facts) or txt
    if txt:
        name_val = re.sub('\\s*\\(.*?\\)\\s*$', '', nd['name'])
        txt = re.sub('(?<=[\\s,])(bà|ông|cô|anh|chị)(?= (giữ|còn|cũng|đã|là|được|có|đóng|trực|thường|vẫn|từng|cho|với)\\b)', name_val, txt)
        txt = re.sub('\\b(của|cho|do|với|về) (bà|ông|cô|anh|chị)\\b', lambda m: m.group(1) + ' ' + name_val, txt)
        txt = re.sub('(^|[.!?]\\s+)(Bà|Ông|Cô|Anh|Chị)(?= )', lambda m: m.group(1) + name_val, txt)
    if not txt and CLIENT:
        facts = drop_technical(facts)
    return {'tom_tat': txt or summary_template(p), 'su_kien': facts, 'via': 'llm' if txt else 'mau'}

@app.get('/api/kham_pha')
def explore():
    f = os.path.join(ROOT, 'app/data/kham_pha_intl.json' if DOM.INTL else 'app/data/kham_pha.json')
    return json.load(open(f)) if os.path.exists(f) else {}
_PAIR_ITEM = {}

def heading_levels(nid):
    if nid in _PAIR_ITEM:
        return _PAIR_ITEM[nid]
    out = {}
    try:
        import sqlite3
        import zlib
        f = os.path.join(ROOT, 'data/viwiki.sqlite')
        pid = (q('MATCH (n:Entity {node_id:$x}) RETURN n.page_id AS p', x=nid) or [{}])[0].get('p')
        if pid and os.path.exists(f):
            db = sqlite3.connect(f'file:{f}?mode=ro', uri=True)
            r = db.execute('SELECT wikitext_z FROM pages WHERE page_id=?', (int(float(pid)),)).fetchone()
            db.close()
            if r and r[0]:
                txt = zlib.decompress(r[0]).decode()
                for m in re.finditer('(?m)^(={2,6})\\s*(.+?)\\s*\\1\\s*$', txt):
                    name_val = re.sub('\\[\\[(?:[^|\\]]*\\|)?([^\\]]*)\\]\\]', '\\1', m.group(2))
                    name_val = re.sub("'{2,}|<[^>]+>", '', name_val).strip()
                    out.setdefault(name_val, len(m.group(1)))
    except Exception:
        pass
    _PAIR_ITEM[nid] = out
    return out

@app.get('/api/bai/{nid}')
def article(nid: str):
    item = {}
    for d in sorted(SONG.get(nid, []), key=lambda d: d.get('thu_tu', 0)):
        item.setdefault(d['muc'], []).append(d['doan'])
    pair = heading_levels(nid)
    return [{'muc': m, 'doan': L, 'cap': 1 if m == 'Mở đầu' else pair.get(m, 2)} for m, L in item.items()]

@app.get('/api/status')
def status():
    return {'llm': bool(LLM_URL), 'llm_model': LLM_MODEL if LLM_URL else None, 'graph': SNA['phien_ban'], 'so_node': q('MATCH (n:Entity) RETURN count(n) AS c')[0]['c'], 'so_canh': q('MATCH (:Entity)-[r]->(:Entity) RETURN count(r) AS c')[0]['c']}
from app.core import dialogue as DLG
if DOM.SCOPE:  # câu phạm vi theo lĩnh vực (APP_DOMAIN); 'vn' giữ câu gốc của dialogue
    DLG.SCOPE = DOM.SCOPE
from app import program as PROG
_TT = os.path.join(ROOT, 'app/data/thuoc_tinh.json')
_DV = os.path.join(ROOT, 'app/data/doan_van.jsonl')
# intl: đoạn văn enwiki theo QID (node_id en:<QID>; intl/build_doan_van.py từ bản dump cục bộ) – tiểu sử cho "X là ai", đoạn dự phòng
# cho câu thuộc tính, mục bài viết (/api/bai), câu nguồn (wiki_source). Thống kê từ thường (D['VAN'], _is_common_word) vẫn đọc bản
# VN như trước để nhận diện tên không đổi.
_DV_INTL = os.path.join(ROOT, 'app/data/doan_van_intl.jsonl')
_DV_DOAN = _DV_INTL if DOM.INTL and os.path.exists(_DV_INTL) else _DV
# Mục enwiki mang tên tiếng Anh; dialogue.find_passage ưu tiên mục theo từ vựng mục của bản VN ('mở đầu|tiểu sử', 'sự nghiệp'…). Loại mục
# (intl/build_doan_van.py: LEAD / EARLY / CAREER / STYLE) → tên mục VN tương ứng đứng trước tên gốc, chỉ trong bản đưa vào DLG (/api/bai giữ tên gốc).
_KIND_VN = {'EARLY': 'Tiểu sử', 'CAREER': 'Sự nghiệp', 'STYLE': 'Phong cách âm nhạc'}

def _muc_vn(d):
    return f"{_KIND_VN[d['loai']]} – {d['muc']}" if d.get('loai') in _KIND_VN else d['muc']
SONG = C.defaultdict(list)
if os.path.exists(_DV_DOAN):
    for _l in open(_DV_DOAN):
        _d = json.loads(_l)
        SONG[_d['node_id']].append(_d)
DLG.init(chay_cong_cu=run_tool, tra_loi_mau=template_answer, q=q, goi_llm=call_llm, goi_llm_dong=call_llm_stream, ollama_chat=ollama_chat, lien_quan_nhom=group_relations, LLM_URL=LLM_URL, VAI_TRO=ROLE_NAMES, nghe_vi=profession_vi, cu_ask=_legacy_ask, TT=json.load(open(_TT)) if os.path.exists(_TT) else {}, DOAN=[{**d, 'muc': _muc_vn(d)} for L in SONG.values() for d in L] if _DV_DOAN != _DV else [json.loads(l) for l in open(_DV)] if os.path.exists(_DV) else [], NAMES=DOM.ten_hien_thi(q('MATCH (n:Entity) RETURN n.node_id AS id, n.name AS name, n.type AS type, n.aliases AS aliases, n.name_vi AS name_vi, n.subtypes AS subtypes, coalesce(n.pagerank, 0) AS pr')))
if _DV_DOAN != _DV and os.path.exists(_DV):
    DLG.D['VAN'] = ' '.join(json.loads(l)['doan'] for l in open(_DV))  # thống kê từ thường giữ nguyên nguồn cũ (xem _DV_INTL)
    DLG._COUNT_TEXT.clear()
    DLG._COMMON_WORD.clear()
from app.nlu import role_frame as _RF_
# Ẩn khoá quan hệ không có cạnh trong đồ thị đang nạp (đồ thị quốc tế: không có bài hát / cuộc thi / giải / hãng phát hành).
_an_ = _RF_.an_khoa_khong_canh(set(DLG.D.get('edge_src_types') or {}))
print('cap_loai_them:', _RF_.RC.dong_bo_cap_loai(DLG.D.get('edge_pairs')) if DOM.INTL else [], flush=True)  # cặp loại nút thực có trên cạnh của từng khoá
print('khoa_an:', sorted(_an_), '| danh_muc_an:', sorted(_RF_.RC.KHOA_AN), flush=True)
import threading as _th_
_th_.Thread(target=DLG._corpus_counts, daemon=True).start()

def _warm_up():
    try:
        from app.retrieval import text_retrieval as TR
        from app.core import pipeline as PIPE
        TR.load()
        DLG._corpus_counts()
        top_ = DLG.orig(max((n for n in DLG.D['node'].values() if n.get('type') == 'NGUOI'), key=lambda n: n.get('pr') or 0)['name'])
        for q_, c_ in ((f'{top_} là ai ?', 'tc-lamnong-khoi-dong-1'), (f'{top_} sinh năm nào ?', 'tc-lamnong-khoi-dong-2')):
            PIPE.answer(q_, c_)
        print('làm nóng xong', flush=True)
    except Exception as ex:
        print('làm nóng lỗi:', ex, flush=True)
_th_.Thread(target=_warm_up, daemon=True).start()
PROG.init(q=q, root=ROOT, tt=DLG.D.get('TT') or {}, st_of=DLG.state_of, llm_call=call_llm, llm_url=LLM_URL, related_group=group_relations, concat=list((DLG.D.get('NOI') or {}).keys()), condition_old=lambda t: bool(DLG.RE_NAME_IS.search(t) or DLG.find_place(t)))
from app.core import name_context as NCTX
from app.generation import answer_tone as TONE
from app.program import detector as DET, schema as SCHEMA
NCTX.init(DET, SCHEMA.LD['node'])
DLG.D['luu_dia'] = True
DLG.D['ngu_canh'] = NCTX
DLG.D['chuong_trinh'] = PROG.handle
if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host=os.environ.get('HOST', '127.0.0.1'), port=int(os.environ.get('PORT', '8765')))
