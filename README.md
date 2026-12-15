# VietMusicGraph

VietMusicGraph kết hợp Knowledge Graph âm nhạc Việt Nam, phân tích mạng cộng tác và GraphRAG có trích dẫn. [FINAL_RESEARCH_SUMMARY.md](FINAL_RESEARCH_SUMMARY.md) là nguồn số liệu hiện hành để viết báo cáo. Các kết quả nghiên cứu theo giai đoạn được lưu trong [reports](reports/) và giữ nguyên làm hồ sơ lịch sử.

## Chạy ứng dụng cục bộ

Dùng Python 3.11 trở lên và Node.js tương thích Vite. Nhận bộ dữ liệu đóng băng từ workspace được cấp quyền trước khi khởi động.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[app,graphrag]"
$env:VMG_APP_DATA_ROOT = 'E:\VietMusicGraph'
.appstart.ps1 -NoModel
```

Mở [Bản đồ Nhạc Việt](http://127.0.0.1:8000/) hoặc [OpenAPI](http://127.0.0.1:8000/docs). Hướng dẫn dữ liệu, mô hình và kiểm tra trình duyệt ở [Frontend handover](docs/FRONTEND_HANDOVER.md).

## Kiểm tra

```powershell
.venv/Scripts/python.exe -m pip install -e ".[dev,app,analytics,leiden,graphrag,visualization]"
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m unittest discover -s tests -q
```

Git lưu mã và kết quả tổng hợp được phép chia sẻ. Snapshot, corpus, checkpoint và mẫu cấp bản ghi nằm trong workspace được cấp quyền. Quyền xem và quyền lưu dữ liệu lâu dài được kiểm tra riêng. Xem [tổng hợp cuối](FINAL_RESEARCH_SUMMARY.md) để biết trạng thái Neo4j và phạm vi nghiệm thu.
