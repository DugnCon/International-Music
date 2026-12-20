"""Sinh bộ hồi quy intl (W12) từ đồ thị quốc tế đang nạp (Neo4j 7690) → tests/intl/cases.json.

Mỗi ca: {id, lop, hoi: [lượt 1, lượt 2, …], kiem: {...}} – điều kiện kiểm áp cho câu trả lời của LƯỢT CUỐI:
  co_mot  : ít nhất một chuỗi xuất hiện trong câu trả lời (so không phân biệt hoa thường)
  co_het  : mọi chuỗi đều xuất hiện
  khong   : không chuỗi nào được xuất hiện (vd. tên chỉ có ở CHIỀU NGƯỢC của quan hệ – kiểm nhầm hướng)
  cong_cu : công cụ (cong_cu) phải thuộc danh sách
  mo_dau  : biểu thức chính quy câu trả lời phải khớp ở đầu (câu có / không)

Phần sinh tự động: 11 loại quan hệ × 2 chiều (chọn nghệ sĩ PageRank cao, đáp án = hàng xóm PageRank cao nhất, chiều ngược để kiểm nhầm hướng),
có / không, đếm, năm, thuộc tính, biến thể không dấu, tên có ký tự đặc biệt. Phần viết tay (mạng, đại từ nhiều lượt, ngoài phạm vi,
quan hệ đồ thị không có, bài hát một từ) nằm trong HAND bên dưới, đáp án đối chiếu với đồ thị khi sinh.

Chạy:  NEO4J_URI=bolt://127.0.0.1:7690 APP_DOMAIN=intl python3 tests/intl/make_cases.py
"""
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT))
os.environ.setdefault('APP_DOMAIN', 'intl')
if '7690' not in os.environ.get('NEO4J_URI', ''):
    sys.exit('NEO4J_URI phải trỏ tới đồ thị quốc tế bolt://127.0.0.1:7690')
from common import neo4j_driver  # noqa: E402
from app import domain as DOM  # noqa: E402

orig = lambda t: re.sub(r'\s*\(.*?\)\s*$', '', t or '').strip()
P = "['NGUOI','NHOM_NHAC']"


def strip_accents(s):
    s = s.replace('đ', 'd').replace('Đ', 'D')
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')


def show(r):
    if r.get('type') == 'DONG_NHAC':
        return DOM.nhan_the_loai(r['name'], r.get('vi'))
    return orig(r['name'])


class G:
    def __init__(self):
        self.d = neo4j_driver()

    def q(self, cy, **kw):
        with self.d.session() as s:
            return [r.data() for r in s.run(cy, **kw)]

    def sources(self, rel, st, dt, n, out=True, clean=True):
        """Nút đầu (out=True: đầu nguồn) của quan hệ, PageRank cao, tên không có ngoặc."""
        a, b = ('a', 'b') if out else ('b', 'a')
        rows = self.q(f"MATCH (a:Entity)-[:{rel}]->(b:Entity) WHERE a.type IN {st} AND b.type IN {dt} "
                      f"WITH {a} AS x, count(*) AS c WHERE c >= 1 RETURN x.node_id AS id, x.name AS name, x.type AS type, x.name_vi AS vi, "
                      f"coalesce(x.pagerank, 0) AS pr ORDER BY pr DESC LIMIT 60")
        rows = [r for r in rows if not clean or ('(' not in r['name'] and len(r['name']) <= 30)]
        return rows[::3][:n] if len(rows) >= 3 * n else rows[:n]   # rải theo hạng PageRank: đa dạng nghệ sĩ, không chỉ nhóm đầu bảng

    def nb(self, x, rel, out=True, k=6):
        pat = f'(a:Entity {{node_id:$x}})-[:{rel}]->(b:Entity)' if out else f'(b:Entity)-[:{rel}]->(a:Entity {{node_id:$x}})'
        return self.q(f"MATCH {pat} RETURN DISTINCT b.node_id AS id, b.name AS name, b.type AS type, b.name_vi AS vi, coalesce(b.pagerank, 0) AS pr "
                      f"ORDER BY pr DESC LIMIT {k}", x=x)


# (mã quan hệ, loại nguồn, loại đích, mẫu chiều xuôi (hỏi đích từ nguồn), mẫu chiều ngược (hỏi nguồn từ đích), số ca xuôi, số ca ngược)
REL = [
    ('TRUC_THUOC', P, "['CONG_TY']", ['{X} ký hợp đồng với hãng đĩa nào?', '{X} thuộc hãng thu âm nào?', 'Hãng đĩa của {X} là gì?'],
     ['Hãng {X} có những nghệ sĩ nào?', 'Những ai từng ký với hãng {X}?'], 4, 3),
    ('THUOC_DONG_NHAC', P, "['DONG_NHAC']", ['{X} chơi thể loại nhạc gì?', '{X} thuộc dòng nhạc nào?', 'Thể loại âm nhạc của {X}?'],
     ['Những nghệ sĩ nào chơi {X}?', 'Kể vài nghệ sĩ thuộc dòng {X}'], 4, 3),
    ('TRUYEN_CAM_HUNG', P, P, ['{X} chịu ảnh hưởng từ những ai?', 'Ai đã truyền cảm hứng cho {X}?', 'Thần tượng âm nhạc của {X} là ai?'],
     ['{X} đã ảnh hưởng tới những nghệ sĩ nào?', 'Ai chịu ảnh hưởng của {X}?', '{X} truyền cảm hứng cho ai?'], 5, 4),
    ('SAN_XUAT_CHO', P, P, ['{X} đã sản xuất cho những ai?', '{X} làm producer cho nghệ sĩ nào?'],
     ['Ai sản xuất nhạc cho {X}?', 'Nhà sản xuất của {X} là ai?'], 4, 4),
    ('SANG_TAC', P, P, ['{X} viết bài cho những ai?', '{X} từng sáng tác cho ca sĩ nào?'],
     ['Ai viết bài cho {X}?', 'Những nhạc sĩ nào sáng tác cho {X}?'], 4, 4),
    ('THANH_VIEN', "['NGUOI']", "['NHOM_NHAC']", ['{X} là thành viên của nhóm nào?', '{X} từng ở ban nhạc nào?'],
     ['Nhóm {X} gồm những thành viên nào?', 'Thành viên của {X} là ai?'], 4, 4),
    ('LAP_HANG', P, "['CONG_TY']", ['{X} đã thành lập hãng đĩa nào?', '{X} có lập hãng thu âm riêng không, tên gì?'],
     ['Ai là người sáng lập hãng {X}?', 'Hãng {X} do ai thành lập?'], 3, 3),
    ('TACH_NHOM_SOLO', "['NGUOI']", "['NHOM_NHAC']", ['{X} rời nhóm nào để hát solo?', '{X} tách khỏi ban nhạc nào để đi solo?'],
     ['Ai đã rời nhóm {X} để hoạt động solo?', 'Thành viên nào của {X} tách ra hát solo?'], 3, 3),
    ('NGUOI_THAN', "['NGUOI']", "['NGUOI']", ['Người thân của {X} là ai?', '{X} có họ hàng với nghệ sĩ nào?'],
     ['Ai trong giới âm nhạc là người nhà của {X}?'], 3, 2),
    ('TRANH_CHAP_HANG', P, "['CONG_TY']", ['{X} từng tranh chấp với hãng đĩa nào?', '{X} kiện hãng thu âm nào?'],
     ['Hãng {X} từng tranh chấp với nghệ sĩ nào?', 'Nghệ sĩ nào từng kiện hãng {X}?'], 3, 3),
    ('HOP_TAC', P, P, ['{X} từng hợp tác với ai?', '{X} cộng tác với những nghệ sĩ nào?'],
     ['Ai đã hợp tác với {X}?'], 3, 2),
]
SYMMETRIC = {'NGUOI_THAN', 'HOP_TAC'}

YEAR_ATTR = [('{X} sinh năm nào?', 'ngay_sinh'), ('{X} sinh ngày bao nhiêu?', 'ngay_sinh'), ('{X} mất năm nào?', 'ngay_mat')]
ATTR = [('{X} quốc tịch nước nào?', 'quoc_tich'), ('{X} chơi nhạc cụ gì?', 'nhac_cu'), ('{X} làm nghề gì?', 'nghe_nghiep'),
        ('{X} hoạt động từ năm nào?', 'nam_hoat_dong'), ('Vợ hoặc chồng của {X} là ai?', 'vo_chong'), ('{X} có mấy người con, là ai?', 'con'),
        ('Bố mẹ của {X} là ai?', 'cha_me'), ('{X} đến từ đâu?', 'que_quan')]

SPECIAL = ['Beyoncé', 'Jay-Z', 'AC/DC', 'P!nk', "Guns N' Roses", "Sinéad O'Connor", 'Björk', 'Motörhead', 'will.i.am', 'Simon & Garfunkel',
           'Crosby, Stills, Nash & Young', 'Ke$ha', 'Panic! at the Disco', 'Mötley Crüe', 'Earth, Wind & Fire', 'Florence + the Machine']


def main():
    g = G()
    tt = json.load(open(ROOT / 'app' / 'data' / 'thuoc_tinh.json', encoding='utf-8'))
    cases = []

    def add(lop, hoi, **kiem):
        cases.append({'id': f'{lop}_{sum(1 for c in cases if c["lop"] == lop) + 1:02d}', 'lop': lop, 'hoi': hoi if isinstance(hoi, list) else [hoi],
                      'kiem': {k: v for k, v in kiem.items() if v}})

    used_people = []
    for rel, st, dt, fwd, rev, nf, nr in REL:
        for k, x in enumerate(g.sources(rel, st, dt, nf, out=True)):
            ans = [show(r) for r in g.nb(x['id'], rel, out=True)]
            allf = {show(r) for r in g.nb(x['id'], rel, out=True, k=500)}   # tên chỉ có ở chiều ngược (không phải đáp án ở bất kỳ hạng nào)
            wrong = [] if rel in SYMMETRIC else [show(r) for r in g.nb(x['id'], rel, out=False, k=40) if show(r) not in allf][:3]
            add(f'qh_{rel.lower()}_xuoi', fwd[k % len(fwd)].format(X=show(x)), co_mot=ans, khong=wrong)
            used_people.append(x)
        for k, x in enumerate(g.sources(rel, st, dt, nr, out=False)):
            ans = [show(r) for r in g.nb(x['id'], rel, out=False)]
            allr = {show(r) for r in g.nb(x['id'], rel, out=False, k=500)}
            wrong = [] if rel in SYMMETRIC else [show(r) for r in g.nb(x['id'], rel, out=True, k=40) if show(r) not in allr][:3]
            add(f'qh_{rel.lower()}_nguoc', rev[k % len(rev)].format(X=show(x)), co_mot=ans, khong=wrong)

    # có / không: cặp có cạnh (Có) và cặp chỉ có cạnh CHIỀU NGƯỢC hoặc không có cạnh (Không)
    yn = [('TRUYEN_CAM_HUNG', '{A} có chịu ảnh hưởng từ {B} không?'), ('SANG_TAC', '{A} có viết bài cho {B} không?'),
          ('SAN_XUAT_CHO', '{A} có sản xuất cho {B} không?'), ('THANH_VIEN', '{A} có phải thành viên của {B} không?'),
          ('TRUC_THUOC', '{A} có ký với hãng {B} không?')]
    for rel, t in yn:
        rows = g.q(f"MATCH (a:Entity)-[:{rel}]->(b:Entity) WHERE NOT a.name CONTAINS '(' AND NOT b.name CONTAINS '(' AND NOT (b)-[:{rel}]->(a) "
                   f"RETURN a.name AS an, b.name AS bn, coalesce(a.pagerank,0) + coalesce(b.pagerank,0) AS s ORDER BY s DESC SKIP 3 LIMIT 3")
        for r in rows:
            add('co_khong_dung', t.format(A=r['an'], B=r['bn']), mo_dau=r'^\W*(?:Có|Đúng|Phải)')
        if rel == 'THANH_VIEN':   # cặp sai: người với một nhóm nổi tiếng khác mà họ không ở
            for r in rows[:2]:
                o = g.q("MATCH (b:Entity {type:'NHOM_NHAC'}) WHERE NOT b.name CONTAINS '(' AND b.name <> $b AND NOT (:Entity {name:$a})-[:THANH_VIEN|TACH_NHOM_SOLO]->(b) "
                        "RETURN b.name AS bn ORDER BY coalesce(b.pagerank,0) DESC LIMIT 1", a=r['an'], b=r['bn'])
                add('co_khong_sai', t.format(A=r['an'], B=o[0]['bn']), mo_dau=r'^\W*(?:Không|Chưa|Mình chưa|Theo)', khong=['Có,', 'Đúng'])
        elif rel != 'TRUC_THUOC':
            for r in rows[:2]:
                add('co_khong_sai', t.format(A=r['bn'], B=r['an']), mo_dau=r'^\W*(?:Không|Chưa|Mình chưa|Theo)', khong=['Có,', 'Đúng'])
    # đếm / liệt kê
    for x in g.sources('TRUYEN_CAM_HUNG', P, P, 3, out=True):
        n = g.q("MATCH (a:Entity {node_id:$x})-[:TRUYEN_CAM_HUNG]->(b) RETURN count(DISTINCT b) AS c", x=x['id'])[0]['c']
        add('dem', f'{show(x)} chịu ảnh hưởng từ bao nhiêu nghệ sĩ?', co_mot=[str(n)])
    for x in g.sources('THANH_VIEN', "['NGUOI']", "['NHOM_NHAC']", 3, out=False):
        n = g.q("MATCH (a)-[:THANH_VIEN]->(b:Entity {node_id:$x}) RETURN count(DISTINCT a) AS c", x=x['id'])[0]['c']
        add('dem', f'Nhóm {show(x)} có bao nhiêu thành viên?', co_mot=[str(n)])
    for x in g.sources('SAN_XUAT_CHO', P, P, 2, out=True):
        n = g.q("MATCH (a:Entity {node_id:$x})-[:SAN_XUAT_CHO]->(b) RETURN count(DISTINCT b) AS c", x=x['id'])[0]['c']
        add('dem', f'{show(x)} đã sản xuất cho mấy nghệ sĩ?', co_mot=[str(n)])
    for x in g.sources('TRUC_THUOC', P, "['CONG_TY']", 2, out=False):
        add('liet_ke', f'Liệt kê các nghệ sĩ của hãng {show(x)}', co_mot=[show(r) for r in g.nb(x['id'], 'TRUC_THUOC', out=False)])
    # năm / thuộc tính
    people = [r for r in g.q("MATCH (n:Entity {type:'NGUOI'}) WHERE NOT n.name CONTAINS '(' RETURN n.node_id AS id, n.name AS name, n.type AS type "
                             "ORDER BY coalesce(n.pagerank,0) DESC LIMIT 120")]
    k_year = k_attr = 0
    for p in people:
        t = tt.get(p['id']) or {}
        for tmpl, f in YEAR_ATTR:
            if k_year < 10 and t.get(f) and re.search(r'(1[89]|20)\d\d', t[f]) and not any(c['hoi'][0] == tmpl.format(X=p['name']) for c in cases):
                y = re.findall(r'(?:1[89]|20)\d\d', t[f])[0]
                add('nam', tmpl.format(X=p['name']), co_mot=[y])
                k_year += 1
                break
    for i, (tmpl, f) in enumerate(ATTR):
        got = 0
        for p in people[i * 7:]:
            t = tt.get(p['id']) or {}
            if t.get(f) and got < 2:
                vals = [v.strip() for v in re.split(r',\s*', t[f]) if v.strip()][:4]
                if f == 'nam_hoat_dong':
                    vals = re.findall(r'(?:1[89]|20)\d\d', t[f])[:1]
                add('thuoc_tinh', tmpl.format(X=p['name']), co_mot=vals)
                got += 1
    # biến thể không dấu (cùng đáp án với ca có dấu đã sinh)
    picks = [c for c in cases if c['lop'].startswith('qh_') and c['lop'].endswith('_xuoi')][::4][:10] + [c for c in cases if c['lop'] == 'thuoc_tinh'][:5]
    for c in picks:
        add('khong_dau', strip_accents(c['hoi'][0]).lower(), **c['kiem'])
    # tên có ký tự đặc biệt
    for nm in SPECIAL:
        r = g.q("MATCH (n:Entity) WHERE n.name = $n OR n.name STARTS WITH $n + ' (' RETURN n.node_id AS id, n.name AS name, n.type AS type LIMIT 1", n=nm)
        if not r:
            continue
        x = r[0]
        for rel, out, tmpl in (('TRUYEN_CAM_HUNG', True, '{X} chịu ảnh hưởng từ ai?'), ('THUOC_DONG_NHAC', True, '{X} chơi thể loại gì?'),
                               ('TRUC_THUOC', True, '{X} ký với hãng đĩa nào?'), ('THANH_VIEN', False, 'Thành viên của {X} là ai?')):
            ans = [show(y) for y in g.nb(x['id'], rel, out=out)]
            if ans:
                add('ten_dac_biet', tmpl.format(X=nm), co_mot=ans)
                break
    cases += hand(g)
    out = ROOT / 'tests' / 'intl' / 'cases.json'
    out.write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding='utf-8')
    import collections
    print(len(cases), 'ca →', out)
    print(dict(collections.Counter(c['lop'].split('_xuoi')[0].split('_nguoc')[0] if c['lop'].startswith('qh_') else c['lop'] for c in cases)))


def hand(g):
    """Ca viết tay: phân tích mạng, đại từ nhiều lượt, ngoài phạm vi, quan hệ đồ thị không có, bài hát / tác phẩm."""
    sna = json.load(open(ROOT / 'app' / 'data' / 'sna.json', encoding='utf-8'))
    nodes = sna['node']
    name = {r['id']: orig(r['name']) for r in g.q("MATCH (n:Entity) RETURN n.node_id AS id, n.name AS name")}
    top = lambda f, k=5: [name[i] for i in sorted(nodes, key=lambda i: -(nodes[i].get(f) or 0))[:k]]
    by = {v: k for k, v in name.items()}
    out = []

    def add(lop, hoi, **kiem):
        out.append({'id': f'{lop}_{sum(1 for c in out if c["lop"] == lop) + 1:02d}', 'lop': lop, 'hoi': hoi if isinstance(hoi, list) else [hoi],
                    'kiem': {k: v for k, v in kiem.items() if v}})
    M = ['mang']
    add('mang', 'Ai có ảnh hưởng lớn nhất trong mạng?', cong_cu=M, co_mot=top('pagerank_anh_huong', 3))
    add('mang', 'Nghệ sĩ nào có tầm ảnh hưởng lớn nhất?', cong_cu=M, co_mot=top('pagerank_anh_huong', 3))
    add('mang', 'Ai là cầu nối trong mạng?', cong_cu=M, co_mot=top('betweenness', 3))
    add('mang', 'Những ai đóng vai trò cầu nối giữa các cộng đồng?', cong_cu=M, co_mot=top('betweenness', 3))
    add('mang', 'Ai là người trung tâm nhất của mạng lưới?', cong_cu=M, co_mot=top('pagerank', 3))
    add('mang', 'Mạng có bao nhiêu cộng đồng?', cong_cu=M, co_mot=[str(len(sna['cong_dong']))])
    add('mang', 'Các cộng đồng lớn nhất trong mạng là gì?', cong_cu=M, co_mot=['#1', '#2', '#3'])
    add('mang', 'Ai có nhiều quan hệ nhất trong mạng?', cong_cu=M, co_mot=top('bac_nguoi', 3))
    for nm in ('Taylor Swift', 'Madonna', 'The Beatles', 'Kanye West'):
        x = by.get(nm)
        if x in nodes:
            add('mang', f'{nm} thuộc cộng đồng nào?', cong_cu=M, co_mot=[f'#{nodes[x]["cong_dong"]}'])
    for nm in ('Bob Dylan', 'Rick Rubin', 'Lady Gaga'):
        x = by.get(nm)
        if x in nodes:
            add('mang', f'Vai trò của {nm} trong mạng là gì?', cong_cu=M, co_mot=[nodes[x].get('vai_tro_mang') or 'hạng'])
    add('mang', 'Quincy Jones có phải là cầu nối trong mạng không?', cong_cu=M, co_mot=['hạng'])
    add('mang', 'Mạng này có tính thế giới nhỏ không?', cong_cu=M, co_mot=['thế giới nhỏ', 'σ'])
    # đại từ nhiều lượt
    add('dai_tu', ['Madonna sinh năm nào?', 'Cô ấy chịu ảnh hưởng từ ai?'], co_mot=[orig(r['name']) for r in g.nb(by['Madonna'], 'TRUYEN_CAM_HUNG')])
    add('dai_tu', ['Ai là thành viên của The Beatles?', 'Nhóm đó ký với hãng đĩa nào?'], co_mot=[orig(r['name']) for r in g.nb(by['The Beatles'], 'TRUC_THUOC')])
    add('dai_tu', ['Kanye West là ai?', 'Anh ấy sản xuất cho những ai?', 'Còn ai sản xuất cho anh ấy?'],
        co_mot=[orig(r['name']) for r in g.nb(by['Kanye West'], 'SAN_XUAT_CHO', out=False)])
    add('dai_tu', ['Taylor Swift thuộc cộng đồng nào?', 'Vai trò của cô ấy trong mạng là gì?'], cong_cu=M, co_mot=['Taylor Swift'])
    add('dai_tu', ['Bob Dylan chơi nhạc cụ gì?', 'Ông ấy chịu ảnh hưởng từ ai?'], co_mot=[orig(r['name']) for r in g.nb(by['Bob Dylan'], 'TRUYEN_CAM_HUNG')])
    add('dai_tu', ['Rihanna thuộc hãng đĩa nào?', 'Ai viết bài cho cô ấy?'], co_mot=[orig(r['name']) for r in g.nb(by['Rihanna'], 'SANG_TAC', out=False)])
    add('dai_tu', ['Paul McCartney là thành viên nhóm nào?', 'Ổng sinh năm nào?'], co_mot=['1942'])
    add('dai_tu', ['Beyoncé sinh năm nào?', 'Chồng cô ấy là ai?'], co_mot=['Jay-Z', 'Shawn Carter'])
    add('dai_tu', ['Ai sản xuất cho Lady Gaga?', 'Còn Rihanna thì sao?'], co_mot=[orig(r['name']) for r in g.nb(by['Rihanna'], 'SAN_XUAT_CHO', out=False)])
    add('dai_tu', ['Freddie Mercury là thành viên nhóm nào?', 'Nhóm đó chịu ảnh hưởng từ ai?'],
        co_mot=[orig(r['name']) for r in g.nb(by['Queen (band)'] if 'Queen (band)' in by else by.get('Queen'), 'TRUYEN_CAM_HUNG')] if (by.get('Queen (band)') or by.get('Queen')) else ['Queen'])
    # ngoài phạm vi
    OUT = ['ngoai_pham_vi', 'chao']
    for q in ('Thủ đô của Pháp là gì?', 'Hôm nay thời tiết thế nào?', 'Giá vàng hôm nay bao nhiêu?', 'Cách nấu phở bò?', 'Ai là tổng thống Mỹ?',
              'Python là ngôn ngữ lập trình gì?', 'Đội bóng nào vô địch World Cup 2018?', 'Chào bạn!', 'Bạn là ai?', 'Kể chuyện cười đi',
              'Tính giúp mình 25 nhân 4', 'Messi sinh năm nào?'):
        add('ngoai_pham_vi', q, cong_cu=OUT + (['meta'] if q in ('Bạn là ai?',) else []), khong=['Sơn Tùng', 'nhạc Việt'])
    # quan hệ đồ thị không có (người trình bày, giải thưởng, cuộc thi): nói rõ, không đổi quan hệ
    for q in ('Ai hát bài Love the Way You Lie?', 'Ai trình bày bài Halo?', 'Ca sĩ nào hát Umbrella?'):
        add('quan_he_khong_co', q, co_mot=['chưa có thông tin', 'chưa ghi'], khong=['được sáng tác bởi'])
    add('quan_he_khong_co', 'Taylor Swift từng đoạt giải thưởng gì?', co_mot=['chưa có thông tin', 'chưa ghi'])
    add('quan_he_khong_co', 'Rihanna từng tham gia cuộc thi nào?', co_mot=['chưa có thông tin', 'chưa ghi'])
    add('quan_he_khong_co', 'Rihanna có hát bài Diamonds không?', co_mot=['chưa có thông tin', 'chưa ghi'], khong=['Không.'])
    # bài hát / tác phẩm: tác phẩm trên cạnh viết bài / sản xuất, tên bài một từ
    add('bai_hat', 'Taylor Swift có những bài hát nào?', co_mot=['Cruel Summer', 'Clean', 'Welcome to New York'])
    add('bai_hat', 'Rihanna hát những bài gì?', co_mot=['Diamonds', 'Rehab', 'Lemon'])
    add('bai_hat', 'Beyoncé có những ca khúc nào?', co_mot=['Halo'])
    add('bai_hat', 'Ai viết bài Diamonds?', co_mot=['Sia'])
    add('bai_hat', 'Ai viết Diamonds?', co_mot=['Sia'])
    add('bai_hat', 'Bài Halo do ai sáng tác?', co_mot=['Ryan Tedder'])
    add('bai_hat', 'Ai viết bài Love the Way You Lie?', co_mot=['Skylar Grey'])
    add('bai_hat', 'Ai sản xuất bài Clean?', co_mot=['Imogen Heap'])
    add('bai_hat', 'Ca khúc "Clean" do ai viết?', co_mot=['Imogen Heap'])
    add('bai_hat', 'Taylor Swift có bao nhiêu bài hát?', co_mot=['tác phẩm'])
    return out


if __name__ == '__main__':
    main()
