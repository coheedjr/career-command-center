"""Screening result models and orchestration for Milestone 2.2-2.3.

This module re-exports from src.models.screening and src.evaluation.screening
to provide a clean public API for the CLI and any external consumers.
"""

from __future__ import annotations

from src.models.screening import (
    CompletenessResult,
    OpportunityListItem,
    RelevanceResult,
    ScreeningJobResult,
    ScreeningSummary,
)
from src.evaluation.description import assess_completeness
from src.evaluation.relevance import assess_relevance
from src.evaluation.screening import (
    _compute_data_hash,
    _compute_evaluation_fingerprint,
    list_opportunities,
    screen_jobs,
)

__all__ = [
    "assess_completeness",
    "assess_relevance",
    "list_opportunities",
    "screen_jobs",
    # Models
    "CompletenessResult",
    "OpportunityListItem",
    "RelevanceResult",
    "ScreeningJobResult",
    "ScreeningSummary",
]
