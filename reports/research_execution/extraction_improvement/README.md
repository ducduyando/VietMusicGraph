# Tiếp tục cải thiện trích xuất trên tài liệu độc lập

## Thiết kế và phương án được chọn

100 đoạn development dùng nguồn hiện có. Validation gồm 59 đoạn từ 28 tài liệu; test gồm 64 đoạn từ 27 tài liệu khác. Các nhóm tài liệu tách rời. Chọn vòng 6 trong sáu vòng bằng tổng Micro-F1 NER, EL và RE theo cụm trên validation. Khóa chọn phương án và SHA-256 bộ test trước khi chạy test. Cache trích xuất đã có được tái sử dụng cho baseline. Benchmark chọn đoạn có chủ đích và không đại diện cho toàn bộ corpus.

Phương án dùng SLM và từ điển cho Artist, quy tắc ngữ cảnh theo loại cho tên bài hát, album, tổ chức và nhóm. Liên kết thực thể dùng dạng tên chuẩn hóa và thông tin ngữ cảnh theo loại. RE dùng luật trên đầu mút tương thích, chỉ báo vị từ tiếng Việt, cấu trúc danh sách và quy chiếu gần trong câu/đoạn. Phép chấm theo cụm cho phép đầu mút trùng span theo cụm tham chiếu; phép chấm exact-span yêu cầu đúng loại và biên ở cả hai đầu mút. Điểm cụm không xác nhận hai canonical ID.

Một pilot riêng trước vòng này thử phân loại cặp đa nhãn, hard negatives, sàng hai giai đoạn và kiểm tra hai trích đoạn. Trên tập validation pilot 8 đoạn, Qwen2.5-3B và Qwen3.5-4B đều có RE F1 bằng 0, nên bản 4B không vào test. Không fine-tune PhoBERT hay XLM-R vì dữ liệu phát triển lệch loại và tập đánh giá mới thiếu ca dương sáng tác độc quyền. Pilot, validation sáu vòng và test chính có protocol khác nhau. [Pilot mô hình](earlier_model_pilot.csv)

## Kết quả test theo Micro-F1

| Tác vụ | Baseline production hybrid | Phương án đã khóa | Precision | Recall |
|---|---:|---:|---:|---:|
| NER exact span và type | 31,73% | **63,36%** | 71,85% | 56,66% |
| Entity Linking exact span, type và ID | 53,68% | **80,50%** | 87,03% | 74,88% |
| RE end-to-end exact span | 0,00% | **68,18%** | 83,33% | 57,69% |
| RE end-to-end theo cụm thực thể | 7,41% | **77,27%** | 94,44% | 65,38% |

Baseline production SLM độc lập đạt RE theo cụm và exact span 8,51%. Với span tham chiếu, RE đạt 80,00% theo cả hai cách chấm. Theo cụm, cùng biểu diễn đạt 85,71% trên 15 quan hệ, quản lý đạt 60,00% trên 7 quan hệ và thầy–trò đạt 66,67% trên 4 quan hệ. Sáng tác độc quyền không có ca dương trên test. F1 cao nhất của NER/EL trên validation lần lượt là 80,15% và 89,86% cho phương án đã khóa; chỉ số validation không thay thế test.

Mục tiêu RE trên 70% đạt ở cách chấm theo cụm và chưa đạt ở exact span. NER và EL chưa đạt mục tiêu trên test. Giữ trạng thái PARTIAL, giữ phương án này làm ứng viên nghiên cứu và giữ nguyên hệ thống chính thức.

## Nguồn nhãn và xác nhận

Nhóm dự án dùng hỗ trợ AI để tạo nhãn tham chiếu từ văn bản nguồn, sau đó khóa tệp nhãn trước khi chấm. Người dùng thông báo tác giả đã xác nhận kết quả đã trao đổi. Chưa có biên bản xác nhận từng nhãn cho bộ test 64 đoạn, nên các nhãn đó vẫn có trạng thái chờ đối chiếu cấp mẫu. Workbook cục bộ chứa đoạn văn, link, nhãn, dự đoán và các ô reviewer, ngày, quyết định và bằng chứng. GitHub lưu các kết quả tổng hợp và checksum.

[CSV theo loại](metrics.csv) · [Excel tổng hợp](extraction_metrics.xlsx) · [Figure](independent_test.pdf) · [Protocol](protocol.json) · [Trajectory validation](validation_iterations.csv)
