# Migration map

Original branch and commit are `main` at `fdc9040b57fe1f2ef71d8ca1375de4b88c7660cf`. The local research branch is `research/vietmusicgraph-final`. The original artifacts, code, audit reports and registry files in that commit are the migration source. The G0 candidate is the historical `vmg-rebuild-v1-002` report.

| Original files | Canonical location and action |
| --- | --- |
| `bfs_v4.py`, `bfs_v5.py`, `rebuild_v1.py`, orchestration scripts | Use `ingestion/crawler.py` and `ingestion/pipeline.py`. Source replay recognizes the V5 checkpoint format. Graph builder, identity and ID generation live in `knowledge_graph/`. |
| `itunes.py`, `http.py`, `wikipedia.py`, `wiki_adapter.py` | Adapter packages retain bounded retrieval, request throttling and cache behavior. Legacy-schema enrichment routines stay in history. |
| `competition_v6.py`, `rebuild_competition.py`, `competition_v14*.py` | Season parsers, program-specific parsing and graph materialization now connect to the same builder. |
| `collection_recovery.py`, `relationship_reconciliation_v12.py`, `graph_repair_v13.py` | Reusable modules preserve exact ID checks, selected relationship recovery and incomplete tracklists. |
| `models.py`, `graph.py`, `rebuild_import.py`, `preview_import.py` | Central graph schema, typed records, run snapshots and the rights-gated Neo4j writer. Historical first-schema import routes and export formats remain recoverable in Git. |
| `metrics.py`, `evaluation.py` | Structural snapshot metrics and deterministic manual edge review. The original pass threshold of 37/40 is recorded in the evaluator. |
| `config/*` | All 18 exact blobs moved to `configs/`. Historical config is retained for traceability. Active file references are in `configs/pipeline.yaml`. |
| `cypher/*`, research Markdown | Older schema queries and reports are kept in historical subdirectories. Canonical run-scoped queries are in `queries/cypher/snapshot.cypher`. |
| `tests/test_*.py` | Adapter and rebuild behavior moved into unit, integration and regression directories. Tests for retired interfaces stay in the original commit. |
| `src/main.py`, legacy scripts, `requirements.txt` | The installed CLI and `pyproject.toml` are the canonical entry points and dependency declarations. |

The per-path CSV includes the decision and Git recovery source for every audited path. Review source-derived receipts and paper binaries in private before reusing them. For a single file, read its old blob with `git show <baseline-commit>:<old-path>`. Preserve the original export before producing a canonical derivative. [Machine-readable map](../reports/refactor/migration_map.csv).

The superseded Atlas merge tables moved from `reports/integration/atlas_conditional/` to [reports/historical/atlas_initial_merge](../reports/historical/atlas_initial_merge/). Its projection baseline remains an input to the before-and-after trace. Corrected experimental tables retain their original run directory. [Current asset index](../REPORT_ASSET_INDEX.md)
