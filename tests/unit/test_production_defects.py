"""Regression tests for production blocker defects (Milestone 2.2–2.3).

Covers:
- Defect 1: UnboundLocalError when requirements are supplied to assess_completeness
- Defect 2: Canonical descriptions remain flattened after rediscovery
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from src.evaluation.description import assess_completeness, _extract_requirements_from_text
from src.storage import StorageEngine


# ═════════════════════════════════════════════════════════════════════
# Defect 1: Screening Runtime Crash — UnboundLocalError on supplied requirements
# ═════════════════════════════════════════════════════════════════════


class TestDefect1SuppliedRequirements:
    """Regression tests for UnboundLocalError when requirements parameter
    is a non-empty list passed to assess_completeness().

    The screening pipeline extracts requirements from source text, then
    passes them as a non-empty list to assess_completeness. When requirements
    is truthy, the old code never set req_blocks, causing UnboundLocalError.
    """

    def test_requirements_none_works(self):
        """requirements=None falls through to text extraction — always worked."""
        text = """\
Senior Software Engineer
Requirements:
- 5+ years of experience in software engineering
- Proficiency in Python and distributed systems
"""
        result = assess_completeness(text, requirements=None)
        assert result.status == "COMPLETE"
        assert result.requirement_count > 0

    def test_requirements_empty_list_works(self):
        """requirements=[] is falsy, falls through to text extraction — always worked."""
        text = """\
Senior Software Engineer
Requirements:
- 5+ years of experience in software engineering
- Proficiency in Python and distributed systems
"""
        result = assess_completeness(text, requirements=[])
        assert result.status == "COMPLETE"
        assert result.requirement_count > 0

    def test_requirements_nonempty_list_no_crash(self):
        """requirements=[...dicts] is truthy — was crashing with UnboundLocalError."""
        text = """\
Senior Software Engineer
Requirements:
- 5+ years of experience in software engineering
- Proficiency in Python and distributed systems
"""
        req_lines = _extract_requirements_from_text(text)
        requirements = [
            {"name": line, "description": line, "category": "mandatory"}
            for line in req_lines
        ]
        # This was UnboundLocalError before the fix
        result = assess_completeness(text, title="Senior Software Engineer", requirements=requirements)
        assert result.status == "COMPLETE"
        assert result.requirement_count == len(requirements)

    def test_requirements_substantive_items_counted(self):
        """Supplied requirements are actually used for substantive checking."""
        text = """\
Data Engineer at Acme Corp

Requirements:
- 5+ years of experience with Python and SQL
- Experience with Apache Spark or similar distributed processing
- Knowledge of data warehousing concepts
"""
        req_lines = _extract_requirements_from_text(text)
        requirements = [
            {"name": line, "description": line, "category": "mandatory"}
            for line in req_lines
        ]
        result = assess_completeness(text, requirements=requirements)
        assert result.status == "COMPLETE"
        assert result.has_sufficient_qualification_info is True
        # The substantive check should count the requirements from the list
        assert result.requirement_count == len(requirements)

    def test_requirements_generic_bullets_still_classified(self):
        """Generic-only requirements should NOT be classified as COMPLETE."""
        text = """\
We are hiring! Join our amazing team.

We offer competitive benefits, flexible work, and a great culture.
"""
        generic_reqs = [
            {"name": "benefits and perks", "description": "benefits and perks", "category": "mandatory"},
        ]
        result = assess_completeness(text, requirements=generic_reqs)
        # Generic bullets should not count as substantive
        assert result.status == "SUMMARY_ONLY"
        assert result.enrichment_required is True

    def test_requirements_preserve_supplied_values_not_discarded(self):
        """Supplied requirements should not be silently discarded."""
        text = """\
Simple job posting.
"""
        # Create requirements that wouldn't be found by text extraction
        supplied_reqs = [
            {
                "name": "Required: Bachelor's degree in Computer Science",
                "description": "Required: Bachelor's degree in Computer Science",
                "category": "mandatory",
            },
        ]
        result = assess_completeness(text, requirements=supplied_reqs)
        # The supplied requirement should be used
        assert result.requirement_count == 1


# ═════════════════════════════════════════════════════════════════════
# Defect 2: Canonical Descriptions Remain Flattened After Rediscovery
# ═════════════════════════════════════════════════════════════════════


class TestDefect2CanonicalDescriptionUpdate:
    """Regression tests for canonical descriptions not being updated on
    rediscovery. When a richer, properly-formatted description is rediscovered,
    the stored original_posting_text should be enriched."""

    def test_rediscovery_updates_flattened_description(self, tmp_path: Path) -> None:
        """A rediscovered posting with newlines should update a flattened
        original_posting_text that had no line breaks."""
        engine = StorageEngine(tmp_path / "test.db")
        engine.initialize()

        flattened_text = (
            "Executive Assistant at Boltline. Design and implement "
            "scalable distributed systems. Mentor junior engineers and "
            "conduct code reviews. Collaborate with product managers on "
            "technical requirements. 5+ years of experience in software "
            "engineering. Proficiency in Python, Go, or Rust."
        )

        # First ingest: flattened text
        result = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="bolt-001",
            employer="Boltline",
            title="Executive Assistant",
            location="Remote",
            original_posting_text=flattened_text,
        )
        assert result["action"] == "inserted"
        canon_id = result["canonical_id"]

        # Verify flattened text stored
        job = engine.get_job_by_id(canon_id)
        assert "\n" not in job["original_posting_text"]
        char_count_before = len(job["original_posting_text"])

        # Rediscovery: richer formatted text from Greenhouse HTML parser
        formatted_text = """\
Executive Assistant at Boltline

Key Responsibilities:
- Design and implement scalable distributed systems
- Mentor junior engineers and conduct code reviews
- Collaborate with product managers on technical requirements
- Drive architectural decisions for core platform services

Qualifications:
- 5+ years of experience in software engineering
- Proficiency in Python, Go, or Rust
- Experience with cloud infrastructure (AWS, GCP, or Azure)
- Strong understanding of system design
"""

        result2 = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="bolt-001",
            employer="Boltline",
            title="Executive Assistant",
            location="Remote",
            original_posting_text=formatted_text,
        )
        assert result2["action"] == "duplicate"
        assert result2["canonical_id"] == canon_id

        # Verify the stored text was updated
        job = engine.get_job_by_id(canon_id)
        stored_text = job["original_posting_text"]
        # Should now contain newlines (formatted text was stored)
        assert "\n" in stored_text, (
            f"original_posting_text was NOT updated. Still flattened: "
            f"{len(stored_text)} chars, 0 newlines"
        )
        # Should be the formatted text, not the flattened one
        assert "Key Responsibilities:" in stored_text
        assert "Qualifications:" in stored_text

    def test_rediscovery_preserves_first_discovered_at(self, tmp_path: Path) -> None:
        """Rediscovery should keep the original first_discovered_at timestamp."""
        engine = StorageEngine(tmp_path / "test.db")
        engine.initialize()

        from datetime import datetime, timezone
        _ = datetime.now(timezone.utc).isoformat()  # Just to establish timing

        result = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="tpm-001",
            employer="TechCorp",
            title="TPM – Integrations & Implementation",
            location="San Francisco, CA",
            original_posting_text="Flattened description text here.",
        )
        canon_id = result["canonical_id"]

        job = engine.get_job_by_id(canon_id)
        first_discovered_before = job["first_discovered_at"]

        # Rediscover
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="tpm-001",
            employer="TechCorp",
            title="TPM – Integrations & Implementation",
            location="San Francisco, CA",
            original_posting_text="Better formatted description text here.\n\nWith paragraphs.",
        )

        job = engine.get_job_by_id(canon_id)
        first_discovered_after = job["first_discovered_at"]
        assert first_discovered_before == first_discovered_after

    def test_rediscovery_no_duplicate_jobs_created(self, tmp_path: Path) -> None:
        """Multiple rediscoveries of the same posting must not create duplicates."""
        engine = StorageEngine(tmp_path / "test.db")
        engine.initialize()

        for i in range(3):
            result = engine.ingest_job(
                source_id="greenhouse",
                external_posting_id="design-001",
                employer="DesignCo",
                title="Product Designer",
                original_posting_text=f"Description version {i}",
            )
            assert result["action"] == "inserted" if i == 0 else "duplicate"

        jobs = engine.list_jobs()
        assert len(jobs) == 1

    def test_rediscovery_preserves_application_history(self, tmp_path: Path) -> None:
        """Prior application history must be preserved through rediscovery."""
        engine = StorageEngine(tmp_path / "test.db")
        engine.initialize()

        result = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="ops-001",
            employer="OpsCo",
            title="Test Ops Manager",
            original_posting_text="Old description.",
        )
        canon_id = result["canonical_id"]

        # Store an application
        engine.store_application(
            "app-001",
            canon_id,
            status="submitted",
            confirmed_prior_application=True,
        )

        # Rediscover
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="ops-001",
            employer="OpsCo",
            title="Test Ops Manager",
            original_posting_text="New\nformatted\ndescription.",
        )

        # Application should still exist
        app = engine.get_application("app-001")
        assert app is not None
        assert app["status"] == "submitted"
        assert app["confirmed_prior_application"] is True

    def test_rediscovery_preserves_decision_history(self, tmp_path: Path) -> None:
        """Prior decisions must be preserved through rediscovery."""
        engine = StorageEngine(tmp_path / "test.db")
        engine.initialize()

        result = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="mgr-001",
            employer="MgrCo",
            title="Engineering Manager",
            original_posting_text="Old description.",
        )
        canon_id = result["canonical_id"]

        # Store a decision
        engine.store_decision(
            {
                "opportunity_disposition": "REVIEW",
                "candidacy_priority": "STRONG",
                "reasons": [{"code": "QUALIFIED"}],
            },
            canonical_job_id=canon_id,
        )

        # Rediscover
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="mgr-001",
            employer="MgrCo",
            title="Engineering Manager",
            original_posting_text="New\nformatted\ndescription.",
        )

        decisions = engine.get_decisions_for_job(canon_id)
        assert len(decisions) == 1
        assert decisions[0]["opportunity_disposition"] == "REVIEW"

    def test_identical_semantic_no_unnecessary_update(self, tmp_path: Path) -> None:
        """When semantic content is identical and formatting is the same,
        no update should be forced (idempotent)."""
        engine = StorageEngine(tmp_path / "test.db")
        engine.initialize()

        text = "Same content with\nmultiple lines.\nAnother line."
        result = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="same-001",
            employer="SameCo",
            title="Same Job",
            original_posting_text=text,
        )
        assert result["action"] == "inserted"
        canon_id = result["canonical_id"]

        # Rediscover with identical text
        result2 = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="same-001",
            employer="SameCo",
            title="Same Job",
            original_posting_text=text,
        )
        assert result2["action"] == "duplicate"

        # The canonical job still has the same text
        job = engine.get_job_by_id(canon_id)
        assert job["original_posting_text"] == text

    def test_source_identity_preserved_after_update(self, tmp_path: Path) -> None:
        """The source identity (source_id) must be preserved through updates."""
        engine = StorageEngine(tmp_path / "test.db")
        engine.initialize()

        result = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="bolt-001",
            employer="Boltline",
            title="Product Designer",
            original_posting_text="Flat text.",
        )
        canon_id = result["canonical_id"]

        # Rediscover
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="bolt-001",
            employer="Boltline",
            title="Product Designer",
            original_posting_text="Better\nformatted\ntext.",
        )

        sources = engine.get_sources_for_job(canon_id)
        assert len(sources) >= 1
        source_ids = {s["source_id"] for s in sources}
        assert "greenhouse" in source_ids
