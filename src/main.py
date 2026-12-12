"""Career Command Center — CLI entry point.

Milestone 1.2: Full pipeline integration.
- Load candidate profile (YAML)
- Load job description (Markdown/plain text)
- Stage 1: Extract job requirements via inference
- Stage 2: Match qualifications against profile via inference
- Compute deterministic scores and eligibility
- Generate Markdown and JSON reports
- Dry-run mode for input validation only

Milestone 1.4: Private data directory and CLI management.
- init: Create private data directory and templates
- validate: Validate profile and preferences (no inference)
- info: Readiness summary
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

from src.config import Settings
from src.cli.commands import (
    _handle_init,
    _handle_validate,
    _handle_info,
    _handle_db_init,
    _handle_db_status,
    _handle_db_list,
    _handle_db_show,
    _handle_db_import,
    _handle_discover,
    _handle_screen,
    _handle_opportunities,
    register_subcommands,
)
from src.inference.client import (
    InferenceClient,
    InferenceError,
    InferenceConnectionError,
    InferenceHTTPError,
    InferenceTimeoutError,
)
from src.loader import load_job_description, load_profile
from src.models.evaluation import EvaluationResult, MissingInformation
from src.models.job import JobDescription
from src.models.profile import CandidateProfile
from src.evaluation.score import (
    calculate_alignment_score,
    compute_eligibility,
    compute_compensation_fit,
    compute_location_fit,
)
from src.evaluation.decision import evaluate_opportunity
from src.reporting.json_output import generate_json_report, write_json_report
from src.reporting.markdown import generate_markdown_report

logger = logging.getLogger(__name__)


def _run_pipeline(
    profile_path: Path,
    job_path: Path,
    settings: Settings,
    dry_run: bool = False,
    output_dir: Path | None = None,
) -> int:
    """Run the full evaluation pipeline for a single job.

    Args:
        profile_path: Path to candidate profile YAML.
        job_path: Path to job description file.
        settings: Application settings.
        dry_run: If True, validate inputs without calling inference.
        output_dir: Optional output directory.

    Returns:
        Exit code (0 = success, 1 = error).
    """
    print(f"[ccc] Loading profile: {profile_path}")

    # Step 1: Load profile
    try:
        profile_data = load_profile(profile_path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"[ccc] Error loading profile: {exc}", file=sys.stderr)
        return 1

    # Validate profile against Pydantic model
    try:
        profile = CandidateProfile.model_validate(profile_data)
        print(f"[ccc] Profile validated: {profile_data['contact']['name']}")
    except Exception as exc:
        print(f"[ccc] Profile validation error: {exc}", file=sys.stderr)
        return 1

    # Step 2: Load job description
    print(f"[ccc] Loading job description: {job_path}")
    try:
        job = load_job_description(job_path)
        print(
            f"[ccc] Job validated: {job.title} at {job.company} "
            f"({len(job.requirements)} requirements)"
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"[ccc] Error loading job description: {exc}", file=sys.stderr)
        return 1

    # Step 3: Dry-run mode — skip inference
    if dry_run:
        print("[ccc] Dry-run mode: skipping inference and scoring")
        print("[ccc] Dry-run completed successfully")
        return 0

    # Step 4: Stage 1 — Extract requirements (already parsed, but validate via inference)
    # For now, the structured parser already provides requirements.
    # The inference client can be used for LLM-based enrichment.
    print("[ccc] Requirements already parsed from job description")

    # Step 5: Stage 2 — Qualification matching
    print("[ccc] Running inference pipeline...")
    try:
        from src.evaluation.extract import extract_requirements
        from src.evaluation.match import match_qualifications

        with InferenceClient(settings) as client:
            print("[ccc] Stage 1: Extracting requirements...")
            stage1_result, _raw_response = extract_requirements(job, client)
            print(
                f"[ccc] Stage 1 complete: {len(stage1_result.requirements)} requirements"
            )

            print("[ccc] Stage 2: Matching qualifications...")
            stage2_result = match_qualifications(
                profile, stage1_result, client
            )
            print(
                f"[ccc] Stage 2 complete: {len(stage2_result.assessments)} assessments"
            )

    except InferenceConnectionError as exc:
        print(f"[ccc] Connection error: {exc}", file=sys.stderr)
        return 1
    except InferenceTimeoutError as exc:
        print(f"[ccc] Timeout error: {exc}", file=sys.stderr)
        return 1
    except InferenceHTTPError as exc:
        print(f"[ccc] HTTP error: {exc}", file=sys.stderr)
        return 1
    except InferenceError as exc:
        print(f"[ccc] Inference error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[ccc] Unexpected error: {exc}", file=sys.stderr)
        return 1

    # Step 6: Deterministic scoring
    assessments = stage2_result.assessments
    score_data = calculate_alignment_score(
        assessments,
        mandatory_weight=settings.mandatory_weight,
        preferred_weight=settings.preferred_weight,
    )
    confirmed_score = score_data["confirmed_alignment_score"]
    potential_score = score_data["potential_alignment_score"]

    # Step 7: Eligibility
    eligibility, eligibility_reasons = compute_eligibility(assessments)
    print(f"[ccc] Eligibility: {eligibility}")

    # Step 8: Compensation fit
    compensation_fit, comp_details = compute_compensation_fit(
        job.compensation, profile.preferences
    )

    # Step 9: Location fit
    location_fit, loc_details = compute_location_fit(
        job.location, job.work_arrangement, profile.preferences
    )

    # Step 10: Missing information
    missing_info = _identify_missing_information(
        profile, job, assessments
    )

    # Step 11: Generate recommendations
    recommendations = _generate_recommendations(
        assessments, compensation_fit, location_fit, missing_info
    )

    # Step 11.5: Opportunity decision (M1.3)
    decision = evaluate_opportunity(
        assessments=assessments,
        compensation=job.compensation,
        job_location=job.location,
        work_arrangement=job.work_arrangement,
        min_salary=profile.preferences.min_salary,
        remote_allowed=profile.preferences.remote_allowed,
        relocation_intended=profile.preferences.relocation_intended,
        preferred_locations=profile.preferences.preferred_locations,
    )
    print(f"[ccc] Opportunity disposition: {decision.opportunity_disposition}")
    print(f"[ccc] Candidacy priority: {decision.candidacy_priority}")

    # Step 12: Generate reports
    report = generate_markdown_report(
        job_title=job.title,
        company=job.company,
        location=job.location,
        work_arrangement=job.work_arrangement,
        requirements=[
            {
                "id": r.get("id"),
                "category": r.get("category"),
                "name": r.get("name"),
                "description": r.get("description"),
            }
            for r in stage1_result.requirements
        ],
        qualifications=assessments,
        confirmed_alignment_score=confirmed_score,
        potential_alignment_score=potential_score,
        eligibility=eligibility,
        compensation_fit=compensation_fit,
        location_fit=location_fit,
        compensation_details=comp_details,
        location_details=loc_details,
        missing_information=missing_info,
        recommendations=recommendations,
        decision=decision,
    )

    # Determine output directory
    if output_dir is None:
        output_dir = job_path.parent / "reviewed"

    # Write reports (do not overwrite originals)
    safe_job_name = _safe_filename(job.title)
    md_path = output_dir / f"{safe_job_name}_assessment.md"
    json_path = output_dir / f"{safe_job_name}_assessment.json"

    output_dir.mkdir(parents=True, exist_ok=True)

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"[ccc] Markdown report written to: {md_path}")

    json_report = generate_json_report(
        job_title=job.title,
        company=job.company,
        location=job.location,
        work_arrangement=job.work_arrangement,
        requirements=[
            {
                "id": r.get("id"),
                "category": r.get("category"),
                "name": r.get("name"),
                "description": r.get("description"),
            }
            for r in stage1_result.requirements
        ],
        qualifications=assessments,
        confirmed_alignment_score=confirmed_score,
        potential_alignment_score=potential_score,
        eligibility=eligibility,
        compensation_fit=compensation_fit,
        location_fit=location_fit,
        compensation_details=comp_details,
        location_details=loc_details,
        missing_information=missing_info,
        recommendations=recommendations,
        decision=decision,
    )
    write_json_report(json_report, json_path)
    print(f"[ccc] JSON report written to: {json_path}")

    print(f"[ccc] Evaluation complete: {job.title} at {job.company}")
    print(f"[ccc]   Confirmed alignment: {confirmed_score:.1f}%")
    print(f"[ccc]   Potential alignment: {potential_score:.1f}%")
    print(f"[ccc]   Eligibility: {eligibility}")
    print(f"[ccc]   Compensation fit: {compensation_fit}")
    print(f"[ccc]   Location fit: {location_fit}")
    print(f"[ccc]   Disposition: {decision.opportunity_disposition}")
    print(f"[ccc]   Priority: {decision.candidacy_priority}")

    return 0


def _safe_filename(text: str) -> str:
    """Convert text to a safe filename."""
    import re

    safe = re.sub(r"[^\w\s-]", "", text).strip().lower()
    safe = re.sub(r"[\s_]+", "_", safe)
    # Limit length
    return safe[:60]


def _identify_missing_information(
    profile: CandidateProfile,
    job: JobDescription,
    assessments: list[dict[str, Any]],
) -> list[MissingInformation]:
    """Identify information gaps that prevent confident matching.

    Implements CA-17:
    - Generate actionable clarification questions for UNKNOWN qualifications
    - Prioritize mandatory qualifications before preferred qualifications
    - Distinguish confirmed gaps from missing information
    - Include qualification-specific context in each item
    """
    missing: list[MissingInformation] = []

    # Separate assessments by status and category
    unknown_mandatory = sorted(
        [a for a in assessments if a.get("status") == "UNKNOWN"
         and a.get("category") == "mandatory"],
        key=lambda a: a.get("name", ""),
    )
    unknown_preferred = sorted(
        [a for a in assessments if a.get("status") == "UNKNOWN"
         and a.get("category") == "preferred"],
        key=lambda a: a.get("name", ""),
    )
    not_met_mandatory = [
        a for a in assessments
        if a.get("category") == "mandatory" and a.get("status") == "NOT_MET"
    ]

    # Mandatory UNKNOWN items first (higher priority for eligibility)
    for assess in unknown_mandatory:
        name = assess.get("name", "Unknown qualification")
        sources = assess.get("sources", [])
        rationale = assess.get("rationale", "")
        missing.append(
            MissingInformation(
                category="Unknown mandatory qualification",
                description=(
                    f"Cannot confirm: {name}. {rationale}"
                    if rationale else
                    f"Cannot confirm: {name}"
                ),
                relevance="Mandatory qualification — affects eligibility",
            )
        )

    # Preferred UNKNOWN items (impact potential alignment)
    for assess in unknown_preferred:
        name = assess.get("name", "Unknown qualification")
        missing.append(
            MissingInformation(
                category="Unknown preferred qualification",
                description=f"Cannot confirm: {name}",
                relevance="Preferred qualification — affects potential alignment",
            )
        )

    # Confirmed gaps are separate from missing information
    # (CA-17: distinguish confirmed gaps from missing info)

    # Check for optional profile sections that are empty
    if not profile.certifications:
        missing.append(
            MissingInformation(
                category="Certifications",
                description="No certifications listed in profile",
                relevance="May affect qualification for certified roles",
            )
        )

    return missing


def _generate_recommendations(
    assessments: list[dict[str, Any]],
    compensation_fit: str,
    location_fit: str,
    missing_info: list[MissingInformation],
) -> list[str]:
    """Generate actionable recommendations based on assessment results.

    Implements CA-17:
    - Do not recommend acquiring a skill simply because it is undocumented
    - Only recommend based on validated NOT_MET assessments (not UNKNOWN)
    - Derive recommendations from confirmed gaps rather than unsupported judgments
    """
    recommendations: list[str] = []

    # Only recommend acquiring skills for confirmed mandatory gaps (NOT_MET)
    # CA-17: do not recommend acquiring a skill simply because it is undocumented
    not_met_mandatory = [
        a for a in assessments
        if a.get("category") == "mandatory" and a.get("status") == "NOT_MET"
    ]
    if not_met_mandatory:
        recommendations.append(
            "Consider acquiring the following mandatory skills: "
            + ", ".join(a.get("name", "") for a in not_met_mandatory)
        )

    # Clarify unknown qualifications rather than recommend acquiring
    unknown_assessments = [
        a for a in assessments if a.get("status") == "UNKNOWN"
    ]
    if unknown_assessments:
        unknown_names = [a.get("name", "") for a in unknown_assessments]
        recommendations.append(
            f"Clarify {len(unknown_assessments)} unknown qualification(s) "
            f"({', '.join(unknown_names)}) to improve assessment accuracy."
        )

    # Based on compensation fit
    if compensation_fit == "MISMATCH":
        recommendations.append(
            "Job compensation is below your minimum requirements. "
            "Consider negotiating or declining."
        )
    elif compensation_fit == "PARTIAL_MATCH":
        recommendations.append(
            "Job compensation partially overlaps your range. "
            "Clarify total compensation before deciding."
        )

    # Based on location fit
    if location_fit == "MISMATCH":
        recommendations.append(
            "Location does not match your preferences. "
            "Consider requesting remote work if not specified."
        )

    return recommendations


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    try:
        parser = argparse.ArgumentParser(
            prog="ccc",
            description="Career Command Center — AI-powered job evaluation",
        )
        parser.add_argument(
            "--profile",
            type=Path,
            default=None,
            help="Path to the candidate profile YAML file",
        )
        parser.add_argument(
            "--jobs",
            type=Path,
            default=None,
            help="Path to a job description file or directory of job files",
        )
        parser.add_argument(
            "--api-url",
            default=None,
            help="Override inference API base URL (defaults to CCC_INFERENCE_BASE_URL)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate inputs without calling the inference API",
        )
        parser.add_argument(
            "--output-dir",
            type=Path,
            default=None,
            help="Directory for generated reports (default: <jobs>/reviewed)",
        )

        # Register M1.4 subcommands (init, validate, info)
        register_subcommands(parser)

        args = parser.parse_args(argv)

        # Dispatch to subcommands
        if args.command == "init":
            return _handle_init(args)
        if args.command == "validate":
            return _handle_validate(args)
        if args.command == "info":
            return _handle_info(args)
        if args.command == "discover":
            return _handle_discover(args)
        if args.command == "screen":
            return _handle_screen(args)
        if args.command == "opportunities":
            return _handle_opportunities(args)

        # Dispatch to DB subcommands
        if args.command == "db":
            if getattr(args, "db_command", None) == "init":
                return _handle_db_init(args)
            if getattr(args, "db_command", None) == "status":
                return _handle_db_status(args)
            if getattr(args, "db_command", None) == "list":
                return _handle_db_list(args)
            if getattr(args, "db_command", None) == "show":
                return _handle_db_show(args)
            if getattr(args, "db_command", None) == "import":
                return _handle_db_import(args)
            print(
                "[ccc] DB subcommand required: init, status, list, show, or import",
                file=sys.stderr,
            )
            return 1

        # Legacy mode: profile + jobs evaluation pipeline
        if not args.profile or not args.jobs:
            print(
                "[ccc] Error: --profile and --jobs are required for evaluation. "
                "Use 'ccc init', 'ccc validate', or 'ccc info' for management.",
                file=sys.stderr,
            )
            return 1

        # Build settings with optional API URL override
        try:
            settings = Settings.from_env()
            if args.api_url is not None:
                # Validate override matches approved policy
                from src.config import _is_approved_endpoint
                if not _is_approved_endpoint(args.api_url):
                    print(
                        f"[ccc] Error: API URL not approved: {args.api_url}. "
                        f"Only local endpoints (127.0.0.1, localhost, "
                        f"192.168.x.x, 10.x.x.x) are permitted.",
                        file=sys.stderr,
                    )
                    return 1
                settings = Settings(
                    inference_base_url=args.api_url,
                    inference_timeout=settings.inference_timeout,
                    inference_model=settings.inference_model,
                    mandatory_weight=settings.mandatory_weight,
                    preferred_weight=settings.preferred_weight,
                    max_retry_attempts=settings.max_retry_attempts,
                )
        except ValueError as exc:
            print(f"[ccc] Configuration error: {exc}", file=sys.stderr)
            return 1

        # Handle jobs: single file or directory
        if args.jobs.is_dir():
            # Directory mode: process all .md files
            job_files = sorted(args.jobs.glob("*.md"))
            if not job_files:
                print(
                    f"[ccc] No .md files found in directory: {args.jobs}",
                    file=sys.stderr,
                )
                return 1
            exit_code = 0
            for job_file in job_files:
                result = _run_pipeline(
                    args.profile, job_file, settings,
                    dry_run=args.dry_run,
                    output_dir=args.output_dir,
                )
                if result != 0:
                    exit_code = result
            return exit_code
        else:
            return _run_pipeline(
                args.profile, args.jobs, settings,
                dry_run=args.dry_run,
                output_dir=args.output_dir,
            )

    except FileNotFoundError as exc:
        print(f"[ccc] Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n[ccc] Interrupted.", file=sys.stderr)
        return 130


def cli() -> None:
    """Entry point for the setuptools script."""
    sys.exit(main())


if __name__ == "__main__":
    sys.exit(main())
