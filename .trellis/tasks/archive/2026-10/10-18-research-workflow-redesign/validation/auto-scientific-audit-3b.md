# Automatic continuation 3b: scientific audit

## Scope and status

This is a read-only audit of automatic run `22c963d8e2ff4a06953a1298b26df3fd`, revision 1. It compares the authoritative stage-09 protocol with stage-10 code, stage-12/13 controlled executions and selection, stage-14 analysis and stage-15 decision. It does not control the run, approve stages, modify generated studies, invoke additional models or execute generated code on the host.

**Audit stopped at the user's direction:** the coordinator reported that the user rejected further comparator trials and model-token expenditure. Live monitoring and scientific acceptance work have stopped; this document preserves the evidence collected so far. It records no completed scientific validation or comparative quality conclusion.

**Pending:** at 2026-10-18T16:28:29.294211+00:00, the run is paused at `knowledge_extract` (stage 06), with 24 calls, 202,417 tokens and zero experiment CPU seconds. Stage 09 has not yet produced an authoritative plan. No experiment or scientific outcome has passed this audit. The latest completed screening execution is `2183f50461ae4b049f339880fbfe28d3`; extraction execution is `6a82402ecef1443d83ffc0b55055996f` (created 2026-10-18T16:26:50.773751+00:00).

The source of run/stage/attempt identity is the read-only SQLite database at `.tmp/redesign-validation/product-frozen-3/auto/data/researchpilot.sqlite3`. Artifact evidence is read from the execution workspace recorded there. Prior-stage files copied into later attempts are dependencies, not independent new executions.

## Prespecified requirements

The exact user study is recorded in `.tmp/redesign-validation/paired-study.json`: a reproducible CPU-only synthetic linear regression comparison of ordinary least squares, ridge and Huber regression under response contamination, using NumPy and scikit-learn only, with no data downloads or GPU.

| Requirement | Audit criterion | Current evidence |
| --- | --- | --- |
| Noise/contamination coverage | Gaussian and heavy-tailed noise crossed with 0%, 5% and 15% response contamination: all six cells | Pending plan/code/results |
| Replication | At least five actual seeds; preserve exact identities/count if the stage-09 plan requires more | Pending |
| Paired comparisons | The three estimators share data, splits and applicable randomness for each replicate | Pending |
| Contamination mechanism | Response contamination follows the plan; feature/leverage contamination is not substituted | Pending |
| Prediction and recovery | Clean-test RMSE and coefficient error follow the approved estimands, including the plan's definition of clean test | Pending |
| Huber sensitivity | Preserve the approved threshold grid, conditions and replications | Pending |
| Uncertainty and negative results | Saved per-seed measurements support reported uncertainty, comparisons and limitations | Pending |
| Actual successful execution | Selected source hashes, output hashes, execution response and measurements agree; failures cannot establish success | Pending |
| Downstream consistency | Refinement, analysis and research decision use the same selected successful experiment | Pending |

The unchanged original hard limits are 128 model calls, 800,000 tokens and 3,600 execution CPU seconds. Model: `gpt-6-astra`; manuscript language: English. Scientific coverage is not inferred from local regression tests or from a successful process exit alone.

## Provenance and limits of the condition

This is a declared continuation with mixed contributing source versions, not a single-version end-to-end trial. Earlier completed stages used core `707e3215f045f0d5ffc5ab6c3128adeddf10c5f419a980e0837b035dbd3cf788`; the continuation uses core `df12a23414ebb80128a1a5c608b95ed85b20413a93998ceddc61dd0bc5db6e19`. The continuation condition manifest is `.tmp/redesign-validation/product-continuation-3b/condition-manifest.json`, SHA-256 `18bd8fb38d05fc79113c0de3cb2dc2e22adc5e2f01d188a888f966e8670b8c75`. Individual stage provenance remains authoritative for the implementation that actually contributed each artifact.

The declared correction preserves approved seeds/conditions and transmits the complete approved protocol to refinement. Test-instance stdout/stderr limits are 1,048,576 bytes per stream. Original costs and budgets remain. See `product-continuation-3b.md` for authorization and exact condition history. The previous baseline remains a separate comparison record.

## Evidence log

- Initial resumed inspection: `knowledge_extract` running; `literature_screen` completed in execution `2183f50461ae4b049f339880fbfe28d3`. No stage-09 plan or measured scientific result exists yet. All requirements remain pending.
- 2026-10-18T16:28:29.294211+00:00: database status changed to `paused` at `knowledge_extract`, with 24 calls / 202,417 tokens / zero experiment CPU seconds. No stage-09–15 execution rows exist. The auditor did not issue any run control action.
- Coordinator clarification: this pause is controlled while correcting host storage accounting for cancelled requests with unknown token use. The stated change retains the reservation for unknown consumption; core `df12…` and the original budgets remain unchanged. A separate host continuation condition will record that change; no stage-09 scientific evidence exists to audit yet.
- Subsequent coordinator instruction: stop live monitoring and scientific acceptance because the user objects to additional comparator trials and token expenditure. Product APIs are reported stopped/paused. No further database polling, model calls, experiments or source edits were performed by this auditor after that instruction; only this audit record was finalized.
