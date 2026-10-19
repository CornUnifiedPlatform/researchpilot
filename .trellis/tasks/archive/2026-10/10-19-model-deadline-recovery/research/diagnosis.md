# Diagnosis before changes

Source: read-only SQLite runs, stage_executions, events, model_calls; failed attempt stage-08 receipts; systemd service journal.

- Run: `22c963d8e2ff4a06953a1298b26df3fd`, revision 1, hypothesis_gen, failed/model_timeout.
- Saved budgets: calls128, tokens800000, CPU3600. Actual usage35/328142/0. All unchanged before repair.
- Effective Settings: configured model gpt-5.6-terra, xhigh, model_request_timeout_seconds300. No .env parser or UI setting existed for this deadline.
- 2026-10-18 UTC: failed role workflow started 17:48:30.717; stage failed17:53:30.744 (300.027 seconds). Next attempt's failed role started18:48:16.966; failed18:53:16.986 (300.020 seconds).
- The user-facing 02:53:16 timestamp corresponds to UTC+8; persistence and service logs use UTC.
- RoleExecutor outer asyncio.wait generates exactly the displayed message. SDK/worker also receive300. No evidence of exhausted cumulative budget or CPU timeout.
- First failed stage attempt saved two successful role receipts; later attempts each saved one successful innovator output before a later role timed out. Resuming restarts this stage's roles; successful partial work remains historical, not reusable automatically.
- Three timed-out requests have unknown measured token usage. Their conservative reservations remain held. They must not be erased or falsely counted as measured zero.
- Hypothesis stage normally requests three perspectives and a synthesis. Increasing wait time must not reduce these scientific steps or downgrade effort/model.
- Prior task's green tests validated editable cumulative budgets and review gates with controlled engines. They did not validate recovery of this actual provider request. Treating that as sufficient for this complaint was the verification gap.

No active research during pre-deployment inspection. API PID4143883, frontend PID4047631. Read-only backup created at /tmp/researchpilot-deadline-validation/pre-deployment.sqlite3; baseline summaries are in before.json.
