# Kết quả nghiên cứu VietMusicGraph

K?t qu? hi?n h?nh c?a Knowledge Graph v? c?c th?c nghi?m ?? kh?a n?m trong [FINAL_RESEARCH_SUMMARY.md](../../FINAL_RESEARCH_SUMMARY.md). C?c m?c run b?n d??i ghi l?i l?ch s? th?c nghi?m theo t?ng c?u h?nh.

Các bảng trong Git lấy từ lượt đo `complete-research-001`. Báo cáo giải thích phương pháp, mẫu số và giới hạn của từng phép đo. [Tổng kết nghiên cứu](final_research_report.md) · [Danh sách thí nghiệm](experiment_inventory.csv) · [Nguồn và checksum](deliverable_manifest.json).

Các lượt đo kiểm chứng ngữ nghĩa có bộ kết quả riêng gồm chọn mô hình, độ phủ cửa sổ, thay đổi G1/G2, độ nhạy phép chiếu, QA ghép cặp và hình tái lập. [Bảng và hình kiểm chứng ngữ nghĩa](evidence_quality/) · [Lệnh chạy](../../docs/EVIDENCE_EXPERIMENTS.md).

| Nhóm | Bảng và báo cáo đã đưa vào Git |
| --- | --- |
| G0 và corpus | [Chất lượng đồ thị cơ sở](../baseline_graph/graph_statistics.json), [thống kê corpus](../text_corpus/corpus_statistics.json) và [chuẩn bị dữ liệu](../dataset_preparation/dataset_preparation_report.md) |
| Chọn mô hình | [So sánh mô hình](../model_selection/metrics/model_comparison.csv), [chỉ số runtime](../model_selection/metrics/runtime_metrics.csv) và [quy tắc chọn](../model_selection/model_selection_report.md) |
| Trích xuất và làm giàu | [So sánh NER và liên kết](../knowledge_enrichment/metrics/entity_extraction/method_comparison.csv), [so sánh RE](../knowledge_enrichment/metrics/relation_extraction/method_comparison.csv) và [thay đổi G0/G1/G2](../knowledge_enrichment/metrics/graph_comparison.csv) |
| Mạng cộng tác | [Số liệu G0](../network_analysis/metrics/g0/) và [G2](../network_analysis/metrics/g2/) gồm cấu trúc mạng, null, tương quan centrality, độ ổn định cộng đồng và phân bố k-core |
| GraphRAG | [Benchmark G0](../system_evaluation/metrics/g0/), [so sánh sinh câu trả lời](../system_evaluation/metrics/g0_generation/) và [độ nhạy G2](../system_evaluation/metrics/g2/) |
| Ablation | [Bảng biến thể G0](../system_evaluation/metrics/g0/ablation_results.csv), [bootstrap](../system_evaluation/paired_bootstrap.csv), [đối chứng cùng bộ câu G0/G2](../system_evaluation/matched_snapshot_qa.csv) và [so sánh trên cùng tập câu sinh](../system_evaluation/matched_generation_qa.csv) |
| Hình khoa học | [Hình PNG, SVG, PDF và CSV đi kèm](figures/) từ [script tạo hình](../../scripts/export_research_figures.py) |

Tệp JSON đưa lên Git ghi cấu hình mô hình và số liệu tổng hợp. Snapshot, bản ghi nguồn, corpus, annotations, dự đoán theo từng mục, bảng theo từng thực thể và cache nằm trong workspace cục bộ theo quyền dữ liệu. [Lệnh tái lập](reproduction_commands.md).
