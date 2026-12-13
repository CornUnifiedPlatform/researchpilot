"""Production subprocess/port tests; these fixtures are not scientific-quality evidence."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchpilot.integrations.autoresearchclaw import AutoResearchClawAdapter, CoreStageError


def context(tmp_path: Path, stage="topic_init"):
    return {
        "run_id": "test-run",
        "revision": 1,
        "execution_id": "attempt-1",
        "stage": stage,
        "topic": "Variance reduction for Monte Carlo numerical integration",
        "language": "en",
        "dataset": "auto",
        "workspace": str(tmp_path / "attempt"),
        "inputs": [],
        "instructions": "Compare antithetic sampling with independent draws.",
        "budgets": {},
        "options": {},
    }


def dependency(tmp_path, stage, relative, value):
    path = tmp_path / f"input-{stage}-{Path(relative).name}"
    path.write_text(value, encoding="utf-8")
    return {
        "stage": stage,
        "path": str(path),
        "relative_path": relative,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def measured_dependencies(tmp_path, metrics=None, *, root=None):
    """Build a hash-bound measured selection for downstream stage fixtures."""
    metrics = metrics or {"variance": 0.125}
    code = "print('fixture measurements')\n"
    execution = json.dumps({"returncode": 0, "stdout": "", "metrics": metrics, "timed_out": False})
    receipt = {
        "selected_project": "stage-12/runs/sandbox/_project",
        "execution_id": "measured-fixture",
        "execution_receipt": "stage-12/runs/sandbox/execution-001.json",
        "execution_receipt_sha256": hashlib.sha256(execution.encode()).hexdigest(),
        "project_hashes": {"main.py": hashlib.sha256(code.encode()).hexdigest()},
        "metrics": metrics,
    }
    values = {
        "runs/sandbox/_project/main.py": code,
        "runs/sandbox/execution-001.json": execution,
        "selection_receipt.json": json.dumps(receipt),
    }
    if root is not None:
        for relative, value in values.items():
            target = root / "stage-12" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(value)
    return [dependency(tmp_path, "experiment_run", name, value) for name, value in values.items()]


@pytest.mark.asyncio
async def test_real_stage_process_calls_only_parent_model_and_returns_artifacts(
    tmp_path, monkeypatch
):
    from researchpilot.integrations.autoresearchclaw import adapter

    elapsed = 0
    loop = asyncio.get_running_loop()

    class Clock:
        def time(self):
            return elapsed

        def __getattr__(self, name):
            return getattr(loop, name)

    async_api = SimpleNamespace(**vars(asyncio))
    async_api.get_running_loop = Clock
    monkeypatch.setattr(adapter, "asyncio", async_api)
    calls = []

    async def request(operation, payload):
        nonlocal elapsed
        elapsed += 8000  # A role may outlast the former implicit two-hour stage cap.
        calls.append((operation, payload))
        if payload.get("json_mode"):
            return {
                "content": json.dumps({"supported": True, "reason": "CPU simulation is feasible"}),
                "model": "fixture-model",
            }
        return {
            "content": (
                "# Research Goal\n\nEstimate integral variance across matched repeated seeds."
            ),
            "model": "fixture-model",
            "total_tokens": 32,
        }

    result = await AutoResearchClawAdapter().run_stage(context(tmp_path), request, lambda: False)
    assert [c[0] for c in calls] == ["model", "model"]
    assert "Compare antithetic sampling" in calls[0][1]["system"]
    assert calls[0][1]["role"] == "topic_init:researcher"
    outputs = {Path(p["path"]).name: Path(p["path"]) for p in result["outputs"]}
    assert "Estimate integral variance" in outputs["goal.md"].read_text()
    assert json.loads(outputs["hardware_profile.json"].read_text())["has_gpu"] is False
    assert not list((tmp_path / "attempt").glob("stage-*_v*"))


@pytest.mark.asyncio
async def test_parent_failure_cannot_be_swallowed_by_upstream_fallback(tmp_path):
    class BudgetError(RuntimeError):
        code = "budget_exhausted"

    async def request(operation, payload):
        raise BudgetError("No calls remain")

    with pytest.raises(CoreStageError) as error:
        await AutoResearchClawAdapter().run_stage(context(tmp_path), request, lambda: False)
    assert error.value.code == "budget_exhausted"
    assert not (tmp_path / "attempt/stage-01/goal.md").exists()
    assert (tmp_path / "attempt/core-error.json").is_file()


@pytest.mark.asyncio
async def test_cancel_cancels_owned_parent_call_and_reaps_process(tmp_path):
    started = asyncio.Event()
    cancelled = asyncio.Event()
    parent_cancelled = asyncio.Event()

    async def request(operation, payload):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            parent_cancelled.set()

    task = asyncio.create_task(
        AutoResearchClawAdapter().run_stage(context(tmp_path), request, cancelled.is_set)
    )
    await asyncio.wait_for(started.wait(), 5)
    cancelled.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 5)
    assert parent_cancelled.is_set()
    assert not (tmp_path / "attempt/stage-01/goal.md").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("malformation", ["changed_hash", "path_escape", "symlink"])
async def test_only_selected_hash_bound_dependency_files_materialize(tmp_path, malformation):
    ctx = context(tmp_path, "problem_decompose")
    item = dependency(tmp_path, "topic_init", "goal.md", "# Goal\nExact approved prior topic")
    if malformation == "changed_hash":
        item["sha256"] = "0" * 64
    elif malformation == "path_escape":
        item["relative_path"] = "../history/goal.md"
    else:
        link = tmp_path / "link.md"
        link.symlink_to(item["path"])
        item["path"] = str(link)
    ctx["inputs"] = [item]

    async def forbidden(*args):
        pytest.fail("Invalid dependencies must fail before provider request")

    with pytest.raises(CoreStageError):
        await AutoResearchClawAdapter().run_stage(ctx, forbidden, lambda: False)


@pytest.mark.asyncio
@pytest.mark.parametrize("operation_timeout", [None, 6000])
async def test_experiment_stage_uses_parent_execution_and_finite_measured_results(
    tmp_path, operation_timeout
):
    ctx = context(tmp_path, "experiment_run")
    ctx["budgets"]["cpu_seconds"] = 28_800_000
    if operation_timeout is not None:
        ctx["options"]["experiment_timeout_seconds"] = operation_timeout
    ctx["inputs"] = [
        dependency(tmp_path, "code_generation", "experiment/main.py", 'print("error: 0.25")\n'),
        dependency(
            tmp_path, "resource_planning", "schedule.json", '{"tasks":[{"id":"simulation"}]}'
        ),
    ]
    calls = []

    async def request(operation, payload):
        calls.append(operation)
        assert operation == "execute"
        assert payload["timeout_seconds"] == (operation_timeout or 28_800_000)
        project = Path(payload["project_dir"])
        assert payload["entry_point"] == "_researchpilot_execute.py"
        assert payload["args"] == ["main.py"]
        assert (project / "main.py").read_text() == 'print("error: 0.25")\n'
        (project / "results.json").write_text('{"error":0.25}')
        return {
            "returncode": 0,
            "stdout": "estimation_mse: 0.25\n",
            "stderr": "",
            "elapsed_seconds": 1.2,
            "timed_out": False,
            "cancelled": False,
            "artifacts": ["results.json"],
        }

    result = await AutoResearchClawAdapter().run_stage(ctx, request, lambda: False)
    assert calls == ["execute"]
    receipt = json.loads((Path(ctx["workspace"]) / "stage-12/selection_receipt.json").read_text())
    assert receipt["metrics"]["estimation_mse"] == 0.25
    assert "main.py" in receipt["project_hashes"]
    assert result["checks"][0]["status"] == "passed"


@pytest.mark.asyncio
async def test_failed_or_empty_experiment_never_passes_from_output_directory(tmp_path):
    ctx = context(tmp_path, "experiment_run")
    ctx["inputs"] = [
        dependency(
            tmp_path, "code_generation", "experiment/main.py", 'raise RuntimeError("bad")\n'
        ),
        dependency(tmp_path, "resource_planning", "schedule.json", "{}"),
    ]

    async def request(operation, payload):
        return {
            "returncode": 1,
            "stdout": "",
            "stderr": "bad",
            "elapsed_seconds": 0.1,
            "timed_out": False,
        }

    with pytest.raises(CoreStageError, match="did not finish"):
        await AutoResearchClawAdapter().run_stage(ctx, request, lambda: False)


def test_all_scientific_modules_import_from_distribution():
    import importlib
    import pkgutil

    import researchclaw

    assert "vendor/autoresearchclaw-core" in researchclaw.__file__
    for info in pkgutil.walk_packages(researchclaw.__path__, researchclaw.__name__ + "."):
        importlib.import_module(info.name)
    from researchclaw.facade import MODULES
    from researchclaw.pipeline.stages import Stage

    assert set(MODULES) == set(range(1, 22))
    assert len(Stage) == 23


def test_no_direct_provider_or_host_generated_execution_surface():
    import ast

    import researchclaw

    root = Path(researchclaw.__file__).parent
    forbidden = {"subprocess", "openai", "anthropic", "google.genai"}
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                assert not any(alias.name in forbidden for alias in node.names), path
            elif isinstance(node, ast.ImportFrom):
                assert node.module not in forbidden, path
    assert not (root / "pipeline/runner.py").exists()
    assert not (root / "pipeline/executor.py").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["regression", "failed", "timeout", "repaired"])
@pytest.mark.parametrize(
    "seed_ids,condition_count", [([11, 17, 23, 31, 47], 9), (list(range(100, 110)), 12)]
)
async def test_refinement_regression_preserves_measured_baseline_code_and_metrics(
    tmp_path, outcome, seed_ids, condition_count
):
    baseline = (
        'import numpy as np\nnp.random.seed(42)\nprint(f"estimation_mse: {np.mean([0.2, 0.3])}")\n'
    )
    candidate = (
        'import numpy as np\nnp.random.seed(42)\nprint(f"estimation_mse: {np.mean([0.4, 0.6])}")\n'
    )
    selected = "stage-12/runs/sandbox/_project"
    ctx = context(tmp_path, "iterative_refine")
    ctx["options"] = {"max_refine_iterations": 1}
    conditions = [f"approved_condition_{i}" for i in range(condition_count)]
    approved_plan = (
        "primary_metric: estimation_mse\nmetric_direction: minimize\n"
        + "# Detailed approved scientific assumptions and controls.\n" * 100
        + "seed_ids: "
        + json.dumps(seed_ids)
        + "\n"
        + "conditions: "
        + json.dumps(conditions)
        + "\n"
    )
    receipt = {
        "selected_project": selected,
        "metrics": {"estimation_mse": 0.25},
        "execution_id": "baseline-execution",
    }
    ctx["inputs"] = [
        dependency(tmp_path, "code_generation", "experiment/main.py", baseline),
        dependency(
            tmp_path,
            "experiment_design",
            "exp_plan.yaml",
            approved_plan,
        ),
        dependency(tmp_path, "experiment_run", "runs/sandbox/_project/main.py", baseline),
        dependency(
            tmp_path,
            "experiment_run",
            "runs/sandbox/execution-001.json",
            json.dumps({"returncode": 0, "stdout": "estimation_mse: 0.25", "timed_out": False}),
        ),
        dependency(
            tmp_path,
            "experiment_run",
            "runs/run-1.json",
            json.dumps({"status": "completed", "metrics": {"estimation_mse": 0.25}}),
        ),
        dependency(tmp_path, "experiment_run", "selection_receipt.json", json.dumps(receipt)),
    ]
    operations = []
    execution_count = 0

    async def request(operation, payload):
        nonlocal execution_count
        operations.append(operation)
        if operation == "model":
            if operations.count("model") == 1:
                prompt = payload["messages"][0]["content"]
                assert approved_plan in prompt
                assert json.dumps(seed_ids) in prompt
                assert conditions[-1] in prompt
                assert "exactly seeds = [0, 1, 2]" not in prompt
                assert "MAXIMUM 8 total conditions" not in prompt
            return {
                "content": "```filename:main.py\n" + candidate + "```",
                "model": "fixture-model",
            }
        assert operation == "execute"
        execution_count += 1
        failed = outcome == "failed" or (outcome == "repaired" and execution_count == 1)
        value = 0.5 if outcome == "regression" else 0.2
        if outcome == "repaired" and execution_count == 1:
            value = 1.0
        return {
            "returncode": 1 if failed else 0,
            "stdout": f"estimation_mse: {value}\n",
            "stderr": "RuntimeError: fixture failure" if failed else "",
            "elapsed_seconds": 1.0,
            "timed_out": outcome == "timeout",
        }

    await AutoResearchClawAdapter().run_stage(ctx, request, lambda: False)
    root = Path(ctx["workspace"])
    selection = json.loads((root / "stage-13/selection_receipt.json").read_text())
    if outcome == "repaired":
        assert selection["metrics"]["estimation_mse"] == 0.2
        assert selection["selected_project"] == "stage-13/refine_sandbox_v1_fix/_project"
        assert selection["execution_id"] == ctx["execution_id"]
        assert (root / "stage-13/experiment_final/main.py").read_text() == candidate
    else:
        assert selection["metrics"]["estimation_mse"] == 0.25
        assert selection["selected_project"] == selected
        assert selection["execution_id"] == "baseline-execution"
        assert (root / "stage-13/experiment_final/main.py").read_text() == baseline
    assert "model" in operations and "execute" in operations


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", [
    "executed", "changed_measurements", "invalid_then_executed", "recovered_executed",
])
async def test_requested_factorial_audit_uses_execution_then_normal_analysis(tmp_path, outcome):
    """Exercise real worker IPC, saved receipts and selection, without a global score."""
    eligible = outcome != "changed_measurements"
    baseline_code = "import numpy as np\nnp.random.seed(42)\nprint('baseline')\n"
    candidate_code = "from audit import verify\n" + baseline_code.replace("baseline", "audited")
    audit_code = "def verify():\n    return {'seed_blocks': 2}\n"
    baseline = {
        "configuration": {"seeds": [0, 1]},
        "metric_records": [{"seed_id": 0, "rmse": 0.5}, {"seed_id": 1, "rmse": 0.75}],
        "analyses": {"h3": {"decision": "inconclusive"}},
    }
    metrics = {"condition=a/rmse": 0.5, "condition=b/rmse": 0.75}
    execution = json.dumps({"returncode": 0, "stdout": "", "metrics": metrics})
    project = "stage-12/runs/sandbox/_project"
    result_text = json.dumps(baseline)
    selection = {
        "selected_project": project, "execution_id": "baseline",
        "metrics": metrics,
        "execution_receipt": "stage-12/runs/sandbox/execution-001.json",
        "execution_receipt_sha256": hashlib.sha256(execution.encode()).hexdigest(),
        "project_hashes": {
            "main.py": hashlib.sha256(baseline_code.encode()).hexdigest(),
            "artifacts/results.json": hashlib.sha256(result_text.encode()).hexdigest(),
        },
    }
    ctx = context(tmp_path, "iterative_refine")
    ctx["options"] = {"max_refine_iterations": 2 if outcome == "invalid_then_executed" else 1}
    ctx["routing_feedback"] = [{
        "origin_stage": "research_decision", "restart_from": "iterative_refine",
        "status": "active", "instruction": "Add seed-block uncertainty audit.",
    }]
    ctx["inputs"] = [
        dependency(tmp_path, "code_generation", "experiment/main.py", baseline_code),
        dependency(tmp_path, "experiment_design", "exp_plan.yaml",
                   "primary_metric: rmse\nmetric_direction: minimize\nseeds: [0, 1]\n"),
        dependency(tmp_path, "experiment_run", "runs/sandbox/_project/main.py", baseline_code),
        dependency(tmp_path, "experiment_run", "runs/sandbox/_project/artifacts/results.json",
                   result_text),
        dependency(tmp_path, "experiment_run", "runs/sandbox/execution-001.json", execution),
        dependency(tmp_path, "experiment_run", "runs/run-1.json",
                   json.dumps({"status": "completed", "metrics": metrics})),
        dependency(tmp_path, "experiment_run", "selection_receipt.json", json.dumps(selection)),
    ]
    if outcome.startswith("recovered_"):
        saved = tmp_path / "failed-refinement-receipts.jsonl"
        reply = (
            f"```filename:audit.py\n{audit_code}```\n"
            f"```filename:main.py\n{candidate_code}```"
        )
        saved.write_text("\n".join(json.dumps({
            "operation": "model", "result": {"content": content, "finish_reason": "stop"},
        }) for content in [reply, "Rejected incomplete retry"]) + "\n")
        recovery = {
            "path": str(saved), "sha256": hashlib.sha256(saved.read_bytes()).hexdigest(),
            "source_execution_id": "failed-source-attempt",
        }
        ctx["refinement_recovery"] = recovery
        ctx["options"]["refinement_resume"] = {
            "response_file": "stage-13/recovered-response.jsonl",
            "source_execution_id": recovery["source_execution_id"], "sha256": recovery["sha256"],
        }
    generated_count = 0
    executed_count = 0

    async def request(operation, payload):
        nonlocal generated_count, executed_count
        if operation == "model":
            assert "Review a requested additive scientific audit" not in payload.get("system", "")
            assert "additive scientific audit" in payload["messages"][0]["content"]
            generated_count += 1
            if outcome == "invalid_then_executed":
                if generated_count == 1:
                    return {
                        "model": "fixture", "content": "```filename:audit.py\ndef invalid(:\n```",
                    }
                assert "syntax error in audit.py" in payload["messages"][0]["content"]
            return {"model": "fixture", "content": (
                f"```filename:audit.py\n{audit_code}```\n"
                f"```filename:main.py\n{candidate_code}```"
            )}
        assert operation == "execute"
        executed_count += 1
        generated = Path(payload["project_dir"])
        assert (generated / "audit.py").read_text() == audit_code
        assert "from audit import verify" in (generated / "main.py").read_text()
        inputs = {str(p.relative_to(generated)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in generated.rglob("*") if p.is_file()}
        candidate = json.loads(result_text)
        candidate["analyses"]["seed_block_audit"] = {"blocks": 2, "lower": 0.5, "upper": 0.75}
        if outcome == "changed_measurements":
            candidate["metric_records"][0]["rmse"] = 0.01
        (generated / "artifacts").mkdir()
        (generated / "artifacts/results.json").write_text(json.dumps(candidate))
        outputs = {str(p.relative_to(generated)): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in generated.rglob("*") if p.is_file()}
        return {
            "returncode": 0, "stdout": "", "metrics": metrics, "elapsed_seconds": 1.0,
            "timed_out": False, "provenance": {
                "runtime": "docker", "network": "none", "input_sha256": inputs,
                "output_sha256": outputs,
            },
        }

    if eligible:
        await AutoResearchClawAdapter().run_stage(ctx, request, lambda: False)
    else:
        with pytest.raises(CoreStageError, match="scientific corrections remain unresolved"):
            await AutoResearchClawAdapter().run_stage(ctx, request, lambda: False)
    root = Path(ctx["workspace"])
    log = json.loads((root / "stage-13/refinement_log.json").read_text())
    assert executed_count == 1
    if outcome.startswith("recovered_"):
        assert generated_count == 0
        recovery = json.loads((root / "stage-13/refinement-recovery.json").read_text())
        assert recovery["receipt_index"] == 0
        assert recovery["requires_fresh_execution_and_review"] is True
        assert recovery["source_execution_id"] == "failed-source-attempt"
    assert log["baseline_metric"] is None and log["best_metric"] is None
    if eligible:
        assert log["selection_basis"] == "executed_additive_revision_pending_analysis"
        selected = json.loads((root / "stage-13/selection_receipt.json").read_text())
        version = 2 if outcome == "invalid_then_executed" else 1
        assert selected["selected_project"] == f"stage-13/refine_sandbox_v{version}/_project"
        assert selected["metrics"] == metrics
        assert selected["execution_id"] == ctx["execution_id"]
        assert selected["additive_refinement"]["review_status"] == "pending_analysis"
        assert "approved" not in selected["additive_refinement"]
        assert generated_count == (0 if outcome.startswith("recovered_") else version)
    else:
        assert not (root / "stage-13/selection_receipt.json").exists()


def test_code_agent_execution_fix_performs_repair_and_rejects_exhaustion(tmp_path, monkeypatch):
    from researchclaw.pipeline.code_agent import CodeAgent, CodeAgentConfig, _SimpleResult
    from researchclaw.prompts import PromptManager

    agent = CodeAgent(
        llm=object(),
        prompts=PromptManager(),
        config=CodeAgentConfig(exec_fix_max_iterations=1),
        stage_dir=tmp_path,
        sandbox_factory=object(),
        experiment_config=None,
    )
    runs = []

    def execute(files):
        runs.append(dict(files))
        return _SimpleResult(
            returncode=0 if files["main.py"] == "corrected" else 1, stderr="runtime error"
        )

    monkeypatch.setattr(agent, "_run_in_sandbox", execute)
    monkeypatch.setattr(agent, "_fix_runtime_error", lambda files, result: {"main.py": "corrected"})
    assert agent._exec_fix_loop({"main.py": "broken"}) == {"main.py": "corrected"}
    assert runs == [{"main.py": "broken"}, {"main.py": "corrected"}]
    monkeypatch.setattr(agent, "_fix_runtime_error", lambda files, result: files)
    with pytest.raises(RuntimeError, match="exhausted"):
        agent._exec_fix_loop({"main.py": "still-broken"})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome, explicit_timeout", [
        ("success", None), ("timeout", None), ("cancelled", 300), ("workspace_full", None),
        ("log_limit", None),
    ]
)
async def test_code_validation_duration_and_interruption_cross_real_worker_boundary(
    tmp_path, outcome, explicit_timeout
):
    ctx = context(tmp_path, "code_generation")
    ctx["topic"] = "Compare linear regression predictions on synthetic CPU data"
    ctx["budgets"]["cpu_seconds"] = 28_800_000
    if explicit_timeout is not None:
        ctx["options"]["experiment_timeout_seconds"] = explicit_timeout
    ctx["inputs"] = [dependency(
        tmp_path, "experiment_design", "exp_plan.yaml",
        "primary_metric: estimation_mse\nseeds: [0, 1, 2]\n",
    )]
    program = (
        "import numpy as np\n"
        "def main():\n values = np.arange(10)\n"
        " print('estimation_mse:', float(np.mean(values)))\n"
        "if __name__ == '__main__':\n main()\n"
    )
    operations = []

    async def request(operation, payload):
        operations.append(operation)
        if operation == "model":
            messages = "\n".join(str(item.get("content", "")) for item in payload["messages"])
            if "CURRENT EXECUTION EVIDENCE" in messages:
                assert '"status": "verified"' in messages
                assert '"valid_json": true' in messages
                return {
                    "content": '{"aligned": true, "reason": "Controlled fixture review"}',
                    "model": "fixture",
                }
            # Invalid blueprint deliberately exercises the real single-shot
            # generation branch; the final scientific review above has a verdict.
            return {"content": f"```filename:main.py\n{program}```", "model": "fixture"}
        assert operation == "execute"
        assert payload["timeout_seconds"] == (explicit_timeout or 28_800_000)
        project = Path(payload["project_dir"])
        assert (project / "main.py").read_text() == program.rstrip()
        inputs = {
            path.relative_to(project).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in project.rglob("*") if path.is_file()
        }
        if outcome == "success":
            (project / "results.json").write_text(
                '{"run_status":"complete","estimation_mse":4.5}'
            )
        outputs = {
            path.relative_to(project).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in project.rglob("*") if path.is_file()
        }
        return {
            "returncode": 0 if outcome == "success" else -9,
            "stdout": "estimation_mse: 4.5\nCompleted seed 12",
            "stderr": "",
            "elapsed_seconds": 180.5,
            "timeout_seconds": payload["timeout_seconds"] if outcome == "success" else 180,
            "timed_out": outcome == "timeout",
            "cancelled": outcome == "cancelled",
            **({"failure_code": f"execution_{outcome}",
                "failure_message": "执行容量不足；请增加容量后重试原代码。"}
               if outcome in {"workspace_full", "log_limit"} else {}),
            "provenance": {
                "runtime": "docker", "input_sha256": inputs, "output_sha256": outputs,
            },
        }

    if outcome == "success":
        result = await AutoResearchClawAdapter().run_stage(ctx, request, lambda: False)
        assert result["checks"][0]["status"] == "passed"
        assert operations.count("execute") == 2  # Initial and post-review validation.
    else:
        with pytest.raises(CoreStageError) as raised:
            await AutoResearchClawAdapter().run_stage(ctx, request, lambda: False)
        if outcome in {"workspace_full", "log_limit"}:
            assert raised.value.code == f"execution_{outcome}"
            assert "容量不足" in str(raised.value)
            assert operations.count("execute") == 1 and operations[-1] == "execute"
            receipt = Path(ctx["workspace"]) / "stage-10/agent_sandbox/execution-001.json"
            assert json.loads(receipt.read_text())["failure_code"] == f"execution_{outcome}"
            return
        assert raised.value.code == f"code_validation_{outcome}"
        assert "180.5" in str(raised.value) and "Completed seed 12" in str(raised.value)
        assert operations.count("execute") == 1 and operations[-1] == "execute"
        if outcome == "timeout":
            assert "分配时限为 180 秒" in str(raised.value)
        evidence = Path(ctx["workspace"]) / "stage-10/agent_sandbox/execution-001.json"
        assert json.loads(evidence.read_text())[outcome if outcome == "cancelled" else "timed_out"]


def test_empty_literature_cannot_be_replaced_with_generated_or_seed_sources(tmp_path, monkeypatch):
    import researchclaw.literature.search as search
    from researchclaw.adapters import AdapterBundle
    from researchclaw.facade import _config
    from researchclaw.pipeline.stage_impls._literature import _execute_literature_collect

    monkeypatch.setattr(search, "search_papers_multi_query", lambda *a, **kw: [])
    ctx = context(tmp_path, "literature_collect")
    root = Path(ctx["workspace"])
    stage = root / "stage-04"
    stage.mkdir(parents=True)
    with pytest.raises(RuntimeError, match="no verified metadata"):
        _execute_literature_collect(stage, root, _config(ctx), AdapterBundle(), llm=None)
    assert not (stage / "candidates.jsonl").exists()


@pytest.mark.asyncio
async def test_truncated_manuscript_call_is_error_not_placeholder_success(tmp_path):
    ctx = context(tmp_path, "paper_revision")
    ctx["inputs"] = [
        dependency(
            tmp_path,
            "paper_draft",
            "paper_draft.md",
            "# Paper\n" + "Evidence-backed prose. " * 1000,
        ),
        dependency(
            tmp_path,
            "peer_review",
            "reviews.md",
            "## Reviewer A\nCorrect the statistical interpretation.",
        ),
    ]
    ctx["inputs"].extend(measured_dependencies(tmp_path))

    async def request(operation, payload):
        return {
            "content": "# Paper\nIncomplete text",
            "model": "fixture",
            "finish_reason": "length",
        }

    with pytest.raises(CoreStageError) as error:
        await AutoResearchClawAdapter().run_stage(ctx, request, lambda: False)
    assert error.value.code == "truncated_scientific_output"
    assert not (Path(ctx["workspace"]) / "stage-19/paper_revised.md").exists()
    saved = Path(ctx["workspace"]) / "stage-19/port-receipts.jsonl"
    assert json.loads(saved.read_text())["result"]["finish_reason"] == "length"
    assert any(item["path"] == str(saved) for item in error.value.details["outputs"])


def test_literature_success_paths_preserve_retrieved_identity_and_real_cards(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import researchclaw.literature.search as search
    from researchclaw.adapters import AdapterBundle
    from researchclaw.facade import _config
    from researchclaw.literature.models import Author, Paper
    from researchclaw.pipeline.stage_impls import _literature
    from researchclaw.pipeline.stages import StageStatus

    paper = Paper(
        paper_id="verified-fixture",
        title="Monte Carlo variance reduction",
        authors=(Author("Example Researcher"),),
        year=2025,
        abstract="Antithetic sampling reduces variance under stated covariance assumptions.",
        url="https://example.org/fixture",
        source="arxiv",
    )
    monkeypatch.setattr(search, "search_papers_multi_query", lambda *a, **kw: [paper])
    ctx = context(tmp_path, "literature_collect")
    root = Path(ctx["workspace"])
    config = _config(ctx)
    for number in (4, 5, 6):
        (root / f"stage-{number:02d}").mkdir(parents=True)
    collected = _literature._execute_literature_collect(
        root / "stage-04",
        root,
        config,
        AdapterBundle(),
        llm=None,
    )
    assert collected.status == StageStatus.DONE
    assert (
        json.loads((root / "stage-04/candidates.jsonl").read_text())["paper_id"] == paper.paper_id
    )
    assert paper.cite_key in (root / "stage-04/references.bib").read_text()
    responses = iter(
        [
            {"shortlist": [paper.to_dict()]},
            {
                "cards": [
                    {
                        "card_id": "card-1",
                        "title": paper.title,
                        "cite_key": paper.cite_key,
                        "findings": "The retrieved abstract states a covariance condition.",
                    }
                ]
            },
        ]
    )
    monkeypatch.setattr(
        _literature,
        "_chat_with_prompt",
        lambda *a, **kw: SimpleNamespace(content=json.dumps(next(responses))),
    )
    screened = _literature._execute_literature_screen(
        root / "stage-05",
        root,
        config,
        AdapterBundle(),
        llm=object(),
    )
    assert screened.status == StageStatus.DONE
    assert len((root / "stage-05/shortlist.jsonl").read_text().splitlines()) == 1
    extracted = _literature._execute_knowledge_extract(
        root / "stage-06",
        root,
        config,
        AdapterBundle(),
        llm=object(),
    )
    assert extracted.status == StageStatus.DONE
    assert paper.cite_key in next((root / "stage-06/cards").glob("*.md")).read_text()


@pytest.mark.parametrize("score, expected", [(8.0, "done"), (3.0, "failed")])
def test_real_quality_gate_accepts_valid_report_and_rejects_low_score(
    tmp_path,
    monkeypatch,
    score,
    expected,
):
    from types import SimpleNamespace

    from researchclaw.adapters import AdapterBundle
    from researchclaw.facade import _config
    from researchclaw.pipeline.stage_impls import _review_publish

    ctx = context(tmp_path, "quality_gate")
    root = Path(ctx["workspace"])
    stage = root / "stage-20"
    stage.mkdir(parents=True)
    (root / "stage-19").mkdir()
    (root / "stage-19/paper_revised.md").write_text("# Paper\nMeasured evidence.")
    (root / "stage-14").mkdir()
    (root / "stage-14/experiment_summary.json").write_text(
        json.dumps(
            {
                "metrics_summary": {"mse": {"mean": 0.1}},
                "condition_summaries": {"baseline": {"mse": 0.1, "status": "completed"}},
            }
        )
    )
    monkeypatch.setattr(
        _review_publish,
        "_build_reviewer_or_generator",
        lambda *a: (object(), "requested-author", "requested-reviewer"),
    )
    monkeypatch.setattr(
        _review_publish,
        "_chat_with_prompt",
        lambda *a, **kw: SimpleNamespace(
            content=json.dumps({"score_1_to_10": score, "verdict": "proceed", "weaknesses": []}),
            model="actual-model",
        ),
    )
    result = _review_publish._execute_quality_gate(
        stage,
        root,
        _config(ctx),
        AdapterBundle(),
        llm=object(),
    )
    assert result.status.value == expected
    assert json.loads((stage / "quality_report.json").read_text())["score_1_to_10"] == score


@pytest.mark.parametrize("changed", ["manuscript", "sources"])
def test_publication_rejects_review_bound_to_different_inputs(tmp_path, changed):
    from researchclaw.facade import _publication_manifest
    from researchclaw.ports import PortError

    for number in (4, 19, 20, 22):
        (tmp_path / f"stage-{number:02d}").mkdir()
    manuscript = tmp_path / "stage-19/paper_revised.md"
    sources = tmp_path / "stage-04/source_registry.json"
    manuscript.write_text("# Exact approved manuscript")
    sources.write_text('{"sources": []}')
    (tmp_path / "stage-20/review_ledger.json").write_text(
        json.dumps(
            {
                "verified": True,
                "manuscript_sha256": hashlib.sha256(manuscript.read_bytes()).hexdigest(),
                "source_registry_sha256": hashlib.sha256(sources.read_bytes()).hexdigest(),
            }
        )
    )
    (manuscript if changed == "manuscript" else sources).write_text("changed")
    with pytest.raises(PortError) as error:
        _publication_manifest(tmp_path, tmp_path / "stage-22")
    assert error.value.error["code"] == "stale_evidence_review"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stage, artifact, response",
    [
        ("problem_decompose", "problem_tree.md", "# Questions\n1. Bias\n2. Variance\n3. Cost"),
        (
            "search_strategy",
            "queries.json",
            '{"queries": ["Monte Carlo variance reduction", "antithetic covariance"], '
            '"year_min": 2000}',
        ),
        (
            "synthesis",
            "synthesis.md",
            "# Synthesis\n## Gap 1\nCovariance effects.\n## Gap 2\nBudget sensitivity.",
        ),
        (
            "hypothesis_gen",
            "hypotheses.md",
            "# Hypotheses\nH1: Antithetic variance is lower for monotone integrands.\n"
            "H2: Nonmonotonicity changes the effect.",
        ),
        (
            "experiment_design",
            "exp_plan.yaml",
            "baselines: [independent draws]\nproposed_methods: [antithetic sampling]\n"
            "ablations: [nonmonotone integrand]\ndatasets: [synthetic]\nmetrics: [variance]\n"
            "objectives: [estimate variance]\ncompute_budget: [CPU only]\n",
        ),
        (
            "resource_planning",
            "schedule.json",
            '{"tasks": [{"id": "paired", "name": "Matched Monte Carlo seeds", '
            '"gpu_count": 0, "estimated_minutes": 1}]}',
        ),
        (
            "research_decision",
            "decision_structured.json",
            "# Decision\nPROCEED\nMeasured results support analysis, including negative outcomes.",
        ),
        (
            "paper_outline",
            "outline.md",
            "# Outline\n## Introduction\nMotivation.\n## Method\nPaired seeds.\n"
            "## Results\nActual variances.",
        ),
        (
            "peer_review",
            "review-perspectives.json",
            "# Review\n## Major\nExplain matched seeds and add uncertainty intervals.",
        ),
        (
            "paper_revision",
            "paper_revised.md",
            "# Revised paper\n"
            + "Measured variance and paired uncertainty are described with explicit limitations. "
            * 100,
        ),
        (
            "knowledge_archive",
            "archive.md",
            "# Archive\nMethods, measured evidence, limitations and reproducibility retained.",
        ),
    ],
)
async def test_text_stage_algorithms_complete_with_valid_model_outputs(
    tmp_path,
    stage,
    artifact,
    response,
):
    from researchclaw.pipeline.stages import Stage

    ctx = context(tmp_path, stage)
    prior = [
        ("topic_init", "goal.md", "# Goal\nMonte Carlo numerical integration"),
        ("problem_decompose", "problem_tree.md", "# Questions\nCovariance, seeds and budget."),
        ("synthesis", "synthesis.md", "# Gaps\nFinite budget variance reduction."),
        ("hypothesis_gen", "hypotheses.md", "# Hypothesis\nAntithetic estimates reduce variance."),
        ("experiment_design", "exp_plan.yaml", "baselines: [independent]\nmetrics: [variance]\n"),
        (
            "result_analysis",
            "analysis.md",
            "# Analysis\nThe measured variance differs by covariance.",
        ),
        ("research_decision", "decision.md", "PROCEED"),
        (
            "paper_draft",
            "paper_draft.md",
            "# Draft\n" + "Evidence-grounded scientific prose. " * 200,
        ),
        ("peer_review", "reviews.md", "# Review\nExplain uncertainty."),
        ("paper_revision", "paper_revised.md", "# Revision\n" + "Evidence-grounded prose. " * 200),
    ]
    ctx["inputs"] = [
        dependency(tmp_path, source, name, content)
        for source, name, content in prior
        if int(Stage[source.upper()]) < int(Stage[stage.upper()])
    ]
    if int(Stage[stage.upper()]) > 12:
        ctx["inputs"].extend(measured_dependencies(tmp_path))
    calls = []

    async def request(operation, payload):
        assert operation == "model"
        calls.append(payload)
        return {"content": response, "model": "actual-fixture-model"}

    result = await AutoResearchClawAdapter().run_stage(ctx, request, lambda: False)
    assert calls
    outputs = {Path(item["path"]).name: Path(item["path"]) for item in result["outputs"]}
    assert artifact in outputs
    assert outputs[artifact].stat().st_size > 0
    assert result["core_provenance"]["implementation_sha256"]
    if stage == "peer_review":
        provenance = json.loads(outputs["review-perspectives.json"].read_text())
        assert {item["model"] for item in provenance} == {"actual-fixture-model"}


def test_upstream_section_writer_assembles_three_model_passes(tmp_path):
    from types import SimpleNamespace

    from researchclaw.pipeline.stage_impls._paper_writing import _write_paper_sections
    from researchclaw.prompts import PromptManager

    sections = [
        "## Title\nA fixture manuscript\n\n## Abstract\nScope.\n\n"
        "## Introduction\nMotivation.\n\n## Related Work\nRetrieved literature.",
        "## Method\nPaired seeds.\n\n## Experiments\nReproducible variance estimation.",
        "## Results\nMeasured variance.\n\n## Discussion\nCovariance matters.\n\n"
        "## Limitations\nFinite seeds.\n\n## Conclusion\nBounded claims.",
    ]
    calls = []

    class Model:
        def chat(self, messages, **kwargs):
            calls.append(messages)
            return SimpleNamespace(content=sections[len(calls) - 1], model="fixture")

    result = _write_paper_sections(
        llm=Model(),
        pm=PromptManager(),
        run_dir=tmp_path,
        preamble="Verified complete scientific evidence.",
        topic_constraint="Monte Carlo variance",
        exp_metrics_instruction="Use supplied measured variances only.",
        citation_instruction="Use verified citation keys.",
        outline="Introduction through conclusion.",
    )
    assert len(calls) == 3
    for section in sections:
        assert section in result

    from researchclaw.adapters import AdapterBundle
    from researchclaw.facade import _config
    from researchclaw.pipeline.stage_impls._paper_writing import _execute_paper_draft
    from researchclaw.pipeline.stages import StageStatus

    ctx = context(tmp_path, "paper_draft")
    root = Path(ctx["workspace"])
    for number in (14, 16, 17):
        (root / f"stage-{number:02d}").mkdir(parents=True)
    (root / "stage-14/analysis.md").write_text("Measured variance was 0.125.")
    (root / "stage-14/experiment_summary.json").write_text(
        json.dumps({"metrics_summary": {"variance": {"mean": 0.125, "count": 5}}})
    )
    (root / "stage-16/outline.md").write_text("Introduction, Method, Results and Discussion.")
    (root / "stage-12/runs").mkdir(parents=True)
    (root / "stage-12/runs/run-1.json").write_text(
        json.dumps({"status": "completed", "returncode": 0, "metrics": {"variance": 0.125}})
    )
    measured_dependencies(tmp_path, root=root)
    charts = root / "stage-14/charts"
    charts.mkdir()
    (charts / "rejected.png").write_bytes(b"Rejected process image")
    (charts / "figure_manifest.json").write_text("[]")
    (root / "stage-14/figure_plan.json").write_text(
        json.dumps([{"figure_id": "rejected", "title": "REJECTED_PLANNED_FIGURE"}])
    )
    calls.clear()
    stage_result = _execute_paper_draft(
        root / "stage-17", root, _config(ctx), AdapterBundle(), llm=Model()
    )
    assert stage_result.status == StageStatus.DONE
    assert len(calls) == 3
    all_prompts = json.dumps(calls)
    assert "rejected.png" not in all_prompts
    assert "REJECTED_PLANNED_FIGURE" not in all_prompts
    assert "framework_diagram.png" not in all_prompts
    saved = (root / "stage-17/paper_draft.md").read_text()
    for section in sections:
        assert section in saved


@pytest.mark.parametrize("with_selected_figure", [True, False])
def test_publication_stage_preserves_roles_and_verifies_exact_candidate(
    tmp_path, monkeypatch, with_selected_figure
):
    from types import SimpleNamespace

    import researchclaw.ports as ports
    from researchclaw.facade import run_stage

    ctx = context(tmp_path, "export_publish")
    root = Path(ctx["workspace"])
    for number in (4, 12, 19, 20, 22):
        (root / f"stage-{number:02d}").mkdir(parents=True)
    project = root / "stage-12/sandbox/_project"
    project.mkdir(parents=True)
    (project / "main.py").write_text("print('mse: 0.125')")
    (project / "researchpilot-environment.json").write_text(
        json.dumps(
            {
                "python": "3.11.11",
                "packages": {"numpy": "2.2.6"},
            }
        )
    )
    receipt = {
        "selected_project": "stage-12/sandbox/_project",
        "execution_id": "executed-1",
        "project_hashes": {
            "main.py": hashlib.sha256((project / "main.py").read_bytes()).hexdigest()
        },
        "metrics": {"baseline/mse": 0.125},
    }
    execution = project.parent / "execution-001.json"
    execution.write_text(json.dumps({"returncode": 0, "metrics": receipt["metrics"]}))
    receipt.update(
        execution_receipt=str(execution.relative_to(root)),
        execution_receipt_sha256=hashlib.sha256(execution.read_bytes()).hexdigest(),
    )
    (root / "stage-12/selection_receipt.json").write_text(json.dumps(receipt))
    manuscript = root / "stage-19/paper_revised.md"
    manuscript.write_text("# Reviewed manuscript")
    sources = root / "stage-04/source_registry.json"
    sources.write_text('{"sources": []}')
    (root / "stage-20/review_ledger.json").write_text(
        json.dumps(
            {
                "verified": True,
                "evidence_checks": [],
                "citation_claims": [],
                "manuscript_sha256": hashlib.sha256(manuscript.read_bytes()).hexdigest(),
                "source_registry_sha256": hashlib.sha256(sources.read_bytes()).hexdigest(),
            }
        )
    )
    charts = root / "stage-14/charts"
    charts.mkdir(parents=True)
    for name in ("selected.png", "discarded-iteration.png"):
        (charts / name).write_bytes(b"fixture image")
    (charts / "figure_manifest.json").write_text(
        json.dumps(
            [
                {
                    "file_path": "charts/selected.png",
                    "caption": "Selected measured result",
                    "review_passed": True,
                }
            ]
            if with_selected_figure
            else []
        )
    )
    published = root / "stage-22/candidate/paper.pdf"
    candidate = {"candidate_id": "exact-candidate", "revision": 1}
    operations = []

    def request(operation, payload):
        operations.append(operation)
        if operation == "publication_prepare":
            assert [figure["path"] for figure in payload["inputs"]["figures"]] == (
                ["stage-14/charts/selected.png"] if with_selected_figure else []
            )
            published.parent.mkdir()
            published.write_bytes(b"fixture-pdf-body")
            return {
                "publication_candidate": candidate,
                "outputs": [
                    {
                        "path": str(published),
                        "kind": "paper",
                        "role": "final_paper",
                        "visibility": "candidate",
                        "name": "paper.pdf",
                    }
                ],
            }
        assert operation == "publication_verify"
        assert payload["candidate"] == candidate
        return {"publication_candidate": candidate, "outputs": [], "checks": []}

    monkeypatch.setattr(ports, "_runtime", SimpleNamespace(context=ctx, request=request))
    result = run_stage(ctx)
    paper_outputs = [item for item in result["outputs"] if item["path"] == str(published)]
    assert len(paper_outputs) == 1
    assert paper_outputs[0]["role"] == "final_paper"
    before = published.read_bytes()
    ctx["stage"] = "citation_verify"
    ctx["publication_candidate"] = candidate
    verified = run_stage(ctx)
    assert published.read_bytes() == before
    assert verified["publication_candidate"] == candidate
    assert operations == ["publication_prepare", "publication_verify"]


def test_actual_analysis_uses_measured_metrics_and_retains_conditions(tmp_path):
    from dataclasses import replace
    from types import SimpleNamespace

    from researchclaw.adapters import AdapterBundle
    from researchclaw.facade import _config
    from researchclaw.pipeline.stage_impls._analysis import _execute_result_analysis
    from researchclaw.pipeline.stages import StageStatus

    ctx = context(tmp_path, "result_analysis")
    root = Path(ctx["workspace"])
    stage = root / "stage-14"
    stage.mkdir(parents=True)
    runs = root / "stage-12/runs"
    runs.mkdir(parents=True)
    metrics = {"independent/variance": 0.25, "antithetic/variance": 0.125}
    measured_dependencies(tmp_path, metrics, root=root)
    (runs / "run-1.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "returncode": 0,
                "metrics": metrics,
                "elapsed_sec": 1,
                "timed_out": False,
                "stdout": "",
                "stderr": "",
            }
        )
    )
    config = _config(ctx)
    config = replace(
        config,
        experiment=replace(
            config.experiment,
            metric_key="variance",
            figure_agent=replace(config.experiment.figure_agent, enabled=False),
        ),
    )

    class Model:
        def chat(self, messages, **kwargs):
            return SimpleNamespace(
                content="# Analysis\nAntithetic variance is 0.125, independent 0.25."
            )

    result = _execute_result_analysis(stage, root, config, AdapterBundle(), llm=Model())
    assert result.status == StageStatus.DONE
    saved = json.loads((stage / "experiment_summary.json").read_text())
    assert saved["best_run"]["metrics"] == metrics
    assert {"independent", "antithetic"}.issubset(saved["condition_summaries"])


def test_code_generation_runs_real_blueprint_sequential_validation_and_review(
    tmp_path, monkeypatch
):
    from types import SimpleNamespace

    import researchclaw.ports as ports
    from researchclaw.adapters import AdapterBundle
    from researchclaw.agents.code_searcher import CodeSearchAgent
    from researchclaw.facade import _config
    from researchclaw.pipeline.stage_impls._code_generation import _execute_code_generation
    from researchclaw.pipeline.stages import StageStatus

    ctx = context(tmp_path, "code_generation")
    root = Path(ctx["workspace"])
    stage = root / "stage-10"
    stage.mkdir(parents=True)
    (root / "stage-09").mkdir()
    (root / "stage-09/exp_plan.yaml").write_text(
        "baselines: [independent draws]\nproposed_methods: [antithetic]\nmetrics: [variance]\n"
    )
    monkeypatch.setattr(CodeSearchAgent, "search", lambda *a, **kw: None)
    responses = iter(
        [
            "files:\n  - name: helpers.py\n    generation_order: 1\n    dependencies: []\n"
            "  - name: main.py\n    generation_order: 2\n    dependencies: [helpers.py]\n",
            "```python\nimport numpy as np\ndef variance(values):\n"
            "    return float(np.var(values))\n```",
            "```python\nimport numpy as np\nfrom helpers import variance\n"
            "def main():\n    rng = np.random.default_rng(42)\n"
            "    samples = rng.normal(size=100)\n    value = variance(samples)\n"
            '    print(f"variance: {value}")\n'
            'if __name__ == "__main__":\n    main()\n```',
            '{"verdict": "APPROVE", "score": 8, "critical_issues": []}',
            '{"aligned": true, "reason": "Implements the approved variance estimator"}',
        ]
    )
    calls = []

    class Model:
        config = SimpleNamespace(primary_model="fixture")

        def chat(self, messages, **kwargs):
            calls.append(messages)
            return SimpleNamespace(
                content=next(responses), model="fixture", finish_reason="stop", total_tokens=1
            )

    executions = []
    receipts = []

    def request(operation, payload):
        assert operation == "execute"
        executed = Path(payload["project_dir"])
        assert (executed / "helpers.py").is_file()
        executions.append(payload)
        manifest = {str(p.relative_to(executed)): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in executed.rglob("*") if p.is_file()}
        result = {
            "returncode": 0,
            "stdout": "variance: 0.9",
            "metrics": {"variance": 0.9},
            "elapsed_seconds": 1,
            "provenance": {"runtime": "docker", "input_sha256": manifest,
                           "output_sha256": manifest},
        }
        receipts.append({"operation": operation, "payload": payload, "result": result})
        return result

    monkeypatch.setattr(
        ports, "_runtime", SimpleNamespace(context=ctx, request=request, receipts=receipts)
    )
    result = _execute_code_generation(stage, root, _config(ctx), AdapterBundle(), llm=Model())
    assert result.status == StageStatus.DONE
    assert len(calls) == 5
    assert len(executions) == 2
    assert (stage / "experiment/main.py").is_file()
    log = json.loads((stage / "code_agent_log.json").read_text())
    assert log["sandbox_runs"] == 2


def test_core_fingerprint_covers_prompt_resources_and_changes(tmp_path, monkeypatch):
    import researchclaw.provenance as provenance

    (tmp_path / "provenance.py").write_text("# fixture implementation")
    (tmp_path / "prompts").mkdir()
    prompt = tmp_path / "prompts/writer.yaml"
    prompt.write_text("body: evidence-backed manuscript")
    monkeypatch.setattr(provenance, "__file__", str(tmp_path / "provenance.py"))
    first = provenance.snapshot()
    assert "prompts/writer.yaml" in first["files"]
    assert first == provenance.snapshot()
    prompt.write_text("body: revised scientific instruction")
    second = provenance.snapshot()
    assert first["implementation_sha256"] != second["implementation_sha256"]
    assert first["upstream_commit"] == second["upstream_commit"]


def test_source_key_collision_keeps_distinct_verified_bibliography(tmp_path):
    from researchclaw.facade import _source_registry

    stage = tmp_path / "stage-04"
    stage.mkdir()
    papers = [
        {
            "paper_id": f"source-{i}",
            "title": f"Distinct robust estimation study {i}",
            "cite_key": "smith2025robust",
            "authors": ["Jane Smith"],
            "year": 2025,
            "abstract": "Verified retrieved abstract text.",
            "source": "arxiv",
        }
        for i in (1, 2)
    ]
    (stage / "candidates.jsonl").write_text("\n".join(json.dumps(p) for p in papers))
    _source_registry(tmp_path, stage)
    registry = json.loads((stage / "source_registry.json").read_text())["sources"]
    keys = {paper["cite_key"] for paper in registry}
    assert len(keys) == 2
    assert all(key in (stage / "references.bib").read_text() for key in keys)
    assert {paper["id"] for paper in registry} == {"source-1", "source-2"}


def test_code_agent_rejects_traversal_blueprint_before_execution(tmp_path):
    from researchclaw.pipeline.code_agent import CodeAgent, CodeAgentConfig
    from researchclaw.prompts import PromptManager

    agent = CodeAgent(
        llm=object(), stage_dir=tmp_path, prompts=PromptManager(), config=CodeAgentConfig()
    )
    with pytest.raises(ValueError, match="relative|contain"):
        agent._phase2_sequential_generate(
            "topic",
            "plan",
            "variance",
            "cpu",
            "blueprint",
            {"files": [{"name": "../outside.py", "generation_order": 1}]},
        )
    assert not (tmp_path.parent / "outside.py").exists()


def test_screening_batches_full_abstracts_without_author_metadata_amplification(
    tmp_path, monkeypatch
):
    import re
    from types import SimpleNamespace

    from researchclaw.adapters import AdapterBundle
    from researchclaw.facade import _config, _source_context
    from researchclaw.pipeline.stage_impls import _literature
    from researchclaw.pipeline.stages import StageStatus

    ctx = context(tmp_path, "literature_screen")
    root = Path(ctx["workspace"])
    (root / "stage-04").mkdir(parents=True)
    stage = root / "stage-05"
    stage.mkdir()
    authors = [f"Collaborator {i:06d}" for i in range(5000)]
    papers = [
        {
            "paper_id": f"verified-{i}",
            "cite_key": f"batchcite{i}",
            "title": f"Monte Carlo variance reduction {i}",
            "year": 2025,
            "authors": authors,
            "available_text_scope": "abstract",
            "abstract": f"BEGIN_ABSTRACT_{i} "
            + "Complete covariance evidence. " * 40
            + f" END_ABSTRACT_{i}",
        }
        for i in range(70)
    ]
    raw = "\n".join(json.dumps(p) for p in papers)
    (root / "stage-04/candidates.jsonl").write_text(raw)
    (root / "stage-04/source_registry.json").write_text(json.dumps({"sources": papers}))
    calls = []

    def model(llm, system, user, **kwargs):
        calls.append(user)
        selected = sorted(set(re.findall(r"batchcite\d+", user)))
        return SimpleNamespace(
            content=json.dumps({"shortlist": [{"cite_key": key} for key in selected]})
        )

    monkeypatch.setattr(_literature, "_chat_with_prompt", model)
    result = _literature._execute_literature_screen(
        stage, root, _config(ctx), AdapterBundle(), llm=object()
    )
    assert result.status == StageStatus.DONE
    assert len(calls) >= 3
    assert max(map(len, calls)) < 55000
    joined = "\n".join(calls)
    assert "Collaborator 004999" not in joined
    for paper in papers:
        assert paper["abstract"] in joined
    assert (root / "stage-04/candidates.jsonl").read_text() == raw
    projected = _source_context(root)
    assert len(projected["sources"]) == 70
    assert all("authors" not in paper for paper in projected["sources"])
    assert projected["sources"][0]["abstract"] == papers[0]["abstract"]


def test_manual_report_describes_actual_literature_count(tmp_path):
    from researchclaw.facade import _report
    from researchclaw.pipeline.stages import Stage

    (tmp_path / "candidates.jsonl").write_text(
        "\n".join(json.dumps({"title": f"Retrieved paper {i}"}) for i in range(3))
    )
    summary, findings = _report(tmp_path, Stage.LITERATURE_COLLECT)
    assert summary == "Retrieved 3 papers."
    assert "Retrieved paper 0" in findings
    assert ">=N" not in summary


@pytest.mark.parametrize("valid_measurement", [True, False])
def test_evidence_audit_requires_real_measurement_ids_and_returns_repair_feedback(
    tmp_path, valid_measurement
):
    from types import SimpleNamespace

    from researchclaw.facade import _review_ledger
    from researchclaw.ports import PortError

    for number in (4, 12, 18, 19, 20):
        (tmp_path / f"stage-{number:02d}").mkdir()
    (tmp_path / "stage-04/source_registry.json").write_text('{"sources": []}')
    project = tmp_path / "stage-12/sandbox/_project"
    project.mkdir(parents=True)
    (project / "main.py").write_text("print('condition=baseline mse: 0.125')")
    execution = project.parent / "execution-001.json"
    execution.write_text('{"returncode": 0, "metrics": {"baseline/mse": 0.125}}')
    (tmp_path / "stage-12/selection_receipt.json").write_text(json.dumps({
        "metrics": {"baseline/mse": 0.125}, "execution_id": "actual-execution",
        "selected_project": str(project.relative_to(tmp_path)),
        "project_hashes": {
            "main.py": hashlib.sha256((project / "main.py").read_bytes()).hexdigest(),
        },
        "execution_receipt": str(execution.relative_to(tmp_path)),
        "execution_receipt_sha256": hashlib.sha256(execution.read_bytes()).hexdigest(),
    }))
    (tmp_path / "stage-18/reviews.md").write_text("Explain matched seed uncertainty.")
    manuscript = tmp_path / "stage-19/paper_revised.md"
    manuscript.write_text("# Results\nThe baseline MSE was 0.125.")
    stage = tmp_path / "stage-20"
    (stage / "quality_report.json").write_text('{"score_1_to_10": 8}')

    class Model:
        def chat(self, messages, **kwargs):
            return SimpleNamespace(
                model="actual-auditor",
                content=json.dumps(
                    {
                        "passed": True,
                        "score_1_to_10": 8,
                        "unresolved_major_issues": [],
                        "citation_claims": [],
                        "evidence_checks": [
                            {
                                "claim": "The baseline MSE was 0.125.",
                                "supported": True,
                                "evidence_ids": ["m00001" if valid_measurement else "invented-id"],
                            }
                        ],
                    }
                ),
            )

    if valid_measurement:
        _review_ledger(tmp_path, stage, Model())
        ledger = json.loads((stage / "review_ledger.json").read_text())
        assert ledger["verified"] is True
        assert ledger["manuscript_sha256"] == hashlib.sha256(manuscript.read_bytes()).hexdigest()
    else:
        with pytest.raises(PortError) as failure:
            _review_ledger(tmp_path, stage, Model())
        repair = failure.value.error["result"]
        assert repair["decision"]["restart_from"] == "paper_revision"
        assert "valid measurement IDs" in repair["decision"]["reason"]
        assert repair["checks"][0]["status"] == "failed"
