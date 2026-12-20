"""Small intl data tables built from the live graph (rerun after every reload; nothing here names an artist by hand):

  app/data/cau_mau_intl.json  – suggested questions of the greeting (goi_y). One question per relation template below, filled with the
                                highest-PageRank node that has that edge (so the suggestion always has an answer); distinct anchors.
  app/data/phrasing_intl.json – intl overlay of app/retrieval/vector_client.PHRASING (attribute / relation phrasings used outside the
                                masked bank): replaces the VN wording (bolero, nhạc vàng, trung tâm, ai quản lý X) and adds SAN_XUAT_CHO;
                                kept only for edge types present in the graph.
Run:  python3 scripts/sinh_du_lieu_intl.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from common import neo4j_driver  # noqa: E402

# (edge type, anchor side 'src' / 'dst', anchor node type, question); {X} = anchor name
MAU = [
    ('TRUYEN_CAM_HUNG', 'src', 'NGUOI', 'Ai đã truyền cảm hứng cho {X}?'),
    ('TRUC_THUOC', 'src', 'NGUOI', '{X} ký với hãng đĩa nào?'),
    ('TACH_NHOM_SOLO', 'dst', 'NHOM_NHAC', 'Ai đã rời {X} để hát solo?'),
    ('SAN_XUAT_CHO', 'dst', 'NGUOI', 'Ai sản xuất cho {X}?'),
    ('LAP_HANG', 'src', 'NGUOI', '{X} đã thành lập hãng đĩa nào?'),
]
SO_CAU = 4

PHRASING = {
    'TRUC_THUOC': ['X ký với hãng đĩa nào', 'label của X là gì', 'hãng đĩa của X là gì', 'hãng X có những nghệ sĩ nào',
                   'X đầu quân cho hãng đĩa nào'],
    'THUOC_DONG_NHAC': ['X chơi thể loại gì', 'genre của X là gì', 'X thuộc dòng nhạc nào', 'những ai chơi nhạc X',
                        'phong cách âm nhạc của X là gì'],
    'SAN_XUAT_CHO': ['ai sản xuất cho X', 'X sản xuất cho ai', 'producer của X là ai', 'ai produce cho X', 'X là producer của những ai'],
    'HOP_TAC': ['X hợp tác với ai', 'X từng collab với ai', 'X và Y có hợp tác không', 'X feat với ai'],
    'TRUYEN_CAM_HUNG': ['X chịu ảnh hưởng từ ai', 'X ảnh hưởng đến những ai', 'idol của X là ai', 'X là fan của ai'],
    'TACH_NHOM_SOLO': ['X rời nhóm nào để đi solo', 'ai đã rời X để hát solo', 'X debut solo năm nào'],
    'LAP_HANG': ['X thành lập hãng đĩa nào', 'ai sáng lập hãng X', 'X có hãng đĩa riêng không'],
    'TRANH_CHAP_HANG': ['X kiện hãng đĩa nào', 'X tranh chấp với hãng nào', 'hãng X bị ai kiện'],
}


def main():
    d = neo4j_driver()
    with d.session() as s:
        types = {r['t'] for r in s.run('MATCH ()-[r]->() RETURN DISTINCT type(r) AS t')}
        used, out = set(), []
        for rel, side, nt, q in MAU:
            if rel not in types:
                continue
            pat = f'(x:Entity {{type:$nt}})-[:{rel}]->()' if side == 'src' else f'()-[:{rel}]->(x:Entity {{type:$nt}})'
            for r in s.run(f'MATCH {pat} WITH DISTINCT x RETURN x.node_id AS id, x.name AS name ORDER BY coalesce(x.pagerank, 0) DESC LIMIT 20', nt=nt):
                nm = r['name']
                if r['id'] not in used and '(' not in nm:
                    used.add(r['id'])
                    out.append(q.format(X=nm))
                    break
            if len(out) >= SO_CAU:
                break
    d.close()
    (ROOT / 'app' / 'data' / 'cau_mau_intl.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    ph = {'ghi_chu': 'Lớp phủ intl của vector_client.PHRASING (APP_DOMAIN=intl): khoá có ở đây thay khoá cùng tên của bảng VN. '
                     'Sinh bằng scripts/sinh_du_lieu_intl.py; chỉ giữ loại cạnh có trên đồ thị.',
          'phrasing': {k: v for k, v in PHRASING.items() if k in types}}
    (ROOT / 'app' / 'data' / 'phrasing_intl.json').write_text(json.dumps(ph, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('cau_mau_intl:', out)
    print('phrasing_intl:', sorted(ph['phrasing']))


if __name__ == '__main__':
    main()
