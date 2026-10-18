# Research: durable stage approval, versioned state, API and frontend boundaries

- Query: Design automatic/manual control for all 23 substantive research stages, including durable reports and explicit approval, revision/rerun, idempotency, restart/cancellation, legacy compatibility, stable REST/SSE, and backend-owned deliverable selection.
- Scope: internal; this document deliberately excludes upstream executor reuse and manuscript rendering implementation, which have separate research owners.
- Date: 2026-10-18

## Findings

### 1. Existing contracts and files found

| File | Responsibility and relevant evidence |
| --- | --- |
| `backend/researchpilot/schemas.py:30` | Eight global stage IDs; restart choices at line 50 are only literature/plan/writing. Run input and snapshot modes at lines 67 and 187 accept only auto/guided. Stage snapshots at line 123 contain no result version, report, approval, or execution identity. |
| `backend/researchpilot/storage.py:99` | SQLite bootstrap uses CREATE TABLE IF NOT EXISTS; there is no schema migration/version mechanism. |
| `backend/researchpilot/storage.py:179` | New run state JSON initializes the global eight-stage list. |
| `backend/researchpilot/storage.py:251` | Generic run mutation permits status/current stage/revision changes without revision or execution preconditions. |
| `backend/researchpilot/storage.py:350` | Stage mutation writes the current JSON entry, independently from associated events and artifacts. It silently does not insert a missing stage. |
| `backend/researchpilot/storage.py:368` | Event sequence allocation already uses BEGIN IMMEDIATE and a per-run monotonic sequence. Reuse its transaction discipline. |
| `backend/researchpilot/storage.py:444` | Intervention increments the revision, invalidates downstream stages/artifacts and clears a fixed three-entry map of state slots. |
| `backend/researchpilot/storage.py:525` | Human response is recorded as an intervention without a new revision or actual stage mutation. |
| `backend/researchpilot/storage.py:783` | Snapshot reads the run row, artifacts and events through separate connections; recent events are limited to 100. |
| `backend/researchpilot/storage.py:829` | Startup recovery converts running/pausing/waiting_for_user indiscriminately to paused. |
| `backend/researchpilot/service.py:65` | Pause/cancel flags, pending interventions, pending human correlation ID and reply callback are in-memory RunControl fields. |
| `backend/researchpilot/service.py:150` | One queue worker awaits an entire run; a human wait occupies this worker and blocks other runs. |
| `backend/researchpilot/service.py:164` | Run execution catches pause/cancel/restart, but every ordinary engine return becomes completed at lines 238–247. |
| `backend/researchpilot/service.py:327` | Resume on waiting_for_user sends the in-memory human reply. Empty instruction synthesizes approval automatically. |
| `backend/researchpilot/service.py:382` | Cancel only immediately terminates queued runs; paused/no-active-control cancellation currently records a request without ever applying it. |
| `backend/researchpilot/service.py:396` | Intervention validation checks pending changes only in live RunControl; queue/revision/state/event changes are separate operations. |
| `backend/researchpilot/service.py:475` | Safe-boundary checking exists, but reads only memory and does not atomically fence a later persisted result against a newer revision. |
| `backend/researchpilot/service.py:495` | Human waiting persists run status and a truncated prompt event, not a durable approval object. |
| `backend/researchpilot/service.py:514` | Stage start/complete status and events are separate transactions. |
| `backend/researchpilot/agents/runtime.py:493` | Resume picks the first non-completed list index and slices the global STAGE_ORDER; changing that order without migration misinterprets old stage arrays. |
| `backend/researchpilot/agents/runtime.py:588` | Only plan invokes the human checkpoint; all other stages advance automatically. |
| `backend/researchpilot/agents/runtime.py:772` | The human checkpoint awaits Swarmflow and discards its returned instruction. A user asking for changes through this route does not regenerate the plan. |
| `backend/researchpilot/agents/runtime.py:912` | Framework run IDs already include run, revision, application attempt, and stage. Retain fresh identities after changed inputs. |
| `backend/researchpilot/agents/runtime.py:945` | Framework observer handles human prompt/reply; human events are hard-coded to plan at line 979. |
| `backend/researchpilot/agents/swarmflow_workflow.py:10` | One-stage official Swarmflow adapter; human path is explicitly named Experiment plan review. |
| `backend/researchpilot/api.py:150` | Pause/resume/cancel/interventions are the current public command surface. |
| `backend/researchpilot/api.py:172` | Default SSE frames expose durable event seq IDs; query `after` is supported, Last-Event-ID is not consumed. |
| `backend/researchpilot/api.py:203` | Artifacts route returns all versions. Export at line 220 includes every valid file with internal revision paths. |
| `frontend/src/api/types.ts:11` | Frontend duplicates stage union/order and only understands guided, creating an engine/UI coupling. |
| `frontend/src/api/client.ts:60` | Shared REST client; approval currently goes through resume. EventSource reconnect starts at stored seq at line 122. |
| `frontend/src/hooks/useResearchRun.ts:5` | Incoming snapshots compare run/revision/event sequence/update time; SSE updates trigger refetch. |
| `frontend/src/App.tsx:649` | GuidedReplyPanel obtains the prompt from the recent event list, so old or truncated prompts can disappear. |
| `frontend/src/App.tsx:750` | Stage content switches on eight hard-coded stage IDs. |
| `frontend/src/App.tsx:1104` | Main artifacts view lists all files; figure selection and deduplication also live in the UI. |
| `tests/test_api.py:266` | Existing pause/resume/cancel behavior tests use controllable engines; intervention-race test begins at line 306. |
| `tests/test_storage.py:28` | Store reopen, event replay, secret redaction, invalidation and path-containment regression bases. |
| `tests/test_runtime.py:861` | Existing framework human wait has no stage timeout; preserve this principle for any optional framework human adapter. |
| `docs/architecture.md`, `docs/usage.md`, `scripts/run_demo.py` | API consumers/documentation that must reflect explicit approvals, stage catalog and delivery selection. |

Read specs: `.trellis/spec/backend/research-contracts.md`, `.trellis/spec/frontend/workbench-contracts.md`, both layer `index.md` quality gates, and `.trellis/spec/guides/cross-layer-thinking-guide.md`. Generic database/type/hook guidelines are still placeholders and add no concrete requirements.

### 2. Recommended state contract

Use one backend stage registry for all 23 canonical IDs and eight display phases. Each definition declares order, dependencies, input/output state slots, output requirements, report builder and executor. Canonical names must come from the upstream-stage research; do not invent a second independent list here. Grouping into eight phases must not collapse 23 completion/approval boundaries.

Persist `workflow_version` with each run. For new runs use a version such as `autoresearchclaw-23-v1`; IDs alone do not capture future stage contract changes. A stage definition/capability endpoint and stage snapshots supply the client titles, descriptions, grouping and order.

Separate three facts:

1. **Execution result**: stage execution succeeded with immutable outputs, or failed/interrupted.
2. **Scientific checks**: result passes required stage validation or exposes blockers; user approval must not override fabricated evidence/missing required output checks.
3. **User decision**: an exact completed result was approved, needs changes, or remains pending. Automatic mode records `not_required` rather than pretending a person approved.

Suggested public projections (Pydantic and TypeScript must match):

```text
RunSnapshot additions:
  workflow_version: str
  state_version: int                 # increments on every visible state mutation
  pending_approval: StageApproval | null
  available_actions: [pause, resume, cancel, approve_stage, revise_stage, ...]
  deliverables: DeliverablesSnapshot

StageSnapshot additions:
  phase: str
  order: int
  execution_id: str | null
  result_revision: int | null       # an unchanged prior-revision result can remain valid
  report: StageReport | null
  approval_status: not_required | pending | approved | changes_requested | superseded
  allowed_actions: list[str]

StageReport:
  id: str
  stage: str
  execution_id: str
  revision_id: int
  summary: str
  findings: list[str]
  changes_from_previous: list[str]
  limitations: list[str]
  checks: [{name, status, detail}]
  artifact_ids: list[str]
  next_stage: str | null            # backend routing result, including loops
  created_at: datetime

StageApproval:
  id: str                          # unique opaque token bound to one immutable report
  stage: str
  execution_id: str
  report_id: str
  revision_id: int
  status: pending | approved | changes_requested | superseded | cancelled
  created_at: datetime
  resolved_at: datetime | null
```

The run's `waiting_for_user` status and current stage's `waiting_for_user` status can be retained. The report demonstrates successful work while the phase awaits user approval. Mark `StageStatus.completed` only when the stage's validated result is eligible for downstream use (automatic) or explicitly approved (manual). Current valid outputs can be previewed before approval, but must be identified as pending review; final completion must require the final stage's approval in manual mode.

Report strings are scientific content, not diagnostic events: persist them without fixed-prefix truncation. SSE payloads should contain report IDs and brief summaries. GET snapshot/report remains authoritative even after thousands of unrelated events.

### 3. Durable tables and transactional boundaries

Recommended minimal durable additions:

- `runs.workflow_version`, `runs.state_version`, and durable control intent fields or a small `run_controls` table. `cancel_requested` cannot exist only in memory.
- `stage_executions(id, run_id, revision_id, stage, attempt_no, input_digest, status, report_json, started_at, finished_at, ...)`. Every retry/rerun has a unique ID and immutable output directory. `attempt_id` on existing SSE events is an application execution attempt; do not silently reinterpret it as this per-stage execution ID.
- `stage_approvals(id, run_id, revision_id, stage, execution_id, report_id, status, decision_instruction, created_at, resolved_at, ...)`, with at most one pending approval per sequential run. Older approvals remain history.
- `run_commands(run_id, idempotency_key, request_hash, command_type, outcome_json, created_at)` with UNIQUE(run_id, idempotency_key). A duplicate after lost HTTP response returns the recorded command outcome plus current snapshot; different payload under the same key is 409.
- Existing interventions/revisions can store requested changes; add a durable pending/effective/superseded status instead of relying on RunControl.pending_interventions. Use a shared transaction helper to allocate event seqs inside these state mutations.

The stage completion commit must atomically verify `(active_revision, current_execution_id, control_intent)`; attach artifact metadata, save output projection and report; create a pending approval for manual mode or mark completed for auto; update run status/state_version; and append the matching event(s). Files are written to a temporary/attempt-specific directory first, verified, then atomically finalized before registration. SQLite cannot atomically roll back filesystem writes; unregistered orphan files are excluded from all snapshots/exports and can be cleaned later. Never overwrite an earlier report/artifact path on retry.

Use BEGIN IMMEDIATE plus conditional updates and rowcount checks for decisions and result commits. A process-local RLock is insufficient to validate races involving multiple store instances. At minimum enforce one active durable execution owner per run; if the service remains intentionally single-worker, document that deployment limitation. Do not imply distributed worker recovery without leases/fencing.

Snapshot composition should use one read transaction for row, stage records, artifacts, approvals and event cursor. `state_version` avoids timestamp/event heuristics when state changes have no standalone event. Prefer every user-visible transition to produce an event within the same transaction.

### 4. State transitions and commands

| Situation | Required transition and behavior |
| --- | --- |
| Auto stage result passes validation | Save report, approval_status=not_required, stage completed; scheduler may run declared next stage. Same executor/report as manual. |
| Manual stage result passes validation | Save report and pending approval atomically; current stage and run become waiting_for_user. Yield/release the worker. No human model call is needed to wait. |
| Explicit approve for exact pending token | Validate run/revision/stage/execution/report; resolve approval once, stage completed; queue next stage once. Last stage approval completes only if final delivery checks pass. |
| Request changes | Nonblank instruction required. Atomically resolve old approval as changes_requested, create revision/intervention, invalidate the stage and dependants, queue that same stage. New output creates a different pending approval. |
| Repeated changes | Each rerun has a new execution/report/approval and preserved feedback. Never accept an earlier token for a later result. |
| Plain resume while awaiting approval | Return typed 409 `stage_approval_required` (or unchanged snapshot if explicitly documented); never synthesize consent. |
| Pause while awaiting approval | Optional paused state retains the unresolved approval. Resume returns to waiting_for_user without running or regenerating the stage. |
| Pause during model/tool work | Durable pause intent plus runtime abort; incomplete attempt remains interrupted/retryable. Resume retries the uncommitted stage, then creates its manual gate. |
| Cancel while queued/paused/waiting | Terminate atomically even with no live RunControl; pending approval becomes cancelled. Preserve outputs/history. |
| Cancel during execution | Persist cancel intent before notifying runtime. A late stage result must fail its fenced commit. Cancel wins over completion and queued advancement. |
| Browser refresh/SSE reconnect | GETs only. Preserve the same pending token/report; no resume or approval requests. |
| Startup with pending approval | Preserve waiting state and token; no queue insertion and no provider call. |
| Startup after approved decision, before queue insertion | Persisted queued state/outbox is discoverable at startup; next stage starts at most once. The approval remains consumed. |
| Startup during running stage | Mark interrupted/paused with explicit resume; do not clear pending durable change requests. |
| Failed stage | No approval gate can make missing outputs valid. Retry/rerun is an explicit command, subject to recoverability and budget. |

After a stage saves a manual gate, the preferred engine contract returns an explicit discriminated outcome: `WaitingForApproval(approval_id, stage, execution_id)` or `Completed(final_execution_id, deliverables_version)`. `RunEngine.execute` and `ResearchService._execute` must type and handle both; a bare `None` is not proof of completion. Dedicated control flow such as `AwaitingStageApproval` is also workable, but must have its own catch branch. Completion requires registry terminal traversal, no pending approval/change/cancel, and valid final deliverables even when the engine returns `Completed`. Existing fixture engines that return immediately will need truthful outcome handling in tests.

Do not await the user inside the only run worker. SQLite holds the wait; the worker can process another run. Official Swarmflow continues to execute the scientific workers and expose real framework events. If retaining Swarmflow `human()` is an integration requirement, implement an adapter that reconstructs its wait from the durable approval and forwards an already persisted explicit decision; an in-memory correlation ID cannot be the source of truth. No scientific stage or repeated model call should be needed to recreate a gate after restart.

### 5. Concrete REST/SSE surface

Keep existing `/api/runs` and artifact routes; add explicit, typed commands:

```text
GET  /api/workflow                       # versioned stage definitions, phases, modes
GET  /api/runs/{id}/stages/{stage}        # current execution/report/approval and history links
POST /api/runs/{id}/stages/{stage}/approve
POST /api/runs/{id}/stages/{stage}/revise
GET  /api/runs/{id}/deliverables          # authoritative current package projection
GET  /api/runs/{id}/artifacts?view=history # process/history route (see compatibility below)
```

Approve request: `{approval_id, expected_revision, execution_id, idempotency_key}`. Revise request adds `{instruction}`. The path stage must match the pending token. Prefer Pydantic extra=forbid and normalized nonblank instruction as existing inputs do. Response may be `{command_id, replayed, run: RunSnapshot}`; if keeping `RunSnapshot` responses, document replay semantics and ensure duplicate commands never mutate or requeue. A stored command outcome is checked before current-state conflicts, so the same successful command can be retried after the run has already advanced.

Validate the opaque approval ID together with revision/execution; approval IDs already identify immutable reports, so a separate report hash in the request is optional. Do not rely on only `current_stage` or global `active_revision`: the same stage can execute repeatedly in one research iteration, and unchanged upstream results may belong to a previous revision.

Expected typed conflicts: `stage_approval_required`, `approval_superseded`, `approval_already_decided`, `revision_conflict`, `execution_conflict`, `idempotency_conflict`, `intervention_pending`, `invalid_transition`, `legacy_workflow_requires_upgrade`. Use existing `{error:{code,message,recoverable}}` envelope. Cancelled runs reject approval/revise. Scientific validation failure is a blocker with saved diagnostics, not a successful approval response.

Expand `/interventions` for explicit earlier-stage restarts (registry validated); it remains separate from current-gate revise. It should share revision/invalidation/command transactions. Every accepted change is durable before acknowledgement. Do not silently map arbitrary feedback into approval; whether feedback means approve or revise is the client's explicit action.

SSE retains the existing `schema_version:1`, numeric per-run seq, string event revision ID (`<run>:rN`) and default message framing. Add event kinds such as `stage_report_ready`, `stage_approval_requested`, `stage_approved`, `stage_changes_requested`, `stage_approval_superseded`, `deliverables_updated`; payloads include execution/report/approval IDs and state_version. Never change event revision ID to an integer while run/artifact revisions remain integers. Old framework diagnostics remain diagnostics and cannot advance stage state.

Honor Last-Event-ID for ordinary SSE consumers in addition to `?after`; define precedence explicitly (for example, maximum valid value when both supplied). Reject malformed/negative cursor with a typed error. Replay must not apply commands. Keep the stream open while waiting/paused and stop after terminal events are drained. Record an event for any command-driven revision reopening a terminal run; command response triggers the frontend subscription reset.

Frontend separation also needs configurable API origin. Current client hard-codes relative `/api` URLs and backend CORS allows only localhost:5173 plus GET/POST, omitting the existing PATCH budgets method (`api.py:51`). Introduce one URL resolver for REST/SSE/artifact downloads and configurable CORS origins/methods/headers. If using Idempotency-Key header instead of body, explicitly allow it in CORS. No provider credentials belong in these settings.

### 6. Revision and dependency invalidation

The 23-stage registry owns dependency invalidation and state-slot ownership. Remove the three-entry `payload_slots` switch in storage. For a linear conservative implementation, invalidate requested stage and all later stages; if upstream stages branch/loop, use declared dependency closure and persisted next-stage routing. Avoid assuming every execution advances exactly one array index.

Invalidation must include current output projections, reports, pending approvals, downstream prior approvals for invalidated results, artifact validity and selected final deliverables. Preserve unaffected upstream results and explicitly retain their original result_revision/execution_id; do not relabel them as newly executed or newly approved. The active revision number identifies the current research branch, not provenance of every retained file.

Feedback belongs to the requested stage's complete input package and persists until effective. Do not clear `next_instruction` before the stage accepts it durably, as the current engine does at runtime.py:496. After process restart, reload pending interventions from storage, not memory. Late old-revision callbacks can still contribute correctly attributed historical diagnostics/actual resource usage, but cannot change current scientific state or publish a gate/deliverable.

### 7. Migration and legacy guided compatibility

Use a numbered, idempotent SQLite migration (`PRAGMA user_version` or a migration table), tested against an actual old schema fixture and on a second reopen. Back up the existing database before applying production migration. Add columns/tables without dropping runs, events, revisions, interventions, artifacts or artifact files.

Pin all existing runs lacking a version to `legacy-8-v1`; preserve their eight stage snapshots and completed statuses as historical facts about that workflow. New runs get all 23 stage records from the new registry. Never map a completed old literature/plan/writing stage to multiple completed new stages. Never allow the old list length/index to select a new stage position. `initial_stages(workflow_version)` and `stage_index(stage, workflow_version)` must be version-aware, with unknown versions exposed as unsupported rather than guessed.

Safe compatibility options, in preference order for implementation scope:

1. Preserve old runs as readable/downloadable legacy records, with an explicit upgrade/clone command that starts the new 23-stage workflow with all new stage states pending. Link provenance to the old run; old artifacts are reference inputs/history, not proof of new stages. Interrupted legacy runs must not silently resume in the new engine; return an actionable upgrade-required response.
2. If old-run continuation is a firm compatibility requirement, keep a version-dispatched legacy executor/registry and apply durable gate handling there too. Do not simply route its snapshots through the new executor.

The design should choose one option explicitly; hidden automatic state mapping is unacceptable. A full new-flow rerun in a new revision could also preserve historical run identity, but needs versioned per-revision stage storage and is more complex than a linked clone.

Accept `mode=guided` as an input alias of canonical `manual` for new requests. Existing stored guided runs are normalized in public capability display to manual semantics while retaining legacy workflow identity. Document the response normalization and update current frontend/CLI to emit auto/manual. If old clients require the literal guided response, retain a `requested_mode` compatibility field or versioned projection rather than allowing guided to keep weaker approval behavior in new runs.

Legacy pending human prompts cannot become approved during migration: import a durable pending gate for the existing plan only when its persisted plan/result provenance is sufficient, or retain paused legacy status and require explicit upgrade/recovery. Missing in-memory callback does not authorize proceeding. Old `human_response` intervention history is history, not evidence that a revised result passed review.

### 8. Current deliverables versus process/history

Backend should expose a `DeliverablesSnapshot` with explicit named slots/groups, e.g. primary paper, paper sources, reproducible experiment package, data/results, and figures, plus `status=unavailable|draft|ready|blocked`, validation facts and history URL. Manuscript/export research owns the exact contents and archive layout. UI must render this projection, not guess by filenames or choose the first paper artifact.

Add artifact semantics such as `role`/`logical_key`, visibility (`deliverable|process`), execution ID, content type, preview/download URLs and provenance. A single selector should choose current files for snapshots, deliverables GET, primary-paper preview, and default export. Validity alone is insufficient: intermediate JSON can be valid without being a deliverable. Deduplicate file formats by logical role in the backend and deliberately retain essential reproducibility inputs from earlier valid revisions.

Do not select solely by `revision_id == active_revision`; valid retained experiment data/code may be from an earlier revision after a writing-only change. Select by dependency validity plus current manifest's explicit artifact IDs. If an upstream change invalidates the current paper, clear primary-paper selection immediately; old papers remain accessible only in history. Missing required file/check failure means blocked delivery rather than silently skipping the file as the current export endpoint does.

For API compatibility, keep the existing artifacts collection as an explicitly documented raw/history surface during transition, add the new current-deliverables endpoint, and have UI stop using raw artifacts for its default results. Add `view=current|history` only with clear defaults. Default export becomes the selected current package; a separately named history/process export may retain raw revision paths. History downloads continue to use registered artifact IDs and path containment.

### 9. Frontend implementation boundary

- `src/api/types.ts`: mirror new schemas, preserve legacy stage strings, consume backend registry and run stages; no hard-coded engine advancement order.
- `src/api/client.ts`: typed approve/revise/report/deliverables commands, shared URL origin handling, stable per-action idempotency keys retained across network retries; never call resume from reconnect logic.
- `src/hooks/useResearchRun.ts`: compare `(run_id, state_version)` plus event cursor; separate received-event cursor from snapshot content version. Debounce/refetch on event bursts rather than a network request per model diagnostic. Existing generation protection in `refresh()` is weaker than the useEffect protection: it only checks generation>0 and can accept an old run's response after switching, because acceptSnapshot receives the old captured expected ID. Capture generation at refresh entry and compare after await.
- `App.tsx` (or extracted StageReviewPanel/DeliverablesPanel): render stage report from snapshot, explicit Approve and Request changes buttons, submit exact current token; reset feedback when approval ID changes only after accepted response. On conflict refresh and explain that output changed. Use server actions for enabled controls and phase grouping for all 23 stages. Render current deliverable projection and a separate process/history view. The existing per-stage switch must have a general report renderer for new stages.
- Avoid frontend-derived completion, auto advancement, revision invalidation and artifact currentness. Keep backend API-only tests sufficient to exercise the whole approval journey.

### 10. Meaningful validation and affected files

Core modified files: `schemas.py`, `storage.py`, `service.py`, `api.py`, `agents/runtime.py`, `agents/swarmflow_workflow.py`, frontend `api/types.ts`, `api/client.ts`, `hooks/useResearchRun.ts`, `App.tsx`, and focused styles. A backend `workflow.py`/`stage_registry.py`, versioned migration helpers, and a deliverables projection module are justified ownership boundaries. Public contract documentation belongs in `docs/architecture.md`, `docs/usage.md` or a dedicated `docs/api.md`; CLI/demo and both executable contract specs must be updated by their owners.

Required tests (state-machine assertions, not implementation mirrors):

1. Parameterize over every declared stage: manual output produces one durable report and pending gate, never invokes a successor before explicit approval, including final stage. Auto runs same stage implementations without pending gates.
2. Request changes twice: same stage reruns with exact feedback, new revision/execution/report/token each time, downstream state/files invalidated, successor never runs until the latest gate is approved.
3. Retry identical approve/revise after response loss: same command outcome, one transition/event/enqueue/revision; changed payload under same idempotency key is 409. Concurrent duplicate approve and approve-vs-revise have one winner across separate SQLiteStore instances.
4. Old approval token after revision/rerun, wrong stage/run/execution/revision, invalid/blank revise, and cancelled-run command: typed errors, zero state changes.
5. Reopen store and restart service at pending manual gates: same report/token remains; plain resume and SSE reconnect do not call model or advance. Pause/resume while waiting preserves approval. One waiting run does not block another queued run.
6. Inject crashes after result persistence, decision commit and before enqueue; recover to waiting or durable queued work without duplicate approved stage execution. Pending intervention survives process death before safe boundary.
7. Cancel from paused/waiting/queued and during in-flight stage; no late result, gate or completed status wins. Pause during model work retries correct stage on explicit resume.
8. Completion guard rejects a no-op engine return, missing 23-stage outputs, pending final approval, and blocked final package. Existing API fixture engines must return a truthful test outcome or use an explicitly configured test registry.
9. Legacy schema migration fixture: old completed eight-stage run remains eight-stage legacy, old files and replay intact, no new stage is completed; new requests create 23 stages; guided aliases to manual; unsupported legacy resume is explicit if choosing read/clone compatibility. Migration runs twice safely.
10. SSE replay with `after` and Last-Event-ID, no event gaps across transactional state transitions, pending approval independent of the last-100 event window, old-run/old-version frontend response rejection.
11. Deliverables current/history: retain valid earlier experiment assets, choose current PDF explicitly, hide valid process files, remove invalidated paper immediately, history remains downloadable, missing required file blocks package.
12. API-only end-to-end workflow: create manual run, observe stage report, revise, restart service, approve all stages, inspect completion and download selected package. Separately verify real official Swarmflow execution/events; fixtures do not prove framework integration or manuscript quality.
13. Browser: both modes, stage approval/revise, refresh/reconnect while waiting, two tabs with stale approve, direct final PDF/package access, separate history, desktop/mobile widths. Frontend build/typecheck remains required.

Existing tests provide controlled engine/synchronization patterns in `tests/test_api.py`; add focused state/store and workflow-gate tests rather than tests that assert source text. Run `.venv/bin/ruff check backend tests scripts`, `.venv/bin/pytest -q`, `npm --prefix frontend run typecheck`, and `npm --prefix frontend run build` after implementation. Research-only work did not modify code or execute model experiments.

### External references / versions

- Dependency pin is `openjiuwen==0.1.19` in `pyproject.toml`; existing integration imports the public Swarmflow runner and event adapter in `agents/runtime.py:812` and uses it at line 1070.
- Pydantic 2, FastAPI >=0.115,<1, SQLite via Python sqlite3, React 18 and Vite 6 are declared local dependencies. No external service or new approval framework is necessary for the durable contracts above.
- Canonical AutoResearchClaw 23-stage names/loops are intentionally delegated to the upstream research owner; this document specifies contracts that apply to that registry without claiming an independently verified upstream mapping.

## Caveats / Not Found

- No durable stage approval table, result/report identity, command idempotency mechanism, DB schema version or 23-stage compatibility path exists in inspected application code.
- No automated frontend test runner is configured; current package scripts provide typecheck/build. Browser/API integration can cover the user journeys, or a focused frontend test harness may be added if needed.
- The choice between legacy read/clone compatibility and retaining a versioned old executor belongs in the reviewed design. It must not be left to incidental schema defaults.
- Existing science contracts intentionally restrict experiments and distinguish source verification from claim support. Approval redesign does not by itself expand experimental capability or establish scientific parity; those changes require the other research findings.
- This is a proposed contract grounded in current files, not an implementation or validation claim. All writes for this research are restricted to this task's research directory.
