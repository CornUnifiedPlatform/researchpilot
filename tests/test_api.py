from __future__ import annotations

import asyncio
import io
import uuid
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from httpx import ASGITransport, AsyncClient

from researchpilot.api import create_app
from researchpilot.config import Settings
from researchpilot.schemas import RunCreate, RunStatus
from researchpilot.service import ResearchService, ServiceError
from researchpilot.storage import SQLiteStore
from researchpilot.workflow import RuntimeOutcome


def _settings(tmp_path, *, configured=True):
    return Settings(
        project_root=tmp_path.resolve(),
        data_dir=(tmp_path / "data").resolve(),
        api_base="https://provider.example/v1" if configured else None,
        api_key="test-provider-key" if configured else None,
    )


class _StageEngine:
    async def execute(self, snapshot, store, settings, control, service):
        stage = store.get_run_state(snapshot.id)["next_stage"]
        execution = uuid.uuid4().hex
        control.attempt_id = execution
        workspace = store.run_root(snapshot.id) / "attempts" / execution
        workspace.mkdir(parents=True)
        store.begin_execution(snapshot.id, stage, execution, workspace)
        output = workspace / "result.txt"
        output.write_text("Controlled report; only transport/state are tested here.")
        return RuntimeOutcome(
            store.commit_stage_result(
                snapshot.id,
                execution,
                {"summary": "Controlled research result", "outputs": [{"path": str(output)}]},
            )
        )


class _FailingEngine:
    async def execute(self, *args):
        raise ServiceError(
            "fixture_provider_error", "Request failed with api_key=sk-" + "B" * 30, 502, True
        )


@asynccontextmanager
async def _client(settings, service) -> AsyncIterator[AsyncClient]:
    await service.start()
    try:
        async with AsyncClient(
            transport=ASGITransport(app=create_app(settings, service=service)),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        await service.stop()


async def _wait(client, run_id, status):
    for _ in range(200):
        response = await client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        if response.json()["status"] == status:
            return response.json()
        await asyncio.sleep(0.01)
    raise AssertionError(response.json())


async def _create(client, **kwargs):
    response = await client.post(
        "/api/runs",
        json={
            "topic": "Compare numerical integration stability on smooth ODEs",
            "mode": "manual",
            **kwargs,
        },
    )
    assert response.status_code == 202
    return response.json()


def _decision(run):
    gate = run["pending_approval"]
    return {
        "approval_id": gate["id"],
        "execution_id": gate["execution_id"],
        "expected_revision": gate["revision_id"],
        "idempotency_key": uuid.uuid4().hex,
    }


async def test_api_catalog_and_all_stage_fields_match_backend_contract(tmp_path):
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_StageEngine())
    async with _client(settings, service) as client:
        catalog = (await client.get("/api/workflow")).json()
        assert catalog["workflow_version"] == "autoresearchclaw-23-v1"
        assert len(catalog["stages"]) == 23
        assert len(catalog["phases"]) == 8
        config = (await client.get("/api/config/public")).json()
        assert config["default_budgets"] == {
            "max_calls": 128,
            "max_tokens": 800000,
            "cpu_seconds": 3600,
            "model_timeout_seconds": 900,
        }
        assert config["datasets"][0]["id"] == "auto"
        run = await _create(client, mode="guided")
        assert run["mode"] == "manual"
        assert run["dataset"] == "auto"
        pending = await _wait(client, run["id"], "waiting_for_user")
        stage = (await client.get(f"/api/runs/{run['id']}/stages/topic_init")).json()
        assert stage["report"]["id"] == pending["pending_approval"]["report_id"]
        assert stage["allowed_actions"] == ["approve", "revise"]
        assert "approve" in pending["available_actions"]
        assert (await client.get(f"/api/runs/{run['id']}/deliverables")).json() == pending[
            "deliverables"
        ]
        assert (await client.get(f"/api/runs/{run['id']}/stages/not-a-stage")).status_code == 404


async def test_explicit_approve_revise_idempotency_and_no_resume_as_approval(tmp_path):
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_StageEngine())
    async with _client(settings, service) as client:
        run = await _create(client)
        first = await _wait(client, run["id"], "waiting_for_user")
        resumed = await client.post(f"/api/runs/{run['id']}/resume")
        assert resumed.status_code == 409
        assert resumed.json()["error"]["code"] == "stage_approval_required"
        command = _decision(first)
        command["instruction"] = "Narrow the research question to stiffness."
        revised = await client.post(f"/api/runs/{run['id']}/stages/topic_init/revise", json=command)
        assert revised.status_code == 200
        assert revised.json()["run"]["active_revision"] == 2
        replay = await client.post(f"/api/runs/{run['id']}/stages/topic_init/revise", json=command)
        assert replay.json()["replayed"] is True
        assert replay.json()["command_id"] == revised.json()["command_id"]
        current = await _wait(client, run["id"], "waiting_for_user")
        assert current["pending_approval"]["id"] != first["pending_approval"]["id"]
        stale = await client.post(
            f"/api/runs/{run['id']}/stages/topic_init/approve", json=_decision(first)
        )
        assert stale.status_code == 409
        approved = await client.post(
            f"/api/runs/{run['id']}/stages/topic_init/approve", json=_decision(current)
        )
        assert approved.status_code == 200
        next_stage = await _wait(client, run["id"], "waiting_for_user")
        assert next_stage["pending_approval"]["stage"] == "problem_decompose"
        assert next_stage["stages"][0]["approval_status"] == "approved"


async def test_pause_restores_pending_token_and_cancel_is_immediate(tmp_path):
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_StageEngine())
    async with _client(settings, service) as client:
        run = await _create(client)
        first = await _wait(client, run["id"], "waiting_for_user")
        paused = await client.post(f"/api/runs/{run['id']}/pause")
        assert paused.json()["status"] == "paused"
        assert paused.json()["pending_approval"] == first["pending_approval"]
        assert "approve" not in paused.json()["available_actions"]
        resumed = await client.post(f"/api/runs/{run['id']}/resume")
        assert resumed.json()["status"] == "waiting_for_user"
        cancelled = await client.post(f"/api/runs/{run['id']}/cancel")
        assert cancelled.json()["status"] == "cancelled"
        stale = await client.post(
            f"/api/runs/{run['id']}/stages/topic_init/approve", json=_decision(first)
        )
        assert stale.status_code == 409


async def test_sse_cursor_uses_maximum_header_and_query_and_snapshot_is_consistent(tmp_path):
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_StageEngine())
    async with _client(settings, service) as client:
        run = await _create(client)
        waiting = await _wait(client, run["id"], "waiting_for_user")
        cancelled = (await client.post(f"/api/runs/{run['id']}/cancel")).json()
        cursor = waiting["last_event_seq"]
        response = await client.get(
            f"/api/runs/{run['id']}/events?after=0", headers={"Last-Event-ID": str(cursor)}
        )
        assert f"id: {cursor}\n" not in response.text
        assert f"id: {cancelled['last_event_seq']}\n" in response.text
        assert max(event["seq"] for event in cancelled["events"]) == cancelled["last_event_seq"]
        response = await client.get(
            f"/api/runs/{run['id']}/events?after={cancelled['last_event_seq']}",
            headers={"Last-Event-ID": "1"},
        )
        assert response.text == ""


async def test_legacy_read_export_and_explicit_clone_preserve_original(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings)
    legacy = store.create_run(
        RunCreate(topic="A historical research paper on numerical methods"),
        "old-model",
        workflow_version="legacy-8-v1",
    )
    store.update_run(legacy.id, status=RunStatus.COMPLETED)
    old = store.write_artifact(
        legacy.id, 1, "writing", "paper_markdown", "paper.md", "# Historical draft"
    )
    service = ResearchService(settings, store=store, engine=_StageEngine())
    async with _client(settings, service) as client:
        loaded = (await client.get(f"/api/runs/{legacy.id}")).json()
        assert len(loaded["stages"]) == 8
        assert loaded["available_actions"] == ["clone", "download_history"]
        rejected = await client.post(f"/api/runs/{legacy.id}/resume")
        assert rejected.json()["error"]["code"] == "legacy_workflow_requires_upgrade"
        data = await client.get(f"/api/runs/{legacy.id}/export")
        with zipfile.ZipFile(io.BytesIO(data.content)) as archive:
            assert archive.read("paper.md") == b"# Historical draft"
        assert (await client.get(old.download_url)).content == b"# Historical draft"
        cloned = (await client.post(f"/api/runs/{legacy.id}/clone")).json()
        assert cloned["parent_run_id"] == legacy.id
        assert len(cloned["stages"]) == 23
        assert all(stage["status"] == "pending" for stage in cloned["stages"])
        assert len((await client.get(f"/api/runs/{legacy.id}")).json()["stages"]) == 8
        await client.post(f"/api/runs/{cloned['id']}/cancel")


async def test_new_export_is_blocked_and_history_accessible_until_final_gate(tmp_path):
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_StageEngine())
    async with _client(settings, service) as client:
        run = await _create(client)
        pending = await _wait(client, run["id"], "waiting_for_user")
        response = await client.get(f"/api/runs/{run['id']}/export")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "publication_not_ready"
        history = (await client.get(f"/api/runs/{run['id']}/artifacts?view=history")).json()
        assert history["artifacts"] == pending["artifacts"]
        assert (await client.get(history["artifacts"][0]["download_url"])).status_code == 200


async def test_errors_and_budget_updates_are_typed_and_redacted(tmp_path):
    unconfigured = _settings(tmp_path / "missing", configured=False)
    async with _client(
        unconfigured, ResearchService(unconfigured, engine=_StageEngine())
    ) as client:
        assert (await client.post("/api/runs", json={"topic": "short"})).status_code == 422
        response = await client.post("/api/runs", json={"topic": "A valid research topic"})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "provider_not_configured"
        assert (await client.get("/api/runs/unknown")).status_code == 404
    settings = _settings(tmp_path / "configured")
    service = ResearchService(settings, engine=_FailingEngine())
    async with _client(settings, service) as client:
        run = await _create(
            client, budgets={"max_calls": 128, "max_tokens": 80000, "cpu_seconds": 3600}
        )
        failed = await _wait(client, run["id"], "failed")
        assert failed["error"]["code"] == "fixture_provider_error"
        assert "sk-" not in str(failed)
        service.update_usage(run["id"], calls=3, tokens=73277)
        response = await client.patch(f"/api/runs/{run['id']}/budgets", json={"max_tokens": 160000})
        assert response.status_code == 200
        assert response.json()["usage"]["tokens"] == 73277
        assert response.json()["budgets"]["max_tokens"] == 160000
        unchanged = await client.patch(
            f"/api/runs/{run['id']}/budgets", json={"max_tokens": 160000}
        )
        assert unchanged.status_code == 422


async def test_long_stage_failure_reason_survives_api_round_trip(tmp_path):
    settings = _settings(tmp_path)
    reason = "Topic-experiment misalignment: the saved results need protocol review. "
    evidence = "The scientific design is aligned, but output metadata needs correction. " * 14
    action = "Check the result serialization against the recorded execution."

    class LongFailingEngine:
        async def execute(self, *args):
            raise ServiceError(
                "scientific_stage_failed",
                f"{reason}{evidence}api_key={settings.api_key}; password=private-value; {action}",
                500,
                True,
            )

    service = ResearchService(settings, engine=LongFailingEngine())
    async with _client(settings, service) as client:
        run = await _create(client)
        failed = await _wait(client, run["id"], "failed")
        assert failed["error"]["code"] == "scientific_stage_failed"
        assert failed["error"]["message"].startswith(reason + evidence)
        assert failed["error"]["message"].endswith(action)
        assert settings.api_key not in str(failed)
        assert "private-value" not in str(failed)

        reloaded = (await client.get(f"/api/runs/{run['id']}")).json()
        assert reloaded["error"] == failed["error"]


async def test_settings_api_preserves_pending_approval_and_detects_conflicts(tmp_path):
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_StageEngine())
    async with _client(settings, service) as client:
        run = await _create(
            client,
            mode="auto",
            review_stages=["search_strategy", "topic_init"],
            budgets={"model_timeout_seconds": 600},
        )
        assert run["review_stages"] == ["topic_init", "search_strategy"]
        assert run["settings_version"] == 0
        assert run["budgets"]["model_timeout_seconds"] == 600
        first = await _wait(client, run["id"], "waiting_for_user")
        settings_url = f"/api/runs/{run['id']}/settings"
        payload = {
            "expected_settings_version": 0,
            "mode": "manual",
            "review_stages": ["search_strategy"],
            "budgets": {
                "max_calls": 64,
                "max_tokens": 120000,
                "cpu_seconds": 90,
                "model_timeout_seconds": 1200,
            },
        }
        response = await client.patch(settings_url, json=payload)
        assert response.status_code == 200
        changed = response.json()
        assert changed["settings_version"] == 1
        assert changed["budgets"] == payload["budgets"]
        assert changed["pending_approval"] == first["pending_approval"]
        assert changed["status"] == "waiting_for_user"
        assert (await client.get(f"/api/runs/{run['id']}")).json()["budgets"] == changed["budgets"]
        stale = await client.patch(settings_url, json=payload)
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "settings_conflict"
        changed = (
            await client.patch(settings_url, json={"expected_settings_version": 1, "mode": "auto"})
        ).json()
        assert changed["review_stages"] == ["search_strategy"]
        assert changed["pending_approval"] == first["pending_approval"]
        assert (await client.post(f"/api/runs/{run['id']}/resume")).status_code == 409
        approved = await client.post(
            f"/api/runs/{run['id']}/stages/topic_init/approve", json=_decision(first)
        )
        assert approved.status_code == 200
        second = await _wait(client, run["id"], "waiting_for_user")
        assert second["pending_approval"]["stage"] == "search_strategy"
        assert second["stages"][1]["approval_status"] == "not_required"
        await client.post(f"/api/runs/{run['id']}/cancel")
        rejected = await client.patch(
            settings_url, json={"expected_settings_version": 2, "mode": "manual"}
        )
        assert rejected.status_code == 409
        assert rejected.json()["error"]["code"] == "invalid_transition"


async def test_large_budgets_roundtrip_without_resetting_usage_or_approval(tmp_path):
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_StageEngine())
    limits = {
        "max_calls": 1_024_000,
        "max_tokens": 8_000_000_000,
        "cpu_seconds": 28_800_000,
        "model_timeout_seconds": 1_800_000,
    }
    async with _client(settings, service) as client:
        run = await _create(client, budgets=limits)
        pending = await _wait(client, run["id"], "waiting_for_user")
        service.store.add_usage(run["id"], calls=49, tokens=738081, cpu_seconds=7)
        larger = {key: value * 1000 for key, value in limits.items()}
        response = await client.patch(
            f"/api/runs/{run['id']}/settings",
            json={"expected_settings_version": 0, "budgets": larger},
        )
        assert response.status_code == 200
        changed = response.json()
        assert changed["budgets"] == larger
        assert changed["settings_version"] == 1
        assert changed["pending_approval"] == pending["pending_approval"]
        assert changed["usage"] == {"calls": 49, "tokens": 738081, "cpu_seconds": 7}
        reopened = SQLiteStore(settings).get_snapshot(run["id"])
        assert reopened.budgets.model_dump() == larger
        assert reopened.status == "waiting_for_user"
        assert (await client.get(f"/api/runs/{run['id']}")).json() == changed


async def test_settings_api_validation_metadata_and_legacy_mutation(tmp_path):
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_StageEngine())
    async with _client(settings, service) as client:
        run = await _create(client)
        await _wait(client, run["id"], "waiting_for_user")
        url = f"/api/runs/{run['id']}/settings"
        for invalid in (
            {"mode": "auto"},
            {"expected_settings_version": True, "mode": "auto"},
            {"expected_settings_version": 0},
            {"expected_settings_version": 0, "review_stages": ["topic_init", "topic_init"]},
            {"expected_settings_version": 0, "budgets": {"max_calls": 20.0}},
            {"expected_settings_version": 0, "budgets": {"max_tokens": "2000"}},
            {"expected_settings_version": 0, "budgets": {"cpu_seconds": None}},
            {
                "expected_settings_version": 0,
                "mode": "auto",
                "budgets": {"model_timeout_seconds": 900.0},
            },
            {
                "expected_settings_version": 0,
                "mode": "auto",
                "budgets": {"model_timeout_seconds": "1801"},
            },
            {
                "expected_settings_version": 0,
                "mode": "auto",
                "budgets": {"model_timeout_seconds": 59},
            },
            {
                "expected_settings_version": 0,
                "mode": "auto",
                "budgets": {"model_timeout_seconds": True},
            },
        ):
            response = await client.patch(url, json=invalid)
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "validation_error"
        unchanged = service.get_run(run["id"])
        assert unchanged.settings_version == 0
        assert unchanged.mode == "manual"
        assert unchanged.budgets.model_timeout_seconds == 900
        config = (await client.get("/api/config/public")).json()
        assert config["budget_limits"] == {
            "max_calls": {"min": 4},
            "max_tokens": {"min": 1000},
            "cpu_seconds": {"min": 30},
            "model_timeout_seconds": {"min": 60},
        }
        missing = await client.patch(
            "/api/runs/unknown/settings", json={"expected_settings_version": 0, "mode": "auto"}
        )
        assert missing.status_code == 404
        legacy = service.store.create_run(
            RunCreate(topic="Legacy settings compatibility"),
            "fixture",
            workflow_version="legacy-8-v1",
        )
        response = await client.patch(
            f"/api/runs/{legacy.id}/settings",
            json={"expected_settings_version": 0, "mode": "manual"},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "legacy_workflow_requires_upgrade"
        service.store.update_run(legacy.id, status="completed")
        response = await client.patch(f"/api/runs/{legacy.id}/budgets", json={"max_tokens": 900000})
        assert response.status_code == 200
        assert response.json()["settings_version"] == 1
        assert response.json()["status"] == "completed"


async def test_configured_cors_supports_separate_frontend_budget_commands(tmp_path):
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_StageEngine())
    async with _client(settings, service) as client:
        response = await client.options(
            "/api/runs/test/budgets",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "PATCH"},
        )
        assert response.status_code == 200
        assert "PATCH" in response.headers["access-control-allow-methods"]


async def test_final_package_pdf_and_previous_reports_are_downloadable(tmp_path):
    from test_workflow_v2 import new_run, through

    settings = _settings(tmp_path)
    store = SQLiteStore(settings)
    run = new_run(store)
    final = through(store, run.id, "citation_verify")
    service = ResearchService(settings, store=store, engine=_StageEngine())
    async with _client(settings, service) as client:
        response = await client.get(f"/api/runs/{run.id}/export")
        assert response.status_code == 200
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            assert "paper.pdf" in archive.namelist()
            assert all(not name.startswith("attempts/") for name in archive.namelist())
        pdf = await client.get(final.deliverables.primary_pdf.preview_url)
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.headers["content-disposition"].startswith("inline;")
        assert pdf.content.startswith(b"%PDF-")
        report = await client.get(f"/api/runs/{run.id}/stages/topic_init/executions")
        history = report.json()["executions"]
        assert len(history) == 1
        assert history[0]["report"]["stage"] == "topic_init"
        assert "workspace" not in history[0]
