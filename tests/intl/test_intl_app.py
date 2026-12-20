"""Kiểm thử đơn vị cho các luật riêng của app quốc tế (APP_DOMAIN=intl), nạp app trong tiến trình (Neo4j 7690 chỉ đọc, không gọi LLM).

  python3 -m unittest tests/intl/test_intl_app.py -v

Một số ca đọc đồ thị đang nạp (s123c, 17/12): khi nạp đồ thị mới, soát lại các id / tên trong ca (như danh sách 'khong' của cases.json).
"""
import contextlib
import io
import json
import logging
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_env = dict(l.strip().split('=', 1) for l in open(ROOT / '.env') if '=' in l and not l.startswith('#'))
os.environ.update(APP_DOMAIN='intl', NEO4J_URI=_env.get('NEO4J_URI', 'bolt://127.0.0.1:7690'), NEO4J_USER=_env.get('NEO4J_USER', 'neo4j'), NEO4J_PASSWORD=_env.get('NEO4J_PASSWORD', ''),
                  LLM_BASE_URL='http://127.0.0.1:1/v1', VEC='0', CACH_NOI_CHE_LOAI='1', HOI_THOAI_TU_NHIEN='1', TRUY='1', PORT='0')
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
logging.getLogger('neo4j').setLevel(logging.ERROR)
with contextlib.redirect_stdout(io.StringIO()):
    from app import server  # noqa: F401  (nạp đồ thị, ẩn khoá không có cạnh như lúc chạy app)
from app.core import dialogue as DLG, pipeline as PL
from app.generation import fact_sentences as FS
from app.nlu import name_recognizer as NR, question_frame as QF, relation_catalog as RC, role_frame as RF

D = DLG.D
SWIFT, METALLICA, STYLES, SHEERAN, BEATLES, KANYE = 'en:Q26876', 'en:Q15920', 'en:Q3626966', 'en:Q47447', 'en:Q1299', 'en:Q15935'


class DuongGianTiep(unittest.TestCase):
    """#5: đường gián tiếp «A và B liên quan thế nào» dùng danh mục quan hệ quốc tế."""

    def test_path_rels_tu_danh_muc(self):
        rels = set(PL.path_rels())
        self.assertTrue({'SANG_TAC', 'SAN_XUAT_CHO', 'TRUYEN_CAM_HUNG', 'THANH_VIEN', 'TACH_NHOM_SOLO', 'HOP_TAC', 'NGUOI_THAN'} <= rels)
        self.assertTrue(rels <= set(D['edge_src_types']))
        self.assertNotIn('SONG_CA', rels)

    def test_khong_canh_truc_tiep_co_duong(self):
        self.assertFalse(D['q']('MATCH (a:Entity {node_id:$a})-[r]-(b:Entity {node_id:$b}) RETURN type(r) AS t', a=SWIFT, b=METALLICA))
        ps = PL.indirect_paths(SWIFT, METALLICA)
        self.assertTrue(ps)
        for p in ps:
            self.assertLessEqual(p['buoc'], 3)
            self.assertTrue(all(n['type'] in ('NGUOI', 'NHOM_NHAC') for n in p['nodes'][1:-1]))   # tầng 0: chỉ qua người / nhóm
            self.assertIn('Metallica', PL.path_sentence(p))

    def test_duong_qua_nhom(self):
        mids = {n['id'] for p in PL.indirect_paths(STYLES, SHEERAN, k=4) for n in p['nodes'][1:-1]}
        self.assertTrue(mids)

    def test_nhan_duong(self):
        self.assertEqual(PL.path_label('TRUC_THUOC'), 'ký hợp đồng với')
        self.assertEqual(PL.path_label('TRUYEN_CAM_HUNG'), 'chịu ảnh hưởng từ')


class GioiThieu(unittest.TestCase):
    """#2: khối giới thiệu quốc tế dựng từ danh mục quan hệ; dấu phẩy giữa các mục."""

    def test_khoi_nhom(self):
        t = FS.intro_lists(BEATLES)
        self.assertIn('Thành viên', t)
        self.assertIn('Paul McCartney', t)
        self.assertIn('Truyền cảm hứng cho', t)
        self.assertIn('Năm hoạt động', t)

    def test_khoi_nguoi(self):
        t = FS.intro_lists(KANYE)
        for h in ('Hãng đĩa', 'Chịu ảnh hưởng từ', 'Sản xuất cho', 'Được sản xuất bởi', 'Thể loại'):
            self.assertIn(h, t)

    def test_tach_nhom_khong_dem_hai_lan(self):
        t = FS.intro_lists(STYLES)
        self.assertIn('Đi solo sau khi rời', t)
        self.assertIn('One Direction', t)

    def test_cat_khoi_da_hoi_rieng(self):
        from app.generation import answer_plan as AP
        t = FS.intro_lists(KANYE)
        kept = AP.trim_intro(t, {'cong_ty'})
        self.assertNotIn('Hãng đĩa (', kept)
        self.assertIn('Chịu ảnh hưởng từ', kept)

    def test_dau_phay(self):
        facts = ['Kanye West [ca sĩ, nhạc sĩ, rapper, nhà sản xuất, sinh 1977] | quê quán: Chicago, Illinois']
        out = PL.restore_list_commas('Kanye West là ca sĩ nhạc sĩ rapper nhà sản xuất sinh năm 1977. Anh ấy sinh ở Chicago Illinois.', facts)
        self.assertIn('ca sĩ, nhạc sĩ, rapper, nhà sản xuất', out)
        self.assertIn('Chicago, Illinois', out)
        self.assertEqual(PL.restore_list_commas('Kanye West là rapper.', facts), 'Kanye West là rapper.')


class CauNhacVaViDu(unittest.TestCase):
    """#6: câu nhắc theo lĩnh vực, ví dụ few-shot đủ khoá quốc tế, kho cách nói đã duyệt."""

    def test_cau_nhac_khong_luat_vn(self):
        for t in (QF.SYS_ROLE, QF.SYS, QF.SYS_WITH_CONTEXT):
            self.assertNotIn('vai_tro_cuoc_thi', t)
            self.assertNotIn('cuoc_thi', t)
            self.assertNotIn('nhạc Việt', t)
        self.assertIn('nguon_cam_hung', QF.SYS_ROLE)

    def test_luat_khoa_theo_danh_muc(self):
        from app.nlu import prompt_intl as PI
        r = PI.rules_intl({'cong_ty', 'lap_hang'})
        self.assertIn('lap_hang', r)
        self.assertNotIn('truyen_cam_hung', r)

    def test_vi_du_du_khoa_va_ten_tieng_anh(self):
        bank = QF._fs_bank()
        rels = {RF.role_key(x.get('relation')) or x.get('relation') for ex in bank for x in ex['ra'].get('sub_questions') or []}
        for k in ('truyen_cam_hung', 'san_xuat', 'viet_cho', 'cong_ty', 'lap_hang', 'tach_nhom_solo', 'tranh_chap_hang', 'thanh_vien', 'dong_nhac'):
            self.assertIn(k, rels)
        txt = json.dumps([ex['cau'] for ex in bank] + [ex['ung'] for ex in bank], ensure_ascii=False)
        for vn in ('Khôi Vũ', 'Diệp Anh', 'Thu Lam', 'Hải Long', 'Kha Vĩ'):
            self.assertNotIn(vn, txt)
        self.assertFalse([ex for ex in bank for x in ex['ra'].get('sub_questions') or [] if (RC.base_key(x.get('relation')) or x.get('relation')) in RC.KHOA_AN])

    def test_vi_du_hai_chieu_dem_nam(self):
        bank = QF._fs_bank()
        fr = [(RF.role_key(x.get('relation')), x.get('type'), x.get('loai_dap_an')) for ex in bank for x in ex['ra'].get('sub_questions') or []]
        for k in ('truyen_cam_hung', 'san_xuat', 'cong_ty'):
            self.assertIn((k, 'count', 'SO'), fr)
        for k in ('cong_ty', 'lap_hang', 'tach_nhom_solo', 'thanh_vien'):
            self.assertIn((k, 'value', 'NAM'), fr)

    def test_kho_da_duyet(self):
        self.assertEqual(RF.FILE_CHUA_DUYET, RF.FILE_DUYET_INTL)
        kb = json.loads((ROOT / 'app' / 'data' / RF.FILE_DUYET_INTL).read_text(encoding='utf-8'))
        self.assertEqual(kb['trang_thai'], 'da_duyet_intl')
        rows = [r for rs in kb['khoa'].values() for r in rs]
        self.assertFalse([r for r in rows if r.get('linh_vuc') == 'vn'])
        self.assertFalse([k for k in kb['khoa'] if k in RC.KHOA_AN])
        self.assertTrue(any('imprint' in r['cau'] for r in kb['khoa']['lap_hang']))
        self.assertFalse([r for r in kb['khoa'].get('hop_tac', []) if re.search(r'(?i)feat|collab', r['cau'])])


class YDinhVaDoanVan(unittest.TestCase):
    """Giới thiệu nhóm không bị đọc thành danh sách quan hệ; đoạn văn tiếng Anh dùng được cho câu hỏi thuộc tính."""

    def test_cau_gioi_thieu_che_moi_loai_neo(self):
        RF.D.pop('_rf_bank_loai', None)
        txt = RF.key_texts()['gioi_thieu']
        self.assertIn('[NHOM] là ai', txt)
        self.assertIn('[NGUOI] là ai', txt)

    def test_doan_tieng_anh_noi_sinh(self):
        if not D.get('DV', {}).get('en:Q6078'):
            self.skipTest('chưa nạp đoạn văn (TRUY=1, app/data/doan_van_intl.jsonl)')
        ds = DLG.find_passage('en:Q6078', 'Dr. Dre sinh ra ở đâu?', 'noi_sinh', 2)
        self.assertTrue(ds and 'born in Compton' in ds[0][1])


class TenVaDanhTu(unittest.TestCase):
    """Luật va chạm tên – danh từ (thay danh sách tay _LOANWORD)."""

    def ids(self, q):
        return [m.get('id') for m in NR.recognize(q)]

    def test_danh_tu_dau_ngu(self):
        self.assertNotIn('en:Q73437', self.ids('Idol của Billie Eilish là ai?'))      # Billy Idol
        self.assertNotIn('en:Q600344', self.ids('Band nào chơi grunge?'))              # The Band
        self.assertNotIn('en:Q600344', self.ids('Coldplay bị influence bởi những band nào?'))

    def test_ten_day_du_va_viet_hoa(self):
        self.assertIn('en:Q73437', self.ids('Billy Idol là ai?'))
        self.assertIn('en:Q600344', self.ids('The Band gồm những ai?'))
        self.assertIn(SWIFT, self.ids('Còn Swift thì sao?'))
        self.assertIn(SWIFT, self.ids('Swift ký với hãng nào?'))

    def test_tu_dien_khong_phai_danh_sach(self):
        self.assertFalse(hasattr(NR, '_LOANWORD'))
        self.assertTrue(NR.is_role_noun('label') and NR.is_role_noun('idol'))
        self.assertFalse(NR.is_role_noun('eilish'))
        for w in ('swift', 'wonder', 'cash'):   # từ thường trong từ điển nhưng câu hỏi chỉ dùng làm họ tên
            self.assertFalse(NR.is_role_noun(w))
        self.assertIn(SWIFT, self.ids('swift sinh năm nào'))


MJ = 'en:Q2831'
# hồ sơ Michael Jackson do intl/app_attributes.py (18/12) sinh: cha_me giữ nguyên, thêm cha / me (P22 / P25) và _gioi_than
MJ_KIN = {'vo_chong': 'Lisa Marie Presley, Deborah Jeanne Rowe', 'con': 'Prince Michael Jackson I, Paris Jackson, B Howard',
          'cha_me': 'Joseph Walter Jackson, Katherine Jackson', 'cha': 'Joseph Walter Jackson', 'me': 'Katherine Jackson',
          '_gioi_than': {'Joseph Walter Jackson': 'nam', 'Katherine Jackson': 'nu', 'Lisa Marie Presley': 'nu', 'Deborah Jeanne Rowe': 'nu',
                         'Prince Michael Jackson I': 'nam', 'Paris Jackson': 'nu'}}


class GioiTinhNguoiThan(unittest.TestCase):
    """Vai người thân từ cột hồ sơ: giá trị chữ (txt:…) không có giới tính nút, nên đọc giới tính ghi kèm (cha / me, _gioi_than)."""

    def setUp(self):
        self.old = D['TT'].get(MJ)
        D['TT'][MJ] = {**(self.old or {}), **MJ_KIN}

    def tearDown(self):
        if self.old is None:
            D['TT'].pop(MJ, None)
        else:
            D['TT'][MJ] = self.old

    def test_kin_word(self):
        from app.core import catalog_answers as CA
        self.assertEqual(CA._kin_word('cha_me', 'txt:joseph walter jackson', 'nam'), 'cha')
        self.assertEqual(CA._kin_word('cha_me', 'txt:katherine jackson', 'nu'), 'mẹ')
        self.assertEqual(CA._kin_word('vo_chong', 'txt:deborah jeanne rowe', 'nu'), 'vợ')
        self.assertEqual(CA._kin_word('con', 'txt:paris jackson', 'nu'), 'con gái')
        self.assertIsNone(CA._kin_word('vo_chong', 'txt:ai do', None))     # không rõ giới tính: giữ nhãn chung
        self.assertIsNone(CA._kin_word('the_loai', 'txt:pop', 'nu'))

    def test_profile_items_ghi_gioi(self):
        from app.retrieval import catalog_query as CQ
        got = {it['name']: [(v['cot'], v.get('gioi')) for v in it['via']] for it in CQ.profile_items('gia_dinh', MJ, 'dich')}
        self.assertIn(('cha_me', 'nam'), got['Joseph Walter Jackson'])
        self.assertIn(('cha_me', 'nu'), got['Katherine Jackson'])
        self.assertIn(('vo_chong', 'nu'), got['Deborah Jeanne Rowe'])
        self.assertIn(('con', None), got['B Howard'])

    def test_dong_nguoi_than(self):
        from app.core import catalog_answers as CA
        from app.retrieval import catalog_query as CQ
        words = {}
        for it in CQ.profile_items('gia_dinh', MJ, 'dich'):
            it['_mot_cot'] = False
            words[it['name']] = CA._detail(it, None, MJ)
        self.assertRegex(words['Joseph Walter Jackson'], r'\bcha\b')
        self.assertRegex(words['Katherine Jackson'], r'\bmẹ\b')
        self.assertRegex(words['Deborah Jeanne Rowe'], r'\bvợ\b')
        self.assertNotIn('vợ / chồng', words['Deborah Jeanne Rowe'])
        self.assertIn('con gái', words['Paris Jackson'])
        self.assertIn('con', words['B Howard'])

    def test_hoi_me(self):
        from app.core import catalog_answers as CA
        r = CA.profile_tier1({'subject': MJ, 'relation': 'cha_me', 'type': 'value', 'cau': 'Mẹ của Michael Jackson là ai?', 'constraints': {}})
        self.assertIsNotNone(r)
        self.assertIn('Katherine Jackson', r['tra_loi'])
        self.assertNotIn('Joseph', r['tra_loi'])



class MoHoVaGianTiep(unittest.TestCase):
    """Câu mơ hồ / đường gián tiếp (18/12): từ nối mơ hồ, tên Latin có dấu Âu, ngưỡng sai theo độ dài, điểm chung trùng đường."""

    def test_tu_noi_mo_ho(self):
        from app.nlu import frame_check as FC
        for q in ('Lizzo và Jess Glynne quen nhau không', 'A va B co dinh dang gi', 'Hai người có dây mơ rễ má gì không', 'X với Y liên quan gì'):
            self.assertTrue(FC._VAGUE_LINK.search(DLG.strip_accents(DLG.canon(q))), q)
        self.assertFalse(FC._VAGUE_LINK.search(DLG.strip_accents(DLG.canon('Adele sinh năm nào'))))

    def test_ten_latin_co_dau_au(self):
        self.assertTrue(NR.is_latin_name('en:Q36153'))   # Beyoncé

    def test_loi_go_ten_dai_va_ngan(self):
        self.assertIn('en:Q36153', NR.fuzzy('biyonce'))
        self.assertNotIn('en:Q215219', [i for i, _ in NR.fuzzy_scored('john')])   # «John» không thành JoJo (2 lỗi trên tên 4 chữ)

    def test_diem_chung_khong_lap_duong(self):
        kq = {'duong': [{'nodes': [{'id': 'a'}, {'id': 'm1'}, {'id': 'b'}]}], 'diem': [{'id': 'm1'}, {'id': 'm2'}]}
        self.assertEqual(PL.points_off_paths(['p1', 'p2'], kq), ['p2'])
        self.assertEqual(PL.points_off_paths(['p1', 'p2'], kq, 0), ['p1', 'p2'])
        self.assertEqual(PL.points_off_paths(['x'], kq), ['x'])   # không thẳng hàng với diem: giữ nguyên


class NhieuVeVaBangChung(unittest.TestCase):
    """Đợt J: câu nhiều vế / đại từ gắn trễ / lọc trong danh sách / bằng chứng dịch."""

    def test_rang_buoc_phai_co_trong_cau(self):
        q = 'Beyoncé rời nhóm để đi solo vào năm bao nhiêu?'
        self.assertFalse(QF.constraint_in_text('nam', '1981', q, q))
        self.assertTrue(QF.constraint_in_text('nam', '2006', 'X rời nhóm năm 2006 à?', ''))
        self.assertTrue(QF.constraint_in_text('nam', '1981', 'năm đó ai ra album', ''))

    def test_dai_tu_so_nhieu_dem_va_loai(self):
        f = QF.pronoun_features('Hai vợ chồng họ có từng hợp tác với nhau không?')
        self.assertEqual((f['tap'], f.get('n'), f['loai']), (True, 2, {'NGUOI'}))
        f = QF.pronoun_features('Còn những ai từng sản xuất nhạc cho cả hai người đó?')
        self.assertEqual((f.get('n'), f['loai']), (2, {'NGUOI'}))

    def test_y_truoc_hoi_thuc_the(self):
        y = {'type': 'value', 'relation': 'vo_chong', 'cau': 'chồng cô ấy là ai', 'constraints': {'hoi_nguoi': True}, 'loai_dap_an': 'NGUOI'}
        self.assertTrue(QF.asks_entity(y, {'gioi': 'nam', 'loai': {'NGUOI'}}))
        self.assertFalse(QF.asks_entity(y, {'gioi': 'nu', 'loai': {'NGUOI'}}))   # «chồng» → nam: «cô ấy» không trỏ vào đáp án
        self.assertFalse(QF.asks_entity({'type': 'value', 'relation': 'ngay_sinh', 'loai_dap_an': 'NAM', 'cau': 'sinh năm nào'}, {'gioi': None, 'loai': {'NGUOI'}}))
        self.assertTrue(QF.RE_DESC_REF.search('và người lớn tuổi hơn đó đã thành lập hãng đĩa nào'))

    def test_loc_trong_danh_sach(self):
        d = PL.among_description('Trong số đó , ông nhà sản xuất người Thụy Điển là ai ?')
        self.assertEqual((d['nghe'], d['gioi'], d['nuoc_txt']), ('nhà sản xuất', 'nam', 'người Thụy Điển'))
        self.assertIsNone(PL.among_description('Trong những người đó, ai từng rời nhóm để theo đuổi sự nghiệp solo?'))

    def test_bo_khoi_danh_sach_trung(self):
        a = 'A (3):\n• X\n• Y\n• Z (1990)'
        t = a + '\n\nN có 3 nghệ sĩ liên quan, theo 1 loại quan hệ:\n\n3 nghệ sĩ là thành viên của N:\n• X (đã rời nhóm)\n• Y\n• Z'
        self.assertEqual(PL.drop_duplicate_lists(t), a)

    def test_hai_khoa_noi_bang_hay(self):
        x = {'subject': next(i for i, n in DLG.D['node'].items() if n.get('type') == 'NGUOI'), 'type': 'list',
             'cau': 'ông ấy từng viết bài hay sản xuất cho những ca sĩ nào khác ?'}
        self.assertEqual(PL.or_keys(x), ['viet_cho', 'san_xuat'])

    def test_hoi_nguon(self):
        from app.retrieval import dich_bang_chung as DB
        for q in ('Từ đâu?', 'Sao bạn biết vậy?', 'Vì sao nói vậy?', 'chi tiết hơn được không', 'bạn lấy thông tin này ở đâu vậy'):
            self.assertTrue(DB.hoi_nguon(q), q)
        self.assertFalse(DB.hoi_nguon('Adele sinh ở đâu?'))
        self.assertEqual(DB.key_of('abc'), '900150983cd24fb0')

    def test_lex_vo_chong_khong_bat_cum_so_nhieu(self):
        self.assertFalse(DLG._match(DLG.TT_YN['vo_chong'][2], 'hai vợ chồng họ có hợp tác không'))
        self.assertTrue(DLG._match(DLG.TT_YN['vo_chong'][2], 'chồng cô ấy là ai'))
        self.assertTrue(DLG._match(DLG.TT_YN['vo_chong'][2], 'Beyoncé lấy ai'))


class HaiVeDaiTu(unittest.TestCase):
    """Đợt K: một tin nhắn hai vế «?», cả hai mở bằng cùng đại từ chỉ người đang nói tới."""
    Q = 'Ông ấy có quan hệ thế nào với Taylor Swift ? Ông ấy có hát cùng Justin Bieber không ?'

    def test_khong_gop_cap_cua_hai_ve(self):
        from app.nlu import frame_check as FC
        c1, c2 = 'Ông ấy có quan hệ thế nào với Taylor Swift ?', 'Ông ấy có hát cùng Justin Bieber không ?'
        sub = [{'cau': c1, 'type': 'quan_he', 'relation': None, 'subject': 'en:Q2831', 'object': 'en:Q26876'},
               {'cau': c2, 'type': 'quan_he', 'relation': None, 'subject': 'en:Q2831', 'object': 'en:Q34086'}]
        ctx = FC.Ctx(self.Q)
        out = FC.pair_relations({'act': {}, 'sub': [dict(y) for y in sub]}, ctx)['sub']
        self.assertEqual(len(out), 2)
        self.assertEqual(len(QF.merge_cloned_pairs([dict(y, thuc_the_neu=[]) for y in sub])), 2)
        # cùng MỘT vế («A, B và C có quan hệ gì») vẫn gộp thành câu tập
        one = [dict(y, cau='Michael Jackson, Taylor Swift và Justin Bieber có quan hệ gì ?') for y in sub]
        self.assertEqual(len(FC.pair_relations({'act': {}, 'sub': one}, FC.Ctx(one[0]['cau']))['sub']), 1)

    def test_ve_hat_cung_la_co_khong_hop_tac(self):
        from app.nlu import frame_check as FC
        F = {'act': {}, 'sub': [{'cau': 'Ông ấy có hát cùng Justin Bieber không ?', 'type': 'quan_he', 'relation': 'viet_cho', 'subject': None, 'object': None},
                                {'cau': 'Anh ấy hợp tác với ai ?', 'type': 'list', 'relation': None},
                                {'cau': 'Ông ấy có quan hệ thế nào với Taylor Swift ?', 'type': 'quan_he', 'relation': None}]}
        out = FC.collab_yes_no(F, FC.Ctx(self.Q))['sub']
        self.assertEqual((out[0]['type'], out[0]['relation'], out[0]['phep']), ('yes_no', 'hop_tac', 'co_khong'))
        self.assertEqual(out[1]['type'], 'list')
        self.assertEqual(out[2]['type'], 'quan_he')


class TenRutGon(unittest.TestCase):
    """Đợt L: chữ trùng đúng một chữ trong tên nghệ sĩ có thật là tên rút gọn (mơ hồ), không phải lỗi gõ."""

    def test_khong_sua_loi_go_ten_rut_gon(self):
        for w in ('Taylor', 'Justin', 'Swift', 'Bieber'):
            self.assertTrue(NR.partial_token_ids(w), w)
            self.assertEqual(NR.fuzzy_scored(w), [], w)
        self.assertEqual(PL.fuzzy_fix('Taylor sinh năm nào ?').get('thay'), None)
        self.assertEqual(PL.fuzzy_fix('Justin có hát cùng Ed Sheeran không ?').get('thay'), None)

    def test_van_sua_loi_go_that(self):
        for w, name in (('Biyonce', 'Beyoncé'), ('Eminen', 'Eminem'), ('Tayler Swift', 'Taylor Swift')):
            sc = NR.fuzzy_scored(w)
            self.assertTrue(sc, w)
            self.assertEqual(DLG.orig(DLG.D['node'][sc[0][0]]['name']), name)

    def test_the_con_cau_hop_tac_khong_ke_thua(self):
        from app.nlu import frame_check as FC
        self.assertTrue(FC.collab_clause('Thế còn MJ có hát cùng Justin Bieber không ?'))
        self.assertFalse(FC.collab_clause('Thế còn MJ sinh năm nào ?'))


class DotO(unittest.TestCase):
    """Đợt O: tên trùng từ dừng khi bỏ dấu («Tim» ≡ «tìm»), tên rút gọn mơ hồ không bị thay bằng tiêu điểm, thể loại «pop rock» không bị
    «nhạc pop» nuốt, tên thể loại tiếng Việt + bỏ câu ghi nguồn chung ở câu trả lời liệt kê; đợt N: câu hỏi mới khi đang chờ chọn tên."""
    TIMBALAND = 'en:Q179257'

    def _spans(self, q):
        return [m['span'] for m in NR.recognize(q)]

    def test_ten_khong_dau_trung_tu_dung(self):
        ms = [m for m in NR.recognize('Tim là ai ?') if m['span'] == 'Tim']
        self.assertTrue(ms)
        tims = [i for i, _ in ms[0]['ids'] if D['node'][i]['type'] in ('NGUOI', 'NHOM_NHAC')]
        self.assertGreaterEqual(len(tims), 5)
        self.assertTrue([m for m in NR.recognize('Tim') if m['span'] == 'Tim'])
        # câu gõ không dấu / có dấu «tìm» / tên riêng nhiều chữ: giữ cách đọc cũ
        self.assertEqual(self._spans('tim bai hat cua Adele'), ['Adele'])
        self.assertEqual(self._spans('Tìm bài hát của Adele'), ['Adele'])
        self.assertEqual(self._spans('Nghệ sĩ Việt Nam nào hát cùng Adele ?'), ['Adele'])
        self.assertEqual(NR.accent_clash_license('Tìm bài hát của Adele'), frozenset())
        self.assertEqual(self._spans('Tim McGraw là ai ?'), ['Tim McGraw'])

    def test_ten_mo_ho_khong_thay_bang_tieu_diem(self):
        amb = PL._ambiguous_name('Tim là ai ?')
        self.assertTrue(amb)
        self.assertEqual(amb[0], 'Tim')
        self.assertGreaterEqual(len(amb[1]), 2)
        self.assertNotIn(self.TIMBALAND, amb[1])          # chỉ khớp qua bí danh: không phải «Tim»
        self.assertIsNone(PL._ambiguous_name('Michael Jackson là ai ?'))
        self.assertIsNone(PL._ambiguous_name('Anh ấy là ai ?'))

    def test_sat_diem_ten_chinh_hon_bi_danh(self):
        from app.nlu import phan_dinh_sat_diem as SD
        ids = [self.TIMBALAND, 'en:Q356487', 'en:Q503710', 'en:Q52392']
        pk, path = SD.phan_dinh({'mo_ho': ids, 'type': 'intro'}, 'subject', 'Tim là ai ?', {'luot_so': 1})
        self.assertIsNone(pk)
        self.assertNotIn(self.TIMBALAND, path.get('con_lai') or [])

    def test_the_loai_hai_chu_khong_bi_nuot(self):
        self.assertIn('pop rock', DLG.find_mentions('Michael Jackson có phải theo dòng nhạc pop rock không ?'))
        self.assertNotIn('nhạc pop', DLG.find_mentions('Michael Jackson có phải theo dòng nhạc pop rock không ?'))
        self.assertIn('nhạc pop', DLG.find_mentions('Michael Jackson có phải theo dòng nhạc pop không ?'))
        self.assertIn('genre:country music', D['full'].get('nhạc country', set()))

    def test_ten_the_loai_viet_va_khong_ghi_nguon(self):
        from app.program import answerer as ANS, schema as SCHEMA
        old = SCHEMA.LD.get('node')
        if not old or 'genre:pop music' not in old:
            SCHEMA.LD['node'] = {'genre:pop music': {'name': 'pop music', 'type': 'DONG_NHAC'}}
        try:
            self.assertEqual(ANS.name_of('genre:pop music'), DLG.orig(D['node']['genre:pop music']['name']))
            self.assertNotIn('music', ANS.name_of('genre:pop music'))
        finally:
            if old is not None:
                SCHEMA.LD['node'] = old
        self.assertEqual(ANS._answer_source({'them': {'loai': 'DONG_NHAC'}}), '')
        rows = DLG.fetch('en:Q2831', 'dong_nhac')
        self.assertTrue(rows)
        self.assertFalse([r for r in rows if r[4] == 'DONG_NHAC' and r[3].endswith(' music')])

    def test_cau_hoi_moi_khi_dang_cho_chon(self):
        self.assertTrue(PL._new_question('Thế còn MJ có hát cùng Justin Bieber không ?'))
        for t in ('Michael Jackson', 'người thứ nhất', 'Ý mình là Michael Jackson ấy'):
            self.assertFalse(PL._new_question(t), t)


class ChuoiBuocLong(unittest.TestCase):
    """Đợt Q: câu nhiều bước lồng trong một câu (app/core/nested_chain.py) – giải bước giữa trên đồ thị, câu một bước để luồng thường."""
    BEY, JAYZ, DC = 'en:Q36153', 'en:Q62766', 'en:Q153056'

    def plan(self, q):
        from app.core import nested_chain as NC
        return NC.plan(q)

    def test_cum_cua_nguoi_than(self):
        pl = self.plan('Chồng của Beyoncé đã thành lập những hãng đĩa nào ?')
        self.assertEqual([s['khoa'] for s in pl['steps']], ['gia_dinh'])
        self.assertEqual(pl['steps'][0]['ds'], [self.JAYZ])
        self.assertTrue(any({e['s'], e['t']} == {self.BEY, self.JAYZ} for e in pl['steps'][0]['canh']))   # bước giữa có cạnh làm bằng chứng
        self.assertNotIn('Beyoncé', pl['text'])
        self.assertIn('thành lập', pl['text'])

    def test_menh_de_ma(self):
        pl = self.plan('Ai sản xuất cho nhóm mà Beyoncé từng là thành viên ?')
        st = pl['steps'][0]
        self.assertEqual((st['khoa'], st['an_so']), ('thanh_vien', 'dich'))
        self.assertIn(self.DC, st['ds'])
        self.assertTrue(all(D['node'][i]['type'] == 'NHOM_NHAC' for i in st['ds']))

    def test_menh_de_khong_ma_va_long_hai_tang(self):
        pl = self.plan('Ai sản xuất cho người đã truyền cảm hứng cho Adele?')
        self.assertEqual((pl['steps'][0]['khoa'], pl['steps'][0]['an_so']), ('truyen_cam_hung', 'dich'))
        pl = self.plan('Hãng đĩa của nhóm mà Kelly Rowland từng ở chịu ảnh hưởng từ những ai?')
        self.assertEqual([s['khoa'] for s in pl['steps']], ['thanh_vien', 'cong_ty'])

    def test_gioi_va_gia_tri_ho_so(self):
        from app.core import nested_chain as NC
        pl = self.plan('Bố của Michael Jackson từng sản xuất cho ai?')
        names = [NC._name(i) for i in pl['steps'][0]['ds']]
        self.assertTrue(names)
        self.assertNotIn('Katherine Jackson', names)   # «bố» lọc theo giới của giá trị hồ sơ

    def test_cau_mot_buoc_khong_noi(self):
        for q in ('Chồng của Beyoncé là ai?', 'Thành viên cũ của Fleetwood Mac là ai?', 'Người thân của Michael Jackson là ai?',
                  'Nhóm The Beatles gồm những thành viên nào?', 'Jay-Z thành lập hãng đĩa nào?', 'Ai sản xuất cho Destiny\'s Child?',
                  'Ai vừa chịu ảnh hưởng từ The Beatles vừa từ Bob Dylan?', 'Có nhà sản xuất nào làm cho cả Britney Spears và Katy Perry không?',
                  'Chồng của Beyoncé có phải là Jay-Z không?', 'Cho mình danh sách ca sĩ người Anh chịu ảnh hưởng từ Elvis Presley',
                  'Những nghệ sĩ hợp tác với Drake nhiều nhất là ai?', 'Ca sĩ hợp tác với Rihanna năm 2016 là ai?', 'Kể về gia đình của Beyoncé'):
            self.assertIsNone(self.plan(q), q)

    def test_ba_buoc_tro_len(self):
        pl = self.plan("Những hãng đĩa mà chồng của thành viên chính của Destiny's Child thành lập là gì ?")
        self.assertEqual([s['khoa'] for s in pl['steps']], ['thanh_vien', 'gia_dinh', 'lap_hang'])
        self.assertEqual(pl['steps'][0]['ds'], [self.BEY])
        self.assertEqual(pl['steps'][1]['ds'], [self.JAYZ])
        self.assertTrue(pl['final'])
        self.assertTrue({D['node'][i]['name'] for i in pl['steps'][2]['ds']} >= {'Roc Nation'})
        pl = self.plan('Ai sản xuất cho nhóm mà người truyền cảm hứng cho Justin Bieber từng là thành viên ?')
        self.assertEqual([s['khoa'] for s in pl['steps']], ['truyen_cam_hung', 'thanh_vien'])
        self.assertLessEqual(len(pl['steps'][1]['cha']), 10)
        self.assertFalse(pl['final'])

    def test_quan_he_chua_co_du_lieu(self):
        pl = self.plan('Ai truyền cảm hứng cho thầy của Adele?')
        self.assertTrue(pl['steps'][0]['an'])
        self.assertEqual(pl['steps'][0]['ds'], [])

    def test_co_tat(self):
        from app.core import nested_chain as NC
        old = os.environ.get('CHUOI_BUOC')
        os.environ['CHUOI_BUOC'] = '0'
        try:
            self.assertIsNone(NC.run('Chồng của Beyoncé đã thành lập những hãng đĩa nào ?', None, use_llm=False))
        finally:
            if old is None:
                os.environ.pop('CHUOI_BUOC', None)
            else:
                os.environ['CHUOI_BUOC'] = old


class ChuoiBuocDaiTu(unittest.TestCase):
    """Đợt S: cụm lồng neo vào đại từ / cụm chỉ định – giải bằng cơ chế đại từ của pipeline (tiêu điểm cùng loại, giới, chuỗi tham chiếu)."""
    BEY, JAYZ, DC, JB, TIM = 'en:Q36153', 'en:Q62766', 'en:Q153056', 'en:Q34086', 'en:Q4235'

    def setUp(self):
        self.cid = 'test_S_' + self._testMethodName
        DLG.STATE.pop(self.cid, None)

    def tearDown(self):
        DLG.STATE.pop(self.cid, None)

    def mo(self, i):
        """Lượt mở «X là ai ?» (không cần LLM): ghi X làm neo câu hỏi của lượt như pipeline.record_focus."""
        from app.core import focus_stack as FST
        st = DLG.state_of(self.cid)
        st['luot_so'] = st.get('luot_so', 0) + 1
        items = FST.items_for_turn([{'subject': i}], [], [], [], st['luot_so'], lambda j: D['node'].get(j, {}).get('type'), lambda j: DLG.NCTX.GENDER.get(j))
        st['focus_stack'] = FST.push(st.get('focus_stack') or [], items)

    def plan(self, q):
        from app.core import nested_chain as NC
        return NC.plan(q, self.cid)

    def test_co_ay_nguoi(self):
        self.mo(self.BEY)
        pl = self.plan('Chồng của cô ấy đã thành lập những hãng đĩa nào ?')
        self.assertEqual(pl['slots'][0]['ids'], [self.BEY])
        self.assertEqual(pl['steps'][0]['ds'], [self.JAYZ])
        self.assertIn('thành lập', pl['text'])

    def test_nhom_do_ba_buoc(self):
        self.mo(self.DC)
        for q in ('Những hãng đĩa mà chồng của thành viên chính của nhóm đó thành lập là gì ?',
                  'Những hãng đĩa mà chồng của thành viên chính của nhóm này thành lập là gì ?',
                  'Chồng của thành viên chính của họ đã thành lập những hãng đĩa nào ?'):
            pl = self.plan(q)
            self.assertEqual([s['khoa'] for s in pl['steps']][:2], ['thanh_vien', 'gia_dinh'], q)   # «họ» trống sau lượt hỏi một nhóm → chính nhóm đó
            self.assertEqual(pl['steps'][0]['cha'], [self.DC])
            self.assertEqual(pl['steps'][1]['ds'], [self.JAYZ])

    def test_lech_gioi_de_luong_thuong(self):
        self.mo(self.JB)
        self.assertIsNone(self.plan('Chồng của cô ấy đã thành lập những hãng đĩa nào ?'))   # không có «cô ấy» hợp: luồng thường hỏi lại / xác nhận

    def test_khong_doi_trang_thai_khi_khong_noi(self):
        self.mo(self.BEY)
        before = json.dumps(DLG.state_of(self.cid).get('chuoi_tham_chieu'), sort_keys=True, default=str)
        self.assertIsNone(self.plan('Cô ấy sinh năm nào ?'))   # câu một bước có đại từ: luồng thường, trạng thái thật không bị đụng
        self.assertEqual(json.dumps(DLG.state_of(self.cid).get('chuoi_tham_chieu'), sort_keys=True, default=str), before)

    def test_co_tat_dai_tu(self):
        self.mo(self.BEY)
        old = os.environ.get('CHUOI_DAI_TU')
        os.environ['CHUOI_DAI_TU'] = '0'
        try:
            self.assertIsNone(self.plan('Chồng của cô ấy đã thành lập những hãng đĩa nào ?'))
        finally:
            if old is None:
                os.environ.pop('CHUOI_DAI_TU', None)
            else:
                os.environ['CHUOI_DAI_TU'] = old


    def test_nhieu_cau_mot_tin(self):
        """Tin «Justin Bieber là ai ? Ai sản xuất cho nhóm mà người truyền cảm hứng cho anh ấy từng là thành viên ?» (log live tc-079yyzhe):
        «anh ấy» neo vào tên ở câu trước TRONG CÙNG TIN (QF.PRIOR), dù lượt trước bàn về người khác."""
        from app.core import nested_chain as NC
        self.mo(self.TIM)
        from app.core import nested_chain as NC_
        tok = QF.PRIOR.set((self.JB,))
        try:
            pl = NC_.plan('Ai sản xuất cho nhóm mà người truyền cảm hứng cho anh ấy từng là thành viên ?', self.cid, (self.JB,))
        finally:
            QF.PRIOR.reset(tok)
        self.assertEqual([s['khoa'] for s in pl['steps']], ['truyen_cam_hung', 'thanh_vien'])
        self.assertEqual(pl['steps'][0]['cha'], [self.JB])
        with contextlib.redirect_stdout(io.StringIO()):
            r = NC.run('Justin Bieber là ai ? Ai sản xuất cho nhóm mà người truyền cảm hứng cho anh ấy từng là thành viên ?', self.cid, use_llm=False)
        self.assertIsNotNone(r)
        self.assertEqual(r['chuoi_buoc'][0]['tu'][0]['id'], self.JB)
        self.assertEqual(r['vet']['nhieu_cau']['cau'][0], 'Justin Bieber là ai ?')

    def test_nhieu_cau_beyonce(self):
        """Log live tc-jh5vyuh0: «Beyoncé là ai ? Chồng của cô ấy đã thành lập những hãng đĩa nào ?» – bước ngoài phải chạy trên Jay-Z."""
        from app.core import nested_chain as NC
        with contextlib.redirect_stdout(io.StringIO()):
            r = NC.run('Beyoncé là ai ? Chồng của cô ấy đã thành lập những hãng đĩa nào ?', self.cid, use_llm=False)
        self.assertEqual(r['vet']['nhieu_cau']['cau'], ['Beyoncé là ai ?', 'Chồng của cô ấy đã thành lập những hãng đĩa nào ?'])
        self.assertEqual(r['chuoi_buoc'][0]['tu'][0]['id'], self.BEY)
        self.assertEqual([x['id'] for x in r['chuoi_buoc'][0]['den']], [self.JAYZ])
        self.assertIn('Jay-Z', r['vet']['chuoi_buoc']['cau_ngoai'][0])
        self.assertIn('Chồng của Beyoncé là Jay-Z.', r['tra_loi'])


class DotT(unittest.TestCase):
    """Đợt T: tiêu điểm sau chuỗi (A), bị động / ẩn số theo loại (B), tên trùng trong chuỗi (G), chờ chọn tên + câu chuỗi mới (F), chọn số (H)."""
    BEY, JAYZ = 'en:Q36153', 'en:Q62766'

    def setUp(self):
        self.cid = 'test_T_' + self._testMethodName
        DLG.STATE.pop(self.cid, None)

    def tearDown(self):
        DLG.STATE.pop(self.cid, None)

    def test_A_tieu_diem_sau_chuoi(self):
        from app.core import nested_chain as NC
        with contextlib.redirect_stdout(io.StringIO()):
            r = PL.answer('Hãng đĩa của chồng của Beyoncé là gì?', self.cid, use_llm=False)
        self.assertEqual(r.get('via'), 'chuoi_buoc')
        st = DLG.state_of(self.cid)
        neo = [it['node_id'] for it in st['focus_stack'] if it['nguon'] == 'neo_cau_hoi' and it.get('vai') == 'chu_the']
        self.assertEqual(neo[:1], [self.JAYZ])
        self.assertEqual(st['chu_the_gon'][:1], [self.JAYZ])
        p = NC.parse('Anh ấy sinh năm nào?', self.cid)
        self.assertEqual(p['dai_tu'][0]['ids'], [self.JAYZ])

    def test_B_bi_dong_an_so_theo_loai(self):
        from app.core import nested_chain as NC
        pl = NC.plan('Những nghệ sĩ được Def Jam Recordings ký hợp đồng đã hợp tác với ai?')
        self.assertEqual((pl['steps'][0]['khoa'], pl['steps'][0]['an_so']), ('cong_ty', 'nguon'))
        self.assertTrue(pl['steps'][0]['ds'])
        pl = NC.plan('Ai sản xuất cho hãng đĩa mà Beyoncé ký hợp đồng?')
        self.assertEqual(pl['steps'][0]['an_so'], 'dich')

    def test_G_ten_trung_khong_tu_chon(self):
        from app.core import nested_chain as NC
        self.assertIsNone(NC.plan('Hãng đĩa của nhóm mà Tim từng ở là gì?'))

    def test_F_cho_chon_ten_roi_cau_chuoi_moi(self):
        from app.core import nested_chain as NC
        st = DLG.state_of(self.cid)
        st['cho_slot'] = {'loai': 'ten', 'q': 'Tim sinh năm nào?', 'ung': ['en:Q4235'], 'khung': [], 'o': [], 'ten': None}
        PL.Q_RAW.set('Hãng đĩa của chồng của Beyoncé là gì?')
        with contextlib.redirect_stdout(io.StringIO()):
            r = NC.run('Hãng đĩa của chồng của Beyoncé là gì?', self.cid, use_llm=False)
        self.assertIsNotNone(r)
        self.assertNotIn('cho_slot', DLG.state_of(self.cid))

    def test_H_chon_so(self):
        opts = ['a', 'b', 'c']
        self.assertIsNone(PL.pick_option('Ba anh ấy?', opts))
        self.assertIsNone(PL.pick_option('Có ai khác không', opts))
        self.assertEqual(PL.pick_option('người thứ ba', opts), 'c')
        self.assertEqual(PL.pick_option('số 2', opts), 'b')
        self.assertEqual(PL.pick_option('có', opts), 'a')


if __name__ == '__main__':
    unittest.main()
