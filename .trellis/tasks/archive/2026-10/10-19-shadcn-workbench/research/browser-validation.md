# shadcn browser acceptance — 2026-10-19

All product work and fixture tests ran in `/tmp/researchpilot-shadcn-workbench`.
No live research mutation or paid model request was made by these tests.

## Final results

| Check | Result | Evidence |
| --- | --- | --- |
| Full fixture suite, frontend/API same origin `5174` | Passed, exit 0 | `/tmp/researchpilot-shadcn-browser/same-origin/evidence.json` |
| Full fixture suite, frontend `5175`, API origin `8765` | Passed, exit 0 | `/tmp/researchpilot-shadcn-browser/separate-origin/evidence.json` |
| Actual API literature/report/download inspection | Passed, zero mutation requests and browser errors | `/tmp/researchpilot-shadcn-browser/live/evidence.json` |
| Actual Huber all-tab delivery inspection | No failures; incomplete research observations marked pending | `/tmp/researchpilot-shadcn-browser/live-delivery/evidence.json` |
| Python browser files | `py_compile`, Ruff excluding existing long-line style (`--ignore E501`), `git diff --check` passed | Test worker execution log |

Full fixture runs finished after the final product fixes, including nested Select
Escape handling, mobile dialog focus fallback, collapsed brand visibility and
review status styling. Both write their origin and complete scenario list to the
evidence files. Screenshot directories have the same paths as their evidence.

## Preserved and added coverage

The existing state regressions remain: settings versions and conflicts, dirty
draft retention across SSE/tabs/navigation, delayed-save cleanup, old
snapshot/config/draft compatibility, strict minute-to-second budgets, exact
idempotent approval retry after reload, stale snapshot rejection, no consent from
mode changes/SSE/resume, v2 report projections, PDF invalidation, final/history
separation and explicit legacy clone.

Added migration checks exercise real Radix roles: status/data/language/mode/history/
rerun selects; radio and review checkboxes; nested Select and Dialog Escape with
focus return across repeated remounts; keyboard Tabs arrows/Home/End; mobile
Sheet Escape and navigation; drawer-to-new-task-to-close focus restoration;
desktop collapse with hidden brand text; upload-success/create-failure retry
without duplicate CSV upload; busy controls and modal close guards; explicit
AlertDialog cancellation exactly once; actual pause/resume and failed-stage
intervention against intercepted fixtures.

Rich report coverage verifies Markdown headings, tables, code, links, preserved
long content and escaped raw HTML without script/image execution. Check details
retain literal scientific comparison operators, including `>=2`, `m < 2` and
`m > 2`. Long/short tabs and actual long-report scrolling are checked at
1440×900, 1280×720 and 390×844; page dimensions remain bounded, desktop connection
footer stays visible and ordinary visible text is at least 14px.

## Defects found and fixed by component owners

- New-task DialogTitle's custom ID needed a matching `aria-labelledby`.
- Markdown interpreted leading `>=2` in scientific check details as a blockquote;
  check details now remain literal text.
- A mobile Sheet opener disappears when it launches creation; closing creation
  now falls back to the existing sidebar trigger.
- Rapid nested Select opening could leave the parent's Escape listener active
  while the library registered layers. Controlled child-open state now consumes
  Escape in the parent, closes only the child and restores its trigger focus.
  Forms owner additionally passed 20 alternating data/language cycles; permanent
  tests repeat three remounts without artificial settling delays.
- Collapsed sidebar brand had a clipped letter; collapsed text is now hidden.

Test-only setup fixes: seed old drafts in a top-window init script before app
mount, avoiding a race with clean-draft effects and avoiding PDF iframe storage;
update stale labels/native-select selectors to actual semantic controls; preserve
mathematical symbols while comparing Markdown via the declared dev parser;
repair a preexisting Python 3.11-incompatible f-string.

## Actual research scope

The inspected Huber task `22c963d8e2ff4a06953a1298b26df3fd` was failed at
`code_generation`, state version 416, while inspection ran. Six saved
literature/hypothesis reports rendered and one registered artifact's downloaded
SHA256 matched `d0beac2a1db33a3c52fb835ef4ab1c54bab1ca2cd4a15831512da398ad6868ad`.
All available stage reports, literature/experiment views, history and mobile
views passed the broader read-only inspector. Unexecuted experiment measurements,
final PDF/package and completed-research checks remain pending. Fixture PDF
checks establish frontend behavior, not scientific completion.
