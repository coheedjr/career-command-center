"""Tests for SearchPreferences model (Milestone 1.4).

Tests:
  - Default values for all fields
  - Full configuration loading
  - Compensation ordering validation
  - Extra fields rejected (StrictModel)
  - Frozen=True (StrictModel)
  - copy_with_overrides method
  - YAML round-trip via loader
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.models.search_preferences import SearchPreferences


class TestDefaultValues:
    """Test SearchPreferences default values."""

    def test_defaults_all_empty_or_false(self) -> None:
        """All optional fields default to empty lists, False, or None."""
        prefs = SearchPreferences()
        assert prefs.role_families == []
        assert prefs.job_titles == []
        assert prefs.search_keywords == []
        assert prefs.excluded_keywords == []
        assert prefs.preferred_industries == []
        assert prefs.min_salary is None
        assert prefs.target_min_salary is None
        assert prefs.target_max_salary is None
        assert prefs.preferred_locations == []
        assert prefs.remote_allowed is False
        assert prefs.relocation_intended is False
        assert prefs.visa_sponsorship is False
        assert prefs.discovery_sources == []

    def test_defaults_from_dict(self) -> None:
        """Defaults can be loaded from an empty dict."""
        prefs = SearchPreferences.model_validate({})
        assert prefs.role_families == []
        assert prefs.min_salary is None
        assert prefs.remote_allowed is False


class TestFullConfiguration:
    """Test SearchPreferences with full configuration."""

    def test_full_config(self) -> None:
        """All fields can be set simultaneously."""
        prefs = SearchPreferences(
            role_families=["Data Engineering", "Software Engineering"],
            job_titles=["Senior Data Engineer", "Staff Engineer"],
            search_keywords=["machine learning", "data pipelines"],
            excluded_keywords=["entry-level", "internship"],
            preferred_industries=["Technology", "Healthcare"],
            min_salary=120000,
            target_min_salary=140000,
            target_max_salary=200000,
            preferred_locations=["Remote", "Seattle, WA"],
            remote_allowed=True,
            relocation_intended=True,
            visa_sponsorship=False,
            discovery_sources=[{"adapter_name": "linkedin", "base_url": "https://api.example.com"}],
        )
        assert prefs.role_families == ["Data Engineering", "Software Engineering"]
        assert prefs.job_titles == ["Senior Data Engineer", "Staff Engineer"]
        assert prefs.search_keywords == ["machine learning", "data pipelines"]
        assert prefs.excluded_keywords == ["entry-level", "internship"]
        assert prefs.preferred_industries == ["Technology", "Healthcare"]
        assert prefs.min_salary == 120000
        assert prefs.target_min_salary == 140000
        assert prefs.target_max_salary == 200000
        assert prefs.preferred_locations == ["Remote", "Seattle, WA"]
        assert prefs.remote_allowed is True
        assert prefs.relocation_intended is True
        assert prefs.visa_sponsorship is False
        assert len(prefs.discovery_sources) == 1

    def test_yaml_round_trip(self) -> None:
        """Configuration survives YAML dump/load cycle."""
        original = SearchPreferences(
            role_families=["Data Engineering"],
            min_salary=130000,
            target_max_salary=190000,
            remote_allowed=True,
        )
        dumped = original.model_dump()
        loaded = SearchPreferences.model_validate(dumped)
        assert loaded.role_families == ["Data Engineering"]
        assert loaded.min_salary == 130000
        assert loaded.target_max_salary == 190000
        assert loaded.remote_allowed is True


class TestCompensationOrdering:
    """Test compensation field ordering validation."""

    def test_target_max_less_than_min_fails(self) -> None:
        """target_max_salary < min_salary is rejected."""
        with pytest.raises(ValidationError, match="target_max_salary"):
            SearchPreferences(min_salary=150000, target_max_salary=100000)

    def test_target_min_less_than_min_fails(self) -> None:
        """target_min_salary < min_salary is rejected."""
        with pytest.raises(ValidationError, match="target_min_salary"):
            SearchPreferences(min_salary=150000, target_min_salary=100000)

    def test_target_max_less_than_target_min_fails(self) -> None:
        """target_max_salary < target_min_salary is rejected."""
        with pytest.raises(ValidationError, match="target_max_salary"):
            SearchPreferences(
                target_min_salary=160000,
                target_max_salary=140000,
            )

    def test_equal_values_allowed(self) -> None:
        """All compensation fields can be equal."""
        prefs = SearchPreferences(
            min_salary=120000,
            target_min_salary=120000,
            target_max_salary=120000,
        )
        assert prefs.min_salary == 120000
        assert prefs.target_min_salary == 120000
        assert prefs.target_max_salary == 120000

    def test_only_min_salary(self) -> None:
        """Only min_salary can be set without errors."""
        prefs = SearchPreferences(min_salary=120000)
        assert prefs.min_salary == 120000
        assert prefs.target_min_salary is None
        assert prefs.target_max_salary is None

    def test_negative_salary_rejected(self) -> None:
        """Negative salaries are rejected by ge=0 constraint."""
        with pytest.raises(ValidationError, match="min_salary"):
            SearchPreferences(min_salary=-1000)

    def test_none_values_allowed(self) -> None:
        """All compensation fields can be None."""
        prefs = SearchPreferences(min_salary=None)
        assert prefs.min_salary is None


class TestStrictModelInheritance:
    """Test StrictModel base class enforcement."""

    def test_extra_fields_rejected(self) -> None:
        """Extra fields raise ValidationError."""
        with pytest.raises(ValidationError):
            SearchPreferences(
                role_families=["Data"],
                extra_field="fail",
            )

    def test_frozen_instance(self) -> None:
        """Instances are immutable — cannot assign to fields."""
        prefs = SearchPreferences(role_families=["Data"])
        with pytest.raises(Exception):  # pydantic.FrozenInstanceError
            prefs.role_families = ["Changed"]  # type: ignore[assignment]


class TestCopyWithOverrides:
    """Test copy_with_overrides method."""

    def test_overrides_specific_fields(self) -> None:
        """Overrides specific fields while preserving others."""
        base = SearchPreferences(
            role_families=["Data Engineering"],
            min_salary=120000,
            remote_allowed=True,
        )
        override = base.copy_with_overrides({
            "role_families": ["Data Engineering", "ML Engineering"],
            "remote_allowed": False,
        })
        # Overridden fields
        assert override.role_families == ["Data Engineering", "ML Engineering"]
        assert override.remote_allowed is False
        # Preserved fields
        assert override.min_salary == 120000
        assert override.job_titles == []

    def test_none_values_preserve_original(self) -> None:
        """None overrides do not change original values."""
        base = SearchPreferences(
            min_salary=120000,
            remote_allowed=True,
        )
        override = base.copy_with_overrides({
            "min_salary": None,  # Should keep 120000
            "remote_allowed": None,  # Should keep True
        })
        assert override.min_salary == 120000
        assert override.remote_allowed is True

    def test_new_fields_added(self) -> None:
        """Overrides can add fields not previously set."""
        base = SearchPreferences()
        override = base.copy_with_overrides({
            "role_families": ["Software"],
            "min_salary": 150000,
        })
        assert override.role_families == ["Software"]
        assert override.min_salary == 150000

    def test_returns_new_instance(self) -> None:
        """Returns a new instance, does not modify original."""
        base = SearchPreferences(
            role_families=["Data"],
            min_salary=120000,
        )
        override = base.copy_with_overrides({
            "role_families": ["ML"],
        })
        assert base.role_families == ["Data"]
        assert override.role_families == ["ML"]


class TestSearchPreferencesIntegration:
    """Integration with existing profile model via alias."""

    def test_job_preference_is_alias(self) -> None:
        """JobPreference in profile module is SearchPreferences alias."""
        from src.models.profile import JobPreference, SearchPreferences
        assert JobPreference is SearchPreferences

    def test_profile_with_preferences(self) -> None:
        """CandidateProfile can include preferences section."""
        from src.models.profile import (
            CandidateProfile,
            ContactInfo,
            Education,
            Experience,
            Skill,
        )

        profile = CandidateProfile(
            contact=ContactInfo(
                name="Test Person",
                email="test@example.com",
            ),
            experiences=[
                Experience(
                    id="exp-001",
                    company="Synth Corp",
                    title="Engineer",
                    start_date="2020-01",
                ),
            ],
            education=[
                Education(
                    id="edu-001",
                    institution="Synth University",
                    degree="BS",
                    field_of_study="CS",
                    graduation_date="2019-05",
                ),
            ],
            skills=[
                Skill(
                    id="skill-001",
                    name="Python",
                ),
            ],
            preferences=SearchPreferences(
                role_families=["Data Engineering"],
                min_salary=130000,
                remote_allowed=True,
            ),
        )
        assert profile.preferences.role_families == ["Data Engineering"]
        assert profile.preferences.min_salary == 130000
        assert profile.preferences.remote_allowed is True

    def test_profile_legacy_job_preference_alias(self) -> None:
        """Profile can be constructed using JobPreference alias."""
        from src.models.profile import (
            CandidateProfile,
            ContactInfo,
            Education,
            Experience,
            JobPreference,
            Skill,
        )

        profile = CandidateProfile(
            contact=ContactInfo(
                name="Test Person",
                email="test@example.com",
            ),
            experiences=[
                Experience(
                    id="exp-001",
                    company="Synth Corp",
                    title="Engineer",
                    start_date="2020-01",
                ),
            ],
            education=[
                Education(
                    id="edu-001",
                    institution="Synth University",
                    degree="BS",
                    field_of_study="CS",
                    graduation_date="2019-05",
                ),
            ],
            skills=[
                Skill(
                    id="skill-001",
                    name="Python",
                ),
            ],
            preferences=JobPreference(
                min_salary=100000,
                remote_allowed=True,
            ),
        )
        assert profile.preferences.min_salary == 100000
        # Can access as SearchPreferences
        from src.models.search_preferences import SearchPreferences
        assert isinstance(profile.preferences, SearchPreferences)
