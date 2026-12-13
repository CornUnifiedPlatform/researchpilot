"""A rejected source reply can be resumed; executed science must be re-reviewed."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from researchpilot.agents.research_runtime import ResearchWorkflowEngine
from researchpilot.config import Settings
from researchpilot.integrations.autoresearchclaw import CoreStageError
from researchpilot.integrations.autoresearchclaw.adapter import _materialize
from researchpilot.service import ResearchService, RunControl
from researchpilot.storage import SQLiteStore
from researchpilot.workflow import RuntimeOutcome, WorkflowConflict
from test_research_runtime import Role, result
from test_workflow_v2 import begin, new_run, through


@pytest.fixture
def failed_reply(tmp_path):
    store = SQLiteStore(Settings(project_root=tmp_path, data_dir=tmp_path / "data"))
    run = new_run(store)
    through(store, run.id, "experiment_run")
    execution, workspace, context = begin(store, run.id, "iterative_refine")
    source = workspace / "stage-13/port-receipts.jsonl"
    source.parent.mkdir()
    source.write_text(json.dumps({
        "operation": "model", "result": {
            "content": "```filename:main.py\nprint('source-only fixture')\n```",
            "finish_reason": "stop",
        },
    }) + "\n")
    store.finish_interrupted(
        run.id, error={"code": "scientific_stage_failed", "message": "Source was rejected"},
        failure_details={"outputs": [{"path": str(source)}]},
    )
    return store, run.id, execution, source, context


def resumed(fixture):
    store, run_id, *_ = fixture
    store.control_run(run_id, "resume")
    return begin(store, run_id, "iterative_refine")


def materialization_context(workspace, attempt):
    recovery = attempt["refinement_recovery"]
    payload = {
        "stage": "iterative_refine", "workspace": str(workspace), "inputs": attempt["inputs"],
        "refinement_recovery": recovery,
        "options": {"refinement_resume": {
            "response_file": "stage-13/recovered-response.jsonl",
            "source_execution_id": recovery["source_execution_id"], "sha256": recovery["sha256"],
        }},
    }
    if recovery.get("expected_source_sha256"):
        payload["options"]["refinement_resume"]["expected_source_sha256"] = (
            recovery["expected_source_sha256"]
        )
    return payload


def test_same_context_recovers_exact_failed_source_reply_without_old_results(failed_reply):
    store, run_id, previous, source, old_context = failed_reply
    execution, workspace, context = resumed(failed_reply)
    assert context["refinement_recovery"]["source_execution_id"] == previous != execution
    assert context["inputs"] == old_context["inputs"]
    _materialize(materialization_context(workspace, context))
    assert (workspace / "stage-13/recovered-response.jsonl").read_bytes() == source.read_bytes()
    assert {p.name for p in (workspace / "stage-13").iterdir()} == {"recovered-response.jsonl"}
    assert all(a.state == "failed" for a in store.get_snapshot(run_id).artifacts
               if a.execution_id == previous)


@pytest.mark.parametrize("changed", ["instructions", "routing_feedback", "inputs", "revision"])
def test_changed_scientific_context_cannot_recover_a_reply(failed_reply, changed):
    store, run_id, previous, _, _ = failed_reply
    if changed == "revision":
        store.revise_run(run_id, "iterative_refine", "Use a revised scientific protocol")
        _, _, context = begin(store, run_id, "iterative_refine")
    else:
        with store._connection() as connection:
            row = connection.execute(
                "SELECT context_json,input_json FROM stage_executions WHERE id=?", (previous,)
            ).fetchone()
            if changed == "inputs":
                value = json.loads(row["input_json"])
                value[0]["sha256"] = "0" * 64
                connection.execute("UPDATE stage_executions SET input_json=? WHERE id=?",
                                   (json.dumps(value), previous))
            else:
                value = json.loads(row["context_json"])
                value[changed] = ["changed requirements"]
                connection.execute("UPDATE stage_executions SET context_json=? WHERE id=?",
                                   (json.dumps(value), previous))
        _, _, context = resumed(failed_reply)
    assert "refinement_recovery" not in context


def test_tampered_registered_reply_is_rejected(failed_reply):
    failed_reply[3].write_text("changed after registration")
    with pytest.raises(WorkflowConflict, match="missing or changed"):
        resumed(failed_reply)


def test_an_execution_receipt_prevents_source_only_recovery(failed_reply):
    store, run_id, _, _, _ = failed_reply
    _, workspace, _ = resumed(failed_reply)
    source = workspace / "stage-13/port-receipts.jsonl"
    source.parent.mkdir()
    source.write_text(json.dumps({"operation": "execute", "result": {"returncode": 0}}) + "\n")
    store.finish_interrupted(
        run_id, error={"code": "scientific_stage_failed", "message": "Scientific review rejected"},
        failure_details={"outputs": [{"path": str(source)}]},
    )
    _, _, context = resumed(failed_reply)
    assert "refinement_recovery" not in context


@pytest.mark.parametrize("paused", [False, True])
def test_executed_rejected_draft_recovers_latest_complete_source(failed_reply, monkeypatch, paused):
    from researchclaw.pipeline.stage_impls import _code_evidence

    store, run_id, *_ = failed_reply
    execution, workspace, _ = resumed(failed_reply)
    stage = workspace / "stage-13"
    stage.mkdir()
    first = stage / "experiment_v1"
    latest = stage / "experiment_v2"
    first.mkdir()
    latest.mkdir()
    (first / "main.py").write_text("print('first')\n")
    sources = {"main.py": "import first_module\nprint('second')\n",
               "first_module.py": "answer = 42\n", "new_module.py": "changed = True\n"}
    for name, code in sources.items():
        (latest / name).write_text(code)
    receipts = stage / "port-receipts.jsonl"
    receipts.write_text(json.dumps({"operation": "model", "result": {
        "content": "```filename:new_module.py\nchanged = True\n```"}}) + "\n" +
        json.dumps({"operation": "execute", "result": {"returncode": 0,
                    "metrics": {"stale_metric": 999}}}) + "\n")
    (stage / "scientific-refinement-002-verdict.json").write_text('{"approved": false}')
    if paused:
        store.control_run(run_id, "pause", active=True)
        store.finish_interrupted(run_id, paused=True)
        assert store.checkpoint_paused_refinement(run_id, execution)
    else:
        store.finish_interrupted(run_id, error={"code": "scientific_stage_failed",
                                               "message": "Draft needs another execution"},
                                 failure_details={"outputs": [
                                     {"path": str(p)} for p in stage.rglob("*") if p.is_file()]})
    _, new_workspace, context = resumed((store, run_id))
    assert context["refinement_recovery"]["source_execution_id"] == execution
    assert {f["relative_path"] for f in context["refinement_recovery"]["files"]} == set(sources)
    payload = materialization_context(new_workspace, context)
    _materialize(payload)
    monkeypatch.setattr(_code_evidence, "context", lambda: payload)
    response, metadata = _code_evidence.resumed_refinement_response(new_workspace, {
        "main.py": "print('baseline')\n",
    })
    assert response and metadata["requires_fresh_execution_and_review"]
    for name, code in sources.items():
        assert f"filename:{name}\n{code}" in response.content
    assert "stale_metric" not in response.content
    assert '"approved"' not in response.content
    assert {p.name for p in (new_workspace / "stage-13").iterdir()} == {"recovered-response.jsonl"}


@pytest.mark.parametrize("change", ["bytes", "symlink", "wrong_stage", "escape"])
def test_materialization_rechecks_recovery_identity_and_path(failed_reply, change):
    _, workspace, context = resumed(failed_reply)
    payload = materialization_context(workspace, context)
    source = Path(payload["refinement_recovery"]["path"])
    if change == "bytes":
        source.write_text("different reply")
    elif change == "symlink":
        saved = source.with_suffix(".old")
        source.rename(saved)
        source.symlink_to(saved)
    elif change == "wrong_stage":
        payload["stage"] = "result_analysis"
    else:
        payload["options"]["refinement_resume"]["response_file"] = "../outside.jsonl"
    with pytest.raises(CoreStageError):
        _materialize(payload)


async def test_runtime_passes_source_recovery_and_creates_fresh_manual_gate(failed_reply):
    store, run_id, previous, _, _ = failed_reply
    seen = {}

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            seen.update(context)
            assert context["refinement_recovery"]["source_execution_id"] == previous
            assert context["options"]["refinement_resume"]["source_execution_id"] == previous
            _materialize(context)
            return result(context, "Fresh fixture result requires a new approval")

    engine = ResearchWorkflowEngine(adapter=Adapter(), role_factory=Role)
    service = ResearchService(store.settings, store=store, engine=engine)
    store.control_run(run_id, "resume")
    assert store.claim_run(run_id)
    outcome = await engine.execute(
        store.get_snapshot(run_id), store, store.settings, RunControl(), service
    )
    assert outcome == RuntimeOutcome.WAITING
    pending = store.get_snapshot(run_id).pending_approval
    assert pending.execution_id == seen["execution_id"] != previous


@pytest.fixture
def paused_reply(tmp_path):
    store = SQLiteStore(Settings(project_root=tmp_path, data_dir=tmp_path / "data"))
    run = new_run(store)
    through(store, run.id, "experiment_run")
    execution, workspace, context = begin(store, run.id, "iterative_refine")
    source = workspace / "stage-13/port-receipts.jsonl"
    source.parent.mkdir()
    source.write_text(json.dumps({"operation": "model", "result": {
        "content": "```filename:main.py\nprint('saved before pause')\n```",
        "finish_reason": "stop",
    }}) + "\n")
    store.control_run(run.id, "pause", active=True)
    store.finish_interrupted(run.id, paused=True)
    return store, run.id, execution, source, context


def test_quiescent_pause_preserves_source_history_without_fabricating_failure(paused_reply):
    store, run_id, previous, source, _ = paused_reply
    artifact_id = store.checkpoint_paused_refinement(run_id, previous)
    assert artifact_id
    snapshot = store.get_snapshot(run_id)
    assert snapshot.status == "paused" and snapshot.error is None
    stage = next(item for item in snapshot.stages if item.key == "iterative_refine")
    assert stage.status == "pending" and stage.report is None
    assert next(item for item in snapshot.artifacts if item.id == artifact_id).state == "stale"
    seq = snapshot.last_event_seq
    assert store.checkpoint_paused_refinement(run_id, previous) == artifact_id
    assert store.get_snapshot(run_id).last_event_seq == seq
    _, workspace, context = resumed(paused_reply)
    assert context["refinement_recovery"]["source_execution_id"] == previous
    assert all(item["path"] != str(source) for item in context["inputs"])
    _materialize(materialization_context(workspace, context))
    assert (workspace / "stage-13/recovered-response.jsonl").read_bytes() == source.read_bytes()
    with store._connection() as connection:
        assert connection.execute(
            "SELECT status FROM stage_executions WHERE id=?", (previous,),
        ).fetchone()[0] == "interrupted"


@pytest.mark.parametrize("reason", [
    "running", "cancelled", "unfinished_model", "execution_started", "execution_receipt",
    "malformed", "symlink", "wrong_workspace", "unregistered", "old_revision",
])
def test_pause_checkpoint_requires_stopped_valid_source(paused_reply, reason):
    store, run_id, previous, source, _ = paused_reply
    with store._connection() as connection:
        if reason in {"running", "cancelled"}:
            connection.execute("UPDATE runs SET status=? WHERE id=?", (reason, run_id))
        elif reason == "unfinished_model":
            connection.execute(
                "INSERT INTO model_calls VALUES(?,?,?,?,?,?,?,NULL,0)",
                ("pending-reply", run_id, 1, previous, "iterative_refine", "fixture", 0),
            )
        elif reason == "execution_started":
            row = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            store._event_tx(connection, row, "execution_usage", {"elapsed_seconds": 0},
                            stage="iterative_refine", execution_id=previous)
        elif reason == "wrong_workspace":
            connection.execute("UPDATE stage_executions SET workspace=? WHERE id=?",
                               (str(source.parent), previous))
        elif reason == "old_revision":
            connection.execute("UPDATE stage_executions SET revision=0 WHERE id=?", (previous,))
    if reason == "execution_receipt":
        source.write_text(source.read_text() + json.dumps({"operation": "execute"}) + "\n")
    elif reason == "malformed":
        source.write_text('{"operation":')
    elif reason == "symlink":
        saved = source.with_suffix(".old")
        source.rename(saved)
        source.symlink_to(saved)
    recoverable = reason in {"execution_started", "execution_receipt"}
    if reason != "unregistered":
        assert bool(store.checkpoint_paused_refinement(run_id, previous)) is recoverable
    if reason not in {"running", "cancelled"}:
        _, _, context = resumed(paused_reply)
        assert ("refinement_recovery" in context) is recoverable


def test_paused_source_cannot_change_after_checkpoint(paused_reply):
    store, run_id, previous, source, _ = paused_reply
    store.checkpoint_paused_refinement(run_id, previous)
    source.write_text("modified after pause checkpoint")
    with pytest.raises(WorkflowConflict, match="missing or changed"):
        resumed(paused_reply)


async def test_normal_service_pause_checkpoints_after_adapter_cleanup(tmp_path):
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    store = SQLiteStore(settings)
    run = new_run(store)
    through(store, run.id, "experiment_run")
    started, reaped = asyncio.Event(), asyncio.Event()
    seen = {}

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            seen.update(context)
            source = Path(context["workspace"]) / "stage-13/port-receipts.jsonl"
            source.parent.mkdir()
            source.write_text(json.dumps({"operation": "model", "result": {
                "content": "```filename:main.py\nprint('saved')\n```",
            }}) + "\n")
            started.set()
            try:
                while not cancelled():
                    await asyncio.sleep(0.01)
                assert not any(item.execution_id == context["execution_id"]
                               for item in store.get_snapshot(run.id).artifacts)
                raise asyncio.CancelledError()
            finally:
                reaped.set()

    service = ResearchService(settings, store=store, engine=ResearchWorkflowEngine(
        adapter=Adapter(), role_factory=Role,
    ))
    execution_task = asyncio.create_task(service._execute(run.id))
    await asyncio.wait_for(started.wait(), 5)
    service.pause(run.id)
    await asyncio.wait_for(execution_task, 5)
    assert reaped.is_set()
    snapshot = store.get_snapshot(run.id)
    checkpoints = [item for item in snapshot.artifacts
                   if item.logical_role == "recovery:refinement_source"]
    assert len(checkpoints) == 1 and checkpoints[0].state == "stale"
    _, _, context = resumed((store, run.id))
    assert context["refinement_recovery"]["source_execution_id"] == seen["execution_id"]


def workspace_failure(failed_reply, *, paused=True, changed=None, log_limit=False):
    store, run_id, *_ = failed_reply
    execution, workspace, context = resumed(failed_reply)
    _materialize(materialization_context(workspace, context))
    original = workspace / "stage-13/recovered-response.jsonl"
    source = "print('source-only fixture')\n"
    receipt = {"operation": "execute", "result": {
        "returncode": 1, "stderr": "OSError: [Errno 28] No space left on device",
        "timed_out": False, "cancelled": False,
        "provenance": {"input_sha256": {
            "main.py": hashlib.sha256(source.encode()).hexdigest(),
            "_researchpilot_execute.py": "a" * 64,
        }},
    }}
    if log_limit:
        receipt["result"].update(stderr="", returncode=-1, output_limit_exceeded=True)
    if changed == "success":
        receipt["result"]["returncode"] = 0
    elif changed == "code_error":
        receipt["result"]["stderr"] = "TypeError: invalid code"
    elif changed == "cancelled":
        receipt["result"]["cancelled"] = True
    elif changed == "source":
        original.write_text("changed source")
    receipts = [receipt]
    if changed == "later_reply":
        receipts.append({"operation": "model", "result": {"content": "new candidate"}})
    diagnostic = workspace / "stage-13/port-receipts.jsonl"
    diagnostic.write_text("\n".join(json.dumps(item) for item in receipts) + "\n")
    if paused:
        store.control_run(run_id, "pause", active=True)
        store.finish_interrupted(run_id, paused=True)
    else:
        store.finish_interrupted(run_id, error={
            "code": "execution_workspace_full", "message": "Workspace full",
        }, failure_details={"outputs": [{"path": str(original)}, {"path": str(diagnostic)}]})
    return store, run_id, execution, workspace, source


@pytest.mark.parametrize("paused", [True, False])
@pytest.mark.parametrize("log_limit", [True, False])
def test_resource_failure_reuses_only_exact_source_and_requires_new_execution(
    failed_reply, monkeypatch, paused, log_limit,
):
    from researchclaw.pipeline.stage_impls import _code_evidence

    store, run_id, previous, old_workspace, source = workspace_failure(
        failed_reply, paused=paused, log_limit=log_limit,
    )
    if paused:
        assert store.checkpoint_paused_refinement(run_id, previous)
    _, workspace, context = resumed((store, run_id))
    recovery = context["refinement_recovery"]
    assert recovery["source_execution_id"] == previous
    assert recovery["expected_source_sha256"] == {
        "main.py": hashlib.sha256(source.encode()).hexdigest(),
    }
    payload = materialization_context(workspace, context)
    _materialize(payload)
    monkeypatch.setattr(_code_evidence, "context", lambda: payload)
    response, evidence = _code_evidence.resumed_refinement_response(
        workspace, {"main.py": source},
    )
    assert response and evidence["requires_fresh_execution_and_review"]
    assert {p.name for p in (workspace / "stage-13").iterdir()} == {"recovered-response.jsonl"}
    payload["options"]["refinement_resume"]["expected_source_sha256"]["main.py"] = "0" * 64
    with pytest.raises(ValueError, match="differs from the failed execution"):
        _code_evidence.resumed_refinement_response(workspace, {"main.py": source})
    assert (old_workspace / "stage-13/port-receipts.jsonl").is_file()


@pytest.mark.parametrize("changed", ["success", "code_error", "cancelled", "later_reply", "source"])
def test_source_retry_preserves_code_independently_of_execution_outcome(failed_reply, changed):
    store, run_id, previous, _, _ = workspace_failure(failed_reply, changed=changed)
    assert bool(store.checkpoint_paused_refinement(run_id, previous)) is (changed != "source")
    _, _, context = resumed((store, run_id))
    assert ("refinement_recovery" in context) is (changed != "source")


def test_resource_failure_receipt_cannot_change_after_checkpoint(failed_reply):
    store, run_id, previous, workspace, _ = workspace_failure(failed_reply)
    store.checkpoint_paused_refinement(run_id, previous)
    (workspace / "stage-13/port-receipts.jsonl").write_text("changed failure")
    with pytest.raises(WorkflowConflict, match="workspace failure changed"):
        resumed((store, run_id))


@pytest.mark.parametrize(
    "new_work", [None, "reply", "executed", "changed_context", "model_finished"],
)
def test_empty_interrupted_resume_does_not_discard_prior_source(failed_reply, new_work):
    store, run_id, previous, _, _ = workspace_failure(failed_reply, log_limit=True)
    empty_id, empty_workspace, empty_context = resumed((store, run_id))
    assert "refinement_recovery" not in empty_context  # Old service has no saved checkpoint yet.
    stage = empty_workspace / "stage-13"
    stage.mkdir()
    (stage / "refinement_log.json").write_text('{"iterations": []}')
    if new_work == "reply":
        (stage / "port-receipts.jsonl").write_text(json.dumps({"operation": "model"}) + "\n")
    with store._connection() as connection:
        if new_work == "executed":
            row = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            store._event_tx(connection, row, "execution_usage", {"elapsed_seconds": 0},
                            stage="iterative_refine", execution_id=empty_id)
        elif new_work == "changed_context":
            connection.execute("UPDATE stage_executions SET context_json=? WHERE id=?",
                               (json.dumps({"instructions": ["changed"]}), empty_id))
        elif new_work == "model_finished":
            connection.execute("INSERT INTO model_calls VALUES(?,?,?,?,?,?,?,20,1)",
                               ("completed-model", run_id, 1, empty_id, "iterative_refine", "m", 0))
    store.control_run(run_id, "pause", active=True)
    store.finish_interrupted(run_id, paused=True)
    artifact = store.checkpoint_paused_refinement(run_id, previous)
    assert bool(artifact) is (new_work is None)
    _, _, context = resumed((store, run_id))
    if new_work is None:
        assert context["refinement_recovery"]["source_execution_id"] == previous != empty_id
    else:
        assert "refinement_recovery" not in context


@pytest.mark.parametrize("review", ["unavailable", "rejected", "reply", "not_started"])
@pytest.mark.parametrize(
    "error_code", [
        "model_role_failed", "model_timeout", "model_attempt_limit", "model_context_exceeded",
    ],
)
def test_review_transport_failure_retries_source_without_reusing_success_or_verdict(
    failed_reply, review, error_code,
):
    store, run_id, *_ = failed_reply
    execution, workspace, context = resumed(failed_reply)
    _materialize(materialization_context(workspace, context))
    stage = workspace / "stage-13"
    source = stage / "recovered-response.jsonl"
    records = [{"operation": "execute", "result": {
        "returncode": 0, "stderr": "", "timed_out": False, "cancelled": False,
        "provenance": {"input_sha256": {
            "main.py": hashlib.sha256(b"print('source-only fixture')\n").hexdigest(),
        }},
    }}]
    review_input = stage / "scientific-refinement-001-input.json"
    if review != "not_started":
        review_input.write_text('{"complete_scientific_evidence": true}')
    if review == "rejected":
        (stage / "scientific-refinement-001-verdict.json").write_text('{"approved": false}')
    elif review == "reply":
        records.append({"operation": "model", "result": {"content": "Needs correction"}})
    diagnostic = stage / "port-receipts.jsonl"
    diagnostic.write_text("\n".join(json.dumps(item) for item in records) + "\n")
    outputs = [{"path": str(path)} for path in stage.iterdir() if path.is_file()]
    store.finish_interrupted(run_id, error={
        "code": error_code, "message": "Provider request rejected before review reply",
    }, failure_details={"outputs": outputs})
    _, new_workspace, context = resumed((store, run_id))
    assert context["refinement_recovery"]["source_execution_id"] == execution
    payload = materialization_context(new_workspace, context)
    _materialize(payload)
    assert {p.name for p in (new_workspace / "stage-13").iterdir()} == {
        "recovered-response.jsonl",
    }
    copied = new_workspace / "stage-13/recovered-response.jsonl"
    if review != "reply":
        assert copied.read_bytes() == source.read_bytes()
    else:
        assert copied.read_bytes().startswith(source.read_bytes())
        assert b"Needs correction" in copied.read_bytes()
