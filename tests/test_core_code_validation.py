"""Control-flow and repair regressions derived from failed real CPU study runs."""

import ast
import json
from types import SimpleNamespace

import pytest
from researchclaw.experiment.repair import InvalidRepair, complete_replacements
from researchclaw.experiment.validator import auto_fix_unbound_locals, check_variable_scoping


@pytest.mark.parametrize(
    "code",
    [
        "def f(flag):\n if flag:\n  value = 1\n  return value\n return 0\n",
        "def f(flag):\n if flag:\n  value = 1\n else:\n  value = 0\n return value\n",
        "def f(flag):\n if flag:\n  return 0\n else:\n  value = 1\n return value\n",
        "def f(flag):\n if not flag:\n  raise ValueError()\n value = 1\n return value\n",
        "def f(value, flag):\n if flag:\n  value = 1\n return value\n",
        "def f(flag):\n value = 1\n def inner():\n  value = 2\n  return value\n return value\n",
        "def f(flag):\n def inner():\n  return value\n value = 2\n return inner()\n",
        "def f(xs):\n return [x * 2 for x in xs if x > 0]\n",
        "def f(flag):\n global value\n if flag:\n  value = 1\n return value\n",
        "def f():\n while True:\n  value = 1\n  break\n return value\n",
        "def f():\n try:\n  value = 1\n except ValueError:\n  value = 0\n return value\n",
        "def f():\n try:\n  value = 1\n except ValueError:\n  return 0\n return value\n",
        "def f(flag):\n if flag:\n  copied = dict(flag)\n  copied['x'] = 1\n"
        "  return copied\n return {}\n",
        "def f(rng, n):\n if n:\n  positions = rng.choice(n, size=n)\n"
        "  return positions.copy()\n return []\n",
        "def f(flag, value):\n if flag:\n  value += 1\n return value\n",
        "def f(flag):\n if flag:\n  value = 1\n elif flag is None:\n  return 0\n"
        " else:\n  value = 2\n return value\n",
        "def f(flag):\n match flag:\n  case True:\n   value = 1\n  case _:\n"
        "   value = 2\n return value\n",
        "def f():\n if 1:\n  value = 1\n return value\n",
        "def f():\n while 1:\n  value = 1\n  break\n return value\n",
        "def f():\n while True:\n  try:\n   break\n  finally:\n   value = 1\n return value\n",
        "def f():\n try:\n  value = 1\n  raise ValueError()\n except ValueError:\n  return value\n",
    ],
)
def test_safe_control_flow_is_not_reported_as_unbound(code):
    assert check_variable_scoping(code) == []
    assert auto_fix_unbound_locals(code) == (code, 0)


@pytest.mark.parametrize(
    "code, name",
    [
        ("def f(flag):\n if flag:\n  value = 1\n return value\n", "value"),
        ("def f(flag):\n if flag:\n  print(value)\n  value = 1\n", "value"),
        ("def f(xs):\n for value in xs:\n  pass\n return value\n", "value"),
        (
            "def f(fn):\n try:\n  value = fn()\n except ValueError:\n  pass\n return value\n",
            "value",
        ),
        (
            "def f():\n try:\n  raise ValueError()\n except ValueError as err:\n"
            "  pass\n return err\n",
            "err",
        ),
        ("def f():\n def inner():\n  value = 1\n print(value)\n value = 2\n", "value"),
        ("def f(flag):\n if flag:\n  value += 1\n", "value"),
        ("def f():\n value = 1\n del value\n return value\n", "value"),
        ("def f(flag):\n flag and (value := 1)\n return value\n", "value"),
        (
            "def f(flag):\n while True:\n  if flag:\n   break\n  value = 1\n  break\n"
            " return value\n",
            "value",
        ),
    ],
)
def test_actual_unbound_paths_remain_errors_without_semantic_autofix(code, name):
    issues = check_variable_scoping(code)
    assert any(f"'{name}'" in issue for issue in issues)
    assert auto_fix_unbound_locals(code) == (code, 0)


ORIGINAL = (
    "import numpy as np\n"
    "def estimate(values):\n return np.mean(values)\n"
    "def main():\n values = np.arange(10)\n print(estimate(values))\n"
    "if __name__ == '__main__':\n main()\n"
)


@pytest.mark.parametrize(
    "response",
    [
        "The code is safe. For example:\n```python\nif flag:\n value = 1\n print(value)\n```",
        "```filename:main.py\ndef main():\n pass\n```",
        "```filename:unknown.py\nprint('wrong file')\n```",
        "```filename:main.py\nthis is not python code!\n```",
        "```filename:../main.py\nprint('escape')\n```",
        "```filename:main.py\ndef estimate(values):\n return 0\ndef main():\n"
        " print('lost guard')\n```",
    ],
)
def test_explanatory_snippets_and_partial_replacements_never_replace_project(response):
    files = {"main.py": ORIGINAL}
    with pytest.raises(InvalidRepair):
        complete_replacements(response, files)
    assert files["main.py"] == ORIGINAL


def test_complete_named_repair_preserves_project_interfaces():
    fixed = ORIGINAL.replace("np.mean(values)", "float(np.mean(values))")
    result = complete_replacements(
        f"Explanation.\n```filename:main.py\n{fixed}```\n", {"main.py": ORIGINAL}
    )
    assert result == {"main.py": fixed}
    ast.parse(result["main.py"])


def test_static_validation_failure_preserves_generated_checkpoint(tmp_path):
    from researchclaw.pipeline.code_agent import CodeAgent, CodeAgentConfig
    from researchclaw.prompts import PromptManager

    agent = CodeAgent(
        llm=object(),
        prompts=PromptManager(),
        config=CodeAgentConfig(hard_validation_max_repairs=0),
        stage_dir=tmp_path,
    )
    files = {"main.py": "def main(flag):\n if flag:\n  value = 1\n return value\n"}
    with pytest.raises(RuntimeError, match="validation repair exhausted"):
        agent._hard_validate_and_repair(files, "topic", "plan", "metric", "CPU", "blueprint")
    checkpoints = list((tmp_path / "checkpoints").glob("*/checkpoint.json"))
    assert len(checkpoints) == 1
    assert (checkpoints[0].parent / "main.py").read_text() == files["main.py"]
    assert json.loads(checkpoints[0].read_text())["validated"] is False


def test_critical_repairs_target_correct_line_qualified_filename_and_reject_snippet(tmp_path):
    from researchclaw.pipeline.code_agent import CodeAgent, CodeAgentConfig
    from researchclaw.prompts import PromptManager

    calls = []

    class Model:
        def chat(self, messages, **kwargs):
            calls.append(messages[0]["content"])
            return SimpleNamespace(
                content="This branch is safe.\n```python\nvalue = 1\n```", model="fixture"
            )

    helper = "def helper(x):\n return x + 1\n"
    agent = CodeAgent(
        llm=Model(), prompts=PromptManager(), config=CodeAgentConfig(), stage_dir=tmp_path
    )
    files = {"main.py": ORIGINAL, "helper.py": helper}
    result = agent._repair_critical_issues(
        files, ["[helper.py:2] possible UnboundLocalError"], "topic", "plan", "metric", "blueprint"
    )
    assert result == files
    assert helper in calls[0]
    assert ORIGINAL not in calls[0]
    assert "estimate" in calls[0] and "main" in calls[0]
    assert (tmp_path / "model-responses/response-001.json").is_file()


def test_actual_saved_scientific_noise_function_and_destructive_snippet():
    from pathlib import Path

    fixture = json.loads(
        (Path(__file__).parent / "fixtures/core_validation/saved_failure.json").read_text()
    )
    assert check_variable_scoping(fixture["safe_function"], "data.py") == []
    response = (
        "The existing code is correct:\n```python\n"
        + fixture["damaging_explanatory_snippet"]
        + "```\n"
    )
    with pytest.raises(InvalidRepair):
        complete_replacements(response, {"main.py": ORIGINAL})


def test_only_proven_straight_line_reads_are_hard_errors():
    from researchclaw.experiment.scoping import scope_findings

    definite = scope_findings("def f():\n print(value)\n value = 1\n", "example.py")
    assert definite and {finding.severity for finding in definite} == {"error"}
    uncertain = [
        "def f(flag):\n if flag:\n  value = 1\n return value\n",
        "def f(flag):\n if flag:\n  value = 1\n if flag:\n  return value\n",
        "def f(fn):\n try:\n  value = fn()\n except ValueError:\n  return value\n",
        "def f():\n False and value\n value = 1\n",
        "def f():\n True or value\n value = 1\n",
        "def f(flag):\n 1 if flag else value\n value = 1\n",
    ]
    for code in uncertain:
        findings = scope_findings(code, "example.py")
        assert findings and {finding.severity for finding in findings} == {"warning"}


def test_real_cross_file_missing_export_stays_critical(tmp_path):
    from researchclaw.pipeline.code_agent import CodeAgent, CodeAgentConfig
    from researchclaw.prompts import PromptManager

    agent = CodeAgent(
        llm=object(), prompts=PromptManager(), config=CodeAgentConfig(), stage_dir=tmp_path
    )
    critical, _ = agent._hard_validate(
        {
            "main.py": "from robustness import OLS\ndef main():\n print(OLS())\n"
            "if __name__ == '__main__':\n main()\n",
            "robustness.py": "def unrelated():\n return 1\n",
        }
    )
    assert any("'OLS' not defined" in finding for finding in critical)


def port_code_agent(tmp_path, monkeypatch, execute, *, options=None):
    """Use the real facade configuration, code agent and parent sandbox bridge."""
    from researchclaw.experiment import factory
    from researchclaw.facade import _config
    from researchclaw.pipeline.code_agent import CodeAgent
    from researchclaw.prompts import PromptManager

    context = {
        "topic": "Compare robust regression on CPU",
        "workspace": str(tmp_path),
        "budgets": {"cpu_seconds": 28_800_000},
        "options": options or {},
    }
    config = _config(context)
    monkeypatch.setattr(
        factory, "runtime", lambda: SimpleNamespace(context=context, request=execute)
    )
    return CodeAgent(
        llm=object(),
        prompts=PromptManager(),
        config=config.experiment.code_agent,
        stage_dir=tmp_path / "stage-10",
        sandbox_factory=factory.create_sandbox,
        experiment_config=config.experiment,
    )


@pytest.mark.parametrize("requested", [None, 47])
def test_full_program_validation_and_tree_search_use_task_duration(
    tmp_path, monkeypatch, requested
):
    from researchclaw.pipeline.code_agent import SolutionNode

    operations = []

    def execute(operation, payload):
        operations.append((operation, payload))
        return {
            "returncode": 0, "stdout": "estimation_mse: 0.25",
            "elapsed_seconds": 180 if requested is None else 2,
        }

    options = {} if requested is None else {"experiment_timeout_seconds": requested}
    agent = port_code_agent(tmp_path, monkeypatch, execute, options=options)
    files = {"main.py": ORIGINAL}
    assert agent._exec_fix_loop(files) == files
    node = SolutionNode("candidate", files)
    agent._evaluate_node(node, "estimation_mse")
    assert node.runs_ok
    sandbox = agent._get_or_create_sandbox()
    sandbox.run_project(tmp_path / "stage-10/agent_runs/attempt_001")
    assert agent._exp_config.figure_agent.render_timeout_sec == (requested or 28_800_000)
    assert len(operations) == 3
    assert all(operation == "execute" for operation, _ in operations)
    assert [p["timeout_seconds"] for _, p in operations] == [requested or 28_800_000] * 3


@pytest.mark.parametrize(
    "outcome, code",
    [
        ({"timed_out": True}, "code_validation_timeout"),
        ({"cancelled": True, "timed_out": True}, "code_validation_cancelled"),
        ({}, "code_validation_terminated"),
    ],
)
def test_interrupted_validation_preserves_reason_without_model_repair(
    tmp_path, monkeypatch, outcome, code
):
    from researchclaw.ports import PortError

    calls = []

    def execute(operation, payload):
        calls.append(operation)
        return {
            "returncode": -9, "stdout": "Completed seed 12", "stderr": "",
            "elapsed_seconds": 19.5, "timeout_seconds": 19, **outcome,
        }

    agent = port_code_agent(tmp_path, monkeypatch, execute)
    monkeypatch.setattr(
        agent, "_fix_runtime_error", lambda *args: pytest.fail("Interruption is not a code bug")
    )
    with pytest.raises(PortError) as raised:
        agent._exec_fix_loop({"main.py": ORIGINAL})
    assert raised.value.error["code"] == code
    assert "19.5" in str(raised.value) and "Completed seed 12" in str(raised.value)
    if code == "code_validation_timeout":
        assert "分配时限为 19 秒" in str(raised.value)
    assert calls == ["execute"]
    receipt = tmp_path / "stage-10/agent_sandbox/execution-001.json"
    assert json.loads(receipt.read_text())["returncode"] == -9
    assert agent._calls == 0


def test_parent_control_failure_is_preserved_without_repair(tmp_path, monkeypatch):
    from researchclaw.ports import PortError

    error = PortError({"code": "cpu_budget_exhausted", "message": "Task allowance exhausted"})

    def execute(operation, payload):
        raise error

    agent = port_code_agent(tmp_path, monkeypatch, execute)
    with pytest.raises(PortError) as raised:
        agent._exec_fix_loop({"main.py": ORIGINAL})
    assert raised.value is error
    assert agent._calls == 0


def test_repaired_validation_executes_fresh_bytes_and_exhaustion_keeps_traceback(
    tmp_path, monkeypatch
):
    from pathlib import Path

    seen = []

    def execute(operation, payload):
        seen.append((Path(payload["project_dir"]) / "main.py").read_text())
        return {
            "returncode": 1, "stdout": "seed 4", "elapsed_seconds": 2,
            "stderr": "Traceback:\nValueError: actual experiment bug",
        }

    agent = port_code_agent(tmp_path, monkeypatch, execute)
    replacements = iter(["# repair 1\n" + ORIGINAL, "# repair 2\n" + ORIGINAL])
    monkeypatch.setattr(
        agent, "_fix_runtime_error", lambda *args: {"main.py": next(replacements)}
    )
    with pytest.raises(RuntimeError, match="exhausted.*exit status 1") as raised:
        agent._exec_fix_loop({"main.py": ORIGINAL})
    assert "ValueError: actual experiment bug" in str(raised.value)
    assert "seed 4" in str(raised.value)
    assert seen == [ORIGINAL, "# repair 1\n" + ORIGINAL, "# repair 2\n" + ORIGINAL]
