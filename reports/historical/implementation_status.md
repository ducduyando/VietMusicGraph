# Kết quả triển khai VietMusicGraph mới

Đã xoá toàn bộ nội dung dự án cũ và viết lại source, config, fixtures, tests, scripts
và Cypher từ đầu. Không dùng lại code hay dữ liệu của dự án trước. Thư mục hiện tại
là project root; tạo Git metadata bị sandbox chặn, chưa có repository/commit mới.

## Các bước đã thực thi

| Bước | Kết quả thực tế |
|---|---|
| 1 — Python/network/credentials | Python 3.14.0; 3 host đều resolver failure và connection error; chưa có secrets |
| 2 — Project mới | Source, requirements, env example, 16 seed pending, cấu trúc tối thiểu đã tạo |
| 3 — Spotify client | Unit tests auth/schema/pagination/401/403/429 đạt; live auth thiếu credentials; KG ingestion STOP theo policy |
| 4 — Wikipedia | Client/cache/maxlag/parser đã kiểm thử offline; integration live đã thử và lỗi kết nối |
| 5 — Identity/extraction/dedup | Mapping explicit, không fuzzy merge, các vai trò có evidence, recording semantics và context validation |
| 6 — CSV/metrics | Live xuất header-only; fixture riêng 11 nodes/24 edges; metrics, review, provenance và hashes có sẵn |
| 7 — Neo4j | Script MERGE/constraints/run isolation và driver contract tests; CSV dry-run đạt; chưa kết nối DB thật |
| 8 — Report/decision | STOP; chưa crawl quy mô lớn, chưa có precision thủ công |

## Kiểm chứng

`reports/execution_checks.json` ghi lệnh và exit code đã chạy; các log cạnh file này
là stdout/stderr thực tế. Suite mặc định: 41 tests, 40 đạt và 1 live test skip. Test
MediaWiki live chạy riêng với `VMG_LIVE_INTEGRATION=1` thất bại `connection_error`.
Không biến thất bại này thành pass/fixture. Kiểm tra compile và import dry-run đạt.

Đã thử `pip install -r requirements.txt` trong `.venv` dùng system packages.
requests/pandas/BeautifulSoup có sẵn; pip không tìm/lấy được Neo4j driver qua index
ở môi trường này. Không suy ra package không tồn tại. Chưa xác minh cú pháp Cypher,
transaction rollback hay import lặp trên Neo4j thật; các kiểm tra driver dùng Mock.

## Quyết định STOP và cách mở lại

Phạm vi research KG phân tích và lưu dữ liệu Spotify lâu dài có xung đột với cách
đọc thận trọng [Developer Policy III.13](https://developer.spotify.com/policy) và
[Developer Terms IV.3](https://developer.spotify.com/terms), kiểm tra ngày 04/11/2026.
Đây là căn cứ dừng nhánh nguồn theo yêu cầu người dùng; không có flag bỏ qua. Cần
phạm vi/quyền nguồn được giải quyết trước khi sửa policy gate. Credentials và sửa
mạng riêng lẻ không đủ để quyết định GO.

Sau đó mới xác minh 16 Spotify/Wikipedia identities, chạy pilot recording thật có
quyền dùng, sửa parser trên bảng nguồn, lấy 40 cạnh thật và nhờ người kiểm chứng
ít nhất 37 correct. `uncertain` không tính đúng. Cần ít nhất 10 relation types thật
và dự báo số cạnh từ pilot, không từ fixture, rồi kiểm chứng Neo4j và xem lại quota
node có tính Album. Chưa có cam kết đạt 1,800–2,200 nodes/5,000 edges hay precision
trên 90% khi chưa thu được dữ liệu thật.

Báo cáo chi tiết và 7 câu hỏi khả thi:
[`spotify-smoke-001/smoke_report.md`](../data/runs/spotify-smoke-001/smoke_report.md).
Hướng dẫn cài và lộ trình 7 ngày có điều kiện ở [`README.md`](../README.md).
