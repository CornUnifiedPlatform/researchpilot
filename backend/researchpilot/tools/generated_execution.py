"""Fail-closed, offline CPU execution for generated programs and documents.

The API process owns the Docker handle. Inputs are copied into a private read-only
mount; programs write only to a size-limited container tmpfs. A trusted helper
stops surviving generated processes before collecting regular files, then the
service removes the container (including descendants).
There is deliberately no local Python, shell, or compiler execution fallback.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import shutil
import signal
import stat
import tarfile
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

from researchpilot.config import Settings

_POLICY = "cpu-offline-v1"
_HELPER = "/opt/researchpilot-runner.py"
_MAX_FILES = 10_000
_INPUT_MTIME = 946_684_800  # Distinguish copied inputs from even identical rewritten outputs.
_DENIED_NAMES = {".env", ".git", ".aws", ".ssh", ".docker", ".venv", "venv"}
_ENV_ALLOWLIST = {"SEED", "RANDOM_SEED", "PYTHONHASHSEED"}
_CLI_ENV = {
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "HOME": "/nonexistent",
    "DOCKER_CONFIG": "/nonexistent",
    "LANG": "C.UTF-8",
}


class IsolationError(RuntimeError):
    """An actionable runtime failure; callers must never fall back to the host."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.recoverable = True


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _contained(root: Path, value: Any, *, directory: bool = False) -> Path:
    if not isinstance(value, (str, Path)) or not str(value):
        raise IsolationError("invalid_execution_path", "A nonempty workspace path is required.")
    raw = Path(value)
    path = raw if raw.is_absolute() else root / raw
    try:
        relative = path.relative_to(root)
        resolved = path.resolve(strict=True)
        resolved.relative_to(root)
    except (ValueError, OSError) as exc:
        raise IsolationError(
            "invalid_execution_path", "Path must exist inside the attempt."
        ) from exc
    cursor = root
    for part in relative.parts:
        cursor /= part
        if part in {"..", "."} or cursor.is_symlink():
            raise IsolationError(
                "invalid_execution_path", "Symlinks and parent paths are forbidden."
            )
    if directory and not resolved.is_dir():
        raise IsolationError("invalid_execution_path", "Expected a project directory.")
    return resolved


class GeneratedExecutionService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.image = getattr(settings, "execution_image", "researchpilot-cpu:1")
        self.docker = getattr(settings, "docker_binary", "docker")
        self.timeout = int(getattr(settings, "execution_timeout_seconds", 1200))
        self.memory_mb = int(getattr(settings, "execution_memory_mb", 2048))
        self.cpus = float(getattr(settings, "execution_cpus", 2.0))
        self.pids = int(getattr(settings, "execution_pids", 128))
        self.output_bytes = int(getattr(settings, "execution_output_mb", 1024)) * 1024 * 1024
        self.max_output = int(getattr(settings, "execution_max_output_chars", 16 * 1024 * 1024))
        if (
            self.timeout < 1
            or self.memory_mb < 128
            or not 0 < self.cpus <= 64
            or not 16 <= self.pids <= 4096
            or self.output_bytes < 1024 * 1024
            or self.max_output < 1024
        ):
            raise ValueError("Invalid generated execution limits")

    def _limits(
        self, *, lifetime_process: bool = False, timeout: float | None = None
    ) -> list[str]:
        cpu_seconds = math.ceil(self.timeout if timeout is None else timeout)
        return [
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--user=0:0" if lifetime_process else "--user=65534:65534",
            "--init",
            f"--cpus={self.cpus}",
            f"--memory={self.memory_mb}m",
            f"--memory-swap={self.memory_mb}m",
            f"--pids-limit={self.pids}",
            "--ulimit=nofile=256:256",
            "--ulimit=core=0:0",
            f"--ulimit=fsize={self.output_bytes}:{self.output_bytes}",
            f"--ulimit=cpu={cpu_seconds}:{cpu_seconds + 1}",
            "--ipc=none",
            "--log-driver=none",
            f"--tmpfs=/work:rw,nosuid,nodev,noexec,size={self.output_bytes},mode=1777",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=134217728,mode=1777",
            "--workdir=/work",
            "--env=HOME=/tmp",
            "--env=MPLBACKEND=Agg",
            "--env=PYTHONDONTWRITEBYTECODE=1",
            "--env=PYTHONUNBUFFERED=1",
            "--env=OMP_NUM_THREADS=1",
            "--env=OPENBLAS_NUM_THREADS=1",
            "--env=MKL_NUM_THREADS=1",
            "--env=NUMEXPR_NUM_THREADS=1",
            "--env=NUMBA_NUM_THREADS=1",
            "--env=CUDA_VISIBLE_DEVICES=",
            "--env=XDG_CACHE_HOME=/tmp/cache",
            "--env=MPLCONFIGDIR=/tmp/matplotlib",
            "--env=TEXMFVAR=/tmp/texmf-var",
            "--env=TEXMFCONFIG=/tmp/texmf-config",
            "--env=openin_any=p",
            "--env=openout_any=p",
            "--env=shell_escape=f",
        ]

    async def _command(
        self,
        args: list[str],
        *,
        timeout: float = 30,
        cancelled: Callable[[], bool] = lambda: False,
        binary_output: Path | None = None,
        max_bytes: int | None = None,
    ) -> dict:
        """Bound CLI output in memory/disk, killing the CLI process group on exit."""
        try:
            process = await asyncio.create_subprocess_exec(
                self.docker,
                "--host=unix:///var/run/docker.sock",
                *args,
                env=_CLI_ENV,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
        except (OSError, ValueError) as exc:
            raise IsolationError(
                "isolation_unavailable", "Docker is unavailable; install/configure the CPU runtime."
            ) from exc
        start = time.monotonic()
        overflow = False
        captured: dict[str, bytes] = {}

        async def drain(stream: asyncio.StreamReader, name: str) -> None:
            nonlocal overflow
            cap = max_bytes if binary_output and name == "stdout" else self.max_output
            count = 0
            data = bytearray()
            destination = binary_output.open("wb") if binary_output and name == "stdout" else None
            try:
                while chunk := await stream.read(16_384):
                    take = min(len(chunk), max(0, int(cap) - count))
                    if destination:
                        destination.write(chunk[:take])
                    else:
                        data.extend(chunk[:take])
                    count += len(chunk)
                    if count > int(cap):
                        overflow = True
                captured[name] = bytes(data)
            finally:
                if destination:
                    destination.close()

        readers = [
            asyncio.create_task(drain(process.stdout, "stdout")),
            asyncio.create_task(drain(process.stderr, "stderr")),
        ]
        waiter = asyncio.create_task(process.wait())
        timed_out = stopped = False
        try:
            while not waiter.done():
                timed_out = time.monotonic() - start >= timeout
                stopped = bool(cancelled())
                if timed_out or stopped or overflow:
                    break
                await asyncio.wait({waiter}, timeout=0.05)
        finally:
            if process.returncode is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            await asyncio.wait_for(waiter, timeout=5)
            await asyncio.wait_for(asyncio.gather(*readers), timeout=5)
        return {
            "returncode": process.returncode if not overflow else -1,
            "stdout": captured.get("stdout", b"").decode("utf-8", "replace"),
            "stderr": captured.get("stderr", b"").decode("utf-8", "replace"),
            "elapsed_seconds": round(time.monotonic() - start, 6),
            "timed_out": timed_out,
            "cancelled": stopped,
            "output_limit_exceeded": overflow,
        }

    async def _image_id(self) -> str:
        result = await self._command(
            [
                "image",
                "inspect",
                "--format",
                '{{.Id}} {{index .Config.Labels "org.researchpilot.execution-policy"}}',
                self.image,
            ]
        )
        if result["returncode"] != 0:
            raise IsolationError(
                "isolation_unavailable",
                "CPU image or Docker daemon unavailable. Build deploy/containers/Dockerfile "
                "and configure RESEARCHPILOT_EXECUTION_IMAGE; no host fallback is allowed.",
            )
        try:
            image_id, policy = result["stdout"].strip().split()
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
                raise ValueError("Invalid image ID")
            if policy != _POLICY:
                raise ValueError("Unknown image policy")
        except (ValueError, KeyError, TypeError) as exc:
            raise IsolationError(
                "isolation_unavailable", "CPU image policy is not configured."
            ) from exc
        return image_id

    async def preflight(self) -> dict:
        name = "researchpilot-preflight-" + uuid.uuid4().hex
        try:
            image_id = await self._image_id()
            result = await self._command(
                [
                    "run",
                    "--rm",
                    "--pull=never",
                    "--name",
                    name,
                    *self._limits(),
                    "--entrypoint=python",
                    image_id,
                    _HELPER,
                    "ready",
                ],
                timeout=45,
            )
            if result["returncode"] != 0:
                raise IsolationError(
                    "isolation_unavailable",
                    "The restricted CPU/TeX runtime probe failed: " + result["stderr"][:500],
                )
            return {
                "ready": True,
                "runtime": "docker",
                "image_id": image_id,
                "policy": _POLICY,
                "versions": json.loads(result["stdout"]),
            }
        except (IsolationError, ValueError) as exc:
            return {
                "ready": False,
                "runtime": "docker",
                "error": {
                    "code": getattr(exc, "code", "isolation_unavailable"),
                    "message": str(exc),
                    "recoverable": True,
                },
            }
        finally:
            try:
                await self._command(["rm", "--force", name], timeout=10)
            except IsolationError:
                pass

    def _stage_inputs(self, project: Path, target: Path) -> dict[str, str]:
        manifest: dict[str, str] = {}
        total = 0
        for parent, directories, files in os.walk(project, followlinks=False):
            for name in directories + files:
                path = Path(parent) / name
                relative = path.relative_to(project)
                if name in _DENIED_NAMES or name.startswith(".env."):
                    raise IsolationError(
                        "unsafe_execution_input", "Private/runtime files in project."
                    )
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or not (
                    stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)
                ):
                    raise IsolationError(
                        "unsafe_execution_input", "Only regular input files allowed."
                    )
                if stat.S_ISREG(info.st_mode):
                    if info.st_nlink != 1:
                        raise IsolationError(
                            "unsafe_execution_input", "Hardlinked input is forbidden."
                        )
                    total += info.st_size
                    if total > self.output_bytes // 2 or len(manifest) >= _MAX_FILES:
                        raise IsolationError(
                            "execution_input_limit", "Project exceeds input limits."
                        )
                    destination = target / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, destination, follow_symlinks=False)
                    destination.chmod(0o644)
                    os.utime(destination, (_INPUT_MTIME, _INPUT_MTIME))
                    manifest[relative.as_posix()] = _digest(destination)
        return manifest

    def _import_outputs(
        self,
        archive: Path,
        project: Path,
        staging: Path,
        *,
        written: list[str] | None = None,
    ) -> dict[str, str]:
        manifest: dict[str, str] = {}
        total = 0
        with tarfile.open(archive, "r:") as bundle:
            for member in bundle:
                name = PurePosixPath(member.name)
                if name.is_absolute() or ".." in name.parts or len(name.parts) > 32:
                    raise IsolationError("unsafe_execution_output", "Output path escapes project.")
                if member.isdir():
                    continue
                if not member.isfile() or any(part in _DENIED_NAMES for part in name.parts):
                    raise IsolationError(
                        "unsafe_execution_output", "Nonregular/private output rejected."
                    )
                if not name.parts or name.as_posix() in manifest:
                    raise IsolationError(
                        "unsafe_execution_output", "Duplicate output path rejected."
                    )
                total += member.size
                if member.size < 0 or total > self.output_bytes or len(manifest) >= _MAX_FILES:
                    raise IsolationError(
                        "execution_output_limit", "Output exceeds resource limits."
                    )
                target = staging.joinpath(*name.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                stream = bundle.extractfile(member)
                if stream is None:
                    raise IsolationError("unsafe_execution_output", "Output has no file content.")
                with stream, target.open("wb") as destination:
                    shutil.copyfileobj(stream, destination, length=65_536)
                manifest[name.as_posix()] = _digest(target)
                if written is not None and member.mtime != _INPUT_MTIME:
                    written.append(name.as_posix())
        # Validate the complete archive before changing any project file.
        for name in manifest:
            destination = project / name
            cursor = project
            for part in Path(name).parts:
                cursor /= part
                if cursor.is_symlink():
                    raise IsolationError(
                        "unsafe_execution_output", "Symlink at output destination."
                    )
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists() and not destination.is_file():
                raise IsolationError("unsafe_execution_output", "Output conflicts with directory.")
        for name in manifest:
            source, destination = staging / name, project / name
            shutil.copyfile(source, destination, follow_symlinks=False)
            destination.chmod(0o644)
        return manifest

    def _timeout(self, payload: dict) -> float:
        value = payload.get("timeout_seconds", self.timeout)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise IsolationError("invalid_execution_request", "Timeout must be a positive number.")
        if not math.isfinite(value) or value <= 0:
            raise IsolationError(
                "invalid_execution_request", "Timeout must be finite and positive."
            )
        return float(value)

    async def _execute(
        self,
        project: Path,
        command: list[str],
        payload: dict,
        cancelled: Callable[[], bool],
    ) -> dict:
        timeout = self._timeout(payload)
        if cancelled():
            return {
                "returncode": -1,
                "stdout": "",
                "stderr": "Cancelled before execution.",
                "elapsed_seconds": 0.0,
                "timeout_seconds": timeout,
                "timed_out": False,
                "cancelled": True,
                "artifacts": [],
            }
        image_id = await self._image_id()
        name = "researchpilot-exec-" + uuid.uuid4().hex
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="researchpilot-isolation-") as temporary:
            temporary_root = Path(temporary)
            inputs = temporary_root / "input"
            inputs.mkdir(mode=0o755)
            input_manifest = self._stage_inputs(project, inputs)
            archive = temporary_root / "output.tar"
            staged_outputs = temporary_root / "outputs"
            staged_outputs.mkdir()
            overrides = payload.get("env_overrides") or {}
            if not isinstance(overrides, dict) or any(
                key not in _ENV_ALLOWLIST
                or not isinstance(value, (str, int))
                or len(str(value)) > 64
                or "\x00" in str(value)
                for key, value in overrides.items()
            ):
                raise IsolationError(
                    "invalid_execution_request", "Environment override not allowed."
                )
            env_args = [f"--env={key}={value}" for key, value in sorted(overrides.items())]
            try:
                created = await self._command(
                    [
                        "run",
                        "--detach",
                        "--rm",
                        "--pull=never",
                        "--name",
                        name,
                        *self._limits(lifetime_process=True, timeout=timeout),
                        *env_args,
                        "--mount",
                        f"type=bind,src={inputs},dst=/input,readonly,bind-propagation=rprivate",
                        "--entrypoint=sleep",
                        image_id,
                        # A non-signallable, capability-free root sleep bounds
                        # container life even if the host service is killed.
                        str(math.ceil(timeout) + 90),
                    ]
                )
                if created["returncode"] != 0:
                    raise IsolationError(
                        "isolation_unavailable",
                        "Cannot start restricted runtime: " + created["stderr"][:500],
                    )
                prepared = await self._command(
                    [
                        "exec",
                        "--user=65534:65534",
                        name,
                        "python",
                        _HELPER,
                        "prepare",
                    ],
                    cancelled=cancelled,
                )
                if prepared["returncode"] != 0:
                    if prepared["cancelled"]:
                        return {**prepared, "timeout_seconds": timeout, "artifacts": []}
                    raise IsolationError(
                        "execution_prepare_failed",
                        "Cannot stage isolated inputs: " + prepared["stderr"][:500],
                    )
                result = await self._command(
                    ["exec", "--user=65534:65534", name, *command],
                    timeout=timeout,
                    cancelled=cancelled,
                )
                result["timeout_seconds"] = timeout
                result["artifacts"] = []
                if result.get("output_limit_exceeded"):
                    result["failure_code"] = "execution_log_limit"
                    result["failure_message"] = (
                        f"实验日志超过当前捕获容量（{self.max_output} 字节）。"
                        "请增加 RESEARCHPILOT_EXECUTION_LOG_BYTES 后重试原代码；"
                        "本次进程被中断，不能用作成功执行证据。"
                    )
                if result["returncode"] and "[Errno 28] No space left on device" in result.get(
                    "stderr", ""
                ):
                    result["failure_code"] = "execution_workspace_full"
                    result["failure_message"] = (
                        f"隔离工作目录空间不足（当前 {self.output_bytes // (1024 * 1024)} MB）。"
                        "请增加 RESEARCHPILOT_EXECUTION_OUTPUT_MB 后重试原代码；"
                        "本次输出不完整，不能用作研究结果。"
                    )
                output_manifest: dict[str, str] = {}
                # Stop orphaned children before snapshotting the tmpfs. docker cp
                # reads the rootfs and cannot collect these ephemeral mount contents.
                if not result["timed_out"] and not result["cancelled"]:
                    lifetime_pid = int(json.loads(prepared["stdout"])["lifetime_pid"])
                    copied = await self._command(
                        [
                            "exec",
                            "--user=65534:65534",
                            name,
                            "python",
                            _HELPER,
                            "collect",
                            str(lifetime_pid),
                        ],
                        timeout=30,
                        binary_output=archive,
                        max_bytes=self.output_bytes + 16 * 1024 * 1024,
                    )
                    if copied["returncode"] != 0 or copied["output_limit_exceeded"]:
                        raise IsolationError(
                            "execution_output_limit", "Cannot collect bounded output."
                        )
                    written: list[str] = []
                    output_manifest = self._import_outputs(
                        archive,
                        project,
                        staged_outputs,
                        written=written,
                    )
                    result["artifacts"] = sorted(written)
                result["elapsed_seconds"] = round(time.monotonic() - started, 6)
                result["provenance"] = {
                    "runtime": "docker",
                    "policy": _POLICY,
                    "image_id": image_id,
                    "container_name": name,
                    "network": "none",
                    "cpus": self.cpus,
                    "memory_mb": self.memory_mb,
                    "pids_limit": self.pids,
                    "workspace_limit_bytes": self.output_bytes,
                    "log_limit_bytes": self.max_output,
                    "input_sha256": input_manifest,
                    "output_sha256": output_manifest,
                }
                return result
            finally:
                # Killing the CLI alone does not stop docker exec or its descendants.
                cleanup = asyncio.create_task(self._command(["rm", "--force", name], timeout=15))
                try:
                    removal = await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    removal = await cleanup
                    raise
                if removal["returncode"] != 0 and "No such container" not in removal["stderr"]:
                    raise IsolationError(
                        "execution_cleanup_failed", "Could not remove execution container."
                    )

    async def run_project(
        self,
        payload: dict,
        *,
        workspace: Path,
        cancelled: Callable[[], bool],
    ) -> dict:
        root = workspace.resolve(strict=True)
        project = _contained(root, payload.get("project_dir"), directory=True)
        entry = payload.get("entry_point", "main.py")
        if not isinstance(entry, str) or Path(entry).is_absolute() or Path(entry).suffix != ".py":
            raise IsolationError(
                "invalid_execution_request", "Entrypoint must be a relative .py file."
            )
        script = _contained(project, entry)
        if not script.is_file():
            raise IsolationError("invalid_execution_request", "Entrypoint must be a file.")
        args = payload.get("args", [])
        if (
            not isinstance(args, list)
            or len(args) > 64
            or any(not isinstance(arg, str) or len(arg) > 4096 or "\x00" in arg for arg in args)
        ):
            raise IsolationError("invalid_execution_request", "Invalid program arguments.")
        result = await self._execute(project, ["python", "-B", entry, *args], payload, cancelled)
        for name in ("metrics.json", "results.json"):
            path = project / name
            if name in result["artifacts"] and path.stat().st_size <= 1024 * 1024:
                try:
                    values = json.loads(path.read_text())
                    if isinstance(values, dict):
                        result["metrics"] = values
                        break
                except (ValueError, UnicodeError):
                    continue
        return result

    async def compile_latex(
        self,
        payload: dict,
        *,
        workspace: Path,
        cancelled: Callable[[], bool],
    ) -> dict:
        root = workspace.resolve(strict=True)
        source = _contained(root, payload.get("source_dir"), directory=True)
        tex_file = payload.get("tex_file", "paper.tex")
        if not isinstance(tex_file, str) or Path(tex_file).name != tex_file:
            raise IsolationError("invalid_execution_request", "Expected a simple .tex filename.")
        tex = _contained(source, tex_file)
        if tex.suffix != ".tex" or not tex.is_file():
            raise IsolationError("invalid_execution_request", "Expected a .tex source file.")
        result = await self._execute(
            source, ["python", _HELPER, "compile", tex_file], payload, cancelled
        )
        pdf = tex.with_suffix(".pdf")
        result["pdf_path"] = None
        if result["returncode"] == 0 and pdf.name in result["artifacts"]:
            with pdf.open("rb") as stream:
                if stream.read(5) == b"%PDF-":
                    result["pdf_path"] = str(pdf)
        log = tex.with_suffix(".log")
        result["log_path"] = str(log) if log.name in result["artifacts"] else None
        combined_log = source / "compilation.log"
        result["compilation_log_path"] = (
            str(combined_log) if combined_log.name in result["artifacts"] else None
        )
        if "compiled-text.txt" in result["artifacts"]:
            result["text_path"] = str(source / "compiled-text.txt")
        if "compiled-info.txt" in result["artifacts"]:
            result["info_path"] = str(source / "compiled-info.txt")
        return result
