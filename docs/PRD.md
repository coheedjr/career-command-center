# Product Requirements Document — Career Command Center

| Field | Value |
|---|---|
| Version | 2.0 |
| Status | Approved — awaiting implementation |
| Owner | Single user |
| Deployment | Local (macOS → DGX Spark ARM64) |

---

## 1. Problem Statement

Job searching involves repetitive manual work: reading descriptions, comparing qualifications, writing tailored application materials, and tracking communications. This effort is mentally taxing and error-prone, especially when applying to many similar roles.

Career Command Center is a **productivity and opportunity management platform**. Its primary purpose is to **maximize viable employment opportunities, reduce application preparation effort, and improve employment outcomes**.

It is **not** primarily a precise candidate-ranking or employer-screening engine.

## 2. Product Goals

| # | Goal | Success Metric |
|---|---|---|
| G1 | Maximize viable employment opportunities discovered | Viable opportunities discovered per week |
| G2 | Reduce application preparation effort | User effort per application (minutes) |
| G3 | Improve employment outcomes | Interview conversion rates, offers received |
| G4 | Maintain a personal career knowledge base | Profile loads and persists without data loss |
| G5 | Provide evidence-based opportunity assessment | Every AI claim links to a profile source |

## 3. Approved Product Decisions

| Decision | Value |
|---|---|
| Minimum acceptable annual base compensation | $165,000 |
| Preferred compensation range | $185,000–$200,000 |
| Preferred compensation maximum | Not a hard ceiling |
| Undisclosed compensation | Must not exclude an opportunity |
| Employer-mandatory qualifications | Must be satisfied before application approval |
| Confirmed unmet mandatory qualifications | Prevent application approval |
| Unknown mandatory qualifications | Retain in review queue |
| Equivalent / transferable experience | May satisfy requirements when supported |
| Preferred qualification gaps | Affect prioritization, not eligibility |
| Stretch opportunities | Include credible ones |
| Location priority | Tacoma, reasonable commuting distance, remote |
| Relocation opportunities | Require human review |
| Résumé generation | Tailored per application |
| Cover letters | Generated when requested or valuable |
| Batch applications | Require explicit human approval before submission |
| Qualification fabrication | Never fabricate candidate qualifications, experience, or achievements |

## 4. Scope

### 4.1 In Scope (MVP)

1. Structured actual career knowledge base (YAML profile).
2. Manual job ingestion from local files.
3. At least one permitted automated job discovery source.
4. Job deduplication.
5. Hard-constraint screening (compensation, location basics).
6. Mandatory qualification assessment against profile evidence.
7. Opportunity prioritization (bandidity bands, not precise scores).
8. Persistent opportunity and application storage (SQLite).
9. Tailored résumé generation per application.
10. Conditional cover letter generation.
11. Application screening question drafts.
12. Application-ready document export.
13. Batch application review and explicit approval.
14. Application tracking and status management.
15. Basic outcome statistics.
16. Local inference through DGX Spark.

### 4.2 Out of Scope (MVP)

- Web scraping without source approval
- Gmail / email integration
- Dashboard or web UI
- Fully autonomous application submission
- Multi-user architecture
- Advanced analytics dashboards
- Mobile applications
- Autonomous recruiter communications
- Comprehensive model benchmarking
- Precise candidate ranking
- Exhaustive experience-duration engine

### 4.3 Future Phases (see `docs/ROADMAP.md`)

- Phase 3: Automated job discovery (job source adapters, recurring discovery).
- Phase 4: Application management (queue interface, Gmail integration, centralized deployment).
- Phase 5: Optimization (conversion analytics, throughput optimization, expanded automation).

## 5. Functional Requirements

### 5.1 Profile and Knowledge Base

| ID | Requirement | Priority |
|---|---|---|
| FR-1 | The system SHALL load a candidate profile from a YAML file with fields for work experience, education, skills, certifications, preferences, and confirmed gaps. | Must |
| FR-2 | The system SHALL preserve original source files without modification. | Must |
| FR-3 | The system SHALL never fabricate candidate qualifications, experience, or achievements. | Must |

### 5.2 Job Ingestion and Assessment

| ID | Requirement | Priority |
|---|---|---|
| FR-4 | The system SHALL load job descriptions from Markdown or plain-text files. | Must |
| FR-5 | The system SHALL extract and classify job requirements using a hybrid approach (structured parsing + LLM semantic interpretation). | Must |
| FR-6 | The system SHALL send analysis requests to the local inference server (DGX Spark, OpenAI-compatible API). | Must |
| FR-7 | The system SHALL use a two-stage inference pipeline: (1) extract and classify requirements, (2) evaluate against verified candidate information. | Must |
| FR-8 | The system SHALL validate structured output between Stage 1 and Stage 2 before proceeding. | Must |
| FR-9 | The system SHALL receive structured qualification assessments (stable ID, name, category, status, rationale, source references). | Must |
| FR-10 | The system SHALL validate all received data against Pydantic schemas before processing. | Must |
| FR-11 | The system SHALL classify every qualification as MET, NOT_MET, or UNKNOWN. | Must |
| FR-12 | Missing information must never automatically be classified as NOT_MET. | Must |
| FR-13 | The system SHALL separate opportunity assessment into four independent dimensions: hard-constraint status, mandatory qualification status, competitive candidacy priority, and application workflow status. | Must |
| FR-14 | Numerical alignment scores are advisory and must not independently determine application eligibility. | Must |
| FR-15 | The system SHALL use broad candidacy bands: Strong, Competitive, Stretch, Low relevance. | Must |
| FR-16 | The system SHALL preserve uncertainty instead of prematurely excluding opportunities. | Must |
| FR-17 | Undisclosed compensation must not exclude an opportunity. | Must |

### 5.3 Eligibility and Decision Gates

| ID | Requirement | Priority |
|---|---|---|
| FR-18 | All employer-mandatory qualifications must be satisfied before application approval. | Must |
| FR-19 | Confirmed unmet mandatory qualifications prevent application approval. | Must |
| FR-20 | Unknown mandatory qualifications retain the opportunity in a review queue. | Must |
| FR-21 | Equivalent and transferable experience may satisfy requirements when supported by evidence. | Must |
| FR-22 | Preferred qualification gaps affect prioritization, not eligibility. | Must |
| FR-23 | Compensation below minimum acceptable ($165,000) is a hard-constraint rejection unless disclosed. | Must |
| FR-24 | Relocation opportunities require human review. | Must |

### 5.4 Application Preparation

| ID | Requirement | Priority |
|---|---|---|
| FR-25 | The system SHALL generate a tailored résumé for each application. | Must |
| FR-26 | The system SHALL generate cover letters when requested or deemed valuable. | Must |
| FR-27 | The system SHALL draft screening question responses. | Must |
| FR-28 | The system SHALL produce application-ready document exports. | Must |
| FR-29 | Local draft generation does not require individual human approval. | Must |

### 5.5 Application Workflow

| ID | Requirement | Priority |
|---|---|---|
| FR-30 | The system SHALL support batch application review with explicit approval before submission. | Must |
| FR-31 | The system SHALL track application status and outcomes. | Must |
| FR-32 | External submissions and correspondence require explicit human approval. | Must |
| FR-33 | The system SHALL preserve original source documents without modification. | Must |
| FR-34 | The system SHALL tag every AI-generated claim with a source reference to the candidate profile. | Must |

### 5.6 Job Discovery

| ID | Requirement | Priority |
|---|---|---|
| FR-35 | The system SHALL support at least one permitted automated job discovery source. | Must |
| FR-36 | The system SHALL deduplicate jobs across sources. | Must |
| FR-37 | The system SHALL support recurring automated discovery. | Should |

## 6. Non-Functional Requirements

| ID | Requirement | Priority |
|---|---|---|
| NFR-1 | All data processing SHALL occur locally. No external inference or data stores in the MVP. | Must |
| NFR-2 | The system SHALL tolerate a single LLM API failure with a clear error message and graceful degradation. | Should |
| NFR-3 | The system SHALL log all LLM interactions and validation errors for debugging. | Should |
| NFR-4 | Profile and job data files SHALL be treated as untrusted input (sanitised before rendering). | Must |
| NFR-5 | The system SHALL preserve fail-closed behavior. No production fallback may bypass required validation or user approval. | Must |
| NFR-6 | The system SHALL deployable to an ARM64 Linux environment (DGX Spark) without changes. | Should |
| NFR-7 | Application code SHALL run with Python 3.11+ and a minimal dependency tree (core stdlib + Pydantic + a single HTTP client). | Should |

## 7. Data Model

See `docs/ARCHITECTURE.md` for the detailed schema. High-level entities:

- **CandidateProfile** — work_experience, education, skills, certifications, confirmed_gaps, preferences
- **JobDescription** — title, company, location, compensation, requirements, qualifications
- **Opportunity** — enriched job with hard-constraint status, qualification assessment, candidacy band, and workflow status
- **Application** — application state, generated assets, approval status, outcomes
- **QualificationAssessment** — name, category, status (MET / NOT_MET / UNKNOWN), rationale, sources

## 8. MVP Acceptance Criteria

| # | Criterion | Verification |
|---|---|---|
| AC-1 | A YAML profile with real career data loads without error. | Automated test |
| AC-2 | A Markdown job description in `jobs/inbox/` is parsed and an API request is dispatched. | Integration test |
| AC-3 | The API returns valid JSON; Pydantic validation passes. | Automated test |
| AC-4 | Every qualification in the response has exactly one of MET, NOT_MET, UNKNOWN. | Automated test |
| AC-5 | MET count, NOT_MET count are computed correctly by Python code. | Unit test with known input |
| AC-6 | An opportunity is assigned to the correct review queue based on mandatory qualification status. | Integration test |
| AC-7 | A Markdown report is written to `jobs/reviewed/` with all required sections. | Integration test |
| AC-8 | No PII or credentials are committed to Git (verified by CI or pre-commit hook). | Automated check |
| AC-9 | The system handles a missing or malformed API response gracefully (no crash). | Integration test |
| AC-10 | Batch review mode requires explicit human approval before submission. | Integration test |

## 9. Constraints and Assumptions

- The user has a local inference server running on DGX Spark (configurable endpoint).
- The system is single-user; multi-tenancy is not required.
- The LLM is unreliable for arithmetic and aggregation — therefore all numeric totals are computed in Python.
- The LLM is capable of structured JSON output with prompting, but requires schema validation before use.
- Job descriptions may not follow a standard format; the hybrid extraction approach must handle variation.
- The platform must be compatible with macOS, Windows, and Linux ARM64.

---

## A. Historical Notes and Superseded Requirements

### Superseded by V2.0

- **Alignment score as primary decision metric** — V1.0 treated the alignment score as the primary ranking mechanism. V2.0 demotes numerical scores to advisory only, separating hard constraints, mandatory qualifications, candidacy priority, and workflow status into independent dimensions.
- **Precise candidate ranking** — V1.0 implied a continuous ranking from best to worst fit. V2.0 uses broad candidacy bands (Strong, Competitive, Stretch, Low relevance) and explicitly states the platform is not a precise candidate-ranking engine.
- **Single eligibility Boolean** — V1.0 used a single eligibility flag. V2.0 introduces four-dimensional assessment and a review queue for unknown mandatory qualifications.
- **Deferred model benchmarking** — V1.0 included comprehensive model benchmarking as a Phase 4 item. V2.0 moves it to Phase 5 (optimization).
- **Vector databases and semantic search** — V1.0 listed Qdrant and semantic search as future items. V2.0 removes these from the roadmap; deduplication and matching use structured + semantic hybrid approaches instead.
- **Synthetic-only test data** — V1.0 required all test fixtures use entirely synthetic candidate information. V2.0 allows the actual career knowledge base to be real user data while still using synthetic data in test fixtures.

### Retained from V1.0

- Deterministic compensation calculations in Python.
- Two-stage inference pipeline with validation gates.
- Pydantic schema validation on all LLM responses.
- Source-referenced AI claims.
- Preserve original input files without modification.
- Fail-closed behavior on API failures.
- Local-first deployment model.
- Human-in-the-loop approval for external submissions.

### Success Metric Shift

V1.0 measured success by alignment score accuracy and assessment report quality. V2.0 measures success by:

- Viable opportunities discovered.
- Applications prepared and approved.
- User effort per application.
- Employer response rates.
- Interview and offer conversion rates.
- Interviews generated per hour of user effort.

Passing test counts and precise synthetic assessment scores are software quality indicators, not primary product success metrics.
