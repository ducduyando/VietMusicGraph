import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from tests.unit.test_graph_schema import sample_preview
from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.evaluation.review import create_review, evaluate_review
from vietmusicgraph.ingestion.adapters.wikidata import WikipediaWikidataAdapter
from vietmusicgraph.knowledge_graph.identity_resolution import CandidateRegistry
from vietmusicgraph.models import MAX_PARAMETERS, ModelConfig, ModelRegistry, StructuredOutputParser
from vietmusicgraph.preprocessing.normalize import match_key


class ResearchContractsTests(unittest.TestCase):
    def test_repeated_span_needs_one_exact_source_quote(self):
        dictionary = Dictionary(sample_preview())
        text = "Nghệ sĩ A sinh năm 1990. Nghệ sĩ A trình bày Bài thử."
        mentions = [{"surface": "Nghệ sĩ A", "type": "Artist"}]
        quote = {"subject": "Nghệ sĩ A", "object": "Bài thử", "evidence": "Nghệ sĩ A trình bày Bài thử."}
        self.assertEqual(dictionary.model_spans(text, mentions)[0], [])
        single, _ = dictionary.model_spans(text, mentions, source_quotes=[quote])
        self.assertEqual([row["start"] for row in single], [text.rindex("Nghệ sĩ A")])
        self.assertEqual(dictionary.model_spans(text + " " + text, mentions, source_quotes=[quote])[0], [])

    def test_model_cap_and_structured_output(self):
        registry = ModelRegistry()
        model = ModelConfig("fixture", "rev", MAX_PARAMETERS, ("vi",))
        registry.register(model)
        self.assertEqual(registry.get("fixture"), model)
        with self.assertRaises(ValueError):
            replace(model, parameter_count=MAX_PARAMETERS + 1)
        parser = StructuredOutputParser()
        self.assertEqual(parser.parse('{"name":"Ca sĩ"}', lambda obj: obj["name"]), "Ca sĩ")
        with self.assertRaises(ValueError):
            parser.parse('{"name":"A","name":"B"}', lambda obj: obj)

    def test_diacritics_and_ambiguous_identity(self):
        self.assertEqual(match_key("  NGHỆ SĨ  "), "nghệ sĩ")
        self.assertNotEqual(match_key("Sỹ"), match_key("Sy"))
        registry = CandidateRegistry(
            [{"name": "A", "itunes_artist_id": "1"}, {"name": "A", "itunes_artist_id": "2"}]
        )
        self.assertIsNone(registry.resolve_name("A"))
        self.assertEqual(registry.resolve_name("A", track_artist_id=2)["itunes_artist_id"], "2")

    def test_wikidata_search_is_a_candidate_and_enforces_qid(self):
        http = Mock()
        http.retries = 0
        http.json.return_value = {"search": [{"id": "Q123", "label": "Nghệ sĩ A"}]}
        adapter = WikipediaWikidataAdapter(http=http)
        self.assertEqual(adapter.search_identities("Nghệ sĩ A")[0]["id"], "Q123")
        with self.assertRaises(ValueError):
            adapter.entity("not-a-qid")

    def test_manual_review_has_no_precision_without_labels(self):
        preview = sample_preview()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            create_review(preview, path, seed=11)
            outcome = evaluate_review(preview, path)
            self.assertEqual(outcome["unreviewed"], 1)
            self.assertIsNone(outcome["precision"])
            preview["edges"][0]["evidence"] = "Changed afterward"
            with self.assertRaisesRegex(ValueError, "evidence changed"):
                evaluate_review(preview, path)
