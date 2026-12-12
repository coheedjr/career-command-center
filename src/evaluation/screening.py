"""Screening orchestration engine (Milestones 2.2–2.3).

Implements a two-pass screening workflow:
  Pass 1: Assess preliminary relevance and description completeness
           across all stored jobs.
  Pass 2: Prioritize and evaluate jobs that need evaluation,
           processing HIGH_RELEVANCE before POTENTIAL_RELEVANCE.

Key design decisions:
- Reuses the existing validated production evaluation pipeline
  (extract → match → score → decision), not independently
  reconstructing Stage 1 and Stage 2 orchestration.
- Separates operational processing status from opportunity disposition.
- Evaluation reuse via deterministic hashing of material inputs.
- Failed evaluations remain operational failures, not opportunity decisions.
- Stale decisions retained when reevaluation fails.
- --limit caps actual evaluation attempts.
- --job overrides relevance for manual evaluation.
- All stored jobs are retrieved (no 100-record default).
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import Settings
from src.data_dir import database_path, search_preferences_path
from src.evaluation.description import assess_completeness
from src.evaluation.relevance import assess_relevance
from src.inference.client import (
    InferenceClient,
    InferenceError,
    InferenceConnectionError,
    InferenceHTTPError,
    InferenceTimeoutError,
)
from src.loader import load_profile, load_search_preferences
from src.models.evaluation import EvaluationResult
from src.models.job import JobDescription
from src.models.profile import CandidateProfile
from src.models.decision import ReasonCategory
from src.models.screening import (
    CompletenessResult,
    OpportunityListItem,
    RelevanceResult,
    ScreeningJobResult,
    ScreeningSummary,
)
from src.models.search_preferences import SearchPreferences
from src.storage import StorageEngine

logger = logging.getLogger(__name__)


# ── Evaluation Reuse Policy ──────────────────────────────────────────

# Current evaluation policy version — bumped when decision rules change.
# Including this in the fingerprint invalidates stored decisions when
# the policy logic is updated, preventing stale reuses.
_EVALUATION_POLICY_VERSION = "2026.1"


def _compute_evaluation_fingerprint(
    job_title: str,
    job_employer: str,
    job_location: str | None,
    job_work_arrangement: str | None,
    job_description: str,
    job_compensation: str | None,
    profile_hash: str,
    prefs_hash: str,
    policy_version: str = _EVALUATION_POLICY_VERSION,
) -> str:
    """Compute a deterministic fingerprint for evaluation reuse detection.

    Covers material evaluation inputs:
    - Job description text
    - Employer, title, location, work arrangement
    - Available compensation
    - Candidate profile (hash)
    - Resolved search preferences (hash)
    - Decision-policy version (invalidates stale decisions)

    Does NOT include:
    - Rediscovery timestamps
    - Unrelated operational metadata

    Returns a SHA-256 hex digest.
    """
    parts = [
        "eval",
        policy_version,
        job_employer.strip().lower() if job_employer else "",
        job_title.strip().lower() if job_title else "",
        job_location.strip().lower() if job_location else "",
        job_work_arrangement.strip().lower() if job_work_arrangement else "",
        job_description.strip().lower() if job_description else "",
        job_compensation or "",
        profile_hash,
        prefs_hash,
    ]
    payload = "\x00".join(parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _compute_data_hash(data: Any) -> str:
    """Compute a deterministic hash of structured data.

    Uses JSON serialization with sorted keys for determinism.
    """
    serialized = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _evaluate_needs_reuse_check(
    job: dict,
    decisions: list[dict],
    force: bool,
    profile_hash: str,
    prefs_hash: str,
    stored_profile_hash: str | None = None,
    stored_prefs_hash: str | None = None,
) -> bool:
    """Determine if reevaluation is needed.

    Reevaluation is needed when:
    1. --force flag is set
    2. No prior decision exists
    3. Material inputs have changed (fingerprint mismatch)
    4. Previous decision was a failure (auto-retry)

    Returns True if reevaluation IS needed, False if existing evaluation
    can be reused.
    """
    if force:
        return True

    if not decisions:
        return True

    # Check if previous evaluation was a failure
    for decision in decisions:
        if decision.get("opportunity_disposition") == "FAILED":
            return True

    # Check last decision's stored fingerprint
    last_decision = decisions[0]  # Already sorted by timestamp DESC
    stored_decision = last_decision.get("decision_json", {})
    stored_fingerprint = stored_decision.get("evaluation_fingerprint")

    if not stored_fingerprint:
        return True  # No fingerprint stored — needs re-evaluation

    # Normalize compensation_json for deterministic fingerprinting.
    # The raw DB string (insertion-order keys) produces a different hash
    # from the normalized version used when the decision was stored.
    comp_json = job.get("compensation_json")
    if comp_json:
        try:
            comp_json = json.dumps(json.loads(comp_json), sort_keys=True)
        except (json.JSONDecodeError, TypeError):
            comp_json = None

    # Compare fingerprints (uses the single authoritative mechanism)
    current_fingerprint = _compute_evaluation_fingerprint(
        job.get("title", ""),
        job.get("employer", ""),
        job.get("location"),
        job.get("work_arrangement"),
        job.get("original_posting_text", ""),
        comp_json,
        profile_hash,
        prefs_hash,
        _EVALUATION_POLICY_VERSION,
    )

    return current_fingerprint != stored_fingerprint


# ── Screening Orchestration ──────────────────────────────────────────

def _load_profile_data(
    db_path: Path | None,
) -> tuple[CandidateProfile, SearchPreferences, StorageEngine]:
    """Load profile, preferences, and storage engine.

    Raises ValueError if standalone preferences file is present but invalid.
    Falls back to embedded profile preferences only when standalone is absent.
    """
    if db_path is None:
        db_path = database_path()
    storage = StorageEngine(db_path)

    # Load profile
    profile_path = None
    from src.data_dir import profile_path as pp, get_data_dir
    for candidate in ["candidate_profile.yaml", "profile.yaml"]:
        candidate_path = pp()
        if candidate_path.exists():
            profile_path = candidate_path
            break

    if not profile_path:
        try:
            data_dir = get_data_dir()
            profile_dir = data_dir / "profile"
            if profile_dir.exists():
                for f in profile_dir.glob("*.yaml"):
                    profile_path = f
                    break
        except Exception:
            pass

    if not profile_path:
        raise ValueError("Profile file not found. Run 'ccc init' to create a template.")

    profile_data = load_profile(profile_path)
    profile = CandidateProfile.model_validate(profile_data)

    # Load search preferences (authoritative)
    prefs_path = search_preferences_path()
    if not prefs_path.exists():
        raise ValueError(
            "Search preferences file not found. "
            "Run 'ccc init' to create a template."
        )

    # Load standalone preferences (authoritative)
    try:
        prefs = load_search_preferences(prefs_path)
    except (ValueError, FileNotFoundError) as exc:
        raise ValueError(
            f"Invalid standalone search preferences file ({prefs_path}): {exc}. "
            "Please fix the file or remove it to fall back to embedded profile "
            "preferences."
        ) from exc

    return profile, prefs, storage


def _build_opportunity_list(
    storage: StorageEngine,
    results: list[ScreeningJobResult],
) -> list[OpportunityListItem]:
    """Build the opportunity listing from screening results."""
    items: list[OpportunityListItem] = []

    # Collect latest decisions per job from storage
    for result in results:
        decisions = storage.get_decisions_for_job(result.canonical_job_id)

        # Determine disposition and priority from latest valid decision
        disposition = result.disposition or "NEEDS_EVAL"
        priority = result.priority or "UNASSESSED"
        processing_status = result.processing_status or "NEEDS_EVAL"

        # If we have a stored decision, use it
        if decisions:
            latest = decisions[0]
            disposition = latest.get("opportunity_disposition", disposition)
            priority = latest.get("candidacy_priority", priority)
            processing_status = "EVALUATED"
            last_eval = latest.get("evaluation_timestamp")
        else:
            last_eval = None
            # Check evaluation error
            if result.evaluation_error:
                processing_status = "FAILED"
                disposition = "NEEDS_EVAL"
                priority = "UNASSESSED"

        # Handle needs enrichment
        if result.completeness.enrichment_required and not result.disposition:
            processing_status = "NEEDS_ENRICHMENT"

        # Check prior application status
        previously_applied = storage.has_applied_to_job(result.canonical_job_id)

        # Extract qualification gaps and clarification flags
        gaps: list[str] = []
        flags: dict[str, bool] = {}
        comp_str: str | None = None
        if decisions:
            latest = decisions[0]
            reasons = latest.get("reasons", [])
            for reason in reasons:
                if "NOT_MET" in str(reason):
                    gaps.append(reason.get("explanation", ""))
            flags = latest.get("clarification_flags", {})

        # Extract compensation from stored job data
        job_data = storage.get_job_by_id(result.canonical_job_id)
        if job_data and job_data.get("compensation_json"):
            try:
                comp = json.loads(job_data["compensation_json"])
                parts: list[str] = []
                if comp.get("salary_min") and comp.get("salary_max"):
                    parts.append(
                        f"${comp['salary_min']:,}–${comp['salary_max']:,}"
                    )
                if comp.get("currency"):
                    parts.append(comp["currency"])
                comp_str = ", ".join(parts) if parts else None
            except (json.JSONDecodeError, TypeError, KeyError):
                pass

        item = OpportunityListItem(
            canonical_job_id=result.canonical_job_id,
            employer=result.employer,
            title=result.title,
            location=result.location,
            compensation=comp_str,
            disposition=disposition,
            priority=priority,
            processing_status=processing_status,
            qualification_gaps=gaps,
            clarification_flags=flags,
            source_url=result.source_url or result.employer_application_url,
            last_evaluated=last_eval,
            relevance_classification=result.relevance.classification,
            completeness_status=result.completeness.status,
            evaluation_stale=result.evaluation_stale,
            previously_applied=previously_applied,
        )
        items.append(item)

    return items


def _print_opportunity_list(items: list[OpportunityListItem]) -> None:
    """Print the opportunity listing to stdout."""
    if not items:
        print("[ccc opportunities] No opportunities found.")
        return

    print("[ccc opportunities] Opportunity Queue:")
    print(
        f"  {'Job ID':<45} {'Employer':<25} {'Title':<25} "
        f"{'Location':<18} {'Disposition':<14} {'Priority':<14} "
        f"{'Status':<22}"
    )
    print("  " + "-" * 163)

    for item in items:
        job_id = item.canonical_job_id[:42] + "..." if len(item.canonical_job_id) > 45 else item.canonical_job_id
        employer = item.employer[:22] + "..." if len(item.employer) > 25 else item.employer
        title = item.title[:22] + "..." if len(item.title) > 25 else item.title
        location = item.location[:15] + "..." if item.location and len(item.location) > 18 else (item.location or "")
        print(
            f"  {job_id:<45} {employer:<25} {title:<25} "
            f"{location:<18} {item.disposition:<14} "
            f"{item.priority:<14} {item.processing_status or 'NEEDS_EVAL':<22}"
        )


def screen_jobs(
    settings: Settings | None = None,
    *,
    db_path: Path | None = None,
    limit: int | None = None,
    dry_run: bool = False,
    force: bool = False,
    job_id: str | None = None,
) -> tuple[ScreeningSummary, list[ScreeningJobResult]]:
    """Run the screening workflow across stored jobs.

    Two-pass approach:
    1. Assess relevance and completeness for all jobs.
    2. Prioritize and evaluate jobs needing evaluation.

    Args:
        settings: Inference settings (for evaluation pipeline).
        db_path: Path to the SQLite database.
        limit: Maximum evaluation attempts (not relevance screening).
        dry_run: Preview only — no inference, no writes.
        force: Force re-evaluation of all jobs.
        job_id: Screen a specific job by canonical ID.

    Returns:
        Tuple of (ScreeningSummary, list[ScreeningJobResult]).
    """
    summary = ScreeningSummary()
    results: list[ScreeningJobResult] = []

    if db_path is None:
        db_path = database_path()

    # ── Pass 1: Retrieve all jobs and assess relevance/completeness ──

    if dry_run:
        # In dry-run mode, don't initialize or migrate the database.
        # Just check if it exists and report.
        if not db_path.exists():
            print(
                f"[ccc screen] Database not found: {db_path}",
                file=sys.stderr,
            )
            print(
                f"[ccc screen] Run 'ccc db init' to create it before screening.",
                file=sys.stderr,
            )
            return summary, results
        # Check if schema exists (without creating/migrating)
        try:
            test_storage = StorageEngine(db_path)
            status = test_storage.get_status()
            if status.get("schema_version") is None:
                print(
                    f"[ccc screen] Database exists but has no schema. "
                    f"Run 'ccc db init' to initialize it.",
                    file=sys.stderr,
                )
                return summary, results
        except Exception:
            print(
                f"[ccc screen] Database exists but cannot be read. "
                f"Run 'ccc db init' to initialize it.",
                file=sys.stderr,
            )
            return summary, results

        # Load profile and prefs for relevance screening (dry-run still needs prefs)
        try:
            profile, prefs, storage = _load_profile_data(db_path)
        except (ValueError, FileNotFoundError) as exc:
            print(f"[ccc screen] Error: {exc}", file=sys.stderr)
            summary.errors.append(str(exc))
            return summary, results

        profile_hash = _compute_data_hash(profile.model_dump())
        prefs_hash = _compute_data_hash(
            prefs.model_dump(exclude={"discovery_sources"})
        )

        # Get all jobs (no 100 default limit)
        if job_id:
            job = storage.get_job_by_id(job_id)
            if not job:
                print(
                    f"[ccc screen] Job not found: {job_id}",
                    file=sys.stderr,
                )
                summary.errors.append(f"Job not found: {job_id}")
                return summary, results
            jobs = [job]
        else:
            jobs = storage.list_jobs(limit=999999)

        summary.total_jobs = len(jobs)

        # Assess each job
        for job in jobs:
            _assess_and_add_job(
                job, prefs, storage, summary, results
            )

        # Dry-run: print and return
        print("[ccc screen] Dry-run mode — no inference, no persistent writes.")
        print()
        print("  Screening Results:")
        for line in summary.to_output_lines():
            print(line)

        print()
        print("  Evaluation Order (would process):")
        priority_order = {"HIGH_RELEVANCE": 0, "POTENTIAL_RELEVANCE": 1}
        sorted_results = sorted(
            results,
            key=lambda r: (
                priority_order.get(r.relevance.classification, 99),
                r.canonical_job_id,
            ),
        )

        for i, r in enumerate(sorted_results, 1):
            status = r.processing_status or "NEEDS_EVAL"
            reason = ""
            if status == "NEEDS_ENRICHMENT":
                reason = " (needs enrichment)"
            elif status == "DEFERRED":
                reason = " (deferred)"
            elif status == "EVALUATED":
                reason = " (existing evaluation)"
            print(
                f"    {i}. {r.title[:50]} at {r.employer[:20]} "
                f"[{r.relevance.classification}] → {status}{reason}"
            )

        print()
        print("  Deferral Reasons:")
        for r in sorted_results:
            if r.completeness.enrichment_required:
                print(f"    - {r.title}: {r.completeness.notes}")
            elif r.relevance.classification == "LOW_RELEVANCE":
                print(
                    f"    - {r.title}: {', '.join(r.relevance.reasons)}"
                )

        return summary, results

    # ── Non-dry-run: Initialize database and load profile ──────────

    storage = StorageEngine(db_path)
    storage.initialize()

    try:
        profile, prefs, storage = _load_profile_data(db_path)
    except (ValueError, FileNotFoundError) as exc:
        print(f"[ccc screen] Error: {exc}", file=sys.stderr)
        summary.errors.append(str(exc))
        return summary, results

    profile_hash = _compute_data_hash(profile.model_dump())
    prefs_hash = _compute_data_hash(
        prefs.model_dump(exclude={"discovery_sources"})
    )

    # Get all jobs
    if job_id:
        job = storage.get_job_by_id(job_id)
        if not job:
            print(
                f"[ccc screen] Job not found: {job_id}",
                file=sys.stderr,
            )
            summary.errors.append(f"Job not found: {job_id}")
            return summary, results
        jobs = [job]
    else:
        jobs = storage.list_jobs(limit=999999)

    summary.total_jobs = len(jobs)

    for job in jobs:
        _assess_and_add_job(
            job, prefs, storage, summary, results
        )

    # ── Pass 2: Prioritize and evaluate ────────────────────────────

    priority_order = {"HIGH_RELEVANCE": 0, "POTENTIAL_RELEVANCE": 1}
    sorted_results = sorted(
        results,
        key=lambda r: (
            priority_order.get(r.relevance.classification, 99),
            r.canonical_job_id,
        ),
    )

    # Filter to jobs that need evaluation
    jobs_to_evaluate: list[ScreeningJobResult] = []
    for idx, r in enumerate(sorted_results):
        # --job override: skip non-target jobs.
        if job_id and r.canonical_job_id != job_id:
            continue

        # Block genuinely incomplete jobs (needs enrichment).
        if r.completeness.enrichment_required and r.completeness.status not in ("COMPLETE",):
            continue

        # For --job: allow re-evaluation of LOW_RELEVANCE/DEFERRED jobs
        # (bypasses relevance deferral).  For all jobs: respect
        # fingerprint-based reuse when already EVALUATED.
        if r.processing_status == "EVALUATED" and not force:
            stored_job = storage.get_job_by_id(r.canonical_job_id) or {}
            if not _evaluate_needs_reuse_check(
                {
                    "title": r.title,
                    "employer": r.employer,
                    "location": r.location,
                    "work_arrangement": r.work_arrangement,
                    "original_posting_text": stored_job.get("original_posting_text", ""),
                    "compensation_json": stored_job.get("compensation_json"),
                },
                storage.get_decisions_for_job(r.canonical_job_id),
                force=force,
                profile_hash=profile_hash,
                prefs_hash=prefs_hash,
            ):
                continue
        elif r.processing_status in ("NEEDS_ENRICHMENT", "DEFERRED") and (
            not job_id or r.canonical_job_id != job_id
        ):
            continue

        jobs_to_evaluate.append(r)

    # Apply limit
    if limit is not None and limit > 0:
        jobs_to_evaluate = jobs_to_evaluate[:limit]

    # Build canonical_job_id → results-index map for result propagation
    result_index_map: dict[str, int] = {
        r.canonical_job_id: i for i, r in enumerate(results)
    }

    # Run evaluation
    if settings and jobs_to_evaluate:
        _run_evaluation_pass(
            jobs_to_evaluate, storage, profile, prefs,
            summary, db_path, settings, results, result_index_map,
        )
    else:
        summary.evaluations_skipped = len(jobs_to_evaluate)

    return summary, results


def _assess_and_add_job(
    job: dict,
    prefs: SearchPreferences,
    storage: StorageEngine,
    summary: ScreeningSummary,
    results: list[ScreeningJobResult],
) -> None:
    """Assess a single job and add it to results."""
    title = job.get("title", "Unknown")
    employer = job.get("employer", "Unknown")
    location = job.get("location")
    work_arrangement = job.get("work_arrangement")
    source_text = job.get("original_posting_text", "")
    content_fp = job.get("content_fingerprint")
    canon_id = job["canonical_id"]

    # Get sources for URLs
    sources = storage.get_sources_for_job(canon_id)
    source_url = None
    app_url = None
    if sources:
        for src in sources:
            if src.get("original_source_url"):
                source_url = src["original_source_url"]
            if src.get("employer_application_url"):
                app_url = src["employer_application_url"]

    # Assess relevance
    relevance = assess_relevance(title, source_text, preferences=prefs)

    # Assess completeness
    from src.evaluation.description import _extract_requirements_from_text
    req_lines = _extract_requirements_from_text(source_text) if source_text else []
    requirements = [
        {"name": line, "description": line, "category": "mandatory"}
        for line in req_lines
    ] if req_lines else None
    completeness = assess_completeness(source_text, title=title, requirements=requirements)

    # Classify processing status
    if completeness.enrichment_required:
        processing_status = "NEEDS_ENRICHMENT"
        summary.evaluations_deferred += 1
    elif relevance.classification == "LOW_RELEVANCE":
        processing_status = "DEFERRED"
        summary.evaluations_deferred += 1
    else:
        processing_status = "NEEDS_EVAL"

    # Count relevance
    if relevance.classification == "HIGH_RELEVANCE":
        summary.high_relevance += 1
    elif relevance.classification == "POTENTIAL_RELEVANCE":
        summary.potential_relevance += 1
    elif relevance.classification == "LOW_RELEVANCE":
        summary.low_relevance += 1
    else:
        summary.unassessed += 1

    # Get prior decisions — needed both for status override and
    # for reuse checking in the main evaluation loop.
    decisions = storage.get_decisions_for_job(canon_id)
    last_decision = decisions[0] if decisions else None

    # If a valid prior decision exists, mark as EVALUATED so the reuse
    # check in the main evaluation loop can skip redundant inference.
    if last_decision and last_decision.get("opportunity_disposition") not in (
        "FAILED",
        None,
    ):
        processing_status = "EVALUATED"

    # Build result (all fields via constructor — StrictModel is frozen)
    result = ScreeningJobResult(
        canonical_job_id=canon_id,
        employer=employer,
        title=title,
        location=location,
        work_arrangement=work_arrangement,
        source_url=source_url,
        employer_application_url=app_url,
        relevance=relevance,
        completeness=completeness,
        disposition=last_decision.get("opportunity_disposition")
            if last_decision else None,
        priority=last_decision.get("candidacy_priority")
            if last_decision else None,
        processing_status=processing_status,
        evaluation_error=None,
        content_fingerprint=content_fp,
        last_evaluated=last_decision.get("evaluation_timestamp")
            if last_decision else None,
        evaluation_stale=False,
    )
    results.append(result)


def _run_evaluation_pass(
    jobs_to_evaluate: list[ScreeningJobResult],
    storage: StorageEngine,
    profile: CandidateProfile,
    prefs: SearchPreferences,
    summary: ScreeningSummary,
    db_path: Path,
    settings: Settings | None = None,
    results: list[ScreeningJobResult] | None = None,
    result_index_map: dict[str, int] | None = None,
) -> None:
    """Run the AI evaluation pass on filtered jobs.

    Uses the provided settings so that the caller's configured
    local endpoint, model, timeouts, and budgets are honoured.
    No cloud fallback is introduced.
    """
    # Track updated results by canonical_job_id for propagation back
    # to the results list (indices in jobs_to_evaluate do not match
    # the original sorted_results, which was re-indexed after sorting).
    updates: dict[str, ScreeningJobResult] = {}

    try:
        from src.evaluation.extract import extract_requirements
        from src.evaluation.match import match_qualifications
        from src.evaluation.score import (
            calculate_alignment_score,
            compute_eligibility,
            compute_compensation_fit,
            compute_location_fit,
        )
        from src.evaluation.decision import evaluate_opportunity
        from src.inference.client import InferenceClient
        from src.models.job import Compensation

        with InferenceClient(settings) as client:
            for idx, result in enumerate(jobs_to_evaluate):
                print(
                    f"[ccc screen] Evaluating {idx+1}/{len(jobs_to_evaluate)}: "
                    f"{result.title} at {result.employer}"
                )

                try:
                    previously_applied = storage.has_applied_to_job(
                        result.canonical_job_id
                    )

                    if previously_applied and not result.disposition:
                        decision = evaluate_opportunity(
                            assessments=[],
                            previously_applied=True,
                        )
                        decision_data = decision.model_dump()

                        # Compute fingerprint for reuse detection
                        profile_hash = _compute_data_hash(profile.model_dump())
                        prefs_hash = _compute_data_hash(
                            prefs.model_dump(exclude={"discovery_sources"})
                        )
                        eval_fp = _compute_evaluation_fingerprint(
                            result.title,
                            result.employer,
                            result.location,
                            result.work_arrangement,
                            "",  # no source text for pre-applied
                            None,  # no compensation
                            profile_hash,
                            prefs_hash,
                            _EVALUATION_POLICY_VERSION,
                        )
                        decision_data["evaluation_fingerprint"] = eval_fp

                        # Minimal evaluation artifacts for audit
                        decision_data["evaluation_json"] = {
                            "stage1": {"requirements": []},
                            "stage2": {"assessments": []},
                            "reason": "previously_applied",
                        }

                        storage.store_decision(
                            decision_data,
                            canonical_job_id=result.canonical_job_id,
                        )
                        updated = ScreeningJobResult(
                            canonical_job_id=result.canonical_job_id,
                            employer=result.employer,
                            title=result.title,
                            location=result.location,
                            work_arrangement=result.work_arrangement,
                            source_url=result.source_url,
                            employer_application_url=result.employer_application_url,
                            relevance=result.relevance,
                            completeness=result.completeness,
                            disposition=decision.opportunity_disposition,
                            priority=decision.candidacy_priority,
                            processing_status="EVALUATED",
                            evaluation_error=None,
                            content_fingerprint=result.content_fingerprint,
                            last_evaluated=datetime.now(timezone.utc).isoformat(),
                            evaluation_stale=False,
                        )
                        updates[result.canonical_job_id] = updated
                        summary.decisions_stored += 1
                        print(
                            f"  → {decision.opportunity_disposition} "
                            f"({decision.candidacy_priority}) — already applied"
                        )
                        continue

                    # Load job data for compensation and description
                    job_data = storage.get_job_by_id(
                        result.canonical_job_id
                    ) or {}

                    # Normalize compensation JSON for deterministic
                    # fingerprinting (must match reuse check).
                    comp_raw = job_data.get("compensation_json")
                    comp_json = (
                        json.loads(comp_raw) if comp_raw else None
                    )
                    comp_normalized = (
                        json.dumps(comp_json, sort_keys=True)
                        if comp_json
                        else None
                    )

                    job_comp = (
                        Compensation(**comp_json)
                        if comp_json else None
                    )

                    # Use the actual stored description for Stage 1
                    source_text = (
                        job_data.get("original_posting_text", "")
                        or job_data.get("original_source_url", "")
                        or result.employer_application_url
                        or ""
                    )

                    job_model = JobDescription(
                        source_file="database",
                        source_text=source_text,
                        title=result.title,
                        company=result.employer,
                        location=result.location,
                        work_arrangement=result.work_arrangement,
                        compensation=job_comp,
                        requirements=[],
                    )

                    print("  → Stage 1: Extracting requirements...")
                    stage1, raw_stage1 = extract_requirements(
                        job_model, client
                    )

                    # Resolve compensation: structured source > extracted > none.
                    resolved_comp = job_comp
                    if resolved_comp is None:
                        comp_raw = raw_stage1.get("compensation")
                        if comp_raw:
                            try:
                                comp_dict = (
                                    comp_raw
                                    if isinstance(comp_raw, dict)
                                    else json.loads(comp_raw)
                                )
                                resolved_comp = Compensation(**comp_dict)
                            except (json.JSONDecodeError, Exception):
                                pass

                    # Resolve location and work arrangement from extraction
                    # when the structured DB source is absent.
                    resolved_location = result.location
                    if not resolved_location:
                        resolved_location = stage1.location

                    resolved_work_arrangement = result.work_arrangement
                    if not resolved_work_arrangement:
                        resolved_work_arrangement = stage1.work_arrangement

                    print("  → Stage 2: Matching qualifications...")
                    stage2 = match_qualifications(
                        profile, stage1, client
                    )

                    assessments = stage2.assessments

                    # Deterministic scoring
                    calculate_alignment_score(
                        assessments,
                        mandatory_weight=settings.mandatory_weight,
                        preferred_weight=settings.preferred_weight,
                    )

                    # Opportunity decision — use standalone prefs (authoritative)
                    decision = evaluate_opportunity(
                        assessments=assessments,
                        compensation=resolved_comp,
                        job_location=resolved_location,
                        work_arrangement=resolved_work_arrangement,
                        min_salary=prefs.min_salary,
                        remote_allowed=prefs.remote_allowed,
                        relocation_intended=prefs.relocation_intended,
                        previously_applied=previously_applied,
                        preferred_locations=prefs.preferred_locations,
                    )

                    # Store decision with evaluation fingerprint
                    decision_data = decision.model_dump()
                    eval_fp = _compute_evaluation_fingerprint(
                        result.title,
                        result.employer,
                        result.location,
                        result.work_arrangement,
                        source_text,
                        comp_normalized,
                        _compute_data_hash(profile.model_dump()),
                        _compute_data_hash(
                            prefs.model_dump(exclude={"discovery_sources"})
                        ),
                        _EVALUATION_POLICY_VERSION,
                    )
                    decision_data["evaluation_fingerprint"] = eval_fp

                    # Persist full evaluation artifacts alongside the decision
                    # so downstream tools can reconstruct the assessment
                    # without recomputing (screenshots, audit, etc.).
                    eval_artifacts = {
                        "stage1": {
                            "title": stage1.title,
                            "company": stage1.company,
                            "location": stage1.location,
                            "work_arrangement": stage1.work_arrangement,
                            "requirements": stage1.requirements,
                        },
                        "stage2": {
                            "assessments": stage2.assessments,
                        },
                        "compensation": {
                            "fit_status": decision.clarification_flags.get(
                                "compensation_verified", "UNKNOWN"
                            ),
                            "details": [
                                r.explanation
                                for r in decision.reasons
                                if r.category == ReasonCategory.COMPENSATION
                            ],
                        },
                        "location": {
                            "fit_status": decision.clarification_flags.get(
                                "location_verified", "UNKNOWN"
                            ),
                            "details": [
                                r.explanation
                                for r in decision.reasons
                                if r.category == ReasonCategory.LOCATION
                            ],
                        },
                    }
                    decision_data["evaluation_json"] = eval_artifacts

                    storage.store_decision(
                        decision_data,
                        canonical_job_id=result.canonical_job_id,
                    )

                    updated = ScreeningJobResult(
                        canonical_job_id=result.canonical_job_id,
                        employer=result.employer,
                        title=result.title,
                        location=resolved_location,
                        work_arrangement=resolved_work_arrangement,
                        source_url=result.source_url,
                        employer_application_url=result.employer_application_url,
                        relevance=result.relevance,
                        completeness=result.completeness,
                        disposition=decision.opportunity_disposition,
                        priority=decision.candidacy_priority,
                        processing_status="EVALUATED",
                        evaluation_error=None,
                        content_fingerprint=result.content_fingerprint,
                        last_evaluated=datetime.now(timezone.utc).isoformat(),
                        evaluation_stale=False,
                    )

                    updates[result.canonical_job_id] = updated
                    summary.decisions_stored += 1
                    summary.evaluations_run += 1

                    print(
                        f"  → {decision.opportunity_disposition} "
                        f"({decision.candidacy_priority})"
                    )

                except InferenceError as exc:
                    logger.warning(
                        "Evaluation failed for %s: %s",
                        result.canonical_job_id, exc,
                    )
                    updated = ScreeningJobResult(
                        canonical_job_id=result.canonical_job_id,
                        employer=result.employer,
                        title=result.title,
                        location=result.location,
                        work_arrangement=result.work_arrangement,
                        source_url=result.source_url,
                        employer_application_url=result.employer_application_url,
                        relevance=result.relevance,
                        completeness=result.completeness,
                        disposition=result.disposition,
                        priority=result.priority,
                        processing_status="FAILED",
                        evaluation_error=str(exc),
                        content_fingerprint=result.content_fingerprint,
                        last_evaluated=result.last_evaluated,
                        evaluation_stale=result.evaluation_stale or bool(result.disposition),
                    )
                    updates[result.canonical_job_id] = updated
                    summary.evaluations_failed += 1
                    print(
                        f"  → Evaluation FAILED (operational failure): {exc}",
                        file=sys.stderr,
                    )
                except Exception as exc:
                    logger.warning(
                        "Unexpected error evaluating %s: %s",
                        result.canonical_job_id, exc,
                    )
                    updated = ScreeningJobResult(
                        canonical_job_id=result.canonical_job_id,
                        employer=result.employer,
                        title=result.title,
                        location=result.location,
                        work_arrangement=result.work_arrangement,
                        source_url=result.source_url,
                        employer_application_url=result.employer_application_url,
                        relevance=result.relevance,
                        completeness=result.completeness,
                        disposition=result.disposition,
                        priority=result.priority,
                        processing_status="FAILED",
                        evaluation_error=str(exc),
                        content_fingerprint=result.content_fingerprint,
                        last_evaluated=result.last_evaluated,
                        evaluation_stale=result.evaluation_stale or bool(result.disposition),
                    )
                    updates[result.canonical_job_id] = updated
                    summary.evaluations_failed += 1
                    print(
                        f"  → Unexpected error: {exc}",
                        file=sys.stderr,
                    )

        # Propagate updates back to the actual results list
        # (jobs_to_evaluate is a sorted sub-list; indices don't match
        #  the original results list, so we use canonical_job_id).
        for canon_id, updated in updates.items():
            if results is not None and result_index_map is not None:
                pos = result_index_map.get(canon_id)
                if pos is not None:
                    results[pos] = updated
                # If pos is None, the job was not in results
                # (shouldn't happen in normal flow).

    except (InferenceConnectionError, InferenceHTTPError,
            InferenceTimeoutError) as exc:
        logger.error("Inference connection failed: %s", exc)
        summary.errors.append(str(exc))
        print(f"[ccc screen] Inference connection failed: {exc}",
              file=sys.stderr)
    except Exception as exc:
        logger.error("Screening pipeline error: %s", exc)
        summary.errors.append(str(exc))
        print(f"[ccc screen] Error: {exc}", file=sys.stderr)


def list_opportunities(
    db_path: Path | None = None,
    disposition: str | None = None,
    limit: int | None = None,
) -> list[OpportunityListItem]:
    """List opportunities from stored screening results."""
    if db_path is None:
        db_path = database_path()

    storage = StorageEngine(db_path)
    jobs = storage.list_jobs(limit=999999)

    items: list[ScreeningJobResult] = []
    for job in jobs:
        decisions = storage.get_decisions_for_job(job["canonical_id"])
        latest = decisions[0] if decisions else None

        result = ScreeningJobResult(
            canonical_job_id=job["canonical_id"],
            employer=job.get("employer", "Unknown"),
            title=job.get("title", "Unknown"),
            location=job.get("location"),
            work_arrangement=job.get("work_arrangement"),
            source_url=None,
            employer_application_url=None,
            relevance=RelevanceResult(
                classification="UNASSESSED",
                reasons=["Listed from storage"],
            ),
            completeness=CompletenessResult(
                status="UNASSESSED",
                notes="Listed from storage",
            ),
            disposition=latest.get("opportunity_disposition")
                if latest else None,
            priority=latest.get("candidacy_priority")
                if latest else None,
            last_evaluated=latest.get("evaluation_timestamp")
                if latest else None,
        )
        items.append(result)

    opp_items = _build_opportunity_list(storage, items)

    if disposition:
        opp_items = [
            item for item in opp_items
            if item.disposition == disposition.upper()
        ]

    if limit is not None and limit > 0:
        opp_items = opp_items[:limit]

    return opp_items
