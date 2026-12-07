# VietMusicGraph v6 — role-aware credits và Competition enrichment

**Ngày:** 05/11/2026  
**Baseline:** v5 Neo4j run `v5-preview-001-private-bfs-f808713a86f9` (1.980 node, 2.409 cạnh).  
**V6 run ID dự kiến:** `v6-preview-001`.  
**Trạng thái 06/11/2026:** Terminal người dùng đã truy cập Wikimedia và chạy một phần Competition enrichment, nhưng dừng vì Wikimedia HTTP 429; **chưa import Neo4j v6**. Môi trường agent vẫn không phân giải được DNS nên chưa thể kiểm thử live sau bản sửa.

## 1. Audit vai trò từ iTunes

V5 có 1.437 cạnh `PERFORMED` mà bằng chứng là catalog `track.artistId`. Đây là association giữa profile catalog và bản ghi track, **không đủ để kết luận vai trò biểu diễn**. V6 chuyển toàn bộ 1.437 bản ghi sang `data/runs/v6-preview-001/catalog_associations.csv` với `role_status=unresolved`, giữ URL/source record và quan hệ cũ để audit. Không cạnh nào được tự đổi thành `PRODUCED` hoặc `SONGWRITER_OF`. Không có role-specific credit độc lập cho Song v5, nên số `PERFORMED`, `PRODUCED`, `SONGWRITER_OF` verified trong v6 đều **0**.

Audit các Artist production-heavy trong snapshot v5: Touliver có 54 cạnh `PERFORMED` catalog, SlimV 4, Khắc Hưng 36, 2pillz 18; tất cả thuộc nhóm downgrade chờ bằng chứng theo bản thu. Role prior do yêu cầu người dùng chỉ đặt `producer` cho Touliver, 2pillz, SlimV; Shiki được cấu hình `hybrid` nhưng chưa có Artist node ở v5, nên không gán credit. 136 Artist hiện hữu còn `primary_role=unknown`; primary/secondary roles chưa được dùng làm chứng cứ bài hát.

Trong preview v6, **763 Song** vốn chỉ nối bằng cạnh catalog `PERFORMED` được bỏ khỏi snapshot mới; association của chúng vẫn ở file provenance. V5 không thay đổi. Audit offline tạo **1.217 node / 972 cạnh**: 139 Artist, 877 Song, 201 Album; cạnh còn lại là 200 `FEATURED_ON` candidate, 585 `CONTAINS` catalog candidate, 187 `RELEASED` catalog candidate. Số node/cạnh giảm do bỏ khẳng định vai trò thiếu căn cứ, không phải crawl mất dữ liệu nguồn.

`add_role_credit` yêu cầu source URL, source record, explicit role evidence và đúng recording ID trước khi thêm `PERFORMED`, `PRODUCED` hoặc `SONGWRITER_OF`. Fixture kiểm tra một Artist hybrid có thể có cả `PERFORMED` và `PRODUCED` với **hai chứng cứ riêng**; work-level composer credit không tự áp lên một recording.

Producer-driven BFS đã có phép chiếu `Artist → Song → Producer → Song khác → Artist khác`, **chỉ đi qua cạnh `role_verified`** và không tạo Artist–Artist edge. Với dữ liệu v5 hiện tại, đường đi thực tế bằng 0 vì không có producer credit theo recording đã xác minh; fixture kiểm tra đường đi khi có đủ hai vai trò riêng và kiểm tra rằng catalog association không được dùng thay thế.

`role_audit` hiện ghi: `PERFORMED_kept=0`, `PERFORMED_downgraded=1437`, `PRODUCED_kept=0`, `SONGWRITER_OF_kept=0`. Các iTunes match theo tên mới chỉ lưu **số candidate** trong review queue lâu dài; ID/metadata đề xuất nằm trong cache tạm theo policy nguồn.

## 2. Competition enrichment

Adapter mới dùng Wikidata Q98073778 để khám phá từng mùa Rap Việt bằng QID, và Q126485633 để bắt đầu Anh Trai Say Hi mùa 1, theo liên kết Wikidata đến mùa tiếp theo khi cùng series. Competition ID ổn định theo QID, kèm `series_name`, mùa, năm và winner QID (winner chưa có relation trong schema).

Parser Wikipedia chỉ lấy:

- Bảng **huấn luyện viên/giám khảo** Rap Việt có cột mùa và dấu xác nhận; không lấy DJ, MC hoặc người hỗ trợ. [Bảng Rap Việt](https://vi.wikipedia.org/wiki/Rap_Vi%E1%BB%87t).
- Bảng **thí sinh chung kết** Rap Việt theo mùa; `COACHED_BY` chỉ khi cùng hàng ghi rõ coach.
- Bảng **danh sách anh trai** trên trang riêng của mỗi mùa Anh Trai Say Hi; bỏ bảng khách mời. [Anh Trai Say Hi mùa 1](https://vi.wikipedia.org/wiki/Anh_trai_%22say_hi%22_(m%C3%B9a_1)).

Wikidata [Rap Việt](https://www.wikidata.org/wiki/Q98073778) có cấu trúc mùa; [Anh Trai Say Hi mùa 1](https://www.wikidata.org/wiki/Q126485633) có QID riêng. Các trang công khai này được xem độc lập để thiết kế parser; **script MediaWiki/Wikidata API v6 chưa chạy thành công ở đây**.

Artist identity: ưu tiên Wikidata QID và Wikipedia page ID; `P2850` được dùng để đối chiếu chính xác iTunes/Apple artist ID khi có. Trùng tên không đủ để merge; trường hợp chưa có external ID hoặc tên mơ hồ được đưa vào review queue. Artist mới có P2850 được đưa vào queue BFS riêng, **chưa tự crawl discography**.

## 3. Kết quả chạy và giới hạn

| Chỉ tiêu | V5 live | V6 offline audit | V6 live/import |
|---|---:|---:|---|
| Node | 1.980 | 1.217 | Chưa có |
| Cạnh | 2.409 | 972 | Chưa có |
| `PERFORMED` | 1.437 catalog candidate | 0 role verified | Chưa có |
| `PRODUCED` / `SONGWRITER_OF` | 0 / 0 | 0 / 0 | Chưa có |
| Role unresolved associations | 0 tách riêng | 1.437 | Chưa import |
| Competition node | 0 | 0 | Chưa có |
| `CONTESTANT_IN` / `COACH_IN` / `JUDGE_IN` / `COACHED_BY` | 0 | 0 | Chưa có |
| Artist mới từ Competition / merge external ID | 0 / 0 | 0 / 0 | Chưa đo |
| Relation types có dữ liệu | 4 | 3 | Chưa đo |

Lệnh API live đã chạy thử và dừng `source_connection_error`. Chẩn đoán `getaddrinfo` cho `www.wikidata.org`, `vi.wikipedia.org` và `itunes.apple.com` đều `dns_failure_before_http`; Wikidata có 1 logical query/3 HTTP attempts, chưa có HTTP response. Đây không phải chứng cứ sai credential hay parser. Không có `import_receipt.json` v6; **không tuyên bố có Competition edges live hoặc count Neo4j v6**.

## 4. Kiểm thử và còn thiếu

Toàn suite: **127 tests, 125 pass, 2 live opt-in skip**. Fixture v6 kiểm tra bảng thí sinh/coach/judge, loại khách mời/DJ, mùa khác ID, exact P2850 merge, tên mơ hồ không merge, giới hạn node, role prior không sinh credit, hybrid cần hai chứng cứ và producer BFS không dùng association. Import Neo4j vẫn cần test live sau khi nguồn vào được.

Trạng thái chất lượng: cấu trúc v6 offline hợp lệ, song chưa đủ bằng chứng role-specific, chưa có Competition facts live, chưa có manual precision review. Metadata iTunes vẫn có `kg_storage: pending` trong policy; v6 chỉ là preview riêng, Wikipedia cần giữ revision URL và attribution, Wikidata statement data CC0.

**Quyết định: CONDITIONAL GO cho pilot live trong Terminal có mạng; chưa GO cho KG chính thức hoặc full crawl.**

## 5. Chạy trong Terminal có mạng

```bash
.venv/bin/python scripts/run_v6.py --run-id v6-preview-001 --max-nodes 2200 --import-neo4j
```

Sau khi lệnh thành công, kiểm tra `data/runs/v6-preview-001/metrics.json`, `review_queue.csv`, `competition_bfs_queue.csv` và `import_receipt.json`. Receipt có run ID Neo4j v6 riêng; v5/v4 không bị ghi đè. Nếu parser không thấy bảng hoặc identity thiếu chứng cứ, báo cáo sẽ để candidate/review, không sinh cạnh giả.

### Lỗi 429 khi chạy lại

Lần chạy 00:10 ngày 06/11 ghi `source_retry_after_exceeds_budget`, HTTP 429 sau 11 HTTP attempts tới Wikimedia; iTunes chưa được gọi. Trước bản sửa, Wikidata không có cache nên mỗi lần chạy lại phải tải lại entity mùa thi, góp phần lặp 429. Bản sửa thêm cache Wikidata 24 giờ cho response thành công (CC0), giãn nhịp HTTP chung của Wikipedia/Wikidata còn tối đa 6 requests/phút, và cho phép chờ `Retry-After` tối đa 300 giây. Nếu server yêu cầu chờ lâu hơn, run vẫn dừng đúng quy tắc và `source_failures` sẽ ghi host cùng số giây cần chờ. Cache Wikipedia sẵn có tiếp tục được sử dụng. Bộ test sau sửa: 129 tests, 2 skipped.

Snapshot đang nằm trong `data/runs/v6-preview-001` là **partial**: 1.225 node, 978 cạnh, 5 Competition, 6 `COACH_IN`; không được dùng làm kết quả v6 hoàn thành hoặc coi là đã import Neo4j. Chạy lại lệnh trên sau thời gian cooldown của nguồn. Không xóa cache trong `data/discovery/wiki_v6` nếu muốn dùng lại các response đã thành công ở lần chạy mới.
