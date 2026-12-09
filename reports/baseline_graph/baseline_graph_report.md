# Phase 0 — Khôi phục G0

Đã lấy riêng blob archive từ commit `22a53b6f28e9eb066bf04a80aa1d6f91d9187cca` và xác minh SHA-256 `28019c7389a3cd2c59acfeca979e6849700ed68e9d18abbb89c78650b0bf1c26`. Kiểm tra toàn bộ đường dẫn trước khi giải nén vào `data/recovery/durable-2026-12-09/extracted/`. Archive chứa 690 tệp, 359.944.845 byte giải nén và 32.178.053 byte nén. Inventory có checksum từng tệp và phân loại 76 export graph, 211 cache nguồn, 34 checkpoint, 20 registry, 175 export bảng và 174 tệp metadata hoặc báo cáo. [Inventory](artifact_inventory.csv) · [Biên bản khôi phục](recovery_report.json)

## Lựa chọn snapshot

Strategy A thành công. Đã so sánh 33 run có export JSON hoặc cặp CSV. Có 17 snapshot chạy được dưới schema hiện hành. Xếp hạng ưu tiên tính hợp lệ, lỗi toàn vẹn, số cạnh Wikimedia có quy định ghi công, số cạnh strict, độ phủ loại nút và độ liên thông. `vmg-v1.4-competition-006` được chọn vì qua kiểm tra integrity và bổ sung cạnh có nguồn Wikimedia so với các snapshot V1.4 gần nhất, với thành phần yếu lớn nhất chiếm 99,75% nút. Snapshot V1 trước đây có 4.688 nút và 5.383 cạnh khi đo lại từ export đã khôi phục. [So sánh snapshot](snapshot_comparison.csv)

| Chỉ số G0 tạm chấp nhận | Số đo |
| --- | ---: |
| Nút | 5.667 |
| Cạnh ngữ nghĩa | 9.694 |
| Cạnh discovery trong export được chọn | 0 |
| Ứng viên có nguồn hỗ trợ | 4.813 |
| Ứng viên suy ra | 4.881 |
| Cạnh được con người xác minh | 0 |
| Loại nút / loại cạnh có dữ liệu | 6 / 12 |
| Thành phần liên thông yếu | 3 |
| Nút trong thành phần lớn nhất | 5.653 |
| Nút cô lập trong đồ thị đầy đủ | 0 |

Không phát hiện trùng ID, trùng khóa cạnh, endpoint treo, self-loop, cạnh sai hướng, thiếu provenance hoặc xung đột external ID theo phép kiểm tra. Kết quả đo xung đột ID không ước lượng tỷ lệ trùng người theo danh tính ngoài thực tế. Đã đối chiếu 5.667 dòng nút và 9.694 dòng cạnh với bản gốc sau khi đổi run namespace và thêm trường eligibility cùng ID cạnh chuẩn. [Integrity](graph_integrity.csv) · [Số đo đồ thị](graph_statistics.json)

Strict sử dụng cạnh có nguồn hỗ trợ và cạnh human-verified có đủ evidence. Working bổ sung ứng viên suy ra đủ metadata. Catalog được xác định riêng ở những run lịch sử có lớp discovery. Với 342 nghệ sĩ, strict có 280 cặp từ 37 sản phẩm chia sẻ, 280 nghệ sĩ cô lập và thành phần lớn nhất có 31 nghệ sĩ. Working có 455 cặp từ 226 sản phẩm chia sẻ, 155 nghệ sĩ cô lập và thành phần lớn nhất có 154 nghệ sĩ. Có 175 cặp chỉ xuất hiện khi dùng ứng viên suy ra. Cùng mùa thi hoặc thể loại không tạo cạnh cộng tác. [Artist readiness](artist_network_readiness.json)

## Quyền và sử dụng

G0 riêng tư ở `data/snapshots/G0/` mang nguyên trạng quyền của 8.517 cạnh catalog/credit iTunes có quyền lưu trữ đang chờ và 1.177 cạnh Wikimedia phải ghi công. Bản dẫn xuất Wikimedia cục bộ có 489 nút và 1.019 cạnh sau lọc nguồn ở hai đầu cạnh. Phân phối bản dẫn xuất vẫn cần rà soát việc ghi công và điều kiện chia sẻ tương tự. Neo4j báo thiếu cấu hình kết nối. Strategy B và tái dựng không cần thiết sau khi chọn được export phù hợp. [Quyền theo cạnh](source_rights_audit.csv) · [Trạng thái Neo4j](neo4j_snapshot_inventory.csv)

Đã tạo 100 mẫu thực thể và 200 mẫu cạnh phân tầng. Trường người rà soát và quyết định còn trống. Đối với cạnh được thêm nhiều lần trong mã mới, evidence có ID ổn định và giữ nhiều bản ghi. Nhãn mức cạnh cũ tiếp tục được giữ khi thêm evidence. Export cũ được đọc dưới dạng một evidence cho mỗi cạnh. [Kiểm thử](test_results.json) · [Danh mục hình](figure_inventory.json)
