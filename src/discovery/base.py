"""Discovery adapter interface for automated job discovery.

Defines the minimal, reusable interface that all discovery adapters
must implement.  Designed to be small and derive requirements from
the actual first integration (Greenhouse Job Board API).

No speculative plugin infrastructure — just a clean protocol.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from src.discovery.exceptions import DiscoveryAdapterError


class DiscoverySource(ABC):
    """Interface for automated job discovery sources.

    Each adapter knows how to fetch, normalize, and return job
    postings from a specific source (e.g. Greenhouse, LinkedIn).
    """

    @property
    @abstractmethod
    def source_id(self) -> str:
        """Unique identifier for this source (e.g. 'greenhouse')."""

    @property
    @abstractmethod
    def adapter_name(self) -> str:
        """Human-readable adapter name (e.g. 'Greenhouse Job Board')."""

    @abstractmethod
    def fetch_jobs(
        self,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch published job postings from this source.

        Args:
            limit: Optional maximum number of postings to return.

        Returns:
            List of normalized job records.  Each record is a dict with:
              - source_id (str)
              - external_posting_id (str | None)
              - employer_requisition_id (str | None)
              - employer (str)
              - title (str)
              - location (str | None)
              - work_arrangement (str | None)
              - compensation (dict | None)
              - original_posting_text (str)
              - original_source_url (str | None)
              - employer_application_url (str | None)
              - discovered_at (str | None)

        Raises:
            DiscoveryAdapterError: On adapter-specific failures.
        """
