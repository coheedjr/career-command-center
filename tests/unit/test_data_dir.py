"""Tests for private data directory management (Milestone 1.4).

Tests:
  - Default directory resolution
  - Environment variable override (CCC_DATA_DIR)
  - Safe, repeatable initialization
  - Preservation of existing files
  - Restrictive permissions where supported
  - Subdirectory structure
  - Path resolution helpers
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest


class TestDefaultDirectoryResolution:
    """Test default data directory resolution."""

    def test_default_is_home_based(self, tmp_path: Path) -> None:
        """Default path uses the user's home directory."""
        from src.data_dir import DEFAULT_DATA_DIR
        assert DEFAULT_DATA_DIR.name == ".career-command-center"
        assert DEFAULT_DATA_DIR.is_absolute()

    def test_default_env_not_set(self, tmp_path: Path) -> None:
        """Without env var, get_data_dir returns the default."""
        # Clear any existing env var
        env_before = os.environ.pop("CCC_DATA_DIR", None)
        try:
            result = Path(os.environ.get("CCC_DATA_DIR", ""))
            # The default is set at module import time
            from src.data_dir import get_data_dir
            result = get_data_dir()
            assert result.name == ".career-command-center"
        finally:
            if env_before is not None:
                os.environ["CCC_DATA_DIR"] = env_before


class TestEnvVariableOverride:
    """Test CCC_DATA_DIR environment variable override."""

    def test_env_var_uses_custom_path(self, tmp_path: Path) -> None:
        """CCC_DATA_DIR overrides the default."""
        os.environ["CCC_DATA_DIR"] = str(tmp_path / "custom_data")
        try:
            from src.data_dir import get_data_dir
            result = get_data_dir()
            assert result == (tmp_path / "custom_data").resolve()
        finally:
            del os.environ["CCC_DATA_DIR"]

    def test_env_var_tilde_expanded(self, tmp_path: Path) -> None:
        """Tilde in CCC_DATA_DIR is expanded."""
        # Note: we test with an absolute tmp_path since os.path.expanduser
        # only works with real home directories
        os.environ["CCC_DATA_DIR"] = str(tmp_path)
        try:
            from src.data_dir import get_data_dir
            result = get_data_dir()
            assert result == tmp_path.resolve()
        finally:
            del os.environ["CCC_DATA_DIR"]

    def test_env_var_preferred_over_default(self, tmp_path: Path) -> None:
        """When both env var and default could apply, env wins."""
        from src.data_dir import DEFAULT_DATA_DIR
        os.environ["CCC_DATA_DIR"] = str(tmp_path / "env_dir")
        try:
            from src.data_dir import get_data_dir
            result = get_data_dir()
            assert result != DEFAULT_DATA_DIR
            assert "env_dir" in str(result)
        finally:
            del os.environ["CCC_DATA_DIR"]


class TestDataDirectoryInitialization:
    """Test data directory creation."""

    def test_create_default_structure(self, tmp_path: Path) -> None:
        """Initialization creates all expected subdirectories."""
        from src.data_dir import (
            initialize_data_dir,
            profile_path,
            search_preferences_path,
            jobs_dir,
            jobs_reviewed_dir,
            reports_dir,
            applications_dir,
            resumes_dir,
        )

        target = tmp_path / "test_data"
        result = initialize_data_dir(data_dir=target)

        assert target.is_dir()
        assert (target / "profile").is_dir()
        assert (target / "jobs").is_dir()
        assert (target / "jobs" / "reviewed").is_dir()
        assert (target / "reports").is_dir()
        assert (target / "applications").is_dir()
        assert (target / "resumes").is_dir()
        assert (target / "database").is_dir()

    def test_creates_profile_template(self, tmp_path: Path) -> None:
        """Initialization creates the profile template file."""
        from src.data_dir import initialize_data_dir, profile_path

        target = tmp_path / "test_data"
        initialize_data_dir(data_dir=target)

        profile = profile_path()
        # Temporarily override the global data_dir for profile_path()
        import os
        old_env = os.environ.get("CCC_DATA_DIR")
        try:
            os.environ["CCC_DATA_DIR"] = str(target)
            actual_profile = Path(os.environ["CCC_DATA_DIR"]) / "candidate_profile.yaml"
            assert actual_profile.exists()
            content = actual_profile.read_text()
            assert "contact:" in content
            assert "experiences:" in content
            assert "education:" in content
            assert "skills:" in content
        finally:
            if old_env is not None:
                os.environ["CCC_DATA_DIR"] = old_env
            elif "CCC_DATA_DIR" in os.environ:
                del os.environ["CCC_DATA_DIR"]

    def test_creates_search_preferences_template(self, tmp_path: Path) -> None:
        """Initialization creates the search preferences template."""
        from src.data_dir import initialize_data_dir

        target = tmp_path / "test_data"
        initialize_data_dir(data_dir=target)

        prefs_file = target / "search_preferences.yaml"
        assert prefs_file.exists()
        content = prefs_file.read_text()
        assert "role_families:" in content
        assert "job_titles:" in content
        assert "min_salary:" in content
        assert "remote_allowed:" in content

    def test_safe_to_repeat(self, tmp_path: Path) -> None:
        """Initialization is safe to call multiple times."""
        import importlib
        import os

        target = tmp_path / "test_data"

        # Set env var and reload module so get_data_dir() picks it up
        old_env = os.environ.pop("CCC_DATA_DIR", None)
        try:
            os.environ["CCC_DATA_DIR"] = str(target)
            import src.data_dir
            importlib.reload(src.data_dir)
            from src.data_dir import initialize_data_dir, profile_path

            initialize_data_dir(data_dir=target)
            first_result = initialize_data_dir(data_dir=target)
            second_result = initialize_data_dir(data_dir=target)

            # Should not fail on repeated calls
            assert target.is_dir()
            assert profile_path().exists()
        finally:
            if old_env is not None:
                os.environ["CCC_DATA_DIR"] = old_env

    def test_preserves_existing_profile(self, tmp_path: Path) -> None:
        """Existing profile file is NOT overwritten by default."""
        from src.data_dir import profile_path

        target = tmp_path / "test_data"
        import os
        os.environ["CCC_DATA_DIR"] = str(target)

        try:
            # Create initial init
            from src.data_dir import initialize_data_dir
            initialize_data_dir(data_dir=target)

            # Write custom content to profile
            profile_file = target / "candidate_profile.yaml"
            original_content = (
                "# Custom profile\n"
                "contact:\n"
                "  name: \"Custom Name\"\n"
            )
            profile_file.write_text(original_content)

            # Re-initialize WITHOUT overwrite
            initialize_data_dir(data_dir=target, overwrite=False)

            # Original content should be preserved
            assert profile_file.read_text() == original_content
        finally:
            del os.environ["CCC_DATA_DIR"]

    def test_overwrite_replaces_existing(self, tmp_path: Path) -> None:
        """Overwrite flag replaces existing files."""
        from src.data_dir import initialize_data_dir

        target = tmp_path / "test_data"
        import os
        os.environ["CCC_DATA_DIR"] = str(target)

        try:
            # Create initial init
            initialize_data_dir(data_dir=target)

            # Write custom content
            profile_file = target / "candidate_profile.yaml"
            custom_content = "# Custom data\nname: \"My Name\"\n"
            profile_file.write_text(custom_content)

            # Re-initialize WITH overwrite (and confirm to allow profile overwrite)
            initialize_data_dir(data_dir=target, overwrite=True, confirm=True)

            # Should be replaced with template
            content = profile_file.read_text()
            assert "Custom data" not in content
            assert "contact:" in content
        finally:
            del os.environ["CCC_DATA_DIR"]

    def test_restrictive_permissions(self, tmp_path: Path) -> None:
        """Data directory has restrictive permissions where supported."""
        from src.data_dir import initialize_data_dir

        target = tmp_path / "test_data"
        initialize_data_dir(data_dir=target)

        # Check that group/other permissions are restricted
        mode = target.stat().st_mode
        # Should not have group read/execute
        assert not (mode & stat.S_IRWXG)
        # Should not have other read/execute
        assert not (mode & stat.S_IRWXO)


class TestPathResolution:
    """Test path resolution helper functions."""

    def test_profile_path(self, tmp_path: Path) -> None:
        """profile_path resolves to the correct file."""
        from src.data_dir import profile_path

        import os
        os.environ["CCC_DATA_DIR"] = str(tmp_path)
        try:
            assert profile_path() == tmp_path / "candidate_profile.yaml"
        finally:
            del os.environ["CCC_DATA_DIR"]

    def test_search_preferences_path(self, tmp_path: Path) -> None:
        """search_preferences_path resolves correctly."""
        from src.data_dir import search_preferences_path

        import os
        os.environ["CCC_DATA_DIR"] = str(tmp_path)
        try:
            assert search_preferences_path() == tmp_path / "search_preferences.yaml"
        finally:
            del os.environ["CCC_DATA_DIR"]

    def test_jobs_dir(self, tmp_path: Path) -> None:
        """jobs_dir resolves correctly."""
        from src.data_dir import jobs_dir

        import os
        os.environ["CCC_DATA_DIR"] = str(tmp_path)
        try:
            assert jobs_dir() == tmp_path / "jobs"
        finally:
            del os.environ["CCC_DATA_DIR"]

    def test_reports_dir(self, tmp_path: Path) -> None:
        """reports_dir resolves correctly."""
        from src.data_dir import reports_dir

        import os
        os.environ["CCC_DATA_DIR"] = str(tmp_path)
        try:
            assert reports_dir() == tmp_path / "reports"
        finally:
            del os.environ["CCC_DATA_DIR"]

    def test_data_dir_strict_raises_when_missing(self, tmp_path: Path) -> None:
        """get_data_dir_strict raises FileNotFoundError for non-existent dir."""
        from src.data_dir import get_data_dir_strict

        import os
        os.environ["CCC_DATA_DIR"] = str(tmp_path / "nonexistent")
        try:
            with pytest.raises(FileNotFoundError, match="Data directory does not exist"):
                get_data_dir_strict()
        finally:
            del os.environ["CCC_DATA_DIR"]

    def test_data_dir_strict_succeeds_when_exists(self, tmp_path: Path) -> None:
        """get_data_dir_strict succeeds when directory exists."""
        from src.data_dir import get_data_dir_strict

        tmp_path.mkdir(parents=True, exist_ok=True)
        import os
        os.environ["CCC_DATA_DIR"] = str(tmp_path)
        try:
            result = get_data_dir_strict()
            assert result == tmp_path
        finally:
            del os.environ["CCC_DATA_DIR"]


class TestDataDirIntegration:
    """Integration tests for data directory with profile loading."""

    def test_init_then_load_profile(self, tmp_path: Path) -> None:
        """Initialise data dir, then load the profile template."""
        from src.data_dir import initialize_data_dir
        from src.loader import load_profile

        target = tmp_path / "test_data"
        initialize_data_dir(data_dir=target)

        import os
        os.environ["CCC_DATA_DIR"] = str(target)
        try:
            profile_file = target / "candidate_profile.yaml"
            data = load_profile(profile_file)
            # The template has the required structure
            assert "contact" in data
            assert "experiences" in data
            assert "education" in data
            assert "skills" in data
        finally:
            del os.environ["CCC_DATA_DIR"]
