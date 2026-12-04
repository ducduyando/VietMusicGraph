import unittest
from unittest.mock import Mock

from vietmusicgraph.competition_queue_v62 import competition_discovery_queue, competition_catalog_proposals
from vietmusicgraph.wikimedia_role_v62 import WikidataRoleResolver, select_pilot


def claim(value, statement_id="Qsong$1"):
    return {"id": statement_id, "rank": "normal", "mainsnak": {"datavalue": {"value": value}}}


class V62Tests(unittest.TestCase):
    def fixture(self):
        nodes = [{"id": "itunes:artist:1", "type": "Artist", "name": "Producer",
                  "primary_role": "producer", "wikidata_qid": "Qartist"},
                 {"id": "itunes:artist:2", "type": "Artist", "name": "Rapper"},
                 {"id": "itunes:song:10", "type": "Song", "name": "Studio Song"},
                 {"id": "competition:1", "type": "Competition", "name": "Season 1"}]
        edges = [{"source": "itunes:artist:2", "target": "competition:1",
                  "relation": "CONTESTANT_IN"}]
        associations = [{"artist_id": "itunes:artist:1", "track_id": "itunes:song:10"}]
        records = {"itunes:song:10": {"trackName": "Studio Song", "artistName": "Producer",
                                       "trackTimeMillis": 180000, "releaseDate": "2022-01-01"}}
        adapter = Mock()
        adapter.search_identities.return_value = [{"id": "Qsong", "name": "Studio Song"}]
        entities = {"Qsong": {"id": "Qsong", "claims": {"P10110": [claim("99?i=10")]}}}
        adapter.entities.side_effect = lambda qids: {qid: entities[qid] for qid in qids if qid in entities}
        return nodes, edges, associations, records, adapter

    def test_exact_track_id_required(self):
        n, e, a, r, client = self.fixture()
        resolver = WikidataRoleResolver(n, e, a, r, client)
        entity, method = resolver.match_recording(a[0])
        self.assertEqual(entity["id"], "Qsong")
        self.assertEqual(method, "wikidata_P10110_exact_track_id")
        self.assertEqual(client.entities.call_count, 1)
        client.entities.side_effect = lambda qids: {qid: {
            "id": "Qsong", "claims": {"P10110": [claim("99?i=11")]}}
            for qid in qids}
        self.assertEqual(WikidataRoleResolver(n, e, a, r, client).match_recording(a[0])[1],
                         "no_exact_wikidata_track_id")

    def test_producer_prior_and_name_alone_never_create_role(self):
        n, e, a, r, client = self.fixture()
        resolver = WikidataRoleResolver(n, e, a, r, client)
        resolver.process(a[0])
        self.assertEqual(resolver.new_edges, [])
        self.assertEqual(resolver.failures["wikidata_track_without_role_statements"], 1)

    def test_performer_and_producer_can_coexist_when_structured_claims_match(self):
        n, e, a, r, client = self.fixture()
        entity = {"id": "Qsong", "claims": {"P10110": [claim("10")],
            "P175": [claim({"id": "Qartist"}, "Qsong$performer")],
            "P162": [claim({"id": "Qartist"}, "Qsong$producer")]}}
        client.entities.side_effect = lambda qids: {qid: entity for qid in qids}
        resolver = WikidataRoleResolver(n, e, a, r, client)
        resolver.process(a[0])
        self.assertEqual({x["relation"] for x in resolver.new_edges}, {"PERFORMED", "PRODUCED"})
        self.assertTrue(all(x["validation_status"] == "source_supported" for x in resolver.new_edges))

    def test_artist_external_id_can_resolve_without_artist_qid_in_node(self):
        n, e, a, r, client = self.fixture()
        n[0].pop("wikidata_qid")
        song = {"id": "Qsong", "claims": {"P10110": [claim("10")],
            "P162": [claim({"id": "Qartist"}, "Qsong$producer")]}}
        artist = {"id": "Qartist", "claims": {"P2850": [claim("1", "Qartist$apple")]}}
        client.entities.side_effect = lambda qids: {qid: {"Qsong": song, "Qartist": artist}[qid] for qid in qids}
        resolver = WikidataRoleResolver(n, e, a, r, client)
        resolver.process(a[0])
        self.assertEqual(resolver.new_edges[0]["identity_match_method"],
                         "wikidata_P2850_exact_artist_id")

    def test_wrong_artist_id_rejected(self):
        n, e, a, r, client = self.fixture()
        n[0].pop("wikidata_qid")
        song = {"id": "Qsong", "claims": {"P10110": [claim("10")],
            "P162": [claim({"id": "Qartist"}, "Qsong$producer")]}}
        artist = {"id": "Qartist", "claims": {"P2850": [claim("999")]}}
        client.entities.side_effect = lambda qids: {qid: {"Qsong": song, "Qartist": artist}[qid] for qid in qids}
        resolver = WikidataRoleResolver(n, e, a, r, client)
        resolver.process(a[0])
        self.assertEqual(resolver.new_edges, [])
        self.assertEqual(resolver.stats["credits_rejected"], 1)

    def test_competition_discovery_never_creates_competition_song(self):
        n, e, a, r, client = self.fixture()
        queue = competition_discovery_queue(n, e)
        client.lookup_artist_songs.return_value = [{"wrapperType": "track", "artistId": 2,
                                                     "trackId": 99}]
        client.lookup_artist_albums.return_value = []
        proposals = competition_catalog_proposals(queue, client, max_artists=1)
        self.assertEqual(proposals[0]["song_candidates"], ["itunes:song:99"])
        self.assertEqual(proposals[0]["status"], "catalog_discovery_only_role_unresolved")

    def test_pilot_selection_dedupes(self):
        n, e, a, r, client = self.fixture()
        self.assertEqual(len(select_pilot(a * 80, n, limit=40)), 1)


if __name__ == "__main__":
    unittest.main()
