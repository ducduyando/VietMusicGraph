# Trích xuất quan hệ

Lượt toàn corpus kết hợp thực thể liên kết duy nhất với dấu hiệu vị từ có hướng và bằng chứng trích đúng từ tài liệu. Mỗi đề xuất giữ nguồn, span và trạng thái ứng viên. Backend kiểm tra loại đầu cuối, hướng cạnh, nguồn và vị trí trích dẫn.

Có 108 hàng bằng chứng qua kiểm tra cho 100 bộ ba. Lượt bổ sung mô hình trên 30 cửa sổ không làm tăng số hàng được chấp nhận. Trong 19 đề xuất quan hệ bị chặn ở lượt kết hợp, 9 thiếu liên kết duy nhất, 6 cần thẩm định nguồn độc lập, 2 sai hướng hoặc loại và 2 thiếu trích dẫn khớp. Held-out có một bộ ba bạc trong 12 mẫu. Quy tắc và few-shot mỗi phương pháp trùng 1/1. Zero-shot và cách theo ngữ cảnh trùng 0/1. Mẫu quá nhỏ để kết luận về khả năng trích xuất quan hệ chung.

Bảng và lập luận truy xuất ở `results/extraction_validated/relation_extraction/` và `results/extraction_validated/extraction_summary.json`. Hàng theo nguồn và trích dẫn nằm cục bộ.
