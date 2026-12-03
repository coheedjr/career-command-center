"""Smoke test for live inference server.

This test requires a running inference server at the configured endpoint.
Run only when a live server is available:

    pytest tests/pipeline/test_live.py -v

Or set CCC_SKIP_LIVE_TESTS=1 to skip.
"""

from __future__ import annotations

import socket

import pytest


def _has_server() -> bool:
    """Check if the configured inference server is reachable."""
    try:
        from src.config import Settings
        settings = Settings.from_env()
        from urllib.parse import urlparse
        parsed = urlparse(settings.inference_base_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 8000
        with socket.create_connection((host, port), timeout=2) as _:
            return True
    except (OSError, ValueError, ImportError):
        return False


@pytest.mark.skipif(
    not _has_server(),
    reason="No inference server available",
)
@pytest.mark.skipif(
    __import__("os").environ.get("CCC_SKIP_LIVE_TESTS") == "1",
    reason="Skipped by CCC_SKIP_LIVE_TESTS",
)
class TestLiveInference:
    """Smoke tests against a live inference server.

    These tests require a running OpenAI-compatible inference server.
    """

    def test_server_connects(self) -> None:
        """Verify the inference server is reachable using /chat/completions.

        This is a basic endpoint connectivity check — no JSON generation,
        no prompt injection, no token budget constraints.
        Separate from JSON generation smoke test (CA-11 fix).
        """
        from src.config import Settings
        from src.inference.client import InferenceClient

        settings = Settings.from_env()
        with InferenceClient(settings) as client:
            # Send a minimal model-lookup request (no response_format,
            # reasonable token budget). We verify the server responds
            # with structured data and no crash.
            result = client.connect()
            # A successful connection returns the server's metadata
            assert isinstance(result, dict)

    def test_json_generation_smoke(self) -> None:
        """Verify the model can generate a valid JSON object.

        This tests actual structured output generation with a
        reasonable token budget and explicit response_format.
        max_tokens must be large enough for the model to produce
        valid JSON plus any reasoning tokens (CA-11 fix).
        """
        from src.config import Settings
        from src.inference.client import InferenceClient

        settings = Settings.from_env()
        with InferenceClient(settings) as client:
            result = client.generate(
                prompt="Respond with a JSON object with a single key 'status' "
                       "and value 'ok'. Do not include any other text.",
                system_prompt="You are a test responder. Return ONLY JSON.",
                temperature=0.1,
                max_tokens=2048,
                response_format={"type": "json_object"},
            )
            # Verify we got a valid dict with the expected key
            assert isinstance(result, dict)
            assert "status" in result
            assert result["status"] == "ok"

    def test_stage1_extraction(self, sample_job_path) -> None:
        """Verify Stage 1 extraction works with a real server."""
        from src.config import Settings
        from src.inference.client import InferenceClient
        from src.evaluation.extract import extract_requirements
        from src.loader import load_job_description

        # Use a longer timeout for structured JSON generation.
        # The default 60s can be too short when the model generates
        # reasoning tokens before the final JSON (CA-11 context).
        settings = Settings.from_env()
        settings = Settings(
            inference_base_url=settings.inference_base_url,
            inference_timeout=120,
            inference_model=settings.inference_model,
            mandatory_weight=settings.mandatory_weight,
            preferred_weight=settings.preferred_weight,
            max_retry_attempts=settings.max_retry_attempts,
        )
        with InferenceClient(settings) as client:
            job = load_job_description(sample_job_path)
            result = extract_requirements(job, client)
            assert len(result.requirements) > 0
            assert result.title.strip()
            assert result.company.strip()

    def test_stage2_qualification_matching(self, sample_job_path, sample_profile_path) -> None:
        """Verify Stage 2 qualification matching works end-to-end with a real server."""
        from src.config import Settings
        from src.inference.client import InferenceClient
        from src.evaluation.extract import extract_requirements
        from src.evaluation.match import match_qualifications
        from src.loader import load_job_description, load_profile

        settings = Settings.from_env()
        settings = Settings(
            inference_base_url=settings.inference_base_url,
            inference_timeout=120,
            inference_model=settings.inference_model,
            mandatory_weight=settings.mandatory_weight,
            preferred_weight=settings.preferred_weight,
            max_retry_attempts=settings.max_retry_attempts,
        )
        with InferenceClient(settings) as client:
            job = load_job_description(sample_job_path)
            stage1_result = extract_requirements(job, client)

            profile_data = load_profile(sample_profile_path)
            from src.models.profile import CandidateProfile
            profile = CandidateProfile.model_validate(profile_data)

            stage2_result = match_qualifications(profile, stage1_result, client)
            assert len(stage2_result.assessments) == len(stage1_result.requirements)
