# Câu hỏi bảo vệ

1. **Vì sao dùng snapshot khôi phục?** Snapshot có provenance, dữ liệu thật và schema đã được đối chiếu. Tái thu thập có thể thay đổi revision và giảm khả năng tái hiện.
2. **G2 đã được xác minh chưa?** G2 qua kiểm tra cấu trúc, hướng quan hệ, danh tính và trích dẫn. G2 vẫn mang trạng thái ứng viên.
3. **Nguồn nào có quyền lưu trữ hạn chế?** Graph gốc có cạnh phụ thuộc catalog iTunes. Corpus Wikimedia phải giữ trích dẫn và nghĩa vụ ghi công.
4. **Hai người cùng tên được xử lý ra sao?** Các ứng viên được giữ riêng và đối chiếu loại, ID nguồn và ngữ cảnh. Trường hợp thiếu căn cứ ở hàng đợi rà soát.
5. **Vì sao chọn 1.5B?** Đây là kết quả trên 30 đoạn development mỗi mô hình. 1.5B có nhiều đáp án đúng schema hơn và nhiều span khớp nhãn bạc hơn.
6. **Nếu mô hình trả JSON hợp lệ thì kết quả có đúng không?** Validity chỉ xác nhận cấu trúc. Độ đúng còn phụ thuộc span, danh tính, hướng cạnh và bằng chứng.
7. **Gold và silver khác nhau ở đâu?** Silver dùng phép so khớp cục bộ và cue có sẵn. Gold cần người chú thích độc lập. Một nhãn vắng mặt trong silver là chưa biết.
8. **Làm sao tránh rò rỉ extraction test?** Chia theo trang và giữ nguyên split. Chọn mô hình trên development trước khi chạy held-out.
9. **Có phải tất cả 1.570 chunk đều chạy SLM?** Toàn bộ chạy dictionary và rule. SLM chỉ chạy subset đã đo, với đơn vị cửa sổ được ghi trong báo cáo.
10. **Bằng chứng mới có làm tăng số cạnh không?** Quan hệ trùng khóa giữ ID và thêm bằng chứng. Chỉ quan hệ mới làm tăng số cạnh.
11. **Định nghĩa cộng tác là gì?** Hai nghệ sĩ chia sẻ sản phẩm có credit đủ điều kiện. Cùng thể loại hay mùa thi không tạo cạnh cộng tác.
12. **Tại sao dùng hai chính sách mạng?** Strict giữ quan hệ có nguồn hỗ trợ. Working thêm ứng viên suy ra để thấy mức nhạy của kết quả.
13. **Tại sao không lấy đường đi toàn mạng?** Nhiều cặp không liên thông. Báo đường đi trên LCC cùng độ phủ và global efficiency toàn mạng.
14. **Chỉ số sigma có đủ kết luận small-world?** Cần xem clustering, đường đi, độ phủ thành phần và kết quả từ hai null. Dữ liệu chọn lọc hạn chế khả năng khái quát.
15. **PageRank có biểu thị độ nổi tiếng không?** Nó đo vị trí cấu trúc trong projection và phụ thuộc quan sát, trọng số cùng trạng thái cạnh.
16. **Cộng đồng và nucleus có ý nghĩa gì?** Cụm là kết quả thuật toán trên mạng. Nucleus và bridge được xác định bằng k-core, centrality và kết nối xuyên cụm.
17. **GraphRAG xử lý câu sai tiền đề thế nào?** Truy vấn theo schema và bằng chứng. Nếu điều kiện không được thỏa, đáp án ghi nhận thiếu căn cứ.
18. **89,4% F1 có phải độ chính xác trên câu hỏi thật không?** Đó là macro F1 trên test dẫn xuất từ graph. Cần benchmark do người soạn để đánh giá câu hỏi mở.
19. **Ứng dụng có cần Neo4j không?** Hiện dùng repository cục bộ để đọc snapshot và tài liệu. Các endpoint cùng chính sách quyền vẫn hoạt động.
20. **Có thể công bố toàn bộ payload không?** Cần xem quyền từng nguồn. Chỉ code, báo cáo tổng hợp và hình đã rà soát được đưa vào commit.
