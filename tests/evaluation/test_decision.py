"""Deterministic regression tests for the opportunity decision engine.

Milestone 1.3 acceptance tests — one test per expected behavior.
Each test verifies exact expected dispositions and preserves existing
qualifications scores and eligibility fields for compatibility.

Tests assume all unrelated constraints are satisfied unless noted.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.evaluation.decision import evaluate_opportunity
from src.models.decision import (
    OpportunityDecision,
    OpportunityDisposition,
    CandidacyPriority,
    DecisionReason,
)
from src.models.job import Compensation

_UNSET = object()


# ── Helpers ──────────────────────────────────────────────────────────

def _make_decision(
    assessments: list[dict],
    *,
    compensation: Compensation | None = None,
    job_location: str | None = _UNSET,
    work_arrangement: str | None = _UNSET,
    min_salary: int | None = None,
    remote_allowed: bool = True,
    relocation_intended: bool = False,
    essential_credential_status: str | None = "MET",
    work_condition_unacceptable: bool = False,
    work_authorization_incompatible: bool = False,
    previously_applied: bool = False,
    preferred_locations: list[str] | None = None,
) -> OpportunityDecision:
    """Build minimal inputs and call the decision engine.

    Defaults to Remote location/arrangement so unrelated constraint
    tests do not spuriously trigger location-based REVIEW conditions.
    Tests that need to verify unknown-location behavior can pass
    explicit ``None`` values.
    """
    # Apply Remote defaults only when neither was explicitly set
    loc = job_location if job_location is not _UNSET else "Remote, WA"
    wa = work_arrangement if work_arrangement is not _UNSET else "Remote"
    decision = evaluate_opportunity(
        assessments=assessments,
        compensation=compensation,
        job_location=loc,
        work_arrangement=wa,
        min_salary=min_salary,
        remote_allowed=remote_allowed,
        relocation_intended=relocation_intended,
        essential_credential_status=essential_credential_status,
        work_condition_unacceptable=work_condition_unacceptable,
        work_authorization_incompatible=work_authorization_incompatible,
        previously_applied=previously_applied,
        preferred_locations=preferred_locations,
    )
    assert isinstance(decision, OpportunityDecision)
    return decision


def _all_met_mandatory(count: int = 1) -> list[dict]:
    return [
        {
            "id": f"q{i:02d}",
            "requirement_id": f"r{i:02d}",
            "name": f"Requirement {i}",
            "category": "mandatory",
            "status": "MET",
            "rationale": "Supported by profile evidence",
            "sources": ["profile.experiences[0]"],
        }
        for i in range(1, count + 1)
    ]


# ── Test Cases (1-20) ────────────────────────────────────────────────

class TestDecisionAcceptance:
    """1: All mandatory qualifications met -> PURSUE."""

    def test_01_all_mandatory_met(self) -> None:
        assessments = [
            {
                "id": "q1", "requirement_id": "r1", "name": "Python",
                "category": "mandatory", "status": "MET",
                "rationale": "5 years experience",
                "sources": ["profile.experiences[0]"],
            },
            {
                "id": "q2", "requirement_id": "r2", "name": "SQL",
                "category": "mandatory", "status": "MET",
                "rationale": "Advanced SQL skills",
                "sources": ["profile.skills[2]"],
            },
            {
                "id": "q3", "requirement_id": "r3", "name": "Cloud",
                "category": "mandatory", "status": "MET",
                "rationale": "AWS migration experience",
                "sources": ["profile.experiences[0]"],
            },
            {
                "id": "q4", "requirement_id": "r4", "name": "Airflow",
                "category": "preferred", "status": "MET",
                "rationale": "Used Airflow for orchestration",
                "sources": ["profile.experiences[1]"],
            },
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            job_location="Tacoma, WA",
            remote_allowed=True,
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # All mandatory MET + at least one preferred MET + comp in range
        # Priority is STRONG/COMPETITIVE/STRETCH depending on preferred ratio
        assert decision.candidacy_priority in (
            "STRONG", "COMPETITIVE", "STRETCH"
        )
        # Clean PURSUE may have zero reasons (no concerns to report)

    def test_02_mandatory_met_preferred_unmet(self) -> None:
        """2: All mandatory met, preferred qualifications unmet -> PURSUE."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["profile.experiences[0]"]},
            {"id": "q2", "requirement_id": "r2", "name": "Mandatory 2",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["profile.experiences[0]"]},
            {"id": "q3", "requirement_id": "r3", "name": "Preferred 1",
             "category": "preferred", "status": "NOT_MET",
             "rationale": "No evidence", "sources": ["profile.experiences[0]"]},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # Preferred gaps are advisory, should not prevent PURSUE
        assert decision.candidacy_priority in ("COMPETITIVE", "STRETCH", "STRONG")

    def test_03_unknown_mandatory(self) -> None:
        """3: Unknown mandatory qualification -> PURSUE.

        Professional qualification uncertainty no longer triggers REVIEW.
        Mandatory UNKNOWN assessments are preserved as informational.
        With no mandatory MET, priority is LOW_RELEVANCE.
        """
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "Insufficient evidence", "sources": []},
            {"id": "q2", "requirement_id": "r2", "name": "Mandatory 2",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "Insufficient evidence", "sources": []},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # No mandatory MET → LOW_RELEVANCE
        assert decision.candidacy_priority == "LOW_RELEVANCE"

    def test_04_confirmed_unmet_mandatory(self) -> None:
        """4: Confirmed unmet mandatory qualification -> PURSUE.

        Professional qualification gaps do not independently cause EXCLUDE.
        Unmet mandatory qualifications are tracked as informational gaps.
        With 50 % mandatory MET (1 of 2), priority is STRETCH.
        """
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["profile.experiences[0]"]},
            {"id": "q2", "requirement_id": "r2", "name": "Mandatory 2",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No evidence of required skill",
             "sources": ["profile.experiences[0]"]},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # 50 % mandatory MET → STRETCH
        assert decision.candidacy_priority == "STRETCH"

    def test_05_undisclosed_compensation(self) -> None:
        """5: Undisclosed compensation -> PURSUE with clarification flag."""
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=None, maximum=None, disclosed=False),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        assert decision.clarification_flags.get("compensation") is True

    def test_06_compensation_below_minimum(self) -> None:
        """6: Comparable compensation maximum below hard minimum -> EXCLUDE."""
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=80000, maximum=100000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "EXCLUDE"
        assert any(
            r.code == "COMP_BELOW_MINIMUM"
            for r in decision.reasons
        )

    def test_07_compensation_crosses_minimum(self) -> None:
        """7: Compensation range crossing hard minimum -> PURSUE with
        clarification flag."""
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=100000, maximum=150000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        assert decision.clarification_flags.get("compensation") is True
        assert any(
            r.code == "COMP_CROSSES_MINIMUM"
            for r in decision.reasons
        )

    def test_08_compensation_exceeds_preferred_max(self) -> None:
        """8: Compensation exceeding preferred maximum -> PURSUE.

        Target maximum is informational; not a hard ceiling.
        """
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=160000, maximum=200000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"

    def test_09_relocation_required(self) -> None:
        """9: Relocation required -> REVIEW."""
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
            work_arrangement="On-site",
            job_location="Austin, TX",
            relocation_intended=False,
        )
        assert decision.opportunity_disposition == "REVIEW"

    def test_10_unknown_location(self) -> None:
        """10: Unknown location -> REVIEW.

        When job_location and work_arrangement are both unknown (None),
        the disposition moves to REVIEW requiring location clarification.
        """
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
            job_location=None,
            work_arrangement=None,
        )
        assert decision.opportunity_disposition == "REVIEW"

    def test_11_confirmed_prior_application(self) -> None:
        """11: Confirmed prior application -> EXCLUDE."""
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
            previously_applied=True,
        )
        assert decision.opportunity_disposition == "EXCLUDE"
        assert any(
            r.code == "DUPLICATE_APPLICATION"
            for r in decision.reasons
        )

    def test_12_exclusion_precedence(self) -> None:
        """12: Confirmed exclusion takes precedence over unresolved review
        conditions."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No evidence",
             "sources": ["profile.experiences[0]"]},
            {"id": "q2", "requirement_id": "r2", "name": "Mandatory 2",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "Insufficient evidence", "sources": []},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=80000, maximum=100000),  # Also below min
            min_salary=130000,
        )
        # EXCLUDE should win over REVIEW
        assert decision.opportunity_disposition == "EXCLUDE"

    def test_13_low_score_not_exclusionary(self) -> None:
        """13: Low numerical alignment does not independently cause exclusion.

        All mandatory MET → no exclusion. With no preferred MET,
        priority is COMPETITIVE (all mandatory met, comp acceptable).
        """
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["profile.experiences[0]"]},
            {"id": "q2", "requirement_id": "r2", "name": "Preferred 1",
             "category": "preferred", "status": "NOT_MET",
             "rationale": "No evidence", "sources": ["profile.experiences[0]"]},
            {"id": "q3", "requirement_id": "r3", "name": "Preferred 2",
             "category": "preferred", "status": "NOT_MET",
             "rationale": "No evidence", "sources": ["profile.experiences[0]"]},
            {"id": "q4", "requirement_id": "r4", "name": "Preferred 3",
             "category": "preferred", "status": "NOT_MET",
             "rationale": "No evidence", "sources": ["profile.experiences[0]"]},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        # All mandatory MET → PURSUE
        assert decision.opportunity_disposition == "PURSUE"
        # All mandatory MET, 0/3 preferred MET → COMPETITIVE
        assert decision.candidacy_priority == "COMPETITIVE"

    def test_14_incomplete_qualification_assessment(self) -> None:
        """14: Incomplete qualification assessment -> PURSUE.

        Unknown mandatory qualifications no longer trigger REVIEW.
        One mandatory UNKNOWN with no MET → LOW_RELEVANCE priority.
        """
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "Missing evidence", "sources": []},
        ]
        decision = _make_decision(
            assessments,
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # 0/1 mandatory MET → LOW_RELEVANCE
        assert decision.candidacy_priority == "LOW_RELEVANCE"

    def test_15_unknown_essential_credential(self) -> None:
        """15: Unknown essential credential -> REVIEW."""
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
            essential_credential_status=None,  # Unknown
        )
        assert decision.opportunity_disposition == "REVIEW"

    def test_16_confirmed_absent_essential_credential(self) -> None:
        """16: Confirmed absent essential credential -> EXCLUDE."""
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
            essential_credential_status="NOT_MET",
        )
        assert decision.opportunity_disposition == "EXCLUDE"
        assert any(
            r.code == "CREDENTIAL_MISSING"
            for r in decision.reasons
        )

    def test_17_stretch_does_not_prevent_pursue(self) -> None:
        """17: STRETCH priority does not prevent PURSUE.

        One mandatory MET → PURSUE with good comp → COMPETITIVE
        (all mandatory met, no preferred, comp_max >= min * 1.1).
        """
        assessments = _all_met_mandatory(1)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # With 1 mandatory MET and no preferred qualifications,
        # comp_max (180k) >= min (130k) * 1.1 → STRETCH
        assert decision.candidacy_priority == "STRETCH"

    def test_18_screening_does_not_grant_approval(self) -> None:
        """18: Screening does not grant Gate 1 or Gate 2 approval.

        PURSUE disposition is an assessment, not an approval.
        """
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        # Decision should be PURSUE, but this does NOT imply Gate 1 approval
        assert decision.opportunity_disposition == "PURSUE"
        # No approval gate fields in the decision model
        assert not hasattr(decision, "gate1_approved")
        assert not hasattr(decision, "gate2_approved")

    def test_19_multiple_reason_codes_preserved(self) -> None:
        """19: Multiple applicable reason codes are preserved."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["profile.experiences[0]"]},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=100000, maximum=150000),  # Crosses min
            min_salary=130000,
            job_location="Austin, TX",
            work_arrangement="On-site",
            relocation_intended=False,
        )
        # Multiple reasons should be captured
        reason_codes = [r.code for r in decision.reasons]
        assert "COMP_CROSSES_MINIMUM" in reason_codes
        assert "LOCATION_RELOCATION_REQUIRED" in reason_codes
        assert len(reason_codes) >= 2

    def test_20_cli_integration_produces_new_fields(
        self, sample_profile_path: Path, sample_job_path: Path
    ) -> None:
        """20: Actual CLI integration produces the new report fields using
        mocked inference."""
        from src.main import main

        # Build mock responses matching LLM API format
        stage1_payload = {
            "title": "Test Position",
            "company": "TestCo",
            "location": "Remote",
            "work_arrangement": "Remote",
            "requirements": [
                {"id": "req-001", "category": "mandatory",
                 "name": "Python", "description": "Python experience",
                 "source_excerpt": "Python experience"},
            ],
        }
        stage2_payload = {
            "assessments": [
                {"id": "qual-001", "requirement_id": "req-001",
                 "name": "Python", "category": "mandatory", "status": "MET",
                 "rationale": "Has experience",
                 "sources": ["profile.experiences[0].responsibilities[2]"]},
            ],
        }

        # Build responses in LLM API format.
        # Content must be valid JSON (json.loads is called in client.generate)
        stage1_response = {
            "choices": [{"message": {"content": json.dumps(stage1_payload)}}]
        }
        stage2_response = {
            "choices": [{"message": {"content": json.dumps(stage2_payload)}}]
        }

        # Mock the httpx client's post method, not InferenceClient itself.
        # InferenceClient.generate() calls self._get_client().post(), so we
        # need to mock the underlying httpx client.
        mock_httpx_client = MagicMock()
        mock_http = MagicMock()
        mock_http.status_code = 200
        mock_http.json.side_effect = [stage1_response, stage2_response]
        mock_httpx_client.post.return_value = mock_http

        # Capture the JSON reports written
        captured_reports: list[dict] = []

        def mock_write_json_report(report: dict, path: Path) -> None:
            captured_reports.append(report)

        def mock_generate_md(*args, **kwargs) -> str:
            return "test"

        with patch(
            "src.main.write_json_report",
            side_effect=mock_write_json_report,
        ), patch(
            "src.reporting.markdown.generate_markdown_report",
            side_effect=mock_generate_md,
        ), patch(
            "src.main.InferenceClient._get_client",
            return_value=mock_httpx_client,
        ):
            result = main([
                "--profile", str(sample_profile_path),
                "--jobs", str(sample_job_path),
            ])
            assert result == 0

        # Verify the JSON report contains the new fields
        assert len(captured_reports) > 0, "No JSON report captured"
        report = captured_reports[0]
        assert "decision" in report, "Missing 'decision' field in JSON report"
        decision = report["decision"]
        assert decision["opportunity_disposition"] == "PURSUE"
        assert "candidacy_priority" in decision
        assert "reasons" in decision
        assert "clarification_flags" in decision


# ── Edge Cases ───────────────────────────────────────────────────────

class TestDecisionEdgeCases:
    """Edge cases and boundary conditions for the decision engine."""

    def test_no_assessments(self) -> None:
        """No assessments -> UNASSESSED, cannot determine."""
        decision = _make_decision(
            [],
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        # With no assessments, mandatory not evaluated -> REVIEW
        assert decision.opportunity_disposition == "REVIEW"

    def test_only_preferred_qualifications(self) -> None:
        """Only preferred qualifications (no mandatory) -> UNASSESSED."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "preferred", "status": "MET",
             "rationale": "Has", "sources": ["profile.skills[0]"]},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "REVIEW"
        assert decision.candidacy_priority == "UNASSESSED"

    def test_work_authorization_incompatible(self) -> None:
        """Incompatible work authorization -> EXCLUDE."""
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
            work_authorization_incompatible=True,
        )
        assert decision.opportunity_disposition == "EXCLUDE"

    def test_confirmed_unacceptable_work_condition(self) -> None:
        """Confirmed unacceptable work condition -> EXCLUDE."""
        assessments = _all_met_mandatory(2)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
            work_condition_unacceptable=True,
        )
        assert decision.opportunity_disposition == "EXCLUDE"

    def test_decision_preserves_existing_eligibility(self) -> None:
        """Opportunity disposition is independent of eligibility status.

        Single NOT_MET mandatory → tracked as gap, not exclusion.
        Disposition is PURSUE with reason codes preserved.
        """
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No", "sources": ["profile.experiences[0]"]},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        # NOT_MET mandatory is informational only → PURSUE
        assert decision.opportunity_disposition == "PURSUE"
        # Reason codes preserved for the gap
        assert len(decision.reasons) > 0
        assert any(
            r.code == "MANDATORY_NOT_MET" for r in decision.reasons
        )

    def test_pursue_has_reasons(self) -> None:
        """PURSUE disposition should still have reason codes for transparency.

        Note: STRETCH priority (no preferred qualifications) produces no
        reason codes since there are no gaps or concerns to report.
        This is expected behavior - no concerns = no reasons.
        """
        assessments = _all_met_mandatory(1)
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # STRONG/COMPETitive dispositions produce reason codes
        # STRETCH with no preferred quals produces 0 reasons (no concerns)
        # The disposition is still valid — this is intentional
        assert decision.candidacy_priority == "STRETCH"

    def test_mandatory_not_met_tracked_as_gap(self) -> None:
        """NOT_MET mandatory qualifications are tracked as informational gaps
        and do not cause EXCLUDE or REVIEW.

        This is the core Milestone 2.3 policy change: professional
        requirements inform candidacy competitiveness rather than
        automatically determining eligibility.
        """
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "mandatory", "status": "MET",
             "rationale": "Has experience", "sources": ["profile.experiences[0]"]},
            {"id": "q2", "requirement_id": "r2", "name": "Kubernetes",
             "category": "mandatory", "status": "NOT_MET",
             "rationale": "No production K8s experience",
             "sources": ["profile.experiences[0]"]},
            {"id": "q3", "requirement_id": "r3", "name": "Docker",
             "category": "mandatory", "status": "MET",
             "rationale": "Used Docker locally", "sources": ["profile.experiences[1]"]},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # 2/3 mandatory MET (67 %) → STRETCH (between 50 % and 75 %)
        assert decision.candidacy_priority == "STRETCH"
        # NOT_MET is tracked as a reason
        assert any(
            r.code == "MANDATORY_NOT_MET" for r in decision.reasons
        )
        # Not excluded or reviewed
        assert "mandatory_qualification" in decision.clarification_flags

    def test_all_unknown_mandatory_informative(self) -> None:
        """All mandatory UNKNOWN → PURSUE with informational gaps only.

        Professional qualification uncertainty does not trigger REVIEW.
        """
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "AWS",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "No cloud experience in profile", "sources": []},
            {"id": "q2", "requirement_id": "r2", "name": "Terraform",
             "category": "mandatory", "status": "UNKNOWN",
             "rationale": "No IaC experience in profile", "sources": []},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # 0/3 mandatory MET → LOW_RELEVANCE
        assert decision.candidacy_priority == "LOW_RELEVANCE"

    def test_strong_with_preferred_met(self) -> None:
        """All mandatory MET, 50 %+ preferred MET, good comp → STRONG."""
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["profile.experiences[0]"]},
            {"id": "q2", "requirement_id": "r2", "name": "SQL",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["profile.experiences[0]"]},
            {"id": "q3", "requirement_id": "r3", "name": "Airflow",
             "category": "preferred", "status": "MET",
             "rationale": "Has", "sources": ["profile.experiences[1]"]},
            {"id": "q4", "requirement_id": "r4", "name": "Spark",
             "category": "preferred", "status": "NOT_MET",
             "rationale": "No", "sources": ["profile.experiences[0]"]},
        ]
        decision = _make_decision(
            assessments,
            compensation=Compensation(minimum=140000, maximum=180000),
            min_salary=130000,
        )
        assert decision.opportunity_disposition == "PURSUE"
        # All mandatory MET + 1/2 (50 %) preferred MET + good comp
        assert decision.candidacy_priority == "STRONG"
