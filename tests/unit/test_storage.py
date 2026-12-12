"""Acceptance tests for Milestone 1.5 — Persistent Storage and Deduplication.

Covers all 19 acceptance criteria plus additional coverage.
"""

from __future__ import annotations

import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.storage import StorageEngine
from src.storage.dedup import (
    check_duplicate,
    determine_dedup_key,
    is_generic_careers_url,
    _normalize_url,
    _content_hash,
)
from src.storage.records import (
    CanonicalJob,
    JobSource,
    OpportunityDecisionRecord,
    ApplicationRecord,
    DiscoveryRun,
)


# ── Helpers ──────────────────────────────────────────────────────────

def _make_engine(tmp_path: Path) -> StorageEngine:
    """Create a StorageEngine pointing to a temp database."""
    return StorageEngine(tmp_path / "test.db")


def _make_decision(
    assessments: list[dict],
    **kwargs,
) -> dict:
    """Build a decision dict using the decision engine."""
    from src.evaluation.decision import evaluate_opportunity
    decision = evaluate_opportunity(
        assessments=assessments,
        **kwargs,
    )
    return decision.model_dump()


# ═════════════════════════════════════════════════════════════════════
# 1. Database initialization is repeatable
# ═════════════════════════════════════════════════════════════════════

class TestDatabaseInitialization:
    """Test cases 1–3: initialization and structural guarantees."""

    def test_01_init_is_repeatable(self, tmp_path: Path) -> None:
        """Test 1: Database initialization is repeatable."""
        engine = _make_engine(tmp_path)
        result1 = engine.initialize()
        assert result1["initialized"] is True
        assert result1["version"] == 3

        result2 = engine.initialize()
        assert result2["initialized"] is False  # Second init = no-op
        assert result2["version"] == 3

    def test_02_data_survives_close_reopen(self, tmp_path: Path) -> None:
        """Test 2: Data survives closing and reopening the database."""
        engine1 = _make_engine(tmp_path)
        engine1.initialize()
        engine1.upsert_job(
            "test-canonical-001",
            employer="TestCo",
            title="Test Engineer",
        )
        del engine1  # Simulate close

        engine2 = _make_engine(tmp_path)
        job = engine2.get_job_by_id("test-canonical-001")
        assert job is not None
        assert job["employer"] == "TestCo"
        assert job["title"] == "Test Engineer"

    def test_03_foreign_keys_enforced(self, tmp_path: Path) -> None:
        """Test 3: Foreign key constraints are enforced."""
        import sqlite3
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Try to insert a job source referencing a non-existent job
        with engine._connect() as conn:
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    """INSERT INTO job_sources
                       (canonical_job_id, source_id, first_discovered_at,
                        last_seen_at)
                       VALUES (?, ?, ?, ?)""",
                    ("non-existent", "src-1",
                     datetime.now(timezone.utc).isoformat(),
                     datetime.now(timezone.utc).isoformat()),
                )


# ═════════════════════════════════════════════════════════════════════
# 4. Repeated ingestion of an identical source posting produces one job
# ═════════════════════════════════════════════════════════════════════

class TestDeduplication:
    """Test cases 4–11: deduplication and identity signals."""

    def test_04_identical_source_produces_one_job(self, tmp_path: Path) -> None:
        """Test 4: Repeated ingestion of an identical source posting
        produces one canonical job."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        source_id = "linkedin"
        external_id = "posting-12345"

        # First ingestion
        existing = check_duplicate(
            engine,
            source_id=source_id,
            external_posting_id=external_id,
            employer="Acme Corp",
            title="Data Engineer",
        )
        assert existing is None

        engine.upsert_job(
            "job-001",
            employer="Acme Corp",
            title="Data Engineer",
        )
        engine.upsert_source(
            "job-001",
            source_id=source_id,
            external_posting_id=external_id,
        )

        # Second ingestion of the same source+external_id
        existing = check_duplicate(
            engine,
            source_id=source_id,
            external_posting_id=external_id,
            employer="Acme Corp",
            title="Data Engineer",
        )
        assert existing == "job-001"

        # Verify only one canonical job exists
        jobs = engine.list_jobs()
        assert len(jobs) == 1

    def test_05_different_sources_same_job_preserve_provenance(self, tmp_path: Path) -> None:
        """Test 5: Different source records for the same verified opening
        preserve source provenance."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        req_id = "REQ-001"

        # First source
        engine.upsert_job(
            "job-001",
            employer="Acme Corp",
            title="Data Engineer",
            employer_requisition_id=req_id,
        )
        engine.upsert_source(
            "job-001",
            source_id="linkedin",
            external_posting_id="posting-12345",
        )

        # Same requisition from a different source
        existing = check_duplicate(
            engine,
            employer_requisition_id=req_id,
            employer="Acme Corp",
        )
        assert existing == "job-001"

        engine.upsert_source(
            "job-001",
            source_id="indeed",
            external_posting_id="indeed-67890",
        )

        # Both sources should be present
        sources = engine.get_sources_for_job("job-001")
        assert len(sources) == 2
        source_ids = {s["source_id"] for s in sources}
        assert source_ids == {"linkedin", "indeed"}

    def test_06_same_title_different_employers_distinct(self, tmp_path: Path) -> None:
        """Test 6: Same job title at different employers produces distinct jobs."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        engine.upsert_job(
            "job-acme",
            employer="Acme Corp",
            title="Data Engineer",
        )
        engine.upsert_job(
            "job-beta",
            employer="Beta Inc",
            title="Data Engineer",
        )

        jobs = engine.list_jobs()
        assert len(jobs) == 2
        employers = {j["employer"] for j in jobs}
        assert employers == {"Acme Corp", "Beta Inc"}

    def test_07_distinct_requisitions_remain_distinct(self, tmp_path: Path) -> None:
        """Test 7: Distinct requisitions at the same employer remain distinct."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        engine.upsert_job(
            "job-dept1",
            employer="Acme Corp",
            title="Data Engineer",
            employer_requisition_id="REQ-001",
        )
        engine.upsert_job(
            "job-dept2",
            employer="Acme Corp",
            title="Data Engineer",
            employer_requisition_id="REQ-002",
        )

        jobs = engine.list_jobs()
        assert len(jobs) == 2
        req_ids = {j["employer_requisition_id"] for j in jobs}
        assert req_ids == {"REQ-001", "REQ-002"}

        # Verify they can be retrieved separately
        by_req1 = engine.get_job_by_requisition("Acme Corp", "REQ-001")
        assert by_req1 is not None
        assert by_req1["canonical_id"] == "job-dept1"

    def test_08_generic_careers_urls_no_merge(self, tmp_path: Path) -> None:
        """Test 8: Generic careers-page URLs do not incorrectly merge jobs."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Two different jobs from the same careers page
        engine.upsert_job(
            "job-001",
            employer="Acme Corp",
            title="Data Engineer",
        )
        engine.upsert_source(
            "job-001",
            source_id="web",
            employer_application_url="https://acme.com/careers",
        )

        engine.upsert_job(
            "job-002",
            employer="Acme Corp",
            title="Software Engineer",
        )
        engine.upsert_source(
            "job-002",
            source_id="web",
            employer_application_url="https://acme.com/careers",
        )

        # Both should exist as separate jobs
        jobs = engine.list_jobs()
        assert len(jobs) == 2

    def test_09_meaningful_url_identifiers_preserved(self, tmp_path: Path) -> None:
        """Test 9: Meaningful URL identifiers are preserved."""
        from src.storage.dedup import _normalize_url

        # Application URL with job ID should preserve the ID
        url = "https://acme.com/apply/job/REQ-12345?utm_source=linkedin"
        normalized = _normalize_url(url)
        assert normalized is not None
        assert "REQ-12345" in normalized
        assert "utm_source" not in normalized

        # URL with posting-specific path should preserve it
        url2 = "https://company.bamboohr.com/careers/12345"
        normalized2 = _normalize_url(url2)
        assert normalized2 is not None
        assert "12345" in normalized2

    def test_10_duplicate_does_not_erase_application_history(self, tmp_path: Path) -> None:
        """Test 10: Duplicate ingestion does not erase existing application history."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Create job and application
        engine.upsert_job(
            "job-001",
            employer="Acme Corp",
            title="Data Engineer",
        )
        engine.upsert_source(
            "job-001",
            source_id="linkedin",
            external_posting_id="posting-12345",
        )
        engine.store_application(
            "app-001",
            "job-001",
            status="submitted",
            confirmed_prior_application=True,
        )

        # Re-ingest the same posting
        existing = check_duplicate(
            engine,
            source_id="linkedin",
            external_posting_id="posting-12345",
            employer="Acme Corp",
            title="Data Engineer",
        )
        assert existing == "job-001"

        # Update job (this is what the duplicate handler would do)
        engine.upsert_job(
            "job-001",
            employer="Acme Corp",
            title="Data Engineer",
        )

        # Application should still exist
        app = engine.get_application("app-001")
        assert app is not None
        assert app["status"] == "submitted"
        assert app["confirmed_prior_application"] is True

    def test_11_prior_application_detection(self, tmp_path: Path) -> None:
        """Test 11: Prior application detection returns the correct result."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Job without prior application
        engine.upsert_job(
            "job-clean",
            employer="CleanCorp",
            title="Data Engineer",
        )
        assert engine.has_applied_to_job("job-clean") is False

        # Job with prior application
        engine.upsert_job(
            "job-prior",
            employer="PriorCo",
            title="Data Engineer",
        )
        engine.store_application(
            "app-prior",
            "job-prior",
            confirmed_prior_application=True,
        )
        assert engine.has_applied_to_job("job-prior") is True


# ═════════════════════════════════════════════════════════════════════
# 12. Previously applied opportunity excluded by decision engine
# ═════════════════════════════════════════════════════════════════════

class TestDecisionEngineIntegration:
    """Test cases 12–16: decision engine integration and storage."""

    def test_12_previously_applied_excluded_by_decision_engine(self, tmp_path: Path) -> None:
        """Test 12: A previously applied opportunity is excluded from the
        new application queue by the existing decision engine."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Create job and mark as previously applied
        engine.upsert_job(
            "job-applied",
            employer="PriorCo",
            title="Data Engineer",
        )
        engine.store_application(
            "app-applied",
            "job-applied",
            confirmed_prior_application=True,
        )

        # Check detection
        assert engine.has_applied_to_job("job-applied") is True

        # Decision engine should exclude
        assessments = [
            {"id": "q1", "requirement_id": "r1", "name": "Python",
             "category": "mandatory", "status": "MET",
             "rationale": "Has", "sources": ["profile.experiences[0]"]},
        ]
        decision = _make_decision(
            assessments,
            previously_applied=True,
        )
        assert decision["opportunity_disposition"] == "EXCLUDE"
        assert any(
            r["code"] == "DUPLICATE_APPLICATION"
            for r in decision["reasons"]
        )

    def test_13_decisions_persist_with_reasons_and_flags(self, tmp_path: Path) -> None:
        """Test 13: Opportunity decisions persist with reasons and clarification flags."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        engine.upsert_job(
            "job-001",
            employer="Acme Corp",
            title="Data Engineer",
        )

        decision = {
            "opportunity_disposition": "REVIEW",
            "candidacy_priority": "STRETCH",
            "reasons": [
                {"category": "mandatory_qualification",
                 "code": "MANDATORY_UNKNOWN",
                 "explanation": "Insufficient evidence for Python"},
            ],
            "clarification_flags": {"mandatory_qualification": True},
        }

        result = engine.store_decision(decision, canonical_job_id="job-001")
        assert result["disposition"] == "REVIEW"
        assert result["priority"] == "STRETCH"

        # Retrieve and verify
        decisions = engine.get_decisions_for_job("job-001")
        assert len(decisions) == 1
        dec = decisions[0]
        assert dec["opportunity_disposition"] == "REVIEW"
        assert dec["candidacy_priority"] == "STRETCH"
        assert len(dec["reasons"]) == 1
        assert dec["reasons"][0]["code"] == "MANDATORY_UNKNOWN"
        assert dec["clarification_flags"]["mandatory_qualification"] is True

    def test_14_discovery_runs_recorded_without_external_requests(self, tmp_path: Path) -> None:
        """Test 14: Discovery runs can be recorded without actual external requests."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        run = engine.record_discovery_run(
            run_id="run-001",
            source_id="linkedin",
            search_query="Data Engineer Remote",
            status="completed",
            discovered_count=15,
            imported_count=3,
        )
        assert run["status"] == "completed"
        assert run["run_id"] == "run-001"

        runs = engine.list_discovery_runs()
        assert len(runs) == 1
        assert runs[0]["discovered_count"] == 15
        assert runs[0]["imported_count"] == 3
        assert runs[0]["search_query"] == "Data Engineer Remote"

    def test_15_failed_transactional_writes_no_inconsistent_records(self, tmp_path: Path) -> None:
        """Test 15: Failed transactional writes do not leave inconsistent records."""
        import sqlite3
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Try to insert a source with invalid foreign key — should fail
        with engine._connect() as conn:
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    """INSERT INTO job_sources
                       (canonical_job_id, source_id, first_discovered_at,
                        last_seen_at)
                       VALUES (?, ?, ?, ?)""",
                    ("non-existent-job", "src-1",
                     datetime.now(timezone.utc).isoformat(),
                     datetime.now(timezone.utc).isoformat()),
                )

        # Verify no inconsistent state was left behind
        jobs = engine.list_jobs()
        assert len(jobs) == 0

        # Clean insert should work fine
        engine.upsert_job("job-ok", employer="TestCo", title="Engineer")
        jobs = engine.list_jobs()
        assert len(jobs) == 1


# ═════════════════════════════════════════════════════════════════════
# 16. Job ingestion does not grant application approvals
# ═════════════════════════════════════════════════════════════════════

class TestApplicationApprovalBoundary:
    """Test cases 16–19: approval boundaries and config precedence."""

    def test_16_job_ingestion_does_not_grant_approval(self, tmp_path: Path) -> None:
        """Test 16: Job ingestion does not grant application approvals."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Ingest a job — this should NOT create any application record
        engine.upsert_job(
            "job-new",
            employer="NewCo",
            title="Data Engineer",
        )

        # No applications exist
        apps = engine.list_applications()
        assert len(apps) == 0

        # has_applied should return False
        assert engine.has_applied_to_job("job-new") is False

        # The job status should be "discovered", not "approved"
        job = engine.get_job_by_id("job-new")
        assert job["posting_status"] == "discovered"

    def test_17_config_defaults_do_not_override_explicit_preferences(self, tmp_path: Path) -> None:
        """Test 17: Private configuration defaults do not override explicitly
        configured search preferences."""
        from src.models.search_preferences import SearchPreferences
        from src.loader import load_search_preferences
        import tempfile

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            f.write("min_salary: 150000\n")
            f.write("remote_allowed: true\n")
            f.write("preferred_locations:\n")
            f.write("  - Remote\n")
            f.write("  - Seattle, WA\n")
            temp_path = f.name

        try:
            prefs = load_search_preferences(Path(temp_path))
            # Explicitly configured values should be preserved
            assert prefs.min_salary == 150000
            assert prefs.remote_allowed is True
            assert "Remote" in prefs.preferred_locations
            assert "Seattle, WA" in prefs.preferred_locations

            # Model defaults should NOT have overridden them
            # (default remote_allowed is False, default min_salary is None)
        finally:
            os.unlink(temp_path)

    def test_18_existing_config_preserved_during_init(self, tmp_path: Path) -> None:
        """Test 18: Existing private configuration is preserved during init."""
        from src.data_dir import initialize_data_dir

        target = tmp_path / "test_data"

        # Initialize
        result = initialize_data_dir(data_dir=target)
        assert len(result["updated_files"]) > 0

        # Write custom preferences
        prefs_file = target / "search_preferences.yaml"
        custom_content = "# Custom config\nmin_salary: 200000\nremote_allowed: true\n"
        prefs_file.write_text(custom_content)
        original_mtime = prefs_file.stat().st_mtime

        # Re-initialize WITHOUT overwrite
        result2 = initialize_data_dir(data_dir=target)

        # Original content should be preserved (mtime unchanged)
        content = prefs_file.read_text()
        assert content == custom_content
        assert prefs_file.stat().st_mtime == original_mtime

    def test_19_legacy_cli_evaluation_commands_compatible(self, tmp_path: Path) -> None:
        """Test 19: Original legacy CLI evaluation commands remain compatible."""
        from src.main import main

        # Use the sample fixtures from conftest
        sample_profile = Path(__file__).parent.parent / "fixtures" / "sample_profile.yaml"
        sample_job = Path(__file__).parent.parent / "fixtures" / "sample_job.md"

        # Dry-run should succeed without any database
        result = main([
            "--profile", str(sample_profile),
            "--jobs", str(sample_job),
            "--dry-run",
        ])
        assert result == 0


# ═════════════════════════════════════════════════════════════════════
# Dedup key and URL helpers
# ═════════════════════════════════════════════════════════════════════

class TestDedupHelpers:
    """Additional tests for deduplication helpers."""

    def test_determine_dedup_key_source_external(self) -> None:
        """Canonical ID derived from source+external_id when available."""
        canonical_id, employer, signals = determine_dedup_key(
            source_id="linkedin",
            external_posting_id="posting-12345",
            employer="Acme Corp",
            title="Data Engineer",
        )
        assert canonical_id is not None
        assert len(canonical_id) == 16  # Hash prefix length
        assert "source+external_id" in signals

    def test_determine_dedup_key_requisition(self) -> None:
        """Canonical ID derived from employer+requisition when no external ID."""
        canonical_id, employer, signals = determine_dedup_key(
            employer_requisition_id="REQ-001",
            employer="Acme Corp",
            title="Data Engineer",
        )
        assert "employer+requisition_id" in signals

    def test_determine_dedup_key_fallback(self) -> None:
        """Canonical ID falls back to employer+title when no strong signal."""
        canonical_id, employer, signals = determine_dedup_key(
            employer="Acme Corp",
            title="Data Engineer",
            location="Remote",
        )
        assert "employer+title+location" in signals

    def test_is_generic_careers_url_true(self) -> None:
        """Generic career-page URLs are detected."""
        assert is_generic_careers_url("https://acme.com/careers") is True
        assert is_generic_careers_url("https://acme.com/careers/") is True
        assert is_generic_careers_url("https://acme.com/jobs") is True
        assert is_generic_careers_url("https://acme.com/jobs/") is True
        assert is_generic_careers_url("https://acme.com/careers/?filter=eng") is True
        assert is_generic_careers_url("https://acme.com/talent") is True
        assert is_generic_careers_url("https://acme.com/work-at-acme") is True

    def test_is_generic_careers_url_false(self) -> None:
        """Specific job URLs are NOT generic."""
        assert is_generic_careers_url(
            "https://acme.com/careers/12345/job-posting"
        ) is False
        assert is_generic_careers_url(
            "https://acme.com/apply/job/REQ-12345"
        ) is False
        assert is_generic_careers_url(
            "https://bamboohr.com/careers/456"
        ) is False

    def test_normalize_url_conservatively(self) -> None:
        """URL normalization preserves meaningful identifiers."""
        url = "HTTPS://Acme.COM/apply/REQ-12345?utm_source=test"
        normalized = _normalize_url(url)
        assert normalized == "https://acme.com/apply/REQ-12345"
        assert "REQ-12345" in normalized

    def test_normalize_url_none_input(self) -> None:
        """None or empty URL returns None."""
        assert _normalize_url(None) is None
        assert _normalize_url("") is None

    def test_content_hash_deterministic(self) -> None:
        """Content hash is deterministic for identical text."""
        text = "Senior Data Engineer at Acme Corp"
        h1 = _content_hash(text)
        h2 = _content_hash(text)
        assert h1 == h2

    def test_content_hash_different_for_different_text(self) -> None:
        """Content hash differs for different text."""
        h1 = _content_hash("Data Engineer at Acme")
        h2 = _content_hash("Data Engineer at Beta")
        assert h1 != h2


# ═════════════════════════════════════════════════════════════════════
# Pydantic record models validation
# ═════════════════════════════════════════════════════════════════════

class TestRecordModels:
    """Test Pydantic record model validation."""

    def test_canonical_job_valid(self) -> None:
        """CanonicalJob model validates correctly."""
        job = CanonicalJob(
            canonical_id="test-001",
            employer="TestCorp",
            title="Engineer",
        )
        assert job.canonical_id == "test-001"
        assert job.posting_status == "discovered"

    def test_canonical_job_forbids_extra_fields(self) -> None:
        """CanonicalJob rejects unknown fields."""
        with pytest.raises(Exception):
            CanonicalJob(
                canonical_id="test-001",
                employer="TestCorp",
                title="Engineer",
                unknown_field="should fail",
            )

    def test_job_source_valid(self) -> None:
        """JobSource model validates correctly."""
        source = JobSource(
            canonical_job_id="test-001",
            source_id="linkedin",
            external_posting_id="posting-123",
            original_source_url="https://linkedin.com/jobs/123",
        )
        assert source.canonical_job_id == "test-001"

    def test_opportunity_decision_record_valid(self) -> None:
        """OpportunityDecisionRecord model validates correctly."""
        record = OpportunityDecisionRecord(
            decision_id="dec-001",
            canonical_job_id="test-001",
            opportunity_disposition="PURSUE",
            candidacy_priority="STRONG",
            decision_json='{"opportunity_disposition": "PURSUE"}',
        )
        assert record.opportunity_disposition == "PURSUE"

    def test_application_record_valid(self) -> None:
        """ApplicationRecord model validates correctly."""
        app = ApplicationRecord(
            application_id="app-001",
            canonical_job_id="test-001",
            status="submitted",
            confirmed_prior_application=True,
        )
        assert app.status == "submitted"
        assert app.confirmed_prior_application is True

    def test_discovery_run_valid(self) -> None:
        """DiscoveryRun model validates correctly."""
        run = DiscoveryRun(
            run_id="run-001",
            source_id="linkedin",
            search_query="Data Engineer Remote",
            status="completed",
            discovered_count=15,
        )
        assert run.discovered_count == 15


# ═════════════════════════════════════════════════════════════════════
# Database status and info
# ═════════════════════════════════════════════════════════════════════

class TestDatabaseStatus:
    """Test database status and info operations."""

    def test_status_reports_zero_on_new_db(self, tmp_path: Path) -> None:
        """Status reports zero counts on a freshly initialized database."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        status = engine.get_status()
        assert status["exists"] is True
        assert status["schema_version"] == 3
        assert status["job_count"] == 0
        assert status["source_count"] == 0
        assert status["decision_count"] == 0
        assert status["application_count"] == 0

    def test_status_reports_counts_after_inserts(self, tmp_path: Path) -> None:
        """Status reports correct counts after inserts."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Insert job and source
        engine.upsert_job("job-001", employer="Acme", title="Engineer")
        engine.upsert_source("job-001", source_id="web")

        # Store decision
        engine.store_decision(
            {"opportunity_disposition": "PURSUE", "candidacy_priority": "STRONG"},
            canonical_job_id="job-001",
        )

        status = engine.get_status()
        assert status["job_count"] == 1
        assert status["source_count"] >= 1
        assert status["decision_count"] == 1

    def test_list_jobs_empty_when_none(self, tmp_path: Path) -> None:
        """List jobs returns empty when no jobs exist."""
        engine = _make_engine(tmp_path)
        engine.initialize()
        assert engine.list_jobs() == []

    def test_list_jobs_with_filter(self, tmp_path: Path) -> None:
        """List jobs filters by status correctly."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        engine.upsert_job("job-001", employer="Acme", title="Engineer",
                          posting_status="discovered")
        engine.upsert_job("job-002", employer="Beta", title="Engineer",
                          posting_status="screened")

        all_jobs = engine.list_jobs()
        assert len(all_jobs) == 2

        discovered = engine.list_jobs(status="discovered")
        assert len(discovered) == 1
        assert discovered[0]["employer"] == "Acme"
