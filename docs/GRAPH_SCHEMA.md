# Graph schema

The canonical `vmg-kg-1` schema lives in `configs/graph_schema.yaml`. It retains the six Fresh Rebuild entity types and its thirteen relationships and adds a distinct `CATALOG_ASSOCIATION` type. Older preview rows remain readable with their original scope and candidate labels.

| Source → target | Relationship types |
| --- | --- |
| Artist → Song | `PERFORMED`, `PRODUCED`, `FEATURED_ON`, `SONGWRITER_OF`, `CATALOG_ASSOCIATION` |
| Artist → Album | `RELEASED` |
| Album → Song | `CONTAINS` |
| Artist → Collective | `AFFILIATED_WITH` |
| Artist → Competition | `CONTESTANT_IN`, `COACH_IN`, `JUDGE_IN` |
| Artist → Artist | `COACHED_BY` |
| Album → Competition | `STAGE_OF` |
| Artist, Song or Album → Genre | `HAS_GENRE` |

An Artist has one canonical ID with alias, external-ID and role properties. Where exact identity evidence is unavailable, the resolver retains a distinct source-scoped candidate or a review record. Competition stages retain the existing Album representation with `album_type=competition_stage`. Studio recordings and competition performances use distinct Song IDs.

A relationship is scoped by its source ID, type, target ID and `stage_scope` or `competition_id`. Its stable ID is the legacy Neo4j SHA-256 over that tuple. Preview validation covers distinct IDs, endpoints, direction, required evidence fields, category consistency and review metadata on human-verified rows. Typed snapshots additionally validate evidence/source-record references.

`source_supported_candidate` means the recorded source offers specific support. `human_verified` requires a named review and date. `inferred_candidate` covers default role and title attribution. `catalog_discovery` captures listing metadata. `rejected` and `unresolved` are review outcomes and are excluded from scientific precision sampling and projection by default.

The source-rights value describes reuse separately from evidential status. G3 artist collaborations are derived from an explicit credit projection and versioned evidence policy. The heterogeneous KG can contain discovery links, candidate credits and structural competition edges that are outside that projection.
