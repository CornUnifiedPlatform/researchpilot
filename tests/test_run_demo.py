from __future__ import annotations

import importlib.util
import io
import json
import zipfile
from pathlib import Path

import httpx

_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "run_demo.py"
_SPEC = importlib.util.spec_from_file_location("run_demo", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_RUN_DEMO = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_RUN_DEMO)

RUN_ID = "805a18a8cfcd464f9d4c2b51c1f64e96"


def _bundle() -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("results.txt", "measured results")
    return stream.getvalue()


def _fake_api(snapshot: dict, bundle: bytes, *, allow_create: bool = False):
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "GET" and request.url.path == "/api/health":
            return httpx.Response(200, json={"status": "ok"}, request=request)
        if request.method == "GET" and request.url.path == "/api/config/public":
            return httpx.Response(200, json={"configured": True}, request=request)
        if allow_create and request.method == "POST" and request.url.path == "/api/runs":
            return httpx.Response(202, json=snapshot, request=request)
        if request.method == "GET" and request.url.path == f"/api/runs/{RUN_ID}":
            return httpx.Response(200, json=snapshot, request=request)
        if request.method == "GET" and request.url.path == f"/api/runs/{RUN_ID}/artifacts":
            return httpx.Response(200, json={"artifacts": []}, request=request)
        if request.method == "GET" and request.url.path == f"/api/runs/{RUN_ID}/export":
            return httpx.Response(200, content=bundle, request=request)
        return httpx.Response(404, json={"error": {"code": "not_found"}}, request=request)

    return httpx.MockTransport(handler), calls


def _install_client(monkeypatch, transport: httpx.MockTransport) -> None:
    client_type = httpx.Client

    def make_client(**kwargs):
        return client_type(transport=transport, **kwargs)

    monkeypatch.setattr(_RUN_DEMO.httpx, "Client", make_client)


def _snapshot(status: str) -> dict:
    return {
        "id": RUN_ID,
        "status": status,
        "current_stage": "export" if status == "completed" else "review",
        "active_revision": 3,
        "requested_model": "gpt-6-astra",
        "actual_models": ["gpt-6-astra"],
        "error": (
            None
            if status == "completed"
            else {"code": "review_failed", "message": "review failed"}
        ),
        "stages": [
            {"key": "brief", "status": "completed"},
            {"key": "export", "status": status},
        ],
    }


def test_run_demo_exports_existing_completed_run_without_creating_one(
    tmp_path, monkeypatch
) -> None:
    output_root = tmp_path / "demo"
    run_dir = output_root / RUN_ID
    run_dir.mkdir(parents=True)
    previous_diagnostics = b'{"status":"failed","message":"older failure"}\n'
    (run_dir / "diagnostics.json").write_bytes(previous_diagnostics)
    transport, calls = _fake_api(_snapshot("completed"), _bundle())
    _install_client(monkeypatch, transport)

    result = _RUN_DEMO.main(
        [
            "--run-id",
            RUN_ID,
            "--base-url",
            "http://researchpilot.test",
            "--output",
            str(output_root),
            "--deadline-seconds",
            "30",
            "--poll-seconds",
            "0.01",
        ]
    )

    assert result == 0
    assert not any(method == "POST" for method, _path in calls)
    assert ("GET", "/api/config/public") not in calls
    assert ("GET", f"/api/runs/{RUN_ID}/export") in calls
    history = list((run_dir / "diagnostics-history").glob("diagnostics-*.json"))
    assert len(history) == 1
    assert history[0].read_bytes() == previous_diagnostics
    assert not (run_dir / "diagnostics.json").exists()
    with zipfile.ZipFile(run_dir / "bundle.zip") as archive:
        assert archive.testzip() is None
        assert archive.read("results.txt") == b"measured results"
    assert json.loads((run_dir / "artifact_manifest.json").read_text()) == []


def test_run_demo_keeps_prior_diagnostics_when_existing_run_failed(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / "demo"
    run_dir = output_root / RUN_ID
    run_dir.mkdir(parents=True)
    previous_diagnostics = b'{"status":"failed","message":"first failure"}\n'
    (run_dir / "diagnostics.json").write_bytes(previous_diagnostics)
    transport, calls = _fake_api(_snapshot("failed"), _bundle())
    _install_client(monkeypatch, transport)

    result = _RUN_DEMO.main(
        [
            "--run-id",
            RUN_ID,
            "--base-url",
            "http://researchpilot.test",
            "--output",
            str(output_root),
            "--deadline-seconds",
            "30",
            "--poll-seconds",
            "0.01",
        ]
    )

    assert result == 1
    assert not any(method == "POST" for method, _path in calls)
    history = list((run_dir / "diagnostics-history").glob("diagnostics-*.json"))
    assert len(history) == 1
    assert history[0].read_bytes() == previous_diagnostics
    current = json.loads((run_dir / "diagnostics.json").read_text())
    assert current["run_id"] == RUN_ID
    assert current["run_status"] == "failed"
    assert current["error"]["code"] == "review_failed"


def test_run_demo_does_not_allow_intervention_for_existing_run(capsys) -> None:
    result = _RUN_DEMO.main(["--run-id", RUN_ID, "--intervene", "Change the plan"])

    assert result == 2
    assert "only be used when creating a new run" in capsys.readouterr().err


def test_run_demo_rejects_unsafe_existing_run_id(capsys) -> None:
    result = _RUN_DEMO.main(["--run-id", "../outside"])

    assert result == 2
    assert "32-character lowercase hexadecimal ID" in capsys.readouterr().err


def test_run_demo_without_run_id_still_creates_and_exports_run(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / "demo"
    transport, calls = _fake_api(_snapshot("completed"), _bundle(), allow_create=True)
    _install_client(monkeypatch, transport)

    result = _RUN_DEMO.main(
        [
            "--base-url",
            "http://researchpilot.test",
            "--output",
            str(output_root),
            "--deadline-seconds",
            "30",
            "--poll-seconds",
            "0.01",
        ]
    )

    assert result == 0
    assert calls.count(("POST", "/api/runs")) == 1
    assert ("GET", "/api/config/public") in calls
    run_dir = output_root / RUN_ID
    assert (run_dir / "run.json").is_file()
    assert (run_dir / "bundle.zip").is_file()
