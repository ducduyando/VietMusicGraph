"""Search anchored MusicBrainz recording credits for explicit paired vocals."""

from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from time import sleep

from vietmusicgraph.core.io import atomic_json, read_json
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.ingestion.http import APIError, HTTPClient
from vietmusicgraph.workflows.research_inputs import read_jsonl

AGENT = "VietMusicGraph/0.2 (https://github.com/ducduyando/VietMusicGraph)"
ROOT = "https://musicbrainz.org/ws/2/recording"


def scan(folder, output):
    identities = {
        row["mbid"]: row["artist_id"] for row in read_jsonl(folder / "musicbrainz_identities.jsonl")
    }
    client = HTTPClient(request_budget=95, timeout=10, retries=1, before_request=lambda: sleep(1.1))
    status, eligible, pairs = Counter(), {}, []

    def request(key, endpoint, parameters):
        path = output / "metadata_cache" / f"{key}.json"
        if path.is_file():
            return read_json(path)
        data = client.json(
            "GET", endpoint, params={"fmt": "json", **parameters}, headers={"User-Agent": AGENT}
        )
        atomic_json(path, data)
        return data

    for mbid in sorted(identities):
        try:
            data = request(f"artist-{mbid}", ROOT, {"artist": mbid, "inc": "artist-credits", "limit": 50})
        except APIError as error:
            status[error.category] += 1
            continue
        status["artists_browsed"] += 1
        for recording in data.get("recordings", []):
            co_credits = {credit.get("artist", {}).get("id") for credit in recording.get("artist-credit", [])}
            anchored = identities.keys() & co_credits
            if len(anchored) >= 2:
                eligible[recording["id"]] = anchored
    for mid, anchored in eligible.items():
        try:
            data = request(f"recording-{mid}", f"{ROOT}/{mid}", {"inc": "artist-rels"})
        except APIError as error:
            status[error.category] += 1
            continue
        performers = {
            item.get("artist", {}).get("id")
            for item in data.get("relations", [])
            if item.get("type") == "vocal" and item.get("target-type") == "artist"
        } & anchored
        if len(performers) >= 2:
            pairs.append(
                {
                    "recording_id": mid,
                    "artist_ids": sorted(identities[mbid] for mbid in performers),
                    "source_url": f"https://musicbrainz.org/recording/{mid}",
                    "status": "source_supported_vocal_candidate",
                }
            )
    jsonl(output / "paired_vocal_candidates.jsonl", pairs)
    summary = {
        "anchored_artists": len(identities),
        "co_credit_recordings": len(eligible),
        "paired_vocal_recordings": len(pairs),
        "requests": client.stats,
        "statuses": dict(status),
    }
    atomic_json(output / "summary.json", summary)
    return summary


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("structured", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(scan(args.structured, args.output))
