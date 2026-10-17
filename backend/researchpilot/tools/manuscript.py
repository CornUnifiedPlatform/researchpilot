"""Render an evidence-aware manuscript without evaluating generated content."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .experiments import _aggregate

_CITATION = re.compile(r"\[@([^\]]+)\]")
_NUMBER = re.compile(r"(?<![\w.])[+\-−]?(?:\d+(?:\.\d+)?)(?:%)?")
_PERCENTAGE_POINT_UNIT = re.compile(r"(?:个百分点|percentage[ -]points?|\bpp\b)", re.IGNORECASE)
_METRIC_MEANS = (
    "mean_accuracy",
    "mean_balanced_accuracy",
    "mean_macro_f1",
    "mean_fit_predict_seconds",
)
_PERFORMANCE_MEANS = {
    "mean_accuracy",
    "mean_balanced_accuracy",
    "mean_macro_f1",
}
_CONDITION_DIMENSIONS = ("model", "imputation", "sample_fraction", "missing_rate")
_SECTION_ORDER = (
    ("introduction", "Introduction"),
    ("related_work", "Related work"),
    ("methods", "Methods"),
    ("results", "Results"),
    ("discussion", "Discussion"),
    ("conclusion", "Conclusion"),
    ("limitations", "Limitations"),
)


def _source_aliases(
    sources: list[dict[str, Any]],
) -> tuple[dict[str, tuple[str, str]], list[dict[str, Any]], list[str]]:
    aliases: dict[str, tuple[str, str]] = {}
    verified_sources = []
    unverified = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        source_id = str(source.get("id") or "").strip()
        title = str(source.get("title") or "").strip()
        status = str(source.get("verification_status") or "").lower()
        if (
            not source_id
            or not title
            or status not in {"metadata_verified", "verified", "resolved"}
        ):
            if source_id:
                unverified.append(source_id)
            continue
        bib_key = f"rp_source_{len(verified_sources) + 1:03d}"
        verified_sources.append(source)
        aliases[source_id] = (bib_key, source_id)
        doi = str(source.get("doi") or "").strip().lower()
        if doi:
            aliases[
                f"doi:{doi.removeprefix('https://doi.org/').removeprefix('http://doi.org/')}"
            ] = (bib_key, source_id)
        for provider, provider_id in (source.get("provider_ids") or {}).items():
            if provider_id:
                aliases[f"{provider}:{provider_id}"] = (bib_key, source_id)
    return aliases, verified_sources, unverified


def _citation_ids(token: str) -> list[str]:
    return [part.strip().removeprefix("@").strip() for part in token.split(";") if part.strip()]


def _resolve_citations(
    text: str, aliases: dict[str, tuple[str, str]]
) -> tuple[str, list[str], list[tuple[str, str]]]:
    unknown: list[str] = []
    latex_refs: list[tuple[str, str]] = []

    def replace(match: re.Match[str]) -> str:
        resolved = []
        for source_id in _citation_ids(match.group(1)):
            entry = aliases.get(source_id)
            if entry is None:
                unknown.append(source_id)
                resolved.append(f"[UNRESOLVED CITATION: @{source_id}]")
                latex_refs.append((match.group(0), ""))
            else:
                bib_key, canonical_id = entry
                resolved.append(f"[@{canonical_id}]")
                latex_refs.append((f"[@{canonical_id}]", bib_key))
        return "; ".join(resolved)

    return _CITATION.sub(replace, text), unknown, latex_refs


def _escape_tex(text: str) -> str:
    replacements = {
        "∈": r"\ensuremath{\in}",
        "∉": r"\ensuremath{\notin}",
        "≤": r"\ensuremath{\leq}",
        "≥": r"\ensuremath{\geq}",
        "≈": r"\ensuremath{\approx}",
        "≠": r"\ensuremath{\neq}",
        "×": r"\ensuremath{\times}",
        "±": r"\ensuremath{\pm}",
        "−": r"\ensuremath{-}",
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(char, char) for char in text)


def _inline_code_tex(text: str) -> str:
    output = [r"\texttt{"]
    break_after = set("._=,/;:()[]{}<>+-")
    for index, char in enumerate(text):
        output.append(_escape_tex(char))
        camel_case_boundary = char.islower() and index + 1 < len(text) and text[index + 1].isupper()
        if char in break_after or camel_case_boundary or (index + 1) % 12 == 0:
            output.append(r"\allowbreak{}")
    output.append("}")
    return "".join(output)


def _inline_tex(text: str) -> str:
    protected = re.compile(
        r"\*\*(.+?)\*\*|(?<!\*)\*(.+?)\*(?!\*)|`([^`]+)`|"
        r"(?<![\w.])([A-Za-z_][A-Za-z0-9_]*(?:\([^()\s]*\))?)(?![\w])"
    )
    output = []
    cursor = 0
    for match in protected.finditer(text):
        output.append(_escape_tex(text[cursor : match.start()]))
        if match.group(1) is not None:
            output.append(r"\textbf{" + _escape_tex(match.group(1)) + "}")
        elif match.group(2) is not None:
            output.append(r"\emph{" + _escape_tex(match.group(2)) + "}")
        else:
            code = match.group(3) or match.group(4)
            is_explicit_code = match.group(3) is not None
            is_long_code = len(code) >= 24 and ("_" in code or "(" in code)
            if is_explicit_code or is_long_code:
                output.append(_inline_code_tex(code))
            else:
                output.append(_escape_tex(code))
        cursor = match.end()
    output.append(_escape_tex(text[cursor:]))
    return "".join(output)


def _markdown_to_tex(text: str, aliases: dict[str, tuple[str, str]]) -> str:
    text, _, references = _resolve_citations(text, aliases)
    cite_tokens: dict[str, str] = {}
    for index, (citation, bib_key) in enumerate(references):
        if bib_key:
            token = f"RESEARCHPILOTCITE{index}TOKEN"
            text = text.replace(citation, token, 1)
            cite_tokens[token] = bib_key
    lines = text.splitlines()
    output: list[str] = []
    in_items = False
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            output.append(_inline_tex(" ".join(part.strip() for part in paragraph)))
            output.append("")
            paragraph.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            if in_items:
                output.append(r"\end{itemize}")
                output.append("")
                in_items = False
        elif stripped.startswith(("- ", "* ")):
            flush_paragraph()
            if not in_items:
                output.append(r"\begin{itemize}")
                in_items = True
            output.append(r"\item " + _inline_tex(stripped[2:]))
        else:
            paragraph.append(stripped)
    flush_paragraph()
    if in_items:
        output.append(r"\end{itemize}")
    rendered = "\n".join(output).strip()
    for token, bib_key in cite_tokens.items():
        rendered = rendered.replace(token, r"\cite{" + bib_key + "}")
    return rendered


def _author_text(source: dict[str, Any]) -> str:
    authors = [str(author).strip() for author in source.get("authors", []) if str(author).strip()]
    if not authors:
        return "Unknown author"
    if len(authors) > 6:
        return ", ".join(authors[:6]) + ", et al."
    return ", ".join(authors)


def _bibtex_escape(value: str) -> str:
    return _escape_tex(value).replace("\\textbackslash{}", "\\")


def _format_bibtex(sources: list[dict[str, Any]]) -> str:
    entries = []
    for index, source in enumerate(sources, start=1):
        source_type = "article" if source.get("doi") else "misc"
        authors = (
            " and ".join(str(author) for author in source.get("authors", []) if str(author).strip())
            or "Unknown author"
        )
        fields = {
            "author": authors,
            "title": str(source.get("title") or "Untitled record"),
            "year": str(source.get("year") or "n.d."),
            "doi": str(source.get("doi") or ""),
            "url": str(source.get("url") or ""),
        }
        rendered = [f"@{source_type}{{rp_source_{index:03d},"]
        for key, value in fields.items():
            if value:
                rendered.append(f"  {key} = {{{_bibtex_escape(value)}}},")
        rendered.append("}")
        entries.append("\n".join(rendered))
    return "\n\n".join(entries) + ("\n" if entries else "")


def _summary_table(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    summary = _aggregate(rows)
    markdown = [
        (
            "| Evidence | Model | Imputation | Train fraction | Added missingness | Seeds | "
            "Accuracy (mean +/- SD) | Balanced accuracy | Macro-F1 | Mean fit/predict (s) |"
        ),
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for index, item in enumerate(summary, start=1):
        claim_id = f"C{index:02d}"
        markdown.append(
            "| "
            + " | ".join(
                [
                    claim_id,
                    str(item["model"]),
                    str(item["imputation"]),
                    f"{item['sample_fraction']:.0%}",
                    f"{item['missing_rate']:.0%}",
                    str(item["n_seeds"]),
                    _format_metric(item, "accuracy", "mean"),
                    _format_metric(item, "balanced_accuracy", "mean"),
                    _format_metric(item, "macro_f1", "mean"),
                    f"{item['mean_fit_predict_seconds']:.4f}",
                ]
            )
            + " |"
        )
    return summary, "\n".join(markdown)


def _format_metric(item: dict[str, Any], metric: str, style: str) -> str:
    mean = item[f"mean_{metric}"]
    spread = item.get(f"std_{metric}")
    if spread is None:
        return f"{mean:.4f} (n=1)"
    if style == "mean":
        return f"{mean:.4f} +/- {spread:.4f}"
    return f"{mean:.4f} ({spread:.4f})"


def _allowed_result_numbers(
    results: dict[str, Any], summary: list[dict[str, Any]]
) -> dict[str, set[float]]:
    allowed: set[float] = set()
    percentage_points: set[float] = set()
    plan = results.get("plan", {})
    allowed.update(float(value) for value in plan.get("sample_fractions", []))
    allowed.update(float(value) for value in plan.get("missing_rates", []))
    allowed.update(float(value) for value in plan.get("seeds", []))
    allowed.add(float(plan.get("test_size", 0.25)))
    dataset = results.get("dataset", {})
    for field in ("rows", "features", "classes"):
        if isinstance(dataset.get(field), (int, float)):
            allowed.add(float(dataset[field]))
    result_rows = results.get("rows", [])
    if isinstance(result_rows, list):
        allowed.add(float(len(result_rows)))
    allowed.add(float(len(summary)))
    for row in result_rows:
        for field in (
            "accuracy",
            "balanced_accuracy",
            "macro_f1",
            "fit_predict_seconds",
            "n_train",
            "n_test",
        ):
            if isinstance(row.get(field), (int, float)) and math.isfinite(float(row[field])):
                allowed.add(float(row[field]))
    for item in summary:
        for field, value in item.items():
            if isinstance(value, (int, float)) and math.isfinite(float(value)):
                allowed.add(float(value))
                if field.startswith("std_") and field.removeprefix("std_") in {
                    "accuracy",
                    "balanced_accuracy",
                    "macro_f1",
                }:
                    percentage_points.add(100.0 * float(value))

    for index, left in enumerate(summary):
        for right in summary[index + 1 :]:
            if sum(left.get(field) != right.get(field) for field in _CONDITION_DIMENSIONS) != 1:
                continue
            for metric in _METRIC_MEANS:
                left_value = left.get(metric)
                right_value = right.get(metric)
                if not all(
                    isinstance(value, (int, float)) and math.isfinite(float(value))
                    for value in (left_value, right_value)
                ):
                    continue
                difference = float(left_value) - float(right_value)
                allowed.add(difference)
                allowed.add(-difference)
                if metric in _PERFORMANCE_MEANS:
                    percentage_points.add(100.0 * difference)
                    percentage_points.add(-100.0 * difference)

    return {"raw": allowed, "percentage_points": percentage_points}


def _is_numbered_item(text: str, match: re.Match[str]) -> bool:
    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.end())
    if line_end < 0:
        line_end = len(text)
    line = text[line_start:line_end]
    ordinal = re.match(r"\s*\d+(?:\.\d+)*(?:[.)])?\s+", line)
    return bool(ordinal and line_start + ordinal.end() >= match.end())


def _same_context_percentage_point_unit(text: str, match: re.Match[str]) -> bool:
    boundaries = list(re.finditer(r"\n|[。！？!?；;，,]|(?<!\d)\.(?!\d)\s+", text))
    start = 0
    end = len(text)
    for boundary in boundaries:
        if boundary.end() <= match.start():
            start = boundary.end()
        elif boundary.start() >= match.end():
            end = boundary.start()
            break
    return _PERCENTAGE_POINT_UNIT.search(text[start:end]) is not None


def _unsupported_numeric_literals(
    text: str, allowed: dict[str, set[float]] | set[float]
) -> list[str]:
    if isinstance(allowed, set):
        allowed = {"raw": allowed, "percentage_points": set()}
    unsupported = []
    for match in _NUMBER.finditer(text):
        if _is_numbered_item(text, match):
            continue
        if match.start() > 0 and text[match.start() - 1] == "[":
            closing = text.find("]", match.end())
            if closing == match.end():
                continue
        literal = match.group(0)
        value_text = literal.removesuffix("%")
        value = float(value_text.replace("−", "-"))
        if literal.endswith("%"):
            value /= 100.0
        decimals = len(value_text.partition(".")[2])
        tolerance = max(1e-9, 0.5 * (10**-decimals))
        if literal.endswith("%"):
            tolerance /= 100.0
            candidates = allowed["raw"]
        elif _same_context_percentage_point_unit(text, match):
            candidates = allowed["percentage_points"]
            if not literal.startswith(("+", "-", "−")):
                candidates = candidates | {-candidate for candidate in candidates}
        else:
            candidates = allowed["raw"]
        if not any(abs(value - candidate) <= tolerance for candidate in candidates):
            unsupported.append(literal)
    return list(dict.fromkeys(unsupported))


def _safe_figure_reference(output_dir: Path, path_value: Any, suffix: str) -> str | None:
    if not isinstance(path_value, str):
        return None
    relative = Path(path_value)
    if relative.is_absolute() or relative.suffix.lower() != suffix:
        return None
    resolved = (output_dir / relative).resolve()
    try:
        resolved.relative_to(output_dir.resolve())
    except ValueError:
        return None
    if not resolved.is_file():
        return None
    return relative.as_posix()


def _tex_results_table(summary: list[dict[str, Any]]) -> str:
    lines = [
        r"\begingroup",
        r"\footnotesize",
        r"\setlength{\tabcolsep}{1.25pt}",
        r"\renewcommand{\arraystretch}{1.12}",
        r"\setlength{\LTleft}{0pt}",
        r"\setlength{\LTright}{0pt}",
        (
            r"\begin{longtable}{@{}"
            r">{\raggedright\arraybackslash}p{0.055\textwidth}"
            r">{\raggedright\arraybackslash}p{0.15\textwidth}"
            r">{\raggedright\arraybackslash}p{0.075\textwidth}"
            r">{\raggedleft\arraybackslash}p{0.055\textwidth}"
            r">{\raggedleft\arraybackslash}p{0.06\textwidth}"
            r">{\raggedleft\arraybackslash}p{0.04\textwidth}"
            r">{\raggedleft\arraybackslash}p{0.145\textwidth}"
            r">{\raggedleft\arraybackslash}p{0.13\textwidth}"
            r">{\raggedleft\arraybackslash}p{0.12\textwidth}"
            r">{\raggedleft\arraybackslash}p{0.11\textwidth}@{}}"
        ),
        r"\toprule",
        (
            r"\shortstack[l]{ID} & \shortstack[l]{Model} & "
            r"\shortstack[l]{Imp.} & \shortstack[r]{Train\\frac.} & "
            r"\shortstack[r]{Miss.\\rate} & \shortstack[r]{$n$} & "
            r"\shortstack[r]{Accuracy\\mean (SD)} & "
            r"\shortstack[r]{Balanced\\accuracy} & \shortstack[r]{Macro-F1} & "
            r"\shortstack[r]{Fit/predict\\(s)} \\"
        ),
        r"\midrule",
        r"\endfirsthead",
        r"\toprule",
        (
            r"\shortstack[l]{ID} & \shortstack[l]{Model} & "
            r"\shortstack[l]{Imp.} & \shortstack[r]{Train\\frac.} & "
            r"\shortstack[r]{Miss.\\rate} & \shortstack[r]{$n$} & "
            r"\shortstack[r]{Accuracy\\mean (SD)} & "
            r"\shortstack[r]{Balanced\\accuracy} & \shortstack[r]{Macro-F1} & "
            r"\shortstack[r]{Fit/predict\\(s)} \\"
        ),
        r"\midrule",
        r"\endhead",
    ]
    for index, item in enumerate(summary, start=1):
        model_label = str(item.get("model_name") or item["model"].replace("_", " "))
        model_tex = (
            _inline_code_tex(model_label)
            if "_" in model_label or "(" in model_label
            else _escape_tex(model_label)
        )
        cells = [
            f"C{index:02d}",
            model_tex,
            str(item["imputation"]),
            f"{item['sample_fraction']:.0%}".replace("%", r"\%"),
            f"{item['missing_rate']:.0%}".replace("%", r"\%"),
            str(item["n_seeds"]),
            _format_metric(item, "accuracy", "latex"),
            _format_metric(item, "balanced_accuracy", "latex"),
            _format_metric(item, "macro_f1", "latex"),
            f"{item['mean_fit_predict_seconds']:.4f}",
        ]
        lines.append(" & ".join(cells) + r" \\")
    lines.extend([r"\bottomrule", r"\end{longtable}"])
    lines.append(r"\endgroup")
    return "\n".join(lines)


def _tex_document(
    title: str,
    abstract: str,
    section_tex: list[tuple[str, str]],
    results_table: str,
    figure_pdf: str | None,
    figure_caption: str | None,
    sources: list[dict[str, Any]],
    language: str,
) -> str:
    has_cjk = language == "zh" or bool(
        re.search(r"[\u3400-\u9fff]", title + abstract + " ".join(body for _, body in section_tex))
    )
    if has_cjk:
        preamble = r"""\documentclass[UTF8,11pt]{ctexart}
\usepackage{geometry,graphicx,booktabs,longtable,array,hyperref}
\geometry{margin=25mm}
\setlength{\emergencystretch}{1em}
\hypersetup{hidelinks}
"""
    else:
        preamble = r"""\documentclass[11pt]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{geometry,graphicx,booktabs,longtable,array,hyperref}
\geometry{margin=25mm}
\setlength{\emergencystretch}{1em}
\hypersetup{hidelinks}
"""
    rendered_sections = []
    for heading, body in section_tex:
        if heading == "Results":
            rendered_sections.append(r"\section{Results}" + "\n" + body + "\n" + results_table)
        else:
            rendered_sections.append(r"\section{" + _escape_tex(heading) + "}" + "\n" + body)
    if not any(heading == "Results" for heading, _ in section_tex):
        rendered_sections.append(r"\section{Results}" + "\n" + results_table)
    if figure_pdf:
        caption_tex = _inline_tex(figure_caption or "Measured results figure.")
        rendered_sections.append(
            r"\clearpage"
            + "\n"
            + r"\section{Figure}"
            + "\n"
            + r"\begin{figure}[!htbp]\centering\includegraphics[width=0.95\linewidth]{"
            + figure_pdf
            + r"}\caption{"
            + caption_tex
            + r"}\end{figure}"
            + "\n"
            + r"\clearpage"
        )
    bibliography = []
    for index, source in enumerate(sources, start=1):
        bib_key = f"rp_source_{index:03d}"
        authors = _escape_tex(_author_text(source))
        title_text = _escape_tex(str(source.get("title") or "Untitled record"))
        year = _escape_tex(str(source.get("year") or "n.d."))
        doi = str(source.get("doi") or "").strip()
        doi_text = f" DOI: \\url{{https://doi.org/{_escape_tex(doi)}}}." if doi else ""
        bibliography.append(
            r"\bibitem{"
            + bib_key
            + "} "
            + authors
            + ". "
            + title_text
            + ". "
            + year
            + "."
            + doi_text
        )
    if bibliography:
        rendered_sections.append(
            r"\begin{thebibliography}{99}"
            + "\n"
            + "\n".join(bibliography)
            + "\n"
            + r"\end{thebibliography}"
        )
    body = "\n\n".join(rendered_sections)
    return (
        preamble
        + r"\begin{document}"
        + "\n"
        + r"\title{"
        + _escape_tex(title)
        + "}\n\\date{}\n\\maketitle\n"
        + r"\begin{abstract}"
        + "\n"
        + abstract
        + "\n"
        + r"\end{abstract}"
        + "\n\n"
        + body
        + "\n\\end{document}\n"
    )


def _compile_pdf(output_dir: Path, has_cjk: bool) -> str | None:
    candidates = ["xelatex", "pdflatex"] if has_cjk else ["pdflatex", "xelatex"]
    available = [shutil.which(name) for name in candidates]
    compilers = [(name, path) for name, path in zip(candidates, available, strict=True) if path]
    if not compilers:
        return "No XeLaTeX or pdfLaTeX installation was found; PDF was not produced."
    failures = []
    for compiler_name, compiler_path in compilers:
        command = [compiler_path, "-interaction=nonstopmode", "-halt-on-error", "paper.tex"]
        successful = True
        for _ in range(2):
            try:
                process = subprocess.run(
                    command,
                    cwd=output_dir,
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                failures.append(f"{compiler_name} timed out while compiling paper.tex")
                successful = False
                break
            if process.returncode != 0:
                failures.append(f"{compiler_name} exited with code {process.returncode}")
                successful = False
                break
        if successful and (output_dir / "paper.pdf").is_file():
            return None
    return "PDF compilation failed: " + "; ".join(failures) + "."


def render_manuscript(
    sections: dict[str, str],
    results: dict[str, Any],
    sources: list[dict[str, Any]],
    analysis: dict[str, Any],
    output_dir: Path,
    language: str = "en",
) -> dict[str, Any]:
    """Create Markdown, LaTeX, BibTeX and a PDF when a compiler is available."""
    if language not in {"en", "zh"}:
        raise ValueError("language must be 'en' or 'zh'")
    if results.get("status") != "completed" or not results.get("rows"):
        raise ValueError("manuscript rendering requires completed measured experiment rows")
    if not isinstance(sections, dict):
        raise ValueError("sections must be an object of manuscript section text")
    normalized = {
        key: str(value).strip()
        for key, value in sections.items()
        if key in {"title", "abstract", *(name for name, _ in _SECTION_ORDER)}
    }
    title = normalized.get("title") or "Research report"
    abstract = normalized.get("abstract") or "No abstract text was provided by the writing stage."
    aliases, verified_sources, unverified_source_ids = _source_aliases(sources)
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    markdown_sections = []
    citation_errors: list[str] = []
    for key, heading in _SECTION_ORDER:
        body = normalized.get(key) or "No verified manuscript text was provided for this section."
        body, unknown, _ = _resolve_citations(body, aliases)
        citation_errors.extend(unknown)
        markdown_sections.append((heading, body))
    abstract, unknown, _ = _resolve_citations(abstract, aliases)
    citation_errors.extend(unknown)
    title, title_unknown, _ = _resolve_citations(title, aliases)
    citation_errors.extend(title_unknown)

    summary, table_markdown = _summary_table(results["rows"])
    numeric_warnings = _unsupported_numeric_literals(
        normalized.get("results", ""), _allowed_result_numbers(results, summary)
    )
    result_body = next(body for heading, body in markdown_sections if heading == "Results")
    result_body = result_body + "\n\n### Measured results by condition\n\n" + table_markdown
    markdown_sections = [
        (heading, result_body if heading == "Results" else body)
        for heading, body in markdown_sections
    ]
    figure_list = analysis.get("figures", []) if isinstance(analysis, dict) else []
    first_figure = figure_list[0] if figure_list and isinstance(figure_list[0], dict) else None
    figure_png = (
        _safe_figure_reference(output_dir, first_figure.get("preview"), ".png")
        if first_figure
        else None
    )
    figure_pdf = (
        _safe_figure_reference(output_dir, first_figure.get("pdf"), ".pdf")
        if first_figure
        else None
    )
    figure_caption = str(first_figure.get("caption") or "") if first_figure else None

    markdown = [f"# {title}", "", "## Abstract", "", abstract, ""]
    for heading, body in markdown_sections:
        markdown.extend([f"## {heading}", "", body, ""])
    if figure_png and first_figure:
        markdown.extend(
            [
                "## Experimental figure",
                "",
                f"![{figure_caption}]({figure_png})",
                "",
                figure_caption,
                "",
            ]
        )
    markdown.extend(
        [
            "## Study integrity notes",
            "",
            (
                "The numerical table is computed from the saved per-seed experiment rows. The "
                "fixed holdout is reused across the declared comparison grid; summary spreads "
                "are descriptive sample standard deviations, not confidence intervals. "
                "No significance test was run."
            ),
            "",
            (
                "Bibliographic metadata resolution confirms that listed records were returned "
                "by a public scholarly metadata provider. It does not establish that a source "
                "supports a specific claim; claim support requires full-text review."
            ),
            "",
        ]
    )
    if numeric_warnings:
        markdown.extend(
            [
                (
                    "Results prose includes numeric literals that were not matched to recorded "
                    f"measurements or plan values: {', '.join(numeric_warnings)}. Review these "
                    "statements against the evidence before use."
                ),
                "",
            ]
        )
    markdown.extend(["## References", ""])
    for source in verified_sources:
        source_id = str(source["id"])
        year = source.get("year") or "n.d."
        doi = source.get("doi")
        link = f" https://doi.org/{doi}" if doi else f" {source.get('url', '')}"
        markdown.append(
            f"[{source_id}] {_author_text(source)} ({year}). {source['title']}.{link} "
            f"Available text scope: {source.get('available_text_scope', 'metadata')}."
        )
    if not verified_sources:
        markdown.append("No verified bibliographic records were supplied.")
    paper_markdown = "\n".join(markdown).rstrip() + "\n"

    claim_mapping = []
    for index, item in enumerate(summary, start=1):
        grouped_rows = [
            row
            for row in results["rows"]
            if row["model"] == item["model"]
            and row["imputation"] == item["imputation"]
            and row["sample_fraction"] == item["sample_fraction"]
            and row["missing_rate"] == item["missing_rate"]
        ]
        claim_mapping.append(
            {
                "claim_id": f"C{index:02d}",
                "condition_id": item["condition_id"],
                "kind": "descriptive_measurement",
                "supported_by_result_ids": [row["result_id"] for row in grouped_rows],
                "numeric_values": {
                    "mean_accuracy": item["mean_accuracy"],
                    "std_accuracy": item["std_accuracy"],
                    "mean_balanced_accuracy": item["mean_balanced_accuracy"],
                    "std_balanced_accuracy": item["std_balanced_accuracy"],
                    "mean_macro_f1": item["mean_macro_f1"],
                    "std_macro_f1": item["std_macro_f1"],
                },
            }
        )
    figure_refs = [figure for figure in figure_list if isinstance(figure, dict)]
    verification = {
        "citation_existence_verified": not citation_errors and not unverified_source_ids,
        "unknown_citation_ids": sorted(set(citation_errors)),
        "unverified_source_ids": sorted(set(unverified_source_ids)),
        "claim_support_verified": False,
        "claim_support_limit": (
            "Metadata and abstracts are not treated as proof that a source supports a "
            "manuscript statement."
        ),
        "numeric_claims": {
            "results_section_literals_checked": True,
            "unsupported_numeric_literals": numeric_warnings,
            "limitation": (
                "This check matches recorded values, one-factor aggregate differences, sample "
                "spreads, plan values, and dataset metadata, including percentage-point units; "
                "it ignores numbered-list ordinals. It does not verify prose meaning, comparison "
                "direction, or causal interpretation."
            ),
        },
        "measured_table_source": "per-seed rows passed in results",
        "measured_table_rows": len(summary),
        "claims": claim_mapping,
        "figures": [
            {
                "path": _safe_figure_reference(output_dir, figure.get("pdf"), ".pdf"),
                "caption": figure.get("caption"),
            }
            for figure in figure_refs
        ],
        "statistical_significance_tested": False,
    }

    latex_sections = []
    for heading, body in markdown_sections:
        if heading == "Results":
            body = (
                normalized.get("results")
                or "No verified manuscript text was provided for this section."
            )
        latex_sections.append((heading, _markdown_to_tex(body, aliases)))
    latex_sections.append(
        (
            "Study integrity notes",
            _inline_tex(
                "The numerical table is computed from saved per-seed rows. The fixed holdout is "
                "reused across the declared comparison grid; spreads are descriptive sample "
                "standard deviations, not confidence intervals. No significance test was run. "
                "Bibliographic metadata does not establish that a source supports "
                "a specific claim. "
                + (
                    "Review numeric literals not matched to saved results: "
                    f"{', '.join(numeric_warnings)}."
                    if numeric_warnings
                    else ""
                )
            ),
        )
    )
    latex_abstract = _markdown_to_tex(abstract, aliases)
    tex = _tex_document(
        title,
        latex_abstract,
        latex_sections,
        _tex_results_table(summary),
        figure_pdf,
        figure_caption,
        verified_sources,
        language,
    )
    (output_dir / "paper.md").write_text(paper_markdown, encoding="utf-8")
    (output_dir / "paper.tex").write_text(tex, encoding="utf-8")
    (output_dir / "references.bib").write_text(_format_bibtex(verified_sources), encoding="utf-8")
    (output_dir / "manuscript_evidence.json").write_text(
        json.dumps(verification, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    has_cjk = language == "zh" or bool(re.search(r"[\u3400-\u9fff]", paper_markdown))
    pdf_error = _compile_pdf(output_dir, has_cjk)
    files = [
        {"path": "paper.md", "kind": "paper_markdown", "name": "paper.md"},
        {"path": "paper.tex", "kind": "latex", "name": "paper.tex"},
        {"path": "references.bib", "kind": "bibtex", "name": "references.bib"},
        {
            "path": "manuscript_evidence.json",
            "kind": "evidence_json",
            "name": "manuscript_evidence.json",
        },
    ]
    if (output_dir / "paper.pdf").is_file():
        files.append({"path": "paper.pdf", "kind": "paper_pdf", "name": "paper.pdf"})
    verification["pdf_compiled"] = not pdf_error
    if pdf_error:
        verification["pdf_error"] = pdf_error
        (output_dir / "manuscript_evidence.json").write_text(
            json.dumps(verification, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    return {
        "paper_markdown": paper_markdown,
        "files": files,
        "verification": verification,
        **({"pdf_error": pdf_error} if pdf_error else {}),
    }
