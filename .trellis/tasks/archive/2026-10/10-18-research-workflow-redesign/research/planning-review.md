# Research: final planning contract cross-check

- Query: Check current design and implementation plan against durable approval research and the user's automatic/manual, publication and compatibility requirements.
- Scope: internal; reviewed only task `design.md`, `implement.md` and existing `research/stage-approval-api.md`, without re-inspecting product code.
- Date: 2026-10-18

## Findings

Overall assessment: the main design is coherent and covers the material workflow requirements. It explicitly preserves 23 stage boundaries in both modes; persists reports and approval identity; releases the queue during human waits; distinguishes engine waiting/interrupted/completed outcomes; prevents resume/reconnection from approving; supports cancellation without live control; binds idempotent decisions to revisions/executions; and chooses legacy read/download plus explicit clone into all-pending new stages. No material contradiction was found between those choices and the implementation plan.

Two publication decision details should be made explicit before implementation:

1. **Final approval and publication promotion are one transaction.** The design separately states that final approval completes only if publication requirements pass and that readiness requires final approval. Specify the atomic order to avoid circular checks or partially visible final state: revalidate the pending final execution and immutable candidate checks; consume its exact token; promote that execution/revision's manifest to ready; mark the run completed; append decision/publication/completion events. All changes commit together. Automatic final completion follows the equivalent promotion transaction with `not_required` approval. Cancellation or a superseding revision must defeat the entire transaction. Crash/retry tests must prove there is no ready-but-unapproved or approved-but-lost-finalization state.

2. **Stage 23 cannot certify a PDF whose source it changed after stage 22.** The design orders candidate compilation before final citation verification but does not explicitly state whether final verification may repair citations or edit the manuscript. Choose a read-only final verifier, or route any repair to the responsible source/revision and export stages, invalidate the previous candidate and affected approvals, recompile, and verify the new immutable candidate. In manual mode, every re-executed affected stage needs a new report/approval. Never promote the old stage-22 PDF after verifying modified source text. Add a regression with a final citation repair to demonstrate that the promoted PDF, source, reference checks and checksums describe the same version.

Related clarification, naturally covered while implementing routing: a stage-15 pivot or quality-gate back-edge must invalidate the registry dependency closure and old approvals/publication before queued re-execution; persist that routing only after the originating manual report is approved. The current documents specify routing and general invalidation separately, so connecting them explicitly will prevent stale completed stages from surviving a loop. This does not add scope.

### Files reviewed

- `.trellis/tasks/10-18-research-workflow-redesign/design.md` — catalog, durable controls, API, publication promotion and selected legacy compatibility.
- `.trellis/tasks/10-18-research-workflow-redesign/implement.md` — ownership, orchestration/publication ordering and integrated checks.
- `.trellis/tasks/10-18-research-workflow-redesign/research/stage-approval-api.md` — detailed state/command contracts used as the cross-check basis.

### Related specs and external references

The applicable backend/frontend executable contract specs are identified in `stage-approval-api.md`; no additional source or external reference was needed for this planning review. Exact model, paper layout and sandbox choices were outside this focused review.

## Caveats / Not Found

Coordinator resolution: the reviewed design now explicitly requires one final approval/publication/completion transaction, immutable candidate identity/receipts, read-only stage-23 verification with repairs routed through affected stages and new approvals, and dependency invalidation before loop re-execution. The implementation plan includes finalization crash/retry and post-citation-repair regressions. These clarify existing acceptance requirements without changing the user-visible scope.

- This is a review of planning artifacts as read on 2026-10-18; main-session edits may subsequently resolve these details.
- Implementation and actual recovery/publication behavior have not been tested in this planning-only review.
