"""Accept requested additive audits without inventing a global performance score."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from researchclaw.agents.base import BaseAgent
from researchclaw.experiment.evidence import discover_result_artifact, project_structured_results
from researchclaw.experiment.selection import selected_experiment
from researchclaw.experiment.review_scopes import build_review_scopes, validate_scope_review
from researchclaw.pipeline.stage_impls._code_evidence import execution_evidence
from researchclaw.ports import runtime

_SYSTEM = """Review a requested additive scientific audit of an existing experiment.
The deterministic check preserved every original measured record, protocol field and analysis value.
Execution integrity alone does not approve new science. Check every numbered requirement in the
supplied research-decision feedback against the current complete source and result records.
Verify statistical methods, seed dependence, units, conditions, honest negative results
and meaningful saved audits. Identical values or deliberately shared fits may be legitimate;
never demand artificial differences or changes to original measurements. Distinguish
existing evidence from unperformed future experiments. Reject missing or incorrect reanalyses.
Return JSON {approved:bool, protocol_preserved:bool, requirements_addressed:bool, reason:string,
checks:[{requirement:string,addressed:bool,evidence_pointers:[original results.json pointer],
code_references:[{path:string,start_line:int,end_line:int}]}]}.
Every addressed check needs substantive saved evidence and actual source locations.
"""


def routed_requirements() -> list[dict]:
    try:
        feedback = runtime().context.get("routing_feedback", [])
    except RuntimeError:
        return []
    return [
        item
        for item in feedback
        if item.get("origin_stage") == "research_decision"
        and item.get("restart_from") == "iterative_refine"
        and item.get("status") == "active"
    ]


def _preserved(old, new, path: str) -> int:
    """Require every original value and list position; count only additive fields."""
    if type(old) is not type(new):
        raise ValueError(f"Scientific refinement changed the original type at {path}")
    if isinstance(old, dict):
        if not old.keys() <= new.keys():
            raise ValueError(f"Scientific refinement removed original fields at {path}")
        return len(new.keys() - old.keys()) + sum(
            _preserved(value, new[key], f"{path}/{key}") for key, value in old.items()
        )
    if isinstance(old, list):
        if len(old) != len(new):
            raise ValueError(f"Scientific refinement changed the original coverage at {path}")
        return sum(
            _preserved(a, b, f"{path}/{i}") for i, (a, b) in enumerate(zip(old, new, strict=True))
        )
    if old != new:
        raise ValueError(f"Scientific refinement changed an original value at {path}")
    return 0


def verify_additive_results(baseline: dict, candidate: dict) -> dict:
    """An audit supplement cannot change measurements, protocol or existing conclusions."""
    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        raise ValueError("Additive scientific refinement requires structured result objects")
    for key in ("metric_records", "analyses"):
        if not baseline.get(key) or not candidate.get(key):
            raise ValueError(f"Scientific refinement requires complete {key}")
    preserved = []
    for key in (
        "metric_records",
        "fit_attempt_records",
        "selection_checkpoints",
        "configuration",
        "hyperparameters",
        "task_plan",
        "expected_task_ids",
        "completed_task_ids",
        "successful_task_ids",
        "completed_seed_ids",
        "missing_task_ids",
        "unexpected_completed_task_ids",
        "unsuccessful_task_ids",
        "failure_records",
        "primary_metric",
        "run_status",
        "confirmatory_inference_released",
    ):
        if key in baseline:
            if key not in candidate:
                raise ValueError(f"Scientific refinement removed {key}")
            _preserved(baseline[key], candidate[key], "/" + key)
            preserved.append(key)
    # A new isolated execution measures new elapsed/pilot-projected times. Preserve fit outcomes
    # exactly, while recording both execution timings rather than copying the old
    # one into a new result. Scientific CPU measurements in records remain exact.
    execution_timings = {}
    if "fitting_status" in baseline:
        old_status = baseline["fitting_status"]
        new_status = candidate.get("fitting_status")
        if not isinstance(old_status, dict) or not isinstance(new_status, dict):
            raise ValueError("Scientific refinement changed the original fitting_status")
        runtime_fields = {"elapsed_seconds", "projected_total_seconds"}
        _preserved(
            {k: v for k, v in old_status.items() if k not in runtime_fields},
            {k: v for k, v in new_status.items() if k not in runtime_fields},
            "/fitting_status",
        )
        execution_timings = {
            "original_elapsed_seconds": old_status.get("elapsed_seconds"),
            "candidate_elapsed_seconds": new_status.get("elapsed_seconds"),
        }
        if "projected_total_seconds" in old_status or "projected_total_seconds" in new_status:
            execution_timings.update({
                "original_projected_total_seconds": old_status.get("projected_total_seconds"),
                "candidate_projected_total_seconds": new_status.get("projected_total_seconds"),
            })
        preserved.append("fitting_status (except execution elapsed/projected times)")
    additions = _preserved(baseline["analyses"], candidate["analyses"], "/analyses")
    if not additions:
        raise ValueError("No new scientific analyses were saved in the executed result")
    return {
        "preserved_fields": preserved,
        "original_analyses_preserved": True,
        "added_analysis_fields": additions,
        "outcome_records": len(baseline["metric_records"]),
        "execution_timings": execution_timings,
    }


def _pointer(document, pointer: str):
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError("Scientific review needs original result JSON pointers")
    for part in pointer[1:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(document, list) and not re.fullmatch(r"0|[1-9][0-9]*", part):
            raise ValueError("Invalid original result array index")
        document = document[int(part)] if isinstance(document, list) else document[part]
    return document



def _validate_review(review, candidate, files):
    if not isinstance(review, dict) or not str(review.get("reason", "")).strip():
        raise ValueError("Invalid scientific-refinement review")
    review = copy.deepcopy(review)
    checks = review.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError("Scientific-refinement review omitted requested checks")
    for check in checks:
        if not isinstance(check, dict) or not check.get("requirement"):
            raise ValueError("Invalid scientific-refinement requirement check")
        if check.get("addressed") is True and (
            not check.get("evidence_pointers") or not check.get("code_references")
        ):
            raise ValueError("Addressed requirements need result and source evidence")
        pointers = check.get("evidence_pointers", [])
        if not isinstance(pointers, list):
            raise ValueError("Scientific review evidence_pointers must be a list")
        normalized = []
        for pointer in pointers:
            # The canonical artifact locator is equivalent to its local pointer.
            # Do not accept references to a different file or resolve arbitrary paths.
            if isinstance(pointer, str) and pointer.startswith("data/results.json#/"):
                pointer = pointer.removeprefix("data/results.json#")
            _pointer(candidate, pointer)
            normalized.append(pointer)
        check["evidence_pointers"] = normalized
        for ref in check.get("code_references", []):
            if not isinstance(ref, dict):
                raise ValueError("Invalid scientific-refinement source locator")
            source = files.get(ref.get("path"))
            start, end = ref.get("start_line"), ref.get("end_line")
            if (
                source is None
                or type(start) is not int
                or type(end) is not int
                or not (1 <= start <= end <= len(source.splitlines()))
            ):
                raise ValueError("Scientific-refinement review has an invalid source locator")
    approved = all(
        review.get(key) is True
        for key in ("approved", "protocol_preserved", "requirements_addressed")
    ) and all(check.get("addressed") is True for check in checks)
    return {**review, "approved": approved}


def _executed_addition(root, stage_dir, project, files):
    proof = execution_evidence(stage_dir, files, project_dir=project)
    if proof.get("status") != "verified":
        raise ValueError("Scientific refinement lacks a successful matching isolated execution")
    executions = [
        item["result"]
        for item in runtime().receipts
        if item.get("operation") == "execute"
        and Path(item.get("payload", {}).get("project_dir", "")).resolve() == project.resolve()
    ]
    execution = executions[-1]
    if execution.get("returncode") != 0 or any(
        execution.get(key) for key in ("timed_out", "cancelled", "output_limit_exceeded")
    ):
        raise ValueError("Latest scientific-refinement execution did not succeed")
    hashes = execution["provenance"]["output_sha256"]
    discovered = discover_result_artifact(root.resolve(), project.resolve(), hashes, execution)
    if discovered is None:
        raise ValueError("Scientific refinement saved no canonical result")
    artifact, candidate = discovered
    original = selected_experiment(root)
    original_artifact = original.get("structured_result_artifact")
    if not original_artifact:
        raise ValueError("Scientific refinement has no structured baseline")
    baseline = json.loads((root / original_artifact["path"]).read_text())
    preservation = verify_additive_results(baseline, candidate)
    return proof, artifact, candidate, original_artifact, preservation, baseline


def verify_additive_execution(root, stage_dir, project, files, requirements, *, iteration):
    """Select executed additions for the normal analysis stages, without another model gate."""
    try:
        _, artifact, _, baseline, preservation, _ = _executed_addition(
            root, stage_dir, project, files,
        )
        result = {
            "eligible": True,
            "review_status": "pending_analysis",
            "reason": "New analyses executed successfully; scientific assessment belongs to stages 14 and 15.",
            "preservation_check": preservation,
            "baseline_artifact": baseline,
            "candidate_artifact": artifact,
            "requirements": requirements,
        }
    except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
        result = {"eligible": False, "reason": str(exc)}
    (stage_dir / f"scientific-refinement-{iteration:03d}-execution-check.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
    )
    return result


def review_additive_refinement(
    root: Path,
    stage_dir: Path,
    project: Path,
    files: dict[str, str],
    requirements: list[dict],
    llm,
    *,
    iteration: int,
) -> dict:
    """Require actual unchanged outcomes plus substantive review of requested additions."""
    prefix = stage_dir / f"scientific-refinement-{iteration:03d}"
    review = None

    def save(suffix, value):
        Path(str(prefix) + suffix).write_text(
            json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        )

    try:
        proof, artifact, candidate, original_artifact, preservation, baseline = _executed_addition(
            root, stage_dir, project, files,
        )
        plan = (root / "stage-09/exp_plan.yaml").read_text()
        # Canonical outcomes below contain all the measurements. Thousands of
        # condition labels in a second stdout metric map only duplicate them.
        review_proof = {key: value for key, value in proof.items() if key != "measured_metrics"}
        review_proof["stdout_metric_count"] = len(proof.get("measured_metrics", {}))
        review_proof["measurement_evidence"] = "current_complete_results; source is candidate_artifact"
        review_input = {
            "requirements": requirements,
            "approved_protocol": plan,
            "execution": review_proof,
            "baseline_artifact": original_artifact,
            "candidate_artifact": artifact,
            "preservation_check": preservation,
            "current_complete_source": files,
            "current_complete_results": project_structured_results(candidate, artifact),
        }
        save("-input.json", review_input)
        scoped = build_review_scopes(review_input, baseline, candidate)
        inputs = [review_input] if scoped is None else scoped[1]
        if scoped:
            save("-scopes.json", scoped[0])
        reviews = []
        for item in inputs:
            scope = item.get("review_scope")
            suffix = "" if scope is None else "-" + scope["scope_id"]
            if scope:
                save(suffix + "-input.json", item)
            system = _SYSTEM
            if scope:
                system += (
                    "\nThis is one required scope of a partitioned review. Echo scope_id exactly. "
                    "Global review assesses all numbered requirements and cross-seed conclusions. "
                    "Seed audit reviews assess only the detailed records assigned to this scope, "
                    "using the supplied complete source and aggregate analyses. They must review every "
                    "assigned record, cite original source_pointer/record indices (not local table "
                    "positions), and return reviewed_arrays:[{source_pointer:string,record_count:int}] "
                    "matching every required_arrays entry. Include substantive checks citing at least "
                    "one original assigned row from each required array. Do not claim to have read "
                    "other scopes or reject a local scope for lacking an explicitly separate global review. "
                    "Approval of one scope never approves the entire study."
                )
            response = llm.chat(
                [{"role": "user", "content": json.dumps(
                    item, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
                )}], system=system, json_mode=True, max_tokens=10000, temperature=0.1,
            )
            review = BaseAgent._parse_json(response.content)
            save(suffix + "-response.json", {"response": review, "raw_response": response.content})
            review = _validate_review(review, candidate, files)
            if scope:
                validate_scope_review(review, scope)
                save(suffix + "-verdict.json", review)
            reviews.append(review)
            if not review["approved"]:
                break
        approved = len(reviews) == len(inputs) and all(r["approved"] for r in reviews)
        review = reviews[0]
        if scoped:
            review = {
                "approved": approved,
                "reason": (
                    "All global and detailed scientific audit scopes approved."
                    if approved else reviews[-1]["reason"]
                ),
                "scope_reviews": reviews,
                "review_scope_manifest": str(Path(str(prefix) + "-scopes.json").relative_to(root)),
            }
        result = {
            **review,
            "approved": approved,
            "preservation_check": preservation,
            "baseline_artifact": original_artifact,
            "candidate_artifact": artifact,
        }
    except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
        result = {"approved": False, "reason": str(exc)}
        if isinstance(review, dict):
            result.update(
                reason=str(review.get("reason", "")) or str(exc),
                review=review,
                validation_error=str(exc),
            )
    save("-verdict.json", result)
    return result
