"""Artist-first private BFS preview. All catalog edges remain candidates."""
from collections import Counter, defaultdict
from pathlib import Path
import json

from .bfs_v4 import BFSExpansion
from .catalog_rules import featured_names, release_kind
from .normalize import match_key


def local_v2_base(v4_state_path):
    """Read only v2 members embedded in the immutable v4 checkpoint for offline dry runs."""
    state = json.loads(Path(v4_state_path).read_text(encoding="utf-8"))
    ids = set(state["base_node_ids"])
    keys = set(state["base_edge_keys"])
    nodes = [n for n in state["nodes"] if n["id"] in ids]
    edges = [e for e in state["edges"] if BFSExpansion.edge_key(e) in keys]
    if len(nodes) != 1049 or len(edges) != 1132:
        raise ValueError("Local v2 base does not match accepted 1049/1132 receipt")
    return nodes, edges


class ArtistFirstBFS(BFSExpansion):
    BATCH_SONGS = 25

    def __init__(self, base_nodes, base_edges, seeds, *, max_nodes=2200,
                 run_id="v5-preview-001", state=None, carryover=None):
        if state is not None and state.get("version") != 5:
            raise ValueError("V5 resume requires a v5 checkpoint")
        super().__init__(base_nodes, base_edges, seeds, max_nodes=max_nodes,
                         run_id=run_id, state=state)
        if state is None:
            self.frontier = [
                {**item, "stage": "discover_songs"} for item in self.frontier
            ]
            self.pending_names = []
            self.seen_mentions = set()
            self.paths = []
            self.work = {}
            self.record_index = {}
            self.carryover = list(carryover or [])
            self.carryover_reused = set()
            self.turn = 0
            self.stall_count = 0
            self.song_cap = max(self._count("Song"), int(max_nodes * .70))
            self.artist_cap = max(self._count("Artist"), int(max_nodes * .10))
            self.album_cap = max(self._count("Album"), int(max_nodes * .15))
            self._queue_base_mentions()
        else:
            self.work = state.get("work", {})
            self.record_index = state.get("record_index", {})
            self.carryover = state.get("carryover", [])
            self.carryover_reused = set(state.get("carryover_reused", []))
            self.turn = state.get("turn", 0)
            self.stall_count = state.get("stall_count", 0)
            self.song_cap = state.get("song_cap", max(self._count("Song"), int(max_nodes * .70)))
            self.artist_cap = state.get("artist_cap", max(self._count("Artist"), int(max_nodes * .10)))
            self.album_cap = state.get("album_cap", max(self._count("Album"), int(max_nodes * .15)))

    def _count(self, kind):
        return sum(n["type"] == kind for n in self.nodes.values())

    def _queue_base_mentions(self):
        performers = defaultdict(list)
        for edge in self.edges.values():
            if edge["relation"] == "PERFORMED" and edge["source"] in self.nodes:
                performers[edge["target"]].append(edge["source"])
        for song in self.nodes.values():
            if song["type"] != "Song" or song["id"] not in performers:
                continue
            anchor = sorted(performers[song["id"]])[0]
            for name in featured_names(song["name"]):
                self._queue_mention(name, song["id"], anchor,
                                    [anchor, song["id"]], 1, song["source_url"])

    def _queue_mention(self, name, song_id, anchor, path, depth, url):
        key = match_key(name) + "|" + song_id
        if not match_key(name) or key in self.seen_mentions:
            return
        self.seen_mentions.add(key)
        self.pending_names.append({"name": name, "song_id": song_id,
                                   "source_artist_id": anchor, "depth": depth,
                                   "path": path, "source_url": url})

    def _queue_record_mentions(self, record, item):
        sid = "itunes:song:" + str(record["trackId"])
        aid = "itunes:artist:" + item["artist_id"]
        names = featured_names(record.get("trackName", ""))
        for name in names:
            self._queue_mention(name, sid, aid, item["discovery_path"] + [sid],
                                item["depth"] + 1,
                                record.get("trackViewUrl") or "https://itunes.apple.com/lookup?id=" + str(record["trackId"]))
        # V4's pending list is retained as discovery context, but only reused
        # after a fresh v5 artist lookup confirms the same track and title.
        for i, old in enumerate(self.carryover):
            if old.get("song_id") == sid and any(match_key(old.get("name", "")) == match_key(n) for n in names):
                self.carryover_reused.add(i)

    def _add_song_with_credit(self, record, anchor, depth):
        if str(record.get("artistId")) != anchor.split(":")[-1]:
            self.rejected["track_artist_id_mismatch"] += 1
            return False
        if anchor not in self.nodes:
            self.rejected["track_artist_unresolved"] += 1
            return False
        sid = "itunes:song:" + str(record["trackId"])
        if sid not in self.nodes and (self._count("Song") >= self.song_cap or len(self.nodes) >= self.max_nodes):
            return False
        if not self.add_node({"id": sid, "type": "Song", "name": record.get("trackName") or sid,
                              "source_url": record.get("trackViewUrl") or "https://itunes.apple.com/lookup?id=" + str(record["trackId"]),
                              "source_system": "itunes", "validation_status": "catalog_candidate", "depth": depth}):
            return False
        self.discovered_track_ids.add(str(record["trackId"]))
        self.add_edge(anchor, sid, "PERFORMED", self.nodes[sid]["source_url"],
                      f"Explicit track artistId={record['artistId']}; trackId={record['trackId']}")
        return True

    def _match_candidate(self, name, song_id, api):
        matches = [n for n in self._artist_matches(name) if n["id"].startswith("itunes:artist:")]
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            return None, "ambiguous_existing_name"
        results = api.search_artist(name)
        exact = {str(r["artistId"]): r for r in results
                 if r.get("artistId") and match_key(r.get("artistName", "")) == match_key(name)}
        context = False
        if 1 < len(exact) <= 5:
            track_id = song_id.split(":")[-1]
            contextual = {}
            for aid, record in exact.items():
                tracks = api.lookup_artist_songs(aid, limit=200)
                if any(str(t.get("trackId")) == track_id and t.get("wrapperType") == "track" for t in tracks):
                    contextual[aid] = record
            if len(contextual) == 1:
                exact, context = contextual, True
        if len(results) >= 50 and not context:
            return None, "search_results_potentially_truncated"
        if len(exact) != 1:
            return None, "ambiguous_itunes_name" if exact else "no_exact_itunes_match"
        aid, record = next(iter(exact.items()))
        return {"id": "itunes:artist:" + aid, "type": "Artist", "name": record["artistName"],
                "source_url": record.get("artistViewUrl") or "https://itunes.apple.com/lookup?id=" + aid,
                "source_system": "itunes", "validation_status": "unique_exact_catalog_match_unreviewed"}, None

    def _resolve_mention(self, item, api):
        song_id, anchor = item["song_id"], item["source_artist_id"]
        record = self.record_index.get(song_id)
        if song_id not in self.nodes and not record:
            self.rejected["mention_without_fresh_track"] += 1
            return "done"
        candidate, reason = self._match_candidate(item["name"], song_id, api)
        if reason:
            self.review_queue.append({**item, "reason": reason})
            self.rejected[reason] += 1
            return "done"
        if candidate["id"] == anchor:
            self.rejected["self_feature_mention"] += 1
            return "done"
        needed = (song_id not in self.nodes) + (candidate["id"] not in self.nodes)
        if len(self.nodes) + needed > self.max_nodes:
            return "budget"
        if song_id not in self.nodes:
            if not self._add_song_with_credit(record, anchor, item["depth"] - 1):
                return "budget"
        is_new = candidate["id"] not in self.nodes
        if is_new:
            if self._count("Artist") >= self.artist_cap:
                return "budget"
            candidate["depth"] = item["depth"]
            self.add_node(candidate)
        self.add_edge(candidate["id"], song_id, "FEATURED_ON", item["source_url"],
                      f"Track title contains feat./ft. {item['name']}; official role not independently verified",
                      status="title_feat_candidate_needs_review")
        if is_new:
            self.paths.append({"seed_artist": item["path"][0], "via_song": song_id,
                               "new_artist": candidate["id"], "depth": item["depth"],
                               "discovery_source": "title_feat_candidate",
                               "discovery_path": " → ".join(item["path"] + [candidate["id"]])})
            aid = candidate["id"].split(":")[-1]
            if aid not in self.visited and aid not in self.queued_artist_ids:
                self.frontier.append({"artist_id": aid, "depth": item["depth"],
                                      "stage": "discover_songs", "discovery_source": "title_feat_candidate",
                                      "discovery_path": item["path"] + [candidate["id"]]})
        return "done"

    def _discover(self, item, api):
        aid = item["artist_id"]
        work = self.work.setdefault(aid, {"songs": [], "albums": [], "song_offset": 0,
                                          "album_offset": 0, "tracklist": [], "tracklist_offset": 0,
                                          "tracklist_album": None})
        if item["stage"] == "discover_songs":
            records = api.lookup_artist_songs(aid, limit=200)
            tracks = [r for r in records if r.get("wrapperType") == "track" and r.get("kind") == "song" and r.get("trackId")]
            if len(tracks) >= 200:
                self.potentially_truncated.append({"artist_id": aid, "entity": "song", "result_count": len(tracks)})
            work["songs"] = [r for r in tracks if str(r.get("artistId")) == aid]
            self.rejected["track_artist_id_mismatch"] += len(tracks) - len(work["songs"])
            for r in work["songs"]:
                sid = "itunes:song:" + str(r["trackId"])
                self.record_index[sid] = r
                self._queue_record_mentions(r, item)
            item["stage"] = "discover_albums"
        else:
            records = api.lookup_artist_albums(aid, limit=200)
            albums = [r for r in records if r.get("wrapperType") == "collection" and r.get("collectionId")]
            if len(albums) >= 200:
                self.potentially_truncated.append({"artist_id": aid, "entity": "album", "result_count": len(albums)})
            work["albums"] = [r for r in albums if release_kind(r) == "multi_track" and str(r.get("artistId")) == aid]
            item["stage"] = "materialize"

    def _materialize(self, item, api):
        aid = item["artist_id"]
        work = self.work[aid]
        anchor = "itunes:artist:" + aid
        progressed = False
        quota = self.BATCH_SONGS
        # Alternate catalog rows and album tracklists; one Artist cannot
        # consume more than 25 newly considered songs in a single turn.
        for _ in range(min(15, quota)):
            if work["song_offset"] >= len(work["songs"]):
                break
            r = work["songs"][work["song_offset"]]
            sid = "itunes:song:" + str(r["trackId"])
            if sid not in self.nodes and self._count("Song") >= self.song_cap:
                break
            if not self._add_song_with_credit(r, anchor, item["depth"]):
                break
            work["song_offset"] += 1
            quota -= 1
            progressed = True
        for _ in range(2):
            if work["album_offset"] >= len(work["albums"]):
                break
            r = work["albums"][work["album_offset"]]
            cid = str(r["collectionId"])
            album_id = "itunes:album:" + cid
            if album_id not in self.nodes and (self._count("Album") >= self.album_cap or len(self.nodes) >= self.max_nodes):
                break
            if self.add_node({"id": album_id, "type": "Album", "name": r.get("collectionName") or album_id,
                              "source_url": r.get("collectionViewUrl") or "https://itunes.apple.com/lookup?id=" + cid,
                              "source_system": "itunes", "validation_status": "catalog_candidate", "depth": item["depth"]}):
                self.discovered_collection_ids.add(cid)
                self.add_edge(anchor, album_id, "RELEASED", self.nodes[album_id]["source_url"],
                              f"Explicit collection artistId={aid}; collectionId={cid}")
                work["album_offset"] += 1
                progressed = True
        if work["tracklist_album"] is None and work["album_offset"]:
            for r in work["albums"][:work["album_offset"]]:
                cid = str(r["collectionId"])
                if cid not in self.completed_collection_ids:
                    records = api.lookup_album(cid, limit=200)
                    parents = [x for x in records if x.get("wrapperType") == "collection" and str(x.get("collectionId")) == cid]
                    tracks = [x for x in records if x.get("wrapperType") == "track" and x.get("kind") == "song"
                              and str(x.get("collectionId")) == cid and x.get("trackId")]
                    if len(tracks) >= 200:
                        self.potentially_truncated.append({"collection_id": cid, "entity": "tracklist", "result_count": len(tracks)})
                    if len(parents) != 1 or release_kind(parents[0], tracks) != "multi_track":
                        self.rejected["invalid_album_tracklist"] += 1
                        self.completed_collection_ids.add(cid)
                        continue
                    work["tracklist_album"] = cid
                    work["tracklist"] = tracks
                    work["tracklist_offset"] = 0
                    progressed = True
                    break
        while work["tracklist_album"] is not None and quota > 0 and work["tracklist_offset"] < len(work["tracklist"]):
            r = work["tracklist"][work["tracklist_offset"]]
            sid = "itunes:song:" + str(r["trackId"])
            if sid not in self.nodes and self._count("Song") >= self.song_cap:
                break
            # Tracklist proves CONTAINS. A PERFORMED credit is added only for
            # an explicit track artistId already resolved in the graph.
            if sid not in self.nodes and len(self.nodes) >= self.max_nodes:
                break
            self.add_node({"id": sid, "type": "Song", "name": r.get("trackName") or sid,
                           "source_url": r.get("trackViewUrl") or "https://itunes.apple.com/lookup?id=" + str(r["trackId"]),
                           "source_system": "itunes", "validation_status": "catalog_candidate", "depth": item["depth"]})
            self.discovered_track_ids.add(str(r["trackId"]))
            cid = work["tracklist_album"]
            self.add_edge("itunes:album:" + cid, sid, "CONTAINS",
                          self.nodes["itunes:album:" + cid]["source_url"],
                          f"Matching collectionId={cid}; trackId={r['trackId']}")
            track_actor = "itunes:artist:" + str(r.get("artistId"))
            if track_actor in self.nodes:
                self.add_edge(track_actor, sid, "PERFORMED", self.nodes[sid]["source_url"],
                              f"Explicit track artistId={r.get('artistId')}; trackId={r['trackId']}")
            self.record_index[sid] = r
            if str(r.get("artistId")) == aid:
                self._queue_record_mentions(r, item)
            work["tracklist_offset"] += 1
            quota -= 1
            progressed = True
        if work["tracklist_album"] is not None and work["tracklist_offset"] >= len(work["tracklist"]):
            self.completed_collection_ids.add(work["tracklist_album"])
            work["tracklist_album"] = None
            work["tracklist"] = []
            work["tracklist_offset"] = 0
        done = (work["song_offset"] >= len(work["songs"]) and
                work["album_offset"] >= len(work["albums"]) and
                work["tracklist_album"] is None and
                all(str(r["collectionId"]) in self.completed_collection_ids for r in work["albums"]))
        if done:
            self.visited.add(aid)
            return True
        self.frontier.append(item)
        return progressed

    def _reallocate_song_budget(self):
        """Release unused reserve gradually after collaborator discovery gets a turn."""
        if self._count("Song") < self.song_cap:
            return False
        discovered_collaborator = any(item["depth"] >= 1 for item in self.frontier) or any(
            n["type"] == "Artist" and n.get("depth", 0) >= 1 for n in self.nodes.values())
        discovery_done = not self.pending_names and all(
            not item["stage"].startswith("discover_") for item in self.frontier)
        if not (discovered_collaborator or discovery_done):
            return False
        # Keep room for future Artist/Album nodes even after reallocating.
        reserve = min(50, max(2, self.max_nodes // 20))
        max_song_cap = self.max_nodes - self._count("Artist") - self._count("Album") - reserve
        if max_song_cap <= self.song_cap:
            return False
        self.song_cap = min(self.song_cap + 100, max_song_cap)
        self.rejected["soft_budget_reallocations"] += 1
        return True

    def _materialize_turn(self, index, api):
        item = self.frontier.pop(index)
        try:
            progressed = self._materialize(item, api)
        except Exception:
            self.frontier.insert(index, item)
            raise
        self.stall_count = 0 if progressed else self.stall_count + 1
        if self.stall_count >= max(1, len(self.frontier)):
            if self._reallocate_song_budget():
                self.stall_count = 0
            else:
                return "soft_budget_reached"
        return "progress"

    def step(self, api):
        if len(self.nodes) >= self.max_nodes:
            return "node_budget_reached"
        before = api.http.stats.get("requests", 0) if hasattr(api, "http") else 0
        self.turn += 1
        try:
            if self.seed_dangrangto_pending:
                self.add_dangrangto_seed(api)
                # The inherited seed helper uses the v4 stage name.
                for item in self.frontier:
                    if item["stage"] == "songs":
                        item["stage"] = "discover_songs"
                self.stall_count = 0
            else:
                discover = [i for i, item in enumerate(self.frontier) if item["stage"].startswith("discover_")]
                materialize = [i for i, item in enumerate(self.frontier) if item["stage"] == "materialize"]
                # A continuous stream of names/discovery must not starve actual
                # Artist crawls. Every third turn serves one materialize batch.
                materialize_due = bool(materialize) and self.turn % 3 == 0
                resolve_first = bool(self.pending_names) and (self.turn % 2 == 0 or not discover)
                if materialize_due:
                    if (self.turn // 3) % 2:
                        positive = [i for i in materialize if self.frontier[i]["depth"] > 0]
                        choices = positive or materialize
                    else:
                        choices = materialize
                    index = min(choices, key=lambda i: (self.frontier[i]["depth"], i))
                    status = self._materialize_turn(index, api)
                    if status != "progress":
                        return status
                elif resolve_first:
                    mention = self.pending_names.pop(0)
                    try:
                        outcome = self._resolve_mention(mention, api)
                    except Exception:
                        self.pending_names.insert(0, mention)
                        raise
                    if outcome == "budget":
                        self.pending_names.append(mention)
                        if self._reallocate_song_budget():
                            self.stall_count = 0
                        else:
                            self.stall_count += 1
                            if self.stall_count >= max(1, len(self.pending_names) + len(self.frontier)):
                                return "soft_budget_reached"
                        return "progress"
                    self.stall_count = 0
                elif discover:
                    index = min(discover, key=lambda i: (self.frontier[i]["depth"], i))
                    item = self.frontier.pop(index)
                    try:
                        self._discover(item, api)
                    except Exception:
                        self.frontier.insert(index, item)
                        raise
                    self.frontier.append(item)
                    self.stall_count = 0
                elif self.frontier:
                    index = min(range(len(self.frontier)), key=lambda i: (self.frontier[i]["depth"], i))
                    status = self._materialize_turn(index, api)
                    if status != "progress":
                        return status
                else:
                    return "frontier_exhausted"
        finally:
            after = api.http.stats.get("requests", 0) if hasattr(api, "http") else before
            self.api_calls += max(0, after - before)
        return "node_budget_reached" if len(self.nodes) >= self.max_nodes else "progress"

    def snapshot(self):
        return {**super().snapshot(), "version": 5, "work": self.work,
                "record_index": self.record_index, "carryover": self.carryover,
                "carryover_reused": sorted(self.carryover_reused), "turn": self.turn,
                "stall_count": self.stall_count, "song_cap": self.song_cap,
                "artist_cap": self.artist_cap, "album_cap": self.album_cap}

    def report(self, stop_reason):
        base = super().report(stop_reason)
        touching = {endpoint for edge in self.edges.values() for endpoint in (edge["source"], edge["target"])}
        new_orphans = [n for n in self.nodes.values() if n["id"] not in self.base_node_ids
                       and n["id"] not in touching]
        base.update({
            "artist_by_depth": dict(sorted(Counter(str(n.get("depth", 0)) for n in self.nodes.values()
                                                 if n["type"] == "Artist").items())),
            "new_orphan_nodes": len(new_orphans),
            "new_orphan_details": [{"id": n["id"], "reason": "custom_seed_catalog_pending"
                                    if match_key(n["name"]) == "dangrangto" and n["id"].split(":")[-1] in self.queued_artist_ids
                                    else "no_verified_track_or_release"}
                                   for n in new_orphans],
            "collaborator_enqueued": sum(item.get("discovery_source") == "title_feat_candidate" for item in self.frontier),
            "collaborator_crawled": sum(aid in self.visited for aid in
                                        (p["new_artist"].split(":")[-1] for p in self.paths)),
            "carryover_occurrences": len(self.carryover),
            "carryover_reused": len(self.carryover_reused),
            "soft_budgets": {"Song": self.song_cap, "Artist": self.artist_cap, "Album": self.album_cap},
        })
        return base

    def preview(self):
        result = super().preview()
        result["scope"] = "v5_bfs"
        return result
