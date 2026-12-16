"""Bounded offline-first discovery. Cache keys include the complete query."""

from collections import Counter
from pathlib import Path
from urllib.parse import urlencode
import json
import time
import subprocess
import hashlib
import re

from vietmusicgraph.core.io import atomic_json

PRIORITY = [
    1552465365,
    1765990194,
    1478286668,
    327206911,
    1505536487,
    320647796,
    320530720,
    315099435,
    1516256580,
    1761168302,
]
BLOCK = re.compile(
    r"say hi|chông gai|rap viet|rap việt|various artists|gala nhạc|hòa âm ánh sáng|chương trình|trung tâm|team |record[s]?\b|entertainment|showbiz|music group|the voice|the masked|chị đẹp",
    re.I,
)


def batches(path):
    for file in sorted(path.glob("tracks*")):
        yield json.loads(file.read_bytes())["results"]


def candidates(rows, known):
    counts = Counter()
    for r in {r["trackId"]: r for r in rows if r.get("kind") == "song"}.values():
        name = re.split(", | & ", r["artistName"])[0]
        if r["artistId"] not in known and not BLOCK.search(name):
            counts[r["artistId"]] += 1
    return [k for k, n in counts.most_common() if n >= 2]


def fetch(path, params, endpoint="lookup"):
    url = "https://itunes.apple.com/" + endpoint + "?" + urlencode(params)
    f = path / ("cache-" + hashlib.sha256(url.encode()).hexdigest())
    if not f.exists():
        time.sleep(4.2)
        raw = subprocess.check_output(["curl", "-fsSL", "--max-time", "40", url])
        data = json.loads(raw)
        if "results" not in data:
            raise ValueError("Invalid response")
        atomic_json(f, dict(url=url, results=data["results"]))
    return json.loads(f.read_bytes())["results"]


def crawl(path):
    original = list(batches(path))
    known = {r["artistId"] for rows in original for r in rows if r["wrapperType"] == "artist"}
    rows = [r for group in original for r in group if r.get("artistId") != 271256]
    for depth, cap in [(1, 108), (2, 48)]:
        ids = candidates(rows, known)[:cap]
        rows = []
        for i in range(0, len(ids), 6):
            group = ids[i : i + 6]
            data = fetch(path, dict(id=",".join(map(str, group)), entity="song", country="vn", limit=150))
            rows.extend(data)
            print(
                depth,
                i,
                len(data),
                [r["artistName"] for r in data if r["wrapperType"] == "artist"],
                flush=True,
            )
        known.update(ids)
        atomic_json(path / f"wave{depth}", dict(ids=ids, results=rows))


if __name__ == "__main__":
    crawl(Path("data/v2"))
