# Kiểm tra kết quả itunes-local-001

Kết luận: **khám phá dữ liệu live đã thành công trên Terminal người dùng**. Chưa có
KG đã xác minh để import hoặc mở rộng. Không diễn giải STOP trong metrics thành
thất bại kết nối của run này.

## Bằng chứng thực tế

- `environment.json`: cả itunes.apple.com, vi.wikipedia.org, www.wikidata.org và
  query.wikidata.org đều DNS passed, HTTPS có phản hồi và HTTP 200.
- iTunes: 48 request, 0 retry, 0 HTTP 429; hoàn thành artist/song/album search cho
  16/16 seed. 48 checkpoint tasks đều completed.
- Tổng số dòng kết quả cộng qua các truy vấn: 377 artist candidates, 799 song
  candidates, 778 album candidates. **Không phải số entity duy nhất hoặc catalog
  đã xác minh đúng nghệ sĩ.** 15/16 truy vấn song và 14/16 album chạm limit=50.
- Wikipedia: 16 truy vấn tên trang, 14 trả trang tồn tại, 2 missing tại tên truy vấn
  Wxrdie và MCK (rapper). Điều này không chứng minh nghệ sĩ không có trang khác.
- 17 artifact hashes khớp; không sửa nội dung hay kết quả run gốc khi kiểm tra.

| Seed ưu tiên | Artist candidates | Cảnh báo định danh |
|---|---:|---|
| Wxrdie | 3 | Cache còn hạn có hai artistId khác nhau cùng tên Wxrdie; chưa chọn profile |
| Gió | 50 | Trùng tên; Wikipedia trả title Gió/Q8094, chưa đủ bằng chứng là nghệ sĩ |
| MCK | 50 | Nhiều profile khác nhau cùng tên MCK; tên không đủ làm identity |
| tlinh | 1 | Một ứng viên giúp thu hẹp tìm kiếm, không tự coi là match verified |

Wikipedia cho MIN đang trả trang **Min (ca sĩ Hàn Quốc)**, không phù hợp với seed
ca sĩ Việt Nam. Không có mapping này được chấp nhận vào KG. Cần tìm trang đúng hoặc
giữ custom identity với nguồn chính thức, không bắt buộc Wikipedia ID.

## Lỗi code phát hiện và đã sửa

`search_artist` truyền aliases có chuỗi rỗng từ CSV, tạo request Wikidata thiếu
search term (`wikidata_missingparam`) ở Wxrdie rồi đình chỉ nhánh Wikidata cho
15 seed sau. Đây là lỗi xử lý input của client, không phải lỗi mạng/quyền truy cập.

Đã lọc alias rỗng/whitespace, deduplicate query đã strip, chặn direct search rỗng,
loại Wikipedia missing page khỏi candidate list. Trạng thái các seed sau một API
error nay được ghi suspended_after_api_error thay vì nhãn chung có thể bị đọc nhầm
là lỗi network. Có 29 kiểm thử targeted đạt, gồm 3 regression cases mới.
Chưa tuyên bố bản sửa đã thành công live trong sandbox; cần chạy từ Terminal có mạng.

## Vì sao nodes/edges vẫn bằng 0?

Chưa có identity mapping được kiểm chứng. Search theo tên còn rộng và bị giới hạn
kết quả; không lấy mọi bài hát trả về gán cho seed. Khi chưa chọn artistId đúng,
pipeline không chạy lookup tracklist có xác nhận identity và không tạo quan hệ.
Quyền đưa iTunes catalog vào KG lâu dài vẫn pending; các discovery facts không tự
được nâng thành nguồn open-data. Source-licensed Wikipedia/Wikidata facts có thể
được bổ sung sau khi xác minh identity/mùa thi/sự kiện và evidence.

Vì vậy graph có 0 nodes/0 edges, 16 unresolved identities, 0 human matching review,
0/40 edge sample, precision chưa đo; chưa import Neo4j. Đây không phải độ chính xác
0% hoặc bằng chứng nguồn không có dữ liệu.

## Bước tiếp theo

Chạy bản sửa bằng Terminal người dùng:

```bash
.venv/bin/python -m src.main --pilot --run-id itunes-local-001 --resume
```

Run chưa có nhãn người kiểm chứng nên có thể resume. Cache iTunes còn hạn sẽ được
dùng lại; nếu hết hạn sẽ gọi lại đúng rate limit. Sau đó đối chiếu official identity
và đĩa nhạc cho từng candidate, hoàn thiện reviewed mappings, bổ sung facts có quyền
dùng, rồi lấy 40 cạnh thật cho manual review. Không chạy full crawl lúc này.
