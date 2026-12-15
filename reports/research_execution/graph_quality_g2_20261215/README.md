# G2 graph quality audit

Run `graph-quality-g2-20261215` used the frozen `career-relations-full-inference-g2` snapshot. The manifest checksums matched. Seed `20261215` and the sample were locked before source checks. The SHA-256 of the original sample list is `efaa33db5b1595b80555bfdfe65fa132224fcdc5a1fb4c63db4d24d0e9f3ec96`.

## Coursework acceptance

| Requirement | Result | Status |
|---|---:|---|
| At least 2,000 nodes | 5,771 | Pass |
| At least 5,000 edges | 10,083 | Pass |
| At least 10 instantiated predicates | 17 | Pass |
| Graph quality above 90% | Entity criterion met. Edge criterion not demonstrated. | Not demonstrated |
| Independent Neo4j counts | Local Bolt unavailable. No matching import receipt located. | Blocked |

## Random samples

| Scope | Correct | Incorrect | Uncertain | Confirmed score | Wilson 95% CI |
|---|---:|---:|---:|---:|---:|
| Entities | 96 | 0 | 4 | 96.00% | 90.16–98.43% |
| All edges / working | 73 | 0 | 127 | 36.50% | 30.14–43.37% |
| Strict edges | 69 | 0 | 33 | 67.65% | 58.07–75.94% |

The score is Correct divided by all sampled items in scope. The CI measures sampling variation in the confirmed proportion. It does not account for source coverage or adjudication error. The all-edge and working rows coincide for this snapshot. Strict eligibility is a policy filter on the original random edge sample. The application exposes the same entity universe under both policies.

The 90% edge criterion was not demonstrated. With 127 unknown outcomes in the working sample, the audit cannot determine whether underlying factual edge precision exceeds 90%. Zero confirmed errors cannot establish zero errors in the snapshot.

## Source checks and stratified diagnostics

AI-assisted verification compared frozen endpoint identities and types with original Apple catalog responses and selected exact Wikipedia revisions. An Apple artist ID or release-credit match alone does not identify who performed or produced a track. Feature credits were checked against explicit featuring notation on the source track and the independently identified artist. A small set of dated Wikipedia passages was checked for the identities, relation and direction stated in context. A successful HTTP response alone was insufficient. Records without independently established identity or predicate were classified as Uncertain.

The exact locked samples comprise 200 random edges, 100 random entities and 212 supplementary edge assignments. The two edge sets total 402 distinct edges. Supplementary strata can overlap. Results for all 17 predicates, six source hosts and two validation statuses are in [metrics.csv](metrics.csv). The 4,881 inferred candidates describe the population, of which the status stratum checked 10 and confirmed 1. The PERFORMED and PRODUCED strata each confirmed 0 of 10 and retained 10 as Uncertain. The FEATURED_ON stratum confirmed 6 of 10 and retained 4 as Uncertain. Stratum estimates are separate and do not feed the graph-wide precision estimate.

Additional source adjudication remains open, especially performance and production credits, original tables, factual notes and identity reconciliation. Individual records were not independently reviewed by a human. The run records evidence, sample IDs and fetched source payloads locally. The public export contains aggregates only.

## Historical records and metric boundaries

Available recovered V1–V1.4 reports and import receipts document earlier graph builds. Earlier preview reports found in the audit explicitly lacked a completed manual precision measurement. Successful legacy import receipts refer to their individual builds. No matching G2 receipt was located. The three size checks use the snapshot export, independent of the unresolved Neo4j check.

NER and RE F1 evaluate extraction against an annotated reference. GraphRAG Answer F1 evaluates answers against a reference set. The present audit evaluates published graph assertions and entity identities on a locked sample. Historical results, the frozen snapshot and the frontend remain as published.
