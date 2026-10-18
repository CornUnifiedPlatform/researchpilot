# Research: Publication pipeline, evidence, PDF delivery and comparative acceptance

- Query: Why does the present paper feel shorter, less professional and harder to find than AutoResearchClaw output, and what concrete publication contracts close those gaps?
- Scope: mixed; local project source and an already-downloaded upstream source snapshot. No installations, provider calls or new network requests.
- Date: 2026-10-18
- Upstream root used below: `/tmp/researchpilot-upstream/AutoResearchClaw/AutoResearchClaw-main` (abbreviated `ARC/`). Its `pyproject.toml:3` declares version `0.5.0`; this is a downloaded `main` snapshot, not a verified release/commit identity. `pyproject.toml:13` declares MIT; inspect individual style-file notices if copying them.
- Ownership: research only. No application, spec or configuration files changed. Engine selection and durable stage-approval behavior are deliberately outside this report.

## Findings

### 1. The complaint has several concrete causes

| Current file and anchor | Behavior | Consequence |
| --- | --- | --- |
| `backend/researchpilot/agents/runtime.py:1386` (`_write_manuscript`), especially `:1411` and `:1431` | One structured generation returns every manuscript section; Chinese target explicitly says 2,000–3,500 characters. | A short empirical report is being requested, rather than a full paper developed through outline, section writing and revision. |
| `backend/researchpilot/agents/runtime.py:1513` (`_review`) | A subsequent evidence review exists, but there is no publication rewrite loop here. | Detecting deficiencies does not by itself improve the paper. |
| `backend/researchpilot/agents/runtime.py:448` (`_export_manifest`) | `paper_generated` means `bool(snapshot.paper_markdown)`; review failure and draft presence are separate, but PDF is not a release prerequisite. | “Paper generated” can mean a Markdown draft with no working PDF. |
| `backend/researchpilot/tools/manuscript.py:79` | Markdown citations remain `[@canonical_id]`; only `_markdown_to_tex` converts them to `\\cite{...}`. | Browser Markdown has visible raw citation tokens rather than proper in-text numbers/links. |
| `frontend/src/App.tsx:1070` (`PaperPanel`) | Selects `paper_markdown`, offers “下载 Markdown”, renders only GFM. | Even an existing PDF is buried elsewhere; math/citation rendering is absent. |
| `backend/researchpilot/tools/manuscript.py:102`, `:139`, `:165` | All dollar signs, backslashes and braces are escaped; paragraph/list conversion is handwritten. | Genuine math, section subsections, generic Markdown tables, numbered lists and figure references cannot survive reliably as scholarly structure. |
| `backend/researchpilot/tools/manuscript.py:672` | Only the first analysis figure is embedded. | Additional generated figures can be exported but disappear from the actual paper. |
| `backend/researchpilot/tools/manuscript.py:492` | Hard-coded basic article/ctexart template; one fixed classification table, then a forced separate figure section. | Pagination may be valid but remains report-like; full condition tables and blank space can inflate page count without added argument. |
| `backend/researchpilot/tools/manuscript.py:591`, `:848` | Two LaTeX passes; PDF optional; success is exit status plus file existence. | No mandatory unresolved-reference, overflow, missing-glyph, page-order or semantic figure gate in production. |
| `backend/researchpilot/agents/runtime.py:1877` | Compile failure emits `paper_pdf_failed` but does not itself reject completion. | A missing core deliverable can coexist with a completed research run. |
| `frontend/src/App.tsx:1104` | Renders every artifact, including stale rows; home preview picks first four valid artifacts at `:1116`. | Low-value internal files crowd out the final paper and code. |
| `backend/researchpilot/api.py:220` | ZIP contains all valid artifacts at their revision storage paths. | Integrity filtering exists, but no editorially organized final package. |
| `scripts/verify_deliverables.py:519` | Missing manuscript PDF is only a warning; valid PDF mostly means file format validity. | Existing acceptance cannot enforce the user's requested PDF deliverable. |

Additional correctness issue to fix while replacing rendering: `manuscript.py:843` writes `manuscript_evidence.json` before adding `verification["pdf_compiled"]` at `:862`; it rewrites only on compilation failure. Successful saved verification files can therefore omit `pdf_compiled` even though the returned object includes it. Also, `:860` registers any existing `paper.pdf` even after a failed compile; a fresh build directory and atomic promotion avoid retaining an old PDF from a previous attempt.

### 2. Existing strengths to preserve

- Complete writer evidence is persisted, including saved reproduction code and versions (`runtime.py:1400`–`:1408`, `:1450`). This is better than passing a fixed prefix of evidence. Preserve complete authoritative inputs; use indexed/chunked evidence when the research expands beyond a context window.
- Unknown source IDs remain visible and are recorded (`manuscript.py:79`). Metadata resolution and scientific support are explicitly separate (`:771`). Preserve that distinction; never remove an unknown citation silently to produce a prettier PDF.
- Deterministic result tables recompute from raw rows (`manuscript.py:246`, `:662`), with condition-to-result mappings (`:744`). Preserve deterministic transformations and provenance while generalizing the schema.
- Registered artifact IDs, hashes and path containment already exist (`schemas.py:145`, `api.py:208`, `runtime.py:1839`). Use them instead of frontends constructing filesystem paths.
- Revision invalidation excludes stale artifacts from ZIPs (`api.py:225`). A new final-package projection should be built from the valid dependency closure, including retained earlier literature artifacts; it must not blindly require every constituent to have the newest global revision number.
- The current text reviewer correctly states that figure files are available but pixels were not reviewed. Do not label source-only checks “visual review.”

### 3. What upstream actually does

#### Writing and scientific depth

- `ARC/researchclaw/pipeline/stage_impls/_paper_writing.py:56` creates `outline.md` from analysis, decisions and experiment evidence (stage 16).
- `:333` implements three sequential writing calls (stage 17): title/abstract/introduction/related work; method/experiments; results/discussion/limitations/conclusion. Later calls receive the earlier text to preserve consistency.
- Explicit ML prompt targets at `:447`, `:530`, `:608` total about **4,650–6,620 English words**, excluding bibliography. They ask for motivation and gap analysis, thematic comparison of literature, formal method/rationale, exact implementation and evaluation protocol, aggregate comparisons, uncertainty, interpretations and limitations.
- `ARC/researchclaw/prompts/shared.py:23` separately defines canonical section targets: abstract 180–220; introduction 800–1,000; related work 600–800; method 1,000–1,500; experiments 800–1,200; results 600–800; discussion 400–600; limitations 200–300; conclusion 200–300; optional broader impact 200–400. There is an upstream inconsistency: writing prompts demand conclusion 100–200 while this table says 200–300. Choose one versioned profile locally rather than copying inconsistent constants.
- `_paper_writing.py:689` measures section length, list density, balance, citations and other prose checks; `:833` warns below 15 unique citation keys and `:855` about low recency. These are quality signals, not a license to add irrelevant papers or filler.
- `ARC/researchclaw/pipeline/stage_impls/_review_publish.py:164` reviews the draft plus experiment evidence and automated warnings (stage 18). It can use a configured independent reviewer; otherwise it falls back to the generator and records that fact (`:176`, `:236`).
- `:268` actually revises the manuscript against reviews and raw metrics (stage 19). `:364` retries if a revision shrinks below 80% of draft length and ultimately can retain the original draft. The useful principle is completeness protection; retaining the original does **not** prove that review issues were fixed.
- `:432` applies a quality gate (stage 20); `:658` can fail or continue in explicitly degraded mode. Numerical fabrication checks exist alongside reviewer scores. Do not infer that any upstream output is automatically publication-grade.

#### Rendering, citations and packaging

- `ARC/researchclaw/templates/converter.py:52` converts Markdown with scholarly structure. Math is protected before other parsing at `:921`; general tables and figures are handled at `:1037` and `:1044`. This is materially richer than the local paragraph/list-only converter.
- `ARC/researchclaw/templates/conference.py` and `templates/styles/` bundle conference templates/styles (NeurIPS, ICML, ICLR and others). The architecture is reusable: versioned local style + converter + compiler. A generic professional template is sufficient as the default; do not imply journal acceptance or put an invented “under review” status on generated papers.
- `ARC/researchclaw/templates/compiler.py:54` compiles with BibTeX and multiple passes and retries fixes. `:417` records unresolved references/citations, overflow, page count and orphan figures/labels. `has_critical_issues` currently means only unresolved references/citations (`:413`).
- `ARC/researchclaw/literature/verify.py:201`, `:376`, `:692` verifies bibliographic existence through arXiv IDs, DOI services and title search. Metadata/relevance still do not establish specific claim support.
- `ARC/researchclaw/pipeline/stage_impls/_review_publish.py:2723` performs final citation verification (stage 23), after stage-22 export. Packaging must choose the verified manuscript/bibliography and compile that exact version, otherwise the exported PDF can lag the citation fixes.
- `ARC/researchclaw/pipeline/runner.py:915` consolidates final deliverables, choosing stage-23 verified manuscript/bibliography (`:965`, `:1044`), code (`:1057`), charts (`:1078`), style files (`:1087`) and a manifest (`:1251`). It recompiles the bundled source (`:1218`). This is the right user-facing separation from stage working directories.

Upstream limitations worth avoiding: PDF compilation failure is non-blocking (`runner.py:1231`–`:1244` and `_review_publish.py:2441`); the named `_review_compiled_pdf` actually reads only the first 12,000 LaTeX characters (`_paper_writing.py:1067`–`:1078`), not rendered PDF pages; some upstream converter/packager paths remove unresolved citations or missing figures. A stricter local final-delivery gate should report and fix such failures rather than silently drop scientific material. Upstream also writes Markdown internally and ships it as source; Markdown itself is not the defect. Making it the only prominent deliverable is.

### 4. Recommended concrete publication pipeline

Implement real work at each upstream-aligned publication stage, rather than relabeling a single existing writing call:

1. **Outline:** Produce a typed argument plan from research findings and limitations, with claim/evidence IDs, required sections, figure/table placements, and a language/template/length profile. Unsupported claims cannot become headline contributions.
2. **Draft:** Generate sections in independently saved calls (upstream's three groups are a reasonable minimum), supplying the full relevant evidence and preceding text. Keep methods and experimental setup distinct. Preserve complete drafts on generation failure; mark incomplete drafts explicitly.
3. **Peer review:** Evaluate scientific soundness, contribution and literature positioning, reproducibility, evidence consistency, clarity and presentation. Return issue IDs with severity, section/claim/evidence anchors and a concrete requested change. Record reviewer model and independence.
4. **Revision:** Modify affected sections, then run a cross-section consistency pass. Persist an issue-resolution ledger. Requests for new measurements route back to actual research; no reviewer request can manufacture data. If a budget limit prevents fixing a blocking issue, deliver a clearly labeled draft with unresolved issues, not a successful final paper.
5. **Scientific gate:** Recheck all claims, references and promised outline coverage; reject unresolved major or critical review issues. Re-run deterministic checks after any revision. A model score alone cannot pass the gate.
6. **Export candidate:** Build a complete source bundle with selected tables and figures and compile it; this can be a preview while citation verification is pending.
7. **Citation verification and final promotion:** Verify the actual cited keys and evidence scopes, apply explicit justified corrections, compile the resulting exact source/bibliography, pass layout checks, then atomically produce the final deliverable manifest. The public PDF, source and ZIP must all share the final document hash/revision.

Keep manuscript editing source (Markdown/structured JSON) available, but the primary user result is the PDF. The UI should show the last current draft PDF during writing/revision with its status, then the final PDF when all gates pass.

**Candidate-to-final invariant:** each immutable publication candidate identifies its document, source registry, evidence, template and asset hashes plus stage/revision/attempt IDs. Gate receipts refer to that exact candidate. Final promotion must recheck that these dependencies remain current, require every applicable deterministic gate to pass, require a present validated PDF and zero unresolved citations/references, and require no unaddressed major/critical reviewer issue. Only then register/switch the final manifest and its primary PDF together. A text edit, citation fix, asset replacement or relevant upstream revision invalidates affected receipts and requires a new candidate. Manual approval permits workflow continuation; it cannot bypass failed deterministic checks or relabel a failed candidate as a ready final paper. Draft/source downloads remain available with truthful status.

#### Length and depth profile

- For English full empirical papers, adopt one coherent initial profile around upstream's 4,650–6,620 prose words, with section-specific budgets and explicit venue limits. Exclude references, tables, code, repetitive boilerplate and appendix from the main-text count.
- Do not use `len(text.split())` for Chinese. Count CJK characters and Latin words separately; store the counting method. A provisional Chinese full-paper profile of roughly 8,000–12,000 meaningful CJK characters is a **local proposed target**, not an upstream setting or proof of equivalence. Calibrate it against the actual comparison and selected article type. It must never force padding a small result.
- Define substantive required content: specific gap and compared prior approaches; exact reproducible methods; justified baselines/control conditions; appropriate uncertainty; actual ablation/sensitivity where promised; comparison to previous findings; threats to validity; supported conclusions. Surveys/theoretical studies need their own evidence and structure profiles rather than pretending to have classification experiments.
- Require meaningful figures/tables matched to the planned evidence. Upstream asks for two figures and multiple tables in its ML prompt; adopt only when the study has distinct evidence to communicate. A copied chart, extra appendix pages, repeated caveats or irrelevant citations must not satisfy depth criteria.
- Citation coverage should be section/claim based. A full empirical profile may target 15+ relevant verified sources to match upstream's stated expectation, but inadequate literature retrieval is a reported gap to resolve, not justification for fabricated or irrelevant citations.

### 5. Suggested contracts (proposals, not existing APIs)

Keep all final selection, completeness and quality decisions on the backend. The frontend only renders typed projections and downloads registered IDs.

```text
PublicationProfile
  id, version, language, template_id, template_version
  article_type, required_sections, section_length_targets, counting_method
  required_evidence_checks, figure/table requirements, main_text_page_limit?

ManuscriptDocument
  schema_version, revision_id, source_digest, profile
  title, abstract, sections[{id, heading, blocks, claim_ids}]
  citations[{key, source_id, occurrence_id, section_id, claim_id?}]
  tables[{id, caption, columns, rows, evidence_ids, placement, appendix}]
  figures[{id, caption, artifact_ids, evidence_ids, placement, alt_text}]

PublicationStatus
  state: pending | draft | revising | ready | blocked
  revision_id, document_digest
  pdf_artifact_id?, source_bundle_artifact_id?, deliverables_bundle_artifact_id?
  gates: {content, evidence, citations, compile, layout, review}
  each gate: passed | failed | pending | not_applicable (with issue IDs)
  review_round, unresolved_issue_count, profile_id

PublicationManifest
  schema_version, run_id, revision_id, document_digest, status
  primary_pdf_artifact_id
  groups: paper | code | data_and_figures
  entries[{artifact_id, logical_path, role, media_type, sha256, size_bytes}]
  reproduction: entrypoint, working_directory, requirements, data_sources
  quality_report_artifact_id, source/reviewer provenance
```

- `RunSnapshot.publication` or a dedicated `GET /api/runs/{id}/publication` should expose `PublicationStatus` plus the final deliverable groups. Keep legacy `paper_markdown` as optional source compatibility, not the primary completion signal.
- Provide `GET /api/runs/{id}/deliverables` for the clean current projection and `GET /api/runs/{id}/export?scope=deliverables|diagnostics` for explicit package scope. Naming is negotiable; the important contract is separate default final delivery from optional process/history export.
- Extend artifact download to support a controlled inline disposition for PDFs, e.g. `GET /api/artifacts/{id}?disposition=inline` with `Content-Type: application/pdf`; current `FileResponse(..., filename=...)` uses attachment disposition (`api.py:218`). Keep attachment mode for downloads. Native browser PDF/object preview with a direct-open fallback is sufficient initially; a PDF.js viewer is optional UI work.
- `PaperPanel` should obtain the current PDF ID from backend publication state, offer PDF download prominently, and put source/Markdown under a secondary action. A compile failure should display saved-draft status and a recoverable error, not quietly fall back to calling Markdown the finished paper.
- `ArtifactsPanel` default should contain three groups (paper, code, data/figures), one recommended final PDF and one package download. Move intermediate records and old revisions to explicit process/history views. Do not delete the history or hide unresolved quality problems behind a green final badge.
- Final publication is current only if its declared input hashes/dependency IDs are still valid. A revision cannot leave an old PDF selected merely because its file is still downloadable.

Suggested final ZIP layout:

```text
README.md                     # where to read, how to reproduce, current status
paper.pdf                     # the obvious primary result
paper-source/
  paper.tex
  references.bib
  template/                   # all nonstandard .sty/.bst and notices
  figures/                    # only assets used by paper source
  manuscript.md               # optional editable source
code/
  README.md
  reproduce.py
  requirements-reproduce.txt
  ...research-specific source...
data/
  results.csv / results.json
  protocol.json
  ...redistributable input data or acquisition manifest...
figures/                      # final publication exports + source data
manifest.json                 # hashes/provenance, not a file users must inspect
```

Internal writer evidence, stage prompts, raw logs, approval records, failed builds and stale artifacts belong in diagnostics/history, not this default result list. Do not lose code-data relative paths while relocating files: build a coherent package and run the reproduction command from the unpacked layout. Existing classification reproducer expects adjacent plan/runner/upload files; simply moving one to `data/` would break it.

### 6. Rendering and compilation implementation direction

- Replace the current regex paragraph converter with a real document/block parser that preserves headings, inline/display math, ordered lists, tables, captions, citation nodes and cross-references. `markdown_it` exists in the current environment, but if adopted it needs an explicit pinned application dependency and a verified math strategy. A typed block model is another valid boundary; either avoids deriving scientific tables from arbitrary prose.
- Use trusted, versioned local templates, e.g. an English conference-style two-column template plus a Chinese `ctexart` research-article template. Use `amsmath`, `amssymb`, `booktabs`, `graphicx`, `hyperref` and a citation package as appropriate. Conference branding can be an explicit export choice. Do not impersonate an actual submitted paper.
- Bibliography keys must be stable across source sorting/revisions (current `rp_source_001` follows input order). Deduplicate canonical DOI/arXiv/provider IDs; maintain aliases separately. Resolve `[@id; @id2]` to one consistent citation set, ordered by first appearance or template convention. Bibliography, PDF and optional HTML should share that one registry. Resolve/fail ambiguous aliases, preserve Unicode names, and distinguish DOI-not-found from transient provider outages.
- Check every citation occurrence in all sections/captions/tables/appendix, not only results prose. Require all cited keys in bibliography and all displayed references cited unless explicitly an uncited bibliography section. Unknown or unresolved keys are blocking final-publication issues; never silently erase them.
- Support generic scholarly tables and every planned figure. Put concise main-result tables and figures near their first discussion; route large full-grid data to appendix/supplementary CSV. Keep longtable pagination for long appendices, not as a forced format for every table. The old spec's dedicated first-figure page must be updated deliberately if this layout changes.
- Trusted compiler invocation should use an isolated new build directory, no shell escape, a bounded timeout and a clean environment; generated math cannot authorize arbitrary TeX file/command access. Copy only registered relative assets. Validate model-produced TeX/math commands or render a constrained math representation.
- Run enough compiler/BibTeX or Biber passes to converge, capture stdout/logs, then record the resulting exact file hashes. Build failure must not reuse a PDF from a previous attempt. Atomic promotion ensures the preview and ZIP match.
- The mandatory production gate should check: compiler exit; real nonempty PDF via parser/tools; nonempty extracted scientific text; no unresolved citation/reference warnings or `[?]`/`??` leftovers; no missing glyphs; no missing/uncited figures or tables; bounded layout overflow; expected section/figure order; main-text length/profile coverage; and matching source/PDF revision.
- Initial layout policy: zero unresolved references/citations, zero missing glyphs, zero missing required assets, and no overfull box beyond the current test tolerance of 5 pt. Log all smaller overflow warnings for inspection; adjust stricter thresholds after template calibration. Page counts alone are informational, except an explicitly selected venue cap.
- Produce page images/contact sheets for actual visual inspection at normal reading size, including dense tables, equations, first page and references. Automated bounding-box/text checks can catch overflow and abnormal empty pages, but cannot certify figure clarity. Store `visual_review=not_performed` until pages/pixels were actually inspected.

### 7. Evidence checks must generalize beyond classification

Current assumptions are hard-coded in `manuscript.py:18` (accuracy/balanced accuracy/F1/timing), `:29` (model/imputation/train fraction/missingness), `:635` (requires completed measured rows), `:744` (classification grouping), and `runtime.py:1551`–`:1621` (fixed review columns and figure provenance). `scripts/verify_deliverables.py` also expects classification metrics. Reusing these unchanged would make broad research only cosmetic.

Proposed generic evidence boundary:

```text
ResearchEvidencePackage
  schema_version, study_type, protocol_artifact_id, code/data provenance
  records[{id, kind, artifact_id, locator, sha256, verification_status}]
  measurements[{id, metric, value, unit, condition, dataset/split, replicate_id,
                uncertainty?, execution_id, source_record_ids}]
  transformations[{id, operation, inputs, parameters, output_ids, code_artifact_id}]
  claims[{id, text, kind, evidence_ids, comparison?, strength, limitations}]
  source_support[{claim_id, source_id, retrieved_text_scope, locator,
                  quoted_excerpt?, assessment, reviewer_provenance}]
  figures/tables[{id, source_measurement_ids, transformation_ids, units, caption}]
```

- A numeric claim must link to the right metric, condition, unit and transformation, not merely match any number somewhere in the run. Existing literal matching explicitly cannot validate direction or meaning; retain it only as a supplemental lint.
- Check signed effects, percentages versus percentage points, uncertainty definitions and sample sizes from the declared transformation. A statistical-significance claim requires an actual valid recorded statistical test; no automatic paired t-test solely because the upstream writing prompt mentions one.
- Domain adapters validate classification, regression, simulation or other experiment-specific protocol semantics; the shared renderer/reviewer works on generic evidence references. Proof-based claims can cite derivation steps and assumptions. Literature-first claims cite extracted source passages and search/exclusion records; they must not be forced through fake measured rows.
- Assess evidence at explicit levels: bibliographic existence; retrieved abstract/full text; passage relevance; claim support; independently reproduced result. Keep unknown/not-assessed distinct from false/passed. An abstract is enough for some narrow statements, not a blanket basis for detailed method/result claims.
- Use claim-to-source locators and excerpts where available. A DOI resolving is not a claim verification. Scientific conclusions, causal claims and novelty still require substantive review rather than a numeric/schema gate.

### 8. Local tool availability (read-only probes on 2026-10-18)

Available binaries: `/usr/bin/xelatex`, `pdflatex`, `lualatex`, `latexmk`, `bibtex`, `biber`, `pdftotext`, `pdfinfo`, `pdftoppm`, `mutool`, `fc-list`, `kpsewhich`. `tectonic` and `pandoc` were not found.

Confirmed TeX packages/classes: `ctexart.cls`, `fontspec.sty`, `booktabs.sty`, `longtable.sty`, `natbib.sty`, `amsmath.sty`, `hyperref.sty`, `newtxtext.sty`. Chinese font families include AR PL KaitiM/UMing, Droid Sans Fallback, WenQuanYi Zen Hei and Unifont. Therefore PDF generation and page previews can be implemented/tested locally without first installing a new system stack.

Both system Python and `.venv` can import `markdown_it`; neither probe found `pymupdf`, `fitz`, `pypdf`, `reportlab`, `weasyprint` or `mistune`. Use existing Poppler/MuPDF command-line tools for extraction/rendering if avoiding new dependencies. Availability on this host is not a deployment guarantee: add a public capability/preflight result and documented deployment requirements.

### 9. Actual baseline files, and what they do not prove

`ARC/docs/showcase/papers/` contains **eight actual readable PDFs**, not only website thumbnails. No corresponding `.tex` manuscript source was found by the file search; the repo does contain rendering code/style files. Read-only `pdfinfo` and `pdftotext` produced the following. Token counts are whitespace-separated extracted PDF tokens, include references, and are not clean main-text word counts.

| PDF | Pages | Extracted tokens | SHA-256 |
| --- | ---: | ---: | --- |
| `paper_I_random_matrix.pdf` | 16 | 7,262 | `77d909a2904dffdfd038792aeac41fa4c3d980d14e51258df6331214041eaafb` |
| `paper_II_weak_iv_estimators.pdf` | 14 | 6,184 | `b98e12819891d79038ce910f75ad25c98f5a69b433413b2e2020badef1f96229` |
| `paper_III_sir_seir_identifiability.pdf` | 18 | 7,423 | `e6051737fbdaf118f48ada1489d9c78ffb069b846df3352cca2a0114f39ac6c4` |
| `paper_IV_krylov_preconditioners.pdf` | 16 | 7,261 | `877607dd6f2fae72c7827ae4ce551824a5ec986a9fdd348120a0e9c2d93a6a1a` |
| `paper_V_gard_lora.pdf` | 17 | 7,938 | `973d22400deb6c28d6e6364410e90587b2ee4f6891f3ba24ba59c2d597d733fb` |
| `paper_VI_lace_exploration.pdf` | 11 | 4,494 | `1e1ea01ce3acaad13c978dabe45c6d257bf9920bc8903b0228249585bb820cca` |
| `paper_VII_fame_token_merging.pdf` | 10 | 3,042 | `ce423c1b0a248f2a7f9de8b5d68c767e9fc1180fdda8a9f18881a44df0b3e9ac` |
| `paper_VIII_craft_distillation.pdf` | 19 | 6,753 | `b7e8efa1ebc3504433c5f0fbdab7abfbbce6b993ab1ab8bf8ff9af6d5d2cb9d7` |

Current `deliverables/paper/ResearchPilot_示例论文.pdf` is 7 pages, 1,031 extracted whitespace tokens and **2,527 CJK characters**; SHA-256 `fd2de6f14ded1fd4644cf9a157a4b18236b38fee6c7ce1958469a67325ada6b0`. This demonstrates why page count is misleading: tables, whitespace and dedicated figure pages can create a seven-page document from a short Chinese report. English and Chinese counts are not directly comparable. These probes verified extractability, not visual or scientific quality.

#### Mandatory comparative acceptance method

1. **Technical fidelity suite:** demonstrate upstream-aligned outline/section writing/review/revision behavior, inline citation resolution, math/tables/multiple figures, a working final PDF and unpacked reproduction. These are objectively testable capabilities, not a claim that generated science matches upstream.
2. **Recorded exemplar comparison:** archive the chosen upstream PDF identity/hash and compare it to a new local output for paper organization, citation presentation, mathematical notation, figure/table readability, full-section argument and code/data discoverability. Use an appropriate empirical exemplar; explicitly label this a cross-topic exemplar comparison. Existing showcase PDFs permit this immediately, even without live upstream credentials.
3. **Paired research evaluation for outcome claims:** run upstream and the integrated system on the same prespecified feasible topic, language, input data, literature access, model/provider, seed policy and comparable compute/token budget; record versions and unavoidable differences. Prefer three representative topics (including one outside the current missingness classification template) and repeated runs before broad parity claims. Keep both final PDFs, sources, evidence, costs and execution logs.
4. **Score substance separately from appearance:** use topic-specific science criteria plus the upstream meta-rubric in `ARC/experiments/arc_bench/config/_meta_paper_quality.json`. It explicitly says “score on substance, not surface polish” and separates paper content, code orchestration, visual communication and content accuracy. Assess methods reproducibility, numeric traceability, claim calibration, literature positioning, interpretation, limitations, appropriate uncertainty, captions/units, and code execution. The upstream manual rubric is not automatically run by its pipeline.
5. **Blind review and audit:** strip system identity, have at least two independent reviews (human review preferred; a different model may supplement), preserve score rationales with page/claim/evidence anchors, and manually inspect all pages plus a sample of references and quantitative claims. Reviewer disagreement remains visible. An author-model score is not independent validation.
6. **Predeclare pass criteria:** all technical hard gates pass; no fabricated key result/citation, missing mandatory PDF or broken reproduction; no critical scientific error. For an initial paired benchmark, require no material regression in evidence soundness/reproducibility and comparable or improved structure/presentation under the same rubric; report dimension scores and disagreements, not only a single average. Numerical “noninferiority margins” require an agreed scale and enough runs, so one pair cannot certify broad parity.

If only exemplar comparison is feasible, completion reporting must say “pipeline/format acceptance passed; cross-topic exemplar comparison completed; same-condition scientific-output parity not yet established.” The planning acceptance must require at least a real recorded exemplar comparison, not only screenshots of a template or unit tests.

### 10. Tests and acceptance evidence to add or update

Existing relevant tests:

- `tests/test_science.py:213`: measured-table/unknown-citation behavior; PDF log overflow <=5 pt, glyph presence and figure-before-references checks at `:299`–`:333`.
- `tests/test_science.py:339` onward: negative signs, percentage rounding, percentage-point clause scope and measurement-count checks.
- `tests/test_writer_evidence.py:9`: saved reproduction files rather than the current host environment.
- `tests/test_runtime.py:302`, `:414`: full writer/reviewer evidence; `:680`: draft generation distinct from passed review; `:891`: no duplicate manuscript evidence registration; `:923`: local figure copies.
- `tests/test_runtime.py:1009` currently asserts the 2,000–3,500-character instruction; this must change to the new versioned profile contract rather than preserve the short-paper defect.
- `tests/test_deliverables.py`: classification CSV numeric-cell validation only; extend to publication manifests and generic metric schemas.
- Upstream tests worth consulting for cases: `ARC/tests/test_rc_templates.py` math/citation/table/figure conversion, `test_rc_citation_resolve.py`, `test_rc_citation_verify.py`, `test_paper_verifier.py`, `test_reviewer_llm.py`.

Necessary regression/contract coverage:

1. A draft fails a substantive review, revisions change the affected text, issue IDs become resolved only after recheck, and the final PDF uses revised content. Budget exhaustion preserves a draft and never promotes ready.
2. Citation groups, DOI aliases, duplicate records, stable keys, Unicode author names, unknown IDs, uncited bibliography entries and citation changes after export candidate; final PDF/source/bib agree exactly. No unresolved `?` marks or silent dropped citations.
3. Real bilingual compilation fixture with inline and multiline math, escaped prose symbols, ordered lists, scholarly tables, at least two distinct figures and cross-references. Inspect actual logs/extracted pages; a mocked `%PDF` header does not pass layout acceptance.
4. Missing compiler, compile timeout, invalid source, missing asset, stale prior PDF and overflow all produce explicit failed/pending publication gates. A failed rerun cannot register an old PDF as current. Successful verification JSON must include compile status and digest.
5. Final package excludes stage internals/stale artifacts, has one obvious paper PDF, valid checksums, complete local styles/assets and relative reproduction paths. Extract into a new directory and run the documented reproduction command; no ResearchPilot installation or original workspace paths required.
6. Frontend defaults to inline PDF/current final artifacts, offers explicit source/history links, preserves real draft/error states, and works on desktop/mobile with no page-wide overflow. Changing runs/revisions must not show another run's PDF.
7. Generic evidence checks distinguish same-valued but wrong-condition measurements, units, transformations, uncertainty and unsupported significance claims. Include at least one non-classification example and one literature-only evidence package; no fake `accuracy` fields to satisfy tests.
8. Stage summaries and diagnostics link to registered artifacts; normal output view never relies on hard-coded filenames or low-level storage revision paths.

Required project checks remain `.venv/bin/ruff check backend tests scripts`, `.venv/bin/pytest -q`, `npm --prefix frontend run typecheck`, `npm --prefix frontend run build`, actual browser/API flow, real model-backed end-to-end research run(s), final PDF visual inspection and updated `scripts/verify_deliverables.py` evidence. The research probes here did not execute those implementation checks.

### Related specs and files found

- `.trellis/spec/backend/research-contracts.md`: current authoritative state, evidence, registration, source resolution and optional PDF behavior; needs deliberate updates for full research schema and mandatory final PDF gate.
- `.trellis/spec/frontend/workbench-contracts.md`: backend state ownership, valid-current artifact selection, safe Markdown and downloads by artifact ID; extend for publication projections and process/history separation.
- `.trellis/spec/guides/cross-layer-thinking-guide.md`: one owner for payload validation/projection; use it for final deliverables instead of frontend filename heuristics.
- `backend/researchpilot/tools/README.md`: current bounded classification scientific tool contract and renderer signature; new generic contracts should supersede rather than silently contradict it.
- `backend/researchpilot/{schemas,api,storage,service}.py`: typed snapshot/artifact boundary, path-contained download, ZIP packaging and artifact registration owners.
- `backend/researchpilot/agents/{runtime,schemas}.py`: current one-call writing/review orchestration and manuscript/review response schemas.
- `frontend/src/{App.tsx,styles.css,api/types.ts,api/client.ts}`: current monolithic paper/artifact presentation and API consumers.
- `deliverables/paper/`: actual current Chinese Markdown/TeX/PDF/BibTeX and one figure; `deliverables/validation/paper-contact-sheet.png` is an existing preview, not comparative evidence.

## Caveats / Not Found

- This is source-grounded research, not an implementation or a claim of publication-quality output. No new paper was generated, no live upstream/local paired run was executed, and no PDF page images were visually inspected in this research.
- Upstream source is large and evolving; anchors refer only to the inspected local snapshot. Pin a revision/source digest before copying code or using it as a benchmark dependency. Do not treat version string `0.5.0` as proof of the download's exact provenance.
- No upstream showcase `.tex` manuscript files were found. PDFs can be used as recorded exemplars, while source/evidence reproducibility of those showcase papers is not established here.
- Local tools are sufficient for immediate PDF/layout work, but deployment/package prerequisites still need explicit checks.
- Chinese target ranges, new API/manifest names and exact layout thresholds above are proposed design choices. Upstream English profiles and existing project checks motivate them; they are not validated output-quality guarantees.
- Broad scientific quality depends on actual research/evidence depth, not only publication engineering. An interface showing 23 labels, a longer prompt, a professional template or passing unit tests cannot establish AutoResearchClaw-level research outcomes.
