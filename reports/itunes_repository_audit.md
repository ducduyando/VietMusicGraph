# Audit — current iTunes Search API + Wikipedia/Wikidata pipeline

This document supersedes earlier Spotify-first, MusicBrainz proposal and Apple Music
Developer API implementation notes. Their source files/reports remain historical;
the current CLI routes exclusively through `itunes_pipeline.py`.

## Reuse decisions

| Module | Decision / actual change |
|---|---|
| models.py | Keep six labels/twelve directions; add confidence/status/rights/provenance fields to Edge |
| normalize.py | Reuse NFC/diacritics matching; names never primary IDs |
| identity.py | Reuse source-ID registry/collision detection; old Page-ID-required loader is not active |
| resolution.py | Accept local_id/custom seeds without external IDs; stable UUID derivation; explicit reviewed mappings only; reject excluded source namespaces |
| http.py | Keep timeout/backoff/429/5xx; add proxy category, wire request budget and before-request rate callback |
| wikipedia.py | Reuse MediaWiki client, maxlag, TTL and revision URLs |
| wiki_adapter.py | Search aliases, fetch claims/references; accept only reviewed subjects/targets and explicit structured facts |
| extraction.py | Reuse conservative infobox/table parsing; legacy Spotify helper imports are lazy and never called by current pipeline |
| validation.py | Keep schema/endpoint/dedup checks; require provenance, status, confidence and per-source rights |
| graph.py | Reuse stable fact IDs, run isolation, MERGE/constraints, dataset fingerprint, single-transaction import and count checks; serialize nested provenance to JSON |
| metrics.py/evaluation.py | Reuse counts/projection separation and stratified 40-edge sample; remove source-specific legacy metrics in current output |
| pipeline.py | Current entrypoint facade points to iTunes; old orchestration moved to legacy_pipeline.py |
| src/main.py | Implement diagnose/pilot/report/import-neo4j without obsolete source calls |

## New working components

`itunes.py`: `/search` and `/lookup`, documented VN parameters, rate ≤15/minute
including retries, process-shared state, request budget, one-hour filtered discovery
cache and query checkpoints. All catalog access is sequential; no undocumented
offset or full-discography assumption. No API authentication is read or sent.

`itunes_graph.py`: collection lookup must verify collectionId/trackId; explicit
artistId needs reviewed mapping. No roles inferred from artistName or track titles.
KG materialization is blocked while iTunes persistence rights remain pending.

`relationship_support.py`: every one of the existing 12 relations has source,
evidence field, rule, capability status and measured accepted count. Unsupported
examples MEMBER_OF/PARTICIPATED_IN do not extend the schema; awards remain unmapped
because there is no suitable relationship/node without changing scope.

`config/artists.csv` retains all 18 supplied seeds. The bounded 16-seed pilot includes
Wxrdie, Gió, MCK, tlinh and keeps V-pop/producer/indie coverage; Low G/Karik are deferred
by priority, not removed. The file may omit entity_id when a stable local_id is given.

## Source and rights findings

[Apple Search API documentation](https://performance-partners.apple.com/search-api)
supports public discovery/lookup and temporary caching. That does not establish
an open license to republish a permanent research graph. The current source policy
permits the documented discovery experiment and a short-lived filtered cache, while
keeping KG storage pending. No MusicKit developer API restrictions are substituted
for the distinct iTunes API. Promo media and their URLs are removed from cached
records; no image or audio request is issued.

[Wikidata data access](https://www.wikidata.org/wiki/Wikidata:Data_access) documents
CC0 and API etiquette. Wikipedia requires attribution/license/history preservation.
Every accepted edge retains URL/record, retrieval time, usage basis and evidence.
Multiple citations support one fact instead of creating duplicate facts.

## Actual measurements and limitations

Independent network checks reached no HTTP response from itunes.apple.com,
vi.wikipedia.org, www.wikidata.org or query.wikidata.org. DNS resolver observations
and connection errors are recorded independently; no credentials conclusion follows.
This host cannot establish live source coverage. API integration attempts and exact
exit codes are saved in `reports/itunes_checks/`.

The current pilot report is in `data/runs/itunes-wiki-pilot-002/`. It contains
16 selected unresolved seeds, 0 verified KG nodes, 0 edges, no measured accuracy or
precision. Header-only graph CSVs are explicitly STOP, not a successful empty crawl.
The report never replaces live failures with synthetic fixtures or imports seed-only
placeholder nodes. Full-scale crawl is disabled.

Neo4j runtime verification is still outstanding: no qualifying graph, driver package
not available here and no successful DB connection. Existing MERGE/constraint/count
tests use a mocked driver; they do not establish live idempotence or Cypher execution.
The test logs distinguish unit success from failed/skip live integrations.

## Remaining acceptance work

Run the same CLI in a host with permitted outbound HTTPS. Manually review actual
candidate identities and create mappings with source evidence; resolve Gió using
official identity/context, not the first name hit. Establish a suitable right for
each persistent catalog fact or use independently licensed facts. Verify actual
recording/version relationships and source social tables. Review 40 distinct real
edges with at least 37 correct; uncertain does not count as correct. Test Neo4j
import twice and confirm unchanged counts/provenance. Only then measure whether
the sources can support 10 real relation types and the reference size targets.
