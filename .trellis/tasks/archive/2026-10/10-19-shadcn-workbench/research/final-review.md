# Independent frontend review

Reviewed in `/tmp/researchpilot-shadcn-workbench` against the approved PRD/design,
the curated `check.jsonl` contracts, and the complete injected context. No live
research mutation, backend change, service restart or commit was made by the reviewer.

## Findings fixed

- `frontend/src/components/NewTaskDialog.tsx`: closing creation launched from the
  mobile drawer tried to focus its now-unmounted opener, leaving focus on BODY.
  Restore the connected opener, or fall back to the external sidebar trigger.
  Actual Chromium reproduction failed before and passed after this correction.
- `frontend/src/styles.css`: the stage waiting selector did not match the real
  `waiting_for_user` value. Corrected it; computed color is `rgb(153, 98, 20)`.
  The foundation owner separately aligned the other status selectors.
- `frontend/src/App.tsx`: collapsed branding showed an orphan `R` after the icon,
  even after the width animation settled. Hide the brand text in icon mode;
  preserve the button's full accessible name and tooltip.
- `frontend/src/components/RunPage.tsx`: `transition-all` animated the previous
  tab's focus ring away, briefly showing two outlined tabs. Use color transitions
  while preserving the actual keyboard focus indicator.
- `frontend/src/components/Deliverables.tsx`: legacy Markdown could coexist with
  an unavailable publication, making the generic `尚未生成` label misleading.
  The paper view now says `尚未生成 PDF`; files retain the generic delivery label.
- `frontend/src/components/NewTaskDialog.tsx` (forms owner): fast Escape could
  dismiss the creation Dialog before Radix registered its nested Select layer.
  The form now controls which field is open and handles Escape as child-first.
  Reviewed the local state change and unchanged busy/focus/mutation paths;
  the forms owner's 20 alternating-field cycles pass.

## Contracts checked

- Actual official `new-york` shadcn source, React 18 refs and sidebar-07 composition
  are present. Verified the documented SHA-256 values for all 17 retrieved
  component/hook source files; MIT notice is retained. No demo/chart/account
  dependency or demo content was introduced.
- REST/SSE clients, DTOs, `useResearchRun` and `useSettingsDraft` are unchanged.
  Settings still live above conditional tab content. Numeric conversions, edit
  versions, submitted exact-decision storage and duplicate-submit locks remain.
- Approval can only occur from the explicit approval action. Mode, tabs, review
  selections and overlay close events do not grant consent. Public-origin URL
  resolution and backend PDF selection remain authoritative.
- Reports use the safe existing Markdown stack; checks remain literal text.
  Full DTO report content, artifact IDs and historical publication distinctions
  remain available. No backend or scientific-result semantics were changed.
- Root size is 16px and visible ordinary controls use at least 14px. Global
  legacy control CSS was replaced; bounded shell and local scroll containment
  remain in all seven tabs. Main inspection covered 35 actual task/tab views.
- Frontend spec and source/license documentation were synchronized by their
  owners. Browser scripts use semantic Radix controls and retain mutation guards.

## Verification

- TypeScript and production build: pass on the final frozen source, including the
  controlled nested-Select fix. Final entry bundle: 582.30 kB / 180.73 kB gzip.
- Lint: no frontend JS/TS lint script is configured. TypeScript's strict unused
  checks and `git diff --check` pass. Browser-test Python lint is owned by the
  browser worker.
- Focused reviewer Chromium checks: pass; see
  `research/reviewer-browser-evidence.json`. Covered mobile creation focus,
  waiting-state color, tab transition, legacy Markdown/PDF wording and settled
  collapsed sidebar. API mutations: zero.
- Full same/separate-origin fixture suites: pass, 32 scenario groups each.
  Reviewed both evidence files under
  `/tmp/researchpilot-shadcn-browser/{same-origin,separate-origin}/evidence.json`.
  Includes repeated nested Select Escape, mobile drawer-create focus, collapsed
  brand visibility, exact approval retry, settings races, upload retry, three
  viewport sizes and final/history/PDF selection. Browser worker reports Python
  Ruff (`--ignore E501`) and compilation pass. Live literature/artifact checks and
  35 real tab checks also passed in the main validation record.

## Findings not fixed / limits

- Vite reports the standard entry-chunk warning at approximately 582 kB minified
  (181 kB gzip). This is not a build failure. Bundle splitting would be a separate
  performance choice, so the reviewer did not add an unplanned loading boundary.
- The current live Huber task had already failed at code generation before this
  frontend task. UI fixtures validate the pending-approval/PDF contracts without
  approving or executing live science. Frontend review makes no claim that this
  study or a new final PDF was generated.

The nested Select Escape defect is fixed with a successful 20-cycle focused
reproduction and both full browser suites. No unresolved in-scope product defect
remains. Review gate passed; frontend-only rollout and post-deployment health/state
verification remain the main session's responsibility.
