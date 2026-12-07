"""Opt-in live integration, not part of offline success claims."""

import os
import unittest

from vietmusicgraph.ingestion.adapters.wikipedia import WikipediaClient
from vietmusicgraph.ingestion.http import HTTPClient


@unittest.skipUnless(
    os.getenv("VMG_LIVE_INTEGRATION") == "1",
    "live integration requires permitted network; set VMG_LIVE_INTEGRATION=1",
)
class LiveIntegrationTests(unittest.TestCase):
    def test_mediawiki_identity_response_schema(self):
        client = WikipediaClient(http=HTTPClient(timeout=10, retries=0))
        candidates = client.identity_candidate("Mỹ Tâm")
        self.assertEqual(len(candidates), 1)
        self.assertIsInstance(candidates[0]["pageid"], int)
        self.assertFalse(candidates[0]["missing"])
        self.assertFalse(candidates[0]["disambiguation"])
        # This checks API schema only; it does not human-verify artist identity.
