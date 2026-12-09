from collections import Counter

from .evidence import add_evidence
from .schema import NODE_TYPES, SCHEMA, SYMMETRIC_RELATIONS, relationship_key, validate_preview


class RebuildGraph:
    def __init__(self, run_id):
        self.run_id = run_id
        self.nodes = {}
        self.edges = {}
        self.duplicate_nodes = 0
        self.duplicate_edges = 0

    def node(self, kind, node_id, name, **properties):
        if kind not in NODE_TYPES:
            raise ValueError("Invalid node type")
        if node_id in self.nodes:
            if self.nodes[node_id]["type"] != kind:
                raise ValueError("Conflicting node ID")
            self.duplicate_nodes += 1
            return self.nodes[node_id]
        node = {"id": node_id, "type": kind, "name": name, "run_id": self.run_id, **properties}
        self.nodes[node_id] = node
        return node

    def edge(
        self,
        source,
        relation,
        target,
        *,
        source_url,
        source_record,
        evidence,
        attribution_method,
        validation_status,
        storage_rights,
        **properties,
    ):
        if relation in SYMMETRIC_RELATIONS:
            source, target = sorted((source, target))
        if relation not in SCHEMA or source not in self.nodes or target not in self.nodes:
            raise ValueError("Invalid or dangling relationship")
        source_kinds, target_kind = SCHEMA[relation]
        if self.nodes[source]["type"] not in source_kinds or self.nodes[target]["type"] != target_kind:
            raise ValueError("Invalid relationship direction")
        if not all(
            (source_url, source_record, evidence, attribution_method, validation_status, storage_rights)
        ):
            raise ValueError("Relationship provenance missing")
        key = relationship_key({**properties, "source": source, "relation": relation, "target": target})
        row = {
            "source": source,
            "target": target,
            "relation": relation,
            "source_url": source_url,
            "source_record": source_record,
            "evidence": evidence,
            "attribution_method": attribution_method,
            "validation_status": validation_status,
            "storage_rights": storage_rights,
            "run_id": self.run_id,
            **properties,
        }
        if key in self.edges:
            self.duplicate_edges += 1
            original = self.edges[key]
            add_evidence(original, row)
            return original
        self.edges[key] = row
        return row

    def validate(self):
        validate_preview(
            {"run_id": self.run_id, "nodes": list(self.nodes.values()), "edges": list(self.edges.values())}
        )
        return True

    def metrics(self):
        linked = {e[x] for e in self.edges.values() for x in ("source", "target")}
        statuses = Counter(e["validation_status"] for e in self.edges.values())
        return {
            "nodes": len(self.nodes),
            "edges": len(self.edges),
            "nodes_by_type": dict(Counter(n["type"] for n in self.nodes.values())),
            "edges_by_relation": dict(Counter(e["relation"] for e in self.edges.values())),
            "edges_by_status": dict(statuses),
            "orphan_nodes": len(self.nodes.keys() - linked),
            "duplicate_node_attempts": self.duplicate_nodes,
            "duplicate_edge_attempts": self.duplicate_edges,
        }
