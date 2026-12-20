import json
import math
import os
import re
import threading
import time
from collections import defaultdict
from pathlib import Path
from app.core import dialogue as DLG
from app import domain as DOM
# intl: mẩu tiểu sử enwiki theo en:<QID> (intl/build_doan_van.py); vector do vec_vast trên Vast nhúng khi được hỏi, không lưu ở đây
FOLDER = Path(__file__).resolve().parent.parent / 'data' / ('chi_muc_intl' if DOM.INTL else 'chi_muc')
RRF_K = 60
N_BRANCH = 50
B_TT = 1.0 / (RRF_K + 1)
W_BM25 = float(os.environ.get('TRUY_W_BM25', '0.2'))
_KEY = threading.Lock()
_CM = {}

def enabled():
    return os.environ.get('TRUY') == '1'

def _tokens(s):
    return [w for w in re.findall('[\\w\\-]+', DLG.strip_accents(DLG.canon(s or ''))) if len(w) > 1]

def load():
    if _CM:
        return _CM
    with _KEY:
        if _CM:
            return _CM
        if not (FOLDER / 'doan.jsonl').exists():
            return {}
        t0 = time.time()
        passage = [json.loads(l) for l in open(FOLDER / 'doan.jsonl')]
        use = {DLG.strip_accents(w) for w in DLG.STOP}
        post, long_ = (defaultdict(list), [])
        for j, d in enumerate(passage):
            tk = [w for w in _tokens(d['text']) if w not in use]
            long_.append(len(tk))
            tf = defaultdict(int)
            for w in tk:
                tf[w] += 1
            for w, c in tf.items():
                post[w].append((j, c))
        theo_tt = defaultdict(list)
        for j, d in enumerate(passage):
            for i in d['ids']:
                theo_tt[i].append(j)
        n = len(passage)
        _CM.update(doan=passage, post=dict(post), dai=long_, tb=sum(long_) / max(1, n), n=n, dung=use, idf={w: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for w, p in post.items()}, theo_tt=dict(theo_tt), giay_nap=round(time.time() - t0, 1))
        return _CM

def bm25(q, subset=None, n=N_BRANCH, k1=1.2, b=0.6, drop=()):
    cm = load()
    if not cm:
        return []
    drop_ = {w for t in drop for w in _tokens(t)}
    qt = [w for w in dict.fromkeys(_tokens(q)) if w not in cm['dung'] and w not in drop_]
    s = defaultdict(float)
    for w in qt:
        for j, c in cm['post'].get(w, ()):
            if subset is not None and j not in subset:
                continue
            s[j] += cm['idf'][w] * c * (k1 + 1) / (c + k1 * (1 - b + b * cm['dai'][j] / cm['tb']))
    return sorted(s.items(), key=lambda x: -x[1])[:n]

def query_vector(q, name_val=(), mask=False):
    from app.retrieval import vector_client
    sentence = vector_client.mask_names(q, name_val) if mask else q
    return vector_client.sentence_vector(sentence)
NAME_TYPE = {'NGUOI': 'người', 'NHOM_NHAC': 'nhóm nhạc', 'BAI_HAT': 'bài hát', 'ALBUM': 'album', 'CUOC_THI': 'cuộc thi', 'GIAI_THUONG': 'giải thưởng', 'CONG_TY': 'công ty', 'DONG_NHAC': 'dòng nhạc', 'TIET_MUC': 'tiết mục'}
PATH = os.environ.get('TRUY_DUONG', 'khong')

def candidate_passages(link):
    cm = load()
    subset = {}
    for i in link:
        for j in cm['theo_tt'].get(i, ()):
            subset.setdefault(j, [(i, _step_label(cm['doan'][j]), _counterpart(cm['doan'][j], i))])
    hx = {}
    for j, d in list(subset.items()):
        dn = cm['doan'][j]
        if dn['nguon'].startswith('canh:'):
            for x in dn['ids']:
                if x not in link:
                    hx.setdefault(x, d[0])
    for x, step in list(hx.items())[:60]:
        for j in cm['theo_tt'].get(x, ()):
            if cm['doan'][j]['nguon'] == 'ho_so' and j not in subset:
                subset[j] = [(step[0], step[1], x), (x, _step_label(cm['doan'][j]), None)]
    return subset

def _step_label(d):
    from app.core import pipeline
    if d['nguon'].startswith('canh:'):
        return pipeline.LABEL.get(d['nguon'][5:], d['nguon'][5:].lower().replace('_', ' '))
    if d['nguon'] == 'ho_so':
        return 'hồ sơ ' + d['nhom'].replace('_', ' ')
    return 'tiểu sử'

def _counterpart(d, i):
    if not d['nguon'].startswith('canh:'):
        return None
    return next((x for x in d['ids'] if x != i), None)

def path_prefix(pathway, style=None):
    from app.core import dialogue as DLG
    style = style or PATH
    if style == 'khong' or not pathway:
        return ''
    nd = DLG.D.get('node', {})
    call = (lambda i: NAME_TYPE.get(nd.get(i, {}).get('type'), 'nút')) if style == 'loai' else lambda i: DLG.orig(nd[i]['name']) if i in nd else str(i)
    ph = [call(pathway[0][0])]
    for a, label, b in pathway[:3]:
        ph.append(f'–{label}→')
        if b:
            ph.append(call(b))
    return '[Đường dẫn: ' + ' '.join(ph) + '] '
RERANK_N = int(os.environ.get('RERANK_N', '30'))
THRESHOLD_PROC_WIKI = float(os.environ.get('NGUONG_XL_WIKI', '0.15'))
STATS_PROC = {'goi': 0, 'loi': 0, 'giay': 0.0}

def rerank(q, texts, timeout=None):
    if os.environ.get('RERANK') != '1' or not texts:
        return None
    import urllib.request
    t0 = time.time()
    try:
        body = json.dumps({'query': q, 'documents': list(texts), 'max_length': 384}).encode()
        req = urllib.request.Request(os.environ.get('RERANK_URL', 'http://127.0.0.1:11436/rerank'), body, {'Content-Type': 'application/json'})
        out = json.loads(urllib.request.urlopen(req, timeout=timeout or float(os.environ.get('RERANK_TIMEOUT', '1.5'))).read())['scores']
    except Exception:
        STATS_PROC['loi'] += 1
        return None
    STATS_PROC['goi'] += 1
    STATS_PROC['giay'] += time.time() - t0
    return out if len(out) == len(texts) else None

def find(q, link=(), k=10, name_val=(), mask=False, mode='lai', max_those=None, sort_again_last=True):
    from app.retrieval import vector_client
    cm = load()
    if not cm:
        return []
    link = [i for i in dict.fromkeys(link) if i in cm['theo_tt']]
    from app.core import dialogue as DLG
    name_link = [DLG.orig(DLG.D['node'][i]['name']) for i in link if i in DLG.D.get('node', {})]
    pathway = candidate_passages(link) if link else {}
    subset = set(pathway) if link else None
    with DLG.timed('truy_bm25'):
        b = bm25(q, subset, n=len(subset) if subset else 50, drop=name_link)
    if subset:
        xb = [j for j, _ in b]
        uv = xb + sorted(subset - set(xb), key=lambda j: (cm['doan'][j]['nguon'] == 'wiki', j))
        if len(link) == 1:
            uv = [j for j in uv if link[0] in cm['doan'][j]['ids']] or uv
    else:
        uv = [j for j, _ in b]
    v = []
    t_v = time.time()
    if mode in ('lai', 'vec') and uv:
        style = PATH
        sc = vector_client.passage_scores(vector_client.mask_names(q, name_val) if mask else q, [path_prefix(pathway.get(j), style) + cm['doan'][j]['text'] for j in uv], max_=max_those)
        if sc:
            v = sorted(((j, x) for j, x in zip(uv, sc) if x is not None), key=lambda z: -z[1])[:N_BRANCH]
    g_ = DLG.HOUR.get()
    if g_ is not None:
        g_['truy_vector'] = round(g_.get('truy_vector', 0) + time.time() - t_v, 3)
    b = b[:N_BRANCH] if mode in ('lai', 'bm25') else []
    score_, ct = (defaultdict(float), defaultdict(dict))
    wb = W_BM25 if v else 1.0
    for r, (j, s_) in enumerate(b):
        score_[j] += wb / (RRF_K + r + 1)
        ct[j]['bm25'] = round(s_, 2)
    for r, (j, s_) in enumerate(v):
        score_[j] += 1.0 / (RRF_K + r + 1)
        ct[j]['cos'] = round(float(s_), 3)
    if len(link) >= 2:
        for j in list(score_):
            has = sum((1 for i in link if i in cm['doan'][j]['ids']))
            score_[j] += B_TT * has / len(link)
    arrange = sorted(score_.items(), key=lambda x: -x[1])
    if sort_again_last and len(arrange) > 1:
        opening = arrange[:RERANK_N]
        with DLG.timed('truy_rerank'):
            sc = rerank(q, [cm['doan'][j]['text'] for j, _ in opening])
        if sc:
            for (j, _), x in zip(opening, sc):
                ct[j]['xl'] = round(float(x), 3)
            arrange = sorted(opening, key=lambda z: -ct[z[0]]['xl']) + arrange[RERANK_N:]
            arrange = [z for z in arrange if not (cm['doan'][z[0]]['nguon'] == 'wiki' and ct[z[0]].get('xl', 1.0) < THRESHOLD_PROC_WIKI)]
    return [(round(s_, 4), cm['doan'][j], ct[j]) for j, s_ in arrange[:k]]
if enabled():
    threading.Thread(target=load, daemon=True).start()
