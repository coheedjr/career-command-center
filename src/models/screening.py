"""Pydantic schemas for screening pipeline results.

Implements Milestone 2.2-2.3: screening result models for preliminary
relevance assessment, description completeness, and screening summaries.

These models complement the existing evaluation and decision models by
providing lightweight deterministic pre-screening outputs that feed
into the existing two-stage evaluation pipeline.

Processing status vs. opportunity disposition:
- Disposition: PURSUE / REVIEW / EXCLUDE (OpportunityDecision)
- Processing status: NEEDS_EVAL / EVALUATED / DEFERRED / NEEDS_ENRICHMENT / FAILED
  (operational states that do not represent completed qualification assessments)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import Field

from src.models.base import StrictModel


# ── Preliminary Relevance ──────────────────────────────────────────────

class RelevanceResult(StrictModel):
    """Result from deterministic preliminary relevance screening.

    This is an inexpensive, explainable classification applied before
    the AI evaluation pipeline. It does not replace or duplicate the
    existing OpportunityDecision engine.

    Low relevance is advisory only — it never results in EXCLUDE
    disposition and never terminates evaluation of other jobs.
    """

    model_config = StrictModel.model_config

    classification: Literal[
        "HIGH_RELEVANCE",
        "POTENTIAL_RELEVANCE",
        "LOW_RELEVANCE",
        "UNASSESSED",
    ] = Field(
        description="Preliminary relevance classification",
    )
    reasons: list[str] = Field(
        default_factory=list,
        description="Human-readable explanations for the classification",
    )
    matched_role_families: list[str] = Field(
        default_factory=list,
        description="Role families matched in the job title/description",
    )
    matched_job_titles: list[str] = Field(
        default_factory=list,
        description="Specific job titles matched",
    )
    matched_keywords: list[str] = Field(
        default_factory=list,
        description="Search keywords that matched",
    )
    excluded_keywords_hit: list[str] = Field(
        default_factory=list,
        description="Excluded keywords that matched (advisory only)",
    )
    is_internship: bool = Field(
        default=False,
        description="Whether the role is an internship (never HIGH_RELEVANCE)",
    )
    is_ambiguous: bool = Field(
        default=False,
        description="Whether the title is ambiguous and should remain inspectable",
    )


# ── Description Completeness ──────────────────────────────────────────

class CompletenessResult(StrictModel):
    """Result from description completeness assessment.

    Determines whether the description contains sufficient responsibilities
    and qualification information to perform meaningful evaluation.

    Does not require compensation, location, work arrangement, explicit
    section headings, or an arbitrary number of bullet points.

    Jobs with insufficient descriptions are preserved, marked as requiring
    enrichment, and deferred from full qualification evaluation by default.
    """

    model_config = StrictModel.model_config

    status: Literal[
        "COMPLETE",
        "PARTIAL",
        "SUMMARY_ONLY",
        "MISSING",
        "UNASSESSED",
    ] = Field(
        description="Description completeness status",
    )
    has_requirements_section: bool = False
    has_sufficient_qualification_info: bool = False
    has_compensation: bool = False
    has_location: bool = False
    has_work_arrangement: bool = False
    requirement_count: int = 0
    character_count: int = 0
    enrichment_required: bool = False
    notes: str = ""


# ── Screening Result ──────────────────────────────────────────────────

class ScreeningJobResult(StrictModel):
    """Complete screening result for a single canonical job."""

    model_config = StrictModel.model_config

    canonical_job_id: str = Field(
        ... ,
        min_length=1,
        description="Canonical job identifier from storage",
    )
    employer: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    location: str | None = Field(default=None)
    work_arrangement: str | None = Field(default=None)
    source_url: str | None = Field(default=None)
    employer_application_url: str | None = Field(default=None)
    relevance: RelevanceResult
    completeness: CompletenessResult
    disposition: str | None = Field(
        default=None,
        description="Latest opportunity disposition (PURSUE/REVIEW/EXCLUDE) or None",
    )
    priority: str | None = Field(
        default=None,
        description="Candidacy priority from the latest decision",
    )
    # Processing status (operational, not opportunity disposition)
    processing_status: str | None = Field(
        default=None,
        description="NEEDS_EVAL / EVALUATED / DEFERRED / NEEDS_ENRICHMENT / FAILED",
    )
    evaluation_error: str | None = Field(
        default=None,
        description="Error message if AI evaluation failed",
    )
    content_fingerprint: str | None = Field(
        default=None,
        description="Content fingerprint for change detection",
    )
    last_evaluated: str | None = Field(
        default=None,
        description="ISO timestamp of last successful evaluation",
    )
    evaluation_stale: bool = Field(
        default=False,
        description="Whether the stored decision may be stale (re-evaluation failed)",
    )


# ── Screening Summary ─────────────────────────────────────────────────

from dataclasses import dataclass, field as dc_field


@dataclass
class ScreeningSummary:
    """Aggregate results for a screening run."""

    total_jobs: int = 0
    high_relevance: int = 0
    potential_relevance: int = 0
    low_relevance: int = 0
    unassessed: int = 0
    evaluations_run: int = 0
    evaluations_failed: int = 0
    evaluations_skipped: int = 0  # unchanged fingerprint, no re-eval
    evaluations_deferred: int = 0  # insufficient description → NEEDS_ENRICHMENT
    decisions_stored: int = 0
    errors: list[str] = dc_field(default_factory=list)

    def to_output_lines(self) -> list[str]:
        """Format the summary for CLI output."""
        lines = [
            f"  Total jobs screened:     {self.total_jobs}",
            f"  HIGH relevance:          {self.high_relevance}",
            f"  POTENTIAL relevance:     {self.potential_relevance}",
            f"  LOW relevance:           {self.low_relevance}",
            f"  UNASSESSED:              {self.unassessed}",
            f"  Evaluations run:         {self.evaluations_run}",
            f"  Evaluations skipped:     {self.evaluations_skipped}",
            f"  Evaluations failed:      {self.evaluations_failed}",
            f"  Deferred (enrichment):   {self.evaluations_deferred}",
            f"  Decisions stored:        {self.decisions_stored}",
        ]
        if self.errors:
            lines.append(f"  Errors: {len(self.errors)}")
            for err in self.errors:
                lines.append(f"    - {err}")
        return lines


# ── Opportunity Listing Result ────────────────────────────────────────

class OpportunityListItem(StrictModel):
    """Single item in the opportunity list output.

    Used by the ``ccc opportunities`` CLI command to display actionable
    opportunities with their latest valid evaluation.
    """

    model_config = StrictModel.model_config

    canonical_job_id: str = Field(..., min_length=1)
    employer: str
    title: str
    location: str | None = None
    compensation: str | None = None
    disposition: str = Field(
        default="NEEDS_EVAL",
        description="PURSUE / REVIEW / EXCLUDE / NEEDS_EVAL / NEEDS_ENRICHMENT / FAILED",
    )
    priority: str = Field(
        default="UNASSESSED",
        description="STRONG / COMPETITIVE / STRETCH / LOW_RELEVANCE / UNASSESSED / FAILED",
    )
    processing_status: str | None = Field(
        default=None,
        description="EVALUATED / NEEDS_EVAL / DEFERRED / NEEDS_ENRICHMENT / FAILED",
    )
    qualification_gaps: list[str] = Field(default_factory=list)
    clarification_flags: dict[str, bool] = Field(default_factory=dict)
    source_url: str | None = None
    last_evaluated: str | None = None
    relevance_classification: str | None = None
    completeness_status: str | None = None
    evaluation_stale: bool = Field(
        default=False,
        description="Whether the stored decision may be stale",
    )
    previously_applied: bool = Field(
        default=False,
        description="Whether the candidate has already applied to this job",
    )
