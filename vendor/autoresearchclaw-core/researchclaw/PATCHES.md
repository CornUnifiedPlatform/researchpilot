# ResearchPilot adaptation of AutoResearchClaw

Source: `aiming-lab/AutoResearchClaw` at commit
`be4ba4755bf1b52220f25e13b2293b5956590070` (MIT), version 0.5.0.
`UPSTREAM.json` records the verified archive hash and each retained original file.
The installed package carries the same metadata as `researchclaw/upstream.json`.
Local changes do not imply endorsement or scientific quality parity.

## Preserved scientific algorithms

Stages 1–21 use the original topic/problem decomposition, query construction,
public metadata search, screening, knowledge cards, synthesis, multi-perspective
hypothesis generation, experiment design, CodeAgent architecture/generation/AST
validation/execution repair/review, scheduling, actual execution/refinement,
analysis/figure-agent workflow, research decisions, outlines, three-pass section
writing, peer review, manuscript revision, quality scoring and knowledge archive.
Their prompt banks, domain profiles, metrics/validation helpers and necessary data
resources are retained. Stage 22 uses an application-owned bilingual publication
service and the upstream pure Markdown conversion helpers. Stage 23 verifies the
exact resulting immutable candidate through the parent publication service.

## Explicit application boundaries

- `facade.py` selects one substantive upstream stage; the application owns order,
  persisted state, approvals, user feedback, bounded repair loops and promotion.
- `ports.py`, `worker.py` and `llm/client.py` replace direct provider connections
  with framed anonymous-pipe requests to the official Swarmflow parent. Provider
  errors and budget/cancellation failures cannot be swallowed by upstream fallback
  handlers. The worker receives no provider credentials or SQLite connection.
- `experiment/factory.py` and the figure renderer request parent-owned isolated
  CPU execution. No generated Python or TeX runs on the host. Package installation,
  remote execution, GPU use and network execution fallback are excluded. A trusted
  wrapper records actual container Python/package versions for reproduction.
- `hardware.py` reports the configured isolated CPU capabilities; experiment
  design no longer claims an RTX 6000 GPU or downloadable benchmark availability.
- Original CLI, runner/executor, direct-provider implementations, remote/host
  sandboxes, autonomous agents and Gemini image generation are not distributed.
  Configuration retains upstream dataclasses but not standalone configuration
  loading. Benchmark/figure searches requiring unsupported external execution are
  disabled. Public literature metadata retrieval remains available.

## Evidence and failure corrections

- Empty literature search cannot fabricate references. Model-screened sources
  must match retrieved identities; original metadata is restored. Knowledge cards,
  protocols, code, schedules and scientific text must be actual structured output.
  Failed section writing cannot produce successful placeholder text.
- Screening and knowledge extraction use bounded batches of whole source records:
  complete inspected abstracts, stable identities and first-author/author-count
  display. Full author lists remain in source artifacts and bibliography. Writing
  and evidence review consume the screened source set with the same complete-text
  projection, avoiding model-budget exhaustion from large collaboration metadata.
  Colliding citation keys receive deterministic identity suffixes in both the
  registry and bibliography.
- CodeAgent executes the last repaired project and rejects repair exhaustion.
  Refinement binds selected code to the actual successful execution and retains
  the previous measured baseline when a candidate worsens. Metrics must be finite
  and receipts successful; stale result files cannot establish a new execution.
- Generated-code scope checks follow lexical/control-flow bindings; only proven
  unconditional reads before assignment are hard errors. Conditional, deferred
  and exceptional cases remain explicit review warnings and require isolated
  execution. Automatic insertion of `variable = None` is disabled because it can
  alter scientific semantics. Missing cross-file exports remain hard errors.
- Repair responses must name complete existing files and preserve their public
  interfaces and entry point. Explanatory snippets, truncated files and syntax
  errors cannot replace a project; valid helper-only repairs merge with unchanged
  files. Repair prompts include affected files and the other module interfaces.
  Generated code checkpoints, model responses and completed port receipts are
  saved before hard validation, including when an attempt fails.
- CodeAgent retains architecture planning and sequential implementation while
  requesting two to four focused modules for bounded CPU studies. Numerical
  instability must fail execution; prompts cannot substitute invented finite
  measurements or present an incomplete training loop as a successful run.
- Experiment selection binds the exact successful execution response, source
  hashes and scalar measurements, including the post-repair execution. Failed,
  cancelled and timed-out refinements cannot displace a valid baseline. Undefined
  ratios, non-finite measurements and conflicting stdout/result values fail
  validation; none are converted into finite scores.
- Analysis, drafting, peer review and verified tables share the selected-execution
  reader. They cannot independently promote richer or apparently better historical
  attempts. Metric paths retain their complete condition/regime/tag dimensions;
  only explicit `seed=` labels and the configured metric enter derived seed
  tables. Unknown positional dimensions are not pooled into guessed paired tests.
  A process execution count is not presented as a scientific replication count.
- Figure publication requires explicit critic approval without critical findings.
  Rejected or missing reviews stay in process history, including when all figures
  fail. Rendering moves prior same-name images into history and requires the new
  image hash in the current isolation output receipt. An empty selection manifest
  cannot re-add files by directory glob. Drafts cannot promise a missing framework
  diagram or later image-generation service.
- Compute hints describe the actual environment: no pre-installed
  `experiment_harness`, bounded 64 KiB stdout/stderr, and complete detailed
  measurements saved to result files. Budget pressure must not silently remove
  approved conditions/seeds; incomplete execution remains failed.
- Code-generation and repair prompts in the ML, HEP and biology banks preserve
  approved seed identities/counts and every condition/grid value instead of
  imposing three seeds or eight conditions. Shared RL and timeout guidance use
  the same constraint. Budget infeasibility requests experiment-design revision
  and user approval in manual mode, rather than silently changing the protocol.
  Iterative refinement receives the complete approved plan, including seed and
  condition fields after the former 4,000-character cutoff. This is a prompt and
  input-preservation correction, not a new automatic stage-transition mechanism.
- Full scientific artifacts and selected raw code/results enter writing and review
  without arbitrary string truncation. Manuscripts target a complete research
  argument, roughly 4,500–6,500 English words or 8,000–12,000 Chinese characters.
  Truncated model output is a recoverable failure.
- A separately requested communication/reproducibility review supplements the
  scientific review. Actual response model identities are recorded. Evidence audits
  bind the exact manuscript and source registry hashes, exact retrieved source
  excerpts and individual measurement identifiers. Publication rejects stale audits.
- Failed quality/evidence checks return bounded repair decisions; manual approval
  cannot bypass scientific checks. The final package contains compact evidence,
  exact executed source, actual dependency versions and selected figures rather
  than internal prompts, failed attempts or superseded artifacts.
- `provenance.py` hashes installed code/prompts/resources at worker start. Each
  registered stage output includes the frozen identity and per-file manifest;
  final publication retains the identities of its contributing stages.

## Validation boundary

Adapter fixtures execute actual scientific stage functions with deterministic
model/execution responses; they establish control/data-flow correctness, not real
paper quality. Live model, Docker, PDF, independent reproduction and original-core
paired-study results are recorded separately in the active task validation report.
