# shadcn workbench design

## Boundary and architecture
Frontend presentation migration inside existing React18/Vite app. The UI layer changes from custom controls/global CSS to official shadcn/Radix primitives and Tailwind4. Existing REST/SSE clients, DTOs, version checks, settings draft lifecycle and exact approval protocol remain the data layer. No backend or database migration.

Use one task: shell, component theme and all major views are a coupled visual migration, with one browser acceptance and frontend rollout. Separate workers can own shell/form/result boundaries after the shared primitives are ready; no independently deployable child task is needed.

## Design decisions
- Official sidebar-07 composition with border-separated muted sidebar and white main area; neutral foreground/primary, restrained blue links and semantic state colors.
- Compact ResearchPilot text branding, task navigation, New task action and pinned connection status. Expanded task names truncate visually with accessible full titles; collapsed rail retains task access via icons/tooltips and the normal task list. Mobile uses the official Sheet pattern.
- Typography: 16px root so Tailwind text-sm computes to14px; ordinary14–16px controls/body, restrained20–24px page headings; no12px promotional/help labels. Review copied block labels against this scale. Useful error/status/report content remains full size. System CJK font stack, no external font dependency.
- Home: page title plus New task, search/status toolbar and a bordered task table. Empty/loading/error states are simple, actionable and honest.
- Task: compact breadcrumb/title/action header, plain usage line, seven real Tabs. Status labels use 待审核 consistently for pending approval, with a functional 审核节点 control linking to settings when auto review configuration needs inspection. Do not add explanatory badges or banners duplicating existing state.
- Flow desktop: grouped stage navigation approximately240px wide; report occupies remaining area. Long content scrolls internally. Mobile stage choice becomes a compact select/drawer rather than pushing a23-stage list above the report.
- Review: keep approval/revision operations easy to reach with a report heading/action area; feedback opens/expands an ordinary form. Explicit button click remains necessary, and retry uses the saved exact decision. Do not move approval into mode selection.
- Settings: ordinary sections for mode, selected review stages and four limits. Model wait remains default15minutes,1–30minutes accepted as integer seconds; CPU and model wait are separate fields. Errors/conflicts retain edits.
- Creation: shadcn Dialog with scrollable body and visible action footer. User topic, language/model/dataset/upload and settings remain available. Opening/closing must restore focus correctly and respect an in-flight submit. Reuse a successful CSV upload when creation fails and is retried.
- Cancellation: replace window.confirm with shadcn AlertDialog. Dismissal performs no mutation; explicit confirmation sends exactly one cancellation request, with a busy guard.
- Sources/experiments/files/history: tables and clear sections using the same controls. Paper retains current PDF preview and download/source affordances. Long tables/code scroll locally; stale/history and final/current remain distinct.
- Report text: use the existing ReactMarkdown+remark-gfm stack in a scoped shared renderer for report fragments. Preserve every server-provided string; render supported Markdown safely without raw HTML. Do not invent missing sections or claim full-source completeness beyond server DTOs. Math rendering is deferred unless already supported; this task does not rewrite scientific text.

## Source integration
See research/shadcn-sources.md. Add components.json, @ alias in TypeScript/Vite, Tailwind plugin and semantic theme tokens. Copy official forwardRef-compatible new-york sources under src/components/ui and adapt imports/theme classes to this Vite project. Retain MIT attribution and document source/adaptation in docs/frontend-ui.md or an adjacent provenance file. Resolve/lock dependencies in package-lock.json. Keep React18 and Vite6.

Planned primitives: Sidebar/Sheet/Tooltip, Button, Tabs, Dialog/AlertDialog, Input, Textarea, Label, Select, Checkbox/RadioGroup, Table, Separator, DropdownMenu, Skeleton and only needed supporting primitives. Avoid unused full-dashboard dependencies.

## State and interaction contracts
- Query parameter ?run=<id>, public origin resolution, SSE cursor lifecycle and monotonic snapshot acceptance remain authoritative.
- Tabs are controlled by existing local selection; preserve settings draft across switching/unmounting. Primitive changes cannot emit saves or mode changes just because an option renders.
- API mutations still execute once from explicit actions with busy locks; form buttons need correct type. Radix checkbox/select values need explicit mapping and accessible labels; do not depend on native select_option or label-wrapping behavior.
- Keyboard tabs/arrows, Escape, focus trapping/return and disabled controls must be verified in a real browser. Overlay dialogs/drawers have one defined stacking order.
- Existing pending approvals remain exact tokens; no automatic consent on reconnect, mode change, removing a review node or switching tabs.
- Submitted ambiguous review commands retain durable exact-body retry. Unsubmitted feedback is currently component-local; do not promise persistence across unmount/navigation as part of this presentation migration.

## Layout and CSS migration
Use100dvh shell, min-h-0/min-w-0 containment, non-growing header and independently scrolling sidebars/main panels. Official demo min-height100vh placeholders are removed. Replace unlayered global control styles and collision-prone color variables; keep scoped scientific content styles. No leftover native dialog showModal effects on portaled Radix dialogs.

## Files / ownership outline
- Foundations/shell: frontend/package*.json, components.json, tsconfig.json, vite.config.ts, src/components/ui/, src/lib/utils.ts, mobile hook, styles.css, App.tsx, app-sidebar/task-list components.
- Task/forms: RunPage.tsx, SettingsFields.tsx, NewTaskDialog.tsx, ApprovalPanel.tsx; only minimal hook modifications if required for preserved behavior.
- Results: ResearchViews.tsx, Deliverables.tsx, StageReport.tsx, shared Markdown styling/rendering.
- Checks/docs: frontend/tests/workbench_browser.py, live_readonly_browser.py and live_delivery_browser.py (the live scripts contain stale labels/selectors), frontend specs, docs, task research. Avoid gratuitous parser/data-layer refactors.

## Compatibility, risks and rollout
Primary risks are global-CSS override, React18 ref/focus compatibility, custom-control browser-test assumptions and scroll containment. Address these with source choice, scoped CSS and behavioral browser assertions. Existing settings drafts and historical workflows need regression coverage.

Production frontend runs Vite directly from this checkout. Implement in an isolated checkout/worktree with its own frontend node_modules and preview port, so half-migrated files do not hot-reload into the public page. Preserve the live database and provider environment; tests use intercepted API fixtures or a disposable backend. After validation, bring the reviewed frontend changes into the serving checkout and restart only researchpilot-frontend.service. Capture API PID and run/usage/approval state before/after; do not restart API or approve/resume research. Rollback is restoring prior frontend commit and restarting only frontend.
