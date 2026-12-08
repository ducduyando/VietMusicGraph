# VietMusicGraph — Nền tảng dữ liệu âm nhạc Việt Nam

VietMusicGraph là dự án nghiên cứu đại học về đồ thị tri thức âm nhạc Việt Nam. Dự án kết hợp dữ liệu có cấu trúc, văn bản tiếng Việt, phân tích mạng cộng tác nghệ sĩ và trả lời câu hỏi có trích nguồn.

## Phase 0 và Phase 1

Đã khôi phục G0 từ archive nghiên cứu trên `origin/main` và tạo corpus tiếng Việt. Các dataset nằm ở `data/snapshots/G0/`, `data/canonical/corpus/` và `data/annotations/` trong môi trường cục bộ. Xem [Báo cáo Phase 0 và Phase 1](reports/phase01/PHASE01_FINAL_REPORT.md).

```text
git fetch origin main
python -m pip install -e ".[dev,visualization]"
vietmusicgraph phase01 run --config configs/phase01.yaml --run-id phase01-001
vietmusicgraph phase01 run --config configs/phase01.yaml --run-id phase01-001 --resume
vietmusicgraph inspect data/snapshots/G0
```

Kho dữ liệu thô và các dataset xuất có phạm vi quyền nguồn riêng. Git giữ mã và báo cáo tổng hợp. Có thể chạy thử độc lập bằng fixture theo hướng dẫn bên dưới.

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
| `docs/`, `reports/` | Kiến trúc, audit, migration, kết quả kiểm thử và báo cáo lịch sử |

G0 là đồ thị cơ sở, G1 là đồ thị bổ sung từ văn bản, G2 là đồ thị đã xác thực, và G3 là projection cộng tác nghệ sĩ. Phase −1 tạm chọn `vmg-rebuild-v1-002` theo báo cáo lịch sử. Phase 0 đã đo lại và chọn `vmg-v1.4-competition-006` từ archive khôi phục. Các cạnh suy ra, cạnh có nguồn và credit được người rà soát mang trạng thái riêng. Xem [Kiến trúc](docs/ARCHITECTURE.md), [Nguồn gốc dữ liệu](docs/DATA_PROVENANCE.md) và [Schema](docs/GRAPH_SCHEMA.md).

## Kiểm thử và những giai đoạn tiếp theo

```text
python -m pip install -e ".[dev]"
python -m ruff check src tests
python -m ruff format --check src tests
python -m unittest discover -s tests -v
```

Suite mặc định chạy offline. Đặt `VMG_LIVE_INTEGRATION=1` chỉ khi chủ động kiểm tra API trên một môi trường được phép. Kiểm tra phụ thuộc dữ liệu lịch sử sẽ báo skip nếu thiếu artifact cục bộ. Xem [Kết quả Phase −1](docs/REFACTOR_REPORT.md).

Đề tài yêu cầu NER và trích xuất quan hệ có precision/recall/F1, liên kết thực thể có độ chính xác đo được, mô hình ngôn ngữ tối đa 9 tỷ tham số, phân tích small-world và cộng đồng, GraphRAG nhiều bước có trích dẫn và từ chối trả lời khi thiếu chứng cứ. So sánh vanilla SLM, Vector RAG và GraphRAG trên cùng benchmark, kèm ablation và báo cáo khoa học. Ứng dụng dự kiến có Network Overview, Artist 360, Graph Explorer và Music Graph AI Assistant. Kiến trúc Phase −1 cung cấp giao diện cho các phần này. Xem [Lộ trình](docs/ROADMAP.md).
