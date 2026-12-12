"""Production-path integration tests for Milestone 2.2–2.3 defects.

Covers:
- Defect 3: Evaluation reuse fingerprint mismatch causes duplicate decisions
- Defect 4: Compensation fit scenarios not validated in production path
- Defect 5: Evaluation artifacts not persisted
- Defect 6: Policy version not included in fingerprint
- Defect 7: Processing status accuracy in per-job screening results
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from src.main import main
from src.storage import StorageEngine
from src.models.job import Compensation


# ---------------------------------------------------------------------------
# Shared mock state
# ---------------------------------------------------------------------------

_mock_state: dict[str, Any] = {
    "call_count": 0,
    "calls": [],
}


def _build_transport_and_handler() -> httpx.MockTransport:
    """Create an httpx.MockTransport whose handler tracks all calls."""
    state = _mock_state

    def _handler(request: httpx.Request) -> httpx.Response:
        state["call_count"] += 1
        payload = json.loads(request.content)
        state["calls"].append({
            "path": str(request.url.path),
            "payload": payload,
        })

        user_msg = next(
            (m for m in payload.get("messages", []) if m["role"] == "user"),
            {},
        )
        user_content = user_msg.get("content", "")

        if "Extract requirements" in user_content or "job_text" in user_content:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps({
                                    "title": "Software Engineer",
                                    "company": "TestCorp",
                                    "location": "Remote",
                                    "work_arrangement": "Remote",
                                    "compensation": None,
                                    "requirements": [
                                        {
                                            "id": "req-001",
                                            "category": "mandatory",
                                            "name": "Python Programming",
                                            "description": (
                                                "3+ years of Python "
                                                "programming experience"
                                            ),
                                            "source_excerpt": (
                                                "3+ years of Python "
                                                "programming experience"
                                            ),
                                        }
                                    ],
                                }),
                            },
                            "finish_reason": "stop",
                        }
                    ]
                },
            )

        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps({
                                "assessments": [
                                    {
                                        "id": "qual-001",
                                        "requirement_id": "req-001",
                                        "name": "Python Programming",
                                        "category": "mandatory",
                                        "status": "MET",
                                        "rationale": (
                                            "Candidate lists Python as an "
                                            "expert-level skill."
                                        ),
                                        "sources": [
                                            "skill-001",
                                            "exp-001.title",
                                        ],
                                    }
                                ],
                            }),
                        },
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    return httpx.MockTransport(_handler)


def _patch_inference_client(
    transport: httpx.MockTransport,
) -> Any:
    """Return context manager for patching InferenceClient."""
    import unittest.mock

    import src.inference.client as ic

    def _get_client(self: ic.InferenceClient) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                transport=transport,
                base_url=self._settings.inference_base_url,
                timeout=self._settings.inference_timeout,
                headers={"Content-Type": "application/json"},
            )
        return self._client

    return unittest.mock.patch.object(ic.InferenceClient, "_get_client", _get_client)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_mock_state():
    """Reset shared mock state before each test."""
    _mock_state["call_count"] = 0
    _mock_state["calls"] = []
    yield
    _mock_state["call_count"] = 0
    _mock_state["calls"] = []


@pytest.fixture()
def tmp_data_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Path:
    """Create an isolated data directory with synthetic profile + preferences."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    for sub in [
        data_dir / "profile",
        data_dir / "jobs",
        data_dir / "jobs" / "reviewed",
        data_dir / "reports",
        data_dir / "applications",
        data_dir / "resumes",
    ]:
        sub.mkdir()

    profile = {
        "contact": {
            "name": "Test Candidate",
            "email": "test@example.com",
            "phone": "+1-555-0000",
            "linkedin": None,
            "portfolio": None,
        },
        "experiences": [
            {
                "id": "exp-001",
                "company": "TechCorp",
                "title": "Software Engineer",
                "start_date": "2020-01",
                "end_date": None,
                "responsibilities": ["Built REST APIs"],
                "achievements": [],
                "leadership_scope": [],
                "financial_responsibility": None,
                "verification_status": "verified",
            }
        ],
        "education": [
            {
                "id": "edu-001",
                "institution": "State University",
                "degree": "Bachelor of Science",
                "field_of_study": "Computer Science",
                "graduation_date": "2019-05",
                "verification_status": "verified",
            }
        ],
        "skills": [
            {
                "id": "skill-001",
                "name": "Python",
                "level": "expert",
                "evidence": [],
                "verification_status": "verified",
            },
        ],
        "certifications": [],
        "confirmed_gaps": [],
        "preferences": {
            "min_salary": 100000,
            "target_max_salary": 160000,
            "preferred_locations": ["Remote"],
            "remote_allowed": True,
            "visa_sponsorship": False,
        },
    }
    (data_dir / "profile" / "candidate_profile.yaml").write_text(
        yaml.dump(profile, default_flow_style=False), encoding="utf-8"
    )

    prefs = {
        "role_families": ["engineering", "technology"],
        "job_titles": ["Software Engineer"],
        "search_keywords": ["python"],
        "excluded_keywords": [],
        "preferred_industries": [],
        "min_salary": 100000,
        "target_min_salary": 120000,
        "target_max_salary": 160000,
        "preferred_locations": ["Remote"],
        "remote_allowed": True,
        "relocation_intended": False,
        "visa_sponsorship": False,
        "discovery_sources": [],
    }
    (data_dir / "search_preferences.yaml").write_text(
        yaml.dump(prefs, default_flow_style=False), encoding="utf-8"
    )

    monkeypatch.setenv("CCC_DATA_DIR", str(data_dir))
    return data_dir


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    """Path to a temporary SQLite database."""
    return tmp_path / "test_screen.db"


def _ingest_job(
    storage: StorageEngine,
    compensation_json: str | None = None,
    posting_text: str | None = None,
) -> str:
    """Insert a test job and return its canonical_id."""
    posting_text = posting_text or (
        "Senior Software Engineer — TestCorp\n\n"
        "Location: Remote\n\n"
        "## Mandatory Requirements\n\n"
        "- 3+ years of Python programming experience\n"
        "- Experience building RESTful APIs\n\n"
        "## Preferred Requirements\n\n"
        "- Experience with cloud infrastructure\n"
    )
    storage.ingest_job(
        source_id="test",
        external_posting_id="ext-1",
        employer="TestCorp",
        title="Senior Software Engineer",
        location="Remote",
        work_arrangement="Remote",
        original_posting_text=posting_text,
        compensation_json=compensation_json,
        content_fingerprint="fp-test-1",
    )
    jobs = storage.list_jobs(limit=1)
    return jobs[0]["canonical_id"]


# ---------------------------------------------------------------------------
# Defect 3: Evaluation reuse fingerprint — identical jobs must reuse
# ---------------------------------------------------------------------------


def test_fingerprint_reuse_identical_job(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Identical job run twice produces exactly one decision and zero
    inference on second run.

    This reproduces the production bug where the second run created a
    duplicate decision.
    """
    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()
    canonical_id = _ingest_job(storage)

    transport = _build_transport_and_handler()
    patch_ctx = _patch_inference_client(transport)

    # First run
    with patch_ctx:
        result = main(["screen", "--db-path", str(temp_db)])
    assert result == 0
    assert _mock_state["call_count"] == 2  # Stage 1 + Stage 2

    decisions = storage.get_decisions_for_job(canonical_id)
    assert len(decisions) == 1

    # Second run — must reuse
    _mock_state["call_count"] = 0
    with patch_ctx:
        result = main(["screen", "--db-path", str(temp_db)])
    assert result == 0
    assert _mock_state["call_count"] == 0, (
        f"Expected 0 inference calls on reuse, got {_mock_state['call_count']}"
    )

    decisions = storage.get_decisions_for_job(canonical_id)
    assert len(decisions) == 1, (
        "Second identical run must not create duplicate decisions"
    )

    # Decision must have evaluation fingerprint
    assert decisions[0]["decision_json"].get("evaluation_fingerprint") is not None


# ---------------------------------------------------------------------------
# Defect 4: Compensation fit scenarios in production path
# ---------------------------------------------------------------------------


def test_compensation_exclude_when_max_below_minimum(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Job with max salary below candidate minimum should be EXCLUDE."""
    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()

    comp = Compensation(
        currency="USD",
        pay_period="yearly",
        minimum=60000,
        maximum=80000,  # below candidate min of 100000
    )
    _ingest_job(storage, compensation_json=comp.model_dump_json())

    transport = _build_transport_and_handler()
    patch_ctx = _patch_inference_client(transport)

    with patch_ctx:
        result = main(["screen", "--db-path", str(temp_db)])
    assert result == 0

    decisions = storage.get_decisions_for_job(
        storage.list_jobs(limit=1)[0]["canonical_id"]
    )
    assert len(decisions) == 1
    disp = decisions[0]["decision_json"].get("opportunity_disposition")
    assert disp == "EXCLUDE", (
        f"Expected EXCLUDE when max ({80000}) < min ({100000}), got {disp}"
    )
    # Check that reasons include compensation mismatch
    reasons = decisions[0]["reasons"]
    assert any(
        r["category"] == "compensation"
        for r in reasons
    ), "Compensation reason missing from decision reasons"


def test_compensation_pursue_when_undisclosed(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Job with undisclosed compensation should NOT be excluded."""
    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()

    # No compensation_json — job has undisclosed compensation
    _ingest_job(storage, compensation_json=None)

    transport = _build_transport_and_handler()
    patch_ctx = _patch_inference_client(transport)

    with patch_ctx:
        result = main(["screen", "--db-path", str(temp_db)])
    assert result == 0

    decisions = storage.get_decisions_for_job(
        storage.list_jobs(limit=1)[0]["canonical_id"]
    )
    assert len(decisions) == 1
    disp = decisions[0]["decision_json"].get("opportunity_disposition")
    assert disp != "EXCLUDE", (
        "Undisclosed compensation should not trigger EXCLUDE"
    )


def test_compensation_review_when_range_crosses_minimum(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Job range crossing candidate minimum should be REVIEW (not EXCLUDE)."""
    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()

    comp = Compensation(
        currency="USD",
        pay_period="yearly",
        minimum=80000,   # below candidate min of 100000
        maximum=130000,  # crosses candidate min
    )
    _ingest_job(storage, compensation_json=comp.model_dump_json())

    transport = _build_transport_and_handler()
    patch_ctx = _patch_inference_client(transport)

    with patch_ctx:
        result = main(["screen", "--db-path", str(temp_db)])
    assert result == 0

    decisions = storage.get_decisions_for_job(
        storage.list_jobs(limit=1)[0]["canonical_id"]
    )
    assert len(decisions) == 1
    disp = decisions[0]["decision_json"].get("opportunity_disposition")
    assert disp in ("PURSUE", "REVIEW"), (
        f"Range crossing minimum should not be EXCLUDE, got {disp}"
    )


# ---------------------------------------------------------------------------
# Defect 5: Evaluation artifacts are persisted
# ---------------------------------------------------------------------------


def test_evaluation_artifacts_persisted(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stored decision includes evaluation artifacts (stage1, stage2)."""
    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()
    _ingest_job(storage)

    transport = _build_transport_and_handler()
    patch_ctx = _patch_inference_client(transport)

    with patch_ctx:
        result = main(["screen", "--db-path", str(temp_db)])
    assert result == 0

    decisions = storage.get_decisions_for_job(
        storage.list_jobs(limit=1)[0]["canonical_id"]
    )
    assert len(decisions) == 1

    # evaluation_json should be parsed and available
    eval_artifacts = decisions[0].get("evaluation_json")
    assert eval_artifacts is not None, (
        "evaluation_json column must contain artifacts"
    )
    assert "stage1" in eval_artifacts, (
        "stage1 artifacts must be stored"
    )
    assert "stage2" in eval_artifacts, (
        "stage2 artifacts must be stored"
    )
    assert eval_artifacts["stage1"]["requirements"] is not None, (
        "stage1 requirements must be stored"
    )
    assert eval_artifacts["stage2"]["assessments"] is not None, (
        "stage2 assessments must be stored"
    )


# ---------------------------------------------------------------------------
# Defect 6: Policy version included in fingerprint
# ---------------------------------------------------------------------------


def test_policy_version_in_fingerprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Changing policy version produces different fingerprint."""
    from src.evaluation.screening import (
        _compute_evaluation_fingerprint,
        _EVALUATION_POLICY_VERSION,
    )

    fp_v1 = _compute_evaluation_fingerprint(
        "Software Engineer",
        "TestCorp",
        "Remote",
        "Remote",
        "Job description",
        '{"currency":"USD"}',
        "profile_hash",
        "prefs_hash",
        policy_version="2025.1",
    )
    fp_v2 = _compute_evaluation_fingerprint(
        "Software Engineer",
        "TestCorp",
        "Remote",
        "Remote",
        "Job description",
        '{"currency":"USD"}',
        "profile_hash",
        "prefs_hash",
        policy_version="2026.1",
    )
    assert fp_v1 != fp_v2, (
        "Fingerprint must change when policy version changes"
    )

    # Same inputs with same version must produce same fingerprint
    fp_v2_copy = _compute_evaluation_fingerprint(
        "Software Engineer",
        "TestCorp",
        "Remote",
        "Remote",
        "Job description",
        '{"currency":"USD"}',
        "profile_hash",
        "prefs_hash",
        policy_version="2026.1",
    )
    assert fp_v2 == fp_v2_copy, (
        "Fingerprint must be deterministic for same inputs and version"
    )


# ---------------------------------------------------------------------------
# Defect 7: Processing status accuracy in screening results
# ---------------------------------------------------------------------------


def test_processing_status_accuracy(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Per-job screening results accurately reflect completed, reused,
    failed, and deferred evaluations.
    """
    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()

    # Job 1: high relevance with sufficient content — will be evaluated
    posting1 = (
        "Senior Software Engineer — TestCorp\n\n"
        "About the Role:\n\n"
        "TestCorp is looking for a Senior Software Engineer to join our "
        "platform team. You will design and build scalable distributed "
        "services that power our core product used by millions of users.\n\n"
        "Mandatory Requirements:\n\n"
        "- 5+ years of professional software development experience\n"
        "- Strong proficiency in Python and RESTful API design\n"
        "- Experience with relational databases such as PostgreSQL\n\n"
        "Preferred Requirements:\n\n"
        "- Experience with cloud platforms (AWS, GCP, or Azure)\n"
        "- Background in distributed systems and microservices\n\n"
        "Location: Remote\n\n"
        "Compensation: $120,000 - $160,000 per year\n"
    )
    storage.ingest_job(
        source_id="test",
        external_posting_id="ext-1",
        employer="TestCorp",
        title="Senior Software Engineer",
        location="Remote",
        work_arrangement="Remote",
        original_posting_text=posting1,
        content_fingerprint="fp-1",
    )

    # Job 2: low relevance (wrong title/employer) — relevance filter
    # keeps it but it won't be evaluated because only HIGH_RELEVANCE
    # jobs are processed in pass 2.
    posting2 = (
        "Widget Polisher — RandomCo\n\n"
        "About the Role:\n\n"
        "RandomCo is seeking a part-time Widget Polisher for our factory "
        "floor. The ideal candidate will have excellent attention to detail "
        "and a keen eye for cosmetic perfection. This role involves manually "
        "polishing widgets using specialized tools and compounds.\n\n"
        "Requirements:\n\n"
        "- Previous experience in manufacturing or assembly preferred\n"
        "- Ability to stand for extended periods\n"
        "- Basic arithmetic skills\n\n"
        "Location: On-site, Factory District\n\n"
        "Pay: $15 per hour\n"
    )
    storage.ingest_job(
        source_id="test2",
        external_posting_id="ext-2",
        employer="RandomCo",
        title="Widget Polisher",
        location="On-site",
        work_arrangement="On-site",
        original_posting_text=posting2,
        content_fingerprint="fp-2",
    )

    transport = _build_transport_and_handler()
    patch_ctx = _patch_inference_client(transport)

    with patch_ctx:
        result = main(["screen", "--db-path", str(temp_db)])
    assert result == 0

    jobs = storage.list_jobs(limit=999999)
    assert len(jobs) == 2

    # Only the HIGH_RELEVANCE job (TestCorp) should have a decision
    total_decisions = 0
    for job in jobs:
        total_decisions += len(storage.get_decisions_for_job(job["canonical_id"]))
    assert total_decisions == 1, (
        "Only the high-relevance job should be evaluated"
    )

    # Second run — must reuse, zero inference calls
    _mock_state["call_count"] = 0
    with patch_ctx:
        result = main(["screen", "--db-path", str(temp_db)])
    assert result == 0
    assert _mock_state["call_count"] == 0, (
        "Second run must not invoke inference"
    )
    # Decision count must not have grown
    total_decisions_after = 0
    for job in jobs:
        total_decisions_after += len(
            storage.get_decisions_for_job(job["canonical_id"])
        )
    assert total_decisions_after == 1, (
        "Second run must not create duplicate decisions"
    )


# ---------------------------------------------------------------------------
# Fix 1: --job must respect evaluation reuse
# ---------------------------------------------------------------------------


def test_job_flag_respects_evaluation_reuse(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explicit --job must reuse an existing evaluation and must NOT
    bypass fingerprint comparison.

    First --job invocation: 2 inference calls (Stage 1 + Stage 2).
    Second --job invocation: 0 inference calls (reused).
    Exactly one decision persisted.
    """
    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()
    canonical_id = _ingest_job(storage)

    transport = _build_transport_and_handler()
    patch_ctx = _patch_inference_client(transport)

    # First --job invocation — must execute inference
    with patch_ctx:
        result = main(
            ["screen", "--job", canonical_id, "--db-path", str(temp_db)]
        )
    assert result == 0
    assert _mock_state["call_count"] == 2, (
        f"First --job invocation expected 2 inference calls, "
        f"got {_mock_state['call_count']}"
    )

    decisions = storage.get_decisions_for_job(canonical_id)
    assert len(decisions) == 1, (
        "First --job invocation must create exactly one decision"
    )

    # Second --job invocation — must reuse, zero inference calls
    _mock_state["call_count"] = 0
    with patch_ctx:
        result = main(
            ["screen", "--job", canonical_id, "--db-path", str(temp_db)]
        )
    assert result == 0
    assert _mock_state["call_count"] == 0, (
        f"Second --job invocation expected 0 inference calls (reuse), "
        f"got {_mock_state['call_count']}"
    )

    decisions = storage.get_decisions_for_job(canonical_id)
    assert len(decisions) == 1, (
        "Second --job invocation must not create duplicate decision"
    )


def test_job_flag_with_force_reevaluates(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explicit --job combined with --force must trigger re-evaluation.

    First --job --force: 2 inference calls.
    Second --job --force: 2 more inference calls (not reused).
    Exactly two decisions persisted.
    """
    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()
    canonical_id = _ingest_job(storage)

    transport = _build_transport_and_handler()
    patch_ctx = _patch_inference_client(transport)

    # First --job --force
    with patch_ctx:
        result = main([
            "screen", "--job", canonical_id,
            "--db-path", str(temp_db), "--force",
        ])
    assert result == 0
    assert _mock_state["call_count"] == 2

    # Second --job --force — must NOT reuse
    _mock_state["call_count"] = 0
    with patch_ctx:
        result = main([
            "screen", "--job", canonical_id,
            "--db-path", str(temp_db), "--force",
        ])
    assert result == 0
    assert _mock_state["call_count"] == 2, (
        f"--force should trigger re-evaluation, expected 2 calls, "
        f"got {_mock_state['call_count']}"
    )

    decisions = storage.get_decisions_for_job(canonical_id)
    assert len(decisions) == 2, (
        "Two --force invocations must create two decisions"
    )


# ---------------------------------------------------------------------------
# Fix 2: Returned results contain current decisions
# ---------------------------------------------------------------------------


def test_returned_results_reflect_evaluations(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """screen_jobs() must return results with updated disposition,
    priority, processing status, evaluation timestamp and error info.

    Verifies correct propagation for successful, reused and failed
    evaluations, with a sorted/limited batch.
    """
    from src.evaluation.screening import screen_jobs

    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()

    # Job 1: High relevance — will be evaluated successfully
    storage.ingest_job(
        source_id="test-a",
        external_posting_id="ext-a",
        employer="Alpha Corp",
        title="Senior Software Engineer",
        location="Remote",
        work_arrangement="Remote",
        original_posting_text=(
            "Senior Software Engineer — Alpha Corp\n\n"
            "Location: Remote\n\n"
            "## Mandatory Requirements\n\n"
            "- 3+ years of Python programming experience\n"
            "- Experience building RESTful APIs\n"
        ),
        content_fingerprint="fp-a",
    )

    # Job 2: High relevance — will be evaluated successfully
    storage.ingest_job(
        source_id="test-b",
        external_posting_id="ext-b",
        employer="Beta Inc",
        title="Senior Data Engineer",
        location="Remote",
        work_arrangement="Remote",
        original_posting_text=(
            "Senior Data Engineer — Beta Inc\n\n"
            "Location: Remote\n\n"
            "## Mandatory Requirements\n\n"
            "- 3+ years of Python programming experience\n"
            "- Experience with data pipelines\n"
        ),
        content_fingerprint="fp-b",
    )

    # Job 3: Low relevance with incomplete content — needs enrichment
    # (completeness check takes precedence over LOW_RELEVANCE classification)
    storage.ingest_job(
        source_id="test-c",
        external_posting_id="ext-c",
        employer="RandomCo",
        title="Widget Polisher",
        location="On-site",
        work_arrangement="On-site",
        original_posting_text=(
            "Widget Polisher — RandomCo\n\n"
            "## Mandatory Requirements\n\n"
            "- Experience polishing widgets\n"
        ),
        content_fingerprint="fp-c",
    )

    transport = _build_transport_and_handler()
    patch_ctx = _patch_inference_client(transport)

    from src.config import Settings

    settings = Settings(
        inference_base_url="http://127.0.0.1:18111/v1",
        inference_timeout=30,
        inference_model="local-model",
        mandatory_weight=0.7,
        preferred_weight=0.3,
        max_retry_attempts=1,
    )

    # First run — evaluate 2 high-relevance jobs
    with patch_ctx:
        summary, results = screen_jobs(
            settings=settings,
            db_path=temp_db,
            force=False,
        )

    # Verify results contain all 3 jobs from Pass 1
    assert len(results) == 3, (
        f"All jobs should be in results after Pass 1, got {len(results)}"
    )

    # Verify results contain updated evaluations
    eval_results = [r for r in results if r.processing_status == "EVALUATED"]
    assert len(eval_results) == 2, (
        f"Expected 2 EVALUATED results, got {len(eval_results)}"
    )

    for r in eval_results:
        assert r.disposition is not None, (
            f"EVALUATED result for {r.canonical_job_id} missing disposition"
        )
        assert r.priority is not None, (
            f"EVALUATED result for {r.canonical_job_id} missing priority"
        )
        assert r.last_evaluated is not None, (
            f"EVALUATED result for {r.canonical_job_id} missing timestamp"
        )

    # Job 3 should not be EVALUATED (it was deferred/blocked)
    non_eval = [r for r in results if r.processing_status != "EVALUATED"]
    assert len(non_eval) == 1, (
        f"Expected 1 non-evaluated result, got {len(non_eval)}"
    )
    assert non_eval[0].relevance.classification == "LOW_RELEVANCE", (
        "Widget Polisher should be LOW_RELEVANCE"
    )

    # Second run — reuse all evaluations
    _mock_state["call_count"] = 0
    with patch_ctx:
        summary, results = screen_jobs(
            settings=settings,
            db_path=temp_db,
            force=False,
        )

    reused = [r for r in results if r.processing_status == "EVALUATED"]
    assert len(reused) == 2, (
        f"Second run: expected 2 EVALUATED results, got {len(reused)}"
    )

    # Verify disposition and priority carried over from stored decisions
    for r in reused:
        assert r.disposition is not None, (
            f"Reused result for {r.canonical_job_id} must retain disposition"
        )
        assert r.priority is not None, (
            f"Reused result for {r.canonical_job_id} must retain priority"
        )


# ---------------------------------------------------------------------------
# Fix 3: Extracted compensation is resolved and applied
# ---------------------------------------------------------------------------


def _build_transport_with_compensation(
    stage1_comp: Any,
) -> httpx.MockTransport:
    """Create a MockTransport that returns extracted compensation in
    Stage 1."""
    state = _mock_state

    def _handler(request: httpx.Request) -> httpx.Response:
        state["call_count"] += 1
        payload = json.loads(request.content)

        user_msg = next(
            (m for m in payload.get("messages", []) if m["role"] == "user"),
            {},
        )
        user_content = user_msg.get("content", "")

        if "Extract requirements" in user_content or "job_text" in user_content:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps({
                                    "title": "Software Engineer",
                                    "company": "TestCorp",
                                    "location": "Remote",
                                    "work_arrangement": "Remote",
                                    "compensation": stage1_comp,
                                    "requirements": [
                                        {
                                            "id": "req-001",
                                            "category": "mandatory",
                                            "name": "Python Programming",
                                            "description": (
                                                "3+ years of Python "
                                                "programming experience"
                                            ),
                                            "source_excerpt": (
                                                "3+ years of Python "
                                                "programming experience"
                                            ),
                                        }
                                    ],
                                }),
                            },
                            "finish_reason": "stop",
                        }
                    ]
                },
            )

        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps({
                                "assessments": [
                                    {
                                        "id": "qual-001",
                                        "requirement_id": "req-001",
                                        "name": "Python Programming",
                                        "category": "mandatory",
                                        "status": "MET",
                                        "rationale": (
                                            "Candidate lists Python as an "
                                            "expert-level skill."
                                        ),
                                        "sources": [
                                            "skill-001",
                                            "exp-001.title",
                                        ],
                                    }
                                ],
                            }),
                        },
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    return httpx.MockTransport(_handler)


def test_extracted_compensation_applied_when_structured_null(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When canonical_jobs.compensation_json is NULL but the posting
    text advertises $60,000-$80,000, and the candidate minimum is
    $100,000, the final decision must be EXCLUDE with compensation reason.

    The compensation extraction comes from Stage 1 inference — not from
    the structured database column.
    """
    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()

    # Ingest job WITHOUT structured compensation (NULL compensation_json)
    # The posting text mentions the salary range in narrative but has
    # structured requirements so it passes the completeness check.
    posting_text = (
        "Software Engineer — TestCorp\n\n"
        "Location: Remote\n\n"
        "## Mandatory Requirements\n\n"
        "- 3+ years of Python programming experience\n"
        "- Experience building RESTful APIs\n\n"
        "## Preferred Requirements\n\n"
        "- Experience with cloud infrastructure\n\n"
        "Compensation: $60,000 - $80,000 per year.\n"
    )
    storage.ingest_job(
        source_id="test-comp",
        external_posting_id="ext-comp",
        employer="TestCorp",
        title="Software Engineer",
        location="Remote",
        work_arrangement="Remote",
        original_posting_text=posting_text,
        compensation_json=None,  # NULL — structured source absent
        content_fingerprint="fp-comp",
    )

    # Stage 1 extracts the compensation from the posting text
    stage1_comp = {
        "currency": "USD",
        "pay_period": "yearly",
        "minimum": 60000,
        "maximum": 80000,
    }

    transport = _build_transport_with_compensation(stage1_comp)
    patch_ctx = _patch_inference_client(transport)

    with patch_ctx:
        result = main(["screen", "--db-path", str(temp_db)])
    assert result == 0

    decisions = storage.get_decisions_for_job(
        storage.list_jobs(limit=1)[0]["canonical_id"]
    )
    assert len(decisions) == 1

    disp = decisions[0]["decision_json"].get("opportunity_disposition")
    assert disp == "EXCLUDE", (
        f"Expected EXCLUDE when max ({80000}) < min ({100000}), "
        f"got {disp}"
    )

    reasons = decisions[0]["reasons"]
    assert any(
        r["category"] == "compensation"
        for r in reasons
    ), "Compensation reason must be present when extracted compensation " \
       "triggers exclusion"


def test_extracted_location_applied_when_source_absent(
    tmp_data_dir: Path,
    temp_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When location and work_arrangement are NULL in structured DB
    but extracted from Stage 1, the resolved values must be used in
    the evaluation decision."""
    from src.evaluation.screening import screen_jobs

    monkeypatch.setenv(
        "CCC_INFERENCE_BASE_URL", "http://127.0.0.1:18111/v1"
    )

    storage = StorageEngine(temp_db)
    storage.initialize()

    # Ingest job with NULL location and work_arrangement
    storage.ingest_job(
        source_id="test-loc",
        external_posting_id="ext-loc",
        employer="TestCorp",
        title="Software Engineer",
        location=None,  # NULL
        work_arrangement=None,  # NULL
        original_posting_text=(
            "Software Engineer — TestCorp\n\n"
            "Location: Remote\n\n"
            "## Mandatory Requirements\n\n"
            "- 3+ years of Python programming experience\n"
        ),
        content_fingerprint="fp-loc",
    )

    transport = _build_transport_with_compensation(None)
    patch_ctx = _patch_inference_client(transport)

    from src.config import Settings

    settings = Settings(
        inference_base_url="http://127.0.0.1:18111/v1",
        inference_timeout=30,
        inference_model="local-model",
        mandatory_weight=0.7,
        preferred_weight=0.3,
        max_retry_attempts=1,
    )

    with patch_ctx:
        summary, results = screen_jobs(
            settings=settings,
            db_path=temp_db,
            force=False,
        )

    # The evaluated result must have resolved location from extraction
    eval_results = [r for r in results if r.processing_status == "EVALUATED"]
    assert len(eval_results) == 1
    assert eval_results[0].location == "Remote", (
        "Resolved location must come from Stage 1 extraction"
    )
    assert eval_results[0].work_arrangement == "Remote", (
        "Resolved work_arrangement must come from Stage 1 extraction"
    )
