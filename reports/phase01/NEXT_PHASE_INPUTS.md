# Đầu vào Phase 2

| Artefact cục bộ | Dùng cho |
| --- | --- |
| `data/canonical/corpus/documents.jsonl` | Văn bản, nguồn, revision và hash |
| `data/canonical/corpus/chunks.jsonl` | Đoạn để chạy mô hình và phân tích độ dài |
| `data/canonical/corpus/manifest.json` | Kiểm tra corpus và quan hệ với G0 |
| `data/benchmarks/development_document_ids.json` | Tập phát triển 100 tài liệu |
| `data/benchmarks/test_document_ids.json` | Tập test 25 tài liệu |
| `data/benchmarks/split_manifest.json` | Seed, quy tắc chia và checksum |
| `data/annotations/ner_annotation_candidates.jsonl` | 300 đoạn chờ gán NER |
| `data/annotations/re_annotation_candidates.jsonl` | 300 đoạn chờ gán RE |
| `data/annotations/annotation_guidelines.md` | Quy tắc gán và xử lý mơ hồ |
| `data/snapshots/G0/manifest.json` | Baseline ứng viên cục bộ |
| `data/snapshots/G0/evidence.jsonl` | Bằng chứng theo cạnh |
| `data/annotations/entity_review_sample.csv` | 100 mẫu thực thể cần rà soát |
| `data/annotations/relationship_review_sample.csv` | 200 mẫu cạnh cần rà soát |

Phase 2 có thể dùng tập development để đo khả năng tạo JSON hợp lệ và chi phí inference trên mô hình tối đa 9B tham số. Precision, recall và F1 cần gold annotation. Giữ tập test cố định cho đánh giá cuối. [Hướng dẫn](../../docs/ANNOTATION_GUIDELINES.md)
