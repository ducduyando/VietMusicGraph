// Replace run ID if you created another fresh run.
MATCH (n:VMGRebuildV1 {run_id:'vmg-rebuild-v1-001'})
RETURN labels(n) AS labels, count(*) AS nodes ORDER BY nodes DESC;

MATCH (:VMGRebuildV1 {run_id:'vmg-rebuild-v1-001'})-[r {run_id:'vmg-rebuild-v1-001'}]->(:VMGRebuildV1 {run_id:'vmg-rebuild-v1-001'})
RETURN type(r) AS relation, r.validation_status AS status, count(*) AS edges ORDER BY edges DESC;

// Rap Việt mùa 3: contestant, season-scoped team and coach where the table states them.
MATCH (c:Competition:VMGRebuildV1 {run_id:'vmg-rebuild-v1-001',id:'wikidata:competition:Q118630626'})
MATCH (a:Artist:VMGRebuildV1 {run_id:c.run_id})-[:CONTESTANT_IN {run_id:c.run_id}]->(c)
OPTIONAL MATCH (a)-[m:AFFILIATED_WITH {run_id:c.run_id,competition_id:c.id}]->(t:Collective:VMGRebuildV1 {run_id:c.run_id})
OPTIONAL MATCH (a)-[r:COACHED_BY {run_id:c.run_id,competition_id:c.id}]->(coach:Artist:VMGRebuildV1 {run_id:c.run_id})
RETURN a.name AS contestant,t.name AS team,coach.name AS coach,m.source_url AS team_source,r.source_url AS coach_source;

// Anh Trai Say Hi Live Stage 1: only table-backed live songs and lineups.
MATCH (stage:Album:VMGRebuildV1 {run_id:'vmg-rebuild-v1-001',id:'competition:stage:Q126485633:1'})
MATCH (stage)-[ct:CONTAINS {run_id:stage.run_id}]->(song:Song:VMGRebuildV1 {run_id:stage.run_id})
MATCH (artist:Artist:VMGRebuildV1 {run_id:stage.run_id})-[p:PERFORMED {run_id:stage.run_id}]->(song)
RETURN stage.name,song.name,collect(DISTINCT artist.name) AS lineup,ct.source_url AS source LIMIT 100;

// Local visualization, bounded to avoid overwhelming the Browser.
MATCH p=(a:Artist:VMGRebuildV1 {run_id:'vmg-rebuild-v1-001'})-[r:PERFORMED|PRODUCED|FEATURED_ON]->(s:Song:VMGRebuildV1 {run_id:a.run_id})
WHERE a.name CONTAINS 'Wxrdie'
RETURN p LIMIT 80;

// Inferred candidates are visible but are not official credits.
MATCH (a:Artist:VMGRebuildV1 {run_id:'vmg-rebuild-v1-001'})-[r:PERFORMED|PRODUCED]->(s:Song:VMGRebuildV1 {run_id:a.run_id})
RETURN a.name,s.name,type(r) AS role,r.validation_status,r.attribution_method,r.source_url LIMIT 50;
