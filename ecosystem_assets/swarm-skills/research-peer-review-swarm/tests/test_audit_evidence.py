"""Unit tests for research-peer-review-swarm evidence auditor."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("audit_evidence", ROOT / "scripts/audit_evidence.py")
assert SPEC and SPEC.loader
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def test_example_manuscript_passes_audit() -> None:
    manuscript = (ROOT / "examples/manuscript.md").read_text(encoding="utf-8")
    results = json.loads((ROOT / "examples/results.json").read_text(encoding="utf-8"))
    bib = (ROOT / "examples/references.bib").read_text(encoding="utf-8")
    report = MOD.audit_manuscript(manuscript, results_data=results, bib_text=bib)
    assert report["verdict"] == "pass"
    assert report["citation_checks"]["missing_in_bib"] == []
    assert len(report["numeric_checks"]["matched_metrics"]) >= 4


def test_missing_citation_triggers_needs_revision() -> None:
    report = MOD.audit_manuscript(
        "We compare methods [@ghost2026]. RMSE is 1.5.",
        results_data={"rmse": 1.5},
        bib_text="@article{real2020, title={Real}, year={2020}}",
    )
    assert report["verdict"] == "needs_revision"
    assert "ghost2026" in report["citation_checks"]["missing_in_bib"]
