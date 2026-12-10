import unittest

from vietmusicgraph.enrichment.music_extraction import Dictionary
from vietmusicgraph.graphrag.career_reasoning import topic_intent
from vietmusicgraph.ingestion.adapters.career_citations import canonical_url, related_citations
from vietmusicgraph.ingestion.adapters.wikipedia_infobox import artist_infobox
from vietmusicgraph.knowledge_graph.career_evidence import (
    artist_relations,
    management_mentions,
    performance_credits,
)
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.preprocessing.career_sections import career_sections
from vietmusicgraph.preprocessing.text import article_text
from vietmusicgraph.workflows.career_inference import prioritized_rows, validate_proposal


class CareerRelationsTests(unittest.TestCase):
    def test_priority_interleaves_rare_categories_and_preserves_other_windows(self):
        windows = [
            {"chunk_id": key, "text": text}
            for key, text in (
                ("general", "Một đoạn tiểu sử"),
                ("duet", "Ca sĩ song ca"),
                ("writing", "Nhạc sĩ viết riêng"),
                ("contract", "Ca sĩ ký hợp đồng"),
            )
        ]
        self.assertEqual(
            [row["chunk_id"] for row in prioritized_rows(windows)], ["writing", "contract", "duet", "general"]
        )

    def test_slm_proposal_requires_linked_endpoints_and_verified_event(self):
        dictionary = Dictionary(
            {
                "nodes": [
                    {"id": "artist", "type": "Artist", "name": "Nghệ sĩ A"},
                    {"id": "agency", "type": "Organization", "name": "Sao Mai"},
                ],
                "edges": [],
            }
        )
        document = "Nghệ sĩ A ký hợp đồng quản lý với Sao Mai."
        proposal = {
            "subject": "Nghệ sĩ A",
            "object": "Sao Mai",
            "predicate": "MANAGED_BY",
            "document_start": 0,
            "evidence": document,
            "event": "termination",
        }
        window = {"start": 0, "text": document}
        result, reason = validate_proposal(proposal, window, dictionary, document)
        self.assertIsNone(reason)
        self.assertEqual(result[0][:3], ("artist", "MANAGED_BY", "agency"))
        self.assertEqual(result[1]["event_type"], "signing")
        self.assertEqual(
            validate_proposal({**proposal, "document_start": 1}, window, dictionary, document)[1],
            "source_span",
        )
        ambiguous = {"id": "another", "type": "Organization", "name": "Sao Mai"}
        dictionary = Dictionary({"nodes": [*dictionary.nodes.values(), ambiguous], "edges": []})
        self.assertEqual(
            validate_proposal(proposal, window, dictionary, document)[1],
            "identity:canonical_name:ambiguous",
        )

    def test_new_management_organization_is_source_scoped(self):
        document = "Nghệ sĩ A được quản lý bởi Ánh Sao."
        dictionary = Dictionary({"nodes": [{"id": "a", "type": "Artist", "name": "Nghệ sĩ A"}], "edges": []})
        proposal = {
            "subject": "Nghệ sĩ A",
            "object": "Ánh Sao",
            "predicate": "MANAGED_BY",
            "document_start": 0,
            "evidence": document,
        }
        window = {"document_id": "page:1:2", "start": 0, "text": document}
        result, reason = validate_proposal(proposal, window, dictionary, document)
        self.assertIsNone(reason)
        self.assertEqual(result[1]["new_organization"], "Ánh Sao")
        different_source, _ = validate_proposal(
            proposal,
            {**window, "document_id": "page:3:4"},
            dictionary,
            document,
        )
        self.assertNotEqual(result[0][2], different_source[0][2])
        changed = "Nghệ sĩ A phát hành ca khúc qua Ánh Sao."
        self.assertIsNone(
            validate_proposal(
                {**proposal, "evidence": changed}, {**window, "text": changed}, dictionary, changed
            )[0]
        )

    def test_new_named_artist_requires_a_role_and_an_explicit_relation(self):
        dictionary = Dictionary({"nodes": [{"id": "a", "type": "Artist", "name": "Hải Nam"}], "edges": []})
        document = "Hải Nam viết riêng cho ca sĩ Hồng Vân."
        proposal = {
            "subject": "Hải Nam",
            "object": "Hồng Vân",
            "predicate": "WROTE_EXCLUSIVELY_FOR",
            "document_start": 0,
            "evidence": document,
        }
        window = {"document_id": "page:1:2", "start": 0, "text": document}
        result, reason = validate_proposal(proposal, window, dictionary, document)
        self.assertIsNone(reason)
        self.assertEqual(result[1]["new_artists"], {result[0][2]: "Hồng Vân"})
        different = "Hải Nam viết riêng cho Hồng Vân."
        self.assertIsNone(
            validate_proposal(
                {**proposal, "evidence": different}, {**window, "text": different}, dictionary, different
            )[0]
        )

    def test_named_rendition_excludes_producers_and_unrelated_commentators(self):
        names = ("An Bình", "Lan Anh", "Hoàng Vũ")

        def lineups(sentence):
            spans = [
                {"start": sentence.index(name), "end": sentence.index(name) + len(name), "entity_id": name}
                for name in names
            ]
            return list(performance_credits(sentence, sorted(spans, key=lambda r: r["start"])))

        self.assertEqual(
            lineups(
                'Hoàng Vũ nhận xét màn trình diễn "Bài ca" của An Bình cùng Lan Anh, còn khán giả vỗ tay'
            ),
            [("Bài ca", ("An Bình", "Lan Anh"))],
        )
        self.assertFalse(lineups('An Bình viết bài hát "Bài ca" cho Lan Anh, do Hoàng Vũ sản xuất'))
        self.assertFalse(lineups('An Bình và Lan Anh chưa trình diễn ca khúc "Bài ca" với Hoàng Vũ'))

    def test_leaving_an_organization_is_not_a_contract_termination(self):
        actor = {"start": 0, "end": len("Nghệ sĩ A"), "entity_id": "a"}
        _, name, event = next(
            management_mentions("Nghệ sĩ A xác nhận rời công ty M-TP Entertainment năm 2022", [actor])
        )
        self.assertEqual(name, "M-TP Entertainment")
        self.assertEqual((event["event_type"], event["contract_status"]), ("departure", "historical"))

    def test_contract_queries_preserve_event_type(self):
        self.assertEqual(topic_intent('"Nghệ sĩ A" có hợp đồng hết hạn ở đâu?'), "expired_management")
        self.assertEqual(topic_intent('"Nghệ sĩ A" đã chấm dứt hợp đồng với ai?'), "terminated_management")

    def test_citation_urls_deduplicate_tracking_without_fetching_content(self):
        html = (
            "<h2>Sự nghiệp âm nhạc</h2><p>Ca sĩ song ca cùng bạn "
            '<sup class="reference"><a href="#cite_note-1">1</a></sup></p>'
            '<ol><li id="cite_note-1"><a href="https://www.vtv.vn/a?utm_source=test#x">Nguồn</a></li></ol>'
        )
        records = list(related_citations(html))
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["url"], canonical_url("https://vtv.vn/a"))
        self.assertEqual(records[0]["section_kind"], "career")

    def test_infobox_labels_do_not_imply_management(self):
        html = '<table class="infobox"><tr><th>Dòng nhạc</th><td>Pop<br>Rock</td></tr><tr><th>Hãng đĩa</th><td><a href="/wiki/Nhãn_A">Nhãn A</a><sup>[1]</sup></td></tr></table><p>Tiểu sử.</p><h2>Sự nghiệp âm nhạc</h2><p>Đoạn đầu.</p><h3>Sáng tác</h3><p>Đoạn sau.</p>'
        fields = list(artist_infobox(html))
        self.assertEqual([f["field"] for f in fields], ["genre", "genre", "label"])
        self.assertEqual(fields[-1]["wiki_title"], "Nhãn A")
        text = article_text(html)
        self.assertNotIn("Nhãn A", text)
        spans = career_sections(html, text)
        self.assertEqual(spans[-1]["hierarchy"], ["Sự nghiệp âm nhạc", "Sáng tác"])
        self.assertIn("Đoạn sau.", text[spans[-1]["start"] : spans[-1]["end"]])

    def test_exclusive_and_performance_require_their_own_predicates(self):
        def edges(text):
            spans = [
                {"start": text.index(n), "end": text.index(n) + len(n), "entity_id": n}
                for n in ("Nghệ sĩ A", "Nghệ sĩ B")
            ]
            return [p for _, p, _, _ in artist_relations(text, spans)]

        self.assertEqual(edges("Nghệ sĩ A viết riêng ca khúc X cho Nghệ sĩ B"), ["WROTE_EXCLUSIVELY_FOR"])
        self.assertFalse(edges("Nghệ sĩ A sản xuất album cho Nghệ sĩ B"))
        self.assertFalse(edges("Nghệ sĩ A không song ca với Nghệ sĩ B"))
        self.assertEqual(edges("Nghệ sĩ A song ca cùng Nghệ sĩ B"), ["PERFORMED_WITH"])

    def test_contract_signing_and_termination_are_distinct(self):
        artist = {"start": 0, "end": len("Nghệ sĩ A"), "entity_id": "a"}
        signed = list(
            management_mentions("Nghệ sĩ A ký hợp đồng quản lý với Công ty Sao Mai năm 2018", [artist])
        )[0][2]
        ended = list(
            management_mentions("Nghệ sĩ A chấm dứt hợp đồng quản lý với Công ty Sao Mai năm 2021", [artist])
        )[0][2]
        self.assertEqual((signed["event_type"], signed["start_date"]), ("signing", "2018"))
        self.assertEqual(
            (ended["event_type"], ended["end_date"], ended["contract_status"]),
            ("termination", "2021", "terminated"),
        )
        self.assertFalse(
            list(management_mentions("Nghệ sĩ A ký hợp đồng quảng cáo với Công ty Sao Mai", [artist]))
        )

    def test_symmetric_edge_and_temporal_scope(self):
        def edge(a, b, relation, scope):
            return relationship_id(
                {"source": a, "target": b, "relation": relation, "relationship_scope": scope}
            )

        self.assertEqual(edge("a", "b", "PERFORMED_WITH", "s"), edge("b", "a", "PERFORMED_WITH", "s"))
        self.assertNotEqual(edge("a", "b", "MANAGED_BY", "2018"), edge("a", "b", "MANAGED_BY", "2021"))
        self.assertNotEqual(
            edge("a", "b", "COACHED_BY", "season-1"), edge("b", "a", "COACHED_BY", "season-1")
        )
        self.assertEqual(topic_intent('Ai là học trò của "A"?'), "students")
