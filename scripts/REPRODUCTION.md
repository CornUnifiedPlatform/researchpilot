# Independent final-package reproduction

This is an acceptance tool, not a research engine. Use an actual completed run's
HTTP-downloaded `bundle.zip`. Never point it at an original attempt directory or
edit scientific results to make a comparison pass. The package supplies all study
code, inputs, entry-point arguments, recorded Python and pinned requirements.

1. Verify the downloaded publication with `verify_deliverables.py`. This checks
   its current PDF, sources, citations, measurements and hashes but does not rerun
   experiments.
2. Prepare and inspect a comparison plan:

   ```bash
   .venv/bin/python scripts/reproduce_deliverables.py /path/to/download/bundle.zip \
     --prepare-plan /tmp/study-reproduction-plan.json
   ```

   The proposal covers every JSON/CSV output that the selected execution actually
   wrote. It excludes only the runtime environment record from numeric comparison.
   Review scientific row/column meaning and tolerances. `fresh_outputs` lists exact
   old files to remove from a separate execution copy. If an output is also in the
   original execution input hashes, the tool stops: investigate whether it is a
   required scientific input before changing the experiment or reproduction contract.
   The helper will not guess which input data is disposable.

   JSON `exclusions` use exact RFC 6901 `pointer` strings; CSV exclusions use exact
   `column` names. Every exclusion requires a concrete `reason`. For example:

   ```json
   {"pointer": "/elapsed_seconds", "reason": "Wall time depends on host CPU scheduling."}
   ```

   A generated JSON/CSV file may appear in `uncompared_outputs` only with a concrete
   reason; this list is preserved in the report. Do not exclude scientific values,
   condition identifiers, seed counts or result rows merely because they differ.
   Default numerical tolerances are `rtol=1e-9`, `atol=1e-12`; record and justify any
   domain-appropriate change before execution. JSON object keys/list lengths and
   CSV column/row order must match. Numeric representations such as `0.125` and
   `1.25e-1` compare as numbers. Missing fields and nonfinite results fail.
3. Execute the approved plan into a **new** output directory:

   ```bash
   .venv/bin/python scripts/reproduce_deliverables.py /path/to/download/bundle.zip \
     --plan /tmp/study-reproduction-plan.json \
     --output /tmp/study-independent-reproduction --timeout-seconds 1200
   ```

   The host harness uses `GeneratedExecutionService` with the original receipt's
   immutable image ID and CPU/memory/PID limits. The Docker image must already exist
   locally. Generated code runs with the established offline, unprivileged,
   read-only-root and bounded-workspace policy. No network installation occurs.
   All pinned packages and the exact recorded Python version must already match.
   Only extracted `code/`, `data/` and a small validation launcher enter the
   container; neither the repository nor the original attempt is mounted. The
   launcher changes into `code/` and executes the manifest's original command.

`report.json` records bundle/harness/plan hashes, original and actual image IDs,
removed stale-output hashes, actual environment, output hashes, numeric comparison
counts, exact exclusions and differences. `execution-receipt.json`, `stdout.txt`,
`stderr.txt`, the unchanged `extracted/` tree and new `execution/` tree remain
available for review. Every compared result must be freshly written according to
the new controlled execution receipt. Merely retaining an old result cannot pass.
A nonzero exit means reproduction or comparison failed; the report is evidence of
that failure, not a completed study. Infrastructure failure may stop before a
receipt is available, so preserve the error and rerun only after diagnosing it.

This tool validates declared numerical reproducibility and independent packaging.
Scientific validity, raw-data interpretation, PDF visual review and comparison with
AutoResearchClaw remain separate acceptance requirements. The host harness depends
on the project's controlled executor; the executed research program depends only
on the downloaded package and pinned image.
