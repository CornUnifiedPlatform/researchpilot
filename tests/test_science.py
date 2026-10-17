from __future__ import annotations

import asyncio
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from sklearn.impute import SimpleImputer as SklearnSimpleImputer

from researchpilot.tools import experiments, literature
from researchpilot.tools.analysis import analyze_results
from researchpilot.tools.experiments import ExperimentPlan, run_experiments
from researchpilot.tools.literature import LiteratureSearchUnavailable
from researchpilot.tools.manuscript import (
    _allowed_result_numbers,
    _unsupported_numeric_literals,
    render_manuscript,
)


def _upload_csv(path: Path) -> Path:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["signal", "feature", "label"])
        for index in range(80):
            label = index % 2
            signal = 10_000 + index if index >= 64 else index
            writer.writerow([signal, label * 2 + (index % 3) * 0.1, label])
    return path


def _small_plan(data_path: Path) -> dict:
    return {
        "dataset": "upload",
        "data_path": str(data_path),
        "target_column": "label",
        "models": ["logistic_regression", "random_forest"],
        "sample_fractions": [0.5, 1.0],
        "missing_rates": [0.0],
        "imputations": ["median"],
        "seeds": [11],
    }


def test_experiment_plan_rejects_oversized_grid_and_incomplete_upload() -> None:
    with pytest.raises(ValueError, match="120 measured conditions"):
        ExperimentPlan(
            models=["logistic_regression", "random_forest"],
            sample_fractions=[0.25, 0.5, 0.75, 1.0],
            missing_rates=[0.0, 0.15, 0.3, 0.45],
            imputations=["median", "knn"],
            seeds=list(range(8)),
        )
    with pytest.raises(ValueError, match="data_path and target_column"):
        ExperimentPlan(dataset="upload")


def test_experiment_deadline_must_be_an_integer(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="deadline_seconds must be an integer"):
        run_experiments(
            {"dataset": "wine", "models": ["logistic_regression"]},
            tmp_path / "run",
            deadline_seconds=1.5,
        )


def test_experiment_marks_timeout_when_last_condition_crosses_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock_values = iter([0.0, 0.0, 0.0, 2.0, 2.0])
    monkeypatch.setattr(experiments, "time", SimpleNamespace(monotonic=lambda: next(clock_values)))
    result = run_experiments(
        {
            "dataset": "wine",
            "models": ["logistic_regression"],
            "sample_fractions": [1.0],
            "missing_rates": [0.0],
            "imputations": ["median"],
            "seeds": [11],
        },
        tmp_path / "run",
        deadline_seconds=1,
    )

    saved = json.loads((tmp_path / "run" / "results.json").read_text(encoding="utf-8"))
    assert result["status"] == saved["status"] == "timeout"
    assert len(result["rows"]) == len(saved["rows"]) == 1
    assert result["completed_conditions"] == 1
    assert result["requested_conditions"] == 1


def test_runner_fits_preprocessing_on_train_only_and_reuses_same_holdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_path = _upload_csv(tmp_path / "data.csv")
    train_indices = np.arange(64)
    test_indices = np.arange(64, 80)

    def fixed_split(*args, **kwargs):
        return train_indices.copy(), test_indices.copy()

    monkeypatch.setattr(experiments, "train_test_split", fixed_split)
    fit_maxima = []

    class RecordingImputer(SklearnSimpleImputer):
        def fit(self, X, y=None):
            fit_maxima.append(float(np.nanmax(X)))
            return super().fit(X, y)

    monkeypatch.setattr(experiments, "SimpleImputer", RecordingImputer)
    result = run_experiments(_small_plan(data_path), tmp_path / "run")

    assert result["status"] == "completed"
    assert result["protocol"]["preprocessing_fit_scope"] == "training subset only"
    assert result["protocol"]["fixed_holdout_per_seed"] is True
    assert result["protocol"]["holdout_reused_for_comparison"] is True
    assert result["protocol"]["holdout_used_for_selection"] is False
    assert len({row["test_split_sha256"] for row in result["rows"]}) == 1
    assert all(row["preprocessing_fit_scope"] == "training subset only" for row in result["rows"])
    assert all(value <= 63 for value in fit_maxima)
    assert all(row["n_test"] == len(test_indices) for row in result["rows"])

    saved_plan = json.loads((tmp_path / "run" / "plan.json").read_text(encoding="utf-8"))
    assert saved_plan["data_path"] == "uploaded_data.csv"
    assert str(data_path) not in json.dumps(saved_plan)
    assert (tmp_path / "run" / "uploaded_data.csv").is_file()
    assert (tmp_path / "run" / "experiment_runner.py").is_file()
    assert (tmp_path / "run" / "reproduce.py").is_file()
    requirements = (tmp_path / "run" / "requirements-reproduce.txt").read_text(encoding="utf-8")
    assert "numpy==" in requirements
    assert "scikit-learn==" in requirements


def test_knn_protocol_records_the_raw_feature_distance_limitation(tmp_path: Path) -> None:
    knn_plan = ExperimentPlan(dataset="wine", imputations=["knn"])
    knn_result = experiments._result_template(
        knn_plan,
        experiments._load_dataset(knn_plan, tmp_path / "knn"),
    )
    median_plan = ExperimentPlan(dataset="wine", imputations=["median"])
    median_result = experiments._result_template(
        median_plan,
        experiments._load_dataset(median_plan, tmp_path / "median"),
    )

    assert experiments.KNN_DISTANCE_LIMITATION in knn_result["protocol"]["limitations"]
    assert experiments.KNN_DISTANCE_LIMITATION not in median_result["protocol"]["limitations"]


def test_literature_search_deduplicates_provider_records_and_marks_abstract_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    openalex = {
        "id": "doi:10.1234/example",
        "title": "A verified paper",
        "authors": ["A. Author"],
        "year": 2024,
        "doi": "10.1234/example",
        "url": "https://doi.org/10.1234/example",
        "abstract": None,
        "verification_status": "metadata_verified",
        "available_text_scope": "metadata",
        "evidence_level": "metadata",
        "provider": "openalex",
        "provider_ids": {"openalex": "W123"},
        "retrieved_at": "2026-10-17T00:00:00+00:00",
    }
    crossref = {
        **openalex,
        "abstract": "Retrieved abstract text",
        "available_text_scope": "abstract",
        "evidence_level": "abstract",
        "provider": "crossref",
        "provider_ids": {"doi": "10.1234/example"},
    }

    async def fake_openalex(*_args):
        return [openalex]

    async def fake_crossref(*_args):
        return [crossref]

    monkeypatch.setattr(literature, "_fetch_openalex", fake_openalex)
    monkeypatch.setattr(literature, "_fetch_crossref", fake_crossref)
    records = asyncio.run(literature.search_literature("example", limit=3))

    assert len(records) == 1
    assert records[0]["id"] == "doi:10.1234/example"
    assert records[0]["provider"] == "crossref+openalex"
    assert records[0]["abstract"] == "Retrieved abstract text"
    assert records[0]["evidence_level"] == "abstract"
    assert records[0]["provider_ids"] == {"doi": "10.1234/example", "openalex": "W123"}


def test_literature_search_reports_total_provider_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail(*_args):
        raise RuntimeError("offline fixture")

    monkeypatch.setattr(literature, "_fetch_openalex", fail)
    monkeypatch.setattr(literature, "_fetch_crossref", fail)
    with pytest.raises(LiteratureSearchUnavailable):
        asyncio.run(literature.search_literature("example"))


def test_analysis_and_manuscript_use_measured_rows_and_reject_unknown_citations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_path = _upload_csv(tmp_path / "data.csv")

    def fixed_split(*args, **kwargs):
        return np.arange(64), np.arange(64, 80)

    monkeypatch.setattr(experiments, "train_test_split", fixed_split)
    results = run_experiments(_small_plan(data_path), tmp_path / "run")
    analysis = analyze_results(results, tmp_path / "run")
    sections = {
        "title": "A CPU-only classification study",
        "abstract": "A measured comparison.",
        "introduction": (
            "Background [@doi:10.1000/example; @fake-id] includes an invented reference."
        ),
        "related_work": "Prior work is not asserted without verified sources.",
        "methods": (
            "固定分层留出用于评估。拟合器为 "
            "`RandomForestClassifier(n_estimators=200,max_depth=None,min_samples_split=2,"
            "min_samples_leaf=1,max_features=sqrt,n_jobs=1,random_state=seed)`。"
            "目标配置 LogisticRegression(C=1.0,penalty='l2',solver='lbfgs',"
            "max_iter=5000,random_state=seed) 保持固定。"
            "种子集合为 s∈{11,23,37}。"
        ),
        "results": "Accuracy improved by 999%.",
        "discussion": "Results are descriptive.",
        "conclusion": "No significance test was run.",
        "limitations": "A small uploaded dataset bounds this demonstration.",
    }
    source = {
        "id": "doi:10.1000/example",
        "title": "A verified metadata record",
        "authors": ["A. Author"],
        "year": 2024,
        "doi": "10.1000/example",
        "url": "https://doi.org/10.1000/example",
        "verification_status": "metadata_verified",
        "available_text_scope": "metadata",
    }
    sources = [source] + [
        {
            "id": f"doi:10.1000/reference-{index}",
            "title": f"Reference {index}",
            "authors": [f"Author {index}"],
            "year": 2024,
            "doi": f"10.1000/reference-{index}",
            "url": f"https://doi.org/10.1000/reference-{index}",
            "verification_status": "metadata_verified",
            "available_text_scope": "metadata",
        }
        for index in range(2, 7)
    ]
    rendered = render_manuscript(
        sections, results, sources, analysis, tmp_path / "run", language="zh"
    )

    assert len(analysis["claims"]) == len(analysis["metric_summaries"])
    assert all(claim["supported_by_result_ids"] for claim in analysis["claims"])
    assert all(
        (tmp_path / "run" / figure[key]).is_file()
        for figure in analysis["figures"]
        for key in ("preview", "svg", "pdf", "tiff")
    )
    with Image.open(tmp_path / "run" / analysis["figures"][0]["tiff"]) as tiff:
        assert tiff.tag_v2.get(259) == 5
    assert rendered["verification"]["citation_existence_verified"] is False
    assert rendered["verification"]["unknown_citation_ids"] == ["fake-id"]
    assert rendered["verification"]["claim_support_verified"] is False
    assert "999%" in rendered["verification"]["numeric_claims"]["unsupported_numeric_literals"]
    assert "UNRESOLVED CITATION" in rendered["paper_markdown"]
    assert "[@doi:10.1000/example]" in rendered["paper_markdown"]
    assert "A verified metadata record" in rendered["paper_markdown"]
    assert "| Evidence | Model |" in rendered["paper_markdown"]
    assert any(item["kind"] == "paper_pdf" for item in rendered["files"])
    paper_tex = (tmp_path / "run" / "paper.tex").read_text(encoding="utf-8")
    assert "\\cite{rp_source_001}" in paper_tex
    assert "\\begin{longtable}" in paper_tex
    assert "\\ensuremath{\\in}" in paper_tex
    assert "\\allowbreak{}" in paper_tex
    assert r"\texttt{Logistic\allowbreak{}" in paper_tex
    assert "C01 & logistic regression &" in paper_tex
    assert rendered["verification"]["numeric_claims"]["unsupported_numeric_literals"] == [
        "999%"
    ]
    if shutil.which("xelatex"):
        assert rendered["verification"]["pdf_compiled"] is True
        latex_log = (tmp_path / "run" / "paper.log").read_text(encoding="utf-8")
        assert "Missing character: There is no ∈ (U+2208)" not in latex_log
        overfull_widths = [
            float(width)
            for width in re.findall(r"Overfull \\hbox \(([0-9.]+)pt too wide\)", latex_log)
        ]
        assert max(overfull_widths, default=0.0) <= 5.0
        if shutil.which("pdftotext"):
            pdf_text = subprocess.run(
                [
                    shutil.which("pdftotext"),
                    "-layout",
                    str(tmp_path / "run" / "paper.pdf"),
                    "-",
                ],
                capture_output=True,
                check=True,
                text=True,
            ).stdout
            pages = pdf_text.split("\f")
            figure_page = next(
                index for index, page in enumerate(pages) if "Holdout accuracy by added" in page
            )
            reference_pages = [
                (index, page)
                for index, page in enumerate(pages)
                if any(f"Author {author}" in page for author in range(2, 7))
            ]
            assert reference_pages
            assert figure_page < reference_pages[0][0]
            assert sum(
                f"Author {author}" in reference_pages[-1][1] for author in range(2, 7)
            ) >= 2
    assert "one-factor aggregate differences" in rendered["verification"]["numeric_claims"][
        "limitation"
    ]


def test_numeric_claim_gate_preserves_negative_signs() -> None:
    assert _unsupported_numeric_literals("Accuracy fell by -0.4000.", {0.4}) == ["-0.4000"]
    assert _unsupported_numeric_literals("Accuracy was 0.4000.", {0.4}) == []


def test_numeric_claim_gate_scales_percentage_rounding_tolerance() -> None:
    assert _unsupported_numeric_literals("Accuracy was 99%.", {0.5, 1.0}) == ["99%"]
    assert _unsupported_numeric_literals("Accuracy was 66.7%.", {2 / 3}) == []


def test_numeric_claim_gate_accepts_measured_percentage_points_and_numbered_headings() -> None:
    summary = [
        {
            "model": "logistic_regression",
            "imputation": "median",
            "sample_fraction": 0.5,
            "missing_rate": 0.2,
            "mean_accuracy": 0.5,
            "std_accuracy": 0.01,
            "mean_balanced_accuracy": 0.5,
            "std_balanced_accuracy": 0.01,
            "mean_macro_f1": 0.5,
            "std_macro_f1": 0.01,
            "mean_fit_predict_seconds": 0.1,
        },
        {
            "model": "logistic_regression",
            "imputation": "median",
            "sample_fraction": 1.0,
            "missing_rate": 0.2,
            "mean_accuracy": 0.5248,
            "std_accuracy": 0.0222,
            "mean_balanced_accuracy": 0.5248,
            "std_balanced_accuracy": 0.0222,
            "mean_macro_f1": 0.5248,
            "std_macro_f1": 0.0222,
            "mean_fit_predict_seconds": 0.2,
        },
    ]
    allowed = _allowed_result_numbers({"plan": {}, "dataset": {}, "rows": []}, summary)

    text = (
        "Accuracy increased by +2.48 percentage points; spread was 2.22 percentage points.\n"
        "1. First protocol item.\n"
        "2) Second protocol item.\n"
        "A separate claim says 7.00 percentage points and 99%."
    )
    assert _unsupported_numeric_literals(text, allowed) == ["7.00", "99%"]


def test_numeric_claim_gate_scopes_percentage_point_units_to_their_clause() -> None:
    summary = [
        {
            "model": "random_forest",
            "imputation": "knn",
            "sample_fraction": 0.5,
            "missing_rate": 0.0,
            "mean_accuracy": 0.9851851851851853,
            "std_accuracy": 0.02566001196398334,
            "mean_balanced_accuracy": 0.9876543209876543,
            "std_balanced_accuracy": 0.021383343303319504,
            "mean_macro_f1": 0.9865196078431372,
            "std_macro_f1": 0.02334872412163926,
            "mean_fit_predict_seconds": 0.13781830730537573,
        },
        {
            "model": "random_forest",
            "imputation": "knn",
            "sample_fraction": 0.5,
            "missing_rate": 0.4,
            "mean_accuracy": 0.8518518518518517,
            "std_accuracy": 0.051320023927966744,
            "mean_balanced_accuracy": 0.8592592592592592,
            "std_balanced_accuracy": 0.051320023927966744,
            "mean_macro_f1": 0.8578963835570826,
            "std_macro_f1": 0.05250030890825227,
            "mean_fit_predict_seconds": 0.1510126336167256,
        },
    ]
    allowed = _allowed_result_numbers({"plan": {}, "dataset": {}, "rows": []}, summary)

    result_claim = (
        "Accuracy declined by 13.33 percentage points, and condition C15 measured "
        "0.8519 +/- 0.0513."
    )
    unsupported_claim = (
        "Accuracy declined by 13.34 percentage points, and condition C15 measured "
        "0.8519 +/- 0.0514."
    )

    assert _unsupported_numeric_literals(result_claim, allowed) == []
    assert _unsupported_numeric_literals(unsupported_claim, allowed) == ["13.34", "0.0514"]


def test_numeric_claim_gate_allows_only_actual_measurement_and_summary_counts() -> None:
    allowed = _allowed_result_numbers(
        {"plan": {}, "dataset": {}, "rows": [{} for _ in range(72)]},
        [{} for _ in range(24)],
    )

    text = "The run recorded 72 measurements across 24 summaries, not 73 or 25."
    assert _unsupported_numeric_literals(text, allowed) == ["73", "25"]


def test_exported_upload_reproducer_uses_bundle_relative_data_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_path = _upload_csv(tmp_path / "source.csv")

    def fixed_split(*args, **kwargs):
        return np.arange(64), np.arange(64, 80)

    monkeypatch.setattr(experiments, "train_test_split", fixed_split)
    source = tmp_path / "source-run"
    result = run_experiments(_small_plan(data_path), source)
    assert result["status"] == "completed"

    extracted = tmp_path / "extracted-bundle"
    shutil.copytree(source, extracted)
    bundle_plan = json.loads((extracted / "plan.json").read_text(encoding="utf-8"))
    assert bundle_plan["data_path"] == "uploaded_data.csv"
    assert str(tmp_path) not in json.dumps(bundle_plan)

    subprocess.run(
        [sys.executable, "-I", str(extracted / "reproduce.py")],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "from researchpilot" not in (extracted / "experiment_runner.py").read_text(
        encoding="utf-8"
    )
    rerun = json.loads((extracted / "reproduced" / "results.json").read_text(encoding="utf-8"))
    assert rerun["status"] == "completed"
    assert rerun["dataset"]["sha256"] == result["dataset"]["sha256"]
