# ResearchPilot validation record

Final acceptance is grounded in the live saved run, downloaded bundle,
independent reproduction, actual browser behavior and rendered presentation.
The historical failures below remain part of the evidence.

## Environment

- Linux aarch64, Python 3.12.3, four logical CPUs; official openJiuwen 0.1.19.
- Main run: `805a18a8cfcd464f9d4c2b51c1f64e96`; actual model `gpt-6-astra`.
- ResearchPilot API 8765, Vite 5173; unrelated port 8000 service was preserved.
- Playwright Chromium, XeLaTeX, LibreOffice Impress and pdftoppm used for actual checks.
- Network/server/browser tests require the authorized host environment; the isolated
  sandbox cannot reach these services and is not a valid service-health probe.

## Live scientific evidence

Wine: 178 rows, 13 features, three classes. Two classifiers, two imputations,
two training fractions, three added missingness rates and three seeds produce
72 measured runs and 24 condition summaries. Three 25% stratified holdouts each
contain 45 rows; corresponding full training pools have 133 rows and nested
half-training subsets have 66 rows. Preprocessing fits only on training data.

A real intervention added KNN imputation to the initial median-only plan in
revision 2. This plan revision and its downstream artifact invalidation remain
in the durable run record. KNN distance uses original feature scales, a disclosed
limitation. Reported timings combine fitting and prediction; there are no
separate fit/predict measurements or significance tests.

Saved experiment result SHA-256:
`578086628f71da2a8eee03830e1ff9c27994e58900d53857d72ecf91e4e18e53`.
The original result is preserved during writing-only recoveries.

## Real browser behavior

Evidence files are under `deliverables/validation/`:

- `browser-controls.json`: actual run creation, live pause/resume and queued
  cancellation with zero model calls; no browser page errors.
- `human-checkpoint.png`, `human-reply.json`: real native Swarmflow checkpoint,
  matching correlation-ID response and continuation through the UI.
- `writing-recovery-before.png`, `writing-recovery.json`: failed-run recovery
  through the UI, audited budget increase preserving usage and new revision.
- Desktop 1440px and mobile 390px views checked without page-wide overflow.

## Historical integration failures and corrections

1. Run `46f32c74d11144b49560f6431897acff` retrieved six genuine source records,
   executed CPU experiments and accepted an intervention, then failed on a
   SQLite projection (`runs.id` versus `run_id`). It also exposed stale in-flight
   artifact registration. Both were fixed with regression tests. Failed run
   snapshots remain in `deliverables/demo/46f32c74d11144b49560f6431897acff/`.
2. Main run revision 2 completed all 72 measurements, but writer input truncation
   caused incomplete prose and review exhausted its stage budget. The run stayed
   failed. Complete compact writer evidence replaced JSON-prefix truncation.
3. Revision 3 produced a materially accurate paper but review schema retries
   consumed more tokens than the configured total. Recorded usage remained honest:
   210,438 tokens, 12 calls, 15 CPU seconds. Response-event accounting, request and
   output bounds, and pre-request token checks were added. The browser budget
   control's native numeric-step mismatch was also fixed.
4. Revision 4 completed the workflow with 247,834 tokens / 14 calls, but final
   checks rejected acceptance: a valid rounded SD `0.0513` was falsely flagged,
   review lacked individual rows for per-seed assertions, and CSV artifacts were
   mislabeled `evidence_json`. Its review explicitly requested revision; a completed
   workflow is not scientific approval. Its interim bundle/snapshot were preserved
   locally under `deliverables/archive/805a18a8cfcd464f9d4c2b51c1f64e96-r4-interim/`.
   Producer/checker fixes and another genuine writing/review revision are required.

Earlier diagnostic files are preserved byte-for-byte in `diagnostics-history/`.
No failed attempt was edited into a successful result, and no output used an
offline fixture in place of the authorized live model.

## Reproduction and release gates

A fresh minimal Python environment has reproduced all 72 deterministic rows and
24 summaries from copied revision-2 inputs with isolated Python and no model
credentials. Timing fields naturally differ. See `reproduction-validation.md`.
Final acceptance additionally requires repeating this from the downloaded ZIP.

Code checks currently include Ruff, Python tests, frontend TypeScript and production
build. Full final code/artifact review is recorded in `quality-review.md`.

The historical pre-release blockers above were resolved in revision 5 and the final checks below.

## Final live revision 5

The run completed all eight stages using `gpt-6-astra`, with 16 total provider
calls, 295,776 recorded tokens and 15 recorded experiment CPU seconds. Usage is
cumulative across the original execution and recovery revisions, not a fresh-run
cost estimate. No provider fallback was needed for this main run.

- Numeric validation: zero unsupported Results literals, 24 complete table rows.
- Review: numerical consistency and citation identity pass; no required changes.
  Literature claim support remains unverified without full texts, so human review
  is explicitly required. The export manifest separates these flags from workflow
  completion and draft generation.
- PDF: seven pages, compiled with XeLaTeX, no overfull boxes or missing-glyph
  warnings. All pages visually inspected; longtable and final figure/bibliography
  are readable and correctly ordered. Contact sheet:
  `deliverables/validation/paper-contact-sheet.png`.
- Actual browser: five desktop views at 1440px and four mobile views at 390px,
  no horizontal overflow or page errors; final result and manuscript images load.
  Actual PDF and ZIP downloads succeeded. See `final-browser.json` and run-local
  screenshots in `deliverables/demo/805a18a8cfcd464f9d4c2b51c1f64e96/`.
- Download verifier: passed 46 valid artifact entries and 47 ZIP members, with
  matching checksums, JSON/CSV measurements, 72 rows, six verified metadata
  records, valid PDF, and no configured credential matches.
- Independent reproduction: a fresh minimal Python 3.12.3 environment installed
  from the exported pinned requirements reproduced the extracted downloaded ZIP.
  All deterministic fields in 72 individual rows and 24 condition summaries match
  exactly; elapsed timings are excluded. See `reproduction-validation.md`.

## Presentation and final code gate

- Final Chinese deck: `deliverables/competition/ResearchPilot_参赛展示.pptx` and
  its 12-page PDF preview. Both real screenshot evidence and editable native
  charts come from the final snapshot. The intervention screenshot is shown at
  its original aspect ratio after render review; the sample-size chart displays
  both measured curves and explicitly includes the negative result.
- Final full code gate after presentation updates: 58 tests passed in 14.72s;
  Ruff passed. Frontend typecheck and production build also passed.
- Source ZIP: `deliverables/competition/ResearchPilot_源码.zip`; contains source,
  tests, docs and dependency locks, excluding credentials/dependency installs and
  runtime datasets. All 166 members of the source/PPT/result ZIP containers were
  scanned against the configured API key, with zero matches and no `.env` files.
- The scope remains local CPU tabular classification. Bibliographic metadata
  verification is distinct from full-text support, and human scientific review
  remains required. No external publication or competition submission occurred.

All AC1–AC9 delivery criteria are met; scoped local commits and Trellis archive
complete the project bookkeeping.
