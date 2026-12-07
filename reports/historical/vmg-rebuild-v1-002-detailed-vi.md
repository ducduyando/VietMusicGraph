# Báo cáo chi tiết VietMusicGraph Fresh Rebuild V1

**Run:** `vmg-rebuild-v1-002`  
**Ngày đối chiếu:** 09/11/2026  
**Nguồn số liệu:** `data/runs/vmg-rebuild-v1-002/` và checkpoint nguồn v5.  
**Kết luận:** **CONDITIONAL GO** cho khám phá nội bộ; chưa đủ điều kiện xem là KG credits đã xác minh hoặc công bố.

## 1. Phạm vi thực thi

Pipeline V1 dựng graph riêng từ bản ghi iTunes và revision Wikipedia đã giữ lại. Nó không copy các cạnh từ snapshot v6/v7. Không sử dụng Spotify, MusicBrainz hay Apple Music Developer API. Lần chạy này là **replay**, không có HTTP live mới: DNS của `itunes.apple.com`, `vi.wikipedia.org` và `www.wikidata.org` đều lỗi trong môi trường chạy. Vì vậy đây là kiểm chứng parser, attribution và BFS trên dữ liệu nguồn cũ, chưa phải pilot live đạt yêu cầu.

Danh sách cấu hình gồm 22 Artist seeds, trong đó 16 seed gốc được chọn làm điểm khởi đầu. Có thêm 5 Competition seeds: Rap Việt mùa 1–4 và Anh Trai Say Hi mùa 1. BFS dùng nguồn Artist gốc, Competition và tên featuring; checkpoint có thể tiếp tục.

## 2. Quy mô và cấu trúc

| Node type | Số node |
|---|---:|
| Artist | 160 |
| Song | 4.449 |
| Album | 55 |
| Collective | 19 |
| Competition | 5 |
| Genre | 0 |
| **Tổng** | **4.688** |

Trong 55 Album có 50 Album/EP thương mại và 5 Live Stage của Anh Trai Say Hi. Trong 4.449 Song có 4.394 bản ghi thương mại và 55 tiết mục live. Không có Event node hoặc `VMGCatalogLink`.

| Relationship | Số cạnh | Tình trạng chính |
|---|---:|---|
| PERFORMED | 4.306 | 4.162 suy ra bằng fixed role; 144 từ cột lineup Wikipedia |
| PRODUCED | 230 | Toàn bộ là fixed-role inference |
| FEATURED_ON | 220 | Toàn bộ từ ký hiệu featuring trong tên bài |
| CONTAINS | 440 | Tracklist iTunes hoặc bảng Live Stage |
| RELEASED | 50 | Metadata collection artist |
| AFFILIATED_WITH | 70 | Bảng team/lineup |
| CONTESTANT_IN | 32 | Bảng chương trình |
| COACH_IN | 15 | Bảng chương trình |
| JUDGE_IN | 7 | Bảng chương trình |
| COACHED_BY | 8 | Cặp thí sinh–coach cùng dòng bảng |
| STAGE_OF | 5 | Live Stage thuộc một mùa |
| SONGWRITER_OF | 0 | Chưa có tác giả rõ ràng trong nguồn đã xử lý |
| HAS_GENRE | 0 | Cache iTunes cũ đã bỏ trường genre |
| **Tổng** | **5.383** | **11/13 loại có dữ liệu** |

Các con số trên là số cạnh trong **preview**, không phải 5.383 quan hệ đã được xác minh. Có **4.612 `inferred_candidate`**, **771 `source_supported_candidate`**, **0 `human_verified`**. Nhóm `source_supported_candidate` cũng cần rà soát ngữ cảnh và nguồn trước khi sử dụng như một sự thật đã duyệt.

## 3. Độ phủ Artist và Song

Replay thực hiện 91 lượt lookup Artist–Song, 91 lượt lookup Artist–Album và 471 lượt thử đối chiếu tracklist từ checkpoint nguồn. 91 Artist có trạng thái đã xử lý trong BFS; frontier hiện bằng 0. Có 69 đường discovery được ghi lại. 4.440/4.449 Song có ít nhất một cạnh vai trò (`PERFORMED`, `PRODUCED` hoặc `FEATURED_ON`); 9 Song còn lại được giữ nhờ `CONTAINS`. Vì thế số node cô lập bằng 0. **Tính kết nối này phụ thuộc nhiều vào các cạnh suy ra**, không chứng minh credit chính thức.

| Seed gốc | Song trong lookup nguồn | Album có tracklist giữ lại | Đánh giá |
|---|---:|---:|---|
| RPT MCK | 58 | 1 | Lookup đã xử lý; chưa chứng minh đầy đủ |
| Wxrdie | 115 | 1 | ID 1452734309 được khóa; chưa chứng minh đầy đủ |
| Low G | — | 0 | Chưa xác định iTunes Artist ID |
| Karik | 83 | 0 | 12 collection đã thấy nhưng thiếu tracklist giữ lại |
| Sơn Tùng M-TP | 73 | 2 | Chưa chứng minh đầy đủ |
| Mỹ Tâm | 199 | 1 | Kết quả cũ từng chạm giới hạn 200, có thể bị cắt |
| Hoàng Thùy Linh | 126 | 2 | Chưa chứng minh đầy đủ |
| Bích Phương | 168 | 3 | Kết quả cũ từng chạm giới hạn 200, có thể bị cắt |
| Touliver | 82 | 2 | Cạnh PRODUCED chỉ là fixed-role inference |
| Masew | 86 | 3 | Cạnh PRODUCED chỉ là fixed-role inference |
| SlimV | 4 | 0 | Độ phủ thấp, cần kiểm tra profile/nguồn |
| Khắc Hưng | 36 | 2 | Cạnh PRODUCED chỉ là fixed-role inference |
| Vũ. | 61 | 3 | Chưa chứng minh đầy đủ |
| Tiên Tiên | 78 | 2 | Chưa chứng minh đầy đủ |
| Phan Mạnh Quỳnh | 164 | 2 | Chưa chứng minh đầy đủ |
| MIN | 92 | 2 | Chưa chứng minh đầy đủ |

15/16 seed gốc có ID và bản ghi để replay. Các seed thêm: tlinh, dangrangto, 2pillz và Marzuz đã có lookup trong graph; Cậu Phát có ID trong cấu hình nhưng chưa được crawl ở pilot chọn 16 seed; Shiki chưa khóa ID. Không thể kết luận danh sách bài của bất kỳ Artist nào đã đầy đủ chỉ từ iTunes `/lookup`.

**Giới hạn album:** 50 Album/EP thương mại đã tạo có số track giữ lại khớp `trackCount` của chính collection đó. Tuy nhiên, 421 collection khác bị đưa vào review vì checkpoint không còn bản ghi tracklist; chúng không được tạo Album node. 50/50 chỉ đo tính đầy đủ của *nhóm album đã có bản ghi*, không đo catalog tổng thể.

## 4. Competition, team và tiết mục

Parser đọc 117 fact candidates từ Wikipedia và tạo 5 Competition nodes. Số cạnh `CONTESTANT_IN` theo mùa: Rap Việt mùa 1 **4**, mùa 2 **1**, mùa 3 **4**, mùa 4 **0**; Anh Trai Say Hi mùa 1 **23**. Đây là độ phủ của những bảng đã xử lý, không phải danh sách thí sinh đầy đủ.

Rap Việt mùa 3 có 3 cặp thí sinh–coach rõ trong bảng chung kết. Team nodes được tạo từ thông tin coach cùng dòng, có scope mùa. Cache hiện tại không có bảng tiết mục Rap Việt theo từng vòng; **chưa thể truy vấn Rap Việt mùa 3 → vòng → Song → performer**.

Anh Trai Say Hi mùa 1 có 5 Album `competition_stage`, 55 Song `competition_live` và 144 cạnh `PERFORMED` độc nhất dựa vào cột thành viên. Parser ghi 147 lượt lineup trước khi khử trùng; 73 dòng bị loại/không đủ cấu trúc. Các tiết mục live có ID nội bộ, không bị gộp với bản thu iTunes cùng tên.

## 5. Chất lượng dữ liệu và danh tính

Không có node ID trùng, cạnh trùng, endpoint treo, Event node hay cạnh `VMGCatalogLink`. Bộ dựng đã khử 530 lượt thêm node và 517 lượt thêm cạnh trùng. Tuy nhiên, chất lượng ngữ nghĩa còn hạn chế:

1. `PERFORMED`/`PRODUCED` từ iTunes là **default-role inference** khi track.artistId khớp Artist đã chọn. Nó không phải credit theo từng bản thu. Toàn bộ 230 `PRODUCED` thuộc lớp này.
2. 220 `FEATURED_ON` đến từ ký hiệu `feat.`/`ft.` trong tiêu đề; không phải official featured credit.
3. Candidate review còn 748 lần xuất hiện tên chưa resolve. Không dùng những tên này để tự merge Artist.
4. Low G chưa có ID; tìm `Low G`/`LowG` và đối chiếu bài hát mới được kiểm thử bằng fixture, chưa chạy live. Shiki chưa có ID; các identity collaborator cũ vẫn cần audit chọn mẫu.
5. Replay tạo 36 Artist nodes mang `bfs_depth=2` qua cạnh featuring dù `max_depth=1` chặn enqueue/crawl. Đây là lỗi kiểm soát phạm vi materialize: các Artist đó **chưa được crawl ở depth 2**. Cần chặn tạo node trước khi kiểm tra depth, hoặc báo riêng discovery-only candidates.
6. Báo cáo `lookup_limit_hit=False` của replay chưa đáng tin cho Mỹ Tâm, Bích Phương và tlinh: metric v5 từng ghi response 200 cho các ID này. Cần kế thừa cờ truncation từ source receipt gốc.
7. Genre bằng 0 vì bản ghi iTunes cũ đã được lọc trước khi giữ `primaryGenreName`; mã mới đã cho phép field này cho run live nhưng chưa có dữ liệu live để kiểm tra.

**Chưa có manual precision evaluation**, nên không thể tuyên bố độ chính xác trên 90%.

## 6. Nguồn, quyền sử dụng và Neo4j

5.047 cạnh mang `storage_rights=pending` do phụ thuộc metadata iTunes. 336 cạnh Wikipedia mang điều kiện ghi nguồn và ghi công CC BY-SA. Đây là private preview, chưa có cơ sở để công bố hoặc tái phân phối như một KG mở. `source_url`, `source_record`, `evidence`, `attribution_method`, `validation_status`, `storage_rights` và `run_id` được giữ trên cạnh.

`metrics.json` được ghi trước khi import và còn báo `not_imported/ServiceUnavailable`. Sau đó, `import_receipt.json` được tạo với trạng thái `private_preview_imported`, `4.688 nodes`, `5.383 edges` và dataset hash `527cc428848cf75b09c884f49b4167279cbcb9c944898d6174463bd8d1f953e2`. Receipt chứng minh script import đã nhận đủ count **tại thời điểm ghi receipt**. Lần truy vấn chỉ đọc ngày 09/11/2026 từ môi trường này vẫn lỗi `ServiceUnavailable`, nên chưa xác nhận lại trực tiếp trạng thái Neo4j hiện thời.

## 7. Kiểm thử và nghiệm thu

Suite chạy **160 tests OK, 2 skipped**. Acceptance A–R: **11 PASS, 4 PARTIAL, 3 BLOCKED**; xem `acceptance.json`. Các mục chặn chính: Low G identity live, Rap Việt mùa 3 stage/performance path và HAS_GENRE từ metadata thật. Các mục một phần: Shiki/override, tracklist coverage tổng thể, team–coach Rap Việt và live Competition Artist BFS.

## 8. Quyết định và bước tiếp theo

**CONDITIONAL GO** cho graph khám phá riêng tư: có dữ liệu đa nguồn, 0 node cô lập và đường Artist–Song–Competition truy vấn được. **Chưa GO** cho KG credits chính thức hoặc full crawl dựa vào số cạnh hiện có, vì 85,7% cạnh là suy ra và chưa có pilot live trong run này.

Ưu tiên tiếp theo:

1. Sửa depth gate trước khi materialize Artist, rồi tạo run mới để đo BFS depth chính xác.
2. Chạy run live từ Terminal có mạng; lấy lại genre và tracklist, đồng thời kế thừa cờ 200-result truncation.
3. Resolve Low G bằng hai truy vấn và ngữ cảnh bản thu; khóa ID sau khi có bằng chứng. Rà soát Shiki và identity collaborator mơ hồ.
4. Bổ sung nguồn Rap Việt theo mùa/vòng có lineup rõ; không suy diễn từ bảng chung kết.
5. Lấy mẫu phân tầng các cạnh inferred và source-supported để đánh giá precision. Chỉ nâng `human_verified` sau khi kiểm tra thực.
6. Xác nhận quyền lưu lâu dài dữ liệu iTunes trước khi phát hành KG; kiểm tra lại count Neo4j khi kết nối được.

## 9. Tệp tái hiện

- `data/runs/vmg-rebuild-v1-002/preview.json`, `nodes.csv`, `edges.csv`
- `data/runs/vmg-rebuild-v1-002/metrics.json`, `acceptance.json`, `smoke_report.md`
- `data/runs/vmg-rebuild-v1-002/discography_coverage.csv`, `candidate_registry.csv`, `artist_candidates.csv`, `review_queue.csv`
- `data/runs/vmg-rebuild-v1-002/bfs_checkpoint.json`, `discovery_paths.csv`, `import_receipt.json`
- `scripts/run_rebuild_v1.py`, `scripts/import_rebuild_v1.py`, `cypher/rebuild_v1_analysis.cypher`
