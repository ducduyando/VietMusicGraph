"""Deterministic graph-derived reference questions and evidence paths."""

from collections import defaultdict, deque
from hashlib import sha256
from itertools import combinations
import random

from vietmusicgraph.knowledge_graph.evidence import edge_evidence

PERFORMANCE = {"PERFORMED", "FEATURED_ON"}
MUSIC_ROLES = PERFORMANCE | {"PRODUCED", "SONGWRITER_OF"}
COMPETITION = {"CONTESTANT_IN", "JUDGE_IN", "COACH_IN"}
PATH_ROLES = MUSIC_ROLES | {"CONTAINS", "RELEASED", "AFFILIATED_WITH"}
REFERENCE_VERSION = "snapshot-qa-v1"


def _record(
    graph,
    question,
    family,
    intent,
    targets=(),
    answers=(),
    paths=(),
    hops=0,
    number=None,
    answerable=True,
    analytics=False,
):
    identity = sha256(f"{REFERENCE_VERSION}\0{question}".encode("utf-8")).hexdigest()[:16]
    facts = {identifier for path in paths for identifier in path["relationship_ids"]}
    explicit = [edge for identifier in sorted(facts) for edge in edge_evidence(graph.edges[identifier])]
    names = [graph.nodes[item]["name"] for item in answers]
    return {
        "question_id": identity,
        "question": question,
        "question_type": family,
        "intent": intent,
        "required_hops": hops,
        "target_entities": list(targets),
        "reference_entities": list(answers),
        "reference_answer": number if number is not None else names if answerable else None,
        "reference_number": number,
        "paths": list(paths),
        "reference_edge_ids": sorted(facts),
        "evidence_ids": sorted({row["id"] for row in explicit}),
        "reference_source_urls": sorted({row["source_url"] for row in explicit}),
        "snapshot_id": graph.snapshot_id,
        "answerable": answerable,
        "uses_analytics": analytics,
        "reference_method": "deterministic_graph_queries",
        "group": "|".join(sorted(targets)) if targets else question,
    }


def _pattern_paths(graph, rows):
    return [graph.path_record(nodes, edges) for nodes, edges in rows]


def _pairs(catalog):
    out = defaultdict(dict)
    for product, artists in sorted(catalog.items()):
        for a, b in combinations(sorted(artists), 2):
            out[a, b].setdefault(product, (artists[a], artists[b]))
    return out


def _indexes(graph):
    performing = defaultdict(dict)
    credits = defaultdict(dict)
    competition = defaultdict(dict)
    producers = defaultdict(dict)
    for edge_id, edge in graph.edges.items():
        a, b, relation = edge["source"], edge["target"], edge["relation"]
        if relation in PERFORMANCE:
            performing[b].setdefault(a, edge_id)
        if relation in MUSIC_ROLES:
            credits[b].setdefault(a, edge_id)
        if relation in COMPETITION:
            competition[b].setdefault(a, edge_id)
        if relation == "PRODUCED":
            producers[a].setdefault(b, edge_id)
    return performing, credits, competition, producers


def _artist_name(graph, identifier):
    return graph.nodes[identifier]["name"].replace('"', "'")


def _single(graph, performing, rng):
    template = (
        'Ai trình bày ca khúc "{song}" trong đồ thị?',
        'Giọng ca nào được gắn với bài hát "{song}"?',
        'Liệt kê các nghệ sĩ đã biểu diễn "{song}".',
    )
    rows = []
    for song, artists in sorted(performing.items()):
        name = _artist_name(graph, song)
        if len(artists) > 12 or len(graph.lookup(name, "Song")) != 1:
            continue
        names = sorted(artists)
        paths = _pattern_paths(graph, [((song, artist), (artists[artist],)) for artist in names])
        rows.append(
            _record(
                graph,
                rng.choice(template).format(song=name),
                "single_hop",
                "credits",
                (song,),
                names,
                paths,
                1,
            )
        )
    return rows


def _pair_questions(graph, catalog, *, relations, templates, rng):
    rows = []
    for (a, b), values in sorted(_pairs(catalog).items()):
        names = [_artist_name(graph, item) for item in (a, b)]
        if len(values) > 12 or any(len(graph.lookup(name, "Artist")) != 1 for name in names):
            continue
        path = _pattern_paths(graph, [((a, product, b), ids) for product, ids in sorted(values.items())])
        rows.append(
            _record(
                graph,
                rng.choice(templates).format(a=names[0], b=names[1]),
                "two_hop",
                relations,
                (a, b),
                sorted(values),
                path,
                2,
            )
        )
    return rows


def _production(graph, performing, producers, rng):
    by_pair = defaultdict(dict)
    for producer, songs in sorted(producers.items()):
        candidates = [
            (song, artist, producer_edge, performer_edge)
            for song, producer_edge in sorted(songs.items())
            for artist, performer_edge in sorted(performing[song].items())
            if artist != producer
        ]
        for a, b in combinations(candidates, 2):
            if a[0] == b[0] or a[1] == b[1]:
                continue
            left, right = sorted((a, b), key=lambda row: row[1])
            by_pair[left[1], right[1]].setdefault(
                producer,
                ((left[1], left[0], producer, right[0], right[1]), (left[3], left[2], right[2], right[3])),
            )
    rows = []
    templates = (
        '"{a}" và "{b}" có nhà sản xuất chung nào qua hai bài khác nhau?',
        'Tìm nhà sản xuất chung giữa "{a}" và "{b}" trong ảnh chụp.',
    )
    for (a, b), producer_rows in sorted(by_pair.items()):
        names = [_artist_name(graph, item) for item in (a, b)]
        if len(producer_rows) > 12 or any(len(graph.lookup(name, "Artist")) != 1 for name in names):
            continue
        winners = sorted(producer_rows)
        rows.append(
            _record(
                graph,
                rng.choice(templates).format(a=names[0], b=names[1]),
                "multi_hop",
                "shared_producers",
                (a, b),
                winners,
                _pattern_paths(graph, [producer_rows[node] for node in winners]),
                4,
            )
        )
    return rows


def _three_hop(graph, rng):
    adjacency = defaultdict(list)
    for key, edge in graph.edges.items():
        if edge["relation"] in PATH_ROLES:
            adjacency[edge["source"]].append((edge["target"], key))
            adjacency[edge["target"]].append((edge["source"], key))
    artists = [
        node
        for node in sorted(adjacency)
        if graph.nodes[node]["type"] == "Artist"
        and len(graph.lookup(_artist_name(graph, node), "Artist")) == 1
    ]
    rng.shuffle(artists)
    rows = []
    seen_pairs = set()
    for source in artists[:100]:
        paths = {source: ((source,), ())}
        queue = deque([source])
        while queue:
            current = queue.popleft()
            chain, ids = paths[current]
            if len(ids) == 3:
                continue
            for target, key in sorted(adjacency[current]):
                if target not in paths:
                    paths[target] = ((*chain, target), (*ids, key))
                    queue.append(target)
        destinations = [target for target in artists if target in paths and len(paths[target][1]) == 3]
        rng.shuffle(destinations)
        for target in destinations[:3]:
            pair = tuple(sorted((source, target)))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            a, b = _artist_name(graph, source), _artist_name(graph, target)
            text = rng.choice(
                (
                    f'Có đường đi nào nối "{a}" và "{b}" qua sản phẩm âm nhạc?',
                    f'Tìm đường đi giữa "{a}" và "{b}" trong đồ thị âm nhạc.',
                )
            )
            rows.append(
                _record(
                    graph,
                    text,
                    "multi_hop",
                    "path",
                    (source, target),
                    (),
                    _pattern_paths(graph, [paths[target]]),
                    3,
                )
            )
    return rows


def _measured(service, rng):
    if not service.analytics:
        return [], []
    graph = service.repository
    artists = service.analytics["artists"]
    ordered = sorted(artists, key=lambda row: (-float(row["pagerank"]), row["id"]))
    ranking = [
        _record(
            graph,
            f"Top {k} PageRank trong mạng cộng tác là ai?",
            "ranking_comparison",
            "ranking",
            answers=[row["id"] for row in ordered[:k]],
            analytics=True,
        )
        for k in range(2, 11)
    ]
    by_community = defaultdict(list)
    for artist in artists:
        by_community[artist["community"]].append(artist)
    communities = []
    for members in by_community.values():
        if len(members) < 2:
            continue
        ordered_members = sorted(members, key=lambda row: (-float(row["community_pagerank"]), row["id"]))
        representative = ordered_members[0]["id"]
        for artist in ordered_members:
            identifier = artist["id"]
            name = _artist_name(graph, identifier)
            if len(graph.lookup(name, "Artist")) == 1:
                text = rng.choice(
                    (
                        f'Ai đại diện cho cộng đồng của "{name}" theo PageRank nội bộ?',
                        f'"{name}" thuộc cộng đồng nào trong mạng cộng tác và ai đại diện?',
                    )
                )
                communities.append(
                    _record(
                        graph,
                        text,
                        "community",
                        "community",
                        (identifier,),
                        (representative,),
                        analytics=True,
                    )
                )
    return ranking, communities


def _counts(graph, performing):
    by_artist = defaultdict(dict)
    for song, performers in performing.items():
        for artist, edge_id in performers.items():
            by_artist[artist][song] = edge_id
    result = []
    for artist, songs in sorted(by_artist.items()):
        name = _artist_name(graph, artist)
        if not songs or len(graph.lookup(name, "Artist")) != 1:
            continue
        paths = _pattern_paths(graph, [((artist, node), (key,)) for node, key in sorted(songs.items())[:12]])
        text = f'"{name}" đã trình bày bao nhiêu ca khúc khác nhau trong ảnh chụp?'
        result.append(
            _record(
                graph,
                text,
                "ranking_comparison",
                "count_songs",
                (artist,),
                paths=paths,
                hops=1,
                number=len(songs),
            )
        )
    artists = sorted(by_artist)
    for a, b in zip(artists[::2], artists[1::2], strict=False):
        names = [_artist_name(graph, item) for item in (a, b)]
        if any(len(graph.lookup(name, "Artist")) != 1 for name in names):
            continue
        pairs = [
            ((artist, song), (edge_id,))
            for artist in (a, b)
            for song, edge_id in sorted(by_artist[artist].items())[:6]
        ]
        text = f'So sánh số ca khúc đã biểu diễn của "{names[0]}" và "{names[1]}".'
        result.append(
            _record(
                graph,
                text,
                "ranking_comparison",
                "comparison",
                (a, b),
                paths=_pattern_paths(graph, pairs),
                hops=1,
                number=[len(by_artist[a]), len(by_artist[b])],
            )
        )
    return result


def _negative(graph):
    rows = []
    seen = set()
    for row in graph.nodes.values():
        if row["type"] != "Song" or row["name"] in seen:
            continue
        seen.add(row["name"])
        name = _artist_name(graph, row["id"])
        exact = [item for item in graph.lookup(name, "Song") if item["match"] == "exact_or_alias"]
        if len(exact) >= 2:
            rows.append(
                _record(
                    graph,
                    f'Ai trình bày ca khúc "{name}"?',
                    "insufficient_evidence",
                    "credits",
                    answerable=False,
                )
            )
        if len(rows) >= 10:
            break
    for sequence in range(12):
        text = f'Ai trình bày bài hát "__outside_snapshot_{sequence + 1:02d}__"?'
        rows.append(_record(graph, text, "insufficient_evidence", "credits", answerable=False))
    return rows


def make_questions(service, *, seed=20261209):
    """References are constructed independently of production routing and ranked retrieval."""
    graph = service.repository
    rng = random.Random(seed)
    performing, credits, competition, producers = _indexes(graph)
    shared = _pair_questions(
        graph,
        credits,
        relations="shared_products",
        templates=(
            '"{a}" và "{b}" có ca khúc chung nào?',
            'Tìm sản phẩm chung ghi trong đồ thị cho "{a}" và "{b}".',
        ),
        rng=rng,
    )
    affiliated = _pair_questions(
        graph,
        competition,
        relations="shared_competitions",
        templates=('"{a}" và "{b}" cùng tham gia cuộc thi nào?', '"{a}" và "{b}" có chung cuộc thi nào?'),
        rng=rng,
    )
    ranking, communities = _measured(service, rng)

    def sample(rows, k):
        return rng.sample(rows, min(k, len(rows)))

    groups = [
        sample(_single(graph, performing, rng), 30),
        sample(shared, 22) + sample(affiliated, 8),
        sample(_production(graph, performing, producers, rng), 18) + sample(_three_hop(graph, rng), 12),
        sample(ranking, 8) + sample(_counts(graph, performing), 12 if ranking else 20),
        sample(communities, 20),
        sample(_negative(graph), 20),
    ]
    result, admitted = [], set()
    for group in groups:
        for record in group:
            if record["question_id"] in admitted:
                continue
            admitted.add(record["question_id"])
            partition_hash = sha256(f"{seed}:{record['group']}".encode("utf-8")).digest()[0]
            record["split"] = "development" if partition_hash < 77 else "test"
            result.append(record)
    return result
