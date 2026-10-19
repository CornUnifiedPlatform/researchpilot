"""Read-only browser integration against existing local research runs.

Does not create studies, approve/revise stages, resume, pause or cancel work.
Requires a Vite server proxying the intended validation API.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path

from playwright.async_api import async_playwright, expect
from report_assertions import assert_report_content


async def main():
    origin = os.environ.get("FRONTEND_TEST_ORIGIN", "http://127.0.0.1:5174")
    output = Path(os.environ.get("FRONTEND_SCREENSHOTS", "/tmp/researchpilot-frontend-live-readonly"))
    output.mkdir(parents=True, exist_ok=True)
    evidence = []
    mutations = []
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"), args=["--no-sandbox", "--no-proxy-server"])
        page = await browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))

        async def block_mutations(route):
            if "/api/" in route.request.url and route.request.method not in {"GET", "HEAD", "OPTIONS"}:
                mutations.append({"url": route.request.url, "method": route.request.method})
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/api/**", block_mutations)
        response = await page.request.get(f"{origin}/api/runs")
        assert response.ok, response.status
        runs = (await response.json())["runs"]
        eligible = [run for run in runs if run["workflow_version"] != "legacy-8-v1" and any(stage["phase"] == "literature" and stage.get("report") for stage in run["stages"])]
        assert eligible, "No existing live run has literature-stage reports to inspect."
        for run in eligible[:2]:
            await page.goto(f"{origin}/?run={run['id']}")
            await page.get_by_role("tab", name="文献", exact=True).click()
            panel = page.locator(".workflow-reports-section")
            await expect(panel).to_be_visible()
            saved = [stage for stage in run["stages"] if stage["phase"] in {"literature", "hypothesis"} and stage.get("report")]
            for stage in saved:
                stage_panel = panel.locator("details").filter(has=page.locator("summary").filter(has_text=stage["title"]))
                if await stage_panel.get_attribute("open") is None:
                    await stage_panel.locator("summary").click()
                assert_report_content(await stage_panel.inner_text(), stage["report"])
                for artifact_id in stage["report"]["artifact_ids"]:
                    artifact = next(item for item in run["artifacts"] if item["id"] == artifact_id)
                    await expect(stage_panel.get_by_role("link", name=artifact["name"], exact=True).first).to_have_attribute("href", origin + artifact["download_url"])
            assert await page.get_by_text("还没有文献来源", exact=True).count() == 0
            first_id = next(artifact_id for stage in saved for artifact_id in stage["report"]["artifact_ids"])
            first_artifact = next(item for item in run["artifacts"] if item["id"] == first_id)
            artifact_response = await page.request.get(origin + first_artifact["download_url"])
            assert artifact_response.ok, artifact_response.status
            downloaded = await artifact_response.body()
            assert hashlib.sha256(downloaded).hexdigest() == first_artifact["sha256"]
            await page.screenshot(path=str(output / f"{run['mode']}-literature-desktop.png"), full_page=True)
            await page.set_viewport_size({"width": 390, "height": 844})
            await page.evaluate("window.scrollTo(0, 0)")
            await page.wait_for_timeout(350)
            assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile page overflow"
            await page.screenshot(path=str(output / f"{run['mode']}-literature-mobile.png"), full_page=True)
            await page.set_viewport_size({"width": 1440, "height": 1000})
            evidence.append({"run_id": run["id"], "mode": run["mode"], "observed_status": run["status"], "observed_stage": run["current_stage"], "state_version": run["state_version"], "legacy_source_count": len(run["sources"]), "displayed_report_ids": [stage["report"]["id"] for stage in saved], "downloaded_artifact_id": first_id, "downloaded_sha256": first_artifact["sha256"], "download_bytes": len(downloaded)})
        assert not mutations, mutations
        assert not errors, errors
        await browser.close()
    report = {"result": "passed", "scope": "read-only actual API/browser stage report integration; not completed research or PDF acceptance", "runs": evidence, "api_mutation_requests": mutations, "browser_errors": errors, "screenshots": str(output)}
    (output / "evidence.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
