# Research: openJiuwen Swarmflow integration

- Query: Verify the published openJiuwen Swarmflow API and the minimal worker/model construction for ResearchPilot; identify useful workflow, human-intervention, observer, and dependency boundaries.
- Scope: mixed (task artifacts, unpacked release wheels, installed preflight environment, official package metadata)
- Date: 2026-10-17

## Findings

- The inspected release is `openjiuwen==0.1.19`, with Python `>=3.11,<3.14` and Apache-2.0 license. Its wheel metadata links the official documentation and GitCode repository. `workswarm==0.2.7` pins this exact openJiuwen release and declares Apache-2.0, but its wheel also requires many unrelated channel, vector-store, model-provider, and web-runtime packages; use openJiuwen directly for a focused Swarmflow integration rather than installing WorkSwarm wholesale. (Release metadata: `openjiuwen-0.1.19.dist-info/METADATA:1-20`; WorkSwarm: `workswarm-0.2.7.dist-info/METADATA:1-62`.)

- The public imports are `from openjiuwen.agent_teams.workflow import WorkflowObserver, run_swarmflow` and `from openjiuwen.harness.schema.deep_agent_spec import DeepAgentSpec, TeamModelConfig`. `ModelClientConfig` and `ModelRequestConfig` are exported from `openjiuwen.core.foundation.llm`. This was instantiated successfully in `/tmp/researchpilot-preflight312` with placeholder credentials and no network request.

  ```python
  from openjiuwen.agent_teams.workflow import WorkflowObserver, run_swarmflow
  from openjiuwen.harness.schema.deep_agent_spec import DeepAgentSpec, TeamModelConfig
  from openjiuwen.core.foundation.llm import ModelClientConfig, ModelRequestConfig

  model_spec = TeamModelConfig(
      model_client_config=ModelClientConfig(
          client_provider="OpenAI", api_key=api_key, api_base=api_base,
      ),
      model_request_config=ModelRequestConfig(model_name=model_name),
  )
  worker_spec = DeepAgentSpec(model=model_spec, tools=[])
  observer = WorkflowObserver()
  result = await run_swarmflow(
      script_path, model=model_spec.build(), observer=observer,
      worker_base_spec=worker_spec, args={"topic": topic},
      team_name="researchpilot", language="cn",
  )
  ```

  The Python script at `script_path` needs a literal `META` containing `name` and `description`, followed by `async def run(args)`; a minimal body can call `phase("Smoke")` and `return await agent("...", label="smoke")`. The release's Chinese workflow guide documents this shape (`agent_teams/tools/locales/descs/cn/workflow/swarmflow.md:49-74`). The call signature and required arguments are in `agent_teams/workflow/runner.py:228-249`. Although `worker_base_spec` is optional in the function signature, the real backend raises if it is omitted (`agent_teams/workflow/backends/team_worker_backend.py:96-102,379-380`). The worker inherits its model from `worker_base_spec.model` when no model resolver is supplied (`team_worker_backend.py:324-337`; `_member_spec.py:45-55`), so `model=model_spec.build()` satisfies the runner's legacy model parameter while the serializable model config in the spec configures the actual worker.

- `DeepAgentSpec.tools` accepts `ToolCard` or `BuiltinToolSpec`; it also has an MCP config field (`harness/schema/deep_agent_spec.py:433-455`). ResearchPilot can attach a narrow, typed local CPU experiment tool to the worker spec and keep experiment configuration, outputs, and provenance under its own run store.

- Workflow phases and primitives cover sequential stages, parallel workers, pipelines, structured outputs, and review calls. `preprocess_swarmflow()` runs against a deterministic mock backend to produce an offline preview (`workflow/runner.py:357-375`). This is a suitable agent orchestration layer for a bounded research pipeline, while ResearchPilot should own its domain run state, artifact versions, stage boundaries, and recovery policy.

- `human()` and `human_session()` are implemented HITL primitives. The runner requires `human_base_spec`, a message bus (`messager`), and `session_id` for live human replies; it emits pending/replied events through the observer (`workflow/runner.py:264-280,298-318`; `workflow/engine/facade.py:164-204`). For ResearchPilot, the UI must deliver a user's typed response through the configured message route and persist the response with the run. Merely exposing a pause button would not implement this contract.

- `WorkflowObserver` stores events, builds a live/final `WorkflowRun`, and can call an event callback (`workflow/observer.py:27-51`). Its `to_frontend()` currently only serializes the run; the source explicitly says transport is stubbed (`observer.py:53-60`). ResearchPilot therefore needs its own event persistence and UI transport.

- The framework exposes `init_model(provider, model_name, api_key, api_base, ...)` (`core/foundation/llm/model.py:578-624`) and the config objects accept the endpoint/model values shown above (`harness/schema/deep_agent_spec.py:121-138`; test construction at `tests/unit_tests/agent_teams/workflow/test_intent_classify.py:84-100`). This establishes configuration support, not compatibility with every OpenAI-compatible endpoint; verify a real `agent()` call, tool use, and structured output against the chosen API model before fixing the runtime contract.

## Files found

- `.trellis/tasks/10-17-researchpilot/design.md` — proposed boundaries, local artifacts, intervention semantics, and CPU experiment topic; now selects the verified published Swarmflow path.
- `/tmp/researchpilot-upstream/openjiuwen-0.1.19-wheel/openjiuwen/agent_teams/workflow/runner.py` — Swarmflow run/preprocess entrypoints and runtime wiring.
- `/tmp/researchpilot-upstream/openjiuwen-0.1.19-wheel/openjiuwen/agent_teams/workflow/observer.py` — event accumulation and frontend serialization stub.
- `/tmp/researchpilot-upstream/openjiuwen-0.1.19-wheel/openjiuwen/agent_teams/workflow/backends/team_worker_backend.py` — worker spec requirement, model inheritance, human message integration.
- `/tmp/researchpilot-upstream/openjiuwen-0.1.19-wheel/openjiuwen/harness/schema/deep_agent_spec.py` — serializable model, tool, MCP, and worker-spec fields.
- `/tmp/researchpilot-upstream/openjiuwen-0.1.19-wheel/openjiuwen/agent_teams/tools/locales/descs/cn/workflow/swarmflow.md` — release guide for Swarmflow script shape and primitives.
- `.trellis/spec/backend/index.md`, `.trellis/spec/frontend/index.md` — generic placeholder indexes; no ResearchPilot-specific app conventions are defined yet.

## External references

- openJiuwen 0.1.19 package metadata: https://pypi.org/project/openjiuwen/0.1.19/
- openJiuwen documentation: https://openjiuwen.com/docs-page
- Official agent-core repository: https://gitcode.com/openJiuwen/agent-core.git
- WorkSwarm 0.2.7 package metadata: https://pypi.org/project/workswarm/0.2.7/

## Related specs

- `.trellis/spec/backend/index.md` and `.trellis/spec/frontend/index.md` are generic placeholders; no layer-specific app patterns can yet be inferred.
- `.trellis/tasks/10-17-researchpilot/design.md` selects `openjiuwen==0.1.19` Swarmflow as the orchestration path, with ResearchPilot owning persistence and UI event delivery.

## Caveats / Not Found

- This research did not issue a live model request. Only imports and model/spec construction were checked in the installed 0.1.19 preflight environment; parent session owns live API testing.
- `/models` availability or successful basic text completion does not establish that tool calls, structured output, event delivery, or human reply routing work against the selected model endpoint.
- Do not use development-branch capabilities or WorkSwarm's higher-level Process SDK as evidence for the published 0.1.19 wheel; validate against the release wheel and live API path.

## Parent live verification follow-up

After this source review, the parent installed the official release and executed a real schema-constrained Swarmflow agent using gpt-6-astra. It returned the expected object, emitted five runtime progress events, and reported 452 tokens (see `swarmflow-probe.json`). This resolves the basic live worker/model compatibility question; CPU research tools and human reply routing remain implementation checks.
