# Testing Strategy

## 1. Overview

Testing prioritises deterministic correctness over coverage of LLM output, since the model is non-deterministic and cannot be trusted for numeric or structural claims.

All test fixtures use entirely synthetic candidate data. No real PII is ever committed to the repository.

```
tests/
├── __init__.py
├── conftest.py            # Shared fixtures (mock API, sample data)
├── unit/                  # Pure logic, no network
│   ├── test_score.py      # Alignment score calculation (advisory)
│   ├── test_eligibility.py # Hard-constraint and mandatory qualification gates
│   ├── test_candidacy.py  # Candidacy band assignment
│   ├── test_validation.py # Pydantic schema validation
│   └── test_gaps.py       # Gap analysis logic
├── integration/           # Multi-module, mocked I/O
│   ├── test_pipeline.py   # Full pipeline with mocked API response
│   ├── test_opportunity.py # Four-dimensional assessment integration
│   └── test_report.py     # Report generation from mock assessment
├── models/                # Schema-specific tests
│   ├── test_profile.py    # CandidateProfile parsing
│   ├── test_assessment.py # QualificationAssessment constraints
│   └── test_opportunity.py # Opportunity status dimensions
└── fixtures/              # Sample files for tests
    ├── sample_profile.yaml
    ├── sample_job.md
    └── sample_assessment.json
```

## 2. Test Pyramid

```
          /\
         /  \        E2E / Acceptance (1-2 tests, MVP)
        /    \
       /------\      Integration (3-5 tests, mocked API)
      /        \
     /----------\    Unit (20+ tests, pure logic)
    /            \
   /--------------\  Schemas & Validation (10+ tests)
```

## 3. Unit Tests

### 3.1 Schema Validation (`test_assessment.py`)

Tests verify that Pydantic schemas enforce all business rules.

| Test Case | Input | Expected |
|---|---|---|
| Valid assessment | Correct JSON shape with stable ID | Passes validation |
| Missing ID | No `id` field | Raises `ValidationError` |
| Invalid status | `status: "GOOD"` | Raises `ValidationError` |
| Empty sources | `MET` with no `sources` | Raises `ValidationError` |
| Extra fields | Additional unknown keys | Raises `ValidationError` (extra: forbid) |
| Unknown mandatory | Status UNKNOWN, category mandatory | Sets `eligibility: "REVIEW_REQUIRED"` |
| Not-met mandatory | Status NOT_MET, category mandatory | Sets `eligibility: "INELIGIBLE"` |
| All met | All qualifications MET | Score computed correctly, `eligibility: "ELIGIBLE"` |

### 3.2 Eligibility and Hard Constraints (`test_eligibility.py`)

Tests verify the four-dimensional assessment gates.

| Test Case | Input | Expected |
|---|---|---|
| Comp below minimum | $150K annual | `hard_constraint_status: "fail"` |
| Comp in preferred range | $190K annual | Positive signal in candidacy band |
| Undisclosed compensation | Compensation null | `hard_constraint_status: "unknown"`, not excluded |
| Mandatory NOT_MET | 1 mandatory NOT_MET | `eligibility: "INELIGIBLE"` |
| Mandatory UNKNOWN | 1 mandatory UNKNOWN, rest MET | `eligibility: "REVIEW_REQUIRED"` |
| All mandatory MET | All mandatory MET, unknowns in preferred | `eligibility: "ELIGIBLE"` |

### 3.3 Score Calculation (`test_score.py`)

Tests verify that alignment scores are computed correctly from known inputs.
Scores are **advisory only** and must not independently determine eligibility.

| Test Case | Input | Expected |
|---|---|---|
| All met | 5 MET, 0 NOT_MET, 0 UNKNOWN | Score = 100% |
| All not met | 0 MET, 5 NOT_MET, 0 UNKNOWN | Score = 0% |
| Mixed | 3 MET, 1 NOT_MET, 1 UNKNOWN | Score = (3/5) * 100 = 60% |
| Mandatory weight | 1 of 2 mandatory NOT_MET | Score penalised proportionally |
| Empty list | 0 qualifications | Score = `None` (undefined) |
| Score ≠ eligibility | High score but mandatory NOT_MET | Eligibility = `INELIGIBLE` |

### 3.4 Candidacy Band Assignment (`test_candidacy.py`)

Tests verify broad band classification.

| Test Case | Input | Expected |
|---|---|---|
| Strong | All mandatory MET, most preferred MET, preferred comp | Band = `strong` |
| Competitive | All mandatory MET, some preferred gaps | Band = `competitive` |
| Stretch | All mandatory MET, few preferred gaps, strong comp | Band = `stretch` |
| Low relevance | Mandatory NOT_MET present | Band = `low_relevance` (ineligible) |
| Review queue | Mandatory UNKNOWN, rest MET | Band assigned but in review queue |

### 3.5 Validation (`test_validation.py`)

| Test Case | Input | Expected |
|---|---|---|
| Valid assessment | Correct JSON shape | Passes Pydantic validation |
| Missing status | No `status` field | Raises `ValidationError` |
| Invalid status | `status: "GOOD"` | Raises `ValidationError` |
| Empty sources | `MET` with no `sources` | Raises `ValidationError` |
| Extra fields | Additional unknown keys | Raises `ValidationError` (extra: forbid) |

### 3.6 Gap Analysis (`test_gaps.py`)

| Test Case | Input | Expected |
|---|---|---|
| UNKNOWN gap | 1 UNKNOWN qualification | Listed in gap summary |
| NOT_MET gap | 1 NOT_MET qualification | Listed with rationale |
| No gaps | All MET | Empty gap summary |

## 4. Integration Tests

All integration tests use a mocked LLM client (no real API calls).

### 4.1 Full Pipeline (`test_pipeline.py`)

| Test | Description |
|---|---|
| Happy path | Mock API returns valid assessment → report written to disk |
| API unreachable | Mock raises connection error → graceful exit |
| Invalid JSON from API | Mock returns non-JSON → retry, then fail with clear message |
| Partial validation failure | Mock returns 8 of 10 qualifications valid → process 8, log 2 failures |

### 4.2 Four-Dimensional Assessment (`test_opportunity.py`)

| Test | Description |
|---|---|
| Comp rejection | Job at $150K → hard constraint fail, not excluded by score |
| Undisclosed comp | No compensation → UNKNOWN status, opportunity retained |
| Mandatory UNKNOWN | One mandatory UNKNOWN → review queue, not auto-rejected |
| Stretch inclusion | All mandatory MET, low preferred → Stretch band, eligible |
| Relocation review | Non-Tacoma location, no remote → requires human review |

### 4.3 Report Generation (`test_report.py`)

| Test | Description |
|---|---|
| Report contains all sections | Score, qualifications, gaps, recommendations, candidacy band present |
| Salary filter applied | Job below min_salary → compensation_fit = MISMATCH |
| Location filter applied | Job location not in preferred → location_fit = PARTIAL_MATCH or MISMATCH |

## 5. Fixture Data

All sample data lives in `tests/fixtures/` and is version-controlled.

Data is entirely synthetic. Names, companies, and identifiers have no real-world correspondence.

### 5.1 Sample Profile (`sample_profile.yaml`)

```yaml
name: "Alex Chen"
email: "alex.chen@test-domain.example"
experiences:
  - company: "NovaTech Solutions"
    title: "Senior Software Engineer"
    responsibilities: ["Designed and implemented data pipelines", "Led migration to cloud infrastructure"]
    achievements: ["Reduced data processing latency by 40%", "Mentored team of 4 junior engineers"]
education:
  - institution: "Georgia Institute of Technology"
    degree: "Master of Science"
    field_of_study: "Computer Science"
skills:
  - name: "Python"
    level: "expert"
  - name: "Data Engineering"
    level: "advanced"
  - name: "SQL"
    level: "advanced"
  - name: "Cloud Infrastructure"
    level: "intermediate"
  - name: "Machine Learning"
    level: "intermediate"
preferences:
  min_salary: 165000
  preferred_min_salary: 185000
  preferred_max_salary: 200000
  preferred_locations:
    - "Remote"
    - "Tacoma, WA"
    - "Seattle, WA"
  remote_allowed: true
```

### 5.2 Sample Job (`sample_job.md`)

```markdown
# Senior Data Engineer — DataFlow Inc.

**Location:** Remote (US)
**Compensation:** $140,000–$170,000

## Mandatory Requirements

- 5+ years of Python programming experience
- Proven experience building ETL pipelines
- Strong SQL skills for data analysis
- Experience with cloud infrastructure (AWS, GCP, or Azure)
- Experience with big data frameworks (Spark, Hadoop)

## Preferred Requirements

- Experience with orchestration tools (Airflow, Prefect)
- Experience with dbt for data transformation
- Experience with containerization (Docker, Kubernetes)
- Experience with data versioning tools
```

### 5.3 Sample Assessment (`sample_assessment.json`)

```json
{
  "job_id": "job-001",
  "job": {
    "source_file": "jobs/inbox/dataflow-sde.md",
    "title": "Senior Data Engineer",
    "company": "DataFlow Inc."
  },
  "qualifications": [
    {"id": "qual-001", "name": "5+ years Python experience", "category": "mandatory", "status": "MET", "rationale": "Candidate has 8 years of Python programming experience across multiple roles.", "sources": ["profile.experiences[0].title", "profile.experiences[1].title"]},
    {"id": "qual-002", "name": "Building ETL pipelines", "category": "mandatory", "status": "MET", "rationale": "Candidate has designed and implemented data pipelines at NovaTech Solutions.", "sources": ["profile.experiences[0].responsibilities[0]"]},
    {"id": "qual-003", "name": "Strong SQL skills", "category": "mandatory", "status": "UNKNOWN", "rationale": "Candidate lists SQL at advanced level but no specific data analysis projects documented.", "sources": ["profile.skills[2]"]},
    {"id": "qual-004", "name": "Cloud infrastructure", "category": "mandatory", "status": "MET", "rationale": "Candidate led migration to cloud infrastructure.", "sources": ["profile.experiences[0].responsibilities[1]"]},
    {"id": "qual-005", "name": "Big data frameworks", "category": "mandatory", "status": "NOT_MET", "rationale": "No documented experience with Spark or Hadoop.", "sources": []},
    {"id": "qual-006", "name": "Orchestration tools", "category": "preferred", "status": "UNKNOWN", "rationale": "No evidence of Airflow or Prefect usage in profile.", "sources": []},
    {"id": "qual-007", "name": "dbt experience", "category": "preferred", "status": "NOT_MET", "rationale": "No evidence of dbt usage in profile.", "sources": []},
    {"id": "qual-008", "name": "Containerization", "category": "preferred", "status": "UNKNOWN", "rationale": "No evidence of Docker or Kubernetes usage in profile.", "sources": []}
  ],
  "hard_constraint_status": "unknown",
  "eligibility": "REVIEW_REQUIRED",
  "alignment_score": {
    "total_weighted_score": 68.75,
    "mandatory_weight": 2.0,
    "preferred_weight": 1.0,
    "confirmed_matches": 3,
    "confirmed_gaps": 2,
    "unknowns": 3,
    "mandatory_confirmed_matches": 2,
    "mandatory_confirmed_gaps": 1,
    "mandatory_unknowns": 1,
    "preferred_confirmed_matches": 1,
    "preferred_confirmed_gaps": 1,
    "preferred_unknowns": 1,
    "eligibility": "REVIEW_REQUIRED"
  },
  "candidacy_band": "stretch"
}
```

## 6. CI / Quality Gates

| Check | Tool | Threshold |
|---|---|---|
| Linting | ruff | 0 violations |
| Type checking | mypy (optional, Phase 2) | 0 errors |
| Unit tests | pytest | 100% pass, ≥ 80% coverage |
| Integration tests | pytest | 100% pass |
| Schema validation | pydantic | All responses validated |
| Security scan | git-ignore check | No PII or secrets committed |
| Fixture validation | pytest synthetic-data check | All fixtures use synthetic data only |
| JSON validity | Benchmarks | ≥ 60% first-attempt JSON match |

**Note:** Passing test counts and precise synthetic assessment scores are software quality indicators, not primary product success metrics. Product success is measured by viable opportunities discovered, applications prepared, interview conversion rates, and offers received.

## 7. Benchmarking the LLM

Since the LLM is non-deterministic, its reliability is tracked over time, not tested per-run.

### 7.1 JSON Reliability Benchmark

1. Send a fixed prompt + context to the model 20 times.
2. Count how many responses parse as valid JSON matching the target Pydantic schema.
3. Record the percentage as `json_reliability_score`.

**Target:** ≥ 70% on first attempt. Below 50% triggers prompt revision.

### 7.2 Qualification Classification Benchmark

1. Manually grade 30 job descriptions with qualification assessments.
2. Compare the model's outputs against the human grades.
3. Calculate accuracy for each status: MET, NOT_MET, UNKNOWN.

**Target:** ≥ 80% accuracy for MET classification; ≥ 70% for UNKNOWN (hardest).

### 7.3 Reporting

Benchmark results are stored as JSON in `benchmarks/YYYY-MM-DD.json`:

```json
{
  "date": "2026-01-15",
  "model": "qwen36",
  "json_reliability": 0.75,
  "qualification_accuracy": {
    "MET": 0.90,
    "NOT_MET": 0.75,
    "UNKNOWN": 0.68
  },
  "notes": "Prompt v2.3 used. Added explicit UNKNOWN instruction."
}
```
