"""Configuration and environment variable handling.

Implements CA-08: validates inference settings, timeouts, retries,
scoring weights, and approved endpoint policy.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field


# Approved inference endpoint patterns (CA-08: prevent accidental cloud fallback)
_APPROVED_ENDPOINT_PATTERNS: tuple[str, ...] = (
    r"^https?://127\.0\.0\.1:",      # localhost
    r"^https?://192\.168\.",          # private LAN
    r"^https?://10\.",                 # private LAN
    r"^https?://localhost:",          # named localhost
    r"^https?://\[::1\]:",            # IPv6 localhost
)

# Pattern to match any approved endpoint
_APPROVED_ENDPOINT_RE = re.compile(
    "|".join(f"(?:{p})" for p in _APPROVED_ENDPOINT_PATTERNS)
)


def _is_approved_endpoint(url: str) -> bool:
    """Check if a URL matches an approved local endpoint pattern.

    Implements CA-08: prevents accidental use of external inference providers.
    """
    if not url:
        return False
    return bool(_APPROVED_ENDPOINT_RE.search(url))


def _validate_positive_finite(value: float, name: str) -> float:
    """Validate that a value is positive and finite.

    Implements CA-08: weights must be finite and positive.
    """
    if not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {type(value).__name__}")
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"{name} must be finite, got {value}")
    if value <= 0:
        raise ValueError(f"{name} must be positive, got {value}")
    return float(value)


def _validate_non_negative_int(value: int, name: str) -> int:
    """Validate that a value is a non-negative integer."""
    if not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{name} must be non-negative, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    """Application settings with validation.

    Implements CA-08: validates all inference and scoring parameters.
    """

    # Inference server
    inference_base_url: str
    inference_timeout: int
    inference_model: str

    # Scoring (defaults — may be overridden by user preference file)
    mandatory_weight: float
    preferred_weight: float

    # Validation
    max_retry_attempts: int

    @classmethod
    def from_env(cls) -> Settings:
        """Load settings from environment variables with safe defaults.

        All values are validated during construction.
        """
        raw_url = os.environ.get(
            "CCC_INFERENCE_BASE_URL",
            "http://127.0.0.1:18111/v1",
        )
        # CA-08: prevent accidental cloud fallback
        if raw_url and not _is_approved_endpoint(raw_url):
            raise ValueError(
                f"CCC_INFERENCE_BASE_URL points to an unapproved endpoint: {raw_url}. "
                f"Only local endpoints (127.0.0.1, localhost, 192.168.x.x, 10.x.x.x) "
                f"are permitted to prevent accidental cloud inference."
            )

        raw_timeout = os.environ.get("CCC_INFERENCE_TIMEOUT", "120")
        raw_model = os.environ.get("CCC_INFERENCE_MODEL", "qwen36")
        raw_mandatory_weight = os.environ.get("CCC_MANDATORY_WEIGHT", "2.0")
        raw_preferred_weight = os.environ.get("CCC_PREFERRED_WEIGHT", "1.0")
        raw_retries = os.environ.get("CCC_MAX_RETRY_ATTEMPTS", "1")

        return cls(
            inference_base_url=raw_url,
            inference_timeout=_validate_non_negative_int(
                int(raw_timeout), "CCC_INFERENCE_TIMEOUT"
            ),
            inference_model=raw_model if raw_model else "qwen36",
            mandatory_weight=_validate_positive_finite(
                float(raw_mandatory_weight), "CCC_MANDATORY_WEIGHT"
            ),
            preferred_weight=_validate_positive_finite(
                float(raw_preferred_weight), "CCC_PREFERRED_WEIGHT"
            ),
            max_retry_attempts=_validate_non_negative_int(
                int(raw_retries), "CCC_MAX_RETRY_ATTEMPTS"
            ),
        )
