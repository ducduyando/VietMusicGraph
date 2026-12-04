// Neo4j 5.28+; run_id + id isolates smoke/main datasets and reruns.
CREATE CONSTRAINT vmg_vmgsmoke_identity IF NOT EXISTS
FOR (n:VMGSmoke) REQUIRE (n.run_id, n.id) IS UNIQUE;
CREATE CONSTRAINT vmg_vmgmain_identity IF NOT EXISTS
FOR (n:VMGMain) REQUIRE (n.run_id, n.id) IS UNIQUE;
