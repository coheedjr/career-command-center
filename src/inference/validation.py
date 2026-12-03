"""Validation for inference responses.

Implements:
- CA-14: evidence quality validation for qualification assessments
- WP-A: structural validation improvements
  - Normalize optional profile. prefixes in generic evidence references
  - Generic section references are now handled by the evidence policy layer
    (not structural validation errors) — they pass validation and are
    demoted to UNKNOWN during evidence policy evaluation
  - Require sources to be present and validated as a list of nonempty strings
  - Reject unexpected requirement IDs
  - Verify assessment categories against authoritative Stage 1 requirements
  - Handle malformed source types without AttributeError
"""

from __future__ import annotations

import re
from typing import Any


class ValidationErrors(Exception):
    """Raised when one or more validation checks fail."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__(
            "Validation failed:\n"
            + "\n".join(f"  - {e}" for e in errors)
        )


# Generic section references that cannot support definitive classifications.
# These reference whole sections rather than specific evidence items.
# (CA-14 / WP-A: normalized to canonical bare names without profile. prefix)
_GENERIC_SECTION_NAMES: frozenset[str] = frozenset((
    "skills",
    "experiences",
    "experience",
    "certifications",
    "education",
    "achievements",
    "confirmed_gaps",
    "preferences",
))


def _normalize_source(source: str) -> str:
    """Normalize a source reference for comparison.

    Strips optional 'profile.' prefix and lowercases for consistent
    matching against the generic-section whitelist.

    Args:
        source: Raw source reference string from an assessment.

    Returns:
        Normalized reference string.
    """
    normalized = source.strip().lower()
    # Strip optional profile. prefix
    if normalized.startswith("profile."):
        normalized = normalized[len("profile.") :]
    return normalized


def _is_generic_section_reference(source: str) -> bool:
    """Check if a source reference is a generic section path.

    Generic section references reference entire sections rather than
    specific evidence items (e.g., "profile.skills" vs
    "profile.skills[2].name"). These cannot support definitive
    classifications.

    Args:
        source: The evidence source reference string.

    Returns:
        True if the source is a generic section reference.
    """
    normalized = _normalize_source(source)
    return normalized in _GENERIC_SECTION_NAMES


def _validate_sources(
    sources: Any,
    assessment_index: int,
    status: str,
    errors: list[str],
) -> None:
    """Validate evidence sources for an assessment.

    MET and NOT_MET require sources to be a non-empty list of strings.
    UNKNOWN may have empty sources.

    Args:
        sources: The sources value to validate.
        assessment_index: Index of the assessment (for error messages).
        status: The assessment status (MET, NOT_MET, UNKNOWN).
        errors: Accumulated error list.
    """
    # WP-A: sources must be a list if present (never skip due to wrong type)
    if not isinstance(sources, list):
        errors.append(
            f"assessment[{assessment_index}].sources must be a list, "
            f"got {type(sources).__name__}"
        )
        return

    if status in ("MET", "NOT_MET") and len(sources) == 0:
        errors.append(
            f"assessment[{assessment_index}] status={status} requires "
            f"at least one evidence source"
        )
        return

    # Validate each source element is a non-empty string
    for j, source in enumerate(sources):
        if not isinstance(source, str):
            errors.append(
                f"assessment[{assessment_index}].sources[{j}] must be "
                f"a string, got {type(source).__name__}"
            )
            continue
        if not source.strip():
            errors.append(
                f"assessment[{assessment_index}].sources[{j}] must not "
                f"be empty"
            )
            continue
        # Generic section references are no longer structural errors.
        # They are handled by the evidence policy layer which demotes
        # unsupported definitive classifications to UNKNOWN.


def validate_stage1_response(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Stage 1 extraction response.

    Args:
        data: Raw JSON response from Stage 1 inference.

    Returns:
        Validated requirements list.

    Raises:
        ValidationErrors: If validation fails.
    """
    errors: list[str] = []

    # Required top-level fields
    if not isinstance(data, dict):
        raise ValidationErrors(["Stage 1 response must be a JSON object"])

    for field in ("title", "company", "requirements"):
        if field not in data:
            errors.append(f"Missing required field: {field}")

    if errors:
        raise ValidationErrors(errors)

    # Validate title and company are non-empty strings
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        errors.append("title must be a non-empty string")
    if not isinstance(data.get("company"), str) or not data["company"].strip():
        errors.append("company must be a non-empty string")

    # Validate requirements list
    requirements = data.get("requirements", [])
    if not isinstance(requirements, list):
        errors.append("requirements must be a list")
    else:
        for i, req in enumerate(requirements):
            if not isinstance(req, dict):
                errors.append(f"requirement[{i}] must be an object")
                continue
            for field in ("id", "category", "name", "description"):
                if field not in req:
                    errors.append(
                        f"requirement[{i}] missing field: {field}"
                    )
                elif not isinstance(req[field], str):
                    errors.append(
                        f"requirement[{i}].{field} must be a string"
                    )
                elif not req[field].strip():
                    errors.append(
                        f"requirement[{i}].{field} must not be empty"
                    )

            # Validate category
            if "category" in req:
                if req["category"] not in ("mandatory", "preferred"):
                    errors.append(
                        f"requirement[{i}].category must be "
                        f"'mandatory' or 'preferred'"
                    )

            # Validate id format (req-NNN)
            if "id" in req:
                req_id = req["id"]
                if not req_id.startswith("req-"):
                    errors.append(
                        f"requirement[{i}].id must start with 'req-': "
                        f"got '{req_id}'"
                    )

    if errors:
        raise ValidationErrors(errors)

    return requirements


def validate_stage2_response(
    data: dict[str, Any],
    required_requirement_ids: list[str],
    *,
    required_categories: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Validate Stage 2 matching response.

    Args:
        data: Raw JSON response from Stage 2 inference.
        required_requirement_ids: List of requirement IDs that must each have
            exactly one assessment.
        required_categories: Optional mapping of requirement_id -> category
            from Stage 1. Used to verify assessment categories match.

    Returns:
        Validated assessments list.

    Raises:
        ValidationErrors: If validation fails.
    """
    errors: list[str] = []

    if not isinstance(data, dict):
        raise ValidationErrors(["Stage 2 response must be a JSON object"])

    assessments = data.get("assessments", [])
    if not isinstance(assessments, list):
        raise ValidationErrors(["assessments must be a list"])

    # Track requirement IDs and assessment IDs for uniqueness and coverage
    seen_requirement_ids: set[str] = set()
    seen_assessment_ids: set[str] = set()

    for i, assess in enumerate(assessments):
        if not isinstance(assess, dict):
            errors.append(f"assessment[{i}] must be an object")
            continue

        # Required fields
        for field in (
            "id", "requirement_id", "name", "category", "status", "rationale"
        ):
            if field not in assess:
                errors.append(f"assessment[{i}] missing field: {field}")
            elif not isinstance(assess[field], str):
                errors.append(
                    f"assessment[{i}].{field} must be a string"
                )
            elif not assess[field].strip():
                errors.append(
                    f"assessment[{i}].{field} must not be empty"
                )

        # Validate status enum
        if "status" in assess:
            if assess["status"] not in ("MET", "NOT_MET", "UNKNOWN"):
                errors.append(
                    f"assessment[{i}].status must be MET/NOT_MET/UNKNOWN"
                )

        # Validate sources structure (WP-A: always validate even if wrong type)
        if "sources" in assess:
            status = assess.get("status", "UNKNOWN")
            _validate_sources(
                assess["sources"], i, status, errors
            )
        else:
            # sources is optional for UNKNOWN, required for MET/NOT_MET
            status = assess.get("status", "")
            if status in ("MET", "NOT_MET"):
                errors.append(
                    f"assessment[{i}] status={status} requires "
                    f"'sources' field"
                )

        # WP-A: Verify assessment category matches authoritative Stage 1
        if required_categories is not None:
            req_id = assess.get("requirement_id", "")
            if (
                req_id in required_categories
                and "category" in assess
                and isinstance(assess["category"], str)
            ):
                authoritative = required_categories[req_id]
                if assess["category"] != authoritative:
                    errors.append(
                        f"assessment[{i}] requirement_id={req_id} "
                        f"category '{assess['category']}' does not match "
                        f"authoritative Stage 1 category '{authoritative}'"
                    )

        # Track IDs for uniqueness and coverage
        if "id" in assess and isinstance(assess["id"], str):
            if assess["id"] in seen_assessment_ids:
                errors.append(
                    f"assessment[{i}] has duplicate id: {assess['id']}"
                )
            seen_assessment_ids.add(assess["id"])

        if "requirement_id" in assess and isinstance(
            assess["requirement_id"], str
        ):
            req_id = assess["requirement_id"]
            if req_id in seen_requirement_ids:
                errors.append(
                    f"assessment[{i}] duplicates requirement_id: {req_id}"
                )
            seen_requirement_ids.add(req_id)

    # WP-A: Check all required requirement IDs are covered
    for req_id in required_requirement_ids:
        if req_id not in seen_requirement_ids:
            errors.append(
                f"Missing assessment for requirement: {req_id}"
            )

    # WP-A: Reject unexpected requirement IDs
    unknown_ids = seen_requirement_ids - set(required_requirement_ids)
    for unexpected_id in sorted(unknown_ids):
        errors.append(
            f"Unexpected requirement_id in assessment: {unexpected_id}"
        )

    if errors:
        raise ValidationErrors(errors)

    return assessments
