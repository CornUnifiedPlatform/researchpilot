"""Async parent for one trusted, credential-free scientific stage process."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import signal
import struct
import sys
from pathlib import Path

MAX_FRAME = 64 * 1024 * 1024
OPERATIONS = frozenset({"model", "execute", "compile", "publication_prepare", "publication_verify"})


class CoreStageError(RuntimeError):
    def __init__(
        self, message: str, *, code: str = "core_stage_failed", details: dict | None = None
    ):
        self.code = code
        self.details = details or {}
        self.recoverable = True
        super().__init__(message)


def _materialize(context: dict) -> None:
    workspace = Path(context["workspace"]).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    if any(workspace.iterdir()):
        raise CoreStageError(
            "Attempt workspace must be new and empty", code="attempt_workspace_not_empty"
        )
    from researchclaw.pipeline.stages import Stage

    stage_numbers = {s.name.lower(): int(s) for s in Stage}
    seen: set[Path] = set()
    for item in context.get("inputs", []):
        stage = item["stage"]
        if stage not in stage_numbers:
            raise CoreStageError("Unknown input stage", code="invalid_stage_dependency")
        source = Path(item["path"])
        if source.is_symlink() or not source.is_file():
            raise CoreStageError(
                "Input must be a registered regular file", code="invalid_stage_dependency"
            )
        rel = Path(item["relative_path"])
        prefix = f"stage-{stage_numbers[stage]:02d}"
        if rel.parts and rel.parts[0] == prefix:
            rel = Path(*rel.parts[1:])
        if rel.is_absolute() or ".." in rel.parts or not rel.parts:
            raise CoreStageError("Invalid input relative path", code="invalid_stage_dependency")
        target = workspace / prefix / rel
        target.resolve().relative_to(workspace)
        if target in seen:
            raise CoreStageError("Ambiguous duplicate input file", code="invalid_stage_dependency")
        seen.add(target)
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise CoreStageError(
                "Dependency changed after selection", code="dependency_hash_mismatch"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    if recovery := context.get("code_recovery"):
        _materialize_code_recovery(context, recovery, workspace, seen)
    if recovery := context.get("refinement_recovery"):
        _materialize_refinement_recovery(context, recovery, workspace, seen)
    if recovery := context.get("analysis_recovery"):
        for item in recovery["files"]:
            relative = Path(item["relative_path"])
            if relative.as_posix() != "analysis.md" and not (
                relative.parent == Path("perspectives") and relative.suffix == ".md"
            ) and relative.as_posix() not in {
                "charts/recovered-executed_figure_review_input.json",
                "charts/recovered-executed_figure_review_response.json",
            }:
                raise CoreStageError(
                    "Invalid analysis checkpoint", code="invalid_analysis_recovery"
                )
            source = Path(item["path"])
            target = workspace / "stage-14" / relative
            if (source.is_symlink() or any(p.is_symlink() for p in source.parents)
                    or target in seen):
                raise CoreStageError(
                    "Invalid analysis checkpoint", code="invalid_analysis_recovery"
                )
            data = source.read_bytes()
            if hashlib.sha256(data).hexdigest() != item["sha256"]:
                raise CoreStageError("Analysis changed", code="analysis_recovery_hash_mismatch")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            seen.add(target)
        (workspace / "stage-14/analysis-recovery.json").write_text(json.dumps({
            "source_execution_id": recovery["source_execution_id"],
            "files": recovery["files"], "figure_review_reused": False,
        }))
    # Uploaded data is materialized separately, never made available by broad mounts.
    if context.get("dataset_path"):
        source = Path(context["dataset_path"])
        if source.is_symlink() or not source.is_file():
            raise CoreStageError("Selected dataset is not a regular file", code="invalid_dataset")
        data = source.read_bytes()
        target = workspace / "inputs" / "dataset.csv"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        context["dataset_path"] = str(target)
        context["dataset_sha256"] = hashlib.sha256(data).hexdigest()
        context["dataset_description"] = (
            "CSV data is supplied in experiment project as inputs/dataset.csv. "
            f"Target column: {context.get('target_column', '')}. Use this exact local file."
        )


def _materialize_refinement_recovery(context, recovery, workspace, seen):
    option = context.get("options", {}).get("refinement_resume", {})
    source = Path(recovery["path"])
    expected_option = {
        "response_file": "stage-13/recovered-response.jsonl",
        "source_execution_id": recovery.get("source_execution_id"),
        "sha256": recovery.get("sha256"),
    }
    if recovery.get("expected_source_sha256"):
        expected_option["expected_source_sha256"] = recovery["expected_source_sha256"]
    if (
        context.get("stage") != "iterative_refine"
        or option != expected_option
        or source.is_symlink() or any(parent.is_symlink() for parent in source.parents)
        or not source.is_file()
    ):
        raise CoreStageError(
            "Invalid refinement recovery manifest", code="invalid_refinement_recovery"
        )
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != recovery["sha256"]:
        raise CoreStageError(
            "Saved refinement response changed", code="refinement_recovery_hash_mismatch"
        )
    if prior := recovery.get("prior_response"):
        inherited = Path(prior["path"])
        if (inherited != source.parent / "recovered-response.jsonl"
                or inherited.is_symlink() or not inherited.is_file()
                or hashlib.sha256(inherited.read_bytes()).hexdigest() != prior["sha256"]):
            raise CoreStageError("Prior refinement source changed",
                                 code="refinement_recovery_hash_mismatch")
        data = inherited.read_bytes().rstrip() + b"\n" + data
        option["sha256"] = hashlib.sha256(data).hexdigest()
    if files := recovery.get("files"):
        blocks = []
        names = set()
        previous_stage = source.parent.resolve()
        for item in files:
            path, name = Path(item["path"]), item["relative_path"]
            relative = Path(name)
            if (name in names or relative.is_absolute() or ".." in relative.parts
                    or relative.suffix != ".py" or path.is_symlink()
                    or any(parent.is_symlink() for parent in path.parents)
                    or not path.resolve().is_relative_to(previous_stage)
                    or not path.is_file()
                    or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]):
                raise CoreStageError("Saved refinement draft changed",
                                     code="refinement_recovery_hash_mismatch")
            names.add(name)
            blocks.append(f"```filename:{name}\n{path.read_text(encoding='utf-8')}\n```")
        if "main.py" not in names:
            raise CoreStageError(
                "Refinement draft requires main.py", code="invalid_refinement_recovery"
            )
        data = (json.dumps({"operation": "model", "result": {
            "content": "\n\n".join(blocks), "finish_reason": "stop",
        }}, ensure_ascii=False) + "\n").encode("utf-8")
        option["sha256"] = hashlib.sha256(data).hexdigest()
    target = workspace / option["response_file"]
    if target in seen:
        raise CoreStageError(
            "Duplicate refinement recovery input", code="invalid_refinement_recovery"
        )
    seen.add(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def _materialize_code_recovery(context: dict, recovery: dict, workspace: Path, seen: set) -> None:
    """Copy a source-only checkpoint; the worker must execute and review it again."""
    files = recovery.get("files", [])
    option = context.get("options", {}).get("code_generation_resume", {})
    expected = {item["relative_path"]: item["sha256"] for item in files}
    if (
        context.get("stage") != "code_generation"
        or not files
        or len(expected) != len(files)
        or "main.py" not in expected
        or option != {
            "project_dir": "stage-10/recovered-code",
            "source_execution_id": recovery.get("source_execution_id"),
            "input_sha256": expected,
        }
    ):
        raise CoreStageError("Invalid code recovery manifest", code="invalid_code_recovery")
    project = workspace / "stage-10" / "recovered-code"
    for item in files:
        relative = Path(item["relative_path"])
        source = Path(item["path"])
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or relative.suffix != ".py"
            or source.is_symlink()
            or any(parent.is_symlink() for parent in source.parents)
            or not source.is_file()
        ):
            raise CoreStageError("Invalid recovery source path", code="invalid_code_recovery")
        target = project / relative
        if target in seen:
            raise CoreStageError("Duplicate recovery source path", code="invalid_code_recovery")
        seen.add(target)
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise CoreStageError(
                "Saved code changed after selection", code="code_recovery_hash_mismatch"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (workspace / "stage-10" / "code-recovery.json").write_text(
        json.dumps(
            {**option, "requires_fresh_execution_and_review": True},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


class _AsyncPipeChannel:
    def __init__(self, read_fd: int, write_fd: int):
        self.read_fd = read_fd
        self.write_fd = write_fd
        os.set_blocking(read_fd, False)
        os.set_blocking(write_fd, False)

    async def _ready(self, descriptor, *, write=False):
        loop = asyncio.get_running_loop()
        future = loop.create_future()

        def ready():
            if not future.done():
                future.set_result(None)

        add = loop.add_writer if write else loop.add_reader
        remove = loop.remove_writer if write else loop.remove_reader
        add(descriptor, ready)
        try:
            await future
        finally:
            remove(descriptor)

    async def read(self, size):
        while True:
            try:
                return os.read(self.read_fd, size)
            except BlockingIOError:
                await self._ready(self.read_fd)

    async def write(self, data):
        view = memoryview(data)
        while view:
            try:
                count = os.write(self.write_fd, view)
                view = view[count:]
            except BlockingIOError:
                await self._ready(self.write_fd, write=True)

    def close(self):
        os.close(self.read_fd)
        os.close(self.write_fd)


async def _receive(channel) -> dict:
    async def exact(length):
        data = bytearray()
        while len(data) < length:
            chunk = await channel.read(length - len(data))
            if not chunk:
                raise EOFError("Scientific worker closed the IPC channel")
            data.extend(chunk)
        return bytes(data)

    length = struct.unpack("!I", await exact(4))[0]
    if not 0 < length <= MAX_FRAME:
        raise CoreStageError("Invalid private frame length", code="invalid_worker_frame")
    value = json.loads(await exact(length))
    if not isinstance(value, dict):
        raise CoreStageError("Invalid private frame", code="invalid_worker_frame")
    return value


async def _send(channel, value: dict) -> None:
    body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    if len(body) > MAX_FRAME:
        raise CoreStageError(
            "Scientific payload exceeds frame limit", code="worker_frame_too_large"
        )
    await channel.write(struct.pack("!I", len(body)) + body)


class AutoResearchClawAdapter:
    """Each call owns/reaps its child and exposes only typed parent operations."""

    def __init__(
        self, *, worker_module: str = "researchclaw.worker", termination_seconds: float = 3
    ):
        self.worker_module = worker_module
        self.termination_seconds = termination_seconds

    async def run_stage(self, context: dict, request, cancelled) -> dict:
        context = json.loads(json.dumps(context, allow_nan=False))
        _materialize(context)
        workspace = Path(context["workspace"]).resolve()
        child_read, parent_write = os.pipe()
        parent_read, child_write = os.pipe()
        parent = _AsyncPipeChannel(parent_read, parent_write)
        clean_env = {
            "PATH": os.defpath,
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "PYTHONUNBUFFERED": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": str(workspace / ".worker-home"),
            "MPLCONFIGDIR": str(workspace / ".worker-home" / "matplotlib"),
        }
        (workspace / ".worker-home").mkdir()
        diagnostics = workspace / "worker-stderr.log"
        process = None
        active: asyncio.Task | None = None
        last_request_id = 0
        try:
            with diagnostics.open("wb") as log:
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    self.worker_module,
                    str(child_read),
                    str(child_write),
                    pass_fds=(child_read, child_write),
                    cwd=workspace,
                    env=clean_env,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                )
                os.close(child_read)
                os.close(child_write)
                child_read = child_write = -1
                await _send(parent, {"type": "context", "context": context})
                stage_timeout = context.get("options", {}).get("stage_timeout_seconds")
                # Model and execution requests own their task-configured deadlines.
                # A separate implicit stage deadline would cut those requests short.
                deadline = (
                    asyncio.get_running_loop().time() + max(60, int(stage_timeout))
                    if stage_timeout is not None else None
                )

                async def monitored(awaitable):
                    nonlocal active
                    active = asyncio.create_task(awaitable)
                    while not active.done():
                        if cancelled():
                            raise asyncio.CancelledError("Research stage cancelled")
                        if deadline is not None and asyncio.get_running_loop().time() >= deadline:
                            raise CoreStageError(
                                "Stage execution exceeded deadline", code="core_stage_timeout"
                            )
                        await asyncio.wait({active}, timeout=0.15)
                    result = await active
                    active = None
                    return result

                while True:
                    frame = await monitored(_receive(parent))
                    if frame.get("type") == "result":
                        result = frame.get("result")
                        if not isinstance(result, dict):
                            raise CoreStageError("Worker returned invalid result")
                        await asyncio.wait_for(process.wait(), timeout=5)
                        if process.returncode:
                            raise CoreStageError("Scientific worker exited unsuccessfully")
                        for output in result.get("outputs", []):
                            path = Path(output["path"])
                            path.resolve().relative_to(workspace)
                            if path.is_symlink() or not path.is_file():
                                raise CoreStageError(
                                    "Worker output is not a regular contained file"
                                )
                        return result
                    if frame.get("type") == "error":
                        error = frame.get("error", {})
                        raise CoreStageError(
                            error.get("message", "Scientific stage failed"),
                            code=error.get("code", "core_stage_failed"),
                            details=error,
                        )
                    identity = frame.get("id")
                    if (
                        frame.get("type") != "request"
                        or not isinstance(identity, int)
                        or identity <= last_request_id
                    ):
                        raise CoreStageError(
                            "Invalid worker request identity", code="invalid_worker_frame"
                        )
                    last_request_id = identity
                    operation, payload = frame.get("operation"), frame.get("payload")
                    if operation not in OPERATIONS or not isinstance(payload, dict):
                        raise CoreStageError(
                            "Unsupported worker operation", code="invalid_worker_operation"
                        )
                    # Parent runtime additionally validates execution identity and
                    # operation-specific mounts. No worker file path is trusted.
                    try:
                        value = await monitored(request(operation, payload))
                        await _send(parent, {"type": "response", "id": identity, "result": value})
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        error = {
                            "code": getattr(exc, "code", "parent_operation_failed"),
                            "message": str(exc),
                        }
                        if hasattr(exc, "restart_from"):
                            error["restart_from"] = exc.restart_from
                        if callable(getattr(exc, "as_result", None)):
                            error["result"] = exc.as_result()
                        await _send(parent, {"type": "response", "id": identity, "error": error})
        finally:
            if active is not None and not active.done():
                active.cancel()
                try:
                    await asyncio.wait_for(active, timeout=self.termination_seconds)
                except (asyncio.CancelledError, TimeoutError, Exception):
                    pass
            parent.close()
            for descriptor in (child_read, child_write):
                if descriptor >= 0:
                    os.close(descriptor)
            if process is not None and process.returncode is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    await asyncio.wait_for(process.wait(), timeout=self.termination_seconds)
                except TimeoutError:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    await process.wait()
