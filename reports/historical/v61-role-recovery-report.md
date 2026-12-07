# VietMusicGraph v6.1-R — bảo toàn graph và rà soát Artist–Song roles

**Run:** `v6.1-role-recovery-001`  
**Baseline duy nhất:** snapshot trên đĩa `data/runs/v6.1-preview-001/preview.json` và `catalog_associations.csv`  
**Ngày kiểm tra:** 06/11/2026  
**Trạng thái cập nhật:** export thành công; người dùng đã import run mới từ Terminal có mạng. Receipt ghi `v6.1-role-recovery-001-private-role-recovery-01b54aa44a3c`, 2.016 nodes / 1.014 semantic edges. Môi trường agent từng không thể tự import vì DNS trước xác thực.

## 1. Baseline đã xác nhận trước khi sửa

| Chỉ số | `v6.1-preview-001` |
|---|---:|
| Total nodes | **2.016** |
| Artist / Song / Album | **170 / 1.640 / 201** |
| Competition / Collective / Event | **5 / 0 / 0** |
| Semantic relationships | **1.014** |
| Catalog associations | **1.437** |

Baseline Neo4j receipt đã có: `v6.1-preview-001-private-v61-d22e0eed6747`, 2.016 node / 1.014 semantic edges / 1.437 catalog links. `preview.json` có SHA-256 `1ee338dc835039cceaec1426e8c569d7938ad2cc35d96a21e3eee7dd19e3a338`. Script ghi SHA-256 các file baseline trước/sau chạy vào metrics v6.1-R; hash không thay đổi.

## 2. Graph mới và mức độ bảo toàn

`data/runs/v6.1-role-recovery-001/preview.json` có **đúng 2.016 nodes và 1.014 semantic edges** như baseline, cùng ID/properties; bảo toàn **100% nodes** và **1.014/1.014 cạnh**. Trong đó giữ 585 `CONTAINS`, 187 `RELEASED`, 30 `CONTESTANT_IN`, 8 `COACH_IN`, 2 `JUDGE_IN`, 2 `COACHED_BY`, 200 `FEATURED_ON`. Không sửa BFS scheduler/queue, không crawl Artist hoặc Competition. `checkpoint.json`, `bfs_queue.csv` và discovery paths được sao chép nguyên sang run mới.

Preview v6.1-R **không chứa `catalog_associations` hoặc `VMGCatalogLink`**. Các associations chỉ nằm trong `unresolved_credits.csv` để rà soát, không được biến thành semantic edge. Tất cả Artist/Song/Album được giữ dù chưa có credit. Kiểm tra: 0 duplicate node IDs, 0 duplicate semantic triples, 0 dangling edges; tất cả cạnh baseline có source URL, source record và evidence. Single/Album logic không bị thay đổi.

### Đính chính quan trọng về node mồ côi

Hai run có cùng **939 node không chạm semantic edge** (929 Song, 10 Album). V6.1 cũ có thêm 1.437 `VMGCatalogLink` ở layer catalog, nên khi nhìn **hợp hai layer** chỉ còn **176 node mồ côi**. V6.1-R bỏ toàn bộ catalog links như yêu cầu, nhưng chưa có role-specific edges thay thế; vì vậy Neo4j hiển thị **939 node mồ côi**, tăng 763 so với cách xem hai layer ở v6.1. Không có node hoặc semantic edge nào bị mất. Đây là sự giảm kết nối hiển thị thực sự của run mới; bản báo cáo ban đầu đã không làm rõ khác biệt giữa hai cách đếm.

## 3. Kết quả role attribution

| Chỉ số | Kết quả |
|---|---:|
| Artist–Song associations đã rà soát | **1.437/1.437** |
| `PERFORMED` mới | **0** |
| `PRODUCED` mới | **0** |
| `SONGWRITER_OF` mới | **0** |
| Cặp có nhiều role mới | **0** |
| Associations chưa xác định vai trò | **1.437** |
| Evidence rows được gửi để xác minh | **0** |

Từng association đã được kiểm tra endpoint Artist/Song, iTunes artistId/trackId trong source record, tên Artist/Song và aliases seed có sẵn. Artist occupation/primary role chỉ là prior trong `unresolved_credits.csv`; không tạo role edge. Source coverage của association: **1.437 iTunes catalog records**, **0 nguồn role-specific được chấp nhận**. `config/role_credit_evidence.csv` hiện chỉ có header; không ai được tự đánh dấu là đã review. Pipeline chỉ chấp nhận credit theo **đúng recording ID**, có role được nói rõ trong evidence, HTTPS source URL/source record, quyền lưu trữ `permitted` và `human_verified` kèm người review. Nhiều role trên cùng một bản thu được hỗ trợ; unit test kiểm tra cả điều kiện chấp nhận và từ chối.

Đã khảo sát giới hạn nguồn: [iTunes Search API](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/UnderstandingSearchResults.html) cung cấp catalog metadata, không đủ để gán producer/songwriter/performer. Kiểm tra thủ công ba trang [Krazy](https://music.apple.com/us/song/1393151761), [hoàng hôn](https://music.apple.com/us/song/1703966051), [Chìm Sâu](https://music.apple.com/us/song/1611020813) theo đúng track ID trong baseline không cho thấy role-specific section trong nội dung truy cập được. Một [trang Apple Music khác](https://music.apple.com/us/song/1651196069) hiển thị credit Producer cho Touliver, nhưng quyền lưu trữ/tái sử dụng metadata Apple vào KG chưa được xác minh và cặp Touliver–recording đó không thuộc 1.437 catalog associations đang rà soát; không nhập cạnh. Tìm kiếm Wikidata/Wikipedia cho các recording mẫu không trả về định danh/credit đủ để nối chính xác bản thu. Đây là đánh giá phạm vi nguồn, không phải kết luận rằng các credit đó không tồn tại.

## 4. Trạng thái validation và quyền sử dụng

1.014 cạnh được giữ nguyên theo baseline: 786 `catalog_candidate`, 186 `title_feat_candidate_needs_review`, 42 `structured_source_candidate`. **Không cạnh nào tự được nâng thành verified** trong v6.1-R. Các cạnh FEATURED_ON dạng title candidate vẫn là candidate. Không công bố precision, vì chưa có manual 40-edge evaluation.

Quyền `kg_storage` cho iTunes vẫn `pending` theo `config/source_rights.yaml`; graph mới là private preview, không phải bản KG công bố. Association ở hàng chờ giữ `storage_rights=pending`. Role evidence mới sẽ không vào graph nếu quyền lưu trữ chưa được xác nhận.

## 5. Kiểm thử, API và Neo4j

- **139 tests chạy, 2 skipped** (live opt-in). Unit tests kiểm tra producer-first không tự thành PRODUCED, catalog artistId không tự thành PERFORMED, hai role được phép tồn tại khi mỗi role có chứng cứ riêng, từ chối sai recording/pending rights/unreviewed evidence, và importer không gửi `VMGCatalogLink`.
- **0 API calls** trong pipeline v6.1-R; không chạy BFS hay Competition enrichment.
- Môi trường agent thử import nhưng bị `dns_before_authentication`. Sau đó người dùng đã import từ Terminal; `import_receipt.json` hiện xác nhận 2.016 node / 1.014 cạnh cho run mới. Script kiểm tra count độc lập đã viết, nhưng chưa có kết quả chạy script này trong môi trường agent.

## 6. Việc còn lại

1. Thu thập/review credit theo đúng recording từ nguồn có quyền sử dụng rõ ràng; điền `config/role_credit_evidence.csv`, không tự gắn `human_verified` chỉ vì có URL.
2. Khi có evidence được chấp nhận, dùng **run ID mới** nếu v6.1-R đã được import, để giữ tính bất biến.
3. Trên Terminal có mạng, chạy import và kiểm tra độc lập:

   ```bash
   .venv/bin/python scripts/run_role_recovery.py --run-id v6.1-role-recovery-001 --import-neo4j
   .venv/bin/python scripts/check_role_recovery_neo4j.py --run-id v6.1-role-recovery-001
   ```

**Đánh giá:** yêu cầu bảo toàn graph và phân tách role đã đạt; mục tiêu bổ sung credit thực tế **chưa đạt vì thiếu bằng chứng role-specific có quyền lưu trữ đã xác minh**. Không tăng số cạnh bằng suy đoán.
