"""httpx-based inference client for OpenAI-compatible API.

Implements CA-08: approved endpoint policy, bounded retries, no cloud fallback.
Implements M1.2: configurable model, endpoint, timeout, sampling parameters.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from src.config import _is_approved_endpoint, Settings

logger = logging.getLogger(__name__)


class InferenceError(Exception):
    """Base exception for inference failures."""


class InferenceConnectionError(InferenceError):
    """Connection to inference server failed."""


class InferenceTimeoutError(InferenceError):
    """Request timed out."""


class InferenceHTTPError(InferenceError):
    """HTTP error from inference server."""


class InferenceResponseError(InferenceError):
    """Malformed or invalid response from inference server."""


class InferenceClient:
    """Client for OpenAI-compatible inference server.

    Configurable model, endpoint, timeout, sampling parameters and retry limits.
    Uses approved endpoint policy. No cloud fallback.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        if settings is None:
            settings = Settings.from_env()
        self._validate_endpoint(settings.inference_base_url)
        self._settings = settings
        self._client: httpx.Client | None = None

    @staticmethod
    def _validate_endpoint(url: str) -> None:
        """Validate endpoint matches approved policy (CA-08)."""
        if not _is_approved_endpoint(url):
            raise ValueError(
                f"Inference endpoint not approved: {url}. "
                f"Only local endpoints are permitted (127.0.0.1, localhost, "
                f"192.168.x.x, 10.x.x.x, ::1)."
            )

    def _get_client(self) -> httpx.Client:
        """Get or create the HTTP client (connection pooling)."""
        if self._client is None:
            self._client = httpx.Client(
                base_url=self._settings.inference_base_url,
                timeout=self._settings.inference_timeout,
                headers={"Content-Type": "application/json"},
            )
        return self._client

    def close(self) -> None:
        """Close the HTTP client."""
        if self._client is not None:
            self._client.close()
            self._client = None

    def __enter__(self) -> "InferenceClient":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def connect(self) -> dict[str, Any]:
        """Verify server connectivity and model availability.

        Sends a minimal chat completion request to confirm the server
        is reachable and the configured model responds. This is separate
        from JSON generation testing (CA-11 fix).

        Returns:
            Parsed JSON response from the /chat/completions endpoint.

        Raises:
            InferenceConnectionError: If connection fails.
            InferenceTimeoutError: If request times out.
            InferenceHTTPError: If server returns HTTP error.
            InferenceResponseError: If response is malformed or model not found.
        """
        client = self._get_client()
        payload = {
            "model": self._settings.inference_model,
            "messages": [{"role": "user", "content": "ok"}],
            "max_tokens": 1,
        }

        last_error: Exception | None = None
        max_attempts = self._settings.max_retry_attempts + 1

        for attempt in range(1, max_attempts + 1):
            try:
                response = client.post("/chat/completions", json=payload)

                if response.status_code == 200:
                    data = response.json()
                    return data

                if response.status_code in (429, 500, 502, 503, 504):
                    wait_time = min(2 ** attempt, 10)
                    logger.warning(
                        "Server returned %d during connect check (attempt %d/%d), "
                        "retrying in %ds",
                        response.status_code,
                        attempt,
                        max_attempts,
                        wait_time,
                    )
                    time.sleep(wait_time)
                    continue

                raise InferenceHTTPError(
                    f"HTTP {response.status_code}: {response.text}"
                )

            except httpx.ConnectError as exc:
                last_error = InferenceConnectionError(
                    f"Cannot connect to inference server: {exc}"
                )
                logger.warning(
                    "Connection failed (attempt %d/%d)",
                    attempt,
                    max_attempts,
                )
            except httpx.TimeoutException as exc:
                last_error = InferenceTimeoutError(
                    f"Request timed out: {exc}"
                )
                logger.warning(
                    "Timeout (attempt %d/%d)",
                    attempt,
                    max_attempts,
                )

        raise last_error or InferenceError("Connect check failed after all retries")

    def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.2,
        max_tokens: int = 4096,
        response_format: dict | None = {"type": "json_object"},
    ) -> dict[str, Any]:
        """Send a generation request and return parsed JSON response.

        Args:
            prompt: The user prompt text.
            system_prompt: Optional system prompt.
            temperature: Sampling temperature (default 0.2).
            max_tokens: Maximum tokens in response.
            response_format: Force structured output format, or None
                for free-form text (e.g. connectivity checks).

        Returns:
            Parsed JSON response from the model.

        Raises:
            InferenceConnectionError: If connection fails.
            InferenceTimeoutError: If request times out.
            InferenceHTTPError: If server returns HTTP error.
            InferenceResponseError: If response is malformed or content is null.
        """
        client = self._get_client()
        payload = {
            "model": self._settings.inference_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format is not None:
            payload["response_format"] = response_format

        last_error: Exception | None = None
        max_attempts = self._settings.max_retry_attempts + 1  # initial + retries

        for attempt in range(1, max_attempts + 1):
            try:
                response = client.post("/chat/completions", json=payload)

                if response.status_code == 200:
                    data = response.json()

                    # Inspect finish_reason for early termination signals
                    finish_reason = (
                        data["choices"][0].get("finish_reason")
                        if data.get("choices")
                        else None
                    )

                    raw_content = (
                        data["choices"][0]["message"].get("content")
                        if data.get("choices")
                        else None
                    )

                    # Distinguish reasoning from final answer content
                    raw_content, was_empty = self._extract_final_content(
                        raw_content, finish_reason
                    )

                    return self._parse_json_response(
                        raw_content, finish_reason, was_empty
                    )

                # Retry on 429 (rate limit) and 5xx (server error)
                if response.status_code in (429, 500, 502, 503, 504):
                    wait_time = min(2 ** attempt, 10)
                    logger.warning(
                        "Server returned %d (attempt %d/%d), "
                        "retrying in %ds",
                        response.status_code,
                        attempt,
                        max_attempts,
                        wait_time,
                    )
                    time.sleep(wait_time)
                    continue

                # Non-retryable error
                raise InferenceHTTPError(
                    f"HTTP {response.status_code}: {response.text}"
                )

            except httpx.ConnectError as exc:
                last_error = InferenceConnectionError(
                    f"Cannot connect to inference server: {exc}"
                )
                logger.warning(
                    "Connection failed (attempt %d/%d)",
                    attempt,
                    max_attempts,
                )
            except httpx.TimeoutException as exc:
                last_error = InferenceTimeoutError(
                    f"Request timed out: {exc}"
                )
                logger.warning(
                    "Timeout (attempt %d/%d)",
                    attempt,
                    max_attempts,
                )

        raise last_error or InferenceError("Request failed after all retries")

    def _extract_final_content(
        self,
        content: Any,
        finish_reason: str | None,
    ) -> tuple[str | None, bool]:
        """Extract the final answer from model response content.

        Some models (e.g. reasoning models) return structured content
        with reasoning blocks followed by a final answer. This method
        extracts the final answer when available.

        Also handles edge cases: null content, empty content, and
        non-string content types.

        Returns:
            Tuple of (extracted_content, was_empty).
            was_empty=True when the original content was non-null but empty.
        """
        if content is None:
            return None, False

        if not isinstance(content, str):
            logger.warning(
                "Unexpected content type %s from model; "
                "converting to string",
                type(content).__name__,
            )
            content = str(content)

        if not content.strip():
            logger.warning("Model returned empty content (finish_reason=%s)", finish_reason)
            return None, True

        return content, False

    def _parse_json_response(
        self,
        content: str | None,
        finish_reason: str | None = None,
        was_empty: bool = False,
    ) -> dict[str, Any]:
        """Parse and validate JSON content from model response.

        Args:
            content: Raw text content from the model response.
            finish_reason: The finish_reason from the API response,
                used for diagnostic messages.
            was_empty: True if the original content was non-null but empty.

        Returns:
            Parsed dictionary.

        Raises:
            InferenceResponseError: If content is null, empty, or not valid JSON.
        """
        import json

        if was_empty:
            raise InferenceResponseError(
                "Model returned empty content. "
                f"finish_reason={finish_reason}."
            )

        if content is None:
            raise InferenceResponseError(
                "Model returned null content. "
                f"finish_reason={finish_reason}. "
                "The model produced no output text."
            )

        try:
            parsed = json.loads(content)
        except (json.JSONDecodeError, TypeError) as exc:
            raise InferenceResponseError(
                f"Malformed response: {exc}. "
                f"finish_reason={finish_reason}. "
                f"Content preview: {content[:200]}"
            ) from exc

        if not isinstance(parsed, dict):
            raise InferenceResponseError(
                f"Expected JSON object, got {type(parsed).__name__}. "
                f"finish_reason={finish_reason}. "
                f"Content preview: {str(content)[:200]}"
            )

        return parsed
