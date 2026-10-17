# ResearchPilot quality review

Scope: backend/runtime, science tools, API/storage contracts, frontend integration,
real research output, bundle export, and presentation workflow. Code and live-run
checks passed on revision 5. The Chinese competition deck is still being rendered;
full task acceptance remains pending its final artifact review.

## Findings fixed

- `backend/researchpilot/tools/manuscript.py`: numeric checks preserve signs,
  convert percentage tolerances to fraction units, scope percentage-point units
  to the same clause, and accept values rounded to the precision shown. Regression
  tests reject unsupported values while accepting the measured `0.0513` spread.
- `backend/researchpilot/agents/runtime.py`: the writer receives all saved
  per-seed measurements and condition summaries, persists the exact prompt
  evidence and generated sections, and grounds reproduction statements in saved
  experiment code and pinned requirements.
- `backend/researchpilot/agents/runtime.py`: review receives all compact per-seed
  rows, aggregate summaries, split/protocol/execution records, saved reproduction
  excerpts and figure provenance. It reports that figure pixels were not sent to
  the text-only reviewer.
- `backend/researchpilot/agents/runtime.py`: export metadata distinguishes draft
  generation, completed/passed review, required revision and human review. A
  valid review that requires revision can produce an honestly labeled draft.
- `backend/researchpilot/agents/runtime.py`: analysis CSV artifacts are typed as
  `results_csv`, which lets the API manifest and deliverable verifier enforce the
  exported results contract.
- `backend/researchpilot/tools/manuscript.py`: the result table paginates as a
  `longtable`; the figure is separated from prose and references with page breaks.
  PDF regression checks inspect layout logs and extracted page ordering.
- Earlier fixes documented from failed runs remain covered: signed-literal and
  percentage validation, nonempty CSV metrics, research-scope rejection, truthful
  human-review waits, unique artifact registration, train-only preprocessing,
  intervention invalidation, and KNN distance limitations.
- `.trellis/spec/backend/research-contracts.md` now documents callback boundaries,
  complete writer/reviewer evidence, review limits, export review states, numeric
  unit scoping, and PDF figure placement.

## Findings not fixed

- Full-text support for the six cited works was not available. The manuscript
  distinguishes abstract/metadata evidence from claim support, and the export
  manifest correctly sets `claim_support_verified=false` and
  `requires_human_review=true`. The draft does not claim a systematic review or
  verified full-text support.

## Verification

- Live run: `805a18a8cfcd464f9d4c2b51c1f64e96`, revision 5, completed with
  `gpt-6-astra`, 16 model calls, 295,776 tokens, and 15 CPU seconds. Review reports
  72 raw measurements, 24 matching condition summaries, six metadata-resolved
  citations, no unsupported numeric literals, and no required changes.
- `.venv/bin/ruff check backend tests scripts`: passed.
- `.venv/bin/pytest -q`: final run after presentation changes passed all 58 tests in 14.72 seconds; Ruff also passed again.
- `npm --prefix frontend run typecheck`: passed.
- `npm --prefix frontend run build`: passed.
- `.venv/bin/python scripts/verify_deliverables.py
  deliverables/demo/805a18a8cfcd464f9d4c2b51c1f64e96`: passed; 46 valid API
  artifacts, 47 ZIP members, 72 measurements, six sources, valid PDF, matching
  checksums, and no credential findings.
- Delivery independently extracted the downloaded ZIP and reproduced all 72
  deterministic result rows and 24 summaries in a fresh Python 3.12.3 environment.
- Browser checks reported by the coordinator passed for nine desktop/mobile
  states, live interaction, image/PDF/ZIP downloads, and no console errors or
  horizontal overflow. The seven-page PDF was visually reviewed with no reported
  overfull boxes or missing-glyph errors.
- Chinese competition PPT: 12 slides rendered to PDF. The initial visual pass found a cropped intervention screenshot, which was corrected. The final two-curve chart uses saved means, retains the negative sample-size result, and remains editable. Coordinator independently inspected final slides 6 and 9; presentation-owner complete-deck review is recorded in the final delivery evidence.
