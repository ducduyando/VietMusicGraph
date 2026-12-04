import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
import requests
from vietmusicgraph.http import APIError, HTTPClient
from vietmusicgraph.spotify import SpotifyClient
from vietmusicgraph.policy import PolicyBlocked
from vietmusicgraph.wikipedia import WikipediaClient, parse_page

FIXTURES = Path(__file__).parent / "fixtures"
ARTIST_ID = "A" * 22
ALBUM_ID = "B" * 22


def response(status=200, data=None, headers=None):
    r = Mock()
    r.status_code, r.headers = status, headers or {}
    r.json.return_value = data or {}
    return r


class ClientTests(unittest.TestCase):
    def make_http(self, responses):
        session, sleep = Mock(), Mock()
        session.request.side_effect = responses
        return HTTPClient(session, sleep=sleep), session, sleep

    def test_spotify_auth_and_schema(self):
        http, session, _ = self.make_http([
            response(data={"access_token": "test-secret", "expires_in": 3600}),
            response(data={"id": ARTIST_ID, "name": "Fixture Artist", "type": "artist"}),
        ])
        client = SpotifyClient("id", "secret", http=http)
        self.assertEqual(client.artist(ARTIST_ID)["id"], ARTIST_ID)
        self.assertEqual(session.request.call_count, 2)
        self.assertEqual(session.request.call_args.kwargs["timeout"], 15)

    def test_spotify_permission_not_dns(self):
        http, _, _ = self.make_http([response(403)])
        with self.assertRaises(APIError) as ctx:
            SpotifyClient(token="fixture", http=http).artist(ARTIST_ID)
        self.assertEqual(ctx.exception.category, "permission_error")

    def test_rate_limit_retry_after(self):
        http, session, sleep = self.make_http([response(429, headers={"Retry-After": "7"}), response(data={"ok": True})])
        self.assertTrue(http.json("GET", "https://example.invalid")["ok"])
        sleep.assert_called_once_with(7)
        self.assertEqual(http.stats["rate_limits"], 1)

    def test_large_retry_after_does_not_retry_early(self):
        http, session, sleep = self.make_http([response(429, headers={"Retry-After": "3600"})])
        with self.assertRaises(APIError) as caught:
            http.json("GET", "https://example.invalid")
        self.assertEqual(caught.exception.host, "example.invalid")
        self.assertEqual(caught.exception.retry_after_seconds, 3600)
        sleep.assert_not_called()
        self.assertEqual(session.request.call_count, 1)

    def test_per_account_quota_exceeded_stops_immediately(self):
        http, session, sleep = self.make_http([response(429, data={"error": {"reason": "QUOTA_EXCEEDED"}})])
        with self.assertRaises(APIError) as ctx:
            http.json("GET", "https://example.invalid")
        self.assertEqual(ctx.exception.category, "quota_exceeded")
        self.assertEqual(session.request.call_count, 1)
        sleep.assert_not_called()

    def test_auth_and_tls_are_not_retried(self):
        for failure, category in [(response(401), "authentication_error"), (requests.exceptions.SSLError(), "tls_error")]:
            http, session, _ = self.make_http([failure])
            with self.assertRaises(APIError) as ctx:
                http.json("GET", "https://example.invalid")
            self.assertEqual(ctx.exception.category, category)
            self.assertEqual(session.request.call_count, 1)

    def test_pagination_bound_and_host_protection(self):
        http, session, _ = self.make_http([
            response(data={"items": [{"id": "one"}], "next": "https://api.spotify.com/v1/albums/x/tracks?offset=1"}),
            response(data={"items": [{"id": "two"}, {"id": "three"}], "next": None}),
        ])
        client = SpotifyClient(token="fixture", http=http)
        self.assertEqual([x["id"] for x in client.album_tracks(ALBUM_ID, max_items=2)], ["one", "two"])
        with self.assertRaises(ValueError):
            client._get("https://attacker.invalid/v1/tracks")
        self.assertEqual(session.request.call_count, 2)

    def test_policy_stop_before_request(self):
        http, session, _ = self.make_http([])
        with self.assertRaises(PolicyBlocked):
            SpotifyClient(http=http).collect_graph()
        session.request.assert_not_called()

    def test_artist_schema_missing(self):
        http, _, _ = self.make_http([response(data={"id": ARTIST_ID})])
        with self.assertRaises(APIError):
            SpotifyClient(token="fixture", http=http).artist(ARTIST_ID)

    def test_refresh_token_after_401(self):
        http, session, _ = self.make_http([response(401), response(data={"access_token": "new", "expires_in": 3600}),
                                         response(data={"id": ARTIST_ID, "type": "artist", "name": "Fixture"})])
        self.assertEqual(SpotifyClient("id", "secret", token="old", http=http).artist(ARTIST_ID)["id"], ARTIST_ID)
        self.assertEqual(session.request.call_count, 3)

    def test_wikipedia_cache_and_maxlag(self):
        http, session, sleep = self.make_http([response(data={"error": {"code": "maxlag"}}),
                                              response(data={"query": {"pages": []}})])
        with tempfile.TemporaryDirectory() as d:
            client = WikipediaClient(cache_dir=d, http=http)
            self.assertEqual(client.identity_candidate("Fixture"), [])
            self.assertEqual(client.identity_candidate("Fixture"), [])
            self.assertEqual(session.request.call_count, 2)
            self.assertEqual(len(list(Path(d).glob("*.json"))), 1)
        sleep.assert_called_once()

    def test_wikipedia_pagination(self):
        http, session, _ = self.make_http([
            response(data={"query": {"categorymembers": [{"pageid": 1}]}, "continue": {"cmcontinue": "next", "continue": "-||"}}),
            response(data={"query": {"categorymembers": [{"pageid": 2}]}}),
        ])
        self.assertEqual(len(list(WikipediaClient(http=http).category_members("Category:Fixture"))), 2)
        self.assertEqual(session.request.call_args.kwargs["params"]["cmcontinue"], "next")

    def test_wikipedia_bad_schema(self):
        with self.assertRaises(APIError):
            parse_page({"parse": {"title": "Fixture", "text": "<p>hi</p>"}})
