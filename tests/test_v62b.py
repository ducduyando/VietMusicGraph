import unittest
from unittest.mock import Mock

from vietmusicgraph.v62b_roles import MultiSourceRoleResolver, apple_track_id


class V62bRoleTests(unittest.TestCase):
    def setUp(self):
        self.artist = {"id": "itunes:artist:1", "type": "Artist", "name": "Producer",
                       "primary_role": "producer", "wikidata_qid": "Q1"}
        self.song = {"id": "itunes:song:10", "type": "Song", "name": "A Song"}
        self.association = {"artist_id": self.artist["id"], "track_id": self.song["id"]}
        self.record = {self.song["id"]: {"trackName": "A Song", "trackTimeMillis": 180000,
                                          "releaseDate": "2022-01-01"}}
        self.client = Mock()
        self.resolver = MultiSourceRoleResolver([self.artist, self.song], [], self.record, self.client)

    def candidate(self):
        return {"id": "mb-recording", "title": "A Song", "length": 180000,
                "first-release-date": "2022-01-01",
                "artist-credit": [{"artist": {"name": "Producer"}}]}

    def test_wikidata_apple_id_formats(self):
        self.assertEqual(apple_track_id("10"), "10")
        self.assertEqual(apple_track_id("99?i=10"), "10")
        self.assertIsNone(apple_track_id("album?i=10"))
        self.assertIsNone(apple_track_id("10foo"))

    def test_exact_isrc_precedes_context(self):
        self.record[self.song["id"]]["isrc"] = "VNA123"
        candidate = {**self.candidate(), "title": "Other", "isrcs": ["VNA123"]}
        match, method, confidence = self.resolver.match_recording(self.association, [candidate])
        self.assertEqual(match["id"], "mb-recording")
        self.assertEqual((method, confidence), ("isrc_exact", 1.0))

    def test_context_match_requires_duration_year_and_unique_candidate(self):
        candidate = self.candidate()
        match, method, confidence = self.resolver.match_recording(self.association, [candidate])
        self.assertEqual(method, "title_artist_duration_year_unique")
        self.assertLess(confidence, 1.0)
        self.assertEqual(self.resolver.match_recording(self.association,
                         [candidate, {**candidate, "id": "other"}])[1], "ambiguous_context")
        self.assertEqual(self.resolver.match_recording(self.association,
                         [{**candidate, "length": 200000}])[1], "no_context_match")

    def test_catalog_artist_and_primary_role_create_no_edge(self):
        self.client.search.return_value = {"recording-count": 1, "recordings": [self.candidate()]}
        self.client.recording.return_value = {"id": "mb-recording", "relations": []}
        self.resolver.process(self.association)
        self.assertEqual(self.resolver.new_edges, [])
        self.assertEqual(self.resolver.failures["recording_without_explicit_roles"], 1)

    def test_multiple_explicit_roles_require_artist_external_link(self):
        recording = {"id": "mb-recording", "relations": [
            {"type": "producer", "target-type": "artist", "artist": {"id": "mb-artist"}},
            {"type": "vocal", "target-type": "artist", "artist": {"id": "mb-artist"}}]}
        self.client.artist.return_value = {"relations": [{"target-type": "url",
            "url": {"resource": "https://www.wikidata.org/wiki/Q1"}}]}
        candidates = self.resolver.extract_role_candidates(recording, [])
        self.resolver.materialize_role_edges(self.association, recording, candidates,
                                             "title_artist_duration_year_unique", .85)
        self.assertEqual({e["relation"] for e in self.resolver.new_edges}, {"PRODUCED", "PERFORMED"})
        self.assertTrue(all(e["validation_status"] == "source_supported" for e in self.resolver.new_edges))

    def test_unlinked_artist_role_is_review_only(self):
        recording = {"id": "mb-recording", "relations": [
            {"type": "producer", "target-type": "artist", "artist": {"id": "mb-artist"}}]}
        self.client.artist.return_value = {"relations": []}
        self.resolver.materialize_role_edges(self.association, recording,
            self.resolver.extract_role_candidates(recording, []), "title_artist_duration_year_unique", .85)
        self.assertEqual(self.resolver.new_edges, [])
        self.assertEqual(self.resolver.review[0]["reason"], "artist_identity_no_verified_external_link")


if __name__ == "__main__":
    unittest.main()
