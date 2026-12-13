# Implementation plan

## Planning / approval
- [x] Create task after user consent; research official block/source/license/dependencies and existing contracts.
- [x] Complete focused migration research, converge PRD and validate context manifests.
- [x] Present final summary and obtain subsequent implementation approval (user: 确认, 2026-10-19); only then task.py start.

## Execution after approval
1. Capture clean Git/live service baseline. Create isolated implementation branch/worktree and dedicated preview port; avoid public Vite HMR during partial migration.
2. Foundation implementer adds compatible locked Tailwind/Radix dependencies, official shadcn primitives/provenance, aliases and theme. Establish100dvh/sidebar structure, then release shared primitive contracts to page owners.
3. Implement shell/task list, task tabs/flow, creation/settings/approval forms and result/file/PDF/history presentation with explicit file ownership. Preserve data mutation hooks; coordinate any shared CSS change through one owner.
4. Adapt existing browser tests and stale live-script selectors to semantic roles/custom selects. Add targeted coverage for sidebar collapse/mobile drawer, long-page containment, focus/keyboard, Markdown fragments, upload/create retry, cancel confirmation, busy controls and pending review clarity. Preserve prior conflict/decision/origin tests.
5. Independent trellis-check agent reviews source/provenance/contracts and runs required frontend checks, fixing in-scope mechanical defects. Main reviews desktop/mobile screenshots and actual local API views read-only.
6. Update specs to describe shadcn/Tailwind conventions. Bring reviewed change to serving checkout, restart only frontend and verify public health, UI and unchanged API PID/task state. Commit work, archive task and record journal after acceptance.

## Validation
- npm --prefix frontend run typecheck
- npm --prefix frontend run build
- Full frontend/tests/workbench_browser.py on dedicated preview origin, with same-origin and independent API-origin scenarios.
- Existing browser cases: task creation, old config/snapshot/draft, limit conversions, conflicts, exact save cleanup after navigation, review ambiguous retry, publication/history separation, long task names, error states.
- Added migration cases: successful CSV upload followed by creation failure/retry without duplicate upload; cancel dismiss/confirm with exactly-once mutation; disabled/busy composite controls; actual Radix focus return/Escape including nested Select; controlled selects/checkboxes; keyboard Tabs; desktop collapse and mobile Sheet; fixed sidebar status; long vs short tabs at1440x900,1280x720,390x844 with no page-wide overflow and visible control/body text at least14px.
- Rich long-report fixture: headings/lists/table/code/link/raw-HTML attempt, preserved substantive content, semantic Markdown output and bounded local scrolling.
- Update frontend/tests/live_readonly_browser.py and frontend/tests/live_delivery_browser.py labels/selectors before running them. Keep the read-only guard blocking non-GET/HEAD/OPTIONS API requests and verify available artifact download hashes.
- Read-only deployed API page checks for5existing tasks, current live stage/status, saved model timeout, PDF/history downloads. No paid-model or research mutation required for a presentation-only change.
- git diff --check. Run affected backend/API tests only if public DTO/client behavior changes; backend/source migration is out of scope.

## Completion gates
Official source components actually used; no sample charts/accounts/slogans; all seven tabs and four limits functional; long report readability and approval actions verified; full browser suite and typecheck/build pass; actual desktop/mobile screenshots reviewed; formal frontend/API health confirmed with backend state untouched.

## Execution status
- [x] Isolated implementation, official source/license integration and all views rebuilt.
- [x] Frontend typecheck/build, independent review, both full browser configurations and actual read-only inspections passed.
- [x] Specs and source provenance updated.
- [x] Frontend-only rollout and public smoke; implementation committed as fad4c9f.
- [x] Quality gate complete; task archived and session journal recorded through Trellis finish-work.
