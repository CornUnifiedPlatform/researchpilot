"""Counts and boolean audit facts retain exact sources without posing as measurements."""
import json

import pytest
from researchclaw.experiment.evidence import file_sha256
from researchclaw.experiment.publication_evidence import (
    bind_review_facts,
    manuscript_statistics,
    value_digest,
)

from researchpilot.config import Settings
from researchpilot.storage import SQLiteStore
from researchpilot.tools.publication.service import PublicationService
from test_measurement_source_cache import _inputs
from test_workflow_v2 import begin, new_run, repair_result, through


def test_boolean_fact_resolves_exact_source_and_preserves_original_id(tmp_path):
    path = tmp_path / "results.json"
    path.write_text('{"analyses":{"equal":false,"count":30}}')
    checks = [{"evidence_ids": ["m/analyses/equal", "m/analyses/count"], "supported": True}]
    records = bind_review_facts(tmp_path, checks, set(), {"selected_project": "project"},
                                {"path": "results.json"})
    assert checks[0]["original_evidence_ids"] == ["m/analyses/equal", "m/analyses/count"]
    assert len(records) == 2 and all(r["type"] == "artifact_fact" for r in records)
    assert records[0]["value_sha256"] == value_digest(False)
    checks = [{"evidence_ids": ["m/analyses/invented"]}]
    with pytest.raises(KeyError):
        bind_review_facts(tmp_path, checks, set(), {"selected_project": "project"},
                          {"path": "results.json"})


def test_packaged_fact_is_checked_against_original_boolean(tmp_path):
    evidence, registry, _ = _inputs(tmp_path, "json")
    path = tmp_path / "data/facts.json"
    path.write_text('{"completed":true}')
    record = {"id": "fact", "type": "artifact_fact", "source": {
        "path": "data/facts.json", "sha256": file_sha256(path), "pointer": "/completed",
    }, "value_sha256": value_digest(True)}
    evidence.setdefault("records", []).append(record)
    evidence["claims"].append({"id": "completion", "evidence_ids": ["fact"]})
    assert PublicationService._evidence_check(evidence, registry, tmp_path)["status"] == "passed"
    record["value_sha256"] = value_digest(False)
    assert PublicationService._evidence_check(evidence, registry, tmp_path)["status"] == "failed"


def test_artifact_ids_and_review_payload_alias_resolve_real_sources(tmp_path):
    (tmp_path / "project").mkdir()
    code = tmp_path / "project/analysis.py"
    code.write_text("refit(); persist(); evaluate()")
    (tmp_path / "stage-20").mkdir()
    (tmp_path / "stage-20/manuscript-statistics.json").write_text('{"policy":"Prose only"}')
    checks = [{"evidence_ids": ["r:code/analysis.py"]},
              {"evidence_path": "current_statistics#/policy"}]
    records = bind_review_facts(tmp_path, checks, set(), {"selected_project": "project"}, {})
    assert records[0]["source"]["sha256"] == file_sha256(code)
    assert records[1]["value_sha256"] == value_digest("Prose only")
    assert checks[1]["evidence_ids"] == ["r:data/manuscript-statistics.json#/policy"]
    with pytest.raises((ValueError, OSError)):
        bind_review_facts(tmp_path, [{"evidence_ids": ["r:code/../../missing.py"]}],
                          set(), {"selected_project": "project"}, {})


def test_registered_reporting_attachment_materializes_as_a_predecessor(tmp_path):
    from researchpilot.integrations.autoresearchclaw.adapter import _materialize

    store = SQLiteStore(Settings(project_root=tmp_path, data_dir=tmp_path / "data"))
    run = new_run(store)
    through(store, run.id, "peer_review")
    payload = json.dumps({"origin": "post-execution reporting"})
    store.write_artifact(run.id, 1, "result_analysis", "publication_reporting",
                         "stage-14/publication-reporting.json", payload)
    _, workspace, context = begin(store, run.id, "paper_revision")
    _materialize({**context, "workspace": str(workspace), "stage": "paper_revision"})
    assert (workspace / "stage-14/publication-reporting.json").read_text() == payload


def test_review_projection_facts_bind_to_actual_decoded_context(tmp_path):
    context = tmp_path / "stage-20/review-context.json"
    context.parent.mkdir()
    context.write_text(json.dumps({
        "sources": {"sources": [{"author_count": 1}]},
        "experiment": {"structured_results": {
            "fit_attempt_diagnostics": [{"fit_attempt_count": 30}],
        }},
    }))
    (tmp_path / "stage-20/manuscript-statistics.json").write_text('{"body_words":4557}')
    (tmp_path / "project").mkdir()
    (tmp_path / "project/main.py").write_text("print('actual source')")
    checks = [
        {"evidence_path": "data/evidence.json#/sources/sources/0/author_count"},
        {"evidence_path": "data/results.json#/fit_attempt_diagnostics/0"},
        {"evidence_path": "data/results.json#/fit_attempt_diagnostics/99"},
        {"evidence_path": "data/manuscript-statistics.json#/body_words; code/main.py"},
        {"evidence_path": "data/results.json#/fit_attempt_diagnostics"},
    ]
    records = bind_review_facts(tmp_path, checks, set(), {"selected_project": "project"},
                                {"path": "results.json"})
    assert len(records) == 5
    assert records[0]["value_sha256"] == value_digest(1)
    assert records[1]["value_sha256"] == value_digest({"fit_attempt_count": 30})
    assert all(r["source"]["path"] == "data/review-context.json" for r in records[:2])
    assert checks[2]["evidence_ids"] == []
    assert len(checks[3]["evidence_ids"]) == 2
    assert records[-1]["value_sha256"] == value_digest([{"fit_attempt_count": 30}])


@pytest.mark.parametrize("changed", [False, True])
def test_quality_revision_uses_exact_last_reviewed_paper(tmp_path, changed):
    store = SQLiteStore(Settings(project_root=tmp_path, data_dir=tmp_path / "data"))
    run = new_run(store, mode="auto")
    through(store, run.id, "peer_review")
    execution, workspace, _ = begin(store, run.id, "paper_revision")
    paper = workspace / "stage-19/paper_revised.md"
    paper.parent.mkdir()
    paper.write_text("The latest manuscript with completed corrections.")
    store.commit_stage_result(run.id, execution, {
        "summary": "Revision complete", "outputs": [{"path": str(paper)}],
        "checks": [{"name": "fixture", "status": "passed", "detail": "Fixture"}],
    })
    repair_result(store, run.id, "quality_gate", "paper_revision", reason="Fix a caption")
    if changed:
        paper.write_text("Unverified changed manuscript")
    _, _, context = begin(store, run.id, "paper_revision")
    recovered = [i for i in context["inputs"]
                 if i["relative_path"] == "stage-19/previous-paper.md"]
    assert len(recovered) == (0 if changed else 1)
    if recovered:
        assert recovered[0]["path"] == str(paper)
        assert recovered[0]["sha256"] == file_sha256(paper)


def test_statistics_excludes_non_prose_from_section_and_total_counts(tmp_path):
    paper = tmp_path / "stage-19/paper_revised.md"
    paper.parent.mkdir()
    paper.write_text("""# Study title
# Introduction
Four ordinary prose words.
## Subheading
Table 1. Caption excluded.
| Column | Value |
| --- | --- |
| First | 30 |
# Results
Three more words.
![Image description](charts/plot.png)
\\[
long displayed mathematical expression
\\]
Algorithm 1. Algorithm excluded.
```
long code block excluded
```
# Supplementary Material
These words do not count.
""")
    registry = tmp_path / "stage-04/source_registry.json"
    registry.parent.mkdir()
    registry.write_text('{"sources":[]}')
    statistics = manuscript_statistics(tmp_path, tmp_path / "statistics.json")
    assert statistics["body_words"] == 7
    assert statistics["section_words"]["Introduction"] == 4
    assert statistics["section_words"]["Results"] == 3
