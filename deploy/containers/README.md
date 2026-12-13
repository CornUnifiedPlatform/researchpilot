# Isolated CPU and publication runtime

Build the prepared image once, from the repository root:

```bash
docker build --tag researchpilot-cpu:1 deploy/containers
```

The Dockerfile pins the Python base by digest, Debian repositories to the
2026-10-01 snapshot, and all Python dependencies by version and archive hashes.
The image includes NumPy, SciPy, pandas, scikit-learn, matplotlib, seaborn,
SymPy, statsmodels, XeLaTeX, BibTeX, Poppler and Noto CJK fonts. Installed package
manifests are `/opt/researchpilot-{python,system}-packages.txt`. Image builds may
use the network; generated experiments never do. Changing dependencies requires
reviewing `requirements.in`, regenerating `requirements.lock`, and rebuilding.

The service needs access to the local Linux Docker daemon at
`unix:///var/run/docker.sock`. It resolves `RESEARCHPILOT_EXECUTION_IMAGE`
(default `researchpilot-cpu:1`) to an immutable image ID before every execution.
Use a registry digest in production. The prepared image must carry the
`org.researchpilot.execution-policy=cpu-offline-v1` label. Missing Docker, image,
kernel resource enforcement or compiler capabilities produce a recoverable
failure; the service never runs generated Python or TeX on the host.

Only the host service can access Docker. Containers have no daemon socket, host
home, provider configuration or repository mount. The input project is validated
and copied into a fresh temporary directory, mounted read-only at `/input`.
Execution copies it to `/work`, a size-limited tmpfs; `/tmp` is a separate 128 MiB
tmpfs. The remaining root filesystem is read-only. Generated execution is CPU-only,
UID/GID 65534, without network or Linux capabilities, with no-new-privileges,
Docker's default seccomp/AppArmor policy and an init process. CPU, memory, swap,
PID, open-file, file-size, wall-time and stdout/stderr limits apply. There is no
automatic package installation, host-shell command interface or unisolated fallback.

The `/work` allocation defaults to 1 GiB and can be set through
`RESEARCHPILOT_EXECUTION_OUTPUT_MB`. Include the peak space for atomic replacement
(old and new result files coexist) when sizing it, within the container's memory
allocation. There is no application ceiling on this setting. An uncaught ENOSPC
failure preserves partial outputs and returns `execution_workspace_full`; the core
must stop with that environment error instead of asking a model to rewrite code.
The partial result cannot be selected as successful scientific evidence.
Stdout and stderr capture default to 16 MiB per stream, configured with
`RESEARCHPILOT_EXECUTION_LOG_BYTES` without an application upper ceiling. The old
64 KiB capture terminated ordinary per-condition scientific metric reporting.
A genuinely exceeded capture allocation records `execution_log_limit` and
preserves the failed receipt before stopping the stage; it must not invoke code
repair or be represented as a successful execution.

An inert root-owned `sleep` process, with every capability dropped, limits container
life to the requested execution deadline plus 90 seconds for setup/collection.
All Python/TeX/helper processes are explicitly UID/GID 65534 and cannot signal this
lifetime process. If the API host process crashes, the lifetime process still exits
and Docker removes the container and descendants automatically. This is an
independent backstop; normal cancellation removes it immediately.

After execution a trusted helper stops all surviving generated processes,
including detached children, before streaming a tmpfs archive to the service.
The service rejects symlinks, hardlinks, devices, traversal,
duplicate paths and oversized output, then imports regular files into the
attempt project. The container is forcibly removed on success, error, timeout,
cooperative cancellation and task cancellation. Result provenance records the
image ID, limits and input/output SHA-256 manifests. The artifact list contains
files written during this invocation; unchanged copied inputs cannot appear as
new results (copied inputs have a fixed timestamp). Measurements returned by a
generated program still require scientific validation by the research core.

LaTeX uses the same boundary: three XeLaTeX passes with `-no-shell-escape`, optional
BibTeX, restrictive `openin_any`/`openout_any`, and fresh output files. Poppler
extracts text and PDF information inside the container. Callers receive PDF/log/
text/info paths and must enforce citation, layout and evidence publication gates.

The image contains only preinstalled CPU dependencies. Network datasets must be
retrieved by a separate trusted acquisition service and included as regular input
files. Native executable files cannot run from the `noexec` project tmpfs; Python
programs and shipped native numerical libraries work. Additional native toolchains
or packages need an explicitly prepared image rather than weakening this boundary.

Run unit tests without Docker; run the actual isolation acceptance tests explicitly:

```bash
.venv/bin/pytest -q tests/test_generated_execution.py
RESEARCHPILOT_ISOLATION_TESTS=1 .venv/bin/pytest -q tests/test_generated_execution.py
```

The second command requires local Docker access and the built image. It runs
reviewed fixtures only, covering real numerical/plot artifacts, denied network
and outside files, resource limits, cancellation cleanup, output rejection and
Chinese/mathematical PDF compilation. It does not exercise model-generated
scientific quality; that remains an integrated real-research acceptance gate.
