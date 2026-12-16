# Independent extraction test

The primary cohort contains 60 passages. Sources were reviewed against the earlier Wikipedia corpus, including searches for overlapping source facts as well as text. The initial 63-passage lock is preserved. A pre-score source-content review identified two source documents with overlapping reported facts. The primary cohort excludes those documents and includes six passages from three additional sources. Model settings and metric definitions are identical across both locks.

References were annotated from source paragraphs, with entity types, exact literal spans, alias clusters and directed relations. The existing reference compiler maps exact, unambiguous aliases into the fixed catalogue and marks other spans unresolved. The lock pins the annotations, windows, reference, catalogue, configuration and span checkpoint before evaluation. Source texts, per-passage annotations, predictions and response cache reside in the private run directory. The references were prepared with AI assistance. Individual author adjudication is pending.

The test compares the configured production hybrid, iter06, and the Artist/Song span reranker at a threshold of 0.25 with iter06 linking and relations. Qwen2.5-3B runs at the pinned local revision. External news windows are evaluated without the per-artist article metadata hints used on historical Wikipedia windows. References and predictions use paragraph-relative offsets. Multiple adjacent paragraphs form one window when a relation requires a locally resolvable antecedent.

The primary comparison uses mention-level Micro-F1 for NER, Entity Linking and exact-span end-to-end extraction. An EL true positive requires a correct exact span, type and catalogue ID. A relation true positive requires the correct predicate and exact endpoint spans. Direction is enforced for asymmetric relations. The project scorer also reports identity-cluster scores and oracle endpoints as diagnostics. The support counts describe a purposive benchmark enriched for the four focus relations. They are not estimates of relation frequency across Vietnamese music media.

See [primary lock](test_lock.json), [original lock](initial_test_lock.json) and [overlap audit](source_overlap_audit.json). The locks record 41 negative passages in the primary cohort and 29 positive triples across 19 passages, with support of 5 exclusive writing, 9 joint performance, 11 management and 4 coaching examples.

## Results

| Pipeline | Metric | Precision | Recall | Micro-F1 |
|---|---|---:|---:|---:|
| Production hybrid | NER | 13.36% | 14.89% | 14.08% |
| Production hybrid | Entity Linking | 16.50% | 94.44% | 28.10% |
| Production hybrid | RE exact span | 0.00% | 0.00% | 0.00% |
| iter06 | NER | 78.16% | 57.87% | 66.50% |
| iter06 | Entity Linking | 82.50% | 91.67% | 86.84% |
| iter06 | RE exact span | 71.43% | 17.24% | 27.78% |
| Span reranker 0.25 | NER | 78.16% | 57.87% | 66.50% |
| Span reranker 0.25 | Entity Linking | 82.50% | 91.67% | 86.84% |
| Span reranker 0.25 | RE exact span | 71.43% | 17.24% | 27.78% |

The span reranker and iter06 tied across all three primary metrics. The protocol requires strict thresholds above 80%, 90% and 70%, respectively. All three criteria remain unmet and extraction remains open.

Oracle endpoints raised exact-span RE F1 to 43.24% for iter06 and the selected pipeline (8 true positives, 0 false positives, 21 missed). Production had 0% exact-span RE both end-to-end and with oracle endpoints. The selected pipeline recovered exact entities for 7 of 44 Song mentions and 103 of 129 Artist mentions. Of its 24 missed exact relations, 17 lacked at least one exact predicted endpoint and seven had both endpoints but missed the relation or direction. Management had zero exact hits end-to-end and one of 11 with oracle endpoints. Coaching had zero hits end-to-end and with oracle endpoints.

The local run attempted all 60 passages. One response remained malformed after the existing retry and took the production rule fallback. All three pipelines retained the same 60 passages in their denominators. See the [inference receipt](inference_receipt.json) and [runner amendment](model_output_amendment.json). The [original cohort results](initial_cohort_metrics.csv) are available for transparency. Acceptance uses the pre-score 60-passage cohort.

A subsequent validation-only comparison reused the development-trained lexical BIO model and admitted Song spans only. The best of the three added-Song configurations scored 78.57% NER, 89.91% EL and 90.91% exact-span RE, compared with 80.21%, 90.17% and 90.91% for the span-only arm. It was not promoted. The next changed method requires its own independent prospectively locked test. [Validation-only metrics](followup_song_validation.csv)

[CSV](test_metrics.csv) | [Excel](independent_extraction_test.xlsx) | [Figure](independent_extraction_test.pdf) | [Entity errors](entity_errors.csv) | [Relation errors](relation_errors.csv) | [Acceptance checks](decision.csv)
