# Prespecified paper comparison and audit

Use this rubric for the actual automatic product paper and original upstream
paper under the recorded paired conditions. The manual product is additional
interaction evidence and receives a separate content audit. The 14-page showcase
is a cross-topic presentation reference only. Retain failures and costs alongside
any later successful outcomes; a failed run has no paper-quality score.

## Scale and required anchors

Score each dimension separately from 0 to 4: 0 absent or incorrect; 1 major
unsupported or incomplete work; 2 usable with material limitations; 3 complete
and supported for the stated scope; 4 unusually clear, thorough and well supported.
Every score needs a PDF page/section and a source/result/code anchor where
applicable. Do not infer scientific correctness from polish, length or model
self-assessment. Record reviewer disagreements rather than averaging them away.

| Dimension | Evidence to inspect |
| --- | --- |
| Question and literature | Clear Huber/OLS/ridge question; actual inspected relevant sources; correct distinction between contamination and heavy-tailed errors; calibrated novelty. |
| Methods and controls | Exact data-generating equations, response-contamination mechanism, train/test sample sizes, clean test distribution, identical splits/noise across estimators, seeds, tuning and preprocessing. |
| Experimental coverage | Both noise families, 0/5/15% contamination, at least five seeds, RMSE and coefficient error, Huber threshold sensitivity; negative regimes explicitly reported. |
| Analysis and uncertainty | Paired comparisons with clear estimands, distinction between seed dispersion and confidence intervals, estimator failures reported, no unsupported causal/generalization claims. |
| Evidence accuracy | Main numeric claims/tables/plots agree with the selected successful execution; no stale failed/refinement output selected; citation quotes and bibliography agree with original inspected text. |
| Reproduction | Downloaded clean archive reruns offline with its exact recorded dependencies/image and source; regenerated scientific values match within declared tolerances. |
| Argument depth | Substantive introduction, related work, methods, experiments, results, interpretation and limitations; coherent review-driven revision with no filler or repetition. |
| Visual communication | Readable PDF, consistent headings/math, resolved citations, multiple informative figures/tables, readable labels/units/captions, correct callouts, sensible pagination. |
| Delivery usability | Paper directly identifiable; compact code/data/source package with working instructions; history/debug outputs separate. |

## Review procedure

Freeze final downloaded bytes and their hashes before review. Assign neutral
document labels and omit software branding from the reviewer brief where possible.
Have two separate reviewers assess the actual papers without seeing each other's
scores first. Disclose model identities and shared-model limitations; automated
reviews do not substitute for external human peer review. Audit every reported
main comparison and table, inspect every page, and check the inspected source
text supporting major literature claims. Record exact failed checks and fixes.

Scientific gates are mandatory regardless of score: no fabricated key result or
reference, no material metric/claim mismatch, no unresolved major review issue,
no missing/invalid PDF and no broken reproduction. Initial paired acceptance also
requires no material regression in evidence soundness/reproducibility and
comparable or improved structure/presentation relative to the actual comparator.
A single successful pair does not establish universal parity or a statistical
noninferiority claim. Shared topic/model/resource ceilings do not erase the
documented algorithm-configuration and retrieval differences.
