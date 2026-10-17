from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_presentation import (
    DeckError,
    accuracy_comparison,
    actual_figure_path,
    font_run,
    intervention_display_text,
    measured_sample_fractions,
    select_presentation_intervention,
)  # noqa: E402


def _snapshot(run_id: str, artifacts: list[dict]) -> dict:
    return {"id": run_id, "active_revision": 2, "artifacts": artifacts}


def _analysis() -> dict:
    return {"figures": [{"preview": "analysis/figure-1.png"}]}


def _figure_artifact(
    run_id: str,
    revision_id: int,
    relative_path: str,
    *,
    state: str = "valid",
) -> dict:
    return {
        "run_id": run_id,
        "revision_id": revision_id,
        "stage": "analysis",
        "kind": "figure",
        "state": state,
        "relative_path": relative_path,
    }


def test_figure_path_uses_valid_manifest_path_from_retained_revision(tmp_path: Path) -> None:
    run_id = "run-123"
    artifact_root = tmp_path / run_id
    figure = artifact_root / "revisions" / "r1" / "analysis" / "figure-1.png"
    figure.parent.mkdir(parents=True)
    figure.write_bytes(b"png")
    snapshot = _snapshot(
        run_id,
        [
            _figure_artifact(run_id, 2, "revisions/r2/analysis/figure-1.png", state="stale"),
            _figure_artifact(run_id, 1, "revisions/r1/analysis/figure-1.png"),
        ],
    )

    resolved = actual_figure_path(snapshot, _analysis(), artifact_root)

    assert resolved == figure.resolve()


def test_figure_path_rejects_manifest_paths_outside_run_root(tmp_path: Path) -> None:
    run_id = "run-123"
    snapshot = _snapshot(
        run_id,
        [_figure_artifact(run_id, 1, "../outside/analysis/figure-1.png")],
    )

    with pytest.raises(DeckError, match="escapes the selected artifact root"):
        actual_figure_path(snapshot, _analysis(), tmp_path / run_id)


def test_figure_path_fails_when_manifest_file_is_missing(tmp_path: Path) -> None:
    run_id = "run-123"
    snapshot = _snapshot(
        run_id,
        [_figure_artifact(run_id, 1, "revisions/r1/analysis/figure-1.png")],
    )

    with pytest.raises(DeckError, match="does not exist under the artifact root"):
        actual_figure_path(snapshot, _analysis(), tmp_path / run_id)


def test_figure_path_ignores_manifest_entries_from_another_run(tmp_path: Path) -> None:
    run_id = "run-123"
    snapshot = _snapshot(
        run_id,
        [_figure_artifact("other-run", 1, "revisions/r1/analysis/figure-1.png")],
    )

    with pytest.raises(DeckError, match="No valid locally available figure artifact"):
        actual_figure_path(snapshot, _analysis(), tmp_path / run_id)


def test_presentation_prefers_latest_effective_research_change_over_writer_recovery() -> None:
    plan_change = {
        "revision_id": 2,
        "restart_from": "plan",
        "effective_at": "experiment",
        "instruction": "Add KNN imputation alongside median imputation.",
    }
    writer_recovery = {
        "revision_id": 3,
        "restart_from": "writing",
        "effective_at": "writing",
        "instruction": "Repair truncated manuscript sections and formatting.",
    }
    snapshot = {
        "interventions": [plan_change, writer_recovery],
        "plan": {"imputations": ["median", "knn"]},
    }

    selected = select_presentation_intervention(snapshot)

    assert selected == plan_change
    assert "KNN" in intervention_display_text(snapshot, selected)


def test_presentation_does_not_claim_an_ineffective_intervention() -> None:
    snapshot = {
        "interventions": [
            {"revision_id": 2, "restart_from": "plan", "instruction": "Add KNN."}
        ]
    }

    assert select_presentation_intervention(snapshot) is None


def test_font_run_sets_east_asian_fonts_on_drawingml_run() -> None:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    shape = slide.shapes.add_textbox(0, 0, 100, 100)
    run = shape.text_frame.paragraphs[0].add_run()

    font_run(run, 12)

    rpr = run._r.get_or_add_rPr()
    latin = rpr.find(qn("a:latin"))
    east_asian = rpr.find(qn("a:ea"))
    complex_script = rpr.find(qn("a:cs"))
    assert east_asian.get("typeface") == "WenQuanYi Zen Hei"
    assert complex_script.get("typeface") == "WenQuanYi Zen Hei"
    assert list(rpr).index(latin) < list(rpr).index(east_asian) < list(rpr).index(complex_script)


def test_accuracy_comparison_uses_snapshot_for_sample_sizes_and_knn_reference() -> None:
    summary = []
    measured = {
        ("median", 0.5): {0.0: 0.9778, 0.4: 0.9259},
        ("median", 1.0): {0.0: 0.9926, 0.4: 0.8889},
        ("knn", 1.0): {0.0: 0.9926, 0.4: 0.9407},
    }
    for (imputation, sample_fraction), rates in measured.items():
        for missing_rate, accuracy in rates.items():
            summary.append(
                {
                    "model": "logistic_regression",
                    "imputation": imputation,
                    "sample_fraction": sample_fraction,
                    "missing_rate": missing_rate,
                    "mean_accuracy": accuracy,
                    "n_seeds": 3,
                }
            )
    experiment_rows = [
        {
            "model": "logistic_regression",
            "imputation": imputation,
            "sample_fraction": sample_fraction,
            "n_train": n_train,
            "n_test": 45,
        }
        for imputation, sample_fraction, n_train in (
            ("median", 0.5, 66),
            ("median", 1.0, 133),
            ("knn", 1.0, 133),
        )
    ]

    comparison = accuracy_comparison(summary, experiment_rows)

    assert comparison["low_label"] == "n=66"
    assert comparison["high_label"] == "n=133"
    assert comparison["low_result"]["mean_accuracy"] == 0.9259
    assert comparison["high_result"]["mean_accuracy"] == 0.8889
    assert comparison["knn_label"] == "n=133"
    assert comparison["knn_row"]["mean_accuracy"] == 0.9407
    assert comparison["test_sizes"] == [45]


def test_measured_sample_fractions_reports_all_sorted_unique_training_pools() -> None:
    rows = [
        {"sample_fraction": 1.0},
        {"sample_fraction": 0.5},
        {"sample_fraction": 1.0},
    ]

    fractions = measured_sample_fractions(rows)

    assert fractions == [0.5, 1.0]
