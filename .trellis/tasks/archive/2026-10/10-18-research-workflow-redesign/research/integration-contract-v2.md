# Implementation coordination contract

The user explicitly approved the final design. This contract makes parallel module boundaries concrete; changes require coordinator/owner agreement. The design/PRD remain authoritative. Every worker is already the implement sub-agent and implements directly without spawning other implement/check agents.

## Ownership

- Backend owner: `schemas.py`, `storage.py`, `service.py`, `api.py`, `config.py`, new `workflow.py`, new `agents/research_runtime.py`, state/API/migration tests. Own public DTOs and scheduler; do not edit the vendor or other workers' modules.
- Core owner: `vendor/autoresearchclaw-core/**`, `backend/researchpilot/integrations/autoresearchclaw/**`, related new adapter tests. Own pinned source incorporation, explicit ports, trusted worker/IPC and substantive stage execution.
- Model owner: new `agents/role_executor.py`, required changes to `agents/swarmflow_workflow.py`, related role tests. Existing `agents/runtime.py` can be refactored by this owner if necessary; coordinate with backend before changing shared imports. Own actual Swarmflow model calls, response accounting and cancellation.
- Isolation owner: new `tools/generated_execution.py`, `deploy/containers/**`, execution tests. Own generated Python and LaTeX execution services, CPU image/preflight and bounded cleanup.
- Publication owner: new `tools/publication/**`, publication tests. Own manuscript conversion/templates, citation/evidence gates, immutable candidates and reproducible final package. Do not modify vendor; request needed converter/asset exports from core owner.
- Frontend owner: `frontend/**`, after the API contract below is implemented/frozen. Own browser-facing stage review, PDF and deliverables/history flows.
- Coordinator: root dependencies/locks, specs, docs, scripts, integration validation, source provenance, git and final delivery. Request root dependencies rather than editing them concurrently.

## Backend stage catalog and API

Canonical stage keys/order are the 23 lower-case names in `design.md`. Existing `STAGE_ORDER` must not reinterpret legacy records. Workflow version: `autoresearchclaw-23-v1`; legacy version: `legacy-8-v1`. Canonical modes `auto|manual`, accept new input `guided` as manual alias. Dataset for new generated studies may be `auto`, `wine`, `digits`, or `upload:<id>`; default `auto` must not coerce research into a classification study.

RunSnapshot keeps existing readable fields and adds `workflow_version`, `state_version`, `pending_approval`, `available_actions`, `deliverables`. StageSnapshot adds `phase`, `order`, `execution_id`, `result_revision`, `report`, `approval_status`, `allowed_actions`. Reports and approvals match design fields. Actual immutable output paths/provenance belong to execution records; prior valid revision assets may remain dependencies.

`GET /api/workflow` returns `{workflow_version, phases:[{key,title}], stages:[{key,title,phase,order,description}], modes:["auto","manual"]}` plus optional capability fields.

Approve/revise endpoints: `POST /api/runs/{id}/stages/{key}/approve|revise` body `{approval_id,expected_revision,execution_id,idempotency_key,instruction?}`; instruction required for revise. Response `{command_id,replayed,run:RunSnapshot}`. No-body resume never approves. `GET /api/runs/{id}/stages/{key}` returns that StageSnapshot plus optional execution history. `POST /api/runs/{id}/clone` explicitly creates a new all-pending run from legacy/current settings; return RunSnapshot. Existing typed error envelope remains.

`DeliverablesSnapshot`:

```text
status: unavailable | draft | blocked | ready
candidate_id: string | null
primary_pdf: Artifact | null
groups: [{key:paper|code|data_and_figures, title:string, artifacts:Artifact[]}]
checks: [{name:string, status:passed|failed|pending, detail:string}]
unresolved_issues: string[]
history_url: string
```

Artifacts retain ID/hash/state/provenance; add optional `logical_role`, `visibility=deliverable|process`, `execution_id`, `media_type`, `preview_url`. Backend returns safe inline PDF URL; frontend never builds a storage path. `GET /api/runs/{id}/deliverables` returns the above projection; `/artifacts?view=history` retains raw process/history; `/export` serves the clean manifest package only when ready for new runs, preserved historical export for legacy. Keep draft PDF available as draft. Final promotion is atomic with final approval/completion.

Backend alone constructs StageReport, public artifact IDs and snapshots. It calls the core adapter below, validates/commits immutable outputs and uses explicit outcomes (waiting/completed/interrupted), not ordinary-return success. Strong storage/approval tests must cover all catalog stages without bypassing the real production completion guard.

## Core adapter and worker protocol

Provide `AutoResearchClawAdapter` from `researchpilot.integrations.autoresearchclaw` with:

```python
async def run_stage(self, context: dict, request, cancelled) -> dict:
    ...
# request: async (operation: str, payload: dict) -> dict
# cancelled: () -> bool; bounded cancellation must terminate/reap the worker
```

Context contains JSON-compatible `run_id`, `revision`, `execution_id`, `stage`, `topic`, `language`, `dataset`, optional dataset path/target, `workspace` (absolute private attempt directory), `inputs` (only valid selected previous files: `{stage,path,relative_path,sha256}`), `instructions` (full effective stage feedback), `budgets` (remaining calls/tokens/cpu seconds), and bounded `options`. No credentials. The core materializes inputs in upstream-compatible stage folders under workspace, with history excluded. Notify coordinator of needed option fields before inventing incompatible config assumptions.

Return JSON-compatible:

```text
summary: string
findings: string[]
limitations: string[]
checks: [{name,status:passed|failed|pending,detail}]
outputs: [{path:absolute contained path,kind:string,name?:string,
           logical_role?:string,visibility?:deliverable|process}]
decision?: {action:continue|refine|pivot, restart_from?:canonical stage, reason:string}
publication_candidate?: dict  # immutable candidate contract below
state_updates?: dict         # explicit optional readable snapshot fields
```

Do not return successful output for placeholder literature/writing, failed required contracts or failed execution. Preserve reports/diagnostics in a typed error payload where useful. IDs/state/promotion remain backend-owned. Every stage actually performs the upstream work. Adapt final export/verification through host publication ports rather than retaining upstream optional-PDF or in-place citation cleanup behavior.

Supported IPC request operations:

- `model`: `{messages:[{role,content}],system?,max_tokens,json_mode?,role,model?}`; response `{content,model,prompt_tokens,completion_tokens,total_tokens,finish_reason}` from actual Swarmflow.
- `execute`: `{project_dir,entry_point,timeout_seconds,env_overrides?}`; strict parent-validated paths and entry point, no arbitrary host shell command.
- `compile`: `{source_dir,tex_file,language,timeout_seconds}`; publication/compiler execution through the isolation service.
- `publication_prepare`: `{workspace,stage_dir,language,...}`; immutable source/evidence context only, host publication owner determines files from current workspace contracts.
- `publication_verify`: `{candidate:dict,...}`; read-only final verification; no source mutation.

The parent runtime supplies operation handlers and validates attempt identity/containment before dispatch. Private IPC frames carry a request ID/operation/payload; keep logs separate. Unknown operations fail. Core cannot directly instantiate provider clients, execute generated code, install packages, or write SQLite. Its trusted public literature retrieval can use bounded HTTP without provider secrets. Direct model call factories and all generated-execution fallbacks must be replaced or excluded, not merely disabled by expected config.

## Actual model role executor

Model owner exports `SwarmflowRoleExecutor` from `agents/role_executor.py`:

```python
executor = SwarmflowRoleExecutor(snapshot, store, settings, control, service)
await executor.chat(payload: dict) -> dict  # response shape above
```

Reads freshest usage/budget before each call; `snapshot` identity is fixed, but total usage is durable. Use actual official worker/model runtime and events, restricted built-in tools, clean role messages, bounded output/deadline and cancellation. No forced structured JSON wrapper around generated code/manuscript content. Preserve declared role and model provenance. Do not charge both callback metadata and returned core totals. Model fallback is configured/visible; personas are not independent models.

## Isolation services

Isolation owner exports `GeneratedExecutionService` from `tools/generated_execution.py`:

```python
executor = GeneratedExecutionService(settings)
await executor.run_project(payload: dict, *, workspace: Path, cancelled) -> dict
await executor.compile_latex(payload: dict, *, workspace: Path, cancelled) -> dict
await executor.preflight() -> dict
```

Execution result at minimum `{returncode,stdout,stderr,elapsed_seconds,timed_out,cancelled,artifacts:[relative paths],metrics?:dict}`; core maps this to upstream SandboxResult. Compilation returns the same status facts plus `pdf_path`, `log_path` when present. No inherited credentials, network, broad host mounts, shell escape or fallback to unisolated host execution. Program/LaTeX paths must stay within the attempt workspace. Use bounded output and stop actual owned execution handles on cancellation. Settings fields may be requested from backend owner; a default constructor may read optional fields with documented defaults until wired, without reading `.env` independently.

## Publication services and candidates

Publication owner exports `PublicationService` from `tools/publication/__init__.py`:

```python
publisher = PublicationService()
await publisher.prepare(context: dict, *, compile_document) -> dict
await publisher.verify(context: dict) -> dict
# compile_document: async (payload:dict) -> dict from controlled compiler service
```

Prepare reads the current attempt's materialized stage artifacts (revised manuscript, sources/bibliography, metrics/protocol, actual selected experiment project, figures); returns the stage-result shape including outputs and `publication_candidate`. It may use pinned converter/template resources through a documented core export. Do not manufacture data or invent project entrypoints. Produce complete sources and a standalone reproducible package with correct relative paths. Candidate build uses a new immutable directory and actual restricted compilation, not a stale existing PDF.

Candidate is JSON-compatible `{id,root,document_digest,primary_pdf_path:"paper.pdf",files:[{path,logical_path,role,sha256,media_type}],checks:[...],unresolved_issues:[...],verified:bool}`. `root` and file paths must be contained in the attempt storage. `verified` becomes true only after actual final verification, never from file existence. Backend registers candidate files and maps them to public IDs; it owns final promotion and download readiness.

`verify` receives the exact previous candidate plus current source/evidence manifests and returns a stage result/candidate receipt without changing candidate contents. Unknown citations, stale hashes, missing PDF/assets, failed compile/layout gates or unaddressed major review block final delivery. Request repairs through a typed failure/restart hint to the earliest affected source/writing stage; the backend applies approved/manual or bounded-auto routing. Final stage report/gate binds this immutable candidate. PDF, TeX, bibliography, figures and ZIP must agree.

## Dependency/config coordination

Main owns root `pyproject.toml`, `uv.lock`, `.env.example` and installs. Core should expose a local distribution path at `vendor/autoresearchclaw-core` for uv editable/path installation with packaged prompts/styles/data. Request dependencies early. Backend owner owns Settings additions; all workers must use those or explicit constructor args, never independently parse secrets. Defaults must support a real full research run while preserving user hard limits.

## Required coordination

Send coordinator concrete interface changes/dependencies before relying on them. Meaningful focused tests belong to each owner; final shared integration/check/build/browser/live research are coordinated by main. Do not revert other edits, run destructive git commands or commit from a worker. Main handles source/license notices and final specs/documentation, with owner reports describing actual final contracts.
