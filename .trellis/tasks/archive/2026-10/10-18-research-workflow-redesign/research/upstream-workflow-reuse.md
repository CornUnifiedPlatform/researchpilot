# Research: Preserving AutoResearchClaw's substantive workflow through explicit runtime ports

- Query: Compare pinned upstream core reuse, selective adaptation and reimplementation; identify a concrete route preserving the 23 stages, generated experiments, refinement, writing/review and deliverables under genuine official Swarmflow execution and one durable state owner.
- Scope: Mixed (local project and downloaded upstream source; no model calls or generated-code execution).
- Date: 2026-10-18

## Findings

### Recommendation

Use a **pinned, attributed fork of the upstream research core**, retaining its substantive stage implementations and prompt banks, with explicit model, execution and artifact ports. ResearchPilot's SQLite-backed service remains the sole authority for run/stage/approval/revision state; official openJiuwen 0.1.19 Swarmflow executes every model-backed research role. Do not invoke upstream `execute_pipeline` as a second orchestrator. Do not replace upstream stages with calls into the existing fixed classification runner.

This is a larger core reuse than the archived recommendation. The older research explicitly proposed reducing the workflow and using fixed experiments for an MVP; that tradeoff is now rejected by the user's requirements. Reuse the actual code-generation, experiment-improvement, section-writing and review algorithms, with reviewable patches around integration and correctness defects. The inspected nine stage modules plus `code_agent.py` and `_helpers.py` contain 14,998 lines. Recreating those behaviors in a new thin stage table would be a substantial rewrite, not a small equivalent implementation.

| Route | What it preserves | Main cost / incompatibility | Assessment |
| --- | --- | --- | --- |
| Install unmodified upstream package and run the full engine | Most upstream behavior immediately | Own checkpoint/HITL state, direct provider clients, global configuration, unsafe host execution fallbacks, weak final gates; would still need patches | Not the preferred integration |
| Pin upstream core and add explicit ports (recommended) | Real 23-stage algorithms, prompts, code repair, iterative execution, writing/review, export utilities | Maintained patch set, stricter correctness gates, packaging/import tests | Best fit for fidelity and existing architecture |
| Copy a handful of leaf utilities and reimplement stages | Small dependency surface | Highest risk of repeating the reduced workflow; loses experiment and writing depth unless extensive work is redone | Appropriate only for selected helpers around the retained core |
| Reimplement everything | Full application control | Must independently reproduce substantial research behavior and validation | Unjustified for this goal |

Full-engine adaptation is not simpler after accounting for the user's manual-stage approvals and official framework requirement. `runner.execute_pipeline` already owns checkpointing, gates, recursive PIVOT/REFINE, best-result promotion and packaging (`pipeline/runner.py:431`, `:660`, `:702`, `:915`). It would require nearly the same execution-port patches plus an additional reconciliation problem with SQLite. Retain stage algorithms; move loop decisions and finalization into the existing state owner.

### Source identity, license and proposed copy boundary

All upstream paths below are relative to `/tmp/researchpilot-upstream/AutoResearchClaw/AutoResearchClaw-main/`.

- Declared package version is `researchclaw==0.5.0`, Python `>=3.11`; mandatory dependencies are `pyyaml>=6`, `rich>=13`, `arxiv>=2.1`, `numpy>=1.24` (`pyproject.toml:1-13`). Project Python `>=3.11,<3.14` is compatible. ResearchPilot already has NumPy, pandas, scikit-learn, matplotlib and httpx; SciPy is present transitively through scikit-learn but should be declared directly if core analysis imports it. Pin tested versions in the project lock/reproduction environment rather than carrying unbounded upstream dependency ranges.
- Root license is MIT, copyright 2026 Aiming Lab (`LICENSE:1-20`). Preserve license and copyright with copied substantial code, maintain a provenance manifest and list local patches. Exclude independently vendored `external/agents/`; root MIT is not sufficient evidence for all third-party content. Preserve conference style-file headers and inventory their terms when including them.
- This extracted snapshot has no verified source revision identity. A SHA observed near download in earlier research is not proof the extracted tree corresponds to that SHA. Verified local content fingerprint: `64f4c4102c14fa5daf4b683ec92824c7b595752198fec273c2f5980feeebcf7c` for `pyproject.toml`, `LICENSE`, then sorted files under `researchclaw/` excluding `__pycache__`, hashing each relative POSIX path, NUL, bytes, NUL. It covered 356 files / 3,386,395 bytes. This is an audit fingerprint, not a Git commit or release authentication.
- Preferred reproducible delivery: a local `vendor/autoresearchclaw-core/` package (or equivalently a checked-in immutable wheel plus patches) with source manifest, upstream license, hashes, patch rationale and tests. Avoid an unpinned Git URL, `main`, or runtime dependence on `/tmp`. Preserve the `researchclaw` import namespace inside the local distribution initially to avoid mass rewriting all imports; use one installed core version and import it only from the ResearchPilot adapter.

Proposed **explicit inclusion surface**, to refine with an import smoke test before implementation proceeds:

1. `pipeline/stages.py`, `contracts.py`, `stage_impls/`, `_helpers.py`, `_domain.py`, `code_agent.py`, `verified_registry.py`, `paper_verifier.py`, `requirements_judge.py`, and decision/repair helpers only where called. Preserve hypothesis debate/tournament utilities if enabled; they must use injected role clients.
2. `prompts/`, `config.py` or a compatible reduced config facade, `adapters.py` interfaces, hardware profile data types, `domains/` detector/schema/prompt adapters and CPU-capable YAML profiles, `data/` framework documentation/seminal metadata used by prompts. Include non-Python package data explicitly.
3. `literature/` search/normalization/verification and their required network/cache helpers; use project credential and timeout policy. Built-in metadata remains a candidate source requiring verification.
4. `pipeline/code_agent.py` plus experiment metrics/validator/harness/visualization helpers. Replace the sandbox factory implementation with the project's execution port. Keep static metric parsers from `experiment/sandbox.py` by extraction or a safe utility module; importing parsers must not silently expose an execution fallback.
5. `agents/benchmark_agent/`, `agents/code_searcher/`, `agents/figure_agent/` only for the called CPU paths. The chart planner/code/reviewer are useful, but their renderer must use the same execution port. Concept-image generation providers are optional and excluded from the required baseline.
6. `templates/` conversion/table/quality helpers and selected style assets; publication compilation goes through a controlled compiler port with English and Chinese support.

Exclude production entrypoints and their behavior: upstream CLI/server/frontend, `runner.execute_pipeline`/`execute_iterative_pipeline`, HITL polling/session store/workshops, cron/message/cloud/Overleaf/messaging, ACP/OpenCode/CLI agents, SSH/Colab/Collider/Biology/Stat sandboxes, MetaClaw global memory, automatic host package installation, and GPU image defaults. Remove optional imports where a disabled branch is removed; do not satisfy them by vendoring entire unrelated subsystems. The current `config.py` has lazy imports of `domains.deploy` and `hitl.config` (`:1079`, `:1756`); a reduced validated config constructor avoids accidentally loading those systems. The source dependency closure is not yet a packaged/runtime-tested exact file list.

### Stage IDs and artifact contracts

Authoritative stage IDs are `pipeline/stages.py:22-63`, phase groups `:154-181`, and I/O plus definitions of done are `pipeline/contracts.py:30-207`. The below outputs are baseline contracts; final delivery must add stricter PDF/citation/evidence requirements.

| ID / stable name | Actual work / input | Principal outputs |
| --- | --- | --- |
| 01 `topic_init` | Scope the question and resource constraints | `goal.md`, `hardware_profile.json` |
| 02 `problem_decompose` | Prioritize subquestions from the goal | `problem_tree.md` |
| 03 `search_strategy` | Plan multiple queries and data sources | `search_plan.yaml`, `sources.json`, `queries.json` |
| 04 `literature_collect` | Retrieve and normalize real candidate records | `candidates.jsonl`, bibliography/search provenance |
| 05 `literature_screen` | Relevance/quality screening of candidates | `shortlist.jsonl`, exclusion/screening record |
| 06 `knowledge_extract` | Source-grounded structured knowledge cards | `cards/` |
| 07 `synthesis` | Cluster findings and identify research gaps | `synthesis.md` |
| 08 `hypothesis_gen` | Generate and compare falsifiable hypotheses | `hypotheses.md`, perspective records |
| 09 `experiment_design` | Design controls, baselines, ablations, metrics | `exp_plan.yaml` |
| 10 `code_generation` | Blueprint, generate multiple files, validate, execute/fix, review | `experiment/`, `experiment_spec.md`, architecture/repair log |
| 11 `resource_planning` | Bound CPU/time/memory/run schedule | `schedule.json` |
| 12 `experiment_run` | Execute the generated project and preserve actual results | `runs/`, stdout/stderr, results and run metadata |
| 13 `iterative_refine` | Revise code from measured feedback, rerun, compare/select | `refinement_log.json`, `experiment_final/`, versioned trials |
| 14 `result_analysis` | Statistical/condition analysis and figures | `analysis.md`, experiment summaries, figures/data |
| 15 `research_decision` | Evidence-based PROCEED/REFINE/PIVOT | `decision.md` and typed decision |
| 16 `paper_outline` | Construct detailed evidence-based paper argument | `outline.md` |
| 17 `paper_draft` | Sequential substantive section writing | `paper_draft.md`, draft quality/evidence records |
| 18 `peer_review` | Multiple review perspectives over draft + experiment evidence | `reviews.md`, `review_provenance.json` |
| 19 `paper_revision` | Address review comments in a revised manuscript | `paper_revised.md`, explicit response/change mapping |
| 20 `quality_gate` | Assess evidence, completeness, review and paper quality | `quality_report.json` |
| 21 `knowledge_archive` | Research retrospective and reproducibility index | `archive.md`, `bundle_index.json` |
| 22 `export_publish` | Render source, figures, tables, bibliography and PDF candidate | `paper_final.md`, `paper.tex`, `references.bib`, `paper.pdf`, `code/` |
| 23 `citation_verify` | Resolve bibliography, check citations, reconcile final paper | `verification_report.json`, `references_verified.bib`, verified final package |

`pipeline/executor.py:567-591` maps every ID to a concrete `_execute_*` function. Retain eight display phases while showing and approving all 23 actual stages. For 15 REFINE return to 13; PIVOT return to 08 (`stages.py:129-134`). The application must persist iteration count, reason and new input revision. Quality rejection routes to 16 or the earliest affected stage. Reaching a retry/iteration budget is a recoverable unresolved outcome, never permission to force a scientific success.

### Concrete callable boundaries

The existing upstream stage function boundary is already close to the needed port:

```python
result = stage_callable(
    stage_dir, run_dir, core_config, adapters,
    llm=swarmflow_role_client,
    prompts=prompt_manager,
)
```

`StageResult` contains stage/status/artifacts/error/decision/evidence refs (`pipeline/_helpers.py:35-43`). Expose a small supported `run_stage(stage_id, context, ports) -> CoreStageResult` facade over the explicit mapping. Do not depend on a globally monkey-patched private map in production. The facade validates input revisions, collects artifacts, runs contract checks and translates failures; it does not persist a checkpoint or approve itself.

**Model port:** upstream calls `llm.chat(messages, system=..., json_mode=..., max_tokens=..., strip_thinking=...)`, returning content/model/token usage/finish reason (`llm/client.py:56-66`, `:239`; `_helpers.py:755-813`). Implement that compatibility protocol by submitting a genuine Swarmflow role task. Existing `backend/researchpilot/agents/swarmflow_workflow.py:11-30` invokes official `swarmflow.agent`; `runtime.py:810-841` imports official `run_swarmflow`, `DeepAgentSpec` and `WorkflowObserver`. Extend the current structured-result-only bridge to return raw generated content with metadata; wrapping long code/text in a forced JSON object unnecessarily increases truncation risk. Keep role labels such as literature extractor, implementation architect, experiment coder, experiment reviewer, manuscript author and manuscript reviewer at each call, not a decorative outer workflow event around direct upstream HTTP calls.

Upstream code is synchronous. Prefer **one trusted core worker subprocess per active stage attempt**, launched with a clean environment and a private attempt directory. The worker contains no SQLite writer or model credentials. Its synchronous `RoleClient.chat` sends a typed request over a private IPC pipe to the application's asynchronous Swarmflow host; the host returns content and actual usage metadata. Execution-port requests use the same IPC control boundary so the host owns and can terminate every isolated experiment/chart/compiler handle. Send logs on a separate channel from framed protocol records. Validate stage ID, attempt ID, allowed operation and artifact containment; do not accept arbitrary import names or host shell commands from IPC. Kill/reap the worker and owned execution children after cooperative abort times out. Partial files remain uncommitted and can be inspected or retried, never silently marked done.

This subprocess boundary resets forced-domain/skill/cache globals between attempts and makes a stuck synchronous stage bounded; it is **not** the generated-code security sandbox. The production execution port still provides that isolation. A thread bridge using `asyncio.run_coroutine_threadsafe` is feasible for a first interface test, but not a sufficient production cancellation design: cancelling `to_thread` does not stop the work. Do not nest `asyncio.run` or block the API event loop with `.result()`. Tie every request to run/revision/attempt IDs, reject stale results before commit, check budgets between core operations, and apply an overall stage deadline in addition to individual model/experiment deadlines. The application owns callback accounting, including failed/invalid model responses; do not double-count core `LLMResponse` totals and framework callbacks.

Suggested adapter ownership (names proposed, not existing code): `researchpilot/integrations/autoresearchclaw/{worker,protocol,stage_adapter}.py` owns the trusted worker and stage dispatch; `agents/swarmflow_workflow.py` plus a factored role executor owns actual model calls; `tools/generated_execution.py` owns sandbox handles/resources; `tools/publication.py` owns compilation and final checks; `service.py`/`storage.py` alone own stage/revision/approval commits. The versioned core owns scientific stage algorithms and prompt banks, with no application API imports. The adapter contract tests must exercise that exact separation.

Patch points that otherwise bypass that port:

- `executor.execute_stage:634-648` constructs `LLMClient.from_rc_config` internally; bypass that wrapper or add explicit injected client support.
- `_review_publish._build_reviewer_or_generator:134-159` calls `build_reviewer_llm`; `_synthesis.py:12`, `:122-157` calls panel/reviewer factories. Route these to injected role/model clients; preserve actual model provenance. Distinct personas on one model do not establish independent models.
- Optional OpenCode/ACP/agentic branches launch their own agents; exclude them from this CPU-local product baseline.

**Artifact port / workspace:** upstream `_read_prior_artifact` and `_find_prior_file` glob all `stage-*` folders (`_helpers.py:398-441`), and writer scans `stage-14*` and `stage-13*` (`_paper_writing.py:1365-1408`). Materialize one attempt-local workspace containing only current valid dependency artifacts under the expected stage directory names. History belongs outside this glob root. The database's approved revision manifest selects inputs; a newer directory name must never override it. Stage output files are uncommitted candidates until service checks the attempt and registers them atomically. A human edit produces a new approved input revision and invalidates dependent outputs. Retain human guidance as explicit versioned input, not an upstream `hitl/response.json` polling loop.

**Execution port:** expose `run_project(project_dir, entry_point="main.py", timeout_sec, env_overrides=None) -> SandboxResult`, plus `run(code, ...)` for old single-file callers. Result must include return code, bounded stdout/stderr, elapsed time, timeout/cancel status, validated metric artifacts and execution provenance. `pipeline.code_agent.CodeAgent(..., sandbox_factory=..., experiment_config=...)` already supports this injection (`code_agent.py:166`, `:1397-1434`). Stage 12 and 13 instead import `create_sandbox` locally (`_execution.py:141`, `:585`); patch those sites to use the supplied execution port too. Every smoke test, repair test, final run and generated chart must go through the same boundary.

**Finalization port:** reuse conversion/results-table/bibliography utilities, but publication is a two-step prepare/commit. Stage 22 produces a PDF candidate; stage 23 validates references and triggers recompilation if citation cleanup changes sources. Only then can the service create the current deliverables manifest and mark publication complete. Do not publish Stage 22 PDF with a subsequently filtered Stage 23 bibliography. Bundle selection should follow `runner._package_deliverables:915` as a reference, not its all-files archive index.

### Real experiment and paper behavior to preserve

- Stage 10 is not a prompt returning a fixed plan. `_code_generation.py:617-716` constructs `CodeAgent` and persists blueprint/logs; `CodeAgent.generate:192-280` runs architecture planning, sequential per-file generation, AST hard-validation repairs, execution/fix and review. Tree search is optional by default (`CodeAgentConfig:42-80`). Keep these default substantive phases; CPU limits can reduce trial counts without replacing generated algorithms with the Wine/Digits matrix.
- Stage 12 executes the project and persists `run-1.json`, metrics, output and structured `results.json` (`_execution.py:302-409`). Preserve arbitrary CPU-computable experiment structure with a validated result protocol. Dataset selection must be optional/plan-driven for generated experiments; existing Wine/Digits/upload can remain available fixtures. Domain feasibility should reject unavailable resources honestly rather than reinterpret unrelated topics as classification.
- Stage 13 builds improvement prompts from current code/plan/results, reruns the changed project, records trials and preserves final selected source (`_execution.py:576`, `:1097-1140`, `:1253-1263`, `:1420-1457`). Trial selection needs explicit metric direction, condition coverage, code-to-results hashes and held-out evaluation rules. Preserving the algorithm does not endorse choosing a winner on the test set or promoting mismatched code/results.
- Stage 14 merges experiment/refinement evidence, analyzes conditions, and generates charts (`_analysis.py:35-104`, `:657-740`). Preserve raw measurements and exclusions. Generated stdout claims alone are not proof the code executed the described experiment; inspect code/protocol and verify expected condition/seed coverage.
- Stage 17 `_write_paper_sections:333-667` uses three sequential calls: title/abstract/introduction/related work; method/experiments; results/discussion/limitations/conclusion. Its English targets yield several thousand words, rather than the current 2,000–3,500 Chinese-character report. `_validate_draft_quality:689` checks section balance, list density, citation patterns and methodological presentation; keep the feedback loop but adapt length checks for Chinese rather than `str.split()`.
- Stage 18 supplies the complete draft and collected experiment evidence to reviewer prompts (`_review_publish.py:164-265`); Stage 19 actually rewrites and checks excessive shortening (`:268-430`). Persist response-to-review mapping and rerun quality checks. The upstream length-preservation fallback can retain the original draft plus review notes, so `paper_revised.md` existing does not prove reviewer requests were resolved.

### Isolation and all identified execution paths

The CPU-only constraint is independent of isolation. The existing reviewed fixed runner may execute as a clean-environment subprocess; arbitrary generated Python cannot inherit that trust. No production fallback to host execution is acceptable in the proposed design.

Main-session follow-up preflights confirmed host Docker Server.Version **29.2.1** and a harmless `bwrap --unshare-all --die-with-parent --ro-bind / / --proc /proc --dev /dev -- /usr/bin/true` exit 0. Initial Docker reads from this tool's restricted sandbox returned permission denied, which is a tool permission boundary, not evidence that the host daemon is unavailable. These probes do not establish that a CPU image is installed or a production mount/resource policy is secure. Do not reuse the broad `--ro-bind / /` probe as production configuration.

Use a separately built pinned CPU image or a narrowly configured Linux namespace runner, clean environment, disabled network during generated execution, explicit readonly input mounts, one writable attempt directory, no project `.env`/home/daemon socket mounts, no GPU, bounded CPU/memory/process count/wall time/output, and process-group/container cleanup. Code and chart execution must be denied when isolation is unavailable. Dependency preparation is a separate controlled operation from running model-produced `setup.py`; the generated program does not get arbitrary host `pip install` or credentials.

| Path / source anchor | Risk or behavior | Required treatment |
| --- | --- | --- |
| `experiment/factory.py:18-40` | Docker-unreachable silently returns `ExperimentSandbox` | Replace with fail-closed project factory |
| `experiment/sandbox.py:325`, `:428` | Generated single/multi-file code runs on host, inherited environment | Never use for generated projects |
| `pipeline/code_agent.py:968`, `:1407-1434` | Stage-10 exec/fix runs generated code before final experiment | Inject the same isolated executor from the beginning |
| `_execution.py:315`, `:1253`, `:1364` | Initial, iterative and second repair executions | Same executor + shared run resource budget |
| `agents/figure_agent/renderer.py:58-95`, `:262-275` | Generated plot code falls back to local subprocess | Replace renderer execution; no fallback |
| `pipeline/_helpers.py:336-380` | Detects imports and runs host pip automatically | Remove host installer; locked environment reports unavailable dependencies |
| `hardware.py:246-299`, `_topic.py:12` | Hardware detection can auto-install PyTorch | CPU capability inventory only, no runtime installs |
| `templates/compiler.py:745-767`, `:829-864` | Runs generated LaTeX/BibTeX as host subprocess; does not explicitly pass `-no-shell-escape` | Isolate compilation, use no-shell-escape/restricted file access and clean environment; support XeLaTeX for Chinese |
| `pipeline/opencode_bridge.py:294`, `:355-367`, `:479`; `experiment/code_agent.py:422` | Separate external code-agent CLI / tool execution | Exclude these optional paths; `pipeline/code_agent.py` is the desired pure orchestrator, not `experiment/code_agent.py` |
| `experiment/{agentic,ssh,colab,collider_agent,biology_agent,stat_agent}_sandbox.py` | Shell/remote/cloud/agent execution outside local port | Exclude modes and their configuration from public API |
| `experiment/git_manager.py:114` | Git subprocesses | Unneeded for source versioning; use content hashes and attempt directories |

Upstream Docker mode itself needs hardening: defaults are GPU enabled, `network_policy="setup_only"`, auto-install enabled (`config.py:301-312`). The command can add `NET_ADMIN`, degrade to keeping network available, mount writable user dataset cache and forward Hugging Face tokens (`docker_sandbox.py:373-481`). It has memory but lacks the proposed complete CPU/PID/read-only/security policy. Use the protocol, not these defaults. AST validators are quality aids, not a security boundary.

### Additional correctness patches required before claiming parity

1. Fail closed on unavailable model/literature: Stage 04 fabricates explicitly labeled placeholder candidates when search fails (`_literature.py:564-585`); multiple stages return defaults when `llm=None`. Never let those satisfy live stage completion. Store the failure and offer recovery.
2. Writer errors currently become placeholder sections (`_paper_writing.py:475`, `:547`, `:640`). Make missing sections/truncation a failed candidate requiring retry or budget adjustment. Long paper completion cannot be inferred from a nonempty Markdown file.
3. Preserve complete relevant evidence: `_build_context_preamble` clips goal/hypotheses/analysis/plan and human instructions to fixed character counts (`_helpers.py:1048-1127`); compiled-paper review sees only 12,000 TeX characters (`_paper_writing.py:1071`). Replace silent clipping with persisted evidence packets plus deliberate section-specific retrieval. Retain all raw data separately and require citation/result locators.
4. Final gates must be stricter than upstream. Stage 22 contracts omit PDF; Stage 23 can report DONE for unresolved or absent bibliography (archived research, `_review_publish.py:2723-2936`). Require a readable compiled PDF, resolved rendered in-text citations, matching references, no placeholder text and current evidence provenance before final delivery.
5. The upstream runner can force PROCEED after repeated empty metrics / max pivots (`runner.py:702-812`). Do not import this rule. Unresolved measurements remain failed/recoverable; a limitations section is not a replacement for the requested empirical evidence.
6. Upstream globals include forced domain profile (`domains/detector.py:40-49`) and a singleton user skill registry (`_helpers.py:54-64`). Use per-run configuration and controlled bundled skills; a different run or user home must not change another run's prompts. A serialized stage worker is a temporary concurrency constraint, not a durable fix for hidden globals.
7. Keep the paper and source provenance truthful. Metadata resolution does not verify claim support, reviewer persona diversity does not verify independent review, and metric-value matching does not verify a causal explanation. The project's existing evidence distinctions should survive reuse.
8. Revise the current 24-call / 80,000-token default resource budget. Multi-perspective hypotheses, sequential file generation, repair, three drafting calls, peer review and revision can exceed it legitimately. Estimate before run, expose bounded iteration settings, account every call, and stop recoverably when a user-set limit is exhausted. Do not hide quality reduction by silently disabling these core phases.

### Realistic executable validation approach

1. **Offline packaging/port proof:** import the pinned core from the installed project rather than `/tmp`; load every stage and package data. Run a deterministic fake `llm.chat` against the real core to prove stage routing and artifacts. Assert direct upstream provider factories and unsafe subprocess functions are unreachable. These are interface tests, not scientific quality evidence.
2. **Generated-program execution proof:** run a small reviewed fixture project through the production isolation port, verifying metrics/artifact provenance and timeout/cancellation cleanup. Test a controlled denied network attempt and denied access to a sentinel outside the mounted workspace. Verify missing isolation causes a recoverable error with no host execution. Test Stage 10 repair, Stage 12, Stage 13 and chart generation all use the same port and budget.
3. **Substantive-loop tests:** fake a runtime error then corrected generated project; a refinement with worse metrics; a peer review requesting a specific correction; failed/truncated manuscript generation; empty literature; citation cleanup requiring recompilation. Check code/results pairing, revision provenance and that no stage passes solely from a filename existing.
4. **Actual official Swarmflow integration:** one real topic with small CPU numerical/simulation or regression experiment outside the old fixed classification matrix. Record framework role start/completion events, provider usage, generated source hashes, execution logs, raw results, manuscript sections, review-response changes and PDF checks. This demonstrates the algorithm path and framework integration; fakes cannot replace it.
5. **Manual/auto equivalence:** use the same stage core, exercise every manual checkpoint through an API client, edit and rerun several distinct stages, restart service while waiting, and reject stale approvals. Confirm auto uses the same work and artifacts without routine approval stops.
6. **Paper comparison:** preserve baseline upstream output under the same topic, model, CPU/data/iteration budget and source availability. If raw upstream is used, run it in a separate isolated baseline environment to contain its host fallbacks. Compare literature coverage and claim support, experiment controls/results, method reproducibility, substantive sections/reviewer revisions, rendered citations, layout and clean package contents. Explain differences in compute/settings and quality gaps; workflow coverage or longer PDF does not establish parity.

## Files found

- `.trellis/tasks/10-18-research-workflow-redesign/prd.md` — current user requirements and acceptance criteria.
- `.trellis/tasks/archive/2026-10/10-17-researchpilot/research/autoresearchclaw.md` — earlier upstream inspection and now-rejected MVP tradeoffs.
- `backend/researchpilot/agents/runtime.py`, `swarmflow_workflow.py` — actual official framework bridge, accounting and restricted worker tools.
- `backend/researchpilot/tools/README.md` — existing fixed scientific tool and evidence contracts.
- Upstream `pipeline/stages.py`, `contracts.py`, `executor.py`, `runner.py` — IDs, outputs, stage boundary, engine-owned decisions/checkpoints.
- Upstream `pipeline/stage_impls/` and `pipeline/code_agent.py` — actual scientific/code/writing behavior retained by the recommendation.
- Upstream `experiment/factory.py`, `sandbox.py`, `docker_sandbox.py`, figure renderer, hardware and compiler — execution boundaries and fallback risks.
- Upstream `llm/`, `prompts/`, `domains/`, `literature/`, `templates/`, `config.py`, `pyproject.toml`, `LICENSE` — compatibility, package data, dependencies and provenance.

## External references

- Repository: `https://github.com/aiming-lab/AutoResearchClaw`; source inspected locally, no live network metadata verified.
- Snapshot declares version `0.5.0`; current project declares official `openjiuwen==0.1.19`.
- No dependency installation, generated research execution, model call, paper comparison or baseline run was performed for this research.

## Related specs

- `.trellis/spec/backend/research-contracts.md` — one state owner, real framework execution, truthful evidence, resource accounting, secret boundary, revision-safe outputs. Its old eight stages/fixed classification restrictions require intentional revision for the approved redesign.
- `.trellis/spec/backend/index.md` — backend checks and scientific tool boundaries.
- `.trellis/spec/guides/index.md` — code reuse and cross-layer contract guidance.

## Caveats / Not Found

- The recommendation is source-grounded feasibility, not a completed adapter or tested dependency closure. Explicit runtime ports require a maintained upstream patch set; no claim that unmodified upstream is drop-in compatible.
- Upstream revision identity remains unverified beyond the local content fingerprint. Verify a release/commit artifact before claiming a commit pin, or accurately label a content-pinned snapshot.
- Docker host availability and a minimal namespace probe were verified by the main session; a production CPU image, mount policy, resource/cancellation behavior and security tests remain implementation work.
- CPU-only execution cannot reproduce GPU/cloud/wet-lab domains. Preserve broad feasible generated CPU studies and truthful capability rejection; do not claim universal research competence.
- English writing targets, citation conventions and conference templates need Chinese-specific adaptation. Successful compilation and source-based reviews alone do not establish visual or scientific quality.
