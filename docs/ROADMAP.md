# Roadmap

## Phase 1 — Foundation

**Goal:** Core assessment engine with four-dimensional opportunity evaluation, persistent storage, and actual career knowledge base.

| Milestone | Deliverable | Status |
|---|---|---|
| 1.0 | Local AI infrastructure (inference client, prompt templates) | ✅ Complete |
| 1.1 | Schemas and foundational models (Pydantic, config) | ✅ Complete |
| 1.2 | Existing evaluation pipeline | Functional baseline pending integrity verification |
| 1.3 | Revised opportunity decision engine (four dimensions, candidacy bands) | ⏳ Pending — V2.0 design approved, not yet implemented |
| 1.4 | Actual career knowledge base (real profile schema and loading) | ⏳ Pending |
| 1.5 | Persistent operational storage (SQLite for opportunities and applications) | ⏳ Pending |

**Exit criteria:** All four assessment dimensions produce correct results for manual jobs; real candidate profile loads and persists.

## Phase 2 — Application Preparation

**Goal:** Generate tailored application materials and assemble complete application packages.

| Milestone | Deliverable |
|---|---|
| 2.1 | Tailored résumé generation (per opportunity) |
| 2.2 | Cover letter generation (conditional) |
| 2.3 | Screening question response generation |
| 2.4 | Application-ready document export |
| 2.5 | Complete application packages (resume + cover letter + supporting docs) |

**Exit criteria:** User can produce a complete, truthful, tailored application package from a single job description and candidate profile.

## Phase 3 — Automated Job Discovery

**Goal:** Discover jobs automatically, deduplicate, and batch-screen.

| Milestone | Deliverable |
|---|---|
| 3.1 | Job source adapters (extensible interface) |
| 3.2 | Initial permitted automated discovery source |
| 3.3 | Role family and location searches (Tacoma area, remote) |
| 3.4 | Deduplication across sources |
| 3.5 | Batch screening against opportunity criteria |
| 3.6 | Recurring discovery (scheduled runs) |

**Exit criteria:** System automatically discovers jobs, deduplicates them, and surfaces viable opportunities in the review queue.

## Phase 4 — Application Management

**Goal:** Manage the application workflow from review through submission.

| Milestone | Deliverable |
|---|---|
| 4.1 | Opportunity queue interface (CLI) |
| 4.2 | Batch review and approval |
| 4.3 | Application status tracking and outcome recording |
| 4.4 | Submission assistance (document download, form data export) |
| 4.5 | Gmail integration (read-only, for tracking correspondence) |
| 4.6 | Centralized Spark deployment |

**Exit criteria:** User can review, approve, track, and manage applications end-to-end from the CLI.

## Phase 5 — Optimization

**Goal:** Improve conversion rates, throughput, and automation.

| Milestone | Deliverable |
|---|---|
| 5.1 | Conversion analytics (application → interview → offer) |
| 5.2 | Role-family performance tracking |
| 5.3 | Candidacy prioritization improvements |
| 5.4 | Model benchmarking |
| 5.5 | Inference throughput optimization |
| 5.6 | Expanded submission automation (with human approval) |

**Exit criteria:** Measurable improvement in interviews per hour of user effort and offer conversion rates.

---

## Deferred Features

The following are explicitly deferred and excluded from the current roadmap:

- Comprehensive model benchmarking (moved to Phase 5.4)
- Precise candidate ranking
- Exhaustive experience-duration engine
- Fully autonomous application submission
- Multi-user architecture
- Advanced analytics dashboards
- Mobile applications
- Autonomous recruiter communications
- Vector databases (Qdrant)
- Semantic search via embedding similarity
- Dashboard or web UI
- n8n workflow integrations

---

## Historical Roadmap (V1.0 — Superseded)

The V1.0 roadmap is superseded by this V2.0 roadmap. Retained for reference:

- **V1 Phase 1:** Focused on a two-stage pipeline producing a single alignment score and Markdown report. V2 replaces this with the four-dimensional assessment model.
- **V1 Phase 2 (Application Tracking):** Merged with Phase 2 (Application Preparation) in V2.0 to keep preparation and tracking together.
- **V1 Phase 3 (Job Discovery):** Included web scraping and Qdrant semantic search. V2.0 replaces these with extensible adapters and structured + semantic hybrid approaches.
- **V1 Phase 4 (Dashboard & Automation):** Removed. No web UI or n8n integration is planned for MVP.
- **V1 Benchmarking:** Moved to Phase 5 in V2.0; no longer a Phase 4 priority.
