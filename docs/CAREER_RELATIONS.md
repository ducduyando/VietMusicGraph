# Quan hệ sự nghiệp và nguồn báo chí

Từ worktree đã cài VietMusicGraph, tạo snapshot v2 từ corpus và G0 đã đóng băng. Các snapshot v1 vẫn đọc được.

~~~powershell
vietmusicgraph career-relations --source-root E:/VietMusicGraph --output results/career-relations-final
vietmusicgraph career-relations --source-root E:/VietMusicGraph --output results/career-relations-final --evaluate
vietmusicgraph career-news --source-root E:/VietMusicGraph --output results/career-news-discovery --rss
~~~

Python đọc dẫn nguồn Wikipedia theo revision và lấy metadata từ RSS VTV. Bộ lọc giữ URL từ nguồn đã cấu hình, có liên hệ với nghệ sĩ và ít nhất một nhóm quan hệ. URL có tham số theo dõi được gộp. Lượt này miễn phí và không dùng API key. Registry chứa metadata. Nội dung báo chí cần quyền xử lý riêng trước khi tạo đoạn văn cho NER/RE.

Sau khi các lượt Ollama cũ hoàn thành, chạy thêm cửa sổ trên corpus Wikipedia bằng lệnh sau. Chạy lại cùng lệnh để tiếp tục từ checkpoint.

~~~powershell
vietmusicgraph career-relations --source-root E:/VietMusicGraph --output results/career-relations-final --infer-budget 48
~~~

Chọn **G2 · Quan hệ sự nghiệp** tại Artist 360°. Biến VMG_APP_CAREER_RUN trỏ đến thư mục chứa snapshots/G2 và analysis khi chạy từ worktree khác.
