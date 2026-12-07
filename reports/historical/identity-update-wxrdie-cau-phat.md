# Cập nhật identity theo xác nhận người dùng

- Seed hoạt động Gió đã thay bằng Cậu Phát, priority 2, internal UUID/local_id mới.
  Không biến UUID của Gió thành Cậu Phát; không đổi artifacts của các run cũ.
- Trong snapshot itunes-local-001, profile đầu tiên của truy vấn Wxrdie có
  artistId 1452734309. Người dùng xác nhận đây là profile cần lấy và profile
  cùng tên thứ hai là người khác. Vì vậy chỉ 1452734309 được binding verified;
  1552856790 được binding rejected. Review là xác nhận identity của người dùng,
  không phải kiểm chứng producer/composer hay precision của cạnh.
- Matching pin source ID thay vì chọn lại search rank 1 mỗi lần. Các seed khác
  được xếp hạng theo exact name/alias + metadata artistId và vẫn chờ review.
- Cho phép nhiều profile cùng canonical Artist khi từng ID có bằng chứng duyệt;
  profile đã reject không được crawl/ghép cho seed đó. Tracklists trùng album giữa
  profile được xử lý một lần. Quyền lưu catalog lâu dài vẫn được giữ nguyên gate.
- Config đã đổi nên chạy run mới, ví dụ:
  `.venv/bin/python -m src.main --pilot --run-id itunes-local-002`.
  Cache còn hạn vẫn dùng lại ở run mới. Không resume itunes-local-001 với seed khác.
