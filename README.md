# VietMusicGraph — Nền tảng dữ liệu âm nhạc Việt Nam

VietMusicGraph là dự án nghiên cứu đại học về đồ thị tri thức âm nhạc Việt Nam. Dự án kết hợp dữ liệu có cấu trúc, văn bản tiếng Việt, phân tích mạng cộng tác nghệ sĩ và trả lời câu hỏi có trích nguồn.

## Khôi phục đồ thị và chuẩn bị corpus

Đã khôi phục G0 từ archive nghiên cứu trên `origin/main` và tạo corpus tiếng Việt. Các dataset nằm ở `data/snapshots/G0/`, `data/canonical/corpus/` và `data/annotations/` trong môi trường cục bộ. Xem [báo cáo chuẩn bị dữ liệu](reports/dataset_preparation/dataset_preparation_report.md).

```text
git fetch origin main
python -m pip install -e ".[dev,visualization]"
vietmusicgraph prepare run --config configs/dataset_preparation.yaml --run-id phase01-001
vietmusicgraph prepare run --config configs/dataset_preparation.yaml --run-id phase01-001 --resume
vietmusicgraph inspect data/snapshots/G0
```

Kho dữ liệu thô và các dataset xuất có phạm vi quyền nguồn riêng. Snapshot G0, G1, G2, corpus, annotations, dự đoán và cache mô hình được dùng từ workspace cục bộ đã cấp quyền. Git lưu mã, hình khoa học và [bảng kết quả tổng hợp](reports/research_execution/README.md).

## Cài đặt và chạy

Yêu cầu Python 3.11 trở lên. Chạy từ thư mục gốc của repository. Trên Windows PowerShell, có thể dùng trực tiếp Python trong môi trường ảo.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -e .
.venv/Scripts/python.exe -m vietmusicgraph.cli audit
.venv/Scripts/python.exe -m vietmusicgraph.cli baseline
```

Trên macOS và Linux, dùng `python3 -m venv .venv` rồi thay `.venv/Scripts/python.exe` bằng `.venv/bin/python`. Khi môi trường đã được kích hoạt, dùng trực tiếp lệnh `vietmusicgraph`.

```text
vietmusicgraph build --run-id rehearsal-01 --config tests/fixtures/pipeline.yaml --input tests/fixtures/replay.json --dry-run
vietmusicgraph build --run-id rehearsal-01 --config tests/fixtures/pipeline.yaml --input tests/fixtures/replay.json --max-steps 1
vietmusicgraph build --run-id rehearsal-01 --config tests/fixtures/pipeline.yaml --input tests/fixtures/replay.json --resume
vietmusicgraph inspect data/runs/rehearsal-01
```

Ví dụ trên chạy offline với dữ liệu tổng hợp. Để phát lại dữ liệu nghiên cứu đã được cấp quyền, đặt checkpoint bản ghi nguồn V5 tại `data/runs/v5-preview-001/state.json` hoặc chỉ định đường dẫn thực tế, rồi chạy:

```text
vietmusicgraph build --run-id g0-replay-01 --config configs/pipeline.yaml --source replay --input data/runs/v5-preview-001/state.json
vietmusicgraph baseline --input data/runs/vmg-rebuild-v1-002/preview.json
```

`--resume` yêu cầu cùng cấu hình, cùng dữ liệu đầu vào và cùng seed. `--max-steps` đặt giới hạn số bước cho lần gọi. Với nguồn live, chọn rõ `--source live` và đặt ngân sách trong YAML. Kết quả iTunes ở trạng thái preview riêng tư. Extra `.[neo4j]` bổ sung driver Neo4j và dotenv cho `vietmusicgraph neo4j check` và `vietmusicgraph neo4j import --input <preview.json>`. Lệnh import đòi hỏi quyền lưu trữ phù hợp với từng nguồn.

## Mã nguồn và dữ liệu

| Đường dẫn | Vai trò |
| --- | --- |
| `src/vietmusicgraph/` | Adapter, chuẩn hóa, crawler, schema, snapshot, đánh giá thủ công và các giao diện nghiên cứu |
| `configs/` | Pipeline, schema, quyền sử dụng nguồn và registry đã có từ nhánh gốc |
| `data/` | Quy ước lưu dữ liệu cục bộ và manifest đã rà soát |
| `queries/cypher/` | Truy vấn snapshot và truy vấn của các schema cũ |
| `tests/` | Unit, integration, regression và fixtures tổng hợp |
| `docs/`, `reports/` | Kiến trúc, báo cáo kỹ thuật, bảng kết quả thực nghiệm và hình khoa học |

G0 là đồ thị cơ sở, khôi phục từ snapshot `vmg-v1.4-competition-006`. G1 bổ sung ứng viên từ văn bản, G2 áp dụng kiểm tra tự động với schema và span bằng chứng, còn G3 là phép chiếu mạng cộng tác nghệ sĩ. Các cạnh suy ra, cạnh có nguồn và credit được người rà soát mang trạng thái riêng. Xem [Kiến trúc](docs/ARCHITECTURE.md), [Nguồn gốc dữ liệu](docs/DATA_PROVENANCE.md) và [Schema](docs/GRAPH_SCHEMA.md).

## Chạy thí nghiệm

```powershell
python -m pip install -e ".[dev,analytics,leiden,graphrag,app,visualization]"
vietmusicgraph research run --run-id research-local-001 --dry-run
vietmusicgraph research run --run-id research-local-001 --task preflight
```

Để chạy toàn bộ sau khi preflight đạt và đã chuẩn bị Ollama cùng chỉ mục dense, tiếp tục với `--resume`. Nếu chưa tạo run, dùng lệnh dưới đây mà bỏ `--resume`.

```powershell
vietmusicgraph research run --run-id research-local-001 --resume
```

Dùng `--task` với `model_benchmark`, `model_extraction`, `graph_enrichment`, `network_g0`, `network_g2`, `qa_benchmark`, `qa_model_comparison` hoặc `qa_enrichment_sensitivity` để chạy một mục cùng các phụ thuộc. Cấu hình và cách chuẩn bị Ollama, mô hình dense, snapshot và corpus có trong [lệnh tái lập](reports/research_execution/reproduction_commands.md). Kết quả chạy đã đo và giới hạn được ghi trong [báo cáo cuối](reports/research_execution/final_research_report.md).

Bộ thí nghiệm kiểm chứng ngữ nghĩa nằm trong `configs/evidence_experiments.yaml`. Bộ này bổ sung cửa sổ văn bản theo câu, kiểm chứng vị từ độc lập, phân tích độ nhạy phép chiếu mạng và so sánh GraphRAG trên cùng ID câu hỏi. Đầu ra được ghi theo run ID. [Cách chạy và tiếp tục từ checkpoint](docs/EVIDENCE_EXPERIMENTS.md).

## Khởi động ứng dụng

Sau khi có snapshot và số liệu mạng cục bộ, dùng Node.js tương thích Vite và chạy từ PowerShell ở thư mục gốc. Lệnh khởi động cài gói frontend theo lockfile, build và phục vụ cả frontend lẫn API.

```powershell
.venv/Scripts/python.exe -m pip install -e ".[app,graphrag]"
.\app\start.ps1
```

Mở `http://127.0.0.1:8000`. Ứng dụng gồm tổng quan mạng, Artist 360, cộng đồng, trình khám phá đồ thị và trợ lý GraphRAG. Xem cách chỉ định snapshot của run riêng và kiểm thử trình duyệt trong [hướng dẫn ứng dụng](app/README.md).

## Kiểm thử

```text
python -m pip install -e ".[dev,analytics,visualization]"
python -m ruff check src tests scripts app
python -m ruff format --check src tests scripts app
python -m unittest discover -s tests -v
```

Suite mặc định chạy offline. Đặt `VMG_LIVE_INTEGRATION=1` chỉ khi chủ động kiểm tra API trên một môi trường được phép. Kiểm tra phụ thuộc dữ liệu lịch sử sẽ báo skip nếu thiếu artifact cục bộ. Xem [báo cáo kiểm thử](reports/research_execution/test_results.json).

Các nhãn NER và quan hệ hiện là nhãn bạc dương. Bảng kết quả nêu độ bao phủ trên nhãn hiện có. QA dùng câu hỏi có tham chiếu từ đồ thị và số liệu mạng. Xem [đánh giá hệ thống](reports/system_evaluation/system_evaluation_report.md) để biết mẫu, thước đo và đối chứng.

## Bàn giao ứng dụng

Xem [hướng dẫn Frontend Handover](docs/FRONTEND_HANDOVER.md) để khởi chạy backend với snapshot G2 chính thức, Final SNA và GraphRAG M6.
