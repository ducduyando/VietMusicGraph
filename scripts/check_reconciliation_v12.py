#!/usr/bin/env python3
"""Independent Neo4j readback for V1.2, including required graph paths."""
import argparse
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[1]


def main(run_id):
    out = ROOT / 'data/runs' / run_id
    expected = json.loads((out / 'metrics.json').read_text(encoding='utf-8'))
    load_dotenv(ROOT / '.env', override=False)
    user = os.getenv('NEO4J_USERNAME') or os.getenv('NEO4J_USER')
    queries = {
        'counts': "MATCH (n:VMGRebuildV1 {run_id:$run}) OPTIONAL MATCH (n)-[r {run_id:$run}]->() RETURN count(DISTINCT n) AS nodes, count(DISTINCT r) AS edges",
        'mck_99_songs': "MATCH (:Artist:VMGRebuildV1 {run_id:$run,id:'itunes:artist:1533293457'})-[:RELEASED {run_id:$run}]->(:Album:VMGRebuildV1 {run_id:$run,id:'itunes:album:6773655341'})-[:CONTAINS {run_id:$run}]->(s:Song:VMGRebuildV1 {run_id:$run}) RETURN count(DISTINCT s) AS value",
        'wxrdie_420ent_songs': "MATCH (:Artist:VMGRebuildV1 {run_id:$run,id:'itunes:artist:1452734309'})-[:RELEASED {run_id:$run}]->(:Album:VMGRebuildV1 {run_id:$run,id:'itunes:album:1760429691'})-[:CONTAINS {run_id:$run}]->(s:Song:VMGRebuildV1 {run_id:$run}) RETURN count(DISTINCT s) AS value",
        'karik_team_contestants': "MATCH (:Artist:VMGRebuildV1 {run_id:$run,id:'itunes:artist:384038714'})-[:AFFILIATED_WITH {run_id:$run,membership_role:'coach'}]->(t:Collective:VMGRebuildV1 {run_id:$run})<-[:AFFILIATED_WITH {run_id:$run,membership_role:'contestant'}]-(a:Artist:VMGRebuildV1 {run_id:$run}) WHERE t.name='Team Karik' AND t.season=1 RETURN count(DISTINCT a) AS value",
        'mck_coached_by_karik': "MATCH (:Artist:VMGRebuildV1 {run_id:$run,id:'itunes:artist:1533293457'})-[r:COACHED_BY {run_id:$run}]->(:Artist:VMGRebuildV1 {run_id:$run,id:'itunes:artist:384038714'}) WHERE r.season=1 RETURN count(r) AS value",
        'stage_song_performer_paths': "MATCH (:Competition:VMGRebuildV1 {run_id:$run})<-[:STAGE_OF {run_id:$run}]-(:Album:VMGRebuildV1 {run_id:$run})-[:CONTAINS {run_id:$run}]->(:Song:VMGRebuildV1 {run_id:$run})<-[:PERFORMED {run_id:$run}]-(:Artist:VMGRebuildV1 {run_id:$run}) RETURN count(*) AS value",
        'commercial_albums_without_released': "MATCH (a:Album:VMGRebuildV1 {run_id:$run}) WHERE a.album_type <> 'competition_stage' AND NOT EXISTS { MATCH (:Artist:VMGRebuildV1 {run_id:$run})-[:RELEASED {run_id:$run}]->(a) } RETURN count(a) AS value",
        'albums_without_contains': "MATCH (a:Album:VMGRebuildV1 {run_id:$run}) WHERE NOT EXISTS { MATCH (a)-[:CONTAINS {run_id:$run}]->(:Song:VMGRebuildV1 {run_id:$run}) } RETURN count(a) AS value",
    }
    try:
        with GraphDatabase.driver(os.environ['NEO4J_URI'], auth=(user, os.environ['NEO4J_PASSWORD']), connection_timeout=8) as driver:
            driver.verify_connectivity()
            with driver.session(database=os.getenv('NEO4J_DATABASE') or 'neo4j') as session:
                result = {name: dict(session.run(query, run=run_id).single()) for name, query in queries.items()}
        ok = (result['counts'] == {'nodes': expected['nodes'], 'edges': expected['edges']}
              and result['mck_99_songs']['value'] == 16 and result['wxrdie_420ent_songs']['value'] == 17
              and result['karik_team_contestants']['value'] == 9 and result['mck_coached_by_karik']['value'] >= 1
              and result['stage_song_performer_paths']['value'] > 0
              and result['commercial_albums_without_released']['value'] == 0
              and result['albums_without_contains']['value'] == 0)
        receipt = {'run_id': run_id, 'status': 'passed' if ok else 'failed', 'results': result}
        checks = json.loads((out / 'acceptance.json').read_text(encoding='utf-8'))
        checks['P_neo4j_readback'] = ok
        (out / 'acceptance.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception as exc:
        detail = str(exc).lower()
        status = 'blocked_before_authentication_dns' if 'dns resolve' in detail else type(exc).__name__
        receipt = {'run_id': run_id, 'status': status, 'error_type': type(exc).__name__}
    (out / 'neo4j_acceptance.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False))
    if receipt['status'] != 'passed':
        raise SystemExit(2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id', default='vmg-reconciliation-v1.2-002')
    main(parser.parse_args().run_id)
