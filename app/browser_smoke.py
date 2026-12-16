"""Exercise the built Vietnamese Music Atlas against the local graph API."""

import argparse
import json
import re
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import expect, sync_playwright


def select_expanded(page):
    if page.locator("#scope-form select[name=snapshot]").input_value() == "expanded_research":
        return
    page.locator("#scope-control summary").click()
    page.locator("#scope-form select[name=snapshot]").select_option("expanded_research")
    expect(page.locator("#scope-form select[name=projection]")).to_have_value("music_credit")
    page.locator("#scope-form button[type=submit]").click()
    expect(page.locator("#scope-label")).to_contain_text("Đồ thị mở rộng")
    expect(page.locator(".spotlight .sleeves a").first).to_be_visible()


def smoke(url, output, channel=None, research=False):
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright, playwright.chromium.launch(channel=channel) as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        expect.set_options(timeout=40000 if research else 5000)
        errors, api_errors, console_errors, network_failures = [], [], [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "response",
            lambda response: (
                api_errors.append([response.status, response.url.split("?")[0]])
                if response.url.startswith(f"{url}/api/v1/")
                and response.status >= 400
                and not response.url.split("?")[0].endswith("/portrait")
                else None
            ),
        )
        page.on(
            "console",
            lambda message: console_errors.append(message.text) if message.type == "error" else None,
        )
        page.on(
            "requestfailed",
            lambda request: network_failures.append(
                {
                    "resource": request.resource_type,
                    "local": request.url.startswith(url),
                    "reason": request.failure,
                }
            ),
        )
        page.goto(url, wait_until="domcontentloaded")
        expect(page.get_by_role("heading", level=1)).to_have_text(re.compile("Bản đồ.*nhạc Việt", re.S))
        expect(page.locator(".hero .primary")).to_be_visible()
        health = page.request.get(f"{url}/api/v1/health")
        assert health.ok and health.json()["read_only"]
        assert health.json()["snapshots"]["knowledge_graph"] == health.json()["official_snapshot_id"]
        expect(page.locator(".spotlight .sleeves a").first).to_be_visible()
        snapshot = "knowledge_graph"
        if research:
            snapshot = "expanded_research"
            select_expanded(page)
            overview = page.request.get(f"{url}/api/v1/graph/statistics", params={"snapshot": snapshot}).json()
            assert (overview["nodes"], overview["semantic_relationships"]) == (36797, 54191)
        else:
            if page.locator("#scope-form select[name=snapshot]").input_value() != snapshot:
                page.locator("#scope-control summary").click()
                page.locator("#scope-form select[name=snapshot]").select_option(snapshot)
                page.locator("#scope-form button[type=submit]").click()
            expect(page.locator("#scope-label")).to_have_text("Knowledge Graph")
            overview = page.request.get(f"{url}/api/v1/graph/statistics", params={"snapshot": snapshot}).json()
            assert (overview["nodes"], overview["semantic_relationships"]) == (5771, 5424)
        page.locator(".spotlight img").last.scroll_into_view_if_needed(timeout=5000)
        page.wait_for_function(
            "Array.from(document.querySelectorAll('img[data-portrait]')).every(image => image.complete)",
            timeout=15000,
        )
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=output / "discover.png", full_page=True)

        page.locator("#search-open").click()
        expect(page.locator("#search-dialog")).to_be_visible()
        page.locator("#search-field").fill("tlinh")
        expect(page.get_by_role("button", name=re.compile("tlinh", re.I)).last).to_be_visible()
        page.locator("#search-dialog button[type=submit]").click()

        page.locator(".spotlight a").filter(has_text="tlinh").first.click()
        expect(page.get_by_role("heading", level=1)).to_have_text(re.compile("tlinh", re.I))
        expect(page.locator(".graph-frame canvas").first).to_be_visible()

        page.locator('[data-tab="graph"]').click()
        expect(page.locator("#sky canvas").first).to_be_visible()
        artist = page.request.get(
            f"{url}/api/v1/artists", params={"q": "tlinh", "snapshot": snapshot, "limit": 1}
        ).json()[0]
        page.evaluate("(id) => {location.hash = '#graph/' + id;}", quote(artist["id"], safe=""))
        expect(page.get_by_role("heading", name="Bằng chứng")).to_be_visible()
        page.locator(".graph-access summary").first.click()
        page.locator('.graph-access [data-kind="node"]').first.click()
        expect(page.locator(".inspector")).to_contain_text(re.compile("tlinh|Ngu\u1ed3n", re.I))
        page.locator('.graph-access [data-kind="edge"]').first.click()
        expect(page.locator(".inspector a[href^='https:']").first).to_be_visible()
        page.locator('[data-tab="atlas"]').click()
        expect(page.get_by_role("heading", name="So sánh mạng")).to_be_visible()
        expanded = page.request.get(f"{url}/api/v1/analytics/atlas-experiment")
        assert expanded.ok and expanded.json()["scope"] == "research_aggregates"
        expect(page.get_by_role("heading", name="Đồ thị mở rộng")).to_be_visible()
        expect(page.get_by_text("Cạnh ứng viên (strict)", exact=False)).to_be_visible()
        expect(page.locator("#ranks .rank-row").first).to_be_visible()
        page.locator("#metric").select_option("core")
        with page.expect_response(lambda r: "/analytics/rankings?" in r.url and "min_core=2" in r.url):
            page.locator("#floor").fill("2")
            page.locator("#floor").press("Tab")
        expect(page.locator("#ranks .rank-row").first).to_be_visible()
        page.locator("#groups [data-community]").first.click()
        expect(page.locator("#community-focus canvas").first).to_be_visible()
        page.locator('[data-tab="ask"]').click()
        expect(page.get_by_role("heading", level=1)).to_be_visible()
        examples = page.request.get(f"{url}/api/v1/chat/examples", params={"snapshot": snapshot}).json()
        question = next(item for item in examples if item.startswith("Đường đi "))
        page.locator("#question").fill(question)

        with page.expect_response(lambda r: "/chat/query?" in r.url, timeout=150_000) as answer:
            page.locator(".chat-composer button[type=submit]").click()
        response = answer.value
        assert response.ok, response.status
        result = response.json()
        assert result["snapshot"] == snapshot and result["snapshot_id"] == overview["snapshot_id"]
        assert not result["abstained"] and result["sources"]
        hops = max(len(item["relationship_ids"]) for item in result["paths"])
        assert hops >= 2, hops
        endpoints = result["paths"][0]["entity_ids"]
        path = page.request.get(
            f"{url}/api/v1/graph/path",
            params={"source": endpoints[0], "target": endpoints[-1], "max_hops": 4, "snapshot": snapshot},
        )
        assert path.ok and path.json()["found"] and len(path.json()["edges"]) >= 2
        page.get_by_role("button", name="Xem căn cứ").click()
        expect(page.locator(".chat-proof a[href^='https:']").first).to_be_visible()
        expect(page.locator(".chat-proof canvas").first).to_be_visible()

        mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        mobile.on("pageerror", lambda error: errors.append(str(error)))
        mobile.goto(url, wait_until="domcontentloaded")
        expect(mobile.locator(".hero .primary")).to_be_visible()
        if research:
            select_expanded(mobile)
        assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        mobile.screenshot(path=output / "discover-mobile.png", full_page=True)
        assert not errors, errors
        assert not api_errors, api_errors
        assert not console_errors, console_errors
    report = {
        "status": "pass",
        "checks": [
            "overview",
            "search",
            "artist",
            "graph_evidence",
            "pagerank",
            "core",
            "communities",
            "expanded_aggregates",
            "chat",
            "mobile",
        ],
        "snapshot_counts": {"nodes": overview["nodes"], "semantic_edges": overview["semantic_relationships"]},
        "mode": snapshot,
        "chat_mode": result.get("execution_mode"),
        "chat_fallback": result.get("fallback_reason"),
        "chat_sources": len(result["sources"]),
        "chat_hops": hops,
        "page_errors": errors,
        "unexpected_api_errors": api_errors,
        "console_error_count": len(console_errors),
        "network_failures": network_failures,
        "chat_generation_status": result.get("generation_status"),
        "chat_model": (result.get("model") or {}).get("model"),
    }
    (output / "browser_smoke.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=Path("results/application"))
    parser.add_argument("--channel", choices=("chrome", "msedge"))
    parser.add_argument("--research", action="store_true")
    args = parser.parse_args()
    print(json.dumps(smoke(args.url.rstrip("/"), args.output, args.channel, args.research)))
