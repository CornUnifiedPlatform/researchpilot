"""Unit tests for reproducible-experiment-runner."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "run_isolated_experiment", ROOT / "scripts/run_isolated_experiment.py"
)
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def test_sample_experiment_runs_and_emits_receipt(tmp_path: Path) -> None:
    receipt = MOD.run_experiment(
        ROOT / "examples/sample_experiment.py",
        tmp_path / "run",
        mode="subprocess",
        timeout=30,
    )
    assert receipt["status"] == "ok"
    assert receipt["exit_code"] == 0
    assert receipt["metrics_valid"] is True
    assert (tmp_path / "run/execution_receipt.json").is_file()
    assert any(a["path"] == "results.json" and len(a["sha256"]) == 64 for a in receipt["artifacts"])
