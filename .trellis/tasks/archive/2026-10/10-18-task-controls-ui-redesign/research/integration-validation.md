# Integration validation

## Real HTTP API, deterministic execution fixture

Passed against an independent Uvicorn API on `127.0.0.1:8766` with a disposable
database under `/tmp/researchpilot-controls-validation/`. The service uses the
production API/service/storage and a deterministic stage engine; no provider
requests, generated scientific experiments or publication-quality claims.

Validated through HTTP:

- Creation and persisted mode, selected review stages and all three budgets.
- Manual pending gate survives switching to automatic mode.
- Approving stage one proceeds to selected stage two, then selected stage three.
- Removing review nodes preserves an existing pending result.
- Stale settings edit returns 409; invalid integer range returns 422.
- Inactive limit reduction preserves cumulative usage.
- Pause/resume preserves the exact pending gate.
- Running limit reduction returns 409; a live switch to manual waits at the next
  boundary and a raised call limit persists.

Disposable run IDs: `f1eebeb069874504a5027a418a570a12`,
`842f7adfb7d144e28bfae9745ee68b0d`. Both cancelled after verification. Live research
data was not modified. Script: `/tmp/researchpilot-controls-validation/http_checks.py`.

## Existing-data migration

Created a read-only SQLite backup of the live database into
`/tmp/researchpilot-controls-validation/migration-copy/`, then initialized the new
store on the copy. Hashes of all five runs' identity/status/mode/budgets/usage/state
and all 181 artifact rows matched before and after migration. Every row acquired
`review_stages=[]` and `settings_version=0`. The live database was not mutated.

## Real browser connected to the fixture API

Passed against Vite `127.0.0.1:5174` proxying the independent API on 8766. No
browser route mocking was used in this pass. Chromium 1243 reported no JavaScript
errors.

- Created a manual task from the new dialog with 160 calls, 900,000 tokens and
  90 minutes CPU.
- Switched to auto in the task header; the current approval remained.
- Saved two review stages and raised limits to 192 calls, 1,000,000 tokens and
  120 minutes through Settings; reloaded and verified every value and selection.
- Approved twice and observed the two selected gates in sequence.
- Checked all seven tabs at 1440×900, 1280×720 and 390×844: 21 views, no horizontal
  viewport overflow. Desktop document height stayed at viewport height and sidebar
  footer remained within the viewport for every tab.
- Opened mobile navigation and closed it with Escape.

The disposable run `3f85c6e35e9547ccaee7f794aedf0428` was cancelled after checking.
Screenshots and measured geometry are under
`/tmp/researchpilot-controls-validation/screenshots/`; browser script is
`/tmp/researchpilot-controls-validation/browser_checks.py`. Visual inspection
identified missing Linux CJK sans-serif fallbacks; frontend worker is addressing
that typography issue before final screenshots. The fallback was then corrected
and independently viewed on the actual local workbench.

## Read-only existing-study browser check

Opened the actual local homepage, failed v2 study and completed legacy study on
port 5173 without issuing task commands. All three stayed at 1440×900 document
dimensions with footer bottom y=900; no JavaScript errors. Screenshots are
`live-home.png`, `live-task.png`, and `live-history.png` in the same screenshot
directory. Existing long topics and saved research report content remain readable.
The old study's pre-existing model timeout was retained; it was not resumed.

## Final automated checks

Independent final reviewer ran the full suite: **418 passed, 20 skipped**, 7
warnings, 206.01 seconds. Skips are pre-existing opt-in Docker isolation/compilation
checks; no new scientific experiment was performed. Ruff, frontend typecheck,
production build and diff whitespace checks passed.

Both same-origin and explicit API-origin browser suites passed during frontend
implementation. Final review then reproduced/fixed a stored settings draft left
behind when saving completed after navigation, and added regressions for both that
case and preserving newer edits before the old response arrives. The expanded
same-origin browser suite and frontend checks passed after that fix.

Final visual review passed with Linux CJK sans-serif fallbacks.

## Applied service update

- Checked that no task was queued/running/pausing, backed up the live SQLite DB
  to `/tmp/researchpilot-controls-validation/pre-deployment.sqlite3`, and checked
  again immediately before restarting only `researchpilot-api.service`.
- API PID changed from 4000244 to 4143883; frontend PID remained 4047631. Both
  services are active and enabled.
- Compared all five tasks before/after: status, mode, current stage, revision,
  usage, budgets and pending approval were identical. New settings fields were
  available after the additive migration.
- Local API, frontend proxy and public domain returned ready health and all three
  `budget_limits` fields. OpenAPI exposes `PATCH /api/runs/{run_id}/settings`.
- Read-only browser acceptance on the public domain passed for homepage and the
  existing task's Settings page. Its saved limits remained 128 calls / 800,000
  tokens / 60 minutes; no draft was dirty. Desktop/mobile screenshots saved as
  `published-home.png`, `published-settings.png` and
  `published-settings-mobile.png`; no JavaScript errors or horizontal overflow.
- Independent test servers on 8766/5174 were shut down after validation. No
  existing research was resumed or reconfigured during deployment.

All implementation, quality and deployment acceptance is complete.
