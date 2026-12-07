# VietMusicGraph v6 — đánh giá chất lượng snapshot `v6-preview-001`

**Ngày đánh giá:** 06/11/2026. **Phạm vi:** `data/runs/v6-preview-001/preview.json`, `metrics.json`, `import_receipt.json`, review queue và cache MediaWiki của đúng lần chạy này. Đây là preview riêng tư, không phải KG đã được kiểm chứng để công bố.

## 1. Kết quả thực thi

Run kết thúc với `competition_enrichment_completed`, `source_failures=[]`. Import Neo4j trả `private_preview_imported`, run ID `v6-preview-001-private-role-competition-8cbdb748b61a` và đếm lại trong database khớp **1.248 node / 1.004 cạnh**. Có 165 Artist, 877 Song, 201 Album, 5 Competition; chưa có Collective hoặc Event. Số cạnh theo loại: 585 CONTAINS, 200 FEATURED_ON, 187 RELEASED, 22 CONTESTANT_IN, 8 COACH_IN, 2 JUDGE_IN. **6/12** loại quan hệ có dữ liệu.

So với v5 (1.980 node / 2.409 cạnh), v6 giảm 732 node và 1.405 cạnh. Nguyên nhân chính là hạ **1.437 PERFORMED** từ iTunes catalog thành association chưa xác định vai trò và bỏ 763 Song chỉ nối bằng các cạnh đó. Không tự chuyển chúng thành PRODUCED. `PERFORMED`, `PRODUCED`, `SONGWRITER_OF` có bằng chứng role-specific đều **0**; producer-driven BFS cũng chưa có đường đi được xác minh.

## 2. Kiểm tra tính toàn vẹn và bằng chứng

| Kiểm tra | Kết quả | Đánh giá |
|---|---:|---|
| Node ID trùng | 0 | Đạt |
| Cặp endpoint thiếu | 0 | Đạt |
| Bộ ba `(source, relation, target)` trùng | 0 | Đạt |
| Cạnh thiếu `source_url`, `source_record` hoặc `evidence` | 0 | Đạt về hình thức provenance |
| Node cô lập | 176/1.248 = 14,1% | Cần xử lý: 166 Song, 10 Album; số lượng bằng v5 |
| Cạnh được đánh dấu `human_verified` hoặc `role_verified` | 0 | Chưa đạt cổng xác minh |

**Có URL và evidence không đồng nghĩa với chính xác.** 972/1.004 cạnh (96,8%) đến từ iTunes và đều còn `storage_rights=pending`; gồm 772 catalog candidates và 200 FEATURED_ON candidates, trong đó 186 dựa vào tên bài có `feat.`. Không coi các cạnh này là featured credit đã xác minh. 32 cạnh còn lại lấy từ bảng Wikipedia, có revision URL và `storage_rights=permitted`, nhưng vẫn là `structured_source_candidate` chờ review.

## 3. Competition coverage và lỗi parser vừa phát hiện

Graph có 4 mùa Rap Việt và 1 mùa Anh Trai Say Hi. Trong 32 cạnh Competition: 22 CONTESTANT_IN đều thuộc Anh Trai Say Hi mùa 1; Rap Việt có 8 COACH_IN và 2 JUDGE_IN, **không có CONTESTANT_IN**. Cache trang nguồn được đối chiếu lại: parser cũ nhận 16 dấu coach, 9 dấu judge và 30 dòng thí sinh Anh Trai Say Hi; graph giữ lần lượt 8, 2 và 22 cạnh sau bước identity resolution. Phần còn lại không được tự ghép khi external ID hoặc tên chưa đủ chắc chắn.

Phát hiện một lỗi độ phủ rõ ràng: bảng chung kết Rap Việt dùng `<th>` cho ô thứ hạng, trong khi parser v6 đã chạy chỉ đọc `<td>` ở vị trí này. Vì thế 0 thí sinh Rap Việt được trích xuất. **Code đã sửa và 129 tests đạt (2 skipped)**. Chạy parser mới trên cache của chính trang Rap Việt trả 16 CONTESTANT_IN và 12 COACHED_BY *candidates*, ngoài 16 coach và 9 judge candidates. Đây là kết quả kiểm thử parser, **chưa phải cạnh đã vào snapshot hoặc Neo4j**; identity và evidence vẫn phải qua pipeline. Cần chạy lại với run ID mới để đánh giá số cạnh thật.

## 4. Identity, precision và quyền sử dụng

`review_queue.csv` có **37 dòng**: 5 name collisions cần external ID, 22 iTunes candidates cần đối chiếu external ID và 10 tên chương trình chưa gắn được Wikipedia identity. Có 26 Artist mới từ Competition, 1 external-ID merge và 4 Artist được đưa vào queue BFS; chưa crawl discography của 4 Artist này. Việc giữ trường hợp mơ hồ ở review queue tránh merge sai, nhưng làm giảm coverage.

V6 **chưa có mẫu 40 cạnh được người đánh giá**, nên không thể công bố relation-extraction precision hoặc kết luận đã vượt 90%. Cần review phân tầng riêng cho Wikipedia Competition và iTunes candidate; nhãn `uncertain` không tính là đúng. Bản import là **private preview**; quyền lưu trữ KG lâu dài đối với iTunes metadata vẫn `pending` theo policy, không được xem là dữ liệu công bố.

## 5. Kết luận và việc tiếp theo

**CONDITIONAL GO cho pilot nội bộ; chưa GO cho full crawl hoặc KG chính thức.** Phần import và provenance có tính toàn vẹn tốt, nhưng coverage mới 4/6 node types và 6/12 relationship types; role-specific credits bằng 0, các cạnh đều chưa qua manual review và dữ liệu iTunes còn vướng quyền lưu trữ.

Ưu tiên tiếp theo:

1. Chạy lại v6 bằng **run ID mới** (ví dụ `v6-preview-002`) sau sửa parser; so sánh Rap Việt CONTESTANT_IN/COACHED_BY và kiểm tra không có quan hệ sai do ô gộp trong bảng.
2. Review thủ công 40 cạnh phân tầng, ưu tiên 32 cạnh Competition hiện có, bổ sung mẫu từ run mới; lưu quyết định và nguồn đối chiếu. Không suy ra precision từ URL.
3. Xử lý 37 review rows bằng source IDs/official URLs; không gộp theo tên đơn thuần.
4. Tìm role-specific credits được phép dùng cho PERFORMED, PRODUCED, SONGWRITER_OF; giữ catalog association và title featuring ở candidate cho tới khi có chứng cứ.
5. Đánh giá 176 orphan nodes và quyền lưu trữ iTunes trước khi đưa dữ liệu ra khỏi preview riêng tư.
