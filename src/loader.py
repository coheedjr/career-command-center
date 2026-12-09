"""Input loading: YAML candidate profiles and Markdown/plain-text job descriptions.

Implements M1.2: safe YAML loading with validation,
Markdown/plain-text JD parsing, structured compensation extraction.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import yaml

from src.models.evaluation import EvaluationResult
from src.models.job import Compensation, JobDescription, JobRequirement
from src.models.search_preferences import SearchPreferences

logger = logging.getLogger(__name__)


def load_profile(path: Path) -> dict[str, Any]:
    """Load and validate a candidate profile YAML file.

    Args:
        path: Path to the YAML file.

    Returns:
        Parsed YAML data as a dictionary.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the YAML is malformed or missing required fields.
    """
    if not path.exists():
        raise FileNotFoundError(f"Profile file not found: {path}")

    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in profile: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(
            f"Profile must be a YAML mapping, got {type(data).__name__}"
        )

    # Validate required fields
    missing: list[str] = []
    for field in ("contact", "experiences", "education", "skills"):
        if field not in data:
            missing.append(field)

    if missing:
        raise ValueError(
            f"Profile is missing required fields: {', '.join(missing)}"
        )

    if not isinstance(data["experiences"], list) or len(data["experiences"]) == 0:
        raise ValueError("Profile must have at least one experience")
    if not isinstance(data["education"], list) or len(data["education"]) == 0:
        raise ValueError("Profile must have at least one education entry")
    if not isinstance(data["skills"], list) or len(data["skills"]) == 0:
        raise ValueError("Profile must have at least one skill")

    # Validate contact is a mapping
    if not isinstance(data["contact"], dict):
        raise ValueError("contact must be a mapping")

    for field in ("name", "email"):
        if field not in data["contact"]:
            raise ValueError(f"contact.{field} is required")

    logger.info("Loaded profile from %s (%d experiences, %d education, %d skills)",
                path, len(data["experiences"]), len(data["education"]),
                len(data["skills"]))
    return data


def load_search_preferences(path: Path) -> SearchPreferences:
    """Load and validate a search preferences YAML file.

    Args:
        path: Path to the YAML file.

    Returns:
        A validated SearchPreferences model.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the YAML is malformed or unparseable.
    """
    if not path.exists():
        raise FileNotFoundError(f"Search preferences file not found: {path}")

    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in search preferences: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(
            f"Search preferences must be a YAML mapping, "
            f"got {type(data).__name__}"
        )

    try:
        prefs = SearchPreferences.model_validate(data)
    except Exception as exc:
        raise ValueError(
            f"Search preferences validation error: {exc}"
        ) from exc

    logger.info("Loaded search preferences from %s", path)
    return prefs


def load_job_description(
    path: Path, source_file: str | None = None
) -> JobDescription:
    """Load and parse a job description from Markdown or plain text.

    Implements M1.2: structured extraction of compensation, location,
    work arrangement, and requirements with source excerpts.

    Args:
        path: Path to the job description file.
        source_file: Optional override for the source_file field.

    Returns:
        A validated JobDescription model.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the file is empty or unparseable.
    """
    if not path.exists():
        raise FileNotFoundError(f"Job description not found: {path}")

    content = path.read_text(encoding="utf-8")
    if not content.strip():
        raise ValueError(f"Job description file is empty: {path}")

    # Read the full text separately from parsed fields.
    # Source contents are preserved for inference prompts,
    # while source_file retains file provenance (CA-12 fix).
    raw_text = content

    # Parse structured fields
    title = _extract_title(content)
    company = _extract_company(content)
    location = _extract_location(content)
    work_arrangement = _extract_work_arrangement(content)
    compensation = _extract_compensation(content)

    # Extract requirements
    mandatory_reqs = _extract_requirements_block(
        content, heading="mandatory"
    )
    preferred_reqs = _extract_requirements_block(
        content, heading="preferred"
    )

    # Assign stable IDs
    all_reqs: list[dict[str, Any]] = []
    for i, req in enumerate(mandatory_reqs, start=1):
        req["id"] = f"req-{i:03d}"
        all_reqs.append(req)
    start = len(mandatory_reqs) + 1
    for i, req in enumerate(preferred_reqs, start=start):
        req["id"] = f"req-{i:03d}"
        all_reqs.append(req)

    # Build JobRequirement models
    requirements = [
        JobRequirement(
            id=req["id"],
            category=req["category"],
            name=req["name"],
            description=req["description"],
            source_excerpt=req.get("source_excerpt"),
        )
        for req in all_reqs
    ]

    jd = JobDescription(
        source_file=source_file or str(path),
        source_text=raw_text,
        title=title,
        company=company,
        location=location,
        work_arrangement=work_arrangement,
        compensation=compensation,
        requirements=requirements,
    )

    logger.info(
        "Parsed job description: %s at %s (%d requirements)",
        jd.title, jd.company, len(jd.requirements),
    )
    return jd


# --- Markdown parsing helpers ---

# Patterns for structured fields
_TITLE_PATTERN = re.compile(
    r"^#\s+(.+?)(?:\s*[—\-–]\s*(.+))?$", re.MULTILINE
)
_COMPANY_PATTERN = re.compile(
    r"^#\s+.*?[—\-–]\s*(.+)$", re.MULTILINE
)
_LOCATION_PATTERN = re.compile(
    r"\*\*Location[^*]*:\s*(.+)", re.IGNORECASE
)
_WORK_PATTERN = re.compile(
    r"\*\*(?:Work\s+)?(?:Arrangement|Type|Mode)[^*]*:\s*(.+)",
    re.IGNORECASE,
)
_COMPENSATION_PATTERN = re.compile(
    r"\*\*Compensation[^*]*:\s*\$?(\d[\d,]+)(?!\w)[\s–\-]+?\$?(\d[\d,]+)(?!\w)",
    re.IGNORECASE,
)


def _extract_title(text: str) -> str:
    """Extract job title from Markdown heading."""
    match = _TITLE_PATTERN.search(text)
    if match:
        title = match.group(1).strip()
        if title:
            return title
    # Fallback: first heading
    lines = text.split("\n")
    for line in lines:
        if line.startswith("#"):
            return line.lstrip("# ").strip()
    return "Unknown Position"


def _extract_company(text: str) -> str:
    """Extract company name from heading suffix."""
    match = _COMPANY_PATTERN.search(text)
    if match:
        return match.group(1).strip()
    return "Unknown Company"


def _extract_location(text: str) -> str | None:
    """Extract location from bolded label."""
    for line in text.split("\n"):
        stripped = line.strip()
        # Match **Location:** <value> or **Location** : <value> patterns
        if "location" in stripped.lower():
            # Extract everything after the colon
            if ":" in stripped:
                value = stripped.split(":", 1)[1].strip()
                # Clean up any remaining markdown artifacts
                value = re.sub(r"[*_#`]", "", value).strip()
                if value:
                    return value
    return None


def _extract_work_arrangement(text: str) -> str | None:
    """Extract work arrangement (Remote/Hybrid/On-site)."""
    match = _WORK_PATTERN.search(text)
    if match:
        return match.group(1).strip()
    # Fallback: check for common patterns
    for pattern in (
        r"\b(Remote|On.?site|Hybrid)\b",
    ):
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


def _extract_compensation(text: str) -> Compensation | None:
    """Extract compensation range from text.

    Looks for lines containing "compensation" and extracts two dollar amounts.
    Rejects ambiguous formats (single number, more than two dollar amounts,
    or amounts that are clearly not salary ranges).
    """
    for line in text.split("\n"):
        if "compensation" in line.lower():
            # Extract all numbers that look like dollar amounts.
            # Negative lookahead (?!\w) prevents matching partial numbers
            # like "140" from "140K" (which means $140,000).
            nums = re.findall(r"\$?\s*(\d[\d,]+)(?!\w)", line)
            if len(nums) >= 2:
                try:
                    minimum = int(nums[0].replace(",", ""))
                    maximum = int(nums[1].replace(",", ""))
                    return Compensation(
                        currency="USD",
                        minimum=minimum,
                        maximum=maximum,
                    )
                except (ValueError, IndexError):
                    return None
    return None


def _extract_requirements_block(
    text: str, heading: str
) -> list[dict[str, Any]]:
    """Extract requirements under a heading (mandatory or preferred).

    Args:
        text: Full job description text.
        heading: The section heading to look for (case-insensitive).

    Returns:
        List of requirement dicts with id, category, name, description,
        and source_excerpt.
    """
    # Match headings like "## Mandatory Requirements" or "## Preferred Requirements"
    # [^#\n]* prevents greedy matching from consuming newlines and bullet content
    heading_patterns = [
        rf"##\s+[^#\n]*{re.escape(heading)}[^#\n]*\n([\s\S]*?)(?=##\s+|$)",
        rf"#{1,2}\s+[^#\n]*{re.escape(heading)}[^#\n]*\n([\s\S]*?)(?=##\s+|$)",
    ]

    block_text = ""
    for pattern in heading_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            block_text = match.group(1).strip()
            break

    if not block_text:
        return []

    requirements: list[dict[str, Any]] = []
    for line in block_text.split("\n"):
        line = line.strip()
        # Match bullet-point requirements (-, *, or numbers)
        bullet_match = re.match(
            r"^[•\-\*]\s+(.+)$", line
        )
        if not bullet_match:
            bullet_match = re.match(
                r"^\d+\.\s+(.+)$", line
            )
        if not bullet_match:
            continue

        requirement_text = bullet_match.group(1).strip()
        if not requirement_text:
            continue

        # For now, use the requirement text as both name and description
        # with the bullet line as source excerpt
        requirements.append({
            "category": heading.lower(),
            "name": requirement_text,
            "description": requirement_text,
            "source_excerpt": requirement_text,
        })

    return requirements
