# Architecture

## 1. Overview

Career Command Center is a modular Python application with a clear separation between
deterministic logic, LLM interaction, data storage, job discovery adapters, submission adapters,
and a four-dimensional opportunity assessment model.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           CLI Entry Point                                    │
│                           (src/main.py)                                      │
├──────────┬──────────┬───────────┬──────────┬──────────┬─────────────────────┤
│ Config   │ Models   │ Inference │ Discovery │ Submis- │ Application          │
│ (src/    │ (src/    │ (src/     │ (src/     │ sion    │ Workflow & Tracking │
│  config.  │ models/) │ inference/│ discovery/)│(src/    │ (src/applications/) │
│ py)      │          │           │          │ submit/)│                       │
├──────────┴──────────┴───────────┴──────────┴──────────┴───────────────────────┤
│                        SQLite Database                                        │
│                      (database/, gitignored)                                  │
├───────────────────────────────────────────────────────────────────────────────┤
│                   Local Files (gitignored)                                    │
│  profile/ │ jobs/ │ applications/ │ templates/                                │
└───────────────────────────────────────────────────────────────────────────────┘
```

## 2. Module Structure

```
src/
├── __init__.py
├── main.py              # CLI entry point, argument parsing, orchestration
├── config.py            # Settings, provider resolution, environment defaults
├── loader.py            # Profile and job file loaders
├── models/              # Pydantic data schemas
│   ├── __init__.py
│   ├── base.py          # Base models, common utilities
│   ├── profile.py       # CandidateProfile, Experience, Education, Skill, Preference
│   ├── job.py           # JobDescription, Requirement, Qualification, Compensation
│   ├── assessment.py    # QualificationAssessment, Opportunity, CandidacyBand
│   ├── evaluation.py    # AlignmentScore, eligibility, status types
│   ├── application.py   # Application state, assets, approval (per gate)
│   └── report.py        # ReportSection, Recommendation, GeneratedAsset
├── inference/           # LLM abstraction layer
│   ├── __init__.py
│   ├── client.py        # HTTP client wrapper (OpenAI-compatible API)
│   ├── prompts.py       # Prompt templates for extraction and analysis
│   └── validation.py    # Response parsing, schema validation, retry logic
├── evaluation/          # Qualification matching, scoring, and opportunity assessment
│   ├── __init__.py
│   ├── extract.py       # Deterministic extraction of requirements from JD text
│   ├── match.py         # AI-assisted qualification matching
│   ├── score.py         # Deterministic alignment score calculation (advisory)
│   ├── eligibility.py   # Hard-constraint screening (compensation, location)
│   ├── qualifications.py # Mandatory qualification assessment logic
│   ├── candidacy.py     # Candidacy band assignment (Strong/Competitive/Stretch/Low)
│   ├── gaps.py          # Gap analysis and recommendation generation
│   └── evidence.py      # Evidence resolution and source reference validation
├── discovery/           # Automated job discovery (Phase 2)
│   ├── __init__.py
│   ├── base.py          # DiscoverySource adapter interface
│   └── adapters/        # Source-specific adapter implementations
├── submit/              # Application submission (Phase 3 stretch)
│   ├── __init__.py
│   ├── base.py          # SubmissionAdapter adapter interface
│   └── adapters/        # Platform-specific adapter implementations
├── applications/        # Application workflow
│   ├── __init__.py
│   ├── draft.py         # Screening question drafts, résumé selection
│   ├── approval.py      # Batch review and dual-gate approval
│   └── tracking.py      # Application status and outcome tracking
└── reporting/           # Report and asset generation
    ├── __init__.py
    ├── markdown.py      # Markdown report writer
    ├── json_output.py   # JSON output writer
    └── (Phase 5) resume.py        # Tailored resume generator (deferred)
        └── (Phase 5) cover_letter.py  # Cover letter generator (deferred)
```

## 3. Opportunity Assessment Model (V2.3)

V2.3 supersedes V2.1 with a holistic candidacy policy: professional qualifications inform competitiveness rather than determine eligibility.

```
┌──────────────────────────────────────────────────────────────────┐
│                        Opportunity                                │
├──────────────────┬───────────────────┬───────────────────────────┤
│ Hard-Constraint  │ Mandatory         │ Competitive               │
│ Status           │ Qualification     │ Candidacy Priority        │
│                  │ Status            │                           │
│ • Compensation   │ • MET / NOT_MET / │ • Strong                  │
│   below minimum  │   UNKNOWN by      │ • Competitive             │
│ • Location       │   mandatory       │ • Stretch                 │
│   excluded       │   categories      │ • Low relevance           │
│ • Undisclosed    │ • Evidence        │ • Driven by holistic fit  │
│   comp → UNKNOWN │   standards       │   experience, skills,     │
│                  │ • Gaps tracked    │   leadership, evidence    │
│                  │   informatively   │   (not strict compliance) │
├──────────────────┴───────────────────┴───────────────────────────┤
│ Application Workflow Status                                      │
│ • In review queue                                                │
│ • Gate 1 approved (preparation authorized)                       │
│ • Application prepared                                           │
│ • Gate 2 approved (submission authorized)                        │
│ • Submitted                                                      │
│ • Response received                                              │
└──────────────────────────────────────────────────────────────────┘
```

### 3.1 Hard-Constraint Status

Deterministic screening. Independent of LLM output.

| Condition | Result |
|---|---|
| Compensation < configurable minimum (annual base) | Hard rejection |
| Compensation undisclosed | Flag as UNKNOWN; do not exclude |
| Location incompatible (non-remote, far from preferred, no relocation intent) | Flag; relocation requires human review |
| Compensation in preferred range | Positive signal for prioritization |

### 3.2 Mandatory Qualification Status

Evidence-based assessment. Requires sufficient evidence or human resolution.

| Evidence State | Result |
|---|---|
| Confirmed MET (supported by profile evidence) | Requirement satisfied |
| Confirmed NOT_MET (evidence of absence) | Informational gap — tracked but does not independently cause EXCLUDE |
| UNKNOWN (insufficient evidence) | Informational — does not automatically trigger REVIEW |
| Transferable / equivalent experience | May satisfy if supported by profile evidence |

**Professional qualification gaps are preserved as useful explanatory information** but do not independently determine eligibility. The system assesses overall candidacy using relevant experience, transferable skills, leadership scope, evidence strength, and the significance of gaps.

**Evidence standards:** Mandatory qualification assessment preserves MET, NOT_MET, and UNKNOWN statuses for transparency. Professional hiring expectations (years of experience, job titles, industry, management experience, technical skills, software experience, comparable education) inform candidacy competitiveness rather than determining eligibility.

### 3.3 Competitive Candidacy Priority

Advisory classification reflecting holistic candidacy strength — not strict mandatory qualification compliance.

| Band | Criteria |
|---|---|
| Strong | All mandatory MET, ≥50 % preferred MET, comp acceptable |
| Competitive | ≥75 % mandatory MET (or best fit for role), comp acceptable |
| Stretch | Partial mandatory alignment (50–75 % MET) or all MET with minimal preferred, comp acceptable |
| Low relevance | <50 % mandatory MET or minimal alignment |
| Unassessed | No mandatory assessments available |

**Candidibility bands are advisory.** A Stretch opportunity may be more valuable than a Competitive one if compensation or career trajectory is better. **Professional qualification gaps are factored into priority but do not independently cause EXCLUDE or REVIEW.**

### 3.4 Application Workflow Status

Operational state tracking. Driven by user actions and dual approval gates.

| Status | Meaning |
|---|---|
| In review | Assessment complete, awaiting user review |
| Gate 1 approved | User approved opportunity for application preparation |
| Prepared | Application materials generated and ready for Gate 2 review |
| Gate 2 approved | User approved specific application contents for submission |
| Submitted | Application submitted (manually or via adapter) |
| Response | Employer has responded |

## 3.5 Screening Pipeline and Evaluation Reuse (Milestone 2.3)

The screening pipeline (`src/evaluation/screening.py`) orchestrates a two-pass workflow:

**Pass 1 — Relevance assessment:** Each stored job is classified as HIGH_RELEVANCE, POTENTIAL_RELEVANCE, LOW_RELEVANCE, or UNASSESSED based on the job title, employer, description, and configured search preferences. No inference API calls are made.

**Pass 2 — Evaluation:** HIGH_RELEVANCE jobs proceed through Stage 1 (requirement extraction), Stage 2 (qualification matching), scoring, and opportunity decision. POTENTIAL_RELEVANCE jobs are evaluated up to the configured `--limit`.

### Evaluation Fingerprinting

Each evaluation produces a deterministic SHA-256 fingerprint computed from:

- Job title, employer, location, work arrangement
- Job description text (case-normalized)
- Compensation data (normalized JSON with sorted keys)
- Candidate profile hash
- Search preferences hash
- **Evaluation policy version**

The policy version (`_EVALUATION_POLICY_VERSION`) is embedded in the fingerprint so that changes to decision logic (e.g., qualification thresholds, compensation rules) automatically invalidate cached decisions and force re-evaluation.

### Reuse Detection

On re-runs, the screening pipeline:

1. Loads the stored job data from the database
2. Normalizes compensation JSON (parse + re-serialize with sorted keys) to match how the original fingerprint was computed
3. Computes the current fingerprint and compares it against the stored decision's `evaluation_fingerprint`
4. If identical, skips inference and retains the existing decision
5. If different, re-evaluates and stores a new decision

This prevents the production bug where identical runs created duplicate decisions.

### Evaluation Artifact Persistence

The `opportunity_decisions` table includes an `evaluation_json` column (added in schema v3 migration) that stores the complete evaluation artifacts alongside the decision:

- **stage1**: Extracted title, company, location, work arrangement, and requirements list
- **stage2**: Qualification assessments with status, rationale, and source references
- **compensation**: Fit status and explanatory details
- **location**: Fit status and explanatory details

These artifacts enable downstream tools (screenshots, audit trails, debugging) to reconstruct the full assessment without recomputing or calling inference APIs.

## 4. Data Schemas

### 4.1 Candidate Profile (`src/models/profile.py`)

```python
class Experience(BaseModel):
    id: str                             # Stable record identifier
    company: str
    title: str
    start_date: str                     # YYYY-MM or YYYY-MM-DD
    end_date: str | None                # YYYY-MM or YYYY-MM-DD; None = current
    responsibilities: list[str]
    achievements: list[Achievement]
    leadership_scope: list[str]         # Optional
    financial_responsibility: str | None
    verification_status: Literal["verified", "self_reported", "pending"]

class Achievement(BaseModel):
    id: str
    description: str
    evidence: list[str]
    verification_status: Literal["verified", "self_reported", "pending"]

class Certification(BaseModel):
    id: str
    name: str
    issuing_body: str
    issue_date: str | None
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
    min_salary: int | None              # Configurable minimum
    target_max_salary: int | None       # Preferred range max, not ceiling
    preferred_min_salary: int | None    # Preferred range start
    preferred_max_salary: int | None    # Preferred range end
    preferred_locations: list[str]      # Tacit priority: Tacoma area first
    remote_allowed: bool
    relocation_intended: bool = False   # Relocation requires review
    visa_sponsorship: bool

class ContactInfo(BaseModel):
    name: str
    email: str
    phone: str | None
    linkedin: str | None
    portfolio: str | None

class CandidateProfile(BaseModel):
    contact: ContactInfo
    experiences: list[Experience]
    education: list[Education]
    skills: list[Skill]
    certifications: list[Certification]
    confirmed_gaps: list[ConfirmedGap]
    preferences: JobPreference
```

### 4.2 Job Description (`src/models/job.py`)

```python
class JobRequirement(BaseModel):
    id: str                             # Stable identifier
    category: Literal["mandatory", "preferred"]
    name: str
    description: str
    source_excerpt: str | None          # Original text from JD

class Compensation(BaseModel):
    currency: str                       # Default "USD"
    pay_period: Literal["yearly", "monthly", "hourly"]
    minimum: int | None                 # Base salary minimum
    maximum: int | None                 # Target maximum (not ceiling)
    disclosed: bool = True              # Flag undisclosed compensation

class JobDescription(BaseModel):
    source_file: str
    source_url: str | None              # Original discovery URL
    source_adapter: str | None          # Discovery source identifier
    discovered_at: datetime | None      # Timestamp of discovery
    title: str
    company: str
    location: str | None
    compensation: Compensation | None
    requirements: list[JobRequirement]
    dedup_key: str | None               # Normalized identifier for deduplication
```

### 4.3 Assessment and Opportunity

```python
class QualificationAssessment(BaseModel):
    id: str                             # Stable identifier
    requirement_id: str                 # Reference to JobRequirement
    name: str
    category: Literal["mandatory", "preferred"]
    status: Literal["MET", "NOT_MET", "UNKNOWN"]
    rationale: str
    sources: list[str]                  # Evidence references

class CandidacyBand:
    STRONG = "strong"
    COMPETITIVE = "competitive"
    STRETCH = "stretch"
    LOW_RELEVANCE = "low_relevance"

class HardConstraintStatus:
    PASS = "pass"                       # Comp >= min, location OK
    FAIL = "fail"                       # Comp below minimum
    UNKNOWN = "unknown"                 # Undisclosed compensation
    REVIEW_REQUIRED = "review_required" # Relocation, location concerns

class EligibilityStatus:
    ELIGIBLE = "eligible"               # No mandatory gaps, no unknown mandatory
    INELIGIBLE = "ineligible"           # Confirmed mandatory gap
    REVIEW_REQUIRED = "review_required" # Unknown mandatory, no confirmed gap

class AlignmentScore(BaseModel):
    mandatory_weight: float             # Default 2.0
    preferred_weight: float             # Default 1.0
    confirmed_matches: int
    confirmed_gaps: int
    unknowns: int
    mandatory_confirmed_matches: int
    mandatory_confirmed_gaps: int
    mandatory_unknowns: int
    preferred_confirmed_matches: int
    preferred_confirmed_gaps: int
    preferred_unknowns: int
    total_weighted_score: float         # 0.0–100.0 (advisory only)
    eligibility: Literal["ELIGIBLE", "INELIGIBLE", "REVIEW_REQUIRED"]

class Opportunity(BaseModel):
    job: JobDescription
    hard_constraint_status: HardConstraintStatus
    eligibility: EligibilityStatus
    alignment_score: AlignmentScore | None  # Advisory
    candidacy_band: Literal["strong", "competitive", "stretch", "low_relevance"]
    qualifications: list[QualificationAssessment]
    compensation_fit: Literal["UNKNOWN", "MATCH", "PARTIAL_MATCH", "MISMATCH"]
    location_fit: Literal["UNKNOWN", "MATCH", "PARTIAL_MATCH", "MISMATCH"]
    gap_summary: list[str]
    recommendations: list[str]
    workflow_status: Literal["in_review", "gate1_approved", "prepared",
                             "gate2_approved", "submitted", "response"]
    duplicate_of: str | None            # References original opportunity ID

class Application(BaseModel):
    opportunity_id: str
    workflow_status: str
    gate1_approved: bool = False        # Opportunity approval
    gate1_approved_at: datetime | None
    gate2_approved: bool = False        # Final submission approval
    gate2_approved_at: datetime | None
    approved_content_hash: str | None   # Invalidates approval on change
    resume_selection: str | None        # Which résumé file to use
    screening_answers: list[ScreeningAnswer]
    cover_letter_requested: bool
    resume_generated: bool
    assets: list[GeneratedAsset]
    submission_adapter: str | None      # Which adapter handled submission
    submitted_at: datetime | None
    submission_confirmed: bool | None   # True, False, or None (uncertain)
    outcome: str | None
```

### 4.4 Report and Assets

```python
class ReportSection(BaseModel):
    title: str
    content: str

class Recommendation(BaseModel):
    title: str
    description: str
    evidence: list[str]

class GeneratedAsset(BaseModel):
    asset_type: Literal["resume", "cover_letter", "screening_questions"]
    filepath: str
    generated_at: datetime
    approved: bool = False

class ScreeningAnswer(BaseModel):
    question: str
    answer: str
    is_reusable: bool
    sources: list[str]

class DiscoverySource(BaseModel):
    source_id: str
    adapter_name: str
    base_url: str | None
    last_discovered_at: datetime | None

class SubmissionRecord(BaseModel):
    application_id: str
    adapter_name: str
    attempted_at: datetime
    confirmed: bool | None          # True = submitted, False = failed, None = uncertain
    error_message: str | None
    external_reference: str | None  # Employer application ID
```

## 5. Inference Abstraction

All LLM interaction goes through `src/inference/`. The client is a thin wrapper around the OpenAI Python SDK (or httpx) configured against a user-provided base URL.

### 5.1 Two-Stage Pipeline

```
Stage 1: Extract Requirements
┌──────────────┐     ┌──────────────┐     ┌──────────────────┐
│  main.py     │────▶│  client.py   │────▶│  DGX Spark       │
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
Stage 2: Evaluate Qualifications
                 │
┌──────────────┼──────────────────────────────────────────┐
│              │     ┌──────────────┐                      │
│  main.py     │────▶│  client.py   │                      │
│              │     │  (HTTP req)  │                      │
│  Candidate + │     │              │                      │
│  Requirements│     │  "Match      │                      │
│  (Stage 1)   │     │   against     │                      │
│              │     │   profile"    │                      │
└──────────────┘     └──────┬───────┘                      │
                              │                              │
                      ┌───────▼───────┐                      │
                      │ validation.py │                      │
                      │  (parse &     │                      │
                      │   validate)   │                      │
                      └───────┬───────┘                      │
                              │                              │
                              ▼                              │
                      ┌─────────────────┐                    │
                      │ candidacy.py    │                    │
                      │ (band assignment│                    │
                      │  + determin.    │                    │
                      │   scoring)      │                    │
                      └─────────────────┘                    │
                                                              │
└────────────────────────────────────────────────────────────┘
```

### 5.2 API Contract

| Stage | Request | Response | Validation Gate |
|---|---|---|---|
| Stage 1 | Candidate profile + raw JD text | JSON: list of `{id, category, name, description}` | Pydantic validates requirements before Stage 2 |
| Stage 2 | Candidate profile + validated requirements | JSON: list of `QualificationAssessment` | Pydantic validates; metrics computed in Python |
| Report | Assessment data + gaps | JSON: list of recommendation strings | Markdown templating (no LLM) |

### 5.3 Prompt Strategy

- **Single-purpose prompts**: One LLM call per logical task.
- **Structured output**: All prompts request JSON matching the Pydantic schemas.
- **Context window**: Profile + JD (or requirements) are bundled; large JDs are summarised first.
- **Validation gate**: Every response passes through Pydantic validation before being used in the next stage.
- **Evidence emphasis**: Stage 2 prompts explicitly require evidence references for MET and NOT_MET classifications.
- **Transferable experience**: Prompts instruct the model to consider equivalent and transferable experience when it is supported by profile evidence.
- **No fabrication**: Prompts explicitly forbid inventing qualifications, experience, or achievements.

### 5.4 Error Handling

| Scenario | Behaviour |
|---|---|
| API unreachable | Raise `InferenceError`, log details, exit with actionable message |
| Non-JSON response | Retry once with a stricter prompt, then flag for human review |
| Stage 1 validation failure | Retry once, then flag for human review (do not proceed to Stage 2) |
| Stage 2 validation failure | Retry once with error details, then flag for human review |
| Partial JSON | Retry once, then flag |

## 6. Validation Strategy

### 6.1 Schema Validation (Pydantic)

All LLM responses are validated against Pydantic models before being used. A response that fails validation is either retried or escalated.

### 6.2 Business Rule Validation (Python)

| Rule | Enforcement |
|---|---|
| Every qualification has exactly one status | `status: Literal["MET", "NOT_MET", "UNKNOWN"]` |
| Missing evidence ≠ NOT_MET | Prompt explicitly instructs: classify as UNKNOWN when evidence is absent |
| MET requires evidence | Pydantic `field_validator` rejects empty `sources` for MET |
| NOT_MET requires evidence | Pydantic `field_validator` rejects empty `sources` for NOT_MET |
| Unknown may have no evidence | `sources` defaults to `[]` for UNKNOWN |
| Every qualification has stable ID | `id: str` with `min_length=1` |
| Assessment links to requirement | `requirement_id: str` on QualificationAssessment |
| Eligibility independent of score | `eligibility` field is separate from `alignment_score` |
| Unknown mandatory → review | `eligibility == "REVIEW_REQUIRED"` when mandatory UNKNOWN and no NOT_MET |
| NOT_MET mandatory → ineligible | `eligibility == "INELIGIBLE"` when any mandatory NOT_MET |
| Compensation structured | `Compensation` model with validated fields |
| Fit uses explicit statuses | `Literal["UNKNOWN", "MATCH", "PARTIAL_MATCH", "MISMATCH"]` |
| Fail-closed behavior | No production fallback bypasses validation or approval gates |
| Undisclosed compensation | `Compensation.disclosed = False` flags UNKNOWN status, not exclusion |
| Relocation requires review | `relocation_intended` preference + human review gate |
| Dual approval gates | Gate 1 and Gate 2 are independent boolean flags |
| Content hash invalidation | `approved_content_hash` updated on changes; mismatches require re-approval |

### 6.3 Evidence Standards by Workflow

| Workflow | Evidence Standard |
|---|---|
| Discovery and prioritization | Emphasis on opportunity coverage; broad candidacy bands |
| Mandatory qualification assessment | Requires sufficient evidence or human resolution |
| Application materials | Truthful, supportable candidate claims only |
| Scoring calculations | Deterministic in Python; advisory only |

### 6.4 Scoring Formula (Authoritative)

The scoring computation in `src/evaluation/score.py` implements these deterministic formulas:

**Confirmed alignment:**
```
100 × Σ (weighted MET qualifications) / Σ (weighted total qualifications)
```

**Potential alignment:**
```
100 × Σ (weighted MET + weighted UNKNOWN qualifications) / Σ (weighted total qualifications)
```

**Rules:**
- The denominator includes MET, NOT_MET, and UNKNOWN qualifications.
- NOT_MET qualifications contribute their full category weight to the denominator but zero to the numerator.
- Mandatory qualifications default to weight 2.0; preferred default to 1.0.
- The weight is assigned by category (mandatory/preferred), not by status.
- When no qualifications exist, both scores are `None` (undefined).
- Scores are clamped to [0.0, 100.0] and rounded to 2 decimal places.
- **Scores are advisory only and do not determine eligibility.**

**Eligibility determination (independent of score):**
- `ELIGIBLE`: No mandatory qualifications have NOT_MET or UNKNOWN status.
- `INELIGIBLE`: At least one mandatory qualification has NOT_MET status.
- `REVIEW_REQUIRED`: No mandatory NOT_MET, but at least one mandatory UNKNOWN.

### 6.5 Data Integrity

- Original JD files in `jobs/inbox/` are never modified.
- Original candidate profile is never modified.
- Assessed reports are written to `jobs/reviewed/` as new files.
- Profile is read-only; edits are manual by the user.
- Evidence references in `QualificationAssessment.sources` are validated against actual profile record paths.

## 7. Discovery Adapter Interface (Phase 2)

An extensible adapter interface enables multiple automated job discovery sources without coupling the core pipeline to any specific platform.

```python
class DiscoverySource(ABC):
    """Interface for automated job discovery sources."""

    @abstractmethod
    async def discover(self, config: dict) -> list[JobDescription]:
        """Return a list of JobDescription instances from this source."""

    @abstractmethod
    def dedup_key(self, job: JobDescription) -> str:
        """Generate a deduplication key for this job."""

    @abstractmethod
    def supports_recurring(self) -> bool:
        """Whether this source supports scheduled discovery runs."""
```

The core pipeline consumes any `DiscoverySource` implementation, normalizes jobs, deduplicates against the persistent store, and feeds them into the screening pipeline.

## 8. Submission Adapter Interface (Phase 3 Stretch)

An extensible adapter interface enables automated application submission through different employer application systems.

```python
class SubmissionAdapter(ABC):
    """Interface for automated application submission."""

    @abstractmethod
    async def can_submit(self, job: JobDescription) -> bool:
        """Whether this adapter can handle this job's application."""

    @abstractmethod
    async def populate(self, application: Application,
                       profile: CandidateProfile) -> dict:
        """Populate form fields from profile and application data.
        Returns the populated form structure."""

    @abstractmethod
    async def submit(self, application: Application,
                     approved_package: dict) -> SubmissionRecord:
        """Submit the approved application. Returns a submission record."""

    @abstractmethod
    async def verify(self, application: Application) -> bool | None:
        """Verify submission outcome. Returns True/False or None if uncertain."""
```

Unsupported platforms route to manual intervention. Authentication challenges, CAPTCHA, MFA and unresolved questions are flagged for user review.

## 9. Dual Approval Gate Workflow

```
Opportunity discovered
        │
        ▼
Screened and assessed
        │
        ▼
Gate 1: Opportunity approval ──▶ User reviews batch of opportunities
        │                            User approves one or more
        │                            Authorization: preparation only
        ▼
Application prepared
  • Résumé selected
  • Screening questions drafted
  • Attachments assembled
  • Content hash computed
        │
        ▼
Gate 2: Final application approval ──▶ User reviews complete application
        │                                 User can revise any field
        │                                 Authorization: submission only
        ▼
Submission
  • Adapter determines best submission method
  • Submission recorded with attempt timestamp
  • Outcome verified (confirmed / failed / uncertain)
        │
        ▼
Exception handling
  • Unsupported form → route to user
  • Auth challenge → route to user
  • Uncertain outcome → route to user
```

**Gate 2 invalidation:** If material application content changes after Gate 2 approval, the content hash is updated and Gate 2 approval is revoked. The user must re-approve before submission can proceed.

## 10. Security Boundaries

| Boundary | Policy |
|---|---|
| LLM API | Configured to local address by default; never the public internet; configurable via environment |
| External inputs | Job descriptions, scraped pages, emails treated as untrusted text |
| Output rendering | User input sanitised before Markdown/HTML rendering |
| Secrets | `.env` and credential files are gitignored; loaded from environment only |
| Local drafts | Resumes/screening drafts generated locally without individual approval |
| External submissions | Applications and correspondence require explicit human approval |
| PII disclosure | Personal information never disclosed without explicit human approval |
| Submission adapters | Never bypass platform access restrictions or anti-automation controls |
| Legal declarations | Never auto-accept legal attestations on the user's behalf |

## 11. Persistence

| Data | Storage | Persistence |
|---|---|---|
| Candidate profile | YAML file (`profile/`) | Human-edited |
| Job descriptions | Markdown/text files (`jobs/`) | File-based |
| Opportunities | SQLite (`database/`) | Phase 1.5 |
| Applications | SQLite (`database/`) | Phase 1.5 |
| Generated assets | File system (`applications/`) | File-based |
| Model benchmarks | JSON files (`benchmarks/`) | File-based |
| Discovery config | SQLite (`database/`) | Phase 2.0 |
| Submission records | SQLite (`database/`) | Phase 3.0 |

SQLite is used for persistent operational storage of opportunities, applications, discovery sources and submission records.

## 12. Deployment

| Environment | Platform | Python | Notes |
|---|---|---|---|
| Development | macOS (Apple Silicon or Intel) | 3.11+ | Interactive, full tooling |
| Development | Windows (x64) | 3.11+ | CLI only |
| Target | DGX Spark (Ubuntu ARM64) | 3.11+ | Headless, pip install from source |

No framework-specific runtime is required — standard Python with virtual environment.
