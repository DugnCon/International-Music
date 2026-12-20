"""Intl phrasing rows for the typed-mask bank (app/data/cach_noi_khoa_chua_duyet.json, the only phrasing file read at runtime when
CACH_NOI_CHE_LOAI=1) and the intl overlay of the type nouns (app/data/danh_tu_loai.json → "loai_intl").

Every row this script writes carries  "linh_vuc": "intl"  and every Vietnamese-graph row that has no meaning on the intl graph is
tagged  "linh_vuc": "vn"  (it is kept, never deleted). The loader keeps a row when its linh_vuc is missing or equals DOM.DOMAIN, so the
VN app (APP_DOMAIN unset) reads exactly the rows it read before. All decisions are rules computed from the live graph, not lists of
current node names, so the script is rerun unchanged after a graph reload (e.g. the ~1,000 new US/UK pages):

  1. active keys   = catalog keys (relation_catalog.DANH_MUC) with at least one edge type present in Neo4j; rows of inactive keys are
                     neither tagged nor voted (the hidden-key reply handles them);
  2. VN-only rows  = (a) a row naming a node type the intl graph does not have (BAI_HAT, ALBUM, TIET_MUC, CUOC_THI, GIAI …), unless the
                     key's intl edges carry a work list (property `works`), so "ai sản xuất bài X" still reads SAN_XUAT_CHO.works;
                     (b) a row matching a VN-only sense of its key (VN_SENSE: "trung tâm", "công ty quản lý", "hoà âm phối khí");
  3. key cues      = an intl row of a key with a required cue (CAN) must contain it, and must not contain a forbidden cue (CAM):
                     a lap_hang row without a founding verb ("hãng đĩa riêng của X tên là gì") reads as a signed-to question and is
                     dropped; a cong_ty row with a founding verb is dropped;
  4. near-duplicates across keys: an intl row with cos > 0.97 to a row of another active key is dropped (bi_loai 'va_cham_intl');
  5. tap_ung_vien / phieu: kNN top-10 vote among the active, non-VN rows with the same anchor labels (report only; runtime reads the
     sentences). Needs the vector tunnel (VEC_REMOTE, default http://127.0.0.1:11437); --no-vec skips steps 4–5.

Idempotent: rows with nguon tay_intl / tay_intl2 are rebuilt on every run, VN rows only get / lose the linh_vuc tag.
Run from the repo root:  ~/miniconda3/bin/python3 scripts/add_intl_phrasings.py [--no-vec]
"""
import argparse
import collections as C
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))
os.environ.setdefault('APP_DOMAIN', 'intl')
os.environ.setdefault('VEC_REMOTE', 'http://127.0.0.1:11437')
os.environ.setdefault('VEC', '1')
from app.nlu.role_frame import bo_dau, RE_NHAN  # noqa: E402

BANK = ROOT / 'app' / 'data' / 'cach_noi_khoa_chua_duyet.json'
NOUNS = ROOT / 'app' / 'data' / 'danh_tu_loai.json'
TAGS = ('tay_intl', 'tay_intl2')
LT = {'NGUOI': 'NGUOI', 'NHOM': 'NHOM_NHAC', 'CONG_TY': 'CONG_TY', 'DONG_NHAC': 'DONG_NHAC', 'BAI_HAT': 'BAI_HAT'}
# node type → bank label
LABEL_OF = {'NGUOI': 'NGUOI', 'NHOM_NHAC': 'NHOM', 'CONG_TY': 'CONG_TY', 'DONG_NHAC': 'DONG_NHAC', 'BAI_HAT': 'BAI_HAT', 'ALBUM': 'ALBUM',
            'TIET_MUC': 'TIET_MUC', 'CUOC_THI': 'CUOC_THI', 'GIAI_THUONG': 'GIAI'}

# (câu, phép, chiều, dạng, chi tiết[, loại đáp án])
#   phép: liet_ke / co_khong / dem / giao (hai neo, hỏi phần chung) / chi_tiet_quan_he
#   chiều: xuoi (neo ở nguồn, hỏi đích) / nguoc (neo ở đích, hỏi nguồn) / hai_neo / doi_xung;  dạng: cau_hoi / menh_lenh / khang_dinh_duoi / rut_gon
L, Y, N, G, CT = 'liet_ke', 'co_khong', 'dem', 'giao', 'chi_tiet_quan_he'
X, R, H, S = 'xuoi', 'nguoc', 'hai_neo', 'doi_xung'
Q, M, KD, RG = 'cau_hoi', 'menh_lenh', 'khang_dinh_duoi', 'rut_gon'

# ---- tay_intl: rows of the first intl pass (15/12), kept; the cue rule (CAN / CAM) drops the ones that read as another key
ROWS = {
    # TRUYEN_CAM_HUNG A → B = A chịu ảnh hưởng từ B. xuoi = hỏi nguồn cảm hứng của A; nguoc = hỏi ai chịu ảnh hưởng từ B.
    'truyen_cam_hung': [
        ('[NGUOI] chịu ảnh hưởng từ ai', L, X, Q, None),
        ('ai truyền cảm hứng cho [NGUOI]', L, X, Q, None),
        ('[NGUOI] lấy cảm hứng từ ai', L, X, Q, None),
        ('thần tượng âm nhạc của [NGUOI] là ai', L, X, Q, None),
        ('[NGUOI] chịu ảnh hưởng âm nhạc của những nghệ sĩ nào', L, X, Q, None),
        ('những ai ảnh hưởng đến phong cách của [NGUOI]', L, X, Q, None),
        ('kể tên các nghệ sĩ đã truyền cảm hứng cho [NGUOI]', L, X, M, None),
        ('[NHOM] chịu ảnh hưởng từ ban nhạc nào', L, X, Q, None, 'NHOM_NHAC'),
        ('phong cách của [NGUOI] bị ảnh hưởng bởi ai', L, X, Q, None),
        ('hồi nhỏ [NGUOI] thần tượng ai', L, X, Q, None),
        ('ai là nguồn cảm hứng của [NGUOI]', L, X, Q, None),
        ('[NGUOI] học theo phong cách của ai', L, X, Q, None),
        ('ai được [NHOM] truyền cảm hứng', L, R, Q, None),
        ('[NGUOI] truyền cảm hứng cho những ai', L, R, Q, None),
        ('những nghệ sĩ nào chịu ảnh hưởng từ [NHOM]', L, R, Q, None),
        ('[NHOM] ảnh hưởng đến những ca sĩ nào', L, R, Q, None),
        ('ai coi [NGUOI] là thần tượng', L, R, Q, None),
        ('liệt kê các nghệ sĩ lấy cảm hứng từ [NGUOI]', L, R, M, None),
        ('có bao nhiêu nghệ sĩ chịu ảnh hưởng từ [NHOM]', N, R, Q, None),
        ('[NGUOI] có chịu ảnh hưởng từ [NGUOI_2] không', Y, H, Q, None),
        ('[NGUOI_2] có truyền cảm hứng cho [NGUOI] không', Y, H, Q, None),
        ('[NGUOI] lấy cảm hứng từ [NHOM] đúng không', Y, H, KD, None),
        ('[NGUOI] chịu ảnh hưởng từ [NGUOI_2] à', Y, H, KD, None),
        ('[NGUOI] có coi [NGUOI_2] là thần tượng không', Y, H, Q, None),
        ('[NGUOI] với [NHOM] ai ảnh hưởng ai', CT, H, RG, None),
        ('[NGUOI] chịu ảnh hưởng từ [NGUOI_2] từ năm nào', CT, H, Q, 'nam'),
        ('[NGUOI] chịu ảnh hưởng ai?', L, X, RG, None),
        ('[NHOM] truyền cảm hứng cho ai?', L, R, RG, None),
    ],
    'tranh_chap_hang': [
        ('[NGUOI] có kiện hãng đĩa nào không', Y, X, Q, None),
        ('[NGUOI] tranh chấp với hãng nào', L, X, Q, None),
        ('[NGUOI] có tranh chấp với hãng đĩa nào không', Y, X, Q, None),
        ('[NGUOI] từng kiện hãng thu âm nào', L, X, Q, None),
        ('[NGUOI] có tranh chấp bản quyền với hãng đĩa nào', L, X, Q, None),
        ('[NGUOI] có xung đột hợp đồng với hãng nào', L, X, Q, None),
        ('[NHOM] từng kiện công ty thu âm nào', L, X, Q, None),
        ('[NGUOI] đã đâm đơn kiện label nào', L, X, Q, None),
        ('hãng đĩa nào bị [NGUOI] kiện', L, X, Q, None),
        ('kể tên các hãng đĩa từng tranh chấp với [NGUOI]', L, X, M, None),
        ('[NGUOI] mâu thuẫn với hãng đĩa nào', L, X, Q, None),
        ('[NGUOI] bất đồng với hãng thu âm nào về bản quyền', L, X, Q, None),
        ('[NGUOI] đòi lại quyền sở hữu bản thu âm từ hãng nào', L, X, Q, None),
        ('[NHOM] có lùm xùm với hãng đĩa không', Y, X, Q, None),
        ('[CONG_TY] từng bị nghệ sĩ nào kiện', L, R, Q, None),
        ('[CONG_TY] tranh chấp với những nghệ sĩ nào', L, R, Q, None),
        ('nghệ sĩ nào từng kiện [CONG_TY]', L, R, Q, None),
        ('[CONG_TY] có kiện ca sĩ nào không', Y, R, Q, None),
        ('có bao nhiêu nghệ sĩ tranh chấp với [CONG_TY]', N, R, Q, None),
        ('[NGUOI] có kiện [CONG_TY] không', Y, H, Q, None),
        ('[NGUOI] có tranh chấp với [CONG_TY] không', Y, H, Q, None),
        ('[NGUOI] tranh chấp với [CONG_TY] năm nào', CT, H, Q, 'nam'),
        ('[NGUOI] kiện [CONG_TY] khi nào', CT, H, Q, 'nam'),
        ('[NGUOI] từng kiện [CONG_TY] đúng không', Y, H, KD, None),
        ('vụ kiện giữa [NGUOI] và [CONG_TY] là gì', CT, H, Q, None),
        ('[NGUOI] với [CONG_TY] có lùm xùm gì', CT, H, RG, None),
        ('[NGUOI] tranh chấp hợp đồng với [CONG_TY] à', Y, H, KD, None),
        ('[NGUOI] kiện hãng đĩa à?', Y, X, RG, None),
    ],
    'tach_nhom_solo': [
        ('[NGUOI] rời nhóm đi solo khi nào', CT, X, Q, 'nam'),
        ('[NGUOI] tách khỏi nhóm nào để hát solo', L, X, Q, None),
        ('[NGUOI] rời nhóm nào để hoạt động solo', L, X, Q, None),
        ('trước khi solo [NGUOI] hát trong nhóm nào', L, X, Q, None),
        ('[NGUOI] bắt đầu sự nghiệp solo sau khi rời nhóm nào', L, X, Q, None),
        ('[NGUOI] tách nhóm năm nào', CT, X, Q, 'nam'),
        ('[NGUOI] có tách nhóm đi solo không', Y, X, Q, None),
        ('[NGUOI] solo từ năm nào', CT, X, Q, 'nam'),
        ('[NGUOI] rời ban nhạc nào để phát triển sự nghiệp riêng', L, X, Q, None),
        ('[NGUOI] ra hát riêng sau khi rời nhóm nào', L, X, Q, None),
        ('thành viên nào của [NHOM] tách nhóm đi solo', L, R, Q, None),
        ('ai đã rời [NHOM] để hát solo', L, R, Q, None),
        ('những ai tách khỏi [NHOM] để hoạt động solo', L, R, Q, None),
        ('[NHOM] có thành viên nào ra solo không', Y, R, Q, None),
        ('kể tên các thành viên [NHOM] đã đi solo', L, R, M, None),
        ('có bao nhiêu thành viên rời [NHOM] để solo', N, R, Q, None),
        ('liệt kê các thành viên đã tách khỏi [NHOM] để hát riêng', L, R, M, None),
        ('thành viên nào của [NHOM] lập nghiệp solo', L, R, Q, None),
        ('[NHOM] mất thành viên nào vì đi solo', L, R, Q, None),
        ('[NGUOI] có rời [NHOM] để hát solo không', Y, H, Q, None),
        ('[NGUOI] tách khỏi [NHOM] năm nào', CT, H, Q, 'nam'),
        ('[NGUOI] rời [NHOM] khi nào', CT, H, Q, 'nam'),
        ('[NGUOI] rời [NHOM] đi solo đúng không', Y, H, KD, None),
        ('[NGUOI] tách [NHOM] à', Y, H, KD, None),
        ('[NGUOI] với [NHOM] tách nhóm khi nào', CT, H, RG, 'nam'),
        ('vì sao [NGUOI] rời [NHOM] để đi solo', CT, H, Q, None),
        ('[NGUOI] ra solo sau khi rời [NHOM] phải không', Y, H, KD, None),
        ('[NHOM] ai đi solo?', L, R, RG, None),
    ],
    'lap_hang': [
        ('[NGUOI] lập hãng đĩa nào', L, X, Q, None),
        ('[NGUOI] thành lập hãng thu âm nào', L, X, Q, None),
        ('[NGUOI] sáng lập label nào', L, X, Q, None),
        ('[NGUOI] có hãng đĩa riêng không', Y, X, Q, None),
        ('hãng đĩa riêng của [NGUOI] tên là gì', L, X, Q, None),
        ('[NGUOI] mở công ty thu âm nào', L, X, Q, None),
        ('[NHOM] có tự lập hãng đĩa không', Y, X, Q, None),
        ('kể tên các hãng đĩa do [NGUOI] thành lập', L, X, M, None),
        ('[NGUOI] làm chủ hãng đĩa nào', L, X, Q, None),
        ('[NGUOI] lập hãng đĩa năm nào', CT, X, Q, 'nam'),
        ('[NGUOI] tự thành lập hãng thu âm riêng khi nào', CT, X, Q, 'nam'),
        ('[NGUOI] đồng sáng lập hãng đĩa nào', L, X, Q, None),
        ('label riêng do [NGUOI] lập là gì', L, X, Q, None),
        ('[NGUOI] có bao nhiêu hãng đĩa riêng', N, X, Q, None),
        ('ai thành lập [CONG_TY]', L, R, Q, None),
        ('[CONG_TY] do ai sáng lập', L, R, Q, None),
        ('người sáng lập [CONG_TY] là ai', L, R, Q, None),
        ('[CONG_TY] được thành lập bởi nghệ sĩ nào', L, R, Q, None),
        ('nghệ sĩ nào đứng sau việc lập [CONG_TY]', L, R, Q, None),
        ('[CONG_TY] là hãng đĩa của ai', L, R, Q, None),
        ('ai là chủ của [CONG_TY]', L, R, Q, None),
        ('[NGUOI] có phải người sáng lập [CONG_TY] không', Y, H, Q, None),
        ('[NGUOI] lập [CONG_TY] năm nào', CT, H, Q, 'nam'),
        ('[NGUOI] thành lập [CONG_TY] khi nào', CT, H, Q, 'nam'),
        ('[CONG_TY] do [NGUOI] lập à', Y, H, KD, None),
        ('[NGUOI] sáng lập [CONG_TY] đúng không', Y, H, KD, None),
        ('[NGUOI] lập hãng đĩa à?', Y, X, RG, None),
        ('cho mình biết hãng thu âm mà [NGUOI] sáng lập', L, X, M, None),
    ],
    # đồ thị quốc tế dùng TRUC_THUOC cho "ký với hãng đĩa / hãng thu âm", SAN_XUAT_CHO producer → ca sĩ
    'cong_ty': [
        ('[NGUOI] ký với hãng đĩa nào', L, X, Q, None),
        ('[NGUOI] thuộc hãng thu âm nào', L, X, Q, None),
        ('[NGUOI] ký hợp đồng thu âm với hãng nào', L, X, Q, None),
        ('[NHOM] ký với hãng đĩa nào', L, X, Q, None),
        ('hãng thu âm [CONG_TY] ký với những ca sĩ nào', L, R, Q, None),
        ('[NGUOI] có ký với [CONG_TY] không', Y, H, Q, None),
        ('[NGUOI] ký với [CONG_TY] năm nào', CT, H, Q, 'nam'),
    ],
    'san_xuat': [
        ('ai sản xuất cho [NGUOI]', L, R, Q, None),
        ('nhà sản xuất của [NGUOI] là ai', L, R, Q, None),
        ('[NGUOI] làm việc với những producer nào', L, R, Q, None),
        ('producer nào sản xuất cho [NGUOI]', L, R, Q, None),
        ('[NGUOI] sản xuất cho ca sĩ nào', L, X, Q, None),
        ('ai là producer của [NHOM]', L, R, Q, None),
        ('kể tên các nhà sản xuất từng làm việc với [NGUOI]', L, R, M, None),
    ],
}

# ---- tay_intl2 (17/12, reports/intl/verify/app_dictionary_review.md §2A): both directions of the 9 intl relations + loanwords
ROWS2 = {
    'truyen_cam_hung': [
        # nguoc: neo là NGUỒN cảm hứng (chủ ngữ của "ảnh hưởng đến / tới / lên", "là idol của") → hỏi người chịu ảnh hưởng
        ('[NGUOI] ảnh hưởng đến những ai', L, R, Q, None),
        ('[NGUOI] ảnh hưởng tới những nghệ sĩ nào', L, R, Q, None),
        ('[NGUOI] có ảnh hưởng lên những ai', L, R, Q, None),
        ('[NHOM] ảnh hưởng tới ai', L, R, Q, None),
        ('[NGUOI] ảnh hưởng đến bao nhiêu nghệ sĩ', N, R, Q, None),
        ('[NGUOI] truyền cảm hứng cho bao nhiêu nghệ sĩ', N, R, Q, None),
        ('có bao nhiêu nghệ sĩ lấy [NGUOI] làm hình mẫu', N, R, Q, None),
        ('[NHOM] được bao nhiêu nghệ sĩ lấy cảm hứng', N, R, Q, None),
        ('[NGUOI] là idol của những ai', L, R, Q, None),
        ('ai là fan của [NGUOI]', L, R, Q, None),
        ('những ai chịu influence từ [NGUOI]', L, R, Q, None),
        # xuoi: neo là người CHỊU ảnh hưởng → hỏi nguồn
        ('[NGUOI] chịu ảnh hưởng từ bao nhiêu nghệ sĩ', N, X, Q, None),
        ('[NHOM] chịu ảnh hưởng từ bao nhiêu nghệ sĩ', N, X, Q, None),
        ('idol của [NGUOI] là ai', L, X, Q, None),
        ('[NGUOI] là fan của ai', L, X, Q, None),
        ('[NGUOI] bị influence bởi ai', L, X, Q, None),
        ('influence của [NGUOI] là những ai', L, X, Q, None),
        ('[NGUOI] hâm mộ nghệ sĩ nào', L, X, Q, None),
        ('[NGUOI] ngưỡng mộ những nghệ sĩ nào', L, X, Q, None),
        # hai neo
        ('ai chịu ảnh hưởng từ cả [NGUOI] và [NGUOI_2]', G, R, Q, None, 'NGUOI'),
        ('[NGUOI] và [NGUOI_2] cùng chịu ảnh hưởng từ ai', G, X, Q, None, 'NGUOI'),
        ('[NGUOI] có phải nguồn cảm hứng của [NGUOI_2] không', Y, H, Q, None),
        ('[NGUOI] có phải idol của [NGUOI_2] không', Y, H, Q, None),
    ],
    'cong_ty': [
        ('label của [NGUOI] là gì', L, X, Q, None),
        ('[NGUOI] ký với label nào', L, X, Q, None),
        ('hãng đĩa của [NGUOI] là gì', L, X, Q, None),
        ('[NGUOI] có những hãng đĩa nào', L, X, Q, None),
        ('[NGUOI] từng thuộc bao nhiêu hãng đĩa', N, X, Q, None),
        ('[NGUOI] chuyển sang hãng nào', L, X, Q, None),
        ('[NGUOI] rời hãng đĩa nào', L, X, Q, None),
        ('[NGUOI] signed với label nào', L, X, Q, None),
        ('[NGUOI] đầu quân cho hãng đĩa nào', L, X, Q, None),
        ('[NHOM] được hãng nào ký hợp đồng', L, X, Q, None),
        ('label của [NHOM] là gì', L, X, Q, None),
        ('label [CONG_TY] có những nghệ sĩ nào', L, R, Q, None),
        ('[CONG_TY] có bao nhiêu nghệ sĩ', N, R, Q, None),
        ('những ban nhạc nào ký với [CONG_TY]', L, R, Q, None, 'NHOM_NHAC'),
        ('[CONG_TY] đã ký hợp đồng với những ai', L, R, Q, None),
        ('[NGUOI] signed với [CONG_TY] năm nào', CT, H, Q, 'nam'),
        ('[NGUOI] có phải nghệ sĩ của label [CONG_TY] không', Y, H, Q, None),
    ],
    'lap_hang': [
        ('[NGUOI] mở label riêng tên gì', L, X, Q, None),
        ('[NGUOI] thành lập những hãng đĩa nào', L, X, Q, None),
        ('[NGUOI] là founder của label nào', L, X, Q, None),
        ('[NGUOI] có tự lập hãng đĩa riêng không', Y, X, Q, None),
        ('ai thành lập hãng [CONG_TY]', L, R, Q, None),
        ('[CONG_TY] được ai lập ra', L, R, Q, None),
        ('ai là người sáng lập hãng [CONG_TY]', L, R, Q, None),
        ('người sáng lập label [CONG_TY] là ai', L, R, Q, None),
        ('ai sáng lập hãng đĩa [CONG_TY]', L, R, Q, None),
        ('founder của [CONG_TY] là ai', L, R, Q, None),
        ('[NGUOI] đồng sáng lập [CONG_TY] năm nào', CT, H, Q, 'nam'),
    ],
    'san_xuat': [
        ('ai produce cho [NGUOI]', L, R, Q, None),
        ('ai làm beat cho [NGUOI]', L, R, Q, None),
        ('producer của [NGUOI] là ai', L, R, Q, None),
        ('ai là beatmaker của [NGUOI]', L, R, Q, None),
        ('[NGUOI] có bao nhiêu producer', N, R, Q, None),
        ('có bao nhiêu nhà sản xuất làm việc với [NGUOI]', N, R, Q, None),
        ('[NGUOI] là producer của những ai', L, X, Q, None),
        ('[NGUOI] là producer của những ban nhạc nào', L, X, Q, None, 'NHOM_NHAC'),
        ('[NGUOI] produce cho những ca sĩ nào', L, X, Q, None),
        ('[NGUOI] làm beat cho ai', L, X, Q, None),
        ('[NGUOI] đã sản xuất cho bao nhiêu nghệ sĩ', N, X, Q, None),
        ('[NGUOI] có produce cho [NGUOI_2] không', Y, H, Q, None),
        ('[NGUOI] có phải producer của [NHOM] không', Y, H, Q, None),
    ],
    'viet_cho': [
        ('[NGUOI] là songwriter cho những ai', L, X, Q, None),
        ('[NGUOI] viết hit cho ca sĩ nào', L, X, Q, None),
        ('[NGUOI] viết lời cho những ai', L, X, Q, None),
        ('[NGUOI] viết bài cho bao nhiêu ca sĩ', N, X, Q, None),
        ('[NGUOI] sáng tác cho những ban nhạc nào', L, X, Q, None, 'NHOM_NHAC'),
        ('có bao nhiêu nhạc sĩ viết bài cho [NGUOI]', N, R, Q, None),
        ('ai là nhà soạn nhạc cho [NGUOI]', L, R, Q, None),
        ('songwriter của [NGUOI] là ai', L, R, Q, None),
        ('ai viết hit cho [NGUOI]', L, R, Q, None),
        ('ai viết bài cho [NHOM]', L, R, Q, None),
        ('[NGUOI] có phải songwriter của [NGUOI_2] không', Y, H, Q, None),
    ],
    'thanh_vien': [
        ('[NGUOI] hát chính cho ban nhạc nào', L, X, Q, None),
        ('[NGUOI] là frontman của nhóm nào', L, X, Q, None),
        ('[NGUOI] là giọng ca chính của ban nhạc nào', L, X, Q, None),
        ('[NGUOI] chơi guitar cho ban nhạc nào', L, X, Q, None),
        ('[NGUOI] từng ở trong những ban nhạc nào', L, X, Q, None),
        ('đội hình của [NHOM] gồm những ai', L, R, Q, None),
        ('line-up của [NHOM] là ai', L, R, Q, None),
        ('tay guitar của [NHOM] là ai', L, R, Q, None),
        ('tay trống của [NHOM] là ai', L, R, Q, None),
        ('ai là giọng ca chính của [NHOM]', L, R, Q, None),
        ('frontman của [NHOM] là ai', L, R, Q, None),
        ('thành viên sáng lập của [NHOM] là ai', L, R, Q, None),
        ('cựu thành viên của [NHOM] gồm những ai', L, R, Q, None),
        ('[NHOM] có mấy thành viên', N, R, Q, None),
    ],
    'tach_nhom_solo': [
        ('[NGUOI] debut solo năm nào', CT, X, Q, 'nam'),
        ('[NGUOI] bắt đầu solo career khi nào', CT, X, Q, 'nam'),
        ('[NGUOI] ra riêng sau khi rời nhóm nào', L, X, Q, None),
        ('thành viên nào của [NHOM] đã debut solo', L, R, Q, None),
        ('[NHOM] có ai đi solo không', Y, R, Q, None),
        ('[NGUOI] tách [NHOM] năm nào', CT, H, Q, 'nam'),
        ('[NGUOI] rời [NHOM] để solo năm nào', CT, H, Q, 'nam'),
    ],
    'tranh_chap_hang': [
        ('[NGUOI] sue hãng nào', L, X, Q, None),
        ('[NGUOI] đòi lại master từ hãng nào', L, X, Q, None),
        ('[NGUOI] tranh chấp masters với hãng nào', L, X, Q, None),
        ('[NGUOI] có lùm xùm với hãng nào', L, X, Q, None),
        ('[NGUOI] có kiện cáo gì với hãng đĩa không', Y, X, Q, None),
        ('[CONG_TY] bị bao nhiêu nghệ sĩ kiện', N, R, Q, None),
        ('[NGUOI] sue [CONG_TY] năm nào', CT, H, Q, 'nam'),
    ],
    'dong_nhac': [
        ('[NHOM] chơi thể loại gì', L, X, Q, None),
        ('[NHOM] chơi nhạc gì', L, X, Q, None),
        ('genre của [NGUOI] là gì', L, X, Q, None),
        ('genre của [NHOM] là gì', L, X, Q, None),
        ('[NGUOI] thuộc genre nào', L, X, Q, None),
        ('những ban nhạc [DONG_NHAC] nào', L, R, Q, None, 'NHOM_NHAC'),
        ('ban nhạc nào chơi [DONG_NHAC]', L, R, Q, None, 'NHOM_NHAC'),
        ('có bao nhiêu nghệ sĩ [DONG_NHAC]', N, R, Q, None),
        ('[NHOM] có chơi [DONG_NHAC] không', Y, H, Q, None),
    ],
    # loanwords collab / feat: HOP_TAC (đối xứng)
    'hop_tac': [
        ('[NGUOI] có collab với [NGUOI_2] không', Y, H, Q, None),
        ('[NGUOI] và [NGUOI_2] có featuring với nhau không', Y, H, Q, None),
        ('[NGUOI] đã collab với những ai', L, S, Q, None),
        ('[NGUOI] từng feat với ai', L, S, Q, None),
        ('ai từng feat cùng [NGUOI]', L, S, Q, None),
    ],
    # loanword cover: hát lại bài của người khác = trình bày; khoá ẩn trên đồ thị quốc tế → câu báo thiếu dữ liệu
    'trinh_bay': [
        ('[NGUOI] cover bài của ai', L, X, Q, None, 'NGUOI'),
        ('ai cover bài của [NGUOI]', L, R, Q, None, 'NGUOI'),
        ('[NGUOI] đã cover những bài hát nào', L, X, Q, None, 'BAI_HAT'),
        ('[NGUOI] có cover bài của [NGUOI_2] không', Y, H, Q, None),
    ],
}

# loại hai đầu (nguồn, đích) của mỗi khoá – để điền cap_loai / loai_dap_an
ENDS = {'truyen_cam_hung': ('NGUOI', 'NGUOI'), 'tranh_chap_hang': ('NGUOI', 'CONG_TY'), 'tach_nhom_solo': ('NGUOI', 'NHOM_NHAC'),
        'lap_hang': ('NGUOI', 'CONG_TY'), 'cong_ty': ('NGUOI', 'CONG_TY'), 'san_xuat': ('NGUOI', 'NGUOI'),
        'viet_cho': ('NGUOI', 'NGUOI'), 'thanh_vien': ('NGUOI', 'NHOM_NHAC'), 'dong_nhac': ('NGUOI', 'DONG_NHAC'),
        'hop_tac': ('NGUOI', 'NGUOI'), 'trinh_bay': ('NGUOI', 'BAI_HAT')}

# required (CAN) / forbidden (CAM) cue of an intl row, per key: a row must say its key's own meaning, not the neighbour's
# "hãng đĩa / label riêng" = the artist's own label (founded), not the label they signed to
_LAP = r'lập|sáng lập|thành lập|founder|mở (?:label|hãng|công ty)|làm chủ|là chủ|đứng sau|(?:hãng|label|hãng đĩa|hãng thu âm) riêng'
CAN = {'lap_hang': _LAP}
CAM = {'cong_ty': _LAP, 'tranh_chap_hang': _LAP}
# VN-only senses of a key (the intl graph has record labels, not management companies / "trung tâm"; SAN_XUAT_CHO is producing,
# not arranging): rows matching them are tagged linh_vuc = vn
VN_SENSE = {'cong_ty': r'trung tâm|quản lý', 'san_xuat': r'hòa âm|hoà âm|phối khí'}
GAN_TRUNG, KNN_K = 0.97, 10


def graph_facts():
    """edge types (→ whether they carry a work list) and node types of the live intl graph."""
    from common import neo4j_driver
    d = neo4j_driver()
    with d.session() as s:
        et = {r['t']: r['w'] for r in s.run('MATCH ()-[r]->() RETURN type(r) AS t, '
                                            'sum(CASE WHEN r.works IS NULL THEN 0 ELSE 1 END) > 0 AS w')}
        nt = {r['t'] for r in s.run('MATCH (n:Entity) RETURN DISTINCT n.type AS t')}
    d.close()
    return et, nt


def labels(cau):
    return [m.group(1) for m in RE_NHAN.finditer(cau)]


def row(key, cau, phep, chieu, dang, chi_tiet, ans=None, tag='tay_intl'):
    types = [LT[x] for x in labels(cau)]
    src, dst = ENDS[key]
    if chieu == H:
        cap = types[:2]
    elif chieu == G:
        cap = [types[0], types[0]]
    elif chieu in (X, S):              # neo ở nguồn, hỏi đích
        cap = [types[0], dst]
    else:                              # neo ở đích, hỏi nguồn
        cap = [src, types[0]]
    if ans == 'NHOM_NHAC':             # câu hỏi "ban nhạc nào": đầu được hỏi là nhóm
        cap = [cap[0], 'NHOM_NHAC'] if chieu in (X, S) else ['NHOM_NHAC', cap[1]]
    if ans is None:
        ans = ('NAM' if chi_tiet == 'nam' else 'CO_KHONG' if phep == Y else 'QUAN_HE' if phep == CT else
               cap[1] if chieu in (X, S) else cap[0])
    r = {'cau': cau, 'khoa': key, 'cap_loai': cap, 'loai_dap_an': ans, 'phep': phep, 'chieu': chieu, 'so_neo': len(types),
         'nguon': tag, 'dang': dang, 'linh_vuc': 'intl', 'tap_ung_vien': [key], 'cau_khong_dau': bo_dau(cau)}
    if chi_tiet:
        r['chi_tiet'] = chi_tiet
    return r


def bad(r):
    """reason an intl row is not kept (None = keep): unknown label, too short / long, repeated word, key cue rules."""
    s, k = r['cau'], r['khoa']
    if any(l not in LT for l in labels(s)):
        return 'sai_loai'
    words = [w for w in RE_NHAN.sub(' ', s).split() if re.fullmatch(r'[\w-]+\??', w)]
    if len(words) < 2 or len(words) > 18:
        return 'do_dai'
    low = [w.lower() for w in RE_NHAN.sub(' NHAN ', s).split()]
    if any(low[i] == low[i + 1] for i in range(len(low) - 1)):
        return 'lap_tu'
    if k in CAN and not re.search(CAN[k], s, re.I):
        return 'thieu_dau_hieu_khoa'
    if k in CAM and re.search(CAM[k], s, re.I):
        return 'dau_hieu_khoa_khac'
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-vec', action='store_true', help='skip the near-duplicate / kNN steps (no vector tunnel)')
    a = ap.parse_args()
    from app.nlu import relation_catalog as RC
    et, nt = graph_facts()
    active = {e['khoa'] for e in RC.DANH_MUC if set(e['loai_canh']) & set(et)}
    works = {e['khoa'] for e in RC.DANH_MUC if any(et.get(t) for t in e['loai_canh'])}
    absent = {lab for t, lab in LABEL_OF.items() if t not in nt}
    print('khoá có cạnh:', sorted(active), '| khoá có danh sách tác phẩm trên cạnh:', sorted(works))
    print('nhãn không có loại nút trên đồ thị:', sorted(absent))

    bank = json.loads(BANK.read_text(encoding='utf-8'))
    drop, n_vn = [], C.Counter()
    # 1. VN rows: tag the ones with no intl meaning (rule 2); untag the rest (idempotent)
    for k, rows in bank['khoa'].items():
        for r in rows:
            if r.get('nguon') in TAGS:
                continue
            r.pop('linh_vuc', None)
            ls = {re.sub(r'_2$', '', x) for x in labels(r['cau'])} | {r.get('loai_dap_an')}
            no_type = bool(ls & absent) and k not in works
            if k in active and (no_type or (k in VN_SENSE and re.search(VN_SENSE[k], r['cau'], re.I))):
                r['linh_vuc'] = 'vn'
                n_vn[k] += 1
    # 2. intl rows rebuilt
    new_rows = C.defaultdict(list)
    for tag, table in (('tay_intl', ROWS), ('tay_intl2', ROWS2)):
        for k, rows in table.items():
            for x in rows:
                cau, phep, chieu, dang, ct = x[:5]
                r = row(k, cau, phep, chieu, dang, ct, x[5] if len(x) > 5 else None, tag)
                why = bad(r)
                if why:
                    drop.append({'cau': cau, 'khoa': k, 'nguon': tag, 'ly_do': why})
                else:
                    new_rows[k].append(r)
    for k in set(new_rows) | {k for k, rows in bank['khoa'].items() if any(r.get('nguon') in TAGS for r in rows)}:
        old = [r for r in bank['khoa'].get(k, []) if r.get('nguon') not in TAGS]
        seen = {r['cau'] for r in old}
        add, s2 = [], set()
        for r in new_rows.get(k, []):
            if r['cau'] in seen or r['cau'] in s2:
                drop.append({'cau': r['cau'], 'khoa': k, 'nguon': r['nguon'], 'ly_do': 'trung_cau_san_co'})
                continue
            s2.add(r['cau'])
            add.append(r)
        bank['khoa'][k] = old + add
    # 3. near-duplicates across active keys + kNN vote (needs the vector tunnel)
    if not a.no_vec:
        from app.nlu import role_frame as RF
        from app.retrieval.vector_client import cos
        live = [r for k in sorted(active) for r in bank['khoa'].get(k, []) if r.get('linh_vuc') != 'vn']
        texts = [RF.nhan_runtime(r['cau']) for r in live]
        vs = RF._embed_many(texts)
        if not vs:
            raise SystemExit('Không nhúng được (đường hầm vector VEC_REMOTE?) – chạy lại với --no-vec để bỏ bước này')
        grp = C.defaultdict(list)
        for i, t in enumerate(texts):
            grp[tuple(sorted(re.sub(r'_2$', '', x) for x in labels(t)))].append(i)
        gone = set()
        for sig, idx in grp.items():
            keys = sorted({live[i]['khoa'] for i in idx})
            for i in idx:
                r = live[i]
                if r.get('nguon') not in TAGS:
                    continue
                twin = max(((cos(vs[i], vs[j]), j) for j in idx if live[j]['khoa'] != r['khoa'] and j not in gone), default=(0, None))
                if twin[0] > GAN_TRUNG:
                    gone.add(i)
                    drop.append({'cau': r['cau'], 'khoa': r['khoa'], 'nguon': r['nguon'], 'ly_do': 'va_cham_intl',
                                 'gan_voi': live[twin[1]]['cau'], 'khoa_kia': live[twin[1]]['khoa'], 'cos': round(twin[0], 3)})
                    continue
                r['tap_ung_vien'] = keys
                nb = sorted((j for j in idx if j != i and texts[j] != texts[i]), key=lambda j: -cos(vs[i], vs[j]))[:KNN_K]
                r['phieu'] = dict(C.Counter(live[j]['khoa'] for j in nb).most_common())
        gone_ids = {id(live[i]) for i in gone}
        for k in bank['khoa']:
            bank['khoa'][k] = [r for r in bank['khoa'][k] if id(r) not in gone_ids]
        lean = sorted(((r['khoa'], r['cau'], r['phieu']) for k in active for r in bank['khoa'].get(k, [])
                       if r.get('nguon') in TAGS and r.get('phieu') and max(r['phieu'], key=r['phieu'].get) != r['khoa']),
                      key=lambda x: x[0])
        print(f'kNN: {len(lean)} câu intl có láng giềng nghiêng về khoá khác (chỉ báo cáo):')
        for x in lean:
            print('   ', x)
    bank['bi_loai'] = [d for d in bank.get('bi_loai', []) if d.get('nguon') not in TAGS] + drop
    bank['so_cau'] = {k: len(v) for k, v in bank['khoa'].items()}
    bank['so_cau_intl'] = {k: sum(1 for r in v if r.get('linh_vuc') != 'vn') for k, v in bank['khoa'].items() if k in active}
    bank['ghi_chu_intl'] = (
        'Đồ thị quốc tế (sinh bằng scripts/add_intl_phrasings.py, chạy lại sau mỗi lần nạp đồ thị): câu viết tay nguon=tay_intl (15/12) và '
        'tay_intl2 (17/12, đủ hai chiều cho 9 quan hệ + từ mượn idol / producer / label / collab / feat / cover), linh_vuc=intl. Câu VN '
        'không có nghĩa trên đồ thị quốc tế (loại nút không có, nghĩa "trung tâm / công ty quản lý / hoà âm phối khí") gắn linh_vuc=vn, '
        'không xoá. Bộ nạp giữ câu khi linh_vuc trống hoặc bằng APP_DOMAIN. Câu lap_hang phải có động từ lập / sáng lập / mở / chủ; câu '
        'cong_ty không được có (bi_loai ly_do thieu_dau_hieu_khoa / dau_hieu_khoa_khac); câu intl gần trùng (cos > 0,97) câu khoá khác bị bỏ.')
    BANK.write_text(json.dumps(bank, ensure_ascii=False, indent=1), encoding='utf-8')
    print('VN-only gắn nhãn:', dict(n_vn))
    print('intl giữ:', {k: sum(1 for r in v if r.get('nguon') in TAGS) for k, v in bank['khoa'].items() if any(r.get('nguon') in TAGS for r in v)})
    print('bỏ:', dict(C.Counter(d['ly_do'] for d in drop)))
    for d in drop:
        print('   -', d['khoa'], '|', d['cau'], '|', d['ly_do'], d.get('gan_voi', ''))
    nouns_overlay()


# ---- type nouns: intl overlay (type_nouns.py merges "loai_intl" when APP_DOMAIN=intl; the VN list "loai" is not touched)
NOUNS_INTL = {
    'ghi_chu': 'Danh từ chỉ loại riêng cho đồ thị quốc tế (APP_DOMAIN=intl): "them" cộng vào "loai", "bo" bỏ khỏi "loai". '
               'Lĩnh vực vn đọc nguyên "loai". Sinh bằng scripts/add_intl_phrasings.py.',
    'them': {'NGUOI': ['DJ', 'disc jockey', 'nhà soạn nhạc', 'nhạc sĩ sáng tác', 'ca sĩ kiêm sáng tác', 'songwriter', 'singer',
                       'nghệ sĩ guitar', 'tay guitar', 'tay bass', 'tay trống', 'frontman', 'giọng ca chính', 'beatmaker'],
             'NHOM_NHAC': ['bộ đôi', 'duo', 'bộ ba', 'trio', 'ban nhạc rock', 'nhóm nhạc rock', 'band', 'boy band', 'girl group'],
             'CONG_TY': ['record label', 'nhãn thu âm', 'hãng đĩa thu âm', 'imprint']},
    'bo': {'CONG_TY': ['trung tâm']},
}


def nouns_overlay():
    nouns = json.loads(NOUNS.read_text(encoding='utf-8'))
    base = {t: set(ws) for t, ws in nouns['loai'].items()}
    ov = {'ghi_chu': NOUNS_INTL['ghi_chu'],
          'them': {t: [w for w in ws if w not in base.get(t, set())] for t, ws in NOUNS_INTL['them'].items()},
          'bo': NOUNS_INTL['bo']}
    nouns['loai_intl'] = ov
    NOUNS.write_text(json.dumps(nouns, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('loai_intl them:', {t: len(ws) for t, ws in ov['them'].items()}, 'bo:', ov['bo'])


if __name__ == '__main__':
    main()
