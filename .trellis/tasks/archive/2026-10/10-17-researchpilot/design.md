# ResearchPilot technical design

## Decision and architecture

Build an independent Chinese research workbench backed by Python and the actual published openJiuwen Swarmflow runtime. ResearchPilot owns durable user-facing run/revision/artifact state. Swarmflow owns agent execution and emits progress; do not nest the complete AutoResearchClaw, AI-Scientist, and Dr. Claw schedulers.

The coherent boundary is one application with its experiment tools and research-deliverable pipeline. Keep one task because backend, workbench, live research run and competition artifacts share one end-to-end acceptance gate; implementation can be divided into file-owned subagent assignments.

## Verified ecosystem integration

- Pin `openjiuwen==0.1.19`, compatible with Python >=3.11,<3.14. Use Python 3.12 explicitly; `uv --python python3` resolved a different 3.14 interpreter in this environment.
- `openjiuwen.agent_teams.workflow.runner.run_swarmflow` executes a real workflow script with a model, `WorkflowObserver`, and worker specification. It exposes budget, abort, backend-ready and human-session integration seams.
- `WorkflowObserver(on_event=...)` supplies progress events. ResearchPilot persists and transports them; the upstream observer serialization helper is not an existing browser transport.
- `human`/`human_session` need a real human base specification and reply-message route. Automatic mode skips optional checkpoints; guided mode awaits real user responses at brief/plan gates.
- JiuwenSwarm is the product distributed as `workswarm`; release 0.2.7 pins openjiuwen 0.1.19. Use its underlying Swarmflow capability directly. Do not claim to have launched the standalone WorkSwarm product or its source-only process SDK.
- Worker construction: `DeepAgentSpec(model=TeamModelConfig(...), tools=[...])`; the real worker inherits this serializable model specification, so supplying only the runner model parameter is insufficient. Configure the official runtime home inside the application data directory via `configure_openjiuwen_home`; use distinct run/revision identities for journals.
- Model factory: `openjiuwen.core.foundation.llm.model.init_model(provider='OpenAI', model_name=..., api_key=..., api_base=..., verify_ssl=True)`. Use a normalized configured endpoint and bounded timeouts/retries.
- Published package install, imports, and one real structured `agent()` invocation succeeded in `/tmp/researchpilot-preflight312` using gpt-6-astra. The official observer emitted workflow/phase/agent events and the runtime recorded 452 tokens. CPU research tools and HITL remain implementation validation gates.

## Modules and ownership boundaries

- `backend/researchpilot/config.py`, `schemas.py`: configuration, validated run/plan/event/artifact contracts, budget defaults and secret handling.
- `backend/researchpilot/storage.py`: SQLite runs, revisions, attempts, events, interventions, sources, claims and artifact records; atomic filesystem writes.
- `backend/researchpilot/api.py`, `service.py`: FastAPI lifecycle, one local worker queue, run commands, SSE replay and artifact access.
- `backend/researchpilot/agents/`: official Swarmflow bridge, role instructions, bounded workflow, model selection/fallback and callbacks.
- `backend/researchpilot/tools/`: literature normalization and resolution, typed CPU experiments, metrics/figures, manuscript compilation and evidence verification.
- `frontend/`: React + TypeScript + Vite Chinese workbench; REST/SSE contract consumption; no provider credentials or duplicated state machine.
- `tests/`: scientific validity, persistence/revisions, model fallback, interruption, error behavior, export integrity and official-framework tests.
- `docs/`, `deliverables/`: architecture, attribution, setup, real demo outputs, Chinese PPT and demonstration script. Runtime artifacts live under ignored `data/runs/`.

## Workflow and role behavior

Topic/constraints -> research brief -> literature -> hypotheses -> experiment plan -> real execution -> analysis/figures -> manuscript -> evidence/reviewer pass -> bundle.

Roles specialize in literature, planning, experiments, writing, and review. The experiment role calls reviewed, typed tools; it does not get arbitrary shell access. Literature and methods validation may run concurrently when their inputs are ready. Budget-limited revision is permitted, but failed or unsupported work remains visible.

Each stage declares its input artifact revisions and expected outputs. A finished stage must validate those outputs before advancing. Manuscript sections reference structured claim/source/result identifiers, so deterministic number rendering and citation checks do not depend solely on reviewer opinion.

## State and data contracts

Run: id, topic, status, current_stage, active_revision, mode, language, requested_model, actual_models, budgets, timestamps, last_event_seq.

Status: queued, running, waiting_for_user, pausing, paused, completed, failed, cancelled. The service owns transitions. A process restart marks incomplete active attempts interrupted and offers explicit resume; it never claims that interrupted work finished.

Event: schema_version, run_id, revision_id, attempt_id, seq, kind, timestamp, stage, payload. SQLite owns monotonic event sequence assignment; SSE and snapshot queries use the same source. Frontend reconnect supplies the last sequence.

Artifact: id, run_id, revision_id, stage, kind, relative_path, sha256, input_artifact_ids, state (valid/stale/failed), created_at. Downloads resolve an artifact ID inside the run root; arbitrary requested filesystem paths are not accepted.

Source: id, title, authors, year, DOI/arXiv/URL, retrieved_at, verification_status, available_text_scope, excerpt locations. Distinguish metadata resolution from evidence supporting a particular claim.

Claim: id, text, kind, source_ids/result_ids, verification_state, limitations. Tables and numerical comparisons derive directly from saved measured results; a reviewer cannot create new metrics.

## API surface

- `GET /api/health`, `GET /api/config/public`: runtime readiness and public model/budget capabilities.
- `POST /api/runs`, `GET /api/runs`, `GET /api/runs/{id}`: creation and snapshots.
- `GET /api/runs/{id}/events?after={seq}`: SSE with ordered replay.
- `POST /api/runs/{id}/pause|resume|cancel`: explicit state transitions.
- `POST /api/runs/{id}/interventions`: versioned user instruction plus optional structured plan patch; return its effective boundary and affected stages.
- `GET /api/runs/{id}/artifacts`, `GET /api/artifacts/{artifact_id}`: manifest, safe preview/download.
- `POST /api/datasets`: bounded CSV upload and validated target selection; bundled datasets work without uploads.
- `GET /api/runs/{id}/export`: evidence-aware research bundle.

Use typed error responses with code, message, recoverable and run/stage context. Do not expose raw provider payloads, local secrets or traceback internals to the UI.

## Intervention and resume

Accept user steering immediately, apply it at a safe boundary, and record its effective revision. Use official abort/checkpoint seams for running agents; stop or finish a bounded CPU unit safely before applying changes. A downstream artifact becomes stale if any of its declared inputs changed. Editing prose-only preferences reruns writing/review; changing preprocessing/models reruns experiments and dependent analysis/writing; changing the topic may invalidate literature onward.

Do not reuse Swarmflow journal results across different research revisions. A new revision gets a distinct runtime identity; valid prior artifacts are passed as explicit inputs. Store human prompts and reply correlation IDs to survive frontend disconnects. Never equate cancel with pause or with successful completion.

## CPU experiment contract and chosen demonstration

Demonstration topic: how training sample size and feature missingness affect the performance/cost of lightweight classification pipelines.

Use scikit-learn bundled wine/digits datasets (available without per-run downloads after dependency installation), deterministic splits, repeated seeds, controlled missingness, baseline imputation/scaling choices, logistic regression and random forest or other supported lightweight estimators. Record the exact final plan and dataset origin. Label synthetic missingness as simulated, and do not call this a new discovery by default.

Split before preprocessing. Fit imputers/scalers only to training data. Use consistent splits across compared methods. Plan/model selection uses validation data; a held-out test is evaluated once for the frozen comparison. If later user steering revisits test results, record that contamination and require a new holdout or disclose it. Report per-seed raw metrics, mean/spread and measured runtime; do not infer statistical significance from means alone.

Runner accepts a typed allowlisted experiment plan, writes reproducible code/config, uses an isolated working directory and a clean environment without credentials, caps CPU workers and runtime, and captures exit status/metrics. A host subprocess is not described as an OS security sandbox. Arbitrary generated execution is outside v1.

## Model, literature and budgets

Read OPENAI_API and API_KEY privately from root `.env`; optional explicit model configuration overrides are supported. User priority is `gpt-6-astra`, which passed a real generation probe. `gpt-5.6-sol` is a tested fallback if it remains offered by the configured provider. Query provider capabilities without exposing secrets, retry transient failures within limits, and record all fallback reasons. Do not silently change models for malformed application prompts or invalid research output.

Default proposed limits: two CPU workers, twenty minutes of experiment time, twenty-four model calls and a configurable token ceiling. The UI exposes limits; stop with saved progress rather than overrunning them. Report tokens and runtime without invented dollar costs.

Use public literature endpoints where available, normalize and deduplicate records, resolve identifiers and preserve retrieved evidence. Lack of results or rate limiting is an explicit recoverable state. Never manufacture bibliography entries. Full text is optional per paper; abstract-only evidence is labeled accordingly.

## Output and competition materials

Complete manuscript in selectable English/Chinese (English default), Markdown, LaTeX sources, locally compiled PDF, bibliography, result CSV/JSON, figures, reproducible experiment code/config and provenance records. PDF failure is reported while sources remain downloadable. Chinese competition PPT and product documentation use actual screenshots/results after the live run. Include a demonstration script; video is optional.

## Reuse and licensing

AutoResearchClaw (MIT): source-backed reference for stage contracts, artifact packaging and numeric/citation checks. AI-Scientist-v3 (Apache-2.0): reference for evaluator-driven iteration, controlled comparisons and sealed final evaluation. Dr. Claw (GPL/AGPL combined work): product interaction reference only; implement our workbench independently. Retain notices on any actual incorporated permissive modules, and inventory dependencies. Do not confuse inspiration with directly integrated code.

## Failure, compatibility and rollback

Target local Linux/Python3.12/Node setup first. SQLite and artifact directories remain local, with no required database server, GPU, desktop channel or external publication. Persist failure diagnostics without keys. Failed dependency upgrades can be rolled back to pinned releases. New revisions retain old outputs but mark stale artifacts. Never auto-submit manuscripts or competition entries.
