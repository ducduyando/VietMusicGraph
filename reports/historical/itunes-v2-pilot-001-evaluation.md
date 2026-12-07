# VietMusicGraph — báo cáo pilot v2

**Ngày chạy:** 04/11/2026 (giờ Việt Nam)  
**Run nguồn:** `itunes-v2-pilot-001`  
**Run Neo4j thử nghiệm:** `itunes-v2-pilot-001-private-catalog-all-002`  
**Phạm vi:** 16 nghệ sĩ seed; không crawl quy mô lớn.

## Kết quả chính

Pilot đã truy vấn iTunes cho **16/16 seed**. API iTunes phản hồi trong 127 request, không có 429 hoặc retry. Các host iTunes, Wikipedia và Wikidata đều trả HTTP 200 ở bước kiểm tra kết nối. Wikidata sau đó trả `wikidata_maxlag` cho truy vấn liên quan Cậu Phát; chưa trích xuất được quan hệ xã hội vào đồ thị này.

Lệnh import riêng đã trả `private_preview_imported`. Biên nhận được ghi **sau khi câu truy vấn kiểm tra số lượng trong Neo4j trả về**:

| Node | Số lượng |
|---|---:|
| Artist | 17 |
| Song | 894 |
| Album | 138 |
| Collective / Competition / Event | 0 |
| **Tổng node** | **1.049** |

| Quan hệ | Số cạnh | Căn cứ trong pilot |
|---|---:|---|
| `PERFORMED` | 679 | `artistId` ghi trực tiếp trên track khớp profile đã chọn |
| `CONTAINS` | 316 | Track có `collectionId` khớp tracklist của collection nhiều bài |
| `RELEASED` | 123 | `artistId` của collection khớp profile đã chọn |
| `FEATURED_ON` | 14 | Tiêu đề có `(ft. …)`/`(feat. …)` và tên khớp duy nhất một seed; **chỉ là ứng viên** |
| **Tổng cạnh** | **1.132** | Các cạnh theo schema đã chốt; không cộng cạnh suy diễn Artist–Artist |

Đồ thị có **853 node có ít nhất một cạnh** và **196 node rời** (18,7%). Có 709/894 Song kết nối với ít nhất một node khác; 682 Song có cạnh `PERFORMED` hoặc ứng viên `FEATURED_ON`; 11 Song có từ hai Artist trong các cạnh vai trò này. Đây là mô tả cấu trúc của pilot, **không phải kết quả đánh giá đúng/sai của credit**.

16 profile seed đã được lookup và đưa vào đồ thị thử nghiệm. Profile Wxrdie đã được người dùng xác nhận; **15 profile còn lại được chọn theo kết quả tìm kiếm đầu tiên và đánh dấu `first_result_identity_unreviewed`**. Artist thứ 17 là **Karik**, xuất hiện qua tên featuring khớp seed ngoài nhóm 16; node đó cũng chưa xác minh danh tính. `seed_failures` trong biên nhận là danh sách rỗng.

## Single, album và featuring

Collection một bài được biểu diễn bằng **Song**, không tạo Album node. Collection nhiều bài mới tạo Album và cạnh `Album -[:CONTAINS]-> Song`. Những trường hợp metadata mâu thuẫn được để lại cho review. `Song` đại diện cho bản ghi/recording theo `trackId`, nên các bản thu khác nhau không tự gộp theo tên.

Parser tìm 163 lượt tên trong ngoặc `(ft. …)` hoặc `(feat. …)`. Trong đó 14 lượt khớp duy nhất một seed để tạo `FEATURED_ON` **ứng viên**; 149 lượt không có định danh seed duy nhất và chưa tạo cạnh. Việc đọc ký hiệu trong tiêu đề không thay thế kiểm chứng credit chính thức.

Số **1.048 tài nguyên / 1.118 cạnh** trong `metrics.json` là thống kê discovery thuần từ catalog. Bản dựng import có thêm một Artist ứng viên từ tên featuring và 14 cạnh `FEATURED_ON`, thành **1.049 / 1.132**. Hai tập số liệu đo hai giai đoạn khác nhau, không phải node/cạnh bị mất.

## Đánh giá chất lượng và giới hạn

- **Có thể truy vấn và xem trong Neo4j:** biên nhận import xác nhận số lượng 1.049/1.132 và run ID riêng. Các node có nhãn `VMGPreview`/`VMGSmoke`; dữ liệu không lẫn với KG chính thức.
- **Coverage bước đầu:** 4/12 loại quan hệ có cạnh, chỉ thuộc Artist–Song và Artist–Album–Song. Chưa có `PRODUCED`, `SONGWRITER_OF` hoặc quan hệ Collective/Competition/Event. iTunes không cung cấp producer/songwriter credit đã định danh trong luồng này.
- **Độ chính xác chưa đo:** chưa có 40 cạnh được người đánh giá; không tuyên bố precision >90%. `FEATURED_ON` và 15 profile đầu kết quả tìm kiếm đều cần review.
- **Phạm vi chưa đầy đủ:** mỗi lookup bị giới hạn kết quả; pilot chỉ lookup tracklist của tối đa 2 collection nhiều bài mỗi profile. 196 node rời và 185 Song chưa nối phản ánh một phần thiếu liên kết, không chứng minh chúng không có album/nghệ sĩ.
- **Quyền sử dụng:** đây là bản Neo4j riêng tư theo yêu cầu người dùng, với `usage_status=private_pilot_user_requested_rights_unresolved`. Quyền lưu metadata iTunes lâu dài hoặc phát hành lại chưa được xác minh. Không có audio preview hay artwork trong graph.

`nodes.csv` và `edges.csv` của run nguồn vẫn chỉ có header vì chúng dành cho **KG đã duyệt**. `metrics.json` của run nguồn vì vậy báo 0 node/0 cạnh được chấp nhận và quyết định `STOP` cho mở rộng chính thức. Kết quả đó không phủ nhận bản preview đã được import vào Neo4j.

## Quyết định và bước tiếp theo

**CONDITIONAL GO cho đồ thị thử nghiệm riêng tư; STOP cho full crawl/KPI chính thức.** Mục tiêu 2.000+ node, 5.000+ cạnh và ít nhất 10 loại quan hệ chưa đạt bằng dữ liệu đã xác minh.

1. Kiểm tra thủ công 15 profile chọn theo kết quả đầu, đặc biệt các tên trùng; giữ mapping review có bằng chứng.
2. Lấy mẫu 40 cạnh phân tầng theo `PERFORMED`, `CONTAINS`, `RELEASED`, `FEATURED_ON`; cần ít nhất 37 cạnh đúng để qua cổng pilot.
3. Xác minh 14 cạnh featuring và xử lý 149 tên chưa khớp bằng nguồn credit rõ ràng; không nâng ứng viên thành fact tự động.
4. Mở rộng tracklist có kiểm soát sau khi đánh giá coverage; bổ sung Wikipedia/Wikidata và nguồn credit/sự kiện phù hợp để đạt các loại quan hệ còn thiếu.
5. Làm rõ quyền lưu và tái sử dụng metadata iTunes trước khi chuyển dữ liệu thử nghiệm thành KG chính thức hoặc chia sẻ graph.

**Bằng chứng nội bộ:** `data/runs/itunes-v2-pilot-001/metrics.json`, `adapter_status.json`, `environment.json`, `reports/itunes-v2-pilot-001-private-catalog-all-002-import.json`. Biên nhận import là xác nhận sau truy vấn count của script; môi trường agent hiện không mở được kết nối Neo4j để thực hiện một truy vấn độc lập thứ hai.
