# Validation record — shadcn workbench

## Authorization and environment
- User approved final implementation plan on 2026-10-19 (确认).
- Product implementation is isolated in `/tmp/researchpilot-shadcn-workbench`, branch `feat/shadcn-workbench`, based on `5065f8e`.
- Serving checkout remains `/root/program/huaweicompetition/1300000328` until validation passes.
- Baseline service PIDs: API 720889; frontend 4047631. Both active.
- Live snapshots captured read-only in `/tmp/researchpilot-shadcn-live-before.json`.
- At this baseline all five tasks were stopped. Huber `22c963d8e2ff4a06953a1298b26df3fd` was failed at `code_generation` with `token_budget_exhausted`, 42 calls, 493375 tokens, 0 CPU, settings_version 1, no pending gate. This pre-existing state supersedes the planning snapshot; this UI task must not restart or approve it.

## Results
- Official source primitives and Sidebar-07 composition implemented; source digests and MIT attribution are documented in `docs/frontend-ui.md` and `frontend/SHADCN-LICENSE.md`.
- Integrated frontend TypeScript and production build passed. Vite emits its standard warning for the 581.90 kB entry bundle (180.58 kB gzip); no build error.
- Main read-only sweep: all five actual tasks × seven tabs (35 checks), plus Huber mobile tabs, no page overflow or browser errors. No API mutation requests. Screenshots/evidence: `/tmp/researchpilot-shadcn-visual/`.
- Actual literature smoke: six saved Huber reports, exact artifact SHA-256 match, zero mutations/browser errors. Evidence: `/tmp/researchpilot-shadcn-browser/live/evidence.json`.
- Actual comprehensive delivery inspection: exit 0, result `pending` because research itself has no final completed delivery. Inspected catalog/stage reports/history/mobile pass; incomplete science is not claimed as UI-generated success. Evidence: `/tmp/researchpilot-shadcn-browser/live-delivery/evidence.json`.
- Browser migration fixed Dialog name linkage, preserved `>=2` check text as plain text, semantic status selector alignment, and mobile Sheet tooltip Escape/focus behavior.
- Added explicit dev dependency `markdown-it-py` for report-content test comparison; uv lock resolved without application dependency changes.
- Independent review additionally fixed mobile Sheet→creation dialog focus fallback, waiting-stage selector, collapsed orphan brand text, tab focus transition trails and paper-specific missing-PDF wording. Targeted reviewer browser evidence has zero API mutations.
- Full suite identified an actual rapid nested Select Escape race: a parent Dialog could receive Escape before Radix's layer ordering reflected the child. Fixed by explicit controlled child-open handling in NewTaskDialog. A focused alternating dataset/language probe passed 20/20 cycles (child-only Escape and trigger focus, then parent Escape and opener focus). Both full same/separate-origin suites passed on the frozen product tree.
- Browser fixture setup was corrected to seed legacy session drafts before app mount and only in the top window, avoiding clean-draft effects and PDF iframe storage errors. Contract assertions are retained.
- Final full browser suites: PASS in same-origin mode (`5174`) and separate API-origin mode (`5175`→`8765`), 32 scenario groups each, zero browser errors. Evidence JSON and screenshots in `/tmp/researchpilot-shadcn-browser/{same-origin,separate-origin}/`.
- Browser test Python compilation and Ruff excluding the suite's existing long-line style (E501): pass. `git diff --check`: pass.
- Read-only pre-deployment state comparison: all five tasks unchanged from baseline (status/stage/state/settings versions, usage, budgets, review nodes, approvals and revision).
- Deployed implementation commit `fad4c9f` to the serving checkout on `feat/shadcn-workbench`. Restarted only the frontend (PID 4047631→1307788); API PID remains720889.
- Local/public `/`, `/api/health` and `/api/workflow` all returned200. Repeated full public read-only sweep:5tasks×7tabs plus mobile, zero browser errors/mutations/viewport overflow.
- Post-deployment comparison confirms all5research tasks preserve their exact status/stage/state/settings versions, budgets, usage, review selection, approval and revision.
- Public URL: https://researchpilot.us-sanjose2.xsms.eu.org . Evidence: `research/deployment.json`, public browser screenshots `/tmp/researchpilot-shadcn-visual/`.
- No backend/API/hook source changed, no new model call or research execution was triggered. Full scientific completion/PDF acceptance is outside this UI task; the pre-existing Huber failure remains unchanged.
