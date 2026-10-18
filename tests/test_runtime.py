from __future__ import annotations

import json
from pathlib import Path

import pytest
from openjiuwen.core.runner.callback import LLMCallEvents

from researchpilot.agents import runtime as runtime_module
from researchpilot.agents.runtime import (
    _ACTIVE_MODEL_CALL_SCOPE,
    SwarmflowResearchEngine,
    _await_swarmflow,
    _export_manifest,
    _manuscript_evidence,
    _model_output_token_limit,
    _register_model_call_budget,
    _register_token_usage,
    _restricted_agent_spec,
    _RuntimeBridge,
)
from researchpilot.agents.schemas import ResearchBrief, ReviewReport
from researchpilot.config import Settings
from researchpilot.schemas import RunCreate, Source
from researchpilot.service import ResearchService, RunControl, ServiceError
from researchpilot.storage import SQLiteStore
from researchpilot.tools.experiments import ExperimentPlan, experiment_execution_metadata


def _service(tmp_path: Path) -> tuple[ResearchService, SQLiteStore]:
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    store = SQLiteStore(settings)
    return ResearchService(settings, store=store, engine=SwarmflowResearchEngine()), store


async def test_registered_model_call_budget_counts_invokes_once_and_blocks_the_next(
    tmp_path: Path,
) -> None:
    class AbortError(RuntimeError):
        def __init__(self, message: str, *, cause: Exception) -> None:
            super().__init__(message)
            self.cause = cause

    class MockCallbackFramework:
        def __init__(self) -> None:
            self.handlers = {}

        async def register(self, event_name, callback, *, namespace):
            self.handlers[event_name] = (callback, namespace)

        async def invoke_model(self, event_name):
            callback, _namespace = self.handlers[event_name]
            await callback()

    service, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(
            dataset="wine",
            topic="Measure classification with simulated missing data",
            budgets={"max_calls": 4},
        ),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    bridge = _RuntimeBridge(
        run_id=snapshot.id,
        revision=snapshot.active_revision,
        stage="brief",
        attempt_id="attempt",
        store=store,
        service=service,
        control=RunControl(),
    )
    callback_framework = MockCallbackFramework()
    _, registered_events = await _register_model_call_budget(
        callback_framework,
        [LLMCallEvents.LLM_INVOKE_INPUT, LLMCallEvents.LLM_STREAM_INPUT],
        bridge=bridge,
        snapshot=snapshot,
        store=store,
        service=service,
        model_name="gpt-6-astra",
        abort_error_type=AbortError,
        namespace="test-runtime",
    )

    scope_token = _ACTIVE_MODEL_CALL_SCOPE.set(bridge.model_call_scope)
    try:
        await callback_framework.invoke_model(LLMCallEvents.LLM_INVOKE_INPUT)
        await callback_framework.invoke_model(LLMCallEvents.LLM_STREAM_INPUT)
        await callback_framework.invoke_model(LLMCallEvents.LLM_INVOKE_INPUT)
        await callback_framework.invoke_model(LLMCallEvents.LLM_STREAM_INPUT)
        with pytest.raises(AbortError) as raised:
            await callback_framework.invoke_model(LLMCallEvents.LLM_INVOKE_INPUT)
    finally:
        _ACTIVE_MODEL_CALL_SCOPE.reset(scope_token)

    assert registered_events == [LLMCallEvents.LLM_INVOKE_INPUT, LLMCallEvents.LLM_STREAM_INPUT]
    assert isinstance(raised.value.cause, Exception)
    assert raised.value.cause.code == "call_budget_exhausted"
    assert bridge.call_budget_exhausted is True
    refreshed = store.get_snapshot(snapshot.id)
    assert refreshed.usage["calls"] == 4
    assert refreshed.actual_models == ["gpt-6-astra"]


async def test_exhausted_token_budget_blocks_the_next_provider_request(
    tmp_path: Path,
) -> None:
    class AbortError(RuntimeError):
        def __init__(self, message: str, *, cause: Exception) -> None:
            super().__init__(message)
            self.cause = cause

    class MockCallbackFramework:
        def __init__(self) -> None:
            self.handlers = {}

        async def register(self, event_name, callback, *, namespace):
            self.handlers[event_name] = (callback, namespace)

        async def invoke_model(self, event_name):
            callback, _namespace = self.handlers[event_name]
            await callback()

    service, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(
            dataset="wine",
            topic="Measure classification with simulated missing data",
            budgets={"max_tokens": 1_000},
        ),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    service.update_usage(snapshot.id, tokens=1_000)
    bridge = _RuntimeBridge(
        run_id=snapshot.id,
        revision=snapshot.active_revision,
        stage="review",
        attempt_id="attempt",
        store=store,
        service=service,
        control=RunControl(),
    )
    callback_framework = MockCallbackFramework()
    await _register_model_call_budget(
        callback_framework,
        [LLMCallEvents.LLM_INVOKE_INPUT],
        bridge=bridge,
        snapshot=snapshot,
        store=store,
        service=service,
        model_name="gpt-6-astra",
        abort_error_type=AbortError,
        namespace="test-token-budget",
    )

    scope_token = _ACTIVE_MODEL_CALL_SCOPE.set(bridge.model_call_scope)
    try:
        with pytest.raises(AbortError) as raised:
            await callback_framework.invoke_model(LLMCallEvents.LLM_INVOKE_INPUT)
    finally:
        _ACTIVE_MODEL_CALL_SCOPE.reset(scope_token)

    assert raised.value.cause.code == "token_budget_exhausted"
    assert bridge.token_budget_exhausted is True
    assert store.get_snapshot(snapshot.id).usage["calls"] == 0
    assert store.get_snapshot(snapshot.id).usage["tokens"] == 1_000


async def test_review_provider_request_budget_blocks_structured_output_retries(
    tmp_path: Path,
) -> None:
    class AbortError(RuntimeError):
        def __init__(self, message: str, *, cause: Exception) -> None:
            super().__init__(message)
            self.cause = cause

    class MockCallbackFramework:
        def __init__(self) -> None:
            self.handlers = {}

        async def register(self, event_name, callback, *, namespace):
            self.handlers[event_name] = (callback, namespace)

        async def invoke_model(self, event_name):
            callback, _namespace = self.handlers[event_name]
            await callback()

    service, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(dataset="wine", topic="Measure classification with simulated missing data"),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    bridge = _RuntimeBridge(
        run_id=snapshot.id,
        revision=snapshot.active_revision,
        stage="review",
        attempt_id="attempt",
        store=store,
        service=service,
        control=RunControl(),
        max_stage_model_calls=1,
    )
    callback_framework = MockCallbackFramework()
    await _register_model_call_budget(
        callback_framework,
        [LLMCallEvents.LLM_INVOKE_INPUT],
        bridge=bridge,
        snapshot=snapshot,
        store=store,
        service=service,
        model_name="gpt-6-astra",
        abort_error_type=AbortError,
        namespace="test-review-retry-budget",
    )

    scope_token = _ACTIVE_MODEL_CALL_SCOPE.set(bridge.model_call_scope)
    try:
        await callback_framework.invoke_model(LLMCallEvents.LLM_INVOKE_INPUT)
        with pytest.raises(AbortError) as raised:
            await callback_framework.invoke_model(LLMCallEvents.LLM_INVOKE_INPUT)
    finally:
        _ACTIVE_MODEL_CALL_SCOPE.reset(scope_token)

    assert raised.value.cause.code == "review_retry_budget_exhausted"
    assert bridge.stage_retry_budget_exhausted is True
    assert bridge.stage_model_calls == 1
    assert store.get_snapshot(snapshot.id).usage["calls"] == 1


def test_model_output_limit_reserves_context_tokens() -> None:
    assert _model_output_token_limit("review", "short prompt", 50_000) == 4_096
    assert _model_output_token_limit("writing", "short prompt", 50_000) == 16_384
    assert _model_output_token_limit("brief", "short prompt", 3_000) < 3_000
    with pytest.raises(ServiceError) as raised:
        _model_output_token_limit("review", "x" * 500, 1_000)
    assert raised.value.code == "token_budget_exhausted"


async def test_token_usage_is_recorded_once_from_successful_response_events(
    tmp_path: Path,
) -> None:
    class MockCallbackFramework:
        def __init__(self) -> None:
            self.handlers = {}

        async def register(self, event_name, callback, *, namespace):
            self.handlers[event_name] = (callback, namespace)

        async def emit(self, event_name, **kwargs):
            callback, _namespace = self.handlers[event_name]
            await callback(**kwargs)

    service, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(dataset="wine", topic="Measure classification with simulated missing data"),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    bridge = _RuntimeBridge(
        run_id=snapshot.id,
        revision=snapshot.active_revision,
        stage="writing",
        attempt_id="attempt",
        store=store,
        service=service,
        control=RunControl(),
    )
    callback_framework = MockCallbackFramework()
    callback, registered_events = await _register_token_usage(
        callback_framework,
        [LLMCallEvents.LLM_INVOKE_OUTPUT, LLMCallEvents.LLM_STREAM_COMPLETED],
        bridge=bridge,
        snapshot=snapshot,
        service=service,
        namespace="test-runtime-usage",
    )

    scope_token = _ACTIVE_MODEL_CALL_SCOPE.set(bridge.model_call_scope)
    try:
        await callback_framework.emit(
            LLMCallEvents.LLM_INVOKE_OUTPUT,
            result={"usage_metadata": {"total_tokens": 17}},
            model_config=object(),
        )
        await callback_framework.emit(
            LLMCallEvents.LLM_STREAM_COMPLETED,
            result={"usage_metadata": {"input_tokens": 5, "output_tokens": 7}},
        )
    finally:
        _ACTIVE_MODEL_CALL_SCOPE.reset(scope_token)
    await callback_framework.emit(
        LLMCallEvents.LLM_INVOKE_OUTPUT,
        result={"usage_metadata": {"total_tokens": 100}},
    )

    assert callback is not None
    assert registered_events == [
        LLMCallEvents.LLM_INVOKE_OUTPUT,
        LLMCallEvents.LLM_STREAM_COMPLETED,
    ]
    assert store.get_snapshot(snapshot.id).usage["tokens"] == 29


def test_manuscript_evidence_keeps_all_measurements_and_marks_legacy_execution(
    tmp_path: Path,
) -> None:
    _, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(
            dataset="wine",
            topic="Measure classification with simulated missing data",
            language="zh",
        ),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    rows = [
        {
            "result_id": f"result-{index}",
            "seed": 11,
            "model": "logistic_regression",
            "imputation": "knn",
            "sample_fraction": 0.5,
            "realized_sample_fraction": 0.5,
            "missing_rate": 0.2,
            "split_id": "seed-11",
            "test_split_sha256": "test-hash",
            "train_subset_sha256": "train-hash",
            "n_train": 66,
            "n_test": 45,
            "accuracy": 0.8,
            "balanced_accuracy": 0.79,
            "macro_f1": 0.78,
            "fit_predict_seconds": 0.04,
            "preprocessing_fit_scope": "training subset only",
        }
        for index in range(72)
    ]
    summaries = [{"condition_id": f"condition-{index}"} for index in range(24)]
    claims = [
        {
            "claim_id": f"C{index:02d}",
            "values": {"mean_accuracy": 0.8, "std_accuracy": 0.01},
            "supported_by_result_ids": [f"result-{index}"],
        }
        for index in range(24)
    ]
    store.update_state(
        snapshot.id,
        brief={"title": "A stale median-only brief"},
        plan={"dataset": "wine", "models": ["logistic_regression"], "imputations": ["knn"]},
        experiments={"plan": {"dataset": "wine"}, "rows": rows, "summary": summaries},
        analysis={"claims": claims},
    )
    snapshot = store.get_snapshot(snapshot.id).model_copy(
        update={
            "interventions": [
                {
                    "id": "intervention-1",
                    "instruction": "Use the final KNN plan.",
                    "revision_id": 2,
                    "restart_from": "plan",
                    "created_at": "2026-10-17T00:00:00Z",
                    "effective_at": "plan",
                }
            ]
        }
    )

    evidence = _manuscript_evidence(snapshot, {"synthesis": "Retrieved literature synthesis."})

    assert evidence["brief"] is None
    assert len(evidence["per_seed_measurements"]["rows"]) == 72
    assert len(evidence["per_seed_measurements"]["columns"]) < 20
    assert "test_split_sha256" not in evidence["per_seed_measurements"]["columns"]
    assert len(evidence["all_condition_summaries"]["rows"]) == 24
    assert len(evidence["analysis_claims"]) == 24
    assert len(evidence["split_records"]["holdout_splits"]) == 1
    assert len(evidence["split_records"]["training_subsets"]) == 1
    assert "values" not in evidence["analysis_claims"][0]
    assert evidence["analysis_claims"][0]["supported_by_result_ids"] == ["result-0"]
    assert evidence["execution_metadata"]["source"] == "reconstructed_from_fixed_runner_contract"
    assert evidence["execution_metadata"]["runner_contract_version"] == 1
    assert evidence["execution_metadata"]["execution"]["timing_includes_both_operations"] is True
    assert evidence["execution_metadata"]["execution"]["fit_and_predict_timed_separately"] is False
    assert "min(5, n_train)" in str(evidence["execution_metadata"])


def test_review_verdict_accepts_detailed_failure_summary() -> None:
    report = ReviewReport(
        verdict="Detailed assessment: " + "x" * 400,
        major_findings=[f"Finding {index}" for index in range(9)],
        evidence_gaps=[f"Gap {index}" for index in range(9)],
        required_changes=[f"Change {index}" for index in range(9)],
        numerical_claims_consistent=False,
        citation_existence_verified=True,
        claim_support_verified=False,
    )

    assert len(report.verdict) > 240
    assert len(report.major_findings) == 9
    assert len(report.evidence_gaps) == 9
    assert len(report.required_changes) == 9


def test_execution_metadata_describes_measured_estimator_and_timing() -> None:
    metadata = experiment_execution_metadata(
        ExperimentPlan(models=["logistic_regression"], imputations=["median"])
    )

    assert metadata["source"] == "measured_runner"
    assert metadata["estimators"][0]["steps"][0]["parameters"]["strategy"] == "median"
    assert metadata["estimators"][0]["steps"][1]["class"].endswith("StandardScaler")
    assert metadata["estimators"][0]["steps"][2]["parameters"]["max_iter"] == 1000
    assert metadata["execution"]["timed_operations"] == [
        "Pipeline.fit(training_subset)",
        "Pipeline.predict(test_split)",
    ]


async def test_review_receives_paper_complete_measurements_and_reproduction_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(dataset="wine", topic="Measure classification with simulated missing data"),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    paper = "Complete paper start [@source-01] " + "x" * 17_000 + " PAPER-END-SENTINEL"
    summaries = [
        {
            "condition_id": f"condition-{index}",
            "model": "LAST-SUMMARY-SENTINEL" if index == 23 else "logistic_regression",
            "imputation": "median",
            "sample_fraction": 1.0,
            "missing_rate": 0.2,
            "n_seeds": 3,
            "mean_accuracy": 0.8,
            "std_accuracy": 0.01,
            "mean_balanced_accuracy": 0.8,
            "std_balanced_accuracy": 0.01,
            "mean_macro_f1": 0.8,
            "std_macro_f1": 0.01,
            "mean_fit_predict_seconds": 0.01,
        }
        for index in range(24)
    ]
    measurement_rows = [
        {
            "result_id": f"result-{condition}-{seed}",
            "seed": seed,
            "split_id": f"split-{seed}",
            "test_split_sha256": f"holdout-hash-{seed}",
            "train_subset_sha256": f"training-hash-{seed}",
            "model": "logistic_regression",
            "imputation": "median",
            "sample_fraction": 1.0,
            "realized_sample_fraction": 1.0,
            "missing_rate": 0.2,
            "n_train": 100,
            "n_test": 25,
            "added_missing_rate_train": 0.2,
            "added_missing_rate_test": 0.2,
            "total_missing_rate_train": 0.2,
            "total_missing_rate_test": 0.2,
            "accuracy": 0.8,
            "balanced_accuracy": 0.8,
            "macro_f1": 0.8,
            "fit_predict_seconds": 0.01,
            "preprocessing_fit_scope": "training subset only",
        }
        for condition in range(24)
        for seed in (11, 23, 37)
    ]
    measurement_rows[-1]["result_id"] = "RAW-LAST-ROW-SENTINEL"
    plan = {
        "schema_version": 1,
        "dataset": "wine",
        "models": ["logistic_regression", "random_forest"],
        "sample_fractions": [0.5, 1.0],
        "missing_rates": [0.0, 0.2, 0.4],
        "imputations": ["median", "knn"],
        "seeds": [11, 23, 37],
        "test_size": 0.25,
    }
    protocol = {
        "task": "multiclass tabular classification",
        "split": "stratified fixed train/test split per random seed",
        "holdout_test_size": 0.25,
        "fixed_holdout_per_seed": True,
        "holdout_reused_for_comparison": True,
        "holdout_used_for_selection": False,
        "hyperparameter_search": False,
        "missingness": "Synthetic MCAR on observed predictor cells.",
        "preprocessing_fit_scope": "training subset only",
        "metrics": {"accuracy": "holdout accuracy"},
        "variability": "Sample standard deviation across seeds; descriptive only.",
        "statistical_significance_tested": False,
        "limitations": ["MEASURED-PROTOCOL-LIMITATION-SENTINEL"],
    }
    execution_metadata = {
        "runner_contract_version": 1,
        "source": "measured_runner",
        "estimators": [
            {
                "model": "logistic_regression",
                "imputation": "median",
                "steps": [{"class": "MEASURED-ESTIMATOR-SENTINEL"}],
                "fit_scope": "training subset only",
            }
        ],
        "execution": {
            "cpu_threadpool_limit": 1,
            "timed_operations": ["Pipeline.fit(training_subset)", "Pipeline.predict(test_split)"],
            "timing_field": "fit_predict_seconds",
            "timing_includes_both_operations": True,
            "fit_and_predict_timed_separately": False,
        },
    }
    figure = {
        "name": "figure-1-classification-performance",
        "preview": "analysis/figure-1-classification-performance.png",
        "svg": "analysis/figure-1-classification-performance.svg",
        "pdf": "analysis/figure-1-classification-performance.pdf",
        "caption": "Holdout accuracy by simulated missingness.",
        "contract": {
            "core_conclusion": "FIGURE-CONCLUSION-SENTINEL",
            "evidence_chain": ["Points and SD derive from all seed rows."],
            "review_risks": ["The image pixels require visual inspection."],
            "exports": ["SVG", "PDF", "PNG preview"],
        },
    }
    store.update_state(
        snapshot.id,
        paper_markdown=paper,
        brief={"title": "A completed experiment"},
        plan=plan,
        experiments={
            "status": "completed",
            "plan": plan,
            "dataset": {
                "id": "wine",
                "name": "Wine recognition dataset",
                "origin": "scikit-learn bundled dataset",
                "rows": 178,
                "features": 13,
                "classes": 3,
                "downloaded": False,
            },
            "protocol": protocol,
            "execution_metadata": execution_metadata,
            "rows": measurement_rows,
            "summary": summaries,
        },
        analysis={
            "claims": [{"claim_id": "DUPLICATE-CLAIMS-SENTINEL", "text": "x" * 30_000}],
            "metric_summaries": summaries,
            "figures": [figure],
        },
        manuscript_verification={
            "citation_existence_verified": True,
            "unknown_citation_ids": ["unknown-source"],
            "unverified_source_ids": [],
            "claim_support_verified": False,
            "numeric_claims": {
                "results_section_literals_checked": True,
                "unsupported_numeric_literals": ["NUMERIC-WARNING-SENTINEL"],
                "limitation": "large duplicate detail omitted",
            },
            "claims": [{"claim_id": "DUPLICATE-CLAIMS-SENTINEL", "text": "x" * 30_000}],
        },
    )
    experiment_dir = store.run_root(snapshot.id) / "revisions/r1/experiment"
    experiment_dir.mkdir(parents=True)
    reproduction_files = {
        "requirements-reproduce.txt": "# Python 3.12.3\nscikit-learn==1.5.2\n",
        "experiment_runner.py": (
            "def _nested_subsets(y, fractions, seed):\n"
            "    return 'REPRODUCIBLE-SAMPLING-CODE-SENTINEL'\n\n"
            "def _masked_features(X, rate, seed):\n"
            "    return 'REPRODUCIBLE-MISSINGNESS-CODE-SENTINEL'\n"
        ),
    }
    for name, contents in reproduction_files.items():
        path = experiment_dir / name
        path.write_text(contents, encoding="utf-8")
        store.register_artifact(snapshot.id, snapshot.active_revision, "experiment", "code", path)
    figure_path = (
        store.run_root(snapshot.id)
        / "revisions/r1/analysis/figure-1-classification-performance.png"
    )
    figure_path.parent.mkdir(parents=True)
    figure_path.write_bytes(b"png fixture")
    store.register_artifact(
        snapshot.id, snapshot.active_revision, "analysis", "figure", figure_path
    )
    snapshot = store.get_snapshot(snapshot.id)
    source = Source(
        id="source-01",
        title="Verified metadata source",
        authors=[],
        year=2024,
        doi=None,
        url="https://example.org/source-01",
        abstract=None,
        verification_status="metadata_verified",
        available_text_scope="abstract",
        provider="crossref",
        retrieved_at="2026-10-17T00:00:00Z",
    )
    snapshot = snapshot.model_copy(update={"sources": [source]})
    captured: dict[str, str] = {}

    async def fake_generate(
        _snapshot, _store, _settings, _control, _service, _stage, prompt, _schema
    ):
        captured["prompt"] = prompt
        return {
            "verdict": "complete",
            "major_findings": ["Checked."],
            "numerical_claims_consistent": True,
            "citation_existence_verified": True,
            "claim_support_verified": False,
        }

    engine = SwarmflowResearchEngine()
    monkeypatch.setattr(engine, "_generate", fake_generate)
    await engine._review(
        snapshot,
        store,
        Settings(project_root=tmp_path, data_dir=tmp_path / "data"),
        RunControl(),
        service,
    )

    prompt = captured["prompt"]
    assert "PAPER-END-SENTINEL" in prompt
    assert "LAST-SUMMARY-SENTINEL" in prompt
    assert "NUMERIC-WARNING-SENTINEL" in prompt
    assert "source-01" in prompt
    assert "metadata_verified" in prompt
    assert "unknown-source" in prompt
    assert "DUPLICATE-CLAIMS-SENTINEL" not in prompt
    assert prompt.count(paper) == 1
    assert len(prompt) < len(paper) + 45_000
    assert all(f"condition-{index}" in prompt for index in range(24))

    audit = json.loads(prompt.partition("Compact audit evidence: ")[2])
    assert len(audit["per_seed_measurements"]["rows"]) == 72
    assert audit["per_seed_measurements"]["rows"][-1][0] == "RAW-LAST-ROW-SENTINEL"
    assert len(audit["split_records"]["holdout_splits"]) == 3
    assert audit["split_records"]["holdout_splits"][0]["test_split_sha256"].startswith(
        "holdout-hash-"
    )
    assert audit["all_condition_summaries"][-1]["model"] == "LAST-SUMMARY-SENTINEL"
    assert audit["final_plan"]["test_size"] == 0.25
    assert audit["final_plan"]["seeds"] == [11, 23, 37]
    assert audit["protocol"]["limitations"] == ["MEASURED-PROTOCOL-LIMITATION-SENTINEL"]
    assert audit["execution_metadata"]["estimators"][0]["steps"][0]["class"] == (
        "MEASURED-ESTIMATOR-SENTINEL"
    )
    assert (
        audit["reproduction"]["recorded_runtime_versions"]
        == reproduction_files["requirements-reproduce.txt"]
    )
    assert {item["name"] for item in audit["reproduction"]["files"]} == set(reproduction_files)
    assert (
        audit["reproduction"]["saved_sampling_and_missingness_implementation"][
            "_nested_subsets"
        ].count("REPRODUCIBLE-SAMPLING-CODE-SENTINEL")
        == 1
    )
    assert (
        audit["reproduction"]["saved_sampling_and_missingness_implementation"][
            "_masked_features"
        ].count("REPRODUCIBLE-MISSINGNESS-CODE-SENTINEL")
        == 1
    )
    assert audit["figures"][0]["contract"]["core_conclusion"] == "FIGURE-CONCLUSION-SENTINEL"
    assert audit["figures"][0]["generation_provenance"]["error_bars"].startswith("std_accuracy")
    assert audit["available_figure_artifacts"][0]["kind"] == "figure"
    assert audit["figure_pixels_visually_inspected"] is False
    assert "not visually" in prompt
    assert "DUPLICATE-CLAIMS-SENTINEL" not in prompt


def test_export_manifest_separates_review_gates_from_paper_generation(tmp_path: Path) -> None:
    _service_instance, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(dataset="wine", topic="Measure classification with simulated missing data"),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    store.update_state(
        snapshot.id,
        paper_markdown="# Draft manuscript",
        review={
            "verdict": "Revision required",
            "required_changes": ["Resolve the unsupported numerical claim."],
            "numerical_claims_consistent": False,
            "citation_existence_verified": True,
            "claim_support_verified": False,
        },
    )

    manifest = _export_manifest(store.get_snapshot(snapshot.id))

    assert manifest["paper_generated"] is True
    assert "paper_ready" not in manifest
    assert manifest["review_completed"] is True
    assert manifest["review_passed"] is False
    assert manifest["requires_revision"] is True
    assert manifest["requires_human_review"] is True
    assert manifest["numerical_claims_consistent"] is False

    store.update_state(
        snapshot.id,
        review={
            "verdict": "Evidence checks passed",
            "required_changes": [],
            "numerical_claims_consistent": True,
            "citation_existence_verified": True,
            "claim_support_verified": False,
        },
    )
    manifest = _export_manifest(store.get_snapshot(snapshot.id))
    assert manifest["review_passed"] is True
    assert manifest["requires_revision"] is False
    assert manifest["requires_human_review"] is True


async def test_writing_revision_rebuilds_missing_analysis_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(dataset="wine", topic="Measure classification with simulated missing data"),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    analysis = {
        "summary_path": "analysis/summary.csv",
        "evidence_path": "analysis/evidence.json",
        "figures": [{"preview": "analysis/figure.png"}],
    }
    old_root = store.run_root(snapshot.id) / "revisions" / f"r{snapshot.active_revision}"
    for path in ("analysis/summary.csv", "analysis/evidence.json", "analysis/figure.png"):
        target = old_root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"old revision")
    store.update_state(
        snapshot.id,
        experiments={"status": "completed", "rows": [], "summary": []},
        analysis=analysis,
    )
    store.create_intervention(snapshot.id, "Polish the final writing.", "writing")
    snapshot = store.get_snapshot(snapshot.id)
    engine = SwarmflowResearchEngine()
    rebuilt = {
        "summary_path": "analysis/summary.csv",
        "evidence_path": "analysis/evidence.json",
        "figures": [{"preview": "analysis/figure.png"}],
    }

    async def fake_analyze(current_snapshot, current_store):
        revision_root = (
            current_store.run_root(current_snapshot.id)
            / "revisions"
            / f"r{current_snapshot.active_revision}"
        )
        for path in ("analysis/summary.csv", "analysis/evidence.json", "analysis/figure.png"):
            target = revision_root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"rebuilt")
        return rebuilt

    monkeypatch.setattr(engine, "_analyze", fake_analyze)

    current = await engine._ensure_current_revision_analysis(snapshot, store, RunControl(), service)

    assert current.analysis == rebuilt
    assert all(
        (
            store.run_root(snapshot.id) / "revisions" / f"r{snapshot.active_revision}" / path
        ).is_file()
        for path in ("analysis/summary.csv", "analysis/evidence.json", "analysis/figure.png")
    )
    assert len([item for item in current.artifacts if item.stage == "analysis"]) == 3
    analysis_kinds = {
        item.name: item.kind for item in current.artifacts if item.stage == "analysis"
    }
    assert analysis_kinds["summary.csv"] == "results_csv"
    assert analysis_kinds["evidence.json"] == "evidence_json"


def test_restricted_agent_specs_disable_unreviewed_capabilities() -> None:
    class FakeDeepAgentSpec:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    worker = _restricted_agent_spec(
        FakeDeepAgentSpec,
        "model-spec",
        tools=["allowlisted-tool"],
        max_iterations=5,
    )
    human = _restricted_agent_spec(FakeDeepAgentSpec, "model-spec")

    for spec in (worker, human):
        assert spec.kwargs["enable_sys_operation"] is False
        assert spec.kwargs["enable_read_image_multimodal"] is False
        assert spec.kwargs["enable_skill_discovery"] is False
    assert worker.kwargs["tools"] == ["allowlisted-tool"]
    assert worker.kwargs["max_iterations"] == 5
    assert human.kwargs["tools"] is None


async def test_unsupported_brief_is_saved_and_stops_before_literature(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        project_root=tmp_path,
        data_dir=tmp_path / "data",
        api_base="https://provider.example/v1",
        api_key="test-provider-key",
    )
    store = SQLiteStore(settings)
    service = ResearchService(settings, store=store, engine=SwarmflowResearchEngine())
    snapshot = store.create_run(
        RunCreate(dataset="wine", topic="Design a laboratory process for a new battery chemistry"),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    engine = service.engine
    assert isinstance(engine, SwarmflowResearchEngine)
    unsupported_brief = ResearchBrief(
        scope_fit="unsupported",
        scope_fit_reason=(
            "This topic requires laboratory chemistry experiments; the selected CPU "
            "classification dataset cannot test that question."
        ),
        title="Unsupported laboratory chemistry request",
        research_question="Can the requested battery chemistry be developed in the lab?",
        scope="The selected workflow does not perform physical chemistry experiments.",
        objectives=["Explain the mismatch", "Suggest a classification-based alternative"],
        hypotheses=["No supported hypothesis can test battery synthesis here."],
        limitations=["No laboratory or chemical data are available in this workflow."],
    ).model_dump(mode="json")

    async def fake_generate(*_args, **_kwargs):
        return unsupported_brief

    monkeypatch.setattr(engine, "_generate", fake_generate)
    # The historical engine remains testable, but production no longer resumes
    # legacy runs through the new workflow service.
    with pytest.raises(ServiceError) as caught:
        await engine.execute(snapshot, store, settings, RunControl(), service)

    result = store.get_snapshot(snapshot.id)
    assert caught.value.code == "unsupported_research_scope"
    assert caught.value.message == unsupported_brief["scope_fit_reason"]
    assert caught.value.recoverable is False
    assert result.brief == unsupported_brief
    assert result.stages[0].status.value == "failed"
    assert result.stages[1].status.value == "pending"
    brief_artifact = next(item for item in result.artifacts if item.stage == "brief")
    assert brief_artifact.state == "valid"
    assert store.artifact_path(brief_artifact).is_file()


async def test_human_checkpoint_wait_is_not_cancelled_by_stage_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def reject_timeout(*_args, **_kwargs):
        raise AssertionError("human review must not use the model-stage timeout")

    monkeypatch.setattr(runtime_module.asyncio, "wait_for", reject_timeout)
    reply_ready = runtime_module.asyncio.Event()
    waiting = runtime_module.asyncio.create_task(
        _await_swarmflow("human_review", reply_ready.wait())
    )

    await runtime_module.asyncio.sleep(0)
    assert not waiting.done()
    reply_ready.set()
    assert await waiting is True


def test_brief_prompt_requires_topic_fit_before_reframing(tmp_path: Path) -> None:
    _service_instance, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(dataset="wine", topic="Design a laboratory process for a new battery chemistry"),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    prompt = SwarmflowResearchEngine()._brief_prompt(snapshot)

    assert "Do not mark a physical experiment, laboratory study, GPU-dependent" in prompt
    assert "Set scope_fit to unsupported" in prompt


def test_manuscript_evidence_file_is_registered_once(tmp_path: Path) -> None:
    service, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(dataset="wine", topic="A persisted test topic for CPU research"),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    evidence_path = (
        store.run_root(snapshot.id)
        / "revisions"
        / f"r{snapshot.active_revision}"
        / "paper"
        / "manuscript_evidence.json"
    )
    evidence_path.parent.mkdir(parents=True)
    evidence_path.write_text("{}", encoding="utf-8")

    SwarmflowResearchEngine()._register_manuscript_artifacts(
        snapshot,
        store,
        service,
        {"files": [{"path": "manuscript_evidence.json", "kind": "evidence_json"}]},
        RunControl(),
    )

    artifacts = [
        item
        for item in store.list_artifacts(snapshot.id)
        if item.name == "manuscript_evidence.json"
    ]
    assert len(artifacts) == 1


def test_manuscript_uses_local_copies_of_analysis_figure_files(tmp_path: Path) -> None:
    revision_root = tmp_path / "revision"
    analysis_dir = revision_root / "analysis"
    analysis_dir.mkdir(parents=True)
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"outside")
    figure = {
        "preview": "analysis/plot.png",
        "svg": "analysis/plot.svg",
        "pdf": "analysis/plot.pdf",
        "tiff": "analysis/plot.tiff",
        "caption": "Measured results",
    }
    for key, contents in (("preview", b"png"), ("svg", b"svg"), ("pdf", b"pdf"), ("tiff", b"tiff")):
        (revision_root / figure[key]).write_bytes(contents)
    unsafe = (
        outside.relative_to(revision_root)
        if outside.is_relative_to(revision_root)
        else Path("../outside.pdf")
    )
    figure["unsafe"] = unsafe.as_posix()

    prepared, files = SwarmflowResearchEngine._copy_analysis_figures(
        {"figures": [figure]}, revision_root, revision_root / "paper"
    )

    copied = prepared["figures"][0]
    assert copied["preview"] == "figures/plot.png"
    assert copied["pdf"] == "figures/plot.pdf"
    assert all((revision_root / "paper" / item["path"]).is_file() for item in files)
    assert {item["kind"] for item in files} == {"figure"}
    assert copied["unsafe"] == unsafe.as_posix()
    assert not (revision_root / "paper" / "outside.pdf").exists()


async def test_knn_raw_distance_limitation_is_present_in_paper_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, store = _service(tmp_path)
    snapshot = store.create_run(
        RunCreate(
            dataset="wine",
            topic="Measure classification with simulated missing data",
            language="zh",
        ),
        requested_model="gpt-6-astra",
        workflow_version="legacy-8-v1",
    )
    store.update_state(
        snapshot.id,
        plan={"imputations": ["knn"]},
        experiments={"protocol": {"limitations": []}, "summary": []},
    )
    snapshot = store.get_snapshot(snapshot.id)
    settings = Settings(project_root=tmp_path, data_dir=tmp_path / "data")
    engine = SwarmflowResearchEngine()
    captured: dict[str, object] = {}

    async def fake_generate(
        _snapshot, _store, _settings, _control, _service, _stage, prompt, _schema
    ):
        captured["prompt"] = prompt
        return {"limitations": "The fixed comparison does not establish population effects."}

    def fake_render(sections, _results, _sources, _analysis, _output_dir, _language):
        captured["sections"] = sections
        return {"paper_markdown": "# Measured paper", "files": []}

    async def direct_to_thread(function, *args):
        return function(*args)

    from researchpilot.tools import manuscript

    monkeypatch.setattr(engine, "_generate", fake_generate)
    monkeypatch.setattr(manuscript, "render_manuscript", fake_render)
    monkeypatch.setattr(runtime_module.asyncio, "to_thread", direct_to_thread)

    result = await engine._write_manuscript(
        snapshot,
        store,
        settings,
        RunControl(),
        service,
    )

    prompt = str(captured["prompt"])
    limitations = str(captured["sections"]["limitations"])
    assert "completed empirical research report" in prompt
    assert "2,000-3,500 Chinese characters" in prompt
    assert "do not restate all 24 condition rows" in prompt
    assert "依据原始特征值计算邻居距离" in prompt
    assert "固定流程的描述性比较" in prompt
    assert "依据原始特征值计算邻居距离" in limitations
    assert result["paper_markdown"] == "# Measured paper"
