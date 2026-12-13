from __future__ import annotations

import asyncio
from pathlib import Path

from researchpilot.agents.research_runtime import ResearchWorkflowEngine
from researchpilot.config import Settings
from researchpilot.schemas import RunCreate, RunSettingsPatch
from researchpilot.service import ResearchService
from researchpilot.storage import SQLiteStore
from test_workflow_v2 import candidate_fixture, new_run, through, until


class Role:
    def __init__(self, snapshot, store, settings, control, service):
        self.snapshot = snapshot
        assert snapshot.current_stage
        assert control.attempt_id == next(
            item.execution_id for item in snapshot.stages if item.key == snapshot.current_stage
        )

    async def chat(self, payload):
        return {"content": "Controlled role answer", "model": "fixture-model"}


def result(context, summary="Controlled stage"):
    path = Path(context["workspace"]) / "result.json"
    path.write_text("{}")
    return {"summary": summary, "outputs": [{"path": str(path), "kind": "test"}]}


async def test_real_runtime_ports_keep_publication_manifest_and_exact_owning_workspace(tmp_path):
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    store = SQLiteStore(settings)
    run = new_run(store)
    through(store, run.id, "knowledge_archive")
    seen = {}

    class Publisher:
        async def prepare(self, context, *, compile_document):
            assert context["inputs"] == {"manuscript": "declared-source"}
            assert isinstance(context["dependency_inputs"], list)
            seen["prepare_workspace"] = context["workspace"]
            candidate = candidate_fixture(Path(context["workspace"]))
            return {**result(context), "publication_candidate": candidate}

        async def verify(self, context):
            assert context["candidate_workspace"] == seen["prepare_workspace"]
            assert context["workspace"] != context["candidate_workspace"]
            candidate = dict(context["candidate"], verified=True)
            return {**result(context), "publication_candidate": candidate}

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            stage = context["stage"]
            assert not cancelled()
            assert context["model"] == "fixture-model"
            if stage == "export_publish":
                return await request(
                    "publication_prepare", {"inputs": {"manuscript": "declared-source"}}
                )
            return await request("publication_verify", {})

    engine = ResearchWorkflowEngine(adapter=Adapter(), role_factory=Role, publisher=Publisher())
    service = ResearchService(settings, store=store, engine=engine)
    await service.start()
    try:
        prepared = await until(service, run.id, "waiting_for_user")
        assert prepared.pending_approval.stage == "export_publish"
        from test_workflow_v2 import approval

        service.decide_stage(run.id, "export_publish", approval(prepared), revise=False)
        verified = await until(service, run.id, "waiting_for_user")
        assert verified.pending_approval.stage == "citation_verify"
        service.decide_stage(run.id, "citation_verify", approval(verified), revise=False)
        assert service.get_run(run.id).status == "completed"
    finally:
        await service.stop()


async def test_execution_failure_is_charged_and_typed_with_failed_report(tmp_path):
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    seen = {}

    class ExecutionError(Exception):
        code = "execution_fixture_failure"
        recoverable = True

    class Isolation:
        async def run_project(self, payload, *, workspace, cancelled):
            seen["timeout"] = payload["timeout_seconds"]
            await asyncio.sleep(0.01)
            raise ExecutionError("Controlled isolated execution failed")

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            await request(
                "execute",
                {
                    "project_dir": context["workspace"],
                    "entry_point": "main.py",
                    "timeout_seconds": 99999,
                },
            )
            return result(context)

    engine = ResearchWorkflowEngine(
        adapter=Adapter(), role_factory=Role, execution_service=Isolation()
    )
    service = ResearchService(settings, engine=engine)
    await service.start()
    try:
        run = service.create_run(
            RunCreate(
                topic="Controlled execution failure study",
                mode="manual",
                budgets={"cpu_seconds": 30},
            )
        )
        failed = await until(service, run.id, "failed")
        assert failed.error.code == "execution_fixture_failure"
        assert failed.usage["cpu_seconds"] >= 1
        assert seen["timeout"] == 30
        assert failed.stages[0].report.checks[0].status == "failed"
        assert any(event.kind == "execution_usage" for event in failed.events)
    finally:
        await service.stop()


async def test_budget_raise_during_cpu_operation_affects_only_the_next_allocation(tmp_path):
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    started = asyncio.Event()
    release = asyncio.Event()
    timeouts = []

    class Isolation:
        async def run_project(self, payload, *, workspace, cancelled):
            timeouts.append(payload["timeout_seconds"])
            if len(timeouts) == 1:
                started.set()
                await release.wait()
                assert payload["timeout_seconds"] == 30
            return {"elapsed_seconds": 5}

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            for _ in range(2):
                await request("execute", {"timeout_seconds": 99999})
            return result(context)

    service = ResearchService(
        settings,
        engine=ResearchWorkflowEngine(
            adapter=Adapter(), role_factory=Role, execution_service=Isolation()
        ),
    )
    await service.start()
    try:
        run = service.create_run(
            RunCreate(
                topic="Controlled live execution budget changes",
                mode="manual",
                budgets={"cpu_seconds": 30},
            )
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        changed = service.update_settings(
            run.id, RunSettingsPatch(expected_settings_version=0, budgets={"cpu_seconds": 60})
        )
        assert changed.status == "running"
        assert changed.usage["cpu_seconds"] == 0
        release.set()
        pending = await until(service, run.id, "waiting_for_user")
        assert timeouts == [30, 55]
        assert pending.usage["cpu_seconds"] == 10
        assert pending.budgets.cpu_seconds == 60
    finally:
        release.set()
        await service.stop()


async def test_execution_default_uses_task_allowance_instead_of_service_timeout(tmp_path):
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    timeouts = []

    class Isolation:
        async def run_project(self, payload, *, workspace, cancelled):
            timeouts.append(payload["timeout_seconds"])
            return {"elapsed_seconds": 5}

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            assert context["budgets"]["cpu_seconds"] == 28_800_000
            await request("execute", {})
            await request("execute", {"timeout_seconds": 6000})
            await request("execute", {})
            return result(context)

    service = ResearchService(
        settings,
        engine=ResearchWorkflowEngine(
            adapter=Adapter(), role_factory=Role, execution_service=Isolation()
        ),
    )
    await service.start()
    try:
        run = service.create_run(RunCreate(
            topic="Large CPU allocation through runtime", mode="manual",
            budgets={"cpu_seconds": 28_800_000},
        ))
        pending = await until(service, run.id, "waiting_for_user")
        assert timeouts == [28_800_000, 6000, 28_799_990]
        assert pending.usage["cpu_seconds"] == 15
    finally:
        await service.stop()


async def test_revised_worker_releases_old_attempt_before_waiting_budget_reduction(tmp_path):
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    started = asyncio.Event()
    release = asyncio.Event()
    executions = []

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            executions.append(context["execution_id"])
            if len(executions) == 1:
                started.set()
                await release.wait()
                assert cancelled()
            return result(context)

    service = ResearchService(
        settings, engine=ResearchWorkflowEngine(adapter=Adapter(), role_factory=Role)
    )
    await service.start()
    try:
        run = service.create_run(
            RunCreate(topic="Revise a running controlled study", mode="manual")
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        changed = service.intervene(run.id, "Narrow the research question", "topic_init")
        assert changed.active_revision == 2
        release.set()
        pending = await until(service, run.id, "waiting_for_user")
        assert len(executions) == 2
        assert pending.pending_approval.execution_id == executions[1]
        assert pending.pending_approval.revision_id == 2
        assert all(artifact.execution_id != executions[0] for artifact in pending.artifacts)
        history = service.store.execution_history(run.id, "topic_init")
        assert {item["id"]: item["status"] for item in history} == {
            executions[0]: "interrupted",
            executions[1]: "completed",
        }
        reduced = service.update_settings(
            run.id, RunSettingsPatch(expected_settings_version=0, budgets={"cpu_seconds": 60})
        )
        assert reduced.budgets.cpu_seconds == 60
        assert reduced.pending_approval == pending.pending_approval
        assert reduced.status == "waiting_for_user"
        assert reduced.usage == pending.usage
    finally:
        release.set()
        await service.stop()


async def test_upload_reaches_core_as_selected_source_without_dirtying_attempt(tmp_path):
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    store = SQLiteStore(settings)
    upload = store.save_upload("data.csv", b"x,y\n1,2\n", 1, ["x", "y"], "y")

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            workspace = Path(context["workspace"])
            assert list(workspace.iterdir()) == []
            assert not Path(context["dataset_path"]).is_relative_to(workspace)
            assert Path(context["dataset_path"]).read_bytes() == b"x,y\n1,2\n"
            assert context["target_column"] == "y"
            answer = await request("model", {"messages": [{"role": "user", "content": "Review"}]})
            return result(context, answer["content"])

    engine = ResearchWorkflowEngine(adapter=Adapter(), role_factory=Role)
    service = ResearchService(settings, store=store, engine=engine)
    await service.start()
    try:
        run = service.create_run(
            RunCreate(
                topic="Controlled uploaded data workflow",
                dataset=f"upload:{upload['id']}",
                mode="manual",
            )
        )
        waiting = await until(service, run.id, "waiting_for_user")
        assert waiting.stages[0].report.summary == "Controlled role answer"
    finally:
        await service.stop()


async def test_core_evidence_failure_becomes_approved_repair_routing(tmp_path):
    from researchpilot.integrations.autoresearchclaw import CoreStageError
    from test_workflow_v2 import approval

    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    store = SQLiteStore(settings)
    run = new_run(store)
    through(store, run.id, "paper_revision")

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            if context["stage"] == "paper_revision":
                assert context["routing_feedback"][0]["origin_stage"] == "quality_gate"
                assert "Revise claim" in "\n".join(context["instructions"])
                return result(context, "Claim correction addressed")
            repair = result(context, "Measured claim is unsupported")
            repair["checks"] = [
                {"name": "evidence_audit", "status": "failed", "detail": "Revise claim"}
            ]
            repair["decision"] = {
                "action": "refine",
                "restart_from": "paper_revision",
                "reason": "Revise claim",
            }
            raise CoreStageError(
                "Evidence review failed", code="evidence_audit_failed", details={"result": repair}
            )

    service = ResearchService(
        settings, store=store, engine=ResearchWorkflowEngine(adapter=Adapter(), role_factory=Role)
    )
    await service.start()
    try:
        pending = await until(service, run.id, "waiting_for_user")
        assert pending.pending_approval.stage == "quality_gate"
        assert pending.stages[19].report.checks[0].status == "failed"
        assert pending.status != "completed"
    finally:
        await service.stop()
    store.decide_stage(run.id, "quality_gate", approval(pending), revise=False)
    assert store.get_snapshot(run.id).current_stage == "paper_revision"
    assert store.get_snapshot(run.id).deliverables.status == "unavailable"
    await service.start()
    try:
        repaired = await until(service, run.id, "waiting_for_user")
        assert repaired.pending_approval.stage == "paper_revision"
        assert repaired.stages[18].report.summary == "Claim correction addressed"
    finally:
        await service.stop()
