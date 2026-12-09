"""Indexed, bounded read access to a rights-scoped graph snapshot."""

from collections import defaultdict, deque
from collections.abc import Iterable
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from typing import Protocol

from vietmusicgraph.evaluation.graph_quality import eligibility as edge_eligibility
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import relationship_id, validate_preview
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run
from vietmusicgraph.preprocessing.normalize import accentless_candidate_key, match_key

TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
ELIGIBILITY = {"strict": {"strict"}, "working": {"strict", "working_only"}}


def _aliases(row: dict) -> set[str]:
    value = row.get("aliases") or []
    aliases = re.split(r"[|;]", value) if isinstance(value, str) else list(value)
    return {match_key(alias) for alias in [row["name"], *aliases] if alias and alias.strip()}


def _tokens(value: str) -> tuple[str, ...]:
    return tuple(TOKEN.findall(match_key(value)))


class GraphRepository(Protocol):
    snapshot_id: str
    nodes: dict[str, dict]
    edges: dict[str, dict]

    def lookup(self, name: str, kind: str | None = None, limit: int = 10) -> list[dict]: ...
    def neighbors(
        self, entity_id: str, relations: Iterable[str] | None = None, limit: int = 50
    ) -> list[dict]: ...


class LocalGraphRepository:
    """Use only canonically valid, eligible relations and retain their original provenance."""

    def __init__(self, preview: dict, *, eligibility: str = "working", validate: bool = True):
        if eligibility not in ELIGIBILITY:
            raise ValueError(f"Unknown graph eligibility: {eligibility}")
        if validate:
            validate_preview(preview)
        self.snapshot_id = preview["run_id"]
        self.eligibility = eligibility
        self.nodes = {row["id"]: row for row in preview["nodes"]}
        self.edges = {}
        self._adjacency = defaultdict(list)
        self._name_index = defaultdict(set)
        self._unaccented = defaultdict(set)
        self._token_index = defaultdict(set)
        self._max_name_tokens = 0
        for row in self.nodes.values():
            for name in _aliases(row):
                self._name_index[name].add(row["id"])
                self._unaccented[accentless_candidate_key(name)].add(row["id"])
                tokens = _tokens(name)
                if tokens:
                    self._token_index[tokens].add(row["id"])
                    self._max_name_tokens = max(len(tokens), self._max_name_tokens)
        for row in preview["edges"]:
            level = edge_eligibility(row)
            if level not in ELIGIBILITY[eligibility]:
                continue
            identifier = relationship_id(row)
            edge = {**row, "id": identifier, "edge_id": identifier, "eligibility": level}
            self.edges[identifier] = edge
            self._adjacency[edge["source"]].append(edge)
            self._adjacency[edge["target"]].append(edge)
        for rows in self._adjacency.values():
            rows.sort(key=lambda item: (item["eligibility"] != "strict", item["relation"], item["id"]))

    @classmethod
    def from_path(cls, snapshot: Path, *, eligibility: str = "working"):
        snapshot = Path(snapshot)
        if snapshot.is_dir():
            verify_run(snapshot)
            snapshot = snapshot / "preview.json"
        return cls(read_preview(snapshot), eligibility=eligibility, validate=False)

    def lookup(self, name: str, kind: str | None = None, limit: int = 10) -> list[dict]:
        key = match_key(name)
        if not key or limit <= 0:
            return []
        key_unaccented = accentless_candidate_key(key)

        def matches(index, index_key):
            return {
                identifier
                for identifier in index.get(index_key, ())
                if not kind or self.nodes[identifier]["type"] == kind
            }

        exact = matches(self._name_index, key)
        unaccented = matches(self._unaccented, key_unaccented) if not exact else set()
        if exact or unaccented:
            ranked = [
                (identifier, 1.0 if exact else 0.92, "exact_or_alias" if exact else "accentless_candidate")
                for identifier in exact or unaccented
            ]
        elif len(key) >= 3:
            scores = {}
            for alias, identifiers in self._unaccented.items():
                if abs(len(alias) - len(key_unaccented)) > max(3, len(key_unaccented) // 2):
                    continue
                score = SequenceMatcher(None, key_unaccented, alias).ratio()
                if score >= 0.76:
                    for identifier in identifiers if not kind else matches(self._unaccented, alias):
                        scores[identifier] = max(score, scores.get(identifier, 0))
            ranked = [(identifier, score, "fuzzy_candidate") for identifier, score in scores.items()]
        else:
            ranked = []
        ranked.sort(key=lambda row: (-row[1], self.nodes[row[0]]["name"], row[0]))
        return [
            {**self.nodes[identifier], "score": score, "match": method}
            for identifier, score, method in ranked[: min(limit, 100)]
        ]

    def mentions(self, text: str, kind: str | None = None) -> list[tuple[str, tuple[str, ...]]]:
        words = _tokens(text)
        events = []
        cursor = 0
        while cursor < len(words):
            matched = None
            for stop in range(min(len(words), cursor + self._max_name_tokens), cursor, -1):
                span = words[cursor:stop]
                if len(" ".join(span)) < 3:
                    continue
                candidates = tuple(
                    sorted(
                        identifier
                        for identifier in self._token_index.get(span, ())
                        if not kind or self.nodes[identifier]["type"] == kind
                    )
                )
                if candidates:
                    matched = stop, (" ".join(span), candidates)
                    break
            if matched:
                cursor, event = matched
                events.append(event)
            else:
                cursor += 1
        return events

    def neighbors(
        self, entity_id: str, relations: Iterable[str] | None = None, limit: int = 50
    ) -> list[dict]:
        allowed = set(relations) if relations is not None else None
        return [
            row for row in self._adjacency.get(entity_id, ()) if allowed is None or row["relation"] in allowed
        ][: max(0, min(limit, 20_000))]

    @staticmethod
    def opposite(edge: dict, entity_id: str) -> str:
        return edge["target"] if edge["source"] == entity_id else edge["source"]

    def expand(
        self,
        entity_ids: Iterable[str],
        relations: Iterable[str] | None = None,
        max_hops: int = 2,
        limit: int = 100,
    ) -> dict:
        bound = max(0, min(limit, 250))
        edges = {}
        seen = {node for node in entity_ids if node in self.nodes}
        queue = deque((node, 0) for node in sorted(seen))
        while queue and len(edges) < bound:
            node, depth = queue.popleft()
            if depth >= min(max_hops, 4):
                continue
            for edge in self.neighbors(node, relations, limit=bound):
                edges[edge["id"]] = edge
                target = self.opposite(edge, node)
                if target not in seen:
                    seen.add(target)
                    queue.append((target, depth + 1))
                if len(edges) >= bound:
                    break
        return {
            "nodes": [self.nodes[node] for node in sorted(seen)],
            "edges": list(edges.values()),
            "snapshot_id": self.snapshot_id,
        }

    def shortest_path(
        self, start: str, end: str, relations: Iterable[str], *, max_hops: int = 4, max_states: int = 4000
    ) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
        queue = deque([(start, (start,), ())])
        seen = {start}
        while queue:
            node, route, edge_ids = queue.popleft()
            if node == end and edge_ids:
                return route, edge_ids
            if len(edge_ids) >= min(max_hops, 4):
                continue
            for edge in self.neighbors(node, relations, limit=250):
                other = self.opposite(edge, node)
                if other not in seen and len(seen) < max_states:
                    seen.add(other)
                    queue.append((other, (*route, other), (*edge_ids, edge["id"])))
        return None

    def fact(self, identifier: str) -> dict:
        edge = self.edges[identifier]
        evidence = edge_evidence(edge)
        return {
            "id": identifier,
            "relationship_id": identifier,
            "source": edge["source"],
            "target": edge["target"],
            "source_id": edge["source"],
            "target_id": edge["target"],
            "relation": edge["relation"],
            "source_name": self.nodes[edge["source"]]["name"],
            "target_name": self.nodes[edge["target"]]["name"],
            "validation_status": edge["validation_status"],
            "eligibility": edge["eligibility"],
            "evidence": evidence,
            "evidence_refs": [row["id"] for row in evidence],
            **{
                field: edge[field]
                for field in (
                    "event_type",
                    "event_year",
                    "contract_status",
                    "start_date",
                    "end_date",
                    "competition_id",
                    "stage_scope",
                    "supporting_edge_ids",
                )
                if field in edge
            },
        }

    def path_record(self, route: tuple[str, ...], edge_ids: tuple[str, ...]) -> dict:
        if len(route) != len(edge_ids) + 1 or len(edge_ids) > 4:
            raise ValueError("Invalid reasoning path dimensions")
        if any(
            {self.edges[edge_id]["source"], self.edges[edge_id]["target"]} != {start, end}
            for edge_id, start, end in zip(edge_ids, route, route[1:], strict=False)
        ):
            raise ValueError("Reasoning path does not match snapshot endpoints")
        return {
            "entity_ids": list(route),
            "node_ids": list(route),
            "relationship_ids": list(edge_ids),
            "relations": [self.edges[edge_id]["relation"] for edge_id in edge_ids],
            "evidence_refs": sorted(
                {record["id"] for edge_id in edge_ids for record in edge_evidence(self.edges[edge_id])}
            ),
        }


class Neo4jGraphRepository(LocalGraphRepository):
    """Materialize one approved Neo4j namespace through fixed read-only queries."""

    NODE_QUERY = (
        "MATCH (n:VMGRebuildV1 {run_id:$run_id}) RETURN properties(n) AS row ORDER BY n.id LIMIT $cap"
    )
    EDGE_QUERY = (
        "MATCH (a:VMGRebuildV1 {run_id:$run_id})-[r]->(b:VMGRebuildV1 {run_id:$run_id}) "
        "WHERE r.run_id = $run_id "
        "RETURN properties(r) AS row, a.id AS source, b.id AS target, type(r) AS relation "
        "ORDER BY r.edge_id LIMIT $cap"
    )

    @classmethod
    def from_driver(
        cls,
        driver,
        run_id: str,
        *,
        database: str = "neo4j",
        eligibility: str = "working",
        max_records: int = 30_000,
    ):
        cap = min(max(int(max_records), 1), 100_000)
        with driver.session(database=database, default_access_mode="READ") as session:

            def fetch(transaction):
                nodes = [
                    dict(record["row"])
                    for record in transaction.run(cls.NODE_QUERY, run_id=run_id, cap=cap + 1)
                ]
                edges = [
                    {
                        **record["row"],
                        "source": record["source"],
                        "target": record["target"],
                        "relation": record["relation"],
                    }
                    for record in transaction.run(cls.EDGE_QUERY, run_id=run_id, cap=cap + 1)
                ]
                return nodes, edges

            nodes, edges = session.execute_read(fetch)
        if not nodes:
            raise ValueError("Requested Neo4j snapshot is empty")
        if len(nodes) > cap or len(edges) > cap:
            raise ValueError("Requested Neo4j snapshot exceeds the configured read budget")
        for edge in edges:
            if isinstance(edge.get("evidence_records"), str):
                edge["evidence_records"] = json.loads(edge["evidence_records"])
        return cls({"run_id": run_id, "nodes": nodes, "edges": edges}, eligibility=eligibility)
