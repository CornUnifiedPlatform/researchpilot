from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResearchBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope_fit: Literal["supported", "unsupported"] = Field(
        description=(
            "Whether the user's actual topic can be answered with this CPU-only tabular "
            "classification workflow and the selected dataset. Do not mark unrelated "
            "physical, laboratory, GPU, or other-domain research as supported by reframing it."
        )
    )
    scope_fit_reason: str = Field(min_length=20, max_length=800)
    title: str = Field(min_length=8, max_length=240)
    research_question: str = Field(min_length=12, max_length=800)
    scope: str = Field(min_length=20, max_length=2_000)
    objectives: list[str] = Field(min_length=2, max_length=6)
    hypotheses: list[str] = Field(min_length=1, max_length=4)
    limitations: list[str] = Field(min_length=1, max_length=6)


class LiteratureSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    search_query: str = Field(min_length=3, max_length=512)
    synthesis: str = Field(min_length=40, max_length=4_000)
    evidence_gaps: list[str] = Field(min_length=1, max_length=8)


class ManuscriptSections(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=8, max_length=240)
    abstract: str = Field(min_length=80, max_length=2_000)
    introduction: str = Field(min_length=80, max_length=6_000)
    related_work: str = Field(min_length=80, max_length=6_000)
    methods: str = Field(min_length=80, max_length=6_000)
    results: str = Field(min_length=80, max_length=6_000)
    discussion: str = Field(min_length=80, max_length=6_000)
    conclusion: str = Field(min_length=40, max_length=3_000)
    limitations: str = Field(min_length=40, max_length=3_000)


class ReviewReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: str = Field(min_length=2)
    major_findings: list[str] = Field(min_length=1)
    evidence_gaps: list[str] = Field(default_factory=list)
    required_changes: list[str] = Field(default_factory=list)
    numerical_claims_consistent: bool
    citation_existence_verified: bool
    claim_support_verified: bool
