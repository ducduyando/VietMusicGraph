import unittest
from unittest.mock import Mock

from vietmusicgraph.bfs_v5 import ArtistFirstBFS


def artist(aid, name):
    return {"id": f"itunes:artist:{aid}", "type": "Artist", "name": name,
            "source_url": f"https://itunes.apple.com/lookup?id={aid}",
            "source_system": "itunes", "validation_status": "selected_seed"}


def song(tid, aid, name):
    return {"wrapperType": "track", "kind": "song", "trackId": tid,
            "artistId": aid, "trackName": name,
            "trackViewUrl": f"https://itunes.apple.com/lookup?id={tid}"}


class API:
    def __init__(self):
        self.http = Mock()
        self.http.stats = {"requests": 0}
        self.songs = {}
        self.albums = {}
        self.artists = {}
        self.tracklists = {}

    def _ret(self, value):
        self.http.stats["requests"] += 1
        return value

    def search_artist(self, name):
        return self._ret(self.artists.get(name, []))

    def lookup_artist_songs(self, aid, limit=None):
        return self._ret(self.songs.get(int(aid), []))

    def lookup_artist_albums(self, aid, limit=None):
        return self._ret(self.albums.get(int(aid), []))

    def lookup_album(self, cid, limit=None):
        return self._ret(self.tracklists.get(int(cid), []))


class V5Tests(unittest.TestCase):
    def graph(self, *, max_nodes=100):
        graph = ArtistFirstBFS([artist(101, "MCK")], [], [], max_nodes=max_nodes,
                               carryover=[{"name": "Marzuz", "song_id": "itunes:song:1"}])
        graph.seed_dangrangto_pending = False
        return graph

    def test_200_candidates_only_one_small_batch_first_turn(self):
        graph, api = self.graph(max_nodes=2200), API()
        api.songs[101] = [song(i + 1, 101, f"Track {i}") for i in range(200)]
        graph.step(api)  # discover songs
        graph.step(api)  # discover albums
        graph.step(api)  # first materialization turn
        self.assertLessEqual(graph.report("progress")["new_song_count"], 25)
        self.assertEqual(graph.work["101"]["song_offset"], 15)
        self.assertEqual(graph.potentially_truncated[0]["result_count"], 200)

    def test_depth_one_discovered_before_depth_zero_catalog_fills_budget(self):
        graph, api = self.graph(max_nodes=100), API()
        api.songs[101] = [song(1, 101, "Baby (feat. Marzuz)")] + [song(i, 101, f"MCK {i}") for i in range(2, 80)]
        api.artists["Marzuz"] = [{"artistId": 303, "artistName": "Marzuz"}]
        api.songs[303] = [song(900, 303, "Marzuz song")]
        for _ in range(8):
            graph.step(api)
            if "303" in graph.work:
                break
        self.assertIn("itunes:artist:303", graph.nodes)
        self.assertIn("303", graph.work)  # depth 1 API lookup was executed
        self.assertLess(graph.report("progress")["new_song_count"], 20)
        self.assertEqual(graph.paths[0]["discovery_path"],
                         "itunes:artist:101 → itunes:song:1 → itunes:artist:303")
        self.assertEqual(graph.report("progress")["carryover_reused"], 1)
        self.assertEqual(graph.report("progress")["featured_verified"], 0)

    def test_resume_mid_stage_and_round_robin(self):
        graph, api = self.graph(max_nodes=2200), API()
        graph.nodes["itunes:artist:102"] = artist(102, "tlinh")
        graph.frontier.append({"artist_id": "102", "depth": 0, "stage": "discover_songs",
                               "discovery_source": "v2_seed", "discovery_path": ["itunes:artist:102"]})
        api.songs[101] = [song(i, 101, f"Song {i}") for i in range(1, 101)]
        api.songs[102] = [song(i + 1000, 102, f"Song {i}") for i in range(1, 101)]
        for _ in range(5):
            graph.step(api)
        state = graph.snapshot()
        resumed = ArtistFirstBFS([], [], [], max_nodes=2200, state=state)
        self.assertEqual(resumed.frontier, graph.frontier)
        self.assertEqual(resumed.work, graph.work)
        for _ in range(2):
            resumed.step(api)
        self.assertGreater(resumed.work["101"]["song_offset"], 0)
        self.assertGreater(resumed.work["102"]["song_offset"], 0)

    def test_mismatched_artist_track_not_added_as_orphan(self):
        graph, api = self.graph(), API()
        api.songs[101] = [song(7, 999, "Other artist")]
        for _ in range(3):
            graph.step(api)
        self.assertNotIn("itunes:song:7", graph.nodes)
        self.assertEqual(graph.report("progress")["new_orphan_nodes"], 0)
        self.assertEqual(graph.rejected["track_artist_id_mismatch"], 1)

    def test_depth_two_path_starts_at_seed_and_no_artist_loop(self):
        graph, api = self.graph(), API()
        api.songs[101] = [song(1, 101, "Baby (feat. Marzuz)")]
        api.artists["Marzuz"] = [{"artistId": 303, "artistName": "Marzuz"}]
        api.songs[303] = [song(2, 303, "Next (feat. Ronboogz)")]
        api.artists["Ronboogz"] = [{"artistId": 404, "artistName": "Ronboogz"}]
        api.songs[404] = [song(3, 404, "Third")]
        for _ in range(24):
            if graph.step(api) == "frontier_exhausted":
                break
        self.assertIn("itunes:artist:404", graph.nodes)
        self.assertEqual(graph.paths[1]["discovery_path"],
                         "itunes:artist:101 → itunes:song:1 → itunes:artist:303 → itunes:song:2 → itunes:artist:404")
        self.assertEqual(len(graph.paths), 2)
        self.assertEqual(graph.report("done")["new_orphan_nodes"], 0)

    def test_album_tracklist_creates_contains_without_inventing_performed(self):
        graph, api = self.graph(), API()
        api.albums[101] = [{"wrapperType": "collection", "collectionId": 501,
                            "collectionName": "EP", "trackCount": 2, "artistId": 101}]
        api.tracklists[501] = [
            {"wrapperType": "collection", "collectionId": 501, "trackCount": 2},
            {**song(10, 101, "A"), "collectionId": 501},
            {**song(11, 999, "B"), "collectionId": 501},
        ]
        for _ in range(7):
            graph.step(api)
        self.assertIn("itunes:album:501|CONTAINS|itunes:song:10", graph.edges)
        self.assertIn("itunes:album:501|CONTAINS|itunes:song:11", graph.edges)
        self.assertNotIn("itunes:artist:101|PERFORMED|itunes:song:11", graph.edges)
        self.assertEqual(graph.report("done")["new_orphan_nodes"], 0)

    def test_ambiguous_collaborator_stays_in_review_queue(self):
        graph, api = self.graph(), API()
        api.songs[101] = [song(1, 101, "Baby (feat. Marzuz)")]
        api.artists["Marzuz"] = [{"artistId": 303, "artistName": "Marzuz"},
                                  {"artistId": 304, "artistName": "Marzuz"}]
        for _ in range(5):
            graph.step(api)
        self.assertNotIn("itunes:artist:303", graph.nodes)
        self.assertEqual(graph.review_queue[0]["reason"], "ambiguous_itunes_name")
        self.assertEqual(graph.report("done")["new_orphan_nodes"], 0)

    def test_budget_and_no_infinite_loop(self):
        graph, api = self.graph(max_nodes=4), API()
        api.songs[101] = [song(i, 101, f"Song {i}") for i in range(1, 30)]
        states = []
        for _ in range(15):
            status = graph.step(api)
            states.append(status)
            self.assertLessEqual(len(graph.nodes), 4)
            if status != "progress":
                break
        self.assertIn(states[-1], {"soft_budget_reached", "node_budget_reached"})
        self.assertEqual(graph.report(states[-1])["new_orphan_nodes"], 0)

    def test_pending_discovery_does_not_starve_materialization(self):
        graph, api = self.graph(max_nodes=2200), API()
        api.songs[101] = [song(i, 101, f"Track {i}") for i in range(1, 80)]
        graph.step(api)
        graph.step(api)
        graph.pending_names.extend({"name": f"Unknown {i}", "song_id": "itunes:song:1",
                                    "source_artist_id": "itunes:artist:101", "depth": 1,
                                    "path": ["itunes:artist:101", "itunes:song:1"],
                                    "source_url": "https://itunes.apple.com/lookup?id=1"}
                                   for i in range(20))
        for _ in range(6):
            graph.step(api)
        self.assertGreater(graph.work["101"]["song_offset"], 0)
        self.assertGreater(len(graph.pending_names), 0)


if __name__ == "__main__":
    unittest.main()
