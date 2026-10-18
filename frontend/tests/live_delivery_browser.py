"""Read-only, explicit-run browser acceptance against a real research API.

This script never creates or controls research. Missing stages/deliverables are
recorded as pending, never accepted as passed. Use --require-complete for a final
gate (exit 2 while any required observation is pending). The caller owns when to
rerun; this script does not poll the research workflow or make user decisions.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import math
import os
import re
import subprocess
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urljoin, urlparse

from playwright.async_api import async_playwright, expect


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def normalized(value):
    return " ".join(value.split())


def metric_count(value):
    if isinstance(value, dict):
        return sum(metric_count(item) for item in value.values())
    if isinstance(value, list):
        return sum(metric_count(item) for item in value)
    return int(
        isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    )


def assert_report_content(text, report):
    expected = [
        report["summary"],
        *report["findings"],
        *report["changes_from_previous"],
        *report["limitations"],
    ]
    for check in report["checks"]:
        expected.extend([check["name"], check["detail"]])
    for item in expected:
        assert normalized(item) in normalized(text), f"Saved report text missing: {item[:100]}"


def validate_bundle(data, run, pdf_hash):
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        names = bundle.namelist()
        assert len(names) == len(set(names)), "Duplicate archive entries"
        for name in names:
            path = PurePosixPath(name)
            assert not path.is_absolute() and ".." not in path.parts and "\\" not in name
            assert path.parts[0] in {
                "paper.pdf",
                "paper-source",
                "code",
                "data",
                "figures",
                "README.md",
                "manifest.json",
            }, name
        assert {"paper.pdf", "README.md", "manifest.json"}.issubset(names)
        assert all(
            any(name.startswith(folder + "/") for name in names)
            for folder in ["paper-source", "code", "data", "figures"]
        )
        manifest = json.loads(bundle.read("manifest.json"))
        assert manifest["run_id"] == run["id"]
        assert manifest["candidate_id"] == run["deliverables"]["candidate_id"]
        assert sha256(bundle.read("paper.pdf")) == pdf_hash
        records = {item["logical_path"]: item for item in manifest["files"]}
        assert set(names) == set(records) | {"manifest.json"}, (
            "Archive has unmanifested/missing files"
        )
        for name, record in records.items():
            assert sha256(bundle.read(name)) == record["sha256"], name
        selected_hashes = {
            item["sha256"] for group in run["deliverables"]["groups"] for item in group["artifacts"]
        }
        assert all(
            record["sha256"] in selected_hashes
            for name, record in records.items()
            if name != "README.md"
        ), "Bundle and public deliverables differ"
        return {
            "sha256": sha256(data),
            "bytes": len(data),
            "files": len(names),
            "candidate_id": manifest["candidate_id"],
            "root_entries": sorted({name.split("/")[0] for name in names}),
            "paper_sha256": pdf_hash,
            "manifest_files_verified": len(records),
        }


async def inspect(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    evidence = {
        "run_id": args.run_id,
        "origin": args.origin,
        "observed_at": datetime.now(UTC).isoformat(),
        "scope": (
            "actual read-only browser/UI and download consistency; "
            "scientific/reproduction and full PDF visual review are separate"
        ),
        "checks": {},
        "mutation_requests": [],
        "browser_errors": [],
        "failures": [],
    }
    checks = evidence["checks"]
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"),
            args=["--no-sandbox"],
        )
        page = await browser.new_page(
            viewport={"width": 1440, "height": 1000}, accept_downloads=True
        )
        page.on("pageerror", lambda error: evidence["browser_errors"].append(str(error)))

        async def read_only(route):
            if urlparse(route.request.url).path.startswith(
                "/api/"
            ) and route.request.method not in {"GET", "HEAD", "OPTIONS"}:
                evidence["mutation_requests"].append(
                    {"method": route.request.method, "url": route.request.url}
                )
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/api/**", read_only)

        async def snapshot():
            response = await page.request.get(f"{args.origin}/api/runs/{args.run_id}")
            assert response.ok, f"Snapshot HTTP {response.status}"
            return await response.json()

        async def get_artifact(artifact, directory="downloads"):
            response = await page.request.get(urljoin(args.origin, artifact["download_url"]))
            assert response.ok, f"Artifact {artifact['id']} HTTP {response.status}"
            body = await response.body()
            assert sha256(body) == artifact["sha256"], f"Artifact hash mismatch: {artifact['id']}"
            location = output / directory / f"{artifact['id']}-{Path(artifact['name']).name}"
            location.parent.mkdir(parents=True, exist_ok=True)
            location.write_bytes(body)
            return body, str(location)

        async def mobile_image(name):
            await page.set_viewport_size({"width": 390, "height": 844})
            await page.evaluate("window.scrollTo(0, 0)")
            await page.wait_for_timeout(350)
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
                f"Mobile overflow: {name}"
            )
            await page.screenshot(path=str(output / f"{name}-mobile.png"), full_page=True)
            await page.set_viewport_size({"width": 1440, "height": 1000})

        try:
            run = await snapshot()
            (output / "snapshot-start.json").write_text(
                json.dumps(run, ensure_ascii=False, indent=2) + "\n"
            )
            evidence.update(
                mode=run["mode"],
                status=run["status"],
                state_version=run["state_version"],
                current_stage=run["current_stage"],
            )
            response = await page.request.get(f"{args.origin}/api/workflow")
            assert response.ok
            catalog = await response.json()
            assert run["workflow_version"] == catalog["workflow_version"]
            assert len(catalog["stages"]) == 23 and len(catalog["phases"]) == 8
            await page.goto(f"{args.origin}/?run={args.run_id}")
            await page.get_by_role("tab", name="研究进度", exact=True).click()
            await expect(page.locator(".stage-row")).to_have_count(23)
            await expect(page.locator(".workflow-phase")).to_have_count(8)
            checks["stage_catalog"] = {"status": "passed", "stages": 23, "phases": 8}
            displayed = []
            changed = []
            for stage in run["stages"]:
                report = stage.get("report")
                if not report:
                    continue
                phase_title = next(
                    item["title"] for item in catalog["phases"] if item["key"] == stage["phase"]
                )
                phase = page.locator(".workflow-phase").filter(
                    has=page.locator("h3").filter(
                        has_text=re.compile("^" + re.escape(phase_title) + "$")
                    )
                )
                if await phase.get_attribute("open") is None:
                    await phase.locator("summary").click()
                row = page.locator(".stage-row").filter(
                    has=page.locator("strong").filter(
                        has_text=re.compile("^" + re.escape(stage["title"]) + "$")
                    )
                )
                await row.click()
                panel = page.locator(".stage-detail-panel")
                try:
                    await expect(panel.locator(".report-summary")).to_have_text(report["summary"])
                    assert_report_content(await panel.inner_text(), report)
                    for artifact_id in report["artifact_ids"]:
                        artifact = next(
                            item for item in run["artifacts"] if item["id"] == artifact_id
                        )
                        await expect(
                            panel.locator(
                                f'a[href="{urljoin(args.origin, artifact["download_url"])}"]'
                            )
                        ).to_have_count(1)
                    displayed.append(
                        {
                            "stage": stage["key"],
                            "report_id": report["id"],
                            "execution_id": report["execution_id"],
                            "revision": report["revision_id"],
                            "outputs": len(report["artifact_ids"]),
                        }
                    )
                except (AssertionError, TimeoutError):
                    fresh = await snapshot()
                    current = next(
                        item for item in fresh["stages"] if item["key"] == stage["key"]
                    ).get("report")
                    if current and current["id"] == report["id"]:
                        raise
                    changed.append(stage["key"])
            missing = [stage["key"] for stage in run["stages"] if not stage.get("report")]
            checks["all_stage_reports"] = {
                "status": "passed" if len(displayed) == 23 else "pending",
                "displayed": displayed,
                "not_yet_reported": missing,
                "concurrently_revised": changed,
            }
            await page.screenshot(path=str(output / "workflow-desktop.png"), full_page=True)
            await mobile_image("workflow")
            for tab, phases in [
                ("文献来源", {"literature", "hypothesis"}),
                ("实验结果", {"experiment_design", "experiment_execution", "analysis"}),
            ]:
                await page.get_by_role("tab", name=tab, exact=True).click()
                section = page.locator(".workflow-reports-section")
                saved = [
                    stage
                    for stage in run["stages"]
                    if stage["phase"] in phases and stage.get("report")
                ]
                observed = []
                for stage in saved:
                    panel = section.locator("details").filter(
                        has=page.locator("summary").filter(
                            has_text=re.compile("^" + re.escape(stage["title"]))
                        )
                    )
                    if await panel.get_attribute("open") is None:
                        await panel.locator("summary").click()
                    assert_report_content(await panel.inner_text(), stage["report"])
                    observed.append(stage["report"]["id"])
                label = "literature" if tab == "文献来源" else "experiment"
                checks[label + "_view"] = {
                    "status": "passed" if saved else "pending",
                    "report_ids": observed,
                }
                await page.screenshot(path=str(output / f"{label}-desktop.png"), full_page=True)
                await mobile_image(label)
            experiment = next(stage for stage in run["stages"] if stage["key"] == "experiment_run")
            receipts = [
                artifact
                for artifact in run["artifacts"]
                if artifact["stage"] == "experiment_run"
                and artifact["id"] in (experiment.get("report") or {}).get("artifact_ids", [])
                and artifact["name"] == "selection_receipt.json"
            ]
            checks["actual_experiment_download"] = {
                "status": "pending",
                "reason": "Experiment and registered measurements are not yet available.",
            }
            if experiment["status"] in {"completed", "waiting_for_user"} and receipts:
                body, path = await get_artifact(receipts[0])
                receipt = json.loads(body)
                count = metric_count(receipt.get("metrics"))
                assert (
                    count > 0
                    and receipt.get("project_hashes")
                    and receipt["execution_id"] == experiment["execution_id"]
                )
                checks["actual_experiment_download"] = {
                    "status": "passed",
                    "artifact_id": receipts[0]["id"],
                    "sha256": sha256(body),
                    "path": path,
                    "finite_metric_values": count,
                    "execution_id": receipt["execution_id"],
                    "scope": (
                        "registered project receipt and numeric measured values; "
                        "no independent scientific/reproduction claim"
                    ),
                }
            delivery = run["deliverables"]
            selected_ids = {
                item["id"] for group in delivery["groups"] for item in group["artifacts"]
            }
            if delivery["primary_pdf"]:
                selected_ids.add(delivery["primary_pdf"]["id"])
            await page.get_by_role("tab", name="最终成果", exact=True).click()
            final_panel = page.locator(".artifacts-section")
            for group in await final_panel.locator(".deliverable-group").all():
                if await group.get_attribute("open") is None:
                    await group.locator("summary").click()
            urls = await final_panel.locator('a[href*="/api/artifacts/"]').evaluate_all(
                "nodes => nodes.map(node => node.href)"
            )
            expected_urls = {
                urljoin(args.origin, item["download_url"])
                for item in run["artifacts"]
                if item["id"] in selected_ids
            }
            assert set(urls) == expected_urls, (
                "Final page differs from backend's explicit selection"
            )
            process_ids = {
                item["id"] for item in run["artifacts"] if item["id"] not in selected_ids
            }
            checks["final_history_separation"] = {
                "status": "passed" if selected_ids and process_ids else "pending",
                "selected_files": len(selected_ids),
                "history_only_files": len(process_ids),
                "reason": None
                if selected_ids and process_ids
                else "Final selection and history files are both required for this check.",
            }
            await page.screenshot(path=str(output / "deliverables-desktop.png"), full_page=True)
            await mobile_image("deliverables")
            checks["clean_export"] = {
                "status": "pending",
                "reason": "Final publication is not ready.",
            }
            if delivery["status"] != "ready":
                await expect(
                    page.get_by_role("button", name="下载完整成果包", exact=True)
                ).to_be_disabled()
            await page.get_by_role("tab", name="过程与历史", exact=True).click()
            for artifact in run["artifacts"]:
                if artifact["state"] != "failed":
                    artifact_url = urljoin(args.origin, artifact["download_url"])
                    await expect(
                        page.locator(f'.artifact-list a[href="{artifact_url}"]')
                    ).to_have_count(1)
            checks["process_history_view"] = {
                "status": "passed" if run["artifacts"] else "pending",
                "registered_files": len(run["artifacts"]),
            }
            await mobile_image("history")
            await page.get_by_role("tab", name="论文预览", exact=True).click()
            pdf = delivery["primary_pdf"]
            checks["final_pdf"] = {"status": "pending", "reason": "No final PDF is selected yet."}
            if pdf:
                assert pdf["preview_url"]
                await expect(page.locator(".pdf-viewer iframe")).to_have_attribute(
                    "src", urljoin(args.origin, pdf["preview_url"]) + "#view=FitH&navpanes=0"
                )
                response = await page.request.get(urljoin(args.origin, pdf["preview_url"]))
                assert response.ok and "application/pdf" in response.headers.get("content-type", "")
                assert "inline" in response.headers.get("content-disposition", "")
                preview = await response.body()
                assert preview.startswith(b"%PDF-") and sha256(preview) == pdf["sha256"]
                async with page.expect_download() as download_info:
                    await page.locator(".paper-section .content-heading a[download]").click()
                download = await download_info.value
                paper_path = output / "paper.pdf"
                await download.save_as(paper_path)
                assert sha256(paper_path.read_bytes()) == pdf["sha256"]
                info = subprocess.run(
                    ["pdfinfo", str(paper_path)], check=True, text=True, capture_output=True
                ).stdout
                (output / "pdfinfo.txt").write_text(info)
                match = re.search(r"^Pages:\s+(\d+)", info, re.MULTILINE)
                assert match and int(match.group(1)) > 0
                checks["final_pdf"] = {
                    "status": "passed" if delivery["status"] == "ready" else "pending",
                    "candidate_status": delivery["status"],
                    "artifact_id": pdf["id"],
                    "sha256": pdf["sha256"],
                    "downloaded_path": str(paper_path),
                    "pages": int(match.group(1)),
                    "inline_and_download_match": True,
                    "visual_review": "screenshots captured; human/agent page review still required",
                }
                await page.wait_for_timeout(1200)
                await page.screenshot(path=str(output / "paper-desktop.png"), full_page=True)
                await mobile_image("paper")
                if delivery["status"] == "ready":
                    await page.get_by_role("tab", name="最终成果", exact=True).click()
                    async with page.expect_download() as download_info:
                        await page.get_by_role("button", name="下载完整成果包", exact=True).click()
                    download = await download_info.value
                    bundle_path = output / "bundle.zip"
                    await download.save_as(bundle_path)
                    body = bundle_path.read_bytes()
                    bundle = validate_bundle(body, run, pdf["sha256"])
                    direct = await page.request.get(f"{args.origin}/api/runs/{args.run_id}/export")
                    assert direct.ok and sha256(await direct.body()) == bundle["sha256"]
                    checks["clean_export"] = {
                        "status": "passed",
                        **bundle,
                        "path": str(bundle_path),
                        "browser_and_api_download_match": True,
                    }
            else:
                await expect(
                    page.get_by_role("heading", name="当前还没有可预览的 PDF", exact=True)
                ).to_be_visible()
                assert await page.locator(".pdf-viewer iframe").count() == 0
            final = await snapshot()
            (output / "snapshot-end.json").write_text(
                json.dumps(final, ensure_ascii=False, indent=2) + "\n"
            )
            evidence["end_state_version"] = final["state_version"]
            evidence["end_status"] = final["status"]
            checks["completed_research"] = {
                "status": "passed"
                if final["status"] == "completed"
                and all(stage["status"] == "completed" for stage in final["stages"])
                else "pending",
                "run_status": final["status"],
            }
            checks["mobile_layout"] = {
                "status": "passed",
                "width": 390,
                "tested_views": ["workflow", "literature", "experiment", "deliverables", "history"]
                + (["paper"] if pdf else []),
            }
            assert not evidence["mutation_requests"] and not evidence["browser_errors"]
        except Exception as exc:
            evidence["failures"].append({"type": type(exc).__name__, "message": str(exc)})
            await page.screenshot(path=str(output / "failure.png"), full_page=True)
        finally:
            await browser.close()
    evidence["result"] = (
        "failed"
        if evidence["failures"]
        else "pending"
        if any(item["status"] == "pending" for item in checks.values())
        else "passed"
    )
    (output / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                "result": evidence["result"],
                "run_id": args.run_id,
                "checks": {key: value["status"] for key, value in checks.items()},
                "failures": evidence["failures"],
                "evidence": str(output / "evidence.json"),
            },
            ensure_ascii=False,
        )
    )
    return (
        1
        if evidence["result"] == "failed"
        else 2
        if args.require_complete and evidence["result"] != "passed"
        else 0
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--origin", default="http://127.0.0.1:5174")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-complete", action="store_true")
    raise SystemExit(asyncio.run(inspect(parser.parse_args())))
