"""Current-code execution evidence for scientific alignment, never an approval."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from researchclaw.experiment.sandbox import execution_metrics
from researchclaw.ports import runtime


def context() -> dict:
    try:
        return runtime().context
    except RuntimeError:
        return {}


def file_hash(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def code_hashes(files: dict[str, str]) -> dict[str, str]:
    return {name: hashlib.sha256(code.encode("utf-8")).hexdigest() for name, code in files.items()}


def resumed_code(run_dir: Path) -> tuple[dict[str, str], dict]:
    selection = context().get("options", {}).get("code_generation_resume")
    if not selection:
        return {}, {}
    project = (run_dir / selection["project_dir"]).resolve()
    if not project.is_relative_to(run_dir.resolve()):
        raise ValueError("Resumed code project escapes the current attempt")
    manifest = selection["input_sha256"]
    if not isinstance(manifest, dict) or not manifest or "main.py" not in manifest:
        raise ValueError("Resumed code requires an exact source manifest and main.py")
    files = {}
    for name, expected in manifest.items():
        path = project / name
        if path.is_symlink() or not path.resolve().is_relative_to(project) or not path.is_file():
            raise ValueError("Invalid resumed code path")
        if file_hash(path) != expected:
            raise ValueError("Resumed code no longer matches its source manifest")
        files[name] = path.read_text(encoding="utf-8")
    selected = {
        str(path.relative_to(project)) for path in project.rglob("*") if path.is_file()
    }
    if selected != set(manifest):
        raise ValueError("Resumed project contains unselected files")
    return files, selection


def execution_evidence(
    stage_dir: Path, files: dict[str, str], *, project_dir: Path | None = None
) -> dict:
    """Use only parent receipts from this attempt whose code and outputs match."""
    missing = {"status": "unverified", "reason": "No successful current-code execution receipt"}
    try:
        receipts = getattr(runtime(), "receipts", [])
    except RuntimeError:
        return missing
    expected = code_hashes(files)
    for receipt in reversed(receipts):
        if receipt.get("operation") != "execute":
            continue
        result = receipt.get("result", {})
        if result.get("returncode") != 0 or any(
            result.get(key) for key in ("timed_out", "cancelled", "output_limit_exceeded")
        ):
            continue
        provenance = result.get("provenance", {})
        inputs = provenance.get("input_sha256", {})
        outputs = provenance.get("output_sha256", {})
        project = Path(receipt.get("payload", {}).get("project_dir", "")).resolve()
        if project_dir is not None and project != project_dir.resolve():
            continue
        if not project.is_relative_to(stage_dir.resolve()) or provenance.get("runtime") not in {
            "docker",
            "colab-gpu",
        }:
            continue
        if any(
            inputs.get(name) != digest or outputs.get(name) != digest
            for name, digest in expected.items()
        ):
            continue
        source_names = {
            name for name in inputs
            if name.endswith(".py") and name != "_researchpilot_execute.py"
        }
        if source_names != {name for name in files if name.endswith(".py")}:
            continue
        try:
            if any(
                (project / name).is_symlink()
                or not (project / name).resolve().is_relative_to(project)
                or not (project / name).is_file()
                or file_hash(project / name) != digest
                for name, digest in outputs.items()
            ):
                continue
            metrics = execution_metrics(result)
            results = []
            for name in outputs:
                if Path(name).name not in {"results.json", "metrics.json"}:
                    continue
                with (project / name).open(encoding="utf-8") as handle:
                    document = json.load(handle)
                results.append({
                    "path": name,
                    "sha256": outputs[name],
                    "valid_json": True,
                    "run_status": (
                        document.get("run_status") if isinstance(document, dict) else None
                    ),
                })
        except (OSError, ValueError, TypeError):
            continue
        return {
            "status": "verified",
            "scope": (
                "Execution and saved output integrity only; "
                "scientific alignment still requires review"
            ),
            "input_sha256": expected,
            "returncode": 0,
            "timed_out": False,
            "elapsed_seconds": result.get("elapsed_seconds"),
            "measured_metrics": metrics,
            "result_files": results,
            "output_file_count": len(outputs),
        }
    return missing


def resumed_refinement_response(run_dir: Path, files: dict[str, str]):
    """Read a hash-bound source reply, never an old execution or scientific approval."""
    from researchclaw.experiment.repair import InvalidRepair, complete_replacements
    from researchclaw.llm.client import LLMResponse

    selection = context().get("options", {}).get("refinement_resume")
    if not selection:
        return None, {}
    source = run_dir / selection["response_file"]
    if source.is_symlink():
        raise ValueError("Refinement recovery response cannot be a symlink")
    source = source.resolve()
    expected = (run_dir / "stage-13/recovered-response.jsonl").resolve()
    if source != expected or not source.is_relative_to(run_dir.resolve()):
        raise ValueError("Refinement recovery response escapes its designated source path")
    if file_hash(source) != selection["sha256"]:
        raise ValueError("Saved refinement response changed after materialization")
    receipts = [json.loads(line) for line in source.read_text().splitlines() if line.strip()]
    if not receipts or any(not isinstance(item, dict) for item in receipts):
        raise ValueError("Invalid refinement source recovery receipts")
    metadata = {**selection, "requires_fresh_execution_and_review": True, "rejected_replies": []}
    candidate = dict(files)
    accepted = False
    for index in range(len(receipts)):
        if receipts[index].get("operation") != "model":
            continue
        result = receipts[index].get("result", {})
        if not isinstance(result, dict):
            metadata["rejected_replies"].append({"receipt_index": index, "reason": "Invalid reply"})
            continue
        content = result.get("content")
        if not isinstance(content, str) or result.get("finish_reason") in {"length", "max_tokens"}:
            metadata["rejected_replies"].append({"receipt_index": index, "reason": "Incomplete reply"})
            continue
        try:
            replacements = complete_replacements(content, candidate, allow_new_files=True)
        except InvalidRepair as exc:
            metadata["rejected_replies"].append({"receipt_index": index, "reason": str(exc)})
            continue
        metadata["receipt_index"] = index
        candidate.update(replacements)
        accepted = True
    if accepted:
        if expected := selection.get("expected_source_sha256"):
            if code_hashes(candidate) != expected:
                raise ValueError("Workspace retry source differs from the failed execution")
        content = "\n\n".join(f"```filename:{name}\n{code}\n```" for name, code in candidate.items())
        return LLMResponse(content=content, model=""), metadata
    return None, metadata


def alignment_prompt(topic: str, plan: str, files: dict[str, str], evidence: dict) -> str:
    current = context()
    source = "\n\n".join(f"```filename:{name}\n{code}\n```" for name, code in files.items())
    return (
        "SCIENTIFIC QUESTION:\n" + str(current.get("original_topic") or topic)
        + "\n\nAPPROVED EXPERIMENT PLAN:\n" + plan
        + "\n\nREVISION INSTRUCTIONS / HISTORICAL DIAGNOSTICS:\n"
        + str(current.get("instructions") or "None")
        + "\n\nCURRENT EXECUTION EVIDENCE (verified against these exact code bytes):\n"
        + json.dumps(evidence, ensure_ascii=False, allow_nan=False)
        + "\n\nCURRENT COMPLETE CODE:\n" + source
        + "\n\nEvaluate SCIENTIFIC topic/plan alignment: required algorithms, conditions, "
        "seed identities/counts, metrics and comparisons. Historical errors describe previous "
        "attempts, not the current program. Do not repeat an old execution or serialization "
        "failure when exact-current-code receipts and verified outputs show it was fixed. "
        "Successful execution alone NEVER proves scientific alignment. Reject concrete "
        "scientific mismatches even when execution succeeded. Identify the requirement and "
        "current code location for every mismatch; do not infer missing implementations from "
        "a filename or an earlier failure. Answer JSON: "
        '{"aligned": true/false, "reason": "...", "suggestions": "..."}'
    )
