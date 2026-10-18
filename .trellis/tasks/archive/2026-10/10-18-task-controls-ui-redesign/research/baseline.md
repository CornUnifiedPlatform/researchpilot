# Baseline research

## Read-only inspection, 2026-10-18

- Git worktree started clean on `feat/research-workflow-redesign`, HEAD `90d6e22`.
- API and frontend respond through ports 8765 and 5173 when accessed outside the restricted network namespace. Health reports ready/openjiuwen-swarmflow/0.1.19.
- Run `22c963d8e2ff4a06953a1298b26df3fd` was running automatically at `hypothesis_gen` during inspection. This is a snapshot observation, not a guarantee of its later stage.
- No run mutations or model calls were performed during planning.

## Source anchors

- `frontend/src/App.tsx:189`: current service card/version; `:263`: promotional home heading; `:314`: ornamental footer; `:475`: budget hint/advanced-settings split; `:651`: current usage metrics.
- `frontend/src/styles.css:42`: document-height flex app; `:43`: sidebar follows outer height; `:71`: auto margin anchors footer to sidebar bottom rather than viewport. Many 8–11px selectors confirm readability and small-copy issues.
- `backend/researchpilot/schemas.py:54`: existing limits, `:63`: creation mode; `:104`: token-only patch DTO.
- `backend/researchpilot/api.py:231`: token-only budget route; no settings/mode mutation route.
- `backend/researchpilot/storage.py:396`: paused/failed/completed-only token increases; `:1566`: manual-only stage gate creation; `:1623`: manual-mode repair approval check; `:2226`: transactional model budget enforcement.
- `backend/researchpilot/agents/research_runtime.py:58`: remaining budget reads the current snapshot; `:95`: CPU timeout allocated before each operation.
- `frontend/tests/workbench_browser.py`: existing browser regression owner for approvals, stale snapshots, PDF/history and mobile.

## Public reference inspection

Fetched public Radix Primitives, Ant Design component overview, and GitHub Issues pages successfully. Radix documents unstyled accessible components; Ant Design offers complete tables/forms/tabs; GitHub Issues is the functional navigation/list/detail reference. These were HTML source inspections, not full visual reviews of all products. The attempted Carbon UI-shell URL returned 404 and is not used as supporting evidence.

## Browser environment

The default Playwright launch failed because its requested Chromium build 1248 is absent. `/snap/bin/chromium` launches but returned ERR_ACCESS_DENIED on localhost navigation. Installed standalone Chromium 1243 works with `--no-sandbox --no-proxy-server` outside the restricted network namespace.

Successful browser measurements at 1440×900:

| Page | Document/sidebar height | Sidebar footer top | Visible without scrolling |
| --- | --- | --- | --- |
| Home | 1116px | 1012px | No |
| Task | 1465px | 1361px | No |

Screenshots: `/tmp/researchpilot-before-home.png` and `/tmp/researchpilot-before-task.png`. The task screenshot shows the inspected study had naturally entered failed status with `model_timeout` by the time of the browser read. No pause/resume/cancel commands were issued. Re-read current state before rollout.
