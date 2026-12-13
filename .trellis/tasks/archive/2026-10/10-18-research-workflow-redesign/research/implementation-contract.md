# Research digest for implementation and review

Date: 2026-10-18. This concise context file prevents automatic truncation of the full research reports. Read the relevant full report on demand. The approved `design.md` takes precedence over alternative proposals in those reports.

## Source reports

- `upstream-workflow-reuse.md`: source inclusion boundary, exact callable ports, stage outputs, execution bypass inventory and fidelity checks.
- `stage-approval-api.md`: current mutation hotspots, DTO/API proposals, migration, atomic approvals and race/recovery tests.
- `publication-delivery.md`: current paper defects, actual upstream writing/rendering behavior, tool probes, PDF baseline hashes and publication/evidence tests.
- `planning-review.md`: reviewed contract and coordinator resolution of final publication atomicity, citation repair and loop invalidation.

All files are under `.trellis/tasks/10-18-research-workflow-redesign/research/`. They are source research, not evidence that implementation or live research validation has passed.

## Core reuse and model execution

The inspected upstream root is `/tmp/researchpilot-upstream/AutoResearchClaw/AutoResearchClaw-main`, declaring version 0.5.0 and MIT copyright 2026 Aiming Lab. Subsequent source preflight verified commit `be4ba4755bf1b52220f25e13b2293b5956590070` through the public API and fixed-commit archive: all 356 researched core files match exactly. See `source-preflight.md` and `upstream-provenance.json`; the verified temporary extraction is `/tmp/researchpilot-arc-pinned-be4ba475`. Preserve license, package resources, hashes and local patch inventory when incorporating it. Do not make the application depend on `/tmp`.

Prefer a versioned local upstream core preserving `researchclaw` namespace, substantive stage functions/prompts, code agent, literature/analysis/template utilities and only their needed CPU dependencies. Exclude upstream CLI/server/runner/HITL, external agents, GPU/cloud/SSH modes, automatic installers and unrelated integrations. Full import/dependency closure is an implementation proof obligation: a conservative static closure already reaches 138 modules including excluded optional systems, so remove or redirect those imports explicitly. Declared dependencies include PyYAML, Rich, arxiv and NumPy, compatible with project Python 3.11–3.13; arxiv is currently absent from the project venv. Preserve individual style-file notices too.

The upstream `pipeline/executor.py:567-591` maps 23 stages to `_execute_*` callables. Their normal boundary takes `(stage_dir, run_dir, core_config, adapters, llm=..., prompts=...)`. Do not call unmodified `execute_stage`: it constructs a direct upstream LLM client. Provide an explicit supported `run_stage` facade with model, execution and artifact ports; it never owns checkpoints or approval state.

Production: one trusted core subprocess per attempt, without provider secrets or SQLite write access. Framed private IPC requests go to parent-owned actual Swarmflow roles and execution tools; logs use a separate channel. Validate operation/stage/attempt/paths, bound deadlines, terminate and reap worker plus execution children, and reject late output commits. A thread bridge is only a spike because cancelling a thread await cannot stop synchronous work. Per-attempt processes also reset upstream domain/skill globals.

Upstream `llm.chat(messages, system=..., json_mode=..., max_tokens=..., strip_thinking=...)` returns content/model/usage/finish reason. Adapt it through official openJiuwen 0.1.19 Swarmflow, extending the existing bridge to return raw code/manuscript text when appropriate. Every reviewer/code/chart role must use this path, not an outer decorative Swarmflow event around direct upstream HTTP. Count requests and response usage once at the actual model callbacks, preserving invalid-output/retry cost and model fallback provenance.

The core searches `stage-*` directories by glob. Materialize only the approved current dependency manifest into the attempt's compatible workspace. Keep historical revisions outside that glob root. Persisted application revisions, not directory ordering, choose inputs.

Preserve actual Stage 10 blueprint/file generation/AST repair/exec-fix/review, Stage 13 improve/rerun/selection, Stage 17 sequential writing calls, Stage 18 review and Stage 19 revision. Defaults/placeholder sources or manuscript sections must fail, not satisfy a live stage. Keep experiment code paired with the exact measurements it generated. Expand finite budgets for genuine multi-call research; do not silently drop substantive stages to fit old 24-call/80,000-token defaults.

## Generated-code and compilation boundary

Host Docker server 29.2.1 and a harmless isolated bwrap command were verified by the coordinator. This does not validate a production image or sandbox configuration. Use a CPU-only controlled environment, no experiment network, clean environment, explicit readonly inputs and one writable attempt output, bounded CPU/memory/PIDs/time/output, and cleanup. Never mount project secrets, host home or Docker socket into generated execution.

Every generated execution path must use the same parent-owned isolation port: Stage 10 exec-fix, Stages 12/13 trials, figure renderer and publication compiler. Upstream pitfalls to patch include:

- `experiment/factory.py`: Docker-unavailable fallback to host subprocess.
- `experiment/sandbox.py`: inherited host environment and generated-code subprocess.
- `pipeline/code_agent.py`, stage `_execution.py`: several independent create/run paths.
- `agents/figure_agent/renderer.py`: local generated-plot fallback.
- `pipeline/_helpers.py`: automatic host pip; `hardware.py`: automatic PyTorch installation.
- `templates/compiler.py`: generated LaTeX without the required isolated/no-shell-escape policy.
- Optional OpenCode/ACP/agentic/SSH/cloud sandboxes: exclude rather than expose through config.

Dependency preparation/data acquisition are controlled operations, separate from arbitrary generated execution. AST checks alone are not isolation. Missing isolation must fail recoverably. Test denied network/outside-workspace sentinel access, resource/timeout/cancel behavior, no credential leakage and no host fallback.

## Durable approvals and API

Current bugs: plan-only checkpoint; human reply discarded; resume synthesizes approval; waiting depends on memory and blocks a single global queue worker; startup converts waiting to paused; cancellation without active control can remain pending; every ordinary engine return marks completed. Replace these behaviors with durable state, not UI workarounds.

New central registry: `autoresearchclaw-23-v1` with 23 canonical IDs, eight display phases, dependencies, contracts and routing. Add migration, `state_version`, durable control intent, immutable stage executions/reports, approvals and idempotent commands. Current snapshot is a consistent transaction and carries pending approval/report/actions; do not reconstruct them from the last 100 events.

Manual stage success saves a report and pending gate, then yields the worker. Auto uses identical work/report with `not_required` approval. Runtime returns explicit waiting/interrupted/completed outcomes. Completion requires validated traversal and publication, no pending approval/change/cancel.

Approve/revise requests bind `approval_id`, `expected_revision`, `execution_id` and `idempotency_key`; revise adds nonblank instruction. Same key/request replays the saved outcome; changed payload conflicts. Atomically resolve gate, record revision/change if applicable, invalidate affected dependencies/approvals/publication, update state/events and queue once. Repeated feedback reruns the same stage with a new gate. Resume/reconnect/restart do not approve. Preserve pending gates across restart without model calls. Durable cancel must defeat late commit and work without a live controller.

Stage loops apply only after the originating manual report is approved; invalidate destination/dependants before queueing re-execution. Use fresh report/execution/gate identities even for the same stage. A user decision cannot override missing scientific output or failed deterministic publication checks.

Endpoints are defined in `design.md`: workflow catalog, stage detail, explicit stage approve/revise, current deliverables, separate raw/history artifacts, safe inline/download artifact serving and clone. SSE retains monotonic seq and string event revision IDs, with report/approval/publication events and replay cursors. Frontend uses one configurable API origin and backend CORS, with no provider secrets. React never determines advancement/currentness itself.

Legacy runs are `legacy-8-v1`, readable/downloadable with historical exports. Further work is an explicit linked clone into all-pending new stages; legacy continuation returns actionable upgrade-required. Do not map old completed stages onto invented new completions. `guided` remains a new-request alias for full `manual` behavior.

## Paper and final delivery

Existing Chinese sample has seven pages but only about 2,527 CJK characters. Existing writer requests 2,000–3,500 characters in one call; browser shows raw citation syntax, converter escapes math, only first figure is embedded, PDF absence is only a warning. Those are defects, not compatibility requirements to preserve.

Use evidence-backed outline, substantive section writing, at least two review perspectives, issue-resolution revisions and enforced gates. Upstream English targets are approximately 4,650–6,620 words. The reviewed local design uses a coherent 4,500–6,500 English body-word target and a provisional 8,000–12,000 Chinese body-character profile, excluding tables/references/appendices. Calibrate to evidence; no filler or invented research. Inspect actual full relevant evidence or deliberate section retrieval, never silently truncated JSON/context.

Generalize evidence beyond accuracy/F1: stable metric/condition/unit/run IDs, raw measurements, transformations, protocol/code/data hashes, claims and source passages/scopes. Matching any numerical value or resolving a DOI does not prove claim support. Preserve training/evaluation protocol integrity and computed uncertainty/statistical-test provenance.

Use stable citation registry and real scholarly block/math/table/figure handling, trusted versioned templates, selected main-result tables, multiple figures and supplementary full grids. Required PDF gate checks actual compile/parse/text, unresolved references/citations, missing glyphs/assets, layout overflow and source/PDF consistency; visually inspect actual pages. Local XeLaTeX, pdfLaTeX, latexmk, BibTeX/Biber, Poppler/MuPDF tools and Chinese fonts are available, but deployment must preflight them.

An immutable candidate binds document/source/evidence/template/assets/PDF hashes and gate receipts to execution/revision. Stage 22 prepares it. The reviewed design chooses read-only Stage 23 verification: repairs route to the earliest affected source/writing stage, invalidate old receipts/approvals, and require re-export/reverification plus manual approval at re-executed stages. Never certify a PDF generated from superseded references.

Final manual approval transaction revalidates current candidate and checks, consumes the exact token, promotes manifest to ready, marks completed, and appends events together. Auto uses the same promotion with approval not required. Test crash/retry/cancel/superseding-revision boundaries. No ready-but-unapproved or approved-but-lost-publication state.

One backend manifest selects named current deliverables for snapshots/API/preview/export, retaining valid earlier-revision dependencies. Default package: `paper.pdf`, `paper-source/`, `code/`, `data/`, `figures/`, `README.md`, `manifest.json`. Keep process prompts/logs/diagnostics/history outside it. Validate actual extracted reproduction paths rather than moving files blindly. Missing PDF, unresolved citations, unaddressed major review or missing required reproduction files block final delivery; drafts remain truthfully accessible.

## Validation obligations

- Every manual stage gate, repeated changes, stale/racing/idempotent decisions, nonblocking wait, restart and cancel, consistent snapshots/events, and additive legacy migration.
- Core imports/resources and all model/execution routes; true code repair/refinement/review correction and no placeholder success.
- Actual bilingual math/citation/multiple-figure compilation; missing compiler/asset/stale PDF/layout faults; candidate repair and finalization race tests.
- API-only complete flow plus desktop/mobile browser approval, PDF and current/history navigation.
- Actual Swarmflow model calls and isolated CPU research beyond the old classification matrix; independent exported-code reproduction.
- Upstream contains eight real showcase PDFs for labeled exemplar comparison. Also run at least one same-topic/model/resources paired benchmark in an isolated upstream environment, preserve PDFs/evidence and report dimension-specific quality gaps. One pair is initial acceptance, not broad noninferiority.
- Required commands: `.venv/bin/ruff check backend tests scripts`, `.venv/bin/pytest -q`, frontend typecheck/build, updated real-deliverable verifier and browser/PDF inspection. Full research files contain file anchors and detailed meaningful test cases.
