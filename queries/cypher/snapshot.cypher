// Run against an authorized imported snapshot. Set $run_id in Neo4j Browser.
MATCH (n:VMGRebuildV1 {run_id: $run_id})
RETURN n.type AS entity_type, count(*) AS count ORDER BY entity_type;

MATCH (:VMGRebuildV1 {run_id: $run_id})-[r {run_id: $run_id}]->(:VMGRebuildV1 {run_id: $run_id})
RETURN type(r) AS relationship, r.validation_status AS evidence_status, count(*) AS count
ORDER BY relationship, evidence_status;

MATCH p=(a:VMGRebuildV1:Artist {run_id: $run_id})-[:RELEASED]->(b:Album)-[:CONTAINS]->(s:Song)
WHERE b.run_id = $run_id AND s.run_id = $run_id
RETURN p LIMIT 50;
