# Research progress: NER, EL and RE improvement

Run ID: `extraction-improvement-20261216`. Parent freeze: `62a8c31` (tag `vietmusicgraph-final-project-freeze-20261216`).
Worktree: `E:/VietMusicGraph-extraction`, branch `research/extraction-continued`.
Private run directory: `E:/VietMusicGraph/results/extraction-improvement-20261216` (not in Git).

The official Knowledge Graph, SNA, GraphRAG, ablations, Neo4j, backend and frontend are out of scope and unchanged.

## Recovered state from the previous agent

- The previous round `results/continued-extraction-20261216` finished for Qwen2.5-3B and Qwen3.5-4B but was not published.
  RE validation F1 was 0% for every arm on 8 validation passages with 6 relations; its 10-passage test was too small to select a method.
  Its scripts are kept as `scripts/continue_career_extraction.py` and `scripts/compare_career_4b.py`.
- The main checkout `E:/VietMusicGraph` still has the user's untracked frontend and figure files. They were not touched.

## Stage 1: document-split benchmark (complete)

| Split | Source | Documents | Passages | Mentions | Focus relations |
|---|---|---:|---:|---:|---:|
| Development | Existing 100-passage reference | 56 (+21 used earlier) | 100 | 955 | 47 focus, of which 37 PERFORMED_WITH |
| Validation | Unused documents, seed 20261216 | 28 | 59 | 718 | 27 (PERFORMED_WITH 21, COACHED_BY 4, MANAGED_BY 2) |
| Test | Unused documents, seed 20261216 | 27 | 64 | 766 | 26 (PERFORMED_WITH 15, MANAGED_BY 7, COACHED_BY 4) |

- The whole corpus has about five genuine WROTE_EXCLUSIVELY_FOR statements, all in development documents, so validation and test have no positive for that relation.
- Validation and test labels are AI-assisted references written from the raw text before any system output on those splits, following
  `docs/extraction_annotation_guidelines.md`. Author confirmation is pending.
- Locks: `benchmark/split_manifest.json`, `benchmark/validation_reference.lock.json`, `benchmark/test_reference.lock.json`.

Resume commands (from the worktree):

```powershell
$R="E:/VietMusicGraph/results/extraction-improvement-20261216"
$T="E:/VietMusicGraph-topic/results"
$env:PYTHONPATH="src"
E:/VietMusicGraph/.venv/Scripts/python.exe scripts/build_extraction_benchmark.py --windows $T/career-relations-expanded-history/topic_extraction_windows.jsonl --development-samples $T/career-gold-annotation/ner_re_annotation.csv --heldout-reference $T/career-heldout-evaluation/codex_reference.csv --previous-test E:/VietMusicGraph/results/final-pair-freeze-20261216/reference.csv --previous-test E:/VietMusicGraph/results/continued-extraction-20261216/independent_reference.csv --output $R/benchmark
E:/VietMusicGraph/.venv/Scripts/python.exe scripts/compile_extraction_reference.py --windows $R/benchmark/validation_windows.jsonl --annotations $R/benchmark/annotations_validation.txt --catalogue $T/career-relations-expanded-history/snapshots/G2/preview.json --split validation --output $R/benchmark/validation_reference.csv
```

## Pre-registered metrics

- NER: exact span and type, micro P/R/F1 over all seven types.
- EL: exact span, type and catalogue ID over gold mentions with a catalogue link.
- RE primary: entity-level micro P/R/F1 on the four focus relations. A predicted endpoint maps to a gold identity cluster
  when its span overlaps a gold mention of that cluster, otherwise to its normalized surface. Symmetric relations are unordered.
- RE secondary: the legacy mention-level score, and RE with oracle gold entities.
- Selection uses validation only. The test split is scored once per locked method.

## Next step

Stage 2: build the end-to-end pipeline on development, score baselines and candidates on validation.

## Generalization follow-up — 2026-12-16

Parent revision: `8ab63ab`, method `iter06`. The 64-passage test is historical. New methods below used development for fitting and validation for comparison. No independent test has been scored. Exact endpoint span and relation direction govern the RE target in this follow-up.

| Validation variant | NER Micro-F1 | EL Micro-F1 | RE exact-span Micro-F1 |
|---|---:|---:|---:|
| iter06 | 80.15% | 89.86% | 90.91% |
| Learned Artist/Song span reranker, threshold 0.25 | 80.21% | 90.17% | 90.91% |
| Lexical BIO, additive, threshold 0.70 | 78.23% | 89.34% | 94.55% |
| Supervised pair classifier, additive | — | — | 90.91% |
| Supervised pair classifier, replacement | — | — | 0.00% |

Historical test diagnostics use iter06 predictions only. Among 766 reference mentions, 174/213 development-seen surfaces and 260/553 unseen surfaces were recognized at exact boundaries. Artist had 225/385 exact hits and 31 same-type overlap misses. Song had 99/191 exact hits and 51 same-type overlap misses. Long windows (500 or more characters) had 396/703 hits versus 38/63 on shorter windows. Differences are descriptive and document mix may confound them.

Historical EL oracle mentions included 215 reference links. Exact typed candidate retrieval covered 205, and fuzzy retrieval added one. The existing linker returned the correct identity for 207 of the 215 gold-linked mentions in the separate oracle diagnostic. The fuzzy candidate experiment did not change graph identities.

The existing 132 source documents are assigned to development, validation, the historical test, or prior-use exclusions. A new independent test requires other source documents and reference annotations. The supervised pair comparison lacks development positives for exclusive writing under the current references. Its replacement and additive results do not support promotion.

Checkpoints and cached source/annotation inputs are local. Aggregate scores are suitable for reporting with their split and protocol labels. PhoBERT-base-v2 access returned HTTP 401 from its gated model repository. XLM-R run status is tracked separately below.

### Follow-up runs and evidence

- Added three positive development pairs for `WROTE_EXCLUSIVELY_FOR` from two cached Wikipedia revisions. The offset manifest pins each text hash and source revision. The reference files, terminology and historical metrics remain intact. The Tăng Phúc case has direct corroboration from [Thanh Niên](https://thanhnien.vn/tang-phuc-ket-hop-vuong-anh-tu-trong-mv-moi-1851521361.htm). Coverage for the two Phan Đinh Tùng pairs is a scoped album statement from the archived passage, with [external corroboration for the composition credits](https://thegioidienanh.vn/ky-niem-5-nam-ngay-cuoi-phan-dinh-tung-lam-album-nhac-tre-tang-vo-11422.html). The pairs have not received individual human review.
- The RE training pool was 2,944 negatives and 49 positives after supplementation: 37 collaboration, 7 coaching, 2 management and 3 exclusive writing. Both one-stage and two-stage replacement predicted no positives even with oracle endpoints at the evaluated thresholds. Adding either classifier to iter06 left validation exact RE at 90.91% (25 true positives, 3 false positives, 2 misses). This supports retaining the previous pair method for now. Validation has no exclusive-writing positive.
- XLM-R frozen embeddings plus the unweighted token head matched iter06 when added to it; replacement lost Artist and Song coverage. Standardizing the frozen features and balancing classes raised false positives. At additive threshold 0.70 it scored 63.43% NER, 89.08% EL and 87.72% exact RE. Both heads reached their optimization limit, so these evaluations describe the tested configurations.
- Historical independent benchmark on 64 passages: NER 63.36%, EL 80.50%, exact-span RE 68.18%. All three requested thresholds still lack independent confirmation. The new runs do not modify the official extraction scores.
- Research split protocol for the next evaluation: hold out whole source documents and exclude duplicates and near-duplicate accounts of the same source event. Record spans, identities, directed relations and evidence, covering all four relation groups plus valid negative pairs. Keep annotation and adjudication separate from candidate-model predictions. Select on development and validation, pin code, model, config and annotation hashes, then score the new test once.

The follow-up XLM-R run tokenized complete passages using native offset mappings. With the unweighted head it again matched iter06 in additive mode. The frozen encoder experiments provide no evidence of improvement on validation, and the encoder itself was not fine-tuned.

## New-source benchmark and XLM-R fine-tuning

Resumed from commit `105f258` on `research/extraction-continued`, using the local Artist/Song span checkpoint and prior source lock. The public metadata queue contains 20 leads; 18 bodies were retrieved into the private research cache, including one Vietnamese Wikipedia article. Two Wikipedia leads failed retrieval. The staging script indexes five-gram overlap against the historical windows and keeps event review pending. For example, the KIM roster article shares 14 five-grams with a historical window and needs review for repeat roster facts. Source groups are search strata and carry no gold labels. The queue is not yet a locked independent test.

Fine-tuned the last XLM-R encoder block plus a BIO head on the 100 development passages. Training loss fell from 1.0322 to 0.8893 across three epochs. The additives tied the span-only arm on validation at NER 80.21%, EL 90.17%, and exact-span RE 90.91%, with 246 of 343 unseen Artist/Song mentions recovered at exact spans. The joint validation score does not justify adding this fine-tuned block. A continuation from its validation checkpoint is evaluating a lower outside-tag weight.

Compared weighted cross-entropy and focal loss (gamma 2) for directed schema-filtered pairs. Both focused on model-mined hard negatives after two warm-up epochs. Both replacements had exact-span F1 of 0% on predicted and oracle endpoints at every tested threshold. Both additive arms tied iter06 at 90.91%. The fit used the original three supplemental exclusive-writing pairs, and coverage is still sparse. No new test score was generated.

Private caches and model checkpoints were kept off Git. The aggregate results and source URL queue are in `reports/research_execution/extraction_generalization/20261216_followup/`.

### Checkpoint continuation and development-only evidence

Resumed the XLM-R layer and head weights, restarted the optimizer, lowered the outside-tag weight to 0.25 and trained for two more epochs. Thresholds 0.30 through 0.85 all tied span-only on validation, including 246/343 unseen Artist/Song exact hits. Keep the 0.25 span reranker with the iter06 linker and relation stage as the validation candidate. The fine-tuned variants gained no validation benefit over that candidate.

Moved two news events to development only. Thanh Nien reports the composition commissioned for Phuong Mai; [People's Army Newspaper](https://www.qdnd.vn/van-hoa/doi-song/ca-si-phuong-mai-nhan-gui-yeu-thuong-qua-loi-yeu-cho-con-1061187) independently identifies the composer and performer. The second article covers Dear, Memory; [Voice of Vietnam](https://vov.gov.vn/ha-anh-tuan-trinh-lang-ca-khuc-do-huyen-thoai-duong-cam-yiruma-sang-tac-dtnew-1068733) identifies Yiruma as composer. Both cases are scoped to the documented works. Added two directed positive pairs by exact offsets and ran focal loss with hard-negative mining again. The validation outcomes remained unchanged. Exclude both events and their alternate accounts from the independent test.

The source queue now distinguishes the development-only events, the article withheld for suspected repeat roster facts, and failed fetches. Fifteen documents still need event adjudication and complete reference labels. Frozen graphs, downstream experiments and application code are outside the research commits. The independent benchmark remains unscored.

## Independent benchmark execution

Reviewed all 15 queued source candidates and six additional leads. Compiled exact-span annotations before extraction inference. The initial lock contains 63 passages. The text and source-event review then identified two documents with overlapping historical facts before any predictions or scores were examined. The source-screened primary lock excludes both documents and adds six pre-annotated passages from three new sources. It contains 60 passages across 19 documents, including 41 negative passages and 29 annotated relations across the four focus groups. Source and checkpoint hashes are preserved in the benchmark directory. The two cohorts use the same frozen catalogue, production Qwen2.5-3B revision and scoring policy. Author adjudication of the new reference is pending.

The preselected method uses the existing Artist/Song span checkpoint at 0.25 with iter06 linking and relation extraction. No additional model training or validation tuning was run during benchmark execution.

### Independent test result

On the source-screened 60-passage cohort, the selected pipeline tied iter06 at 66.50% NER, 86.84% EL and 27.78% end-to-end exact-span RE Micro-F1. Production hybrid scored 14.08%, 28.10% and 0.00%, respectively. Oracle exact-span relation F1 was 43.24% for iter06 and the selected method. All three target criteria remain unmet, so extraction research remains open. One malformed model response was retained under the production fallback after the normal retry. The runner amendment and receipts document it.

The same artist/song reranker and iter06 checkpoint remain available locally. NER recovered 7/44 song mentions at exact spans. Seventeen of 24 missed relation triples lacked an exact endpoint, and the remaining seven had both endpoints available. The separate Song-only BIO ablation used the historical development checkpoint and validation exclusively. Its best arm lowered NER and EL by 1.64 and 0.26 percentage points without changing RE, so it was not promoted. The 60-passage evaluation is now a fixed historical result for any further selection.

[Independent test results, source audit, workbook and figure](reports/research_execution/extraction_independent/20261216/README.md)

## Atlas full-snapshot integration preparation

Implemented the integrate-atlas CLI for checksum-bound directory and archive intake, conservative identity matching, evidence retention, discovery partitioning and locked quality sample export. Tested directory and ZIP inputs against the Wikipedia projection. The private trial produced 6,567 nodes, 7,728 edges and 17 predicates. Full-run quality review, workbook, downstream experiments, authorized Neo4j projection and frontend activation await the full vmg-v2-002 inputs. The original Knowledge Graph and frozen experiment results remain active. [Command and handover contract](docs/ATLAS_FULL_SNAPSHOT_HANDOVER.md)

Full Atlas snapshot received at b357b6c. Verified the archive, embedded parent manifest, and curated identity configuration. Full graph reconciliation ran in memory and preserved every official edge key. The exact producer parent preview and documented permissions for persistent derivatives are required before the full candidate can be exported. [Aggregate and remaining inputs](INTEGRATION_REPORT.md#full-atlas-archive-received)

## Atlas in-memory experiments

Deterministic QA, primary topology/centrality comparisons, quality sample lock, workbook, comparison charts and frontend aggregate comparison are available. Full model and full projection SNA jobs were launched with their original parameters. Aggregate checkpoints allow model continuation without keeping raw generated answers.
