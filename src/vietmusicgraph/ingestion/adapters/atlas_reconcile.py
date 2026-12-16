"""Look up co-credited IDs against the Wikipedia and baseline artist index."""

from collections import Counter
from pathlib import Path
import json
import re
import time
from .atlas_catalog import batches, fetch
from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.preprocessing.atlas_wiki import base


def collect(path):
    for _ in range(100):
        if (path / "wave2").exists():
            break
        time.sleep(2)
    want = {
        base(p["title"]) for f in path.glob("pages*") for p in json.loads(f.read_bytes())["query"]["pages"]
    }
    want.update(
        base(n["name"])
        for n in json.loads((path.parent / "runs/local-v1.4/preview.json").read_bytes())["nodes"]
        if n["type"] == "Artist" and not n.get("itunes_artist_id")
    )
    groups = list(batches(path)) + [json.loads((path / f"wave{i}").read_bytes())["results"] for i in [1, 2]]
    known = {r["artistId"] for rows in groups for r in rows if r["wrapperType"] == "artist"}
    extra = Counter(
        r["artistId"]
        for rows in groups
        for r in rows
        if r.get("kind") == "song"
        and r["artistId"] not in known
        and base(re.split(", | & ", r["artistName"])[0]) in want
    )
    ids = [i for i, _ in extra.most_common(210)]
    for start in range(0, len(ids), 10):
        group = ids[start : start + 10]
        try:
            results = fetch(path, dict(id=",".join(map(str, group)), entity="song", country="vn", limit=175))
        except Exception as e:
            print(type(e).__name__, start, flush=True)
            continue
        atomic_json(path / f"match{start}", dict(ids=group, results=results))
        print(
            start,
            len(results),
            [r["artistName"] for r in results if r["wrapperType"] == "artist"],
            flush=True,
        )


if __name__ == "__main__":
    collect(Path("data/v2"))
