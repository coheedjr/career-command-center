"""Career Command Center — CLI entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="ccc",
        description="Career Command Center — AI-powered job evaluation",
    )
    parser.add_argument(
        "--profile",
        type=Path,
        required=True,
        help="Path to the candidate profile YAML file",
    )
    parser.add_argument(
        "--jobs",
        type=Path,
        required=True,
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
    return parser.parse_args(argv)


def _build_pipeline(profile_path: Path, jobs_path: Path) -> None:
    """
    Orchestrate the full evaluation pipeline.

    This is a scaffold — the inference and scoring pipeline will be
    implemented in Milestone 1.2 and later.
    """
    print(f"[ccc] Profile: {profile_path}")
    print(f"[ccc] Jobs: {jobs_path}")
    print("[ccc] Pipeline scaffold — inference and scoring not yet implemented.")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    try:
        args = parse_args(argv)
        _build_pipeline(args.profile, args.jobs)
        return 0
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
    main()
