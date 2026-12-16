# Neo4j local deployment

The deployed primary namespace is `vmg-neo4j-primary-98a269b294c267491022`. It contains **1,445 nodes, 3,867 relationships and 14 types** from the independently licensed projection of the expanded graph. The application verifies the database namespace against the candidate and storage policy digests. Search, graph exploration, analytics and GraphRAG use topology read from Neo4j. Display names and evidence excerpts are joined in memory from the matching local snapshot. The path API executes bounded Cypher when operating on the underlying KG. [Readback and indexes](../reports/neo4j_local/readback.json)

## Start the primary demo

Start the existing local container if needed. Set `NEO4J_USERNAME` and `NEO4J_PASSWORD` in PowerShell from local configuration outside Git.

```powershell
docker start vietmusicgraph-neo4j
$env:VMG_APP_DATA_ROOT = 'E:/VietMusicGraph'
.\app\start.ps1 -Port 8051 -ExpandedAtlas 'E:/VietMusicGraph/results/atlas-handover-b357b6c/vmg-v2-002' -Neo4jReceipt 'reports/neo4j_local/readback.json'
```

Open the [local demo](http://127.0.0.1:8051/). With `-Neo4jReceipt`, the page and API default to the Neo4j namespace identified by that receipt. `-ExpandedAtlas` supplies the companion archive used to verify the database namespace and resolve displays and citations. The scope menu also exposes the expanded research graph as a separate in-memory mode. A missing or mismatched database namespace returns an error in Neo4j mode. The launcher binds to loopback and disables request logging for the local research environment.

For the Atlas Luna chatbot, configure `VMG_APP_9ROUTER_BASE_URL=http://127.0.0.1:20128/v1`, `VMG_APP_9ROUTER_MODEL=cx/gpt-6-luna` and `VMG_APP_9ROUTER_API_KEY` outside Git. The licensed Neo4j deployment builds the answer from the database graph and sends a grounded answer for phrasing. The local corpus is excluded from this route. The chat uses the model ID returned by the gateway for provider attribution. If the provider rejects the request, the pinned local Qwen model can answer from the same graph. In the December 16, 2026 check, the authenticated gateway advertised Luna and its completion returned HTTP 503 with an upstream usage-limit error.

## Import and verify

```powershell
.venv/Scripts/python.exe scripts/import_expanded_neo4j_subset.py --baseline E:/VietMusicGraph/results/G3-semantic-corrected --atlas E:/VietMusicGraph/results/atlas-handover-b357b6c/vmg-v2-002 --experiment reports/integration/atlas_credit_correction/experiment_manifest.json --policy configs/source_rights.yaml --output results/neo4j-primary-reimport
.venv/Scripts/python.exe scripts/readback_atlas_neo4j.py --receipt reports/neo4j_local/readback.json --output results/neo4j-primary-live-readback.json
.venv/Scripts/python.exe scripts/smoke_neo4j_primary.py --url http://127.0.0.1:8051 --receipt reports/neo4j_local/readback.json --output results/neo4j-primary-smoke.json
```

The importer writes up to 500 records per UNWIND command inside an atomic transaction. It creates scoped node, receipt and relationship constraints and a scoped node kind index. An independent read transaction verifies every row and a two-hop path before the namespace receipt is published. Use the exact namespace in the receipt for [independent Cypher queries](../queries/cypher/knowledge_graph_subset_readback.cypher).

The December 16, 2026 deployment check confirmed **1,445 nodes, 3,867 relationships, 14 relationship types** and a two-hop path by direct Cypher. Chromium exercised the same Neo4j scope through the dashboard, Search, Artist 360, Graph Explorer, PageRank and GraphRAG. The live chatbot answered using local `qwen2.5:3b-instruct-q4_K_M` and returned two citations.

## What is required for full deployment

The gap is **35,352 nodes and 50,324 relationships**. The absent types are `FEATURED_ON`, `PRODUCED` and `RELEASED`. The largest missing groups are 26,568 `PERFORMED`, 19,954 `CONTAINS`, 2,393 `FEATURED_ON` and 1,059 `HAS_GENRE`. There are 350 additional missing edges across four predicates. The [predicate-by-predicate CSV](../reports/neo4j_local/storage_gap.csv) gives the exact counts.

The local research permission used for in-memory catalog processing does not establish durable Neo4j storage rights. For the remaining records, obtain either a documented grant explicitly covering durable internal storage of these source fields and evidence, or independently licensed evidence linked to the exact graph fact and endpoint identities. A recording credit must identify the artist and recording edition. Track membership must identify the edition and its release. Genre, management and exclusive songwriting require their own explicit assertions. Store only the permitted identifiers, facts and attribution required by the grant or replacement source. Public redistribution needs its own basis. [Apple API terms](https://performance-partners.apple.com/search-api) · [MusicBrainz core data license](https://musicbrainz.org/doc/About/Data_License) · [Wikidata terms](https://www.wikidata.org/wiki/Wikidata:Licensing) · [Wikimedia terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use)

For a full local deployment, supply a private JSON file with `candidate_sha256` from `qa_identity.candidate_sha256` in the experiment manifest, `scope` set to `neo4j_local_graph_metadata`, `basis_reference` identifying the applicable storage basis, and `authorized_by` identifying the responsible operator. This file records the operator's decision. The import keeps node IDs, relationships, source URLs and provenance metadata, including original rights values. Evidence excerpts stay in the source snapshot.

Run the import command above with `--require-complete --authorization <private-json>` and a new output directory. Full deployment publishes its receipt after independent readback. Use that receipt with `readback_atlas_neo4j.py` and pass it to `app/start.ps1 -Neo4jReceipt`. Add `-NoRouter` to use local Qwen while Luna is unavailable.
