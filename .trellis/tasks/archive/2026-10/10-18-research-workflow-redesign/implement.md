# Implementation and validation plan

## Status and sequencing

The user approved the final plan with “按方案实施” on 2026-10-18. This is one integrated replacement of the research-to-delivery path: the stage schema, approval flow, scientific core and publication selection must ship together. Internal work streams below do not constitute independently complete user deliverables.

## 1. Freeze contracts and preserve existing records

- [x] Finalize `design.md`, stage mapping, API examples, package layout and the upstream reuse inventory against the research files.
- [x] Pin and verify the exact AutoResearchClaw source revision before incorporating source; record original license, source hash and local patches. The previously downloaded moving-branch snapshot is research evidence, not sufficient provenance for vendoring.
- [x] Take a consistent SQLite backup before testing migration; run migration tests on copied old-format fixtures.
- [x] Add explicit workflow-version selection so old eight-stage runs are not silently converted to 23 apparently completed stages.
- [x] Define the central stage catalog, stage report, approval token/decision, current-publication and deliverable DTOs before parallel implementation.
- [x] Update the authoritative backend/frontend specs where the approved requirements intentionally supersede old short-report, guided-checkpoint and optional-PDF contracts.

## 2. Implement durable orchestration and independent API

Owner: a Trellis implement worker for shared schemas, storage, service, API and workflow orchestration; no other worker writes those files concurrently.

- [x] Persist stage attempts, input/output versions, reports, approvals and requested revisions.
- [x] Implement atomic result/report/gate/event persistence, explicit approve/revise actions, idempotency and stale-version rejection.
- [x] Release the worker when a run waits for a user; avoid blocking other queued runs.
- [x] Make pause, resume, cancellation, interrupted-stage recovery and service restart preserve the pending approval semantics.
- [x] Expose stage catalog, reports, pending approval, final deliverable projection and separate process/history endpoints through documented REST/SSE contracts.
- [ ] Preserve secret redaction, provider usage accounting, safe artifact resolution and complete scientific evidence.
- [x] Add meaningful transaction/state/API regressions, including changes requested at more than the experiment-plan stage.

## 3. Adapt the upstream scientific core

Owner: a Trellis implement worker for the pinned upstream core and adapters. Coordinate interface changes with the orchestration owner; do not edit their shared schemas.

- [ ] Prove a trusted per-stage core subprocess with typed private IPC to parent-owned Swarmflow/tool services, no worker credentials/SQLite writes, bounded termination and current-only dependency materialization; then integrate the actual 23 stage implementations through those ports.
- [ ] Route all research model calls through real official Swarmflow workers and the existing usage/fallback accounting boundary.
- [ ] Preserve real literature strategies/collection/screening/extraction, synthesis, hypotheses, experiment design/code/refinement and evidence-based research decisions.
- [x] Run generated experiment and figure code through a controlled CPU-only execution environment with bounded resources and mounted run inputs; remove host-execution fallbacks and credential exposure.
- [ ] Validate generated results against structured metric/provenance contracts; keep the earlier deterministic tabular runner as a supported tool rather than the universal research engine.
- [ ] Bound retries, experiment refinement, research pivots and review loops; report unmet quality or exhausted budgets truthfully.
- [ ] Test representative stage inputs/outputs and control flow with fixtures, then exercise real framework calls and generated-code execution during integration.

## 4. Implement publication and final packages

Owner: a Trellis implement worker for publication tooling/templates and its tests. Request dependency changes from the dependency owner rather than editing the root lock concurrently.

- [ ] Use evidence-backed outlines and section-level writing, multiple review perspectives, revision responses and repeatable quality assessment.
- [ ] Replace the short Chinese-report target with a substantive full-paper writing profile; validate content coverage without padding, duplicated tables or ungrounded citations.
- [ ] Normalize citation keys, render readable in-text citations linked to the bibliography, preserve inspected source scope, and reject unresolved references.
- [ ] Render proper mathematics, selected result tables, multiple figures and supplementary material through deterministic templates.
- [ ] Compile PDF with restricted LaTeX execution; inspect compile logs, cross references, extracted page content/order and rendered pages. Failed compilation or blocking layout/citation checks prevent final publication.
- [ ] Produce a clean final package with the paper at the root, source, code, data, figures, reproduction instructions and a compact manifest; atomically consume final approval, promote the exact validated candidate, mark completed and append events.
- [ ] Keep stage-23 verification read-only on candidate contents. Route needed repairs through the earliest affected source/writing stage, invalidate previous candidate checks and approvals, then recompile/reverify/reapprove all re-executed stages. Cover this and finalization crash/retry races with regression tests.
- [ ] Keep drafts, diagnostics, intermediate artifacts and older revisions accessible through process/history without mixing them into the default final package.
- [ ] Update the verifier so a missing manuscript PDF or unresolved citation is a failing check, not a warning.

## 5. Connect the replaceable frontend

Owner: a Trellis implement worker for `frontend/**` after the backend contract is frozen.

- [x] Consume the backend stage catalog and reports; show eight phase groups with all 23 real stages available.
- [x] Offer automatic and manual modes with accurate descriptions; show explicit approve and request-changes actions for the persisted pending gate.
- [x] Show stage outcome, produced work, limitations and the effect of requested changes before continuation.
- [x] Make the paper view default to the current PDF with an obvious download action; keep source downloads secondary.
- [x] Present a small final-deliverable list and a separate process/history view. Do not reconstruct current/obsolete selection independently in React.
- [x] Preserve race-safe snapshots, stable SSE subscriptions, accessible controls and usable desktop/mobile layouts.
- [x] Retain the present visual foundation; a complete visual redesign is outside this task.

## 6. Integrated quality gate

Run once the integration is ready; repeat only checks affected by subsequent fixes.

```bash
.venv/bin/ruff check backend tests scripts
.venv/bin/pytest -q
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

- [x] Dispatch a Trellis check worker with the approved PRD/design and curated check manifest. Verify requirements and evidence, not only code style.
- [ ] Run an API-only automatic research end to end with the configured real model and CPU experiments, then validate the downloaded final package.
- [ ] Exercise every manual gate with a client; request changes on literature, experimental work and writing, verify changed outputs, and test recovery across a real service restart without accidental approval.
- [ ] Use a browser to check stage reporting, approve/revise controls, PDF preview/download and final/history separation at desktop and mobile sizes.
- [ ] Reproduce the exported experiment independently from the repository, comparing deterministic outputs and documenting environment-sensitive fields.
- [ ] Compare the real paper against a declared AutoResearchClaw exemplar and at least one isolated same-topic/model/resources paired run beyond the old fixed classification matrix: section substance, methods/baselines, analysis, citation placement, figure/table communication and layout. Preserve both PDFs/evidence, report differences and fix material regressions. One pair does not establish broad parity.
- [ ] Record actual versions, model, resource use, calls, measured results, checksums and validation limitations in the task validation report.

## 7. Delivery and close-out

- [x] Update setup, architecture, usage, API and third-party attribution documentation to match actual incorporated components and runtime requirements.
- [ ] Publish a concise application deliverables index whose first item is the new paper PDF; preserve previous sample outputs as identifiable historical examples.
- [ ] Complete spec updates and review the full diff for accidental secrets, generated dependency/cache files and unrelated modifications.
- [ ] Follow the Trellis commit/finish steps only after the required checks and acceptance work pass. Archive this task only when the requested outcome is actually delivered.

## Rollback points and material risks

- Migration must be additive and tested on old data. Preserve a backup and the legacy run interpreter until compatibility is verified.
- Keep the new scientific core behind a workflow-version boundary during development; a failed upgrade must not corrupt existing runs or publish partial new outputs.
- A source-port mismatch, uncontrolled generated-code execution path, framework bypass, unresolved citation, missing PDF or unaddressed major review issue blocks the corresponding release gate.
- Approval/worker persistence and publication promotion require transaction-level tests; frontend-only click tests are insufficient.
- Upstream feature breadth does not establish scientific parity. Real generated artifacts and explicit comparison evidence remain required.

## User scope correction (2026-10-18)

The user explicitly canceled autonomous paid automatic/manual/comparator trials
because of token cost and unnecessary validation. Do not resume them or start
replacement research/benchmark runs without a new explicit request. Preserve
existing outputs and charged/unknown usage as history. The latest product
configuration is exactly `gpt-5.6-terra` with `reasoning_effort=xhigh`; the prior
request for `gpt-5.5` is superseded. Limit remaining work to required application
configuration/request forwarding, the confirmed small usage-accounting repair,
and focused local checks. Do not add speculative defensive layers or expand
acceptance infrastructure.

Earlier real-paper/paired-research acceptance plans are no longer authorization
to spend model tokens. Product scientific quality has not been demonstrated by
a completed new research paper; keep that limitation honest without continuing
paid validation. Auto and manual use the same engine, differing only in explicit
stage approval. Normal research is driven by the application backend.
# Latest execution scope — 2026-10-18 17:10 UTC

Continue existing automatic run `22c963d8e2ff4a06953a1298b26df3fd` in the live workbench using `gpt-5.6-terra` and `xhigh`; keep completed work, usage and original limits. No additional comparison/manual duplicate or broad implementation/check cycle is requested. Source copy stays paused. See `validation/acceptance-audit.md` and `.tmp/single-research-resume.json`.

## User-requested service deployment and closeout — 2026-10-18

The user now requests systemd persistence, Trellis completion and remote Git push.
Install/enable the frontend unit alongside the already managed API; preserve the
active API process and research. Run local commit checks, record the remaining
scientific limitation, commit this implementation, archive the development task,
record the session, and push the current feature branch. Earlier unchecked paid
acceptance items are historical scope, not authorization to launch extra studies
or a reason to defer this explicitly requested closeout.
