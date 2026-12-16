# Neo4j local deployment

The deployed primary namespace is `vmg-neo4j-primary-98a269b294c267491022`. It contains **1,445 nodes, 3,867 relationships and 14 types** from the independently licensed projection of the expanded graph. The application verifies the database namespace against the candidate and storage policy digests. Search, graph exploration, analytics and GraphRAG use topology read from Neo4j. Display names and evidence excerpts are joined in memory from the matching local snapshot. The path API executes bounded Cypher when operating on the underlying KG. [Readback and indexes](../reports/neo4j_local/readback.json)

## Start the primary demo

Start the existing local container if needed. Set `NEO4J_USERNAME` and `NEO4J_PASSWORD` in PowerShell from local configuration outside Git.

```powershell
docker start vietmusicgraph-neo4j
$env:VMG_APP_DATA_ROOT = 'E:/VietMusicGraph'
.\app\start.ps1 -Port 8051 -ExpandedAtlas 'E:/VietMusicGraph/results/atlas-handover-b357b6c/vmg-v2-002' -Neo4jReceipt 'reports/neo4j_local/readback.json'
```

Open the [local demo](http://127.0.0.1:8051/). With `-ExpandedAtlas`, the page and API default to the full merged snapshot in memory. To query the licensed Neo4j namespace, select **Neo4j cục bộ** in the scope menu or pass `snapshot=neo4j_primary` to the API. A missing or mismatched database namespace returns an error in Neo4j mode. The launcher binds to loopback and disables request logging for the local research environment.

For the Atlas Luna chatbot, configure `VMG_APP_9ROUTER_BASE_URL=http://127.0.0.1:20128/v1`, `VMG_APP_9ROUTER_MODEL=cx/gpt-6-luna` and the local gateway API key outside Git. In the combined demo, 9Router handles only the licensed Neo4j graph and receives no retrieval context from the local corpus. The expanded in-memory graph uses the local model. The chat identifies Luna only after a verified Luna response. If the provider rejects the request, the pinned local Qwen model can answer from the same graph.

## Import and verify

```powershell
.venv/Scripts/python.exe scripts/import_expanded_neo4j_subset.py --baseline E:/VietMusicGraph/results/G3-semantic-corrected --atlas E:/VietMusicGraph/results/atlas-handover-b357b6c/vmg-v2-002 --experiment reports/integration/atlas_credit_correction/experiment_manifest.json --policy configs/source_rights.yaml --output results/neo4j-primary-reimport
.venv/Scripts/python.exe scripts/smoke_neo4j_primary.py --url http://127.0.0.1:8051 --receipt reports/neo4j_local/readback.json --output results/neo4j-primary-smoke.json
```

The importer writes up to 500 records per UNWIND command inside an atomic transaction. It creates scoped node, receipt and relationship constraints and a scoped node kind index. An independent read transaction verifies every row and a two-hop path before the namespace receipt is published. Use the exact namespace in the receipt for [independent Cypher queries](../queries/cypher/knowledge_graph_subset_readback.cypher).

## What is required for full deployment

The gap is **35,352 nodes and 50,324 relationships**. The absent types are `FEATURED_ON`, `PRODUCED` and `RELEASED`. The largest missing groups are 26,568 `PERFORMED`, 19,954 `CONTAINS`, 2,393 `FEATURED_ON` and 1,059 `HAS_GENRE`. There are 350 additional missing edges across four predicates. The [predicate-by-predicate CSV](../reports/neo4j_local/storage_gap.csv) gives the exact counts.

The local research permission used for in-memory catalog processing does not establish durable Neo4j storage rights. For the remaining records, obtain either a documented grant explicitly covering durable internal storage of these source fields and evidence, or independently licensed evidence linked to the exact graph fact and endpoint identities. A recording credit must identify the artist and recording edition. Track membership must identify the edition and its release. Genre, management and exclusive songwriting require their own explicit assertions. Store only the permitted identifiers, facts and attribution required by the grant or replacement source. Public redistribution needs its own basis. [Apple API terms](https://performance-partners.apple.com/search-api) · [MusicBrainz core data license](https://musicbrainz.org/doc/About/Data_License) · [Wikidata terms](https://www.wikidata.org/wiki/Wikidata:Licensing) · [Wikimedia terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use)

Record the grant or source evidence and the reviewer decision at the affected record level in a new deployment manifest. Bind that manifest to the existing candidate and preserve the frozen research manifest. Have the storage owner record applicable grants for both Apple source domains where their records remain. Then run the importer with `--require-complete` against the verified deployment inputs. This mode requires the entire graph and publishes only after readback. The current invocation rejected before writing anything because some evidence or attribution still lacked storage clearance.
