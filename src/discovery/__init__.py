"""Package initialization for the discovery module.

Implements Milestone 2.1: First Live Automated Job Discovery Integration.

Provides:
  - DiscoverySource adapter interface.
  - DiscoveryRunConfig model.
  - DiscoveredJobRecord model.
  - Discovery orchestration engine.
"""

from __future__ import annotations

from src.discovery.base import DiscoverySource
from src.discovery.engine import (
    DiscoveryConfig,
    DiscoveryEngine,
    DiscoverySummary,
    DiscoverySourceConfig,
)
from src.discovery.exceptions import (
    DiscoveryError,
    DiscoveryHTTPError,
    DiscoveryTimeoutError,
    DiscoveryConnectionError,
    DiscoveryRateLimitError,
    DiscoveryAdapterError,
)

__all__ = [
    # Adapter interface
    "DiscoverySource",
    # Configuration
    "DiscoveryConfig",
    "DiscoverySourceConfig",
    # Orchestration
    "DiscoveryEngine",
    "DiscoverySummary",
    # Errors
    "DiscoveryError",
    "DiscoveryHTTPError",
    "DiscoveryTimeoutError",
    "DiscoveryConnectionError",
    "DiscoveryRateLimitError",
    "DiscoveryAdapterError",
]
