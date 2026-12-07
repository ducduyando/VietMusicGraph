import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from vietmusicgraph.core.rights import UsageBlocked, UsagePolicy
from vietmusicgraph.ingestion.adapters.itunes import ITunesAdapter, RateLimiter
from vietmusicgraph.ingestion.http import APIError, HTTPClient

ROOT = Path(__file__).resolve().parents[2]


class ITunesTests(unittest.TestCase):
    def test_search_and_lookup_parameters_use_documented_entities(self):
        http = Mock()
        http.json.return_value = {"resultCount": 0, "results": []}
        adapter = ITunesAdapter(http=http)
        for method, value, entity in [
            (adapter.search_artist, "Synthetic", "musicArtist"),
            (adapter.search_songs, "Synthetic", "song"),
            (adapter.search_albums, "Synthetic", "album"),
            (adapter.lookup_artist_songs, "101", "song"),
            (adapter.lookup_artist_albums, "101", "album"),
            (adapter.lookup_album, "202", "song"),
        ]:
            method(value)
            call = http.json.call_args
            self.assertEqual(call.kwargs["params"]["country"], "VN")
            self.assertEqual(call.kwargs["params"]["entity"], entity)
            self.assertEqual(call.kwargs["params"]["limit"], 50)
            self.assertNotIn("Authorization", call.kwargs)
            if call.args[1].endswith("/lookup"):
                self.assertNotIn("media", call.kwargs["params"])
        adapter.lookup_artist("101")
        self.assertNotIn("entity", http.json.call_args.kwargs["params"])

    def test_cache_strips_assets_and_resume_avoids_repeat_http(self):
        policy = UsagePolicy.load(ROOT / "configs/source_rights.yaml")
        http = Mock()
        http.json.return_value = {
            "resultCount": 1,
            "results": [
                {
                    "wrapperType": "track",
                    "kind": "song",
                    "trackId": 303,
                    "trackName": "Synthetic",
                    "previewUrl": "https://example.invalid/secret-audio",
                    "artworkUrl100": "https://example.invalid/secret-image",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as d:
            cache, checkpoint = Path(d) / "cache", Path(d) / "checkpoint.json"
            first = ITunesAdapter(http=http, cache_dir=cache, checkpoint=checkpoint, policy=policy)
            first.search_songs("Synthetic")
            second = ITunesAdapter(http=http, cache_dir=cache, checkpoint=checkpoint, policy=policy)
            records = second.search_songs("Synthetic")
            self.assertEqual(http.json.call_count, 1)
            self.assertTrue(second.last_receipt["resumed_from_cache"])
            self.assertNotIn("previewUrl", records[0])
            self.assertNotIn(
                "secret-image", "".join(p.read_text(encoding="utf-8") for p in cache.glob("*.json"))
            )
            self.assertEqual(json.loads(checkpoint.read_text(encoding="utf-8"))["completed_tasks"], 1)

    def test_expired_cache_is_removed(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "old.json"
            path.write_text(
                json.dumps(
                    {
                        "expires_at": 0,
                        "results": [{"trackName": "Synthetic"}],
                        "usage": "temporary_discovery_only_not_KG",
                    }
                )
            )
            ITunesAdapter(http=Mock(), cache_dir=d)
            self.assertFalse(path.exists())

    def test_rate_limiter_is_shared_and_caps_all_attempts(self):
        moment = [100.0]

        def sleep(seconds):
            moment[0] += seconds

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "rate"
            first = RateLimiter(path, now=lambda: moment[0], sleep=sleep)
            first.acquire()
            second = RateLimiter(path, now=lambda: moment[0], sleep=sleep)
            starts = []
            for i in range(16):
                second.acquire()
                starts.append(moment[0])
            self.assertGreater(starts[-1] - starts[0], 60)
            with self.assertRaises(ValueError):
                RateLimiter(path, requests_per_minute=16)

    def test_retries_are_also_throttled_and_403_is_not_retried(self):
        session, limiter = Mock(), Mock()
        bad, good = Mock(), Mock()
        bad.status_code, bad.headers = 429, {"Retry-After": "0"}
        bad.json.return_value = {}
        good.status_code, good.headers = 200, {}
        good.json.return_value = {"resultCount": 0, "results": []}
        session.request.side_effect = [bad, good]
        http = HTTPClient(session=session, sleep=Mock(), before_request=limiter.acquire)
        ITunesAdapter(http=http).search_artist("Synthetic")
        self.assertEqual(limiter.acquire.call_count, 2)
        bad.status_code = 403
        session.request.side_effect = [bad]
        with self.assertRaises(APIError) as ctx:
            ITunesAdapter(http=http).search_artist("Synthetic")
        self.assertEqual(ctx.exception.category, "permission_error")
        self.assertEqual(session.request.call_count, 3)

    def test_pending_rights_block_kg_but_allow_discovery(self):
        policy = UsagePolicy.load(ROOT / "configs/source_rights.yaml")
        self.assertTrue(policy.permitted("itunes", "catalog_memory"))
        self.assertFalse(policy.permitted("itunes", "kg_storage"))
        with self.assertRaises(UsageBlocked):
            policy.require("itunes", "kg_storage")
