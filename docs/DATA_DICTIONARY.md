# Data dictionary

| Field or artifact | Meaning |
| --- | --- |
| `id`, `type`, `name` | Stable entity ID, schema label and UTF-8 display name |
| `aliases` | Preferred source aliases, pipe-delimited in old registries and a tuple on typed entities |
| `itunes_artist_id`, `itunes_track_id`, `itunes_collection_id`, `wikidata_qid` | Source identifiers stored as strings by namespace |
| `primary_role`, `secondary_roles` | Artist roles and role priors. Individual recording credits still require relationship evidence |
| `source`, `relation`, `target`, `edge_id` | Directed relation tuple and stable scoped identifier |
| `source_url`, `source_record`, `evidence`, `attribution_method` | Source link, revision/row or catalog pointer, evidence text, and extraction rule |
| `validation_status`, `storage_rights` | Evidence class and separate reuse assessment |
| `stage_scope`, `competition_id` | Discriminator for logically repeated relationships |
| `duration_ms` | Recording duration when supplied, in milliseconds |
| `tracklist_complete` | Reported track count matches distinct source track IDs under the same collection |
| `work`, `record_index`, `completed_collection_ids` | Replay input maps for artist stages, indexed catalog records and available exact tracklists |
| `coverage`, `review`, `discovery_paths` | Crawl completeness, unresolved evidence/identities and discovered paths in the checkpoint |
| preview and CSV | UTF-8 JSON is the lossless canonical exchange format. CSV columns contain JSON text for lists/maps |
| manifest | Run, parent, source/config/code, UTC timestamp, counts, checksums, validation and rights status |

Empty registry fields and JSON nulls mean unknown, absent or inapplicable as documented for the artifact. A measured zero is an integer zero. Report-only counts retain their origin. Source status distinguishes a missing replay/cached record from a successful lookup and a possibly truncated catalog result.
