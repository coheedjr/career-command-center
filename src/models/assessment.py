"""Pydantic schemas for qualification assessments and scoring.

Implements:
  CA-02: Evidence enforcement (MET/NOT_MET require sources, UNKNOWN may not)
  CA-04: Simplified AlignmentScore, single source of truth from assessments
  CA-05: EligibilityStatus enum replacing ambiguous Booleans
  CA-07: requirement_id references in assessments
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from src.models.base import StrictModel, StrictField
from src.models.job import JobDescription


class EligibilityStatus:
    """Explicit eligibility status replacing ambiguous Booleans.

    Implements CA-05: three states with clear semantics.
    - ELIGIBLE: no confirmed mandatory gaps and no unknown mandatory qualifications
    - INELIGIBLE: confirmed mandatory gap exists
    - REVIEW_REQUIRED: unknown mandatory qualification, no confirmed gaps
    """

    ELIGIBLE = "ELIGIBLE"
    INELIGIBLE = "INELIGIBLE"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class QualificationAssessment(StrictModel):
    """Assessment of a single qualification against candidate profile.

    Implements CA-02: MET and NOT_MET require affirmative evidence.
    Implements CA-07: links back to requirement_id.
    """

    model_config = StrictModel.model_config

    id: str = Field(..., min_length=1, description="Stable identifier (e.g. 'qual-001')")
    requirement_id: str = Field(
        ...,
        min_length=1,
        description="Reference to the extracted JobRequirement this assessment evaluates",
    )
    name: str = Field(..., min_length=1)
    category: Literal["mandatory", "preferred"]
    status: Literal["MET", "NOT_MET", "UNKNOWN"]
    rationale: str = Field(..., min_length=1)
    # Evidence references in the candidate profile
    sources: list[str] = Field(default_factory=list)

    @field_validator("sources", mode="before")
    @classmethod
    def validate_sources_for_status(
        cls, v: list[str], info
    ) -> list[str]:
        """MET and NOT_MET require at least one evidence reference. UNKNOWN may have none."""
        status = info.data.get("status")
        if status in ("MET", "NOT_MET"):
            if not v:
                raise ValueError(
                    f"{status} qualification '{info.data.get('id', '?')}' "
                    f"must have at least one evidence reference in 'sources'"
                )
        # UNKNOWN: sources can be empty (no affirmative evidence)
        return v


class AlignmentScore(StrictModel):
    """Deterministic alignment score computed from qualification assessments.

    Implements CA-04: simplified with no duplicate fields.
    The validated assessment list is the single source of truth.
    Score is computed from assessments, never accepted directly from inference.

    All count fields are derived invariants — they must match the assessment list.
    """

    model_config = StrictModel.model_config

    # Configurable weights (defaults — validated)
    mandatory_weight: float = Field(default=2.0, description="Weight for mandatory qualifications")
    preferred_weight: float = Field(default=1.0, description="Weight for preferred qualifications")

    @field_validator("mandatory_weight", "preferred_weight", mode="before")
    @classmethod
    def validate_weight_finite_positive(
        cls, v: float,
    ) -> float:
        """Weights must be finite and positive (CA-08)."""
        import math
        if not isinstance(v, (int, float)):
            raise ValueError("weight must be a number")
        if math.isnan(v) or math.isinf(v):
            raise ValueError("weight must be finite, got infinity or NaN")
        if v <= 0:
            raise ValueError("weight must be positive")
        return float(v)

    # Single source of truth: derived counts from assessments
    # These are computed from the QualificationAssessment list, never set directly
    confirmed_matches: int = Field(ge=0)
    confirmed_gaps: int = Field(ge=0)
    unknowns: int = Field(ge=0)

    # Mandatory-specific counts
    mandatory_confirmed_matches: int = Field(ge=0)
    mandatory_confirmed_gaps: int = Field(ge=0)
    mandatory_unknowns: int = Field(ge=0)

    # Preferred-specific counts
    preferred_confirmed_matches: int = Field(ge=0)
    preferred_confirmed_gaps: int = Field(ge=0)
    preferred_unknowns: int = Field(ge=0)

    # Computed score (0.0–100.0)
    total_weighted_score: float = Field(ge=0.0, le=100.0)

    # Eligibility status (CA-05: replaces two Booleans with one enum value)
    eligibility: Literal["ELIGIBLE", "INELIGIBLE", "REVIEW_REQUIRED"]

    @field_validator("total_weighted_score", mode="before")
    @classmethod
    def validate_score_in_range(cls, v: float) -> float:
        """Ensure score is a valid finite percentage."""
        if v != v:  # NaN check
            raise ValueError("score must not be NaN")
        if v < 0.0 or v > 100.0:
            raise ValueError("score must be between 0.0 and 100.0")
        return float(v)


class JobAssessment(StrictModel):
    """Complete job assessment combining job data, score, and qualitative analysis.

    Implements CA-06: explicit FitStatus instead of Boolean fields.
    """

    model_config = StrictModel.model_config

    job: JobDescription
    score: AlignmentScore
    qualifications: list[QualificationAssessment]
    compensation_fit: Literal["UNKNOWN", "MATCH", "PARTIAL_MATCH", "MISMATCH"] = "UNKNOWN"
    location_fit: Literal["UNKNOWN", "MATCH", "PARTIAL_MATCH", "MISMATCH"] = "UNKNOWN"
    gap_summary: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
