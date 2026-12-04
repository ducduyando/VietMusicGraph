# VietMusicGraph v5 — mức phủ Song của seed

**Run:** `v5-preview-001`, checkpoint 05/11/2026 07:09 UTC.  
**Neo4j snapshot:** `v5-preview-001-private-bfs-5204c946feb5`.

## Kết luận

**Chưa đủ bài cho các Artist seed.** V5 dừng ở 350 API calls trước khi materialize catalog theo batch: `song_offset=0` cho toàn bộ Artist đã lookup, `completed_artist_count=0`. Các số ở cột *Candidate* là Song có explicit `track.artistId` khớp Artist trong response lookup (tối đa 200), **không phải discography đầy đủ**. Cột *Đã nối* đếm candidate đã có cạnh `PERFORMED` tới đúng Artist trong snapshot Neo4j; phần lớn đến từ v2 hoặc anchor Song được thêm khi xử lý featuring.

| Seed | Candidate đúng artistId | Đã nối trong KG preview | Chưa nối từ lookup | Ghi chú |
|---|---:|---:|---:|---|
| MCK / RPT MCK | 58 | 55 | 3 | Chưa hoàn tất |
| Wxrdie | 115 | 66 | 49 | Chưa hoàn tất |
| Low G | — | 0 | — | **Không có Artist node trong v2/v5** |
| Karik | 83* | 0* | 83* | Node tạm v2 và iTunes candidate depth 1 chưa được xác minh/gộp |
| Sơn Tùng M-TP | 73 | 51 | 22 | Chưa hoàn tất |
| Mỹ Tâm | 199 | 68 | 131 | Lookup chạm giới hạn 200 kết quả |
| Hoàng Thùy Linh | 126 | 55 | 71 | Chưa hoàn tất |
| Bích Phương | 168 | 49 | 119 | Lookup chạm giới hạn 200 kết quả |
| Touliver | 82 | 42 | 40 | Chưa hoàn tất |
| Masew | 86 | 38 | 48 | Chưa hoàn tất |
| SlimV | 4 | 4 | 0 | Mọi candidate hiện thấy đã nối, nhưng Album/stage chưa hoàn tất |
| Khắc Hưng | 36 | 36 | 0 | Mọi candidate hiện thấy đã nối, nhưng Album/stage chưa hoàn tất |
| Vũ. | 61 | 43 | 18 | Chưa hoàn tất |
| Tiên Tiên | 78 | 50 | 28 | Chưa hoàn tất |
| Phan Mạnh Quỳnh | 164 | 48 | 116 | Chưa hoàn tất |
| MIN | 92 | 41 | 51 | Chưa hoàn tất |
| Cậu Phát (custom seed) | 91 | 59 | 32 | Chưa hoàn tất |
| tlinh (custom seed) | 90 | 24 | 66 | Lookup chạm giới hạn 200 kết quả |
| Dangrangto (custom seed v4) | 37 | 1 | 36 | Chưa hoàn tất |

\* Karik iTunes candidate `itunes:artist:384038714` có 83 Song candidates trong work nhưng chưa có cạnh `PERFORMED` ở snapshot. Node seed tạm `vmg:artist:3942cd72-193b-4e2d-b928-c9d33030030b` vẫn tách riêng. Cần review identity trước khi gộp; không được tự coi hai node là cùng người chỉ vì cùng tên.

Trong 16 seed gốc, 14 có iTunes Artist profile được chọn và lookup; Karik vẫn cần identity review, Low G chưa có profile trong base v2. File cấu hình hiện chứa thêm Cậu Phát, tlinh và Dangrangto, tổng 19 seed entries. V5 đã chọn profile Dangrangto nhưng chưa crawl xong.

Việc `Đã nối = Candidate` của SlimV/Khắc Hưng chỉ cho biết tập kết quả **hiện thấy** đã được nối; không chứng minh iTunes trả đầy đủ bài, và run vẫn chưa hoàn tất Album/tracklist. Mỹ Tâm, Bích Phương và tlinh có lookup chạm 200 record nên đặc biệt không thể kết luận đầy đủ.

## Vì sao còn thiếu

Scheduler v5 trước bản sửa dành tất cả lượt cho discovery/resolve tên cộng tác; `song_offset` của 93 Artist đã lookup đều bằng 0. Run hết ngân sách 350 API calls với 99 Artist trong queue và 447 occurrence tên featuring chưa xử lý. Bản sửa sau snapshot xen materialization mỗi ba lượt và đã qua test, nhưng **Neo4j snapshot hiện tại chưa phản ánh bản sửa**. Resume sẽ tạo snapshot mới theo content hash, giữ nguyên bản cũ.

Ngay cả sau resume, iTunes lookup `limit=200` và dữ liệu nguồn không chứng minh full discography. Kiểm tra “đủ bài” cần định nghĩa một tập tham chiếu độc lập theo Artist hoặc so sánh catalog nhiều nguồn; hiện chưa có cơ sở để tuyên bố đủ.
