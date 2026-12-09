# Báo cáo tổng kết VietMusicGraph

## Tóm tắt điều hành

VietMusicGraph đã khôi phục G0, chuẩn hóa corpus tiếng Việt, tạo G1 và G2 có provenance, phân tích mạng cộng tác trên hai snapshot, đo GraphRAG và triển khai ứng dụng tiếng Việt cục bộ. Lượt đo chính `complete-research-001` ghi 10 tác vụ đã chạy trong `data/runs/complete-research-001/run_manifest.json`. Mức hoàn thành của từng phương pháp có trong bảng đánh giá. Các bước cần nhãn độc lập, thêm lượt sinh hoặc môi trường live được ghi trong [giới hạn](unresolved_issues.md).

## Git, tên mô-đun và dữ liệu

Công việc thực hiện trên `research/vietmusicgraph-final`, từ mã `8168943c812f167144bcf5f5a530f334a45ffcb1`. Dữ liệu nguồn được khôi phục từ archive trong commit `22a53b6f28e9eb066bf04a80aa1d6f91d9187cca` của `origin/main`. Lịch sử nhánh nghiên cứu độc lập với commit cấp archive. Bản ghi các thay đổi tên và vị trí cũ nằm trong [bản đồ migration](naming_migration.csv). Tên workflow hiện dùng `dataset_preparation` và nhóm báo cáo `baseline_graph`, `text_corpus`, `dataset_preparation`. CLI giữ bí danh lịch sử để chạy lại lệnh cũ.

G0 `phase01-001-g0` có 5.667 nút và 9.694 cạnh ngữ nghĩa. Corpus có 125 tài liệu với 1.570 chunk. Split theo tài liệu gồm 100 development và 25 test. Kiểm tra preflight xác minh checksum, vị trí đoạn trong tài liệu và 300 hàng ứng viên chú giải cho từng tác vụ NER và RE. Các hàng này là ứng viên gán nhãn. Xem [báo cáo dữ liệu](../dataset_preparation/dataset_preparation_report.md) và `data/runs/complete-research-001/input_preflight.json`.

## SLM, NER, liên kết và quan hệ

Qwen2.5-1.5B Instruct Q4_K_M có 1.543.714.304 tham số và được chọn ở benchmark 30 mẫu development. Hai mô hình 0.5B và 1.5B lần lượt trả đúng schema ở 4/30 và 28/30 mẫu. Mô hình 1.5B trùng 1/35 span bạc và 0/4 quan hệ bạc trong benchmark này. Giá trị lựa chọn chính là độ ổn định của đầu ra có cấu trúc. [Báo cáo chọn mô hình](../model_selection/model_selection_report.md).

Từ điển xử lý 1.570 chunk, ghi 31.045 mention, với 26.805 đã liên kết và 4.240 mơ hồ. Lượt mô hình trên 30 cửa sổ nguồn ghi 23 phản hồi đúng schema và 8 ứng viên thực thể mới sau khi hợp nhất. Trên 12 mẫu held-out, từ điển, zero-shot, few-shot và theo ngữ cảnh lần lượt trùng 17, 1, 4 và 5 trong 17 span tham chiếu. Thước đo ID áp dụng cho các span đã trùng. [NER và liên kết](../knowledge_enrichment/entity_extraction_report.md).

108 hàng bằng chứng ở 100 bộ ba qua kiểm tra quan hệ. Bộ held-out chỉ có một bộ ba bạc. Few-shot và quy tắc cùng trùng bộ ba đó. Quy trình cần kiểm duyệt thủ công để đo chính xác trên câu và quan hệ ngoài nhãn bạc. [Trích xuất quan hệ](../knowledge_enrichment/relation_extraction_report.md).

G1/G2 thêm 81 cạnh ứng viên và 27 bản ghi bằng chứng cho cạnh có sẵn. Cả hai có 5.667 nút, 9.775 cạnh và hai thành phần liên thông yếu. G2 xác thực schema và đối chiếu trích dẫn nguồn bằng thủ tục tự động. Ứng viên mới giữ trạng thái ứng viên. [Đồ thị làm giàu](../knowledge_enrichment/knowledge_graph_enrichment_report.md).

## Small-world, centrality, cộng đồng và hạt nhân

Đồ thị chiếu có 342 nghệ sĩ ở mỗi snapshot và chính sách. Một cặp nối qua bài hát chung có hai khoản credit được hỗ trợ. Độ rộng và cấu trúc phụ thuộc chính sách và độ phủ nguồn.

| Mạng | Cặp hợp tác | Nghệ sĩ trong LCC | Đường đi LCC | Hiệu suất toàn mạng | Sigma đối chứng giữ bậc | Core lớn nhất |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| G0 strict | 280 | 31 | 1,843 | 0,007 | 1,299 | k=12, 13 thành viên |
| G0 working | 455 | 154 | 4,729 | 0,054 | 3,520 | k=12, 13 thành viên |
| G2 strict | 544 | 73 | 2,446 | 0,023 | 1,759 | k=22, 23 thành viên |
| G2 working | 761 | 198 | 4,056 | 0,101 | 2,827 | k=23, 24 thành viên |

Null giữ bậc cho khoảng bootstrap 95% của sigma G0 strict [1,294; 1,304] và working [3,464; 3,572]. Null Erdős–Rényi tạo thành phần lớn hơn đáng kể nên chỉ là đối chứng cấu trúc bổ sung. Các đỉnh trong bảng PageRank thể hiện ảnh hưởng theo credit của ảnh chụp. Đối chiếu PageRank với degree, betweenness, closeness và eigenvector nằm trong kết quả mạng. Louvain và Leiden chạy qua nhiều seed và phân giải. Modularity Louvain working là 0,751 trên G0 và 0,611 trên G2. Số liệu mạng, độ ổn định cộng đồng và đồ thị hạt nhân nằm trong [G0](../network_analysis/social_network_analysis_report.md) và [G2](../network_analysis/social_network_analysis_enriched_report.md).

## GraphRAG, multi-hop và ablation

GraphRAG liên kết thực thể rồi định tuyến sang tìm đường có kiểu cạnh hoặc bảng phân tích mạng. Lexical và multilingual-e5-small hỗ trợ tìm văn bản. Đầu ra cung cấp các cạnh, nguồn và trạng thái bằng chứng. Ứng dụng giới hạn đường đi ở bốn bước và có lý do khi từ chối.

Trên 85 câu test dẫn xuất từ G0, F1 là 0,424 với đồ thị một bước, 0,765 với nhiều bước và 0,894 với cấu hình có thêm phân tích mạng. M7 đạt F1 1,000 trên các nhóm 2, 3 và 4 bước có tương ứng 14, 2 và 13 mẫu, và xử lý đúng trạng thái từ chối ở 80/85 câu. Bỏ ràng buộc schema đưa F1 từ 0,894 xuống 0,831. So G0 với G2 trên cùng 70 câu test, F1 M7 giữ ở 0,929. Thêm cạnh đã thay đổi mạng cộng tác, còn đối chứng này đo câu hỏi tạo theo G0. M0–M2 sinh trên cùng sáu câu, đạt F1 lần lượt 0,000, 0,167 và 0,167. M4–M7 đạt 0,833 trên chính sáu câu đó. [Kiến trúc GraphRAG](../graphrag/graphrag_report.md) và [đánh giá](../system_evaluation/system_evaluation_report.md).

## Ứng dụng, bài báo và trình bày

Ứng dụng gồm tổng quan, Artist 360, cộng đồng, trình khám phá và trợ lý. Chromium đã kiểm tra G0/G2, hai chính sách, một truy vấn nhà sản xuất chung bốn cạnh, số liệu PageRank/cộng đồng/lõi, thiếu bằng chứng, hợp đồng API và mobile 390 px. Ứng dụng cục bộ đã trả kết quả PageRank với chế độ truy xuất lexical+dense. [Báo cáo ứng dụng](../application/application_report.md).

Bài báo tiếng Anh ở [paper/main.tex](../../paper/main.tex). Tectonic đã tạo PDF bài báo và slide tại `results/manuscript/`. Slide, kịch bản thuyết trình, hướng dẫn demo và câu hỏi bảo vệ nằm trong [presentation](../../presentation). Tác giả và đơn vị là trường chờ điền. Hình vector và bảng tổng hợp dùng trong tài liệu ở `paper/figures/`.

## Kiểm thử và nghiệm thu

Ruff, định dạng Python, unittest, bản dựng frontend, Chromium, Tectonic và kiểm tra tiếp tục một run preflight có bằng chứng trong [test_results.json](test_results.json). Hai kiểm tra mặc định phụ thuộc API live được bỏ qua. [Ánh xạ nghiệm thu](coursework_acceptance.json) liên kết từng mục với mã, phép đo, artifact và phần còn thiếu. [Bảng thí nghiệm](experiment_inventory.csv) và [manifest](deliverable_manifest.json) cung cấp nguồn gốc các nhóm kết quả.

## Tái lập và phạm vi quyền

Xem [lệnh tái lập](reproduction_commands.md) để chuẩn bị môi trường, dữ liệu, hai mô hình, chạy thí nghiệm và tái tạo tài liệu. Archive, snapshot chứa bản ghi nguồn, corpus, cache, weights, ảnh màn hình và dự đoán từng mục được giữ cục bộ. Các số liệu công khai trong repository là bảng tổng hợp và tài liệu phương pháp.
