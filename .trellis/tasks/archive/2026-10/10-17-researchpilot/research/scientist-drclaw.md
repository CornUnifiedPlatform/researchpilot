# Research: AI-Scientist-v3 and Dr. Claw

- Query: Verify actual capabilities, architecture, human intervention/resume, experiment/review/paper loop, runtime, model API compatibility, and licenses; identify suitable ResearchPilot reuse and risks.
- Scope: mixed (local upstream snapshots and project specs; no live GitHub/API checks)
- Date: 2026-10-17

## Findings

### Source snapshots

- AI-Scientist-v3 was inspected under /tmp/researchpilot-upstream/AI-Scientist-v3/AI-Scientist-v3-main; pyproject.toml declares version 0.1.0 and Apache-2.0 (lines 5-12).
- Dr. Claw was inspected under /tmp/researchpilot-upstream/dr-claw/dr-claw-main; package.json declares version 1.1.4, Node 20/22/24, and (GPL-3.0-only AND AGPL-3.0-only) (lines 1-5, 63-67).
- Local repo conventions consulted: .trellis/workflow.md and .trellis/spec/guides/code-reuse-thinking-guide.md (especially lines 18-38, which asks to search first and avoid copying duplicate logic). Backend/frontend specs are generic placeholders, not established product conventions.

Files found:

- AI-Scientist-v3/README.md: product scope, security warning, setup, CPU example, supported agent CLIs, and run artifacts.
- AI-Scientist-v3/docs/pipeline.md and docs/usage.md: phase order, run/resume model, review boundary, investigation loop, and CLI configuration.
- AI-Scientist-v3/pyproject.toml and configs/config.yaml: runtime dependencies, license metadata, execution defaults, and agent/paper settings.
- AI-Scientist-v3/docs/run_inspector.md: browser inspector launch and documented scope.
- Dr. Claw/README.md: Research Lab workflow, output artifacts, providers, and runtime requirements.
- Dr. Claw/skills/inno-pipeline-planner/SKILL.md: conversational intake, starting-stage selection, and persisted brief/task contracts.
- Dr. Claw/server/routes/auto-research.js and server/openrouter.js: sequential task execution, cancellation/stale-run behavior, permissions, and OpenRouter API implementation.
- Dr. Claw/LICENSE, NOTICE, and package.json: mixed license scope, attribution, package license expression, and supported Node versions.

External references: https://github.com/SakanaAI/AI-Scientist-v3 and https://github.com/OpenLAIR/dr-claw. These identify the upstream projects; conclusions below are from the local snapshots, not live pages.

### AI-Scientist-v3

- This is an evaluator-driven coding-agent research loop, rather than a general-purpose research assistant. Its entry contract is a task description and evaluator/rubric: coding agents propose ideas, modify programs, run evaluations, and iterate; the pipeline then adds baselines/ablations, sealed final evaluation, post-hoc analysis, and paper writing. See README.md:21-25 and docs/pipeline.md:3-7.
- The default pipeline is six stages: task drafting, investigation, ablations, final evaluation, post-hoc analysis, paper; an explicit optional review phase sends the completed manuscript to an OpenAI-backed reviewer. docs/pipeline.md:3-7,57-61.
- The investigation stage explicitly wraps idea generation, attempt execution, optional task drafting, and optional paper generation (docs/usage.md:3-10). The main concept worth adapting is the evaluator-owned truth: score/rubric checks and outputs are produced by task code, so paper claims can be tied to run artifacts rather than model narration (README.md:21-25; progress contract in docs/usage.md:192-208).
- It is not documented as a complete literature-first pipeline. The standard stages omit a survey stage; Semantic Scholar/reference support exists in the dependency and source tree (pyproject.toml:29-42, src/orchestrator/semantic_scholar.py) and is used for paper references, but this does not make its core loop a general literature review product.
- CPU use is feasible for bounded tasks: the default quickstart runs every stage on a CPU-only circle-packing example (README.md:75-83,121-125), and the base config has container.gpu_count: 0 and GPU evaluation disabled (configs/config.yaml:28-37,81-88). GPU presets remain task-specific. The circle-packing example is algorithm/code optimization; it is not evidence that arbitrary model-training studies will be CPU-practical.
- The documented resume contract is artifact/run-directory based. A user can rerun named downstream phases against the same paths.run_dir, including after investigation, and retry final review (docs/pipeline.md:41-59). execution.resume is also configurable (configs/config.yaml:28-32; docs/usage.md:176-180). The Run Inspector launches a browser for browsing run data (docs/run_inspector.md:1-22); I found no documented mechanism to edit the live plan or inject user decisions into an active experiment cycle. Treat this as restartable/resumable execution, not live steering.
- Runtime is Python >=3.11 with uv; Docker is the recommended isolation for coding agents, plus Git/Node and a selected agent CLI for native runs. GPU is needed only for GPU task presets (README.md:27-66). Core package dependencies include scientific Python, Hydra/OmegaConf, FastAPI/Uvicorn, pypdf, scholarly, and httpx (pyproject.toml:29-42); a browser inspector adds a separate built frontend (docs/run_inspector.md:5-22).
- Model calls go through supported agent CLIs via Headless (Claude, Codex, Cursor, OpenCode, Gemini, Pi) with agent.name/agent.model configuration (README.md:89-93; docs/usage.md:164-173). API keys are passed through .env to the selected agent; Codex profiles in containers only forward OPENAI_API_KEY and CODEX_API_KEY (README.md:58-63; docs/install.md:149-150). The optional manuscript reviewer specifically reads OPENAI_API_KEY (docs/pipeline.md:57-61). No general OpenAI-compatible base_url setting was found in the product config; compatibility with a custom API endpoint would depend on the chosen CLI/profile.
- License: the repository supplies Apache License 2.0. Its grant covers derivative works and redistribution subject to conditions including providing the license, marking modified files, retaining relevant notices, and carrying NOTICE attributions when applicable (LICENSE:66-71,89-128). This is the more permissive source for selective code reuse, provided its notices and attribution travel with copied material.

### Dr. Claw

- It is a local research workspace with a conversational planner, durable stage/task files, a project dashboard, agent chat, research skills, and one-click sequential execution. Its documented stages are Survey -> Ideation -> Experiment -> Publication -> Promotion; outputs include cited survey reports, ideas with persona scores, experiment code, statistical analysis/figures, LaTeX paper drafts, and slides/audio/video (README.md:135-152).
- The planner makes human steering explicit before execution: it collects topic, goal/hypothesis, success criteria, survey context, and starting stage; users review the generated task list, send tasks to Chat manually, or start Auto Research (skills/inno-pipeline-planner/SKILL.md:27-68,88-100; README.md:653-660). This is the strongest product pattern to borrow for ResearchPilot: turn conversation into an inspectable, editable research brief and task graph, then let the user choose when to execute.
- Auto Research itself is simpler than the full stage list suggests: server/routes/auto-research.js:305-388 reads the task manifest, selects the first in-progress/pending task, sends its nextActionPrompt to the chosen agent, and checks that the task becomes done before continuing. Run state and task counters are persisted (server/routes/auto-research.js:167-185,315-388).
- Intervention is supported at workflow boundaries through editable project artifacts, chat sessions, manual task execution, and a cancel endpoint (README.md:159-162,653-660; server/routes/auto-research.js:515-555). There is no pause endpoint. A stale interrupted Auto Research run is reconciled to failed/cancelled (server/routes/auto-research.js:281-302); a new run can select a still in-progress task, but starts a new run/session and may rerun its prompt. This is not guaranteed exactly-once continuation or safe resume of the same agent turn.
- Auto Research defaults to bypassPermissions (server/routes/auto-research.js:21-23,45-50) and passes that permission mode into the agent (:346-365). Because the agents can edit files and execute shell tools, ResearchPilot should use narrower explicit tool permissions and a bounded working directory, not inherit this default blindly.
- Runtime is Node 20/22/24, npm, and at least one configured agent CLI; native build tools may be needed for node-pty/SQLite (README.md:193-202; package.json:63-67,68-105). The application is a React/Vite UI with an Express server per its package scripts (package.json:29-48); it also has a Node/Python CLI harness.
- Native execution choices include Claude Code, Codex, Gemini CLI, and OpenRouter. OpenRouter uses an OpenAI-compatible chat-completions/tool-calling API, but the base URL is hard-coded to https://openrouter.ai/api/v1 and authentication expects OPENROUTER_API_KEY (server/openrouter.js:9-10,31,505-509,595-600). Codex CLI can authenticate with OPENAI_API_KEY (README.md:287-294). Thus an OpenRouter key or supported CLI credential can work; an arbitrary OpenAI-compatible endpoint is not demonstrated by this implementation.
- License needs care. GitHub's "Other" label is consistent with the local repo describing a combined work: portions derived from Claude Code UI remain GPL-3.0; Dr. Claw modifications, Research Lab, InnoFlow Skills, and related features are AGPL-3.0 (LICENSE:1-11; NOTICE:4-17). Package metadata declares both licenses (package.json:63-67). AGPL section 13 requires a modified network-accessible version to offer users its Corresponding Source; section 13 also describes combining GPLv3-covered work while preserving the respective terms (LICENSE:560-579). The inspected NOTICE gives project-level scope, not a per-file map. Do not copy Dr. Claw code or bundle a derived fork until file provenance and distribution/network obligations are reviewed; the "Other" label alone is not permission or a license conclusion.

### ResearchPilot recommendation

- Keep ResearchPilot's own small workflow engine and user-facing state model, with JiuwenSwarm/openJiuwen responsible for agent orchestration if its API proves suitable. Use Dr. Claw as a product/workflow reference: conversational intake -> persisted brief/tasks -> visible stage artifacts -> user review/approval at boundaries.
- Borrow AI-Scientist-v3's scientific execution contract: experiments should have a deterministic evaluator, captured configurations/seeds, raw metrics, and an explicit claim-to-artifact trail; expose review as a separate stage. Its Apache license makes selective code reuse possible, but its container/CLI pipeline is too large and task-shaped to transplant wholesale.
- Do not compose both complete systems. Implement a narrow CPU experiment runner and stable artifact/task contracts in ResearchPilot; adapters should hide provider/API differences. For Dr. Claw, prefer concept-level design reuse or a separate-process integration after legal review, rather than source-code reuse.
- For human intervention, model each stage as durable state with explicit approval/edit points, and distinguish cancel, pause, and resume. Persist each task attempt separately so a resumed run does not silently repeat a side-effecting prompt.

## Caveats / Not Found

- The inspected repositories are local snapshots under /tmp/researchpilot-upstream; no GitHub live page, commit identity, current branch, or remote release was verified.
- No credentials were read and no provider/API calls were made. The exact .env key names and endpoint in the project remain unknown; do not infer custom endpoint compatibility from the presence of a key.
- Dr. Claw's license file and NOTICE do not map every file to GPL versus AGPL. The analysis above reports their stated scope, not legal advice.
- This note covers AI-Scientist-v3 and Dr. Claw only; AutoResearchClaw requires its own comparison before the three-project selection is final.
