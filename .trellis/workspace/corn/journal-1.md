# Journal - corn (Part 1)

> AI development session journal
> Started: 2026-10-17

---



## Session 1: ResearchPilot completed and validated
<!-- trellis-session: v=2 fp=f4fd83d6fb9f0afd -->

**Date**: 2026-10-17
**Task**: ResearchPilot completed and validated
**Branch**: `main`

### Summary

Delivered a Chinese research workbench using official openJiuwen 0.1.19 Swarmflow, live gpt-6-astra research, CPU experiments, durable human intervention and complete exports. Final revision 5 contains 72 measured runs and 24 summaries; downloaded ZIP reproduced exactly in an isolated minimal environment. All 58 tests, Ruff, frontend typecheck/build, browser controls/downloads, seven-page manuscript PDF and 12-slide Chinese PPT passed. Added source ZIP, provenance and validation records; retained failures honestly and kept full-text scientific review explicit.

### Git Commits

| Hash | Message |
|------|---------|
| `4610ada` | feat: build ResearchPilot with reproducible CPU research and Chinese demo |

### Status

[OK] **Completed**


## Session 2: Demo service recovery and GitHub repository preparation
<!-- trellis-session: v=2 fp=7a6a04016e8adb2f -->

**Date**: 2026-10-18
**Task**: Demo service recovery and GitHub repository preparation
**Branch**: `main`

### Summary

Closed out the ResearchPilot follow-up fixes and prepared the repository for CornUnifiedPlatform/researchpilot. The main research task remains completed and archived; no new task was created.

### Main Changes

- Allowed the demo domain and installed an enabled systemd API service on port 8765 with verified automatic restart.
- Preserved source, dependency locks, documentation, Chinese presentation, paper and reproducible example artifacts. Added shared Trellis/Codex tooling and ignore rules for credentials, runtime data, dependencies, builds and local session state.

### Git Commits

| Hash | Message |
|------|---------|
| `9b6755d` | fix(deploy): keep the research API available behind the demo domain |
| `5a2cee8` | chore(repo): share Trellis tooling and ignore local runtime files |

### Testing

- [OK] Ruff passed; all 58 pytest tests passed; frontend typecheck and production build passed.
- [OK] Public-domain browser checks passed for research detail, result images, paper preview and ZIP/PDF downloads. API restart recovery passed.
- [OK] Scanned reachable Git blobs and prospective files, including archive members and PDF text; found no configured credentials, common credential signatures or environment files.

### Status

[OK] **Completed**
