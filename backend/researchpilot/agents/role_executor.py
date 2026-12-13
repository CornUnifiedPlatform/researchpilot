"""Lossless ResearchClaw role calls through official openJiuwen Swarmflow.

The framework owns the worker, model client, request and response lifecycle. Its
public input-transform extension preserves the upstream chat protocol, because
Swarmflow's single-shot worker interface otherwise flattens it into one prompt.
No provider client is created or called outside the framework.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import math
import uuid
import weakref
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from typing import Any

from ..config import Settings
from ..schemas import RunSnapshot
from ..service import RunCancelled, RunControl, RunPaused, ServiceError
from ..storage import SQLiteStore
from .runtime import SwarmflowResearchEngine, _restricted_agent_spec

logger = logging.getLogger(__name__)
_ACTIVE_ROLE: ContextVar[_RoleCall | None] = ContextVar("researchpilot_role", default=None)
_INSTALLED: weakref.WeakSet[Any] = weakref.WeakSet()
_RUN_LOCKS: weakref.WeakValueDictionary[tuple[str, str], asyncio.Lock] = (
    weakref.WeakValueDictionary()
)


def _field(source: Any, name: str, default: Any = None) -> Any:
    return source.get(name, default) if isinstance(source, dict) else getattr(source, name, default)


def _token_number(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _response_facts(response: Any, model: str) -> dict[str, Any]:
    usage = _field(response, "usage_metadata") or _field(response, "usage") or {}
    prompt = _token_number(_field(usage, "input_tokens", _field(usage, "prompt_tokens")))
    completion = _token_number(_field(usage, "output_tokens", _field(usage, "completion_tokens")))
    total = _token_number(_field(usage, "total_tokens"))
    if prompt is not None and completion is not None:
        total = max(total or 0, prompt + completion)
    return {
        "content": _field(response, "content", ""),
        "model": _field(response, "response_model") or _field(usage, "model_name") or model,
        "prompt_tokens": prompt or 0,
        "completion_tokens": completion or 0,
        "total_tokens": total or 0,
        # Keep the upstream numeric port compatible without treating unknown
        # provider usage as measured zero in the durable budget ledger.
        "usage_known": total is not None,
        "finish_reason": _field(response, "finish_reason") or "unknown",
    }


def _validate_payload(payload: dict[str, Any], ceiling: int) -> dict[str, Any]:
    def invalid(message: str) -> None:
        raise ServiceError("invalid_model_request", message, 422)

    if not isinstance(payload, dict):
        invalid("A role request must be an object.")
    source_messages = payload.get("messages")
    if not isinstance(source_messages, list) or not source_messages:
        invalid("A role request needs a nonempty messages list.")
    messages: list[dict[str, str]] = []
    system = payload.get("system")
    if system is not None:
        if not isinstance(system, str):
            invalid("system must be text.")
        if system:
            messages.append({"role": "system", "content": system})
    for item in source_messages:
        if (
            not isinstance(item, dict)
            or item.get("role") not in {"system", "developer", "user", "assistant"}
            or not isinstance(item.get("content"), str)
        ):
            invalid("Messages require a supported role and unmodified text content.")
        messages.append({"role": item["role"], "content": item["content"]})
    maximum = payload.get("max_tokens", min(8_192, ceiling))
    if isinstance(maximum, bool) or not isinstance(maximum, int) or maximum < 1:
        invalid("max_tokens must be a positive integer.")
    if maximum > ceiling:
        invalid(f"max_tokens exceeds the configured output limit ({ceiling}).")
    role = payload.get("role", "researcher")
    if not isinstance(role, str) or not role.strip() or len(role) > 120:
        invalid("role must be a nonempty label of at most 120 characters.")
    json_mode = payload.get("json_mode", False)
    if not isinstance(json_mode, bool):
        invalid("json_mode must be boolean.")
    temperature = payload.get("temperature")
    if temperature is not None and (
        isinstance(temperature, bool)
        or not isinstance(temperature, (float, int))
        or not math.isfinite(temperature)
        or not 0 <= temperature <= 2
    ):
        invalid("temperature must be finite and between 0 and 2.")
    return {
        **payload,
        "messages": messages,
        "role": role,
        "max_tokens": maximum,
        "json_mode": json_mode,
        "temperature": temperature,
    }


@dataclass
class _RoleCall:
    executor: SwarmflowRoleExecutor
    payload: dict[str, Any]
    model: str
    timeout_seconds: float
    started_at: float
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    requests: dict[str, int] = field(default_factory=dict)
    responses: dict[str, dict[str, Any]] = field(default_factory=dict)
    failures: dict[str, str] = field(default_factory=dict)
    last_response: dict[str, Any] | None = None
    error: BaseException | None = None
    closed: bool = False
    attempts: int = 0
    timeout_error: ServiceError | None = None

    @property
    def remaining_seconds(self) -> float:
        return max(0, self.timeout_seconds - (monotonic() - self.started_at))

    def fail(self, exc: BaseException) -> None:
        from openjiuwen.core.runner.callback import AbortError

        self.error = exc
        raise AbortError("Research model request stopped.", cause=exc)

    def check(self) -> RunSnapshot:
        try:
            if self.closed:
                raise ServiceError("stale_model_request", "This role call has ended.", 409, True)
            current = self.executor._check_current()
            if self.error is not None:
                self.fail(self.error)
            return current
        except (RunCancelled, RunPaused, ServiceError) as exc:
            self.fail(exc)
        raise AssertionError("unreachable")


def _call_id(scope: _RoleCall) -> str:
    from openjiuwen.core.foundation.llm.call_scope import get_current_llm_call_id

    call_id = get_current_llm_call_id()
    if not call_id:
        scope.fail(
            ServiceError("missing_model_call_id", "Framework request identity missing.", 500)
        )
    return call_id


async def _transform_request(*args: Any, session: Any = None, **kwargs: Any) -> tuple[tuple, dict]:
    # The callback framework injects its Session into any **kwargs handler.
    # Consume it explicitly: it is internal context, not a provider parameter.
    scope = _ACTIVE_ROLE.get()
    if scope is None:
        return args, kwargs
    current = scope.check()
    remaining_seconds = scope.remaining_seconds
    if remaining_seconds <= 0:
        scope.fail(scope.executor._timeout_error(scope, origin="request_deadline"))
    # A conservative byte bound for text tokenization plus chat framing avoids
    # chopping evidence to fit the remaining budget. It is a reservation, never
    # recorded as measured token usage.
    input_bound = (
        sum(len(message["content"].encode("utf-8")) + 64 for message in scope.payload["messages"])
        + 2_048
    )
    remaining = current.budgets.max_tokens - int(current.usage.get("tokens", 0))
    maximum = min(scope.payload["max_tokens"], remaining - input_bound)
    if maximum < 1:
        scope.fail(
            ServiceError(
                "token_budget_exhausted",
                "Remaining tokens cannot accommodate the complete context.",
                429,
                True,
            )
        )
    # All supported Model calls pass kwargs; preserving positional self (if a
    # future version introduces one) is harmless. The integration test exercises
    # the real installed Model/TeamHarness path, not a replacement backend.
    transformed = dict(kwargs)
    transformed.update(
        messages=copy.deepcopy(scope.payload["messages"]),
        tools=None,
        max_tokens=maximum,
        model=scope.model,
        temperature=scope.payload["temperature"],
        timeout=remaining_seconds,
    )
    transformed.pop("tool_choice", None)
    if scope.payload["json_mode"]:
        transformed["response_format"] = {"type": "json_object"}
    else:
        transformed.pop("response_format", None)
    scope.requests.setdefault(_call_id(scope), input_bound + maximum)
    return args, transformed


async def _account_request(*_args: Any, **_kwargs: Any) -> None:
    scope = _ACTIVE_ROLE.get()
    if scope is None:
        return
    scope.check()
    call_id = _call_id(scope)
    # The durable unique request ID is the final duplicate guard; this also
    # prevents duplicate input observations consuming the candidate retry count.
    marker = f"billed:{call_id}"
    if marker in scope.requests:
        return
    if scope.attempts >= scope.executor.max_attempts:
        detail = next(reversed(scope.failures.values()), "No successful provider response.")
        scope.fail(
            ServiceError("model_attempt_limit", f"Model attempt limit reached: {detail}", 502, True)
        )
    if call_id not in scope.requests:
        scope.fail(
            ServiceError("model_transform_missing", "Role input transform was not run.", 500)
        )
    try:
        scope.executor.store.reserve_model_call(
            scope.executor.snapshot.id,
            request_id=call_id,
            revision=scope.executor.snapshot.active_revision,
            attempt_id=scope.executor.attempt_id,
            stage=scope.executor.stage,
            model=scope.model,
            reserved_tokens=scope.requests[call_id],
        )
    except Exception as exc:
        code = getattr(exc, "code", None)
        if code:
            status = 429 if code in {"call_budget_exhausted", "token_budget_exhausted"} else 409
            scope.fail(ServiceError(code, str(exc), status, True))
        scope.fail(exc)
    scope.requests[marker] = scope.requests[call_id]
    scope.attempts += 1


async def _account_response(result: Any = None, **_kwargs: Any) -> None:
    scope = _ACTIVE_ROLE.get()
    if scope is None:
        return
    call_id = _call_id(scope)
    if f"billed:{call_id}" not in scope.requests or call_id in scope.responses:
        return
    # Responses remain billable after cancellation/revision; they cannot mutate
    # scientific state or be returned as a current result.
    try:
        facts = _response_facts(result, scope.model)
        scope.executor.store.finish_model_call(
            scope.executor.snapshot.id,
            call_id,
            tokens=facts["total_tokens"] if facts["usage_known"] else None,
            model=facts["model"],
        )
        scope.responses[call_id] = facts
        scope.last_response = facts
    except Exception as exc:
        scope.fail(exc)


async def _account_failure(
    error: Any = None, error_message: str | None = None, **_kwargs: Any
) -> None:
    scope = _ACTIVE_ROLE.get()
    if scope is None:
        return
    call_id = _call_id(scope)
    if f"billed:{call_id}" not in scope.requests or call_id in scope.failures:
        return
    detail = scope.executor._safe_error(RuntimeError(error_message or str(error)))
    try:
        scope.executor.store.finish_model_call(scope.executor.snapshot.id, call_id, tokens=None)
        scope.failures[call_id] = detail
        if any(marker in detail.lower() for marker in (
            "exceeds the context window", "context_length_exceeded",
            "maximum context length", "string too long",
        )):
            scope.error = ServiceError(
                "model_context_exceeded",
                "提交给模型的单次输入超过了供应商容量，需要拆分证据后重试。"
                "这与任务的累计预算和等待时间无关。供应商信息：" + detail,
                502, True,
            )
        elif scope.executor._is_timeout(error) or scope.executor._is_timeout(error_message):
            scope.error = scope.executor._timeout_error(scope, origin="model_transport")
        scope.executor._event(
            "model_request_failed",
            {
                "request_id": call_id,
                "model": scope.model,
                "reason": detail,
            },
        )
    except Exception as exc:
        scope.fail(exc)


def _install_callbacks(framework: Any) -> None:
    """One dispatcher per framework: overlapping calls must not overwrite inputs.

    openJiuwen transform callbacks return the *last* transform result, rather
    than chaining. Registering a no-op transformer per request would undo the
    active call's transform when a second run starts. ContextVars route this
    single dispatcher and also keep late response accounting attributable.
    """
    if framework in _INSTALLED:
        return
    from openjiuwen.core.runner.callback import LLMCallEvents

    for event in (LLMCallEvents.LLM_INVOKE_INPUT, LLMCallEvents.LLM_STREAM_INPUT):
        framework.register_sync(
            event,
            _transform_request,
            callback_type="transform",
            namespace="researchpilot.roles.transform",
            priority=-10_000,
        )
        framework.register_sync(
            event, _account_request, namespace="researchpilot.roles.requests", priority=10_000
        )
    for event in (LLMCallEvents.LLM_INVOKE_OUTPUT, LLMCallEvents.LLM_STREAM_COMPLETED):
        framework.register_sync(
            event, _account_response, namespace="researchpilot.roles.responses", priority=10_000
        )
    framework.register_sync(
        LLMCallEvents.LLM_CALL_ERROR,
        _account_failure,
        namespace="researchpilot.roles.failures",
        priority=10_000,
    )
    _INSTALLED.add(framework)


class SwarmflowRoleExecutor:
    def __init__(
        self,
        snapshot: RunSnapshot,
        store: SQLiteStore,
        settings: Settings,
        control: RunControl,
        service: Any,
    ) -> None:
        self.snapshot, self.store, self.settings = snapshot, store, settings
        self.control, self.service = control, service
        self.attempt_id = control.attempt_id
        self.stage = snapshot.current_stage or "topic_init"
        self.execution_id = next(
            (item.execution_id for item in snapshot.stages if item.key == self.stage), None
        )
        self.output_ceiling = int(getattr(settings, "model_max_output_tokens", 32_768))
        self.max_attempts = int(getattr(settings, "model_attempts_per_candidate", 3))

    def _check_current(self) -> RunSnapshot:
        current = self.store.get_snapshot(self.snapshot.id)
        row = self.store.get_row(current.id)
        intent = row["control_intent"] if row and "control_intent" in row.keys() else None
        if self.control.cancel_requested or intent == "cancel" or current.status == "cancelled":
            raise RunCancelled()
        if (
            self.control.pause_requested
            or intent == "pause"
            or current.status in {"paused", "pausing"}
        ):
            raise RunPaused()
        if self.control.attempt_id != self.attempt_id or (
            current.active_revision != self.snapshot.active_revision
        ):
            raise ServiceError(
                "stale_model_request", "Research inputs changed during this call.", 409, True
            )
        stage = next((item for item in current.stages if item.key == self.stage), None)
        if self.execution_id and (stage is None or stage.execution_id != self.execution_id):
            raise ServiceError(
                "stale_model_request", "Stage execution has been superseded.", 409, True
            )
        if current.status in {"completed", "failed", "waiting_for_user"}:
            raise ServiceError(
                "stale_model_request", "The run is not executing model work.", 409, True
            )
        return current

    def _event(self, kind: str, payload: dict[str, Any]) -> None:
        self.service.add_engine_event(
            self.snapshot.id,
            kind,
            payload,
            stage=self.stage,
            revision=self.snapshot.active_revision,
            attempt_id=self.attempt_id,
        )

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        payload = _validate_payload(payload, self.output_ceiling)
        if not self.settings.provider_configured:
            raise ServiceError(
                "provider_not_configured", "Configure the research model provider.", 503, True
            )
        configured = list(
            dict.fromkeys(
                filter(None, [self.snapshot.requested_model, *self.settings.fallback_models])
            )
        )
        selected = payload.get("model") or self.snapshot.requested_model
        if selected not in configured:
            raise ServiceError(
                "model_not_allowed", "Requested model is not configured for this run.", 422
            )
        candidates = [selected, *(name for name in configured if name != selected)]
        key = (str(self.store.database.resolve()), self.snapshot.id)
        lock = _RUN_LOCKS.setdefault(key, asyncio.Lock())
        async with lock:
            current = self._check_current()
            timeout_seconds = current.budgets.model_timeout_seconds
            started_at = monotonic()
            for index, model in enumerate(candidates):
                try:
                    return await self._candidate(
                        payload, model, timeout_seconds=timeout_seconds, started_at=started_at
                    )
                except (RunPaused, RunCancelled, asyncio.CancelledError):
                    raise
                except Exception as exc:
                    self._check_current()
                    retryable = getattr(exc, "code", None) in {
                        "model_attempt_limit",
                        "model_timeout",
                    } or SwarmflowResearchEngine._is_retryable_model_error(exc)
                    if (
                        (
                            isinstance(exc, ServiceError)
                            and exc.code
                            in {
                                "call_budget_exhausted",
                                "token_budget_exhausted",
                                "stale_model_request",
                                "model_context_exceeded",
                            }
                        )
                        or not retryable
                        or monotonic() - started_at >= timeout_seconds
                        or index == len(candidates) - 1
                    ):
                        raise
                    self._event(
                        "model_fallback",
                        {
                            "failed_model": model,
                            "next_model": candidates[index + 1],
                            "reason": self._safe_error(exc),
                        },
                    )
        raise ServiceError(
            "model_unavailable", "No configured model could execute this role.", 503, True
        )

    def _safe_error(self, exc: BaseException) -> str:
        text = str(exc)
        if self.settings.api_key:
            text = text.replace(self.settings.api_key, "[redacted]")
        return SwarmflowResearchEngine._safe_detail(RuntimeError(text))

    @staticmethod
    def _is_timeout(error: Any) -> bool:
        if isinstance(error, TimeoutError) or type(error).__name__ in {
            "APITimeoutError",
            "ReadTimeout",
            "WriteTimeout",
            "ConnectTimeout",
            "PoolTimeout",
        }:
            return True
        message = str(error).lower()
        return any(
            marker in message
            for marker in (
                "timed out",
                "deadline exceeded",
                "llm stream timeout",
                "stream frame timeout",
            )
        )

    def _timeout_error(self, scope: _RoleCall, *, origin: str) -> ServiceError:
        if scope.timeout_error is not None:
            return scope.timeout_error
        elapsed = round(max(0, monotonic() - scope.started_at), 1)
        limit = scope.timeout_seconds
        local_deadline = elapsed >= limit or origin in {"role_deadline", "request_deadline"}
        # Run language selects the paper language; the application UI is Chinese.
        message = f"模型等待超时：已等待 {elapsed:g} 秒，上限为 {limit:g} 秒。" + (
            "请在“设置”中提高“模型等待上限（分钟）”，保存后继续任务。"
            if local_deadline
            else "模型服务或连接提前超时，尚未用完本地等待上限。请检查模型服务及网络后继续任务。"
        )
        scope.timeout_error = ServiceError("model_timeout", message, 504, True)
        self._event(
            "model_timeout",
            {
                "role_request_id": scope.request_id,
                "role": scope.payload["role"],
                "model": scope.model,
                "timeout_seconds": limit,
                "elapsed_seconds": elapsed,
                "origin": origin,
                "local_deadline_reached": local_deadline,
                "provider_requests": scope.attempts,
            },
        )
        return scope.timeout_error

    async def _candidate(
        self, payload: dict[str, Any], model: str, *, timeout_seconds: float, started_at: float
    ) -> dict[str, Any]:
        from openjiuwen.agent_teams import InProcessMessager
        from openjiuwen.agent_teams.paths import configure_openjiuwen_home
        from openjiuwen.agent_teams.workflow import WorkflowObserver, run_swarmflow
        from openjiuwen.agent_teams.workflow.engine.budget import BudgetLedger
        from openjiuwen.agent_teams.workflow.engine.runtime import AbortSignal
        from openjiuwen.core.foundation.llm import ModelClientConfig, ModelRequestConfig
        from openjiuwen.core.runner import Runner
        from openjiuwen.harness.schema.build_context import BuildContext
        from openjiuwen.harness.schema.deep_agent_spec import DeepAgentSpec, TeamModelConfig

        current = self._check_current()
        _install_callbacks(Runner.callback_framework)
        configure_openjiuwen_home(self.store.data_dir / "openjiuwen")
        scope = _RoleCall(self, payload, model, timeout_seconds, started_at)
        remaining_seconds = scope.remaining_seconds
        if remaining_seconds <= 0:
            raise self._timeout_error(scope, origin="role_deadline")
        abort = AbortSignal()
        self.control.abort_signal = abort
        model_spec = TeamModelConfig(
            model_client_config=ModelClientConfig(
                client_provider="OpenAI",
                api_key=self.settings.api_key,
                api_base=self.settings.api_base,
                timeout=remaining_seconds,
                max_retries=0,
                stream_first_chunk_timeout=remaining_seconds,
                stream_idle_timeout=remaining_seconds,
                verify_ssl=True,
            ),
            model_request_config=ModelRequestConfig(
                model_name=model,
                max_tokens=payload["max_tokens"],
                reasoning_effort=self.settings.reasoning_effort,
            ),
        )
        worker_spec = _restricted_agent_spec(DeepAgentSpec, model_spec, tools=[], max_iterations=1)
        worker_spec = worker_spec.model_copy(
            update={
                "enable_task_loop": False,
                "enable_task_planning": False,
                "completion_timeout": remaining_seconds,
            }
        )
        runtime_id = f"{self.snapshot.id}-r{self.snapshot.active_revision}-{scope.request_id}"
        diagnostics: list[str] = []

        def diagnostic(message: str) -> None:
            if "failed" in message.lower():
                diagnostics.append(self._safe_error(RuntimeError(message)))
                del diagnostics[:-8]

        def on_event(event: Any) -> None:
            fields = {
                name: getattr(event, name)
                for name in ("phase", "label", "model", "tokens", "outcome")
                if getattr(event, name, None) is not None
            }
            fields["role_request_id"] = scope.request_id
            try:
                self._event(f"swarmflow_{event.kind}", fields)
            except Exception:
                logger.debug("Cannot persist framework progress", exc_info=True)

        async def watch_current() -> None:
            while True:
                await asyncio.sleep(0.1)
                self._check_current()
                if scope.error is not None:
                    raise scope.error
                if scope.remaining_seconds <= 0:
                    raise self._timeout_error(scope, origin="role_deadline")

        built_model = model_spec.build()
        self._event(
            "model_role_started",
            {
                "role_request_id": scope.request_id,
                "role": payload["role"],
                "model": model,
                "timeout_seconds": timeout_seconds,
            },
        )
        token = _ACTIVE_ROLE.set(scope)
        task = asyncio.create_task(
            run_swarmflow(
                str(Path(__file__).with_name("swarmflow_workflow.py")),
                model=built_model,
                observer=WorkflowObserver(on_event=on_event),
                args={
                    "task": "role",
                    "phase": self.stage,
                    "label": payload["role"],
                    "prompt": json.dumps(payload["messages"], ensure_ascii=False),
                },
                team_name="researchpilot",
                language="cn" if self.snapshot.language == "zh" else "en",
                worker_base_spec=worker_spec,
                human_base_spec=worker_spec,
                build_context=BuildContext(
                    language="cn" if self.snapshot.language == "zh" else "en"
                ),
                messager=InProcessMessager(),
                session_id=f"researchpilot-{self.snapshot.id}",
                run_id=runtime_id,
                abort_event=abort,
                log_sink=diagnostic,
                budget=BudgetLedger(
                    total=current.budgets.max_tokens - int(current.usage.get("tokens", 0))
                ),
            )
        )
        watcher = asyncio.create_task(watch_current())
        try:
            done, _ = await asyncio.wait(
                {task, watcher},
                timeout=scope.remaining_seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if watcher in done:
                await watcher
            if task not in done:
                raise self._timeout_error(scope, origin="role_deadline")
            result = await task
            if scope.error:
                raise scope.error
            self._check_current()
            if scope.remaining_seconds <= 0:
                raise self._timeout_error(scope, origin="role_deadline")
            if result is None or scope.last_response is None:
                detail = diagnostics[-1] if diagnostics else "No model response was produced."
                raise ServiceError("model_role_failed", detail, 502, True)
            if not isinstance(scope.last_response["content"], str):
                raise ServiceError(
                    "invalid_model_response", "The role returned non-text content.", 502, True
                )
            # Return the exact response; framework presentation helpers may strip
            # whitespace or summarize text, and are not the scientific payload.
            return scope.last_response
        except BaseException as exc:
            abort.set("stop")
            if isinstance(exc, (RunCancelled, RunPaused, asyncio.CancelledError)):
                raise
            if scope.error is not None:
                raise scope.error from exc
            if self._is_timeout(exc):
                self._check_current()
                raise self._timeout_error(scope, origin="framework") from exc
            raise
        finally:
            scope.closed = True
            for pending in (task, watcher):
                if not pending.done():
                    pending.cancel()
            done, pending = await asyncio.wait({task, watcher}, timeout=5)
            if pending:
                # Swarmflow may uncancel itself to seal its journal. The
                # application ledger already owns recovery, so interrupt slow
                # best-effort journal I/O too rather than leak a background run.
                for straggler in pending:
                    straggler.cancel()
                newly_done, pending = await asyncio.wait(pending, timeout=1)
                done |= newly_done
            for finished in done:
                if not finished.cancelled():
                    finished.exception()
            for straggler in pending:
                # A noncooperative framework task is fenced by scope.closed;
                # no later provider request can pass the input callback.
                straggler.add_done_callback(
                    lambda finished: None if finished.cancelled() else finished.exception()
                )
            for key in scope.requests:
                if key.startswith("billed:") and key[7:] not in scope.responses:
                    self.store.finish_model_call(self.snapshot.id, key[7:], tokens=None)
            _ACTIVE_ROLE.reset(token)
            if self.control.abort_signal is abort:
                self.control.abort_signal = None
