from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vietmusicgraph.core.io import atomic_json, sha256
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.enrichment.graph_integration import run_enrichment
from vietmusicgraph.enrichment.music_extraction import assess_model_relations, candidate_entity_id
from vietmusicgraph.ingestion.adapters.music_text import SOURCE_RIGHTS
from vietmusicgraph.knowledge_graph.semantic_evidence import semantic_issue
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run
from vietmusicgraph.preprocessing.extraction_windows import covered_characters, extraction_windows


class GroundedEnrichmentTests(unittest.TestCase):
    def test_slm_only_directional_proposal_and_negation(self):
        mentions = [
            {"surface": "Mai Lan", "type": "Artist", "entity_id": "artist:1"},
            {"surface": "Trời Lam", "type": "Song", "entity_id": None, "candidate_entity_id": "text:song:2"},
        ]
        quote = "Trời Lam do Mai Lan sản xuất"
        row = {"subject": "Mai Lan", "object": "Trời Lam", "predicate": "PRODUCED", "evidence": quote}
        accepted, rejected = assess_model_relations(quote, [row], mentions, [])
        self.assertEqual(rejected, [])
        self.assertEqual(accepted[0]["candidate_origin"], "slm_discovered")
        self.assertEqual(accepted[0]["object_id"], "text:song:2")
        accepted, rejected = assess_model_relations(f"Không phải {quote}.", [row], mentions, [])
        self.assertFalse(accepted)
        self.assertEqual(rejected[0]["reason"], "negated_or_uncertain_evidence")
        self.assertIsNotNone(semantic_issue("Mai Lan nhắc tới Trời Lam", "Mai Lan", "PRODUCED", "Trời Lam"))

    def test_snapshot_stages_audit_new_entities_and_validation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = root / "data/snapshots/G0/preview.json"
            atomic_json(
                snapshot,
                {
                    "run_id": "base",
                    "scope": "test",
                    "nodes": [
                        {"id": "artist:1", "name": "Mai Lan", "type": "Artist", "run_id": "base"},
                        {"id": "song:old", "name": "Bến Khơi", "type": "Song", "run_id": "base"},
                    ],
                    "edges": [],
                },
            )
            before = sha256(snapshot)
            supported = "Trời Lam do Mai Lan sản xuất"
            uncertain = "Mai Lan được nhắc tới cùng Bến Khơi"
            text = f"{supported}. {uncertain}."
            url = "https://vi.wikipedia.org/w/index.php?oldid=1"
            corpus = root / "data/canonical/corpus"
            atomic_json(corpus / "manifest.json", {"fixture": True})
            jsonl(
                corpus / "documents.jsonl",
                [
                    {
                        "document_id": "doc",
                        "revision_url": url,
                        "text": text,
                        "source_revision": "1",
                        "source_rights": SOURCE_RIGHTS,
                    }
                ],
            )
            mentions_path = root / "mentions.jsonl"
            mentions = []
            for title in ("Trời Lam", "Bến Khơi"):
                start = text.index(title)
                mentions.append(
                    {
                        "candidate_entity_id": candidate_entity_id("doc", "Song", title),
                        "document_id": "doc",
                        "source_url": url,
                        "type": "Song",
                        "surface": title,
                        "start": start,
                        "end": start + len(title),
                    }
                )
            jsonl(mentions_path, mentions)
            relations = root / "relations.jsonl"
            rows = []
            for quote, mention in zip((supported, uncertain), mentions, strict=True):
                start = text.index(quote)
                rows.append(
                    {
                        "candidate_id": mention["candidate_entity_id"],
                        "document_id": "doc",
                        "source_url": url,
                        "source_rights": SOURCE_RIGHTS,
                        "subject": "Mai Lan",
                        "subject_id": "artist:1",
                        "predicate": "PRODUCED",
                        "object": mention["surface"],
                        "object_id": mention["candidate_entity_id"],
                        "start": start,
                        "end": start + len(quote),
                        "evidence": quote,
                        "method": "test_model",
                    }
                )
            rows[1]["semantic_reason"] = "unsupported_relation_semantics"
            rows[1]["object_id"] = "song:old"
            # A duplicate proposal provides the same evidence and cannot create a duplicate node or edge.
            jsonl(relations, [*rows, rows[0]])
            config = root / "graph.yaml"
            config.write_text(
                "source_snapshot: data/snapshots/G0\ncandidate_snapshot: unused/g1\nvalidated_snapshot: unused/g2\nseed: 42\n",
                encoding="utf-8",
            )
            snapshots = root / "snapshots"
            args = (root, root / "results", config, relations, "test-grounding")
            result = run_enrichment(*args, snapshot_dir=snapshots, entities_path=mentions_path)
            self.assertEqual(result["new_entities"], 1)
            g1 = read_preview(snapshots / "G1/preview.json")
            g2 = read_preview(snapshots / "G2/preview.json")
            self.assertEqual(len(g1["edges"]), 2)
            self.assertEqual(len(g2["edges"]), 1)
            self.assertEqual(g2["edges"][0]["target"], mentions[0]["candidate_entity_id"])
            self.assertEqual(g2["edges"][0]["validation_status"], "source_supported_candidate")
            self.assertEqual(sha256(snapshot), before)
            self.assertEqual(verify_run(snapshots / "G2")["parent_snapshot"], "test-grounding-g1")
            jsonl(relations, [rows[0]])
            with self.assertRaises(FileExistsError):
                run_enrichment(*args, snapshot_dir=snapshots, entities_path=mentions_path)

    def test_sentence_windows_cover_each_document_character_with_overlap(self):
        text = "Đoạn một có tên Mai Lan. Đoạn hai dùng dấu tiếng Việt. Đoạn cuối kết thúc. " * 5
        original = {"document_id": "x", "chunk_id": "x:c", "text": text, "start": 17}
        windows = list(extraction_windows(original, max_chars=86, overlap=17))
        self.assertGreater(len(windows), 1)
        self.assertEqual(covered_characters(windows), len(text))
        for item in windows:
            start = item["start"] - 17
            self.assertEqual(item["text"], text[start : start + len(item["text"])])

    def test_guest_credit_list_binds_exact_names_to_the_song(self):
        quote = "Trời Lam (ft. Mai Lan, Hà Thư)"
        self.assertIsNone(semantic_issue(quote, "Mai Lan", "FEATURED_ON", "Trời Lam"))
        self.assertIsNone(semantic_issue(quote, "Hà Thư", "FEATURED_ON", "Trời Lam"))
        self.assertIsNotNone(semantic_issue(quote, "Mai", "FEATURED_ON", "Trời Lam"))
        self.assertIsNotNone(semantic_issue(quote, "Mai Lan", "PRODUCED", "Trời Lam"))
        self.assertIsNotNone(
            semantic_issue("Trời Lam (gặp Mai Lan, Hà Thư)", "Mai Lan", "FEATURED_ON", "Trời Lam")
        )
