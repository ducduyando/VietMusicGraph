# VietMusicGraph v4 — trạng thái triển khai

Ngày 04/11/2026. Bản v4 kế thừa snapshot Neo4j riêng tư `itunes-v2-pilot-001-private-catalog-all-002`, có biên nhận 1.049 node và 1.132 cạnh. Ngân sách v4 là **tối đa 2.200 node**, đếm riêng run v4. Seed `dangrangto` đã được thêm; 16 profile pilot v2 vẫn được giữ theo iTunes artist ID đã chọn.

## Đã triển khai

- `src/vietmusicgraph/bfs_v4.py`: BFS có frontier theo depth, round-robin giữa Artist cùng depth; tập visited/queued/discovered; checkpoint riêng; dedupe toàn graph; node budget kiểm tra từng node; review queue và discovery path.
- Parser tên cộng tác hỗ trợ `(ft. …)`, `(feat. …)`, `(featuring …)`, nhiều tên ngăn bằng dấu phẩy, `&`, `+`, `x`, `and`, `và`, hoặc dấu chấm phẩy. Các tên trong title chỉ tạo `FEATURED_ON` ứng viên. Artist mới cần một artist ID khớp tên rõ ràng hoặc context cùng `trackId`; tên mơ hồ, vắng mặt hoặc search có khả năng bị cắt được chuyển vào review queue.
- iTunes lookup Song, Album và tracklist nhận limit tối đa 200; response chạm 200 đánh dấu `potentially_truncated`. Giới hạn toàn cục 15 request/phút, retry/backoff/timeout/cache từ adapter hiện có.
- Single vẫn là Song; Album/EP nhiều track là Album. `PERFORMED` chỉ từ `artistId` của track, `RELEASED` từ `artistId` của collection, `CONTAINS` từ tracklist khớp `collectionId`. Không thêm cạnh Artist–Artist.
- `scripts/run_v4.py`: CLI dry-run, crawl, resume, import Neo4j vào run preview v4 riêng. Import dùng MERGE và kiểm tra count; mỗi snapshot mới có run ID hash riêng để resume không ghi đè snapshot cũ. Outputs: `state.json`, `metrics.json`, `review_queue.csv`, `discovery_paths.csv`, `import_receipt.json` khi import thành công.

## Kết quả run thật `v4-preview-001`

- `data/runs/v4-preview-001/metrics.json`: **2.200 node, 1.971 cạnh**, dừng với `node_budget_reached` sau 30 API calls.
- Biên nhận `data/runs/v4-preview-001/import_receipt.json`: `private_preview_imported`, run Neo4j `v4-preview-001-private-bfs-716da97447e4`, count khớp 2.200/1.971.
- Node: 24 Artist, 2.038 Song, 138 Album. So với v2: thêm 7 Artist, 1.144 Song, 0 Album.
- Cạnh: 1.509 `PERFORMED`, 316 `CONTAINS`, 123 `RELEASED`, 23 `FEATURED_ON` ứng viên. `FEATURED_ON` xác minh độc lập: 0. Tám loại quan hệ còn lại chưa có dữ liệu.
- 23 Artist vẫn ở queue, 413 lần xuất hiện tên featuring chưa xử lý, chưa Artist nào hoàn tất toàn bộ các stage. Đồ thị chạm ngân sách khi BFS còn đang diễn ra; **không phải đã crawl xong**.
- 509 node cô lập, gồm 185 từ base v2 và 324 node mới. Một nguyên nhân ở v4 là lookup Artist trả về bài có `artistId` khác Artist đang xét. Sau khi phát hiện, code đã được sửa để chỉ thêm bài khi `artistId` trỏ tới Artist đã có trong graph và có thể tạo cạnh `PERFORMED`. Snapshot đã import là kết quả trước sửa; muốn có snapshot sạch phải tạo run ID mới từ base v2.
- Đây là preview riêng tư, metadata/credit chưa qua manual review và quyền lưu trữ lâu dài chưa được xác nhận. Không tính 1.971 cạnh là cạnh verified của KG chính thức.

## Kiểm thử

- Suite trước khi chạy live: 107 tests, 105 pass, 2 live opt-in skip. Sau sửa lọc `artistId`, nhóm BFS: 15/15 pass.
- Fixture case MCK → “Baby” → Marzuz: phát hiện Marzuz, cùng Song được hai Artist kết nối, cạnh featuring giữ trạng thái cần review. Tests cũng bao phủ tên trùng/vắng mặt, Artist lặp, Song trùng, limit 200, single, node budget, resume và request bị gián đoạn.
- Dry-run offline với fixture nhỏ: 4 node, 4 cạnh, 1 Artist mới, 0 orphan, **không phải dữ liệu live**. Chi tiết trong `reports/v4-offline-dry-run.json`.
- Môi trường agent vẫn không kết nối được Neo4j trực tiếp (`ServiceUnavailable`); Terminal của người dùng đã chạy live và import thành công theo biên nhận trên.

## Cách chạy trong Terminal có kết nối

```bash
.venv/bin/python scripts/run_v4.py --run-id v4-preview-001 --max-nodes 2200 --dry-run
.venv/bin/python scripts/run_v4.py --run-id v4-preview-001 --max-nodes 2200 --max-api-calls 350 --import-neo4j
```

Nếu hết ngân sách API và còn frontier, chạy tiếp:

```bash
.venv/bin/python scripts/run_v4.py --run-id v4-preview-001 --max-nodes 2200 --max-api-calls 700 --resume --import-neo4j
```

Xem tiến độ hoặc trạng thái cuối mà không khởi động run thứ hai:

```bash
.venv/bin/python scripts/v4_status.py
```

Run `v4-preview-001` đã chạm 2.200 node; resume cùng giới hạn sẽ không crawl thêm. Script checkpoint sau mỗi bước; dừng bằng Ctrl+C giữ checkpoint cuối cùng đã hoàn tất. `FEATURED_ON` luôn là candidate; `featured_verified=0` cho tới khi có review/credit độc lập. V4 là preview riêng tư với `usage_status=private_pilot_user_requested_rights_unresolved`; chưa được coi là KG chính thức hoặc cấp quyền công bố lại iTunes metadata.
