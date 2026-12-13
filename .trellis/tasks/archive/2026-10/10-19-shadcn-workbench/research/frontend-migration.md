# Research: Behavior-preserving shadcn frontend migration

- Query: Which frontend contracts, selectors and layout rules need attention when native controls move to shadcn/Radix?
- Scope: Internal source and test inspection; external component research belongs to the main session.
- Date: 2026-10-19

## Findings

### Files found

| File | Responsibility / relevant code |
| --- | --- |
| `frontend/src/App.tsx:28` | Concurrent initial loading, monotonic task-list snapshots, query-string navigation, current native navigation drawer and task filters. |
| `frontend/src/components/RunPage.tsx:38` | Seven-tab selection, persistent settings hook, quick mode writes, server-owned actions, stage navigation and exact approval mounting. |
| `frontend/src/components/NewTaskDialog.tsx:13` | Native modal focus/close behavior; creation, CSV upload and retry reuse. |
| `frontend/src/components/SettingsFields.tsx:12` | Shared creation/settings values, strict budgets, minute-to-second conversion and catalog review fields. |
| `frontend/src/hooks/useSettingsDraft.ts:11` | Per-run sessionStorage drafts, optimistic settings version, conflict handling and delayed-save cleanup. |
| `frontend/src/components/ApprovalPanel.tsx:19` | Gate/report identity, exact approval/revision commands, persisted ambiguous retry. |
| `frontend/src/hooks/useResearchRun.ts:5` | Snapshot age/identity guards and stable per-run SSE subscription. |
| `frontend/src/components/StageReport.tsx:20` | Full report content and artifact links; currently displays Markdown strings literally. |
| `frontend/src/components/ResearchViews.tsx:146` | V2 report-backed literature/experiment views, legacy content, artifacts/history and safe links. |
| `frontend/src/components/Deliverables.tsx:9` | Backend-selected PDF, publication state, export eligibility, final/history separation. |
| `frontend/src/styles.css:1` | Global rules, fixed viewport shell, inner scroll areas and media queries. |
| `frontend/tests/workbench_browser.py:71` | Main fixture-based browser contract regression. |
| `frontend/tests/live_readonly_browser.py:17` | Actual read-only report/download smoke check; contains outdated UI selectors. |
| `frontend/tests/live_delivery_browser.py:175` | Broader actual delivery inspector; contains outdated names/DOM assumptions. |

### Integration points and invariants

1. **Keep server state and draft ownership above visual primitives.** `RunPage` is keyed by run ID (`App.tsx:82`); `useSettingsDraft` lives in `RunDetail`, outside conditional tab content (`RunPage.tsx:43`). Keep that lifetime when introducing `TabsContent`; do not initialize a fresh settings hook inside a tab that unmounts. URL navigation/back/forward must retain `?run=` and close the mobile drawer (`App.tsx:40`, `App.tsx:56`). Sidebar collapse must not remount the selected task or its SSE hook.

2. **Drafts are versioned separately from progress.** Dirty values and original `settings_version` survive snapshots, SSE, tab changes, navigation and reload (`useSettingsDraft.ts:11`, `:31`). Saving includes `expected_settings_version`, preserves input on failure/conflict, and requires explicit conflict reconciliation (`:38`, `:45`, `:58`). On success after unmount, remove only the exact submitted serialized draft; a later edit must survive (`:47`). Keep the existing hook intact where possible.

3. **Approval is an exact result decision.** `ApprovalPanel.tsx:37` checks report ID, execution ID and revision against the gate; only pending gates on `waiting_for_user` runs are actionable. The parent keys the component by gate ID (`RunPage.tsx:111`). Commands contain `approval_id`, `expected_revision`, `execution_id`, and a stable `idempotency_key` (`ApprovalPanel.tsx:68`). Persist the entire action/body under run+gate before sending; transport/5xx keeps it for explicit identical retry after reload; 4xx clears the pending command and requires reconciliation (`:40`). Mode changes, deselecting review stages, tab activation, modal closing and SSE must never invoke approve/revise. Preserve ref-based duplicate-submit locks, disabled states and the explicit final-delivery action.

4. **Automatic mode can still wait for review.** Quick mode writes only `{expected_settings_version, mode}` (`RunPage.tsx:70`), while settings sends the shared validated object. Existing pending gates survive both mode changes and review-list changes. Make this persisted state readable without creating a new inferred frontend state. The pending-review link on other tabs navigates to the report only (`:89`).

5. **Controls need new event plumbing, not new DTOs.** Radix Select uses controlled `value/onValueChange`, replacing DOM `event.target.value`. Apply to status filter (`App.tsx:84`), task mode (`RunPage.tsx:70`), dataset/language (`NewTaskDialog.tsx:61`), rerun stage (`RunPage.tsx:121`) and history stage (`ResearchViews.tsx:296`). RadioGroup preserves `auto|manual`; Checkbox changes should treat only `checked === true` as selected, not the `indeterminate` string. Keep review order/titles from `catalog.stages` (`SettingsFields.tsx:73`). Pass disabled props explicitly to composite roots/triggers; preserve accessible labels with unique IDs per form instance. Set non-submit Buttons to `type="button"`, especially within forms.

6. **Keep native numeric semantics in shadcn Input.** Preserve required/min/max/step, string drafts, integer validation and precise minutes-to-seconds conversion (`SettingsFields.tsx:28`, `:37`, `:79`). CPU and model wait allow fractional minutes corresponding to whole seconds; calls/tokens are integers. Missing model timeout in old snapshots/config/drafts falls back to 900 seconds without discarding older edits/version (`useSettingsDraft.ts:17`). No change to backend limits or APIs is needed.

7. **Dialog migration must preserve async close and focus behavior.** New task initially focuses topic, restores the opener on dismissal and prevents closing while the request is locked (`NewTaskDialog.tsx:26`). Use a controlled Dialog; route open-change, Escape, outside-click and close button through the same busy guard. Keep errors/form values visible after failure. CSV uploads use real File+target and reuse an already successful upload if creation fails (`:40`); the creation DTO must contain `upload:<id>`, never `upload`. Replace `window.confirm` cancellation (`RunPage.tsx:73`) with explicit AlertDialog cancellation/confirmation, still issuing exactly one cancel only on confirmation. Mobile Sheet needs a named title, focus trap, Escape/focus return and close-on-navigation.

8. **Preserve snapshot and scientific-data boundaries.** Keep `acceptSnapshot`, generation guards and SSE lifetime (`useResearchRun.ts:5`, `:27`, `:54`). PDFs derive only from `run.deliverables.primary_pdf`; export requires ready or explicit legacy export (`Deliverables.tsx:9`, `:46`). V2 literature/experiments use stage reports even when legacy projections are empty (`ResearchViews.tsx:146`, `:203`). Files versus history remains distinct. All download URLs pass through `resolveApiUrl` (`api/client.ts:18`). Report Markdown can reuse installed `react-markdown`/`remark-gfm`, but cannot execute raw HTML, drop scientific text or apply decorative-copy removal to actual content (`StageReport.tsx:26`).

### CSS and scroll risks

- Replace/scope the existing global rules rather than loading the old stylesheet unchanged after Tailwind. Unlayered rules for `button`, `label`, inputs, `svg`, headings and `:disabled` (`styles.css:18`–`:41`) can override layered utilities, strip Button backgrounds/borders, force label direction and add incorrect Select/Input dimensions. Existing `--muted` is a text color; shadcn uses a muted surface token, so reusing it blindly makes surfaces wrong. `--border` and root font sizing also require explicit token decisions.
- Current root is **14px** (`styles.css:8`). Standard Tailwind `text-sm` is rem-based and would compute below 14px with that root; use a coherent root/body scale and ensure visible text satisfies the normal-size requirement. Official block labels often use smaller utilities; review rather than retaining them mechanically.
- Preserve a definite `100dvh` shell, `min-h-0/min-w-0` through all nesting, non-growing headers/footer, and independently scrolling sidebar body/task body (`styles.css:54`, `:73`, `:103`, `:124`). Official SidebarProvider/Inset minimum viewport heights and inset margins must be reconciled with the fixed shell, not added on top of it. A min-height alone does not constrain long content.
- Decide one scroll owner per region. Desktop stage list/report scroll separately; mobile uses bounded stage navigation above a scrolling report (`styles.css:287`). TabsContent's default margins/flex sizing, long titles, PDF min-height, wide tables/pre blocks and text wrapping must not grow the page. Dialog body should scroll between fixed header/footer (`styles.css:196`).
- Portalled Select/Sheet/Dialog content escapes ancestor selectors; style with component classes/tokens, check stacking/focus/scroll-lock, and do not assume the menu lives under the triggering form. Collapsed sidebar should retain accessible names/tooltips and reachable task navigation/footer.

### Browser selector migration

| Existing selector / assumption | Adaptation |
| --- | --- |
| `.select_option()` for 状态 / 任务运行模式 (`workbench_browser.py:199`, `:231`) | Open named combobox and select an accessible `option`; assert selected visible text/ARIA rather than HTML select value. Add dataset/language/rerun/history selection coverage. |
| `.check()` / `.uncheck()` on radios/checkboxes (`:216`, `:240`) | Keep role+accessible-name selectors; use checked-state assertions and click/set_checked compatible with the rendered Radix role. Do not target hidden form inputs. |
| `#topic-input`, modal Escape and opener focus (`:211`) | Preserve useful field ID or switch to its label; keep focus/escape tests and add nested Select Escape plus busy-close behavior. Scope new-task button to its page/sidebar context if multiple openers exist. |
| `.task-title`, `.back-link`, `.sidebar .sidebar-bottom` (`:195`, `:311`, `:449`) | Prefer named navigation/links or stable domain `data-testid` for repeated items and footer geometry; avoid vendor DOM/class dependence. |
| `role=tab`, seven Chinese names (`:445`) | Already semantic and reusable; add arrow/Home/End focus/selection tests against controlled Tabs. |
| `#approval-heading`, `.approval-panel`, `.approval-decisions` (`:353`, `:433`) | Preserve domain markers or a named region; maintain report identity and final-feedback assertions. |
| `.workflow-phase`, `.stage-row`, `details > summary` (`:340`, `:391`) | Preserve stable stage/phase identifiers or update to named region/button + `aria-expanded` when using Accordion/Collapsible. Keep 8-group/23-stage assertions. |
| `.pdf-viewer iframe`, `.publication-state`, `.toast` | Keep semantic PDF title, honest publication text and status announcements; update structural selectors if wrappers change. |
| `document.scrollWidth/scrollHeight`, footer bounding box (`:447`) | Retain checks for all seven tabs at 1440×900/1280×720; add real scrolling and expanded/collapsed sidebar checks, then 390×844 drawer/mobile. |

The live scripts are already stale relative to today's app: `live_readonly_browser.py:44` expects 文献来源 instead of 文献; `live_delivery_browser.py:192`, `:257`, `:325`, `:362`, `:374` expect 研究进度/文献来源/实验结果/最终成果/过程与历史/论文预览 instead of 流程/文献/实验/文件/记录/论文. Its phase `h3`/`details`/row `strong`/`.stage-detail-panel` assumptions (`:205`) also disagree with current `RunPage.tsx:109`. Update these before claiming a fresh live smoke pass. Markdown rendering also means raw Markdown strings will no longer equal DOM `inner_text`; verify semantic rendered content/links without stripping away substantive text.

### Minimal meaningful validation plan

1. Run `npm --prefix frontend run typecheck` and `npm --prefix frontend run build`. No backend suite needed for a purely presentational change unless an API/hook contract is intentionally changed.
2. Adapt and run the existing full `workbench_browser.py` fixture suite in same-origin and separate-API-origin modes. Preserve settings conflict/failure/delayed-save races, exact decision retry/reload, stale snapshot rejection, no-consent SSE/mode/resume behavior, PDF invalidation/final-history separation and explicit legacy clone.
3. Add only missing migration-sensitive cases: CSV upload then creation retry without duplicate upload; cancel dismiss/confirm; disabled/busy composite controls; modal/Select keyboard focus and Escape; Tabs keyboard navigation; sidebar collapse and mobile navigation. Current fixture has no upload/pause/cancel routes, so these need explicit intercepted fixtures rather than live research mutations.
4. Add one rich long-report fixture (headings/lists/table/code/link/raw-HTML attempt) for semantic Markdown rendering, content preservation and local overflow. Verify 1440×900, 1280×720 and 390×844; scroll long regions and switch to short views, measure footer/header/viewport bounds, and inspect screenshots. Retain removal checks for forbidden slogans and >=14px visible control/body text, adapted for new DOM.
5. Update/run read-only live browser smoke against existing tasks. Keep the route guard that rejects non-GET/HEAD/OPTIONS API requests (`live_readonly_browser.py:29`), verify existing stage content/download hashes and screenshot desktop/mobile. Record pending approval/settings/usage before and after to confirm inspection did not alter research; do not approve/resume to manufacture completed-PDF evidence.

### Related specs and external references

- `.trellis/spec/frontend/workbench-contracts.md` is authoritative; generic frontend component/state/quality guides are still placeholders.
- `.trellis/spec/backend/task-settings.md` owns settings versions, pending-gate survival, budgets and model wait limits.
- `.trellis/spec/backend/workflow-v2.md` owns exact decisions and publication state; `.trellis/spec/guides/cross-layer-thinking-guide.md` covers transport contracts.
- Declared current dependencies: React `^18.3.1`, Vite `^6.0.1`, TypeScript `^5.7.2`, react-markdown `^9.0.1`, remark-gfm `^4.0.0` (`frontend/package.json`). Tailwind/shadcn/Radix are not installed in this inspected package file.
- Component references for implementation: https://ui.shadcn.com/docs/components/sidebar ; https://www.radix-ui.com/primitives/docs/components/dialog ; https://www.radix-ui.com/primitives/docs/components/select ; https://www.radix-ui.com/primitives/docs/components/tabs . Upstream source/version selection is researched by the main session; no duplicate external fetching was performed here.

## Caveats / Not Found

- Planning inspection only: no product changes, dependency installs, browser execution, service restart, live state changes or Git operations were performed.
- Existing browser fixtures prove client behavior, not actual model/scientific success. Do not advertise the real pending Huber task as newly executed by this redesign.
- Existing read-only live scripts need selector maintenance before reuse; their present existence is not evidence they pass the new UI.
- Approval instructions typed but not submitted are component-local today (`ApprovalPanel.tsx:30`); durable storage covers the exact pending submitted decision. Do not accidentally promise broader unsent-feedback persistence without implementing/testing it.
