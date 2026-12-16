"""Exercise the real local Neo4j-backed browser and chatbot."""

import argparse
import json
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import expect, sync_playwright


def run(url, receipt):
    scoped = json.loads(receipt.read_bytes())
    expected = scoped["readback"]
    with sync_playwright() as playwright, playwright.chromium.launch(channel="chrome") as browser:
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        expect.set_options(timeout=45000)
        page.goto(url)
        defaults = page.request.get(f"{url}/api/v1/graph/defaults").json()
        params = {"snapshot": "neo4j_primary"}
        if defaults["snapshot"] != params["snapshot"]:
            page.locator("#scope-control summary").click()
            page.locator("#scope-form select[name=snapshot]").select_option(params["snapshot"])
            page.locator("#scope-form button[type=submit]").click()
        expect(page.locator("#scope-label")).to_have_text("Neo4j cục bộ")
        expect(page.locator(".spotlight .sleeves a").first).to_be_visible()
        statistics = page.request.get(f"{url}/api/v1/graph/statistics", params=params).json()
        assert statistics["snapshot"] == "neo4j_primary"
        assert statistics["snapshot_id"] == scoped["scope"]
        assert (statistics["nodes"], statistics["relationships"]) == (expected["nodes"], expected["edges"])
        if defaults["snapshot"] == "neo4j_primary":
            implicit = page.request.get(f"{url}/api/v1/graph/statistics").json()
            assert implicit["snapshot_id"] == scoped["scope"]
        assert page.request.get(f"{url}/api/v1/graph/nodes/unknown", params=params).status == 404
        page.locator("#search-open").click()
        page.locator("#search-field").fill("Negav")
        expect(page.get_by_role("button", name="Negav", exact=False).last).to_be_visible()
        page.locator("#search-dialog button[type=submit]").click()
        page.locator('[data-tab="artist"]').click()
        expect(page.locator(".graph-frame canvas").first).to_be_visible()
        page.locator('[data-tab="graph"]').click()
        expect(page.locator("#sky canvas").first).to_be_visible()
        artist = page.request.get(f"{url}/api/v1/artists", params={**params, "q": "Negav", "limit": 1}).json()[0]
        page.evaluate("(id) => {location.hash = '#graph/' + id;}", quote(artist["id"], safe=""))
        expect(page.locator(".graph-note").first).to_contain_text("Neo4j cục bộ")
        page.locator('[data-tab="atlas"]').click()
        expect(page.locator("#ranks .rank-row").first).to_be_visible()
        page.locator('[data-tab="ask"]').click()
        examples = page.request.get(f"{url}/api/v1/chat/examples", params=params).json()
        question = next(item for item in examples if item.startswith("Đường đi "))
        page.locator("#question").fill(question)
        with page.expect_response(lambda response: "/chat/query" in response.url, timeout=150000) as answer:
            page.locator(".chat-composer button[type=submit]").click()
        response = answer.value
        assert response.ok, response.status
        result = response.json()
        assert result["snapshot_id"] == scoped["scope"] and not result["abstained"]
        assert result["execution_mode"] == "slm_verified_verbalization"
        assert result["sources"] and result["paths"]
        endpoints = result["paths"][0]["entity_ids"]
        path = page.request.get(
            f"{url}/api/v1/graph/path",
            params={**params, "source": endpoints[0], "target": endpoints[-1], "max_hops": 6},
        ).json()
        assert path["found"] and path["hops"] >= 2 and path["data_source"] == "neo4j"
        page.get_by_role("button", name="Xem căn cứ").click()
        expect(page.locator(".chat-proof a[href^='https:']").first).to_be_visible()
        assert not errors, errors
    model = result.get("model")
    return {
        "status": "pass",
        "snapshot": "neo4j_primary",
        "scope": scoped["scope"],
        "nodes": expected["nodes"],
        "relationships": expected["edges"],
        "relation_types": expected["relation_types"],
        "live_cypher_path_hops": path["hops"],
        "chat_mode": result["execution_mode"],
        "chat_sources": len(result["sources"]),
        "chat_model": model.get("model") if isinstance(model, dict) else model,
        "chat_provider": result.get("llm_provider") or "local_model",
        "router_fallback_reason": result.get("fallback_reason"),
        "checks": [
            "dashboard",
            "search",
            "artist",
            "explorer",
            "pagerank",
            "live_path",
            "graphqa",
            "source_links",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8050")
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.url.rstrip("/"), args.receipt)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
