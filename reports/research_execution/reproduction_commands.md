# Tái lập trên Windows PowerShell

Chạy từ thư mục gốc trên nhánh `research/vietmusicgraph-final`. Quy trình cần Python 3.11+, Node tương thích Vite và quyền đọc bộ dữ liệu nghiên cứu cục bộ. Lấy archive đã xác minh từ `origin/main` bằng quy trình trong [báo cáo chuẩn bị dữ liệu](../dataset_preparation/reproduction_commands.md). Nhánh nghiên cứu giữ lịch sử riêng. G0 và corpus chuẩn cần nằm ở `data/snapshots/G0` và `data/canonical/corpus`. Các lệnh bên dưới dùng môi trường ảo đã kích hoạt.

```powershell
py -3.12 -m venv .venv
. .venv/Scripts/Activate.ps1
python -m pip install -e ".[dev,analytics,leiden,graphrag,app,visualization]"
git fetch origin main
vietmusicgraph prepare run --config configs/dataset_preparation.yaml --run-id phase01-001 --resume
vietmusicgraph inspect data/snapshots/G0
```

`--resume` ở lệnh chuẩn bị chỉ áp dụng khi đã có checkpoint `phase01-001`. Bỏ cờ này khi chạy lần đầu, theo hướng dẫn khôi phục và quyền nguồn của run.

## Mô hình và chỉ mục

Chạy Ollama trên loopback. Tải hai model tag khai báo trong `configs/model_benchmark.yaml` và đối chiếu digest với báo cáo chọn mô hình. Tag có thể thay đổi theo thời gian, nên dùng manifest kết quả để xác định revision đã đo.

```powershell
ollama pull qwen2.5:0.5b-instruct-q4_K_M
ollama pull qwen2.5:1.5b-instruct-q4_K_M
$e5Dir = 'data/cache/embeddings/multilingual-e5-small'
New-Item -ItemType Directory -Force $e5Dir | Out-Null
$e5Revision = 'https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3'
Invoke-WebRequest -Uri "$e5Revision/tokenizer.json" -OutFile "$e5Dir/tokenizer.json"
Invoke-WebRequest -Uri "$e5Revision/onnx/model_qint8_avx512_vnni.onnx" -OutFile "$e5Dir/model_qint8_avx512_vnni.onnx"
Get-FileHash "$e5Dir/tokenizer.json", "$e5Dir/model_qint8_avx512_vnni.onnx" -Algorithm SHA256
```

SHA-256 của tokenizer là `0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39`. SHA-256 của ONNX là `dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88`. Nếu thiếu Ollama hoặc chỉ mục dense, kiểm tra trạng thái từng phương pháp trong bảng benchmark.

## Thí nghiệm

```powershell
vietmusicgraph research run --config configs/experiments.yaml --run-id research-local-001 --dry-run
vietmusicgraph research run --config configs/experiments.yaml --run-id research-local-001
vietmusicgraph research run --config configs/experiments.yaml --run-id research-local-001 --resume
python scripts/compare_qa_runs.py --results results/research-local-001
```

Run mới ghi kết quả vào `results/research-local-001` và các snapshot dẫn xuất vào `data/runs/research-local-001/snapshots`. Run đo gốc `complete-research-001` dùng các đường dẫn lịch sử `results/` và `data/snapshots/G1`, `data/snapshots/G2`. Có thể kiểm lại checkpoint tương ứng bằng `vietmusicgraph research run --run-id complete-research-001 --resume`. Các tác vụ riêng nhận nhiều cờ `--task`. Tùy chọn dừng và tiếp tục dùng cùng seed và cấu hình.

## Kiểm thử, ứng dụng và tài liệu

```powershell
ruff check src tests scripts app
ruff format --check src tests scripts app
$env:VMG_RECOVERED_ROOT = (Resolve-Path 'data/recovery/durable-2026-12-09/extracted').Path
python -m unittest discover -s tests -v
npm --prefix app/frontend ci
npm --prefix app/frontend run build
python -m pip install playwright
python -m playwright install chromium
.\app\start.ps1 -SkipBuild
```

Trong terminal khác, chạy `python app/browser_smoke.py`. Để thử kết quả của run riêng, đặt `VMG_APP_G2_SNAPSHOT` và `VMG_APP_G0_ANALYTICS`, `VMG_APP_G2_ANALYTICS` theo đường dẫn của run. Hình tổng hợp và các ví dụ demo gốc dùng `python scripts/export_research_figures.py` và `python scripts/select_demo_examples.py`. Với run riêng, các script nhận `--results results/research-local-001`.

```powershell
New-Item -ItemType Directory -Force results/manuscript | Out-Null
Push-Location paper
tectonic --outdir ../results/manuscript main.tex
Pop-Location
Push-Location presentation
tectonic --outdir ../results/manuscript research_talk.tex
Pop-Location
```

Bản build dùng Tectonic 0.17.0. Mẫu local đã tạo `results/manuscript/main.pdf` và `results/manuscript/research_talk.pdf`.
