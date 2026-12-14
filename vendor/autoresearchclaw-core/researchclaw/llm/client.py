"""Upstream-compatible model interface backed exclusively by the parent's Swarmflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from researchclaw.ports import PortError, runtime


@dataclass
class LLMResponse:
    content: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    finish_reason: str = ""
    truncated: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMConfig:
    primary_model: str = ""
    max_tokens: int = 8192
    temperature: float = 0.7


def has_complete_evidence() -> bool:
    """Whether the application supplies authoritative selected evidence on each call."""
    try:
        return bool(runtime().context.get("complete_evidence"))
    except RuntimeError:
        return False


class LLMClient:
    def __init__(self, config=None, *, role="researcher"):
        self.config = config or LLMConfig()
        self.role = role

    @classmethod
    def from_rc_config(cls, config):
        return cls(LLMConfig(primary_model=config.llm.primary_model))

    @classmethod
    def reviewer_from_rc_config(cls, config):
        return cls(
            LLMConfig(primary_model=config.llm.reviewer_model or config.llm.primary_model),
            role="reviewer",
        )

    def chat(
        self, messages, *, system=None, max_tokens=None, json_mode=False, temperature=None, **kwargs
    ):
        port = runtime()
        context = port.context
        instruction = str(context.get("instructions") or "")
        language = "Chinese" if context.get("language") == "zh" else "English"
        gpu_enabled = bool(context.get("options", {}).get("gpu_enabled"))
        gpu_type = str(context.get("options", {}).get("gpu_type") or "T4")
        if gpu_enabled:
            env_contract = (
                f"\n\nResearchPilot execution contract: Experiments execute on a Google Colab "
                f"NVIDIA {gpu_type} GPU (15 GB VRAM) with pre-installed PyTorch, CUDA, torchvision, "
                "NumPy, SciPy, pandas, scikit-learn, matplotlib, and Python standard library. "
                "Standard public benchmarks (e.g., CIFAR-10, Fashion-MNIST) may be loaded via "
                "torchvision.datasets(download=True) inside the Colab GPU runtime. "
                "Do not invoke pip install at runtime. "
            )
        else:
            env_contract = (
                "\n\nResearchPilot execution contract: The study uses isolated CPU only, "
                "no network or runtime package installation in generated programs. Use only "
                "NumPy, SciPy, pandas, scikit-learn, matplotlib and Python standard library. "
                "Use supplied local data or reproducible mathematical/synthetic simulations. "
            )
        constraints = (
            env_contract
            + "Never invent measurements or references; preserve actual negative results. "
            "Write manuscript prose in " + language + ". Keep Markdown section headings in English "
            "so the scientific section pipeline can identify them. "
            "Use supplied source cite keys in [cite_key] syntax."
            " Use Markdown images with supplied figure paths, Markdown tables and standard LaTeX math; "
            "the publisher owns document/figure environments. Do not emit raw document or include commands."
        )
        if instruction:
            effective_instruction = instruction
            if len(effective_instruction) > 24_000:
                # Keep full unresolved feedback while omitting huge already-passed review ledgers.
                effective_instruction = (
                    effective_instruction[:18_000]
                    + "\n...[truncated lengthy historical ledger details; focus on unresolved_major_issues and current artifacts]...\n"
                    + effective_instruction[-4_000:]
                )
            constraints += (
                "\nEffective user feedback for this execution (requirements must be addressed):\n"
                + effective_instruction
                + "\nDiagnostic errors in this feedback describe earlier attempts. Determine whether "
                "they still apply from the current code and its matching execution receipts. "
                "Do not treat historical failures as current findings, or successful execution "
                "as proof that the scientific requirements have been satisfied."
            )
        data = context.get("dataset")
        if data and data != "auto":
            constraints += f"\nSelected dataset: {data}. " + str(
                context.get("dataset_description", "")
            )
        if context.get("complete_evidence"):
            import json

            messages = list(messages) + [
                {
                    "role": "user",
                    "content": "Selected scientific evidence and statistical summaries (authoritative; "
                    "full raw records remain at the cited artifact paths; do not claim row-by-row review):\n"
                    + json.dumps(
                        context["complete_evidence"], ensure_ascii=False, separators=(",", ":")
                    ),
                }
            ]
        if context["stage"] in {"paper_outline", "paper_draft", "paper_revision"}:
            constraints += "\nFull-paper profile: approximately 4,500–6,500 English body words or 8,000–12,000 Chinese body characters, excluding references/tables. Write substantive sections supported by evidence; no filler, no manufactured results. Keep mathematical equations and proper in-text citation keys."
        payload = {
            "messages": messages,
            "system": (system or "") + constraints,
            "max_tokens": min(int(max_tokens or self.config.max_tokens), 32768),
            "json_mode": bool(json_mode),
            "role": f"{context['stage']}:{self.role}",
        }
        if self.config.primary_model:
            payload["model"] = self.config.primary_model
        if temperature is not None:
            payload["temperature"] = temperature
        result = port.request("model", payload)
        if result.get("finish_reason") in {"length", "max_tokens"} and context["stage"] in {
            "paper_draft",
            "paper_revision",
            "peer_review",
            "quality_gate",
        }:
            raise PortError(
                {
                    "code": "truncated_scientific_output",
                    "message": "Model output was truncated; no complete manuscript or review can be accepted.",
                }
            )
        content = result.get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise PortError(
                {"code": "empty_model_response", "message": "Model returned no scientific content"}
            )
        return LLMResponse(
            content=content,
            model=result.get("model", ""),
            prompt_tokens=int(result.get("prompt_tokens", 0)),
            completion_tokens=int(result.get("completion_tokens", 0)),
            total_tokens=int(result.get("total_tokens", 0)),
            finish_reason=result.get("finish_reason", ""),
            truncated=result.get("finish_reason") in {"length", "max_tokens"},
            raw=result,
        )
