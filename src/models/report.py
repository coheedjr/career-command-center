"""Pydantic schemas for report output.

Implements CA-01: StrictModel base with extra="forbid".
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from src.models.base import StrictModel


class ReportSection(StrictModel):
    """A named section of a generated report."""

    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)


class Recommendation(StrictModel):
    """A single actionable recommendation."""

    priority: Literal["high", "medium", "low"]
    text: str = Field(..., min_length=1)
    source_reference: str | None = Field(
        default=None,
        description="Reference to the qualification or gap driving this recommendation",
    )


class GeneratedAsset(StrictModel):
    """A generated document (resume or cover letter)."""

    asset_type: Literal["resume", "cover_letter"]
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)
    job_reference: str | None = Field(
        default=None,
        description="Reference to the job being applied for",
    )
