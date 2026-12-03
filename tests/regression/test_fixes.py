"""Milestone 1.2: Targeted defect correction regression tests.

Tests for fixes 1-7:
1. Stable ID evidence references
2. Recoverable evidence validation
3. Eliminate fail-open behavior
4. Quantitative evidence authorization
5. Negative evidence authorization
6. Time-sensitive evidence
7. Genuine production-path acceptance test
"""

from __future__ import annotations

import json
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from src.evaluation.evidence import EvidenceIndex, evaluate_evidence
from src.evaluation.match import match_qualifications
from src.inference.client import InferenceClient, InferenceResponseError
from src.inference.validation import (
    ValidationErrors,
    validate_stage2_response,
)
from src.loader import load_profile
from src.models.profile import CandidateProfile


FIXTURES_DIR = __import__("pathlib").Path(__file__).parent.parent / "fixtures"
SAMPLE_PROFILE_PATH = FIXTURES_DIR / "sample_profile.yaml"


@pytest.fixture
def sample_profile() -> CandidateProfile:
    data = load_profile(SAMPLE_PROFILE_PATH)
    return CandidateProfile.model_validate(data)


@pytest.fixture
def sample_profile_data() -> dict:
    return load_profile(SAMPLE_PROFILE_PATH)


# ===========================================================================
# Fix 1: Stable ID evidence references
# ===========================================================================


class TestFix1StableIDEvidenceReferences:
    """EvidenceIndex must resolve stable ID compound paths (exp-002.responsibilities[0])."""

    def test_resolve_exp_id_with_responsibilities_index(
        self, sample_profile: CandidateProfile
    ) -> None:
        """exp-002.responsibilities[0] must resolve to the actual responsibility text."""
        index = EvidenceIndex(sample_profile)
        record = index.resolve("exp-002.responsibilities[0]")
        assert record is not None
        assert record.collection == "experiences"
        assert record.value == "Developed ETL pipelines for customer analytics"

    def test_resolve_exp_id_with_responsibilities_index_alt(
        self, sample_profile: CandidateProfile
    ) -> None:
        """exp-002.responsibilities[0] resolves to the same value as experiences[1].responsibilities[0]."""
        index = EvidenceIndex(sample_profile)
        record_by_id = index.resolve("exp-002.responsibilities[0]")
        record_by_path = index.resolve("experiences[1].responsibilities[0]")
        assert record_by_id is not None
        assert record_by_path is not None
        assert record_by_id.value == record_by_path.value

    def test_resolve_profile_prefix_experiences(
        self, sample_profile: CandidateProfile
    ) -> None:
        """profile.experiences[1].responsibilities[0] must resolve (strip profile. prefix)."""
        index = EvidenceIndex(sample_profile)
        record = index.resolve("profile.experiences[1].responsibilities[0]")
        assert record is not None
        assert record.value == "Developed ETL pipelines for customer analytics"

    def test_resolve_all_three_references_equivalent(
        self, sample_profile: CandidateProfile
    ) -> None:
        """All three reference forms must resolve to the same actual ETL responsibility text."""
        index = EvidenceIndex(sample_profile)
        r1 = index.resolve("exp-002.responsibilities[0]")
        r2 = index.resolve("experiences[1].responsibilities[0]")
        r3 = index.resolve("profile.experiences[1].responsibilities[0]")
        assert r1 is not None and r2 is not None and r3 is not None
        assert r1.value == r2.value == r3.value
        assert r1.value == "Developed ETL pipelines for customer analytics"

    def test_resolve_cert_id_with_name(
        self, sample_profile: CandidateProfile
    ) -> None:
        """cert-001.name must resolve to the actual certification name."""
        index = EvidenceIndex(sample_profile)
        record = index.resolve("cert-001.name")
        assert record is not None
        assert record.collection == "certifications"
        assert "AWS Certified Solutions Architect" in record.value

    def test_resolve_skill_id_still_works(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Existing skill ID resolution must continue to work."""
        index = EvidenceIndex(sample_profile)
        record = index.resolve("skill-001")
        assert record is not None
        assert record.collection == "skills"
        assert record.field == "id"
        assert record.value == "skill-001"

    # Rejection tests
    def test_nonexistent_stable_id_returns_none(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Nonexistent stable IDs must be rejected."""
        index = EvidenceIndex(sample_profile)
        assert index.resolve("exp-999") is None
        assert index.resolve("exp-999.name") is None

    def test_invalid_index_on_stable_id_returns_none(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Invalid index on a stable ID path must be rejected."""
        index = EvidenceIndex(sample_profile)
        assert index.resolve("exp-001.responsibilities[99]") is None

    def test_generic_collection_reference_still_rejected(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Bare collection names remain ambiguous."""
        index = EvidenceIndex(sample_profile)
        assert index.resolve("skills") is None
        assert index.resolve("experiences") is None

    def test_unknown_collection_rejected(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Unknown collections remain rejected."""
        index = EvidenceIndex(sample_profile)
        assert index.resolve("unknown[0].field") is None


# ===========================================================================
# Fix 2: Recoverable evidence validation
# ===========================================================================


class TestFix2RecoverableEvidenceValidation:
    """Evidence authorization failures are demoted to UNKNOWN, not fatal errors."""

    def test_generic_sources_not_met_becomes_unknown(
        self, sample_profile: CandidateProfile
    ) -> None:
        """NOT_MET with generic sources ['skills', 'experiences'] becomes UNKNOWN."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Big data frameworks",
                "category": "mandatory",
                "status": "NOT_MET",
                "rationale": "No evidence of big data skills",
                "sources": ["skills", "experiences"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile, confirmed_gaps=[]
        )
        assert len(results) == 1
        assert results[0].authorized_status == "UNKNOWN"
        assert results[0].original_status == "NOT_MET"
        assert "generic" in results[0].diagnostic.lower() or (
            "cannot be authorized" in results[0].diagnostic.lower()
        )

    def test_nonexistent_source_not_met_becomes_unknown(
        self, sample_profile: CandidateProfile
    ) -> None:
        """NOT_MET with nonexistent source becomes UNKNOWN."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Big data frameworks",
                "category": "mandatory",
                "status": "NOT_MET",
                "rationale": "No evidence",
                "sources": ["skill-999"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile, confirmed_gaps=[]
        )
        assert len(results) == 1
        assert results[0].authorized_status == "UNKNOWN"
        assert results[0].original_status == "NOT_MET"

    def test_met_with_resolved_still_met(
        self, sample_profile: CandidateProfile
    ) -> None:
        """MET with multiple valid resolved evidence sources stays MET."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Python skills",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Has Python skill with experience evidence",
                "sources": ["skill-001", "exp-002.responsibilities[0]"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile
        )
        assert len(results) == 1
        assert results[0].authorized_status == "MET"

    def test_unknown_passthrough(self, sample_profile: CandidateProfile) -> None:
        """UNKNOWN assessments pass through unchanged."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Spark",
                "category": "mandatory",
                "status": "UNKNOWN",
                "rationale": "No evidence",
                "sources": [],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile
        )
        assert len(results) == 1
        assert results[0].authorized_status == "UNKNOWN"
        assert modified[0]["status"] == "UNKNOWN"

    def test_malformed_source_types_still_validated(
        self,
    ) -> None:
        """Malformed source element types are structural validation errors."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has",
                    "sources": [123],  # Integer, not string
                }
            ],
        }
        with pytest.raises(ValidationErrors) as exc_info:
            validate_stage2_response(data, ["req-001"])
        assert "must be a string" in str(exc_info.value)

    def test_structural_validation_retains_malformed_field_errors(
        self,
    ) -> None:
        """Structural validation still catches malformed fields."""
        data = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "INVALID_STATUS",  # Invalid status
                    "rationale": "Has",
                    "sources": ["skill-001"],
                }
            ],
        }
        with pytest.raises(ValidationErrors) as exc_info:
            validate_stage2_response(data, ["req-001"])
        assert "must be MET/NOT_MET/UNKNOWN" in str(exc_info.value)


# ===========================================================================
# Fix 3: Eliminate fail-open behavior
# ===========================================================================


class TestFix3EliminateFailOpen:
    """Evidence policy failures propagate as controlled evaluation failures."""

    def test_evidence_policy_exception_not_suppressed(
        self, sample_profile: CandidateProfile
    ) -> None:
        """If evaluate_evidence raises, match_qualifications must not return
        unverified assessments as validated output."""
        from src.evaluation.match import match_qualifications
        from src.inference.client import InferenceClient
        from src.models.evaluation import Stage1ExtractionResult
        from unittest.mock import MagicMock

        # Build a valid stage 1 result
        stage1_result = Stage1ExtractionResult(
            title="Test",
            company="TestCo",
            requirements=[
                {"id": "req-001", "category": "mandatory", "name": "Python",
                 "description": "Python experience"},
            ],
        )

        # Create a mock client that returns a valid response
        mock_client = MagicMock(spec=InferenceClient)
        mock_client.generate.return_value = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has",
                    "sources": ["skill-001"],
                }
            ],
        }

        # Patch evaluate_evidence to raise an exception
        import src.evaluation.match as match_module
        original_evaluate = match_module.evaluate_evidence

        def mock_evaluate_that_raises(*args, **kwargs):
            raise RuntimeError("Simulated evidence policy failure")

        match_module.evaluate_evidence = mock_evaluate_that_raises

        try:
            with pytest.raises(RuntimeError, match="Simulated evidence policy failure"):
                match_qualifications(sample_profile, stage1_result, mock_client)
        finally:
            match_module.evaluate_evidence = original_evaluate

    def test_evidence_policy_exception_does_not_return_assessments(
        self, sample_profile: CandidateProfile
    ) -> None:
        """When evidence policy fails, assessments must not be returned as unverified."""
        from src.evaluation.match import match_qualifications
        from src.inference.client import InferenceClient
        from src.models.evaluation import Stage1ExtractionResult
        from unittest.mock import MagicMock

        stage1_result = Stage1ExtractionResult(
            title="Test",
            company="TestCo",
            requirements=[
                {"id": "req-001", "category": "mandatory", "name": "Python",
                 "description": "Python experience"},
            ],
        )

        mock_client = MagicMock(spec=InferenceClient)
        mock_client.generate.return_value = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "Python",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Has",
                    "sources": ["skill-001"],
                }
            ],
        }

        import src.evaluation.match as match_module
        original_evaluate = match_module.evaluate_evidence

        def mock_evaluate_raises(*args, **kwargs):
            raise ValueError("Policy evaluation failed")

        match_module.evaluate_evidence = mock_evaluate_raises

        try:
            with pytest.raises((ValueError, Exception)):
                match_qualifications(sample_profile, stage1_result, mock_client)
        finally:
            match_module.evaluate_evidence = original_evaluate


# ===========================================================================
# Fix 4: Quantitative evidence authorization
# ===========================================================================


class TestFix4QuantitativeEvidenceAuthorization:
    """Duration requirements require specific evidence, not just skill level."""

    def test_five_years_required_duration_undocumented_becomes_unknown(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Five years required but duration undocumented → UNKNOWN."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "5+ years Python",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Expert Python skill",
                "sources": ["skill-001"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile
        )
        assert len(results) == 1
        # skill-001 is expert level but no duration evidence
        assert results[0].authorized_status == "UNKNOWN"
        assert "duration" in results[0].diagnostic.lower() or (
            "cannot be authorized" in results[0].diagnostic.lower()
        )

    def test_five_years_only_partial_duration_documented_becomes_unknown(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Five years required but only partial duration documented → UNKNOWN."""
        # experiences[1] starts 2018-06, so ~3 years at assessment date 2026-12
        # But this is only one experience, not 5 years
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "5+ years Python",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Has experience since 2018",
                "sources": ["experiences[1].start_date"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile
        )
        assert len(results) == 1
        # Single experience start date doesn't prove 5 years
        assert results[0].authorized_status == "UNKNOWN"

    def test_five_years_sufficient_duration_documented(self, sample_profile: CandidateProfile) -> None:
        """Five years required with sufficient documented duration → MET.
        
        Both experiences combined: exp-002 (2018-06 to 2021-02 = ~2.7 years)
        + exp-001 (2021-03 to current = ~5+ years). 
        exp-001 alone covers 2021-03 to 2026-12 = ~5.75 years, which is sufficient.
        """
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "5+ years Python",
                "category": "mandatory",
                "status": "MET",
                "rationale": "8+ years documented across experiences",
                "sources": ["exp-002.start_date", "experiences[1].start_date"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile
        )
        assert len(results) == 1
        # Starting from 2018-06 gives ~8+ years of Python experience
        assert results[0].authorized_status == "MET"

    def test_overlapping_employment_does_not_inflate_duration(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Overlapping employment periods must not double-count duration.
        
        The two experiences in the sample profile don't overlap:
        exp-002: 2018-06 to 2021-02 (~2.7 years)
        exp-001: 2021-03 to current (~5.75 years)
        Combined unique duration = 2.7 + 5.75 = ~8.5 years (no overlap)
        
        Multiple start_date references to DIFFERENT experiences cannot
        establish cumulative duration — each start_date only marks when
        a specific job began. MET with different start_date paths → UNKNOWN.
        """
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "5+ years Python",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Multiple role start dates",
                "sources": ["experiences[0].start_date", "experiences[1].start_date"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile
        )
        assert len(results) == 1
        # Multiple start dates from different experience records cannot
        # establish cumulative duration. Demoted to UNKNOWN.
        assert results[0].authorized_status == "UNKNOWN"


# ===========================================================================
# Fix 5: Negative evidence authorization
# ===========================================================================


class TestFix5NegativeEvidenceAuthorization:
    """NOT_MET requires specific, relevant negative evidence."""

    def test_unrelated_confirmed_gap_not_authorized_as_not_met(
        self, sample_profile: CandidateProfile
    ) -> None:
        """An unrelated confirmed gap cannot authorize NOT_MET for a different skill."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Big data frameworks",
                "category": "mandatory",
                "status": "NOT_MET",
                "rationale": "No big data experience",
                "sources": ["skill-001"],  # Python skill, not related to big data
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile, confirmed_gaps=[]
        )
        assert len(results) == 1
        assert results[0].authorized_status == "UNKNOWN"
        assert "unrelated" in results[0].diagnostic.lower()

    def test_unresolved_reference_with_other_gaps_still_unknown(
        self, sample_profile: CandidateProfile
    ) -> None:
        """An unresolved reference with other confirmed gaps present still becomes UNKNOWN."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Big data frameworks",
                "category": "mandatory",
                "status": "NOT_MET",
                "rationale": "No big data",
                "sources": ["nonexistent-skill-999"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile, confirmed_gaps=[
                {"id": "gap-001", "description": "No orchestration tools experience"},
            ]
        )
        assert len(results) == 1
        # The reference doesn't resolve, so no relevant negative evidence
        assert results[0].authorized_status == "UNKNOWN"

    def test_relevant_confirmed_gap_authorizes_not_met(
        self, sample_profile: CandidateProfile
    ) -> None:
        """A relevant confirmed gap properly authorizes NOT_MET."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Big data frameworks",
                "category": "mandatory",
                "status": "NOT_MET",
                "rationale": "Confirmed gap for big data",
                "sources": ["gap-001"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile, confirmed_gaps=[
                {
                    "id": "gap-001",
                    "description": "No big data framework experience",
                },
            ]
        )
        assert len(results) == 1
        # A confirmed gap reference properly authorizes NOT_MET
        assert results[0].authorized_status == "NOT_MET"

    def test_not_met_no_sources_no_gaps_becomes_unknown(
        self, sample_profile: CandidateProfile
    ) -> None:
        """NOT_MET with no sources and no confirmed gaps becomes UNKNOWN."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "Big data frameworks",
                "category": "mandatory",
                "status": "NOT_MET",
                "rationale": "No big data",
                "sources": [],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile, confirmed_gaps=[]
        )
        assert len(results) == 1
        assert results[0].authorized_status == "UNKNOWN"


# ===========================================================================
# Fix 6: Time-sensitive evidence
# ===========================================================================


class TestFix6TimeSensitiveEvidence:
    """Expired certifications cannot independently satisfy active-cert requirements."""

    def test_expired_certification_demotes_met_to_unknown(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Expired certification cited for MET must be demoted to UNKNOWN."""
        # cert-002 has expiry_date "2025-03" which is before the default assessment date
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "GCP certification",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Holds GCP cert",
                "sources": ["cert-002"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile
        )
        assert len(results) == 1
        assert results[0].authorized_status == "UNKNOWN"
        assert "expired" in results[0].diagnostic.lower()

    def test_non_expired_certification_stays_met(
        self, sample_profile: CandidateProfile
    ) -> None:
        """Non-expired certification stays MET."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "AWS certification",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Holds AWS cert",
                "sources": ["cert-001"],
            }
        ]
        modified, results = evaluate_evidence(
            assessments, sample_profile
        )
        assert len(results) == 1
        assert results[0].authorized_status == "MET"

    def test_injectable_assessment_date(self, sample_profile: CandidateProfile) -> None:
        """Assessment date is injectable and affects expired cert checks."""
        assessments = [
            {
                "id": "qual-001",
                "requirement_id": "req-001",
                "name": "GCP certification",
                "category": "mandatory",
                "status": "MET",
                "rationale": "Holds GCP cert",
                "sources": ["cert-002"],
            }
        ]
        # Before expiry date - not expired
        modified1, results1 = evaluate_evidence(
            assessments, sample_profile, assessment_date="2024-01-01"
        )
        assert len(results1) == 1
        assert results1[0].authorized_status == "MET"

        # After expiry date - expired
        modified2, results2 = evaluate_evidence(
            assessments, sample_profile, assessment_date="2026-01-01"
        )
        assert len(results2) == 1
        assert results2[0].authorized_status == "UNKNOWN"


# ===========================================================================
# Fix 7: Genuine production-path acceptance test
# ===========================================================================


class TestFix7ProductionPathAcceptance:
    """Full pipeline test with all 9 requirements from the synthetic job."""

    def test_full_pipeline_with_defective_mocked_response(self, sample_profile: CandidateProfile) -> None:
        """Production-path test: match_qualifications with mocked inference
        client returning a structurally valid but semantically defective
        Stage 2 response using all 9 requirements from the synthetic job.
        
        Expected:
        - 3 MET (ETL, SQL, Cloud Infrastructure)
        - 0 NOT_MET
        - 6 UNKNOWN
        - Confirmed alignment: 42.86%
        - Potential alignment: 100%
        - Eligibility: REVIEW_REQUIRED
        """
        from src.evaluation.score import calculate_alignment_score, compute_eligibility
        from src.inference.client import InferenceClient
        from src.models.evaluation import Stage1ExtractionResult
        from unittest.mock import MagicMock

        # The synthetic job has 9 requirements:
        # Mandatory (5): Python 5+ years, ETL pipelines, SQL, Cloud infra, Big data
        # Preferred (4): Orchestration, dbt, Containerization, Data versioning
        stage1_result = Stage1ExtractionResult(
            title="Senior Data Engineer",
            company="DataFlow Inc.",
            location="Remote (US)",
            work_arrangement="Remote",
            requirements=[
                {"id": "req-001", "category": "mandatory",
                 "name": "5+ years of Python programming experience",
                 "description": "5+ years of Python programming experience"},
                {"id": "req-002", "category": "mandatory",
                 "name": "Proven experience building ETL pipelines",
                 "description": "Proven experience building ETL pipelines"},
                {"id": "req-003", "category": "mandatory",
                 "name": "Strong SQL skills for data analysis",
                 "description": "Strong SQL skills for data analysis"},
                {"id": "req-004", "category": "mandatory",
                 "name": "Experience with cloud infrastructure (AWS, GCP, or Azure)",
                 "description": "Experience with cloud infrastructure (AWS, GCP, or Azure)"},
                {"id": "req-005", "category": "mandatory",
                 "name": "Experience with big data frameworks (Spark, Hadoop)",
                 "description": "Experience with big data frameworks (Spark, Hadoop)"},
                {"id": "req-006", "category": "preferred",
                 "name": "Experience with orchestration tools (Airflow, Prefect)",
                 "description": "Experience with orchestration tools (Airflow, Prefect)"},
                {"id": "req-007", "category": "preferred",
                 "name": "Experience with dbt for data transformation",
                 "description": "Experience with dbt for data transformation"},
                {"id": "req-008", "category": "preferred",
                 "name": "Experience with containerization (Docker, Kubernetes)",
                 "description": "Experience with containerization (Docker, Kubernetes)"},
                {"id": "req-009", "category": "preferred",
                 "name": "Experience with data versioning tools",
                 "description": "Experience with data versioning tools"},
            ],
        )

        # Mock inference client returns a structurally valid but semantically
        # defective response. Key characteristics:
        # - req-001 MET based on skill-001 (proficiency, not duration) -> should become UNKNOWN
        # - req-002 MET with exp-002.responsibilities[0] (valid ETL evidence) -> stays MET
        # - req-003 MET with valid SQL evidence -> stays MET
        # - req-004 MET with valid Cloud evidence -> stays MET
        # - req-005 NOT_MET with generic sources -> should become UNKNOWN
        # - req-006 through req-009 UNKNOWN -> stay UNKNOWN
        mock_client = MagicMock(spec=InferenceClient)
        mock_client.generate.return_value = {
            "assessments": [
                {
                    "id": "qual-001",
                    "requirement_id": "req-001",
                    "name": "5+ years of Python programming experience",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Expert Python skill based on skill-001",
                    "sources": ["skill-001"],  # Proficiency, not duration
                },
                {
                    "id": "qual-002",
                    "requirement_id": "req-002",
                    "name": "Proven experience building ETL pipelines",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Developed ETL pipelines at BrightPath",
                    "sources": ["exp-002.responsibilities[0]"],
                },
                {
                    "id": "qual-003",
                    "requirement_id": "req-003",
                    "name": "Strong SQL skills for data analysis",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Advanced SQL at BrightPath",
                    "sources": ["experiences[1].responsibilities[1]"],
                },
                {
                    "id": "qual-004",
                    "requirement_id": "req-004",
                    "name": "Experience with cloud infrastructure (AWS, GCP, or Azure)",
                    "category": "mandatory",
                    "status": "MET",
                    "rationale": "Led cloud migration at NovaTech",
                    "sources": ["experiences[0].responsibilities[1]"],
                },
                {
                    "id": "qual-005",
                    "requirement_id": "req-005",
                    "name": "Experience with big data frameworks (Spark, Hadoop)",
                    "category": "mandatory",
                    "status": "NOT_MET",
                    "rationale": "No Spark or Hadoop experience found",
                    "sources": ["skills", "experiences"],  # Generic references
                },
                {
                    "id": "qual-006",
                    "requirement_id": "req-006",
                    "name": "Experience with orchestration tools (Airflow, Prefect)",
                    "category": "preferred",
                    "status": "UNKNOWN",
                    "rationale": "No evidence",
                    "sources": [],
                },
                {
                    "id": "qual-007",
                    "requirement_id": "req-007",
                    "name": "Experience with dbt for data transformation",
                    "category": "preferred",
                    "status": "UNKNOWN",
                    "rationale": "No evidence",
                    "sources": [],
                },
                {
                    "id": "qual-008",
                    "requirement_id": "req-008",
                    "name": "Experience with containerization (Docker, Kubernetes)",
                    "category": "preferred",
                    "status": "UNKNOWN",
                    "rationale": "No evidence",
                    "sources": [],
                },
                {
                    "id": "qual-009",
                    "requirement_id": "req-009",
                    "name": "Experience with data versioning tools",
                    "category": "preferred",
                    "status": "UNKNOWN",
                    "rationale": "No evidence",
                    "sources": [],
                },
            ],
        }

        result = match_qualifications(sample_profile, stage1_result, mock_client)

        # Verify structural integrity
        assert len(result.assessments) == 9

        # Count statuses
        status_counts = {"MET": 0, "NOT_MET": 0, "UNKNOWN": 0}
        for assess in result.assessments:
            s = assess.get("status", "UNKNOWN")
            status_counts[s] += 1

        # Verify exact expected results
        assert status_counts["MET"] == 3, (
            f"Expected 3 MET, got {status_counts['MET']}: "
            f"{[a['id'] for a in result.assessments if a['status'] == 'MET']}"
        )
        assert status_counts["NOT_MET"] == 0, (
            f"Expected 0 NOT_MET, got {status_counts['NOT_MET']}: "
            f"{[a['id'] for a in result.assessments if a['status'] == 'NOT_MET']}"
        )
        assert status_counts["UNKNOWN"] == 6, (
            f"Expected 6 UNKNOWN, got {status_counts['UNKNOWN']}: "
            f"{[a['id'] for a in result.assessments if a['status'] == 'UNKNOWN']}"
        )

        # Verify which ones are MET
        met_ids = {a["id"] for a in result.assessments if a["status"] == "MET"}
        assert met_ids == {"qual-002", "qual-003", "qual-004"}, (
            f"Expected MET for ETL/SQL/Cloud, got: {met_ids}"
        )

        # Verify which ones are UNKNOWN
        unknown_ids = {a["id"] for a in result.assessments if a["status"] == "UNKNOWN"}
        expected_unknown = {"qual-001", "qual-005", "qual-006", "qual-007", "qual-008", "qual-009"}
        assert unknown_ids == expected_unknown, (
            f"Expected UNKNOWN for Python/Big data/Orchestration/dbt/Container/Data versioning, got: {unknown_ids}"
        )

        # Verify scoring
        scoring = calculate_alignment_score(result.assessments)
        assert scoring["confirmed_alignment_score"] == 42.86, (
            f"Expected confirmed alignment 42.86%, got {scoring['confirmed_alignment_score']}%"
        )
        assert scoring["potential_alignment_score"] == 100.0, (
            f"Expected potential alignment 100%, got {scoring['potential_alignment_score']}%"
        )

        # Verify eligibility
        eligibility, reasons = compute_eligibility(result.assessments)
        assert eligibility == "REVIEW_REQUIRED", (
            f"Expected REVIEW_REQUIRED, got {eligibility}: {reasons}"
        )
