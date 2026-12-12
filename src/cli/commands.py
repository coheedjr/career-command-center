"""CLI subcommands for data directory, profile, preferences, and database management.

Implements:
  - init: Create private data directory and template files
  - validate: Check profile and preferences without inference
  - info: Display readiness summary
  - db init: Initialize the SQLite database
  - db status: Show database status and record counts
  - db list: List stored jobs
  - db show: Show details for a specific job
  - db import: Import a synthetic job fixture into persistent storage
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from src.data_dir import (
    get_data_dir,
    initialize_data_dir,
    get_data_dir_strict,
    profile_path,
    search_preferences_path,
    jobs_dir,
    jobs_reviewed_dir,
    reports_dir,
    applications_dir,
    resumes_dir,
    database_path,
)
from src.loader import load_profile
from src.models.profile import CandidateProfile
from src.models.search_preferences import SearchPreferences
from src.discovery.engine import discover_jobs


def _handle_init(args: argparse.Namespace) -> int:
    """Initialize the private data directory and template files.

    Safe to repeat — existing files are preserved unless --overwrite.
    When --overwrite is used, a recoverable backup is created.
    Requires --confirm to prevent accidental profile overwrite.
    """
    data_dir = Path(args.data_dir).resolve() if args.data_dir else None
    overwrite = args.overwrite
    confirm = args.confirm if hasattr(args, "confirm") and args.confirm else False

    if overwrite and not confirm:
        print(
            "[ccc init] Profile file exists and --overwrite is set. "
            "Use --confirm to allow overwriting with a backup.",
            file=sys.stderr,
        )
        return 1

    try:
        result = initialize_data_dir(
            data_dir=data_dir, overwrite=overwrite, confirm=confirm
        )
    except ValueError as exc:
        print(f"[ccc init] Error: {exc}", file=sys.stderr)
        return 1

    print(f"[ccc init] Data directory: {result['data_dir']}")
    print(f"[ccc init] Subdirectories created ({len(result['created_dirs'])}):")
    for d in result["created_dirs"]:
        print(f"       {d}")
    print(f"[ccc init] Files created/updated ({len(result['updated_files'])}):")
    for f in result["updated_files"]:
        print(f"       {f}")
    if result.get("backed_up_files"):
        print(f"[ccc init] Backed up files ({len(result['backed_up_files'])}):")
        for f in result["backed_up_files"]:
            print(f"       {f}")
    print("[ccc init] Initialisation complete.")
    return 0


def _handle_validate(args: argparse.Namespace) -> int:
    """Validate the configured profile and preferences.

    No inference calls are made — only schema validation and structural checks.
    """
    errors: list[str] = []
    warnings: list[str] = []
    info_lines: list[str] = []

    # ── 1. Data directory ─────────────────────────────────────────────
    try:
        data_dir = get_data_dir_strict()
        info_lines.append(f"  Data directory: {data_dir}")
    except FileNotFoundError as exc:
        errors.append(f"Data directory not initialised: {exc}")
        info_lines.append(f"  Data directory: NOT INITIALISED")
        info_lines.append(f"  Run 'ccc init' to create it.")

        # If data directory is missing, we cannot check further files
        _print_readiness_summary(info_lines, warnings, errors)
        return 1

    # ── 2. Profile ────────────────────────────────────────────────────
    profile_file = profile_path()
    if not profile_file.exists():
        errors.append(f"Profile file not found: {profile_file}")
        info_lines.append(f"  Profile: MISSING")
    else:
        info_lines.append(f"  Profile: {profile_file}")
        try:
            profile_data = load_profile(profile_file)
            profile = CandidateProfile.model_validate(profile_data)
            info_lines.append(f"    Status: VALID (Pydantic)")
            info_lines.append(f"    Experiences: {len(profile.experiences)}")
            info_lines.append(f"    Education: {len(profile.education)}")
            info_lines.append(f"    Skills: {len(profile.skills)}")
            if profile.certifications:
                info_lines.append(f"    Certifications: {len(profile.certifications)}")
            else:
                warnings.append("No certifications in profile (optional)")
            if profile.confirmed_gaps:
                info_lines.append(f"    Confirmed gaps: {len(profile.confirmed_gaps)}")
            else:
                info_lines.append(f"    Confirmed gaps: none")
        except FileNotFoundError:
            errors.append(f"Profile file not found: {profile_file}")
        except yaml.YAMLError as exc:
            errors.append(f"Profile YAML error: {exc}")
        except Exception as exc:
            errors.append(f"Profile validation error: {exc}")

    # ── 3. Search Preferences ─────────────────────────────────────────
    prefs_file = search_preferences_path()
    if not prefs_file.exists():
        errors.append(f"Search preferences not found: {prefs_file}")
        info_lines.append(f"  Search preferences: MISSING")
    else:
        info_lines.append(f"  Search preferences: {prefs_file}")
        try:
            with open(prefs_file, encoding="utf-8") as f:
                prefs_data = yaml.safe_load(f) or {}
            if isinstance(prefs_data, dict):
                prefs = SearchPreferences.model_validate(prefs_data)
                info_lines.append(f"    Status: VALID (Pydantic)")
                if prefs.role_families:
                    info_lines.append(
                        f"    Role families: {', '.join(prefs.role_families)}"
                    )
                if prefs.job_titles:
                    info_lines.append(
                        f"    Job titles: {', '.join(prefs.job_titles)}"
                    )
                if prefs.search_keywords:
                    info_lines.append(
                        f"    Search keywords: {len(prefs.search_keywords)}"
                    )
                if prefs.excluded_keywords:
                    info_lines.append(
                        f"    Excluded keywords: {', '.join(prefs.excluded_keywords)}"
                    )
                if prefs.preferred_industries:
                    info_lines.append(
                        f"    Industries: {', '.join(prefs.preferred_industries)}"
                    )
                if prefs.min_salary is not None:
                    info_lines.append(
                        f"    Min salary: ${prefs.min_salary:,}"
                    )
                if prefs.target_max_salary is not None:
                    info_lines.append(
                        f"    Target max: ${prefs.target_max_salary:,}"
                    )
                if prefs.preferred_locations:
                    info_lines.append(
                        f"    Preferred locations: "
                        f"{', '.join(prefs.preferred_locations)}"
                    )
                info_lines.append(
                    f"    Remote allowed: {prefs.remote_allowed}"
                )
                info_lines.append(
                    f"    Relocation intended: {prefs.relocation_intended}"
                )
            else:
                errors.append(
                    "Search preferences must be a YAML mapping, "
                    f"got {type(prefs_data).__name__}"
                )
        except yaml.YAMLError as exc:
            errors.append(f"Search preferences YAML error: {exc}")
        except Exception as exc:
            errors.append(f"Search preferences validation error: {exc}")

    # ── 4. Directories ────────────────────────────────────────────────
    dir_map = {
        "jobs": jobs_dir(),
        "jobs/reviewed": jobs_reviewed_dir(),
        "reports": reports_dir(),
        "applications": applications_dir(),
        "resumes": resumes_dir(),
    }
    for name, dir_path in dir_map.items():
        exists = dir_path.is_dir()
        status = "EXISTS" if exists else "NOT YET CREATED"
        info_lines.append(f"  {name}: {status}")
        if exists:
            count = len(list(dir_path.iterdir()))
            info_lines.append(f"    Entries: {count}")

    _print_readiness_summary(info_lines, warnings, errors)

    if errors:
        return 1
    return 0


def _handle_info(args: argparse.Namespace) -> int:
    """Display a concise readiness summary."""
    data_dir = get_data_dir()
    ready = data_dir.is_dir()

    lines = [
        "[ccc info] Career Command Center — Readiness Summary",
        "",
        f"  Data directory: {data_dir}",
        f"  Ready: {'Yes' if ready else 'No'}",
        "",
    ]

    if not ready:
        lines.append(
            "  Run 'ccc init' to create the data directory and templates."
        )
    else:
        # Check profile
        profile_file = profile_path()
        if profile_file.exists():
            lines.append(f"  Profile: {profile_file}")
        else:
            lines.append("  Profile: NOT CONFIGURED")
            lines.append("    Run 'ccc init' to create a template.")

        # Check search preferences
        prefs_file = search_preferences_path()
        if prefs_file.exists():
            lines.append(f"  Search preferences: {prefs_file}")
        else:
            lines.append("  Search preferences: NOT CONFIGURED")
            lines.append("    Run 'ccc init' to create a template.")

        # Check jobs directory
        jobs = jobs_dir()
        if jobs.is_dir():
            job_files = list(jobs.glob("*.md"))
            lines.append(f"  Jobs inbox: {len(job_files)} file(s)")

        # Check reports directory
        reports = reports_dir()
        if reports.is_dir():
            report_files = list(reports.glob("*"))
            lines.append(f"  Reports: {len(report_files)} file(s)")

    lines.append("")
    print("\n".join(lines))
    return 0


# ── DB subcommands ─────────────────────────────────────────────────────


def _handle_db_init(args: argparse.Namespace) -> int:
    """Initialize the SQLite database."""
    from src.storage import StorageEngine

    db_path = Path(args.db_path).resolve() if args.db_path else database_path()

    engine = StorageEngine(db_path)
    result = engine.initialize()

    print(f"[ccc db init] Database: {result['db_path']}")
    print(f"[ccc db init] Initialized: {result.get('initialized', False)}")
    print(f"[ccc db init] Schema version: {result.get('version')}")
    if result.get("migrated"):
        print("[ccc db init] Migrated from previous version.")
    print("[ccc db init] Database ready.")
    return 0


def _handle_db_status(args: argparse.Namespace) -> int:
    """Show database status and record counts."""
    from src.storage import StorageEngine
    from src.data_dir import database_path

    db_path = Path(args.db_path).resolve() if args.db_path else database_path()

    if not db_path.exists():
        print(f"[ccc db status] Database not found: {db_path}")
        print(f"[ccc db status] Run 'ccc db init' to create it.")
        return 1

    engine = StorageEngine(db_path)
    status = engine.get_status()

    print("[ccc db status] Database Status:")
    print(f"  Path: {status['path']}")
    print(f"  Schema version: {status.get('schema_version')}")
    print(f"  Jobs: {status['job_count']}")
    print(f"  Sources: {status['source_count']}")
    print(f"  Decisions: {status['decision_count']}")
    print(f"  Applications: {status['application_count']}")
    return 0


def _handle_db_list(args: argparse.Namespace) -> int:
    """List stored jobs."""
    from src.storage import StorageEngine
    from src.data_dir import database_path

    db_path = Path(args.db_path).resolve() if args.db_path else database_path()

    if not db_path.exists():
        print(f"[ccc db list] Database not found: {db_path}")
        print(f"[ccc db list] Run 'ccc db init' to create it.")
        return 1

    engine = StorageEngine(db_path)
    jobs = engine.list_jobs(
        status=args.status if hasattr(args, "status") and args.status else None,
        limit=getattr(args, "limit", 100) or 100,
    )

    if not jobs:
        print("[ccc db list] No jobs found.")
        return 0

    print("[ccc db list] Stored Jobs:")
    for job in jobs:
        status = job.get("posting_status", "discovered")
        employer = job.get("employer", "?")
        title = job.get("title", "?")
        loc = job.get("location", "")
        loc_str = f" ({loc})" if loc else ""
        print(
            f"  {job['canonical_id']}: {title} at {employer}{loc_str} "
            f"[{status}]"
        )
    return 0


def _handle_db_show(args: argparse.Namespace) -> int:
    """Show details for a specific job."""
    from src.storage import StorageEngine
    from src.data_dir import database_path

    db_path = Path(args.db_path).resolve() if args.db_path else database_path()

    if not db_path.exists():
        print(f"[ccc db show] Database not found: {db_path}")
        print(f"[ccc db show] Run 'ccc db init' to create it.")
        return 1

    engine = StorageEngine(db_path)
    job = engine.get_job_by_id(args.job_id)

    if not job:
        print(f"[ccc db show] Job not found: {args.job_id}")
        return 1

    print(f"[ccc db show] Job Details:")
    print(f"  Canonical ID: {job['canonical_id']}")
    print(f"  Employer: {job['employer']}")
    print(f"  Title: {job['title']}")
    print(f"  Location: {job.get('location') or 'N/A'}")
    print(f"  Work arrangement: {job.get('work_arrangement') or 'N/A'}")
    print(f"  Requisition ID: {job.get('employer_requisition_id') or 'N/A'}")
    print(f"  Status: {job.get('posting_status', 'discovered')}")
    print(f"  First discovered: {job.get('first_discovered_at')}")
    print(f"  Last seen: {job.get('last_seen_at')}")

    # Show sources
    sources = engine.get_sources_for_job(job["canonical_id"])
    if sources:
        print(f"\n  Sources ({len(sources)}):")
        for src in sources:
            print(f"    - source_id: {src['source_id']}")
            if src.get("external_posting_id"):
                print(f"      external_id: {src['external_posting_id']}")
            if src.get("original_source_url"):
                print(f"      url: {src['original_source_url']}")
            if src.get("employer_application_url"):
                print(f"      app_url: {src['employer_application_url']}")
            print(f"      first_discovered: {src['first_discovered_at']}")
            print(f"      last_seen: {src['last_seen_at']}")

    # Show decisions
    decisions = engine.get_decisions_for_job(job["canonical_id"])
    if decisions:
        print(f"\n  Decisions ({len(decisions)}):")
        for dec in decisions:
            print(
                f"    - {dec['evaluation_timestamp']}: "
                f"{dec['opportunity_disposition']} "
                f"({dec['candidacy_priority']})"
            )
            if dec.get("reasons"):
                for reason in dec["reasons"]:
                    print(f"      Reason: {reason.get('code', '?')}")

    return 0


def _handle_db_import(args: argparse.Namespace) -> int:
    """Import a synthetic job fixture into persistent storage.

    Uses the authoritative ingest_job() method which handles dedup,
    canonical ID resolution, upsert, and source upsert atomically.
    """
    from src.storage import StorageEngine
    from src.loader import load_job_description
    from src.data_dir import database_path

    db_path = Path(args.db_path).resolve() if args.db_path else database_path()

    if not db_path.exists():
        print(f"[ccc db import] Database not found: {db_path}")
        print(f"[ccc db import] Run 'ccc db init' to create it.")
        return 1

    job_path = Path(args.job_file)
    if not job_path.exists():
        print(f"[ccc db import] Job file not found: {job_path}")
        return 1

    try:
        job = load_job_description(job_path)
    except Exception as exc:
        print(f"[ccc db import] Error loading job: {exc}", file=sys.stderr)
        return 1

    engine = StorageEngine(db_path)

    # Prepare parameters for ingest_job
    source_id = getattr(args, "source_id", "file_import") or "file_import"
    external_id = (
        getattr(args, "external_id", None)
        or getattr(args, "external_posting_id", None)
        or None
    )
    req_id = getattr(args, "requisition_id", None) or None
    app_url = getattr(args, "app_url", None) or None

    result = engine.ingest_job(
        source_id=source_id,
        external_posting_id=external_id,
        employer_requisition_id=req_id,
        employer=job.company,
        title=job.title,
        location=job.location,
        work_arrangement=job.work_arrangement,
        original_posting_text=job.source_text,
        compensation_json=job.compensation.model_dump_json()
        if job.compensation else None,
        employer_application_url=app_url,
        original_source_url=str(job_path),
    )

    if result["action"] == "duplicate":
        print(
            f"[ccc db import] Duplicate found: job already exists "
            f"as {result['canonical_id']}"
        )
        print(
            f"[ccc db import] Updated existing record (last_seen refreshed): "
            f"{result['canonical_id']}"
        )
    else:
        print(
            f"[ccc db import] Imported: {job.title} at {job.company} "
            f"(canonical: {result['canonical_id']}, "
            f"signals: {', '.join(result['signals_used'])})"
        )

    return 0


def _handle_discover(args: argparse.Namespace) -> int:
    """Execute a job discovery run.

    Retrieves published jobs from configured employer boards,
    normalizes them, and persists via ingest_job().

    Supports:
      --source: filter by adapter name (e.g. 'greenhouse')
      --board: filter by board token
      --limit: max postings per source
      --dry-run: preview without persistent writes
      --db-path: override database path
      --preferences: override search_preferences.yaml path
    """
    source_filter = getattr(args, "source", None) or None
    board_filter = getattr(args, "board", None) or None
    limit = getattr(args, "limit", None)
    dry_run = getattr(args, "dry_run", False)
    db_path = getattr(args, "db_path", None) or None
    preferences_path = getattr(args, "preferences", None) or None

    print("[ccc discover] Starting discovery run...")

    summary = discover_jobs(
        source_filter=source_filter,
        board_filter=board_filter,
        limit=limit,
        dry_run=dry_run,
        preferences_path=preferences_path,
        db_path=db_path,
    )

    if dry_run:
        print("[ccc discover] Dry-run mode — no persistent writes.")

    # Count successes vs failures
    attempted = len(summary.sources_attempted)
    completed = len(summary.sources_completed)
    failed_count = len(summary.failures)

    print(
        f"[ccc discover] Discovery complete: "
        f"{attempted} attempted, {completed} completed, "
        f"{failed_count} failed"
    )

    if summary.failures:
        print(
            f"[ccc discover] {failed_count} failure(s):",
            file=sys.stderr,
        )
        for failure in summary.failures:
            print(f"[ccc discover]   - {failure}", file=sys.stderr)
        return 1

    return 0


# ── Screen subcommands ─────────────────────────────────────────────────


def _handle_screen(args: argparse.Namespace) -> int:
    """Run the screening workflow."""
    from src.config import Settings
    from src.evaluation.screening import screen_jobs

    limit = getattr(args, "limit", None)
    dry_run = getattr(args, "dry_run", False)
    force = getattr(args, "force", False)
    job_id = getattr(args, "job", None)
    db_path = getattr(args, "db_path", None)
    api_url = getattr(args, "api_url", None)

    if dry_run:
        print("[ccc screen] Screening (dry-run mode)...")
    else:
        print("[ccc screen] Starting screening...")

        # Instantiate configured settings (same as legacy evaluation pipeline)
        # This loads local endpoint, model, timeouts, and budget from env vars.
        try:
            settings = Settings.from_env()
            if api_url is not None:
                from src.config import _is_approved_endpoint
                if not _is_approved_endpoint(api_url):
                    print(
                        f"[ccc screen] Error: API URL not approved: {api_url}. "
                        f"Only local endpoints (127.0.0.1, localhost, "
                        f"192.168.x.x, 10.x.x.x) are permitted.",
                        file=sys.stderr,
                    )
                    return 1
                settings = Settings(
                    inference_base_url=api_url,
                    inference_timeout=settings.inference_timeout,
                    inference_model=settings.inference_model,
                    mandatory_weight=settings.mandatory_weight,
                    preferred_weight=settings.preferred_weight,
                    max_retry_attempts=settings.max_retry_attempts,
                )
        except ValueError as exc:
            print(
                f"[ccc screen] Configuration error: {exc}",
                file=sys.stderr,
            )
            return 1

    try:
        summary, results = screen_jobs(
            settings=settings if not dry_run else None,
            db_path=Path(db_path).resolve() if db_path else None,
            limit=limit,
            dry_run=dry_run,
            force=force,
            job_id=job_id,
        )
    except ValueError as exc:
        print(f"[ccc screen] Error: {exc}", file=sys.stderr)
        return 1

    print()
    print("[ccc screen] Summary:")
    for line in summary.to_output_lines():
        print(line)

    if not dry_run and results:
        print()
        print("  Per-job results:")
        for r in results:
            status = r.processing_status or "UNKNOWN"
            disp = r.disposition or "—"
            print(
                f"    {r.canonical_job_id}: {r.title} — "
                f"relevance={r.relevance.classification}, "
                f"completeness={r.completeness.status}, "
                f"status={status}, disposition={disp}"
            )

    # Defect 4: report evaluation failures as non-zero exit
    if not dry_run and summary.evaluations_failed > 0:
        return 1

    return 0


def _handle_opportunities(args: argparse.Namespace) -> int:
    """List opportunities with latest decisions."""
    from src.evaluation.screening import list_opportunities

    disposition = getattr(args, "disposition", None)
    limit = getattr(args, "limit", None)
    db_path = getattr(args, "db_path", None)

    print("[ccc opportunities] Loading opportunity queue...")

    try:
        items = list_opportunities(
            db_path=Path(db_path).resolve() if db_path else None,
            disposition=disposition,
            limit=limit,
        )
    except Exception as exc:
        print(f"[ccc opportunities] Error: {exc}", file=sys.stderr)
        return 1

    if not items:
        print("[ccc opportunities] No opportunities found.")
        return 0

    print("[ccc opportunities] Opportunity Queue:")
    print(
        f"  {'Job ID':<45} {'Title':<35} {'Disposition':<12} "
        f"{'Priority':<12} {'Status':<22} {'Applied'}"
    )
    print("  " + "-" * 135)

    for item in items:
        job_id = (
            item.canonical_job_id[:42] + "..."
            if len(item.canonical_job_id) > 45
            else item.canonical_job_id
        )
        title = (
            item.title[:32] + "..."
            if len(item.title) > 35
            else item.title
        )
        applied = "Yes" if item.previously_applied else "No"
        print(
            f"  {job_id:<45} {title:<35} {item.disposition:<12} "
            f"{item.priority:<12} {item.processing_status or 'NEEDS_EVAL':<22} "
            f"{applied}"
        )

    return 0


def _print_readiness_summary(
    info_lines: list[str],
    warnings: list[str],
    errors: list[str],
) -> None:
    """Print the readiness summary to stdout/stderr.

    Args:
        info_lines: Informational lines to print.
        warnings: Warning messages.
        errors: Error messages.
    """
    print("[ccc validate] Readiness Summary:")
    for line in info_lines:
        print(f"{line}")
    for w in warnings:
        print(f"[ccc validate] WARNING: {w}")
    if errors:
        for e in errors:
            print(f"[ccc validate] ERROR: {e}", file=sys.stderr)
        print(f"\n[ccc validate] {len(errors)} error(s) found.")
    else:
        print("[ccc validate] Configuration is valid.")


def register_subcommands(parser: argparse.ArgumentParser) -> None:
    """Register init, validate, info, db, screen, and opportunities subcommands.

    Args:
        parser: The root argument parser.
    """
    subparsers = parser.add_subparsers(
        dest="command",
        description="Available commands",
    )

    # screen subcommand
    screen_parser = subparsers.add_parser(
        "screen",
        help="Run preliminary relevance screening and optional evaluation",
    )
    screen_parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum evaluation attempts (not relevance screening count)",
    )
    screen_parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Preview relevance and evaluation ordering without inference or writes",
    )
    screen_parser.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="Force re-evaluation of all previously evaluated jobs",
    )
    screen_parser.add_argument(
        "--job",
        type=str,
        default=None,
        help="Screen a specific job by canonical ID",
    )
    screen_parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override the default database path",
    )
    screen_parser.add_argument(
        "--api-url",
        type=str,
        default=None,
        help="Override inference API base URL (defaults to CCC_INFERENCE_BASE_URL)",
    )

    # opportunities subcommand
    opp_parser = subparsers.add_parser(
        "opportunities",
        help="List stored opportunities with latest evaluations",
    )
    opp_parser.add_argument(
        "--disposition",
        type=str,
        default=None,
        help="Filter by disposition (PURSUE/REVIEW/EXCLUDE)",
    )
    opp_parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of items to display",
    )
    opp_parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override the default database path",
    )

    # init subcommand
    init_parser = subparsers.add_parser(
        "init",
        help="Initialise the private data directory and create templates",
    )
    init_parser.add_argument(
        "--data-dir",
        type=str,
        default=None,
        help="Override the default data directory path",
    )
    init_parser.add_argument(
        "--overwrite",
        action="store_true",
        default=False,
        help="Recreate template files even if they already exist",
    )
    init_parser.add_argument(
        "--confirm",
        action="store_true",
        default=False,
        help="Confirm overwrites (creates backup of existing files)",
    )

    # validate subcommand
    subparsers.add_parser(
        "validate",
        help="Validate the configured profile and preferences (no inference)",
    )

    # info subcommand
    subparsers.add_parser(
        "info",
        help="Display a concise readiness summary",
    )

    # db subcommand group
    db_parser = subparsers.add_parser(
        "db",
        help="Database management",
    )
    db_subparsers = db_parser.add_subparsers(
        dest="db_command",
        description="Database commands",
    )

    # db init
    db_init_parser = db_subparsers.add_parser(
        "init",
        help="Initialize the SQLite database",
    )
    db_init_parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override the default database path",
    )

    # db status
    db_status_parser = db_subparsers.add_parser(
        "status",
        help="Show database status and record counts",
    )
    db_status_parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override the default database path",
    )

    # db list
    db_list_parser = db_subparsers.add_parser(
        "list",
        help="List stored jobs",
    )
    db_list_parser.add_argument(
        "--status",
        type=str,
        default=None,
        help="Filter by posting status",
    )
    db_list_parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of records to return",
    )
    db_list_parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override the default database path",
    )

    # db show
    db_show_parser = db_subparsers.add_parser(
        "show",
        help="Show details for a specific job",
    )
    db_show_parser.add_argument(
        "job_id",
        type=str,
        help="Canonical job ID to show",
    )
    db_show_parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override the default database path",
    )

    # db import
    db_import_parser = db_subparsers.add_parser(
        "import",
        help="Import a job description file into persistent storage",
    )
    db_import_parser.add_argument(
        "job_file",
        type=str,
        help="Path to the job description file",
    )
    db_import_parser.add_argument(
        "--source-id",
        type=str,
        default="file_import",
        help="Source identifier for this import",
    )
    db_import_parser.add_argument(
        "--external-id",
        type=str,
        default=None,
        dest="external_posting_id",
        help="External posting ID from the source",
    )
    db_import_parser.add_argument(
        "--requisition-id",
        type=str,
        default=None,
        help="Employer requisition ID",
    )
    db_import_parser.add_argument(
        "--app-url",
        type=str,
        default=None,
        help="Employer application URL",
    )
    db_import_parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override the default database path",
    )

    # discover subcommand
    discover_parser = subparsers.add_parser(
        "discover",
        help="Discover jobs from configured employer boards",
    )
    discover_parser.add_argument(
        "--source",
        type=str,
        default=None,
        help="Adapter name to filter by (e.g. 'greenhouse')",
    )
    discover_parser.add_argument(
        "--board",
        type=str,
        default=None,
        help="Board token to filter by (e.g. 'examplecompany')",
    )
    discover_parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum postings per source",
    )
    discover_parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Retrieve and preview results without persistent writes",
    )
    discover_parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override the default database path",
    )
    discover_parser.add_argument(
        "--preferences",
        type=str,
        default=None,
        help="Override search_preferences.yaml path",
    )
