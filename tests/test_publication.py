"""Publication tests include real bilingual restricted compilation when explicitly enabled.

RUN_PUBLICATION_INTEGRATION=1 .venv/bin/pytest tests/test_publication.py
The integration path requires the prepared researchpilot-cpu image, never builds/pulls it.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from researchpilot.config import Settings
from researchpilot.tools.generated_execution import GeneratedExecutionService
from researchpilot.tools.publication import PublicationError, PublicationService
from researchpilot.tools.publication.citations import CitationRegistry, parse_bibtex
from researchpilot.tools.publication.contracts import digest, write_json
from researchpilot.tools.publication.render import prose_counts, render_paper, safe_markup


def sources():
    return [
        {
            "id": "doi:10.1234/example",
            "cite_key": "smith2020method",
            "aliases": ["smith2020method", "paperA"],
            "doi": "10.1234/example",
            "title": "An illustrative numerical method",
            "authors": ["Alice Smith", "Björn Jones"],
            "year": 2020,
            "verification_status": "metadata_verified",
            "available_text_scope": "abstract",
            "abstract": "This fixture describes a numerical integration method.",
        }
    ]


BIB = """@article{smith2020method,
 title={An illustrative {numerical} method},
 author={Smith, Alice and Jones, Björn}, year={2020},
 journal={Fixture Research}, doi={10.1234/example}
}
"""


def manuscript(language="en"):
    if language == "zh":
        return r"""# 数值积分误差的可复现实验

## 摘要
本文通过确定性的数值积分实验比较计算误差，保留完整的实验记录与复现程序。

## 引言
数值积分方法在实际计算中具有明确的应用价值，相关背景来自已经阅读的文献摘要 [@paperA]。

## 方法
我们定义误差 $e=|I-\hat{I}|$，并使用以下求和表达式：

$$
\hat{I}=\frac{1}{n}\sum_{i=1}^{n} f(x_i).
$$

1. 固定输入区间并计算基准值。
2. 保存实际测量结果和运行环境。

## 实验结果
本次实验的积分误差为 0.25，条件为固定网格。图 \ref{fig:error} 与图 \ref{fig:cost} 显示不同的记录。

| 条件 | 误差 |
| --- | --- |
| 固定网格 | 0.25 |

![固定网格的积分误差。](charts/error.png)

![不同步数的计算成本。](charts/cost.png)

## 讨论与局限
该实验仅用于验证可复现的输出链路，不支持对所有积分方法的优劣作出一般性判断。

## 结论
本文记录的结果可从随附程序独立复现，并保留文献来源和实际检查范围。
"""
    return r"""# Reproducible numerical integration errors

## Abstract
We compare deterministic numerical integration errors and preserve the complete measured
record, the experiment implementation and its reproduction instructions.

## Introduction
Numerical integration provides a controlled example for examining the relation between
computational resolution and approximation error. Background follows the inspected abstract
of the selected reference [@paperA]. This fixture does not establish a novel scientific result.

## Methods
We define the error $e=|I-\hat{I}|$ and calculate the following quadrature expression:

$$
\hat{I}=\frac{1}{n}\sum_{i=1}^{n} f(x_i).
$$

1. Fix the integration interval and calculate the reference value.
2. Save the measured result and the execution environment.

## Results
The observed error is 0.25 under the fixed-grid condition. Figure \ref{fig:error} and
Figure \ref{fig:cost} communicate different experimental records. Values are not fabricated.

| Condition | Error |
| --- | --- |
| Fixed grid | 0.25 |

![Integration error under a fixed grid.](charts/error.png)

![Computational cost across grid sizes.](charts/cost.png)

## Discussion and limitations
The experiment provides a bounded reproducibility fixture. It cannot support a general
claim about superiority across arbitrary functions or computational budgets. We report
the available measurement without asserting statistical significance or causal mechanisms.

## Conclusion
The bundled implementation reproduces the recorded result independently of the application.
The bibliography preserves the scope of the material inspected for the background claim.
"""


def make_context(root: Path, language="en"):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    stage = root / "stage-22"
    stage.mkdir(parents=True)
    (root / "charts").mkdir()
    project = root / "experiment"
    project.mkdir()
    (project / "main.py").write_text(
        "import json\nfrom pathlib import Path\n"
        "x=json.loads(Path('inputs.json').read_text())\n"
        "Path('reproduced.json').write_text(json.dumps({'error': sum(x)/len(x)}))\n",
        encoding="utf-8",
    )
    write_json(project / "inputs.json", [0.125, 0.375])
    (project / "requirements.txt").write_text("# Standard library only\n", encoding="utf-8")
    (project / ".env").write_text("SECRET=must-not-export", encoding="utf-8")
    (project / "run.log").write_text("not a final deliverable", encoding="utf-8")
    (root / "paper_revised.md").write_text(manuscript(language), encoding="utf-8")
    (root / "references.bib").write_text(BIB, encoding="utf-8")
    write_json(root / "sources.json", {"sources": sources()})
    write_json(root / "measurements.json", {"metrics": {"error": 0.25}})
    write_json(
        root / "evidence.json",
        {
            "study_type": "empirical",
            "measurements": [
                {
                    "id": "m1",
                    "metric": "error",
                    "value": 0.25,
                    "unit": "absolute",
                    "condition": "fixed-grid",
                    "execution_id": "experiment-1",
                    "source": {"path": "data/measurements-raw.json", "pointer": "/metrics/error"},
                }
            ],
            "claims": [
                {
                    "id": "c1",
                    "text": "The error is 0.25.",
                    "evidence_ids": ["m1"],
                    "metric": "error",
                    "condition": "fixed-grid",
                    "unit": "absolute",
                    "value": 0.25,
                },
                {
                    "id": "c2",
                    "text": "Numerical integration is a relevant method.",
                    "evidence_ids": [],
                },
            ],
            "source_support": [
                {
                    "claim_id": "c2",
                    "source_id": "paperA",
                    "assessment": "supported",
                    "locator": "This fixture describes a numerical integration method.",
                    "available_text_scope": "abstract",
                }
            ],
            "execution_receipts": [
                {
                    "execution_id": "experiment-1",
                    "returncode": 0,
                    "selected": True,
                    "provenance": {
                        "runtime": "docker",
                        "network": "none",
                        "input_sha256": {
                            str(path.relative_to(project)): digest(path)
                            for path in project.iterdir()
                            if path.is_file()
                        },
                        "output_sha256": {},
                    },
                }
            ],
            "selection": {
                "execution_id": "experiment-1",
                "project_hashes": {
                    str(path.relative_to(project)): digest(path)
                    for path in project.iterdir()
                    if path.is_file()
                },
            },
        },
    )
    write_json(
        root / "quality.json",
        {
            "passed": True,
            "unresolved_issues": [],
            "review_perspectives": [{"role": "scientific"}, {"role": "communication"}],
        },
    )
    for index, name in enumerate(("error", "cost")):
        figure = Figure(figsize=(4, 2.4))
        FigureCanvasAgg(figure)
        axes = figure.add_subplot()
        axes.plot([1, 2, 4], [0.5, 0.25, 0.125] if index == 0 else [1, 2, 4])
        axes.set_xlabel("Grid size")
        axes.set_ylabel("Error" if index == 0 else "Cost")
        figure.tight_layout()
        figure.savefig(root / "charts" / (name + ".png"), dpi=110)
    write_json(
        stage / "publication-inputs.json",
        {
            "manuscript": "paper_revised.md",
            "sources": "sources.json",
            "bibliography": "references.bib",
            "evidence": "evidence.json",
            "quality": "quality.json",
            "project": {
                "directory": "experiment",
                "entry_point": "main.py",
                "requirements": "requirements.txt",
                "python_version": "3.11.0",
                "provenance": {"execution_id": "experiment-1"},
            },
            "data": [{"path": "measurements.json", "logical_path": "measurements-raw.json"}],
            "figures": [
                {"path": "charts/error.png", "id": "error", "caption": "Integration error."},
                {"path": "charts/cost.png", "id": "cost", "caption": "Computational cost."},
            ],
            "quality_profile": {
                "id": "bilingual-technical-fixture",
                "minimum_body_words": 80,
                "minimum_body_characters": 100,
            },
        },
    )
    return {
        "workspace": str(root),
        "stage_dir": str(stage),
        "run_id": "test-run",
        "revision": 2,
        "execution_id": "export-2",
        "language": language,
    }


def test_citation_identity_aliases_unknown_and_nested_metadata():
    registry = CitationRegistry(sources(), BIB)
    text = registry.normalize(r"A [@paperA; @doi:10.1234/example] and \cite{smith2020method}.")
    assert len(registry.cited) == 1
    assert text.count(registry.cited[0]) == 2
    assert parse_bibtex(BIB)["smith2020method"]["title"] == "An illustrative {numerical} method"
    with pytest.raises(PublicationError, match="Unresolved citation"):
        registry.normalize("Missing [@unregistered].")
    with pytest.raises(PublicationError, match="Unresolved source"):
        registry.normalize("[?missing:NOT_IN_BIB]")


@pytest.mark.parametrize(
    "bad",
    [r"\input{/etc/passwd}", r"$\csname input\endcsname$", r"\end{document}", r"^^5cinput{file}"],
)
def test_unsafe_model_tex_is_rejected_before_compilation(bad):
    with pytest.raises(PublicationError):
        safe_markup(bad)


@pytest.mark.parametrize("target", [
    "data/results.json#/analyses/h1", "code/main.py",
    "artifacts/audits/source/installed_sklearn_huber.py",
])
def test_packaged_evidence_links_and_conditional_math_are_valid(target):
    safe_markup(r"$E[Y \mid X]$ " + f"[Evidence]({target})")


@pytest.mark.parametrize("target", [
    "data/../../etc/passwd", "data/%2e%2e/secret", "file:///etc/passwd",
    "//example.org/private", "javascript:alert", "data/result%5cinput.json",
])
def test_packaged_evidence_links_cannot_escape_or_inject_tex(target):
    with pytest.raises(PublicationError):
        safe_markup(f"[Evidence]({target})")


def test_absolute_value_display_math_is_not_a_markdown_table(tmp_path):
    md = """# Conditional prediction

## Abstract
A conditional prediction calculation.

## Method
\\[
|y-x^\\top\\beta|
- \\epsilon s
\\]

The saved [source](artifacts/analysis.py) accompanies the calculation [@paperA].
"""
    render_paper(md, CitationRegistry(sources(), BIB), [], "en", tmp_path)
    tex = (tmp_path / "paper.tex").read_text()
    assert "\\begin{table}" not in tex
    assert r"|y-x^\top\beta|" in tex
    assert "code/artifacts/analysis.py" in tex


def test_python_listing_preserves_escape_sequences_and_embedded_backticks(tmp_path):
    listing = 'value = "\\n"\nif text.startswith("```"):\n    pattern = r"\\[.*?\\]"\n'
    md = "# Source listing\n## Abstract\nA fixture.\n## Results\nEvidence [@paperA].\n\n"
    md += "```python\n" + listing + "```\n"
    render = render_paper(md, CitationRegistry(sources(), BIB), [], "en", tmp_path)
    tex = (tmp_path / "paper.tex").read_text()
    assert listing in tex
    assert r"\begin{Verbatim}" in tex
    assert all("startswith" not in anchor for anchor in render["prose_anchors"])
    with pytest.raises(PublicationError):
        safe_markup("```python\n" + r"\end{Verbatim}\input{private}" + "\n```\n")


def test_rich_render_preserves_math_all_figures_and_supplementary_rows(tmp_path):
    context = make_context(tmp_path)
    output = tmp_path / "render"
    output.mkdir()
    selection = json.loads((Path(context["stage_dir"]) / "publication-inputs.json").read_text())
    figures = [
        {**item, "original_path": item["path"], "filename": f"figure-{i}.png"}
        for i, item in enumerate(selection["figures"])
    ]
    md = manuscript() + "\n## Full grid\n| Step | Error |\n| --- | --- |\n"
    md += "\n".join(f"| {i} | {i / 100} |" for i in range(25))
    render = render_paper(md, CitationRegistry(sources(), BIB), figures, "en", output)
    tex = (output / "paper.tex").read_text()
    assert r"\frac{1}{n}\sum" in tex
    assert tex.count(r"\includegraphics") == 2
    assert r"\begin{enumerate}" in tex
    assert r"\begin{longtable}" in tex
    assert "24 & 0.24" in tex
    assert render["figure_ids"] == ["cost", "error"]
    assert render["table_count"] == 2


def test_prose_count_excludes_appendix_tables_code_and_references():
    base = "A substantive paragraph with six words.\n"
    junk = (
        "\n| many table words here |\n```python\nnot prose words\n```\n## References\n"
        + "padding " * 100
    )
    assert prose_counts(base)["body_words"] == prose_counts(base + junk)["body_words"]


@pytest.mark.parametrize(
    "heading",
    [
        "# Actual research title",
        "## Title\n\n**Actual research title**",
        "## 标题\nActual research title",
    ],
)
def test_upstream_title_and_decorated_abstract_are_structural(tmp_path, heading):
    md = heading + "\n\n## **Abstract**\nAn actual abstract.\n## Introduction\nEvidence [@paperA]."
    result = render_paper(md, CitationRegistry(sources(), BIB), [], "en", tmp_path)
    tex = (tmp_path / "paper.tex").read_text()
    assert result["title"] == "Actual research title"
    assert r"\title{Actual research title}" in tex
    assert r"\section{Title}" not in tex
    assert "An actual abstract." in tex.split(r"\end{abstract}")[0]


@pytest.mark.parametrize(
    "prefix",
    [
        "## Title\n",
        "# Abstract\nNot a title.\n",
        "## Introduction\nNot a title.\n",
        "```python\n# Code comment\n```\n",
    ],
)
def test_missing_real_title_cannot_use_section_or_code_heading(tmp_path, prefix):
    with pytest.raises(PublicationError, match="actual title"):
        render_paper(
            prefix + "\n## Abstract\nAbstract [@paperA].",
            CitationRegistry(sources(), BIB),
            [],
            "en",
            tmp_path,
        )


def test_math_code_and_escaped_table_pipes_preserve_cells(tmp_path):
    md = r"""# Mathematical table test
## Abstract
This technical fixture checks mathematical cell boundaries.
## Results
The reference supplies context [@paperA].

| Quantity $|x|$ | Expression | Text |
| --- | ---: | :---: |
| Norm | $\|x\|_2$ | `x|y` |
| Probability | $P(y|x)$ | left\|right |
| Conditional | \(x|y\) | value |
"""
    render_paper(md, CitationRegistry(sources(), BIB), [], "en", tmp_path)
    tex = (tmp_path / "paper.tex").read_text()
    assert r"$|x|$" in tex and r"$\|x\|_2$" in tex and "$P(y|x)$" in tex
    assert "left|right" in tex and "x|y" in tex
    assert tex.count(" & ") == 8


def test_long_table_keeps_original_label_number_and_repeated_header(tmp_path):
    md = "# Supplementary table test\n## Abstract\nA fixture.\n## Results\nEvidence [@paperA].\n"
    md += r"See Tables \ref{tab:1} and \ref{tab:2}." + "\n\n"
    md += "| Step | Value |\n| --- | --- |\n"
    md += "\n".join(f"| {i} | {i / 100} |" for i in range(18))
    md += "\n\n| Method | Result |\n| --- | --- |\n| Sample | 0.25 |\n"
    render_paper(md, CitationRegistry(sources(), BIB), [], "en", tmp_path)
    tex = (tmp_path / "paper.tex").read_text()
    assert tex.count(r"\label{tab:1}") == tex.count(r"\label{tab:2}") == 1
    assert tex.index(r"\label{tab:2}") < tex.index(r"\label{tab:1}")
    assert r"\setcounter{table}{0}" in tex and r"\setcounter{table}{1}" in tex
    assert r"\endfirsthead" in tex and r"\endhead" in tex


def test_publication_preserves_authored_supplement_table_labels(tmp_path):
    md = "# Supplement\n## Abstract\nA fixture.\n## Results\nEvidence [@paperA].\n\n"
    md += "Table S6a. Paired regret.\n\n| Method | Value |\n| --- | --- |\n| Huber | 0.3 |\n"
    render_paper(md, CitationRegistry(sources(), BIB), [], "en", tmp_path)
    tex = (tmp_path / "paper.tex").read_text()
    assert r"\renewcommand{\thetable}{S6a}" in tex
    assert r"\caption{Paired regret.}" in tex
    assert r"\label{tab:S6a}" in tex


def test_pdf_prose_anchors_can_span_a_full_float_page_without_losing_words():
    from researchpilot.tools.publication.service import _prose_anchor_across_float_pages

    prefix = "thedirectgeometrycontrastusesthehighercontaminationrate"
    suffix = "principalamplitudeandthresholdindependentpredictors"
    pages = ["Earlier prose. " + prefix, "Table S2a: " + "Measured values " * 200, suffix]
    assert _prose_anchor_across_float_pages(prefix + suffix, pages)
    assert not _prose_anchor_across_float_pages(prefix + "missingwords" + suffix, pages)
    assert not _prose_anchor_across_float_pages(prefix + suffix, [prefix, "Other prose", suffix])


def test_pdf_prose_anchors_allow_inserted_glyphs_but_not_missing_prose():
    from researchpilot.tools.publication.service import _prose_anchor_present

    anchor = "theprincipalestimatorsrepresentsquaredlossfitting"
    assert _prose_anchor_present(anchor, anchor.replace("lossfitting", "lossP2fitting"))
    assert not _prose_anchor_present(anchor, anchor.replace("squaredloss", "wrong"))


def test_actual_figure_manifest_alias_and_id_reach_renderer(tmp_path, monkeypatch):
    import researchclaw.facade as facade
    from researchclaw.agents.figure_agent.integrator import IntegratorAgent

    charts = tmp_path / "stage-14" / "charts"
    charts.mkdir(parents=True)
    (charts / "actual-output.png").touch()
    (charts / "unselected.png").touch()
    stage = tmp_path / "stage-22"
    stage.mkdir()
    manifest = IntegratorAgent(None)._build_manifest(
        [
            {
                "figure_id": "effect-estimate",
                "output_path": str(charts / "actual-output.png"),
                "title": "Measured effect",
                "caption": "An inspected effect estimate.",
                "section": "results",
            },
        ],
        charts,
    )
    write_json(charts / "figure_manifest.json", manifest)
    records = {
        "stage-20/review_ledger.json": {
            "verified": True,
            "manuscript_sha256": "identity",
            "source_registry_sha256": "identity",
        },
        "stage-13/selection_receipt.json": {
            "selected_project": "stage-13/run/_project",
            "project_hashes": {},
            "metrics": {},
            "execution_id": "execution",
        },
        "stage-13/run/_project/researchpilot-environment.json": {
            "python": "3.11.0",
            "packages": {"numpy": "2.1.3"},
        },
    }
    monkeypatch.setattr(
        facade,
        "_read_json",
        lambda path, default=None: records.get(
            path.relative_to(tmp_path).as_posix(), default or {}
        ),
    )
    monkeypatch.setattr(facade, "_hash", lambda path: "identity")
    monkeypatch.setattr(facade, "_measurements", lambda root: [])
    monkeypatch.setattr(facade, "selected_experiment", lambda root: {})
    selected = facade._publication_manifest(tmp_path, stage)["figures"]
    assert len(selected) == 1
    assert selected[0]["id"] == "effect-estimate"
    assert "charts/actual-output.png" in selected[0]["aliases"]
    figures = [
        {**item, "original_path": item["path"], "filename": "figure-01.png"} for item in selected
    ]
    md = "## Title\nActual manifest fixture\n## Abstract\nA technical fixture.\n## Results\n"
    md += r"Evidence [@paperA] accompanies Figure \ref{fig:effect-estimate}." + "\n\n"
    md += "![An inspected effect estimate.](charts/actual-output.png)\n"
    md += r"The manuscript also names this figure \ref{fig:study}." + "\n\n"
    md += "| Label | Image |\n| --- | --- |\n"
    md += "| `fig:study` | `charts/actual-output.png` |\n"
    render_paper(md, CitationRegistry(sources(), BIB), figures, "en", stage)
    assert r"\label{fig:study}" in (stage / "paper.tex").read_text()
    tex = (stage / "paper.tex").read_text()
    assert r"\label{fig:effect-estimate}" in tex
    assert "fig:actual-output" not in tex


@pytest.mark.parametrize(
    ("original", "altered"),
    [
        ("m>2", "m<2"),
        ("x+2", "x-2"),
        ("x≤2", "x≥2"),
        ("x=2", "x≠2"),
        ("value=-2", "value=2"),
        ("x²", "x2"),
        ("x₂", "x2"),
    ],
)
def test_source_quotation_preserves_mathematical_meaning(tmp_path, original, altered):
    records = sources()
    records[0]["abstract"] = f"The mathematical condition is {original} for every tested case."
    registry = CitationRegistry(records, BIB)
    registry.resolve("paperA")
    evidence = {
        "study_type": "literature",
        "claims": [{"id": "c", "text": "A source claim."}],
        "source_support": [
            {
                "claim_id": "c",
                "source_id": "paperA",
                "assessment": "supported",
                "available_text_scope": "abstract",
                "locator": records[0]["abstract"],
            }
        ],
    }
    assert PublicationService._evidence_check(evidence, registry, tmp_path)["status"] == "passed"
    evidence["source_support"][0]["locator"] = records[0]["abstract"].replace(original, altered)
    result = PublicationService._evidence_check(evidence, registry, tmp_path)
    assert result["status"] == "failed"
    assert "quotes text absent" in result["detail"]


def test_source_quotation_accepts_canonical_unicode_and_spacing(tmp_path):
    records = sources()
    records[0]["abstract"] = "The café measurement satisfies x>2 for all cases."
    registry = CitationRegistry(records, BIB)
    registry.resolve("paperA")
    evidence = {
        "study_type": "literature",
        "claims": [{"id": "c", "text": "A source claim."}],
        "source_support": [
            {
                "claim_id": "c",
                "source_id": "paperA",
                "assessment": "supported",
                "available_text_scope": "abstract",
                "locator": "The cafe\u0301\nmeasurement satisfies x >\t2\u00a0for all cases.",
            }
        ],
    }
    assert PublicationService._evidence_check(evidence, registry, tmp_path)["status"] == "passed"


def test_missing_selected_asset_and_uninspected_citation_fail(tmp_path):
    output = tmp_path / "render"
    output.mkdir()
    with pytest.raises(PublicationError, match="missing figure"):
        render_paper(manuscript(), CitationRegistry(sources(), BIB), [], "en", output)
    records = sources()
    records[0]["available_text_scope"] = "metadata_only"
    with pytest.raises(PublicationError, match="No abstract or full text"):
        CitationRegistry(records, BIB).normalize("[@paperA]")


def test_explicit_external_lock_preserves_executed_project_bytes(tmp_path):
    context = make_context(tmp_path)
    root = tmp_path / "candidate"
    root.mkdir()
    lock = tmp_path / "stage-22" / "requirements-reproduce.txt"
    lock.write_text("numpy==2.1.3\n")
    project = {
        "directory": "experiment",
        "entry_point": "main.py",
        "python_version": "3.11.0",
        "requirements": "requirements-reproduce.txt",
        "requirements_source": "stage-22/requirements-reproduce.txt",
    }
    inputs = {}
    original = digest(tmp_path / "experiment" / "main.py")
    result = PublicationService._copy_project(tmp_path, root, project, inputs)
    assert result["requirements"] == "requirements-reproduce.txt"
    assert (root / "code" / "requirements-reproduce.txt").read_text() == "numpy==2.1.3\n"
    assert digest(tmp_path / "experiment" / "main.py") == original
    assert "stage-22/requirements-reproduce.txt" in inputs
    assert Path(context["stage_dir"]).exists()


def test_metric_source_condition_and_review_are_not_inferred(tmp_path):
    context = make_context(tmp_path)
    shutil.copytree(tmp_path / "experiment", tmp_path / "code")
    data = tmp_path / "data"
    data.mkdir()
    write_json(data / "measurements-raw.json", {"metrics": {"error": 0.25}})
    evidence = json.loads((tmp_path / "evidence.json").read_text())
    registry = CitationRegistry(sources(), BIB)
    registry.normalize("[@paperA]")
    assert PublicationService._evidence_check(evidence, registry, tmp_path)["status"] == "passed"
    evidence["claims"][0]["condition"] = "different-condition"
    assert PublicationService._evidence_check(evidence, registry, tmp_path)["status"] == "failed"
    evidence["claims"][0]["condition"] = "fixed-grid"
    evidence["source_support"][0]["locator"] = "Invented statement absent from the source."
    assert PublicationService._evidence_check(evidence, registry, tmp_path)["status"] == "failed"
    evidence["source_support"][0]["locator"] = sources()[0]["abstract"]
    write_json(data / "measurements-raw.json", {"metrics": {"error": 0.5}})
    assert PublicationService._evidence_check(evidence, registry, tmp_path)["status"] == "failed"
    assert PublicationService._review_check({"passed": True})["status"] == "failed"
    write_json(data / "measurements-raw.json", {"metrics": {"error": 0.25}})
    code = tmp_path / "code" / "main.py"
    code.write_text("# replaced after execution\n")
    evidence["selection"]["project_hashes"]["main.py"] = digest(code)
    failed = PublicationService._evidence_check(evidence, registry, tmp_path)
    assert failed["status"] == "failed"
    assert "not bound to execution" in failed["detail"]
    assert Path(context["stage_dir"]).exists()


@pytest.fixture(params=["en", "zh"])
async def compiled(tmp_path, request):
    if os.environ.get("RUN_PUBLICATION_INTEGRATION") != "1":
        pytest.skip("Set RUN_PUBLICATION_INTEGRATION=1 for prepared Docker compiler integration")
    context = make_context(tmp_path, request.param)
    execution = GeneratedExecutionService(
        Settings(project_root=tmp_path, data_dir=tmp_path / "runs")
    )

    async def compile_document(payload):
        return await execution.compile_latex(payload, workspace=tmp_path, cancelled=lambda: False)

    publisher = PublicationService()
    result = await publisher.prepare(context, compile_document=compile_document)
    return context, publisher, result, compile_document


@pytest.mark.parametrize("language", ["en", "zh"])
async def test_real_upstream_title_math_table_and_supplementary_references(tmp_path, language):
    if os.environ.get("RUN_PUBLICATION_INTEGRATION") != "1":
        pytest.skip("Set RUN_PUBLICATION_INTEGRATION=1 for prepared Docker compiler integration")
    context = make_context(tmp_path, language)
    paper = tmp_path / "paper_revised.md"
    original = paper.read_text()
    title, rest = original.split("\n", 1)
    revised = "## Title\n\n" + title.removeprefix("# ") + "\n" + rest
    revised = revised.replace("## Abstract", "## **Abstract**").replace("## 摘要", "## **摘要**")
    revised = revised.replace("## 实验结果", "## Results")
    revised = revised.replace(
        "## Results\n",
        "## Results\n"
        + r"Tables \ref{tab:1} and \ref{tab:2} preserve the complete record."
        + "\n\n",
    )
    old_table = (
        "| Condition | Error |\n| --- | --- |\n| Fixed grid | 0.25 |"
        if language == "en"
        else "| 条件 | 误差 |\n| --- | --- |\n| 固定网格 | 0.25 |"
    )
    grid = "| Step | Value |\n| --- | --- |\n"
    grid += "\n".join(f"| {i} | {i / 100} |" for i in range(65))
    small = "\n\n| Quantity $|x|$ | Expression | Text |\n| --- | ---: | :---: |\n"
    small += r"| Norm | $\|x\|_2$ | `x|y` |" + "\n"
    small += r"| Probability | $P(y|x)$ | left\|right |"
    revised = revised.replace(old_table, grid + small)
    paper.write_text(revised, encoding="utf-8")
    execution = GeneratedExecutionService(
        Settings(project_root=tmp_path, data_dir=tmp_path / "runs")
    )

    async def compile_document(payload):
        return await execution.compile_latex(payload, workspace=tmp_path, cancelled=lambda: False)

    publisher = PublicationService()
    result = await publisher.prepare(context, compile_document=compile_document)
    candidate = result["publication_candidate"]
    assert all(check["status"] == "passed" for check in candidate["checks"]), candidate["checks"]
    verified = await publisher.verify({**context, "candidate": candidate})
    assert verified["publication_candidate"]["verified"], verified["checks"]
    pdf_text = subprocess.run(
        [
            "pdftotext",
            candidate["primary_pdf_path"]
            if Path(candidate["primary_pdf_path"]).is_absolute()
            else str(Path(candidate["root"]) / candidate["primary_pdf_path"]),
            "-",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "Tables 1 and 2" in pdf_text
    assert "64" in pdf_text and "0.64" in pdf_text
    assert pdf_text.count("Step") >= 2


async def test_real_bilingual_pdf_readonly_verify_and_clean_reproduction(compiled, tmp_path):
    context, publisher, result, _ = compiled
    candidate = result["publication_candidate"]
    assert candidate["verified"] is False
    assert all(item["status"] == "passed" for item in candidate["checks"]), candidate["checks"]
    before = {
        item["path"]: (digest(Path(item["path"])), Path(item["path"]).stat().st_mtime_ns)
        for item in candidate["files"]
    }
    verified = await publisher.verify({**context, "candidate": candidate})
    assert verified["publication_candidate"]["verified"], verified["checks"]
    assert verified["outputs"] == []
    assert before == {path: (digest(Path(path)), Path(path).stat().st_mtime_ns) for path in before}
    archive = tmp_path / "delivery.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        for item in candidate["files"]:
            bundle.write(item["path"], item["logical_path"])
    fresh = tmp_path / "independent"
    with zipfile.ZipFile(archive) as bundle:
        assert "paper.pdf" in bundle.namelist()
        assert not any(
            "process" in name or ".env" in name or name.endswith(".log")
            for name in bundle.namelist()
        )
        bundle.extractall(fresh)
    reproduced = subprocess.run(
        [sys.executable, "main.py"], cwd=fresh / "code", capture_output=True, check=False
    )
    assert reproduced.returncode == 0, reproduced.stderr
    assert json.loads((fresh / "code" / "reproduced.json").read_text()) == {"error": 0.25}
    assert json.loads((fresh / "manifest.json").read_text())["candidate_id"] == candidate["id"]


async def test_modified_source_pdf_missing_and_changed_receipt_cannot_verify(compiled):
    context, publisher, result, _ = compiled
    candidate = result["publication_candidate"]
    pdf = Path(candidate["root"]) / "paper.pdf"
    content = pdf.read_bytes()
    pdf.unlink()
    result = await publisher.verify({**context, "candidate": candidate})
    assert not result["publication_candidate"]["verified"]
    pdf.write_bytes(content)
    modified = copy.deepcopy(candidate)
    modified["document_digest"] = "f" * 64
    result = await publisher.verify({**context, "candidate": modified})
    assert not result["publication_candidate"]["verified"]
    source = Path(context["workspace"]) / "paper_revised.md"
    source.write_text(source.read_text() + "\nChanged scientific conclusion.")
    result = await publisher.verify({**context, "candidate": candidate})
    assert not result["publication_candidate"]["verified"]
    assert result["decision"]["restart_from"] == "paper_revision"


async def test_failed_recompile_never_reuses_old_candidate(compiled):
    context, publisher, result, _ = compiled
    prior = result["publication_candidate"]
    old_digest = digest(Path(prior["root"]) / "paper.pdf")

    async def broken_compiler(_):
        return {"returncode": 1, "pdf_path": str(Path(prior["root"]) / "paper.pdf")}

    with pytest.raises(PublicationError, match="compilation failed"):
        await publisher.prepare(context, compile_document=broken_compiler)
    assert digest(Path(prior["root"]) / "paper.pdf") == old_digest


async def test_real_invalid_tex_and_major_review_block_publication(compiled):
    context, publisher, result, compile_document = compiled
    quality_path = Path(context["workspace"]) / "quality.json"
    quality = json.loads(quality_path.read_text())
    quality["unresolved_issues"] = [{"id": "major1", "severity": "major", "status": "open"}]
    write_json(quality_path, quality)
    draft = await publisher.prepare(context, compile_document=compile_document)
    assert next(x for x in draft["checks"] if x["name"] == "review")["status"] == "failed"
    verified = await publisher.verify({**context, "candidate": draft["publication_candidate"]})
    assert not verified["publication_candidate"]["verified"]
    assert verified["decision"]["restart_from"] == "paper_revision"
    source = Path(context["workspace"]) / "paper_revised.md"
    source.write_text(source.read_text().replace(r"\frac{1}{n}", r"\frac{1"))
    with pytest.raises(PublicationError, match="compilation failed"):
        await publisher.prepare(context, compile_document=compile_document)
    assert Path(result["publication_candidate"]["root"], "paper.pdf").is_file()


def test_stale_same_title_pdf_prose_and_overflow_are_blocked():
    render = {
        "title": "Same title",
        "figure_ids": [],
        "prose_anchors": ["thisisthecurrentconclusionwhichmustappearinthecompiledpaper"],
    }
    text = "Same title\nReferences\n" + "Unrelated stale text. " * 10
    layout = PublicationService._layout_check("Good compiler log", text, "Pages: 2", render)
    assert layout["status"] == "failed"
    assert "prose anchors" in layout["detail"]
    render["prose_anchors"] = []
    layout = PublicationService._layout_check(
        r"Overfull \hbox (6.0pt too wide)",
        text,
        "Pages: 2",
        render,
    )
    assert layout["status"] == "failed"
    assert "overflow" in layout["detail"]
