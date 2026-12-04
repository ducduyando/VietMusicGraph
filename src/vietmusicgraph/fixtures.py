"""Explicit offline test adapter. Outputs are ineligible for live quality gates."""
import json
from pathlib import Path
from .identity import IdentityRegistry
from .models import Graph, Node
from .wikipedia import parse_page
from .extraction import extract_spotify_fixture, extract_wikipedia


def load_fixture_graph(directory):
    directory = Path(directory)
    entities = json.loads((directory / "entities.json").read_text())
    if entities.get("is_fixture") is not True:
        raise ValueError("Fixture marker missing")
    registry = IdentityRegistry()
    for entity in entities["entities"]:
        track_id = entity.get("spotify_track_id")
        artist_id = entity.get("spotify_id")
        node_id = (f"fixture:spotify:track:{track_id}" if track_id else
                   f"fixture:spotify:artist:{artist_id}" if artist_id else f"fixture:wikipedia:vi:{entity['pageid']}")
        node = Node(node_id, entity["node_type"], entity["name"], "wikipedia",
                    f"https://vi.wikipedia.org/w/index.php?oldid={entity['pageid'] + 1000}", str(entity["pageid"]), True,
                    {"recording_identity_confirmed": entity["node_type"] == "Song"})
        registry.register(node, wiki_titles=[entity["name"]],
                          external_ids=[("wikipedia:vi", entity["pageid"]), ("spotify", artist_id)])
    graph = Graph()
    extract_spotify_fixture(json.loads((directory / "spotify.json").read_text()), registry, graph)
    wiki_data = json.loads((directory / "wikipedia.json").read_text())
    if wiki_data.get("is_fixture") is not True:
        raise ValueError("Fixture marker missing")
    for payload in wiki_data["pages"]:
        extract_wikipedia(parse_page(payload, fixture=True), registry, graph)
    return graph, registry
