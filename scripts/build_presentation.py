#!/usr/bin/env python3
"""Build an editable Chinese competition deck from a completed ResearchPilot run."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

FONT = "WenQuanYi Zen Hei"
SLIDE_W, SLIDE_H = 13.333, 7.5
NAVY = "10243A"
DEEP = "081728"
CREAM = "F5F2EA"
PAPER = "FFFEFA"
INK = "172B3A"
MUTED = "647786"
TEAL = "27A698"
TEAL_LIGHT = "D7EEE8"
CORAL = "ED775F"
YELLOW = "E9BF58"
BLUE = "6590C7"
LINE = "D7DFDF"
WHITE = "FFFFFF"
GOOD = "5C9E75"


class DeckError(ValueError):
    """Raised when the selected run cannot support a truthful final deck."""


def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def norm(value: Any) -> str:
    return str(value or "").strip()


def display_num(value: Any, digits: int = 3) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number:.{digits}f}"


def percent(value: Any, digits: int = 0) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number * 100:.{digits}f}%"


def unique(items: list[Any]) -> list[Any]:
    result: list[Any] = []
    for item in items:
        if item not in result:
            result.append(item)
    return result


def measured_sample_fractions(rows: list[dict[str, Any]]) -> list[float]:
    fractions = sorted(
        {
            float(row["sample_fraction"])
            for row in rows
            if isinstance(row, dict) and row.get("sample_fraction") is not None
        }
    )
    if not fractions:
        raise DeckError("Experiment results do not contain measured sample fractions.")
    return fractions


def require_mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DeckError(f"{name} must be an object in the RunSnapshot.")
    return value


def load_run(path: Path) -> dict[str, Any]:
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DeckError(f"Cannot read RunSnapshot at {path}: {exc}") from exc
    snapshot = require_mapping(snapshot, "RunSnapshot")
    if snapshot.get("status") != "completed":
        raise DeckError(
            f"Final deck requires status='completed'; received {snapshot.get('status')!r}."
        )
    for key in ("id", "topic", "dataset", "requested_model", "actual_models"):
        if key not in snapshot:
            raise DeckError(f"RunSnapshot is missing required field: {key}.")
    if not isinstance(snapshot.get("actual_models"), list) or not snapshot["actual_models"]:
        raise DeckError("Completed run must record at least one actual model.")
    if not norm(snapshot.get("paper_markdown")) or len(snapshot["paper_markdown"]) < 200:
        raise DeckError("Completed run must contain a substantive paper_markdown artifact.")
    if not isinstance(snapshot.get("sources"), list) or not snapshot["sources"]:
        raise DeckError("Completed run must contain retrieved source records.")
    if not isinstance(snapshot.get("artifacts"), list):
        raise DeckError("RunSnapshot.artifacts must be a list.")
    return snapshot


def load_results(
    snapshot: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    experiments = require_mapping(snapshot.get("experiments"), "experiments")
    analysis = require_mapping(snapshot.get("analysis"), "analysis")
    if experiments.get("status") not in (None, "completed", "complete", "success", "succeeded"):
        raise DeckError(f"Experiment status is not complete: {experiments.get('status')!r}.")
    if analysis.get("status") not in (None, "completed", "complete", "success", "succeeded"):
        raise DeckError(f"Analysis status is not complete: {analysis.get('status')!r}.")
    rows = experiments.get("summary")
    if not isinstance(rows, list) or not rows:
        raise DeckError("Completed experiment results need a non-empty experiments.summary list.")
    if not isinstance(experiments.get("rows"), list) or not experiments["rows"]:
        raise DeckError("Completed experiment results need raw per-seed experiments.rows.")
    if not isinstance(analysis.get("figures"), list) or not analysis["figures"]:
        raise DeckError("Completed analysis must include a real analysis.figures entry.")
    return experiments, analysis, rows


def resolve_run_file(root: Path, relative: str, label: str) -> Path:
    if not relative:
        raise DeckError(f"Missing local path for {label}.")
    root = root.resolve()
    path = (root / relative).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise DeckError(f"{label} escapes the selected artifact root: {relative}") from exc
    if not path.is_file():
        raise DeckError(f"{label} does not exist under the artifact root: {path}")
    return path


def font_run(run: Any, size: float, color: str = INK, bold: bool = False) -> None:
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)
    rpr = run._r.get_or_add_rPr()
    anchor = rpr.find(qn("a:latin"))
    for tag in ("a:ea", "a:cs"):
        font = rpr.find(qn(tag))
        if font is None:
            font = OxmlElement(tag)
            if anchor is None:
                rpr.append(font)
            else:
                anchor.addnext(font)
        font.set("typeface", FONT)
        anchor = font


def add_text(
    slide: Any,
    text: str,
    x: float,
    y: float,
    w: float,
    h: float,
    size: float = 16,
    color: str = INK,
    bold: bool = False,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    valign: MSO_ANCHOR = MSO_ANCHOR.TOP,
    margin: float = 0,
) -> Any:
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = Inches(margin)
    tf.margin_right = Inches(margin)
    tf.margin_top = Inches(margin)
    tf.margin_bottom = Inches(margin)
    tf.vertical_anchor = valign
    p = tf.paragraphs[0]
    p.alignment = align
    p.space_after = Pt(0)
    run = p.add_run()
    run.text = text
    font_run(run, size, color, bold)
    return shape


def add_box(
    slide: Any,
    x: float,
    y: float,
    w: float,
    h: float,
    fill: str,
    line: str | None = None,
    rounded: bool = False,
) -> Any:
    geometry = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(geometry, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill)
    if line:
        shape.line.color.rgb = rgb(line)
        shape.line.width = Pt(0.8)
    else:
        shape.line.fill.background()
    if rounded:
        try:
            shape.adjustments[0] = 0.06
        except (AttributeError, IndexError):
            pass
    return shape


def add_line(
    slide: Any, x1: float, y1: float, x2: float, y2: float, color: str = LINE, width: float = 1.2
) -> None:
    line = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2)
    )
    line.line.color.rgb = rgb(color)
    line.line.width = Pt(width)


def add_pill(
    slide: Any, label: str, x: float, y: float, w: float, fill: str, color: str = INK
) -> None:
    add_box(slide, x, y, w, 0.34, fill, rounded=True)
    add_text(slide, label, x + 0.08, y + 0.055, w - 0.16, 0.22, 10.5, color, True, PP_ALIGN.CENTER)


def add_header(slide: Any, eyebrow: str, title: str, subtitle: str = "") -> None:
    add_text(slide, eyebrow.upper(), 0.72, 0.48, 11.9, 0.24, 10, TEAL, True)
    add_text(slide, title, 0.72, 0.82, 11.9, 0.58, 27, INK, True)
    if subtitle:
        add_text(slide, subtitle, 0.74, 1.47, 11.6, 0.38, 13.5, MUTED)


def add_footer(slide: Any, run_id: str, page: int, dark: bool = False) -> None:
    color = "A8BBC5" if dark else MUTED
    add_line(slide, 0.72, 7.05, 12.62, 7.05, "31475B" if dark else LINE, 0.7)
    add_text(slide, f"RESEARCHPILOT  /  {run_id[:12]}", 0.72, 7.13, 7.8, 0.16, 8.5, color)
    add_text(
        slide, f"{page:02d}  /  12", 11.68, 7.13, 0.94, 0.16, 8.5, color, False, PP_ALIGN.RIGHT
    )


def new_slide(prs: Presentation, run_id: str, page: int, dark: bool = False) -> Any:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = rgb(DEEP if dark else CREAM)
    add_footer(slide, run_id, page, dark)
    return slide


def add_picture_fit(
    slide: Any, path: Path, x: float, y: float, w: float, h: float, crop: bool = False
) -> Any:
    try:
        with Image.open(path) as image:
            image_w, image_h = image.size
    except OSError as exc:
        raise DeckError(f"Cannot open image {path}: {exc}") from exc
    picture = slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
    box_ratio = w / h
    image_ratio = image_w / image_h
    if crop and image_ratio > box_ratio:
        visible = box_ratio / image_ratio
        trim = (1 - visible) / 2
        picture.crop_left = trim
        picture.crop_right = trim
    elif crop and image_ratio < box_ratio:
        visible = image_ratio / box_ratio
        trim = (1 - visible) / 2
        picture.crop_top = trim
        picture.crop_bottom = trim
    elif not crop:
        if image_ratio > box_ratio:
            picture.height = Inches(w / image_ratio)
            picture.top = Inches(y + (h - picture.height / 914400) / 2)
        else:
            picture.width = Inches(h * image_ratio)
            picture.left = Inches(x + (w - picture.width / 914400) / 2)
    return picture


def actual_figure_path(
    snapshot: dict[str, Any], analysis: dict[str, Any], artifact_root: Path
) -> Path:
    artifacts = snapshot.get("artifacts")
    if not isinstance(artifacts, list):
        raise DeckError("RunSnapshot.artifacts must be a list to resolve the analysis figure.")

    for figure in analysis.get("figures", []):
        if not isinstance(figure, dict):
            continue
        preview = norm(figure.get("preview"))
        if not preview:
            continue
        preview_path = PurePosixPath(preview)
        if preview_path.is_absolute() or ".." in preview_path.parts:
            raise DeckError(f"Analysis figure preview path is unsafe: {preview}.")

        candidates = []
        for artifact in artifacts:
            if (
                not isinstance(artifact, dict)
                or artifact.get("run_id") != snapshot.get("id")
                or artifact.get("state") != "valid"
                or artifact.get("stage") != "analysis"
                or artifact.get("kind") != "figure"
            ):
                continue
            relative_path = norm(artifact.get("relative_path"))
            artifact_path = PurePosixPath(relative_path)
            if (
                len(artifact_path.parts) < len(preview_path.parts)
                or artifact_path.parts[-len(preview_path.parts) :] != preview_path.parts
            ):
                continue
            candidates.append(artifact)

        if not candidates:
            continue

        def artifact_order(artifact: dict[str, Any]) -> tuple[int, str, str]:
            try:
                revision = int(artifact.get("revision_id"))
            except (TypeError, ValueError):
                revision = -1
            return revision, norm(artifact.get("created_at")), norm(artifact.get("id"))

        selected = max(candidates, key=artifact_order)
        return resolve_run_file(
            artifact_root,
            norm(selected.get("relative_path")),
            "analysis figure artifact",
        )

    raise DeckError(
        "No valid locally available figure artifact matches an analysis.figures preview."
    )


def data_series(
    summary: list[dict[str, Any]],
    *,
    model: str | None = None,
    imputation: str | None = None,
    sample_fraction: float | None = None,
) -> tuple[list[dict[str, Any]], str, str, float]:
    valid = [
        row
        for row in summary
        if isinstance(row, dict)
        and all(
            k in row
            for k in ("model", "imputation", "sample_fraction", "missing_rate", "mean_accuracy")
        )
    ]
    if not valid:
        raise DeckError(
            "Experiment summary is missing model/imputation/sample/missingness/accuracy fields."
        )
    models = unique([row["model"] for row in valid])
    selected_model = model or (
        "logistic_regression" if "logistic_regression" in models else models[0]
    )
    if selected_model not in models:
        raise DeckError(f"Experiment summary does not contain model {selected_model!r}.")
    model_rows = [row for row in valid if row["model"] == selected_model]
    imputations = unique([row["imputation"] for row in model_rows])
    selected_imputation = imputation or ("median" if "median" in imputations else imputations[0])
    if selected_imputation not in imputations:
        raise DeckError(
            f"Experiment summary does not contain imputation {selected_imputation!r} "
            f"for model {selected_model!r}."
        )
    selected_rows = [row for row in model_rows if row["imputation"] == selected_imputation]
    fractions = [float(row["sample_fraction"]) for row in selected_rows]
    selected_fraction = max(fractions) if sample_fraction is None else float(sample_fraction)
    if selected_fraction not in fractions:
        raise DeckError(
            f"Experiment summary does not contain sample_fraction={selected_fraction:g} "
            f"for {selected_model!r} / {selected_imputation!r}."
        )
    selected = sorted(
        [row for row in selected_rows if float(row["sample_fraction"]) == selected_fraction],
        key=lambda row: float(row["missing_rate"]),
    )
    rates: dict[float, dict[str, Any]] = {}
    for row in selected:
        rates[float(row["missing_rate"])] = row
    selected = [rates[k] for k in sorted(rates)]
    if len(selected) < 2:
        raise DeckError(
            "At least two measured missing_rate conditions are required for the results chart."
        )
    if any(not math.isfinite(float(row["mean_accuracy"])) for row in selected):
        raise DeckError("Experiment summary contains a non-finite mean_accuracy value.")
    return selected, selected_model, selected_imputation, selected_fraction


def training_sample_label(
    rows: list[dict[str, Any]], model: str, imputation: str, sample_fraction: float
) -> str:
    sizes = unique(
        [
            int(row["n_train"])
            for row in rows
            if isinstance(row, dict)
            and row.get("model") == model
            and row.get("imputation") == imputation
            and math.isclose(float(row.get("sample_fraction", -1)), sample_fraction)
            and isinstance(row.get("n_train"), int)
        ]
    )
    if len(sizes) == 1:
        return f"n={sizes[0]}"
    if sizes:
        return f"n={min(sizes)}-{max(sizes)}"
    return f"{percent(sample_fraction)} training"


def accuracy_comparison(
    summary: list[dict[str, Any]], experiment_rows: list[dict[str, Any]]
) -> dict[str, Any]:
    high_rows, model, imputation, high_fraction = data_series(summary)
    fractions = sorted(
        {
            float(row["sample_fraction"])
            for row in summary
            if isinstance(row, dict)
            and row.get("model") == model
            and row.get("imputation") == imputation
        }
    )
    if len(fractions) < 2:
        raise DeckError(
            "The results slide requires at least two measured sample fractions "
            "for the selected model and imputation."
        )
    low_fraction = max(fraction for fraction in fractions if fraction < high_fraction)
    low_rows, _, _, _ = data_series(
        summary, model=model, imputation=imputation, sample_fraction=low_fraction
    )
    low_by_rate = {float(row["missing_rate"]): row for row in low_rows}
    high_by_rate = {float(row["missing_rate"]): row for row in high_rows}
    common_rates = sorted(low_by_rate.keys() & high_by_rate.keys())
    if len(common_rates) < 2:
        raise DeckError(
            "The results slide requires at least two shared missing-rate conditions "
            "for both sample fractions."
        )
    low_rows = [low_by_rate[rate] for rate in common_rates]
    high_rows = [high_by_rate[rate] for rate in common_rates]
    comparison_rate = common_rates[-1]

    knn_row = None
    knn_label = None
    try:
        knn_rows, _, _, _ = data_series(
            summary, model=model, imputation="knn", sample_fraction=high_fraction
        )
    except DeckError:
        pass
    else:
        knn_row = next(
            (row for row in knn_rows if float(row["missing_rate"]) == comparison_rate), None
        )
        if knn_row is not None:
            knn_label = training_sample_label(
                experiment_rows, model, "knn", high_fraction
            )

    return {
        "model": model,
        "imputation": imputation,
        "low_fraction": low_fraction,
        "high_fraction": high_fraction,
        "low_label": training_sample_label(experiment_rows, model, imputation, low_fraction),
        "high_label": training_sample_label(experiment_rows, model, imputation, high_fraction),
        "low_rows": low_rows,
        "high_rows": high_rows,
        "comparison_rate": comparison_rate,
        "low_result": low_by_rate[comparison_rate],
        "high_result": high_by_rate[comparison_rate],
        "knn_row": knn_row,
        "knn_label": knn_label,
        "test_sizes": unique(
            [
                int(row["n_test"])
                for row in experiment_rows
                if isinstance(row, dict)
                and row.get("model") == model
                and row.get("imputation") == imputation
                and math.isclose(float(row.get("sample_fraction", -1)), high_fraction)
                and isinstance(row.get("n_test"), int)
            ]
        ),
    }


def get_dataset(experiments: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    value = experiments.get("dataset")
    if not isinstance(value, dict):
        value = {"id": snapshot.get("dataset"), "name": snapshot.get("dataset")}
    return value


def stage_labels(snapshot: dict[str, Any]) -> list[tuple[str, str]]:
    stages = snapshot.get("stages")
    if not isinstance(stages, list) or not stages:
        raise DeckError("RunSnapshot.stages must contain the completed workflow.")
    labels = {
        "brief": "课题界定",
        "literature": "文献调研",
        "plan": "研究设计",
        "experiment": "CPU 实验",
        "analysis": "结果分析",
        "writing": "论文生成",
        "review": "证据核查",
        "export": "成果导出",
    }
    return [
        (labels.get(norm(stage.get("key")), norm(stage.get("title"))), norm(stage.get("status")))
        for stage in stages
    ]


def add_title_slide(
    prs: Presentation, snapshot: dict[str, Any], experiments: dict[str, Any]
) -> None:
    slide = new_slide(prs, snapshot["id"], 1, dark=True)
    add_box(slide, 0.76, 0.88, 0.13, 1.54, TEAL)
    add_box(slide, 0.96, 0.88, 0.13, 0.96, CORAL)
    add_text(slide, "科研赛道  /  原型展示", 1.34, 0.92, 5.2, 0.25, 11, "B9CDD5", True)
    add_text(slide, "ResearchPilot", 1.29, 1.42, 9.1, 0.78, 38, WHITE, True)
    add_text(slide, "让科研过程可见、可介入、可复现", 1.34, 2.36, 9.7, 0.48, 22, "D8E4E7")
    add_text(
        slide,
        "从一个 Topic，到一份每个数字都能回到实验记录的研究草稿。",
        1.34,
        3.06,
        8.9,
        0.7,
        16,
        "B4C7D0",
    )
    dataset = get_dataset(experiments, snapshot)
    dataset_name = norm(dataset.get("name") or dataset.get("id")) or norm(snapshot["dataset"])
    actual_models = ", ".join(norm(item) for item in snapshot["actual_models"])
    add_box(slide, 1.34, 4.42, 10.45, 1.18, NAVY, "2B4054", True)
    add_text(slide, "本次实际运行", 1.66, 4.66, 1.9, 0.26, 11, "94ADB9", True)
    add_text(slide, dataset_name, 1.66, 5.0, 2.3, 0.28, 15.5, WHITE, True)
    add_line(slide, 4.15, 4.68, 4.15, 5.32, "496070", 1)
    add_text(slide, "模型", 4.48, 4.66, 0.8, 0.22, 10.5, "94ADB9", True)
    add_text(slide, actual_models[:52], 4.48, 4.98, 3.2, 0.45, 13, WHITE)
    add_line(slide, 7.96, 4.68, 7.96, 5.32, "496070", 1)
    add_text(slide, "运行版本", 8.28, 4.66, 1.15, 0.22, 10.5, "94ADB9", True)
    add_text(
        slide, norm(snapshot.get("active_revision")) or "已记录", 8.28, 4.98, 2.7, 0.3, 14, WHITE
    )
    add_text(slide, "竞赛展示数据由本机已完成运行产生", 1.35, 6.24, 7.5, 0.28, 10.5, "A8BBC5")


def add_problem_slide(prs: Presentation, snapshot: dict[str, Any]) -> None:
    slide = new_slide(prs, snapshot["id"], 2)
    add_header(
        slide,
        "01  /  场景",
        "科研任务跨环节，依据容易断在中间",
        "面向研究生与小型科研团队：从一个可验证问题开始，保留由问题到结果的来龙去脉。",
    )
    items = [
        ("01", "材料散落", "文献、实验设定、图表与论文在不同工具里，版本难对齐。", CORAL),
        ("02", "计划难以跟上", "研究问题改了，旧实验和旧稿可能还被当成有效结果。", TEAL),
        ("03", "结果缺少回链", "论文数字难快速对照原始结果、参数与数据处理方式。", BLUE),
    ]
    for i, (number, heading, body, accent) in enumerate(items):
        x = 0.78 + i * 4.06
        add_box(slide, x, 2.35, 3.7, 2.32, PAPER, LINE, True)
        add_box(slide, x, 2.35, 0.08, 2.32, accent)
        add_text(slide, number, x + 0.28, 2.67, 0.5, 0.24, 11, accent, True)
        add_text(slide, heading, x + 0.28, 3.08, 3.05, 0.4, 19, INK, True)
        add_text(slide, body, x + 0.28, 3.65, 3.0, 0.72, 13.5, MUTED)
    add_box(slide, 0.78, 5.18, 11.82, 0.97, NAVY, rounded=True)
    add_text(slide, "ResearchPilot", 1.08, 5.48, 1.9, 0.25, 14, WHITE, True)
    add_text(
        slide,
        "把研究过程留下可查的路径：来源 → 计划 → 实验 → 数据 → 论文主张",
        3.1,
        5.45,
        8.9,
        0.3,
        15.5,
        "DDE8E9",
    )


def add_solution_slide(prs: Presentation, snapshot: dict[str, Any]) -> None:
    slide = new_slide(prs, snapshot["id"], 3, dark=True)
    add_text(slide, "02  /  产品构想", 0.72, 0.48, 11.9, 0.24, 10, "74C8BA", True)
    add_text(
        slide, "模型提供建议，实验提供数字，人决定方向", 0.72, 0.82, 11.7, 0.68, 26, WHITE, True
    )
    add_text(
        slide,
        "一个研究工作台，同时显示进度、可编辑计划、实测结果与成果文件。",
        0.74,
        1.58,
        11.2,
        0.35,
        14,
        "B9CAD1",
    )
    stages = [
        ("研究输入", "Topic / 约束", CORAL),
        ("智能体协作", "文献 / 计划 / 写作", TEAL),
        ("本机计算", "CPU 实验 / 分析", YELLOW),
        ("证据成果", "论文 / 图表 / 程序", BLUE),
    ]
    x_positions = [0.88, 3.95, 7.02, 10.09]
    for i, ((title, sub, accent), x) in enumerate(zip(stages, x_positions, strict=True)):
        add_box(slide, x, 2.72, 2.36, 1.5, NAVY, "3B5163", True)
        add_box(slide, x + 0.2, 2.97, 0.12, 0.94, accent)
        add_text(slide, title, x + 0.48, 3.03, 1.7, 0.32, 16, WHITE, True)
        add_text(slide, sub, x + 0.48, 3.52, 1.65, 0.45, 11.5, "B5C7CF")
        if i < len(stages) - 1:
            add_line(slide, x + 2.42, 3.47, x_positions[i + 1] - 0.12, 3.47, "718992", 1.4)
    benefits = [
        ("可介入", "在阶段边界改研究条件"),
        ("可复现", "保存数据、种子与配置"),
        ("可核对", "指标回到实测结果"),
    ]
    for i, (title, body) in enumerate(benefits):
        x = 1.0 + i * 4.0
        add_text(slide, title, x, 5.15, 1.1, 0.33, 17, "8ED4C8", True)
        add_text(slide, body, x + 1.2, 5.16, 2.3, 0.33, 13, "D2DEE2")


def add_workflow_slide(prs: Presentation, snapshot: dict[str, Any]) -> None:
    slide = new_slide(prs, snapshot["id"], 4)
    add_header(
        slide,
        "03  /  研究旅程",
        "八个阶段把一次研究留下完整记录",
        "下面的状态取自本次 RunSnapshot，而非示意进度。",
    )
    stages = stage_labels(snapshot)
    if len(stages) != 8:
        raise DeckError(f"Expected the eight-stage workflow; received {len(stages)} stage records.")
    for i, (label, status) in enumerate(stages):
        col, row = i % 4, i // 4
        x = 0.88 + col * 3.06
        y = 2.2 + row * 1.72
        complete = status == "completed"
        accent = TEAL if complete else YELLOW
        fill = TEAL_LIGHT if complete else "F7EBCB"
        add_box(slide, x, y, 2.56, 1.18, PAPER, LINE, True)
        add_box(slide, x + 0.19, y + 0.2, 0.43, 0.43, fill, rounded=True)
        add_text(
            slide,
            str(i + 1).zfill(2),
            x + 0.195,
            y + 0.31,
            0.42,
            0.17,
            9.5,
            accent,
            True,
            PP_ALIGN.CENTER,
        )
        add_text(slide, label, x + 0.77, y + 0.23, 1.58, 0.3, 15, INK, True)
        add_text(
            slide,
            "已完成" if complete else status or "未知",
            x + 0.77,
            y + 0.69,
            1.55,
            0.2,
            10.5,
            accent,
            True,
        )
    add_text(
        slide,
        f"目前状态：{snapshot['status']}    ·    研究版本：{snapshot.get('active_revision', '—')}",
        0.9,
        6.0,
        11,
        0.26,
        12.5,
        MUTED,
    )


def add_workbench_slide(prs: Presentation, snapshot: dict[str, Any], screenshot: Path) -> None:
    slide = new_slide(prs, snapshot["id"], 5)
    add_header(
        slide,
        "04  /  实际原型",
        "研究进度与产物在同一个工作台",
        "下图来自本次已完成运行的真实工作台截图。",
    )
    add_box(slide, 0.82, 2.02, 11.7, 4.48, PAPER, LINE)
    add_picture_fit(slide, screenshot, 0.94, 2.14, 11.46, 4.24, crop=True)
    add_pill(slide, f"RUN {norm(snapshot['id'])[:12]}", 9.95, 1.72, 1.75, TEAL_LIGHT, NAVY)


def select_presentation_intervention(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    interventions = snapshot.get("interventions")
    if not isinstance(interventions, list):
        return None
    effective = [
        (index, item)
        for index, item in enumerate(interventions)
        if isinstance(item, dict) and norm(item.get("effective_at"))
    ]
    if not effective:
        return None
    research = [
        pair for pair in effective if pair[1].get("restart_from") in {"literature", "plan"}
    ]
    candidates = research or effective

    def intervention_order(pair: tuple[int, dict[str, Any]]) -> tuple[int, str, int]:
        index, intervention = pair
        try:
            revision = int(intervention.get("revision_id"))
        except (TypeError, ValueError):
            revision = -1
        return revision, norm(intervention.get("created_at")), index

    return max(candidates, key=intervention_order)[1]


def intervention_display_text(
    snapshot: dict[str, Any], intervention: dict[str, Any]
) -> str:
    plan = snapshot.get("plan")
    if intervention.get("restart_from") == "plan" and isinstance(plan, dict):
        imputations = {
            norm(value).lower()
            for value in plan.get("imputations", [])
            if isinstance(value, str)
        }
        if {"knn", "median"}.issubset(imputations):
            return "将 KNN 插补加入预设基线，与中位数插补并列比较。"
    if intervention.get("restart_from") == "writing":
        return "从写作阶段更新论文内容，不修改实验设置。"
    instruction = norm(intervention.get("instruction"))
    return instruction[:90] + ("…" if len(instruction) > 90 else "") or "未记录指令文本"


def add_intervention_slide(
    prs: Presentation, snapshot: dict[str, Any], screenshot: Path | None
) -> None:
    slide = new_slide(prs, snapshot["id"], 6, dark=True)
    add_text(slide, "05  /  人工介入", 0.72, 0.48, 11.9, 0.24, 10, "74C8BA", True)
    add_text(slide, "方向改变后，研究可以从正确位置接着走", 0.72, 0.82, 11.9, 0.55, 25, WHITE, True)
    screenshot_ratio = None
    if screenshot:
        try:
            with Image.open(screenshot) as image:
                screenshot_ratio = image.width / image.height
        except OSError as exc:
            raise DeckError(f"Cannot open intervention screenshot {screenshot}: {exc}") from exc
    wide_screenshot = screenshot_ratio is not None and screenshot_ratio >= 3
    latest = select_presentation_intervention(snapshot)
    if latest:
        instruction = intervention_display_text(snapshot, latest)
        revision = norm(latest.get("revision_id")) or str(latest.get("active_revision") or "已记录")
        restart = norm(latest.get("restart_from")) or "阶段边界"
        add_box(slide, 0.84, 1.8, 5.15, 2.02, NAVY, "3B5163", True)
        add_text(slide, "本次运行已生效的介入", 1.15, 2.08, 4.5, 0.28, 12, "9BB2BD", True)
        add_text(slide, instruction, 1.15, 2.48, 4.4, 0.92, 15, WHITE, True)
        add_pill(slide, f"修改起点：{restart}", 1.15, 3.38, 1.9, "254B52", "B8E7DD")
        add_pill(slide, f"版本：{revision}", 3.2, 3.38, 1.78, "35455C", "D2DEE2")
        if screenshot and not wide_screenshot:
            add_box(slide, 6.38, 1.8, 5.94, 3.44, NAVY, "3B5163")
            add_picture_fit(slide, screenshot, 6.5, 1.92, 5.7, 3.2, crop=True)
        else:
            add_box(slide, 6.38, 1.8, 5.94, 2.02, NAVY, "3B5163")
            steps = [("指令进入", 6.68), ("依赖分析", 8.53), ("更新产物", 10.38)]
            for i, (label, x) in enumerate(steps):
                add_box(slide, x, 2.34, 1.48, 0.94, "1A3449", "4E6877", True)
                add_text(slide, label, x + 0.08, 2.65, 1.32, 0.25, 12, WHITE, True, PP_ALIGN.CENTER)
                if i < 2:
                    add_line(slide, x + 1.5, 2.81, x + 1.8, 2.81, TEAL, 2)
            if wide_screenshot:
                add_text(slide, "本次运行记录片段", 0.98, 3.84, 4.5, 0.16, 10.5, "9BB2BD", True)
                add_box(slide, 0.84, 4.02, 11.5, 2.86, NAVY, "3B5163")
                add_picture_fit(slide, screenshot, 0.98, 4.08, 11.22, 2.74, crop=False)
            elif not screenshot:
                add_text(
                    slide,
                    "介入清单与产物版本取自本次执行记录。",
                    6.7,
                    4.2,
                    5.4,
                    0.32,
                    11.5,
                    "B7C9D0",
                )
    else:
        interventions = snapshot.get("interventions")
        message = (
            "本次运行没有记录到已生效的介入。"
            if not interventions
            else "本次运行的介入记录均未标记为已生效。"
        )
        add_box(slide, 0.84, 1.8, 11.5, 2.22, NAVY, "3B5163", True)
        add_text(
            slide, message, 1.2, 2.22, 10.6, 0.42, 19, WHITE, True
        )
        add_text(
            slide,
            "产品支持在阶段边界提交新指令；此页不把未发生的介入描述成本次实测。",
            1.2,
            2.9,
            10.6,
            0.36,
            13.5,
            "B9CAD1",
        )
        if screenshot:
            add_box(slide, 0.84, 4.02, 11.5, 2.86, NAVY, "3B5163")
            add_picture_fit(slide, screenshot, 0.98, 4.08, 11.22, 2.74, crop=False)
    if not wide_screenshot:
        add_text(
            slide,
            "用户修改计划 → 记录生效版本 → 只重算依赖该输入的后续阶段",
            1.04,
            6.25,
            11.2,
            0.35,
            14,
            "C3D3D9",
            True,
            PP_ALIGN.CENTER,
        )


def add_architecture_slide(prs: Presentation, snapshot: dict[str, Any]) -> None:
    slide = new_slide(prs, snapshot["id"], 7)
    add_header(
        slide,
        "06  /  技术方案",
        "openJiuwen 编排研究角色，ResearchPilot 管理研究状态",
        "实际使用 openJiuwen 0.1.19 内的 Swarmflow；不是整套 WorkSwarm 桌面产品。",
    )
    boxes = [
        ("中文研究工作台", "Topic / 介入 / 成果", 0.82, 2.32, 2.45, 1.14, NAVY, WHITE),
        (
            "ResearchPilot API",
            "FastAPI / SQLite\n版本、事件、产物",
            3.55,
            2.32,
            2.52,
            1.14,
            TEAL_LIGHT,
            INK,
        ),
        (
            "Swarmflow",
            "文献 · 计划 · 写作\n进度事件 / 人工检查点",
            6.35,
            2.32,
            2.55,
            1.14,
            "E8E3F3",
            INK,
        ),
        ("受限科研工具", "检索 · CPU 实验\n分析 · 论文核查", 9.18, 2.32, 2.85, 1.14, "F8E5DC", INK),
    ]
    for title, body, x, y, w, h, fill, color in boxes:
        add_box(slide, x, y, w, h, fill, rounded=True)
        add_text(slide, title, x + 0.2, y + 0.18, w - 0.4, 0.28, 14, color, True)
        add_text(slide, body, x + 0.2, y + 0.54, w - 0.4, 0.44, 10.8, color)
    for x in (3.31, 6.09, 8.93):
        add_line(slide, x, 2.9, x + 0.2, 2.9, MUTED, 1.5)
    add_box(slide, 1.02, 4.22, 10.96, 1.22, PAPER, LINE, True)
    add_text(slide, "产物来源链", 1.32, 4.51, 1.5, 0.3, 13, TEAL, True)
    add_text(
        slide,
        "source ID  →  research revision  →  experiment result ID  →  manuscript claim",
        3.02,
        4.5,
        8.5,
        0.34,
        13.5,
        INK,
        True,
    )
    add_text(
        slide,
        "本机数据目录保存输入、测量值、图表和论文；模型密钥只在服务端读取。",
        1.32,
        5.82,
        10.7,
        0.3,
        12,
        MUTED,
    )


def add_experiment_slide(
    prs: Presentation,
    snapshot: dict[str, Any],
    experiments: dict[str, Any],
    selected: list[dict[str, Any]],
    model: str,
    imputation: str,
) -> None:
    slide = new_slide(prs, snapshot["id"], 8)
    add_header(
        slide,
        "07  /  实验设计",
        "先冻结比较条件，再看测试集结果",
        "方案细节直接来自本次 ExperimentPlan 和执行记录。",
    )
    dataset = get_dataset(experiments, snapshot)
    protocol = experiments.get("protocol") if isinstance(experiments.get("protocol"), dict) else {}
    rows = experiments.get("rows", [])
    models = unique(
        [row.get("model_name") or row.get("model") for row in rows if isinstance(row, dict)]
    )
    imputations = unique([row.get("imputation") for row in rows if isinstance(row, dict)])
    rates = sorted(
        unique([float(row.get("missing_rate", 0)) for row in rows if isinstance(row, dict)])
    )
    sample_fractions = measured_sample_fractions(rows)
    stats = [
        (
            "数据集",
            norm(dataset.get("name") or dataset.get("id")),
            norm(dataset.get("origin")) or "随附数据集",
        ),
        (
            "对照模型",
            " / ".join(norm(v) for v in models) or model,
            f"插补：{' / '.join(norm(v) for v in imputations) or imputation}",
        ),
        (
            "数据比例",
            " / ".join(percent(value) for value in sample_fractions),
            f"{len(sample_fractions)} 档训练池对照",
        ),
        (
            "缺失条件",
            " / ".join(percent(v) for v in rates),
            f"每条件种子数：{max([int(row.get('n_seeds', 0)) for row in selected] or [0])}",
        ),
    ]
    for i, (label, value, detail) in enumerate(stats):
        col, row = i % 2, i // 2
        x, y = 0.9 + col * 6.08, 2.18 + row * 1.56
        add_box(slide, x, y, 5.55, 1.25, PAPER, LINE, True)
        add_text(slide, label, x + 0.24, y + 0.2, 1.5, 0.22, 10.5, TEAL, True)
        add_text(slide, value[:58], x + 0.24, y + 0.51, 5.0, 0.3, 17, INK, True)
        add_text(slide, detail[:74], x + 0.24, y + 0.9, 5.0, 0.18, 10.4, MUTED)
    fit_scope = norm(protocol.get("preprocessing_fit_scope")) or "每个插补器只在训練数据拟合"
    holdout = (
        "固定 per-seed holdout"
        if protocol.get("holdout_reused_for_comparison")
        else "依 protocol 记录 holdout"
    )
    selection = (
        "未用测试集选参"
        if protocol.get("holdout_used_for_selection") is False
        else "测试集选择情况依 protocol 标记"
    )
    add_box(slide, 0.9, 5.55, 11.63, 0.7, "E4EFEA", rounded=True)
    add_text(
        slide,
        f"数据边界：{fit_scope}  ·  {holdout}  ·  {selection}",
        1.18,
        5.77,
        11.05,
        0.25,
        12,
        INK,
        True,
    )


def add_results_slide(
    prs: Presentation,
    snapshot: dict[str, Any],
    comparison: dict[str, Any],
) -> None:
    slide = new_slide(prs, snapshot["id"], 9)
    model = norm(comparison["model"])
    imputation = norm(comparison["imputation"])
    low_fraction = float(comparison["low_fraction"])
    high_fraction = float(comparison["high_fraction"])
    low_rows = comparison["low_rows"]
    high_rows = comparison["high_rows"]
    all_values = [
        float(row["mean_accuracy"]) for row in [*low_rows, *high_rows]
    ]
    names = {
        "logistic_regression": "Logistic regression",
        "random_forest": "Random forest",
    }
    add_header(
        slide,
        "08  /  实测结果",
        "缺失率升高后，本次样本量对照出现反转",
        f"{names.get(model, model)} + {imputation}；比较训练比例 "
        f"{percent(low_fraction)} / {percent(high_fraction)}，按种子汇总作描述性展示。",
    )
    categories = [percent(row["missing_rate"]) for row in low_rows]
    chart_data = CategoryChartData()
    chart_data.categories = categories
    chart_data.add_series(
        f"{comparison['low_label']} ({percent(low_fraction)})",
        [float(row["mean_accuracy"]) for row in low_rows],
    )
    chart_data.add_series(
        f"{comparison['high_label']} ({percent(high_fraction)})",
        [float(row["mean_accuracy"]) for row in high_rows],
    )
    chart_shape = slide.shapes.add_chart(
        XL_CHART_TYPE.LINE_MARKERS,
        Inches(0.86),
        Inches(2.06),
        Inches(7.18),
        Inches(4.34),
        chart_data,
    )
    chart = chart_shape.chart
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    chart.legend.font.name = FONT
    chart.legend.font.size = Pt(9)
    chart.chart_style = 13
    chart.value_axis.minimum_scale = max(0.0, min(all_values) - 0.12)
    chart.value_axis.maximum_scale = min(1.0, max(all_values) + 0.12)
    chart.value_axis.tick_labels.number_format = "0%"
    chart.value_axis.has_major_gridlines = True
    chart.value_axis.tick_labels.font.name = FONT
    chart.value_axis.tick_labels.font.size = Pt(10)
    chart.category_axis.tick_labels.font.name = FONT
    chart.category_axis.tick_labels.font.size = Pt(10)
    chart.category_axis.has_major_gridlines = False
    chart.value_axis.has_title = True
    chart.value_axis.axis_title.text_frame.text = "准确率（跨种子均值）"
    for paragraph in chart.value_axis.axis_title.text_frame.paragraphs:
        for run in paragraph.runs:
            font_run(run, 10, MUTED)
    plot = chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.number_format = "0.0%"
    plot.data_labels.position = XL_LABEL_POSITION.ABOVE
    plot.data_labels.font.name = FONT
    plot.data_labels.font.size = Pt(9)
    for index, series in enumerate(chart.series):
        color = TEAL if index == 0 else CORAL
        series.format.line.color.rgb = rgb(color)
        series.format.line.width = Pt(2.3)
        series.marker.style = 8
        series.marker.size = 7
        series.marker.format.fill.solid()
        series.marker.format.fill.fore_color.rgb = rgb(color)
        series.marker.format.line.color.rgb = rgb(color)
    add_box(slide, 8.42, 2.1, 3.97, 4.28, NAVY, rounded=True)
    add_text(
        slide,
        f"本次比较 · {percent(comparison['comparison_rate'])} 缺失",
        8.75,
        2.4,
        3.3,
        0.28,
        11,
        "8ED4C8",
        True,
    )
    add_text(slide, names.get(model, model), 8.75, 2.82, 3.25, 0.31, 15, WHITE, True)
    add_text(
        slide,
        f"{imputation} · {comparison['low_label']} → {comparison['high_label']}",
        8.75,
        3.2,
        3.15,
        0.3,
        10.5,
        "CAD8DD",
    )
    add_text(slide, "准确率均值", 8.75, 3.68, 1.4, 0.2, 10, "A7BAC4", True)
    add_text(
        slide,
        f"{float(comparison['low_result']['mean_accuracy']):.4f}  →  "
        f"{float(comparison['high_result']['mean_accuracy']):.4f}",
        8.75,
        3.98,
        3.1,
        0.32,
        15,
        WHITE,
        True,
    )
    delta_pp = (
        float(comparison["high_result"]["mean_accuracy"])
        - float(comparison["low_result"]["mean_accuracy"])
    ) * 100
    add_text(slide, "样本量端点差", 8.75, 4.45, 2.1, 0.2, 10, "A7BAC4", True)
    add_text(slide, f"{delta_pp:+.1f} pp", 10.12, 4.36, 1.9, 0.36, 19, YELLOW, True, PP_ALIGN.RIGHT)
    add_line(slide, 8.75, 4.9, 12.03, 4.9, "42586A", 0.9)
    knn_row = comparison.get("knn_row")
    if isinstance(knn_row, dict):
        add_text(slide, "同条件 KNN + LR", 8.75, 5.08, 3.1, 0.2, 10, "8ED4C8", True)
        add_text(
            slide,
            f"{comparison['knn_label']} · "
            f"{float(knn_row['mean_accuracy']):.4f}",
            8.75,
            5.36,
            3.12,
            0.26,
            12,
            WHITE,
            True,
        )
    n_values = unique([row.get("n_seeds") for row in [*low_rows, *high_rows]])
    test_sizes = comparison.get("test_sizes", [])
    test_note = f"n_test={', '.join(str(value) for value in test_sizes)}" if test_sizes else ""
    add_text(
        slide,
        f"{test_note} · {', '.join(str(value) for value in n_values)} seeds。仅作本次描述性观察。",
        8.75,
        5.8,
        3.14,
        0.42,
        9.4,
        "CAD8DD",
    )
    add_text(
        slide,
        "两条线均来自本次 RunSnapshot 的实测汇总；结果不外推为普遍规律，图表可编辑。",
        0.95,
        6.53,
        11.5,
        0.22,
        10.5,
        MUTED,
    )


def add_evidence_slide(
    prs: Presentation,
    snapshot: dict[str, Any],
    experiments: dict[str, Any],
    analysis: dict[str, Any],
    figure_path: Path,
) -> None:
    slide = new_slide(prs, snapshot["id"], 10)
    add_header(
        slide,
        "09  /  成果交付",
        "论文、来源、数据和代码一起交付",
        "每种输出都保留在同一个运行目录，下载的内容可回到运行版本。",
    )
    sources = snapshot.get("sources", [])
    resolved_tokens = ("verified", "resolved", "found", "confirmed")
    resolved = sum(
        1
        for source in sources
        if any(
            token in norm(source.get("verification_status")).lower() for token in resolved_tokens
        )
    )
    claims = analysis.get("claims", []) if isinstance(analysis.get("claims"), list) else []
    supported = sum(
        1 for claim in claims if isinstance(claim, dict) and claim.get("supported_by_result_ids")
    )
    artifacts = [
        item
        for item in snapshot.get("artifacts", [])
        if isinstance(item, dict) and item.get("state") == "valid"
    ]
    kinds = Counter(norm(item.get("kind")) for item in artifacts)
    paper_chars = len(norm(snapshot.get("paper_markdown")))
    outputs = [
        ("论文草稿", f"{paper_chars:,} 字符", "Markdown 正文与版本"),
        ("文献来源", f"{resolved} / {len(sources)} 已解析", "保留原始 metadata 状态"),
        (
            "实验结果",
            f"{len(experiments.get('rows', []))} 条逐种子测量",
            f"{len(experiments.get('summary', []))} 组条件汇总",
        ),
        ("结果主张", f"{supported} / {len(claims)} 有结果 ID", "来源关聯只按记录统计"),
    ]
    for i, (title, value, detail) in enumerate(outputs):
        y = 2.15 + i * 0.89
        add_line(slide, 0.95, y + 0.68, 7.75, y + 0.68, LINE, 0.7)
        add_text(slide, f"{i + 1:02d}", 0.98, y + 0.12, 0.44, 0.2, 10, TEAL, True)
        add_text(slide, title, 1.6, y + 0.08, 1.7, 0.26, 14, INK, True)
        add_text(slide, value, 3.45, y + 0.08, 2.2, 0.26, 13.2, INK, True)
        add_text(slide, detail, 5.76, y + 0.1, 1.98, 0.43, 10, MUTED)
    add_box(slide, 8.02, 2.15, 4.35, 2.94, PAPER, LINE, True)
    add_picture_fit(slide, figure_path, 8.16, 2.28, 4.07, 2.35, crop=False)
    add_text(slide, "本次实际分析图（原始导出）", 8.16, 4.73, 4.05, 0.2, 9.8, MUTED)
    add_text(slide, "有效产物类型", 0.98, 5.91, 2.05, 0.24, 12, INK, True)
    labels = [
        ("paper_pdf", "PDF 论文"),
        ("latex", "LaTeX 源码"),
        ("bibtex", "BibTeX"),
        ("results_csv", "结果 CSV"),
        ("experiment_code", "实验程序"),
        ("figure", "图表"),
    ]
    for i, (kind, label) in enumerate(labels):
        x, y = 3.05 + i * 1.53, 5.79
        present = kinds.get(kind, 0) > 0 or (kind == "results_csv" and "results_json" in kinds)
        accent = TEAL if present else "AAB8BD"
        add_box(slide, x, y, 1.38, 0.56, TEAL_LIGHT if present else "EEF0EC", rounded=True)
        add_text(slide, "●", x + 0.1, y + 0.19, 0.2, 0.15, 8, accent, True)
        add_text(
            slide, label, x + 0.35, y + 0.16, 0.95, 0.2, 9.2, INK if present else MUTED, present
        )


def add_limits_slide(prs: Presentation, snapshot: dict[str, Any]) -> None:
    slide = new_slide(prs, snapshot["id"], 11)
    add_header(
        slide,
        "10  /  边界与影响",
        "把可证明的研究做好，再逐步扩展范围",
        "目前主打的是一条可以现场执行和复核的科研任务。",
    )
    add_box(slide, 0.85, 2.15, 5.55, 3.42, NAVY, rounded=True)
    add_text(slide, "目前聚焦", 1.2, 2.54, 1.55, 0.31, 16, "8ED4C8", True)
    focus = ["小型表格数据与轻量分类", "可控、固定种子的 CPU 实验", "文献来源与论文数字可追溯"]
    for i, item in enumerate(focus):
        y = 3.14 + i * 0.62
        add_box(slide, 1.2, y + 0.05, 0.12, 0.12, TEAL, rounded=True)
        add_text(slide, item, 1.48, y, 4.35, 0.32, 13.2, WHITE)
    add_box(slide, 6.75, 2.15, 5.55, 3.42, PAPER, LINE, True)
    add_text(slide, "明确限制", 7.1, 2.54, 1.55, 0.31, 16, CORAL, True)
    limits = [
        "不覆盖实体实验或 GPU 研究",
        "不保证新颖性、发表或正向结果",
        "不执行无边界的模型生成代码",
    ]
    for i, item in enumerate(limits):
        y = 3.14 + i * 0.62
        add_box(slide, 7.1, y + 0.05, 0.12, 0.12, CORAL, rounded=True)
        add_text(slide, item, 7.38, y, 4.45, 0.32, 13.2, INK)
    add_text(
        slide,
        "让更多团队能用日常设备跑完一个小型研究循环，并保留可复核的实验记录。",
        1.02,
        6.03,
        11.2,
        0.35,
        13,
        MUTED,
        False,
        PP_ALIGN.CENTER,
    )


def add_attribution_slide(prs: Presentation, snapshot: dict[str, Any]) -> None:
    slide = new_slide(prs, snapshot["id"], 12, dark=True)
    add_text(slide, "11  /  生态与后续", 0.72, 0.48, 11.9, 0.24, 10, "74C8BA", True)
    add_text(slide, "基于开放生态，明确标记借鉴与依赖", 0.72, 0.82, 11.9, 0.55, 25, WHITE, True)
    add_box(slide, 0.84, 1.72, 5.68, 2.03, NAVY, "3B5163", True)
    add_text(slide, "直接技术依赖", 1.18, 2.02, 4.7, 0.27, 14, "8ED4C8", True)
    add_text(
        slide,
        "openJiuwen 0.1.19 · Swarmflow\nApache-2.0 发布版本\n"
        "本项目集成底层运行时，不包含 WorkSwarm 完整产品。",
        1.18,
        2.48,
        4.8,
        0.87,
        13,
        WHITE,
    )
    add_box(slide, 6.78, 1.72, 5.58, 2.03, NAVY, "3B5163", True)
    add_text(slide, "流程 / 产品交互参考", 7.12, 2.02, 4.65, 0.27, 14, YELLOW, True)
    add_text(
        slide,
        "AutoResearchClaw · MIT\nAI-Scientist-v3 · Apache-2.0\n"
        "Dr. Claw · GPL / AGPL；参考交互设计，未复用其代码。",
        7.12,
        2.48,
        4.7,
        0.87,
        12.5,
        WHITE,
    )
    add_text(slide, "下一步验证", 0.96, 4.34, 1.7, 0.29, 14, "8ED4C8", True)
    next_steps = ["更多数据与模型", "更完整人工介入测试", "更严格的证据与不确定性分析"]
    for i, text in enumerate(next_steps):
        x = 0.96 + i * 3.96
        add_box(slide, x, 4.92, 3.55, 0.8, "172D41", "3B5163", True)
        add_text(slide, text, x + 0.2, 5.19, 3.15, 0.25, 12, "D9E3E5", True, PP_ALIGN.CENTER)
    add_text(
        slide,
        "来源：上游仓库及 openJiuwen/WorkSwarm 发布信息；"
        "完整归属见 docs/competition/attribution.md",
        0.96,
        6.12,
        11.3,
        0.25,
        9.5,
        "A8BBC5",
    )


def validate_artifact_evidence(snapshot: dict[str, Any]) -> None:
    valid_kinds = {
        norm(item.get("kind"))
        for item in snapshot.get("artifacts", [])
        if isinstance(item, dict) and item.get("state") == "valid"
    }
    if not (valid_kinds & {"paper_markdown", "paper_pdf", "latex"}):
        raise DeckError("No valid paper_markdown, paper_pdf, or latex artifact is recorded.")
    if not (valid_kinds & {"results_csv", "results_json", "source_json", "evidence_json", "other"}):
        raise DeckError("No valid tabular or evidence result artifact is recorded.")


def build(args: argparse.Namespace) -> Path:
    snapshot = load_run(args.run_json)
    experiments, analysis, summary = load_results(snapshot)
    validate_artifact_evidence(snapshot)
    artifact_root = args.artifact_root
    if not artifact_root.is_dir():
        raise DeckError(f"Artifact root does not exist: {artifact_root}")
    figure = actual_figure_path(snapshot, analysis, artifact_root)
    selected, model, imputation, sample_fraction = data_series(summary)
    screenshot = args.screenshot_workbench
    if screenshot is None or not screenshot.is_file():
        raise DeckError("Final deck requires an actual workbench image via --screenshot-workbench.")
    if args.screenshot_intervention is not None and not args.screenshot_intervention.is_file():
        raise DeckError(f"Intervention screenshot does not exist: {args.screenshot_intervention}")
    comparison = accuracy_comparison(summary, experiments["rows"])
    output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)

    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    add_title_slide(prs, snapshot, experiments)
    add_problem_slide(prs, snapshot)
    add_solution_slide(prs, snapshot)
    add_workflow_slide(prs, snapshot)
    add_workbench_slide(prs, snapshot, screenshot)
    add_intervention_slide(prs, snapshot, args.screenshot_intervention)
    add_architecture_slide(prs, snapshot)
    add_experiment_slide(prs, snapshot, experiments, selected, model, imputation)
    add_results_slide(prs, snapshot, comparison)
    add_evidence_slide(prs, snapshot, experiments, analysis, figure)
    add_limits_slide(prs, snapshot)
    add_attribution_slide(prs, snapshot)
    prs.core_properties.title = "ResearchPilot：可介入、可复现的科研智能体工作台"
    prs.core_properties.subject = f"Completed ResearchPilot run {snapshot['id']}"
    prs.core_properties.author = "ResearchPilot"
    prs.core_properties.keywords = "ResearchPilot, openJiuwen, Swarmflow, 科研智能体"
    prs.save(output)
    if len(prs.slides) != 12:
        raise DeckError(f"Internal error: expected 12 slides, generated {len(prs.slides)}.")
    # Keep this variable explicit: successful output must use the same analyzed figure as the run.
    if not figure.is_file():
        raise DeckError("The referenced analysis figure disappeared during deck generation.")
    return output


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run-json", type=Path, required=True, help="Completed RunSnapshot JSON")
    cli.add_argument(
        "--artifact-root",
        type=Path,
        required=True,
        help="Backend run root; figure previews resolve through valid RunSnapshot artifacts",
    )
    cli.add_argument(
        "--screenshot-workbench",
        type=Path,
        required=True,
        help="Actual ResearchPilot workbench screenshot",
    )
    cli.add_argument(
        "--screenshot-intervention", type=Path, help="Optional actual intervention screenshot"
    )
    cli.add_argument("--output", type=Path, required=True, help="Output .pptx path")
    return cli


def main() -> int:
    args = parser().parse_args()
    try:
        output = build(args)
    except DeckError as exc:
        print(f"presentation build failed: {exc}", file=sys.stderr)
        return 2
    print(f"created {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
