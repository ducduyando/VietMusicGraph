// Run in a separate read-only session after authorized import.
// Parameters: scope from the sanitized readback receipt and source_id / target_id from the scoped export.
MATCH (n:VMGResearchSubset {scope: $scope})
RETURN count(DISTINCT n) AS nodes;

MATCH (:VMGResearchSubset {scope: $scope})-[r {scope: $scope}]->(:VMGResearchSubset {scope: $scope})
RETURN count(DISTINCT r) AS edges, count(DISTINCT type(r)) AS relation_types;

MATCH (:VMGResearchSubset {scope: $scope})-[r {scope: $scope}]->(:VMGResearchSubset {scope: $scope})
RETURN type(r) AS relation, count(DISTINCT r) AS edges
ORDER BY relation;

MATCH (a:VMGResearchSubset {scope: $scope, id: $source_id}),
      (b:VMGResearchSubset {scope: $scope, id: $target_id})
MATCH p = (a)-[*2..4]-(b)
WHERE all(n IN nodes(p) WHERE n:VMGResearchSubset AND n.scope = $scope)
  AND all(r IN relationships(p) WHERE r.scope = $scope)
RETURN [n IN nodes(p) | n.id] AS node_ids,
       [r IN relationships(p) | {
           edge_id: r.id, predicate: type(r), source: startNode(r).id, target: endNode(r).id
       }] AS edges
ORDER BY length(p), node_ids
LIMIT 1;
