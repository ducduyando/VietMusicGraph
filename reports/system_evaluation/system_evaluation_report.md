# Đánh giá hệ thống

| Biến thể | Phạm vi test đã chấm | Macro F1 |
| --- | ---: | ---: |
| M0, SLM trực tiếp | 6 | 0,000 |
| M1, lexical và SLM | 6 | 0,167 |
| M2, dense và SLM | 6 | 0,167 |
| M3, đồ thị một bước | 85 | 0,424 |
| M4, đồ thị nhiều bước | 85 | 0,765 |
| M5, kết hợp văn bản và đồ thị | 85 | 0,765 |
| M6, thêm số liệu mạng | 85 | 0,894 |
| M7, hệ thống đầy đủ | 85 | 0,894 |

M0–M2 dùng cùng sáu câu hỏi test phân tầng với Qwen2.5-1.5B. M1–M2 có số liệu truy xuất bổ sung trên toàn bộ 140 câu, còn điểm sinh câu trả lời chỉ dùng sáu câu. Trên chính sáu câu này, M3 đạt F1 0,500 và M4–M7 đạt 0,833. Điểm trên sáu câu chỉ là phép đo thăm dò. Các bảng gốc là `results/graphrag/overall_metrics.csv`, `results/graphrag_model/overall_metrics.csv` và `results/graphrag_model/method_status.csv`. [Đối chứng cùng sáu câu](matched_generation_qa.csv).

Bootstrap ghép cặp 1.000 lần trên 85 câu cho chênh lệch F1 M4−M3 bằng 0,341 [0,235; 0,435] và M6−M5 bằng 0,129 [0,059; 0,212]. Bỏ ràng buộc schema làm F1 M6 từ 0,894 xuống 0,831, chênh lệch ghép cặp 0,063 [0,031; 0,100]. Bỏ entity linking hoặc bước kiểm tra bằng chứng sau suy luận cho cùng điểm trên benchmark này. Thiết kế dùng nhiều tên chuẩn và cạnh đã lọc, nên bằng chứng chưa đủ để kết luận rằng hai bước này thừa.

Thử độ nhạy G2 giữ lại 112 câu kiểm tra được trên G2, gồm 70 test, sau khi bỏ câu phụ thuộc thống kê G0 và các câu có tham chiếu mất hiệu lực. Ghép đúng ID trên 70 câu test, F1 M7 giữ ở 0,929 và chênh lệch ghép cặp bằng 0. Thiết kế dùng câu hỏi từ G0 nên chưa đo các câu dành riêng cho 81 cạnh mới. Xem [đối chứng G0–G2](matched_snapshot_qa.csv) và [bootstrap theo câu](paired_bootstrap.csv). Bảng thô ở `results/graphrag_g2/overall_metrics.csv` và `results/ablation/`.

Tách latency theo biến thể trong `results/graphrag/latency_metrics.csv`. Thứ tự chạy và warm cache ảnh hưởng latency, nên các số đó dùng để tái kiểm tra trên cùng cấu hình phần cứng. Bảng lỗi và bằng chứng theo từng câu được lưu cục bộ.

Các bảng tổng hợp trong Git bao gồm chất lượng câu trả lời, truy xuất, đường suy luận, bằng chứng, latency, phạm vi từng phương pháp và ablation. [G0](metrics/g0/) · [G0 có mô hình sinh](metrics/g0_generation/) · [G2](metrics/g2/).
