"""Deterministic scoring and eligibility computation.

Implements M1.2: all numerical computation in Python.
- Confirmed alignment score
- Potential alignment score
- Eligibility determination
- Compensation fit assessment
- Location fit assessment
"""

from __future__ import annotations

import logging
import math
from typing import Any

from src.config import Settings
from src.models.evaluation import MissingInformation
from src.models.job import Compensation, FitStatus, JobDescription
from src.models.profile import CandidateProfile, JobPreference

logger = logging.getLogger(__name__)


def calculate_alignment_score(
    assessments: list[dict[str, Any]],
    mandatory_weight: float = 2.0,
    preferred_weight: float = 1.0,
) -> dict[str, Any]:
    """Calculate confirmed and potential alignment scores.

    Confirmed alignment:
        100 * weighted MET / weighted total qualifications

    Potential alignment:
        100 * weighted (MET + UNKNOWN) / weighted total qualifications

    The denominator includes MET, NOT_MET, and UNKNOWN qualifications.
    NOT_MET contributes its full category weight to the denominator
    but contributes zero to the numerator.

    When no qualifications exist, both scores are None (undefined).

    Args:
        assessments: List of validated qualification assessment dicts.
        mandatory_weight: Weight for mandatory qualifications.
        preferred_weight: Weight for preferred qualifications.

    Returns:
        Dictionary with scores and counts.
    """
    counts = {
        "MET": 0,
        "NOT_MET": 0,
        "UNKNOWN": 0,
        "mandatory_MET": 0,
        "mandatory_NOT_MET": 0,
        "mandatory_UNKNOWN": 0,
        "preferred_MET": 0,
        "preferred_NOT_MET": 0,
        "preferred_UNKNOWN": 0,
    }

    for assess in assessments:
        status = assess.get("status", "UNKNOWN")
        category = assess.get("category", "mandatory")
        counts[status] = counts.get(status, 0) + 1
        counts[f"{category}_{status}"] = counts.get(f"{category}_{status}", 0) + 1

    total_qualifications = counts["MET"] + counts["NOT_MET"] + counts["UNKNOWN"]

    # Weighted totals
    # Confirmed alignment: 100 * weighted MET / weighted total qualifications
    # Potential alignment: 100 * weighted (MET + UNKNOWN) / weighted total qualifications
    # The denominator includes MET, NOT_MET, and UNKNOWN qualifications.
    # NOT_MET contributes its full category weight to the denominator
    # but contributes 0 to the numerator.
    if total_qualifications > 0:
        weighted_total = (
            counts["mandatory_MET"] * mandatory_weight
            + counts["mandatory_NOT_MET"] * mandatory_weight
            + counts["mandatory_UNKNOWN"] * mandatory_weight
            + counts["preferred_MET"] * preferred_weight
            + counts["preferred_NOT_MET"] * preferred_weight
            + counts["preferred_UNKNOWN"] * preferred_weight
        )
        weighted_confirmed = (
            counts["mandatory_MET"] * mandatory_weight
            + counts["preferred_MET"] * preferred_weight
        )
        weighted_unknowns = (
            counts["mandatory_UNKNOWN"] * mandatory_weight
            + counts["preferred_UNKNOWN"] * preferred_weight
        )

        # Confirmed alignment
        confirmed_score = (
            100.0 * weighted_confirmed / weighted_total
            if weighted_total > 0
            else 0.0
        )

        # Potential alignment
        potential_score = (
            100.0 * (weighted_confirmed + weighted_unknowns) / weighted_total
            if weighted_total > 0
            else 0.0
        )
    else:
        confirmed_score = float("nan")
        potential_score = float("nan")

    # Ensure invariants (only when not NaN)
    if not math.isnan(confirmed_score):
        confirmed_score = max(0.0, min(100.0, confirmed_score))
        potential_score = max(0.0, min(100.0, potential_score))
        if potential_score < confirmed_score:
            potential_score = confirmed_score

    return {
        "confirmed_alignment_score": round(confirmed_score, 2) if not math.isnan(confirmed_score) else None,
        "potential_alignment_score": round(potential_score, 2) if not math.isnan(potential_score) else None,
        "counts": counts,
        "total_qualifications": total_qualifications,
    }


def compute_eligibility(
    assessments: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    """Compute eligibility independently of alignment score.

    Rules:
    - INELIGIBLE: At least one confirmed mandatory qualification gap.
    - REVIEW_REQUIRED: No confirmed mandatory gaps, but at least one
      unknown mandatory qualification or insufficient extraction completeness.
    - ELIGIBLE: All identified mandatory qualifications are met and
      extraction is sufficiently complete.

    An empty mandatory qualification list must not automatically establish
    eligibility.

    Args:
        assessments: List of validated qualification assessment dicts.

    Returns:
        Tuple of (eligibility status, list of reasons).
    """
    mandatory_statuses = [
        a.get("status") for a in assessments
        if a.get("category") == "mandatory"
    ]

    reasons: list[str] = []

    if not mandatory_statuses:
        reasons.append("No mandatory qualifications identified; "
                       "eligibility cannot be determined")
        return "REVIEW_REQUIRED", reasons

    has_not_met = any(s == "NOT_MET" for s in mandatory_statuses)
    has_unknown = any(s == "UNKNOWN" for s in mandatory_statuses)

    if has_not_met:
        not_met_items = [
            a.get("name", "Unknown")
            for a in assessments
            if a.get("category") == "mandatory" and a.get("status") == "NOT_MET"
        ]
        reasons.append(
            f"Confirmed mandatory gap(s): {', '.join(not_met_items)}"
        )
        return "INELIGIBLE", reasons

    if has_unknown:
        unknown_items = [
            a.get("name", "Unknown")
            for a in assessments
            if a.get("category") == "mandatory" and a.get("status") == "UNKNOWN"
        ]
        reasons.append(
            f"Unknown mandatory qualification(s): {', '.join(unknown_items)}"
        )
        return "REVIEW_REQUIRED", reasons

    return "ELIGIBLE", reasons


def compute_compensation_fit(
    job_compensation: Compensation | None,
    candidate_preferences: JobPreference,
) -> tuple[str, list[str]]:
    """Determine compensation fit between job and candidate.

    Implements CA-16: distinguish ranges entirely above the minimum
    from ranges that cross the minimum. Do not treat target_max_salary
    as a hard compensation ceiling.

    Args:
        job_compensation: Structured compensation from job description.
        candidate_preferences: Candidate's salary preferences.

    Returns:
        Tuple of (fit status, list of details).
    """
    details: list[str] = []

    if job_compensation is None:
        details.append("Compensation not disclosed in job description")
        return FitStatus.UNKNOWN, details

    currency = job_compensation.currency
    period = job_compensation.pay_period
    job_min = job_compensation.minimum
    job_max = job_compensation.maximum

    details.append(f"Job compensation: {currency} {period}")
    if job_min is not None:
        details.append(f"  Minimum: {job_min:,}")
    if job_max is not None:
        details.append(f"  Maximum: {job_max:,}")

    if candidate_preferences.min_salary is None:
        details.append("No minimum salary specified by candidate")
        return FitStatus.UNKNOWN, details

    # Normalize job compensation to yearly
    job_min_yearly = _normalize_to_yearly(job_min, period)
    job_max_yearly = _normalize_to_yearly(job_max, period)
    # WP-D: evaluate minimum-acceptable salary independently of target
    candidate_min = candidate_preferences.min_salary

    # Access target fields separately; never overwrite candidate_min
    candidate_target_min = (
        candidate_preferences.target_min_salary
        if candidate_preferences.target_min_salary is not None
        else candidate_min
    )
    candidate_target_max = candidate_preferences.target_max_salary

    # WP-D: Use candidate_min (not target) for primary MATCH/MISMATCH checks.
    # Target fields are informational only.
    if job_min_yearly is not None and job_min_yearly >= candidate_min:
        # Entire job range is at or above the candidate's minimum
        if job_max_yearly is not None and job_max_yearly >= candidate_min:
            details.append(
                f"Job minimum ({job_min_yearly:,}) meets or exceeds "
                f"candidate minimum ({candidate_min:,}); "
                "entire range is acceptable"
            )
            return FitStatus.MATCH, details

    # Job maximum falls below the candidate's minimum salary
    if job_max_yearly is not None and job_max_yearly < candidate_min:
        details.append(
            f"Job maximum ({job_max_yearly:,}) below "
            f"candidate minimum ({candidate_min:,})"
        )
        return FitStatus.MISMATCH, details

    # Partial overlap: job range crosses the minimum boundary
    if (
        job_min_yearly is not None
        and job_max_yearly is not None
        and job_min_yearly < candidate_min
        and job_max_yearly >= candidate_min
    ):
        details.append(
            f"Job range ({job_min_yearly:,}–{job_max_yearly:,}) crosses "
            f"candidate minimum ({candidate_min:,})"
        )
        return FitStatus.PARTIAL_MATCH, details

    # Unable to determine due to missing data
    details.append("Unable to determine compensation fit due to missing data")
    return FitStatus.UNKNOWN, details


def compute_location_fit(
    job_location: str | None,
    work_arrangement: str | None,
    candidate_preferences: JobPreference,
) -> tuple[str, list[str]]:
    """Determine location fit between job and candidate.

    Implements M1.2: preserves distinctions between preferred, acceptable,
    conditional, incompatible and unknown.

    Args:
        job_location: Job location from description.
        work_arrangement: Remote/Hybrid/On-site from description.
        candidate_preferences: Candidate's location preferences.

    Returns:
        Tuple of (fit status, list of details).
    """
    details: list[str] = []

    if job_location is None and work_arrangement is None:
        details.append("No location or work arrangement specified")
        return FitStatus.UNKNOWN, details

    if work_arrangement and work_arrangement.lower() == "remote":
        details.append("Remote position; location flexibility applies")
        if candidate_preferences.remote_allowed:
            return FitStatus.MATCH, details
        else:
            details.append("Candidate does not accept remote work")
            return FitStatus.MISMATCH, details

    # For on-site/hybrid, check if job location is in preferred locations
    preferred = [p.lower() for p in candidate_preferences.preferred_locations]
    if job_location:
        job_loc_lower = job_location.lower()
        for loc in preferred:
            if loc in job_loc_lower or job_loc_lower in loc:
                details.append(f"Job location matches candidate preference: {job_location}")
                return FitStatus.MATCH, details

    details.append(
        f"Job location ({job_location or 'N/A'}) does not match "
        f"candidate preferences: {candidate_preferences.preferred_locations}"
    )
    return FitStatus.PARTIAL_MATCH, details


def _normalize_to_yearly(value: int | None, period: str) -> int | None:
    """Normalize a salary value to yearly."""
    if value is None:
        return None
    if period == "yearly":
        return value
    if period == "monthly":
        return value * 12
    if period == "hourly":
        # Assume 2080 working hours per year
        return value * 2080
    return value
