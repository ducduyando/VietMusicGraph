# Hướng dẫn gán nhãn Phase 1

Đơn vị gán nhãn là đoạn văn bản UTF-8 đã chuẩn hóa NFC. Offset bắt đầu từ 0, theo ký tự Unicode, với điểm kết thúc không bao gồm. Sample lưu offset trong tài liệu. Dùng offset cục bộ trong sample nếu ghi span vào trường `entities` và ghi rõ quy ước trong bản xuất gold.

- Dùng sáu loại thực thể Artist, Song, Album, Collective, Competition và Genre. Producer, rapper, nhạc sĩ và ca sĩ là vai trò của Artist.
- Bắt đầu và kết thúc ở tên thực thể đầy đủ. Giữ dấu và phần tên sân khấu có nghĩa. Bỏ dấu ngoặc kép bao ngoài tiêu đề. Ghi bí danh như một mention riêng khi văn bản nêu bí danh rõ ràng.
- Dùng ngữ cảnh để phân biệt Song với Album cùng tên. Đánh dấu mơ hồ khi thiếu ngữ cảnh. Ghi chú các trường hợp lồng nhau và chọn span cụ thể nhất có thể chứng minh.
- Dùng đúng hướng trong schema. `SONGWRITER_OF` đi từ Artist đến Song. `AFFILIATED_WITH` đi từ Artist đến Collective. `CONTAINS` đi từ Album đến Song. Ghi đoạn bằng chứng cho mỗi quan hệ.
- Chỉ gán quan hệ khi có dẫn chứng trong ngữ cảnh đủ rõ. Cùng xuất hiện, cùng thể loại, cùng chương trình hoặc có từ khóa chung chưa đủ xác định credit. Giữ các mẫu âm và trường hợp mơ hồ.
- Trường danh sách rỗng trong candidate là chưa gán nhãn. Reviewer, thời gian và quyết định được bổ sung trong bản gold riêng. Không dùng mẫu test để chọn prompt hoặc ngưỡng.

Các quyết định rà soát G0 gồm correct, incorrect, ambiguous và insufficient evidence. Tài liệu, revision và URL ghi công là phần của nguồn gốc dữ liệu. [Schema đồ thị](GRAPH_SCHEMA.md).
