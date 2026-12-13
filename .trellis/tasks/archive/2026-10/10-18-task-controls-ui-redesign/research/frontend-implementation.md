# Frontend implementation

Implemented by the frontend Trellis worker on 2026-10-18. Ownership covered
`frontend/src/**` and `frontend/tests/workbench_browser.py`; no backend or live
service mutation was performed by this worker.

## Changes

- Replaced the original app shell and complete stylesheet with a fixed `100dvh`
  application: persistent sidebar header/footer, separately scrolling navigation
  and content, and a native dialog navigation drawer on mobile.
- Home is a searchable, status-filtered task table with a functional new-task
  dialog. Removed all original hero copy, section kickers, slogans, footer stamps,
  version descriptions, selling-point badges and helper microcopy. UI text uses
  at least 14px. System CJK sans-serif fallbacks include installed Linux fonts.
- Split task detail into `RunPage`, `NewTaskDialog`, `SettingsFields` and retained
  scientific views in `ResearchViews`. Seven plain tabs: 流程、文献、实验、论文、
  文件、记录、设置. Workflow presents the phase/stage list beside the saved report
  and exact-result approval controls. Generic runtime errors no longer suggest
  changing budgets for unrelated provider failures.
- Added typed settings API integration. Task header mode switching submits a
  mode-only patch. Creation and settings share review-stage selection and three
  visible budget controls; CPU minutes convert to integer seconds without losing
  the existing 30-second minimum. Public API budget ranges are consumed with
  backwards-compatible documented defaults.
- `useSettingsDraft` retains dirty drafts per run in session storage, survives
  SSE refreshes, tab and task navigation, uses `settings_version` for concurrency,
  and offers explicit reconciliation after conflicts. Failed requests retain
  input. The authoritative snapshot retains its state/revision/sequence guards.
  Late settings responses cannot reset a clean draft to an older settings version.
- Preserved exact approval retry identity across ambiguous failures/reload,
  pending gates after mode changes, report-only v2 literature/experiments,
  deliverables-selected PDF, historical file separation, downloads and explicit
  legacy clone. Native dialog focus is moved to the topic field after opening;
  Escape returns focus to the trigger. Tab navigation supports arrow/Home/End.

## Worker validation

Passed:

```text
npm --prefix frontend run typecheck
npm --prefix frontend run build
PLAYWRIGHT_CHROMIUM_EXECUTABLE=/root/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome .venv/bin/python frontend/tests/workbench_browser.py
FRONTEND_TEST_ORIGIN=http://127.0.0.1:5175 FRONTEND_TEST_API_ORIGIN=http://127.0.0.1:8766 FRONTEND_SCREENSHOTS=/tmp/researchpilot-frontend-browser-cross-origin PLAYWRIGHT_CHROMIUM_EXECUTABLE=/root/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome .venv/bin/python frontend/tests/workbench_browser.py
```

The second browser run used temporary Vite port 5175 with
`VITE_API_ORIGIN=http://127.0.0.1:8766`; the first used the main session's independent
Vite port 5174. Both tests use intercepted API fixtures, not research evidence.
Chromium arguments include `--no-sandbox --no-proxy-server`.

Browser coverage: task search/filter; dialog initial/return focus and Escape;
creation with two review stages and all three limits; quick mode switch preserving
pending approval; settings validation, save, network failure, concurrency conflict
and persisted reload; dirty values surviving usage/SSE updates, tabs and task
navigation; no consent from reconnect; exact approval retry after reload; old
snapshot rejection; resume preserving approval; report-only source/experiment
tabs; PDF selection and invalidation; draft/export/history separation; final
approval/revision; legacy clone; 1440×900, 1280×720, 390×844; long report/topic,
fixed desktop footer, no viewport overflow, all visible UI text at least 14px and
no old decorative strings. No browser JavaScript errors.

Screenshots:
- `/tmp/researchpilot-frontend-browser/`
- `/tmp/researchpilot-frontend-browser-cross-origin/`

The main session independently reported successful real HTTP/API/storage tests
using its controlled deterministic engine on 8766, plus 21 tab/viewport views and
read-only checks of live failed/legacy tasks. Those are separate evidence from the
worker's intercepted fixtures; main owns their final validation record.

## Handoff

Source and browser regressions are ready for independent final review. The last
source change removed the generic error-banner budget action; it does not alter
API or layout contracts. Main owns final full quality gate, safe deployment,
operational service checks and Trellis completion. No new frontend dependency was
required. A new paid research experiment is outside this change's validation scope.
