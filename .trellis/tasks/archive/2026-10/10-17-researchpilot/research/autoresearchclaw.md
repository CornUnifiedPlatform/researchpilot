# Research: AutoResearchClaw capabilities and reuse fit

- Query: Inspect the downloaded AutoResearchClaw source for its implemented workflow, entrypoints, intervention and resume behavior, local CPU experiment support, evidence/citation validation, paper export, dependency/API fit, and licensing; recommend focused reuse for ResearchPilot with JiuwenSwarm orchestration.
- Scope: Internal source inspection plus repository documentation; no network/API calls.
- Date: 2026-10-17

## Findings

### Snapshot and top-level shape

- Inspected `/tmp/researchpilot-upstream/AutoResearchClaw/AutoResearchClaw-main`; the snapshot identifies itself as version `0.5.0` and requires Python `>=3.11` (`pyproject.toml:1-5`). No git revision/tag metadata was available in this extracted source tree, so findings describe this snapshot, not a live upstream checkout.
- The README markets an end-to-end topic-to-paper pipeline with literature search, experiments, peer review, LaTeX, citation checks, and HITL (`README.md:101-121`). The source contains a runnable CLI and a large research package; `pyproject.toml:31-35` exposes `researchclaw.cli:main` and packages `researchclaw`, `sibyl`, and `arc`.
- CLI execution is concrete: `researchclaw run` loads `RCConfig`, optionally overrides the topic, chooses a start stage, builds adapters/HITL, and calls `execute_pipeline` (`researchclaw/cli.py:156-177`, `302-395`, `426-437`). A compact invocation shape is:

  ```python
  results = execute_pipeline(
      run_dir=run_dir, run_id=run_id, config=config,
      adapters=adapters, from_stage=Stage.TOPIC_INIT,
  )
  ```

### Workflow and artifacts

- `researchclaw.pipeline.stages.Stage` encodes 23 ordered stages: scope/decompose; search/collect/screen/extract; synthesize/hypothesize; design/code/resource plan; execute/refine; analyze/decide; outline/draft/review/revise; quality/archive/export/verify (`researchclaw/pipeline/stages.py:22-63`). The stages are grouped into eight phases for display (`:151-181`).
- Each `StageContract` declares required input/output artifacts and a definition of done. For example, experiment design consumes hypotheses and emits `exp_plan.yaml`; execution consumes `schedule.json` and `experiment/`; citation verification consumes the paper and emits a report plus verified bibliography (`researchclaw/pipeline/contracts.py:18-27`, `93-123`, `194-207`). The executor checks required inputs and non-empty outputs (`researchclaw/pipeline/executor.py:610-627`, `680-705`).
- The runner writes a per-run directory, stage directories, summaries, checkpoints, and a deliverables folder. Checkpoints are atomically replaced JSON containing the last completed stage and run id (`researchclaw/pipeline/runner.py:78-108`, `660-662`); CLI `--resume` selects the next stage (`researchclaw/pipeline/runner.py:126-151`; `researchclaw/cli.py:342-347`). This is a strong artifact/state pattern for ResearchPilot.
- Reuse the visible stage boundaries and artifact contracts as design references, but reduce the user-facing workflow to roughly 6-8 understandable phases. Reproducing all 23 stages, retries, domain profiles, tournament/debate, memory, bridges, and publishing support would make a competition MVP too broad.

### Human intervention and resume

- There is real CLI HITL code, not only README claims. Configurable per-stage policies determine before/after pauses and approval/collaboration behavior (`researchclaw/hitl/config.py:30-76`, `203-240`; `researchclaw/hitl/session.py:105-131`). Executor hooks pause around stage execution, present artifact/context summaries, and handle approve/reject/edit/skip/abort/collaborate/inject outcomes (`researchclaw/pipeline/executor.py:200-254`, `257-428`).
- `HITLSession.pause()` persists `waiting.json`; `wait_for_human()` accepts a callback or polls `{run_dir}/hitl/response.json` (`researchclaw/hitl/session.py:140-160`, `169-244`). `researchclaw attach/status/approve/reject/guide` provide CLI interaction by reading/writing those files (`researchclaw/cli.py:2186-2321`). This file-backed adapter is a useful simple bridge for a separate UI, but it is synchronous polling inside the running pipeline, not a durable async job queue.
- Session and intervention records are persisted separately from the pipeline checkpoint (`researchclaw/hitl/store.py:15-33`, `49-112`; `researchclaw/hitl/session.py:384-426`). A `HITLSession.load()` helper can restore session and wait state (`researchclaw/hitl/session.py:437-468`), but a source search found no production call site using it. `cmd_run` creates a fresh `HITLSession` on each invocation (`researchclaw/cli.py:369-395`). Therefore `--resume` restores the next pipeline stage from the stage checkpoint but does not demonstrably reconstruct the full prior HITL session/intervention log in memory.
- The FastAPI route is a thinner path than CLI: `/api/pipeline/start` builds `AdapterBundle()` with no HITL session and defaults `auto_approve=True` (`researchclaw/server/routes/pipeline.py:33-39`, `94-115`). It has start/stop/status, run listing/details, and stage metadata, but no resume or human gate-response route in this router (`:138-225`). Its stop endpoint cancels the asyncio task while the synchronous pipeline is running in an executor and does not pass `cancel_event` (`:104-115`, `138-148`), so this is not a model to copy for reliable pause/stop semantics.
- Recommended ResearchPilot pattern: persist an append-only stage event/artifact log and stage input version, present review gates in the Chinese UI, and make edits explicit inputs to the next/resumed stage. Keep a gate response as a typed API command, not just a freeform chat message. Use JiuwenSwarm for agent orchestration, with a single run-state owner, to avoid nesting two workflow engines.

### Local CPU experiments

- A host-local mode is implemented. The example config defaults to `experiment.mode: "sandbox"`, `gpu_required: false`, 300 seconds, and a configured Python interpreter (`config.researchclaw.example.yaml:94-108`). `create_sandbox()` maps this mode to `ExperimentSandbox` (`researchclaw/experiment/factory.py:18-23`, `103-108`); its `run_project()` executes an entrypoint with `subprocess.run` and a timeout (`researchclaw/experiment/sandbox.py:353-451`). The `ml_tabular` profile is explicitly GPU-optional and describes scikit-learn/pandas-style workflows (`researchclaw/domains/profiles/ml_tabular.yaml:1-40`).
- The generic ML profile instead prefers Docker and says GPU required (`researchclaw/domains/profiles/ml_generic.yaml:5-35`); the shipped Dockerfile is CUDA-based (`researchclaw/docker/Dockerfile:1-3`). For a local CPU demo, explicitly pin a tabular profile and host `sandbox` mode; use a small bundled or scikit-learn built-in dataset so the experiment itself does not fetch data.
- Important security distinction: `ExperimentSandbox` is a subprocess runner, not OS isolation. It runs generated code with the current process environment (`sandbox.py:419-438`). Path validation and an injected harness help with common mistakes (`:376-407`, `:453-460`) but do not make arbitrary LLM-generated Python safe. ResearchPilot should prefer a fixed, reviewed experiment runner with typed configuration for the demo, or use a real container boundary before allowing arbitrary generated code. CPU-only does not imply safe execution.

### Literature, evidence, and validation

- Stage 4 tries real multi-source literature retrieval from OpenAlex, Semantic Scholar, and arXiv, with API-key config and fallback behavior (`researchclaw/pipeline/stage_impls/_literature.py:382-439`; `researchclaw/literature/search.py:1-14`, `104-145`). This is a useful adapter strategy: normalize records to one `Paper` model, deduplicate by DOI/arXiv/title, and retain source metadata. Avoid presenting an LLM fallback citation as verified evidence.
- There are two distinct verification mechanisms. `literature.verify.verify_citations()` resolves BibTeX records against external metadata APIs (DOI/CrossRef or DataCite, arXiv ID, and title search) and can filter/annotate suspicious references (`researchclaw/literature/verify.py:681-877`, `885-969`). This checks whether bibliographic records likely exist; it does not establish that a cited paper supports a particular sentence. README language such as “No hallucinated references” overstates what metadata resolution alone guarantees (`README.md:105`, `119`).
- `pipeline.paper_verifier.verify_paper()` extracts numeric tokens from LaTeX and compares them to `VerifiedRegistry`, with strict/warn contexts (`researchclaw/pipeline/paper_verifier.py:143-169`, `187-274`; `researchclaw/pipeline/verified_registry.py:64-120`). It is valuable as a model for binding result claims to computed metrics, but it is heuristic: small integers can auto-pass and it checks numbers, not every methodological or causal claim (`paper_verifier.py:217-268`).
- The export stage sanitizes numbers that fail checks before writing final Markdown/LaTeX (`researchclaw/pipeline/stage_impls/_review_publish.py:1547-1565`) and Stage 23 writes verification reports and filtered BibTeX (`:2723-2775`, `2782-2919`). However, Stage 23 returns `DONE` after recording results even when citations are hallucinated/skipped (`:2932-2936`); with no `.bib`, it writes `integrity_score: 1.0` and also returns `DONE` (`:2742-2775`). Thus the comment that making citation verification critical “blocks export” (`researchclaw/pipeline/stages.py:140-147`) is not enforced by this stage implementation, and verification happens after Stage 22 export. ResearchPilot should show per-reference resolution status and abstain/flag unresolved claims instead of turning missing evidence into a passing score.
- Best transferable evidence model: for each paper claim, store its source type and stable locator (paper DOI/page/quote or experiment run/metric/config), then render those links next to results and in the exported report. AutoResearchClaw provides useful raw ingredients (stage artifacts, evidence refs, `VerifiedRegistry`), but not a complete claim-to-source graph.

### Paper export

- Stage 22 formats final Markdown into a selected conference LaTeX template, reconciles missing chart references, and attempts LaTeX compilation; on success it adds `paper.pdf` (`researchclaw/pipeline/stage_impls/_review_publish.py:1493-1545`, `2353-2381`). Compilation quality checks can record unresolved references/citations and layout warnings (`:2409-2425`).
- Deliverables packaging selects final Markdown, LaTeX/BibTeX, experiment code, charts, style files, and verification/sanitization reports (`researchclaw/pipeline/runner.py:915-929`, `962-1005`, `1060-1095`). The package is a useful output checklist, but stage outputs are predominantly English academic prompts/templates. For ResearchPilot, Markdown/HTML plus a Chinese PDF/PPT can be a separate presentation layer; preserve data/code/config/citation artifacts with the paper.
- PDF is conditional on a working LaTeX toolchain and template dependencies; README's “compile-ready” phrasing does not mean every host can compile. The `researchclaw setup` flow checks Docker/LaTeX, but a CPU demo can deliver Markdown and HTML/PDF generated through a lighter local renderer if needed (`README.md:125-146`; compiler call at `_review_publish.py:2375-2381`).

### Runtime, API, and integration fit

- The built-in `LLMClient` supports OpenAI-compatible providers, a configured `base_url`, chat-completions or Responses wire format, retry/model fallback configuration, and reads a named key from `os.environ` (`researchclaw/llm/__init__.py:12-85`; `researchclaw/llm/client.py:70-117`, `122-177`). This is compatible in principle with a provider exposing an OpenAI-compatible endpoint. It uses `urllib` for HTTP (`client.py:537-555`), so it is not coupled to the OpenAI Python SDK.
- `.env` loading is not implemented in this snapshot: the LLM client reads process environment variables (`client.py:130-132`) and `pyproject.toml` has no `python-dotenv` dependency (`:1-29`). The app must load `.env` into the process before constructing the client, or pass the key securely through environment/config; do not assume `api_key_env` parses `.env` itself.
- Base package targets Python 3.11+, with a small mandatory dependency set; web/PDF/search dependencies are optional (`pyproject.toml:5-29`). There is a packaging mismatch: `cmd_serve()` tells users to install `researchclaw[web]` for FastAPI/Uvicorn (`researchclaw/cli.py:702-724`), but the declared `web` extra contains scholarly/crawl4ai/tavily and omits `fastapi`/`uvicorn` (`pyproject.toml:15-28`). Do not rely on the optional server/frontend as a drop-in integration without fixing or separately installing its runtime dependencies.
- The repository contains a lot of adjacent optional systems (ACP/OpenCode code generation, domain profiles, HITL workshops, memory, messaging, MCP, Overleaf, voice, and server routes). For ResearchPilot, use it as a workflow/validation reference and selectively adapt small, dependency-light modules after checking their imports. Do not embed the complete pipeline alongside JiuwenSwarm; choose JiuwenSwarm as the agent/run orchestrator and expose stage/tool boundaries explicitly.

### License and reuse

- The root package declares MIT in both `pyproject.toml:13` and `LICENSE:1-20`. The MIT condition requires preserving copyright and permission notices in copies or substantial portions (`LICENSE:12-13`); it also provides the software “AS IS” (`:15-20`).
- No nested `LICENSE`/`NOTICE` files were found in this source snapshot, but `external/agents/` contains third-party-agent material. Before copying files from those directories, inspect their provenance and individual terms; the root MIT file alone is not evidence that independently vendored content has no separate terms.
- Best reuse candidates are architectural patterns rather than wholesale package reuse: stage I/O contracts; resumable artifact directories; stage policy/gate abstractions; multi-provider literature record normalization; numeric claim registry; and output bundle manifests. A direct module copy needs its transitive imports and attribution checked. This is source inspection only; no license compatibility review or runtime import was performed.

## Files found

- `README.md` — product claims, install steps, output promises, HITL description.
- `pyproject.toml` and `LICENSE` — package entrypoint, Python/runtime dependencies, declared MIT terms.
- `researchclaw/cli.py` — command entrypoints, run setup, checkpoint resume, CLI intervention commands.
- `researchclaw/pipeline/stages.py` and `contracts.py` — stage ordering, states, gates, inputs/outputs.
- `researchclaw/pipeline/runner.py` and `executor.py` — execution loop, checkpointing, validation, HITL hooks, packaging.
- `researchclaw/hitl/session.py`, `store.py`, `intervention.py`, `config.py` — user interaction models and persistence.
- `researchclaw/server/routes/pipeline.py` — thin HTTP control surface and run listing/status.
- `researchclaw/experiment/factory.py`, `sandbox.py`, `docker_sandbox.py` — local subprocess and Docker experiment execution.
- `researchclaw/domains/profiles/ml_tabular.yaml`, `ml_generic.yaml` and `config.researchclaw.example.yaml` — CPU/GPU and experiment configuration examples.
- `researchclaw/literature/search.py`, `verify.py`, `pipeline/paper_verifier.py`, `verified_registry.py` — literature ingestion and citation/numeric checks.
- `researchclaw/pipeline/stage_impls/_review_publish.py` and `runner.py` — export, compilation, and deliverables bundling.
- `.trellis/spec/guides/code-reuse-thinking-guide.md` — project guidance to search and reuse existing patterns before adding abstractions.
- `.trellis/spec/guides/cross-layer-thinking-guide.md` — project guidance to define contracts and trace data across layers.

## External references

- Repository: `https://github.com/aiming-lab/AutoResearchClaw` (reviewed from the local extracted snapshot only; no live GitHub metadata verified).
- Snapshot documentation includes `docs/HITL_GUIDE.md` and `docs/integration-guide.md`; implementation findings above are based on code, not those docs' claims.
- Declared version/runtime: `0.5.0`, Python `>=3.11` (`pyproject.toml:1-5`).

## Related specs

- `.trellis/spec/guides/code-reuse-thinking-guide.md`
- `.trellis/spec/guides/cross-layer-thinking-guide.md`
- No ResearchPilot application layer spec was applicable during this planning-stage source review.

## Caveats / Not Found

- The extracted source did not expose commit/tag identity, so it may differ from the current upstream default branch.
- I did not execute the pipeline, install dependencies, contact literature services, call any model, read `.env`, or inspect API credentials.
- This review does not establish empirical quality, runtime stability, or license compatibility of third-party files; those require separate checks before copying or running them.
