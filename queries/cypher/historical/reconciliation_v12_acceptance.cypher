// Run each statement separately in Neo4j Browser after importing vmg-reconciliation-v1.2-002.
// A. MCK -> 99% -> all 16 songs.
MATCH p=(artist:Artist:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002', id:'itunes:artist:1533293457'})
  -[:RELEASED {run_id:'vmg-reconciliation-v1.2-002'}]->
  (album:Album:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002', id:'itunes:album:6773655341'})
  -[:CONTAINS {run_id:'vmg-reconciliation-v1.2-002'}]->
  (song:Song:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
RETURN p;

// B. Wxrdie -> 420ent. -> all 17 songs.
MATCH p=(artist:Artist:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002', id:'itunes:artist:1452734309'})
  -[:RELEASED {run_id:'vmg-reconciliation-v1.2-002'}]->
  (album:Album:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002', id:'itunes:album:1760429691'})
  -[:CONTAINS {run_id:'vmg-reconciliation-v1.2-002'}]->
  (song:Song:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
RETURN p;

// C. Team Karik season 1: coach and all contestants, with edge evidence.
MATCH p=(coach:Artist:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002', id:'itunes:artist:384038714'})
  -[:AFFILIATED_WITH {run_id:'vmg-reconciliation-v1.2-002', membership_role:'coach'}]->
  (team:Collective:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
  <-[:AFFILIATED_WITH {run_id:'vmg-reconciliation-v1.2-002', membership_role:'contestant'}]-
  (contestant:Artist:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
WHERE team.name = 'Team Karik' AND team.season = 1
RETURN p;

// D. Per-season coach team coverage.
MATCH (team:Collective:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002', collective_type:'coach_team'})
OPTIONAL MATCH (coach:Artist:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
  -[:AFFILIATED_WITH {run_id:'vmg-reconciliation-v1.2-002', membership_role:'coach'}]->(team)
OPTIONAL MATCH (contestant:Artist:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
  -[:AFFILIATED_WITH {run_id:'vmg-reconciliation-v1.2-002', membership_role:'contestant'}]->(team)
RETURN team.season AS season, team.name AS team, collect(DISTINCT coach.name) AS coaches,
       count(DISTINCT contestant) AS contestants ORDER BY season, team;

// E. Competition -> stage Album -> live Song -> performer, where source has a lineup.
MATCH p=(competition:Competition:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
  <-[:STAGE_OF {run_id:'vmg-reconciliation-v1.2-002'}]-
  (stage:Album:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
  -[:CONTAINS {run_id:'vmg-reconciliation-v1.2-002'}]->
  (song:Song:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
  <-[:PERFORMED {run_id:'vmg-reconciliation-v1.2-002'}]-
  (artist:Artist:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
RETURN p;

// F. Independent count readback. Expected 5057 nodes and 7799 edges for V1.2-001;
// compare with the metrics.json of V1.2-002 for its final exact count.
MATCH (node:VMGRebuildV1 {run_id:'vmg-reconciliation-v1.2-002'})
OPTIONAL MATCH (node)-[edge {run_id:'vmg-reconciliation-v1.2-002'}]->()
RETURN count(DISTINCT node) AS nodes, count(DISTINCT edge) AS edges;
