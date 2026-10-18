from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "verify_deliverables.py"
_SPEC = importlib.util.spec_from_file_location("verify_deliverables", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_VERIFIER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_VERIFIER)


def test_deliverable_verifier_rejects_csv_missing_one_required_metric() -> None:
    csv_data = (
        b"seed,model,imputation,sample_fraction,missing_rate,accuracy,macro_f1\n"
        b"11,logistic_regression,median,1.0,0.0,0.9,0.88\n"
    )
    results = {
        "rows": [
            {
                "seed": 11,
                "model": "logistic_regression",
                "imputation": "median",
                "sample_fraction": 1.0,
                "missing_rate": 0.0,
                "accuracy": 0.9,
                "balanced_accuracy": 0.9,
                "macro_f1": 0.88,
            }
        ]
    }
    errors: list[str] = []

    row_count = _VERIFIER._check_csv_against_json(csv_data, results, "summary.csv", errors)

    assert row_count == 1
    assert errors == ["summary.csv: missing classification metric columns: balanced_accuracy"]


def test_deliverable_verifier_rejects_empty_metric_cells() -> None:
    csv_data = (
        b"seed,model,imputation,sample_fraction,missing_rate,accuracy,balanced_accuracy,macro_f1\n"
        b"11,logistic_regression,median,1.0,0.0,0.9,,0.88\n"
    )
    results = {
        "rows": [
            {
                "seed": 11,
                "model": "logistic_regression",
                "imputation": "median",
                "sample_fraction": 1.0,
                "missing_rate": 0.0,
                "accuracy": 0.9,
                "balanced_accuracy": 0.9,
                "macro_f1": 0.88,
            }
        ]
    }
    errors: list[str] = []

    row_count = _VERIFIER._check_csv_against_json(csv_data, results, "summary.csv", errors)

    assert row_count == 1
    assert errors == ["summary.csv: row 2 is missing balanced_accuracy"]


# Real PDFs, with extractable English and Chinese text, exercise the independent client.


@pytest.fixture(scope="module", params=["en", "zh"])
def publication_files(request, tmp_path_factory):
    if not shutil.which("xelatex"):
        pytest.skip("xelatex is required for bilingual PDF fixtures")
    language = request.param
    work = tmp_path_factory.mktemp(f"pdf-{language}")
    labels = (
        [
            "Abstract",
            "Introduction",
            "Related Work",
            "Methods",
            "Results",
            "Discussion",
            "Limitations",
            "Conclusion",
        ]
        if language == "en"
        else ["摘要", "引言", "相关工作", "方法", "结果", "讨论", "局限性", "结论"]
    )
    paragraphs = (
        [
            f"The {label.lower()} section describes a reproducible "
            "quadratic optimization experiment "
            "with measured loss and controlled gradient noise. This distinct argument connects the "
            "observed convergence to the stated research question."
            for label in labels
        ]
        if language == "en"
        else [
            f"{label}部分介绍一个可复现的二次优化实验，使用真实测量的损失和受控梯度噪声。"
            "本段分析观测到的收敛行为与预先定义的研究问题之间的关系，并说明实验条件和限制。"
            for label in labels
        ]
    )
    citation = r" \cite{reference}."
    markdown = "# Quadratic optimization\n\n" + "\n\n".join(
        f"## {label}\n\n{paragraph}{citation if index == 1 else ''}"
        for index, (label, paragraph) in enumerate(zip(labels, paragraphs, strict=True))
    )
    tex = (
        (r"\documentclass{ctexart}" if language == "zh" else r"\documentclass{article}")
        + "\n"
        + r"\begin{document}"
        + "\n"
    )
    tex += "\n".join(
        rf"\section{{{label}}}" + "\n" + paragraph + (citation if index == 1 else "")
        for index, (label, paragraph) in enumerate(zip(labels, paragraphs, strict=True))
    )
    tex += (
        r"\begin{thebibliography}{9}\bibitem{reference}"
        " A. Researcher. Quadratic convergence study. Journal, 2020. "
        r"\end{thebibliography}\end{document}"
    )
    (work / "paper.tex").write_text(tex)
    for _ in range(2):
        compiled = subprocess.run(
            [
                "xelatex",
                "-no-shell-escape",
                "-interaction=nonstopmode",
                "-halt-on-error",
                "paper.tex",
            ],
            cwd=work,
            capture_output=True,
            timeout=40,
        )
        assert compiled.returncode == 0, compiled.stdout.decode(errors="replace")[-2000:]
    raw = {"metrics": {"objective_loss": 0.125}}
    evidence = {
        "measurements": [
            {
                "id": "m1",
                "metric": "objective_loss",
                "value": 0.125,
                "unit": "loss",
                "condition": "quadratic",
                "execution_id": "experiment-execution",
                "source": {
                    "path": "data/measurements-raw.json",
                    "pointer": "/metrics/objective_loss",
                },
            }
        ],
        "claims": [
            {"id": "c1", "text": "The observed objective loss was 0.125.", "evidence_ids": ["m1"]}
        ],
    }
    files = {
        "paper.pdf": (work / "paper.pdf").read_bytes(),
        "paper-source/manuscript.md": markdown.encode(),
        "paper-source/paper.tex": tex.encode(),
        "paper-source/references.bib": b"@article{reference,title={Quadratic convergence study},"
        b"author={Researcher, A.},year={2020},doi={10.1/example}}",
        "paper-source/source-registry.json": json.dumps(
            {
                "sources": [
                    {
                        "key": "reference",
                        "title": "Quadratic convergence study",
                        "doi": "10.1/example",
                        "verification_status": "metadata_verified",
                        "available_text_scope": "abstract",
                        "abstract": (
                            "Quadratic convergence bounds depend on controlled gradient noise."
                        ),
                    }
                ]
            }
        ).encode(),
        "code/main.py": b"import json\nprint(json.dumps({'objective_loss': 0.125}))\n",
        "code/requirements.txt": b"# Python standard library only\n",
        "data/measurements-raw.json": json.dumps(raw).encode(),
        "data/evidence.json": json.dumps(evidence).encode(),
        "figures/convergence.svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="100" '
        b'height="100"><path d="M0 0L100 100"/></svg>',
        "README.md": b"# Reproduction\nUse Python 3.12. Change directory to code and run "
        b"python main.py. Install requirements.txt if necessary. The reported "
        b"objective_loss is deterministic and should be 0.125.\n",
    }
    project_hashes = {
        name.removeprefix("code/"): hashlib.sha256(data).hexdigest()
        for name, data in files.items()
        if name.startswith("code/")
    }
    evidence["selection"] = {
        "execution_id": "experiment-execution",
        "project_hashes": project_hashes,
    }
    evidence["source_support"] = [
        {
            "claim_id": "c1",
            "source_id": "reference",
            "assessment": "supported",
            "locator": "Quadratic convergence bounds depend on controlled gradient noise.",
            "available_text_scope": "abstract",
        }
    ]
    evidence["execution_receipts"] = [
        {
            "execution_id": "experiment-execution",
            "selected": True,
            "receipt": {
                "returncode": 0,
                "provenance": {
                    "runtime": "docker",
                    "network": "none",
                    "input_sha256": project_hashes,
                    "output_sha256": {},
                },
            },
        }
    ]
    files["data/evidence.json"] = json.dumps(evidence).encode()
    return language, files


def _write_current_fixture(directory, files, *, language="en", manifest_updates=None):
    manifest = {
        "schema_version": 1,
        "candidate_id": "current-candidate",
        "run_id": "run123",
        "revision": 2,
        "execution_id": "export-execution",
        "files": [],
        "provenance": {
            "template": "fixture-v1",
            "compiler": {
                "runtime": "docker",
                "network": "none",
            },
        },
        "quality": {
            "checks": [{"name": "publication", "status": "passed"}],
            "unresolved_issues": [],
        },
        "quality_profile": {"language": language},
        "reproduction": {
            "directory": "code",
            "entry_point": "main.py",
            "requirements": "requirements.txt",
            "command": ["python", "main.py"],
        },
    }
    manifest["files"] = [
        {
            "logical_path": name,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
            "role": "deliverable",
        }
        for name, data in files.items()
    ]
    manifest.update(manifest_updates or {})
    binding = {
        "inputs": manifest.get("inputs"),
        "template": manifest.get("provenance", {}).get("template"),
        "paper_tex": hashlib.sha256(files.get("paper-source/paper.tex", b"")).hexdigest(),
        "bibliography": hashlib.sha256(files.get("paper-source/references.bib", b"")).hexdigest(),
        "source_registry": hashlib.sha256(
            files.get("paper-source/source-registry.json", b"")
        ).hexdigest(),
        "render": manifest.get("render"),
        "profile": manifest.get("quality_profile"),
    }
    manifest["document_digest"] = hashlib.sha256(
        json.dumps(
            binding,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()

    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("manifest.json", json.dumps(manifest))
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "bundle.zip").write_bytes(stream.getvalue())
    delivery = {
        "status": "ready",
        "candidate_id": "current-candidate",
        "primary_pdf": {
            "state": "valid",
            "sha256": hashlib.sha256(files.get("paper.pdf", b"")).hexdigest(),
        },
    }
    snapshot = {
        "id": "run123",
        "status": "completed",
        "topic": "Quadratic optimization",
        "workflow_version": "autoresearchclaw-23-v1",
        "active_revision": 2,
        "actual_models": ["actual-test-provider-model"],
        "deliverables": delivery,
        "stages": [
            {"key": f"stage-{i}", "status": "completed", "report": {"summary": "Stage completed"}}
            for i in range(23)
        ],
    }
    (directory / "run.json").write_text(json.dumps(snapshot))


def test_current_package_checks_bilingual_pdf_and_generic_loss(tmp_path, publication_files):
    language, files = publication_files
    _write_current_fixture(tmp_path, files, language=language)
    errors, warnings, summary = _VERIFIER.verify(tmp_path)
    assert errors == []
    assert summary["measurements"] == 1
    assert summary["pdf"] == "inspected"
    assert summary["pdf_source_text_coverage"] >= 0.85
    assert any("independent reproduction" in warning for warning in warnings)


@pytest.mark.parametrize(
    "corruption, expected",
    [
        ("no_pdf", "final paper.pdf is missing"),
        ("stale_revision", "manifest is stale"),
        ("wrong_source", "does not match the current manuscript source"),
        ("citation", "unresolved manuscript citation keys"),
        ("measurement", "evidence disagrees with raw results"),
        ("missing_code", "reproduction entry point is missing"),
        ("clutter", "internal/history clutter"),
        ("unsafe_path", "unsafe path"),
        ("fake_pdf", "failed structural/text extraction"),
        ("wrong_code", "selected experiment bytes do not match"),
        ("missing_receipt", "no successful isolated execution receipt"),
        ("uninspected_source", "no inspected source text"),
        ("claim_value", "value differs from measured evidence"),
        ("stale_tex", "LaTeX source text does not match"),
    ],
)
def test_current_package_rejects_green_manifest_with_corrupt_content(
    tmp_path,
    publication_files,
    corruption,
    expected,
):
    language, original = publication_files
    files = dict(original)
    updates = {}
    if corruption == "no_pdf":
        del files["paper.pdf"]
    elif corruption == "stale_revision":
        updates["revision"] = 1
    elif corruption == "wrong_source":
        source = files["paper-source/manuscript.md"].decode()
        source = source.replace(
            "reproducible quadratic optimization experiment",
            "unrelated molecular analysis with invented experimental conditions",
        )
        source = source.replace("一个可复现的二次优化实验", "完全不同的生物分子研究和其他实验条件")
        files["paper-source/manuscript.md"] = source.encode()
    elif corruption == "citation":
        files["paper-source/paper.tex"] += b"\n\\cite{missing_reference}"
    elif corruption == "measurement":
        files["data/measurements-raw.json"] = b'{"metrics":{"objective_loss":9.5}}'
    elif corruption == "missing_code":
        del files["code/main.py"]
    elif corruption == "clutter":
        files["history/writer-prompts.json"] = b"{}"
    elif corruption == "unsafe_path":
        files["../outside.txt"] = b"bad path"
    elif corruption == "fake_pdf":
        files["paper.pdf"] = b"%PDF-1.4\nnot a PDF\n%%EOF"
    elif corruption == "wrong_code":
        files["code/main.py"] = b"print('unrelated replacement project')\n"
    elif corruption == "missing_receipt":
        evidence = json.loads(files["data/evidence.json"])
        evidence["execution_receipts"] = []
        files["data/evidence.json"] = json.dumps(evidence).encode()
    elif corruption == "uninspected_source":
        registry = json.loads(files["paper-source/source-registry.json"])
        registry["sources"][0]["available_text_scope"] = "metadata_only"
        files["paper-source/source-registry.json"] = json.dumps(registry).encode()
    elif corruption == "claim_value":
        evidence = json.loads(files["data/evidence.json"])
        evidence["claims"][0]["value"] = 9.75
        files["data/evidence.json"] = json.dumps(evidence).encode()
    elif corruption == "stale_tex":
        tex = files["paper-source/paper.tex"].decode()
        tex = tex.replace(
            "reproducible quadratic optimization experiment",
            "entirely unrelated study of incompatible experimental conditions",
        )
        tex = tex.replace("一个可复现的二次优化实验", "完全不同的生物分子研究和其他实验条件")
        files["paper-source/paper.tex"] = tex.encode()
    _write_current_fixture(tmp_path, files, language=language, manifest_updates=updates)
    errors, _, _ = _VERIFIER.verify(tmp_path)
    assert any(expected in error for error in errors), errors


def test_full_paper_gate_counts_prose_without_tables_or_references(tmp_path, publication_files):
    language, original = publication_files
    files = dict(original)
    files["paper-source/manuscript.md"] += (
        "\n\n| metric | value |\n"
        + "| repeated number | 1234 |\n" * 5000
        + "\n## References\n"
        + "Reference word " * 6000
    ).encode()
    _write_current_fixture(tmp_path, files, language=language)
    errors, _, summary = _VERIFIER.verify(tmp_path, full_paper=True)
    assert any("below declared profile" in error for error in errors)
    assert summary["body_words"] < 1000
    assert summary["body_characters"] < 1000


def test_declared_short_profile_is_explicit_and_padding_is_rejected(tmp_path, publication_files):
    language, original = publication_files
    files = dict(original)
    paragraph = (
        _VERIFIER._prose(files["paper-source/manuscript.md"].decode()).strip().split("\n\n")[0]
    )
    files["paper-source/manuscript.md"] += ("\n\n" + paragraph + "\n\n" + paragraph).encode()
    _write_current_fixture(
        tmp_path,
        files,
        language=language,
        manifest_updates={
            "quality_profile": {
                "language": language,
                "minimum_body_words": 10,
                "minimum_body_characters": 10,
            },
        },
    )
    errors, _, _ = _VERIFIER.verify(tmp_path)
    assert any("padding" in error for error in errors)


@pytest.mark.parametrize(
    "corruption, expected",
    [
        ("invented_excerpt", "quotation is absent"),
        ("invented_explicit_excerpt", "quotation is absent"),
        ("missing_abstract", "quotation is absent"),
        ("scope_escalation", "differs from the inspected text scope"),
        ("missing_full_text", "quotation is absent"),
        ("short_locator", "quotation is absent"),
        ("duplicate_selected_receipt", "exactly one isolated experiment"),
        ("wrong_receipt_identity", "differs from the measured experiment identity"),
        ("rewritten_project_hashes", "not bound to the execution receipt"),
        ("uncontrolled_compiler", "compiler lacks controlled offline runtime provenance"),
    ],
)
def test_independent_verifier_rechecks_quoted_sources_and_execution_provenance(
    tmp_path,
    publication_files,
    corruption,
    expected,
):
    language, original = publication_files
    files = dict(original)
    evidence = json.loads(files["data/evidence.json"])
    registry = json.loads(files["paper-source/source-registry.json"])
    support, source = evidence["source_support"][0], registry["sources"][0]
    if corruption == "invented_excerpt":
        support["locator"] = "This entirely fabricated quotation never appeared in the cited study."
    elif corruption == "invented_explicit_excerpt":
        support["quoted_excerpt"] = "An invented quotation overriding a valid archived locator."
    elif corruption == "missing_abstract":
        del source["abstract"]
    elif corruption == "scope_escalation":
        # A matching excerpt in an uninspected field must not permit broader scope.
        source["full_text"] = source["abstract"]
        support["available_text_scope"] = "full_text"
    elif corruption == "missing_full_text":
        source["available_text_scope"] = "full_text"
        support["available_text_scope"] = "full_text"
    elif corruption == "short_locator":
        support["locator"] = "noise"
    elif corruption == "duplicate_selected_receipt":
        evidence["execution_receipts"].append(dict(evidence["execution_receipts"][0]))
    elif corruption == "wrong_receipt_identity":
        evidence["execution_receipts"][0]["execution_id"] = "another-experiment"
    elif corruption == "rewritten_project_hashes":
        files["code/main.py"] = b"print('changed code with rewritten selection hash')\n"
        evidence["selection"]["project_hashes"]["main.py"] = hashlib.sha256(
            files["code/main.py"]
        ).hexdigest()
    files["data/evidence.json"] = json.dumps(evidence).encode()
    files["paper-source/source-registry.json"] = json.dumps(registry).encode()
    # Rebuild all manifest hashes/digests and keep its passed status. The independent
    # reader must still reject fabricated source or execution evidence in actual bytes.
    updates = (
        {
            "provenance": {
                "template": "fixture-v1",
                "compiler": {
                    "runtime": "host",
                    "network": "none",
                },
            }
        }
        if corruption == "uncontrolled_compiler"
        else None
    )
    _write_current_fixture(tmp_path, files, language=language, manifest_updates=updates)
    errors, _, _ = _VERIFIER.verify(tmp_path)
    assert any(expected in error for error in errors), errors


@pytest.mark.parametrize("scope", ["abstract", "full_text"])
def test_independent_verifier_accepts_archived_literal_quote_with_layout_normalization(
    tmp_path,
    publication_files,
    scope,
):
    language, original = publication_files
    files = dict(original)
    evidence = json.loads(files["data/evidence.json"])
    registry = json.loads(files["paper-source/source-registry.json"])
    text = (
        "Quadratic convergence BOUNDS depend on controlled gradient noise."
        if language == "en"
        else "受控梯度噪声条件下，二次优化问题的收敛界与实验设置有关。"
    )
    source = registry["sources"][0]
    source["available_text_scope"] = scope
    source[scope] = text
    support = evidence["source_support"][0]
    support["available_text_scope"] = scope
    support["locator"] = "Abstract paragraph 1" if scope == "abstract" else "Section 2 paragraph 1"
    support["quoted_excerpt"] = text.lower().replace(" ", "\n  ").replace("，", "，\n")
    files["data/evidence.json"] = json.dumps(evidence).encode()
    files["paper-source/source-registry.json"] = json.dumps(registry).encode()
    _write_current_fixture(tmp_path, files, language=language)
    errors, _, _ = _VERIFIER.verify(tmp_path)
    assert errors == []


@pytest.mark.parametrize(
    "source_expression, invented_expression",
    [
        ("m > 2", "m < 2"),
        ("x + 1", "x - 1"),
        ("m ≤ 2", "m ≥ 2"),
        ("x = 2", "x ≠ 2"),
        ("m = -2", "m = 2"),
        ("x² = 4", "x2 = 4"),
        ("x₂ = 4", "x2 = 4"),
    ],
)
def test_independent_quote_matching_preserves_mathematical_meaning(
    publication_files,
    source_expression,
    invented_expression,
):
    _language, original = publication_files
    files = dict(original)
    registry = json.loads(files["paper-source/source-registry.json"])
    evidence = json.loads(files["data/evidence.json"])
    registry["sources"][0]["abstract"] = f"The convergence guarantee requires {source_expression}."
    evidence["source_support"][0]["quoted_excerpt"] = (
        f"The convergence guarantee requires {invented_expression}."
    )
    files["paper-source/source-registry.json"] = json.dumps(registry).encode()
    files["data/evidence.json"] = json.dumps(evidence).encode()
    errors = []
    _VERIFIER._check_generic_measurements(files, errors, {})
    assert any("quotation is absent" in error for error in errors), errors


def test_independent_quote_matching_accepts_canonical_unicode_and_extracted_spacing(
    publication_files,
):
    _language, original = publication_files
    files = dict(original)
    registry = json.loads(files["paper-source/source-registry.json"])
    evidence = json.loads(files["data/evidence.json"])
    registry["sources"][0]["abstract"] = (
        "The résumé of the convergence proof requires m > 2 and x² = 4."
    )
    evidence["source_support"][0]["quoted_excerpt"] = (
        "The re\u0301sume\u0301 of the convergence\nproof requires\u00a0m\t>\t2 and x² = 4."
    )
    files["paper-source/source-registry.json"] = json.dumps(registry).encode()
    files["data/evidence.json"] = json.dumps(evidence).encode()
    errors = []
    _VERIFIER._check_generic_measurements(files, errors, {})
    assert errors == []
