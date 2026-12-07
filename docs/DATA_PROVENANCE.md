# Data provenance and rights

Phase −1 inventoried the original checkout at `fdc9040b57fe1f2ef71d8ca1375de4b88c7660cf`. The tracked data directories contained empty placeholders. No snapshot, catalog cache, source checkpoint, album reconciliation export or competition export was found in those directories. Historical Markdown and Git objects are available as documentary evidence. The tracked reports listed as MANUAL_REVIEW can be recovered by their original names from the original commit.

The 18 existing config and registry artifacts were migrated byte-for-byte. This includes selected and rejected iTunes mappings, user-confirmed profile locks for Low G and Shiki, existing seeds and aliases, known albums, competition seeds, role overrides, role credit evidence and role priors. Empty registries remain empty. The dataset manifest and CSV record original and destination SHA-256 values. Check them with `vietmusicgraph audit`.

## G0 selection

Fresh Rebuild V1 run `vmg-rebuild-v1-002` has the strongest available artifact-level documentation for the six-entity structure, source pointers, candidate status split and reported integrity. The review compared later lineage generations as possible alternatives. Fresh Rebuild V1 has documented high inference dependence and limited competition/album coverage. V6.1-R provides a more conservative catalog/credit policy with no role credits recovered. V1.1–V1.4 describe stronger album recovery and season handling. The checkout lacks the payloads and per-edge distributions needed to evaluate those later candidates on equal terms. Full weak-component coverage and real-world duplicate identity rate are unavailable across the candidates. See the [provisional manifest](../data/manifests/baseline_graph_manifest.json) and the [Fresh Rebuild report](../reports/historical/vmg-rebuild-v1-002-detailed-vi.md).

| Criterion | Documented V1 result |
| --- | --- |
| Size and type coverage | 4,688 nodes, 5,383 relationships, 11 of 13 relation types represented |
| Evidence fields | URL, source record and evidence reported on edges |
| Relationship status | 771 source-supported candidates, 4,612 inferred candidates, 0 human-verified |
| Connectivity and integrity | 0 reported isolated nodes, duplicate IDs, duplicate edges or dangling endpoints. Weak-component count unavailable |
| Identity | Reviewed anchors were preserved separately. Cross-source duplicate person rate is unavailable |
| Reproducibility | V5 source checkpoint and MediaWiki revisions required. Historical receipt hash describes a dataset, without a local preview file to check |
| Rights | 5,047 edges reported pending for iTunes storage. The other 336 are reported subject to Wikimedia attribution |

## Source policies

The project leaves durable iTunes storage and redistribution pending. Apple documents lookup and special conditions for promotional content. The pipeline strips audio and artwork fields, writes candidate previews under ignored research paths by default and blocks Neo4j persistence without reviewed permissions. [Apple Search API](https://performance-partners.apple.com/search-api).

Record Wikipedia edition, page ID, revision and attribution as applicable. The Wikidata CC0 scope covers structured data. MusicBrainz core data and supplementary data have distinct licensing terms. [Wikimedia Terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use) · [Wikidata Licensing](https://www.wikidata.org/wiki/Wikidata:Licensing) · [MusicBrainz database](https://musicbrainz.org/doc/MusicBrainz_Database).

Historic Spotify collection and Apple Music developer integration are outside the canonical source set. Existing public profile identifiers stay in the identity registry. Synthetic fixtures are available for tests. [Spotify Developer Policy](https://developer.spotify.com/policy) · [Source registry](../data/manifests/source_registry.csv) · [Rights audit](../reports/refactor/data_rights_audit.csv).

## Recovering original artifacts

Locate the research storage containing the old run. Keep its original bytes and compute SHA-256 before attaching a private working copy. An unchanged historical `preview.json` can be inspected directly with `vietmusicgraph baseline --input <path>` for the G0 candidate or `vietmusicgraph inspect <path>` for another run. Keep the corresponding source checkpoint and MediaWiki revisions when available. Compare IDs, evidence, properties, status, component metrics and source rights before freezing the baseline. A new live retrieval may return different metadata and must get a new run ID.
