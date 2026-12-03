"""Tests for deterministic scoring and eligibility."""

from __future__ import annotations

import pytest

from src.evaluation.score import (
    calculate_alignment_score,
    compute_eligibility,
    compute_compensation_fit,
    compute_location_fit,
)
from src.models.evaluation import MissingInformation


class TestAlignmentScoreCalculation:
    """Tests for confirmed and potential alignment scoring."""

    def test_all_met(self) -> None:
        """All MET → 100% confirmed and potential."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Python",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Has",
                "sources": ["profile.x"],
            },
            {
                "id": "qual-002",
                "requirement_id": "req-002",
                "name": "SQL",
                "category": "preferred",
                "status": "MET",
                "rationale": "Has",
                "sources": ["profile.y"],
            },
        ]
        result = calculate_alignment_score(assessments)
        assert result["confirmed_alignment_score"] == 100.0
        assert result["potential_alignment_score"] == 100.0

    def test_all_met_but_different_weights(self) -> None:
        """Mixed mandatory/preferred all MET → 100%."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Python",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Has",
                "sources": ["profile.x"],
            },
            {
                "id": "qual-002",
                "requirement_id": "req-002",
                "name": "SQL",
                "category": "preferred",
                "status": "MET",
                "rationale": "Has",
                "sources": ["profile.y"],
            },
        ]
        result = calculate_alignment_score(assessments)
        assert result["confirmed_alignment_score"] == 100.0
        assert result["potential_alignment_score"] == 100.0

    def test_mixed_met_not_met_unknown(self) -> None:
        """Mixed statuses produce partial scores with correct denominator."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Python",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Has",
                "sources": ["profile.x"],
            },
            {
                "id": "qual-002",
                "requirement_id": "req-002",
                "name": "SQL",
                "category": "mandatory",
                "status": "NOT_MET",
                "rationale": "No",
                "sources": ["profile.x"],
            },
            {
                "id": "qual-003",
                "requirement_id": "req-003",
                "name": "Spark",
                "category": "preferred",
                "status": "UNKNOWN",
                "rationale": "Unknown",
                "sources": [],
            },
        ]
        result = calculate_alignment_score(assessments)
        score = result["confirmed_alignment_score"]
        potential = result["potential_alignment_score"]
        # Denominator includes NOT_MET: mandatory_MET(2) + mandatory_NOT_MET(2) + preferred_UNKNOWN(1) = 5
        # Confirmed = 100 * mandatory_MET(2) / 5 = 40.0
        # Potential = 100 * (mandatory_MET(2) + preferred_UNKNOWN(1)) / 5 = 60.0
        assert score == 40.0
        assert potential == 60.0
        assert potential >= score

    def test_zero_qualifications(self) -> None:
        """No qualifications → undefined (None) scores."""
        result = calculate_alignment_score([])
        assert result["confirmed_alignment_score"] is None
        assert result["potential_alignment_score"] is None
        assert result["total_qualifications"] == 0

    def test_all_unknown(self) -> None:
        """All UNKNOWN → confirmed=0%, potential=100%."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Python",
                "category": "mandatory",
                "status": "UNKNOWN",
                "rationale": "Unknown",
                "sources": [],
            },
        ]
        result = calculate_alignment_score(assessments)
        assert result["confirmed_alignment_score"] == 0.0
        assert result["potential_alignment_score"] == 100.0

    def test_custom_weights(self) -> None:
        """Custom weights affect scoring correctly."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Python",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Has",
                "sources": ["profile.x"],
            },
            {
                "id": "qual-002",
                "requirement_id": "req-002",
                "name": "SQL",
                "category": "mandatory",
                "status": "NOT_MET",
                "rationale": "No",
                "sources": ["profile.x"],
            },
        ]
        # mandatory MET=1(3) + mandatory NOT_MET=1(3) -> total = 6
        # confirmed = 100 * 3/6 = 50%
        result = calculate_alignment_score(assessments, mandatory_weight=3.0, preferred_weight=1.0)
        assert result["confirmed_alignment_score"] == 50.0

    def test_scores_in_range(self) -> None:
        """Scores are always between 0.0 and 100.0."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Test",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Has",
                "sources": ["profile.x"],
            },
        ]
        for mw in [0.1, 1.0, 2.0, 5.0]:
            for pw in [0.1, 1.0, 2.0, 5.0]:
                result = calculate_alignment_score(assessments, mw, pw)
                assert 0.0 <= result["confirmed_alignment_score"] <= 100.0
                assert 0.0 <= result["potential_alignment_score"] <= 100.0

    def test_potential_gte_confirmed(self) -> None:
        """Potential alignment is always >= confirmed alignment."""
        test_cases = [
            [],
            [
                {"id": "q1", "requirement_id": "r1", "name": "A",
                 "category": "mandatory", "status": "MET",
                 "rationale": "Has", "sources": ["x"]},
            ],
            [
                {"id": "q1", "requirement_id": "r1", "name": "A",
                 "category": "mandatory", "status": "NOT_MET",
                 "rationale": "No", "sources": ["x"]},
            ],
            [
                {"id": "q1", "requirement_id": "r1", "name": "A",
                 "category": "mandatory", "status": "UNKNOWN",
                 "rationale": "Unknown", "sources": []},
            ],
            [
                {"id": "q1", "requirement_id": "r1", "name": "A",
                 "category": "mandatory", "status": "MET",
                 "rationale": "Has", "sources": ["x"]},
                {"id": "q2", "requirement_id": "r2", "name": "B",
                 "category": "preferred", "status": "UNKNOWN",
                 "rationale": "Unknown", "sources": []},
            ],
        ]
        for assessments in test_cases:
            result = calculate_alignment_score(assessments)
            confirmed = result["confirmed_alignment_score"]
            potential = result["potential_alignment_score"]
            # When no qualifications, scores are None (undefined)
            if confirmed is None and potential is None:
                continue
            assert potential >= confirmed, (
                f"potential {potential} "
                f"< confirmed {confirmed}"
            )

    def test_count_fields(self) -> None:
        """Count breakdown is correct."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "A",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["x"]},
            {"id": "q2", "requirement_id": "r2", "name": "B",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No", "sources": ["x"]},
            {"id": "q3", "requirement_id": "r3", "name": "C",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "Unknown", "sources": []},
            {"id": "q4", "requirement_id": "r4", "name": "D",
             "category": "preferred", "status": "MET",
             "rationale": "Has", "sources": ["y"]},
        ]
        result = calculate_alignment_score(assessments)
        counts = result["counts"]
        assert counts["MET"] == 2
        assert counts["NOT_MET"] == 1
        assert counts["UNKNOWN"] == 1
        assert counts["mandatory_MET"] == 1
        assert counts["mandatory_NOT_MET"] == 1
        assert counts["mandatory_UNKNOWN"] == 1
        assert counts["preferred_MET"] == 1


class TestScoringRegression:
    """Regression tests for the authoritative scoring formula.

    Confirmed alignment = 100 × weighted MET / weighted total qualifications
    Potential alignment = 100 × (weighted MET + weighted UNKNOWN) / weighted total qualifications

    The denominator includes MET, NOT_MET, and UNKNOWN qualifications.
    Mandatory weight defaults to 2.0, preferred to 1.0.
    """

    def test_5_met_5_not_met_equal_weights(self) -> None:
        """5 equally weighted MET and 5 NOT_MET → 50% confirmed."""
        assessments = [
            {"id": f"q{i:02d}", "requirement_id": f"r{i:02d}", "name": f"Req {i}",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["x"]}
            for i in range(1, 6)
        ] + [
            {"id": f"q{i:02d}", "requirement_id": f"r{i:02d}", "name": f"Req {i}",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No", "sources": ["x"]}
            for i in range(6, 11)
        ]
        # weighted_total = 5*2 + 5*2 = 20, weighted_confirmed = 5*2 = 10
        # score = 100 * 10/20 = 50%
        result = calculate_alignment_score(assessments)
        assert result["confirmed_alignment_score"] == 50.0

    def test_1_met_9_not_met(self) -> None:
        """1 MET and 9 NOT_MET → 10% confirmed."""
        assessments = [
            {"id": "q01", "requirement_id": "r01", "name": "Req 1",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["x"]},
        ] + [
            {"id": f"q{i:02d}", "requirement_id": f"r{i:02d}", "name": f"Req {i}",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No", "sources": ["x"]}
            for i in range(2, 11)
        ]
        # weighted_total = 1*2 + 9*2 = 20, weighted_confirmed = 1*2 = 2
        # score = 100 * 2/20 = 10%
        result = calculate_alignment_score(assessments)
        assert result["confirmed_alignment_score"] == 10.0

    def test_5_met_3_not_met_2_unknown(self) -> None:
        """5 MET, 3 NOT_MET, 2 UNKNOWN → 50% confirmed, 70% potential."""
        assessments = [
            {"id": f"q{i:02d}", "requirement_id": f"r{i:02d}", "name": f"Req {i}",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["x"]}
            for i in range(1, 6)
        ] + [
            {"id": f"q{i:02d}", "requirement_id": f"r{i:02d}", "name": f"Req {i}",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No", "sources": ["x"]}
            for i in range(6, 9)
        ] + [
            {"id": f"q{i:02d}", "requirement_id": f"r{i:02d}", "name": f"Req {i}",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "Unknown", "sources": []}
            for i in range(9, 11)
        ]
        # weighted_total = 5*2 + 3*2 + 2*2 = 20
        # weighted_confirmed = 5*2 = 10 → 100*10/20 = 50%
        # weighted_unknowns = 2*2 = 4 → 100*(10+4)/20 = 70%
        result = calculate_alignment_score(assessments)
        assert result["confirmed_alignment_score"] == 50.0
        assert result["potential_alignment_score"] == 70.0

    def test_mandatory_mixed_weights(self) -> None:
        """3 mandatory MET, 1 preferred MET, 1 preferred NOT_MET, 1 preferred UNKNOWN.

        Default weights: mandatory=2.0, preferred=1.0
        weighted_total = 3*2 + 1*1 + 1*1 + 1*1 = 10
        Wait — let me recalculate:
        3 mandatory MET + 1 preferred MET + 1 preferred NOT_MET + 1 preferred UNKNOWN
        = 6 qualifications total.
        weighted_total = 3*2 + 1*1 + 1*1 + 1*1 = 6+1+1+1 = 9
        weighted_confirmed = 3*2 + 1*1 = 7 → 100*7/9 = 77.7778%
        weighted_unknowns = 1*1 = 1 → potential = 100*(7+1)/9 = 88.8889%
        """
        assessments = [
            {"id": "q01", "requirement_id": "r01", "name": "M1",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["x"]},
            {"id": "q02", "requirement_id": "r02", "name": "M2",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["x"]},
            {"id": "q03", "requirement_id": "r03", "name": "M3",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["x"]},
            {"id": "q04", "requirement_id": "r04", "name": "P1",
             "category": "preferred", "status": "MET",
             "rationale": "Has", "sources": ["y"]},
            {"id": "q05", "requirement_id": "r05", "name": "P2",
             "category": "preferred", "status": "NOT_MET",
             "rationale": "No", "sources": ["y"]},
            {"id": "q06", "requirement_id": "r06", "name": "P3",
             "category": "preferred", "status": "UNKNOWN",
             "rationale": "Unknown", "sources": []},
        ]
        result = calculate_alignment_score(assessments)
        # weighted_total = 3*2 + 1*1 + 1*1 + 1*1 = 9
        # confirmed = 100 * 7/9 = 77.7778 → rounds to 77.78
        # potential = 100 * 8/9 = 88.8889 → rounds to 88.89
        assert abs(result["confirmed_alignment_score"] - 77.78) < 0.01
        assert abs(result["potential_alignment_score"] - 88.89) < 0.01

    def test_all_not_met(self) -> None:
        """All NOT_MET → 0% confirmed and potential."""
        assessments = [
            {"id": f"q{i:02d}", "requirement_id": f"r{i:02d}", "name": f"Req {i}",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No", "sources": ["x"]}
            for i in range(1, 6)
        ]
        result = calculate_alignment_score(assessments)
        # weighted_total = 5*2 = 10, weighted_confirmed = 0
        assert result["confirmed_alignment_score"] == 0.0
        assert result["potential_alignment_score"] == 0.0

    def test_all_unknown(self) -> None:
        """All UNKNOWN → 0% confirmed, 100% potential."""
        assessments = [
            {"id": f"q{i:02d}", "requirement_id": f"r{i:02d}", "name": f"Req {i}",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "Unknown", "sources": []}
            for i in range(1, 6)
        ]
        result = calculate_alignment_score(assessments)
        # weighted_total = 5*2 = 10, weighted_confirmed = 0, weighted_unknowns = 10
        assert result["confirmed_alignment_score"] == 0.0
        assert result["potential_alignment_score"] == 100.0


class TestEligibility:
    """Tests for eligibility determination."""

    def test_all_met_eligible(self) -> None:
        """All mandatory MET → ELIGIBLE."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["x"]},
        ]
        status, reasons = compute_eligibility(assessments)
        assert status == "ELIGIBLE"

    def test_not_met_mandatory_ineligible(self) -> None:
        """NOT_MET mandatory → INELIGIBLE."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No", "sources": ["x"]},
        ]
        status, reasons = compute_eligibility(assessments)
        assert status == "INELIGIBLE"
        assert len(reasons) > 0

    def test_unknown_mandatory_review_required(self) -> None:
        """UNKNOWN mandatory → REVIEW_REQUIRED."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "Unknown", "sources": []},
        ]
        status, reasons = compute_eligibility(assessments)
        assert status == "REVIEW_REQUIRED"

    def test_no_mandatory_questions_review_required(self) -> None:
        """No mandatory questions → REVIEW_REQUIRED (not auto-ELIGIBLE)."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "preferred", "status": "MET",
             "rationale": "Has", "sources": ["x"]},
        ]
        status, reasons = compute_eligibility(assessments)
        assert status == "REVIEW_REQUIRED"

    def test_mixed_mandatory(self) -> None:
        """Mixed mandatory statuses → INELIGIBLE (NOT_MET wins)."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["x"]},
            {"id": "q2", "requirement_id": "r2", "name": "SQL",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "Unknown", "sources": []},
            {"id": "q3", "requirement_id": "r3", "name": "Spark",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No", "sources": ["x"]},
        ]
        status, reasons = compute_eligibility(assessments)
        assert status == "INELIGIBLE"

    def test_only_preferred_met_eligible(self) -> None:
        """Only preferred MET → REVIEW_REQUIRED (no mandatory info)."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "preferred", "status": "MET",
             "rationale": "Has", "sources": ["x"]},
        ]
        status, reasons = compute_eligibility(assessments)
        assert status == "REVIEW_REQUIRED"


class TestCompensationFit:
    """Tests for compensation fit determination."""

    def test_no_job_compensation(self) -> None:
        """No job compensation → UNKNOWN."""
        from src.models.profile import JobPreference
        fit, details = compute_compensation_fit(None, JobPreference())
        assert fit == "UNKNOWN"
        assert any("not disclosed" in d.lower() for d in details)

    def test_no_candidate_minimum(self) -> None:
        """No candidate minimum → UNKNOWN."""
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        fit, details = compute_compensation_fit(
            Compensation(minimum=100000, maximum=150000),
            JobPreference(),
        )
        assert fit == "UNKNOWN"

    def test_compensation_meets_minimum(self) -> None:
        """Job minimum meets candidate minimum → MATCH."""
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        fit, details = compute_compensation_fit(
            Compensation(minimum=140000, maximum=170000),
            JobPreference(min_salary=130000),
        )
        assert fit == "MATCH"

    def test_compensation_below_minimum(self) -> None:
        """Job maximum below candidate minimum → MISMATCH."""
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        fit, details = compute_compensation_fit(
            Compensation(minimum=80000, maximum=100000),
            JobPreference(min_salary=130000),
        )
        assert fit == "MISMATCH"

    def test_compensation_partial_overlap(self) -> None:
        """Partial overlap → PARTIAL_MATCH."""
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        fit, details = compute_compensation_fit(
            Compensation(minimum=120000, maximum=135000),
            JobPreference(min_salary=130000, target_max_salary=180000),
        )
        assert fit == "PARTIAL_MATCH"

    def test_hourly_compensation(self) -> None:
        """Hourly compensation normalized to yearly."""
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        # $75/hour × 2080 hours = $156,000/year
        fit, details = compute_compensation_fit(
            Compensation(minimum=75, maximum=100, pay_period="hourly"),
            JobPreference(min_salary=130000),
        )
        assert fit == "MATCH"

    def test_entire_range_above_minimum(self) -> None:
        """Entire job range above minimum → MATCH (CA-16).

        Job $140k-$170k vs candidate min $130k:
        The entire range is acceptable; do not call this partial overlap.
        """
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        fit, details = compute_compensation_fit(
            Compensation(minimum=140000, maximum=170000),
            JobPreference(min_salary=130000, target_max_salary=180000),
        )
        assert fit == "MATCH"
        # Verify details mention the range is entirely acceptable
        assert any("entire" in d.lower() for d in details)

    def test_range_crosses_minimum(self) -> None:
        """Range that crosses the minimum → PARTIAL_MATCH (CA-16)."""
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        fit, details = compute_compensation_fit(
            Compensation(minimum=100000, maximum=150000),
            JobPreference(min_salary=130000),
        )
        assert fit == "PARTIAL_MATCH"

    def test_no_target_max_used_as_ceiling(self) -> None:
        """target_max_salary is not treated as a hard ceiling (CA-16)."""
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        # Job $140k-$170k, candidate min $130k, target_max $145k
        # The range above minimum is still acceptable even if max > target
        fit, details = compute_compensation_fit(
            Compensation(minimum=140000, maximum=200000),
            JobPreference(min_salary=130000, target_max_salary=145000),
        )
        assert fit == "MATCH"

    def test_target_min_salary_not_used_for_minimum_check(self) -> None:
        """target_min_salary is informational; min_salary drives fit check (WP-D)."""
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        # Job $135k-$170k, min $130k, target_min $140k
        # Comparison uses min_salary (130k), job min (135k) >= 130k → MATCH
        fit, details = compute_compensation_fit(
            Compensation(minimum=135000, maximum=170000),
            JobPreference(min_salary=130000, target_min_salary=140000),
        )
        assert fit == "MATCH"

    def test_job_max_exactly_at_candidate_min(self) -> None:
        """Job maximum exactly equals candidate minimum → PARTIAL_MATCH."""
        from src.models.job import Compensation
        from src.models.profile import JobPreference
        fit, details = compute_compensation_fit(
            Compensation(minimum=100000, maximum=130000),
            JobPreference(min_salary=130000),
        )
        assert fit == "PARTIAL_MATCH"


class TestLocationFit:
    """Tests for location fit determination."""

    def test_remote_candidate_accepts(self) -> None:
        """Remote job and candidate accepts remote → MATCH."""
        from src.models.profile import JobPreference
        fit, details = compute_location_fit(
            "Remote", "Remote", JobPreference(remote_allowed=True)
        )
        assert fit == "MATCH"

    def test_remote_candidate_rejects(self) -> None:
        """Remote job and candidate rejects remote → MISMATCH."""
        from src.models.profile import JobPreference
        fit, details = compute_location_fit(
            "Remote", "Remote", JobPreference(remote_allowed=False)
        )
        assert fit == "MISMATCH"

    def test_no_location_specified(self) -> None:
        """No location or work arrangement → UNKNOWN."""
        from src.models.profile import JobPreference
        fit, details = compute_location_fit(None, None, JobPreference())
        assert fit == "UNKNOWN"

    def test_location_matches_preference(self) -> None:
        """Job location matches candidate preference → MATCH."""
        from src.models.profile import JobPreference
        fit, details = compute_location_fit(
            "San Francisco, CA", "On-site",
            JobPreference(preferred_locations=["San Francisco, CA"])
        )
        assert fit == "MATCH"

    def test_location_no_match(self) -> None:
        """Job location doesn't match preference → PARTIAL_MATCH."""
        from src.models.profile import JobPreference
        fit, details = compute_location_fit(
            "New York, NY", "On-site",
            JobPreference(preferred_locations=["San Francisco, CA"])
        )
        assert fit == "PARTIAL_MATCH"
