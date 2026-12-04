"""Cache-first v6.1 preview with a separate iTunes catalog association layer."""
from collections import Counter, defaultdict
import copy

from .models import NODE_TYPES, SCHEMA
from .normalize import match_key
from .roles_v6 import load_role_priors
from .v6_pipeline import V6Preview


def normalize_catalog(rows):
    """The old iTunes artistId is a catalog link, never a performer credit."""
    result = {}
    for row in rows:
        artist, song = row.get("artist_id"), row.get("song_id") or row.get("track_id")
        if not artist or not song or not row.get("source_url") or not row.get("evidence"):
            raise ValueError("Catalog association lacks identity or provenance")
        key = (artist, song)
        result[key] = {"artist_id": artist, "track_id": song,
                       "source_url": row["source_url"], "source_system": row.get("source_system", "itunes"),
                       "source_record": row.get("source_record", ""), "evidence": row["evidence"],
                       "relation_status": "catalog_association_role_unresolved",
                       "storage_rights": "pending"}
    return list(result.values())


class V61Preview:
    def __init__(self, v5_state, v6_preview, v6_metrics, catalog_rows, role_priors, *,
                 run_id="v6.1-preview-001", max_nodes=2200):
        if v5_state.get("run_id") != "v5-preview-001" or v6_preview.get("run_id") != "v6-preview-001":
            raise ValueError("Unexpected immutable baseline")
        self.graph = V6Preview(v5_state, role_priors, run_id=run_id, max_nodes=max_nodes)
        self.v5_nodes = {n["id"]: n for n in v5_state["nodes"]}
        for original in v6_preview["nodes"]:
            node = copy.deepcopy(original)
            if node["type"] == "Artist":
                node.setdefault("role_source", node.get("role_prior_source", "unavailable"))
                node.setdefault("role_confidence", 0.0 if node.get("primary_role") == "unknown" else 0.2)
            if node["id"] in self.graph.nodes:
                # Keep current v6.1 role priors, but retain any external IDs
                # and other identity metadata resolved by the immutable v6 run.
                for key, value in node.items():
                    if key not in {"primary_role", "secondary_roles", "role_prior_source",
                                   "role_prior_status", "role_source", "role_confidence"}:
                        self.graph.nodes[node["id"]][key] = value
                continue
            if not self.graph.add_node(node):
                raise ValueError("V6 baseline exceeds node budget")
        for edge in v6_preview["edges"]:
            self.graph.add_edge(copy.deepcopy(edge))
        self.graph.competitions = copy.deepcopy(v6_metrics["competitions"])
        self.graph.merge_count = v6_metrics.get("artist_external_id_merges", 0)
        self.catalog = normalize_catalog(catalog_rows)
        self.restored_songs = 0
        self.cache_missing_identities = 0
        self.competition_candidates = Counter()
        self.v6_node_ids = {n["id"] for n in v6_preview["nodes"]}
        self.v6_edge_keys = {self.graph.edge_key(e) for e in v6_preview["edges"]}
        self.validate()

    def add_competition_facts(self, facts, resolver):
        self.competition_candidates.update(f["relation"] for f in facts)
        self.graph.add_facts(facts, resolver)
        self.cache_missing_identities = getattr(resolver, "cache_misses", 0)

    def restore_catalog_songs(self):
        # Competition and its artists have already consumed their node budget.
        for song_id in sorted({a["track_id"] for a in self.catalog}):
            if song_id in self.graph.nodes:
                continue
            source = self.v5_nodes.get(song_id)
            if not source or source["type"] != "Song":
                raise ValueError("Catalog recording is absent from v5 checkpoint")
            if not self.graph.add_node(copy.deepcopy(source)):
                break
            self.restored_songs += 1

    def validate(self):
        self.graph.validate()
        if len(self.catalog) != len({(a["artist_id"], a["track_id"]) for a in self.catalog}):
            raise ValueError("Duplicate catalog association")
        known = set(self.v5_nodes) | set(self.graph.nodes)
        if any(a["artist_id"] not in known or a["track_id"] not in self.v5_nodes or
               (self.graph.nodes.get(a["artist_id"]) or self.v5_nodes.get(a["artist_id"], {})).get("type") != "Artist" or
               self.v5_nodes[a["track_id"]]["type"] != "Song" for a in self.catalog):
            raise ValueError("Catalog association has dangling source identity")
        if any(e["relation"] in {"PERFORMED", "PRODUCED", "SONGWRITER_OF"}
               and e.get("validation_status") != "role_verified" for e in self.graph.edges.values()):
            raise ValueError("Unverified role credit in semantic layer")
        return True

    def catalog_materialized(self):
        ids = set(self.graph.nodes)
        return [a for a in self.catalog if a["artist_id"] in ids and a["track_id"] in ids]

    def discovery_paths(self):
        """Catalog/feature traversals are discovery candidates, not KG edges."""
        by_song = defaultdict(set)
        for a in self.catalog_materialized():
            by_song[a["track_id"]].add(a["artist_id"])
        featured = defaultdict(set)
        for edge in self.graph.edges.values():
            if edge["relation"] == "FEATURED_ON":
                featured[edge["target"]].add(edge["source"])
        paths = []
        for song, artists in sorted(by_song.items()):
            if len(artists) >= 2:
                for source in sorted(artists):
                    for target in sorted(artists - {source}):
                        paths.append({"start": source, "via": song, "end": target,
                                      "depth": 1, "discovery_source": "shared_catalog_recording",
                                      "validation_status": "candidate", "path": f"{source} → {song} → {target}"})
            for source in sorted(artists):
                for target in sorted(featured.get(song, set()) - {source}):
                    paths.append({"start": source, "via": song, "end": target,
                                  "depth": self.graph.nodes[target].get("depth", 1),
                                  "discovery_source": "catalog_to_feature_candidate",
                                  "validation_status": "candidate", "path": f"{source} → {song} → {target}"})
        return paths

    def metrics(self):
        self.validate()
        nodes, edges = list(self.graph.nodes.values()), list(self.graph.edges.values())
        node_ids = {n["id"] for n in nodes}
        semantic_touch = {id for e in edges for id in (e["source"], e["target"])}
        materialized = self.catalog_materialized()
        catalog_touch = {id for a in materialized for id in (a["artist_id"], a["track_id"])}
        candidate = sum(e.get("validation_status") not in {"human_verified", "role_verified"} for e in edges)
        verified = len(edges) - candidate
        by_type = Counter(n["type"] for n in nodes)
        by_relation = Counter(e["relation"] for e in edges)
        by_role = Counter(n.get("primary_role", "unknown") for n in nodes if n["type"] == "Artist")
        catalog_song_ids = {a["track_id"] for a in materialized}
        semantic_song_ids = {n["id"] for n in nodes if n["type"] == "Song" and n["id"] in semantic_touch}
        return {"run_id": self.graph.run_id, "base_runs": ["v5-preview-001", "v6-preview-001"],
                "status": "cache_rebuild_completed", "max_nodes": self.graph.max_nodes,
                "nodes": len(nodes), "semantic_edges": len(edges), "candidate_edges": candidate,
                "verified_edges": verified,
                "nodes_by_type": {t: by_type[t] for t in NODE_TYPES},
                "edges_by_relation": {r: by_relation[r] for r in SCHEMA},
                "artists_by_primary_role": dict(by_role),
                "active_relation_types": sum(bool(by_relation[r]) for r in SCHEMA),
                "catalog_associations": len(self.catalog),
                "catalog_associations_materialized": len(materialized),
                "catalog_layer_unique_nodes": len({id for a in self.catalog for id in (a["artist_id"], a["track_id"])}),
                "restored_songs": self.restored_songs,
                "songs_connected_semantic": len(semantic_song_ids),
                "songs_connected_catalog": len(catalog_song_ids),
                "semantic_orphan_nodes": len(node_ids - semantic_touch),
                "catalog_orphan_nodes_in_materialized_graph": len(node_ids - catalog_touch),
                "orphan_nodes_in_both_layers": len(node_ids - semantic_touch - catalog_touch),
                "competition_candidates_parsed": dict(self.competition_candidates),
                "competition_edges_new": sum(k not in self.v6_edge_keys and e["relation"] in
                                             {"CONTESTANT_IN", "COACH_IN", "JUDGE_IN", "COACHED_BY"}
                                             for k, e in self.graph.edges.items()),
                "competition_artists_new_vs_v6": sum(n["type"] == "Artist" and n["id"] not in self.v6_node_ids
                                                      for n in nodes),
                "identity_merges_total": self.graph.merge_count,
                "review_queue": len(self.graph.review_queue),
                "review_queue_unique_names": len({match_key(r.get("name", "")) for r in self.graph.review_queue}),
                "offline_identity_cache_misses": self.cache_missing_identities,
                "catalog_feature_discovery_paths": sum(p["discovery_source"] == "catalog_to_feature_candidate"
                                                       for p in self.discovery_paths()),
                "catalog_shared_recording_paths": sum(p["discovery_source"] == "shared_catalog_recording"
                                                      for p in self.discovery_paths()),
                "node_budget_rejections": self.graph.node_budget_rejections,
                "usage_status": "private_preview_itunes_catalog_rights_pending"}

    def preview(self):
        m = self.metrics()
        return {"mode": "temporary_catalog_preview", "scope": "v61_role_competition",
                "run_id": self.graph.run_id,
                "metrics": {"edges_by_relation": m["edges_by_relation"]},
                "nodes": list(self.graph.nodes.values()), "edges": list(self.graph.edges.values()),
                "catalog_associations": self.catalog_materialized(),
                "feature_review_candidates": []}
