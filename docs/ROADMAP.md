# Roadmap

## Phase 1 — Foundation

**Goal:** Core assessment engine with four-dimensional opportunity evaluation, persistent storage, and actual career knowledge base.

| Milestone | Deliverable | Status |
|---|---|---|
| 1.0 | Local AI infrastructure (inference client, prompt templates) | ✅ Complete |
| 1.1 | Schemas and foundational models (Pydantic, config) | ✅ Complete |
| 1.2 | Existing evaluation pipeline | Functional baseline preserved; integrity verification pending |
| 1.3 | Revised opportunity decision engine (four dimensions, candidacy bands) | ⏳ Pending — V2.1 design approved |
| 1.4 | Actual career knowledge base (real profile schema and loading) | ⏳ Pending |
| 1.5 | Persistent operational storage (SQLite for opportunities, applications, discovery) | ⏳ Pending |

**Exit criteria:** All four assessment dimensions produce correct results; real candidate profile loads and persists; evaluation pipeline runs end-to-end with local inference.

**Preserved from prior work:**
- Structural validation.
- Evidence resolution.
- Conservative uncertainty handling.
- Fail-closed safeguards.
- Compensation screening.
- Existing inference infrastructure.
- Deterministic scoring as an advisory capability.

**Not a development objective:** Continued optimization of precise synthetic qualification scores.

## Phase 2 — Automated Job Discovery

**Goal:** Discover jobs automatically from permitted sources, deduplicate, screen, and surface viable opportunities in a persistent daily queue.

| Milestone | Deliverable |
|---|---|
| 2.0 | Discovery architecture: extensible `DiscoverySource` adapter interface, scheduler, deduplication logic |
| 2.1 | Initial permitted discovery source adapter |
| 2.2 | Additional discovery adapters (as permitted sources become available) |
| 2.3 | Automated screening and prioritization: integrate discovery pipeline with existing four-dimensional assessment |
| 2.4 | Recurring discovery: configurable schedule, source-specific intervals |
| 2.5 | Persistent daily opportunity queue: stored in SQLite, deduplicated, prioritized |

**Exit criteria:** System automatically discovers jobs from at least one source, deduplicates them, screens against configured constraints, and surfaces viable opportunities in a persistent review queue.

## Phase 3 — Application Workflow and Submission

**Goal:** Prepare application materials, present them through dual approval gates, and submit through supported platforms.

| Milestone | Deliverable |
|---|---|
| 3.0 | Application preparation architecture: form population from verified profile data, résumé selection, screening question drafting |
| 3.1 | Existing résumé selection and reusable application answers |
| 3.2 | Batch review and approval: Gate 1 (opportunity) and Gate 2 (final application) implemented |
| 3.3 | Automated form population: `SubmissionAdapter` interface, platform-specific adapters |
| 3.4 | Approved application submission through supported platforms |
| 3.5 | Exception handling and submission verification: unsupported forms, auth challenges, outcome confirmation, duplicate submission prevention |

**Exit criteria:** User can approve opportunities (Gate 1), review and revise complete application packages (Gate 2), and submit approved applications through at least one supported platform with verified outcome recording.

## Phase 4 — Application Management

**Goal:** Track applications end-to-end, monitor employer correspondence, and support interview preparation.

| Milestone | Deliverable |
|---|---|
| 4.1 | Application status tracking: submit, pending, interview, offer, rejected, withdrawn |
| 4.2 | Gmail integration: read-only email tracking for employer correspondence |
| 4.3 | Employer response classification: automated categorization of inbound emails |
| 4.4 | Follow-up and interview tracking: scheduling reminders, follow-up drafts |
| 4.5 | Centralized deployment: single-machine operational deployment |

**Exit criteria:** User can track application status, monitor employer emails, classify responses, and manage follow-ups from a unified CLI interface.

## Phase 5 — Advanced Application Materials

**Goal:** Enhance application materials with job-specific optimisation.

| Milestone | Deliverable |
|---|---|
| 5.1 | Automated résumé tailoring: job-specific résumé generation from profile evidence |
| 5.2 | Conditional cover letter generation: generate when required by employer or strategically valuable |
| 5.3 | Advanced document export: PDF generation, formatting options |
| 5.4 | Interview preparation: generate tailored interview question lists from job requirements |

**Exit criteria:** User can generate tailored résumés and cover letters when the strategic value justifies the manual review effort.

## Phase 6 — Optimization

**Goal:** Improve conversion rates, throughput, and automation breadth.

| Milestone | Deliverable |
|---|---|
| 6.1 | Conversion analytics: application → interview → offer pipeline metrics |
| 6.2 | Search strategy optimization: role-family and location performance tracking |
| 6.3 | Model benchmarking: LLM reliability tracking, prompt iteration measurement |
| 6.4 | Inference throughput optimization: batch processing, caching strategies |
| 6.5 | Additional submission platform support: expanded adapter coverage |

**Exit criteria:** Measurable improvement in interviews per hour of user effort and offer conversion rates, with tracked model reliability above target thresholds.

## Milestone 2.3 Defect Fixes

Production defects identified and resolved during M2.3 deliverable completion:

| Defect | Root Cause | Fix |
|---|---|---|
| Duplicate decisions on identical runs | Fingerprint comparison path did not include policy version; compensation JSON normalization subtle mismatch between reuse check and evaluation pass | Added `_EVALUATION_POLICY_VERSION` to fingerprint inputs; explicit compensation JSON normalization (parse + sorted-keys re-serialize) in both paths |
| Evaluation artifacts not persisted | Only disposition/priority/reasons/flags stored; full stage1 + stage2 results discarded after each run | Added `evaluation_json` column (schema v3 migration); screening pipeline stores stage1 requirements, stage2 assessments, compensation fit, and location fit alongside the decision |
| No policy version invalidation | Decisions under previous policy logic were incorrectly reused after policy changes | Policy version hash embedded in fingerprint; bump `_EVALUATION_POLICY_VERSION` to force re-evaluation |

---

## Deferred Features

The following are explicitly deferred and excluded from the current roadmap:

- Fully autonomous application submission without user approval
- Multi-user architecture
- Web scraping without source approval
- Vector databases (Qdrant)
- Semantic search via embedding similarity
- Dashboard or web UI
- n8n workflow integrations
- Comprehensive analytics dashboards
- Mobile applications
- Autonomous recruiter communications

---

## Historical Roadmap (Superseded)

The V2.0 roadmap is superseded by this V2.1 roadmap. Retained for reference:

- **V2.0 Phase 1 → V2.1 Phase 1:** Retained with updated scope (persistent storage, dual-gate approval architecture).
- **V2.0 Phase 2 (Application Preparation) → V2.1 Phase 3 (Application Workflow and Submission):** Renumbered and repositioned after discovery; demoted résumé tailoring to Phase 5.
- **V2.0 Phase 3 (Automated Job Discovery) → V2.1 Phase 2 (Automated Job Discovery):** Reprioritized as Phase 2 to reflect primary product value.
- **V2.0 Phase 4 (Application Management) → V2.1 Phase 4 (Application Management):** Renumbered; Gmail integration moved here.
- **V2.0 Phase 5 (Optimization) → V2.1 Phase 6 (Optimization):** Renumbered; advanced materials (Phase 5) inserted between management and optimization.
