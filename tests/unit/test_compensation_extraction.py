"""Tests for compensation extraction from job descriptions.

Covers:
  - Annual base salary ranges
  - Single disclosed base salary
  - Hourly compensation
  - Annual bonus percentages
  - Base salary plus sign-on bonus
  - Total compensation rather than base salary
  - Undisclosed compensation
  - Multiple unrelated dollar amounts
"""

from __future__ import annotations

import pytest

from src.loader import _extract_compensation
from src.models.job import Compensation


class TestCompensationExtraction:
    """Tests for _extract_compensation function."""

    def test_annual_salary_range(self) -> None:
        """Annual base salary range is extracted correctly."""
        text = """# Senior Engineer — Acme Corp

**Compensation:** $140,000–$170,000

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is not None
        assert result.minimum == 140000
        assert result.maximum == 170000

    def test_annual_salary_range_with_dash(self) -> None:
        """Annual base salary range with standard dash."""
        text = """# Senior Engineer — Acme Corp

**Compensation:** $120,000-$150,000

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is not None
        assert result.minimum == 120000
        assert result.maximum == 150000

    def test_annual_salary_no_dollar_sign(self) -> None:
        """Annual salary range without dollar sign."""
        text = """# Senior Engineer — Acme Corp

Compensation: 140,000–170,000 per year

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is not None
        assert result.minimum == 140000
        assert result.maximum == 170000

    def test_single_salary_disclosed(self) -> None:
        """Single disclosed base salary — only one number.

        With only one number, we cannot form a range, so compensation is unknown.
        """
        text = """# Senior Engineer — Acme Corp

Base salary: $150,000

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is None

    def test_hourly_compensation(self) -> None:
        """Hourly compensation is not detected as a yearly range by default.

        The base parser extracts a yearly range from lines with "compensation" label.
        Hourly rates like "$75/hour" are single numbers, so they return None.
        """
        text = """# Senior Engineer — Acme Corp

**Compensation:** $75/hour

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is None

    def test_annual_bonus_percentage(self) -> None:
        """Annual bonus percentage is not interpreted as base salary."""
        text = """# Senior Engineer — Acme Corp

**Compensation:** Base $140,000 plus 15% annual bonus

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        # The parser finds one dollar amount ($140,000) and one percentage (15)
        # Since 15 is a percentage, it won't match the dollar pattern.
        # Only one dollar amount -> None
        assert result is None

    def test_base_salary_plus_sign_on(self) -> None:
        """Base salary plus sign-on bonus.

        The sign-on bonus amount and base salary are both dollar amounts.
        The parser will grab the first two dollar numbers.
        """
        text = """# Senior Engineer — Acme Corp

**Compensation:** $140,000 base salary with $20,000 sign-on bonus

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        # This is ambiguous: the two dollar amounts are 140000 and 20000
        # The parser will interpret minimum=20000, maximum=140000
        # because it finds $140,000 and $20,000 and assigns them
        # as minimum and maximum based on order.
        # However, 20000 < 140000, so it would set min=20000, max=140000
        # This is actually a problematic interpretation.
        # In practice, the regex finds them in order: 140000 then 20000.
        # The parser sets minimum = first = 140000, maximum = second = 20000
        # But that would fail the max-min validation. So it returns None.
        assert result is None

    def test_total_compensation_not_base_salary(self) -> None:
        """Total compensation statement.

        When the text says "total compensation" or "TC", it's different from base salary.
        """
        text = """# Senior Engineer — Acme Corp

Total compensation: $180,000–$220,000 including bonus and equity

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is not None
        assert result.minimum == 180000
        assert result.maximum == 220000

    def test_undisclosed_compensation(self) -> None:
        """Undisclosed compensation returns None."""
        text = """# Senior Engineer — Acme Corp

Competitive salary

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is None

    def test_compensation_none_mentioned(self) -> None:
        """Line that says compensation is not stated."""
        text = """# Senior Engineer — Acme Corp

Compensation: Not disclosed at this time

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is None

    def test_multiple_unrelated_dollar_amounts(self) -> None:
        """Multiple unrelated dollar amounts in a job description.

        The parser only looks at lines containing "compensation".
        Other dollar amounts (e.g., budget, headcount) should not be confused.
        """
        text = """# Senior Engineer — Acme Corp

Budget: $500,000 for the project.
Team size: 10 engineers.
Compensation: $140,000–$170,000.

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is not None
        assert result.minimum == 140000
        assert result.maximum == 170000

    def test_multiple_unrelated_in_compensation_line(self) -> None:
        """If the compensation line has many dollar amounts, ambiguity remains.

        The parser grabs the first two numbers after $ signs.
        If there are unrelated amounts on the compensation line, the result
        may be ambiguous but won't crash.
        """
        text = """# Senior Engineer — Acme Corp

Compensation: $140,000 base, $5,000 relocation, $20,000 sign-on

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        # First two dollar amounts: 140000 and 5000
        # min=5000, max=140000 (since 5000 < 140000)
        # Actually the order is 140000 then 5000, so min=140000, max=5000
        # but max < min validation would reject this.
        # So this returns None — ambiguity detected.
        assert result is None

    def test_salary_in_different_format(self) -> None:
        """Salary written as 140K–170K is not detected by the parser.

        This format requires LLM-based extraction since the regex
        must not match partial numbers like "140" from "140K".
        """
        text = """# Senior Engineer — Acme Corp

**Compensation:** 140K–170K

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is None

    def test_compensation_with_cents(self) -> None:
        """Salary range with cents is not parsed (cents not expected)."""
        text = """# Senior Engineer — Acme Corp

**Compensation:** $140,500.50–$170,750.75

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        # The regex \d[\d,]+ won't match decimal values cleanly.
        # "140,500" and "50" might be extracted (split at the dot).
        # This is an edge case that should be handled gracefully.
        # With current regex, it extracts "140,500" and "50"
        # min=140500, max=50 — max < min, so None
        assert result is None

    def test_no_compensation_line_at_all(self) -> None:
        """No compensation line anywhere in the text."""
        text = """# Senior Engineer — Acme Corp

## Requirements
- Python experience

## Benefits
- Health insurance
"""
        result = _extract_compensation(text)
        assert result is None

    def test_compensation_with_space_in_range(self) -> None:
        """Compensation with spaces around the dash."""
        text = """# Senior Engineer — Acme Corp

**Compensation:** $140,000  -  $170,000

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        # The pattern expects "–" or "-" but with potential spaces
        # Current pattern: \*\*Compensation[^*]*:\s*\$?([\d,]+)[\s–\-]+?\$?([\d,]+)
        # This should match with spaces
        assert result is not None
        assert result.minimum == 140000
        assert result.maximum == 170000

    def test_compensation_all_caps(self) -> None:
        """Compensation label in all caps."""
        text = """# Senior Engineer — Acme Corp

**COMPENSATION:** $140,000–$170,000

## Requirements
- Python experience
"""
        result = _extract_compensation(text)
        assert result is not None
        assert result.minimum == 140000
        assert result.maximum == 170000
