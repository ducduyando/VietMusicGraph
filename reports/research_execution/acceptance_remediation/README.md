# Final Acceptance Remediation

Ngày 16/12/2026. Lượt này giới hạn ở NER, entity linking, relation extraction và điều kiện Neo4j. Knowledge Graph, corpus, kết quả SNA và GraphRAG, backend chạy hiện tại và mã frontend giữ nguyên. Đã đối chiếu lại checksum 60 tệp thuộc bộ khóa nghiên cứu.

## Phương pháp và giới hạn tham chiếu

Đã cố định các nhánh thử nghiệm và prompt trước khi chạy. Mọi so sánh dùng cùng 10 đoạn held-out, đúng checksum của AI reference ban đầu. Kiểm tra với 100 đoạn phát triển cho thấy không trùng ID, văn bản hoặc revision. Không tinh chỉnh trên kết quả held-out. Nhánh đề xuất dùng cache NER cũ, khôi phục cách viết hoa, biến thể khoảng trắng và dấu gạch với offset gốc, bổ sung tên từ dictionary theo span, và chỉ phân giải tên mơ hồ khi có hai hàng xóm ngữ cảnh cùng ủng hộ một ứng viên. Nhánh RE dùng định nghĩa riêng cho từng vị từ, JSON schema giới hạn loại và ID, đúng hướng và xác nhận trích đoạn gốc liên tục chứa cả hai span. Nhánh hybrid hợp các đề xuất này với luật hiện có. 20 lượt RE dùng đúng Qwen2.5-3B đã khóa, chia giữa endpoint dự đoán và endpoint tham chiếu để chẩn đoán.

Tập kiểm tra có 107 span, 40 quyết định link chấm được, 67 mục link UNRESOLVED, 21 quan hệ và một đoạn âm. Scorer kiểm tra offset, loại, hướng và tính nhất quán âm/dương. PERFORMED_WITH và CO_FOUNDED_GROUP_WITH được chuẩn hóa như quan hệ đối xứng. Điểm mention giữ yêu cầu exact span và type. Như protocol cũ, RE chính bỏ qualifier scope và event, còn EL loại UNRESOLVED khỏi tập link có thể chấm. Giữ nguyên các nhãn. Một số quan hệ đòi hỏi quy chiếu đại từ hoặc suy từ nhóm thành viên sang cặp đồng sáng lập. Reference là AI-assisted và có ít mẫu cho mỗi vị từ, nên cần rà soát độc lập trước khi diễn giải rộng hơn.

## Before/after trên cùng held-out

| Tác vụ | Baseline Precision / Recall / Micro-F1 | Hybrid Precision / Recall / Micro-F1 |
|---|---|---|
| NER | 84,42 / 60,75 / **70,65%** | 53,33 / 74,77 / **62,26%** |
| EL | 96,15 / 62,50 / **75,76%** | 40,82 / 100,00 / **57,97%** |
| RE mention-level | 25,00 / 4,76 / **8,00%** | 100,00 / 4,76 / **9,09%** |

NER và EL thu hồi thêm mention và link, đồng thời sinh nhiều false positives. Baseline bỏ 42 mention, gồm 4 case chồng biên cùng loại, một case sai loại với đúng biên, và 37 case không có ứng viên exact hoặc sai cả biên và loại. Cả 15 link chấm được mà baseline bỏ sót đều thiếu mention đúng. Một phản hồi NER lịch sử bị cắt ở giới hạn độ dài và không parse được. Dictionary ghi nhận 666 nhóm tên/alias trùng trong cùng loại và 67 nhóm trùng khác loại. Việc bổ sung ứng viên theo dictionary làm số false positives tăng từ 12 lên 70 với NER và từ 1 lên 58 với EL. Baseline vẫn là phương án có F1 tốt hơn cho hai tác vụ.

RE baseline thiếu endpoint chính xác cho 15/21 quan hệ, chọn sai vị từ trên một cặp đúng span và bỏ bốn quan hệ còn lại có đủ span. Nhánh mới giảm số quan hệ thiếu endpoint còn 10, nhưng chỉ bắt đúng một quan hệ. Trong lượt mới, bảy đề xuất bị loại vì không đúng cặp/schema, năm trích dẫn không chứa cả hai span và hai trích dẫn không tìm được duy nhất trong nguồn. Cả 10 phản hồi detected-endpoint parse được. Luật riêng không thêm true positive trên tập này. Cung cấp toàn bộ span tham chiếu vẫn chỉ đưa RE mới lên **1/21, F1 9,09%**, so với **0%** ở nhánh oracle lịch sử.

| Quan hệ trọng tâm | Support | Baseline P / R / F1 | Hybrid P / R / F1 |
|---|---:|---|---|
| WROTE_EXCLUSIVELY_FOR | 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| PERFORMED_WITH | 2 | 0 / 0 / 0 | 100 / 50 / 66,67% |
| MANAGED_BY | 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| COACHED_BY | 4 | 0 / 0 / 0 | 0 / 0 / 0 |

Precision 100% của RE hybrid ứng với đúng **một** dự đoán. Đó là cạnh cùng biểu diễn, còn baseline bắt đúng một cạnh hãng đĩa. Bảng cũ có hai chỉ số dễ nhầm. RE trên endpoint dự đoán đạt 8% cả ở exact mention và phép gộp cho phép dùng surface khi thiếu ID. Nhánh được cấp span tham chiếu lịch sử đạt 0%. Chẩn đoán tách riêng yêu cầu **cả hai canonical ID** cũng đạt 0% trước và sau, với 6 quan hệ tham chiếu có đủ hai ID và 15 quan hệ còn thiếu ít nhất một ID. Chẩn đoán này có mẫu số riêng và không thay kết quả chính. NER/EL và RE vẫn **PARTIAL**. Không áp dụng nhánh thử nghiệm cho Knowledge Graph hay sản phẩm.

[Bảng theo loại](metrics_by_type.csv) · [Lỗi RE](relation_error_counts.csv) · [Chẩn đoán canonical-ID](canonical_id_diagnostic.csv) · [Workbook](remediation.xlsx) · [Figure](before_after.pdf)

## Neo4j

| Môi trường | Kết quả kiểm tra |
|---|---|
| Aura | Có receipt lịch sử. Không thấy bộ URI, user và credential hiện hành trong môi trường được cấp quyền; chưa thể xác thực hoặc readback. |
| Neo4j Desktop | Không tìm thấy executable, cài đặt hoặc DBMS hiện hành ở các vị trí ứng dụng kiểm tra. |
| Docker local | Docker Desktop có trên máy; WSL backend dừng, engine và Bolt không phản hồi. |
| Storage gate | Từ chối import trước mọi session hoặc ghi. Có 3.864 cạnh chứa bằng chứng pending; chỉ 1.025 cạnh qua tiền kiểm evidence và cả hai đầu cạnh. |

Phân biệt **dữ kiện quan hệ** với **metadata định danh** và **văn bản bằng chứng**. Một triple có tính dữ kiện hoặc một URL dẫn nguồn có thể được diễn giải khác với việc sao chép lời văn hoặc toàn bộ danh mục. Export hiện tại đóng gói cả những trường này. Preflight ghi nhận 5.472 evidence records gồm 1.524 yêu cầu attribution, 82 permitted và 3.866 pending. Có 4.699 nút mang iTunes track ID, 331 iTunes collection ID, 131 iTunes artist ID và 100 nút không có source URL. Quyền của một record hoặc một predicate không mở rộng sang metadata và bằng chứng khác cùng cạnh. Không tách trường để né gate và không tự đổi quyền. [Rà soát chính sách theo nguồn và kết nối Aura](../../../docs/SOURCE_STORAGE_REVIEW.md) · [Preflight chi tiết](neo4j_recheck.json)

Đã chuẩn bị [Cypher độc lập](../../../queries/cypher/knowledge_graph_readback.cypher) để đếm node, edge, type, per-predicate và một đường 2–4 bước theo snapshot khi có đích kết nối và căn cứ lưu trữ hợp lệ. Chưa có dữ liệu import và chưa chạy Cypher trên Neo4j. Desktop hoặc container loopback phù hợp hơn cho thử nghiệm nội bộ sau khi có quyền; chuyển dữ liệu lên Aura là hành động lưu trữ riêng. Tiêu chí database vẫn **BLOCKED**.

## Tái lập

Từ checkout nghiên cứu, chạy `scripts/remediate_career_acceptance.py` với các thư mục held-out, reference phát triển, annotation nguồn phát triển, snapshot lịch sử và một output mới. Dùng đúng revision của mô hình trong `protocol.json`. Checkpoint và dự đoán cấp mẫu chỉ giữ tại workspace cục bộ. File `manifest.json` ghi checksum artifact bàn giao và ràng buộc với bản khóa nghiên cứu trước.
