"""Source-specific error types for controlled error handling.

All discovery errors derive from DiscoveryError so that callers
can catch a single exception type and decide how to proceed.
"""

from __future__ import annotations


class DiscoveryError(Exception):
    """Base exception for all discovery-related errors."""


class DiscoveryAdapterError(DiscoveryError):
    """Error specific to a discovery adapter."""


class DiscoveryHTTPError(DiscoveryError):
    """HTTP error from an external discovery endpoint."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class DiscoveryTimeoutError(DiscoveryError):
    """Request timed out."""


class DiscoveryConnectionError(DiscoveryError):
    """Connection to discovery endpoint failed."""


class DiscoveryRateLimitError(DiscoveryError):
    """Source returned a rate-limit response (HTTP 429)."""
