# Task settings and selected review stages

## 1. Scope / trigger

Read before changing task modes, human review boundaries, resource settings or
their persistence/API clients. This contract extends `workflow-v2.md`: automatic
execution can require exact-result approval at user-selected stages.

## 2. Signatures

- `RunCreate.review_stages: list[str] = []` selects catalog stage keys.
- `RunSnapshot.review_stages` and `settings_version` expose persisted settings.
- `PATCH /api/runs/{id}/settings` accepts `expected_settings_version` plus one or
  more of `mode`, `review_stages`, `budgets`; returns the resulting snapshot.
- `budgets` patches `max_calls`, `max_tokens`, `cpu_seconds` and
  `model_timeout_seconds` using strict integer ranges matching creation. The UI
  displays CPU and model-wait minutes; transport uses seconds. The model wait
  limit is 60..1800 seconds, default 900, and is not cumulative CPU or token usage.
- SQLite settings changes serialize with stage completion and model reservations.

## 3. Contracts

Use a settings-specific optimistic version. Progress and usage events change the
ordinary state version and must not invalidate an unchanged settings form. All
settings changes increment settings/state versions atomically with an audit event.
The old token-increase compatibility endpoint must also advance settings version.
Keep old records readable with empty review stages and zero settings version.
Normalize old budget JSON through `BudgetInput` before comparing or merging a
patch: old rows lack `model_timeout_seconds` and inherit 900 seconds.

Read latest settings inside stage completion: manual mode or membership in the
review list requires a persisted gate for that exact report/execution/revision.
If completion wins the transaction race, a subsequent setting affects future
unfinished boundaries. Never retroactively invent a gate for completed work.
Mode changes and deselection cannot consume an already pending gate. Revisions and
repair loops create fresh gates for new executions of selected stages. Manual
mode retains the review list for switching back. Final publication still requires
all scientific checks and any exact pending decision.

New settings mutations apply to v2 queued/running/pausing/paused/waiting/failed
tasks. Completed/cancelled and historical workflows are read-only on this route.
Running/pausing budgets may only increase. Inactive budgets can decrease only if
actual usage and unresolved reservations remain covered. Validate under the
transaction lock, including active-execution/control-intent checks; a status
check outside the write is insufficient. Model calls with unknown usage retain
their reservation. Saving cannot clear usage, approve, resume or enqueue a run.

Superseded execution rows can outlive their run's running status. Release their
activity only after the owning worker actually exits; otherwise lowering a CPU
budget could race with still-executing work. On service startup, clear obsolete
attempt/request activity even if the run already has a stopped status, while
preserving unresolved `tokens IS NULL` reservations for later reconciliation.

CPU allowance is read before each new isolated operation. Raising the total
budget does not retroactively extend an existing subprocess timeout. A clone
copies v2 review stages and budgets, with a fresh settings version; legacy clones
start with no selected stages.

Read the model wait limit from current saved settings at each new role call.
Propagate its deadline through official SDK transport, streaming first/idle
chunk waits, worker completion and the application's outer wait. The limit
includes retries/fallbacks within that role; settings changes affect the next
role and do not extend an already running request. Pause/cancel monitoring stays
independent and responsive. Timeout errors identify the configured wait limit
and point users to the model-wait setting. Preserve unknown usage reservations.
Never use a larger cumulative token/CPU allowance as a model timeout fix.

## 4. Validation and error matrix

| Condition | Required behavior |
| --- | --- |
| Missing edit token or invalid/empty patch | Typed 422, no partial mutation |
| Stale settings version | Typed 409; preserve current authoritative settings |
| Unrelated progress or usage increment | Does not create settings-version conflict |
| Unknown stage or invalid budget integer/range | Typed 422 |
| Existing pending gate then auto/deselection | Gate remains, explicit approve/revise required |
| Live budget reduction | Reject; no partial update of other fields |
| Lower budget under consumed/reserved amount | Reject atomically |
| Completed/cancelled/legacy mutation | Reject on settings route |
| Reopen database / service restart | Preserve settings and exact pending gate |
| Old budget JSON without model deadline | Read and patch with the 900-second default |
| Model timeout | Recoverable `model_timeout`, actual deadline diagnostic and settings action |

## 5. Good / base / bad cases

- Good: select experiment design and paper draft; each result pauses exactly once
  per execution, and approving the first continues to the second.
- Base: auto with an empty review list advances continuously; manual gates every
  stage with the existing explicit decision protocol.
- Bad: switching to auto deletes a pending gate, resets usage or publishes an
  unapproved final candidate.

## 6. Required tests

Test both transaction orderings for settings versus stage completion, concurrent
settings editors, unchanged-version behavior under progress, auto/manual changes,
selected repeated stages, finalization, restart/migration, invalid requests,
resource reservations and compatibility route version increments. Include an
intervention during a live worker: fence its old output, let it exit, preserve the
new revision's pending approval and then permit a valid limit decrease. Assert failed
writes change neither settings nor event/version state. Exercise actual HTTP DTOs
and client forms in addition to storage tests.

Verify model deadline propagation at the actual framework/SDK boundary, settings
refresh between roles, prompt cancellation and no late-output acceptance. A
controlled transport proves deadline mechanics; record a separate real-provider
recovery for a reported production failure. Passing budget-form fixtures alone
does not prove that the failed provider role can finish.

## 7. Wrong versus correct

Wrong: infer approval only from `run.mode`, or overwrite budgets from a stale
client snapshot without rechecking reservations.

Correct: keep the persisted pending gate authoritative and serialize a versioned
settings patch with the current usage, reservations and execution state.
