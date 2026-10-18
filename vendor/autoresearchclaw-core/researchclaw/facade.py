"""Explicit single-stage facade over the pinned upstream scientific algorithms.

No orchestration, approvals, credentials or provider accounting live here. The
application chooses valid dependencies and owns all durable state transitions.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path

import yaml

from researchclaw import config as cfg
from researchclaw.adapters import AdapterBundle
from researchclaw.experiment.sandbox import execution_metrics
from researchclaw.experiment.selection import reviewed_figures
from researchclaw.llm.client import LLMClient
from researchclaw.literature.context import prompt_paper
from researchclaw.pipeline.contracts import CONTRACTS
from researchclaw.pipeline.stages import Stage, StageStatus
from researchclaw.ports import PortError, runtime
from researchclaw.prompts import PromptManager

MODULES = {
    1: "_topic",
    2: "_topic",
    3: "_literature",
    4: "_literature",
    5: "_literature",
    6: "_literature",
    7: "_synthesis",
    8: "_synthesis",
    9: "_experiment_design",
    10: "_code_generation",
    11: "_execution",
    12: "_execution",
    13: "_execution",
    14: "_analysis",
    15: "_analysis",
    16: "_paper_writing",
    17: "_paper_writing",
    18: "_review_publish",
    19: "_review_publish",
    20: "_review_publish",
    21: "_review_publish",
}


def _json(path: Path, value) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )


def _read_json(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _files(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): _hash(p)
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }


def _config(context: dict):
    options = context.get("options", {})
    budgets = context.get("budgets", {})
    cpu_left = int(
        budgets.get(
            "max_experiment_seconds",
            budgets.get("experiment_seconds", budgets.get("cpu_seconds", 3600)),
        )
    )
    seconds = max(1, min(int(options.get("experiment_timeout_seconds", 300)), cpu_left))
    config = cfg.RCConfig(
        project=cfg.ProjectConfig(name="ResearchPilot"),
        research=cfg.ResearchConfig(
            topic=context["topic"],
            quality_threshold=float(options.get("quality_threshold", 6)),
            graceful_degradation=False,
        ),
        runtime=cfg.RuntimeConfig(timezone="UTC"),
        notifications=cfg.NotificationsConfig(channel="disabled"),
        knowledge_base=cfg.KnowledgeBaseConfig(
            backend="local", root=str(Path(context["workspace"]) / "knowledge")
        ),
        openclaw_bridge=cfg.OpenClawBridgeConfig(),
        llm=cfg.LlmConfig(
            provider="parent_swarmflow",
            primary_model=str(options.get("model") or context.get("model") or ""),
        ),
        literature_search=cfg.LiteratureSearchConfig(
            max_results_per_query=20, inter_query_delay_sec=1.5
        ),
        experiment=cfg.ExperimentConfig(
            mode="docker",
            time_budget_sec=seconds,
            max_iterations=max(1, min(2, int(options.get("max_refine_iterations", 2)))),
            max_refine_duration_sec=seconds * 2,
            code_agent=cfg.CodeAgentConfig(
                hard_validation_max_repairs=2, exec_fix_max_iterations=2, review_max_rounds=1
            ),
            opencode=cfg.OpenCodeConfig(enabled=False),
            benchmark_agent=cfg.BenchmarkAgentConfig(
                enable_hf_search=False, enable_web_search=False, max_iterations=1
            ),
            figure_agent=cfg.FigureAgentConfig(
                min_figures=2, max_figures=4, max_iterations=2, nano_banana_enabled=False
            ),
            docker=cfg.DockerSandboxConfig(network_policy="none", gpu_enabled=False),
        ),
        web_search=cfg.WebSearchConfig(enabled=False),
    )
    plan_path = Path(context["workspace"]) / "stage-09" / "exp_plan.yaml"
    if plan_path.is_file():
        plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
        if isinstance(plan, dict):
            metric = plan.get("primary_metric", {})
            metric_key = metric.get("name") if isinstance(metric, dict) else metric
            if not metric_key:
                metrics = plan.get("metrics", [])
                first = metrics[0] if isinstance(metrics, list) and metrics else None
                metric_key = first.get("name") if isinstance(first, dict) else first
            direction = plan.get("metric_direction") or (
                metric.get("direction") if isinstance(metric, dict) else None
            )
            if direction not in {"minimize", "maximize"}:
                direction = (
                    "minimize"
                    if re.search(r"error|loss|mse|rmse|mae|distance|regret", str(metric_key), re.I)
                    else "maximize"
                )
            if metric_key:
                config = replace(
                    config,
                    experiment=replace(
                        config.experiment, metric_key=str(metric_key), metric_direction=direction
                    ),
                )
    return config


def _source_registry(root: Path, stage_dir: Path) -> None:
    from researchclaw.literature.models import Author, Paper

    candidates_path = root / "stage-04" / "candidates.jsonl"
    candidates = [
        json.loads(line)
        for line in candidates_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not candidates:
        raise ValueError("No real literature candidates were retrieved")
    sources = []
    bibliography = []
    key_counts = Counter(p.get("cite_key") for p in candidates)
    for paper in candidates:
        if paper.get("is_placeholder") or paper.get("source") in {"llm", "seminal_library"}:
            raise ValueError(
                "Unverified generated bibliography entries cannot become research sources"
            )
        key = str(paper.get("cite_key") or "")
        if not key or not paper.get("title"):
            raise ValueError("Retrieved source lacks a stable citation key or title")
        identity = str(paper.get("paper_id") or paper.get("doi") or paper["title"])
        if key_counts[key] > 1:
            key += hashlib.sha256(identity.encode()).hexdigest()[:8]
        paper["cite_key"] = key
        paper["id"] = identity
        paper["verification_status"] = "metadata_verified"
        paper["available_text_scope"] = "abstract" if paper.get("abstract") else "metadata_only"
        paper["aliases"] = list(dict.fromkeys([key, str(paper.get("id", key))]))
        paper["evidence_path"] = "stage-04/candidates.jsonl"
        sources.append(paper)
        source = Paper(
            paper_id=identity,
            title=paper["title"],
            authors=tuple(
                Author(a if isinstance(a, str) else a.get("name", ""))
                for a in paper.get("authors", [])
            ),
            year=paper.get("year", 0),
            abstract=paper.get("abstract", ""),
            venue=paper.get("venue", ""),
            doi=paper.get("doi", ""),
            arxiv_id=paper.get("arxiv_id", ""),
            url=paper.get("url", ""),
            source=paper.get("source", ""),
        )
        bibliography.append(re.sub(r"^(@\w+\{)[^,]+,", rf"\g<1>{key},", source.to_bibtex()))
    _json(
        stage_dir / "source_registry.json",
        {
            "sources": sources,
            "claim_support": "Requires content review; bibliographic resolution alone is insufficient.",
        },
    )
    candidates_path.write_text(
        "\n".join(json.dumps(p, ensure_ascii=False) for p in sources) + "\n", encoding="utf-8"
    )
    (stage_dir / "references.bib").write_text("\n\n".join(bibliography) + "\n", encoding="utf-8")


def _screen_identity(root: Path, stage_dir: Path) -> None:
    registry = _read_json(root / "stage-04" / "source_registry.json", {})
    sources = registry.get("sources", [])
    selected = [
        json.loads(line)
        for line in (stage_dir / "shortlist.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    lookup = {}
    for source in sources:
        for key in [source.get("id"), source.get("cite_key"), source.get("title")]:
            if key:
                lookup[str(key).casefold()] = source
    result = []
    for paper in selected:
        original = next(
            (
                lookup[str(paper[k]).casefold()]
                for k in ("id", "cite_key", "title")
                if paper.get(k) and str(paper[k]).casefold() in lookup
            ),
            None,
        )
        if original is None:
            raise ValueError("Screening introduced a paper absent from retrieved sources")
        result.append(
            {
                **original,
                **{
                    k: v
                    for k, v in paper.items()
                    if k in {"keep_reason", "relevance_score", "quality_score"}
                },
            }
        )
    if not result:
        raise ValueError("No retrieved sources passed screening")
    (stage_dir / "shortlist.jsonl").write_text(
        "\n".join(json.dumps(p, ensure_ascii=False) for p in result) + "\n", encoding="utf-8"
    )


def _numeric_metrics(value):
    if isinstance(value, dict):
        return any(_numeric_metrics(v) for v in value.values())
    if isinstance(value, list):
        return any(_numeric_metrics(v) for v in value)
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _execution_receipt(root: Path, stage_dir: Path, stage: Stage) -> None:
    if stage == Stage.EXPERIMENT_RUN:
        report = _read_json(stage_dir / "runs" / "run-1.json", {})
        if report.get("status") != "completed" or not _numeric_metrics(report.get("metrics", {})):
            raise ValueError("Experiment did not finish successfully with finite measured metrics")
        selected = stage_dir / "runs" / "sandbox" / "_project"
        receipt = {
            "selected_project": str(selected.relative_to(root)),
            "metrics": report["metrics"],
            "execution_report": str((stage_dir / "runs" / "run-1.json").relative_to(root)),
            "project_hashes": _files(selected),
            "selection_reason": "Initial measured experiment",
            "execution_id": runtime().context["execution_id"],
        }
    else:
        log = _read_json(stage_dir / "refinement_log.json", {})
        version = str(log.get("best_version", ""))
        base = _read_json(root / "stage-12" / "selection_receipt.json", {})
        selected = root / str(base.get("selected_project", ""))
        metrics = base.get("metrics", {})
        if version.startswith("experiment_v"):
            match = re.fullmatch(r"experiment_v(\d+)/?", version)
            if not match:
                raise ValueError("Invalid best refinement version")
            iteration = int(match.group(1))
            selected = stage_dir / f"refine_sandbox_v{iteration}" / "_project"
            fixed = stage_dir / f"refine_sandbox_v{iteration}_fix" / "_project"
            if fixed.is_dir():
                selected = fixed
            record = next(
                (r for r in log.get("iterations", []) if r.get("iteration") == iteration), {}
            )
            sandbox_key = "sandbox_after_fix" if selected == fixed else "sandbox"
            recorded_execution = record.get(sandbox_key, {})
            if recorded_execution.get("returncode") != 0 or recorded_execution.get("timed_out"):
                raise ValueError("Refinement selection refers to a failed or partial execution")
            metrics = recorded_execution.get("metrics", {})
        if not (selected / "main.py").is_file() or not _numeric_metrics(metrics):
            raise ValueError("Refinement cannot select unexecuted code or empty measurements")
        # Compare selected source to the actual final code; a regression must
        # preserve baseline source AND measurements rather than mix versions.
        final = stage_dir / "experiment_final"
        for file in final.rglob("*.py"):
            other = selected / file.relative_to(final)
            if not other.is_file() or _hash(file) != _hash(other):
                raise ValueError("Best refined code does not match its executed measurements")
        receipt = {
            "selected_project": str(selected.relative_to(root)),
            "metrics": metrics,
            "project_hashes": _files(selected),
            "selection_reason": version,
            "baseline_metric": log.get("baseline_metric"),
            "best_metric": log.get("best_metric"),
            "execution_id": runtime().context["execution_id"]
            if version.startswith("experiment_v")
            else base.get("execution_id"),
        }
    execution_files = sorted(selected.parent.glob("execution-*.json"))
    if not execution_files:
        raise ValueError("Selected experiment lacks a parent execution receipt")
    execution = _read_json(execution_files[-1], {})
    if (
        execution.get("returncode") != 0 or execution.get("timed_out")
        or execution.get("cancelled") or execution.get("output_limit_exceeded")
    ):
        raise ValueError("Failed or partial execution cannot become the selected experiment")
    if receipt["metrics"] != execution_metrics(execution):
        raise ValueError("Selected measurements do not match the exact execution response")
    receipt["execution_receipt"] = str(execution_files[-1].relative_to(root))
    receipt["execution_receipt_sha256"] = _hash(execution_files[-1])
    _json(stage_dir / "selection_receipt.json", receipt)


def _source_context(root: Path) -> dict:
    registry = _read_json(root / "stage-04" / "source_registry.json", {})
    shortlist = root / "stage-05" / "shortlist.jsonl"
    selected = (
        {
            json.loads(line).get("cite_key")
            for line in shortlist.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
        if shortlist.is_file()
        else None
    )
    return {
        **registry,
        "sources": [
            prompt_paper(paper)
            for paper in registry.get("sources", [])
            if selected is None or paper.get("cite_key") in selected
        ],
    }


def _evidence(root: Path) -> dict:
    selected = _read_json(root / "stage-13" / "selection_receipt.json") or _read_json(
        root / "stage-12" / "selection_receipt.json"
    )
    evidence = {
        "core_provenance": {
            path.parent.name: {
                key: value for key, value in _read_json(path, {}).items() if key != "files"
            }
            for path in sorted(root.glob("stage-*/core-provenance.json"))
        },
        "measurements": _measurements(root),
        "selection": selected,
        "files": {},
        "sources": _source_context(root),
    }
    # Complete relevant scientific artifacts, not truncated serialized strings.
    for stage_num, patterns in {
        9: ["exp_plan.yaml"],
        12: ["runs/run-*.json", "runs/results.json"],
        13: ["refinement_log.json"],
        14: ["experiment_summary.json", "analysis.md"],
        18: ["reviews.md"],
    }.items():
        for pattern in patterns:
            for file in sorted((root / f"stage-{stage_num:02d}").glob(pattern)):
                if file.is_file():
                    evidence["files"][str(file.relative_to(root))] = {
                        "sha256": _hash(file),
                        "content": file.read_text(encoding="utf-8"),
                    }
    if selected:
        project = root / selected["selected_project"]
        for file in sorted(project.rglob("*")):
            if file.is_file() and file.suffix in {".py", ".json", ".csv", ".yaml", ".txt"}:
                evidence["files"][str(file.relative_to(root))] = {
                    "sha256": _hash(file),
                    "content": file.read_text(encoding="utf-8"),
                }
    return evidence


def _measurements(root: Path) -> list[dict]:
    receipt = _read_json(root / "stage-13" / "selection_receipt.json") or _read_json(
        root / "stage-12" / "selection_receipt.json", {}
    )
    measurements = []
    for index, (key, value) in enumerate(sorted(receipt.get("metrics", {}).items()), 1):
        if (
            not isinstance(value, (float, int))
            or isinstance(value, bool)
            or not math.isfinite(value)
        ):
            continue
        parts = key.split("/")
        measurements.append(
            {
                "id": f"m{index:05d}",
                "metric": parts[-1],
                "value": value,
                "unit": "as_defined_in_protocol",
                "condition": parts[0] if len(parts) > 1 else "aggregate",
                "execution_id": receipt.get("execution_id", receipt.get("selected_project")),
                "source": {
                    "path": "data/measurements-raw.json",
                    "pointer": "/metrics/" + key.replace("~", "~0").replace("/", "~1"),
                },
            }
        )
    return measurements


def _second_review(root: Path, stage_dir: Path, llm: LLMClient) -> None:
    draft = (root / "stage-17" / "paper_draft.md").read_text(encoding="utf-8")
    first = (stage_dir / "reviews.md").read_text(encoding="utf-8")
    first_models = list(
        dict.fromkeys(
            item["result"].get("model", "unknown")
            for item in runtime().receipts
            if item["operation"] == "model"
        )
    )
    response = llm.chat(
        [
            {
                "role": "user",
                "content": "Perform a second, separately requested communication and reproducibility review. "
                "Read the full paper, identify major vs minor required revisions, unclear claims, missing experimental details, "
                "citation placement, mathematical exposition and figure/table issues. You have text/source artifacts; "
                "do not claim visual inspection of PDF pages or image pixels.\n\n" + draft,
            }
        ],
        system="You review scientific communication and reproducibility critically. Return actionable review comments with exact section locations.",
        max_tokens=6000,
    )
    (stage_dir / "reviews.md").write_text(
        "# Scientific methods review\n\n"
        + first
        + "\n\n# Communication and reproducibility review\n\n"
        + response.content,
        encoding="utf-8",
    )
    _json(
        stage_dir / "review-perspectives.json",
        [
            {
                "role": "scientific_methods",
                "model": first_models[-1] if first_models else "unknown",
                "models": first_models,
                "artifact": "stage-18/reviews.md",
            },
            {
                "role": "communication_reproducibility",
                "model": response.model,
                "artifact": "stage-18/reviews.md",
            },
        ],
    )


def _review_ledger(root: Path, stage_dir: Path, llm: LLMClient) -> None:
    manuscript = (root / "stage-19" / "paper_revised.md").read_text(encoding="utf-8")
    reviews = (root / "stage-18" / "reviews.md").read_text(encoding="utf-8")
    sources = _source_context(root)
    response = llm.chat(
        [
            {
                "role": "user",
                "content": "Audit the complete revised manuscript against prior reviewer comments, retrieved abstracts and saved measurements. "
                "Return JSON {passed:bool, unresolved_major_issues:[string], addressed_comments:[{comment,response_location,evidence}], "
                "citation_claims:[{cite_key,claim,manuscript_location,support:'supported'|'unsupported'|'insufficient_text',source_excerpt}], "
                "evidence_checks:[{claim,evidence_path,evidence_ids:[measurement_id],supported:bool,detail}]}. "
                "Check every cited factual claim. Metadata-only sources do not establish claim support. "
                "For each supported citation, source_excerpt must be an exact quote of at least 12 characters "
                "from the source's supplied abstract or full_text; never paraphrase it or invent a locator. "
                "Do not treat presence of a number anywhere as matching the condition/metric; verify meaning and units. "
                "Every measured scientific claim must identify exact m-prefixed measurement IDs from the complete evidence. "
                "Required major corrections must be addressed. Return unsupported statements explicitly.\n\n"
                "MANUSCRIPT\n"
                + manuscript
                + "\n\nPRIOR REVIEWS\n"
                + reviews
                + "\n\nSOURCES\n"
                + json.dumps(sources, ensure_ascii=False),
            }
        ],
        system="You are a skeptical scientific evidence auditor. A simulated reviewer persona is not an independent model.",
        json_mode=True,
        max_tokens=12000,
    )
    ledger = json.loads(response.content)
    if (
        not isinstance(ledger, dict)
        or not isinstance(ledger.get("unresolved_major_issues"), list)
        or not isinstance(ledger.get("citation_claims"), list)
        or not isinstance(ledger.get("evidence_checks"), list)
    ):
        raise ValueError("Evidence reviewer returned an invalid review ledger")
    ledger["review_model"] = response.model
    ledger["manuscript_sha256"] = _hash(root / "stage-19" / "paper_revised.md")
    ledger["source_registry_sha256"] = _hash(root / "stage-04" / "source_registry.json")
    ledger["verified"] = (
        ledger.get("passed") is True
        and not ledger["unresolved_major_issues"]
        and all(c.get("support") == "supported" for c in ledger["citation_claims"])
        and bool(ledger["evidence_checks"])
        and all(c.get("supported") is True for c in ledger["evidence_checks"])
    )
    valid_measurements = {m["id"] for m in _measurements(root)}
    for check in ledger["evidence_checks"]:
        ids = check.get("evidence_ids", [])
        if not ids or any(mid not in valid_measurements for mid in ids):
            ledger["verified"] = False
            ledger["unresolved_major_issues"].append(
                "Evidence audit did not link a measured claim to valid measurement IDs"
            )
    _json(stage_dir / "review_ledger.json", ledger)
    quality = _read_json(stage_dir / "quality_report.json", {})
    quality.update(
        {
            "passed": ledger["verified"],
            "checks": [
                {
                    "name": "evidence_and_review_audit",
                    "status": "passed" if ledger["verified"] else "failed",
                    "detail": "Complete manuscript, source text scope, measurement identities and required corrections reviewed.",
                }
            ],
            "unresolved_issues": [
                {"id": f"major-{i}", "severity": "major", "status": "open", "detail": issue}
                for i, issue in enumerate(ledger["unresolved_major_issues"])
            ],
            "review_perspectives": _read_json(root / "stage-18" / "review-perspectives.json", []),
        }
    )
    _json(stage_dir / "quality_report.json", quality)
    if not ledger["verified"]:
        message = "Evidence audit found unresolved major, citation-support or measurement issues"
        raise PortError(
            {
                "code": "evidence_audit_failed",
                "message": message,
                "restart_from": "paper_revision",
                "result": {
                    "summary": message,
                    "findings": ledger["unresolved_major_issues"],
                    "limitations": [],
                    "checks": quality["checks"],
                    "outputs": [],
                    "decision": {
                        "action": "refine",
                        "restart_from": "paper_revision",
                        "reason": json.dumps(ledger, ensure_ascii=False),
                    },
                },
            }
        )


def _publication_manifest(root: Path, stage_dir: Path) -> dict:
    ledger = _read_json(root / "stage-20" / "review_ledger.json", {})
    if (
        ledger.get("verified") is not True
        or ledger.get("manuscript_sha256") != _hash(root / "stage-19" / "paper_revised.md")
        or ledger.get("source_registry_sha256") != _hash(root / "stage-04" / "source_registry.json")
    ):
        raise PortError(
            {
                "code": "stale_evidence_review",
                "message": "Publication requires a passed evidence review of the exact manuscript and source registry",
                "restart_from": "quality_gate",
            }
        )
    receipt = _read_json(root / "stage-13" / "selection_receipt.json") or _read_json(
        root / "stage-12" / "selection_receipt.json"
    )
    if not receipt:
        raise ValueError("Publication requires an exact executed project selection")
    project = root / receipt["selected_project"]
    versions = _read_json(project / "researchpilot-environment.json", {})
    if not versions.get("packages"):
        raise ValueError("Executed environment versions missing from selected experiment")
    requirements = stage_dir / "requirements-reproduce.txt"
    requirements.write_text(
        "\n".join(f"{name}=={version}" for name, version in sorted(versions["packages"].items()))
        + "\n",
        encoding="utf-8",
    )
    evidence_file = stage_dir / "evidence.json"
    evidence = {
        "core_provenance": {
            path.parent.name: {
                key: value for key, value in _read_json(path, {}).items() if key != "files"
            }
            for path in sorted(root.glob("stage-*/core-provenance.json"))
        },
        "measurements": _measurements(root),
        "selection": receipt,
        "sources": _read_json(root / "stage-04" / "source_registry.json", {}),
        "records": [
            {
                "id": receipt["selected_project"],
                "type": "executed_project",
                "sha256": hashlib.sha256(
                    json.dumps(receipt["project_hashes"], sort_keys=True).encode()
                ).hexdigest(),
            }
        ],
    }
    evidence["records"].extend(
        {"id": str(p.get("id", p["cite_key"])), "type": "source", "cite_key": p["cite_key"]}
        for p in evidence["sources"].get("sources", [])
    )
    evidence["claims"] = [
        {"id": f"measured-claim-{i}", "text": c["claim"], "evidence_ids": c["evidence_ids"]}
        for i, c in enumerate(ledger.get("evidence_checks", []))
    ]
    evidence["source_support"] = []
    source_lookup = {
        paper["cite_key"]: paper for paper in evidence.get("sources", {}).get("sources", [])
    }
    for i, claim in enumerate(ledger.get("citation_claims", [])):
        paper = source_lookup.get(claim.get("cite_key"), {})
        claim_id = f"citation-claim-{i}"
        evidence["claims"].append(
            {
                "id": claim_id,
                "text": claim.get("claim", ""),
                "evidence_ids": [str(paper.get("id", claim.get("cite_key", "")))],
            }
        )
        evidence["source_support"].append(
            {
                "claim_id": claim_id,
                "source_id": str(paper.get("id", claim.get("cite_key", ""))),
                "assessment": claim.get("support", "not_assessed"),
                "locator": claim.get("source_excerpt", ""),
                "available_text_scope": paper.get("available_text_scope", "metadata_only"),
            }
        )
    evidence["execution_receipts"] = [
        {
            "id": str(p.relative_to(root)),
            "path": str(p.relative_to(root)),
            "sha256": _hash(p),
            "execution_id": receipt["execution_id"]
            if p.parent / "_project" == project
            else str(p.relative_to(root)),
            "selected": p.parent / "_project" == project,
            "project_hashes": receipt["project_hashes"] if p.parent / "_project" == project else {},
            "receipt": _read_json(p),
        }
        for p in sorted(root.glob("stage-*/**/execution-*.json"))
    ]
    _json(evidence_file, evidence)
    raw_metrics = stage_dir / "measurements-raw.json"
    _json(raw_metrics, {"metrics": receipt["metrics"], "selection": receipt})
    data = [{"path": str(raw_metrics.relative_to(root)), "logical_path": "measurements-raw.json"}]
    if (project / "results.json").is_file():
        data.append(
            {
                "path": str((project / "results.json").relative_to(root)),
                "logical_path": "results.json",
            }
        )
    figures = []
    metadata = reviewed_figures(root)
    charts_dir = root / "stage-14" / "charts"
    selected_names = (
        {
            Path(str(item.get("file_path", item.get("path", item.get("output_path", ""))))).name
            for item in metadata
            if isinstance(item, dict)
        }
        if isinstance(metadata, list)
        else set()
    )
    for p in sorted(charts_dir.glob("*.png")):
        if p.name not in selected_names:
            continue
        item = (
            next(
                (
                    x
                    for x in metadata
                    if isinstance(x, dict)
                    and Path(str(x.get("file_path", x.get("path", x.get("output_path", ""))))).name
                    == p.name
                ),
                {},
            )
            if isinstance(metadata, list)
            else {}
        )
        figures.append(
            {
                "path": str(p.relative_to(root)),
                "id": item.get("figure_id", p.stem),
                "caption": item.get("caption", p.stem.replace("_", " ")),
                "aliases": list(
                    dict.fromkeys(
                        [
                            str(p.relative_to(root)),
                            str(p.relative_to(root / "stage-14")),
                            item.get("file_path", f"charts/{p.name}"),
                        ]
                    )
                ),
                "evidence_ids": [receipt["selected_project"]],
            }
        )
    manifest = {
        "core_provenance": evidence["core_provenance"],
        "manuscript": "stage-19/paper_revised.md",
        "sources": "stage-04/source_registry.json",
        "bibliography": "stage-04/references.bib",
        "evidence": str(evidence_file.relative_to(root)),
        "quality": "stage-20/quality_report.json",
        "review": "stage-20/review_ledger.json",
        "project": {
            "directory": receipt["selected_project"],
            "provenance": receipt,
            "entry_point": "main.py",
            "requirements": "requirements-reproduce.txt",
            "requirements_source": str(requirements.relative_to(root)),
            "command": ["python", "main.py"],
            "python_version": versions.get("python"),
            "data_paths": [],
        },
        "figures": figures,
        "data": data,
    }
    _json(stage_dir / "publication-inputs.json", manifest)
    return manifest


def _scope_check(context: dict, stage_dir: Path, llm: LLMClient) -> None:
    response = llm.chat(
        [
            {
                "role": "user",
                "content": "Assess the actual requested research question against available isolated CPU Python, local uploaded data "
                "and synthetic/numerical simulation. Public literature metadata retrieval is available. Generated code "
                "has no network, GPU or external tools. Do not silently change the question into an easier unrelated study. "
                "A topic about simulation/regression/numerical algorithms can be supported with suitable local data; "
                "a request requiring wet-lab, clinical patient access, GPU training or external proprietary data is unsupported "
                "unless that exact necessary resource is supplied. Return JSON {supported:bool,reason:string,"
                "requested_resources:[string],cpu_study_description:string}.\n\nTOPIC: "
                + context["topic"]
                + "\nDATASET: "
                + str(context.get("dataset", "auto")),
            }
        ],
        system="Assess feasibility without weakening the user's scientific objective.",
        json_mode=True,
        max_tokens=2000,
    )
    scope = json.loads(response.content)
    if (
        not isinstance(scope, dict)
        or not isinstance(scope.get("supported"), bool)
        or not scope.get("reason")
    ):
        raise ValueError("Research feasibility assessment is malformed")
    _json(stage_dir / "research_scope.json", scope)
    if not scope["supported"]:
        raise PortError(
            {
                "code": "unsupported_research_scope",
                "message": scope["reason"],
                "outputs": _outputs(stage_dir),
                "recoverable": True,
            }
        )


def _report(stage_dir: Path, stage: Stage) -> tuple[str, list[str]]:
    paragraphs = []
    findings = []
    for filename in CONTRACTS[stage].output_files:
        path = stage_dir / filename
        if path.is_file() and path.suffix == ".md":
            text = path.read_text(encoding="utf-8")
            for paragraph in re.split(r"\n\s*\n", text):
                paragraph = paragraph.strip()
                if paragraph and not paragraph.startswith(("#", ">", "<!--", "```")):
                    paragraphs.append(re.sub(r"\s+", " ", paragraph))
            findings.extend(
                line.strip() for line in text.splitlines() if line.startswith(("## ", "### ", "- "))
            )
        elif path.is_file() and path.suffix in {".json", ".yaml"}:
            value = (
                json.loads(path.read_text())
                if path.suffix == ".json"
                else yaml.safe_load(path.read_text())
            )
            if isinstance(value, dict):
                findings.extend(
                    f"{key}: {json.dumps(val, ensure_ascii=False)}"
                    for key, val in value.items()
                    if key not in {"generated", "stdout", "stderr"}
                )
        elif path.suffix == ".jsonl" and path.is_file():
            rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
            action = "Retrieved" if stage == Stage.LITERATURE_COLLECT else "Selected"
            findings.append(f"{action} {len(rows)} papers.")
            findings.extend(str(row.get("title", "")) for row in rows)
        elif path.is_dir():
            files = [file for file in path.rglob("*") if file.is_file()]
            label = "knowledge cards" if stage == Stage.KNOWLEDGE_EXTRACT else "project files"
            findings.append(f"Produced {len(files)} {label}.")
    receipt = _read_json(stage_dir / "selection_receipt.json", {})
    if receipt:
        findings.insert(
            0, "Measured metrics: " + json.dumps(receipt.get("metrics", {}), ensure_ascii=False)
        )
    if stage == Stage.RESOURCE_PLANNING:
        tasks = _read_json(stage_dir / "schedule.json", {}).get("tasks", [])
        findings.insert(0, f"Scheduled {len(tasks)} experiment tasks within the CPU budget.")
    elif stage == Stage.SEARCH_STRATEGY:
        queries = _read_json(stage_dir / "queries.json", {}).get("queries", [])
        findings.insert(0, f"Prepared {len(queries)} literature search queries.")
    elif stage == Stage.LITERATURE_SCREEN:
        screened = _read_json(stage_dir / "screen_batches.json", {}).get("candidates_screened")
        if screened is not None and findings:
            findings[0] = f"Screened {screened} candidates. {findings[0]}"
    summary = (
        paragraphs[0]
        if paragraphs
        else (findings[0] if findings else "Stage output artifacts are available for review.")
    )
    # These are display excerpts only; every full artifact and writer evidence
    # remains intact in process storage and is used without truncation.
    return summary[:1000], [line[:500] for line in findings[:8] if line]


def run_stage(context: dict) -> dict:
    stage = Stage[context["stage"].upper()]
    root = Path(context["workspace"])
    stage_dir = root / f"stage-{int(stage):02d}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    port = runtime()
    if stage in {Stage.EXPORT_PUBLISH, Stage.CITATION_VERIFY}:
        payload = {
            "workspace": str(root),
            "stage_dir": str(stage_dir),
            "language": context.get("language", "en"),
            "run_id": context["run_id"],
            "revision": context["revision"],
            "execution_id": context["execution_id"],
        }
        if stage == Stage.EXPORT_PUBLISH:
            payload["inputs"] = _publication_manifest(root, stage_dir)
            result = port.request("publication_prepare", payload)
        else:
            candidate = context.get("publication_candidate") or _read_json(
                root / "stage-22" / "publication_candidate.json"
            )
            if not isinstance(candidate, dict):
                raise ValueError(
                    "Final verification requires the exact persisted publication candidate"
                )
            payload["candidate"] = candidate
            payload["inputs"] = _read_json(root / "stage-22" / "publication-inputs.json", {})
            result = port.request("publication_verify", payload)
        if result.get("publication_candidate"):
            _json(stage_dir / "publication_candidate.json", result["publication_candidate"])
        outputs = result.setdefault("outputs", [])
        registered_paths = {str(Path(item["path"]).resolve()) for item in outputs}
        outputs.extend(
            item
            for item in _outputs(stage_dir)
            if str(Path(item["path"]).resolve()) not in registered_paths
        )
        return result
    config = _config(context)
    from researchclaw.pipeline._domain import _prompt_bank_domain_from_config

    domain = _prompt_bank_domain_from_config(config)
    prompts = PromptManager(domain=domain)
    llm = LLMClient.from_rc_config(config)
    if int(stage) >= 16:
        evidence = _evidence(root)
        _json(stage_dir / "writer_evidence.json", evidence)
        port.context["complete_evidence"] = evidence
    function = getattr(
        importlib.import_module(f"researchclaw.pipeline.stage_impls.{MODULES[int(stage)]}"),
        f"_execute_{stage.name.lower()}",
    )
    result = function(stage_dir, root, config, AdapterBundle(), llm=llm, prompts=prompts)
    _json(
        stage_dir / "stage-result.json",
        {
            "stage": stage.name.lower(),
            "status": result.status.value,
            "decision": result.decision,
            "error": result.error,
            "artifacts": list(result.artifacts),
        },
    )
    if result.status != StageStatus.DONE:
        if stage == Stage.QUALITY_GATE:
            return {
                "summary": result.error or "Manuscript requires revision",
                "findings": [],
                "limitations": [],
                "checks": [
                    {
                        "name": "scientific_quality",
                        "status": "failed",
                        "detail": result.error or "Quality gate failed",
                    }
                ],
                "outputs": _outputs(stage_dir),
                "decision": {
                    "action": "refine",
                    "restart_from": "paper_revision",
                    "reason": json.dumps(
                        _read_json(stage_dir / "quality_report.json", {}), ensure_ascii=False
                    ),
                },
            }
        raise PortError(
            {
                "code": "scientific_stage_failed",
                "message": result.error or f"{stage.name} did not pass",
                "outputs": _outputs(stage_dir),
                "restart_from": "paper_revision"
                if stage == Stage.QUALITY_GATE
                else stage.name.lower(),
            }
        )
    for filename in CONTRACTS[stage].output_files:
        path = stage_dir / filename
        if (
            not path.exists()
            or (path.is_file() and not path.stat().st_size)
            or (path.is_dir() and not any(path.iterdir()))
        ):
            raise ValueError(f"Missing nonempty required scientific output: {filename}")
    if stage == Stage.TOPIC_INIT:
        _scope_check(context, stage_dir, llm)
    if stage == Stage.LITERATURE_COLLECT:
        _source_registry(root, stage_dir)
    if stage == Stage.LITERATURE_SCREEN:
        _screen_identity(root, stage_dir)
    if stage in {Stage.EXPERIMENT_RUN, Stage.ITERATIVE_REFINE}:
        _execution_receipt(root, stage_dir, stage)
    if stage == Stage.PEER_REVIEW:
        _second_review(root, stage_dir, llm)
    if stage == Stage.QUALITY_GATE:
        _review_ledger(root, stage_dir, llm)
    if stage in {Stage.PAPER_DRAFT, Stage.PAPER_REVISION}:
        manuscript = stage_dir / (
            "paper_draft.md" if stage == Stage.PAPER_DRAFT else "paper_revised.md"
        )
        text = manuscript.read_text(encoding="utf-8")
        if len(text) < 4000 or any(
            marker in text.lower()
            for marker in ("[insert results", "[placeholder]", "template key finding")
        ):
            raise ValueError("Generated manuscript is incomplete or contains placeholder content")
    _json(stage_dir / "port-receipts.json", port.receipts)
    summary, findings = _report(stage_dir, stage)
    output = {
        "summary": summary,
        "findings": findings,
        "limitations": [
            "Reviewer personas may share the same model; source metadata resolution is distinct from claim support."
        ],
        "checks": [
            {
                "name": "scientific_output_contract",
                "status": "passed",
                "detail": CONTRACTS[stage].dod,
            }
        ],
        "outputs": _outputs(stage_dir),
    }
    if stage == Stage.RESEARCH_DECISION:
        action = result.decision.lower()
        if action in {"pivot", "refine"}:
            output["decision"] = {
                "action": action,
                "restart_from": "hypothesis_gen" if action == "pivot" else "iterative_refine",
                "reason": (stage_dir / "decision.md").read_text(encoding="utf-8"),
            }
    return output


def _outputs(stage_dir: Path) -> list[dict]:
    return [
        {
            "path": str(p.resolve()),
            "kind": "paper" if p.suffix == ".pdf" else "process",
            "name": p.name,
            "visibility": "process",
        }
        for p in sorted(stage_dir.rglob("*"))
        if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts
    ]
