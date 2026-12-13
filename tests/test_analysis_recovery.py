"""A chart failure must not discard completed analysis of unchanged evidence."""

import json

import pytest

from researchpilot.config import Settings
from researchpilot.integrations.autoresearchclaw.adapter import _materialize
from researchpilot.storage import SQLiteStore
from researchpilot.workflow import WorkflowConflict
from test_workflow_v2 import begin, new_run, through


@pytest.fixture
def failed_analysis(tmp_path):
    store = SQLiteStore(Settings(project_root=tmp_path, data_dir=tmp_path / "data"))
    run = new_run(store)
    through(store, run.id, "iterative_refine")
    previous, workspace, _ = begin(store, run.id, "result_analysis")
    stage = workspace / "stage-14"
    stage.mkdir()
    (stage / "analysis.md").write_text("Completed analysis; H2 remains negative.")
    (stage / "perspectives").mkdir()
    (stage / "perspectives/skeptic.md").write_text("Completed perspective.")
    (stage / "charts").mkdir()
    (stage / "charts/figure_manifest.json").write_text("[]")
    store.finish_interrupted(
        run.id, error={"code": "core_stage_failed", "message": "Chart title rejected"},
        failure_details={"outputs": [{"path": str(p)} for p in stage.rglob("*")
                                     if p.is_file()]},
    )
    return store, run.id, previous, stage


def resume(fixture):
    store, run_id, *_ = fixture
    store.control_run(run_id, "resume")
    return begin(store, run_id, "result_analysis")


def test_analysis_resumes_without_reusing_figure_approval(failed_analysis):
    _, _, previous, stage = failed_analysis
    _, workspace, context = resume(failed_analysis)
    assert context["analysis_recovery"]["source_execution_id"] == previous
    _materialize({**context, "stage": "result_analysis", "workspace": str(workspace)})
    assert (workspace / "stage-14/analysis.md").read_bytes() == (stage / "analysis.md").read_bytes()
    assert not (workspace / "stage-14/charts").exists()
    assert json.loads((workspace / "stage-14/analysis-recovery.json").read_text())[
        "figure_review_reused"
    ] is False


@pytest.mark.parametrize("changed", ["inputs", "instructions", "revision"])
def test_changed_context_does_not_reuse_analysis(failed_analysis, changed):
    store, run_id, previous, _ = failed_analysis
    if changed == "revision":
        store.revise_run(run_id, "result_analysis", "Different scientific interpretation")
        _, _, context = begin(store, run_id, "result_analysis")
    else:
        with store._connection() as connection:
            if changed == "inputs":
                connection.execute("UPDATE stage_executions SET input_json='[]' WHERE id=?",
                                   (previous,))
            else:
                connection.execute("UPDATE stage_executions SET context_json='{}' WHERE id=?",
                                   (previous,))
        _, _, context = resume(failed_analysis)
    assert "analysis_recovery" not in context


def test_changed_analysis_bytes_rejected(failed_analysis):
    (failed_analysis[3] / "analysis.md").write_text("Changed after registration")
    with pytest.raises(WorkflowConflict, match="missing or changed"):
        resume(failed_analysis)
