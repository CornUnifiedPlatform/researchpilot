"""openJiuwen Swarmflow workflow for multi-role adversarial research peer review."""

from __future__ import annotations

import json
from typing import Any

from swarmflow import agent, parallel, phase

args: dict[str, Any] = globals().get("args", {})


def _build_method_prompt(topic: str, manuscript: str) -> str:
    return (
        "You are the Methodologist Reviewer in a scientific peer-review panel.\n"
        "Evaluate experimental validity, baseline fairness, statistical rigor, "
        "ablation completeness, and potential threats to validity.\n"
        "Return a concise JSON object with keys: "
        '{"strengths": [str], "major_issues": [str], '
        '"minor_issues": [str], "method_score": int (1-10)}.\n\n'
        f"Research Topic:\n{topic}\n\n"
        f"Manuscript:\n{manuscript[:24000]}"
    )


def _build_evidence_prompt(manuscript: str, evidence_audit_json: str) -> str:
    return (
        "You are the Evidence & Reproducibility Auditor in a scientific peer-review panel.\n"
        "Cross-check claims in the manuscript against the evidence audit report below.\n"
        "Flag unsupported quantitative claims, missing uncertainty metrics, "
        "or broken citations.\n"
        "Return a concise JSON object with keys: "
        '{"verified_claims": [str], "discrepancies": [str], '
        '"reproducibility_gaps": [str], "evidence_score": int (1-10)}.\n\n'
        f"Deterministic Evidence Audit Report:\n{evidence_audit_json[:12000]}\n\n"
        f"Manuscript:\n{manuscript[:20000]}"
    )


def _build_chair_prompt(
    topic: str,
    method_review: str,
    evidence_review: str,
    evidence_audit_json: str,
) -> str:
    return (
        "You are the Revision Chair synthesizing independent reviews.\n"
        "Reconcile both reviewers' findings with the deterministic audit report "
        "and produce a final verdict.\n"
        "Return a JSON object with keys: "
        '{"verdict": "approve"|"revise"|"reject", "summary": str, '
        '"blocking_actions": [str], "recommended_improvements": [str]}.\n\n'
        f"Research Topic:\n{topic}\n\n"
        f"Methodologist Review:\n{method_review}\n\n"
        f"Evidence Auditor Review:\n{evidence_review}\n\n"
        f"Deterministic Audit:\n{evidence_audit_json[:8000]}"
    )


topic = str(args.get("research_topic", "Untitled Research Study"))
manuscript = str(args.get("manuscript", ""))
evidence_audit_json = str(args.get("evidence_audit_json", "{}"))

with phase("independent_review"):
    method_review, evidence_review = parallel(
        lambda: agent(
            "method-reviewer",
            _build_method_prompt(topic, manuscript),
            tools=[],
            max_turns=1,
        ),
        lambda: agent(
            "evidence-auditor",
            _build_evidence_prompt(manuscript, evidence_audit_json),
            tools=[],
            max_turns=1,
        ),
    )

with phase("chair_synthesis"):
    decision = agent(
        "revision-chair",
        _build_chair_prompt(topic, str(method_review), str(evidence_review), evidence_audit_json),
        tools=[],
        max_turns=1,
    )

result = json.dumps(
    {
        "method_review": str(method_review),
        "evidence_review": str(evidence_review),
        "decision": str(decision),
    },
    ensure_ascii=False,
)
