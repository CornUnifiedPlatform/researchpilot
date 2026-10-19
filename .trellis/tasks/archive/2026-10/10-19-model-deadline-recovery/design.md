# Design

## Boundary
The behavior gap is in SwarmflowRoleExecutor's independently fixed deadline, not CPU accounting or stage labels. Extend the existing versioned task limits instead of introducing another configuration service.

## Contract
- Add budgets.model_timeout_seconds, strict integer 60..1800, default 900 (15 minutes). It is a per-role wall-clock waiting limit, not consumed CPU or cumulative usage.
- Old budget JSON gets the schema default. Normalize stored budget dictionaries before comparing patches to avoid missing-key errors. Reuse atomic settings version, clone and stopped/live limit validation.
- Read authoritative saved limit when starting each role, propagate consistently to SDK transport, first chunk, worker completion and outer role wait. Changes apply to the next role; preserve cancellation watchdog.
- Timeout emits an actionable localized message with elapsed/configured seconds and a bounded audit event. Preserve unknown usage reservations. No automatic budget growth or silent model/effort changes.
- UI adds one ordinary field labelled 模型等待上限（分钟） in the existing limits form (creation and settings). Handle old sessionStorage drafts without losing edits. Keep existing shell and typography.

## Files
Backend: schemas.py, storage.py, agents/role_executor.py and necessary config/runtime references plus focused settings/API/executor tests. Frontend: api/types.ts, SettingsFields.tsx, useSettingsDraft.ts and browser fixtures. Main owns specs, docs, validation artifacts and deployment.

## Exclusions
No model downgrade, scientific prompt changes, upstream replacement, automatic approval, success-response cache, accounting reset or unbounded model retries. Rerunning a stage still repeats its model roles; preserve and report that limitation.

## Rollout
Back up DB, verify no active work, restart only API. Existing budget JSON remains readable. Patch the actual failed run's timeout and add hypothesis_gen as a review boundary for a bounded real recovery. Resume once; inspect persisted reports and role receipts, stop at the review gate. Do not approve it automatically. If recovery exposes a separate error, diagnose and report it before widening scope.
