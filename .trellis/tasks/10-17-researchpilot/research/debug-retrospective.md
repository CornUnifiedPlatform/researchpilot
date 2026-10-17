# ResearchPilot integration retrospective

## 1. Root cause categories

- **B — Cross-layer contract:** a completed model response can fail structured-output validation. SDK agent completion totals omitted the tokens spent by those failed schema attempts; provider-response events are the accounting boundary.
- **C — Change propagation:** a plan intervention invalidated old artifacts while an already awaited experiment could still finish and register them. Check revision changes after awaited work and before persistence.
- **D — Test coverage gap:** unit fixtures were much smaller than the real 72-row study. A serialized prefix silently removed half the writer evidence. Complete compact column/row tables preserve every measurement without duplicate object keys.
- **E — Implicit assumptions:** paper generation, workflow completion, citation identity, and scientific approval are different states. A PDF's existence cannot mean publication readiness.

## 2. Why earlier fixes were insufficient

Increasing a token allowance alone did not control internal schema retries. Retrying an oversized review request spent more tokens without adding scientific evidence. Output/request limits and response-level usage accounting address that cause. Removing all raw rows from review reduced input size but prevented the reviewer from checking per-seed claims; compact complete rows are necessary when the manuscript contains those claims.

Matching only selected numeric formats is insufficient for natural-language scientific prose. Exact sample counts, signed percentage-point differences, sample standard deviations, and rounding precision need independent coverage. A warning is retained until the validator is corrected and the manuscript/review are regenerated; it must not be deleted from the saved result by hand.

## 3. Prevention mechanisms

| Priority | Mechanism | Concrete action | Status |
| --- | --- | --- | --- |
| P0 | Evidence preservation | Persist writer inputs/sections and complete compact measurements; never slice serialized evidence | Implemented |
| P0 | Provider budgets | Count response tokens, bound outputs, check remaining budget before requests, limit review requests per model | Implemented |
| P0 | Revision boundary | Recheck intervention after awaited stage work; preserve previous revisions and diagnostics | Implemented and regression tested |
| P0 | Scientific verification | Compare exported JSON/CSV and reproduce all deterministic fields outside the repository | Independent runner checked; final bundle checked at release |
| P1 | Artifact contract | Register CSV by its real format and validate downloadable manifest kinds | Release gate |
| P1 | Render review | Inspect actual PDF/PPT pages, including floating figures and bibliography | Release gate |
| P1 | Honest state | Distinguish generated draft, automatic evidence checks, and human scientific review | Release gate |

## 4. Systematic expansion

The same boundaries apply to frontend status badges, export manifests, competition claims, and final reports. Each must distinguish a workflow that finished from a scientifically verified claim. Reproduction excludes measured runtime fields because elapsed time depends on hardware and scheduling; all deterministic scientific fields must match exactly.

## 5. Knowledge capture

Executable contracts are recorded in `.trellis/spec/backend/research-contracts.md` and `.trellis/spec/frontend/workbench-contracts.md`. The final validation record preserves failed attempts and later recovery rather than describing the development run as a single flawless execution.
