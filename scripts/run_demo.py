#!/usr/bin/env python3
"""Run and archive a real ResearchPilot CPU research run through its HTTP API."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

DEFAULT_TOPIC = (
    "How do conditioning and gradient noise affect the convergence of gradient descent "
    "and momentum on reproducible synthetic quadratic optimization problems?"
)
FAILURE = {"failed", "cancelled"}
NEW_WORKFLOW = "autoresearchclaw-23-v1"


class DemoError(RuntimeError):
    """An expected API, workflow, or output failure suitable for user display."""


def _secret_values() -> list[str]:
    values: set[str] = set()
    for name in ("API_KEY", "OPENAI_API_KEY"):
        candidate = os.environ.get(name, "").strip()
        if len(candidate) >= 8:
            values.add(candidate)
    try:
        from dotenv import dotenv_values

        root = Path(__file__).resolve().parents[1]
        candidate = str(dotenv_values(root / ".env").get("API_KEY") or "").strip()
        if len(candidate) >= 8:
            values.add(candidate)
    except Exception:
        pass
    return sorted(values, key=len, reverse=True)


def _redact_text(value: str, secrets: list[str]) -> str:
    for secret in secrets:
        value = value.replace(secret, "[redacted]")
    value = re.sub(
        r"(?i)(api[_-]?key|authorization|secret|password)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[redacted]",
        value,
    )
    return re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "[redacted]", value)


def _redact(value: Any, secrets: list[str]) -> Any:
    if isinstance(value, dict):
        return {str(key): _redact(item, secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item, secrets) for item in value]
    if isinstance(value, str):
        return _redact_text(value, secrets)
    return value


def _write_json(path: Path, value: Any, secrets: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(_redact(value, secrets), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _safe_name(value: str) -> str:
    name = Path(value).name.strip()
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name[:120] or "artifact"


def _api_error(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"API returned HTTP {response.status_code}."
    error = body.get("error", {}) if isinstance(body, dict) else {}
    if isinstance(error, dict):
        code = str(error.get("code") or "api_error")[:100]
        message = str(error.get("message") or "Request failed")[:500]
        return f"{code}: {message} (HTTP {response.status_code})"
    return f"API returned HTTP {response.status_code}."


def _request(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    timeout: float,
    **kwargs: Any,
) -> httpx.Response:
    try:
        response = client.request(method, url, timeout=max(0.2, timeout), **kwargs)
    except httpx.TimeoutException as error:
        raise DemoError("The ResearchPilot API request timed out.") from error
    except httpx.RequestError as error:
        raise DemoError(f"Cannot reach the ResearchPilot API ({type(error).__name__}).") from error
    if response.is_error:
        raise DemoError(_api_error(response))
    return response


def _snapshot(response: httpx.Response) -> dict[str, Any]:
    value = response.json()
    if not isinstance(value, dict) or not isinstance(value.get("id"), str):
        raise DemoError("ResearchPilot returned an invalid run snapshot.")
    return value


def _save_failure(
    run_dir: Path,
    message: str,
    *,
    run: dict[str, Any] | None,
    secrets: list[str],
) -> None:
    diagnostics: dict[str, Any] = {
        "status": "failed",
        "message": message,
        "recorded_at": datetime.now(UTC).isoformat(),
    }
    if run is not None:
        diagnostics["run_id"] = run.get("id")
        diagnostics["run_status"] = run.get("status")
        diagnostics["current_stage"] = run.get("current_stage")
        diagnostics["error"] = run.get("error")
        _write_json(_evidence_directory(run, run_dir) / "run.json", run, secrets)
    destination = _evidence_directory(run, run_dir) if run else run_dir
    _write_json(destination / "diagnostics.json", diagnostics, secrets)


def _archive_failure_diagnostics(run_dir: Path) -> Path | None:
    previous = run_dir / "diagnostics.json"
    if not previous.is_file():
        return None
    history_dir = run_dir / "diagnostics-history"
    history_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    destination = history_dir / f"diagnostics-{stamp}.json"
    counter = 1
    while destination.exists():
        destination = history_dir / f"diagnostics-{stamp}-{counter}.json"
        counter += 1
    previous.rename(destination)
    return destination


def _print_stage_changes(run: dict[str, Any], prior: dict[str, str]) -> None:
    for stage in run.get("stages", []):
        if not isinstance(stage, dict):
            continue
        key = str(stage.get("key", "unknown"))
        status = str(stage.get("status", "unknown"))
        identity = f"{status}:{stage.get('execution_id') or 'legacy'}"
        if prior.get(key) == identity:
            continue
        prior[key] = identity
        report = stage.get("report") or {}
        detail = str(report.get("summary") or stage.get("detail") or "").strip()
        suffix = f" — {detail[:240]}" if detail else ""
        print(f"[{key}] {status}{suffix}", flush=True)


def _download_outputs(
    client: httpx.Client,
    base_url: str,
    run: dict[str, Any],
    run_dir: Path,
    secrets: list[str],
    deadline: float,
    *,
    include_diagnostics: bool = False,
) -> None:
    if run.get("workflow_version") == NEW_WORKFLOW:
        _download_current(client, base_url, run, run_dir, secrets, deadline, include_diagnostics)
        return
    run_id = quote(str(run["id"]), safe="")
    artifacts_response = _request(
        client,
        "GET",
        f"{base_url}/api/runs/{run_id}/artifacts",
        timeout=max(0.2, deadline - time.monotonic()),
    )
    artifacts_body = artifacts_response.json()
    artifacts = artifacts_body.get("artifacts", []) if isinstance(artifacts_body, dict) else []
    if not isinstance(artifacts, list):
        raise DemoError("ResearchPilot returned an invalid artifact manifest.")
    artifacts = [
        artifact
        for artifact in artifacts
        if isinstance(artifact, dict) and artifact.get("state") == "valid"
    ]

    artifact_dir = run_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    for artifact in artifacts:
        if not isinstance(artifact, dict) or artifact.get("state") != "valid":
            continue
        artifact_id = str(artifact.get("id") or "")
        if not artifact_id:
            raise DemoError("The artifact manifest contains an item without an ID.")
        response = _request(
            client,
            "GET",
            f"{base_url}/api/artifacts/{quote(artifact_id, safe='')}",
            timeout=max(0.2, deadline - time.monotonic()),
        )
        filename = _safe_name(str(artifact.get("name") or artifact_id))
        target = artifact_dir / f"{_safe_name(artifact_id)}--{filename}"
        target.write_bytes(response.content)
        expected = artifact.get("sha256")
        if expected:
            actual = hashlib.sha256(response.content).hexdigest()
            if actual != expected:
                raise DemoError(f"Artifact checksum mismatch for {filename}.")

    bundle_response = _request(
        client,
        "GET",
        f"{base_url}/api/runs/{run_id}/export",
        timeout=max(0.2, deadline - time.monotonic()),
    )
    bundle_path = run_dir / "bundle.zip"
    bundle_path.write_bytes(bundle_response.content)
    try:
        with zipfile.ZipFile(bundle_path) as archive:
            bad_member = archive.testzip()
    except (OSError, zipfile.BadZipFile) as error:
        raise DemoError("The exported result bundle is not a valid ZIP archive.") from error
    if bad_member is not None:
        raise DemoError("The exported result bundle failed its CRC check.")

    _write_json(run_dir / "artifact_manifest.json", artifacts, secrets)


def _evidence_directory(run: dict[str, Any], run_dir: Path) -> Path:
    return run_dir / "validation" if run.get("workflow_version") == NEW_WORKFLOW else run_dir


def _download_current(
    client: httpx.Client,
    base_url: str,
    run: dict[str, Any],
    run_dir: Path,
    secrets: list[str],
    deadline: float,
    include_diagnostics: bool,
) -> None:
    """Download the backend-selected publication without mixing history into it."""
    run_url = f"{base_url}/api/runs/{quote(str(run['id']), safe='')}"
    delivery = _request(
        client, "GET", f"{run_url}/deliverables", timeout=max(0.2, deadline - time.monotonic())
    ).json()
    if not isinstance(delivery, dict) or delivery.get("status") != "ready":
        raise DemoError("Completed run has no ready current publication.")
    primary = delivery.get("primary_pdf")
    if not isinstance(primary, dict) or primary.get("state") != "valid" or not primary.get("id"):
        raise DemoError("Current publication has no valid primary PDF artifact.")
    artifacts = {}
    for group in delivery.get("groups", []):
        for artifact in group.get("artifacts", []):
            if artifact.get("state") != "valid":
                raise DemoError("Current publication includes a stale or failed artifact.")
            artifacts[artifact["id"]] = artifact
    artifacts[primary["id"]] = primary
    pdf = _request(
        client,
        "GET",
        f"{base_url}/api/artifacts/{quote(primary['id'], safe='')}",
        timeout=max(0.2, deadline - time.monotonic()),
    ).content
    if not pdf.startswith(b"%PDF-") or hashlib.sha256(pdf).hexdigest() != primary.get("sha256"):
        raise DemoError("Current PDF is invalid or does not match its registered checksum.")
    bundled = _request(
        client, "GET", f"{run_url}/export", timeout=max(0.2, deadline - time.monotonic())
    ).content
    try:
        with zipfile.ZipFile(io.BytesIO(bundled)) as archive:
            if archive.testzip() or archive.read("paper.pdf") != pdf:
                raise DemoError("Exported paper does not match the current PDF.")
            manifest = json.loads(archive.read("manifest.json"))
    except (zipfile.BadZipFile, KeyError, ValueError) as error:
        raise DemoError("Export is missing a valid paper.pdf or manifest.json.") from error
    if manifest.get("candidate_id") != delivery.get("candidate_id") or (
        manifest.get("run_id") != run["id"] or manifest.get("revision") != run["active_revision"]
    ):
        raise DemoError("Exported manifest belongs to a different publication or run revision.")
    # Write only after both downloads agree, so a failed refresh does not replace the paper.
    for name, content in (("paper.pdf", pdf), ("bundle.zip", bundled)):
        temporary = run_dir / f".{name}.tmp"
        temporary.write_bytes(content)
        temporary.replace(run_dir / name)
    evidence = _evidence_directory(run, run_dir)
    _write_json(evidence / "deliverables.json", delivery, secrets)
    _write_json(evidence / "artifact_manifest.json", list(artifacts.values()), secrets)
    _write_json(evidence / "run.json", run, secrets)
    if include_diagnostics:
        history = _request(
            client,
            "GET",
            f"{run_url}/artifacts?view=history",
            timeout=max(0.2, deadline - time.monotonic()),
        ).json()
        _write_json(run_dir / "diagnostics" / "artifact-history.json", history, secrets)
    print(f"Paper: {run_dir / 'paper.pdf'}", flush=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Create a ResearchPilot run or monitor an existing run and download its "
            "evidence bundle."
        )
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--model", help="Override the backend-configured model.")
    parser.add_argument("--dataset", default="auto")
    parser.add_argument("--language", choices=("en", "zh"), default="en")
    parser.add_argument(
        "--diagnostics",
        action="store_true",
        help="Save process/history metadata separately from the final package.",
    )
    parser.add_argument(
        "--run-id",
        help="Monitor and export this existing run without creating another run.",
    )
    parser.add_argument(
        "--cpu-only", action="store_true", help="Confirm the local CPU-only demo path."
    )
    parser.add_argument("--output", type=Path, default=Path("deliverables/demo"))
    parser.add_argument("--topic", default=DEFAULT_TOPIC)
    parser.add_argument(
        "--intervene",
        help="Removed option; use validate_manual.py --feedback for explicit stage decisions.",
    )
    parser.add_argument("--deadline-seconds", type=int, default=14_400)
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--max-calls", type=int, help="Override backend call budget.")
    parser.add_argument("--max-tokens", type=int, help="Override backend token budget.")
    parser.add_argument("--cpu-seconds", type=int, help="Override backend CPU seconds budget.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.deadline_seconds < 30 or args.poll_seconds <= 0:
        print(
            "deadline-seconds must be at least 30 and poll-seconds must be positive.",
            file=sys.stderr,
        )
        return 2
    if args.intervene:
        print(
            "--intervene is replaced by validate_manual.py --feedback for stage decisions.",
            file=sys.stderr,
        )
        return 2
    if args.run_id and re.fullmatch(r"[a-f0-9]{32}", args.run_id) is None:
        print("run-id must be a 32-character lowercase hexadecimal ID.", file=sys.stderr)
        return 2
    if not args.run_id and (
        (args.max_calls is not None and not 4 <= args.max_calls <= 1024)
        or (args.max_tokens is not None and not 1_000 <= args.max_tokens <= 10_000_000)
        or (args.cpu_seconds is not None and not 30 <= args.cpu_seconds <= 28_800)
    ):
        print("The requested run budgets are outside the supported bounds.", file=sys.stderr)
        return 2

    base_url = args.base_url.rstrip("/")
    output_root = args.output.expanduser().resolve()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = output_root / f"pending-{stamp}"
    secrets = _secret_values()
    run: dict[str, Any] | None = None
    deadline = time.monotonic() + args.deadline_seconds
    stage_status: dict[str, str] = {}

    try:
        with httpx.Client(headers={"Accept": "application/json"}) as client:
            health = _request(client, "GET", f"{base_url}/api/health", timeout=10).json()
            if not isinstance(health, dict) or health.get("status") not in {"ok", "ready"}:
                raise DemoError("The ResearchPilot backend is not ready.")

            if args.run_id:
                existing = _snapshot(
                    _request(
                        client,
                        "GET",
                        f"{base_url}/api/runs/{quote(args.run_id, safe='')}",
                        timeout=min(15.0, max(0.2, deadline - time.monotonic())),
                    )
                )
                if existing["id"] != args.run_id:
                    raise DemoError("ResearchPilot returned a different run ID than requested.")
                run = existing
                run_dir = output_root / args.run_id
                run_dir.mkdir(parents=True, exist_ok=True)
                archived = _archive_failure_diagnostics(_evidence_directory(run, run_dir))
                if archived is not None:
                    print(f"Preserved prior failure diagnostics at {archived}.", flush=True)
                _write_json(_evidence_directory(run, run_dir) / "run.json", run, secrets)
                print(f"Monitoring existing research run {run['id']}.", flush=True)
            else:
                config = _request(client, "GET", f"{base_url}/api/config/public", timeout=10).json()
                if not isinstance(config, dict) or not config.get("configured"):
                    raise DemoError(
                        "The backend has no configured model provider. Check .env locally."
                    )
                request_body = {
                    "topic": args.topic,
                    "dataset": args.dataset,
                    "mode": "auto",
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
                created = _request(
                    client,
                    "POST",
                    f"{base_url}/api/runs",
                    timeout=max(0.2, deadline - time.monotonic()),
                    json=request_body,
                )
                run = _snapshot(created)
                run_dir = output_root / str(run["id"])
                run_dir.mkdir(parents=True, exist_ok=True)
                _write_json(_evidence_directory(run, run_dir) / "run.json", run, secrets)
                print(
                    f"Research run {run['id']} started with model "
                    f"{run.get('requested_model') or args.model or 'configured default'}.",
                    flush=True,
                )
                print(
                    "Generated experiments use the backend-controlled CPU environment.", flush=True
                )

            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise DemoError(f"Run exceeded the {args.deadline_seconds}-second deadline.")
                response = _request(
                    client,
                    "GET",
                    f"{base_url}/api/runs/{quote(str(run['id']), safe='')}",
                    timeout=min(15.0, remaining),
                )
                run = _snapshot(response)
                _write_json(_evidence_directory(run, run_dir) / "run.json", run, secrets)
                _print_stage_changes(run, stage_status)
                status = str(run.get("status"))

                if status == "waiting_for_user":
                    raise DemoError(
                        "Run is waiting for an explicit stage decision. Use the workbench or "
                        "validate_manual.py for automated test decisions."
                    )
                elif status in FAILURE or status == "paused":
                    error = run.get("error") or {}
                    code = error.get("code", status) if isinstance(error, dict) else status
                    message = (
                        error.get("message", "The research run did not complete.")
                        if isinstance(error, dict)
                        else "The research run did not complete."
                    )
                    raise DemoError(f"Run ended as {status} ({code}): {message}")
                elif status == "completed":
                    break
                time.sleep(min(args.poll_seconds, max(0.0, deadline - time.monotonic())))

            final = _snapshot(
                _request(
                    client,
                    "GET",
                    f"{base_url}/api/runs/{quote(str(run['id']), safe='')}",
                    timeout=min(15.0, max(0.2, deadline - time.monotonic())),
                )
            )
            if final.get("status") != "completed":
                raise DemoError("Run status changed before the final snapshot was saved.")
            _write_json(_evidence_directory(final, run_dir) / "run.json", final, secrets)
            _download_outputs(
                client,
                base_url,
                final,
                run_dir,
                secrets,
                deadline,
                include_diagnostics=args.diagnostics,
            )

        print(f"Completed. Snapshot and downloads: {run_dir}", flush=True)
        used_models = final.get("actual_models") or [final.get("requested_model", args.model)]
        print(
            f"Models recorded by the run: {', '.join(str(model) for model in used_models)}",
            flush=True,
        )
        return 0
    except (DemoError, ValueError, OSError) as error:
        message = _redact_text(str(error), secrets)
        if run is not None or not args.run_id:
            _save_failure(run_dir, message, run=run, secrets=secrets)
        print(f"Research demo failed: {message}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        message = "Interrupted by the user. The run may still be active on the server."
        if run is not None or not args.run_id:
            _save_failure(run_dir, message, run=run, secrets=secrets)
        print(message, file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
