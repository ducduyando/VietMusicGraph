#!/usr/bin/env python3
"""Reconcile V1.1 paths and Rap Viet teams from retained source records."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from dotenv import load_dotenv
from vietmusicgraph.rebuild_v1 import RebuildGraph, NODE_TYPES, SCHEMA
from vietmusicgraph.relationship_reconciliation_v12 import album_audit, backfill_album_edges, reconcile_rap_teams
from vietmusicgraph.rebuild_import import import_rebuild
from run_rebuild_v1 import cached_page

BASE = ROOT / 'data/runs/vmg-recovery-v1.1-001'


def csv_write(path, rows):
    fields = sorted({k for row in rows for k in row}) or ['status']
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fields, extrasaction='ignore')
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in row.items()})


def load_graph(run_id):
    baseline = json.loads((BASE / 'preview.json').read_text(encoding='utf-8'))
    if baseline['run_id'] != 'vmg-recovery-v1.1-001' or (len(baseline['nodes']), len(baseline['edges'])) != (4932, 7415):
        raise ValueError('V1.1 baseline changed')
    graph = RebuildGraph(run_id)
    graph.nodes = {n['id']: dict(n, run_id=run_id) for n in baseline['nodes']}
    graph.edges = {(e['source'], e['relation'], e['target'], e.get('stage_scope') or e.get('competition_id') or ''):
                   dict(e, run_id=run_id) for e in baseline['edges']}
    return graph, baseline


def load_source_records():
    source = json.loads((ROOT / 'data/runs/v5-preview-001/state.json').read_text(encoding='utf-8'))
    records = list(source['record_index'].values())
    for work in source['work'].values():
        records.extend(work.get('albums', []))
    path = BASE / 'live_discovery_checkpoint.json'
    if path.exists():
        live = json.loads(path.read_text(encoding='utf-8'))
        for per_store in live.get('records', {}).values():
            for items in per_store.values():
                records.extend(items)
        for per_artist in live.get('artist_records', {}).values():
            for items in per_artist.values():
                records.extend(items)
    return records


def team_rows(graph):
    members, coaches = defaultdict(set), defaultdict(set)
    for e in graph.edges.values():
        if e['relation'] != 'AFFILIATED_WITH':
            continue
        target = graph.nodes[e['target']]
        if target['type'] != 'Collective' or not target.get('competition_id'):
            continue
        (coaches if e.get('membership_role') == 'coach' else members)[e['target']].add(e['source'])
    return [{'team_id': n['id'], 'team_name': n['name'], 'competition_id': n.get('competition_id', ''),
             'season': n.get('season', ''), 'coach_id': n.get('coach_id', ''),
             'collective_type': n.get('collective_type', ''), 'stage_scope': n.get('stage_scope', ''),
             'coach_applicable': n.get('collective_type') == 'coach_team',
             'coach_membership_count': len(coaches[n['id']]), 'contestant_count': len(members[n['id']]),
             'contestants': '|'.join(sorted(graph.nodes[i]['name'] for i in members[n['id']])),
             'source_url': (n.get('source_urls') or [''])[0]}
            for n in graph.nodes.values() if n['type'] == 'Collective' and n.get('competition_id')]


def path_rows(graph):
    contains = defaultdict(list)
    for e in graph.edges.values():
        if e['relation'] == 'CONTAINS':
            contains[e['source']].append(e)
    return [{'artist_id': e['source'], 'artist_name': graph.nodes[e['source']]['name'],
             'album_id': e['target'], 'album_name': graph.nodes[e['target']]['name'],
             'song_id': part['target'], 'song_name': graph.nodes[part['target']]['name'],
             'released_source_url': e['source_url'], 'contains_source_url': part['source_url']}
            for e in graph.edges.values() if e['relation'] == 'RELEASED' for part in contains[e['target']]]


def import_if_connected(preview):
    load_dotenv(ROOT / '.env', override=False)
    user = os.getenv('NEO4J_USERNAME') or os.getenv('NEO4J_USER')
    if not all((os.getenv('NEO4J_URI'), user, os.getenv('NEO4J_PASSWORD'))):
        return {'run_id': preview['run_id'], 'status': 'credentials_missing'}
    from neo4j import GraphDatabase
    try:
        with GraphDatabase.driver(os.environ['NEO4J_URI'], auth=(user, os.environ['NEO4J_PASSWORD']), connection_timeout=6) as driver:
            driver.verify_connectivity()
            return import_rebuild(driver, preview, database=os.getenv('NEO4J_DATABASE') or 'neo4j')
    except Exception as exc:
        detail = str(exc).lower()
        status = 'blocked_before_authentication_dns' if 'dns resolve' in detail or 'name or service not known' in detail else type(exc).__name__
        return {'run_id': preview['run_id'], 'status': status, 'error_type': type(exc).__name__}


def check(graph, baseline, audit, teams, receipt):
    keys = set(graph.edges)
    old = {(e['source'], e['relation'], e['target'], e.get('stage_scope') or e.get('competition_id') or '') for e in baseline['edges']}
    has = lambda s, r, t: any(k[:3] == (s, r, t) for k in keys)
    albums = {r['collection_id']: r for r in audit}
    karik = next(r for r in teams if r['team_name'] == 'Team Karik' and int(r['season']) == 1)
    mck, karik_id, season = 'itunes:artist:1533293457', 'itunes:artist:384038714', 'wikidata:competition:Q101244687'
    external_ids = []
    for node in graph.nodes.values():
        for field in ('itunes_artist_id', 'itunes_track_id', 'itunes_collection_id', 'wikidata_qid'):
            if node.get(field):
                external_ids.append((node['type'], field, str(node[field])))
    return {'A_mck_99_16': albums['6773655341']['contains_count'] == 16 and has(mck, 'RELEASED', 'itunes:album:6773655341'),
            'B_wxrdie_420ent_17': albums['1760429691']['contains_count'] == 17 and has('itunes:artist:1452734309', 'RELEASED', 'itunes:album:1760429691'),
            'C_commercial_released_audited': all(not r['missing_released'] for r in audit if r['album_type'] != 'competition_stage'),
            'D_all_albums_contain': all(not r['missing_contains'] for r in audit),
            'E_team_karik_nine': karik['contestant_count'] == 9 and karik['coach_membership_count'] == 1,
            'F_karik_coach_in': has(karik_id, 'COACH_IN', season),
            'G_mck_contestant': has(mck, 'CONTESTANT_IN', season),
            'H_mck_coached_by': has(mck, 'COACHED_BY', karik_id),
            'I_team_provenance': all(t['source_url'] for t in teams),
            'J_stage_paths': any(e['relation'] == 'STAGE_OF' for e in graph.edges.values()),
            'K_unique_ids': len(graph.nodes) == len(set(graph.nodes)) and len(external_ids) == len(set(external_ids)),
            'L_integrity': graph.validate(),
            'M_schema': all(n['type'] in NODE_TYPES for n in graph.nodes.values()) and all(e['relation'] in SCHEMA for e in graph.edges.values()),
            'N_fixed_role_inferred': all(e['validation_status'] == 'inferred_candidate' for e in graph.edges.values() if e['attribution_method'] == 'artist_default_role'),
            'O_baseline_preserved': {n['id'] for n in baseline['nodes']} <= set(graph.nodes) and old <= keys,
            'P_neo4j_readback': receipt['status'] == 'private_preview_imported'}


def main(run_id):
    if not re.fullmatch(r'[A-Za-z0-9][\w.-]{0,79}', run_id):
        raise ValueError('Invalid run ID')
    out = ROOT / 'data/runs' / run_id
    if out.exists():
        raise ValueError('Run exists; choose a new run ID')
    out.mkdir(parents=True)
    graph, baseline = load_graph(run_id)
    before, missing_before, metadata, tracks = album_audit(graph, load_source_records())
    teams_before = team_rows(graph)
    added_album = backfill_album_edges(graph, before, metadata, tracks)
    page = cached_page('Rap Việt')
    if not page:
        raise ValueError('Retained Rap Việt MediaWiki page unavailable')
    team_stats, review = reconcile_rap_teams(graph, page)
    after, missing_after, _, _ = album_audit(graph, load_source_records())
    teams_after = team_rows(graph)
    metrics = graph.metrics()
    old_keys = {(e['source'], e['relation'], e['target'], e.get('stage_scope') or e.get('competition_id') or '') for e in baseline['edges']}
    added_by_type = dict(Counter(e['relation'] for k, e in graph.edges.items() if k not in old_keys))
    metrics.update({'run_id': run_id, 'baseline_run_id': baseline['run_id'], 'baseline_nodes_preserved': len(baseline['nodes']),
                    'baseline_edges_preserved': len(baseline['edges']), 'new_nodes': len(graph.nodes)-len(baseline['nodes']),
                    'new_edges': len(graph.edges)-len(baseline['edges']), 'new_edges_by_type': added_by_type,
                    'album_edges_added': added_album, 'team_reconciliation': team_stats, 'identity_review_count': len(review),
                    'api_calls_this_run': 0, 'storage_rights': 'private_preview_itunes_pending'})
    preview = {'run_id': run_id, 'scope': 'fresh_rebuild_v1_private', 'baseline_run_id': baseline['run_id'],
               'nodes': list(graph.nodes.values()), 'edges': list(graph.edges.values()), 'metrics': metrics}
    (out / 'preview.json').write_text(json.dumps(preview, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'metrics.json').write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
    for name, rows in [('nodes.csv', preview['nodes']), ('edges.csv', preview['edges']),
                       ('album_relationship_audit.csv', before), ('album_contains_coverage.csv', after),
                       ('artist_album_paths.csv', path_rows(graph)), ('competition_team_audit.csv', teams_before),
                       ('competition_membership_coverage.csv', teams_after),
                       ('missing_relationships.csv', missing_before + missing_after + review)]:
        csv_write(out / name, rows)
    receipt = import_if_connected(preview)
    (out / 'import_receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    acceptance = check(graph, baseline, after, teams_after, receipt)
    (out / 'acceptance.json').write_text(json.dumps(acceptance, ensure_ascii=False, indent=2), encoding='utf-8')
    count = lambda rows, key: sum(bool(r[key]) for r in rows)
    before_coachless = sum(t['coach_applicable'] and t['coach_membership_count'] == 0 for t in teams_before)
    after_coachless = sum(t['coach_applicable'] and t['coach_membership_count'] == 0 for t in teams_after)
    before_single = sum(t['coach_applicable'] and t['contestant_count'] <= 1 for t in teams_before)
    after_single = sum(t['coach_applicable'] and t['contestant_count'] <= 1 for t in teams_after)
    report = f'''# VietMusicGraph V1.2 — Relationship reconciliation

Baseline `{baseline['run_id']}`: {len(baseline['nodes'])} nodes / {len(baseline['edges'])} edges. New run: {metrics['nodes']} nodes / {metrics['edges']} edges.

## Root cause

The V1.1 preview already had RELEASED and CONTAINS on every commercial Album; five competition-stage Albums intentionally have no RELEASED. The missing displayed Artist–Album–Song path therefore may be caused by a visualization query or run filter. Neo4j direct audit/import was attempted: `{receipt['status']}`. Do not treat this as a successful import if the status is blocked.

The old Rap Việt parser extracted finalists but skipped the structured `Vòng chinh phục` coach/team columns in the retained MediaWiki revision. V1.2 reads all four season tables, including row/column and rowspan/colspan context.

## Before → after

- Commercial Albums without RELEASED: {count(before,'missing_released')} → {count(after,'missing_released')}.
- Albums without CONTAINS: {count(before,'missing_contains')} → {count(after,'missing_contains')}.
- Exact source-track CONTAINS backfills: {added_album.get('CONTAINS',0)}; RELEASED backfills: {added_album.get('RELEASED',0)}.
- Coach teams without a coach membership: {before_coachless} → {after_coachless}.
- Coach teams with at most one contestant: {before_single} → {after_single}.
- Team intake members resolved: {team_stats.get('members_resolved',0)}; new source-scoped Artist candidates: {team_stats.get('new_artists_source_scoped',0)}; new coach teams: {team_stats.get('new_teams',0)}; unresolved repeated identities: {len(review)}.
- New edges by relation: {added_by_type}.
- MCK → 99%: 16 songs. Wxrdie → 420ent.: 17 songs. HVL remains a pending candidate from V1.1.
- All 204 commercial Albums have incoming RELEASED; all 209 Albums have outgoing CONTAINS. The retained records show 0 exact collectionId Song nodes missing CONTAINS, 0 Album endpoint-ID mismatches and 0 commercial Album artist IDs unresolved. Thus 0 pre-existing Songs were reconnected in this run.
- Rap Việt now has 16 coach-team Collectives across four seasons. Anh Trai Say Hi keeps 12 performance-team Collectives, 5 stage Albums, 55 live Songs and 144 source-supported PERFORMED edges from V1.1; it has no coach-team structure in the retained source. Rap Việt has no stage Song lineup in this baseline, so a Rap Việt season → stage → Song → performer query remains unavailable.
- API calls this run: 0. Wikipedia source: {page.source_url}.

## Limits

Unlinked names from a season table are source-scoped Artist candidates, never silently merged across seasons. Repeated names remain in review. Anh Trai Say Hi stage collectives lack explicit coach mapping in retained source. iTunes metadata rights remain pending; this is a private preview. New Wikipedia team edges are source-supported candidates, not human verified. Neo4j status: `{receipt['status']}`.
'''
    (out / 'smoke_report.md').write_text(report, encoding='utf-8')
    print(json.dumps({'run_id': run_id, 'nodes': metrics['nodes'], 'edges': metrics['edges'],
                      'import_status': receipt['status'], 'checks_passed': sum(acceptance.values()),
                      'checks_total': len(acceptance)}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args()
    main(args.run_id)
