# Roadmap

## Phase 1 — MVP (Current)

**Goal:** Evaluate a job description against a candidate profile and produce a report.

| Milestone | Deliverable | Status |
|---|---|---|
| 1.1 | Project scaffold, Pydantic schemas, config | Planned |
| 1.2 | Inference client and prompt templates | Planned |
| 1.3 | Qualification extraction (AI) + deterministic scoring | Planned |
| 1.4 | Gap analysis and recommendation engine | Planned |
| 1.5 | Markdown report writer | Planned |
| 1.6 | CLI entry point tying the pipeline together | Planned |
| 1.7 | Test suite (unit + integration) | Planned |
| 1.8 | Acceptance criteria validation | Planned |

**Exit criteria:** All acceptance criteria in `docs/PRD.md` pass.

## Phase 2 — Application Tracking

**Goal:** Track submitted applications and recruitment correspondence.

| Milestone | Deliverable |
|---|---|
| 2.1 | SQLite database schema for applications |
| 2.2 | Application CRUD operations |
| 2.3 | Gmail integration (read-only) for tracking correspondence |
| 2.4 | Application status pipeline (applied → interview → offer) |
| 2.5 | Resume and cover letter generation with human approval gate |

## Phase 3 — Job Discovery

**Goal:** Automatically discover and ingest new job postings.

| Milestone | Deliverable |
|---|---|
| 3.1 | Web scraper for targeted job boards |
| 3.2 | RSS feed ingestion |
| 3.3 | Deduplication against existing job database |
| 3.4 | Semantic job matching using Qdrant (vector similarity) |
| 3.5 | Notification system (email or terminal notification) |

## Phase 4 — Dashboard & Automation

**Goal:** Provide a visual interface and workflow automation.

| Milestone | Deliverable |
|---|---|
| 4.1 | Streamlit dashboard for job portfolio overview |
| 4.2 | n8n workflow integrations |
| 4.3 | Automated report scheduling |
| 4.4 | Multi-profile support (household) |

## Model Benchmarking

Model capability is tracked in `benchmarks/`. The strategy is:

| Benchmark | Purpose | Frequency |
|---|---|---|
| JSON reliability | % of responses matching the Pydantic schema on first attempt | Weekly |
| Qualification accuracy | Accuracy of MET / NOT_MET / UNKNOWN classification against manually graded samples | Monthly |
| Report quality | Human assessment of report usefulness and completeness | Monthly |
| Extraction fidelity | How many job requirements are captured vs. missed | Monthly |

Benchmark results inform prompt iteration and, optionally, model selection.
