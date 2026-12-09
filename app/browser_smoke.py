"""Exercise the built application against verified local graph artefacts."""

import argparse
import json
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import expect, sync_playwright


def smoke(url, output):
    output.mkdir(parents=True, exist_ok=True)
    passed = []
    with sync_playwright() as playwright:
        with playwright.chromium.launch(headless=True) as browser:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(10000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            expect(page.get_by_role("heading", name="Tổng quan mạng", exact=True)).to_be_visible()
            expect(page.locator(".overview-grid .graph-canvas").first.locator("canvas").first).to_be_visible()
            expect(page.get_by_role("heading", name="So sánh snapshot G0 và G2")).to_be_visible()
            expect(page.get_by_role("cell", name="Erdős–Rényi")).to_be_visible()
            expect(page.get_by_role("cell", name="Giữ nguyên bậc")).to_be_visible()
            health = page.request.get(url + "/api/v1/health").json()
            assert health["status"] == "ok" and health["read_only"]
            overview = page.request.get(url + "/api/v1/analytics/overview").json()
            assert overview["available"] and overview["graph"]["semantic_relationships"] > 0
            assert len(overview["preview"]["edges"]) > 0
            lead = overview["rankings"][0]
            ranking = page.request.get(url + "/api/v1/analytics/rankings?metric=pagerank").json()
            assert ranking["artists"][0]["id"] == lead["id"]
            page.screenshot(path=output / "overview.png", full_page=True)
            snapshots = page.get_by_role("combobox", name="Snapshot")
            snapshots.select_option("G2")
            expect(page.locator(".scope-description")).to_contain_text(health["snapshots"]["G2"])
            strict = page.get_by_role("combobox", name="Bằng chứng")
            strict.select_option("strict")
            expect(page.get_by_text("Chỉ giữ quan hệ có nguồn hoặc đã xác minh")).to_be_visible()
            g2 = page.request.get(url + "/api/v1/graph/statistics?snapshot=G2&policy=working").json()
            strict_g0 = page.request.get(url + "/api/v1/graph/statistics?snapshot=G0&policy=strict").json()
            strict_g2 = page.request.get(url + "/api/v1/graph/statistics?snapshot=G2&policy=strict").json()
            assert 0 < strict_g2["policy_relationships"] < g2["policy_relationships"]
            snapshots.select_option("G0")
            strict.select_option("working")
            passed.append("health_overview_pagerank_small_world_and_snapshot_policies")

            page.get_by_role("navigation").get_by_role("button", name="Artist 360°").click()
            search = page.get_by_role("searchbox", name="Tìm nghệ sĩ")
            search.fill(lead["name"])
            page.locator(".search-result").filter(has_text=lead["name"]).first.click()
            expect(page.locator(".artist-banner h2")).to_have_text(lead["name"])
            expect(page.get_by_role("heading", name="Mạng cộng tác cá nhân")).to_be_visible()
            page.screenshot(path=output / "artist.png", full_page=True)
            search.fill("Ứng viên thử nghiệm không tồn tại zz879")
            expect(page.get_by_text("Chưa tìm thấy thực thể phù hợp.")).to_be_visible()
            missing = page.request.get(url + "/api/v1/artists/artist%3Azz879")
            assert missing.status == 404
            passed.append("artist_search_profile_and_network")
            passed.append("missing_artist_and_empty_search")

            page.get_by_role("button", name="Khám phá nút").click()
            expect(page.get_by_role("heading", name="Đồ thị tri thức", exact=True)).to_be_visible()
            expect(page.locator(".graph-canvas canvas").first).to_be_visible()
            neighborhood_url = url + "/api/v1/graph/neighborhood"
            neighbor = page.request.get(neighborhood_url, params={"id": lead["id"], "limit": 90}).json()
            relation = neighbor["edges"][0]["relation"]
            relation_filter = page.get_by_role("combobox", name="Quan hệ")
            with page.expect_response(
                lambda r: "/graph/neighborhood" in r.url and "relation=" in r.url
            ) as reply:
                relation_filter.select_option(relation)
            filtered = reply.value.json()
            assert filtered["edges"] and all(edge["relation"] == relation for edge in filtered["edges"])
            relation_filter.select_option("")
            with page.expect_response(
                lambda r: "/graph/neighborhood" in r.url and "hops=2" in r.url
            ) as reply:
                page.get_by_role("combobox", name="Số bước").select_option("2")
            assert reply.value.ok
            network = page.request.get(url + f"/api/v1/artists/{quote(lead['id'], safe='')}/network").json()
            target = next(
                partner["partner"]
                for partner in network["partners"]
                if page.request.get(
                    url + "/api/v1/graph/path",
                    params={
                        "source": lead["id"],
                        "target": partner["partner"]["id"],
                        "max_hops": 2,
                    },
                ).json()["hops"]
                == 2
            )
            page.get_by_role("searchbox", name="Tìm nút đích để xem đường đi").fill(target["name"])
            with page.expect_response(lambda r: "/graph/path?" in r.url) as reply:
                page.locator(".search-result").get_by_text(target["name"], exact=True).first.click()
            path = reply.value.json()
            assert path["found"] and path["hops"] == 2 and all(edge["evidence"] for edge in path["edges"])
            expect(page.get_by_text(f"Đường đi tới {target['name']} · 2 bước", exact=True)).to_be_visible()
            page.get_by_text("Danh sách nút và cạnh", exact=True).click()
            expect(page.locator(".graph-access button").first).to_be_visible()
            page.locator(".graph-access button").nth(len(path["nodes"])).click()
            expect(page.locator(".evidence-list li").first).to_be_visible()
            page.screenshot(path=output / "explorer.png", full_page=True)
            passed.append("graph_explorer_relationship_filter_expansion_and_two_hop_evidence")

            page.get_by_role("navigation").get_by_role("button", name="Cộng đồng", exact=True).click()
            expect(page.get_by_role("heading", name="Thành viên và lõi")).to_be_visible()
            expect(page.get_by_role("heading", name="Cầu nối")).to_be_visible()
            page.locator(".community-list button").nth(1).click()
            expect(page.get_by_role("heading", name="Thành viên và lõi")).to_be_visible()
            page.screenshot(path=output / "community.png", full_page=True)
            passed.append("communities_core_and_bridges")

            page.get_by_role("navigation").get_by_role("button", name="Trợ lý GraphRAG").click()
            expect(page.get_by_role("heading", name="Đặt câu hỏi từ đồ thị")).to_be_visible()
            examples = page.request.get(url + "/api/v1/chat/examples").json()
            assert examples
            page.get_by_role("button", name=examples[0], exact=True).click()
            expect(page.get_by_role("heading", name="Kết quả truy xuất")).to_be_visible(timeout=20000)
            expect(page.get_by_role("heading", name="Bằng chứng và nguồn")).to_be_visible()
            expect(page.get_by_role("heading", name="Đường đi và đồ thị truy xuất")).to_be_visible()
            assert page.locator(".source-list a").count() > 0
            page.locator(".facts details summary").first.click()
            expect(page.locator(".facts .evidence-list li p").first).to_be_visible()
            page.screenshot(path=output / "assistant.png", full_page=True)
            producer = next(example for example in examples if "nhà sản xuất chung" in example)
            producer_answer = page.request.post(
                url + "/api/v1/chat/query", data={"question": producer}
            ).json()
            assert not producer_answer["abstained"] and producer_answer["intent"] == "shared_producers"
            assert all(len(path["relationship_ids"]) == 4 for path in producer_answer["paths"])
            community_question = next(example for example in examples if "thuộc cộng đồng nào" in example)
            community_answer = page.request.post(
                url + "/api/v1/chat/query", data={"question": community_question}
            ).json()
            assert not community_answer["abstained"] and community_answer["network_metrics"]
            assert community_answer["sources"][0]["artifact"] == "artist_metrics.json"
            for example, intent in [("So sánh PageRank", "pagerank_comparison"), ("lõi mạng", "core")]:
                question = next(example_query for example_query in examples if example in example_query)
                result = page.request.post(url + "/api/v1/chat/query", data={"question": question}).json()
                assert not result["abstained"], result["abstention_reason"]
                assert result["intent"] == intent and result["network_metrics"]["results"]
            page.get_by_role("button", name="lõi mạng").click()
            expect(page.get_by_role("heading", name="Chỉ số mạng liên quan")).to_be_visible()
            expect(page.get_by_role("columnheader", name="Số lõi k")).to_be_visible()
            page.get_by_label("Câu hỏi bằng tiếng Việt").fill(
                "Hôm nay giá vé máy bay ở sao Hỏa là bao nhiêu?"
            )
            page.get_by_role("button", name="Truy xuất").click()
            expect(page.get_by_role("heading", name="Chưa đủ bằng chứng")).to_be_visible(timeout=20000)
            passed.append("assistant_citations_four_hop_producer_analytics_and_abstention")

            blocked = page.request.post(
                url + "/api/v1/chat/query",
                data={"question": examples[0]},
                headers={"Origin": "https://example.invalid"},
            )
            assert blocked.status == 403
            profile = page.request.get(url + "/api/v1/artists/" + quote(lead["id"], safe=""))
            assert profile.ok and profile.json()["artist"]["id"] == lead["id"]
            passed.append("api_contract_and_cross_origin_guard")

            mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
            mobile.on("pageerror", lambda error: errors.append(str(error)))
            mobile.goto(url, wait_until="networkidle")
            expect(mobile.get_by_role("heading", name="Tổng quan mạng", exact=True)).to_be_visible()
            expect(mobile.locator(".graph-canvas canvas").first).to_be_visible()
            assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            mobile.screenshot(path=output / "mobile.png", full_page=True)
            for label, heading in [
                ("Artist 360°", "Artist 360°"),
                ("Đồ thị tri thức", "Đồ thị tri thức"),
                ("Cộng đồng", "Cộng đồng nghệ sĩ"),
                ("Trợ lý GraphRAG", "Trợ lý GraphRAG"),
            ]:
                mobile.get_by_role("navigation").get_by_role("button", name=label, exact=True).click()
                expect(mobile.locator("h1")).to_have_text(heading)
                mobile.wait_for_load_state("networkidle")
                assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), label
            passed.append("mobile_width_and_canvas")
            assert not errors, errors
    report = {
        "checks": passed,
        "desktop": [1440, 1000],
        "mobile": [390, 844],
        "browser": "Chromium",
        "snapshots": health["snapshots"],
        "g0_working_relationships": overview["graph"]["policy_relationships"],
        "g0_strict_relationships": strict_g0["policy_relationships"],
        "g2_working_relationships": g2["policy_relationships"],
        "g2_strict_relationships": strict_g2["policy_relationships"],
        "page_errors": len(errors),
        "local_screenshots": 6,
    }
    (output / "browser_evidence.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=Path("results/application"))
    args = parser.parse_args()
    print(json.dumps(smoke(args.url.rstrip("/"), args.output)))
