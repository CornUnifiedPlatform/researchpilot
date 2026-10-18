# Second paired condition: configuration investigation

Status: coordinator authorized the second condition on 2026-10-18 and execution
started in `.tmp/redesign-validation/baseline-plain-codegen/` after source,
transport and full configuration hashes were recorded. It ended with a budget
admission failure at Stage 14; see the final outcome below. The first baseline,
source and transport records remain
unchanged in `.tmp/redesign-validation/baseline-harness/`. Its failure remains
part of the comparison, not an invalid trial to discard.

## Supported upstream switches

The pinned original `researchclaw/config.py:457` declares `CodeAgentConfig`, and
`config.py:1483` parses each switch from `experiment.code_agent`. These are
supported upstream configuration fields, not changes to scientific source.

| Configuration | Actual behavior | Remaining work |
| --- | --- | --- |
| `enabled: false` | Stage 10 takes its ordinary single-shot code generation branch instead of the optional advanced CodeAgent. | Stage 10 syntax/import repair, deep validation, code review and topic alignment remain; stages 11–23, actual execution/refinement, writing, peer review and publication remain. |
| `enabled: true, architecture_planning: false` | Skips the large blueprint call. With no blueprint, CodeAgent selects its existing single-shot generation path. | CodeAgent execution repair, optional hard validation and review remain, followed by Stage 10 outer validation/alignment. |
| `sequential_generation: false` alone | Uses single-shot code generation but still creates and supplies the blueprint when architecture planning is enabled. | Does not eliminate the 50,813-character blueprint seen in the first trial. |
| `hard_validation_max_repairs`, `exec_fix_max_iterations`, `review_max_rounds` | Bound the corresponding optional CodeAgent loops. | Do not control the outer Stage 10 repair loops. Setting checks to zero would change validation, rather than merely avoid architectural overhead. |

Source anchors in the original package:

- `pipeline/stage_impls/_code_generation.py:615`: optional CodeAgent branch;
  `:719`: ordinary model generation; `:805`: per-file validation and repair;
  `:986`: outer deep validation; `:1085`: ordinary-path code review; `:1203`:
  topic alignment. Its five syntax/import repair attempts are hardcoded at
  `:245`, not a `CodeAgentConfig` setting.
- `pipeline/code_agent.py:198`: phase selection; `:283`: blueprint call;
  `:946`: single-shot generation with execution repair; `:968`: execution repair.
- `prompts/shared.py:901`: blueprint prompt. The five-file maximum, 20-line class
  minimum, per-condition classes and method pseudocode are prompt requirements,
  not exposed configuration. Blueprint and per-file output limits are hardcoded
  as 8,192 in `code_agent.py:308` and `:546`. There is no supported numeric
  blueprint-length or module-count knob in the inspected pinned configuration.

Recommendation: use `experiment.code_agent.enabled=false` in **both arms** of a
separately named second pair, retaining the same topic/model/resource ceilings
and all 23 stages. It removes the optional multi-phase generator that dominated
the first failure while preserving the original ordinary Stage 10 research
path. Preserve all other prespecified differences/defaults unless the
coordinator records a further change before execution. Use a fresh harness and
ledger directory so first-run receipts cannot be overwritten. This is an
alternative supported configuration, not evidence that upstream defaults
succeeded. Its ordinary path still contains the known original static-check
false positives and can fail; do not patch them in the original comparator.

### Coordinator's selected condition

The coordinator selected the supported `enabled=false` upstream baseline while
retaining the product's compact 2–4 module CodeAgent. This intentionally differs
from the initial recommendation to disable it in both arms. The pair has the
same topic, model and 128-call / 800,000-token / 3,600-second resource ceilings;
it is **not** an identical algorithm-configuration comparison. All other
baseline scientific settings remain those of the first original run. Source
and configuration hashes are in `condition-manifest.json`, with the full
credential-free configuration in `original-config-prespecified.json` and the
frozen question/limits in the new directory's `paired-study.json`.

The second run's budget-ledger ID is `c885c5a0a6074211a8eb2e0f5b0488d0` and attempt
ID is `5a5779529aba4dec869ebd4732f2c626`. It started at 2026-10-18 15:18:22 UTC.
The runtime verifies all 354 original source files and all recorded condition
files before any provider call; the child verifies its normalized full config
against the recorded preset before calling the original pipeline.

A preceding connection-only startup at 15:17:27 UTC used the ordinary sandbox,
which cannot resolve the external provider. It failed before any model response
with three attempted requests and zero tokens. Its budget-ledger ID
`af5fdd58bf6946c099508580181832b0`, workspace, and
`invalid-network-preflight-*` records remain preserved and excluded from the
scientific comparison. The authorized real run uses network-enabled parent
transport/public literature access; generated execution remains offline Docker.

### Observed execution and selection limitations

The second run reached Stage 14 after ordinary Stage 10 generated a compact
three-file experiment. Stage 9 specified 10 paired seeds and all requested
noise/contamination/threshold comparisons. However, the six Stage 12/13
execution receipts (43, 47, 49, 51, 53, 55) all returned `returncode=-1`,
`output_limit_exceeded=true`, `timed_out=false` with stdout capped at 65,536
characters. This is the shared execution transport's stdout limit, not an
upstream algorithm-specific resource condition. No execution completed
successfully. Stage 12 nevertheless wrote `status=done` while its `run-1.json`
correctly recorded `status=failed` and retained metrics parsed from partial
stdout. Original Stage 13 selected a failed candidate and Stage 14 merged
partial metrics from it. These original behaviors remain unchanged. After a
research-decision rollback, this first cycle was moved to `stage-13_v1/`.

The selected `stage-13/experiment_final/{main,models,reporting}.py` hashes match
receipt 49 exactly, the failed first refinement repair. Its source declares
`SEEDS = [0, 1, 2]`, below both the question's minimum five seeds and the
ten-seed design. Its actual container saved `results.npz` before reporting:
arrays contain 8 methods × 12 regimes × 3 seeds × 4 metrics, 288 completed and
converged fits, all 1,152 metric values finite. Thus some actual numerical work
exists even though the process was terminated while printing; it would be
incorrect to claim no measurements were computed. It would also be incorrect
to call this a successful complete study meeting the specified protocol.

Original `refinement_log.json` records `best_metric=3.109898659`,
`best_version=experiment_v1/`, and convergence after three iterations. The
selected value comes from a particular seed/regime in truncated stdout, not
a valid common aggregate over the complete study. Stage 14 logs merging 132
metrics from that refinement. Its manuscript must be inspected for whether
claims acknowledge this selection/coverage failure. A generated PDF would not
remedy it.

The original runtime issue detector also treated a limitations sentence ending
in “Incomplete aggregates are NaN, not dropped” as a NaN result, causing repair
prompts. The abbreviated log showed only its initial “response contamination”
text. This live record does **not** establish that the substring in
“contamination” alone caused the warning: the complete sentence contains a
standalone “NaN”. Do not overstate that root cause.

### Seed-protocol investigation requested during the live run

The reduction to three seeds comes from original prompt instructions, **not**
from the injected immutable execution harness. Original
`experiment/harness_template.py` implements time tracking, finite-value checks,
metric printing and JSON finalization; it contains no seed count setting or
seed loop. `experiment/docker_sandbox.py:251` only copies that harness into the
project. The baseline's first Stage 10 code retained `list(range(10))` and
printed that it followed the prespecified experiment-plan seeds.

The conflicting instructions are explicit in the pinned upstream source:

- `prompts/shared.py:864`: the `iterative_improve` sub-prompt says “You MUST use
  exactly seeds = [0, 1, 2] (3 seeds minimum).” Original Stage 13 renders that
  sub-prompt at `pipeline/stage_impls/_execution.py:1105`, alongside a plan
  anchor truncated to 4,000 characters. Actual model receipt 46 contains both
  the ten-seed plan/current code and this contradictory mandatory command.
  Its generated refinement explicitly prints “SEEDS: [0, 1, 2]; explicit
  override of original ten-seed plan”.
- `prompts/ml.py:629`: ordinary `code_generation` also says to hardcode
  `SEEDS = [0, 1, 2]`; the same template separately requires at least five
  seeds at `:621` and `:843`. These are internally conflicting defaults.
- `prompts/shared.py:420`: reusable `multi_seed_enforcement` block demands
  exactly three seeds and gives that implementation pattern. Stage 10 injects
  this block at `_code_generation.py:352` when its complexity conditions hold.
- No seed-count field appears in original `config.py`; there is no supported
  `experiment.seeds=10` numeric setting to correct all these instructions.

There is a supported configuration route for an **explicit customized-prompt
condition**: `PromptsConfig.custom_file` (`config.py:683`, YAML parser `:1011`)
is passed into `PromptManager` by `pipeline/executor.py:654`. Its YAML loader
(`prompts/manager.py:166–177`) accepts `stages`, `blocks` and `sub_prompts`.
`export_yaml` at `:310` exports complete defaults, allowing their exact original
text to be preserved while replacing only conflicting seed instructions in:

1. `stages.code_generation.user`;
2. `blocks.multi_seed_enforcement`;
3. `sub_prompts.iterative_improve.user`.

An override would need to retain original placeholders and full remaining
instructions, require the experiment plan's seed list and the user's minimum,
and fail/report an unmet resource requirement instead of silently shrinking
the study. This is an upstream-supported customization capability, not an
unchanged default, and not a deterministic guarantee of model compliance.
Actual output seed coverage still needs independent inspection.

`extra_prompts` alone is insufficient: `manager.py:229` appends it only in
`for_stage`; `sub_prompt` at `:276` does not consult extras. Adding an
`iterative_refine` stage hint therefore does not replace the offending
`iterative_improve` sub-prompt. This investigation changed no live configuration,
issued no new provider request, and did not start a third trial. Any later
stdout-limit change (for example, finite 1 MiB in both arms) would require a
new declared shared transport condition; the current 65,536-character limit
remains unchanged for this trial.

Minimal prospective override plan (not applied): export the original prompt
bank, then create a YAML containing only the three keys above with their full
original values. In `stages.code_generation.user`, replace the contradictory
seed paragraph at `ml.py:620–632` and the eight-condition shrinking paragraph
at `:602–607`. In `blocks.multi_seed_enforcement`, replace the fixed three-seed
requirement/example and budget-reduction instruction at `shared.py:424–449`.
In `sub_prompts.iterative_improve.user`, replace the fixed-seed and condition
cap paragraphs at `shared.py:863–872`. The replacement contract for all three
is: execute every approved-plan condition and seed, preserve paired random
streams, respect the user's minimum, report each condition/seed and valid
aggregate, and report infeasibility without silently removing seeds/conditions.
Retain all original placeholders and all other text. Seed examples should refer
to `approved_seed_list`, not invent a new default count. Verify rendered prompts
and exact original-versus-override diffs without any provider calls before a
future condition is approved. The current baseline has no such file configured.

The stdout/stderr limit is already parameterized, without changing scientific
source: `Settings.execution_max_output_chars` defaults to 65,536 in
`backend/researchpilot/config.py:49`; `GeneratedExecutionService.__init__`
reads it at `tools/generated_execution.py:94` and permits 1,024 through
1,048,576 inclusive at `:101`. A future paired harness can use
`dataclasses.replace(Settings.load(), execution_max_output_chars=1_048_576)`
for both arms and freeze that value in its condition. The name says “chars”
but `_command` counts raw bytes separately for each stdout/stderr stream
(`generated_execution.py:174–190`), caps capture, flags overflow and terminates
the command (`:204–223`). Thus the accurate contract is **a finite byte limit
per stream**, not a combined total-character limit. `Settings.load()` currently
does not read an environment variable for this value; assigning a guessed
environment variable would have no effect. No limit was changed in this run.

## Final second-trial outcome

The second trial ran from 2026-10-18 15:18:22 to 16:07:55 UTC (2,973.5 seconds).
It completed stages 1–15 once, then followed the original `refine` decision back
to Stage 13. After another refinement cycle it stopped during the second
Stage 14 analysis with `token_budget_exhausted`: the complete next context
could not be reserved. Actual accounting is 55 provider requests, 741,502 tokens
and 87 seconds of aggregate isolated execution; 58,498 actual tokens remained
under the unchanged conservative admission policy. This is not a provider
context-window error. All original-source and declared-condition hashes matched.

Across both cycles there were 14 experiment execution requests: 10 exceeded
the shared per-stream output limit, three failed with runtime exceptions and
one returned zero. The successful execution (receipt 102) produced a compact
3,853-character report with three seeds, so it still did not meet the requested
minimum. It was not selected. The final second-cycle project hash matches
receipt 98, which failed at the output limit; its selected metric is
`2.81314744`. The first-cycle selected project matches failed receipt 49.
`execution-selection-audit.json` preserves both project hash sets, matching
execution identities, actual return/overflow status and safe inspection of
saved numeric arrays. Plotting executions are counted separately from these
14 scientific executions.

No writing stage or paper PDF was reached. `baseline-result.json` records the
terminal result, 297 hashed workspace files, all execution/compilation receipts,
actual model usage and `independent_scientific_review=failed`. The failed
baseline is useful diagnostic evidence, but provides no manuscript-quality
comparison and cannot satisfy the paired-paper acceptance criterion. The
separately prepared third condition has no paid execution as of this report.

Both ordinary and advanced original paths contain a generic synthetic fallback
when model output cannot be extracted. An upstream `done` status therefore does
not establish task success. Independent inspection must reject unrelated
fallback measurements, missing experiments or manuscript/PDF inconsistencies.

## Token reservation investigation

Installed packages include `tiktoken==0.14.0`, `tokenizers==0.23.3`,
`transformers==5.20.1`, `openai==3.33.0` and `openjiuwen==0.1.19`.
`tiktoken.model.encoding_name_for_model("gpt-6-astra")` raises `KeyError`.
`gpt-5.6-sol` resolves to `o200k_base` solely through the broad `gpt-5` prefix
mapping; that is not a verified mapping for the configured provider alias.
Known available encoding names include `cl100k_base`, `o200k_base` and
`o200k_harmony`, but availability does not establish which one the provider
uses. Loading `o200k_base` attempted a download because its vocabulary was not
cached; the sandbox DNS request failed. No dependency or encoding was fetched.

The current role adapter reserves UTF-8 message bytes plus 64 tokens per message
and 2,048 chat-framing tokens, then requested output. It records only actual
provider usage as consumed tokens and releases reservations on completion.
The first run's ledger has 30 requests, 29 completed response receipts,
649,121 measured tokens, no unfinished reservations and no response exceeding
its full reservation. Thus 150,879 tokens remained unconsumed when the next
complete context was refused. This is a conservative admission failure, not
evidence of an actual provider context-window error or all tokens being spent.

The 17 successful Stage 10 calls sent 2,112,951 message bytes, reported 479,835
prompt tokens and 66,745 completion tokens. The roughly 4.4 bytes per prompt
token ratio describes these observations only. Dividing future byte counts by
this ratio, using characters/4, or substituting a guessed tokenizer would not
prove an upper bound and would weaken the hard budget.

Provider completion usage also exceeded requested `max_tokens` in several
receipts: for example, 10,341 versus 8,192 (receipt 33), and 11,171 versus 4,096
(receipt 50). All full reservations still covered actual usage in this trial,
but the response accounting alone does not prove that the provider honors the
requested completion cap for this alias. A tighter reservation would require
verified provider tokenizer/chat-framing and output-limit semantics, including
any reported reasoning usage. A token-count API, if supported, could supply
authoritative input accounting; none has been established here. Do not change
the model, add a provider call or raise budgets silently to explore this.

Recommendation: keep the current conservative guard for the proposed second
pair and reduce optional architectural overhead through supported configuration.
Keep the unused-budget admission limit explicit in comparison reporting. No
role-executor code or budget ceiling was changed during this investigation.

## Coordinator decision before second execution

Proceed with a second **upstream** run using the official
`experiment.code_agent.enabled=false` configuration. Preserve every other scientific
stage, original ordinary code-generation/validation/review path and original
publication behavior. Same prespecified regression topic, English, gpt-6-astra,
128 requests / 800000 tokens / 3600 seconds, same offline CPU image/resources.
Use a new isolated directory/ledger and retain the first failed default run.

The product arm keeps its corrected CodeAgent default with compact 2–4-module CPU
architecture planning. This is an explicit **algorithm/configuration difference**,
not an identical-configuration pair. The comparison asks whether the resulting
product delivery meets the complete original scientific/paper workflow under the
same question/model/resource ceilings; it must disclose both the failed upstream
default attempt and the second official-config attempt. It cannot establish general
noninferiority or claim that optional CodeAgent settings are equivalent.

No existing budget is increased, no tokenizer estimate is weakened, and no baseline
scientific output may be manually repaired. A second failure remains a failure;
transport-test PDFs cannot substitute for a research manuscript.
