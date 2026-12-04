"""Synthetic inputs below test code behavior only; never establish live facts."""
import json
from pathlib import Path
import shutil
import socket
import tempfile
import unittest
from unittest.mock import Mock, patch
import requests
from vietmusicgraph.apple_music import AppleMusicAdapter
from vietmusicgraph.experimental_diagnostics import check_network
from vietmusicgraph.experimental_pipeline import run_pilot
from vietmusicgraph.graph import export_graph, load_graph
from vietmusicgraph.http import APIError, HTTPClient
from vietmusicgraph.models import Edge, Graph, Node, NODE_TYPES, SCHEMA
from vietmusicgraph.resolution import assess_match, load_pilot_identities
from vietmusicgraph.usage import UsageBlocked, UsagePolicy
from vietmusicgraph.validation import validate_experimental_evidence
from vietmusicgraph.wiki_adapter import WikipediaWikidataAdapter

ROOT = Path(__file__).resolve().parents[1]


def testing_policy():
    return UsagePolicy({"apple_music": {"catalog_memory": "permitted", "basis": "synthetic test only",
        "applicable_grant": {"reference": "test-only", "reviewed_by": "test-author", "scope": "unit test", "purposes": ["catalog_memory"]}}})


def response(status, data, headers=None):
    r = Mock()
    r.status_code, r.headers = status, headers or {}
    r.json.return_value = data
    return r


class AppleAdapterTests(unittest.TestCase):
    def test_catalog_blocked_before_http_without_rights(self):
        http = Mock()
        adapter = AppleMusicAdapter(token="test-only", http=http)
        with self.assertRaises(UsageBlocked):
            list(adapter.search_artists("Synthetic"))
        http.json.assert_not_called()

    def test_status_toggle_without_grant_does_not_open_catalog(self):
        policy = UsagePolicy({"apple_music": {"catalog_memory": "permitted", "basis": "test"}})
        self.assertFalse(policy.permitted("apple_music", "catalog_memory"))

    def test_missing_token_distinct_from_bad_credentials(self):
        adapter = AppleMusicAdapter(token="", http=Mock(), policy=testing_policy())
        with self.assertRaises(APIError) as ctx:
            list(adapter.search_artists("Synthetic"))
        self.assertEqual(ctx.exception.category, "missing_developer_token")
        adapter.http.json.assert_not_called()

    def test_search_pagination_and_relative_query(self):
        http = Mock()
        http.json.side_effect = [
            {"results": {"artists": {"data": [{"id": "101", "type": "artists"}], "next": "?offset=1"}}},
            {"results": {"artists": {"data": [{"id": "102", "type": "artists"}]}}},
        ]
        result = list(AppleMusicAdapter(token="test-only", http=http, policy=testing_policy()).search_artists("Synthetic", max_items=2))
        self.assertEqual([r["id"] for r in result], ["101", "102"])
        self.assertEqual(http.json.call_args_list[1].args[1], "https://api.music.apple.com/v1/catalog/vn/search?offset=1")

    def test_pagination_does_not_leak_token_to_other_host_or_storefront(self):
        for url in ["https://example.invalid/v1/catalog/vn/artists", "/v1/catalog/us/artists", "//attacker.invalid/a"]:
            http = Mock()
            http.json.return_value = {"data": [{"id": "1", "type": "albums"}], "next": url}
            adapter = AppleMusicAdapter(token="test-only", http=http, policy=testing_policy())
            with self.assertRaises(ValueError):
                list(adapter.artist_catalog("101", max_items=3))
            self.assertEqual(http.json.call_count, 1)

    def test_album_tracks_and_artist_catalog_use_documented_paths(self):
        http = Mock()
        http.json.side_effect = [{"data": [{"id": "202", "type": "albums"}]},
                                 {"data": [{"id": "303", "type": "songs"}, {"id": "304", "type": "music-videos"}]}]
        adapter = AppleMusicAdapter(token="test-only", http=http, policy=testing_policy())
        coverage = adapter.catalog_coverage("101")
        self.assertEqual(coverage["unique_sampled_songs"], 1)
        self.assertFalse(coverage["complete_catalog"])
        self.assertTrue(http.json.call_args_list[1].args[1].endswith("/albums/202/tracks"))

    def test_429_retry_and_401_403_categories(self):
        session, sleep = Mock(), Mock()
        session.request.side_effect = [response(429, {}, {"Retry-After": "2"}), response(200, {"data": [{"id": "202", "type": "albums"}]})]
        http = HTTPClient(session=session, sleep=sleep)
        list(AppleMusicAdapter(token="test-only", http=http, policy=testing_policy()).artist_catalog("101"))
        sleep.assert_called_once_with(2)
        for code, expected in [(401, "authentication_error"), (403, "permission_error")]:
            session.request.side_effect = [response(code, {})]
            with self.assertRaises(APIError) as ctx:
                list(AppleMusicAdapter(token="test-only", http=HTTPClient(session=session), policy=testing_policy()).artist_catalog("101"))
            self.assertEqual(ctx.exception.category, expected)

    def test_wire_request_budget_includes_retries(self):
        session = Mock()
        session.request.side_effect = [response(503, {})]
        http = HTTPClient(session=session, sleep=Mock(), request_budget=1)
        with self.assertRaises(APIError) as ctx:
            http.json("GET", "https://example.invalid")
        self.assertEqual(ctx.exception.category, "pilot_request_budget_exhausted")
        self.assertEqual(session.request.call_count, 1)


class ExperimentalDiagnosticTests(unittest.TestCase):
    def test_dns_tls_proxy_and_timeout_are_distinct(self):
        session = Mock()
        session.get.side_effect = [requests.exceptions.ProxyError(), requests.exceptions.SSLError(), requests.exceptions.Timeout(), requests.exceptions.ConnectionError()]
        with patch("socket.getaddrinfo", side_effect=socket.gaierror()):
            network = check_network(session=session)
        records = list(network["targets"].values())
        self.assertEqual([r["status"] for r in records], ["proxy_error", "tls_error", "timeout", "connection_error"])
        self.assertTrue(all(r["http_status"] is None and r["credentials_validity"] == "not_established" for r in records))

    def test_401_403_429_http_do_not_become_dns_or_token_verdicts(self):
        session = Mock()
        session.get.side_effect = [response(401, {}), response(403, {}), response(429, {}), response(200, {})]
        with patch("socket.getaddrinfo", return_value=[]):
            network = check_network(session=session)
        self.assertEqual([r["status"] for r in network["targets"].values()], ["http_401_auth_required", "http_403_access_denied", "http_429_rate_limited", "reachable"])
        self.assertTrue(all("Authorization" not in call.kwargs["headers"] for call in session.get.call_args_list))


class ExperimentalIdentityTests(unittest.TestCase):
    def test_wikidata_ignores_empty_aliases_before_sending_search(self):
        adapter = WikipediaWikidataAdapter(http=Mock())
        with patch.object(adapter, "search_identities", return_value=[]) as search:
            self.assertEqual(adapter.search_artist(" Wxrdie ", ["", "  ", "Wxrdie"]), [])
        search.assert_called_once_with("Wxrdie")

    def test_wikidata_empty_direct_search_rejected_without_http(self):
        http = Mock()
        with self.assertRaises(ValueError):
            WikipediaWikidataAdapter(http=http).search_identities(" ")
        http.json.assert_not_called()

    def test_missing_wikipedia_title_is_not_an_identity_candidate(self):
        adapter = WikipediaWikidataAdapter(http=Mock())
        with patch.object(adapter.wikipedia, "identity_candidate", return_value=[{"title":"Synthetic missing title","missing":True,"pageid":None}]):
            self.assertEqual(adapter.wikipedia_candidates("Synthetic missing title"), [])

    def test_custom_seeds_need_no_wikipedia_id_and_gio_stays_ambiguous(self):
        seeds, registry = load_pilot_identities(ROOT / "config/pilot_seeds.csv", ROOT / "config/identity_mappings.csv")
        self.assertEqual(len(seeds), 18)
        gio = next(s for s in seeds if s["name"] == "Gió")
        result = assess_match(gio, {"id": "Q123", "name": "Gió"}, registry.nodes[gio["entity_id"]])
        self.assertFalse(result["auto_merge"])
        self.assertEqual(result["status"], "manual_review_required")
        self.assertIsNone(registry.by_external("wikidata", "Q123"))

    def test_no_merge_for_same_name_or_official_url_alone(self):
        seed = {"name": "Synthetic", "aliases": "Test", "official_url": "https://example.invalid/artist"}
        result = assess_match(seed, {"id": "Q123", "name": "Synthetic", "official_url": "http://example.invalid/artist/"})
        self.assertTrue(result["official_url_match"])
        self.assertFalse(result["auto_merge"])

    def test_wikidata_relationship_requires_references_and_reviewed_targets(self):
        from vietmusicgraph.identity import IdentityRegistry
        registry = IdentityRegistry()
        for qid, kind in [("Q1", "Artist"), ("Q2", "Collective")]:
            node = Node("test:" + qid, kind, "Synthetic", "wikidata", f"https://www.wikidata.org/wiki/{qid}", qid,
                        properties={"storage_rights": "permitted", "verification_status": "human_verified"})
            registry.register(node, external_ids=[("wikidata", qid)])
        statement = {"id": "Q1$test", "rank": "normal", "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": "Q2"}}},
                     "references": [{"snaks": {"P854": [{"value": "https://example.invalid"}]}}]}
        entity = {"id": "Q1", "lastrevid": 10, "claims": {"P463": [statement], "P1344": [statement]}}
        graph = Graph()
        policy = UsagePolicy.load(ROOT / "config/source_rights.yaml")
        adapter = WikipediaWikidataAdapter(http=Mock())
        adapter.extract_statements(entity, registry, graph, policy)
        self.assertEqual([e.relation for e in graph.edges.values()], ["AFFILIATED_WITH"])
        validate_experimental_evidence(graph, policy)
        statement["references"] = []
        graph2 = Graph()
        adapter.extract_statements(entity, registry, graph2, policy)
        self.assertFalse(graph2.edges)


class ExperimentalPipelineTests(unittest.TestCase):
    def test_failed_live_preflight_never_injects_catalog_or_calls_legacy_sources(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shutil.copytree(ROOT / "config", root / "config")
            session = Mock()
            session.get.side_effect = requests.exceptions.ConnectionError()
            with patch("socket.getaddrinfo", side_effect=socket.gaierror()):
                net = check_network(session=session)
            with patch("vietmusicgraph.experimental_pipeline.check_network", return_value=net), patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected request")):
                output, metrics = run_pilot(root, do_import=False)
            self.assertEqual(metrics["decision"], "STOP")
            self.assertEqual(metrics["total_nodes"], 18)
            self.assertEqual(metrics["seed_only_nodes"], 18)
            self.assertEqual(metrics["total_edges"], 0)
            self.assertIsNone(metrics["artist_matching"]["accuracy"])
            self.assertEqual(len(metrics["coverage_by_source"]["wikidata"]["nodes_by_type"]), 6)
            self.assertEqual(len(metrics["coverage_by_source"]["wikidata"]["edges_by_relation"]), 12)
            graph = load_graph(output)
            self.assertEqual({n.source_system for n in graph.nodes.values()}, {"custom"})
            self.assertFalse((root / "data/raw/apple_music").exists())
            self.assertFalse(metrics["live_smoke_passed"])
            with self.assertRaises(FileExistsError):
                run_pilot(root, do_import=False)

    def test_rights_block_apple_content_hidden_in_custom_identity(self):
        graph = Graph()
        graph.add_node(Node("vmg:artist:test", "Artist", "Synthetic", "custom", "urn:vmg:seed:test", "test",
                            properties={"storage_rights": "permitted", "source_ids": {"apple_music": "123"}}))
        with self.assertRaises(UsageBlocked):
            validate_experimental_evidence(graph, UsagePolicy.load(ROOT / "config/source_rights.yaml"))
