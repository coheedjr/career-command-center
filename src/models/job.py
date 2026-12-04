"""Pydantic schemas for job descriptions, requirements, and compensation.

Implements:
  CA-06: Structured compensation model with validated fields
  CA-07: Requirement IDs, source excerpts, and traceability
  M1.2: Work arrangement field
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from src.models.base import StrictModel, StrictField


class JobRequirement(StrictModel):
    """A single requirement extracted from a job description.

    Implements CA-07: stable requirement_id, source_excerpt for traceability.
    """

    model_config = StrictModel.model_config

    id: str = Field(..., min_length=1, description="Stable identifier (e.g. 'req-001')")
    category: Literal["mandatory", "preferred"]
    name: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    source_excerpt: str | None = Field(
        default=None,
        description="Original text excerpt from the job description source",
    )


class Compensation(StrictModel):
    """Structured compensation data from a job description.

    Implements CA-06: replaces untyped dict with validated structured model.
    """

    model_config = StrictModel.model_config

    currency: str = Field(default="USD", min_length=2)
    pay_period: Literal["yearly", "monthly", "hourly"] = "yearly"
    minimum: int | None = Field(default=None, ge=0)
    maximum: int | None = Field(default=None, ge=0)
    # Note: maximum is a target, not an absolute ceiling (per CA-06)
    disclosed: bool = Field(
        default=True,
        description="Whether compensation was explicitly disclosed in the job description",
    )

    @field_validator("maximum", mode="before")
    @classmethod
    def validate_max_not_below_min(
        cls, v: int | None, info
    ) -> int | None:
        min_val = info.data.get("minimum")
        if v is not None and min_val is not None and v < min_val:
            raise ValueError("compensation maximum cannot be below minimum")
        return v


class FitStatus:
    """Possible statuses for compensation or location fit assessment.

    Implements CA-06: replaces Boolean fields with explicit statuses.
    Preserves unknown and partial match states.
    """

    UNKNOWN = "UNKNOWN"
    MATCH = "MATCH"
    PARTIAL_MATCH = "PARTIAL_MATCH"
    MISMATCH = "MISMATCH"


class JobDescription(StrictModel):
    """A parsed job description.

    Implements CA-06: structured compensation instead of untyped dict.
    Implements CA-07: requirements with stable IDs.
    Implements M1.2: work_arrangement field.
    """

    model_config = StrictModel.model_config

    source_file: str = Field(..., min_length=1, description="Path to the source file")
    source_text: str = Field(
        default="",
        description="Raw text contents of the source file, separated from provenance",
    )
    title: str = Field(..., min_length=1)
    company: str = Field(..., min_length=1)
    location: str | None = Field(default=None)
    work_arrangement: str | None = Field(
        default=None,
        description="e.g. Remote, Hybrid, On-site",
    )
    compensation: Compensation | None = Field(default=None)
    requirements: list[JobRequirement] = Field(default_factory=list)
