import unittest

from scripts.evaluate_expanded_quality import apple_index, interval, verify_edge, verify_wikipedia_edge


class ExpandedQualityTests(unittest.TestCase):
    def test_independent_credit_requires_explicit_role(self):
        artist = {"type": "Artist", "itunes_artist_id": "11", "name": "Guest"}
        song = {"type": "Song", "itunes_track_id": "22", "name": "Track (feat. Guest)"}
        records = apple_index(
            [
                {"wrapperType": "artist", "artistId": 11, "artistName": "Guest"},
                {
                    "wrapperType": "track",
                    "trackId": 22,
                    "artistId": 11,
                    "artistName": "Host",
                    "trackName": "Track (feat. Guest)",
                },
            ]
        )
        edge = {"source_url": "https://music.apple.com/vn/album/test/33?i=22", "relation": "PERFORMED"}
        self.assertEqual(verify_edge(edge, artist, song, records, {})[0], "Uncertain")
        self.assertEqual(
            verify_edge({**edge, "relation": "FEATURED_ON"}, artist, song, records, {})[0], "Correct"
        )

    def test_infobox_checks_field_and_subject(self):
        artist, genre = {"name": "Singer"}, {"name": "Pop"}
        edge = {"relation": "HAS_GENRE", "source_record": "pageid=1;oldid=2"}
        body = '<h1 id="firstHeading">Singer (ca sĩ)</h1><table class="infobox"><tr><th>Thể loại</th><td>Pop</td></tr></table>'
        self.assertEqual(verify_wikipedia_edge(edge, artist, genre, body)[0], "Correct")
        self.assertIsNone(verify_wikipedia_edge(edge, {"name": "Other"}, genre, body))
        self.assertIsNone(verify_wikipedia_edge(edge, artist, genre, body.replace("Thể loại", "Tên")))

    def test_wilson_counts_uncertain_in_denominator(self):
        point, lower, upper = interval(168, 200)
        self.assertEqual(point, 0.84)
        self.assertLess(lower, point)
        self.assertGreater(upper, point)
