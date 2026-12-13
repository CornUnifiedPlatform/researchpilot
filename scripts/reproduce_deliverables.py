#!/usr/bin/env python3
"""Reproduce a downloaded clean publication through the existing offline CPU sandbox.

The host harness uses ResearchPilot's controlled executor. The container receives
only freshly extracted code/data and a small validation launcher; no repository,
provider configuration, original attempt or source PDF is mounted in it.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import io
import json
import math
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


class ReproductionError(ValueError):
    pass


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_path(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and "\\" not in value
        and "\x00" not in value
        and not value.startswith("/")
        and not re.match(r"^[A-Za-z]:", value)
        and all(part not in {"", ".", ".."} for part in value.split("/"))
    )


def read_bundle(path: Path) -> tuple[dict[str, bytes], dict, dict, dict]:
    files: dict[str, bytes] = {}
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > 10_000 or sum(item.file_size for item in members) > 512 * 1024 * 1024:
            raise ReproductionError("Archive exceeds bounded extraction limits.")
        for member in members:
            name = member.filename.rstrip("/") if member.is_dir() else member.filename
            if not _safe_path(name) or (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise ReproductionError("Archive contains unsafe paths or symbolic links.")
            if member.is_dir():
                continue
            if name in files:
                raise ReproductionError("Archive contains duplicate members.")
            files[name] = archive.read(member)
    manifest = json.loads(files["manifest.json"])
    inventory = {item["logical_path"]: item for item in manifest["files"]}
    if len(inventory) != len(manifest["files"]) or set(inventory) != set(files) - {"manifest.json"}:
        raise ReproductionError("Manifest inventory differs from the archive.")
    for name, record in inventory.items():
        if _hash(files[name]) != record["sha256"] or len(files[name]) != record["size_bytes"]:
            raise ReproductionError(f"Archive checksum/size mismatch: {name}")
    evidence = json.loads(files["data/evidence.json"])
    selected = [item for item in evidence["execution_receipts"] if item.get("selected") is True]
    if len(selected) != 1 or selected[0]["execution_id"] != evidence["selection"]["execution_id"]:
        raise ReproductionError("Exactly one current selected execution receipt is required.")
    receipt = selected[0]["receipt"]
    provenance = receipt.get("provenance", {})
    if (
        receipt.get("returncode") != 0
        or receipt.get("timed_out")
        or receipt.get("cancelled")
        or provenance.get("runtime") != "docker"
        or provenance.get("network") != "none"
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", provenance.get("image_id", ""))
    ):
        raise ReproductionError("Selected experiment lacks a successful pinned offline receipt.")
    reproduction = manifest["reproduction"]
    command = reproduction.get("command")
    if (
        reproduction.get("directory") != "code"
        or not isinstance(command, list)
        or len(command) < 2
        or command[:2] != ["python", reproduction.get("entry_point")]
        or not all(isinstance(item, str) and "\x00" not in item for item in command)
        or not _safe_path(reproduction.get("entry_point"))
        or not _safe_path(reproduction.get("requirements"))
    ):
        raise ReproductionError("Manifest reproduction entry point/command is invalid.")
    for name in (reproduction["entry_point"], reproduction["requirements"]):
        if "code/" + name not in files:
            raise ReproductionError(f"Missing packaged reproduction input: {name}")
    return files, manifest, evidence, receipt


def proposed_plan(files: dict[str, bytes], receipt: dict) -> dict:
    """Proposal only: the caller must inspect conflicts and scientific exclusions."""
    written = {"code/" + name for name in receipt.get("artifacts", [])}
    numeric_files = sorted(
        name
        for name in written
        if name in files
        and name.endswith((".json", ".csv"))
        and PurePosixPath(name).name != "researchpilot-environment.json"
    )
    inputs = receipt["provenance"].get("input_sha256", {})
    return {
        "schema_version": 1,
        "fresh_outputs": numeric_files,
        "outputs": [
            {
                "path": name,
                "format": PurePosixPath(name).suffix[1:],
                "rtol": 1e-9,
                "atol": 1e-12,
                "exclusions": [],
            }
            for name in numeric_files
        ],
        "input_output_conflicts": [name for name in numeric_files if name[5:] in inputs],
        "uncompared_outputs": [],
        "note": "Review before execution. Exclude only explicitly justified nonscientific fields. "
        "Input/output conflicts require source investigation; do not delete scientific inputs.",
    }


def _exclusions(specification: dict, field: str) -> dict[str, str]:
    values = specification.get("exclusions", [])
    if not isinstance(values, list):
        raise ReproductionError("Comparison exclusions must be a list.")
    excluded = {}
    for item in values:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get(field), str)
            or not item[field]
            or not isinstance(item.get("reason"), str)
            or len(item["reason"].strip()) < 12
        ):
            raise ReproductionError(
                "Each excluded field needs an exact locator and concrete reason."
            )
        if item[field] in excluded:
            raise ReproductionError("Duplicate comparison exclusion.")
        excluded[item[field]] = item["reason"]
    return excluded


def validate_plan(plan: dict, files: dict[str, bytes], receipt: dict) -> None:
    if plan.get("schema_version") != 1:
        raise ReproductionError("Unsupported reproduction plan version.")
    outputs = plan.get("outputs", [])
    fresh = plan.get("fresh_outputs", [])
    if not isinstance(outputs, list) or not outputs or not isinstance(fresh, list):
        raise ReproductionError("The plan must compare actual generated JSON/CSV outputs.")
    paths = []
    for output in outputs:
        name = output.get("path")
        if not _safe_path(name) or not name.startswith("code/") or name not in files:
            raise ReproductionError("Comparison paths must name actual archived code outputs.")
        if output.get("format") not in {"json", "csv"}:
            raise ReproductionError("Scientific comparisons support structured JSON and CSV.")
        for key, default in (("rtol", 1e-9), ("atol", 1e-12)):
            tolerance = output.get(key, default)
            if (
                isinstance(tolerance, bool)
                or not isinstance(tolerance, (int, float))
                or not math.isfinite(tolerance)
                or tolerance < 0
            ):
                raise ReproductionError("Comparison tolerances must be finite and nonnegative.")
        _exclusions(output, "pointer" if output["format"] == "json" else "column")
        paths.append(name)
    if (
        len(set(paths)) != len(paths)
        or len(set(fresh)) != len(fresh)
        or not set(paths) <= set(fresh)
    ):
        raise ReproductionError(
            "Each compared output must be removed and freshly regenerated once."
        )
    produced = set(receipt.get("artifacts", []))
    inputs = receipt["provenance"].get("input_sha256", {})
    for name in fresh:
        if (
            not _safe_path(name)
            or not name.startswith("code/")
            or name not in files
            or name[5:] not in produced
        ):
            raise ReproductionError(f"Removal is not a declared generated output: {name}")
        if name[5:] in inputs:
            raise ReproductionError(
                f"Input/output conflict for {name}: it was also a recorded experiment input. "
                "Investigate the source; the helper will not guess whether it is disposable."
            )
        if name.endswith((".py", ".pyi")) or PurePosixPath(name).name.startswith("requirements"):
            raise ReproductionError(
                "Reproduction must not remove executed source/dependency files."
            )
    candidates = set(proposed_plan(files, receipt)["fresh_outputs"])
    accounted = set(paths)
    for item in plan.get("uncompared_outputs", []):
        if (
            not isinstance(item, dict)
            or item.get("path") not in candidates
            or len(str(item.get("reason", "")).strip()) < 12
        ):
            raise ReproductionError("Uncompared structured outputs need concrete explicit reasons.")
        accounted.add(item["path"])
    if candidates - accounted:
        raise ReproductionError("Plan silently omits generated structured scientific outputs.")


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def compare_output(expected: bytes, actual: bytes, spec: dict) -> dict:
    differences = []
    counts = {"numbers": 0, "values": 0, "differences": 0}
    rtol, atol = spec.get("rtol", 1e-9), spec.get("atol", 1e-12)
    used_exclusions = set()
    excluded = _exclusions(spec, "pointer" if spec["format"] == "json" else "column")

    def mismatch(path, before, after):
        counts["differences"] += 1
        if len(differences) < 50:
            differences.append({"locator": path, "expected": before, "actual": after})

    def visit(before, after, path):
        if path in excluded:
            used_exclusions.add(path)
            return
        if isinstance(before, dict) and isinstance(after, dict):
            if set(before) != set(after):
                mismatch(path, sorted(before), sorted(after))
            for key in sorted(set(before) & set(after)):
                visit(
                    before[key], after[key], path + "/" + key.replace("~", "~0").replace("/", "~1")
                )
        elif isinstance(before, list) and isinstance(after, list):
            if len(before) != len(after):
                mismatch(path + "/length", len(before), len(after))
            for index, (left, right) in enumerate(zip(before, after, strict=False)):
                visit(left, right, f"{path}/{index}")
        elif _number(before) and _number(after):
            counts["numbers"] += 1
            if not math.isclose(before, after, rel_tol=rtol, abs_tol=atol):
                mismatch(path, before, after)
        else:
            counts["values"] += 1
            if (
                type(before) is not type(after)
                or before != after
                or (isinstance(before, float) and not math.isfinite(before))
            ):
                mismatch(path, before, after)

    if spec["format"] == "json":
        visit(json.loads(expected), json.loads(actual), "")
    else:
        before_reader = csv.DictReader(io.StringIO(expected.decode("utf-8-sig")))
        after_reader = csv.DictReader(io.StringIO(actual.decode("utf-8-sig")))
        before_rows, after_rows = list(before_reader), list(after_reader)
        columns = before_reader.fieldnames or []
        if columns != after_reader.fieldnames or len(set(columns)) != len(columns):
            mismatch("columns", columns, after_reader.fieldnames)
        if len(before_rows) != len(after_rows):
            mismatch("rows", len(before_rows), len(after_rows))
        for index, (left, right) in enumerate(zip(before_rows, after_rows, strict=False)):
            if (
                set(left) != set(columns)
                or set(right) != set(columns)
                or any(value is None for value in left.values())
                or any(value is None for value in right.values())
            ):
                mismatch(f"row:{index}/structure", left, right)
            for column in columns:
                if column in excluded:
                    used_exclusions.add(column)
                    continue
                a, b = left.get(column), right.get(column)
                try:
                    numeric_a, numeric_b = float(a), float(b)
                except (TypeError, ValueError):
                    counts["values"] += 1
                    if a != b:
                        mismatch(f"row:{index}/{column}", a, b)
                    continue
                counts["numbers"] += 1
                if (
                    not math.isfinite(numeric_a)
                    or not math.isfinite(numeric_b)
                    or not math.isclose(
                        numeric_a,
                        numeric_b,
                        rel_tol=rtol,
                        abs_tol=atol,
                    )
                ):
                    mismatch(f"row:{index}/{column}", a, b)
    unused = set(excluded) - used_exclusions
    if unused:
        raise ReproductionError(
            "Exclusions do not match actual fields: " + ", ".join(sorted(unused))
        )
    return {
        "path": spec["path"],
        "passed": counts["differences"] == 0,
        **counts,
        "rtol": rtol,
        "atol": atol,
        "exclusions": spec.get("exclusions", []),
        "expected_sha256": _hash(expected),
        "actual_sha256": _hash(actual),
        "difference_examples": differences,
    }


# The launcher is trusted validation plumbing. It runs only inside the controlled
# container and never imports application code or the original research attempt.
_LAUNCHER = """import importlib.metadata, json, os, platform, re, runpy, sys
from pathlib import Path
root = Path.cwd()
spec = json.loads((root / "reproduction-request.json").read_text())
actual = {"python": platform.python_version(), "packages": {}}
errors = []
if actual["python"] != spec["python_version"]:
    errors.append("Recorded Python version differs from the pinned image")
for line in (root / "code" / spec["requirements"]).read_text().splitlines():
    line = line.strip()
    if not line or line.startswith("#"): continue
    match = re.fullmatch(r"([A-Za-z0-9_.-]+)(?:\\[[\\w,]+\\])?==([\\w.+-]+)", line)
    if not match: raise ValueError("Dependency must be pinned exactly: " + line)
    name, expected = match.groups()
    try: version = importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError: version = None
    actual["packages"][name] = version
    if version != expected: errors.append("Installed dependency differs: " + name)
actual["errors"] = errors
(root / "reproduction-environment.json").write_text(json.dumps(actual, indent=2))
if errors: raise RuntimeError("; ".join(errors))
os.chdir(root / "code")
sys.path.insert(0, str(root / "code"))
sys.argv = spec["command"][1:]
runpy.run_path(spec["entry_point"], run_name="__main__")
"""


async def reproduce(bundle: Path, output: Path, plan: dict, timeout: int) -> dict:
    from researchpilot.config import Settings
    from researchpilot.tools.generated_execution import GeneratedExecutionService

    files, manifest, _evidence, original = read_bundle(bundle)
    validate_plan(plan, files, original)
    if output.exists():
        raise ReproductionError(
            "Use a new output directory; previous validation evidence is immutable."
        )
    output.mkdir(parents=True)
    extracted = output / "extracted"
    execution = output / "execution"
    for name, data in files.items():
        target = extracted / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        if name.startswith(("code/", "data/")):
            target = execution / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    removed = []
    for name in plan["fresh_outputs"]:
        target = execution / name
        removed.append({"path": name, "sha256": _hash(target.read_bytes())})
        target.unlink()
    # Retain the archived environment as reference; a differently named fresh
    # launcher output records this invocation, so no experiment input is guessed away.
    (execution / "reproduce-entry.py").write_text(_LAUNCHER, encoding="utf-8")
    _write_json(execution / "reproduction-request.json", manifest["reproduction"])
    _write_json(output / "comparison-plan.json", plan)
    provenance = original["provenance"]
    settings = Settings(
        project_root=output,
        data_dir=output / "unused-service-data",
        execution_image=provenance["image_id"],
        execution_timeout_seconds=timeout,
        execution_memory_mb=int(provenance.get("memory_mb", 2048)),
        execution_cpus=float(provenance.get("cpus", 2)),
        execution_pids=int(provenance.get("pids_limit", 128)),
        execution_output_mb=max(
            1, int(provenance.get("workspace_limit_bytes", 256 * 1024**2)) // 1024**2
        ),
    )
    executor = GeneratedExecutionService(settings)
    report = {
        "bundle_sha256": _hash(bundle.read_bytes()),
        "candidate_id": manifest["candidate_id"],
        "run_id": manifest["run_id"],
        "revision": manifest["revision"],
        "passed": False,
        "harness_sha256": _hash(Path(__file__).read_bytes()),
        "comparison_plan_sha256": _hash((output / "comparison-plan.json").read_bytes()),
        "original_image_id": provenance["image_id"],
        "removed_stale_outputs": removed,
        "scope": "Exported code/data only; original attempt and repository absent from container",
        "uncompared_outputs": plan.get("uncompared_outputs", []),
    }
    _write_json(output / "report.json", report)
    try:
        result = await executor.run_project(
            {
                "project_dir": str(execution),
                "entry_point": "reproduce-entry.py",
                "timeout_seconds": timeout,
            },
            workspace=output,
            cancelled=lambda: False,
        )
    except RuntimeError as error:
        report.update(
            {
                "errors": [f"Controlled execution failed: {error}"],
                "actual_image_id": None,
                "comparisons": [],
            }
        )
        _write_json(output / "report.json", report)
        return report
    _write_json(output / "execution-receipt.json", result)
    (output / "stdout.txt").write_text(result.get("stdout", ""), encoding="utf-8")
    (output / "stderr.txt").write_text(result.get("stderr", ""), encoding="utf-8")
    report["actual_image_id"] = result.get("provenance", {}).get("image_id")
    report["actual_output_sha256"] = result.get("provenance", {}).get("output_sha256", {})
    report["environment"] = (
        json.loads((execution / "reproduction-environment.json").read_text())
        if (execution / "reproduction-environment.json").is_file()
        else None
    )
    errors = []
    if result.get("returncode") != 0 or result.get("timed_out") or result.get("cancelled"):
        errors.append("Independent experiment execution did not succeed.")
    if report["actual_image_id"] != provenance["image_id"]:
        errors.append("Independent execution used a different image identity.")
    comparisons = []
    generated = set(result.get("artifacts", []))
    report["fresh_artifacts"] = sorted(generated)
    for spec in plan["outputs"]:
        name = spec["path"]
        target = execution / name
        if name not in generated or not target.is_file():
            errors.append(f"Expected scientific output was not freshly generated: {name}")
            continue
        try:
            comparisons.append(compare_output(files[name], target.read_bytes(), spec))
        except (ValueError, TypeError, KeyError) as error:
            errors.append(f"Could not compare {name}: {error}")
    if not sum(item["numbers"] for item in comparisons):
        errors.append("No finite scientific numeric values were compared.")
    if any(not item["passed"] for item in comparisons):
        errors.append("Scientific result values or structure differ from the exported reference.")
    report.update({"errors": errors, "comparisons": comparisons, "passed": not errors})
    _write_json(output / "report.json", report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "bundle", type=Path, help="Downloaded final bundle.zip; original attempt unused."
    )
    parser.add_argument(
        "--prepare-plan", type=Path, help="Write a reviewable plan; do not execute code."
    )
    parser.add_argument("--plan", type=Path, help="Reviewed JSON comparison and fresh-output plan.")
    parser.add_argument(
        "--output", type=Path, help="New directory for extraction and execution evidence."
    )
    parser.add_argument("--timeout-seconds", type=int, default=1200)
    args = parser.parse_args(argv)
    try:
        bundle = args.bundle.expanduser().resolve(strict=True)
        if args.prepare_plan:
            files, _, _, receipt = read_bundle(bundle)
            if args.prepare_plan.exists():
                raise ReproductionError("Refusing to overwrite a prior comparison plan.")
            _write_json(args.prepare_plan, proposed_plan(files, receipt))
            print(f"Plan proposal saved: {args.prepare_plan}. Review before execution.")
            return 0
        if not args.plan or not args.output or not 1 <= args.timeout_seconds <= 28_800:
            parser.error("execution requires --plan, --output and a timeout in 1..28800 seconds")
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        report = asyncio.run(
            reproduce(bundle, args.output.expanduser().resolve(), plan, args.timeout_seconds)
        )
        print(
            json.dumps(
                {key: report[key] for key in ("passed", "errors", "actual_image_id")},
                ensure_ascii=False,
            )
        )
        return 0 if report["passed"] else 1
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Reproduction validation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
