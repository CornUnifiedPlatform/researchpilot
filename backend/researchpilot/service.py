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
    TERMINAL_STATUSES,
    Artifact,
    Event,
    Intervention,
    RunCreate,
    RunSnapshot,
    RunStatus,
    stage_index,
)
from .storage import SQLiteStore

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
    ) -> None: ...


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
            from .agents.runtime import SwarmflowResearchEngine

            engine = SwarmflowResearchEngine()
        self.engine = engine
        self._queue: asyncio.Queue[str | None] | None = None
        self._worker: asyncio.Task[None] | None = None
        self._active: dict[str, RunControl] = {}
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
            if row["status"] == RunStatus.QUEUED.value:
                self._queue.put_nowait(row["id"])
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
        snapshot = self.store.get_snapshot(run_id)
        control = RunControl()
        self._active[run_id] = control
        self.store.update_run(run_id, status=RunStatus.RUNNING, error=None, current_stage=None)
        self.store.add_event(
            run_id,
            "run_started",
            {"revision": snapshot.active_revision},
            revision=snapshot.active_revision,
            attempt_id=control.attempt_id,
        )
        try:
            snapshot = self.store.get_snapshot(run_id)
            await self.engine.execute(snapshot, self.store, self.settings, control, self)
        except RestartResearch as exc:
            self.store.update_state(
                run_id,
                next_restart_from=exc.restart_from,
                next_instruction=exc.instruction,
            )
            self.store.update_run(run_id, status=RunStatus.QUEUED, error=None, current_stage=None)
            self.store.add_event(
                run_id,
                "revision_queued",
                {"restart_from": exc.restart_from, "revision": exc.revision},
                revision=exc.revision,
                attempt_id=control.attempt_id,
            )
            if not self._stopping and self._queue is not None:
                self._queue.put_nowait(run_id)
            elif self._stopping:
                self.store.update_run(run_id, status=RunStatus.PAUSED)
        except RunPaused:
            self.store.update_run(run_id, status=RunStatus.PAUSED, error=None)
            self.store.add_event(
                run_id,
                "run_paused",
                {"stage": self.store.get_snapshot(run_id).current_stage},
                attempt_id=control.attempt_id,
            )
        except RunCancelled:
            self.store.update_run(run_id, status=RunStatus.CANCELLED, error=None)
            self.store.add_event(run_id, "run_cancelled", attempt_id=control.attempt_id)
        except asyncio.CancelledError:
            self.store.update_run(run_id, status=RunStatus.PAUSED, error=None)
            self.store.add_event(
                run_id,
                "run_interrupted",
                {"message": "The server stopped during this attempt."},
                attempt_id=control.attempt_id,
            )
            raise
        except BaseException as exc:
            if control.cancel_requested:
                self.store.update_run(run_id, status=RunStatus.CANCELLED, error=None)
                self.store.add_event(run_id, "run_cancelled", attempt_id=control.attempt_id)
            elif control.pause_requested or self._stopping:
                self.store.update_run(run_id, status=RunStatus.PAUSED, error=None)
                self.store.add_event(run_id, "run_paused", attempt_id=control.attempt_id)
            else:
                error = self._safe_error(exc)
                self.store.update_run(run_id, status=RunStatus.FAILED, error=error)
                self.store.add_event(
                    run_id,
                    "run_failed",
                    {
                        "code": error.code,
                        "message": error.message,
                        "recoverable": error.recoverable,
                    },
                    attempt_id=control.attempt_id,
                )
                logger.error("Research run %s failed (%s)", run_id, type(exc).__name__)
        else:
            if control.cancel_requested:
                self.store.update_run(run_id, status=RunStatus.CANCELLED, error=None)
                self.store.add_event(run_id, "run_cancelled", attempt_id=control.attempt_id)
            elif control.pause_requested or self._stopping:
                self.store.update_run(run_id, status=RunStatus.PAUSED, error=None)
                self.store.add_event(run_id, "run_paused", attempt_id=control.attempt_id)
            else:
                self.store.update_run(run_id, status=RunStatus.COMPLETED, error=None)
                self.store.add_event(run_id, "run_completed", attempt_id=control.attempt_id)
        finally:
            self._active.pop(run_id, None)

    @staticmethod
    def _safe_error(error: BaseException):
        from .schemas import RunError

        if isinstance(error, ServiceError):
            message = error.message
            code = error.code
            recoverable = error.recoverable
        else:
            message = str(error).strip()
            code = "research_failed"
            recoverable = True

        message = re.sub(
            r"(?i)(api[_-]?key|authorization|secret|password)(\s*[:=]\s*)[^\s,;]+",
            r"\1\2[redacted]",
            message,
        )
        message = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "[redacted]", message)
        if not message or len(message) > 500:
            message = (
                "The research workflow failed. Inspect the saved stage events and resume "
                "after correcting the issue."
            )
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

    def pause(self, run_id: str) -> RunSnapshot:
        snapshot = self.get_run(run_id)
        if snapshot.status in TERMINAL_STATUSES:
            raise ServiceError(
                "invalid_transition",
                "A completed, failed, or cancelled run cannot be paused.",
                409,
            )
        if snapshot.status == RunStatus.PAUSED:
            return snapshot
        if snapshot.status == RunStatus.QUEUED:
            self.store.update_run(run_id, status=RunStatus.PAUSED, error=None)
            self.store.add_event(run_id, "run_paused", {"before_start": True})
        else:
            self.store.update_run(run_id, status=RunStatus.PAUSING)
            self.store.add_event(run_id, "pause_requested")
            control = self._active.get(run_id)
            if control:
                control.request_pause()
        return self.get_run(run_id)

    async def resume(self, run_id: str, instruction: str | None = None) -> RunSnapshot:
        snapshot = self.get_run(run_id)
        if snapshot.status == RunStatus.WAITING_FOR_USER:
            control = self._active.get(run_id)
            if not control or not control.pending_human_id or not control.human_reply:
                raise ServiceError(
                    "human_reply_unavailable",
                    "The pending review cannot accept a reply right now.",
                    409,
                    True,
                )
            correlation_id = control.pending_human_id
            answer = (
                instruction.strip()
                if instruction and instruction.strip()
                else _HUMAN_ACK[snapshot.language]
            )
            try:
                await control.human_reply(correlation_id, answer)
            except Exception as exc:
                raise ServiceError(
                    "human_reply_failed",
                    "The guided review could not receive the response. Retry while it is waiting.",
                    503,
                    True,
                ) from exc
            intervention = self.store.record_human_response(
                run_id, answer, effective_at=snapshot.current_stage or "plan_review"
            )
            control.pending_human_id = None
            control.human_prompt = None
            self.store.update_run(run_id, status=RunStatus.RUNNING, error=None)
            self.store.add_event(
                run_id,
                "human_reply_sent",
                {
                    "correlation_id": correlation_id,
                    "intervention_id": intervention.id,
                    "instruction": answer,
                },
            )
            return self.get_run(run_id)
        if snapshot.status == RunStatus.PAUSED:
            self.store.update_run(run_id, status=RunStatus.QUEUED, error=None)
            self.store.add_event(
                run_id,
                "run_resumed",
                {"instruction": instruction} if instruction else {},
            )
            self._enqueue(run_id)
            return self.get_run(run_id)
        if snapshot.status in {RunStatus.RUNNING, RunStatus.PAUSING, RunStatus.QUEUED}:
            return snapshot
        raise ServiceError("invalid_transition", "This run cannot be resumed.", 409)

    def cancel(self, run_id: str) -> RunSnapshot:
        snapshot = self.get_run(run_id)
        if snapshot.status in TERMINAL_STATUSES:
            return snapshot
        if snapshot.status == RunStatus.QUEUED:
            self.store.update_run(run_id, status=RunStatus.CANCELLED, error=None)
            self.store.add_event(run_id, "run_cancelled", {"before_start": True})
        else:
            self.store.add_event(run_id, "cancel_requested")
            control = self._active.get(run_id)
            if control:
                control.request_cancel()
        return self.get_run(run_id)

    def intervene(self, run_id: str, instruction: str, restart_from: str) -> RunSnapshot:
        snapshot = self.get_run(run_id)
        if snapshot.status == RunStatus.CANCELLED:
            raise ServiceError("invalid_transition", "A cancelled run cannot be revised.", 409)
        if snapshot.error and snapshot.error.code == "unsupported_research_scope":
            raise ServiceError(
                "unsupported_research_scope",
                "This topic cannot be handled by the selected CPU workflow. Create a new run "
                "with a supported research topic.",
                409,
                False,
            )
        control = self._active.get(run_id)
        if control and control.pending_interventions:
            raise ServiceError(
                "intervention_pending",
                "Wait for the current intervention to reach its safe boundary before "
                "submitting another.",
                409,
                True,
            )
        intervention = self.store.create_intervention(run_id, instruction, restart_from)
        self.store.add_event(
            run_id,
            "intervention_received",
            {
                "intervention_id": intervention.id,
                "restart_from": restart_from,
                "revision": intervention.revision_id,
            },
            revision=intervention.revision_id,
        )
        if control:
            control.pending_interventions.append(intervention)
        else:
            self.store.set_intervention_effective(intervention.id, restart_from)
            self.store.update_state(
                run_id,
                next_restart_from=restart_from,
                next_instruction=instruction,
            )
            self.store.update_run(run_id, status=RunStatus.QUEUED, error=None, current_stage=None)
            self._enqueue(run_id)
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
        row = self.store.get_row(run_id)
        if row is None:
            raise KeyError(run_id)
        usage = json_load(row["usage_json"])
        usage["calls"] = max(0, int(usage.get("calls", 0)) + calls)
        usage["tokens"] = max(0, int(usage.get("tokens", 0)) + tokens)
        usage["cpu_seconds"] = max(0, int(usage.get("cpu_seconds", 0)) + cpu_seconds)
        actual_models = json_load(row["actual_models_json"])
        if model and model not in actual_models:
            actual_models.append(model)
        self.store.update_run(run_id, usage=usage, actual_models=actual_models)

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
        self._queue.put_nowait(run_id)


def json_load(value: str | None) -> Any:
    import json

    if not value:
        return {}
    return json.loads(value)
