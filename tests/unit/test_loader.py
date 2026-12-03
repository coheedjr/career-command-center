"""Tests for input loading (YAML profiles, Markdown job descriptions)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.loader import (
    load_job_description,
    load_profile,
)
from src.models.job import Compensation, JobDescription


class TestLoadProfile:
    """Tests for YAML profile loading."""

    def test_valid_profile(self, sample_profile_data: dict) -> None:
        """A valid YAML profile loads without error."""
        assert isinstance(sample_profile_data, dict)
        assert "contact" in sample_profile_data
        assert "experiences" in sample_profile_data
        assert "education" in sample_profile_data
        assert "skills" in sample_profile_data

    def test_profile_has_stable_ids(self, sample_profile_data: dict) -> None:
        """CA-03: All experiences have stable IDs."""
        for exp in sample_profile_data["experiences"]:
            assert "id" in exp
            assert len(exp["id"]) > 0

    def test_profile_contact_is_mapping(self, sample_profile_data: dict) -> None:
        """CA-03: Contact is a nested mapping, not flat fields."""
        assert isinstance(sample_profile_data["contact"], dict)
        assert "name" in sample_profile_data["contact"]
        assert "email" in sample_profile_data["contact"]

    def test_profile_has_certifications(self, sample_profile_data: dict) -> None:
        """CA-03: Profile has structured certifications."""
        assert "certifications" in sample_profile_data
        for cert in sample_profile_data["certifications"]:
            assert "id" in cert
            assert "issuing_body" in cert
            assert "name" in cert

    def test_profile_has_achievements(self, sample_profile_data: dict) -> None:
        """CA-03: Experiences have structured achievements."""
        for exp in sample_profile_data["experiences"]:
            for ach in exp.get("achievements", []):
                assert "id" in ach
                assert "description" in ach

    def test_profile_has_preferences(self, sample_profile_data: dict) -> None:
        """Profile has job preferences with salary ranges."""
        prefs = sample_profile_data.get("preferences", {})
        assert "min_salary" in prefs or "target_max_salary" in prefs


class TestLoadJobDescription:
    """Tests for Markdown/plain-text JD loading."""

    def test_valid_job_description(self) -> None:
        """A valid Markdown job description loads correctly."""
        from tests.conftest import FIXTURES_DIR
        job_path = FIXTURES_DIR / "sample_job.md"
        job = load_job_description(job_path)
        assert isinstance(job, JobDescription)
        assert job.title == "Senior Data Engineer"
        assert job.company == "DataFlow Inc."

    def test_job_has_requirements(self) -> None:
        """Job description has extracted requirements."""
        from tests.conftest import FIXTURES_DIR
        job_path = FIXTURES_DIR / "sample_job.md"
        job = load_job_description(job_path)
        assert len(job.requirements) > 0
        for req in job.requirements:
            assert req.id.startswith("req-")
            assert req.category in ("mandatory", "preferred")
            assert len(req.name) > 0
            assert len(req.description) > 0

    def test_job_has_compensation(self) -> None:
        """Job description extracts structured compensation."""
        from tests.conftest import FIXTURES_DIR
        job_path = FIXTURES_DIR / "sample_job.md"
        job = load_job_description(job_path)
        assert job.compensation is not None
        assert isinstance(job.compensation, Compensation)
        assert job.compensation.currency == "USD"
        assert job.compensation.minimum is not None
        assert job.compensation.maximum is not None

    def test_job_has_location(self) -> None:
        """Job description extracts location."""
        from tests.conftest import FIXTURES_DIR
        job_path = FIXTURES_DIR / "sample_job.md"
        job = load_job_description(job_path)
        assert job.location is not None
        assert len(job.location) > 0

    def test_job_with_source_file_override(self) -> None:
        """source_file can be overridden."""
        from tests.conftest import FIXTURES_DIR
        job_path = FIXTURES_DIR / "sample_job.md"
        job = load_job_description(job_path, source_file="custom/path.md")
        assert job.source_file == "custom/path.md"

    def test_empty_file_raises(self, tmp_path: Path) -> None:
        """Empty file raises ValueError."""
        empty_file = tmp_path / "empty.md"
        empty_file.write_text("")
        with pytest.raises(ValueError, match="empty"):
            load_job_description(empty_file)

    def test_missing_file_raises(self, tmp_path: Path) -> None:
        """Missing file raises FileNotFoundError."""
        missing = tmp_path / "missing.md"
        with pytest.raises(FileNotFoundError):
            load_job_description(missing)

    def test_invalid_yaml_profile_raises(self, tmp_path: Path) -> None:
        """Malformed YAML raises ValueError."""
        bad_yaml = tmp_path / "bad.yaml"
        bad_yaml.write_text("{{invalid yaml::")
        with pytest.raises(ValueError, match="Invalid YAML"):
            load_profile(bad_yaml)

    def test_profile_missing_required_fields(self, tmp_path: Path) -> None:
        """Profile missing required fields raises ValueError."""
        partial_yaml = tmp_path / "partial.yaml"
        partial_yaml.write_text("name: Test\n")
        with pytest.raises(ValueError, match="missing required fields"):
            load_profile(partial_yaml)

    def test_profile_missing_contact(self, tmp_path: Path) -> None:
        """Profile missing contact raises ValueError."""
        no_contact = tmp_path / "no_contact.yaml"
        no_contact.write_text(
            "experiences: []\n"
            "education: []\n"
            "skills: []\n"
        )
        with pytest.raises(ValueError, match="missing required fields"):
            load_profile(no_contact)
