# Vòng trích xuất cuối và phạm vi đóng băng

Phát triển dùng 100 đoạn và dự đoán đã cache. Đánh giá dùng 7 đoạn mới chọn có chủ đích từ corpus đã đóng băng, không trùng revision với development hoặc held-out trước. Nhãn AI-assisted được khóa trước khi chạy. Tập mới có 27 span, 10 quyết định liên kết chấm được, 5 quan hệ và 2 đoạn âm. Support của quản lý, thầy–trò và cùng biểu diễn lần lượt là 2, 2 và 1. Tập này không có ca dương tính cho sáng tác độc quyền. Các kết quả chỉ mô tả tập kiểm tra nhỏ này.

## NER và liên kết thực thể

Nhánh hybrid giữ các loại do SLM nhận diện và chỉ bổ sung Artist có tên/alias riêng biệt, không đè lên span đã có. Alias Artist mơ hồ chỉ được liên kết với hai hàng xóm ngữ cảnh cùng hỗ trợ. Song, Album và các loại khác không được dictionary bổ sung. Khi phản hồi chạm giới hạn độ dài, nhánh hybrid chia theo câu để gọi lại, rồi ánh xạ vị trí về văn bản gốc. Cả 7 phản hồi trên tập mới hoàn tất, nên chưa đo được lợi ích của xử lý truncation bằng dữ liệu này.

| Tập | Tác vụ | Micro-F1 baseline | Micro-F1 hybrid |
|---|---|---:|---:|
| 100 đoạn development, dự đoán cache | NER | 26,91% | 39,23% |
| 100 đoạn development, dự đoán cache | EL | 53,20% | 78,42% |
| 7 đoạn kiểm tra mới | NER | 63,83% | 69,39% |
| 7 đoạn kiểm tra mới | EL | 82,35% | 94,74% |

Hybrid xác nhận thêm hai span và hai link đúng trên tập mới, không tăng số false positive. Giữ hybrid Artist làm phương án có kết quả tốt nhất trong so sánh NER/EL này. Không thay thế quy trình đã dùng để tạo Knowledge Graph. NER/EL vẫn PARTIAL vì mẫu nhỏ, AI-assisted và chưa kiểm thử được hiệu quả khi model thực sự bị cắt đầu ra.

## Phân loại quan hệ theo cặp

Các loại đầu mút hợp lệ xác định cặp và bộ nhãn. Mỗi cặp trả một nhãn có hướng hoặc NO_RELATION. Cặp Artist–Artist cho phép cả hai hướng khi vị từ có hướng. Model nhận toàn bộ đoạn, gồm nhiều câu, để xử lý quy chiếu. Sau phân loại, bộ lọc độc lập kiểm tra trích dẫn tồn tại duy nhất, chứa cụm động từ phù hợp và có hai đầu mút hoặc một đầu mút cùng đại từ chỉ về ngữ cảnh gần. Bộ lọc này là heuristic; chưa thiết lập được liên kết đồng tham chiếu đáng tin cậy trong mọi trường hợp. Các phép đo dùng đúng Qwen2.5-3B, không thêm mô hình và không tuning sau khi chấm.

| Đầu mút | Phương pháp | TP / FP / FN | Precision | Recall | Micro-F1 |
|---|---|---:|---:|---:|---:|
| Dự đoán | Free-form baseline | 1 / 1 / 4 | 50,00% | 20,00% | 28,57% |
| Dự đoán | Phân loại cặp thô | 2 / 2 / 3 | 50,00% | 40,00% | 44,44% |
| Dự đoán | Phân loại cặp qua kiểm tra bằng chứng | 1 / 0 / 4 | 100,00% | 20,00% | 33,33% |
| Tham chiếu | Free-form baseline | 2 / 2 / 3 | 50,00% | 40,00% | 44,44% |
| Tham chiếu | Phân loại cặp thô | 3 / 6 / 2 | 33,33% | 60,00% | 42,86% |
| Tham chiếu | Phân loại cặp qua kiểm tra bằng chứng | 2 / 2 / 3 | 50,00% | 40,00% | 44,44% |

Có 21 cặp được phân loại trên cả hai chế độ endpoint, trong đó 8 cặp nhận NO_RELATION. End-to-end, phương pháp thô có F1 và recall cao nhất nhưng tạo hai false positives. Nhánh có kiểm tra bằng chứng loại hai false positives và một true positive; giữ nhánh này làm ứng viên thận trọng, chưa thay baseline chính thức. TP của nhánh đã kiểm tra bằng chứng là một quan hệ quản lý; không có TP thầy–trò hay cùng biểu diễn. Oracle không cải thiện F1. RE giữ PARTIAL và dừng thử nghiệm sau lượt này.

[CSV development](development.csv) · [CSV độc lập theo vị từ và endpoint](test.csv) · [Excel bàn giao](final_handoff.xlsx) · [Figure](final_extraction.pdf) · [Protocol và checksum](protocol.json)

## Neo4j và phần nghiên cứu giữ nguyên

Neo4j đã import và readback độc lập **491 nút, 1.025 cạnh, 10 loại quan hệ** trên tập con đủ quyền, kèm truy vấn Cypher 2 hop. Trạng thái **PARTIAL** vì toàn bộ đồ thị vẫn lớn hơn. Knowledge Graph chính thức **5.771 nút, 5.424 cạnh ngữ nghĩa, 17 loại quan hệ** giữ nguyên, với Edge Precision **98,50%** và Entity Accuracy **98,00%** theo AI-assisted verification. Giữ nguyên SNA, GraphRAG, ablation và frontend đã khóa. [Hướng dẫn Neo4j](NEO4J.md) · [Biên bản đã lược thông tin nhạy cảm](neo4j_readback.json)
