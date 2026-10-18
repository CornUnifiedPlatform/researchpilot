# 任务控制与界面设计

Status: approved by the user after final review on 2026-10-18.

## 1. UI direction and framework choice

The existing app already uses React. Changing React to Vue or a different application framework would not remove its visual conventions. Retain React/TypeScript/Vite, rewrite the app shell, information architecture, components and CSS, and use Radix Primitives only where they improve accessible dialogs/menus/tabs. Keep native labeled inputs for simple controls.

Reference material inspected on 2026-10-18:

- https://github.com/features/issues — task-oriented lists, navigation, filtering, and detail views.
- https://www.radix-ui.com/primitives — unstyled accessible interaction components without an imposed visual theme.
- https://ant.design/components/overview/ — mature table/form/navigation components, considered as an alternative. Adopting a complete enterprise visual system is unnecessary for this small app and adds more theme overrides.

Use a restrained white/light-gray application, dark text, fine neutral dividers, blue selected states, 14–16px controls/body text, 22–26px page titles, and modest 4–6px corner radii. Avoid hero sections, gradients, oversized whitespace, cards around every block, ornamental status capsules, branding footnotes, and redundant descriptions. Do not install a pre-styled dashboard template.

### Application structure

```text
┌────────────────┬────────────────────────────────────────────────┐
│ ResearchPilot  │ 任务                              新建任务      │
│                ├────────────────────────────────────────────────┤
│ 任务           │ 搜索任务                         状态：全部     │
│                ├───────────────────┬──────────┬─────────┬───────┤
│ [任务名称]     │ 名称              │ 状态     │ 阶段    │ 更新  │
│ [任务名称]     │ …                 │ …        │ …       │ …     │
│                │                                                │
│                │                                                │
│ 已连接         │                                                │
└────────────────┴────────────────────────────────────────────────┘

┌────────────────┬────────────────────────────────────────────────┐
│ ResearchPilot  │ 任务 / [课题名称]          自动 ▾    暂停       │
│                ├────────────────────────────────────────────────┤
│ 任务           │ 流程  文献  实验  论文  文件  记录  设置        │
│                ├──────────────────┬─────────────────────────────┤
│ [任务名称]     │ 阶段列表         │ 当前阶段报告                │
│ [任务名称]     │ 1 研究主题       │                             │
│                │ 2 问题分解       │                             │
│                │ …                │                             │
│                │                  │ 修改意见                    │
│ 已连接         │                  │ 提交修改      批准并继续    │
└────────────────┴──────────────────┴─────────────────────────────┘
```

Actual report content, measured usage and filenames remain normal readable data. Remove old static helper paragraphs instead of moving them into a smaller corner. Errors and exceptional action consequences are shown when relevant as normal text.

New task dialog: topic, dataset/upload, language/model, mode, selected review stages, three budgets, cancel/create. Group related fields with ordinary headings. The settings tab reuses the same control fields and has an explicit Save action. The task header offers quick mode switching; selectable review nodes and limits remain directly available in Settings. A normal usage table/row shows calls, tokens and CPU usage against limits. No controls with no implemented action.

### Layout contract

- `html/body/#root` form the height chain; the app shell uses `height:100dvh` and a desktop two-column grid. Set `min-height:0` and `min-width:0` on intermediate flex/grid children.
- Sidebar uses fixed header/footer rows and a scrollable middle list. Main uses fixed header/tab rows and one scrollable content area. Reports may scroll inside the workflow split view if their parent has a definite height.
- Loading, empty, error and populated states use the same shell geometry. Status changes do not append height to the application outer container.
- On narrow screens, use a keyboard-accessible navigation drawer, wrapping tools and vertically stacked workflow content. Tables/code may scroll locally; the viewport must not overflow horizontally.
- Focus visibility, accessible labels, dialog Escape/focus return, keyboard tabs and reduced-motion support are part of the design.

## 2. Public API and persisted settings

Keep existing routes. Add `PATCH /api/runs/{id}/settings` returning `RunSnapshot`.

Proposed request:

```json
{
  "expected_settings_version": 0,
  "mode": "auto",
  "review_stages": ["experiment_design", "paper_draft"],
  "budgets": {"max_calls": 128, "max_tokens": 800000, "cpu_seconds": 3600}
}
```

`expected_settings_version` is required on this route. Other fields are optional patches, with at least one meaningful field required; budgets may contain one or more of the three limits. The UI can save all settings together or submit a mode-only patch. Do not reuse `state_version` as the edit token because ordinary progress/usage updates would cause unnecessary edit conflicts. Return typed 409 on concurrent settings edits, 422 on invalid values, and the existing typed error envelope.

Add `review_stages: string[]` (default empty) and `settings_version: int` (default zero) to snapshots, and optional `review_stages` to `RunCreate`. Stage keys must come from the versioned catalog; reject duplicates/unknown keys or canonicalize explicitly and consistently before storage. Store them canonically in workflow order. Keep public `guided` creation alias compatibility; new settings accept only auto/manual. Add public numeric limit metadata if needed to avoid divergent UI/backend ranges.

Store review stages and settings version using additive SQLite fields (`review_stages_json` default `[]`, `settings_version` default 0) through the existing migration mechanism. Changes to mode, review stages and budgets are one immediate transaction that increments settings/state version, writes an audit event with old/new values, and preserves run usage, revision, outputs and pending approvals. A no-op patch may return the current snapshot without emitting a new event.

Settings changes are valid for v2 queued, running, pausing, paused, waiting and failed runs. Reject mutations for completed/cancelled v2 and legacy runs on the new endpoint. Existing legacy token-budget route keeps its established contract for older clients, but any successful mutation also increments settings version so concurrent new clients detect it. The refactored client uses the new settings endpoint consistently, including recovery controls.

Existing runs migrate to an empty review-stage list, so auto behavior remains continuous until the user opts in. Cloning v2 copies its review stages and limits into a fresh settings version; legacy clone begins with empty review stages. Update API docs and shared types together.

## 3. Stage-boundary semantics

Read the latest persisted mode/review list inside the stage-completion transaction. Require a gate if `mode == manual` or the completed stage is selected for review. Continue to store immutable execution/report/revision/candidate identity and release the worker while waiting.

Settings and stage completion serialize through SQLite. If settings commit before the boundary, that stage uses the new settings. If stage completion commits first, the next unfinished boundary uses the new settings; do not retroactively fabricate an approval for completed work. The returned snapshot shows the effective state.

An existing pending gate remains authoritative even if mode switches to auto or the stage is deselected. Only the explicit existing approve/revise commands can resolve it. Ensure `_advance_tx` and final publication promotion consult the exact saved gate/result rather than inferring approval from the current mode. Preserve all idempotency, late-result fencing, loop invalidation and final-publication checks.

Review stage selections are persistent rules for future executions, not single-use breakpoints. Revisions and automatic repair loops reaching a selected stage create a new gate for the new report. Selecting a previously completed stage affects a future re-execution only. Manual mode retains the saved list for switching back to auto.

## 4. Budget semantics

- Keep existing ranges: calls 4–1,024, tokens 1,000–10,000,000, CPU 30–28,800 seconds. Use strict finite integers at the API boundary; use step 1 for integer fields. Display CPU in minutes with a conversion that preserves integer seconds and the existing 30-second minimum.
- Running/pausing changes may keep or raise each limit but cannot lower it. Pending cancellation rejects edits. Queued/paused/waiting/failed tasks may lower limits only when at least consumed usage and outstanding reservations remain covered.
- Read consumed calls, tokens, CPU and unresolved model token reservations inside the same transaction. Budget updates never reset usage or reservations. Do not treat an unknown response usage as zero.
- Existing model reservation code reads persisted budgets atomically. Runtime CPU allocation reads current remaining time before each new isolated operation. Raising a limit does not extend the timeout already allocated to a running subprocess; the next operation receives the new remaining ceiling.
- Failed/paused tasks stay in their state after saving limits; explicit resume or revision controls determine continuation. Saving must not enqueue a worker by itself.
- Resource lowering must reject still-active execution/lease states even if a stale status suggests it is stopped. Tests should establish the actual worker/ledger invariant before relying on status alone.

## 5. Frontend state and components

Split `App.tsx` into shell/navigation, task list, new-task dialog, task detail/tabs, workflow report, usage and shared settings controls. Keep `api/client.ts` as the sole URL/error/SSE boundary and `useResearchRun` as the authoritative server-snapshot owner. Continue query-based run navigation.

Use local form drafts keyed by run id, dirty tracking and the settings version observed when editing begins. SSE updates may refresh usage/status without resetting drafts. Preserve drafts after validation/conflict errors, refresh the authoritative snapshot, and require an explicit retry after resolving a conflict. Disable repeated submissions while saving. Apply responses through the existing monotonic state-version guard.

Render stage review checkboxes from `/api/workflow`, using titles without duplicative descriptions. A visible pending approval is a focused review panel with the report and approve/revise controls. Preserve stable decision retry identity across transport failure/reload. Keep historical files, final delivery, PDF selection and stale artifacts semantically distinct even as their styling changes.

## 6. Validation and rollout

Backend tests cover stage boundaries, mode/review changes during and after completion, pending-gate preservation, settings concurrency, migration/restart, reservations and live budget enforcement. Browser tests cover settings creation/editing/conflict, preserving drafts through SSE, review interaction, navigation, focus and layout at desktop/mobile widths.

Validate first against a disposable database and independent frontend/backend ports. The inspected study changed from running to failed during planning; inspect its latest state before rollout. Build/test frontend independently. Apply the API migration and restart only once any live study naturally stops or reaches a safely requested pause. Preserve pending gates and require deliberate continuation after restart. Back up the database before migration; rollback application code rather than deleting study records.

No scientific core redesign or complete paid model study is required for this change. Keep test-fixture evidence distinct from real API compatibility checks. Product visual review uses actual browser screenshots, not only the successful build.
