"""Markdown report generation for job assessments.

Implements M1.2: readable assessment report with:
- Job information
- Qualification assessment table
- Supporting candidate evidence
- Mandatory and preferred qualification totals
- Confirmed and potential alignment scores
- Eligibility status
- Compensation assessment
- Location assessment
- Missing information
- Application recommendation

Implements M1.3: adds opportunity decision section with disposition,
candidacy priority, structured reasons, and clarification flags.
"""

from __future__ import annotations

import json
from typing import Any

from src.models.decision import OpportunityDecision
from src.models.evaluation import MissingInformation
from src.models.assessment import EligibilityStatus


def generate_markdown_report(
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
    decision: OpportunityDecision | None = None,
) -> str:
    """Generate a complete Markdown assessment report.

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
        decision: Optional opportunity decision from M1.3 decision engine.

    Returns:
        Complete Markdown report string.
    """
    lines: list[str] = []

    # Header
    lines.append(f"# Job Assessment: {job_title} at {company}")
    lines.append("")

    # Job information
    lines.append("## Job Information")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append(f"| Title | {job_title} |")
    lines.append(f"| Company | {company} |")
    lines.append(f"| Location | {location or 'Not specified'} |")
    lines.append(f"| Work Arrangement | {work_arrangement or 'Not specified'} |")
    lines.append("")

    # Opportunity decision (M1.3)
    if decision is not None:
        _append_decision_section(lines, decision)
        lines.append("")

    # Scoring summary
    lines.append("## Alignment Scores")
    lines.append("")
    lines.append(f"| Metric | Value |")
    lines.append(f"|---|---|")
    lines.append(f"| Confirmed Alignment | {confirmed_alignment_score:.1f}% |")
    lines.append(f"| Potential Alignment | {potential_alignment_score:.1f}% |")
    lines.append(f"| Eligibility | **{eligibility}** |")
    lines.append("")

    # Qualification assessment
    lines.append("## Qualification Assessment")
    lines.append("")
    lines.append("| # | Requirement | Category | Status | Rationale |")
    lines.append("|---|---|---|---|---|")

    for i, qual in enumerate(qualifications, start=1):
        req_name = qual.get("name", "N/A")
        category = qual.get("category", "N/A")
        status = qual.get("status", "N/A")
        rationale = qual.get("rationale", "N/A")
        # Limit rationale display length
        if len(rationale) > 120:
            rationale = rationale[:117] + "..."
        lines.append(f"| {i} | {req_name} | {category} | **{status}** | {rationale} |")

    lines.append("")

    # Summary counts
    mandatory_met = sum(
        1 for q in qualifications if q.get("category") == "mandatory"
        and q.get("status") == "MET"
    )
    mandatory_not_met = sum(
        1 for q in qualifications if q.get("category") == "mandatory"
        and q.get("status") == "NOT_MET"
    )
    mandatory_unknown = sum(
        1 for q in qualifications if q.get("category") == "mandatory"
        and q.get("status") == "UNKNOWN"
    )
    preferred_met = sum(
        1 for q in qualifications if q.get("category") == "preferred"
        and q.get("status") == "MET"
    )
    preferred_not_met = sum(
        1 for q in qualifications if q.get("category") == "preferred"
        and q.get("status") == "NOT_MET"
    )
    preferred_unknown = sum(
        1 for q in qualifications if q.get("category") == "preferred"
        and q.get("status") == "UNKNOWN"
    )

    lines.append("### Qualification Totals")
    lines.append("")
    lines.append("| Category | MET | NOT_MET | UNKNOWN |")
    lines.append("|---|---|---|---|")
    lines.append(
        f"| Mandatory | {mandatory_met} | {mandatory_not_met} | {mandatory_unknown} |"
    )
    lines.append(
        f"| Preferred | {preferred_met} | {preferred_not_met} | {preferred_unknown} |"
    )
    lines.append("")

    # Compensation assessment
    lines.append("## Compensation Assessment")
    lines.append("")
    lines.append(f"**Fit Status:** {compensation_fit}")
    lines.append("")
    for detail in compensation_details:
        lines.append(f"- {detail}")
    lines.append("")

    # Location assessment
    lines.append("## Location Assessment")
    lines.append("")
    lines.append(f"**Fit Status:** {location_fit}")
    lines.append("")
    for detail in location_details:
        lines.append(f"- {detail}")
    lines.append("")

    # Missing information
    if missing_information:
        lines.append("## Missing Information")
        lines.append("")
        lines.append(
            "The following items require user clarification "
            "before a final recommendation can be made:"
        )
        lines.append("")
        for item in missing_information:
            lines.append(f"- **{item.category}:** {item.description}")
            lines.append(f"  - Relevance: {item.relevance}")
        lines.append("")

    # Recommendations
    if recommendations:
        lines.append("## Recommendations")
        lines.append("")
        for rec in recommendations:
            lines.append(f"- {rec}")
        lines.append("")

    # Disclaimer
    lines.append("---")
    lines.append("")
    lines.append(
        "*This report was generated automatically. "
        "Numerical scores are computed deterministically from "
        "qualified assessment data. "
        "Recommendations should be reviewed by a human before use.*"
    )
    lines.append("")

    return "\n".join(lines)


def _append_decision_section(
    lines: list[str],
    decision: OpportunityDecision,
) -> None:
    """Append the M1.3 opportunity decision section to the report."""
    lines.append("## Opportunity Decision")
    lines.append("")
    lines.append(f"**Disposition:** {decision.opportunity_disposition}")
    lines.append("")
    lines.append(f"**Candidacy Priority:** {decision.candidacy_priority}")
    lines.append("")

    # Structured reasons
    if decision.reasons:
        lines.append("### Reasons")
        lines.append("")
        lines.append("| Category | Code | Explanation |")
        lines.append("|---|---|---|")
        for r in decision.reasons:
            # Truncate explanation for readability
            explanation = r.explanation
            if len(explanation) > 100:
                explanation = explanation[:97] + "..."
            lines.append(
                f"| {r.category} | {r.code} | {explanation} |"
            )
        lines.append("")

    # Clarification flags
    active_flags = {
        k: v for k, v in decision.clarification_flags.items() if v
    }
    if active_flags:
        lines.append("### Clarification Needed")
        lines.append("")
        for flag_name in sorted(active_flags):
            lines.append(f"- {flag_name}")
        lines.append("")


def generate_markdown_report_v1(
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
) -> str:
    """Backward-compatible wrapper: generate report without decision.

    Preserves existing tests that call generate_markdown_report
    without the decision parameter.
    """
    return generate_markdown_report(
        job_title=job_title,
        company=company,
        location=location,
        work_arrangement=work_arrangement,
        requirements=requirements,
        qualifications=qualifications,
        confirmed_alignment_score=confirmed_alignment_score,
        potential_alignment_score=potential_alignment_score,
        eligibility=eligibility,
        compensation_fit=compensation_fit,
        location_fit=location_fit,
        compensation_details=compensation_details,
        location_details=location_details,
        missing_information=missing_information,
        recommendations=recommendations,
        decision=None,
    )
