from __future__ import annotations

import asyncio
import io
import time
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from httpx import ASGITransport, AsyncClient

from researchpilot.api import create_app
from researchpilot.config import Settings
from researchpilot.schemas import RunCreate, RunStatus
from researchpilot.service import ResearchService, ServiceError
from researchpilot.storage import SQLiteStore


def _settings(tmp_path, *, configured: bool = True) -> Settings:
    return Settings(
        project_root=tmp_path.resolve(),
        data_dir=(tmp_path / "data").resolve(),
        api_base="https://provider.example/v1" if configured else None,
        api_key="test-provider-key" if configured else None,
    )


class _NoopEngine:
    async def execute(self, snapshot, store, settings, control, service) -> None:
        return None


class _GateEngine:
    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0

    async def execute(self, snapshot, store, settings, control, service) -> None:
        self.calls += 1
        self.entered.set()
        await asyncio.wait_for(self.release.wait(), timeout=5)
        await service.check_boundary(snapshot.id, "brief", control)
        service.complete_stage(snapshot.id, "brief", "controlled test stage completed")


class _FailingEngine:
    async def execute(self, snapshot, store, settings, control, service) -> None:
        raise ServiceError(
            "fixture_provider_error",
            "Request failed with api_key=sk-" + "B" * 30,
            502,
            True,
        )


class _InterventionRaceEngine:
    def __init__(self) -> None:
        self.first_entered = asyncio.Event()
        self.release_first = asyncio.Event()
        self.second_entered = asyncio.Event()
        self.release_second = asyncio.Event()
        self.calls = 0

    async def execute(self, snapshot, store, settings, control, service) -> None:
        self.calls += 1
        if self.calls == 1:
            service.set_running_stage(snapshot.id, "writing", "writing old revision")
            path = store.run_root(snapshot.id) / "revisions" / "r1" / "paper.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# Old revision", encoding="utf-8")
            service.create_artifact(snapshot.id, 1, "writing", "paper_markdown", path)
            store.update_state(snapshot.id, paper_markdown="# Old revision")
            self.first_entered.set()
            await asyncio.wait_for(self.release_first.wait(), timeout=5)

            # A pending revision must be applied before this old result can commit.
            await service.check_boundary(snapshot.id, "writing", control)
            store.update_state(snapshot.id, paper_markdown="# Stale result")
            service.complete_stage(snapshot.id, "writing", "stale completion")
            return

        self.second_entered.set()
        await asyncio.wait_for(self.release_second.wait(), timeout=5)
        service.complete_stage(snapshot.id, "writing", "new revision completed")


@asynccontextmanager
async def _client(settings: Settings, service: ResearchService) -> AsyncIterator[AsyncClient]:
    await service.start()
    try:
        async with AsyncClient(
            transport=ASGITransport(app=create_app(settings, service=service)),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        await service.stop()


async def _wait_for_status(client: AsyncClient, run_id: str, expected: str, timeout: float = 4.0):
    deadline = time.monotonic() + timeout
    latest = None
    while time.monotonic() < deadline:
        response = await client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        latest = response.json()
        if latest["status"] == expected:
            return latest
        await asyncio.sleep(0.02)
    raise AssertionError(f"run did not reach {expected!r}; last snapshot was {latest!r}")


async def _create_run(client: AsyncClient) -> dict:
    response = await client.post(
        "/api/runs",
        json={"topic": "How missingness changes a small classifier"},
    )
    assert response.status_code == 202
    return response.json()


async def test_api_replays_events_after_cursor_and_excludes_stale_artifacts_from_export(
    tmp_path,
) -> None:
    settings = _settings(tmp_path)
    store = SQLiteStore(settings)
    run = store.create_run(
        RunCreate(topic="A persisted test topic for CPU research"),
        requested_model="gpt-6-astra",
    )
    store.update_run(run.id, status=RunStatus.COMPLETED)
    store.write_artifact(run.id, 1, "literature", "source_json", "literature/sources.json", "[]")
    store.write_artifact(run.id, 1, "plan", "plan_json", "plan/plan.json", '{"models": []}')
    store.create_intervention(run.id, "Change the plan.", "plan")
    store.add_event(run.id, "event_one", {"index": 1})
    store.add_event(run.id, "event_two", {"index": 2})
    store.add_event(run.id, "event_three", {"index": 3})
    service = ResearchService(settings, store=store, engine=_NoopEngine())

    async with _client(settings, service) as client:
        replay = await client.get(f"/api/runs/{run.id}/events?after=1")
        assert replay.status_code == 200
        frames = replay.text
        assert "id: 1\n" not in frames
        assert "id: 2\ndata:" in frames
        assert "id: 3\ndata:" in frames
        assert frames.index("id: 2\n") < frames.index("id: 3\n")

        response = await client.get(f"/api/runs/{run.id}/export")
        assert response.status_code == 200
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            names = set(archive.namelist())

    assert "literature/sources.json" in names
    assert "plan/plan.json" not in names
    assert "researchpilot-run.json" in names


async def test_api_errors_are_typed_and_do_not_expose_provider_secrets(tmp_path) -> None:
    unconfigured = _settings(tmp_path / "unconfigured", configured=False)
    unconfigured_service = ResearchService(unconfigured, engine=_NoopEngine())
    async with _client(unconfigured, unconfigured_service) as client:
        invalid = await client.post("/api/runs", json={"topic": "short"})
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "validation_error"

        unavailable = await client.post(
            "/api/runs", json={"topic": "How missingness changes a small classifier"}
        )
        assert unavailable.status_code == 503
        assert unavailable.json()["error"]["code"] == "provider_not_configured"

        missing = await client.get("/api/runs/unknown-run")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "run_not_found"

    settings = _settings(tmp_path / "configured")
    engine = _FailingEngine()
    service = ResearchService(settings, engine=engine)
    async with _client(settings, service) as client:
        run = await _create_run(client)
        failed = await _wait_for_status(client, run["id"], "failed")

    assert failed["error"]["code"] == "fixture_provider_error"
    assert failed["error"]["recoverable"] is True
    assert "sk-" not in failed["error"]["message"]
    assert "traceback" not in failed["error"]["message"].lower()


async def test_failed_run_can_raise_token_ceiling_with_audit_and_preserved_usage(
    tmp_path,
) -> None:
    settings = _settings(tmp_path)
    service = ResearchService(settings, engine=_FailingEngine())

    async with _client(settings, service) as client:
        run = await _create_run(client)
        failed = await _wait_for_status(client, run["id"], "failed")
        service.update_usage(run_id=run["id"], calls=3, tokens=73_277)

        increased = await client.patch(
            f"/api/runs/{run['id']}/budgets",
            json={"max_tokens": 160_000},
        )
        assert increased.status_code == 200
        result = increased.json()
        assert result["status"] == "failed"
        assert result["budgets"]["max_tokens"] == 160_000
        assert result["usage"] == {"calls": 3, "tokens": 73_277, "cpu_seconds": 0}
        event = service.store.events_after(run["id"], failed["last_event_seq"])[0]
        assert event.kind == "token_budget_increased"
        assert event.payload == {
            "previous_max_tokens": 80_000,
            "new_max_tokens": 160_000,
        }

        unchanged = await client.patch(
            f"/api/runs/{run['id']}/budgets",
            json={"max_tokens": 160_000},
        )
        assert unchanged.status_code == 422
        assert unchanged.json()["error"]["code"] == "token_budget_not_increased"


async def test_unsupported_scope_cannot_be_revised_and_active_budget_cannot_change(
    tmp_path,
) -> None:
    settings = _settings(tmp_path)
    store = SQLiteStore(settings)
    unsupported = store.create_run(
        RunCreate(topic="Design a laboratory process for a new battery chemistry"),
        requested_model="gpt-6-astra",
    )
    store.update_run(
        unsupported.id,
        status=RunStatus.FAILED,
        error={
            "code": "unsupported_research_scope",
            "message": "The selected workflow cannot test this topic.",
            "recoverable": False,
        },
    )
    engine = _GateEngine()
    service = ResearchService(settings, store=store, engine=engine)

    async with _client(settings, service) as client:
        rejected = await client.post(
            f"/api/runs/{unsupported.id}/interventions",
            json={"instruction": "Reframe this topic.", "restart_from": "plan"},
        )
        assert rejected.status_code == 409
        assert rejected.json()["error"]["code"] == "unsupported_research_scope"

        run = await _create_run(client)
        await asyncio.wait_for(engine.entered.wait(), timeout=3)
        rejected_budget = await client.patch(
            f"/api/runs/{run['id']}/budgets",
            json={"max_tokens": 160_000},
        )
        assert rejected_budget.status_code == 409
        assert rejected_budget.json()["error"]["code"] == "invalid_transition"
        engine.release.set()


async def test_pause_resume_and_cancel_are_distinct_persisted_transitions(tmp_path) -> None:
    settings = _settings(tmp_path)
    engine = _GateEngine()
    service = ResearchService(settings, engine=engine)

    async with _client(settings, service) as client:
        run = await _create_run(client)
        await asyncio.wait_for(engine.entered.wait(), timeout=3)

        pausing = await client.post(f"/api/runs/{run['id']}/pause")
        assert pausing.status_code == 200
        assert pausing.json()["status"] == "pausing"
        engine.release.set()
        paused = await _wait_for_status(client, run["id"], "paused")
        assert paused["status"] == "paused"

        resumed = await client.post(f"/api/runs/{run['id']}/resume")
        assert resumed.status_code == 200
        assert resumed.json()["status"] == "queued"
        completed = await _wait_for_status(client, run["id"], "completed")
        assert completed["status"] == "completed"
        assert engine.calls == 2

    cancel_settings = _settings(tmp_path / "cancel")
    cancel_engine = _GateEngine()
    cancel_service = ResearchService(cancel_settings, engine=cancel_engine)
    async with _client(cancel_settings, cancel_service) as client:
        run = await _create_run(client)
        await asyncio.wait_for(cancel_engine.entered.wait(), timeout=3)

        cancel_requested = await client.post(f"/api/runs/{run['id']}/cancel")
        assert cancel_requested.status_code == 200
        assert cancel_requested.json()["status"] != "completed"
        cancel_engine.release.set()
        cancelled = await _wait_for_status(client, run["id"], "cancelled")

    assert cancelled["status"] == "cancelled"
    assert cancelled["status"] != "completed"


async def test_intervention_revision_prevents_inflight_stale_stage_commit(tmp_path) -> None:
    settings = _settings(tmp_path)
    engine = _InterventionRaceEngine()
    service = ResearchService(settings, engine=engine)

    async with _client(settings, service) as client:
        run = await _create_run(client)
        await asyncio.wait_for(engine.first_entered.wait(), timeout=3)

        intervention = await client.post(
            f"/api/runs/{run['id']}/interventions",
            json={"instruction": "Change the experiment plan.", "restart_from": "plan"},
        )
        assert intervention.status_code == 200
        assert intervention.json()["active_revision"] == 2
        pending = await client.post(
            f"/api/runs/{run['id']}/interventions",
            json={"instruction": "Add another change.", "restart_from": "plan"},
        )
        assert pending.status_code == 409
        assert pending.json()["error"]["code"] == "intervention_pending"

        engine.release_first.set()
        await asyncio.wait_for(engine.second_entered.wait(), timeout=4)
        revised = (await client.get(f"/api/runs/{run['id']}")).json()
        writing = next(stage for stage in revised["stages"] if stage["key"] == "writing")
        old_artifact = next(
            item for item in revised["artifacts"] if item["kind"] == "paper_markdown"
        )
        assert revised["active_revision"] == 2
        assert revised["paper_markdown"] is None
        assert writing["status"] == "stale"
        assert old_artifact["revision_id"] == 1
        assert old_artifact["state"] == "stale"

        engine.release_second.set()
        completed = await _wait_for_status(client, run["id"], "completed")

    assert completed["active_revision"] == 2
