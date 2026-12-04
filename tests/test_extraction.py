import copy
import json
from pathlib import Path
import tempfile
import unittest
from vietmusicgraph.extraction import extract_spotify_fixture, extract_wikipedia
from vietmusicgraph.fixtures import load_fixture_graph
from vietmusicgraph.graph import export_graph, load_graph
from vietmusicgraph.identity import IdentityRegistry
from vietmusicgraph.metrics import calculate_metrics
from vietmusicgraph.models import Edge, Graph, Node, NODE_TYPES, SCHEMA
from vietmusicgraph.normalize import accentless_candidate_key, match_key
from vietmusicgraph.policy import PolicyBlocked
from vietmusicgraph.validation import validate_graph
from vietmusicgraph.wikipedia import WikiPage

FIXTURES = Path(__file__).parent / "fixtures"


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.graph, self.registry = load_fixture_graph(FIXTURES)

    def test_all_six_types_and_twelve_relations_from_fixtures(self):
        validate_graph(self.graph)
        self.assertEqual({n.node_type for n in self.graph.nodes.values()}, set(NODE_TYPES))
        self.assertEqual({e.relation for e in self.graph.edges.values()}, set(SCHEMA))
        self.assertTrue(all(e.is_fixture and e.source_record and e.evidence for e in self.graph.edges.values()))

    def test_no_roles_inferred_from_spotify_credit_list(self):
        graph = Graph()
        bundle = json.loads((FIXTURES / "spotify.json").read_text())
        extract_spotify_fixture(bundle, self.registry, graph)
        self.assertEqual({e.relation for e in graph.edges.values()}, {"RELEASED", "CONTAINS"})
        song = next(n for n in graph.nodes.values() if n.node_type == "Song")
        self.assertEqual(len(song.properties["artist_credit_ids"]), 3)

    def test_non_fixture_spotify_rejected(self):
        with self.assertRaises(PolicyBlocked):
            extract_spotify_fixture({"is_fixture": False}, self.registry, Graph())

    def test_composer_lyricist_deduplicate(self):
        rows = [e for e in self.graph.edges.values() if e.relation == "SONGWRITER_OF" and e.target.endswith("T" * 22)]
        self.assertEqual(len(rows), 1)
        self.assertGreater(self.graph.duplicate_edges, 0)

    def test_coaching_is_contextual(self):
        rows = [e for e in self.graph.edges.values() if e.relation == "COACHED_BY"]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(self.graph.nodes[e.context].node_type == "Competition" for e in rows))

    def test_unverified_page_cannot_assert_relationships(self):
        graph = Graph()
        result = extract_wikipedia(WikiPage(999, "Unknown", 1000, "<table></table>", "https://example.org"), self.registry, graph)
        self.assertEqual(result["status"], "unverified_page")
        self.assertFalse(graph.nodes)

    def test_ambiguous_coach_assignment_is_not_inferred(self):
        page = WikiPage(201, "Fixture Competition Season One", 1201,
                        '<table><tr><th>Thí sinh</th><th>Huấn luyện viên</th></tr><tr><td><a href="/wiki/Fixture_Artist_A">A</a></td>'
                        '<td><a href="/wiki/Fixture_Artist_B">B</a><a href="/wiki/Fixture_Producer_C">C</a></td></tr></table>',
                        'https://vi.wikipedia.org/w/index.php?oldid=1201', True)
        graph = Graph()
        extract_wikipedia(page, self.registry, graph)
        self.assertEqual(sum(e.relation == "COACHED_BY" for e in graph.edges.values()), 0)

    def test_rowspan_team_assignment(self):
        html = '<table><tr><th>Thí sinh</th><th>Huấn luyện viên</th></tr><tr><td><a href="/wiki/Fixture_Artist_A">A</a></td><td rowspan="2"><a href="/wiki/Fixture_Artist_B">B</a></td></tr><tr><td><a href="/wiki/Fixture_Writer_D">D</a></td></tr></table>'
        graph = Graph()
        extract_wikipedia(WikiPage(201, "Fixture Competition Season One", 1201, html, 'https://vi.wikipedia.org/w/index.php?oldid=1201', True), self.registry, graph)
        self.assertEqual(sum(e.relation == "COACHED_BY" for e in graph.edges.values()), 2)

    def test_associated_acts_not_formal_affiliation(self):
        graph = Graph()
        html = '<table class="infobox"><tr><th>Associated acts</th><td><a href="/wiki/Fixture_Collective">Crew</a></td></tr></table>'
        extract_wikipedia(WikiPage(11, "Fixture Artist A", 1011, html, 'https://vi.wikipedia.org/w/index.php?oldid=1011', True), self.registry, graph)
        self.assertFalse(graph.edges)

    def test_identity_conflicts_and_diacritics(self):
        self.assertEqual(match_key("My\u0303 Ta\u0302m"), match_key("Mỹ Tâm"))
        self.assertNotEqual(match_key("My Tam"), match_key("Mỹ Tâm"))
        self.assertEqual(accentless_candidate_key("Mỹ Tâm"), "my tam")
        node = Node("fixture:other", "Artist", "Different", "wikipedia", "https://example.org", "999", True)
        with self.assertRaises(ValueError):
            self.registry.register(node, wiki_titles=["Fixture Artist A"])
        self.assertNotIn(node.id, self.registry.nodes)

    def test_csv_round_trip_preserves_unicode_and_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            export_graph(self.graph, d)
            restored = load_graph(d)
            self.assertEqual(self.graph.nodes, restored.nodes)
            self.assertEqual(self.graph.edges, restored.edges)

    def test_metrics_projection_separate_and_missing_roles(self):
        m = calculate_metrics(self.graph)
        self.assertEqual(m["total_edges"], len(self.graph.edges))
        self.assertEqual(m["unique_artist_artist_collaboration_pairs"], 1)
        self.assertFalse(m["projection"]["included_in_original_edges"])
        self.assertEqual(m["missing_credit_statistics"]["songs_without_evidenced_role"]["PRODUCED"], 0)
        self.assertIsNone(calculate_metrics(Graph())["artist_connected_ratio"])

    def test_wrong_direction_and_missing_evidence_rejected(self):
        edge = next(iter(self.graph.edges.values()))
        broken = copy.deepcopy(self.graph)
        broken.edges[edge.id].evidence = ""
        with self.assertRaisesRegex(ValueError, "Missing edge evidence"):
            validate_graph(broken)
        broken = copy.deepcopy(self.graph)
        broken.add_edge(Edge(edge.target, edge.source, edge.relation, edge.source_url, edge.source_system,
                             edge.evidence, edge.source_record, is_fixture=True))
        with self.assertRaisesRegex(ValueError, "Invalid edge direction"):
            validate_graph(broken)

    def test_arbitrary_context_cannot_inflate_edges(self):
        edge = next(e for e in self.graph.edges.values() if e.relation == "CONTAINS")
        self.graph.add_edge(Edge(edge.source, edge.target, edge.relation, edge.source_url, edge.source_system,
                                 edge.evidence, edge.source_record, context="extra", is_fixture=True))
        with self.assertRaisesRegex(ValueError, "Extraneous context"):
            validate_graph(self.graph)
