// Descriptive graph statistics. A small pilot cannot establish artist influence.
MATCH (a:VMGSmoke:Artist {run_id: $run_id})
OPTIONAL MATCH (a)-[r {run_id: $run_id}]-(:VMGSmoke {run_id: $run_id})
RETURN a.id, a.name, count(DISTINCT r) AS original_degree ORDER BY original_degree DESC;

// Collaboration projection as a RESULT TABLE; never persist as original relations.
MATCH (a:VMGSmoke:Artist {run_id: $run_id})-[r:PERFORMED|FEATURED_ON]->(s:VMGSmoke:Song {run_id: $run_id})
MATCH (b:VMGSmoke:Artist {run_id: $run_id})-[r2:PERFORMED|FEATURED_ON]->(s)
WHERE r.run_id = $run_id AND r2.run_id = $run_id AND a.id < b.id
RETURN a.id AS source, b.id AS target, count(DISTINCT s) AS weight;

// Check plugin availability before using any GDS procedure.
SHOW PROCEDURES YIELD name WHERE name STARTS WITH 'gds.' RETURN name;
// PageRank, WCC and Louvain/Leiden intentionally deferred until GO and a supported
// installed GDS version can be inspected. Do not invoke assumed plugin APIs.
