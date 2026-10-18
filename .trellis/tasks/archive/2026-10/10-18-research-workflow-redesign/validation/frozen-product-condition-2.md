# Product validation after code-generation corrections

This is a fresh validation condition, not a continuation relabeled as successful.
The earlier failed automatic/manual studies and original-default baseline retain
their identities, outputs and actual costs. No existing budget is increased.

The core owner froze the implementation after 84 focused passing tests with
implementation SHA-256
`afe0aacefb5f7b9a28bf500633c24a770350e361916943ad4076ce40aa4782a8`
(179 packaged source/resource files). Independent reviewer packaging and actual
research acceptance remain separate checks.

The condition manifest is stored at
`.tmp/redesign-validation/product-frozen-2/condition-manifest.json`, SHA-256
`1351adb7ddfa0f5d53814908219c274bd74ffb23f9e7f51c6e79bdbed2e30c57`.
It records 224 implementation, dependency, harness and study-input hashes.
The test API refuses startup if any recorded file changes. Each scientific stage
also records its own actual core identity. Later fixes require a new declared
condition; they must not silently alter this frozen condition.

Both studies use the original `paired-study.json`: Huber/OLS/ridge regression,
Gaussian and heavy-tailed noise, response contamination 0/5/15%, at least five
matched seeds, clean-test RMSE/coefficient error, threshold sensitivity and
uncertainty. Model is `gpt-6-astra` with fallback disabled, ceilings are 128 model
requests / 800,000 measured tokens / 3,600 aggregate execution seconds. The
unchanged prebuilt CPU image, resource isolation and conservative context
reservation apply to both product and comparator.

Automatic and manual clients use separate test-only API instances (8878 and
8877) and separate SQLite/data directories so a full automatic research run does
not delay manual gates. The manual client explicitly approves every one of the
23 stages, requests the previously prespecified literature/design/outline changes,
checks idempotent replay and rejects implicit approval by resume. It holds the
first gate for an actual API restart before continuing. These are automated test
decisions, not a claim of human scientific peer review.

The original comparator's second condition uses its supported
`experiment.code_agent.enabled=false`; the product retains its corrected compact
CodeAgent. This is a shared-topic/model/resource comparison with a declared
algorithm-configuration difference. The automatic product is the primary output
comparison; manual intervention adds extra research executions and is separately
reported. The original-default failed baseline remains part of the evidence.

Completion still requires real experiments, substantive reviewed/revised papers,
immutable final PDFs, independently checked downloads, isolated reproduction from
the exported package, visual inspection and scientific/layout comparison. Test
counts and stage labels do not establish these outcomes.

## Interrupted validation outcome

The independent installed-wheel audit passed and the full suite passed
300 tests with six third-party deprecation warnings in 162.66 seconds. The
automatic run is `50d2ff0f7b83466d976c4ba4ad1a2be7`; the manual run is
`4a549f7b584c4154ab329b96f650444d`. The manual first gate survived an actual API
restart with identical approval, execution, report and revision identities;
the explicit test client then approved it. The journal retains the assertion.

Both studies were deliberately paused during early literature work after the
reviewer independently reproduced additional measurement-chain defects:

- Stage 13 could select repaired code while recording the failed, pre-repair
  metrics instead of `sandbox_after_fix` metrics.
- Ratio parsing converted zero denominators into numeric zero.
- Refinement ranking did not exclude failed/timed-out execution candidates.

These defects had not yet produced scientific results in these two runs. At the
pause request, the manual ledger had 7 attempted requests / 8,260 measured tokens,
and automatic had 5 requests / 13,142 tokens; final settled ledgers remain the
authority because an in-flight response may still be accounted. No experiment
or paper was produced and neither run counts as complete acceptance. Source
changes require a new recorded validation condition. The next restart follows
the remaining stage-11–23 evidence-chain review rather than only the first fix.
