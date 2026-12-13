# Final deadline recovery review

Independent Trellis check on 2026-10-19. Read PRD, design, implementation plan,
both context manifests, backend/frontend contracts, diagnosis, implementation
handoffs and changed production/test paths. Initial review was read-only while
owners finished; implementation owners released source before the final suite.
The checker made no provider calls or live run/service changes.

## Findings fixed during review

- `agents/role_executor.py`: the successful result path did not recheck remaining
  role time after awaiting framework completion. A provider returning after the
  deadline could beat the watchdog tick. The checker raised the gap while the
  backend owner still held source; that owner added the final deadline guard and
  a real-framework/controlled-transport regression. Late measured usage is still
  billed (40 tokens in the test), but no successful result/artifact is returned.
- Requested complete regression coverage at actual framework/SDK boundaries:
  client transport, first/idle chunks, worker completion, saved settings refresh
  between roles, shared deadline across retries/fallbacks, old JSON mutation and
  API validation. Backend owner supplied those tests before handoff.
- Main corrected documentation to distinguish early provider/network timeout from
  local deadline exhaustion and updated API/usage/architecture field contracts.
  This now matches runtime diagnostics. The backend owner also removed
  diagnostic-log timeout inference flagged by main before handoff; ordinary log
  wording cannot stop a successful role.

## Findings not fixed

No remaining source defect identified. Actual Huber-stage recovery is separate
main-session acceptance, ongoing during this check; automated fixture results do
not establish real provider recovery or scientific stage success.

## Contract review

- `model_timeout_seconds` is a strict integer 60–1800, default 900. Old JSON reads
  with that default; settings/compatibility writes normalize it before comparison.
  Versions, live reduction rules, current usage, unresolved reservations, review
  gates, cloning and revision identity remain intact. Timeout has no cumulative
  usage counter and does not consume CPU allowance.
- The same persisted per-role deadline reaches SDK transport, streaming waits,
  worker completion, outer wait, watchdog and result acceptance. Each provider
  request receives the remaining time; fallback candidates share the original
  start time. A later role refreshes settings even with a reused executor snapshot.
- Pause/cancel and stale-revision checks retain priority; a long wait allowance
  does not delay the independent watchdog. Unknown token usage stays reserved.
  Closed/expired scopes reject further requests; late measured usage reconciles
  once without committing research output.
- Timeout events contain bounded identity/timing/origin data without prompts or
  credentials. Chinese UI actions are independent of manuscript language. Early
  provider timeout does not tell the user that the local deadline was exhausted.
- Creation/settings use the same minute field and integer-second conversion.
  Old config/snapshot defaults and dirty sessionStorage drafts remain readable;
  draft inputs and edit versions survive migration. Existing exact-draft cleanup
  during navigation remains covered. Desktop/mobile screenshots were inspected.
- No fixed 300-second model deadline remains in the v2 path. Separate historical
  legacy handling, experiment operation limits and the existing 7200-second stage
  guard are unchanged. Resuming a failed stage still repeats its prior roles.

## Verification

- Ruff: passed on final source.
- Frontend TypeScript and production build: passed on final frontend source;
  build processed 1,843 modules.
- `git diff --check`: passed.
- `.venv/bin/pytest -q`: **437 passed, 20 skipped, 7 warnings in 356.98 seconds**
  on the combined final source, including the late-response guard. The 20 skips
  are existing opt-in Docker isolation/publication integration cases; warnings
  are third-party deprecations. Run with escalation for the known restricted
  sandbox/ASGI fixture issue. No paid provider transport was used by these tests.
- Backend owner: 132 focused tests passed before the final late-response guard
  was loaded; that additional regression passed independently. The final complete
  suite above verifies the combined source.
- Frontend owner: complete browser contract suite passed, covering old defaults
  and drafts, 990/1230-second create/edit round trips, invalid minute values,
  settings/navigation conflicts, approval retries, PDF/history and three viewport
  geometries. No browser JavaScript errors. Screenshots:
  `/tmp/researchpilot-model-deadline-browser/`.
- Main separately checked the actual local settings page at desktop/mobile widths
  and owns deployed saved-value checks plus real Huber recovery observations in
  `/tmp/researchpilot-deadline-validation/`. Those are distinct from intercepted
  browser fixtures and controlled test transports.

Final code quality verdict: pass, with no remaining source blocker found.
Backend/frontend/test ownership is released to the main session; no further code
mutation is planned. Main still owns the separate real-stage recovery outcome
and task acceptance/archival.
