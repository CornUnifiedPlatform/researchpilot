# ResearchPilot runtime and evidence contracts

For new `autoresearchclaw-23-v1` runs, [workflow-v2.md](./workflow-v2.md) supersedes
the legacy eight-stage, fixed-classification, guided-at-plan and optional-PDF
rules below. Other evidence/security/framework invariants still apply. Preserve
existing records as versioned legacy history rather than silently upgrading them.

## 1. Scope / trigger

Read this before changing run orchestration, persistence, scientific tools or API
exports. The application owns durable research state; openJiuwen 0.1.19 Swarmflow
owns real agent execution. Framework progress is evidence of execution, not proof
that the scientific claim is correct.

Source owners: `backend/researchpilot/{config,schemas,storage,service,api}.py`,
`backend/researchpilot/agents/`, and `backend/researchpilot/tools/`.

## 2. Signatures

- `create_app(settings=None, service=None)` creates the FastAPI application.
- `POST /api/runs` accepts `RunCreate` and returns a `RunSnapshot` (HTTP 202).
- `POST /api/runs/{id}/pause|resume|cancel` returns the persisted snapshot.
- `POST /api/runs/{id}/interventions` accepts `{instruction, restart_from}`.
- `GET /api/runs/{id}/events?after=N` streams SSE messages with event `seq` as ID.
- `GET /api/artifacts/{id}` resolves a registered artifact, never an arbitrary path.
- `GET /api/runs/{id}/export` packages valid artifacts and a run manifest.
- `POST /api/datasets` accepts a CSV multipart `file` and `target_column`.
- Science tool signatures and file formats live in
  `backend/researchpilot/tools/README.md`; update callers when they change.

SQLite tables are `runs`, `revisions`, `events`, `artifacts`, `interventions`,
and `uploads`. Use parameterized values. `SQLiteStore` owns transactions and
monotonic per-run event sequence assignment. Artifact files are revision-specific.
Within one registration pass, register each resolved file path once even if a
renderer also returns a file that the caller separately registers by contract.

## 3. Contracts

`RunCreate` fields: topic (8–600 normalized characters), dataset (`wine`, `digits`
or `upload:<id>`), mode (`auto|guided`), language (`en|zh`), optional model, budgets.
Defaults: 24 calls, 80,000 tokens, 1,200 experiment seconds. Actual model names
must be recorded; fallback never changes scientific validation rules.

The stage order is `brief,literature,plan,experiment,analysis,writing,review,export`.
Run statuses are `queued,running,waiting_for_user,pausing,paused,completed,failed,
cancelled`. Stage statuses and run statuses are distinct types.

The generated research brief includes `scope_fit` (`supported|unsupported`) and
`scope_fit_reason`. The brief stage must assess the user's actual question against
the selected CPU classification dataset before reframing it. If unsupported, persist
the brief and its artifact, fail with `unsupported_research_scope`, and do not start
literature search or later stages. A different topic requires a new run.

`active_revision` and artifact `revision_id` are integers. Event `revision_id`
is the string `<run-id>:r<number>`; do not silently interchange them. Sources
have `verification_status` and `available_text_scope`; bibliographic resolution
does not establish support for a claim.

An intervention starts from `literature`, `plan` or `writing`, creates a revision,
and invalidates that stage and all dependent state/artifacts. Unaffected earlier
artifacts remain valid. Never reuse a framework journal across changed inputs.
Resume without a body is a continuation, while `/interventions` is the explicit
versioned modification route.

The guided `human_review` Swarmflow wait has no model-stage timeout: it remains
pending until the user replies, pauses, or cancels. Model-backed workflow stages
retain their bounded timeout.

Private configuration: root `.env` keys `OPENAI_API`, `API_KEY`; optional
`RESEARCHPILOT_MODEL` and `RESEARCHPILOT_DATA_DIR`. Only `Settings` reads secrets.
The public config contains readiness, models, datasets and budgets. The CPU
subprocess receives a clean allowlisted environment without model credentials.

`DeepAgentSpec(tools=[])` alone does not remove built-in execution tools in
openJiuwen 0.1.19. Explicitly set `enable_sys_operation=False`,
`enable_read_image_multimodal=False`, and `enable_skill_discovery=False` on both
worker and human specs. Count provider requests at registered
`LLM_INVOKE_INPUT` / `LLM_STREAM_INPUT` events, not at `agent_started` (one agent
can make several requests). Count tokens from `LLM_INVOKE_OUTPUT` and
`LLM_STREAM_COMPLETED` response usage metadata, not from input events, per-chunk
stream events or agent completion events. Keep usage callbacks scoped to the
active model request so concurrent or stale callbacks cannot be charged twice.
Response-level accounting is required because structured-output validation can
retry after a successful response; those invalid-result attempts still consumed
tokens. Do not estimate token use from stream chunks.

Writing receives the complete evidence package: every saved per-seed measurement,
all condition summaries, analysis claims, the final plan/protocol, resolved source
metadata and intervention history. Do not truncate serialized evidence to a fixed
character prefix. Persist the exact inputs and generated sections as
`paper/writer_evidence.json` and `paper/writer_sections.json`, and register both
as paper-stage artifacts. Reproduction claims must be grounded in the saved,
registered experiment runner, `requirements-reproduce.txt`, `reproduce.py` and
`plan.json`; do not infer saved versions or implementation details from the
current host environment. The deterministic renderer owns complete result tables
and figures, while the model writes concise interpretation of the full evidence.

Review receives the complete paper and every per-seed result row with a compact
column set, all condition summaries, split records, execution metadata, saved
reproduction code excerpts and versions, citation-resolution status, and figure
contracts/provenance. Compare raw rows with summaries and the manuscript's
specific claims; do not omit rows or duplicate analysis prose in the review
prompt. Figure artifacts are listed but image pixels are not sent to this
text-only reviewer, so report them as available without claiming visual
inspection. The review worker emits at most 4,096 output tokens and allows one
provider request per configured model candidate; structured-output retries for
review are blocked by the stage request budget, while configured provider/model
fallback remains available. A syntactically valid review that requires revision
may still produce a completed, evidence-labeled draft bundle. Keep draft presence,
review passage and required revision as separate export facts (for example,
`paper_generated`, `review_passed` and `requires_revision`); never infer review
passage from a Markdown file existing. A failed model request or invalid
structured review stays recoverable and must not be treated as passed.

Experiments use an allowlisted `ExperimentPlan`, deterministic splits, training-only
preprocessing and matching comparisons. All reported measurements derive from
saved result rows. Code/configuration and uploaded data must reproduce after
unpacking an export. Prose must not invent metrics or statistical significance.

## 4. Validation and error matrix

| Condition | Required behavior |
| --- | --- |
| Invalid request/schema | HTTP 422 with `{error:{code,message,recoverable}}` |
| Missing provider configuration | HTTP 503; do not create a fake successful run |
| Unknown run/artifact | HTTP 404 |
| Artifact path escapes run storage | Reject resolution |
| Budget exhausted/provider error | Persist failed/recoverable state and saved work |
| Cancel requested | End as cancelled, never completed |
| Interrupted process | Preserve artifacts and expose explicit resume |
| PDF compilation error | Preserve sources and expose compilation failure |
| New plan revision | Stale experiments, analysis, paper and review cannot be exported as current |
| Second edit while another is pending | Recoverable HTTP 409; never silently drop an accepted instruction |

Bound event diagnostics separately from scientific content. Secret redaction must
not truncate a complete manuscript in the persisted snapshot.

Check pending interventions after awaited stage work and before committing its
state/artifacts. A revision may have changed while the model or CPU tool ran.
Treat `RestartResearch` as control flow, not a stage failure. The `runs` table
primary key is `id`; queries needing a `run_id` projection use `id AS run_id`.

Percent literals must convert both value and rounding tolerance to fraction
units. For example, `66.7%` may match `2/3` within `0.0005`, but `99%` must not
match `0.5`. Preserve signs. Apply percentage-point units only when a unit marker
appears in the same punctuation-bounded clause as the literal; do not let a later
unit label reinterpret unrelated numbers. Match rounded prose to measured values
using the precision shown, so `0.0513` can represent a saved spread of
`0.051320023927966744`. Matching a number is still not semantic verification of
which condition or claim it describes.

Render result tables as a paginating `longtable`. Put the manuscript figure in a
dedicated section after the prose, with `\clearpage` boundaries before and after
the float so it remains ahead of references. PDF checks must inspect compilation
logs for layout overflow and extracted page order for figure-before-reference
placement; a valid PDF signature alone does not verify pagination.

## 5. Good / base / bad cases

- Good: an intervention changes missingness settings, records revision 2, and
  regenerates measurements and writing while retaining valid literature.
- Base: a Wine run uses the default model and exports actual CPU results.
- Bad: a completed status with placeholder experiments, generated references,
  stale tables or a failed experiment process.

## 6. Required tests and evidence

- Storage/API: ordered event replay, long content round trip, path containment,
  downstream invalidation, truthful pause/cancel/resume and typed errors.
- Science: split comparability, train-only fitting, deterministic measurements,
  invalid plans/CSV, citation handling and standalone bundle reproduction.
- Integration: actual official Swarmflow events, registered tool invocation,
  actual model usage and a complete live research run. Mocks cannot replace it.
- Export: checksums, measured-table agreement, nonempty numeric accuracy,
  balanced-accuracy and macro-F1 values for every CSV measurement row, usable PDF,
  and no secret values.

Run `.venv/bin/ruff check backend tests scripts` and `.venv/bin/pytest -q`.
Inspect a live run with `scripts/verify_deliverables.py`; keep its evidence in
the task validation record.

## 7. Wrong versus correct

Wrong: set `status='completed'` in an exception handler so the UI can show a paper.
Correct: persist the error, retain valid artifacts and allow explicit recovery.

Wrong: fit an imputer on all rows and then split the transformed data.
Correct: split first; fit preprocessing only inside the training pipeline.

Wrong: treat `[@source_id]` as verified merely because the identifier exists.
Correct: resolve bibliographic metadata, state inspected text scope, and review
whether that material supports the specific claim.
