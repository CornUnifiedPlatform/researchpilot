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


def _verify_legacy(run_dir: Path) -> tuple[list[str], list[str], dict[str, Any]]:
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
            errors.append("No manuscript PDF was exported; check the manuscript compiler status.")
    else:
        summary["pdf"] = "not included"
        errors.append(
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


# The versioned exporter is checked independently of the production publication gates.
# This client reads bytes from the downloaded ZIP; it never imports PublicationService.
NEW_WORKFLOW = "autoresearchclaw-23-v1"
_MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
_ALLOWED_TOP = {
    "paper.pdf",
    "paper-source",
    "code",
    "data",
    "figures",
    "README.md",
    "manifest.json",
}
_NONDELIVERABLE_PARTS = {
    "history",
    "process",
    "diagnostics",
    "logs",
    "prompts",
    "__pycache__",
    ".git",
    ".env",
    ".venv",
    ".pytest_cache",
    ".mypy_cache",
    "node_modules",
    ".DS_Store",
}
_SECTION_NAMES = {
    "abstract": ("abstract", "摘要"),
    "introduction": ("introduction", "引言", "绪论"),
    "related work": ("related work", "background", "相关工作", "文献综述", "研究背景"),
    "methods": ("method", "methodology", "方法", "研究方法"),
    "results": ("results", "结果", "实验结果"),
    "discussion": ("discussion", "讨论"),
    "limitations": ("limitations", "局限", "局限性"),
    "conclusion": ("conclusion", "结论"),
}


def _safe_archive_path(value: Any) -> bool:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        return False
    path = PurePosixPath(value)
    return (
        not path.is_absolute()
        and not re.match(r"^[A-Za-z]:", value)
        and all(part not in {"", ".", ".."} for part in value.split("/"))
        and path.as_posix() == value
    )


def _read_archive(path: Path, errors: list[str]) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > 10_000 or sum(item.file_size for item in infos) > _MAX_ARCHIVE_BYTES:
                errors.append("bundle.zip exceeds the bounded verification size")
                return files
            for info in infos:
                if not _safe_archive_path(
                    info.filename.rstrip("/") if info.is_dir() else info.filename
                ):
                    errors.append(f"bundle contains an unsafe path: {info.filename!r}")
                    continue
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    errors.append(f"bundle contains a symbolic link: {info.filename}")
                    continue
                if info.is_dir():
                    continue
                if info.filename in files:
                    errors.append(f"bundle contains a duplicate path: {info.filename}")
                    continue
                files[info.filename] = archive.read(info)
    except (OSError, RuntimeError, zipfile.BadZipFile) as error:
        errors.append(f"bundle.zip is missing or invalid ({type(error).__name__})")
    return files


def _pdf_text(data: bytes, errors: list[str]) -> tuple[str, int]:
    """Parse the actual PDF with Poppler; signature checks alone are insufficient."""
    import shutil
    import subprocess
    import tempfile

    if not _valid_pdf(data):
        errors.append("paper.pdf is not a complete PDF")
        return "", 0
    if not shutil.which("pdfinfo") or not shutil.which("pdftotext"):
        errors.append("PDF inspection requires pdfinfo and pdftotext (poppler-utils)")
        return "", 0
    with tempfile.TemporaryDirectory(prefix="researchpilot-pdf-check-") as directory:
        path = Path(directory) / "paper.pdf"
        path.write_bytes(data)
        try:
            info = subprocess.run(["pdfinfo", str(path)], capture_output=True, timeout=30)
            extracted = subprocess.run(
                ["pdftotext", "-enc", "UTF-8", "-layout", str(path), "-"],
                capture_output=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            errors.append(f"paper.pdf could not be inspected ({type(error).__name__})")
            return "", 0
    pages = re.search(rb"(?m)^Pages:\s*(\d+)", info.stdout)
    if info.returncode or extracted.returncode or not pages:
        errors.append("paper.pdf failed structural/text extraction checks")
        return "", 0
    if re.search(rb"(?m)^Encrypted:\s*yes", info.stdout):
        errors.append("paper.pdf is encrypted")
    text = extracted.stdout.decode("utf-8", errors="replace")
    if len(re.sub(r"\s", "", text)) < 100:
        errors.append("paper.pdf has no substantive selectable text")
    if "\ufffd" in text or "\u25a1" in text:
        errors.append("paper.pdf contains replacement or missing-glyph characters")
    if re.search(r"\[\s*\?\s*\]|\?\?|\[@[^\]]+\]|\\cite\w*\{", text):
        errors.append("paper.pdf contains unresolved citation or reference markers")
    return text, int(pages[1])


def _prose(markdown: str) -> str:
    """Exclude references, appendices, code, tables and display mathematics from counts."""
    markdown = re.split(
        r"(?im)^#{1,6}\s*(?:\d+[.\s]+)?(?:references|bibliography|appendi\w*|"
        r"supplement\w*|参考文献|附录|补充材料)(?:\s|$)",
        markdown,
        maxsplit=1,
    )[0]
    markdown = re.sub(r"(?ms)^\s*```.*?^\s*```\s*$", "", markdown)
    markdown = re.sub(r"(?s)\$\$.*?\$\$|\\\[.*?\\\]", "", markdown)
    markdown = re.sub(r"(?m)^\s*\|.*$|^#{1,6}\s+.*$", "", markdown)
    markdown = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", markdown)
    markdown = re.sub(r"\[@[^\]]+\]|\\cite\w*\{[^}]+\}", "", markdown)
    return markdown


def _normalized_text(value: str) -> str:
    import unicodedata

    return "".join(
        character
        for character in unicodedata.normalize("NFKC", value).casefold()
        if character.isalnum()
    )


def _normalized_quote(value: str) -> str:
    """Ignore extraction whitespace, retaining operators and super/subscript meaning.

    NFC retains mathematical compatibility characters that NFKC would collapse:
    x² and x₂ must not become indistinguishable from x2 in a claimed quotation.
    """
    import unicodedata

    return "".join(
        character
        for character in unicodedata.normalize("NFC", value).casefold()
        if not character.isspace()
    )


def _check_paper_content(
    markdown: str,
    pdf_text: str,
    manifest: dict[str, Any],
    errors: list[str],
    summary: dict[str, Any],
    *,
    full_paper: bool,
    tex_text: str = "",
) -> None:
    headings = [match.casefold() for match in re.findall(r"(?m)^#{1,6}\s+(.+)$", markdown)]
    for section, names in _SECTION_NAMES.items():
        if not any(any(name in heading for name in names) for heading in headings):
            errors.append(f"manuscript is missing section: {section}")
        if pdf_text and not any(name in pdf_text.casefold() for name in names):
            errors.append(f"paper.pdf is missing section text: {section}")
    prose = _prose(markdown)
    paragraphs = [
        paragraph.strip()
        for paragraph in re.split(r"\n\s*\n", prose)
        if len(_normalized_text(paragraph))
        >= (40 if re.search(r"[\u3400-\u9fff]", paragraph) else 80)
    ]
    normalized = [_normalized_text(paragraph) for paragraph in paragraphs]
    if len(normalized) != len(set(normalized)):
        errors.append("manuscript repeats substantial prose paragraphs (padding)")
    summary["body_words"] = len(re.findall(r"\b[A-Za-z][A-Za-z'’-]*\b", prose))
    summary["body_characters"] = len(re.findall(r"[\u3400-\u9fff]", prose))
    profile = manifest.get("quality_profile") or manifest.get("quality", {}).get("profile") or {}
    if not isinstance(profile, dict):
        errors.append("manifest quality profile must be an object")
        profile = {}
    language = profile.get("language", "zh" if summary["body_characters"] > 200 else "en")
    # Counts are an explicit lower-bound gate, not a proxy for scientific quality.
    minimum = profile.get("minimum_body_characters" if language == "zh" else "minimum_body_words")
    if full_paper and minimum is None:
        minimum = 8_000 if language == "zh" else 4_500
    if minimum is not None:
        actual = summary["body_characters" if language == "zh" else "body_words"]
        if not isinstance(minimum, int) or isinstance(minimum, bool) or minimum < 1:
            errors.append("declared quality profile has an invalid minimum body length")
        elif actual < minimum:
            errors.append(f"manuscript body length {actual} is below declared profile {minimum}")
    normalized_pdf = _normalized_text(pdf_text)
    probes = []
    for paragraph in paragraphs:
        # Small chunks tolerate inline citation numbers, equations and PDF line wrapping.
        segments = re.findall(r"[\u3400-\u9fff]{8,}|[A-Za-z][A-Za-z' -]{35,}", paragraph)
        for segment in segments:
            normalized_segment = _normalized_text(segment)
            is_chinese = bool(re.search(r"[\u3400-\u9fff]", normalized_segment))
            chunk, minimum_probe = (16, 8) if is_chinese else (64, 24)
            probes.extend(
                normalized_segment[offset : offset + chunk]
                for offset in range(0, len(normalized_segment), chunk)
                if len(normalized_segment[offset : offset + chunk]) >= minimum_probe
            )
    if not probes:
        errors.append("manuscript has too little prose to establish PDF/source correspondence")
    elif pdf_text:
        matched = sum(probe in normalized_pdf for probe in probes)
        summary["pdf_source_text_coverage"] = round(matched / len(probes), 4)
        if matched / len(probes) < 0.85:
            errors.append("paper.pdf text does not match the current manuscript source")
    if tex_text and probes:
        plain_tex = re.sub(r"\\(?:begin|end)\{[^}]+\}", "", tex_text)
        plain_tex = re.sub(r"\\[A-Za-z@]+\*?(?:\[[^\]]*\])?", "", plain_tex)
        normalized_tex = _normalized_text(plain_tex)
        matched_tex = sum(probe in normalized_tex for probe in probes)
        if matched_tex / len(probes) < 0.85:
            errors.append("LaTeX source text does not match the current manuscript")
    if re.search(r"\b(?:TODO|TBD|PLACEHOLDER|INSERT HERE)\b|待补充|待完善", markdown, re.I):
        errors.append("manuscript contains unfinished placeholders")


def _check_reproduction(
    files: dict[str, bytes],
    manifest: dict[str, Any],
    errors: list[str],
) -> None:
    import ast

    reproduction = manifest.get("reproduction")
    if not isinstance(reproduction, dict):
        errors.append("manifest has no reproduction instructions")
        return
    directory = reproduction.get("directory", "code")
    entry = reproduction.get("entry_point")
    requirements = reproduction.get("requirements")
    for name, value in (
        ("directory", directory),
        ("entry_point", entry),
        ("requirements", requirements),
    ):
        if not _safe_archive_path(value):
            errors.append(f"reproduction {name} is missing or unsafe")
    if directory != "code":
        errors.append("reproduction directory must be code")
    if _safe_archive_path(entry):
        target = f"{directory}/{entry}"
        if not files.get(target):
            errors.append("the actual reproduction entry point is missing or empty")
        elif target.endswith(".py"):
            try:
                ast.parse(files[target].decode("utf-8"))
            except (UnicodeDecodeError, SyntaxError):
                errors.append("the reproduction entry point is not valid Python")
    if _safe_archive_path(requirements) and f"{directory}/{requirements}" not in files:
        errors.append("reproduction dependency lock/requirements file is missing")
    command = reproduction.get("command")
    if (
        not isinstance(command, list)
        or len(command) < 2
        or command[0] not in {"python", "python3"}
        or command[1] != entry
        or not all(isinstance(item, str) for item in command)
    ):
        errors.append("reproduction command does not invoke the packaged entry point")
    if not files.get("README.md") or len(files["README.md"].strip()) < 100:
        errors.append("README.md lacks usable reproduction instructions")
    if not any(name.startswith("data/") for name in files):
        errors.append("bundle has no exported data or measurements")
    if not any(name.startswith("figures/") for name in files):
        errors.append("bundle has no exported experiment figures")


def _check_citation_files(
    files: dict[str, bytes],
    markdown: str,
    pdf_text: str,
    errors: list[str],
    summary: dict[str, Any],
) -> None:
    tex_files = [
        value.decode("utf-8", errors="replace")
        for name, value in files.items()
        if name.startswith("paper-source/") and name.endswith(".tex")
    ]
    bib_files = [
        value.decode("utf-8", errors="replace")
        for name, value in files.items()
        if name.startswith("paper-source/") and name.endswith(".bib")
    ]
    if not tex_files:
        errors.append("bundle has no editable LaTeX manuscript source")
    if not bib_files:
        errors.append("bundle has no BibTeX bibliography")
    tex_keys = set().union(*(_extract_citations(item) for item in tex_files))
    markdown_keys = _extract_citations(markdown)
    keys = set().union(*(_bib_keys(item) for item in bib_files))
    if not tex_keys:
        errors.append("LaTeX manuscript contains no in-text citations")
    missing = (tex_keys | markdown_keys) - keys
    if missing:
        errors.append("unresolved manuscript citation keys: " + ", ".join(sorted(missing)))
    if markdown_keys and markdown_keys != tex_keys:
        errors.append("Markdown and LaTeX manuscript citation keys disagree")
    registry_path = "paper-source/source-registry.json"
    registry = _read_json(files.get(registry_path, b""), registry_path, errors)
    records = registry.get("sources", []) if isinstance(registry, dict) else []
    if not isinstance(records, list):
        records = []
    by_key = {item.get("key"): item for item in records if isinstance(item, dict)}
    for key in tex_keys:
        record = by_key.get(key)
        if not record:
            errors.append(f"citation {key}: missing source identity and inspected text scope")
            continue
        if record.get("verification_status") not in {
            "verified",
            "resolved",
            "metadata_verified",
            "full_text_verified",
            "doi_verified",
        } or record.get("available_text_scope") not in {"abstract", "full_text", "fulltext"}:
            errors.append(f"citation {key}: unverified identity or no inspected source text")
        if not record.get("title") or not (record.get("doi") or record.get("url")):
            errors.append(f"citation {key}: incomplete bibliographic metadata")
        elif _normalized_text(record["title"]) not in _normalized_text(" ".join(bib_files)):
            errors.append(f"citation {key}: bibliography differs from source metadata")
    summary["sources"] = len(tex_keys)
    if pdf_text and not re.search(r"references|bibliography|参考文献", pdf_text, re.I):
        errors.append("paper.pdf has no readable references section")
    if pdf_text and not re.search(
        r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]|\([^)]*\b(?:19|20)\d{2}[a-z]?[^)]*\)",
        re.split(r"(?im)^\s*(?:references|bibliography|参考文献)\s*$", pdf_text)[0],
    ):
        errors.append("paper.pdf contains no readable numbered or author-year citations")


def _check_generic_measurements(
    files: dict[str, bytes],
    errors: list[str],
    summary: dict[str, Any],
) -> None:
    """Validate generic metrics without imposing classification accuracy/F1 fields.

    The published evidence contract provides measurements keyed by id with a numeric
    value, metric, and a result locator. Each locator is checked against actual JSON
    or CSV bytes, rather than accepting a verifier's success flag.
    """
    evidence_files = [
        name
        for name in files
        if name.startswith("data/")
        and PurePosixPath(name).name in {"evidence.json", "metric_evidence.json"}
    ]
    if not evidence_files:
        errors.append("bundle has no generic measurement/evidence record")
        return
    evidence = _read_json(files[evidence_files[0]], evidence_files[0], errors)
    if not isinstance(evidence, dict):
        errors.append("measurement evidence is not an object")
        return
    measurements = evidence.get("measurements")
    if not isinstance(measurements, list) or not measurements:
        errors.append("measurement evidence has no raw measured values")
        return
    ids: set[str] = set()
    indexed: dict[str, dict] = {}
    # Keep this local: another validation must reparse replacement bundle bytes.
    parsed_sources: dict[str, Any] = {}
    for measurement in measurements:
        if not isinstance(measurement, dict):
            errors.append("invalid measurement record")
            continue
        identifier = measurement.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in ids:
            errors.append("measurement IDs are missing or duplicated")
        ids.add(str(identifier))
        indexed[str(identifier)] = measurement
        if any(not measurement.get(key) for key in ("unit", "condition", "execution_id")):
            errors.append(
                f"measurement {identifier}: missing unit, condition or execution identity"
            )
        if not measurement.get("metric") or not _is_number(measurement.get("value")):
            errors.append(f"measurement {identifier}: missing metric or finite numeric value")
            continue
        locator = measurement.get("source")
        if not isinstance(locator, dict) or not _safe_archive_path(locator.get("path")):
            errors.append(f"measurement {identifier}: missing safe result locator")
            continue
        source = files.get(locator["path"])
        if source is None:
            errors.append(f"measurement {identifier}: source result file is missing")
            continue
        value = None
        try:
            source_path = locator["path"]
            if source_path not in parsed_sources:
                try:
                    if source_path.endswith(".json"):
                        parsed_sources[source_path] = json.loads(source)
                    elif source_path.endswith(".csv"):
                        parsed_sources[source_path] = list(
                            csv.DictReader(io.StringIO(source.decode("utf-8-sig")))
                        )
                    else:
                        raise ValueError("unsupported measurement source format")
                except (ValueError, TypeError) as exc:
                    parsed_sources[source_path] = exc
            value = parsed_sources[source_path]
            if isinstance(value, Exception):
                raise value.with_traceback(None)
            if locator["path"].endswith(".json"):
                pointer = locator.get("pointer", "")
                if not isinstance(pointer, str) or not pointer.startswith("/"):
                    raise ValueError("missing JSON pointer")
                for part in pointer[1:].split("/"):
                    part = part.replace("~1", "/").replace("~0", "~")
                    if isinstance(value, list):
                        if not re.fullmatch(r"0|[1-9][0-9]*", part):
                            raise ValueError("invalid JSON array index")
                        value = value[int(part)]
                    else:
                        value = value[part]
            elif locator["path"].endswith(".csv"):
                row = locator.get("row")
                if not isinstance(row, int) or isinstance(row, bool) or row < 0:
                    raise ValueError("invalid CSV row index")
                value = float(value[row][locator["column"]])
        except (ValueError, TypeError, KeyError, IndexError):
            errors.append(f"measurement {identifier}: cannot resolve result locator")
            continue
        if not _is_number(value) or not math.isclose(
            float(value),
            float(measurement["value"]),
            rel_tol=1e-9,
            abs_tol=1e-12,
        ):
            errors.append(f"measurement {identifier}: evidence disagrees with raw results")
    summary["measurements"] = len(measurements)
    records = evidence.get("records", [])
    record_ids = {item.get("id") for item in records if isinstance(item, dict)}
    registry = _read_json(
        files.get("paper-source/source-registry.json", b"{}"), "source registry", errors
    )
    sources = registry.get("sources", []) if isinstance(registry, dict) else []
    aliases = {}
    source_by_key = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        source_by_key[source.get("key")] = source
        for key in ("id", "source_id", "cite_key", "bibtex_key", "key", "doi", "url"):
            if source.get(key):
                aliases[source[key]] = source.get("key")
        for alias in source.get("aliases", []):
            aliases[alias] = source.get("key")
    claims = evidence.get("claims", [])
    if not isinstance(claims, list) or not claims:
        errors.append("evidence has no claim-to-source or claim-to-measurement mapping")
        return
    claim_ids = set()
    for claim in claims:
        if not isinstance(claim, dict) or not claim.get("id") or not claim.get("text"):
            errors.append("claim lacks identity or text")
            continue
        if claim["id"] in claim_ids:
            errors.append("duplicate claim identity")
        claim_ids.add(claim["id"])
        references = claim.get("evidence_ids", [])
        if not isinstance(references, list) or not references:
            errors.append("claim has no evidence provenance")
            continue
        if any(identifier not in ids | record_ids | set(aliases) for identifier in references):
            errors.append("claim refers to unknown evidence")
        for identifier in references:
            measured = indexed.get(identifier)
            if measured:
                for field in ("metric", "condition", "unit"):
                    if field in claim and claim[field] != measured.get(field):
                        errors.append(
                            f"claim {claim['id']}: {field} differs from measured evidence"
                        )
                if (
                    "value" in claim
                    and len(references) == 1
                    and (not _is_number(claim["value"]) or claim["value"] != measured.get("value"))
                ):
                    errors.append(f"claim {claim['id']}: value differs from measured evidence")
        if claim.get("statistical_significance") and not claim.get("statistical_test_id"):
            errors.append(f"claim {claim['id']}: statistical significance has no test provenance")
    supported = set()
    for support in evidence.get("source_support", []):
        if (
            not isinstance(support, dict)
            or support.get("assessment") != "supported"
            or not support.get("locator")
            or support.get("claim_id") not in claim_ids
        ):
            errors.append("source-support assessment lacks a real claim and inspected-text locator")
            continue
        key = aliases.get(support.get("source_id"))
        if key is None:
            errors.append("source-support assessment cites an unknown source")
            continue
        source = source_by_key[key]
        scope = support.get("available_text_scope")
        if scope != source.get("available_text_scope"):
            errors.append("source-support assessment differs from the inspected text scope")
        # Select only the declared, archived text. Bibliographic metadata and a green
        # assessment cannot establish that a quoted excerpt was actually inspected.
        text_field = {"abstract": "abstract", "full_text": "full_text", "fulltext": "full_text"}
        inspected = source.get(text_field.get(scope, ""))
        excerpt = support.get("quoted_excerpt") or support.get("locator")
        if (
            not isinstance(excerpt, str)
            or len(_normalized_quote(excerpt)) < 12
            or not isinstance(inspected, str)
            or _normalized_quote(excerpt) not in _normalized_quote(inspected)
        ):
            errors.append("source-support quotation is absent from the archived inspected text")
        supported.add(key)
    if set(aliases.values()) - supported:
        errors.append("cited sources lack explicit claim-support records")
    selection = evidence.get("selection")
    if (
        not isinstance(selection, dict)
        or not isinstance(selection.get("project_hashes"), dict)
        or not selection["project_hashes"]
    ):
        errors.append("measurement evidence has no selected experiment project hashes")
        return
    receipts = evidence.get("execution_receipts", [])
    selected_receipts = [
        item for item in receipts if isinstance(item, dict) and item.get("selected") is True
    ]
    if len(selected_receipts) != 1:
        errors.append("exactly one isolated experiment execution receipt must be selected")
    selected = selected_receipts[0] if len(selected_receipts) == 1 else None
    if selected and selected.get("execution_id") != selection.get("execution_id"):
        errors.append("selected execution receipt differs from the measured experiment identity")
    receipt = selected.get("receipt", {}) if selected else {}
    if (
        not receipt
        or receipt.get("returncode") != 0
        or receipt.get("timed_out")
        or receipt.get("cancelled")
    ):
        errors.append("selected measurements have no successful isolated execution receipt")
    provenance = receipt.get("provenance", {})
    if provenance.get("runtime") != "docker" or provenance.get("network") != "none":
        errors.append("selected execution receipt does not identify the controlled offline runtime")
    produced = {**provenance.get("input_sha256", {}), **provenance.get("output_sha256", {})}
    for path, expected in selection["project_hashes"].items():
        if not _safe_archive_path(path):
            errors.append("selected experiment project hash has an unsafe path")
            continue
        if any(
            part in _NONDELIVERABLE_PARTS or part.startswith(".env")
            for part in PurePosixPath(path).parts
        ) or path.endswith((".pyc", ".log")):
            continue
        data = files.get("code/" + path)
        if data is None or hashlib.sha256(data).hexdigest() != expected:
            errors.append(f"selected experiment bytes do not match the reproduced project: {path}")
        if produced.get(path) != expected:
            errors.append(f"selected project file is not bound to the execution receipt: {path}")
    for measurement in indexed.values():
        if measurement.get("execution_id") != selection.get("execution_id"):
            errors.append("measurement belongs to a different selected experiment execution")


def _verify_current(run_dir: Path, *, full_paper: bool = False):
    errors: list[str] = []
    warnings: list[str] = [
        "Automated checks establish file integrity, text correspondence and numeric provenance; "
        "scientific claim support, page layout and independent reproduction still need review."
    ]
    evidence_dir = (
        run_dir / "validation" if (run_dir / "validation/run.json").is_file() else run_dir
    )
    snapshot = _read_json((evidence_dir / "run.json").read_bytes(), "run.json", errors)
    if not isinstance(snapshot, dict):
        return errors, warnings, {}
    summary: dict[str, Any] = {"run_id": snapshot.get("id"), "status": snapshot.get("status")}
    if snapshot.get("status") != "completed":
        errors.append("run has not completed")
    if not snapshot.get("actual_models") or not snapshot.get("topic"):
        errors.append("run has no actual model or research topic provenance")
    stages = snapshot.get("stages", [])
    if len(stages) != 23 or len({item.get("key") for item in stages}) != 23:
        errors.append("run does not contain all 23 distinct research stages")
    if any(item.get("status") != "completed" or not item.get("report") for item in stages):
        errors.append("run has incomplete stages or missing stage reports")
    if snapshot.get("pending_approval"):
        errors.append("run still has a pending manual approval")
    files = _read_archive(run_dir / "bundle.zip", errors)
    summary["bundle_files"] = len(files)
    manifest = _read_json(files.get("manifest.json", b""), "manifest.json", errors)
    if not isinstance(manifest, dict):
        return errors, warnings, summary
    if manifest.get("schema_version") != 1:
        errors.append("unsupported publication manifest version")
    delivery = snapshot.get("deliverables") or {}
    if (evidence_dir / "deliverables.json").is_file():
        delivery = (
            _read_json(
                (evidence_dir / "deliverables.json").read_bytes(), "deliverables.json", errors
            )
            or {}
        )
    if delivery.get("status") != "ready":
        errors.append("current publication is not ready")
    if (
        manifest.get("run_id") != snapshot.get("id")
        or manifest.get("revision") != snapshot.get("active_revision")
        or manifest.get("candidate_id") != delivery.get("candidate_id")
    ):
        errors.append("manifest is stale or belongs to a different run/publication")
    entries = manifest.get("files", [])
    if not isinstance(entries, list) or not entries:
        errors.append("manifest contains no file inventory")
        entries = []
    listed: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or not _safe_archive_path(entry.get("logical_path")):
            errors.append("manifest contains an unsafe or missing logical path")
            continue
        name = entry["logical_path"]
        if name in listed:
            errors.append(f"manifest contains duplicate file: {name}")
        listed.add(name)
        data = files.get(name)
        if data is None:
            errors.append(f"manifest file is missing: {name}")
        elif hashlib.sha256(data).hexdigest() != entry.get("sha256"):
            errors.append(f"manifest checksum mismatch: {name}")
        if data is not None and entry.get("size_bytes") != len(data):
            errors.append(f"manifest size mismatch: {name}")
    # Recompute the content binding using the published protocol, not a trusted green check.
    binding_files = (
        "paper-source/paper.tex",
        "paper-source/references.bib",
        "paper-source/source-registry.json",
    )
    if all(name in files for name in binding_files):
        binding = {
            "inputs": manifest.get("inputs"),
            "template": manifest.get("provenance", {}).get("template"),
            "paper_tex": hashlib.sha256(files[binding_files[0]]).hexdigest(),
            "bibliography": hashlib.sha256(files[binding_files[1]]).hexdigest(),
            "source_registry": hashlib.sha256(files[binding_files[2]]).hexdigest(),
            "render": manifest.get("render"),
            "profile": manifest.get("quality_profile"),
        }
        canonical = json.dumps(
            binding, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        if hashlib.sha256(canonical).hexdigest() != manifest.get("document_digest"):
            errors.append("document digest does not bind current sources and quality profile")
    if listed != set(files) - {"manifest.json"}:
        errors.append("ZIP contents differ from manifest file inventory")
    credentials = _credentials()
    for name, data in files.items():
        parts = PurePosixPath(name).parts
        if parts[0] not in _ALLOWED_TOP or any(
            part in _NONDELIVERABLE_PARTS or part.startswith(".env") for part in parts
        ):
            errors.append(f"internal/history clutter in final package: {name}")
        if name.endswith((".log", ".aux", ".pyc", ".synctex.gz")):
            errors.append(f"internal build output in final package: {name}")
        if _secret_findings(data, credentials):
            errors.append(f"credential-like value in bundle member: {name}")
    compiler = manifest.get("provenance", {}).get("compiler", {})
    if compiler.get("runtime") != "docker" or compiler.get("network") != "none":
        errors.append("publication compiler lacks controlled offline runtime provenance")
    quality = manifest.get("quality", {})
    if not isinstance(quality, dict) or quality.get("unresolved_issues"):
        errors.append("publication manifest records unresolved quality issues")
    if isinstance(quality, dict) and any(
        item.get("status") != "passed" for item in quality.get("checks", [])
    ):
        errors.append("publication manifest records failed or pending checks")
    pdf = files.get("paper.pdf")
    text, pages = "", 0
    if pdf is None:
        errors.append("final paper.pdf is missing")
    else:
        text, pages = _pdf_text(pdf, errors)
        primary = delivery.get("primary_pdf") or {}
        if (
            primary.get("state") != "valid"
            or primary.get("sha256") != hashlib.sha256(pdf).hexdigest()
        ):
            errors.append("bundled paper.pdf differs from the current registered PDF")
        local_pdf = run_dir / "paper.pdf"
        if local_pdf.is_file() and local_pdf.read_bytes() != pdf:
            errors.append("downloaded paper.pdf differs from the final archive")
    summary["pdf"] = "inspected" if text else "missing or invalid"
    summary["pages"] = pages
    manuscripts = [
        name
        for name in files
        if name.startswith("paper-source/")
        and PurePosixPath(name).name in {"paper.md", "manuscript.md"}
    ]
    markdown = ""
    if len(manuscripts) != 1:
        errors.append("package must contain exactly one current Markdown manuscript source")
    else:
        try:
            markdown = files[manuscripts[0]].decode("utf-8")
        except UnicodeDecodeError:
            errors.append("manuscript source is not UTF-8")
        tex_text = "\n".join(
            value.decode("utf-8", errors="replace")
            for name, value in files.items()
            if name.startswith("paper-source/") and name.endswith(".tex")
        )
        _check_paper_content(
            markdown, text, manifest, errors, summary, full_paper=full_paper, tex_text=tex_text
        )
    _check_citation_files(files, markdown, text, errors, summary)
    _check_reproduction(files, manifest, errors)
    _check_generic_measurements(files, errors, summary)
    return errors, warnings, summary


def verify(run_dir: Path, *, full_paper: bool = False):
    run_dir = run_dir.expanduser().resolve()
    snapshot_path = run_dir / "validation/run.json"
    if not snapshot_path.is_file():
        snapshot_path = run_dir / "run.json"
    if snapshot_path.is_file():
        try:
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
            if isinstance(snapshot, dict) and snapshot.get("workflow_version") == NEW_WORKFLOW:
                return _verify_current(run_dir, full_paper=full_paper)
        except (OSError, ValueError):
            pass
    return _verify_legacy(run_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a real ResearchPilot run directory.")
    parser.add_argument("run_directory", type=Path)
    parser.add_argument(
        "--full-paper",
        action="store_true",
        help="Require the declared full-paper body-length profile as well.",
    )
    parser.add_argument("--report", type=Path, help="Write machine-readable validation evidence.")
    args = parser.parse_args(argv)
    errors, warnings, summary = verify(args.run_directory, full_paper=args.full_paper)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(
                {"errors": errors, "warnings": warnings, "summary": summary},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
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
