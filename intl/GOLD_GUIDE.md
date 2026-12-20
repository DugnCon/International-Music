# Gold annotation guide (4 text relations)

Read `intl/AGENT_PROMPT.md` for the relation definitions, directions and counter-examples. This guide only adds the gold rules.

Input: `data/intl/gold/<split>_todo.json` – list of sentences `{gid, page, page_title, section, kind, prev, text, entities[]}`.
`entities` = page subject first, then entities linked in the sentence, then other entities linked on the page (candidates for names
mentioned without a link). `prev` is the previous sentence, ONLY to resolve pronouns / "the band".

For EVERY sentence write all edges the sentence itself states (not world knowledge, not the previous sentence alone):
- `INSPIRED_BY`  A → B : A was influenced / inspired by B (incl. legacy sentences "X has been cited as an influence by Y" → Y → X).
- `PRODUCED`     producer → artist : the producer produced (a record of) the artist. Not film / TV producing; not "co-wrote".
- `LABEL_DISPUTE` artist → record label : lawsuit, legal / contractual / royalty / masters / copyright dispute (either side suing).
  Creative disagreement only = no edge. Manager / publisher (not a label) = no edge.
- `LEFT_GROUP_SOLO` person → group : the person left the group (or the group split) and pursued / launched a solo career.
  Leaving without a solo career, or a solo project while staying in the group = no edge.
- Pronouns / "the band" / surname → resolve to the right entity (usually the page subject). A list "influences include A, B and C"
  gives one edge per name (subject → A, subject → B …), never edges between A, B, C.
- Endpoints: use the `qid` from `entities` when the entity is there; otherwise write `"name:<Name as in text>"`.

Output `data/intl/gold/<split>_gold.json` (or `overlap_<you>.json` for the overlap file): a JSON list with ONE object per input
sentence, same order: `{"gid": ..., "edges": [{"src": "...", "rel": "...", "dst": "..."}], "note": "optional short reason"}`
(`edges: []` when the sentence states none of the 4 relations). Judge every sentence yourself – no regex / keyword shortcuts.

## Bổ sung 17/12: luật phân xử (dev_v2 / test_v2 / test2)
Hai agent rà chéo dev và test, sau đó điều phối viên phân xử chỗ lệch. Từ đây áp dụng thống nhất các luật sau:
- R1. "collaborated / worked with producer X" được tính là PRODUCED nếu câu cho thấy có bản thu ĐÃ PHÁT HÀNH của dst (album hoặc single được nêu tên, "albums on which…", "first solo releases").
  - Ví dụ được tính: Moroder → Summer, Richards → Rea, Trackmasters → LL Cool J, Boytoy → Jackson Wang.
  - Chỉ làm kỹ sư âm thanh (engineer) thì không tính (Godrich).
- R2. Các trường hợp sau KHÔNG tính khi câu không nêu bản phát hành: "began recording with", "would / was slated to produce", "was co-producing", "hired X to produce".
- R3. Thành viên sản xuất cho chính nhóm của mình: không tính PRODUCED. Luật này nhất quán với F2 của đồ thị.
- R4. INSPIRED_BY chỉ tính ảnh hưởng về âm nhạc. Không tính: trang phục, ngoại hình, hình ảnh, văn học, và câu chỉ nói "admire" (kể cả khi đặt trong ngữ cảnh âm nhạc).
- R5. FOUNDED_LABEL: "his / her (own) label X" hoặc "X's label Y" được tính khi câu thể hiện quyền sở hữu. Người "giúp lập" thì không tính, trừ khi câu nói rõ là co-founder.
- R6. LEFT_GROUP_SOLO:
  - Lập ban nhạc mới, kể cả ban mang tên mình (Joe Perry Project, Blue System), không tính là solo.
  - Việc rời nhóm phải được nêu trong câu hoặc đoạn ngữ cảnh. Chỉ có ở tiêu đề mục thì không đủ.
  - Câu "former members with solo careers" mà không nói ai rời nhóm: không tính.
- R7. Remix không tính là sản xuất bản gốc, kể cả khi người remix chính là producer gốc (Tom Wilson).
- R8. Bản demo chưa phát hành: không tính PRODUCED (Marillion / Les Payne).
- R9. Bộ đôi hay đội sản xuất bị gắn kiểu LABEL là lỗi thực thể. Ghi đầu mút là name:<tên> (Trackmasters).

Tệp: dev_gold_v2.json (123 cạnh), test_gold_v2.json (258 cạnh), test2_gold.json bản 1.1 (198 cạnh, thêm Boytoy theo R1; bản cũ lưu ở test2_gold.v1.json).
Cạnh của 2 quan hệ mới có cờ added_rel_new để đo riêng theo phạm vi cũ / mới.
