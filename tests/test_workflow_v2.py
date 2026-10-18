from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from researchpilot.config import Settings
from researchpilot.schemas import RunCreate, StageDecision
from researchpilot.service import ResearchService
from researchpilot.storage import SQLiteStore
from researchpilot.workflow import (
    LEGACY_WORKFLOW_VERSION,
    STAGE_KEYS,
    RuntimeOutcome,
    WorkflowConflict,
)


@pytest.fixture
def store(tmp_path):
    return SQLiteStore(Settings(project_root=tmp_path, data_dir=tmp_path / "data"))


def new_run(store, *, mode="manual"):
    return store.create_run(
        RunCreate(topic="Compare numerical integration convergence on smooth ODEs", mode=mode),
        "fixture-model",
    )


def begin(store, run_id, stage):
    assert store.claim_run(run_id)
    execution = uuid.uuid4().hex
    workspace = store.run_root(run_id) / "attempts" / execution
    workspace.mkdir(parents=True)
    context = store.begin_execution(run_id, stage, execution, workspace)
    return execution, workspace, context


def candidate_fixture(workspace):
    root = workspace / "candidate"
    data = {
        "paper.pdf": b"%PDF-1.4\nfixture validated by fake compiler\n%%EOF",
        "paper-source/paper.tex": b"document",
        "code/reproduce.py": b"print(1)",
        "data/results.json": b'{"measured": 1}',
        "README.md": b"python code/reproduce.py",
        "manifest.json": b'{"files": []}',
    }
    files = []
    for name, content in data.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        files.append(
            {
                "path": str(path),
                "logical_path": name,
                "role": "paper" if name == "paper.pdf" else "research_output",
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    return {
        "id": uuid.uuid4().hex,
        "root": str(root),
        "document_digest": "fixed",
        "primary_pdf_path": "paper.pdf",
        "files": files,
        "checks": [
            {
                "name": "fixture_compilation",
                "status": "passed",
                "detail": "Fixture only, not real scientific validation",
            }
        ],
        "verified": False,
        "unresolved_issues": [],
    }


def produce(store, run_id, stage, *, decision=None):
    execution, workspace, context = begin(store, run_id, stage)
    output = workspace / f"stage-{STAGE_KEYS.index(stage) + 1:02d}" / "result.json"
    output.parent.mkdir()
    output.write_text(json.dumps({"stage": stage, "instructions": context["instructions"]}))
    result = {
        "summary": f"Recorded fixture output for {stage}",
        "findings": ["measured fixture"],
        "outputs": [{"path": str(output), "kind": "research_output"}],
        "checks": [{"name": "fixture", "status": "passed", "detail": "Controlled stage"}],
    }
    if stage == "export_publish":
        result["publication_candidate"] = candidate_fixture(workspace)
    elif stage == "citation_verify":
        candidate = store.current_candidate(run_id)
        candidate["verified"] = True
        result["publication_candidate"] = candidate
    if decision:
        result["decision"] = decision
    outcome = store.commit_stage_result(run_id, execution, result)
    return store.get_snapshot(run_id), outcome


def approval(snapshot, *, instruction=None, key=None):
    gate = snapshot.pending_approval
    return StageDecision(
        approval_id=gate.id,
        expected_revision=gate.revision_id,
        execution_id=gate.execution_id,
        idempotency_key=key or uuid.uuid4().hex,
        instruction=instruction,
    )


def approve(store, snapshot):
    return store.decide_stage(
        snapshot.id, snapshot.pending_approval.stage, approval(snapshot), revise=False
    )


def through(store, run_id, last):
    for stage in STAGE_KEYS[: STAGE_KEYS.index(last) + 1]:
        snapshot, _ = produce(store, run_id, stage)
        if snapshot.pending_approval:
            approve(store, snapshot)
    return store.get_snapshot(run_id)


def test_all_23_manual_boundaries_and_atomic_final_publication(store):
    run = new_run(store)
    for number, stage in enumerate(STAGE_KEYS):
        snapshot, outcome = produce(store, run.id, stage)
        assert outcome == "waiting"
        assert snapshot.status == "waiting_for_user"
        assert snapshot.pending_approval.stage == stage
        assert sum(item.status == "completed" for item in snapshot.stages) == number
        assert snapshot.deliverables.status != "ready"
        with pytest.raises(WorkflowConflict, match="resume does not approve"):
            store.control_run(run.id, "resume")
        old = snapshot.pending_approval.id
        assert SQLiteStore(store.settings).recover_incomplete() == []
        assert store.get_snapshot(run.id).pending_approval.id == old
        command = approval(snapshot)
        first = store.decide_stage(run.id, stage, command, revise=False)
        seq = store.get_snapshot(run.id).last_event_seq
        assert store.decide_stage(run.id, stage, command, revise=False) == (first[0], True)
        assert store.get_snapshot(run.id).last_event_seq == seq
    final = store.get_snapshot(run.id)
    assert final.status == "completed"
    assert final.deliverables.status == "ready"
    assert final.pending_approval is None
    assert final.deliverables.primary_pdf.preview_url.endswith("?inline=true")
    assert [event.kind for event in final.events][-3:] == [
        "stage_approved",
        "publication_ready",
        "run_completed",
    ]
    assert {name for _, name in store.publication_files(run.id)} == {
        "paper.pdf",
        "paper-source/paper.tex",
        "code/reproduce.py",
        "data/results.json",
        "README.md",
        "manifest.json",
    }


def test_duplicate_and_racing_decisions_across_connections(store):
    run = new_run(store)
    snapshot, _ = produce(store, run.id, STAGE_KEYS[0])
    command = approval(snapshot)

    def act(_):
        return SQLiteStore(store.settings).decide_stage(
            run.id, STAGE_KEYS[0], command, revise=False
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(act, range(2)))
    assert outcomes[0][0] == outcomes[1][0]
    assert sorted(outcome[1] for outcome in outcomes) == [False, True]
    with pytest.raises(WorkflowConflict) as error:
        store.decide_stage(
            run.id,
            STAGE_KEYS[0],
            command.model_copy(update={"instruction": "different"}),
            revise=True,
        )
    assert error.value.code == "idempotency_conflict"
    assert (
        len(
            [event for event in store.get_snapshot(run.id).events if event.kind == "stage_approved"]
        )
        == 1
    )


@pytest.mark.parametrize("target", ["literature_collect", "experiment_run", "paper_draft"])
def test_repeated_stage_changes_preserve_upstream_inputs_and_fence_old_gates(store, target):
    run = new_run(store)
    for stage in STAGE_KEYS[: STAGE_KEYS.index(target)]:
        snapshot, _ = produce(store, run.id, stage)
        approve(store, snapshot)
    for revision in (2, 3):
        snapshot, _ = produce(store, run.id, target)
        old_command = approval(snapshot)
        store.decide_stage(
            run.id,
            target,
            approval(snapshot, instruction=f"Change protocol version {revision}"),
            revise=True,
        )
        changed = store.get_snapshot(run.id)
        assert changed.active_revision == revision
        assert changed.pending_approval is None
        assert all(item.state == "stale" for item in changed.artifacts if item.stage == target)
        assert all(item.state == "valid" for item in changed.artifacts if item.stage != target)
        with pytest.raises(WorkflowConflict):
            store.decide_stage(run.id, target, old_command, revise=False)
    snapshot, _ = produce(store, run.id, target)
    artifact = next(
        item for item in snapshot.artifacts if item.stage == target and item.state == "valid"
    )
    assert "Change protocol version 2" in store.artifact_path(artifact).read_text()
    assert "Change protocol version 3" in store.artifact_path(artifact).read_text()


def test_final_promotion_rolls_back_approval_on_changed_candidate(store):
    run = new_run(store)
    through(store, run.id, "export_publish")
    snapshot, _ = produce(store, run.id, "citation_verify")
    command = approval(snapshot)
    candidate = store.current_candidate(run.id)
    pdf = Path(candidate["root"]) / "paper.pdf"
    original = pdf.read_bytes()
    pdf.write_bytes(b"%PDF-corrupted")
    with pytest.raises(WorkflowConflict) as error:
        store.decide_stage(run.id, "citation_verify", command, revise=False)
    assert error.value.code == "publication_changed"
    failed = store.get_snapshot(run.id)
    assert failed.pending_approval.id == snapshot.pending_approval.id
    assert failed.deliverables.status == "draft"
    assert not any(
        event.kind == "stage_approved" and event.stage == "citation_verify"
        for event in failed.events
    )
    pdf.write_bytes(original)
    store.decide_stage(run.id, "citation_verify", command, revise=False)
    assert store.get_snapshot(run.id).status == "completed"


def test_pause_restore_gate_and_cancel_without_controller(store):
    run = new_run(store)
    snapshot, _ = produce(store, run.id, "topic_init")
    gate = snapshot.pending_approval
    store.control_run(run.id, "pause")
    assert store.get_snapshot(run.id).status == "paused"
    with pytest.raises(WorkflowConflict):
        approve(store, snapshot)
    store.recover_incomplete()
    store.control_run(run.id, "resume")
    assert store.get_snapshot(run.id).pending_approval.id == gate.id
    assert store.get_snapshot(run.id).status == "waiting_for_user"
    store.control_run(run.id, "cancel")
    assert store.get_snapshot(run.id).status == "cancelled"
    assert store.get_snapshot(run.id).pending_approval is None
    with pytest.raises(WorkflowConflict):
        approve(store, snapshot)


def test_late_result_and_cancel_race_never_commits(store):
    run = new_run(store)
    execution, workspace, _ = begin(store, run.id, "topic_init")
    output = workspace / "result.json"
    output.write_text("late output")
    store.control_run(run.id, "cancel", active=True)
    with pytest.raises(WorkflowConflict):
        store.commit_stage_result(
            run.id, execution, {"summary": "Late", "outputs": [{"path": str(output)}]}
        )
    snapshot = store.get_snapshot(run.id)
    assert snapshot.status == "cancelled"
    assert snapshot.artifacts == []


def test_automatic_routing_invalidates_and_requires_new_execution(store):
    run = new_run(store, mode="auto")
    through(store, run.id, "result_analysis")
    before = store.get_snapshot(run.id)
    snapshot, outcome = produce(
        store,
        run.id,
        "research_decision",
        decision={
            "action": "refine",
            "restart_from": "iterative_refine",
            "reason": "Need more seeds",
        },
    )
    assert outcome == "queued"
    assert snapshot.current_stage == "iterative_refine"
    assert snapshot.stages[12].execution_id is None
    assert all(
        item.state == "valid" for item in snapshot.artifacts if STAGE_KEYS.index(item.stage) < 12
    )
    assert any(
        item.state == "stale" for item in snapshot.artifacts if item.stage == "result_analysis"
    )
    after, _ = produce(store, run.id, "iterative_refine")
    assert after.stages[12].execution_id != before.stages[12].execution_id


def test_recovery_reconciles_late_model_usage_without_double_counting(store):
    run = new_run(store, mode="auto")
    execution, _, _ = begin(store, run.id, "topic_init")
    store.reserve_model_call(
        run.id,
        request_id="r1",
        revision=1,
        attempt_id=execution,
        stage="topic_init",
        model="m",
        reserved_tokens=1000,
    )
    assert store.recover_incomplete() == [run.id]
    assert store.get_snapshot(run.id).status == "paused"
    assert store.finish_model_call(run.id, "r1", tokens=76)
    assert not store.finish_model_call(run.id, "r1", tokens=76)
    assert store.get_snapshot(run.id).usage["tokens"] == 76
    store.control_run(run.id, "resume")
    new_execution, _, _ = begin(store, run.id, "topic_init")
    assert new_execution != execution
    with pytest.raises(WorkflowConflict):
        store.reserve_model_call(
            run.id,
            request_id="late",
            revision=1,
            attempt_id=execution,
            stage="topic_init",
            model="m",
            reserved_tokens=1,
        )


def test_additive_legacy_migration_preserves_original_stage_history_and_backup(tmp_path):
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "old")
    original = SQLiteStore(settings)
    run = original.create_run(
        RunCreate(topic="Historical eight-stage research run"),
        "old-model",
        workflow_version=LEGACY_WORKFLOW_VERSION,
    )
    artifact = original.write_artifact(run.id, 1, "writing", "paper", "paper.md", "# Original")
    with sqlite3.connect(original.database) as conn:
        for column in ("workflow_version", "state_version", "control_intent", "parent_run_id"):
            conn.execute(f"ALTER TABLE runs DROP COLUMN {column}")
        for column in ("logical_role", "visibility", "execution_id", "media_type"):
            conn.execute(f"ALTER TABLE artifacts DROP COLUMN {column}")
    migrated = SQLiteStore(settings)
    loaded = migrated.get_snapshot(run.id)
    assert loaded.workflow_version == LEGACY_WORKFLOW_VERSION
    assert len(loaded.stages) == 8
    assert migrated.artifact_path(migrated.get_artifact(artifact.id)).read_text() == "# Original"
    assert (settings.data_dir / "researchpilot.pre-v2.sqlite3.backup").is_file()
    with pytest.raises(WorkflowConflict) as error:
        migrated.control_run(run.id, "resume")
    assert error.value.code == "legacy_workflow_requires_upgrade"


class ControlledEngine:
    async def execute(self, snapshot, store, settings, control, service):
        result, outcome = produce_unclaimed(store, snapshot.id)
        return RuntimeOutcome(outcome)


def produce_unclaimed(store, run_id):
    # Service has claimed the run; the stage fake still uses production result persistence.
    stage = store.get_run_state(run_id)["next_stage"]
    execution = uuid.uuid4().hex
    workspace = store.run_root(run_id) / "attempts" / execution
    workspace.mkdir(parents=True)
    store.begin_execution(run_id, stage, execution, workspace)
    output = workspace / "result.txt"
    output.write_text("Controlled evidence")
    outcome = store.commit_stage_result(
        run_id, execution, {"summary": "Controlled result", "outputs": [{"path": str(output)}]}
    )
    return store.get_snapshot(run_id), outcome


async def until(service, run_id, status):
    for _ in range(100):
        snapshot = service.get_run(run_id)
        if snapshot.status == status:
            return snapshot
        await asyncio.sleep(0.01)
    raise AssertionError(service.get_run(run_id))


async def test_waiting_releases_worker_and_restart_does_not_execute_gate(store):
    service = ResearchService(store.settings, store=store, engine=ControlledEngine())
    await service.start()
    first = service.create_run(RunCreate(topic="First manual scientific study", mode="manual"))
    await until(service, first.id, "waiting_for_user")
    second = service.create_run(RunCreate(topic="Second manual scientific study", mode="manual"))
    await until(service, second.id, "waiting_for_user")
    gate = service.get_run(first.id).pending_approval
    await service.stop()
    restarted = ResearchService(
        store.settings, store=SQLiteStore(store.settings), engine=ControlledEngine()
    )
    await restarted.start()
    assert restarted.get_run(first.id).pending_approval.id == gate.id
    assert len(restarted.get_run(first.id).artifacts) == 1
    await restarted.stop()


async def test_noop_engine_return_cannot_complete_production_run(store):
    class Noop:
        async def execute(self, *args):
            return None

    service = ResearchService(store.settings, store=store, engine=Noop())
    await service.start()
    run = service.create_run(RunCreate(topic="No output must not count as completed research"))
    result = await until(service, run.id, "failed")
    assert result.error.code == "runtime_incomplete"
    assert result.deliverables.status == "unavailable"
    await service.stop()


def test_failed_final_verification_routes_repair_and_clears_candidate(store):
    run = new_run(store)
    through(store, run.id, "export_publish")
    original_candidate = store.current_candidate(run.id)
    execution, workspace, _ = begin(store, run.id, "citation_verify")
    report = workspace / "verification.json"
    report.write_text('{"finding":"citation claim needs correction"}')
    failed_candidate = dict(
        original_candidate, verified=False, unresolved_issues=["Unsupported claim"]
    )
    failed_candidate["checks"] = [
        {"name": "claim_support", "status": "failed", "detail": "Unsupported claim"}
    ]
    result = {
        "summary": "A claim needs correction",
        "checks": failed_candidate["checks"],
        "outputs": [{"path": str(report)}],
        "publication_candidate": failed_candidate,
        "decision": {"action": "refine", "restart_from": "paper_revision", "reason": "Fix claim"},
    }
    assert store.commit_stage_result(run.id, execution, result) == "waiting"
    pending = store.get_snapshot(run.id)
    assert pending.deliverables.status == "blocked"
    approve(store, pending)
    routed = store.get_snapshot(run.id)
    assert routed.status == "queued"
    assert routed.current_stage == "paper_revision"
    assert routed.deliverables.status == "unavailable"
    assert store.current_candidate(run.id) is None
    for stage in STAGE_KEYS[18:]:
        fresh, _ = produce(store, run.id, stage)
        assert fresh.pending_approval.execution_id != pending.pending_approval.execution_id
        approve(store, fresh)
    assert store.get_snapshot(run.id).deliverables.status == "ready"
    assert store.current_candidate(run.id)["id"] != original_candidate["id"]


def test_injected_crash_inside_final_transaction_leaves_gate_retryable(store, monkeypatch):
    run = new_run(store)
    through(store, run.id, "export_publish")
    pending, _ = produce(store, run.id, "citation_verify")
    command = approval(pending)
    real_event = store._event_tx

    def crash(connection, row, kind, *args, **kwargs):
        if kind == "publication_ready":
            raise RuntimeError("Injected transaction crash")
        return real_event(connection, row, kind, *args, **kwargs)

    monkeypatch.setattr(store, "_event_tx", crash)
    with pytest.raises(RuntimeError, match="transaction crash"):
        store.decide_stage(run.id, "citation_verify", command, revise=False)
    reopened = SQLiteStore(store.settings)
    snapshot = reopened.get_snapshot(run.id)
    assert snapshot.pending_approval.id == pending.pending_approval.id
    assert snapshot.status == "waiting_for_user"
    assert snapshot.deliverables.status == "draft"
    reopened.decide_stage(run.id, "citation_verify", command, revise=False)
    assert reopened.get_snapshot(run.id).status == "completed"


def test_final_cancel_race_has_only_wholly_completed_or_cancelled_outcome(store):
    run = new_run(store)
    through(store, run.id, "export_publish")
    pending, _ = produce(store, run.id, "citation_verify")
    command = approval(pending)

    def approve_once():
        try:
            return SQLiteStore(store.settings).decide_stage(
                run.id, "citation_verify", command, revise=False
            )
        except WorkflowConflict:
            return "cancel_won"

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(approve_once)
        second = pool.submit(SQLiteStore(store.settings).control_run, run.id, "cancel")
        first.result()
        second.result()
    snapshot = store.get_snapshot(run.id)
    assert (snapshot.status, snapshot.deliverables.status) in {
        ("completed", "ready"),
        ("cancelled", "draft"),
    }
    assert snapshot.pending_approval is None


def test_empty_stage_result_cannot_make_approved_work(store):
    run = new_run(store)
    execution, _, _ = begin(store, run.id, "topic_init")
    with pytest.raises(WorkflowConflict) as error:
        store.commit_stage_result(run.id, execution, {"summary": "Looks successful", "outputs": []})
    assert error.value.code == "stage_contract_failed"
    assert store.get_snapshot(run.id).pending_approval is None


def test_stage_input_manifest_uses_upstream_relative_paths_and_detects_tampering(store):
    run = new_run(store, mode="auto")
    snapshot, _ = produce(store, run.id, "topic_init")
    _, _, context = begin(store, run.id, "problem_decompose")
    assert context["inputs"][0]["relative_path"] == "stage-01/result.json"
    store.finish_interrupted(run.id, paused=True)
    store.control_run(run.id, "resume")
    artifact = snapshot.artifacts[0]
    store.artifact_path(artifact).write_text("changed input")
    with pytest.raises(WorkflowConflict) as error:
        begin(store, run.id, "problem_decompose")
    assert error.value.code == "input_artifact_changed"


@pytest.mark.parametrize("via_gate", [True, False])
def test_user_final_feedback_regenerates_sources_and_requires_new_final_candidate(store, via_gate):
    run = new_run(store)
    through(store, run.id, "export_publish")
    pending, _ = produce(store, run.id, "citation_verify")
    old_candidate = pending.deliverables.candidate_id
    if via_gate:
        store.decide_stage(
            run.id,
            "citation_verify",
            approval(pending, instruction="Correct the evidence interpretation before delivery."),
            revise=True,
        )
    else:
        store.revise_run(
            run.id, "citation_verify", "Correct the evidence interpretation before delivery."
        )
    changed = store.get_snapshot(run.id)
    assert changed.current_stage == "paper_revision"
    assert changed.interventions[-1].restart_from == "paper_revision"
    assert changed.deliverables.status == "unavailable"
    for stage in STAGE_KEYS[18:]:
        fresh, outcome = produce(store, run.id, stage)
        assert outcome == "waiting"
        approve(store, fresh)
    assert store.get_snapshot(run.id).status == "completed"
    assert store.get_snapshot(run.id).deliverables.candidate_id != old_candidate


def repair_result(store, run_id, origin, destination, *, reason="Recompute with paired seeds"):
    execution, workspace, _ = begin(store, run_id, origin)
    output = workspace / "review.json"
    output.write_text(json.dumps({"required_correction": reason}))
    result = {
        "summary": "The results require a specific correction",
        "findings": ["The paired-seed table omitted seed 17", "Claim C4 lacks source support"],
        "checks": [{"name": "evidence", "status": "failed", "detail": "Correct C4"}],
        "limitations": ["Uncertainty cannot be inferred from a single seed"],
        "requested_changes": [
            {"claim_id": "C4", "action": "Bound the wording to abstract evidence"}
        ],
        "outputs": [{"path": str(output)}],
        "decision": {"action": "refine", "restart_from": destination, "reason": reason},
    }
    outcome = store.commit_stage_result(run_id, execution, result)
    return execution, result, store.get_snapshot(run_id), outcome


@pytest.mark.parametrize(
    "origin,destination,predecessor",
    [
        ("research_decision", "iterative_refine", "result_analysis"),
        ("quality_gate", "paper_revision", "paper_revision"),
    ],
)
def test_automatic_routing_preserves_full_corrective_feedback_and_exact_context(
    store, origin, destination, predecessor
):
    run = new_run(store, mode="auto")
    through(store, run.id, predecessor)
    reason = "Scientific correction details. " * 400 + "REQUIRED_FINAL_SENTENCE"
    source_execution, result, routed, outcome = repair_result(
        store, run.id, origin, destination, reason=reason
    )
    assert outcome == "queued"
    # The source data is historical, but its explicit accepted correction stays durable.
    assert all(item.state == "stale" for item in routed.artifacts if item.stage == origin)
    reopened = SQLiteStore(store.settings)
    execution, _, context = begin(reopened, run.id, destination)
    feedback = context["routing_feedback"][0]
    assert feedback["origin_stage"] == origin
    assert feedback["execution_id"] == source_execution
    assert feedback["decision"] == result["decision"]
    assert feedback["findings"] == result["findings"]
    assert feedback["checks"] == result["checks"]
    assert feedback["limitations"] == result["limitations"]
    assert feedback["requested_changes"] == result["requested_changes"]
    assert feedback["approval_status"] == "not_required"
    assert reason in "\n".join(context["instructions"])
    assert result["findings"][0] in "\n".join(context["instructions"])
    assert all(item["stage"] != origin for item in context["inputs"])
    with reopened._connection() as connection:
        saved = json.loads(
            connection.execute(
                "SELECT context_json FROM stage_executions WHERE id=?", (execution,)
            ).fetchone()[0]
        )
    assert saved["instructions"] == context["instructions"]
    assert saved["routing_feedback"] == context["routing_feedback"]
    route_event = next(item for item in routed.events if item.kind == "research_routed")
    assert route_event.payload["feedback_id"] == feedback["id"]
    assert len(route_event.payload["reason"]) < len(reason)


def test_manual_repair_directions_activate_only_after_exact_approval_and_resolve_on_pass(store):
    run = new_run(store)
    through(store, run.id, "paper_revision")
    source_execution, result, pending, _ = repair_result(
        store, run.id, "quality_gate", "paper_revision", reason="Correct claim C4 using source S9"
    )
    assert store.get_run_state(run.id)["routing_feedback"] == []
    assert not store.claim_run(run.id)
    command = approval(pending)
    with pytest.raises(WorkflowConflict):
        store.decide_stage(
            run.id,
            "quality_gate",
            command.model_copy(update={"execution_id": "wrong"}),
            revise=False,
        )
    assert store.get_run_state(run.id)["routing_feedback"] == []
    store.decide_stage(run.id, "quality_gate", command, revise=False)
    feedback = store.get_run_state(run.id)["routing_feedback"][0]
    assert feedback["approval_id"] == pending.pending_approval.id
    assert feedback["report_id"] == pending.stages[19].report.id
    assert feedback["execution_id"] == source_execution
    assert feedback["status"] == "active"
    rerun, _ = produce(store, run.id, "paper_revision")
    produced = next(
        item for item in rerun.artifacts if item.stage == "paper_revision" and item.state == "valid"
    )
    contents = json.loads(store.artifact_path(produced).read_text())
    assert result["decision"]["reason"] in "\n".join(contents["instructions"])
    assert result["findings"][1] in "\n".join(contents["instructions"])
    approve(store, rerun)
    passed, _ = produce(store, run.id, "quality_gate")
    # A passing report is still pending consent in manual mode.
    assert store.get_run_state(run.id)["routing_feedback"][0]["status"] == "active"
    approve(store, passed)
    resolved = store.get_run_state(run.id)["routing_feedback"][0]
    assert resolved["status"] == "resolved"
    assert resolved["resolved_by_execution_id"] == passed.pending_approval.execution_id
    _, _, context = begin(store, run.id, "knowledge_archive")
    assert context["routing_feedback"] == []


def test_rejecting_proposed_manual_route_does_not_activate_its_findings(store):
    run = new_run(store)
    through(store, run.id, "paper_revision")
    _, _, pending, _ = repair_result(
        store, run.id, "quality_gate", "paper_revision", reason="PROPOSED_UNAPPROVED_REPAIR"
    )
    store.decide_stage(
        run.id,
        "quality_gate",
        approval(
            pending, instruction="Reevaluate the quality decision without applying that proposal."
        ),
        revise=True,
    )
    assert store.get_run_state(run.id)["routing_feedback"] == []
    _, _, context = begin(store, run.id, "quality_gate")
    assert context["routing_feedback"] == []
    assert "PROPOSED_UNAPPROVED_REPAIR" not in "\n".join(context["instructions"])
    assert context["instructions"] == [
        "Reevaluate the quality decision without applying that proposal."
    ]


@pytest.mark.parametrize("finished_without_usage", [False, True])
@pytest.mark.parametrize("measured_tokens", [0, 250])
def test_unknown_model_usage_stays_reserved_across_restart_until_measured(
    store, finished_without_usage, measured_tokens
):
    run = store.create_run(
        RunCreate(topic="Conservative model budget accounting", budgets={"max_tokens": 1000}),
        "fixture-model",
    )
    execution, _, _ = begin(store, run.id, "topic_init")
    reservation = dict(
        request_id="uncertain-call",
        revision=1,
        attempt_id=execution,
        stage="topic_init",
        model="fixture-model",
        reserved_tokens=600,
    )
    store.reserve_model_call(run.id, **reservation)
    # Duplicate input callbacks must not charge another call or add another hold.
    store.reserve_model_call(run.id, **reservation)
    if finished_without_usage:
        assert store.finish_model_call(run.id, "uncertain-call", tokens=None)
        assert not store.finish_model_call(run.id, "uncertain-call", tokens=None)
    assert store.get_snapshot(run.id).usage == {"calls": 1, "tokens": 0, "cpu_seconds": 0}
    with pytest.raises(WorkflowConflict) as rejected:
        store.reserve_model_call(
            run.id, **{**reservation, "request_id": "over-limit", "reserved_tokens": 401}
        )
    assert rejected.value.code == "token_budget_exhausted"

    # Recovery marks pending calls finished, but does not turn unknown usage into zero.
    assert store.recover_incomplete() == [run.id]
    reopened = SQLiteStore(store.settings)
    reopened.control_run(run.id, "resume")
    next_execution, _, _ = begin(reopened, run.id, "topic_init")
    next_reservation = {**reservation, "request_id": "next-call", "attempt_id": next_execution}
    with pytest.raises(WorkflowConflict) as rejected_after_restart:
        reopened.reserve_model_call(run.id, **{**next_reservation, "reserved_tokens": 401})
    assert rejected_after_restart.value.code == "token_budget_exhausted"
    assert reopened.get_snapshot(run.id).usage["tokens"] == 0
    assert reopened.get_snapshot(run.id).budgets.max_tokens == 1000

    # A late measured response, including actual zero, replaces the hold exactly once.
    assert reopened.finish_model_call(run.id, "uncertain-call", tokens=measured_tokens)
    assert not reopened.finish_model_call(run.id, "uncertain-call", tokens=measured_tokens + 99)
    reopened.reserve_model_call(
        run.id, **{**next_reservation, "reserved_tokens": 1000 - measured_tokens}
    )
    assert reopened.get_snapshot(run.id).usage == {
        "calls": 2,
        "tokens": measured_tokens,
        "cpu_seconds": 0,
    }
    assert reopened.get_snapshot(run.id).budgets.max_tokens == 1000
    # Explicitly measured zero releases even a full-ceiling reservation on the next request.
    assert reopened.finish_model_call(run.id, "next-call", tokens=0)
    reopened.reserve_model_call(
        run.id,
        **{
            **next_reservation,
            "request_id": "after-measured-zero",
            "reserved_tokens": 1000 - measured_tokens,
        },
    )
    assert reopened.get_snapshot(run.id).usage["tokens"] == measured_tokens
