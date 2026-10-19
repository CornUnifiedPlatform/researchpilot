# Research API v2

The backend owns workflow state, approvals, artifacts and publication. A client needs
only HTTP; it does not import research code or reconstruct file paths. Interactive
OpenAPI documentation is available at `/docs` and the schema at `/openapi.json`.
All routes below are relative to the API origin.

## Discovery and creation

`GET /api/health` reports the actual openJiuwen runtime version.
`GET /api/config/public` returns provider readiness, supported data choices, models,
default budgets and `budget_limits` (`{min,max}` for each budget field) without
credentials. `GET /api/workflow` returns the ordered
23-stage catalog, eight phase groups, workflow version and modes. Render this catalog
rather than maintaining a second stage list in the frontend.

```http
POST /api/runs
Content-Type: application/json

{
  "topic": "Compare robust regression under reproducible response contamination",
  "dataset": "auto",
  "mode": "manual",
  "review_stages": [],
  "language": "en",
  "model": "gpt-6-astra",
  "budgets": {"max_calls": 128, "max_tokens": 800000, "cpu_seconds": 3600, "model_timeout_seconds": 900}
}
```

Returns HTTP 202 and `RunSnapshot`. `auto` proceeds until a stage in `review_stages`
finishes, then waits for an explicit decision. The list defaults to empty. `manual`
requires an explicit decision after every completed stage. `guided` is accepted as
an input alias for `manual`. `dataset=auto` permits question-driven CPU studies;
`wine`, `digits` and `upload:<id>` remain available. Upload through multipart
`POST /api/datasets` with `file` and `target_column`. Upload validation currently
supports numeric classification CSVs; it is not a general data-repository API.

`GET /api/runs` lists runs. `GET /api/runs/{id}` returns the full current snapshot,
including `workflow_version`, `state_version`, `settings_version`, `review_stages`, `active_revision`, `stages`,
`pending_approval`, `available_actions` and `deliverables`. Reject older async
responses for the selected run using `state_version`.

## Reports and exact-result decisions

`GET /api/runs/{id}/stages/{stage}` returns a stage with its report, findings,
limitations, checks, artifact IDs and allowed actions. A manual wait persists in
SQLite and releases the worker. Closing the page or restarting the API does not
approve it.

`GET /api/runs/{id}/stages/{stage}/executions` returns `{executions:[...]}` with
each attempt's `id`, `stage`, `revision_id`, `status`, `created_at`, `finished_at`
and `report`; private filesystem paths are not exposed.

Read the current `pending_approval`, then send:

```http
POST /api/runs/{id}/stages/{stage}/approve
Content-Type: application/json

{
  "approval_id": "<pending_approval.id>",
  "expected_revision": 1,
  "execution_id": "<pending_approval.execution_id>",
  "idempotency_key": "<a new stable UUID for this decision>"
}
```

Use `/revise` with the same identity fields and an additional nonblank
`instruction` to request changes. The backend creates a new revision, invalidates
the affected stage and dependants, and reruns that stage. A rerun gets a fresh
report and approval identity. The previous PDF is retained in history and cannot
remain the current final paper.

Changes requested at PDF export or final verification return to paper revision,
then repeat the affected checks, export and final verification. This ensures a new
approval refers to recompiled current sources.

Both decisions return `{command_id, replayed, run}`. Retry a lost response with the
same body and idempotency key. Reusing a key with changed content, or approving a
superseded result, returns HTTP 409. Refresh the snapshot before making a new
decision. Final approval consumes the exact gate and promotes its verified
publication in the same transaction as completion.

## Control and recovery

`PATCH /api/runs/{id}/settings` changes an existing v2 task's mode, review stages,
and budgets. Use `settings_version` from the current snapshot as the optimistic
edit token; ordinary progress changes `state_version` without invalidating that
token. For example:

```http
PATCH /api/runs/{id}/settings
Content-Type: application/json

{
  "expected_settings_version": 0,
  "mode": "auto",
  "review_stages": ["experiment_design", "paper_draft"],
  "budgets": {"max_calls": 160, "max_tokens": 1000000, "cpu_seconds": 5400, "model_timeout_seconds": 1200}
}
```

The version and at least one settings field are required; `budgets` may patch
one or more limits. The response is the updated `RunSnapshot`. An intervening
settings edit returns HTTP 409 `settings_conflict`. Refresh and review the draft
before retrying. Unknown review-stage keys or duplicates are invalid; valid lists
are persisted in catalog order. A changed settings transaction emits
`run_settings_updated` with `previous`, `current` and `settings_version`.

Mode/review changes apply at unfinished stage boundaries. Changing mode or removing
a review stage never approves an existing pending result. Selected review stages
also apply to new results when a revision or repair reruns that stage. Manual mode
retains the selected list for switching back to automatic execution.

Calls are integer limits from 4 to 1,024; tokens from 1,000 to 10,000,000;
CPU execution/compilation time is integer seconds from 30 to 28,800;
`model_timeout_seconds` is an integer from 60 to 1,800 (default 900). Running or
pausing tasks may raise limits. Queued, paused, waiting or failed tasks may lower
limits only when consumed usage and unresolved reservations remain covered and
no active execution would be undercut. Saving does not reset usage, enqueue work,
resume a failed task or extend an already allocated subprocess timeout.

The model wait limit is per role, including that role's retries/fallbacks, and is
independent of cumulative budgets. Each new role reads current saved settings;
an active role retains its deadline. `model_timeout` diagnostics identify elapsed
seconds, configured limit and origin. Early provider timeouts differ from the
local deadline and may require provider/network recovery. Old budget JSON missing
this field reads with the 900-second default.

Completed/cancelled tasks and legacy workflow records reject the new settings
mutation. Existing records receive an empty review list and settings version zero
through a compatible migration.

- `POST /api/runs/{id}/pause`: request bounded interruption; saves recoverable state.
- `POST /api/runs/{id}/resume`: resume a paused or recoverable failed run. It never
  approves a manual gate. A waiting gate returns a conflict requiring its explicit
  decision endpoint.
- `POST /api/runs/{id}/cancel`: persist cancellation and stop owned execution.
- `POST /api/runs/{id}/interventions`: `{instruction, restart_from}` requests an
  explicit revision from a catalog stage.
- `PATCH /api/runs/{id}/budgets`: `{max_tokens}` explicitly raises the token limit;
  this compatibility route retains its paused/failed/completed restrictions.
  New clients use `/settings` for all three limits. Successful compatibility
  updates also advance `settings_version`.
- `POST /api/runs/{id}/clone`: create a linked new run with all 23 stages pending.

Existing eight-stage runs use `legacy-8-v1`. They remain readable and downloadable;
resume or intervention returns `legacy_workflow_requires_upgrade`. Clone is the
explicit path to continue research with the new engine.

Clones preserve the original hard budgets and v2 review-stage selections, with a
fresh settings version. Legacy clones start with no selected review stages. A legacy run may therefore have a
smaller budget than a new study's defaults; review the returned limits explicitly.

## SSE

`GET /api/runs/{id}/events?after=N` streams ordered events. SSE `id` equals the
numeric per-run sequence. Reconnect with `Last-Event-ID`; the server uses the larger
valid cursor from that header and `after`. Event `revision_id` is a string such as
`<run-id>:r1`, while snapshot `active_revision` is an integer. Events announce
changes; fetch snapshots/reports for complete content. Replaying events never
issues commands or approvals.

## Paper, final files and history

`GET /api/runs/{id}/deliverables` returns:

```text
status: unavailable | draft | blocked | ready
candidate_id: string or null
primary_pdf: Artifact or null
groups: [{key, title, artifacts}]
checks: [{name, status, detail}]
unresolved_issues: string[]
history_url: string
```

Use artifact `download_url` for download and `preview_url` for inline PDF. Do not turn a
storage path into a URL. `GET /api/artifacts/{artifact_id}?inline=true` serves a
registered contained file. A draft PDF is explicitly labeled draft.

`GET /api/runs/{id}/export` returns the current clean ZIP only when publication is
ready for a new workflow. Its root contains `paper.pdf`, `paper-source/`, `code/`,
`data/`, `figures/`, `README.md` and `manifest.json`. Missing or altered required
files block export. Legacy exports retain their historical format.

`GET /api/runs/{id}/artifacts?view=history` exposes process files, diagnostics and
previous revisions separately. It is not the final-file selector.

## Origins and errors

For a separately hosted frontend, configure `VITE_API_ORIGIN` at build/dev time and
allow its exact origin through backend `RESEARCHPILOT_CORS_ORIGINS` (comma-separated).
REST, SSE and artifact links use the same API origin. With the supplied Vite proxy,
leave `VITE_API_ORIGIN` empty and set `RESEARCHPILOT_API_ORIGIN` for the proxy target.

Errors have `{error:{code,message,recoverable}}`. HTTP 422 indicates invalid input,
404 missing resources, 409 conflicting state, and 503 unconfigured model service.
The client should display the error and refresh stale state; it must not fabricate
success or automatically consume a pending approval.
