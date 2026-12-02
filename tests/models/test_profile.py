"""Tests for profile schema validation.

Tests:
  CA-01: StrictModel base with extra="forbid" and frozen=True
  CA-03: Expanded profile with stable IDs, structured achievements,
          certification records, leadership scope, optional fields
  CA-09: Employment date validation
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.models.profile import (
    Achievement,
    CandidateProfile,
    Certification,
    ConfirmedGap,
    ContactInfo,
    Education,
    Experience,
    JobPreference,
    Skill,
)


class TestStrictModelCA01:
    """CA-01: extra='forbid' and frozen=True on all models."""

    def test_experience_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Experience(
                id="exp-001",
                company="",
                title="Eng",
                start_date="2020-01",
                extra_field="fail",
            )

    def test_experience_is_immutable(self) -> None:
        e = Experience(
            id="exp-001",
            company="Co",
            title="Eng",
            start_date="2020-01",
        )
        with pytest.raises(Exception):
            e.company = "Changed"

    def test_education_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Education(
                id="edu-001",
                institution="U",
                degree="B.S.",
                field_of_study="CS",
                unknown="fail",
            )

    def test_skill_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Skill(
                id="skill-001",
                name="Python",
                level="expert",
                unexpected="fail",
            )

    def test_achievement_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Achievement(
                id="ach-001",
                description="Test",
                verification_status="self_reported",
                extra="fail",
            )

    def test_certification_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Certification(
                id="cert-001",
                name="AWS",
                issuing_body="AWS",
                verification_status="self_reported",
                extra="fail",
            )


class TestExperienceSchema:
    """Test Experience model validation."""

    def test_valid_experience(self) -> None:
        exp = Experience(
            id="exp-001",
            company="TestCo",
            title="Engineer",
            start_date="2020-01",
            end_date="2023-06",
            responsibilities=["Built API"],
            achievements=[
                Achievement(
                    id="ach-001",
                    description="Improved performance",
                )
            ],
        )
        assert exp.id == "exp-001"

    def test_current_role_null_end_date(self) -> None:
        exp = Experience(
            id="exp-001",
            company="TestCo",
            title="Engineer",
            start_date="2023-07",
            end_date=None,
        )
        assert exp.end_date is None

    def test_empty_id_raises(self) -> None:
        with pytest.raises(ValidationError):
            Experience(
                id="",
                company="TestCo",
                title="Eng",
                start_date="2020-01",
            )

    def test_empty_company_raises(self) -> None:
        with pytest.raises(ValidationError):
            Experience(
                id="exp-001",
                company="",
                title="Eng",
                start_date="2020-01",
            )


class TestDateValidationCA09:
    """CA-09: employment date validation."""

    def test_valid_YYYY_MM(self) -> None:
        Experience(
            id="exp-001",
            company="Co",
            title="Eng",
            start_date="2020-01",
        )

    def test_valid_YYYY_MM_DD(self) -> None:
        Experience(
            id="exp-001",
            company="Co",
            title="Eng",
            start_date="2020-01-15",
            end_date="2023-06-30",
        )

    def test_invalid_month_raises(self) -> None:
        with pytest.raises(ValidationError):
            Experience(
                id="exp-001",
                company="Co",
                title="Eng",
                start_date="2020-13",
            )

    def test_invalid_format_raises(self) -> None:
        with pytest.raises(ValidationError):
            Experience(
                id="exp-001",
                company="Co",
                title="Eng",
                start_date="01/2020",
            )

    def test_end_date_before_start_raises(self) -> None:
        with pytest.raises(ValidationError):
            Experience(
                id="exp-001",
                company="Co",
                title="Eng",
                start_date="2023-01",
                end_date="2020-06",
            )


class TestAchievementSchema:
    """Test Achievement model (CA-03: structured achievements)."""

    def test_valid_achievement(self) -> None:
        ach = Achievement(
            id="ach-001",
            description="Improved performance by 20%",
            evidence=["exp-001.responsibilities[0]"],
            verification_status="verified",
        )
        assert ach.id == "ach-001"

    def test_achievement_without_evidence(self) -> None:
        ach = Achievement(
            id="ach-001",
            description="Mentored team",
            evidence=[],
            verification_status="self_reported",
        )
        assert ach.evidence == []

    def test_empty_id_raises(self) -> None:
        with pytest.raises(ValidationError):
            Achievement(
                id="",
                description="Test",
            )

    def test_empty_description_raises(self) -> None:
        with pytest.raises(ValidationError):
            Achievement(
                id="ach-001",
                description="",
            )


class TestCertificationSchema:
    """Test Certification model (CA-03: structured certification records)."""

    def test_valid_certification(self) -> None:
        cert = Certification(
            id="cert-001",
            name="AWS Solutions Architect",
            issuing_body="Amazon Web Services",
            issue_date="2020-06",
            verification_status="verified",
        )
        assert cert.name == "AWS Solutions Architect"

    def test_certification_with_expiry(self) -> None:
        cert = Certification(
            id="cert-001",
            name="AWS",
            issuing_body="AWS",
            issue_date="2020-06",
            expiry_date="2025-06",
        )
        assert cert.expiry_date == "2025-06"

    def test_expiry_before_issue_raises(self) -> None:
        with pytest.raises(ValidationError):
            Certification(
                id="cert-001",
                name="AWS",
                issuing_body="AWS",
                issue_date="2025-06",
                expiry_date="2020-06",
            )

    def test_empty_name_raises(self) -> None:
        with pytest.raises(ValidationError):
            Certification(
                id="cert-001",
                name="",
                issuing_body="AWS",
            )


class TestConfirmedGapSchema:
    """Test ConfirmedGap model (CA-03: explicit gap tracking)."""

    def test_valid_gap(self) -> None:
        gap = ConfirmedGap(
            id="gap-001",
            description="No Docker experience",
            verification_status="self_reported",
        )
        assert gap.id == "gap-001"

    def test_empty_id_raises(self) -> None:
        with pytest.raises(ValidationError):
            ConfirmedGap(
                id="",
                description="No Docker experience",
            )


class TestContactInfoSchema:
    """Test ContactInfo model (CA-03: optional contact separated from qualification data)."""

    def test_valid_contact(self) -> None:
        contact = ContactInfo(
            name="Alex Chen",
            email="alex.chen@test-domain.example",
        )
        assert contact.name == "Alex Chen"

    def test_contact_optional_fields(self) -> None:
        contact = ContactInfo(
            name="Test",
            email="test@example.com",
            phone="+1-555-0100",
            linkedin="https://linkedin.com/in/test",
            portfolio="https://example.com",
        )
        assert contact.phone is not None


class TestJobPreferenceSchema:
    """Test JobPreference model."""

    def test_valid_preferences(self) -> None:
        pref = JobPreference(
            min_salary=100000,
            target_max_salary=150000,
            remote_allowed=True,
        )
        assert pref.target_max_salary == 150000

    def test_min_salary_must_be_non_negative(self) -> None:
        with pytest.raises(ValidationError):
            JobPreference(min_salary=-100)


class TestCandidateProfileSchema:
    """Test CandidateProfile model validation."""

    def test_valid_profile(self, sample_profile_data: dict) -> None:
        """A valid YAML profile loads without error."""
        profile = CandidateProfile.model_validate(sample_profile_data)
        assert profile.contact.name == "Alex Chen"
        assert len(profile.experiences) == 2
        assert len(profile.education) == 2
        assert len(profile.skills) == 5
        assert len(profile.certifications) == 2
        # CA-03: structured achievements
        assert len(profile.experiences[0].achievements) == 3
        assert profile.experiences[0].achievements[0].id == "ach-001"
        # CA-03: explicit gaps field
        assert isinstance(profile.confirmed_gaps, list)
        # CA-03: job preference
        assert profile.preferences.target_max_salary == 180000

    def test_profile_is_immutable(self, sample_profile_data: dict) -> None:
        profile = CandidateProfile.model_validate(sample_profile_data)
        with pytest.raises(Exception):
            profile.contact.name = "Changed"

    def test_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            CandidateProfile(
                contact=ContactInfo(
                    name="Test",
                    email="test@example.com",
                ),
                experiences=[
                    Experience(
                        id="exp-001",
                        company="Co",
                        title="Eng",
                        start_date="2020-01",
                    )
                ],
                education=[
                    Education(
                        id="edu-001",
                        institution="U",
                        degree="B.S.",
                        field_of_study="CS",
                    )
                ],
                skills=[
                    Skill(
                        id="skill-001",
                        name="Python",
                    )
                ],
                extra="fail",
            )

    def test_experiences_have_stable_ids(self, sample_profile_data: dict) -> None:
        """CA-03: all experiences have stable IDs."""
        profile = CandidateProfile.model_validate(sample_profile_data)
        for exp in profile.experiences:
            assert exp.id and len(exp.id) > 0

    def test_achievements_have_stable_ids(self, sample_profile_data: dict) -> None:
        """CA-03: all achievements have stable IDs."""
        profile = CandidateProfile.model_validate(sample_profile_data)
        for exp in profile.experiences:
            for ach in exp.achievements:
                assert ach.id and len(ach.id) > 0

    def test_certifications_have_stable_ids(self, sample_profile_data: dict) -> None:
        """CA-03: all certifications have stable IDs."""
        profile = CandidateProfile.model_validate(sample_profile_data)
        for cert in profile.certifications:
            assert cert.id and len(cert.id) > 0

    def test_synthetic_data_only(self, sample_profile_data: dict) -> None:
        """Fixture data must be synthetic."""
        email = sample_profile_data.get("contact", {}).get("email", "")
        assert "test-domain" in email or "example" in email
