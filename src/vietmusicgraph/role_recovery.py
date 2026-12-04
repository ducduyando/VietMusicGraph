"""Conservative role recovery from a preserved v6.1 music graph.

Catalog artistId, names, titles and occupation are review context only. A role
edge requires a separately reviewed recording-level credit with storage rights.
"""
from collections import Counter
import copy
import csv
from pathlib import Path
from urllib.parse import urlparse

from .models import NODE_TYPES, SCHEMA
from .normalize import match_key

ROLE_MAP = {
    "performer": "PERFORMED", "vocalist": "PERFORMED", "rapper": "PERFORMED",
    "producer": "PRODUCED",
    "songwriter": "SONGWRITER_OF", "composer": "SONGWRITER_OF", "lyricist": "SONGWRITER_OF",
}
ROLE_WORDS = {
    "PERFORMED": ("perform", "vocal", "rap", "trình bày", "biểu diễn", "thể hiện"),
    "PRODUCED": ("produc", "sản xuất"),
    "SONGWRITER_OF": ("songwrit", "compos", "lyric", "sáng tác", "viết lời", "soạn nhạc"),
}
ACCEPTED_SOURCE_SYSTEMS = {"wikipedia", "wikidata", "official_artist", "official_label",
                           "official_program", "licensed_credit_source"}


def load_seed_aliases(path):
    aliases = {}
    with Path(path).open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            names = [row.get("name", ""), *(row.get("aliases", "").split("|"))]
            clean = sorted({name.strip() for name in names if name.strip()})
            for name in clean:
                aliases[match_key(name)] = clean
    return aliases


class RoleRecovery:
    def __init__(self, baseline_preview, associations, *, seed_aliases=None,
                 run_id="v6.1-role-recovery-001"):
        if baseline_preview.get("run_id") != "v6.1-preview-001":
            raise ValueError("Role recovery requires the v6.1 disk snapshot")
        if baseline_preview.get("scope") != "v61_role_competition":
            raise ValueError("Unexpected v6.1 scope")
        self.run_id = run_id
        self.nodes = copy.deepcopy(baseline_preview["nodes"])
        self.edges = copy.deepcopy(baseline_preview["edges"])
        self.baseline_nodes = copy.deepcopy(self.nodes)
        self.baseline_edges = copy.deepcopy(self.edges)
        self.by_id = {node["id"]: node for node in self.nodes}
        self.aliases = seed_aliases or {}
        self.associations = list(associations)
        self.association_keys = {(row["artist_id"], row["track_id"]) for row in self.associations}
        self.accepted_credits = []
        self.evidence_review = []
        self.source_coverage = Counter(row.get("source_system", "unknown") for row in self.associations)
        self.validate()

    def validate(self):
        if len(self.by_id) != len(self.nodes) or any(n["type"] not in NODE_TYPES for n in self.nodes):
            raise ValueError("Duplicate or invalid baseline node")
        if len(self.association_keys) != len(self.associations):
            raise ValueError("Duplicate catalog association")
        for row in self.associations:
            artist, song = self.by_id.get(row["artist_id"]), self.by_id.get(row["track_id"])
            if not artist or not song or artist["type"] != "Artist" or song["type"] != "Song":
                raise ValueError("Catalog association has missing/mistyped endpoint")
            if not row.get("source_url") or not row.get("evidence") or not row.get("storage_rights"):
                raise ValueError("Catalog association lacks provenance")
            if row.get("source_system") == "itunes" and not all(
                    token in row.get("source_record", "")
                    for token in (row["artist_id"].rsplit(":", 1)[-1], row["track_id"].rsplit(":", 1)[-1])):
                raise ValueError("Catalog record does not identify the asserted artist and track")
        keys = set()
        for edge in self.edges:
            source, target = self.by_id.get(edge["source"]), self.by_id.get(edge["target"])
            if not source or not target or edge["relation"] not in SCHEMA:
                raise ValueError("Dangling or unknown semantic edge")
            if (source["type"], target["type"]) != SCHEMA[edge["relation"]]:
                raise ValueError("Wrong semantic edge direction")
            if not edge.get("source_url") or not edge.get("source_record") or not edge.get("evidence"):
                raise ValueError("Semantic edge lacks provenance")
            key = edge["source"], edge["relation"], edge["target"]
            if key in keys:
                raise ValueError("Duplicate semantic edge")
            keys.add(key)
        if any(e["relation"] == "VMGCatalogLink" for e in self.edges):
            raise ValueError("Catalog link leaked into semantic graph")
        return True

    def _review_reason(self, row):
        key = row.get("artist_id"), row.get("track_id")
        if key not in self.association_keys:
            return "credit_pair_not_in_baseline_associations"
        relation = ROLE_MAP.get((row.get("role") or "").strip().casefold())
        if relation is None:
            return "unsupported_or_missing_role"
        if row.get("recording_id") != row.get("track_id"):
            return "recording_id_not_exact_track_id"
        if row.get("source_system") not in ACCEPTED_SOURCE_SYSTEMS:
            return "source_not_approved_for_role_credit"
        url = row.get("source_url") or ""
        if urlparse(url).scheme != "https" or not urlparse(url).hostname:
            return "missing_https_source_url"
        if not row.get("source_record") or not row.get("evidence"):
            return "missing_source_record_or_evidence"
        if row.get("storage_rights") != "permitted":
            return "storage_rights_not_confirmed"
        if row.get("validation_status") != "human_verified" or not row.get("reviewed_by"):
            return "manual_credit_review_required"
        try:
            confidence = float(row.get("confidence", ""))
        except (TypeError, ValueError):
            return "invalid_confidence"
        if not 0.0 <= confidence <= 1.0:
            return "invalid_confidence"
        if not any(word in row["evidence"].casefold() for word in ROLE_WORDS[relation]):
            return "role_not_explicit_in_evidence"
        return None

    def add_credit_evidence(self, rows):
        """Only a reviewed, recording-specific, rights-cleared row may add an edge."""
        existing = {(e["source"], e["relation"], e["target"]) for e in self.edges}
        for row in rows:
            reason = self._review_reason(row)
            if reason:
                self.evidence_review.append({**row, "review_reason": reason})
                continue
            relation = ROLE_MAP[row["role"].strip().casefold()]
            key = row["artist_id"], relation, row["track_id"]
            if key in existing:
                self.evidence_review.append({**row, "review_reason": "duplicate_role_edge"})
                continue
            edge = {"source": row["artist_id"], "target": row["track_id"], "relation": relation,
                    "source_url": row["source_url"], "source_system": row["source_system"],
                    "source_record": row["source_record"], "evidence": row["evidence"],
                    "role": row["role"].strip().casefold(), "recording_id": row["recording_id"],
                    "confidence": float(row["confidence"]), "validation_status": "role_verified",
                    "storage_rights": "permitted", "reviewed_by": row["reviewed_by"]}
            self.edges.append(edge)
            self.accepted_credits.append(edge)
            existing.add(key)
        self.validate()

    def unresolved_rows(self):
        credited = {(e["source"], e["target"]) for e in self.accepted_credits}
        rows = []
        for association in self.associations:
            artist_id, song_id = association["artist_id"], association["track_id"]
            if (artist_id, song_id) in credited:
                continue
            artist, song = self.by_id[artist_id], self.by_id[song_id]
            role_prior = artist.get("primary_role", "unknown")
            rows.append({"artist_id": artist_id, "track_id": song_id,
                         "artist_name": artist.get("name", ""), "song_name": song.get("name", ""),
                         "artist_aliases": self.aliases.get(match_key(artist.get("name", "")), []),
                         "role_search_prior": role_prior,
                         "reason": "no_reviewed_recording_level_role_evidence",
                         "source_system": association.get("source_system", "itunes"),
                         "source_url": association["source_url"],
                         "source_record": association.get("source_record", ""),
                         "evidence": association["evidence"],
                         "catalog_ids_checked": True,
                         "validation_status": "unresolved", "storage_rights": association["storage_rights"]})
        return rows

    def metrics(self, *, preserve_catalog_layer=False):
        self.validate()
        by_type = Counter(n["type"] for n in self.nodes)
        by_relation = Counter(e["relation"] for e in self.edges)
        added = Counter(e["relation"] for e in self.accepted_credits)
        roles_by_pair = Counter((e["source"], e["target"]) for e in self.accepted_credits)
        touched = {node_id for edge in self.edges for node_id in (edge["source"], edge["target"])}
        catalog_touched = {node_id for association in self.associations
                           for node_id in (association["artist_id"], association["track_id"])}
        orphan_types = Counter(n["type"] for n in self.nodes if n["id"] not in touched)
        verified = sum(e.get("validation_status") in {"human_verified", "role_verified"} for e in self.edges)
        return {"run_id": self.run_id, "baseline_run_id": "v6.1-preview-001",
                "baseline_nodes": len(self.baseline_nodes), "baseline_semantic_edges": len(self.baseline_edges),
                "nodes": len(self.nodes), "semantic_edges": len(self.edges),
                "nodes_by_type": {kind: by_type[kind] for kind in NODE_TYPES},
                "edges_by_relation": {kind: by_relation[kind] for kind in SCHEMA},
                "catalog_associations_examined": len(self.associations),
                "new_role_edges": {kind: added[kind] for kind in ("PERFORMED", "PRODUCED", "SONGWRITER_OF")},
                "multi_role_pairs": sum(count > 1 for count in roles_by_pair.values()),
                "unresolved_associations": len(self.unresolved_rows()),
                "semantic_orphan_nodes": len(self.nodes) - len(touched),
                "semantic_orphans_by_type": {kind: orphan_types[kind] for kind in NODE_TYPES},
                "combined_layer_orphan_nodes": len(set(self.by_id) - touched - catalog_touched)
                if preserve_catalog_layer else len(self.nodes) - len(touched),
                "catalog_only_songs_connected": sum(n["type"] == "Song" and n["id"] not in touched
                                                    and n["id"] in catalog_touched for n in self.nodes)
                if preserve_catalog_layer else 0,
                "candidate_semantic_edges": len(self.edges) - verified,
                "verified_semantic_edges": verified,
                "catalog_links_in_discovery_layer": len(self.associations) if preserve_catalog_layer else 0,
                "evidence_rows_rejected": len(self.evidence_review),
                "source_coverage": dict(self.source_coverage),
                "node_preservation_pct": 100 * len({n["id"] for n in self.baseline_nodes} & set(self.by_id)) / len(self.baseline_nodes),
                "baseline_semantic_edges_preserved": sum(e in self.edges for e in self.baseline_edges),
                "catalog_is_semantic_edge": False}

    def preview(self, *, preserve_catalog_layer=False):
        scope = "v61_layered_role_recovery" if preserve_catalog_layer else "v61_role_recovery"
        preview = {"mode": "temporary_catalog_preview" if preserve_catalog_layer else "semantic_role_preview",
                "scope": scope,
                "run_id": self.run_id,
                "metrics": {"edges_by_relation": self.metrics(
                    preserve_catalog_layer=preserve_catalog_layer)["edges_by_relation"]},
                "nodes": self.nodes, "edges": self.edges,
                "feature_review_candidates": []}
        if preserve_catalog_layer:
            preview["catalog_associations"] = copy.deepcopy(self.associations)
        return preview
