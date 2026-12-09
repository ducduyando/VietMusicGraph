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

## Mở rộng dữ liệu

~~~powershell
python scripts/expand_career_sources.py --source-root E:/VietMusicGraph --output results/career-source-expansion --request-budget 350
python scripts/expand_career_sources.py --source-root E:/VietMusicGraph --output results/career-source-expansion --structured-only
vietmusicgraph career-relations --source-root E:/VietMusicGraph --output results/career-relations-expanded-history --supplement results/career-source-expansion --facts configs/career_fact_notes.yaml
vietmusicgraph career-relations --source-root E:/VietMusicGraph --output results/career-relations-expanded-history --evaluate
python scripts/compare_career_sources.py E:/VietMusicGraph/data/snapshots/G0 results/career-relations-expanded-history/snapshots/G2 results/career-relations-expanded-history/source_comparison.csv
~~~

Chạy lại lệnh thu thập để tiếp tục từ checkpoint. Lượt CC0 dùng liên kết Wikipedia–Wikidata đã gắn chính xác để đọc P136 và P434. MusicBrainz chỉ bổ sung danh tính lõi từ ID đối chiếu. Các ghi chú báo chí trong cấu hình là tóm tắt sự kiện có dẫn nguồn. Toàn văn báo chí nằm ngoài quy trình này. Lệnh PowerShell sau xử lý 4 batch SLM theo thứ tự ưu tiên sáng tác riêng, quản lý, biểu diễn. Dùng tham số WaitForProcess với PID của các worker đang chạy nếu cần chờ.

~~~powershell
.\scripts\resume_expanded_topic.ps1 -SourceRoot E:/VietMusicGraph
~~~
