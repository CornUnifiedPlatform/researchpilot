from __future__ import annotations

import asyncio
import io
import os
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from researchpilot.tools.generated_execution import GeneratedExecutionService, IsolationError

live = pytest.mark.skipif(
    os.environ.get("RESEARCHPILOT_ISOLATION_TESTS") != "1",
    reason="Set RESEARCHPILOT_ISOLATION_TESTS=1 for actual local Docker acceptance tests",
)


def executor(tmp_path: Path, **overrides) -> GeneratedExecutionService:
    settings = SimpleNamespace(project_root=tmp_path, data_dir=tmp_path, **overrides)
    return GeneratedExecutionService(settings)


def project(tmp_path: Path, code: str) -> Path:
    directory = tmp_path / "project"
    directory.mkdir()
    (directory / "main.py").write_text(code)
    return directory


async def test_missing_runtime_fails_closed_without_executing_source(tmp_path: Path) -> None:
    sentinel = tmp_path / "must-not-exist"
    directory = project(tmp_path, f"open({str(sentinel)!r}, 'w').write('unsafe')")
    service = executor(tmp_path, docker_binary="/missing/researchpilot-docker")
    with pytest.raises(IsolationError) as error:
        await service.run_project(
            {"project_dir": str(directory)}, workspace=tmp_path, cancelled=lambda: False
        )
    assert error.value.code == "isolation_unavailable"
    assert not sentinel.exists()
    assert (await service.preflight())["ready"] is False


@pytest.mark.parametrize("entry", ["../main.py", "/tmp/main.py", "main.py;touch /tmp/x", "-c"])
async def test_entrypoint_rejects_escape_and_shell_command(tmp_path: Path, entry: str) -> None:
    directory = project(tmp_path, "print('safe')")
    with pytest.raises(IsolationError):
        await executor(tmp_path).run_project(
            {"project_dir": str(directory), "entry_point": entry},
            workspace=tmp_path,
            cancelled=lambda: False,
        )


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "secret", "fifo"])
def test_input_special_files_and_secrets_are_rejected(tmp_path: Path, kind: str) -> None:
    directory = project(tmp_path, "print('safe')")
    outside = tmp_path / "private"
    outside.write_text("sentinel")
    if kind == "symlink":
        (directory / "leak").symlink_to(outside)
    elif kind == "hardlink":
        os.link(outside, directory / "leak")
    elif kind == "secret":
        (directory / ".env").write_text("API_KEY=test")
    else:
        os.mkfifo(directory / "pipe")
    staging = tmp_path / "staging"
    staging.mkdir()
    with pytest.raises(IsolationError, match="input|files|project|Hardlink"):
        executor(tmp_path)._stage_inputs(directory, staging)


@pytest.mark.parametrize("kind", ["../outside", "/absolute", "symlink", "hardlink", "device"])
def test_output_archive_rejects_nonregular_paths_without_importing(
    tmp_path: Path,
    kind: str,
) -> None:
    archive = tmp_path / "output.tar"
    with tarfile.open(archive, "w") as stream:
        valid = tarfile.TarInfo("result.json")
        valid.size = 2
        stream.addfile(valid, io.BytesIO(b"{}"))
        invalid = tarfile.TarInfo(kind)
        if kind in {"symlink", "hardlink"}:
            invalid.type = tarfile.SYMTYPE if kind == "symlink" else tarfile.LNKTYPE
            invalid.linkname = "/etc/passwd"
        elif kind == "device":
            invalid.type = tarfile.CHRTYPE
        stream.addfile(invalid)
    directory = tmp_path / "project"
    directory.mkdir()
    staging = tmp_path / "staging"
    staging.mkdir()
    with pytest.raises(IsolationError):
        executor(tmp_path)._import_outputs(archive, directory, staging)
    assert list(directory.iterdir()) == []


async def test_allocated_timeout_reaches_container_and_wait_without_fixed_ceiling(
    tmp_path, monkeypatch
):
    service = executor(tmp_path)
    directory = project(tmp_path, "print('controlled')")
    commands = []

    async def command(args, **kwargs):
        commands.append((args, kwargs))
        if args[:2] == ["image", "inspect"]:
            return {"returncode": 0, "stdout": "sha256:" + "a" * 64 + " cpu-offline-v1"}
        # Simulate cancellation during the actual program, preserving cleanup.
        return {"returncode": 0, "cancelled": True, "timed_out": False}

    monkeypatch.setattr(service, "_command", command)
    result = await service.run_project(
        {"project_dir": str(directory), "timeout_seconds": 28_800_000},
        workspace=tmp_path, cancelled=lambda: False,
    )
    creation = next(args for args, _ in commands if args[0] == "run")
    assert "--ulimit=cpu=28800000:28800001" in creation
    assert creation[-1] == "28800090"
    assert any(kwargs.get("timeout") == 28_800_000 for _, kwargs in commands)
    assert result["timeout_seconds"] == 28_800_000
    assert result["cancelled"] and commands[-1][0][:2] == ["rm", "--force"]


@live
async def test_live_large_allocation_reaches_kernel_cpu_limit(tmp_path):
    directory = project(tmp_path, (
        "import resource\n"
        "assert resource.getrlimit(resource.RLIMIT_CPU) == (28800000, 28800001)\n"
        "print('large allocation accepted')\n"
    ))
    result = await executor(tmp_path).run_project(
        {"project_dir": str(directory), "timeout_seconds": 28_800_000},
        workspace=tmp_path, cancelled=lambda: False,
    )
    assert result["returncode"] == 0, result
    assert "large allocation accepted" in result["stdout"]
    assert result["timeout_seconds"] == 28_800_000


@live
async def test_live_science_network_secrets_and_resource_policy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinel = tmp_path / "outside-private-file"
    sentinel.write_text("must never be visible")
    monkeypatch.setenv("API_KEY", "fixture-credential-must-not-leak")
    code = """
import json, os, pathlib, socket, resource, signal
import numpy as np
from sklearn.linear_model import LinearRegression
import matplotlib.pyplot as plt
x = np.arange(20, dtype=float).reshape(-1, 1)
y = 3 * x[:, 0] + 2
model = LinearRegression().fit(x, y)
blocked = False
try:
    socket.create_connection(('198.51.100.1', 9), timeout=0.2)
except OSError:
    blocked = True
assert blocked
assert 'API_KEY' not in os.environ and 'OPENAI_API' not in os.environ
assert not pathlib.Path(SENTINEL).exists()
assert not pathlib.Path('/var/run/docker.sock').exists()
assert os.getuid() == 65534
for target in [1, int(pathlib.Path('/proc/1/task/1/children').read_text().split()[0])]:
    try:
        os.kill(target, signal.SIGSTOP)
    except PermissionError:
        pass
    else:
        raise AssertionError('Generated code can disable the lifetime deadline')
assert pathlib.Path('/sys/fs/cgroup/memory.max').read_text().strip() == '2147483648'
assert pathlib.Path('/sys/fs/cgroup/pids.max').read_text().strip() == '128'
assert pathlib.Path('/sys/fs/cgroup/cpu.max').read_text().split() == ['200000', '100000']
assert resource.getrlimit(resource.RLIMIT_NOFILE) == (256, 256)
try:
    pathlib.Path('/input/modified').write_text('denied')
except OSError:
    pass
else:
    raise AssertionError('Input mount is writable')
metrics = {'slope': float(model.coef_[0]), 'intercept': float(model.intercept_)}
pathlib.Path('metrics.json').write_text(json.dumps(metrics))
plt.plot(x[:,0], model.predict(x)); plt.savefig('result.png')
print('network/private-input checks passed')
""".replace("SENTINEL", repr(str(sentinel)))
    directory = project(tmp_path, code)
    service = executor(tmp_path)
    preflight = await service.preflight()
    assert preflight["ready"], preflight
    result = await service.run_project(
        {"project_dir": str(directory)}, workspace=tmp_path, cancelled=lambda: False
    )
    assert result["returncode"] == 0, result
    assert result["metrics"]["slope"] == pytest.approx(3.0)
    assert result["metrics"]["intercept"] == pytest.approx(2.0)
    assert {"metrics.json", "result.png"} <= set(result["artifacts"])
    assert (directory / "result.png").read_bytes().startswith(b"\x89PNG")
    assert result["provenance"]["image_id"] == preflight["image_id"]
    assert len(result["provenance"]["output_sha256"]["metrics.json"]) == 64
    missing = await service._command(["inspect", result["provenance"]["container_name"]])
    assert missing["returncode"] != 0


@live
@pytest.mark.parametrize("control", ["timeout", "cancel", "task_cancel"])
async def test_live_timeout_cancellation_kills_container_descendants(
    tmp_path: Path,
    control: str,
) -> None:
    directory = project(
        tmp_path,
        """
import pathlib, subprocess, sys, time
subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], start_new_session=True)
pathlib.Path('started').write_text('yes')
while True:
    pass
""",
    )
    service = executor(tmp_path)
    cancelled = False
    task = asyncio.create_task(
        service.run_project(
            {"project_dir": str(directory), "timeout_seconds": 1.5 if control == "timeout" else 60},
            workspace=tmp_path,
            cancelled=lambda: cancelled,
        )
    )
    # Poll the actual owned container and its marker, not elapsed intent.
    name = None
    for _ in range(100):
        listing = await service._command(
            [
                "ps",
                "--filter",
                "name=researchpilot-exec-",
                "--format",
                "{{.Names}}",
            ]
        )
        for candidate in listing["stdout"].splitlines():
            marker = await service._command(["exec", candidate, "test", "-f", "/work/started"])
            if marker["returncode"] == 0:
                name = candidate
                break
        if name:
            break
        await asyncio.sleep(0.05)
    assert name, "Fixture never started in the actual container"
    if control == "cancel":
        cancelled = True
    elif control == "task_cancel":
        task.cancel()
    if control == "task_cancel":
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 15)
    else:
        result = await asyncio.wait_for(task, 15)
        assert result["timed_out"] if control == "timeout" else result["cancelled"]
        assert result["returncode"] != 0
    missing = await service._command(["inspect", name])
    assert missing["returncode"] != 0


@live
async def test_live_workspace_capacity_is_kernel_bounded(tmp_path: Path) -> None:
    directory = project(
        tmp_path,
        """
import errno, pathlib
try:
    for n in range(20):
        pathlib.Path(f'chunk-{n}').write_bytes(b'x' * 1024 * 1024)
except OSError as error:
    assert error.errno in (errno.ENOSPC, errno.EFBIG), error
    print('filesystem limit enforced')
else:
    raise AssertionError('Output filesystem was not bounded')
""",
    )
    result = await executor(tmp_path, execution_output_mb=4).run_project(
        {"project_dir": str(directory)},
        workspace=tmp_path,
        cancelled=lambda: False,
    )
    assert result["returncode"] == 0, result
    assert "filesystem limit enforced" in result["stdout"]
    assert sum(path.stat().st_size for path in directory.iterdir()) <= 4 * 1024 * 1024


@live
async def test_live_workspace_allows_atomic_replacement_above_old_256mb_capacity(tmp_path):
    directory = project(tmp_path, """
from pathlib import Path
for name in ('results.bin', 'results.tmp'):
    with Path(name).open('wb') as stream:
        for _ in range(140):
            stream.write(b'x' * 1024 * 1024)
Path('results.tmp').replace('results.bin')
""")
    result = await executor(tmp_path).run_project(
        {"project_dir": str(directory)}, workspace=tmp_path, cancelled=lambda: False,
    )
    assert result["returncode"] == 0, result["stderr"]
    assert (directory / "results.bin").stat().st_size == 140 * 1024 * 1024
    assert not (directory / "results.tmp").exists()


@live
async def test_live_full_workspace_keeps_diagnostic_instead_of_becoming_code_repair(tmp_path):
    directory = project(tmp_path, """
from pathlib import Path
with Path('results.tmp').open('wb') as stream:
    for _ in range(20):
        stream.write(b'x' * 1024 * 1024)
""")
    result = await executor(tmp_path, execution_output_mb=4).run_project(
        {"project_dir": str(directory)}, workspace=tmp_path, cancelled=lambda: False,
    )
    assert result["returncode"] != 0
    assert result["failure_code"] == "execution_workspace_full"
    assert "4 MB" in result["failure_message"]
    assert "results.tmp" in result["provenance"]["output_sha256"]


def test_workspace_capacity_can_be_configured_without_a_fixed_upper_ceiling(tmp_path, monkeypatch):
    from researchpilot.config import Settings

    monkeypatch.setenv("RESEARCHPILOT_EXECUTION_OUTPUT_MB", "1536")
    monkeypatch.setenv("RESEARCHPILOT_EXECUTION_LOG_BYTES", str(20 * 1024 * 1024))
    settings = Settings.load(tmp_path)
    assert GeneratedExecutionService(settings).output_bytes == 1536 * 1024 * 1024
    assert GeneratedExecutionService(settings).max_output == 20 * 1024 * 1024


@live
async def test_live_large_scientific_log_completes_without_old_64kb_termination(tmp_path):
    directory = project(tmp_path, "for n in range(10000): print('condition=cell seed=', n)")
    result = await executor(tmp_path).run_project(
        {"project_dir": str(directory)}, workspace=tmp_path, cancelled=lambda: False,
    )
    assert result["returncode"] == 0 and not result["output_limit_exceeded"]
    assert len(result["stdout"]) > 65536 and len(result["stdout"].splitlines()) == 10000


@live
async def test_live_stdout_limit_and_unsafe_output_rejected(tmp_path: Path) -> None:
    directory = project(tmp_path, "while True: print('x' * 1024)")
    service = executor(tmp_path, execution_max_output_chars=2048)
    result = await service.run_project(
        {"project_dir": str(directory)}, workspace=tmp_path, cancelled=lambda: False
    )
    assert result["output_limit_exceeded"]
    assert result["failure_code"] == "execution_log_limit"
    assert result["returncode"] != 0
    assert len(result["stdout"]) <= 2048
    (directory / "main.py").write_text("import os; os.symlink('/etc/passwd', 'leak')")
    with pytest.raises(IsolationError, match="Nonregular"):
        await executor(tmp_path).run_project(
            {"project_dir": str(directory)}, workspace=tmp_path, cancelled=lambda: False
        )
    assert not (directory / "leak").exists()


@live
async def test_live_chinese_pdf_math_citations_and_shell_escape_disabled(tmp_path: Path) -> None:
    directory = tmp_path / "paper"
    directory.mkdir()
    (directory / "paper.tex").write_text(r"""
\documentclass[fontset=none]{ctexart}
\usepackage{fontspec,amsmath,natbib,hyperref}
\setCJKmainfont{Noto Serif CJK SC}
\begin{document}
\section{真实编译测试}
Equation $y=3x+2$ and Chinese 中文引用~\citep{sample}.
\immediate\write18{touch shell-escape-ran}
\begin{thebibliography}{1}
\bibitem[Test(2024)]{sample} Test. Reference for the compiler fixture. 2024.
\end{thebibliography}
\end{document}
""")
    result = await executor(tmp_path).compile_latex(
        {
            "source_dir": str(directory),
            "tex_file": "paper.tex",
            "language": "zh",
            "timeout_seconds": 120,
        },
        workspace=tmp_path,
        cancelled=lambda: False,
    )
    assert result["returncode"] == 0, result
    assert Path(result["pdf_path"]).read_bytes().startswith(b"%PDF-")
    text = Path(result["text_path"]).read_text()
    assert "真实编译测试" in text and "中文引用" in text
    assert "Reference for the compiler fixture" in text
    log = Path(result["log_path"]).read_text()
    assert "There were undefined citations" not in log
    assert "Citation `sample'" not in log
    assert not (directory / "shell-escape-ran").exists()


@live
async def test_live_failed_compile_never_returns_stale_pdf(tmp_path: Path) -> None:
    directory = tmp_path / "paper"
    directory.mkdir()
    (directory / "paper.tex").write_text(r"\documentclass{missing-fixture-class}\begin{document}x")
    (directory / "paper.pdf").write_bytes(b"%PDF-stale")
    result = await executor(tmp_path).compile_latex(
        {"source_dir": str(directory), "tex_file": "paper.tex"},
        workspace=tmp_path,
        cancelled=lambda: False,
    )
    assert result["returncode"] != 0
    assert result["pdf_path"] is None
    assert "paper.pdf" not in result["artifacts"]


@live
async def test_live_memory_and_process_limits_are_enforced(tmp_path: Path) -> None:
    directory = project(tmp_path, "buffer = bytearray(512 * 1024 * 1024)")
    service = executor(tmp_path, execution_memory_mb=128, execution_pids=16)
    result = await service.run_project(
        {"project_dir": str(directory)},
        workspace=tmp_path,
        cancelled=lambda: False,
    )
    assert result["returncode"] == 137, result
    (directory / "main.py").write_text("""
import errno, subprocess
children = []
try:
    for _ in range(30):
        children.append(subprocess.Popen(['sleep', '120'], start_new_session=True))
except OSError as error:
    assert error.errno == errno.EAGAIN, error
    print('process limit enforced')
else:
    raise AssertionError('Process count was not bounded')
# Deliberately leave children alive: the trusted collector must kill them.
""")
    result = await service.run_project(
        {"project_dir": str(directory)},
        workspace=tmp_path,
        cancelled=lambda: False,
    )
    assert result["returncode"] == 0, result
    assert "process limit enforced" in result["stdout"]
    missing = await service._command(["inspect", result["provenance"]["container_name"]])
    assert missing["returncode"] != 0


@live
async def test_live_previous_results_cannot_masquerade_as_fresh_outputs(tmp_path: Path) -> None:
    directory = project(tmp_path, "print('No measurements produced')")
    (directory / "metrics.json").write_text('{"previous": 1}')
    service = executor(tmp_path)
    result = await service.run_project(
        {"project_dir": str(directory)},
        workspace=tmp_path,
        cancelled=lambda: False,
    )
    assert result["returncode"] == 0
    assert "metrics" not in result
    assert "metrics.json" not in result["artifacts"]
    (directory / "main.py").write_text(
        "from pathlib import Path; Path('metrics.json').write_text('{\"previous\": 1}')"
    )
    result = await service.run_project(
        {"project_dir": str(directory)},
        workspace=tmp_path,
        cancelled=lambda: False,
    )
    assert result["metrics"] == {"previous": 1}
    assert "metrics.json" in result["artifacts"]
