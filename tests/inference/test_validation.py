"""Tests for inference response validation."""

from __future__ import annotations

import pytest

from src.inference.validation import (
    ValidationErrors,
    validate_stage1_response,
    validate_stage2_response,
)


class TestValidateStage1Response:
    """Tests for Stage 1 extraction response validation."""

    def test_valid_response(self) -> None:
        """A valid response passes validation."""
        data = {
            "title": "Data Engineer",
            "company": "TestCo",
            "location": "Remote",
            "work_arrangement": "Remote",
            "requirements": [
                {
                    "id": "req-001",
                    "category": "mandatory",
                    "name": "Python experience",
                    "description": "5+ years Python",
                }
            ],
        }
        result = validate_stage1_response(data)
        assert len(result) == 1
        assert result[0]["id"] == "req-001"

    def test_missing_title_raises(self) -> None:
        """Missing title raises ValidationErrors."""
        with pytest.raises(ValidationErrors) as exc_info:
            validate_stage1_response({"company": "TestCo", "requirements": []})
        assert "title" in str(exc_info.value)

    def test_missing_company_raises(self) -> None:
        """Missing company raises ValidationErrors."""
        with pytest.raises(ValidationErrors) as exc_info:
            validate_stage1_response({"title": "Test", "requirements": []})
        assert "company" in str(exc_info.value)

    def test_empty_requirements_accepted(self) -> None:
        """Empty requirements list is valid (no requirements extracted)."""
        data = {
            "title": "Test",
            "company": "TestCo",
            "requirements": [],
        }
        result = validate_stage1_response(data)
        assert result == []

    def test_invalid_category_raises(self) -> None:
        """Invalid category raises ValidationErrors."""
        data = {
            "title": "Test",
            "company": "TestCo",
            "requirements": [
                {
                    "id": "req-001",
                    "category": "required",  # Invalid
                    "name": "Python",
                    "description": "5+ years",
                }
            ],
        }
        with pytest.raises(ValidationErrors):
            validate_stage1_response(data)

    def test_invalid_id_prefix_raises(self) -> None:
        """Requirement IDs not starting with req- raises."""
        data = {
            "title": "Test",
            "company": "TestCo",
            "requirements": [
                {
                    "id": "qual-001",  # Wrong prefix
                    "category": "mandatory",
                    "name": "Python",
                    "description": "5+ years",
                }
            ],
        }
        with pytest.raises(ValidationErrors):
            validate_stage1_response(data)

    def test_empty_required_fields_raises(self) -> None:
        """Empty id/category/name/description raises."""
        data = {
            "title": "Test",
            "company": "TestCo",
            "requirements": [
                {
                    "id": "",
                    "category": "mandatory",
                    "name": "Python",
                    "description": "5+ years",
                }
            ],
        }
        with pytest.raises(ValidationErrors):
            validate_stage1_response(data)

    def test_non_object_requirement_raises(self) -> None:
        """Non-object items in requirements raise."""
        data = {
            "title": "Test",
            "company": "TestCo",
            "requirements": ["not a dict"],
        }
        with pytest.raises(ValidationErrors):
            validate_stage1_response(data)


class TestValidateStage2Response:
    """Tests for Stage 2 matching response validation."""

    def test_valid_response(self) -> None:
        """A valid response passes validation."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python experience",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has 5+ years",
                    "sources": ["profile.experiences[0].title"],
                }
            ],
        }
        result = validate_stage2_response(data, ["req-001"])
        assert len(result) == 1

    def test_unknown_without_sources(self) -> None:
        """UNKNOWN status without sources is valid."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "UNKNOWN",
                    "rationale": "Insufficient info",
                    "sources": [],
                }
            ],
        }
        result = validate_stage2_response(data, ["req-001"])
        assert len(result) == 1

    def test_met_without_sources_raises(self) -> None:
        """MET status without sources raises."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has experience",
                    "sources": [],
                }
            ],
        }
        with pytest.raises(ValidationErrors):
            validate_stage2_response(data, ["req-001"])

    def test_not_met_without_sources_raises(self) -> None:
        """NOT_MET status without sources raises."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "NOT_MET",
                    "rationale": "No experience",
                    "sources": [],
                }
            ],
        }
        with pytest.raises(ValidationErrors):
            validate_stage2_response(data, ["req-001"])

    def test_generic_section_not_met_passes_validation(
        self,
    ) -> None:
        """NOT_MET with generic section reference passes validation (CA-14).

        Generic references are now handled by the evidence policy layer,
        not structural validation. Validation should pass; evidence policy
        will demote to UNKNOWN.
        """
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Big data frameworks",
                    "category": "mandatory",
                    "status": "NOT_MET",
                    "rationale": "No evidence",
                    "sources": ["profile.skills"],
                }
            ],
        }
        # Should pass validation — evidence policy handles generic refs
        result = validate_stage2_response(data, ["req-001"])
        assert len(result) == 1
        assert result[0]["status"] == "NOT_MET"  # validated as-is

    def test_generic_section_references_not_met_passes_validation(
        self,
    ) -> None:
        """Multiple generic section references pass validation (CA-14).

        Generic references are now handled by the evidence policy layer,
        not structural validation. Validation should pass; evidence policy
        will demote to UNKNOWN.
        """
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Big data frameworks",
                    "category": "mandatory",
                    "status": "NOT_MET",
                    "rationale": "No evidence in profile",
                    "sources": [
                        "profile.experiences[0].responsibilities",
                        "profile.skills",
                    ],
                }
            ],
        }
        # Should pass validation — evidence policy handles generic refs
        result = validate_stage2_response(data, ["req-001"])
        assert len(result) == 1
        assert result[0]["status"] == "NOT_MET"  # validated as-is

    def test_specific_sources_for_not_met_valid(self) -> None:
        """NOT_MET with specific evidence paths is valid."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "NOT_MET",
                    "rationale": "No Python in any role",
                    "sources": ["profile.experiences[0].responsibilities[0]"],
                }
            ],
        }
        result = validate_stage2_response(data, ["req-001"])
        assert len(result) == 1

    def test_duplicate_requirement_id_raises(self) -> None:
        """Two assessments for the same requirement raise."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has experience",
                    "sources": ["profile.x"],
                },
                {
                    "id": "qual-002",
                    "requirement_id": "req-001",  # Duplicate
                    "name": "Python again",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Also has experience",
                    "sources": ["profile.x"],
                },
            ],
        }
        with pytest.raises(ValidationErrors):
            validate_stage2_response(data, ["req-001"])

    def test_missing_assessment_raises(self) -> None:
        """Missing assessment for a requirement raises."""
        data = {
            "assessments": [],
        }
        with pytest.raises(ValidationErrors) as exc_info:
            validate_stage2_response(data, ["req-001"])
        assert "req-001" in str(exc_info.value)

    def test_duplicate_assessment_id_raises(self) -> None:
        """Duplicate assessment IDs raise."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has experience",
                    "sources": ["profile.x"],
                },
                {
                    "id": "qual-001",  # Duplicate
                    "requirement_id": "req-002",
                    "name": "SQL",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Also has",
                    "sources": ["profile.y"],
                },
            ],
        }
        with pytest.raises(ValidationErrors):
            validate_stage2_response(data, ["req-001", "req-002"])

    def test_invalid_status_raises(self) -> None:
        """Invalid status raises."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "qualified",  # Invalid
                    "rationale": "Has experience",
                    "sources": ["profile.x"],
                }
            ],
        }
        with pytest.raises(ValidationErrors):
            validate_stage2_response(data, ["req-001"])

    def test_all_required_assessments_present(self) -> None:
        """All required requirement IDs get assessments."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has",
                    "sources": ["profile.x"],
                },
                {
                    "id": "qual-002",
                    "requirement_id": "req-002",
                    "name": "SQL",
                    "category": "mandatory",
                    "status": "UNKNOWN",
                    "rationale": "Unknown",
                    "sources": [],
                },
            ],
        }
        result = validate_stage2_response(data, ["req-001", "req-002"])
        assert len(result) == 2

    def test_assessment_with_invalid_field_type(self) -> None:
        """Non-string fields raise validation errors."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": 123,  # Should be string
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has",
                    "sources": ["profile.x"],
                },
            ],
        }
        with pytest.raises(ValidationErrors) as exc_info:
            validate_stage2_response(data, ["req-001"])
        assert "must be a string" in str(exc_info.value)

    def test_assessment_with_empty_rationale_raises(self) -> None:
        """Empty rationale raises validation error."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "",  # Empty
                    "sources": ["profile.x"],
                },
            ],
        }
        with pytest.raises(ValidationErrors):
            validate_stage2_response(data, ["req-001"])
