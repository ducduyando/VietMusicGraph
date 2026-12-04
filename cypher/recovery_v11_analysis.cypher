// Verify the separate V1.1 namespace after import.
MATCH (n:VMGRebuildV1 {run_id:'vmg-recovery-v1.1-001'})
RETURN labels(n) AS labels, count(*) AS nodes ORDER BY nodes DESC;

MATCH (:VMGRebuildV1 {run_id:'vmg-recovery-v1.1-001'})-[r {run_id:'vmg-recovery-v1.1-001'}]->(:VMGRebuildV1 {run_id:'vmg-recovery-v1.1-001'})
RETURN type(r) AS relation, count(*) AS edges ORDER BY edges DESC;

// Exact-ID known album checks; no merge by album title.
MATCH (a:Artist:VMGRebuildV1 {run_id:'vmg-recovery-v1.1-001'})-[:RELEASED]->(album:Album:VMGRebuildV1 {run_id:a.run_id})
WHERE album.itunes_collection_id IN ['6773655341','1760429691','6796647839']
OPTIONAL MATCH (album)-[:CONTAINS]->(song:Song:VMGRebuildV1 {run_id:a.run_id})
RETURN a.name, album.name, album.itunes_collection_id, count(DISTINCT song) AS track_count;

// Full V1.1 graph may be heavy in Browser; raise visualization and record limits first.
MATCH p=(a:VMGRebuildV1 {run_id:'vmg-recovery-v1.1-001'})-[r {run_id:'vmg-recovery-v1.1-001'}]->(b:VMGRebuildV1 {run_id:'vmg-recovery-v1.1-001'})
RETURN p;
