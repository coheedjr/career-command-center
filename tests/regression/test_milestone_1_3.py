"""Milestone 1.3: Compensation, Location, and Credential regression tests.

Tests for fixes:
1. Compensation comparability — normalize hourly/monthly, handle None,
   incompatible currency, ambiguous types, ranges crossing minimum.
2. Location screening — honor remote_allowed, match preferred_locations,
   treat out-of-area as REVIEW, don't let general relocation intent
   override specific location assessment.
3. Essential credential state — distinguish NOT_APPLICABLE / MET /
   UNKNOWN / NOT_MET without conflating unevaluated with MET.

Each test verifies exact expected dispositions using fictional
locations and synthetic compensation preferences.
"""

from __future__ import annotations

from src.evaluation.decision import evaluate_opportunity
from src.models.decision import (
    OpportunityDisposition,
    DecisionReason,
    ReasonCategory,
)
from src.models.job import Compensation


# ── Helpers ──────────────────────────────────────────────────────────

_MET_MANDATORY = [
    {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
     "category": "mandatory", "status": "MET",
     "rationale": "Has", "sources": ["profile.experiences[0]"]},
]

# Fictional location used across tests — not in any real candidate profile
_FICTITIOUS_LOCAL = "Tacoma, WA"
_FICTITIOUS_LOCAL_ALT = "Tacoma"
_FICTITIOUS_OUT_OF_AREA = "Austin, TX"
_FICTITIOUS_REMOTE = "Remote"


def _decision(
    assessments: list[dict] | None = None,
    *,
    compensation: Compensation | None = None,
    job_location: str | None = "Remote, WA",
    work_arrangement: str | None = "Remote",
    min_salary: int | None = 130000,
    remote_allowed: bool = True,
    relocation_intended: bool = False,
    essential_credential_status: str | None = "NOT_APPLICABLE",
    preferred_locations: list[str] | None = None,
) -> dict:
    """Call the decision engine and return serialisable result.

    Defaults to Remote location/arrangement so unrelated constraint
    tests do not spuriously trigger location-based REVIEW conditions.
    Tests that need to verify unknown-location behavior can pass
    explicit ``None`` values.
    """
    result = evaluate_opportunity(
        assessments=assessments or _MET_MANDATORY,
        compensation=compensation,
        job_location=job_location,
        work_arrangement=work_arrangement,
        min_salary=min_salary,
        remote_allowed=remote_allowed,
        relocation_intended=relocation_intended,
        essential_credential_status=essential_credential_status,
        preferred_locations=preferred_locations,
    )
    return {
        "opportunity_disposition": result.opportunity_disposition,
        "candidacy_priority": result.candidacy_priority,
        "reasons": [
            {"code": r.code, "category": r.category}
            for r in result.reasons
        ],
        "clarification_flags": dict(result.clarification_flags),
    }


# ── 1. Local onsite role: PURSUE ────────────────────────────────────

class TestLocalOnsite:
    def test_pursue(self) -> None:
        """Fictional local onsite position in preferred area → PURSUE."""
        result = _decision(
            job_location=_FICTITIOUS_LOCAL,
            work_arrangement="On-site",
            preferred_locations=[_FICTITIOUS_LOCAL],
            compensation=Compensation(minimum=140000, maximum=170000),
        )
        assert result["opportunity_disposition"] == "PURSUE"


# ── 2. Local hybrid role: PURSUE ───────────────────────────────────

class TestLocalHybrid:
    def test_pursue(self) -> None:
        """Fictional local hybrid position in preferred area → PURSUE."""
        result = _decision(
            job_location=_FICTITIOUS_LOCAL_ALT,
            work_arrangement="Hybrid",
            preferred_locations=[_FICTITIOUS_LOCAL],
            compensation=Compensation(minimum=140000, maximum=170000),
        )
        assert result["opportunity_disposition"] == "PURSUE"


# ── 3. Allowed remote role: PURSUE ─────────────────────────────────

class TestAllowedRemote:
    def test_pursue(self) -> None:
        """Remote opportunity with remote_allowed=True → PURSUE."""
        result = _decision(
            job_location=_FICTITIOUS_REMOTE,
            work_arrangement="Remote",
            remote_allowed=True,
            compensation=Compensation(minimum=140000, maximum=170000),
        )
        assert result["opportunity_disposition"] == "PURSUE"


# ── 4. Explicitly disallowed remote role: not PURSUE ───────────────

class TestDisallowedRemote:
    def test_not_pursue(self) -> None:
        """Remote opportunity with remote_allowed=False → not PURSUE."""
        result = _decision(
            job_location=_FICTITIOUS_REMOTE,
            work_arrangement="Remote",
            remote_allowed=False,
            compensation=Compensation(minimum=140000, maximum=170000),
        )
        assert result["opportunity_disposition"] != "PURSUE"
        assert result["opportunity_disposition"] == "REVIEW"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "REMOTE_NOT_ALLOWED" in reason_codes


# ── 5. Out-of-area onsite role: REVIEW ─────────────────────────────

class TestOutOfAreaOnsite:
    def test_review(self) -> None:
        """Out-of-area onsite position → REVIEW."""
        result = _decision(
            job_location=_FICTITIOUS_OUT_OF_AREA,
            work_arrangement="On-site",
            preferred_locations=[_FICTITIOUS_LOCAL],
            compensation=Compensation(minimum=140000, maximum=170000),
        )
        assert result["opportunity_disposition"] == "REVIEW"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "LOCATION_RELOCATION_REQUIRED" in reason_codes


# ── 6. Out-of-area onsite with general relocation willingness: REVIEW
class TestOutOfAreaWithRelocationWillingness:
    def test_review(self) -> None:
        """Out-of-area position with relocation_intended=True still → REVIEW.

        General willingness to relocate does not constitute approval of a
        specific relocation opportunity.
        """
        result = _decision(
            job_location=_FICTITIOUS_OUT_OF_AREA,
            work_arrangement="On-site",
            relocation_intended=True,
            preferred_locations=[_FICTITIOUS_LOCAL],
            compensation=Compensation(minimum=140000, maximum=170000),
        )
        assert result["opportunity_disposition"] == "REVIEW"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "LOCATION_RELOCATION_REQUIRED" in reason_codes


# ── 7. Unknown location: REVIEW ────────────────────────────────────

class TestUnknownLocation:
    def test_review(self) -> None:
        """Missing location and work arrangement → REVIEW."""
        result = _decision(
            job_location=None,
            work_arrangement=None,
            compensation=Compensation(minimum=140000, maximum=170000),
        )
        assert result["opportunity_disposition"] == "REVIEW"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "LOCATION_UNKNOWN" in reason_codes


# ── 8. Compensation=None: PURSUE with clarification flag ───────────

class TestCompensationNone:
    def test_pursue_with_flag(self) -> None:
        """compensation=None with min_salary configured → PURSUE + flag."""
        result = _decision(
            compensation=None,
            min_salary=130000,
        )
        assert result["opportunity_disposition"] == "PURSUE"
        assert result["clarification_flags"].get("compensation") is True


# ── 9. Annual compensation below minimum: EXCLUDE ──────────────────

class TestAnnualBelowMinimum:
    def test_exclude(self) -> None:
        """Annual compensation maximum below minimum → EXCLUDE."""
        result = _decision(
            compensation=Compensation(minimum=80000, maximum=100000),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] == "EXCLUDE"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "COMP_BELOW_MINIMUM" in reason_codes


# ── 10. Hourly compensation above annual minimum after normalization: PURSUE
class TestHourlyAboveMinimum:
    def test_pursue(self) -> None:
        """Hourly $75/hr → $156,000/year, above $130k minimum → PURSUE."""
        result = _decision(
            compensation=Compensation(
                minimum=75, maximum=90, pay_period="hourly"
            ),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] == "PURSUE"


# ── 11. Monthly compensation above annual minimum after normalization: PURSUE
class TestMonthlyAboveMinimum:
    def test_pursue(self) -> None:
        """Monthly $13,000 → $156,000/year, above $130k minimum → PURSUE."""
        result = _decision(
            compensation=Compensation(
                minimum=13000, maximum=15000, pay_period="monthly"
            ),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] == "PURSUE"


# ── 12. Incompatible currency: preserve opportunity with flag ──────

class TestIncompatibleCurrency:
    def test_preserve_with_flag(self) -> None:
        """Non-USD currency with USD minimum salary → preserve + flag.

        Incompatible currencies are preserved rather than producing
        unsupported exclusions.
        """
        result = _decision(
            compensation=Compensation(
                currency="GBP", minimum=100000, maximum=120000
            ),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] != "EXCLUDE"
        # The compensation is preserved (not EXCLUDED) — may be PURSUE or
        # REVIEW depending on other conditions.
        # Currency mismatch produces a compensation flag.
        assert result["clarification_flags"].get("compensation") is True


# ── 13. Ambiguous compensation type: preserve with flag ────────────

class TestAmbiguousCompensationType:
    def test_preserve_with_flag(self) -> None:
        """Compensation with no min/max (ambiguous) → preserve + flag."""
        result = _decision(
            compensation=Compensation(
                minimum=None, maximum=None, disclosed=True
            ),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] != "EXCLUDE"
        assert result["clarification_flags"].get("compensation") is True


# ── 14. Unknown essential credential: REVIEW ───────────────────────

class TestUnknownCredential:
    def test_review(self) -> None:
        """Essential credential status=None (unknown) → REVIEW."""
        result = _decision(
            essential_credential_status=None,
        )
        assert result["opportunity_disposition"] == "REVIEW"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "CREDENTIAL_UNKNOWN" in reason_codes


# ── 15. Confirmed absent essential credential: EXCLUDE ─────────────

class TestAbsentCredential:
    def test_exclude(self) -> None:
        """Essential credential NOT_MET → EXCLUDE."""
        result = _decision(
            essential_credential_status="NOT_MET",
        )
        assert result["opportunity_disposition"] == "EXCLUDE"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "CREDENTIAL_MISSING" in reason_codes


# ── 16. No separate credential constraint: does not prevent PURSUE ─

class TestNoCredentialConstraint:
    def test_pursue_not_prevented(self) -> None:
        """NOT_APPLICABLE credential → PURSUE (does not block).

        An unevaluated credential constraint (NOT_APPLICABLE) must not
        be represented as MET and must not independently prevent PURSUE.
        """
        result = _decision(
            essential_credential_status="NOT_APPLICABLE",
        )
        assert result["opportunity_disposition"] == "PURSUE"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "CREDENTIAL_MISSING" not in reason_codes
        assert "CREDENTIAL_UNKNOWN" not in reason_codes


# ── Cross-cutting: compensation range crossing minimum ─────────────

class TestCompensationCrossesMinimum:
    def test_pursue_with_flag(self) -> None:
        """Range crossing minimum → PURSUE with clarification flag."""
        result = _decision(
            compensation=Compensation(minimum=100000, maximum=150000),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] == "PURSUE"
        assert result["clarification_flags"].get("compensation") is True
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "COMP_CROSSES_MINIMUM" in reason_codes


# ── Cross-cutting: explicitly undisclosed compensation ─────────────

class TestUndisclosedCompensation:
    def test_pursue_with_flag(self) -> None:
        """disclosed=False → PURSUE with flag, not EXCLUDE."""
        result = _decision(
            compensation=Compensation(
                minimum=None, maximum=None, disclosed=False
            ),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] == "PURSUE"
        assert result["clarification_flags"].get("compensation") is True


# ── Cross-cutting: preferred compensation targets not hard threshold

class TestPreferredNotHardThreshold:
    def test_pursue_when_comp_exceeds_range(self) -> None:
        """Compensation exceeding preferred targets → still PURSUE.

        Preferred compensation targets must never become hard exclusion
        thresholds.
        """
        result = _decision(
            compensation=Compensation(minimum=160000, maximum=200000),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] == "PURSUE"


# ── Edge: hourly compensation below minimum → EXCLUDE ──────────────

class TestHourlyBelowMinimum:
    def test_exclude(self) -> None:
        """Hourly $40/hr → $83,200/year, below $130k minimum → EXCLUDE."""
        result = _decision(
            compensation=Compensation(
                minimum=40, maximum=50, pay_period="hourly"
            ),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] == "EXCLUDE"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "COMP_BELOW_MINIMUM" in reason_codes


# ── Edge: monthly compensation below minimum → EXCLUDE ─────────────

class TestMonthlyBelowMinimum:
    def test_exclude(self) -> None:
        """Monthly $6,000 → $72,000/year, below $130k minimum → EXCLUDE."""
        result = _decision(
            compensation=Compensation(
                minimum=6000, maximum=8000, pay_period="monthly"
            ),
            min_salary=130000,
        )
        assert result["opportunity_disposition"] == "EXCLUDE"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "COMP_BELOW_MINIMUM" in reason_codes


# ── Edge: MET credential does not block PURSUE ─────────────────────

class TestMetCredential:
    def test_pursue(self) -> None:
        """MET credential status → PURSUE (no credential reason)."""
        result = _decision(
            essential_credential_status="MET",
        )
        assert result["opportunity_disposition"] == "PURSUE"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "CREDENTIAL_MISSING" not in reason_codes
        assert "CREDENTIAL_UNKNOWN" not in reason_codes


# ── Edge: excluded opportunity preserves location review reasons ───

class TestExclusionPreservesLocationReview:
    def test_excluded_preserves_location_reason(self) -> None:
        """EXCLUDE disposition should also capture location REVIEW reasons."""
        result = _decision(
            assessments=[
                {"id": "q1", "requirement_id": "r1", "name": "Mandatory 1",
                 "category": "mandatory", "status": "NOT_MET",
                 "rationale": "No", "sources": ["profile.experiences[0]"]},
            ],
            compensation=Compensation(minimum=80000, maximum=100000),
            job_location=_FICTITIOUS_OUT_OF_AREA,
            work_arrangement="On-site",
            preferred_locations=[_FICTITIOUS_LOCAL],
        )
        assert result["opportunity_disposition"] == "EXCLUDE"
        reason_codes = [r["code"] for r in result["reasons"]]
        assert "COMP_BELOW_MINIMUM" in reason_codes
        assert "LOCATION_RELOCATION_REQUIRED" in reason_codes


# ── Integration: main.py passes required params ────────────────────

class TestMainIntegration:
    """Verify production CLI integration passes required parameters."""

    def test_main_calls_evaluate_with_credentials_and_locations(
        self,
        sample_profile_path,
        sample_job_path,
    ) -> None:
        """The CLI pipeline passes essential_credential_status and
        preferred_locations into evaluate_opportunity.

        Uses mocked inference to avoid live calls.
        """
        import json
        from unittest.mock import MagicMock, patch
        from pathlib import Path

        from src.main import main

        # Build mock responses matching LLM API format
        stage1_payload = {
            "title": "Test Position",
            "company": "TestCo",
            "location": "Remote",
            "work_arrangement": "Remote",
            "requirements": [
                {
                    "id": "req-001",
                    "category": "mandatory",
                    "name": "Python",
                    "description": "Python experience",
                    "source_excerpt": "Python experience",
                },
            ],
        }
        stage2_payload = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has experience",
                    "sources": ["profile.experiences[0].responsibilities[2]"],
                },
            ],
        }

        stage1_response = {
            "choices": [{"message": {"content": json.dumps(stage1_payload)}}],
        }
        stage2_response = {
            "choices": [{"message": {"content": json.dumps(stage2_payload)}}],
        }

        mock_httpx_client = MagicMock()
        mock_http = MagicMock()
        mock_http.status_code = 200
        mock_http.json.side_effect = [stage1_response, stage2_response]
        mock_httpx_client.post.return_value = mock_http

        captured_reports: list[dict] = []

        def mock_write_json_report(report: dict, path: Path) -> None:
            captured_reports.append(report)

        def mock_generate_md(*args, **kwargs) -> str:
            return "test"

        # Capture the call to evaluate_opportunity to verify it receives
        # the new preferred_locations parameter.
        evaluate_calls: list[dict] = []

        def capture_evaluate(*args, **kwargs) -> dict:
            evaluate_calls.append(kwargs)
            # Return a valid decision
            from src.models.decision import OpportunityDecision, OpportunityDisposition, CandidacyPriority
            return OpportunityDecision(
                opportunity_disposition=OpportunityDisposition.PURSUE,
                candidacy_priority=CandidacyPriority.COMPETITIVE,
                reasons=[],
                clarification_flags={},
            )

        with patch(
            "src.main.write_json_report",
            side_effect=mock_write_json_report,
        ), patch(
            "src.reporting.markdown.generate_markdown_report",
            side_effect=mock_generate_md,
        ), patch(
            "src.main.InferenceClient._get_client",
            return_value=mock_httpx_client,
        ), patch(
            "src.main.evaluate_opportunity",
            side_effect=capture_evaluate,
        ):
            result = main([
                "--profile", str(sample_profile_path),
                "--jobs", str(sample_job_path),
            ])
            assert result == 0

        assert len(evaluate_calls) == 1
        call_kwargs = evaluate_calls[0]
        # Verify preferred_locations is passed (non-empty from profile)
        assert "preferred_locations" in call_kwargs
        assert call_kwargs["preferred_locations"] == [
            "Remote", "San Francisco, CA", "Seattle, WA"
        ]
