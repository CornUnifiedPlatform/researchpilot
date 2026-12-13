"""Executed figures require exact selected provenance and affirmative scientific review."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from PIL import Image
from researchclaw.experiment.evidence import file_sha256
from researchclaw.experiment.executed_figures import review_executed_figures
from researchclaw.experiment.selection import reviewed_figures


def _experiment(root, *, declared=True):
    project = root / "stage-12/runs/sandbox/_project"
    project.mkdir(parents=True)
    (project / "main.py").write_text("from plots import render\nrender()\n")
    (project / "plots.py").write_text(
        "# complete plotting module\n"
        + "# retained source\n" * 400
        + "def render():\n    return 'SOURCE_TAIL_REQUIRED'\n"
    )
    figures = project / "artifacts/figures"
    figures.mkdir(parents=True)
    Image.new("RGB", (32, 32), (30, 60, 150)).save(figures / "error.png")
    Image.new("RGB", (32, 32), (150, 60, 30)).save(figures / "profile.png")
    (project / "artifacts/report.md").write_text(
        "![Preserved error title](figures/error.png)\n"
        "![Preserved profile title](figures/profile.png)\n"
    )
    payload = {
        "metric_records": [
            {"seed": seed, "method": "OLS", "rmse": seed + 0.25} for seed in range(30)
        ],
        "analyses": {"mean": 14.75, "audit_scale_behavior": {"mean": 0.75}},
        "report_artifact": "report.md",
        "generated_figures": [
            "figures/error.png",
            {
                "path": "figures/profile.png",
                "title": "Declared profile",
                "caption": "Original caption.",
            },
        ]
        if declared
        else [],
    }
    (project / "artifacts/results.json").write_text(json.dumps(payload))
    hashes = {
        path.relative_to(project).as_posix(): file_sha256(path)
        for path in project.rglob("*")
        if path.is_file()
    }
    execution = project.parent / "execution-001.json"
    execution.write_text(
        json.dumps(
            {
                "returncode": 0,
                "metrics": {"rmse": 14.75},
                "provenance": {
                    "runtime": "docker",
                    "network": "none",
                    "input_sha256": {
                        key: value for key, value in hashes.items() if key.endswith(".py")
                    },
                    "output_sha256": {
                        key: value for key, value in hashes.items() if not key.endswith(".py")
                    },
                },
            }
        )
    )
    selection = root / "stage-12/selection_receipt.json"
    selection.write_text(
        json.dumps(
            {
                "execution_id": "executed-experiment",
                "metrics": {"rmse": 14.75},
                "selected_project": project.relative_to(root).as_posix(),
                "project_hashes": hashes,
                "execution_receipt": execution.relative_to(root).as_posix(),
                "execution_receipt_sha256": file_sha256(execution),
            }
        )
    )
    stage = root / "stage-14"
    stage.mkdir()
    return project, stage, selection, execution


class Reviewer:
    def __init__(self, change=None):
        self.inputs = []
        self.change = change

    def chat(self, messages, **kwargs):
        request = json.loads(messages[0]["content"])
        self.inputs.append(request)
        assert "Image pixels are NOT supplied" in kwargs["system"]
        response = {
            "execution_id": request["execution_id"],
            "visual_inspection": False,
            "reviews": [
                {
                    "figure_id": figure["figure_id"],
                    "passed": True,
                    "numerical_provenance_checked": True,
                    "condition_identity_checked": True,
                    "caption_supported": True,
                    "rationale": "The code uses the declared results.",
                    "caption": figure["caption"] or "Error over all thirty independent seeds.",
                    "data_pointers": ["/metric_records/29/rmse"],
                    "code_references": [{"path": "plots.py", "start_line": 402, "end_line": 403}],
                    "issues": [],
                }
                for figure in request["figures"]
            ],
        }
        if self.change:
            self.change(response)
        return SimpleNamespace(content=json.dumps(response))


def _empty_manifest(stage):
    return json.loads((stage / "charts/figure_manifest.json").read_text()) == []


def test_reviewed_execution_figures_preserve_bytes_captions_and_full_evidence(tmp_path):
    project, stage, _, _ = _experiment(tmp_path)
    # An unselected image must never be introduced by a filesystem scan.
    Image.new("RGB", (32, 32)).save(project / "artifacts/figures/unselected.png")
    reviewer = Reviewer()

    result = review_executed_figures(tmp_path, stage, reviewer)

    assert len(reviewer.inputs) == 1
    request = reviewer.inputs[0]
    assert request["structured_results"]["metric_records"]["record_count"] == 30
    assert request["structured_results"]["metric_records"]["format"] == "condition-summary-v1"
    assert "SOURCE_TAIL_REQUIRED" in request["source_files"][1]["source"]
    assert len(request["source_files"][1]["source"]) > 3000
    manifest = result["manifest"]
    assert reviewed_figures(tmp_path) == manifest
    assert [figure["title"] for figure in manifest] == ["Preserved error title", "Declared profile"]
    assert manifest[1]["caption"] == "Original caption."
    assert manifest[0]["caption"] == "Error over all thirty independent seeds."
    for figure in manifest:
        assert figure["review_passed"] is True and figure["visual_inspection"] is False
        assert (stage / figure["file_path"]).read_bytes() == (
            project / figure["project_path"]
        ).read_bytes()
        assert figure["sha256"] == file_sha256(project / figure["project_path"])
        assert figure["execution_id"] == "executed-experiment"
        assert figure["data_sources"][0]["pointer"] == "/metric_records/29/rmse"
        assert len(figure["data_sources"][0]["sha256"]) == 64
        assert figure["source_files"][1]["path"] == "plots.py"
    assert not any("unselected" in item for item in result["artifacts"])


@pytest.mark.parametrize("alteration", ["forged_hash", "missing_file", "unbound_output"])
def test_unverified_selected_figure_cannot_reach_model_or_manifest(tmp_path, alteration):
    project, stage, selection, execution = _experiment(tmp_path)
    figure = project / "artifacts/figures/error.png"
    if alteration == "missing_file":
        figure.unlink()
    elif alteration == "forged_hash":
        receipt = json.loads(selection.read_text())
        figure.write_bytes(b"forged bytes")
        receipt["project_hashes"]["artifacts/figures/error.png"] = file_sha256(figure)
        selection.write_text(json.dumps(receipt))
    else:
        result = json.loads(execution.read_text())
        del result["provenance"]["output_sha256"]["artifacts/figures/error.png"]
        execution.write_text(json.dumps(result))
        receipt = json.loads(selection.read_text())
        receipt["execution_receipt_sha256"] = file_sha256(execution)
        selection.write_text(json.dumps(receipt))
    reviewer = Reviewer()

    with pytest.raises((ValueError, FileNotFoundError)):
        review_executed_figures(tmp_path, stage, reviewer)

    assert reviewer.inputs == [] and _empty_manifest(stage)


@pytest.mark.parametrize(
    "change",
    [
        lambda response: response["reviews"][0].update(passed=False),
        lambda response: response["reviews"][0].update(
            issues=[{"severity": "critical", "message": "Wrong metric"}]
        ),
        lambda response: response["reviews"][0].update(numerical_provenance_checked=False),
        lambda response: response["reviews"].pop(),
        lambda response: response.update(visual_inspection=True),
        lambda response: response["reviews"][0].update(data_pointers=["/metric_records/99/rmse"]),
        lambda response: response["reviews"][0].update(data_pointers=["/result_artifact/sha256"]),
        lambda response: response["reviews"][0].update(
            code_references=[{"path": "old.py", "start_line": 1, "end_line": 2}]
        ),
        lambda response: response["reviews"][1].update(caption=""),
    ],
)
def test_rejected_or_incomplete_review_leaves_no_accepted_figures(tmp_path, change):
    _, stage, _, _ = _experiment(tmp_path)

    with pytest.raises(ValueError):
        review_executed_figures(tmp_path, stage, Reviewer(change))

    assert _empty_manifest(stage)
    assert not list((stage / "charts").glob("*.png"))
    assert (stage / "charts/executed_figure_review_response.json").is_file()


def test_figure_mutation_while_model_reviews_is_rejected(tmp_path):
    project, stage, _, _ = _experiment(tmp_path)

    def mutate(response):
        (project / "artifacts/figures/error.png").write_bytes(b"changed during review")

    with pytest.raises(ValueError, match="changed during review"):
        review_executed_figures(tmp_path, stage, Reviewer(mutate))

    assert _empty_manifest(stage)


def test_publication_metadata_correction_preserves_original_figure_and_title(tmp_path):
    project, stage, _, _ = _experiment(tmp_path)

    def correct(response):
        response["reviews"][1].update(
            title="Absolute prediction error",
            caption="Absolute RMSE, not baseline-subtracted damage.",
            rationale="Source working label corrected to match the plotted absolute error.",
            issues=[{"severity": "warning", "message": "Working title corrected."}],
        )

    result = review_executed_figures(tmp_path, stage, Reviewer(correct))
    figure = result["manifest"][1]
    assert figure["title"] == "Absolute prediction error"
    assert figure["source_title"] == "Declared profile"
    assert figure["source_caption"] == "Original caption."
    assert figure["caption"] == "Absolute RMSE, not baseline-subtracted damage."
    assert (stage / figure["file_path"]).read_bytes() == (
        project / "artifacts/figures/profile.png"
    ).read_bytes()


def test_omitted_audit_namespace_is_recorded_without_changing_saved_reply(tmp_path):
    _, stage, _, _ = _experiment(tmp_path)

    def alias(response):
        response["reviews"][1]["data_pointers"] = ["/analyses/scale_behavior/mean"]

    result = review_executed_figures(tmp_path, stage, Reviewer(alias))
    figure = result["manifest"][1]
    assert figure["data_sources"][0]["pointer"] == "/analyses/audit_scale_behavior/mean"
    assert figure["review"]["data_pointers"] == ["/analyses/scale_behavior/mean"]
    assert figure["data_pointer_corrections"] == {
        "/analyses/scale_behavior/mean": "/analyses/audit_scale_behavior/mean"
    }


def test_identical_review_input_reuses_reply_but_revalidates_rejection(tmp_path):
    _, stage, _, _ = _experiment(tmp_path)
    reviewer = Reviewer(lambda response: response["reviews"][0].update(passed=False))
    with pytest.raises(ValueError, match="rejected"):
        review_executed_figures(tmp_path, stage, reviewer)
    charts = stage / "charts"
    for name in ("executed_figure_review_input.json", "executed_figure_review_response.json"):
        (charts / ("recovered-" + name)).write_bytes((charts / name).read_bytes())
    with pytest.raises(ValueError, match="rejected"):
        review_executed_figures(tmp_path, stage, reviewer)
    assert len(reviewer.inputs) == 1
    # Changed scientific context requires a new review.
    with pytest.raises(ValueError, match="rejected"):
        review_executed_figures(tmp_path, stage, reviewer, topic="Changed question")
    assert len(reviewer.inputs) == 2


def test_no_declared_figures_does_not_approve_undeclared_images(tmp_path):
    _, stage, _, _ = _experiment(tmp_path, declared=False)
    reviewer = Reviewer()

    result = review_executed_figures(tmp_path, stage, reviewer)

    assert result["manifest"] == [] and reviewer.inputs == []
    assert _empty_manifest(stage)


def test_declared_figures_cannot_skip_review_without_model(tmp_path):
    _, stage, _, _ = _experiment(tmp_path)

    with pytest.raises(ValueError, match="require scientific model review"):
        review_executed_figures(tmp_path, stage, None)

    assert _empty_manifest(stage)
