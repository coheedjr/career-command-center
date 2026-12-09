"""Search preferences model for automated job discovery and screening.

Replaces the old JobPreference as the single authoritative source for
compensation, location, and search configuration.

The profile YAML's ``preferences`` section is validated against this model,
so no duplication of compensation or location fields exists between
configuration files.

Profile values override whatever defaults are defined in this model.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from src.models.base import StrictModel


class SearchPreferences(StrictModel):
    """Unified search preferences replacing the old JobPreference model.

    All fields have sensible defaults.  Profile YAML values override
    these defaults when present.

    Implements:
      - Target role families and job titles
      - Search and excluded keywords
      - Preferred industries
      - Compensation (single authoritative source)
      - Location, remote, and relocation preferences
      - Discovery source configuration (stub, adapters deferred to Phase 2)
    """

    model_config = StrictModel.model_config

    # ── Target criteria ────────────────────────────────────────────────

    role_families: list[str] = Field(
        default_factory=list,
        description="High-level career domains (e.g. 'Data Engineering', "
                    "'Software Engineering')",
    )
    job_titles: list[str] = Field(
        default_factory=list,
        description="Specific titles to match (e.g. 'Senior Data Engineer')",
    )
    search_keywords: list[str] = Field(
        default_factory=list,
        description="Additional keywords included in discovery searches",
    )
    excluded_keywords: list[str] = Field(
        default_factory=list,
        description="Terms that exclude opportunities from results",
    )
    preferred_industries: list[str] = Field(
        default_factory=list,
        description="Industries of interest (e.g. 'Technology', 'Healthcare')",
    )

    # ── Compensation ───────────────────────────────────────────────────
    # Single authoritative source — no duplication with any config file.

    min_salary: int | None = Field(
        default=None,
        ge=0,
        description="Minimum acceptable annual base salary (hard constraint)",
    )
    target_min_salary: int | None = Field(
        default=None,
        ge=0,
        description="Preferred minimum salary; defaults to min_salary if unset",
    )
    target_max_salary: int | None = Field(
        default=None,
        ge=0,
        description="Preferred maximum salary (informational, not a ceiling)",
    )

    # ── Location & work arrangement ────────────────────────────────────

    preferred_locations: list[str] = Field(
        default_factory=list,
        description="Preferred work locations (tacit priority order)",
    )
    remote_allowed: bool = Field(
        default=False,
        description="Whether remote positions are acceptable",
    )
    relocation_intended: bool = Field(
        default=False,
        description="Willingness to relocate (requires human review for specific locations)",
    )
    visa_sponsorship: bool = Field(
        default=False,
        description="Whether visa sponsorship is required",
    )

    # ── Discovery source config (stub) ─────────────────────────────────
    # Adapters are deferred to Phase 2.  Only configuration keys are stored.

    discovery_sources: list[dict[str, str]] = Field(
        default_factory=list,
        description="Discovery source configuration (adapter_name, base_url). "
                    "Adapters deferred to Phase 2.",
    )

    # ── Validators ─────────────────────────────────────────────────────

    @field_validator("target_max_salary", mode="before")
    @classmethod
    def validate_target_max_ordering(
        cls, v: int | None, info
    ) -> int | None:
        """target_max_salary >= min_salary when both set."""
        min_sal = info.data.get("min_salary")
        if v is not None and min_sal is not None and v < min_sal:
            raise ValueError(
                f"target_max_salary ({v}) must be >= min_salary ({min_sal})"
            )
        return v

    @field_validator("target_min_salary", mode="before")
    @classmethod
    def validate_target_min_ordering(
        cls, v: int | None, info
    ) -> int | None:
        """target_min_salary >= min_salary when both set."""
        min_sal = info.data.get("min_salary")
        if v is not None and min_sal is not None and v < min_sal:
            raise ValueError(
                f"target_min_salary ({v}) must be >= min_salary ({min_sal})"
            )
        return v

    @field_validator("target_max_salary", mode="after")
    @classmethod
    def validate_target_max_gte_target_min(
        cls, v: int | None, info
    ) -> int | None:
        """target_max_salary >= target_min_salary when both set."""
        target_min = info.data.get("target_min_salary")
        if v is not None and target_min is not None and v < target_min:
            raise ValueError(
                f"target_max_salary ({v}) must be >= "
                f"target_min_salary ({target_min})"
            )
        return v

    def copy_with_overrides(self, overrides: dict) -> SearchPreferences:
        """Create a new instance with profile values overriding defaults.

        Args:
            overrides: Dictionary of field values from the profile YAML
                       ``preferences`` section.

        Returns:
            A new SearchPreferences with merged values.
        """
        data = self.model_dump()
        for key, value in overrides.items():
            if value is not None:
                data[key] = value
        return SearchPreferences(**data)
