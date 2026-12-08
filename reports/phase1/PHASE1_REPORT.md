# Phase 1 — Corpus âm nhạc tiếng Việt

Corpus giữ **125 tài liệu và 1.570 đoạn**, với 358.525 token từ theo regex và 1.783.786 ký tự sau chuẩn hóa. Đã tái sử dụng sáu revision tiếng Việt từ archive. 119 tài liệu còn lại đến từ thu thập Wikimedia và cache cục bộ của giai đoạn này, gồm năm tài liệu đã dùng trong smoke test. Sau khi đạt mục tiêu chính 120 tài liệu, truy vấn bổ sung theo seed thiếu độ phủ đã bổ sung năm tài liệu.

Hàng đợi ghi nhận 558 URL, gồm 125 tài liệu thu thập, bốn URL trùng revision, sáu trang thiếu, bốn trang loại vì mức liên quan và hai kết quả thiếu nghệ sĩ mục tiêu. 417 URL còn trong hàng đợi ngoài mục tiêu thu thập của run. Có 134 lượt HTTP tới Wikimedia ghi trong checkpoint của run chính. Tiêu chí lọc Jaccard trên shingles năm từ với ngưỡng 0,82 không phát hiện cặp gần trùng trong 125 tài liệu thu thập. Hash văn bản cũng không phát hiện trùng sau khi loại URL trùng revision. [Số đo corpus](corpus_statistics.json)

Độ phủ theo chủ đề là **105/117 seed nghệ sĩ** và **105/342 nghệ sĩ G0**. Truy vấn theo khoảng trống tìm thêm đề cập tới hai seed chưa có bài theo chủ đề. Các chỉ số này dựa trên chủ đề trang và đề cập câu chữ. Chúng chưa xác nhận liên kết danh tính hoặc quan hệ. Corpus có các tín hiệu cộng tác, sản xuất, sáng tác, thành viên, thi đấu và phát hành. Schema đầu ra giữ trích dẫn revision và trang lịch sử. [Độ phủ](figures/artist_coverage.csv) · [Tín hiệu quan hệ](figures/keyword_counts.csv)

## Nguồn và quyền

Wikipedia tiếng Việt là nguồn văn bản của run. Bản ghi Wikidata khôi phục được phục vụ đối chiếu định danh và audit nguồn, với số tài liệu văn bản bằng 0. Hai RSS Tuổi Trẻ và VnExpress trả HTTP 200 và cung cấp ba URL âm nhạc được lưu vào registry khám phá cục bộ. Quyền lưu toàn văn báo chí chưa được xác định nên corpus chỉ dùng Wikimedia. VieON được rà soát như nguồn chương trình chính thức. Chính sách robots loại các đường dẫn chương trình âm nhạc và hồ sơ nghệ sĩ, nên không đưa các tài nguyên đó vào đợt crawl. [Kết quả RSS](external_source_discovery.csv) · [RSS Tuổi Trẻ](https://tuoitre.vn/rss.htm) · [RSS VnExpress](https://vnexpress.net/rss) · [VieON robots](https://vieon.vn/robots.txt) · [Điều khoản Wikimedia](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use)

## Đoạn và mẫu benchmark

UTF-8 NFC giữ dấu tiếng Việt. Mỗi chunk mang ID, revision, offset bắt đầu và kết thúc, hash, ngôn ngữ và tiêu đề mục khi nhận diện được. Đã kiểm tra offset cho toàn bộ 1.570 chunk. Cùng tập văn bản có 2.949 đoạn tự nhiên từ 20 token trở lên. Nhóm chunk chính dùng cửa sổ tối đa 1.400 ký tự, cố gắng cắt tại ranh giới câu và chồng lấn tối đa khoảng 170 ký tự. Số câu là ước tính bằng dấu câu và ranh giới đoạn.

Có **300 ứng viên NER và 300 ứng viên RE** từ cùng 300 đoạn được lấy mẫu. Các split development và test có 100 và 25 tài liệu, tương ứng 240 và 60 mẫu cho mỗi tác vụ. Split theo trang sau lọc trùng. Trường gold còn trống. [Hướng dẫn chú thích](../../docs/ANNOTATION_GUIDELINES.md)

## Hình

Thư mục `figures/` có 10 nhóm SVG, PNG 300 DPI và CSV số đo, gồm nguồn, loại nguồn, độ phủ, hai phân bố độ dài, trạng thái thu thập, kiểm tra trùng, từ khóa, phễu xử lý và khoảng trống nghệ sĩ. [Danh mục hình](figure_inventory.json)
