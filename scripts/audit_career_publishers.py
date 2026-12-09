"""Record access observations for the publishers in the URL registry."""

from argparse import ArgumentParser
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import requests
import yaml

from vietmusicgraph.core.io import atomic_json, read_json


def audit(registry, policies, output):
    counts = Counter(row["publisher"] for row in read_json(registry))
    config = yaml.safe_load(policies.read_text(encoding="utf-8"))["publishers"]
    result = []
    with requests.Session() as session:
        session.headers["User-Agent"] = "VietMusicGraph/0.2 (https://github.com/ducduyando/VietMusicGraph)"
        for host, n in sorted(counts.items()):
            entry = config.get(host, {})
            url = entry.get("policy_url")
            observations = {}
            for key, endpoint in (("robots", f"https://{host}/robots.txt"), ("policy", url)):
                if not endpoint or urlsplit(endpoint).scheme != "https":
                    observations[key] = "unconfigured"
                    continue
                try:
                    with session.get(
                        endpoint, timeout=(5, 12), allow_redirects=False, stream=True
                    ) as response:
                        observations[key] = f"http_{response.status_code}"
                except requests.RequestException as error:
                    observations[key] = type(error).__name__
            result.append(
                {
                    "publisher": host,
                    "discovered_urls": n,
                    "configured_access": entry.get("access", "metadata_only"),
                    "policy_url": url,
                    **observations,
                    "article_body_permission": "not_established",
                }
            )
    output.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(
        output,
        {"observed_at": datetime.now(UTC).isoformat(), "publishers": result, "article_bodies_downloaded": 0},
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path)
    parser.add_argument("policies", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    audit(options.registry, options.policies, options.output)
