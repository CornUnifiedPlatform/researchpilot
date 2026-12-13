# Versioned research workflow contracts

## 1. Scope / trigger

Read for the approved research-workflow-redesign implementation. These contracts supersede the legacy eight-stage, fixed-classification, guided-only-at-plan and optional-PDF rules in `research-contracts.md` for `autoresearchclaw-23-v1`. Existing evidence, secret handling, actual framework execution and safe artifact access invariants continue to apply. This spec defines the approved target during implementation; validation records determine which behaviors are implemented.

## 2. Signatures

The central registry defines 23 upstream-aligned stages grouped into eight phases. New runs use `auto|manual` (`guided` input alias accepted) and explicit workflow version. Persist run state version, stage execution/report identity, approvals, durable control intent and idempotent commands.

`GET /api/workflow` returns catalog and capabilities. Stage approve/revise routes require `{approval_id,expected_revision,execution_id,idempotency_key}`; revise also requires an instruction. Return `{command_id,replayed,run}`. Current delivery is `GET /api/runs/{id}/deliverables`; history remains a distinct artifact surface. Registered PDF artifacts support safe inline and attachment serving.

Current implementation boundaries and exact worker DTOs are in the active task's `research/integration-contract-v2.md`; keep the final API documentation and this spec synchronized after integration.

## 3. Contracts

SQLite is the only durable workflow owner. Official openJiuwen 0.1.19 Swarmflow executes every research model role. The pinned upstream core runs in a trusted attempt subprocess with typed private IPC, no provider secrets or SQLite writer. Generated experiment/plot/TeX execution uses parent-owned isolation with bounded resources and no host fallback.

The configured product defaults are `gpt-5.6-terra` and `xhigh`, from
`RESEARCHPILOT_MODEL` and `RESEARCHPILOT_REASONING_EFFORT`. Pass the effort through
the official `ModelRequestConfig` in both runtime paths. Default fallback models
are empty; preserve explicitly supplied overrides and historical requested models.

Each stage records validated immutable outputs and a complete report. Manual mode
and selected automatic review stages save an exact-result pending approval and
release the worker; other automatic stages record approval not required. See
[Task settings](./task-settings.md) for mode changes and review-list persistence.
Revision feedback reruns the affected stage with fresh execution/report/gate
identity, invalidating dependants and current publication. Resume, reconnect,
restart, mode changes and removing a selected review stage cannot approve a
pending gate. Persist pending gates across restart without model calls. Fence
late results against revision/execution and durable cancellation.

Final publication requires actual PDF, resolved citations, current evidence, passed compile/layout checks, addressed major review issues and required reproduction files. Stage 22 prepares a candidate; stage 23 verifies it read-only. Repairs invalidate the candidate and return through source/writing/export. Final manual approval, candidate promotion, completed status and ordered events commit atomically; auto uses the same promotion with no approval requirement.

Existing runs become `legacy-8-v1` and remain readable/downloadable. Further work is an explicit linked clone with all new stages pending. Never invent completed new stages from old histories. New generated studies allow plan-driven data; fixed classification tools are optional tools, not a universal domain restriction.

## 4. Validation and error matrix

| Condition | Required behavior |
| --- | --- |
| Duplicate identical decision | Replay stored outcome; no duplicate transition/event/enqueue |
| Same idempotency key, changed body | Typed 409 conflict |
| Superseded/wrong stage/result approval | Typed 409; no mutation |
| Resume while awaiting decision | Approval-required response; no automatic approval |
| Waiting run and another queued run | Waiting releases worker; second run can execute |
| Cancellation without live controller | Persist terminal cancellation immediately |
| Late old result | Reject current-state commit; retain attributable historical usage |
| Isolation unavailable | Recoverable failure; no host execution |
| Missing PDF/unknown citation/failed major review | Block final publication; preserve draft/history |
| Legacy resume | Actionable clone/upgrade-required response |

## 5. Good / base / bad cases

Good: manual feedback changes a hypothesis, generates new experiments and writing, and requires fresh approval of each affected result.

Base: an automatic CPU study executes generated code through isolation, records real measurements and delivers a current PDF plus reproducible package.

Bad: 23 labels around the old fixed experiment, an approved token for obsolete output, a decorative framework event around direct provider calls, or completed delivery without a validated PDF.

## 6. Required tests

Assert all 23 manual boundaries, atomic idempotent decisions across store instances, repeated revisions, loop invalidation, durable waits/restarts/cancellation, no-op-engine completion rejection, legacy migration and selected current deliverables. Verify actual isolated execution and denied access/network; real framework calls and response-level usage; PDF math/citations/multiple figures, failed compilation/stale candidate handling and finalization crash/retry. Run real automatic/manual flows, independent exported-code reproduction and declared upstream comparison in addition to mocks.

## 7. Wrong versus correct

Wrong: `await engine.execute(...); status = completed` or `resume(waiting) -> implicit yes`.

Correct: return explicit runtime outcomes; only an exact persisted approval advances a manual stage, and only the atomic validated publication transaction completes the run.

## Implementation boundaries and regression lessons

- `workflow.py` owns the public 23-stage/eight-phase catalog; `schemas.STAGE_ORDER`
  remains legacy. Never reuse the old tuple to interpret new records.
- `storage.py` owns attempts, decisions, current publication and the durable model
  request ledger. Generic `update_run(status=completed)` is forbidden for v2; only
  verified publication finalization can complete it. Read snapshots consistently
  and use immediate transactions for state/decision changes.
- `agents/research_runtime.py` materializes only selected valid dependencies and
  delegates model/execution/publication operations. Uploaded data is passed as a
  selected source path for the adapter to copy, not copied into the otherwise empty
  attempt workspace before adapter initialization.
- `agents/role_executor.py` uses official Swarmflow with a context-scoped public
  input transform and request/response callbacks. Framework-injected `session`
  must be consumed by the callback signature, never forwarded to provider kwargs.
  Tests must exercise the actual SDK request boundary; a permissive fake transport
  misses unsupported keyword arguments. Full messages and raw output are preserved.
- Model reservations remain held while `tokens IS NULL`, including canceled
  requests without reported usage. Missing usage is not measured zero. Keep the
  numeric core port compatible while `usage_known` controls ledger settlement;
  a late measured value, including explicit zero, reconciles once. Do not increase
  budgets or add reservations to reported actual usage.
- The adapter uses inherited length-framed anonymous pipes, not network sockets.
  Every attempt runs a new trusted subprocess with an allowlisted environment.
  Request IDs, operation types, paths, hashes and current execution identity are
  validated. Cancellation reaps the actual owned process.
- Scientific source adaptations must test valid-output paths as well as failure
  cases. Replacing a placeholder fallback with an unconditional exception can make
  successful upstream stages unreachable. Run an undefined-name and unreachable
  statement audit across the curated package in addition to host lint.
- Do not serialize unbounded author lists or duplicate raw metadata into scientific
  prompts. Keep full source records on disk, project needed identity and inspected
  text into the model context, and batch whole records when needed. Never truncate
  serialized JSON or silently drop inspected scientific evidence to fit a limit.
- Exact source quotation grounding and inspected-text scope are deterministic
  checks separate from model-assessed semantic support. A nonempty locator or
  `assessment=supported` alone cannot pass the citation gate.
- Publication code selection must match both the packaged bytes and the successful
  controlled execution receipt's input/output hashes. Rewriting both a selection
  manifest and code must not turn unexecuted code into a verified experiment.
- Stage-22/23 user feedback returns through paper revision and recompilation.
  Repairs must carry their actual findings into the destination instructions;
  invalidating the originating artifact must not discard the reason for the rerun.
- Worker-start core provenance records the distribution/upstream identity and
  actual implementation/resource digest. Preserve contributing attempt identities
  in publication evidence; mixed development attempts are not a frozen-release
  validation. Package `researchclaw/data/`, prompts, templates, licenses and source
  provenance in the wheel; repository ignore patterns must not omit them.

Focused regression owners are `test_workflow_v2.py`, `test_research_runtime.py`,
`test_role_executor.py`, `test_autoresearchclaw_adapter.py`,
`test_generated_execution.py`, `test_publication.py`, and the independent verifier
and manual-client tests. Docker cases are opt-in and must also be run for release
validation; skipped fixture tests do not prove actual isolation/compilation.

Generated-code validation must follow reachable control flow rather than source
line order. A variable assigned and read within the same branch is valid; a
variable assigned in every continuing branch is definite. Account for function
parameters, early return/raise, and nested lexical scopes. Keep real missing-path
and cross-file interface failures covered. Never “repair” scientific code by
blindly inserting `variable = None` to silence a static warning.

Model code repair must identify complete replacement files and preserve required
module/entrypoint interfaces. An explanation containing a code block is not a
replacement project. Save generated checkpoints and model receipts before hard
validation and when an attempt fails, with exact input/execution hashes; retaining
failed work does not make it current valid scientific output. A zero process exit
without the required measurements cannot establish experiment success.

Code-generation scientific review must receive the full approved plan and current
source, together with parent-owned execution receipts matched to those source
hashes and verified output hashes. Historical user diagnostics remain repair
requirements to recheck, not facts about the newly executed program. An exit-zero
receipt establishes execution only: it cannot override a wrong estimator,
normalization, endpoint, or negative-result decision. Any code changed after
execution must be re-executed before its alignment review can pass.

An empty-body resume may recover the latest failed code-generation candidate only
within the same run/revision, unchanged dependency manifest, and effective repair
instructions. Copy registered, hash-verified source files into the new attempt as
unverified candidate code; record the source execution identity and save candidate
experiment sources before validation so another interruption retains recoverable
code. Run fresh static, isolated execution and scientific checks. Never restore failed metrics as current
evidence or mark a previous failed report successful. New revisions or changed
inputs require a fresh generation path; changed registered bytes must be rejected.

Large-file repairs may use unique exact source edits, then validate the resulting
complete files with the same syntax, interface and completeness checks as full
replacements. Missing/ambiguous matches or unknown files must reject the entire
repair, preserving the prior candidate. Do not ask a model to emit a many-thousand-
line replacement within an output allowance too small to contain it.

Service error redaction must precede diagnostic bounding. Preserve meaningful
long causes (currently up to 4,000 characters, then leading cause and final
exception); message length alone must never replace a known cause with a generic
failure. Regression checks cover historical errors plus current successful
receipts, changed-code receipt rejection, real scientific disagreement, recovery
context/hash isolation, atomic exact edits, and long redacted API error round trips.

Scientific selection is a single evidence contract. Analysis, writing, review,
tables and export must consume the same selected successful execution, code hashes
and measurements; they must not independently choose the richest/newest/largest
historical metric dictionary. A repaired execution contributes its own metrics,
never its unsuccessful predecessor's. Failed/timed-out candidates are ineligible
even if partial stdout contains a numerically better score. Keep metric, condition,
dataset/regime and seed identities separate when aggregating; do not guess which
path component denotes a seed or mix distinct metric families into one table.
Undefined/nonfinite required measurements are failures, never numeric zero.

Structured result discovery belongs to the selected-execution boundary. A nested
`artifacts/results.json` is eligible only when its bytes match the selected project
and parent execution output hashes. Multiple result documents require an explicit
selection; do not guess by filename depth, size or modification time. The selected
experiment context retains the verified numeric `returncode`, receipt path and SHA-256;
`status=completed` alone must not hide existing execution evidence from reviewers.
Model inputs use `project_model_results`: retain computed aggregate analyses,
condition identities, uncertainty, negative findings and exact artifact locators;
replace large per-seed outcome/audit arrays with descriptive summaries and file
references. This is an explicitly summarized view, not a claim of row-by-row
review. Complete lossless projections and measurement indexes remain available to
tools and export. Do not resend raw tables or duplicate stdout on every model call.

When `has_complete_evidence()` is true, the quality-gate prompt must refer to the
authoritative evidence injected by `LLMClient`, without serializing a second copy
of `experiment_summary.json`. That legacy summary contains the same record tables
and repeated condition dictionaries. Keep the full summary fallback when no
complete evidence is supplied. `test_structured_writer_evidence.py` checks both
paths through the actual quality-gate request and model-message boundary.

Structured measurement IDs are `m` followed by their original JSON pointer;
execution identity is separate. A model can cite a compact table's original row
and column without a duplicate list of every scalar. Export includes the exact
canonical document at `data/results.json`, including when execution wrote it in a
subdirectory. Full measurement indexes stay in artifacts, not oversized IPC
payloads. Publication and independent downloaded-package checks cache each raw
JSON/CSV parse only within one validation call, while checking every value and
locator; a subsequent check must reread changed files. Conflicting repeated stdout
metric identities are rejected instead of silently overwriting earlier values.

When structured analyses exist, stdout method averages cannot substitute for
factor-specific summaries or uncertainty. Tables and the numeric registry retain
the recorded comparison identities, intervals and negative results; they must not
invent a global scalar ranking for a factorial study. Repair prompts must request
the same explicit filename or exact-edit format accepted by their parser.

With authoritative complete evidence attached to every draft request, do not also
expand the same condition summaries, dataset/condition names and condition whitelist
into the section instructions. Retain warnings, scientific writing constraints and
the summarized selected analysis projection. The legacy path without injected
evidence must retain these lists. Prompt-boundary tests verify preserved aggregate
findings and complete raw-data locators.

When research-decision feedback requests additive analyses without a unique scalar
ranking metric, stage 13 verifies successful execution, matching source/result
hashes, unchanged original measurements/protocol and newly saved analysis fields.
It selects these additions with `review_status=pending_analysis` and selection
basis `executed_additive_revision_pending_analysis`. Scientific assessment belongs
to the existing stages 14/15: do not add a second global/per-seed model review loop.
Execution eligibility is not scientific approval; preserve unresolved issues and
negative findings for analysis. Changed measurements and failed executions remain
ineligible. Scalar optimization retains its existing selection rule.
The research-decision route REFINE re-executes experiments, so reserve it for
unresolved computational defects or missing required measurements. Correcting
descriptions, metric names, captions or reporting coverage belongs to subsequent
writing/revision, with explicit required actions. Explained equal outputs and
negative/inconclusive hypotheses do not themselves require another experiment.
Refinement generation may explicitly add complete Python modules (for example,
an audit module imported by the entry point). Its parser must accept these additions
atomically with accompanying changes, while retaining safe-path, syntax, interface
and completeness validation. Bounded repair/exact-edit callers retain their default
existing-file restriction; silently rejecting an added module and executing the
unchanged project does not implement the requested scientific revision.
Placeholder detection distinguishes a standalone ellipsis expression from legitimate
NumPy indexing (`array[..., None]`, `array[..., 0]`) and variadic type annotations.
Rejecting every `ast.Constant(Ellipsis)` incorrectly rejects complete vectorized
scientific code. Tests must keep unfinished `pass`/`...` function bodies rejected
while accepting those valid expression uses.
A failed or interrupted stage-13 attempt retains reusable source. On resume,
verify run/revision, dependency/instruction context and registered file hashes,
then restore the latest complete `experiment_vN` Python draft. Earlier added
modules must survive later partial edits. If no complete draft exists, replay
source replies in order; ignore execution records as source. Never restore old
measurements or approval. Always execute the restored source afresh and apply the
current stage checks. A prior execution or scientific rejection is feedback for
repair, not a reason to throw away the generated code.
Normal pause records source checkpoints after worker cleanup; it must preserve
complete drafts as well as model receipts. Modified hashes, symlinks, new revisions
or changed dependencies prevent automatic reuse.
Generated literal `apply_audit_patch.py` edit tables can be materialized as exact
source edits before isolation without executing generated Python on the host.
This supports a generated setup step while keeping input/output source stable.
Missing or ambiguous anchors reject the edit atomically.

Isolated working storage defaults to 1 GiB, configurable through
`RESEARCHPILOT_EXECUTION_OUTPUT_MB`. Atomic result replacement requires simultaneous
space for the old result, new temporary result and other artifacts; a 256 MiB
fixed working disk rejected the complete Huber audit despite successful fitting.
The parent records `execution_workspace_full` with retained output provenance;
the sandbox saves this receipt and propagates the typed port error before any
model code-repair request. Live regression tests cover a replacement whose peak
exceeds 256 MiB and an actual small-filesystem ENOSPC failure.
Stdout/stderr capture defaults to 16 MiB, configurable with
`RESEARCHPILOT_EXECUTION_LOG_BYTES` and no fixed application maximum. An exceeded
allocation reports `execution_log_limit` and stops before code repair. It never
counts as an RC0 receipt, even if results were written before log output overflowed.
Test ordinary scientific reporting beyond the former 64 KiB ceiling as well as
genuine overflow at a deliberately small allocation.
For an additive audit, aggregate `fitting_status.elapsed_seconds` and the pilot's
`projected_total_seconds` naturally change on a fresh execution. Record both old
and new timing values. Keep all completion/failure counts and statuses exact, and
continue requiring every scientific CPU/timing measurement in the outcome and fit
records to match. An execution-time prediction must not reject unchanged science.
When canonical outcome/analysis evidence is included, the additive-review prompt
must not repeat the entire stdout-derived condition metric map; retain the RC0,
source/result hashes and metric count instead. The raw receipt remains available.
Compact tables may encode canonical `task:{...}` IDs with `json_string_columns`
and nested object fields with `record_columns`. Both use the same original row
index, must decode exactly (including Unicode, missing/null and serialization),
and must be smaller than their unencoded representation. Validate full real
analysis round trips; never truncate rows to satisfy a provider input limit.
Scientific review locators may be original JSON pointers or the exact canonical
`data/results.json#/<pointer>` fragment form. Normalize only that known artifact
prefix and resolve against the verified candidate; arbitrary file references
remain invalid. Keep the original response file unchanged. A locator/schema
failure must retain the substantive reviewer reason and checks in repair feedback
instead of replacing a real scientific rejection with a generic format error.
Scientific refinement keeps the latest failed draft as repair context, separately
from selected source/results. New source must execute successfully before selection.
Historical scoped review receipts remain readable and hash-verified; new runs do not
create mandatory per-seed review scopes. Full raw data remain in exported artifacts.
Writing evidence must also omit duplicate stdout/metric maps from both experiment
and selection when canonical outcomes exist. Test this at the actual prompt
boundary: a small fixture alone does not expose million-token duplication.
Provider context-window/string-capacity failures are `model_context_exceeded`;
stop identical retries and explain that cumulative budget/wait increases cannot
change the provider's per-request capacity. Do not invent an undocumented context
limit. Use the real study for offline payload size and exact-record preflight.

A model transport failure before any scientific review reply may reuse the exact
source from its sole successful execution, provided the review input exists,
there is no review response/verdict, and the registered failure is a model error.
Fresh isolation and the current stage checks remain required; successful old
measurements and approvals are never copied into the new attempt.

Code-generation and refinement prompts must preserve the approved experimental
protocol: exact seed identities/counts, conditions, parameter grids and required
ablations. Pass the complete `exp_plan.yaml` into initial and timeout
refinement prompts; a fixed-length prefix can silently omit these requirements.
For example, an approved ten-seed plan must not become `seeds=[0,1,2]` during
repair. Resource infeasibility requires a visible design revision (and fresh
manual approval), not an instruction to discard required coverage. Optional
exploration may depend on remaining time only when the approved plan permits it.
`tests/test_core_prompt_protocol.py` exercises rendered shared/domain prompts;
`tests/test_autoresearchclaw_adapter.py` verifies complete long-plan transmission
through the actual refinement adapter. The separate timed-out/no-baseline probe
is recorded in the task's `research/integration-review.md`. This input/prompt contract
does not guarantee model compliance or add an automatic design-revision router;
live acceptance must inspect actual seed/condition coverage against the plan.

Figure eligibility requires current execution output and passed review. Rendering
success cannot override a critical critic rejection, and an empty approved figure
manifest cannot fall back to every image on disk. Remove/quarantine expected old
output files before rendering, then verify the new execution actually produced
the selected image. Do not insert placeholder framework-diagram references when
the configured pipeline cannot generate them.
Publication review may correct a working report title/caption to match the actual
plotted statistic, recording original metadata alongside the approved publication
metadata. Do not rerun valid experiments for a corrected external label. Incorrect
labels inside the image or unsupported data still require correction. When stage 14
fails after completing analysis, resume its registered, hash-verified analysis and
perspectives only with identical revision, inputs and instructions; perform the
pending figure review afresh and preserve the prior rejected review as history.
If a reply already exists for the identical figure input, reuse the reply while
rerunning its validation instead of charging for the same model request again.
Never turn a rejected scientific verdict into approval. An omitted `audit_`
namespace in an analysis locator may resolve only to that exact existing key;
record the correction separately and retain the model's original response.
Reporting attachments registered under `stage-14/publication-*` can add clearly
labeled post-execution summaries without changing the selected experiment. Their
source-result hash must match; derived measurements have distinct JSON identities
and are packaged with their generating script and reporting notes. A registered
`revision-base.md` lets a targeted revision continue a completed manuscript.
Do not classify protocol fields, counts, booleans or source-code assertions as
numeric measurements. Bind them to exact source files/JSON pointers and validate
both bytes and values at publication. Genuine unsupported claims remain failures.
Body/section counts and citation recency are computed after revision; recency is
descriptive metadata and does not justify adding unrelated literature.
Quality loops revise the exact hash-checked manuscript supplied to the last
quality attempt, not the initial draft. Editorial length targets and optional
legend changes remain recommendations; audit actual current manuscript assertions.
The application quality stage uses one combined model review for the scientific
score, prior corrections, citations and measured claims. Do not precede that review
with another full-manuscript scoring call. A failed substantive audit still rejects.
Knowledge archiving summarizes the final manuscript, analysis and decision already
present in its prompt; do not inject the entire experimental payload again.
After a substantive passed full review, exact local reporting edits may use a
focused correction review. Require the original review/context hashes, unchanged
data/source files, and an inverse-edit manuscript hash match. Recheck every prior
unsupported assertion and changed counting metadata with the real model. Preserve
the original scientific score with its source, and package both review records;
never reuse this route for changed science or unlisted manuscript edits.
Derived fit diagnostic counts and supplied source metadata bind to the saved,
decoded review context, never nonexistent pointers in the immutable raw results.

Literal citation checks may normalize documented Unicode/whitespace extraction
differences but must preserve mathematical/comparison operators and punctuation
that changes meaning. A source saying `m > 2` does not support a quoted `m < 2`.
Rendering compatibility tests must use actual upstream title/heading syntax,
mathematical table cells containing pipe symbols, and references to tables moved
into supplementary material.

Independent reproduction must start from the HTTP-downloaded clean package in a
fresh execution directory, remove explicitly identified stale result outputs and
require their actual regeneration. Run with the recorded immutable image and
dependency versions; compare scientific numerical values and structures with
declared tolerances. Timestamp exclusions need exact locators and reasons. Merely
finding a packaged result file or matching a previously archived hash does not
prove the exported program reproduced it.

Runtime repair must use actual failures. Parse explicit condition labels even when
printed after the metric value (including a trailing compact `stratum` JSON tag).
Dropping a label must not manufacture conflicting repeated measurements. Keep real
same-identity conflicts rejected. Generic display/deprecation warnings, identical
finite outcomes and an absolute finite loss threshold are not runtime failures;
scientific analysis assesses their meaning. Preserve numeric NaN/Inf and real
runtime exceptions as actionable failures.
