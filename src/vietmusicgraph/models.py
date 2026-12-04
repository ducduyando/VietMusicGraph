from dataclasses import asdict, dataclass, field
import hashlib
import json

NODE_TYPES = ("Artist", "Song", "Album", "Collective", "Competition", "Event")
SCHEMA = {
    "PERFORMED": ("Artist", "Song"),
    "FEATURED_ON": ("Artist", "Song"),
    "PRODUCED": ("Artist", "Song"),
    "SONGWRITER_OF": ("Artist", "Song"),
    "CONTAINS": ("Album", "Song"),
    "RELEASED": ("Artist", "Album"),
    "AFFILIATED_WITH": ("Artist", "Collective"),
    "CONTESTANT_IN": ("Artist", "Competition"),
    "COACH_IN": ("Artist", "Competition"),
    "JUDGE_IN": ("Artist", "Competition"),
    "COACHED_BY": ("Artist", "Artist"),
    "PERFORMED_AT": ("Artist", "Event"),
}


@dataclass
class Node:
    id: str
    node_type: str
    name: str
    source_system: str
    source_url: str
    source_id: str
    is_fixture: bool = False
    properties: dict = field(default_factory=dict)


@dataclass
class Edge:
    source: str
    target: str
    relation: str
    source_url: str
    source_system: str
    evidence: str
    source_record: str
    context: str = ""
    is_fixture: bool = False
    id: str = ""
    confidence: float = 0.0
    validation_status: str = "unassessed"
    storage_rights: str = "unassessed"
    provenance: list = field(default_factory=list)

    def __post_init__(self):
        if not self.id:
            # A second citation must not create another edge for the same fact.
            key = json.dumps([self.source, self.relation, self.target, self.context], ensure_ascii=False)
            self.id = hashlib.sha256(key.encode()).hexdigest()[:32]


class Graph:
    def __init__(self):
        self.nodes: dict[str, Node] = {}
        self.edges: dict[str, Edge] = {}
        self.node_attempts = 0
        self.edge_attempts = 0
        self.duplicate_nodes = 0
        self.duplicate_edges = 0

    def add_node(self, node: Node):
        self.node_attempts += 1
        if node.id in self.nodes:
            old = self.nodes[node.id]
            if old.node_type != node.node_type or old.is_fixture != node.is_fixture:
                raise ValueError(f"Conflicting node identity: {node.id}")
            self.duplicate_nodes += 1
            return old
        self.nodes[node.id] = node
        return node

    def add_edge(self, edge: Edge):
        self.edge_attempts += 1
        if edge.id in self.edges:
            if asdict(self.edges[edge.id]) != asdict(edge):
                old = self.edges[edge.id]
                if (old.source, old.target, old.relation, old.context) != (edge.source, edge.target, edge.relation, edge.context):
                    raise ValueError("Edge ID collision")
            self.duplicate_edges += 1
            old = self.edges[edge.id]
            for citation in edge.provenance:
                if citation not in old.provenance:
                    old.provenance.append(citation)
            return
        self.edges[edge.id] = edge
