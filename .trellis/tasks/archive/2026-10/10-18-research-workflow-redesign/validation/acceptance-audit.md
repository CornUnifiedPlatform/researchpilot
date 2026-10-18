# Acceptance audit (historical trials; one existing study resumed)

## User-requested development closeout and persistent services

The user subsequently requested systemd persistence, Trellis closeout and remote
Git push. Both `researchpilot-api.service` and `researchpilot-frontend.service`
are now active and enabled. The frontend replaces the former standalone Vite
process on port 5173 and forwards `/api` to port 8765. API PID 4000244 was
preserved. Public `/`, `/api/health`, `/api/workflow` and the continued study's
endpoint return HTTP200; that study remains running with `gpt-5.6-terra`.

The user-requested archive closes implementation/deployment work. It does not
assert a completed research PDF or scientific quality parity. The study continues
in the application with its existing budget; no extra paid validation was started.
Earlier text below blocking archive is superseded by this explicit instruction.
Local technical checks are recorded in `research/integration-review.md`.

Final local checks: 376 tests passed; 20 Docker opt-in cases were skipped in this
closeout run. Ruff, frontend build (including TypeScript) and both systemd unit
syntax checks passed. This adds no paid scientific-acceptance result. The earlier
379-test Docker/PDF run remains historical evidence for its recorded source state.

## Current user direction — 2026-10-18 17:10 UTC

The user clarified: “你不是跑了一般吗，我都看你消耗token了，怎么停了，不是让你用gpt-5.6-terra跑吗”. Continue only the existing automatic research run `22c963d8e2ff4a06953a1298b26df3fd`, using `gpt-5.6-terra` and `xhigh`. It has been copied into the live workbench with its five completed stages, original artifacts, historical usage and original limits (128 requests, 800000 tokens, 3600 CPU seconds). Historical calls remain attributed to their actual model. The source copy remains paused. No additional original AutoResearchClaw comparison or manual duplicate is authorized. This supersedes the earlier blanket stop for this one study only. Operational receipt: `.tmp/single-research-resume.json`.

The following sections retain earlier evidence and decisions; they do not override this latest direction.

Current authority: the user canceled autonomous paid trials and comparisons.
All product and baseline validation processes have stopped. Future ResearchPilot
configuration is `gpt-5.6-terra`, `reasoning_effort=xhigh`. The table below retains
historical evidence and unresolved scientific limitations; it does not authorize
additional paid acceptance. The minimal configuration change passed 14 focused local tests and review.
No model calls were made for this change; no extra research acceptance is pending
for autonomous execution. Scientific limitations below remain undisputed.

| Requirement | Authoritative evidence now | Status / missing proof |
| --- | --- | --- |
| R1 / AC1: 23 substantive stages | Pinned source, catalog, facade, per-attempt reports; core fixtures cover stage functions; earlier live stages1–13 | Implemented; current auto/manual studies resumed from literature screening, full live sequence incomplete |
| R2 / AC2: auto/manual exact gates | Durable SQLite transactions; all23boundary/race tests; actual manual first gate preserved over service restart; literature/design revisions completed | Full real automatic completion and later manual/writing/final gates pending |
| R3 / AC3: primary professional PDF, en/zh, citations/math/figures | Actual Docker bilingual publication fixtures; PDF/source/hash/excerpt/layout gates | Actual research PDF not yet generated; scientific contents/whole-paper visual review pending |
| R4: depth/review/revision | Section writing/review/quality algorithms, full-paper profile, repair feedback persistence | Real complete paper and resolved major reviews pending |
| R5 / AC4: clean final package and reproduction | Publication selection, independent verifier and extraction fixtures; current/history frontend views | Downloaded actual run package and independent experiment reproduction pending |
| R6 / AC5: backend/API independence | docs/api.md, OpenAPI, REST/SSE clients; same/separate-origin browser fixtures; actual API-only research and manual decisions | Actual final download and publication browser path pending |
| R7: official Swarmflow | Native live callbacks/role smoke, all real study calls through persisted ledger | Verified for actual calls; full study still pending |
| R8: truthful evidence, resources, isolation | Docker limits/no-network/secrets/cleanup tests, failed runs remain failed, actual usage preserved | Full real generated experiment and reproducible paper evidence pending |
| R9: historical compatibility | Additive migrations, legacy read/download and explicit clone tests; consistent original DB backup | Automated behavior verified; production service/data unchanged |
| AC6: quality checks | Condition3: 366 tests passed including actual Docker. Continuation3b: 379 tests passed including actual Docker/PDF; wheel audit passed (180 files/179 hashes/9 isolated imports); host lint, vendor undefined-name checks and frontend typecheck/build passed | Current-source automated checks pass. Actual paper/browser/reproduction acceptance remains pending |
| AC7: beyond-classification paired research | Prespecified Huber/OLS/ridge topic; recorded14-page upstream exemplar rendered/read; baseline1 and baseline2 terminal without PDF; declared baseline3 continuing after explicit provider authorization | Baseline2: 55 requests/741502 measured tokens/87 execution seconds; one successful three-seed candidate was not selected, while selected candidates failed. Both real research PDFs and comparative scientific/layout review remain pending |

No release signoff, production restart, final deliverables replacement, task archive
or goal completion is justified yet. Failed/default and later comparator conditions
must both remain visible in the final validation report.

New focused work includes a real Docker technical smoke for independent exported
package reproduction (22 numeric comparisons, no differences, no model calls).
This proves the validation tool's path, not the still-missing actual paper's
reproducibility. Fresh product studies stopped before experiments; earlier exact
manual-gate restart and idempotency evidence remains valid within its scope.

Continuation3b freezes core `df12a23414ebb80128a1a5c608b95ed85b20413a93998ceddc61dd0bc5db6e19`
and condition manifest `18bd8fb38d05fc79113c0de3cb2dc2e22adc5e2f01d188a888f966e8670b8c75`.
It reuses both original studies and budgets and declares the contributing prior
core; it is not a new single-version full run. Automatic approval review initially rejected provider payload/destination
authorization; all research was administratively paused. The user then explicitly
answered “允许，按原预算继续验收” to the exact configured provider and synthetic
study-material scope. Both product resume POSTs returned HTTP200 and the manual
and automatic observers restarted; baseline3 continues through its declared
resume entrypoint. Original costs and budgets remain unchanged; the canceled
baseline request retains a conservative 7127-token hold. This pause is not a
scientific failure. Real final acceptance remains incomplete.

## Latest requested configuration applied

The local .env and default settings now select `gpt-5.6-terra` with `xhigh`.
Both Swarmflow paths forward the effort; no implicit fallback model is enabled.
The confirmed missing-usage accounting repair stays in the host adapter and
store; no vendored core changes were needed. Fourteen focused local tests, Ruff,
whitespace checks and a small independent review passed. The real SDK request
boundary was mocked, so this change made zero provider requests. No paid trial
will resume unless the user explicitly requests it. Code remains in the workspace;
this record does not claim a new paper or upstream quality equivalence.

## Live service repair (2026-10-18 16:52 UTC)

The user reported a dashboard HTTP404. The live systemd API was still the
07:35 legacy process while Vite served the new frontend. `/api/health` and the
four legacy run records were readable, but `/api/workflow` returned404 locally
and on the public domain. No study was queued or running. After a consistent
SQLite backup, the existing `researchpilot-api.service` was restarted in place.
Local/public health, catalog, public config and run-list now return200; the
catalog has23 stages, default model is gpt-5.6-terra, and all4 existing records
retain their terminal statuses. A read-only Chromium page check found no API
errors or browser errors, showed the4-item history and sent zero mutation
requests. No research or model request was started. Evidence:
`.tmp/service-recovery-20261018/browser.json` and `workbench.png`.
This supersedes earlier notes saying the production service had not restarted;
it does not add a scientific-quality claim or authorize paid acceptance.
