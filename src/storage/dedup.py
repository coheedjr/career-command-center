"""Deterministic deduplication for job records.

Implements conservative deduplication rules:

  - Same source + external posting ID → duplicate
  - Same verified employer requisition ID within same employer → duplicate
  - Same normalized employer application URL → duplicate (non-generic only)
  - Identical posting content + matching employer, title, location → duplicate

High-confidence signals only. Titles, employers, or locations alone
never trigger a merge. Distinct requisition IDs are preserved unless
stronger evidence is found.

Generic career-page URLs are NEVER treated as unique job identifiers.
They do not participate in duplicate matching or canonical ID generation.

When strong identity signals conflict (e.g., different verified
requisition IDs), we preserve existing records and do NOT silently
merge based on weaker signals like URLs or content alone.

Prefer retaining a possible duplicate over losing a legitimate opportunity.
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from src.storage.database import StorageEngine

logger = logging.getLogger(__name__)


def _normalize_url(url: str | None) -> str | None:
    """Normalize a URL conservatively.

    - Lowercases scheme and host only.
    - Preserves meaningful path segments including requisition/posting IDs.
    - Preserves query parameters (except known tracking params).
    - Preserves URL fragments (may contain posting identifiers).
    - Strips common tracking parameters.
    """
    if not url:
        return None
    url = url.strip()
    if not url:
        return None
    try:
        # Lowercase scheme and host only
        if "://" in url:
            scheme, rest = url.split("://", 1)
            if "/" in rest:
                host, path = rest.split("/", 1)
                url = f"{scheme.lower()}://{host.lower()}/{path}"
            else:
                url = f"{scheme.lower()}://{host.lower()}"
        # Strip common tracking parameters from query string
        # Preserve fragments and meaningful query params
        if "?" in url:
            base, query = url.split("?", 1)
            # Split off fragment
            fragment = ""
            if "#" in query:
                query, fragment = query.split("#", 1)
            params = [
                p for p in query.split("&")
                if not any(p.startswith(t) for t in (
                    "utm_", "fbclid", "gclid", "referrer",
                    "mc_", "hsa_", "_hsenc", "_hsmi",
                ))
            ]
            normalized_query = "&".join(sorted(params))
            result = base
            if normalized_query:
                result += f"?{normalized_query}"
            if fragment:
                result += f"#{fragment}"
            url = result
    except ValueError:
        pass
    return url


def _normalize_content(text: str) -> str:
    """Normalize posting content for comparison.

    - Lowercases.
    - Collapses whitespace.
    - Strips leading/trailing whitespace.
    """
    if not text:
        return ""
    return re.sub(r"\s+", " ", text.strip().lower())


def _content_hash(text: str) -> str:
    """Create a content fingerprint for deduplication."""
    return hashlib.sha256(_normalize_content(text).encode("utf-8")).hexdigest()


def is_generic_careers_url(url: str | None) -> bool:
    """Check if a URL is a generic career-page URL.

    Generic career-page URLs should NEVER be used as unique job identifiers
    because they point to a listing of many jobs, not a specific opening.

    Generic career-page URLs do NOT participate in duplicate matching
    or canonical ID generation.
    """
    if not url:
        return False
    url_lower = url.lower()
    patterns = [
        # Top-level generic pages
        r"/careers/?$",
        r"/careers/\??$",
        r"/careers/?\?",
        r"/jobs/?$",
        r"/jobs/\??$",
        r"/jobs/?\?",
        # Company-level generic pages
        r"/company/careers",
        r"/company/jobs",
        # Brand pages
        r"/career-page/?$",
        r"/talent/?$",
        r"/working-at-",
        r"/join-us/?$",
        r"/work-at-",
        r"/life-at-",
        # Common ATS generic patterns
        r"/careers\.",
        r"/jobs\.",
    ]
    for pattern in patterns:
        if re.search(pattern, url_lower):
            return True
    return False


def check_duplicate(
    engine: StorageEngine,
    *,
    source_id: str | None = None,
    external_posting_id: str | None = None,
    employer_requisition_id: str | None = None,
    employer: str | None = None,
    title: str | None = None,
    location: str | None = None,
    original_posting_text: str = "",
    employer_application_url: str | None = None,
) -> str | None:
    """Check if a job already exists in the database.

    Uses conservative, deterministic signals to identify duplicates.
    Returns the existing canonical_id if a duplicate is found, None otherwise.

    Priority of signals (highest confidence first):
    1. Same source + external posting ID
    2. Same verified employer requisition ID within same employer
    3. Same normalized non-generic employer application URL
    4. Identical posting content + matching employer, title, AND location

    Defects corrected:
    - Generic URLs never participate in matching (Fix 3.1).
    - Content fingerprint requires matching employer, title AND location
      (Fix 3.2).
    - Conflicting verified requisition IDs block weaker-signal merging
      (Fix 3.3).
    - Identical descriptions at different employers or locations stay
      distinct (Fix 3.5).
    - URL normalization preserves meaningful identifiers including
      query params and fragments (Fix 3.6).
    """
    # Signal 1: Same source + external posting ID
    if source_id and external_posting_id:
        existing = engine.get_job_by_source(
            source_id=source_id,
            external_posting_id=external_posting_id,
        )
        if existing:
            logger.debug(
                "Duplicate (source+external): job %s matches source=%s, "
                "external_id=%s",
                existing["canonical_id"], source_id, external_posting_id,
            )
            return existing["canonical_id"]

    # Signal 2: Same verified employer requisition ID within same employer
    if employer_requisition_id and employer:
        existing = engine.get_job_by_requisition(
            employer=employer,
            requisition_id=employer_requisition_id,
        )
        if existing:
            logger.debug(
                "Duplicate (requisition): job %s matches employer=%s, "
                "req_id=%s",
                existing["canonical_id"], employer, employer_requisition_id,
            )
            return existing["canonical_id"]

        # Fix 3.3: If we have a confirmed verified requisition ID for the
        # incoming job, do NOT merge on weaker signals (URL, content) when
        # a different verified requisition already exists at the same
        # employer. This prevents accidental merging of distinct openings.
        all_at_employer = engine.list_jobs(employer=employer)
        conflicting_req_found = False
        for job in all_at_employer:
            if job.get("employer_requisition_id") and job["employer_requisition_id"] != employer_requisition_id:
                conflicting_req_found = True
                break

        if conflicting_req_found:
            logger.debug(
                "Skipping weaker signals due to conflicting verified "
                "requisition ID %s at employer %s",
                employer_requisition_id, employer,
            )
            return None  # Do not merge on weaker signals

    # Signal 3: Same normalized non-generic employer application URL
    if employer_application_url:
        # Fix 3.1: Generic career-page URLs must NOT participate in
        # duplicate matching
        if is_generic_careers_url(employer_application_url):
            logger.debug(
                "Skipping generic URL %s for duplicate matching",
                employer_application_url,
            )
        else:
            normalized = _normalize_url(employer_application_url)
            if normalized:
                existing = engine.get_job_by_application_url(
                    employer_application_url=normalized,
                )
                if existing:
                    logger.debug(
                        "Duplicate (app URL): job %s matches URL=%s",
                        existing["canonical_id"], normalized,
                    )
                    return existing["canonical_id"]

    # Signal 4: Identical posting content + matching employer, title, AND location
    if original_posting_text and employer and title:
        content_fp = _content_hash(original_posting_text)
        existing = engine.get_job_by_content_fingerprint(
            content_fingerprint=content_fp,
            employer=employer,
            title=title,
            location=location,
        )
        if existing:
            logger.debug(
                "Duplicate (content): job %s matches content fingerprint",
                existing["canonical_id"],
            )
            return existing["canonical_id"]

    return None


def determine_dedup_key(
    *,
    source_id: str | None = None,
    external_posting_id: str | None = None,
    employer_requisition_id: str | None = None,
    employer: str | None = None,
    title: str | None = None,
    location: str | None = None,
    original_posting_text: str = "",
    employer_application_url: str | None = None,
) -> tuple[str, str, list[str]]:
    """Generate a canonical job ID and list of signals used.

    Returns:
        Tuple of (canonical_id, employer_for_id, signals_used).

    The canonical_id is derived from the strongest available identity
    signal.  Weak or ambiguous signals do NOT generate canonical IDs
    that silently overwrite distinct jobs.

    Defects corrected:
    - Generic career-page URLs are excluded from canonical ID generation
      (Fix 3.1, 3.4).
    - Fallback to employer+title+location only when no stronger signal
      exists (Fix 3.4).
    """
    signals: list[str] = []

    # Priority signals for canonical ID derivation
    if source_id and external_posting_id:
        key_str = f"{source_id}|{external_posting_id}"
        signals.append("source+external_id")
    elif employer_requisition_id and employer:
        key_str = f"{employer}|{employer_requisition_id}"
        signals.append("employer+requisition_id")
    elif employer_application_url:
        # Only use URL as identity signal if it's NOT generic
        if is_generic_careers_url(employer_application_url):
            # Generic URL — fall through to weaker signal
            logger.debug(
                "Generic URL %s excluded from canonical ID generation",
                employer_application_url,
            )
        else:
            normalized = _normalize_url(employer_application_url)
            if normalized:
                key_str = f"url|{normalized}"
                signals.append("employer_application_url")
            else:
                key_str = _fallback_key(employer, title, location)
                signals.append("employer+title+location")
    elif original_posting_text:
        key_str = f"content|{_content_hash(original_posting_text)}"
        signals.append("content_fingerprint")
    else:
        # Fallback: hash of normalized employer+title+location
        key_str = _fallback_key(employer, title, location)
        signals.append("employer+title+location")

    # Build the canonical ID
    canonical_id = hashlib.sha256(key_str.encode("utf-8")).hexdigest()[:16]

    return canonical_id, employer or "", signals


def _fallback_key(
    employer: str | None,
    title: str | None,
    location: str | None,
) -> str:
    """Generate a conservative fallback key from employer, title, location."""
    if employer and title:
        return (
            f"{employer.strip().lower()}|{title.strip().lower()}|{location or ''}"
        )
    return "fallback"


def classify_url(
    url: str | None,
) -> tuple[bool, str | None]:
    """Classify a URL as generic or meaningful.

    Returns:
        Tuple of (is_generic, normalized_url).

    If the URL is generic, normalized_url will be None.
    If the URL is meaningful, is_generic will be False.
    """
    if url is None:
        return True, None
    if is_generic_careers_url(url):
        return True, None
    normalized = _normalize_url(url)
    return False, normalized
