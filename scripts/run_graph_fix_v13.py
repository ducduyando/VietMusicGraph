#!/usr/bin/env python3
"""Repair V1.2 display scope and partial Album paths without recrawling."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from vietmusicgraph.rebuild_v1 import RebuildGraph
from vietmusicgraph.graph_repair_v13 import recover_partial_albums, normalize_team_names, uncontained_song_reasons, source_index
from run_reconciliation_v12 import csv_write, load_source_records, team_rows, path_rows, import_if_connected
from vietmusicgraph.relationship_reconciliation_v12 import album_audit

BASE = ROOT / 'data/runs/vmg-reconciliation-v1.2-002'
REGISTRY = ROOT / 'data/runs/vmg-recovery-v1.1-001/collection_registry.csv'


def load_baseline(run_id):
    baseline = json.loads((BASE / 'preview.json').read_text(encoding='utf-8'))
    if baseline['run_id'] != 'vmg-reconciliation-v1.2-002' or (len(baseline['nodes']),len(baseline['edges'])) != (5057,7799):
        raise ValueError('V1.2 baseline changed')
    graph = RebuildGraph(run_id)
    graph.nodes = {n['id']: dict(n,run_id=run_id) for n in baseline['nodes']}
    graph.edges = {(e['source'],e['relation'],e['target'],e.get('stage_scope') or e.get('competition_id') or ''):
                   dict(e,run_id=run_id) for e in baseline['edges']}
    return graph, baseline


def artist_album_coverage(graph):
    contains = defaultdict(set)
    releases = defaultdict(set)
    credits = defaultdict(set)
    for e in graph.edges.values():
        if e['relation'] == 'CONTAINS': contains[e['target']].add(e['source'])
        if e['relation'] == 'RELEASED': releases[e['source']].add(e['target'])
        if e['relation'] in {'PERFORMED','PRODUCED'}: credits[e['source']].add(e['target'])
    return [{'artist_id': n['id'], 'artist_name': n['name'], 'role_song_count': len(credits[n['id']]),
             'songs_in_any_album': sum(bool(contains[s]) for s in credits[n['id']]),
             'songs_in_own_released_album': sum(bool(contains[s] & releases[n['id']]) for s in credits[n['id']]),
             'released_album_count': len(releases[n['id']])}
            for n in graph.nodes.values() if n['type'] == 'Artist']


def unlinked_song_rows(graph, records, registry_rows):
    _, by_collection = source_index(records)
    by_track = {tid: record for tracks in by_collection.values() for tid, record in tracks.items()}
    registry = {row['collection_id']: row for row in registry_rows}
    connected = {e['target'] for e in graph.edges.values() if e['relation'] == 'CONTAINS'}
    result = []
    for node in graph.nodes.values():
        if node['type'] != 'Song' or node['id'] in connected:
            continue
        record = by_track.get(str(node.get('itunes_track_id') or ''), {})
        cid = str(record.get('collectionId') or '')
        status = registry.get(cid, {}).get('recovery_status', '')
        reason = ('one_track_single' if int(record.get('trackCount') or 0) == 1 else
                  'multi_' + (status or 'source_record_missing'))
        action = ('none_by_single_policy' if reason == 'one_track_single' else
                  'lookup_collection_vn_us' if status == 'pending_retry' and
                  registry.get(cid, {}).get('failure_reason') != 'release_type_conflict_multi_track_title_single' else
                  'manual_release_type_review' if status == 'pending_retry' else
                  'artist_identity_review' if status == 'resolved_partial' else 'source_review')
        result.append({'song_id': node['id'], 'song_title': node['name'], 'collection_id': cid,
                       'collection_title': record.get('collectionName', ''),
                       'source_track_count': record.get('trackCount', ''), 'registry_status': status,
                       'registry_failure_reason': registry.get(cid, {}).get('failure_reason', ''),
                       'reason': reason, 'next_action': action,
                       'source_url': record.get('trackViewUrl', '')})
    return result


def check(graph, baseline, partial_audit, team_changes, album_rows):
    old_nodes = {n['id'] for n in baseline['nodes']}
    old_edges = {(e['source'],e['relation'],e['target'],e.get('stage_scope') or e.get('competition_id') or '') for e in baseline['edges']}
    names = [n['name'] for n in graph.nodes.values() if n['type']=='Collective' and n.get('competition_id')]
    return {'baseline_nodes_preserved': old_nodes <= set(graph.nodes),
            'baseline_edges_preserved': old_edges <= set(graph.edges),
            'no_new_song_artist_competition': all(n['type']=='Album' for n in graph.nodes.values() if n['id'] not in old_nodes),
            'all_new_albums_partial': all(not graph.nodes[r['album_id']]['tracklist_complete'] for r in partial_audit if r['status']=='materialized_partial'),
            'every_album_has_contains': all(r['contains_count']>0 for r in album_rows),
            'team_names_scoped': all(n.startswith('Team ') and ' mùa ' in n for n in names),
            'team_names_unique': len(names)==len(set(names)),
            'schema_integrity': graph.validate(),
            'no_cataloglink_or_event': all(n['type'] not in {'Event','VMGCatalogLink'} for n in graph.nodes.values()) and all(e['relation']!='VMGCatalogLink' for e in graph.edges.values()),
            'no_role_status_promotion': all(e['validation_status']=='inferred_candidate' for e in graph.edges.values() if e['attribution_method']=='artist_default_role')}


def main(run_id):
    if not re.fullmatch(r'[A-Za-z0-9][\w.-]{0,79}',run_id): raise ValueError('Invalid run ID')
    out=ROOT/'data/runs'/run_id
    if out.exists(): raise ValueError('Run already exists; choose a new ID')
    out.mkdir(parents=True)
    graph,baseline=load_baseline(run_id)
    records=load_source_records()
    import csv
    registry=list(csv.DictReader(REGISTRY.open(encoding='utf-8',newline='')))
    before_reasons=uncontained_song_reasons(graph,records,registry)
    before_coverage=artist_album_coverage(graph)
    before_album_audit,_,_,_=album_audit(graph,records)
    partial_audit,added=recover_partial_albums(graph,registry,records)
    team_changes=normalize_team_names(graph)
    after_reasons=uncontained_song_reasons(graph,records,registry)
    after_coverage=artist_album_coverage(graph)
    after_album_audit,_,_,_=album_audit(graph,records)
    unlinked_audit=unlinked_song_rows(graph,records,registry)
    checks=check(graph,baseline,partial_audit,team_changes,after_album_audit)
    if not all(checks.values()): raise ValueError('Offline integrity check failed: '+str(checks))
    metrics=graph.metrics()
    metrics.update({'run_id':run_id,'baseline_run_id':baseline['run_id'],'new_nodes':len(graph.nodes)-len(baseline['nodes']),
                    'new_edges':len(graph.edges)-len(baseline['edges']),'partial_album_recovery':added,
                    'partial_status_counts':dict(Counter(r['status'] for r in partial_audit)),
                    'uncontained_song_reasons_before':before_reasons,'uncontained_song_reasons_after':after_reasons,
                    'team_names_canonicalized':len(team_changes),'api_calls_this_run':0,
                    'rights_status':'private_preview_itunes_pending'})
    preview={'run_id':run_id,'scope':'fresh_rebuild_v1_private','baseline_run_id':baseline['run_id'],
             'nodes':list(graph.nodes.values()),'edges':list(graph.edges.values()),'metrics':metrics}
    (out/'preview.json').write_text(json.dumps(preview,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf-8')
    for name,rows in [('nodes.csv',preview['nodes']),('edges.csv',preview['edges']),
                      ('partial_album_recovery.csv',partial_audit),('team_name_changes.csv',team_changes),
                      ('album_audit_before.csv',before_album_audit),('album_audit_after.csv',after_album_audit),
                      ('artist_album_coverage_before.csv',before_coverage),('artist_album_coverage_after.csv',after_coverage),
                      ('artist_album_paths.csv',path_rows(graph)),('competition_team_coverage.csv',team_rows(graph))]:
        csv_write(out/name,rows)
    csv_write(out/'unlinked_song_audit.csv',unlinked_audit)
    receipt=import_if_connected(preview)
    (out/'import_receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    checks['neo4j_import_and_readback']=receipt['status']=='private_preview_imported'
    (out/'acceptance.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
    old_coverage={r['artist_id']:r for r in before_coverage}; new_coverage={r['artist_id']:r for r in after_coverage}
    selected=[]
    _, tracks_by_collection = source_index(records)
    source_tracks = {tid: record for collection in tracks_by_collection.values() for tid, record in collection.items()}
    registry_status = {row['collection_id']: row['recovery_status'] for row in registry}
    contains_targets = {e['target'] for e in graph.edges.values() if e['relation'] == 'CONTAINS'}
    for aid in ['itunes:artist:1533293457','itunes:artist:1452734309','itunes:artist:384038714']:
        a,b=old_coverage[aid],new_coverage[aid]
        missing_songs={e['target'] for e in graph.edges.values() if e['source']==aid and e['relation'] in {'PERFORMED','PRODUCED'}}-contains_targets
        reasons=Counter()
        for sid in missing_songs:
            record=source_tracks.get(sid.rsplit(':',1)[-1],{})
            reasons['single' if int(record.get('trackCount') or 0)==1 else 'multi_'+registry_status.get(str(record.get('collectionId')),'unknown')]+=1
        selected.append(f"- {a['artist_name']}: {a['songs_in_any_album']}/{a['role_song_count']} → {b['songs_in_any_album']}/{b['role_song_count']} role-associated Songs in an Album; remaining {dict(reasons)}.")
    report=f'''# VietMusicGraph V1.3 — Album connectivity and Team name repair

## Root cause

V1.2's 209 Albums already had all expected RELEASED/CONTAINS among their retained source tracks. Neo4j's V1.2 readback separately confirmed MCK → 99% → 16 Songs and Wxrdie → 420ent. → 17 Songs. Neo4j Browser defaults `recordLimit` and `maxVizNodes` to 1000 each (https://neo4j.com/docs/browser/operations/browser-settings/), so a full graph query can omit paths from its rendering; it is not proof those specific edges are absent.

The importer namespaces every node by `(run_id,id)` and keeps older snapshots. An unfiltered `MATCH (n) RETURN n` can mix copies of the same Artist/Album/Song from V1.1 and V1.2; edges never cross run IDs. Every visualization query must select the same run ID on nodes and relationships and return a path (`RETURN p`) to show CONTAINS explicitly.

The real gap was Songs belonging to multi-track collections that V1.1 held back until a complete tracklist arrived. Of {sum(before_reasons.values())} Songs without CONTAINS, the source records classify {before_reasons.get('one_track_single_song_only',0)} as one-track singles and {sum(v for k,v in before_reasons.items() if k.startswith('multi_'))} as multi-track collection candidates. Team captions mixed `Team`/`Đội` and omitted season/stage even though team IDs were season scoped.

## Repair

- Baseline preserved: {len(baseline['nodes'])} nodes and {len(baseline['edges'])} edges. New preview: {metrics['nodes']} nodes and {metrics['edges']} edges.
- {added.get('Album',0)} partial multi-track Albums materialized from exact collection IDs, source Album metadata and resolved Artist IDs; {added.get('CONTAINS',0)} exact Song links and {added.get('RELEASED',0)} release associations added. Their `tracklist_complete=false` is explicit. No new Song or Artist was created.
- 28 team captions normalized to `Team <name> — <series> mùa <number>`; performance teams also include Live Stage. All team node IDs and relationship endpoints remain unchanged.
- Songs without CONTAINS: {sum(before_reasons.values())} → {sum(after_reasons.values())}. Remaining reasons: {after_reasons}.
- Remaining actions from `unlinked_song_audit.csv`: {dict(Counter(row['next_action'] for row in unlinked_audit))}. These are Song counts, not new graph edges. The 571 lookup candidates span {len({row['collection_id'] for row in unlinked_audit if row['next_action']=='lookup_collection_vn_us'})} collection IDs; they require a targeted VN/US source lookup before any further Album creation.
- MCK/99% and Wxrdie/420ent. paths remain intact. Representative Artist coverage:\n{chr(10).join(selected)}
- Partial Album source rejects: {dict(Counter(r['reason'] for r in partial_audit if r['status']!='materialized_partial'))}. No API requests were made in this cache-only repair.

## Limits

Partial Albums show only observed source tracks; missing tracks are not invented. Pending or ambiguous collection IDs remain in the V1.1 registry. A one-track single remains a Song without Album. Existing role edges still carry their original candidate status. Storage/redistribution rights for iTunes metadata remain pending; this is a private preview. Neo4j import/readback status: `{receipt['status']}`.
'''
    (out/'smoke_report.md').write_text(report,encoding='utf-8')
    print(json.dumps({'run_id':run_id,'nodes':metrics['nodes'],'edges':metrics['edges'],'added':added,
                      'team_names_canonicalized':len(team_changes),'import_status':receipt['status'],
                      'offline_checks_passed':sum(v for k,v in checks.items() if k!='neo4j_import_and_readback')},ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id',required=True)
    main(parser.parse_args().run_id)
