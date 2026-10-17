from __future__ import annotations

import importlib.util
from pathlib import Path

_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "verify_deliverables.py"
_SPEC = importlib.util.spec_from_file_location("verify_deliverables", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_VERIFIER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_VERIFIER)


def test_deliverable_verifier_rejects_csv_missing_one_required_metric() -> None:
    csv_data = (
        b"seed,model,imputation,sample_fraction,missing_rate,accuracy,macro_f1\n"
        b"11,logistic_regression,median,1.0,0.0,0.9,0.88\n"
    )
    results = {
        "rows": [
            {
                "seed": 11,
                "model": "logistic_regression",
                "imputation": "median",
                "sample_fraction": 1.0,
                "missing_rate": 0.0,
                "accuracy": 0.9,
                "balanced_accuracy": 0.9,
                "macro_f1": 0.88,
            }
        ]
    }
    errors: list[str] = []

    row_count = _VERIFIER._check_csv_against_json(csv_data, results, "summary.csv", errors)

    assert row_count == 1
    assert errors == ["summary.csv: missing classification metric columns: balanced_accuracy"]


def test_deliverable_verifier_rejects_empty_metric_cells() -> None:
    csv_data = (
        b"seed,model,imputation,sample_fraction,missing_rate,accuracy,balanced_accuracy,macro_f1\n"
        b"11,logistic_regression,median,1.0,0.0,0.9,,0.88\n"
    )
    results = {
        "rows": [
            {
                "seed": 11,
                "model": "logistic_regression",
                "imputation": "median",
                "sample_fraction": 1.0,
                "missing_rate": 0.0,
                "accuracy": 0.9,
                "balanced_accuracy": 0.9,
                "macro_f1": 0.88,
            }
        ]
    }
    errors: list[str] = []

    row_count = _VERIFIER._check_csv_against_json(csv_data, results, "summary.csv", errors)

    assert row_count == 1
    assert errors == ["summary.csv: row 2 is missing balanced_accuracy"]
