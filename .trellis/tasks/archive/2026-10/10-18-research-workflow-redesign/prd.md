# Research workflow and publication deliverables redesign

## User-requested closeout — 2026-10-18

The latest instruction is to persist both frontend/backend with systemd, finish
the Trellis workflow and commit/push the existing implementation. This explicitly
authorizes closing the development task while the single resumed study continues
in the application. Archive status is not a claim that the new study has produced
a paper or that scientific quality matches AutoResearchClaw. Keep that unresolved
result visible in the closure record; do not start extra paid validation runs.

## Goal and user value

Deliver the research process and usable paper/code outputs expected from AutoResearchClaw, with Dr. Claw-style participation throughout the process and real openJiuwen/Swarmflow integration. Users must readily find and read their final PDF, understand each stage, and approve or revise every stage in manual mode. The frontend must remain replaceable through a documented backend contract.

## Confirmed requirements

- The user rejected the earlier reduced workflow, short manuscripts, Markdown-first presentation, unreadable inline citations, and mixed final/intermediate/obsolete artifact listing.
- The user approved task creation/planning and then explicitly approved the final implementation plan with “按方案实施” on 2026-10-18. Implementation is authorized.
- R1: Use AutoResearchClaw's 23 substantive research stages and artifact contracts as the baseline, grouped into eight display phases. Preserve literature screening/extraction, synthesis/hypotheses, generated CPU experiment code and refinement, outline, peer review, and revision. Topic/data choice must no longer be restricted to the old Wine/Digits classification matrix; unsupported resource/domain requests remain explicit.
- R2: Automatic and manual modes run the same research process. Automatic mode proceeds without routine approval prompts. Manual mode pauses after every stage, reports findings, outputs, checks, limitations and changes, accepts repeated changes/reruns, and proceeds only on explicit approval of the latest result. Reconnect, resume and service restart must not imply consent; waiting must not block other runs.
- R3: The primary paper deliverable and default reading/download experience is a professionally typeset PDF with rendered in-text citations, corresponding references, figures, tables, and equations. Preserve English and Chinese paper support. Markdown and LaTeX may remain source formats. PDF failure must not count as complete publication delivery.
- R4: Manuscript depth must come from literature grounding, substantive experiments/analysis, section-level writing, review, and revision. Remove the 2,000–3,500 Chinese-character brief-report target. Require a complete research argument and resolution of major review findings. Compare actual outputs against a recorded AutoResearchClaw exemplar and at least one same-topic/model/resources paired run; page counts and code tests alone do not establish paper quality.
- R5: The default deliverables view and package clearly identify the final paper, paper sources, reproducible experiment code, results, and figures. Intermediate files, failures, and superseded versions belong in a separate process/history view.
- R6: Research execution, approvals, revision effects, evidence, and output selection are backend responsibilities exposed through stable REST/SSE contracts. A frontend replacement must not require changing the research engine.
- R7: Retain genuine integration with the existing official openJiuwen/Swarmflow runtime. Prior CPU/local-experiment and credential-handling constraints remain applicable unless explicitly changed.
- R8: Retain truthful evidence, interruption/recovery, finite resource accounting, and reproducibility. Generated experiment/plot code must execute within a controlled local environment; remove unsafe host fallbacks and never expose provider credentials. Never fabricate measurements, references, scientific significance, or comparative quality claims. Failed scientific/publication checks cannot be bypassed by a user approval or automatic fallback.
- R9: Preserve old runs and files for reading/download without relabeling their eight-stage history as completed new work. Further research on a legacy run uses an explicit linked clone into the new workflow; show that compatibility change clearly. Accept existing `guided` input as an alias for the new complete manual mode.

## Evidence and severity

- P1 / R1,R9: `backend/researchpilot/schemas.py:30` defines eight stages, while the inspected upstream defines 23. The current experimental plan supports only predefined classification combinations. The source-backed reuse inventory is in `research/upstream-workflow-reuse.md`.
- P1 / R2: `backend/researchpilot/agents/runtime.py:588` runs the checkpoint only after planning; `:772` discards returned user feedback rather than regenerating the plan. `backend/researchpilot/service.py:327` treats resume as approval; `storage.py:829` does not preserve durable waiting across restart. See `research/stage-approval-api.md` for the transaction/control defects and tests.
- P1 / R4: `backend/researchpilot/agents/runtime.py:1408` supplies evidence to a single manuscript call whose prompt at `:1411` targets only 2,000–3,500 Chinese characters; the review stage has no revision loop. The current seven-page sample contains about 2,527 CJK characters, whereas the local upstream includes eight actual PDF exemplars and multiple writing stages. Counts, hashes and their limits are in `research/publication-delivery.md`.
- P1 / R3,R5: `frontend/src/App.tsx:1070` offers Markdown as the paper and lacks citation/math rendering; `:1104` lists process/obsolete files in the main results. `scripts/verify_deliverables.py:519` treats missing PDF as a warning.

## Acceptance criteria

- AC1 / R1: Every mapped research step has declared inputs, outputs, completion criteria, and observable persisted execution; no renamed/no-op stages substitute for the required research work.
- AC2 / R2: Automatic mode reaches final delivery without routine approval. Every manual stage, including finalization, waits for the exact latest result; repeated changes trigger same-stage rerun with saved feedback. Stale/duplicate/racing decisions, reconnect and resume cannot advance it; approval survives service restart and releases the worker for other runs.
- AC3 / R3,R4: A real run produces a readable PDF with resolved citations, matching bibliography, correct scientific contents, substantive sections and review-driven revisions. Missing/invalid PDF and unresolved references block final delivery.
- AC4 / R5: A user can directly open/download the current final PDF and reproduce the experiment from a clean, documented deliverables archive. Default results exclude intermediate and stale files; history remains accessible separately.
- AC5 / R6,R7: An API-only client can create, observe, approve, revise, resume, and download a research run, with actual framework execution verified independently of the UI.
- AC6 / R8,R9: Automated tests cover state/approval transactions, isolation, invalidation, evidence/citations, export and legacy migration; frontend type checking/build and browser flows pass. Old data remains readable/downloadable; an explicit clone starts all 23 new stages pending. Real model/experiment/PDF evidence is recorded separately from fixtures.
- AC7 / R1,R4: Generate a real paper beyond the old fixed classification matrix. Complete an upstream exemplar comparison and at least one isolated same-topic/model/resources paired run, preserve both PDFs and evidence, report scientific and layout scores/limitations, and correct material regressions. One pair is initial acceptance evidence, not a universal parity claim.

## Out of scope

- External paper submission, guaranteed novel discoveries or publication acceptance.
- A complete visual redesign of the frontend, which the user expects to revise separately.
- Adding GPU/cloud procurement, physical experiments, or changing the existing secret-handling boundary.

## Decisions and constraints

- Retain the substantive upstream scientific core through versioned adaptation, one application-owned persistent workflow, and real Swarmflow model calls. Exact source identity must be verified before reuse; retain licenses/notices and a patch inventory.
- Keep local CPU execution; no new GPU/cloud experiment requirement. The host Docker service and a harmless namespace probe succeeded. Production isolation remains implementation/validation work, as do all generated research outcomes.
- Necessary frontend changes include mode selection, stage reports/decisions, PDF viewing and current/history navigation; the user can replace that frontend using the published API later.

## Planning status

Requirement convergence and planning review are complete. `design.md` defines the concrete core/IPC/state/API/publication/compatibility boundaries; `implement.md` orders implementation, validation and rollback. The user explicitly approved this final plan with “按方案实施”. No blocking product question remains; implementation and its complete validation are authorized.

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
# Latest clarification — 2026-10-18 17:10 UTC

The user explicitly wants the unfinished research continued with `gpt-5.6-terra`, `reasoning_effort=xhigh`. Resume only existing automatic run `22c963d8e2ff4a06953a1298b26df3fd`, preserving its five completed stages, original usage and budget. Make it visible in the live workbench. Do not restart comparator or manual duplicate studies. This supersedes earlier blanket cancellation language for this one study only.
