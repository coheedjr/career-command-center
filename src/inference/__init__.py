"""Package initialization for the inference module."""

from src.inference.client import InferenceClient
from src.inference.prompts import (
    STAGE_1_EXTRACTION_SYSTEM_PROMPT,
    STAGE_2_MATCHING_SYSTEM_PROMPT,
)
from src.inference.validation import (
    validate_stage1_response,
    validate_stage2_response,
)

__all__ = [
    "InferenceClient",
    "STAGE_1_EXTRACTION_SYSTEM_PROMPT",
    "STAGE_2_MATCHING_SYSTEM_PROMPT",
    "validate_stage1_response",
    "validate_stage2_response",
]
