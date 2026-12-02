# Architecture

## 1. Overview

Career Command Center is a modular Python application with a clear separation between
deterministic logic, LLM interaction, and data storage.

```
┌─────────────────────────────────────────────────────────────────┐
│                        CLI Entry Point                           │
│                        (src/main.py)                             │
├──────────┬──────────┬───────────┬───────────┬──────────────────┤
│ Config   │ Models   │ Inference │ Evaluation│ Reporting         │
│ (src/    │ (src/    │ (src/     │ (src/     │ (src/reporting/   │
│  config.  │ models/) │ inference/)│ eval/)   │                  │
│ py)      │          │           │           │                   │
├──────────┴──────────┴───────────┴───────────┴──────────────────┤
│                     SQLite Database                             │
│                   (database/, gitignored)                       │
├─────────────────────────────────────────────────────────────────┤
│               Local Files (gitignored)                          │
│  profile/ │ jobs/ │ applications/ │ templates/                  │
└─────────────────────────────────────────────────────────────────┘
```

## 2. Module Structure

```
src/
├── __init__.py
├── main.py              # CLI entry point, argument parsing, orchestration
└── config.py            # Settings, provider resolution, environment defaults
├── models/              # Pydantic data schemas
│   ├── __init__.py
│   ├── profile.py       # CandidateProfile, Experience, Education, Skill, Preference
│   ├── job.py           # JobDescription, Requirement, Qualification
│   ├── assessment.py    # QualificationAssessment, JobAssessment, AlignmentScore
│   └── report.py        # ReportSection, Recommendation, GeneratedAsset
├── inference/           # Two-stage LLM abstraction layer
│   ├── __init__.py
│   ├── client.py        # HTTP client wrapper (OpenAI-compatible API)
│   ├── prompts.py       # Prompt templates for extraction and matching
│   └── validation.py    # Response parsing, schema validation, retry logic
├── evaluation/          # Qualification matching and scoring
│   ├── __init__.py
│   ├── extract.py       # Hybrid extraction: structure parsing + AI semantics
│   ├── match.py         # Stage 2: AI-assisted qualification matching
│   ├── score.py         # Deterministic weighted alignment score calculation
│   └── gaps.py          # Gap analysis and recommendation generation
└── reporting/           # Report and asset generation
    ├── __init__.py
    ├── markdown.py      # Markdown report writer
    ├── resume.py        # Tailored resume generator
    └── cover_letter.py  # Cover letter generator
```

```
src/
├── __init__.py
├── main.py              # CLI entry point, argument parsing, orchestration
├── config.py            # Settings, provider resolution, environment defaults
├── models/              # Pydantic data schemas
│   ├── __init__.py
│   ├── profile.py       # CandidateProfile, Experience, Education, Skill, Preference
│   ├── job.py           # JobDescription, Requirement, Qualification
│   ├── assessment.py    # QualificationAssessment, JobAssessment, AlignmentScore
│   └── report.py        # ReportSection, Recommendation, GeneratedAsset
├── inference/           # LLM abstraction layer
│   ├── __init__.py
│   ├── client.py        # HTTP client wrapper (OpenAI-compatible API)
│   ├── prompts.py       # Prompt templates for extraction and analysis
│   └── validation.py    # Response parsing, schema validation, retry logic
├── evaluation/          # Qualification matching and scoring
│   ├── __init__.py
│   ├── extract.py       # Deterministic extraction of requirements from JD text
│   ├── match.py         # AI-assisted qualification matching
│   ├── score.py         # Deterministic alignment score calculation
│   └── gaps.py          # Gap analysis and recommendation generation
└── reporting/           # Report and asset generation
    ├── __init__.py
    ├── markdown.py      # Markdown report writer
    ├── resume.py        # Tailored resume generator
    └── cover_letter.py  # Cover letter generator
```

## 3. Data Schemas

### 3.1 Candidate Profile (`src/models/profile.py`)

```python
class Experience(BaseModel):
    id: str                             # Stable record identifier
    company: str
    title: str
    start_date: str                     # YYYY-MM or YYYY-MM-DD
    end_date: str | None                # YYYY-MM or YYYY-MM-DD; None = current
    responsibilities: list[str]
    achievements: list[Achievement]     # Structured achievements (CA-03)
    leadership_scope: list[str]         # Optional (CA-03)
    financial_responsibility: str | None
    verification_status: Literal["verified", "self_reported", "pending"]

class Achievement(BaseModel):
    id: str                             # Stable record identifier (CA-03)
    description: str
    evidence: list[str]                 # Evidence references (CA-03)
    verification_status: Literal["verified", "self_reported", "pending"]

class Certification(BaseModel):
    id: str                             # Stable record identifier (CA-03)
    name: str
    issuing_body: str
    issue_date: str | None              # YYYY-MM or YYYY-MM-DD
    expiry_date: str | None
    credential_id: str | None
    evidence: list[str]
    verification_status: Literal["verified", "self_reported", "pending"]

class ConfirmedGap(BaseModel):
    id: str
    description: str
    evidence: list[str]
    verification_status: Literal["verified", "self_reported"]

class Education(BaseModel):
    id: str
    institution: str
    degree: str
    field_of_study: str
    graduation_date: str | None
    verification_status: Literal["verified", "self_reported", "pending"]

class Skill(BaseModel):
    id: str
    name: str
    level: Literal["beginner", "intermediate", "advanced", "expert"]
    evidence: list[str]
    verification_status: Literal["verified", "self_reported", "pending"]

class JobPreference(BaseModel):
    min_salary: int | None
    target_max_salary: int | None       # Target, not absolute ceiling (CA-06)
    preferred_locations: list[str]
    remote_allowed: bool
    visa_sponsorship: bool

class ContactInfo(BaseModel):          # Optional contact (CA-03)
    name: str
    email: str
    phone: str | None
    linkedin: str | None
    portfolio: str | None

class CandidateProfile(BaseModel):
    contact: ContactInfo                # Separated from qualification data (CA-03)
    experiences: list[Experience]
    education: list[Education]
    skills: list[Skill]
    certifications: list[Certification]
    confirmed_gaps: list[ConfirmedGap]
    preferences: JobPreference
```

### 3.2 Job Description (`src/models/job.py`)

```python
class JobRequirement(BaseModel):
    id: str                             # Stable identifier (CA-07)
    category: Literal["mandatory", "preferred"]
    name: str
    description: str
    source_excerpt: str | None          # Original text from JD (CA-07)

class Compensation(BaseModel):          # Structured, not dict (CA-06)
    currency: str                       # Default "USD"
    pay_period: Literal["yearly", "monthly", "hourly"]
    minimum: int | None                 # Base salary minimum
    maximum: int | None                 # Target maximum (not ceiling)

class JobDescription(BaseModel):
    source_file: str
    title: str
    company: str
    location: str | None
    compensation: Compensation | None   # Structured (CA-06)
    requirements: list[JobRequirement]
```

### 3.3 Assessment (`src/models/assessment.py`)

```python
class QualificationAssessment(BaseModel):
    id: str                             # Stable identifier (e.g., "qual-001")
    requirement_id: str                 # Reference to JobRequirement (CA-07)
    name: str
    category: Literal["mandatory", "preferred"]
    status: Literal["MET", "NOT_MET", "UNKNOWN"]
    rationale: str
    sources: list[str]                  # Evidence references (CA-02)

class EligibilityStatus:               # CA-05: replaces two Booleans
    ELIGIBLE = "ELIGIBLE"             # No mandatory gaps, no unknown mandatory
    INELIGIBLE = "INELIGIBLE"         # Confirmed mandatory gap
    REVIEW_REQUIRED = "REVIEW_REQUIRED" # Unknown mandatory, no confirmed gap

class AlignmentScore(BaseModel):       # CA-04: simplified, no duplicate fields
    mandatory_weight: float           # Default 2.0 (configurable, validated)
    preferred_weight: float           # Default 1.0 (configurable, validated)
    # Single source of truth: derived from assessments
    confirmed_matches: int            # Total MET
    confirmed_gaps: int               # Total NOT_MET
    unknowns: int                     # Total UNKNOWN
    mandatory_confirmed_matches: int
    mandatory_confirmed_gaps: int
    mandatory_unknowns: int
    preferred_confirmed_matches: int
    preferred_confirmed_gaps: int
    preferred_unknowns: int
    total_weighted_score: float       # 0.0–100.0
    eligibility: Literal["ELIGIBLE", "INELIGIBLE", "REVIEW_REQUIRED"]

class JobAssessment(BaseModel):
    job: JobDescription
    score: AlignmentScore
    qualifications: list[QualificationAssessment]
    compensation_fit: Literal["UNKNOWN", "MATCH", "PARTIAL_MATCH", "MISMATCH"]
    location_fit: Literal["UNKNOWN", "MATCH", "PARTIAL_MATCH", "MISMATCH"]
    gap_summary: list[str]
    recommendations: list[str]
```

## 4. Inference Abstraction

All LLM interaction goes through `src/inference/`. The client is a thin wrapper around the OpenAI Python SDK (or httpx) configured against a user-provided base URL.

### 4.1 Two-Stage Pipeline

```
Stage 1: Extract Requirements
┌──────────────┐     ┌──────────────┐     ┌──────────────────┐
│  main.py     │────▶│  client.py   │────▶│  vLLM / Local    │
│  (orchestr.) │     │  (HTTP req)  │     │  inference API   │
│              │     │              │     │                  │
│  Candidate + │     │  "Extract    │     │  Returns: JSON   │
│  Job Desc    │     │   requirements"│    │  list of         │
│              │     └──────┬───────┘     │  {category, name, │
│              │            │             │   description}     │
└──────────────┘            │             └──────────────────┘
               ┌────────────▼────────────────────────┐
               │  Stage 1 Output Validation           │
               │  (Pydantic validates requirements)   │
               │  If invalid → retry, then flag       │
               └────────────────┬────────────────────┘
                                │
Stage 2: Evaluate Qualifications                      │
               │                                      │
┌──────────────┼──────────────────────────────────────┤
│              │     ┌──────────────┐                  │
│  main.py     │────▶│  client.py   │                  │
│              │     │  (HTTP req)  │                  │
│  Candidate + │     │              │                  │
│  Requirements│     │  "Match      │                  │
│  (Stage 1)   │     │   against     │                  │
│              │     │   profile"    │                  │
└──────────────┘     └──────┬───────┘                  │
                            │                          │
                    ┌───────▼───────┐                  │
                    │ validation.py │                  │
                    │  (parse &     │                  │
                    │   validate)   │                  │
                    └───────┬───────┘                  │
                            │                          │
                            ▼                          │
                    ┌──────────────┐                   │
                    │ score.py     │                   │
                    │ (deterministic│                   │
                    │  scoring)    │                   │
                    └──────────────┘                   │
                                                       │
└──────────────────────────────────────────────────────┘
```
```

### 4.2 API Contract

| Stage | Request | Response | Validation Gate |
|---|---|---|---|
| Stage 1 | Candidate profile + raw JD text | JSON: list of `{id, category, name, description}` | Pydantic validates requirements before Stage 2 |
| Stage 2 | Candidate profile + validated requirements | JSON: list of `QualificationAssessment` | Pydantic validates; metrics computed in Python |
| Report | Assessment data + gaps | JSON: list of recommendation strings | Markdown templating (no LLM) |

### 4.3 Prompt Strategy

- **Single-purpose prompts**: One LLM call per logical task (Stage 1: extract, Stage 2: match, report: recommend).
- **Structured output**: All prompts request JSON matching the Pydantic schemas.
- **Context window**: Profile + JD (or requirements) are bundled; large JDs are summarised first.
- **Validation gate**: Every response passes through Pydantic validation before being used in the next stage.
- **Hybrid extraction (Stage 1)**: The prompt instructs the LLM to use both document structure (headings, bullet points) and semantic interpretation for requirement extraction.

### 4.4 Error Handling

| Scenario | Behaviour |
|---|---|
| API unreachable | Raise `InferenceError`, log details, exit with actionable message |
| Non-JSON response | Retry once with a stricter prompt, then flag for human review |
| Stage 1 validation failure | Retry once, then flag for human review (do not proceed to Stage 2) |
| Stage 2 validation failure | Retry once with error details, then flag for human review |
| Partial JSON | Retry once, then flag |

## 5. Validation Strategy

### 5.1 Schema Validation (Pydantic)

All LLM responses are validated against Pydantic models before being used. A response that fails validation is either retried or escalated.

### 5.2 Business Rule Validation (Python)

| Rule | Enforcement |
|---|---|
| Every qualification has exactly one status | `status: Literal["MET", "NOT_MET", "UNKNOWN"]` |
| Missing evidence ≠ NOT_MET | Prompt explicitly instructs: classify as UNKNOWN when evidence is absent |
| MET requires evidence | Pydantic `field_validator` rejects empty `sources` for MET (CA-02) |
| NOT_MET requires evidence | Pydantic `field_validator` rejects empty `sources` for NOT_MET (CA-02) |
| Unknown may have no evidence | `sources` defaults to `[]` for UNKNOWN |
| Every qualification has stable ID | `id: str` with `min_length=1` on QualificationAssessment |
| Assessment links to requirement | `requirement_id: str` field on QualificationAssessment (CA-07) |
| Eligibility independent of score | `eligibility: Literal["ELIGIBLE", "INELIGIBLE", "REVIEW_REQUIRED"]` (CA-05) |
| Unknown mandatory → review | `eligibility == "REVIEW_REQUIRED"` when mandatory UNKNOWN and no NOT_MET |
| NOT_MET mandatory → ineligible | `eligibility == "INELIGIBLE"` when any mandatory NOT_MET |
| Configurable weighted scoring | `mandatory_weight` (default 2.0) > `preferred_weight` (default 1.0) |
| Weights validated at load time | `_validate_positive_finite` in config.py (CA-08) |
| Compensation structured | `Compensation` model with validated fields (CA-06) |
| Fit uses explicit statuses | `Literal["UNKNOWN", "MATCH", "PARTIAL_MATCH", "MISMATCH"]` (CA-06) |

### 5.3 Data Integrity

- Original JD files in `jobs/inbox/` are never modified.
- Original candidate profile is never modified.
- Assessed reports are written to `jobs/reviewed/` as new files.
- Profile is read-only; edits are manual by the user.
- Evidence references in `QualificationAssessment.sources` are validated against actual profile record paths.

## 6. Security Boundaries

| Boundary | Policy |
|---|---|
| LLM API | Configured to `127.0.0.1` by default; never the public internet; configurable via environment |
| External inputs | Job descriptions, scraped pages, emails treated as untrusted text |
| Output rendering | User input sanitised before Markdown/HTML rendering |
| Secrets | `.env` and credential files are gitignored; loaded from environment only |
| Local drafts | Resumes/cover letters generated locally without individual approval |
| External submissions | Applications and correspondence require explicit human approval |
| PII disclosure | Personal information never disclosed without explicit human approval |

## 7. Persistence

| Data | Storage | Persistence |
|---|---|---|
| Candidate profile | YAML file (`profile/`) | Human-edited |
| Job descriptions | Markdown/text files (`jobs/`) | File-based |
| Assessments | Written to `jobs/reviewed/` | File-based |
| Application tracking | SQLite (`database/`) | Phase 2 |
| Model benchmarks | JSON files (`benchmarks/`) | File-based |

The MVP uses file-based storage for everything. SQLite is reserved for application tracking (Phase 2).

## 8. Deployment

| Environment | Platform | Python | Notes |
|---|---|---|---|
| Development | macOS (Apple Silicon or Intel) | 3.11+ | Interactive, full tooling |
| Development | Windows (x64) | 3.11+ | CLI only |
| Target | DGX Spark (Ubuntu ARM64) | 3.11+ | Headless, pip install from source |

No framework-specific runtime is required — standard Python with virtual environment.
