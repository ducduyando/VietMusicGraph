# Nhận diện và liên kết thực thể

Bộ từ điển dùng tên chuẩn, alias, văn bản và vị trí ký tự trên nguồn. Liên kết chính xác yêu cầu một ID phù hợp. Ứng viên có từ khóa trùng nhiều ID giữ trạng thái mơ hồ. Các thực thể ngoài từ điển được ghi chờ thẩm định.

Từ điển xử lý cả 1.570 chunk, ghi 31.045 mention đã khử trùng theo khóa span. Trong đó 26.805 đã liên kết và 4.240 mơ hồ. Bổ sung mô hình Qwen2.5-1.5B trên 30 cửa sổ nguồn tối đa 340 ký tự cho 23 phản hồi đúng schema, 51 span của mô hình đã căn lề và 8 ứng viên thực thể ngoài từ điển sau hợp nhất. Cả hai lượt được lưu với vị trí trong tài liệu. Lượt đầu cung cấp cả chunk cho mô hình có 0/30 phản hồi đúng schema.

| Phương pháp | Mẫu held-out | Trùng span dương | Trùng ID / span có thể so |
| --- | ---: | ---: | ---: |
| Từ điển và quy tắc | 12 | 17/17 | 17/17 |
| Zero-shot | 12 | 1/17 | 1/1 |
| Few-shot | 12 | 4/17 | 4/4 |
| Theo ngữ cảnh và từ điển | 12 | 5/17 | 5/5 |

Mẫu dương do bộ từ điển và G0 hỗ trợ, nên ưu thế của từ điển có thiên lệch cấu trúc. Liên kết ID trên các span đã trùng chỉ là phép đo có điều kiện. Đầu ra cục bộ ở `results/initial_extraction/extraction_summary.json`, `results/extraction_validated/extraction_summary.json`, `results/extraction_validated/entity_extraction/method_comparison.csv` và bảng provenance trong `results/extraction_validated/silver_reference/`.
