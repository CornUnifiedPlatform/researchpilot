# Research: pinned source and dependency preflight

- Date: 2026-10-18
- Scope: preparation while final implementation approval is pending; no product source edits, dependency installation, model calls or generated-program execution.

## Verified source identity

The public GitHub commit API returned AutoResearchClaw commit `be4ba4755bf1b52220f25e13b2293b5956590070`, tree `06deee20510ad5a2f9b9e82718882ea3723c383f`. A codeload archive fetched at this exact commit has SHA-256 `d09e6654177273a4f9dca208b2787c04c6d0b77a703b953ea7e7e11206b3e9fd`.

All 356 selected core files (`researchclaw/**`, `pyproject.toml`, `LICENSE`, excluding caches) exactly match the previously researched moving-branch extraction: no changed, added or missing files. The core content fingerprint remains `64f4c4102c14fa5daf4b683ec92824c7b595752198fec273c2f5980feeebcf7c`, covering 3,386,395 bytes. This resolves the earlier source-identity uncertainty for that file set.

Sources:

- Commit: https://github.com/aiming-lab/AutoResearchClaw/commit/be4ba4755bf1b52220f25e13b2293b5956590070
- API: https://api.github.com/repos/aiming-lab/AutoResearchClaw/commits/be4ba4755bf1b52220f25e13b2293b5956590070
- Archive: https://codeload.github.com/aiming-lab/AutoResearchClaw/tar.gz/be4ba4755bf1b52220f25e13b2293b5956590070
- Machine-readable evidence: `upstream-provenance.json` in this directory.
- Temporary verified extraction: `/tmp/researchpilot-arc-pinned-be4ba475`. This is a preparation cache, not a product runtime dependency.

The package declares version 0.5.0, Python >=3.11 and MIT. Mandatory declared dependencies are PyYAML, Rich, arxiv and NumPy. Incorporation still requires original notices, an explicit copied-module/resource inventory and local patch provenance; source verification does not mean those implementation steps are finished.

## Static import findings

A conservative AST walk starting from the nine stage implementations, CodeAgent, contracts, prompts and config reaches 138 internal modules. It includes function-local and optional imports, so this is an over-approximation, not a proven minimal runtime closure. Full results are in `upstream-import-closure.json`.

The closure reaches HITL workshops/session state, MetaClaw, OpenCode and nonlocal experiment sandboxes. This confirms that simply copying the stage files and disabling config flags will not create a clean core package. The planned explicit adapter boundaries must remove or redirect these import paths, then prove the retained package imports and runs from its installed distribution.

External import roots include arxiv, PyYAML, HTTPX, NumPy, SciPy, matplotlib, Pillow, and optional fitz/google/huggingface_hub/crawl4ai/scholarly/tavily paths. Optional branches should be deliberately retained or excluded; do not install every discovered package just to satisfy static reachability.

Read-only package metadata in the existing project venv: PyYAML 6.0.3, Rich 15.0.0, NumPy 2.5.4, SciPy 1.18.1, openJiuwen 0.1.19 and markdown-it-py 4.2.0 are installed; `arxiv` is absent. This is environment evidence, not a new dependency lock or import/runtime validation.

## Status

The preparation reduces source provenance and packaging uncertainty without changing the final reviewed product scope. The task remains `planning`; the final implementation approval requested after the completed PRD/design/plan has not been received. Do not treat an automatic goal-continuation message as approval to start implementation.
