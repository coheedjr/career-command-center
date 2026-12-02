# Product Requirements Document — Career Command Center

| Field | Value |
|---|---|
| Version | 1.0 (MVP) |
| Status | Approved — awaiting implementation |
| Owner | Single user |
| Deployment | Local (macOS → DGX Spark ARM64) |

---

## 1. Problem Statement

Job searching involves repetitive manual work: reading descriptions, comparing qualifications, writing tailored application materials, and tracking communications. This effort is mentally taxing and error-prone, especially when applying to many similar roles.

## 2. Product Goals

| # | Goal | Success Metric |
|---|---|---|
| G1 | Reduce time spent on job evaluation | Job assessment report generated in < 2 minutes |
| G2 | Eliminate guesswork on qualification alignment | Every qualification has a clear MET / NOT_MET / UNKNOWN status |
| G3 | Maintain a personal career knowledge base | Profile loads and persists without data loss |
| G4 | Provide traceable, evidence-based recommendations | Every AI claim links to a profile source |

## 3. Scope

### 3.1 In Scope (MVP)

1. Load a structured candidate profile from a local YAML file.
2. Load a job description from a local file.
3. Send an analysis request to the local inference server (vLLM, OpenAI-compatible API).
4. Receive structured qualification assessments as JSON.
5. Validate the returned data against Pydantic schemas.
6. Calculate qualification totals deterministically in Python.
7. Apply compensation and location preferences.
8. Produce a readable job assessment report (Markdown).

### 3.2 Out of Scope (MVP)

- Web scraping for job discovery
- Gmail / email integration
- Dashboard or web UI
- Automated applications or correspondence
- Vector databases (Qdrant) or semantic search
- Scheduling or automation (n8n)
- Multi-user support

### 3.3 Future Phases (see `docs/ROADMAP.md`)

- Phase 2: Automated job discovery (web scraping, RSS, job boards).
- Phase 3: Application tracking and correspondence management (Gmail, SMTP).
- Phase 4: Dashboard and automation integrations.

## 4. Functional Requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-1 | The system SHALL load a candidate profile from a YAML file with fields for work experience, education, skills, certifications, and preferences. | Must |
| FR-2 | The system SHALL load a job description from a Markdown or plain-text file. | Must |
| FR-3 | The system SHALL extract and classify job requirements using a hybrid approach (structured parsing + LLM semantic interpretation). | Must |
| FR-4 | The system SHALL send an analysis request to a local OpenAI-compatible inference server with the candidate profile and job description as context. | Must |
| FR-5 | The system SHALL use a two-stage inference pipeline: (1) extract and classify job requirements, (2) evaluate each requirement against verified candidate information. | Must |
| FR-6 | The system SHALL validate structured output between Stage 1 and Stage 2 before proceeding. | Must |
| FR-7 | The system SHALL receive structured JSON containing qualification assessments (stable ID, name, category, status, rationale, source references). | Must |
| FR-8 | The system SHALL validate all received data against Pydantic schemas before processing. | Must |
| FR-9 | The system SHALL classify every qualification as MET, NOT_MET, or UNKNOWN. | Must |
| FR-10 | MET and NOT_MET classifications require affirmative supporting evidence; UNKNOWN classifications may have no supporting evidence. | Must |
| FR-11 | Missing information must never automatically be classified as NOT_MET. | Must |
| FR-12 | The system SHALL compute alignment scores deterministically (Python) using configurable weighted scoring where mandatory qualifications carry greater importance than preferred. | Must |
| FR-13 | Eligibility shall remain independent of the alignment score. A confirmed NOT_MET mandatory qualification shall not be concealed by a high numerical score. | Must |
| FR-14 | Unknown mandatory qualifications shall trigger a manual-review flag rather than automatic rejection. | Must |
| FR-15 | The system SHALL preserve separate counts for confirmed matches (MET), confirmed gaps (NOT_MET), and unknown qualifications. | Must |
| FR-16 | The system SHALL apply compensation and location preference filters and flags. | Must |
| FR-17 | The system SHALL produce a Markdown report summarising alignment score, qualification breakdown, gaps, and recommendations. | Must |
| FR-18 | The system SHALL tag every AI-generated claim with a source reference to the candidate profile. | Must |
| FR-19 | The system SHALL preserve original input files without modification. | Must |
| FR-20 | Generated local drafts (resumes, cover letters) do not require individual human approval; external submissions and correspondence do. | Must |

## 5. Non-Functional Requirements

| ID | Requirement | Priority |
|---|---|---|
| NFR-1 | All data processing SHALL occur locally. No external inference or data stores in the MVP. | Must |
| NFR-2 | The system SHALL tolerate a single LLM API failure with a clear error message and graceful degradation. | Should |
| NFR-3 | The system SHALL log all LLM interactions and validation errors for debugging. | Should |
| NFR-4 | Profile and job data files SHALL be treated as untrusted input (sanitised before rendering). | Must |
| NFR-5 | The system SHALL preserve original source documents without modification. | Must |
| NFR-6 | The system SHALL deployable to an ARM64 Linux environment (DGX Spark) without changes. | Should |
| NFR-7 | Application code SHALL run with Python 3.11+ and a minimal dependency tree (core stdlib + Pydantic + a single HTTP client). | Should |

## 6. Data Model

See `docs/ARCHITECTURE.md` for the detailed schema. High-level entities:

- **CandidateProfile** — work_experience, education, skills, certifications, preferences
- **JobDescription** — title, company, location, compensation, requirements, qualifications
- **QualificationAssessment** — name, category, status (MET / NOT_MET / UNKNOWN), rationale, sources
- **JobAssessment** — job metadata, alignment score, qualification breakdown, gap analysis, recommendations, report

## 7. MVP Acceptance Criteria

| # | Criterion | Verification |
|---|---|---|
| AC-1 | A YAML profile with at least 2 experiences, 1 education entry, and 5 skills loads without error. | Automated test |
| AC-2 | A Markdown job description in `jobs/inbox/` is parsed and an API request is dispatched. | Integration test |
| AC-3 | The API returns valid JSON; Pydantic validation passes. | Automated test |
| AC-4 | Every qualification in the response has exactly one of MET, NOT_MET, UNKNOWN. | Automated test |
| AC-5 | MET count, NOT_MET count, and alignment score are computed correctly by Python code. | Unit test with known input |
| AC-6 | A Markdown report is written to `jobs/reviewed/` with all required sections. | Integration test |
| AC-7 | No PII or credentials are committed to Git (verified by CI or pre-commit hook). | Automated check |
| AC-8 | The system handles a missing or malformed API response gracefully (no crash). | Integration test |

## 8. Constraints and Assumptions

- The user has a local vLLM instance running on `http://127.0.0.1:18111/v1` (configurable).
- The inference model is Qwen3.6 35B-A3B FP8 (or a compatible replacement).
- The system is single-user; multi-tenancy is not required.
- The LLM is unreliable for arithmetic and aggregation — therefore all numeric totals are computed in Python.
- The LLM is capable of structured JSON output with prompting, but requires schema validation before use.
- Job descriptions may not follow a standard format; the hybrid extraction approach must handle variation.
- Synthetic data only: test fixtures must use entirely synthetic candidate information; no real PII.
- The platform must be compatible with macOS, Windows, and Linux ARM64.
