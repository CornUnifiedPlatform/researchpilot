# Pinned upstream paired baseline

## Identity and scope

The baseline uses the original AutoResearchClaw commit
`be4ba4755bf1b52220f25e13b2293b5956590070`, copied from the verified fixed-commit
checkout into `.tmp/redesign-validation/baseline-harness/upstream/`. All 354
original package source/resource files are recorded in `source-manifest.json` and
verified before every baseline start. The original MIT license is retained.
The production scientific fork and its manuscript/citation fixes are **not** used
for the baseline. Its only shared components are the actual Swarmflow model
transport, budget accounting and isolated CPU execution service.

The prespecified question/model/budget is in
`.tmp/redesign-validation/paired-study.json`: Huber versus OLS/ridge under Gaussian
and heavy-tailed noise, response contamination 0/5/15%, at least five matched
seeds, clean-test RMSE/coefficient error and threshold sensitivity; English;
`gpt-6-astra`; 128 provider calls, 800,000 actual response tokens and 3,600 seconds
of aggregate isolated execution wall time. The last limit is the product's
`cpu_seconds` accounting convention, not measured processor CPU time.

## Preserved upstream behavior

One credential-free trusted worker imports the original `researchclaw` namespace
and invokes original `pipeline.runner.execute_pipeline` with automatic gate
approval. Original stage contracts, prompt banks, domain detection, literature
retrieval/screening/extraction, code agent, refinement, decision rollback,
experiment repair, best-analysis promotion, writing, review, quality gate,
templates/converter/compiler repair and final citation stage are retained.
The wrapper around `execute_stage` only records started/finished events; it does
not edit stage results. Original `LLMClient.chat` remains unchanged.

The original final citation stage may edit manuscript/bibliography after export.
This behavior is intentionally preserved and will be inspected for PDF/source
consistency. Original graceful-degradation behavior is also retained and reported;
an upstream `done` status alone will not establish scientific or publication
quality in the comparison.

## Explicit transport/configuration changes

- `LLMClient._raw_call` sends exact messages, requested model, output bound,
  temperature and JSON mode through private IPC to the same official
  `openjiuwen==0.1.19` Swarmflow role executor used by the product. Response usage
  and framework events are persisted in a separate budget ledger. No provider
  credential enters the child. Public `ipc://parent`/`parent-owned-ipc-no-secret`
  sentinels satisfy the upstream nonempty-configuration guard; they cannot reach
  a provider. Model fallback is disabled for this declared single-model pair.
- `DockerSandbox._execute` uses the parent CPU service while retaining the
  original `run`/`run_project` staging, immutable experiment harness and metric
  extraction from actual stdout/results. Factory host fallback is replaced by a
  direct isolated Docker backend. No package installation, setup scripts or
  generated Python run on the host. The image is prebuilt and offline.
- The original figure renderer's two execution transports call the parent CPU
  service. Only absolute mount paths are translated to the container project
  directory. Figure planning, generated scripts and critique remain upstream.
- The original compiler keeps its sanitization, bibliography passes, error
  parsing and repair loops. Only `_run_pdflatex`/`_run_bibtex` send an allowlisted
  single compilation pass through the parent CPU service. `pdflatex` receives
  `-no-shell-escape`. Original templates and source conversion are retained.
- Hardware reports the actual available CPU-only resource class instead of
  probing host accelerators. The child has a clean allowlisted environment,
  workspace-only writes and a host subprocess audit guard. Unexpected host
  execution terminates the attempt rather than using an unsafe fallback.
- Both arms use `researchpilot-cpu:1`, 2 CPUs, 2,048 MiB RAM, 128 PIDs, no
  experiment network and the same output limit. Exact image digest/packages are
  preserved in `isolation-preflight.json`.
- External OpenCode/CLI providers, Gemini image generation and benchmark
  HF/web dataset discovery are disabled: they require separate credentials,
  uncontrolled agents, or downloads prohibited by this study. Ordinary public
  literature HTTP remains enabled in the baseline's original defaults.

## Declared default differences

We preserve upstream scientific defaults under the same overall budgets, rather
than copying the production fork's reduced iteration counts into its comparator.

| Setting | Original baseline | Current product default |
| --- | --- | --- |
| Experiment job timeout | 300 seconds | 300 seconds, clamped to remaining budget |
| Refinement iterations | 10 | 2 |
| Refinement duration | upstream automatic 3 × job timeout | 2 × job timeout |
| Code hard repair / execution repair / review rounds | 4 / 3 / 2 | 2 / 2 / 1 |
| Benchmark-agent iterations | 2 | 1 |
| Figure target / repair rounds | 3–8 / 3 | 2–4 / 2 |
| Literature results per query | 40 | 20 |
| Quality threshold / graceful degradation | 0.0 / enabled (original defaults) | 6 / disabled |
| General web-search feature | original enabled defaults | disabled |

These differences must be considered when interpreting cost, completeness and
quality. The baseline is the original workflow under shared resource ceilings,
not a claim of identical random draws or identical prompts to the adapted product.
Public retrieval availability and rate limits are recorded in worker diagnostics.

## Evidence and run status

The executable harness is `.tmp/redesign-validation/baseline-harness/`:
`run_baseline.py`, `baseline_adapter.py`, `baseline_worker.py`,
`baseline_patches.py`, `baseline_ports.py`. `progress.json` gives the active
workspace, actual usage and stage results; `parent.log` and the workspace's
`worker-stderr.log` preserve diagnostics. `transport-receipts.jsonl` preserves
full model requests/responses and generated execution/compilation receipts.
The workspace retains original stage directories and upstream rollback history.
The final progress file includes output hashes.

The separate SQLite run is explicitly a **budget ledger**, not a product run
passing the new publication contract. It must never be presented as a completed
ResearchPilot publication. Original pipeline outcomes and independent PDF/science
inspection determine baseline success/failure.

A preliminary launch with empty model configuration silently used upstream
templates (0 provider calls). It was stopped during literature collection and is
retained as `invalid-no-provider-preflight-*`; it is excluded from the pair.
The corrected formal run ended with a recorded budget refusal during Stage 10;
the complete outcome is below. No fabricated or repaired baseline output replaces it.

The independent transport smoke completed with all five checks passing: host
subprocess denied, outside-workspace write denied, original sandbox execution
with parsed measured stdout, original compiler producing a real PDF, and its
BibTeX pass producing a `.bbl`. Evidence is `transport-smoke-result.json`; it used
fixed transport fixtures and no model calls, so it is not scientific evidence.

## Observed upstream diagnostics

The original Stage 9 design retained the prespecified synthetic regression
question, both Gaussian/t3 noise and 0/5/15% contamination, ten matched seeds,
clean-test prediction/coefficient errors, a Huber epsilon sweep and paired
bootstrap uncertainty. Its domain-detection log temporarily changed from
economics to genomics; the actual resulting design remained on topic.

During Stage 10, original `check_variable_scoping` treated uses inside the same
`if` branch, and variables assigned in both branches, as `UnboundLocalError`.
`static-check-reproducer.json` records minimal safe and genuinely unsafe cases:
the original checker warns on all three. Source cause: it scans all later AST
name loads using line number alone, without checking control-flow reachability.
The model challenged those diagnostics, but the original repair extractor later
treated an explanatory code block as a replacement `main.py`. The first real
isolated execution failed with `NameError: actual_json`; the next repair produced
a helper-only entry file that exited successfully without running a study. The
original subsequent code reviewer requested revision with three critical issues,
then four issues in its second round. These are preserved upstream outcomes,
not patched baseline behavior. The safe-branch false positive was also reproduced
against the current production vendor and reported to the coordinator as a
separate integration defect; no product validator was changed by this owner.

## Formal run outcome

Run `b0e7af4e0e3942b09472c16a2a72d9f2` started at
2026-10-18 10:49:28 UTC and ended at 11:32:23 UTC (42.9 minutes).
It completed original stages 1–9 and stopped during Stage 10's additional
deep-quality repair request. The recorded error is `token_budget_exhausted`:
“Remaining tokens cannot accommodate the complete context.”

- Actual provider usage: **30 requests, 649,121 tokens**, all `gpt-6-astra`.
  Stage 10 alone consumed 546,580 tokens.
- Two actual isolated executions used 0.556 and 0.531 seconds respectively,
  billed as two aggregate seconds under the product's per-job rounding rule.
  The first failed; the second exited zero with empty stdout/stderr and did not
  execute a scientific study. No measured scientific result is claimed.
- The nominal token ceiling was 800,000; actual unused tokens were **150,879**.
  This was **not** an assertion that 800,000 tokens had already been spent.
  The shared model bridge uses a conservative UTF-8-byte upper bound to reserve
  the complete input plus output before calling a provider. The next large
  context could not fit that reservation. This shared transport restriction is
  a material limitation of the paired budget experiment, in addition to the
  original checker/repair behavior.
- All **354 original source/resource hashes remained unchanged** after the run.
  The workspace preserves 179 files plus full transport receipts and original
  diagnostics. `baseline-result.json` summarizes exact usage, source identity,
  stage completion and execution receipts; `progress.json` contains file hashes.
- **No paper or scientific PDF was produced.** The separate compiler-smoke PDF
  is only a transport fixture and must not be substituted for a baseline paper.

The paired paper-quality comparison remains unavailable. This run demonstrates
an observed upstream failure under the declared shared budget/transport; it does
not show manuscript superiority, parity, or general AutoResearchClaw quality.
AC7's requirement to preserve and compare both scientific PDFs remains open.
A further attempt requires an explicitly recorded comparison decision (for
example, a larger matching budget for both arms), while preserving this failed
attempt and keeping the baseline's original scientific code unchanged.
