# Prepared third baseline condition: preserve the declared protocol

**Current status — cancelled by the user, no further comparison or resume.**
On 2026-10-18 the user instructed “别这样浪费token了” and cancelled comparator
acceptance. The verified parent PID 3955729 received SIGINT; session 50279
exited 130 and both parent and worker PID 3955910 were confirmed absent.
`user-stop-record.json` recorded the stop at 16:30:39 UTC. The run stopped at
Stage 5 (`literature_screen`) with 7 attempted calls, 14,529 reported actual
tokens and no experiment CPU use. Two requests have unknown actual usage.
The retained admission hold is 114,606 tokens: the original 7,127 plus the
new interrupted request's own 107,479. The latter ledger reservation includes
the carried original hold, so summing raw reservation rows would double-count
7,127. No paper or experimental result was produced.

The ledger/progress retain `paused` as their persisted interruption state,
but this is **not** a temporary provider-permission pause: comparison scope has
been cancelled and `resume_authorized=false`. No automatic or manual continuation
command below is currently authorized. Historical preparation and earlier
authorization records remain intact. Product model configuration is separately
owned by the coordinator; this worker has made no configuration changes.

Status: prepared on 2026-10-18 under coordinator authorization; started after
the second baseline's terminal result and the coordinator's explicit go-ahead.
Preparation made zero provider calls. Real execution started at 16:12:00 UTC;
budget-ledger run `1c9d6bad5ab44e2f9f41a8816b15abe4`, attempt
`f49b7c6467b44a4eba93ded9ae1490b7`, parent PID 3928607 and worker PID 3928792.
At 16:13:59 UTC the coordinator required a pause pending explicit user approval
of external provider payload/destination, after automatic approval review
rejected the product's equivalent request. SIGINT stopped the verified parent;
both parent and worker have exited. This is an authorization pause, **not a
scientific failure**. No further provider request or automatic resume is allowed
until the coordinator confirms the user's response.

Stage 1 completed and Stage 2 was interrupted. Three requests were attempted;
two complete responses reported 5,629 actual tokens, with no experiment CPU
usage. The third in-flight request was cancelled before a response, so its
actual provider usage is unknown, not asserted as zero. `pause-record.json`
records these facts. The harness's raw `CancelledError` termination record is
preserved as `interrupted-progress-raw.json`; the live progress and dedicated
budget ledger correctly show `paused` rather than scientific failure.

Directory: `.tmp/redesign-validation/baseline-protocol-preserved/`.
The original 354 upstream source/resource files still match pinned commit
`be4ba4755bf1b52220f25e13b2293b5956590070`. First and second trials and their
failures remain preserved separately. This is an explicitly customized upstream
configuration, not the upstream default algorithm or an unchanged default run.

The topic, `gpt-6-astra` model, 128-call / 800,000-token / 3,600-second ceilings,
2 CPU / 2,048 MiB / 128 PID offline execution policy and original scientific
iteration settings remain unchanged from the second condition. Optional
CodeAgent stays disabled in the original baseline. The product uses its adapted
compact CodeAgent and other documented measurement/publication fixes, so this
is a same-topic/model/resources comparison with disclosed implementation and
configuration differences.

Two changes are declared before any execution:

1. Original `PromptsConfig.custom_file` loads `protocol-prompts.yaml`. It keeps
   full original templates and changes only three existing fields:
   `stages.code_generation.user`, `blocks.multi_seed_enforcement` and
   `sub_prompts.iterative_improve.user`. Conflicting fixed-three-seed and
   eight-condition shrinking rules become instructions to preserve all
   approved-plan seeds/conditions and the user's minimum, or report resource
   infeasibility without silently reducing coverage. All other prompt fields,
   writing/review instructions, validation and stages remain original.
2. Both arms use `Settings.execution_max_output_chars=1_048_576`. Despite its
   name, execution counts raw **bytes per stdout/stderr stream**, independently.
   This remains a finite limit supported by `GeneratedExecutionService`; it
   replaces the 65,536-byte limit implicated in the second trial's killed
   reporting processes. No model-token reservation guard is relaxed.

`prepare_prompts.py` generates the override directly from the pinned official
`PromptManager.export_yaml` defaults. `original-prompts.yaml` and
`effective-prompts.yaml` preserve both complete banks; `protocol-prompt-diff.txt`
records every changed line. The actual original YAML loader and sub-prompt
renderer were exercised locally with ten seeds/twelve conditions, without an
LLM. `prompt-override-evidence.json` confirms exactly the three expected fields
changed. The override SHA-256 is
`46144e37cd108b7cfa1891d7afb2c91bb9abd34b0cc7ce2a311c1fb5ea0a469f`.
The preparation validator also checks that all original named placeholders are
retained in each changed template; the original `time_budget` output remains.

`original-config-prespecified.json` records the full credential-free upstream
configuration. Compared with the second trial, its only upstream config-field
change is `prompts.custom_file`. `condition-manifest.json` freezes hashes of
15 scripts/configuration/evidence files, the topic and budgets, original-source
identity and shared transport limits. Runtime startup rechecks these hashes;
the child checks its complete normalized config before invoking the original
pipeline. Ruff passed all harness Python files. No run ledger or model response
exists for this condition at preparation time.

These prompt instructions cannot guarantee scientific compliance. Actual seed
coverage, complete successful execution, source/measurement selection, finite
aggregates, citation evidence and publication consistency still require
independent inspection. A future `done` status or PDF alone will not establish
success or parity, and no manual repair of original scientific output is planned.

## Prepared continuation of the paused attempt

The separate `resume_baseline.py`, `resume_support.py`, and `resume_worker.py`
continue this exact run/attempt from the original runner's Stage 2 checkpoint.
They do not create a new run, reset budgets, or replay Stage 1. The original
15-file condition manifest and all 354 scientific source/resource files remain
unchanged. A new `continuation-manifest.json` freezes the three continuation
files and their local test file, and references the original condition hash.

Before execution, the continuation verifies the paused ledger, workspace
hashes, checkpoint, original topic/model/budgets, actual usage and image identity.
It archives the entire prior workspace outside the upstream stage glob and
removes only the uncheckpointed Stage 2 directory before regeneration. Receipts
append with new identifiers to the original log; the archived copy preserves
earlier worker diagnostics.

The original ledger retains 3 attempted requests, 5,629 measured tokens and
0 execution seconds. The cancelled request's unreported actual cost is never
set to zero or included as invented measured usage. Its 7,127-token reservation
is carried as an additional admission hold in each subsequent atomic request
reservation, within the unchanged 800,000-token ceiling. Thus 787,244 tokens,
125 requests and 3,600 execution seconds remain admissible. Further unknown
responses retain their own reservations without counting an earlier carried
hold twice.

Local validation: Ruff passed the four new Python files; all 5 fake-port tests
passed. They cover read-only inspection, the exact token ceiling and subsequent
unknown usage, unchanged run/attempt identity and Stage 1 bytes, archived partial
Stage 2, appended receipts, the original runner receiving `from_stage=2`, and
blocking changed completed-stage files. No model, network or Docker call was
made by these tests or the default inspection. Hash comparison also confirmed
the real ledger, progress, original manifest and all 10 workspace files remained
unchanged across the read-only inspection.

The default command only prints the validated continuation plan:

```bash
.venv/bin/python .tmp/redesign-validation/baseline-protocol-preserved/resume_baseline.py
```

After explicit provider payload/destination authorization is confirmed by the
coordinator, the exact execution command is:

```bash
.venv/bin/python .tmp/redesign-validation/baseline-protocol-preserved/resume_baseline.py --execute >> .tmp/redesign-validation/baseline-protocol-preserved/parent.log 2>&1
```

This execution command has **not** been run. The third baseline remains paused;
continuation preparation provides no new scientific result or paper-quality
evidence. The older `run_baseline.py` starts a fresh run and must not be used to
continue this paused attempt. This continuation deliberately supports only the
recorded Stage 1 checkpoint; interruption after later stages needs a separate
checkpoint/state review.

## User-authorized continuation started

The user explicitly replied “允许，按原预算继续验收” for the configured provider
origin `https://sub2api.us-sanjose2.xsms.eu.org`, model `gpt-6-astra`, and the
research prompt/public literature/generated code/results/manuscript payload.
The coordinator confirmed that authorization. `continuation-authorization.json`
records it; no repeated consent is required for this scope.

The exact prepared continuation command started at approximately 16:25:13 UTC
on 2026-10-18, tool session 50279, parent PID 3955729 and worker PID 3955910.
`continuation-start.json` records these identifiers. The default sandbox could
not access Docker and exited at preflight without a provider call or research
state mutation; the authorized escalated invocation passed image verification
and resumed Stage 2 in the original attempt. Stage 1, 3 existing requests,
5,629 measured tokens, the 7,127-token unknown-usage hold and all original hard
ceilings were retained. This supersedes the earlier “not run” preparation
status; final scientific/publication outcomes remain pending.
