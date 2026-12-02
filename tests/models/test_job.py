"""Tests for job schema and assessment fixtures.

Tests:
  CA-06: Structured Compensation model
  CA-07: requirement_id references, source excerpts, validation contracts
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.models.job import Compensation, JobDescription, JobRequirement
from src.models.assessment import QualificationAssessment, JobAssessment


class TestJobRequirementSchema:
    """Test JobRequirement model validation."""

    def test_valid_requirement(self) -> None:
        req = JobRequirement(
            id="req-001",
            category="mandatory",
            name="Python experience",
            description="5+ years Python",
        )
        assert req.id == "req-001"

    def test_requirement_with_source_excerpt(self) -> None:
        """CA-07: source excerpt is optional but valid."""
        req = JobRequirement(
            id="req-001",
            category="mandatory",
            name="Python experience",
            description="5+ years Python",
            source_excerpt="5+ years of Python programming experience",
        )
        assert req.source_excerpt == "5+ years of Python programming experience"

    def test_invalid_category_raises(self) -> None:
        with pytest.raises(ValidationError):
            JobRequirement(
                id="req-001",
                category="required",
                name="Python",
                description="5+ years",
            )

    def test_empty_id_raises(self) -> None:
        with pytest.raises(ValidationError):
            JobRequirement(
                id="",
                category="mandatory",
                name="Python",
                description="5+ years",
            )

    def test_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            JobRequirement(
                id="req-001",
                category="mandatory",
                name="Python",
                description="5+ years",
                extra="fail",
            )


class TestCompensationSchema:
    """CA-06: Structured Compensation model."""

    def test_valid_compensation(self) -> None:
        comp = Compensation(
            currency="USD",
            pay_period="yearly",
            minimum=100000,
            maximum=150000,
        )
        assert comp.minimum == 100000
        assert comp.maximum == 150000

    def test_compensation_no_maximum(self) -> None:
        """Maximum can be None (unknown)."""
        comp = Compensation(
            currency="USD",
            minimum=100000,
            maximum=None,
        )
        assert comp.maximum is None

    def test_compensation_minimum_only(self) -> None:
        comp = Compensation(
            minimum=120000,
        )
        assert comp.minimum == 120000
        assert comp.pay_period == "yearly"

    def test_max_below_min_raises(self) -> None:
        """Maximum cannot be below minimum."""
        with pytest.raises(ValidationError):
            Compensation(
                minimum=150000,
                maximum=100000,
            )

    def test_hourly_pay_period(self) -> None:
        comp = Compensation(
            currency="USD",
            pay_period="hourly",
            minimum=50,
            maximum=80,
        )
        assert comp.pay_period == "hourly"

    def test_default_currency(self) -> None:
        comp = Compensation()
        assert comp.currency == "USD"

    def test_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Compensation(
                minimum=100000,
                extra="fail",
            )


class TestJobDescriptionSchema:
    """Test JobDescription model."""

    def test_valid_job(self) -> None:
        jd = JobDescription(
            source_file="jobs/test.md",
            title="Engineer",
            company="Co",
            requirements=[
                JobRequirement(
                    id="req-001",
                    category="mandatory",
                    name="Python",
                    description="5+ years",
                )
            ],
        )
        assert jd.title == "Engineer"

    def test_job_with_compensation(self) -> None:
        jd = JobDescription(
            source_file="jobs/test.md",
            title="Engineer",
            company="Co",
            compensation=Compensation(
                currency="USD",
                minimum=100000,
                maximum=150000,
            ),
        )
        assert jd.compensation.minimum == 100000

    def test_none_location_allowed(self) -> None:
        jd = JobDescription(
            source_file="jobs/test.md",
            title="Engineer",
            company="Co",
            location=None,
        )
        assert jd.location is None

    def test_extra_fields_rejected(self) -> None:
        with pytest.raises(ValidationError):
            JobDescription(
                source_file="jobs/test.md",
                title="Engineer",
                company="Co",
                extra="fail",
            )


class TestJobAssessmentSchema:
    """Test JobAssessment model."""

    def test_valid_assessment(self, sample_assessment_data: dict) -> None:
        """A valid assessment JSON loads structure correctly."""
        data = sample_assessment_data
        # CA-07: every assessment links back to a requirement
        req_ids = {q["requirement_id"] for q in data["qualifications"]}
        assert len(req_ids) == len(data["qualifications"]), (
            "requirement_ids must be unique"
        )

    def test_stable_id_present(self, sample_assessment_data: dict) -> None:
        """CA-07: every qualification has a stable ID."""
        for qual in sample_assessment_data["qualifications"]:
            assert qual["id"] and len(qual["id"]) > 0

    def test_all_statuses_valid(self, sample_assessment_data: dict) -> None:
        for qual in sample_assessment_data["qualifications"]:
            assert qual["status"] in ("MET", "NOT_MET", "UNKNOWN")

    def test_eligibility_is_status_string(self, sample_assessment_data: dict) -> None:
        sd = sample_assessment_data["score"]
        assert sd["eligibility"] in ("ELIGIBLE", "INELIGIBLE", "REVIEW_REQUIRED")

    def test_synthetic_data_only(self, sample_profile_data: dict) -> None:
        """Fixture data must be synthetic."""
        email = sample_profile_data.get("contact", {}).get("email", "")
        assert "test-domain" in email or "example" in email
