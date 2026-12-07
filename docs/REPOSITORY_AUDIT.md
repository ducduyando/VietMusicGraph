# Repository audit

The audit covered all 210 baseline tracked paths and 115 Python files, two Git commits and tracked configuration, fixture, report and query artifacts. It extracted 860 unique per-file static import relationships. No staged or untracked contributor changes were present before the branch was created. Git ignored a local modernize runtime directory. Its contents were outside the migration and were not executed. The checkout contained no notebooks or real graph payloads, and no repository-level agent instructions.

The inventory records public top-level definitions, static import dependencies and reverse links, script/test dependents, recognizable data paths and migration decisions. A static import marks a reference and does not establish current live use. Markdown and external data references were audited using the historical README and reports. [File inventory](../reports/refactor/file_inventory.csv) · [Dependency inventory](../reports/refactor/dependency_inventory.csv) · [Retention decisions](../reports/refactor/retention_decisions.csv).

| Generation | Audited behavior and decision |
| --- | --- |
| V4 | Edge-driven expansion capped the network. Preserve the atomic checkpoint approach and retire its snapshot-dependent queue. |
| V5 | Artist-first queue, source consumption receipts and indexed records provide the replay input. Preserve recorded truncation flags when available. |
| V6 | Role priors, producer-rooted discovery and competition parsing. Preserve season parsing and evidence/role registries. Defer the producer-specific exploration pipeline. |
| V6.1 | Separates catalog links from semantic edges. Port that policy to the canonical schema. |
| V6.1-R | Exact-recording review discipline and conservative recovery. Preserve manual evidence inputs and require review metadata for human verification. |
| V6.2 | Wikidata role lookup and program queue. Preserve bounded Wikimedia source adapters. Defer the role-pilot orchestration and new verification policy. |
| V6.2b | Supplementary MusicBrainz and Apple storefront pilots. Keep their history and defer the integrations pending source-by-source evaluation. |
| Fresh Rebuild V1 | Source-record replay, six-node schema and artist-first staged BFS. Use as the canonical foundation and record its published G0 evidence. |
| V1.1 | Exact-ID album recovery and audit for missing and incomplete tracklists. Keep the collection registry and reusable recovery logic. |
| V1.2 | Relationship and competition team reconciliation. Keep the backfill and explicit table parsing. |
| V1.3 | Partial, evidenced albums and season-qualified team captions. Keep both repairs and their regression tests. |
| V1.4 | Depth gate, reviewed priority IDs, VN/US fallback and source-bounded competition parsing. Keep the implementations with stricter cross-source identity linking. |

The original test command ran on Python 3.12 under Windows. Windows file locking incompatibility, UTF-8 assumptions and missing private checkpoint inputs account for the major failure classes. Test outputs and unresolved checks are recorded separately. [Test results](../reports/refactor/test_results.json).

Existing JSON/CSV receipts and a paper archive remain recoverable for manual review from Git history. Some legacy reports include operational metadata, source-derived records or binary assets with unclear publication rights. Narrative research reports and scoped Cypher examples remain in the new tree. The historical private preview server, legacy Spotify workflow, and competing schema pipelines are recoverable from the original commit. [Migration map](MIGRATION_MAP.md).
