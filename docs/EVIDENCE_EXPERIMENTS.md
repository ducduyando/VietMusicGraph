# Evidence verification experiments

## Full corpus and production GraphRAG

`configs/corpus_model.yaml` pins the installed Qwen2.5-3B Q4_K_M revision and uses the measured candidate-assisted 540-character protocol. The full-corpus run prioritizes explicit credits and then visits every chunk. Batches share the existing prompt cache and use a local lock to coordinate inference with the application. The worker publishes a new extraction summary after each batch and retains individual window checkpoints through interruptions.

```powershell
.\scripts\resume_corpus_extraction.ps1
# After the corpus worker exits, build the consolidated graph and run both QA benchmarks.
.\scripts\complete_corpus_research.ps1
```

To continue individual stages directly:

```powershell
vietmusicgraph research run --config configs/corpus_experiments.yaml --run-id corpus-enrichment-final --task model_extraction --inference-budget 96 --resume
vietmusicgraph research run --config configs/corpus_experiments.yaml --run-id corpus-graphrag-evaluation --task production_graphrag_benchmark --task graphrag_benchmark --resume
```

The consolidated lineage starts at G0, preserves both candidate origin records and revalidates against source text. Give each material change in the extracted input a new graph run ID. The application launcher selects an available consolidated snapshot and uses the pinned model when idle. `-NoModel` starts deterministic QA. Production verbalization lets the model select a presentation for a fixed graph answer, and the pure generation experiment remains separate.

## Gold labels

Use the existing 80-passage queue and keep machine suggestions separate. For a fresh blank export, use the annotation preparation task and distribute only `blind_review.csv` to reviewers. Fill `reviewer`, ISO `review_date` and `decision=reviewed` after exhaustive annotation. Use `ambiguous` or `insufficient` for unresolved passages. `gold_entities` and `gold_relations` are JSON arrays. Use document-relative `start` and `end` offsets, `type` and optional `canonical_id` for entities. Each relation uses `predicate` plus `subject`, `object` and `evidence` span objects. Record `[]` when a reviewed passage contains no entities or relations of the specified kinds. Provide a separate predictions CSV with identical IDs and the same JSON column layout.

```powershell
python scripts/evaluate_gold_annotations.py reviewed.csv predictions.csv gold_metrics.json
```

The new configuration reads the frozen G0, corpus and document splits. It uses a separate result directory and a separate G1/G2 lineage for each run. The older `complete-research-001` artifacts remain a historical comparison. The archive, corpus, snapshots, item-level predictions and model cache remain in the authorized local workspace.

## Authorized recovery and prerequisites

Use a fresh checkout when preparing data from the archive. Git reads the pinned object in `configs/dataset_preparation.yaml` after fetching `main`. The recovery command checks the archive's SHA-256 and size before extracting it.

```powershell
git fetch origin main
python -m pip install -e ".[dev,analytics,visualization,leiden,graphrag,app]"
vietmusicgraph baseline-data recover --config configs/dataset_preparation.yaml --run-id archive-recovery
```

`baseline-data recover` extracts the source archive. To reconstruct a snapshot and a corpus using only records available in that archive, run `vietmusicgraph prepare run --config configs/dataset_preparation.yaml --run-id archive-replay --source recovered` in the fresh checkout. This replay has its own lineage and corpus coverage. The frozen benchmark additionally requires the matching, authorized private workspace artifacts under `data/snapshots/G0`, `data/canonical/corpus`, `data/benchmarks`, and `data/annotations`. The original 85-question QA test set is read from `results/graphrag/benchmark_questions.jsonl`. Read the baseline ID and checksums before attaching any private copy. The pinned E5 setup is documented separately. [Dataset preparation](../reports/dataset_preparation/reproduction_commands.md) · [Embedding setup](../reports/research_execution/reproduction_commands.md).

After the authorized frozen inputs are in place, run `vietmusicgraph inspect data/snapshots/G0` and `vietmusicgraph research run --config configs/evidence_experiments.yaml --run-id evidence-preflight --task preflight`.

Ollama listens locally at `127.0.0.1:11434`. The model comparison checks installed tags, their revision, quantization and parameter count. It runs the baseline and stronger candidates serially. Compare extraction agreement before structure and latency. The separate `configs/throughput_experiments.yaml` configuration tests shorter windows with the faster Qwen2.5 candidates on the 4 GB GPU. [Qwen2.5-3B-Instruct model card](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct) · [Qwen3.5-4B model card](https://huggingface.co/Qwen/Qwen3.5-4B).

## Run and resume

```powershell
vietmusicgraph research run --config configs/evidence_experiments.yaml --run-id grounded-music-evidence --task extraction_protocol_benchmark
vietmusicgraph research run --config configs/evidence_experiments.yaml --run-id grounded-music-evidence --task model_extraction --inference-budget 30 --resume
vietmusicgraph research run --config configs/evidence_experiments.yaml --run-id grounded-music-evidence --task heldout_extraction_benchmark --inference-budget 24 --resume
vietmusicgraph research run --config configs/evidence_experiments.yaml --run-id grounded-music-evidence --task graphrag_benchmark --inference-budget 48 --resume
vietmusicgraph research run --config configs/evidence_experiments.yaml --run-id grounded-music-evidence --task graph_enrichment --task network_projection_sensitivity --task enrichment_qa_benchmark --resume
```

Use `--resume` on the first line if the run already exists. For extraction and QA, the budget limits new attempts per invocation and completed checkpoints are reused. The GraphRAG table compares the same completed question IDs across all methods. A failed generated answer is scored as abstention. The application can serve the deterministic answer when generation fails, and the API labels that mode separately.

Use `--freeze-partial-extraction` with `graph_enrichment` to make an explicit snapshot from the completed window subset. Record that subset's coverage when using its graph results. Keep the frozen snapshot even if later windows finish. Use a new run ID to build another graph lineage from expanded predictions.

To retest amended credit checks on the original retained model outputs without inference, run `vietmusicgraph research run --config configs/credit_replay_experiments.yaml --run-id explicit-credit-verification --task graph_enrichment --task network_projection_sensitivity --task enrichment_qa_benchmark`. The replay verifies the stored window offsets and rebuilds only its own G1/G2 lineage.

The separate throughput run uses Qwen2.5-3B and shorter extraction windows. Its GraphRAG scores are paired within that run on the preselected common questions. Check `throughput_qa_coverage.json` for the completed denominator before comparing methods.

```powershell
vietmusicgraph research run --config configs/throughput_experiments.yaml --run-id verified-corpus-throughput --task model_extraction --inference-budget 32
vietmusicgraph research run --config configs/throughput_experiments.yaml --run-id verified-corpus-throughput --task model_extraction --inference-budget 65 --resume
vietmusicgraph research run --config configs/throughput_experiments.yaml --run-id verified-corpus-throughput --task graph_enrichment --task network_projection_sensitivity --task enrichment_path_challenge --resume
vietmusicgraph research run --config configs/throughput_experiments.yaml --run-id verified-corpus-throughput --task graphrag_benchmark --inference-budget 150 --resume
vietmusicgraph research run --config configs/throughput_experiments.yaml --run-id verified-corpus-throughput --task graphrag_benchmark --inference-budget 135 --resume
```

The additional Vietnamese wording challenge evaluates the deterministic path on frozen references and compares each reworded question with the original. Keep `data/benchmarks/graphrag_language_challenge.jsonl` local. Each object needs `id`, `category` and `question`. For `paraphrase`, `implicit_reference`, `alias`, `multi_relation` and `graph_and_network`, supply the `reference_id` of an answerable frozen test question. For `ambiguous_name` and `unsupported`, omit `reference_id` so the expected behavior is abstention. Review that each rewritten question preserves the original request and add a fresh run ID when editing the challenge. The item-level output is local and the aggregate comparison is published separately.

```powershell
vietmusicgraph research run --config configs/evidence_experiments.yaml --run-id vietnamese-qa-language-challenge --task graphrag_language_challenge
vietmusicgraph research run --config configs/throughput_experiments.yaml --run-id vietnamese-qa-model-planning --task graphrag_model_language_challenge
```

The optional model task compares a constrained SLM plan with deterministic routing on each rewritten question. Both use the same deterministic graph executor. Its planning table reports accepted model plans and deterministic fallbacks separately.

Use `--task annotation_preparation` with a separate run ID for the local review queue. Gold fields are blank and machine suggestions live in a separate file. Positive silver coverage is a diagnostic measure. Independent annotations are required for gold precision, recall and F1.

Projection sensitivity compares song counts, fractional weights of `1/(n-1)` per credit pair, and exclusion of the three largest song cliques. Unweighted hop distances in the first two projections use the same topology. Rank and community calculations use each projection's weights. [Newman, 2001](https://doi.org/10.1103/PhysRevE.64.016132).

The application accepts the improved G2 alongside the original snapshots. It also has a synthetic demo for fresh environments that lack private source artifacts and model weights. [Application setup](../app/README.md) · [Reviewed aggregate results](../reports/research_execution/evidence_quality/).
