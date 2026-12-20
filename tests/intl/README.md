# Bộ kiểm intl và cách sinh lại dữ liệu từ điển

## Tệp ca
- `cases.json`: bộ hồi quy chính.
- `dictionary_cases.json`: 61 câu từ bản soát từ điển (`reports/intl/verify/app_dictionary_review.md` §3). Chạy bằng `python3 tests/intl/run_regression.py --tep dictionary_cases.json`.
- `heldout_bb.json`: bộ giữ ngoài, chấm tay.

Kỳ vọng (`co_mot`, `co_het`, `khong`) lấy từ đồ thị ngày 17/12. Sau mỗi lần nạp thêm trang (ví dụ ~1.000 trang US/UK), soát lại các danh sách `khong`. Dữ liệu mới có thể làm một cạnh ngược thành đúng, và khi đó một câu trả lời đúng sẽ bị chấm trượt.

## Kiểm khung / id đáp án và cổng chặn (17/12)
- Ô kiểm mới của một ca (`kiem`), chấm trên lượt cuối, kiểu cổng VN: `khung` = `[{relation, catalog, type, subject, object, phep, an_so}]` (chỉ ô có ghi được so; `relation` khớp relation hoặc khoá danh mục; giá trị danh sách = một trong các giá trị); `ids` / `ids_co` / `ids_khong` = id nút đáp án (focus_sau của lượt + `dap_an.ids`). `run_regression.py` lưu `vet.khung` (thêm `catalog`) và `vet.dap_an_ids` cho mọi lượt.
- Cổng chặn trước khi khởi động lại 8768: `python3 scripts/cong_hoi_quy_intl.py --cong <cổng app thử>` so với mốc `tests/intl/moc_intl.json` (tạo bằng `--tao-moc`, lần hai `--tao-moc --ra <tệp>` rồi `--moc-lan-hai <tệp>` để đánh dấu ca dao động). Chặn khi ca đạt trong mốc nay trượt / đổi khung / đổi id đáp án; không bao giờ nới mốc; lịch sử ở `lich_su_loi_intl.jsonl`.
- Kiểm thử đơn vị luật intl (nạp app trong tiến trình, Neo4j 7690, không LLM): `python3 -m unittest tests/intl/test_intl_app.py -v`.
- Kho cách nói intl ĐÃ DUYỆT: `python3 scripts/duyet_cach_noi_intl.py` (luật L1–L9 ở đầu script; cần đường hầm vector cho bước phiếu kNN) → `app/data/cach_noi_khoa_intl_duyet.json`, tệp app intl đọc (`role_frame.FILE_CHUA_DUYET`). Chạy lại sau bước 3 dưới đây.

## Sinh lại dữ liệu sau khi nạp lại đồ thị
Mọi bảng dưới đây được sinh từ Neo4j (theo `.env`) và từ bảng luật trong `app/data/nhan_vi_intl.json`. Không bảng nào ghi tay theo tập nút hiện có. Chạy từ gốc repo, đúng thứ tự sau:

1. **Nạp đồ thị**: `intl/build_graph.py` → `intl/load_intl.py` → `intl/prepare_app_graph.py`.
2. **Thuộc tính nút**: `python3 intl/app_attributes.py`. Bước này ghi `app/data/thuoc_tinh.json`, `app/data/gioi_tinh.json` và `tt_*` trong Neo4j.
   - Bước này gọi `intl/attr_labels.py`:
     - tách các nút thể loại trùng nhãn, ghi vào `the_loai` và `_the_loai_tu_dong` của `nhan_vi_intl.json`;
     - chuẩn hoá nghề, nhạc cụ (bỏ mẫu đàn / phần mềm; "giọng hát" thành nghề ca sĩ), quốc tịch ("Anh" → "Vương quốc Anh").
   - Cuối bước, xem dòng `nhãn còn chưa dịch`. Nhãn nào còn tiếng Anh thì thêm vào `nghe.doi` hoặc `nhac_cu` rồi chạy lại.
   - Nếu chỉ sửa bảng luật mà không cần đọc lại Wikidata, chạy `python3 intl/attr_labels.py`. Lệnh này sao lưu vào `backups/attr_labels_*`.
3. **Kho cách nói**: `python3 scripts/add_intl_phrasings.py`, rồi duyệt: `python3 scripts/duyet_cach_noi_intl.py` (ghi kho đã duyệt app intl đọc). Bước này cần đường hầm vector `VEC_REMOTE` (mặc định 127.0.0.1:11437); nếu không có, thêm `--no-vec`.
   - Lệnh sinh lại các câu `tay_intl` / `tay_intl2` trong `app/data/cach_noi_khoa_chua_duyet.json`.
   - Lệnh gắn `linh_vuc=vn` cho câu VN không có nghĩa trên đồ thị (theo loại nút và loại cạnh thực có).
   - Lệnh tính lại `tap_ung_vien` / `phieu` và ghi lớp phủ danh từ `loai_intl` trong `app/data/danh_tu_loai.json`.
4. **Câu gợi ý và cách nói vector**: `python3 scripts/sinh_du_lieu_intl.py`. Lệnh ghi `app/data/cau_mau_intl.json` và `app/data/phrasing_intl.json`.
5. **Thẻ "Điều thú vị"**: `python3 analysis/explore_intl.py`. Lệnh ghi `app/data/kham_pha_intl.json`.
6. Khởi động lại 8768, rồi chạy `run_regression.py` với `cases.json` và `dictionary_cases.json`.

Ứng dụng VN (`APP_DOMAIN` trống) không đọc các phần sau:
- các tệp `*_intl.json`;
- khoá `loai_intl`;
- các câu có `linh_vuc=intl`.

Bảng thay cụm `domain.THAY` cũng chỉ có mục cho `intl`.
