# Frontend implementation and focused evidence

Implemented by the frontend owner on 2026-10-18. Product changes are confined to
`frontend/**`; this report was requested by the coordinator. No commit was made.

## Result and ownership

- `src/api/types.ts` matches the frozen backend DTOs. Stage identities, phases and
  ordering come from the backend catalog/snapshot rather than an eight-stage
  frontend registry.
- `src/api/client.ts` adds catalog, exact approve/revise, explicit clone and
  no-body resume. `resolveApiUrl` owns the public `VITE_API_ORIGIN` for REST, SSE,
  artifact downloads and inline PDF URLs. Model secrets never enter this config.
- `src/hooks/useResearchRun.ts` rejects late other-generation/stale-state-version
  snapshots, retains stable SSE subscriptions, reconnects with the observed event
  cursor, coalesces snapshot refreshes and never synthesizes a stage transition.
- `src/components/ApprovalPanel.tsx` renders the saved report and exact pending
  gate, with separate approve/revise. Uncertain network/server failures retain
  the full request and idempotency key in memory and session storage for an
  explicit exact retry, including after reload. Conflicts refresh the latest
  report. Pause/resume/reconnect cannot act as approval.
- `src/components/StageReport.tsx` shares complete findings, changes, limitations,
  checks and report-selected output links across review/stage/experiment views.
- `src/components/Deliverables.tsx` uses only the backend publication projection.
  PDF is the reading/download default; candidates remain visibly drafts. Final
  export is disabled until ready. Source/code/data groups remain compact and
  separate from process/history. Native iframe defaults to width fitting, with
  direct open/download controls when an embedded viewer is unavailable.
- `src/App.tsx` now offers explicit auto/manual modes, defaults dataset to `auto`,
  displays configurable CPU/model limits, groups all 23 steps into the backend's
  eight phases, and makes current phases expandable. Completed runs with a PDF
  open on the paper tab. General generated-experiment reports replace the fixed
  classification view for new runs; legacy readers remain available. Legacy
  continuation uses a clearly labeled, explicit clone action.
- `src/styles.css` preserves the existing visual foundation while styling report,
  approval, PDF, final/history and responsive group controls.
- `frontend/README.md` documents deployment, boundaries and the browser regression.

## Checks completed

1. `npm --prefix frontend run typecheck`: passed.
2. `npm --prefix frontend run build`: passed. Vite 6.4.4, 1,838 modules, final
   `index-COj2DXwR.js` 393.90 kB / 121.22 kB gzip; CSS 60.68 kB / 13.88 kB gzip.
3. `git diff --check -- frontend`: passed.
4. Real Chromium browser contract test (API fixtures validated against actual
   Pydantic schemas and the actual backend catalog): passed in same-origin and
   separate-origin configurations. See commands below.

The browser test covers:

- New manual study sends `dataset=auto`, `mode=manual`, configured budgets.
- Eight backend phase groups and all 23 stage controls are present.
- SSE reconnect carries the cursor and triggers no approval/continuation command.
- Failed revise command survives a page reload and retries the identical body and
  idempotency key; the resulting revision requires a new approval.
- An old snapshot deliberately held during an approval cannot restore the old
  gate after the command returns a newer state version.
- No-body resume restores a paused pending gate without approving it.
- Final paper uses exactly the backend-selected PDF and inline URL. Historical
  and process files are absent from final groups and accessible from history.
- Drafts cannot export a final package; clearing the publication selection removes
  the PDF immediately even though old artifact records remain.
- Final-stage approval is explicitly labeled as final paper delivery.
- 390 px mobile viewport has no page-wide horizontal overflow.
- Legacy records show eight old stages; explicit clone starts the new catalog.
- No uncaught browser JavaScript errors occurred.
- Separate-origin checks assert that every REST/SSE/artifact request targets the
  configured backend origin, with fixture CORS responses.

## Exact browser commands

The installed Chromium binary was used because this environment's newest Python
Playwright expected a browser revision not installed locally. Browser launch and
local listening required normal sandbox escalation; automatic review allowed
both. No external messages or research/model calls were made by these tests.

Same-origin Vite process:

```bash
npm --prefix frontend run dev -- --port 5174 --strictPort
PLAYWRIGHT_CHROMIUM_EXECUTABLE=/root/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome \
  .venv/bin/python frontend/tests/workbench_browser.py
```

Separate-origin Vite process and browser test:

```bash
VITE_API_ORIGIN=http://127.0.0.1:8765 npm --prefix frontend run dev -- --port 5175 --strictPort
FRONTEND_TEST_ORIGIN=http://127.0.0.1:5175 \
FRONTEND_TEST_API_ORIGIN=http://127.0.0.1:8765 \
FRONTEND_SCREENSHOTS=/tmp/researchpilot-frontend-cross-origin \
PLAYWRIGHT_CHROMIUM_EXECUTABLE=/root/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome \
  .venv/bin/python frontend/tests/workbench_browser.py
```

Screenshots (fixtures are explicitly labeled in the displayed research topic and
report):

- `/tmp/researchpilot-frontend-browser/manual-desktop.png`
- `/tmp/researchpilot-frontend-browser/manual-mobile.png`
- `/tmp/researchpilot-frontend-browser/paper-desktop.png`
- Equivalent files under `/tmp/researchpilot-frontend-cross-origin/`.

## Evidence limits and remaining integrated acceptance

These are browser/API **contract fixtures**, not real generated research results,
transaction tests, source/citation verification or scientific-quality evidence.
The PDF served by the fixture is the existing historical sample. Screenshots
verify the browser reading surface, not the new paper's quality. The real API is
being integrated by the coordinator on port 8877 with isolated validation state;
real creation/approval/restart and the newly generated PDF/download/package still
need the coordinated full acceptance run. No frontend worker changed the running
production service or claimed that scientific/publication requirements passed.

## Integration review P2 follow-up (2026-10-18)

The review correctly found the source tab still consuming the legacy
`sources` projection. The experiment tab already used reports, but its phase
filter still named the initial `experiment` phase after the authoritative catalog
split it into `experiment_design` and `experiment_execution`. Thus reports from
experimental work before analysis could be hidden as well.

Changes:

- `SourcesPanel` uses backend reports/artifact IDs from `literature` and
  `hypothesis` phases for v2, retaining source cards only for legacy records.
- Shared `WorkflowReportsPanel` renders complete saved reports, checks and files,
  and truthful running/failed states when a stage has not registered a report.
  The experiment tab now includes experiment design, execution and analysis.
  The new source tab does not show a misleading count from legacy `sources=[]`.
- Backend owner added `StageSnapshot.feedback_restart`. Frontend consumes this
  optional field to explain the server-selected restart stage before a decision.
  Final-document feedback now says it returns to paper revision, recompiles and
  revalidates with renewed manual approvals. After revise, the notification uses
  the returned `current_stage`, not a locally assumed stage. The general
  intervention form also shows the mapped restart destination when it differs.
- Regression fixtures explicitly leave `sources=[]`, `plan=null` and
  `experiments=null` while providing literature/experiment reports and files;
  both tabs must display them. A final-stage revise must return to the server's
  paper-revision gate and use its title in the notification.

Follow-up checks:

- `npm --prefix frontend run typecheck`: passed.
- `npm --prefix frontend run build`: passed; latest build
  `index-K9XSmSNl.js` 395.57 kB / 121.80 kB gzip, CSS unchanged.
- `git diff --check -- frontend`: passed.
- Same Chromium fixture command above: passed, including new report-only source
  and experiment tabs and final-feedback routing regression.

Actual read-only browser integration also passed against the coordinator's real
API on port 8877, using a temporary Vite proxy:

```bash
RESEARCHPILOT_API_ORIGIN=http://127.0.0.1:8877 npm --prefix frontend run dev -- --port 5174 --strictPort
PLAYWRIGHT_CHROMIUM_EXECUTABLE=/root/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome \
  .venv/bin/python frontend/tests/live_readonly_browser.py
```

The API returned real auto run `fbb39ebec8d44a9e81c71dcb014b1aa3` and manual run
`dd680f2259124ab2a28f8aa56b8f50d1`, both with empty legacy source arrays but saved
search-strategy, collection and screening reports. Each source tab displayed all
three actual reports and every report-selected file link. Sample downloads
matched their registered SHA-256 hashes. Both 1,440 px desktop and 390 px mobile
views passed; no JavaScript errors or API mutation requests occurred. The test
actively blocks browser mutation methods.

Evidence: `/tmp/researchpilot-frontend-live-readonly/evidence.json`, with
`auto-literature-desktop.png`, `auto-literature-mobile.png`,
`manual-literature-desktop.png`, and `manual-literature-mobile.png` alongside it.
The first attempt used an accessibility locator against a collapsed report; the
script now explicitly opens each report before inspecting its visible links.
This was a test-navigation correction, not a missing artifact or UI data failure.

Both actual studies were stopped at `literature_screen` during the first observation
and had no completed experiment/new PDF. During the final screenshot pass, the
coordinator independently resumed them: the saved latest evidence records the
automatic run queued with three reports (state version 75), and the manual run
running with two retained reports (state version 140) while screening re-executed.
The read-only browser check also passed through this live transition. This validates the actual source/report UI
boundary only. Experiment and final-feedback paths were verified with explicit
fixtures; real completed experiment/PDF acceptance remains outstanding under the
coordinator's full validation run. Backend `feedback_restart` becomes visible to
running services after their coordinated restart; frontend handles an absent
field with noncommittal wording rather than inventing routing.

## Prepared complete read-only acceptance; frozen-2 runs paused

Added `frontend/tests/live_delivery_browser.py` and documented it in the frontend
README. No product frontend code was changed in this follow-up. The script takes
an explicit run ID, frontend origin and evidence directory; it has no workflow
polling loop and blocks all API mutation requests. `--require-complete` exits 2
when any required observation is still pending, rather than reporting partial
UI progress as full acceptance.

The prepared checks cover all 23 saved stage reports and report-selected file
links; literature/experiment report panels; an actual registered experimental
selection receipt with finite measured values and matching execution identity;
backend-selected final files versus process/history; actual PDF inline headers,
browser download and registered checksum; clean ZIP root paths, manifest file
hashes, selected-candidate identity and matching PDF; browser-versus-API export
hash; 390 px layouts. This is browser/download consistency evidence, not a claim
of independent scientific correctness, reproduced measurements, or full visual
paper quality. Final PDF visual review remains a separate explicit step.

Checks of the new script: Python compilation passed; Ruff check/format passed.
No unchanged product build or earlier fixture suite was repeated.

One already-started read-only initial inspection ran for each frozen-2 study:

- Auto `50d2ff0f7b83466d976c4ba4ad1a2be7`, API 8878 via temporary Vite 5176:
  `.tmp/redesign-validation/product-frozen-2/auto/browser-initial/evidence.json`.
- Manual `4a549f7b584c4154ab329b96f650444d`, API 8877 via temporary Vite 5177:
  `.tmp/redesign-validation/product-frozen-2/manual/browser-initial/evidence.json`.

Both results are **pending**. Catalog, currently saved process files and inspected
mobile layouts passed; auto had some literature reports. Neither run provided
all 23 reports, actual completed experimental measurements, a final PDF or clean
final export during this observation. Those items are explicitly pending in the
evidence. No JavaScript failures or research mutation requests were recorded.

The coordinator then instructed this worker to stop new real acceptance because
review found an experiment evidence-binding defect and paused both studies.
The worker collected only the already-started browser processes' final output,
performed no further study polling or commands, and stopped the temporary Vite
processes. Await a newly frozen run before final acceptance; these old initial
observations must not be used as final research/PDF evidence.
