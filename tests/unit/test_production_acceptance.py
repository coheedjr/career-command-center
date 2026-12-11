"""Production acceptance tests for Milestone 1.5 corrections (Fixes 1-4).

Tests authoritative atomic ingestion, rediscovery policy, dedup corrections,
and the `db import` CLI using ingest_job(). Uses exact expected record counts
and synthetic data only.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest

from src.storage import StorageEngine
from src.storage.dedup import (
    check_duplicate,
    determine_dedup_key,
    is_generic_careers_url,
    _normalize_url,
    _content_hash,
)


# ── Helpers ──────────────────────────────────────────────────────────

def _make_engine(tmp_path: Path) -> StorageEngine:
    """Create a StorageEngine pointing to a temp database."""
    return StorageEngine(tmp_path / "test.db")


# ═════════════════════════════════════════════════════════════════════
# Fix 1: Authoritative atomic ingestion
# ═════════════════════════════════════════════════════════════════════

class TestAuthoritativeIngestion:
    """Fix 1: Single ingest_job() authoritative operation."""

    def test_01_ingest_job_creates_record(self, tmp_path: Path) -> None:
        """ingest_job creates one canonical job and one source record."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        text = "We are hiring a Senior Data Engineer..."
        fp = _content_hash(text)
        result = engine.ingest_job(
            source_id="linkedin",
            external_posting_id="posting-12345",
            employer="Acme Corp",
            title="Senior Data Engineer",
            location="Remote",
            original_posting_text=text,
            content_fingerprint=fp,
        )

        assert result["action"] == "inserted"
        assert result["canonical_id"] is not None
        assert "source+external_id" in result["signals_used"]

        # Verify record counts: 1 job, 1 source
        status = engine.get_status()
        assert status["job_count"] == 1
        assert status["source_count"] == 1

    def test_02_repeated_ingest_returns_duplicate(self, tmp_path: Path) -> None:
        """Re-ingesting the same source+external_id returns duplicate action."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        text = "We are hiring a Senior Data Engineer..."
        fp = _content_hash(text)

        # First ingestion
        r1 = engine.ingest_job(
            source_id="linkedin",
            external_posting_id="posting-12345",
            employer="Acme Corp",
            title="Senior Data Engineer",
            original_posting_text=text,
            content_fingerprint=fp,
        )
        assert r1["action"] == "inserted"

        # Re-ingestion of identical source+external_id
        r2 = engine.ingest_job(
            source_id="linkedin",
            external_posting_id="posting-12345",
            employer="Acme Corp",
            title="Senior Data Engineer",
            original_posting_text=text,
            content_fingerprint=fp,
        )

        assert r2["action"] == "duplicate"
        assert r2["canonical_id"] == r1["canonical_id"]

        # Still only 1 job, 1 source
        status = engine.get_status()
        assert status["job_count"] == 1
        assert status["source_count"] == 1

    def test_03_ingest_via_cli_creates_one_record(self, tmp_path: Path) -> None:
        """CLI db import creates exactly one job from a valid job file."""
        from src.main import main

        sample_job = (
            Path(__file__).parent.parent / "fixtures" / "sample_job.md"
        )
        db_path = tmp_path / "test.db"

        main(["db", "init", "--db-path", str(db_path)])
        exit_code = main([
            "db", "import", str(sample_job),
            "--source-id", "test_cli",
            "--db-path", str(db_path),
        ])
        assert exit_code == 0

        # Connect and verify
        engine = StorageEngine(db_path)
        status = engine.get_status()
        assert status["job_count"] == 1
        assert status["source_count"] == 1

    def test_04_cli_re_import_returns_duplicate(self, tmp_path: Path) -> None:
        """Re-importing the same file returns duplicate."""
        from src.main import main

        sample_job = (
            Path(__file__).parent.parent / "fixtures" / "sample_job.md"
        )
        db_path = tmp_path / "test.db"

        main(["db", "init", "--db-path", str(db_path)])
        main([
            "db", "import", str(sample_job),
            "--source-id", "test_cli",
            "--db-path", str(db_path),
        ])

        # Re-import the same file
        exit_code = main([
            "db", "import", str(sample_job),
            "--source-id", "test_cli",
            "--db-path", str(db_path),
        ])
        assert exit_code == 0

        status = StorageEngine(db_path).get_status()
        assert status["job_count"] == 1

    def test_05_ingest_different_employers_distinct(self, tmp_path: Path) -> None:
        """Ingesting same title at different employers creates distinct jobs."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-1",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Acme is hiring a Data Engineer...",
        )
        engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-2",
            employer="Beta Inc",
            title="Data Engineer",
            original_posting_text="Beta is hiring a Data Engineer...",
        )

        status = engine.get_status()
        assert status["job_count"] == 2

    def test_06_ingest_with_requisition_id(self, tmp_path: Path) -> None:
        """Ingesting with employer requisition ID uses it as identity signal."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        result = engine.ingest_job(
            source_id="workday",
            employer_requisition_id="REQ-9999",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Acme Data Engineer posting...",
        )

        assert result["action"] == "inserted"
        assert "employer+requisition_id" in result["signals_used"]

        # Re-ingest same requisition from same employer
        result2 = engine.ingest_job(
            source_id="indeed",
            external_posting_id="indeed-abc",
            employer_requisition_id="REQ-9999",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Acme Data Engineer posting...",
        )

        assert result2["action"] == "duplicate"
        assert result2["canonical_id"] == result["canonical_id"]

        status = engine.get_status()
        assert status["job_count"] == 1
        assert status["source_count"] == 2  # Two sources for same job

    def test_07_ingest_with_compensation(self, tmp_path: Path) -> None:
        """Ingesting with compensation data stores it in canonical job."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-comp",
            employer="Acme Corp",
            title="Senior Data Engineer",
            compensation_json='{"currency": "USD", "min": 120000, "max": 160000}',
            original_posting_text="Senior Data Engineer at Acme...",
        )

        job = engine.get_job_by_id(
            engine.list_jobs()[0]["canonical_id"]
        )
        assert job["compensation_json"] is not None
        import json
        data = json.loads(job["compensation_json"])
        assert data["min"] == 120000

    def test_08_ingest_with_application_url(self, tmp_path: Path) -> None:
        """Ingesting with employer application URL persists it in source."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        result = engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-url",
            employer="Acme Corp",
            title="Data Engineer",
            employer_application_url="https://acme.com/apply/REQ-12345",
            original_posting_text="Data Engineer at Acme...",
        )

        job_id = result["canonical_id"]
        sources = engine.get_sources_for_job(job_id)
        assert len(sources) == 1
        assert sources[0]["employer_application_url"] == "https://acme.com/apply/REQ-12345"


# ═════════════════════════════════════════════════════════════════════
# Fix 2: Rediscovery policy
# ═════════════════════════════════════════════════════════════════════

class TestRediscoveryPolicy:
    """Fix 2: Rediscovery preserves metadata and timestamps."""

    def test_09_preserves_first_discovered_at(self, tmp_path: Path) -> None:
        """Rediscovery preserves the original first_discovered_at."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        first_seen = datetime(2025, 1, 15, 10, 0, 0, tzinfo=timezone.utc)

        result = engine.ingest_job(
            source_id="linkedin",
            external_posting_id="rediscover-me",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer posting...",
        )

        job_id = result["canonical_id"]
        # Manually set first_discovered_at to simulate past discovery
        with engine._connect() as conn:
            conn.execute(
                "UPDATE canonical_jobs SET first_discovered_at = ? "
                "WHERE canonical_id = ?",
                (first_seen.isoformat(), job_id),
            )
            conn.commit()

        # Rediscover with a different source
        engine.ingest_job(
            source_id="indeed",
            external_posting_id="indeed-rediscover",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer posting...",
        )

        job = engine.get_job_by_id(job_id)
        assert job["first_discovered_at"] == first_seen.isoformat()

    def test_10_adds_new_source_provenance(self, tmp_path: Path) -> None:
        """Rediscovery adds new source provenance records."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # First ingestion via linkedin
        engine.ingest_job(
            source_id="linkedin",
            external_posting_id="posting-001",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer at Acme...",
        )

        # Rediscover via indeed
        engine.ingest_job(
            source_id="indeed",
            external_posting_id="indeed-001",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer at Acme...",
        )

        status = engine.get_status()
        assert status["job_count"] == 1
        assert status["source_count"] == 2

        sources = engine.get_sources_for_job(
            engine.list_jobs()[0]["canonical_id"]
        )
        source_ids = {s["source_id"] for s in sources}
        assert "linkedin" in source_ids
        assert "indeed" in source_ids

    def test_11_no_redundant_source_records(self, tmp_path: Path) -> None:
        """Rediscovery with same source does not create redundant records."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # First ingestion
        engine.ingest_job(
            source_id="linkedin",
            external_posting_id="posting-001",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer at Acme...",
        )

        # Re-ingest from same source (same external_id)
        engine.ingest_job(
            source_id="linkedin",
            external_posting_id="posting-001",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer at Acme...",
        )

        status = engine.get_status()
        assert status["source_count"] == 1

    def test_12_preserves_application_history(self, tmp_path: Path) -> None:
        """Rediscovery preserves existing application records."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Ingest job
        result = engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-001",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer at Acme...",
        )
        job_id = result["canonical_id"]

        # Store an application
        engine.store_application(
            "app-001", job_id, status="submitted",
            confirmed_prior_application=True,
        )

        # Rediscover
        engine.ingest_job(
            source_id="indeed",
            external_posting_id="indeed-001",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer at Acme...",
        )

        # Application should still exist
        app = engine.get_application("app-001")
        assert app is not None
        assert app["status"] == "submitted"
        assert app["confirmed_prior_application"] is True

    def test_13_preserves_decision_history(self, tmp_path: Path) -> None:
        """Rediscovery preserves existing opportunity decisions."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Ingest job
        result = engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-001",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer at Acme...",
        )
        job_id = result["canonical_id"]

        # Store a decision
        engine.store_decision(
            {
                "opportunity_disposition": "PURSUE",
                "candidacy_priority": "STRONG",
                "reasons": [{"code": "EXPERIENCE_MATCH", "explanation": "Good fit"}],
            },
            canonical_job_id=job_id,
        )

        # Rediscover
        engine.ingest_job(
            source_id="indeed",
            external_posting_id="indeed-001",
            employer="Acme Corp",
            title="Data Engineer",
            original_posting_text="Data Engineer at Acme...",
        )

        # Decision should still exist
        decisions = engine.get_decisions_for_job(job_id)
        assert len(decisions) == 1
        assert decisions[0]["opportunity_disposition"] == "PURSUE"

    def test_14_preserves_existing_metadata(self, tmp_path: Path) -> None:
        """Rediscovery preserves existing metadata fields."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Ingest with metadata
        text = "Data Engineer at Acme in SF..."
        fp = _content_hash(text)
        result = engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-meta",
            employer="Acme Corp",
            title="Data Engineer",
            location="San Francisco, CA",
            work_arrangement="Hybrid",
            compensation_json='{"currency": "USD", "min": 130000}',
            employer_requisition_id="REQ-META-001",
            original_posting_text=text,
            content_fingerprint=fp,
        )
        job_id = result["canonical_id"]

        # Rediscover (no metadata provided in rediscover)
        engine.ingest_job(
            source_id="indeed",
            external_posting_id="indeed-meta",
            employer="Acme Corp",
            title="Data Engineer",
        )

        # Verify metadata preserved
        job = engine.get_job_by_id(job_id)
        assert job["location"] == "San Francisco, CA"
        assert job["work_arrangement"] == "Hybrid"
        assert job["employer_requisition_id"] == "REQ-META-001"
        assert job["content_fingerprint"] == fp
        assert job["compensation_json"] is not None


# ═════════════════════════════════════════════════════════════════════
# Fix 3: Dedup corrections
# ═════════════════════════════════════════════════════════════════════

class TestDedupCorrections:
    """Fix 3: Dedup defect corrections."""

    def test_15_generic_url_no_dedup(self) -> None:
        """Generic career-page URLs must not participate in dedup."""
        assert is_generic_careers_url("https://company.com/careers") is True
        assert is_generic_careers_url("https://company.com/jobs/") is True
        assert is_generic_careers_url("https://company.com/careers/?x=1") is True
        assert is_generic_careers_url("https://company.com/work-at-acme") is True

        # Non-generic URLs should NOT be detected as generic
        assert is_generic_careers_url(
            "https://company.com/careers/12345/job-posting"
        ) is False
        assert is_generic_careers_url(
            "https://company.com/apply/REQ-9999"
        ) is False

    def test_16_content_fingerprint_requires_employer_title_location(self, tmp_path: Path) -> None:
        """Content fingerprint matching requires matching employer, title, AND location."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Ingest a job at a specific location
        engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-a",
            employer="Acme Corp",
            title="Data Engineer",
            location="Remote",
            original_posting_text="Data Engineer position at Acme Corp...",
        )

        # Try to find via content fingerprint with different location
        engine.ingest_job(
            source_id="workday",
            external_posting_id="post-b",
            employer="Acme Corp",
            title="Data Engineer",
            location="New York, NY",  # Different location
            original_posting_text="Data Engineer position at Acme Corp...",
        )

        status = engine.get_status()
        # Should be 2 distinct jobs (different locations)
        assert status["job_count"] == 2

    def test_17_conflicting_requisitions_block_merge(self, tmp_path: Path) -> None:
        """Conflicting verified requisition IDs prevent automatic merging."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Ingest job A with req REQ-A
        engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-a",
            employer="Acme Corp",
            title="Data Engineer",
            employer_requisition_id="REQ-A",
            original_posting_text="Data Engineer posting A...",
        )

        # Try to ingest job B with different req REQ-B via content URL match
        # Since REQ-A exists, weaker signals should not merge
        engine.ingest_job(
            source_id="indeed",
            external_posting_id="post-b",
            employer="Acme Corp",
            title="Data Engineer",
            employer_requisition_id="REQ-B",
            original_posting_text="Data Engineer posting B different text...",
        )

        status = engine.get_status()
        # Should be 2 distinct jobs (different requisition IDs)
        assert status["job_count"] == 2

    def test_18_url_normalization_preserves_query_params(self) -> None:
        """URL normalization preserves meaningful query params and fragments."""
        # Tracking params should be stripped
        url = "https://company.bamboohr.com/careers/456?utm_source=linkedin&fbclid=abc"
        normalized = _normalize_url(url)
        assert normalized is not None
        assert "456" in normalized
        assert "utm_source" not in normalized
        assert "fbclid" not in normalized

        # Meaningful query params should be preserved
        url2 = "https://company.com/apply?req=REQ-9999&dept=eng"
        normalized2 = _normalize_url(url2)
        assert normalized2 is not None
        assert "req=REQ-9999" in normalized2

        # Fragment should be preserved
        url3 = "https://company.com/careers/456#section-salary"
        normalized3 = _normalize_url(url3)
        assert normalized3 is not None
        assert "#section-salary" in normalized3

    def test_19_identical_description_different_employers(self, tmp_path: Path) -> None:
        """Identical descriptions at different employers must not collide."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Job at Acme with identical description text
        engine.ingest_job(
            source_id="linkedin",
            external_posting_id="post-acme",
            employer="Acme Corp",
            title="Data Engineer",
            location="Remote",
            original_posting_text="We are looking for a Data Engineer. Requirements: Python, SQL...",
        )

        # Job at Beta with identical description text
        engine.ingest_job(
            source_id="indeed",
            external_posting_id="post-beta",
            employer="Beta Inc",
            title="Data Engineer",
            location="Remote",
            original_posting_text="We are looking for a Data Engineer. Requirements: Python, SQL...",
        )

        status = engine.get_status()
        # Must be 2 distinct jobs
        assert status["job_count"] == 2
        employers = {j["employer"] for j in engine.list_jobs()}
        assert employers == {"Acme Corp", "Beta Inc"}
