# Technical consolidation evidence

[Final research summary](../../FINAL_RESEARCH_SUMMARY.md) gives the report figures and status of each graph. [Asset index](../../REPORT_ASSET_INDEX.md) lists the report-ready tables and figures.

- The expanded quality results use 200 random edges and 100 random entities locked by seed and ordered sample digests. A further 100 stratified edges diagnose added relations. Those rows do not contribute to the overall precision estimate.
- The source checker matched catalog IDs, typed endpoints and explicit role fields, plus supported claims at exact Wikipedia revisions. It assigned Uncertain when the available record did not resolve the claim. This was AI-assisted verification. No independent human adjudication was added in this run.
- The edge and entity review CSVs record sample order, verdict and the source family. Restricted row payloads, credentials, raw lookup responses and private Neo4j exports are outside Git. Reconstruct sample IDs in the authorized workspace using the receipt and the evaluation script.
- Expanded SNA and GraphRAG use the identical candidate SHA. The browser loads the verified Knowledge Graph for row-level access and a separate aggregate comparison for the expanded graph.
- The Neo4j receipt represents an independent scoped readback from the local service. Storage permission applies to the stated subset.
- The tag identifies the technical handoff. Expanded precision, full Neo4j import, expanded row-level demo and extraction thresholds remain scoped in the acceptance matrix.
