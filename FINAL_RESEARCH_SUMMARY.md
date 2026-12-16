# VietMusicGraph | Tổng hợp kết quả nghiên cứu cuối

**Bản khóa kỹ thuật 16/12/2026.** Đây là nguồn tổng hợp số liệu hiện hành để viết báo cáo và slide. [Danh mục bảng và hình](REPORT_ASSET_INDEX.md) ghi phạm vi và đường dẫn cho từng artifact.

**Nghiệm thu nghiên cứu cục bộ.** Đồ thị mở rộng đạt cả ba ngưỡng quy mô và vượt 90% trong lượt kiểm chứng lại. Demo cho phép chọn Knowledge Graph hoặc đồ thị mở rộng trong bộ nhớ trên loopback. Neo4j đã nạp và đọc lại tập con có bằng chứng nguồn đủ quyền. Nghiệm thu lưu trữ toàn bộ ở mức PARTIAL. [Acceptance matrix](reports/consolidation/expanded_followup/acceptance_matrix.csv)

## Dữ liệu và chất lượng Knowledge Graph

| Chỉ tiêu | Kết quả chính thức |
|---|---:|
| Nút | 5.771 |
| Cạnh ngữ nghĩa trong snapshot | 5.424 |
| Loại quan hệ có cạnh | 17 |
| Cạnh đủ điều kiện strict | 5.204 |
| Cạnh chỉ đủ điều kiện working | 220 |
| Nút có ít nhất một cạnh ngữ nghĩa | 3.786 |
| Liên kết discovery giữ riêng | 4.659 |

Graph hợp nhất metadata, nguồn Wikidata và bằng chứng tiếng Việt, gồm infobox, văn bản sự nghiệp, bảng cuộc thi, ghi nhận từ báo chí và credit theo bản thu. Hiệu chỉnh thay thế suy diễn vai trò từ liên kết catalog bằng credit cụ thể. Trong 4.661 cạnh gán vai trò mặc định, 4.431 cạnh biểu diễn và 228 cạnh sản xuất sang discovery. Hai cạnh sản xuất có bằng chứng cùng bản thu được giữ lại. Snapshot giữ node ID, provenance gốc và trạng thái quyền nguồn. Bảng vị từ sau hiệu chỉnh nằm trong [CSV số cạnh](reports/research_execution/final_knowledge_graph/predicate_counts.csv).

| Mẫu ngẫu nhiên độc lập | Correct | Incorrect | Uncertain | Tỷ lệ | Wilson 95% CI |
|---|---:|---:|---:|---:|---:|
| Edge Precision · working | 197 | 0 | 3 | **98,50%** | 95,68–99,49% |
| Edge Precision · strict | 192 | 0 | 3 | **98,46%** | 95,58–99,48% |
| Entity Accuracy | 98 | 0 | 2 | **98,00%** | 93,00–99,45% |

Seed 391472 khóa 200 cạnh và 100 thực thể trước khi chấm. Các mẫu bổ sung theo vị từ và nguồn dùng để chẩn đoán. Số ghi nhận ở bảng lấy từ mẫu ngẫu nhiên và giữ Uncertain trong mẫu số. Vòng sau chỉ mở lại 48 cạnh và 21 thực thể còn bất định, xác nhận thêm 45 cạnh và 19 thực thể qua revision, bảng gốc, external IDs và nguồn catalog. Khoảng tin cậy phản ánh sai số lấy mẫu theo quy trình này. **AI-assisted verification** chưa có rà soát độc lập của người đánh giá. Workbook cục bộ còn 5 mẫu cần kiểm chứng, kèm link và đoạn bằng chứng.

[Manifest chất lượng và mã khóa mẫu](reports/research_execution/final_knowledge_graph/quality_manifest.json) · [CSV chất lượng](reports/research_execution/final_knowledge_graph/quality_metrics.csv) · [Figure chất lượng](reports/research_execution/final_knowledge_graph/graph_quality.pdf)

### NER, liên kết thực thể và trích xuất quan hệ

Kết quả held-out giữ nguyên từ nghiên cứu trích xuất trên **10 đoạn văn được chọn**. Với mention-level Micro-F1, before SLM → separate SLM đạt NER **33,33 → 70,65%**, EL **66,67 → 75,76%**, RE **0,00 → 8,00%**. RE ở cấp endpoint liên kết đạt 0,00% trong lần đo đó. Kết quả sử dụng tham chiếu AI và tập chọn nhỏ. Các con số này đánh giá bước trích xuất, còn bảng chất lượng phía trên đánh giá Knowledge Graph đã kiểm chứng. [Artifact trích xuất](reports/research_execution/career_relations/heldout_audit/before_after.csv)

### Final Acceptance Remediation

Vòng thử bổ sung trên đúng 10 đoạn held-out, không tuning trên tập này, cho kết quả before → after ở mention-level Micro-F1 là **NER 70,65 → 62,26%**, **EL 75,76 → 57,97%**, **RE 8,00 → 9,09%**. RE đúng **1/21** ở cả hai nhánh. Điểm canonical-ID nghiêm ngặt vẫn **0%**, với 6 quan hệ tham chiếu đủ hai ID. Nhánh cấp span tham chiếu đạt RE F1 **9,09%** so với **0%** ở nhánh cấp span của lần chạy cũ. NER/EL/RE giữ **PARTIAL**. Baseline trích xuất và Knowledge Graph chính thức được giữ nguyên. [Audit, bảng theo vị từ, Excel và figure](reports/research_execution/acceptance_remediation/README.md)

### Vòng trích xuất cuối trên tập độc lập

Trên 7 đoạn có revision khác development và held-out trước, hybrid Artist tăng Micro-F1 NER từ **63,83% lên 69,39%** và EL từ **82,35% lên 94,74%**. Đối chiếu với 100 đoạn development bằng dự đoán đã cache cho NER **26,91 → 39,23%** và EL **53,20 → 78,42%**. Song, Album và các loại khác giữ đầu ra SLM. Thử nghiệm đã định trước cơ chế xử lý phản hồi bị cắt; 7 phản hồi NER trên tập mới đều hoàn tất nên cơ chế này chưa có ca thử live.

Trên cùng tập mới, RE end-to-end free-form đạt **28,57%** Micro-F1 (P 50%, R 20%). Phân loại theo cặp thô đạt **44,44%** (P 50%, R 40%); sau xác minh bằng chứng đạt **33,33%** (P 100%, R 20%). Với span oracle, baseline và phân loại cặp đã xác minh đều đạt **44,44%**. Có 5 quan hệ và chưa có mẫu dương cho sáng tác độc quyền. Giữ nhánh hybrid Artist làm kết quả NER/EL tốt nhất trên tập mới và nhánh phân loại cặp qua xác minh làm ứng viên RE ưu tiên precision. Các tiêu chí trích xuất vẫn PARTIAL và không thay quy trình của Knowledge Graph đã khóa. [Protocol, bảng theo loại, Excel và figure](reports/research_execution/final_project_freeze/README.md)

### Kết quả trích xuất mở rộng theo tài liệu nguồn

Phương án chọn từ sáu vòng validation trên 59 đoạn, sau đó kiểm tra một lần trên 64 đoạn thuộc 27 tài liệu độc lập. Trên test, **NER 63,36%** và **EL 80,50%** Micro-F1. RE end-to-end đạt **77,27% theo cụm thực thể** (P 94,44%, R 65,38%) và **68,18% theo exact span** (P 83,33%, R 57,69%). Oracle endpoints đạt **80,00%** theo cả hai cách chấm. Có 26 quan hệ tham chiếu và không có ca dương sáng tác độc quyền. Các tiêu chí trích xuất vẫn PARTIAL. Những số liệu này đến từ benchmark riêng với các tập held-out nhỏ đã ghi ở trên. Người dùng báo tác giả đã xác nhận kết quả trước đó; bộ test mở rộng vẫn giữ provenance hỗ trợ AI và chưa có biên bản xác nhận từng mẫu. [Protocol, bảng và figure](reports/research_execution/extraction_improvement/README.md)

Theo dõi generalization từ `iter06`: bộ xếp hạng span Artist/Song đạt **80,21% NER**, **90,17% EL** và **90,91% RE exact-span** trên validation. BIO bổ sung đạt **94,55% RE exact-span** trên cùng validation, với NER và EL giảm. Chưa chấm các phương án mới trên test độc lập. [Nhật ký nghiên cứu](RESEARCH_PROGRESS.md#generalization-follow-up--2026-12-16)

**Test độc lập mới gồm 60 đoạn từ 19 tài liệu.** Phương án span reranker 0,25 kết hợp với EL và RE của iter06 đạt Micro-F1 **66,50% NER**, **86,84% EL** và **27,78% RE exact-span end-to-end**, bằng iter06. Oracle endpoints đạt **43,24% RE exact-span**. Production hybrid đạt **14,08% NER**, **28,10% EL** và **0,00% RE exact-span**. Cả ba mục tiêu chưa đạt. Tập test gồm 29 quan hệ tham chiếu và 41 đoạn âm. Nhãn lập với hỗ trợ AI và đang chờ tác giả xác nhận từng mẫu. [Protocol, CSV, Excel và biểu đồ](reports/research_execution/extraction_independent/20261216/README.md)

### Lưu trữ Neo4j nội bộ

Đã import và kiểm chứng bằng Cypher độc lập tập con **491 nút, 1.025 cạnh, 10 loại quan hệ** và đường **2 hop**. Tập con chứa các quan hệ qua storage gate, với ID, loại và provenance tối thiểu. So với Knowledge Graph chính thức còn thiếu **5.280 nút, 4.399 cạnh và 7 loại quan hệ**. Toàn bộ lượt nạp chính thức chưa được thực hiện, nên tiêu chí Neo4j là PARTIAL. [Hướng dẫn và biên bản đã lược thông tin nhạy cảm](reports/research_execution/final_project_freeze/NEO4J.md)

## Phân tích mạng

Cấu hình khóa dùng seed 20261209, PageRank damping 0,85, Louvain và Leiden với ba resolution và năm seed. Lượt chạy tái đo hai policy, 68 tổ hợp mức đồ thị, phép chiếu và policy, 8.000 dòng mô phỏng null models, 1.200 lượt cộng đồng, cùng các phép loại từng lớp và giảm clique. Hai mô hình null là Erdős–Rényi cố định n/m và degree-preserving với 100 lần mỗi tổ hợp được mô phỏng. Kiểm tra Small-world dùng thành phần liên thông lớn nhất và 1.000 lượt bootstrap.

| Mạng · working | Nghệ sĩ | Cạnh chiếu | LCC | Transitivity LCC | Khoảng cách LCC | K-core tối đa | Cộng đồng | Modularity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Credit chung | 345 | 306 | 31 | 0,694 | 1,843 | 12 | 264 | 0,633 |
| Hợp nhất nghệ sĩ | 345 | 444 | 122 | 0,498 | 4,789 | 12 | 135 | 0,729 |

So với bản đã công bố trước hiệu chỉnh, credit chung giảm **455 → 306** cạnh chiếu và mạng hợp nhất giảm **591 → 444**. Trên baseline cấu trúc, hai con số tương ứng là 455 và 584. Số cạnh chiếu khác số cạnh Knowledge Graph. Với null degree-preserving, sigma lần lượt là **1,299** (CI 95% 1,294–1,304) và **1,514** (1,498–1,530). So với Erdős–Rényi, sigma lớn hơn nhiều, lần lượt **710,635** và **85,395**. Diễn giải Small-world giới hạn trong các LCC chiếm 9,0% và 35,4% số nghệ sĩ. PageRank cao nhất ở credit chung là Negav với 0,01360, còn ở mạng hợp nhất là Karik với 0,04463. Bỏ lớp credit chung làm mạng hợp nhất giảm từ 444 xuống 143 cạnh. Kết quả phụ thuộc lựa chọn phép chiếu, null model và cách xử lý clique.

[Topology và đối chiếu](reports/research_execution/final_knowledge_graph/network_primary_comparison.csv) · [Small-world](reports/research_execution/final_knowledge_graph/network_small_world.csv) · [Độ nhạy SNA](reports/research_execution/final_knowledge_graph/network_sensitivity.csv) · [Figure mạng](reports/research_execution/final_knowledge_graph/network_comparison.pdf)

## GraphRAG và ablation

Lượt chạy dùng cùng **43 câu hỏi** và tham chiếu đã khóa, gồm 15 câu chung, 23 câu theo phần làm giàu và 5 câu SNA. Bốn mươi câu có tham chiếu từ đồ thị và ba câu có tham chiếu nguồn với AI hỗ trợ. 731 lượt chấm gồm 8 phương pháp và 7 ablation trên Knowledge Graph, cùng 2 phương pháp trên baseline. Qwen2.5-3B Q4_K_M dùng đúng bản đã khóa, nhiệt độ 0 và seed 20261209. Dense retrieval dùng multilingual-e5-small cùng revision đã khóa. Cache chỉ được dùng khi khóa đầu vào trùng. Không chạy lại inference NER/RE.

| Phương pháp | Mean Answer F1 |
|---|---:|
| M0 | 6,20% |
| M1 | 9,30% |
| M2 | 16,28% |
| M3 | 18,60% |
| M4 | 20,93% |
| M5 | 25,58% |
| M6 | **67,65%** |
| Suy luận đồ thị xác định | **65,32%** |

M6 exact match **62,79%**, hợp lệ đường đi **24/24** và hợp lệ trích dẫn **28/28** trên các mẫu có phép đo tương ứng. Chỉ số unsupported answer là **4/28 (14,29%)** và M6 abstain ở **15/43** câu. So với bản trước hiệu chỉnh trên cùng bộ tham chiếu, M6 giảm từ **89,36% xuống 67,65%**. Chín câu chung có tổng cộng 21 ID cạnh tham chiếu không còn trong đồ thị chính thức. Chênh lệch điểm cần đọc cùng giới hạn này, vì đánh giá dùng nguyên tham chiếu lịch sử. F1 ở 2, 3 và 4 hop lần lượt là 100% (4 câu), 50% (4 câu) và 40% (5 câu). Tuổi mẫu nhỏ và khác biệt giữa các câu hỏi hạn chế suy rộng.

| Ablation của M6 | Mean Answer F1 |
|---|---:|
| Bỏ xác minh bằng chứng | 67,65% |
| Bỏ suy luận nhiều bước | 49,05% |
| Bỏ ràng buộc schema | 64,24% |
| Bỏ SLM planning | 65,32% |
| Bỏ SLM verbalization | 67,65% |
| Bỏ SNA | 63,00% |
| Bỏ dense retrieval | 65,32% |

Paired bootstrap cho M6 trừ phương án bỏ multi-hop là **+18,60 điểm phần trăm** (CI 95% +6,98 đến +30,23; 43 cặp). Chênh lệch với suy luận xác định là **+2,33 điểm** (0,00 đến +6,98) và với bỏ SNA là **+4,65 điểm** (0,00 đến +11,63). Các phép đo latency dùng lượt chạy có cache và không đại diện cho thời gian cold-start.

[Bảng phương pháp](reports/research_execution/final_knowledge_graph/qa_method_comparison.csv) · [Ablation](reports/research_execution/final_knowledge_graph/qa_ablation_results.csv) · [Paired bootstrap](reports/research_execution/final_knowledge_graph/qa_paired_bootstrap.csv) · [Sai khác cạnh tham chiếu](reports/research_execution/final_knowledge_graph/qa_reference_drift.csv) · [Figure GraphRAG](reports/research_execution/final_knowledge_graph/graphrag_comparison.pdf)

## Đối chiếu nghiệm thu

Các ngưỡng dưới đây đối chiếu yêu cầu người dùng đã giao và các tiêu chí trong acceptance matrix của repo. Workspace không có bản đề chính thức độc lập để xác nhận thêm các mục ngoài hai nguồn đó.

| Nhóm tiêu chí | Trạng thái và bằng chứng |
|---|---|
| Tối thiểu 2.000 nút, 5.000 cạnh ngữ nghĩa, 10 loại quan hệ | **Đạt** qua manifest và kiểm tra export độc lập. |
| Chất lượng đồ thị trên 90% | **Đạt theo AI-assisted verification**. Rà soát thủ công độc lập còn mở. |
| Corpus và xử lý tiếng Việt | **Có artifact**. Corpus đóng băng, NER/EL/RE có số đo nhưng RE thấp và test nhỏ. |
| Small-world, PageRank, cộng đồng và nhân mạng | **Đã đo lại**. Các giới hạn LCC và độ nhạy null model nêu ở trên. |
| Mô hình không quá 9B, GraphRAG, multi-hop, ablation | **Đã chạy lại**. Mô hình 3,086 tỷ tham số, đủ 43 câu và 731 lượt; vẫn có unsupported answers. |
| Atlas, Artist 360, tìm kiếm, graph, bằng chứng và chatbot | **Đã kiểm tra Chromium desktop/mobile và API sống**. Chat thử trả HTTP 200, một đường đi và một nguồn ở chế độ SLM. Một số nhãn bản cũ trong giao diện vẫn hiện do yêu cầu giữ nguyên file frontend. |
| Neo4j và readback độc lập | **PARTIAL**. Đã xác nhận 491 nút, 1.025 cạnh, 10 loại quan hệ và 2 hop cho tập con được phép. Phần còn lại chưa được lưu trữ. |
| Tài liệu, khóa nghiên cứu và khả năng tái lập | **Đã tạo** manifest checksum, bảng tổng hợp, workbook, figures và hướng dẫn chạy. |

[Acceptance matrix](reports/research_execution/coursework_acceptance.json) · [Rà soát quyền từng nguồn và Aura](docs/SOURCE_STORAGE_REVIEW.md) · [Neo4j preflight](reports/research_execution/final_knowledge_graph/neo4j_preflight.json) · [Kết quả browser](reports/research_execution/final_knowledge_graph/browser_integration.json)

## Danh mục bàn giao và tái lập

- [Excel số liệu chính thức](reports/research_execution/final_knowledge_graph/final_experiments.xlsx) và [thư mục kết quả tổng hợp](reports/research_execution/final_knowledge_graph/).
- [Manifest khóa kết quả, snapshot và corpus](reports/research_execution/final_knowledge_graph/research_freeze.json), [manifest SNA](reports/research_execution/final_knowledge_graph/network_run_manifest.json) và [manifest GraphRAG](reports/research_execution/final_knowledge_graph/qa_run_manifest.json).
- Trong workspace được cấp quyền, giữ nguyên thư mục snapshot kỹ thuật ghi trong manifest, corpus `data/canonical/corpus`, artifact `results/final-knowledge-graph-sna`, `results/final-knowledge-graph-qa` và khóa mẫu/workbook tại `results/G3-semantic-corrected-quality`. Không đưa corpus, cache, bằng chứng cấp mẫu và credential lên Git.
- [Hướng dẫn khởi chạy](docs/FRONTEND_HANDOVER.md). Script `scripts/final_career_sna.py` dùng `configs/network_analysis.yaml` và hai thư mục snapshot đóng băng. Script `scripts/final_career_qa.py` dùng `configs/graphrag.yaml`, đầu ra SNA, corpus/cache được cấp quyền và bản sao file 43 câu đã khóa trong thư mục output mới. Các tham số `--g0` và `--g2` là tên CLI tương thích cho cặp input. Xác minh hash tham chiếu trước khi chạy. Giữ kết quả cũ và dùng thư mục mới ở mọi lần tái lập.

## Tích hợp ứng dụng và dữ liệu mở rộng

Ứng dụng demo dùng Knowledge Graph chính thức cùng các artifact đã kiểm chứng. Bản mở rộng Wikipedia có manifest riêng với 1.339 nút, 3.488 cạnh ứng viên và 9 loại quan hệ. Các kết quả extraction độc lập giữ trạng thái PARTIAL. [Biên bản tích hợp](INTEGRATION_REPORT.md)

The contributor's separate full Atlas preview is reported at 36,693 nodes and 60,584 candidate or inferred relationships. The official counts and quality measurements above apply to the frozen Knowledge Graph. [Handover inventory](docs/ATLAS_FULL_SNAPSHOT_HANDOVER.md)

The Wikipedia-only integration trial is a pipeline check. It does not supply a replacement for the current Knowledge Graph metrics. [Trial scope and intake](docs/ATLAS_FULL_SNAPSHOT_HANDOVER.md)

The full Atlas archive has now been received and verified. Private in-memory reconciliation passed schema checks. The exact producer parent preview and authorization for persistent derived outputs remain pending. The integration diagnostic describes the initial reconciliation. [Full archive reconciliation](INTEGRATION_REPORT.md#full-atlas-archive-received)

The corrected, in-memory Atlas candidate has **36,797 nodes and 54,191 candidate edges**. Its working music-credit projection has **2,344 artist pairs and 771 isolates**, compared with **306 pairs and 1,018 isolates** in the previous integration trial and **2,658 pairs and 740 isolates** in the original Atlas projection. The candidate strict projection has **280 pairs**. On the same 43 historical questions, deterministic QA scored **52.92% F1** after correction, compared with **60.29%** in the previous trial and **65.32%** on the official historical run. These are conditional candidate measurements. The published graph quality estimates apply to the frozen Knowledge Graph. [Corrected aggregate results](reports/integration/atlas_credit_correction/)

The corrected working music-credit network has a 340-artist largest component and maximum k-core of 20. Its degree-preserving small-world sigma is **2.614** (95% bootstrap interval 2.602–2.625), versus **1.299** on the frozen network. M0–M6 and seven ablations each completed all 43 questions. M6 answer F1 is **52.92%** versus **67.65%** on the frozen graph. Removing multi-hop retrieval reduces candidate F1 to **34.70%**. The benchmark still uses the historical reference answers. [Small-world results](reports/integration/atlas_credit_correction/small_world.csv) · [GraphRAG and ablation comparison](reports/integration/atlas_credit_correction/qa_historical_comparison.csv)

### Phạm vi và chất lượng đồ thị mở rộng

Đồ thị mở rộng có **36.797 nút** (1.126 Artist, 29.565 Song, 5.849 Album hoặc stage, 10 Competition, 84 Collective, 108 Genre và 55 Organization). Có **54.191 cạnh ứng viên working**, gồm **45.547 strict** và **8.644 chỉ thuộc working**. Có **17 loại quan hệ** và **6.997 assertion discovery** giữ ngoài số cạnh working. [Thống kê](reports/consolidation/dataset_statistics.csv) · [Manifest](reports/consolidation/expanded_manifest.json)

| Mẫu ngẫu nhiên | Correct | Incorrect | Uncertain | Tỷ lệ xác nhận | Wilson 95% CI |
|---|---:|---:|---:|---:|---:|
| Edge Precision · working | 199 | 0 | 1 | **99,50%** | 97,22–99,91% |
| Edge Precision · strict | 163 | 0 | 1 | **99,39%** | 96,63–99,89% |
| Cạnh chỉ thuộc working | 36 | 0 | 0 | **100,00%** | 90,36–100,00% |
| Entity Accuracy | 99 | 0 | 1 | **99,00%** | 94,55–99,82% |

Seed 20261216 khóa 200 cạnh và 100 thực thể của đúng ứng viên đã chạy SNA và GraphRAG. Chấm hỗ trợ AI bằng dữ liệu catalog truy vấn theo ID và revision Wikipedia của mẫu. Kiểm tra tên, ID, loại, chiều và vai trò khi nguồn hiển thị đủ dữ kiện. Ca chưa xác minh được nằm trong Uncertain và tính vào mẫu số. Lần đầu xác nhận 169/200 cạnh. Lượt tiếp theo mở lại đúng 31 cạnh Uncertain và xác nhận thêm 30, gồm toàn bộ 20 PERFORMED và 6 HAS_GENRE. Với credit catalog, đối chiếu bản ghi và ID nghệ sĩ qua crosswalk Atlas đã kiểm chứng. Với Wikipedia, kiểm tra revision, mục thể loại và ô của bảng gốc. Một RELEASED vẫn Uncertain do chưa gắn được chính xác nghệ sĩ với credit phát hành. Mẫu phân tầng 100 cạnh dùng chẩn đoán và giữ nguyên kết quả. Các khoảng tin cậy phản ánh sai số lấy mẫu theo quy trình hỗ trợ AI. [CSV chất lượng](reports/consolidation/expanded_followup/quality_metrics.csv) · [31 quyết định](reports/consolidation/expanded_followup/expanded_edge_recheck.csv) · [Hình](reports/consolidation/expanded_followup/quality_comparison.pdf)

### Nghiệm thu kỹ thuật và giới hạn

- Neo4j lưu tập con nguồn mở **1.445 nút, 3.867 cạnh và 14 loại quan hệ**, tăng từ tập con mở rộng trước đó (1.063 nút, 1.799 cạnh, 10 loại). Phiên đọc Cypher độc lập so khớp toàn bộ hàng và kiểm tra **2 hop**. Còn **35.352 nút, 50.324 cạnh và 3 loại quan hệ** ngoài namespace đã xác minh. Bản chiếu chỉ giữ các assertion có provenance được phép lưu và dùng ID riêng. Chính sách của catalog chưa thiết lập quyền lưu toàn bộ. [Biên bản Neo4j](reports/consolidation/expanded_followup/neo4j_readback.json)
- Demo có hai phạm vi. Chế độ nghiên cứu cục bộ xác minh digest rồi nạp đồ thị mở rộng vào bộ nhớ. Dashboard, Artist 360, Search, Explorer, PageRank, cộng đồng, k-core và GraphRAG dùng cùng snapshot, với phép chiếu credit chung cho phân tích trực tuyến. Qwen chạy tại chỗ và phản hồi sinh trong chế độ này không đưa vào cache trên đĩa. [Biên bản demo](reports/consolidation/expanded_followup/browser_smoke.json)
- Các mục tiêu NER, EL và RE exact-span vẫn chưa đạt. Benchmark GraphRAG có 43 câu tham chiếu lịch sử. Bản preview cha Atlas và quyền lưu toàn bộ catalog còn thiếu. [Tái lập](docs/REPRODUCIBILITY.md) · [Acceptance matrix](reports/consolidation/expanded_followup/acceptance_matrix.csv)
