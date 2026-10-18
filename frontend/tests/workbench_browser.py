"""Browser contract regressions; API fixtures are NOT scientific/live-run evidence.

Run with a Vite dev server on 5174:
  .venv/bin/python frontend/tests/workbench_browser.py
Requires the existing Python Playwright dev environment and installed Chromium.
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from researchpilot.schemas import RunSnapshot  # noqa: E402
from researchpilot.workflow import catalog, feedback_restart, initial_workflow_stages  # noqa: E402

NOW = "2026-10-18T12:00:00Z"
CATALOG = catalog()
SCREENSHOTS = Path(os.environ.get("FRONTEND_SCREENSHOTS", "/tmp/researchpilot-frontend-browser"))


def artifact(name, stage="topic_init", state="valid", role="process"):
    return {"id": name, "run_id": "ui-fixture", "revision_id": 1, "stage": stage,
            "kind": "paper_pdf" if name.endswith("pdf") else "stage_output", "name": name,
            "relative_path": name, "sha256": "a" * 64, "state": state, "created_at": NOW,
            "download_url": f"/api/artifacts/{name}", "logical_role": role,
            "visibility": "process" if role == "process" else "deliverable",
            "preview_url": f"/api/artifacts/{name}?inline=true" if name.endswith("pdf") else None}


def waiting(stage_index=0, revision=1):
    stages = initial_workflow_stages()
    for item in stages:
        item["feedback_restart"] = feedback_restart(item["key"])
    for stage in stages[:stage_index]:
        stage["status"] = "completed"
    stage = stages[stage_index]
    execution = f"execution-{revision}-{stage_index}"
    report = {"id": f"report-{revision}-{stage_index}", "stage": stage["key"],
              "execution_id": execution, "revision_id": revision,
              "summary": f"浏览器接口测试汇报 · 修订 {revision}。这不是实际研究结果。",
              "findings": ["已明确可检验的问题和比较条件。"],
              "limitations": ["浏览器测试夹具，不代表真实实验。"],
              "changes_from_previous": ["已根据意见调整研究范围。"] if revision > 1 else [],
              "checks": [{"name": "阶段文件", "status": "passed", "detail": "已登记。"}],
              "artifact_ids": ["stage-note.txt"],
              "next_stage": stages[stage_index + 1]["key"] if stage_index < 22 else None,
              "created_at": NOW}
    stage.update(status="waiting_for_user", report=report, execution_id=execution,
                 result_revision=revision, approval_status="pending", allowed_actions=["approve", "revise"])
    gate = {"id": f"approval-{revision}-{stage_index}", "stage": stage["key"], "execution_id": execution,
            "report_id": report["id"], "revision_id": revision, "status": "pending", "created_at": NOW}
    return RunSnapshot.model_validate({
        "id": "ui-fixture", "topic": "浏览器测试：有限 CPU 下的稀疏系统求解策略", "status": "waiting_for_user",
        "current_stage": stage["key"], "active_revision": revision, "mode": "manual", "language": "en", "dataset": "auto",
        "workflow_version": CATALOG["workflow_version"], "state_version": revision * 10 + stage_index,
        "pending_approval": gate, "available_actions": ["approve", "revise", "pause", "cancel"],
        "requested_model": "fixture-only", "created_at": NOW, "updated_at": NOW,
        "budgets": {"max_calls": 128, "max_tokens": 800000, "cpu_seconds": 3600},
        "stages": stages, "artifacts": [artifact("stage-note.txt"), artifact("old-draft.md", state="stale")],
    }).model_dump(mode="json")


async def main():
    state = waiting()
    commands = []
    sse_cursors = []
    creation = []
    clone_count = 0
    fail_first = True
    hold_next = False
    held = asyncio.Event()
    release = asyncio.Event()
    browser_errors = []

    async def route_api(route):
        nonlocal state, fail_first, clone_count, hold_next
        async def fulfill(**kwargs):
            await route.fulfill(headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET,POST,PATCH,OPTIONS", "Access-Control-Allow-Headers": "Content-Type"}, **kwargs)
        request = route.request
        path = urlparse(request.url).path
        if path.startswith("/api/"):
            expected_origin = os.environ.get("FRONTEND_TEST_API_ORIGIN", os.environ.get("FRONTEND_TEST_ORIGIN", "http://127.0.0.1:5174"))
            assert request.url.startswith(expected_origin + "/api/"), request.url
        if not path.startswith("/api/"):
            await route.continue_()
        elif request.method == "OPTIONS":
            await fulfill(status=204)
        elif path.endswith("/events"):
            sse_cursors.append(urlparse(request.url).query)
            # Closing a stream exercises reconnect; no command may follow from replay.
            seq = 1 if len(sse_cursors) == 1 else 2
            await fulfill(content_type="text/event-stream", body=f'data: {json.dumps({"run_id": "ui-fixture", "seq": seq, "kind": "stage_report_saved"})}\n\n')
        elif path == "/api/workflow":
            await fulfill(json=CATALOG)
        elif path == "/api/config/public":
            await fulfill(json={"configured": True, "default_model": "fixture-only", "fallback_models": [],
                                      "datasets": [{"id": "auto", "name": "按课题设计", "description": "生成研究"}],
                                      "default_budgets": state["budgets"]})
        elif path == "/api/health":
            await fulfill(json={"status": "ok", "framework": "fixture", "version": "browser-test"})
        elif path == "/api/runs" and request.method == "GET":
            await fulfill(json={"runs": [state]})
        elif path == "/api/runs" and request.method == "POST":
            creation.append(request.post_data_json)
            await fulfill(status=202, json=state)
        elif path.endswith("/clone"):
            clone_count += 1
            assert request.post_data is None
            state = waiting()
            await fulfill(status=202, json=state)
        elif path.endswith("/resume"):
            assert request.post_data is None, "Resume must not carry feedback or consent"
            state["status"] = "waiting_for_user"
            state["state_version"] += 1
            state["available_actions"] = ["approve", "revise", "pause", "cancel"]
            state["stages"][0]["allowed_actions"] = ["approve", "revise"]
            await fulfill(json=state)
        elif path.endswith("/approve") or path.endswith("/revise"):
            command = request.post_data_json
            commands.append((path, command))
            assert command["approval_id"] == state["pending_approval"]["id"]
            assert command["execution_id"] == state["pending_approval"]["execution_id"]
            assert command["expected_revision"] == state["active_revision"]
            if fail_first:
                fail_first = False
                await fulfill(status=503, json={"error": {"code": "test_transport", "message": "测试：返回结果暂不可用。", "recoverable": True}})
            else:
                if path.endswith("/revise"):
                    destination = feedback_restart(state["pending_approval"]["stage"])
                    target_index = next(index for index, item in enumerate(CATALOG["stages"]) if item["key"] == destination)
                    state = waiting(target_index, state["active_revision"] + 1)
                else:
                    state = waiting(1, state["active_revision"])
                await fulfill(json={"command_id": "recorded-command", "replayed": len(commands) == 2, "run": state})
        elif path == "/api/runs/ui-fixture":
            snapshot = copy.deepcopy(state)
            if hold_next:
                hold_next = False
                held.set()
                await release.wait()
            await fulfill(json=snapshot)
        elif path.startswith("/api/artifacts/"):
            if path.endswith(".pdf"):
                await fulfill(content_type="application/pdf", body=(ROOT / "deliverables/paper/ResearchPilot_示例论文.pdf").read_bytes())
            else:
                await fulfill(content_type="text/plain", body="Explicit browser test fixture")
        else:
            await fulfill(status=404, json={"error": {"message": f"Unexpected test route {path}"}})

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"), args=["--no-sandbox"])
        page = await browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: browser_errors.append(str(error)))
        await page.route("**/api/**", route_api)
        base = os.environ.get("FRONTEND_TEST_ORIGIN", "http://127.0.0.1:5174")
        await page.goto(base)
        await page.locator("#topic-input").fill("浏览器测试：有限 CPU 下的稀疏系统求解策略")
        await page.get_by_role("radio", name="手动研究", exact=False).click()
        await page.get_by_role("button", name="开始研究", exact=True).click()
        await expect(page.locator("#approval-heading")).to_have_text("研究主题")
        assert creation[0]["dataset"] == "auto" and creation[0]["mode"] == "manual"
        assert await page.locator(".workflow-phase").count() == 8
        assert await page.locator(".stage-row").count() == 23
        await page.wait_for_timeout(2100)
        assert not commands, "SSE/reconnect must not approve any stage"
        assert any("after=1" in cursor for cursor in sse_cursors)
        SCREENSHOTS.mkdir(parents=True, exist_ok=True)
        await page.screenshot(path=str(SCREENSHOTS / "manual-desktop.png"), full_page=True)
        await page.get_by_label("修改意见", exact=True).fill("减少求解规模并补充收敛比较。")
        await page.get_by_role("button", name="提出修改并重做", exact=True).click()
        await expect(page.get_by_role("button", name="重试上次提交")).to_be_enabled()
        await page.reload()
        await expect(page.get_by_role("button", name="重试上次提交")).to_be_enabled()
        await page.get_by_role("button", name="重试上次提交").click()
        await expect(page.locator(".approval-panel")).to_contain_text("修订 2")
        assert commands[0] == commands[1], "Retry must preserve the entire idempotent command"
        assert state["pending_approval"]["revision_id"] == 2
        # Hold an older SSE-triggered snapshot, approve, then release the stale response.
        hold_next = True
        await asyncio.wait_for(held.wait(), 8)
        await page.get_by_role("button", name="认可并继续", exact=True).click()
        await expect(page.locator("#approval-heading")).to_have_text("问题分解")
        release.set()
        await page.wait_for_timeout(250)
        await expect(page.locator("#approval-heading")).to_have_text("问题分解")
        # A paused pending gate survives no-body resume and still requires a decision.
        state = waiting()
        state["status"] = "paused"
        state["available_actions"] = ["resume", "cancel"]
        state["stages"][0]["allowed_actions"] = []
        before = len(commands)
        await page.reload()
        await page.get_by_role("button", name="恢复研究", exact=True).click()
        await expect(page.get_by_role("button", name="认可并继续", exact=True)).to_be_enabled()
        assert len(commands) == before
        # V2 literature/experiments exist in reports even with empty legacy projections.
        state = waiting(14)
        for index, filename, summary in [(3, "literature-fixture.json", "浏览器夹具：来源条目与查阅范围已保存。"), (11, "measurements-fixture.json", "浏览器夹具：实验测量已保存。")]:
            stage_fixture = waiting(index)["stages"][index]
            stage_fixture["report"]["summary"] = summary
            stage_fixture["report"]["artifact_ids"] = [filename]
            stage_fixture["status"] = "completed"
            stage_fixture["allowed_actions"] = []
            state["stages"][index] = stage_fixture
            state["artifacts"].append(artifact(filename, stage_fixture["key"]))
        assert state["sources"] == [] and state["experiments"] is None and state["plan"] is None
        await page.reload()
        await page.get_by_role("tab", name="文献来源", exact=True).click()
        await expect(page.locator(".workflow-reports-section")).to_contain_text("浏览器夹具：来源条目与查阅范围已保存。")
        await expect(page.locator(".workflow-reports-section").get_by_role("link", name="literature-fixture.json")).to_be_visible()
        assert await page.get_by_text("还没有文献来源", exact=True).count() == 0
        await page.get_by_role("tab", name="实验结果", exact=True).click()
        await page.locator(".workflow-reports-section summary").filter(has_text="实验运行").click()
        await expect(page.locator(".workflow-reports-section").get_by_role("link", name="measurements-fixture.json")).to_be_visible()
        await expect(page.locator(".workflow-reports-section")).to_contain_text("浏览器夹具：实验测量已保存。")
        assert await page.get_by_text("实验汇报尚未生成", exact=True).count() == 0
        # Final projection selects one PDF; obsolete/process files only appear in history.
        state = waiting()
        pdf = artifact("paper.pdf", "export_publish", role="paper")
        source = artifact("paper.tex", "export_publish", role="paper_source")
        state.update(status="completed", pending_approval=None, available_actions=["download"], state_version=99)
        for stage in state["stages"]:
            stage["status"] = "completed"
            stage["allowed_actions"] = []
        state["artifacts"] += [pdf, source]
        state["deliverables"].update(status="ready", primary_pdf=pdf, groups=[{"key": "paper", "title": "论文", "artifacts": [pdf, source]}])
        await page.reload()
        await page.get_by_role("tab", name="最终成果", exact=True).click()
        await expect(page.get_by_role("heading", name="论文 PDF", exact=True)).to_be_visible()
        assert await page.get_by_text("old-draft.md", exact=True).count() == 0
        assert await page.get_by_text("stage-note.txt", exact=True).count() == 0
        await page.get_by_role("button", name="阅读论文", exact=True).click()
        await expect(page.locator("iframe[title='正式论文 PDF']")).to_have_attribute("src", f"{os.environ.get("FRONTEND_TEST_API_ORIGIN", base)}/api/artifacts/paper.pdf?inline=true#view=FitH&navpanes=0")
        await page.wait_for_timeout(1200)
        await page.screenshot(path=str(SCREENSHOTS / "paper-desktop.png"), full_page=True)
        await page.get_by_role("tab", name="过程与历史", exact=True).click()
        await expect(page.get_by_text("old-draft.md", exact=True)).to_be_visible()
        # A candidate is visibly a draft and cannot be downloaded as a final bundle.
        state["deliverables"]["status"] = "draft"
        await page.reload()
        await page.get_by_role("tab", name="最终成果", exact=True).click()
        await expect(page.get_by_role("button", name="下载完整成果包", exact=True)).to_be_disabled()
        await expect(page.locator(".publication-state")).to_contain_text("候选稿")
        # Backend invalidation immediately removes the current PDF, even while old files remain.
        state["deliverables"].update(status="unavailable", primary_pdf=None, groups=[])
        await page.reload()
        await page.get_by_role("tab", name="论文预览", exact=True).click()
        assert await page.locator(".pdf-viewer iframe").count() == 0
        await expect(page.get_by_role("heading", name="当前还没有可预览的 PDF", exact=True)).to_be_visible()
        # Finalization uses the same saved gate, with an explicit final delivery action.
        state = waiting(22)
        state["pending_approval"]["candidate_id"] = "candidate-browser-fixture"
        await page.reload()
        await expect(page.get_by_role("button", name="认可并交付论文", exact=True)).to_be_enabled()
        await expect(page.locator(".approval-decisions")).to_contain_text("返回「论文修订」")
        await page.get_by_label("修改意见", exact=True).fill("浏览器夹具：修订最终论文。")
        await page.get_by_role("button", name="提出修改并重做", exact=True).click()
        await expect(page.locator("#approval-heading")).to_have_text("论文修订")
        await expect(page.locator(".toast")).to_contain_text("将从「论文修订」重新执行")
        # Mobile layout includes complete reports and decisions without page overflow.
        state = waiting()
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.reload()
        await expect(page.locator("#approval-heading")).to_be_visible()
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile page overflow"
        await page.screenshot(path=str(SCREENSHOTS / "manual-mobile.png"), full_page=True)
        # Legacy clone is explicit; old runs never acquire new completed stages in the UI.
        state["workflow_version"] = "legacy-8-v1"
        state["pending_approval"] = None
        state["available_actions"] = ["clone", "download_history"]
        state["stages"] = state["stages"][:8]
        await page.reload()
        await expect(page.get_by_text("历史研究 · 原有 8 阶段流程", exact=True)).to_be_visible()
        assert await page.locator(".stage-row").count() == 8
        await page.get_by_role("button", name="使用完整流程重新研究", exact=False).click()
        assert clone_count == 1
        await expect(page.locator(".stage-row")).to_have_count(23)
        assert not browser_errors, browser_errors
        await browser.close()
    print(json.dumps({"result": "passed", "checks": ["auto dataset/manual creation", "8 groups/23 stages", "SSE cursor/no consent", "persistent exact retry", "late snapshot rejected", "resume preserves approval", "PDF selection", "final/history separation", "v2 report-only source/experiment tabs", "final feedback return to revision", "draft/invalidation", "final approval", "390px overflow", "explicit legacy clone"], "screenshots": str(SCREENSHOTS), "evidence_scope": "browser/API contract fixtures only"}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
