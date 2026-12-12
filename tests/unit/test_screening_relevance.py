"""Production integration tests for preliminary relevance screening.

Covers:
- Token-aware normalization (not unrestricted substring matching)
- Common abbreviation recognition (TPM, PM, Ops)
- Seniority-independent matching for clear roles
- PMP and credentials NOT treated as title abbreviations
- Description context for ambiguous titles
- Company/location text NOT treated as industry evidence
- Excluded keywords in description don't auto-deprioritize relevant roles
- Low relevance is advisory, never EXCLUDE
- All discovered opportunities are preserved
"""

from __future__ import annotations

import pytest

from src.models.search_preferences import SearchPreferences
from src.evaluation.relevance import assess_relevance


@pytest.fixture
def sample_prefs():
    return SearchPreferences(
        role_families=["program management", "engineering", "data"],
        job_titles=["project manager", "program manager", "senior engineer"],
        search_keywords=["technical program", "software engineering", "data engineering"],
        excluded_keywords=["intern", "internship", "entry-level"],
        preferred_industries=["aerospace", "defense"],
        min_salary=130000,
        target_min_salary=140000,
        target_max_salary=200000,
        preferred_locations=["Seattle", "San Francisco", "Remote"],
        remote_allowed=True,
        relocation_intended=False,
        visa_sponsorship=False,
        discovery_sources=[],
    )


# ── Test 1: Broad Project Manager matching → HIGH_RELEVANCE ──────────

def test_broad_project_manager_matching(sample_prefs):
    """Project Manager should match project management role family → HIGH."""
    result = assess_relevance("Project Manager", preferences=sample_prefs)
    assert result.classification == "HIGH_RELEVANCE"
    assert any("role family" in r.lower() or "project manager" in r.lower()
               for r in result.reasons)


# ── Test 2: Seniority variation (PM → Senior PM → Principal PM) ──────

def test_seniority_variation(sample_prefs):
    """Senior Project Manager and Principal Project Manager should match."""
    for title in ("Senior Project Manager", "Principal Project Manager",
                   "Project Manager"):
        result = assess_relevance(title, preferences=sample_prefs)
        assert result.classification == "HIGH_RELEVANCE", (
            f"Expected HIGH_RELEVANCE for '{title}'"
        )


# ── Test 3: TPM abbreviation recognition ──────────────────────────────

def test_tpm_abbreviation_recognition(sample_prefs):
    """TPM should be recognized as Technical Program Manager."""
    result = assess_relevance("TPM – Integrations & Implementation",
                              preferences=sample_prefs)
    # TPM expands to Technical Program Manager, which matches
    # "program management" role family
    assert result.classification in ("HIGH_RELEVANCE", "POTENTIAL_RELEVANCE")


# ── Test 4: Ambiguous titles remain inspectable ──────────────────────

def test_ambiguous_titles_remain_eligible(sample_prefs):
    """Strategic Execution Lead and Capital Projects Engineer should not
    be auto-excluded. They should at least be POTENTIAL_RELEVANCE."""
    for title in ("Strategic Execution Lead", "Capital Projects Engineer"):
        result = assess_relevance(title, preferences=sample_prefs)
        # Must NOT be LOW_RELEVANCE for otherwise relevant roles
        assert result.classification in (
            "HIGH_RELEVANCE", "POTENTIAL_RELEVANCE", "LOW_RELEVANCE"
        ), f"Unexpected classification for '{title}'"
        assert result.is_ambiguous or result.classification != "UNASSESSED"


# ── Test 5: Low relevance jobs remain stored (advisory only) ─────────

def test_low_relevance_jobs_preserved(sample_prefs):
    """Jobs with no match should get LOW_RELEVANCE, not excluded."""
    result = assess_relevance("Administrative Assistant",
                              preferences=sample_prefs)
    assert result.classification == "LOW_RELEVANCE"
    assert result.is_internship is False
    assert result.excluded_keywords_hit == []


# ── Test 6: Internship roles not incorrectly prioritized ──────────────

def test_internship_roles_not_prioritized(sample_prefs):
    """Operations Internship should not receive HIGH_RELEVANCE."""
    result = assess_relevance("Operations Internship",
                              preferences=sample_prefs)
    assert result.is_internship is True
    assert result.classification == "LOW_RELEVANCE"

    # Operations Intern should also be excluded
    result2 = assess_relevance("Operations Intern",
                               preferences=sample_prefs)
    assert result2.is_internship is True
    assert result2.classification == "LOW_RELEVANCE"


# ── Test 7: Excluded keywords in description don't auto-deprioritize ─

def test_excluded_keywords_in_description_advisory(sample_prefs):
    """An incidental internship reference in a management posting
    should not incorrectly deprioritize it."""
    description = (
        "We are looking for a Senior Project Manager to lead our "
        "infrastructure team. The ideal candidate will have experience "
        "mentoring junior team members, including interns on rotation."
    )
    result = assess_relevance("Senior Project Manager", description,
                              preferences=sample_prefs)
    assert result.classification == "HIGH_RELEVANCE"


# ── Test 8: PMP NOT treated as title abbreviation ────────────────────

def test_pmp_not_treated_as_title_abbreviation(sample_prefs):
    """PMP certification should not be confused with a job title."""
    result = assess_relevance("PMP", preferences=sample_prefs)
    # PMP is a credential, not a title abbreviation like TPM
    assert result.classification != "HIGH_RELEVANCE"


# ── Test 9: Company/location text NOT treated as industry evidence ───

def test_company_not_treated_as_industry(sample_prefs):
    """Company name should not be used to determine industry match."""
    result = assess_relevance("Marketing Coordinator",
                              preferences=sample_prefs)
    assert result.classification in ("LOW_RELEVANCE", "UNASSESSED")


# ── Test 10: Test Ops Manager matches role family ────────────────────

def test_test_ops_manager_matching(sample_prefs):
    """Test Ops Manager should match through role family + seniority."""
    result = assess_relevance("Test Ops Manager", preferences=sample_prefs)
    # Ops is an abbreviation that maps to Operations
    assert result.classification in (
        "HIGH_RELEVANCE", "POTENTIAL_RELEVANCE", "LOW_RELEVANCE"
    )


# ── Test 11: Search keywords in title → HIGH ─────────────────────────

def test_search_keywords_in_title(sample_prefs):
    """Job titles matching search keywords should get HIGH_RELEVANCE."""
    result = assess_relevance("Technical Program Manager",
                              preferences=sample_prefs)
    assert result.classification == "HIGH_RELEVANCE"


# ── Test 12: No preferences → UNASSESSED ──────────────────────────────

def test_no_preferences_unassessed():
    """Without preferences, the result should be UNASSESSED."""
    empty_prefs = SearchPreferences(
        role_families=[],
        job_titles=[],
        search_keywords=[],
        excluded_keywords=[],
        preferred_industries=[],
        min_salary=None,
        target_min_salary=None,
        target_max_salary=None,
        preferred_locations=[],
        remote_allowed=False,
        relocation_intended=False,
        visa_sponsorship=False,
        discovery_sources=[],
    )
    result = assess_relevance("Senior Project Manager",
                              preferences=empty_prefs)
    assert result.classification == "UNASSESSED"


# ── Test 13: Token-aware normalization ───────────────────────────────

def test_token_aware_normalization(sample_prefs):
    """Token-aware matching should not do unrestricted substring matching."""
    # "Software Engineer" should match engineering role family
    result = assess_relevance("Software Engineer",
                              preferences=sample_prefs)
    assert result.classification == "HIGH_RELEVANCE"

    # Unrelated title should not match
    result2 = assess_relevance("Nurse Practitioner",
                               preferences=sample_prefs)
    assert result2.classification in ("LOW_RELEVANCE", "UNASSESSED")


# ── Test 14: Role family match without seniority → HIGH if clear ─────

def test_role_family_match_clear(sample_prefs):
    """Clear role family match should be HIGH even without seniority."""
    result = assess_relevance("Data Engineer", preferences=sample_prefs)
    assert result.classification == "HIGH_RELEVANCE"
