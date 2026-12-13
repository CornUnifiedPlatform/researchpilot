#!/usr/bin/env python3
"""Run a scientific experiment script in an isolated environment and emit a verifiable receipt."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

SAFE_ENV_KEYS = ("PATH", "LANG", "LC_ALL", "PYTHONUTF8", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_finite_json(value: Any, path: str = "$") -> list[str]:
    problems: list[str] = []
    if isinstance(value, dict):
        for k, v in value.items():
            problems.extend(_check_finite_json(v, f"{path}.{k}"))
    elif isinstance(value, list):
        for idx, v in enumerate(value):
            problems.extend(_check_finite_json(v, f"{path}[{idx}]"))
    elif isinstance(value, float) and not math.isfinite(value):
        problems.append(f"Non-finite float at {path}: {value}")
    return problems


def _build_sanitized_env() -> dict[str, str]:
    env = {k: os.environ[k] for k in SAFE_ENV_KEYS if k in os.environ}
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("OMP_NUM_THREADS", "1")
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    return env


def run_experiment(
    script_path: Path,
    workdir: Path,
    *,
    mode: str = "subprocess",
    image: str = "python:3.12-slim",
    timeout: int = 120,
    memory: str = "2g",
    cpus: str = "2",
    results_file: str = "results.json",
) -> dict[str, Any]:
    """Execute script in isolated mode, validate results.json, and return receipt."""
    script_path = script_path.resolve()
    workdir = workdir.resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    target_script = workdir / script_path.name
    if target_script != script_path:
        shutil.copy2(script_path, target_script)

    if mode == "docker":
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=256m",
            "--memory",
            memory,
            "--cpus",
            str(cpus),
            "--pids-limit",
            "128",
            "-v",
            f"{workdir}:/workspace:rw",
            "-w",
            "/workspace",
            image,
            "python3",
            target_script.name,
        ]
        env = None
    elif mode == "subprocess":
        cmd = [sys.executable, str(target_script)]
        env = _build_sanitized_env()
    else:
        raise ValueError(f"Unsupported mode: {mode}")

    started = time.monotonic()
    status = "ok"
    exit_code = 0
    stdout = ""
    stderr = ""
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(workdir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        exit_code = proc.returncode
        stdout = proc.stdout
        stderr = proc.stderr
        if exit_code != 0:
            status = "failed"
    except subprocess.TimeoutExpired as exc:
        status = "timeout"
        exit_code = -1
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
    wall_time = round(time.monotonic() - started, 4)

    metrics_path = workdir / results_file
    metrics_valid = False
    metrics_errors: list[str] = []
    if metrics_path.is_file():
        try:
            parsed_metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
            metrics_errors = _check_finite_json(parsed_metrics)
            metrics_valid = len(metrics_errors) == 0
        except Exception as exc:
            metrics_errors = [f"Failed to parse {results_file}: {exc}"]
    else:
        metrics_errors = [f"Missing expected metrics file: {results_file}"]

    artifacts: list[dict[str, Any]] = []
    for item in sorted(workdir.rglob("*")):
        if item.is_file() and item.name != "execution_receipt.json":
            artifacts.append(
                {
                    "path": str(item.relative_to(workdir)),
                    "size_bytes": item.stat().st_size,
                    "sha256": _sha256_file(item),
                }
            )

    receipt: dict[str, Any] = {
        "status": status,
        "mode": mode,
        "script": target_script.name,
        "exit_code": exit_code,
        "wall_time_sec": wall_time,
        "metrics_file": results_file,
        "metrics_valid": metrics_valid,
        "metrics_errors": metrics_errors,
        "artifacts": artifacts,
        "stdout_tail": stdout[-2000:],
        "stderr_tail": stderr[-2000:],
    }
    (workdir / "execution_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute a reproducible isolated experiment.")
    parser.add_argument("--script", required=True, help="Path to Python experiment script")
    parser.add_argument(
        "--workdir", required=True, help="Working directory for outputs and receipt"
    )
    parser.add_argument("--mode", choices=["subprocess", "docker"], default="subprocess")
    parser.add_argument(
        "--image", default="researchpilot-cpu:1", help="Docker image for docker mode"
    )
    parser.add_argument("--timeout", type=int, default=120, help="Execution timeout in seconds")
    parser.add_argument("--memory", default="2g", help="Container memory limit")
    parser.add_argument("--cpus", default="2", help="Container CPU quota")
    parser.add_argument(
        "--results-file", default="results.json", help="Expected JSON metrics filename"
    )
    parsed = parser.parse_args(argv)

    receipt = run_experiment(
        Path(parsed.script),
        Path(parsed.workdir),
        mode=parsed.mode,
        image=parsed.image,
        timeout=parsed.timeout,
        memory=parsed.memory,
        cpus=parsed.cpus,
        results_file=parsed.results_file,
    )
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if receipt["status"] == "ok" and receipt["metrics_valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
