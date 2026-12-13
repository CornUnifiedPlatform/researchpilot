"""A failed source checkpoint is never reused as a successful scientific result."""

from __future__ import annotations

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
def failed_code(tmp_path):
    store = SQLiteStore(Settings(project_root=tmp_path, data_dir=tmp_path / "data"))
    run = new_run(store)
    through(store, run.id, "experiment_design")
    execution, workspace, context = begin(store, run.id, "code_generation")
    project = workspace / "stage-10" / "experiment"
    project.mkdir(parents=True)
    contents = {
        "main.py": "from package.models import measure\nprint(measure())\n",
        "package/models.py": "def measure():\n    return 42\n",
        "package/__init__.py": "",
        "results.json": '{"old_measurement":42}',
    }
    outputs = []
    for name, content in contents.items():
        path = project / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(content)
        outputs.append({"path": str(path)})
    store.finish_interrupted(
        run.id,
        error={"code": "scientific_stage_failed", "message": "Review rejected historical claim"},
        failure_details={"outputs": outputs},
    )
    return store, run.id, execution, workspace, context


def resume_context(failed_code):
    store, run_id, _, _, _ = failed_code
    store.control_run(run_id, "resume")
    return begin(store, run_id, "code_generation")


def materialization_context(workspace, attempt):
    recovery = attempt["code_recovery"]
    return {
        "stage": "code_generation",
        "workspace": str(workspace),
        "inputs": attempt["inputs"],
        "code_recovery": recovery,
        "options": {
            "code_generation_resume": {
                "project_dir": "stage-10/recovered-code",
                "source_execution_id": recovery["source_execution_id"],
                "input_sha256": {
                    item["relative_path"]: item["sha256"] for item in recovery["files"]
                },
            }
        },
    }


def test_resume_records_source_only_recovery_and_keeps_failed_artifacts_historical(failed_code):
    store, run_id, old_execution, old_workspace, old_context = failed_code
    execution, workspace, context = resume_context(failed_code)
    recovery = context["code_recovery"]
    assert recovery["source_execution_id"] == old_execution
    assert context["inputs"] == old_context["inputs"]
    assert all(item["stage"] != "code_generation" for item in context["inputs"])
    assert {item["relative_path"] for item in recovery["files"]} == {
        "main.py", "package/models.py", "package/__init__.py",
    }
    with store._connection() as connection:
        saved = json.loads(connection.execute(
            "SELECT context_json FROM stage_executions WHERE id=?", (execution,)
        ).fetchone()[0])
    assert saved["code_recovery"] == recovery
    assert store.get_snapshot(run_id).events[-1].payload["code_recovery_source"] == old_execution
    assert all(
        artifact.state == "failed"
        for artifact in store.get_snapshot(run_id).artifacts
        if artifact.execution_id == old_execution
    )
    _materialize(materialization_context(workspace, context))
    copied = workspace / "stage-10" / "recovered-code"
    assert (copied / "main.py").read_bytes() == (
        old_workspace / "stage-10/experiment/main.py"
    ).read_bytes()
    assert not (copied / "results.json").exists()
    assert not (workspace / "stage-10/experiment").exists()
    metadata = json.loads((workspace / "stage-10/code-recovery.json").read_text())
    assert metadata["requires_fresh_execution_and_review"] is True


def test_next_resume_selects_preserved_source_after_recovery_execution_failed(failed_code):
    store, run_id, old_execution, _, _ = failed_code
    execution, workspace, context = resume_context(failed_code)
    _materialize(materialization_context(workspace, context))
    source = workspace / "stage-10/recovered-code"
    checkpoint = workspace / "stage-10/experiment"
    outputs = []
    for path in source.rglob("*.py"):
        saved = checkpoint / path.relative_to(source)
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_bytes(path.read_bytes())
        outputs.append({"path": str(saved)})
    store.finish_interrupted(
        run_id,
        error={"code": "code_validation_timeout", "message": "Fresh execution timed out"},
        failure_details={"outputs": outputs},
    )

    _, _, next_context = resume_context(failed_code)

    assert next_context["code_recovery"]["source_execution_id"] == execution
    assert next_context["code_recovery"]["source_execution_id"] != old_execution
    assert {
        item["relative_path"]: item["sha256"]
        for item in next_context["code_recovery"]["files"]
    } == {
        item["relative_path"]: item["sha256"] for item in context["code_recovery"]["files"]
    }


@pytest.mark.parametrize("changed", ["instructions", "routing_feedback", "inputs", "revision"])
def test_changed_context_cannot_reuse_code(failed_code, changed):
    store, run_id, execution, _, _ = failed_code
    if changed == "revision":
        store.revise_run(run_id, "code_generation", "Use the revised hypothesis and code")
        _, _, context = begin(store, run_id, "code_generation")
    else:
        with store._connection() as connection:
            row = connection.execute(
                "SELECT context_json,input_json FROM stage_executions WHERE id=?", (execution,)
            ).fetchone()
            if changed == "inputs":
                inputs = json.loads(row["input_json"])
                inputs[0]["sha256"] = "0" * 64
                connection.execute(
                    "UPDATE stage_executions SET input_json=? WHERE id=?",
                    (json.dumps(inputs), execution),
                )
            else:
                context = json.loads(row["context_json"])
                context[changed] = ["different historical instructions"]
                connection.execute(
                    "UPDATE stage_executions SET context_json=? WHERE id=?",
                    (json.dumps(context), execution),
                )
        _, _, context = resume_context(failed_code)
    assert "code_recovery" not in context


@pytest.mark.parametrize("change", ["bytes", "missing"])
def test_saved_code_integrity_failure_is_visible_before_recovery(failed_code, change):
    _, _, _, workspace, _ = failed_code
    source = workspace / "stage-10/experiment/package/models.py"
    if change == "bytes":
        source.write_text("changed = True")
    else:
        source.unlink()
    with pytest.raises(WorkflowConflict) as failure:
        resume_context(failed_code)
    assert failure.value.code == "code_recovery_source_changed"


@pytest.mark.parametrize("change", ["unregistered", "symlink"])
def test_incomplete_or_symlinked_checkpoint_is_not_reused(failed_code, change):
    _, _, _, workspace, _ = failed_code
    project = workspace / "stage-10/experiment"
    if change == "unregistered":
        (project / "extra.py").write_text("unexpected = True")
    else:
        original = project / "package/models.py"
        original.rename(project / "hidden.py")
        original.symlink_to(project / "hidden.py")
    _, _, context = resume_context(failed_code)
    assert "code_recovery" not in context


@pytest.mark.parametrize("change", ["bytes", "escape", "symlink", "wrong_stage", "old_output"])
def test_materialization_rechecks_hashes_and_rejects_unsafe_recovery(failed_code, change):
    _, _, _, _, _ = failed_code
    _, workspace, attempt = resume_context(failed_code)
    context = materialization_context(workspace, attempt)
    source = context["code_recovery"]["files"][0]
    if change == "bytes":
        Path(source["path"]).write_text("changed_after_selection = True")
    elif change == "symlink":
        path = Path(source["path"])
        moved = path.with_suffix(".old")
        path.rename(moved)
        path.symlink_to(moved)
    elif change == "wrong_stage":
        context["stage"] = "experiment_run"
    else:
        name = "../outside.py" if change == "escape" else "results.json"
        manifest = context["options"]["code_generation_resume"]["input_sha256"]
        manifest[name] = manifest.pop(source["relative_path"])
        source["relative_path"] = name
    with pytest.raises(CoreStageError):
        _materialize(context)


async def test_runtime_forwards_recovery_with_fresh_execution_accounting(failed_code):
    store, run_id, old_execution, _, _ = failed_code
    seen = {}

    class Isolation:
        async def run_project(self, payload, *, workspace, cancelled):
            seen["execution_project"] = payload["project_dir"]
            assert str(workspace) in payload["project_dir"]
            return {"elapsed_seconds": 3, "returncode": 0}

    class Adapter:
        async def run_stage(self, context, request, cancelled):
            seen["context"] = context
            assert context["execution_id"] != old_execution
            assert context["code_recovery"]["source_execution_id"] == old_execution
            assert context["options"]["code_generation_resume"]["input_sha256"]["main.py"]
            assert not list(Path(context["workspace"]).iterdir())
            _materialize(context)
            await request("execute", {
                "project_dir": str(Path(context["workspace"]) / "stage-10/recovered-code"),
                "entry_point": "main.py",
            })
            return result(context, "Newly executed and reviewed fixture candidate")

    engine = ResearchWorkflowEngine(
        adapter=Adapter(), role_factory=Role, execution_service=Isolation()
    )
    service = ResearchService(store.settings, store=store, engine=engine)
    store.control_run(run_id, "resume")
    assert store.claim_run(run_id)
    outcome = await engine.execute(
        store.get_snapshot(run_id), store, store.settings, RunControl(), service
    )
    assert outcome == RuntimeOutcome.WAITING
    pending = store.get_snapshot(run_id)
    assert pending.usage["cpu_seconds"] == 3
    assert pending.pending_approval.execution_id == seen["context"]["execution_id"]
    assert pending.pending_approval.execution_id != old_execution
