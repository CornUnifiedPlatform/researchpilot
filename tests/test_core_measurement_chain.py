"""Regressions for selected execution identity, measurements and reviewed figures."""

import hashlib
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from researchclaw.experiment.sandbox import InvalidMeasurement, execution_metrics, parse_metrics
from researchclaw.experiment.selection import selected_experiment


def measured_selection(root, metrics, *, stdout=""):
    project = root / "stage-12/runs/sandbox/_project"
    project.mkdir(parents=True)
    code = project / "main.py"
    code.write_text("print('actual selected implementation')\n")
    execution = project.parent / "execution-001.json"
    execution.write_text(
        json.dumps(
            {
                "returncode": 0,
                "timed_out": False,
                "stdout": stdout,
                "metrics": metrics,
            }
        )
    )
    receipt = {
        "selected_project": str(project.relative_to(root)),
        "execution_id": "selected-execution",
        "metrics": metrics,
        "project_hashes": {"main.py": hashlib.sha256(code.read_bytes()).hexdigest()},
        "execution_receipt": str(execution.relative_to(root)),
        "execution_receipt_sha256": hashlib.sha256(execution.read_bytes()).hexdigest(),
    }
    path = root / "stage-12/selection_receipt.json"
    path.write_text(json.dumps(receipt))
    return path


@pytest.mark.parametrize(
    "line",
    [
        "condition=invalid rmse: 1/0",
        "condition=invalid accuracy: 0/0",
        "condition=invalid seed=0 rmse: 1/0 accuracy: 0.8",
        "rmse: nan",
        "rmse: inf",
        "condition=x rmse: 1e999",
        "SUMMARY condition=x metric=rmse mean=0.2 std=inf",
    ],
)
def test_invalid_measurements_never_become_finite_best_values(line):
    with pytest.raises(InvalidMeasurement):
        parse_metrics(line)


def test_metric_parser_preserves_all_dimensions_without_last_seed_aggregate():
    metrics = parse_metrics(
        "condition=OLS regime=low seed=0 rmse: .2\n"
        "condition=OLS regime=high seed=0 rmse: 9\n"
        "condition=OLS regime=low seed=1 rmse: .4 coefficient_error: .8\n"
    )
    assert metrics == {
        "OLS/regime=low/seed=0/rmse": 0.2,
        "OLS/regime=high/seed=0/rmse": 9,
        "OLS/regime=low/seed=1/rmse": 0.4,
        "OLS/regime=low/seed=1/coefficient_error": 0.8,
    }


@pytest.mark.parametrize("value", [float("inf"), float("nan"), 0.9])
def test_parent_metric_nonfinite_or_conflicting_value_is_rejected(value):
    with pytest.raises(InvalidMeasurement):
        execution_metrics({"stdout": "rmse: 0.2", "metrics": {"rmse": value}})


def test_selected_reader_rejects_metrics_disconnected_from_execution(tmp_path):
    receipt_path = measured_selection(tmp_path, {"rmse": 0.2})
    assert selected_experiment(tmp_path)["metrics"] == {"rmse": 0.2}
    receipt = json.loads(receipt_path.read_text())
    receipt["metrics"]["rmse"] = 9
    receipt_path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="exact execution"):
        selected_experiment(tmp_path)


def test_analysis_writer_and_reviewer_ignore_failed_richer_history(tmp_path):
    from researchclaw.adapters import AdapterBundle
    from researchclaw.facade import _config
    from researchclaw.pipeline.stage_impls._analysis import _execute_result_analysis
    from researchclaw.pipeline.stage_impls._paper_writing import _collect_raw_experiment_metrics
    from researchclaw.pipeline.stage_impls._review_publish import _collect_experiment_evidence

    metrics = {"OLS/low/1/rmse": 0.2, "OLS/high/1/rmse": 0.8, "rmse": 0.2}
    measured_selection(tmp_path, metrics)
    history = tmp_path / "stage-13"
    history.mkdir()
    (history / "refinement_log.json").write_text(
        json.dumps(
            {
                "best_version": "experiment/",
                "iterations": [
                    {
                        "version_dir": "experiment_v1/",
                        "sandbox": {
                            "returncode": 1,
                            "metrics": {"rmse": 9, "extra": 10},
                            "stdout": (
                                "PAIRED: failed vs baseline mean_diff=9 "
                                "std_diff=1 t_stat=9 p_value=0"
                            ),
                        },
                    }
                ],
            }
        )
    )
    original = tmp_path / "stage-10/experiment"
    original.mkdir(parents=True)
    (original / "main.py").write_text("print('unselected historical implementation')")
    stage = tmp_path / "stage-14"
    stage.mkdir()
    config = _config({"workspace": str(tmp_path), "topic": "CPU regression", "language": "en"})
    config = replace(
        config,
        experiment=replace(
            config.experiment,
            metric_key="rmse",
            figure_agent=replace(config.experiment.figure_agent, enabled=False),
        ),
    )
    model = SimpleNamespace(
        chat=lambda *a, **k: SimpleNamespace(content="# Analysis\nMeasured results.")
    )
    _execute_result_analysis(stage, tmp_path, config, AdapterBundle(), llm=model)
    summary = json.loads((stage / "experiment_summary.json").read_text())
    assert summary["best_run"]["metrics"] == metrics
    assert {"OLS/low/1", "OLS/high/1"}.issubset(summary["condition_summaries"])
    assert not summary.get("paired_comparisons")
    raw, present = _collect_raw_experiment_metrics(tmp_path)
    review = _collect_experiment_evidence(tmp_path)
    assert present and '"rmse": 0.2' in raw
    assert '"rmse": 9' not in raw + review
    assert "actual selected implementation" in review
    assert "unselected historical implementation" not in review
    assert "The experiment ran 1 time" not in raw


def test_registry_never_mixes_metrics_or_regimes_in_seed_statistics():
    from researchclaw.pipeline.verified_registry import VerifiedRegistry
    from researchclaw.templates.results_table_builder import build_results_tables

    metrics = {
        "OLS/low/seed=1/rmse": 0.2,
        "OLS/low/seed=1/coefficient_error": 9,
        "OLS/low/seed=2/rmse": 0.4,
        "OLS/low/seed=2/coefficient_error": 11,
        "OLS/high/seed=1/rmse": 2,
        "OLS/high/seed=2/rmse": 4,
    }
    registry = VerifiedRegistry.from_experiment(
        {"best_run": {"metrics": metrics}}, metric_key="rmse"
    )
    assert registry.conditions["OLS/low"].mean == pytest.approx(0.3)
    assert registry.conditions["OLS/high"].mean == 3
    tables = build_results_tables(registry, metric_name="rmse")
    assert tables and all(10 not in table.verified_values for table in tables)
    seed_table = next(table for table in tables if table.label == "tab:per_seed")
    assert "Seed 1 & Seed 2" in seed_table.latex_code
    assert "Seed 0" not in seed_table.latex_code
    assert "0.2000 & 0.4000" in seed_table.latex_code
    unlabelled = VerifiedRegistry.from_experiment(
        {"best_run": {"metrics": {"OLS/1/rmse": 0.2, "OLS/1/coefficient_error": 9}}},
        metric_key="rmse",
    )
    assert unlabelled.conditions["OLS/1"].aggregate_metric == 0.2
    assert not unlabelled.conditions["OLS/1"].per_seed_values


@pytest.mark.parametrize("review_passed,critical", [(True, False), (False, True), (True, True)])
def test_figure_critic_rejection_cannot_reach_manifest(tmp_path, review_passed, critical):
    from researchclaw.agents.base import AgentStepResult
    from researchclaw.agents.figure_agent.orchestrator import FigureOrchestrator

    orchestrator = FigureOrchestrator(object(), stage_dir=tmp_path)
    orchestrator.max_iterations = 1
    figure = {
        "figure_id": "measured",
        "output_path": str(tmp_path / "measured.png"),
        "success": True,
    }

    def agent(data):
        return SimpleNamespace(execute=lambda context: AgentStepResult(True, data=data))

    orchestrator._planner = agent({"figures": [{"figure_id": "measured"}]})
    orchestrator._codegen = agent({"scripts": [{"figure_id": "measured", "script": "pass"}]})
    orchestrator._renderer = agent({"rendered": [figure]})
    orchestrator._critic = agent(
        {
            "all_passed": review_passed,
            "reviews": [
                {
                    "figure_id": "measured",
                    "passed": review_passed,
                    "issues": [{"severity": "critical", "message": "wrong measurements"}]
                    if critical
                    else [],
                }
            ],
        }
    )
    rendered = orchestrator._run_code_pipeline([], {}, tmp_path)
    integrated = orchestrator._integrator.execute(
        {"rendered": rendered, "output_dir": str(tmp_path)}
    )
    assert integrated.data["figure_count"] == (1 if review_passed and not critical else 0)
    assert (
        len(json.loads((tmp_path / "figure_manifest.json").read_text()))
        == integrated.data["figure_count"]
    )


@pytest.mark.parametrize("fresh,valid_hash", [(False, False), (True, False), (True, True)])
def test_figure_must_be_created_and_hash_bound_to_current_execution(
    tmp_path, monkeypatch, fresh, valid_hash
):
    from researchclaw.agents.figure_agent.renderer import RendererAgent

    output = tmp_path / "measured.png"
    output.write_bytes(b"old" * 700)
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    renderer = RendererAgent(object())

    def execute(**kwargs):
        assert not output.exists()
        if fresh:
            output.write_bytes(b"new" * 700)
        digest = hashlib.sha256(output.read_bytes()).hexdigest() if fresh and valid_hash else "bad"
        return {
            "error": "",
            "execution": {
                "artifacts": [output.name],
                "provenance": {"output_sha256": {output.name: digest}},
            },
        }

    monkeypatch.setattr(renderer, "_execute_local", execute)
    result = renderer._render_one(
        figure_id="measured",
        script_code="pass",
        output_filename=output.name,
        output_dir=tmp_path,
        scripts_dir=scripts,
    )
    assert result["success"] is (fresh and valid_hash)
    assert len(list((tmp_path / "render_history").glob("*.png"))) == 1
