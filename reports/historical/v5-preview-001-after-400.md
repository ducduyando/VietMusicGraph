# VietMusicGraph v5 — kiểm tra sau resume tới 400 API calls

**Ngày:** 05/11/2026  
**Neo4j run ID mới:** `v5-preview-001-private-bfs-d6b156d111e7`  
**Import:** `private_preview_imported`, Neo4j xác nhận 1.353 node và 1.545 cạnh.  
**Dừng:** `api_budget_reached`; chưa chạm trần 2.200 node.

| Chỉ tiêu | Trước sửa (350 calls) | Sau resume (400 calls) | Thay đổi |
|---|---:|---:|---:|
| Node | 1.183 | **1.353** | +170 |
| Cạnh | 1.318 | **1.545** | +227 |
| Artist | 100 | **110** | +10 |
| Song | 945 | **1.092** | +147 |
| Album | 138 | **151** | +13 |
| Artist hoàn tất | 0 | **4** | +4 |
| Artist depth 2 | 0 | **8** | +8 |
| Node cô lập mới | 0 | **0** | 0 |

Scheduler đã bắt đầu materialize: tổng `song_offset` tăng từ 0 lên **244**. Bốn Artist hoàn tất là SlimV (seed depth 0), Thành Draw, TeuYungBoy và A$AP Ướt Mi (depth 1). Artist mới ở depth 2 chứng tỏ BFS đã đi qua thêm một cấp hợp tác. Graph hiện có Artist theo depth 0/1/2 là **18/84/8**.

Cạnh theo loại: `PERFORMED` 878, `FEATURED_ON` 165 candidate, `CONTAINS` 366, `RELEASED` 136; tám loại còn lại bằng 0. **Không có `FEATURED_ON` nào được xác minh độc lập.** Tổng node cô lập là 189, phần lớn kế thừa base v2; run v5 không thêm orphan mới. Queue còn **105 Artist**, còn **429 lần xuất hiện tên featuring** chờ xử lý và 104 Artist chưa hoàn tất; vì vậy kết quả chưa đủ discography seed, chưa đủ 10 loại quan hệ hay 5.000 cạnh.

Snapshot trước sửa (`5204c946feb5`) được giữ nguyên. Snapshot mới có content hash riêng và biên nhận tại `data/runs/v5-preview-001/import_receipt.json`. Đây vẫn là preview riêng tư với identity/credit candidates và quyền lưu metadata iTunes lâu dài chưa được xác nhận.

## Visualize toàn bộ snapshot mới

Trong Neo4j Browser, tăng `Visualization node limit` và `Result rows limit` lên ít nhất 3.000, chọn tab Graph, rồi chạy:

```cypher
MATCH (n:VMGPreview {run_id: 'v5-preview-001-private-bfs-d6b156d111e7'})
OPTIONAL MATCH p=(n)-[r {run_id: 'v5-preview-001-private-bfs-d6b156d111e7'}]->
                 (m:VMGPreview {run_id: 'v5-preview-001-private-bfs-d6b156d111e7'})
RETURN n, p;
```
