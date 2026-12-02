"""Tests for the CLI entry point."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.main import parse_args


class TestParseArgs:
    """Test CLI argument parsing."""

    def test_required_args(self) -> None:
        """--profile and --jobs are required."""
        args = parse_args(["--profile", "profile/test.yaml", "--jobs", "jobs/inbox/test.md"])
        assert args.profile == Path("profile/test.yaml")
        assert args.jobs == Path("jobs/inbox/test.md")
        assert args.dry_run is False
        assert args.api_url is None
        assert args.output_dir is None

    def test_api_url_override(self) -> None:
        args = parse_args([
            "--profile", "profile/test.yaml",
            "--jobs", "jobs/inbox/test.md",
            "--api-url", "http://custom:8080/v1",
        ])
        assert args.api_url == "http://custom:8080/v1"

    def test_dry_run_flag(self) -> None:
        args = parse_args([
            "--profile", "profile/test.yaml",
            "--jobs", "jobs/inbox/test.md",
            "--dry-run",
        ])
        assert args.dry_run is True

    def test_output_dir_override(self) -> None:
        args = parse_args([
            "--profile", "profile/test.yaml",
            "--jobs", "jobs/inbox/test.md",
            "--output-dir", "/tmp/reports",
        ])
        assert args.output_dir == Path("/tmp/reports")

    def test_missing_required_args(self) -> None:
        """Missing --profile or --jobs should raise SystemExit."""
        with pytest.raises(SystemExit):
            parse_args([])
