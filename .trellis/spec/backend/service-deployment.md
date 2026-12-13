# Local service deployment

## 1. Scope / trigger

Read when changing persistent startup, service ports, proxy configuration or
deploying a new frontend/backend checkout on this host.

## 2. Signatures

- `deploy/researchpilot-api.service`: `.venv/bin/researchpilot serve --host 127.0.0.1 --port 8765`.
- `deploy/researchpilot-frontend.service`: `/usr/bin/node` runs the existing Vite
  server on `127.0.0.1:5173 --strictPort` from `frontend/`.
- Install units in `/etc/systemd/system/`, run `systemctl daemon-reload`, then
  `systemctl enable --now researchpilot-api.service researchpilot-frontend.service`.
- Both units use `Restart=always`, `RestartSec=3` and `WantedBy=multi-user.target`.

## 3. Contracts

The frontend sets `RESEARCHPILOT_API_ORIGIN=http://127.0.0.1:8765`; Vite's
development default is otherwise port 8000. The existing domain proxy routes to
5173. Provider credentials stay in the root `.env`, read only by the backend;
unit files contain no credentials. Frontend and backend restart independently.

Before taking over a port, identify its current process and stop only that
process. Do not start a second API against the same database. Installing a
frontend unit or running `daemon-reload` does not require restarting the API.
An API restart can pause active research; keep the process running for a
frontend-only deployment. After backend code changes, source edits alone do not
reload the running API: schedule the restart after the study finishes or is paused.

## 4. Validation and error matrix

| Condition | Required behavior |
| --- | --- |
| Port 5173 occupied | Identify and replace the old frontend; do not choose another port silently |
| API health succeeds but `/api/workflow` returns 404 | Check for an old API process before diagnosing a connection failure |
| API study running during frontend changes | Preserve API PID and study state |
| New host or checkout path | Adjust unit paths and service account before installation |

## 5. Good / base / bad cases

Good: replace the frontend process with its unit while the API study continues.
Base: both units are active and enabled; the public page and API return 200.
Bad: restart the API just to apply frontend changes, or point Vite at port 8000
while this deployment's API listens on 8765.

## 6. Required checks

Run `systemd-analyze verify` for both unit files. After installation, check
`systemctl is-active` and `is-enabled` for both, the local frontend's
`/api/health`, and the public `/`, `/api/health`, `/api/workflow`. For a
frontend-only change, confirm the API PID is unchanged and an active study is
still running. These checks do not create research runs or call a model.

## 7. Wrong versus correct

Wrong: kill all Node/Python processes or restart both services unconditionally.
Correct: manage the named service independently and verify its actual endpoint.
