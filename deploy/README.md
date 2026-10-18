# ResearchPilot API service

The API serving the demo domain uses `127.0.0.1:8765`. Vite proxies `/api`
requests to that address through `RESEARCHPILOT_API_ORIGIN`. A running Vite
process can still return HTTP 500 when the API is stopped.

`researchpilot-api.service` keeps the API independent of a terminal session,
restarts it after exit, and starts it at boot when enabled. It is configured for
this checkout at `/root/program/huaweicompetition/1300000328`. For another host,
adjust `WorkingDirectory`, `ExecStart`, and the service account before installing.
Install project dependencies into `.venv` first. The application reads its root
`.env` itself; never copy credentials into the unit file.

Run from the project root with administrator privileges:

```bash
systemd-analyze verify deploy/researchpilot-api.service
install -m 0644 deploy/researchpilot-api.service /etc/systemd/system/researchpilot-api.service
systemctl daemon-reload
systemctl enable --now researchpilot-api.service
```

Check and maintain the service:

```bash
systemctl status researchpilot-api.service --no-pager
journalctl -u researchpilot-api.service -n 80 --no-pager
curl --fail http://127.0.0.1:8765/api/health
curl --fail https://researchpilot.us-sanjose2.xsms.eu.org/api/health
systemctl restart researchpilot-api.service
```

The unit manages only the API. The existing Vite process and domain reverse
proxy are separate services. Keep Vite configured with
`RESEARCHPILOT_API_ORIGIN=http://127.0.0.1:8765`; its default upstream is port
8000. Do not run a second API against the same research database. Stopping or
restarting the API can pause an active study, which then needs explicit resume
in the workbench. Existing completed results stay in the configured data directory.

To remove automatic startup while retaining research data:

```bash
systemctl disable --now researchpilot-api.service
```
