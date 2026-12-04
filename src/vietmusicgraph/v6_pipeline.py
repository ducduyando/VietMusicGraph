"""Independent v6 preview: conservative role audit plus competition facts."""
from collections import Counter
import copy

from .competition_v6 import claim_values, qid_values
from .models import NODE_TYPES, SCHEMA
from .normalize import match_key
from .roles_v6 import apply_role_priors, audit_catalog_credits, roles_from_occupation_text
from .http import APIError
from .producer_bfs_v6 import producer_paths


class V6Preview:
    def __init__(self, v5_state, role_priors, *, run_id="v6-preview-001", max_nodes=2200):
        if max_nodes > 2200 or max_nodes < len(v5_state["nodes"]):
            raise ValueError("V6 node budget must fit v5 and stay within 2200")
        self.run_id, self.max_nodes = run_id, max_nodes
        self.v5_run_id = v5_state["run_id"]
        self.nodes = {n["id"]: n for n in apply_role_priors(copy.deepcopy(v5_state["nodes"]), role_priors)}
        edges, self.catalog_associations, self.role_audit = audit_catalog_credits(
            list(self.nodes.values()), copy.deepcopy(v5_state["edges"]))
        self.edges = {self.edge_key(e): e for e in edges}
        original_touching = {x for e in v5_state["edges"] for x in (e["source"], e["target"])}
        current_touching = {x for e in self.edges.values() for x in (e["source"], e["target"])}
        # Role-only recording nodes have no asserted v6 graph fact. Their
        # catalog association survives in the separate provenance export.
        self.catalog_only_songs_pruned = [n["id"] for n in self.nodes.values()
                                          if n["type"] == "Song" and n["id"] in original_touching
                                          and n["id"] not in current_touching]
        for song_id in self.catalog_only_songs_pruned:
            self.nodes.pop(song_id)
        self.base_node_ids = set(self.nodes)
        self.base_edge_keys = set(self.edges)
        self.review_queue = []
        self.discovery_paths = []
        self.bfs_queue = []
        self.identity_cache = {}
        self.competitions = []
        self.source_failures = []
        self.merge_count = 0
        self.node_budget_rejections = 0

    @staticmethod
    def edge_key(edge):
        return (edge["source"], edge["relation"], edge["target"])

    def add_node(self, node):
        if node["id"] in self.nodes:
            return True
        if len(self.nodes) >= self.max_nodes:
            self.node_budget_rejections += 1
            return False
        if node["type"] not in NODE_TYPES:
            raise ValueError("Invalid v6 node type")
        self.nodes[node["id"]] = node
        return True

    def add_edge(self, edge):
        if edge["relation"] not in SCHEMA or edge["source"] not in self.nodes or edge["target"] not in self.nodes:
            raise ValueError("Invalid v6 edge or dangling endpoint")
        if (self.nodes[edge["source"]]["type"], self.nodes[edge["target"]]["type"]) != SCHEMA[edge["relation"]]:
            raise ValueError("Invalid v6 edge direction")
        if not edge.get("source_url") or not edge.get("evidence"):
            raise ValueError("V6 edge missing provenance")
        key = self.edge_key(edge)
        if key in self.edges:
            old = self.edges[key]
            sources = old.setdefault("additional_sources", [])
            citation = edge["source_url"] + "#" + edge.get("source_record", "")
            if citation not in sources and citation != old["source_url"] + "#" + old.get("source_record", ""):
                sources.append(citation)
            if edge.get("competition_id"):
                contexts = old.setdefault("competition_contexts", [old["competition_id"]] if old.get("competition_id") else [])
                if edge["competition_id"] not in contexts:
                    contexts.append(edge["competition_id"])
            return False
        self.edges[key] = edge
        return True

    def add_seasons(self, seasons):
        for season in seasons:
            node = {"id": season.id, "type": "Competition", "name": season.title,
                    "series_name": season.series_name, "season": season.season,
                    "year": season.year, "winner_qids": season.winner_qids,
                    "source_url": f"https://www.wikidata.org/w/index.php?title={season.qid}&oldid={season.wikidata_revid}",
                    "source_system": "wikidata", "wikidata_qid": season.qid,
                    "validation_status": "structured_season_identity", "storage_rights": "permitted",
                    "source_license": "CC0"}
            if self.add_node(node):
                self.competitions.append({"id": season.id, "series_name": season.series_name,
                                          "season": season.season, "year": season.year})

    def _resolve_actor(self, name, wiki_title, wiki, itunes=None):
        if not wiki_title:
            self.review_queue.append({"name": name, "reason": "unlinked_competition_name"})
            return None
        if wiki_title in self.identity_cache:
            return self.identity_cache[wiki_title]
        candidates = wiki.wikipedia_candidates(wiki_title)
        if len(candidates) != 1 or candidates[0].get("disambiguation"):
            self.review_queue.append({"name": name, "wiki_title": wiki_title,
                                      "reason": "wikipedia_identity_ambiguous_or_missing"})
            self.identity_cache[wiki_title] = None
            return None
        identity = candidates[0]
        qid = identity.get("wikidata_qid")
        entity = wiki.get_wikidata_entity(qid) if qid else None
        if entity:
            kinds = qid_values(entity, "P31")
            if kinds and "Q5" not in kinds:
                self.review_queue.append({"name": name, "wiki_title": wiki_title,
                                          "qid": qid, "reason": "identity_not_human_artist"})
                self.identity_cache[wiki_title] = None
                return None
        apple_ids = [str(v) for _, v in claim_values(entity, "P2850")] if entity else []
        if any(not value.isdigit() for value in apple_ids):
            self.review_queue.append({"name": name, "wiki_title": wiki_title,
                                      "qid": qid, "reason": "invalid_apple_artist_id"})
            self.identity_cache[wiki_title] = None
            return None
        if len(set(apple_ids)) > 1:
            self.review_queue.append({"name": name, "wiki_title": wiki_title,
                                      "qid": qid, "reason": "multiple_apple_artist_ids"})
            self.identity_cache[wiki_title] = None
            return None
        apple_id = apple_ids[0] if apple_ids else None
        by_qid = [n for n in self.nodes.values() if n["type"] == "Artist" and qid and n.get("wikidata_qid") == qid]
        if len(by_qid) == 1:
            node = by_qid[0]
        elif len(by_qid) > 1:
            self.review_queue.append({"name": name, "qid": qid, "reason": "duplicate_qid_nodes"})
            self.identity_cache[wiki_title] = None
            return None
        elif apple_id and "itunes:artist:" + apple_id in self.nodes:
            node = self.nodes["itunes:artist:" + apple_id]
            old_qid = node.get("wikidata_qid")
            if old_qid and old_qid != qid:
                self.review_queue.append({"name": name, "qid": qid, "reason": "external_id_conflict"})
                self.identity_cache[wiki_title] = None
                return None
            node["wikidata_qid"] = qid
            node["wikipedia_pageid"] = identity.get("pageid")
            self.merge_count += 1
        else:
            collisions = [n for n in self.nodes.values() if n["type"] == "Artist" and match_key(n["name"]) == match_key(name)]
            if collisions:
                self.review_queue.append({"name": name, "qid": qid, "wiki_title": wiki_title,
                                          "reason": "name_collision_needs_external_id_review",
                                          "existing_ids": [n["id"] for n in collisions]})
                self.identity_cache[wiki_title] = None
                return None
            new_id = ("itunes:artist:" + apple_id) if apple_id else (
                "wikidata:artist:" + qid if qid else "wikipedia:artist:" + str(identity["pageid"]))
            node = {"id": new_id, "type": "Artist", "name": name,
                    "source_url": "https://www.wikidata.org/wiki/" + qid if qid else identity.get("url"),
                    "source_system": "wikidata" if qid else "wikipedia",
                    "wikidata_qid": qid, "wikipedia_pageid": identity.get("pageid"),
                    "validation_status": "structured_source_identity_candidate",
                    "primary_role": "unknown", "secondary_roles": [],
                    "role_prior_source": "unavailable", "role_prior_status": "unresolved",
                    "role_source": "unavailable", "role_confidence": 0.0}
            if not self.add_node(node):
                self.review_queue.append({"name": name, "qid": qid, "reason": "node_budget"})
                self.identity_cache[wiki_title] = None
                return None
            if apple_id:
                self.bfs_queue.append({"artist_id": apple_id, "artist_node_id": new_id,
                                       "discovery_source": "competition", "identity_status": "wikidata_P2850_match"})
            elif itunes:
                try:
                    results = itunes.search_artist(name)
                except APIError as exc:
                    self.review_queue.append({"name": name, "qid": qid,
                                              "reason": "itunes_search_" + exc.category})
                else:
                    exact = sorted({str(r["artistId"]) for r in results if r.get("artistId")
                                    and match_key(r.get("artistName", "")) == match_key(name)})
                    self.review_queue.append({"name": name, "qid": qid,
                                              "reason": "itunes_candidate_requires_external_id_match",
                                              "itunes_candidate_count": len(exact),
                                              "candidate_cache_policy": "temporary_itunes_cache_only"})
        self.identity_cache[wiki_title] = node["id"]
        return node["id"]

    def add_facts(self, facts, wiki, itunes=None):
        for fact in facts:
            competition_id = fact["competition_id"]
            if competition_id not in self.nodes:
                self.review_queue.append({"name": fact["artist_name"], "reason": "competition_node_budget"})
                continue
            actor = self._resolve_actor(fact["artist_name"], fact.get("artist_wikipedia_title"), wiki, itunes)
            if not actor:
                continue
            if fact.get("occupation_text") and self.nodes[actor].get("primary_role") == "unknown":
                primary, secondary = roles_from_occupation_text(fact["occupation_text"])
                if primary != "unknown":
                    self.nodes[actor].update({"primary_role": primary, "secondary_roles": secondary,
                                              "role_prior_source": fact["source_url"],
                                              "role_prior_status": "structured_occupation_candidate",
                                              "role_source": fact["source_url"], "role_confidence": 0.6})
            relation = fact["relation"]
            if relation == "COACHED_BY":
                coach = self._resolve_actor(fact["coach_name"], fact.get("coach_wikipedia_title"), wiki, itunes)
                if not coach:
                    continue
                target = coach
            else:
                target = competition_id
            added = self.add_edge({"source": actor, "target": target, "relation": relation,
                                   "source_system": fact["source_system"], "source_url": fact["source_url"],
                                   "source_record": fact["source_record"], "evidence": fact["evidence"],
                                   "validation_status": "structured_source_candidate",
                                   "confidence": 0.85, "storage_rights": "permitted",
                                   "competition_id": competition_id,
                                   "source_license": "CC-BY-SA; attribution and revision in source_url"})
            if added and actor not in self.base_node_ids:
                self.discovery_paths.append({"competition_id": competition_id,
                                             "new_artist_id": actor,
                                             "path": competition_id + " → " + actor,
                                             "source_url": fact["source_url"]})

    def validate(self):
        if len(self.nodes) > self.max_nodes:
            raise ValueError("V6 node budget exceeded")
        if any(n["type"] not in NODE_TYPES for n in self.nodes.values()):
            raise ValueError("Invalid node type")
        for edge in self.edges.values():
            if edge["relation"] not in SCHEMA or edge["source"] not in self.nodes or edge["target"] not in self.nodes:
                raise ValueError("Dangling or unsupported edge")
            if (self.nodes[edge["source"]]["type"], self.nodes[edge["target"]]["type"]) != SCHEMA[edge["relation"]]:
                raise ValueError("Wrong edge direction")
            if not edge.get("source_url") or not edge.get("evidence"):
                raise ValueError("Missing edge provenance")
        return True

    def metrics(self, stop_reason):
        self.validate()
        by_relation = Counter(e["relation"] for e in self.edges.values())
        by_type = Counter(n["type"] for n in self.nodes.values())
        producer_discovery = producer_paths(list(self.nodes.values()), list(self.edges.values()),
                                            [n["id"] for n in self.nodes.values()
                                             if n["type"] == "Artist" and n["id"] in self.base_node_ids])
        return {"run_id": self.run_id, "base_run_id": self.v5_run_id,
                "stop_reason": stop_reason, "nodes": len(self.nodes), "edges": len(self.edges),
                "nodes_by_type": dict(by_type),
                "edges_by_relation": {relation: by_relation[relation] for relation in SCHEMA},
                "active_relation_types": sum(bool(by_relation[r]) for r in SCHEMA),
                "role_audit": self.role_audit,
                "catalog_role_unresolved": len(self.catalog_associations),
                "catalog_only_songs_pruned": len(self.catalog_only_songs_pruned),
                "role_verified_PERFORMED": sum(e["relation"] == "PERFORMED" and e.get("validation_status") == "role_verified" for e in self.edges.values()),
                "role_verified_PRODUCED": sum(e["relation"] == "PRODUCED" and e.get("validation_status") == "role_verified" for e in self.edges.values()),
                "role_verified_SONGWRITER_OF": sum(e["relation"] == "SONGWRITER_OF" and e.get("validation_status") == "role_verified" for e in self.edges.values()),
                "competitions": self.competitions,
                "competition_artists_new": sum(n["type"] == "Artist" and n["id"] not in self.base_node_ids for n in self.nodes.values()),
                "artist_external_id_merges": self.merge_count,
                "competition_bfs_queue": len(self.bfs_queue),
                "producer_bfs_paths": len(producer_discovery),
                "producer_bfs_artists_discovered": len({p["discovered_artist"] for p in producer_discovery}),
                "review_queue": len(self.review_queue),
                "node_budget_rejections": self.node_budget_rejections,
                "source_failures": self.source_failures,
                "usage_status": "private_preview_mixed_sources_itunes_rights_pending"}

    def preview(self):
        report = self.metrics("preview")
        return {"mode": "temporary_catalog_preview", "scope": "v6_role_competition",
                "run_id": self.run_id, "metrics": {"edges_by_relation": report["edges_by_relation"]},
                "nodes": list(self.nodes.values()), "edges": list(self.edges.values()),
                "feature_review_candidates": [r for r in self.review_queue if "feat" in r.get("reason", "")]}
