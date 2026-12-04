#!/usr/bin/env python3
"""Independent Neo4j readback for the V1.3 repair run."""
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT=Path(__file__).resolve().parents[1]
RUN='vmg-graph-fix-v1.3-001'
OUT=ROOT/'data/runs'/RUN

def main():
    expected=json.loads((OUT/'metrics.json').read_text(encoding='utf-8'))
    load_dotenv(ROOT/'.env',override=False)
    user=os.getenv('NEO4J_USERNAME') or os.getenv('NEO4J_USER')
    queries={
      'counts':"MATCH (n:VMGRebuildV1 {run_id:$run}) OPTIONAL MATCH (n)-[r {run_id:$run}]->() RETURN count(DISTINCT n) AS nodes,count(DISTINCT r) AS edges",
      'mck_99':"MATCH (:Artist:VMGRebuildV1 {run_id:$run,id:'itunes:artist:1533293457'})-[:RELEASED {run_id:$run}]->(:Album:VMGRebuildV1 {run_id:$run,id:'itunes:album:6773655341'})-[:CONTAINS {run_id:$run}]->(s:Song:VMGRebuildV1 {run_id:$run}) RETURN count(DISTINCT s) AS value",
      'wxrdie_420ent':"MATCH (:Artist:VMGRebuildV1 {run_id:$run,id:'itunes:artist:1452734309'})-[:RELEASED {run_id:$run}]->(:Album:VMGRebuildV1 {run_id:$run,id:'itunes:album:1760429691'})-[:CONTAINS {run_id:$run}]->(s:Song:VMGRebuildV1 {run_id:$run}) RETURN count(DISTINCT s) AS value",
      'partial_albums':"MATCH (a:Album:VMGRebuildV1 {run_id:$run,collection_recovery_method:'partial_exact_collection_id'}) RETURN count(a) AS value",
      'partial_contains':"MATCH (a:Album:VMGRebuildV1 {run_id:$run,collection_recovery_method:'partial_exact_collection_id'})-[r:CONTAINS {run_id:$run}]->(:Song:VMGRebuildV1 {run_id:$run}) RETURN count(r) AS value",
      'album_without_contains':"MATCH (a:Album:VMGRebuildV1 {run_id:$run}) WHERE NOT EXISTS {MATCH (a)-[:CONTAINS {run_id:$run}]->(:Song:VMGRebuildV1 {run_id:$run})} RETURN count(a) AS value",
      'team_names':"MATCH (t:Collective:VMGRebuildV1 {run_id:$run}) WHERE t.competition_id IS NOT NULL RETURN collect(t.name) AS names",
      'karik_team_contestants':"MATCH (:Artist:VMGRebuildV1 {run_id:$run,id:'itunes:artist:384038714'})-[:AFFILIATED_WITH {run_id:$run,membership_role:'coach'}]->(t:Collective:VMGRebuildV1 {run_id:$run})<-[:AFFILIATED_WITH {run_id:$run,membership_role:'contestant'}]-(a:Artist:VMGRebuildV1 {run_id:$run}) WHERE t.name='Team Karik — Rap Việt mùa 1' RETURN count(DISTINCT a) AS value",
    }
    try:
        with GraphDatabase.driver(os.environ['NEO4J_URI'],auth=(user,os.environ['NEO4J_PASSWORD']),connection_timeout=8) as driver:
            driver.verify_connectivity()
            with driver.session(database=os.getenv('NEO4J_DATABASE') or 'neo4j') as session:
                result={name:dict(session.run(query,run=RUN).single()) for name,query in queries.items()}
        names=result['team_names']['names']
        passed=(result['counts']=={'nodes':expected['nodes'],'edges':expected['edges']}
                and result['mck_99']['value']==16 and result['wxrdie_420ent']['value']==17
                and result['partial_albums']['value']==expected['partial_album_recovery']['Album']
                and result['partial_contains']['value']==expected['partial_album_recovery']['CONTAINS']
                and result['album_without_contains']['value']==0
                and result['karik_team_contestants']['value']==9
                and len(names)==28 and all(n.startswith('Team ') and ' mùa ' in n for n in names)
                and len(names)==len(set(names)))
        receipt={'run_id':RUN,'status':'passed' if passed else 'failed','results':result}
        acceptance=json.loads((OUT/'acceptance.json').read_text(encoding='utf-8'))
        acceptance['neo4j_import_and_readback']=passed
        (OUT/'acceptance.json').write_text(json.dumps(acceptance,ensure_ascii=False,indent=2),encoding='utf-8')
        if passed:
            report_path=OUT/'smoke_report.md'
            report=report_path.read_text(encoding='utf-8')
            if '## Neo4j readback' not in report:
                report += f"\n## Neo4j readback\n\nIndependent queries passed: {result['counts']['nodes']} nodes, {result['counts']['edges']} edges; MCK 99% {result['mck_99']['value']} Songs; Wxrdie 420ent. {result['wxrdie_420ent']['value']} Songs; {result['partial_albums']['value']} partial Albums with {result['partial_contains']['value']} CONTAINS; Team Karik mùa 1 has {result['karik_team_contestants']['value']} contestants.\n"
                report_path.write_text(report,encoding='utf-8')
    except Exception as exc:
        detail=str(exc).lower()
        receipt={'run_id':RUN,'status':'blocked_before_authentication_dns' if 'dns resolve' in detail else type(exc).__name__,'error_type':type(exc).__name__}
    (OUT/'neo4j_acceptance.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(receipt,ensure_ascii=False))
    if receipt['status']!='passed': raise SystemExit(2)

if __name__=='__main__':main()
