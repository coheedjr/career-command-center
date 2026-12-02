"""Shared fixtures for all tests."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_profile_path() -> Path:
    """Path to the synthetic candidate profile fixture."""
    return FIXTURES_DIR / "sample_profile.yaml"


@pytest.fixture
def sample_job_path() -> Path:
    """Path to the synthetic job description fixture."""
    return FIXTURES_DIR / "sample_job.md"


@pytest.fixture
def sample_assessment_path() -> Path:
    """Path to the synthetic assessment JSON fixture."""
    return FIXTURES_DIR / "sample_assessment.json"


@pytest.fixture
def sample_profile_data(sample_profile_path: Path) -> dict:
    """Loaded candidate profile data."""
    with open(sample_profile_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def sample_assessment_data(sample_assessment_path: Path) -> dict:
    """Loaded assessment data."""
    with open(sample_assessment_path, encoding="utf-8") as f:
        import json

        return json.load(f)
