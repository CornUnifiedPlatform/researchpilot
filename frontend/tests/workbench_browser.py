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


async def select_option(page, label, option):
    """Use the visible Radix control; never its hidden native form input."""
    control = page.get_by_role("combobox", name=label, exact=True)
    await control.click()
    await page.get_by_role("option", name=option, exact=True).click()
    await expect(control).to_contain_text(option)


async def checked(page, role, name, value=True):
    control = page.get_by_role(role, name=name, exact=True)
    if await control.get_attribute("aria-checked") != str(value).lower():
        await control.click()
    await expect(control).to_have_attribute("aria-checked", str(value).lower())


async def assert_shell(page, height):
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Page horizontal overflow"
    assert await page.evaluate("document.documentElement.scrollHeight <= innerHeight"), "Page grew beyond viewport"
    footer = await page.get_by_test_id("connection-status").bounding_box()
    assert footer and 0 <= footer["y"] and footer["y"] + footer["height"] <= height + 1, footer


async def assert_readable_text(page):
    undersized = await page.evaluate("""() => Array.from(document.querySelectorAll('button,label,input,textarea,p,span,td,th,li,h1,h2,h3,h4'))
      .filter(e => e.getClientRects().length && e.textContent.trim() && getComputedStyle(e).visibility !== 'hidden')
      .filter(e => !e.closest('[aria-hidden=true]') && !e.classList.contains('sr-only'))
      .filter(e => parseFloat(getComputedStyle(e).fontSize) < 14)
      .map(e => ({tag:e.tagName, text:e.textContent.slice(0,80), size:getComputedStyle(e).fontSize}))""")
    assert not undersized, undersized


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
    state["budgets"].pop("model_timeout_seconds", None)  # Pre-upgrade persisted snapshot.
    commands = []
    sse_cursors = []
    creation = []
    uploads = []
    cancellations = []
    pauses = []
    interventions = []
    fail_creation = False
    hold_creation = False
    creation_held = asyncio.Event()
    creation_release = asyncio.Event()
    cancel_held = asyncio.Event()
    cancel_release = asyncio.Event()
    settings_commands = []
    fail_settings = False
    hold_settings = False
    settings_held = asyncio.Event()
    settings_release = asyncio.Event()
    clone_count = 0
    fail_first = True
    hold_next = False
    held = asyncio.Event()
    release = asyncio.Event()
    browser_errors = []

    async def route_api(route):
        nonlocal state, fail_first, clone_count, hold_next, fail_settings, hold_settings, fail_creation, hold_creation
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
                                      "default_budgets": state["budgets"],
                                      "budget_limits": {"max_calls": {"min": 4}, "max_tokens": {"min": 1000}, "cpu_seconds": {"min": 30}}})
        elif path == "/api/health":
            await fulfill(json={"status": "ok", "framework": "fixture", "version": "browser-test"})
        elif path == "/api/runs" and request.method == "GET":
            await fulfill(json={"runs": [state]})
        elif path == "/api/runs" and request.method == "POST":
            creation.append(request.post_data_json)
            if hold_creation:
                hold_creation = False
                creation_held.set()
                await creation_release.wait()
            if fail_creation:
                fail_creation = False
                await fulfill(status=503, json={"error": {"code": "creation_unavailable", "message": "测试：创建暂不可用。", "recoverable": True}})
                return
            state.update({key: request.post_data_json[key] for key in ["mode", "review_stages", "budgets"]})
            await fulfill(status=202, json=state)
        elif path == "/api/datasets" and request.method == "POST":
            uploads.append(request.post_data_buffer)
            assert b"target_column" in uploads[-1] and b"outcome" in uploads[-1]
            await fulfill(status=201, json={"id": "csv-fixture", "name": "fixture.csv", "rows": 2, "columns": ["feature", "outcome"], "target_column": "outcome"})
        elif path.endswith("/cancel"):
            cancellations.append(request.post_data)
            cancel_held.set()
            await cancel_release.wait()
            state.update(status="cancelled", available_actions=[], pending_approval=None, state_version=state["state_version"] + 1)
            await fulfill(json=state)
        elif path.endswith("/pause"):
            pauses.append(request.post_data)
            state.update(status="paused", available_actions=["resume", "cancel"], state_version=state["state_version"] + 1)
            for stage in state["stages"]:
                stage["allowed_actions"] = []
            await fulfill(json=state)
        elif path.endswith("/interventions"):
            interventions.append(request.post_data_json)
            target_index = next(index for index, item in enumerate(CATALOG["stages"]) if item["key"] == request.post_data_json["restart_from"])
            state = waiting(target_index, state["active_revision"] + 1)
            await fulfill(json=state)
        elif path.endswith("/settings"):
            command = request.post_data_json
            settings_commands.append(command)
            if hold_settings:
                hold_settings = False
                settings_held.set()
                await settings_release.wait()
            if fail_settings:
                fail_settings = False
                await fulfill(status=503, json={"error": {"code": "test_failure", "message": "测试：保存失败。", "recoverable": True}})
            elif command["expected_settings_version"] != state["settings_version"]:
                await fulfill(status=409, json={"error": {"code": "settings_conflict", "message": "设置已被其他操作更新。", "recoverable": True}})
            else:
                before_usage = copy.deepcopy(state["usage"])
                for key in ["mode", "review_stages", "budgets"]:
                    if key in command:
                        state[key] = command[key]
                state["settings_version"] += 1
                state["state_version"] += 1
                assert state["usage"] == before_usage
                await fulfill(json=state)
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
        browser = await pw.chromium.launch(headless=True, executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"), args=["--no-sandbox", "--no-proxy-server"])
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda error: browser_errors.append(str(error)))
        await page.route("**/api/**", route_api)
        base = os.environ.get("FRONTEND_TEST_ORIGIN", "http://127.0.0.1:5174")
        await page.goto(base)
        SCREENSHOTS.mkdir(parents=True, exist_ok=True)
        await expect(page.locator(".task-title")).to_have_count(1)
        await page.get_by_label("搜索任务", exact=True).fill("不存在的任务")
        await expect(page.get_by_text("没有匹配的任务", exact=True)).to_be_visible()
        await page.get_by_label("搜索任务", exact=True).fill("")
        await select_option(page, "状态", "已完成")
        await expect(page.locator(".task-title")).to_have_count(0)
        await select_option(page, "状态", "全部状态")
        await page.screenshot(path=str(SCREENSHOTS / "tasks-desktop.png"))
        # Existing snapshots/config metadata without the new field remain editable.
        await page.locator(".task-title").click()
        await page.get_by_role("tab", name="设置", exact=True).click()
        await expect(page.get_by_label("模型等待上限（分钟）", exact=True)).to_have_value("15")
        await page.wait_for_timeout(2100)  # Exercise first reconnect before leaving this run.
        await page.locator(".back-link").click()
        create_button = page.get_by_role("button", name="新建任务", exact=True)
        # Repeat through remounts: rapid nested opening exposed a portal-layer
        # race where Escape also dismissed the parent and lost the form.
        for select_label in ["数据集", "论文语言", "数据集"]:
            await create_button.click()
            await expect(page.locator("#topic-input")).to_be_focused()
            nested_control = page.get_by_role("combobox", name=select_label, exact=True)
            await nested_control.focus()
            await page.keyboard.press("ArrowDown")
            await expect(page.get_by_role("listbox")).to_be_visible()
            await page.keyboard.press("Escape")
            await expect(page.get_by_role("dialog", name="新建任务", exact=True)).to_be_visible()
            await expect(nested_control).to_be_focused()
            await page.keyboard.press("Escape")
            await expect(create_button).to_be_focused()
        await create_button.click()
        await page.locator("#topic-input").fill("浏览器测试：有限 CPU 下的稀疏系统求解策略")
        await checked(page, "radio", "手动")
        await checked(page, "checkbox", "1. 研究主题")
        await checked(page, "checkbox", "2. 问题分解")
        await page.get_by_label("模型调用上限", exact=True).fill("1024000")
        await page.get_by_label("Token 上限", exact=True).fill("8000000000")
        await page.get_by_label("CPU 时间上限（分钟）", exact=True).fill("480000")
        await expect(page.get_by_label("模型等待上限（分钟）", exact=True)).to_have_value("15")
        await page.get_by_label("模型等待上限（分钟）", exact=True).fill("30000")
        await page.get_by_role("button", name="创建任务", exact=True).click()
        await expect(page.locator("#approval-heading")).to_have_text("研究主题")
        assert creation[0]["dataset"] == "auto" and creation[0]["mode"] == "manual"
        assert creation[0]["review_stages"] == ["topic_init", "problem_decompose"]
        assert creation[0]["budgets"] == {"max_calls": 1024000, "max_tokens": 8000000000, "cpu_seconds": 28800000, "model_timeout_seconds": 1800000}
        # Quick mode changes preserve the exact pending approval.
        gate_id = state["pending_approval"]["id"]
        await select_option(page, "任务运行模式", "自动")
        await expect(page.get_by_role("combobox", name="任务运行模式", exact=True)).to_contain_text("自动")
        assert state["pending_approval"]["id"] == gate_id and not commands
        await expect(page.get_by_role("button", name="批准并继续", exact=True)).to_be_enabled()
        await expect(page.locator(".run-header")).to_contain_text("待审核")
        await page.get_by_role("button", name="审核节点", exact=True).click()
        await expect(page.get_by_role("tab", name="设置", exact=True)).to_have_attribute("aria-selected", "true")
        assert not commands, "Viewing configured review nodes cannot approve the pending result"
        await page.get_by_role("tab", name="设置", exact=True).click()
        await page.get_by_label("模型调用上限", exact=True).fill("180")
        await page.get_by_label("Token 上限", exact=True).fill("1200000")
        await page.get_by_label("CPU 时间上限（分钟）", exact=True).fill("90.5")
        await page.get_by_label("模型等待上限（分钟）", exact=True).fill("20.5")
        await checked(page, "checkbox", "1. 研究主题", False)
        # Live usage/state updates do not replace drafts or cause settings conflicts.
        state["usage"]["calls"] = 12
        state["state_version"] += 1
        await page.wait_for_timeout(2200)
        await expect(page.get_by_label("模型调用上限", exact=True)).to_have_value("180")
        await page.get_by_role("tab", name="记录", exact=True).click()
        await page.get_by_role("tab", name="设置", exact=True).click()
        await expect(page.get_by_label("Token 上限", exact=True)).to_have_value("1200000")
        await page.locator(".back-link").click()
        await page.locator(".task-title").click()
        await page.get_by_role("tab", name="设置", exact=True).click()
        await expect(page.get_by_label("CPU 时间上限（分钟）", exact=True)).to_have_value("90.5")
        await expect(page.get_by_label("模型等待上限（分钟）", exact=True)).to_have_value("20.5")
        # Native integer/range validation prevents malformed requests.
        before_settings = len(settings_commands)
        await page.get_by_label("模型调用上限", exact=True).fill("4.5")
        await page.get_by_role("button", name="保存设置", exact=True).click()
        assert len(settings_commands) == before_settings
        await page.get_by_label("模型调用上限", exact=True).fill("180")
        timeout_input = page.get_by_label("模型等待上限（分钟）", exact=True)
        for invalid_timeout in ["0.5", ""]:
            await timeout_input.fill(invalid_timeout)
            await page.get_by_role("button", name="保存设置", exact=True).click()
            assert len(settings_commands) == before_settings
        await timeout_input.fill("1.001")
        await page.get_by_role("button", name="保存设置", exact=True).click()
        await expect(page.get_by_role("alert")).to_contain_text("模型等待上限需对应整数秒")
        assert len(settings_commands) == before_settings
        await timeout_input.fill("20.5")
        fail_settings = True
        await page.get_by_role("button", name="保存设置", exact=True).click()
        await expect(page.get_by_role("alert")).to_contain_text("测试：保存失败")
        await expect(page.get_by_label("Token 上限", exact=True)).to_have_value("1200000")
        # A concurrent settings edit requires explicit reconciliation, retaining input.
        state["settings_version"] += 1
        state["state_version"] += 1
        state["budgets"]["max_calls"] = 150
        await page.get_by_role("button", name="保存设置", exact=True).click()
        await expect(page.get_by_text("设置已被更新，你的输入已保留。", exact=True)).to_be_visible()
        await expect(page.get_by_role("button", name="保存设置", exact=True)).to_be_disabled()
        await expect(page.get_by_label("模型调用上限", exact=True)).to_have_value("180")
        await page.get_by_role("button", name="保留输入并继续编辑", exact=True).click()
        await page.get_by_role("button", name="保存设置", exact=True).click()
        await expect(page.get_by_role("button", name="保存设置", exact=True)).to_be_disabled()
        assert state["budgets"] == {"max_calls": 180, "max_tokens": 1200000, "cpu_seconds": 5430, "model_timeout_seconds": 1230}
        assert state["usage"]["calls"] == 12 and state["status"] == "waiting_for_user"
        assert state["review_stages"] == ["problem_decompose"] and state["pending_approval"]["id"] == gate_id
        await page.screenshot(path=str(SCREENSHOTS / "settings-desktop.png"))
        await page.reload()
        await page.get_by_role("tab", name="设置", exact=True).click()
        await expect(page.get_by_label("CPU 时间上限（分钟）", exact=True)).to_have_value("90.5")
        await expect(page.get_by_label("模型等待上限（分钟）", exact=True)).to_have_value("20.5")
        # Upgrade an old dirty draft using the current task deadline, preserving
        # its other unsaved inputs and optimistic settings version.
        old_draft = {"version": state["settings_version"], "dirty": True, "values": {
            "mode": "auto", "review_stages": ["problem_decompose"],
            "max_calls": "187", "max_tokens": "1200001", "cpu_minutes": "90.5"}}
        # Seed before the reloaded app mounts. Writing into a mounted page can
        # race with its legitimate clean-draft effect and erase the test fixture.
        await page.add_init_script(f"""if (window === window.top && window.sessionStorage && !sessionStorage.getItem('test:old-draft-seeded')) {{
          sessionStorage.setItem('researchpilot:settings:ui-fixture', JSON.stringify({json.dumps(old_draft)}));
          sessionStorage.setItem('test:old-draft-seeded', 'true');
        }}""")
        await page.reload()
        await page.get_by_role("tab", name="设置", exact=True).click()
        await expect(page.get_by_label("模型调用上限", exact=True)).to_have_value("187")
        await expect(page.get_by_label("Token 上限", exact=True)).to_have_value("1200001")
        await expect(page.get_by_label("模型等待上限（分钟）", exact=True)).to_have_value("20.5")
        await expect(page.get_by_role("button", name="保存设置", exact=True)).to_be_enabled()
        await page.get_by_role("button", name="还原", exact=True).click()
        # A successful save must clear its persisted draft even after navigation.
        await page.get_by_label("模型调用上限", exact=True).fill("181")
        hold_settings = True
        await page.get_by_role("button", name="保存设置", exact=True).click()
        await asyncio.wait_for(settings_held.wait(), 8)
        await expect(page.get_by_role("radio", name="手动", exact=True)).to_be_disabled()
        await expect(page.get_by_role("checkbox", name="1. 研究主题", exact=True)).to_be_disabled()
        await page.locator(".back-link").click()
        settings_release.set()
        await expect(page.get_by_role("status")).to_contain_text("设置已保存")
        await page.locator(".task-title").click()
        await page.get_by_role("tab", name="设置", exact=True).click()
        await expect(page.get_by_label("模型调用上限", exact=True)).to_have_value("181")
        await expect(page.get_by_role("button", name="保存设置", exact=True)).to_be_disabled()
        await page.get_by_label("关闭通知", exact=True).click()
        # The old request must not clear input entered after revisiting the task.
        settings_held.clear()
        settings_release.clear()
        await page.get_by_label("模型调用上限", exact=True).fill("182")
        hold_settings = True
        await page.get_by_role("button", name="保存设置", exact=True).click()
        await asyncio.wait_for(settings_held.wait(), 8)
        await page.locator(".back-link").click()
        await page.locator(".task-title").click()
        await page.get_by_role("tab", name="设置", exact=True).click()
        await page.get_by_label("模型调用上限", exact=True).fill("183")
        settings_release.set()
        await expect(page.get_by_role("status")).to_contain_text("设置已保存")
        await expect(page.get_by_label("模型调用上限", exact=True)).to_have_value("183")
        await page.reload()
        await page.get_by_role("tab", name="设置", exact=True).click()
        await expect(page.get_by_label("模型调用上限", exact=True)).to_have_value("183")
        await expect(page.get_by_role("button", name="保存设置", exact=True)).to_be_enabled()
        await page.get_by_role("button", name="还原", exact=True).click()
        await expect(page.get_by_label("模型调用上限", exact=True)).to_have_value("182")
        large_settings = {"模型调用上限": "1024000", "Token 上限": "8000000000",
                          "CPU 时间上限（分钟）": "480000", "模型等待上限（分钟）": "30000"}
        for label, value in large_settings.items():
            field = page.get_by_label(label, exact=True)
            assert await field.get_attribute("max") is None
            await field.fill(value)
        usage_before_large = copy.deepcopy(state["usage"])
        await page.get_by_role("button", name="保存设置", exact=True).click()
        await expect(page.get_by_role("button", name="保存设置", exact=True)).to_be_disabled()
        assert state["budgets"] == {"max_calls": 1024000, "max_tokens": 8000000000,
                                    "cpu_seconds": 28800000, "model_timeout_seconds": 1800000}
        assert state["usage"] == usage_before_large and state["pending_approval"]["id"] == gate_id
        await page.reload()
        await page.get_by_role("tab", name="设置", exact=True).click()
        for label, value in large_settings.items():
            await expect(page.get_by_label(label, exact=True)).to_have_value(value)
        await page.get_by_role("tab", name="流程", exact=True).click()
        assert await page.locator(".workflow-phase").count() == 8
        assert await page.locator(".stage-row").count() == 23
        await page.wait_for_timeout(2100)
        assert not commands, "SSE/reconnect must not approve any stage"
        assert any("after=1" in cursor for cursor in sse_cursors)
        SCREENSHOTS.mkdir(parents=True, exist_ok=True)
        await page.screenshot(path=str(SCREENSHOTS / "manual-desktop.png"), full_page=True)
        await page.get_by_label("修改意见", exact=True).fill("减少求解规模并补充收敛比较。")
        await page.get_by_role("button", name="提交修改", exact=True).click()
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
        await page.get_by_role("button", name="批准并继续", exact=True).click()
        await expect(page.locator("#approval-heading")).to_have_text("问题分解")
        release.set()
        await page.wait_for_timeout(250)
        await expect(page.locator("#approval-heading")).to_have_text("问题分解")
        # A paused pending gate survives no-body resume and still requires a decision.
        state = waiting()
        before = len(commands)
        await page.reload()
        await page.get_by_role("button", name="暂停", exact=True).click()
        await expect(page.get_by_role("button", name="恢复研究", exact=True)).to_be_visible()
        assert state["status"] == "paused" and pauses == [None] and len(commands) == before
        await page.get_by_role("button", name="恢复研究", exact=True).click()
        await expect(page.get_by_role("button", name="批准并继续", exact=True)).to_be_enabled()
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
        await page.get_by_role("tab", name="文献", exact=True).click()
        await expect(page.locator(".workflow-reports-section")).to_contain_text("浏览器夹具：来源条目与查阅范围已保存。")
        await expect(page.locator(".workflow-reports-section").get_by_role("link", name="literature-fixture.json")).to_be_visible()
        assert await page.get_by_text("还没有文献来源", exact=True).count() == 0
        await page.get_by_role("tab", name="实验", exact=True).click()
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
        await page.get_by_role("tab", name="文件", exact=True).click()
        await expect(page.get_by_role("heading", name="论文 PDF", exact=True)).to_be_visible()
        assert await page.get_by_text("old-draft.md", exact=True).count() == 0
        assert await page.get_by_text("stage-note.txt", exact=True).count() == 0
        await page.get_by_role("button", name="阅读论文", exact=True).click()
        await expect(page.locator("iframe[title='正式论文 PDF']")).to_have_attribute("src", f"{os.environ.get('FRONTEND_TEST_API_ORIGIN', base)}/api/artifacts/paper.pdf?inline=true#view=FitH&navpanes=0")
        await page.wait_for_timeout(1200)
        await page.screenshot(path=str(SCREENSHOTS / "paper-desktop.png"), full_page=True)
        await page.get_by_role("tab", name="记录", exact=True).click()
        await expect(page.get_by_text("old-draft.md", exact=True)).to_be_visible()
        await select_option(page, "按阶段查看", "PDF 与成果整理")
        await expect(page.get_by_role("link", name="下载 paper.tex", exact=True)).to_be_visible()
        assert await page.get_by_text("old-draft.md", exact=True).count() == 0
        await select_option(page, "按阶段查看", "全部阶段")
        await expect(page.get_by_text("old-draft.md", exact=True)).to_be_visible()
        # A candidate is visibly a draft and cannot be downloaded as a final bundle.
        state["deliverables"]["status"] = "draft"
        await page.reload()
        await page.get_by_role("tab", name="文件", exact=True).click()
        await expect(page.get_by_role("button", name="下载完整成果包", exact=True)).to_be_disabled()
        await expect(page.locator(".publication-state")).to_contain_text("候选稿")
        # Backend invalidation immediately removes the current PDF, even while old files remain.
        state["deliverables"].update(status="unavailable", primary_pdf=None, groups=[])
        await page.reload()
        await page.get_by_role("tab", name="论文", exact=True).click()
        assert await page.locator(".pdf-viewer iframe").count() == 0
        await expect(page.get_by_text("当前还没有可预览的 PDF", exact=True)).to_be_visible()
        # Finalization uses the same saved gate, with an explicit final delivery action.
        state = waiting(22)
        state["pending_approval"]["candidate_id"] = "candidate-browser-fixture"
        await page.reload()
        await expect(page.get_by_role("button", name="批准并交付论文", exact=True)).to_be_enabled()
        await expect(page.locator(".approval-decisions")).to_contain_text("返回「论文修订」")
        await page.get_by_label("修改意见", exact=True).fill("浏览器夹具：修订最终论文。")
        await page.get_by_role("button", name="提交修改", exact=True).click()
        await expect(page.locator("#approval-heading")).to_have_text("论文修订")
        await expect(page.locator(".toast")).to_contain_text("将从「论文修订」重新执行")
        # The real Tabs primitive supports keyboard focus and selection.
        flow_tab = page.get_by_role("tab", name="流程", exact=True)
        await flow_tab.focus()
        await page.keyboard.press("ArrowRight")
        literature_tab = page.get_by_role("tab", name="文献", exact=True)
        await expect(literature_tab).to_be_focused()
        await expect(literature_tab).to_have_attribute("aria-selected", "true")
        await page.keyboard.press("End")
        await expect(page.get_by_role("tab", name="设置", exact=True)).to_be_focused()
        await page.keyboard.press("Home")
        await expect(flow_tab).to_be_focused()
        await expect(flow_tab).to_have_attribute("aria-selected", "true")
        # Long content never moves the desktop service status outside the viewport.
        state = waiting()
        state["topic"] = "长主题验证：" + "可复现的研究任务" * 40
        state["stages"][0]["report"]["summary"] = "## 协议检查\n\n保留 **重要结果** 与 [来源](https://example.org/protocol)。\n\n- 独立随机流\n- 配对比较\n\n| 方法 | 误差 |\n| --- | --- |\n| Huber | 1.25 |\n\n```python\nprint('" + "long_value_" * 80 + "')\n```\n\n<img src=x onerror=\"window.__reportInjected=true\">\n\n<script>window.__reportInjected=true</script>"
        state["stages"][0]["report"]["findings"] = [f"**观察 {index}**：" + "长报告布局验证。" * 20 for index in range(35)]
        state["stages"][0]["report"]["checks"][0]["detail"] = ">=2 falsifiable research hypotheses; m < 2 remains distinct from m > 2."
        for width, height in [(1440, 900), (1280, 720)]:
            await page.set_viewport_size({"width": width, "height": height})
            await page.reload()
            report = page.locator(".stage-report")
            await expect(report.get_by_role("heading", name="协议检查", exact=True)).to_be_visible()
            await expect(report.get_by_role("table")).to_contain_text("Huber")
            await expect(report.get_by_role("link", name="来源", exact=True)).to_have_attribute("href", "https://example.org/protocol")
            assert await report.locator("pre code").count() == 1
            assert await report.locator("img, script").count() == 0
            assert await page.evaluate("window.__reportInjected === undefined")
            await expect(report).to_contain_text(">=2 falsifiable research hypotheses; m < 2 remains distinct from m > 2.")
            await expect(report).to_contain_text("观察 34")
            await report.get_by_text("观察 34", exact=False).scroll_into_view_if_needed()
            await assert_shell(page, height)
            await assert_readable_text(page)
            await page.screenshot(path=str(SCREENSHOTS / f"long-report-{width}.png"))
            for tab_name in ["流程", "文献", "实验", "论文", "文件", "记录", "设置"]:
                await page.get_by_role("tab", name=tab_name, exact=True).click()
                assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert await page.evaluate("document.documentElement.scrollHeight <= window.innerHeight")
                await assert_shell(page, height)
            await page.screenshot(path=str(SCREENSHOTS / f"settings-{width}.png"))
        await page.get_by_role("button", name="收起侧栏", exact=True).click()
        await page.get_by_role("button", name="展开侧栏", exact=True).wait_for()
        await expect(page.get_by_role("button", name="ResearchPilot", exact=True).locator("span")).not_to_be_visible()
        await page.wait_for_timeout(350)  # Capture the settled official Sidebar transition.
        await assert_shell(page, 720)
        await page.screenshot(path=str(SCREENSHOTS / "sidebar-collapsed.png"))
        await page.get_by_role("button", name="展开侧栏", exact=True).click()
        # Mobile layout includes complete reports and decisions without page overflow.
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.reload()
        await expect(page.locator("#approval-heading")).to_be_visible()
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile page overflow"
        await page.screenshot(path=str(SCREENSHOTS / "manual-mobile.png"), full_page=True)
        await page.get_by_role("button", name="打开导航", exact=True).click()
        await expect(page.get_by_role("dialog", name="导航", exact=True)).to_be_visible()
        await page.keyboard.press("Escape")
        await expect(page.get_by_role("button", name="打开导航", exact=True)).to_be_focused()
        # This opener unmounts with the Sheet; closing creation must restore
        # focus to the remaining navigation trigger, never the document body.
        await page.get_by_role("button", name="打开导航", exact=True).click()
        await page.get_by_role("dialog", name="导航", exact=True).get_by_role("button", name="新建任务", exact=True).click()
        await expect(page.get_by_role("dialog", name="新建任务", exact=True)).to_be_visible()
        await expect(page.locator("#topic-input")).to_be_focused()
        await page.keyboard.press("Escape")
        await expect(page.get_by_role("dialog", name="新建任务", exact=True)).not_to_be_visible()
        await expect(page.get_by_role("button", name="打开导航", exact=True)).to_be_focused()
        await page.get_by_role("button", name="打开导航", exact=True).click()
        drawer = page.get_by_role("dialog", name="导航", exact=True)
        await drawer.get_by_role("button", name="任务", exact=True).click()
        await expect(drawer).not_to_be_visible()
        await page.locator(".task-title").click()
        await page.get_by_role("tab", name="设置", exact=True).click()
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        await page.screenshot(path=str(SCREENSHOTS / "settings-mobile.png"), full_page=True)
        forbidden = ["研究工作台", "从研究问题开始", "把想法变成可追溯的实验、分析与论文", "本地 CPU 实验", "来源可追溯", "允许人工介入", "让每一步研究都有据可查", "本机服务已连接", "本地科研助手"]
        body_text = await page.locator("body").inner_text()
        assert not any(text in body_text for text in forbidden)
        await assert_readable_text(page)
        # CSV upload is reused when task creation fails; async submission keeps
        # composites disabled and cannot be dismissed with Escape or a close button.
        state = waiting()
        await page.set_viewport_size({"width": 1440, "height": 900})
        await page.goto(base)
        await page.get_by_role("button", name="新建任务", exact=True).click()
        await page.get_by_label("研究主题", exact=True).fill("CSV 创建重试浏览器测试")
        await select_option(page, "数据集", "上传 CSV")
        await select_option(page, "论文语言", "中文")
        await page.get_by_label("CSV 文件", exact=True).set_input_files({"name": "fixture.csv", "mimeType": "text/csv", "buffer": b"feature,outcome\n1,0\n2,1\n"})
        await page.get_by_label("目标列名", exact=True).fill("outcome")
        fail_creation = hold_creation = True
        creation_before = len(creation)
        await page.get_by_role("button", name="创建任务", exact=True).click()
        await asyncio.wait_for(creation_held.wait(), 8)
        for label in ["数据集", "论文语言"]:
            await expect(page.get_by_role("combobox", name=label, exact=True)).to_be_disabled()
        await expect(page.get_by_role("radio", name="手动", exact=True)).to_be_disabled()
        await expect(page.get_by_role("checkbox", name="1. 研究主题", exact=True)).to_be_disabled()
        await expect(page.get_by_role("button", name="关闭新建任务", exact=True)).to_be_disabled()
        await page.keyboard.press("Escape")
        await expect(page.get_by_role("dialog", name="新建任务", exact=True)).to_be_visible()
        creation_release.set()
        await expect(page.get_by_role("alert")).to_contain_text("测试：创建暂不可用")
        await expect(page.get_by_label("目标列名", exact=True)).to_have_value("outcome")
        assert len(uploads) == 1 and len(creation) == creation_before + 1
        await page.get_by_role("button", name="创建任务", exact=True).click()
        await expect(page.locator("#approval-heading")).to_be_visible()
        assert len(uploads) == 1 and len(creation) == creation_before + 2
        assert creation[-1] == creation[-2] and creation[-1]["dataset"] == "upload:csv-fixture"
        assert creation[-1]["language"] == "zh"
        # Cancellation requires an explicit AlertDialog confirmation exactly once.
        await page.get_by_role("button", name="取消", exact=True).click()
        cancel_dialog = page.get_by_role("alertdialog", name="取消任务？", exact=True)
        await expect(cancel_dialog).to_be_visible()
        await page.get_by_role("button", name="继续研究", exact=True).click()
        await expect(cancel_dialog).not_to_be_visible()
        assert not cancellations
        await page.get_by_role("button", name="取消", exact=True).click()
        await page.get_by_role("button", name="确认取消", exact=True).click()
        await asyncio.wait_for(cancel_held.wait(), 8)
        await expect(page.get_by_role("button", name="确认取消", exact=True)).to_be_disabled()
        await page.keyboard.press("Escape")
        await expect(cancel_dialog).to_be_visible()
        assert len(cancellations) == 1
        cancel_release.set()
        await expect(cancel_dialog).not_to_be_visible()
        assert state["status"] == "cancelled" and len(cancellations) == 1
        # Failed-stage revision keeps the selected stage and explicit instruction.
        state = waiting(7)
        state.update(status="failed", pending_approval=None, available_actions=["resume", "intervene", "cancel"])
        state["stages"][7]["status"] = "failed"
        state["stages"][7]["allowed_actions"] = []
        await page.reload()
        await select_option(page, "重新执行阶段", "实验设计")
        await page.get_by_label("修改内容", exact=True).fill("保留原有假设并重新核对实验设计。")
        await page.get_by_role("button", name="提交修改", exact=True).click()
        await expect(page.locator("#approval-heading")).to_have_text("实验设计")
        assert interventions == [{"instruction": "保留原有假设并重新核对实验设计。", "restart_from": "experiment_design"}]
        # Legacy clone is explicit; old runs never acquire new completed stages in the UI.
        state = waiting()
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
    report = {"result": "passed", "origin": base,
              "api_origin": os.environ.get("FRONTEND_TEST_API_ORIGIN", base),
              "checks": ["task search/status filters", "dialog/Select focus and Escape",
                         "mobile drawer-to-dialog focus restoration", "Tabs keyboard navigation",
                         "CSV upload/create retry", "disabled busy controls", "explicit cancellation",
                         "failed-stage rerun selection", "safe rich Markdown", "desktop collapse/mobile Sheet",
                         "create/edit model deadline minutes-to-seconds", "old snapshot/config/draft compatibility",
                         "deadline ranges/integer-seconds validation", "create budgets/review stages",
                         "mode preserves gate", "settings save/conflict/failure",
                         "draft retention across SSE/tabs/navigation", "three viewport stable shell",
                         "auto dataset/manual creation", "8 groups/23 stages", "SSE cursor/no consent",
                         "persistent exact retry", "late snapshot rejected", "pause/resume preserves approval",
                         "PDF selection", "final/history separation", "v2 report-only source/experiment tabs",
                         "final feedback return to revision", "draft/invalidation", "final approval",
                         "390px overflow", "explicit legacy clone"],
              "screenshots": str(SCREENSHOTS), "evidence_scope": "browser/API contract fixtures only"}
    (SCREENSHOTS / "evidence.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
