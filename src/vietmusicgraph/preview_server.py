"""Local, ephemeral catalog graph. Never exports iTunes payloads into the KG."""
import csv
import hashlib
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import time
from urllib.parse import urlencode, urlparse
import uuid

from .models import NODE_TYPES, SCHEMA
from .usage import UsagePolicy
from .catalog_rules import release_kind, featured_names, unique_seed_match
from .normalize import match_key


class PreviewUnavailable(ValueError):
    pass


def cached_lookup(cache_dir, checkpoint, source_id, entity=None, *, now=None, limit=50):
    """Replay only completed requests belonging to this run; never call an API."""
    params = {"country": "VN", "limit": limit, "id": str(source_id)}
    if entity:
        params["entity"] = entity
    key = hashlib.sha256(json.dumps(["/lookup", params], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    receipt = checkpoint.get("tasks", {}).get(key, {})
    if receipt.get("status") != "completed":
        raise PreviewUnavailable("Lookup was not completed in this run; run a fresh pilot first")
    path = Path(cache_dir) / (key + ".json")
    if not path.exists():
        raise PreviewUnavailable("Discovery cache is missing; run a fresh pilot first")
    record = json.loads(path.read_text())
    expiry = min(record["expires_at"], receipt["expires_at"])
    if expiry <= (time.time() if now is None else now):
        raise PreviewUnavailable("Discovery cache expired; run a fresh pilot first")
    return record["results"], expiry, "https://itunes.apple.com/lookup?" + urlencode(params)


def cached_search(cache_dir, checkpoint, name, *, now=None, limit=50):
    params = {"country": "VN", "limit": limit, "term": name, "media": "music", "entity": "musicArtist"}
    key = hashlib.sha256(json.dumps(["/search", params], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    receipt = checkpoint.get("tasks", {}).get(key, {})
    if receipt.get("status") != "completed":
        raise PreviewUnavailable("Artist search was not completed in this run")
    path = Path(cache_dir) / (key + ".json")
    if not path.exists():
        raise PreviewUnavailable("Artist discovery cache is missing")
    record = json.loads(path.read_text())
    expiry = min(record["expires_at"], receipt["expires_at"])
    if expiry <= (time.time() if now is None else now):
        raise PreviewUnavailable("Artist discovery cache expired")
    return record["results"], expiry, "https://itunes.apple.com/search?" + urlencode(params)


def build_preview(root, run_dir, artist_id, *, now=None, unreviewed_seed=None):
    root, run_dir = Path(root), Path(run_dir)
    policy = UsagePolicy.load(root / "config/source_rights.yaml")
    policy.require("itunes", "catalog_memory")
    # A preview must never silently relax the production rights or review gates.
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    if manifest.get("pipeline") != "itunes_wikipedia_wikidata" or manifest.get("mode") != "live":
        raise PreviewUnavailable("Preview requires an actual live iTunes pilot")
    with (root / "config/identity_mappings.csv").open(newline="") as file:
        reviewed = any(r["source_system"] == "itunes" and r["source_id"] == str(artist_id)
                       and r["verification_status"] == "verified" and r.get("reviewed_by") and r.get("evidence_url")
                       for r in csv.DictReader(file))
    if not reviewed and unreviewed_seed is None:
        raise PreviewUnavailable("Choose a profile with an explicit reviewed identity mapping")
    checkpoint = json.loads((run_dir / "checkpoint.json").read_text())
    if not reviewed:
        candidates, _, _ = cached_search(root / "data/discovery/itunes", checkpoint, unreviewed_seed["name"], now=now)
        with (root / "config/identity_mappings.csv").open(newline="") as file:
            rejected = {r["source_id"] for r in csv.DictReader(file) if r["entity_id"] == unreviewed_seed["entity_id"]
                        and r["source_system"] == "itunes" and r["verification_status"] == "rejected"}
        first = next((str(r["artistId"]) for r in candidates if r.get("artistId") and str(r["artistId"]) not in rejected), None)
        if first != str(artist_id):
            raise PreviewUnavailable("Unreviewed profile must be the first candidate from this seed's completed search")
    with (root / "config/artists.csv").open(newline="") as file:
        seeds = list(csv.DictReader(file))
    nodes, edges, expiries, feature_review = {}, {}, [], []

    def lookup(source_id, entity=None):
        records, expiry, url = cached_lookup(root / "data/discovery/itunes", checkpoint, source_id, entity, now=now)
        expiries.append(expiry)
        return records, url

    def node(kind, source_id, name, url):
        key = "itunes:" + kind.lower() + ":" + str(source_id)
        nodes.setdefault(key, {"id": key, "type": kind, "name": name or str(source_id), "source_url": url,
                               "source_system": "itunes", "validation_status": "catalog_candidate"})
        return key

    def edge(source, target, relation, url, evidence):
        if (nodes[source]["type"], nodes[target]["type"]) != SCHEMA[relation]:
            raise ValueError("Invalid preview relationship direction")
        key = (source, relation, target)
        edges.setdefault(key, {"source": source, "target": target, "relation": relation, "source_url": url,
                               "source_system": "itunes", "source_record": evidence, "evidence": evidence,
                               "validation_status": "catalog_candidate", "storage_rights": "pending"})

    identity, identity_url = lookup(artist_id)
    profiles = [r for r in identity if r.get("wrapperType") == "artist" and str(r.get("artistId")) == str(artist_id)]
    if len(profiles) != 1:
        raise PreviewUnavailable("Artist lookup does not confirm the selected source ID")
    artist = node("Artist", artist_id, profiles[0].get("artistName"), identity_url)
    nodes[artist]["validation_status"] = "identity_user_confirmed_catalog_storage_pending" if reviewed else "first_result_identity_unreviewed"
    selected_name = profiles[0].get("artistName", "")

    def songs(records, url):
        for r in records:
            if r.get("wrapperType") == "track" and r.get("kind") == "song" and r.get("trackId"):
                song = node("Song", r["trackId"], r.get("trackName"), url)
                if str(r.get("artistId")) == str(artist_id):
                    edge(artist, song, "PERFORMED", url,
                         f"trackId={r['trackId']}; explicit track artistId={artist_id}")
                for name in featured_names(r.get("trackName")):
                    seed = unique_seed_match(name, seeds)
                    if not seed:
                        feature_review.append({"track_id": str(r["trackId"]), "name": name,
                                               "source_url": url, "reason": "no_unique_seed_identity"})
                        continue
                    if match_key(name) == match_key(selected_name):
                        continue
                    featured = seed.get("entity_id") or "vmg:artist:" + seed["local_id"]
                    nodes.setdefault(featured, {"id": featured, "type": "Artist", "name": seed["name"],
                                               "source_url": url, "source_system": "custom",
                                               "validation_status": "title_feat_candidate_identity_unverified"})
                    edge(featured, song, "FEATURED_ON", url,
                         f"trackId={r['trackId']}; track title explicitly contains (feat./ft. {name}); identity only a unique seed-name candidate")
                    feature_review.append({"track_id": str(r["trackId"]), "name": name,
                                           "source_url": url, "reason": "unique_seed_candidate_needs_review"})

    def albums(records, url, *, force_multi=False):
        for r in records:
            if r.get("wrapperType") == "collection" and r.get("collectionId"):
                if not force_multi and release_kind(r) != "multi_track":
                    continue
                album = node("Album", r["collectionId"], r.get("collectionName"), url)
                if str(r.get("artistId")) == str(artist_id):
                    edge(artist, album, "RELEASED", url,
                         f"collectionId={r['collectionId']}; explicit artistId={artist_id}")

    records, url = lookup(artist_id, "song")
    songs(records, url)
    album_records, url = lookup(artist_id, "album")
    albums(album_records, url)
    # Same bounded two tracklists as the pilot; no new requests or catalog expansion.
    collections = [r for r in album_records if r.get("wrapperType") == "collection" and release_kind(r) == "multi_track"][:2]
    for album_record in collections:
        cid = str(album_record["collectionId"])
        records, url = lookup(cid, "song")
        parents = [r for r in records if r.get("wrapperType") == "collection" and str(r.get("collectionId")) == cid]
        if len(parents) != 1:
            raise PreviewUnavailable("Tracklist parent does not match the requested collection ID")
        tracks = [r for r in records if str(r.get("collectionId")) == cid]
        if release_kind(parents[0], tracks) != "multi_track":
            songs(tracks, url)
            continue
        albums(parents, url, force_multi=True)
        songs(tracks, url)
        for r in tracks:
            if r.get("wrapperType") == "track" and r.get("kind") == "song" and r.get("trackId"):
                edge("itunes:album:" + cid, "itunes:song:" + str(r["trackId"]), "CONTAINS", url,
                     f"collectionId={cid}; trackId={r['trackId']}; matching tracklist parent")
    touching = {e[k] for e in edges.values() for k in ("source", "target")}
    metrics = {"total_nodes": len(nodes), "total_edges": len(edges), "connected_nodes": len(touching),
               "nodes_by_type": {t: sum(n["type"] == t for n in nodes.values()) for t in NODE_TYPES},
               "edges_by_relation": {r: sum(e["relation"] == r for e in edges.values()) for r in SCHEMA},
               "live_api_calls": 0, "neo4j_imported": False, "manual_precision": None}
    return {"mode": "temporary_catalog_preview", "run_id": run_dir.name, "expires_at": min(expiries),
            "kg_storage_permitted": policy.permitted("itunes", "kg_storage"), "metrics": metrics,
            "feature_review_candidates": list({(r["track_id"],r["name"]):r for r in feature_review}.values()),
            "nodes": list(nodes.values()), "edges": list(edges.values())}


def build_pilot_preview(root, run_dir, *, now=None):
    """Combine selected seed profiles; keep first-result identities unreviewed."""
    root, run_dir = Path(root), Path(run_dir)
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    selected = set(manifest.get("selected_local_ids", []))
    with (root / "config/artists.csv").open(newline="") as file:
        seeds = [r for r in csv.DictReader(file) if r["local_id"] in selected]
    with (root / "config/identity_mappings.csv").open(newline="") as file:
        reviewed_rows = list(csv.DictReader(file))
    checkpoint = json.loads((run_dir / "checkpoint.json").read_text())
    parts, failures, seed_to_source, used_profiles = [], [], {}, set()
    for seed in seeds:
        reviewed_ids = [r["source_id"] for r in reviewed_rows if r["entity_id"] == seed["entity_id"]
                        and r["source_system"] == "itunes" and r["verification_status"] == "verified"]
        rejected_ids = {r["source_id"] for r in reviewed_rows if r["entity_id"] == seed["entity_id"]
                        and r["source_system"] == "itunes" and r["verification_status"] == "rejected"}
        try:
            if reviewed_ids:
                artist_id = reviewed_ids[0]
            else:
                candidates, _, _ = cached_search(root / "data/discovery/itunes", checkpoint, seed["name"], now=now)
                artist_id = next((str(r["artistId"]) for r in candidates if r.get("artistId") and str(r["artistId"]) not in rejected_ids), None)
            if not artist_id:
                raise PreviewUnavailable("No selectable artist profile")
            if artist_id in used_profiles:
                raise PreviewUnavailable("Source profile selected by another seed; identity review required")
            part = build_preview(root, run_dir, artist_id, now=now, unreviewed_seed=None if reviewed_ids else seed)
            parts.append(part)
            seed_to_source[seed["entity_id"]] = "itunes:artist:" + artist_id
            used_profiles.add(artist_id)
        except (PreviewUnavailable, FileNotFoundError, KeyError) as exc:
            failures.append({"local_id": seed["local_id"], "reason": str(exc)})
    if not parts:
        raise PreviewUnavailable("No selected seed has complete, unexpired catalog lookups")
    nodes = {}
    edges = {}
    reviews = {}
    for part in parts:
        for n in part["nodes"]:
            nodes.setdefault(n["id"], n)
        for e in part["edges"]:
            e = dict(e)
            e["source"] = seed_to_source.get(e["source"], e["source"])
            edges.setdefault((e["source"], e["relation"], e["target"]), e)
        for review in part["feature_review_candidates"]:
            reviews[(review["track_id"], review["name"])] = review
    # Seed-only featured placeholders were replaced by their selected catalog profile.
    for seed_id in seed_to_source:
        nodes.pop(seed_id, None)
    touching = {e[k] for e in edges.values() for k in ("source", "target")}
    metrics = {"total_nodes": len(nodes), "total_edges": len(edges), "connected_nodes": len(touching),
               "nodes_by_type": {t: sum(n["type"] == t for n in nodes.values()) for t in NODE_TYPES},
               "edges_by_relation": {r: sum(e["relation"] == r for e in edges.values()) for r in SCHEMA},
               "live_api_calls": 0, "neo4j_imported": False, "manual_precision": None,
               "selected_seed_count": len(selected), "completed_seed_profiles": len(parts), "seed_failures": failures}
    return {"mode": "temporary_catalog_preview", "scope": "selected_pilot_seeds", "run_id": run_dir.name,
            "expires_at": min(p["expires_at"] for p in parts), "kg_storage_permitted": parts[0]["kg_storage_permitted"],
            "metrics": metrics, "feature_review_candidates": list(reviews.values()),
            "nodes": list(nodes.values()), "edges": list(edges.values())}


def serve(root, run_dir, artist_id, port=8765):
    root = Path(root)
    initial = build_preview(root, run_dir, artist_id)  # fail before claiming a running graph
    html = (Path(__file__).parent / "preview.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if self.headers.get("Host") not in allowed or self.headers.get("Origin") not in (None, *["http://" + h for h in allowed]):
                self.send_error(403)
                return
            route = urlparse(self.path).path
            status, content_type = 200, "application/json; charset=utf-8"
            if route == "/":
                payload, content_type = html, "text/html; charset=utf-8"
            elif route == "/graph":
                try:
                    payload = json.dumps(build_preview(root, run_dir, artist_id), ensure_ascii=False).encode()
                except (PreviewUnavailable, FileNotFoundError) as exc:
                    status, payload = 410, json.dumps({"error": str(exc)}).encode()
            else:
                self.send_error(404)
                return
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store, max-age=0")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass  # no catalog payloads, identifiers or query strings in HTTP logs

    server = HTTPServer(("127.0.0.1", port), Handler)
    print(json.dumps({"url": f"http://127.0.0.1:{port}", "mode": initial["mode"],
                      "expires_at": initial["expires_at"], **initial["metrics"]}), flush=True)
    initial.clear()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def write_temporary_snapshot(root, run_dir, artist_id):
    """Same discovery-cache TTL; not a permanent KG export or public artifact."""
    root = Path(root)
    policy = UsagePolicy.load(root / "config/source_rights.yaml")
    policy.require("itunes", "temporary_cache")
    from .itunes import ITunesAdapter
    ITunesAdapter(cache_dir=root / "data/discovery/itunes", policy=policy).purge_expired()
    graph = build_preview(root, run_dir, artist_id)
    template = (Path(__file__).parent / "preview.html").read_text()
    data = json.dumps(graph, ensure_ascii=False).replace("<", "\\u003c")
    html = template.replace("<script>\n'use strict';", '<script id="snapshot-data" type="application/json">' + data + "</script>\n<script>\n'use strict';")
    cache = root / "data/discovery/itunes"
    stem = "graph-" + uuid.uuid4().hex + ".preview"
    path = cache / (stem + ".html")
    receipt = cache / (stem + ".json")
    receipt.write_text(json.dumps({"expires_at": graph["expires_at"], "usage": "temporary_local_graph_preview_not_verified_KG", "results": []}))
    path.write_text(html, encoding="utf-8")
    return path, graph
