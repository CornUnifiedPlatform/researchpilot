from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from researchpilot.config import Settings
from researchpilot.schemas import RunCreate, RunSettingsPatch
from researchpilot.service import ResearchService
from researchpilot.storage import SQLiteStore
from researchpilot.workflow import LEGACY_WORKFLOW_VERSION, WorkflowConflict
from test_workflow_v2 import approval, approve, begin, new_run, produce, through


@pytest.fixture
def store(tmp_path):
    return SQLiteStore(Settings(project_root=tmp_path, data_dir=tmp_path / "data"))


def update(store, run_id, **changes):
    version = store.get_snapshot(run_id).settings_version
    store.update_settings(run_id, RunSettingsPatch(expected_settings_version=version, **changes))
    return store.get_snapshot(run_id)


def pending_result(workspace):
    output = workspace / "result.json"
    output.write_text('{"fixture":true}')
    return {"summary": "Controlled stage result", "outputs": [{"path": str(output)}]}


@pytest.mark.parametrize("settings_first", [True, False])
def test_settings_and_stage_boundary_obey_transaction_commit_order(store, settings_first):
    run = new_run(store, mode="auto")
    execution, workspace, _ = begin(store, run.id, "topic_init")
    peer = SQLiteStore(store.settings)
    if settings_first:
        update(peer, run.id, mode="manual")
    outcome = store.commit_stage_result(run.id, execution, pending_result(workspace))
    if settings_first:
        assert outcome == "waiting"
        assert store.get_snapshot(run.id).pending_approval.stage == "topic_init"
    else:
        assert outcome == "queued"
        changed = update(peer, run.id, mode="manual")
        assert changed.pending_approval is None
        assert changed.stages[0].approval_status == "not_required"
        later, outcome = produce(store, run.id, "problem_decompose")
        assert outcome == "waiting"
        assert later.pending_approval.stage == "problem_decompose"


def test_selected_review_nodes_persist_and_new_execution_requires_new_gate(store):
    run = store.create_run(
        RunCreate(
            topic="Compare controlled numerical experiments",
            review_stages=["search_strategy", "topic_init"],
        ),
        "fixture-model",
    )
    assert run.review_stages == ["topic_init", "search_strategy"]
    first, outcome = produce(store, run.id, "topic_init")
    assert outcome == "waiting"
    approve(store, first)
    middle, outcome = produce(store, run.id, "problem_decompose")
    assert outcome == "queued"
    assert middle.stages[1].approval_status == "not_required"
    selected, outcome = produce(store, run.id, "search_strategy")
    assert outcome == "waiting"
    old_gate = selected.pending_approval.id
    reopened = SQLiteStore(store.settings)
    assert reopened.recover_incomplete() == []
    assert reopened.get_snapshot(run.id).pending_approval.id == old_gate
    reopened.decide_stage(
        run.id, "search_strategy", approval(selected, instruction="Narrow the search"), revise=True
    )
    revised, outcome = produce(reopened, run.id, "search_strategy")
    assert outcome == "waiting"
    assert revised.pending_approval.id != old_gate
    assert revised.active_revision == 2
    assert revised.review_stages == run.review_stages


@pytest.mark.parametrize("initial_mode", ["manual", "auto"])
def test_pending_gate_survives_mode_switch_and_deselection(store, initial_mode):
    run = new_run(store, mode=initial_mode)
    update(store, run.id, review_stages=["topic_init", "search_strategy"])
    pending, _ = produce(store, run.id, "topic_init")
    changed = update(store, run.id, mode="auto", review_stages=["search_strategy"])
    assert changed.pending_approval == pending.pending_approval
    assert changed.active_revision == pending.active_revision
    assert changed.artifacts == pending.artifacts
    with pytest.raises(WorkflowConflict) as error:
        store.control_run(run.id, "resume")
    assert error.value.code == "stage_approval_required"
    approve(store, changed)
    assert produce(store, run.id, "problem_decompose")[1] == "queued"
    assert produce(store, run.id, "search_strategy")[1] == "waiting"


def test_selected_final_stage_is_not_published_after_deselection(store):
    run = new_run(store, mode="auto")
    update(store, run.id, review_stages=["citation_verify"])
    through(store, run.id, "export_publish")
    pending, outcome = produce(store, run.id, "citation_verify")
    assert outcome == "waiting"
    assert pending.deliverables.status == "draft"
    changed = update(store, run.id, review_stages=[])
    assert changed.pending_approval == pending.pending_approval
    with pytest.raises(WorkflowConflict):
        store.publication_files(run.id)
    approve(store, changed)
    final = store.get_snapshot(run.id)
    assert final.status == "completed"
    assert final.deliverables.status == "ready"
    with pytest.raises(WorkflowConflict) as error:
        update(store, run.id, mode="manual")
    assert error.value.code == "invalid_transition"


def test_repair_gate_is_authoritative_when_switching_to_auto(store):
    run = new_run(store, mode="manual")
    pending, outcome = produce(
        store, run.id, "topic_init", decision={"action": "refine", "restart_from": "topic_init"}
    )
    assert outcome == "waiting"
    changed = update(store, run.id, mode="auto", review_stages=["topic_init"])
    assert store.get_run_state(run.id)["loop_counts"] == {}
    # Exercise the shared advance guard itself, not just the public resume guard.
    with store._connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = store._workflow_row(connection, run.id)
        execution = connection.execute(
            "SELECT * FROM stage_executions WHERE id=?", (pending.pending_approval.execution_id,)
        ).fetchone()
        with pytest.raises(WorkflowConflict) as error:
            store._advance_tx(
                connection,
                row,
                json.loads(row["state_json"]),
                execution,
                json.loads(execution["result_json"]),
            )
        assert error.value.code == "stage_approval_required"
    approve(store, changed)
    state = store.get_run_state(run.id)
    assert state["loop_counts"] == {"topic_init": 1}
    assert state["routing_feedback"][0]["approval_id"] == pending.pending_approval.id
    repeated, outcome = produce(store, run.id, "topic_init")
    assert outcome == "waiting"
    assert repeated.pending_approval.id != pending.pending_approval.id


def test_concurrent_settings_edits_conflict_but_progress_does_not(store):
    run = new_run(store)
    store.add_usage(run.id, tokens=10)
    patch = RunSettingsPatch(expected_settings_version=0, mode="auto")

    def save(_):
        try:
            SQLiteStore(store.settings).update_settings(run.id, patch)
            return "saved"
        except WorkflowConflict as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, range(2))) == ["saved", "settings_conflict"]
    changed = store.get_snapshot(run.id)
    assert changed.settings_version == 1
    assert changed.usage["tokens"] == 10
    assert changed.state_version > changed.settings_version
    event = changed.events[-1]
    assert event.kind == "run_settings_updated"
    assert event.payload["previous"]["mode"] == "manual"
    assert event.payload["current"]["mode"] == "auto"
    assert update(store, run.id, mode="auto") == changed


@pytest.mark.parametrize("status", ["queued", "paused", "waiting_for_user", "failed"])
def test_stopped_budget_edits_preserve_state_usage_and_approval(store, status):
    run = new_run(store)
    if status == "waiting_for_user":
        run, _ = produce(store, run.id, "topic_init")
    else:
        store.update_run(run.id, status=status)
    store.add_usage(run.id, calls=5, tokens=2000, cpu_seconds=40)
    original = store.get_snapshot(run.id)
    changed = update(store, run.id, budgets={"max_calls": 5, "max_tokens": 2000, "cpu_seconds": 40})
    assert changed.status == status
    assert changed.usage == original.usage
    assert changed.pending_approval == original.pending_approval
    assert changed.active_revision == original.active_revision
    for name, value in {"max_calls": 4, "max_tokens": 1999, "cpu_seconds": 39}.items():
        with pytest.raises(WorkflowConflict) as error:
            update(store, run.id, budgets={name: value})
        assert error.value.code == "budget_below_usage"


@pytest.mark.parametrize("status", ["running", "pausing"])
def test_live_budget_reductions_fail_atomically_but_raises_do_not_resume(store, status):
    run = new_run(store)
    store.update_run(run.id, status=status)
    with pytest.raises(WorkflowConflict) as error:
        update(store, run.id, mode="auto", budgets={"cpu_seconds": 60})
    assert error.value.code == "budget_reduction_requires_pause"
    assert store.get_snapshot(run.id).settings_version == 0
    assert store.get_snapshot(run.id).mode == "manual"
    changed = update(
        store, run.id, budgets={"max_calls": 200, "max_tokens": 900000, "cpu_seconds": 7200}
    )
    assert changed.status == status
    assert changed.usage == run.usage


def test_stale_stopped_status_cannot_hide_active_attempt_or_request(store):
    run = new_run(store)
    execution, _, _ = begin(store, run.id, "topic_init")
    store.reserve_model_call(
        run.id,
        request_id="reserved",
        revision=1,
        attempt_id=execution,
        stage="topic_init",
        model="fixture",
        reserved_tokens=2000,
    )
    store.update_run(run.id, status="paused")
    with pytest.raises(WorkflowConflict) as error:
        update(store, run.id, budgets={"cpu_seconds": 60})
    assert error.value.code == "budget_reduction_requires_pause"
    store.release_execution(run.id, execution)
    with pytest.raises(WorkflowConflict) as error:
        update(store, run.id, budgets={"cpu_seconds": 60})
    assert error.value.code == "budget_reduction_requires_pause"
    store.finish_model_call(run.id, "reserved", tokens=None)
    with pytest.raises(WorkflowConflict) as error:
        update(store, run.id, budgets={"max_tokens": 1999})
    assert error.value.code == "budget_below_usage"
    changed = update(store, run.id, budgets={"max_tokens": 2000, "cpu_seconds": 60})
    assert changed.usage == {"calls": 1, "tokens": 0, "cpu_seconds": 0}
    reopened = SQLiteStore(store.settings)
    with pytest.raises(WorkflowConflict):
        update(reopened, run.id, budgets={"max_tokens": 1999})
    reopened.finish_model_call(run.id, "reserved", tokens=100)
    assert update(reopened, run.id, budgets={"max_tokens": 1000}).usage["tokens"] == 100


def test_raised_model_limits_apply_to_next_request_without_resetting_usage(store):
    run = store.create_run(
        RunCreate(topic="Controlled live model budget changes", budgets={"max_calls": 4}), "fixture"
    )
    execution, _, _ = begin(store, run.id, "topic_init")

    def request(key):
        store.reserve_model_call(
            run.id,
            request_id=key,
            revision=1,
            attempt_id=execution,
            stage="topic_init",
            model="fixture",
            reserved_tokens=100,
        )
        store.finish_model_call(run.id, key, tokens=100)

    for index in range(4):
        request(str(index))
    with pytest.raises(WorkflowConflict) as error:
        request("fifth")
    assert error.value.code == "call_budget_exhausted"
    update(store, run.id, budgets={"max_calls": 5})
    request("fifth")
    assert store.get_snapshot(run.id).usage["calls"] == 5
    assert store.get_snapshot(run.id).usage["tokens"] == 500


def test_restart_releases_stopped_attempt_but_keeps_unknown_token_reservation(store):
    run = new_run(store)
    execution, _, _ = begin(store, run.id, "topic_init")
    store.reserve_model_call(
        run.id,
        request_id="uncertain",
        revision=1,
        attempt_id=execution,
        stage="topic_init",
        model="fixture",
        reserved_tokens=2000,
    )
    # Simulate a crash after the state changed, before the old worker returned.
    store.update_run(run.id, status="paused")
    reopened = SQLiteStore(store.settings)
    assert reopened.recover_incomplete() == []
    changed = update(reopened, run.id, budgets={"cpu_seconds": 60, "max_tokens": 2000})
    assert changed.status == "paused"
    assert changed.usage["tokens"] == 0
    with pytest.raises(WorkflowConflict) as error:
        update(reopened, run.id, budgets={"max_tokens": 1999})
    assert error.value.code == "budget_below_usage"


def test_active_worker_and_pending_cancel_prevent_unsafe_settings(store):
    run = new_run(store)
    store.update_run(run.id, status="paused")
    with pytest.raises(WorkflowConflict) as error:
        store.update_settings(
            run.id,
            RunSettingsPatch(expected_settings_version=0, budgets={"cpu_seconds": 60}),
            active=True,
        )
    assert error.value.code == "budget_reduction_requires_pause"
    with store._connection() as connection:
        connection.execute("UPDATE runs SET control_intent='cancel' WHERE id=?", (run.id,))
    with pytest.raises(WorkflowConflict) as error:
        update(store, run.id, mode="auto")
    assert error.value.code == "invalid_transition"


def test_additive_settings_migration_and_compatibility_budget_version(store):
    run = new_run(store, mode="auto")
    store.update_run(run.id, status="failed")
    with sqlite3.connect(store.database) as connection:
        connection.execute("ALTER TABLE runs DROP COLUMN review_stages_json")
        connection.execute("ALTER TABLE runs DROP COLUMN settings_version")
    reopened = SQLiteStore(store.settings)
    before = reopened.get_snapshot(run.id)
    assert before.review_stages == []
    assert before.settings_version == 0
    reopened.increase_token_budget(run.id, 900000)
    changed = reopened.get_snapshot(run.id)
    assert changed.settings_version == 1
    with pytest.raises(WorkflowConflict) as error:
        reopened.update_settings(
            run.id, RunSettingsPatch(expected_settings_version=0, mode="manual")
        )
    assert error.value.code == "settings_conflict"
    assert changed.status == "failed"
    assert changed.stages == before.stages


@pytest.mark.parametrize("version", [LEGACY_WORKFLOW_VERSION, "autoresearchclaw-23-v1"])
def test_cloning_copies_current_settings_into_fresh_version(store, monkeypatch, version):
    run = store.create_run(
        RunCreate(
            topic="Cloned research settings",
            mode="manual",
            review_stages=["paper_draft"],
            budgets={
                "max_calls": 1_024_000,
                "max_tokens": 8_000_000_000,
                "cpu_seconds": 28_800_000,
                "model_timeout_seconds": 1_800_000,
            },
        ),
        "fixture",
        workflow_version=version,
    )
    if version != LEGACY_WORKFLOW_VERSION:
        run = update(store, run.id, mode="auto")
    service = ResearchService(store.settings, store=store)
    enqueued = []
    monkeypatch.setattr(service, "_enqueue", enqueued.append)
    clone = service.clone_run(run.id)
    assert enqueued == [clone.id]
    assert clone.parent_run_id == run.id
    assert clone.settings_version == 0
    assert clone.budgets == run.budgets
    assert clone.budgets.model_timeout_seconds == 1_800_000
    assert clone.review_stages == ([] if version == LEGACY_WORKFLOW_VERSION else ["paper_draft"])


@pytest.mark.parametrize("bad", [True, 10.0, 10.5, "100", None, float("inf")])
def test_creation_and_settings_require_strict_integer_limits(bad):
    with pytest.raises(ValidationError):
        RunCreate(topic="Invalid research budget", budgets={"max_calls": bad})
    with pytest.raises(ValidationError):
        RunSettingsPatch(expected_settings_version=0, budgets={"max_calls": bad})


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"mode": None},
        {"mode": "guided"},
        {"review_stages": None},
        {"review_stages": ["plan"]},
        {"review_stages": ["topic_init", "topic_init"]},
        {"budgets": None},
        {"budgets": {}},
        {"budgets": {"cpu_seconds": 29}},
        {"budgets": {"max_calls": 3}},
        {"budgets": {"max_tokens": 999}},
    ],
)
def test_settings_reject_empty_null_unknown_or_out_of_range_changes(change):
    with pytest.raises(ValidationError):
        RunSettingsPatch(expected_settings_version=0, **change)


@pytest.mark.parametrize("bad", [True, 60.0, 60.5, "900", None, float("inf"), 59])
def test_model_timeout_requires_strict_integer_and_minimum(bad):
    with pytest.raises(ValidationError):
        RunCreate(topic="Invalid timeout limit", budgets={"model_timeout_seconds": bad})
    with pytest.raises(ValidationError):
        RunSettingsPatch(expected_settings_version=0, budgets={"model_timeout_seconds": bad})


def test_old_budget_json_gets_default_and_normalizes_on_settings_write(store):
    run = new_run(store)
    old_limits = {"max_calls": 24, "max_tokens": 30000, "cpu_seconds": 180}
    store.update_run(run.id, budgets=old_limits, status="failed")
    before = store.get_snapshot(run.id)
    assert before.budgets.model_timeout_seconds == 900
    changed = update(store, run.id, budgets={"model_timeout_seconds": 1200})
    assert changed.status == "failed"
    assert changed.settings_version == 1
    assert changed.usage == before.usage
    assert changed.active_revision == before.active_revision
    assert changed.budgets.model_dump() == {**old_limits, "model_timeout_seconds": 1200}
    assert SQLiteStore(store.settings).get_snapshot(run.id).budgets == changed.budgets
    assert json.loads(store.get_row(run.id)["budgets_json"])["model_timeout_seconds"] == 1200
    stale = RunSettingsPatch(
        expected_settings_version=0, mode="auto", budgets={"model_timeout_seconds": 1800}
    )
    with pytest.raises(WorkflowConflict) as caught:
        store.update_settings(run.id, stale)
    assert caught.value.code == "settings_conflict"
    assert store.get_snapshot(run.id) == changed


def test_timeout_limit_obeys_live_guards_but_is_not_cumulative_usage(store):
    run = new_run(store)
    store.update_run(
        run.id,
        budgets={"max_calls": 128, "max_tokens": 800000, "cpu_seconds": 3600},
        status="running",
    )
    before = store.get_snapshot(run.id)
    with pytest.raises(WorkflowConflict) as caught:
        update(store, run.id, mode="auto", budgets={"model_timeout_seconds": 600})
    assert caught.value.code == "budget_reduction_requires_pause"
    assert store.get_snapshot(run.id) == before
    raised = update(store, run.id, budgets={"model_timeout_seconds": 1800})
    assert raised.status == "running"
    store.update_run(run.id, status="failed")
    store.add_usage(run.id, cpu_seconds=2000)
    changed = update(store, run.id, budgets={"model_timeout_seconds": 60})
    assert changed.budgets.model_timeout_seconds == 60
    assert changed.usage["cpu_seconds"] == 2000
    assert changed.status == "failed"


def test_compatibility_budget_write_normalizes_old_model_timeout(store):
    run = new_run(store)
    store.update_run(
        run.id, budgets={"max_calls": 24, "max_tokens": 30000, "cpu_seconds": 180}, status="failed"
    )
    store.increase_token_budget(run.id, 40000)
    saved = json.loads(store.get_row(run.id)["budgets_json"])
    assert saved["model_timeout_seconds"] == 900
    assert saved["max_tokens"] == 40000
