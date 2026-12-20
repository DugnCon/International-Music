import json
import math
import os
import re
import sys
import time
import collections as C
import urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'src'))
os.chdir(ROOT)
from common import neo4j_driver
sys.path.insert(0, ROOT)
from app import domain as DOM
from app.analytics import claim_checker as CLAIM
LLM_URL = os.environ.get('LLM_BASE_URL', '').rstrip('/')
LLM_MODEL = os.environ.get('LLM_MODEL', 'qwen3.5:4b')
MIN = int(sys.argv[sys.argv.index('--min') + 1]) if '--min' in sys.argv else 4
KEEP_SLM = '--giu-slm' in sys.argv
JOB = {'THI_SINH': 'thí sinh', 'HLV': 'HLV', 'CA_SI': 'ca sĩ', 'NHAC_SI': 'nhạc sĩ', 'NHA_SAN_XUAT': 'nhà sản xuất', 'NGHE_SI': 'nghệ sĩ', 'RAPPER': 'rapper', 'DJ': 'DJ', 'NHAC_CONG': 'nhạc công', 'DIEN_VIEN': 'diễn viên', 'NGUOI_MAU': 'người mẫu', 'MC': 'MC', 'NHAC_TRUONG': 'nhạc trưởng'}
REL_VI = {'SANG_TAC': 'sáng tác cho', 'SONG_CA': 'song ca', 'THAY_TRO': 'thầy–trò/HLV–thí sinh', 'HOP_TAC': 'hợp tác', 'THANH_VIEN': 'thành viên nhóm', 'NGUOI_THAN': 'người thân', 'TRUC_THUOC': 'trực thuộc', 'SAN_XUAT_CHO': 'sản xuất cho', 'TRUYEN_CAM_HUNG': 'chịu ảnh hưởng / lấy cảm hứng', 'TACH_NHOM_SOLO': 'rời nhóm hát solo', 'TRANH_CHAP_HANG': 'tranh chấp với hãng đĩa', 'LAP_HANG': 'lập hãng đĩa'}
DRV = neo4j_driver()
SNA = json.load(open('app/data/sna.json'))

def q(cy, **kw):
    with DRV.session() as s:
        return [r.data() for r in s.run(cy, **kw)]

def events(c):
    cid = c['id']
    f = []
    f.append(f'Cộng đồng #{cid}: {c['so_node']} người/nhóm, {c['so_canh']} cặp người–người có liên kết, mật độ {c['mat_do']}, k-core trong cụm {c['k_core_cum']}.')
    g = q('MATCH (n:Entity {cong_dong:$c})-[:THUOC_DONG_NHAC]->(d:Entity) RETURN d.name AS d, count(*) AS k ORDER BY k DESC LIMIT 6', c=cid)
    if g:
        f.append('Dòng nhạc của thành viên: ' + ', '.join((f'{r['d']} ({r['k']} người)' for r in g)) + '.')
    st = C.Counter()
    for r in q('MATCH (n:Entity {cong_dong:$c}) RETURN n.type AS t, n.subtypes AS s', c=cid):
        if r['t'] == 'NHOM_NHAC':
            st['nhóm nhạc/ban nhạc'] += 1
        for x in r['s'] or []:
            if x in JOB:
                st[JOB[x]] += 1
    f.append('Thành phần nghề: ' + ', '.join((f'{v} {k}' for k, v in st.most_common(5))) + '.')
    top = q('MATCH (n:Entity {cong_dong:$c}) RETURN n.name AS ten, n.pagerank_hang AS h, n.subtypes AS s, n.type AS t ORDER BY n.pagerank_hang LIMIT 6', c=cid)
    job = lambda r: 'nhóm' if r['t'] == 'NHOM_NHAC' else '/'.join((JOB.get(x, x.lower()) for x in (r['s'] or [])[:2])) or 'nghệ sĩ'
    f.append('Trung tâm nhất (hạng PageRank toàn mạng): ' + ', '.join((f'{r['ten']} (#{r['h']}, {job(r)})' for r in top)) + '.')
    name_val = {r['id']: r['ten'] for r in q('MATCH (n:Entity) WHERE n.node_id IN $ids RETURN n.node_id AS id, n.name AS ten', ids=c['hat_nhan'])}
    if len(c['hat_nhan']) > 1 and c['k_core_cum'] >= 2:
        nh = len(c['hat_nhan'])
        f.append(f'Hạt nhân (k-core {c['k_core_cum']} trong cụm, {nh} người, gắn kết chặt nhất): ' + ', '.join((name_val.get(x, x) for x in c['hat_nhan'][:8])) + (', …' if nh > 8 else '') + '.')
    rel = q('MATCH (a:Entity {cong_dong:$c})-[r]->(b:Entity {cong_dong:$c}) RETURN type(r) AS t, count(*) AS k ORDER BY k DESC', c=cid)
    if rel:
        f.append('Loại quan hệ bên trong cụm: ' + ', '.join((f'{r['k']} cạnh {REL_VI.get(r['t'], r['t'])}' for r in rel[:6])) + '.')
        total = sum((r['k'] for r in rel))
        special = sorted(((r['k'] / total / GLOBAL_REL.get(r['t'], 1), r) for r in rel if r['t'] in GLOBAL_REL and r['k'] >= 3))
        nb = [f'{REL_VI.get(r['t'], r['t'])} chiếm {round(100 * r['k'] / total)}% cạnh trong cụm, gấp {x:.1f} lần tỷ lệ chung của các cụm' for x, r in reversed(special) if x >= 1.3][:2]
        g0 = c['ten'].split(' – ')[0]
        f.append(f'ĐẶC TRƯNG riêng so với các cụm khác: dòng nhạc đặc trưng nhất là {g0}' + ('; ' + '; '.join(nb) if nb else '') + '.')
    comp = q('MATCH (a:Entity {cong_dong:$c})-[r:SANG_TAC]->(b:Entity {cong_dong:$c}) RETURN a.name AS a, count(DISTINCT b) AS k, collect(DISTINCT b.name)[..3] AS v ORDER BY k DESC LIMIT 3', c=cid)
    if comp and comp[0]['k'] >= 2:
        f.append('Nhạc sĩ viết cho nhiều người trong cụm nhất: ' + '; '.join((f'{r['a']} ({r['k']} người, vd {', '.join(r['v'])})' for r in comp if r['k'] >= 2)) + '.')
    pair = q("MATCH (a:Entity {cong_dong:$c})-[r:SONG_CA|HOP_TAC|SANG_TAC]-(b:Entity {cong_dong:$c}) WHERE a.node_id < b.node_id WITH a, b, collect(DISTINCT type(r)) AS t, count(r) AS n, sum(CASE WHEN r.bai IS NULL OR r.bai = '' THEN 0 ELSE size(split(r.bai, ',')) END) AS nb WITH a, b, t, n + nb AS w WHERE w >= 3 RETURN a.name AS a, b.name AS b, t, w ORDER BY w DESC, a.name, b.name LIMIT 4", c=cid)
    if pair:
        f.append('Cặp cộng tác mạnh nhất (số lần sáng tác / song ca / hợp tác và bài chung): ' + '; '.join((f'{r['a']} – {r['b']} ({'/'.join((REL_VI.get(x, x) for x in r['t']))}, {r['w']} lần)' for r in pair)) + '.')
    repl = q('MATCH (a:Entity {cong_dong:$c})-[r:THAY_TRO]->(b:Entity) RETURN a.name AS a, count(DISTINCT b) AS k ORDER BY k DESC LIMIT 4', c=cid)
    if repl and repl[0]['k'] >= 2:
        f.append('HLV/thầy có nhiều học trò nhất: ' + ', '.join((f'{r['a']} ({r['k']} học trò)' for r in repl if r['k'] >= 2)) + '.')
    for typ, rels, label in (('CUOC_THI', 'THAM_GIA_CUOC_THI|THAY_TRO', 'Cuộc thi gắn với nhiều thành viên nhất'), ('CONG_TY', 'TRUC_THUOC|THUOC_HANG_DIA|CONG_TAC_TAI', 'Công ty / hãng / đơn vị'), ('GIAI_THUONG', 'DOAT_GIAI', 'Giải thưởng')):
        L = q(f'MATCH (a:Entity {{cong_dong:$c}})-[:{rels}]->(x:Entity {{type:$t}}) RETURN x.name AS x, count(DISTINCT a) AS k ORDER BY k DESC LIMIT 4', c=cid, t=typ)
        L = [r for r in L if r['k'] >= 2]
        if L:
            f.append(f'{label}: ' + ', '.join((f'{r['x']} ({r['k']} thành viên)' for r in L)) + '.')
    br = q("MATCH (a:Entity {cong_dong:$c})-[r]-(b:Entity) WHERE b.cong_dong IS NOT NULL AND b.cong_dong <> $c AND type(r) <> 'THUOC_CONG_DONG' RETURN b.cong_dong AS d, count(*) AS k ORDER BY k DESC LIMIT 3", c=cid)
    if br:
        tenc = TITLE
        f.append('Liên kết nhiều nhất sang cộng đồng: ' + ', '.join((f'#{r['d']} «{tenc.get(r['d'], '')}» ({r['k']} cạnh)' for r in br)) + '.')
        sentence = q("MATCH (a:Entity {cong_dong:$c})-[r]-(b:Entity) WHERE b.cong_dong IS NOT NULL AND b.cong_dong <> $c AND type(r) <> 'THUOC_CONG_DONG' RETURN a.name AS ten, count(DISTINCT b.cong_dong) AS k, max(a.betweenness) AS bt ORDER BY k DESC, bt DESC, ten LIMIT 3", c=cid)
        f.append('Người làm cầu nối sang cụm khác: ' + ', '.join((f'{r['ten']} (nối {r['k']} cụm)' for r in sentence)) + '.')
    return f

def _global_relations():
    L = q('MATCH (a:Entity)-[r]->(b:Entity) WHERE a.cong_dong IS NOT NULL AND a.cong_dong = b.cong_dong RETURN type(r) AS t, count(*) AS k')
    t = sum((r['k'] for r in L))
    return {r['t']: r['k'] / t for r in L}
GLOBAL_REL = _global_relations()
REL_WORD = {'SANG_TAC': 'sáng tác|viết (?:nhạc|bài)', 'SONG_CA': 'song ca|hát cùng', 'THAY_TRO': 'thầy|học trò|HLV|thí sinh|huấn luyện|đào tạo|dạy', 'THANH_VIEN': 'thành viên', 'HOP_TAC': 'hợp tác', 'NGUOI_THAN': 'gia đình|người thân'}

def _row_ids(facts, prefixes, extra=()):
    s2n, _ = CLAIM._name_index()
    txt = ' '.join((re.sub(', vd [^)]*\\)', ')', x) for x in facts if x.startswith(prefixes))) + ' ' + ' '.join(extra)
    return {i for n in CLAIM.names_in(txt) for i in s2n[n]}
TRIGGER = 'chủ yếu|chủ đạo|đa số|phần lớn|nhiều nhất|ưu thế|phổ biến nhất|quan trọng nhất|chính là|nổi bật nhất'
ROLE = [('cầu nối|nối sang|liên kết sang|kết nối sang', ('Người làm cầu nối',), False), ('hạt nhân', ('Hạt nhân',), True), ('trung tâm', ('Trung tâm nhất', 'Hạt nhân'), True), ('học trò|HLV|huấn luyện|dẫn dắt|\\bthầy\\b', ('HLV/thầy',), False), ('viết (?:nhạc |bài )?cho|sáng tác cho nhiều|nhạc sĩ viết', ('Nhạc sĩ viết',), False)]

def wrong_claim(text, facts, rel_counts, own, neighbor, sing_name_recognizer=()):
    bad = []
    s2n, _ = CLAIM._name_index()
    t = CLAIM.nfc(text)
    ft = CLAIM.nfc(' '.join(facts))
    m_ = CLAIM._mask(t, ft)
    for tt in TITLE.values():
        m_ = m_.replace(tt, ' ' * len(tt))
    if re.search('\\d', m_):
        bad.append('có chữ số: ' + ', '.join(re.findall('\\S*\\d\\S*', m_)[:4]))
    bad += ['tên không có trong dữ kiện: ' + x for x in CLAIM.wrong_names(t, facts)]
    tr = t
    for tt in sorted(TITLE.values(), key=len, reverse=True):
        tr = tr.replace(tt, ' ')
    tr = re.sub('[«\'\\"“][^»\'\\"”]{2,80}[»\'\\"”]', ' ', tr)
    tr = re.sub('[Tt]rung tâm\\s+(?=[' + CLAIM.UPPER + '])\\S+(?:\\s+(?=[' + CLAIM.UPPER + '])\\S+)*', ' ', tr)
    mx = max(rel_counts.values() or [0])
    dom = {r for r, k in rel_counts.items() if r in REL_WORD and k >= 0.6 * mx}
    for sent in re.split('(?<=[.;!?])\\s+', tr):
        for m in re.finditer('(?:' + TRIGGER + ')|gắn kết|liên kết chặt|kết nối chặt', sent):
            if not re.search('quan hệ|gắn kết|liên kết|kết nối|\\bqua\\b|\\bbởi\\b|\\bbằng\\b', sent):
                continue
            phrase = re.split(',|\\bvới\\b|\\bxung quanh\\b|\\btrong đó\\b|\\bquanh\\b', sent[m.end():])[0]
            for rel, pat in REL_WORD.items():
                if re.search(pat, phrase, re.I) and rel not in dom:
                    bad.append(f'nêu {rel} là quan hệ chính nhưng không phải quan hệ chủ đạo')
    hn_ids = _row_ids(facts, ('Hạt nhân',), sing_name_recognizer)
    for sent in re.split('(?<=[.;!?])\\s+', tr):
        segs = re.split(',|;|\\btrong khi\\b|\\bcòn\\b|\\bbên cạnh đó\\b|\\bđồng thời\\b', sent)
        prev, carry = ([], [])
        for seg in segs:
            names = carry + CLAIM.names_in(seg)
            rest = seg
            for n in CLAIM.names_in(seg):
                rest = rest.replace(n, ' ')
            if CLAIM.names_in(seg) and (not re.sub('\\bvà\\b|\\bcùng\\b|\\bcác\\b|\\bnhư\\b|[\\s()]', '', rest)):
                carry = names
                continue
            carry = []
            if not names and re.search('\\b(?:những người|người này|họ|các nghệ sĩ này|những nghệ sĩ này|cả hai|cả ba)\\b', seg, re.I):
                names = prev
            for pat, pre, use_hn in ROLE:
                mm = re.search(pat, seg, re.I)
                if names and mm:
                    ok = _row_ids(facts, pre) | (hn_ids if use_hn else set())
                    for n in names:
                        if not s2n[n] & ok:
                            bad.append(f"gán vai trò '{mm.group(0)}' cho {n} không có căn cứ")
            if len(names) >= 2 and re.search('hợp tác|song ca|hát cùng|cộng tác', seg, re.I):
                ids = [sorted(s2n[n]) for n in names]
                for i in range(len(names)):
                    for j in range(i + 1, len(names)):
                        has = q('MATCH (a:Entity)-[:SONG_CA|HOP_TAC]-(b:Entity) WHERE a.node_id IN $x AND b.node_id IN $y RETURN count(*) AS c', x=ids[i], y=ids[j])[0]['c']
                        if not has:
                            bad.append(f'nói {names[i]} và {names[j]} hợp tác/song ca nhưng đồ thị không có cạnh đó')
            prev = names or prev
    if re.search('cuộc thi|truyền hình|chương trình', t, re.I) and (not any((x.startswith('Cuộc thi') for x in facts))):
        bad.append('nhắc cuộc thi nhưng dữ kiện không có cuộc thi')
    for t2 in TITLE.values():
        if t2 == own or t2 in neighbor:
            continue
        for part in re.split(' – | · ', re.sub('\\s*\\(.*?\\)', '', t2)):
            pb = CLAIM.strip_accents(part).strip()
            if re.search('thay|tro|hlv|thi sinh|thanh vien|sang tac|song ca|hop tac|gia dinh|cum nho', pb) or len(pb) < 4:
                continue
            if pb in CLAIM.strip_accents(own) or any((pb in CLAIM.strip_accents(h) for h in neighbor)):
                continue
            if re.search('(?:cong dong|cum|mang luoi|gioi|dong nhac|nhom|voi|sang|toi)\\s+(?:\\w+\\s+){0,2}' + re.escape(pb), CLAIM.strip_accents(t)):
                bad.append(f"nhắc cụm '{part}' không phải láng giềng")
    for qd in re.findall('[«\'\\"“]([^»\'\\"”]{4,80})[»\'\\"”]', t):
        k = CLAIM.strip_accents(qd.split(' – ')[0].split(' · ')[0]).strip()
        if k and k in CLAIM.strip_accents(own) and (not any((k in CLAIM.strip_accents(h) for h in neighbor))):
            bad.append(f'tự nhắc mình là cụm láng giềng: {qd}')
    return sorted(set(bad))
SCORE = ('ĐẶC TRƯNG', 'Trung tâm nhất', 'HLV/thầy', 'Nhạc sĩ viết', 'Cuộc thi', 'Liên kết nhiều nhất', 'Hạt nhân')

def key_points(f):
    out = [x for p in SCORE for x in f if x.startswith(p)][:5]
    return [re.sub('^ĐẶC TRƯNG riêng so với toàn mạng: ', 'Đặc trưng so với toàn mạng: ', x) for x in out]
SYS = 'Bạn là nhà phân tích mạng xã hội âm nhạc Việt Nam. Đọc các sự kiện đánh số (đếm từ đồ thị tri thức Wikipedia) về MỘT cộng đồng và viết đoạn tóm tắt ĐỊNH TÍNH 2–3 câu. Trả về JSON {"tom_tat": "..."}.\nQuy tắc bắt buộc:\n- KHÔNG viết bất kỳ chữ số nào (số liệu đã có ở phần khác của báo cáo).\n- Chỉ nhắc tên người có trong sự kiện; gọi bằng tên, không dùng đại từ.\n- Quan hệ chủ đạo = loại xếp ĐẦU trong dòng \'Loại quan hệ bên trong cụm\' (đã xếp giảm dần); câu \'gắn kết qua/chủ yếu qua ...\' phải nêu loại này trước tiên.\n- Khi nhắc cụm khác, chỉ dùng tên trong dòng \'Liên kết nhiều nhất sang cộng đồng\'.\n- Chỉ gọi ai là \'cầu nối\' nếu có trong dòng \'Người làm cầu nối\'; \'hạt nhân\' nếu có trong dòng \'Hạt nhân\'; \'trung tâm\' nếu có trong dòng \'Trung tâm nhất\'; \'HLV/thầy/học trò\' nếu có trong dòng \'HLV/thầy\'; \'viết cho nhiều người\' nếu có trong dòng \'Nhạc sĩ viết\'. Mỗi vế câu chỉ gán một vai trò; không dùng \'những người/họ\' để gán vai trò cho nhóm tên đã liệt kê trước đó.\n- Chỉ nhắc \'cuộc thi\' khi có dòng \'Cuộc thi …\' trong sự kiện; không có thì thầy–trò là quan hệ dạy học thông thường.\n- Nêu: cụm là ai (dòng nhạc, nghề), gắn kết bằng quan hệ gì, ai là trung tâm / hạt nhân, nối sang cụm nào.'
SYS = DOM.ap(SYS)  # lĩnh vực theo APP_DOMAIN (app/domain.py)

def call_llm(msgs, max_tokens=900):
    body = {'model': LLM_MODEL, 'messages': msgs, 'temperature': 0.2, 'max_tokens': max_tokens, 'reasoning_effort': 'none', 'response_format': {'type': 'json_object'}}
    for times in range(3):
        try:
            req = urllib.request.Request(LLM_URL + '/chat/completions', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=180) as r:
                out = json.load(r)['choices'][0]['message']['content']
            out = re.sub('(?s)<think>.*?</think>', '', out)
            return json.loads(re.search('\\{.*\\}', out, re.S).group(0))
        except Exception as ex:
            print('  lỗi LLM lần', times + 1, ex, flush=True)
            time.sleep(3)
    return None
REL_NAME = {'THAY_TRO': 'thầy – trò', 'SANG_TAC': 'mạng sáng tác', 'SONG_CA': 'song ca', 'THANH_VIEN': 'ban nhạc & thành viên', 'HOP_TAC': 'hợp tác', 'NGUOI_THAN': 'gia đình'}

def title_of(c):
    cid = c['id']
    g0 = c['ten'].split(' – ')[0]
    ng = q('MATCH (n:Entity {cong_dong:$c})-[:THUOC_DONG_NHAC]->(d:Entity {name:$g}) RETURN count(DISTINCT n) AS k', c=cid, g=g0)
    if g0 == 'khác' or not ng or ng[0]['k'] < 0.1 * c['so_node']:
        g0 = None
    rel = [r for r in q('MATCH (a:Entity {cong_dong:$c})-[r]->(b:Entity {cong_dong:$c}) RETURN type(r) AS t, count(*) AS k', c=cid) if r['t'] in REL_NAME]
    total = sum((r['k'] for r in rel)) or 1
    top = max(rel, key=lambda r: (r['k'], r['t'])) if rel else None
    special = [r for r in rel if r['k'] >= 2 and r['k'] / total >= 0.12 and (r['k'] / total / GLOBAL_REL.get(r['t'], 1) >= 1.3) and (r is not top)]
    special = max(special, key=lambda r: r['k'] / total / GLOBAL_REL.get(r['t'], 1)) if special else None
    qh = ', '.join((REL_NAME[r['t']] for r in (top, special) if r))
    ctx = None
    if any((r and r['t'] == 'THAY_TRO' for r in (top, special))):
        L = q("MATCH (a:Entity {cong_dong:$c})-[:THAM_GIA_CUOC_THI|THAY_TRO]->(x:Entity {type:'CUOC_THI'}) RETURN x.name AS x, count(DISTINCT a) AS k ORDER BY k DESC, x LIMIT 1", c=cid)
        if L and L[0]['k'] >= 3:
            ctx = re.sub('\\s*\\(.*?\\)', '', L[0]['x'])
            qh = qh.replace('thầy – trò', 'HLV & thí sinh')
    parts = ([ctx] if ctx and top['t'] == 'THAY_TRO' else []) + ([g0] if g0 else []) + ([ctx] if ctx and top['t'] != 'THAY_TRO' else [])
    t = ' · '.join(parts) or 'Cụm nhỏ'
    t += f' – {qh}' if qh else ''
    if c['so_node'] < 30:
        t += ' (' + re.sub('\\s*\\(.*?\\)', '', q('MATCH (n:Entity {cong_dong:$c}) RETURN n.name AS t ORDER BY n.pagerank_hang LIMIT 1', c=cid)[0]['t']) + ')'
    return t

def cross_cluster(n_big=7):
    ids = [c['id'] for c in SNA['cong_dong'][:n_big]]
    rows = q("MATCH (a:Entity)-[r]-(b:Entity) WHERE a.cong_dong IN $ids AND b.cong_dong IN $ids AND a.cong_dong < b.cong_dong AND type(r) <> 'THUOC_CONG_DONG' WITH a.cong_dong AS x, b.cong_dong AS y, a, b, r WITH x, y, count(r) AS k, collect(a.name) + collect(b.name) AS ns RETURN x, y, k, ns ORDER BY k DESC", ids=ids)
    f = []
    for r in rows:
        top = C.Counter(r['ns']).most_common(4)
        f.append(f'Cụm #{r['x']} «{TITLE[r['x']]}» ↔ cụm #{r['y']} «{TITLE[r['y']]}»: {r['k']} cạnh nối; người nối nhiều nhất: ' + ', '.join((f'{n} ({k} cạnh)' for n, k in top)) + '.')
    return f

def template(c, f):
    cid = c['id']
    rel = q('MATCH (a:Entity {cong_dong:$c})-[r]->(b:Entity {cong_dong:$c}) RETURN type(r) AS t, count(*) AS k ORDER BY k DESC LIMIT 1', c=cid)
    top = [r['t'] for r in q('MATCH (n:Entity {cong_dong:$c}) RETURN n.name AS t ORDER BY n.pagerank DESC LIMIT 3', c=cid)]
    nb = q("MATCH (a:Entity {cong_dong:$c})-[r]-(b:Entity) WHERE b.cong_dong IS NOT NULL AND b.cong_dong <> $c AND type(r) <> 'THUOC_CONG_DONG' RETURN b.cong_dong AS d, count(*) AS k ORDER BY k DESC LIMIT 1", c=cid)
    txt = f'Cụm gồm {c['so_node']} người/nhóm' + (f', quan hệ nhiều nhất bên trong cụm là {REL_VI.get(rel[0]['t'], rel[0]['t'])}' if rel else '') + '.'
    txt += f' Trung tâm nhất (PageRank): {', '.join(top)}.' if top else ''
    txt += f' Liên kết nhiều nhất sang cộng đồng #{nb[0]['d']} «{TITLE.get(nb[0]['d'], '')}».' if nb else ''
    return {'tom_tat': txt, 'diem_chinh': key_points(f), 'via': 'mau'}
TITLE = {}

def main():
    TITLE.update({c['id']: title_of(c) for c in SNA['cong_dong']})
    old = {}
    if KEEP_SLM and os.path.exists('app/data/bao_cao_cong_dong.json'):
        old = {b['id']: b for b in json.load(open('app/data/bao_cao_cong_dong.json'))['bao_cao'] if b.get('via') == 'llm'}
    out = []
    global TPR_MAX
    TPR_MAX = max((sum((v['pagerank'] for v in SNA['node'].values() if v['cong_dong'] == c['id'])) for c in SNA['cong_dong']))
    for c in SNA['cong_dong']:
        f = events(c)
        rc = {r['t']: r['k'] for r in q('MATCH (a:Entity {cong_dong:$c})-[r]->(b:Entity {cong_dong:$c}) RETURN type(r) AS t, count(*) AS k', c=c['id'])}
        hx = [TITLE[r['d']] for r in q("MATCH (a:Entity {cong_dong:$c})-[r]-(b:Entity) WHERE b.cong_dong IS NOT NULL AND b.cong_dong <> $c AND type(r) <> 'THUOC_CONG_DONG' RETURN b.cong_dong AS d, count(*) AS k ORDER BY k DESC LIMIT 3", c=c['id'])]
        hn = [r['t'] for r in q('MATCH (n:Entity) WHERE n.node_id IN $ids RETURN n.name AS t', ids=c['hat_nhan'])] if c['k_core_cum'] >= 2 else []
        bc = None
        if KEEP_SLM and c['id'] in old:
            wrong = wrong_claim(old[c['id']]['tom_tat'], f, rc, TITLE[c['id']], hx, hn)
            if wrong:
                print(f'#{c['id']} tóm tắt SLM cũ không qua kiểm mới {wrong} -> bản mẫu', flush=True)
            else:
                bc = {'tom_tat': old[c['id']]['tom_tat'], 'via': 'llm', 'lan_viet': old[c['id']].get('lan_viet')}
        elif LLM_URL and c['so_node'] >= MIN:
            t0 = time.time()
            msgs = [{'role': 'system', 'content': SYS}, {'role': 'user', 'content': '\n'.join((f'[{i + 1}] {x}' for i, x in enumerate(f)))}]
            wrong = ['chưa viết']
            for times in range(4):
                raw = call_llm(msgs, 400)
                if not (raw and str(raw.get('tom_tat') or '').strip()):
                    continue
                txt = re.sub('\\s*\\[[\\d,\\s\\]\\[]+\\]', '', str(raw['tom_tat']).strip())
                wrong = wrong_claim(txt, f, rc, TITLE[c['id']], hx, hn)
                bc = {'tom_tat': txt, 'via': 'llm', 'lan_viet': times + 1}
                if not wrong:
                    break
                msgs = msgs[:2] + [{'role': 'assistant', 'content': json.dumps(raw, ensure_ascii=False)}, {'role': 'user', 'content': 'Đoạn trên vi phạm: ' + '; '.join(wrong) + '. Viết lại JSON đúng quy tắc.'}]
            if bc and wrong:
                print(f'   #{c['id']} vẫn vi phạm {wrong} -> bản mẫu', flush=True)
                bc = None
            if bc:
                print(f'#{c['id']} ({c['so_node']}) {time.time() - t0:.1f}s lần {bc['lan_viet']}{(' lọc ' + str(bc.get('da_loc')) if bc.get('da_loc') else '')}', flush=True)
            else:
                print(f'#{c['id']} SLM không đạt kiểm chứng -> bản mẫu', flush=True)
        if bc:
            bc['diem_chinh'] = key_points(f)
        bc = bc or template(c, f)
        bc['tieu_de'] = TITLE[c['id']]
        tpr = sum((v['pagerank'] for v in SNA['node'].values() if v['cong_dong'] == c['id']))
        bc['tong_pagerank'] = round(tpr, 2)
        bc['do_quan_trong'] = max(1, min(10, round(1 + 9 * math.log1p(tpr) / math.log1p(TPR_MAX))))
        out.append({'id': c['id'], 'ten': c['ten'], 'so_node': c['so_node'], **bc, 'su_kien': f, 'hat_nhan_ten': hn})
    lc = cross_cluster()
    print('\n'.join(lc[:6]))
    json.dump({'phien_ban': SNA['phien_ban'], 'mo_hinh': LLM_MODEL if LLM_URL else None, 'bao_cao': out, 'lien_cum': lc}, open('app/data/bao_cao_cong_dong.json', 'w'), ensure_ascii=False, indent=1)
    with DRV.session() as s:
        s.run('UNWIND $b AS b MATCH (c:CongDong {id: b.id}) SET c.tieu_de = b.tieu_de, c.tom_tat = b.tom_tat, c.diem_chinh = b.diem_chinh, c.do_quan_trong = b.do_quan_trong, c.su_kien = b.su_kien, c.bao_cao_boi = b.via', b=out).consume()
    print('ghi', len(out), 'báo cáo;', sum((1 for b in out if b['via'] == 'llm')), 'do SLM viết')
if __name__ == '__main__':
    main()
