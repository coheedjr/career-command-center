"""Pydantic base model and date validation utilities."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    """Base model enforcing strict validation for all application schemas.

    - extra="forbid": unknown fields are rejected
    - frozen=True: models are immutable after construction
    - validate_default=True: defaults are validated
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_default=True,
    )


class StrictField(str):
    """A string field that rejects empty and whitespace-only values."""

    @staticmethod
    def validate(value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("must be a string")
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be empty or whitespace-only")
        return stripped


# Regex for supported date formats: YYYY-MM or YYYY-MM-DD
_DATE_PATTERN = re.compile(
    r"^(\d{4})-(\d{2})(?:-(\d{2}))?$"
)


def _validate_date(
    value: Any,
    allow_month_only: bool = True,
) -> str:
    """Validate a date string is YYYY-MM or YYYY-MM-DD.

    Args:
        value: The value to validate.
        allow_month_only: If True, YYYY-MM is accepted. If False, only YYYY-MM-DD.

    Returns:
        The validated and normalised date string.

    Raises:
        ValueError: If the format is invalid.
    """
    if not isinstance(value, str):
        raise ValueError("date must be a string")
    value = value.strip()
    if not value:
        raise ValueError("date must not be empty")

    match = _DATE_PATTERN.match(value)
    if not match:
        raise ValueError(
            f"invalid date format: '{value}'. "
            f"Supported formats: YYYY-MM, YYYY-MM-DD"
        )

    year, month = int(match.group(1)), int(match.group(2))
    day = match.group(3)

    if not (1 <= month <= 12):
        raise ValueError(f"invalid month: {month}")
    if not (1 <= year <= 9999):
        raise ValueError(f"invalid year: {year}")

    if day is not None:
        day = int(day)
        if not (1 <= day <= 31):
            raise ValueError(f"invalid day: {day}")
        if not allow_month_only:
            # YYYY-MM-DD required, validate month-day combo
            if day > 28 and month in (2,):
                raise ValueError(f"invalid date: {value} (February cannot have day {day})")
    else:
        if not allow_month_only:
            raise ValueError(
                f"date '{value}' must include a day (YYYY-MM-DD), not just month"
            )

    # Normalise: if day was provided it stays; otherwise it's YYYY-MM
    return value


def validate_date_range(
    start_date: str,
    end_date: str | None,
    field_name: str = "date range",
) -> tuple[str, str | None]:
    """Validate that a date range is logically consistent.

    Args:
        start_date: The start date string.
        end_date: The end date string or None.
        field_name: Field name for error messages.

    Returns:
        Tuple of (start_date, end_date).

    Raises:
        ValueError: If the range is invalid.
    """
    if end_date is not None:
        # Compare by expanding to comparable tuples
        start_parts = start_date.replace("-", "").strip()
        end_parts = end_date.replace("-", "").strip()
        if end_parts < start_parts:
            raise ValueError(
                f"{field_name}: end_date ({end_date}) cannot be before "
                f"start_date ({start_date})"
            )
    return start_date, end_date
