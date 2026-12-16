"""Build a new private Atlas snapshot without changing the parent or its identity locks."""

from collections import defaultdict, Counter
from pathlib import Path
from urllib.parse import unquote
import re
import json
import subprocess
import unicodedata

from vietmusicgraph.core.io import atomic_json, sha256
from vietmusicgraph.knowledge_graph.snapshot import verify_run, export_run, summarize
from vietmusicgraph.knowledge_graph.schema import relationship_key
from vietmusicgraph.preprocessing.atlas_wiki import profile, base, key, fields
from vietmusicgraph.ingestion.adapters.atlas_catalog import batches, PRIORITY


def plain(s):
    return " ".join(
        re.findall(
            "[a-z0-9]+",
            unicodedata.normalize("NFD", key(s).replace("đ", "d")).encode("ascii", "ignore").decode(),
        )
    )


def matches(titles, text):
    content = " " + plain(text) + " "
    return sorted(
        {
            plain(t)
            for t in titles
            if len(plain(t)) >= 9 and len(plain(t).split()) >= 3 and " " + plain(t) + " " in content
        }
    )


def names(r):
    featured = re.findall(r"\((?:feat\.?|ft\.?)\s+([^()]+)\)", r["trackName"], re.I)
    return [
        (key(n), rel)
        for value, rel in [(r["artistName"], "PERFORMED")] + [(s, "FEATURED_ON") for s in featured]
        for n in re.split(r", | & ", value)
        if n.strip()
    ]


def expand(root, run, save=False):
    if not re.fullmatch(r"vmg-v2-[a-z0-9-]+", run):
        raise ValueError("Invalid V2 run ID")
    path = root / "data/v2"
    parent = root / "data/runs/local-v1.4"
    out = root / "data/runs" / run
    if save and out.exists():
        raise FileExistsError(out)
    identity_path = root / "configs/atlas_identity_links.json"
    identity_links = json.loads(identity_path.read_bytes())
    manifest = verify_run(parent)
    original = json.loads((parent / "preview.json").read_bytes())
    nodes = {n["id"]: dict(n, run_id=run) for n in original["nodes"]}
    edges = {relationship_key(e): dict(e, run_id=run) for e in original["edges"]}
    parent_ids = set(nodes)
    original_apple = sum(bool(n.get("itunes_artist_id")) for n in nodes.values() if n["type"] == "Artist")
    by_title = {}
    by_name = defaultdict(list)
    by_id = {}
    genres = {}
    review = []

    def add(i, kind, name, url, **attrs):
        if i not in nodes:
            nodes[i] = dict(id=i, name=name, type=kind, run_id=run, source_urls=[url], **attrs)
        return nodes[i]

    def link(a, rel, b, url, record, proof, method, weak=False):
        row = dict(
            source=a,
            relation=rel,
            target=b,
            source_url=url,
            source_record=record,
            evidence=proof,
            attribution_method=method,
            run_id=run,
            validation_status="inferred_candidate" if weak else "source_supported_candidate",
            storage_rights="CC-BY-SA_attribution_required" if "vi.wikipedia.org/" in url else "pending",
        )
        edges.setdefault(relationship_key(row), row)

    def genre(n, g, url, rec, proof):
        gid = genres.setdefault(key(g), "genre:" + plain(g).replace(" ", "-"))
        add(gid, "Genre", g, url)
        link(
            n["id"],
            "HAS_GENRE",
            gid,
            url,
            rec,
            proof,
            "wikipedia_genre" if "wikipedia.org" in url else "itunes_primary_genre",
        )

    for n in nodes.values():
        if n["type"] == "Artist":
            by_name[base(n["name"])].append(n)
            if n.get("wikipedia_url"):
                by_title[key(unquote(n["wikipedia_url"].split("/")[-1]).replace("_", " "))] = n
            if n.get("itunes_artist_id"):
                by_id[int(n["itunes_artist_id"])] = n
        if n["type"] == "Genre":
            genres[key(n["name"])] = n["id"]
    groups = list(batches(path))
    depth = {}
    for d in (1, 2):
        if (path / f"wave{d}").exists():
            wave = json.loads((path / f"wave{d}").read_bytes())
            groups.append(wave["results"])
            depth.update(dict.fromkeys(wave["ids"], d))
        elif save:
            raise ValueError("Missing BFS wave")
    reconciliation = set()
    for file in sorted(path.glob("match*")):
        batch = json.loads(file.read_bytes())
        reconciliation.update(batch["ids"])
        groups.append(batch["results"])
    catalog = {r["artistId"]: r for rows in groups for r in rows if r["wrapperType"] == "artist"}
    tracks = {}
    owners = defaultdict(set)
    titles = defaultdict(set)
    for rows in groups:
        owner = None
        for r in rows:
            if r["wrapperType"] == "artist":
                owner = r["artistId"]
            if r.get("kind") != "song" or not owner or not r.get("trackViewUrl"):
                continue
            tid = r["trackId"]
            tracks[tid] = r
            owners[tid].add(owner)
            if r["artistId"] == owner:
                titles[owner].add(r["trackName"].split(" (")[0])
    pages = [p for f in sorted(path.glob("pages*")) for p in json.loads(f.read_bytes())["query"]["pages"]]
    cats = json.loads((path / "all.json").read_bytes())
    if len(pages) != len(cats):
        raise ValueError("Incomplete Wikipedia cache")
    texts = {}
    article_links = Counter()
    article_titles = {s["title"] for s in pages}
    bands = {
        page["title"]: page
        for page in pages
        if any("ban nhạc" in key(c) or "nhóm nhạc" in key(c) for c in cats[str(page["pageid"])])
    }
    page_names = Counter(base(p["title"]) for p in pages)
    old_keys = {plain(k) for k in by_name}
    applied_identity_links = {}
    for p in pages:
        title = p["title"]
        pid = str(p["pageid"])
        categories = cats[pid]
        prop, gs, text = profile(p)
        if (
            title == "Opera Việt Nam"
            or text.lstrip().startswith("#")
            or any("ban nhạc" in key(c) or "nhóm nhạc" in key(c) for c in categories)
            or re.match(r"(?i)^(#|danh sách|nhóm |ban nhạc )", title)
        ):
            review.append([title, "Nhóm hoặc trang chuyển hướng", pid])
            continue
        identity = identity_links.get(pid)
        if identity:
            n = nodes.get(identity["artist_id"])
            if not n or n["type"] != "Artist" or title != identity["wikipedia_title"]:
                raise ValueError(f"Identity link no longer matches Wikipedia page {pid}")
            aliases = n.get("aliases") or []
            if isinstance(aliases, str):
                aliases = aliases.split("|")
            n["aliases"] = list(dict.fromkeys([*aliases, *identity["aliases"]]))
            n["wiki_aliases"] = identity["aliases"]
            applied_identity_links[pid] = identity
        else:
            n = by_title.get(key(title))
        same = by_name[base(title)]
        if not n and not same and plain(base(title)) in old_keys:
            review.append([title, "Gần tên hồ sơ cũ", pid])
            continue
        if not n and same:
            for item in same:
                aid = int(item.get("itunes_artist_id") or 0)
                if (
                    aid
                    and not item.get("wikipedia_url")
                    and len(matches(titles[aid], text)) >= 2
                    and page_names[base(title)] == 1
                ):
                    n = item
                    break
            if not n and any(k["id"] in parent_ids for k in same):
                review.append([title, "Trùng tên với hồ sơ cũ, thiếu đối chứng", pid])
                continue
        url = prop["wiki_revision"]
        if not n:
            role = "songwriter" if all("nhạc sĩ" in key(c) for c in categories) else "performer"
            n = add(
                "wikipedia:artist:vi-" + pid,
                "Artist",
                title,
                url,
                primary_role=role,
                seed_source="wikipedia_category",
                identity_status="wikipedia_page_candidate",
            )
            same.append(n)
        if n.get("itunes_artist_id"):
            n["identity_evidence"] = matches(titles[int(n["itunes_artist_id"])], text)[:5]
        n.update(prop)
        if not n.get("aliases") and title.startswith("Lệ Quyên (ca sĩ, sinh 1981)"):
            n["aliases"] = "Lệ Quyên"
        if url not in n["source_urls"]:
            n["source_urls"].append(url)
        texts[n["id"]] = text
        article_links.update(set(re.findall(r"\[\[([^\]|:#]+)", text)) & article_titles)
        info = fields(text)
        for field in (
            "thành viên của",
            "cựu thành viên của",
            "current member of",
            "past member of",
            "member of",
        ):
            for band in re.findall(r"\[\[([^\]|#]+)", info.get(field, "")):
                if band not in bands:
                    continue
                ref = bands[band]
                gid = "wikipedia:collective:vi-" + str(ref["pageid"])
                add(
                    gid,
                    "Collective",
                    band,
                    url,
                    collective_type="music_group",
                    source_pageid=str(ref["pageid"]),
                )
                link(
                    n["id"],
                    "AFFILIATED_WITH",
                    gid,
                    url,
                    "pageid=" + pid + ";oldid=" + prop["source_revid"],
                    field + " = " + band,
                    "wikipedia_group_infobox",
                )
        for g, proof in gs.items():
            genre(n, g, url, "pageid=" + pid + ";oldid=" + prop["source_revid"], proof)
    accepted = set(PRIORITY)
    alternate = {
        "đen": "đen vâu",
        "suni": "suni hạ linh",
        "phongkhin": "rpt phongkhin",
        "nguyen hai phong": "nguyễn hải phong",
        "richie d. icy": "richie d.icy",
    }
    withheld = {
        "chọn gì? chọn đi!",
        "đêm trắng",
        "liên quân mobile",
        "the fillin",
        "da lab",
        "16 northside",
        "beach party",
        "không gian c?m xúc",
        "suni",
        "phongkhin",
        "emcee l (da lab)",
    }

    connections = defaultdict(set)
    for tid, r in tracks.items():
        credits = dict(names(r))
        for other in owners[tid]:
            if other in by_id or other in accepted:
                if key(catalog[other]["artistName"]) in credits and other != r["artistId"]:
                    connections[r["artistId"]].add(tid)
    for aid in depth:
        if aid not in catalog:
            continue
        name = catalog[aid]["artistName"]
        vietnamese = sum(bool(re.search("[ạ-ỹđăơưêôâ]", t.lower())) for t in titles[aid])
        if (
            len(connections[aid]) >= 2
            and vietnamese >= 3
            and not re.search(
                r"studio|show|rapital|remix|king of rap|spacespeakers|biển của hy vọng|truyền hình|fpt|hy vọng|music|team|band|records|95g|hữu stream",
                name,
                re.I,
            )
        ):
            accepted.add(aid)
    for aid, row in catalog.items():
        name = row["artistName"]
        if aid in by_id:
            n = by_id[aid]
            if aid == 21769:
                continue
            if plain(name) != plain(n["name"]):
                review.append([name, "ID cũ có tên khác trên iTunes", aid])
                continue
        elif aid not in accepted and aid not in depth and aid not in reconciliation:
            continue
        else:
            if key(name) in withheld:
                review.append([name, "Có thể là nhóm, chương trình hoặc bí danh", aid])
                continue
            same = by_name[alternate.get(base(name), base(name))]
            hits = [(v, matches(titles[aid], texts[v["id"]])) for v in same if v["id"] in texts]
            valid = [(v, h) for v, h in hits if len(h) >= 2]
            if len(valid) == 1 and not valid[0][0].get("itunes_artist_id"):
                n, h = valid[0]
                n.update(identity_evidence=h[:5], identity_status="catalog_title_overlap_candidate")
            elif (
                same
                or aid not in accepted
                or (
                    aid not in PRIORITY
                    and any(plain(base(name)) == plain(k) and v for k, v in by_name.items())
                )
            ):
                review.append([name, "Chờ đối chiếu danh tính iTunes", aid])
                continue
            else:
                n = add(
                    "itunes:artist:" + str(aid),
                    "Artist",
                    name,
                    row["artistLinkUrl"],
                    primary_role="performer",
                    seed_source="priority_credit" if aid in PRIORITY else "bfs_credit",
                    identity_status="catalog_candidate",
                    bfs_depth=depth.get(aid, 0),
                )
                if name == "Yello $osa":
                    n["aliases"] = "Yello Sosa|Yello So$a"
                same.append(n)
            n["itunes_artist_id"] = str(aid)
            by_id[aid] = n
        if base(n["name"]) != base(name) and n.get("identity_evidence") and not n.get("aliases"):
            n["aliases"] = name
        if row["artistLinkUrl"] not in n["source_urls"]:
            n["source_urls"].append(row["artistLinkUrl"])
        if row.get("primaryGenreName") and row["primaryGenreName"] not in ["Music", "Vocal"]:
            genre(
                n,
                row["primaryGenreName"],
                row["artistLinkUrl"],
                "artistId=" + str(aid),
                row["primaryGenreName"],
            )
    approved = {
        i: n
        for i, n in by_id.items()
        if i in catalog
        and (n.get("identity_evidence") or plain(catalog[i]["artistName"]) == plain(n["name"].split(" (")[0]))
        and i not in (21769, 271256)
    }
    unresolved = Counter()
    album_counts = defaultdict(set)
    for tid, r in tracks.items():
        credits = dict(names(r))
        matched = []
        for aid in owners[tid]:
            if aid not in approved:
                continue
            name = key(catalog[aid]["artistName"])
            if name in credits:
                matched.append((aid, credits[name]))
        if not matched:
            continue
        for name in credits:
            if name not in {key(catalog[i]["artistName"]) for i, _ in matched}:
                unresolved[name] += 1
        url = r["trackViewUrl"]
        rec = "trackId=" + str(tid)
        song = "itunes:song:" + str(tid)
        add(
            song,
            "Song",
            r["trackName"],
            url,
            title=r["trackName"],
            itunes_track_id=str(tid),
            release_date=r.get("releaseDate", ""),
            duration_ms=r.get("trackTimeMillis", 0),
        )
        for aid, rel in matched:
            artist = approved[aid]["id"]
            if not any(
                (artist, k, song, "") in edges
                for k in ["PERFORMED", "FEATURED_ON", "PRODUCED", "SONGWRITER_OF"]
            ):
                link(
                    artist,
                    rel,
                    song,
                    url,
                    rec + ";artistId=" + str(aid),
                    r["artistName"] + " — " + r["trackName"],
                    "itunes_explicit_credit",
                    weak=aid != r["artistId"],
                )
        if (
            r.get("collectionId")
            and r.get("trackCount", 0) > 1
            and not r.get("collectionName", "").endswith(" - Single")
        ):
            cid = str(r["collectionId"])
            album = "itunes:album:" + cid
            album_counts[album].add(tid)
            add(
                album,
                "Album",
                r["collectionName"],
                r["collectionViewUrl"],
                itunes_collection_id=cid,
                album_type="ep" if r["collectionName"].endswith(" - EP") else "catalog_release",
                declared_track_count=r["trackCount"],
            )
            link(album, "CONTAINS", song, url, rec, "collectionId=" + cid, "itunes_collection_id")
            for aid, rel in matched:
                if aid == r.get("collectionArtistId", r["artistId"]) and key(
                    r.get("collectionArtistName", r["artistName"])
                ) == key(catalog[aid]["artistName"]):
                    link(
                        approved[aid]["id"],
                        "RELEASED",
                        album,
                        url,
                        rec,
                        "collectionId=" + cid + " / " + catalog[aid]["artistName"],
                        "itunes_collection_artist",
                        weak=not r.get("collectionArtistId"),
                    )
    for i, values in album_counts.items():
        if i not in parent_ids:
            nodes[i].update(
                tracklist_returned_count=len(values),
                tracklist_complete=len(values) == nodes[i]["declared_track_count"],
            )
    linked = {e[k] for e in edges.values() for k in ["source", "target"]}
    for i in sorted(set(nodes) - linked - parent_ids):
        review.append([nodes.pop(i)["name"], "Chưa có quan hệ đủ bằng chứng", i])
    for aid in sorted(set(by_id) - set(approved)):
        review.append([by_id[aid]["name"], "Chưa mở rộng danh mục", aid])
    used_groups = {n["name"] for n in nodes.values() if n.get("collective_type") == "music_group"}
    review = [v for v in review if v[0] not in used_groups]
    audit_old = [
        n["name"]
        for n in nodes.values()
        if n["id"] in parent_ids and n["type"] == "Artist" and not n.get("itunes_artist_id")
    ]
    preview = dict(
        run_id=run,
        baseline_run_id=original["run_id"],
        scope=original["scope"],
        nodes=list(nodes.values()),
        edges=list(edges.values()),
    )
    stats = summarize(preview)
    audit = dict(
        old_unmatched=audit_old,
        review=review,
        curated_identity_links=applied_identity_links,
        unresolved_credits=unresolved.most_common(),
        wiki_pages=len(pages),
        links=article_links.most_common(),
        itunes_profiles=len(catalog),
        tracks_seen=len(tracks),
        linked_apple=len(by_id),
        enriched_old=sum(
            bool(nodes[i].get("itunes_artist_id")) for i in parent_ids if nodes[i]["type"] == "Artist"
        )
        - original_apple,
        photos=sum(bool(n.get("wiki_image")) for n in nodes.values()),
        facts=sum(bool(n.get("profile_facts")) for n in nodes.values()),
    )
    if save:
        if not set(PRIORITY).issubset(approved):
            raise ValueError("Priority identity check failed")
        if stats["duplicate_external_id_occurrences"] or stats["isolated_nodes"]:
            raise ValueError("Duplicate IDs or orphans")
        out.mkdir(parents=True)
        audit["inputs"] = {f.name: sha256(f) for f in sorted(path.iterdir()) if f.is_file()}
        audit["parent_manifest"] = manifest
        atomic_json(out / "discovery_audit.json", audit)
        export_run(
            out,
            preview,
            configuration={
                "depth": 2,
                "priority": PRIORITY,
                "parent_hash": sha256(parent / "manifest.json"),
                "workflow_hash": sha256(Path(__file__)),
                "identity_links_sha256": sha256(identity_path),
            },
            sources=[manifest["id"], "vi.wikipedia.org", "itunes.apple.com"],
            code_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            rights="private_mixed_pending",
            lifecycle="private_preview",
        )
        verify_run(out)
    else:
        atomic_json(root / "tmp/audit.json", audit)
        atomic_json(root / "tmp/inspect.json", [n for n in nodes.values() if n["type"] == "Artist"])
    return {**stats, **{k: v for k, v in audit.items() if isinstance(v, int)}}
