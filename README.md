# VietMusicGraph

VietMusicGraph kết hợp Knowledge Graph âm nhạc Việt Nam, phân tích mạng cộng tác và GraphRAG có trích dẫn. [FINAL_RESEARCH_SUMMARY.md](FINAL_RESEARCH_SUMMARY.md) là nguồn số liệu hiện hành để viết báo cáo. Các kết quả nghiên cứu theo giai đoạn được lưu trong [reports](reports/) và giữ nguyên làm hồ sơ lịch sử.

## Chạy ứng dụng cục bộ

Dùng Python 3.11 trở lên và Node.js tương thích Vite 7. Nhận bộ dữ liệu đóng băng từ workspace được cấp quyền trước khi khởi động.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[app,graphrag]"
$env:VMG_APP_DATA_ROOT = 'E:\VietMusicGraph'
.\app\start.ps1
```

Mở [Bản đồ Nhạc Việt](http://127.0.0.1:8000/) hoặc [OpenAPI](http://127.0.0.1:8000/docs). Hướng dẫn dữ liệu, mô hình và kiểm tra trình duyệt ở [Frontend handover](docs/FRONTEND_HANDOVER.md).

## Kiểm tra

```powershell
.venv/Scripts/python.exe -m pip install -e ".[dev,app,analytics,leiden,graphrag,visualization]"
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m unittest discover -s tests -q
```

Git lưu mã và kết quả tổng hợp được phép chia sẻ. Snapshot, corpus, checkpoint và mẫu cấp bản ghi nằm trong workspace được cấp quyền. Quyền xem và quyền lưu dữ liệu lâu dài được kiểm tra riêng. Xem [tổng hợp cuối](FINAL_RESEARCH_SUMMARY.md) để biết trạng thái Neo4j và phạm vi nghiệm thu.

## Integration demo

The application defaults to the verified Knowledge Graph. Set `VMG_APP_DATA_ROOT` to the authorized workspace containing the official snapshot, frozen network outputs, and optional corpus. The Windows launcher builds the frontend and starts FastAPI. It uses the pinned local Ollama model by default. Run `.\app\start.ps1 -NoModel` for deterministic graph answers.

- [Integration report](INTEGRATION_REPORT.md)
- [Independent extraction benchmark](reports/research_execution/extraction_independent/20261216/README.md)
- [Wikipedia candidate extension](data/exports/vmg-v2-wikipedia/README.md)
- [Local Neo4j setup and subset scope](reports/research_execution/final_project_freeze/NEO4J.md)
