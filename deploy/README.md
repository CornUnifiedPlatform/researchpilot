# ResearchPilot services

The API serving the demo domain uses `127.0.0.1:8765`. Vite proxies `/api`
requests to that address through `RESEARCHPILOT_API_ORIGIN`. A running Vite
process can still return HTTP 500 when the API is stopped.

`researchpilot-api.service` and `researchpilot-frontend.service` keep both processes
independent of terminal sessions, restart them after exit, and start them at boot
when enabled. The frontend retains the existing Vite server on `127.0.0.1:5173`.
Both units are configured for this checkout at
`/root/program/huaweicompetition/1300000328`. For another host, adjust
`WorkingDirectory`, `ExecStart`, and the service account before installing.
Install backend dependencies into `.venv` and run `npm --prefix frontend ci`
first. The API reads the root `.env` itself; never copy credentials into a unit.

When replacing a manually started Vite process, stop only that frontend process
before starting its service so port 5173 is available. Keep the API running when
a study is active; installing the frontend does not require an API restart.

Run from the project root with administrator privileges:

```bash
systemd-analyze verify deploy/researchpilot-api.service deploy/researchpilot-frontend.service
install -m 0644 deploy/researchpilot-api.service /etc/systemd/system/researchpilot-api.service
install -m 0644 deploy/researchpilot-frontend.service /etc/systemd/system/researchpilot-frontend.service
systemctl daemon-reload
systemctl enable --now researchpilot-api.service researchpilot-frontend.service
```

`enable --now` starts inactive units and enables boot startup; it does not restart
an already running API. Check both services and their logs:

```bash
systemctl status researchpilot-api.service researchpilot-frontend.service --no-pager
journalctl -u researchpilot-api.service -n 80 --no-pager
journalctl -u researchpilot-frontend.service -n 80 --no-pager
curl --fail http://127.0.0.1:8765/api/health
curl --fail http://127.0.0.1:5173/api/health
curl --fail https://researchpilot.us-sanjose2.xsms.eu.org/api/health
```

Restart the frontend independently after changing its configuration:

```bash
systemctl restart researchpilot-frontend.service
```

The domain reverse proxy remains separate. The frontend unit sets
`RESEARCHPILOT_API_ORIGIN=http://127.0.0.1:8765`; Vite's default upstream is port
8000. Do not run a second API against the same research database. Stop or restart
the API only when no study is running, or after explicitly pausing it in the
workbench. Interrupted studies need explicit resume; completed results remain
in the configured data directory. When an API restart is appropriate, use:

```bash
systemctl restart researchpilot-api.service
```

To remove automatic startup while retaining research data:

```bash
systemctl disable --now researchpilot-api.service researchpilot-frontend.service
```

## Version 2 prerequisites and rollout

The 23-stage engine additionally requires a local Docker daemon and the pinned
CPU/document image. Build it before accepting research runs:

```bash
docker build -t researchpilot-cpu:1 deploy/containers
```

The API service account must have access to the configured Docker daemon. Set
`RESEARCHPILOT_EXECUTION_IMAGE` to the built image reference. The host needs Poppler
`pdfinfo` and `pdftotext` for independent PDF checks. XeLaTeX, BibTeX, fonts and
scientific execution dependencies are supplied by the container; see its README
for resource bounds and version pins. Generated code has no host-execution fallback.

Use a separate `RESEARCHPILOT_DATA_DIR` and port for validation. Do not run concurrent
API services against the same SQLite database. Back up SQLite consistently before
rollout (the SQLite backup API includes committed WAL content). Migrations preserve
legacy runs; they do not certify old papers or fabricate new stage results. A live
service restart should follow full API/browser/PDF/reproduction acceptance. Keep
the backup and previous checkout available for rollback.

For an independently hosted frontend, set `VITE_API_ORIGIN` during its build and
`RESEARCHPILOT_CORS_ORIGINS` on the API to the exact allowed browser origins. Keep
model credentials exclusively in the backend environment. The API contracts are
in `docs/api.md` and the running server's `/openapi.json`.
