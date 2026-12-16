"""Fetch a fresh, private working cache. Do not mix revisions from different runs."""

from pathlib import Path
from urllib.parse import urlencode
from hashlib import sha256
import subprocess
import time
import json
from vietmusicgraph.core.io import atomic_json
from .atlas_catalog import fetch, PRIORITY, crawl
from .atlas_reconcile import collect


def wiki(path, **params):
    request = urlencode(dict(action="query", format="json", formatversion=2, **params))
    cache = path / ("wiki-" + sha256(request.encode()).hexdigest())
    if not cache.exists():
        time.sleep(1)
        raw = subprocess.check_output(
            [
                "curl",
                "-fsSL",
                "--max-time",
                "45",
                "-A",
                "VietMusicGraph/0.2 (https://github.com/ducduyando/VietMusicGraph)",
                "https://vi.wikipedia.org/w/api.php?" + request,
            ]
        )
        data = json.loads(raw)
        if "query" not in data:
            raise ValueError("Wikipedia returned no query data")
        atomic_json(cache, data)
    return json.loads(cache.read_bytes())


def refresh(root):
    path = root / "data/v2"
    path.mkdir(exist_ok=True)
    if (path / "test").exists():
        raise FileExistsError("Preserve the original cache. Use a fresh checkout.")
    ids = {}
    for cat in json.loads((root / "configs/atlas_categories.json").read_bytes()):
        more = {}
        while True:
            data = wiki(
                path, list="categorymembers", cmnamespace=0, cmtitle="Thể loại:" + cat, cmlimit=500, **more
            )
            for item in data["query"]["categorymembers"]:
                ids.setdefault(str(item["pageid"]), []).append(cat)
            more = data.get("continue")
            if not more:
                break
    atomic_json(path / "all.json", ids)
    for i in range(0, len(ids), 30):
        data = wiki(
            path,
            pageids="|".join(list(ids)[i : i + 30]),
            prop="revisions|pageimages",
            rvprop="ids|content",
            rvslots="main",
            piprop="thumbnail",
            pithumbsize=600,
            pilicense="free",
            pilimit=50,
        )
        atomic_json(path / f"pages{i}", data)
    nodes = json.loads((root / "data/runs/local-v1.4/preview.json").read_bytes())["nodes"]
    candidates = PRIORITY + [1540957714, 1540722835, 1775017498, 1519711897, 1442189372, 1279681660]
    candidates += list(
        dict.fromkeys(
            int(n["itunes_artist_id"]) for n in nodes if n["type"] == "Artist" and n.get("itunes_artist_id")
        )
    )
    for i in range(0, len(candidates), 6):
        results = fetch(
            path, dict(id=",".join(map(str, candidates[i : i + 6])), country="vn", limit=150, entity="song")
        )
        atomic_json(path / f"tracks{i}", dict(results=results))
    crawl(path)
    collect(path)


if __name__ == "__main__":
    refresh(Path.cwd())
