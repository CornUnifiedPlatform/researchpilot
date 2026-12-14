"""One durable application-owned stage attempt around the trusted scientific core."""

from __future__ import annotations

import asyncio
import json
import math
import time
import uuid
from pathlib import Path

from ..service import RunCancelled, RunPaused, ServiceError
from ..workflow import RuntimeOutcome, WorkflowConflict


class ResearchWorkflowEngine:
    def __init__(self, *, adapter=None, role_factory=None, execution_service=None, publisher=None):
        self.adapter = adapter
        self.role_factory = role_factory
        self.execution_service = execution_service
        self.publisher = publisher

    async def execute(self, snapshot, store, settings, control, service) -> RuntimeOutcome:
        from ..integrations.autoresearchclaw import AutoResearchClawAdapter, CoreStageError
        from ..tools.generated_execution import GeneratedExecutionService
        from ..tools.publication import PublicationService
        from ..tools.publication.contracts import PublicationError
        from .role_executor import SwarmflowRoleExecutor

        stage = store.get_run_state(snapshot.id).get("next_stage")
        if not stage:
            raise ServiceError(
                "workflow_incomplete",
                "No next stage is scheduled and no final publication was committed.",
                409,
                True,
            )
        execution_id = uuid.uuid4().hex
        control.attempt_id = execution_id
        workspace = store.run_root(snapshot.id) / "attempts" / execution_id
        workspace.mkdir(parents=True, exist_ok=False)
        attempt = store.begin_execution(snapshot.id, stage, execution_id, workspace)
        current = store.get_snapshot(snapshot.id)
        role = (self.role_factory or SwarmflowRoleExecutor)(
            current, store, settings, control, service
        )
        isolation = self.execution_service or GeneratedExecutionService(settings)
        publisher = self.publisher or PublicationService()
        adapter = self.adapter or AutoResearchClawAdapter()

        def cancelled():
            return (
                control.cancel_requested
                or control.pause_requested
                or not store.execution_current(snapshot.id, execution_id, attempt["revision"])
            )

        def remaining():
            run = store.get_snapshot(snapshot.id)
            return {
                "max_calls": max(0, run.budgets.max_calls - run.usage.get("calls", 0)),
                "max_tokens": max(0, run.budgets.max_tokens - run.usage.get("tokens", 0)),
                "cpu_seconds": max(0, run.budgets.cpu_seconds - run.usage.get("cpu_seconds", 0)),
            }

        context = {
            "run_id": snapshot.id,
            "revision": attempt["revision"],
            "execution_id": execution_id,
            "stage": stage,
            "topic": snapshot.topic,
            "language": snapshot.language,
            "dataset": snapshot.dataset,
            "model": snapshot.requested_model,
            "workspace": str(workspace),
            "inputs": attempt["inputs"],
            "instructions": attempt["instructions"],
            "routing_feedback": attempt["routing_feedback"],
            "budgets": remaining(),
            "options": {
                "max_research_loops": settings.max_research_loops,
                "gpu_enabled": bool(settings.colab_gpu),
                "gpu_type": settings.colab_gpu or "",
            },
        }
        if recovery := attempt.get("analysis_recovery"):
            context["analysis_recovery"] = recovery
        if recovery := attempt.get("code_recovery"):
            context["code_recovery"] = recovery
            context["options"]["code_generation_resume"] = {
                "project_dir": "stage-10/recovered-code",
                "source_execution_id": recovery["source_execution_id"],
                "input_sha256": {
                    item["relative_path"]: item["sha256"] for item in recovery["files"]
                },
            }
        if recovery := attempt.get("refinement_recovery"):
            context["refinement_recovery"] = recovery
            context["options"]["refinement_resume"] = {
                "response_file": "stage-13/recovered-response.jsonl",
                "source_execution_id": recovery["source_execution_id"],
                "sha256": recovery["sha256"],
            }
            if recovery.get("expected_source_sha256"):
                context["options"]["refinement_resume"]["expected_source_sha256"] = (
                    recovery["expected_source_sha256"]
                )
        if snapshot.dataset.startswith("upload:"):
            upload = store.get_upload(snapshot.dataset[7:])
            if not upload:
                raise ServiceError(
                    "dataset_missing", "The uploaded research data is missing.", 409, True
                )
            context.update(dataset_path=str(upload["path"]), target_column=upload["target_column"])
        if stage == "citation_verify":
            context["publication_candidate"] = store.current_candidate(snapshot.id)

        async def execute(payload, *, compile_document=False):
            if cancelled():
                raise RunPaused() if control.pause_requested else RunCancelled()
            budget = remaining()["cpu_seconds"]
            if budget <= 0:
                raise ServiceError(
                    "cpu_budget_exhausted", "The execution time budget is exhausted.", 409, True
                )
            bounded = dict(payload)
            bounded["timeout_seconds"] = min(
                float(payload.get("timeout_seconds", budget)), budget
            )
            runner = isolation.compile_latex if compile_document else isolation.run_project
            started = time.monotonic()
            result = None
            try:
                result = await runner(bounded, workspace=workspace, cancelled=cancelled)
                return result
            finally:
                elapsed = (result or {}).get("elapsed_seconds", time.monotonic() - started)
                seconds = math.ceil(max(0, elapsed))
                service.update_usage(snapshot.id, cpu_seconds=seconds)
                service.add_engine_event(
                    snapshot.id,
                    "execution_usage",
                    {
                        "operation": "compile" if compile_document else "execute",
                        "elapsed_seconds": seconds,
                    },
                    stage=stage,
                    revision=attempt["revision"],
                    attempt_id=execution_id,
                )

        async def compile_document(payload):
            return await execute(payload, compile_document=True)

        async def request(operation, payload):
            if cancelled():
                raise RunPaused() if control.pause_requested else RunCancelled()
            if not isinstance(payload, dict):
                raise ServiceError(
                    "invalid_worker_request", "Worker payload must be an object.", 422
                )
            if operation == "model":
                return await role.chat(payload)
            if operation == "execute":
                return await execute(payload)
            if operation == "compile":
                return await compile_document(payload)
            if operation in {"publication_prepare", "publication_verify"}:
                merged = {**context, **payload}
                for key in ("run_id", "revision", "execution_id", "workspace", "language"):
                    merged[key] = context[key]
                merged["dependency_inputs"] = context["inputs"]
                # Core stage_dir is caller supplied but cannot refer outside the attempt.
                if payload.get("stage_dir"):
                    Path(payload["stage_dir"]).resolve().relative_to(workspace.resolve())
                    merged["stage_dir"] = payload["stage_dir"]
                if operation == "publication_prepare":
                    try:
                        return await publisher.prepare(merged, compile_document=compile_document)
                    except PublicationError as exc:
                        # Scientific/document repairs are a visible stage result. In
                        # manual mode the user approves its routing before anything reruns.
                        result = exc.as_result()
                        destination = workspace / "publication-failure.json"
                        destination.write_text(
                            json.dumps(result, ensure_ascii=False), encoding="utf-8"
                        )
                        result["outputs"] = [
                            {"path": str(destination), "kind": "publication_diagnostic"}
                        ]
                        return result
                candidate = store.current_candidate(snapshot.id)
                if candidate is None:
                    raise ServiceError(
                        "publication_missing",
                        "No current candidate is available for verification.",
                        409,
                        True,
                    )
                merged["candidate"] = candidate
                merged["candidate_workspace"] = store.candidate_workspace(snapshot.id)
                return await publisher.verify(merged)
            raise ServiceError(
                "unknown_worker_operation", "The worker requested an unsupported operation.", 422
            )

        try:
            result = await adapter.run_stage(context, request, cancelled)
        except CoreStageError as exc:
            repair = exc.details.get("result")
            if (
                not isinstance(repair, dict)
                or not repair.get("outputs")
                or not repair.get("decision")
            ):
                raise
            result = repair
        except asyncio.CancelledError:
            if control.pause_requested:
                raise RunPaused() from None
            if cancelled():
                raise RunCancelled() from None
            raise
        if cancelled():
            raise RunPaused() if control.pause_requested else RunCancelled()
        try:
            outcome = store.commit_stage_result(snapshot.id, execution_id, result)
        except WorkflowConflict as exc:
            exc.details = result
            raise
        return RuntimeOutcome(outcome)
