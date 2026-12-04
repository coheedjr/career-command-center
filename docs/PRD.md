# Product Requirements Document — Career Command Center

| Field | Value |
|---|---|
| Version | 2.1 |
| Status | Approved — awaiting implementation |
| Owner | Single user |
| Deployment | Local (macOS → DGX Spark ARM64) |

---

## 1. Problem Statement

Job searching involves repetitive manual work: reading descriptions, comparing qualifications, writing tailored application materials, and tracking communications. This effort is mentally taxing and error-prone, especially when applying to many similar roles.

Career Command Center is a **productivity and opportunity management platform**. Its primary purpose is to **maximize viable employment opportunities while minimizing the user's manual job search and application workload**.

Detailed candidate ranking, résumé tailoring and cover letter generation are supporting capabilities rather than the primary product objective.

It is **not** primarily a precise candidate-ranking or employer-screening engine.

## 2. Product Priorities

In descending order:

1. **Automated job discovery** — discover as many relevant opportunities as possible without manual effort.
2. **Automated opportunity screening** — evaluate discovered jobs against configured constraints and mandatory qualifications.
3. **Duplicate prevention and persistent job tracking** — deduplicate equivalent postings across sources; retain a persistent opportunity history.
4. **Automated application preparation and submission** — populate forms, select résumés, draft screening responses; submit only after explicit user approval on supported platforms.
5. **Batch review and approval** — present multiple opportunities and prepared applications for efficient user review.
6. **Application tracking and employer response monitoring** — record submission outcomes and classify employer correspondence.
7. **Reusable application answers and résumé selection** — store verified screening responses; select among existing approved résumés.
8. **Advanced résumé tailoring and cover letter generation** — job-specific résumé optimisation and cover letters when required or valuable.
9. **Analytics and inference optimisation** — conversion metrics, model benchmarking, search strategy refinement.

## 3. Product Goals

| # | Goal | Success Metric |
|---|---|---|
| G1 | Maximize viable employment opportunities discovered per day | Viable jobs discovered per day |
| G2 | Minimize manual effort per application | User time saved per application |
| G3 | Improve employment outcomes | Interview conversion rates, offers received |
| G4 | Maintain a personal career knowledge base | Profile loads and persists without data loss |
| G5 | Provide evidence-based opportunity assessment | Every AI claim links to a profile source |

## 4. Approved Business Rules

- Minimum acceptable compensation must be configurable.
- Preferred compensation ranges must be distinct from the hard minimum.
- Undisclosed compensation must not exclude an opportunity.
- Require every employer-mandatory qualification before application approval.
- Confirmed unmet mandatory qualifications prevent application approval.
- Unknown mandatory qualifications retain the opportunity for human review.
- Legitimate equivalent and transferable experience may satisfy requirements where supported.
- Preferred qualification gaps affect prioritization rather than eligibility.
- Include credible stretch opportunities.
- Location, commuting distance and remote-work preferences must be configurable.
- Relocation opportunities require human review.
- Numerical qualification scores are advisory.
- Never fabricate candidate experience, credentials or achievements.
- Require explicit batch approval before application submission.

## 5. Scope

### 5.1 In Scope (MVP)

1. Configurable candidate career knowledge base.
2. Configurable compensation and location preferences.
3. Persistent opportunity storage (SQLite).
4. Manual job ingestion from local files.
5. Automated job discovery from at least one permitted source.
6. Job deduplication.
7. Hard-constraint screening (compensation, location).
8. Mandatory qualification assessment against profile evidence.
9. Opportunity prioritization (bandidity bands, not precise scores).
10. Application queue.
11. Existing résumé selection.
12. Reusable application answers.
13. Batch review and approval (two gates).
14. Application tracking and status management.
15. Local inference through DGX Spark.

### 5.2 Out of Scope (MVP)

- Web scraping without source approval
- Gmail / email integration
- Dashboard or web UI
- Fully autonomous application submission without user approval
- Multi-user architecture
- Advanced analytics dashboards
- Mobile applications
- Autonomous recruiter communications
- Comprehensive model benchmarking
- Precise candidate ranking
- Exhaustive experience-duration engine
- Automated résumé tailoring (deferred to Phase 5)
- Cover letter generation (deferred to Phase 5)

### 5.3 Primary Stretch Scope

- Automated form population using verified candidate data.
- Automated submission of approved applications on supported platforms.
- Submission verification and outcome recording.
- Human exception handling (unsupported forms, authentication challenges).
- Gmail integration for employer correspondence (Phase 4).

### 5.4 Future Phases (see `docs/ROADMAP.md`)

- Phase 3: Application workflow and automated submission.
- Phase 4: Application management (Gmail integration, response classification).
- Phase 5: Advanced application materials (résumé tailoring, cover letters).
- Phase 6: Optimization (analytics, benchmarking, throughput).

## 6. Functional Requirements

### 6.1 Profile and Knowledge Base

| ID | Requirement | Priority |
|---|---|---|
| FR-1 | The system SHALL load a candidate profile with fields for work experience, education, skills, certifications, preferences, and confirmed gaps. | Must |
| FR-2 | The system SHALL preserve original source files without modification. | Must |
| FR-3 | The system SHALL never fabricate candidate qualifications, experience, or achievements. | Must |

### 6.2 Job Discovery

| ID | Requirement | Priority |
|---|---|---|
| FR-4 | The system SHALL support automated job discovery from at least one permitted source via an extensible adapter interface. | Must |
| FR-5 | The system SHALL support manual job ingestion from local files as a secondary workflow. | Must |
| FR-6 | The system SHALL preserve source URLs, original posting text and discovery timestamps. | Must |
| FR-7 | The system SHALL deduplicate equivalent postings across sources. | Must |
| FR-8 | The system SHALL support recurring automated discovery. | Should |
| FR-9 | The system SHALL prevent duplicate applications to the same employer–role combination. | Must |

### 6.3 Screening and Assessment

| ID | Requirement | Priority |
|---|---|---|
| FR-10 | The system SHALL extract and classify job requirements using a hybrid approach (structured parsing + LLM semantic interpretation). | Must |
| FR-11 | The system SHALL send analysis requests to the local inference server (DGX Spark, OpenAI-compatible API). | Must |
| FR-12 | The system SHALL use a two-stage inference pipeline: (1) extract and classify requirements, (2) evaluate against verified candidate information. | Must |
| FR-13 | The system SHALL validate structured output between Stage 1 and Stage 2 before proceeding. | Must |
| FR-14 | The system SHALL receive structured qualification assessments (stable ID, name, category, status, rationale, source references). | Must |
| FR-15 | The system SHALL validate all received data against Pydantic schemas before processing. | Must |
| FR-16 | The system SHALL classify every qualification as MET, NOT_MET, or UNKNOWN. | Must |
| FR-17 | Missing information must never automatically be classified as NOT_MET. | Must |
| FR-18 | The system SHALL separate opportunity assessment into four independent dimensions: hard-constraint status, mandatory qualification status, competitive candidacy priority, and application workflow status. | Must |
| FR-19 | Numerical alignment scores are advisory and must not independently determine application eligibility. | Must |
| FR-20 | The system SHALL use broad candidacy bands: Strong, Competitive, Stretch, Low relevance. | Must |
| FR-21 | The system SHALL preserve uncertainty instead of prematurely excluding opportunities. | Must |
| FR-22 | Undisclosed compensation must not exclude an opportunity. | Must |

### 6.4 Eligibility and Decision Gates

| ID | Requirement | Priority |
|---|---|---|
| FR-23 | All employer-mandatory qualifications must be satisfied before application approval. | Must |
| FR-24 | Confirmed unmet mandatory qualifications prevent application approval. | Must |
| FR-25 | Unknown mandatory qualifications retain the opportunity in a review queue. | Must |
| FR-26 | Equivalent and transferable experience may satisfy requirements when supported by evidence. | Must |
| FR-27 | Preferred qualification gaps affect prioritization, not eligibility. | Must |
| FR-28 | Minimum acceptable compensation is a hard-constraint rejection unless undisclosed. | Must |
| FR-29 | Relocation opportunities require human review. | Must |

### 6.5 Application Preparation and Submission

| ID | Requirement | Priority |
|---|---|---|
| FR-30 | The system SHALL populate employer application forms using verified candidate profile data. | Should |
| FR-31 | The system SHALL select an appropriate existing approved résumé for each application. | Must |
| FR-32 | The system SHALL draft responses to job-specific screening questions using approved career evidence. | Must |
| FR-33 | The system SHALL present completed application packages for human review before submission. | Must |
| FR-34 | The system SHALL bind user approval to the specific job and reviewed application contents. | Must |
| FR-35 | Material changes to application content SHALL invalidate prior submission approval. | Must |
| FR-36 | The system SHALL never accept legal declarations, attestations or consent statements on the user's behalf. | Must |
| FR-37 | The system SHALL submit approved applications through supported and permitted mechanisms only. | Should |
| FR-38 | The system SHALL record submission attempts and verified outcomes. | Should |
| FR-39 | The system SHALL distinguish confirmed submissions from uncertain submission status. | Should |
| FR-40 | Unsupported forms, authentication challenges, CAPTCHA, MFA and unresolved questions SHALL be routed to the user. | Must |
| FR-41 | The system SHALL never bypass platform access restrictions or anti-automation controls. | Must |

### 6.6 Human-in-the-Loop Approval Gates

| ID | Requirement | Priority |
|---|---|---|
| FR-42 | **Gate 1 (Opportunity Approval):** The system SHALL present screened opportunities for batch review. Opportunity approval authorizes preparation only, not external submission. | Must |
| FR-43 | **Gate 2 (Final Application Approval):** The system SHALL present completed application forms, screening responses, selected attachments and declarations for individual human review. Require explicit authorization immediately before submission. | Must |
| FR-44 | The system SHALL never infer final submission approval from earlier opportunity approval. | Must |
| FR-45 | The system SHALL require explicit batch approval before any external application submission. | Must |

### 6.7 Application Workflow

| ID | Requirement | Priority |
|---|---|---|
| FR-46 | The system SHALL support batch application review with explicit approval before submission. | Must |
| FR-47 | The system SHALL track application status and outcomes. | Must |
| FR-48 | The system SHALL preserve original source documents without modification. | Must |
| FR-49 | The system SHALL tag every AI-generated claim with a source reference to the candidate profile. | Must |

### 6.8 Job Ingestion and Assessment (Manual)

| ID | Requirement | Priority |
|---|---|---|
| FR-50 | The system SHALL load job descriptions from Markdown or plain-text files. | Must |
| FR-51 | The system SHALL produce a prioritized opportunity queue from discovery and screening. | Must |
| FR-52 | The system SHALL retain uncertain opportunities for review rather than prematurely rejecting them. | Must |

## 7. Non-Functional Requirements

| ID | Requirement | Priority |
|---|---|---|
| NFR-1 | All data processing SHALL occur locally. No external inference or data stores in the MVP. | Must |
| NFR-2 | The system SHALL tolerate a single LLM API failure with a clear error message and graceful degradation. | Should |
| NFR-3 | The system SHALL log all LLM interactions and validation errors for debugging. | Should |
| NFR-4 | Profile and job data files SHALL be treated as untrusted input (sanitised before rendering). | Must |
| NFR-5 | The system SHALL preserve fail-closed behavior. No production fallback may bypass required validation or user approval. | Must |
| NFR-6 | The system SHALL be deployable to an ARM64 Linux environment (DGX Spark) without changes. | Should |
| NFR-7 | Application code SHALL run with Python 3.11+ and a minimal dependency tree (core stdlib + Pydantic + a single HTTP client). | Should |
| NFR-8 | Application and discovery adapter interfaces SHALL be designed for extensibility. | Must |

## 8. Data Model

See `docs/ARCHITECTURE.md` for the detailed schema. High-level entities:

- **CandidateProfile** — work_experience, education, skills, certifications, confirmed_gaps, preferences
- **JobDescription** — title, company, location, compensation, requirements, qualifications, source metadata
- **Opportunity** — enriched job with hard-constraint status, qualification assessment, candidacy band, workflow status, deduplication key
- **Application** — application state, generated assets, approval status (per gate), outcomes, submission records
- **QualificationAssessment** — name, category, status (MET / NOT_MET / UNKNOWN), rationale, sources
- **DiscoverySource** — adapter interface for automated job discovery
- **SubmissionAdapter** — adapter interface for automated application submission

## 9. Application Materials Strategy

The initial MVP prioritizes discovery and application execution over document generation.

### 9.1 Existing Résumé Selection (MVP)

- Select among existing approved résumés stored in the profile or user directory.
- No automatic résumé tailoring in MVP.

### 9.2 Reusable Application Answers

- Store verified screening question answers.
- Support job-specific screening question drafts derived from profile evidence.

### 9.3 Advanced Résumé Tailoring (Phase 5)

- Job-specific résumé optimisation deferred to Phase 5.

### 9.4 Cover Letters (Phase 5)

- Conditional cover letter generation deferred to Phase 5.

### 9.5 Truthfulness Requirements

Strict truthfulness requirements apply to all employer-facing information. Never fabricate, infer or embellish candidate experience, credentials or achievements.

## 10. MVP Acceptance Criteria

| # | Criterion | Verification |
|---|---|---|
| AC-1 | A candidate profile with real career data loads without error. | Automated test |
| AC-2 | A Markdown job description in `jobs/inbox/` is parsed and an API request is dispatched. | Integration test |
| AC-3 | The API returns valid JSON; Pydantic validation passes. | Automated test |
| AC-4 | Every qualification in the response has exactly one of MET, NOT_MET, UNKNOWN. | Automated test |
| AC-5 | MET count, NOT_MET count are computed correctly by Python code. | Unit test with known input |
| AC-6 | An opportunity is assigned to the correct review queue based on mandatory qualification status. | Integration test |
| AC-7 | A Markdown report is written to `jobs/reviewed/` with all required sections. | Integration test |
| AC-8 | No PII or credentials are committed to Git (verified by CI or pre-commit hook). | Automated check |
| AC-9 | The system handles a missing or malformed API response gracefully (no crash). | Integration test |
| AC-10 | Automated job discovery from at least one permitted source produces opportunities. | Integration test |
| AC-11 | Job deduplication prevents equivalent postings from appearing as separate opportunities. | Integration test |
| AC-12 | Batch review presents both Gate 1 (opportunity) and Gate 2 (final application) approval prompts. | Integration test |
| AC-13 | Two independent approval gates are enforced; opportunity approval does not authorize submission. | Integration test |
| AC-14 | Submission approval is invalidated if material application content changes. | Integration test |

## 11. Constraints and Assumptions

- The user has a local inference server running on DGX Spark (configurable endpoint).
- The system is single-user; multi-tenancy is not required.
- The LLM is unreliable for arithmetic and aggregation — therefore all numeric totals are computed in Python.
- The LLM is capable of structured JSON output with prompting, but requires schema validation before use.
- Job descriptions may not follow a standard format; the hybrid extraction approach must handle variation.
- The platform must be compatible with macOS, Windows, and Linux ARM64.
- Automated submission depends on employer platform capabilities; many platforms will require manual intervention.
- Fully unattended submission without user approval is outside the approved product scope.

---

## A. Historical Notes and Superseded Requirements

### Superseded by V2.1

- **Tailored résumé generation as a "Must" priority** — V2.0 (FR-25) required tailored résumé generation per application. V2.1 demotes advanced résumé tailoring to Phase 5 (secondary). MVP uses existing résumé selection instead.
- **Cover letter generation as a "Must" priority** — V2.0 (FR-26) required cover letters when requested or valuable. V2.1 defers to Phase 5.
- **Product priority ordering** — V2.0 treated application preparation and document generation as the central product goal. V2.1 explicitly prioritizes automated job discovery and opportunity screening as the primary product value.
- **Single approval gate** — V2.0 described batch review and approval as a single gate. V2.1 introduces two independent gates: Gate 1 (opportunity approval for preparation) and Gate 2 (final application approval before submission).
- **Application materials scope** — V2.0 included tailored résumé generation and cover letter generation in MVP. V2.1 replaces these with existing résumé selection and reusable application answers as the MVP baseline.
- **Submission architecture** — V2.0 did not explicitly design a submission adapter interface. V2.1 requires an extensible submission adapter interface from the beginning, even though automated submission is stretch scope.
- **Duplicate prevention emphasis** — V2.0 included deduplication but did not explicitly require persistent duplicate application prevention across sources. V2.1 elevates this to a product priority (priority #3).
- **Application materials and form population** — V2.0 did not explicitly address automated form population, legal declaration handling, submission verification, or human exception routing. V2.1 adds these as explicit requirements.

### Retained from V2.0

- Four-dimensional opportunity assessment (hard constraints, mandatory qualifications, candidacy priority, workflow status).
- Local inference through DGX Spark.
- Two-stage inference pipeline with validation gates.
- Pydantic schema validation on all LLM responses.
- Source-referenced AI claims.
- Preserve original input files without modification.
- Fail-closed behavior on API failures.
- Local-first deployment model.
- Human-in-the-loop approval for external submissions.
- Numerical scores as advisory only.
- Candidates bands (Strong, Competitive, Stretch, Low relevance).
- Compensation and location preference configurability.
- Evidence standards by workflow.
- Privacy and security boundaries.

### Superseded by V2.1 from V2.0 Priority List

| V2.0 Priority | V2.1 Change |
|---|---|
| 4. Tailored résumé generation | Moved to Phase 5 (secondary) |
| 5. Conditional cover letter generation | Moved to Phase 5 (secondary) |
| 6. Application screening question drafts | Now FR-32 (Must, but uses reusable answers) |
| 7. Application-ready document export | Retained, supporting infrastructure |
| Previously: Application Preparation (Phase 2 in roadmap) | Now: Application Workflow and Submission (Phase 3 in roadmap) |

### Product Success Metrics Shift

V2.0 measured success by opportunity discovery and preparation. V2.1 explicitly measures:

- Viable jobs discovered per day.
- Duplicate opportunities prevented.
- Jobs screened automatically.
- Applications prepared automatically.
- Approved applications successfully submitted.
- Manual intervention required per application.
- User time saved.
- Employer response rates.
- Interviews generated.
- Offers received.

Passing test counts and precise synthetic assessment scores remain software quality indicators, not primary product success metrics.
