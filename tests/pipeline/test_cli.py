"""Tests for the CLI integration."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.main import main


class TestCLI:
    """Tests for CLI argument parsing and execution."""

    def test_dry_run_succeeds(
        self, sample_profile_path: Path, sample_job_path: Path
    ) -> None:
        """Dry-run mode exits 0 without calling inference."""
        result = main([
            "--profile", str(sample_profile_path),
            "--jobs", str(sample_job_path),
            "--dry-run",
        ])
        assert result == 0

    def test_missing_profile_fails(
        self, tmp_path: Path, sample_job_path: Path
    ) -> None:
        """Missing profile file exits 1."""
        result = main([
            "--profile", str(tmp_path / "missing.yaml"),
            "--jobs", str(sample_job_path),
        ])
        assert result == 1

    def test_missing_job_fails(
        self, sample_profile_path: Path, tmp_path: Path
    ) -> None:
        """Missing job file exits 1."""
        result = main([
            "--profile", str(sample_profile_path),
            "--jobs", str(tmp_path / "missing.md"),
        ])
        assert result == 1

    def test_unapproved_api_url_fails(
        self, sample_profile_path: Path, sample_job_path: Path
    ) -> None:
        """Unapproved API URL exits 1."""
        result = main([
            "--profile", str(sample_profile_path),
            "--jobs", str(sample_job_path),
            "--api-url", "https://api.openai.com/v1",
        ])
        assert result == 1

    def test_directory_batch_mode(
        self, sample_profile_path: Path, tmp_path: Path
    ) -> None:
        """Directory mode processes .md files."""
        # Create test job files
        job1 = tmp_path / "job1.md"
        job1.write_text("# Test — Co\n\n## Mandatory\n- Python\n")
        job2 = tmp_path / "job2.md"
        job2.write_text("# Test2 — Co\n\n## Mandatory\n- SQL\n")

        # Dry-run should work on directory
        result = main([
            "--profile", str(sample_profile_path),
            "--jobs", str(tmp_path),
            "--dry-run",
        ])
        assert result == 0

    def test_directory_no_md_files(
        self, sample_profile_path: Path, tmp_path: Path
    ) -> None:
        """Directory without .md files exits 1."""
        (tmp_path / "readme.txt").write_text("Not a job")
        result = main([
            "--profile", str(sample_profile_path),
            "--jobs", str(tmp_path),
            "--dry-run",
        ])
        assert result == 1
