from collections import Counter, defaultdict
from itertools import combinations
import random
from .models import NODE_TYPES, SCHEMA


def calculate_metrics(graph):
    nodes, edges = list(graph.nodes.values()), list(graph.edges.values())
    by_type = Counter(n.node_type for n in nodes)
    by_relation = Counter(e.relation for e in edges)
    touched = {end for e in edges for end in (e.source, e.target)}
    artists = {n.id for n in nodes if n.node_type == "Artist"}
    songs = {n.id for n in nodes if n.node_type == "Song"}
    participants = defaultdict(set)
    performer_roles = defaultdict(set)
    for edge in edges:
        if edge.target in songs and graph.nodes[edge.source].node_type == "Artist":
            participants[edge.target].add(edge.source)
        if edge.relation in {"PERFORMED", "FEATURED_ON"}:
            performer_roles[edge.target].add(edge.source)
    # Derived pairs do not enter the edge CSV or original graph edge total.
    pairs = {pair for people in performer_roles.values() for pair in combinations(sorted(people), 2)}
    attempts = graph.node_attempts + graph.edge_attempts
    duplicates = graph.duplicate_nodes + graph.duplicate_edges
    role_coverage = {role: sum(any(e.relation == role and e.target == sid for e in edges) for sid in songs)
                     for role in ["PERFORMED", "FEATURED_ON", "PRODUCED", "SONGWRITER_OF"]}
    credited_songs = [n for n in nodes if n.node_type == "Song" and "artist_credit_ids" in n.properties]
    safe_ratio = lambda a, b: a / b if b else None
    return {
        "total_nodes": len(nodes), "total_edges": len(edges),
        "nodes_per_type": {t: by_type[t] for t in NODE_TYPES},
        "edges_per_relation": {r: by_relation[r] for r in SCHEMA},
        "active_relation_types": len(by_relation), "unique_artist_count": len(artists), "unique_song_count": len(songs),
        "song_touching_edges": sum(e.source in songs or e.target in songs for e in edges),
        "edges_touching_song_per_unique_song": safe_ratio(sum(e.source in songs or e.target in songs for e in edges), len(songs)),
        "artist_connected_ratio": safe_ratio(len(artists & touched), len(artists)),
        "isolated_node_ratio": safe_ratio(len(nodes) - len(touched), len(nodes)),
        "duplicate_ratio": safe_ratio(duplicates, attempts),
        "duplicate_ratio_definition": "duplicate insertion attempts / all node and edge insertion attempts; shared endpoints count as repeated attempts",
        "duplicate_node_attempts": graph.duplicate_nodes, "duplicate_edge_attempts": graph.duplicate_edges,
        "exported_duplicate_nodes": 0, "exported_duplicate_edges": 0,
        "percentage_songs_with_multiple_artists": safe_ratio(100 * sum(len(participants[s]) > 1 for s in songs), len(songs)),
        "multiple_artists_definition": "distinct artists with any evidenced song relation, including producer/songwriter",
        "percentage_songs_with_multiple_performers": safe_ratio(100 * sum(len(performer_roles[s]) > 1 for s in songs), len(songs)),
        "percentage_spotify_tracks_with_multiple_artist_credits": safe_ratio(100 * sum(len(set(n.properties["artist_credit_ids"])) > 1 for n in credited_songs), len(credited_songs)),
        "unique_artist_artist_collaboration_pairs": len(pairs),
        "projection": {"definition": "undirected unique co-performer pairs sharing an evidenced PERFORMED/FEATURED_ON song",
                       "pairs": [list(p) for p in sorted(pairs)], "included_in_original_edges": False},
        "source_coverage": {"nodes": dict(Counter(n.source_system for n in nodes)),
                            "edges": dict(Counter(e.source_system for e in edges))},
        "missing_credit_statistics": {"song_count": len(songs),
            "songs_without_evidenced_role": {role: len(songs) - value for role, value in role_coverage.items()},
            "spotify_public_api_producer_credit": "not_provided_by_used_endpoints",
            "spotify_public_api_songwriter_credit": "not_provided_by_used_endpoints",
            "absence_of_credit_means_absent_role": False},
        "fixture_nodes": sum(n.is_fixture for n in nodes), "fixture_edges": sum(e.is_fixture for e in edges),
    }


def stratified_sample(edges, *, size=40, seed=20261104):
    groups = defaultdict(list)
    rng = random.Random(seed)
    for edge in sorted(edges, key=lambda e: e.id):
        groups[edge.relation].append(edge)
    for group in groups.values():
        rng.shuffle(group)
    sample = []
    while len(sample) < size and any(groups.values()):
        for relation in sorted(groups):
            if groups[relation] and len(sample) < size:
                sample.append(groups[relation].pop())
    return sample
