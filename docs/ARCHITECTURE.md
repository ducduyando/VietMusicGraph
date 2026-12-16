# VietMusicGraph architecture

The installed CLI is the composition root. It selects replay or live inputs, loads reviewed identity configuration, runs one artist-first scheduler, and produces a private G0 candidate graph. The same schema and evidence checks protect snapshot inspection and Neo4j import.

```mermaid
flowchart LR
    accTitle: VietMusicGraph Component Flow
    accDescr: Structured adapters and replay feed normalization and a resumable crawler, which emits a typed snapshot. Later phases consume validated snapshots for analysis and application use.
    inputs["iTunes, MediaWiki, Wikidata and retained records"] --> adapters["Ingestion adapters"]
    config["Source rights, seeds and identity locks"] --> pipeline["Canonical build"]
    adapters --> pipeline
    pipeline --> preprocess["Normalize and resolve identity"]
    preprocess --> graph["Graph builder, schema and evidence"]
    graph --> files["Private snapshot and manifest"]
    files --> storage["Rights-gated Neo4j import"]
    files -.-> enrich["Text and SLM enrichment"]
    enrich -.-> validated["Validated graph"]
    validated -.-> network["Artist network analytics"]
    validated -.-> rag["GraphRAG and evaluation"]
    network -.-> app["VietMusicGraph application"]
    rag -.-> app
```

| Component | Responsibility and interface |
| --- | --- |
| `core` | Typed project settings, rights policy, CSV/JSON I/O, atomic writes, process locks and audit checks |
| `ingestion.adapters` | HTTP metadata clients, bounded retries, TTL caches, revision parsing, source-only replay and VN/US fallback |
| `ingestion.crawler` | Artist frontier, catalog phases, step budget, scoped song/album materialization and discovery audit |
| `preprocessing` | Vietnamese normalization and catalog classification |
| `knowledge_graph` | ID namespace, manual locks and rejections, graph construction, evidence, competition and collection reconciliation, graph validation, snapshot/CSV export and Neo4j |
| `enrichment`, `models` | Corpus, NER, RE, EL and evidence contracts, model registration and JSON parsing |
| `analytics`, `graphrag` | Artist projection, network metrics and retrieval/reasoning/answer interfaces |
| `evaluation`, `visualization` | Manual relationship review, evaluation contracts and cited reasoning path views |

The dependency direction follows input to application. Shared I/O and typed records have no dependency on application code. The crawler composes source adapters and the graph builder. Packages for later phases consume typed snapshots and evidence records. Current scheduler steps, state and inputs are hashed or checkpointed. Its graph mutations become durable only at completed step boundaries.

The `build` entry point supports optional parent preview and reconciliation input. It emits a manifest last, after schema validation and artifact checksums. `inspect` validates one export or verifies a run directory. `baseline` reads the historical evidence manifest and can calculate metrics if the right payload is recovered. `review` creates or scores a frozen stratified manual sample. `neo4j` imports only when the source policy allows persistent storage, then reads counts in a separate session.

The heterogeneous Knowledge Graph serves the read-only FastAPI endpoints for search, Artist 360, evidence and GraphRAG. Each SNA result binds its source snapshot and configuration in a manifest. The music-credit and direct-artist projections are views of the same underlying graph. Text retrieval uses the authorized local corpus, while the configured Qwen2.5-3B runtime handles supported planning and answer verbalization.

The expanded graph is rebuilt in memory from the verified graph and the Atlas archive for evaluation. Its aggregate topology and dataset statistics have a separate API response and scope label. The local Neo4j importer uses the same evidence storage gate before writing the licensed subset into a digest-scoped namespace. Visibility in a source and eligibility for persistent storage are evaluated separately. [Runbook](REPRODUCIBILITY.md)
