"""Stage 1: Job requirement extraction via inference.

Implements M1.2: extracts structured requirements from job descriptions
using the inference client, validates the response, and returns
structured results.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from src.inference.client import InferenceClient
from src.inference.prompts import (
    STAGE_1_EXTRACTION_SYSTEM_PROMPT,
    STAGE_1_EXTRACTION_USER_TEMPLATE,
)
from src.inference.validation import ValidationErrors, validate_stage1_response
from src.models.evaluation import Stage1ExtractionResult
from src.models.job import JobDescription

logger = logging.getLogger(__name__)


def extract_requirements(
    job: JobDescription,
    client: InferenceClient,
    temperature: float = 0.2,
) -> tuple[Stage1ExtractionResult, dict[str, Any]]:
    """Extract structured requirements from a job description.

    This is Stage 1 of the two-stage inference pipeline.
    The input job description text is untrusted data.

    Args:
        job: Parsed job description model.
        client: Configured inference client.
        temperature: Sampling temperature for generation.

    Returns:
        Tuple of (Validated Stage1ExtractionResult, raw response dict).
        The raw response dict may contain additional fields such as
        compensation that are not part of the validated model.

    Raises:
        ValidationErrors: If the LLM response fails schema validation.
        InferenceError: If the inference request fails.
    """
    # Build the user prompt from the actual job description content,
    # NOT the source file path. Source text is separate from provenance.
    user_prompt = STAGE_1_EXTRACTION_USER_TEMPLATE.format(
        job_text=job.source_text,
    )

    try:
        response = client.generate(
            prompt=user_prompt,
            system_prompt=STAGE_1_EXTRACTION_SYSTEM_PROMPT,
            temperature=temperature,
            max_tokens=8192,
        )
    except Exception as exc:
        logger.error("Stage 1 extraction failed: %s", exc)
        raise

    # Validate the response
    validated = validate_stage1_response(response)

    return (
        Stage1ExtractionResult(
            title=response.get("title", job.title),
            company=response.get("company", job.company),
            location=response.get("location"),
            work_arrangement=response.get("work_arrangement"),
            requirements=validated,
        ),
        response,
    )
