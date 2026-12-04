# VietMusicGraph — iTunes Search API + Wikipedia/Wikidata

Pipeline hiện hành dùng **iTunes Search API**, Wikipedia tiếng Việt và Wikidata.
Không gọi Spotify, Apple Music Developer API hoặc MusicBrainz. Không cần token
cho các API khám phá này; `.env` chỉ cần thông tin liên hệ Wikipedia và Neo4j khi import.

Mục tiêu là KG nhỏ, có bằng chứng, truy vấn được trước khi xem xét 2.000+ nodes,
5.000+ cạnh và ít nhất 10 loại quan hệ. Các mục pilot cũ bên dưới là lịch sử;
trạng thái mới nhất nằm ở phần **V1.4 priority Artist replay and live continuation**
và `data/runs/vmg-v1.4-003/smoke_report.md`.

## Kết quả đã thực thi

`data/runs/itunes-wiki-pilot-002/`: 16 seeds được chọn, 0 verified nodes, 0 edges,
match rate/precision chưa đo được, quyết định **STOP**. Trong runtime này cả iTunes,
Wikipedia, Wikidata và WDQS đều lỗi resolver/kết nối, chưa tới HTTP. Không kết luận
sai credentials: iTunes là API công khai không cần authentication. Neo4j chưa import.
Xem `smoke_report.md`, `environment.json`, `adapter_status.json` và `metrics.json`.

Lượt kiểm tra cuối: **69 tests đạt, 2 live tests skip** trong suite mặc định. Khi
bật riêng integration iTunes và Wikipedia, cả hai fail với `connection_error`.
Exit codes và logs thực tế nằm trong `reports/itunes_checks/`; không dùng unit tests
để tuyên bố API live hoặc Neo4j đã chạy thành công.

Các báo cáo Spotify/Apple Music trước đó được giữ như lịch sử; chúng không phải
kết quả pipeline mới. File `legacy_pipeline.py`, `experimental_pipeline.py`, adapters
nguồn cũ và tests tương ứng chỉ phục vụ lịch sử/hồi quy; CLI hiện hành không gọi chúng.

## Cài trên macOS

Python 3.11+; Neo4j 5.28+ hoặc 6 khi cần DB thật. Không cần Docker.

```bash
cd '/Users/doduy/Downloads/[MXH]VietMusicGraph'
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Chỉ chạy `cp .env.example .env` nếu **chưa có** `.env`. Giữ credentials hiện tại.
Đặt `WIKIPEDIA_USER_AGENT` có địa chỉ liên hệ thật; khi có dữ liệu đủ điều kiện,
điền `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`.
Không gửi secrets vào chat/CSV/log và không commit `.env`.

Trong môi trường triển khai, requests/pandas/BeautifulSoup có sẵn nhưng Neo4j driver
chưa cài được qua index; cần cài requirements trên máy có kết nối. `.git` bị sandbox
chặn ghi nên chưa khởi tạo Git/commit. Không có thao tác xoá database.

## CLI hiện hành

Chạy từ project root:

```bash
python -m src.main --diagnose
python -m src.main --pilot --run-id itunes-wiki-pilot-003
python -m src.main --report --run-id itunes-wiki-pilot-003
python -m src.main --import-neo4j --run-id itunes-wiki-pilot-003
```

Run `001` và `002` đã tồn tại nên ví dụ dùng `003`. `--report` không gọi mạng và mặc định chọn
run mới nhất của đúng pipeline. `--diagnose` chỉ thử bốn host hiện hành và xuất JSON.
`--import-neo4j` kiểm tra lại quyền, source evidence, matching và manual precision;
graph rỗng/chưa kiểm chứng bị chặn trước khi kết nối DB.

Exit code 0: thao tác thành công/GO; 2: STOP, CONDITIONAL GO hoặc import chưa đủ
điều kiện; 1: run đã tồn tại. Đọc report thay vì xem CSV có file là đã thành công.

```bash
python -m src.main --pilot --run-id itunes-wiki-pilot-003 --resume
```

Resume dùng query signatures, checkpoint và cache tạm còn hạn. Retry thất bại không
đánh dấu task hoàn thành. Cache hết hạn được lấy lại đúng rate limit; không giả vờ
đã phục hồi payload không còn tồn tại. Đổi seeds/mappings/quyền/config thì dùng run
mới. Resume không ghi đè nhãn người kiểm chứng. Có khoá tránh chạy cùng một run đồng thời.

## Seeds và identity

`config/artists.csv` giữ 18 seeds hiện có. Pilot đầu lấy 16 theo `priority`, có
Wxrdie, Cậu Phát, MCK, tlinh. Gió đã được thay bằng Cậu Phát với ID mới; các run cũ giữ nguyên. Low G/Karik chỉ tạm để sau nhằm giữ độ phủ V-pop/producer/
indie của 16 nghệ sĩ đầu; không bị xoá. Thay priority để chọn bộ khác.

Mỗi seed có `local_id`, `name`, `aliases` (phân cách `|`), `official_url` tùy chọn,
`priority`, `identity_status`. `entity_id` có thể lưu rõ trong CSV hoặc sinh ổn định
bằng local_id, không bằng tên. Không cần QID/Page ID/iTunes ID.

```bash
python scripts/add_seed.py 'Tên nghệ sĩ mới' --alias 'Bí danh' --priority 5 --manual-review
```

Wxrdie đã được người dùng xác nhận dùng iTunes artistId `1452734309`; profile
`1552856790` là nghệ sĩ khác và được ghi `rejected` cho seed Wxrdie. Quyết định này
được lưu trong `config/identity_mappings.csv`, không suy ra từ thứ tự tìm kiếm tương lai.
Các profile đúng của cùng một nghệ sĩ có thể có nhiều rows cùng entity_id; không
được gộp profile khác người chỉ vì trùng tên. Một profile không thuộc hai entity khác nhau.

Mặc định `profile_selection: first_result`: chọn profile đầu tiên cho discovery và
lookup album/song, không bắt buộc chốt thủ công mọi ID trước khi lấy catalog. Mapping
đã duyệt được ưu tiên hơn mặc định; profile đã rejected bị bỏ qua. Trạng thái mặc định
là first_result_unreviewed, không tự nhận là human_verified. Wxrdie vẫn được ghim đúng
ID đã xác nhận dù thứ tự search thay đổi. Có thể đặt reviewed_only để dùng chế độ cũ.

Báo cáo tách `catalog_preview` (đếm ID tài nguyên/quan hệ candidate trong RAM) với
verified KG nodes/edges. Khi quyền KG storage chưa được thiết lập, preview vẫn có số
liệu nhưng KG chính thức có thể bằng 0. Preview chỉ lưu số đếm; không ghi source IDs
hay biến candidate thành fact được phép import. Run mới có thể mất khoảng 6–10 phút
với 16 seed nếu cần gọi lại các lookup; cache còn hạn giúp giảm request.

Tên trùng không merge; seed mới có ID riêng. Gió luôn vào review. `--seed-file <csv>`
cho phép dùng bộ cấu hình khác; không cần sửa code.

Identity resolution ưu tiên: source ID chính xác → liên kết định danh ngoài đã
kiểm chứng → tên/aliases chuẩn hoá Unicode → metadata có evidence → người kiểm tra.
Official URL/name match là đề xuất, không tự hợp nhất. Không dùng tên làm primary key.

Mappings được người kiểm chứng điền trong `config/identity_mappings.csv`:
`entity_id,node_type,name,source_system,source_id,wikipedia_title,aliases,official_url,
verification_status,reviewed_by,evidence_url,recording_identity_confirmed,event_performance_confirmed`.
Chỉ `verification_status=verified` kèm reviewer/evidence mới được dùng. Custom Artist
có thể dùng `source_system=custom`, `source_id=local_id`, official evidence URL; không
bắt buộc có Wikipedia/Wikidata. Candidate chưa xác minh không vào nodes.csv/Neo4j.

Song là bản thu theo trackId, không phải musical work. Khác trackId giữ riêng cho
đến khi có mapping phiên bản được kiểm chứng; tên bài/thời lượng giống nhau chưa
đủ merge. Work-only composer credits không tự gán sang mọi recording.

## iTunesAdapter

`src/vietmusicgraph/itunes.py` cung cấp `search_artist`, `search_songs`, `search_albums`,
`lookup_artist`, `lookup_artist_songs`, `lookup_artist_albums`, `lookup_album`.
Search dùng country=VN, media=music, limit=50, entity phù hợp. Lookup dùng country,
id và entity=song/album khi phù hợp; không tự thêm tham số media vào lookup.
Parent collection/artist trong response được tách khỏi rows song.

`requests.Session`, timeout, retry/backoff, 403/429/5xx và giới hạn wire requests đều
được xử lý. Rate tối đa 15/minute, kể cả retry, dùng shared state và file lock. Luồng
pilot tuần tự, ngân sách tối đa 150 requests catalog cho 16 seed. iTunes không có cơ chế pagination
được giả định ở đây: không gửi offset undocumented hoặc tuyên bố có full discography.

Nguồn chính thức:
[Search API](https://performance-partners.apple.com/search-api),
[lookup examples](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/LookupExamples.html).
API này khác MusicKit Developer API và không cần Apple developer JWT.

## Storage và quyền sử dụng

`config/source_rights.yaml` phân biệt discovery trong bộ nhớ, temporary cache,
diagnostic metrics và KG storage. Tài liệu iTunes cho phép search/lookup và khuyến
nghị cache, nhưng không cấp rõ một giấy phép open-data cho KG nghiên cứu lưu lâu dài.
Do đó iTunes KG storage vẫn **pending**. Không coi endpoint công khai là quyền sao
chép catalog vào Neo4j. Cần căn cứ quyền áp dụng, scope và reviewer trước khi mở gate;
không có cờ `--force`. Facts từ Wikipedia/Wikidata được kiểm tra theo quyền của nguồn đó.

Discovery iTunes có cache lọc trường tối đa 1 giờ ở `data/discovery/itunes/`, tách khỏi
KG. Mọi CLI access dọn cache hết hạn; không có background daemon. Không archive/share
cache quá hạn. Whitelist loại previewUrl/artworkUrl và mọi trường media, không tải
ảnh/audio hoặc follow URL của chúng. Permanent run artifacts chỉ giữ user inputs,
query receipts, trạng thái và số đếm; payload catalog không được chép vào run CSVs.
Checkpoint lookup che source ID, dùng query hash; cache hết hạn phải re-fetch.

Wikidata dùng CC0, giữ statement/revision/references; Wikipedia giữ oldid, attribution,
license và history links. Chỉ field/record nguồn có quyền phù hợp được import.

## Schema và extraction

Giữ đúng 6 types: Artist, Song, Album, Collective, Competition, Event; 12 quan hệ
trong `models.SCHEMA`. `relationship_coverage.csv` liệt kê từng relation, nguồn có khả
năng cung cấp, field/evidence, rule, supported/partially_supported/unsupported và
số cạnh thực tế. Capability không phải kết quả crawl.

`MEMBER_OF` và `PARTICIPATED_IN` trong ví dụ bài toán được ánh xạ thành
`AFFILIATED_WITH`, `CONTESTANT_IN`. Không tạo quan hệ mới. Awards chưa có quan hệ
phù hợp trong schema nên không ép thành Competition hay node/cạnh mới.

CONTAINS cần collection lookup + trackId/collectionId trùng. RELEASED cần album
artistId trỏ đến Artist đã xác minh. Không tạo composer/producer/featured chỉ vì
artistName, tên album hoặc chữ “feat.”. iTunes không cung cấp credits đã định danh
đủ cho các vai trò này. Wikipedia parser nhận bảng/infobox rõ nghĩa; Wikidata chỉ
nhận P463/P264 có references và target Collective đã xác minh. Các vai trò cuộc thi
cần mùa thi cụ thể; COACHED_BY cần phân đội cùng hàng rõ ràng. Event cần xác nhận
biểu diễn đã diễn ra qua `event_performance_confirmed=true`; future lineup không đủ.
Nhóm/crew/label là Collective; không biến group credit thành credit mọi thành viên.

Mỗi cạnh có source_url, source_system, source_record, evidence, provenance,
confidence (rubric, không là xác suất), validation_status và storage_rights.
`rule_accepted` không phải `human_validated`. Nhiều evidence cho một fact được hợp
nhất; không tăng số cạnh. Collaboration projection được thống kê riêng.

## Kiểm thử và manual review

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
VMG_LIVE_INTEGRATION=1 PYTHONPATH=src python -m unittest tests.test_itunes_live tests.test_live -v
```

Unit fixtures hoàn toàn tổng hợp, không đưa vào live graph hoặc KPI. Live tests
opt-in, nếu mạng lỗi sẽ fail thật và không đổi sang fixture. Tests nguồn cũ chỉ là
hồi quy offline; pipeline mới không gọi các API đó.

Mẫu stratified tối đa 40 cạnh thật trong `manual_review.csv`: correct/incorrect/
uncertain, reviewer, reviewed_at. Cần >=37 correct; uncertain không tính đúng. Không
đủ 40 thì báo thiếu, không nhân bản cạnh. Không tự điền nhãn. Matching review là file
riêng, cần evidence_reference; fingerprint bảo vệ identity/sample. `--report` tính
lại metrics từ review; không tự tuyên bố precision khi chưa có nhãn.

## Neo4j và nghiệm thu

### v6: role-aware credits và Competition theo mùa

V6 lấy checkpoint v5 đã import làm baseline, không sửa v5. Mọi cạnh iTunes
`PERFORMED` chỉ dựa trên `track.artistId` được chuyển sang
`catalog_associations.csv` với `role_status=unresolved`; chúng không tự đổi thành
`PRODUCED`. Song chỉ còn catalog association, không có cạnh khác, được bỏ khỏi
preview v6 để dành ngân sách node cho Competition. Vai trò Artist trong
`config/role_priors_v6.csv` chỉ là prior để tìm credit; không sinh cạnh Song.

Adapter Competition đọc Wikidata Q98073778 và Q126485633, mở các mùa có QID
và Wikipedia page, rồi chỉ trích xuất bảng thí sinh/huấn luyện viên/giám khảo
có cột mùa rõ ràng. `COACHED_BY` chỉ xuất từ cùng hàng có tên coach tường minh.
Khách mời, DJ, MC, nhà sản xuất chương trình không tự thành contestant hay
judge. Identity đối chiếu Wikidata QID/Wikipedia page ID và P2850 Apple Music
artist ID; trùng tên một mình đi vào review queue.

Audit role không gọi mạng:

```bash
.venv/bin/python scripts/run_v6.py --run-id v6-preview-001 --offline-audit
```

Chạy enrichment và import preview riêng trong Terminal có mạng:

```bash
.venv/bin/python scripts/run_v6.py --run-id v6-preview-001 --max-nodes 2200 --import-neo4j
```

Đọc `data/runs/v6-preview-001/metrics.json` và `import_receipt.json`. Nếu lỗi
nguồn trước HTTP, script ghi rõ loại lỗi và không tạo receipt import. Bản v6
vẫn là preview; quyền lưu metadata iTunes lâu dài còn pending và cạnh Wikipedia
được gắn revision URL/attribution. Xem `reports/v6-implementation-status.md`.

### v5: Artist-first BFS (preview riêng từ v2)

V5 bắt đầu từ 1.049 node/1.132 cạnh của snapshot v2, không dùng v4 làm baseline
và không sửa các run cũ. V4 `pending_names` được giữ làm context; một occurrence
chỉ được dùng khi lookup v5 xác nhận lại track/title tương ứng. Bài lookup theo
Artist có `track.artistId` khác bị loại khỏi materialization. Mỗi lượt xử lý tối
đa 25 Song/Artist. Scheduler xen một lượt materialization sau mỗi ba lượt để
Artist đã tìm thấy được crawl trong khi discovery còn tiếp diễn. Soft budgets
bắt đầu ở Song 70%, Artist 10%, Album 15%; phần Song
được nới dần khi collaborator discovery đã có cơ hội chạy. Không ép quota khi
thiếu dữ liệu.

Kiểm tra khởi tạo từ cache v2/v4 cục bộ, không gọi API/Neo4j:

```bash
.venv/bin/python scripts/run_v5.py --run-id v5-preview-001 --dry-run
.venv/bin/python scripts/replay_v5_cache.py > reports/v5-cache-replay.json
```

Lệnh replay thứ hai dựng response từ candidate IDs đã quan sát ở v4 để kiểm
thuật toán offline; nó không gọi API thật và không được coi là coverage live.

Chạy trong Terminal có thể kết nối Neo4j và iTunes:

```bash
.venv/bin/python scripts/run_v5.py --run-id v5-preview-001 --max-nodes 2200 --max-api-calls 350 --import-neo4j
.venv/bin/python scripts/v5_status.py
```

Nếu dừng vì hết API-call budget, tăng **tổng** ngân sách rồi resume:

```bash
.venv/bin/python scripts/run_v5.py --run-id v5-preview-001 --max-nodes 2200 --max-api-calls 700 --resume --import-neo4j
```

Mỗi bước lưu `data/runs/v5-preview-001/state.json`. Khi chạy xong, xem
`metrics.json`, `discovery_paths.csv`, `review_queue.csv` và `import_receipt.json`.
Run Neo4j thật nằm trong `import_receipt.json`; không đoán run ID từ tên CLI.
V5 vẫn là preview riêng tư: tên featuring và Artist mới chưa qua manual review,
quyền lưu metadata iTunes lâu dài vẫn `pending`. Không coi snapshot này là KG
đã xác minh hoặc nguồn công khai.

### v4: BFS cộng tác, ngân sách 2.200 node

`scripts/run_v4.py` đọc đúng snapshot preview v2 đã import trong Neo4j, giữ 16
profile ban đầu và thêm seed `dangrangto` từ `config/artists.csv`. Tên trong
`(ft. …)`, `(feat. …)` và `(featuring …)` được tìm qua iTunes; chỉ một kết quả
artist ID khớp tên hoặc một candidate được xác nhận bằng cùng `trackId` mới được
enqueue. `FEATURED_ON` vẫn mang trạng thái ứng viên, không coi tiêu đề là credit
chính thức. Artist chỉ nối nhau gián tiếp qua Song. Shared iTunes rate limiter giữ
trần 15 request/phút, kể cả retry. `limit=200` là mức trần kết quả một lookup,
không bảo đảm đủ discography; response chạm 200 được đánh dấu truncated.

Kiểm tra base và ngân sách mà không gọi iTunes hay ghi Neo4j:

```bash
.venv/bin/python scripts/run_v4.py --run-id v4-preview-001 --max-nodes 2200 --dry-run
```

Chạy BFS; checkpoint được ghi sau mỗi bước trong `data/runs/v4-preview-001/state.json`.
Lệnh mặc định giới hạn 350 API calls để có thể dừng và resume có kiểm soát:

```bash
.venv/bin/python scripts/run_v4.py --run-id v4-preview-001 --max-nodes 2200 --max-api-calls 350 --import-neo4j
.venv/bin/python scripts/run_v4.py --run-id v4-preview-001 --max-nodes 2200 --max-api-calls 700 --resume --import-neo4j
```

`--max-api-calls` là tổng ngân sách tích lũy trên các lần resume. Có thể tăng
`--max-nodes` khi resume nhưng không vượt 2.200. Mỗi snapshot v4 có run ID Neo4j
riêng dựa trên hash nội dung; đọc ID chính xác ở `import_receipt.json`. Run v2 không
bị sửa. `metrics.json`, `review_queue.csv`, `discovery_paths.csv` nằm trong run v4.
Đồ thị này vẫn là preview riêng tư với quyền sử dụng iTunes chưa xác minh cho KG
công khai. Không dùng số node/cạnh v4 để tuyên bố đạt KPI chính thức.

### Import pilot riêng theo yêu cầu người dùng

Từ phiên bản mô hình v2, mỗi track có `artistId` khớp profile được chọn sẽ có cạnh
`Artist -[:PERFORMED]-> Song`. Collection một track chỉ tạo Song; collection nhiều
track mới tạo Album và `Album -[:CONTAINS]-> Song`. Tiêu đề có `(ft. …)` hoặc
`(feat. …)` tạo ứng viên `FEATURED_ON` khi tên khớp duy nhất một seed; node/cạnh
được gắn trạng thái cần xác minh, không tính là credit đã duyệt. Các tên không khớp
duy nhất đi vào `feature_review_candidates` của preview. iTunes lookup có giới hạn
kết quả, nên số bài thu được không được coi là toàn bộ discography.

Run `itunes-local-002` đã hết hạn cache. Để thử mô hình mới, chạy pilot mới trước:

```bash
python -m src.main --pilot --run-id itunes-v2-pilot-001
python scripts/import_private_preview.py --run-id itunes-v2-pilot-001 --all-seeds
```

Pilot có thể trả exit code 2 khi chưa đạt cổng KG chính thức dù đã hoàn thành
discovery; xem `data/runs/itunes-v2-pilot-001/` để phân biệt. Import riêng dùng
run ID `itunes-v2-pilot-001-private-catalog-all-002`, không sửa snapshot v1 đã lưu.
Lệnh `--all-seeds` dùng profile đầu tiên cho seed chưa xác minh, ghi trạng thái
`first_result_identity_unreviewed`. Nếu hai seed chọn cùng một profile, profile
thứ hai được bỏ qua và ghi trong `seed_failures`; không tự gộp danh tính.
Xem snapshot v2 trong Neo4j Browser:

```bash
python scripts/check_private_preview.py
```

Lệnh này đọc trực tiếp Neo4j và cho biết số node/cạnh của run v2 cùng danh sách
run preview khác. `nodes.csv`/`edges.csv` và `--report` thuộc KG chính thức nên có
thể vẫn bằng 0 dù preview đã import. Import thành công sẽ ghi biên nhận counts vào
`reports/<run-id>-import.json`; biên nhận này chỉ được viết sau khi Neo4j trả kết quả.

```cypher
MATCH p=(a:VMGPreview {run_id:'itunes-v2-pilot-001-private-catalog-all-002'})-[r]->(b:VMGPreview)
RETURN p LIMIT 200;
```

Để lưu bản Wxrdie catalog preview **riêng tư** trong Neo4j, chạy khi cache pilot
vẫn còn hạn và lệnh kiểm tra kết nối đã báo `connected_read_query_verified`:

```bash
python scripts/import_private_preview.py --run-id itunes-v2-pilot-001 --all-seeds
```

Script chỉ dùng profile Wxrdie 1452734309 đã xác nhận, 2 tracklist đã lookup và
các album có `artistId` khớp. Node có nhãn `VMGPreview`, `VMGSmoke` và label nghiệp vụ;
`usage_status=private_pilot_user_requested_rights_unresolved`. Dữ liệu này là bản
pilot chưa được duyệt, không được dùng làm số liệu KG chính thức hoặc phát hành.
`MERGE` theo run ID/ID và kiểm tra counts; chạy lại với cùng dữ liệu không tạo trùng.
Nếu cache hết hạn, chạy lại pilot để lấy nguồn mới rồi dùng run ID mới. Không kéo
dài TTL hoặc đưa các ứng viên khác vào DB để giữ con số cũ.

Trong Neo4j Browser, xem kết quả:

```cypher
MATCH (n:VMGPreview {run_id:'itunes-local-002-private-catalog-001'})
OPTIONAL MATCH (n)-[r {run_id:'itunes-local-002-private-catalog-001'}]->()
RETURN count(DISTINCT n) AS nodes, count(DISTINCT r) AS edges;
```

Để xóa riêng pilot này khi không còn cần xem:

```cypher
MATCH (n:VMGPreview {run_id:'itunes-local-002-private-catalog-001'}) DETACH DELETE n;
```

Lệnh import chính thức `python -m src.main --import-neo4j` vẫn áp dụng kiểm tra
quyền nguồn và đánh giá thủ công cho KG đã duyệt.

Kiểm tra `.env`, DNS/TCP/TLS và query xác thực bằng lệnh chỉ đọc:

```bash
python -m pip install -r requirements.txt
python scripts/check_neo4j.py
```

Kết quả `connected_read_query_verified` mới xác nhận được đăng nhập và chạy query.
`blocked_before_authentication` là lỗi trước xác thực; không kết luận mật khẩu sai.
Báo cáo `reports/neo4j-connectivity.json` không chứa URI, username, password hoặc
thông điệp exception từ driver. Lệnh này không import hoặc sửa database.

Xem đồ thị pilot ngay trên máy, không cần Neo4j (chỉ profile đã được xác nhận):

```bash
python scripts/view_graph.py --run-id itunes-local-002
# Nếu môi trường không cho mở cổng localhost:
python scripts/view_graph.py --run-id itunes-local-002 --snapshot
```

Lệnh đầu mở server tại `http://127.0.0.1:8765`. Lệnh `--snapshot` in đường dẫn HTML
để mở bằng trình duyệt. Đây là catalog preview tạm, không phải CSV KG được phê duyệt.
Snapshot nằm trong discovery cache với hạn ngắn nhất của các response gốc; màn hình
xóa dữ liệu khi hết hạn và cache housekeeping xóa cả HTML cùng receipt. Không chia sẻ
hoặc lưu snapshot lâu dài. Cache hết hạn thì cần pilot mới, không gia hạn dữ liệu cũ.
Các node/cạnh có link nguồn và trạng thái candidate; không suy ra performer, featured,
producer hoặc songwriter. Hiện mặc định Wxrdie ID 1452734309 đã được người dùng xác
nhận; có thể chọn profile đã xác nhận khác qua `--artist-id`. Không có gọi API mới
trong lệnh xem. Bật “Hiện node rời” để xem toàn bộ tài nguyên đã quan sát.

Tái sử dụng env/driver, VMGSmoke + business labels, constraints và MERGE theo run_id/id.
Một run là snapshot bất biến: import hai lần phải giữ nguyên counts; dữ liệu thay
đổi cần run mới. Provenance được JSON hoá thành thuộc tính; không thêm node trung gian.
Idempotence/Cypher hiện mới có unit contract tests, chưa xác minh trên DB thật.
`cypher/statistics.cypher`, `cypher/analysis.cypher` chứa query giới hạn đúng run.
Không diễn giải degree pilot nhỏ thành ảnh hưởng nghệ sĩ; GDS chỉ dùng khi kiểm tra
được plugin/version, không giả định có sẵn.

GO cho pilot yêu cầu matching accuracy >=95%, ít nhất 8 seed matches kiểm chứng,
30 recording thật, 6 relation types có evidence, 37/40 correct và quyền nguồn phù hợp.
CONDITIONAL GO chỉ cho phần pilot có quyền/đã có facts, không mở full crawl.
STOP nếu không có fact hoặc thiếu kết nối. Targets 2.000+/5.000+/10 loại quan hệ
cần đánh giá sau pilot; không cam kết trong khi chưa có coverage thật.

## Các file chính

- `src/main.py`: bốn lệnh CLI.
- `itunes_pipeline.py`: điều phối pilot/discovery/quality/report/import.
- `itunes.py`: API, rate limit, cache tạm, checkpoint/resume.
- `wiki_adapter.py`, `wikipedia.py`: identity, statements, bảng/infobox, references.
- `resolution.py`, `identity.py`, `normalize.py`: stable IDs và review mappings.
- `models.py`, `validation.py`, `usage.py`: schema, evidence và quyền theo purpose.
- `graph.py`, `metrics.py`, `evaluation.py`: CSV, Neo4j, metrics/review.
- `reports/itunes_repository_audit.md`: audit và các giới hạn triển khai.

## V6.1: catalog associations tách khỏi credit theo vai trò

V6.1 dựng lại từ snapshot v5/v6 và Wikipedia/Wikidata cache đã có, không gọi API khi chạy lệnh đầu:

```bash
.venv/bin/python scripts/run_v61.py --run-id v6.1-preview-001 --max-nodes 2200
```

Kết quả nằm trong `data/runs/v6.1-preview-001/`. `preview.json` là semantic preview
với 6 node types và 12 relation types hiện có; `catalog_associations.csv` lưu riêng
`artist_id → track_id` với trạng thái vai trò chưa xác định. Catalog link không được
tính vào semantic edge hoặc PERFORMED. `competition_candidates.csv` giữ các fact trích
được từ cache, `review_queue.csv` giữ identity và ô bảng mơ hồ, `bfs_queue.csv` và
`checkpoint.json` trỏ tới hàng đợi v5 chưa crawl tiếp. `discovery_paths.csv` là các
đường khám phá candidate qua catalog và title featuring; không có cạnh Artist–Artist.

Nếu Terminal có mạng, chỉ truy vấn **identity thiếu trong cache** rồi import preview
riêng tư vào Neo4j:

```bash
.venv/bin/python scripts/run_v61.py --run-id v6.1-preview-001 --max-nodes 2200 --resolve-online --import-neo4j
.venv/bin/python scripts/check_v61_neo4j.py --run-id v6.1-preview-001
```

Neo4j dùng `:VMGPreview` và 12 quan hệ ngữ nghĩa của schema. Catalog layer dùng
`[:VMGCatalogLink]` trong namespace private preview; loại quan hệ này không thuộc
schema KG chính thức và phải loại khỏi query đếm semantic edges. Script kiểm tra độc
lập ba số: node, semantic edges và catalog links. Import dùng MERGE theo run ID/ID;
v5/v6 không bị sửa. Nếu kết nối DNS Neo4j thất bại, export vẫn tồn tại và metrics ghi
`neo4j_import=not_imported`; không có `import_receipt.json`.

Nguồn iTunes còn `storage_rights=pending`; toàn bộ preview là candidate, không phải
KG đã qua manual review. Không dùng nhãn `role_verified` cho title featuring hay
catalog artistId. Chi tiết giới hạn và số liệu: `reports/v61-quality-report.md`.

## V6.1-R: giữ nguyên graph, chỉ phục hồi credit theo vai trò

Lệnh này lấy **snapshot v6.1 hiện có trên đĩa** làm baseline. Nó giữ nguyên Artist,
Song, Album, Competition, mọi semantic edge và sao chép checkpoint/BFS context sang run
mới. Nó không crawl BFS hoặc Competition và không import `VMGCatalogLink`:

```bash
.venv/bin/python scripts/run_role_recovery.py --run-id v6.1-role-recovery-001
```

`data/runs/v6.1-role-recovery-001/preview.json` chứa graph semantic đầy đủ;
`unresolved_credits.csv` chứa từng Artist–Song association chưa đủ role evidence.
`accepted_role_credits.csv` chỉ có cạnh mới đáp ứng điều kiện. Baseline v6.1 được
kiểm tra SHA-256 trước và sau khi chạy, không ghi đè.

Để thêm credit đã được đối chiếu với **đúng recording**, nhập vào
`config/role_credit_evidence.csv`: artist_id, track_id, recording_id, role,
source_system, source_url, source_record, evidence, confidence, validation_status,
storage_rights, reviewed_by. `recording_id` phải đúng `track_id`; role phải được nêu
rõ trong evidence; chỉ `human_verified` và `storage_rights=permitted` mới tạo cạnh.
Hàng chưa đạt điều kiện được ghi vào `credit_evidence_review.csv`. Không tự điền
`human_verified` chỉ vì tìm thấy URL hoặc title. Nếu thay đổi evidence sau khi đã
import, dùng run ID mới để giữ snapshot bất biến.

Import private preview và kiểm tra độc lập khi Terminal có kết nối Neo4j:

```bash
.venv/bin/python scripts/run_role_recovery.py --run-id v6.1-role-recovery-001 --import-neo4j
.venv/bin/python scripts/check_role_recovery_neo4j.py --run-id v6.1-role-recovery-001
```

Lệnh kiểm tra yêu cầu count khớp export và **0 `VMGCatalogLink` trong namespace run
v6.1-R**. Xem `reports/v61-role-recovery-report.md` để biết số liệu và hạn chế nguồn.

## V6.1 layered: khôi phục cách xem đồ thị kết nối

`v6.1-layered-001` được dựng trực tiếp từ snapshot v6.1 để giữ khả năng duyệt
Artist–Song–Album. Nó giữ 1.437 `VMGCatalogLink` trong **lớp khám phá riêng của
private preview**; 1.014 cạnh semantic vẫn được đếm riêng. Catalog link chưa xác
định vai trò và không phải `PERFORMED` hay `PRODUCED`.

```bash
.venv/bin/python scripts/run_role_recovery.py --run-id v6.1-layered-001 --preserve-catalog-layer
.venv/bin/python scripts/run_role_recovery.py --run-id v6.1-layered-001 --preserve-catalog-layer --import-neo4j
.venv/bin/python scripts/check_v61_neo4j.py --run-id v6.1-layered-001
```

Lệnh import chỉ cần chạy khi Neo4j kết nối được. Sau khi kiểm đếm thành công,
dùng `cypher/v61_layered_visualize.cypher` trong Neo4j Browser. Report đầy đủ ở
`reports/v61-layered-improvement-report.md`. Snapshot v6.1 và v6.1-R không bị sửa.

## V6.2: pilot tìm credit từ recording, giữ v6.1-R làm baseline

`scripts/run_v62.py` đọc `data/runs/v6.1-role-recovery-001/preview.json` và 1.437
association chưa giải quyết. Nó tìm Wikidata item của bài hát qua tên rồi chỉ
chấp nhận item có `P10110` trùng **đúng iTunes track ID**. Artist phải khớp
Wikidata QID đã có hoặc `P2850` trùng iTunes artist ID. Các statements `P175`,
`P162`, `P86`, `P676` lần lượt là nguồn cho performer, producer, composer,
lyricist; `FEATURED_ON` cần nguồn riêng và không được suy từ title. Wikipedia
tiếp tục phục vụ context ở pipeline hiện có; pilot role v6.2 chưa lấy credit từ
Wikipedia văn bản tự do. Tên trùng, primary role và catalog artistId
không tạo role edge.

Pilot có retry, maxlag handling, giới hạn call và checkpoint theo pair. Có thể
đặt `WIKIPEDIA_USER_AGENT` trong `.env` với contact thật của dự án:

V6.2 lấy tối đa 5 kết quả mỗi ngôn ngữ, tải các Wikidata entities theo batch và
giới hạn toàn cục 15 request/phút. HTTP 429 có `Retry-After` dài sẽ dừng, ghi thời
điểm được phép resume vào checkpoint, không gửi tiếp ngay.

```bash
.venv/bin/python scripts/run_v62.py --run-id v6.2-wikidata-pilot-001 --pilot-count 40 --max-api-calls 100 --competition-crawl 3
```

`competition_discovery_queue.csv` ưu tiên Artist có Competition edge nhưng chưa có
semantic Song edge. Lookup iTunes, khi được chạy, chỉ tạo discovery proposals;
không tự thêm Song hoặc role edge. Checkpoint BFS gốc được sao chép thành
`bfs_checkpoint.json`, cùng queue và discovery paths; scheduler không bị thay đổi.

Kết quả và giới hạn thực tế nằm ở
`data/runs/v6.2-wikidata-pilot-001/smoke_report.md`. Lệnh trả mã 2 khi pilot bị chặn
hoặc chưa có role edge mới. Không import Neo4j nếu pilot chưa hoàn thành. Snapshot
v6.1-R và các run cũ không bị ghi đè.

## V6.2b: hai pilot độc lập từ v6.1-R

`scripts/run_v62b.py` giữ nguyên 2.016 node và 1.014 cạnh của v6.1-R.
Role pilot tái sử dụng 40 kết quả Wikidata P10110 âm tính của v6.2, kiểm tra
ISRC khi có, rồi tìm recording và role relation bằng MusicBrainz. MusicBrainz
chỉ bổ sung credits; iTunes và Artist-first BFS không bị thay thế. Tên, primary
role hoặc iTunes artistId đơn độc không tạo role edge. MusicBrainz yêu cầu
`VMG_MUSICBRAINZ_CONTACT` (email hoặc URL HTTPS liên hệ thật) trong `.env`.

Competition pilot chạy riêng: lấy 5–10 Artist có cạnh Competition, tái dùng
lookup iTunes thật đã lưu, rồi tìm thêm catalog candidates khi API truy cập được.
Candidate IDs không tạo Song/Album hay semantic role edge. Preview không chứa
`VMGCatalogLink`. Chỉ import Neo4j nếu pilot có cạnh mới với role evidence và
quyền lưu phù hợp.

```bash
.venv/bin/python scripts/run_v62b.py --run-id v6.2b-preview-001 --pilot-count 40 --competition-artists 8 --mb-api-calls 100 --itunes-api-calls 30
```

Kết quả: `data/runs/v6.2b-preview-001/metrics.json`, `smoke_report.md`, hai
pilot selections, review queue và checkpoints. Lệnh trả mã 2 nếu pilot chưa
nghiệm thu; có thể chạy lại cùng run ID để resume.
# Fresh Rebuild V1 (private preview)

`scripts/run_rebuild_v1.py` builds a new six-node, thirteen-relation graph. It does not copy any prior graph node or edge. It replays retained iTunes source records and MediaWiki revisions when live DNS is unavailable; `--source live` uses `/lookup` with the shared 15 requests/minute limiter. This version uses iTunes, Wikipedia and Wikidata only. Historical code and snapshots remain available for comparison.

On macOS:

```bash
cd '/Users/doduy/Downloads/[MXH]VietMusicGraph'
source .venv/bin/activate
python scripts/run_rebuild_v1.py --run-id vmg-rebuild-v1-001 --source auto --seed-count 16 --max-depth 1 --max-steps 120
python scripts/run_rebuild_v1.py --run-id vmg-rebuild-v1-001 --source auto --resume --max-depth 1 --max-steps 500
python -m unittest tests.test_rebuild_v1
# When your Terminal can reach iTunes, start a fresh run to test live calls:
python scripts/run_rebuild_v1.py --run-id vmg-rebuild-v1-live-001 --source live --seed-count 16 --max-depth 1 --api-budget 45
```

`--source replay` uses prior source records, not prior graph edges. `--source live` attempts actual iTunes calls; if DNS is unavailable, the script records replay mode. A completed lookup never proves a complete discography. The report records whether this run made successful live HTTP calls. The seed and role policies are editable in `config/artist_seeds.csv`, `config/competition_seeds.csv`, and `config/role_overrides.csv`. Low G remains unresolved until its ID is corroborated; the live resolver searches both `Low G` and `LowG` and does not select the first result.

Outputs are in `data/runs/<run-id>/`: `preview.json`, `nodes.csv`, `edges.csv`, `metrics.json`, `discography_coverage.csv`, `artist_candidates.csv`, `review_queue.csv`, `discovery_paths.csv`, `acceptance.json`, `smoke_report.md`, and a resumable `bfs_checkpoint.json`. The preview labels fixed role edges `inferred_candidate`. `source_supported_candidate` from Wikipedia tables also awaits editorial review. The iTunes catalog metadata storage and redistribution rights remain pending, so these outputs are for a private evaluation only; no artwork or audio previews are stored.

To attempt a separate Neo4j import after configuring `.env`:

```bash
python scripts/import_rebuild_v1.py --run-id vmg-rebuild-v1-001
```

The importer creates `VMGRebuildV1` plus the six business labels. It uses `(run_id,id)` uniqueness and idempotent `MERGE`; older runs are untouched. If Aura DNS fails, inspect CSV/JSON locally and retry the import from a networked Terminal. See `cypher/rebuild_v1_analysis.cypher` for count and visualization queries. Do not present inferred edges as verified music credits or publish the iTunes-derived graph while its usage rights remain unresolved.
# V1.1 targeted Album/EP recovery

`scripts/run_recovery_v11.py` starts from `vmg-rebuild-v1-002` and creates a separate run. It preserves every baseline node and edge and leaves the Dual-Seed BFS checkpoint untouched. The registry joins 421 missing V1 collection IDs with retained Album metadata, `track.collectionId` records, known Album IDs, and existing Album nodes. It only materializes multi-track Albums when the declared track count matches distinct source track IDs and the Artist ID is consistent. It keeps partial, ambiguous, and unavailable collections in `collection_registry.csv`.

```bash
cd '/Users/doduy/Downloads/[MXH]VietMusicGraph'
source .venv/bin/activate
python scripts/run_recovery_v11.py --run-id vmg-recovery-v1.1-001 --source auto
# On a networked Terminal, continue the same run with VN/US lookups:
python scripts/run_recovery_v11.py --run-id vmg-recovery-v1.1-001 --source live --resume --api-budget 45
python -m unittest tests.test_collection_recovery
```

The live pass checks known IDs first, then the 16 original Artist profiles and pending collections. A global 15 requests/minute limiter, retry/backoff, timeout, and persistent `live_discovery_checkpoint.json` apply. Alternate title search yields identity candidates only; it never merges a different collection ID by title. `HVL` ID `6796647839` remains pending until a VN/US lookup succeeds or fails at HTTP level. The older HVL ID `6779205137` is a distinct collection.

Outputs are in `data/runs/<run-id>/`: `album_recovery_report.md`, `root_cause_before.json`, `collection_registry.csv`, `artist_discography_coverage.csv`, `missing_known_albums.csv`, `recovered_album_summary.csv`, `recovered_album_tracklists.csv`, `orphan_analysis.csv`, `metrics.json`, `acceptance.json`, `preview.json`, `nodes.csv`, and `edges.csv`. The V1.1 output is a private candidate preview; iTunes metadata storage and redistribution rights remain pending.

When the run is ready and Neo4j is reachable, import its separate namespace:

```bash
python scripts/import_rebuild_v1.py --run-id vmg-recovery-v1.1-001
```

Use `cypher/recovery_v11_analysis.cypher` to check counts and known Album tracklists. If the live pass changes a run that has already been imported, use a new run ID before importing the changed dataset.

## V1.2 relationship reconciliation

`scripts/run_reconciliation_v12.py` reads the immutable `vmg-recovery-v1.1-001` preview and retained iTunes/MediaWiki source records. It audits every Album for missing `RELEASED`/`CONTAINS` and exact source track IDs, then parses the four Rap Việt season team tables. It does not recrawl, change BFS, or add Song/Album nodes. An unlinked competition name becomes a source-scoped Artist candidate; a repeated name across seasons stays in the identity review queue rather than being merged by name.

```bash
cd '/Users/doduy/Downloads/[MXH]VietMusicGraph'
PYTHONPATH=src .venv/bin/python -m unittest tests.test_rebuild_v1 tests.test_collection_recovery tests.test_reconciliation_v12 -q
.venv/bin/python scripts/run_reconciliation_v12.py --run-id vmg-reconciliation-v1.2-new-001
```

The completed preview is `vmg-reconciliation-v1.2-002`; choose a new run ID to reproduce it without overwriting snapshots. The output includes `album_relationship_audit.csv`, `album_contains_coverage.csv`, `artist_album_paths.csv`, `competition_team_audit.csv`, `competition_membership_coverage.csv`, `missing_relationships.csv`, `acceptance.json`, and `smoke_report.md`. All V1.1 nodes and edges are preserved under the new run ID. The existing V1.1 album paths already pass local integrity checks; a missing visual path may reflect a Browser result limit or an incorrect run filter.

On a Terminal that can resolve Neo4j Aura DNS, import and run independent readback checks:

```bash
.venv/bin/python scripts/import_rebuild_v1.py --run-id vmg-reconciliation-v1.2-002
.venv/bin/python scripts/check_reconciliation_v12.py --run-id vmg-reconciliation-v1.2-002
```

The importer writes `import_receipt.json`; the second command writes `neo4j_acceptance.json` and updates acceptance check P only when the database returns the expected counts and paths. See `cypher/reconciliation_v12_acceptance.cypher` for Browser queries. A DNS-blocked run is not an import success. The iTunes-derived preview remains private while storage and redistribution rights are pending.

## V1.3 Album connectivity and Team captions

The completed `vmg-graph-fix-v1.3-001` preview preserves all V1.2 IDs and edges. It materializes source-supported **partial** multi-track Albums from the V1.1 collection registry when a collection ID, Album artist ID and at least one existing Song track ID agree. Each partial Album has `tracklist_complete=false`; missing tracks are never invented. One-track singles remain Song-only. It also renames competition Collectives to `Team <name> — <series> mùa <number>` (plus Live Stage when relevant), keeping their IDs and edges.

To regenerate from the same baseline, choose a new run ID:

```bash
PYTHONPATH=src .venv/bin/python -m unittest tests.test_rebuild_v1 tests.test_collection_recovery tests.test_reconciliation_v12 tests.test_graph_repair_v13 -q
.venv/bin/python scripts/run_graph_fix_v13.py --run-id vmg-graph-fix-v1.3-new-001
```

To import the completed preview from a Terminal that can reach Aura and verify actual database paths:

```bash
.venv/bin/python scripts/import_rebuild_v1.py --run-id vmg-graph-fix-v1.3-001
.venv/bin/python scripts/check_graph_fix_v13.py
```

See `data/runs/vmg-graph-fix-v1.3-001/detailed_report.md` for the full audit and Neo4j readback, `unlinked_song_audit.csv` for each Song still outside an Album and its next action, and `cypher/graph_fix_v13.cypher` for focused Artist–Album–Song, Team and full-graph visualizations. The full Browser rendering can be truncated by its result or visualization limits even when the focused paths exist in Neo4j. This remains a private candidate preview while iTunes metadata rights are pending.
# V1.4 priority Artist replay and live continuation

V1.4 extends `vmg-graph-fix-v1.3-001` without modifying its snapshot. The
default command replays retained V5 source records for locked Artist IDs and
marks all newly inferred role edges as candidates. It does **not** claim a
live API crawl or complete discographies.

```bash
.venv/bin/python scripts/run_v14.py --run-id vmg-v1.4-003 --source replay
```

The current preview and coverage files are in
`data/runs/vmg-v1.4-003/`. The ten-season registry is
`config/competition_seeds_v14.csv`; seasons without source resolution stay in
the registry and are not materialized as graph nodes. Unresolved priority
Artist names stay in `artist_identity_candidates.csv`.

On a Terminal with working DNS, use a **new run ID** for a live iTunes pilot:

```bash
.venv/bin/python scripts/run_v14.py --run-id vmg-v1.4-live-001 --source live --api-budget 30
.venv/bin/python scripts/run_v14.py --run-id vmg-v1.4-live-001 --source live --api-budget 30 --resume
```

Live identity searches collect candidate profiles for review and never lock
the first result automatically. Add a confirmed ID to the Artist seed registry
before crawling that Artist. Check source rights before importing the private
preview; importing does not make iTunes metadata freely redistributable.

```bash
.venv/bin/python scripts/import_rebuild_v1.py --run-id vmg-v1.4-003
```

The import command writes `import_receipt.json` only after Neo4j readback
counts match the preview. For a graph preview in Neo4j Browser:

```cypher
MATCH p=(a:VMGRebuildV1 {run_id:'vmg-v1.4-003'})-[:RELEASED]->(b:Album)-[:CONTAINS]->(s:Song)
RETURN p LIMIT 100;
```

## V1.4 Competition continuation and user-confirmed profiles

`config/identity_locks_v14.csv` records the Apple Music profile links supplied
for Low G (`1537153447`) and Shiki (`151975111`). These IDs are also locked in
`config/artist_seeds.csv`. The crawler tries VN iTunes lookup first and falls
back to US for these profiles when VN has no tracks or albums. Profile IDs are
identity anchors; individual music role edges still follow the private
fixed-role candidate policy.

The program-specific Wikipedia crawler uses the five new season pages in
`config/competition_seeds_v14.csv`. It only materializes contestant edges from
explicit cast tables and competition live Songs from stage tables with a Song
and performer column. A failed page fetch or ambiguous Artist remains pending
in the audit/review files. The new run preserves all IDs and edges from
`vmg-v1.4-live-001`.

From a Terminal with working DNS, resume the prepared run:

```bash
.venv/bin/python scripts/run_v14_competitions.py \
  --run-id vmg-v1.4-competition-006 --source live --resume \
  --wiki-budget 10 --itunes-budget 40 --max-steps 40
```

Read `data/runs/vmg-v1.4-competition-006/smoke_report.md`,
`competition_source_audit.csv`, `competition_review_queue.csv`, and
`metrics.json` afterward. `cache_missing_live_not_requested` and
`blocked_dns_before_http` are not completed crawls; `--resume` retries them.
The current agent-side run has 9 Competition seasons from cached MediaWiki
revisions; Em Xinh season 1 and the two locked Artists remain pending because
agent DNS failed before HTTP. Neo4j import remains an explicit step after checking evidence and
storage rights:

```bash
.venv/bin/python scripts/import_rebuild_v1.py --run-id vmg-v1.4-competition-006
```
