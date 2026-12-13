"""Current-code evidence, historical diagnostics and scientific review regressions."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import researchclaw.ports as ports
from researchclaw.adapters import AdapterBundle
from researchclaw.experiment.validator import check_filename_collisions
from researchclaw.facade import _config
from researchclaw.pipeline.stage_impls._code_evidence import (
    alignment_prompt,
    code_hashes,
    execution_evidence,
    resumed_code,
)
from researchclaw.pipeline.stage_impls._code_generation import _execute_code_generation
from researchclaw.pipeline.stages import StageStatus

SOURCE = (
    "from config import SEEDS\n"
    "def main():\n    print(f'estimation_mse: {len(SEEDS) / 10}')\n"
    "if __name__ == '__main__':\n    main()\n"
)
FILES = {"main.py": SOURCE, "config.py": "SEEDS = [0, 1, 2]\n"}


def runtime_fixture(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    stage = root / "stage-10"
    project = stage / "recovered-code"
    project.mkdir(parents=True)
    for name, code in FILES.items():
        (project / name).write_text(code)
    (root / "stage-09").mkdir()
    (root / "stage-09/exp_plan.yaml").write_text(
        "primary_metric: estimation_mse\nseeds: [0, 1, 2]\n"
        "methods: [OLS, ridge, Huber]\nrequirement: divide G by n_train\n"
    )
    context = {
        "stage": "code_generation",
        "topic": "Compare Huber with OLS and ridge for synthetic regression",
        "workspace": str(root),
        "instructions": "Earlier attempt failed with tuple keys in JSON. Fix the saved output.",
        "budgets": {"cpu_seconds": 3600},
        "options": {"code_generation_resume": {
            "project_dir": "stage-10/recovered-code",
            "source_execution_id": "previous-failed-stage",
            "input_sha256": code_hashes(FILES),
        }},
    }
    port = SimpleNamespace(context=context, receipts=[])

    def execute(operation, payload):
        assert operation == "execute"
        target = Path(payload["project_dir"])
        inputs = {str(p.relative_to(target)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in target.rglob("*") if p.is_file()}
        (target / "artifacts").mkdir(exist_ok=True)
        (target / "artifacts/results.json").write_text(
            json.dumps({"run_status": "complete", "metrics": {"estimation_mse": 0.3}})
        )
        outputs = {str(p.relative_to(target)): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in target.rglob("*") if p.is_file()}
        result = {
            "returncode": 0, "timed_out": False, "cancelled": False,
            "elapsed_seconds": 200, "stdout": "estimation_mse: 0.3",
            "provenance": {"runtime": "docker", "input_sha256": inputs,
                           "output_sha256": outputs},
        }
        port.receipts.append({"operation": operation, "payload": payload, "result": result})
        return result

    port.request = execute
    monkeypatch.setattr(ports, "_runtime", port)
    return root, stage, port


def model_for(responses, calls):
    values = iter(responses)

    class Model:
        config = SimpleNamespace(primary_model="fixture")

        def chat(self, messages, **kwargs):
            calls.append((messages, kwargs))
            return SimpleNamespace(
                content=next(values), model="fixture", finish_reason="stop", total_tokens=1
            )

    return Model()


def test_recovered_code_is_executed_and_reviewed_with_current_results(tmp_path, monkeypatch):
    root, stage, port = runtime_fixture(tmp_path, monkeypatch)
    calls = []
    result = _execute_code_generation(
        stage, root, _config(port.context), AdapterBundle(),
        llm=model_for(['{"aligned": true, "reason": "Scientific protocol matches"}'], calls),
    )
    assert result.status == StageStatus.DONE
    assert len(port.receipts) == 1  # Fresh execution; no blueprint/regeneration calls.
    assert len(calls) == 1
    prompt = calls[0][0][0]["content"]
    assert SOURCE in prompt and FILES["config.py"] in prompt
    assert "divide G by n_train" in prompt
    assert '"status": "verified"' in prompt
    assert '"run_status": "complete"' in prompt
    assert "Earlier attempt failed with tuple keys" in prompt
    assert "Historical errors describe previous attempts" in prompt
    assert "NEVER proves scientific alignment" in prompt
    review = json.loads((stage / "alignment-review-001.json").read_text())
    assert review["input_sha256"] == code_hashes(FILES)
    assert review["execution_evidence"]["result_files"][0]["valid_json"] is True
    assert not json.loads((stage / "code_recovery.json").read_text())["prior_results_reused"]


@pytest.mark.parametrize("mutation", ["code", "output", "manifest", "timed_out", "cancelled"])
def test_stale_code_outputs_and_failed_receipts_are_not_trusted(tmp_path, monkeypatch, mutation):
    root, stage, port = runtime_fixture(tmp_path, monkeypatch)
    from researchclaw.experiment.factory import create_sandbox

    create_sandbox(_config(port.context).experiment, stage / "agent_sandbox").run_project(
        stage / "recovered-code"
    )
    assert execution_evidence(stage, FILES)["status"] == "verified"
    files = dict(FILES)
    receipt = port.receipts[-1]
    target = Path(receipt["payload"]["project_dir"])
    if mutation == "code":
        files["config.py"] += "CHANGED = True\n"
    elif mutation == "output":
        (target / "artifacts/results.json").write_text('{}')
    elif mutation == "manifest":
        receipt["result"]["provenance"]["input_sha256"]["main.py"] = "0" * 64
    else:
        receipt["result"][mutation] = True
    assert execution_evidence(stage, files)["status"] == "unverified"


def test_real_scientific_mismatch_fails_despite_successful_execution(tmp_path, monkeypatch):
    root, stage, port = runtime_fixture(tmp_path, monkeypatch)
    result = _execute_code_generation(
        stage, root, _config(port.context), AdapterBundle(),
        llm=model_for([
            '{"aligned": false, "reason": "Missing Huber and ridge comparisons", '
            '"suggestions": "Implement the required methods"}',
            "No replacement provided.",
        ], []),
    )
    assert result.status == StageStatus.FAILED
    assert "Missing Huber and ridge comparisons" in result.error
    assert execution_evidence(stage, FILES)["status"] == "verified"


def test_alignment_repairs_require_fresh_execution_of_changed_bytes(tmp_path, monkeypatch):
    root, stage, port = runtime_fixture(tmp_path, monkeypatch)
    repaired = FILES["config.py"].replace("[0, 1, 2]", "[0, 1, 2, 3]")
    calls = []
    result = _execute_code_generation(
        stage, root, _config(port.context), AdapterBundle(),
        llm=model_for([
            '{"aligned": false, "reason": "Missing requested seed 3"}',
            f"```filename:config.py\n{repaired}```",
            '{"aligned": true, "reason": "Requested seed added"}',
        ], calls),
    )
    assert result.status == StageStatus.DONE
    assert len(port.receipts) == 2
    assert (stage / "experiment/config.py").read_text() == repaired
    review = json.loads((stage / "alignment-review-002.json").read_text())
    assert review["input_sha256"] == code_hashes({**FILES, "config.py": repaired})
    assert review["execution_evidence"]["input_sha256"] == review["input_sha256"]


def test_ablation_edit_runs_before_final_execution_and_alignment(tmp_path, monkeypatch):
    root, stage, port = runtime_fixture(tmp_path, monkeypatch)
    original = SOURCE.replace("def main():", "condition = 'shared'\ndef main():")
    replacement = original.replace("'shared'", "'distinct'")
    (stage / "recovered-code/main.py").write_text(original)
    port.context["options"]["code_generation_resume"]["input_sha256"] = code_hashes(
        {**FILES, "main.py": original}
    )
    calls = []
    result = _execute_code_generation(
        stage, root, _config(port.context), AdapterBundle(),
        llm=model_for([
            '{"has_duplicates": true, "details": "shared condition"}',
            f"```filename:main.py\n{replacement}```",
            '{"aligned": true, "reason": "Distinct conditions verified"}',
        ], calls),
    )
    assert result.status == StageStatus.DONE
    assert len(port.receipts) == 2
    review = json.loads((stage / "alignment-review-001.json").read_text())
    assert review["input_sha256"] == code_hashes({**FILES, "main.py": replacement})
    assert review["execution_evidence"]["input_sha256"] == review["input_sha256"]


def test_invalid_alignment_response_cannot_implicitly_approve(tmp_path, monkeypatch):
    root, stage, port = runtime_fixture(tmp_path, monkeypatch)
    with pytest.raises(RuntimeError, match="valid boolean verdict"):
        _execute_code_generation(
            stage, root, _config(port.context), AdapterBundle(),
            llm=model_for(['{"reason": "No actual verdict"}'], []),
        )


@pytest.mark.parametrize("tamper", ["missing_receipt", "modified_output"])
def test_alignment_cannot_approve_unverified_current_execution(tmp_path, monkeypatch, tamper):
    root, stage, port = runtime_fixture(tmp_path, monkeypatch)
    execute = port.request

    def altered(operation, payload):
        result = execute(operation, payload)
        if tamper == "missing_receipt":
            port.receipts.clear()
        else:
            (Path(payload["project_dir"]) / "artifacts/results.json").write_text('{}')
        return result

    port.request = altered
    calls = []
    with pytest.raises(ports.PortError) as caught:
        _execute_code_generation(
            stage, root, _config(port.context), AdapterBundle(),
            llm=model_for(['{"aligned": true, "reason": "approve anyway"}'], calls),
        )
    assert caught.value.error["code"] == "current_code_execution_unverified"
    assert calls == []
    assert (stage / "experiment/main.py").read_text() == SOURCE


def test_recovery_timeout_preserves_unverified_source_for_the_next_resume(tmp_path, monkeypatch):
    root, stage, port = runtime_fixture(tmp_path, monkeypatch)

    def timeout(operation, payload):
        assert operation == "execute"
        return {
            "returncode": 124, "timed_out": True, "cancelled": False,
            "elapsed_seconds": 3600, "timeout_seconds": 3600,
            "stdout": "Still processing seed 29", "stderr": "",
        }

    port.request = timeout
    calls = []
    with pytest.raises(ports.PortError) as caught:
        _execute_code_generation(
            stage, root, _config(port.context), AdapterBundle(),
            llm=model_for([], calls),
        )

    assert caught.value.error["code"] == "code_validation_timeout"
    assert calls == []
    assert {
        path.relative_to(stage / "experiment").as_posix(): path.read_text()
        for path in (stage / "experiment").rglob("*") if path.is_file()
    } == FILES
    checkpoint = json.loads((stage / "code_recovery.json").read_text())
    assert checkpoint["requires_fresh_execution_and_review"] is True
    assert checkpoint["prior_results_reused"] is False
    assert checkpoint["candidate_input_sha256"] == code_hashes(FILES)
    assert not list(stage.glob("alignment-review-*.json"))


def test_resumed_candidate_rejects_tampering_and_unselected_output(tmp_path, monkeypatch):
    root, stage, port = runtime_fixture(tmp_path, monkeypatch)
    assert resumed_code(root)[0] == FILES
    (stage / "recovered-code/results.json").write_text('{}')
    with pytest.raises(ValueError, match="unselected"):
        resumed_code(root)
    (stage / "recovered-code/results.json").unlink()
    (stage / "recovered-code/main.py").write_text("print('tampered')\n")
    with pytest.raises(ValueError, match="source manifest"):
        resumed_code(root)


def test_configuration_module_is_not_an_import_collision():
    assert check_filename_collisions(FILES) == []
    assert check_filename_collisions({"json.py": "def local_json(): pass\n"})


def test_review_dialog_uses_exact_edits_and_preserves_large_files(tmp_path):
    from researchclaw.pipeline.code_agent import CodeAgent, CodeAgentConfig
    from researchclaw.prompts import PromptManager

    large = "# scientific implementation\n" * 6000 + "SEEDS = [0, 1, 2]\n"
    calls = []
    agent = CodeAgent(
        llm=model_for([
            '{"verdict":"NEEDS_FIX","score":4,"critical_issues":["Missing seed 3"]}',
            json.dumps({"edits": [{
                "filename": "config.py", "old": "SEEDS = [0, 1, 2]",
                "new": "SEEDS = [0, 1, 2, 3]",
            }]}),
        ], calls),
        stage_dir=tmp_path, prompts=PromptManager(),
        config=CodeAgentConfig(review_max_rounds=1),
    )
    result, rounds = agent._phase4_review(
        {**FILES, "config.py": large}, "topic", "seeds: [0, 1, 2, 3]", "estimation_mse"
    )
    assert rounds == 1
    assert result["config.py"] == large.replace("[0, 1, 2]", "[0, 1, 2, 3]")
    assert result["main.py"] == SOURCE
    repair_prompt = calls[1][0][0]["content"]
    assert "minimal exact-edit JSON" in repair_prompt
    assert "seeds: [0, 1, 2, 3]" in repair_prompt


def test_prompt_preserves_approved_requirements_and_helper_implementations(tmp_path, monkeypatch):
    runtime_fixture(tmp_path, monkeypatch)
    long_helper = "# details\n" * 3000 + "def last_required_method():\n    return 7\n"
    plan = "# protocol\n" * 3000 + "required_final_seed: 29\n"
    prompt = alignment_prompt("topic", plan, {"helper.py": long_helper}, {"status": "unverified"})
    assert long_helper in prompt and plan in prompt
