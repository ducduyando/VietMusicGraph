"""Traverse only independently verified recording-role credits."""
from collections import defaultdict, deque


def producer_paths(nodes, edges, seed_artist_ids, *, max_depth=2):
    """Artist -> Song -> Producer -> other Song -> other Artist.

    This is a discovery projection only. It never creates graph edges and never
    traverses catalog associations or unreviewed role candidates.
    """
    byid = {n["id"]: n for n in nodes}
    performed_by_song = defaultdict(set)
    songs_by_performer = defaultdict(set)
    produced_by_song = defaultdict(set)
    songs_by_producer = defaultdict(set)
    for edge in edges:
        if edge.get("validation_status") != "role_verified":
            continue
        actor, song = edge["source"], edge["target"]
        if actor not in byid or song not in byid or byid[actor]["type"] != "Artist" or byid[song]["type"] != "Song":
            continue
        if edge["relation"] == "PERFORMED":
            performed_by_song[song].add(actor)
            songs_by_performer[actor].add(song)
        elif edge["relation"] == "PRODUCED":
            produced_by_song[song].add(actor)
            songs_by_producer[actor].add(song)
    queue = deque((seed, 0) for seed in seed_artist_ids if seed in byid)
    visited = set()
    paths = []
    while queue:
        seed, depth = queue.popleft()
        if seed in visited or depth >= max_depth:
            continue
        visited.add(seed)
        for first_song in sorted(songs_by_performer[seed]):
            for producer in sorted(produced_by_song[first_song]):
                for next_song in sorted(songs_by_producer[producer] - {first_song}):
                    for other in sorted(performed_by_song[next_song] - {seed, producer}):
                        path = [seed, first_song, producer, next_song, other]
                        paths.append({"seed_artist": seed, "producer": producer,
                                      "discovered_artist": other, "depth": depth + 1,
                                      "path": " → ".join(path)})
                        if other not in visited:
                            queue.append((other, depth + 1))
    return paths
