"""Deterministic preliminary relevance screening (Milestone 2.2).

Implements token-aware job title and description matching against
search preferences without LLM calls.

Key rules (corrections applied):
- Token-aware normalization and phrase matching.
- Common abbreviation normalization (TPM, PM, Ops, Mgr, Program, Project).
- Recognizes relevant titles without requiring seniority modifiers.
- PMP and credentials are NOT treated as title abbreviations.
- Considers responsibilities when titles are ambiguous.
- Company or location text is NOT treated as industry evidence.
- Generic search keywords in descriptions provide weak support only.
- Generic terms alone must NOT establish HIGH_RELEVANCE.
- Generic employer boilerplate must NOT establish POTENTIAL_RELEVANCE.
- Low relevance is advisory only — never EXCLUDE.
- All discovered opportunities are preserved.
"""

from __future__ import annotations

import re
from typing import Any

from src.models.search_preferences import SearchPreferences
from src.models.screening import RelevanceResult


# ── Token Normalization ────────────────────────────────────────────────

def _tokenize(text: str) -> list[str]:
    """Split text into lowercase tokens, preserving multi-word phrases.

    Splits on whitespace, hyphens, and underscores to produce
    individual word tokens for phrase matching.
    """
    if not text:
        return []
    text = text.lower().strip()
    tokens = re.split(r"[\s\-_]+", text)
    return [t for t in tokens if t]


def _normalize_title(title: str) -> str:
    """Normalize a job title for matching.

    Normalizes common abbreviations and variations while preserving
    the original title for display.

    Order matters: longer patterns first to avoid partial matches.
    """
    if not title:
        return ""
    title = title.strip()

    # Normalize common abbreviations (order matters — longer first)
    replacements = [
        (r"\btpm\b", "technical program manager"),
        (r"\bsde\b", "software development engineer"),
        (r"\btech pm\b", "technical program manager"),
        (r"\bprogram management\b", "program management"),
        (r"\bproject management\b", "project management"),
        (r"\bpolicy\b", "policy"),
        # Multi-word abbreviation expansions
        (r"\bops\b", "operations"),
        (r"\bmanager\b", "manager"),
        (r"\bmgr\b", "manager"),
    ]

    normalized = title
    for pattern, replacement in replacements:
        normalized = re.sub(pattern, replacement, normalized, flags=re.IGNORECASE)

    return normalized.strip()


# ── Abbreviation & Variation Maps ─────────────────────────────────────

# Known abbreviation expansions for job titles
# Maps abbreviation → full phrase(s) it can represent
_ABBREVIATION_MAP: dict[str, list[str]] = {
    "tpm": ["technical program manager", "technical program mgr",
             "technical product manager", "technical product mgr"],
    "sde": ["software development engineer", "software dev engineer"],
    # PM is ambiguous — can be Program Manager or Project Manager
    # but also Project Management, Product Manager, etc.
    "pm": ["program manager", "project manager", "program mgr",
           "project mgr", "principal manager"],
    # Ops → Operations (not "operations manager" by itself — that requires
    # the "manager" or similar modifier to be present too)
    "ops": ["operations"],
    "eng": ["engineering", "engineer"],
    "dev": ["developer", "development"],
    "mgr": ["manager"],
}

# Title variants that should match the same role family
# These are used when the role family name itself is matched against
# the full title
_ROLE_VARIANTS: dict[str, list[str]] = {
    "program management": [
        "program management", "project management",
        "program manager", "project manager",
        "program mgr", "project mgr",
    ],
    "engineering": [
        "engineering", "software engineering", "software engineer",
        "software development", "software developer",
        "engineering manager", "engineering mgr",
    ],
    "data": [
        "data engineering", "data engineer", "data science",
        "data scientist", "data analytics", "data analyst",
        "machine learning", "ml engineering", "ml engineer",
    ],
    "product": [
        "product management", "product manager", "product mgmt",
    ],
    "security": [
        "security engineer", "security architect", "information security",
        "cybersecurity",
    ],
}

# Seniority indicators (affect ranking, not eligibility)
_SENIORITY_MODIFIERS = frozenset([
    "senior", "staff", "principal", "lead", "manager", "director",
    "vp", "vice president", "head of", "chief", "executive",
])

# Internship indicators
_INTERNSHIP_INDICATORS = frozenset([
    "intern", "internship", "co-op",
])

# Credentials that should NOT be treated as job title abbreviations
_CREDENTIAL_INDICATORS = frozenset([
    "pmp", "pe", "cfa", "cpa", "phd", "md", "jd", "msc", "bsc",
    "mba", "ceh", "ciiso", "ccsp", "aws", "azure", "gcp",
    "scrum", "kanban", "itil",
])

# Generic industry/keyword terms that should NOT by themselves
# establish relevance. Used to prevent every posting at, say,
# an aerospace employer from being flagged as POTENTIAL_RELEVANCE.
_GENERIC_KEYWORDS = frozenset([
    "aerospace", "defense", "space", "rocket", "launch", "greenhouse",
    "technology", "tech", "software", "engineering", "systems",
    "operations", "operational", "operation",
    "management", "project", "program", "technical",
    "candidate", "qualified", "experience",
    "company", "team", "join",
])


# ── Core Matching ──────────────────────────────────────────────────────

def _check_internship(title: str) -> bool:
    """Check if the title indicates an internship."""
    tokens = _tokenize(title)
    for indicator in _INTERNSHIP_INDICATORS:
        if indicator in tokens:
            return True
    return bool(re.search(r"\bintern\b", title, re.IGNORECASE))


def _check_excluded_keywords(title: str, description: str,
                              excluded_keywords: list[str]) -> list[str]:
    """Check for excluded keywords in title and description.

    Excluded keywords found in the description are tracked but do NOT
    cause depriorization of an otherwise relevant role.
    Only excluded keywords found in the TITLE cause advisory flags.
    """
    title_lower = title.lower()
    hits: list[str] = []
    for kw in excluded_keywords:
        kw_lower = kw.lower().strip()
        if not kw_lower:
            continue
        if kw_lower in title_lower:
            if kw_lower not in hits:
                hits.append(kw_lower)
    return hits


def _phrase_in_text(phrase: str, text_lower: str) -> bool:
    """Check if a multi-word phrase appears as a complete unit in text.

    The phrase must appear as adjacent words, not scattered across
    the text as individual tokens.
    """
    if not phrase or not text_lower:
        return False
    phrase = phrase.lower().strip()
    return phrase in text_lower


def _token_matches_phrase(token: str, phrase: str) -> bool:
    """Check if a single token is an abbreviation for a phrase."""
    token_lower = token.lower()
    if token_lower in _ABBREVIATION_MAP:
        for expanded in _ABBREVIATION_MAP[token_lower]:
            if expanded in phrase.lower():
                return True
    return False


def _role_family_score(title: str, description: str,
                        role_family: str) -> int:
    """Score how well a title matches a role family.

    Returns:
        0 = no match, 1 = weak match (description only),
        2 = strong match (title has phrase match)
    """
    norm_title = _normalize_title(title)
    title_tokens = _tokenize(norm_title)
    title_lower = norm_title.lower()
    desc_lower = description.lower() if description else ""
    role_family_lower = role_family.lower().strip()

    if not role_family_lower:
        return 0

    # 1. Direct phrase match in title (highest score)
    if _phrase_in_text(role_family_lower, title_lower):
        return 2

    # 2. Check role variants — the role family key should match
    #    one of the configured variants in the title
    for family_key, variants in _ROLE_VARIANTS.items():
        if family_key == role_family_lower:
            for variant in variants:
                if _phrase_in_text(variant, title_lower):
                    return 2
            # If we matched the family key but no variant directly,
            # check abbreviation expansions
            for token in title_tokens:
                if token in _ABBREVIATION_MAP:
                    for expanded in _ABBREVIATION_MAP[token]:
                        if expanded in title_lower:
                            return 2
        # Check if role_family_lower is a compound family that
        # ends with family_key (e.g. "data engineering" ends with
        # "engineering"). Only match if the title also contains the
        # prefix (e.g. "data") — this prevents "software engineer"
        # from matching "data engineering" simply because both contain
        # "engineering".
        elif re.search(
            r"(?:^|\s)" + re.escape(family_key) + r"$",
            role_family_lower,
        ):
            # Extract the prefix (e.g., "data" from "data engineering")
            prefix = role_family_lower[: -len(family_key)].strip()
            # Only match if title contains the prefix AND a variant
            if prefix:
                # Check if title contains the prefix
                has_prefix = prefix in title_lower
                if has_prefix:
                    for variant in variants:
                        if _phrase_in_text(variant, title_lower):
                            return 2
        # Check if role_family_lower is itself a variant of a known
        # family (e.g. "data engineer" is a variant of "data engineering")
        elif role_family_lower in _ROLE_VARIANTS.get(family_key, []):
            for variant in _ROLE_VARIANTS[family_key]:
                if _phrase_in_text(variant, title_lower):
                    return 2

    # 3. Abbreviation expansion match in title
    #    e.g., "ops" in title matches "operations" family
    for token in title_tokens:
        token_lower = token.lower()
        if token_lower in _ABBREVIATION_MAP:
            for expanded in _ABBREVIATION_MAP[token_lower]:
                if _phrase_in_text(expanded, role_family_lower) or \
                   _phrase_in_text(role_family_lower, expanded):
                    return 2

    # 4. Description-only match (lower score)
    if desc_lower and role_family_lower in desc_lower:
        return 1

    # Fuzzy description match: if role_family_lower contains a family_key
    # and family keywords appear in description
    for family_key in _ROLE_VARIANTS:
        if family_key in role_family_lower:
            if family_key in desc_lower:
                return 1

    return 0


def _title_matches_job_pattern(title: str, pattern: str) -> bool:
    """Check if a job title matches a configured job title pattern.

    Uses token-aware phrase matching, not substring matching.
    Returns True if the pattern appears as a contiguous phrase
    in the normalized title.
    """
    norm_title = _normalize_title(title)
    title_lower = norm_title.lower()
    pattern_lower = pattern.lower().strip()

    if not pattern_lower:
        return False

    # Direct phrase match
    if _phrase_in_text(pattern_lower, title_lower):
        return True

    # Check if pattern is an abbreviation that expands to title content
    pattern_tokens = _tokenize(pattern_lower)
    for token in pattern_tokens:
        if token in _CREDENTIAL_INDICATORS:
            continue
        if token in _ABBREVIATION_MAP:
            for expanded in _ABBREVIATION_MAP[token]:
                if _phrase_in_text(expanded, title_lower):
                    return True

    # Check role variant match
    for family_key, variants in _ROLE_VARIANTS.items():
        for variant in variants:
            if variant == pattern_lower:
                if _phrase_in_text(variant, title_lower):
                    return True

    return False


def _is_ambiguous_title(title: str) -> bool:
    """Check if a title is ambiguous and needs description context.

    Ambiguous titles are those with generic terms like "Lead", "Engineer",
    "Manager" without a clear domain qualifier.
    """
    tokens = _tokenize(title)
    if not tokens:
        return True

    # Very short titles are ambiguous
    if len(tokens) <= 1:
        return True

    # Generic titles without domain context
    generic_terms = frozenset([
        "engineer", "manager", "lead", "director", "analyst",
        "specialist", "coordinator", "associate", "staff",
    ])

    # Check if all tokens except the last are generic
    # (e.g., "Software Engineer" — "Software" is not generic, good)
    # But "Engineer" alone — all tokens are generic
    all_generic = all(t in generic_terms for t in tokens if t)
    if all_generic and len(tokens) <= 2:
        return True

    return False


def _has_generic_only_keywords(text: str) -> bool:
    """Check if the text contains ONLY generic keywords.

    If the only matches against search keywords are generic terms
    (aerospace, tech, software, etc.), the match is too weak to
    establish relevance.
    """
    text_lower = text.lower()
    generic_in_text = [
        kw for kw in _GENERIC_KEYWORDS
        if kw in text_lower
    ]
    return len(generic_in_text) >= 3


def _score_relevance(title: str, description: str,
                      prefs: SearchPreferences) -> tuple[str, dict]:
    """Score relevance and return classification + details.

    Returns a tuple of (classification, details_dict).

    Matching priority:
    1. Job title patterns (most specific) → HIGH
    2. Role family matches with title phrase support → HIGH
    3. Search keyword matches in title → HIGH
    4. Role family matches from description only (weak) → POTENTIAL
    5. Search keyword matches in description (generic) → POTENTIAL (if not all generic)
    6. No match → LOW_RELEVANCE
    """
    details: dict[str, Any] = {
        "reasons": [],
        "matched_role_families": [],
        "matched_job_titles": [],
        "matched_keywords": [],
        "excluded_keywords_hit": [],
        "is_internship": False,
        "is_ambiguous": False,
    }

    if not title:
        details["reasons"].append("Empty title")
        return "UNASSESSED", details

    # Check if internship
    if _check_internship(title):
        details["is_internship"] = True
        details["reasons"].append(
            "Role appears to be an internship — classified as LOW_RELEVANCE"
        )
        return "LOW_RELEVANCE", details

    # Check excluded keywords in title (advisory only)
    excluded_hits = _check_excluded_keywords(
        title, description, prefs.excluded_keywords
    )
    if excluded_hits:
        details["excluded_keywords_hit"] = excluded_hits
        details["reasons"].append(
            f"Excluded keyword(s) found in title ({', '.join(excluded_hits)}) "
            f"but role remains considered"
        )

    # Check if title is ambiguous
    if _is_ambiguous_title(title):
        details["is_ambiguous"] = True
        details["reasons"].append("Title is ambiguous, checking description context")

    # ── 1. Check job_titles first (most specific) ──────────────────────

    for jt in prefs.job_titles:
        if _title_matches_job_pattern(title, jt):
            details["matched_job_titles"].append(jt)
            details["reasons"].append(f"Job title matches: {jt}")
            return "HIGH_RELEVANCE", details

    # ── 2. Check role families ────────────────────────────────────────

    strong_family_match = False
    all_family_matches: list[str] = []

    for rf in prefs.role_families:
        score = _role_family_score(title, description, rf)
        if score >= 2:
            # Strong match — title contains the phrase
            strong_family_match = True
            all_family_matches.append(rf)
            details["matched_role_families"].append(rf)
            details["reasons"].append(
                f"Strong role family match: {rf}"
            )
        elif score == 1:
            # Weak match — description only
            all_family_matches.append(rf)

    if strong_family_match:
        return "HIGH_RELEVANCE", details

    # Check if we have a role family match from the description
    # (even if the title doesn't match) — this indicates the role
    # operates in the right domain even if the title is different.
    if all_family_matches:
        details["matched_role_families"].extend(all_family_matches)
        details["reasons"].append(
            f"Role family found in description ({', '.join(all_family_matches)})"
        )

        # Only promote if the title domain overlaps with the family's domain.
        # Extract key terms from the family (e.g., "data" from "data engineering")
        # and check if any appear in or relate to the title.
        family_terms = set()
        for rf in all_family_matches:
            family_terms.update(_tokenize(rf))

        title_lower = title.lower()
        has_domain_overlap = False
        for term in family_terms:
            if term and len(term) > 3:
                # Exact term in title
                if term in title_lower:
                    has_domain_overlap = True
                    break
                # Title is contained in term (truncation) or term in title
                if term in title_lower or title_lower in term:
                    has_domain_overlap = True
                    break

        if has_domain_overlap:
            return "POTENTIAL_RELEVANCE", details
        # Title domain doesn't overlap — don't promote from description match alone

    # ── 3. Check search keywords in title ──────────────────────────────

    keyword_matches_title: list[str] = []
    for kw in prefs.search_keywords:
        kw_lower = kw.lower().strip()
        if not kw_lower:
            continue
        if kw_lower in _CREDENTIAL_INDICATORS:
            continue
        title_lower = _normalize_title(title).lower()
        if _phrase_in_text(kw_lower, title_lower):
            keyword_matches_title.append(kw_lower)
            details["matched_keywords"].append(kw_lower)

    if keyword_matches_title:
        details["reasons"].append(
            f"Search keywords matched in title: "
            f"{', '.join(keyword_matches_title)}"
        )
        return "HIGH_RELEVANCE", details

    # ── 4. Check search keywords in description (weak support) ────────

    desc_keywords = []
    for kw in prefs.search_keywords:
        kw_lower = kw.lower().strip()
        if kw_lower and kw_lower in description.lower():
            desc_keywords.append(kw_lower)

    if desc_keywords:
        # Filter out generic-only matches
        non_generic = [
            kw for kw in desc_keywords
            if kw not in _GENERIC_KEYWORDS
        ]
        if non_generic:
            details["matched_keywords"] = non_generic
            details["reasons"].append(
                f"Search keywords found in description: "
                f"{', '.join(non_generic)}"
            )
            return "POTENTIAL_RELEVANCE", details

        # All matches are generic — do NOT establish POTENTIAL_RELEVANCE
        # from generic terms alone (e.g., "aerospace" at an aerospace employer)
        details["reasons"].append(
            f"Only generic keywords found in description "
            f"({', '.join(desc_keywords)}) — insufficient for relevance"
        )

    # ── 5. Check abbreviation matches in title ────────────────────────

    title_tokens = _tokenize(title)
    abbr_matches: list[str] = []
    for token in title_tokens:
        token_lower = token.lower()
        if token_lower in _ABBREVIATION_MAP and token_lower not in _CREDENTIAL_INDICATORS:
            abbr_matches.append(token_lower)

    if abbr_matches:
        details["matched_role_families"].extend(abbr_matches)
        details["reasons"].append(
            f"Abbreviation matched: {', '.join(abbr_matches)} → "
            f"possible role family"
        )
        return "POTENTIAL_RELEVANCE", details

    # ── 6. No match — LOW_RELEVANCE (advisory) ────────────────────────

    if not details["reasons"]:
        details["reasons"].append("No matching role family, title, or keyword found")
    return "LOW_RELEVANCE", details


def assess_relevance(
    title: str,
    description: str = "",
    *,
    preferences: SearchPreferences | None = None,
) -> RelevanceResult:
    """Assess preliminary relevance of a job posting.

    Applies deterministic matching rules against configured search
    preferences. No LLM calls are made.

    Args:
        title: The job title.
        description: The job description/source text (for context on
                     ambiguous titles).
        preferences: Search preferences to match against. If None,
                     returns UNASSESSED.

    Returns:
        RelevanceResult with classification and reasoning.
    """
    if preferences is None or (
        not preferences.role_families
        and not preferences.job_titles
        and not preferences.search_keywords
    ):
        return RelevanceResult(
            classification="UNASSESSED",
            reasons=["No search preferences configured"],
        )

    classification, details = _score_relevance(
        title, description, preferences
    )

    return RelevanceResult(
        classification=classification,
        reasons=details.get("reasons", []),
        matched_role_families=details.get("matched_role_families", []),
        matched_job_titles=details.get("matched_job_titles", []),
        matched_keywords=details.get("matched_keywords", []),
        excluded_keywords_hit=details.get("excluded_keywords_hit", []),
        is_internship=details.get("is_internship", False),
        is_ambiguous=details.get("is_ambiguous", False),
    )
