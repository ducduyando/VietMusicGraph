# Kết quả kiểm chứng bằng chứng

| Phép đo | Tập đối chiếu | Kết quả và nguồn |
| --- | --- | --- |
| Chọn mô hình | 60 đoạn phát triển, 64 span tham chiếu silver, 4 quan hệ dương tính | Qwen2.5-1.5B khớp 10 span, Qwen2.5-3B khớp 20 và Qwen3.5-4B khớp 22. Cả ba khớp 0/4 quan hệ. [Bảng chọn mô hình](model_comparison.csv) |
| NER và RE trên test | 16 đoạn có kết quả ở cả ba phương pháp, 19 span và 1 quan hệ tham chiếu silver | Dictionary khớp 19 span, zero/few-shot khớp 3 và candidate-assisted khớp 7. Dictionary và candidate-assisted khớp quan hệ duy nhất. Tập silver có sử dụng đầu ra dictionary khi xây dựng. [Bảng đối chiếu](heldout_extraction.csv) |
| Độ phủ trích xuất | Hai cấu hình với ngân sách và cách chia cửa sổ riêng | Lượt 4B có 18 cửa sổ hợp lệ và 7.430 ký tự nguồn không trùng. Lượt 3B có đủ 97/97 cửa sổ hợp lệ và 37.590 ký tự trong tổng 1.783.786 ký tự của corpus. [Lượt 4B](extraction_coverage.json) · [Lượt 3B](throughput_extraction_coverage.json) |
| Làm giàu đồ thị | Cùng G0 đã đóng băng, hai lineage G1/G2 riêng | Lượt tái kiểm chứng 4B thêm 1 nút và 6 cạnh, gồm 2 cạnh `FEATURED_ON` xuất phát từ SLM rồi qua xác minh ngữ nghĩa. Lượt 3B thêm 4 cạnh và giữ nguyên số nút. [Lượt tái kiểm chứng](graph_comparison.csv) · [Lượt 3B](throughput_graph_comparison.csv) |
| Mạng cộng tác | Chính sách `working`, ba phép chiếu | G2 tái kiểm chứng có 458 cặp, G0 có 455. Bỏ ba ca khúc nhiều người tham gia nhất giảm G2 lịch sử từ 761 xuống 445 cặp và giảm G2 tái kiểm chứng từ 458 xuống 367 cặp. [Bảng độ nhạy](projection_sensitivity.csv) |
| Câu hỏi dựa trên cạnh mới | Câu hỏi sinh từ 4 cạnh credit mới trong G2 tái kiểm chứng | G0 trả lời được 3/8, G2 lịch sử 6/8 và G2 tái kiểm chứng 8/8. Đây là phép đo khả năng trả lời trên các câu đã chọn, với tham chiếu từ đồ thị. [Bảng theo snapshot](enrichment_path_answerability.csv) |
| Cách diễn đạt tiếng Việt | 11 câu viết lại giữ tham chiếu và 4 câu kỳ vọng từ chối | QA tất định khớp 9/11 câu gốc và 1/11 câu viết lại. Bộ lập kế hoạch 3B kết hợp cùng bộ thực thi đồ thị đạt 3/11 câu viết lại, với 3/15 kế hoạch được chấp nhận và 12/15 lượt dùng định tuyến tất định dự phòng. Cả hai cấu hình từ chối đúng 4/4 câu mơ hồ hoặc ngoài phạm vi. [So sánh theo nhóm câu](model_language_challenge_comparison.csv) · [Kế hoạch và fallback](language_planning_metrics.csv) |

## GraphRAG ghép cặp

Lượt 3B hoàn thành đủ 44/44 câu đã chọn cho cả bảy phương pháp. Macro F1 của QA đồ thị tất định là 0,881. Kết quả của sáu phương pháp sinh lần lượt là 0,273 cho GraphRAG, 0,227 cho hybrid với và không có SNA, 0,068 cho vector RAG, 0,045 cho SLM không truy xuất và 0,015 cho RAG từ vựng. Tham chiếu sinh từ đồ thị. Bảng lưu riêng số câu thực sự do mô hình sinh và các phép bootstrap ghép cặp. [Độ phủ 3B](throughput_qa_coverage.json) · [Bảng 3B](throughput_graphrag_method_comparison.csv) · [Bootstrap](throughput_paired_bootstrap.csv).

Lượt 4B hiện có 7 trong 44 câu đã chọn. Mẫu hoàn thành khác với lượt 3B, vì vậy mỗi bảng được dùng để so sánh các phương pháp trong chính lượt đó. [Độ phủ 4B](qa_coverage.json) · [Bảng 4B](graphrag_method_comparison.csv).

## Kiểm tra nguồn và tái lập

Các tổng hợp có tên tệp, SHA-256 của tệp xuất bản và nguồn cục bộ trong manifest. Kết quả theo từng mẫu, văn bản nguồn, checkpoint và trọng số được lưu ở workspace theo quyền sử dụng dữ liệu. Hàng đợi 80 đoạn vẫn cần người gán nhãn độc lập trước khi báo cáo các chỉ số gold. [Manifest](metrics_manifest.json) · [Kiểm tra kỹ thuật](verification.json) · [Lệnh thực nghiệm](../../../docs/EVIDENCE_EXPERIMENTS.md).
