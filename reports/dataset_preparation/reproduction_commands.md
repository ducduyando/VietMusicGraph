# Tái hiện Phase 0 và Phase 1

Chạy trên nhánh `research/vietmusicgraph-final` từ thư mục gốc của dự án.

```powershell
git fetch origin main
python -m pip install -e ".[dev,visualization]"
vietmusicgraph prepare run --config configs/dataset_preparation.yaml --run-id phase01-001 --dry-run
vietmusicgraph prepare run --config configs/dataset_preparation.yaml --run-id phase01-001
vietmusicgraph prepare run --config configs/dataset_preparation.yaml --run-id phase01-001 --resume
vietmusicgraph inspect data/snapshots/G0
vietmusicgraph corpus evaluate --config configs/dataset_preparation.yaml --run-id phase01-001 --resume
```

Khi đã có run `phase01-001`, dùng `--resume`. Các bước kiểm tra độc lập cũng truy cập qua `baseline-data recover`, `baseline-data audit`, `baseline-data build`, `corpus discover`, `corpus collect`, `corpus preprocess` và `corpus evaluate` với cùng `--config` và `--run-id`. Dùng `--source recovered` cho collection không gửi request mới. Một lần tái thu thập live ở thời điểm khác có thể chọn revision mới. Giữ cache, manifest và checkout xuất dữ liệu cục bộ để replay đúng corpus đã đóng băng.

```powershell
python -m ruff check src tests
python -m ruff format --check src tests
$env:VMG_RECOVERED_ROOT = (Resolve-Path 'data/recovery/durable-2026-12-09/extracted').Path
python -m unittest discover -s tests -v
```
