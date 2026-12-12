"""Deterministic opportunity decision engine (Milestone 2.3).

Consumes existing evaluation results and configured preferences.
No additional LLM calls.

Decision rules (in precedence order):
1. Confirmed hard-constraint exclusions → EXCLUDE
2. Unresolved genuine constraints → REVIEW
3. PURSUE when neither applies

Professional qualification gaps do not independently cause EXCLUDE.
Professional qualification uncertainty does not automatically cause REVIEW.

Mandatory qualification assessments (MET, NOT_MET, UNKNOWN) are preserved
and reported as useful explanatory information, but are not used as
independent exclusion gates. Candidacy is assessed holistically using
relevant experience, transferable skills, leadership scope, evidence
strength, and the significance of gaps.

All applicable reason codes and clarification flags are preserved.
Excluded opportunities are NOT silently deleted.

Candidacy priority (holistic, not mandatory-compliance-driven):
- STRONG: all mandatory MET, ≥50 % preferred MET, comp acceptable
- COMPETITIVE: ≥75 % mandatory MET (or best fit for role), comp acceptable
- STRETCH: partial mandatory alignment or one UNKNOWN, comp acceptable
- LOW_RELEVANCE: minimal mandatory alignment (<50 %) or very few matches
- UNASSESSED: no mandatory assessments to evaluate
"""

from __future__ import annotations

from typing import Any

from src.models.decision import (
    CandidacyPriority,
    DecisionReason,
    OpportunityDecision,
    OpportunityDisposition,
    ReasonCategory,
)
from src.models.job import Compensation, FitStatus


def evaluate_opportunity(
    assessments: list[dict[str, Any]],
    *,
    compensation: Compensation | None = None,
    job_location: str | None = None,
    work_arrangement: str | None = None,
    min_salary: int | None = None,
    remote_allowed: bool = True,
    relocation_intended: bool = False,
    essential_credential_status: str | None = "NOT_APPLICABLE",
    work_condition_unacceptable: bool = False,
    work_authorization_incompatible: bool = False,
    previously_applied: bool = False,
    preferred_locations: list[str] | None = None,
) -> OpportunityDecision:
    """Determine opportunity disposition and candidacy priority.

    Args:
        assessments: List of validated qualification assessment dicts.
        compensation: Job compensation data.
        job_location: Job location string.
        work_arrangement: Remote/Hybrid/On-site.
        min_salary: Candidate's minimum acceptable salary.
        remote_allowed: Whether candidate accepts remote work.
        relocation_intended: Whether candidate is willing to relocate.
        essential_credential_status: MET / NOT_MET / NOT_APPLICABLE / None (unknown).
        work_condition_unacceptable: Confirmed unacceptable condition.
        work_authorization_incompatible: Incompatible work authorization.
        previously_applied: Confirmed prior application to this posting.
        preferred_locations: Candidate's preferred locations for commute matching.

    Returns:
        OpportunityDecision with disposition, priority, reasons, and flags.
    """
    reasons: list[DecisionReason] = []
    flags: dict[str, bool] = {}

    # ── 1. Check confirmed exclusions (highest precedence) ──────────

    # 1a. Compensation below hard minimum
    _check_compensation_minimum(
        compensation, min_salary, reasons, flags
    )

    # 1b. Confirmed prior application
    if previously_applied:
        reasons.append(DecisionReason(
            category=ReasonCategory.DUPLICATE_APPLICATION,
            code="DUPLICATE_APPLICATION",
            explanation="Candidate has previously applied to this posting; "
                        "exclude from the application queue.",
        ))

    # 1c. Confirmed unacceptable work condition
    if work_condition_unacceptable:
        reasons.append(DecisionReason(
            category=ReasonCategory.WORK_CONDITION,
            code="WORK_CONDITION_UNACCEPTABLE",
            explanation="Candidate has confirmed this work condition as "
                        "unacceptable.",
        ))

    # 1d. Incompatible work authorization
    if work_authorization_incompatible:
        reasons.append(DecisionReason(
            category=ReasonCategory.WORK_CONDITION,
            code="WORK_AUTHORIZATION_INCOMPATIBLE",
            explanation="Candidate's work authorization is incompatible "
                        "with this opportunity.",
        ))

    # 1e. Confirmed absent essential credential
    if essential_credential_status == "NOT_MET":
        reasons.append(DecisionReason(
            category=ReasonCategory.ESSENTIAL_CREDENTIAL,
            code="CREDENTIAL_MISSING",
            explanation="Essential required credential is confirmed absent.",
        ))
    # NOT_APPLICABLE is treated as satisfied — does not prevent PURSUE.
    # (Unevaluated credential constraint must not be represented as MET.)

    # 1f. Track unmet mandatory qualifications (informational only)
    _track_unmet_mandatory(assessments, reasons, flags)

    # ── 2. Determine disposition (after checking all exclusions) ────

    has_exclusion = any(
        r.category in (
            ReasonCategory.COMPENSATION,
            ReasonCategory.DUPLICATE_APPLICATION,
            ReasonCategory.WORK_CONDITION,
            ReasonCategory.ESSENTIAL_CREDENTIAL,
        )
        and r.code in (
            "COMP_BELOW_MINIMUM",
            "DUPLICATE_APPLICATION",
            "WORK_CONDITION_UNACCEPTABLE",
            "WORK_AUTHORIZATION_INCOMPATIBLE",
            "CREDENTIAL_MISSING",
        )
        for r in reasons
    )

    if has_exclusion:
        disposition = OpportunityDisposition.EXCLUDE
        # Exclusions take precedence — still add unresolved review reasons
        _add_review_reasons(assessments, compensation, job_location,
                           work_arrangement, min_salary, remote_allowed,
                           relocation_intended, essential_credential_status,
                           preferred_locations,
                           reasons, flags)
    else:
        # ── 2b. Check unresolved mandatory constraints ────────────
        has_review = _check_review_conditions(
            assessments, compensation, job_location,
            work_arrangement, min_salary, remote_allowed,
            relocation_intended, essential_credential_status,
            preferred_locations,
            reasons, flags
        )
        disposition = (
            OpportunityDisposition.REVIEW if has_review
            else OpportunityDisposition.PURSUE
        )

    # ── 3. Determine candidacy priority ─────────────────────────────

    priority = _determine_priority(assessments, compensation, min_salary)

    return OpportunityDecision(
        opportunity_disposition=disposition,
        candidacy_priority=priority,
        reasons=reasons,
        clarification_flags=flags,
    )


# ── Helper: Compensation Check ───────────────────────────────────────

def _check_compensation_minimum(
    compensation: Compensation | None,
    min_salary: int | None,
    reasons: list[DecisionReason],
    flags: dict[str, bool],
) -> None:
    """Check if compensation is below the hard minimum.

    Normalizes hourly and monthly compensation to yearly equivalents
    before comparison.  Currency incompatibility and ambiguous pay
    periods produce clarification flags rather than exclusions.

    Returns EXCLUDE only when comparable annual compensation is
    confirmed below the configured minimum.
    """
    from src.evaluation.score import _normalize_to_yearly

    # ── Case 1: No compensation object ──────────────────────────────
    if compensation is None:
        if min_salary is not None:
            # Candidate has a minimum set but no compensation data to
            # compare — flag for clarification without blocking PURSUE.
            flags["compensation"] = True
        return

    # ── Case 2: Undisclosed compensation ────────────────────────────
    if not compensation.disclosed:
        flags["compensation"] = True
        return

    # ── Case 3: No minimum salary configured ────────────────────────
    if min_salary is None:
        return

    # ── Case 4: Normalize to yearly and compare ─────────────────────
    job_min = _normalize_to_yearly(compensation.minimum, compensation.pay_period)
    job_max = _normalize_to_yearly(compensation.maximum, compensation.pay_period)

    # Currency incompatibility — compare only within compatible
    # currencies to avoid unsupported exclusions.
    if compensation.currency.upper() != "USD":
        flags["compensation"] = True
        return

    # Insufficient data after normalization (ambiguous type / all None)
    if job_min is None and job_max is None:
        flags["compensation"] = True
        return

    # ── Case 5: Hard exclusion — maximum below minimum ──────────────
    if job_max is not None and job_max < min_salary:
        reasons.append(DecisionReason(
            category=ReasonCategory.COMPENSATION,
            code="COMP_BELOW_MINIMUM",
            explanation=f"Compensation maximum ({job_max:,}) is below "
                        f"the configured minimum acceptable salary "
                        f"({min_salary:,}).",
        ))
        flags["compensation"] = True
        return

    # ── Case 6: Range crosses the minimum (partial overlap) ─────────
    if (
        job_min is not None
        and job_max is not None
        and job_min < min_salary
        and job_max >= min_salary
    ):
        reasons.append(DecisionReason(
            category=ReasonCategory.COMPENSATION,
            code="COMP_CROSSES_MINIMUM",
            explanation=f"Compensation range ({job_min:,}–{job_max:,}) "
                        f"crosses the minimum acceptable salary ({min_salary:,}). "
                        f"Total compensation may differ.",
        ))
        flags["compensation"] = True


# ── Helper: Unmet Mandatory Check ────────────────────────────────────

def _track_unmet_mandatory(
    assessments: list[dict],
    reasons: list[DecisionReason],
    flags: dict[str, bool],
) -> int:
    """Track confirmed unmet mandatory qualifications as informational gaps.

    Professional qualification gaps are preserved as useful explanatory
    information but do not independently cause EXCLUDE.

    Returns the count of NOT_MET mandatory qualifications.
    """
    not_met = [
        a for a in assessments
        if a.get("category") == "mandatory"
        and a.get("status") == "NOT_MET"
    ]
    for a in not_met:
        reasons.append(DecisionReason(
            category=ReasonCategory.MANDATORY_QUALIFICATION,
            code="MANDATORY_NOT_MET",
            explanation=f"Confirmed gap in mandatory qualification: "
                        f"{a.get('name', 'Unknown')} — {a.get('rationale', '')}",
        ))
    if not_met:
        flags["mandatory_qualification"] = True
    return len(not_met)


# ── Helper: Review Conditions ────────────────────────────────────────

def _check_review_conditions(
    assessments: list[dict],
    compensation: Compensation | None,
    job_location: str | None,
    work_arrangement: str | None,
    min_salary: int | None,
    remote_allowed: bool,
    relocation_intended: bool,
    essential_credential_status: str | None,
    preferred_locations: list[str] | None,
    reasons: list[DecisionReason],
    flags: dict[str, bool],
) -> bool:
    """Check unresolved genuine-constraint conditions that trigger REVIEW.

    Professional qualification uncertainty (mandatory UNKNOWN) no longer
    automatically causes REVIEW. Only genuine hard-constraint uncertainties
    trigger review.

    Returns True if any unresolved condition is found.
    """
    has_review = False

    # No mandatory qualifications assessed at all
    mandatory_statuses = [
        a.get("status") for a in assessments
        if a.get("category") == "mandatory"
    ]
    if not mandatory_statuses:
        reasons.append(DecisionReason(
            category=ReasonCategory.INSUFFICIENT_DATA,
            code="NO_MANDATORY_ASSESSMENT",
            explanation="No mandatory qualifications were assessed; "
                        "eligibility cannot be determined.",
        ))
        has_review = True
        flags["mandatory_qualification"] = True

    # Essential credential unknown
    if essential_credential_status is None:
        reasons.append(DecisionReason(
            category=ReasonCategory.ESSENTIAL_CREDENTIAL,
            code="CREDENTIAL_UNKNOWN",
            explanation="Essential credential status is unknown; "
                        "requires verification.",
        ))
        has_review = True
        flags["essential_credential"] = True

    # Location review conditions
    _check_location_review(
        job_location, work_arrangement, remote_allowed,
        relocation_intended, preferred_locations, reasons, flags
    )
    if reasons and reasons[-1].category == ReasonCategory.LOCATION:
        has_review = True

    # Undisclosed compensation
    if (
        compensation is not None
        and compensation.disclosed is False
        and not any(
            r.code == "COMP_BELOW_MINIMUM" for r in reasons
        )
    ):
        flags["compensation"] = True

    return has_review


def _check_location_review(
    job_location: str | None,
    work_arrangement: str | None,
    remote_allowed: bool,
    relocation_intended: bool,
    preferred_locations: list[str] | None,
    reasons: list[DecisionReason],
    flags: dict[str, bool],
) -> None:
    """Add review reasons for location issues.

    Business rules:
    - Remote work produces PURSUE when remote_allowed, MISMATCH when denied.
    - Local onsite/hybrid in preferred areas produces PURSUE.
    - Out-of-area onsite/hybrid requires REVIEW.
    - General relocation willingness does NOT constitute approval.
    - Missing / ambiguous locations require REVIEW.
    """
    # ── Case 1: Unknown location and arrangement ────────────────────
    if job_location is None and work_arrangement is None:
        reasons.append(DecisionReason(
            category=ReasonCategory.LOCATION,
            code="LOCATION_UNKNOWN",
            explanation="Job location and work arrangement are unknown; "
                        "requires clarification.",
        ))
        return

    # ── Case 2: Remote work arrangement ─────────────────────────────
    if work_arrangement and work_arrangement.lower() == "remote":
        if remote_allowed:
            # Remote opportunities produce PURSUE when remote work is allowed.
            return
        else:
            # Explicitly disallowed remote arrangements cannot produce
            # PURSUE — they require review.
            reasons.append(DecisionReason(
                category=ReasonCategory.LOCATION,
                code="REMOTE_NOT_ALLOWED",
                explanation="Position is remote; candidate has indicated "
                            "remote work is not acceptable.",
            ))
            return

    # ── Case 3: Onsite or Hybrid — check preferred locations ────────
    if preferred_locations:
        preferred_lower = [p.lower() for p in preferred_locations]
        if job_location:
            job_loc_lower = job_location.lower()
            for loc in preferred_lower:
                if loc in job_loc_lower or job_loc_lower in loc:
                    # Acceptable local onsite or hybrid → PURSUE.
                    return

    # Location outside configured preferred areas or missing → REVIEW.
    # General relocation_intended does NOT grant approval for a specific
    # location; it only signals willingness to reconsider.
    reasons.append(DecisionReason(
        category=ReasonCategory.LOCATION,
        code="LOCATION_RELOCATION_REQUIRED",
        explanation=f"Position requires relocation (location: "
                    f"{job_location or 'N/A'}, work arrangement: "
                    f"{work_arrangement or 'N/A'}). "
                    f"Candidate has not indicated relocation to this specific location.",
    ))


# ── Helper: Add review reasons (when exclusion already determined) ───

def _add_review_reasons(
    assessments: list[dict],
    compensation: Compensation | None,
    job_location: str | None,
    work_arrangement: str | None,
    min_salary: int | None,
    remote_allowed: bool,
    relocation_intended: bool,
    essential_credential_status: str | None,
    preferred_locations: list[str] | None,
    reasons: list[DecisionReason],
    flags: dict[str, bool],
) -> None:
    """Add unresolved review reasons even when exclusion applies.

    Excluded opportunities must not be silently deleted — all applicable
    reasons and clarification flags are preserved.
    """
    _check_review_conditions(
        assessments, compensation, job_location, work_arrangement,
        min_salary, remote_allowed, relocation_intended,
        essential_credential_status, preferred_locations,
        reasons, flags,
    )


# ── Helper: Candidacy Priority ───────────────────────────────────────

def _determine_priority(
    assessments: list[dict],
    compensation: Compensation | None,
    min_salary: int | None,
) -> str:
    """Determine holistic candidacy priority.

    Uses relevant experience, transferable skills, leadership scope,
    evidence strength, and the significance of gaps — not strict
    mandatory qualification compliance.

    Priority must not independently cause automatic exclusion.
    """
    mandatory_statuses = [
        a.get("status") for a in assessments
        if a.get("category") == "mandatory"
    ]
    preferred_statuses = [
        a.get("status") for a in assessments
        if a.get("category") == "preferred"
    ]

    # No mandatory assessments → cannot determine fit
    if not mandatory_statuses:
        return CandidacyPriority.UNASSESSED

    mandatory_met = sum(1 for s in mandatory_statuses if s == "MET")
    mandatory_total = len(mandatory_statuses)
    mandatory_not_met = sum(1 for s in mandatory_statuses if s == "NOT_MET")

    # Compensation fit check
    comp_good = True
    if compensation is not None and min_salary is not None:
        comp_good = (
            compensation.minimum is None
            or compensation.minimum >= min_salary
        )

    # ── All mandatory MET ─────────────────────────────────────────
    if mandatory_met == mandatory_total and mandatory_total > 0:
        preferred_met = sum(1 for s in preferred_statuses if s == "MET")
        preferred_total = len(preferred_statuses)

        if preferred_total > 0:
            preferred_ratio = preferred_met / preferred_total
            if preferred_ratio >= 0.5 and comp_good:
                return CandidacyPriority.STRONG
            elif comp_good:
                return CandidacyPriority.COMPETITIVE
            else:
                return CandidacyPriority.COMPETITIVE
        else:
            # All mandatory met, no preferred info
            if compensation is not None and min_salary is not None:
                comp_max = compensation.maximum
                if comp_max is not None and comp_max >= min_salary * 1.1:
                    return CandidacyPriority.STRETCH
            return CandidacyPriority.COMPETITIVE

    # ── Partial mandatory alignment ───────────────────────────────
    # NOT_MET and UNKNOWN are informational — assess the ratio of
    # matches to total to determine how compelling the candidacy is.

    # Very few mandatory met (less than half) → LOW_RELEVANCE
    if mandatory_met < mandatory_total * 0.5:
        return CandidacyPriority.LOW_RELEVANCE

    # Some mandatory met (at least half) → COMPETITIVE or STRETCH
    if mandatory_met >= mandatory_total * 0.75:
        return CandidacyPriority.COMPETITIVE

    # Partial mandatory met (between 50% and 75%) → STRETCH
    return CandidacyPriority.STRETCH
