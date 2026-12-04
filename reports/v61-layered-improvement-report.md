# v6.1 layered recovery: giữ mạng khám phá, tách rõ credits

## Nguyên nhân bản v6.1-R trông kém kết nối

Snapshot v6.1 có 2.016 node, 1.014 cạnh semantic và 1.437 liên kết Artist–Song
theo iTunes catalog. Bản v6.1-R bảo toàn node và semantic edges nhưng bỏ hoàn toàn
catalog links khỏi Neo4j. Không có credit mới đủ bằng chứng để thay thế. Vì thế,
939 node không có semantic edge (929 Song, 10 Album), trong khi chỉ 176 node không
có liên kết khi tính cả catalog layer. Đây là thay đổi cách biểu diễn và ngưỡng
bằng chứng, không phải mất 939 node khỏi file.

## Bản sửa `v6.1-layered-001`

Run mới dựng **trực tiếp từ `data/runs/v6.1-preview-001`**, không dùng v7, không
chạy BFS hay competition mới. SHA-256 của snapshot nguồn được ghi trong
`data/runs/v6.1-layered-001/metrics.json`; script xác nhận file nguồn không đổi.

| Chỉ số | v6.1 | v6.1-R | v6.1 layered |
|---|---:|---:|---:|
| Nodes | 2.016 | 2.016 | 2.016 |
| Artist / Song / Album / Competition | 170 / 1.640 / 201 / 5 | như v6.1 | như v6.1 |
| Semantic edges | 1.014 | 1.014 | 1.014 |
| Catalog associations trong lớp khám phá riêng | 1.437 | 0 | 1.437 |
| Semantic-only orphan nodes | 939 | 939 | 939 |
| Orphan nodes khi xem cả hai lớp | 176 | 939 | 176 |
| Song chỉ được nối bởi catalog layer | 763 | 0 | 763 |
| Role edges mới được xác minh | 0 | 0 | 0 |

Lớp khám phá được import dưới tên `VMGCatalogLink` **chỉ trong private preview**,
với `layer=catalog`, `relation_status=catalog_association_role_unresolved`,
`usage_status=private_pilot_rights_pending`. Nó không thuộc 12 quan hệ semantic,
không được tính là `PERFORMED` hay `PRODUCED`. Nó giúp duyệt catalog như v6.1.

Mọi Artist/Song/Album hợp lệ và 1.014 cạnh semantic của v6.1 được giữ nguyên.
1437 liên kết chưa có bằng chứng vai trò nằm trong
`data/runs/v6.1-layered-001/unresolved_credits.csv`. Không có hàng evidence được
đưa vào `config/role_credit_evidence.csv`, nên không thể nhận là credit mới.
Trong 1.014 semantic edges, không cạnh nào được đánh dấu `human_verified` hoặc
`role_verified` theo status hiện có; có URL/evidence không đồng nghĩa đã được
người kiểm tra. Status cụ thể: 786 `catalog_candidate`, 186
`title_feat_candidate_needs_review`, 42 `structured_source_candidate`. 200
`FEATURED_ON` cần xem là candidate. Kiểm tra dữ liệu run mới: 2.016 node ID
duy nhất, 0 dangling edges, 0 duplicate semantic edges.

## Kiểm thử và import

- 141 unit tests chạy thành công, 2 skipped.
- Build offline thành công; 0 API calls mới.
- Lần thử import Neo4j từ môi trường agent: **chưa import**, vì
  `dns_before_authentication`. Đây là lỗi trước tầng xác thực, không phải sai mật khẩu.
- Sau khi Terminal của người dùng kết nối được Neo4j, chạy:

```bash
.venv/bin/python scripts/run_role_recovery.py --run-id v6.1-layered-001 --preserve-catalog-layer --import-neo4j
.venv/bin/python scripts/check_v61_neo4j.py --run-id v6.1-layered-001
```

Chỉ khi có `import_receipt.json` và lệnh kiểm đếm trả `matches_export=true` mới
coi là đã import. Các truy vấn đồ thị ở `cypher/v61_layered_visualize.cypher`.

## Giới hạn còn lại

Tính kết nối được khôi phục bằng discovery links; chất lượng xác định vai trò
chưa tăng. Không thể biến 1.437 catalog associations thành credits chỉ từ
`artistId`, occupation hay tên bài. Cần nguồn credit theo bản thu, quyền lưu trữ
rõ ràng và review trước khi thêm `PERFORMED`, `PRODUCED`, `SONGWRITER_OF`.
Quyền lưu metadata iTunes dài hạn vẫn `pending`; run này chỉ là private preview.
