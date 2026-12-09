"""CLI subcommands for data directory, profile, and preferences management.

Implements:
  - init: Create private data directory and template files
  - validate: Check profile and preferences without inference
  - info: Display readiness summary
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
)
from src.loader import load_profile
from src.models.profile import CandidateProfile
from src.models.search_preferences import SearchPreferences


def _handle_init(args: argparse.Namespace) -> int:
    """Initialize the private data directory and template files.

    Safe to repeat — existing files are preserved unless --overwrite.
    """
    data_dir = Path(args.data_dir).resolve() if args.data_dir else None
    overwrite = args.overwrite

    result = initialize_data_dir(data_dir=data_dir, overwrite=overwrite)

    print(f"[ccc init] Data directory: {result['data_dir']}")
    print(f"[ccc init] Subdirectories created ({len(result['created_dirs'])}):")
    for d in result["created_dirs"]:
        print(f"       {d}")
    print(f"[ccc init] Files created/updated ({len(result['updated_files'])}):")
    for f in result["updated_files"]:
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
    """Register init, validate, and info subcommands.

    Args:
        parser: The root argument parser.
    """
    subparsers = parser.add_subparsers(
        dest="command",
        description="Available commands",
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
