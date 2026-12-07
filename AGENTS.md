# Working on VietMusicGraph

- Implement the current research phase and connect reusable code to the existing CLI. Keep source adapters under `ingestion/adapters`, normalize in `preprocessing` and keep graph types and evidence validation in `knowledge_graph`.
- Use names that describe responsibilities. Keep historical versions in Git history and link their paths from the migration map. Place configuration under `configs/`, Cypher under `queries/cypher/`, exploration under `notebooks/` and reproducible code under `src/`.
- Use Python 3.11+, UTF-8 and project-relative paths. Run Ruff and the offline unittest suite. Cover changed behaviors with synthetic fixtures. Live API or database checks require explicit configuration and are recorded separately.
- Preserve raw inputs, manual identity locks, aliases and rejections. Treat name similarity as a candidate signal. Require verified source IDs or corroborating evidence before merging across sources.
- Keep catalog links, source-supported candidates, inferred candidates and reviewed edges distinct. Human verification requires a reviewer, date and evidence. Keep source rights and attribution independent of evidence strength.
- Protect working-tree changes and immutable research runs. Use a new run ID for material changes and retain the parent manifest, checksums, config, seed, source references and code revision.
- Keep private datasets, credentials and source payloads out of Git. Check staged paths and diff before committing. Require authorization to publish restricted material. Never force-push, rewrite history, discard contributor work or modify main during research refactors.
- Report measured outcomes, skipped checks and missing artifacts separately. Synthetic results, historical records and mocked database calls cannot establish live performance or scientific findings.
- Future modules require real datasets and metrics before claims of completion. Model configurations enforce at most 9 billion language-model parameters.
