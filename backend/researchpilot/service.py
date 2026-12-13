from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .config import Settings
from .schemas import (
    Artifact,
    CommandResult,
    Event,
    Intervention,
    RunCreate,
    RunSettingsPatch,
    RunSnapshot,
    RunStatus,
    StageDecision,
    stage_index,
)
from .storage import SQLiteStore
from .workflow import WORKFLOW_VERSION, RuntimeOutcome, WorkflowConflict

logger = logging.getLogger("researchpilot.service")
_HUMAN_ACK = {
    "en": "Proceed with the current plan without changes.",
    "zh": "继续当前实验方案，无需修改。",
}


class ServiceError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int,
        recoverable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.recoverable = recoverable


class RunPaused(Exception):
    pass


class RunCancelled(Exception):
    pass


class RestartResearch(Exception):
    def __init__(self, restart_from: str, revision: int, instruction: str) -> None:
        super().__init__(restart_from)
        self.restart_from = restart_from
        self.revision = revision
        self.instruction = instruction


@dataclass
class RunControl:
    pause_requested: bool = False
    cancel_requested: bool = False
    abort_signal: Any = None
    pending_interventions: list[Intervention] = field(default_factory=list)
    pending_human_id: str | None = None
    human_prompt: str | None = None
    human_reply: Callable[[str, str], Awaitable[None]] | None = None
    attempt_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def request_pause(self) -> None:
        self.pause_requested = True
        if self.abort_signal is not None:
            self.abort_signal.set("pause")

    def request_cancel(self) -> None:
        self.cancel_requested = True
        if self.abort_signal is not None:
            self.abort_signal.set("stop")


class RunEngine(Protocol):
    async def execute(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: ResearchService,
    ) -> RuntimeOutcome: ...


class ResearchService:
    def __init__(
        self,
        settings: Settings,
        store: SQLiteStore | None = None,
        engine: RunEngine | None = None,
    ) -> None:
        self.settings = settings
        self.store = store or SQLiteStore(settings)
        if engine is None:
            from .agents.research_runtime import ResearchWorkflowEngine

            engine = ResearchWorkflowEngine()
        self.engine = engine
        self._queue: asyncio.Queue[str | None] | None = None
        self._worker: asyncio.Task[None] | None = None
        self._active: dict[str, RunControl] = {}
        self._enqueued: set[str] = set()
        self._started = False
        self._stopping = False

    async def start(self) -> None:
        if self._started:
            return
        self._stopping = False
        recovered = self.store.recover_incomplete()
        for run_id in recovered:
            logger.info("Marked interrupted run %s as paused", run_id)
        self._queue = asyncio.Queue()
        for row in self.store.list_run_rows(1000):
            if (
                row["status"] == RunStatus.QUEUED.value
                and row["workflow_version"] == WORKFLOW_VERSION
            ):
                self._queue.put_nowait(row["id"])
                self._enqueued.add(row["id"])
        self._worker = asyncio.create_task(self._worker_loop(), name="researchpilot-run-worker")
        self._started = True

    async def stop(self) -> None:
        if not self._started:
            return
        self._stopping = True
        for control in self._active.values():
            control.request_pause()
        if self._queue is not None:
            await self._queue.put(None)
        if self._worker is not None:
            try:
                await asyncio.wait_for(self._worker, timeout=15)
            except TimeoutError:
                self._worker.cancel()
                await asyncio.gather(self._worker, return_exceptions=True)
        self._worker = None
        self._queue = None
        self._started = False

    async def _worker_loop(self) -> None:
        assert self._queue is not None
        while True:
            run_id = await self._queue.get()
            self._enqueued.discard(run_id)
            try:
                if run_id is None:
                    return
                row = self.store.get_row(run_id)
                if row is None or row["status"] != RunStatus.QUEUED.value:
                    continue
                await self._execute(run_id)
            finally:
                self._queue.task_done()

    async def _execute(self, run_id: str) -> None:
        if not self.store.claim_run(run_id):
            return
        control = RunControl()
        self._active[run_id] = control
        try:
            snapshot = self.store.get_snapshot(run_id)
            outcome = await self.engine.execute(snapshot, self.store, self.settings, control, self)
            current = self.store.get_snapshot(run_id)
            expected = {
                RuntimeOutcome.WAITING: "waiting_for_user",
                RuntimeOutcome.COMPLETED: "completed",
                RuntimeOutcome.QUEUED: "queued",
                RuntimeOutcome.INTERRUPTED: "paused",
            }
            if control.cancel_requested or current.status == RunStatus.CANCELLED:
                return
            if control.pause_requested or self._stopping:
                self.store.finish_interrupted(run_id, paused=True)
            elif outcome not in expected or current.status.value != expected[outcome]:
                raise ServiceError(
                    "runtime_incomplete",
                    "The research engine returned without a validated durable outcome.",
                    500,
                    True,
                )
            elif outcome == RuntimeOutcome.COMPLETED and current.deliverables.status != "ready":
                raise ServiceError(
                    "publication_not_ready",
                    "Completion requires a verified current PDF and package.",
                    409,
                    True,
                )
        except (RunPaused, RunCancelled):
            self.store.finish_interrupted(run_id, paused=True)
        except asyncio.CancelledError:
            self.store.finish_interrupted(run_id, paused=True)
            raise
        except Exception as exc:
            error = self._safe_error(exc)
            self.store.finish_interrupted(
                run_id,
                error=error.model_dump(),
                paused=control.pause_requested or self._stopping,
                failure_details=getattr(exc, "details", None),
            )
            logger.error("Research run %s failed (%s)", run_id, type(exc).__name__)
        finally:
            self.store.release_execution(run_id, control.attempt_id)
            self._active.pop(run_id, None)
            row = self.store.get_row(run_id)
            if row and row["status"] == "queued" and not self._stopping:
                self._enqueue(run_id)

    def _safe_error(self, error: BaseException):
        from .schemas import RunError

        if isinstance(error, (ServiceError, WorkflowConflict)) or hasattr(error, "code"):
            message = getattr(error, "message", str(error))
            code = error.code
            recoverable = getattr(error, "recoverable", True)
        else:
            message = str(error).strip()
            code = "research_failed"
            recoverable = True

        message = message.strip()
        if self.settings.api_key:
            message = message.replace(self.settings.api_key, "[redacted]")
        message = re.sub(
            r"""(?i)(api[_-]?key|authorization|secret|password)(["']?\s*[:=]\s*)"""
            r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|(?:Bearer\s+)?[^\s,;]+)""",
            r"\1\2[redacted]",
            message,
        )
        message = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "[redacted]", message)
        if not message:
            message = (
                "The research workflow failed. Inspect the saved stage events and resume "
                "after correcting the issue."
            )
        elif len(message) > 4000:
            # Keep the leading cause and final exception after sanitizing the entire
            # message; replacing long diagnostics erased actionable stage failures.
            message = f"{message[:3000]}\n… [message shortened] …\n{message[-900:]}"
        return RunError(
            code=code,
            message=message,
            recoverable=recoverable,
        )

    def create_run(self, request: RunCreate) -> RunSnapshot:
        if request.dataset.startswith("upload:"):
            upload_id = request.dataset[7:]
            if self.store.get_upload(upload_id) is None:
                raise ServiceError("dataset_not_found", "Uploaded dataset was not found.", 404)
        model = request.model or self.settings.preferred_model
        snapshot = self.store.create_run(request, requested_model=model)
        self.store.add_event(
            snapshot.id,
            "run_queued",
            {"topic": request.topic, "dataset": request.dataset},
            revision=snapshot.active_revision,
        )
        self._enqueue(snapshot.id)
        return self.store.get_snapshot(snapshot.id)

    def list_runs(self) -> list[RunSnapshot]:
        return self.store.list_snapshots()

    def get_run(self, run_id: str) -> RunSnapshot:
        try:
            return self.store.get_snapshot(run_id)
        except KeyError as exc:
            raise ServiceError("run_not_found", "Research run was not found.", 404) from exc

    def _workflow_command(self, run_id: str, action: str) -> RunSnapshot:
        self.get_run(run_id)
        try:
            self.store.control_run(run_id, action, active=run_id in self._active)
        except WorkflowConflict as exc:
            raise ServiceError(exc.code, exc.message, 409, True) from exc
        control = self._active.get(run_id)
        if control and action == "pause":
            control.request_pause()
        if control and action == "cancel":
            control.request_cancel()
        snapshot = self.get_run(run_id)
        if snapshot.status == RunStatus.QUEUED:
            self._enqueue(run_id)
        return snapshot

    def pause(self, run_id: str) -> RunSnapshot:
        return self._workflow_command(run_id, "pause")

    async def resume(self, run_id: str, instruction: str | None = None) -> RunSnapshot:
        if instruction and instruction.strip():
            raise ServiceError(
                "explicit_revision_required",
                "Use the stage revise or intervention endpoint to change research inputs.",
                409,
                True,
            )
        return self._workflow_command(run_id, "resume")

    def cancel(self, run_id: str) -> RunSnapshot:
        return self._workflow_command(run_id, "cancel")

    def intervene(self, run_id: str, instruction: str, restart_from: str) -> RunSnapshot:
        snapshot = self.get_run(run_id)
        if snapshot.error and snapshot.error.code == "unsupported_research_scope":
            raise ServiceError(
                "unsupported_research_scope",
                "Create a new run with a supported research topic.",
                409,
            )
        try:
            self.store.revise_run(run_id, restart_from, instruction)
        except WorkflowConflict as exc:
            raise ServiceError(exc.code, exc.message, 409, True) from exc
        control = self._active.get(run_id)
        if control:
            control.request_cancel()
        self._enqueue(run_id)
        return self.get_run(run_id)

    def decide_stage(
        self, run_id: str, stage: str, command: StageDecision, *, revise: bool
    ) -> CommandResult:
        self.get_run(run_id)
        try:
            command_id, replayed = self.store.decide_stage(run_id, stage, command, revise=revise)
        except WorkflowConflict as exc:
            raise ServiceError(exc.code, exc.message, 409, True) from exc
        snapshot = self.get_run(run_id)
        if not replayed and snapshot.status == RunStatus.QUEUED:
            self._enqueue(run_id)
        return CommandResult(command_id=command_id, replayed=replayed, run=snapshot)

    def clone_run(self, run_id: str) -> RunSnapshot:
        old = self.get_run(run_id)
        request = RunCreate(
            topic=old.topic,
            dataset=old.dataset,
            language=old.language,
            mode=old.mode,
            model=old.requested_model,
            budgets=old.budgets,
            review_stages=old.review_stages if old.workflow_version == WORKFLOW_VERSION else [],
        )
        run = self.store.create_run(request, old.requested_model, parent_run_id=run_id)
        self.store.add_event(run.id, "run_cloned", {"parent_run_id": run_id})
        self._enqueue(run.id)
        return self.get_run(run.id)

    def update_settings(self, run_id: str, patch: RunSettingsPatch) -> RunSnapshot:
        self.get_run(run_id)
        try:
            self.store.update_settings(run_id, patch, active=run_id in self._active)
        except WorkflowConflict as exc:
            raise ServiceError(exc.code, exc.message, 409, True) from exc
        return self.get_run(run_id)

    def increase_token_budget(self, run_id: str, max_tokens: int) -> RunSnapshot:
        snapshot = self.get_run(run_id)
        allowed_statuses = {RunStatus.PAUSED, RunStatus.FAILED, RunStatus.COMPLETED}
        if snapshot.status not in allowed_statuses:
            raise ServiceError(
                "invalid_transition",
                "The token budget can only be increased for a paused or terminal run.",
                409,
            )
        if max_tokens <= snapshot.budgets.max_tokens:
            raise ServiceError(
                "token_budget_not_increased",
                "The new token ceiling must exceed the current maximum.",
                422,
                True,
            )
        try:
            self.store.increase_token_budget(run_id, max_tokens)
        except ValueError as exc:
            current = self.get_run(run_id)
            if current.status not in allowed_statuses:
                raise ServiceError(
                    "invalid_transition",
                    "The token budget can only be increased for a paused or terminal run.",
                    409,
                ) from exc
            raise ServiceError(
                "token_budget_not_increased",
                "The new token ceiling must exceed the current maximum.",
                422,
                True,
            ) from exc
        return self.get_run(run_id)

    async def check_boundary(self, run_id: str, stage: str, control: RunControl) -> None:
        if control.cancel_requested:
            raise RunCancelled()
        if control.pause_requested or self._stopping:
            raise RunPaused()
        if control.pending_interventions:
            intervention = control.pending_interventions[0]
            if stage_index(stage) < stage_index(intervention.restart_from):
                return
            control.pending_interventions.pop(0)
            self.store.set_intervention_effective(intervention.id, stage)
            self.store.update_state(
                run_id,
                next_restart_from=intervention.restart_from,
                next_instruction=intervention.instruction,
            )
            raise RestartResearch(
                intervention.restart_from, intervention.revision_id, intervention.instruction
            )

    def set_waiting_for_human(
        self,
        run_id: str,
        control: RunControl,
        correlation_id: str,
        prompt: str,
        *,
        attempt_id: str | None = None,
    ) -> None:
        control.pending_human_id = correlation_id
        control.human_prompt = prompt[:2_000]
        self.store.update_run(run_id, status=RunStatus.WAITING_FOR_USER)
        self.store.add_event(
            run_id,
            "human_prompt",
            {"correlation_id": correlation_id, "prompt": prompt[:2_000]},
            attempt_id=attempt_id,
        )

    def set_running_stage(self, run_id: str, stage: str, detail: str | None = None) -> None:
        self.store.update_stage(run_id, stage, "running", detail)
        self.store.add_event(
            run_id,
            "stage_started",
            {"title": stage, "detail": detail},
            stage=stage,
        )

    def complete_stage(self, run_id: str, stage: str, detail: str | None = None) -> None:
        self.store.update_stage(run_id, stage, "completed", detail)
        self.store.add_event(
            run_id,
            "stage_completed",
            {"title": stage, "detail": detail},
            stage=stage,
        )

    def add_engine_event(
        self,
        run_id: str,
        kind: str,
        payload: dict[str, Any],
        *,
        stage: str | None,
        revision: int,
        attempt_id: str,
    ) -> Event:
        return self.store.add_event(
            run_id,
            kind,
            payload,
            stage=stage,
            revision=revision,
            attempt_id=attempt_id,
        )

    def create_artifact(
        self,
        run_id: str,
        revision: int,
        stage: str,
        kind: str,
        path: Path,
        *,
        name: str | None = None,
        attempt_id: str | None = None,
    ) -> Artifact:
        artifact = self.store.register_artifact(run_id, revision, stage, kind, path, name=name)
        self.store.add_event(
            run_id,
            "artifact_created",
            {"artifact_id": artifact.id, "kind": artifact.kind, "name": artifact.name},
            stage=stage,
            revision=revision,
            attempt_id=attempt_id,
        )
        return artifact

    def update_usage(
        self,
        run_id: str,
        *,
        calls: int = 0,
        tokens: int = 0,
        cpu_seconds: int = 0,
        model: str | None = None,
    ) -> None:
        self.store.add_usage(
            run_id, calls=calls, tokens=tokens, cpu_seconds=cpu_seconds, model=model
        )

    async def save_uploaded_csv(
        self,
        filename: str,
        content: bytes,
        target_column: str,
    ) -> dict[str, Any]:
        if len(content) > self.settings.max_upload_bytes:
            raise ServiceError("upload_too_large", "CSV exceeds the 8 MB upload limit.", 413, True)
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ServiceError("invalid_csv", "CSV must use UTF-8 encoding.", 422, True) from exc
        reader = csv.DictReader(io.StringIO(text, newline=""))
        columns = reader.fieldnames or []
        if not columns or any(not name or not name.strip() for name in columns):
            raise ServiceError(
                "invalid_csv", "CSV needs a header row with named columns.", 422, True
            )
        if len(set(columns)) != len(columns):
            raise ServiceError("invalid_csv", "CSV column names must be unique.", 422, True)
        if len(columns) > self.settings.max_upload_columns:
            raise ServiceError("invalid_csv", "CSV has too many columns.", 422, True)
        if target_column not in columns:
            raise ServiceError(
                "target_not_found",
                "Target column is not present in the CSV.",
                422,
                True,
            )
        rows = 0
        classes: set[str] = set()
        predictor_columns = [column for column in columns if column != target_column]
        for row in reader:
            rows += 1
            if rows > self.settings.max_upload_rows:
                raise ServiceError("too_many_rows", "CSV exceeds the 20,000 row limit.", 422, True)
            target = (row.get(target_column) or "").strip()
            if not target:
                raise ServiceError(
                    "missing_target",
                    "Target column cannot contain blank values.",
                    422,
                    True,
                )
            classes.add(target)
            for column in predictor_columns:
                value = (row.get(column) or "").strip()
                if value:
                    try:
                        float(value)
                    except ValueError as exc:
                        raise ServiceError(
                            "non_numeric_predictor",
                            f"Predictor column '{column}' must contain only numeric values "
                            "or blanks.",
                            422,
                            True,
                        ) from exc
        if rows < 30:
            raise ServiceError("too_few_rows", "CSV needs at least 30 data rows.", 422, True)
        if len(classes) < 2:
            raise ServiceError(
                "single_class",
                "Target column needs at least two classes.",
                422,
                True,
            )
        return self.store.save_upload(filename, content, rows, columns, target_column)

    def _enqueue(self, run_id: str) -> None:
        if not self._started or self._queue is None:
            raise ServiceError("service_not_ready", "Research worker is not ready.", 503, True)
        if run_id not in self._enqueued:
            self._queue.put_nowait(run_id)
            self._enqueued.add(run_id)


def json_load(value: str | None) -> Any:
    import json

    if not value:
        return {}
    return json.loads(value)
