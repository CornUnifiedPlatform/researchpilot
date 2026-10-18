from __future__ import annotations

import importlib.util
import json
import sys
from copy import deepcopy
from pathlib import Path

import httpx
import pytest

from researchpilot.workflow import STAGE_KEYS, catalog

_SCRIPT_DIRECTORY = Path(__file__).resolve().parents[1] / "scripts"
_SPEC = importlib.util.spec_from_file_location(
    "validate_manual", _SCRIPT_DIRECTORY / "validate_manual.py"
)
assert _SPEC is not None and _SPEC.loader is not None
_MANUAL = importlib.util.module_from_spec(_SPEC)
sys.path.insert(0, str(_SCRIPT_DIRECTORY))
try:
    _SPEC.loader.exec_module(_MANUAL)
finally:
    sys.path.remove(str(_SCRIPT_DIRECTORY))

RUN_ID = "805a18a8cfcd464f9d4c2b51c1f64e96"


class ManualAPI:
    """Protocol fixture: each gate has a unique result and replayable command receipt."""

    def __init__(self):
        self.index = 0
        self.revision = 1
        self.posts = []
        self.receipts = {}
        self.lost_response = False

    def snapshot(self):
        stages = []
        gate = None
        for index, key in enumerate(STAGE_KEYS):
            completed = index <= self.index
            execution = f"{key}-execution-r{self.revision}"
            report = {
                "id": f"{execution}-report",
                "execution_id": execution,
                "revision_id": self.revision,
                "summary": f"Measured stage result for revision {self.revision}",
            }
            stages.append(
                {
                    "key": key,
                    "status": "completed" if completed else "pending",
                    "report": report if completed else None,
                }
            )
            if index == self.index:
                gate = {
                    "id": f"{execution}-gate",
                    "stage": key,
                    "status": "pending",
                    "execution_id": execution,
                    "report_id": report["id"],
                    "revision_id": self.revision,
                    "candidate_id": None,
                }
        return {
            "id": RUN_ID,
            "mode": "manual",
            "workflow_version": _MANUAL.NEW_WORKFLOW,
            "active_revision": self.revision,
            "stages": stages,
            "pending_approval": gate,
            "status": "completed" if self.index >= len(STAGE_KEYS) else "waiting_for_user",
        }

    def handle(self, request):
        path = request.url.path
        if path == "/api/workflow":
            return httpx.Response(200, json=catalog())
        if path == "/api/runs" and request.method == "POST":
            self.posts.append((path, json.loads(request.content)))
            return httpx.Response(202, json=self.snapshot())
        if path == f"/api/runs/{RUN_ID}" and request.method == "GET":
            return httpx.Response(200, json=self.snapshot())
        if path.endswith("/resume"):
            self.posts.append((path, json.loads(request.content)))
            return httpx.Response(409, json={"error": {"code": "approval_required"}})
        if "/stages/" in path and request.method == "POST":
            body = json.loads(request.content)
            self.posts.append((path, body))
            key = body["idempotency_key"]
            if key in self.receipts:
                old = self.receipts[key]
                assert old["body"] == body
                return httpx.Response(200, json=old["response"] | {"replayed": True})
            gate = self.snapshot()["pending_approval"]
            assert body["approval_id"] == gate["id"]
            assert body["expected_revision"] == gate["revision_id"]
            assert body["execution_id"] == gate["execution_id"]
            assert _MANUAL.LABEL in body["instruction"]
            if path.endswith("/revise"):
                self.revision += 1
            else:
                self.index += 1
            response = {
                "command_id": f"command-{len(self.receipts)}",
                "replayed": False,
                "run": self.snapshot(),
            }
            self.receipts[key] = {"body": body, "response": deepcopy(response)}
            if self.lost_response:
                self.lost_response = False
                raise httpx.ReadTimeout("response lost after commit", request=request)
            return httpx.Response(200, json=response)
        return httpx.Response(404)


def _install(monkeypatch, fake):
    client_type = httpx.Client
    monkeypatch.setattr(
        _MANUAL.httpx,
        "Client",
        lambda **kwargs: client_type(transport=httpx.MockTransport(fake.handle), **kwargs),
    )
    monkeypatch.setattr(_MANUAL, "_download_outputs", lambda *args, **kwargs: None)


def test_manual_client_explicitly_exercises_all_gates_and_targeted_revisions(tmp_path, monkeypatch):
    fake = ManualAPI()
    _install(monkeypatch, fake)
    feedback = tmp_path / "feedback.json"
    feedback.write_text(
        json.dumps(
            {
                "literature_collect": "Add a directly relevant comparison.",
                "experiment_run": "Measure another noise level.",
                "paper_draft": "Explain the observed failure mode.",
            }
        )
    )
    result = _MANUAL.main(
        [
            "--output",
            str(tmp_path),
            "--feedback",
            str(feedback),
            "--assert-resume-rejected",
            "--replay-decisions",
        ]
    )
    assert result == 0
    journal = json.loads((tmp_path / "test-client.json").read_text())
    assert journal["actor"] == _MANUAL.LABEL
    assert journal["all_stages_exercised"] is True
    assert len(journal["decisions"]) == 26
    assert sum(item["action"] == "revise" for item in journal["decisions"]) == 3
    assert all("test-client-" in item["body"]["idempotency_key"] for item in journal["decisions"])
    assert fake.posts[0][1]["mode"] == "manual"
    assert fake.posts[0][1]["dataset"] == "auto"


def test_manual_client_holds_exact_gate_across_reconnect(tmp_path, monkeypatch):
    fake = ManualAPI()
    _install(monkeypatch, fake)
    args = ["--output", str(tmp_path), "--hold-at", "literature_collect"]
    assert _MANUAL.main(args) == 3
    before = json.loads((tmp_path / "test-client.json").read_text())["held"]
    assert before["stage"] == "literature_collect"
    assert not any("literature_collect/" in path for path, _ in fake.posts)
    assert _MANUAL.main(args + ["--resume-held"]) == 0
    after = json.loads((tmp_path / "test-client.json").read_text())
    assert after["reconnect_assertions"] == [before]
    assert after["held"] is None


def test_manual_client_detects_accidental_advance_after_restart(tmp_path, monkeypatch):
    fake = ManualAPI()
    _install(monkeypatch, fake)
    args = ["--output", str(tmp_path), "--hold-at", "topic_init"]
    assert _MANUAL.main(args) == 3
    fake.index += 1
    assert _MANUAL.main(args + ["--resume-held"]) == 1
    assert not any("/approve" in path for path, _ in fake.posts)


def test_manual_client_replays_uncertain_command_after_lost_http_response(tmp_path, monkeypatch):
    fake = ManualAPI()
    fake.lost_response = True
    _install(monkeypatch, fake)
    args = ["--output", str(tmp_path)]
    assert _MANUAL.main(args) == 1
    first = json.loads((tmp_path / "test-client.json").read_text())["inflight"]
    assert first is not None
    assert fake.index == 1  # Server committed; the client did not receive its response.
    assert _MANUAL.main(args) == 0
    journal = json.loads((tmp_path / "test-client.json").read_text())
    assert len(journal["decisions"]) == 23
    assert journal["decisions"][0]["body"] == first["body"]


def test_gate_identity_rejects_stale_report():
    run = ManualAPI().snapshot()
    run["stages"][0]["report"]["execution_id"] = "obsolete"
    with pytest.raises(_MANUAL.DemoError, match="not bound"):
        _MANUAL._gate_identity(run)
