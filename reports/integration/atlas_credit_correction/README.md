# Atlas recording credit correction

This directory contains aggregate results from the conditional, in-memory comparison. [Integration report](../../../INTEGRATION_REPORT.md)

- `projection_before_after.csv` compares the official Knowledge Graph, original Atlas, previous merge and corrected candidate. The edge column counts graph edges. The collaboration column counts distinct pairs in the artist projection.
- `credit_trace.csv` groups incoming Atlas edges by predicate, attribution method and validation status. Retention is measured before deduplication.
- `missing_pair_reasons.csv` groups original working pairs absent after correction by rejection reasons observed among their supporting edges.
- `new_artist_connectivity.csv` counts added artists with a working collaboration neighbor.
- `topology.csv` and `distributions.csv` cover the working and strict music-credit and direct-artist projections.
- `model_completion.csv` reports progress by GraphRAG method. Use `model_metrics.csv` for the full benchmark when it is present. The matched-subset file is an interim table.
- `experiment_manifest.json` binds the experiments to input and configuration digests. Published CSV hashes normalize line endings to LF.

Run from the repository root with Python 3.11 or later and the project dependencies. Use new output directories for reruns. The source archive and official graph paths must point at verified snapshots available for local research. Ollama must have the configured Qwen model for the model run.

| Output | Entry point |
|---|---|
| Projection counts and credit rejection trace | `scripts/trace_atlas_recording_credits.py BASE ATLAS OUTPUT` |
| Primary topology and distributions | `scripts/measure_atlas_candidate.py BASE ATLAS OUTPUT` |
| Full SNA | `scripts/run_atlas_conditional_experiments.py sna` |
| Deterministic QA and Qwen ablations | `scripts/run_atlas_conditional_experiments.py deterministic` and `model` |
| Full SNA and QA aggregate collection | `scripts/collect_atlas_credit_results.py QA_RUN SNA_RUN OUTPUT` |
| PDF/PNG figure and workbook | `scripts/render_atlas_credit_results.py figure OUTPUT` and `workbook OUTPUT` |

The plots require Matplotlib and the workbook requires openpyxl. The experiment runner takes `--root`, `--baseline`, `--atlas`, and `--output`. Use `--null-workers` to distribute the same seeded SNA null replicates across local processes. Pass the frozen graph's analytics artifact and historical question set using `--analytics` and `--questions` for QA. Use the same candidate inputs for all phases. The deterministic tables and quick topology are aggregate CSVs from their corresponding run directories.
