# intl – luồng dữ liệu đồ thị quốc tế

Từ trang Wikipedia tiếng Anh và Wikidata đến đồ thị trong `data/clean/<V>/`. Thứ tự các bước và lệnh chạy: xem
[README gốc](../README.md), mục 4.

## Trích quan hệ ba tầng

| Tầng | Script | Nguồn |
|---|---|---|
| 1 | `step1_infobox_structured.py` | Hộp thông tin và Wikidata: thành viên, hãng, dòng nhạc, người thân, năm vào / rời nhóm |
| 2 | `step2_patterns.py` | Mẫu câu tiếng Anh có chiều ("was influenced by", "produced by", "left the band to pursue a solo career"…) |
| 3 | `step3_slm.py` / `step3_agents.py` | Đọc từng câu còn lại: trả quan hệ, chiều, câu trích nguyên văn |

Tầng 3 dùng chung định nghĩa quan hệ trong `AGENT_PROMPT.md` (và các vòng bổ sung `AGENT_PROMPT_COLLAB.md`, `AGENT_PROMPT_SIGNED.md`,
`AGENT_PROMPT_RECALL2.md`). Đầu vào là các lô câu `step3_batches/lo_<id>.json`, đầu ra `step3_results/kq_<id>.json`, mỗi cặp một dòng
`{sid, a, b, rel, src, dst, detail, year, quote, confidence, note}`. Mọi kết quả đi qua kiểm cứng: quan hệ trong tập đóng, đúng cặp, câu
trích có nguyên văn trong câu, đúng loại mục, đúng loại hai đầu.

## Các script khác

| Script | Việc |
|---|---|
| `fetch_seeds.py`, `fetch_pages.py`, `fetch_redirects.py` | Chọn nghệ sĩ, tải wikitext / Wikidata / trang chuyển hướng |
| `expand_entities.py`, `aux_entities.py` | Làm giàu thực thể: nhà sản xuất, hãng, nghệ sĩ được liên kết ngoài danh sách |
| `build_corpus.py`, `corpus_ext.py` | Cắt mục, tách câu, gắn thực thể |
| `filter_candidates.py` | Chọn câu ứng viên theo họ từ khoá quan hệ |
| `fetch_external.py` | Nguồn ngoài cho tranh chấp với hãng và tách nhóm |
| `build_graph.py`, `node_guards.py`, `pr_normalise.py` | Dựng đồ thị, hợp nhất nút, chặn nút sai loại |
| `sua_canh_cuoi.py` | Hậu kiểm bằng luật chung |
| `eval_run.py`, `truy_nguyen.py` | Chấm với bộ câu vàng; lần một lỗi về khâu gây ra |
| `load_intl.py`, `prepare_app_graph.py`, `app_attributes.py`, `attr_labels.py`, `network_props.py` | Nạp đồ thị và chuẩn bị cho ứng dụng |
| `app_switch.py` | Chuyển ứng dụng đang chạy sang một phiên bản đồ thị mới (dựng thử ở Neo4j phụ rồi mới thay) |

## Bộ câu vàng

`data/intl/gold/` (trong gói dữ liệu): tập dev, test và tập độc lập, do người đọc từng câu và ghi mọi quan hệ thật. Cách gán nhãn:
`GOLD_GUIDE.md`, `GOLD_TEST2_GUIDE.md`, `GOLD_TEST2_USUK_GUIDE.md`.
