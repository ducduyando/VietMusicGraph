"""Read-only application views over locally verified VietMusicGraph artifacts."""

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
import json
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

from vietmusicgraph.core.io import read_csv, read_json
from vietmusicgraph.evaluation.corpus_quality import verify_corpus
from vietmusicgraph.evaluation.graph_quality import eligibility
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.knowledge_graph.snapshot import verify_run
from vietmusicgraph.preprocessing.normalize import accentless_candidate_key, match_key

ROOT = Path(__file__).resolve().parents[2]
POLICIES = {"strict": {"strict"}, "working": {"strict", "working_only"}}
SNAPSHOTS = ("G0", "G2", "G2_IMPROVED", "G2_TOPIC")
EXPANDED_TOPIC_RUN = next(
    (
        ROOT / "results" / name
        for name in (
            "career-relations-full-inference",
            "career-relations-credit-enrichment",
            "career-relations-expanded-slm",
            "career-relations-expanded-slm-first",
            "career-relations-expanded-history",
            "career-relations-expanded",
        )
        if (ROOT / "results" / name / "analysis/layer_summary.json").is_file()
        and (ROOT / "results" / name / "qa/summary.json").is_file()
    ),
    ROOT / "results/career-relations-expanded",
)
TOPIC_RUN = Path(
    os.getenv("VMG_APP_CAREER_RUN")
    or (
        str(EXPANDED_TOPIC_RUN)
        if (EXPANDED_TOPIC_RUN / "analysis/layer_summary.json").is_file()
        else str(ROOT / "results/career-relations-final")
    )
)
CORPUS_PATH = Path(os.getenv("VMG_APP_CORPUS", str(ROOT / "data/canonical/corpus")))
TOPIC_GROUPS = {
    "exclusive": {"WROTE_EXCLUSIVELY_FOR"},
    "performance": {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH", "MEMBER_OF"},
    "management": {"MANAGED_BY", "SIGNED_TO_LABEL"},
    "mentorship": {"COACHED_BY"},
}


def _improved_run():
    for run in (
        "consolidated-corpus",
        "consolidated-corpus-partial",
        "consolidated-corpus-review",
        "explicit-credit-verification",
    ):
        if (ROOT / "data/runs" / run / "snapshots/G2/manifest.json").is_file():
            return run
    return None


def snapshot_path(name):
    configured = os.getenv(f"VMG_APP_{name}_SNAPSHOT")
    if configured:
        return Path(configured).resolve()
    if name == "G2_IMPROVED" and (run := _improved_run()):
        return ROOT / "data/runs" / run / "snapshots/G2"
    if name == "G2_TOPIC":
        return TOPIC_RUN / "snapshots/G2"
    return ROOT / "data" / "snapshots" / name


def _aliases(value):
    if isinstance(value, str):
        return [part.strip() for part in value.split("|") if part.strip()]
    return [item for item in value or [] if isinstance(item, str)]


def _http(url):
    try:
        return isinstance(url, str) and urlsplit(url).scheme in {"http", "https"} and urlsplit(url).hostname
    except ValueError:
        return False


def _public_node(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "type": row["type"],
        "aliases": _aliases(row.get("aliases")),
        "primary_role": row.get("primary_role"),
        "secondary_roles": _aliases(row.get("secondary_roles")),
        "sources": list(dict.fromkeys(url for url in row.get("source_urls", []) if _http(url))),
        "wikipedia_url": row.get("wikipedia_url") if _http(row.get("wikipedia_url")) else None,
    }


def public_evidence(records):
    return [
        {
            "id": record["id"],
            "source_url": record["source_url"] if _http(record["source_url"]) else None,
            "source_record": record["source_record"],
            "text": record["evidence"],
            "method": record["attribution_method"],
            "status": record["validation_status"],
            "source_rights": record["storage_rights"],
        }
        for record in records
    ]


def _public_edge(row):
    return {
        "id": row.get("edge_id") or relationship_id(row),
        "source": row["source"],
        "target": row["target"],
        "relation": row["relation"],
        "status": row.get("validation_status"),
        "eligibility": eligibility(row),
        "source_rights": row.get("storage_rights"),
        "evidence": public_evidence(edge_evidence(row)),
        **{
            k: row[k]
            for k in (
                "event_type",
                "event_year",
                "contract_status",
                "start_date",
                "end_date",
                "competition_id",
                "stage_scope",
                "supporting_edge_ids",
            )
            if k in row
        },
    }


def other(edge, node):
    return edge["target"] if edge["source"] == node else edge["source"]


@dataclass
class SnapshotView:
    name: str
    manifest: dict
    nodes: dict
    lookup: list
    edges: list
    incident: dict

    @classmethod
    def read(cls, name, path):
        manifest = verify_run(path)
        graph = read_json(path / "preview.json")
        nodes = {row["id"]: _public_node(row) for row in graph["nodes"]}
        lookup = []
        for node in nodes.values():
            names = [node["name"], *node["aliases"]]
            lookup.append((node, tuple(map(match_key, names)), tuple(map(accentless_candidate_key, names))))
        edges = [_public_edge(row) for row in graph["edges"]]
        incident = defaultdict(list)
        for edge in sorted(
            edges, key=lambda row: (row["eligibility"] != "strict", row["relation"], row["id"])
        ):
            incident[edge["source"]].append(edge)
            if edge["target"] != edge["source"]:
                incident[edge["target"]].append(edge)
        return cls(name, manifest, nodes, lookup, edges, incident)

    def search(self, query, kind, limit, community_ids=None):
        key, plain = match_key(query), accentless_candidate_key(query)
        found = []
        for node, names, alternatives in self.lookup:
            if (kind and node["type"] != kind) or (
                community_ids is not None and node["id"] not in community_ids
            ):
                continue
            score = (
                0
                if key == names[0]
                else 1
                if key in names
                else 2
                if plain in alternatives
                else 3
                if any(n.startswith(key) for n in names)
                else 4
                if any(plain in n for n in alternatives)
                else None
            )
            if score is not None:
                found.append((score, names[0], node["id"], node))
        return [item[3] for item in sorted(found, key=lambda row: row[:3])[:limit]]

    def statistics(self, policy):
        nodes = Counter(row["type"] for row in self.nodes.values())
        edges = Counter(row["eligibility"] for row in self.edges)
        return {
            "snapshot": self.name,
            "snapshot_id": self.manifest["id"],
            "nodes": len(self.nodes),
            "relationships": len(self.edges),
            "semantic_relationships": edges["strict"] + edges["working_only"],
            "policy_relationships": sum(edges[key] for key in POLICIES[policy]),
            "node_types": dict(nodes),
            "eligibility": dict(edges),
            "source_rights_status": self.manifest.get("source_rights_status"),
        }

    def shared_producer_pair(self, policy):
        performers_by_song = defaultdict(set)
        songs_by_producer = defaultdict(set)
        for edge in self.edges:
            if edge["eligibility"] not in POLICIES[policy]:
                continue
            if edge["relation"] in {"PERFORMED", "FEATURED_ON"}:
                performers_by_song[edge["target"]].add(edge["source"])
            if edge["relation"] == "PRODUCED":
                songs_by_producer[edge["source"]].add(edge["target"])
        for producer, songs in sorted(songs_by_producer.items()):
            credited = sorted(song for song in songs if performers_by_song[song] - {producer})
            for left, right in combinations(credited, 2):
                for first in sorted(performers_by_song[left] - {producer}):
                    for second in sorted(performers_by_song[right] - {producer, first}):
                        names = [self.nodes[identifier]["name"] for identifier in (first, second)]
                        if all(len(self.search(name, "Artist", 2)) == 1 for name in names):
                            return tuple(names)
        return None

    def graph_for(self, ids, edges, omitted=0):
        return {
            "snapshot": self.name,
            "nodes": [self.nodes[key] for key in ids],
            "edges": list(edges),
            "omitted_edges": omitted,
        }

    def neighborhood(self, identifier, policy, hops, limit, relation=None, kind=None, community_ids=None):
        found = {identifier: 0}
        collected = {}
        queue = deque([identifier])
        omitted = 0
        while queue:
            here = queue.popleft()
            if found[here] == hops:
                continue
            for edge in self.incident[here]:
                neighbor = other(edge, here)
                if (
                    edge["eligibility"] not in POLICIES[policy]
                    or (relation and edge["relation"] != relation)
                    or (kind and self.nodes[neighbor]["type"] != kind and neighbor != identifier)
                    or (
                        community_ids is not None and neighbor not in community_ids and neighbor != identifier
                    )
                ):
                    continue
                if edge["id"] in collected:
                    continue
                if len(collected) >= limit or (neighbor not in found and len(found) >= limit + 1):
                    omitted += 1
                    continue
                if neighbor not in found:
                    found[neighbor] = found[here] + 1
                    queue.append(neighbor)
                collected[edge["id"]] = edge
        return self.graph_for(found, collected.values(), omitted)

    def path(self, source, target, policy, max_hops, relation=None):
        previous = {source: (None, None, 0)}
        queue = deque([source])
        while queue and target not in previous:
            here = queue.popleft()
            depth = previous[here][2]
            if depth == max_hops:
                continue
            for edge in self.incident[here]:
                neighbor = other(edge, here)
                if (
                    neighbor not in previous
                    and edge["eligibility"] in POLICIES[policy]
                    and (not relation or edge["relation"] == relation)
                ):
                    previous[neighbor] = (here, edge, depth + 1)
                    queue.append(neighbor)
        if target not in previous:
            return {**self.graph_for([], []), "found": False, "hops": None}
        ids, edges = [target], []
        cursor = target
        while cursor != source:
            cursor, edge, _ = previous[cursor]
            ids.append(cursor)
            edges.append(edge)
        return {**self.graph_for(reversed(ids), reversed(edges)), "found": True, "hops": len(edges)}

    def artist(self, identifier, policy):
        node = self.nodes[identifier]
        grouped = defaultdict(dict)
        for edge in self.incident[identifier]:
            if edge["eligibility"] not in POLICIES[policy]:
                continue
            subject = other(edge, identifier)
            neighbor = self.nodes[subject]
            grouped[neighbor["type"]].setdefault(subject, {"node": neighbor, "relations": []})[
                "relations"
            ].append(edge)
        counts = {key: len(values) for key, values in grouped.items()}
        # List previews are bounded. Counts include all eligible unique neighbors.
        entries = {key: list(values.values())[:30] for key, values in grouped.items()}
        credits = []
        for song_id in grouped.get("Song", {}):
            for edge in self.incident[song_id]:
                if (
                    edge["relation"] not in {"PRODUCED", "SONGWRITER_OF"}
                    or edge["eligibility"] not in POLICIES[policy]
                    or edge["source"] == identifier
                ):
                    continue
                credits.append(
                    {"node": self.nodes[edge["source"]], "product": self.nodes[song_id], "relation": edge}
                )
        sources = list(
            dict.fromkeys(
                [
                    *(node["sources"]),
                    *(
                        item["source_url"]
                        for edge in self.incident[identifier]
                        if edge["eligibility"] in POLICIES[policy]
                        for item in edge["evidence"]
                        if item["source_url"]
                    ),
                ]
            )
        )
        return {
            "artist": node,
            "counts": counts,
            "groups": entries,
            "credits": credits[:30],
            "sources": sources[:16],
            "biography": biography(node),
            "topic_groups": {
                group: [
                    {"node": self.nodes[other(edge, identifier)], "relation": edge}
                    for edge in self.incident[identifier]
                    if edge["relation"] in relations and edge["eligibility"] in POLICIES[policy]
                ][:40]
                for group, relations in TOPIC_GROUPS.items()
            },
        }


@lru_cache(maxsize=4)
def _load(name, path, modified):
    return SnapshotView.read(name, path)


def load(name):
    path = snapshot_path(name)
    stamp = (path / "manifest.json").stat().st_mtime_ns
    return _load(name, path, stamp)


@lru_cache(maxsize=2)
def _documents(path, modified):
    verify_corpus(path)
    with (path / "documents.jsonl").open(encoding="utf-8") as stream:
        return [json.loads(row) for row in stream if row.strip()]


def _article_key(url):
    if not _http(url):
        return None
    parsed = urlsplit(url)
    if parsed.hostname != "vi.wikipedia.org" or not parsed.path.startswith("/wiki/"):
        return None
    return match_key(unquote(parsed.path.removeprefix("/wiki/")).replace("_", " "))


def biography(node):
    # A page identity bound in the graph, not a mere name match, is required.
    keys = {_article_key(url) for url in (node.get("wikipedia_url"), *node["sources"])} - {None}
    if not keys:
        return None
    path = CORPUS_PATH
    try:
        documents = _documents(path, (path / "manifest.json").stat().st_mtime_ns)
    except (OSError, ValueError):
        return None
    for doc in documents:
        if _article_key(doc.get("source_url")) in keys:
            paragraphs = [part.strip() for part in doc["text"].split("\n\n") if len(part.strip()) > 140]
            if paragraphs:
                return {
                    "text": paragraphs[0][:650],
                    "title": doc["title"],
                    "url": doc["revision_url"],
                    "source_rights": doc["source_rights"],
                }
    return None


def analytics_path(name):
    specific = os.getenv(f"VMG_APP_{name}_ANALYTICS")
    if specific:
        return Path(specific).resolve()
    if name == "G2_IMPROVED" and (run := _improved_run()):
        return ROOT / "results" / run / "network_analysis/g2"
    candidates = [ROOT / "results" / "network_analysis" / name.lower()]
    candidates.extend(
        sorted((ROOT / "data" / "runs").glob(f"*/network_analysis/{name.lower()}"), reverse=True)
    )
    return next((path for path in candidates if (path / "artist_metrics.json").is_file()), candidates[0])


@lru_cache(maxsize=8)
def _json_at(path, modified):
    return read_json(path)


@lru_cache(maxsize=8)
def _csv_at(path, modified):
    return read_csv(path)


def analytics(view, policy):
    path = analytics_path(view.name)
    source = path / "artist_metrics.json"
    try:
        data = _json_at(source, source.stat().st_mtime_ns)
        if data.get("snapshot_id") == view.manifest["id"]:
            values = data.get("policies", {}).get(policy)
            if values:
                return path, values
    except (OSError, ValueError, TypeError):
        pass
    return path, None


def artist_network(view, identifier, policy):
    path, metrics = analytics(view, policy)
    file = path / "networks" / f"{policy}.json"
    try:
        graph = _json_at(file, file.stat().st_mtime_ns)
    except (OSError, ValueError):
        return None
    if graph.get("snapshot_id") != view.manifest["id"]:
        return None
    scores = {row["id"]: row for row in (metrics or {}).get("artists", [])}
    eligible = [edge for edge in graph["edges"] if identifier in (edge["source"], edge["target"])]
    eligible.sort(key=lambda edge: (-edge["weight"], other(edge, identifier)))
    subset = collaboration_graph(
        view, {identifier, *(other(edge, identifier) for edge in eligible[:24])}, eligible[:24], scores
    )
    ranked = [
        {
            **edge,
            "partner": view.nodes[other(edge, identifier)],
            "metrics": scores.get(other(edge, identifier)),
        }
        for edge in eligible
    ]
    return {"graph": subset, "partners": ranked[:30], "partner_count": len(ranked)}


def collaboration_graph(view, ids, edges, scores):
    nodes = [
        {
            **view.nodes[key],
            "centrality": (scores.get(key) or {}).get("pagerank"),
            "community": (scores.get(key) or {}).get("community"),
        }
        for key in sorted(ids)
        if key in view.nodes
    ]
    links = [
        {
            **edge,
            "id": f"collaboration-{index}",
            "relation": "SHARED_PRODUCTS",
            "eligibility": "projection",
            "evidence": [],
        }
        for index, edge in enumerate(edges)
        if edge["source"] in ids and edge["target"] in ids
    ]
    return {"snapshot": view.name, "nodes": nodes, "edges": links, "omitted_edges": 0}


def network_rows(view, policy):
    path, values = analytics(view, policy)
    return values or {}, path


def score_graph(view, policy, graph):
    values, _ = network_rows(view, policy)
    scores = {row["id"]: row for row in values.get("artists", [])}
    return {
        **graph,
        "nodes": [
            {
                **node,
                "centrality": scores[node["id"]].get("pagerank"),
                "community": scores[node["id"]].get("community"),
            }
            if node["id"] in scores
            else node
            for node in graph["nodes"]
        ],
    }


def csv_artifact(path, name):
    source = path / name
    try:
        return _csv_at(source, source.stat().st_mtime_ns)
    except (OSError, ValueError):
        return []
