# Phân tích mạng cộng tác nghệ sĩ

Snapshot **`phase01-001-g0`**. Các bảng, hình SVG và PNG 300 DPI cùng CSV tái tạo
nằm tại `results/network_analysis/g0`. Manifest nghiệm thu mã băm ở `analysis_manifest.json` trong thư mục này.

## Phép chiếu và độ nhạy theo chính sách

Giữ toàn bộ nút Artist, kể cả nghệ sĩ cô lập. Mỗi cặp nghệ sĩ được nối qua các bài hát chung
có bằng chứng cho hai khoản credit. Mỗi bài hát khác nhau đóng góp một đơn vị trọng số.
Các vai trò đủ điều kiện gồm PERFORMED, FEATURED_ON, PRODUCED và SONGWRITER_OF.
Strict dùng credit đã xác minh hoặc ứng viên được nguồn hỗ trợ. Working thêm ứng viên suy ra.
Cùng album, thể loại, nhóm hoặc cuộc thi chỉ cung cấp ngữ cảnh.

| Số đo | Strict | Working |
| --- | ---: | ---: |
| Nghệ sĩ | 342 | 342 |
| Cặp cộng tác | 280 | 455 |
| Bài hát chung phân biệt | 37 | 226 |
| Nghệ sĩ cô lập | 280 | 155 |
| Thành phần liên thông | 285 | 161 |
| Nghệ sĩ trong thành phần lớn nhất | 31 | 154 |
| Tỷ lệ nghệ sĩ trong thành phần lớn nhất | 0.0906 | 0.4503 |
| Mật độ | 0.0048 | 0.0078 |
| Bậc trung bình | 1.6374 | 2.6608 |
| Hệ số gom cụm cục bộ trung bình toàn mạng | 0.1609 | 0.2741 |
| Độ bắc cầu toàn mạng | 0.7648 | 0.6118 |
| Độ bắc cầu của thành phần lớn nhất | 0.6936 | 0.5286 |
| Độ dài đường đi trung bình của thành phần lớn nhất | 1.8430 | 4.7291 |
| Đường kính của thành phần lớn nhất | 4 | 9 |
| Hiệu suất toàn mạng | 0.0070 | 0.0542 |
| Modularity Louvain | 0.5813 | 0.7505 |
| Cộng đồng gồm cả nhóm đơn | 286 | 169 |
| Cộng đồng có ít nhất hai nghệ sĩ | 6 | 14 |
| Bậc core tối đa | 12 | 12 |

## Đối chứng mạng nhỏ

Độ dài là số cạnh trên đường ngắn nhất. Cả độ bắc cầu và độ dài trung bình dùng
thành phần liên thông lớn nhất của từng mạng. Hiệu suất toàn mạng coi cặp không thể đến nhau
đóng góp bằng 0. Hai họ mạng đối chứng có cùng số nghệ sĩ và cạnh toàn đồ thị.
G(n,m) chọn đều tập cạnh và có thể tạo thành phần lớn nhất với độ phủ khác.
Hoán đổi đầu cạnh giữ nguyên bậc từng nút và phân hoạch thành phần.
Mỗi cấu hình có 100 lần lặp với seed cố định và
1000 lần bootstrap theo cặp thống kê của mẫu đối chứng.
Khoảng 95% phản ánh biến thiên Monte Carlo của đối chứng khi giữ mạng quan sát cố định.

| Chính sách | Đối chứng | Tỷ lệ LCC đối chứng | C đối chứng | L đối chứng | Sigma | Khoảng 95% |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| strict | G(n,m) | 0.6668 | 0.0040 | 9.1576 | 857.2962 | 680.8907 – 1099.2568 |
| strict | Giữ bậc | 0.0906 | 0.4934 | 1.7036 | 1.2994 | 1.2944 – 1.3045 |
| working | G(n,m) | 0.9157 | 0.0080 | 5.7831 | 80.8262 | 72.9661 – 91.7065 |
| working | Giữ bậc | 0.4503 | 0.1045 | 3.2925 | 3.5201 | 3.4638 – 3.5725 |

Sigma cao cho biết mạng có độ bắc cầu cao so với đối chứng sau khi tính tỷ lệ độ dài
đường đi. Một bài hát có nhiều nghệ sĩ tạo một clique trong phép chiếu nên cần tính đến
cơ chế này khi diễn giải. Độ phủ nguồn và credit ứng viên giới hạn suy luận về quần thể.
Bảng `random_graph_metrics.csv` lưu seed, độ phủ LCC và số hoán đổi thành công.

## Xếp hạng, cộng đồng và hạt nhân

PageRank có hệ số tắt dần 0.85 và dùng số bài hát chung làm trọng số.
Betweenness và closeness dùng khoảng cách không trọng số. Eigenvector dùng thành phần
liên thông lớn nhất và để trống các nghệ sĩ ngoài thành phần đó.
Độ ổn định cộng đồng dùng Adjusted Rand Index theo từng seed, độ phân giải và thuật toán.
K-core áp dụng trên đồ thị không trọng số, cùng PageRank nội bộ và số cộng đồng lân cận.

| Chính sách | Số lượt thử cộng đồng | ARI Louvain nhóm đang kết nối | ARI Leiden nhóm đang kết nối | Kích thước max-core | Nghệ sĩ nối cộng đồng |
| --- | ---: | ---: | ---: | ---: | ---: |
| strict | 30 | 0.9403 | 0.9105 | 13 | 20 |
| working | 30 | 0.9879 | 1.0000 | 13 | 44 |

Đối chiếu `strict_to_working` xét 342 nghệ sĩ chung.
Spearman PageRank **0.5302** và 0 nghệ sĩ
chung trong top 10.

## Tái tạo

Dùng cấu hình `configs/network_analysis.yaml` và đường dẫn snapshot tương ứng. Dữ liệu theo nghệ sĩ,
cạnh có bằng chứng và hình có nhãn nằm trong kết quả cục bộ.

Tài liệu phương pháp

- [Watts và Strogatz, Collective dynamics of ‘small-world’ networks, 1998](https://doi.org/10.1038/30918)
- [Humphries và Gurney, Network ‘Small-World-Ness’, 2008](https://doi.org/10.1371/journal.pone.0002051)
- [Blondel và cộng sự, Fast unfolding of communities in large networks, 2008](https://doi.org/10.1088/1742-5468/2008/10/P10008)
- [Traag, Waltman và van Eck, From Louvain to Leiden, 2019](https://doi.org/10.1038/s41598-019-41695-z)
- [Seidman, Network structure and minimum degree, 1983](https://doi.org/10.1016/0378-8733(83)90028-X)
- [Kassis và cộng sự, Scientific Agent Skills, 2026](https://arxiv.org/abs/2609.00065)
