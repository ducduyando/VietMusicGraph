# Làm giàu đồ thị tri thức

| Snapshot | Thực thể | Cạnh ngữ nghĩa | Thành phần liên thông yếu |
| --- | ---: | ---: | ---: |
| G0 | 5.667 | 9.694 | 3 |
| G1 | 5.667 | 9.775 | 2 |
| G2 | 5.667 | 9.775 | 2 |

108 hàng được nhập gồm 81 cạnh ứng viên mới và 27 bằng chứng bổ sung. Không tạo thực thể mới. G2 qua kiểm tra schema và đối chiếu span chính xác, giữ toàn bộ cạnh đủ điều kiện từ G1 và giữ provenance có sẵn. Trạng thái ứng viên, đánh giá nguồn và quyền nguồn vẫn được biểu diễn độc lập. Quy trình chưa có người rà soát các cạnh mới.

Run gốc `complete-research-001` đóng băng snapshot G1/G2 bằng phương pháp từ điển và quy tắc. Kết quả mô hình trên cửa sổ nguồn được lưu như thí nghiệm độc lập. G1/G2, evidence, manifest và checksum nằm cục bộ trong `data/snapshots/`. Bảng tổng hợp đã rà soát có trong Git. [So sánh snapshot](metrics/graph_comparison.csv) · [Tóm tắt làm giàu](metrics/graph_enrichment_summary.json).
