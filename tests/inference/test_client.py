"""Tests for the inference client."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.config import Settings
from src.inference.client import (
    InferenceClient,
    InferenceConnectionError,
    InferenceError,
    InferenceHTTPError,
    InferenceResponseError,
    InferenceTimeoutError,
)


class TestEndpointApproval:
    """Test endpoint approval policy (CA-08)."""

    def test_localhost_allowed(self) -> None:
        """Localhost endpoints are approved."""
        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        client = InferenceClient(s)
        client.close()

    def test_localhost_named_allowed(self) -> None:
        """Named localhost is approved."""
        s = Settings(
            inference_base_url="http://localhost:8000/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        client = InferenceClient(s)
        client.close()

    def test_private_lan_allowed(self) -> None:
        """Private LAN endpoints are approved."""
        s = Settings(
            inference_base_url="http://192.168.1.10:8000/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        client = InferenceClient(s)
        client.close()

    def test_external_endpoint_rejected(self) -> None:
        """External endpoints are rejected."""
        s = Settings(
            inference_base_url="http://api.openai.com/v1",
            inference_timeout=60,
            inference_model="gpt-4",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with pytest.raises(ValueError, match="not approved"):
            InferenceClient(s)

    def test_unnamed_server_rejected(self) -> None:
        """Non-localhost, non-private LAN endpoints are rejected."""
        s = Settings(
            inference_base_url="http://server.local:8000/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with pytest.raises(ValueError, match="not approved"):
            InferenceClient(s)


class TestClientGenerate:
    """Test client.generate with mocked HTTP responses."""

    def test_successful_generation(self) -> None:
        """A successful JSON response is returned."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [
                {"message": {"content": '{"title": "Test", "company": "Co"}'}}
            ]
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                result = client.generate(
                    prompt="Test prompt",
                    system_prompt="System prompt",
                    temperature=0.2,
                    max_tokens=1024,
                )
                assert result == {"title": "Test", "company": "Co"}

    def test_malformed_json_raises(self) -> None:
        """Malformed JSON raises InferenceResponseError."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [
                {"message": {"content": "not valid json at all"}}
            ]
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceResponseError):
                    client.generate(prompt="Test")

    def test_http_error_raises(self) -> None:
        """HTTP 400 raises InferenceHTTPError."""
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.text = "Bad Request"

        mock_client = MagicMock()
        mock_client.post.return_value = mock_response

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceHTTPError):
                    client.generate(prompt="Test")

    def test_connection_error_raises(self) -> None:
        """Connection error raises InferenceConnectionError."""
        import httpx

        mock_client = MagicMock()
        mock_client.post.side_effect = httpx.ConnectError("Connection refused")

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceConnectionError):
                    client.generate(prompt="Test")

    def test_timeout_error_raises(self) -> None:
        """Timeout error raises InferenceTimeoutError."""
        import httpx

        mock_client = MagicMock()
        mock_client.post.side_effect = httpx.TimeoutException("Timeout")

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceTimeoutError):
                    client.generate(prompt="Test")

    def test_retry_on_server_error(self) -> None:
        """Server errors trigger retries and eventually fail."""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "Server Error"

        mock_client = MagicMock()
        mock_client.post.side_effect = [mock_response, mock_response]

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,  # 2 total attempts
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceError):
                    client.generate(prompt="Test")

    def test_context_manager_closes_client(self) -> None:
        """Context manager closes the client on exit."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{"message": {"content": '{"ok": true}'}}]
        }
        mock_client_instance = MagicMock()
        mock_client_instance.post.return_value = mock_response

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client_instance):
            with InferenceClient(s) as client:
                client.generate(prompt="Test")  # trigger client creation
            mock_client_instance.close.assert_called_once()

    def test_retry_count_is_exact(self) -> None:
        """Retry limit is enforced: exactly max_attempts total calls."""
        mock_response = MagicMock()
        mock_response.status_code = 503
        mock_response.text = "Service Unavailable"

        mock_client = MagicMock()
        mock_client.post.side_effect = [mock_response, mock_response, mock_response]

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,  # 2 total attempts
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceError):
                    client.generate(prompt="Test")
            # Should have been called exactly 2 times (1 initial + 1 retry)
            assert mock_client.post.call_count == 2

    def test_rate_limit_triggers_retry(self) -> None:
        """HTTP 429 rate limit triggers retry."""
        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.text = "Rate Limited"

        mock_client = MagicMock()
        mock_client.post.side_effect = [mock_response, mock_response]

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceError):
                    client.generate(prompt="Test")
            assert mock_client.post.call_count == 2

    def test_no_fallback_to_other_endpoint(self) -> None:
        """No fallback to any other endpoint occurs on failure.

        Each attempt reuses the same client with the same base URL.
        """
        mock_response = MagicMock()
        mock_response.status_code = 502
        mock_response.text = "Bad Gateway"

        mock_client = MagicMock()
        mock_client.post.side_effect = [mock_response, mock_response]

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceError):
                    client.generate(prompt="Test")
            # Verify the client was used exactly twice — no new client created
            # for a different endpoint
            assert mock_client.post.call_count == 2

    def test_valid_response_after_retry_succeeds(self) -> None:
        """If a retry succeeds, the valid response is returned."""
        mock_error = MagicMock()
        mock_error.status_code = 503
        mock_error.text = "Service Unavailable"

        mock_success = MagicMock()
        mock_success.status_code = 200
        mock_success.json.return_value = {
            "choices": [{"message": {"content": '{"ok": true}'}}]
        }

        mock_client = MagicMock()
        mock_client.post.side_effect = [mock_error, mock_success]

        s = Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                result = client.generate(prompt="Test")
                assert result == {"ok": True}
            # One error attempt + one success = 2 total
            assert mock_client.post.call_count == 2
