"""Tests for the CLI entry point (Milestone 1.4).

Tests:
  - Legacy argument parsing (--profile, --jobs, --dry-run, --api-url, --output-dir)
  - Subcommand registration (init, validate, info)
  - Subcommand dispatch
  - Missing required args in legacy mode
  - Subcommand help text
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from src.main import main


class TestLegacyArgs:
    """Test legacy pipeline argument parsing."""

    def test_required_args_defaults(self) -> None:
        """Legacy mode with profile and jobs sets expected defaults."""
        args = _parse(["--profile", "profile/test.yaml", "--jobs", "jobs/inbox/test.md"])
        assert args.profile == Path("profile/test.yaml")
        assert args.jobs == Path("jobs/inbox/test.md")
        assert args.dry_run is False
        assert args.api_url is None
        assert args.output_dir is None
        assert args.command is None

    def test_api_url_override(self) -> None:
        args = _parse([
            "--profile", "profile/test.yaml",
            "--jobs", "jobs/inbox/test.md",
            "--api-url", "http://custom:8080/v1",
        ])
        assert args.api_url == "http://custom:8080/v1"

    def test_dry_run_flag(self) -> None:
        args = _parse([
            "--profile", "profile/test.yaml",
            "--jobs", "jobs/inbox/test.md",
            "--dry-run",
        ])
        assert args.dry_run is True

    def test_output_dir_override(self) -> None:
        args = _parse([
            "--profile", "profile/test.yaml",
            "--jobs", "jobs/inbox/test.md",
            "--output-dir", "/tmp/reports",
        ])
        assert args.output_dir == Path("/tmp/reports")

    def test_missing_required_args_legacy_mode(self) -> None:
        """Missing --profile or --jobs without a subcommand returns error."""
        # Should return 1 (error) instead of raising
        exit_code = main([])
        assert exit_code == 1

    def test_only_profile_missing_jobs(self) -> None:
        """Only --profile without --jobs returns error."""
        exit_code = main(["--profile", "profile/test.yaml"])
        assert exit_code == 1

    def test_only_jobs_missing_profile(self) -> None:
        """Only --jobs without --profile returns error."""
        exit_code = main(["--jobs", "jobs/inbox/test.md"])
        assert exit_code == 1


class TestSubcommandParsing:
    """Test subcommand argument parsing."""

    def test_init_command(self) -> None:
        args = _parse(["init"])
        assert args.command == "init"

    def test_init_with_data_dir(self) -> None:
        args = _parse(["init", "--data-dir", "/custom/path"])
        assert args.command == "init"
        assert args.data_dir == "/custom/path"

    def test_init_with_overwrite(self) -> None:
        args = _parse(["init", "--overwrite"])
        assert args.command == "init"
        assert args.overwrite is True

    def test_validate_command(self) -> None:
        args = _parse(["validate"])
        assert args.command == "validate"

    def test_info_command(self) -> None:
        args = _parse(["info"])
        assert args.command == "info"


class TestSubcommandDispatch:
    """Test subcommand dispatch to handlers."""

    def test_init_succeeds(self, tmp_path: Path) -> None:
        """Init returns 0 (success) and creates directories."""
        exit_code = main(["init", "--data-dir", str(tmp_path)])
        assert exit_code == 0
        assert (tmp_path / "profile").is_dir()
        assert (tmp_path / "jobs").is_dir()
        assert (tmp_path / "reports").is_dir()
        assert (tmp_path / "candidate_profile.yaml").exists()
        assert (tmp_path / "search_preferences.yaml").exists()

    def test_init_with_overwrite(self, tmp_path: Path) -> None:
        """Init with overwrite and confirm flags succeeds."""
        exit_code = main([
            "init", "--data-dir", str(tmp_path),
            "--overwrite", "--confirm",
        ])
        assert exit_code == 0

    def test_info_succeeds_without_init(self, tmp_path: Path) -> None:
        """Info returns 0 even if data dir doesn't exist yet."""
        env_before = None
        if "CCC_DATA_DIR" in __import__("os").environ:
            env_before = __import__("os").environ["CCC_DATA_DIR"]
        try:
            __import__("os").environ["CCC_DATA_DIR"] = str(tmp_path / "nonexistent")
            exit_code = main(["info"])
            assert exit_code == 0
        finally:
            if env_before is not None:
                __import__("os").environ["CCC_DATA_DIR"] = env_before
            elif "CCC_DATA_DIR" in __import__("os").environ:
                del __import__("os").environ["CCC_DATA_DIR"]

    def test_validate_fails_without_init(self, tmp_path: Path) -> None:
        """Validate returns 1 when data directory doesn't exist."""
        env_before = None
        if "CCC_DATA_DIR" in __import__("os").environ:
            env_before = __import__("os").environ["CCC_DATA_DIR"]
        try:
            __import__("os").environ["CCC_DATA_DIR"] = str(tmp_path / "nonexistent")
            exit_code = main(["validate"])
            assert exit_code == 1
        finally:
            if env_before is not None:
                __import__("os").environ["CCC_DATA_DIR"] = env_before
            elif "CCC_DATA_DIR" in __import__("os").environ:
                del __import__("os").environ["CCC_DATA_DIR"]


class TestSubcommandHelp:
    """Test that subcommands provide help text."""

    def test_init_help(self) -> None:
        with pytest.raises(SystemExit) as exc:
            _parse(["init", "--help"])
        assert exc.value.code == 0

    def test_validate_help(self) -> None:
        with pytest.raises(SystemExit) as exc:
            _parse(["validate", "--help"])
        assert exc.value.code == 0

    def test_info_help(self) -> None:
        with pytest.raises(SystemExit) as exc:
            _parse(["info", "--help"])
        assert exc.value.code == 0

    def test_db_help(self) -> None:
        with pytest.raises(SystemExit) as exc:
            _parse(["db", "--help"])
        assert exc.value.code == 0

    def test_db_init_help(self) -> None:
        with pytest.raises(SystemExit) as exc:
            _parse(["db", "init", "--help"])
        assert exc.value.code == 0

    def test_db_status_help(self) -> None:
        with pytest.raises(SystemExit) as exc:
            _parse(["db", "status", "--help"])
        assert exc.value.code == 0

    def test_db_list_help(self) -> None:
        with pytest.raises(SystemExit) as exc:
            _parse(["db", "list", "--help"])
        assert exc.value.code == 0

    def test_db_show_help(self) -> None:
        with pytest.raises(SystemExit) as exc:
            _parse(["db", "show", "--help"])
        assert exc.value.code == 0

    def test_db_import_help(self) -> None:
        with pytest.raises(SystemExit) as exc:
            _parse(["db", "import", "--help"])
        assert exc.value.code == 0


# ── DB Subcommand Tests ──────────────────────────────────────────────


class TestDBSubcommandDispatch:
    """Test DB subcommand dispatch."""

    def test_db_init_succeeds(self, tmp_path: Path) -> None:
        """DB init returns 0 and creates database."""
        db_path = tmp_path / "test.db"
        exit_code = main([
            "db", "init", "--db-path", str(db_path),
        ])
        assert exit_code == 0
        assert db_path.exists()

    def test_db_status_on_existing_db(self, tmp_path: Path) -> None:
        """DB status works on an existing database."""
        db_path = tmp_path / "test.db"
        main(["db", "init", "--db-path", str(db_path)])
        exit_code = main(["db", "status", "--db-path", str(db_path)])
        assert exit_code == 0

    def test_db_status_on_missing_db_fails(self, tmp_path: Path) -> None:
        """DB status returns 1 when database doesn't exist."""
        db_path = tmp_path / "missing.db"
        exit_code = main(["db", "status", "--db-path", str(db_path)])
        assert exit_code == 1

    def test_db_list_on_empty_db(self, tmp_path: Path) -> None:
        """DB list returns 0 on an empty database."""
        db_path = tmp_path / "test.db"
        main(["db", "init", "--db-path", str(db_path)])
        exit_code = main(["db", "list", "--db-path", str(db_path)])
        assert exit_code == 0

    def test_db_show_on_missing_job_fails(self, tmp_path: Path) -> None:
        """DB show returns 1 for a non-existent job."""
        db_path = tmp_path / "test.db"
        main(["db", "init", "--db-path", str(db_path)])
        exit_code = main([
            "db", "show", "nonexistent-id",
            "--db-path", str(db_path),
        ])
        assert exit_code == 1

    def test_db_import_succeeds(self, tmp_path: Path) -> None:
        """DB import returns 0 for a valid job file."""
        sample_job = (
            Path(__file__).parent.parent / "fixtures" / "sample_job.md"
        )
        db_path = tmp_path / "test.db"
        main(["db", "init", "--db-path", str(db_path)])
        exit_code = main([
            "db", "import", str(sample_job),
            "--source-id", "test_import",
            "--db-path", str(db_path),
        ])
        assert exit_code == 0

    def test_db_list_after_import(self, tmp_path: Path) -> None:
        """DB list shows imported job."""
        sample_job = (
            Path(__file__).parent.parent / "fixtures" / "sample_job.md"
        )
        db_path = tmp_path / "test.db"
        main(["db", "init", "--db-path", str(db_path)])
        main([
            "db", "import", str(sample_job),
            "--source-id", "test_import",
            "--db-path", str(db_path),
        ])
        exit_code = main(["db", "list", "--db-path", str(db_path)])
        assert exit_code == 0


# ── Helpers ──────────────────────────────────────────────────────────

def _parse(argv: list[str]) -> argparse.Namespace:
    """Parse CLI arguments using the same parser as main()."""
    parser = argparse.ArgumentParser(prog="ccc")
    parser.add_argument("--profile", type=Path, default=None)
    parser.add_argument("--jobs", type=Path, default=None)
    parser.add_argument("--api-url", default=None)
    parser.add_argument("--dry-run", action="store_true", default=False)
    parser.add_argument("--output-dir", type=Path, default=None)
    from src.cli.commands import register_subcommands
    register_subcommands(parser)
    return parser.parse_args(argv)
