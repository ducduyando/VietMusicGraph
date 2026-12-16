# VietMusicGraph

VietMusicGraph kết hợp Knowledge Graph âm nhạc Việt Nam, phân tích mạng cộng tác và GraphRAG có trích dẫn. [FINAL_RESEARCH_SUMMARY.md](FINAL_RESEARCH_SUMMARY.md) là nguồn số liệu hiện hành để viết báo cáo. Đồ thị mở rộng được chốt cho thực nghiệm trong bộ nhớ. Demo mặc định dùng Knowledge Graph. Bật chế độ nghiên cứu cục bộ để khám phá đồ thị mở rộng trong bộ nhớ.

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

## Cấu trúc và bàn giao

| Thư mục | Nội dung |
|---|---|
| `src/`, `scripts/`, `configs/` | Mã dự án, lệnh thực thi và cấu hình khóa |
| `data/`, `results/`, `experiments/` | Manifest và hợp đồng đầu vào, kết quả cục bộ được cấp quyền và cấu hình thực nghiệm |
| `app/`, `tests/` | Frontend Vite, FastAPI, unit, integration và browser smoke |
| `reports/`, `figures/`, `docs/` | Kết quả, hình, kiến trúc và hướng dẫn kỹ thuật. Artifact thay thế nằm dưới `reports/historical/`. |
| `queries/cypher/` | Các truy vấn Neo4j có namespace |

- [Danh mục bảng và hình](REPORT_ASSET_INDEX.md)
- [Tái lập thực nghiệm](docs/REPRODUCIBILITY.md)
- [Kiến trúc](docs/ARCHITECTURE.md)
- [Neo4j cục bộ và hướng dẫn chạy với Neo4j làm nguồn chính](docs/NEO4J_LOCAL_DEPLOYMENT.md)
- [Acceptance matrix](reports/consolidation/expanded_followup/acceptance_matrix.csv)
- [Tích hợp và giới hạn](INTEGRATION_REPORT.md)
