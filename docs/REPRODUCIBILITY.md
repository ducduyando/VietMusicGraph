# Tái lập VietMusicGraph

## Checkout và dữ liệu

Dùng tag tích hợp được ghi trong [manifest bàn giao](../reports/consolidation/release_manifest.json). Python 3.11+ và Node.js tương thích Vite 7. Dữ liệu đầy đủ và checkpoint nằm trong workspace đã cấp quyền. Chỉ số hiện hành nằm trong [tổng hợp cuối](../FINAL_RESEARCH_SUMMARY.md).

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev,app,analytics,leiden,graphrag,neo4j,visualization]" openpyxl playwright
$env:VMG_APP_DATA_ROOT = 'E:/VietMusicGraph'
$env:VMG_APP_MODEL = 'qwen2.5:3b-instruct-q4_K_M'
.\app\start.ps1
```

Trong workspace dữ liệu, thư mục Knowledge Graph và artifact SNA phải trùng snapshot. Corpus chỉ cần cho chức năng truy xuất văn bản và một số benchmark. Manifest lưu ID kỹ thuật và checksum. Archive Atlas đã được hợp nhất trong bộ nhớ để chấm và chạy thực nghiệm. Parent preview của Atlas và quyền lưu toàn bộ bản hợp nhất vẫn chưa đủ.

## Kiểm tra nhanh

```powershell
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m unittest discover -s tests -q
npm.cmd --prefix app/frontend ci
npm.cmd --prefix app/frontend run build
.venv/Scripts/python.exe app/browser_smoke.py --channel chrome --url http://127.0.0.1:8000
```

Bỏ `--channel chrome` nếu đã cài Chromium bằng `python -m playwright install chromium`. Smoke kiểm tra cả desktop và mobile, tìm kiếm, Artist 360, evidence, network và hội thoại. Xác nhận `chat_mode` và `chat_model` trong biên bản để phân biệt suy luận xác định, fallback và lượt Qwen thật.

## Thực nghiệm đã khóa

| Hạng mục | Artifact và mã |
|---|---|
| Trích xuất độc lập | [Protocol và lock](../reports/research_execution/extraction_independent/20261216/README.md). Dùng checkpoint dự đoán hiện có cho đối chiếu. |
| Đồ thị mở rộng | [Tái lập merge, SNA và GraphRAG](../reports/integration/atlas_credit_correction/README.md). Đối chiếu SHA của ứng viên với manifest trước khi dùng kết quả. |
| Chất lượng đồ thị mở rộng | `scripts/evaluate_expanded_quality.py` với `--root --baseline --atlas --lock --experiment --output`. Truyền [manifest SNA/QA](../reports/integration/atlas_credit_correction/experiment_manifest.json) cho `--experiment` và [receipt mẫu khóa](../reports/consolidation/sample_lock_receipt.json) cho `--lock`. Mặc định dùng nguồn đã cache. `--lookup` đối chiếu các ID và revision trong mẫu theo chính sách nguồn, với phản hồi giữ trong bộ nhớ. Dùng thư mục mới cho mỗi lượt. |
| Neo4j mở rộng | `scripts/import_expanded_neo4j_subset.py` với `--baseline --atlas --experiment --policy configs/source_rights.yaml --output`. Dùng cấu hình cục bộ và biến `NEO4J_USERNAME`, `NEO4J_PASSWORD` sẵn có ngoài Git. [Truy vấn kiểm tra](../queries/cypher/knowledge_graph_subset_readback.cypher). |
| Hình và Excel | `scripts/render_consolidation_assets.py figure` và `workbook` đọc trực tiếp CSV công bố. Dùng [danh mục](../REPORT_ASSET_INDEX.md) để xác định phiên bản phù hợp. |

Giữ nguyên kết quả đã khóa khi đầu vào và cấu hình trùng checksum. Truy vấn lại nguồn có thể cho kết quả khác do bản ghi catalog thay đổi hoặc không còn truy cập được. Quyền dữ liệu được kiểm tra độc lập với chất lượng bằng chứng.

Lượt mở lại 31 cạnh dùng `scripts/recheck_expanded_edges.py` với `--data reports/consolidation` để đọc đúng bảng chấm ban đầu. Kết quả mới nằm trong [expanded_followup](../reports/consolidation/expanded_followup/). Chạy ứng dụng mở rộng theo [Frontend Handover](FRONTEND_HANDOVER.md#đồ-thị-mở-rộng-trên-máy-nghiên-cứu). Chức năng import Neo4j mở rộng chỉ lưu assertion có bằng chứng đủ quyền và provenance tối thiểu. Đọc lại theo đúng namespace trong receipt mới.
