# VietMusicGraph v5 — kiểm tra chất lượng sau 600 API calls

**Ngày:** 05/11/2026  
**Neo4j run ID:** `v5-preview-001-private-bfs-f808713a86f9`  
**Import:** `private_preview_imported`, biên nhận xác nhận **1.980 node / 2.409 cạnh**.  
**Dừng:** `api_budget_reached`; còn 220 node dưới trần 2.200.

## Tăng trưởng

| Chỉ tiêu | 400 calls | 600 calls | Tăng |
|---|---:|---:|---:|
| Node | 1.353 | **1.980** | +627 |
| Cạnh | 1.545 | **2.409** | +864 |
| Artist | 110 | **139** | +29 |
| Song | 1.092 | **1.640** | +548 |
| Album | 151 | **201** | +50 |
| Artist hoàn tất | 4 | **15** | +11 |
| Artist depth 2 | 8 | **37** | +29 |
| Node cô lập mới | 0 | **0** | 0 |

Artist theo depth: **18 / 84 / 37** ở depth 0 / 1 / 2. Có 15 Artist hoàn tất, gồm **2 seed gốc** (SlimV, Khắc Hưng) và 13 Artist cộng tác. Còn **123 Artist trong queue**, **589 mention featuring** chưa xử lý. Số Artist đã resolve qua đường cộng tác là 121; 13 đã crawl hoàn tất. Tổng `song_offset` đã tiến tới 1.170, xác nhận scheduler mới đang materialize catalog.

## Chất lượng kỹ thuật

Kiểm tra trực tiếp `state.json`: ID node duy nhất; bộ `(source, relation, target)` duy nhất; 6 loại node/12 loại quan hệ đúng schema; **0 dangling edge, 0 cạnh sai hướng, 0 cạnh thiếu `source_url` hoặc `evidence`**. `discovery_paths` có 121 đường; cả 121 bắt đầu từ một Artist node và đi qua Song. Tổng node cô lập còn **176/1.980 = 8,9%**, giảm từ 189 ở mốc 400 calls; **không có orphan mới** trong run v5.

## Chất lượng nội dung và giới hạn

| Quan hệ | Cạnh |
|---|---:|
| PERFORMED | 1.437 |
| FEATURED_ON | 200 |
| CONTAINS | 585 |
| RELEASED | 187 |
| Tám loại còn lại | 0 |

Toàn bộ 200 `FEATURED_ON` vẫn là **candidate**, 0 verified (14 từ v2, 186 từ title notation trong v5). Những cạnh còn lại cũng là `catalog_candidate`, chưa có manual precision sample. Đúng cấu trúc và có source reference **không đồng nghĩa** credit/identity đã được người kiểm chứng. Review queue có 64 search bị cắt ở giới hạn kết quả, 13 tên mơ hồ, 8 tên không có exact match; 16 lookup được đánh dấu `potentially_truncated`. 3.215 track records bị bỏ qua vì `track.artistId` khác Artist đang lookup, tránh gán performer sai.

Mục tiêu tham khảo chưa đạt: **1.980 < 2.000 node**, **2.409 < 5.000 cạnh**, **4/12 < 10 loại quan hệ có dữ liệu**. Không có Collective/Competition/Event hoặc quan hệ Wikipedia/Wikidata trong BFS run này. Seed coverage vẫn chưa đủ: chỉ SlimV và Khắc Hưng được đánh dấu hoàn tất; Low G chưa có node, Karik còn identity candidate tách khỏi node seed. Quyền lưu/tái sử dụng lâu dài iTunes metadata vẫn `pending`; snapshot là preview riêng tư.

**Đánh giá:** đạt kiểm tra cấu trúc và BFS depth 2, **chưa đạt kiểm tra chất lượng nội dung/KPI cuối**. Không công bố precision hoặc coi cạnh candidate là verified.

## Visualize đầy đủ trong Neo4j Browser

Neo4j Browser thường giới hạn số node hiển thị và số hàng trả về; query dưới đây tạo **4.179 hàng** để gồm mọi node/cạnh, cả 176 node cô lập. Trong Settings, đặt **Visualization node limit ≥ 2.200** và **Result rows limit ≥ 5.000**, rồi chọn Graph:

```cypher
MATCH (n:VMGPreview {run_id: 'v5-preview-001-private-bfs-f808713a86f9'})
OPTIONAL MATCH p=(n)-[r {run_id: 'v5-preview-001-private-bfs-f808713a86f9'}]->
                 (m:VMGPreview {run_id: 'v5-preview-001-private-bfs-f808713a86f9'})
RETURN n, p;
```

Kiểm tra count của chính run:

```cypher
MATCH (n:VMGPreview {run_id: 'v5-preview-001-private-bfs-f808713a86f9'})
OPTIONAL MATCH (n)-[r {run_id: 'v5-preview-001-private-bfs-f808713a86f9'}]->()
RETURN count(DISTINCT n) AS nodes, count(DISTINCT r) AS edges;
```

Kết quả kỳ vọng: `1980`, `2409`.
