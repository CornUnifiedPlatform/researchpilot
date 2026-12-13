from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts/reproduce_deliverables.py"
_SPEC = importlib.util.spec_from_file_location("reproduce_deliverables", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
_REPRODUCE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_REPRODUCE)


def _bytes(value):
    return json.dumps(value).encode()


def test_scientific_json_values_and_structure_are_compared_with_explicit_tolerances():
    expected = {"seeds": [1, 2], "rmse": [0.12, 0.14], "elapsed_seconds": 1.5}
    actual = {"seeds": [1, 2], "rmse": [0.12, 0.14], "elapsed_seconds": 3.7}
    plan = {
        "path": "code/results.json",
        "format": "json",
        "exclusions": [
            {"pointer": "/elapsed_seconds", "reason": "Wall time varies with host CPU scheduling."},
        ],
    }
    assert _REPRODUCE.compare_output(_bytes(expected), _bytes(actual), plan)["passed"] is True
    actual["rmse"][0] = 0.9
    result = _REPRODUCE.compare_output(_bytes(expected), _bytes(actual), plan)
    assert result["passed"] is False
    assert result["difference_examples"][0]["locator"] == "/rmse/0"
    actual = expected | {"rmse": [0.12]}
    assert not _REPRODUCE.compare_output(_bytes(expected), _bytes(actual), plan)["passed"]


def test_csv_compares_numeric_cells_columns_and_rows():
    plan = {"path": "code/results.csv", "format": "csv", "exclusions": []}
    expected = b"seed,rmse,model\n1,0.125,ridge\n2,0.25,ridge\n"
    same = b"seed,rmse,model\n1,1.25e-1,ridge\n2,2.5e-1,ridge\n"
    assert _REPRODUCE.compare_output(expected, same, plan)["passed"]
    wrong = b"seed,rmse,model\n1,0.9,ridge\n2,0.25,ridge\n"
    assert not _REPRODUCE.compare_output(expected, wrong, plan)["passed"]
    missing = b"seed,rmse,model\n1,0.125,ridge\n"
    assert not _REPRODUCE.compare_output(expected, missing, plan)["passed"]


def test_exclusions_require_actual_locators_and_concrete_reasons():
    spec = {
        "path": "code/results.json",
        "format": "json",
        "exclusions": [
            {"pointer": "/time", "reason": "ignore"},
        ],
    }
    with pytest.raises(_REPRODUCE.ReproductionError, match="concrete reason"):
        _REPRODUCE.compare_output(b'{"rmse":1}', b'{"rmse":1}', spec)
    spec["exclusions"][0]["reason"] = "Timestamp changes on every independent execution."
    with pytest.raises(_REPRODUCE.ReproductionError, match="actual fields"):
        _REPRODUCE.compare_output(b'{"rmse":1}', b'{"rmse":1}', spec)


def test_plan_refuses_to_remove_scientific_input_or_silently_omit_outputs():
    files = {"code/results.json": b'{"rmse":1}', "code/per-seed.csv": b"seed,rmse\n1,1\n"}
    receipt = {
        "artifacts": ["results.json", "per-seed.csv"],
        "provenance": {"input_sha256": {"results.json": "prior-input"}},
    }
    plan = _REPRODUCE.proposed_plan(files, receipt)
    assert plan["input_output_conflicts"] == ["code/results.json"]
    with pytest.raises(_REPRODUCE.ReproductionError, match="Input/output conflict"):
        _REPRODUCE.validate_plan(plan, files, receipt)
    receipt["provenance"]["input_sha256"] = {}
    plan["outputs"] = [item for item in plan["outputs"] if item["path"] != "code/per-seed.csv"]
    with pytest.raises(_REPRODUCE.ReproductionError, match="silently omits"):
        _REPRODUCE.validate_plan(plan, files, receipt)


@pytest.mark.asyncio
async def test_reproduction_cannot_pass_with_copied_old_output(tmp_path, monkeypatch):
    from researchpilot.tools import generated_execution

    files = {
        "code/main.py": b"# Test plumbing: intentionally produces no output.\n",
        "code/requirements.txt": b"# Standard library only\n",
        "code/results.json": b'{"rmse":0.125}',
        "data/input.json": b'{"seed":1}',
    }
    image = "sha256:" + "a" * 64
    receipt = {"artifacts": ["results.json"], "provenance": {"input_sha256": {}, "image_id": image}}
    manifest = {
        "candidate_id": "fixture",
        "run_id": "fixture",
        "revision": 1,
        "reproduction": {
            "python_version": "3.12.0",
            "requirements": "requirements.txt",
            "entry_point": "main.py",
            "command": ["python", "main.py"],
        },
    }
    monkeypatch.setattr(_REPRODUCE, "read_bundle", lambda path: (files, manifest, {}, receipt))
    bundle = tmp_path / "bundle.zip"
    bundle.write_bytes(b"Test-only manifest reader fixture, not a research archive")

    class FakeExecutor:
        def __init__(self, settings):
            assert settings.api_key is None
            assert settings.execution_image == image

        async def run_project(self, payload, *, workspace, cancelled):
            project = Path(payload["project_dir"])
            assert not (project / "code/results.json").exists()
            assert (project / "data/input.json").is_file()
            assert (project / "code/main.py").read_bytes() == files["code/main.py"]
            assert not any(path.name == ".env" for path in project.rglob("*"))
            # Copying an old result is insufficient unless the executor certifies a new write.
            (project / "code/results.json").write_bytes(files["code/results.json"])
            return {
                "returncode": 0,
                "artifacts": [],
                "provenance": {
                    "image_id": image,
                    "output_sha256": {},
                },
            }

    monkeypatch.setattr(generated_execution, "GeneratedExecutionService", FakeExecutor)
    report = await _REPRODUCE.reproduce(
        bundle, tmp_path / "independent", _REPRODUCE.proposed_plan(files, receipt), 10
    )
    assert report["passed"] is False
    assert any("not freshly generated" in error for error in report["errors"])
    assert (tmp_path / "independent/extracted/code/results.json").read_bytes() == files[
        "code/results.json"
    ]
    assert (tmp_path / "independent/execution-receipt.json").is_file()


def test_container_launcher_runs_packaged_command_from_code_directory(tmp_path):
    # This runs trusted test-written code only, never generated research code on the host.
    import subprocess

    (tmp_path / "code").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "code/requirements.txt").write_text("# standard library\n")
    (tmp_path / "data/input.json").write_text('{"value":2}')
    (tmp_path / "code/main.py").write_text(
        "import json, sys\nfrom pathlib import Path\n"
        "data=json.loads(Path('../data/input.json').read_text())\n"
        "Path('results.json').write_text(json.dumps({'value':data['value']*int(sys.argv[1])}))\n"
    )
    (tmp_path / "launcher.py").write_text(_REPRODUCE._LAUNCHER)
    (tmp_path / "reproduction-request.json").write_text(
        json.dumps(
            {
                "python_version": sys.version.split()[0],
                "requirements": "requirements.txt",
                "entry_point": "main.py",
                "command": ["python", "main.py", "3"],
            }
        )
    )
    result = subprocess.run(
        [sys.executable, "launcher.py"], cwd=tmp_path, capture_output=True, timeout=5
    )
    assert result.returncode == 0, result.stderr
    assert json.loads((tmp_path / "code/results.json").read_text()) == {"value": 6}
    assert json.loads((tmp_path / "reproduction-environment.json").read_text())["errors"] == []
