"""Pydantic models for persistent storage records.

Implements:
  - CanonicalJob: the stable job identity.
  - JobSource: provenance from a specific discovery source.
  - OpportunityDecisionRecord: persisted decision with history.
  - ApplicationRecord: application lifecycle status.
  - DiscoveryRun: metadata about automated discovery runs.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from src.models.base import StrictModel
from src.models.decision import DecisionReason


# ── Canonical Job ─────────────────────────────────────────────────────

class CanonicalJob(StrictModel):
    """A stable, canonical representation of a job opportunity."""

    model_config = StrictModel.model_config

    canonical_id: str = Field(
        ...,
        min_length=1,
        description="Stable canonical identifier for this job",
    )
    employer: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    location: str | None = Field(default=None)
    work_arrangement: str | None = Field(default=None)
    original_posting_text: str = Field(default="")
    compensation_json: str | None = Field(default=None)
    employer_requisition_id: str | None = Field(default=None)
    posting_status: str = Field(default="discovered")
    first_discovered_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    last_seen_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


# ── Job Source ────────────────────────────────────────────────────────

class JobSource(StrictModel):
    """Provenance record linking a canonical job to its discovery source."""

    model_config = StrictModel.model_config

    canonical_job_id: str = Field(
        ...,
        min_length=1,
        description="Reference to the canonical job",
    )
    source_id: str = Field(..., min_length=1)
    external_posting_id: str | None = Field(default=None)
    original_source_url: str | None = Field(default=None)
    employer_application_url: str | None = Field(default=None)
    first_discovered_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    last_seen_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


# ── Opportunity Decision Record ──────────────────────────────────────

class OpportunityDecisionRecord(StrictModel):
    """Persisted opportunity decision with evaluation history.

    Uses a hybrid approach: relational columns for frequently queried
    fields, plus a JSON blob for the complete OpportunityDecision payload.
    Evaluation history is preserved — new decisions append to the history.
    """

    model_config = StrictModel.model_config

    decision_id: str = Field(..., min_length=1)
    canonical_job_id: str = Field(..., min_length=1)
    evaluation_timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    opportunity_disposition: str = Field(
        description="PURSUE, REVIEW, or EXCLUDE"
    )
    candidacy_priority: str = Field(
        description="STRONG, COMPETITIVE, STRETCH, LOW_RELEVANCE, UNASSESSED"
    )
    decision_json: str = Field(
        default="",
        description="Complete OpportunityDecision model as JSON",
    )
    reasons_json: str | None = Field(
        default=None,
        description="Structured reasons as JSON array",
    )
    clarification_flags: dict[str, bool] = Field(default_factory=dict)


# ── Application Record ────────────────────────────────────────────────

class ApplicationRecord(StrictModel):
    """Application lifecycle storage.

    Stores only operational status — does not grant Gate 1 or Gate 2 approval.
    """

    model_config = StrictModel.model_config

    application_id: str = Field(..., min_length=1)
    canonical_job_id: str = Field(..., min_length=1)
    status: str = Field(
        default="queued",
        description="Application lifecycle status",
    )
    first_seen_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    last_updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    confirmed_prior_application: bool = Field(
        default=False,
        description="Whether the candidate has previously applied to this job",
    )
    submission_confirmed: bool | None = Field(
        default=None,
        description="True, False, or None (uncertain)",
    )


# ── Discovery Run ─────────────────────────────────────────────────────

class DiscoveryRun(StrictModel):
    """Metadata about an automated discovery run.

    Discovery runs record what was attempted, not the actual external
    requests. No live discovery implementation in this milestone.
    """

    model_config = StrictModel.model_config

    run_id: str = Field(..., min_length=1)
    source_id: str = Field(..., min_length=1)
    search_query: str | None = Field(default=None)
    started_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    completed_at: datetime | None = Field(default=None)
    status: str = Field(
        default="running",
        description="running, completed, failed",
    )
    discovered_count: int = Field(default=0, ge=0)
    imported_count: int = Field(default=0, ge=0)
    error_summary: str | None = Field(default=None)
