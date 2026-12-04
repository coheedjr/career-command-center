"""Decision model for the opportunity decision engine (Milestone 1.3).

Implements the four independent assessment dimensions:
- Opportunity disposition (PURSUE / REVIEW / EXCLUDE)
- Candidacy priority (Strong / Competitive / Stretch / Low relevance / Unassessed)
- Structured reason codes
- Clarification flags

Opportunity disposition, qualification eligibility, candidacy priority
and application lifecycle status remain independent.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from src.models.base import StrictModel


# ── Opportunity Disposition ──────────────────────────────────────────

class OpportunityDisposition:
    """Actionable disposition for an evaluated opportunity."""

    PURSUE = "PURSUE"       # Can be presented for Gate 1 approval
    REVIEW = "REVIEW"       # Needs clarification or review
    EXCLUDE = "EXCLUDE"     # Confirmed exclusion


# ── Candidacy Priority ───────────────────────────────────────────────

class CandidacyPriority:
    """Broad candidacy bands — advisory, never independently exclusionary."""

    STRONG = "STRONG"
    COMPETITIVE = "COMPETITIVE"
    STRETCH = "STRETCH"
    LOW_RELEVANCE = "LOW_RELEVANCE"
    UNASSESSED = "UNASSESSED"


# ── Reason Code Categories ───────────────────────────────────────────

class ReasonCategory:
    """Structured reason categories for a decision."""

    COMPENSATION = "compensation"
    MANDATORY_QUALIFICATION = "mandatory_qualification"
    PREFERRED_QUALIFICATION = "preferred_qualification"
    ESSENTIAL_CREDENTIAL = "essential_credential"
    LOCATION = "location"
    WORK_CONDITION = "work_condition"
    DUPLICATE_APPLICATION = "duplicate_application"
    INSUFFICIENT_DATA = "insufficient_data"


# ── Structured Reason ────────────────────────────────────────────────

class DecisionReason(StrictModel):
    """A single structured reason contributing to the decision."""

    model_config = StrictModel.model_config

    category: str = Field(
        description="Category of the reason (e.g. 'compensation')"
    )
    code: str = Field(
        description="Machine-readable reason code "
                    "(e.g. 'COMP_BELOW_MINIMUM')"
    )
    explanation: str = Field(
        description="Human-readable explanation"
    )


# ── Decision Result ─────────────────────────────────────────────────

class OpportunityDecision(StrictModel):
    """Complete opportunity decision combining disposition, priority,
    structured reasons, and clarification flags.

    Fields are independent:
    - opportunity_disposition ≠ qualification eligibility
    - candidacy_priority is advisory only
    - clarification flags indicate missing information
    """

    model_config = StrictModel.model_config

    opportunity_disposition: Literal["PURSUE", "REVIEW", "EXCLUDE"]
    candidacy_priority: Literal[
        "STRONG", "COMPETITIVE", "STRETCH", "LOW_RELEVANCE", "UNASSESSED"
    ]
    reasons: list[DecisionReason] = Field(default_factory=list)
    clarification_flags: dict[str, bool] = Field(default_factory=dict)
