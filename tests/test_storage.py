from __future__ import annotations

import pytest

from researchpilot.config import Settings
from researchpilot.schemas import STAGE_ORDER, RunCreate
from researchpilot.storage import SQLiteStore


def _store(tmp_path):
    settings = Settings(
        project_root=tmp_path.resolve(),
        data_dir=(tmp_path / "data").resolve(),
        api_base="https://provider.example/v1",
        api_key="test-provider-key",
        max_event_payload_chars=128,
    )
    return SQLiteStore(settings)


def _run(store: SQLiteStore):
    return store.create_run(
        RunCreate(topic="A persisted test topic for CPU research"),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )


def test_events_and_long_manuscript_survive_store_reopen_without_secret_leaks(
    tmp_path,
) -> None:
    store = _store(tmp_path)
    run = _run(store)
    manuscript = "Measured manuscript section.\n" * 20_000
    secret = "sk-" + "A" * 32

    store.update_state(run.id, paper_markdown=manuscript, diagnostic=f"api_key={secret}")
    first = store.add_event(
        run.id,
        "stage_started",
        {"detail": "x" * 200, "authorization": f"Bearer {secret}"},
        stage="literature",
    )
    second = store.add_event(run.id, "stage_completed", {"count": 1}, stage="literature")

    reopened = _store(tmp_path)
    snapshot = reopened.get_snapshot(run.id)
    events = reopened.events_after(run.id, after=first.seq)

    assert len(snapshot.paper_markdown or "") == len(manuscript)
    assert snapshot.paper_markdown == manuscript
    assert "sk-" not in reopened.get_run_state(run.id)["diagnostic"]
    assert [event.seq for event in events] == [second.seq]
    persisted_first = reopened.events_after(run.id, after=0)[0]
    assert persisted_first.payload["detail"] == "x" * 128
    assert "sk-" not in str(persisted_first.payload)
    assert snapshot.last_event_seq == second.seq


def test_plan_revision_invalidates_dependent_state_and_artifacts(tmp_path) -> None:
    store = _store(tmp_path)
    run = _run(store)
    for stage in STAGE_ORDER:
        store.update_stage(run.id, stage, "completed")
        store.write_artifact(
            run.id,
            revision_id=1,
            stage=stage,
            kind="other",
            relative_path=f"{stage}/output.txt",
            content=f"saved at {stage}",
        )
    store.update_state(
        run.id,
        plan={"models": ["logistic_regression"]},
        experiments={"status": "completed"},
        analysis={"summary": [{"accuracy": 0.8}]},
        paper_markdown="# Measured draft",
        review={"status": "passed"},
    )

    intervention = store.create_intervention(
        run.id,
        "Increase the simulated missingness grid.",
        restart_from="plan",
    )
    store.set_intervention_effective(intervention.id, "plan")
    snapshot = store.get_snapshot(run.id)
    artifacts = {artifact.stage: artifact for artifact in snapshot.artifacts}
    stages = {stage.key: stage.status.value for stage in snapshot.stages}

    assert intervention.revision_id == 2
    assert snapshot.interventions[0].effective_at == "plan"
    assert snapshot.active_revision == 2
    assert snapshot.plan is None
    assert snapshot.experiments is None
    assert snapshot.analysis is None
    assert snapshot.paper_markdown is None
    assert snapshot.review is None
    assert stages["brief"] == stages["literature"] == "completed"
    assert all(stages[stage] == "stale" for stage in STAGE_ORDER[2:])
    assert artifacts["brief"].state == artifacts["literature"].state == "valid"
    assert all(artifacts[stage].state == "stale" for stage in STAGE_ORDER[2:])


def test_artifact_paths_cannot_escape_run_directory(tmp_path) -> None:
    store = _store(tmp_path)
    run = _run(store)
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")

    with pytest.raises(ValueError, match="escapes its run directory"):
        store.write_artifact(
            run.id,
            revision_id=1,
            stage="writing",
            kind="paper_markdown",
            relative_path="../../outside.txt",
            content="not written",
        )
    with pytest.raises(ValueError, match="under its run directory"):
        store.register_artifact(
            run.id,
            revision_id=1,
            stage="writing",
            kind="paper_markdown",
            path=outside,
        )

    artifact = store.write_artifact(
        run.id,
        revision_id=1,
        stage="writing",
        kind="paper_markdown",
        relative_path="paper.md",
        content="# Safe",
    )
    with store._connection() as connection:
        connection.execute(
            "UPDATE artifacts SET relative_path=? WHERE id=?",
            ("../../outside.txt", artifact.id),
        )

    persisted = store.get_artifact(artifact.id)
    assert persisted is not None
    with pytest.raises(ValueError, match="stored artifact path escapes"):
        store.artifact_path(persisted)
