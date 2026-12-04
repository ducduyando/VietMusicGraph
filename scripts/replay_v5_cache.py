#!/usr/bin/env python3
"""Exercise v5 offline against v4's observed candidate IDs; not a live crawl."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from vietmusicgraph.bfs_v5 import ArtistFirstBFS, local_v2_base
from vietmusicgraph.normalize import match_key


class ReplayAPI:
    def __init__(self, state):
        self.http = type("Stats", (), {"stats": {"requests": 0}})()
        nodes = {n["id"]: n for n in state["nodes"]}
        self.artists = [n for n in nodes.values() if n["type"] == "Artist" and n["id"].startswith("itunes:artist:")]
        self.songs = defaultdict(list)
        self.albums = defaultdict(list)
        self.tracklists = defaultdict(list)
        for edge in state["edges"]:
            source, target = edge["source"], edge["target"]
            if edge["relation"] == "PERFORMED" and source.startswith("itunes:artist:") and target.startswith("itunes:song:"):
                n = nodes[target]
                self.songs[source.split(":")[-1]].append({"wrapperType": "track", "kind": "song",
                    "artistId": int(source.split(":")[-1]), "trackId": int(target.split(":")[-1]),
                    "trackName": n["name"], "trackViewUrl": n["source_url"]})
            elif edge["relation"] == "RELEASED" and source.startswith("itunes:artist:") and target.startswith("itunes:album:"):
                n = nodes[target]
                self.albums[source.split(":")[-1]].append({"wrapperType": "collection",
                    "artistId": int(source.split(":")[-1]), "collectionId": int(target.split(":")[-1]),
                    "collectionName": n["name"], "collectionViewUrl": n["source_url"], "trackCount": 2})
            elif edge["relation"] == "CONTAINS" and source.startswith("itunes:album:") and target.startswith("itunes:song:"):
                n = nodes[target]
                self.tracklists[source.split(":")[-1]].append({"wrapperType": "track", "kind": "song",
                    "collectionId": int(source.split(":")[-1]), "trackId": int(target.split(":")[-1]),
                    "trackName": n["name"], "trackViewUrl": n["source_url"]})
        # Fill explicit track artistId only when v4 actually had a PERFORMED edge.
        performer = {}
        for aid, records in self.songs.items():
            for r in records:
                performer.setdefault(str(r["trackId"]), int(aid))
        for cid, records in self.tracklists.items():
            for r in records:
                if str(r["trackId"]) in performer:
                    r["artistId"] = performer[str(r["trackId"])]
            album = nodes.get("itunes:album:" + cid)
            records.insert(0, {"wrapperType": "collection", "collectionId": int(cid),
                               "collectionName": album["name"] if album else cid,
                               "trackCount": max(2, len(records))})

    def _return(self, records):
        self.http.stats["requests"] += 1
        return records[:200]

    def search_artist(self, name):
        return self._return([{"artistId": int(n["id"].split(":")[-1]), "artistName": n["name"],
                              "artistViewUrl": n["source_url"]} for n in self.artists
                             if match_key(n["name"]) == match_key(name)])

    def lookup_artist_songs(self, aid, limit=None):
        return self._return(self.songs.get(str(aid), []))

    def lookup_artist_albums(self, aid, limit=None):
        return self._return(self.albums.get(str(aid), []))

    def lookup_album(self, cid, limit=None):
        return self._return(self.tracklists.get(str(cid), []))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-steps", type=int, default=1000)
    args = parser.parse_args()
    v4 = json.loads((ROOT / "data/runs/v4-preview-001/state.json").read_text(encoding="utf-8"))
    base_nodes, base_edges = local_v2_base(ROOT / "data/runs/v4-preview-001/state.json")
    with (ROOT / "config/artists.csv").open(encoding="utf-8", newline="") as file:
        seeds = list(csv.DictReader(file))
    graph = ArtistFirstBFS(base_nodes, base_edges, seeds, carryover=v4.get("pending_names", []),
                           run_id="v5-offline-cache-replay")
    api = ReplayAPI(v4)
    status = "step_limit_reached"
    for _ in range(args.max_steps):
        status = graph.step(api)
        if status != "progress":
            break
    result = graph.report(status)
    result["mode"] = "offline_replay_of_v4_candidate_snapshot_not_live_api"
    result["replay_steps"] = min(args.max_steps, graph.turn)
    result["api_calls"] = 0
    result["simulated_calls"] = graph.api_calls
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
