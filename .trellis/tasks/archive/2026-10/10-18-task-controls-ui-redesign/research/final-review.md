# Final review

Reviewed on 2026-10-18 by the dispatched Trellis check agent. Scope: final backend,
frontend and regression changes for task controls and the UI redesign. Read the
task artifacts, check manifest, applicable package contracts, implementation
handoffs, independent backend review and main-session integration evidence.

## Verdict

Pass for the approved application change after the local fix below. No remaining
source-code blocker was found. Live deployment, persistence backup, post-restart
checks, final documentation and task archival remain owned by the main session.
This review did not mutate live runs or restart product services.

## Findings fixed

- `frontend/src/hooks/useSettingsDraft.ts`: successful settings saves relied on a
  mounted React effect to clear their persisted dirty draft. Leaving the task
  before the response unmounted that effect; revisiting then loaded a saved form
  as an old dirty draft and could produce a spurious settings conflict. Confirmed
  with a delayed response browser regression before changing production code.
  Successful saves now synchronously remove storage only when it exactly matches
  the complete submitted draft, including its edit version and values. A newer
  draft entered after returning to the task is preserved. Snapshot application
  continues through the existing monotonic per-run guard.
- `frontend/tests/workbench_browser.py`: added regressions for save → leave task
  → response → return (saved form is clean), and save → leave → return → change
  input → old response → reload (new input survives). Both pass after the fix.

## Findings not fixed

None within source ownership. Main-session documentation follow-up communicated:
record the exact-submitted-draft cleanup invariant, and identify the old token-only
recovery guidance in the frontend contract as historical so it cannot be confused
with the new three-budget settings behavior.

## Behavior review

- Traced typed settings through client, API, service and immediate SQLite
  transaction. Settings versions remain independent of progress versions; strict
  integer/range validation, reservation coverage, live reduction rejection and
  terminal/legacy read-only rules match the accepted design.
- Checked current-settings stage completion, exact pending-gate authority,
  selected review stages, repair routing and final publication. Neither mode
  changes nor deselection provides approval; existing backend tests cover both
  transaction orderings, restart, clone, reservation and CPU allocation behavior.
- Inspected dirty draft retention, explicit conflict reconciliation, ambiguous
  approval retry, stale-response guards, PDF selection/invalidation, final versus
  historical files, download URL origins, legacy clone and keyboard dialog/tabs.
- Confirmed fixed-height shell and scroll ownership in source and inspected the
  actual-study homepage and mobile report screenshots. Browser geometry checks
  cover 1440×900, 1280×720 and 390×844, including all seven tabs and long reports.
  Source search found none of the removed slogans/branding helper copy.

## Final verification

- `.venv/bin/ruff check backend tests scripts`: passed after the fix.
- `.venv/bin/pytest -q`: **418 passed, 20 skipped, 7 warnings in 206.01 seconds**.
  Run outside the restricted sandbox because existing ASGI FileResponse tests
  stall inside it. The 20 skips are existing opt-in Docker isolation and
  publication compiler integration cases (`RESEARCHPILOT_ISOLATION_TESTS` and
  `RUN_PUBLICATION_INTEGRATION`). Warnings are third-party deprecations.
- `npm --prefix frontend run typecheck`: passed after the fix.
- `npm --prefix frontend run build`: passed after the fix, 1,843 modules.
- `git diff --check`: passed.
- Expanded `frontend/tests/workbench_browser.py`: passed after the fix against
  Vite port 5174 with intercepted API fixtures, Chromium 1243, and no JavaScript
  errors. Screenshots: `/tmp/researchpilot-final-review-browser/`. The first run
  failed the new clean-draft assertion as expected; the final run passed both new
  navigation cases and the existing settings/approval/PDF/layout regressions.
- Separate API-origin browser coverage passed in the frontend worker before this
  local storage cleanup. The cleanup changes no request or artifact URL handling.
- Real HTTP with deterministic execution, 21 unmocked tab/viewport checks, copied
  live database migration preserving five runs/181 artifacts, and read-only live
  page checks are separately documented in `integration-validation.md`.

No new paid model study or Docker scientific experiment was run for this task;
application fixtures and migration/layout evidence are not scientific validation.

Backend/frontend/test source ownership is released to the main session.
