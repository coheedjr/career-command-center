"""Stage 2: Qualification matching against candidate profile.

Implements M1.2: evaluates each requirement against the candidate profile
using the inference client, validates responses, applies evidence policy,
and returns structured qualification assessments.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from src.inference.client import InferenceClient
from src.inference.prompts import (
    STAGE_2_MATCHING_SYSTEM_PROMPT,
    STAGE_2_MATCHING_USER_TEMPLATE,
)
from src.inference.validation import ValidationErrors, validate_stage2_response
from src.models.evaluation import Stage2MatchResult
from src.models.profile import CandidateProfile
from src.evaluation.evidence import evaluate_evidence

logger = logging.getLogger(__name__)


def match_qualifications(
    profile: CandidateProfile,
    stage1_result: Stage1ExtractionResult,
    client: InferenceClient,
    temperature: float = 0.2,
    assessment_date: str | None = None,
) -> Stage2MatchResult:
    """Evaluate each requirement against the candidate profile.

    This is Stage 2 of the two-stage inference pipeline.

    Args:
        profile: Validated candidate profile.
        stage1_result: Validated requirements from Stage 1.
        client: Configured inference client.
        temperature: Sampling temperature for generation.
        assessment_date: ISO date string for time-sensitive evidence checks.
            Defaults to today's date.

    Returns:
        Validated Stage2MatchResult.

    Raises:
        ValidationErrors: If the LLM response fails schema validation.
        InferenceError: If the inference request fails.
    """
    # Build requirements JSON for the prompt
    requirements_json = json.dumps(stage1_result.requirements, indent=2)

    # Build profile JSON for the prompt (exclude contact info per M1.2)
    profile_data = _profile_to_json(profile)

    user_prompt = STAGE_2_MATCHING_USER_TEMPLATE.format(
        requirements_json=requirements_json,
        profile_json=profile_data,
    )

    try:
        response = client.generate(
            prompt=user_prompt,
            system_prompt=STAGE_2_MATCHING_SYSTEM_PROMPT,
            temperature=temperature,
            max_tokens=32768,
        )
    except Exception as exc:
        logger.error("Stage 2 matching failed: %s", exc)
        raise

    # Validate against required requirement IDs and categories
    requirement_ids = [r["id"] for r in stage1_result.requirements]
    requirement_categories = {
        r["id"]: r["category"] for r in stage1_result.requirements
    }
    validated = validate_stage2_response(
        response,
        requirement_ids,
        required_categories=requirement_categories,
    )

    # WP-B: Apply evidence policy to verify MET/NOT_MET against actual profile
    from datetime import date
    if assessment_date is None:
        assessment_date = date.today().isoformat()
    confirmed_gaps_data = [
        g.model_dump(exclude_none=True)
        for g in profile.confirmed_gaps
    ]
    assessments, policy_results = evaluate_evidence(
        validated,
        profile,
        confirmed_gaps=confirmed_gaps_data,
        assessment_date=assessment_date,
    )
    for assess, pr in zip(validated, policy_results):
        if pr.authorized_status != pr.original_status:
            logger.warning(
                "Evidence policy demoted %s: %s -> %s — %s",
                assess.get("id", "?"),
                pr.original_status,
                pr.authorized_status,
                pr.diagnostic,
            )

    return Stage2MatchResult(assessments=assessments)


def _profile_to_json(profile: CandidateProfile) -> str:
    """Convert a candidate profile to JSON for the matching prompt.

    Excludes contact information (name, email, phone, etc.) as per
    M1.2 requirements.

    Args:
        profile: The candidate profile to serialize.

    Returns:
        JSON string of qualification-relevant profile data.
    """
    # Use model_dump to get a serializable dict, excluding contact
    data = profile.model_dump(by_alias=True, exclude_none=True)

    # Remove contact info
    if "contact" in data:
        del data["contact"]

    return json.dumps(data, indent=2)
