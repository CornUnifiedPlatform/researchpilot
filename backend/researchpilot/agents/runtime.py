from __future__ import annotations

import ast
import asyncio
import json
import logging
import math
import os
import re
import shutil
import sys
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ..config import Settings
from ..schemas import STAGE_ORDER, RunSnapshot, Source, stage_index
from ..service import RestartResearch, RunCancelled, RunControl, RunPaused, ServiceError
from ..storage import SQLiteStore
from .schemas import LiteratureSummary, ManuscriptSections, ResearchBrief, ReviewReport

logger = logging.getLogger("researchpilot.agents.runtime")

_TEAM_NAME = "researchpilot"
_LITERATURE_TOOL = "researchpilot_literature_search"
_REVIEW_MAX_OUTPUT_TOKENS = 4_096
_WRITING_MAX_OUTPUT_TOKENS = 16_384
_DEFAULT_MAX_OUTPUT_TOKENS = 8_000
_MODEL_INPUT_TOKEN_RESERVE = 2_048
_REVIEW_RETRY_BUDGET_MESSAGE = (
    "Review reached its one-request limit; automatic retries are disabled."
)
_ACTIVE_MODEL_CALL_SCOPE: ContextVar[object | None] = ContextVar(
    "researchpilot_active_model_call_scope", default=None
)
_KNN_DISTANCE_LIMITATION_ZH = (
    "本研究的 KNN 插补在后续缩放步骤之前依据原始特征值计算邻居距离，"
    "因此数值范围较大的特征可能主导邻居选择；"
    "这些结果仅是对当前固定流程的描述性比较，并非对经过尺度归一化或优化的 KNN 插补方法的评估。"
)
_HUMAN_ACK = {
    "en": "Proceed with the current plan without changes.",
    "zh": "继续当前实验方案，无需修改。",
}


async def _await_swarmflow(stage: str, workflow: Any) -> Any:
    if stage == "human_review":
        return await workflow
    return await asyncio.wait_for(workflow, timeout=300)


@dataclass
class _RuntimeBridge:
    run_id: str
    revision: int
    stage: str
    attempt_id: str
    store: SQLiteStore
    service: Any
    control: RunControl
    sources: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: int = 0
    human_answer: str | None = None
    call_budget_exhausted: bool = False
    token_budget_exhausted: bool = False
    stage_retry_budget_exhausted: bool = False
    stage_model_calls: int = 0
    max_stage_model_calls: int | None = None
    model_call_scope: object = field(default_factory=object)


def _model_dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value


def _reproduction_evidence(snapshot: RunSnapshot, store: SQLiteStore) -> dict[str, Any]:
    """Read the actual exported runner and pinned versions, including legacy runs."""
    context: dict[str, Any] = {"files": []}
    names = {"experiment_runner.py", "requirements-reproduce.txt", "reproduce.py", "plan.json"}
    for artifact in snapshot.artifacts:
        if (
            artifact.state != "valid"
            or artifact.stage != "experiment"
            or artifact.name not in names
        ):
            continue
        path = store.artifact_path(artifact)
        if not path.is_file():
            continue
        context["files"].append({"name": artifact.name, "path": artifact.relative_path})
        if artifact.name == "requirements-reproduce.txt":
            context["recorded_runtime_versions"] = path.read_text(encoding="utf-8")
        elif artifact.name == "experiment_runner.py":
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            context["saved_sampling_and_missingness_implementation"] = {
                node.name: ast.get_source_segment(source, node)
                for node in tree.body
                if isinstance(node, ast.FunctionDef)
                and node.name in {"_nested_subsets", "_masked_features"}
            }
    return context


def _manuscript_evidence(
    snapshot: RunSnapshot, literature_review: dict[str, Any]
) -> dict[str, Any]:
    experiments = snapshot.experiments or {}
    plan = snapshot.plan or experiments.get("plan") or {}
    measurements = [row for row in experiments.get("rows", []) if isinstance(row, dict)]
    holdout_fields = (
        "seed",
        "split_id",
        "test_split_sha256",
        "n_test",
    )
    training_fields = (
        "seed",
        "sample_fraction",
        "realized_sample_fraction",
        "train_subset_sha256",
        "n_train",
    )
    holdout_records: dict[Any, dict[str, Any]] = {}
    training_records: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in measurements:
        holdout = {key: row[key] for key in holdout_fields if key in row}
        holdout_records.setdefault(holdout.get("seed"), holdout)
        training = {key: row[key] for key in training_fields if key in row}
        key = (training.get("seed"), training.get("sample_fraction"))
        training_records.setdefault(key, training)
    measurement_columns = (
        "result_id",
        "seed",
        "model",
        "imputation",
        "sample_fraction",
        "realized_sample_fraction",
        "missing_rate",
        "n_train",
        "n_test",
        "added_missing_rate_train",
        "added_missing_rate_test",
        "total_missing_rate_train",
        "total_missing_rate_test",
        "accuracy",
        "balanced_accuracy",
        "macro_f1",
        "fit_predict_seconds",
        "preprocessing_fit_scope",
    )
    summary_rows = [row for row in experiments.get("summary", []) if isinstance(row, dict)]
    summary_columns = (
        "condition_id",
        "model",
        "imputation",
        "sample_fraction",
        "missing_rate",
        "n_seeds",
        "mean_accuracy",
        "std_accuracy",
        "mean_balanced_accuracy",
        "std_balanced_accuracy",
        "mean_macro_f1",
        "std_macro_f1",
        "mean_fit_predict_seconds",
    )
    comparison_rows = [
        row for row in experiments.get("comparisons_vs_zero_missing", []) if isinstance(row, dict)
    ]
    comparison_columns = (
        "condition_id",
        "baseline_condition_id",
        "model",
        "imputation",
        "sample_fraction",
        "missing_rate",
        "delta_accuracy",
        "delta_balanced_accuracy",
        "delta_macro_f1",
    )
    claims = []
    for claim in (snapshot.analysis or {}).get("claims", []):
        if not isinstance(claim, dict):
            continue
        claims.append(
            {
                key: claim[key]
                for key in (
                    "claim_id",
                    "kind",
                    "condition_id",
                    "text",
                    "supported_by_result_ids",
                    "verification",
                )
                if key in claim
            }
        )
    interventions = [_model_dump(item) for item in snapshot.interventions]
    superseded_brief = any(
        intervention.get("restart_from") == "plan"
        for intervention in interventions
        if isinstance(intervention, dict)
    )
    execution_metadata = experiments.get("execution_metadata")
    if not isinstance(execution_metadata, dict):
        from ..tools.experiments import experiment_execution_metadata

        execution_metadata = experiment_execution_metadata(plan, reconstructed=True)
    sources = []
    for source in snapshot.sources:
        record = _model_dump(source)
        if isinstance(record, dict):
            sources.append(
                {
                    key: record[key]
                    for key in (
                        "id",
                        "title",
                        "authors",
                        "year",
                        "doi",
                        "abstract",
                        "verification_status",
                        "available_text_scope",
                        "evidence_level",
                    )
                    if key in record
                }
            )

    def table(rows: list[dict[str, Any]], columns: tuple[str, ...]) -> dict[str, Any]:
        return {
            "columns": list(columns),
            "rows": [[row.get(column) for column in columns] for row in rows],
        }

    return {
        "run": {
            "topic": snapshot.topic,
            "language": snapshot.language,
            "active_revision": snapshot.active_revision,
        },
        "brief": None if superseded_brief else snapshot.brief,
        "brief_status": (
            "omitted because a plan intervention superseded this earlier brief"
            if superseded_brief
            else "current"
        ),
        "literature_review": literature_review,
        "sources": sources,
        "final_experiment_plan": plan,
        "dataset": experiments.get("dataset"),
        "protocol": experiments.get("protocol"),
        "execution_metadata": execution_metadata,
        "intervention_history": interventions,
        "experiment_status": experiments.get("status"),
        "completed_conditions": experiments.get("completed_conditions"),
        "requested_conditions": experiments.get("requested_conditions"),
        "split_records": {
            "holdout_splits": list(holdout_records.values()),
            "training_subsets": list(training_records.values()),
        },
        "per_seed_measurements": table(measurements, measurement_columns),
        "all_condition_summaries": table(summary_rows, summary_columns),
        "comparisons_vs_zero_missing": table(comparison_rows, comparison_columns),
        "condition_failures": experiments.get("condition_failures", []),
        "analysis_claims": claims,
    }


def _estimate_prompt_tokens(prompt: str) -> int:
    ascii_characters = sum(ord(character) < 128 for character in prompt)
    non_ascii_characters = len(prompt) - ascii_characters
    return math.ceil(ascii_characters / 3) + non_ascii_characters * 2 + _MODEL_INPUT_TOKEN_RESERVE


def _model_output_token_limit(stage: str, prompt: str, remaining_tokens: int) -> int:
    available = remaining_tokens - _estimate_prompt_tokens(prompt)
    if available < 1:
        raise ServiceError(
            "token_budget_exhausted",
            "The remaining token budget is too small for this request context.",
            429,
            True,
        )
    stage_limit = {
        "review": _REVIEW_MAX_OUTPUT_TOKENS,
        "writing": _WRITING_MAX_OUTPUT_TOKENS,
    }.get(stage, _DEFAULT_MAX_OUTPUT_TOKENS)
    return min(stage_limit, available)


def _record_model_call(
    bridge: _RuntimeBridge,
    snapshot: RunSnapshot,
    store: SQLiteStore,
    service: Any,
    model_name: str,
) -> bool:
    row = store.get_row(snapshot.id)
    usage = json.loads(row["usage_json"]) if row else {}
    if int(usage.get("tokens", 0)) >= snapshot.budgets.max_tokens:
        bridge.token_budget_exhausted = True
        return False
    if (
        bridge.max_stage_model_calls is not None
        and bridge.stage_model_calls >= bridge.max_stage_model_calls
    ):
        bridge.stage_retry_budget_exhausted = True
        return False
    if int(usage.get("calls", 0)) >= snapshot.budgets.max_calls:
        bridge.call_budget_exhausted = True
        return False
    service.update_usage(run_id=snapshot.id, calls=1, model=model_name)
    bridge.stage_model_calls += 1
    return True


def _response_token_count(response: Any) -> int:
    def value(source: Any, key: str) -> Any:
        if isinstance(source, dict):
            return source.get(key)
        return getattr(source, key, None)

    usage = value(response, "usage_metadata") or value(response, "usage") or response

    def token_number(raw: Any) -> int | None:
        if raw is None or isinstance(raw, bool):
            return None
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            return None

    total = token_number(value(usage, "total_tokens"))
    if total:
        return total
    input_tokens = token_number(value(usage, "input_tokens"))
    output_tokens = token_number(value(usage, "output_tokens"))
    if input_tokens is not None or output_tokens is not None:
        return (input_tokens or 0) + (output_tokens or 0)
    return token_number(value(usage, "tokens")) or 0


async def _register_token_usage(
    callback_framework: Any,
    event_names: list[Any],
    *,
    bridge: _RuntimeBridge,
    snapshot: RunSnapshot,
    service: Any,
    namespace: str,
) -> tuple[Any, list[Any]]:
    async def account_token_usage(result: Any = None, **_kwargs: Any) -> None:
        if _ACTIVE_MODEL_CALL_SCOPE.get() is not bridge.model_call_scope:
            return
        tokens = _response_token_count(result)
        if tokens:
            service.update_usage(run_id=snapshot.id, tokens=tokens)

    registered_events = []
    for event_name in event_names:
        await callback_framework.register(
            event_name,
            account_token_usage,
            namespace=namespace,
        )
        registered_events.append(event_name)
    return account_token_usage, registered_events


async def _register_model_call_budget(
    callback_framework: Any,
    event_names: list[Any],
    *,
    bridge: _RuntimeBridge,
    snapshot: RunSnapshot,
    store: SQLiteStore,
    service: Any,
    model_name: str,
    abort_error_type: Any,
    namespace: str,
) -> tuple[Any, list[Any]]:
    async def account_model_call(*_args: Any, **_kwargs: Any) -> None:
        if _ACTIVE_MODEL_CALL_SCOPE.get() is not bridge.model_call_scope:
            return
        if not _record_model_call(bridge, snapshot, store, service, model_name):
            if bridge.token_budget_exhausted:
                error = ServiceError(
                    "token_budget_exhausted",
                    "The configured token budget has been exhausted.",
                    429,
                    True,
                )
            elif bridge.stage_retry_budget_exhausted:
                error = ServiceError(
                    "review_retry_budget_exhausted",
                    _REVIEW_RETRY_BUDGET_MESSAGE,
                    429,
                    True,
                )
            else:
                error = ServiceError(
                    "call_budget_exhausted",
                    "The configured model-call budget has been exhausted.",
                    429,
                    True,
                )
            raise abort_error_type(str(error), cause=error)

    registered_events = []
    for event_name in event_names:
        await callback_framework.register(
            event_name,
            account_model_call,
            namespace=namespace,
        )
        registered_events.append(event_name)
    return account_model_call, registered_events


def _restricted_agent_spec(
    spec_type: Any,
    model_spec: Any,
    *,
    tools: list[Any] | None = None,
    max_iterations: int | None = None,
) -> Any:
    return spec_type(
        model=model_spec,
        tools=tools,
        max_iterations=max_iterations,
        enable_sys_operation=False,
        enable_read_image_multimodal=False,
        enable_skill_discovery=False,
    )


def _export_manifest(snapshot: RunSnapshot) -> dict[str, Any]:
    review = snapshot.review or {}
    review_completed = bool(review)
    numerical_claims_consistent = review.get("numerical_claims_consistent") is True
    citation_existence_verified = review.get("citation_existence_verified") is True
    claim_support_verified = review.get("claim_support_verified") is True
    review_passed = bool(
        review_completed
        and numerical_claims_consistent
        and citation_existence_verified
        and not review.get("required_changes")
    )
    return {
        "revision": snapshot.active_revision,
        "artifact_ids": [item.id for item in snapshot.artifacts if item.state == "valid"],
        "paper_generated": bool(snapshot.paper_markdown),
        "review_completed": review_completed,
        "review_passed": review_passed,
        "requires_revision": review_completed and not review_passed,
        "requires_human_review": review_completed and not claim_support_verified,
        "numerical_claims_consistent": numerical_claims_consistent,
        "citation_existence_verified": citation_existence_verified,
        "claim_support_verified": claim_support_verified,
    }


class SwarmflowResearchEngine:
    """Run each research stage with the published openJiuwen Swarmflow engine."""

    async def execute(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: Any,
    ) -> None:
        if not settings.provider_configured:
            raise ServiceError(
                "provider_not_configured",
                "Set OPENAI_API and API_KEY in the local .env file before starting a run.",
                503,
                True,
            )

        state = store.get_run_state(snapshot.id)
        restart_from = state.get("next_restart_from")
        instruction = state.get("next_instruction") or ""
        store.update_state(snapshot.id, next_restart_from=None, next_instruction=None)
        if restart_from in STAGE_ORDER:
            first_stage = stage_index(restart_from)
        else:
            first_stage = next(
                (
                    index
                    for index, stage in enumerate(snapshot.stages)
                    if stage.status.value != "completed"
                ),
                len(STAGE_ORDER),
            )

        for stage in STAGE_ORDER[first_stage:]:
            await service.check_boundary(snapshot.id, stage, control)
            service.set_running_stage(snapshot.id, stage)
            try:
                current = store.get_snapshot(snapshot.id)
                if stage == "brief":
                    result = await self._generate(
                        current,
                        store,
                        settings,
                        control,
                        service,
                        stage,
                        self._brief_prompt(current),
                        ResearchBrief,
                    )
                    await service.check_boundary(snapshot.id, stage, control)
                    store.update_state(snapshot.id, brief=result)
                    self._save_json_artifact(
                        current, store, service, stage, "brief.json", result, control
                    )
                    if result["scope_fit"] == "unsupported":
                        raise ServiceError(
                            "unsupported_research_scope",
                            result["scope_fit_reason"],
                            422,
                            False,
                        )
                elif stage == "literature":
                    result = await self._generate(
                        current,
                        store,
                        settings,
                        control,
                        service,
                        stage,
                        self._literature_prompt(current),
                        LiteratureSummary,
                    )
                    await service.check_boundary(snapshot.id, stage, control)
                    source_records = result.pop("_resolved_sources", [])
                    current_sources = [Source.model_validate(item) for item in source_records]
                    if not current_sources:
                        raise RuntimeError(
                            "The Swarmflow literature worker did not invoke its "
                            "registered search tool."
                        )
                    store.update_state(
                        snapshot.id,
                        literature_review=result,
                        sources=[source.model_dump(mode="json") for source in current_sources],
                    )
                    self._save_json_artifact(
                        current,
                        store,
                        service,
                        stage,
                        "literature_review.json",
                        result,
                        control,
                    )
                    self._save_json_artifact(
                        current,
                        store,
                        service,
                        stage,
                        "sources.json",
                        [source.model_dump(mode="json") for source in current_sources],
                        control,
                    )
                elif stage == "plan":
                    result = await self._generate_plan(
                        current, store, settings, control, service, instruction
                    )
                    await service.check_boundary(snapshot.id, stage, control)
                    store.update_state(snapshot.id, plan=result)
                    self._save_json_artifact(
                        current, store, service, stage, "plan.json", result, control
                    )
                    if current.mode == "guided":
                        await self._human_checkpoint(current, store, settings, control, service)
                        await service.check_boundary(snapshot.id, stage, control)
                elif stage == "experiment":
                    result = await self._run_experiment(current, store, settings, control, service)
                    await service.check_boundary(snapshot.id, stage, control)
                    store.update_state(snapshot.id, experiments=result)
                    self._register_experiment_artifacts(current, store, service, result, control)
                elif stage == "analysis":
                    result = await self._analyze(current, store)
                    await service.check_boundary(snapshot.id, stage, control)
                    store.update_state(snapshot.id, analysis=result)
                    self._register_analysis_artifacts(current, store, service, result, control)
                elif stage == "writing":
                    current = await self._ensure_current_revision_analysis(
                        current, store, control, service
                    )
                    result = await self._write_manuscript(
                        current, store, settings, control, service
                    )
                    await service.check_boundary(snapshot.id, stage, control)
                    store.update_state(
                        snapshot.id,
                        paper_markdown=result["paper_markdown"],
                        manuscript_verification=result.get("verification", {}),
                    )
                    self._register_manuscript_artifacts(current, store, service, result, control)
                elif stage == "review":
                    result = await self._review(current, store, settings, control, service)
                    await service.check_boundary(snapshot.id, stage, control)
                    store.update_state(snapshot.id, review=result)
                    self._save_json_artifact(
                        current, store, service, stage, "review.json", result, control
                    )
                else:
                    result = _export_manifest(current)
                    self._save_json_artifact(
                        current, store, service, stage, "export_manifest.json", result, control
                    )
                service.complete_stage(snapshot.id, stage)
            except (RunPaused, RunCancelled):
                raise
            except RestartResearch:
                raise
            except BaseException as exc:
                if control.pause_requested:
                    raise RunPaused() from exc
                if control.cancel_requested:
                    raise RunCancelled() from exc
                store.update_stage(snapshot.id, stage, "failed", self._safe_detail(exc))
                raise

    def _brief_prompt(self, snapshot: RunSnapshot) -> str:
        return (
            "First decide whether the user's actual question is answerable with a CPU-only "
            "tabular classification study using the selected scikit-learn dataset (or the "
            "selected uploaded classification dataset). This first release supports empirical "
            "classification questions about the selected data or general methods that can be "
            "tested on it. Do not mark a physical experiment, laboratory study, GPU-dependent "
            "workload, or unrelated scientific domain as supported by translating it into a "
            "Wine/Digits classification question. Set scope_fit to unsupported and explain "
            "the mismatch, then suggest a concise in-scope alternative. For a supported topic, "
            "set scope_fit to supported and explain why this workflow can test it. Do not claim "
            "novelty or cite sources. Return a precise question, scope, objectives, falsifiable "
            "hypotheses and limitations.\n"
            f"Topic: {snapshot.topic}\nDataset: {snapshot.dataset}\n"
            f"Language: {snapshot.language}"
        )

    def _literature_prompt(self, snapshot: RunSnapshot) -> str:
        brief = snapshot.brief or {}
        return (
            "As the literature researcher, first call the registered search_literature tool "
            "with a focused query derived from this research question. Do not invent sources. "
            "Then summarize only what returned titles and abstracts support, distinguishing "
            "metadata from abstract evidence. If no records are returned, say so and identify "
            "the evidence gap. Do not claim that a source supports a statement unless its "
            "available text supports it.\n"
            f"Topic: {snapshot.topic}\nQuestion: {brief.get('research_question', snapshot.topic)}\n"
            f"Objectives: {json.dumps(brief.get('objectives', []), ensure_ascii=False)}"
        )

    async def _generate_plan(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: Any,
        instruction: str,
    ) -> dict[str, Any]:
        from ..tools.experiments import ExperimentPlan

        upload_context = ""
        literature_evidence = json.dumps(
            [source.model_dump(mode="json") for source in snapshot.sources],
            ensure_ascii=False,
        )[:5000]
        if snapshot.dataset.startswith("upload:"):
            upload = store.get_upload(snapshot.dataset[7:])
            if upload is None:
                raise ServiceError("dataset_not_found", "Uploaded dataset was not found.", 404)
            upload_context = (
                f"\nUploaded target column: {upload['target_column']}\n"
                f"Uploaded dataset name: {upload['name']}"
            )
        prompt = (
            "Design a compact, reproducible CPU experiment using only the allowlisted schema. "
            "Use identical splits for compared conditions, at least three seeds, a limited "
            "Cartesian grid, and no parameter search on the holdout. Missingness is simulated "
            "MCAR. Keep the selected dataset fixed.\n"
            f"Topic: {snapshot.topic}\nDataset: {snapshot.dataset}{upload_context}\n"
            f"Research brief: {json.dumps(snapshot.brief or {}, ensure_ascii=False)}\n"
            f"Literature evidence: {literature_evidence}\n"
            f"User instruction: {instruction or 'None'}"
        )
        result = await self._generate(
            snapshot,
            store,
            settings,
            control,
            service,
            "plan",
            prompt,
            ExperimentPlan,
        )
        result["dataset"] = "upload" if snapshot.dataset.startswith("upload:") else snapshot.dataset
        if snapshot.dataset.startswith("upload:"):
            upload = store.get_upload(snapshot.dataset[7:])
            if upload is None:
                raise ServiceError("dataset_not_found", "Uploaded dataset was not found.", 404)
            result["data_path"] = str(upload["path"])
            result["target_column"] = upload["target_column"]
        else:
            result["data_path"] = None
            result["target_column"] = None
        validated = ExperimentPlan.model_validate(result)
        return validated.model_dump(mode="json")

    async def _generate(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: Any,
        stage: str,
        prompt: str,
        schema: type[BaseModel],
    ) -> dict[str, Any]:
        row = store.get_row(snapshot.id)
        usage = json.loads(row["usage_json"]) if row is not None else {}
        if int(usage.get("calls", 0)) >= snapshot.budgets.max_calls:
            raise ServiceError(
                "call_budget_exhausted",
                "The configured model-call budget has been exhausted.",
                429,
                True,
            )
        remaining_tokens = snapshot.budgets.max_tokens - int(usage.get("tokens", 0))
        if remaining_tokens <= 0:
            raise ServiceError(
                "token_budget_exhausted",
                "The configured token budget has been exhausted.",
                429,
                True,
            )
        return await self._run_swarmflow(
            snapshot,
            store,
            settings,
            control,
            service,
            stage,
            {
                "task": stage,
                "phase": self._stage_title(stage),
                "label": self._stage_role(stage),
                "prompt": prompt,
                "schema": schema.model_json_schema(),
            },
            remaining_tokens=remaining_tokens,
        )

    async def _human_checkpoint(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: Any,
    ) -> None:
        prompt = (
            "ResearchPilot 已生成实验方案，请确认后继续；如需调整，请写明约束或修改意见。"
            if snapshot.language == "zh"
            else (
                "Review the proposed experiment plan. Reply with approval or specify changes "
                "before the CPU run."
            )
        )
        await self._run_swarmflow(
            snapshot,
            store,
            settings,
            control,
            service,
            "human_review",
            {"task": "human_review", "prompt": prompt},
            remaining_tokens=None,
        )

    async def _run_swarmflow(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: Any,
        stage: str,
        args: dict[str, Any],
        *,
        remaining_tokens: int | None,
    ) -> dict[str, Any]:
        try:
            from openjiuwen.agent_teams import InProcessMessager
            from openjiuwen.agent_teams.paths import configure_openjiuwen_home
            from openjiuwen.agent_teams.schema.events import (
                EventMessage,
                TeamEvent,
                swarmflow_human_reply_topic,
            )
            from openjiuwen.agent_teams.workflow import WorkflowObserver, run_swarmflow
            from openjiuwen.agent_teams.workflow.engine.budget import BudgetLedger
            from openjiuwen.agent_teams.workflow.engine.runtime import AbortSignal
            from openjiuwen.core.foundation.llm import ModelClientConfig, ModelRequestConfig
            from openjiuwen.core.foundation.tool import LocalFunction, ToolCard
            from openjiuwen.harness.schema.build_context import BuildContext
            from openjiuwen.harness.schema.deep_agent_spec import (
                BuiltinToolSpec,
                DeepAgentSpec,
                TeamModelConfig,
                register_tool_provider,
            )
        except ImportError as exc:
            raise RuntimeError("openjiuwen==0.1.19 is required to execute research runs.") from exc

        configure_openjiuwen_home(store.data_dir / "openjiuwen")
        bridge = _RuntimeBridge(
            run_id=snapshot.id,
            revision=snapshot.active_revision,
            stage=stage,
            attempt_id=control.attempt_id,
            store=store,
            service=service,
            control=control,
            max_stage_model_calls=1 if stage == "review" else None,
        )
        client = ModelClientConfig(
            client_provider="OpenAI",
            api_key=settings.api_key,
            api_base=settings.api_base,
            verify_ssl=True,
        )
        models = [snapshot.requested_model, *settings.fallback_models]
        models = list(dict.fromkeys(model for model in models if model))
        last_error: BaseException | None = None
        for model_name in models:
            bridge.stage_model_calls = 0
            bridge.stage_retry_budget_exhausted = False
            if stage != "human_review":
                current_row = store.get_row(snapshot.id)
                current_usage = json.loads(current_row["usage_json"]) if current_row else {}
                if int(current_usage.get("calls", 0)) >= snapshot.budgets.max_calls:
                    raise ServiceError(
                        "call_budget_exhausted",
                        "The configured model-call budget has been exhausted.",
                        429,
                        True,
                    )
                if remaining_tokens is not None:
                    remaining_tokens = snapshot.budgets.max_tokens - int(
                        current_usage.get("tokens", 0)
                    )
                    if remaining_tokens <= 0:
                        raise ServiceError(
                            "token_budget_exhausted",
                            "The configured token budget has been exhausted.",
                            429,
                            True,
                        )
            model_spec = TeamModelConfig(
                model_client_config=client,
                model_request_config=ModelRequestConfig(
                    model_name=model_name,
                    reasoning_effort=settings.reasoning_effort,
                    max_tokens=(
                        _model_output_token_limit(
                            stage,
                            str(args.get("prompt", "")),
                            remaining_tokens,
                        )
                        if remaining_tokens is not None
                        else None
                    ),
                ),
            )
            tool_specs = []
            if stage == "literature":
                register_tool_provider(
                    _LITERATURE_TOOL,
                    self._literature_tool_provider(LocalFunction, ToolCard),
                )
                tool_specs = [BuiltinToolSpec(type=_LITERATURE_TOOL)]
            worker_spec = _restricted_agent_spec(
                DeepAgentSpec,
                model_spec,
                tools=tool_specs,
                max_iterations=1 if stage == "review" else 5,
            )
            human_spec = _restricted_agent_spec(
                DeepAgentSpec,
                model_spec,
            )
            build_context = BuildContext(language="cn", extras={"researchpilot": bridge})
            messager = InProcessMessager()
            runtime_id = (
                f"{snapshot.id}-r{snapshot.active_revision}-a{control.attempt_id[-8:]}-{stage}"
            )
            session_id = f"researchpilot-{snapshot.id}"
            abort_signal = AbortSignal()
            control.abort_signal = abort_signal
            if control.pause_requested:
                abort_signal.set("pause")
            elif control.cancel_requested:
                abort_signal.set("stop")

            async def send_human_reply(
                correlation_id: str,
                answer: str,
                *,
                current_messager: Any = messager,
                current_session_id: str = session_id,
                current_runtime_id: str = runtime_id,
            ) -> None:
                topic = swarmflow_human_reply_topic(
                    current_session_id, _TEAM_NAME, current_runtime_id
                )
                await current_messager.publish(
                    topic_id=topic,
                    message=EventMessage(
                        event_type=TeamEvent.WORKFLOW_HUMAN_REPLY,
                        payload={"correlation_id": correlation_id, "answer": answer},
                        sender_id="user",
                    ),
                )

            control.human_reply = send_human_reply

            def on_event(event: Any) -> None:
                kind = str(getattr(event, "kind", "unknown"))
                if kind == "human_prompt":
                    service.set_waiting_for_human(
                        snapshot.id,
                        control,
                        str(getattr(event, "correlation_id", "")),
                        str(getattr(event, "prompt", "")),
                        attempt_id=control.attempt_id,
                    )
                elif kind == "human_replied":
                    bridge.human_answer = str(getattr(event, "answer", "") or "")
                payload = {
                    field: getattr(event, field, None)
                    for field in (
                        "phase",
                        "label",
                        "model",
                        "outcome",
                        "message",
                        "correlation_id",
                        "tokens",
                    )
                    if getattr(event, field, None) is not None
                }
                if kind == "human_prompt":
                    payload["prompt"] = str(getattr(event, "prompt", ""))[:2_000]
                if kind == "human_replied":
                    payload["answer"] = str(getattr(event, "answer", ""))[:2_000]
                try:
                    service.add_engine_event(
                        snapshot.id,
                        f"swarmflow_{kind}",
                        payload,
                        stage="plan" if stage == "human_review" else stage,
                        revision=snapshot.active_revision,
                        attempt_id=control.attempt_id,
                    )
                except Exception:
                    logger.debug("Could not persist Swarmflow progress event", exc_info=True)

            observer = WorkflowObserver(on_event=on_event)
            budget = BudgetLedger(total=remaining_tokens)
            from openjiuwen.core.runner import Runner
            from openjiuwen.core.runner.callback import AbortError, LLMCallEvents

            callback_framework = Runner.callback_framework
            call_events = []
            token_usage_events = []
            token_usage_callback = None
            retry_diagnostics: list[str] = []

            def log_swarmflow_diagnostic(
                message: str, *, current_diagnostics: list[str] = retry_diagnostics
            ) -> None:
                normalized = str(message)
                lowered = normalized.lower()
                if "attempt" not in lowered or "failed" not in lowered:
                    return
                normalized = re.sub(
                    r"(?is)input_value=.*?(?=, input_type=|$)",
                    "input_value=[omitted]",
                    normalized,
                )
                normalized = self._safe_detail(RuntimeError(normalized))
                current_diagnostics.append(normalized[:400])

            def persist_retry_diagnostics(
                current_model_name: str = model_name,
                current_diagnostics: list[str] = retry_diagnostics,
            ) -> None:
                if not current_diagnostics:
                    return
                try:
                    service.add_engine_event(
                        snapshot.id,
                        "model_retry_diagnostics",
                        {
                            "model": current_model_name,
                            "count": len(current_diagnostics),
                            "details": current_diagnostics[:3],
                        },
                        stage=stage,
                        revision=snapshot.active_revision,
                        attempt_id=control.attempt_id,
                    )
                except Exception:
                    logger.debug("Could not persist model retry diagnostics", exc_info=True)

            scope_token = None
            try:
                if stage != "human_review":
                    account_model_call, call_events = await _register_model_call_budget(
                        callback_framework,
                        [
                            LLMCallEvents.LLM_INVOKE_INPUT,
                            LLMCallEvents.LLM_STREAM_INPUT,
                        ],
                        bridge=bridge,
                        snapshot=snapshot,
                        store=store,
                        service=service,
                        model_name=model_name,
                        abort_error_type=AbortError,
                        namespace=(
                            f"researchpilot:{snapshot.id}:{control.attempt_id}:{stage}:{model_name}"
                        ),
                    )
                    token_usage_callback, token_usage_events = await _register_token_usage(
                        callback_framework,
                        [
                            LLMCallEvents.LLM_INVOKE_OUTPUT,
                            LLMCallEvents.LLM_STREAM_COMPLETED,
                        ],
                        bridge=bridge,
                        snapshot=snapshot,
                        service=service,
                        namespace=(
                            f"researchpilot:{snapshot.id}:{control.attempt_id}:"
                            f"{stage}:{model_name}:usage"
                        ),
                    )
                    scope_token = _ACTIVE_MODEL_CALL_SCOPE.set(bridge.model_call_scope)
                result = await _await_swarmflow(
                    stage,
                    run_swarmflow(
                        str(Path(__file__).with_name("swarmflow_workflow.py")),
                        model=model_spec.build(),
                        observer=observer,
                        args=args,
                        team_name=_TEAM_NAME,
                        language="cn",
                        log_sink=log_swarmflow_diagnostic,
                        worker_base_spec=worker_spec,
                        human_base_spec=human_spec,
                        build_context=build_context,
                        messager=messager,
                        session_id=session_id,
                        abort_event=abort_signal,
                        run_id=runtime_id,
                        budget=budget,
                    ),
                )
            except BaseException as exc:
                persist_retry_diagnostics()
                control.abort_signal = None
                control.human_reply = None
                if control.pause_requested:
                    raise RunPaused() from exc
                if control.cancel_requested:
                    raise RunCancelled() from exc
                if bridge.call_budget_exhausted:
                    raise ServiceError(
                        "call_budget_exhausted",
                        "The configured model-call budget has been exhausted.",
                        429,
                        True,
                    ) from exc
                if bridge.token_budget_exhausted:
                    raise ServiceError(
                        "token_budget_exhausted",
                        "The configured token budget has been exhausted.",
                        429,
                        True,
                    ) from exc
                if bridge.stage_retry_budget_exhausted:
                    raise ServiceError(
                        "review_retry_budget_exhausted",
                        _REVIEW_RETRY_BUDGET_MESSAGE,
                        429,
                        True,
                    ) from exc
                if self._is_retryable_model_error(exc) and model_name != models[-1]:
                    service.add_engine_event(
                        snapshot.id,
                        "model_fallback",
                        {
                            "failed_model": model_name,
                            "next_model": models[models.index(model_name) + 1],
                            "reason": self._safe_detail(exc),
                        },
                        stage=stage,
                        revision=snapshot.active_revision,
                        attempt_id=control.attempt_id,
                    )
                    last_error = exc
                    continue
                raise
            finally:
                if scope_token is not None:
                    _ACTIVE_MODEL_CALL_SCOPE.reset(scope_token)
                for event_name in call_events:
                    callback_framework.unregister_sync(event_name, account_model_call)
                if token_usage_callback is not None:
                    for event_name in token_usage_events:
                        callback_framework.unregister_sync(event_name, token_usage_callback)
                control.abort_signal = None
                control.human_reply = None

            persist_retry_diagnostics()
            if bridge.token_budget_exhausted:
                raise ServiceError(
                    "token_budget_exhausted",
                    "The configured token budget has been exhausted.",
                    429,
                    True,
                )
            if bridge.stage_retry_budget_exhausted:
                raise ServiceError(
                    "review_retry_budget_exhausted",
                    _REVIEW_RETRY_BUDGET_MESSAGE,
                    429,
                    True,
                )
            if stage == "literature" and bridge.tool_calls == 0:
                raise RuntimeError(
                    "The Swarmflow literature worker returned without calling its "
                    "registered search tool."
                )
            if isinstance(result, BaseModel):
                result = result.model_dump(mode="json")
            elif not isinstance(result, dict):
                try:
                    result = json.loads(str(result))
                except json.JSONDecodeError as exc:
                    raise ValueError("Swarmflow returned an invalid structured result.") from exc
            if not isinstance(result, dict):
                raise ValueError("Swarmflow returned an invalid structured result.")
            if stage == "literature":
                result["_resolved_sources"] = bridge.sources
            return result
        if last_error is not None:
            raise last_error
        raise RuntimeError("No compatible model is configured.")

    def _literature_tool_provider(self, local_function_type: Any, tool_card_type: Any):
        def factory(_params: dict[str, Any], context: Any) -> Any:
            bridge: _RuntimeBridge = context.extras["researchpilot"]

            async def search_literature_tool(query: str, limit: int = 6) -> dict[str, Any]:
                from ..tools.literature import search_literature

                sources = await search_literature(query, limit)
                bridge.tool_calls += 1
                bridge.sources = sources
                bridge.service.add_engine_event(
                    bridge.run_id,
                    "literature_tool_completed",
                    {"query": query, "result_count": len(sources)},
                    stage=bridge.stage,
                    revision=bridge.revision,
                    attempt_id=bridge.attempt_id,
                )
                return {
                    "result_count": len(sources),
                    "sources": [
                        {
                            "id": source["id"],
                            "title": source["title"],
                            "year": source.get("year"),
                            "doi": source.get("doi"),
                            "abstract": source.get("abstract"),
                            "evidence_level": source.get("evidence_level", "metadata"),
                            "provider": source.get("provider"),
                            "url": source["url"],
                        }
                        for source in sources
                    ],
                }

            card = tool_card_type(
                id="researchpilot.search_literature",
                name="search_literature",
                description=(
                    "Search OpenAlex and Crossref for real scholarly metadata and abstracts. "
                    "Returns source identifiers; it does not verify claim support."
                ),
                input_params={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "minLength": 1, "maxLength": 512},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
                parallel_safe=False,
                stateless=False,
                idempotent=True,
            )
            return local_function_type(card=card, func=search_literature_tool)

        return factory

    async def _run_experiment(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: Any,
    ) -> dict[str, Any]:
        plan = snapshot.plan
        if not plan:
            raise RuntimeError("A validated experiment plan is required before execution.")
        remaining = snapshot.budgets.cpu_seconds - snapshot.usage.get("cpu_seconds", 0)
        if remaining <= 0:
            raise ServiceError(
                "cpu_budget_exhausted",
                "The configured CPU experiment budget has been exhausted.",
                429,
                True,
            )
        output_dir = (
            store.run_root(snapshot.id)
            / "revisions"
            / f"r{snapshot.active_revision}"
            / "experiment"
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        plan_path = output_dir / "input-plan.json"
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        clean_home = output_dir / "isolated-home"
        clean_home.mkdir(exist_ok=True)
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(clean_home),
            "PYTHONPATH": str(settings.project_root / "backend"),
            "MPLBACKEND": "Agg",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
        }
        command = [
            sys.executable,
            "-m",
            "researchpilot.tools.experiments",
            "--plan",
            str(plan_path),
            "--output",
            str(output_dir),
            "--deadline-seconds",
            str(remaining),
        ]
        started = time.monotonic()
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=settings.project_root,
            env=env,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        communicate = asyncio.create_task(process.communicate())
        deadline = time.monotonic() + remaining
        while not communicate.done():
            if control.cancel_requested or control.pause_requested:
                process.terminate()
                try:
                    await asyncio.wait_for(communicate, timeout=5)
                except TimeoutError:
                    process.kill()
                    await communicate
                if control.cancel_requested:
                    raise RunCancelled()
                raise RunPaused()
            if time.monotonic() >= deadline:
                process.terminate()
                try:
                    stdout, stderr = await asyncio.wait_for(communicate, timeout=5)
                except TimeoutError:
                    process.kill()
                    stdout, stderr = await communicate
                service.update_usage(
                    run_id=snapshot.id,
                    cpu_seconds=max(1, math.ceil(time.monotonic() - started)),
                )
                raise ServiceError(
                    "experiment_timeout",
                    "The CPU experiment exceeded its configured time budget. "
                    "Partial outputs were retained.",
                    504,
                    True,
                )
            await asyncio.sleep(0.2)
        stdout, stderr = await communicate
        elapsed = max(1, math.ceil(time.monotonic() - started))
        service.update_usage(run_id=snapshot.id, cpu_seconds=elapsed)
        result_path = output_dir / "results.json"
        if process.returncode != 0 or not result_path.is_file():
            detail = (stderr or stdout).decode("utf-8", errors="replace")[-2_000:]
            raise ServiceError(
                "experiment_failed",
                "CPU experiment failed; the run directory retains any partial results. "
                f"{detail.strip()}",
                500,
                True,
            )
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if result.get("status") != "completed":
            raise ServiceError(
                "experiment_incomplete",
                "The CPU experiment did not complete all requested conditions; "
                "partial measurements were retained.",
                422,
                True,
            )
        return result

    async def _analyze(self, snapshot: RunSnapshot, store: SQLiteStore) -> dict[str, Any]:
        if not snapshot.experiments:
            raise RuntimeError("Completed experiment measurements are required for analysis.")
        from ..tools.analysis import analyze_results

        output_dir = store.run_root(snapshot.id) / "revisions" / f"r{snapshot.active_revision}"
        return await asyncio.to_thread(analyze_results, snapshot.experiments, output_dir)

    async def _ensure_current_revision_analysis(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        control: RunControl,
        service: Any,
    ) -> RunSnapshot:
        analysis = snapshot.analysis or {}
        revision_root = store.run_root(snapshot.id) / "revisions" / f"r{snapshot.active_revision}"
        relative_paths = [analysis.get("summary_path"), analysis.get("evidence_path")]
        for figure in analysis.get("figures", []):
            if isinstance(figure, dict):
                relative_paths.extend(figure.get(key) for key in ("preview", "svg", "pdf", "tiff"))
        paths = [path for path in relative_paths if isinstance(path, str)]
        if paths and all((revision_root / path).is_file() for path in paths):
            return snapshot

        rebuilt = await self._analyze(snapshot, store)
        await service.check_boundary(snapshot.id, "writing", control)
        store.update_state(snapshot.id, analysis=rebuilt)
        current = store.get_snapshot(snapshot.id)
        self._register_analysis_artifacts(current, store, service, rebuilt, control)
        return store.get_snapshot(snapshot.id)

    async def _write_manuscript(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: Any,
    ) -> dict[str, Any]:
        from ..tools.experiments import KNN_DISTANCE_LIMITATION

        knn_limitations = {
            "en": KNN_DISTANCE_LIMITATION,
            "zh": _KNN_DISTANCE_LIMITATION_ZH,
        }
        literature_review = store.get_run_state(snapshot.id).get("literature_review", {})
        evidence = _manuscript_evidence(snapshot, literature_review)
        evidence["reproduction_package"] = _reproduction_evidence(snapshot, store)
        revision_root = store.run_root(snapshot.id) / "revisions" / f"r{snapshot.active_revision}"
        output_dir = revision_root / "paper"
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "writer_evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        prompt = (
            "Write a completed empirical research report in the selected language, not a "
            "proposal or planned study. For Chinese, target about 2,000-3,500 Chinese characters "
            "across the prose sections. The title must describe the completed study and must not "
            "say pending human approval, proposed, or future work. Use only this evidence package. "
            "The final experiment plan, execution metadata, per-seed rows, condition summaries "
            "and analysis claims are authoritative for methods and results. A prior brief is "
            "omitted when a later plan intervention superseded it. Explain the measured trends, "
            "including null or negative findings; do not restate all 24 condition rows as prose or "
            "create a second full-grid table. Distinguish descriptive comparisons and sample "
            "standard deviations from confidence intervals, and report the actual estimator and "
            "timing protocol. Do not invent numerical results, statistical tests, source details, "
            "or claims of novelty. The deterministic renderer inserts the complete measured table "
            "and figures. Cite only returned source IDs as [@source_id], and state evidence "
            "limitations honestly. The reproduction package includes the actual exported code "
            "and dependency versions; do not call available files or recorded versions missing. "
            "Do not claim that an independent reproduction was performed unless supplied as "
            "evidence.\n"
            f"Evidence package: {json.dumps(evidence, ensure_ascii=False, separators=(',', ':'))}\n"
            "Mandatory protocol-specific limitation when KNN imputation is used: "
            f"{knn_limitations[snapshot.language]}\n"
        )
        sections = await self._generate(
            snapshot,
            store,
            settings,
            control,
            service,
            "writing",
            prompt,
            ManuscriptSections,
        )
        if "knn" in (snapshot.plan or {}).get("imputations", []):
            limitation = knn_limitations[snapshot.language]
            existing_limitations = sections.get("limitations", "").strip()
            if limitation not in existing_limitations:
                sections["limitations"] = "\n\n".join(
                    part for part in (existing_limitations, limitation) if part
                )
        from ..tools.manuscript import render_manuscript

        (output_dir / "writer_sections.json").write_text(
            json.dumps(sections, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        manuscript_analysis, figure_files = await asyncio.to_thread(
            self._copy_analysis_figures,
            snapshot.analysis or {},
            revision_root,
            output_dir,
        )
        manuscript = await asyncio.to_thread(
            render_manuscript,
            sections,
            snapshot.experiments or {},
            [source.model_dump(mode="json") for source in snapshot.sources],
            manuscript_analysis,
            output_dir,
            snapshot.language,
        )
        manuscript["files"].extend(figure_files)
        manuscript["files"].extend(
            {"path": name, "kind": "evidence_json", "name": name}
            for name in ("writer_evidence.json", "writer_sections.json")
        )
        return manuscript

    @staticmethod
    def _copy_analysis_figures(
        analysis: dict[str, Any], revision_root: Path, output_dir: Path
    ) -> tuple[dict[str, Any], list[dict[str, str]]]:
        revision_root = revision_root.resolve()
        output_dir = output_dir.resolve()
        manuscript_analysis = dict(analysis)
        copied_figures = []
        files = []
        copied_paths: set[str] = set()
        for figure in analysis.get("figures", []):
            if not isinstance(figure, dict):
                continue
            copied = dict(figure)
            for key in ("preview", "svg", "pdf", "tiff"):
                relative = figure.get(key)
                if not isinstance(relative, str):
                    continue
                source = (revision_root / relative).resolve()
                try:
                    source.relative_to(revision_root)
                except ValueError:
                    continue
                if not source.is_file():
                    continue
                relative_target = Path("figures") / source.name
                destination = output_dir / relative_target
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
                paper_relative = relative_target.as_posix()
                copied[key] = paper_relative
                if paper_relative not in copied_paths:
                    copied_paths.add(paper_relative)
                    files.append({"path": paper_relative, "kind": "figure", "name": source.name})
            copied_figures.append(copied)
        manuscript_analysis["figures"] = copied_figures
        return manuscript_analysis, files

    async def _review(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: Any,
    ) -> dict[str, Any]:
        state = store.get_run_state(snapshot.id)
        verification = state.get("manuscript_verification", {})
        evidence = _manuscript_evidence(snapshot, state.get("literature_review", {}))
        paper = snapshot.paper_markdown or ""
        plan = evidence.get("final_experiment_plan") or {}
        protocol = evidence.get("protocol") or {}
        numeric_checks = verification.get("numeric_claims", {})
        numeric_warnings = numeric_checks.get("unsupported_numeric_literals", [])
        if not isinstance(numeric_warnings, list):
            numeric_warnings = [str(numeric_warnings)] if numeric_warnings else []
        numeric_warnings = [str(warning)[:180] for warning in numeric_warnings[:20]]

        source_rows = []
        for source in snapshot.sources:
            record = _model_dump(source)
            if isinstance(record, dict):
                source_rows.append(
                    {
                        "id": str(record.get("id", ""))[:160],
                        "resolution": str(record.get("verification_status", "unknown"))[:80],
                        "text_scope": str(record.get("available_text_scope", "metadata"))[:80],
                    }
                )
        citation_ids = {
            source_id.strip().removeprefix("@").strip()
            for citation in re.findall(r"\[@([^\]]+)\]", paper)
            for source_id in citation.split(";")
            if source_id.strip()
        }

        summary_table = evidence.get("all_condition_summaries") or {}
        summary_columns = summary_table.get("columns", [])
        summary_indexes = {
            field: index
            for index, field in enumerate(summary_columns)
            if field
            in {
                "condition_id",
                "model",
                "imputation",
                "sample_fraction",
                "missing_rate",
                "n_seeds",
                "mean_accuracy",
                "std_accuracy",
                "mean_balanced_accuracy",
                "std_balanced_accuracy",
                "mean_macro_f1",
                "std_macro_f1",
                "mean_fit_predict_seconds",
            }
        }
        condition_summaries = [
            {
                field: row[index]
                for field, index in summary_indexes.items()
                if isinstance(row, (list, tuple)) and index < len(row)
            }
            for row in summary_table.get("rows", [])
            if isinstance(row, (list, tuple))
        ]
        analysis = snapshot.analysis or {}
        chart_summary_rows = analysis.get("metric_summaries")
        if isinstance(chart_summary_rows, list):
            condition_summaries = [row for row in chart_summary_rows if isinstance(row, dict)]

        reproduction = _reproduction_evidence(snapshot, store)
        figure_artifacts = [
            {
                "name": item.name,
                "path": item.relative_path,
                "kind": item.kind,
            }
            for item in snapshot.artifacts
            if item.state == "valid" and item.stage == "analysis" and item.kind == "figure"
        ]
        figures = []
        for figure in analysis.get("figures", []):
            if not isinstance(figure, dict):
                continue
            figures.append(
                {
                    "name": str(figure.get("name", ""))[:160],
                    "caption": str(figure.get("caption", ""))[:1_000],
                    "outputs": {
                        key: str(figure[key])[:240]
                        for key in ("preview", "svg", "pdf", "tiff")
                        if isinstance(figure.get(key), str)
                    },
                    "contract": figure.get("contract", {}),
                    "generation_provenance": {
                        "renderer": "researchpilot.tools.analysis._figure_summary",
                        "summary_source": "metric_summaries aggregated from per-seed result rows",
                        "x_axis": "missing_rate",
                        "y_axis": "mean_accuracy",
                        "panels": ["model", "imputation"],
                        "series": "sample_fraction",
                        "error_bars": (
                            "std_accuracy (sample standard deviation, not confidence interval)"
                        ),
                    },
                }
            )
        numeric_evidence = {
            "results_section_checked": bool(
                numeric_checks.get("results_section_literals_checked", False)
            ),
            "unsupported_literals": numeric_warnings,
            "omitted_warning_count": max(
                0,
                len(numeric_checks.get("unsupported_numeric_literals", [])) - len(numeric_warnings),
            )
            if isinstance(numeric_checks.get("unsupported_numeric_literals", []), list)
            else 0,
            "measured_table_rows": verification.get("measured_table_rows"),
            "statistical_significance_tested": verification.get(
                "statistical_significance_tested", False
            ),
        }
        review_evidence = {
            "dataset": evidence.get("dataset"),
            "experiment_status": evidence.get("experiment_status"),
            "completed_conditions": evidence.get("completed_conditions"),
            "requested_conditions": evidence.get("requested_conditions"),
            "final_plan": {
                key: plan[key]
                for key in (
                    "dataset",
                    "models",
                    "sample_fractions",
                    "missing_rates",
                    "imputations",
                    "seeds",
                    "test_size",
                )
                if isinstance(plan, dict) and key in plan
            },
            "protocol": {
                key: protocol[key]
                for key in (
                    "task",
                    "split",
                    "holdout_test_size",
                    "fixed_holdout_per_seed",
                    "holdout_reused_for_comparison",
                    "holdout_used_for_selection",
                    "hyperparameter_search",
                    "preprocessing_fit_scope",
                    "missingness",
                    "metrics",
                    "variability",
                    "statistical_significance_tested",
                    "limitations",
                )
                if isinstance(protocol, dict) and key in protocol
            },
            "execution_metadata": evidence.get("execution_metadata"),
            "split_records": evidence.get("split_records"),
            "all_condition_summaries": condition_summaries,
            "per_seed_measurements": evidence.get("per_seed_measurements"),
            "condition_failures": [
                str(item)[:240] for item in evidence.get("condition_failures", [])[:12]
            ],
            "numeric_validation": numeric_evidence,
            "citation_validation": {
                "citation_ids_in_paper": sorted(citation_ids)[:32],
                "resolved_sources": source_rows,
                "unknown_ids": [
                    str(item)[:160] for item in verification.get("unknown_citation_ids", [])[:24]
                ],
                "unverified_source_ids": [
                    str(item)[:160] for item in verification.get("unverified_source_ids", [])[:24]
                ],
                "existence_verified": bool(verification.get("citation_existence_verified", False)),
                "claim_support_verified": bool(verification.get("claim_support_verified", False)),
            },
            "reproduction": {
                **reproduction,
            },
            "figures": figures,
            "available_figure_artifacts": figure_artifacts,
            "figure_pixels_visually_inspected": False,
        }
        prompt = (
            "Audit the complete manuscript against the compact evidence below. Return a concise "
            "evidence-grounded report; do not rewrite the paper or add facts. The deterministic "
            "numeric warnings are binding: report numerical consistency as false if any warning "
            "is present or omitted. The condition summaries are measured values; do not invent "
            "additional metrics or statistical significance. Check per-seed rows against the "
            "complete condition summaries and assess procedural claims against the supplied "
            "protocol, execution metadata, and saved reproduction excerpts. Figure summaries and "
            "generation provenance are supplied, but this text-only review has not visually "
            "inspected rendered pixels; do not describe a figure as missing when available figure "
            "artifacts are listed. Citation existence must agree with "
            "the recorded resolution result. Metadata or abstracts alone do not prove claim "
            "support; set claim_support_verified false unless full-text evidence is supplied. "
            "Prioritize material findings and keep each item to one sentence.\n"
            f"Complete paper: {paper}\n"
            f"Compact audit evidence: "
            f"{json.dumps(review_evidence, ensure_ascii=False, separators=(',', ':'))}"
        )
        return await self._generate(
            snapshot,
            store,
            settings,
            control,
            service,
            "review",
            prompt,
            ReviewReport,
        )

    def _save_json_artifact(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        service: Any,
        stage: str,
        relative_path: str,
        value: Any,
        control: RunControl,
    ) -> None:
        target = (
            store.run_root(snapshot.id)
            / "revisions"
            / f"r{snapshot.active_revision}"
            / stage
            / relative_path
        )
        artifact = store.write_artifact(
            snapshot.id,
            snapshot.active_revision,
            stage,
            "plan_json" if stage == "plan" else "evidence_json",
            target.relative_to(store.run_root(snapshot.id)).as_posix(),
            json.dumps(value, ensure_ascii=False, indent=2, default=str),
        )
        service.add_engine_event(
            snapshot.id,
            "artifact_created",
            {"artifact_id": artifact.id, "kind": artifact.kind, "name": artifact.name},
            stage=stage,
            revision=snapshot.active_revision,
            attempt_id=control.attempt_id,
        )

    def _register_experiment_artifacts(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        service: Any,
        result: dict[str, Any],
        control: RunControl,
    ) -> None:
        output_dir = (
            store.run_root(snapshot.id)
            / "revisions"
            / f"r{snapshot.active_revision}"
            / "experiment"
        )
        kinds = {
            "results_json": "evidence_json",
            "plan_json": "plan_json",
            "experiment_code": "experiment_code",
            "uploaded_data": "other",
        }
        for key, relative in (result.get("artifacts") or {}).items():
            path = (output_dir / relative).resolve()
            try:
                path.relative_to(output_dir.resolve())
            except ValueError:
                continue
            if path.is_file():
                artifact = service.create_artifact(
                    snapshot.id,
                    snapshot.active_revision,
                    "experiment",
                    kinds.get(key, "other"),
                    path,
                    attempt_id=control.attempt_id,
                )
                if key == "results_json":
                    result["artifact_id"] = artifact.id

    def _register_analysis_artifacts(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        service: Any,
        analysis: dict[str, Any],
        control: RunControl,
    ) -> None:
        root = store.run_root(snapshot.id) / "revisions" / f"r{snapshot.active_revision}"
        relative_paths = [analysis.get("summary_path"), analysis.get("evidence_path")]
        for figure in analysis.get("figures", []):
            relative_paths.extend(figure.get(key) for key in ("preview", "svg", "pdf", "tiff"))
        for relative in filter(None, relative_paths):
            path = (root / relative).resolve()
            try:
                path.relative_to(root.resolve())
            except ValueError:
                continue
            if path.is_file():
                if path.suffix.lower() == ".csv":
                    kind = "results_csv"
                elif path.suffix.lower() in {".png", ".svg", ".pdf", ".tiff"}:
                    kind = "figure"
                else:
                    kind = "evidence_json"
                service.create_artifact(
                    snapshot.id,
                    snapshot.active_revision,
                    "analysis",
                    kind,
                    path,
                    attempt_id=control.attempt_id,
                )

    def _register_manuscript_artifacts(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        service: Any,
        manuscript: dict[str, Any],
        control: RunControl,
    ) -> None:
        root = store.run_root(snapshot.id) / "revisions" / f"r{snapshot.active_revision}" / "paper"
        kinds = {"paper.md": "paper_markdown", "paper.tex": "latex", "references.bib": "bibtex"}
        registered_paths: set[Path] = set()
        for item in manuscript.get("files", []):
            path = (root / item["path"]).resolve()
            try:
                path.relative_to(root.resolve())
            except ValueError:
                continue
            if path.is_file() and path not in registered_paths:
                service.create_artifact(
                    snapshot.id,
                    snapshot.active_revision,
                    "writing",
                    kinds.get(path.name, item.get("kind", "other")),
                    path,
                    name=item.get("name", path.name),
                    attempt_id=control.attempt_id,
                )
                registered_paths.add(path)
        evidence_path = root / "manuscript_evidence.json"
        if evidence_path.is_file() and evidence_path.resolve() not in registered_paths:
            service.create_artifact(
                snapshot.id,
                snapshot.active_revision,
                "writing",
                "evidence_json",
                evidence_path,
                attempt_id=control.attempt_id,
            )
        if manuscript.get("pdf_error"):
            service.add_engine_event(
                snapshot.id,
                "paper_pdf_failed",
                {"message": manuscript["pdf_error"]},
                stage="writing",
                revision=snapshot.active_revision,
                attempt_id=control.attempt_id,
            )

    @staticmethod
    def _stage_role(stage: str) -> str:
        return {
            "brief": "research_problem_formulator",
            "literature": "literature_researcher",
            "plan": "experiment_designer",
            "writing": "scientific_writer",
            "review": "evidence_reviewer",
        }.get(stage, stage)

    @staticmethod
    def _stage_title(stage: str) -> str:
        return {
            "brief": "Research brief",
            "literature": "Literature review",
            "plan": "Experiment plan",
            "writing": "Manuscript drafting",
            "review": "Evidence review",
        }.get(stage, stage)

    @staticmethod
    def _safe_detail(error: BaseException) -> str:
        message = re.sub(
            r"(?i)(api[_-]?key|authorization|secret|password)(\s*[:=]\s*)[^\s,;]+",
            r"\1\2[redacted]",
            str(error),
        )
        message = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "[redacted]", message)
        return message[:500] if message else type(error).__name__

    @staticmethod
    def _is_retryable_model_error(error: BaseException) -> bool:
        message = SwarmflowResearchEngine._safe_detail(error).lower()
        status = getattr(error, "status_code", None) or getattr(error, "http_status", None)
        if status in {404, 408, 409, 429, 500, 502, 503, 504}:
            return True
        return any(
            token in message
            for token in (
                "timeout",
                "timed out",
                "rate limit",
                "too many requests",
                "connection reset",
                "connection refused",
                "temporarily unavailable",
                "model not found",
                "unsupported model",
                "service unavailable",
            )
        )
