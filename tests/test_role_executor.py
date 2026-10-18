from __future__ import annotations

import asyncio
import copy
import inspect
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from openjiuwen.core.foundation.llm.call_scope import LlmCallScope
from openjiuwen.core.foundation.llm.schema.message import AssistantMessage, UsageMetadata
from openjiuwen.core.foundation.llm.schema.message_chunk import AssistantMessageChunk

from researchpilot.agents.role_executor import (
    _ACTIVE_ROLE,
    SwarmflowRoleExecutor,
    _account_failure,
    _account_request,
    _account_response,
    _RoleCall,
    _transform_request,
    _validate_payload,
)
from researchpilot.config import DEFAULT_MODEL, Settings
from researchpilot.schemas import RunCreate
from researchpilot.service import ResearchService, RunCancelled, RunControl, ServiceError
from researchpilot.storage import SQLiteStore


def make_executor(
    tmp_path: Path, *, fallback=(), budgets=None, model="research-model", reasoning_effort="xhigh"
):
    settings = Settings(
        project_root=tmp_path,
        data_dir=tmp_path / "data",
        api_base="https://test.invalid/v1",
        api_key="test-role-secret",
        reasoning_effort=reasoning_effort,
        fallback_models=fallback,
    )
    store = SQLiteStore(settings)
    service = ResearchService(settings, store=store, engine=object())
    snapshot = store.create_run(
        RunCreate(topic="Compare reproducible CPU research methods", budgets=budgets or {}),
        requested_model=model,
    )
    assert store.claim_run(snapshot.id)
    control = RunControl(attempt_id=uuid.uuid4().hex)
    workspace = store.run_root(snapshot.id) / "attempts" / control.attempt_id
    workspace.mkdir(parents=True)
    store.begin_execution(snapshot.id, "topic_init", control.attempt_id, workspace)
    executor = SwarmflowRoleExecutor(
        store.get_snapshot(snapshot.id), store, settings, control, service
    )
    return executor


def request(text="Write the complete result.", **extra):
    return {
        "messages": [{"role": "user", "content": text}],
        "max_tokens": 8_192,
        "role": "methodologist",
        **extra,
    }


@pytest.fixture
def provider(monkeypatch):
    """Replace only transport; real Swarmflow/TeamHarness/Model/callbacks run."""
    from openjiuwen.core.foundation.llm import model as model_module

    class Transport:
        def __init__(self):
            self.calls = []
            self.content = "  def measured_result():\n    return 1\n\n"
            self.finish_reason = "stop"
            self.started = asyncio.Event()
            self.cancelled = asyncio.Event()
            self.wait = None
            self.fail_models = set()
            self.echo = False

        async def response(self, kwargs):
            assert "session" not in kwargs, "Framework context must not reach the provider SDK"
            self.calls.append(copy.deepcopy(kwargs))
            self.started.set()
            if kwargs.get("model") in self.fail_models:
                raise RuntimeError("model not found")
            try:
                if self.wait is not None:
                    await self.wait.wait()
                await asyncio.sleep(0)
            except asyncio.CancelledError:
                self.cancelled.set()
                raise
            content = kwargs["messages"][-1]["content"] if self.echo else self.content
            return AssistantMessage(
                content=content,
                finish_reason=self.finish_reason,
                response_model=f"{kwargs['model']}-actual",
                usage_metadata=UsageMetadata(input_tokens=17, output_tokens=23, total_tokens=40),
            )

    transport = Transport()

    class Client:
        async def invoke(self, **kwargs):
            return await transport.response(kwargs)

        async def stream(self, **kwargs):
            response = await transport.response(kwargs)
            yield AssistantMessageChunk(**response.model_dump())

    monkeypatch.setattr(model_module, "create_model_client", lambda **_kwargs: Client())
    return transport


async def test_real_swarmflow_preserves_long_raw_code_and_chat_roles(tmp_path, provider):
    executor = make_executor(tmp_path)
    provider.content = "\n\n```python\n" + "print('完整 evidence')\n" * 4_000 + "```\n\n"
    messages = [
        {"role": "system", "content": "Additional system constraint."},
        {"role": "user", "content": "Evidence:" + "abc " * 5_000},
        {"role": "assistant", "content": "Previous candidate, including its errors."},
        {"role": "user", "content": "Correct it and preserve all evidence."},
    ]
    result = await executor.chat(request(messages=messages, system="You are the code reviewer."))

    assert result["content"] == provider.content
    assert result["model"] == "research-model-actual"
    assert result["prompt_tokens"] == 17
    assert result["completion_tokens"] == 23
    assert result["total_tokens"] == 40
    assert result["finish_reason"] == "stop"
    assert len(provider.calls) == 1
    assert provider.calls[0]["messages"] == [
        {"role": "system", "content": "You are the code reviewer."},
        *messages,
    ]
    assert provider.calls[0]["tools"] is None
    assert "response_format" not in provider.calls[0]
    assert provider.calls[0]["max_tokens"] == 8_192
    snapshot = executor.store.get_snapshot(executor.snapshot.id)
    assert snapshot.usage["calls"] == 1
    assert snapshot.usage["tokens"] == 40
    assert "research-model-actual" in snapshot.actual_models
    kinds = [event.kind for event in executor.store.events_after(snapshot.id)]
    assert "swarmflow_agent_started" in kinds
    assert "swarmflow_agent_completed" in kinds


async def test_json_mode_is_provider_format_and_truncation_is_preserved(tmp_path, provider):
    executor = make_executor(tmp_path)
    provider.content = '{"unfinished": '
    provider.finish_reason = "length"
    result = await executor.chat(request(json_mode=True, temperature=0.25))
    assert result["content"] == provider.content
    assert result["finish_reason"] == "length"
    assert provider.calls[0]["response_format"] == {"type": "json_object"}
    assert provider.calls[0]["temperature"] == 0.25
    assert provider.calls[0]["tools"] is None


@pytest.mark.parametrize("effort", ["xhigh", "high"])
async def test_model_and_reasoning_reach_actual_sdk_boundary(tmp_path, monkeypatch, effort):
    from openai.resources.chat.completions import AsyncCompletions
    from openai.types.chat import ChatCompletion, ChatCompletionChunk

    calls = []
    signature = inspect.signature(AsyncCompletions.create)

    async def create(self, **kwargs):
        signature.bind(self, **kwargs)
        calls.append(kwargs)
        common = {
            "id": "local-sdk-test",
            "created": 0,
            "model": kwargs["model"],
            "usage": {"prompt_tokens": 17, "completion_tokens": 23, "total_tokens": 40},
        }
        if kwargs.get("stream"):

            async def chunks():
                yield ChatCompletionChunk(
                    **common,
                    object="chat.completion.chunk",
                    choices=[{
                        "index": 0, "delta": {"content": "Complete result."},
                        "finish_reason": "stop",
                    }],
                )

            return chunks()
        return ChatCompletion(
            **common,
            object="chat.completion",
            choices=[{
                "index": 0,
                "message": {"role": "assistant", "content": "Complete result."},
                "finish_reason": "stop",
            }],
        )

    monkeypatch.setattr(AsyncCompletions, "create", create)
    executor = make_executor(tmp_path, model=DEFAULT_MODEL, reasoning_effort=effort)
    result = await executor.chat(request())
    assert result["content"] == "Complete result."
    assert len(calls) == 1
    assert calls[0]["model"] == "gpt-5.6-terra"
    assert calls[0]["reasoning_effort"] == effort
    assert "session" not in calls[0]


@contextmanager
def active_scope(executor, payload=None, model="research-model"):
    scope = _RoleCall(executor, _validate_payload(payload or request(), 32_768), model)
    token = _ACTIVE_ROLE.set(scope)
    try:
        yield scope
    finally:
        _ACTIVE_ROLE.reset(token)


async def observed_input(call_id):
    with LlmCallScope(call_id):
        await _transform_request(messages=[{"role": "user", "content": "framework prompt"}])
        await _account_request()


async def observed_response(call_id, tokens=43):
    with LlmCallScope(call_id):
        await _account_response(
            AssistantMessage(
                content="response",
                usage_metadata=UsageMetadata(
                    input_tokens=20,
                    output_tokens=tokens - 20,
                    total_tokens=tokens,
                ),
            )
        )


async def test_every_retry_response_is_billed_once_and_other_contexts_are_ignored(tmp_path):
    executor = make_executor(tmp_path)
    with active_scope(executor) as scope:
        await observed_input("invalid-structured-attempt")
        with LlmCallScope("invalid-structured-attempt"):
            await _account_request()  # same observation, not another provider call
        await observed_response("invalid-structured-attempt", 43)
        await observed_response("invalid-structured-attempt", 43)  # duplicate terminal callback
        await observed_input("repaired-attempt")
        await observed_response("repaired-attempt", 57)
        await observed_response("unowned-call", 1000)
        assert scope.attempts == 2
    await observed_response("repaired-attempt", 57)  # callback outside a request scope
    snapshot = executor.store.get_snapshot(executor.snapshot.id)
    assert snapshot.usage["calls"] == 2
    assert snapshot.usage["tokens"] == 100


@pytest.mark.parametrize(
    ("usage", "measured"),
    [
        (None, None),
        ({}, None),
        ({"total_tokens": "invalid"}, None),
        ({"total_tokens": -1}, None),
        ({"total_tokens": 0.5}, None),
        ({"total_tokens": False}, None),
        ({"input_tokens": 17}, None),
        ({"total_tokens": 0}, 0),
        ({"input_tokens": 17, "output_tokens": 23}, 40),
        ({"total_tokens": 40}, 40),
    ],
)
async def test_response_accounting_distinguishes_unknown_from_measured_zero(
    tmp_path, usage, measured
):
    executor = make_executor(tmp_path)
    with active_scope(executor) as scope:
        await observed_input("usage-response")
        with LlmCallScope("usage-response"):
            await _account_response({"content": "result", "usage": usage})
            await _account_response({"content": "result", "usage": usage})
        assert scope.last_response["usage_known"] is (measured is not None)
        assert isinstance(scope.last_response["total_tokens"], int)
    with executor.store._connection() as connection:
        row = connection.execute(
            "SELECT finished,tokens FROM model_calls WHERE request_id=?", ("usage-response",)
        ).fetchone()
    assert row["finished"] == 1
    assert row["tokens"] == measured
    assert executor.store.get_snapshot(executor.snapshot.id).usage["tokens"] == (measured or 0)


async def test_global_transform_does_not_leak_framework_session_into_unrelated_calls():
    messages = [{"role": "user", "content": "unrelated application call"}]
    args, kwargs = await _transform_request(messages=messages, session=object(), temperature=0.5)
    assert args == ()
    assert kwargs == {"messages": messages, "temperature": 0.5}


async def test_cancelled_and_closed_call_still_accounts_its_late_response_once(tmp_path):
    from openjiuwen.core.runner.callback import AbortError

    executor = make_executor(tmp_path)
    with active_scope(executor) as scope:
        await observed_input("cancelled-request")
        executor.control.request_cancel()
        scope.closed = True
        executor.store.finish_model_call(executor.snapshot.id, "cancelled-request", tokens=None)
        await observed_response("cancelled-request", 70)
        await observed_response("cancelled-request", 70)
        with pytest.raises(AbortError):
            await observed_input("forbidden-new-request")
    snapshot = executor.store.get_snapshot(executor.snapshot.id)
    assert snapshot.usage["calls"] == 1
    assert snapshot.usage["tokens"] == 70


async def test_failed_request_releases_reservation_and_redacts_diagnostic(tmp_path):
    executor = make_executor(tmp_path)
    with active_scope(executor) as scope:
        await observed_input("failed-before-usage")
        with LlmCallScope("failed-before-usage"):
            await _account_failure(error=RuntimeError(f"API failure: {executor.settings.api_key}"))
            await _account_failure(error=RuntimeError("duplicate"))
        assert scope.failures["failed-before-usage"] == "API failure: [redacted]"
        with executor.store._connection() as connection:
            row = connection.execute(
                "SELECT finished,tokens FROM model_calls WHERE request_id=?",
                ("failed-before-usage",),
            ).fetchone()
        assert row["finished"] == 1
        assert row["tokens"] is None
        await observed_response("failed-before-usage", 45)
    snapshot = executor.store.get_snapshot(executor.snapshot.id)
    assert snapshot.usage["calls"] == 1
    assert snapshot.usage["tokens"] == 45
    events = [
        item
        for item in executor.store.events_after(snapshot.id)
        if item.kind == "model_request_failed"
    ]
    assert len(events) == 1
    assert executor.settings.api_key not in str(events[0].payload)


async def test_cancellation_stops_actual_framework_provider_work(tmp_path, provider):
    executor = make_executor(tmp_path)
    provider.wait = asyncio.Event()
    pending = asyncio.create_task(executor.chat(request()))
    await asyncio.wait_for(provider.started.wait(), 15)
    executor.control.request_cancel()
    with pytest.raises(RunCancelled):
        await asyncio.wait_for(pending, 8)
    await asyncio.wait_for(provider.cancelled.wait(), 1)
    assert len(provider.calls) == 1
    assert executor.store.get_snapshot(executor.snapshot.id).usage["calls"] == 1
    assert executor.control.abort_signal is None
    assert not [
        task
        for task in asyncio.all_tasks()
        if not task.done() and task.get_coro().__qualname__ == "run_swarmflow"
    ]


async def test_deadline_is_bounded_and_does_not_report_success(tmp_path, provider):
    executor = make_executor(tmp_path)
    executor.timeout = 0.4
    provider.wait = asyncio.Event()
    with pytest.raises(ServiceError) as caught:
        await asyncio.wait_for(executor.chat(request()), 8)
    assert caught.value.code in {"model_timeout", "model_role_failed"}
    assert executor.control.abort_signal is None
    assert not [
        task
        for task in asyncio.all_tasks()
        if not task.done() and task.get_coro().__qualname__ == "run_swarmflow"
    ]


async def test_concurrent_runs_keep_distinct_messages_and_exact_usage(tmp_path, provider):
    first = make_executor(tmp_path / "one")
    second = make_executor(tmp_path / "two")
    provider.echo = True
    results = await asyncio.gather(
        first.chat(request("first input")), second.chat(request("second input"))
    )
    assert [item["content"] for item in results] == ["first input", "second input"]
    for executor in (first, second):
        snapshot = executor.store.get_snapshot(executor.snapshot.id)
        assert snapshot.usage["calls"] == 1
        assert snapshot.usage["tokens"] == 40


async def test_latest_durable_call_budget_blocks_concurrent_calls(tmp_path, provider):
    executor = make_executor(tmp_path, budgets={"max_calls": 4})
    executor.service.update_usage(executor.snapshot.id, calls=3)
    another = SwarmflowRoleExecutor(
        executor.snapshot, executor.store, executor.settings, executor.control, executor.service
    )
    results = await asyncio.gather(
        executor.chat(request()), another.chat(request()), return_exceptions=True
    )
    assert sum(isinstance(item, dict) for item in results) == 1
    error = next(item for item in results if isinstance(item, BaseException))
    assert isinstance(error, ServiceError)
    assert error.code == "call_budget_exhausted"
    assert len(provider.calls) == 1
    assert executor.store.get_snapshot(executor.snapshot.id).usage["calls"] == 4


async def test_inadequate_context_budget_never_truncates_or_calls_provider(tmp_path, provider):
    executor = make_executor(tmp_path, budgets={"max_tokens": 4_000})
    with pytest.raises(ServiceError) as caught:
        await executor.chat(request("complete evidence " * 1000))
    assert caught.value.code == "token_budget_exhausted"
    assert provider.calls == []
    assert executor.store.get_snapshot(executor.snapshot.id).usage["calls"] == 0


async def test_model_fallback_reports_actual_selection_and_counts_failures(tmp_path, provider):
    executor = make_executor(tmp_path, fallback=("fallback-model",))
    provider.fail_models.add("research-model")
    result = await executor.chat(request())
    assert result["model"] == "fallback-model-actual"
    models = [item["model"] for item in provider.calls]
    assert 1 <= models.count("research-model") <= 3
    assert models[-1] == "fallback-model"
    snapshot = executor.store.get_snapshot(executor.snapshot.id)
    assert snapshot.usage["calls"] == len(models)
    assert snapshot.usage["tokens"] == 40
    fallback = [
        event
        for event in executor.store.events_after(snapshot.id)
        if event.kind == "model_fallback"
    ]
    assert len(fallback) == 1
    assert fallback[0].payload["next_model"] == "fallback-model"


async def test_revision_change_fences_inflight_result(tmp_path, provider):
    executor = make_executor(tmp_path)
    provider.wait = asyncio.Event()
    pending = asyncio.create_task(executor.chat(request()))
    await asyncio.wait_for(provider.started.wait(), 15)
    executor.store.update_run(executor.snapshot.id, active_revision=2)
    with pytest.raises(ServiceError) as caught:
        await asyncio.wait_for(pending, 8)
    assert caught.value.code == "stale_model_request"
    assert executor.store.get_snapshot(executor.snapshot.id).usage["calls"] == 1


@pytest.mark.parametrize(
    "change",
    [
        {"messages": []},
        {"messages": [{"role": "tool", "content": "do it"}]},
        {"max_tokens": True},
        {"max_tokens": 32_769},
        {"temperature": float("nan")},
        {"system": {"instructions": "wrong type"}},
    ],
)
async def test_invalid_role_protocol_is_rejected_before_framework(tmp_path, provider, change):
    executor = make_executor(tmp_path)
    with pytest.raises(ServiceError) as caught:
        await executor.chat(request(**change))
    assert caught.value.code == "invalid_model_request"
    assert provider.calls == []
