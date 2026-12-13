# ResearchPilot workbench contracts

During the approved redesign, consume the backend's versioned 23-stage catalog,
persisted reports/pending approval and deliverables projection. Explicit approve
and revise replace guided resume-as-approval. PDF is the primary paper view;
process/history is separate. These requirements supersede the legacy guided and
Markdown presentation below. The active task's integration contract specifies
the exact public DTOs; backend workflow-v2.md owns state and publication rules.

## 1. Scope / trigger

Read before changing the Chinese React workbench, API types, live progress or
research controls. Source owners are `frontend/src/App.tsx`, `src/api/`,
`src/hooks/useResearchRun.ts` and `src/styles.css`.

## 2. Signatures

`api` in `src/api/client.ts` owns REST requests, typed errors, uploads and binary
downloads. `subscribeToRunEvents(runId, after, onEvent, onConnection)` owns SSE.
`useResearchRun(runId)` exposes the server snapshot and connection/loading/error
state. Run navigation uses the `?run=<id>` query parameter.

## 3. Contracts

The backend snapshot is the source of truth for run/stage state and scientific
results. Do not invent local stage completion, placeholder results or model usage.
API types in `src/api/types.ts` match `backend/researchpilot/schemas.py`.

Run/artifact revisions are numbers; event revision IDs are strings. Dataset
uploads return `columns: string[]`. The `upload` config option is a UI action,
not a valid run dataset until replaced by `upload:<dataset-id>`.

SSE events use default message frames and monotonic per-run `seq`. Refetch the
snapshot after changes; reject late responses from another run or an older
sequence. Reset cursor/state when switching runs. Terminal states do not need
an endless reconnect loop. Dispose subscriptions when leaving a run.

Resume with no instruction posts an empty body. Versioned changes use
`api.intervene(id, instruction, restartFrom)` and display the resulting revision.
Only valid artifacts belong in current result views. Explain stale artifacts
and source evidence scope accurately. Downloads use server-issued artifact IDs.

Provider keys never enter the client. Read only `/api/config/public` readiness
and capabilities. Markdown is rendered without arbitrary raw HTML execution.

## 4. Validation and error matrix

Show persisted intervention instructions, revision numbers and effective/pending
states. Current clients use the complete task settings form described below.
For historical token-only recovery clients using the compatibility `/budgets`
route, a recovery budget is optional and must be explicitly entered. Use integer
step 1 with a minimum of the previous budget + 1; a step of 1,000 would reject a
round value such as 160,000 when the minimum is 80,001 through native browser
validation before any request reaches the API. The new `/settings` route follows
its own three-budget reduction/usage rules instead of this increase-only minimum.

Figure galleries group the same logical filename across formats, manuscript
copies and retained revisions. Prefer the newest valid revision and then a
browser-supported preview format; Markdown figure lookup also prefers the newest
matching valid revision.

| Condition | UI behavior |
| --- | --- |
| API unavailable | Chinese connection error and retry; no fake run |
| HTTP typed error | Show `error.message`; retain recoverability |
| No runs | Show working topic form and honest empty state |
| Pausing | Show pending pause until server confirms paused |
| Waiting for user | Expose continuation and instruction controls |
| Failed/cancelled | Preserve visible artifacts and truthful status |
| Late old-run response | Ignore it |
| New intervention revision | Refresh stages, results and artifact validity |

## 5. Good / base / bad cases

- Good: a user switches runs while an old fetch is pending; the new run never
  displays the old paper or event cursor.
- Base: topic submission navigates to the newly returned run and streams progress.
- Bad: displaying a static successful experiment as if the current run produced it.

## 6. Required checks

Run `npm --prefix frontend run typecheck` and `npm --prefix frontend run build`.
Use an actual browser against the local API for creation, navigation, live
progress, pause/resume, intervention, paper preview and downloads. Inspect a
desktop and mobile width; page-wide horizontal overflow is a defect.

## 7. Wrong versus correct

Wrong: use a global last-event cursor across all run IDs.
Correct: reset the cursor for each run and accept only events with that run ID.

Wrong: reconnect the EventSource whenever an event increments the snapshot seq.
Correct: keep a stable subscription, advance its cursor, and reconnect only on
connection failure while a run still needs live updates.

## Version 2 client contracts

For `autoresearchclaw-23-v1`, obtain phase/stage definitions from `/api/workflow`.
Manual waiting is a persisted exact-result decision. Render its report and separate
approve/revise controls; neither reconnect, no-body resume nor closing the page
provides consent. Submit `approval_id`, `expected_revision`, `execution_id` and a
stable `idempotency_key`; preserve the exact request across an ambiguous failure
and page reload for an explicit retry. Refresh on conflict.

Use snapshot `state_version` and selected-run/generation identity to reject delayed
responses. Events announce changes and advance a per-run cursor; they must not
reconstruct scientific state or produce approvals. Keep SSE subscriptions stable.

`VITE_API_ORIGIN` is resolved centrally in `api/client.ts` for REST, SSE and artifact
links. Independent deployment must not accidentally send downloads to the frontend
origin. Same-origin Vite proxy configuration is a separate server-side setting.

PDF is the primary paper view. Use only the backend `deliverables` selection;
show draft/blocked states honestly, and permit final export only when ready.
A source revision immediately removes the previous current-paper selection even
though its history artifacts remain. Final-stage changes return through paper
revision, checks and recompilation; explain that effect before submission.

New studies use their stage reports and registered artifacts for literature and
experiment displays. Empty legacy `sources`/`experiments` fields do not imply no
work was done in the new workflow. Keep final delivery groups separate from process
and stale history. Historical eight-stage runs stay readable and require explicit
clone to continue; cloning does not fabricate newly completed stages.

Browser regressions are in `frontend/tests/workbench_browser.py`; cover same and
separate origins, delayed stale responses, exact decision retry after reload,
PDF selection invalidation, final/history separation and mobile overflow. Fixture
screenshots prove the client contract; actual API research and PDF acceptance are
additional release checks.

## Task controls and UI structure

The task-settings contract is in [backend/task-settings.md](../backend/task-settings.md).
Use `PATCH /api/runs/{id}/settings` with `expected_settings_version` for mode,
review-node, cumulative-budget and model-wait-limit edits. Ordinary SSE progress must not reset a
dirty form or change its settings edit token. Keep drafts keyed by run identity;
preserve them after validation/conflict errors and require an explicit retry.
Apply saved snapshots through the same monotonic state-version guard as all other
responses. Mode switching cannot consume a pending approval.

If a save can resolve after leaving the task, clear its confirmed stored draft
in the successful request path as well as the mounted component lifecycle. Clear
only the exact submitted draft: returning to the task and entering newer input
must not let the old response delete that newer draft. Test both leaving until
success and returning/editing before the old response arrives, followed by reload.

Home is a task list with search/status filter and a functional new-task dialog.
Task details have normal tabs: 流程、文献、实验、论文、文件、记录、设置.
Settings and creation share normal labeled mode, review-stage and budget fields.
Display model calls, tokens and CPU usage/limits as readable data. Derive review
stage titles/order from the workflow catalog; do not hardcode a second list.

The normal field `模型等待上限（分钟）` maps to
`budgets.model_timeout_seconds` (strict integer seconds, minimum 60; default 900).
It controls each model role's wait, not consumed CPU time. Preserve old drafts'
existing values/version when adding this field from the current saved snapshot;
old snapshots/configs without it use 900. Validate minute-to-integer-second
conversion, boundaries, reload and successful save/navigation together.
All four budget/wait fields have no fixed maximum in validation, fallback
metadata or native HTML attributes. Public metadata supplies minimums only;
retain finite, exact integer validation and minute-to-second conversion.

Use the official shadcn sidebar-07 composition and source-owned shadcn/Radix
primitives with Tailwind, neutral white/gray surfaces, restrained blue, normal
14–16px controls and body text, fine dividers and modest corner radii. Remove promotional copy,
eyebrow headings, decorative badges/stamps, repetitive subtitles, static helper
microcopy, version footer and nonfunctional avatar controls from JSX. Enlarging
the old decorative text or hiding it with CSS does not satisfy this requirement.
Actual report content, validation errors and necessary labels remain visible at
normal size. Do not trim scientific report prose to meet a decorative copy rule.

Desktop layout has a definite `100dvh` shell, non-growing sidebar and fixed main
header/tab rows. Middle navigation and main content scroll within `min-height:0`
containers. Loading, long reports, live updates and switching short/long tabs must
not push the sidebar status outside the viewport. Use a navigation drawer at
mobile widths; allow local table/code scrolling without page-wide overflow.

Regression example: at 1440×900 the old flex/min-height layout grew the sidebar to
1465px and put its footer at y=1361. Test bounding rectangles and actual scrolling
on both long/short views, not only screenshot appearance at the initial page.
Validate desktop 1440×900 and 1280×720 plus mobile 390×844, keyboard focus, dialog
Escape/focus return, review controls and the absence of old decorative strings.

## shadcn components and interaction boundaries

Keep React 18 and Vite. Reusable UI source lives in `src/components/ui/`, with
`cn` in `src/lib/utils.ts` and `@/` resolving to `src/` in both TypeScript and
Vite. Use React 18-compatible official components that forward refs; newer
registry components assuming React 19 ref props are not interchangeable. Retain
the upstream MIT license and component provenance when adapting copied source.

Tailwind owns shared controls and semantic tokens. Use a 16px root so `text-sm`
is 14px; do not shrink copied Sidebar group labels or visible control text below
that size. `--muted` is a surface token, not the old application's muted text
color. Scope scientific prose/table/code styles; unlayered global button/input/
label styles can override component utilities and must not be restored.

Radix Select uses `value`/`onValueChange`; Checkbox considers only
`checked === true` selected. Preserve native numeric Input constraints and the
existing minute-to-integer-second conversion. Give composite triggers explicit
disabled state and accessible labels. Set non-submit buttons inside forms to
`type="button"`. Rendering, tab selection and closing overlays are not API
mutation triggers.

Keep `useSettingsDraft` above conditional tab content. Existing durable draft
and exact submitted-decision retry contracts apply across the visual migration;
unsent review feedback remains component-local. Creation retains a successful
CSV upload when the subsequent create request fails. Cancellation requires an
explicit AlertDialog confirmation; dismissal sends no request. All mutation
paths retain duplicate-submit locks.

Dialogs and the mobile navigation Sheet must trap focus, support Escape and
return focus to their opener. If the opener unmounts with the mobile Sheet,
return focus to the external navigation trigger instead of a detached element.
Mount Sidebar menu tooltips only for the collapsed
desktop state; a hidden-but-mounted tooltip can consume Escape before the mobile
Sheet receives it. Creation cannot close while submission is locked. Its dataset
and language Selects have explicit open state; while a child is open, the parent
Dialog prevents Escape dismissal and closes that child first. Rapid nested opens
can otherwise race Radix layer registration and dismiss the entire form. Test
repeated mount/open/Escape cycles, with focus returning to the field before the
second Escape closes the dialog.
Portalled content must use component tokens/classes, not styles dependent on
the triggering form's ancestors. Sidebar collapse must not remount the run/SSE
hook. Long content scrolls within constrained regions, including modal bodies,
tables and code blocks.

Render report narratives with `react-markdown` and `remark-gfm`, without raw HTML
execution. Check names/details remain plain text: a value such as `>=2` must not
lose its leading comparison operator through Markdown blockquote parsing. Preserve complete DTO text, artifacts and scientific limitations;
the ban on decorative microcopy does not permit removing research content.

Browser tests select Radix controls by combobox/option/checkbox/radio roles and
accessible labels, not native `select_option` assumptions. Cover upload/create
retry without duplicate upload, cancel dismissal/confirmation, busy controls,
nested Select Escape, keyboard Tabs, collapse/mobile navigation and rich long
Markdown. Keep same-origin and separate API-origin tests. Live inspections must
block API mutations and verify saved artifact hashes; fixture approval tests
must never operate on real research.
