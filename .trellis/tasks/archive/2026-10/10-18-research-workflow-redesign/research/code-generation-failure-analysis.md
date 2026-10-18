# Bug analysis: valid generated code exhausted repair budgets

## 1. Root cause category

**D — test coverage gap; E — implicit assumption.** The inherited
`check_variable_scoping` treated AST traversal order and increasing source line
numbers as proof that a load executes outside its assigning branch. Valid
same-branch uses and assignments covering both branches were therefore classified
as critical UnboundLocalError defects. The integrated manual run reached stage10
with 604907 tokens used, automatic run with 376936, and both failed. The original
upstream comparator independently reproduced this behavior and later stopped at
649121 measured tokens before generating a paper.

A second contract defect amplified the error: repair response extraction could
interpret an explanatory code snippet as a complete replacement module. The
baseline's main.py was overwritten by a snippet using undefined `actual_json`.
A third durability defect meant the product's CodeAgent kept generated files and
model receipts in memory until successful completion; failure left logs but little
reusable scientific work.

## 2. Why initial checks missed it

The early scientific fixtures exercised stage entry, transport, budget and failure
handling, but did not test realistic Python branching in generated projects.
Increasing the repair count would only repeat the false diagnosis. Automatically
inserting `name=None` suppresses one symptom while changing numerical semantics.
Ignoring every static warning would also hide the automatic run's separate real
cross-file import mismatch (`OLS` absent from `robustness.py`).

## 3. Prevention mechanisms

| Priority | Mechanism | Action and evidence status |
| --- | --- | --- |
| P1 | Control flow | Analyze definite assignments along reachable branches, including early exits and parameters; core owner implementing. |
| P1 | Repair contract | Accept explicit complete named replacements; reject explanations/snippets that destroy module interfaces; core owner implementing. |
| P1 | Durable attempts | Persist generated checkpoints and actual request/response receipts before validation and on failure; retain failed identity, never promote as successful. |
| P1 | Regressions | Use same-branch/both-branch safe cases, genuine missing assignment, nested scopes and actual saved cross-file mismatch. |
| P2 | Resource fit | Plan 2–4 focused CPU modules, preserving all experimental conditions and measurements; avoid unnecessary software framework boilerplate. |

## 4. Systematic expansion

Audit the inherited auto-fixer and every code-repair path, not only the first
validator call. Review generated execution outputs for actual metrics: exit code
zero on a snippet is insufficient scientific success. Keep the original baseline
unmodified so its defects remain attributable. New product attempts must record
new implementation fingerprints; old failed attempts and their consumed budgets
remain truthful history.

The comparator's 800000-token hard limit was not numerically consumed: it stopped
when its next complete context could not fit a conservative input reservation.
Token estimates, reservations and measured usage must be reported distinctly.
No existing run budget was silently raised.

## 5. Knowledge capture

The backend workflow spec records semantic-preserving static validation, explicit
repair contracts, durable failed work, and independent evidence of actual runs.
This analysis is implementation evidence; final passing regressions and real
research/PDF completion are still required before acceptance.
