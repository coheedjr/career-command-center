"""Offline production integration tests for Milestone 2.1 — Discovery.

Covers:
  1. Configuration loads a Greenhouse board correctly.
  2. Valid API response produces normalized job records.
  3. Full job descriptions and meaningful identifiers are preserved.
  4. Missing compensation does not cause invented values or rejection.
  5. Malformed individual postings handled without losing other valid postings.
  6. A discovery run persists retrieved jobs through ingest_job().
  7. Repeated discovery does not create duplicate canonical jobs.
  8. Source provenance and timestamps remain correct.
  9. Different employers with overlapping external IDs remain distinct.
  10. A failed source does not prevent other sources from completing.
  11. HTTP timeouts, rate limits and malformed responses are handled.
  12. Dry-run makes no persistent database changes.
  13. Discovery does not create application approvals or submission records.
  14. Legacy CLI commands remain compatible.
  15. Private configuration remains authoritative over embedded profile defaults.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from src.storage import StorageEngine
from src.discovery.base import DiscoverySource
from src.discovery.engine import (
    DiscoveryConfig,
    DiscoveryEngine,
    DiscoverySourceConfig,
    DiscoverySummary,
)
from src.discovery.exceptions import (
    DiscoveryError,
    DiscoveryHTTPError,
    DiscoveryTimeoutError,
    DiscoveryConnectionError,
    DiscoveryRateLimitError,
    DiscoveryAdapterError,
)
from src.main import main


# ── Fixtures ─────────────────────────────────────────────────────────


def _make_engine(tmp_path: Path) -> StorageEngine:
    """Create a StorageEngine pointing to a temp database."""
    return StorageEngine(tmp_path / "test.db")


# Synthetic Greenhouse API response (matches documented API contract)
# https://docs.greenhouse.io/job-board
#
# Key fields on the listing endpoint:
#   - jobs[]          — array of job objects (NOT "results")
#   - jobs[].id       — Greenhouse internal job ID
#   - requisition_id  — employer's requisition number
#   - company_name    — employer display name
#   - location        — {"name": "City, State"} (single object)
#   - absolute_url    — application URL
#   - content         — HTML job description
#   - first_published — ISO-8601 creation timestamp
#   - updated_at      — ISO-8601 last-modified timestamp
#   - rendering_options.work_arrangement — explicit work arrangement
#   - pay_scales / pay_input_ranges — None on listing endpoint
_GREENHOUSE_LISTING = {
    "jobs": [
        {
            "id": 12345,
            "title": "Senior Data Engineer",
            "requisition_id": "REQ-001",
            "company_name": "Test Board",
            "content": "<h1>Senior Data Engineer</h1>"
                       "<p>Build ETL pipelines.</p>"
                       "<p>Salary: $140,000–$170,000.</p>",
            "absolute_url": "https://job-boards.greenhouse.io/testboard/jobs/12345",
            "first_published": "2026-01-15T10:00:00Z",
            "updated_at": "2026-01-15T12:00:00Z",
            "location": {"name": "New York, NY"},
            # pay_scales / pay_input_ranges are None on the listing endpoint
            "pay_scales": None,
            "pay_input_ranges": None,
            "rendering_options": {"work_arrangement": "Remote"},
        },
        {
            "id": 12346,
            "title": "Data Engineer",
            "requisition_id": "REQ-002",
            "company_name": "Test Board",
            "content": "<h1>Data Engineer</h1>"
                       "<p>Work on data platforms.</p>",
            "absolute_url": "https://job-boards.greenhouse.io/testboard/jobs/12346",
            "first_published": "2026-01-16T08:00:00Z",
            "updated_at": None,
            "location": {"name": "San Francisco, CA"},
            "pay_scales": None,
            "pay_input_ranges": None,
            "rendering_options": {},
        },
    ],
}

_GREENHOUSE_NO_COMPACTION = {
    "jobs": [
        {
            "id": 99999,
            "title": "Marketing Coordinator",
            "requisition_id": "MKT-001",
            "company_name": "Test Board",
            "content": "<h1>Marketing Coordinator</h1><p>General role.</p>",
            "absolute_url": "https://job-boards.greenhouse.io/testboard/jobs/99999",
            "first_published": "2026-02-01T12:00:00Z",
            "updated_at": None,
            "location": {"name": "Austin, TX"},
            "pay_scales": None,
            "pay_input_ranges": None,
            "rendering_options": {},
        },
    ],
}

_GREENHOUSE_BAD_JOBS = {
    "jobs": [
        {
            "id": 100,
            "title": "Valid Job",
            "requisition_id": "VALID-001",
            "company_name": "Test Board",
            "content": "<h1>Valid Job</h1><p>Good description.</p>",
            "absolute_url": "https://job-boards.greenhouse.io/testboard/jobs/100",
            "first_published": "2026-03-01T10:00:00Z",
            "updated_at": None,
            "location": {"name": "Boston, MA"},
            "pay_scales": None,
            "pay_input_ranges": None,
            "rendering_options": {},
        },
        {
            # Missing title — should be skipped by the adapter
            "id": 101,
            "content": None,
        },
        {
            "id": 102,
            "title": "Another Valid Job",
            "requisition_id": "VALID-002",
            "company_name": "Test Board",
            "content": "<h1>Another Valid Job</h1><p>Also good.</p>",
            "absolute_url": "https://job-boards.greenhouse.io/testboard/jobs/102",
            "first_published": "2026-03-02T10:00:00Z",
            "updated_at": None,
            "location": {"name": "Chicago, IL"},
            "pay_scales": None,
            "pay_input_ranges": None,
            "rendering_options": {},
        },
    ],
}


# Synthetic Greenhouse response class for mocking
class _MockGreenhouseResponse:
    """Simulates an httpx.Response object."""

    def __init__(self, status_code: int, json_data: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._json_data = json_data or {}
        self.text = text

    def json(self) -> dict:
        return self._json_data


# ── Test 1: Configuration loads a Greenhouse board correctly ────────


class TestConfiguration:
    """Test cases 1 and 15: configuration loading and authority."""

    def test_01_discovery_source_config_from_dict(self) -> None:
        """Test 1: Configuration loads a Greenhouse board correctly."""
        data = {
            "adapter_name": "greenhouse",
            "board_token": "examplecompany",
            "employer": "Example Company",
        }
        cfg = DiscoverySourceConfig.from_dict(data)
        assert cfg.adapter_name == "greenhouse"
        assert cfg.board_token == "examplecompany"
        assert cfg.employer == "Example Company"

    def test_01b_discovery_source_config_missing_adapter_fails(self) -> None:
        """Missing adapter_name raises ValueError."""
        with pytest.raises(ValueError, match="adapter_name"):
            DiscoverySourceConfig.from_dict({})

    def test_01c_discovery_source_config_missing_board_token_fails(self) -> None:
        """Missing board_token raises ValueError."""
        with pytest.raises(ValueError, match="board_token"):
            DiscoverySourceConfig.from_dict({"adapter_name": "greenhouse"})

    def test_01d_discovery_source_config_unsupported_adapter_fails(self) -> None:
        """Unsupported adapter raises ValueError."""
        with pytest.raises(ValueError, match="Unsupported discovery adapter"):
            DiscoverySourceConfig.from_dict({
                "adapter_name": "linkedin",
                "board_token": "fake",
            })

    def test_01e_discovery_config_from_preferences(self) -> None:
        """DiscoveryConfig built from SearchPreferences preserves sources."""
        from src.models.search_preferences import SearchPreferences

        prefs_data = {
            "discovery_sources": [
                {
                    "adapter_name": "greenhouse",
                    "board_token": "examplecompany",
                    "employer": "Example Company",
                },
                {
                    "adapter_name": "greenhouse",
                    "board_token": "othercompany",
                },
            ],
        }
        prefs = SearchPreferences.model_validate(prefs_data)
        config = DiscoveryConfig.from_preferences(prefs)
        assert len(config.sources) == 2
        assert config.sources[0].board_token == "examplecompany"
        assert config.sources[0].employer == "Example Company"
        assert config.sources[1].board_token == "othercompany"
        assert config.sources[1].employer is None

    def test_01f_invalid_source_configs_are_skipped(self) -> None:
        """Invalid source config entries are skipped, not fatal."""
        from src.models.search_preferences import SearchPreferences

        # SearchPreferences validates discovery_sources as list[dict[str, str]]
        # Non-dict entries are rejected at model level — only dict entries
        # with valid adapter_name/board_token reach DiscoverySourceConfig.
        prefs_data = {
            "discovery_sources": [
                {"adapter_name": "greenhouse", "board_token": "valid"},
                {"adapter_name": "greenhouse", "board_token": "valid2"},
                {"adapter_name": "invalid_adapter", "board_token": "bad"},
                {},  # empty dict — missing adapter_name and board_token
            ],
        }
        prefs = SearchPreferences.model_validate(prefs_data)
        config = DiscoveryConfig.from_preferences(prefs)
        # Two valid greenhouse entries survive; invalid_adapter and empty dict
        # are skipped
        assert len(config.sources) == 2
        assert config.sources[0].board_token == "valid"

    def test_15_private_config_authoritative_over_defaults(self) -> None:
        """Test 15: Private configuration remains authoritative over
        embedded profile defaults."""
        # Verify that SearchPreferences.model_validate picks up explicit
        # values from the YAML, not model defaults.
        from src.models.search_preferences import SearchPreferences
        from src.loader import load_search_preferences
        import tempfile

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            f.write("# Discovery sources\n")
            f.write("discovery_sources:\n")
            f.write("  - adapter_name: greenhouse\n")
            f.write("    board_token: testboard\n")
            f.write("    employer: Test Corp\n")
            temp_path = f.name

        try:
            prefs = load_search_preferences(Path(temp_path))
            config = DiscoveryConfig.from_preferences(prefs)
            assert len(config.sources) == 1
            assert config.sources[0].board_token == "testboard"
            assert config.sources[0].employer == "Test Corp"
        finally:
            os.unlink(temp_path)


# ── Test 2–5: Greenhouse Adapter Normalization ──────────────────────


class TestGreenhouseAdapter:
    """Test cases 2–5: adapter normalization."""

    def _mock_adapter(self, response_data: dict) -> "GreenhouseAdapter":  # type: ignore[name-defined]
        """Create a GreenhouseAdapter with mocked HTTP responses."""
        from src.discovery.adapters.greenhouse import GreenhouseAdapter

        adapter = GreenhouseAdapter(
            board_token="testboard",
            employer="Test Board",
        )

        mock_response = _MockGreenhouseResponse(
            status_code=200, json_data=response_data
        )

        def mock_get(*args, **kwargs):
            return mock_response

        adapter._client.get = mock_get
        return adapter

    def test_02_valid_api_response_produces_normalized_jobs(self) -> None:
        """Test 2: Valid API response produces normalized job records."""
        adapter = self._mock_adapter(_GREENHOUSE_LISTING)
        jobs = adapter.fetch_jobs()

        assert len(jobs) == 2

        # First job
        job1 = jobs[0]
        assert job1["source_id"] == "greenhouse:testboard"
        assert job1["external_posting_id"] == "12345"
        assert job1["employer_requisition_id"] == "REQ-001"
        assert job1["employer"] == "Test Board"
        assert job1["title"] == "Senior Data Engineer"
        assert job1["location"] == "New York, NY"
        assert job1["work_arrangement"] == "Remote"
        # Compensation is None — pay_scales is not available on listing endpoint
        assert job1["compensation"] is None
        assert job1["discovered_at"] == "2026-01-15T10:00:00Z"
        assert "Senior Data Engineer" in job1["original_posting_text"]

        # Second job
        job2 = jobs[1]
        assert job2["source_id"] == "greenhouse:testboard"
        assert job2["external_posting_id"] == "12346"
        assert job2["title"] == "Data Engineer"
        assert job2["location"] == "San Francisco, CA"

    def test_03_full_descriptions_and_identifiers_preserved(self) -> None:
        """Test 3: Full job descriptions and meaningful identifiers are preserved."""
        adapter = self._mock_adapter(_GREENHOUSE_LISTING)
        jobs = adapter.fetch_jobs()

        job = jobs[0]
        # Original posting text should contain decoded HTML content
        assert "Senior Data Engineer" in job["original_posting_text"]
        assert "ETL pipelines" in job["original_posting_text"]

        # External posting ID is the Greenhouse job ID
        assert job["external_posting_id"] == "12345"

        # Source URL is constructible
        assert job["original_source_url"] is not None
        assert "12345" in job["original_source_url"]

        # Application URL is preserved
        assert job["employer_application_url"] is not None
        assert "jobs/12345" in job["employer_application_url"]

    def test_04_missing_compensation_no_invented_values(self) -> None:
        """Test 4: Missing compensation does not cause invented values
        or rejection."""
        adapter = self._mock_adapter(_GREENHOUSE_NO_COMPACTION)
        jobs = adapter.fetch_jobs()

        assert len(jobs) == 1
        job = jobs[0]

        # Job should still be present (not rejected)
        assert job["title"] == "Marketing Coordinator"

        # Compensation should be None, not 0 or invented
        assert job["compensation"] is None

    def test_05_malformed_postings_handled_gracefully(self) -> None:
        """Test 5: Malformed individual postings are skipped while valid
        postings are still returned."""
        adapter = self._mock_adapter(_GREENHOUSE_BAD_JOBS)
        jobs = adapter.fetch_jobs()

        # The malformed job (missing title) is skipped; valid jobs remain
        assert len(jobs) == 2
        titles = [j["title"] for j in jobs]
        assert "Valid Job" in titles
        assert "Another Valid Job" in titles

    def test_05b_limit_parameter_works(self) -> None:
        """Limit parameter restricts number of returned jobs."""
        adapter = self._mock_adapter(_GREENHOUSE_LISTING)
        jobs = adapter.fetch_jobs(limit=1)
        assert len(jobs) == 1

    def test_05c_html_decoding_safely(self) -> None:
        """HTML is decoded to plain text, tags stripped."""
        adapter = self._mock_adapter(_GREENHOUSE_LISTING)
        jobs = adapter.fetch_jobs()
        job = jobs[0]

        # Tags should be stripped
        assert "<h1>" not in job["original_posting_text"]
        assert "</p>" not in job["original_posting_text"]
        # But meaningful content preserved
        assert "Senior Data Engineer" in job["original_posting_text"]


# ── Test 6–9: Ingestion and Deduplication ───────────────────────────


class TestIngestion:
    """Test cases 6–9: ingestion and deduplication."""

    def test_06_discovery_run_persists_jobs_through_ingest_job(self, tmp_path: Path) -> None:
        """Test 6: A discovery run persists retrieved jobs through
        ingest_job()."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        job_record = {
            "source_id": "greenhouse:testboard",
            "external_posting_id": "12345",
            "employer_requisition_id": "REQ-001",
            "employer": "Acme Corp",
            "title": "Data Engineer",
            "location": "Remote",
            "work_arrangement": "Remote",
            "compensation_json": json.dumps({
                "currency": "USD",
                "pay_period": "yearly",
                "minimum": 140000,
                "maximum": 170000,
                "disclosed": True,
            }),
            "original_posting_text": "Data Engineer at Acme Corp",
            "original_source_url": "https://boards.greenhouse.io/acme/jobs/12345",
            "employer_application_url": "https://acme.greenhouse.io/jobs/12345",
        }

        result = engine.ingest_job(**job_record)

        assert result["action"] == "inserted"
        assert result["canonical_id"] is not None

        # Verify it can be retrieved
        stored = engine.get_job_by_id(result["canonical_id"])
        assert stored is not None
        assert stored["employer"] == "Acme Corp"
        assert stored["title"] == "Data Engineer"
        assert stored["location"] == "Remote"

        # Verify source record exists
        sources = engine.get_sources_for_job(result["canonical_id"])
        assert len(sources) == 1
        assert sources[0]["source_id"] == "greenhouse:testboard"
        assert sources[0]["external_posting_id"] == "12345"

    def test_07_repeated_discovery_no_duplicate_jobs(self, tmp_path: Path) -> None:
        """Test 7: Repeated discovery does not create duplicate canonical jobs."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        job_record = {
            "source_id": "greenhouse:testboard",
            "external_posting_id": "12345",
            "employer_requisition_id": "REQ-001",
            "employer": "Acme Corp",
            "title": "Data Engineer",
            "location": "Remote",
            "work_arrangement": "Remote",
            "original_posting_text": "Data Engineer at Acme Corp",
            "original_source_url": "https://boards.greenhouse.io/acme/jobs/12345",
            "employer_application_url": "https://acme.greenhouse.io/jobs/12345",
        }

        # First ingestion
        result1 = engine.ingest_job(**job_record)
        assert result1["action"] == "inserted"

        # Second ingestion of the same job
        result2 = engine.ingest_job(**job_record)
        assert result2["action"] == "duplicate"
        assert result2["canonical_id"] == result1["canonical_id"]

        # Only one canonical job exists
        jobs = engine.list_jobs()
        assert len(jobs) == 1

    def test_08_source_provenance_and_timestamps_correct(self, tmp_path: Path) -> None:
        """Test 8: Source provenance and timestamps remain correct."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        job_record = {
            "source_id": "greenhouse:testco",
            "external_posting_id": "55555",
            "employer_requisition_id": "REQ-555",
            "employer": "TestCo",
            "title": "Software Engineer",
            "location": "New York, NY",
            "work_arrangement": "Hybrid",
            "original_posting_text": "Software Engineer at TestCo",
            "original_source_url": "https://boards.greenhouse.io/testco/jobs/55555",
            "employer_application_url": "https://testco.greenhouse.io/jobs/55555",
        }

        result = engine.ingest_job(**job_record)
        canonical_id = result["canonical_id"]

        # First discovered should be set
        stored = engine.get_job_by_id(canonical_id)
        assert stored["first_discovered_at"] is not None
        assert stored["last_seen_at"] is not None

        # First discovered should equal last_seen for first insert
        first = stored["first_discovered_at"]
        seen = stored["last_seen_at"]

        # Verify source record
        sources = engine.get_sources_for_job(canonical_id)
        assert len(sources) == 1
        assert sources[0]["source_id"] == "greenhouse:testco"
        assert sources[0]["external_posting_id"] == "55555"
        assert sources[0]["first_discovered_at"] == first
        assert sources[0]["last_seen_at"] == seen

        # Re-ingest to update last_seen
        import time
        time.sleep(0.01)

        result2 = engine.ingest_job(**job_record)
        assert result2["action"] == "duplicate"

        stored2 = engine.get_job_by_id(canonical_id)
        assert stored2["first_discovered_at"] == first  # unchanged
        assert stored2["last_seen_at"] >= seen  # updated

    def test_09_different_employers_overlapping_ids_distinct(self, tmp_path: Path) -> None:
        """Test 9: Different employers with overlapping external IDs
        remain distinct (different source_id)."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Same external ID but different source_id (different employer boards)
        engine.ingest_job(
            source_id="greenhouse:companya",
            external_posting_id="9999",
            employer="Company A",
            title="Engineer",
            original_posting_text="Job at Company A",
            original_source_url="https://boards.greenhouse.io/companya/jobs/9999",
            employer_application_url="https://companya.greenhouse.io/jobs/9999",
        )

        engine.ingest_job(
            source_id="greenhouse:companyb",
            external_posting_id="9999",
            employer="Company B",
            title="Engineer",
            original_posting_text="Job at Company B",
            original_source_url="https://boards.greenhouse.io/companyb/jobs/9999",
            employer_application_url="https://companyb.greenhouse.io/jobs/9999",
        )

        # Both should exist
        jobs = engine.list_jobs()
        assert len(jobs) == 2
        employers = {j["employer"] for j in jobs}
        assert employers == {"Company A", "Company B"}


# ── Test 10: Failed Source Doesn't Block Others ─────────────────────


class TestFailureIsolation:
    """Test case 10: failure isolation."""

    def test_10_failed_source_does_not_prevent_other_sources(self, tmp_path: Path) -> None:
        """Test 10: A failed source does not prevent other sources from
        completing."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        from src.models.search_preferences import SearchPreferences

        # Config with two sources
        prefs_data = {
            "discovery_sources": [
                {"adapter_name": "greenhouse", "board_token": "goodboard"},
                {"adapter_name": "greenhouse", "board_token": "badboard"},
            ],
        }
        prefs = SearchPreferences.model_validate(prefs_data)
        config = DiscoveryConfig.from_preferences(prefs)

        discovery_engine = DiscoveryEngine(engine)

        # Mock the first (good) adapter
        good_adapter = MagicMock(spec=DiscoverySource)
        good_adapter.fetch_jobs.return_value = [
            {
                "source_id": "greenhouse:goodboard",
                "external_posting_id": "100",
                "employer": "Good Corp",
                "title": "Engineer",
                "location": "Remote",
                "work_arrangement": None,
                "compensation": None,
                "original_posting_text": "Good job",
                "original_source_url": None,
                "employer_application_url": None,
            }
        ]
        good_adapter.close = MagicMock()

        # Mock the second (bad) adapter to raise an error
        bad_adapter = MagicMock(spec=DiscoverySource)
        bad_adapter.fetch_jobs.side_effect = DiscoveryConnectionError(
            "Connection refused"
        )
        bad_adapter.close = MagicMock()

        # Mock adapter instantiation
        def mock_instantiate(src_cfg, cfg):
            if src_cfg.board_token == "goodboard":
                return good_adapter
            return bad_adapter

        with patch.object(
            discovery_engine,
            "_instantiate_adapter",
            side_effect=mock_instantiate,
        ):
            summary = discovery_engine.run(config, dry_run=True)

        assert summary.postings_retrieved == 1
        assert len(summary.sources_completed) >= 1
        assert any("goodboard" in s for s in summary.sources_completed)
        assert any("badboard" in s for s in summary.failures)


# ── Test 11: HTTP Error Handling ────────────────────────────────────


class TestHTTPErrorHandling:
    """Test case 11: HTTP timeouts, rate limits and malformed responses."""

    def test_11a_http_timeout_handled(self) -> None:
        """HTTP timeout raises DiscoveryTimeoutError."""
        import httpx
        from src.discovery.adapters.greenhouse import GreenhouseAdapter
        from src.discovery.exceptions import DiscoveryTimeoutError

        adapter = GreenhouseAdapter(board_token="test")
        mock_client = MagicMock()
        mock_client.get.side_effect = httpx.TimeoutException("timeout")

        adapter._client = mock_client

        with pytest.raises(DiscoveryTimeoutError):
            adapter._fetch_listing()

    def test_11b_rate_limit_handled(self) -> None:
        """Rate limit (429) raises DiscoveryRateLimitError after retries."""
        from src.discovery.adapters.greenhouse import GreenhouseAdapter

        adapter = GreenhouseAdapter(
            board_token="test",
            max_retries=2,
            timeout=1,
        )

        def mock_get(*args, **kwargs):
            return _MockGreenhouseResponse(status_code=429)

        adapter._client.get = mock_get

        with pytest.raises(DiscoveryRateLimitError):
            adapter._fetch_listing()

    def test_11c_http_error_handled(self) -> None:
        """HTTP 404 raises DiscoveryHTTPError."""
        from src.discovery.adapters.greenhouse import GreenhouseAdapter

        adapter = GreenhouseAdapter(board_token="test", max_retries=1)

        def mock_get(*args, **kwargs):
            return _MockGreenhouseResponse(
                status_code=404,
                text="Board not found",
            )

        adapter._client.get = mock_get

        with pytest.raises(DiscoveryHTTPError):
            adapter._fetch_listing()


# ── Test 12: Dry-Run Makes No Persistent Changes ────────────────────


class TestDryRun:
    """Test case 12: dry-run mode."""

    def test_12_dry_run_no_persistent_changes(self, tmp_path: Path) -> None:
        """Test 12: Dry-run makes no persistent database changes."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        from src.models.search_preferences import SearchPreferences

        prefs_data = {
            "discovery_sources": [
                {"adapter_name": "greenhouse", "board_token": "dryrunboard"},
            ],
        }
        prefs = SearchPreferences.model_validate(prefs_data)
        config = DiscoveryConfig.from_preferences(prefs)

        discovery_engine = DiscoveryEngine(engine)

        # Mock the adapter
        mock_adapter = MagicMock(spec=DiscoverySource)
        mock_adapter.fetch_jobs.return_value = [
            {
                "source_id": "greenhouse:dryrunboard",
                "external_posting_id": "888",
                "employer": "DryRun Co",
                "title": "Test Engineer",
                "location": "Remote",
                "work_arrangement": None,
                "compensation": None,
                "original_posting_text": "Dry run job",
                "original_source_url": None,
                "employer_application_url": None,
            }
        ]
        mock_adapter.close = MagicMock()

        def mock_instantiate(src_cfg, cfg):
            return mock_adapter

        with patch.object(
            discovery_engine,
            "_instantiate_adapter",
            side_effect=mock_instantiate,
        ):
            summary = discovery_engine.run(config, dry_run=True)

        # Should have counted the job
        assert summary.postings_retrieved == 1

        # But no jobs should be in the database
        status = engine.get_status()
        assert status["job_count"] == 0
        assert status["source_count"] == 0

        # No discovery runs should be recorded
        runs = engine.list_discovery_runs()
        assert len(runs) == 0


# ── Test 13: No Application Approvals or Submissions ────────────────


class TestNoApplicationApproval:
    """Test case 13: discovery does not create application records."""

    def test_13_discovery_does_not_create_applications_or_approvals(
        self, tmp_path: Path,
    ) -> None:
        """Test 13: Discovery does not create application approvals or
        submission records."""
        engine = _make_engine(tmp_path)
        engine.initialize()

        # Ingest a job through the normal discovery path
        engine.ingest_job(
            source_id="greenhouse:discoveryonly",
            external_posting_id="777",
            employer="Discovery Only Co",
            title="Discovery Engineer",
            location="Remote",
            original_posting_text="Discovered job",
            original_source_url="https://boards.greenhouse.io/disco/jobs/777",
            employer_application_url="https://disco.greenhouse.io/jobs/777",
        )

        # Verify no application records
        apps = engine.list_applications()
        assert len(apps) == 0

        # Verify no decisions (except the default status)
        decisions = engine.list_jobs()
        assert len(decisions) == 1
        assert decisions[0]["posting_status"] == "discovered"

        # has_applied should be False
        assert engine.has_applied_to_job(decisions[0]["canonical_id"]) is False


# ── Test 14: Legacy CLI Commands Compatible ─────────────────────────


class TestLegacyCLI:
    """Test case 14: legacy CLI commands remain compatible."""

    def test_14a_legacy_dry_run_succeeds(
        self,
    ) -> None:
        """Legacy dry-run mode still works."""
        fixtures_dir = Path(__file__).parent.parent / "fixtures"
        profile = fixtures_dir / "sample_profile.yaml"
        job = fixtures_dir / "sample_job.md"

        result = main([
            "--profile", str(profile),
            "--jobs", str(job),
            "--dry-run",
        ])
        assert result == 0

    def test_14b_missing_profile_still_fails(self, tmp_path: Path) -> None:
        """Missing profile file still exits 1."""
        fixtures_dir = Path(__file__).parent.parent / "fixtures"
        job = fixtures_dir / "sample_job.md"

        result = main([
            "--profile", str(tmp_path / "missing.yaml"),
            "--jobs", str(job),
        ])
        assert result == 1

    def test_14c_cli_discover_subcommand_exists(self) -> None:
        """ccc discover with no configured sources exits cleanly (0)."""
        import tempfile

        # Use temporary paths so discover_jobs doesn't read real data dirs
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_path = tmp_path / "test.db"
            prefs_file = tmp_path / "search_preferences.yaml"
            prefs_file.write_text("discovery_sources: []\n")

            result = main([
                "discover",
                "--db-path", str(db_path),
                "--preferences", str(prefs_file),
            ])
            assert result == 0

    def test_14d_cli_discover_with_configured_source_empty_api(
        self, tmp_path: Path,
    ) -> None:
        """ccc discover with configured source but no real API connection
        fails gracefully (connection error expected in offline test)."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_dir_path = Path(tmp_dir)
            db_path = tmp_dir_path / "test.db"
            prefs_file = tmp_dir_path / "search_preferences.yaml"
            prefs_file.write_text(
                "discovery_sources:\n"
                "  - adapter_name: greenhouse\n"
                "    board_token: nonexistentsite12345\n"
            )

            # In offline test, this will fail with a connection error
            # (no real API), but should not crash or hang
            result = main([
                "discover",
                "--db-path", str(db_path),
                "--preferences", str(prefs_file),
            ])
            # Returns 1 because the adapter failed to connect (expected offline)
            assert result == 1


# ── Test 15: Private Config Authority ──────────────────────────────


class TestConfigAuthority:
    """Test case 15: private configuration authority (overlap with Test 1)."""

    def test_15_config_authority_over_embedded_defaults(self) -> None:
        """Private config values override model defaults in SearchPreferences."""
        from src.loader import load_search_preferences
        import tempfile

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            f.write("discovery_sources:\n")
            f.write("  - adapter_name: greenhouse\n")
            f.write("    board_token: overrideboard\n")
            f.write("    employer: Override Corp\n")
            f.write("min_salary: 200000\n")
            temp_path = f.name

        try:
            prefs = load_search_preferences(Path(temp_path))
            assert prefs.discovery_sources == [
                {
                    "adapter_name": "greenhouse",
                    "board_token": "overrideboard",
                    "employer": "Override Corp",
                }
            ]
            assert prefs.min_salary == 200000
        finally:
            os.unlink(temp_path)
