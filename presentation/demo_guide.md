# Demo tái hiện

Khởi động ứng dụng bằng hướng dẫn [Ứng dụng](../app/README.md). Dùng G0 working làm điểm bắt đầu. `scripts/select_demo_examples.py` tạo danh sách demo cục bộ từ PageRank và benchmark GraphRAG đã đo. Kết quả nằm trong `results/application/demo_examples.json`.

1. Mở nghệ sĩ được chọn từ bảng PageRank. Xem vị trí xếp hạng, cộng đồng, sản phẩm, cộng tác viên và ego graph.
2. Mở cộng đồng của nghệ sĩ và đối chiếu thành viên với đại diện cộng đồng.
3. Dùng ví dụ nhiều hop đã chọn. Lần theo hướng cạnh, mở bằng chứng và kiểm tra nguồn.
4. Dùng ví dụ số liệu mạng, rồi dùng câu hỏi có thực thể thiếu. Kiểm tra câu trả lời nêu rõ căn cứ hoặc abstention.

Lặp lại với G2 và strict. Dùng màn hình cục bộ vì màu sắc và tooltip có thể hiển thị metadata chịu giới hạn phân phối.
