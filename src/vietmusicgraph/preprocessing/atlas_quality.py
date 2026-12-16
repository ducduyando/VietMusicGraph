"""Conservative, reversible selection for the private Atlas catalogue."""

from collections import Counter, defaultdict
from copy import deepcopy
import re
import unicodedata

from vietmusicgraph.knowledge_graph.schema import relationship_id, relationship_key


def label(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def collision_key(text):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFD", label(text).replace("đ", "d")))


def names(x):
    value = x.get("aliases", [])
    return [x["name"], *(value.split("|") if isinstance(value, str) else value or [])]


def vietnamese(text):
    # Only positive corroboration, never a nationality classifier.
    return bool(
        re.search(
            r"[ạ-ỹăơưđ]|\b(anh|em|tôi|yêu|không|trong|cho|mình|tình|ngày|khi|con|có|vì|đi)\b", label(text)
        )
    )


def merge_artists(nodes, policy, audit):
    redirects = {}
    seen = set()
    for rule in policy["merges"]:
        ids = rule["ids"]
        if seen.intersection(ids) or len(set(ids)) != len(ids) or len(ids) < 2:
            raise ValueError("Overlapping identity decision")
        seen.update(ids)
        rows = [nodes[i] for i in ids]
        if [x["name"] for x in rows] != rule["names"] or any(x["type"] != "Artist" for x in rows):
            raise ValueError(rule)
        for field in ("itunes_artist_id", "source_pageid", "wikidata_qid"):
            values = {str(x[field]) for x in rows if x.get(field)}
            if len(values) > 1:
                raise ValueError((field, values))
        winner = max(
            rows,
            key=lambda x: (
                bool(x.get("itunes_artist_id")),
                bool(x.get("wiki_revision")),
                len(x.get("profile_facts", [])),
            ),
        )
        aliases = list(dict.fromkeys(s for x in rows for s in names(x) if s and s != winner["name"]))
        for x in rows:
            if x is winner:
                continue
            redirects[x["id"]] = winner["id"]
            for k, v in x.items():
                if k in ("source_urls", "contest_details", "profile_facts"):
                    for entry in v or []:
                        if entry not in winner.setdefault(k, []):
                            winner[k].append(entry)
                elif v and not winner.get(k) and k not in ("aliases", "normalized_name"):
                    winner[k] = v
        preferred = policy.get("display", {}).get(str(winner.get("itunes_artist_id")))
        if preferred and preferred != winner["name"]:
            aliases.append(winner["name"])
            winner["name"] = preferred
        winner["aliases"] = list(dict.fromkeys(s for s in aliases if s != winner["name"]))
        audit["identities"].append({**rule, "canonical": winner["id"]})
    return redirects


def clean(graph, policy, run_id, metadata):
    if graph["run_id"] != policy["parent"]:
        raise ValueError("Unexpected parent snapshot")
    nodes = {x["id"]: deepcopy(x) for x in graph["nodes"]}
    audit = dict(
        identities=[], detached={}, excluded={}, merged={}, collisions=[], removed_edges={}, duplicates=[]
    )
    excluded = audit["excluded"]
    excluded.update(policy["hold"])
    source = defaultdict(list)
    target = defaultdict(list)
    for e in graph["edges"]:
        source[e["source"]].append(e)
        target[e["target"]].append(e)

    def links(i, rel):
        return [e["target"] for e in source[i] if e["relation"] == rel]

    def owners(i, rel):
        return [e["source"] for e in target[i] if e["relation"] == rel]

    def aid(i):
        return str(nodes[i].get("itunes_artist_id") or "")

    untrusted = {i for i in nodes if aid(i) in policy["untrusted"]}
    mixed = {i for i in nodes if aid(i) in policy["mixed"]}
    for i in sorted(untrusted | set(policy["hold"])):
        x = nodes[i]
        if x.get("identity_status") in ("user_confirmed_apple_music_profile", "identity_locked"):
            raise ValueError("Protected identity " + i)
        if i in untrusted:
            audit["detached"][i] = aid(i)
            x.pop("itunes_artist_id", None)
            x.pop("itunes_identity_method", None)
            x["source_urls"] = [url for url in x.get("source_urls", []) if "music.apple.com" not in url]
    redirects = merge_artists(nodes, policy, audit)
    if excluded.keys() & (redirects.keys() | set(redirects.values())):
        raise ValueError("Excluded merge")
    artists = {i for i, x in nodes.items() if x["type"] == "Artist" and i not in excluded}
    albums = {i for i, x in nodes.items() if x["type"] == "Album"}
    songs = {i for i, x in nodes.items() if x["type"] == "Song"}
    stages = {i for i in albums if links(i, "STAGE_OF")}
    show_tracks = {t for i in stages for t in links(i, "CONTAINS")}

    def meta(i):
        return metadata.get(str(nodes[i].get("itunes_track_id")), {})

    def participants(i):
        return {
            e["source"]
            for e in target[i]
            if e["source"] in artists and e["relation"] in ("PERFORMED", "PRODUCED", "FEATURED_ON")
        }

    bad_script = re.compile(r"[\u0400-\u06ff\u0900-\u0eff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")

    def local(i):
        s = nodes[i]["name"]
        return vietnamese(s) or meta(i).get("primaryGenreName") in ("V-Pop", "Vietnamese Pop")

    # A foreign catalogue cannot be rescued merely by an album or a parsed guest name.
    accepted_albums = set(stages)
    for i in sorted(albums - stages):
        roots = set(owners(i, "RELEASED")) & artists - untrusted
        tracks = links(i, "CONTAINS")
        hits = sum(local(t) for t in tracks)
        if roots and (
            roots - mixed or hits >= max(1, len(tracks) * 0.35) or i in policy.get("allow_albums", [])
        ):
            accepted_albums.add(i)
    banned = set(policy.get("exclude_albums", []))
    accepted_albums -= banned
    banned_tracks = {t for i in banned for t in links(i, "CONTAINS")}
    trusted_album = {t for i in accepted_albums for t in links(i, "CONTAINS")}

    def segment(i):
        x = nodes[i]
        if not x.get("itunes_track_id"):
            return "stage"
        if i in show_tracks and participants(i):
            return "stage"
        main = {e["source"] for e in target[i] if e["relation"] in ("PERFORMED", "PRODUCED")}
        usable = main & artists - untrusted
        if i in banned_tracks and i not in trusted_album:
            return "uncertain"
        if not main and i in trusted_album and local(i):
            return "album"
        if not usable:
            return "no_owner"
        if bad_script.search(x["name"]) and not vietnamese(x["name"]):
            return "script"
        genre = meta(i).get("primaryGenreName", "")
        if not local(i) and re.search(
            "Latin|Brazil|Spanish|Urbano|Indones|Polish|Russian|Turk|J-Pop|Mandopop", genre
        ):
            return "uncertain"
        if usable - mixed:
            return "normal"
        if local(i) or i in trusted_album or participants(i) - mixed - untrusted:
            return "corroborated"
        return "uncertain"

    reasons = {
        "no_owner": "Không có nghệ sĩ chính đủ bằng chứng",
        "script": "Cần xác minh bản thu đa ngôn ngữ",
        "uncertain": "Chưa tách được danh mục đồng danh",
    }
    for i in sorted(songs):
        status = segment(i)
        if status in reasons:
            excluded[i] = reasons[status]
    excluded.update(policy.get("exclude_tracks", {}))
    for i in sorted(albums):
        kept = [t for t in links(i, "CONTAINS") if t not in excluded]
        if (
            i not in accepted_albums
            and i not in banned
            and not owners(i, "RELEASED")
            and kept
            and (vietnamese(nodes[i]["name"]) or any(local(t) for t in kept))
        ):
            accepted_albums.add(i)
        if i not in accepted_albums or not kept:
            excluded[i] = "Album không có nguồn phát hành hoặc track đủ tin cậy"
    # Reconcile only exact recordings, or the same contestant, title and competition.
    candidates = defaultdict(list)
    perfs = defaultdict(list)

    def performers(i):
        return tuple(
            sorted(
                {
                    redirects.get(j, j)
                    for j in owners(i, "PERFORMED")
                    if j in artists and (j not in untrusted or i in show_tracks)
                }
            )
        )

    for i in sorted(songs - excluded.keys()):
        x = nodes[i]
        people = performers(i)
        if not people:
            continue
        title = label(x["name"])
        contests = {s for alb in owners(i, "CONTAINS") for s in links(alb, "STAGE_OF")}
        if i in show_tracks:
            for season in contests:
                for person in people:
                    perfs[person, title, season].append(i)
        if not x.get("itunes_track_id"):
            continue
        duration = meta(i).get("trackTimeMillis") or x.get("duration_ms")
        if duration and int(duration) > 30000:
            artist = meta(i).get("artistName")
            external = meta(i).get("artistId")
            identity = (str(external), label(artist)) if artist and external else people
            candidates[identity, title, int(duration), label(meta(i).get("trackExplicitness") or "")].append(
                i
            )

    def combine(old, new, why):
        redirects[old] = new
        audit["duplicates"].append([old, new, why])
        row = nodes[new]
        row["source_urls"] = list(
            dict.fromkeys(row.get("source_urls", []) + nodes[old].get("source_urls", []))
        )

    for items in candidates.values():
        if len(items) < 2:
            continue
        winner = max(items, key=lambda i: (i in show_tracks, i in trusted_album, len(target[i])))
        for old in items:
            if old == winner:
                continue
            if set(owners(old, "CONTAINS")) & set(owners(winner, "CONTAINS")):
                continue
            if old in show_tracks or winner in show_tracks:
                continue
            combine(old, winner, "Cùng nghệ sĩ, tiêu đề, thời lượng và nhãn nội dung")
    for i in sorted(songs - excluded.keys()):
        if not i.startswith("contest:performance:"):
            continue
        for j in owners(i, "PERFORMED"):
            for show in links(j, "CONTESTANT_IN"):
                if not any(
                    d["season"] == nodes[show]["name"] and d["url"] in nodes[i]["source_urls"]
                    for d in nodes[j].get("contest_details", [])
                ):
                    continue
                matches = perfs[redirects.get(j, j), label(nodes[i]["name"]), show]
                if len(matches) == 1 and i not in redirects:
                    combine(i, matches[0], "Cùng thí sinh, tiết mục và mùa")
    # Only collapse complete editions with the very same canonical recordings.
    releases = {}
    for i in sorted(albums - excluded.keys() - stages):
        tracks = frozenset(redirects.get(j, j) for j in links(i, "CONTAINS") if j not in excluded)
        artist_ids = frozenset(redirects.get(j, j) for j in owners(i, "RELEASED") if j in artists)
        if not artist_ids or not tracks or len(tracks) != int(nodes[i].get("declared_track_count") or 0):
            continue
        signature = (artist_ids, label(nodes[i]["name"]), tracks)
        if signature in releases:
            combine(i, releases[signature], "Cùng nghệ sĩ, tiêu đề và toàn bộ bản thu")
        else:
            releases[signature] = i
    audit["merged"] = redirects
    edges = {}
    for original in graph["edges"]:
        s, t = original["source"], original["target"]
        rel = original["relation"]
        if s in excluded or t in excluded:
            continue
        if (
            s in untrusted
            and rel in ("PERFORMED", "FEATURED_ON", "PRODUCED", "RELEASED", "HAS_GENRE")
            and t not in show_tracks
            and nodes[t].get("version") != "competition_performance"
        ):
            audit["removed_edges"][relationship_id(original)] = "Danh mục không đáng tin"
            continue
        e = {**original, "source": redirects.get(s, s), "target": redirects.get(t, t), "run_id": run_id}
        if e["source"] == e["target"]:
            continue
        e["edge_id"] = relationship_id(e)
        k = relationship_key(e)
        if rel == "PERFORMED" and e["target"] in show_tracks:
            # The scoped Wikipedia row and the Apple credit describe the same recording.
            k = k[:3]
            if k in edges:
                if "music.apple.com" in e["source_url"] and "music.apple.com" not in edges[k]["source_url"]:
                    e, edges[k] = edges[k], e
                audit["removed_edges"][e["edge_id"]] = "Trùng credit tiết mục"
                continue
        if k in edges:
            audit["removed_edges"][relationship_id(original)] = "Trùng liên kết sau khi gộp hồ sơ"
        if k not in edges or (
            e["validation_status"] == "source_supported_candidate"
            and edges[k]["validation_status"] == "inferred_candidate"
        ):
            edges[k] = e
    incident = set()
    counts = Counter()
    for e in edges.values():
        incident.update([e["source"], e["target"]])
        if e["relation"] == "CONTAINS":
            counts[e["source"]] += 1
    for i, x in nodes.items():
        if i not in incident and i not in redirects:
            excluded.setdefault(i, "Không còn liên kết")
        if i in incident and x["type"] == "Album" and x.get("declared_track_count"):
            x.update(
                tracklist_returned_count=counts[i],
                tracklist_complete=counts[i] == int(x["declared_track_count"]),
            )
        x["run_id"] = run_id
    groups = defaultdict(list)
    for i in sorted(artists & incident):
        groups[collision_key(nodes[i]["name"])].append(i)
    for ids in groups.values():
        if len(ids) < 2:
            continue
        audit["collisions"].append(ids)
        for i in ids:
            x = nodes[i]
            if x.get("wiki_revision") or not x.get("contest_details"):
                continue
            seasons = list(dict.fromkeys(d["season"] for d in x["contest_details"]))
            x["aliases"] = list(dict.fromkeys(filter(None, names(x))))
            x["name"] += " · " + ", ".join(seasons)
    return dict(
        graph,
        run_id=run_id,
        baseline_run_id=graph["run_id"],
        nodes=[x for i, x in nodes.items() if i in incident],
        edges=list(edges.values()),
    ), audit
