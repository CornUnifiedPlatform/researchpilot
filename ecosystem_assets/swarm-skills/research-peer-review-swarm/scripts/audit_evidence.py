#!/usr/bin/env python3
"""Deterministic evidence and citation consistency auditor for research manuscripts."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any


def flatten_numeric_metrics(data: Any, prefix: str = "") -> dict[str, float]:
    """Recursively flatten numeric leaves from a JSON result structure."""
    metrics: dict[str, float] = {}
    if isinstance(data, dict):
        for key, value in data.items():
            full_key = f"{prefix}.{key}" if prefix else str(key)
            metrics.update(flatten_numeric_metrics(value, full_key))
    elif isinstance(data, list):
        for idx, value in enumerate(data):
            full_key = f"{prefix}[{idx}]"
            metrics.update(flatten_numeric_metrics(value, full_key))
    elif isinstance(data, (int, float)) and not isinstance(data, bool):
        if math.isfinite(float(data)):
            metrics[prefix] = float(data)
    return metrics


def extract_numbers_from_text(text: str) -> list[float]:
    """Extract floating-point and integer values mentioned in manuscript text."""
    # Ignore citation keys like [@huber1964] and LaTeX labels
    cleaned = re.sub(r"\[@[^\]]+\]", " ", text)
    cleaned = re.sub(r"\\cite[a-z]*\{[^}]+\}", " ", cleaned)
    values: list[float] = []
    for match in re.finditer(r"(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?(?![A-Za-z0-9_])", cleaned):
        try:
            values.append(float(match.group(0)))
        except ValueError:
            continue
    return values


def extract_citations_from_text(text: str) -> set[str]:
    """Extract citation keys from Markdown [@key] and LaTeX \\cite{key} syntax."""
    keys: set[str] = set()
    for block in re.findall(r"\[([^\]]*@[^\]]+)\]", text):
        for key in re.findall(r"@([A-Za-z0-9_:\-\.]+)", block):
            keys.add(key)
    for block in re.findall(r"\\cite[a-z]*\{([^}]+)\}", text):
        for key in block.split(","):
            cleaned = key.strip()
            if cleaned:
                keys.add(cleaned)
    return keys


def extract_bib_keys(bib_text: str) -> set[str]:
    """Extract entry keys from a BibTeX file."""
    return set(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", bib_text))


def audit_manuscript(
    manuscript_text: str,
    results_data: Any | None = None,
    bib_text: str | None = None,
    tolerance: float = 1e-2,
) -> dict[str, Any]:
    """Run deterministic numeric and citation checks and return structured report."""
    report: dict[str, Any] = {
        "verdict": "pass",
        "numeric_checks": {
            "total_result_metrics": 0,
            "matched_metrics": [],
            "unreferenced_metrics": [],
        },
        "citation_checks": {
            "cited_keys": [],
            "bib_keys": [],
            "missing_in_bib": [],
            "unused_in_bib": [],
        },
        "issues": [],
    }

    if results_data is not None:
        metrics = flatten_numeric_metrics(results_data)
        text_numbers = extract_numbers_from_text(manuscript_text)
        report["numeric_checks"]["total_result_metrics"] = len(metrics)

        matched: list[dict[str, Any]] = []
        unreferenced: list[dict[str, Any]] = []
        for name, target in metrics.items():
            # Match either raw value or percentage representation (target * 100)
            candidates = [target]
            if 0.0 < abs(target) <= 1.0:
                candidates.append(target * 100.0)
            found = any(
                math.isclose(num, cand, rel_tol=tolerance, abs_tol=tolerance)
                for num in text_numbers
                for cand in candidates
            )
            entry = {"metric": name, "value": target}
            if found:
                matched.append(entry)
            else:
                unreferenced.append(entry)

        report["numeric_checks"]["matched_metrics"] = matched
        report["numeric_checks"]["unreferenced_metrics"] = unreferenced
        if metrics and not matched:
            report["issues"].append(
                "Manuscript does not report any numeric metric found in results.json."
            )

    if bib_text is not None:
        cited = extract_citations_from_text(manuscript_text)
        bib_keys = extract_bib_keys(bib_text)
        missing = sorted(cited - bib_keys)
        unused = sorted(bib_keys - cited)
        report["citation_checks"] = {
            "cited_keys": sorted(cited),
            "bib_keys": sorted(bib_keys),
            "missing_in_bib": missing,
            "unused_in_bib": unused,
        }
        if missing:
            report["issues"].append(f"Undefined citation keys in manuscript: {', '.join(missing)}")

    if report["issues"]:
        report["verdict"] = "needs_revision"
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit manuscript numeric evidence and citations.")
    parser.add_argument("--manuscript", required=True, help="Path to manuscript (.md or .tex)")
    parser.add_argument("--results", help="Optional path to results.json")
    parser.add_argument("--bib", help="Optional path to references.bib")
    parser.add_argument(
        "--tolerance", type=float, default=1e-2, help="Numeric comparison tolerance"
    )
    parser.add_argument("--output", help="Optional path to write JSON report")
    parsed = parser.parse_args(argv)

    manuscript_text = Path(parsed.manuscript).read_text(encoding="utf-8")
    results_data = (
        json.loads(Path(parsed.results).read_text(encoding="utf-8")) if parsed.results else None
    )
    bib_text = Path(parsed.bib).read_text(encoding="utf-8") if parsed.bib else None

    report = audit_manuscript(
        manuscript_text=manuscript_text,
        results_data=results_data,
        bib_text=bib_text,
        tolerance=parsed.tolerance,
    )
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if parsed.output:
        Path(parsed.output).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0 if report["verdict"] == "pass" else 2


if __name__ == "__main__":
    sys.exit(main())
