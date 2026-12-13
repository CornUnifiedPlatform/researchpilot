# Publication boundary

`PublicationService.prepare(context, compile_document=...)` reads the explicitly selected
`stage_dir/publication-inputs.json`. It creates a fresh immutable candidate; it never marks
a run complete. `verify(context)` reads the exact candidate and build receipt without
changing either. The backend owns artifact IDs, current dependency fencing, approvals,
atomic promotion and archive creation.

The selection contains workspace-relative `manuscript`, `sources`, `bibliography`,
`evidence`, `quality`, optional `review`, `figures`, `data` and `project` entries. No
filename search chooses the experiment or manuscript. Figure entries declare `id`,
`path`, `caption` and explicit manuscript-path `aliases`. Data entries declare `path`
and the destination `logical_path` inside `data/`.

Manuscripts use either `# Actual paper title` or the upstream `## Title` followed
by the actual title paragraph (`## 标题` is also accepted). Structural headings
such as `## **Abstract**` may use emphasis; a section name or code comment cannot
substitute for the paper title. Markdown tables preserve pipes inside math,
inline code and escaped text. Tables use their source-order `tab:1`, `tab:2`, ...
labels even when large tables move to supplementary material, with repeated
headers on subsequent pages. Figure references use the selected manifest's exact
`figure_id` as `fig:<id>` and an explicit path alias; filenames never invent IDs.

`project` declares its actual executed `directory`, Python `entry_point`, recorded
`python_version`, exactly pinned `requirements`, `command: ["python", "main.py", ...]`,
and optional external `requirements_source`. The latter is copied to the declared
code-relative requirements filename without modifying the executed project. External
inputs use `data_paths: [{path, relative_path}]`; ordinary inputs already inside the
selected project retain their relative paths. Caches, secrets and diagnostics never
enter the final package. Selection hashes are checked against the isolated execution
receipt's actual input/output hashes.

The source registry is `{sources: [...]}`. Entries carry actual metadata, aliases,
inspected text, verification status and `available_text_scope`. Explicit manuscript
citations become stable DOI/identity-derived keys. Unknown, ambiguous, unverified or
uninspected references fail; the converter cannot silently remove them. Numeric
citations, bibliography and editable BibTeX share those keys. Claim-support quotations
must occur in the inspected abstract/full text and cannot claim a broader text scope.
Quotation comparison uses NFC, case folding and whitespace removal only; comparison
operators, signs, punctuation and superscript/subscript distinctions are preserved.
The looser PDF prose normalization must never be reused for source quotations.
Literal quotation checks do not establish relevance or scientific correctness; actual
review records remain necessary.

Evidence contains scalar `measurements` with stable IDs, metric/condition/unit/execution
identity and a raw JSON pointer or CSV row/column locator. `claims` reference those IDs.
`source_support` references claim/source IDs and exact quoted excerpts. `selection` and
`execution_receipts` bind the actual selected project to one successful offline Docker
execution. Raw stdout, stderr, prompts and logs remain in process/history.

The quality report requires `passed`, at least two `review_perspectives`, passed checks
and no unresolved major/critical issues. The default full-paper profile measures at least
4,500 English prose words or 8,000 Chinese prose characters, excluding tables, references,
code and appendices. These are explicit writing targets rather than claims of scientific
quality. Technical fixtures use an explicitly named shorter profile.

The compile callback is the parent-owned `GeneratedExecutionService.compile_latex`.
It supplies the final-pass log, PDF, extracted text/info and offline Docker provenance.
No host TeX fallback exists. Compilation errors, unresolved references/glyphs, overflow
above 5 pt, missing assets, missing current prose and failed scientific gates block
final verification. Rendered-page visual inspection is separately recorded by acceptance
validation, never inferred from the log.

The clean candidate root contains `paper.pdf`, `paper-source/`, `code/`, `data/`,
`figures/`, `README.md`, and `manifest.json`. Candidate `files` use absolute storage paths
plus archive-relative `logical_path`; all include SHA-256, role, size and media type.
The manifest's file list excludes its own self-hash. There is no nested ZIP; the backend
archives the selected files. Diagnostics/build receipts live in a sibling process
directory. `document_digest` binds inputs, template, current TeX/Bib/registry and rendering
profile; a receipt additionally binds every output hash, compiler evidence and gate.

Verification receives `candidate`, its owning `candidate_workspace`, and the current
attempt `workspace`. Optional `current_inputs` is a host-validated dependency hash list;
otherwise the original selected inputs are rehashed, with the backend still responsible
for current dependency identity. It returns the same immutable file selection, checks,
`verified` and a verification receipt. Repair reports contain a routing decision for
an earlier source/writing/export stage. Manual approval approves that repair route, never
overrides a failed gate.

Run focused checks with:

```bash
.venv/bin/ruff check backend/researchpilot/tools/publication tests/test_publication.py
.venv/bin/pytest -q tests/test_publication.py
RUN_PUBLICATION_INTEGRATION=1 .venv/bin/pytest -q tests/test_publication.py
```

The final command requires the prepared isolated compiler image. It tests actual English
and Chinese PDFs, mathematics, multiple figures, immutable verification, failed real
compilation, major-review rejection and clean extracted-package reproduction.
