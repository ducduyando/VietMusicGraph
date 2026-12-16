"""Stage external extraction benchmark source leads in a private review directory."""

import argparse
from collections import defaultdict
import csv
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.core.tables import write_table


def shingles(text):
    tokens = re.findall(r"\w+", text.casefold())
    return set(zip(tokens, tokens[1:], tokens[2:], tokens[3:], tokens[4:]))


def read_document(url):
    request = Request(url, headers={"User-Agent": "VietMusicGraphResearch/1.0"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=12) as response:
                return response.geturl(), BeautifulSoup(response.read(), "html.parser")
        except (OSError, HTTPException):
            if attempt == 2:
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--leads", type=Path, required=True)
    parser.add_argument("--historical-windows", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    prior = {}
    index = defaultdict(set)
    with args.historical_windows.open(encoding="utf8") as raw:
        for line in raw:
            row = json.loads(line)
            sid = row["chunk_id"]
            prior[sid] = row["document_id"]
            for shingle in shingles(row["text"]):
                index[shingle].add(sid)
    candidates = []
    events = set()
    with args.leads.open(encoding="utf-8-sig", newline="") as handle:
        for lead in csv.DictReader(handle):
            source_id = sha256(lead["url"].encode()).hexdigest()[:16]
            result = {**lead, "source_id": source_id, "state": "pending", "error_type": ""}
            try:
                if lead["event"] in events:
                    raise ValueError("Duplicate event key")
                events.add(lead["event"])
                final_url, material = read_document(lead["url"])
                if urlsplit(final_url).hostname != urlsplit(lead["url"]).hostname:
                    raise ValueError("Unexpected redirect host")
                root = material.select_one("article, .mw-parser-output, main") or material
                paragraphs = [p.get_text(" ", strip=True) for p in root.select("p")]
                paragraphs = [p for p in paragraphs if len(p) >= 45]
                if not paragraphs:
                    raise ValueError("No document body")
                counts = defaultdict(int)
                for shingle in shingles(" ".join(paragraphs)):
                    for sid in index.get(shingle, ()):
                        counts[sid] += 1
                overlap = sorted(counts, key=lambda sid: (-counts[sid], sid))[:3]
                matches = [{"document_id": prior[sid], "fivegram_overlap": counts[sid]} for sid in overlap]
                atomic_json(
                    args.output / f"{source_id}.json",
                    {
                        **lead,
                        "resolved_url": final_url,
                        "paragraphs": paragraphs,
                        "historical_matches": matches,
                    },
                )
                result.update(
                    state="needs_event_review",
                    paragraphs=len(paragraphs),
                    max_historical_fivegram_overlap=max(counts.values(), default=0),
                )
            except (OSError, HTTPException, ValueError) as exc:
                result.update(state="fetch_failed", error_type=type(exc).__name__)
            candidates.append(result)
            print(source_id, result["state"], flush=True)
    write_table(args.output / "review_queue.csv", candidates)


if __name__ == "__main__":
    main()
