from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_USER = "waiting_for_user"
    PAUSING = "pausing"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StageStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    STALE = "stale"
    WAITING_FOR_USER = "waiting_for_user"


STAGE_ORDER = (
    "brief",
    "literature",
    "plan",
    "experiment",
    "analysis",
    "writing",
    "review",
    "export",
)
STAGE_TITLES = {
    "brief": "研究问题",
    "literature": "文献调研",
    "plan": "实验设计",
    "experiment": "CPU 实验",
    "analysis": "结果分析",
    "writing": "论文撰写",
    "review": "证据核查",
    "export": "成果整理",
}
RESTART_STAGES = ("literature", "plan", "writing")
TERMINAL_STATUSES = {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}


class BudgetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_calls: int = Field(default=24, ge=4, le=256)
    max_tokens: int = Field(default=80_000, ge=1_000, le=500_000)
    cpu_seconds: int = Field(default=1_200, ge=30, le=7_200)


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=8, max_length=600)
    dataset: str = "wine"
    mode: Literal["auto", "guided"] = "auto"
    language: Literal["en", "zh"] = "en"
    model: str | None = Field(default=None, min_length=2, max_length=120)
    budgets: BudgetInput = Field(default_factory=BudgetInput)

    @field_validator("topic")
    @classmethod
    def normalize_topic(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 8:
            raise ValueError("topic must contain at least 8 non-whitespace characters")
        return value

    @field_validator("dataset")
    @classmethod
    def validate_dataset(cls, value: str) -> str:
        if value in {"wine", "digits"}:
            return value
        if value.startswith("upload:") and value[7:].isalnum():
            return value
        raise ValueError("dataset must be wine, digits, or upload:<dataset_id>")


class RunCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str | None = Field(default=None, max_length=2_000)


class TokenBudgetIncrease(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_tokens: int = Field(ge=1_000, le=500_000)


class InterventionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(min_length=1, max_length=2_000)
    restart_from: Literal["literature", "plan", "writing"] = "plan"

    @field_validator("instruction")
    @classmethod
    def normalize_instruction(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("instruction cannot be blank")
        return value


class RunError(BaseModel):
    code: str
    message: str
    recoverable: bool


class StageSnapshot(BaseModel):
    key: str
    title: str
    status: StageStatus = StageStatus.PENDING
    detail: str | None = None


class Event(BaseModel):
    schema_version: Literal[1] = 1
    run_id: str
    revision_id: str
    attempt_id: str
    seq: int
    kind: str
    timestamp: datetime
    stage: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class Artifact(BaseModel):
    id: str
    run_id: str
    revision_id: int
    stage: str
    kind: str
    name: str
    relative_path: str
    sha256: str
    state: Literal["valid", "stale", "failed"]
    created_at: datetime
    download_url: str


class Source(BaseModel):
    id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    doi: str | None = None
    url: str
    abstract: str | None = None
    verification_status: str
    available_text_scope: str = "metadata"
    evidence_level: str = "metadata"
    provider: str
    provider_ids: dict[str, str] = Field(default_factory=dict)
    retrieved_at: datetime


class Intervention(BaseModel):
    id: str
    instruction: str
    revision_id: int
    restart_from: str
    created_at: datetime
    effective_at: str | None = None


class RunSnapshot(BaseModel):
    id: str
    topic: str
    status: RunStatus
    current_stage: str | None
    active_revision: int
    mode: Literal["auto", "guided"]
    language: Literal["en", "zh"]
    dataset: str
    requested_model: str
    actual_models: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    budgets: BudgetInput
    usage: dict[str, int] = Field(
        default_factory=lambda: {"calls": 0, "tokens": 0, "cpu_seconds": 0}
    )
    last_event_seq: int = 0
    error: RunError | None = None
    stages: list[StageSnapshot] = Field(default_factory=list)
    brief: dict[str, Any] | None = None
    plan: dict[str, Any] | None = None
    sources: list[Source] = Field(default_factory=list)
    experiments: dict[str, Any] | None = None
    analysis: dict[str, Any] | None = None
    paper_markdown: str | None = None
    review: dict[str, Any] | None = None
    artifacts: list[Artifact] = Field(default_factory=list)
    interventions: list[Intervention] = Field(default_factory=list)
    events: list[Event] = Field(default_factory=list)


class RunList(BaseModel):
    runs: list[RunSnapshot]


class ArtifactList(BaseModel):
    artifacts: list[Artifact]


class DatasetInfo(BaseModel):
    id: str
    name: str
    description: str


class PublicConfig(BaseModel):
    configured: bool
    default_model: str
    fallback_models: list[str]
    datasets: list[DatasetInfo]
    default_budgets: BudgetInput


class UploadResult(BaseModel):
    id: str
    name: str
    rows: int
    columns: list[str]
    target_column: str


class ApiErrorBody(BaseModel):
    code: str
    message: str
    recoverable: bool


class ApiError(BaseModel):
    error: ApiErrorBody


def initial_stages() -> list[dict[str, Any]]:
    return [
        {"key": key, "title": STAGE_TITLES[key], "status": StageStatus.PENDING.value}
        for key in STAGE_ORDER
    ]


def stage_index(stage: str) -> int:
    try:
        return STAGE_ORDER.index(stage)
    except ValueError as exc:
        raise ValueError(f"unknown research stage: {stage}") from exc
