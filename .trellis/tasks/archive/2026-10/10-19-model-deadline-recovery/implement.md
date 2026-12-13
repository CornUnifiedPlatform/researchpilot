# Implementation

- [x] Read real failed-attempt timestamps and code; identify 300-second local deadline.
- [x] Backend implementer: persisted timeout limit, runtime propagation, error diagnostics, regression tests.
- [x] Frontend implementer: ordinary timeout field, draft compatibility, API contract and browser validation.
- [x] Independent checker: migration, races, accounting and timeout propagation; lint, pytest, frontend typecheck/build.
- [x] Main: backup, safe API restart, actual failed-stage recovery with explicit review boundary.
- [x] Inspect desktop/mobile settings and actual recovery state, document real timings/usage separately from fixtures.
- [x] Update specs and retrospective, commit, archive and journal.

Checks: .venv/bin/ruff check backend tests scripts; .venv/bin/pytest -q; npm --prefix frontend run typecheck; npm --prefix frontend run build; focused Playwright form/reload checks. Docker opt-in tests are unrelated unless isolation changes.
