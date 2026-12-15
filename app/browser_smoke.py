"""Exercise the built Vietnamese Music Atlas against the local graph API."""

import argparse
import json
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def smoke(url, output):
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url, wait_until="domcontentloaded")
        expect(page.get_by_role("heading", level=1)).to_have_text(re.compile("Bản đồ.*nhạc Việt", re.S))
        expect(page.locator(".hero .primary")).to_be_visible()
        health = page.request.get(f"{url}/api/v1/health")
        assert health.ok and health.json()["read_only"]
        page.screenshot(path=output / "discover.png", full_page=True)

        page.locator("#search-open").click()
        expect(page.locator("#search-dialog")).to_be_visible()
        page.locator("#search-field").fill("tlinh")
        expect(page.get_by_role("button", name=re.compile("tlinh", re.I)).last).to_be_visible()
        page.locator("#search-dialog button[type=submit]").click()

        page.get_by_role("link", name=re.compile("Khám phá tlinh")).click()
        expect(page.get_by_role("heading", level=1)).to_have_text(re.compile("tlinh", re.I))
        expect(page.locator(".graph-frame canvas").first).to_be_visible()

        page.locator('[data-tab="graph"]').click()
        expect(page.get_by_role("heading", name="Bằng chứng")).to_be_visible()
        page.locator('[data-tab="atlas"]').click()
        expect(page.get_by_role("heading", name="G0 và G2")).to_be_visible()
        page.locator('[data-tab="ask"]').click()
        expect(page.get_by_role("heading", level=1)).to_be_visible()

        mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        mobile.on("pageerror", lambda error: errors.append(str(error)))
        mobile.goto(url, wait_until="domcontentloaded")
        expect(mobile.locator(".hero .primary")).to_be_visible()
        assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        mobile.screenshot(path=output / "discover-mobile.png", full_page=True)
        assert not errors, errors
    report = {"status": "pass", "checks": ["discover", "search", "artist", "graph", "atlas", "ask", "mobile"]}
    (output / "browser_smoke.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=Path("results/application"))
    args = parser.parse_args()
    print(json.dumps(smoke(args.url.rstrip("/"), args.output)))
