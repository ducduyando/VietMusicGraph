"""Project evidenced song credits onto an undirected artist network."""

from collections import defaultdict
from itertools import combinations

import networkx as nx

from vietmusicgraph.evaluation.graph_quality import eligibility
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import relationship_id

SONG_CREDITS = frozenset({"PERFORMED", "FEATURED_ON", "PRODUCED", "SONGWRITER_OF"})
POLICIES = {"strict": {"strict"}, "working": {"strict", "working_only"}}


def project_artist_network(preview: dict, policy: str) -> nx.Graph:
    """Keep artist isolates and count each distinctly evidenced shared song once."""
    allowed = POLICIES[policy]
    artists = {node["id"]: node["name"] for node in preview["nodes"] if node["type"] == "Artist"}
    songs = {node["id"] for node in preview["nodes"] if node["type"] == "Song"}
    by_song = defaultdict(lambda: defaultdict(list))
    for edge in preview["edges"]:
        if (
            edge["relation"] in SONG_CREDITS
            and edge["source"] in artists
            and edge["target"] in songs
            and eligibility(edge) in allowed
        ):
            by_song[edge["target"]][edge["source"]].append(edge)

    graph = nx.Graph(snapshot_id=preview["run_id"], policy=policy)
    graph.add_nodes_from((artist_id, {"name": artists[artist_id]}) for artist_id in sorted(artists))
    for product_id, credited in sorted(by_song.items()):
        for left, right in combinations(sorted(credited), 2):
            supporting_rows = credited[left] + credited[right]
            credit = {
                "product_id": product_id,
                "roles": {
                    artist: sorted({edge["relation"] for edge in credited[artist]})
                    for artist in (left, right)
                },
                "relationship_ids": sorted({relationship_id(edge) for edge in supporting_rows}),
                "evidence_ids": sorted(
                    {record["id"] for edge in supporting_rows for record in edge_evidence(edge)}
                ),
            }
            if not graph.has_edge(left, right):
                graph.add_edge(left, right, weight=0, supports=[])
            row = graph[left][right]
            row["supports"].append(credit)
            row["weight"] += 1
    return graph


def network_records(graph: nx.Graph) -> dict:
    edges = []
    for left, right, data in graph.edges(data=True):
        supports = data["supports"]
        edges.append(
            {
                "source": left,
                "target": right,
                "weight": data["weight"],
                "product_ids": [support["product_id"] for support in supports],
                "relationship_ids": sorted(
                    {ref for support in supports for ref in support["relationship_ids"]}
                ),
                "evidence_ids": sorted({ref for support in supports for ref in support["evidence_ids"]}),
                "relations": sorted(
                    {
                        role
                        for support in supports
                        for artist_roles in support["roles"].values()
                        for role in artist_roles
                    }
                ),
                "supports": supports,
            }
        )
    return {
        **graph.graph,
        "nodes": [{"id": key, "name": row["name"]} for key, row in graph.nodes(data=True)],
        "edges": edges,
    }
