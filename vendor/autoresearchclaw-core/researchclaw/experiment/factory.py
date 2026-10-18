"""The only generated execution backend is the parent's isolation service."""

import json
import shutil
from pathlib import Path

from researchclaw.experiment.sandbox import (
    InvalidMeasurement,
    SandboxResult,
    execution_metrics,
    validate_entry_point,
)
from researchclaw.ports import runtime


class PortSandbox:
    def __init__(self, config, workdir):
        self.config = config
        self.workdir = Path(workdir).resolve()
        self.workdir.mkdir(parents=True, exist_ok=True)
        self._run_counter = 0

    def run(self, code, *, timeout_sec=300):
        source = self.workdir / "_single"
        source.mkdir(exist_ok=True)
        (source / "main.py").write_text(code, encoding="utf-8")
        return self.run_project(source, timeout_sec=timeout_sec)

    def run_project(
        self, project_dir, *, entry_point="main.py", timeout_sec=300, args=None, env_overrides=None
    ):
        error = validate_entry_point(entry_point)
        if error:
            raise ValueError(error)
        port = runtime()
        workspace = Path(port.context["workspace"]).resolve()
        project_dir = Path(project_dir).resolve()
        project_dir.relative_to(workspace)
        target = self.workdir / "_project"
        if project_dir != target:
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(project_dir, target, symlinks=False)
        for stale in ("results.json", "metrics.json", "researchpilot-environment.json"):
            (target / stale).unlink(missing_ok=True)
        data_path = port.context.get("dataset_path")
        if data_path:
            (target / "inputs").mkdir(exist_ok=True)
            shutil.copy2(data_path, target / "inputs" / "dataset.csv")
        # This trusted wrapper records the actual container versions alongside
        # results; reproduction requirements never infer host package versions.
        wrapper = target / "_researchpilot_execute.py"
        wrapper.write_text(
            "import importlib.metadata, json, platform, runpy, sys\n"
            "from pathlib import Path\n"
            "entry = sys.argv[1]; sys.argv = [entry] + sys.argv[2:]\n"
            "try:\n    runpy.run_path(entry, run_name='__main__')\n"
            "finally:\n"
            "    names = ('numpy','scipy','pandas','scikit-learn','matplotlib','Pillow')\n"
            "    packages = {}\n"
            "    for name in names:\n"
            "        try: packages[name] = importlib.metadata.version(name)\n"
            "        except importlib.metadata.PackageNotFoundError: pass\n"
            "    Path('researchpilot-environment.json').write_text(json.dumps({'python':platform.python_version(),'packages':packages},indent=2))\n",
            encoding="utf-8",
        )
        payload = {
            "project_dir": str(target),
            "entry_point": wrapper.name,
            "timeout_seconds": max(1, int(timeout_sec)),
        }
        payload["args"] = [entry_point] + list(args or [])
        if env_overrides:
            payload["env_overrides"] = env_overrides
        value = port.request("execute", payload)
        self._run_counter += 1
        (self.workdir / f"execution-{self._run_counter:03d}.json").write_text(
            json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        # Optimizer scalar metrics derive from executed stdout. Structured result
        # records remain in the executed project and are never synthesized here.
        returncode = int(value["returncode"])
        stderr = value.get("stderr", "")
        try:
            metrics = execution_metrics(value)
        except InvalidMeasurement as exc:
            metrics = {}
            returncode = returncode or 1
            stderr += f"\nInvalidMeasurement: {exc}"
        return SandboxResult(
            returncode=returncode,
            stdout=value.get("stdout", ""),
            stderr=stderr,
            elapsed_sec=float(value.get("elapsed_seconds", 0)),
            metrics=metrics,
            timed_out=bool(value.get("timed_out") or value.get("cancelled")),
        )


def create_sandbox(config, workdir):
    if config.mode != "docker":
        raise RuntimeError("Only the parent-owned isolated CPU backend is available")
    return PortSandbox(config, workdir)
