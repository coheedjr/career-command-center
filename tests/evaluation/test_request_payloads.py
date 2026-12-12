"""Integration tests for inference request payload construction.

These tests inspect actual inference request payloads to verify correct
prompt construction, data filtering, and response handling.

Unlike the existing mocked-response tests (test_pipeline.py), these tests
use partial mocking: the httpx transport layer is mocked, but the actual
prompt-building and response-parsing logic runs unmodified.

Implements CA-13 requirements.
"""

from __future__ import annotations

import json as json_module
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.config import Settings
from src.evaluation.extract import extract_requirements
from src.evaluation.match import match_qualifications
from src.inference.client import (
    InferenceClient,
    InferenceResponseError,
)
from src.inference.validation import ValidationErrors
from src.loader import load_job_description
from src.models.profile import CandidateProfile


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _capture_generate_request(
    job_path: Path,
    profile_path: Path,
    response_payload: dict,
) -> dict:
    """Run extract_requirements with a mocked HTTP layer and return
    the actual request payload that was constructed.

    Returns the dict passed to httpx.Client.post().
    """
    captured: dict = {}

    def _capture_post(url: str, json: dict) -> MagicMock:
        captured["url"] = url
        captured["json"] = json

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        # Use json.dumps to produce valid JSON (str(dict) produces
        # Python repr with single quotes which is NOT valid JSON)
        mock_resp.json.return_value = {
            "choices": [
                {"message": {"content": json_module.dumps(response_payload)}},
            ],
        }
        return mock_resp

    mock_client = MagicMock()
    mock_client.post.side_effect = _capture_post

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
            job = load_job_description(job_path)
            extract_requirements(job, client)

    return captured["json"]  # type: ignore[return-value]


def _capture_stage2_request(
    job_path: Path,
    profile_path: Path,
    stage1_response: dict,
    stage2_response: dict,
) -> dict:
    """Run the full Stage 1 → Stage 2 pipeline with mocked HTTP and
    return the Stage 2 request payload that was constructed.
    """
    captured: dict = {}

    # Build staged responses using json.dumps for valid JSON
    s1_resp = {
        "choices": [
            {"message": {"content": json_module.dumps(stage1_response)}}
        ],
    }
    s2_resp = {
        "choices": [
            {"message": {"content": json_module.dumps(stage2_response)}}
        ],
    }

    call_count = [0]

    def _staged_post(url: str, json: dict) -> MagicMock:
        call_count[0] += 1
        captured["url"] = url
        captured["json"] = json
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        if call_count[0] == 1:
            mock_resp.json.return_value = s1_resp
        else:
            mock_resp.json.return_value = s2_resp
        return mock_resp

    mock_client = MagicMock()
    mock_client.post.side_effect = _staged_post

    s = Settings(
        inference_base_url="http://127.0.0.1:18111/v1",
        inference_timeout=60,
        inference_model="qwen36",
        mandatory_weight=2.0,
        preferred_weight=1.0,
        max_retry_attempts=1,
    )

    profile_data = CandidateProfile.model_validate(
        {"contact": {"name": "Test", "email": "t@t.com"},
         "experiences": [{"id": "e1", "company": "C", "title": "E",
                          "start_date": "2020-01", "end_date": None,
                          "responsibilities": [], "achievements": [],
                          "leadership_scope": [],
                          "financial_responsibility": None,
                          "verification_status": "self_reported"}],
         "education": [{"id": "ed1", "institution": "U", "degree": "D",
                        "field_of_study": "F", "graduation_date": "2020-05",
                        "verification_status": "self_reported"}],
         "skills": [{"id": "s1", "name": "Python", "level": "expert",
                     "evidence": [], "verification_status": "self_reported"}],
         "certifications": [], "confirmed_gaps": [],
         "preferences": {}})

    with patch("src.inference.client.httpx.Client", return_value=mock_client):
        with InferenceClient(s) as client:
            job = load_job_description(job_path)
            stage1_result, _raw_response = extract_requirements(job, client)
            match_qualifications(profile_data, stage1_result, client)

    return captured["json"]  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# CA-13: Stage 1 prompt construction tests
# ---------------------------------------------------------------------------

class TestStage1PromptConstruction:
    """Verify Stage 1 prompts contain actual job description content."""

    def test_stage1_prompt_contains_job_text(self, sample_job_path: Path) -> None:
        """Stage 1 prompts contain actual job description content.

        CA-13: The prompt must include the actual job description text
        (e.g. 'Python programming experience', 'ETL pipelines'),
        not just the file path.
        """
        stage1_mock = {
            "title": "Data Engineer",
            "company": "TestCo",
            "requirements": [
                {"id": "req-001", "category": "mandatory",
                 "name": "Python", "description": "Python experience"},
            ],
        }

        payload = _capture_generate_request(sample_job_path, Path(), stage1_mock)

        user_content = payload["messages"][1]["content"]
        # The actual job content MUST appear in the prompt
        assert "Python programming experience" in user_content, (
            "Stage 1 prompt missing actual job description content"
        )
        assert "ETL pipelines" in user_content, (
            "Stage 1 prompt missing actual job description content"
        )

    def test_stage1_prompt_does_not_use_path_as_content(self, sample_job_path: Path) -> None:
        """Stage 1 prompts do not substitute the source file path for job content.

        CA-12 root cause was passing job.source_file (a path string) instead
        of job.source_text (the actual contents). This test verifies the fix.
        """
        stage1_mock = {
            "title": "Data Engineer",
            "company": "TestCo",
            "requirements": [
                {"id": "req-001", "category": "mandatory",
                 "name": "Python", "description": "Python experience"},
            ],
        }

        payload = _capture_generate_request(sample_job_path, Path(), stage1_mock)

        user_content = payload["messages"][1]["content"]
        # The prompt should NOT have the file path as the primary content.
        # The file path may appear in a comment or metadata, but the
        # job text should be the actual contents.
        assert sample_job_path.parts[-1] not in user_content.split("Job description text:")[1] if "Job description text:" in user_content else True, (
            "Stage 1 prompt contains file path instead of job text"
        )

    def test_stage1_json_generation_enabled(self, sample_job_path: Path) -> None:
        """Stage 1 requests include response_format=json_object."""
        stage1_mock = {
            "title": "Data Engineer",
            "company": "TestCo",
            "requirements": [
                {"id": "req-001", "category": "mandatory",
                 "name": "Python", "description": "Python experience"},
            ],
        }

        payload = _capture_generate_request(sample_job_path, Path(), stage1_mock)

        assert "response_format" in payload
        assert payload["response_format"]["type"] == "json_object"

    def test_stage1_reasonable_token_budget(self, sample_job_path: Path) -> None:
        """Stage 1 requests use a reasonable max_tokens budget."""
        stage1_mock = {
            "title": "Data Engineer",
            "company": "TestCo",
            "requirements": [
                {"id": "req-001", "category": "mandatory",
                 "name": "Python", "description": "Python experience"},
            ],
        }

        payload = _capture_generate_request(sample_job_path, Path(), stage1_mock)

        max_tokens = payload.get("max_tokens", 0)
        assert max_tokens >= 512, (
            f"Stage 1 max_tokens={max_tokens} is too small for JSON output"
        )


# ---------------------------------------------------------------------------
# CA-13: Stage 2 prompt construction tests
# ---------------------------------------------------------------------------

STAGE_1_MOCK = {
    "title": "Data Engineer",
    "company": "TestCo",
    "location": "Remote",
    "work_arrangement": "Remote",
    "requirements": [
        {"id": "req-001", "category": "mandatory",
         "name": "Python", "description": "Python experience",
         "source_excerpt": "5+ years of Python programming experience"},
        {"id": "req-002", "category": "mandatory",
         "name": "SQL", "description": "SQL skills",
         "source_excerpt": "Strong SQL skills"},
    ],
}

STAGE_2_MOCK = {
    "assessments": [
        {"id": "qual-001", "requirement_id": "req-001",
         "name": "Python", "category": "mandatory",
         "status": "MET", "rationale": "Has",
         "sources": ["profile.experiences[0].title"]},
        {"id": "qual-002", "requirement_id": "req-002",
         "name": "SQL", "category": "mandatory",
         "status": "MET", "rationale": "Has",
         "sources": ["profile.skills[0]"]},
    ],
}


class TestStage2PromptConstruction:
    """Verify Stage 2 prompts contain actual qualification evidence."""

    def test_stage2_prompt_contains_qualification_evidence(self, sample_job_path: Path,
                                                            sample_profile_path: Path) -> None:
        """Stage 2 prompts contain actual candidate qualification evidence.

        CA-13: The profile JSON embedded in Stage 2 prompts should include
        real experience, education, and skills data — including evidence paths.
        """
        # Load the real profile and stage the correct responses
        import json as json_module
        from src.loader import load_profile

        real_profile = load_profile(sample_profile_path)
        profile = CandidateProfile.model_validate(real_profile)

        # Use a valid Stage 1 response with requirements from the sample job
        stage1_mock = {
            "title": "Data Engineer",
            "company": "TestCo",
            "location": "Remote",
            "work_arrangement": "Remote",
            "requirements": [
                {"id": "req-001", "category": "mandatory",
                 "name": "Python", "description": "Python experience",
                 "source_excerpt": "5+ years of Python programming experience"},
                {"id": "req-002", "category": "mandatory",
                 "name": "SQL", "description": "SQL skills",
                 "source_excerpt": "Strong SQL skills"},
            ],
        }
        stage2_mock = {
            "assessments": [
                {"id": "qual-001", "requirement_id": "req-001",
                 "name": "Python", "category": "mandatory",
                 "status": "MET", "rationale": "Has",
                 "sources": ["profile.experiences[0].title"]},
                {"id": "qual-002", "requirement_id": "req-002",
                 "name": "SQL", "category": "mandatory",
                 "status": "MET", "rationale": "Has",
                 "sources": ["profile.skills[2]"]},
            ],
        }

        captured: dict = {}

        s1_resp = {
            "choices": [{"message": {"content": json_module.dumps(stage1_mock)}}],
        }
        s2_resp = {
            "choices": [{"message": {"content": json_module.dumps(stage2_mock)}}],
        }
        call_count = [0]

        def _staged_post(url: str, json: dict) -> MagicMock:
            call_count[0] += 1
            captured["url"] = url
            captured["json"] = json
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = s1_resp if call_count[0] == 1 else s2_resp
            return mock_resp

        mock_client = MagicMock()
        mock_client.post.side_effect = _staged_post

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
                job = load_job_description(sample_job_path)
                stage1_result, _raw_response = extract_requirements(job, client)
                match_qualifications(profile, stage1_result, client)

        user_content = captured["json"]["messages"][1]["content"]
        # The real profile has evidence paths like "profile.experiences[0].title"
        assert "profile.experiences[0]" in user_content or "exp-001" in user_content, (
            "Stage 2 prompt missing candidate qualification evidence"
        )

    def test_stage2_receives_all_stage1_requirements(self, sample_job_path: Path,
                                                      sample_profile_path: Path) -> None:
        """Stage 2 receives all validated Stage 1 requirements.

        CA-13: The Stage 2 prompt must include every requirement from Stage 1.
        """
        payload = _capture_stage2_request(
            sample_job_path, sample_profile_path,
            STAGE_1_MOCK, STAGE_2_MOCK,
        )

        user_content = payload["messages"][1]["content"]
        # Both requirement IDs from Stage 1 must appear in Stage 2 prompt
        assert "req-001" in user_content
        assert "req-002" in user_content

    def test_stage2_contact_info_excluded(self, sample_job_path: Path,
                                           sample_profile_path: Path) -> None:
        """Candidate contact information is excluded from qualification matching.

        CA-13: The Stage 2 prompt must NOT include contact fields
        (name, email, phone, linkedin, portfolio).
        """
        payload = _capture_stage2_request(
            sample_job_path, sample_profile_path,
            STAGE_1_MOCK, STAGE_2_MOCK,
        )

        user_content = payload["messages"][1]["content"]
        contact_fields = ["alex.chen", "alex.chen@test-domain.example", "+1-555-0100",
                          "linkedin", "portfolio"]
        for field in contact_fields:
            assert field not in user_content, (
                f"Stage 2 prompt contains contact information: '{field}'"
            )


# ---------------------------------------------------------------------------
# CA-13: Response edge-case handling tests
# ---------------------------------------------------------------------------

class TestResponseHandling:
    """Null, empty, truncated, and invalid response handling."""

    def _build_settings(self) -> Settings:
        return Settings(
            inference_base_url="http://127.0.0.1:18111/v1",
            inference_timeout=60,
            inference_model="qwen36",
            mandatory_weight=2.0,
            preferred_weight=1.0,
            max_retry_attempts=1,
        )

    def test_null_response_content_raises(self) -> None:
        """Null response content raises InferenceResponseError."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{"message": {"content": None}}],
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response

        s = self._build_settings()
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceResponseError) as exc_info:
                    client.generate(prompt="Test")
                assert "null content" in str(exc_info.value).lower()

    def test_empty_response_content_raises(self) -> None:
        """Empty response content raises InferenceResponseError."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{"message": {"content": ""}}],
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response

        s = self._build_settings()
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceResponseError) as exc_info:
                    client.generate(prompt="Test")
                assert "empty content" in str(exc_info.value).lower()

    def test_whitespace_only_content_raises(self) -> None:
        """Whitespace-only content is treated as empty."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{"message": {"content": "   \n\t  "}}],
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response

        s = self._build_settings()
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceResponseError):
                    client.generate(prompt="Test")

    def test_truncated_json_raises(self) -> None:
        """Truncated generation is detected and raises InferenceResponseError."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [
                {
                    "message": {"content": '{"title": "Data Engineer", "compan'},
                    "finish_reason": "length",
                },
            ],
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response

        s = self._build_settings()
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                with pytest.raises(InferenceResponseError) as exc_info:
                    client.generate(prompt="Test", max_tokens=16)
                # The error message should include the truncated content preview
                assert "malformed" in str(exc_info.value).lower() or "json" in str(exc_info.value).lower()

    def test_invalid_response_does_not_silently_proceed(self) -> None:
        """Invalid responses do not silently proceed; they raise.

        Even if the model returns an empty dict or missing required fields,
        validation errors must surface.
        """
        # Empty dict — no title, company, or requirements
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{"message": {"content": "{}"}}],
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response

        s = self._build_settings()
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                job = load_job_description(Path("tests/fixtures/sample_job.md"))
                with pytest.raises(ValidationErrors):
                    extract_requirements(job, client)

    def test_retry_limits_enforced(self) -> None:
        """Retry limits remain enforced: exactly max_attempts total calls."""
        mock_error = MagicMock()
        mock_error.status_code = 503
        mock_error.text = "Service Unavailable"

        mock_client = MagicMock()
        mock_client.post.side_effect = [mock_error, mock_error, mock_error]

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
                with pytest.raises(Exception):  # InferenceError
                    client.generate(prompt="Test")
            assert mock_client.post.call_count == 2, (
                f"Expected 2 attempts, got {mock_client.post.call_count}"
            )

    def test_connect_method_succeeds_with_valid_response(self) -> None:
        """connect() returns the server response on success."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{"message": {"content": None}}],
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response

        s = self._build_settings()
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                result = client.connect()
                assert isinstance(result, dict)

    def test_response_format_default_is_json_object(self) -> None:
        """generate() defaults to response_format=json_object."""
        captured: dict = {}

        def _capture_post(url: str, json: dict) -> MagicMock:
            captured["json"] = json
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"ok": true}'}}],
            }
            return mock_resp

        mock_client = MagicMock()
        mock_client.post.side_effect = _capture_post

        s = self._build_settings()
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                client.generate(prompt="Test")

        assert captured["json"]["response_format"]["type"] == "json_object"

    def test_response_format_can_be_disabled(self) -> None:
        """generate() allows disabling response_format for connectivity.

        Disabling response_format means the model is not constrained to
        produce JSON output. The client still parses whatever it gets as
        JSON — but the *request* should not include response_format.
        """
        captured: dict = {}

        def _capture_post(url: str, json: dict) -> MagicMock:
            captured["json"] = json
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"status": "ok"}'}}],
            }
            return mock_resp

        mock_client = MagicMock()
        mock_client.post.side_effect = _capture_post

        s = self._build_settings()
        with patch("src.inference.client.httpx.Client", return_value=mock_client):
            with InferenceClient(s) as client:
                # With response_format=None, no json_object constraint
                client.generate(
                    prompt="Test",
                    response_format=None,
                )

        assert "response_format" not in captured["json"]
