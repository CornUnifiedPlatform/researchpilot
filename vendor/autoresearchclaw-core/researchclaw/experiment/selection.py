"""Read the single execution selected by the application scientific workflow."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from researchclaw.experiment.sandbox import execution_metrics


def selected_experiment(root: Path) -> dict:
    root = root.resolve()
    receipt_path = root / "stage-13/selection_receipt.json"
    if not receipt_path.is_file():
        receipt_path = root / "stage-12/selection_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))

    def contained(relative: str) -> Path:
        path = (root / relative).resolve()
        path.relative_to(root)
        return path

    execution_path = contained(receipt["execution_receipt"])
    if (
        hashlib.sha256(execution_path.read_bytes()).hexdigest()
        != receipt["execution_receipt_sha256"]
    ):
        raise ValueError("Selected execution receipt changed")
    execution = json.loads(execution_path.read_text(encoding="utf-8"))
    if (
        execution.get("returncode") != 0
        or execution.get("timed_out")
        or execution.get("cancelled")
        or execution.get("output_limit_exceeded")
    ):
        raise ValueError("Selected experiment did not complete successfully")
    metrics = execution_metrics(execution)
    if not metrics or metrics != receipt.get("metrics"):
        raise ValueError("Selected measurements differ from the exact execution")
    project = contained(receipt["selected_project"])
    hashes = receipt.get("project_hashes", {})
    if not hashes or "main.py" not in hashes:
        raise ValueError("Selected experiment lacks source hashes")
    for name, expected in hashes.items():
        path = (project / name).resolve()
        path.relative_to(project)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Selected experiment file changed: {name}")
    result = {
        "run_id": receipt.get("execution_id"),
        "execution_id": receipt.get("execution_id"),
        "status": "completed",
        "metrics": metrics,
        "stdout": execution.get("stdout", ""),
        "stderr": execution.get("stderr", ""),
        "elapsed_sec": execution.get("elapsed_seconds", 0),
        "timed_out": False,
        "selection_receipt": str(receipt_path.relative_to(root)),
    }
    results_file = project / "results.json"
    if results_file.is_file() and "results.json" in hashes:
        result["structured_results"] = json.loads(results_file.read_text(encoding="utf-8"))
    return result


def reviewed_figures(root: Path) -> list[dict]:
    """Only the accepted manifest can introduce a figure into writing/export."""
    charts = root / "stage-14/charts"
    manifest_path = charts / "figure_manifest.json"
    if not manifest_path.is_file():
        return []
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, list):
        return []
    selected = []
    for record in manifest:
        if not isinstance(record, dict) or record.get("review_passed") is not True:
            continue
        relative = record.get("file_path", "")
        if not isinstance(relative, str) or not relative.startswith("charts/"):
            continue
        path = (root / "stage-14" / relative).resolve()
        path.relative_to(charts.resolve())
        if not path.is_file():
            raise ValueError("Selected reviewed figure is missing")
        selected.append(record)
    return selected
