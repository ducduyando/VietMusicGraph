// Run in a separate read-only session after authorized import.
// Parameters: run_id from the manifest and source_id / target_id from the scoped export.
MATCH (n:VMGKnowledgeGraph {run_id: $run_id})
RETURN count(DISTINCT n) AS nodes;

MATCH (:VMGKnowledgeGraph {run_id: $run_id})-[r {run_id: $run_id}]->(:VMGKnowledgeGraph {run_id: $run_id})
RETURN count(DISTINCT r) AS edges, count(DISTINCT type(r)) AS relation_types;

MATCH (:VMGKnowledgeGraph {run_id: $run_id})-[r {run_id: $run_id}]->(:VMGKnowledgeGraph {run_id: $run_id})
RETURN type(r) AS relation, count(DISTINCT r) AS edges
ORDER BY relation;

MATCH (a:VMGKnowledgeGraph {run_id: $run_id, id: $source_id}),
      (b:VMGKnowledgeGraph {run_id: $run_id, id: $target_id})
MATCH p = (a)-[*2..4]-(b)
WHERE all(n IN nodes(p) WHERE n:VMGKnowledgeGraph AND n.run_id = $run_id)
  AND all(r IN relationships(p) WHERE r.run_id = $run_id)
RETURN [n IN nodes(p) | n.id] AS node_ids,
       [r IN relationships(p) | {
           edge_id: r.edge_id, predicate: type(r), source: startNode(r).id, target: endNode(r).id
       }] AS edges
ORDER BY length(p), node_ids
LIMIT 1;
