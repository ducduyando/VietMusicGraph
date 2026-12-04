# VietMusicGraph v5 — báo cáo triển khai Artist-first BFS

**Ngày:** 05/11/2026  
**Run dự kiến:** `v5-preview-001`  
**Trạng thái:** code, dry-run và cache replay hoàn tất; live crawl/import chưa chạy được trong môi trường agent.

## Kết quả đã thực thi

V5 được khởi tạo **từ đúng snapshot v2** (1.049 node, 1.132 cạnh), không dùng v4 làm baseline và không xóa v2/v4. Dry-run đọc bản v2 lưu trong checkpoint v4 để kiểm tra offline; không gọi API hoặc Neo4j. Nó giữ 413 lần xuất hiện tên featuring từ v4 dưới dạng context; chỉ dùng lại một occurrence khi lookup v5 xác nhận track/title tương ứng. Có 105 mention trên Song v2 với đường bắt đầu từ Artist có cạnh `PERFORMED`.

| Chỉ tiêu | V2 base | V4 live preview | V5 offline dry-run |
|---|---:|---:|---:|
| Node | 1.049 | 2.200 | 1.049 |
| Cạnh | 1.132 | 1.971 | 1.132 |
| Artist | 17 | 24 | 17 |
| Song | 894 | 2.038 | 894 |
| Album | 138 | 138 | 138 |
| API calls | Không áp dụng | 30 | 0 |
| Artist đã crawl hoàn tất | Không áp dụng | 0 | 0 |
| Artist trong queue | Không áp dụng | 23 | 16 |
| Node cô lập | 196 trong snapshot v2 gốc | 509 | 196 |
| **Node cô lập mới** | Không áp dụng | 324 | 0 |

**V5 offline không phải kết quả crawl.** Artist theo depth ở trạng thái khởi tạo: depth 0 = 17, depth 1/2 = 0. Collaborator identity đã resolve/enqueue/crawl ở v5 = 0. `FEATURED_ON` hiện có 14 candidate kế thừa v2, verified = 0. Chưa có Song/Album mới, discovery path mới, hay import receipt v5.

### Cache replay để kiểm tra thuật toán

`scripts/replay_v5_cache.py` dựng response tối thiểu từ các ID/cạnh ứng viên trong checkpoint v4, **nhưng vẫn khởi tạo graph từ v2**. Replay không gọi API thật, không import Neo4j và không xác minh các candidate v4. Kết quả `reports/v5-cache-replay.json`: 1.874 node, 1.974 cạnh, 21 Artist, 1.715 Song, 138 Album; **0 node cô lập mới**. Có 18 Artist ở depth 0, 3 ở depth 1; 20 Artist hoàn tất, queue rỗng, 3 collaborator đã resolve và crawl. 177/413 occurrence carryover được gặp lại. `FEATURED_ON`: 26 candidate, 0 verified. Replay thực hiện 354 bước, 330 simulated calls, 0 API calls thật và dừng `frontier_exhausted`.

Replay chỉ biết những record v4 đã giữ: 163 tên không có exact match trong tập hữu hạn; 96 album tracklist thiếu metadata/tracklist đầy đủ nên bị loại trong mô phỏng. Các số này **không đo coverage iTunes live** và không chứng minh v5 đã đạt KPI. Chưa có Artist depth 2 trong replay dù fixture depth 2 chạy đúng.

## Thay đổi trong pipeline

- `bfs_v5.py` tách discovery, identity resolution và materialization. Lookup Artist dùng ID và limit 200. Mỗi Artist chỉ xem tối đa 25 Song trong một lượt materialization rồi nhường lượt; stage và offset được checkpoint để resume.
- Song từ artist lookup chỉ được thêm khi `track.artistId` khớp Artist đang crawl. Song từ album tracklist có `CONTAINS` trước; `PERFORMED` chỉ được thêm nếu `track.artistId` là Artist đã resolve. Album được thêm khi collection có nhiều bài và có `RELEASED` từ explicit collection artist ID. Không thêm Song mới mà không tạo được cạnh có căn cứ trong cùng lượt.
- Tên trong `(ft./feat./featuring …)` tạo ứng viên identity/`FEATURED_ON` có trạng thái cần review. Candidate có tên mơ hồ vào review queue. New Artist đi qua `Song` trung gian; không có Artist–Artist edge. Đường đi được xây từ seed Artist ID, Song, rồi Artist mới.
- Soft budgets khởi tạo: Song 1.540, Artist 220, Album 330 trong trần 2.200 node. Ngân sách Song chỉ nới từng 100 node sau khi collaborator discovery được cơ hội xử lý hoặc discovery kết thúc. Không có quota bắt buộc cho loại node thiếu dữ liệu.
- `run_v5.py` ghi checkpoint sau mỗi bước, in tiến độ sau khoảng 5 API calls, hỗ trợ resume và import preview run có content hash riêng. `v5_status.py` xem tiến độ không làm gián đoạn run. Import dùng lại MERGE và kiểm tra count của `preview_import.py`.

## Kiểm thử

**116 tests:** 114 pass, 2 live opt-in skip. Nhóm v5 8/8 pass: 200 Song candidates chỉ materialize 15 trong lượt đầu; Artist depth 1 được lookup trước khi depth 0 thêm nhiều Song; resume giữa stage; track `artistId` không khớp bị loại; path depth 2 bắt đầu từ seed; album tracklist không suy ra performer; tên cộng tác mơ hồ vào review; node budget không vượt giới hạn và không có Song cô lập mới trong fixture.

Dry-run: `reports/v5-offline-dry-run.json`. Lệnh live được thử một lần nhưng Neo4j driver trả `ServiceUnavailable` **trước khi iTunes được gọi**. Chẩn đoán độc lập trong môi trường agent cho thấy DNS lookup của máy Neo4j, iTunes, Wikipedia và Wikidata đều thất bại. Đây là lỗi tầng mạng của môi trường chạy này, không phải bằng chứng sai Neo4j credentials hoặc lỗi iTunes API. Không có `data/runs/v5-preview-001/metrics.json`, checkpoint crawl, hoặc `import_receipt.json` live nào được tạo.

## Trạng thái các chỉ tiêu bắt buộc

- **Artist theo depth, crawled/completed, Song/Album, nodes/edges, orphan rate:** có số ở bảng trên cho dry-run; số v5 live chưa có.
- **Collaborator candidate/resolved/enqueued/crawled:** 413 v4 carryover được giữ, 105 mention v2 được xếp để xử lý; resolved/enqueued/crawled v5 live chưa đo.
- **FEATURED_ON candidate/verified:** 14/0 ở base v2. V5 live chưa đo.
- **Discovery path hợp lệ:** fixture depth 2 qua test; chưa có path v5 live.
- **API calls, queue, stop reason:** dry-run 0 calls, queue 16, `offline_cache_dry_run_no_api_no_import`; live thử nghiệm dừng `ServiceUnavailable` trước crawl.
- **Quyền dữ liệu:** policy iTunes trong repo vẫn ghi `kg_storage: pending`. Preview theo yêu cầu người dùng là riêng tư, không phải KG công khai được duyệt. Chưa có manual review 40 cạnh hoặc precision v5.
- **Wikipedia/Wikidata:** adapter hiện có vẫn giữ nguyên; run BFS v5 này chưa gọi các nguồn đó hoặc thêm quan hệ xã hội. Cần báo coverage riêng sau một pilot có kết nối.

## Bước chạy live trong Terminal có mạng

```bash
.venv/bin/python scripts/run_v5.py --run-id v5-preview-001 --max-nodes 2200 --max-api-calls 350 --import-neo4j
.venv/bin/python scripts/v5_status.py
```

Nếu dừng vì hết API-call budget, resume với tổng ngân sách cao hơn:

```bash
.venv/bin/python scripts/run_v5.py --run-id v5-preview-001 --max-nodes 2200 --max-api-calls 700 --resume --import-neo4j
```

Sau khi lệnh kết thúc, đọc `data/runs/v5-preview-001/metrics.json` và `import_receipt.json` để đánh giá live. Không coi trần 2.200 là mục tiêu phải lấp đầy. Nếu queue còn nhiều hoặc orphan mới xuất hiện, cần tiếp tục điều chỉnh thay vì full crawl.
