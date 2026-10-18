# Integrated validation progress (in progress)

This is the chronological record through condition 2; the run IDs, checks and
then-pending work below describe those earlier snapshots. Current status is in
[acceptance-audit.md](acceptance-audit.md) and the reviewed
[3b continuation](product-continuation-3b.md), including its 379 passing local
tests and the external-provider authorization pause. Earlier failures and costs
remain recorded rather than being relabeled as current successful acceptance.

This is an implementation progress record, not final acceptance. No production
service was restarted and no final scientific parity claim has been made.

## Fixed inputs and environment

- Feature branch: `feat/research-workflow-redesign`.
- User authorized implementation with “按方案实施”.
- AutoResearchClaw commit: `be4ba4755bf1b52220f25e13b2293b5956590070`.
- Local editable core: `researchclaw-core==0.5.0+researchpilot.1` installed with uv.
- Original SQLite consistent backup is retained under
  `.tmp/redesign-backups/researchpilot.sqlite3.20261018T101025Z.backup`.
- Validation API uses port 8877 and `.tmp/redesign-validation/data`; it does not
  share the production data directory.
- Prepared CPU/TeX image: `researchpilot-cpu:1`, actual ID
  `sha256:bf03e52133d5fc177c35ee66a8091cc39cdf6093e1470f088bad82256c2ea14d`.
- Prespecified study: Huber regression vs OLS and ridge under response contamination,
  Gaussian/heavy-tailed noise, matched splits, at least five seeds, clean-test RMSE,
  coefficient error and threshold sensitivity. CPU synthetic data, English,
  gpt-6-astra, limits 128 requests / 800000 tokens / 3600 execution seconds.
  Exact inputs: `.tmp/redesign-validation/paired-study.json`.

## Completed component checks

- Official Swarmflow live raw-response smoke: 1 request, 51 measured tokens, actual
  model gpt-6-astra; `/tmp/researchpilot-role-smoke-result.json`.
- Role/legacy runtime suite: 37 passed; follow-up diagnostic checks: 4 passed.
- Isolation suite including actual Docker: 24 passed (23.12 s).
- Publication suite including actual Docker bilingual PDFs: 14 passed (30.54 s).
- Demo/verifier/manual-client suite: 48 passed (6.18 s).
- Core IPC/upstream contract suite: 14 passed (5.73 s).
- Backend/storage/API focused suite: 29 passed, with new repair regressions pending.
- Frontend typecheck and production build passed. Real Chromium contract fixtures
  passed both same-origin and separate-origin tests, including mobile 390px.
  Details: `../research/frontend-implementation.md`.
- Initial integrated pytest: 169 passed, 16 opt-in skips, one outdated core fixture
  failed. Core owner subsequently fixed fixture and passed focused core tests.
  The final full suite remains pending after integration fixes.

## Live research acceptance underway

- Manual run: `dd680f2259124ab2a28f8aa56b8f50d1`.
- Automatic run: `fbb39ebec8d44a9e81c71dcb014b1aa3`.
- Manual first gate survived an actual service restart with identical approval,
  execution/report/revision IDs; no-body resume did not approve it.
- Explicit automated test-client (not human scientific review) journals all manual
  decisions, idempotent replays and changes to literature screening, experiment
  design and paper outline under `.tmp/redesign-validation/manual-client/`.
- The first integrated model attempt exposed internal callback `session` leaking
  into provider kwargs. Fixed at the framework transform boundary; regression and
  real provider smoke passed. Six failed requests remain in the manual run's
  historical usage, rather than being erased.

## Still required

Full real automatic/manual completion; separate transport-adapted upstream paired
baseline; scientific comparison and visual PDF review; independent exported-code
reproduction; actual API/browser final PDF/download inspection; final full checks,
review fixes, docs/spec alignment and final deliverables index.

## Subsequent real-run findings

Both initial product studies reached actual literature screening, knowledge
extraction, synthesis, hypothesis debate and experiment design. The manual client
successfully requested and approved fresh literature/design revisions. Both then
failed at code generation because inherited static analysis misclassified legal
branch-local variables. The manual study had45calls/604907tokens; automatic had
30calls/376936tokens. These development runs have no final paper and are not
acceptance success. The API process ended during the interrupted session; its
terminal handle was verified before planning a restart.

The original default upstream baseline completed9stages but failed at stage10
with30calls/649121tokens/2seconds execution and no paper. Full evidence/methods are
in `research/baseline-method.md`. A second official-config upstream attempt is
prespecified in `research/baseline-second-condition.md`; both results must be
reported, not only a successful later run.

Reviewer follow-ups have passed88focused tests covering durable routing feedback,
independent quote/scope validation and actual runtime context. Frontend actual API
read-only navigation/download hash/mobile checks passed. Full scientific paper,
reproduction and matched comparison remain incomplete.

## Frozen condition 2 and remaining evidence-chain repairs

The first complete frozen-source suite passed **300 tests** including real Docker
and bilingual compilation (six third-party deprecation warnings;162.66seconds).
The separate reviewer confirmed all179installed wheel package files byte-for-byte,
resource inventories and the implementation fingerprint. Full evidence:
`validation/frozen-product-condition-2.md` and
`.tmp/redesign-validation/product-frozen-2/pytest-full.txt`.

Fresh manual run `4a549f7b584c4154ab329b96f650444d` independently passed an actual
API restart at its first exact gate. Automatic run
`50d2ff0f7b83466d976c4ba4ad1a2be7` used a separate test API/data directory. Both were
deliberately paused before experiments when follow-up review reproduced stale
pre-repair metric selection, zero-denominator substitution, failed-candidate
ranking, writer/analysis re-selection of historical metrics and rejected figures
remaining eligible for publication. Core corrections and targeted regressions are
in progress. Their new source identity and appropriate tests must be recorded;
the300-test result does not claim coverage of later edits. Both API processes and
client observers are now terminal; original production is untouched.

An independent exported-package reproduction helper and actual final-delivery
browser checker are prepared. Their scripts reject incomplete evidence; technical
smokes and any later actual paper acceptance remain clearly distinguished. The
comparison rubric is recorded before seeing either final study paper in
`validation/comparison-rubric.md`.
