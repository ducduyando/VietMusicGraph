# Phân tích mạng cộng tác nghệ sĩ sau tích hợp

Snapshot **`complete-research-001-g2`**. Các bảng, hình SVG và PNG 300 DPI cùng CSV tái tạo
nằm tại `results/network_analysis/g2`. Manifest nghiệm thu mã băm ở `analysis_manifest.json` trong thư mục này.

## Phép chiếu và độ nhạy theo chính sách

Giữ toàn bộ nút Artist, kể cả nghệ sĩ cô lập. Mỗi cặp nghệ sĩ được nối qua các bài hát chung
có bằng chứng cho hai khoản credit. Mỗi bài hát khác nhau đóng góp một đơn vị trọng số.
Các vai trò đủ điều kiện gồm PERFORMED, FEATURED_ON, PRODUCED và SONGWRITER_OF.
Strict dùng credit đã xác minh hoặc ứng viên được nguồn hỗ trợ. Working thêm ứng viên suy ra.
Cùng album, thể loại, nhóm hoặc cuộc thi chỉ cung cấp ngữ cảnh.

| Số đo | Strict | Working |
| --- | ---: | ---: |
| Nghệ sĩ | 342 | 342 |
| Cặp cộng tác | 544 | 761 |
| Bài hát chung phân biệt | 43 | 248 |
| Nghệ sĩ cô lập | 259 | 136 |
| Thành phần liên thông | 262 | 138 |
| Nghệ sĩ trong thành phần lớn nhất | 73 | 198 |
| Tỷ lệ nghệ sĩ trong thành phần lớn nhất | 0.2135 | 0.5789 |
| Mật độ | 0.0093 | 0.0131 |
| Bậc trung bình | 3.1813 | 4.4503 |
| Hệ số gom cụm cục bộ trung bình toàn mạng | 0.1984 | 0.3046 |
| Độ bắc cầu toàn mạng | 0.7588 | 0.6851 |
| Độ bắc cầu của thành phần lớn nhất | 0.7546 | 0.6808 |
| Độ dài đường đi trung bình của thành phần lớn nhất | 2.4456 | 4.0560 |
| Đường kính của thành phần lớn nhất | 5 | 9 |
| Hiệu suất toàn mạng | 0.0235 | 0.1008 |
| Modularity Louvain | 0.4983 | 0.6107 |
| Cộng đồng gồm cả nhóm đơn | 266 | 148 |
| Cộng đồng có ít nhất hai nghệ sĩ | 7 | 12 |
| Bậc core tối đa | 22 | 23 |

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
| strict | G(n,m) | 0.9518 | 0.0087 | 5.0200 | 177.9500 | 164.6013 – 192.1115 |
| strict | Giữ bậc | 0.2135 | 0.3388 | 1.9311 | 1.7590 | 1.7519 – 1.7666 |
| working | G(n,m) | 0.9887 | 0.0130 | 4.0460 | 52.0909 | 49.5471 – 54.9358 |
| working | Giữ bậc | 0.5789 | 0.1704 | 2.8701 | 2.8268 | 2.8086 – 2.8472 |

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
| strict | 30 | 0.8774 | 0.9321 | 23 | 57 |
| working | 30 | 0.9413 | 0.8581 | 24 | 92 |

Đối chiếu `strict_to_working` xét 342 nghệ sĩ chung.
Spearman PageRank **0.6338** và 4 nghệ sĩ
chung trong top 10.

Đối chiếu `phase01-001-g0_to_complete-research-001-g2_strict` xét 342 nghệ sĩ chung.
Spearman PageRank **0.8301** và 4 nghệ sĩ
chung trong top 10.

Đối chiếu `phase01-001-g0_to_complete-research-001-g2_working` xét 342 nghệ sĩ chung.
Spearman PageRank **0.8766** và 6 nghệ sĩ
chung trong top 10.

So sánh trước và sau với `phase01-001-g0` có trong `enrichment_impact.csv`,
`ranking_changes.csv` và hình `figures/enrichment_comparison.svg`.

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
