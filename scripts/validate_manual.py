#!/usr/bin/env python3
"""API test client for persisted manual gates; decisions are automated test actions.

Run on a disposable manual validation study. This script does not represent a human
scientific review. --hold-at STAGE exits with code 3 before making a decision; restart
the service externally and rerun with --resume-held to assert the exact gate survived.
Feedback JSON maps stage keys to one revision instruction each. A durable journal
supports reconnect and repeats uncertain requests with the same idempotency key.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

try:
    from scripts.run_demo import (
        DEFAULT_TOPIC,
        NEW_WORKFLOW,
        DemoError,
        _download_outputs,
        _request,
        _secret_values,
        _snapshot,
        _write_json,
    )
except ModuleNotFoundError:
    from run_demo import (
        DEFAULT_TOPIC,
        NEW_WORKFLOW,
        DemoError,
        _download_outputs,
        _request,
        _secret_values,
        _snapshot,
        _write_json,
    )

LABEL = "ResearchPilot automated manual-gate test client; not human review"


def _gate_identity(run: dict[str, Any]) -> dict[str, Any]:
    gate = run.get("pending_approval")
    if not isinstance(gate, dict) or gate.get("status") != "pending":
        raise DemoError("Waiting run has no persisted pending approval.")
    stage = next(
        (item for item in run.get("stages", []) if item.get("key") == gate.get("stage")), None
    )
    report = stage.get("report") if stage else None
    if (
        not isinstance(report, dict)
        or report.get("id") != gate.get("report_id")
        or report.get("execution_id") != gate.get("execution_id")
        or report.get("revision_id") != gate.get("revision_id")
        or run.get("active_revision") != gate.get("revision_id")
    ):
        raise DemoError("Pending approval is not bound to the current stage report and revision.")
    return {
        key: gate.get(key)
        for key in ("id", "stage", "execution_id", "report_id", "revision_id", "candidate_id")
    }


def _result_evidence(run: dict[str, Any], stage: str) -> dict[str, Any]:
    report = next(item["report"] for item in run["stages"] if item["key"] == stage)
    artifact_ids = set(report.get("artifact_ids", []))
    return {
        "report": report,
        "artifacts": [
            {key: artifact.get(key) for key in ("name", "kind", "sha256")}
            for artifact in run.get("artifacts", [])
            if artifact.get("id") in artifact_ids
        ],
    }


def _substance(evidence: dict[str, Any]) -> dict[str, Any]:
    report = evidence["report"]
    return {
        "summary": report.get("summary"),
        "findings": report.get("findings"),
        "limitations": report.get("limitations"),
        "artifacts": evidence["artifacts"],
    }


def _decision(run: dict[str, Any], action: str, instruction: str | None) -> dict[str, Any]:
    gate = _gate_identity(run)
    key = hashlib.sha256(
        json.dumps([run["id"], gate, action, instruction], sort_keys=True).encode()
    ).hexdigest()
    return {
        "stage": gate["stage"],
        "action": action,
        "body": {
            "approval_id": gate["id"],
            "expected_revision": gate["revision_id"],
            "execution_id": gate["execution_id"],
            "idempotency_key": f"test-client-{key}",
            "instruction": instruction or LABEL,
        },
        "gate": gate,
        "result_evidence": _result_evidence(run, gate["stage"]),
        "actor": LABEL,
    }


def _send_decision(client, run_url, decision, timeout):
    response = _request(
        client,
        "POST",
        f"{run_url}/stages/{quote(decision['stage'], safe='')}/{decision['action']}",
        json=decision["body"],
        timeout=timeout,
    ).json()
    if not isinstance(response, dict) or not response.get("command_id"):
        raise DemoError("Stage decision returned no durable command receipt.")
    run = response.get("run")
    if not isinstance(run, dict):
        raise DemoError("Stage decision returned no run snapshot.")
    return response


def _assert_no_implicit_approval(client, run_url, run, timeout):
    identity = _gate_identity(run)
    response = client.post(f"{run_url}/resume", json={}, timeout=timeout)
    if response.status_code != 409:
        raise DemoError("Resume did not reject an undecided manual gate (expected HTTP 409).")
    after = _snapshot(_request(client, "GET", run_url, timeout=timeout))
    if _gate_identity(after) != identity:
        raise DemoError("Resume changed a pending gate without an explicit decision.")
    return after


def _parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--run-id")
    parser.add_argument("--output", type=Path, default=Path("deliverables/manual-validation"))
    parser.add_argument("--topic", default=DEFAULT_TOPIC)
    parser.add_argument("--dataset", default="auto")
    parser.add_argument("--language", choices=("en", "zh"), default="en")
    parser.add_argument("--model")
    parser.add_argument("--feedback", type=Path, help="JSON object mapping stage to revision text.")
    parser.add_argument("--hold-at", help="Save an undecided gate and exit 3 for a restart test.")
    parser.add_argument("--resume-held", action="store_true")
    parser.add_argument("--assert-resume-rejected", action="store_true")
    parser.add_argument("--replay-decisions", action="store_true", help="Assert idempotent replay.")
    parser.add_argument(
        "--allow-partial", action="store_true", help="Explicitly skip 23-gate coverage."
    )
    parser.add_argument("--deadline-seconds", type=int, default=14_400)
    parser.add_argument("--poll-seconds", type=float, default=2)
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--max-tokens", type=int)
    parser.add_argument("--cpu-seconds", type=int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.run_id and not re.fullmatch(r"[a-f0-9]{32}", args.run_id):
        print("Invalid run ID.", file=sys.stderr)
        return 2
    if args.deadline_seconds < 1 or args.poll_seconds <= 0:
        print("Deadline and poll interval must be positive.", file=sys.stderr)
        return 2
    output = args.output.expanduser().resolve()
    journal_path = output / "test-client.json"
    secrets = _secret_values()
    journal: dict[str, Any] = {"actor": LABEL, "decisions": [], "held": None, "inflight": None}
    deadline = time.monotonic() + args.deadline_seconds
    try:
        if journal_path.is_file():
            journal = json.loads(journal_path.read_text(encoding="utf-8"))
            if journal.get("actor") != LABEL:
                raise DemoError("The journal belongs to a different test client.")
        feedback = json.loads(args.feedback.read_text()) if args.feedback else {}
        if not isinstance(feedback, dict) or any(
            not isinstance(value, str) or not value.strip() for value in feedback.values()
        ):
            raise DemoError("Feedback must map stage keys to nonempty instructions.")
        run_id = args.run_id or journal.get("run_id")
        if args.run_id and journal.get("run_id") not in {None, args.run_id}:
            raise DemoError("Output directory belongs to a different manual test run.")
        if args.resume_held and not journal.get("held"):
            raise DemoError("--resume-held requires a previously saved undecided gate.")
        base = args.base_url.rstrip("/")
        with httpx.Client(headers={"Accept": "application/json"}) as client:
            catalog = _request(client, "GET", f"{base}/api/workflow", timeout=15).json()
            expected_stages = {item["key"] for item in catalog["stages"]}
            if len(expected_stages) != 23 or catalog.get("workflow_version") != NEW_WORKFLOW:
                raise DemoError("The API is not exposing the expected 23-stage workflow.")
            if set(feedback) - expected_stages or (
                args.hold_at and args.hold_at not in expected_stages
            ):
                raise DemoError("Feedback/hold-at contains an unknown stage key.")
            if not run_id:
                request = {
                    "topic": args.topic,
                    "dataset": args.dataset,
                    "mode": "manual",
                    "language": args.language,
                    "model": args.model,
                    "budgets": {
                        key: value
                        for key, value in {
                            "max_calls": args.max_calls,
                            "max_tokens": args.max_tokens,
                            "cpu_seconds": args.cpu_seconds,
                        }.items()
                        if value is not None
                    },
                }
                run = _snapshot(
                    _request(client, "POST", f"{base}/api/runs", json=request, timeout=30)
                )
                run_id = run["id"]
            journal["run_id"] = run_id
            _write_json(journal_path, journal, secrets)
            run_url = f"{base}/api/runs/{quote(str(run_id), safe='')}"
            print(LABEL, flush=True)
            while time.monotonic() < deadline:
                remaining = min(30.0, max(0.2, deadline - time.monotonic()))
                # A lost HTTP response is uncertain, never evidence that a command failed.
                # Replay the persisted exact command before deciding on a newer gate.
                if journal.get("inflight"):
                    decision = journal["inflight"]
                    receipt = _send_decision(client, run_url, decision, remaining)
                    journal["decisions"].append({**decision, "receipt": receipt["command_id"]})
                    journal["inflight"] = None
                    _write_json(journal_path, journal, secrets)
                run = _snapshot(_request(client, "GET", run_url, timeout=remaining))
                if run.get("workflow_version") != NEW_WORKFLOW or run.get("mode") != "manual":
                    raise DemoError("This client only drives explicit new-workflow manual runs.")
                _write_json(output / str(run_id) / "validation/run.json", run, secrets)
                if journal.get("held"):
                    if _gate_identity(run) != journal["held"]:
                        raise DemoError("The held gate changed across reconnect/restart.")
                    if not args.resume_held:
                        print("Gate remains held. Use --resume-held after the restart test.")
                        return 3
                    journal.setdefault("reconnect_assertions", []).append(journal["held"])
                    journal["held"] = None
                    _write_json(journal_path, journal, secrets)
                status = run.get("status")
                if status == "completed":
                    approved = {
                        item["stage"]
                        for item in journal["decisions"]
                        if item["action"] == "approve"
                    }
                    revised = {
                        item["stage"] for item in journal["decisions"] if item["action"] == "revise"
                    }
                    if not args.allow_partial and approved != expected_stages:
                        raise DemoError(
                            "Completed run lacks recorded test approval at every stage."
                        )
                    if set(feedback) - revised:
                        raise DemoError("Completed run did not exercise every requested revision.")
                    journal["completed"] = True
                    journal["all_stages_exercised"] = approved == expected_stages
                    _write_json(journal_path, journal, secrets)
                    _download_outputs(client, base, run, output / str(run_id), secrets, deadline)
                    print(
                        "Manual test completed; this is test coverage, not human scientific review."
                    )
                    return 0
                if status in {"failed", "cancelled", "paused"}:
                    raise DemoError(f"Manual test stopped at {status}: {run.get('error')}")
                if status == "waiting_for_user":
                    identity = _gate_identity(run)
                    stage = identity["stage"]
                    held_before = {
                        item["stage"] for item in journal.get("reconnect_assertions", [])
                    }
                    if args.hold_at == stage and stage not in held_before:
                        journal["held"] = identity
                        _write_json(journal_path, journal, secrets)
                        print(
                            f"Held undecided stage {stage}; restart service, "
                            "then use --resume-held."
                        )
                        return 3
                    if args.assert_resume_rejected:
                        run = _assert_no_implicit_approval(client, run_url, run, remaining)
                    prior_revision = next(
                        (
                            item
                            for item in reversed(journal["decisions"])
                            if item["stage"] == stage and item["action"] == "revise"
                        ),
                        None,
                    )
                    if prior_revision and (
                        identity["execution_id"] == prior_revision["gate"]["execution_id"]
                        or identity["revision_id"] <= prior_revision["gate"]["revision_id"]
                    ):
                        raise DemoError("Revision feedback did not produce a new stage execution.")
                    if prior_revision and _substance(_result_evidence(run, stage)) == _substance(
                        prior_revision["result_evidence"]
                    ):
                        raise DemoError(
                            "Revision produced a new identity but unchanged report/output evidence."
                        )
                    action = "revise" if stage in feedback and not prior_revision else "approve"
                    instruction = (
                        f"{LABEL}. Requested test revision: {feedback[stage]}"
                        if (action == "revise")
                        else None
                    )
                    decision = _decision(run, action, instruction)
                    journal["inflight"] = decision
                    _write_json(journal_path, journal, secrets)
                    receipt = _send_decision(client, run_url, decision, remaining)
                    if args.replay_decisions:
                        replay = _send_decision(client, run_url, decision, remaining)
                        if (
                            not replay.get("replayed")
                            or replay["command_id"] != receipt["command_id"]
                        ):
                            raise DemoError(
                                "Identical stage decision was not replayed idempotently."
                            )
                    journal["decisions"].append({**decision, "receipt": receipt["command_id"]})
                    journal["inflight"] = None
                    _write_json(journal_path, journal, secrets)
                    print(f"TEST {action}: {stage}, revision {identity['revision_id']}", flush=True)
                    continue
                time.sleep(min(args.poll_seconds, max(0, deadline - time.monotonic())))
            raise DemoError("Observation deadline expired; the research run may still be active.")
    except (DemoError, ValueError, KeyError, OSError, httpx.HTTPError) as error:
        journal["last_error"] = str(error)
        _write_json(journal_path, journal, secrets)
        print(f"Manual test client: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        _write_json(journal_path, journal, secrets)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
