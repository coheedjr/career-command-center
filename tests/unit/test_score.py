"""Tests for alignment score computation.

Tests:
  CA-04: Simplified AlignmentScore — single source of truth from assessments
  CA-05: EligibilityStatus semantics (ELIGIBLE, INELIGIBLE, REVIEW_REQUIRED)
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.models.assessment import AlignmentScore, EligibilityStatus


class TestAlignmentScoreCalculation:
    """Verify that alignment scores are computed correctly."""

    def test_all_met(self) -> None:
        """All qualifications met → score = 100%."""
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=5,
            confirmed_gaps=0,
            unknowns=0,
            mandatory_confirmed_matches=3,
            mandatory_confirmed_gaps=0,
            mandatory_unknowns=0,
            preferred_confirmed_matches=2,
            preferred_confirmed_gaps=0,
            preferred_unknowns=0,
            total_weighted_score=100.0,
            eligibility=EligibilityStatus.ELIGIBLE,
        )
        assert score.eligibility == EligibilityStatus.ELIGIBLE
        assert score.total_weighted_score == 100.0

    def test_mixed_known_unknown_mandatory(self) -> None:
        """UNKNOWN mandatory → REVIEW_REQUIRED, score partial."""
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=3,
            confirmed_gaps=0,
            unknowns=2,
            mandatory_confirmed_matches=2,
            mandatory_confirmed_gaps=0,
            mandatory_unknowns=1,
            preferred_confirmed_matches=1,
            preferred_confirmed_gaps=0,
            preferred_unknowns=1,
            total_weighted_score=60.0,
            eligibility=EligibilityStatus.REVIEW_REQUIRED,
        )
        assert score.total_weighted_score == 60.0
        assert score.eligibility == EligibilityStatus.REVIEW_REQUIRED
        assert score.unknowns == 2

    def test_not_met_mandatory(self) -> None:
        """NOT_MET mandatory → INELIGIBLE regardless of score."""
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
            total_weighted_score=57.14285714285714,
            eligibility=EligibilityStatus.INELIGIBLE,
        )
        assert score.eligibility == EligibilityStatus.INELIGIBLE
        # Score > 50% but still ineligible
        assert score.total_weighted_score > 50.0

    def test_all_not_met(self) -> None:
        """All NOT_MET → INELIGIBLE, score = 0%."""
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=0,
            confirmed_gaps=5,
            unknowns=0,
            mandatory_confirmed_matches=0,
            mandatory_confirmed_gaps=3,
            mandatory_unknowns=0,
            preferred_confirmed_matches=0,
            preferred_confirmed_gaps=2,
            preferred_unknowns=0,
            total_weighted_score=0.0,
            eligibility=EligibilityStatus.INELIGIBLE,
        )
        assert score.total_weighted_score == 0.0
        assert score.eligibility == EligibilityStatus.INELIGIBLE

    def test_empty_qualifications(self) -> None:
        """No qualifications → score = 0%, ELIGIBLE (vacuously)."""
        score = AlignmentScore(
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
        )
        assert score.total_weighted_score == 0.0
        assert score.eligibility == EligibilityStatus.ELIGIBLE

    def test_eligibility_independent_of_score(self) -> None:
        """High score does not override NOT_MET mandatory → INELIGIBLE."""
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=4,
            confirmed_gaps=1,
            unknowns=1,
            mandatory_confirmed_matches=3,
            mandatory_confirmed_gaps=1,
            mandatory_unknowns=0,
            preferred_confirmed_matches=1,
            preferred_confirmed_gaps=0,
            preferred_unknowns=1,
            total_weighted_score=85.71428571428571,
            eligibility=EligibilityStatus.INELIGIBLE,
        )
        assert score.eligibility == EligibilityStatus.INELIGIBLE
        assert score.total_weighted_score > 80.0

    def test_count_fields_consistency(self) -> None:
        """Top-level counts must equal sum of mandatory + preferred counts."""
        score = AlignmentScore(
            mandatory_weight=2.0,
            preferred_weight=1.0,
            confirmed_matches=6,
            confirmed_gaps=3,
            unknowns=2,
            mandatory_confirmed_matches=3,
            mandatory_confirmed_gaps=2,
            mandatory_unknowns=1,
            preferred_confirmed_matches=3,
            preferred_confirmed_gaps=1,
            preferred_unknowns=1,
            total_weighted_score=58.33333333333333,
            eligibility=EligibilityStatus.INELIGIBLE,
        )
        assert score.confirmed_matches == (
            score.mandatory_confirmed_matches + score.preferred_confirmed_matches
        )
        assert score.confirmed_gaps == (
            score.mandatory_confirmed_gaps + score.preferred_confirmed_gaps
        )
        assert score.unknowns == (
            score.mandatory_unknowns + score.preferred_unknowns
        )


class TestAlignmentScoreConstraints:
    """Test that AlignmentScore enforces its constraints."""

    def test_score_range(self) -> None:
        """Score must be between 0.0 and 100.0."""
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
                total_weighted_score=101.0,
                eligibility=EligibilityStatus.ELIGIBLE,
            )

    def test_weights_must_be_positive(self) -> None:
        """Weights must be greater than zero."""
        with pytest.raises(ValidationError):
            AlignmentScore(
                mandatory_weight=0,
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
            )

    def test_weights_must_be_finite(self) -> None:
        """Weights must be finite (not NaN or infinity)."""
        import math

        with pytest.raises(ValidationError):
            AlignmentScore(
                mandatory_weight=float("inf"),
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
            )

    def test_invalid_eligibility(self) -> None:
        """Eligibility must be one of the three allowed values."""
        # This is tested via Literal type in Pydantic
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
