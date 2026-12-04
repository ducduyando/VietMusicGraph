"""Competition-guided entry points for the existing Artist-first BFS frontier."""
from collections import defaultdict

ROLE_RELATIONS = {"PERFORMED", "FEATURED_ON", "PRODUCED", "SONGWRITER_OF"}
COMPETITION_RELATIONS = {"CONTESTANT_IN", "COACH_IN", "JUDGE_IN"}


def competition_discovery_queue(nodes, edges):
    by_id = {n["id"]: n for n in nodes}
    music_artists = {e["source"] for e in edges if e["relation"] in ROLE_RELATIONS}
    roles = defaultdict(list)
    for edge in edges:
        if edge["relation"] in COMPETITION_RELATIONS and edge["source"] in by_id:
            roles[edge["source"]].append(edge)
    queue = []
    for artist_id, memberships in roles.items():
        artist = by_id[artist_id]
        if artist["type"] != "Artist":
            continue
        queue.append({"artist_id": artist_id, "artist_name": artist["name"],
                      "itunes_artist_id": artist_id.rsplit(":", 1)[-1] if artist_id.startswith("itunes:artist:") else "",
                      "priority": 0 if artist_id not in music_artists else 1,
                      "has_semantic_song_edge": artist_id in music_artists,
                      "competition_ids": sorted({e["target"] for e in memberships}),
                      "competition_relations": sorted({e["relation"] for e in memberships}),
                      "source_urls": sorted({e["source_url"] for e in memberships if e.get("source_url")}),
                      "status": "queued"})
    return sorted(queue, key=lambda r: (r["priority"], r["artist_name"].casefold(), r["artist_id"]))


def competition_catalog_proposals(queue, adapter, *, max_artists=3):
    """Discover only; catalog artistId never creates a role edge or Song node."""
    proposals = []
    crawled = 0
    for item in queue:
        if crawled >= max_artists:
            break
        if not item["itunes_artist_id"]:
            continue
        songs = adapter.lookup_artist_songs(item["itunes_artist_id"], limit=200)
        albums = adapter.lookup_artist_albums(item["itunes_artist_id"], limit=200)
        proposals.append({"artist_id": item["artist_id"],
                          "competition_ids": item["competition_ids"],
                          "song_candidates": ["itunes:song:" + str(s["trackId"]) for s in songs
                                              if s.get("wrapperType") == "track" and s.get("trackId")
                                              and str(s.get("artistId")) == item["itunes_artist_id"]],
                          "album_candidates": ["itunes:album:" + str(a["collectionId"]) for a in albums
                                               if a.get("wrapperType") == "collection" and a.get("collectionId")],
                          "status": "catalog_discovery_only_role_unresolved",
                          "discovery_path": [item["competition_ids"][0], item["artist_id"]]})
        crawled += 1
    return proposals
