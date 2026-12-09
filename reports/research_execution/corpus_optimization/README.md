# Tối ưu corpus và GraphRAG

- `corpus_progress.json` là số đo từ checkpoint tại thời điểm ghi. Độ phủ dùng hợp các khoảng ký tự có đầu ra đạt schema. Hai mẫu số eligible và corpus toàn phần bằng nhau vì lượt chạy không lọc đoạn theo từ điển.
- `historical_span_errors.csv` phân tách lỗi căn span từ 97 cửa sổ 3B đã giữ lại. Cả 109 lỗi đều thuộc trường hợp bề mặt xuất hiện lặp lại, gồm 77 Artist, 18 Album và 14 Song. `historical_linking_ambiguity.csv` ghi lại 4.240 đề xuất mơ hồ theo kiểu và phương pháp. `historical_relation_rejections.csv` lưu nhóm lý do bị loại trước khi tích hợp đồ thị.
- `historical_generation_status.csv` giữ các trạng thái đo được trên 44 câu của lượt cũ. `ValueError` gộp nhiều nguyên nhân kiểm định ở bản cũ. Mã mới lưu thêm mã nguyên nhân chi tiết để phân tích lượt mới.
- `consolidation_receipt.json` ghi checksum của các đầu vào đã đóng băng cho lượt đối chiếu. Snapshot G2 có 5.668 nút, 9.700 cạnh ngữ nghĩa và 9 bằng chứng bổ sung trên các cạnh đã có. SNA và câu hỏi cạnh mới dùng chính snapshot này.
- `semantic_intent_retrieval.json` so sánh từ khóa và E5 trên một bộ chín câu có đáp án, viết mới từ tập QA đã đóng băng. Độ khớp ý định là 2/9 với từ khóa, 7/9 với E5 top-1 và 8/9 với E5 top-4. Đây là phép đo truy xuất ý định.
- `quote_anchored_span_replay.json` ghi hai mention mới có thể định vị bằng trích dẫn nguyên văn qua phát lại 97 checkpoint. Số dòng quan hệ được chấp nhận thêm là 0.
- `matched_production_and_pure_generation.csv` đối chiếu 8 câu có kết quả cho cả production và các phương pháp thuần sinh đã lưu từ cùng model, G0 và tập tham chiếu. Production và QA tất định đều đạt macro F1 1,00. GraphRAG thuần sinh đạt 0,25. Production dùng SLM để diễn đạt 7 câu và từ chối 1 câu. Giải mã số, thực thể và bằng chứng vẫn thuộc bộ thực thi đồ thị. Mốc này có 8/85 câu dự kiến.
- `browser_verification.json` ghi tám nhóm kiểm tra Chromium với dữ liệu cục bộ, gồm kiểm tra nguồn, đường đi bốn bước, snapshot đã hợp nhất và bố cục di động.

[Lệnh chạy và tiếp tục](../../../docs/EVIDENCE_EXPERIMENTS.md)
