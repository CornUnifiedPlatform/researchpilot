# Model deadline frontend implementation

## Scope and contract

Added `budgets.model_timeout_seconds` to the frontend API contract and reused
`BudgetLimits` for creation. Creation/settings share one ordinary field labelled
`模型等待上限（分钟）`; minutes are submitted as integer seconds. The new limit is
independent of accumulated calls, tokens and CPU usage, so it does not appear as
consumed usage. No decorative explanation or helper text was added.

The field defaults to 15 minutes (900 seconds), accepts 1–30 minutes, and rejects
values that do not resolve to integer seconds. The existing CPU conversion and
new timeout conversion share the same finite-number/integer-second guard with
1e-6 floating point tolerance. Calls/tokens retain integer validation. Four
fields use a two-column desktop grid and the existing single-column mobile grid.

## Compatibility

- A snapshot/default budget object missing `model_timeout_seconds` receives 900.
- Public `budget_limits` metadata may be partial; merge documented defaults with
  supplied fields, preserving the new range when older metadata has three keys.
- Old dirty sessionStorage drafts retain their input, dirty flag and settings
  version. A missing timeout input is filled from the current task's saved value,
  not unconditionally reset to 900. Existing stored timeout edits remain intact.
- Existing exact-draft clearing when a save resolves after navigation is retained.
  Late saves do not erase newer inputs entered after returning to the task.

## Files changed

- `frontend/src/api/types.ts`
- `frontend/src/api/client.ts`
- `frontend/src/components/SettingsFields.tsx`
- `frontend/src/hooks/useSettingsDraft.ts`
- `frontend/src/styles.css`
- `frontend/tests/workbench_browser.py`

## Validation

Passed `npm --prefix frontend run typecheck`, `npm --prefix frontend run build`,
and Python compilation of the browser regression script.

The complete browser regression suite passed using an independent Vite server on
5174 and intercepted API fixtures; it does not mutate real tasks or call models:

```bash
FRONTEND_SCREENSHOTS=/tmp/researchpilot-model-deadline-browser \
PLAYWRIGHT_CHROMIUM_EXECUTABLE=/root/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome \
.venv/bin/python frontend/tests/workbench_browser.py
```

Added assertions:
- Missing timeout in an old snapshot and partial old public limits renders 15.
- Creation with 16.5 minutes submits 990 seconds.
- Editing to 20.5 minutes submits 1230 seconds and survives reload/navigation.
- Empty, 0.5, 30.1 and 1.001 minutes do not send settings requests.
- An old dirty draft gains the current 20.5-minute deadline while preserving its
  unsaved calls/tokens and optimistic settings version.

Existing regression coverage also passed: concurrency/network errors, dirty
inputs under SSE, save completion after navigation, newer draft protection,
explicit decisions/retry/reload, late snapshots, PDF/history separation, legacy
clone, keyboard dialogs and desktop/mobile geometry. No JavaScript errors.
Screenshots are in `/tmp/researchpilot-model-deadline-browser/`; desktop settings
were visually inspected and retain normal 14px type with no viewport overflow.

A non-required Ruff audit of the existing browser test script reports E501 long
lines (the file already uses compact long-line fixtures/tests); no repository-wide
format-only rewrite was made. The required project Ruff target remains backend,
tests and scripts. Final checker owns the required full gate.

## Handoff

Frontend source ownership released to `/root/final_review`. Independent 5174 Vite
session 79291 remains available to the main/checker session. This worker did not
restart live services, mutate a real research task, or invoke any provider. Main
owns actual-stage recovery validation and deployment.
