# VietMusicGraph v6.1 — báo cáo triển khai và chất lượng

**Run:** `v6.1-preview-001` · **Ngày:** 06/11/2026 · **Trạng thái:** dựng lại từ snapshot/cache thành công; **chưa import Neo4j** vì DNS của môi trường agent không phân giải được Neo4j Aura trước tầng xác thực. Snapshot v5/v6 giữ nguyên. Số liệu bên dưới là file export v6.1 đã chạy, không phải kết quả Neo4j.

## Kết quả so sánh

| Chỉ số | v5 | v6 | v6.1 export |
|---|---:|---:|---:|
| Unique nodes trong preview | 1.980 | 1.248 | **2.011** |
| Semantic edges trong 12 loại | 2.409* | 1.004 | **1.007** |
| Catalog associations riêng | chưa tách | 1.437 ở CSV | **1.437**, trong đó 1.437 có cả hai endpoint được materialize |
| Candidate semantic edges | không tách đủ | 1.004 | **1.007** |
| Verified semantic edges | chưa có đánh giá | 0 | **0** |
| Loại relation có dữ liệu | 4 | 6 | **7/12** |

\* V5 tính 1.437 cạnh `PERFORMED` chỉ dựa trên iTunes catalog artistId. V6.1 **không** tính chúng là semantic `PERFORMED`; chúng thuộc catalog layer với `relation_status=catalog_association_role_unresolved` và `storage_rights=pending`.

**Nodes v6.1:** Artist 165, Song 1.640, Album 201, Competition 5, Collective 0, Event 0. **Edges v6.1:** CONTAINS 585, FEATURED_ON 200, RELEASED 187, CONTESTANT_IN 24, COACH_IN 8, JUDGE_IN 2, COACHED_BY 1; năm loại còn lại 0. Không vượt ngân sách 2.200.

## Catalog recovery và connectivity

Khôi phục **763 Song** từng bị loại ở v6, nên v6.1 có lại đủ 1.640 Song của v5. Catalog layer chứa 1.437 liên kết Artist–Song với URL, source record, evidence, trạng thái vai trò và quyền lưu trữ. Có **1.437 Song** nối qua catalog layer; chỉ **711 Song** chạm semantic edge trong snapshot. Tách layer làm rõ rằng 1.437 catalog links hỗ trợ truy vết và discovery nhưng **không** làm tăng 1.007 semantic edges.

Theo riêng semantic layer có 939 node cô lập, phần lớn là Song chỉ có catalog association. Trong hợp của hai layer còn **176 node cô lập** (166 Song, 10 Album), bằng số orphan của v6; không có node cô lập mới do phục hồi catalog. Kiểm tra xuất dữ liệu: **0 duplicate node IDs, 0 duplicate semantic edge triples, 0 duplicate catalog pairs, 0 dangling endpoints**. Tất cả cạnh ngữ nghĩa có `source_url`, `source_record` và `evidence`; điều này kiểm tra provenance hình thức, chưa chứng minh tính đúng đắn.

Neo4j importer đã được cập nhật để dùng `[:VMGCatalogLink]` trong **private preview namespace** cho catalog layer, đếm tách khỏi 12 relation types chính thức. Có MERGE idempotent và kiểm tra count trong importer; `scripts/check_v61_neo4j.py` thực hiện truy vấn count độc lập sau import. Môi trường agent không tới được Neo4j do `dns_before_authentication`; **chưa có `import_receipt.json` và chưa có count Neo4j v6.1**. Đây không phải lỗi credentials.

## Role-aware credits

Artist có `primary_role`, `secondary_roles`, `role_source`, `role_confidence`. Touliver, 2pillz, SlimV dùng producer prior; RPT MCK/Wxrdie dùng rapper prior; Shiki được cấu hình hybrid nhưng không có Artist node trong snapshot. Prior `user_request` có confidence thấp và không tạo credit. Role distribution hiện: rapper 10, producer 3, singer 10, unknown 142. Không có producer/performer/songwriter credit theo recording được xác minh, vì vậy `PERFORMED=PRODUCED=SONGWRITER_OF=0` là kết quả đúng theo quy tắc evidence.

Đã kiểm tra khả năng nguồn credits: [trang Apple Music cho một bản thu của Touliver](https://music.apple.com/us/song/1755567802) hiển thị role Producer/Performer rõ ràng, nhưng track ID đó **không thuộc snapshot v5**; [trang Bigcityboi cùng track ID trong v5](https://music.apple.com/us/song/1521603891) không hiển thị role-specific credit trong nội dung truy cập được. Không scrape hoặc nhập các credit này. [Tài liệu iTunes Search API](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/UnderstandingSearchResults.html) mô tả các field catalog nhưng không cung cấp producer/songwriter role trong response mẫu. Quyền lưu trữ metadata iTunes cho KG lâu dài vẫn `pending` theo policy dự án; public page không tự động giải quyết quyền đó.

## Competition enrichment và identity

Parser dùng đúng thứ hạng `<th>`, mở rộng `rowspan` để đọc cột thực, và giữ ô artist `colspan` bất thường ở review queue. Trên cache Rap Việt, parser tạo **32 CONTESTANT_IN và 30 COACHED_BY candidates**, cùng 16 coach và 9 judge candidates. Thêm 30 contestant candidates từ Anh Trai Say Hi mùa 1. **Chỉ candidates có identity đủ để gắn vào node hiện tại mới thành cạnh preview**, vẫn mang `structured_source_candidate`:

| Rap Việt | v6 | v6.1 export |
|---|---:|---:|
| CONTESTANT_IN | 0 | **2** (Pháp Kiều, Rhyder; mùa 3) |
| COACHED_BY | 0 | **1** (Rhyder → Andree Right Hand; mùa 3) |
| COACH_IN | 8 | 8 |
| JUDGE_IN | 2 | 2 |

Anh Trai Say Hi mùa 1 giữ 22 CONTESTANT_IN. Cả 5 Competition nodes của v6 vẫn tách theo QID/mùa. **2 hàng colspan** (Dangrangto, Queen B) được đưa vào review, không tự tạo cạnh. Review queue mới có 74 occurrences / 50 tên chuẩn hóa: 57 lần tên không có trang liên kết, 9 name collisions, 6 lookup identity thiếu hoặc mơ hồ, 2 hàng gộp. 6 identity lookups thiếu cache. `identity_merges_total=1` là merge đã có trong v6; **0 merge mới được xác nhận** ở v6.1.

Karik vẫn có node seed custom và node iTunes cùng tên, nhưng chưa có external ID đủ để gộp; một candidate FEATURED_ON từ seed có thể trùng về ý nghĩa với candidate từ profile iTunes. Giữ ở review queue, không merge theo tên. Low G **không có Artist node** trong v5/v6/v6.1; v5 từng đánh dấu search results potentially truncated, nên chưa chọn profile chỉ từ kết quả tìm kiếm đầu tiên.

## BFS, API và kiểm thử

Giữ checkpoint v5: **15 Artist visited**, 123 Artist còn trong frontier (depth 0: 15, depth 1: 71, depth 2: 37), và 4 Artist từ Competition còn trong queue. V6.1 xuất 189 đường `Artist → Song → featured Artist` dưới dạng **candidate discovery paths**, không phải Artist–Artist semantic edges. Không có shared-trackId catalog paths và chưa có producer paths. V6.1 **chưa crawl discography mới**; 0 iTunes/MediaWiki API calls trong lần rebuild cache cuối. Một lần thử `--resolve-online` ở môi trường agent đã thực hiện 3 HTTP attempts rồi gặp `connection_error` trước HTTP do mạng sandbox; kết quả live đó không được dùng để tuyên bố identity đã resolve.

Kiểm thử: **135 tests, 2 skipped** (live opt-in). Có fixture cho catalog không biến thành PERFORMED, hybrid credit chỉ khi có bằng chứng, budget, tách catalog/semantic trong importer, `<th>`/`rowspan`/`colspan`, và integration check trên snapshot đã xuất. Chưa có 40 cạnh được review thủ công, vì vậy **precision chưa đo được**, không tuyên bố vượt 90%.

## Quyền sử dụng và quyết định

[Wikidata structured data là CC0](https://www.wikidata.org/wiki/Wikidata%3ALicensing). [Wikipedia text cần attribution và điều kiện CC BY-SA](https://foundation.wikimedia.org/wiki/Legal%3AWikimedia_Developer_App_Guidelines); các cạnh Competition giữ revision URL. [Tài liệu iTunes Search API](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/) nói điều kiện sử dụng áp dụng, nhưng không phải giấy phép dữ liệu mở cho việc sao chép metadata vào KG công khai. V6.1 vì thế chỉ là private preview; iTunes rights `pending`.

**Quyết định: CONDITIONAL GO cho preview nội bộ; chưa GO cho full crawl hoặc KG chính thức.** Công việc còn lại: chạy `--resolve-online --import-neo4j` trong Terminal có mạng; kiểm tra count độc lập; review 40 cạnh; giải quyết Karik/Low G và 50 tên review; tìm nguồn role credits theo recording với quyền phù hợp. Không tăng edges bằng suy đoán.
