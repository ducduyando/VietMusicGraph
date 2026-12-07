# VietMusicGraph v5 — phân tích run live `v5-preview-001`

**Ngày:** 05/11/2026  
**Neo4j run ID:** `v5-preview-001-private-bfs-5204c946feb5`  
**Trạng thái import:** `private_preview_imported`, biên nhận khớp 1.183 node/1.318 cạnh.  
**Lý do dừng:** `api_budget_reached` sau 350 API calls; chưa chạm trần 2.200 node.

## So sánh

| Chỉ tiêu | V2 base | V4 preview | V5 live |
|---|---:|---:|---:|
| Node | 1.049 | 2.200 | **1.183** |
| Cạnh | 1.132 | 1.971 | **1.318** |
| Artist | 17 | 24 | **100** |
| Song | 894 | 2.038 | **945** |
| Album | 138 | 138 | **138** |
| Node cô lập | 196 | 509 | **190** |
| Tỷ lệ cô lập | 18,7% | 23,1% | **16,1%** |
| Node cô lập mới | — | 324 | **0** |

So với v2, v5 thêm **83 Artist** (seed Dangrangto và 82 Artist từ tên cộng tác), **51 Song**, không thêm Album; tổng tăng 134 node và 186 cạnh. Việc Song tăng ít là có chủ đích của chiến lược artist-first, nhưng scheduler run này lại thiên quá mạnh về discovery: trước khi sửa, **không có lượt bulk materialization nào** (`song_offset=0` cho toàn bộ work). Vì vậy chưa thể đánh giá mức phủ Song/Album của v5.

Artist theo depth: **18 ở depth 0**, **82 ở depth 1**, **0 ở depth 2**. Có **82 collaborator identity được resolve và enqueue**, nhưng **0 được đánh dấu crawl hoàn tất**. Tại checkpoint: 99 Artist trong queue (17 depth 0 ở stage materialize; 73 depth 1 ở stage materialize, 9 depth 1 còn ở stage discover). Còn **447 lần xuất hiện tên featuring** chờ xử lý. `discovery_paths.csv` có 82 đường đi; kiểm tra 81 đường bắt đầu từ Artist v2, 1 đường bắt đầu từ seed Dangrangto mới. Tất cả đều bắt đầu từ seed Artist ID và đi qua Song ID.

## Quan hệ và mức xác minh

| Quan hệ | Số cạnh v5 | Trạng thái |
|---|---:|---|
| PERFORMED | 730 | Catalog candidate từ explicit track artist ID |
| FEATURED_ON | 149 | **Candidate**, 0 verified |
| CONTAINS | 316 | Catalog candidate từ tracklist, toàn bộ kế thừa v2 |
| RELEASED | 123 | Catalog candidate từ collection artist ID, toàn bộ kế thừa v2 |
| 8 loại còn lại | 0 | Chưa có evidence trong run này |

Trong 149 cạnh `FEATURED_ON`, 14 kế thừa v2 và 135 mới từ title notation. Chúng không phải official credit đã được xác minh. Artist mới có trạng thái `unique_exact_catalog_match_unreviewed`; khớp duy nhất tên trên iTunes vẫn cần review danh tính. Không có dữ liệu mới từ Wikipedia/Wikidata trong run BFS này. Không công bố precision hoặc số cạnh KG chính thức từ preview.

Pipeline bỏ qua 2.236 track records khi `track.artistId` khác Artist đang lookup; chúng không được thêm thành Song cô lập. Review queue hiện có 41 trường hợp: 27 search result có khả năng bị cắt, 8 tên mơ hồ, 6 tên không có exact match. Chín artist-song lookup đạt ngưỡng trả về và được đánh dấu `potentially_truncated`; iTunes không bảo đảm discography đầy đủ.

## Sửa sau khi phân tích

### Vì sao chạy lâu mà ít Song

Checkpoint iTunes ghi khoảng **24,1 phút** từ request đầu tới cuối. Giới hạn dùng chung là tối đa **15 request/phút**, nên 350 API calls cần ít nhất khoảng 23,3 phút. Trong 349 tác vụ lookup/search hoàn tất có 107 artist searches, 152 song lookups và 90 album lookups; một request bổ sung có thể là retry/khác biệt giữa bộ đếm HTTP và tác vụ duy nhất. Nhiều lượt dùng cho khám phá danh tính và discography candidates, không tự động biến thành node/cạnh.

Kiểm tra state xác nhận **93 Artist đã có work**, **90 đang ở stage materialize**, nhưng tổng `song_offset=0`. Scheduler cũ luôn ưu tiên resolve/discover khi hàng đợi tên còn dài, khiến stage materialize bị đói lượt. Đây là lỗi lịch xử lý của pipeline v5, không phải dấu hiệu iTunes không có bài. V4 chỉ dùng 30 API calls để đạt 2.200 node vì thêm Song hàng loạt sớm; cách đó tạo 324 node cô lập mới và không hoàn tất BFS.

Scheduler v5 đã được sửa **sau snapshot trên** để xen một lượt materialization sau mỗi ba lượt, luân phiên ưu tiên seed và Artist ở depth 1. Bài test mới xác nhận pending discovery không còn chặn materialization. Kiểm tra tiếp từ chính checkpoint v5 bằng replay offline 100 bước cho thấy `song_offset` tiến từ 0 lên 430, 6 Artist hoàn tất, 0 node cô lập mới. Đây là kiểm thử logic resume, **không phải cập nhật live/Neo4j**; snapshot Neo4j và metrics phía trên vẫn giữ nguyên.

## Đánh giá

**CONDITIONAL GO cho việc resume pilot**, chưa GO cho full crawl. V5 đã chứng minh có thể tìm Artist cộng tác rộng hơn v4 và không thêm orphan mới trong lần chạy này. Cần resume với scheduler đã sửa để xác nhận Artist depth 1 thực sự được crawl, có Song/Album mới và xuất hiện depth 2. Chỉ đánh giá KPI sau khi kiểm tra identity, evidence, quyền sử dụng metadata và manual review. `config/source_rights.yaml` vẫn ghi iTunes `kg_storage: pending`; Neo4j run là preview riêng tư theo yêu cầu, không phải dữ liệu KG công khai được phê duyệt.

## Resume và kiểm tra

```bash
.venv/bin/python scripts/run_v5.py --run-id v5-preview-001 --max-nodes 2200 --max-api-calls 700 --resume --import-neo4j
.venv/bin/python scripts/v5_status.py
```

`--max-api-calls 700` là tổng ngân sách tích lũy, tức tối đa 350 call thêm. Import mới dùng content hash nên không ghi đè snapshot `5204c946feb5`. Đọc `data/runs/v5-preview-001/import_receipt.json` sau resume để lấy **run ID mới** cho query Neo4j.

## Cypher để visualize snapshot hiện tại

Toàn bộ graph, gồm node cô lập (Neo4j Browser có thể vẽ chậm):

```cypher
MATCH (n:VMGPreview {run_id: 'v5-preview-001-private-bfs-5204c946feb5'})
OPTIONAL MATCH p=(n)-[r {run_id: 'v5-preview-001-private-bfs-5204c946feb5'}]->
                 (m:VMGPreview {run_id: 'v5-preview-001-private-bfs-5204c946feb5'})
RETURN n, p;
```

Xem đường Artist → Song ← Artist ở depth 1. Các cạnh `FEATURED_ON` ở đây là **candidate**:

```cypher
MATCH p=(a:VMGPreview:Artist {run_id: 'v5-preview-001-private-bfs-5204c946feb5'})
        -[:PERFORMED]->(s:VMGPreview:Song {run_id: 'v5-preview-001-private-bfs-5204c946feb5'})
        <-[:FEATURED_ON]-(b:VMGPreview:Artist {run_id: 'v5-preview-001-private-bfs-5204c946feb5'})
WHERE b.depth = 1
RETURN p
LIMIT 150;
```

Xem mạng quanh Wxrdie:

```cypher
MATCH p=(a:VMGPreview:Artist {run_id: 'v5-preview-001-private-bfs-5204c946feb5', id: 'itunes:artist:1452734309'})
        -[:PERFORMED]->(s:VMGPreview:Song {run_id: 'v5-preview-001-private-bfs-5204c946feb5'})
OPTIONAL MATCH q=(b:VMGPreview:Artist {run_id: 'v5-preview-001-private-bfs-5204c946feb5'})
                 -[:FEATURED_ON]->(s)
RETURN p, q
LIMIT 100;
```
