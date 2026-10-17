# ResearchPilot

## Goal and user value

Build a local, human-steerable Auto Research application that takes a topic through literature discovery, hypothesis formulation, experimental design, real CPU experiments, analysis, review, and a complete evidence-grounded manuscript. Deliver a usable application and Chinese competition materials, not just a proposal.

## Confirmed requirements and evidence

- The user chose the name ResearchPilot and requested synthesis of ideas from aiming-lab/AutoResearchClaw, SakanaAI/AI-Scientist-v3, and OpenLAIR/dr-claw.
- The user requested meaningful integration with openJiuwen ecosystem capabilities, mentioning JiuwenSwarm. Official naming and released Swarmflow interfaces have now been verified; see the technical design and research notes.
- The user permits live model API testing with the existing root `.env` (OPENAI_API and API_KEY). Prefer `gpt-6-astra`; only if it fails, try other models offered by this same provider. Both `gpt-6-astra` and `gpt-5.6-sol` have passed a minimal real generation test. Never copy secret values into artifacts or logs.
- Experiments must run locally on CPU; no GPU procurement or cloud experiment dependency.
- The agent may choose the demonstration research topic.
- The user wants intervention during research and a full paper as the final output.
- Chinese is required for the competition PPT. A demonstration video is optional and may be omitted.
- The user declined a separate project-selection task, then requested the concrete project. This directory is the actual ResearchPilot development task.
- Local competition pages recommend WorkSwarm, request disclosure of used ecosystem components, and list project name, introduction, scenario, technical design, demo, and documentation as submission materials. Source: `.tmp/openJiuwen智能体创新大赛_华为云开发者大赛平台_华为云.html` and its `云2.html` counterpart.
- The official Chinese PPT template is available at `.tmp/openJiuwen智能体创意大赛模板.pptx`. Slides 2–4 request idea/scenario, solution/advantages/dependencies, and a demonstration or diagram. Slide 6 explicitly requires a real prototype.
- Saved deadline information conflicts: October 30 in the schedule and October 31 in the banner. Target October 30 for the initial submission.

## Proposed first-release scope

The following first-release scope follows the user's delegation and the verified upstream review. UI and competition materials are Chinese; paper language is selectable between English (default) and Chinese. Automatic operation is the default; optional review checkpoints and user-triggered intervention are supported.

- R1: Chinese research workbench with topic entry, optional uploaded tabular data, CPU/time/model-call budgets, progress, intervention, and browsable/downloadable artifacts.
- R2: A complete workflow covering topic refinement, literature evidence, hypotheses, experiment plan, execution, analysis, manuscript, and review. Clearly distinguish verified papers from unverified search candidates.
- R3: CPU-based tabular classification and analysis as the first executable research domain. Research plans select supported datasets, preprocessing, estimators, metrics, and comparison settings. Show a useful explanation when a topic requires unsupported physical experiments or GPU work.
- R4: Human intervention changes research constraints or the plan at a safe boundary. Persist revisions, preserve valid prior artifacts, and invalidate dependent experiments/manuscript sections when their inputs change. Users can pause, resume, and cancel a run.
- R5: Actual executed results drive paper numbers, tables, and figures. A negative or inconclusive result is a valid outcome. Never fabricate citations, experiments, novelty, statistical significance, or missing results.
- R6: Export a complete manuscript, bibliography, experiment code/configuration, measured results, figures, and an execution record. Offer Markdown and LaTeX sources plus a locally compiled PDF when successful; failures remain visible.
- R7: Use the published openJiuwen 0.1.19 Swarmflow runtime for real role-based research execution, with progress events and pause/intervention integration. This is the underlying Swarmflow capability used by JiuwenSwarm, whose distribution is named `workswarm`. Name exact components and versions honestly; the full WorkSwarm UI/connector suite is not a required runtime dependency.
- R8: Adapt the artifact-contract/provenance patterns of MIT AutoResearchClaw and evaluator/controlled-comparison patterns of Apache-2.0 AI-Scientist-v3. Use Dr. Claw as a product/interaction reference, with independent UI implementation because its source combines GPL/AGPL terms. Preserve required notices for any copied permissive code and distinguish references from actual incorporated components.
- R9: A real end-to-end smoke run uses the authorized model API and local CPU experiments. Prefer `gpt-6-astra`, record the actual model for each call, and make any provider-supported fallback visible. An offline fixture mode may support tests but must be clearly labeled and cannot substitute for this acceptance run.
- R10: Chinese competition PPT based on the official submission requirements, project introduction, scenario description, architecture, deployment/run instructions, and a three-minute demonstration script. Include actual screenshots/results after the application works.

## Acceptance criteria

- AC1 / R1–R3: From a fresh local environment, documented setup launches the workbench, and a topic creates a persistent run with observable stages and artifacts.
- AC2 / R2,R5,R9: The demonstration run makes real API calls, resolves genuine references, executes CPU experiments, and produces a full paper whose numerical claims match saved results.
- AC3 / R3,R5: Preprocessing is fitted only on training data; splits and seeds are recorded; comparisons use consistent splits; test results do not drive repeated selection without disclosure.
- AC4 / R4: Pause/change/resume is exercised in a real run or integration test. The record shows the change, and obsolete downstream outputs are not silently reused.
- AC5 / R5,R6: Each experimental claim links to a result artifact, and cited works have verified identifiers or source metadata. Compilation failure and missing evidence are reported explicitly.
- AC6 / R6: A downloaded result bundle includes reproducible experiment inputs and code, result tables, figures, the paper, and references without credentials.
- AC7 / R7,R8: Automated or live integration evidence demonstrates the actual official framework path, and license/attribution documentation matches incorporated code.
- AC8 / R1,R9: API errors, budget exhaustion, cancellation, and experiment failures leave comprehensible recoverable states rather than a falsely completed run.
- AC9 / R10: The Chinese PPT opens as a valid PPTX, presents the real product, and addresses official submission requirements; documentation provides tested run instructions.

## Out of scope

- Physical/laboratory experiments, arbitrary GPU workloads, and unrestricted arbitrary-topic scientific discovery.
- Guaranteed novel findings, publication acceptance, or claimed superiority without measured evidence.
- Automatic external submission of manuscripts or competition materials.
- A production multi-tenant cloud service, billing, and compulsory video production.

## Deferred items and delivery limits

- Arbitrary code generation/execution, all-domain research, GPU training, and the full JiuwenSwarm desktop/IM stack are deferred; the first release uses typed CPU experiment tools.
- Bibliographic existence and claim support are separate checks. Source metadata/abstracts cannot establish stronger claims than the material actually inspected.
- The supplied provider has no established pricing information in this task. Expose model-call, token and CPU-time budgets rather than inventing currency estimates.
- Final paper quality and successful complete execution must be measured during implementation. A short model probe is not an end-to-end research test.

## Planning status

Upstream source, license, published API and installation research is complete enough to define the implementation. Network access has recovered; the model preference is resolved. No product question remains blocking. The user approved the final planning summary with “好的”; implementation is authorized.

## Implemented acceptance evidence

| Criterion | Evidence |
| --- | --- |
| AC1 | Tested local API/Vite setup, live run creation and persisted eight-stage UI; source dependency locks and startup guide |
| AC2 | Main live run `805a18a8cfcd464f9d4c2b51c1f64e96`, revision 5; actual `gpt-6-astra`, 72 CPU measurements, complete paper and review |
| AC3 | Train-only preprocessing and deterministic split tests; saved per-seed protocol and code; independent 72-row reproduction |
| AC4 | Actual pause/resume/cancel and native human reply in browser; effective KNN intervention at revision 2; writing-only recovery preserves original measurements |
| AC5 | 24 evidence-linked condition summaries, zero unsupported numeric literals, resolved citation IDs with full-text support caveat; generated seven-page PDF |
| AC6 | Downloaded ZIP verifier passed 46 artifacts / 47 members; fresh minimal environment reproduced all deterministic measurements; credentials absent |
| AC7 | Official openJiuwen 0.1.19 Swarmflow probe and live role/tool events; exact integration and upstream attribution documented |
| AC8 | Recorded live failures, budget recovery, honest usage and cancellation; regression tests and preserved diagnostics |
| AC9 | Chinese deck generator and final artifact render validation; see the completed validation record for final presentation paths |

The delivered manuscript is an evidence-grounded research draft. Metadata/abstract
retrieval does not establish full-text claim support; human scientific review
remains explicit. No external manuscript or competition submission was performed.
