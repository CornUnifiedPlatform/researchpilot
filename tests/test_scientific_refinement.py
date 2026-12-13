"""Requested audits need unchanged data and substantive review, not a higher score."""

import copy
import hashlib
import json
from types import SimpleNamespace

import pytest
from researchclaw.experiment.scientific_refinement import (
    review_additive_refinement,
    verify_additive_results,
)


def original():
    return {
        "configuration": {"seeds": [0, 1], "epsilon": 1.35},
        "metric_records": [{"seed": 0, "rmse": 0.5}, {"seed": 1, "rmse": 0.75}],
        "completed_seed_ids": [0, 1],
        "analyses": {"h3": {"decision": "inconclusive", "mean_regret": 0.035}},
    }


def supplemented():
    value = original()
    value["analyses"]["block_audit"] = {"n_blocks": 2, "lower": 0.5, "upper": 0.75}
    return value


def test_additions_keep_negative_findings_and_all_measurements():
    result = verify_additive_results(original(), supplemented())
    assert result["original_analyses_preserved"]
    assert result["outcome_records"] == 2
    assert result["added_analysis_fields"] == 1


@pytest.mark.parametrize("mutation", ["metric", "coverage", "protocol", "conclusion", "type"])
def test_audit_cannot_change_existing_science(mutation):
    candidate = supplemented()
    if mutation == "metric":
        candidate["metric_records"][0]["rmse"] = 0.01
    elif mutation == "coverage":
        candidate["metric_records"].pop()
    elif mutation == "protocol":
        candidate["configuration"]["seeds"] = [0]
    elif mutation == "conclusion":
        candidate["analyses"]["h3"]["decision"] = "support"
    else:
        candidate["completed_seed_ids"][0] = False
    with pytest.raises(ValueError, match="original"):
        verify_additive_results(original(), candidate)


def test_unchanged_result_is_not_a_completed_audit():
    with pytest.raises(ValueError, match="No new scientific analyses"):
        verify_additive_results(original(), original())


def test_new_execution_time_is_recorded_without_changing_measured_cpu_or_fit_outcomes():
    base = original()
    base["fitting_status"] = {
        "elapsed_seconds": 190.0, "projected_total_seconds": 200.0, "failed_fits": 0,
    }
    base["fit_attempt_records"] = [{"seed": 0, "warnings": 0}]
    base["metric_records"][0]["cpu_seconds"] = 2.0
    candidate = copy.deepcopy(base)
    candidate["analyses"]["new_audit"] = {"checked": True}
    candidate["fitting_status"]["elapsed_seconds"] = 195.0
    candidate["fitting_status"]["projected_total_seconds"] = 205.0
    result = verify_additive_results(base, candidate)
    assert result["execution_timings"] == {
        "original_elapsed_seconds": 190.0, "candidate_elapsed_seconds": 195.0,
        "original_projected_total_seconds": 200.0, "candidate_projected_total_seconds": 205.0,
    }
    for container, key in [("fitting_status", "failed_fits"),
                           ("fit_attempt_records", "warnings"),
                           ("metric_records", "cpu_seconds")]:
        altered = copy.deepcopy(candidate)
        record = altered[container]
        if isinstance(record, list):
            record = record[0]
        record[key] += 1
        with pytest.raises(ValueError, match="original value"):
            verify_additive_results(base, altered)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


@pytest.fixture
def executed_pair(tmp_path, monkeypatch):
    root = tmp_path
    baseline = root / "stage-12/runs/sandbox/_project"
    baseline.mkdir(parents=True)
    (baseline / "main.py").write_text("print('rmse: 0.625')\n")
    write(baseline / "artifacts/results.json", original())
    execution = baseline.parent / "execution-001.json"
    write(execution, {"returncode": 0, "stdout": "rmse: 0.625"})
    write(root / "stage-12/selection_receipt.json", {
        "execution_id": "baseline", "selected_project": str(baseline.relative_to(root)),
        "metrics": {"rmse": 0.625},
        "project_hashes": {str(p.relative_to(baseline)): digest(p)
                           for p in baseline.rglob("*") if p.is_file()},
        "execution_receipt": str(execution.relative_to(root)),
        "execution_receipt_sha256": digest(execution),
    })
    (root / "stage-09").mkdir()
    (root / "stage-09/exp_plan.yaml").write_text("seeds: [0, 1]\nmetric: rmse\n")
    stage = root / "stage-13"
    project = stage / "refine_sandbox_v1/_project"
    project.mkdir(parents=True)
    code = "# Add the requested seed-block audit\nprint('rmse: 0.625')\n"
    (project / "main.py").write_text(code)
    write(project / "artifacts/results.json", supplemented())
    receipt = {
        "operation": "execute", "payload": {"project_dir": str(project)},
        "result": {"returncode": 0, "stdout": "rmse: 0.625", "provenance": {
            "runtime": "docker", "network": "none",
            "input_sha256": {"main.py": digest(project / "main.py")},
            "output_sha256": {str(p.relative_to(project)): digest(p)
                              for p in project.rglob("*") if p.is_file()},
        }},
    }
    port = SimpleNamespace(context={}, receipts=[receipt])
    monkeypatch.setattr("researchclaw.pipeline.stage_impls._code_evidence.runtime", lambda: port)
    monkeypatch.setattr("researchclaw.experiment.scientific_refinement.runtime", lambda: port)
    return root, stage, project, {"main.py": code}, port


def verdict():
    return {
        "approved": True, "protocol_preserved": True, "requirements_addressed": True,
        "reason": "Existing data preserved and the requested grouped audit is available.",
        "checks": [{"requirement": "Seed-block uncertainty", "addressed": True,
                    "evidence_pointers": ["/analyses/block_audit"],
                    "code_references": [{"path": "main.py", "start_line": 1, "end_line": 2}]}],
    }


def run_review(pair, model):
    root, stage, project, files, _ = pair
    return review_additive_refinement(
        root, stage, project, files,
        [{"requested_changes": ["Seed-block uncertainty"]}], model, iteration=1,
    )


def test_review_sees_complete_candidate_source_protocol_and_original_identity(executed_pair):
    requests = []

    def chat(messages, **kwargs):
        requests.append(json.loads(messages[0]["content"]))
        return SimpleNamespace(content=json.dumps(verdict()))

    result = run_review(executed_pair, SimpleNamespace(chat=chat))
    assert result["approved"]
    supplied = requests[0]
    assert supplied["execution"]["returncode"] == 0
    assert "measured_metrics" not in supplied["execution"]
    assert supplied["execution"]["stdout_metric_count"] == 1
    assert "seeds: [0, 1]" in supplied["approved_protocol"]
    assert supplied["current_complete_source"] == executed_pair[3]
    assert supplied["current_complete_results"]["analyses"]["h3"]["decision"] == "inconclusive"
    assert supplied["preservation_check"]["outcome_records"] == 2
    assert supplied["baseline_artifact"]["sha256"] != supplied["candidate_artifact"]["sha256"]


@pytest.mark.parametrize("failure", ["rejected", "missing_pointer", "source_line", "empty_checks"])
def test_unsubstantiated_or_negative_review_never_selects_candidate(executed_pair, failure):
    review = verdict()
    if failure == "rejected":
        review["approved"] = False
    elif failure == "missing_pointer":
        review["checks"][0]["evidence_pointers"] = ["/not_saved"]
    elif failure == "source_line":
        review["checks"][0]["code_references"][0]["end_line"] = 10000
    else:
        review["checks"] = []
    model = SimpleNamespace(chat=lambda *a, **k: SimpleNamespace(content=json.dumps(review)))
    assert not run_review(executed_pair, model)["approved"]


@pytest.mark.parametrize("failure", ["output_changed", "other_project", "failed_execution"])
def test_model_cannot_approve_unexecuted_or_changed_candidate(executed_pair, failure):
    _, _, project, _, port = executed_pair
    if failure == "output_changed":
        write(project / "artifacts/results.json", {"fabricated": 1})
    elif failure == "other_project":
        port.receipts[0]["payload"]["project_dir"] = str(project.parent / "elsewhere")
    else:
        port.receipts[0]["result"]["returncode"] = 1

    def forbidden(*args, **kwargs):
        pytest.fail("Invalid execution evidence must be rejected before model review")

    assert not run_review(executed_pair, SimpleNamespace(chat=forbidden))["approved"]


def test_equal_values_are_allowed_when_the_original_study_has_them():
    base = original()
    base["metric_records"][1]["rmse"] = 0.5
    candidate = copy.deepcopy(base)
    candidate["analyses"]["identity_audit"] = {"legitimate_equal_values": True}
    assert verify_additive_results(base, candidate)["outcome_records"] == 2


@pytest.fixture
def scoped_pair(executed_pair):
    root, stage, project, files, port = executed_pair
    baseline = root / "stage-12/runs/sandbox/_project/artifacts/results.json"
    base = original()
    for row in base["metric_records"]:
        row["seed_id"] = row["seed"]
    write(baseline, base)
    receipt_path = root / "stage-12/selection_receipt.json"
    receipt = json.loads(receipt_path.read_text())
    receipt["project_hashes"]["artifacts/results.json"] = digest(baseline)
    write(receipt_path, receipt)
    candidate = copy.deepcopy(base)
    candidate["analyses"]["block_audit"] = {"n_blocks": 2}
    candidate["analyses"]["large_audit"] = [
        {"seed_id": i % 2, "rmse": i / 100, "null": None,
         "condition": "a" if i % 3 else "b", "nested": [{"value": i}]}
        for i in range(120)
    ]
    write(project / "artifacts/results.json", candidate)
    hashes = port.receipts[0]["result"]["provenance"]["output_sha256"]
    hashes["artifacts/results.json"] = digest(project / "artifacts/results.json")
    return executed_pair, base, candidate


def scoped_verdict(item):
    result = verdict()
    scope = item["review_scope"]
    result["scope_id"] = scope["scope_id"]
    if scope["kind"] == "seed_audit":
        result["reviewed_arrays"] = [{k: a[k] for k in ("source_pointer", "record_count")}
                                     for a in scope["required_arrays"]]
        result["checks"][0]["evidence_pointers"] = [
            a["source_pointer"] + "/" + str(a["indices"][0]) for a in scope["required_arrays"]
        ]
    return result


def test_scoped_review_requires_all_scopes_and_preserves_raw_evidence(scoped_pair):
    from researchclaw.experiment.evidence import expand_projection, project_structured_results
    from researchclaw.experiment.review_scopes import (
        at_pointer,
        build_review_scopes,
        reviewed_projection,
    )

    pair, base, candidate = scoped_pair
    requests = []

    def chat(messages, **kwargs):
        item = json.loads(messages[0]["content"])
        requests.append(item)
        return SimpleNamespace(content=json.dumps(scoped_verdict(item)))

    result = run_review(pair, SimpleNamespace(chat=chat))
    assert result["approved"]
    assert len(requests) == 2
    assert requests[0]["scoped_results"]["metric_records"]["row_count"] == 2
    assert requests[0]["scoped_results"]["analyses"]["h3"] == base["analyses"]["h3"]
    stage = pair[1]
    manifest = json.loads((stage / "scientific-refinement-001-scopes.json").read_text())
    inp = json.loads((stage / "scientific-refinement-001-input.json").read_text())
    # Force one seed per scope to exercise interleaved, nonlocal original indices.
    manifest_one, scopes = build_review_scopes(inp, base, candidate, seeds_per_batch=1)
    covered = []
    for item in scopes[1:]:
        rows = expand_projection(item["scoped_results"]["analyses"]["large_audit"])
        for row in rows:
            assert at_pointer(candidate, row["source_pointer"]) == row["record"]
            covered.append(row["source_pointer"])
    assert len(set(covered)) == len(covered) == 120
    assert manifest_one["arrays"][0]["assignments"][1]["indices"][0] == 1
    from researchclaw.experiment.review_scopes import validate_scope_review

    other_seed = scoped_verdict(scopes[1])
    other_seed["checks"][0]["evidence_pointers"] = ["/analyses/large_audit/1"]
    with pytest.raises(ValueError, match="outside its assigned scope"):
        validate_scope_review(other_seed, scopes[1]["review_scope"])
    view = reviewed_projection(project_structured_results(candidate, inp["candidate_artifact"]),
                               candidate, manifest, result)
    assert view["metric_records"] == inp["current_complete_results"]["metric_records"]
    assert view["analyses"]["h3"] == base["analyses"]["h3"]
    assert view["analyses"]["large_audit"]["record_count"] == 120
    assert candidate["analyses"]["large_audit"][1]["rmse"] == 0.01


@pytest.mark.parametrize("fault", [
    "scope", "count", "missing_array", "outside", "no_citation", "global_withheld", "rejected",
])
def test_scoped_review_rejects_incomplete_or_out_of_scope_evidence(scoped_pair, fault):
    pair, _, _ = scoped_pair
    calls = []

    def chat(messages, **kwargs):
        item = json.loads(messages[0]["content"])
        review = scoped_verdict(item)
        calls.append(item)
        if item["review_scope"]["kind"] == "global":
            if fault == "global_withheld":
                review["checks"][0]["evidence_pointers"] = ["/analyses/large_audit/0"]
            elif fault == "rejected":
                review["approved"] = False
                review["reason"] = "The requested scientific reanalysis is incorrect."
        else:
            if fault == "scope":
                review["scope_id"] = "wrong"
            elif fault == "count":
                review["reviewed_arrays"][0]["record_count"] -= 1
            elif fault == "missing_array":
                review["reviewed_arrays"] = []
            elif fault == "outside":
                review["checks"][0]["evidence_pointers"] = ["/analyses/large_audit/120"]
            elif fault == "no_citation":
                review["checks"][0]["evidence_pointers"] = ["/analyses/block_audit"]
        return SimpleNamespace(content=json.dumps(review))

    result = run_review(pair, SimpleNamespace(chat=chat))
    assert result["approved"] is False
    if fault in {"rejected", "global_withheld"}:
        assert len(calls) == 1
    if fault == "rejected":
        assert "incorrect" in result["reason"]


def test_transport_failure_after_one_scope_never_saves_overall_approval(scoped_pair):
    pair, _, _ = scoped_pair

    def chat(messages, **kwargs):
        item = json.loads(messages[0]["content"])
        if item["review_scope"]["kind"] != "global":
            raise RuntimeError("provider unavailable")
        return SimpleNamespace(content=json.dumps(scoped_verdict(item)))

    with pytest.raises(RuntimeError, match="provider unavailable"):
        run_review(pair, SimpleNamespace(chat=chat))
    assert (pair[1] / "scientific-refinement-001-global-verdict.json").is_file()
    assert not (pair[1] / "scientific-refinement-001-verdict.json").exists()


def test_review_projection_rejects_changed_or_partial_evidence(scoped_pair):
    from researchclaw.experiment.evidence import project_structured_results
    from researchclaw.experiment.review_scopes import reviewed_projection

    pair, _, candidate = scoped_pair
    model = SimpleNamespace(chat=lambda messages, **kwargs: SimpleNamespace(
        content=json.dumps(scoped_verdict(json.loads(messages[0]["content"])))),
    )
    result = run_review(pair, model)
    manifest = json.loads((pair[1] / "scientific-refinement-001-scopes.json").read_text())
    projection = project_structured_results(candidate, result["candidate_artifact"])
    partial = copy.deepcopy(result)
    partial["scope_reviews"].pop()
    with pytest.raises(ValueError, match="incomplete"):
        reviewed_projection(projection, candidate, manifest, partial)
    changed = copy.deepcopy(candidate)
    changed["analyses"]["large_audit"][0]["rmse"] = 10
    with pytest.raises(ValueError, match="contents changed"):
        reviewed_projection(projection, changed, manifest, result)


def test_selected_experiment_verifies_review_hashes_before_using_audit_references(scoped_pair):
    from researchclaw.experiment.selection import selected_experiment

    pair, _, _ = scoped_pair
    root, stage, project, _, port = pair
    model = SimpleNamespace(chat=lambda messages, **kwargs: SimpleNamespace(
        content=json.dumps(scoped_verdict(json.loads(messages[0]["content"])))),
    )
    result = run_review(pair, model)
    assert result["approved"]
    execution = project.parent / "execution-001.json"
    write(execution, port.receipts[0]["result"])
    receipt = {
        "selected_project": str(project.relative_to(root)),
        "project_hashes": port.receipts[0]["result"]["provenance"]["output_sha256"],
        "execution_receipt": str(execution.relative_to(root)),
        "execution_receipt_sha256": digest(execution),
        "metrics": {"rmse": 0.625}, "execution_id": "audited-result",
        "scientific_audit_review": {
            kind: {"path": str(path.relative_to(root)), "sha256": digest(path)}
            for kind, path in {
                "manifest": stage / "scientific-refinement-001-scopes.json",
                "verdict": stage / "scientific-refinement-001-verdict.json",
            }.items()
        },
    }
    write(stage / "selection_receipt.json", receipt)
    selected = selected_experiment(root, include_measurements=True)
    assert selected["structured_results"]["analyses"]["large_audit"]["record_count"] == 120
    assert any(m["source"]["pointer"] == "/analyses/large_audit/119/rmse"
               for m in selected["measurements"])
    (stage / "scientific-refinement-001-verdict.json").write_text('{"approved":true}')
    with pytest.raises(ValueError, match="review changed"):
        selected_experiment(root)


def test_canonical_file_fragment_pointers_are_accepted_without_changing_raw_reply(executed_pair):
    review = verdict()
    review["checks"][0]["evidence_pointers"] = ["data/results.json#/analyses/block_audit"]
    model = SimpleNamespace(chat=lambda *a, **k: SimpleNamespace(content=json.dumps(review)))
    result = run_review(executed_pair, model)
    assert result["approved"]
    assert result["checks"][0]["evidence_pointers"] == ["/analyses/block_audit"]
    saved = json.loads((executed_pair[1] / "scientific-refinement-001-response.json").read_text())
    assert saved["response"]["checks"][0]["evidence_pointers"] == [
        "data/results.json#/analyses/block_audit",
    ]


def test_invalid_locator_cannot_erase_substantive_rejection(executed_pair):
    review = verdict()
    review.update(approved=False, reason="Seven equal outputs still need a cause-level audit.")
    review["checks"][0]["evidence_pointers"] = ["other-file.json#/analyses/block_audit"]
    model = SimpleNamespace(chat=lambda *a, **k: SimpleNamespace(content=json.dumps(review)))
    result = run_review(executed_pair, model)
    assert result["approved"] is False
    assert result["reason"] == review["reason"]
    assert result["validation_error"]
    assert result["review"] == review


def test_executed_addition_is_eligible_without_claiming_scientific_approval(executed_pair):
    from researchclaw.experiment.scientific_refinement import verify_additive_execution

    root, stage, project, files, _ = executed_pair
    requirements = [{"requested_changes": ["Seed-block uncertainty"]}]
    result = verify_additive_execution(root, stage, project, files, requirements, iteration=1)
    assert result["eligible"] is True
    assert result["review_status"] == "pending_analysis"
    assert result["requirements"] == requirements
    assert "approved" not in result


def test_executed_addition_cannot_select_changed_measurements(executed_pair):
    from researchclaw.experiment.scientific_refinement import verify_additive_execution

    root, stage, project, files, port = executed_pair
    candidate = supplemented()
    candidate["metric_records"][0]["rmse"] = 0.01
    write(project / "artifacts/results.json", candidate)
    port.receipts[0]["result"]["provenance"]["output_sha256"]["artifacts/results.json"] = digest(
        project / "artifacts/results.json",
    )
    result = verify_additive_execution(root, stage, project, files, [], iteration=1)
    assert result["eligible"] is False
    assert "original value" in result["reason"]
