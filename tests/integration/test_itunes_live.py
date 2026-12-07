import os
import unittest
from pathlib import Path

from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.ingestion.adapters.itunes import ITunesAdapter


@unittest.skipUnless(os.getenv("VMG_LIVE_INTEGRATION") == "1", "opt-in live iTunes integration")
class ITunesLiveTests(unittest.TestCase):
    def test_public_search_response_schema(self):
        root = Path(__file__).resolve().parents[2]
        policy = UsagePolicy.load(root / "configs/source_rights.yaml")
        records = ITunesAdapter(policy=policy, retries=0, timeout=8).search_artist("Wxrdie")
        self.assertIsInstance(records, list)
        # A successful response does not auto-verify any identity.
