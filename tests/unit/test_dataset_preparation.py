import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.unit.test_graph_schema import sample_preview
from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.core.recovery import _safe_name
from vietmusicgraph.enrichment.corpus_builder import collect
from vietmusicgraph.evaluation.corpus_quality import deduplicate, split_documents, verify_corpus
from vietmusicgraph.evaluation.graph_quality import audit_graph, eligibility, readiness, review_rows
from vietmusicgraph.ingestion.adapters.music_text import SOURCE_RIGHTS, article_url, page_title
from vietmusicgraph.ingestion.adapters.wikipedia import WikiPage
from vietmusicgraph.ingestion.http import APIError
from vietmusicgraph.knowledge_graph.baseline import read_historical
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import validate_preview
from vietmusicgraph.knowledge_graph.snapshot import to_snapshot
from vietmusicgraph.preprocessing.text import article_text, chunks, digest, is_vietnamese, normalize_text

ROOT = Path(__file__).resolve().parents[2]
VI = "Ca sĩ thử nghiệm là nghệ sĩ của Việt Nam và đã tham gia vào các chương trình âm nhạc trong năm 2020. "


class PhaseZeroTests(unittest.TestCase):
    def test_traversal_and_nonportable_archive_members(self):
        self.assertEqual(_safe_name("data/runs/run/preview.json").name, "preview.json")
        for name in ("../x", "/x", "x/../y", "C:/x", "x\\y", "x/NUL.json", "x/test."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                _safe_name(name)

    def test_legacy_evidence_round_trip_and_conflict(self):
        original = sample_preview()
        self.assertEqual(len(edge_evidence(original["edges"][0])), 1)
        graph = RebuildGraph(original["run_id"])
        for node in original["nodes"]:
            graph.node(node["type"], node["id"], node["name"], source_urls=node["source_urls"])
        row = original["edges"][0]
        data = {
            k: row[k]
            for k in (
                "source_url",
                "source_record",
                "evidence",
                "attribution_method",
                "validation_status",
                "storage_rights",
            )
        }
        graph.edge(row["source"], row["relation"], row["target"], **data)
        graph.edge(row["source"], row["relation"], row["target"], **data)
        self.assertEqual(len(edge_evidence(next(iter(graph.edges.values())))), 1)
        graph.edge(
            row["source"],
            row["relation"],
            row["target"],
            **{
                **data,
                "source_record": "other",
                "evidence": "Source disagrees",
                "validation_status": "rejected",
            },
        )
        result = {**original, "nodes": list(graph.nodes.values()), "edges": list(graph.edges.values())}
        self.assertEqual(result["edges"][0]["validation_status"], "source_supported_candidate")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "preview.json"
            atomic_json(path, result)
            loaded = read_historical(path)
            validate_preview(loaded)
            typed = to_snapshot(loaded)
            self.assertEqual(len(typed.relationships[0].evidence_refs), 2)

    def test_projection_and_graph_errors(self):
        graph = sample_preview()
        edge = graph["edges"][0]
        graph["nodes"].append({**graph["nodes"][0], "id": "artist:2"})
        graph["edges"].append({**edge, "source": "artist:2", "validation_status": "inferred_candidate"})
        self.assertEqual(eligibility(edge), "strict")
        self.assertEqual(eligibility(graph["edges"][1]), "working_only")
        result = readiness(graph["nodes"], graph["edges"])
        self.assertEqual(result["strict"]["connections"], 0)
        self.assertEqual(result["working"]["connections"], 1)
        self.assertEqual(result["working"]["inferred_only_connections"], 1)
        self.assertEqual(review_rows(graph, 17), review_rows(graph, 17))
        graph["edges"].append({**edge, "target": "missing"})
        self.assertEqual(audit_graph(graph)["integrity"]["dangling_relationships"], 1)
        graph["edges"].append(edge)
        self.assertEqual(audit_graph(graph)["integrity"]["duplicate_relationship_keys"], 1)


class CorpusPhaseTests(unittest.TestCase):
    def test_cleaning_language_url_and_chunk_offsets(self):
        text = article_text(f"<nav>Ignore</nav><p>{VI * 6}</p><h2>Tham khảo</h2><p>Not content</p>")
        self.assertTrue(is_vietnamese(text))
        self.assertFalse(is_vietnamese("A test document without Vietnamese signals " * 20))
        self.assertNotIn("Ignore", text)
        self.assertNotIn("Not content", text)
        self.assertEqual(normalize_text("a\u0302\u200b"), "â")
        self.assertEqual(page_title(article_url("Mỹ Tâm") + "#anchor"), "Mỹ Tâm")
        doc = {
            "text": text,
            "document_id": "example",
            "revision_url": "https://example.test",
            "related_entity_ids": [],
        }
        rows = list(chunks(doc, 200, 20))
        self.assertGreater(len(rows), 1)
        for row in rows:
            self.assertEqual(text[row["start"] : row["end"]], row["text"])

    def test_rights_deduplication_and_page_split(self):
        def make(number, text, rights=SOURCE_RIGHTS):
            return {
                "document_id": str(number),
                "source_page_id": number,
                "acquisition": "recovered",
                "text": text,
                "title": "Thử nghiệm",
                "content_sha256": digest(text),
                "source_rights": rights,
                "revision_url": f"https://example.test/{number}",
                "attribution_url": "https://example.test/history",
            }

        docs = [make(1, VI * 9), make(2, VI * 9), make(3, VI * 9 + "Thay đổi."), make(4, VI, "pending")]
        retained, excluded = deduplicate(docs, [])
        self.assertEqual(len(retained), 1)
        self.assertEqual(
            {x["reason"] for x in excluded}, {"exact_duplicate", "near_duplicate", "rights_restricted"}
        )
        self.assertEqual(len(retained[0]["duplicate_source_references"]), 2)
        samples = [docs[0], {**docs[1], "source_page_id": 1}, docs[2]]
        result = split_documents(samples, 12)
        self.assertEqual(result, split_documents(samples, 12))
        self.assertEqual(result["1"], result["2"])

    def test_resume_skips_completed_and_handles_request_error(self):
        mock = Mock()
        page = WikiPage(
            12, "Bài hát A", 25, f"<p>{VI * 9}</p>", "https://vi.wikipedia.org/w/index.php?oldid=25"
        )
        mock.fetch.side_effect = [APIError("wiki_missingtitle"), page]
        mock.links.return_value = []
        seeds = [
            {
                "titles": [title],
                "priority": 1,
                "entity_id": str(i),
                "canonical_name": title,
                "entity_type": "Artist",
                "aliases": [],
            }
            for i, title in enumerate(("Bài hát 0", "Bài hát A"))
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            shutil.copyfile(ROOT / "configs/source_rights.yaml", path / "rights.yaml")
            with patch("vietmusicgraph.enrichment.corpus_builder.WikimediaTextSource", return_value=mock):
                options = {"target": 1, "budget": 5, "pace": 0, "rights_path": path / "rights.yaml"}
                collect(path, path / "run", seeds, step_limit=1, **options)
                second = collect(path, path / "run", seeds, **options)
                third = collect(path, path / "run", seeds, **options)
            self.assertEqual(second["statuses"]["collected"], 1)
            self.assertEqual(second, third)
            self.assertEqual(mock.fetch.call_count, 2)

    def test_manifest_rejects_changed_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            atomic_json(path / "manifest.json", {"checksums": {"documents.jsonl": digest("original")}})
            (path / "documents.jsonl").write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                verify_corpus(path)
