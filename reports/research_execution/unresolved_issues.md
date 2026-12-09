# Giới hạn và công việc còn mở

| Hạng mục | Kết quả đã có | Phần còn thiếu và nguyên nhân |
| --- | --- | --- |
| Gold NER, liên kết và RE | Nhãn bạc dương có provenance, hàng đợi thẩm định và phép đo trên held-out | Thiếu người gán nhãn và đối soát độc lập, nên chưa thể báo precision/recall/F1 hoặc độ chính xác tổng quát |
| Trích xuất mô hình theo corpus | 30 cửa sổ nguồn, 23 phản hồi đúng schema, 8 ứng viên mới | Chưa chạy trên phần corpus còn lại. Lượt toàn chunk có 0/30 đầu ra hợp schema. Lượt cửa sổ không thêm quan hệ đủ điều kiện |
| Quan hệ G2 | Schema và trích dẫn đối chiếu đúng nguồn | 81 cạnh mới vẫn là ứng viên và chờ người rà soát |
| QA sinh câu trả lời | M0–M2 đã sinh trên sáu câu chung, M3–M7 chấm trên 85 câu G0 | Chưa có đủ lượt sinh trên toàn tập hoặc bộ câu QA độc lập. Điểm dẫn xuất từ đồ thị có độ lệch do mẫu sinh từ chính đồ thị |
| Hiệu quả làm giàu trên QA | 70 mục test làm đối chứng G0/G2, F1 không đổi | Bộ câu được tạo từ G0 nên thiếu câu tập trung vào 81 cạnh mới |
| Phân tích mạng | Có hai chính sách cạnh, null theo ER và bảo toàn bậc, nhiều seed/phân giải cộng đồng | Độ phủ nguồn ảnh hưởng kết quả. Chiếu credit thành clique có thể làm tăng clustering. Null ER có cấu trúc thành phần khác xa mạng thật |
| Ứng dụng | Năm màn hình đã thử trên Chromium desktop/mobile và hai snapshot | Chưa có đánh giá người dùng hoặc đo tải nhiều phiên. Trả lời dùng phương pháp xác định cục bộ |
| Neo4j và các API live | Ứng dụng và kết quả sử dụng snapshot local | Kiểm tra live Neo4j, iTunes và Wikimedia nằm ngoài lượt offline và không có cấu hình live trong lượt này |
| Hồ sơ nộp | Bài báo và slide đã biên dịch, có kịch bản và bộ câu bảo vệ | Bản thảo còn placeholder tên và đơn vị nhóm do thông tin tác giả chưa được cung cấp. Kịch bản demo đã thử trong Chromium, chưa có video trình bày có giọng thuyết minh |
| Công bố | Mã và số liệu tổng hợp đã chuẩn bị cho Git | Quyền phân phối archive, payload và dữ liệu cấp từng cạnh chưa được cấp. Bản thảo chưa nộp ra ngoài |
