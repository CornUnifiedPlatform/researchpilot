# Execution plan

Status: implementation, independent checks and service rollout completed on 2026-10-18.

## Planning gate

- [x] Inspect source, local service, current study and applicable spec indexes.
- [x] Draft PRD and concrete API/layout/behavior design.
- [x] Read final artifacts top to bottom, remove duplication/placeholders, validate manifests.
- [x] Present final review: UI direction, controls, budget behavior, acceptance and rollout risk.
- [x] Receive a subsequent user approval of that review.
- [x] Run `task.py start` only after approval.

## Ordered implementation

1. Load phase 2.1 and `trellis-before-dev`; dispatch Trellis implementation with the task path and curated contexts. Keep ownership explicit if backend and frontend work are delegated independently.
2. Backend contracts/storage: additive settings migration, create/snapshot DTOs, optimistic settings version, transactional settings endpoint, valid-state/range/reservation checks, change event and cloning behavior. Preserve old budget route compatibility.
3. Runtime: review stage predicate and pending-gate authority, mode changes at stage boundaries, loop/revision/final-stage approval correctness; verify allocation uses latest persisted budgets.
4. Frontend API/shared controls: new typed settings route, creation review list, normal budget fields, run-keyed drafts and conflict handling. Remove the special token-only recovery UI in favor of the same complete budget controls.
5. Frontend redesign: app shell, task list/search/filter, create dialog, task header, seven tabs, flow/report layout, results/PDF/files/history, concise approval controls and all responsive styling. Remove old decorative copy from JSX and dead CSS rather than adding override layers.
6. Update API/usage docs and executable project specs for settings, review gates and layout contracts.
7. Dispatch Trellis check after implementation; fix verified findings and run focused regressions followed by required full checks.
8. Inspect desktop/mobile screenshots and the changed interactions against an isolated real API. Record fixture versus real API results explicitly.
9. Read current live run/service state and coordinate safe rollout. Do not interrupt a running experiment to hot-reload backend code. Back up persistence before migration; verify frontend/API and pending settings after restart.
10. Finish via the project workflow: record actual validation, outstanding operational constraints and task completion status; archive only when the accepted delivery is complete.

## Meaningful regression matrix

- Auto → manual while executing; manual → auto while pending; selected auto gate → deselected while pending.
- Two selected automatic review stages; unselected stages advance; re-executed selected stage receives a new gate.
- Final stage selected for review cannot publish before approval; repair loops cannot bypass a gate after a mode switch.
- Create/edit all three limits; reject invalid integers/ranges, lower-than-consumed/reserved and live reductions. Raising budgets does not reset usage, auto-resume or change active subprocess timeout.
- Settings transaction versus stage completion in both commit orders; two settings editors conflict; routine usage changes do not create false settings conflicts.
- Reopen database, backward defaults, current/legacy clone and compatibility budget writes.
- UI new/edit save, persisted reload, invalid input, conflict, failed request, draft retention across SSE and navigation.
- Approval retry after reload, stale response rejection, current PDF invalidation, downloads and process/history remain correct.
- Desktop 1440×900 and 1280×720; mobile 390×844; long report/table/topic; short/long tab switching; fixed sidebar footer; keyboard dialog controls; no viewport overflow or old decorative strings.

## Commands

```bash
.venv/bin/ruff check backend tests scripts
.venv/bin/pytest -q
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

Adapt and run `frontend/tests/workbench_browser.py` against a dedicated Vite server (default expected port 5174), both same-origin and explicit API-origin cases. The Python Playwright version currently requests a missing 1248 browser; standalone Chromium 1243 at `/root/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome` was verified with `--no-sandbox --no-proxy-server`. Set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` to that executable. The snap executable failed loopback navigation during read-only planning inspection.

## Review / rollback points

- Review DTO/storage semantics before frontend integration.
- Review approval/finalization regressions before accepting any settings UI.
- Review complete pages at actual viewport sizes before deployment.
- Preserve current DB and task outputs. Prefer additive schema changes with old defaults; never delete output/approval/history tables for rollback.
- The main session coordinates integration and safe service operations; implementation/check workers own bounded source/test edits and must not revert each other's work.

## Completion

- [x] Backend controls, selected review gates, settings transactions and regressions.
- [x] Full frontend restructure, settings integration and both-origin browser regressions.
- [x] Independent backend and full-scope checks; delayed-save draft bug corrected.
- [x] 418 tests passed, 20 existing opt-in Docker tests skipped; Ruff/typecheck/build passed.
- [x] Real HTTP fixture and unmocked browser checks; existing-data migration on a copy.
- [x] Updated API/usage documentation and executable project contracts.
- [x] Applied API update after backup and zero-active-task guard; preserved all five tasks.
- [x] Public-domain desktop/mobile browser and service health verified.
- Work commit and Trellis archive/journal are the remaining bookkeeping steps.
