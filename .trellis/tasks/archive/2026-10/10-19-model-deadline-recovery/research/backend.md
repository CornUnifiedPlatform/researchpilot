# Backend deadline implementation

Implemented 2026-10-19. This worker changed backend schema/storage/config/executor
and focused backend tests only. It made no real provider calls, changed no live
research state, restarted no services, and made no commits.

## Behavior and files

- `schemas.py` adds `budgets.model_timeout_seconds`: strict integer 60–1800,
  default 900. Creation, snapshots, patches and public min/max metadata share the
  same schema. This is a per-role wait limit, with no cumulative usage counter.
- `storage.py` normalizes old budget JSON through `BudgetInput` before comparing
  or merging settings and before the compatibility token increase. Missing values
  read as 900; changed settings persist the complete normalized object. Existing
  optimistic versions, active-work reduction restrictions, clone behavior and
  usage/reservation preservation continue to apply.
- `config.py` removes the unused fixed 300-second field after replacing its only
  consumer. The separate legacy eight-stage helper is unchanged; v2 role execution
  no longer uses that helper or its legacy deadline.
- `agents/role_executor.py` reads the saved limit when entering each role. One
  monotonic role deadline includes configured fallback candidates and framework
  retries/backoff. Each request gets its remaining allowance via the actual SDK
  `timeout` kwarg. Model client transport, first-stream-chunk, stream-idle and
  worker completion settings use that same role's remaining allowance. The outer
  wait, watchdog and final successful-result check enforce the deadline.
- Updating the limit during a role affects the next role; it does not stretch an
  already-running call. Cancellation/pause remain checked at 100 ms intervals.
- Timeout errors use Chinese UI text regardless of paper language. Local deadline
  exhaustion gives configured/elapsed seconds and the settings/resume action.
  Early transport/framework timeout instead states that the local allowance was
  not exhausted and asks to check provider/network. Only real errors/deadlines
  affect control flow; diagnostic log text containing "timeout" cannot fail work.
- Bounded `model_role_started` and `model_timeout` events retain role/request/model,
  configured/elapsed duration, origin, request count and local-deadline classification.
  They do not contain prompts or credentials. Failure diagnostic history retains
  at most eight existing bounded entries.
- Unknown response usage retains token reservations; measured late responses are
  billed once but cannot return successful scientific output or publish artifacts.

## Validation

Focused tests extend `test_role_executor.py`, `test_api.py`, and
`test_run_settings.py`. They cover actual Swarmflow plus OpenAI SDK transport
boundaries, all nested timeout values, next-role refresh, shared fallback deadline,
normal diagnostic text, early provider errors, cancellation/pause, exact deadline
late output, usage reconciliation, old JSON reload/patch, clone, live reductions,
strict bounds and atomic API validation failures.

- `.venv/bin/ruff check backend tests scripts`: passed.
- `git diff --check -- backend tests`: passed.
- Final focused five-file suite (executor, API, settings, research runtime, workflow):
  132 passed in 68.75 seconds, with seven existing third-party deprecation warnings.
  It ran with escalation due to the known sandbox/ASGI worker issue, using disposable
  DBs and mocked transport. The final late-output check/test was added after that
  process imported code, and was independently verified as recorded below.
- Independent late-output deadline regression passed (1 test, 4.50 seconds).
- Earlier two new tests initially failed because the fake model client bypassed
  the SDK's actual error event and a fallback assertion ignored real backoff time.
  Replacing the failure test at `AsyncCompletions.create` and accounting for bounded
  backoff fixed the test issues; those two tests passed (18.99 seconds).

The main session owns real Huber-stage recovery and deployment. No paid scientific
acceptance is claimed by these tests. Stage retries still rerun successful earlier
roles in that stage; no response cache, prompt/model downgrade, automatic approval,
budget reset or unbounded retry was introduced.
