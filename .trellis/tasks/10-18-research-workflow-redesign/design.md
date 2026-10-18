# Research workflow redesign: technical design

## Decision and boundaries

Adapt a pinned, versioned AutoResearchClaw scientific core through explicit stage, model and sandbox interfaces. Preserve the implemented research work instead of recreating a shallow 23-step sequence around the old classification runner. ResearchPilot remains the only owner of scheduling, durable run state, human approval, revisions, current artifacts and public APIs. Official `openjiuwen==0.1.19` Swarmflow remains the actual model/role execution runtime.

Do not embed the upstream CLI/server/runner/HITL as a second scheduler. Incorporate the required MIT-licensed core modules, prompts/templates and resources with their provenance and notices; exclude unrelated upstream web, voice, messaging and third-party-agent integrations. Commit `be4ba4755bf1b52220f25e13b2293b5956590070` has now been verified through the public commit record and fixed-commit archive; all 356 researched core files match exactly. See `research/source-preflight.md` and `upstream-provenance.json`. Incorporation must still preserve notices and a local patch inventory.

The backend and frontend deploy independently. React consumes documented REST, SSE, stage metadata and artifact URLs; it does not select the next stage, decide approval validity or choose current publication files.

```text
React UI / API-only client
  -> FastAPI commands, snapshots, reports and SSE
  -> ResearchService + SQLite: sole durable state and scheduling owner
  -> versioned scientific-core stage adapter
       -> Swarmflow model/role adapter -> configured model provider
       -> controlled experiment adapter -> isolated CPU code execution
       -> publication tooling -> validated candidate PDF/source/package
  -> atomic final-publication manifest -> readable/downloadable deliverables
```

This is a single integrated task because new stage outputs, approval identity and final-publication selection depend on the same versioned state contract. Implementation work can be delegated by module ownership after those contracts are frozen.

## Workflow catalog

New runs use `workflow_version=autoresearchclaw-23-v1`. A central backend registry defines stage key, upstream number, phase, title, executor, dependencies, input/output contracts, validation and report builder. Expose this registry through `GET /api/workflow`. Display eight phase groups without merging the 23 execution/approval boundaries.

| # | Canonical stage key | Required substantive output |
| --- | --- | --- |
| 1 | `topic_init` | Research goal, scope and available resource profile |
| 2 | `problem_decompose` | Prioritized research questions and problem tree |
| 3 | `search_strategy` | Search strategies, queries and source plan |
| 4 | `literature_collect` | Retrieved and deduplicated source candidates |
| 5 | `literature_screen` | Selected sources with inclusion/exclusion reasons |
| 6 | `knowledge_extract` | Source-grounded knowledge cards with inspected text scope |
| 7 | `synthesis` | Evidence synthesis and explicit research gaps |
| 8 | `hypothesis_gen` | Testable hypotheses and their evidence basis |
| 9 | `experiment_design` | Executable design, baselines, ablations, metrics and protocol |
| 10 | `code_generation` | Generated experiment project, specification and validation |
| 11 | `resource_planning` | Bounded CPU/time/model-call execution schedule |
| 12 | `experiment_run` | Actual run outputs, measurements, logs and provenance |
| 13 | `iterative_refine` | Recorded code/experiment refinements, reruns and final project |
| 14 | `result_analysis` | Measured comparisons, figures, uncertainty and limitations |
| 15 | `research_decision` | Evidence-backed proceed/refine/pivot decision |
| 16 | `paper_outline` | Section-level argument, evidence, figures and citation plan |
| 17 | `paper_draft` | Complete manuscript generated in bounded section-writing calls |
| 18 | `peer_review` | At least two review perspectives with actionable findings |
| 19 | `paper_revision` | Revised manuscript and disposition of review findings |
| 20 | `quality_gate` | Content, evidence and review quality results; blockers enforced |
| 21 | `knowledge_archive` | Reproduction/provenance index and research retrospective |
| 22 | `export_publish` | Compiled candidate PDF, sources, figures and reproduction package |
| 23 | `citation_verify` | Final reference/claim checks and a validated publication manifest |

The retained stage name `export_publish` means local candidate export only. No external submission or publication is performed. Stage 22 cannot make a run complete: stage 23 and its manual approval, when applicable, must finish before candidate files become final deliverables. Citation checks run during writing as well; final verification is not the first time unknown references are detected.

Stage 15 may route back to hypothesis/refinement according to the preserved upstream logic. Quality/review findings may route back to writing/revision. Persist routing decisions and iteration counters; do not derive the next action from array position alone. In manual mode a valid routing decision is applied only after its report is approved. In the same routing transaction, invalidate the destination's dependency closure, old downstream approvals and publication selection before queueing the destination. Repeated execution gets a new execution/report/approval identity even when the stage key is unchanged. Configure bounded retry/refinement/pivot/review limits; exhausted limits produce recoverable blocked/failed work, never fabricated success.

## Scientific-core and framework adapters

The stage adapter receives an immutable context containing run/revision/execution identity, resolved input manifest, effective user instructions, language, limits, cancellation token and attempt-specific workspace. It returns validated output candidates, routing decision, resource usage and a report. It cannot mutate application run status or select public deliverables.

Use the upstream stage implementation dispatch with injected model and sandbox ports; the unmodified upstream executor constructs its own model client and cannot be called blindly. A fork/patch inventory must document each compatibility change. Import/resource paths and required transitive modules must be reproducible from the packaged application, not `/tmp`.

All core model calls, including code, review and figure-generation calls, pass through the Swarmflow adapter. Preserve actual model fallback and response-level token/request accounting. Native framework events remain evidence of execution, not authority for application stage transitions. Every changed input uses a fresh framework execution identity. No fallback to upstream direct provider calls or enabled built-in host execution is permitted.

Run one trusted core subprocess per stage attempt, with a clean environment and a private attempt directory. It receives no model credentials or SQLite write access. Typed private IPC carries model requests to the parent Swarmflow host and tool requests to parent-owned execution services. Separate framed protocol messages from logs; validate operation, stage/attempt identity, payload and artifact containment. The parent owns all provider accounting and execution handles, applies overall and per-operation deadlines, and kills/reaps the worker and owned children when cooperative abort times out. This also resets upstream domain/skill globals between attempts. A thread bridge is acceptable only for the compatibility probe, not production cancellation.

Materialize only valid selected dependency artifacts into the worker's upstream-compatible stage directory layout. Upstream code searches stage folders by glob; historical revisions must live outside that search root. On pause/cancel or revision change, prevent subsequent calls and quarantine late files; fence every result commit against current revision/execution/control intent. The compatibility probe must prove this exact port boundary before the full core is integrated.

Retain finite, explicit run budgets, and provide a full-research preset appropriate for the multi-call stages instead of silently disabling required work to fit the old 24-call/80,000-token default. Account every role call and repair attempt, expose the estimate and limits before starting, and stop recoverably if exhausted. Calibrate the preset during the adapter smoke run; limits selected by a user remain hard ceilings.

### Experiment execution

The old Wine/Digits/CSV classification tool remains an available deterministic research tool. It is no longer the only possible research plan. Support the upstream generated CPU experiment project and real refinement loop within available resource/data constraints. Unsupported GPU or physical work is reported honestly; do not silently translate an unrelated topic into the old classification problem.

Use a controlled CPU-only container execution adapter for generated experiment, repair-validation and plotting code. The host Docker server was verified as version 29.2.1; a harmless isolated `bwrap` command also succeeded. These probes demonstrate host capability, not a completed production sandbox. The container image, dependencies, mount policy and cancellation/resource behavior remain implementation work.

The execution environment receives an explicit input directory, writable attempt output directory and dependency image. It receives no provider credentials, project `.env`, host home, Docker socket or arbitrary host mounts. Apply CPU/memory/process/time limits and no experiment network by default. Data retrieval and dependency preparation are separate controlled service operations. Remove every upstream local-host subprocess/exec fallback, including generated figure code, automatic host package installation, hardware-probe installation and optional external code-agent launchers. Failure to prepare isolation produces an actionable error, never an unsafe fallback.

Generalize measurements to named metric records with run/config/data provenance, units, aggregation/statistical method and stable IDs. Preserve exact raw results and computed summaries. Writing/review cite these records. Do not claim statistical significance unless a recorded valid analysis computed it; do not infer truth from a model-written JSON file or a number matching any unrelated value.

## Durable state and stage reports

Retain SQLite as the authoritative store and add versioned, idempotent migrations. Add run `workflow_version`, `state_version` and durable control intent. Add stage executions, approvals and idempotent commands; retain existing run/revision/event/artifact history.

`StageReport` contains `id`, `stage`, `execution_id`, `revision_id`, `summary`, `findings`, `changes_from_previous`, `limitations`, `checks`, `artifact_ids`, `next_stage` and `created_at`. Reports contain complete scientific summaries; diagnostic-event truncation must not truncate them.

`StageApproval` binds a unique opaque `id` to exactly one stage execution, report and revision, with `pending|approved|changes_requested|superseded|cancelled` status and timestamps. Automatic mode uses `approval_status=not_required`; it must not record a fictitious human approval.

Each snapshot exposes `state_version`, `pending_approval`, stage reports/actions and a backend-generated deliverables projection. Snapshot construction reads a consistent database transaction. The UI never reconstructs a pending prompt from a limited recent-event list.

### Atomic boundary

After a stage executes, verify required outputs and immutable files. In one SQLite transaction, fence the result against active revision/execution/control intent; register artifacts; save result/report; create the manual approval or complete the automatic stage; advance state version; append ordered events. Unregistered files after a crash remain invisible to snapshots and exports.

Approval/revise commands use a transaction and idempotency record. The same key and request returns the recorded outcome without duplicate enqueue, revision or events. A different request under the same key returns a conflict. Durable queued state is discoverable after a crash between the commit and in-memory enqueue.

### Modes and controls

- `auto`: execute and validate each stage, save its report, then follow the persisted routing decision without routine human prompts.
- `manual`: execute and validate the stage, save its report, enter `waiting_for_user`, and release the queue worker. Do not keep a process/model waiting for user input.
- Approve: consume the exact pending approval, mark that result eligible for downstream work, and enqueue the next stage once. Final approval completes only if publication requirements pass.
- Request changes: require an instruction, resolve the old gate, create a revision, invalidate that stage and dependants, rerun the same stage with feedback, and create a new gate. Repeated revisions remain possible.
- Resume: continue interrupted computation or restore a paused pending gate; never synthesize approval. A resume command while awaiting an unpaused gate returns `stage_approval_required`.
- Pause/cancel: durable intent wins against late result commits. Cancel works from queued, paused and waiting states even without an active in-memory control object.
- Service restart: retain the exact pending report/token without a model call; interrupted computation is recoverable through explicit resume. A waiting run must not block other runs.

Use an explicit runtime outcome for waiting/interrupted/completed work. Remove the current rule that every ordinary engine return implies completed. Completion requires validated workflow traversal, no pending gate/control/change, and a ready current publication.

Input changes invalidate the registry-declared dependency closure, including pending/previous approvals and the current-publication selection. Valid unaffected upstream artifacts retain their original provenance and may belong to an earlier revision; do not filter them out solely because their revision differs from the active revision.

## Public API and frontend contract

Keep existing run, dataset and artifact URL concepts. New commands and projections:

| Endpoint | Contract |
| --- | --- |
| `GET /api/workflow` | Versioned stage/phase catalog, modes and capabilities |
| `GET /api/runs/{id}` | Consistent snapshot with reports, pending gate, actions and deliverables |
| `GET /api/runs/{id}/stages/{stage}` | Current report/execution/gate and history links |
| `POST /api/runs/{id}/stages/{stage}/approve` | Exact gate approval |
| `POST /api/runs/{id}/stages/{stage}/revise` | Feedback and same-stage regeneration |
| `GET /api/runs/{id}/deliverables` | Current named deliverable selection and readiness |
| `GET /api/runs/{id}/artifacts?view=history` | Process artifacts and past revisions |
| `GET /api/runs/{id}/export` | New workflow: clean current final package, blocked if not ready; legacy: preserved historical export |
| `GET /api/artifacts/{id}` | Safe registered-file serving, explicit inline/download behavior |
| `POST /api/runs/{id}/clone` | Explicit new run from old topic/settings with linked provenance |

Approve body: `{approval_id, expected_revision, execution_id, idempotency_key}`. Revise adds `instruction`. Return a documented command envelope containing replay status and the latest run snapshot. All action errors use the existing typed `{error:{code,message,recoverable}}` format. Reject stale/wrong-stage/wrong-execution tokens and decisions after cancellation. User approval cannot override missing outputs, fabricated evidence or deterministic publication blockers.

Accept `guided` as an input alias for canonical `manual` on new runs. Extend explicit interventions to registry-defined restart stages with the same durable revision/invalidation semantics. The old raw-artifact API remains documented as process/history access; the default UI and final export use only the publication projection.

SSE retains numeric monotonic per-run sequence IDs and string event revision IDs. Add report/approval/changes/publication events with stable identifiers. Replay does not trigger commands. Support `after` and `Last-Event-ID`, using the maximum valid supplied cursor. The complete report is retrieved from the snapshot/report API.

Provide one configurable frontend API origin used by REST, SSE and artifact URLs, and explicit backend CORS origins/methods. No model secrets enter the client. Keep OpenAPI examples and `docs/api.md` sufficient to build another frontend or an API-only client.

React renders the supplied stage groups/reports/actions and two clear decision buttons. It refreshes on conflicts and compares run/state version when accepting async responses. PDF is the primary paper preview and download. Final outputs and process/history are separate views. Preserve the visual foundation; this task does not define a new branding/layout system.

## Paper depth, references and typesetting

Preserve the upstream outline, multiple writing passes, peer review, revision and quality stages. Writing uses the complete relevant evidence with explicit source/result locators; retrieval must not silently chop JSON strings or omit evidence needed for a claim. Persist section inputs and revision decisions in process records.

The full-paper profile targets approximately 4,500–6,500 English body words, or a separately evaluated substantial Chinese manuscript profile around 8,000–12,000 body characters. These are configurable writing targets, not permission to pad a paper or fabricate work. Measure prose separately from references, long raw tables, code listings and appendices. Evidence insufficient for a substantive paper must surface as a quality gap requiring research/revision.

A complete argument includes problem/motivation, relevant prior work and gap, reproducible method, baselines/ablations appropriate to the question, actual results and uncertainty, limitations, discussion and conclusion. At least two review perspectives assess scientific support and communication. Required major corrections must be addressed before final delivery; source identity and claim support remain distinct facts.

Normalize citation IDs and bibliography keys centrally. Render numeric/author-year citations consistently with the selected template, including links in the reading view. Verify every cited key resolves and every factual citation claim is bounded by the actual inspected abstract/full text. Fail unknown references and unresolved LaTeX citation/cross-reference markers. Do not manufacture extra references to meet a count.

Use deterministic paper templates and structured manuscript content for headings, mathematics, citations, tables, captions and figure placement. Do not escape valid mathematical expressions into literal prose, run arbitrary model-supplied TeX commands, or include only the first figure. Show selected main results in the body and full grids/raw records in supplementary material or the experiment package.

Compile in a restricted document workspace with shell escape disabled and required fonts/styles packaged or provisioned reproducibly. Validate compiler exit status, final file, unresolved references, layout overflow and page content; visually inspect rendered representative pages and the complete final sample. Template choice may follow the language/domain profile; do not claim association with a conference or acceptance by a journal.

## Final publication manifest and package

Artifact metadata distinguishes logical role, execution identity, current validity and visibility (`deliverable|process`). A publication manifest selects explicit artifact IDs for the paper, sources, code, results and figures from validated dependencies. One backend selector serves snapshot, deliverables API, preview and export.

Publication states are `unavailable|draft|blocked|ready`. Each immutable candidate has an ID bound to its document, source-registry, evidence, template and asset hashes, execution/revision, PDF hash and gate receipts. The stage report and final approval refer to this exact candidate. Candidate PDFs may be previewed as drafts before the final gate, but cannot appear as the final paper. A source/input revision clears or supersedes the current publication selection immediately. Preserve previous files only through history.

Stage 23 verifies the current candidate without modifying its manuscript, bibliography or assets. If repair is needed, return actionable findings and route through the earliest affected source/writing stage, invalidate the old candidate/receipts/approvals, then repeat export and final verification. In manual mode each re-executed affected stage receives a new report and approval. Never verify edited sources against an older PDF. This deliberately replaces upstream's in-place final citation cleanup with a traceable repair cycle.

The default archive is compact and reproducible:

```text
paper.pdf
paper-source/        # manuscript source, bibliography and required styles
code/               # actual experiment project and reproduction entry point
data/               # permitted inputs, measurements and analysis outputs
figures/            # final plots and publication formats
README.md           # paper overview and exact reproduction commands
manifest.json       # selected files, checksums, versions and provenance
```

No revision directory trees, superseded manuscripts, provider diagnostics, writer prompts or internal workflow JSON belong in the default final package. Those remain available from process/history. Data rights/restrictions still apply: when inputs cannot be redistributed, the package records legitimate retrieval steps instead of claiming standalone completeness.

Before finalization, require the current PDF, compile/citation/evidence gates, addressed major review findings and required reproduction files. Missing required files fail export rather than being silently skipped. Stage 23 validates the immutable candidate and its receipts. For manual final approval, one transaction revalidates the candidate/current execution/revision and absence of cancel/superseding change, consumes the exact approval, promotes its manifest to ready, marks the run completed and appends approval/publication/completion events. Automatic completion uses the same transaction with approval not required. Do not require an already-ready manifest before consuming final approval, or commit approval separately from publication. Crash/retry tests must prove there is neither ready-but-unapproved output nor an approved decision whose final publication was lost.

## Compatibility, rollout and rollback

Use additive database migrations and a tested backup. Existing runs become `legacy-8-v1`, retain their actual eight-stage history and remain readable/downloadable. Do not mark newly introduced stages complete from old results. Old final outputs may be shown as legacy drafts with their existing validation facts, not newly certified full-paper outputs.

Choose explicit clone/upgrade for further research on legacy runs: reuse topic/settings/data references in a linked new run, with all 23 stage states pending. Legacy resume/intervention returns an actionable `legacy_workflow_requires_upgrade` response; no silent execution in the new engine. This avoids maintaining two changing scientific engines while preserving the user's old outputs. Expose the compatibility behavior in documentation and the UI before rollout.

Develop and validate the new workflow behind its version boundary. Only switch new-run default once integration checks pass. Keep migration backup and source revision pinned for rollback. Do not switch the running demo service or replace its examples until the new real sample and browser/API checks succeed.

## Validation and limitations

Detailed execution/check ownership is in `implement.md`. Required evidence includes transaction/race/migration tests, all manual gates, real service-restart recovery, API-only operation, actual Swarmflow calls, isolated generated CPU experiments, independent exported-code reproduction, PDF compilation/render review and a clean final archive.

Compare the generated paper against the local upstream showcase PDFs as explicitly labeled exemplars of structure/layout. Also require at least one paired run on a prespecified feasible CPU topic beyond the old fixed classification matrix, with recorded versions, topic, language, data/resources, model and comparable budget. Run the upstream baseline in a separate isolated environment so its host-execution fallbacks cannot affect the application host. Keep both PDFs and evidence, score scientific support/reproducibility separately from structure/presentation, and fix material regressions. One pair is initial acceptance evidence, not proof of universal noninferiority. Template matching, page count, richer prompts and code tests alone cannot establish scientific parity; report the baseline type and remaining gaps.

Implementation research reports supply source anchors and compatibility patch details. Host isolation availability has been probed; production isolation, all core model-path coverage and generated-paper quality still require implementation and actual validation. No product code has been changed during this planning phase.
