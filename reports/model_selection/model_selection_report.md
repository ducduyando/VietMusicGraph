# Chọn mô hình ngôn ngữ nhỏ

Benchmark chạy qua Ollama 0.40.19 với hai bản Instruct Q4_K_M. Mỗi mô hình có 30 đầu vào phát triển cố định với seed 20261209. Mô hình được chọn trước khi đánh giá held-out. Cả hai đều dưới giới hạn 9 tỷ tham số.

| Mô hình Qwen2.5 | Tham số | Dung lượng weights (byte) | Trả về | Đúng schema | Trùng nhãn thực thể bạc | Trùng quan hệ bạc | Token giải mã/giây | Trung vị giây |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.5B Instruct | 494.032.768 | 397.821.319 | 27/30 | 4/30 | 0/35 | 0/4 | 114,43 | 1,754 |
| 1.5B Instruct | 1.543.714.304 | 986.061.892 | 30/30 | 28/30 | 1/35 | 0/4 | 79,17 | 1,121 |

Bản 1.5B được chọn vì tỷ lệ đúng schema và độ bao phủ nhãn bạc cao hơn trong phép đo này. Ollama báo bộ nhớ mô hình tối đa 1.108.565.032 byte cho bản 1.5B. Số này là dung lượng do runtime báo, chưa bao gồm toàn bộ đỉnh VRAM của hệ thống. Mô hình 0.5B có ba lần gọi thất bại và 23 lần kết thúc do giới hạn sinh. Mô hình 1.5B có hai lần kết thúc do giới hạn sinh. Tốc độ giải mã đo trên lần trả về có số token và thời gian giải mã hợp lệ.

Nhãn bạc chỉ ghi các trường hợp dương đáp ứng bộ quy tắc và tham chiếu G0. Cần kiểm duyệt thủ công đối với precision, recall, F1 và độ chính xác tổng quát. Bảng tổng hợp và digest có trong Git. Log đo, mô hình và cache được giữ cục bộ. [Bảng so sánh](metrics/model_comparison.csv) · [Mô hình được chọn](metrics/selected_model.json) · [Cấu hình](../../configs/model_benchmark.yaml).
