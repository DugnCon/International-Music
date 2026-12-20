# Mạng lưới nhạc sĩ và ca sĩ quốc tế

Đồ thị tri thức về nghệ sĩ âm nhạc quốc tế, dựng từ **Wikipedia tiếng Anh** và **Wikidata**, kèm một **ứng dụng hỏi đáp tiếng Việt**
có suy luận nhiều bước (multi-hop) trên đồ thị.

- **17.209 nút**: người (ca sĩ, nhạc sĩ, nhà sản xuất), nhóm nhạc, hãng đĩa, dòng nhạc.
- **81.491 cạnh**, **11 loại quan hệ**. Mỗi quan hệ lấy từ văn bản đều giữ câu gốc và trang Wikipedia làm bằng chứng.
- Ứng dụng: chân dung một nghệ sĩ, hỏi đáp có giải đại từ và câu nhiều ý, chuỗi suy luận tới 4 bước, khối "Suy luận" hiện từng bước
  đi trên đồ thị, tab Nguồn dẫn về Wikipedia, trang toàn mạng (thế giới nhỏ, cộng đồng, PageRank).

---

## 1. Cấu trúc repo

| Thư mục | Nội dung |
|---|---|
| `intl/` | Luồng dữ liệu: tải trang, nhận diện thực thể, trích quan hệ ba tầng, dựng đồ thị, hậu kiểm, chấm điểm |
| `app/` | Ứng dụng web (FastAPI + giao diện HTML): hiểu câu hỏi, truy vấn Neo4j, tra đoạn văn, ghép câu trả lời |
| `app/data/` | Dữ liệu đã tính sẵn cho ứng dụng: thuộc tính nghệ sĩ, chỉ số mạng, mô tả cộng đồng, nhãn tiếng Việt |
| `src/` | Kết nối Neo4j (`common.py`), nạp đồ thị (`load_neo4j.py`) |
| `analysis/` | Phân tích mạng (thế giới nhỏ, cộng đồng, PageRank) |
| `scripts/` | Sinh dữ liệu phụ cho ứng dụng (tên khác, giới tính, cách nói), cổng hồi quy, dịch vụ vector `vec_vast.py` |
| `tests/intl/` | Kiểm thử ứng dụng |
| `release/du_lieu_intl_v4.tar.xz` | Gói dữ liệu để chạy ứng dụng: đồ thị cuối, bản dịch câu bằng chứng, bộ câu vàng, kho đoạn văn |
| `release/du_lieu_dung_lai_intl_v4.tar.xz` | Gói đầu vào để dựng lại đồ thị: trang Wikipedia đã tải, kho câu, kết quả ba tầng trích xuất, bộ đệm thực thể |

## 2. Dữ liệu

Giải nén ở gốc repo (gói thứ hai chỉ cần khi dựng lại đồ thị, xem mục 4):

```bash
tar -xJf release/du_lieu_intl_v4.tar.xz
tar -xJf release/du_lieu_dung_lai_intl_v4.tar.xz      # tuỳ chọn
```

| File | Nội dung |
|---|---|
| `data/graph/nodes.csv` | Danh sách nút |
| `data/graph/edges.jsonl` | Danh sách cạnh, mỗi dòng một cạnh |
| `data/graph/filters.json` | Các bộ lọc đã bật khi dựng đồ thị và số cạnh mỗi bộ lọc tác động |
| `data/graph/sua_canh_cuoi.json` | Nhật ký các cạnh được sửa ở bước hậu kiểm cuối |
| `data/intl/dich/` | Bản dịch tiếng Việt của câu bằng chứng (ứng dụng dùng khi trích dẫn) |
| `data/intl/gold/` | Bộ câu vàng do người gán nhãn: tập dev, test và tập độc lập |
| `app/data/doan_van_intl.jsonl`, `app/data/chi_muc*/doan.jsonl` | Kho đoạn văn tiếng Anh cho bước tra đoạn văn và tiểu sử |
| `app/data/doan_van.jsonl` | Bảng văn bản tiếng Việt dùng để thống kê từ thông dụng khi nhận tên trong câu hỏi |

### 2.1. Nút (`nodes.csv`)

| Cột | Ý nghĩa |
|---|---|
| `node_id` | Mã nút, dạng `en:Q<wikidata>` (ví dụ `en:Q2831` là Michael Jackson) |
| `name` | Tên tiếng Anh |
| `type` | `NGUOI` (người) · `NHOM_NHAC` (nhóm nhạc) · `CONG_TY` (hãng đĩa) · `DONG_NHAC` (dòng nhạc) |
| `subtypes` | Nghề, cách nhau bởi `\|`: `CA_SI`, `NHAC_SI`, `NHA_SAN_XUAT`, `RAPPER`… |
| `has_page`, `url` | Có trang Wikipedia riêng không, và đường dẫn |
| `node_group` | `loi` = nghệ sĩ trong danh sách chính; còn lại là thực thể làm giàu (nhà sản xuất, hãng, nghệ sĩ được nhắc tới) |
| `name_vi`, `qid` | Tên hiển thị tiếng Việt, mã Wikidata |

### 2.2. Cạnh (`edges.jsonl`)

```json
{"src": "en:Q193645", "rel": "SAN_XUAT_CHO", "dst": "en:Q2831", "group": "CAU_VAN", "directed": true,
 "methods": ["agent:step3"],
 "attrs": {"quote": "Its score was arranged by Quincy Jones, who later produced three of Jackson's solo albums.",
           "detail": "three of Jackson's solo albums", "year": null, "confidence": "high", "rel_goc": "PRODUCED", "buoc": [3]},
 "provenance": [{"page": "Q2831", "sid": 41, "text": "Its score was arranged by Quincy Jones, …", "step": 3}]}
```

- `group`: `CAU_VAN` = lấy từ câu văn, `CAU_TRUC` = lấy từ hộp thông tin / Wikidata.
- `attrs.buoc`: tầng trích xuất đã cho ra cạnh (1 = hộp thông tin / Wikidata, 2 = mẫu câu, 3 = đọc câu); `attrs.rel_goc`: tên quan hệ
  tiếng Anh trong luồng (`INSPIRED_BY`, `PRODUCED`…).
- `provenance`: trang nguồn (mã Wikidata của trang) và câu gốc; một cạnh có thể có nhiều câu chứng minh.


| Quan hệ | Chiều | Ý nghĩa |
|---|---|---|
| `TRUYEN_CAM_HUNG` | A → B | A chịu ảnh hưởng, được truyền cảm hứng từ B |
| `SAN_XUAT_CHO` | nhà sản xuất → nghệ sĩ | Sản xuất bài hát / album đã phát hành |
| `TRANH_CHAP_HANG` | nghệ sĩ → hãng | Tranh chấp pháp lý, hợp đồng, bản quyền với hãng đĩa |
| `TACH_NHOM_SOLO` | người → nhóm | Rời nhóm để hoạt động solo |
| `SANG_TAC` | người viết → nghệ sĩ | Viết bài cho nghệ sĩ khác |
| `HOP_TAC` | hai chiều | Hát cùng, cộng tác trên một bản thu |
| `THANH_VIEN` | người → nhóm | Là thành viên nhóm (có năm vào / rời khi có) |
| `TRUC_THUOC` | nghệ sĩ → hãng | Ký hợp đồng với hãng đĩa |
| `LAP_HANG` | người / nhóm → hãng | Thành lập hãng đĩa |
| `NGUOI_THAN` | hai chiều | Vợ chồng, anh chị em, cha mẹ – con |
| `THUOC_DONG_NHAC` | nghệ sĩ → dòng nhạc | Dòng nhạc của nghệ sĩ |

## 3. Chạy ứng dụng hỏi đáp

### 3.1. Cài đặt

Cần Python 3.11+ và Neo4j 5.x.

```bash
pip install -r requirements.txt
tar -xJf release/du_lieu_intl_v4.tar.xz
mkdir -p logs
```

Chạy Neo4j bằng Docker (đổi mật khẩu):

```bash
docker run -d --name neo4j-intl -p 7474:7474 -p 7687:7687 -e NEO4J_AUTH=neo4j/<mat_khau> neo4j:5.26
```

Tạo file `.env` ở gốc repo:

```
NEO4J_URI=bolt://127.0.0.1:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=<mat_khau>
```

### 3.2. Nạp đồ thị vào Neo4j

Bộ nạp đọc một phiên bản trong `data/clean/<tên>/`, nên trước hết đặt hai file đồ thị theo tên phiên bản:

```bash
V=intl_v4
mkdir -p data/clean/$V
cp data/graph/nodes.csv   data/clean/$V/nodes_$V.csv
cp data/graph/edges.jsonl data/clean/$V/edges_$V.jsonl

INTL_NEO4J_URI=bolt://127.0.0.1:7687 INTL_NEO4J_PASSWORD=<mat_khau> INTL_ALLOW_ANY_PORT=1 \
  python3 intl/load_intl.py --version $V --reset
```

Sau đó chạy các bước chuẩn bị đồ thị cho ứng dụng (đọc kết nối từ `.env`):

```bash
python3 intl/prepare_app_graph.py                                # đổi thuộc tính cạnh sang tên ứng dụng đọc (bài, năm…)
python3 intl/attr_labels.py                                      # chuẩn hoá nhãn tiếng Việt của thuộc tính
APP_DOMAIN=intl python3 intl/network_props.py --ban intl_app     # PageRank, cộng đồng, k-core… ghi vào Neo4j (vài phút, CPU)
```

### 3.3. Khởi động

```bash
APP_DOMAIN=intl PORT=8768 app/run.sh start        # dừng: app/run.sh stop
```

Mở http://127.0.0.1:8768. Ứng dụng có ba trang: **Chân dung**, **Tra cứu** (hỏi đáp) và **Toàn mạng**.

### 3.4. Mô hình ngôn ngữ và vector (tuỳ chọn)

Không có mô hình, ứng dụng vẫn trả lời các câu có khuôn rõ bằng luật và truy vấn đồ thị. Muốn bật đủ (hiểu câu tự do, diễn đạt câu
trả lời, tra đoạn văn bằng vector), trên một máy có GPU cài [Ollama](https://ollama.com) rồi chạy:

```bash
ollama pull hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M     # mô hình nhỏ ~4 tỉ tham số
ollama pull bge-m3                                                   # mô hình vector
python3 scripts/vec_vast.py                                          # dịch vụ vector, cổng 17081 (dùng bge-m3 của Ollama)
```

Nối hai cổng về máy chạy ứng dụng bằng đường hầm SSH, rồi khởi động ứng dụng với mô hình và vector:

```bash
ssh -N -L 11434:127.0.0.1:11434 -L 17081:127.0.0.1:17081 <user>@<may_gpu> &

APP_DOMAIN=intl PORT=8768 \
LLM_BASE_URL=http://127.0.0.1:11434/v1 LLM_MODEL=hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M LLM_TIMEOUT=90 \
VEC=1 VEC_REMOTE=http://127.0.0.1:17081 \
app/run.sh start
```

Lần đầu tra đoạn văn, dịch vụ vector tự tính và lưu vector của kho đoạn văn (`VEC_CACHE`, mặc định `/workspace/vec_cache`).

### 3.5. Câu hỏi thử

| Loại | Câu hỏi |
|---|---|
| Một bước | `Michael Jackson là ai ?` |
| Đại từ, hai ý | `Ông ấy có quan hệ thế nào với Justin Bieber ? Ông ấy có hát cùng Taylor Swift không ?` |
| Hai bước | `Chồng của Beyoncé đã thành lập những hãng đĩa nào ?` |
| Ba bước | `Hãng đĩa mà người sản xuất cho Justin Bieber thành lập có những nghệ sĩ nào ?` |
| Bốn bước | `Hãng đĩa của nhóm mà chồng của thành viên chính của Destiny's Child từng ở là gì ?` |

Dưới mỗi câu trả lời, mở **Suy luận** để xem từng bước đi trên đồ thị và loại cạnh đã dùng.

### 3.6. Kiểm thử

```bash
APP_DOMAIN=intl python3 -m unittest tests/intl/test_intl_app.py -v   # nạp ứng dụng trong tiến trình, cần Neo4j đã nạp đồ thị
```

## 4. Dựng lại đồ thị từ đầu

### 4.1. Dựng lại từ đầu vào đã lưu (không cần mạng)

Gói `du_lieu_dung_lai_intl_v4.tar.xz` chứa đúng các đầu vào của bản cuối, nên dựng lại được mà không gọi Wikipedia hay mô hình:

```bash
tar -xJf release/du_lieu_dung_lai_intl_v4.tar.xz
python3 intl/build_graph.py --src-dir data/intl/loc/core1c --step2-suffix _core1c \
  --step3-file data/intl/loc/step3_edges_pr3_v2link_r3.jsonl \
  --audit-file data/intl/freeze_core_v1/extra/bo_sung_accepted.jsonl \
  --f24e-wd-years --f22b-verb-list all --version intl_loc_core_pr4          # ~15 giây
python3 intl/sua_canh_cuoi.py --src intl_loc_core_pr4 --dst intl_loc_core_pr4b   # hậu kiểm → bản cuối
```

Kết quả ở `data/clean/intl_loc_core_pr4b/`: 17.209 nút, 81.491 cạnh, cùng tập nút và tập cạnh với `data/graph/`. Danh sách đầu vào
kèm mã kiểm tra ở `data/clean/intl_loc_core_pr4b/inputs_intl_loc_core_pr4b.json`.

### 4.2. Toàn bộ luồng

Các bước dưới đây tạo ra những đầu vào đó. Bước tải dữ liệu gọi API Wikipedia / Wikidata (chạy tuần tự, có nghỉ giữa các lô, có bộ
đệm để chạy lại).

| Bước | Script | Việc |
|---|---|---|
| 1 | `intl/fetch_seeds.py` | Chọn khoảng 2.000 nghệ sĩ có trang Wikipedia tiếng Anh, theo độ phổ biến |
| 2 | `intl/fetch_pages.py`, `intl/fetch_redirects.py` | Tải wikitext, phát biểu Wikidata, trang chuyển hướng → `data/intl/enwiki_intl.sqlite` |
| 3 | `intl/expand_entities.py`, `intl/aux_entities.py` | Làm giàu: thêm nhà sản xuất, hãng, nghệ sĩ được liên kết nhưng ngoài danh sách |
| 4 | `intl/build_corpus.py` | Cắt mục (phong cách – ảnh hưởng, sự nghiệp…), tách câu, gắn thực thể vào câu |
| 5 | `intl/filter_candidates.py` | Chọn câu ứng viên có từ hai thực thể và từ khoá quan hệ |
| 6 | `intl/step1_infobox_structured.py` | Tầng 1: quan hệ từ hộp thông tin và Wikidata |
| 7 | `intl/step2_patterns.py` | Tầng 2: mẫu câu có chiều |
| 8 | `intl/step3_slm.py` hoặc `intl/step3_agents.py` | Tầng 3: đọc từng câu còn lại, trả quan hệ kèm câu trích. Định nghĩa quan hệ ở `intl/AGENT_PROMPT.md` |
| 9 | `intl/step3_postprocess.py`, `intl/fetch_external.py` | Rà kết quả tầng 3 bằng luật; nguồn ngoài cho tranh chấp và tách nhóm |
| 10 | `intl/build_graph.py` | Gộp ba tầng, hợp nhất nút, lọc, ra `data/clean/<V>/` |
| 11 | `intl/sua_canh_cuoi.py` | Hậu kiểm bằng luật chung (chiều quan hệ, cạnh hai chiều, nút cô lập) |
| 12 | `intl/eval_run.py` | Chấm đồ thị với bộ câu vàng (Precision, Recall) và đo mạng |
| – | `intl/build_doan_van.py` | Kho đoạn văn tiếng Anh cho ứng dụng (`app/data/doan_van_intl.jsonl`) |

Đo tầng 3 bằng các mô hình nhỏ (≤ 9 tỉ tham số, chạy qua Ollama), trên các câu của bộ câu vàng:

```bash
python3 intl/step3_slm.py prepare --split gold                  # chia lô câu (một lần)
for M in qwen3:8b llama3.1:8b hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M; do
  python3 intl/step3_slm.py check --model $M                    # kết nối + mô hình đã tải
  python3 intl/step3_slm.py run   --model $M                    # kết quả ở data/intl/loc/step3_results_slm/<mô hình>/, có bộ đệm
  python3 intl/step3_slm.py score --model $M --split gold       # điểm theo quan hệ → reports/intl/slm/
done
python3 intl/step3_slm.py compare --split test2 --per-relation  # bảng so sánh các mô hình, xếp theo F1
```

Mỗi câu trả lời của mô hình qua cùng bộ kiểm cứng với tầng 3 (quan hệ trong tập đóng, đúng cặp, câu trích nguyên văn, đúng loại mục và
loại đầu mút); câu trả lời sai bị đổi thành NONE và ghi lý do.

Hướng dẫn gán nhãn bộ câu vàng: `intl/GOLD_GUIDE.md`, `intl/GOLD_TEST2_GUIDE.md`.

## 5. Nguồn dữ liệu và giấy phép

Văn bản lấy từ Wikipedia tiếng Anh (CC BY-SA 4.0), dữ liệu có cấu trúc từ Wikidata (CC0). Mỗi cạnh trích từ văn bản giữ câu gốc
và trang nguồn trong trường `provenance`.
