"""Pydantic schemas for evaluation pipeline results."""

from __future__ import annotations

from pydantic import Field

from src.models.base import StrictModel


class Stage1ExtractionResult(StrictModel):
    """Result from Stage 1: job requirement extraction.

    This model captures the raw output from the inference server's
    requirement extraction step. All fields are validated before
    Stage 2 begins.
    """

    title: str = Field(..., min_length=1)
    company: str = Field(..., min_length=1)
    location: str | None = Field(default=None)
    work_arrangement: str | None = Field(
        default=None,
        description="e.g. Remote, Hybrid, On-site",
    )
    requirements: list[dict] = Field(
        default_factory=list,
        description="Raw requirement dicts from inference (validated by schema)",
    )


class Stage2MatchResult(StrictModel):
    """Result from Stage 2: qualification matching.

    This model captures the inference server's qualification assessments.
    Each assessment must reference a requirement from Stage 1.
    """

    assessments: list[dict] = Field(
        default_factory=list,
        description="Raw qualification assessments from inference (validated by schema)",
    )


class MissingInformation(StrictModel):
    """An item of missing information requiring user clarification."""

    category: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    relevance: str = Field(..., min_length=1)


class EvaluationResult(StrictModel):
    """Complete evaluation result combining all pipeline stages."""

    job_title: str = Field(..., min_length=1)
    company: str = Field(..., min_length=1)
    location: str | None = Field(default=None)
    work_arrangement: str | None = Field(default=None)
    requirements: list[dict] = Field(default_factory=list)
    qualifications: list[dict] = Field(default_factory=list)
    confirmed_alignment_score: float = Field(ge=0.0, le=100.0)
    potential_alignment_score: float = Field(ge=0.0, le=100.0)
    eligibility: str = Field(
        description="ELIGIBLE, INELIGIBLE, or REVIEW_REQUIRED"
    )
    compensation_fit: str = Field(default="UNKNOWN")
    location_fit: str = Field(default="UNKNOWN")
    missing_information: list[MissingInformation] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
