"""Private, bounded collaboration BFS over iTunes catalog candidates."""
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from collections import Counter, defaultdict
from .catalog_rules import featured_names, release_kind
from .normalize import match_key
from .models import NODE_TYPES, SCHEMA

BASE_RUN = "itunes-v2-pilot-001-private-catalog-all-002"


def read_base(driver, database="neo4j", run_id=BASE_RUN):
    with driver.session(database=database, default_access_mode="READ") as session:
        nodes = [dict(r["n"]) for r in session.run("MATCH (n:VMGPreview {run_id:$run}) RETURN properties(n) AS n", run=run_id)]
        edges = [dict(r["e"]) for r in session.run("MATCH (:VMGPreview {run_id:$run})-[e {run_id:$run}]->(:VMGPreview) "
                                                   "RETURN properties(e) AS e", run=run_id)]
    if len(nodes) != 1049 or len(edges) != 1132:
        raise ValueError("v2 base count differs from the accepted import receipt; inspect the selected Neo4j database")
    return nodes, edges


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        os.chmod(tmp, 0o600)
        json.dump(value, file, ensure_ascii=False, indent=2)
    tmp.replace(path)


class BFSExpansion:
    def __init__(self, base_nodes, base_edges, seeds, *, max_nodes=2200, run_id="v4-preview-001", state=None):
        if max_nodes < len(base_nodes) or max_nodes > 2200:
            raise ValueError("Node budget must be at least the v2 base size and at most 2200")
        self.max_nodes, self.run_id, self.seeds = max_nodes, run_id, seeds
        if state is None:
            self.nodes = {n["id"]: self._base_node(n) for n in base_nodes}
            self.edges = {self.edge_key(e): self._base_edge(e) for e in base_edges}
            self.base_node_ids = set(self.nodes)
            self.base_edge_keys = set(self.edges)
            selected = [n for n in self.nodes.values() if n["type"] == "Artist" and n["id"].startswith("itunes:artist:")]
            self.frontier = [{"artist_id":n["id"].split(":")[-1],"depth":0,"stage":"songs","collections":[],
                              "discovery_source":"v2_seed","discovery_path":[n["id"]]} for n in selected]
            self.visited = set()
            self.pending_names = []
            self.review_queue = []
            self.paths = []
            self.seen_mentions = set()
            self.discovered_track_ids = {n["id"].split(":")[-1] for n in self.nodes.values() if n["type"] == "Song" and n["id"].startswith("itunes:song:")}
            self.discovered_collection_ids = {n["id"].split(":")[-1] for n in self.nodes.values() if n["type"] == "Album" and n["id"].startswith("itunes:album:")}
            self.completed_collection_ids = set()
            self.api_calls = 0
            self.potentially_truncated = []
            self.rejected = Counter()
            self.seed_dangrangto_pending = True
            for n in self.nodes.values():
                if n["type"] == "Song":
                    self.queue_features(n, [n["id"]], 1)
        else:
            if state["run_id"] != run_id or max_nodes < state["max_nodes"]:
                raise ValueError("Resume needs the same run ID and an equal or larger node budget")
            self.nodes = {n["id"]:n for n in state["nodes"]}
            self.edges = {self.edge_key(e):e for e in state["edges"]}
            self.base_node_ids = set(state["base_node_ids"])
            self.base_edge_keys = set(state["base_edge_keys"])
            self.frontier = state["frontier"]
            self.visited = set(state["visited_artist_ids"])
            self.pending_names = state["pending_names"]
            self.review_queue = state["review_queue"]
            self.paths = state["discovery_paths"]
            self.seen_mentions = set(state["seen_mentions"])
            self.discovered_track_ids = set(state["discovered_track_ids"])
            self.discovered_collection_ids = set(state["discovered_collection_ids"])
            self.completed_collection_ids = set(state.get("completed_collection_ids",[]))
            self.api_calls = state["api_calls"]
            self.potentially_truncated = state["potentially_truncated"]
            self.rejected = Counter(state["rejected"])
            self.seed_dangrangto_pending = state["seed_dangrangto_pending"]

    @staticmethod
    def _base_node(n):
        return {k:n[k] for k in ["id","type","name","source_url","source_system","validation_status"] if k in n} | {"depth":0}

    @staticmethod
    def _base_edge(e):
        return {k:e[k] for k in ["source","target","relation","source_url","source_system","source_record","evidence","validation_status","storage_rights"] if k in e}

    @staticmethod
    def edge_key(e):
        return "|".join([e["source"],e["relation"],e["target"]])

    @property
    def queued_artist_ids(self):
        return {f["artist_id"] for f in self.frontier}

    def add_node(self, n):
        if n["id"] in self.nodes:
            return True
        if len(self.nodes) >= self.max_nodes:
            self.rejected["node_budget"] += 1
            return False
        if n["type"] not in NODE_TYPES:
            raise ValueError("Invalid node type")
        self.nodes[n["id"]] = n
        return True

    def add_edge(self, source, target, relation, url, evidence, *, status="catalog_candidate"):
        if source not in self.nodes or target not in self.nodes:
            return False
        if (self.nodes[source]["type"],self.nodes[target]["type"]) != SCHEMA[relation]:
            raise ValueError("Invalid edge direction")
        e={"source":source,"target":target,"relation":relation,"source_url":url,"source_system":"itunes",
           "source_record":evidence,"evidence":evidence,"validation_status":status,"storage_rights":"pending"}
        e["confidence"] = 0.5 if relation=="FEATURED_ON" else 0.9
        self.edges.setdefault(self.edge_key(e),e)
        return True

    def queue_features(self, song, path, depth):
        for name in featured_names(song.get("name","")):
            key=match_key(name)+"|"+song["id"]
            if key not in self.seen_mentions:
                self.seen_mentions.add(key)
                self.pending_names.append({"name":name,"song_id":song["id"],"depth":depth,"path":path,
                                           "source_url":song["source_url"]})

    def _artist_matches(self, name):
        key=match_key(name)
        keys={key}
        matching_seeds=[s for s in self.seeds if key in {match_key(a) for a in (s.get("aliases") or "").split("|") if a.strip()}]
        if len(matching_seeds)==1:
            keys.add(match_key(matching_seeds[0]["name"]))
        matches=[n for n in self.nodes.values() if n["type"]=="Artist" and match_key(n["name"]) in keys]
        return matches

    def discover_name(self, item, api):
        name, song_id = item["name"],item["song_id"]
        matches=self._artist_matches(name)
        resolved_matches=[n for n in matches if n["id"].startswith("itunes:artist:")]
        if len(resolved_matches)>1:
            self.review_queue.append({**item,"reason":"ambiguous_existing_name"});self.rejected["ambiguous_existing_name"]+=1;return
        if len(resolved_matches)==1:
            actor=resolved_matches[0]
        else:
            results=api.search_artist(name)
            exact={str(r["artistId"]):r for r in results if r.get("artistId") and match_key(r.get("artistName",""))==match_key(name)}
            # A shared trackId is stronger context than a duplicate display name.
            context_resolved=False
            if 1<len(exact)<=5:
                contextual={}
                target_track=song_id.split(":")[-1]
                for candidate_id,record in exact.items():
                    tracks=api.lookup_artist_songs(candidate_id,limit=200)
                    if any(str(t.get("trackId"))==target_track for t in tracks if t.get("wrapperType")=="track"):
                        contextual[candidate_id]=record
                if len(contextual)==1:
                    exact=contextual
                    context_resolved=True
            if len(exact)!=1 or (len(results)>=50 and not context_resolved):
                reason="search_results_potentially_truncated" if len(results)>=50 else "no_exact_itunes_match" if not exact else "ambiguous_itunes_name"
                self.review_queue.append({**item,"reason":reason,"candidate_count":len(exact)})
                self.rejected[reason]+=1
                return
            aid,record=next(iter(exact.items()))
            actor_id="itunes:artist:"+aid
            if actor_id in self.nodes and match_key(self.nodes[actor_id]["name"])!=match_key(record["artistName"]):
                self.review_queue.append({**item,"reason":"source_id_name_conflict"})
                self.rejected["source_id_name_conflict"]+=1
                return
            actor={"id":actor_id,"type":"Artist","name":record["artistName"],"source_url":record.get("artistViewUrl") or "https://itunes.apple.com/lookup?id="+aid,
                   "source_system":"itunes","validation_status":"unique_exact_catalog_match_unreviewed","depth":item["depth"]}
            if not self.add_node(actor):
                self.pending_names.insert(0,item)
                return
            self.paths.append({"seed_artist":item["path"][0],"via_song":song_id,"new_artist":actor_id,"depth":item["depth"],
                               "discovery_source":"title_feat_candidate","discovery_path":" → ".join(item["path"]+[actor_id])})
            if aid not in self.visited and aid not in self.queued_artist_ids:
                self.frontier.append({"artist_id":aid,"depth":item["depth"],"stage":"songs","collections":[],
                                      "discovery_source":"title_feat_candidate","discovery_path":item["path"]+[actor_id]})
        for old in matches:
            if old["id"].startswith("itunes:artist:"):
                continue
            # Replace a v2 seed-only title placeholder with its resolved ID.
            redirected=[]
            for old_edge in list(self.edges.values()):
                if old_edge["source"]==old["id"] or old_edge["target"]==old["id"]:
                    self.edges.pop(self.edge_key(old_edge))
                    changed={**old_edge,"source":actor["id"] if old_edge["source"]==old["id"] else old_edge["source"],
                             "target":actor["id"] if old_edge["target"]==old["id"] else old_edge["target"]}
                    redirected.append(changed)
            for changed in redirected:self.edges.setdefault(self.edge_key(changed),changed)
            self.nodes.pop(old["id"],None)
        self.add_edge(actor["id"],song_id,"FEATURED_ON",item["source_url"],
                      f"Track title contains feat./ft. {name}; role and identity not independently verified",
                      status="title_feat_candidate_needs_review")

    def process_artist(self, item, api):
        aid=item["artist_id"]
        actor="itunes:artist:"+aid
        if item["stage"]=="songs":
            records=api.lookup_artist_songs(aid,limit=200)
            tracks=[r for r in records if r.get("wrapperType")=="track" and r.get("kind")=="song" and r.get("trackId")]
            if len(tracks)>=200:self.potentially_truncated.append({"artist_id":aid,"entity":"song","result_count":len(tracks)})
            over_budget=False
            for r in tracks:
                track_actor="itunes:artist:"+str(r.get("artistId"))
                if track_actor not in self.nodes:
                    # Artist lookups can include another primary artist's track.
                    # A lookup result alone does not credit the queried artist.
                    self.rejected["track_artist_not_resolved"]+=1
                    continue
                sid="itunes:song:"+str(r["trackId"])
                if not self.add_node({"id":sid,"type":"Song","name":r.get("trackName") or sid,"source_url":r.get("trackViewUrl") or "https://itunes.apple.com/lookup?id="+str(r["trackId"]),
                                      "source_system":"itunes","validation_status":"catalog_candidate","depth":item["depth"]}):
                    over_budget=True
                    continue
                else:
                    self.discovered_track_ids.add(str(r["trackId"]))
                    self.add_edge(track_actor,sid,"PERFORMED",r.get("trackViewUrl") or "https://itunes.apple.com/lookup?id="+str(r["trackId"]),
                                  f"Explicit track artistId={r['artistId']}; trackId={r['trackId']}")
                    self.queue_features(self.nodes[sid],item["discovery_path"]+[sid],item["depth"]+1)
            if over_budget:
                self.frontier.append(item)
                return
            item["stage"]="albums"
        elif item["stage"]=="albums":
            records=api.lookup_artist_albums(aid,limit=200)
            collections=[r for r in records if r.get("wrapperType")=="collection" and r.get("collectionId")]
            if len(collections)>=200:self.potentially_truncated.append({"artist_id":aid,"entity":"album","result_count":len(collections)})
            item["collections"]=[]
            over_budget=False
            for r in collections:
                if release_kind(r)!="multi_track":continue
                cid=str(r["collectionId"]);album="itunes:album:"+cid
                if not self.add_node({"id":album,"type":"Album","name":r.get("collectionName") or album,"source_url":r.get("collectionViewUrl") or "https://itunes.apple.com/lookup?id="+cid,
                                      "source_system":"itunes","validation_status":"catalog_candidate","depth":item["depth"]}):
                    over_budget=True
                    continue
                else:
                    self.discovered_collection_ids.add(cid)
                    if str(r.get("artistId"))==aid:
                        self.add_edge(actor,album,"RELEASED",r.get("collectionViewUrl") or "https://itunes.apple.com/lookup?id="+cid,
                                      f"Explicit collection artistId={aid}; collectionId={cid}")
                    if cid not in self.completed_collection_ids:
                        item["collections"].append(cid)
            if over_budget:
                self.frontier.append(item)
                return
            item["stage"]="tracklists"
        elif item["collections"]:
            cid=item["collections"][0]
            records=api.lookup_album(cid,limit=200)
            item["collections"].pop(0)
            parents=[r for r in records if r.get("wrapperType")=="collection" and str(r.get("collectionId"))==cid]
            if len(parents)!=1:
                self.rejected["collection_parent_missing"]+=1
            else:
                tracks=[r for r in records if r.get("wrapperType")=="track" and r.get("kind")=="song" and str(r.get("collectionId"))==cid and r.get("trackId")]
                if len(tracks)>=200:self.potentially_truncated.append({"collection_id":cid,"entity":"tracklist","result_count":len(tracks)})
                if release_kind(parents[0],tracks)=="multi_track":
                    over_budget=False
                    for r in tracks:
                        sid="itunes:song:"+str(r["trackId"])
                        if not self.add_node({"id":sid,"type":"Song","name":r.get("trackName") or sid,"source_url":r.get("trackViewUrl") or "https://itunes.apple.com/lookup?id="+str(r["trackId"]),
                                              "source_system":"itunes","validation_status":"catalog_candidate","depth":item["depth"]}):
                            over_budget=True
                            continue
                        else:
                            self.discovered_track_ids.add(str(r["trackId"]))
                            self.add_edge("itunes:album:"+cid,sid,"CONTAINS",parents[0].get("collectionViewUrl") or "https://itunes.apple.com/lookup?id="+cid,
                                          f"Matching collectionId={cid}; trackId={r['trackId']}")
                            track_actor="itunes:artist:"+str(r.get("artistId"))
                            if track_actor in self.nodes:
                                self.add_edge(track_actor,sid,"PERFORMED",r.get("trackViewUrl") or "https://itunes.apple.com/lookup?id="+str(r["trackId"]),
                                              f"Explicit track artistId={r.get('artistId')}; trackId={r['trackId']}")
                            self.queue_features(self.nodes[sid],item["discovery_path"]+[sid],item["depth"]+1)
                    if over_budget:
                        item["collections"].insert(0,cid)
                        self.frontier.append(item)
                        return
            self.completed_collection_ids.add(cid)
        else:
            self.visited.add(aid)
            return
        if item["stage"]=="tracklists" and not item["collections"]:
            self.visited.add(aid)
        else:
            self.frontier.append(item)

    def add_dangrangto_seed(self, api):
        matches=self._artist_matches("dangrangto")
        if len(matches)==1 and matches[0]["id"].startswith("itunes:artist:"):
            self.seed_dangrangto_pending=False
            aid=matches[0]["id"].split(":")[-1]
            if aid not in self.visited and aid not in self.queued_artist_ids:
                self.frontier.append({"artist_id":aid,"depth":0,"stage":"songs","collections":[],
                                      "discovery_source":"custom_seed","discovery_path":[matches[0]["id"]]})
            return
        results=api.search_artist("dangrangto")
        self.seed_dangrangto_pending=False
        exact={str(r["artistId"]):r for r in results if r.get("artistId") and match_key(r.get("artistName",""))=="dangrangto"}
        if len(exact)!=1 or len(results)>=50:
            self.review_queue.append({"name":"dangrangto","reason":"seed_identity_ambiguous_or_missing","candidate_count":len(exact)})
            return
        aid,record=next(iter(exact.items()))
        node={"id":"itunes:artist:"+aid,"type":"Artist","name":record["artistName"],
              "source_url":record.get("artistViewUrl") or "https://itunes.apple.com/lookup?id="+aid,"source_system":"itunes",
              "validation_status":"unique_exact_catalog_match_unreviewed","depth":0}
        if self.add_node(node):
            self.frontier.append({"artist_id":aid,"depth":0,"stage":"songs","collections":[],
                                  "discovery_source":"custom_seed","discovery_path":[node["id"]]})

    def step(self, api):
        if len(self.nodes)>=self.max_nodes:return "node_budget_reached"
        before=api.http.stats.get("requests",0) if hasattr(api,"http") else 0
        try:
            if self.seed_dangrangto_pending:
                self.add_dangrangto_seed(api)
            elif self.pending_names and (not self.frontier or self.api_calls % 3 == 0):
                item=self.pending_names.pop(0)
                try:self.discover_name(item,api)
                except Exception:
                    self.pending_names.insert(0,item)
                    raise
            elif self.frontier:
                depth=min(f["depth"] for f in self.frontier)
                index=next(i for i,f in enumerate(self.frontier) if f["depth"]==depth)
                item=self.frontier.pop(index)
                try:self.process_artist(item,api)
                except Exception:
                    self.frontier.insert(index,item)
                    raise
            else:return "frontier_exhausted"
        finally:
            after=api.http.stats.get("requests",0) if hasattr(api,"http") else before
            self.api_calls+=max(0,after-before)
        return "node_budget_reached" if len(self.nodes)>=self.max_nodes else "progress"

    def snapshot(self):
        return {"version":4,"run_id":self.run_id,"max_nodes":self.max_nodes,"nodes":list(self.nodes.values()),"edges":list(self.edges.values()),
                "base_node_ids":sorted(self.base_node_ids),"base_edge_keys":sorted(self.base_edge_keys),
                "frontier":self.frontier,"visited_artist_ids":sorted(self.visited),"queued_artist_ids":sorted(self.queued_artist_ids),
                "pending_names":self.pending_names,"review_queue":self.review_queue,"discovery_paths":self.paths,
                "seen_mentions":sorted(self.seen_mentions),"discovered_track_ids":sorted(self.discovered_track_ids),
                "discovered_collection_ids":sorted(self.discovered_collection_ids),"completed_collection_ids":sorted(self.completed_collection_ids),
                "api_calls":self.api_calls,
                "potentially_truncated":self.potentially_truncated,"rejected":dict(self.rejected),
                "seed_dangrangto_pending":self.seed_dangrangto_pending,"saved_at":datetime.now(timezone.utc).isoformat()}

    def report(self, stop_reason):
        touching={e[k] for e in self.edges.values() for k in ("source","target")}
        newly=[n for n in self.nodes.values() if n["id"] not in self.base_node_ids]
        return {"run_id":self.run_id,"status":stop_reason,"max_nodes":self.max_nodes,"nodes":len(self.nodes),"edges":len(self.edges),
                "base_nodes":len(self.base_node_ids),"base_edges":len(self.base_edge_keys),"new_artist_count":sum(n["type"]=="Artist" for n in newly),
                "new_song_count":sum(n["type"]=="Song" for n in newly),"new_album_count":sum(n["type"]=="Album" for n in newly),
                "completed_artist_count":len(self.visited),"queued_artist_count":len(self.queued_artist_ids),
                "pending_name_occurrences":len(self.pending_names),"collaborator_candidates":len(self.review_queue)+len(self.pending_names)+len(self.paths),
                "collaborator_identities_resolved":len(self.paths),
                "featured_candidates":sum(e["relation"]=="FEATURED_ON" for e in self.edges.values()),"featured_verified":0,
                "nodes_by_type":dict(Counter(n["type"] for n in self.nodes.values())),
                "nodes_by_depth":dict(sorted(Counter(str(n.get("depth",0)) for n in self.nodes.values()).items())),
                "edges_by_relation":{r:sum(e["relation"]==r for e in self.edges.values()) for r in SCHEMA},
                "orphan_nodes":len(self.nodes)-len(touching),"api_calls":self.api_calls,
                "potentially_truncated":self.potentially_truncated,"rejected":dict(self.rejected),
                "manual_review_required":True,"usage_status":"private_pilot_user_requested_rights_unresolved"}

    def preview(self):
        report=self.report("preview")
        return {"mode":"temporary_catalog_preview","scope":"v4_bfs","run_id":self.run_id,"metrics":{"edges_by_relation":report["edges_by_relation"],
                "completed_seed_profiles":16,"seed_failures":[]},"feature_review_candidates":self.review_queue,
                "nodes":list(self.nodes.values()),"edges":list(self.edges.values())}


def export_paths(path, paths):
    with Path(path).open("w",encoding="utf-8",newline="") as file:
        writer=csv.DictWriter(file,fieldnames=["seed_artist","via_song","new_artist","depth","discovery_source","discovery_path"])
        writer.writeheader()
        writer.writerows(paths)
