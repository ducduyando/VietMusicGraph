# Wxrdie catalog graph preview

Source: actual user-executed `itunes-local-002` API responses, replayed from unexpired discovery cache. This test made **0 new API calls**. No fabricated records or fixture results were used in the preview.

- 107 catalog nodes: 1 Artist, 50 Album, 56 Song recording resources.
- 49 candidate edges: 24 RELEASED, 25 CONTAINS.
- 51 connected nodes; isolated resources hidden initially.
- Edges deduplicated by source/relation/target, directed according to existing schema, with explicit artistId or matching collection/track IDs. Source URL and record evidence visible on selection. No performance, songwriting, production or featured roles inferred.
- Selected Wxrdie profile is the ID explicitly confirmed by the user. Other profiles are not merged.
- Manual edge precision: not evaluated. No Neo4j import.

The HTML is an expiring local catalog preview in the same temporary discovery cache. Expiry: **2026-11-04 03:05:28 Asia/Ho_Chi_Minh**. It clears its display at expiry; cache housekeeping removes the HTML and receipt. It is not a durable KG export.

## Verification

86 tests ran: 84 passed, 2 opt-in live tests skipped. JavaScript syntax passed Node check. Localhost socket creation was denied (Operation not permitted); Chrome rendering could not be checked because the execution environment blocked browser launch. Therefore visual/browser interaction verification is still outstanding.

## Decision

**CONDITIONAL GO for temporary catalog preview only. STOP for production import or scale.** iTunes KG storage rights remain pending; the 40-edge human quality gate has not been completed. These preview counts are not verified-production KG metrics. Original pilot CSVs have not been changed to include candidates.

Reproduce while cache is valid:

```bash
python scripts/view_graph.py --run-id itunes-local-002 --snapshot
```

After expiry, run a fresh bounded pilot from a terminal with source connectivity, then pass that run ID to the viewer. Do not extend old cache expiry.
