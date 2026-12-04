# Báo cáo VietMusicGraph v4 — Collaboration BFS preview

**Ngày:** 04/11/2026  
**Run dữ liệu:** `v4-preview-001`  
**Run Neo4j:** `v4-preview-001-private-bfs-716da97447e4`  
**Phạm vi:** preview riêng tư, khởi tạo từ pilot v2; giới hạn tối đa 2.200 node.

## Kết luận

Run đã gọi iTunes API thật và import snapshot vào Neo4j thành công. Nó dừng đúng tại giới hạn **2.200 node** với **1.971 cạnh** sau **30 API calls**. Đây là kết quả khám phá ứng viên, **chưa phải Knowledge Graph đã xác minh**. BFS chưa hoàn tất; trần node bị dùng hết chủ yếu bởi Song trước khi các Artist mới được crawl và trước khi album mới được xử lý.

**Đánh giá: ADJUST trước khi mở rộng hoặc công bố.** Có thể dùng snapshot này để xem cấu trúc và debug pipeline. Cần sửa chính sách chọn node, làm sạch node cô lập, kiểm tra identity/featuring và quyền lưu trữ trước khi coi đây là KG chất lượng.

## Số liệu đã kiểm tra

| Chỉ tiêu | V2 base | V4 preview | Tăng |
|---|---:|---:|---:|
| Node | 1.049 | 2.200 | 1.151 |
| Cạnh | 1.132 | 1.971 | 839 |
| Artist | 17 | 24 | 7 |
| Song | 894 | 2.038 | 1.144 |
| Album | 138 | 138 | 0 |

V4 có 4/12 loại quan hệ xuất hiện: **PERFORMED 1.509**, **CONTAINS 316**, **RELEASED 123**, **FEATURED_ON 23**. Không có cạnh `PRODUCED`, `SONGWRITER_OF`, `AFFILIATED_WITH`, `CONTESTANT_IN`, `COACH_IN`, `JUDGE_IN`, `COACHED_BY` hoặc `PERFORMED_AT`. Không có node Collective, Competition hay Event trong snapshot này. Số loại quan hệ chưa đạt mục tiêu tham khảo 10/12.

Trong 7 Artist mới có seed **Dangrangto** và 6 identity được tìm từ tên xuất hiện trong bài hát: Trung Trần, A$AP Ướt Mi, RPT Phongkhin, Boyzed, Ronboogz, RPT Duke. Cả 7 được đánh dấu `unique_exact_catalog_match_unreviewed`; chưa được người kiểm chứng. Sáu collaborator identity này mới được *resolve*, chưa được crawl tiếp.

## Trạng thái BFS và chất lượng

- **0 Artist hoàn tất**, **23 Artist còn trong queue**: 17 ở depth 0 và 6 ở depth 1. Trong queue, 15 Artist đã sang stage albums, 8 còn stage songs. Không thể coi đây là discography đầy đủ của bất kỳ Artist nào.
- **413 lần xuất hiện tên featuring chưa xử lý**; 3 mục ở review queue (2 tên iTunes mơ hồ, 1 search có khả năng bị cắt). Tổng cộng 422 collaborator candidate theo cách đếm của pipeline.
- **23 cạnh `FEATURED_ON` đều là candidate**, không có cạnh được xác minh độc lập: 14 kế thừa từ v2 và 9 được tạo trong v4. Tên trong tiêu đề bài hát không phải bằng chứng đầy đủ về official featuring credit.
- **509 node cô lập** (23,1%): 185 có trong base v2, 324 mới từ v4. Kiểm tra code cho thấy artist lookup có thể trả bài mà `artistId` của track trỏ sang Artist khác; run này đã thêm một số Song như vậy nhưng không có cạnh `PERFORMED`. Code sau run đã được sửa để bỏ qua bài không gắn được với Artist đã có trong graph. Snapshot Neo4j hiện tại vẫn phản ánh dữ liệu *trước* sửa.
- Ba artist lookup trả đúng 200 Song, được đánh dấu `potentially_truncated`; iTunes Search API không được xem là nguồn discography đầy đủ.
- Có 23 lần thêm node bị từ chối do chạm ngân sách. Pipeline không tạo cạnh có endpoint vắng mặt.
- `discovery_paths.csv` có 6 hàng, nhưng với tên xuất phát từ Song v2, cột `seed_artist` hiện có thể là Song ID. Cần sửa truy vết trước khi dùng file này làm bằng chứng đường đi đầy đủ.

## Bằng chứng chạy và kiểm thử

- `data/runs/v4-preview-001/metrics.json` ghi `status=node_budget_reached`, 2.200 node, 1.971 cạnh và 30 API calls.
- `data/runs/v4-preview-001/import_receipt.json` ghi `status=private_preview_imported` và xác nhận cùng số lượng node/cạnh trong Neo4j.
- `data/runs/v4-preview-001/state.json` giữ checkpoint, frontier, review queue và danh sách entity/cạnh để kiểm tra lại.
- Nhóm test BFS sau sửa lọc `artistId`: 15/15 pass. Case MCK → “Baby” → Marzuz được kiểm bằng **fixture**, chưa phải kết quả xác minh live trong run này.

Các số đếm cạnh ở trên là **cạnh trong preview ứng viên**, không phải precision hay số cạnh KG đã được manual review. Chưa có đánh giá thủ công 40 cạnh, vì vậy không công bố relation precision. `usage_status=private_pilot_user_requested_rights_unresolved`; quyền lưu trữ/tái sử dụng lâu dài metadata iTunes chưa được xác nhận.

## Xem trong Neo4j

```cypher
MATCH (n:VMGPreview {run_id: 'v4-preview-001-private-bfs-716da97447e4'})
OPTIONAL MATCH p=(n)-[r {run_id: 'v4-preview-001-private-bfs-716da97447e4'}]->
                 (m:VMGPreview {run_id: 'v4-preview-001-private-bfs-716da97447e4'})
RETURN n, p;
```

Browser có thể vẽ chậm hoặc giới hạn số node hiển thị; truy vấn trên trả cả node cô lập. Trạng thái run trong Terminal:

```bash
.venv/bin/python scripts/v4_status.py
```

## Việc tiếp theo

1. Tạo **run ID mới** để thu lại preview với logic lọc `artistId` đã sửa; giữ nguyên snapshot v4 hiện tại để đối chiếu.
2. Phân bổ ngân sách theo Artist và depth, ưu tiên xử lý collaborator identity và album/tracklist để 2.200 node không bị chiếm gần hết bởi Song ở depth 0.
3. Sửa `discovery_paths.csv` để mỗi đường bắt đầu từ seed Artist thật; bổ sung kiểm tra tự động số orphan tăng thêm.
4. Review các Artist mơ hồ và lấy mẫu phân tầng 40 cạnh. Chỉ báo precision sau khi có nhãn thủ công; tìm nguồn độc lập cho `FEATURED_ON`.
5. Đánh giá nguồn khác cho credits, tập thể, cuộc thi và sự kiện, đồng thời xác nhận quyền lưu trữ/tái sử dụng trước khi import KG chính thức.

Không chạy full crawl hoặc tự tuyên bố đạt 10 loại quan hệ/5.000 cạnh từ snapshot này.
