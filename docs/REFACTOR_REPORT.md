# Báo cáo Phase −1

## 1. Tóm tắt

Phase −1 đưa quá trình xây dựng đồ thị về một CLI và một crawler dựa trên bản ghi nguồn. Dự án có schema tập trung, snapshot có checksum, kiểm tra quyền lưu trữ Neo4j và các giao diện cho nghiên cứu tiếp theo. Nội dung triển khai cũ, tài liệu chạy thử và nguồn gốc thay đổi có thể tra từ commit gốc.

## 2. Kỹ năng sử dụng

Đã dùng Markdown và Mermaid cho tài liệu kiến trúc, exploratory data analysis cho thống kê registry đã ẩn giá trị, và scientific critical thinking để đánh giá mức chứng cứ của từng snapshot. Tài liệu ghi rõ phần nào là số liệu lịch sử và phần nào đã đo lại bằng test. [Chi tiết kỹ năng](SKILL_USAGE.md).

## 3. Git và phạm vi

Nhánh gốc là `main`, baseline `fdc9040b57fe1f2ef71d8ca1375de4b88c7660cf`. Migration thực hiện trên `research/vietmusicgraph-final`. Báo cáo chứa nội dung của commit refactor nên SHA của chính commit được xem bằng `git rev-parse HEAD`. Phiên chạy giữ các thư mục đã ignore, sử dụng môi trường ảo cục bộ và thực hiện commit riêng trên nhánh nghiên cứu.

## 4. So sánh repository

Số tệp, số module, dòng Python, lời gọi thực thi, số kết quả kiểm thử và kích thước có phương pháp đo đi kèm. Dòng Python gồm cả mã được giữ, mã mới và test. Chênh lệch số lượng test chịu ảnh hưởng của các workflow đã đưa về lịch sử. [Số đo trước và sau](../reports/refactor/before_after.json).

## 5. Migration

Giữ 18 tệp registry và cấu hình với checksum khớp. Giữ parser iTunes/MediaWiki/Wikidata, xử lý HTTP, discovery BFS, đối chiếu album, trích xuất cuộc thi, đọc dữ liệu Neo4j và đánh giá thủ công. Các phiên bản thử nghiệm, server preview, log sinh tự động và báo cáo cần rà soát đã chuyển về lịch sử Git hoặc được giữ dưới dạng báo cáo và truy vấn có ghi schema. Quyền iTunes và tài sản giấy/binary trong lịch sử cần xem riêng trước khi sử dụng ngoài môi trường nghiên cứu. [Bản đồ migration](MIGRATION_MAP.md).

## 6. G0 tạm chọn

`vmg-rebuild-v1-002` dùng schema Fresh Rebuild V1 với 6 loại thực thể và 13 loại quan hệ. Báo cáo lịch sử ghi 4.688 nút, 5.383 cạnh, 771 cạnh có nguồn hỗ trợ ở mức ứng viên, 4.612 cạnh ứng viên suy ra và 0 cạnh được người rà soát xác nhận. Có khai báo URL, bản ghi nguồn và evidence trên các cạnh. 5.047 cạnh có quyền lưu trữ iTunes đang chờ, 336 cạnh Wikimedia cần ghi công. Checkout hiện thiếu cả preview và nguồn để kiểm chứng lại. Chưa đo được số thành phần liên thông hoặc tỷ lệ trùng danh tính thực tế. [Căn cứ lựa chọn G0](DATA_PROVENANCE.md).

## 7. Cấu trúc tại thời điểm tái cấu trúc

```text
.github/workflows/
app/
configs/
data/{annotations,benchmarks,cache,canonical,manifests,processed,raw,runs,snapshots}/
docs/
experiments/
notebooks/
paper/
prompts/
queries/cypher/{snapshot.cypher,historical/}
reports/{historical,refactor}/
results/
scripts/
src/vietmusicgraph/
  analytics/       core/          enrichment/   evaluation/
  graphrag/        ingestion/     knowledge_graph/
  models/          preprocessing/ visualization/
  cli.py
tests/{fixtures,integration,regression,unit}/
```

CLI điều phối adapter và crawler. Các gói còn lại cung cấp snapshot, kiểm tra evidence/schema, Neo4j, manual review và giao diện cho enrichment, SLM, analytics, GraphRAG và ứng dụng. [Kiến trúc](ARCHITECTURE.md).

## 8. Kiểm thử

Kiểm thử offline gồm phân tích adapter, Unicode, danh tính, ID ổn định, toàn vẹn cạnh, replay/resume, xuất/đọc manifest, đánh giá thủ công và khai báo lệnh. Neo4j ghi và đọc lại qua mock với hai session. Kiểm tra cấu hình Neo4j thật báo thiếu thông tin kết nối. Hai test live API là opt-in. Các test phụ thuộc snapshot/checkpoint/revision riêng tư báo skip. Dữ liệu tổng hợp kiểm tra hợp đồng thực thi qua CLI và quyền ingest, không cung cấp số liệu nghiên cứu. [Kết quả thực thi](../reports/refactor/test_results.json).

## 9. Nghiệm thu

Danh sách A01–A20 ghi trạng thái và tệp minh chứng cho từng mục. [Trạng thái nghiệm thu](../reports/refactor/acceptance.json).

## 10. Điều kiện Phase 0

Tìm lại exports, checkpoint và MediaWiki revisions từ nơi lưu trữ nghiên cứu, hoặc tạo bản chạy mới từ các nguồn đã được phép. Đối chiếu node/edge ID, evidence, trạng thái, quyền, tỷ lệ trùng danh tính và thành phần liên thông trước khi đóng băng G0. Thực hiện đánh giá mẫu có phân tầng. Xác minh Neo4j thật bằng ghi và đọc lại độc lập khi có cấu hình và quyền phù hợp. Giai đoạn kế tiếp vẫn cần đánh giá phạm vi điều khoản iTunes và xử lý dữ liệu lịch sử cần MANUAL_REVIEW.

## 11. Lệnh

```text
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
vietmusicgraph build --run-id g0-replay-01 --config configs/pipeline.yaml --input data/runs/v5-preview-001/state.json
vietmusicgraph baseline
vietmusicgraph baseline --input data/runs/vmg-rebuild-v1-002/preview.json
vietmusicgraph audit
```

Lệnh replay dữ liệu nghiên cứu cần checkpoint cục bộ đã cấp quyền. README có ví dụ chạy ngay bằng fixture tổng hợp và cú pháp Windows PowerShell.

## 12. Commit

Thông điệp commit là `refactor: establish canonical VietMusicGraph research architecture`. Phạm vi commit gồm code, cấu hình cũ đã có, fixtures tổng hợp, tài liệu và metadata audit. Giữ các payload nghiên cứu và thông tin cấu hình máy ở ngoài index. Việc xuất bản nhánh là một thao tác riêng.
