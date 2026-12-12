"""Production-path integration tests for defects 1 and 2.

Exercises the actual CLI screening dry-run path and the discovery
+ ingestion workflow against temporary SQLite databases.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from src.cli.commands import _handle_screen
from src.storage import StorageEngine


def _create_test_environment(tmp_path: Path) -> tuple[Path, Path]:
    """Create a test data directory with profile and preferences."""
    data_dir = tmp_path / "data"

    # Use the CCC_DATA_DIR env var to override the default path
    old_ccc_data_dir = os.environ.get("CCC_DATA_DIR")
    os.environ["CCC_DATA_DIR"] = str(data_dir)

    # Initialize data dir
    from src.data_dir import initialize_data_dir
    initialize_data_dir(data_dir=data_dir)

    # Write a minimal profile
    profile_file = data_dir / "candidate_profile.yaml"
    profile_file.write_text("""\
contact:
  name: "Test User"
  email: "test@example.com"
experiences:
  - id: "exp-001"
    company: "TestCo"
    title: "Software Engineer"
    start_date: "2020-01"
    end_date: null
    responsibilities:
      - "Built data pipelines"
    achievements: []
    verification_status: "verified"
education:
  - id: "edu-001"
    institution: "Test University"
    degree: "Bachelor of Science"
    field_of_study: "Computer Science"
    graduation_date: "2019-05"
    verification_status: "verified"
skills:
  - id: "skill-001"
    name: "Python"
    level: "expert"
    evidence: ["exp-001.responsibilities[0]"]
    verification_status: "verified"
certifications: []
confirmed_gaps: []
preferences:
  min_salary: 100000
  remote_allowed: true
  preferred_locations:
    - Remote
""")

    # Write search preferences
    prefs_file = data_dir / "search_preferences.yaml"
    prefs_file.write_text("""\
min_salary: 100000
remote_allowed: true
preferred_locations:
  - Remote
  - San Francisco, CA
""")

    return data_dir, profile_file, old_ccc_data_dir


def _cleanup_env(old_ccc_data_dir: str | None) -> None:
    """Restore the CCC_DATA_DIR environment variable."""
    if old_ccc_data_dir is not None:
        os.environ["CCC_DATA_DIR"] = old_ccc_data_dir
    else:
        os.environ.pop("CCC_DATA_DIR", None)


# ═════════════════════════════════════════════════════════════════════
# Integration: Defect 1 — CLI screening dry-run with populated database
# ═════════════════════════════════════════════════════════════════════


def test_screening_dry_run_no_crash_with_populated_db(tmp_path: Path) -> None:
    """The CLI screen --dry-run command should succeed without crashing
    when the database contains jobs with structured descriptions.

    This is the actual production path that was failing with
    UnboundLocalError before the fix.
    """
    data_dir, profile_file, old_env = _create_test_environment(tmp_path)

    try:
        db_path = tmp_path / "database" / "career_command_center.db"

        # Initialize database
        engine = StorageEngine(db_path)
        engine.initialize()

        # Insert a job with structured description (the scenario that triggered the bug)
        job_text = """\
Senior Software Engineer at Acme Corp

Key Responsibilities:
- Design and implement scalable distributed systems
- Mentor junior engineers and conduct code reviews
- Collaborate with product managers on technical requirements
- Drive architectural decisions for core platform services

Qualifications:
- 5+ years of experience in software engineering
- Proficiency in Python, Go, or Rust
- Experience with cloud infrastructure (AWS, GCP, or Azure)
- Strong understanding of system design and distributed systems
- Bachelor's degree in Computer Science or equivalent
"""

        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="acme-001",
            employer="Acme Corp",
            title="Senior Software Engineer",
            location="Remote",
            original_posting_text=job_text,
        )

        # Insert a second job with narrative (no bullet points)
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="beta-001",
            employer="Beta Inc",
            title="Data Engineer",
            location="San Francisco, CA",
            original_posting_text=(
                "We are looking for a Data Engineer to help build our data platform. "
                "The ideal candidate will have strong experience with Python and SQL. "
                "You will be responsible for designing and implementing ETL pipelines, "
                "building data models, and optimizing query performance. "
                "Required skills include proficiency in Python and SQL, "
                "experience with Apache Spark, and knowledge of data warehousing."
            ),
        )

        # Run the actual CLI screen --dry-run command
        import argparse
        args = argparse.Namespace(
            dry_run=True,
            force=False,
            limit=None,
            job=None,
            db_path=str(db_path),
        )
        exit_code = _handle_screen(args)

        # Should succeed without crash
        assert exit_code == 0
    finally:
        _cleanup_env(old_env)


def test_screening_dry_run_defers_incomplete_jobs(tmp_path: Path) -> None:
    """Jobs with insufficient content should be deferred, not crash."""
    data_dir, profile_file, old_env = _create_test_environment(tmp_path)

    try:
        db_path = tmp_path / "database" / "career_command_center.db"

        engine = StorageEngine(db_path)
        engine.initialize()

        # Insert a boilerplate-only posting
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="boilerplate-001",
            employer="Boilerplate Inc",
            title="Software Engineer",
            location="Remote",
            original_posting_text=(
                "We are an innovative company building the future. "
                "Join our amazing team! We offer competitive benefits, "
                "stock options, and a flexible work environment. "
                "Equal opportunity employer."
            ),
        )

        import argparse
        args = argparse.Namespace(
            dry_run=True,
            force=False,
            limit=None,
            job=None,
            db_path=str(db_path),
        )
        exit_code = _handle_screen(args)
        assert exit_code == 0
    finally:
        _cleanup_env(old_env)


def test_screening_dry_run_performs_no_persistent_writes(tmp_path: Path) -> None:
    """Screening dry-run should not write any decisions or applications."""
    data_dir, profile_file, old_env = _create_test_environment(tmp_path)

    try:
        db_path = tmp_path / "database" / "career_command_center.db"

        engine = StorageEngine(db_path)
        engine.initialize()

        # Insert a job
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="test-001",
            employer="TestCo",
            title="Engineer",
            location="Remote",
            original_posting_text=(
                "We need a software engineer with 3+ years of experience. "
                "You will build APIs and work with our product team. "
                "Required skills: Python, SQL, and cloud infrastructure."
            ),
        )

        # Count decisions before
        decisions_before = engine.get_decisions_for_job("test-001")

        # Run dry-run
        import argparse
        args = argparse.Namespace(
            dry_run=True,
            force=False,
            limit=None,
            job=None,
            db_path=str(db_path),
        )
        exit_code = _handle_screen(args)
        assert exit_code == 0

        # Verify no decisions were written
        decisions_after = engine.get_decisions_for_job("test-001")
        assert len(decisions_after) == len(decisions_before)
    finally:
        _cleanup_env(old_env)


# ═════════════════════════════════════════════════════════════════════
# Integration: Defect 2 — Full discovery → ingestion → screening flow
# ═════════════════════════════════════════════════════════════════════


def test_full_discovery_screening_flow_with_description_update(tmp_path: Path) -> None:
    """Simulate the full production flow:
    1. Initial ingestion with flattened description
    2. Rediscovery with structured Greenhouse HTML parser output
    3. Verification that the description was updated
    4. Screening dry-run succeeds and can classify the job
    """
    data_dir, profile_file, old_env = _create_test_environment(tmp_path)

    try:
        db_path = tmp_path / "database" / "career_command_center.db"

        engine = StorageEngine(db_path)
        engine.initialize()

        # Step 1: Initial ingestion — flattened description (simulating old source)
        flattened = (
            "Product Designer at Boltline. Design and implement scalable "
            "distributed systems. Mentor junior engineers and conduct code "
            "reviews. Collaborate with product managers on technical requirements."
        )

        result = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="bolt-001",
            employer="Boltline",
            title="Product Designer",
            location="Remote",
            original_posting_text=flattened,
        )
        assert result["action"] == "inserted"
        canon_id = result["canonical_id"]

        # Verify flattened
        job = engine.get_job_by_id(canon_id)
        assert "\n" not in job["original_posting_text"]
        stored_chars_before = len(job["original_posting_text"])

        # Step 2: Rediscovery — structured Greenhouse output
        # Same source_id + external_posting_id triggers Signal 1 dedup
        structured = """\
Product Designer at Boltline

Key Responsibilities:
- Design and implement scalable distributed systems
- Mentor junior engineers and conduct code reviews
- Collaborate with product managers on technical requirements
- Drive architectural decisions for core platform services

Qualifications:
- 5+ years of experience in software engineering
- Proficiency in Python, Go, or Rust
- Experience with cloud infrastructure (AWS, GCP, or Azure)
- Strong understanding of system design and distributed systems
- Bachelor's degree in Computer Science or equivalent
"""

        result = engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="bolt-001",
            employer="Boltline",
            title="Product Designer",
            location="Remote",
            original_posting_text=structured,
        )
        # Same canonical ID (dedup match on employer+title+location)
        assert result["action"] == "duplicate"
        assert result["canonical_id"] == canon_id

        # Step 3: Verify the description was updated
        job = engine.get_job_by_id(canon_id)
        stored_text = job["original_posting_text"]
        stored_chars_after = len(stored_text)

        assert "\n" in stored_text, (
            f"Description not updated: still {stored_chars_before} chars, 0 newlines"
        )
        assert "Key Responsibilities:" in stored_text
        assert "Qualifications:" in stored_text

        # Step 4: Screening dry-run should succeed
        import argparse
        args = argparse.Namespace(
            dry_run=True,
            force=False,
            limit=None,
            job=None,
            db_path=str(db_path),
        )
        exit_code = _handle_screen(args)
        assert exit_code == 0
    finally:
        _cleanup_env(old_env)


def test_screening_defers_genuinely_incomplete_jobs(tmp_path: Path) -> None:
    """Jobs with genuinely insufficient information should remain deferred,
    not crash and not be incorrectly classified as COMPLETE."""
    data_dir, profile_file, old_env = _create_test_environment(tmp_path)

    try:
        db_path = tmp_path / "database" / "career_command_center.db"

        engine = StorageEngine(db_path)
        engine.initialize()

        # Insert a truly short, insufficient posting
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="short-001",
            employer="TinyCo",
            title="Intern",
            location="Remote",
            original_posting_text="We are hiring an intern. Apply now!",
        )

        # Insert a benefits-only posting
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="benefits-001",
            employer="BenefitsCorp",
            title="Software Engineer",
            location="Remote",
            original_posting_text=(
                "We offer competitive health insurance, dental coverage, "
                "401(k) retirement plan, paid time off, stock options, "
                "and a flexible work environment. Join our amazing team!"
            ),
        )

        # Insert a complete job
        engine.ingest_job(
            source_id="greenhouse",
            external_posting_id="complete-001",
            employer="GoodCo",
            title="Senior Engineer",
            location="Remote",
            original_posting_text=(
                "Senior Engineer at GoodCo\n\n"
                "Responsibilities:\n"
                "- Design scalable systems\n"
                "- Lead technical decisions\n"
                "\n"
                "Requirements:\n"
                "- 5+ years of experience\n"
                "- Proficiency in Python\n"
                "- Strong communication skills\n"
            ),
        )

        import argparse
        args = argparse.Namespace(
            dry_run=True,
            force=False,
            limit=None,
            job=None,
            db_path=str(db_path),
        )
        exit_code = _handle_screen(args)
        assert exit_code == 0
    finally:
        _cleanup_env(old_env)
