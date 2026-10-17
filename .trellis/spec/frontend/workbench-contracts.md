# ResearchPilot workbench contracts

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
states below the intervention form. A recovery budget is optional and must be
explicitly entered. Use integer step 1 with a minimum of the previous budget + 1;
a step of 1,000 would reject a round value such as 160,000 when the minimum is
80,001 through native browser validation before any request reaches the API.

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
