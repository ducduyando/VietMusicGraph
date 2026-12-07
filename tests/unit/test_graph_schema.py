import unittest
from copy import deepcopy

from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.schema import relationship_id, validate_preview, validate_snapshot
from vietmusicgraph.knowledge_graph.snapshot import to_snapshot


def sample_preview():
    graph = RebuildGraph("example")
    graph.node("Artist", "artist:1", "Nghệ sĩ A", source_urls=["https://www.wikidata.org/wiki/Q1"])
    graph.node("Song", "song:1", "Bài thử", source_urls=["https://www.wikidata.org/wiki/Q2"])
    graph.edge(
        "artist:1",
        "PERFORMED",
        "song:1",
        source_url="https://www.wikidata.org/wiki/Q1",
        source_record="example-revision",
        evidence="synthetic assertion",
        attribution_method="fixture",
        validation_status="source_supported_candidate",
        storage_rights="permitted",
    )
    return {
        "run_id": graph.run_id,
        "scope": "fresh_rebuild_v1_private",
        "nodes": list(graph.nodes.values()),
        "edges": list(graph.edges.values()),
    }


class GraphSchemaTests(unittest.TestCase):
    def test_stable_id_and_evidence_references(self):
        preview = sample_preview()
        edge = preview["edges"][0]
        identifier = relationship_id(edge)
        self.assertEqual(identifier, relationship_id({**edge, "run_id": "other"}))
        self.assertNotEqual(identifier, relationship_id({**edge, "stage_scope": "round-1"}))
        snapshot = to_snapshot(preview)
        validate_snapshot(snapshot)
        self.assertEqual(snapshot.relationships[0].id, identifier)
        self.assertEqual(snapshot.relationships[0].evidence_refs, (snapshot.evidence[0].id,))
        self.assertEqual(snapshot.evidence[0].source_record_id, snapshot.source_records[0].id)

    def test_invalid_direction_duplicates_dangling_and_evidence(self):
        original = sample_preview()
        for updates in (
            {"source": "song:1", "target": "artist:1"},
            {"target": "song:missing"},
            {"evidence": ""},
            {"edge_id": "wrong"},
            {"relation": "CATALOG_ASSOCIATION"},
            {"validation_status": "human_verified"},
        ):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                preview = deepcopy(original)
                preview["edges"][0].update(updates)
                validate_preview(preview)
        for field in ("nodes", "edges"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                preview = deepcopy(original)
                preview[field].append(preview[field][0])
                validate_preview(preview)
