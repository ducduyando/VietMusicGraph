"""Optional Apple catalog -> KG boundary. Closed unless KG storage rights exist."""
from datetime import datetime, timezone
from .models import Edge, Node


def ingest_apple_catalog(albums, tracks_by_album, registry, graph, policy):
    policy.require("apple_music", "kg_storage")
    basis = policy.sources["apple_music"]["basis"]
    for album in albums:
        aid = album["id"]
        attrs = album.get("attributes", {})
        if album.get("type") != "albums" or not attrs.get("name"):
            continue
        url = f"https://music.apple.com/vn/album/{aid}"
        album_node = Node(f"apple:vn:album:{aid}", "Album", attrs["name"], "apple_music", url, aid,
                          properties={"storage_rights": "permitted", "usage_basis": basis, "release_date": attrs.get("releaseDate")})
        graph.add_node(album_node)

        def fact(source, target, relation, evidence, record):
            graph.add_edge(Edge(source.id, target.id, relation, url, "apple_music", evidence, record,
                confidence=0.95, validation_status="rule_accepted", storage_rights="permitted",
                provenance=[{"source_system": "apple_music", "source_url": url, "source_record": record,
                             "retrieved_at": datetime.now(timezone.utc).isoformat(), "usage_basis": basis}]))

        for credit in album.get("relationships", {}).get("artists", {}).get("data", []):
            artist = registry.by_external("apple_music", credit.get("id", ""))
            if artist and artist.node_type == "Artist" and artist.properties.get("verification_status") == "human_verified":
                graph.add_node(artist)
                fact(artist, album_node, "RELEASED", f"Explicit album artists relationship: {credit['id']}", f"apple:vn:album:{aid}:artists:{credit['id']}")
        for track in tracks_by_album.get(aid, []):
            attrs = track.get("attributes", {})
            if track.get("type") != "songs" or not attrs.get("name"):
                continue
            tid = track["id"]
            song = Node(f"apple:vn:song:{tid}", "Song", attrs["name"], "apple_music", f"https://music.apple.com/vn/song/{tid}", tid,
                        properties={"storage_rights": "permitted", "usage_basis": basis, "song_semantics": "catalog_recording",
                                    "recording_identity_confirmed": True, "isrc": attrs.get("isrc"), "duration_ms": attrs.get("durationInMillis")})
            graph.add_node(song)
            fact(album_node, song, "CONTAINS", f"Album tracklist explicitly lists catalog song {tid}", f"apple:vn:album:{aid}:tracks:{tid}")
            # artistName/composerName are text credits, not disambiguated role IDs.
            # No PERFORMED/FEATURED_ON/PRODUCED/SONGWRITER_OF inferred here.
