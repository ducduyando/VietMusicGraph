# Báo cáo tổng kết Phase 0 và Phase 1

## A. Tóm tắt

Đã khôi phục và kiểm tra toàn vẹn archive từ commit được cung cấp. Từ export đã khôi phục, xây dựng G0 gồm **5.667 nút và 9.694 cạnh**. Corpus có **125 tài liệu tiếng Việt và 1.570 đoạn văn bản**. Đã chạy master CLI, kiểm tra việc resume và kiểm thử với dữ liệu lịch sử trong vùng khôi phục cô lập.

## B. G0

Strategy A sử dụng `vmg-v1.4-competition-006` để xuất `phase01-001-g0`. Đã so sánh 33 export, với 17 snapshot tương thích schema. Có 4.813 cạnh ứng viên có nguồn hỗ trợ, 4.881 cạnh suy ra và 0 cạnh xác nhận thủ công. Graph có 3 thành phần liên thông yếu, thành phần lớn nhất 5.653 nút và 0 nút cô lập. Kiểm tra cấu trúc không phát hiện lỗi theo các tiêu chí đã chạy.

Mạng artist strict có 280 cặp, working có 455 cặp. 175 cặp bổ sung chỉ xuất hiện khi chấp nhận ứng viên suy ra. Bản dẫn xuất Wikimedia sau lọc quyền có 489 nút và 1.019 cạnh. Các snapshot và corpus có manifest checksum. [Phase 0](../baseline_graph/baseline_graph_report.md)

## C. Corpus

Run ghi nhận 558 URL, 125 tài liệu thu thập và giữ lại, 16 mục không được giữ trong số đã xử lý, và 417 URL ngoài mục tiêu hiện tại. Sáu văn bản được tái sử dụng từ archive. Có 4 URL trùng revision và 0 trường hợp trùng hoặc gần trùng cấp văn bản theo phép đo đã cấu hình. 125 tài liệu là Wikipedia tiếng Việt và giữ URL revision cùng trang lịch sử để ghi công. Có tài liệu theo chủ đề cho 105/117 seed nghệ sĩ, tương ứng 105/342 nghệ sĩ G0. Bộ corpus chứa 358.525 token từ theo regex và 1.570 chunk có offset chính xác. [Phase 1](../text_corpus/text_corpus_report.md)

## D. Chú thích và benchmark

Đã tạo 100 mẫu thực thể, 200 mẫu cạnh, 300 ứng viên NER và 300 ứng viên RE. Hai tác vụ dùng cùng một tập 300 đoạn. Development có 100 tài liệu và 240 mẫu. Test có 25 tài liệu và 60 mẫu. Các trường gold và quyết định reviewer còn trống.

## E. Hình

Đã xuất 7 bộ hình G0 và 10 bộ hình corpus. Mỗi bộ có SVG, PNG 300 DPI và CSV gốc. [Hình G0](../baseline_graph/figure_inventory.json) · [Hình corpus](../text_corpus/figure_inventory.json)

## F. Kiểm thử

Baseline code trước thay đổi có 49 pass và 11 skip. Sau triển khai, suite offline có archive đạt 65 pass, 0 fail, 0 error và 2 skip thuộc API opt-in. Suite offline mặc định đạt 56 pass và 11 skip. Đã xác minh từng nút và cạnh G0 so với nguồn, checksum corpus và offset của toàn bộ chunk cùng mẫu chú thích. [Kết quả kiểm thử](test_results.json)

## G. Nghiệm thu

Bảng JSON liệt kê 30 tiêu chí và minh chứng. Các quy trình thuộc Phase 0 và Phase 1 đã được thực thi trong phạm vi dữ liệu thực tế thu được. [Acceptance](acceptance.json)

## H. Hạn chế

Neo4j chưa có cấu hình kết nối. Metadata iTunes đang chờ quyền, các ứng viên chưa có gold, và chưa sử dụng toàn văn báo chí. Tình trạng này không làm mất dữ liệu phục hồi hoặc các trạng thái bằng chứng gốc. [Blockers](blockers.md)

## I. Phase 2

Có thể đọc `data/canonical/corpus/chunks.jsonl` và split đã đóng băng để chuẩn bị benchmark SLM ≤9B. Chỉ số supervised cần bản gán gold. [Đầu vào Phase 2](research_input_manifest.md) · [Lệnh tái hiện](reproduction_commands.md)

## J. Git

Nhánh làm việc là `research/vietmusicgraph-final`, bắt đầu từ `bd68ec43d569a844df7bcee868b518f2d3b0389d`. `origin/main` được fetch tới `22a53b6f28e9eb066bf04a80aa1d6f91d9187cca` để lấy blob archive. Nhánh main cục bộ ở `fdc9040b57fe1f2ef71d8ca1375de4b88c7660cf`. Dùng `git rev-parse HEAD` và `git show --stat --oneline HEAD` để nhận SHA và danh sách tệp của chính commit triển khai. Thay đổi gồm khôi phục archive, audit G0, evidence, corpus, CLI, tests và báo cáo tổng hợp. Archive, corpus, mẫu dữ liệu và nguồn thô lưu cục bộ ở các đường dẫn Git đã ignore.
