"""Explicit cross-source mapping. No fuzzy/name-based entity merging."""
import csv
import re
from uuid import uuid4
from .models import Node
from .normalize import match_key


class IdentityRegistry:
    def __init__(self):
        self.nodes: dict[str, Node] = {}
        self.external: dict[tuple[str, str], str] = {}
        self.wiki_titles: dict[str, str] = {}

    def register(self, node: Node, *, wiki_titles=(), external_ids=()):
        old = self.nodes.get(node.id)
        if old and old != node:
            raise ValueError(f"Identity conflict: {node.id}")
        keys = [(system, str(value)) for system, value in external_ids if value]
        for key in keys:
            if key in self.external and self.external[key] != node.id:
                raise ValueError(f"External ID already mapped: {key}")
        for title in wiki_titles:
            key = match_key(title)
            if key in self.wiki_titles and self.wiki_titles[key] != node.id:
                raise ValueError(f"Ambiguous Wikipedia title: {title}")
        self.nodes[node.id] = node
        self.external.update({key: node.id for key in keys})
        self.wiki_titles.update({match_key(t): node.id for t in wiki_titles})

    def by_title(self, title: str):
        return self.nodes.get(self.wiki_titles.get(match_key(title), ""))

    def by_external(self, system: str, value: str):
        return self.nodes.get(self.external.get((system, str(value)), ""))

    def export_rows(self):
        return [{"entity_id": entity_id, "source_system": system, "source_id": value}
                for (system, value), entity_id in sorted(self.external.items())]


def internal_id(node_type: str) -> str:
    return f"vmg:{node_type.lower()}:{uuid4()}"


def load_verified_registry(path, *, fixture=False):
    registry = IdentityRegistry()
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("verification_status") != "verified":
                continue
            if not row.get("evidence_url") or not row.get("reviewed_by"):
                raise ValueError("Verified identity needs evidence_url and reviewed_by")
            pid = row.get("wikipedia_page_id", "")
            if not pid.isdigit() or int(pid) <= 0:
                raise ValueError("Verified Wikipedia identity requires positive page ID")
            sid = row.get("spotify_id", "")
            if sid and not re.fullmatch(r"[A-Za-z0-9]{22}", sid):
                raise ValueError("Invalid Spotify ID")
            entity_id = row.get("entity_id") or (f"spotify:artist:{sid}" if sid else f"wikipedia:vi:{pid}")
            if fixture:
                entity_id = "fixture:" + entity_id
            node = Node(entity_id, row.get("node_type", "Artist"), row["name"], "wikipedia",
                        row["evidence_url"], pid, fixture,
                        {"wikipedia_title": row["wikipedia_title"], "wikidata_qid": row.get("wikidata_qid", ""),
                         "spotify_id": sid, "identity_reviewed_by": row["reviewed_by"],
                         "recording_identity_confirmed": row.get("recording_identity_confirmed", "").lower() == "true"})
            registry.register(node, wiki_titles=[row["wikipedia_title"]],
                              external_ids=[("wikipedia:vi", pid), ("wikidata", row.get("wikidata_qid", "")), ("spotify", sid)])
    return registry
