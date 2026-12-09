# GraphRAG và suy luận nhiều bước

Hệ thống nhận dạng ý định và thực thể, lập kế hoạch giới hạn số bước, lọc kiểu cạnh và chính sách bằng chứng, rồi truy xuất đường đi, văn bản và số liệu mạng. Truy vấn cộng tác, nhà sản xuất chung, cuộc thi, đường nối và tổng hợp có mẫu kiểm tra được. Chỉ mục dense dùng multilingual-e5-small ONNX lượng tử hóa trên CPU, 1.570 vector × 384 chiều. Lớp text hỗ trợ lexical, dense và kết hợp theo thứ hạng. Câu trả lời định tuyến tới bằng chứng của cạnh hoặc bảng phân tích khớp snapshot. Nếu thiếu thực thể, thiếu số bước hoặc thiếu hỗ trợ, hệ thống trả trạng thái từ chối có lý do.

G0 có 55 câu phát triển và 85 câu test, đáp án dẫn xuất từ đồ thị hoặc số liệu thống kê, cùng 20 câu thiếu bằng chứng được thiết kế cho benchmark. M7 đạt F1 0,894 trên 85 câu test, xử lý đúng trạng thái từ chối ở 80/85 câu và đạt F1 1,000 trong từng nhóm cần 2, 3 và 4 bước, lần lượt 14, 2 và 13 câu. Những nhóm này kiểm tra truy vấn theo dữ liệu hiện có. Chưa có phép đo câu hỏi tự nhiên được chú giải độc lập.

Bằng chứng ở `results/graphrag/{experiment_manifest,metrics_by_hop,overall_metrics}` với phần mở rộng tương ứng JSON và CSV. Cách đọc đối chứng cùng mẫu và thay đổi khi loại bỏ ràng buộc ở [báo cáo đánh giá](../system_evaluation/system_evaluation_report.md).
