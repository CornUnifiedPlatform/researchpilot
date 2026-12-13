from __future__ import annotations

import asyncio
import io
import json
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from .config import Settings
from .schemas import (
    ArtifactList,
    BudgetInput,
    CommandResult,
    DeliverablesSnapshot,
    InterventionCreate,
    PublicConfig,
    RunCommand,
    RunCreate,
    RunList,
    RunSettingsPatch,
    RunSnapshot,
    StageDecision,
    StageHistory,
    StageSnapshot,
    TokenBudgetIncrease,
    UploadResult,
)
from .service import ResearchService, ServiceError
from .workflow import WORKFLOW_VERSION, WorkflowConflict, catalog


def create_app(
    settings: Settings | None = None,
    service: ResearchService | None = None,
) -> FastAPI:
    configuration = settings or Settings.load()
    research_service = service

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        nonlocal research_service
        if research_service is None:
            research_service = ResearchService(configuration)
        app.state.research_service = research_service
        await research_service.start()
        try:
            yield
        finally:
            await research_service.stop()

    app = FastAPI(
        title="ResearchPilot API",
        version="0.2.0",
        lifespan=lifespan,
    )
    app.state.research_service = research_service
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(configuration.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Content-Type", "Last-Event-ID"],
    )

    @app.exception_handler(ServiceError)
    async def handle_service_error(_: Request, error: ServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={
                "error": {
                    "code": error.code,
                    "message": error.message,
                    "recoverable": error.recoverable,
                }
            },
        )

    @app.exception_handler(WorkflowConflict)
    async def handle_workflow_conflict(_: Request, error: WorkflowConflict) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"error": {"code": error.code, "message": error.message, "recoverable": True}},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0] if error.errors() else {}
        location = ".".join(str(part) for part in first.get("loc", []) if part != "body")
        message = first.get("msg", "Request is invalid")
        if location:
            message = f"{location}: {message}"
        return JSONResponse(
            status_code=422,
            content={
                "error": {"code": "validation_error", "message": message, "recoverable": True}
            },
        )

    @app.exception_handler(Exception)
    async def handle_internal_error(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "The request could not be completed.",
                    "recoverable": True,
                }
            },
        )

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        try:
            from importlib.metadata import version

            framework_version = version("openjiuwen")
        except Exception:
            framework_version = "unavailable"
        return {
            "status": "ready",
            "framework": "openjiuwen-swarmflow",
            "version": framework_version,
        }

    @app.get("/api/config/public", response_model=PublicConfig)
    async def public_config() -> PublicConfig:
        return PublicConfig(
            configured=configuration.provider_configured,
            default_model=configuration.preferred_model,
            fallback_models=list(configuration.fallback_models),
            datasets=[
                {
                    "id": "auto",
                    "name": "根据研究计划选择",
                    "description": "按问题设计 CPU 实验和数据，不限于固定分类任务。",
                },
                {
                    "id": "wine",
                    "name": "Wine",
                    "description": "178 样本，13 个数值特征，3 个类别。",
                },
                {"id": "digits", "name": "Digits", "description": "1797 个 8×8 手写数字图像样本。"},
                {"id": "upload", "name": "上传 CSV", "description": "数值特征与分类目标列。"},
            ],
            default_budgets=BudgetInput(),
        )

    @app.get("/api/workflow")
    async def workflow_catalog() -> dict:
        return catalog()

    @app.post("/api/runs", response_model=RunSnapshot, status_code=202)
    async def create_run(payload: RunCreate) -> RunSnapshot:
        if not configuration.provider_configured:
            raise ServiceError(
                "provider_not_configured",
                "Set OPENAI_API and API_KEY in the local .env file before creating a run.",
                503,
                True,
            )
        return research_service.create_run(payload)

    @app.get("/api/runs", response_model=RunList)
    async def list_runs() -> RunList:
        return RunList(runs=research_service.list_runs())

    @app.get("/api/runs/{run_id}", response_model=RunSnapshot)
    async def get_run(run_id: str) -> RunSnapshot:
        return research_service.get_run(run_id)

    @app.get("/api/runs/{run_id}/stages/{stage}", response_model=StageSnapshot)
    async def stage_snapshot(run_id: str, stage: str) -> StageSnapshot:
        run = research_service.get_run(run_id)
        result = next((item for item in run.stages if item.key == stage), None)
        if result is None:
            raise ServiceError("stage_not_found", "Research stage was not found.", 404)
        return result

    @app.get("/api/runs/{run_id}/stages/{stage}/executions", response_model=StageHistory)
    async def stage_history(run_id: str, stage: str) -> StageHistory:
        run = research_service.get_run(run_id)
        if stage not in {item.key for item in run.stages}:
            raise ServiceError("stage_not_found", "Research stage was not found.", 404)
        return StageHistory(executions=research_service.store.execution_history(run_id, stage))

    @app.post("/api/runs/{run_id}/stages/{stage}/approve", response_model=CommandResult)
    async def approve_stage(run_id: str, stage: str, payload: StageDecision) -> CommandResult:
        return research_service.decide_stage(run_id, stage, payload, revise=False)

    @app.post("/api/runs/{run_id}/stages/{stage}/revise", response_model=CommandResult)
    async def revise_stage(run_id: str, stage: str, payload: StageDecision) -> CommandResult:
        return research_service.decide_stage(run_id, stage, payload, revise=True)

    @app.get("/api/runs/{run_id}/deliverables", response_model=DeliverablesSnapshot)
    async def deliverables(run_id: str) -> DeliverablesSnapshot:
        return research_service.get_run(run_id).deliverables

    @app.post("/api/runs/{run_id}/clone", response_model=RunSnapshot, status_code=202)
    async def clone_run(run_id: str) -> RunSnapshot:
        if not configuration.provider_configured:
            raise ServiceError(
                "provider_not_configured",
                "Configure a model provider before starting research.",
                503,
                True,
            )
        return research_service.clone_run(run_id)

    @app.post("/api/runs/{run_id}/pause", response_model=RunSnapshot)
    async def pause_run(run_id: str) -> RunSnapshot:
        return research_service.pause(run_id)

    @app.post("/api/runs/{run_id}/resume", response_model=RunSnapshot)
    async def resume_run(run_id: str, payload: RunCommand | None = None) -> RunSnapshot:
        return await research_service.resume(run_id, payload.instruction if payload else None)

    @app.post("/api/runs/{run_id}/cancel", response_model=RunSnapshot)
    async def cancel_run(run_id: str) -> RunSnapshot:
        return research_service.cancel(run_id)

    @app.post("/api/runs/{run_id}/interventions", response_model=RunSnapshot)
    async def intervene(run_id: str, payload: InterventionCreate) -> RunSnapshot:
        return research_service.intervene(run_id, payload.instruction, payload.restart_from)

    @app.patch("/api/runs/{run_id}/budgets", response_model=RunSnapshot)
    async def increase_token_budget(run_id: str, payload: TokenBudgetIncrease) -> RunSnapshot:
        return research_service.increase_token_budget(run_id, payload.max_tokens)

    @app.patch("/api/runs/{run_id}/settings", response_model=RunSnapshot)
    async def update_settings(run_id: str, payload: RunSettingsPatch) -> RunSnapshot:
        return research_service.update_settings(run_id, payload)

    @app.get("/api/runs/{run_id}/events")
    async def events(
        request: Request, run_id: str, after: int = Query(default=0, ge=0)
    ) -> StreamingResponse:
        research_service.get_run(run_id)

        async def stream() -> AsyncIterator[str]:
            supplied = request.headers.get("Last-Event-ID", "")
            cursor = max(after, int(supplied) if supplied.isdecimal() else 0)
            heartbeat_count = 0
            while True:
                batch = research_service.store.events_after(run_id, cursor)
                for event in batch:
                    cursor = event.seq
                    yield f"id: {event.seq}\ndata: {event.model_dump_json()}\n\n"
                snapshot = research_service.get_run(run_id)
                if snapshot.status.value in {"completed", "failed", "cancelled"} and not batch:
                    break
                if not batch:
                    heartbeat_count += 1
                    if heartbeat_count % 30 == 0:
                        yield ": keepalive\n\n"
                await asyncio.sleep(0.5)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    @app.get("/api/runs/{run_id}/artifacts", response_model=ArtifactList)
    async def list_artifacts(
        run_id: str, view: str = Query(default="history", pattern="^history$")
    ) -> ArtifactList:
        research_service.get_run(run_id)
        return ArtifactList(artifacts=research_service.store.list_artifacts(run_id))

    @app.get("/api/artifacts/{artifact_id}")
    async def download_artifact(artifact_id: str, inline: bool = False) -> FileResponse:
        artifact = research_service.store.get_artifact(artifact_id)
        if artifact is None:
            raise ServiceError("artifact_not_found", "Artifact was not found.", 404)
        path = research_service.store.artifact_path(artifact)
        if not path.is_file():
            raise ServiceError(
                "artifact_missing", "The artifact file is no longer available.", 404, True
            )
        return FileResponse(
            path,
            filename=artifact.name,
            media_type=artifact.media_type,
            content_disposition_type="inline"
            if inline and artifact.name.lower().endswith(".pdf")
            else "attachment",
        )

    @app.get("/api/runs/{run_id}/export")
    async def export_run(run_id: str) -> Response:
        snapshot = research_service.get_run(run_id)
        output = io.BytesIO()
        if snapshot.workflow_version == WORKFLOW_VERSION:
            files = research_service.store.publication_files(run_id)
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
                for path, logical_path in files:
                    bundle.write(path, arcname=logical_path)
            return Response(
                content=output.getvalue(),
                media_type="application/zip",
                headers={
                    "Content-Disposition": f'attachment; filename="researchpilot-{run_id}.zip"'
                },
            )
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
            for artifact in snapshot.artifacts:
                if artifact.state != "valid":
                    continue
                path = research_service.store.artifact_path(artifact)
                if path.is_file():
                    bundle.write(path, arcname=artifact.relative_path)
            manifest = snapshot.model_dump(
                mode="json",
                exclude={"events", "artifacts", "paper_markdown"},
            )
            bundle.writestr(
                "researchpilot-run.json", json.dumps(manifest, ensure_ascii=False, indent=2)
            )
        return Response(
            content=output.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="researchpilot-{run_id}.zip"'},
        )

    @app.post("/api/datasets", response_model=UploadResult, status_code=201)
    async def upload_dataset(
        file: UploadFile = File(...),  # noqa: B008
        target_column: str = Form(...),
    ) -> UploadResult:
        if not file.filename or not file.filename.lower().endswith(".csv"):
            raise ServiceError("invalid_file_type", "Upload a CSV file.", 415, True)
        content = await file.read(configuration.max_upload_bytes + 1)
        result = await research_service.save_uploaded_csv(file.filename, content, target_column)
        return UploadResult(**result)

    return app


app = create_app()
