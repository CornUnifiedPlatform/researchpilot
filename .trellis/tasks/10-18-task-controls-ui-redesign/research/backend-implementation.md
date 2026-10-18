# Backend implementation and validation

Implemented on 2026-10-18 under the approved task design. Ownership: backend DTO,
workflow catalog validation, SQLite transitions, API/service integration, and backend
regressions. No frontend, documentation/spec, provider credentials, live run data, or
live services were changed by this implementation worker.

## Implemented contract

- `PATCH /api/runs/{id}/settings` accepts required strict integer
  `expected_settings_version >= 0`, plus one or more of `mode`, `review_stages`, and
  a partial `budgets` object. Reject explicit null, empty patches, duplicate/unknown
  stages, floats, booleans, numeric strings and out-of-range limits.
- Mode accepts `auto|manual`; creation still accepts `guided` as a manual alias.
  Review stage lists persist in catalog order. Snapshot fields default to
  `review_stages=[]` and `settings_version=0`; migration is additive.
- Public configuration adds `budget_limits` with per-field `min`/`max` metadata
  derived from the same validated creation schema.
- Settings write in one immediate transaction against current status, usage,
  unresolved token reservations and execution/request activity. Non-no-op writes
  increment settings/state versions and emit `run_settings_updated` containing
  `previous`, `current`, and `settings_version`. Saving does not enqueue work.
- Conflict codes are `settings_conflict`, `budget_reduction_requires_pause`,
  `budget_below_usage`, `invalid_transition`, and
  `legacy_workflow_requires_upgrade` (HTTP 409, recoverable). Invalid request values
  use the existing HTTP 422 `validation_error` envelope.
- Pending approvals remain exact-result authority after mode changes/deselection,
  including repair routing and final publication. Selected stages create fresh
  gates on later executions. Boundary decisions read settings within the completion
  transaction. No retroactive approval is created for completed stages.
- Clones copy current workflow review rules and budgets into version zero; legacy
  clones start with an empty review list. Successful compatibility token-budget
  increases also increment settings version.
- Budget decreases require no live worker/attempt/request and must cover consumed
  usage plus unresolved token reservations. Worker exit releases superseded running
  attempt rows. Startup releases old attempt/request activity even when a crash
  happened after run status changed; `tokens IS NULL` reservations remain held.
- Existing runtime already reads persisted remaining CPU immediately before each
  isolated operation and reserves model usage transactionally. Regression confirms
  an increase during an operation does not alter that operation's timeout; the next
  allocation uses the higher ceiling minus actual consumed time.

## Validation

- `.venv/bin/ruff check backend tests scripts`: passed.
- `.venv/bin/pytest -q tests/test_run_settings.py tests/test_workflow_v2.py tests/test_api.py tests/test_research_runtime.py`:
  80 passed in 28.22 seconds with `require_escalated`.
- Added two further tests for stale stopped worker recovery and active-worker/cancel
  rejection, plus a completed-settings rejection assertion. Re-ran
  `tests/test_run_settings.py`: 38 passed. These extend the earlier 80-test result
  to 82 unique covered test cases; do not describe 82 as one single suite run.
- `git diff --check -- backend tests`: passed.
- Restricted sandbox runs stalled in existing ASGI `FileResponse` tests; a bounded
  faulthandler run confirmed idle AnyIO worker/event-loop stacks and timed out.
  The identical focused suite completed outside the sandbox. Only the worker's two
  stalled pytest processes were terminated; no product services were interrupted.

## Files and follow-up

Changed `backend/researchpilot/{schemas,workflow,storage,service,api}.py`, added
`tests/test_run_settings.py`, and extended `tests/test_api.py` and
`tests/test_research_runtime.py`. No changes were needed in scientific runtime
allocation code itself.

Main session owns independent review, full-suite integration, UI/browser checks,
spec/docs updates, and safe rollout. These tests use controlled stage outputs and
fake execution receipts; they do not claim a new real model experiment or scientific
publication validation. Actual HTTP integration and copied-live-DB migration checks
are recorded separately by the main session.
