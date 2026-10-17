# Final Bundle Validation

## Attempt 1

- Run: `805a18a8cfcd464f9d4c2b51c1f64e96`, revision 2.
- Requested and actual model: `gpt-6-astra`.
- Result: validation could not proceed because the run failed during the review stage before export.
- Persisted error: `session token budget exhausted: 49255/38696`.
- Persisted run usage at failure: 8 calls, 73,277 tokens, 15 CPU seconds. The research brief, literature, plan, CPU experiment, analysis, and manuscript stages completed; review failed and export remained stale.
- The exported run directory contains no `bundle.zip` or `artifact_manifest.json`, so the deliverable verifier and independent reproduction were not run.
- `/tmp/researchpilot-uv-cache` exists and contains cached packages; `uv 0.11.3` is available for an offline isolated-environment attempt after a bundle is produced.

## Attempt 2: Existing-Run Recovery

Revision 3 was started through the real workbench as a writing-only recovery on the same run ID, with a token budget of 160,000. The experiment remained at 72 measured rows. The new `scripts/run_demo.py --run-id` path connected to the local API, monitored the existing ID without creating another run, and preserved the earlier diagnostics file under `diagnostics-history/`.

Writing completed, but evidence review failed with `session token budget exhausted: 113023/62585`. The persisted usage was 12 calls, 210,438 tokens and 15 CPU seconds against the 160,000-token run budget. The run status remained failed, export remained stale, and the CLI exited nonzero without downloading a bundle. The current failure details are in `deliverables/demo/805a18a8cfcd464f9d4c2b51c1f64e96/diagnostics.json`.

## Standalone Experiment Reproduction

Although no bundle was exported, the revision 2 experiment inputs were copied to `/tmp/researchpilot-r2-805a18a8/source/` without modifying the saved results. An offline install first failed because `scikit-learn==1.9.1` was absent from the cache. With the authorized network-backed install, `uv` installed the requirements into a fresh Python 3.12.3 environment under `/tmp/researchpilot-r2-805a18a8/venv`; the install resolved 12 packages from `requirements-reproduce.txt` and their transitive dependencies.

The copied runner then completed in that fresh environment with isolated Python mode and an empty environment:

```sh
env -u API_KEY -u OPENAI_API_KEY -u OPENAI_API UV_CACHE_DIR=/tmp/researchpilot-uv-cache \
  /root/.local/bin/uv pip install \
  --python /tmp/researchpilot-r2-805a18a8/venv/bin/python \
  -r /tmp/researchpilot-r2-805a18a8/source/requirements-reproduce.txt
env -i PATH=/usr/local/bin:/usr/bin:/bin TMPDIR=/tmp \
  /tmp/researchpilot-r2-805a18a8/venv/bin/python -I \
  /tmp/researchpilot-r2-805a18a8/source/reproduce.py
```

The install reported `Resolved 12 packages` and `Installed 12 packages`. The reproduce command exited 0 and printed `/tmp/researchpilot-r2-805a18a8/source/reproduced/results.json`.

- Reproduction status: completed, 72 requested and 72 completed rows.
- Plan and protocol matched the saved run.
- All result IDs matched, and every deterministic row field matched exactly after excluding runtime measurements.
- All 24 aggregate summary IDs matched, and every deterministic summary field matched exactly after excluding `mean_fit_predict_seconds`.
- The original `results.json` SHA-256 remained `578086628f71da2a8eee03830e1ff9c27994e58900d53857d72ecf91e4e18e53`.
- Reproduction output: `/tmp/researchpilot-r2-805a18a8/source/reproduced/results.json`.

This demonstrates that the copied runner and current experiment inputs reproduce locally in a fresh environment, but does not replace validation from an extracted downloaded bundle.

## Timing Scope Note

The generated revision 2 research brief requested fitting and prediction durations separately, while the saved experiment records their combined `fit_predict_seconds`. Separate durations are not required by the approved project acceptance criteria; the paper should describe the measured quantity as combined fit-plus-predict time and must not imply that the two were measured independently.

## Budget Diagnosis

The runtime computes the remaining token allowance from the configured run budget and persisted usage, then passes it to each Swarmflow stage as `BudgetLedger(total=remaining_tokens)`. At review start the remaining allowance was 38,696, while the Swarmflow session reported 49,255 tokens consumed. The failure therefore occurred before the top-level 80,000-token run budget was reached; review context usage exceeded the stage ledger allowance.

## Attempt 3: Revision 4 Interim Export

Revision 4 completed all workflow stages and exported a valid ZIP, using `gpt-6-astra`. Its reviewer incorrectly rejected a rounded standard deviation and did not receive the complete per-seed evidence context, so this was not accepted as the final paper. The first strict bundle check also exposed that `summary.csv` was registered as `evidence_json`; that producer classification was fixed before the final run.

The interim revision was preserved before revision 5 replaced the active run export: `deliverables/archive/805a18a8cfcd464f9d4c2b51c1f64e96-r4-interim/`. Its bundle SHA-256 was `f55a3b0206424c867fe00aa905071afae0981403a27abe47c2cb39f3432e4d43`.

## Final Validation: Revision 5

The same existing run ID completed revision 5; no new run was created. All eight workflow stages completed. The actual model was `gpt-6-astra`; usage was 16 model calls, 295,776 tokens and 15 CPU seconds against a 350,000-token run budget. The 72-condition CPU experiment and its 24-condition summary remained unchanged from the plan revision that introduced KNN imputation. The final manuscript and review were generated from that complete saved evidence package.

The existing-run monitor/export command exited 0:

```sh
.venv/bin/python scripts/run_demo.py \
  --base-url http://127.0.0.1:8765 \
  --run-id 805a18a8cfcd464f9d4c2b51c1f64e96 \
  --deadline-seconds 1800 --poll-seconds 5
```

The downloaded run directory is `deliverables/demo/805a18a8cfcd464f9d4c2b51c1f64e96/`. The final ZIP SHA-256 is `bc465f35915a02ce7374aab280437ed5c168731de12eb70f0c3e299344ee2137`. Strict verification passed with 46 valid API artifacts, 47 ZIP members, 72 measured rows, six resolved sources and a structurally valid PDF. It checked the artifact and bundle checksums, measurement/CSV consistency, numeric manuscript evidence, safe archive paths, bibliography references and credential patterns. The manifest now identifies the final `summary.csv` as `results_csv`.

### Independent reproduction from the downloaded ZIP

The final `bundle.zip` was extracted to `/tmp/researchpilot-r5-805a18a8.JxuQ7K/`. The reproduction used the files inside that extracted archive (`revisions/r2/experiment/`), not the source checkout or prior reproduction copy. `requirements-reproduce.txt` installed offline into a newly created CPython 3.12.3 virtual environment using uv 0.11.3: all 12 pinned dependencies resolved from the local cache. The experiment script ran with `python -I` and an empty environment, without API credentials or network access, and exited 0 in 11.4 seconds.

- Reproduced status: completed; 72/72 raw rows and 24/24 summary conditions.
- Every deterministic field matched exactly, including plan, protocol, row and condition IDs, split hashes, sample counts, missingness values, classification metrics, comparisons and claims.
- Only environment-dependent `fit_predict_seconds`, `mean_fit_predict_seconds` and output artifact paths were excluded from equality comparison.
- Saved experiment JSON SHA-256: `578086628f71da2a8eee03830e1ff9c27994e58900d53857d72ecf91e4e18e53`.
- Reproduced JSON SHA-256: `357403a1a9e322abecca79054e49d99eca0ea312298a0bf01aa648507f53c2f2`.
- Final paper PDF SHA-256: `fd2de6f14ded1fd4644cf9a157a4b18236b38fee6c7ce1958469a67325ada6b0`; the PDF contains seven pages. A convenient copy is at `deliverables/paper/ResearchPilot_示例论文.pdf`.

The final run passed the application bundle verifier and reproduced from the actual downloaded archive in a clean CPU-only environment. The earlier failed revisions and revision 4 interim reviewer issue remain documented above rather than being represented as successful final results.
