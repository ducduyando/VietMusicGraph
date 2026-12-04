"""Publish only permitted, verified iTunes-derived facts; preserve recording IDs."""
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5
from .models import Edge, Node
from .catalog_rules import release_kind


def source_entity_id(kind, source_id):
    return f"vmg:{kind.lower()}:{uuid5(NAMESPACE_URL, f'itunes:{kind}:{source_id}')}"


def ingest_collection(collection_id, records, registry, graph, policy):
    policy.require("itunes", "kg_storage")
    albums = [r for r in records if r.get("wrapperType") == "collection" and str(r.get("collectionId")) == str(collection_id)]
    if len(albums) != 1:
        return {"status": "collection_not_verified", "accepted": 0}
    album = albums[0]
    if not album.get("collectionName"):
        return {"status": "collection_name_missing", "accepted": 0}
    url = f"https://itunes.apple.com/lookup?id={collection_id}&entity=song&country=VN"
    basis = policy.sources["itunes"]["basis"]
    tracks = [r for r in records if r.get("wrapperType") == "track" and r.get("kind") == "song"
              and str(r.get("collectionId")) == str(collection_id) and r.get("trackId") and r.get("trackName")]
    kind = release_kind(album, tracks)
    album_node = None
    if kind == "multi_track":
        album_node = Node(source_entity_id("Album", collection_id), "Album", album["collectionName"], "itunes", url, str(collection_id),
                          properties={"storage_rights": "permitted", "usage_basis": basis, "release_date": album.get("releaseDate"), "verification_status": "source_verified"})
        graph.add_node(album_node)
    before = len(graph.edges)
    def add(source, target, relation, record):
        graph.add_edge(Edge(source.id, target.id, relation, url, "itunes", f"Verified collection lookup: {record}", record,
            confidence=0.95, validation_status="rule_accepted", storage_rights="permitted",
            provenance=[{"source_system": "itunes", "source_url": url, "source_record": record,
                         "retrieved_at": datetime.now(timezone.utc).isoformat(), "usage_basis": basis}]))
    artist = registry.by_external("itunes", str(album.get("artistId", "")))
    if album_node and artist and artist.node_type == "Artist" and artist.properties.get("verification_status") == "human_verified":
        graph.add_node(artist)
        add(artist, album_node, "RELEASED", f"itunes:collection:{collection_id}:artist:{album['artistId']}")
    for track in tracks:
        tid = str(track["trackId"])
        song = Node(source_entity_id("Song", tid), "Song", track["trackName"], "itunes", url, tid,
                    properties={"storage_rights": "permitted", "usage_basis": basis, "song_semantics": "itunes_catalog_recording_id",
                                "recording_identity_confirmed": True, "verification_status": "source_verified", "duration_ms": track.get("trackTimeMillis")})
        graph.add_node(song)
        if album_node:
            add(album_node, song, "CONTAINS", f"itunes:collection:{collection_id}:track:{tid}")
        track_artist = registry.by_external("itunes", str(track.get("artistId", "")))
        if track_artist and track_artist.node_type == "Artist" and track_artist.properties.get("verification_status") == "human_verified":
            graph.add_node(track_artist)
            add(track_artist, song, "PERFORMED", f"itunes:track:{tid}:artist:{track['artistId']}")
    return {"status": "accepted_explicit_collection_facts" if kind != "unknown" else "collection_format_unresolved",
            "accepted": len(graph.edges) - before}
