"""Description completeness assessment (Milestone 2.2).

Determines whether a job description contains sufficient responsibilities
and qualification information to perform meaningful evaluation.

Key rules (corrections applied):
- Does not require compensation, location, work arrangement info.
- Does not require explicit section headings.
- Does not require an arbitrary number of bullet points.
- Narrative descriptions with sufficient content can be COMPLETE.
- Single-line flattened full descriptions are supported.
- Benefits-only or company-summary descriptions remain incomplete.
- Generic boilerplate does NOT make a description COMPLETE.
- Character count alone does NOT determine completeness.
- Jobs without sufficient info are preserved and marked NEEDS_ENRICHMENT.
- Incomplete descriptions are NOT classified as EXCLUDE.
- No fabrication of qualification gaps.
"""

from __future__ import annotations

import re
from typing import Any

from src.models.screening import CompletenessResult


# ── Completeness Assessment ──────────────────────────────────────────

def assess_completeness(
    source_text: str,
    *,
    title: str = "",
    requirements: list[dict] | None = None,
) -> CompletenessResult:
    """Assess whether the description has sufficient information for evaluation.

    Evaluates completeness based on:
    - Presence of qualification/responsibility content
    - Structure (bulleted list vs narrative vs flattened text)
    - Overall text substance
    - Rejection of generic boilerplate / benefits-only content

    Compensation, location, and work arrangement are NOT required
    for a description to be COMPLETE.

    Args:
        source_text: The raw job description text.
        title: Job title (for context).
        requirements: Pre-parsed requirements (if available from loader).

    Returns:
        CompletenessResult with status and diagnostic info.
    """
    if not source_text or not source_text.strip():
        return CompletenessResult(
            status="MISSING",
            notes="Source text is empty or contains only whitespace",
            enrichment_required=True,
        )

    text = source_text.strip()
    char_count = len(text)

    # Parse basic fields
    has_comp = bool(_has_compensation(text))
    has_loc = bool(_has_location(text))
    has_arr = bool(_has_work_arrangement(text))

    # Parse requirements section (from pre-parsed or from text structure)
    if requirements:
        req_count = len(requirements)
        has_req_section = req_count > 0
        req_blocks = requirements  # Use pre-parsed requirements for substantive check
    else:
        req_blocks = _extract_requirements_from_text(text)
        req_count = len(req_blocks)
        has_req_section = len(req_blocks) > 0

    # ── Classification ───────────────────────────────────────────────

    if char_count < 100:
        return CompletenessResult(
            status="MISSING",
            character_count=char_count,
            has_compensation=has_comp,
            has_location=has_loc,
            has_work_arrangement=has_arr,
            requirement_count=req_count,
            notes="Source text is too short to evaluate qualifications",
            enrichment_required=True,
        )

    # Check for generic boilerplate / benefits-only content
    is_just_boilerplate = _is_just_boilerplate(text)
    if is_just_boilerplate:
        return CompletenessResult(
            status="SUMMARY_ONLY",
            character_count=char_count,
            has_requirements_section=False,
            has_compensation=has_comp,
            has_location=has_loc,
            has_work_arrangement=has_arr,
            requirement_count=req_count,
            notes="Description contains only generic boilerplate or benefits",
            enrichment_required=True,
        )

    # Check if it's purely a summary (company/role paragraph, no requirements)
    if not has_req_section and not _has_sufficient_narrative_content(text):
        return CompletenessResult(
            status="SUMMARY_ONLY",
            character_count=char_count,
            has_requirements_section=False,
            has_compensation=has_comp,
            has_location=has_loc,
            has_work_arrangement=has_arr,
            requirement_count=req_count,
            notes="Description contains a summary but no qualification details",
            enrichment_required=True,
        )

    # If no requirements section but has sufficient narrative content
    if not has_req_section:
        if _has_sufficient_narrative_content(text):
            return CompletenessResult(
                status="COMPLETE",
                character_count=char_count,
                has_requirements_section=False,
                has_sufficient_qualification_info=True,
                has_compensation=has_comp,
                has_location=has_loc,
                has_work_arrangement=has_arr,
                requirement_count=req_count,
                notes=(
                    "Narrative description contains sufficient qualification "
                    "and responsibility information"
                ),
            )
        else:
            return CompletenessResult(
                status="SUMMARY_ONLY",
                character_count=char_count,
                has_requirements_section=False,
                has_compensation=has_comp,
                has_location=has_loc,
                has_work_arrangement=has_arr,
                requirement_count=req_count,
                notes="Description has content but lacks qualification details",
                enrichment_required=True,
            )

    # Has a requirements section
    if req_count >= 1:
        # Verify requirements are substantive (not just generic bullets).
        # req_blocks may be strings (from text extraction) or dicts
        # (from pre-parsed requirements with name/description keys).
        def _req_text(item: Any) -> str:
            if isinstance(item, dict):
                return item.get("name", item.get("description", ""))
            return item

        substantive_count = sum(
            1 for r in req_blocks
            if len(_req_text(r)) > 15 and not _is_generic_bullet(_req_text(r))
        )
        if substantive_count >= 1:
            return CompletenessResult(
                status="COMPLETE",
                character_count=char_count,
                has_requirements_section=True,
                has_sufficient_qualification_info=True,
                has_compensation=has_comp,
                has_location=has_loc,
                has_work_arrangement=has_arr,
                requirement_count=req_count,
                notes=(
                    f"Description has {req_count} requirement(s). "
                    "Sufficient for evaluation."
                ),
            )
        else:
            # Has bullets but none are substantive — treat as narrative
            if _has_sufficient_narrative_content(text):
                return CompletenessResult(
                    status="COMPLETE",
                    character_count=char_count,
                    has_requirements_section=True,
                    has_sufficient_qualification_info=True,
                    has_compensation=has_comp,
                    has_location=has_loc,
                    has_work_arrangement=has_arr,
                    requirement_count=req_count,
                    notes=(
                        "Description contains narrative qualification content"
                    ),
                )
            return CompletenessResult(
                status="PARTIAL",
                character_count=char_count,
                has_requirements_section=True,
                requirement_count=req_count,
                has_compensation=has_comp,
                has_location=has_loc,
                has_work_arrangement=has_arr,
                notes="Requirements section exists but contains only generic bullets",
                enrichment_required=True,
            )

    # Shouldn't reach here, but be safe
    return CompletenessResult(
        status="PARTIAL",
        character_count=char_count,
        has_requirements_section=True,
        requirement_count=req_count,
        has_compensation=has_comp,
        has_location=has_loc,
        has_work_arrangement=has_arr,
        notes="Requirements section exists but contains no parseable requirements",
        enrichment_required=True,
    )


def _is_just_boilerplate(text: str) -> bool:
    """Check if the text is just generic boilerplate / benefits / legal.

    Benefits-only, company summaries, and legal eligibility language
    do NOT constitute sufficient description content.

    Returns True if the text is predominantly boilerplate.
    """
    text_lower = text.lower()

    # Boilerplate indicators
    boilerplate_patterns = [
        # Benefits patterns
        r"\b(?:health\s+(?:insurance|care)|dental|vision|401\w*\s*(?:retirement|plan)|"
        r"paid\s+time\s+off|pto\b|parental\s+leave|flexible|unlimited\s+pto|"
        r"wellness\s+(?:program|benefits?)|stock\s+options|equity|"
        r"life\s+insurance|disability|retirement\s+plan)",
        # Legal / eligibility patterns
        r"\b(?:equal\s+opportunity\s+employer|affirmative\s+action|"
        r"all\s+qualified\s+applicants|background\s+check|"
        r"drug\s+(?:testing|screen)|work\s+(?:authorized|eligibility)|"
        r"visa\s+sponsorship\s+available)",
        # Generic company boilerplate
        r"\b(?:we are\s+(?:an?\s+)?(?:a\s+)?(?:leading|world|class|premier)["
        r"\s]*company|at\s+our\s+company|our\s+mission\b|"
        r"join\s+our\s+(?:growing|amazing|dynamic|talented?)\s+(?:team|family|"
        r"organization)|passionate\s+about|innovative\s+culture)",
    ]

    # Substantive keywords — if these appear frequently, text is not boilerplate
    substantive_keywords = [
        r"\b(?:responsibilities?|requirements?|qualifications?|skills?|"
        r"experience|knowledge|expertise|proficiency|competencies?|"
        r"certif(ication|ied)|degree|bachelor[''s]|master[''s]|"
        r"must\s+have|required|preferred|desired|minimum\s+"
        r"(?:\d+\s+years?|\d+\+?))\b",
    ]

    # Split by newlines and also by sentences for line-level analysis
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    # Also split long lines by sentences for better granularity
    sentences = []
    for line in lines:
        if len(line) > 80:
            # Split by sentence boundaries for long lines
            sentences.extend(re.split(r'\.\s+', line))
        else:
            sentences.append(line)
    sentences = [s.strip() for s in sentences if s.strip()]

    non_boilerplate_lines = 0
    substantive_count = 0

    for line in sentences:
        line_lower = line.lower()
        is_boilerplate = False
        for pattern in boilerplate_patterns:
            if re.search(pattern, line_lower):
                is_boilerplate = True
                break

        # Check for substantive keywords
        line_substantive = 0
        for kw in substantive_keywords:
            matches = re.findall(kw, line_lower)
            line_substantive += len(matches)

        substantive_count += line_substantive

        # A line counts as non-boilerplate if it has substantive content
        if line_substantive > 0:
            non_boilerplate_lines += 1

    # If text has multiple substantive keyword occurrences or
    # multiple substantive sentences, it's not just boilerplate
    if substantive_count >= 3:
        return False
    if non_boilerplate_lines >= 2:
        return False

    return True


def _is_generic_bullet(text: str) -> bool:
    """Check if a requirement bullet is generic boilerplate."""
    lower = text.lower()
    generic_patterns = [
        r"\b(?:benefits|perks|culture|mission|diverse|inclusive|"
        r"equal\s+opportunity)\b",
        r"\b(?:strong\s+communication|team\s+player|self\s+starter|"
        r"detail\s+oriented|proactive|flexible)\b",
    ]
    return any(re.search(p, lower) for p in generic_patterns)


def _has_compensation(text: str) -> bool:
    """Check if compensation is mentioned in the text."""
    return bool(re.search(
        r"(?:compensation|salary|pay|rate|comp)\s*[:\-]?\s*\$?\d",
        text,
        re.IGNORECASE,
    ))


def _has_location(text: str) -> bool:
    """Check if location is mentioned in the text."""
    for line in text.split("\n"):
        stripped = line.strip()
        if "location" in stripped.lower():
            if ":" in stripped:
                return True
    return bool(re.search(r"\b(remote|onsite|on.?site|hybrid)\b", text, re.IGNORECASE))


def _has_work_arrangement(text: str) -> bool:
    """Check if work arrangement is mentioned."""
    return bool(_has_location(text))  # Same keywords


def _extract_requirements_from_text(text: str) -> list[str]:
    """Extract requirement lines from the text structure.

    Looks for:
    - Bulleted lists (-, *, •)
    - Numbered lists (1., 2., etc.)
    - Lines under requirements-related headings
    - Standard requirement headings even without bullets
    """
    requirements: list[str] = []

    # Match bullet-point requirements
    bullet_pattern = re.compile(r"^[•\-\*]\s+(.+)$", re.MULTILINE)
    numbered_pattern = re.compile(r"^\d+\.\s+(.+)$", re.MULTILINE)

    for match in bullet_pattern.finditer(text):
        line = match.group(1).strip()
        if line and len(line) > 5:  # Skip trivial bullets
            requirements.append(line)

    for match in numbered_pattern.finditer(text):
        line = match.group(1).strip()
        if line and len(line) > 5:
            requirements.append(line)

    # Also look for lines under requirement-related headings
    # that are substantive (not just heading text)
    req_heading_pattern = re.compile(
        r"^(?:#{0,2}|[*\-]+)\s*(?:requirements?|qualifications?|"
        r"responsibilities?|skills?|experience|minimum|"
        r"preferred|desirable|must\s+have|what\s+you[''']ll\s+bring|"
        r"what\s+we[''']re\s+looking\s+for|about\s+you|"
        r"the\s+ideal\s+candidate)\s*(?:[:\-]?)?\s*$",
        re.MULTILINE | re.IGNORECASE,
    )

    # Find all heading lines and extract following content
    last_req_heading_end = 0
    for match in req_heading_pattern.finditer(text):
        # Everything between this heading and the next heading
        # is a potential requirement block
        heading_end = match.end()
        # Find the next heading
        next_heading = re.search(
            r"^(?:#{1,2}\s|.+\s*(?:$|\n))",
            text[heading_end:],
            re.MULTILINE | re.IGNORECASE,
        )
        block_end = heading_end + next_heading.start() if next_heading else len(text)
        block = text[heading_end:block_end].strip()

        # Extract lines from this block
        for line in block.split("\n"):
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("*"):
                continue
            # Skip lines that are just bullet markers
            if re.match(r"^[•\-\*]\s*$", line):
                continue
            # Skip empty or very short lines
            if len(line) <= 5:
                continue
            # Skip if it looks like a heading itself
            if re.match(r"^(?:#{1,2}\s|.+\s*(?:$|\n))", line):
                continue
            requirements.append(line)
            last_req_heading_end = block_end

    # Also extract from continuous narrative: sentences with qualification
    # keywords that look like requirements
    if not requirements:
        narrative_reqs = _extract_narrative_requirements(text)
        requirements.extend(narrative_reqs)

    return requirements


def _extract_narrative_requirements(text: str) -> list[str]:
    """Extract requirement-like sentences from narrative text.

    Looks for sentences containing qualification keywords that
    represent actual requirements rather than general descriptions.
    """
    requirements: list[str] = []

    # Patterns that indicate a requirement
    req_indicators = [
        r"\b(?:must\s+have|required|prefer[red]|should\s+have|"
        r"minimum\s+(?:\d+\s+years?|\d+\+?))\b",
        r"\b(?:experience\s+in|experience\s+with|background\s+in|"
        r"knowledge\s+of|proficiency\s+in)\b",
        r"\b(?:bachelor[''s]|master[''s]|degree|certification)\b",
    ]

    sentences = re.split(r"(?<=[.!?])\s+", text)

    for sentence in sentences:
        sentence = sentence.strip()
        if len(sentence) <= 15:
            continue

        is_req = False
        for indicator in req_indicators:
            if re.search(indicator, sentence, re.IGNORECASE):
                is_req = True
                break

        if is_req:
            # Avoid duplicates and generic statements
            lower = sentence.lower()
            if not any(
                word in lower
                for word in ["benefit", "perk", "culture", "mission",
                             "diverse", "equal opportunity"]
            ):
                requirements.append(sentence)

    return requirements[:20]  # Cap to avoid noise


def _has_sufficient_narrative_content(text: str) -> bool:
    """Check if narrative text contains sufficient qualification info.

    A narrative description (without explicit requirement sections) may
    still contain sufficient information if it has substantive paragraphs
    describing responsibilities and qualifications.

    Supports:
    - Structured descriptions (paragraphs with line breaks).
    - Single-line flattened full descriptions (many sentences in one line).
    - Narrative qualifications with appropriate indicators.
    """
    # Check for qualification/responsibility indicators
    qualification_indicators = [
        r"\b(?:responsibilities?|requirements?|qualifications?|skills?|"
        r"experience|knowledge|expertise|proficiency|competencies?)\b",
        r"\b(?:must\s+have|required|preferred|desired|should\s+have)\b",
        r"\b(?:minimum\s+(?:\d+\s+years?|\d+\+?|3\s+years?)|"
        r"at\s+least)\b",
        r"\b(?:bachelor[''s]|master[''s]|degree|certification)\b",
    ]

    indicator_matches = 0
    for indicator in qualification_indicators:
        if re.search(indicator, text, re.IGNORECASE):
            indicator_matches += 1

    # Need at least one strong indicator
    if indicator_matches < 1:
        return False

    # If 2+ indicators, check content length
    if indicator_matches >= 2:
        # Count meaningful sentences/clauses
        sentences = re.split(r"[.\n]", text)
        meaningful = [s.strip() for s in sentences if len(s.strip()) > 20]
        return len(meaningful) >= 2

    # Single indicator — need more content to validate
    char_count = len(text)
    if char_count < 200:
        return False

    # Check for substantive content (not just a few generic words)
    sentences = re.split(r"[.\n]", text)
    meaningful = [s.strip() for s in sentences if len(s.strip()) > 20]
    return len(meaningful) >= 3
