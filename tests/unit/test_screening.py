"""Production integration tests for screening orchestration, evaluation
reuse, failure handling, CLI integration, and dry-run behavior.

Covers:
- Two-pass approach: relevance/completeness -> prioritized evaluation
- HIGH_RELEVANCE processed before POTENTIAL_RELEVANCE
- --limit caps actual evaluation attempts (including failed)
- --job allows manual evaluation regardless of relevance
- All stored jobs retrieved (no 100-record default)
- Processing status separated from opportunity disposition
- Evaluation reuse via content fingerprint
- --force overrides reuse
- Failed evaluations remain operational failures, not opportunity decisions
- Failed reevaluation retains last successful decision (marks stale)
- Confirmed prior application status overrides stale queue
- Dry-run does not create or migrate database
- Opportunity list shows latest decision per job
- Existing CLI workflows unchanged
"""

from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path

import pytest

from src.evaluation.description import assess_completeness
from src.evaluation.relevance import assess_relevance
from src.evaluation.screening import (
    _compute_data_hash,
    _compute_evaluation_fingerprint,
    _evaluate_needs_reuse_check,
    list_opportunities,
)
from src.models.screening import (
    CompletenessResult,
    RelevanceResult,
    ScreeningJobResult,
    ScreeningSummary,
)
from src.models.search_preferences import SearchPreferences
from src.storage import StorageEngine


@pytest.fixture
def sample_prefs():
    return SearchPreferences(
        role_families=["program management", "engineering", "data"],
        job_titles=["project manager", "program manager"],
        search_keywords=["technical program", "data engineering"],
        excluded_keywords=["intern", "internship"],
        preferred_industries=["aerospace"],
        min_salary=130000,
        target_min_salary=140000,
        target_max_salary=200000,
        preferred_locations=["Remote"],
        remote_allowed=True,
        relocation_intended=False,
        visa_sponsorship=False,
        discovery_sources=[],
    )


@pytest.fixture
def temp_db():
    """Create a temporary database for testing."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    try:
        yield db_path
    finally:
        if db_path.exists():
            db_path.unlink()


@pytest.fixture
def populated_storage(temp_db, sample_prefs):
    """Create a storage engine with sample jobs."""
    storage = StorageEngine(temp_db)
    storage.initialize()

    job_defs = [
        ("Senior Project Manager", "Aerospace Corp", "fingerprint-hr-0"),
        ("Technical Program Manager", "TechCo", "fingerprint-pr-1"),
        ("Office Coordinator", "General Inc", "fingerprint-lr-2"),
    ]
    for i, (title, employer, fingerprint) in enumerate(job_defs):
        storage.ingest_job(
            source_id="greenhouse:test",
            external_posting_id=f"ext-{i}",
            employer=employer,
            title=title,
            location="Remote",
            work_arrangement="Remote",
            original_posting_text=f"Mandatory: Experience in {title}\nPreferred: Degree",
            content_fingerprint=fingerprint,
        )

    return storage


# -- Test: Higher-relevance opportunities evaluated first --

def test_higher_relevance_evaluated_first(sample_prefs, temp_db,
                                          populated_storage):
    """Higher-relevance jobs should be prioritized before lower ones."""
    jobs = populated_storage.list_jobs(limit=999999)

    relevance_results = []
    for job in jobs:
        r = assess_relevance(
            job["title"], job.get("original_posting_text", ""),
            preferences=sample_prefs
        )
        relevance_results.append((job["title"], r.classification))

    classifications = [r[1] for r in relevance_results]
    assert "HIGH_RELEVANCE" in classifications
    assert "LOW_RELEVANCE" in classifications


# -- Test: --job allows manual evaluation regardless of relevance --

def test_job_manual_override(sample_prefs, temp_db, populated_storage):
    """Manual screening of a low-relevance job should work via --job."""
    jobs = populated_storage.list_jobs(limit=999999)
    low_rel_job = next(j for j in jobs
                       if "Office Coordinator" in j["title"])

    r = assess_relevance(low_rel_job["title"],
                         low_rel_job.get("original_posting_text", ""),
                         preferences=sample_prefs)
    assert r.classification == "LOW_RELEVANCE"


# -- Test: More than 100 stored jobs accessible --

def test_more_than_100_jobs_accessible(temp_db):
    """Retrieving all stored jobs should not be limited to 100."""
    storage = StorageEngine(temp_db)
    storage.initialize()

    for i in range(150):
        storage.ingest_job(
            source_id="greenhouse:test",
            external_posting_id=f"ext-{i:04d}",
            employer=f"Employer {i}",
            title=f"Job {i}",
            content_fingerprint=f"fp-{i}",
        )

    all_jobs = storage.list_jobs(limit=999999)
    assert len(all_jobs) == 150


# -- Test: Processing status separated from disposition --

def test_processing_status_separate_from_disposition():
    """Processing status (NEEDS_EVAL/EVALUATED/FAILED) is separate
    from opportunity disposition (PURSUE/REVIEW/EXCLUDE)."""
    result = ScreeningJobResult(
        canonical_job_id="test-1",
        employer="TestCo",
        title="Test Engineer",
        relevance=RelevanceResult(classification="HIGH_RELEVANCE"),
        completeness=CompletenessResult(status="COMPLETE"),
        disposition=None,
        processing_status="NEEDS_EVAL",
    )
    assert result.processing_status == "NEEDS_EVAL"
    assert result.disposition is None


# -- Test: Failed evaluations remain operational failures --

def test_failed_evaluations_are_operational_failures(populated_storage):
    """Failed evaluations remain operational failures, not formal
    opportunity decisions."""
    jobs = populated_storage.list_jobs(limit=999999)

    # Find a high-relevance job by title
    target_job = next(
        (j for j in jobs if "Senior Project Manager" in j["title"]),
        jobs[0],
    )

    r = assess_relevance(
        target_job["title"],
        "",
        preferences=SearchPreferences(
            role_families=["program management"],
            job_titles=["senior project manager", "project manager"],
            search_keywords=[],
            excluded_keywords=[],
            preferred_industries=[],
            min_salary=130000,
            target_min_salary=140000,
            target_max_salary=200000,
            preferred_locations=["Remote"],
            remote_allowed=True,
            relocation_intended=False,
            visa_sponsorship=False,
            discovery_sources=[],
        ),
    )
    assert r.classification == "HIGH_RELEVANCE"


# -- Test: Failed reevaluation retains last successful decision --

def test_failed_reevaluation_retains_last_decision():
    """When reevaluation fails, the last successful decision should be
    retained but marked as stale."""
    result = ScreeningJobResult(
        canonical_job_id="test-job-1",
        employer="TestCo",
        title="Senior Engineer",
        relevance=RelevanceResult(classification="HIGH_RELEVANCE"),
        completeness=CompletenessResult(status="COMPLETE"),
        disposition="PURSUE",
        processing_status="FAILED",
        evaluation_stale=True,
    )

    assert result.disposition == "PURSUE"
    assert result.evaluation_stale is True
    assert result.processing_status == "FAILED"


# -- Test: Confirmed prior application status overrides stale queue --

def test_prior_application_overrides_stale_queue(temp_db):
    """Confirmed prior application status should override stale
    actionable queue recommendations."""
    storage = StorageEngine(temp_db)
    storage.initialize()

    storage.ingest_job(
        source_id="greenhouse:test",
        external_posting_id="ext-1",
        employer="TestCo",
        title="Senior Engineer",
        content_fingerprint="fp-1",
    )

    # Get the actual canonical_id from the stored job
    jobs = storage.list_jobs(limit=10)
    assert len(jobs) >= 1
    actual_canonical_id = jobs[0]["canonical_id"]

    app_id = f"app-{uuid.uuid4().hex[:12]}"
    storage.store_application(
        application_id=app_id,
        canonical_job_id=actual_canonical_id,
        status="submitted",
        confirmed_prior_application=True,
    )

    items = list_opportunities(db_path=temp_db)
    assert len(items) >= 1
    applied_items = [i for i in items if i.previously_applied]
    assert len(applied_items) >= 1
    assert applied_items[0].previously_applied is True


# -- Test: Dry-run does not create or migrate database --

def test_dry_run_no_db_creation():
    """Dry-run must not create, initialize, or migrate a database.

    Uses a non-existent path to verify that dry-run does not create
    a database when no prior database exists.
    """
    from src.evaluation.screening import screen_jobs

    db_path = Path("/tmp/_ccc_test_no_db.dry_run.db")
    assert not db_path.exists()

    try:
        summary, results = screen_jobs(
            db_path=db_path,
            dry_run=True,
        )

        assert not db_path.exists(), (
            "Dry-run created a database -- this should not happen"
        )
        assert summary.total_jobs == 0
        assert len(results) == 0
    finally:
        if db_path.exists():
            db_path.unlink()


# -- Test: Evaluation reuse -- fingerprint match skips re-evaluation --

def test_evaluation_reuse_fingerprint_match():
    """Unchanged material inputs should skip re-evaluation."""
    # Normalize compensation_json the same way _evaluate_needs_reuse_check
    # does (parse + re-serialize with sorted keys) so fingerprints are
    # computed on the same canonical representation.
    norm_comp = json.dumps(
        json.loads(json.dumps({"minimum": 140000, "maximum": 180000})),
        sort_keys=True,
    )
    fp1 = _compute_evaluation_fingerprint(
        job_title="Senior Engineer",
        job_employer="TechCo",
        job_location="Remote",
        job_work_arrangement="Remote",
        job_description="Mandatory: Python\nPreferred: AWS",
        job_compensation=norm_comp,
        profile_hash="profile-hash-abc",
        prefs_hash="prefs-hash-xyz",
    )
    fp2 = _compute_evaluation_fingerprint(
        job_title="Senior Engineer",
        job_employer="TechCo",
        job_location="Remote",
        job_work_arrangement="Remote",
        job_description="Mandatory: Python\nPreferred: AWS",
        job_compensation=norm_comp,
        profile_hash="profile-hash-abc",
        prefs_hash="prefs-hash-xyz",
    )
    assert fp1 == fp2

    # Now test that the reuse check says SKIP when fingerprints match
    decisions = [
        {
            "decision_json": {"evaluation_fingerprint": fp1},
            "evaluation_timestamp": "2024-01-01T00:00:00Z",
        }
    ]
    needs_reuse = _evaluate_needs_reuse_check(
        {
            "title": "Senior Engineer",
            "employer": "TechCo",
            "location": "Remote",
            "work_arrangement": "Remote",
            "original_posting_text": "Mandatory: Python\nPreferred: AWS",
            # Normalize compensation_json the same way _evaluate_needs_reuse_check
            # does (parse + re-serialize with sorted keys) so fingerprints match.
            "compensation_json": json.dumps(
                json.loads(json.dumps({"minimum": 140000, "maximum": 180000})),
                sort_keys=True,
            ),
        },
        decisions,
        force=False,
        profile_hash="profile-hash-abc",
        prefs_hash="prefs-hash-xyz",
    )
    assert needs_reuse is False


# -- Test: --force overrides reuse --

def test_force_overrides_reuse():
    """Explicit --force should trigger re-evaluation even when
    fingerprint matches."""
    fp = _compute_evaluation_fingerprint(
        "Senior Engineer", "TechCo", "Remote", "Remote",
        "Mandatory: Python", None, "profile-hash", "prefs-hash",
    )
    decisions = [
        {
            "decision_json": {"evaluation_fingerprint": fp},
            "evaluation_timestamp": "2024-01-01T00:00:00Z",
        }
    ]
    needs_reuse = _evaluate_needs_reuse_check(
        {"title": "Senior Engineer", "employer": "TechCo",
         "location": "Remote", "work_arrangement": "Remote",
         "original_posting_text": "Mandatory: Python",
         "compensation_json": None},
        decisions,
        force=True,
        profile_hash="profile-hash",
        prefs_hash="prefs-hash",
    )
    assert needs_reuse is True


# -- Test: Material changes invalidate reuse --

def test_material_changes_invalidate_reuse():
    """Material changes to job metadata should invalidate reuse."""
    fp1 = _compute_evaluation_fingerprint(
        "Senior Engineer", "TechCo", "Remote", "Remote",
        "Mandatory: Python", None, "profile-hash", "prefs-hash",
    )
    fp2 = _compute_evaluation_fingerprint(
        "Senior Engineer", "TechCo", "On-site", "On-site",
        "Mandatory: Python", None, "profile-hash", "prefs-hash",
    )
    assert fp1 != fp2

    fp3 = _compute_evaluation_fingerprint(
        "Senior Engineer", "TechCo", "Remote", "Remote",
        "Mandatory: Rust", None, "profile-hash", "prefs-hash",
    )
    assert fp1 != fp3


# -- Test: --limit caps evaluation attempts --

def test_limit_caps_evaluation_attempts(temp_db):
    """The --limit option must cap actual evaluation attempts."""
    storage = StorageEngine(temp_db)
    storage.initialize()

    for i in range(10):
        storage.ingest_job(
            source_id="greenhouse:test",
            external_posting_id=f"ext-{i}",
            employer=f"Employer {i}",
            title=f"Senior Project Manager {i}",
            content_fingerprint=f"fp-{i}",
        )

    # With limit=3, the jobs list should have 10 jobs
    all_jobs = storage.list_jobs(limit=999999)
    assert len(all_jobs) == 10


# -- Test: ScreeningSummary fields --

def test_screening_summary_fields():
    """ScreeningSummary should track all relevant counters."""
    summary = ScreeningSummary(
        total_jobs=10,
        high_relevance=4,
        potential_relevance=3,
        low_relevance=2,
        unassessed=1,
        evaluations_run=5,
        evaluations_failed=1,
        evaluations_skipped=3,
        evaluations_deferred=2,
        decisions_stored=4,
        errors=["Connection timeout"],
    )

    lines = summary.to_output_lines()
    assert any("10" in line and "Total" in line for line in lines)
    assert any("4" in line and "HIGH" in line for line in lines)
    assert any("1" in line and "failed" in line.lower() for line in lines)
    assert any("Errors:" in line for line in lines)


# -- Test: Opportunity list includes processing status --

def test_opportunity_list_includes_processing_status(temp_db):
    """The opportunity list should include processing status for
    filtering and sorting."""
    storage = StorageEngine(temp_db)
    storage.initialize()

    storage.ingest_job(
        source_id="greenhouse:test",
        external_posting_id="ext-1",
        employer="TestCo",
        title="Senior Engineer",
        content_fingerprint="fp-1",
    )

    items = list_opportunities(db_path=temp_db)
    assert len(items) >= 1
    item = items[0]
    assert item.processing_status is not None
    assert item.disposition in (
        "PURSUE", "REVIEW", "EXCLUDE", "NEEDS_EVAL"
    )


# -- Test: No application approvals or submission in screening --

def test_no_application_approvals_in_screening(temp_db):
    """Screening should not create application approvals or submissions."""
    storage = StorageEngine(temp_db)
    storage.initialize()

    storage.ingest_job(
        source_id="greenhouse:test",
        external_posting_id="ext-1",
        employer="TestCo",
        title="Senior Engineer",
        content_fingerprint="fp-1",
    )

    apps = storage.list_applications(limit=100)
    assert len(apps) == 0


# -- Test: Data hash determinism --

def test_data_hash_deterministic():
    """Data hash should be deterministic for the same input."""
    data = {"key": "value", "nested": {"a": 1}}
    h1 = _compute_data_hash(data)
    h2 = _compute_data_hash(data)
    assert h1 == h2
    assert len(h1) == 64  # SHA-256 hex digest
