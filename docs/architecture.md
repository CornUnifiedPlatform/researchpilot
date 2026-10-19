# Architecture

ResearchPilot separates a replaceable React client from a durable research API.
The backend runs the pinned AutoResearchClaw scientific stages through the actual
openJiuwen 0.1.19 Swarmflow model runtime.

```mermaid
flowchart TD
  UI[React or API-only client] -->|REST and SSE| API[FastAPI / ResearchService]
  API --> DB[(SQLite state, approvals, events)]
  API --> CORE[One trusted core process per stage attempt]
  CORE -->|Private framed IPC| PORTS[Parent-owned model and execution ports]
  PORTS --> SWARM[Official openJiuwen Swarmflow workers]
  PORTS --> CPU[Restricted CPU / LaTeX container]
  PORTS --> PUB[Publication preparation and read-only verification]
  PUB --> FILES[Immutable PDF and clean reproduction package]
  FILES --> API
```

## Ownership and stages

SQLite is the only scheduler/state authority. The core has no provider credentials,
SQLite writer or independent workflow scheduler. Each stage attempt receives the
selected current dependencies and effective feedback in a private workspace. A
bounded, length-framed private pipe carries model, generated execution and
publication requests to the parent. The adapter checks file identity and hashes
when materializing dependencies; obsolete attempts remain attributable history.

The 23 upstream stages are grouped as scope (2), literature (4), hypotheses (2),
experiment design (3), experiment execution (2), analysis (2), writing (4), and
finalization (4). `backend/researchpilot/workflow.py` owns their public order and
`GET /api/workflow` supplies it to clients. The stages include real retrieval,
screening, knowledge extraction, hypothesis generation, generated experiments,
refinement, research decisions, section writing, peer review and revision.

All model requests use the official Swarmflow worker/model path. Role calls preserve
full upstream messages and raw code/manuscript responses through the framework's
input transformation extension. Provider request/response callbacks feed a durable
request ledger, including retries and actual model provenance. Reservations bound
requests; recorded token usage comes from provider response metadata. Configured
fallbacks are visible and do not relax scientific checks.

Each role reads `budgets.model_timeout_seconds` from the current persisted task
settings (default 900, range 60–1,800). One deadline bounds SDK transport,
stream first/idle waits, worker completion and the outer role wait, including
retries and configured fallbacks. It does not consume experiment CPU allowance.
Changes apply to the next role; a separate watchdog keeps pause/cancel responsive.

## Manual decisions and revisions

Automatic mode schedules the next stage after validation. Manual mode atomically
persists a report and exact-result approval token, then releases the worker. Waiting
is durable state, not an in-memory conversation. The approval binds run revision,
stage execution, report and, at finalization, publication candidate.

Approve/revise commands require an idempotency key. Changed or superseded tokens
conflict. A revision invalidates the affected stage, downstream work and current
publication; unaffected upstream artifacts can remain inputs. Late results cannot
commit over a newer revision or cancellation. Resume, page reconnection and service
restart never consume an approval. The final decision and verified publication
promotion are one transaction with completed status and ordered events.

## Generated execution and evidence

Generated Python and document compilation use the parent-owned Docker service.
Containers have no network, credentials, capabilities or writable host project;
input/root filesystems are read-only, work storage is bounded, and CPU, memory,
process count, wall time and output sizes are limited. Owned containers are stopped
on cancellation. There is no unisolated fallback. The image recipe and pinned
scientific dependencies live in `deploy/containers/`.

Experiments use CPU and may use generated synthetic data or selected local inputs.
The original fixed Wine/Digits classification tool remains available as a bounded
tool; it no longer defines every research question. Raw measurements, executable
project, resource/image identity and selected data are retained for reproduction.
Source identity and inspected abstract/full-text scope are separate from claim
support. Unsupported claims, fabricated sources and missing measurements cannot
be repaired by merely approving a stage.

## Publication and artifact access

Stage 22 prepares a new immutable candidate: manuscript, bibliography, figures,
PDF, code and data. Publication validates citation resolution, source/evidence
contracts, review issues, document compilation and layout. Stage 23 verifies the
exact candidate read-only. Repairs return to the affected stage and require fresh
compilation, checks and manual approvals where applicable.

One backend publication projection drives snapshot, PDF preview, final-file list
and export. Process/debug files and prior revisions live in history. Clients use
registered artifact URLs and never infer filesystem paths. Final ZIP contents are
`paper.pdf`, `paper-source/`, `code/`, `data/`, `figures/`, `README.md` and
`manifest.json`. A missing or altered required file blocks export.

## Compatibility and configuration

Additive migrations mark existing runs `legacy-8-v1` without inventing results for
new stages. Historical papers/archives remain readable. Further research requires
an explicit linked clone with all 23 stages pending. Preserve a consistent SQLite
backup before rollout; run validation against separate data before restarting the
live service.

Only `Settings` reads `.env`/environment credentials. The browser receives public
readiness/configuration, not secrets. One `VITE_API_ORIGIN` handles REST, SSE and
artifact requests when the frontend is hosted separately; backend CORS origins are
explicit. See [API contract](api.md), [deployment](../deploy/README.md) and
[third-party notices](../THIRD_PARTY_NOTICES.md).
