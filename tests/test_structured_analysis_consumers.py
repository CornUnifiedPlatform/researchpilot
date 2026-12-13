"""Selected nested results remain authoritative through analysis and verification."""

import hashlib
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from researchclaw.adapters import AdapterBundle
from researchclaw.experiment.evidence import project_structured_results
from researchclaw.facade import _config
from researchclaw.pipeline._helpers import (
    _collect_experiment_results,
    _multi_perspective_generate,
    _structured_condition_summaries,
)
from researchclaw.pipeline.stage_impls._analysis import _execute_result_analysis
from researchclaw.pipeline.verified_registry import VerifiedRegistry
from researchclaw.templates.results_table_builder import (
    build_condition_whitelist,
    build_results_tables,
)


def study_results():
    return {
        "metric_records": [
            {"method": "OLS", "noise_regime": regime, "seed_id": seed, "rmse": value}
            for regime, values in (("Gaussian", [0.212345, 0.423456]), ("StudentT", [2.3, 4.7]))
            for seed, value in enumerate(values)
        ],
        "analyses": {
            "metric_summaries": [
                {
                    "method": "OLS",
                    "noise_regime": regime,
                    "epsilon": None,
                    "metric": "rmse",
                    "mean": mean,
                    "std": std,
                    "lower": lower,
                    "upper": upper,
                    "n": 2,
                    "bootstrap_seed": 76543,
                    "warning_rate": 0,
                }
                for regime, mean, std, lower, upper in (
                    ("Gaussian", 0.3179005, 0.1492781085, 0.212345, 0.423456),
                    ("StudentT", 3.5, 1.697056275, 2.3, 4.7),
                )
            ],
            "h1": {
                "difference": -0.1234567,
                "lower": -0.3219469,
                "upper": 0.05112345,
                "decision": "SPECIAL_STRUCTURED_SENTINEL",
            },
        },
    }


def selected_study(root):
    project = root / "stage-12/runs/sandbox/_project"
    (project / "artifacts").mkdir(parents=True)
    (project / "main.py").write_text("print('execution completed')\n")
    (project / "artifacts/results.json").write_text(json.dumps(study_results()))
    metrics = {"OLS/rmse_mean": 999.123}
    execution = project.parent / "execution-001.json"
    execution.write_text(json.dumps({"returncode": 0, "metrics": metrics, "stdout": ""}))
    receipt = {
        "selected_project": str(project.relative_to(root)),
        "execution_id": "formal-study",
        "metrics": metrics,
        "project_hashes": {
            str(path.relative_to(project)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in project.rglob("*")
            if path.is_file()
        },
        "execution_receipt": str(execution.relative_to(root)),
        "execution_receipt_sha256": hashlib.sha256(execution.read_bytes()).hexdigest(),
    }
    (root / "stage-12/selection_receipt.json").write_text(json.dumps(receipt))


def test_structured_conditions_preserve_regimes_intervals_and_nulls():
    projected = project_structured_results(study_results(), {"packaged_path": "data/results.json"})
    summaries = _structured_condition_summaries(projected)
    assert len(summaries) == 2
    by_regime = {value["dimensions"]["noise_regime"]: value for value in summaries.values()}
    assert by_regime["Gaussian"]["dimensions"] == {
        "method": "OLS", "noise_regime": "Gaussian", "epsilon": None,
    }
    assert by_regime["Gaussian"]["metrics"]["rmse"] == 0.3179005
    assert by_regime["StudentT"]["metric_summaries"]["rmse"]["lower"] == 2.3
    assert by_regime["StudentT"]["source_rows"]["rmse"] == "/analyses/metric_summaries/1"


def test_duplicate_summary_identity_is_not_silently_pooled():
    payload = study_results()
    payload["analyses"]["metric_summaries"].append(
        {**payload["analyses"]["metric_summaries"][0], "mean": 100}
    )
    with pytest.raises(ValueError, match="duplicate"):
        _structured_condition_summaries(payload)


def test_registry_uses_recorded_intervals_without_stdout_or_invented_contrasts(tmp_path):
    selected_study(tmp_path)
    collected = _collect_experiment_results(tmp_path)
    assert collected["metrics_summary"] == {}
    assert collected["latex_table"] == ""
    registry = VerifiedRegistry.from_run_dir(tmp_path, metric_key="rmse")
    assert 0.212345 in registry.values
    assert -0.3219469 in registry.values
    assert registry.values[-0.3219469] == "structured_results/analyses/h1/lower"
    assert 999.123 not in registry.values
    assert 0.3179005 - 3.5 not in registry.values
    assert 31.79005 not in registry.values
    assert len(registry.condition_names) == 2
    assert all("noise_regime" in name for name in registry.condition_names)
    # The generic table ranks every condition against every other condition.
    # Factorial studies instead expose their executed, per-metric summaries.
    assert build_results_tables(registry, metric_name="rmse") == []
    whitelist = build_condition_whitelist(registry)
    assert "no conditions completed" not in whitelist
    assert "Gaussian" in whitelist and "StudentT" in whitelist


def test_analysis_receives_complete_evidence_once_and_never_charts_pooled_stdout(
    tmp_path, monkeypatch
):
    selected_study(tmp_path)
    (tmp_path / "stage-09").mkdir()
    (tmp_path / "stage-09/exp_plan.yaml").write_text("protocol: " + "x" * 4000 + "PLAN_END")
    (tmp_path / "stage-08").mkdir()
    (tmp_path / "stage-08/hypotheses.md").write_text("h" * 4000 + "HYPOTHESES_END")
    stage = tmp_path / "stage-14"
    stage.mkdir()
    requests = []

    def chat(messages, **kwargs):
        requests.append("\n".join(message["content"] for message in messages))
        return SimpleNamespace(content="# Analysis\nObserved data.")

    def forbidden_chart(*args, **kwargs):
        raise AssertionError("Structured results cannot use pooled stdout charts")

    monkeypatch.setattr(
        "researchclaw.agents.figure_agent.FigureOrchestrator.orchestrate", forbidden_chart
    )
    monkeypatch.setattr("researchclaw.experiment.visualize.generate_all_charts", forbidden_chart)
    config = _config({"workspace": str(tmp_path), "topic": "Regression", "language": "en"})
    config = replace(config, experiment=replace(config.experiment, metric_key="rmse"))
    _execute_result_analysis(
        stage, tmp_path, config, AdapterBundle(), llm=SimpleNamespace(chat=chat)
    )
    evidence_prompts = [prompt for prompt in requests if "SPECIAL_STRUCTURED_SENTINEL" in prompt]
    assert evidence_prompts
    assert all(prompt.count("SPECIAL_STRUCTURED_SENTINEL") == 1 for prompt in evidence_prompts)
    assert all("PLAN_END" in prompt and "HYPOTHESES_END" in prompt for prompt in evidence_prompts)
    assert all("999.123" not in prompt for prompt in evidence_prompts)
    synthesis = requests[-1]
    assert "Authoritative scientific evidence for synthesis" in synthesis
    assert synthesis.count("SPECIAL_STRUCTURED_SENTINEL") == 1
    assert "PLAN_END" in synthesis and "HYPOTHESES_END" in synthesis
    summary = json.loads((stage / "experiment_summary.json").read_text())
    assert summary["total_conditions"] == 2
    assert not summary.get("ablation_warnings")
    assert json.loads((stage / "charts/figure_manifest.json").read_text()) == []


def test_registry_accepts_complete_generic_result_record_table():
    projected = project_structured_results(
        [{"condition": "baseline", "seed": 0, "rmse": 0.789123}],
        {"packaged_path": "data/results.json"},
    )
    registry = VerifiedRegistry.from_experiment({"best_run": {"structured_results": projected}})
    assert registry.values[0.789123] == "structured_results/0/rmse"


@pytest.mark.parametrize("successful_roles", [0, 1])
def test_analysis_fails_without_enough_usable_perspectives(tmp_path, successful_roles):
    selected_study(tmp_path)
    stage = tmp_path / "stage-14"
    stage.mkdir()
    responses = 0
    original = ValueError("Local request serialization failed")

    def chat(*args, **kwargs):
        nonlocal responses
        responses += 1
        if responses <= successful_roles:
            return SimpleNamespace(content="A usable scientific perspective.")
        raise original

    config = _config({"workspace": str(tmp_path), "topic": "Regression", "language": "en"})
    with pytest.raises(RuntimeError, match="Local request serialization failed") as caught:
        _execute_result_analysis(
            stage, tmp_path, config, AdapterBundle(), llm=SimpleNamespace(chat=chat)
        )
    assert caught.value.__cause__ is original
    assert not (stage / "analysis.md").exists()
    assert len(list((stage / "perspectives").glob("*.md"))) == successful_roles


def test_empty_debate_responses_are_not_successes(tmp_path):
    model = SimpleNamespace(chat=lambda *args, **kwargs: SimpleNamespace(content="  "))
    roles = {name: {"system": "science", "user": "results"} for name in ("a", "b")}
    with pytest.raises(RuntimeError, match="0 usable perspectives"):
        _multi_perspective_generate(model, roles, {}, tmp_path, minimum_successes=2)


def test_real_port_failure_keeps_its_type_and_details(tmp_path):
    from researchclaw.ports import PortError

    failure = PortError({"code": "model_context_limit", "message": "Provider context failed"})
    requests = 0

    def chat(*args, **kwargs):
        nonlocal requests
        requests += 1
        raise failure

    model = SimpleNamespace(chat=chat)
    roles = {name: {"system": "science", "user": "results"} for name in ("a", "b")}
    with pytest.raises(PortError) as caught:
        _multi_perspective_generate(model, roles, {}, tmp_path, minimum_successes=2)
    assert caught.value is failure
    assert requests == 1


def test_explicit_debate_ablation_still_allows_one_perspective(tmp_path, monkeypatch):
    monkeypatch.setenv("ARC_ABL_DISABLE_DEBATE", "1")
    model = SimpleNamespace(chat=lambda *args, **kwargs: SimpleNamespace(content="Complete result"))
    roles = {name: {"system": "science", "user": "results"} for name in ("a", "b")}
    result = _multi_perspective_generate(model, roles, {}, tmp_path, minimum_successes=2)
    assert result == {"a": "Complete result"}
