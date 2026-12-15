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
