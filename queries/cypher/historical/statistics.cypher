// In Browser first set :param run_id => 'your-live-run-id'
MATCH (n:VMGSmoke {run_id: $run_id})
RETURN n.node_type AS type, count(*) AS nodes ORDER BY nodes DESC;

MATCH (:VMGSmoke {run_id: $run_id})-[r {run_id: $run_id}]->(:VMGSmoke {run_id: $run_id})
RETURN type(r) AS relation, count(*) AS original_edges ORDER BY original_edges DESC;

MATCH (n:VMGSmoke {run_id: $run_id})
WHERE NOT EXISTS { MATCH (n)-[{run_id: $run_id}]-() }
RETURN n.id AS isolated_id, n.name AS name;

// Original relations only. Co-performer projection counts are separate below.
MATCH (a:VMGSmoke:Artist {run_id: $run_id})-[r:PERFORMED|FEATURED_ON]->(s:VMGSmoke:Song {run_id: $run_id})
WHERE r.run_id = $run_id
MATCH (b:VMGSmoke:Artist {run_id: $run_id})-[r2:PERFORMED|FEATURED_ON]->(s)
WHERE r2.run_id = $run_id AND a.id < b.id
RETURN count(DISTINCT [a.id, b.id]) AS derived_collaboration_pairs;
