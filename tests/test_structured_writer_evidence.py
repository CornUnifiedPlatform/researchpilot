"""Nested executed data reaches writing and publication without duplicate dumps."""

import hashlib
import json
from types import SimpleNamespace

import pytest
from researchclaw.experiment.evidence import expand_projection
from researchclaw.facade import _evidence, _measurements, _publication_manifest
from researchclaw.llm.client import LLMClient
from researchclaw.pipeline.stage_impls._paper_writing import _collect_raw_experiment_metrics
from researchclaw.pipeline.stage_impls._review_publish import _collect_experiment_evidence


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def selected(tmp_path):
    project = tmp_path / "stage-12/runs/sandbox/_project"
    project.mkdir(parents=True)
    (project / "main.py").write_text("print('rmse: 0.5')\n")
    rows = [
        {"method": "OLS", "seed_id": 0, "geometry": "random", "rmse": 0.25},
        {"method": "OLS", "seed_id": 0, "geometry": "adaptive", "rmse": 0.75},
        {"method": "OLS", "seed_id": 1, "phase": "validation", "rmse": None,
         "relative_error": 0.01},
    ]
    result = {"metric_records": rows, "task_plan": [{"task_id": "planned"}]}
    write(project / "artifacts/results.json", result)
    write(project / "researchpilot-environment.json", {
        "python": "3.12", "packages": {"numpy": "2"},
    })
    hashes = {str(p.relative_to(project)): digest(p) for p in project.rglob("*") if p.is_file()}
    execution = project.parent / "execution-001.json"
    write(execution, {"returncode": 0, "stdout": "rmse: 0.5", "metrics": {"rmse": 0.5}})
    write(tmp_path / "stage-12/selection_receipt.json", {
        "selected_project": str(project.relative_to(tmp_path)),
        "project_hashes": hashes, "metrics": {"rmse": 0.5}, "execution_id": "executed",
        "execution_receipt": str(execution.relative_to(tmp_path)),
        "execution_receipt_sha256": digest(execution),
    })
    return tmp_path, rows


def test_writer_receives_summary_while_publication_keeps_exact_source_pointer_ids(selected):
    root, rows = selected
    evidence = _evidence(root)
    assert "metrics" not in evidence["experiment"]
    assert "stdout" not in evidence["experiment"]
    assert "metrics" not in evidence["selection"]
    projection = evidence["experiment"]["structured_results"]
    summary = expand_projection(projection)["metric_records"]
    assert summary["record_count"] == len(rows)
    assert summary["group_count"] == 3
    assert summary["source"]["pointer"] == "/metric_records"
    raw = next(v for k, v in evidence["files"].items() if k.endswith("artifacts/results.json"))
    assert "content" not in raw
    assert "'m'" in evidence["measurement_index"]["encoding"]
    measurements = {row["id"]: row for row in _measurements(root)}
    assert measurements["m/metric_records/1/rmse"]["value"] == 0.75
    assert measurements["m/metric_records/1/rmse"]["dimensions"]["geometry"] == "adaptive"
    assert "m/metric_records/2/rmse" not in measurements
    assert measurements["m/metric_records/2/relative_error"]["value"] == 0.01


def test_publication_packages_same_nested_raw_data_as_measurement_locators(selected):
    root, _ = selected
    manuscript = root / "stage-19/paper_revised.md"
    manuscript.parent.mkdir()
    manuscript.write_text("An actual manuscript fixture.")
    registry = root / "stage-04/source_registry.json"
    write(registry, {"sources": []})
    write(root / "stage-20/review_ledger.json", {
        "verified": True, "manuscript_sha256": digest(manuscript),
        "source_registry_sha256": digest(registry), "evidence_checks": [],
    })
    stage = root / "stage-22"
    stage.mkdir()
    manifest = _publication_manifest(root, stage)
    data = next(row for row in manifest["data"] if row["logical_path"] == "results.json")
    assert data["path"].endswith("_project/artifacts/results.json")
    published = json.loads((stage / "evidence.json").read_text())
    assert {row["source"]["path"] for row in published["measurements"]} == {"data/results.json"}


def test_llm_gets_one_complete_projection_without_paper_or_review_duplicates(selected, monkeypatch):
    import researchclaw.llm.client as client

    root, _ = selected
    captured = []
    port = SimpleNamespace(context={"stage": "peer_review", "language": "en",
                                    "complete_evidence": _evidence(root)})
    port.request = lambda operation, payload: captured.append(payload) or {"content": "Reviewed."}
    monkeypatch.setattr(client, "runtime", lambda: port)
    paper, present = _collect_raw_experiment_metrics(root)
    review = _collect_experiment_evidence(root)
    assert present
    LLMClient().chat([{"role": "user", "content": paper + review}])
    messages = captured[0]["messages"]
    assert len(messages) == 2
    assert "record-table-v1" not in messages[0]["content"]
    assert "record-table-v1" in messages[1]["content"]
    supplied = json.loads(messages[1]["content"].split("\n", 1)[1])
    experiment = supplied["experiment"]
    receipt = root / experiment["execution_receipt"]
    assert experiment["returncode"] == json.loads(receipt.read_text())["returncode"] == 0
    assert experiment["execution_receipt_sha256"] == digest(receipt)


@pytest.mark.parametrize("complete_context", [True, False])
def test_real_draft_prompt_omits_duplicate_condition_lists_only_with_full_evidence(
    selected, monkeypatch, complete_context
):
    import researchclaw.llm.client as client
    from researchclaw.adapters import AdapterBundle
    from researchclaw.facade import _config
    from researchclaw.pipeline.stage_impls._paper_writing import _execute_paper_draft

    root, rows = selected
    write(root / "stage-12/runs/run-1.json", {
        "status": "completed", "returncode": 0, "metrics": {"rmse": 0.5},
    })
    write(root / "stage-14/experiment_summary.json", {
        "metrics_summary": {"rmse": {"mean": 0.5}},
        "condition_summaries": {"OLS/random": {"metrics": {"rmse": 0.25}, "n_seeds": 1}},
        "seed_insufficiency_warnings": ["Only one seed in this fixture condition."],
    })
    stage = root / "stage-17"
    stage.mkdir()
    context = {
        "stage": "paper_draft", "language": "en", "topic": "Regression prediction",
        "workspace": str(root),
    }
    if complete_context:
        context["complete_evidence"] = _evidence(root)
    port = SimpleNamespace(context=context)
    captured = []

    class Captured(BaseException):
        pass

    def request(operation, payload):
        assert operation == "model"
        captured.append(payload)
        if len(captured) == 1:
            return {"content": "## Introduction\nFixture text for a prompt-boundary test."}
        raise Captured()

    port.request = request
    monkeypatch.setattr(client, "runtime", lambda: port)
    with pytest.raises(Captured):
        _execute_paper_draft(stage, root, _config(context), AdapterBundle(), llm=LLMClient())
    messages = captured[-1]["messages"]
    prompt = messages[0]["content"]
    for heading in ["PER-CONDITION SUMMARY", "METHOD NAMING", "ACTUAL EVALUATED DATASETS",
                    "VERIFIED CONDITIONS"]:
        assert (heading in prompt) is not complete_context
    assert "Only one seed in this fixture" in prompt
    assert "exact condition identities" in prompt
    assert "Do NOT invent confidence intervals" in prompt
    if complete_context:
        supplied = json.loads(messages[1]["content"].split("\n", 1)[1])
        decoded = expand_projection(supplied["experiment"]["structured_results"])
        assert decoded["metric_records"]["record_count"] == len(rows)
        assert decoded["metric_records"]["group_count"] == 3


@pytest.mark.parametrize("complete_context", [True, False])
def test_quality_gate_uses_complete_evidence_once_and_keeps_legacy_fallback(
    selected, monkeypatch, complete_context
):
    import researchclaw.llm.client as client
    from researchclaw.pipeline.stage_impls import _review_publish as review

    root, _ = selected
    stage = root / "stage-20"
    stage.mkdir()
    paper = root / "stage-19/paper_revised.md"
    paper.parent.mkdir()
    paper.write_text("A complete manuscript for the quality reviewer.")
    write(root / "stage-14/experiment_summary.json", {
        "metrics_summary": {"rmse": {"mean": 0.5}},
        "condition_summaries": {"OLS": {"rmse": 0.5}},
        "best_run": {"status": "ok", "structured_results": "duplicate-summary-payload"},
    })
    captured = []
    context = {"stage": "quality_gate", "language": "en"}
    if complete_context:
        context["complete_evidence"] = _evidence(root)
    port = SimpleNamespace(context=context)
    port.request = lambda operation, payload: captured.append(payload) or {
        "content": json.dumps({"score_1_to_10": 8, "verdict": "proceed"})
    }
    monkeypatch.setattr(client, "runtime", lambda: port)
    llm = LLMClient()
    monkeypatch.setattr(review, "_build_reviewer_or_generator", lambda *_: (llm, "", ""))
    prompts = SimpleNamespace(for_stage=lambda stage, **kwargs: SimpleNamespace(
        system="Review scientific quality.", user=kwargs["revised"],
        json_mode=True, max_tokens=1000,
    ))
    config = SimpleNamespace(
        research=SimpleNamespace(quality_threshold=5, graceful_degradation=False),
        experiment=SimpleNamespace(metric_direction="minimize"),
    )
    result = review._execute_quality_gate(stage, root, config, None, llm=llm, prompts=prompts)
    assert result.status == review.StageStatus.DONE
    messages = captured[0]["messages"]
    combined = "\n".join(message["content"] for message in messages)
    assert "complete manuscript" in combined
    assert ("duplicate-summary-payload" in combined) is not complete_context
    assert combined.count('"format":"condition-summary-v1"') == int(complete_context)
