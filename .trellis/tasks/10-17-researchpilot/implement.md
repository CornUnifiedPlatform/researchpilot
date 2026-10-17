# ResearchPilot implementation plan

Status: implementation, real end-to-end evaluation, independent reproduction, browser/PDF review and 12-slide Chinese presentation complete. Final code gate: 58 tests, Ruff, frontend typecheck/build. Ready for scoped commit and task archival.

## Completed planning evidence

- [x] Read competition pages and official Chinese PPT template.
- [x] Capture product scope, CPU constraint, intervention behavior and deliverables.
- [x] Review the three requested source snapshots and licenses.
- [x] Verify JiuwenSwarm/WorkSwarm naming and official released Swarmflow interfaces.
- [x] Restore network access; resolve dependencies on explicit Python 3.12.
- [x] Install openjiuwen 0.1.19 in an isolated temporary environment and execute a real structured Swarmflow agent with gpt-6-astra (five progress events,452tokens).
- [x] Live minimal model checks: gpt-6-astra preferred and gpt-5.6-sol fallback both responded.
- [x] Present final scope/acceptance summary and obtain user approval (“好的”).

## Ordered implementation and ownership

1. Foundation: configuration, Python dependency pinning, FastAPI/SQLite contracts, run storage, events, artifact paths, `.gitignore`, and local launcher. Establish source control without touching the user's secret file.
2. Agent/runtime: use real Swarmflow, role/tool registration, model factory/fallback, progress observer, budgets, cancellation and human reply bridge. Run a minimal live official-runtime integration before implementing the whole workflow.
3. Research tools: literature retrieval/resolution, research brief and hypotheses, typed CPU experiment plans/runner, measured analysis and figures, manuscript/BibTeX/LaTeX/PDF, claim/source validation, export bundle.
4. Workbench: Chinese React/TypeScript UI, run creation, stage timeline, live events, pause/resume/steering, evidence/experiment views, paper preview and artifact downloads.
5. Integration: dependency-aware revision invalidation, crash/reconnect recovery, truthful partial/failure states, token/CPU limits and configuration diagnostics.
6. Live evaluation: run a real gpt-6-astra-backed CPU research case and inspect every exported deliverable; exercise user intervention and verify changes propagate. Fix errors rather than replacing outputs with fixtures.
7. Competition package: Chinese PPT based on the official requirements, screenshots, project/scenario/technical explanations, attribution, startup instructions and three-minute demonstration script.
8. Quality review: Trellis check agent, full relevant tests/build, final artifact review and session record.

Sub-agent file ownership should be non-overlapping (backend runtime/service, research tools, frontend, final check). The coordinator owns shared contracts and final integration. Workers must accommodate concurrent changes rather than reverting others. One task is retained because all modules serve the same end-to-end acceptance case.

## Planned validation commands

The following commands are implemented and exercised; exact final results and the port-8765 existing-run invocation are recorded in `research/validation.md` and `research/quality-review.md`:

- `uv sync --python /usr/bin/python3 --extra dev`
- `uv run pytest -q`
- `uv run ruff check backend tests scripts`
- `npm --prefix frontend ci`
- `npm --prefix frontend run typecheck`
- `npm --prefix frontend run build`
- `uv run python scripts/run_demo.py --model gpt-6-astra --cpu-only`
- `uv run python scripts/verify_deliverables.py <run-directory>`

Run browser interaction tests or a real browser review of run creation, streaming/reconnect, intervention and artifact downloads. Use actual PPT rendering/inspection if supported; structural PPTX checks alone do not verify layout. Record exact successful commands, versions and artifact paths in the final evidence.

## Release-blocking checks

- Real official Swarmflow execution and real LLM tool calling.
- Correct train/validation/test boundaries and train-only preprocessing.
- Claims/citations/figures agree with measured and retrieved evidence.
- Pause, cancel, resume and intervention produce distinct correct persisted states.
- Input revision changes invalidate affected downstream outputs.
- Provider unavailability, budget exhaustion and experiment failure remain truthful recoverable outcomes.
- Secrets never enter frontend responses, logs, experiment environments or result bundles.
- Download paths stay inside the appropriate run root.
- Reproduction inputs/code and Chinese competition deliverables are complete.

## Deferred scope and rollback

No arbitrary generated shell execution, GPU workloads, full JiuwenSwarm desktop/IM integration or external submission. Preserve `.env` and original `.tmp` materials. Pin validated framework versions and keep experiments/artifacts separate from source. Offline fixture mode may support tests but cannot satisfy live acceptance.

## Completion evidence

All eight implementation steps are complete. The final live run is revision 5 of `805a18a8cfcd464f9d4c2b51c1f64e96`; full acceptance details are in `research/validation.md`, `research/quality-review.md` and `research/reproduction-validation.md`. User-facing delivery files and provenance are indexed at `deliverables/README.md`.
