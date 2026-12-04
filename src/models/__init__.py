"""Pydantic models package."""

from src.models.profile import (
    CandidateProfile,
    Achievement,
    Certification,
    ConfirmedGap,
    ContactInfo,
    Education,
    Experience,
    JobPreference,
    Skill,
)
from src.models.job import (
    Compensation,
    FitStatus,
    JobDescription,
    JobRequirement,
)
from src.models.assessment import (
    AlignmentScore,
    EligibilityStatus,
    JobAssessment,
    QualificationAssessment,
)
from src.models.report import (
    GeneratedAsset,
    Recommendation,
    ReportSection,
)
from src.models.decision import (
    CandidacyPriority,
    DecisionReason,
    OpportunityDecision,
    OpportunityDisposition,
    ReasonCategory,
)

__all__ = [
    # Profile
    "CandidateProfile",
    "Experience",
    "Achievement",
    "Certification",
    "ConfirmedGap",
    "ContactInfo",
    "Education",
    "Skill",
    "JobPreference",
    # Job
    "Compensation",
    "FitStatus",
    "JobDescription",
    "JobRequirement",
    # Assessment
    "EligibilityStatus",
    "QualificationAssessment",
    "AlignmentScore",
    "JobAssessment",
    # Decision (Milestone 1.3)
    "OpportunityDisposition",
    "CandidacyPriority",
    "ReasonCategory",
    "DecisionReason",
    "OpportunityDecision",
    # Report
    "ReportSection",
    "Recommendation",
    "GeneratedAsset",
]
