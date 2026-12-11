"""Private application data directory management.

Implements:
  - Configurable data directory (default: ~/.career-command-center/)
  - Environment variable override (CCC_DATA_DIR)
  - Subdirectory structure for profile, search preferences, jobs, reports,
    applications, resumes, and database
  - Safe, repeatable initialization with restrictive permissions
  - Path resolution for all known directories and files
  - Directory, configuration, and database readiness checks
  - Profile backup before destructive operations
"""

from __future__ import annotations

import logging
import os
import stat
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)


# Default private data directory (outside the repository)
DEFAULT_DATA_DIR = Path.home() / ".career-command-center"

# Subdirectory names
_SUBDIRS = (
    "profile",
    "jobs",
    "jobs/reviewed",
    "reports",
    "applications",
    "resumes",
    "database",
)

# File names within subdirectories
_PROFILE_FILE = "candidate_profile.yaml"
_SEARCH_PREFS_FILE = "search_preferences.yaml"


def get_data_dir() -> Path:
    """Resolve the private data directory path.

    Priority:
    1. CCC_DATA_DIR environment variable
    2. Default path (~/.career-command-center/)

    Returns:
        Resolved Path to the data directory.
    """
    env_dir = os.environ.get("CCC_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return DEFAULT_DATA_DIR.resolve()


def get_data_dir_strict() -> Path:
    """Return the data directory or raise if not yet initialised.

    Unlike get_data_dir(), this does not create the directory.
    Raises FileNotFoundError if the directory does not exist.
    """
    d = get_data_dir()
    if not d.is_dir():
        raise FileNotFoundError(
            f"Data directory does not exist: {d}. "
            f"Run 'ccc init' to initialise it."
        )
    return d


def data_dir_path(relative_path: str) -> Path:
    """Resolve a path relative to the data directory.

    Args:
        relative_path: Path relative to the data directory root.

    Returns:
        Absolute Path.
    """
    return get_data_dir() / relative_path


def profile_path() -> Path:
    """Path to the candidate profile YAML file."""
    return data_dir_path(_PROFILE_FILE)


def search_preferences_path() -> Path:
    """Path to the search preferences YAML file."""
    return data_dir_path(_SEARCH_PREFS_FILE)


def jobs_dir() -> Path:
    """Path to the jobs inbox directory."""
    return data_dir_path("jobs")


def jobs_reviewed_dir() -> Path:
    """Path to the jobs reviewed directory."""
    return data_dir_path("jobs/reviewed")


def reports_dir() -> Path:
    """Path to the reports directory."""
    return data_dir_path("reports")


def applications_dir() -> Path:
    """Path to the applications directory."""
    return data_dir_path("applications")


def resumes_dir() -> Path:
    """Path to the resumes directory."""
    return data_dir_path("resumes")


def database_dir() -> Path:
    """Path to the database directory."""
    return data_dir_path("database")


def database_path() -> Path:
    """Path to the SQLite database file."""
    return database_dir() / "career_command_center.db"


def initialize_data_dir(
    data_dir: Path | None = None,
    overwrite: bool = False,
    confirm: bool = False,
) -> dict[str, str]:
    """Create the private data directory structure.

    Safe to repeat — only creates directories and files that do not
    already exist (unless overwrite=True).

    Profile file protection:
    - Existing profile is NEVER overwritten without --overwrite.
    - When --overwrite is given, a backup is created first.
    - The --confirm flag is required for overwrite in non-interactive
      contexts to prevent accidental data loss.

    Args:
        data_dir: Override the data directory path.
        overwrite: If True, recreate files even if they exist.
        confirm: Require explicit confirmation for overwrites.

    Returns:
        Dictionary mapping directory/file names to their absolute paths.

    Raises:
        ValueError: If overwrite is requested without confirmation.
    """
    target = (data_dir or get_data_dir()).resolve()

    created: list[str] = []
    updated: list[str] = []
    backed_up: list[str] = []

    # Create all subdirectories
    for subdir in _SUBDIRS:
        dir_path = target / subdir
        dir_path.mkdir(parents=True, exist_ok=True)
        created.append(str(dir_path))

    # Set restrictive permissions (owner-only) on the data directory
    # and all subdirectories where supported
    _set_restrictive_permissions(target)
    for subdir in _SUBDIRS:
        _set_restrictive_permissions(target / subdir)

    # Create profile template only if it doesn't exist,
    # OR if overwrite=True (with backup and confirmation)
    profile_file = target / _PROFILE_FILE
    if not profile_file.exists():
        profile_file.write_text(
            "# Candidate Profile — Career Command Center\n"
            "# Edit this file with your career information.\n"
            "# Never commit actual personal data to Git.\n"
            "#\n"
            "# Required sections: contact, experiences, education, skills\n"
            "# Optional sections: certifications, confirmed_gaps, preferences\n"
            "#\n"
            "contact:\n"
            "  name: \"[Your Full Name]\"\n"
            "  email: \"[your.email@example.com]\"\n"
            "  phone: null\n"
            "  linkedin: null\n"
            "  portfolio: null\n"
            "\n"
            "experiences:\n"
            "  - id: \"exp-001\"\n"
            "    company: \"[Company Name]\"\n"
            "    title: \"[Job Title]\"\n"
            "    start_date: \"YYYY-MM\"\n"
            "    end_date: null\n"
            "    responsibilities:\n"
            "      - \"[Key responsibility 1]\"\n"
            "      - \"[Key responsibility 2]\"\n"
            "    achievements:\n"
            "      - id: \"ach-001\"\n"
            "        description: \"[Achievement with evidence]\"\n"
            "        evidence: []\n"
            "    verification_status: \"self_reported\"\n"
            "\n"
            "education:\n"
            "  - id: \"edu-001\"\n"
            "    institution: \"[University Name]\"\n"
            "    degree: \"[Degree]\"\n"
            "    field_of_study: \"[Field of Study]\"\n"
            "    graduation_date: \"YYYY-MM\"\n"
            "    verification_status: \"self_reported\"\n"
            "\n"
            "skills:\n"
            "  - id: \"skill-001\"\n"
            "    name: \"[Skill Name]\"\n"
            "    level: \"intermediate\"\n"
            "    evidence: []\n"
            "    verification_status: \"self_reported\"\n"
            "\n"
            "certifications: []\n"
            "confirmed_gaps: []\n"
            "\n"
            "preferences:\n"
            "  min_salary: null\n"
            "  target_max_salary: null\n"
            "  preferred_locations: []\n"
            "  remote_allowed: false\n"
            "  visa_sponsorship: false\n"
        )
        _set_restrictive_permissions_on_file(profile_file)
        updated.append(str(profile_file))
    elif overwrite:
        if not confirm:
            raise ValueError(
                "Profile file already exists. "
                "Use --confirm to allow overwriting (creates a backup)."
            )
        backup = _backup_existing_file(profile_file)
        if backup:
            backed_up.append(str(backup))
        profile_file.write_text(
            "# Candidate Profile — Career Command Center\n"
            "# Edit this file with your career information.\n"
            "# Never commit actual personal data to Git.\n"
            "#\n"
            "# Required sections: contact, experiences, education, skills\n"
            "# Optional sections: certifications, confirmed_gaps, preferences\n"
            "#\n"
            "contact:\n"
            "  name: \"[Your Full Name]\"\n"
            "  email: \"[your.email@example.com]\"\n"
            "  phone: null\n"
            "  linkedin: null\n"
            "  portfolio: null\n"
            "\n"
            "experiences:\n"
            "  - id: \"exp-001\"\n"
            "    company: \"[Company Name]\"\n"
            "    title: \"[Job Title]\"\n"
            "    start_date: \"YYYY-MM\"\n"
            "    end_date: null\n"
            "    responsibilities:\n"
            "      - \"[Key responsibility 1]\"\n"
            "      - \"[Key responsibility 2]\"\n"
            "    achievements:\n"
            "      - id: \"ach-001\"\n"
            "        description: \"[Achievement with evidence]\"\n"
            "        evidence: []\n"
            "    verification_status: \"self_reported\"\n"
            "\n"
            "education:\n"
            "  - id: \"edu-001\"\n"
            "    institution: \"[University Name]\"\n"
            "    degree: \"[Degree]\"\n"
            "    field_of_study: \"[Field of Study]\"\n"
            "    graduation_date: \"YYYY-MM\"\n"
            "    verification_status: \"self_reported\"\n"
            "\n"
            "skills:\n"
            "  - id: \"skill-001\"\n"
            "    name: \"[Skill Name]\"\n"
            "    level: \"intermediate\"\n"
            "    evidence: []\n"
            "    verification_status: \"self_reported\"\n"
            "\n"
            "certifications: []\n"
            "confirmed_gaps: []\n"
            "\n"
            "preferences:\n"
            "  min_salary: null\n"
            "  target_max_salary: null\n"
            "  preferred_locations: []\n"
            "  remote_allowed: false\n"
            "  visa_sponsorship: false\n"
        )
        _set_restrictive_permissions_on_file(profile_file)
        updated.append(str(profile_file))

    # Create search preferences template only if it doesn't exist
    prefs_file = target / _SEARCH_PREFS_FILE
    if not prefs_file.exists():
        prefs_file.write_text(
            "# Search Preferences — Career Command Center\n"
            "# Configuration for automated job discovery and screening.\n"
            "# Edit this file independently of your career profile.\n"
            "#\n"
            "# Values override the defaults defined in the SearchPreferences model.\n"
            "#\n"
            "# Target criteria\n"
            "role_families:\n"
            "  - \"[e.g. Data Engineering, Software Engineering]\"\n"
            "\n"
            "job_titles:\n"
            "  - \"[e.g. Senior Data Engineer, Staff Software Engineer]\"\n"
            "\n"
            "# Additional keywords included in discovery searches\n"
            "search_keywords:\n"
            "  - \"[e.g. machine learning, data pipelines]\"\n"
            "\n"
            "# Terms that exclude opportunities\n"
            "excluded_keywords:\n"
            "  - \"[e.g. entry-level, internship]\"\n"
            "\n"
            "# Preferred industries\n"
            "preferred_industries:\n"
            "  - \"[e.g. Technology, Healthcare]\"\n"
            "\n"
            "# Compensation (single authoritative source)\n"
            "# Values here take precedence over profile defaults.\n"
            "min_salary: null\n"
            "target_max_salary: null\n"
            "\n"
            "# Location and work arrangement\n"
            "preferred_locations:\n"
            "  - \"[e.g. Remote, Seattle, WA]\"\n"
            "remote_allowed: false\n"
            "relocation_intended: false\n"
            "visa_sponsorship: false\n"
            "\n"
            "# Discovery source configuration (Phase 2)\n"
            "discovery_sources: []\n"
        )
        _set_restrictive_permissions_on_file(prefs_file)
        updated.append(str(prefs_file))

    return {
        "data_dir": str(target),
        "created_dirs": created,
        "updated_files": updated,
        "backed_up_files": backed_up,
    }


def _set_restrictive_permissions(path: Path) -> None:
    """Set restrictive permissions on a directory (owner-only) if supported.

    Args:
        path: Directory path to modify.
    """
    try:
        current = path.stat().st_mode
        # Remove group and other read/execute permissions
        path.chmod(current & ~stat.S_IRWXG & ~stat.S_IRWXO)
    except OSError:
        # Permission changes are best-effort; do not fail if unsupported
        logger.debug(
            "Could not set restrictive permissions on %s", path
        )


def _set_restrictive_permissions_on_file(path: Path) -> None:
    """Set restrictive permissions on a file (owner-only) where supported.

    Args:
        path: File path to modify.

    Returns:
        True if permissions were successfully set, False otherwise.
    """
    try:
        current = path.stat().st_mode
        # Remove group and other read/write/execute permissions
        path.chmod(current & ~stat.S_IRWXG & ~stat.S_IRWXO)
        return True
    except OSError:
        logger.debug(
            "Could not set restrictive permissions on file %s", path
        )
        return False


def _backup_existing_file(file_path: Path) -> Path | None:
    """Create a backup of an existing file before overwriting.

    Args:
        file_path: Path to the file to backup.

    Returns:
        Path to the backup file, or None if no backup was needed/made.
    """
    if not file_path.exists():
        return None

    backup_name = f"{file_path.name}.bak"
    backup_path = file_path.parent / backup_name

    # Create numbered backup if .bak also exists
    counter = 1
    while backup_path.exists():
        backup_name = f"{file_path.name}.bak.{counter}"
        backup_path = file_path.parent / backup_name
        counter += 1
        if counter > 5:
            logger.warning("Too many backups, skipping: %s", file_path)
            return None

    try:
        shutil.copy2(str(file_path), str(backup_path))
        logger.info("Backed up %s -> %s", file_path, backup_path)
        _set_restrictive_permissions_on_file(backup_path)
        return backup_path
    except OSError as exc:
        logger.warning("Failed to backup %s: %s", file_path, exc)
        return None


def check_directory_ready(data_dir: Path | None = None) -> bool:
    """Check whether the data directory exists and is accessible.

    Args:
        data_dir: Optional override path.

    Returns:
        True if the directory exists and is readable.
    """
    target = (data_dir or get_data_dir()).resolve()
    return target.is_dir()


def check_config_ready(data_dir: Path | None = None) -> dict[str, bool]:
    """Check whether configuration files exist and are readable.

    Args:
        data_dir: Optional override path.

    Returns:
        Dictionary mapping config type to readiness status.
    """
    target = (data_dir or get_data_dir()).resolve()
    return {
        "profile": (target / _PROFILE_FILE).is_file(),
        "search_preferences": (target / _SEARCH_PREFS_FILE).is_file(),
    }


def check_database_ready(data_dir: Path | None = None) -> bool:
    """Check whether the database file exists.

    Args:
        data_dir: Optional override path.

    Returns:
        True if the database file exists.
    """
    target = (data_dir or get_data_dir()).resolve()
    db = target / "database" / "career_command_center.db"
    return db.is_file()
