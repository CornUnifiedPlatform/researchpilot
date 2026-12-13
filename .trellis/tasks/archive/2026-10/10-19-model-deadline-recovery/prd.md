# Model deadline recovery

## Authorization
Follow-up defect repair to the user's approved task-controls implementation. The user reports that configurable budgets still do not resolve repeated model timeouts and requests a fix. Existing task-creation and implementation authorization carries forward; this is the missing execution limit from that work.

## Problem
The Huber run 22c963d8e2ff4a06953a1298b26df3fd fails repeatedly at hypothesis_gen. Recent role calls were terminated locally at exactly 300 seconds despite remaining cumulative calls/tokens/CPU. The relevant limit is hidden and fixed. Re-running repeats previously successful calls in the failed stage.

## Requirements
- Let users set the actual model wait limit in task settings and at creation.
- A reasonable default must allow slow configured xhigh model responses; preserve model and research quality.
- Preserve accumulated usage, unknown token reservations, stage artifacts, review gates and revision identity.
- Explain timeout failures with the actual deadline and the appropriate setting/action, in normal-sized useful text.
- Validate the real failed stage after the fix; distinguish this evidence from mocked tests.

## Acceptance
- Configurable timeout survives saving, reload, restart and legacy JSON lacking the field.
- Runtime uses the saved timeout at the next role call, throughout SDK/worker/outer deadline; no hidden 300-second cap remains in the v2 path.
- Cancellation and pause remain prompt; late results cannot publish or corrupt accounting.
- Invalid limits and conflicts cannot partially save. Existing three budgets remain correct.
- Real Huber hypothesis stage passes or a newly observed independent blocker is precisely documented; no fabricated success.
