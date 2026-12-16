# Full Atlas snapshot handover

## Evidence

The contributor report on atlas-enhancements at 5c80f5a records the full counts. The published Wikipedia manifest independently pins a source preview SHA-256 of 99f163a559015f534015ce9c914610fd24032df575744964db0015f92e0b01a8 at the time of export. Use the producer manifest and revision to identify the delivered build. The Wikipedia manifest itself reports a smaller projection. [Report](VietMusicGraph-V2.html) / [Export manifest](../data/exports/vmg-v2-wikipedia/manifest.json)

The Aura adapter reads a matching run ID and dataset hash. The import script projects Wikipedia records and calls the storage gate before writing. The report shows an Aura readback of 1,339 nodes and 3,488 edges, with dataset hash prefix 4e7a8d148c2f83e7. The V2 import receipt was absent from the checked locations, and this integration has no live V2 Aura configuration. Historical receipts in the durable archive identify other runs. [Import script](../scripts/import_atlas_wiki.py) / [Adapter](../app/backend/neo4j_view.py)

## Transfer inventory

| Priority | Files or directories | Purpose |
|---|---|---|
| Required | Entire data/runs/vmg-v2-002 directory, including manifest.json, preview.json, nodes.csv, edges.csv, metrics.json and every manifest-listed sidecar | Verify checksums, reconstruct the exact graph and keep evidence at record level. |
| Required for reconciliation | discovery_audit.json, parent data/runs/local-v1.4/manifest.json and preview.json, the exact producer commit, identity mapping and manual alias, merge and rejection decisions | Recover inherited records, preserve identity locks and tell old facts from new observations. |
| Required for handling restrictions | Source and field-level permissions stating who can access, process, persist or redistribute each portion | Keep pending iTunes fields in the environment authorized for them. |
| If available | Sanitized data/runs/vmg-v2-002/import_receipt.json and results/vmg-v2-002-network including analysis_manifest.json and analysis_summary.json | Verify the Wikipedia-only readback and establish the contributor's network comparison. Reuse derived artifacts only when their inputs match. |
| Only if needed and permitted | The original data/v2 cache files inventoried by discovery_audit.json, including all.json, pages*, match*, tracks* and wave* | Recover provenance absent from the snapshot or verify a disputed identity and recording credit without recrawling. |

Use an authorized private transfer. Keep credentials and raw source payloads outside Git. If the full catalog cannot be transferred, run reconciliation and evaluation on the contributor's authorized machine, then transfer the permitted derivatives and aggregate receipts.

## Integration checks after receipt

Verify every manifest checksum and count the records independently. Stage a new immutable run with both parent manifests and a record-level crosswalk. Resolve IDs by source identifiers and scoped evidence, while preserving uncertain aliases as candidates. Apply the existing semantic correction and check each producer-specific attribution method against direct recording, stage or other evidence. Catalogue presence and weak inference belong outside the semantic edge count. Apply source rights per field and relationship before persistence.

Only after this gate, compute the merged node, semantic edge and predicate counts. Draw a new locked quality sample and measure edge and entity accuracy. Compare against the old snapshot and rerun affected SNA, GraphRAG and ablation configurations in separate directories. Update the application default only after the new graph, analytics and evidence API verify against matching manifests. [Semantic correction workflow](../src/vietmusicgraph/workflows/semantic_correction.py)

## Run the candidate integration

Run from the checkout with the installed VietMusicGraph CLI. The output name becomes the new run ID. Choose a fresh directory in the authorized research workspace.

    python -m vietmusicgraph.cli integrate-atlas --baseline PATH/TO/OFFICIAL --atlas PATH/TO/VMG-V2-002.zip --parent PATH/TO/LOCAL-V1.4 --identities PATH/TO/IDENTITY-REVIEWS.json --authorization PATH/TO/PRIVATE-AUTHORIZATION.json --output PATH/TO/NEW-CANDIDATE --revision COMMIT

The Atlas argument also accepts a directory or tar archive. An archive must contain one snapshot manifest. The full-run gate verifies the reported entity counts, parent checksum and discovery sidecar. The identity review JSON maps Atlas IDs to an object with target (the baseline ID), reviewer, reviewed_at and evidence. Use an empty object only if no manual identity overrides apply. Contradictory identity signals stop the run for adjudication. Names alone never merge entities.

The authorization JSON must record purpose (private_research_snapshot), atlas_preview_sha256, baseline_preview_sha256, identities_sha256 for full runs, reference, reviewed_by and field_scope. The authorization must cover the source fields actually present, their transfer into this environment, and private derived snapshots and samples. Keep this document with the private run. This command does not grant source rights or authorize Neo4j storage. Preserve all edge evidence rights and use the separately gated Neo4j workflow for an eligible projection.

The output includes CSV/JSON graph files, manifests, identity crosswalk, separated discovery records, and a sample lock for the simple random and stratified review CSVs. Use the simple random sample for overall quality and stratified rows for diagnostics. The original graph and its measurements remain available for comparison. This command stages a candidate for evaluation. Activation and downstream experiments require a separate quality decision.

## Executed Wikipedia trial

Both directory and ZIP inputs were exercised with --wikipedia-trial. The ZIP run produced 6,567 nodes and 7,728 edges across 17 predicates. There were 4,240 baseline-only edges, 1,184 edges with evidence in both inputs, and 2,304 Atlas-only edges. The inherited graph includes 220 edges marked inferred_candidate. The Wikipedia trial added no discovery rows. These counts describe a private trial, with no new precision or entity accuracy estimate. The locked sample has 200 edges and 100 entities plus separate stratified review CSVs.
