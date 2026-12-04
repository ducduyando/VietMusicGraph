"""Wikidata + Vietnamese Wikipedia identity and explicit relation adapter."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from .extraction import extract_wikipedia
from .http import APIError, HTTPClient
from .models import Edge
from .wikipedia import WikipediaClient

WD_API = "https://www.wikidata.org/w/api.php"


class WikipediaWikidataAdapter:
    def __init__(self, *, http=None, user_agent=None, cache_dir=None, max_requests=100):
        self.http = http or HTTPClient()
        self.wikipedia = WikipediaClient(http=self.http, user_agent=user_agent, cache_dir=cache_dir)
        self.user_agent = self.wikipedia.user_agent
        self.wikidata_cache_dir = Path(cache_dir) / "wikidata" if cache_dir else None
        self.requests, self.max_requests = 0, max_requests
        self.wikidata_requests = 0
        self.wikipedia_requests = 0
        self.wikidata_cache_hits = 0

    def _wd(self, params):
        params = {"format": "json", "maxlag": 5, **params}
        path = None
        if self.wikidata_cache_dir:
            key = hashlib.sha256(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            path = self.wikidata_cache_dir / f"{key}.json"
            if path.exists() and time.time() - path.stat().st_mtime < 86400:
                try:
                    cached = json.loads(path.read_text(encoding="utf-8"))
                    data = cached["response"]
                    if isinstance(data, dict) and "error" not in data:
                        self.wikidata_cache_hits += 1
                        return data
                except (ValueError, KeyError, OSError):
                    pass
        if self.requests >= self.max_requests:
            raise APIError("pilot_request_budget_exhausted")
        self.requests += 1
        self.wikidata_requests += 1
        for attempt in range(self.http.retries + 1):
            data = self.http.json("GET", WD_API, params=params, headers={"User-Agent": self.user_agent})
            if "error" not in data:
                if path:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    temp = path.with_suffix(".tmp")
                    temp.write_text(json.dumps({"retrieved_at": time.time(), "license": "CC0",
                                                "response": data}, ensure_ascii=False), encoding="utf-8")
                    temp.replace(path)
                return data
            code = data["error"].get("code", "api_error")
            if code not in {"maxlag", "ratelimited"} or attempt == self.http.retries:
                raise APIError("wikidata_" + str(code))
            self.http.sleep(min(self.http.max_wait, 2 ** attempt))

    def search_identities(self, name, *, max_items=5, language="vi"):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Wikidata search requires a non-empty term")
        name = name.strip()
        if language not in {"vi", "en"}:
            raise ValueError("Unsupported identity search language")
        data = self._wd({"action": "wbsearchentities", "search": name, "language": language, "uselang": language, "limit": min(50, max_items)})
        if not isinstance(data.get("search"), list):
            raise APIError("wikidata_search_schema_error")
        return [{"id": r["id"], "name": r.get("label", ""), "description": r.get("description", ""), "source_system": "wikidata",
                 "source_url": f"https://www.wikidata.org/wiki/{r['id']}"} for r in data["search"][:max_items]]

    def search_artist(self, name, aliases=()):
        candidates = {}
        queries = list(dict.fromkeys(q.strip() for q in [name, *aliases] if isinstance(q, str) and q.strip()))[:3]
        for query in queries:
            for candidate in self.search_identities(query):
                candidates[candidate["id"]] = candidate
        return list(candidates.values())

    def get_wikidata_entity(self, qid):
        return self.entity(qid)

    def get_wikipedia_page(self, title):
        return self.wikipedia_page(title)

    def extract_structured_relationships(self, entity, registry, graph, policy):
        return self.extract_statements(entity, registry, graph, policy)

    def extract_referenced_facts(self, page, registry, graph, policy):
        # Only explicit supported tables/infoboxes; return reference URLs for audit.
        # Presence of a reference link never creates an additional fact by itself.
        return self.extract_page(page, registry, graph, policy)

    def entity(self, qid):
        if not re.fullmatch(r"Q[1-9][0-9]*", qid):
            raise ValueError("Invalid QID")
        data = self._wd({"action": "wbgetentities", "ids": qid, "props": "info|labels|descriptions|aliases|claims|sitelinks", "languages": "vi|en"})
        entity = data.get("entities", {}).get(qid)
        if not entity or "missing" in entity or not isinstance(entity.get("claims"), dict) or not entity.get("lastrevid"):
            raise APIError("wikidata_entity_schema_error")
        return entity

    def entities(self, qids):
        """Fetch up to 50 Wikidata items per request for bounded discovery."""
        ids = list(dict.fromkeys(qids))
        if not ids:
            return {}
        if len(ids) > 50 or any(not re.fullmatch(r"Q[1-9][0-9]*", qid) for qid in ids):
            raise ValueError("Expected at most 50 valid QIDs")
        data = self._wd({"action": "wbgetentities", "ids": "|".join(ids),
                         "props": "info|labels|claims", "languages": "vi|en"})
        entities = data.get("entities")
        if not isinstance(entities, dict):
            raise APIError("wikidata_entities_schema_error")
        return {qid: entity for qid, entity in entities.items()
                if qid in ids and "missing" not in entity and isinstance(entity.get("claims"), dict)}

    def aliases(self, qid):
        entity = self.entity(qid)
        return [a["value"] for values in entity.get("aliases", {}).values() for a in values]

    def wikipedia_candidates(self, title):
        self._budget()
        return [candidate for candidate in self.wikipedia.identity_candidate(title) if not candidate.get("missing")]

    def wikipedia_page(self, title):
        self._budget()
        return self.wikipedia.page(title)

    def _budget(self):
        if self.requests >= self.max_requests:
            raise APIError("pilot_request_budget_exhausted")
        self.requests += 1
        self.wikipedia_requests += 1

    def referenced_urls(self, html):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        # Return source links for review; do not automatically scrape external sites.
        return sorted({a["href"] for a in soup.select(".references a.external[href]") if a["href"].startswith("https://")})

    def extract_page(self, page, registry, graph, policy):
        policy.require("wikipedia", "kg_storage")
        subject = registry.by_external("wikipedia:vi", str(page.pageid))
        if subject and subject.node_type == "Event" and not subject.properties.get("event_performance_confirmed"):
            return {"status": "completed_performance_needs_review", "edges_added": 0, "external_reference_urls": self.referenced_urls(page.html)}
        previous = set(graph.edges)
        result = extract_wikipedia(page, registry, graph)
        now = datetime.now(timezone.utc).isoformat()
        for edge_id in set(graph.edges) - previous:
            edge = graph.edges[edge_id]
            edge.confidence, edge.validation_status, edge.storage_rights = 0.95, "rule_accepted", "permitted"
            edge.provenance = [{"source_system": "wikipedia", "source_url": edge.source_url, "source_record": edge.source_record,
                                "retrieved_at": now, "usage_basis": policy.sources["wikipedia"]["basis"],
                                "license": policy.sources["wikipedia"]["license"], "rule": "explicit_table_or_infobox_v1"}]
        return {**result, "external_reference_urls": self.referenced_urls(page.html)}

    def extract_statements(self, entity, registry, graph, policy):
        policy.require("wikidata", "kg_storage")
        subject = registry.by_external("wikidata", entity["id"])
        if subject is None or subject.node_type != "Artist" or subject.properties.get("verification_status") != "human_verified":
            return {"status": "unverified_subject", "accepted": 0}
        before = len(graph.edges)
        for prop in ["P463", "P264"]:
            for statement in entity.get("claims", {}).get(prop, []):
                if statement.get("rank") == "deprecated" or not statement.get("references"):
                    continue
                snak = statement.get("mainsnak", {})
                if snak.get("snaktype") != "value":
                    continue
                target_id = snak.get("datavalue", {}).get("value", {}).get("id")
                collective = registry.by_external("wikidata", target_id)
                if not collective or collective.node_type != "Collective" or collective.properties.get("verification_status") != "human_verified":
                    continue
                if not statement.get("id"):
                    continue
                url = f"https://www.wikidata.org/w/index.php?title={entity['id']}&oldid={entity['lastrevid']}"
                record = statement["id"]
                graph.add_node(subject)
                graph.add_node(collective)
                edge = Edge(subject.id, collective.id, "AFFILIATED_WITH", url, "wikidata",
                            f"Explicit {prop} statement targets verified Collective {target_id}", record,
                            confidence=0.95, validation_status="rule_accepted", storage_rights="permitted",
                            provenance=[{"source_system": "wikidata", "source_url": url, "source_record": record,
                                         "retrieved_at": datetime.now(timezone.utc).isoformat(), "usage_basis": policy.sources["wikidata"]["basis"],
                                         "license": "CC0", "references": statement["references"], "qualifiers": statement.get("qualifiers", {})}])
                graph.add_edge(edge)
        return {"status": "parsed", "accepted": len(graph.edges) - before}
