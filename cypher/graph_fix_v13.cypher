// Run statements separately after importing vmg-graph-fix-v1.3-001.
// Old snapshots coexist. An unfiltered MATCH (n) RETURN n mixes runs and hides explicit paths.
MATCH (n:VMGRebuildV1)
RETURN n.run_id AS run_id, count(n) AS nodes ORDER BY run_id;

// 1. Confirm this run exists and matches metrics.json: expected 5168 nodes, 8598 edges.
MATCH (n:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001'})
OPTIONAL MATCH (n)-[r {run_id:'vmg-graph-fix-v1.3-001'}]->()
RETURN count(DISTINCT n) AS nodes, count(DISTINCT r) AS edges;

// 2. MCK -> every materialized Album -> Songs. Graph view shows CONTAINS explicitly.
MATCH p=(a:Artist:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001',id:'itunes:artist:1533293457'})
 -[:RELEASED {run_id:'vmg-graph-fix-v1.3-001'}]->
 (album:Album:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001'})
 -[:CONTAINS {run_id:'vmg-graph-fix-v1.3-001'}]->
 (song:Song:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001'})
RETURN p;

// 3. MCK -> 99% exactly 16 Song paths.
MATCH p=(a:Artist:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001',id:'itunes:artist:1533293457'})
 -[:RELEASED {run_id:'vmg-graph-fix-v1.3-001'}]->
 (album:Album:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001',id:'itunes:album:6773655341'})
 -[:CONTAINS {run_id:'vmg-graph-fix-v1.3-001'}]->
 (song:Song:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001'})
RETURN p;

// 4. Karik -> his season-scoped teams -> contestants.
MATCH p=(coach:Artist:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001',id:'itunes:artist:384038714'})
 -[:AFFILIATED_WITH {run_id:'vmg-graph-fix-v1.3-001',membership_role:'coach'}]->
 (team:Collective:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001'})
 <-[:AFFILIATED_WITH {run_id:'vmg-graph-fix-v1.3-001',membership_role:'contestant'}]-
 (member:Artist:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001'})
RETURN p;

// 5. Full graph. Browser result/visualization limits may truncate its rendering.
MATCH p=(a:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001'})
 -[r {run_id:'vmg-graph-fix-v1.3-001'}]->
 (b:VMGRebuildV1 {run_id:'vmg-graph-fix-v1.3-001'})
RETURN p;
