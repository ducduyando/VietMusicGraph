// Run after importing v6.1-layered-001. Discovery links are not music credits.
// 1. Connected music graph, capped for Neo4j Browser rendering.
MATCH (a:VMGPreview:Artist {run_id:'v6.1-layered-001-private-layered-recovery-d22e0eed6747'})
      -[r:VMGCatalogLink|PERFORMED|FEATURED_ON|PRODUCED|SONGWRITER_OF]->
      (s:VMGPreview:Song {run_id:'v6.1-layered-001-private-layered-recovery-d22e0eed6747'})
OPTIONAL MATCH (al:VMGPreview:Album {run_id:'v6.1-layered-001-private-layered-recovery-d22e0eed6747'})
               -[c:CONTAINS]->(s)
RETURN a,r,s,al,c LIMIT 300;

// 2. Semantic music roles only. Catalog association excluded.
MATCH (a:VMGPreview:Artist {run_id:'v6.1-layered-001-private-layered-recovery-d22e0eed6747'})
      -[r:PERFORMED|FEATURED_ON|PRODUCED|SONGWRITER_OF]->
      (s:VMGPreview:Song {run_id:'v6.1-layered-001-private-layered-recovery-d22e0eed6747'})
RETURN a,r,s LIMIT 200;

// 3. Independent counts. A catalog link is a discovery association, not a semantic edge.
MATCH (n:VMGPreview {run_id:'v6.1-layered-001-private-layered-recovery-d22e0eed6747'})
OPTIONAL MATCH (n)-[r {run_id:'v6.1-layered-001-private-layered-recovery-d22e0eed6747'}]->()
RETURN count(DISTINCT n) AS nodes,
       count(DISTINCT CASE WHEN type(r) = 'VMGCatalogLink' THEN r END) AS catalog_associations,
       count(DISTINCT CASE WHEN type(r) <> 'VMGCatalogLink' THEN r END) AS semantic_edges;

// 4. Inspect the status and evidence for any edge before treating it as fact.
MATCH (a:VMGPreview {run_id:'v6.1-layered-001-private-layered-recovery-d22e0eed6747'})
      -[r]->
      (b:VMGPreview {run_id:'v6.1-layered-001-private-layered-recovery-d22e0eed6747'})
RETURN a.name AS source, type(r) AS relation, b.name AS target,
       r.review_status AS review_status, r.source_url AS source_url,
       r.evidence AS evidence
LIMIT 100;
