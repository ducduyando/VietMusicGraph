"""Check the public API contracts and provenance using a local frozen fixture."""

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.backend import main, views
from tests.unit.test_graph_schema import sample_preview
from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.knowledge_graph.snapshot import export_run


class AppApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.snapshot, self.tables = root / "snapshot", root / "tables"
        self.tables.mkdir()
        self.graph = sample_preview()
        self.graph["nodes"].append({**self.graph["nodes"][0], "id": "artist:2", "name": "Nghệ sĩ B"})
        first = self.graph["edges"][0]
        first.update(source_url="https://vi.wikipedia.org/w/index.php?oldid=123", source_revision="123")
        self.graph["edges"].append({**first, "source": "artist:2", "validation_status": "inferred_candidate"})
        export_run(
            self.snapshot, self.graph, configuration={}, sources=[], code_commit=None, rights="permitted"
        )
        self.digest = sha256((self.snapshot / "preview.json").read_bytes()).hexdigest()
        base = {"snapshot_id": "example", "projection": "music_credit", "nodes": 2, "seed": 12}
        write_table(
            self.tables / "topology.csv",
            [
                {**base, "policy": "strict", "edges": 0, "native_directed": False},
                {**base, "policy": "working", "edges": 1, "native_directed": False},
            ],
        )
        for name in ("centrality", "community_distribution"):
            write_table(self.tables / (name + ".csv"), [], fields=("snapshot_id", "policy", "projection"))
        write_table(
            self.tables / "small_world.csv",
            [
                {**base, "policy": "working", "model": "erdos_renyi_gnm", "sigma": 1.25},
            ],
        )
        atomic_json(
            self.tables / "run_manifest.json",
            {
                "identity": {"snapshots": {"G0": {"id": "example", "sha256": self.digest}}},
                "outputs": {p.name: sha256(p.read_bytes()).hexdigest() for p in self.tables.glob("*.csv")},
            },
        )
        for target, value in (
            ("app.backend.views.snapshot_path", self.snapshot),
            ("app.backend.main.snapshot_path", self.snapshot),
        ):
            mocked = patch(target, return_value=value)
            mocked.start()
            self.addCleanup(mocked.stop)
        for module, name, path in ((views, "FINAL_SNA", self.tables), (main, "CORPUS_PATH", root)):
            mocked = patch.object(module, name, path)
            mocked.start()
            self.addCleanup(mocked.stop)
        self.client = TestClient(main.app)

    def get(self, route, **parameters):
        return self.client.get("/api/v1" + route, params={"snapshot": "G0", **parameters})

    def test_atlas_source_priority_and_explicit_local_fallback(self):
        with (
            patch.dict(main.os.environ, {"VMG_APP_G0_SNAPSHOT": str(self.snapshot)}),
            patch.object(main.neo4j_primary, "enabled", return_value=True) as neo,
            patch.object(main.expanded, "enabled", return_value=True) as expanded,
            patch.object(main, "snapshot_path", return_value=self.snapshot) as path,
        ):
            self.assertEqual(main._default_snapshot(), "neo4j_primary")
            neo.return_value = False
            self.assertEqual(main._default_snapshot(), "expanded_research")
            expanded.return_value = False
            self.assertEqual(main._default_snapshot(), "knowledge_graph")
            path.return_value = self.snapshot / "absent"
            self.assertEqual(main._default_snapshot(), "G0")

    def test_research_artwork_does_not_call_catalog(self):
        with patch.object(main, "release_image") as release:
            for name in ("expanded_research", "neo4j_primary"):
                self.assertEqual(self.get("/graph/nodes/song:1/artwork", snapshot=name).status_code, 404)
            release.assert_not_called()

    def test_frontend_alias_and_public_selector_share_the_official_snapshot(self):
        with patch.object(views, "FINAL_TOPIC_ID", "example"):
            default = self.client.get("/api/v1/graph/statistics")
            compat = self.get("/graph/statistics", snapshot="G2_TOPIC")
            current = self.get("/graph/statistics", snapshot="knowledge_graph")
        self.assertEqual(default.status_code, 200)
        self.assertEqual(default.json(), current.json())
        self.assertEqual(compat.json(), current.json())
        self.assertEqual(current.json()["snapshot_id"], "example")

    def test_projection_uses_real_support_edges_and_does_not_expand_policy(self):
        for policy, expected in (("strict", False), ("working", True)):
            route = self.get(
                "/graph/path", source="artist:1", target="artist:2", policy=policy, projection="music_credit"
            )
            self.assertEqual(route.status_code, 200)
            result = route.json()
            self.assertEqual(result["snapshot_id"], "example")
            self.assertEqual(result["projection"], "music_credit")
            self.assertEqual(result["found"], expected)
        link = result["edges"][0]
        self.assertEqual(link["evidence"], [])
        self.assertEqual(len(link["supporting_edge_ids"]), 2)
        details = self.get("/graph/edges/" + link["id"], projection="music_credit").json()
        self.assertEqual(len(details["supporting_edges"]), 2)
        self.assertEqual(details["supporting_edges"][0]["evidence"][0]["source_revision"], "123")
        inferred = relationship_id(self.graph["edges"][1])
        self.assertEqual(self.get("/graph/edges/" + inferred, policy="strict").status_code, 404)
        node = self.get("/graph/nodes/song:1", policy="strict").json()
        self.assertEqual(node["incident_edge_count"], 1)
        self.assertEqual(node["incident_evidence"][0]["edge_id"], relationship_id(self.graph["edges"][0]))

    def test_small_world_keeps_existing_overview_contract(self):
        overview = self.get("/analytics/overview").json()
        self.assertEqual(overview["small_world"][0]["sigma"], "1.25")
        table = self.get("/analytics/tables/small_world").json()
        self.assertEqual(table["rows"][0]["sigma"], 1.25)

    def test_rankings_filter_by_core_before_applying_limit(self):
        artists = [
            {"id": "artist:1", "core": 1, "pagerank": 0.9},
            {"id": "artist:2", "core": 2, "pagerank": 0.1},
        ]
        with patch.object(main, "network_rows", return_value=({"artists": artists}, self.tables)):
            response = self.get("/analytics/rankings", min_core=2, limit=1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["artists"], artists[1:])

    def test_neo4j_neighborhood_is_scoped_and_falls_back(self):
        path = "/graph/neighborhood"
        local = self.get(path, id="artist:1").json()
        aura = {**local, "data_source": "neo4j"}
        with (
            patch.dict(
                "os.environ", {"VMG_APP_NEO4J_ENV_FILE": "fixture.env", "VMG_APP_NEO4J_RUN_ID": "example"}
            ),
            patch.object(main, "aura_neighborhood", return_value=aura) as load_aura,
        ):
            response = self.get(path, id="artist:1")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["data_source"], "neo4j")
            load_aura.assert_called_once()
            self.assertEqual(self.get(path, id="artist:1", hops=2).json()["data_source"], "snapshot")
            load_aura.side_effect = main.AuraReadError("Offline")
            fallback = self.get(path, id="artist:1").json()
        self.assertEqual(fallback["data_source"], "snapshot_fallback")
        self.assertEqual(fallback["edges"], local["edges"])

    def test_checksum_mismatch_fails_closed(self):
        with (self.tables / "topology.csv").open("a", encoding="utf8") as stream:
            stream.write("\n")
        result = self.get("/analytics/overview")
        self.assertEqual(result.status_code, 503)

    def test_chat_returns_m6_fallback_with_frozen_kg_path(self):
        with patch.dict("os.environ", {"VMG_APP_MODEL": ""}):
            response = self.client.post(
                "/api/v1/chat/query",
                json={
                    "snapshot": "G0",
                    "question": 'Ai trình bày "Bài thử"?',
                    "policy": "strict",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        answer = response.json()
        self.assertEqual(answer["pipeline"], "M6")
        self.assertEqual(answer["execution_mode"], "deterministic_fallback")
        self.assertEqual(answer["fallback_reason"], "model_disabled")
        self.assertEqual(answer["graph"]["projection"], "knowledge_graph")
        self.assertEqual(answer["answer_entities"], ["artist:1"])
        self.assertEqual(answer["paths"][0]["relationship_ids"], [relationship_id(self.graph["edges"][0])])
