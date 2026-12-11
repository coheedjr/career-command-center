"""Persistent storage for Career Command Center.

Implements Milestone 1.5: SQLite-based storage for jobs, job sources,
opportunity decisions, applications, and discovery runs.

Provides:
  - Repeatable database initialization with schema versioning.
  - Insert-or-update job ingestion with deterministic deduplication.
  - Opportunity decision persistence with evaluation history.
  - Application lifecycle storage.
  - Discovery run recording.
  - Prior-application detection for the decision engine.
"""

from __future__ import annotations

from src.storage.database import StorageEngine
from src.storage.records import (
    CanonicalJob,
    JobSource,
    OpportunityDecisionRecord,
    ApplicationRecord,
    DiscoveryRun,
)

__all__ = [
    "StorageEngine",
    # Records
    "CanonicalJob",
    "JobSource",
    "OpportunityDecisionRecord",
    "ApplicationRecord",
    "DiscoveryRun",
]
