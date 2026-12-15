# Neo4j nội bộ cho VietMusicGraph

Container riêng `vietmusicgraph-neo4j` dùng Neo4j Community 5.26, volume `vietmusicgraph_neo4j_data`. Browser ở [127.0.0.1:17474](http://127.0.0.1:17474) và Bolt ở `bolt://127.0.0.1:17687`. Nếu container hiện có đã dừng, dùng `docker start vietmusicgraph-neo4j`. Mật khẩu nằm trong cấu hình cục bộ do nhóm quản lý. Không đưa credential hoặc bản xuất cấp nút/cạnh vào Git.

```powershell
# Tạo container mới chỉ khi chưa có container cùng tên.
# File ngoài Git chứa NEO4J_AUTH=neo4j/<mật khẩu mạnh>.
$envFile = Join-Path $env:LOCALAPPDATA "VietMusicGraph/neo4j/docker.env"
docker run -d --name vietmusicgraph-neo4j --restart unless-stopped --env-file $envFile -p 127.0.0.1:17474:7474 -p 127.0.0.1:17687:7687 -v vietmusicgraph_neo4j_data:/data neo4j:5.26-community
```

Dùng `scripts/import_minimal_knowledge_graph.py` với credential cục bộ trong `NEO4J_USERNAME` và `NEO4J_PASSWORD`. Tham số `--snapshot` trỏ đến thư mục manifest của Knowledge Graph chính thức. Tham số `--policy` trỏ đến `configs/source_rights.yaml`, và `--output` trỏ đến thư mục riêng được cấp quyền. Script xác minh manifest và chạy storage gate trên cạnh gốc cùng hai nút đầu mút trước khi chọn trường được lưu. Bản nạp chỉ chứa ID, loại, quan hệ có hướng và provenance tối thiểu. Đích ghi là label `VMGResearchSubset` với namespace theo digest.

**Kết quả live:** 491 nút, 1.025 cạnh, 10 loại quan hệ. Phiên đọc độc lập đã so khớp toàn bộ tập con và kiểm tra đường 2 hop. So với export chính thức còn thiếu 5.280 nút, 4.399 cạnh và 7 loại quan hệ. Tiêu chí Neo4j đạt một phần. [Biên bản số đếm và digest đã lược ID từng cạnh](neo4j_readback.json)

Có thể đọc lại bằng các truy vấn bên dưới. Lấy giá trị tham số `scope` từ biên bản đã lược thông tin. Đường đi bảo đảm toàn bộ cạnh và nút thuộc cùng phạm vi; để tái lập đúng mẫu đã ghi thì lấy hai đầu mút từ biên bản cục bộ.

[Cypher kiểm tra tập con](../../../queries/cypher/knowledge_graph_subset_readback.cypher)
