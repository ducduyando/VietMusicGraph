# Bàn giao ứng dụng VietMusicGraph

FastAPI phục vụ Bản đồ Nhạc Việt và API chỉ đọc trên loopback. Cùng một Knowledge Graph chính thức được dùng cho hồ sơ nghệ sĩ, tìm kiếm, bằng chứng, phân tích mạng và chatbot. Bảng mạng được kiểm tra checksum và liên kết với đúng manifest snapshot.

Trang Atlas lấy các chỉ số của đồ thị mở rộng từ `GET /api/v1/analytics/atlas-experiment`. Endpoint kiểm tra digest của lần chạy mở rộng và snapshot dùng làm mốc so sánh. API đọc từng bản ghi tiếp tục dùng Knowledge Graph đã kiểm chứng. [Kết quả và giới hạn](../FINAL_RESEARCH_SUMMARY.md#nghiệm-thu-kỹ-thuật-và-giới-hạn)

## Chạy trên Windows

Chạy từ thư mục gốc checkout sau khi nhận bộ dữ liệu đã đóng băng.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[app,graphrag]"
$env:VMG_APP_DATA_ROOT = 'E:\VietMusicGraph'
.\app\start.ps1 -NoModel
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

The Atlas opens the official Knowledge Graph and offers the historical baseline for comparison. Technical snapshot identifiers remain in the API contract.

```powershell
.venv/Scripts/python.exe -m pip install playwright
.venv/Scripts/python.exe -m playwright install chromium
.venv/Scripts/python.exe app/browser_smoke.py
```

Kết quả kiểm tra và screenshot lưu trong `results/application/` của workspace. [FINAL_RESEARCH_SUMMARY.md](../FINAL_RESEARCH_SUMMARY.md) ghi phạm vi nghiệm thu, số liệu và tình trạng lưu trữ Neo4j.

### Wikipedia extension

The [Wikipedia candidate export](../data/exports/vmg-v2-wikipedia/README.md) has a separate checksum manifest. It is available for offline inspection and is outside the default Knowledge Graph, GraphRAG and network analytics scopes. The [archived extension report](VietMusicGraph-V2.html) describes the contributor's larger local preview and may contain totals for that separate run.

The local Neo4j coursework deployment contains the authorized minimal subset under `VMGResearchSubset`. The optional Atlas overlay uses the separate `VMGRebuildV1` schema and a matching dataset receipt. Keep it disabled for the coursework subset. The demo reads the verified snapshot and uses the subset for independent readback.

See [Integration report](../INTEGRATION_REPORT.md) for the tested configuration and limitations.
