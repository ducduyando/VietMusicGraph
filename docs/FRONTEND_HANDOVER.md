# Bàn giao frontend VietMusicGraph

## Phạm vi và kiến trúc

Artist 360° là màn hình chính. Network Overview, Community Explorer và Graph Explorer hỗ trợ khám phá. Chatbot GraphRAG M6 là chức năng bổ trợ, dùng FastAPI để chạy suy luận trên đồ thị đã kiểm chứng, gọi Qwen2.5-3B qua Ollama khi được bật và trả lời bằng graph QA deterministic khi cần.

- `app/backend/main.py` khai báo API, schema và điều phối chatbot.
- `app/backend/views.py` đọc snapshot, kiểm tra toàn vẹn và chuẩn hóa node, edge, bằng chứng.
- `app/backend/final_network.py` kết nối bảng Final SNA với snapshot và dựng cạnh chiếu từ các cạnh KG đã có.
- `app/frontend/src/main.tsx` điều hướng. `screens.tsx` chứa Artist 360°, Overview, Community Explorer và Graph Explorer.
- `assistant.tsx` hiển thị GraphRAG. `components.tsx` có Cytoscape và danh sách bằng chứng. `api.ts` giữ kiểu dữ liệu và các hàm gọi API.
- `app/start.ps1` build giao diện và chạy Uvicorn trên loopback. FastAPI phục vụ frontend đã build và `/api/v1` cùng origin.

## Chạy từ môi trường mới

Yêu cầu Python 3.11 trở lên và Node.js tương thích với phiên bản Vite trong lockfile. Từ thư mục repo trên PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install ".[app,analytics,graphrag]"
$env:VMG_APP_DATA_ROOT = 'E:\VietMusicGraph'
$env:VMG_APP_CAREER_RUN = 'E:\VietMusicGraph-topic\results\career-relations-full-inference'
.\app\start.ps1 -NoModel
```

Mở `http://127.0.0.1:8000` và OpenAPI tại `/docs`. `VMG_APP_DATA_ROOT` trỏ tới workspace chứa `data/snapshots/G0`, corpus và cache. `VMG_APP_CAREER_RUN` trỏ tới thư mục chứa `snapshots/G2/manifest.json`. Ví dụ trên minh họa lúc code và dữ liệu ở hai workspace. Nếu cùng một nơi, dùng thư mục kết quả mặc định trong repo. `VMG_APP_G2_TOPIC_SNAPSHOT` có thể trỏ trực tiếp tới thư mục snapshot. Khi phát triển frontend, backend có thể chạy bằng `.venv\Scripts\python.exe -m uvicorn app.backend.main:app --host 127.0.0.1 --port 8000`.

Git chứa mã nguồn và bảng kết quả tổng hợp. Snapshot, corpus, cache E5 và checkpoint chứa dữ liệu nguồn nằm trong workspace được cấp quyền. Thành viên cần nhận bản đã đóng băng từ người phụ trách dữ liệu. Nếu thiếu dữ liệu, kiểm tra `/api/v1/health` và `/api/v1/graph/snapshots`. Backend báo unavailable hoặc 503 nếu snapshot hay bảng phân tích không khớp. Không dùng tài liệu nguồn hoặc dữ liệu cục bộ ngoài phạm vi quyền đã cấp.

Bảng Final SNA mặc định ở `reports/research_execution/final_career_sna`. `VMG_APP_FINAL_SNA` có thể trỏ tới gói kết quả tương đương. Bảng chỉ được dùng khi checksum khớp manifest và checksum preview của snapshot khớp kết quả đã đo.

## Snapshot, policy và projection

| Tham số | Giá trị chính thức |
| --- | --- |
| `snapshot` | `G2_TOPIC` → `career-relations-full-inference-g2`, 5.771 node, 10.083 edge. |
| `policy` | `working` mặc định, hoặc `strict`. Working gồm ứng viên được phép suy ra. Strict giữ cạnh có nguồn đạt điều kiện strict. |
| `projection` | `music_credit` mặc định cho phân tích và SNA trong GraphRAG. Lấy danh sách từ `GET /analytics/projections`. |
| G0 | `phase01-001-g0` dùng cho đối chiếu. `G2` và `G2_IMPROVED` là alias cho các snapshot lịch sử. |

`music_credit` ghép cặp nghệ sĩ theo sản phẩm có credit đủ điều kiện. `direct_artists` giữ các quan hệ trực tiếp giữa nghệ sĩ. `combined_artists` hợp hai phép chiếu đó. `management` giữ Artist–Organization, còn `artist_collective_membership` giữ Artist–Collective. Các lớp còn lại gồm viết riêng, biểu diễn, thầy–trò và biến thể loại clique hoặc giảm trọng số clique. Topology, cộng đồng và chỉ số dùng quy ước của manifest Final SNA. Với phép chiếu hai phía, các dòng centrality có cả các loại node của phép chiếu.

Dùng chung khóa trạng thái `snapshot_id + policy + projection` trong mọi màn hình. ID cộng đồng và cạnh chiếu có nghĩa trong đúng phạm vi này. Khi đổi scope, làm mới query và bỏ lựa chọn edge/path cũ. Graph Explorer mặc định duyệt `knowledge_graph`. Truyền `projection` vào endpoint neighborhood/path nếu cần duyệt mạng chiếu. Với chatbot, `projection` chọn bảng SNA, còn đường suy luận luôn nằm trong KG. Phản hồi có `reasoning_scope` và `graph.analytics_projection` để frontend hiển thị rõ sự khác biệt.

## API phục vụ giao diện

Tất cả đường dẫn dưới đây nằm dưới `/api/v1`. Các endpoint analytics trả `available` hoặc lỗi xác định khi artifact thiếu. Dùng `offset` và `limit` để phân trang bảng chi tiết.

| Màn hình hoặc nhu cầu | Endpoint và dữ liệu |
| --- | --- |
| Trạng thái | `GET /health`, `GET /graph/snapshots`, `GET /graph/statistics`, `GET /graph/schema`. |
| Tìm thực thể | `GET /graph/search?q=...&kind=Artist`. Hỗ trợ lọc `community` theo cùng `projection`. `GET /artists` chỉ tìm nghệ sĩ. |
| Artist 360° | `GET /artists/{id}` có `topic_groups` cho viết riêng, biểu diễn, quản lý, thầy–trò. `/artists/{id}/metrics` và `/artists/{id}/network` nhận cùng scope. |
| Graph Explorer | `GET /graph/neighborhood?id=...&hops=1`. `GET /graph/path?source=...&target=...&max_hops=4`. Hỗ trợ `relation` và `projection`. |
| Evidence Inspector | `GET /graph/nodes/{id}` trả link nguồn của node và bằng chứng gắn với cạnh kề được phép. `GET /graph/edges/{id}` trả cạnh, hai đầu và `supporting_edges` khi có. Với cạnh chiếu, truyền đúng `projection` đã dùng để tạo ID. |
| Network Overview | `GET /analytics/overview`, `/rankings?metric=closeness`, `/small-world`, `/core`, `/career-layers`. |
| Community Explorer | `GET /analytics/communities`, `GET /analytics/communities/{id}`. Có thành viên, cầu nối và đồ thị. |
| Bảng SNA chi tiết | `GET /analytics/tables/{name}`. Xem `topology`, `centrality`, `top20`, `community_distribution`, `community_trials`, `community_stability`, `coreness`, `nucleus`, `bridges`, `small_world`, `null_replicates`, `rank_changes`, `sensitivity`. Sensitivity dùng `combined_artists`. |
| Chatbot | `POST /chat/query` nhận `question`, `snapshot`, `policy`, `projection`, `max_hops`. Phản hồi có `answer`, `answer_entities`, `paths`, `facts`, `sources`, `execution_mode`, `latency_ms`, `planning`, `graph`. |

Ví dụ thực tế từ G2 working. Phản hồi rút gọn các trường phục vụ frontend.

```http
GET /api/v1/analytics/overview?snapshot=G2_TOPIC&policy=working&projection=combined_artists
```

```json
{"snapshot_id":"career-relations-full-inference-g2","policy":"working","projection":"combined_artists","available":true,"network":{"edges":591}}
```

```json
{"question":"\"tlinh\" từng biểu diễn cùng ai?","snapshot":"G2_TOPIC","policy":"working","projection":"music_credit","max_hops":4}
```

```json
{"snapshot_id":"career-relations-full-inference-g2","pipeline":"M6","execution_mode":"slm_verified_verbalization","answer_entities":["itunes:artist:400263502"],"reasoning_scope":"knowledge_graph"}
```

Cạnh trong câu trả lời có ID `936727184249ec83824af8cbcbfba3a568e815c7c746ee9e1d6e1e7438930b4e`. Gọi `GET /api/v1/graph/edges/{id}?snapshot=G2_TOPIC&policy=working` để đọc bằng chứng gốc. Revision có thể trống nếu nguồn không có revision. Các số đo latency thay đổi theo lần chạy và cache.

## Tích hợp Cytoscape và Evidence Inspector

1. Dùng trực tiếp `node.id` và `edge.id` làm Cytoscape ID. Map `source` và `target` giữ đúng hai đầu. Dùng `GraphCanvas.onSelection` để gọi inspector tương ứng.
2. Với node, hiển thị riêng `source_links` và `incident_evidence`. Link nguồn gắn với node không mang trạng thái xác minh nếu backend trả null.
3. Với cạnh KG, hiển thị `evidence[].text`, `source_url`, `source_revision`, `source_record`, `status`, `source_rights` và các trường thời gian hoặc phạm vi khi có. Với cạnh chiếu, mở từng phần tử `supporting_edges`. Evidence của cạnh chiếu để rỗng vì phép chiếu không phải một khẳng định trực tiếp từ nguồn.
4. Khi người dùng chọn một đường suy luận, highlight theo `paths[i].entity_ids` và `paths[i].relationship_ids` trong `answer.graph`. Nếu đang ở view chiếu, mở overlay KG hoặc chuyển pane của câu trả lời để ID khớp.
5. Link ngoài chỉ mở với `http/https`. Nguồn analytics dùng tên bảng, snapshot, policy và projection để truy xuất lại qua API. Hiển thị thông báo thích hợp khi thiếu bằng chứng hoặc hệ thống từ chối trả lời.

## Bật chatbot với Ollama

Chạy Ollama cục bộ và chuẩn bị tag `qwen2.5:3b-instruct-q4_K_M`. Backend kiểm tra digest trong `configs/corpus_model.yaml` và dùng cấu hình context 4.096, generation budget 448 như benchmark cuối. Đặt `VMG_APP_MODEL=auto` hoặc đúng tag, rồi chạy `.\app\start.ps1 -SkipBuild`. Giữ tài nguyên E5 đúng phiên bản đã cấu hình trong cache của data root. Nếu thiếu E5, API dùng retrieval lexical. Nếu Ollama bận, thiếu model, sai digest hoặc không phản hồi, API có thể trả `deterministic_fallback` hoặc `insufficient_evidence`, kèm lý do khi có. Chế độ `-NoModel` phù hợp để demo offline.

## Kiểm tra kỹ thuật

```powershell
.venv\Scripts\python.exe -m pip install ".[app,dev,analytics,graphrag,visualization]"
.venv\Scripts\python.exe -m unittest discover -s tests
.venv\Scripts\python.exe scripts/verify_frontend_handover.py --data-root E:/VietMusicGraph --results results --output results/frontend-handover-check.json
```

Script kiểm chứng đọc các snapshot và đầu ra nghiên cứu đã đóng băng trên máy, gồm checksum của cả hai bộ tham chiếu AI. Các bảng trong `results` được dùng cục bộ. `/analytics/tables` trả kiểu số cho các chỉ số. Overview và endpoint small-world hiện tại giữ chuỗi CSV để tương thích giao diện đang bàn giao.

## Checklist bàn giao

| Trạng thái | Hạng mục |
| --- | --- |
| Đạt | Backend đọc snapshot chính thức, đối chiếu checksum KG/SNA/GraphRAG và bảng SNA theo scope. |
| Đạt | Tìm kiếm, Artist 360°, neighborhood, đường đi, inspector, cộng đồng, k-core và small-world có API. |
| Đạt | Cạnh chiếu có ID ổn định theo scope và truy về cạnh gốc. 17 loại cạnh hiện diện trong G2 có bản ghi URL bằng chứng. |
| Đạt | M6 đã chạy bằng Qwen2.5-3B cục bộ và kiểm tra chế độ fallback. |
| Giới hạn | NER/RE dùng AI-annotated reference. Held-out 10 đoạn, RE thấp. Cạnh ứng viên và kiểm chứng bằng AI giữ nguyên trạng thái. |
| Giới hạn | Link nguồn là provenance đã lưu theo snapshot. Backend không kiểm tra trực tuyến lại toàn bộ URL trong lần bàn giao. |
| Bàn giao | Làm Artist 360° thành điểm vào chính của luồng demo, giữ chatbot là chức năng bổ trợ. |
| Bàn giao | Gắn bộ chọn projection vào toàn bộ màn hình, hiển thị snapshot, policy, projection và trạng thái dữ liệu. |
| Bàn giao | Dùng inspector chung cho Cytoscape ở mọi màn hình, gồm cả hỗ trợ cạnh chiếu và liên kết revision. |
| Bàn giao | Cải thiện hiển thị SNA, cộng đồng, hạt nhân, chọn đường multi-hop và kiểm tra trải nghiệm mobile. |

Nghiệm thu frontend khi cùng một thao tác đổi scope cập nhật dữ liệu và nhãn trên tất cả các màn hình, mọi cạnh và node chọn được mở đúng inspector, đường suy luận được highlight đúng ID, và dashboard có trạng thái loading, empty, lỗi, abstain rõ ràng ở desktop lẫn mobile.
