# ResearchPilot frontend

React/Vite is a replaceable client of the backend REST/SSE API. The backend owns
workflow definitions, report/approval state, revision invalidation, and current
publication selection. The client renders these projections without choosing a
paper by filename or marking research stages complete locally.

## Running and API origin

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

By default all requests use the page origin. The Vite development proxy forwards
`/api` to `RESEARCHPILOT_API_ORIGIN` (default `http://127.0.0.1:8000`). For a separate
production frontend, set the public build variable `VITE_API_ORIGIN` to the HTTP(S)
backend origin, for example `https://research-api.example.org`. Configure the
backend's CORS allowlist for the frontend origin. Rebuild after changing Vite
variables. Never place model/provider credentials in a `VITE_` variable.

`resolveApiUrl` in `src/api/client.ts` is the shared origin and URL validation
boundary for REST, SSE, PDF previews and downloads. API URLs must remain on the
configured backend origin under `/api/`. Server-issued download URLs are used
without constructing storage paths.

## UI boundaries

- `api/types.ts`: public DTOs corresponding to the backend schemas.
- `hooks/useResearchRun.ts`: snapshot version/generation protection, stable SSE
  subscription, cursor-based reconnect and coalesced snapshot refreshes.
- `components/ApprovalPanel.tsx`: saved report plus explicit approve/revise. One
  command body/idempotency key survives uncertain failures and browser reload in
  session storage. Explicit retry reuses the exact request. Conflicts refresh
  the current snapshot. Resume carries no approval or feedback.
- `components/StageReport.tsx`: findings, changes, checks, limitations and exact
  registered stage outputs shared across stage and experiment views.
- `components/Deliverables.tsx`: backend-selected PDF, draft/readiness labels,
  named final groups and clean-package download.
- `App.tsx`: workspace, research creation/navigation, backend catalog groups,
  separate process/history and preserved legacy readers. A legacy clone is an
  explicit action; old records are never projected as 23 completed new stages.

## Browser contract regression

Start Vite on port 5174, then run:

```bash
.venv/bin/python frontend/tests/workbench_browser.py
```

This uses the repository's Python Playwright development environment. Install a
matching Chromium browser using Playwright, or set
`PLAYWRIGHT_CHROMIUM_EXECUTABLE` to an installed Chromium executable. Optional
`FRONTEND_TEST_ORIGIN` and `FRONTEND_SCREENSHOTS` override the local server URL and
screenshot output directory (defaults to `/tmp/researchpilot-frontend-browser`).
For a separate-origin check, start Vite with `VITE_API_ORIGIN` and pass the same
origin as `FRONTEND_TEST_API_ORIGIN`; the test asserts every REST/SSE/download
request uses it. Fixtures provide CORS headers for this browser-level test.

The regression supplies API fixtures validated by the real backend schema and
catalog. It exercises all stage rendering, mode/dataset submission, report
changes, exact idempotent retry after reload, stale async responses, SSE cursors,
resume without consent, PDF selection, final/history separation, mobile overflow
and explicit legacy cloning. Fixtures and the historical PDF used for rendering
are **not** evidence of live research quality. Integrated acceptance must also run
against the actual backend and newly generated real outputs.

For read-only integration against existing real studies, start Vite with
`RESEARCHPILOT_API_ORIGIN=http://127.0.0.1:8877` (or the intended validation API)
and run `.venv/bin/python frontend/tests/live_readonly_browser.py`. It blocks
browser mutation requests, opens literature reports, verifies artifact links and
a downloaded file hash, checks mobile overflow, and saves evidence under
`/tmp/researchpilot-frontend-live-readonly`. Existing runs must already contain
literature reports. It does not create, approve, revise or resume studies and is
not a substitute for full research/PDF acceptance.

For complete read-only delivery acceptance of one explicit real run:

```bash
.venv/bin/python frontend/tests/live_delivery_browser.py \
  --origin http://127.0.0.1:5174 --run-id THE_EXISTING_RUN_ID \
  --output /tmp/researchpilot-real-browser --require-complete
```

The Vite server must proxy the intended backend. The script never creates or
controls studies and has no polling loop. It records every missing stage or
publication observation as `pending`; `--require-complete` returns exit 2 for a
partial result, exit 1 for failed checks, and exit 0 only when all checked items
pass. It checks catalog/all 23 saved reports, literature and experiment views,
registered experiment metrics/receipt downloads, exact backend final selection,
history separation, PDF inline/browser download hashes, clean ZIP manifest/file
hashes, browser-versus-API ZIP consistency, and mobile overflow. It writes
snapshots, screenshots, downloads and an evidence JSON into the supplied output
folder. Scientific interpretation, independent experiment reproduction and full
paper visual review remain separate acceptance work.
