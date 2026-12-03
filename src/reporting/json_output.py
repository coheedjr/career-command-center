"""JSON report generation for job assessments.

Implements M1.2: validated JSON output with all assessment data.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.models.evaluation import MissingInformation
from src.models.job import FitStatus
from src.models.assessment import AlignmentScore, EligibilityStatus


def generate_json_report(
    job_title: str,
    company: str,
    location: str | None,
    work_arrangement: str | None,
    requirements: list[dict[str, Any]],
    qualifications: list[dict[str, Any]],
    confirmed_alignment_score: float,
    potential_alignment_score: float,
    eligibility: str,
    compensation_fit: str,
    location_fit: str,
    compensation_details: list[str],
    location_details: list[str],
    missing_information: list[MissingInformation],
    recommendations: list[str],
) -> dict[str, Any]:
    """Generate a complete JSON assessment report.

    Args:
        job_title: Job title.
        company: Company name.
        location: Job location or None.
        work_arrangement: Remote/Hybrid/On-site or None.
        requirements: Extracted requirements list.
        qualifications: Qualification assessments list.
        confirmed_alignment_score: Confirmed alignment percentage.
        potential_alignment_score: Potential alignment percentage.
        eligibility: ELIGIBLE, INELIGIBLE, or REVIEW_REQUIRED.
        compensation_fit: Compensation fit status.
        location_fit: Location fit status.
        compensation_details: Details about compensation fit.
        location_details: Details about location fit.
        missing_information: List of MissingInformation items.
        recommendations: List of recommendation strings.

    Returns:
        Dictionary of the complete report.
    """
    return {
        "report_type": "job_assessment",
        "job": {
            "title": job_title,
            "company": company,
            "location": location,
            "work_arrangement": work_arrangement,
        },
        "requirements": requirements,
        "qualifications": qualifications,
        "scores": {
            "confirmed_alignment": confirmed_alignment_score,
            "potential_alignment": potential_alignment_score,
            "eligibility": eligibility,
        },
        "compensation": {
            "fit": compensation_fit,
            "details": compensation_details,
        },
        "location": {
            "fit": location_fit,
            "details": location_details,
        },
        "missing_information": [
            {
                "category": item.category,
                "description": item.description,
                "relevance": item.relevance,
            }
            for item in missing_information
        ],
        "recommendations": recommendations,
    }


def generate_json_assessment(
    job_title: str,
    company: str,
    requirements: list[dict[str, Any]],
    qualifications: list[dict[str, Any]],
    confirmed_alignment_score: float,
    potential_alignment_score: float,
    eligibility: str,
    compensation_fit: str,
    location_fit: str,
    missing_information: list[MissingInformation],
    recommendations: list[str],
) -> dict[str, Any]:
    """Generate a minimal JSON assessment for machine consumption.

    This is the structured output suitable for downstream processing.

    Args:
        job_title: Job title.
        company: Company name.
        requirements: Extracted requirements list.
        qualifications: Qualification assessments list.
        confirmed_alignment_score: Confirmed alignment percentage.
        potential_alignment_score: Potential alignment percentage.
        eligibility: ELIGIBLE, INELIGIBLE, or REVIEW_REQUIRED.
        compensation_fit: Compensation fit status.
        location_fit: Location fit status.
        missing_information: List of MissingInformation items.
        recommendations: List of recommendation strings.

    Returns:
        Dictionary of the minimal assessment.
    """
    report = generate_json_report(
        job_title=job_title,
        company=company,
        location=None,
        work_arrangement=None,
        requirements=requirements,
        qualifications=qualifications,
        confirmed_alignment_score=confirmed_alignment_score,
        potential_alignment_score=potential_alignment_score,
        eligibility=eligibility,
        compensation_fit=compensation_fit,
        location_fit=location_fit,
        compensation_details=[],
        location_details=[],
        missing_information=missing_information,
        recommendations=recommendations,
    )
    # Remove redundant fields for machine consumption
    report["job"].pop("work_arrangement", None)
    return report


def write_json_report(
    report: dict[str, Any],
    output_path: Path,
) -> None:
    """Write a JSON report to disk.

    Args:
        report: The report dictionary.
        output_path: Path to write the file.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
