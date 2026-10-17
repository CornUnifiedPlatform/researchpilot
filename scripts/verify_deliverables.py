#!/usr/bin/env python3
"""Validate a downloaded ResearchPilot run without extracting its ZIP bundle."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import zipfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

METRICS = ("accuracy", "balanced_accuracy", "macro_f1")


def _safe_name(value: str) -> str:
    name = Path(value).name.strip()
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name[:120] or "artifact"


def _credentials() -> list[str]:
    values: set[str] = set()
    for name in ("API_KEY", "OPENAI_API_KEY"):
        value = os.environ.get(name, "").strip()
        if len(value) >= 8:
            values.add(value)
    try:
        from dotenv import dotenv_values

        project_root = Path(__file__).resolve().parents[1]
        value = str(dotenv_values(project_root / ".env").get("API_KEY") or "").strip()
        if len(value) >= 8:
            values.add(value)
    except Exception:
        pass
    return sorted(values, key=len, reverse=True)


def _read_json(data: bytes, label: str, errors: list[str]) -> Any:
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        errors.append(f"{label}: invalid UTF-8 JSON")
        return None


def _walk_dicts(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


def _is_number(value: Any) -> bool:
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def _record_key(record: dict[str, Any]) -> tuple[Any, ...] | None:
    if record.get("result_id"):
        return ("result_id", str(record["result_id"]))
    fields = ("seed", "model", "imputation", "sample_fraction", "missing_rate")
    if all(field in record for field in fields):
        return tuple(str(record[field]) for field in fields)
    fields = ("model", "imputation", "sample_fraction", "missing_rate")
    if all(field in record for field in fields):
        return tuple(str(record[field]) for field in fields)
    return None


def _metric_value(record: dict[str, Any], metric: str) -> Any:
    value = record.get(metric)
    if value is None:
        value = record.get(f"mean_{metric}")
    return value


def _check_csv_against_json(
    csv_bytes: bytes,
    json_result: dict[str, Any],
    label: str,
    errors: list[str],
) -> int:
    try:
        text = csv_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        headers = set(reader.fieldnames or [])
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error):
        errors.append(f"{label}: invalid UTF-8 CSV")
        return 0
    metric_columns = {
        metric: next((name for name in (metric, f"mean_{metric}") if name in headers), None)
        for metric in METRICS
    }
    if not rows:
        errors.append(f"{label}: no measured result rows")
        return 0
    missing_metrics = [metric for metric, column in metric_columns.items() if column is None]
    if missing_metrics:
        errors.append(
            f"{label}: missing classification metric columns: {', '.join(missing_metrics)}"
        )
        return len(rows)
    for index, row in enumerate(rows, start=2):
        for metric, column in metric_columns.items():
            if not column:
                continue
            if row.get(column) in (None, ""):
                errors.append(f"{label}: row {index} is missing {metric}")
                continue
            try:
                number = float(row[column])
            except (TypeError, ValueError):
                errors.append(f"{label}: row {index} has a nonnumeric {column} value")
                continue
            if not math.isfinite(number) or not 0 <= number <= 1:
                errors.append(f"{label}: row {index} has an invalid {column} value")

    result_rows = json_result.get("rows")
    summary_rows = json_result.get("summary")
    source_rows = (
        summary_rows
        if any(
            column in headers
            for column in ("mean_accuracy", "mean_balanced_accuracy", "mean_macro_f1")
        )
        else result_rows
    )
    if not isinstance(source_rows, list):
        errors.append(f"{label}: results JSON has no raw or aggregated measurement rows")
        return len(rows)
    index: dict[tuple[Any, ...], dict[str, Any]] = {}
    for candidate in source_rows:
        if isinstance(candidate, dict) and (key := _record_key(candidate)):
            index[key] = candidate
    comparisons = 0
    for csv_row in rows:
        key = _record_key(csv_row)
        expected = index.get(key) if key else None
        if expected is None:
            continue
        for metric in METRICS:
            column = metric_columns[metric]
            actual = _metric_value(csv_row, metric)
            reference = _metric_value(expected, metric)
            if column and actual not in (None, "") and _is_number(reference):
                try:
                    parsed = float(actual)
                except (TypeError, ValueError):
                    continue
                comparisons += 1
                if not math.isclose(parsed, float(reference), rel_tol=1e-9, abs_tol=1e-9):
                    errors.append(f"{label}: CSV and JSON disagree on {metric} for row {key}.")
    if index and comparisons == 0:
        errors.append(f"{label}: could not match CSV rows to saved measured JSON rows")
    return len(rows)


def _extract_citations(markdown: str) -> set[str]:
    citations: set[str] = set()
    for group in re.findall(r"\[@([^\]]+)\]", markdown):
        citations.update(
            item.strip().removeprefix("@").strip()
            for item in re.split(r"[;,]", group)
            if item.strip()
        )
    for group in re.findall(r"\\cite\w*\{([^}]+)\}", markdown):
        citations.update(item.strip() for item in group.split(",") if item.strip())
    return citations


def _bib_keys(bibtex: str) -> set[str]:
    return set(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", bibtex))


def _valid_pdf(data: bytes) -> bool:
    return data.startswith(b"%PDF-") and b"%%EOF" in data[-2_048:]


def _contains_measured_accuracy(markdown: str, result: dict[str, Any]) -> bool:
    summaries = result.get("summary")
    if not isinstance(summaries, list):
        summaries = result.get("rows")
    if not isinstance(summaries, list):
        return False
    reported: set[float] = set()
    for token in re.findall(r"(?<![\w.])\d+(?:\.\d+)?\s*%?", markdown):
        percentage = token.rstrip().endswith("%")
        try:
            number = float(token.rstrip().removesuffix("%"))
        except ValueError:
            continue
        reported.add(number / 100 if percentage else number)
    values: set[float] = set()
    for row in summaries:
        if not isinstance(row, dict):
            continue
        value = _metric_value(row, "accuracy")
        if _is_number(value) and 0.05 <= float(value) <= 1.0:
            values.add(round(float(value), 4))
    return any(
        round(reported_value, precision) == round(measured, precision)
        for measured in values
        for reported_value in reported
        for precision in (2, 3, 4)
    )


def _secret_findings(data: bytes, secrets: list[str]) -> bool:
    if any(secret.encode("utf-8") in data for secret in secrets):
        return True
    return bool(
        re.search(
            rb"(?i)(api[_-]?key|authorization|secret|password)\s*[:=]\s*[\"']?[^\s\"',;}]{12,}",
            data,
        )
        or re.search(rb"\bsk-[A-Za-z0-9_-]{12,}\b", data)
    )


def verify(run_dir: Path) -> tuple[list[str], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    summary: dict[str, Any] = {}
    run_dir = run_dir.expanduser().resolve()
    snapshot_path = run_dir / "run.json"
    bundle_path = run_dir / "bundle.zip"
    manifest_path = run_dir / "artifact_manifest.json"
    if not snapshot_path.is_file():
        return ["run.json is missing"], [], summary
    snapshot = _read_json(snapshot_path.read_bytes(), "run.json", errors)
    if not isinstance(snapshot, dict):
        return errors, warnings, summary
    summary["run_id"] = snapshot.get("id")
    summary["status"] = snapshot.get("status")
    if snapshot.get("status") != "completed":
        errors.append(f"run.json status is {snapshot.get('status')!r}, expected 'completed'")
    if not snapshot.get("topic"):
        errors.append("run.json has no research topic")
    if not snapshot.get("actual_models"):
        errors.append("run.json has no recorded model actually used")
    failed_stages = [
        stage.get("key", "unknown")
        for stage in snapshot.get("stages", [])
        if isinstance(stage, dict) and stage.get("status") != "completed"
    ]
    if failed_stages:
        errors.append(
            f"run.json contains non-completed stages: {', '.join(map(str, failed_stages))}"
        )

    if not bundle_path.is_file():
        errors.append("bundle.zip is missing")
    if not manifest_path.is_file():
        errors.append("artifact_manifest.json is missing")
    if errors and not bundle_path.is_file():
        return errors, warnings, summary

    artifact_manifest: list[dict[str, Any]] = []
    if manifest_path.is_file():
        parsed_manifest = _read_json(manifest_path.read_bytes(), "artifact_manifest.json", errors)
        if isinstance(parsed_manifest, list):
            artifact_manifest = [item for item in parsed_manifest if isinstance(item, dict)]
        else:
            errors.append("artifact_manifest.json is not a list")
    summary["artifacts"] = len(artifact_manifest)

    downloaded: dict[str, bytes] = {}
    for artifact in artifact_manifest:
        artifact_id = str(artifact.get("id") or "")
        name = _safe_name(str(artifact.get("name") or artifact_id))
        expected_path = run_dir / "artifacts" / f"{_safe_name(artifact_id)}--{name}"
        if not expected_path.is_file():
            errors.append(f"downloaded artifact is missing: {name}")
            continue
        data = expected_path.read_bytes()
        downloaded[artifact_id] = data
        expected_hash = artifact.get("sha256")
        if expected_hash and hashlib.sha256(data).hexdigest() != expected_hash:
            errors.append(f"artifact checksum does not match the API manifest: {name}")

    archive_files: dict[str, bytes] = {}
    if bundle_path.is_file():
        try:
            with zipfile.ZipFile(bundle_path) as archive:
                bad_member = archive.testzip()
                if bad_member is not None:
                    errors.append(f"bundle CRC check failed: {bad_member}")
                for info in archive.infolist():
                    pure = PurePosixPath(info.filename)
                    if pure.is_absolute() or ".." in pure.parts:
                        errors.append(f"bundle contains an unsafe path: {pure.name}")
                        continue
                    if info.is_dir():
                        continue
                    archive_files[info.filename] = archive.read(info)
        except (OSError, zipfile.BadZipFile) as error:
            errors.append(f"bundle.zip is invalid ({type(error).__name__})")
    if not archive_files:
        errors.append("bundle.zip contains no files")
    summary["bundle_files"] = len(archive_files)
    for artifact in artifact_manifest:
        relative_path = str(artifact.get("relative_path") or "")
        pure = PurePosixPath(relative_path)
        label = _safe_name(str(artifact.get("name") or relative_path or "artifact"))
        if not relative_path or pure.is_absolute() or ".." in pure.parts:
            errors.append(f"artifact manifest has an unsafe path: {label}")
            continue
        bundled = archive_files.get(pure.as_posix())
        if bundled is None:
            errors.append(f"artifact is missing from bundle: {label}")
            continue
        expected_hash = artifact.get("sha256")
        if expected_hash and hashlib.sha256(bundled).hexdigest() != expected_hash:
            errors.append(f"bundle content does not match artifact checksum: {label}")

    secrets = _credentials()
    for label, data in [
        (str(path.relative_to(run_dir)), path.read_bytes())
        for path in run_dir.rglob("*")
        if path.is_file()
    ]:
        if _secret_findings(data, secrets):
            errors.append(f"credential-like value found in {label}")
    for label, data in archive_files.items():
        if _secret_findings(data, secrets):
            errors.append(
                f"credential-like value found in bundle member {PurePosixPath(label).name}"
            )

    json_members: dict[str, Any] = {}
    for path, data in archive_files.items():
        if path.lower().endswith(".json"):
            parsed = _read_json(data, f"bundle/{PurePosixPath(path).name}", errors)
            if parsed is not None:
                json_members[path] = parsed
    result_candidates = [
        (path, item)
        for path, item in json_members.items()
        if PurePosixPath(path).name.lower() in {"results.json", "experiment_results.json"}
        and isinstance(item, dict)
    ]
    result: dict[str, Any] | None = result_candidates[0][1] if result_candidates else None
    if result is None and isinstance(snapshot.get("experiments"), dict):
        result = snapshot["experiments"]
    if result is None:
        errors.append("no experiment results JSON was found in run.json or bundle.zip")
    else:
        if result.get("status") != "completed":
            errors.append(
                f"experiment results status is {result.get('status')!r}, expected 'completed'"
            )
        rows = result.get("rows")
        if not isinstance(rows, list) or not rows:
            errors.append("experiment results JSON contains no raw measurements")
        else:
            for row in rows:
                if not isinstance(row, dict) or any(
                    not _is_number(row.get(metric)) or not 0 <= float(row[metric]) <= 1
                    for metric in METRICS
                ):
                    errors.append(
                        "experiment results JSON contains a row with missing or invalid metrics"
                    )
                    break
                if row.get("preprocessing_fit_scope") != "training subset only":
                    errors.append("experiment results do not confirm train-only preprocessing")
                    break
            identifiers = [row.get("result_id") for row in rows if isinstance(row, dict)]
            if len(identifiers) != len(set(identifiers)):
                errors.append("experiment result IDs are not unique")
            requested = result.get("requested_conditions")
            completed = result.get("completed_conditions")
            if requested is not None and completed is not None and requested != completed:
                errors.append(
                    "completed experiment reports a mismatch between requested and "
                    "completed conditions"
                )
        protocol = result.get("protocol")
        if not isinstance(protocol, dict):
            errors.append("experiment results JSON has no protocol record")
        else:
            if protocol.get("preprocessing_fit_scope") != "training subset only":
                errors.append("experiment protocol does not specify train-only preprocessing")
            if protocol.get("holdout_used_for_selection") is not False:
                errors.append(
                    "experiment protocol does not confirm that the holdout was excluded "
                    "from selection"
                )
            if protocol.get("statistical_significance_tested") is not False:
                errors.append(
                    "experiment protocol must state that no significance test was performed"
                )
        if result.get("condition_failures"):
            errors.append("completed experiment contains condition failures")
        summary["measurements"] = len(rows) if isinstance(rows, list) else 0

    csv_members = [
        (path, data)
        for path, data in archive_files.items()
        if PurePosixPath(path).name.lower()
        in {"results.csv", "experiment_results.csv", "summary.csv"}
    ]
    if not csv_members:
        errors.append("bundle.zip has no results CSV")
    elif result is not None:
        csv_rows = _check_csv_against_json(
            csv_members[0][1], result, PurePosixPath(csv_members[0][0]).name, errors
        )
        summary["csv_rows"] = csv_rows

    required_members = {
        "results.json": "measured experiment JSON",
        "plan.json": "reproducible experiment plan",
        "reproduce.py": "reproduction script",
        "analysis/evidence.json": "claim-to-measurement evidence map",
    }
    for expected, description in required_members.items():
        if not any(path.endswith(expected) for path in archive_files):
            errors.append(f"bundle.zip has no {description} ({expected})")
    if not any(
        PurePosixPath(path).suffix.lower() in {".png", ".svg", ".tiff"}
        and "figure-1-classification-performance" in PurePosixPath(path).name
        for path in archive_files
    ):
        errors.append("bundle.zip has no exported experiment figure")

    paper_members = [
        (path, data)
        for path, data in archive_files.items()
        if PurePosixPath(path).name.lower() in {"paper.md", "manuscript.md", "paper_markdown.md"}
    ]
    if not paper_members:
        errors.append("bundle.zip has no Markdown manuscript")
    else:
        try:
            paper = paper_members[0][1].decode("utf-8")
        except UnicodeDecodeError:
            paper = ""
            errors.append("the Markdown manuscript is not valid UTF-8")
        summary["paper_chars"] = len(paper)
        headings = {
            heading.lower() for heading in re.findall(r"^#{1,3}\s+(.+?)\s*$", paper, re.MULTILINE)
        }
        required_headings = {
            "abstract",
            "introduction",
            "related work",
            "methods",
            "results",
            "discussion",
            "conclusion",
            "limitations",
        }
        missing_headings = required_headings - headings
        if missing_headings:
            errors.append("manuscript is missing sections: " + ", ".join(sorted(missing_headings)))
        citations = _extract_citations(paper)
        sources = snapshot.get("sources", [])
        if not isinstance(sources, list) or not sources:
            errors.append("run.json contains no resolved scholarly source metadata")
        source_records = sources if isinstance(sources, list) else []
        source_ids: set[str] = set()
        for source in source_records:
            if not isinstance(source, dict):
                continue
            if not source.get("title") or not source.get("url"):
                errors.append("run.json contains source metadata without a title or URL")
            source_id = source.get("id")
            if source_id:
                source_ids.add(str(source_id))
            if source.get("doi"):
                source_ids.add(f"doi:{source['doi']}")
        summary["sources"] = len(source_records)
        if not citations:
            errors.append("the manuscript contains no machine-readable citations")
        bib_members = [
            data.decode("utf-8", errors="replace")
            for path, data in archive_files.items()
            if PurePosixPath(path).suffix.lower() == ".bib"
        ]
        if not bib_members:
            errors.append("bundle.zip has no BibTeX bibliography")
        else:
            keys = set().union(*(_bib_keys(item) for item in bib_members))
            missing = citations - keys - source_ids
            if missing:
                errors.append(
                    "citation IDs have no bibliography or source metadata: "
                    f"{', '.join(sorted(missing)[:8])}"
                )
            if not any(
                source.get("verification_status") in {"metadata_verified", "verified"}
                for source in source_records
                if isinstance(source, dict)
            ):
                errors.append(
                    "sources are present, but none has a verified bibliographic identifier"
                )
        if result is not None:
            has_accuracy = _contains_measured_accuracy(paper, result)
            summary["measured_accuracy_in_paper"] = has_accuracy
            if not has_accuracy:
                errors.append(
                    "the manuscript does not include a measured accuracy value "
                    "from the saved experiment results"
                )

    pdf_members = [
        (path, data)
        for path, data in archive_files.items()
        if PurePosixPath(path).suffix.lower() == ".pdf"
    ]
    if pdf_members:
        invalid = [PurePosixPath(path).name for path, data in pdf_members if not _valid_pdf(data)]
        if invalid:
            errors.append(f"invalid PDF file(s): {', '.join(invalid)}")
        if any(PurePosixPath(path).name.lower() == "paper.pdf" for path, _ in pdf_members):
            summary["pdf"] = "valid"
        else:
            summary["pdf"] = "not included"
            warnings.append("No manuscript PDF was exported; check the manuscript compiler status.")
    else:
        summary["pdf"] = "not included"
        warnings.append(
            "No PDF was exported; check the manuscript verification record for the compiler status."
        )

    required_kinds = {"paper_markdown", "results_csv"}
    present_kinds = {str(item.get("kind")) for item in artifact_manifest}
    missing_kinds = required_kinds - present_kinds
    if missing_kinds:
        errors.append(
            f"API artifact manifest is missing required kinds: {', '.join(sorted(missing_kinds))}"
        )
    return errors, warnings, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a real ResearchPilot run directory.")
    parser.add_argument("run_directory", type=Path)
    args = parser.parse_args(argv)
    errors, warnings, summary = verify(args.run_directory)
    if summary:
        print(
            "Run {run_id}: status={status}, artifacts={artifacts}, bundle_files={bundle_files}, "
            "measurements={measurements}, sources={sources}, PDF={pdf}".format(
                run_id=summary.get("run_id", "unknown"),
                status=summary.get("status", "unknown"),
                artifacts=summary.get("artifacts", 0),
                bundle_files=summary.get("bundle_files", 0),
                measurements=summary.get("measurements", 0),
                sources=summary.get("sources", 0),
                pdf=summary.get("pdf", "unchecked"),
            )
        )
    for warning in warnings:
        print(f"WARNING: {warning}")
    for error in errors:
        print(f"ERROR: {error}")
    if errors:
        return 1
    print("Deliverable verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
