"""Tests for Pydantic schema validation of assessment models.

Tests:
  CA-01: extra="forbid" rejects unexpected fields
  CA-02: MET/NOT_MET require evidence sources, UNKNOWN may not
  CA-04: simplified AlignmentScore without duplicate fields
  CA-05: EligibilityStatus replaces Booleans
  CA-07: requirement_id reference present
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.models.assessment import (
    AlignmentScore,
    EligibilityStatus,
    JobAssessment,
    QualificationAssessment,
)


class TestQualificationAssessmentValidation:
    """Verify that QualificationAssessment enforces all business rules."""

    def test_valid_assessment_with_requirement_id(self) -> None:
        """A fully valid assessment with requirement_id passes."""
        a = QualificationAssessment(
            id="qual-001",
            requirement_id="req-001",
            name="Python experience",
            category="mandatory",
            status="MET",
            rationale="Candidate has 5+ years of Python experience.",
            sources=["profile.experiences[0].title"],
        )
        assert a.requirement_id == "req-001"

    def test_missing_id_raises(self) -> None:
        """Missing stable ID raises ValidationError."""
        with pytest.raises(ValidationError):
            QualificationAssessment(
                id="",
                requirement_id="req-001",
                name="Python experience",
                category="mandatory",
                status="MET",
                rationale="Test",
                sources=[],
            )

    def test_missing_requirement_id_raises(self) -> None:
        """Missing requirement_id reference raises ValidationError."""
        with pytest.raises(ValidationError):
            QualificationAssessment(
                id="qual-001",
                requirement_id="",
                name="Python experience",
                category="mandatory",
                status="MET",
                rationale="Test",
                sources=[],
            )

    def test_extra_fields_rejected(self) -> None:
        """CA-01: extra fields are rejected."""
        with pytest.raises(ValidationError):
            QualificationAssessment(
                id="qual-001",
                requirement_id="req-001",
                name="Python",
                category="mandatory",
                status="MET",
                rationale="Test",
                sources=["profile.x"],
                unexpected_field="should_fail",
            )

    def test_immutable(self) -> None:
        """Models are immutable."""
        a = QualificationAssessment(
            id="qual-001",
            requirement_id="req-001",
            name="Python",
            category="mandatory",
            status="MET",
            rationale="Test",
            sources=["profile.x"],
        )
        with pytest.raises(Exception):
            a.name = "changed"


class TestQualificationEvidenceEnforcement:
    """CA-02: MET and NOT_MET require evidence sources; UNKNOWN may not."""

    def test_met_without_sources_rejected(self) -> None:
        """MET status with empty sources raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            QualificationAssessment(
                id="qual-001",
                requirement_id="req-001",
                name="Python experience",
                category="mandatory",
                status="MET",
                rationale="Candidate is qualified.",
                sources=[],
            )
        assert "sources" in str(exc_info.value)

    def test_not_met_without_sources_rejected(self) -> None:
        """NOT_MET status with empty sources raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            QualificationAssessment(
                id="qual-002",
                requirement_id="req-002",
                name="PhD required",
                category="mandatory",
                status="NOT_MET",
                rationale="Candidate has Master's only.",
                sources=[],
            )
        assert "sources" in str(exc_info.value)

    def test_unknown_with_sources(self) -> None:
        """UNKNOWN with some evidence is valid (partial evidence)."""
        a = QualificationAssessment(
            id="qual-003",
            requirement_id="req-003",
            name="Spark experience",
            category="mandatory",
            status="UNKNOWN",
            rationale="Listed SQL at advanced but no Spark projects.",
            sources=["profile.skills[2]"],
        )
        assert a.status == "UNKNOWN"

    def test_unknown_without_sources(self) -> None:
        """UNKNOWN without sources is valid (insufficient evidence)."""
        a = QualificationAssessment(
            id="qual-004",
            requirement_id="req-004",
            name="Airflow experience",
            category="preferred",
            status="UNKNOWN",
            rationale="No evidence in profile.",
            sources=[],
        )
        assert a.status == "UNKNOWN"
        assert a.sources == []

    def test_met_with_sources(self) -> None:
        """MET with sources is valid."""
        a = QualificationAssessment(
            id="qual-005",
            requirement_id="req-005",
            name="Cloud infrastructure",
            category="mandatory",
            status="MET",
            rationale="Led cloud migration.",
            sources=["profile.experiences[0].responsibilities[1]"],
        )
        assert a.sources == ["profile.experiences[0].responsibilities[1]"]

    def test_not_met_with_sources(self) -> None:
        """NOT_MET with sources is valid (affirmative negative evidence)."""
        a = QualificationAssessment(
            id="qual-006",
            requirement_id="req-006",
            name="5+ years experience",
            category="mandatory",
            status="NOT_MET",
            rationale="Candidate has 2 years total.",
            sources=["profile.experiences[0].start_date", "profile.experiences[1].start_date"],
        )
        assert a.status == "NOT_MET"


class TestAlignmentScoreValidation:
    """CA-04: Simplified AlignmentScore without duplicate fields."""

    def test_valid_score_with_eligibility_status(self) -> None:
        """Score with eligibility status passes."""
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=3,
            confirmed_gaps=1,
            unknowns=1,
            mandatory_confirmed_matches=2,
            mandatory_confirmed_gaps=1,
            mandatory_unknowns=1,
            preferred_confirmed_matches=1,
            preferred_confirmed_gaps=0,
            preferred_unknowns=0,
            total_weighted_score=75.0,
            eligibility=EligibilityStatus.REVIEW_REQUIRED,
        )
        assert score.total_weighted_score == 75.0

    def test_invalid_eligibility_status(self) -> None:
        """Invalid eligibility value raises ValidationError."""
        with pytest.raises(ValidationError):
            AlignmentScore(
                mandatory_weight=2.0,
                preferred_weight=1.0,
                confirmed_matches=0,
                confirmed_gaps=0,
                unknowns=0,
                mandatory_confirmed_matches=0,
                mandatory_confirmed_gaps=0,
                mandatory_unknowns=0,
                preferred_confirmed_matches=0,
                preferred_confirmed_gaps=0,
                preferred_unknowns=0,
                total_weighted_score=0.0,
                eligibility="approved",
            )

    def test_no_duplicate_count_fields(self) -> None:
        """AlignmentScore no longer has separate mandatory_met/preferred_met fields.
        
        CA-04: these were removed as duplicates. Only confirmed_matches/
        confirmed_gaps/unknowns at top level plus mandatory/confirmed_counts.
        """
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=3,
            confirmed_gaps=1,
            unknowns=1,
            mandatory_confirmed_matches=2,
            mandatory_confirmed_gaps=1,
            mandatory_unknowns=1,
            preferred_confirmed_matches=1,
            preferred_confirmed_gaps=0,
            preferred_unknowns=0,
            total_weighted_score=75.0,
            eligibility=EligibilityStatus.REVIEW_REQUIRED,
        )
        # Verify no unexpected fields by checking model fields
        assert not hasattr(score, "mandatory_met")
        assert not hasattr(score, "mandatory_total")
        assert not hasattr(score, "preferred_met")
        assert not hasattr(score, "preferred_total")

    def test_eligible_status(self) -> None:
        """No mandatory gaps and no unknown mandatory → ELIGIBLE."""
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=5,
            confirmed_gaps=0,
            unknowns=1,
            mandatory_confirmed_matches=4,
            mandatory_confirmed_gaps=0,
            mandatory_unknowns=0,
            preferred_confirmed_matches=1,
            preferred_confirmed_gaps=0,
            preferred_unknowns=1,
            total_weighted_score=92.85714285714286,
            eligibility=EligibilityStatus.ELIGIBLE,
        )
        assert score.eligibility == EligibilityStatus.ELIGIBLE

    def test_ineligible_status(self) -> None:
        """Any NOT_MET mandatory → INELIGIBLE."""
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=3,
            confirmed_gaps=1,
            unknowns=0,
            mandatory_confirmed_matches=2,
            mandatory_confirmed_gaps=1,
            mandatory_unknowns=0,
            preferred_confirmed_matches=1,
            preferred_confirmed_gaps=0,
            preferred_unknowns=0,
            total_weighted_score=66.66666666666666,
            eligibility=EligibilityStatus.INELIGIBLE,
        )
        assert score.eligibility == EligibilityStatus.INELIGIBLE

    def test_review_required_status(self) -> None:
        """UNKNOWN mandatory with no NOT_MET mandatory → REVIEW_REQUIRED."""
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=3,
            confirmed_gaps=0,
            unknowns=1,
            mandatory_confirmed_matches=2,
            mandatory_confirmed_gaps=0,
            mandatory_unknowns=1,
            preferred_confirmed_matches=1,
            preferred_confirmed_gaps=0,
            preferred_unknowns=0,
            total_weighted_score=75.0,
            eligibility=EligibilityStatus.REVIEW_REQUIRED,
        )
        assert score.eligibility == EligibilityStatus.REVIEW_REQUIRED

    def test_extra_fields_rejected(self) -> None:
        """CA-01: extra fields are rejected."""
        with pytest.raises(ValidationError):
            AlignmentScore(
                mandatory_weight=2.0,
                preferred_weight=1.0,
                confirmed_matches=0,
                confirmed_gaps=0,
                unknowns=0,
                mandatory_confirmed_matches=0,
                mandatory_confirmed_gaps=0,
                mandatory_unknowns=0,
                preferred_confirmed_matches=0,
                preferred_confirmed_gaps=0,
                preferred_unknowns=0,
                total_weighted_score=0.0,
                eligibility=EligibilityStatus.ELIGIBLE,
                unexpected_field="fail",
            )


class TestJobAssessmentSchema:
    """Test JobAssessment model validation."""

    def test_valid_assessment(self, sample_assessment_data: dict) -> None:
        """A valid assessment JSON loads structure correctly."""
        data = sample_assessment_data
        for qual in data["qualifications"]:
            # CA-07: every assessment has a requirement_id
            assert "requirement_id" in qual
            assert qual["requirement_id"] and len(qual["requirement_id"]) > 0

    def test_all_status_values_valid(self, sample_assessment_data: dict) -> None:
        """Every qualification has a valid status."""
        for qual in sample_assessment_data["qualifications"]:
            assert qual["status"] in ("MET", "NOT_MET", "UNKNOWN")

    def test_eligibility_is_status_string(self, sample_assessment_data: dict) -> None:
        """Eligibility is now a string status, not a boolean."""
        sd = sample_assessment_data["score"]
        assert sd["eligibility"] in ("ELIGIBLE", "INELIGIBLE", "REVIEW_REQUIRED")
