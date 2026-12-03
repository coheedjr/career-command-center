"""Tests for report generation."""

from __future__ import annotations

import json

import pytest

from src.models.evaluation import MissingInformation
from src.reporting.json_output import (
    generate_json_report,
    generate_json_assessment,
)
from src.reporting.markdown import generate_markdown_report


class TestMarkdownReport:
    """Tests for Markdown report generation."""

    def test_report_contains_job_info(self) -> None:
        """Report includes job title and company."""
        report = generate_markdown_report(
            job_title="Data Engineer",
            company="TestCo",
            location="Remote",
            work_arrangement="Remote",
            requirements=[],
            qualifications=[],
            confirmed_alignment_score=75.0,
            potential_alignment_score=90.0,
            eligibility="REVIEW_REQUIRED",
            compensation_fit="MATCH",
            location_fit="MATCH",
            compensation_details=["Job pays well"],
            location_details=["Job is remote"],
            missing_information=[],
            recommendations=["Improve SQL skills"],
        )
        assert "Data Engineer" in report
        assert "TestCo" in report

    def test_report_contains_scores(self) -> None:
        """Report includes alignment scores."""
        report = generate_markdown_report(
            job_title="Data Engineer",
            company="TestCo",
            location=None,
            work_arrangement=None,
            requirements=[],
            qualifications=[],
            confirmed_alignment_score=75.0,
            potential_alignment_score=90.0,
            eligibility="REVIEW_REQUIRED",
            compensation_fit="MATCH",
            location_fit="MATCH",
            compensation_details=[],
            location_details=[],
            missing_information=[],
            recommendations=[],
        )
        assert "75.0%" in report
        assert "90.0%" in report
        assert "**REVIEW_REQUIRED**" in report

    def test_report_contains_qualification_table(self) -> None:
        """Report includes qualification assessment table."""
        qualifications = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Python experience",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Has",
                "sources": ["profile.x"],
            },
            {
                "id": "qual-002",
                "requirement_id": "req-002",
                "name": "SQL skills",
                "category": "mandatory",
                "status": "UNKNOWN",
                "rationale": "Unknown",
                "sources": [],
            },
        ]
        report = generate_markdown_report(
            job_title="Data Engineer",
            company="TestCo",
            location=None,
            work_arrangement=None,
            requirements=[],
            qualifications=qualifications,
            confirmed_alignment_score=50.0,
            potential_alignment_score=75.0,
            eligibility="REVIEW_REQUIRED",
            compensation_fit="UNKNOWN",
            location_fit="UNKNOWN",
            compensation_details=[],
            location_details=[],
            missing_information=[],
            recommendations=[],
        )
        assert "Python experience" in report
        assert "SQL skills" in report
        assert "**MET**" in report
        assert "**UNKNOWN**" in report

    def test_report_contains_qualification_totals(self) -> None:
        """Report includes mandatory and preferred totals."""
        qualifications = [
            {
                "id": "q1", "requirement_id": "r1", "name": "A",
                "category": "mandatory", "status": "MET",
                "rationale": "Has", "sources": ["x"]},
            {
                "id": "q2", "requirement_id": "r2", "name": "B",
                "category": "mandatory", "status": "NOT_MET",
                "rationale": "No", "sources": ["x"]},
            {
                "id": "q3", "requirement_id": "r3", "name": "C",
                "category": "preferred", "status": "UNKNOWN",
                "rationale": "Unknown", "sources": []},
        ]
        report = generate_markdown_report(
            job_title="Data Engineer",
            company="TestCo",
            location=None,
            work_arrangement=None,
            requirements=[],
            qualifications=qualifications,
            confirmed_alignment_score=33.0,
            potential_alignment_score=67.0,
            eligibility="REVIEW_REQUIRED",
            compensation_fit="UNKNOWN",
            location_fit="UNKNOWN",
            compensation_details=[],
            location_details=[],
            missing_information=[],
            recommendations=[],
        )
        assert "Qualification Totals" in report
        assert "Mandatory" in report
        assert "Preferred" in report

    def test_report_contains_disclaimer(self) -> None:
        """Report includes a disclaimer about automated generation."""
        report = generate_markdown_report(
            job_title="Data Engineer",
            company="TestCo",
            location=None,
            work_arrangement=None,
            requirements=[],
            qualifications=[],
            confirmed_alignment_score=0.0,
            potential_alignment_score=0.0,
            eligibility="REVIEW_REQUIRED",
            compensation_fit="UNKNOWN",
            location_fit="UNKNOWN",
            compensation_details=[],
            location_details=[],
            missing_information=[],
            recommendations=[],
        )
        assert "automatically" in report.lower()


class TestJSONReport:
    """Tests for JSON report generation."""

    def test_json_report_structure(self) -> None:
        """JSON report contains all expected top-level keys."""
        report = generate_json_report(
            job_title="Data Engineer",
            company="TestCo",
            location="Remote",
            work_arrangement="Remote",
            requirements=[
                {"id": "req-001", "category": "mandatory",
                 "name": "Python", "description": "5+ years"}
            ],
            qualifications=[
                {
                    "id": "qual-001", "requirement_id": "req-001",
                    "name": "Python", "category": "mandatory",
                    "status": "MET", "rationale": "Has",
                    "sources": ["profile.x"],
                }
            ],
            confirmed_alignment_score=75.0,
            potential_alignment_score=90.0,
            eligibility="REVIEW_REQUIRED",
            compensation_fit="MATCH",
            location_fit="MATCH",
            compensation_details=["Good pay"],
            location_details=["Remote"],
            missing_information=[
                MissingInformation(
                    category="Skills",
                    description="No SQL experience documented",
                    relevance="Affects qualification",
                )
            ],
            recommendations=["Learn SQL"],
        )
        assert report["report_type"] == "job_assessment"
        assert report["job"]["title"] == "Data Engineer"
        assert report["scores"]["eligibility"] == "REVIEW_REQUIRED"
        assert len(report["qualifications"]) == 1
        assert len(report["missing_information"]) == 1
        assert report["missing_information"][0]["category"] == "Skills"

    def test_json_assessment_structure(self) -> None:
        """Minimal JSON assessment omits redundant fields."""
        report = generate_json_assessment(
            job_title="Data Engineer",
            company="TestCo",
            requirements=[],
            qualifications=[],
            confirmed_alignment_score=0.0,
            potential_alignment_score=0.0,
            eligibility="REVIEW_REQUIRED",
            compensation_fit="UNKNOWN",
            location_fit="UNKNOWN",
            missing_information=[],
            recommendations=[],
        )
        assert "report_type" in report
        assert "job" in report
        assert "scores" in report
        assert "qualifications" in report
        # Work arrangement should not be present in minimal report
        assert "work_arrangement" not in report["job"]

    def test_json_is_valid(self) -> None:
        """Generated JSON is valid serializable data."""
        report = generate_json_report(
            job_title="Data Engineer",
            company="TestCo",
            location=None,
            work_arrangement=None,
            requirements=[],
            qualifications=[],
            confirmed_alignment_score=50.0,
            potential_alignment_score=75.0,
            eligibility="ELIGIBLE",
            compensation_fit="MATCH",
            location_fit="MATCH",
            compensation_details=[],
            location_details=[],
            missing_information=[],
            recommendations=[],
        )
        # Should not raise
        json_str = json.dumps(report, indent=2)
        assert len(json_str) > 0
        # Re-parse to verify
        parsed = json.loads(json_str)
        assert parsed["scores"]["eligibility"] == "ELIGIBLE"
