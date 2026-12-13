# ResearchPilot shadcn workbench

## Goal
Rebuild the existing research application's frontend using official shadcn/ui Blocks and components, giving the task workbench a coherent, restrained interface with clear controls and readable research results.

## Background and confirmed intent
The user explicitly requested https://ui.shadcn.com/blocks after seeing the current custom React interface. On 2026-10-19 they approved creating this Trellis task and entering planning. The proposed starting point is the official sidebar-07 block. The user approved the final plan on 2026-10-19 with “确认”.

Earlier user requirements remain applicable: normal tabs and useful controls; no promotional slogans, decorative small text, badges, static capability labels or avatar branding. Existing task modes, selected review boundaries and budget controls remain required. A selected automatic review boundary is still a real human approval, and must be understandable in the interface.

Current frontend is React18 + TypeScript + Vite6 with lucide-react, react-markdown and custom CSS. It has a task list, seven task tabs, native creation/navigation dialogs, a 23-stage catalog, durable settings drafts and persisted submitted decisions for ambiguous retries. Unsubmitted review feedback is component-local. At planning, the Huber task waited at hypothesis_gen after a successful timeout repair. At implementation baseline it had independently progressed to failed code_generation (42 calls, 493375 tokens, settings_version 1, no pending approval). UI validation must preserve the current live state and never approve or resume real research automatically.

## Requirements
- R1: Use actual official shadcn sidebar and UI component source, integrated into this Vite application; rebuild the shell and relevant pages rather than merely changing colors on existing HTML.
- R2: Provide a compact sidebar with ResearchPilot, task navigation, new-task access and connection state; support desktop collapse and a mobile drawer.
- R3: Provide an ordinary task list with search and status filters. Preserve creation fields, dataset upload and all settings.
- R4: Task details retain 流程 / 文献 / 实验 / 论文 / 文件 / 记录 / 设置 tabs. Flow pairs grouped stages with a readable report, with visible review actions and a clear pending-review state.
- R5: Rebuild creation, mode, review-stage, four limit fields, confirmation/revision controls and errors with consistent shadcn components. Preserve settings drafts, conflict handling, pending decision retries and precise API semantics.
- R6: Rework report, source, experiment, PDF and file views to fit the same visual system. Preserve full scientific content, document links, publication distinctions and historical results; render supported Markdown as content rather than exposed formatting markers.
- R7: Use neutral light surfaces, restrained accents, normal-size Chinese labels and readable spacing. Omit demo accounts, fake metrics, promotional charts, oversized headings, slogans and decorative helper copy.
- R8: Keep sidebar/footer and headers stable with independent content scrolling, keyboard navigation, accessible labels, modal focus/escape behavior and no full-page overflow at desktop/mobile sizes.

## Acceptance criteria
- AC1 (R1,R2,R7): A source review identifies official shadcn Sidebar and actual reusable primitives; the rebuilt UI has a coherent visual treatment with no sample/demo content. A human can access real tasks in expanded, collapsed and mobile navigation.
- AC2 (R3,R5): Task creation/upload, mode changes, review selection and all four limits retain their public contract. Existing browser scenarios for validation, saved values, conflicts and navigation-draft preservation pass.
- AC3 (R4,R5): Automatic mode with a selected boundary clearly displays its pending review; switching mode or tab never sends approval. Approval/revision retry after ambiguous failure still sends the identical decision key and body.
- AC4 (R4,R6): All seven tabs work for current and historical tasks. Current PDFs/deliverables, stale artifacts, downloads and long reports remain accessible. Markdown is safe and does not execute arbitrary HTML.
- AC5 (R8): 1440x900,1280x720 and390x844 browser checks pass; long/short tab transitions, long titles, loading and errors cannot move the shell footer out of view or overflow the viewport. Keyboard dialog and tab interactions work.
- AC6 (all): Frontend typecheck/build, focused behavioral browser regression and read-only checks against the real API pass. Only frontend service changes are needed; live API process/task settings/usage and pending review remain unchanged.

## Out of scope
Backend APIs, workflow/state semantics, scientific prompts/models, research execution, new analytics dashboards, authentication/team management, dark-mode product features, React/Next migration and new paid model runs. No automatic approval of existing research.

## Approval status
Product requirements are resolved. The final planning summary was presented and explicitly approved by the user on 2026-10-19. Implementation, validation and frontend-only rollout are authorized.
