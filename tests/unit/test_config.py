"""Tests for configuration and environment handling.

Tests:
  CA-08: validates inference settings, timeouts, retries, scoring weights,
         approved endpoint policy, finite positive weights
"""

from __future__ import annotations

import os
import sys

import pytest

from src.config import Settings, _is_approved_endpoint


class TestEndpointApprovalCA08:
    """CA-08: approved endpoint policy prevents cloud fallback."""

    def test_localhost_allowed(self) -> None:
        assert _is_approved_endpoint("http://127.0.0.1:18111/v1") is True
        assert _is_approved_endpoint("http://localhost:8080/v1") is True

    def test_private_lan_allowed(self) -> None:
        assert _is_approved_endpoint("http://192.168.1.10:8000/v1") is True
        assert _is_approved_endpoint("http://10.0.0.5:8000/v1") is True

    def test_external_endpoint_rejected(self) -> None:
        assert _is_approved_endpoint("https://api.openai.com/v1") is False
        assert _is_approved_endpoint("http://example.com/model") is False
        assert _is_approved_endpoint("https://ollama:11434/v1") is False

    def test_empty_url_rejected(self) -> None:
        assert _is_approved_endpoint("") is False


class TestSettingsFromEnv:
    """Test that Settings loads from environment variables correctly."""

    def test_default_values(self) -> None:
        """Without environment variables, defaults are used."""
        keys_to_clear = [k for k in os.environ if k.startswith("CCC_")]
        for k in keys_to_clear:
            del os.environ[k]

        s = Settings.from_env()
        assert s.inference_base_url == "http://127.0.0.1:18111/v1"
        assert s.inference_timeout == 120
        assert s.mandatory_weight == 2.0
        assert s.preferred_weight == 1.0
        assert s.max_retry_attempts == 1

    def test_custom_api_url(self) -> None:
        os.environ["CCC_INFERENCE_BASE_URL"] = "http://localhost:8000/v1"
        try:
            s = Settings.from_env()
            assert s.inference_base_url == "http://localhost:8000/v1"
        finally:
            del os.environ["CCC_INFERENCE_BASE_URL"]

    def test_custom_weights(self) -> None:
        os.environ["CCC_MANDATORY_WEIGHT"] = "3.0"
        os.environ["CCC_PREFERRED_WEIGHT"] = "1.5"
        try:
            s = Settings.from_env()
            assert s.mandatory_weight == 3.0
            assert s.preferred_weight == 1.5
        finally:
            del os.environ["CCC_MANDATORY_WEIGHT"]
            del os.environ["CCC_PREFERRED_WEIGHT"]

    def test_unapproved_endpoint_raises(self) -> None:
        """CA-08: external endpoint raises ValueError."""
        os.environ["CCC_INFERENCE_BASE_URL"] = "https://api.openai.com/v1"
        try:
            with pytest.raises(ValueError) as exc_info:
                Settings.from_env()
            assert "unapproved endpoint" in str(exc_info.value).lower()
        finally:
            del os.environ["CCC_INFERENCE_BASE_URL"]

    def test_external_lan_endpoint_rejected(self) -> None:
        """Non-localhost, non-private endpoints are rejected."""
        os.environ["CCC_INFERENCE_BASE_URL"] = "http://server.local:8000/v1"
        try:
            with pytest.raises(ValueError):
                Settings.from_env()
        finally:
            del os.environ["CCC_INFERENCE_BASE_URL"]

    def test_settings_is_frozen(self) -> None:
        """Settings is a frozen dataclass."""
        s = Settings.from_env()
        with pytest.raises(Exception):
            s.inference_timeout = 120


class TestSettingsValidation:
    """CA-08: validate weights are finite and positive, timeouts non-negative."""

    def test_zero_timeout_allowed(self) -> None:
        """Timeout of 0 is valid (no timeout limit)."""
        os.environ["CCC_INFERENCE_TIMEOUT"] = "0"
        try:
            s = Settings.from_env()
            assert s.inference_timeout == 0
        finally:
            del os.environ["CCC_INFERENCE_TIMEOUT"]

    def test_negative_timeout_rejected(self) -> None:
        """Negative timeout is rejected."""
        os.environ["CCC_INFERENCE_TIMEOUT"] = "-1"
        try:
            with pytest.raises(ValueError):
                Settings.from_env()
        finally:
            del os.environ["CCC_INFERENCE_TIMEOUT"]

    def test_zero_weight_rejected(self) -> None:
        """Weight must be > 0."""
        os.environ["CCC_MANDATORY_WEIGHT"] = "0"
        try:
            with pytest.raises(ValueError):
                Settings.from_env()
        finally:
            del os.environ["CCC_MANDATORY_WEIGHT"]

    def test_negative_weight_rejected(self) -> None:
        """Weight must be > 0."""
        os.environ["CCC_MANDATORY_WEIGHT"] = "-1.0"
        try:
            with pytest.raises(ValueError):
                Settings.from_env()
        finally:
            del os.environ["CCC_MANDATORY_WEIGHT"]

    def test_infinity_weight_rejected(self) -> None:
        """Infinity is not a valid weight (finite check)."""
        os.environ["CCC_MANDATORY_WEIGHT"] = "inf"
        try:
            with pytest.raises(ValueError):
                Settings.from_env()
        finally:
            del os.environ["CCC_MANDATORY_WEIGHT"]
