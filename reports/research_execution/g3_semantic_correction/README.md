# G3 semantic correction and acceptance

G3-semantic-corrected is a local candidate derived from the checksum-verified official G2. The build preserves the parent manifest, code revision, direct-credit registry checksum, and per-edge disposition. The existing G0, G1, G2 and research results remain as published.

| Metric | G2 | G3 |
|---|---:|---:|
| Nodes | 5,771 | 5,771 |
| Semantic-frame relationships | 10,083 | 5,424 |
| Instantiated semantic-frame predicates | 17 | 17 |
| Role links in separate discovery export | 0 in this comparison | 4,659 |
| Nodes incident to an edge in the semantic frame | 5,771 | 3,786 |
| PERFORMED | 4,733 | 302 |
| PRODUCED | 230 | 2 |

All 4,661 default-role assertions went through the disposition rule. The build moved 4,431 PERFORMED and 228 PRODUCED assertions to catalog discovery, retaining the original records and sources. The two retained PRODUCED relations have track-level credits, matched by title, release and duration. They remain source-supported candidates and both have evidence with pending storage rights. [DROWNING](https://www.qobuz.com/ch-fr/album/beat-taast-vol2-touliver/cf4pk8fsrfawb) · [Ta (Tổng Cóc)](https://www.qobuz.com/gb-en/album/de-men-cuoc-phieu-luu-toi-xom-lay-loi-original-motion-picture-soundtrack-masew/gkx7t23xrjnrc)

The structural check found matching track and collection IDs in 2,518 Apple CONTAINS edges, matching artist and collection IDs in all 331 RELEASED edges, and matching track IDs in all 220 title-parser FEATURED_ON edges. A matching FEATURED_ON track ID alone does not confirm the featured artist. Exact release, version, role and title support were checked on the evidence sample. G3 recorded zero duplicate supported external-ID occurrences under the snapshot validator. The build did not merge identities. The CONTAINS population includes 177 Wikipedia-derived edges; sampled items use the same locked source checks as the other predicates.

## Independent quality sample

Seed 391472 was applied to sorted IDs before scoring. The pre-verification lock SHA-256 is `a08f9ea80c52ce8ebbc1a3f7862e7784642bd6089dc2c9c86db68413fd05aea1`. Samples were newly drawn from G3. Cache reuse was limited to source responses. The 200 random edges and 100 random entities are the global evaluation cohorts. Separate relation and source strata made 186 supplementary edge assignments. Across cohorts there were 374 distinct edge IDs. The stratified rows provide diagnostics and do not contribute to the global estimate.

| Scope | Correct | Incorrect | Uncertain | Confirmed score | Wilson 95% CI |
|---|---:|---:|---:|---:|---:|
| Edge precision, all / working | 152 | 0 | 48 | 76.00% | 69.63–81.39% |
| Edge precision, strict | 148 | 0 | 47 | 75.90% | 69.43–81.36% |
| Entity accuracy | 79 | 0 | 21 | 79.00% | 70.02–85.83% |

AI-assisted verification confirmed identities through original catalog responses and selected relation statements through the original competition-table revisions, including explicit source cells for roles and directions. The method preserves unresolved cases in the denominator. Some Wikipedia source checks and individual identity or recording alignments remain unresolved. No result is human-verified. The local review workbook includes original URLs, source records and blank reviewer fields for independent adjudication. The public workbook and CSV report only aggregates.

**Acceptance:** G3 meets the size requirements. The quality requirement above 90% has not been demonstrated. G2 remains the official snapshot. The benchmark gates prevented a new SNA run, the 43-question GraphRAG regression and downstream integration. Structural graph counts are descriptive and do not replace those regressions.

## Source rights and Neo4j

The evidence-level precheck found 3,864 semantic edges with pending evidence, including three edges with a mix of pending and attribution-required evidence. All 4,659 discovery edges have pending evidence. The other 1,560 semantic edges pass the evidence-status precheck and require the separate per-source and node-provenance checks before durable storage. No permissions or source rights were upgraded. The actual repository storage gate rejected the complete graph before connection. Local Bolt and the Docker engine were unavailable. There is no Neo4j import or readback result.

An eligible database export requires a rights decision for pending evidence, an explicit registered source policy and authorized node provenance, followed by a G3-aware import. A separate readback session must reconcile the snapshot and per-predicate counts against its manifest. Any permitted subset must carry its own ID and must not be presented as the complete semantic candidate.
