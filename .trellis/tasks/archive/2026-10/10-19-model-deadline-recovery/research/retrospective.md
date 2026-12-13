# Bug analysis: repeated model deadline failure

## 1. Root cause category
Cross-layer contract and test coverage gap. The UI exposed cumulative budgets while the real role deadline remained a fixed, unrelated 300 seconds. xhigh model responses often took several minutes; three actual failures reached this hidden limit.

## 2. Why previous work did not resolve the failure
The previous task implemented the requested cumulative budget controls correctly but treated successful controlled API/UI tests as enough. Actual production timeout evidence was visible but was not used to define recovery acceptance. Clicking resume reused the same deadline and regenerated successful partial roles.

## 3. Prevention
- One persisted per-task model wait limit propagates through transport, streaming, worker and role deadline.
- Timeout errors and events record actual limit, elapsed time and origin.
- Regression coverage follows public settings through old JSON, framework SDK request and next-role refresh.
- Separate actual provider recovery evidence from fixture tests. Preserve reservations for unknown response usage.

## 4. Scope examination
The 7200-second whole-stage guard and local experiment operation timeout are separate limits. They are not the source of this exact error. Legacy eight-stage runtime remains historical/read-only on settings. No model effort downgrade or removal of scientific roles is warranted. Future response caching needs exact input/model/provenance contracts and is outside this fix.

## 5. Knowledge capture
Updated backend/task-settings.md, frontend/workbench-contracts.md and README with executable field/unit/default/error/validation contracts. This application has no generated spec template tree to synchronize.
