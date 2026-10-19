# Actual task recovery validation

## Outcome
The actual Huber task `22c963d8e2ff4a06953a1298b26df3fd` completed hypothesis_gen and reached its exact pending review gate at 2026-10-19T03:21:13Z. Execution `af297002e3b54f96ae39e738f24d1ccc`, revision1. No approval was sent; subsequent stages have not started. The scientific output contract check (at least two falsifiable hypotheses) passed. This proves stage recovery, not completion of the whole research study or validation of untested scientific claims.

## Real model evidence
Kept the configured gpt-5.6-terra model and xhigh reasoning. One resume produced four real official Swarmflow calls, each configured with900seconds:

| Role sequence | Duration seconds | Duration |
| --- | --- | --- |
| First perspective |189.248|3m9s|
| Second perspective |533.084|8m53s|
| Third perspective |595.527|9m56s|
| Synthesis |603.825|10m4s|

Three calls exceeded the former300-second cap and succeeded. The second is the role that failed on the user's last two attempts. Four complete model receipts and four measured ledger rows, with no new unknown usage. New usage4calls/94865tokens/0CPU. Totals39calls/423007tokens/0CPU, versus limits128/800000/3600 unchanged. Unknown reservations from prior failures remain intact.

## Saved output and review
Saved hypotheses.md (11479bytes), three perspective files, novelty_report.json, stage-result.json and port/provenance receipts. Stage report `bc956e547e2444298252c7bc7c1e34a5` binds approval `93a5732732be495487d45b99b282297c` to this exact execution/revision. The stage's optional similarity searches took approximately294seconds after synthesis because external services retried/rate-limited; they completed, with no additional model calls.

## Deployment and preservation
- API restarted once to PID720889; frontend PID4047631 unchanged.
- Before restart, all5research runs were inactive. SQLite backup: /tmp/researchpilot-deadline-validation/pre-deployment.sqlite3.
- Before/after deployment comparison confirmed all5run rows and184artifacts (identity/path/hash) unchanged. Final recovery verification preserved all184prior artifact records too.
- Local frontend and public domain /, /api/health, /api/workflow returned200. Public config exposes model-wait default900 and range60..1800.
- Actual HTTP PATCH set the model wait to900 and selected hypothesis_gen for review. The three cumulative budgets and prior usage were unchanged. Exactly one HTTP resume; no scientific revisions, resets or implicit approvals.
- Temporary browser test Vite on5174 was stopped; formal5173/8765 remain running.

## Automated/browser checks
- Final combined-source pytest:437passed,20existing opt-in Docker skipped,7third-party deprecation warnings. Ruff, TypeScript, production build and diff checks passed. See final-review.md.
- Complete intercepted-API browser regressions passed for creation/save/reload/conflict/old data/invalid limits and layout.
- Separate read-only actual page checks at1440x900 and390x844: saved15minute setting survives reload, no whole-page overflow or JavaScript errors. Actual flow shows pending approval. No mocked transport was used for real recovery.

Raw evidence and screenshots: /tmp/researchpilot-deadline-validation/{recovery-evidence.json,after-recovery.json,observations.jsonl,deployment.json,live-settings-desktop.png,live-settings-mobile.png,live-flow.png}. The measured outcome above is preserved here because temporary files may be cleared later.
