# Research tools

These modules implement the scientific tool boundary. They do not read `.env` or
own run storage. The v2 workflow uses `GeneratedExecutionService` in
`generated_execution.py` for isolated generated Python and LaTeX, and
`PublicationService` in `publication/` for mandatory PDF delivery. Their controlled
execution and publication contracts are documented in
[`deploy/containers/README.md`](../../../deploy/containers/README.md) and
[`publication/README.md`](publication/README.md).

The functions documented below are the retained fixed-classification and legacy
manuscript tools. Their optional host PDF behavior is not the publication path for
`autoresearchclaw-23-v1`. They remain useful for legacy tests/records and bounded
classification studies; they do not restrict the new scientific core to those
datasets or authorize host execution of generated code.

## Literature

`await search_literature(query: str, limit: int = 6) -> list[dict]` queries OpenAlex and Crossref. The limit is 1-20. Results are deduplicated by DOI, or normalized title and year when no DOI exists. Each returned record contains:

- `id`, `title`, `authors`, `year`, `doi`, `url`
- `abstract` (when supplied by a provider)
- `verification_status`, `available_text_scope`, `evidence_level`
- `provider`, `provider_ids`, `retrieved_at`

`metadata_verified` means the record was returned by one of the named public metadata services. `evidence_level=abstract` only means an abstract was retrieved; neither metadata nor an abstract proves that the record supports a manuscript claim. `LiteratureSearchUnavailable` is raised only when both providers fail. A successful empty search returns an empty list.

## Experiments

`ExperimentPlan` is a Pydantic v2 model. Its JSON fields and defaults are:

| Field | Type and bound | Default |
| --- | --- | --- |
| `schema_version` | literal `1` | `1` |
| `dataset` | `wine`, `digits`, or `upload` | `wine` |
| `data_path` | optional CSV path; required for `upload` | `null` |
| `target_column` | optional target column; required for `upload` | `null` |
| `models` | one or two of `logistic_regression`, `random_forest` | both |
| `sample_fractions` | up to four unique values in `[0.25, 1.0]` | `[0.5, 1.0]` |
| `missing_rates` | up to four unique values in `[0.0, 0.5]` | `[0.0, 0.2, 0.4]` |
| `imputations` | one or two of `median`, `knn` | both |
| `seeds` | one to eight unique unsigned 32-bit values | `[11, 23, 37]` |
| `test_size` | float in `[0.2, 0.4]` | `0.25` |

The Cartesian experiment grid is capped at 120 conditions. Uploaded CSVs are UTF-8, at most 8 MiB / 20,000 rows / 200 numeric predictors, and must have 2-20 target classes with at least 8 rows per class. Missing feature cells are permitted. The original upload is copied into the output as `uploaded_data.csv`; the saved plan uses that relative name and does not contain the caller's absolute path.

`run_experiments(plan, output_dir, *, deadline_seconds=1200, cancelled=None) -> dict` runs only bundled Wine or Digits data, or a validated uploaded numeric CSV. It does not fetch data. Preprocessing is in a scikit-learn pipeline fitted only on each training subset. Every seed has one stratified holdout, reused across that seed's comparisons; the holdout is not used for selection. Model hyperparameters are fixed. Simulated MCAR masks are generated once per seed/rate and shared across model/imputation conditions. No p-values or significance claims are generated.

Successful results have `schema_version`, `status=completed`, normalized `plan`, `dataset`, `protocol`, `execution_metadata`, raw `rows`, aggregate `summary`, `comparisons_vs_zero_missing`, `condition_failures`, and relative `artifacts`. `execution_metadata` records the estimator classes and parameters, the one-thread CPU limit, runtime versions, and that `fit_predict_seconds` measures `fit` plus `predict` together. Each raw row includes `result_id`, seed/model/imputation/condition, split and train-subset hashes, realized row counts and missingness, accuracy, balanced accuracy, macro-F1, fit/predict time, and `preprocessing_fit_scope=training subset only`. Aggregates use a mean and sample standard deviation across seed rows; for one seed, the standard deviation is `null`. A partial model failure, timeout, or cancellation is returned with a non-completed status and a truthful error field. Progress is atomically written to `results.json` after each condition.

The tool writes `plan.json`, a standalone `experiment_runner.py`, `reproduce.py`, and `requirements-reproduce.txt` with the exact dependency versions present in the experiment runtime. Reproduction loads the adjacent runner source directly and does not require an installed ResearchPilot package. A bundled scikit-learn dataset is used without a network request; upload plans reference the copied `uploaded_data.csv`. Reproduction requires installing the pinned requirements with a compatible Python version (the export records the exact runtime version). Running a subprocess with a clean environment is the orchestration layer's responsibility; this module does not claim operating-system sandboxing.

## Analysis and figure

`analyze_results(results, output_dir) -> dict` accepts only completed measured rows and recomputes aggregates from `rows`. It writes:

- `analysis/summary.csv`
- `analysis/evidence.json`, with deterministic descriptive claims and their `result_id` references
- `analysis/figure-1-classification-performance.{png,svg,pdf,tiff}`

The figure is a faceted quantitative grid of holdout accuracy over added missingness. Panels separate model and imputation; lines compare prespecified training fractions. Points are means and bars are sample standard deviations across seeds, never confidence intervals. The plot records its conclusion, panel evidence, export formats, and review risks. Matplotlib (Python) creates every plot export and preview.

## Manuscript

`render_manuscript(sections, results, sources, analysis, output_dir, language="en") -> dict` accepts section strings with keys `title`, `abstract`, `introduction`, `related_work`, `methods`, `results`, `discussion`, `conclusion`, and `limitations`; `language` is `en` or `zh`. Citation tokens use `[@source_id]` (multiple IDs may be separated by semicolons). Only records with a verified metadata status are put in the bibliography. Unknown IDs remain visibly marked and appear in `verification.unknown_citation_ids`.

The tool recomputes summary tables from raw per-seed rows and writes `paper.md`, `paper.tex`, `references.bib`, and `manuscript_evidence.json`. A local `xelatex` or `pdflatex` is used for PDF compilation. The result contains `{paper_markdown, files, verification, pdf_error?}`. The verification distinguishes citation existence from claim support; claim support is always unverified at this stage. Its numeric check matches result-section literals against recorded measurements, plan values, dataset metadata, one-factor aggregate differences, and sample spreads; it recognizes percentage-point units and skips numbered-list ordinals. It cannot establish prose meaning, comparison direction, or causal validity. Every deterministic table row has a `Cnn` evidence ID mapped to its condition and raw `result_id` values in the evidence JSON.
