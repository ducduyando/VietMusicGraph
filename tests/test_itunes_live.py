import os
from pathlib import Path
import unittest
from vietmusicgraph.itunes import ITunesAdapter
from vietmusicgraph.usage import UsagePolicy


@unittest.skipUnless(os.getenv("VMG_LIVE_INTEGRATION")=="1","opt-in live iTunes integration")
class ITunesLiveTests(unittest.TestCase):
    def test_public_search_response_schema(self):
        root=Path(__file__).resolve().parents[1]
        policy=UsagePolicy.load(root/"config/source_rights.yaml")
        records=ITunesAdapter(policy=policy,retries=0,timeout=8).search_artist("Wxrdie")
        self.assertIsInstance(records,list)
        # A successful response does not auto-verify any identity.
