from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from .workflow import canonical_review_stages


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


CallLimit = Annotated[int, Field(strict=True, ge=4, le=1_024)]
TokenLimit = Annotated[int, Field(strict=True, ge=1_000, le=10_000_000)]
CpuLimit = Annotated[int, Field(strict=True, ge=30, le=28_800)]
ModelTimeoutLimit = Annotated[int, Field(strict=True, ge=60, le=1_800)]
ReviewStages = Annotated[list[str], AfterValidator(canonical_review_stages)]


class BudgetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_calls: CallLimit = 128
    max_tokens: TokenLimit = 800_000
    cpu_seconds: CpuLimit = 3_600
    model_timeout_seconds: ModelTimeoutLimit = 900


def budget_limits() -> dict[str, dict[str, int]]:
    return {
        name: {"min": field["minimum"], "max": field["maximum"]}
        for name, field in BudgetInput.model_json_schema()["properties"].items()
    }


class BudgetPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_calls: CallLimit | None = None
    max_tokens: TokenLimit | None = None
    cpu_seconds: CpuLimit | None = None
    model_timeout_seconds: ModelTimeoutLimit | None = None

    @model_validator(mode="after")
    def require_limits(self) -> BudgetPatch:
        if not self.model_fields_set or any(
            getattr(self, name) is None for name in self.model_fields_set
        ):
            raise ValueError("budgets must include at least one integer limit; null is not allowed")
        return self


class RunSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_settings_version: int = Field(strict=True, ge=0)
    mode: Literal["auto", "manual"] | None = None
    review_stages: ReviewStages | None = None
    budgets: BudgetPatch | None = None

    @model_validator(mode="after")
    def require_settings(self) -> RunSettingsPatch:
        fields = self.model_fields_set - {"expected_settings_version"}
        if not fields or any(getattr(self, name) is None for name in fields):
            raise ValueError("include at least one setting; null is not allowed")
        return self


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=8, max_length=600)
    dataset: str = "auto"
    mode: Literal["auto", "manual", "guided"] = "auto"
    review_stages: ReviewStages = Field(default_factory=list)
    language: Literal["en", "zh"] = "en"
    model: str | None = Field(default=None, min_length=2, max_length=120)
    budgets: BudgetInput = Field(default_factory=BudgetInput)

    @field_validator("mode")
    @classmethod
    def normalize_mode(cls, value: str) -> str:
        return "manual" if value == "guided" else value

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
        if value in {"auto", "wine", "digits"}:
            return value
        if value.startswith("upload:") and value[7:].isalnum():
            return value
        raise ValueError("dataset must be auto, wine, digits, or upload:<dataset_id>")


class RunCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str | None = Field(default=None, max_length=2_000)


class TokenBudgetIncrease(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_tokens: TokenLimit


class InterventionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(min_length=1, max_length=2_000)
    restart_from: str = "experiment_design"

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


class StageCheck(BaseModel):
    name: str
    status: Literal["passed", "failed", "pending"]
    detail: str = ""


class StageReport(BaseModel):
    id: str
    stage: str
    execution_id: str
    revision_id: int
    summary: str
    findings: list[str] = Field(default_factory=list)
    changes_from_previous: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    checks: list[StageCheck] = Field(default_factory=list)
    artifact_ids: list[str] = Field(default_factory=list)
    next_stage: str | None = None
    created_at: datetime


class StageApproval(BaseModel):
    id: str
    stage: str
    execution_id: str
    report_id: str
    revision_id: int
    candidate_id: str | None = None
    status: Literal["pending", "approved", "changes_requested", "superseded", "cancelled"]
    created_at: datetime
    resolved_at: datetime | None = None


class StageDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: str = Field(min_length=1, max_length=128)
    expected_revision: int = Field(ge=1)
    execution_id: str = Field(min_length=1, max_length=128)
    idempotency_key: str = Field(min_length=8, max_length=128)
    instruction: str | None = Field(default=None, max_length=10_000)


class StageSnapshot(BaseModel):
    key: str
    title: str
    status: StageStatus = StageStatus.PENDING
    detail: str | None = None
    phase: str | None = None
    order: int | None = None
    execution_id: str | None = None
    result_revision: int | None = None
    report: StageReport | None = None
    approval_status: Literal[
        "not_required", "pending", "approved", "changes_requested", "superseded", "cancelled"
    ] = "not_required"
    allowed_actions: list[str] = Field(default_factory=list)
    feedback_restart: str | None = None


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
    logical_role: str | None = None
    visibility: Literal["deliverable", "process"] = "process"
    execution_id: str | None = None
    media_type: str | None = None
    preview_url: str | None = None


class DeliverableGroup(BaseModel):
    key: Literal["paper", "code", "data_and_figures"]
    title: str
    artifacts: list[Artifact] = Field(default_factory=list)


class DeliverablesSnapshot(BaseModel):
    status: Literal["unavailable", "draft", "blocked", "ready"] = "unavailable"
    candidate_id: str | None = None
    primary_pdf: Artifact | None = None
    groups: list[DeliverableGroup] = Field(default_factory=list)
    checks: list[StageCheck] = Field(default_factory=list)
    unresolved_issues: list[str] = Field(default_factory=list)
    history_url: str = ""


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
    mode: Literal["auto", "manual", "guided"]
    review_stages: list[str] = Field(default_factory=list)
    settings_version: int = 0
    workflow_version: str = "legacy-8-v1"
    state_version: int = 0
    parent_run_id: str | None = None
    pending_approval: StageApproval | None = None
    available_actions: list[str] = Field(default_factory=list)
    deliverables: DeliverablesSnapshot = Field(default_factory=DeliverablesSnapshot)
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


class StageExecutionSummary(BaseModel):
    id: str
    stage: str
    revision_id: int
    status: str
    created_at: datetime
    finished_at: datetime | None = None
    report: StageReport | None = None


class StageHistory(BaseModel):
    executions: list[StageExecutionSummary] = Field(default_factory=list)


class CommandResult(BaseModel):
    command_id: str
    replayed: bool
    run: RunSnapshot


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
    budget_limits: dict[str, dict[str, int]] = Field(default_factory=budget_limits)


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
