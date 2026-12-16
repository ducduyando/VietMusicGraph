# Tích hợp VietMusicGraph

## Nguồn và phạm vi

| Thành phần | Nguồn |
|---|---|
| Knowledge Graph chính thức, nghiên cứu, SNA và GraphRAG | research/vietmusicgraph-final tại 8ab63ab |
| Mã extraction, benchmark, checkpoint manifest, kết quả và biểu đồ | research/extraction-continued tại ed7abf0, merge 16c5ee1 |
| Atlas, API bổ sung và ứng viên Wikipedia | atlas-enhancements tại 5c80f5a, gồm 5dc3cef, merge 0fa8d16 |

Git hợp nhất cả hai nhánh mà không có conflict. Mỗi worktree cũ giữ nguyên vị trí và nhánh. Bundle đầy đủ đã được xác minh trước khi hợp nhất. Bản sao cục bộ còn giữ patch và các tệp chưa theo dõi của bốn worktree. Bản sao được lưu ngoài Git. Các hình Section 5 chưa commit và các tệp tạm vẫn ở worktree nguồn.

## Dữ liệu

| Phạm vi | Nút | Cạnh | Loại quan hệ |
|---|---:|---:|---:|
| Knowledge Graph chính thức trước và sau tích hợp | 5.771 | 5.424 semantic | 17 |
| Bản mở rộng Wikipedia | 1.339 | 3.488 ứng viên | 9 |
| Tập con Neo4j được phép lưu | 491 | 1.025 | 10 |

Edge Precision 98,50% và Entity Accuracy 98,00% là kết quả kiểm chứng có hỗ trợ AI của Knowledge Graph chính thức. Bản mở rộng có 3.488 cạnh với bằng chứng và bản ghi nguồn, gồm 3.478 cạnh dẫn Wikipedia tiếng Việt và 10 cạnh dẫn Wikipedia tiếng Anh. Tất cả được đánh dấu source_supported_candidate và mang trạng thái yêu cầu ghi công CC BY-SA. [Điều khoản Wikimedia](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use#7._Licensing_of_Content) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)

Đã xác minh checksum và kiểu đầu mút theo schema. Có 499 ID và 1.026 khóa cạnh theo phạm vi trùng Knowledge Graph chính thức. Có 840 ID và 2.462 khóa cạnh chưa xuất hiện theo đối chiếu chính xác. Có 10 cụm tên chuẩn hóa trùng trong bản mở rộng, 538 khóa tên cùng loại trùng giữa hai đồ thị và 559 nút ứng viên có tên khớp sau bỏ dấu. Toàn bộ 9 predicate đã tồn tại ở đồ thị chính thức. Cấu hình của thành viên còn lại ghi liên kết MCK / RPT MCK có dẫn trang Wikipedia và hồ sơ Apple Music. Phép audit tên chỉ cung cấp ứng viên để phân giải. [Audit dữ liệu](reports/integration/candidate_audit.json) · [Manifest extension](data/exports/vmg-v2-wikipedia/manifest.json)

Bản mở rộng được giữ độc lập. Ứng dụng mặc định và các kết quả SNA, GraphRAG sử dụng Knowledge Graph chính thức. Kho tích hợp có bản xuất Wikipedia đã ghi công. Bản preview đầy đủ và cache catalog của thành viên còn lại không có mặt trong checkout. Việc nâng bản mở rộng thành đồ thị chính thức cần kiểm tra quyền theo trường, đối chiếu danh tính và bí danh, kiểm chứng cạnh theo nguồn, đo lại chất lượng trên mẫu độc lập và chạy lại các thực nghiệm SNA, GraphRAG và ablation bị ảnh hưởng.

## Ứng dụng và demo

Atlas giữ bố cục, ảnh đã cấu hình, Artist 360, tìm kiếm, tương tác nút và cạnh, xem nguồn, PageRank, cộng đồng, lọc k-core và chatbot. Trang tổng quan và bảng so sánh lấy số liệu từ API. Bộ lọc k-core chạy trên toàn bộ danh sách backend trước khi giới hạn kết quả. Nút hỏi thử lấy câu hỏi từ API theo chính sách và projection hiện tại. Ví dụ lịch sử từng phụ thuộc vào một cạnh đã bị loại khi hiệu chỉnh ngữ nghĩa.

    py -3.12 -m venv .venv
    .venv/Scripts/python.exe -m pip install -e ".[app,graphrag]"
    $env:VMG_APP_DATA_ROOT = 'E:\VietMusicGraph'
    .\app\start.ps1 -Port 8042

Mở [Atlas](http://127.0.0.1:8042/) hoặc [OpenAPI](http://127.0.0.1:8042/docs). Máy demo cần dữ liệu được cấp quyền và bản Qwen2.5-3B đúng revision trong Ollama. Dùng -NoModel nếu chỉ demo truy vấn đồ thị xác định. Ảnh dùng URL hồ sơ đã liên kết và hiển thị chữ đại diện khi nguồn bên ngoài không phản hồi. Ứng dụng chính thức lấy bằng chứng từ snapshot. Adapter Aura của thành viên còn lại phục vụ receipt có schema tương ứng. Tập con Neo4j học tập có schema lưu trữ riêng.

## Nghiệm thu nghiên cứu

Giữ nguyên benchmark 64 đoạn và test độc lập 60 đoạn. Trên test 60 đoạn, NER đạt 66,50%, EL 86,84%, RE exact-span end-to-end 27,78% và oracle RE 43,24%. Ba chỉ tiêu extraction vẫn PARTIAL. Hai merge tích hợp toàn bộ số liệu cũ và mới. [Kết quả và protocol](reports/research_execution/extraction_independent/20261216/README.md)

Neo4j local đã đọc độc lập đủ 491 nút, 1.025 cạnh, 10 loại và một đường hai bước. Trạng thái lưu trữ toàn bộ Knowledge Graph vẫn PARTIAL. [Biên nhận kiểm tra](reports/integration/neo4j_readback.json)

## Kiểm thử tích hợp

- Vite build, FastAPI startup, Ruff và unittest đạt. Unittest phát hiện 133 ca, trong đó 11 ca bỏ qua.
- Chromium desktop và mobile kiểm tra trang tổng quan, tìm kiếm, Artist 360, bằng chứng nút và cạnh, PageRank, k-core và cộng đồng. Biên nhận ghi 0 lỗi console và 0 lỗi mạng trong luồng kiểm tra.
- Qwen2.5-3B qua Ollama trả lời câu hỏi mẫu Negav và Isaac với đường hai bước và hai nguồn. API đường đi độc lập cũng xác nhận kết nối. Chưa kiểm tra live Aura hoặc 9Router.
- [Biên nhận trình duyệt](reports/integration/browser_smoke.json)

## Full Atlas snapshot handover

The Atlas report describes a private snapshot with 36,693 nodes, 60,584 relationships, 1,123 artists, 29,565 song records and 5,849 albums, EPs or stages. It reports 45,219 source-supported candidates and 15,365 inferred candidates. These are reported snapshot counts. The export included in the integration is the 1,339-node, 3,488-edge Wikipedia projection. [Contributor report](docs/VietMusicGraph-V2.html)

Fetch and inspection covered all five remote branches, three remote tags, five local worktrees, the integration backup, local manifests, and both Git revisions of the durable archive from main. The full snapshot and its import receipt were absent from the checked locations. The private dataset stays with its custodian until it can be shared under the applicable source terms. [Handover inventory](docs/ATLAS_FULL_SNAPSHOT_HANDOVER.md)

The new integration command was exercised on the Wikipedia-only projection from both a directory and a ZIP. The private trial contains 6,567 nodes, 7,728 edges and 17 predicates. Its quality sample is locked and awaits scoring. The full-snapshot path requires the producer archive and documented authorized use before any candidate can be measured or activated. [Integration command and inputs](docs/ATLAS_FULL_SNAPSHOT_HANDOVER.md)

## Full Atlas archive received

Merged atlas-enhancements at b357b6c. The complete private archive was extracted in the authorized research workspace. All five files listed in the manifest matched. The archived preview has 36,693 nodes and 60,584 edges. The Git blob for the curated identity configuration matches the SHA-256 in the producer manifest.

The embedded parent manifest matches the declared SHA-256 ccd513aa673a3fda006c5e985fde47497a696832c7df2b9a4ff43081e7a26823. The exact parent preview remains missing. Its expected SHA-256 is 5bbe583e3d62cef366eb86a36596a42b175da477b91dfff47bd7edf012f67883. The preview in both durable archive revisions has SHA-256 a480b18da4e10f43820510e444da77ce75a87eb520684c15ab2767fd51c41234. Request the producer's exact parent directory and authorization for durable derived outputs in the receiving environment.

The real full-data reconciliation ran in memory. The candidate passed graph schema validation and retained all 5,424 baseline edge keys. It contains 36,797 nodes, 25,450 candidate-layer edges across 17 predicates, and zero duplicate external ID occurrences. The discovery side contains 35,738 input assertions, including 15,365 inferred candidates and 20,373 catalog-role assertions. No private derived graph or review samples were exported. [Aggregate diagnostic](reports/integration/atlas_full_diagnostic.json)

The source storage gate rejected the full Atlas archive, which has 57,096 pending-storage edges. The existing Neo4j subset read back independently at 491 nodes, 1,025 edges, 10 predicates and two hops. The demo serves the frozen Knowledge Graph.

## Initial conditional Atlas experiments

These are historical measurements from the previous merge. The recording credit correction below supersedes this candidate for downstream comparisons.

The candidate was reconstructed in memory. Its local topology comparison covers both evidence policies and two projections. Under the working music-credit projection, both graphs have 306 collaboration pairs. The expanded candidate adds 781 artist nodes, all isolated in this projection. The direct artist projection has 143 pairs in both graphs. Degree, coreness, topology, PageRank, betweenness, Louvain and Leiden were computed for these comparisons. Per-artist outputs were held in memory. [Topology and distributions](reports/historical/atlas_initial_merge/)

Deterministic Graph QA finished all 43 historical questions. F1 was 60.29% on the candidate, versus 65.32% in the historical official run. The candidate had 100% path validity on 21 returned paths and 100% citation validity on 25 evaluated answers. The workbook and PDF comparison contain the measured results. The full SNA and model runs are separate and use the original settings.

Quality sampling locked 200 random edges, 100 random nodes and 100 stratified Atlas-only edges. Structural checks found complete evidence fields on all 200 sampled edges. Source adjudication identified one correct edge and left two uncertain in the first reviewed records. Precision, entity accuracy and Wilson intervals remain pending the full review.

The music-credit small-world comparison completed for both policies using 100 replicates per null family and 1,000 bootstrap draws. Under working eligibility, degree-preserving sigma was 1.2994 for both graphs, and random-graph sigma fell from 710.64 to 428.14. The historical model interim table covers the same 10 completed questions for every method and ablation. [Small-world results](reports/historical/atlas_initial_merge/primary_small_world.csv) / [Model interim](reports/historical/atlas_initial_merge/model_interim_matched.csv)


## Atlas recording credit correction

The producer's original music-credit projection reproduced **2,658 working collaboration pairs** with 740 isolates. The original Atlas producer set weak credit status whenever the credited artist ID differed from the queried catalog owner. This marked many literal co-performer and featured credits as inferred. The old merge rejected these before reading evidence and routed structured Apple credits to discovery solely because of their attribution method.

The replacement checks matching artist and recording IDs, a track-specific Apple URL, the literal recording title, and a matching artist name or known alias in the performer field or featured credit. The merge retains the original validation status, source rights and provenance. Generic roles from the queried catalog artist and inferred assertions without corroborating recording credits remain outside the candidate edge layer.

| Incoming Atlas recording credit | Checked | Retained | Left outside candidate |
|---|---:|---:|---:|
| Source-supported PERFORMED | 20,373 | 20,317 | 56 |
| Inferred PERFORMED | 6,261 | 6,251 | 10 |
| Inferred FEATURED_ON | 2,180 | 2,173 | 7 |

In total, the merge retained **28,741** additional recording credits and preserved all **5,424** official edge keys. The corrected candidate spans 17 predicates, with 6,997 incoming assertions routed to discovery. The 314 original Atlas working pairs absent from the candidate had support excluded for catalog-only roles (168 pairs), catalog roles plus separate unsupported inference (121), or a recording credit that could not be corroborated (25). The discovery count includes 4,431 default-role PERFORMED assertions and 230 default-role PRODUCED assertions.

| Graph | Nodes | Graph edges | Working pairs | Working isolates | Strict pairs |
|---|---:|---:|---:|---:|---:|
| Frozen Knowledge Graph | 5,771 | 5,424 | 306 | 237 | 280 |
| Original Atlas | 36,693 | 60,584 | 2,658 | 740 | 280 |
| Previous merge | 36,797 | 25,450 | 306 | 1,018 | 280 |
| Corrected candidate | 36,797 | 54,191 | 2,344 | 771 | 280 |

For the corrected working credit projection, 166 of the 781 newly integrated artists have at least one collaboration partner. The largest component grew from 31 to 340 artists and maximum k-core from 12 to 20. Largest-component transitivity fell from 0.694 to 0.341. The direct-artist projection retained 143 working pairs. Deterministic QA on the 43 historical questions returned 52.92% F1. By hop count (0 through 4), F1 was 50.00%, 49.61%, 70.83%, 75.00%, and 40.00%. The benchmark references and questions were kept fixed across runs, so the comparison measures compatibility with the historical task under the changed graph.

The corrected candidate was processed in memory. Source assertions and rights remain as received. The credit gate is a source-record consistency check. Graph-wide precision and authorization for persistent storage require separate evidence. The frontend Atlas comparison reads corrected aggregate measurements and continues to serve the official Knowledge Graph for normal queries. GraphRAG recomputes graph retrieval and network features against the corrected candidate while reusing the frozen text and dense indexes. Identical generation requests within the resumed Qwen run can reuse in-memory responses, so timing fields from this run are unsuitable for comparing method speed. [Reproducible aggregate results](reports/integration/atlas_credit_correction/)

Full SNA completed with 100 replicates per null family and 1,000 bootstrap draws. The working credit projection's degree-preserving sigma rose from **1.299** to **2.614** (95% bootstrap interval 2.602–2.625). The combined working projection has **2,476** pairs, versus **444** on the frozen graph. Excluding large credit cliques reduces the candidate combined projection to 1,150 pairs and its degree-preserving sigma to 1.748. Candidate working credit sigma under the Erdős–Rényi model is 153.092, reflecting how strongly the estimate depends on the null family. [Full SNA](reports/integration/atlas_credit_correction/full_topology.csv) · [Null models](reports/integration/atlas_credit_correction/small_world.csv) · [Sensitivity](reports/integration/atlas_credit_correction/sensitivity.csv)

M0–M6, deterministic QA and the seven ablations completed **645 method–question evaluations**. M6 returned **52.92% F1** on the candidate and **67.65%** on the frozen graph. Within the candidate, removing multi-hop retrieval lowered F1 by **18.22 percentage points** to **34.70%**. Removing schema constraints lowered F1 to **51.70%**. The other ablations tied M6 on F1 for these questions. M6 valid paths and citations scored 23/23 and 27/27 respectively, and 6 of those 27 evaluated answers had unsupported content. These measurements reflect distinct metrics with different denominators. [Model and ablation metrics](reports/integration/atlas_credit_correction/model_metrics.csv) · [Historical comparison](reports/integration/atlas_credit_correction/qa_historical_comparison.csv)

## Technical consolidation

The frozen expanded candidate was independently sampled and source-checked. Its working edge confirmation rate was 169/200 (84.50%) and entity accuracy was 99/100 (99.00%). The demo continues to use the verified Knowledge Graph for record-level access and displays a separate expanded aggregate comparison. The rights-cleared Neo4j subset independently read back 1,063 nodes, 1,799 edges, 10 predicates and a two-hop path. [Final summary](FINAL_RESEARCH_SUMMARY.md) ? [Asset index](REPORT_ASSET_INDEX.md)
