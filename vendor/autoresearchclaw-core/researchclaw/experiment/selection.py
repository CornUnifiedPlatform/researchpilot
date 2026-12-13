"""Read the single execution selected by the application scientific workflow."""

from __future__ import annotations

import json
from pathlib import Path

from researchclaw.experiment.evidence import (
    discover_result_artifact,
    file_sha256,
    project_structured_results,
    structured_measurements,
)
from researchclaw.experiment.sandbox import execution_metrics
from researchclaw.experiment.review_scopes import reviewed_projection


def selected_experiment(root: Path, *, include_measurements: bool = False) -> dict:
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
    if file_sha256(execution_path) != receipt["execution_receipt_sha256"]:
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
        if file_sha256(path) != expected:
            raise ValueError(f"Selected experiment file changed: {name}")
    result = {
        "run_id": receipt.get("execution_id"),
        "execution_id": receipt.get("execution_id"),
        "status": "completed",
        "returncode": execution["returncode"],
        "metrics": metrics,
        "stdout": execution.get("stdout", ""),
        "stderr": execution.get("stderr", ""),
        "elapsed_sec": execution.get("elapsed_seconds", 0),
        "timed_out": False,
        "selection_receipt": str(receipt_path.relative_to(root)),
        "execution_receipt": str(execution_path.relative_to(root)),
        "execution_receipt_sha256": receipt["execution_receipt_sha256"],
    }
    if receipt.get("additive_refinement"):
        result["additive_refinement"] = receipt["additive_refinement"]
    discovered = discover_result_artifact(
        root,
        project,
        hashes,
        execution,
        selected_path=receipt.get("structured_result_path"),
    )
    if discovered is not None:
        artifact, payload = discovered
        result["structured_result_artifact"] = artifact
        result["structured_results"] = project_structured_results(payload, artifact)
        audit = receipt.get("scientific_audit_review")
        if audit:
            documents = {}
            for kind in ("manifest", "verdict"):
                path = contained(audit[kind]["path"])
                if file_sha256(path) != audit[kind]["sha256"]:
                    raise ValueError("Selected scientific audit review changed")
                documents[kind] = json.loads(path.read_text(encoding="utf-8"))
            result["structured_results"] = reviewed_projection(
                result["structured_results"], payload, documents["manifest"], documents["verdict"],
            )
            result["scientific_audit_review"] = audit
        if include_measurements:
            result["measurements"] = structured_measurements(payload, result["execution_id"])
    elif include_measurements:
        # Legacy scalar-only studies still use the exact selected receipt. Keep
        # every explicit dimension instead of guessing that a bare path is a seed.
        measurements = []
        for index, (key, value) in enumerate(sorted(metrics.items()), 1):
            parts = key.split("/")
            dimensions = {}
            unlabelled = []
            for part in parts[:-1]:
                if "=" in part:
                    name, dimension = part.split("=", 1)
                    dimensions[name] = dimension
                else:
                    unlabelled.append(part)
            measurements.append(
                {
                    "id": f"m{index:05d}",
                    "metric": parts[-1],
                    "value": value,
                    "unit": "as_defined_in_protocol",
                    "condition": "/".join(unlabelled) if unlabelled else "aggregate",
                    "dimensions": dimensions,
                    "execution_id": result["execution_id"],
                    "source": {
                        "path": "data/measurements-raw.json",
                        "pointer": "/metrics/" + key.replace("~", "~0").replace("/", "~1"),
                    },
                }
            )
        result["measurements"] = measurements
    return result


def selected_measurements(root: Path) -> list[dict]:
    """Read measurements from the same verified selection used by all consumers."""
    return selected_experiment(root, include_measurements=True)["measurements"]


def reviewed_figures(root: Path) -> list[dict]:
    """Only the accepted manifest can introduce a figure into writing/export."""
    root = root.resolve()
    charts = root / "stage-14/charts"
    manifest_path = charts / "figure_manifest.json"
    if not manifest_path.is_file():
        return []
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, list):
        return []
    selected = []
    selection = None
    execution = None
    selection_path = root / "stage-13/selection_receipt.json"
    if not selection_path.is_file():
        selection_path = root / "stage-12/selection_receipt.json"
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
        if "sha256" in record and file_sha256(path) != record["sha256"]:
            raise ValueError("Reviewed figure bytes changed after review")
        provenance_fields = {
            "selection_receipt",
            "execution_id",
            "selected_project",
            "project_path",
        }
        if provenance_fields.intersection(record):
            if not provenance_fields.issubset(record) or not record.get("sha256"):
                raise ValueError("Reviewed figure has incomplete execution provenance")
            if selection is None:
                selection = json.loads(selection_path.read_text(encoding="utf-8"))
                execution_path = (root / selection["execution_receipt"]).resolve()
                execution_path.relative_to(root)
                if file_sha256(execution_path) != selection["execution_receipt_sha256"]:
                    raise ValueError("Reviewed figure execution receipt changed")
                execution = json.loads(execution_path.read_text(encoding="utf-8"))
                if execution.get("returncode") != 0 or any(
                    execution.get(key)
                    for key in ("timed_out", "cancelled", "output_limit_exceeded")
                ):
                    raise ValueError("Reviewed figure execution did not complete successfully")
            reviewed_selection = record["selection_receipt"]
            if (
                not isinstance(reviewed_selection, dict)
                or reviewed_selection.get("path") != str(selection_path.relative_to(root))
                or reviewed_selection.get("sha256") != file_sha256(selection_path)
                or record["execution_id"] != selection.get("execution_id")
                or record["selected_project"] != selection.get("selected_project")
            ):
                raise ValueError("Reviewed figure no longer matches the current selected execution")
            project = (root / selection["selected_project"]).resolve()
            project.relative_to(root)
            original = (project / record["project_path"]).resolve()
            original.relative_to(project)
            if (
                selection.get("project_hashes", {}).get(record["project_path"]) != record["sha256"]
                or file_sha256(original) != record["sha256"]
                or execution.get("provenance", {})
                .get("output_sha256", {})
                .get(record["project_path"])
                != record["sha256"]
            ):
                raise ValueError("Reviewed figure is not bound to its selected execution output")
            for field, filename in (
                ("review_input_sha256", "executed_figure_review_input.json"),
                ("review_response_sha256", "executed_figure_review_response.json"),
            ):
                if field in record and file_sha256(charts / filename) != record[field]:
                    raise ValueError("Reviewed figure scientific review evidence changed")
        selected.append(record)
    return selected
