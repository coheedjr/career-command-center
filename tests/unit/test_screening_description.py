"""Production integration tests for description completeness assessment.

Covers:
- Detailed descriptions with undisclosed compensation → COMPLETE
- Narrative descriptions without formal section headings → COMPLETE
- Summary-only postings → NEEDS_ENRICHMENT
- Empty/missing descriptions → MISSING
- No fabrication of qualification gaps
- No EXCLUDE based on completeness alone
"""

from __future__ import annotations

import pytest

from src.evaluation.description import assess_completeness


# ── Test: Full description with undisclosed compensation → COMPLETE ──

def test_full_description_undisclosed_compensation_complete():
    """A detailed description without disclosed compensation should
    still be classified as COMPLETE."""
    text = """\
Senior Software Engineer

We are seeking a Senior Software Engineer to join our team.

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

We offer competitive compensation and benefits.
"""
    result = assess_completeness(text)
    assert result.status == "COMPLETE"
    assert result.has_sufficient_qualification_info is True
    assert result.enrichment_required is False


# ── Test: Description without formal section headings can be COMPLETE ─

def test_narrative_description_complete():
    """A narrative description containing sufficient requirements
    (without '## Mandatory' headings) can be COMPLETE."""
    text = """\
We are looking for a Data Engineer to help build our data platform.
The ideal candidate will have strong experience with Python and SQL.
You will be responsible for designing and implementing ETL pipelines,
building data models, and optimizing query performance.

Required skills include:
- Proficiency in Python and SQL
- Experience with Apache Spark or similar distributed processing
- Knowledge of data warehousing concepts
- Familiarity with cloud platforms

Preferred qualifications:
- Master's degree in Computer Science or related field
- Experience with real-time data processing
- Knowledge of machine learning pipelines
"""
    result = assess_completeness(text)
    assert result.status == "COMPLETE"
    assert result.has_sufficient_qualification_info is True


# ── Test: Summary-only posting → NEEDS_ENRICHMENT ────────────────────

def test_summary_only_needs_enrichment():
    """A posting with only a company/role summary but no qualification
    details should require enrichment, not receive qualification assessment."""
    text = """\
Senior Software Engineer at Acme Corp

Acme Corp is building the future of aerospace technology. We are
looking for a passionate engineer to join our growing team in
Seattle. You will work on cutting-edge systems that power
next-generation spacecraft.

Join us and help make humanity multi-planetary!
"""
    result = assess_completeness(text)
    assert result.status == "SUMMARY_ONLY"
    assert result.enrichment_required is True
    assert result.has_sufficient_qualification_info is False


# ── Test: Empty description → MISSING ───────────────────────────────

def test_empty_description_missing():
    """An empty or nearly-empty description should be MISSING."""
    result = assess_completeness("")
    assert result.status == "MISSING"
    assert result.enrichment_required is True

    # Only whitespace
    result2 = assess_completeness("   \n\n   ")
    assert result2.status == "MISSING"


# ── Test: Too short description → MISSING ────────────────────────────

def test_very_short_description_missing():
    """A description too short to evaluate qualifications is MISSING."""
    result = assess_completeness("Data Engineer at Acme Corp")
    assert result.status == "MISSING"
    assert result.enrichment_required is True


# ── Test: Requirements section with one item → COMPLETE ──────────────

def test_requirements_section_sufficient():
    """Even a single requirement line makes the description sufficient."""
    text = """\
Position: Data Engineer

Mandatory Requirements:
- Strong Python programming skills and data experience
"""
    result = assess_completeness(text)
    assert result.status == "COMPLETE"
    assert result.has_sufficient_qualification_info is True


# ── Test: Completeness does not require compensation ─────────────────

def test_completeness_independent_of_compensation():
    """Compensation disclosure is not a prerequisite for COMPLETE."""
    text = """\
Engineering Manager

Responsibilities:
- Lead a team of 8 software engineers
- Drive technical strategy and architecture decisions
- Collaborate with product and design teams

Requirements:
- 7+ years of software engineering experience
- 3+ years of engineering management
- Strong communication and leadership skills
"""
    result = assess_completeness(text)
    assert result.status == "COMPLETE"
    assert result.has_compensation is False  # Not required for COMPLETE


# ── Test: Completeness does not require location ─────────────────────

def test_completeness_independent_of_location():
    """Location disclosure is not a prerequisite for COMPLETE."""
    text = """\
Project Manager

Key Requirements:
- PMP certification preferred
- 5+ years of project management experience
- Experience with Agile methodologies
- Strong stakeholder management skills
"""
    result = assess_completeness(text)
    assert result.status == "COMPLETE"
    assert result.has_location is False


# ── Test: Completeness does not require work arrangement ─────────────

def test_completeness_independent_of_work_arrangement():
    """Work arrangement disclosure is not a prerequisite for COMPLETE."""
    text = """\
Product Manager

What You'll Do:
- Own the product roadmap for our core platform
- Work closely with engineering, design, and sales
- Define and track key product metrics

What We're Looking For:
- 4+ years of product management experience
- Technical background with ability to work with engineers
- Strong analytical and communication skills
"""
    result = assess_completeness(text)
    assert result.status == "COMPLETE"
    assert result.has_work_arrangement is False


# ── Test: Character count recorded ───────────────────────────────────

def test_character_count_recorded():
    """The character count should be recorded for diagnostic purposes."""
    short_text = "Engineer"
    result = assess_completeness(short_text)
    assert result.character_count == len(short_text)
    assert result.character_count < 100  # Triggers MISSING

    long_text = "Engineer\n\n" + "Requirement line\n" * 10
    result2 = assess_completeness(long_text)
    # character_count uses stripped text length
    assert result2.character_count == len(long_text.strip())
    assert result2.character_count >= 100


# ── Test: Narrative with 2+ qualification indicators → COMPLETE ──────

def test_narrative_with_indicators():
    """A narrative with 2+ qualification indicators should be COMPLETE."""
    text = """\
We need a software engineer who has experience with cloud infrastructure.
The role requires strong problem-solving skills and the ability to
collaborate with cross-functional teams. Candidates should have a
bachelor's degree in computer science and at least 3 years of experience.
Preferred qualifications include knowledge of Kubernetes and Terraform.
"""
    result = assess_completeness(text)
    assert result.status == "COMPLETE"
    assert result.has_sufficient_qualification_info is True
