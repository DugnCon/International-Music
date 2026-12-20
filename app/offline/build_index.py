import json
import os
import re
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path
ORIG = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ORIG))
os.chdir(ORIG)
OUT = ORIG / 'app' / 'data' / 'chi_muc'
URL = os.environ.get('VEC_URL', 'http://127.0.0.1:11435/api/embed')
MODEL = os.environ.get('VEC_MODEL', 'bge-m3')
EDGE_NEW_PASSAGE = 6
MAX_CHAR = 450
RE_NAME_QUOTE = re.compile('[“\\"«]([^”\\"»]{2,80})[”\\"»]')
RE_DATE_QUOTE = re.compile('(?<!\\d)\\d{1,2}/\\d{1,2}/((?:19|20)\\d\\d)(?!\\d)|(?:năm|vào)\\s+((?:19|20)\\d\\d)(?!\\d)')

def display_quote(t, p):
    if t not in ('HOP_CA', 'SONG_CA', 'SANG_TAC'):
        return {}
    ev = ' '.join((str(p.get(k) or '') for k in ('evidence', 'trich')))
    if not ev.strip():
        return {}
    out = {}
    if not p.get('bai'):
        m = RE_NAME_QUOTE.search(ev)
        if m:
            out['bài'] = f'«{m.group(1).strip()}»'
    if not any((p.get(k) for k in ('nam_phat_hanh', 'nam_bieu_dien', 'nam_sang_tac', 'nam', 'nam_trong_cau'))):
        m = RE_DATE_QUOTE.search(ev)
        if m:
            out['năm'] = m.group(1) or m.group(2)
    return out

def cut():
    from app import server
    from app.core import dialogue as DLG
    from app.core import pipeline
    from app.nlu import info_tiers as TIERS
    D = DLG.D
    name_val = lambda i: DLG.orig(D['node'][i]['name']) if i in D['node'] else str(i)
    passage = []

    def add(text, ids, team, origin):
        text = re.sub('\\s+', ' ', text).strip()
        if len(text) > 20:
            passage.append({'text': text[:900], 'ids': list(dict.fromkeys((i for i in ids if i))), 'nhom': team, 'nguon': origin})
    rs = D['q']("MATCH (n:Entity) WHERE any(k IN keys(n) WHERE k STARTS WITH 'tt_') RETURN n.node_id AS i, properties(n) AS p")
    for r in rs:
        i, p = (r['i'], r['p'])
        if i not in D['node']:
            continue
        for g, v in TIERS.GROUP.items():
            if not v['cot']:
                continue
            ph = [f'{TIERS.LABEL_ATTR.get(c, c)}: {str(p['tt_' + c])[:250]}' for c in v['cot'] if p.get('tt_' + c)]
            if ph:
                typ = DLG.describe(i).get('mo_ta') or ''
                add(f'{name_val(i)} ({typ}) – ' + '; '.join(ph) + '.', [i], g, 'ho_so')
        kh = p.get('tt_khac')
        if kh:
            add(f'{name_val(i)} – thông tin khác: {str(kh)[:600]}', [i], 'khac', 'ho_so')
    song_of = defaultdict(set)
    for bid, cs in D.get('bai_canh', {}).items():
        for c in cs:
            song_of[c['a'], c['t'], c['b']].add(bid)
    theo = defaultdict(list)
    off = [r for r in D['q']('MATCH (a:Entity)-[e]->(b:Entity) RETURN a.node_id AS a, type(e) AS t, b.node_id AS b, properties(e) AS p, coalesce(a.pagerank,0) AS pa, coalesce(b.pagerank,0) AS pb') if r['a'] in D['node'] and r['b'] in D['node']]
    year_dg = defaultdict(set)
    for r in off:
        if r['t'] == 'DAT_GIAI_CUOC_THI':
            year_dg[frozenset((r['a'], r['b']))] |= TIERS.win_years(r['p'])
    add_quote = {'bai': 0, 'nam': 0, 'canh': 0}
    for r in off:
        pp = TIERS.drop_conflicting_years(r['p'], year_dg.get(frozenset((r['a'], r['b'])))) if r['t'] == 'THAM_GIA_CUOC_THI' else r['p']
        ct = TIERS.edge_details(r['t'], pp)
        tr = display_quote(r['t'], pp)
        if tr:
            ct = (ct + '; ' if ct else '') + 'theo câu trích: ' + ', '.join((f'{k} {v}' for k, v in tr.items()))
            add_quote['canh'] += 1
            add_quote['bai'] += 'bài' in tr
            add_quote['nam'] += 'năm' in tr
        sentence = f'{name_val(r['a'])} {pipeline.LABEL.get(r['t'], r['t'].lower().replace('_', ' '))} {name_val(r['b'])}' + (f' ({ct})' if ct else '')
        ids = [r['a'], r['b']] + sorted(song_of.get((r['a'], r['t'], r['b']), ()))
        theo[r['a'], r['t']].append((r['pb'], sentence, ids))
        theo[r['b'], r['t']].append((r['pa'], sentence, ids))
    for (x, t), L in theo.items():
        L.sort(key=lambda z: -z[0])
        nh = sorted(TIERS.group_of_type(t)) or ['khac']
        for k in range(0, len(L), EDGE_NEW_PASSAGE):
            portion = L[k:k + EDGE_NEW_PASSAGE]
            add('. '.join((c for _, c, _ in portion)) + '.', [x] + [i for _, _, ids in portion for i in ids], nh[0], 'canh:' + t)
    for x, L in D.get('DV', {}).items():
        if x not in D['node']:
            continue
        for item, d, tt, _ in L:
            sentence = [c.strip() for c in re.split('(?<=[.!?])\\s+(?=[A-ZĐÀ-Ỹ0-9«\\"“(])', d) if c.strip()]
            cur = []
            for c in sentence:
                if cur and (len(' '.join(cur + [c])) > MAX_CHAR or len(cur) >= 3):
                    add(f'{name_val(x)} ({item}): ' + ' '.join(cur), [x], 'tieu_su', 'wiki')
                    cur = []
                cur.append(c[:MAX_CHAR])
            if cur:
                add(f'{name_val(x)} ({item}): ' + ' '.join(cur), [x], 'tieu_su', 'wiki')
    print('cạnh được thêm bài / năm từ câu trích (chỉ hiển thị):', add_quote, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / 'doan.jsonl', 'w') as f:
        for d in passage:
            f.write(json.dumps(d, ensure_ascii=False) + '\n')
    from collections import Counter
    tk = Counter((d['nguon'].split(':')[0] for d in passage))
    print('số đoạn', len(passage), dict(tk), flush=True)
    return len(passage)

def embed_all(leak=64):
    import numpy as np
    passage = [json.loads(l)['text'] for l in open(OUT / 'doan.jsonl')]
    file = OUT / 'vec_tam.npy'
    done = np.load(file) if file.exists() else np.zeros((0, 1024), dtype=np.float16)
    t0 = time.time()
    n0 = len(done)
    portion = [done]
    for k in range(len(done), len(passage), leak):
        for nth in range(5):
            try:
                body = json.dumps({'model': MODEL, 'input': passage[k:k + leak]}).encode()
                req = urllib.request.Request(URL, body, {'Content-Type': 'application/json'})
                v = np.array(json.loads(urllib.request.urlopen(req, timeout=120).read())['embeddings'], dtype=np.float32)
                break
            except Exception as ex:
                print('lỗi nhúng, thử lại', nth, ex, flush=True)
                time.sleep(5 * (nth + 1))
        else:
            raise SystemExit('điểm cuối nhúng hỏng')
        v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-09
        portion.append(v.astype(np.float16))
        if k // leak % 32 == 0:
            done = np.concatenate(portion)
            portion = [done]
            np.save(file, done)
            print(f'{len(done)}/{len(passage)} – {round(time.time() - t0)} giây', flush=True)
    done = np.concatenate(portion)
    np.save(OUT / 'vec.npy', done)
    file.unlink(missing_ok=True)
    tg = round(time.time() - t0)
    (OUT / 'thong_tin.json').write_text(json.dumps({'so_doan': len(passage), 'mo_hinh': MODEL, 'chieu': int(done.shape[1]), 'giay_nhung': tg, 'nhung_moi': len(passage) - n0, 'byte_vec': (OUT / 'vec.npy').stat().st_size}, ensure_ascii=False, indent=1))
    print('xong', done.shape, tg, 'giây', flush=True)

def embed_profiles():
    import numpy as np
    from app import server
    from app.core import dialogue as DLG
    D = DLG.D
    ids = sorted({i for k, v in list(D['full'].items()) + list(D['khong'].items()) if len(v) > 1 for i in v if i in D['node']})
    text_ = []
    for i in ids:
        try:
            t = DLG.candidate_context(i)
        except Exception:
            t = DLG.orig(D['node'][i]['name'])
        if isinstance(t, (list, tuple)):
            t = ' '.join(map(str, t))
        text_.append(re.sub('[*•]+', '', str(t)).strip()[:600])
    vs = []
    for k in range(0, len(text_), 64):
        body = json.dumps({'model': MODEL, 'input': text_[k:k + 64]}).encode()
        v = np.array(json.loads(urllib.request.urlopen(urllib.request.Request(URL, body, {'Content-Type': 'application/json'}), timeout=120).read())['embeddings'], dtype=np.float32)
        vs.append((v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-09)).astype(np.float16))
    np.save(ORIG / 'app' / 'data' / 'emb_ho_so.npy', np.concatenate(vs))
    (ORIG / 'app' / 'data' / 'emb_ho_so.json').write_text(json.dumps({'ids': ids, 'van': text_, 'mo_hinh': MODEL}, ensure_ascii=False))
    print('hồ sơ', len(ids))
if __name__ == '__main__':
    if '--ho-so' in sys.argv:
        embed_profiles()
        sys.exit()
    cut()
    if '--nhung-tat-ca' in sys.argv:
        embed_all()
