"""Deterministic summaries and publication-ready figures for measured results."""

from __future__ import annotations

import csv
import json
import math
import os
from pathlib import Path
from typing import Any

from .experiments import _aggregate


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = list(rows[0]) if rows else []
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _figure_summary(
    results: dict[str, Any], summary: list[dict[str, Any]], analysis_dir: Path
) -> dict[str, Any]:
    analysis_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(analysis_dir / ".matplotlib"))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    model_names = {row["model"] for row in summary}
    imputations = {row["imputation"] for row in summary}
    panels = [
        (model, imputation)
        for model in sorted(model_names)
        for imputation in sorted(imputations)
        if any(row["model"] == model and row["imputation"] == imputation for row in summary)
    ]
    columns = 2 if len(panels) > 1 else 1
    rows_count = math.ceil(len(panels) / columns)
    colors = ["#247C88", "#C04D3F", "#D49A2A", "#5C677D"]
    markers = ["o", "s", "^", "D"]
    fractions = sorted({float(row["sample_fraction"]) for row in summary})
    color_by_fraction = {
        fraction: colors[index % len(colors)] for index, fraction in enumerate(fractions)
    }
    marker_by_fraction = {
        fraction: markers[index % len(markers)] for index, fraction in enumerate(fractions)
    }

    with matplotlib.rc_context(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans", "sans-serif"],
            "font.size": 8,
            "axes.spines.right": False,
            "axes.spines.top": False,
            "axes.linewidth": 0.8,
            "legend.frameon": False,
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
        }
    ):
        fig, axes = plt.subplots(
            rows_count,
            columns,
            figsize=(8.6, 3.5 * rows_count),
            squeeze=False,
            sharex=True,
            sharey=True,
        )
        handles = []
        for panel_index, (model, imputation) in enumerate(panels):
            axis = axes.flat[panel_index]
            panel_rows = [
                row for row in summary if row["model"] == model and row["imputation"] == imputation
            ]
            for fraction in fractions:
                values = sorted(
                    (row for row in panel_rows if float(row["sample_fraction"]) == fraction),
                    key=lambda row: float(row["missing_rate"]),
                )
                if not values:
                    continue
                x = [float(row["missing_rate"]) for row in values]
                y = [float(row["mean_accuracy"]) for row in values]
                deviations = [row["std_accuracy"] for row in values]
                yerr = [0.0 if deviation is None else float(deviation) for deviation in deviations]
                line = axis.errorbar(
                    x,
                    y,
                    yerr=yerr if any(value > 0 for value in yerr) else None,
                    color=color_by_fraction[fraction],
                    marker=marker_by_fraction[fraction],
                    markersize=4,
                    linewidth=1.4,
                    capsize=2,
                    label=f"{fraction:.0%} training data",
                )
                if panel_index == 0:
                    handles.append(line)
            axis.set_title(
                f"{model.replace('_', ' ').title()} | {imputation.title()} imputation",
                loc="left",
                fontsize=9,
            )
            axis.set_xticks(sorted({float(row["missing_rate"]) for row in panel_rows}))
            axis.set_xticklabels(
                [
                    f"{rate:.0%}"
                    for rate in sorted({float(row["missing_rate"]) for row in panel_rows})
                ]
            )
            axis.grid(axis="y", color="#D9DEE2", linewidth=0.6, alpha=0.8)
            axis.set_ylim(0, 1.03)
            axis.text(
                -0.11,
                1.04,
                chr(ord("a") + panel_index),
                transform=axis.transAxes,
                fontweight="bold",
                fontsize=10,
            )
        for axis in axes.flat[len(panels) :]:
            axis.set_visible(False)
        fig.supxlabel("Additional simulated feature missingness", y=0.17)
        fig.supylabel("Holdout accuracy", x=0.035)
        if handles:
            fig.legend(
                handles=handles,
                labels=[f"{fraction:.0%} training data" for fraction in fractions],
                loc="lower center",
                ncol=max(1, len(fractions)),
                bbox_to_anchor=(0.5, 0.09),
            )
        seed_count = len(results["plan"]["seeds"])
        fig.suptitle(
            "Classification accuracy under simulated feature missingness", fontsize=11, y=0.99
        )
        fig.text(
            0.5,
            0.025,
            (
                f"Points show means across {seed_count} deterministic seeds; error bars "
                "are sample SD, not confidence intervals. Fixed holdout reused across conditions."
            ),
            ha="center",
            va="bottom",
            fontsize=7,
            color="#4D565C",
        )
        fig.tight_layout(rect=(0.06, 0.25, 1, 0.94))
        base = analysis_dir / "figure-1-classification-performance"
        fig.savefig(base.with_suffix(".svg"), bbox_inches="tight")
        fig.savefig(base.with_suffix(".pdf"), bbox_inches="tight")
        fig.savefig(
            base.with_suffix(".tiff"),
            dpi=600,
            bbox_inches="tight",
            pil_kwargs={"compression": "tiff_lzw"},
        )
        fig.savefig(base.with_suffix(".png"), dpi=200, bbox_inches="tight")
        plt.close(fig)
    return {
        "name": "figure-1-classification-performance",
        "preview": "analysis/figure-1-classification-performance.png",
        "svg": "analysis/figure-1-classification-performance.svg",
        "pdf": "analysis/figure-1-classification-performance.pdf",
        "tiff": "analysis/figure-1-classification-performance.tiff",
        "caption": (
            "Holdout accuracy by added simulated feature-missingness rate, faceted by classifier "
            "and imputation method. "
            f"Each point is the mean over {seed_count} seeds; error bars show sample "
            "standard deviation. Each seed uses one stratified holdout reused across the declared "
            "grid, so comparisons are descriptive."
        ),
        "contract": {
            "core_conclusion": (
                "Show measured classifier performance changes across controlled training fractions "
                "and additional feature-missingness rates."
            ),
            "archetype": "quantitative grid",
            "evidence_chain": [
                "One panel per classifier/imputation pair isolates the evaluated pipeline.",
                "Lines compare prespecified training fractions over the same missingness grid.",
                "Points and standard deviations are calculated from saved per-seed holdout rows.",
            ],
            "review_risks": [
                "Synthetic MCAR missingness may not represent real missing-data mechanisms.",
                (
                    "The holdout is reused across comparisons; do not interpret the figure as a "
                    "significance test."
                ),
            ],
            "exports": ["SVG", "PDF", "TIFF at 600 dpi", "PNG preview at 200 dpi"],
        },
    }


def analyze_results(results: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    """Create measured summaries and one figure from completed experiment rows."""
    if results.get("status") != "completed":
        raise ValueError("analysis requires a completed experiment result")
    rows = results.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("analysis requires at least one measured result row")
    for row in rows:
        for metric in ("accuracy", "balanced_accuracy", "macro_f1"):
            value = row.get(metric)
            if (
                not isinstance(value, (int, float))
                or not math.isfinite(value)
                or not 0.0 <= value <= 1.0
            ):
                raise ValueError(f"result row {row.get('result_id')} has an invalid {metric}")
    summary = _aggregate(rows)
    output_dir = Path(output_dir).expanduser().resolve()
    analysis_dir = output_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    summary_path = analysis_dir / "summary.csv"
    _write_csv(summary_path, summary)
    figure = _figure_summary(results, summary, analysis_dir)
    claims = []
    row_by_condition: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        condition = next(
            summary_row["condition_id"]
            for summary_row in summary
            if summary_row["model"] == row["model"]
            and summary_row["imputation"] == row["imputation"]
            and summary_row["sample_fraction"] == row["sample_fraction"]
            and summary_row["missing_rate"] == row["missing_rate"]
        )
        row_by_condition.setdefault(condition, []).append(row)
    for claim_index, summary_row in enumerate(summary, start=1):
        condition_rows = row_by_condition[summary_row["condition_id"]]
        claims.append(
            {
                "claim_id": f"C{claim_index:02d}",
                "kind": "descriptive_measurement",
                "condition_id": summary_row["condition_id"],
                "text": (
                    f"{summary_row['model']} with {summary_row['imputation']} imputation achieved "
                    f"mean holdout accuracy {summary_row['mean_accuracy']:.4f} across "
                    f"{summary_row['n_seeds']} seed(s) at training fraction "
                    f"{summary_row['sample_fraction']:.2f} and added missingness "
                    f"{summary_row['missing_rate']:.2f}."
                ),
                "values": {
                    "mean_accuracy": summary_row["mean_accuracy"],
                    "std_accuracy": summary_row["std_accuracy"],
                    "mean_balanced_accuracy": summary_row["mean_balanced_accuracy"],
                    "std_balanced_accuracy": summary_row["std_balanced_accuracy"],
                    "mean_macro_f1": summary_row["mean_macro_f1"],
                    "std_macro_f1": summary_row["std_macro_f1"],
                    "n_seeds": summary_row["n_seeds"],
                },
                "supported_by_result_ids": [row["result_id"] for row in condition_rows],
                "verification": "computed from measured result rows; descriptive only",
            }
        )
    evidence = {
        "schema_version": 1,
        "dataset": results["dataset"],
        "protocol": results["protocol"],
        "summary_source": "raw per-seed rows in results.json",
        "claims": claims,
        "figure": figure,
        "statistical_significance_tested": False,
        "claim_support_limit": (
            "Experiment measurements are traceable here; literature claim support requires "
            "separate source-text review."
        ),
    }
    evidence_path = analysis_dir / "evidence.json"
    evidence_path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return {
        "schema_version": 1,
        "status": "completed",
        "summary_path": "analysis/summary.csv",
        "evidence_path": "analysis/evidence.json",
        "metric_summaries": summary,
        "figures": [figure],
        "claims": claims,
        "statistical_significance_tested": False,
    }
