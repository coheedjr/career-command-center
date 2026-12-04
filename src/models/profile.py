"""Pydantic schemas for the candidate profile.

Implements:
  CA-01: StrictModel base with extra="forbid" and frozen=True
  CA-03: Expanded profile with stable IDs, structured achievements,
          certification records, leadership scope, optional fields
  CA-09: Employment date validation
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from src.models.base import (
    StrictModel,
    StrictField,
    _validate_date,
    validate_date_range,
)


class Experience(StrictModel):
    """A single employment or internship entry."""

    model_config = StrictModel.model_config

    id: str = Field(..., min_length=1, description="Stable record identifier")
    company: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    start_date: str = Field(..., description="YYYY-MM or YYYY-MM-DD")
    end_date: str | None = Field(default=None, description="YYYY-MM or YYYY-MM-DD; None = current")
    responsibilities: list[str] = Field(default_factory=list)
    achievements: list[Achievement] = Field(default_factory=list)
    # Optional scope fields
    leadership_scope: list[str] = Field(default_factory=list)
    financial_responsibility: str | None = Field(default=None)
    verification_status: Literal["verified", "self_reported", "pending"] = (
        "self_reported"
    )

    @field_validator("start_date")
    @classmethod
    def validate_start_date(cls, v: str) -> str:
        return _validate_date(v, allow_month_only=True)

    @field_validator("end_date")
    @classmethod
    def validate_end_date(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_date(v, allow_month_only=True)

    @field_validator("end_date", mode="before")
    @classmethod
    def validate_end_date_not_before_start(
        cls, v: str | None, info
    ) -> str | None:
        # This runs after start_date validation
        start = info.data.get("start_date")
        if v is not None and start is not None:
            validate_date_range(start, v, field_name="employment date range")
        return v


class Achievement(StrictModel):
    """A structured achievement with stable ID and verification status.

    Implements CA-03: structured achievements with stable IDs,
    explicit verification status, and evidence references.
    """

    model_config = StrictModel.model_config

    id: str = Field(..., min_length=1, description="Stable record identifier")
    description: str = Field(..., min_length=1)
    evidence: list[str] = Field(
        default_factory=list,
        description="References to supporting evidence (e.g. 'profile.experiences[0].id-achievements[2]')",
    )
    verification_status: Literal["verified", "self_reported", "pending"] = (
        "self_reported"
    )


class ConfirmedGap(StrictModel):
    """An explicitly confirmed qualification gap.

    Implements CA-03: explicit gap tracking separate from assessment.
    """

    model_config = StrictModel.model_config

    id: str = Field(..., min_length=1, description="Stable record identifier")
    description: str = Field(..., min_length=1)
    evidence: list[str] = Field(default_factory=list)
    verification_status: Literal["verified", "self_reported"] = "self_reported"


class Education(StrictModel):
    """A single education entry."""

    model_config = StrictModel.model_config

    id: str = Field(..., min_length=1, description="Stable record identifier")
    institution: str = Field(..., min_length=1)
    degree: str = Field(..., min_length=1)
    field_of_study: str = Field(..., min_length=1)
    graduation_date: str | None = Field(default=None, description="YYYY-MM or YYYY-MM-DD")
    verification_status: Literal["verified", "self_reported", "pending"] = (
        "self_reported"
    )

    @field_validator("graduation_date")
    @classmethod
    def validate_graduation_date(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_date(v, allow_month_only=True)


class Skill(StrictModel):
    """A single skill with a proficiency level."""

    model_config = StrictModel.model_config

    id: str = Field(..., min_length=1, description="Stable record identifier")
    name: str = Field(..., min_length=1)
    level: Literal["beginner", "intermediate", "advanced", "expert"] = (
        "intermediate"
    )
    evidence: list[str] = Field(default_factory=list)
    verification_status: Literal["verified", "self_reported", "pending"] = (
        "self_reported"
    )


class Certification(StrictModel):
    """A structured certification record.

    Implements CA-03: structured certification records with stable IDs,
    issue dates, evidence references, and verification status.
    """

    model_config = StrictModel.model_config

    id: str = Field(..., min_length=1, description="Stable record identifier")
    name: str = Field(..., min_length=1)
    issuing_body: str = Field(..., min_length=1)
    issue_date: str | None = Field(default=None, description="YYYY-MM or YYYY-MM-DD")
    expiry_date: str | None = Field(default=None, description="YYYY-MM or YYYY-MM-DD")
    credential_id: str | None = Field(default=None)
    evidence: list[str] = Field(default_factory=list)
    verification_status: Literal["verified", "self_reported", "pending"] = (
        "self_reported"
    )

    @field_validator("issue_date")
    @classmethod
    def validate_issue_date(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_date(v, allow_month_only=True)

    @field_validator("expiry_date")
    @classmethod
    def validate_expiry_date(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_date(v, allow_month_only=True)

    @field_validator("expiry_date", mode="before")
    @classmethod
    def validate_expiry_not_before_issue(
        cls, v: str | None, info
    ) -> str | None:
        issue = info.data.get("issue_date")
        if v is not None and issue is not None:
            validate_date_range(issue, v, field_name="certification date range")
        return v


class JobPreference(StrictModel):
    """Candidate's job preferences for compensation and location.

    Implements CA-16: added target_min_salary to distinguish acceptable
    compensation from target compensation, and salary ordering validation.
    """

    model_config = StrictModel.model_config

    min_salary: int | None = Field(default=None, ge=0)
    target_min_salary: int | None = Field(
        default=None, ge=0,
        description="Preferred minimum salary; defaults to min_salary if not set",
    )
    target_max_salary: int | None = Field(default=None, ge=0)
    preferred_locations: list[str] = Field(default_factory=list)
    remote_allowed: bool = False
    relocation_intended: bool = False
    visa_sponsorship: bool = False

    @field_validator("target_max_salary", mode="before")
    @classmethod
    def validate_target_max_ordering(
        cls, v: int | None, info
    ) -> int | None:
        """target_max_salary should be >= min_salary when both are set (CA-16)."""
        min_sal = info.data.get("min_salary")
        if (
            v is not None
            and min_sal is not None
            and v < min_sal
        ):
            raise ValueError(
                f"target_max_salary ({v}) must be >= min_salary ({min_sal})"
            )
        return v

    @field_validator("target_min_salary", mode="before")
    @classmethod
    def validate_target_min_ordering(
        cls, v: int | None, info
    ) -> int | None:
        """target_min_salary should be >= min_salary when both are set (CA-16)."""
        min_sal = info.data.get("min_salary")
        if (
            v is not None
            and min_sal is not None
            and v < min_sal
        ):
            raise ValueError(
                f"target_min_salary ({v}) must be >= min_salary ({min_salary})"
            )
        return v

    @field_validator("target_max_salary", mode="after")
    @classmethod
    def validate_target_max_gte_target_min(
        cls, v: int | None, info
    ) -> int | None:
        """target_max_salary should be >= target_min_salary when both are set (CA-16)."""
        target_min = info.data.get("target_min_salary")
        if (
            v is not None
            and target_min is not None
            and v < target_min
        ):
            raise ValueError(
                f"target_max_salary ({v}) must be >= target_min_salary ({target_min})"
            )
        return v


class ContactInfo(StrictModel):
    """Optional contact information, separated from qualification data.

    Implements CA-03: separate optional contact info from qualification analysis data.
    """

    model_config = StrictModel.model_config

    name: str = Field(..., min_length=1)
    email: str = Field(..., min_length=1)
    phone: str | None = Field(default=None)
    linkedin: str | None = Field(default=None)
    portfolio: str | None = Field(default=None)


class CandidateProfile(StrictModel):
    """Complete candidate profile loaded from YAML.

    Implements CA-03: expanded profile with stable IDs, structured
    achievements, certification records, and explicit gap tracking.
    """

    model_config = StrictModel.model_config

    # Contact (optional)
    contact: ContactInfo

    # Qualification data (required minimums)
    experiences: list[Experience] = Field(..., min_length=1)
    education: list[Education] = Field(..., min_length=1)
    skills: list[Skill] = Field(..., min_length=1)

    # Optional sections
    certifications: list[Certification] = Field(default_factory=list)
    confirmed_gaps: list[ConfirmedGap] = Field(default_factory=list)
    preferences: JobPreference = Field(default_factory=JobPreference)
