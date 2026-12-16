# Bàn giao ứng dụng VietMusicGraph

FastAPI phục vụ Bản đồ Nhạc Việt và API chỉ đọc trên loopback. Cùng một Knowledge Graph chính thức được dùng cho hồ sơ nghệ sĩ, tìm kiếm, bằng chứng, phân tích mạng và chatbot. Bảng mạng được kiểm tra checksum và liên kết với đúng manifest snapshot.

## Chạy trên Windows

Chạy từ thư mục gốc checkout sau khi nhận bộ dữ liệu đã đóng băng.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[app,graphrag]"
$env:VMG_APP_DATA_ROOT = 'E:\VietMusicGraph'
.appstart.ps1 -NoModel
```

Mở [ứng dụng](http://127.0.0.1:8000/) và [OpenAPI](http://127.0.0.1:8000/docs). Bỏ `-NoModel` nếu máy đã cài Ollama và đúng mô hình Qwen2.5-3B đã khóa trong cấu hình. Chế độ không dùng mô hình trả lời bằng suy luận đồ thị xác định. Ứng dụng và API chỉ cần một tiến trình FastAPI sau khi Vite build.

- `VMG_APP_KNOWLEDGE_GRAPH` trỏ thẳng đến thư mục snapshot có manifest nếu đặt khác vị trí mặc định dưới `results/` của data root.
- `VMG_APP_FINAL_SNA` trỏ đến gói `results/final-knowledge-graph-sna` tương ứng. Thiếu hoặc lệch checksum sẽ làm phân tích liên quan báo không khả dụng.
- `VMG_APP_CORPUS` chỉ định corpus được cấp quyền khi dùng vị trí khác với `data/canonical/corpus`.

## Kiểm tra API và giao diện

### Đọc đồ thị từ Neo4j

Với snapshot V1.4 đã nạp vào Neo4j, cài nhóm phụ thuộc `.[neo4j]` và đặt `VMG_APP_NEO4J_ENV_FILE` thành đường dẫn đến file cấu hình kết nối trên backend. Đặt `VMG_APP_NEO4J_RUN_ID` và `VMG_APP_NEO4J_DATASET_HASH` theo biên nhận import. ID phải khớp snapshot Atlas đang mở. Màn hình **Đồ thị → Đồ thị tri thức** lấy các cạnh lân cận từ truy vấn đọc Aura. Dòng dưới đồ thị hiển thị nguồn hiện tại. Khi Aura gián đoạn, Atlas hiển thị bản snapshot đã có trên máy.

### Mô hình hỏi đáp qua 9Router

Đặt các biến môi trường sau trong tiến trình FastAPI. Dùng đúng mã model hoặc tên combo mà 9Router trả về trong danh sách `/v1/models` của instance đang dùng.

```sh
export VMG_APP_9ROUTER_BASE_URL=http://127.0.0.1:20128/v1
export VMG_APP_9ROUTER_MODEL='<mã model hoặc combo>'
export VMG_APP_9ROUTER_API_KEY='<khóa 9Router>'
```

Khi cấu hình model 9Router, backend gửi yêu cầu hỗ trợ hiểu câu hỏi và trình bày qua API này. Atlas giữ truy vấn đồ thị, đường suy luận và trích dẫn từ snapshot. Khi API lỗi, hệ thống trả lại kết quả truy vấn nếu có đủ dữ kiện. Cấu hình này dành cho ứng dụng web. Các mô hình dùng trong thí nghiệm lấy cấu hình từ quy trình nghiên cứu.

- `GET /api/v1/health` xác nhận trạng thái Knowledge Graph chính thức.
- `GET /api/v1/graph/statistics?snapshot=knowledge_graph&policy=working` trả số đếm đồ thị.
- `GET /api/v1/analytics/overview?snapshot=knowledge_graph&policy=working&projection=music_credit` kiểm tra đúng gói mạng.
- `POST /api/v1/chat/query` trả câu trả lời, đường suy luận và nguồn theo cùng phạm vi.

Một alias kỹ thuật tương thích phục vụ bản frontend đã đóng băng. Một số nhãn so sánh cũ viết trực tiếp trong frontend vẫn xuất hiện vì lượt bàn giao này giữ nguyên toàn bộ file frontend.

```powershell
.venv/Scripts/python.exe -m pip install playwright
.venv/Scripts/python.exe -m playwright install chromium
.venv/Scripts/python.exe app/browser_smoke.py
```

Kết quả kiểm tra và screenshot lưu trong `results/application/` của workspace. [FINAL_RESEARCH_SUMMARY.md](../FINAL_RESEARCH_SUMMARY.md) ghi phạm vi nghiệm thu, số liệu và tình trạng lưu trữ Neo4j.

### Atlas V2 private preview

The local launcher `tmp/start-atlas.sh` selects `data/runs/vmg-v2-001` and
`results/vmg-v2-001-network`. The original launcher is retained as
`tmp/start-atlas-v1.4.sh`. Use one at a time on port 8001. The local report
at `/bao-cao-v2` is also available as `results/VietMusicGraph-V2.html`.
Its search works offline. Artist and graph links require the local app.

Use `python -m vietmusicgraph.cli expand-atlas --run-id vmg-v2-002` for a
dry run with the existing local V2 cache. Add `--save` to freeze a new private
preview. Recompute network analysis against the new manifest and a new
output directory before switching the app. The 5 null replicates in
`configs/atlas_network.yaml` are for diagnostics only. In a fresh checkout with the
same parent snapshot, `python -m vietmusicgraph.ingestion.adapters.atlas_sources`
collects live inputs. The upstream catalogs can change between runs.

Only the attributed Wikipedia projection is imported by
`python -m scripts.import_atlas_wiki data/runs/vmg-v2-001 --env ../../../.env`.
Keep `VMG_APP_NEO4J_WIKI_ONLY=1` with this receipt. The app overlays the local
catalog on live Wikipedia assertions using scoped edge IDs. Do not redistribute
the private preview, source cache or report. Run `python -m scripts.atlas_report`
to rebuild the V2-001 report after confirming the snapshot and analytics hashes.

### GitHub checkout

The [Wikipedia export](../data/exports/vmg-v2-wikipedia/README.md) includes CSV
and JSON. Point `VMG_APP_G0_SNAPSHOT` to `data/exports/vmg-v2-wikipedia`
to serve it on a fresh checkout. The app serves the [GitHub report](VietMusicGraph-V2.html)
at `/bao-cao-v2` when the local full report is unavailable. Download the HTML
file from GitHub and open it in a browser to use its interactive directory.

From the local full run, `python -m scripts.export_atlas_wikipedia data/runs/vmg-v2-001 data/exports/vmg-v2-wikipedia`
creates the attributed dataset in an empty export directory.
`python -m scripts.atlas_report --github` writes the GitHub report using
the measured V2 statistics and a directory limited to artists with Wikipedia sources.
