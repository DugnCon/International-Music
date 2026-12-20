# app – ứng dụng hỏi đáp và chân dung nghệ sĩ

Ứng dụng web (FastAPI + một trang HTML) trên đồ thị quốc tế. Cách cài đặt và khởi động: xem [README gốc](../README.md), mục 3.

## Ba trang

| Trang | Việc |
|---|---|
| Chân dung | Thông tin một nghệ sĩ: tiểu sử, nhóm, hãng, quan hệ, chỉ số mạng, mạng quanh nghệ sĩ |
| Tra cứu | Hỏi đáp tiếng Việt: giải đại từ, câu nhiều ý, chuỗi suy luận tới 4 bước; mỗi câu trả lời có đồ thị minh hoạ, khối "Suy luận" và tab Nguồn |
| Toàn mạng | Thế giới nhỏ, cộng đồng, PageRank; lọc theo loại nút và 11 loại quan hệ |

## Một lượt hỏi đáp

1. **Hiểu câu** (`app/nlu`): chuẩn hoá câu, nhận tên bằng từ điển tên (sửa lỗi gõ bằng khoảng cách chỉnh sửa; tên sát điểm thì hỏi lại),
   giải đại từ theo bộ nhớ hội thoại, tách câu nhiều ý, đọc khung câu hỏi (quan hệ, ô cần tìm).
2. **Chuỗi nhiều bước** (`app/core/nested_chain.py`): câu lồng như "hãng đĩa của nhóm mà chồng của X từng ở" được tách thành các bước,
   mỗi bước một truy vấn Neo4j.
3. **Truy xuất** (`app/retrieval`): truy vấn đồ thị (quan hệ trực tiếp, đường gián tiếp, điểm chung), tra đoạn văn (BM25 + vector),
   câu chứng minh kèm bản dịch tiếng Việt.
4. **Ghép trả lời** (`app/generation`): dữ kiện thành câu, mô hình ngôn ngữ nhỏ diễn đạt lại chỉ từ dữ kiện, kiểm lại tên / năm trước khi trả.

## Thư mục

| Gói | Việc |
|---|---|
| `server.py` | FastAPI: API trang chân dung, hỏi đáp, toàn mạng, bằng chứng nguồn |
| `core/` | Điều phối một lượt, trạng thái hội thoại, chuỗi nhiều bước, chống chèn lệnh |
| `nlu/` | Nhận tên, khung câu hỏi, đại từ, danh mục quan hệ |
| `retrieval/` | Truy vấn đồ thị, tra đoạn văn, vector, nguồn Wikipedia, bản dịch câu chứng minh |
| `generation/` | Câu dữ kiện, kế hoạch trả lời, viết lại có kiểm |
| `program/` | Câu hỏi về tập / nhóm (lọc, đếm, so sánh) |
| `analytics/` | Chỉ số mạng vào Neo4j, mô tả cộng đồng, kiểm số liệu trong câu trả lời |
| `offline/` | Việc chạy một lần: giới tính, chỉ mục đoạn văn, bảng thống kê |
| `static/index.html` | Giao diện |
| `data/` | Dữ liệu tính sẵn: thuộc tính, chỉ số mạng, cộng đồng, nhãn và cách nói tiếng Việt |

## Biến môi trường chính

| Biến | Ý nghĩa |
|---|---|
| `APP_DOMAIN=intl` | Bật luật cho đồ thị quốc tế (tên tiếng Anh, nhãn quan hệ) – bắt buộc |
| `PORT` | Cổng web (mặc định 8765; tài liệu dùng 8768) |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | Kết nối Neo4j (đọc từ `.env`) |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT` | Mô hình ngôn ngữ (API kiểu OpenAI của Ollama); bỏ trống thì chỉ dùng luật |
| `VEC=1`, `VEC_REMOTE` | Bật tra đoạn văn bằng vector qua dịch vụ `scripts/vec_vast.py` |
