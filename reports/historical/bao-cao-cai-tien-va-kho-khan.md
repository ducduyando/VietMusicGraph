# VietMusicGraph — Báo cáo cải tiến và khó khăn

Ngày đối chiếu 04/12/2026. Báo cáo tổng hợp từ các bản chụp dữ liệu (snapshot), kết quả kiểm tra và biên nhận import có trong dự án. Các số liệu dưới đây thuộc từng lần chạy cụ thể. Việc dọn thư mục và chạy lại bộ kiểm thử được thực hiện ngày đối chiếu.

## Kết quả chính

Từ bản dựng lại V1 đến lần chạy `vmg-v1.4-competition-006`, đồ thị tăng từ **4.688 lên 5.667 nút** và từ **5.383 lên 9.694 cạnh**. Bản cuối có 342 nghệ sĩ, 4.876 bài hát hoặc tiết mục, 354 album hoặc sân khấu, 72 tập thể, 10 mùa thi và 13 thể loại. Mọi nút đều tham gia ít nhất một quan hệ. Trong 9.694 cạnh, **4.813 có nguồn hỗ trợ và 4.881 được suy luận**. Cả hai nhóm vẫn mang trạng thái ứng viên, với 0 cạnh được đánh dấu đã xác minh thủ công.

| Mốc dữ liệu | Nút | Cạnh | Thay đổi đáng chú ý |
|---|---:|---:|---|
| V1 dựng lại | 4.688 | 5.383 | Dựng đồ thị từ bản ghi iTunes và các phiên bản Wikipedia đã lưu |
| V1.1 recovery | 4.932 | 7.415 | Mở rộng dữ liệu collection, tạo cơ sở đối soát album |
| V1.2 reconciliation | 5.057 | 7.799 | Khôi phục quan hệ thí sinh, đội và huấn luyện viên qua bốn mùa Rap Việt |
| V1.3 graph fix | 5.168 | 8.598 | Bổ sung 111 album có danh sách bài chưa đầy đủ, chuẩn hóa tên 28 đội |
| V1.4 live-001 | 5.267 | 8.864 | Bản cơ sở cho đợt mở rộng dữ liệu chương trình |
| V1.4 competition-006 | 5.667 | 9.694 | Bảo toàn bản cơ sở, thêm 400 nút và 830 cạnh |

## Những cải tiến giải quyết được vấn đề gì?

### 1. Phân biệt quan hệ trong catalog với vai trò âm nhạc

Một bài xuất hiện trên trang nghệ sĩ là tín hiệu để khám phá catalog. Để xác định người biểu diễn, nhà sản xuất hoặc tác giả, pipeline còn cần bằng chứng về vai trò. Bản V6.1 layered lưu riêng 1.437 liên kết catalog và 1.014 cạnh ngữ nghĩa để người dùng vẫn duyệt được đường nghệ sĩ–bài–album. Pilot V6.2 đối chiếu mã bản thu iTunes trước khi dùng thông tin vai trò từ Wikidata. Nhánh dựng lại V1 cho phép suy luận từ vai trò đã cấu hình, đồng thời ghi rõ mức bằng chứng trên từng cạnh. Vì vậy khi thống kê credit, người đọc có thể lọc theo nguồn và trạng thái. [Báo cáo V6.1 layered](v61-layered-improvement-report.md) · [Báo cáo dựng lại V1](vmg-rebuild-v1-002-detailed-vi.md)

### 2. Khôi phục đường nghệ sĩ–album–bài hát

V1.2 đối soát 209 album. Cả 209 đều có bài qua quan hệ CONTAINS và cả 204 album thương mại đều có nghệ sĩ phát hành. Tuy nhiên, vẫn còn 2.801 bài nằm ngoài album. Nguyên nhân quan trọng là quy tắc cũ chờ đủ tracklist mới tạo album. V1.3 cho phép tạo album một phần khi mã collection, nghệ sĩ album và mã bài hiện có khớp nguồn. Cờ `tracklist_complete=false` giúp người dùng nhận ra mức độ đầy đủ ngay khi truy vấn.

Thay đổi này nối thêm 688 bài vào 111 album, giảm số bài ngoài album xuống 2.113. Trong số còn lại có 1.219 đĩa đơn một bài được mô hình hóa trực tiếp bằng nút Song. Truy vấn đọc lại V1.3 từ Neo4j xác nhận album *99%* của RPT MCK nối tới 16 bài và *420ent.* của Wxrdie nối tới 17 bài. Hai đường này đã tồn tại ở V1.2. [Truy vấn nghiệm thu V1.3](../cypher/graph_fix_v13.cypher)

### 3. Khôi phục đội thi và phân biệt các mùa

Bộ đọc bảng Rap Việt ban đầu lấy được nhóm vào chung kết nhưng bỏ sót cột đội ở vòng chinh phục. V1.2 xử lý cả ô gộp theo hàng và cột của bốn mùa. Pipeline đối chiếu được 130 thành viên đầu vào. Số đội huấn luyện viên thiếu liên kết với chính huấn luyện viên giảm từ 7 xuống 0. Bảy trường hợp tên lặp vẫn cần rà soát danh tính. V1.3 bổ sung tên chương trình và mùa vào nhãn 28 đội, giữ nguyên định danh để các truy vấn đã lưu tiếp tục dùng được. [Quy trình đối soát V1.2](../scripts/run_reconciliation_v12.py)

V1.4 mở rộng sang bảng thí sinh và bảng tiết mục. Bản cuối bao phủ 10 mùa. Trong sáu nguồn được xử lý ở lượt tiếp nối, năm nguồn dùng phiên bản MediaWiki đã lưu và một nguồn được lấy trực tiếp cho *Em Xinh Say Hi* mùa 1. Bản thu phòng thu và tiết mục biểu diễn có định danh riêng, giúp truy ngược đội hình biểu diễn về đúng sân khấu. [Danh mục mùa thi](../config/competition_seeds_v14.csv)

## Khó khăn khi triển khai và giới hạn còn lại

| Khó khăn quan sát được | Cách dự án xử lý | Hệ quả khi sử dụng |
|---|---|---|
| Nghệ danh trùng giữa các mùa, liên kết Wikipedia có thể trỏ tới nhóm | Giữ ứng viên theo nguồn, đưa trường hợp mơ hồ vào hàng đợi duyệt. Với Low G và Shiki, khóa mã nghệ sĩ theo hồ sơ đã xác nhận | Có thể theo dõi nghệ sĩ qua nhiều lượt thu thập. Tên hiển thị đơn lẻ vẫn chưa đủ để hợp nhất hai người |
| Thiếu tracklist hoặc metadata loại phát hành mâu thuẫn | Đối chiếu mã collection và mã bài, ghi rõ album một phần | Tại V1.3, 571 bài cần tra cứu thêm theo thị trường, 306 bài cần rà soát loại phát hành |
| DNS từng chặn truy cập trước khi gửi HTTP | Lưu checkpoint để tiếp tục, phân biệt bản ghi đọc lại từ cache với phản hồi trực tiếp | V1 ban đầu chỉ chạy lại dữ liệu đã lưu. Lượt competition-006 ghi nhận 13/13 yêu cầu iTunes thành công |
| Giao diện Neo4j có thể hiển thị thiếu đường nối hoặc trộn nhiều snapshot khi truy vấn rộng | Lọc cùng run_id trên nút và cạnh, truy vấn đường đi cụ thể và đối chiếu số đếm sau import | Biên nhận đã lưu của competition-006 ghi private_preview_imported với 5.667 nút và 9.694 cạnh. Báo cáo sử dụng biên nhận này, chưa truy vấn lại dịch vụ ngày đối chiếu |
| Metadata iTunes còn chờ xác định quyền phân phối lại | Giữ snapshot và dữ liệu nguồn trong vùng dữ liệu nội bộ | Số liệu tổng hợp có thể dùng để đánh giá tiến độ. Việc công bố bộ dữ liệu thô vẫn cần xem xét riêng |

## Dọn thư mục và kiểm chứng

Đã xóa 114 file bytecode Python, 6 file metadata Finder và 1 cache phông chữ Matplotlib, tổng cộng 1.524.554 byte ngoài môi trường ảo. Đã thêm thư mục cache phông chữ vào quy tắc bỏ qua của Git. Các snapshot, checkpoint và biên nhận import là căn cứ tái lập số liệu nên được giữ lại.

Bộ kiểm thử được chạy bằng lệnh dưới đây. Kết quả ghi nhận 188 ca, gồm 186 ca đạt và 2 ca bỏ qua.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -q
```

Để đối chiếu bản cuối trên máy có dữ liệu nội bộ, xem `metrics.json`, `smoke_report.md` và `import_receipt.json` trong `data/runs/vmg-v1.4-competition-006/`. README còn mô tả thời điểm DNS bị chặn. Các số liệu 10 mùa và kết quả import trong báo cáo này lấy từ sản phẩm của lượt chạy đã tiếp tục sau đó.
