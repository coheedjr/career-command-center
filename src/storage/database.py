"""SQLite database engine for Career Command Center.

Implements:
  - Explicit, repeatable database initialization.
  - Simple schema versioning with migrations.
  - Foreign key enforcement.
  - Parameterized SQL statements.
  - Transactional writes.
  - Controlled database error handling.
  - Restrictive database permissions where supported.
  - Authoritative atomic ingestion with dedup + upsert + source.
  - Rediscovery-safe upsert preserving metadata and timestamps.
"""

from __future__ import annotations

import json
import logging
import os
import stat
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

logger = logging.getLogger(__name__)

# Current schema version
_CURRENT_SCHEMA_VERSION = 3


# ── SQL Schema ────────────────────────────────────────────────────────

CREATE_SCHEMA_SQL = """\
-- Schema version: 3

CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS canonical_jobs (
    canonical_id       TEXT PRIMARY KEY,
    employer           TEXT NOT NULL,
    title              TEXT NOT NULL,
    location           TEXT,
    work_arrangement   TEXT,
    original_posting_text TEXT DEFAULT '',
    compensation_json  TEXT,
    employer_requisition_id TEXT,
    content_fingerprint TEXT,
    posting_status     TEXT DEFAULT 'discovered',
    first_discovered_at TEXT NOT NULL,
    last_seen_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_sources (
    id                         INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_job_id           TEXT NOT NULL REFERENCES canonical_jobs(canonical_id)
                                   ON DELETE CASCADE,
    source_id                  TEXT NOT NULL,
    external_posting_id        TEXT,
    original_source_url        TEXT,
    employer_application_url   TEXT,
    first_discovered_at        TEXT NOT NULL,
    last_seen_at               TEXT NOT NULL,
    UNIQUE(canonical_job_id, source_id, external_posting_id),
    UNIQUE(source_id, external_posting_id)
);

CREATE TABLE IF NOT EXISTS opportunity_decisions (
    decision_id                TEXT PRIMARY KEY,
    canonical_job_id           TEXT NOT NULL REFERENCES canonical_jobs(canonical_id),
    evaluation_timestamp       TEXT NOT NULL,
    opportunity_disposition    TEXT NOT NULL,
    candidacy_priority         TEXT NOT NULL,
    decision_json              TEXT NOT NULL DEFAULT '',
    reasons_json               TEXT,
    clarification_flags        TEXT NOT NULL DEFAULT '{}',
    evaluation_json            TEXT
);

CREATE TABLE IF NOT EXISTS application_records (
    application_id             TEXT PRIMARY KEY,
    canonical_job_id           TEXT NOT NULL REFERENCES canonical_jobs(canonical_id),
    status                     TEXT NOT NULL DEFAULT 'queued',
    first_seen_at              TEXT NOT NULL,
    last_updated_at            TEXT NOT NULL,
    confirmed_prior_application INTEGER NOT NULL DEFAULT 0,
    submission_confirmed       INTEGER
);

CREATE TABLE IF NOT EXISTS discovery_runs (
    run_id                    TEXT PRIMARY KEY,
    source_id                 TEXT NOT NULL,
    search_query              TEXT,
    started_at                TEXT NOT NULL,
    completed_at              TEXT,
    status                    TEXT NOT NULL DEFAULT 'running',
    discovered_count          INTEGER NOT NULL DEFAULT 0,
    imported_count            INTEGER NOT NULL DEFAULT 0,
    error_summary             TEXT
);
"""


class StorageError(Exception):
    """Base error for storage operations."""


class DatabaseError(StorageError):
    """Error during database operations."""


class DuplicateKeyError(StorageError):
    """Error when a unique constraint is violated."""


class JobNotFoundError(StorageError):
    """Error when a requested job is not found."""


class StorageEngine:
    """SQLite storage engine with schema management.

    All SQL uses parameterized statements. All writes are wrapped in
    transactions. Foreign keys are enforced.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path.resolve()

    @contextmanager
    def _connect(self) -> Generator[Any, None, None]:
        """Context manager for database connections.

        Enables foreign keys and uses write-ahead logging.
        """
        import sqlite3
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _ensure_permissions(self) -> None:
        """Set restrictive permissions on the database file where supported."""
        if not self.db_path.exists():
            return
        try:
            current = self.db_path.stat().st_mode
            # Remove group and other permissions
            self.db_path.chmod(current & ~stat.S_IRWXG & ~stat.S_IRWXO)
        except OSError:
            logger.debug(
                "Could not set restrictive permissions on %s", self.db_path
            )

    def initialize(self) -> dict[str, Any]:
        """Initialize the database with the current schema.

        Safe to call multiple times. Only creates tables that do not
        already exist. Updates the schema version if needed.

        Returns:
            Dictionary with initialization result details.
        """
        # Ensure parent directory exists
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        result: dict[str, Any] = {
            "db_path": str(self.db_path),
            "initialized": False,
            "migrated": False,
        }

        with self._connect() as conn:
            # Check existing version (may fail if no schema yet)
            try:
                row = conn.execute(
                    "SELECT version FROM schema_version "
                    "ORDER BY version DESC LIMIT 1"
                ).fetchone()
                current_version = row["version"] if row else None
            except Exception:
                # Schema doesn't exist yet - fresh database
                current_version = None

            if current_version is None:
                # Fresh initialization
                conn.executescript(CREATE_SCHEMA_SQL)
                conn.execute(
                    "INSERT INTO schema_version (version, applied_at) "
                    "VALUES (?, ?)",
                    (_CURRENT_SCHEMA_VERSION,
                     datetime.now(timezone.utc).isoformat()),
                )
                conn.commit()
                result["initialized"] = True
                result["version"] = _CURRENT_SCHEMA_VERSION
                logger.info(
                    "Database initialized at %s (version %d)",
                    self.db_path, _CURRENT_SCHEMA_VERSION,
                )
            else:
                # Check if migration is needed
                if current_version < _CURRENT_SCHEMA_VERSION:
                    self._migrate(conn, current_version)
                    result["migrated"] = True
                    result["version"] = _CURRENT_SCHEMA_VERSION
                else:
                    result["version"] = current_version

        self._ensure_permissions()
        return result

    def _migrate(
        self, conn: sqlite3.Connection, from_version: int
    ) -> None:
        """Run schema migrations from one version to another.

        Args:
            conn: Active database connection.
            from_version: Current schema version.
        """
        if from_version >= _CURRENT_SCHEMA_VERSION:
            return

        logger.info(
            "Migrating database from version %d to %d",
            from_version, _CURRENT_SCHEMA_VERSION,
        )

        # Migration from v1 to v2: add content_fingerprint column
        if from_version < 2:
            try:
                conn.execute(
                    "ALTER TABLE canonical_jobs "
                    "ADD COLUMN content_fingerprint TEXT"
                )
            except Exception:
                # Column may already exist from a prior partial migration
                logger.debug(
                    "content_fingerprint column may already exist"
                )

        # Migration from v2 to v3: add evaluation_json column for
        # persisting full evaluation artifacts alongside decisions.
        if from_version < 3:
            try:
                conn.execute(
                    "ALTER TABLE opportunity_decisions "
                    "ADD COLUMN evaluation_json TEXT"
                )
            except Exception:
                logger.debug(
                    "evaluation_json column may already exist"
                )

        conn.execute(
            "UPDATE schema_version SET version = ?",
            (_CURRENT_SCHEMA_VERSION,),
        )
        conn.commit()

    # ── Job Operations ──────────────────────────────────────────────

    def upsert_job(
        self,
        canonical_id: str,
        *,
        employer: str,
        title: str,
        location: str | None = None,
        work_arrangement: str | None = None,
        original_posting_text: str = "",
        compensation_json: str | None = None,
        employer_requisition_id: str | None = None,
        content_fingerprint: str | None = None,
        posting_status: str = "discovered",
        first_discovered_at: datetime | None = None,
        last_seen_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Insert or update a canonical job record.

        Args:
            canonical_id: Stable canonical job identifier.
            employer: Employer name.
            title: Job title.
            location: Job location (optional).
            work_arrangement: Remote/Hybrid/On-site (optional).
            original_posting_text: Full text of the original posting.
            compensation_json: JSON-encoded compensation data (optional).
            employer_requisition_id: Employer's requisition ID (optional).
            content_fingerprint: SHA-256 hash of normalized posting text.
            posting_status: Current posting status.
            first_discovered_at: When the job was first discovered.
            last_seen_at: When the job was last seen.

        Returns:
            Dictionary with action taken (inserted/updated) and record.
        """
        fd = first_discovered_at or datetime.now(timezone.utc)
        ls = last_seen_at or datetime.now(timezone.utc)

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT canonical_id FROM canonical_jobs WHERE canonical_id = ?",
                (canonical_id,),
            ).fetchone()

            if existing:
                conn.execute(
                    "UPDATE canonical_jobs SET "
                    "employer = ?, title = ?, location = ?, "
                    "work_arrangement = ?, original_posting_text = ?, "
                    "compensation_json = ?, employer_requisition_id = ?, "
                    "content_fingerprint = ?, posting_status = ?, "
                    "last_seen_at = ? "
                    "WHERE canonical_id = ?",
                    (
                        employer, title, location, work_arrangement,
                        original_posting_text, compensation_json,
                        employer_requisition_id, content_fingerprint,
                        posting_status, ls.isoformat(), canonical_id,
                    ),
                )
                action = "updated"
            else:
                conn.execute(
                    "INSERT INTO canonical_jobs "
                    "(canonical_id, employer, title, location, "
                    "work_arrangement, original_posting_text, "
                    "compensation_json, employer_requisition_id, "
                    "content_fingerprint, posting_status, "
                    "first_discovered_at, last_seen_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        canonical_id, employer, title, location,
                        work_arrangement, original_posting_text,
                        compensation_json, employer_requisition_id,
                        content_fingerprint, posting_status,
                        fd.isoformat(), ls.isoformat(),
                    ),
                )
                action = "inserted"

            conn.commit()
            record = self.get_job_by_id(canonical_id)

        return {"action": action, "record": record}

    def get_job_by_id(self, canonical_id: str) -> dict[str, Any] | None:
        """Retrieve a job by its canonical ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM canonical_jobs WHERE canonical_id = ?",
                (canonical_id,),
            ).fetchone()
            if row is None:
                return None
            return dict(row)

    def list_jobs(
        self,
        *,
        status: str | None = None,
        employer: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """List jobs with optional filters."""
        conditions: list[str] = []
        params: list[Any] = []

        if status:
            conditions.append("posting_status = ?")
            params.append(status)
        if employer:
            conditions.append("employer = ?")
            params.append(employer)

        where = ""
        if conditions:
            where = "WHERE " + " AND ".join(conditions)

        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM canonical_jobs {where} "
                "ORDER BY last_seen_at DESC LIMIT ?",
                (*params, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_job_by_source(
        self,
        source_id: str,
        external_posting_id: str,
    ) -> dict[str, Any] | None:
        """Find a job via its source record."""
        with self._connect() as conn:
            row = conn.execute(
                """SELECT cj.* FROM canonical_jobs cj
                   JOIN job_sources js
                     ON js.canonical_job_id = cj.canonical_id
                   WHERE js.source_id = ? AND js.external_posting_id = ?""",
                (source_id, external_posting_id),
            ).fetchone()
            return dict(row) if row else None

    def get_job_by_requisition(
        self,
        employer: str,
        requisition_id: str,
    ) -> dict[str, Any] | None:
        """Find a job via employer requisition ID."""
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM canonical_jobs
                   WHERE employer = ? AND employer_requisition_id = ?""",
                (employer, requisition_id),
            ).fetchone()
            return dict(row) if row else None

    def get_job_by_application_url(
        self,
        employer_application_url: str,
    ) -> dict[str, Any] | None:
        """Find a job via its normalized employer application URL."""
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM canonical_jobs cj
                   JOIN job_sources js
                     ON js.canonical_job_id = cj.canonical_id
                   WHERE js.employer_application_url = ?""",
                (employer_application_url,),
            ).fetchone()
            return dict(row) if row else None

    def get_job_by_content_fingerprint(
        self,
        content_fingerprint: str,
        employer: str,
        title: str,
        location: str | None = None,
    ) -> dict[str, Any] | None:
        """Find a job via content fingerprint and matching context.

        Uses the stored content_fingerprint column plus employer,
        title, and optional location for matching.
        """
        with self._connect() as conn:
            if location:
                row = conn.execute(
                    """SELECT * FROM canonical_jobs
                       WHERE content_fingerprint = ?
                         AND employer = ? AND title = ?
                         AND location = ?""",
                    (content_fingerprint, employer, title, location),
                ).fetchone()
            else:
                row = conn.execute(
                    """SELECT * FROM canonical_jobs
                       WHERE content_fingerprint = ?
                         AND employer = ? AND title = ?""",
                    (content_fingerprint, employer, title),
                ).fetchone()
            return dict(row) if row else None

    # ── Job Source Operations ───────────────────────────────────────

    def upsert_source(
        self,
        canonical_job_id: str,
        *,
        source_id: str,
        external_posting_id: str | None = None,
        original_source_url: str | None = None,
        employer_application_url: str | None = None,
        content_fingerprint: str | None = None,
        first_discovered_at: datetime | None = None,
        last_seen_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Insert or update a job source record.

        Uses UPSERT (ON CONFLICT) to handle duplicates without errors.
        """
        fd = first_discovered_at or datetime.now(timezone.utc)
        ls = last_seen_at or datetime.now(timezone.utc)

        with self._connect() as conn:
            # Check if this exact source+external_id combo exists
            # Use IS NULL for safe NULL comparison
            existing = conn.execute(
                """SELECT id FROM job_sources
                   WHERE canonical_job_id = ?
                     AND source_id = ?
                     AND (external_posting_id = ?
                          OR (external_posting_id IS NULL AND ? IS NULL))""",
                (canonical_job_id, source_id, external_posting_id,
                 external_posting_id),
            ).fetchone()

            if existing:
                conn.execute(
                    """UPDATE job_sources SET
                       last_seen_at = ?,
                       original_source_url = COALESCE(?, original_source_url),
                       employer_application_url = COALESCE(?, employer_application_url)
                       WHERE id = ?""",
                    (ls.isoformat(), original_source_url,
                     employer_application_url, existing["id"]),
                )
                action = "source_updated"
            else:
                conn.execute(
                    """INSERT INTO job_sources
                       (canonical_job_id, source_id, external_posting_id,
                        original_source_url, employer_application_url,
                        first_discovered_at, last_seen_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        canonical_job_id, source_id, external_posting_id,
                        original_source_url, employer_application_url,
                        fd.isoformat(), ls.isoformat(),
                    ),
                )
                action = "source_inserted"

            conn.commit()

        return {"action": action}

    def get_sources_for_job(
        self, canonical_job_id: str
    ) -> list[dict[str, Any]]:
        """Retrieve all source records for a canonical job."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM job_sources WHERE canonical_job_id = ? "
                "ORDER BY first_discovered_at",
                (canonical_job_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    # ── Opportunity Decision Operations ─────────────────────────────

    def store_decision(
        self,
        decision: dict[str, Any],
        *,
        canonical_job_id: str,
    ) -> dict[str, Any]:
        """Store an opportunity decision.

        Preserves evaluation history - new decisions are appended,
        not replacing previous ones.

        Args:
            decision: Decision data (disposition, priority, reasons, flags).
                May also include "evaluation_fingerprint" and "evaluation_json".
            canonical_job_id: Associated canonical job.

        Returns:
            Dictionary with action taken and decision record.
        """
        import uuid

        disposition = decision.get("opportunity_disposition", "REVIEW")
        priority = decision.get("candidacy_priority", "UNASSESSED")
        reasons = decision.get("reasons", [])
        flags = decision.get("clarification_flags", {})
        evaluation_json = decision.pop("evaluation_json", None)

        decision_id = f"dec-{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)

        # Serialize reasons and flags to JSON
        reasons_json = json.dumps(reasons) if reasons else None
        flags_json = json.dumps(flags)

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO opportunity_decisions
                   (decision_id, canonical_job_id, evaluation_timestamp,
                    opportunity_disposition, candidacy_priority,
                    decision_json, reasons_json, clarification_flags,
                    evaluation_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    decision_id, canonical_job_id,
                    now.isoformat(), disposition, priority,
                    json.dumps(decision), reasons_json,
                    json.dumps(flags),
                    json.dumps(evaluation_json) if evaluation_json else None,
                ),
            )
            conn.commit()

        return {
            "decision_id": decision_id,
            "canonical_job_id": canonical_job_id,
            "disposition": disposition,
            "priority": priority,
            "timestamp": now.isoformat(),
        }

    def get_decisions_for_job(
        self, canonical_job_id: str
    ) -> list[dict[str, Any]]:
        """Retrieve all decision records for a canonical job."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM opportunity_decisions "
                "WHERE canonical_job_id = ? "
                "ORDER BY evaluation_timestamp DESC",
                (canonical_job_id,),
            ).fetchall()
            result = []
            for row in rows:
                record = dict(row)
                # Parse JSON fields
                record["decision_json"] = json.loads(record["decision_json"])
                record["reasons"] = (
                    json.loads(record["reasons_json"])
                    if record["reasons_json"] else []
                )
                record["clarification_flags"] = json.loads(
                    record["clarification_flags"] or "{}"
                )
                record["evaluation_json"] = (
                    json.loads(record["evaluation_json"])
                    if record.get("evaluation_json")
                    else None
                )
                result.append(record)
            return result

    # ── Application Operations ──────────────────────────────────────

    def store_application(
        self,
        application_id: str,
        canonical_job_id: str,
        *,
        status: str = "queued",
        confirmed_prior_application: bool = False,
    ) -> dict[str, Any]:
        """Store or update an application record."""
        now = datetime.now(timezone.utc)

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT application_id FROM application_records "
                "WHERE application_id = ?",
                (application_id,),
            ).fetchone()

            if existing:
                conn.execute(
                    """UPDATE application_records SET
                       canonical_job_id = ?, status = ?,
                       last_updated_at = ?,
                       confirmed_prior_application = ?
                       WHERE application_id = ?""",
                    (
                        canonical_job_id, status, now.isoformat(),
                        int(confirmed_prior_application),
                        application_id,
                    ),
                )
                action = "updated"
            else:
                conn.execute(
                    """INSERT INTO application_records
                       (application_id, canonical_job_id, status,
                        first_seen_at, last_updated_at,
                        confirmed_prior_application, submission_confirmed)
                       VALUES (?, ?, ?, ?, ?, ?, NULL)""",
                    (
                        application_id, canonical_job_id, status,
                        now.isoformat(), now.isoformat(),
                        int(confirmed_prior_application),
                    ),
                )
                action = "inserted"

            conn.commit()

        return {"action": action, "application_id": application_id}

    def get_application(
        self, application_id: str
    ) -> dict[str, Any] | None:
        """Retrieve an application record by ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM application_records "
                "WHERE application_id = ?",
                (application_id,),
            ).fetchone()
            if row is None:
                return None
            record = dict(row)
            record["confirmed_prior_application"] = bool(
                record["confirmed_prior_application"]
            )
            record["submission_confirmed"] = (
                record["submission_confirmed"]
                if record["submission_confirmed"] is not None
                else None
            )
            return record

    def has_applied_to_job(
        self, canonical_job_id: str
    ) -> bool:
        """Check whether the candidate has previously applied to a job.

        Used by the decision engine to exclude already-applied opportunities
        from the application queue.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT application_id FROM application_records "
                "WHERE canonical_job_id = ? AND confirmed_prior_application = 1",
                (canonical_job_id,),
            ).fetchone()
            return row is not None

    def list_applications(
        self,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """List application records with optional status filter."""
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM application_records "
                    "WHERE status = ? ORDER BY last_updated_at DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM application_records "
                    "ORDER BY last_updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            result = []
            for row in rows:
                record = dict(row)
                record["confirmed_prior_application"] = bool(
                    record["confirmed_prior_application"]
                )
                record["submission_confirmed"] = (
                    record["submission_confirmed"]
                    if record["submission_confirmed"] is not None
                    else None
                )
                result.append(record)
            return result

    # ── Discovery Run Operations ────────────────────────────────────

    def record_discovery_run(
        self,
        run_id: str,
        source_id: str,
        *,
        search_query: str | None = None,
        status: str = "completed",
        discovered_count: int = 0,
        imported_count: int = 0,
        error_summary: str | None = None,
        completed_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Record a discovery run."""
        now = datetime.now(timezone.utc)

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO discovery_runs
                   (run_id, source_id, search_query, started_at,
                    completed_at, status, discovered_count,
                    imported_count, error_summary)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id, source_id, search_query,
                    now.isoformat(),
                    (completed_at or now).isoformat()
                    if status == "completed" else None,
                    status, discovered_count, imported_count,
                    error_summary,
                ),
            )
            conn.commit()

        return {"run_id": run_id, "status": status}

    def list_discovery_runs(
        self, limit: int = 50
    ) -> list[dict[str, Any]]:
        """List recent discovery runs."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM discovery_runs "
                "ORDER BY started_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    # ── Authoritative Ingestion (Fix 1 & Fix 2) ─────────────────────

    def ingest_job(
        self,
        *,
        source_id: str,
        external_posting_id: str | None = None,
        employer_requisition_id: str | None = None,
        employer: str,
        title: str,
        location: str | None = None,
        work_arrangement: str | None = None,
        original_posting_text: str = "",
        compensation_json: str | None = None,
        content_fingerprint: str | None = None,
        employer_application_url: str | None = None,
        original_source_url: str | None = None,
        posting_status: str = "discovered",
    ) -> dict[str, Any]:
        """Authoritative atomic ingestion of a job record.

        Encapsulates dedup check + canonical ID resolution + upsert +
        source upsert all in one transaction.  Future adapters must
        reuse this method.

        Rediscovery policy (Fix 2):
        - If the job already exists (via dedup match), refresh last_seen_at
          on both the canonical job and the source record.
        - Preserve first_discovered_at on the canonical job.
        - Preserve existing metadata (compensation, requisition, location,
          posting text, posting status) via COALESCE-like logic: new
          values are only written if the existing column is NULL or empty.
        - Add new provenance source records without creating redundant
          records for the same source+external_id.
        - Persist employer application URLs from the incoming record.
        - Preserve existing application and decision history.

        Args:
            source_id: Source identifier (e.g. "linkedin", "workday").
            external_posting_id: External posting ID from the source.
            employer_requisition_id: Employer's requisition ID.
            employer: Employer name.
            title: Job title.
            location: Job location (optional).
            work_arrangement: Remote/Hybrid/On-site (optional).
            original_posting_text: Full text of the posting.
            compensation_json: JSON-encoded compensation data.
            content_fingerprint: SHA-256 of normalized posting text.
            employer_application_url: Job-specific application URL.
            original_source_url: Original source URL.
            posting_status: Posting status.

        Returns:
            Dictionary with action ("inserted"/"updated"/"duplicate"),
            canonical_id, and signals_used.
        """
        from src.storage.dedup import (
            check_duplicate,
            determine_dedup_key,
            _content_hash,
        )

        now = datetime.now(timezone.utc)

        # Compute content fingerprint if not provided
        if not content_fingerprint and original_posting_text:
            content_fingerprint = _content_hash(original_posting_text)

        with self._connect() as conn:
            # Step 1: Dedup check
            existing_id = check_duplicate(
                self,
                source_id=source_id,
                external_posting_id=external_posting_id,
                employer_requisition_id=employer_requisition_id,
                employer=employer,
                title=title,
                location=location,
                original_posting_text=original_posting_text,
                employer_application_url=employer_application_url,
            )

            if existing_id:
                # Rediscovery: update last_seen_at and enrich description
                # if the incoming text provides better formatting.
                existing_job = conn.execute(
                    "SELECT original_posting_text, content_fingerprint "
                    "FROM canonical_jobs WHERE canonical_id = ?",
                    (existing_id,),
                ).fetchone()

                update_fields: list[str] = ["last_seen_at = ?"]
                update_values: list[Any] = [now.isoformat()]

                # Update original_posting_text if the new text has
                # better formatting (more newlines) or is non-empty
                # and the stored text is missing structure.
                stored_text = existing_job["original_posting_text"] if existing_job else ""
                if (
                    original_posting_text
                    and "\n" in original_posting_text
                    and (
                        not stored_text
                        or "\n" not in stored_text
                        or len(original_posting_text) > len(stored_text)
                    )
                ):
                    update_fields.append("original_posting_text = ?")
                    update_values.append(original_posting_text)

                # Update content fingerprint if the new text differs
                # (even semantically identical text with different
                # formatting will produce a different fingerprint).
                if content_fingerprint:
                    stored_fp = existing_job["content_fingerprint"] if existing_job else None
                    if stored_fp != content_fingerprint:
                        update_fields.append("content_fingerprint = ?")
                        update_values.append(content_fingerprint)

                if update_fields:
                    query = (
                        f"UPDATE canonical_jobs SET "
                        + ", ".join(update_fields)
                        + " WHERE canonical_id = ?"
                    )
                    update_values.append(existing_id)
                    conn.execute(query, update_values)

                # Upsert source record (adds new source provenance
                # without creating duplicates for same source+external_id)
                fd = now  # For new source records, use current time
                ls = now
                existing_src = conn.execute(
                    """SELECT id FROM job_sources
                       WHERE canonical_job_id = ?
                         AND source_id = ?
                         AND (external_posting_id = ?
                              OR (external_posting_id IS NULL AND ? IS NULL))""",
                    (existing_id, source_id, external_posting_id,
                     external_posting_id),
                ).fetchone()

                if existing_src:
                    conn.execute(
                        """UPDATE job_sources SET
                           last_seen_at = ?,
                           original_source_url = COALESCE(?, original_source_url),
                           employer_application_url = COALESCE(?, employer_application_url)
                           WHERE id = ?""",
                        (
                            ls.isoformat(), original_source_url,
                            employer_application_url, existing_src["id"],
                        ),
                    )
                else:
                    conn.execute(
                        """INSERT INTO job_sources
                           (canonical_job_id, source_id, external_posting_id,
                            original_source_url, employer_application_url,
                            first_discovered_at, last_seen_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (
                            existing_id, source_id, external_posting_id,
                            original_source_url, employer_application_url,
                            fd.isoformat(), ls.isoformat(),
                        ),
                    )

                conn.commit()
                return {
                    "action": "duplicate",
                    "canonical_id": existing_id,
                    "signals_used": ["dedup_match"],
                }

            # Step 2: Derive canonical ID from strongest signal
            canonical_id, employer_for_id, signals_used = (
                determine_dedup_key(
                    source_id=source_id,
                    external_posting_id=external_posting_id,
                    employer_requisition_id=employer_requisition_id,
                    employer=employer,
                    title=title,
                    location=location,
                    original_posting_text=original_posting_text,
                    employer_application_url=employer_application_url,
                )
            )

            # Step 3: Upsert canonical job
            fd = now  # First discovered = now for new jobs
            ls = now
            conn.execute(
                "INSERT INTO canonical_jobs "
                "(canonical_id, employer, title, location, "
                "work_arrangement, original_posting_text, "
                "compensation_json, employer_requisition_id, "
                "content_fingerprint, posting_status, "
                "first_discovered_at, last_seen_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    canonical_id, employer, title, location,
                    work_arrangement, original_posting_text,
                    compensation_json, employer_requisition_id,
                    content_fingerprint, posting_status,
                    fd.isoformat(), ls.isoformat(),
                ),
            )

            # Step 4: Upsert source record
            conn.execute(
                """INSERT INTO job_sources
                   (canonical_job_id, source_id, external_posting_id,
                    original_source_url, employer_application_url,
                    first_discovered_at, last_seen_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    canonical_id, source_id, external_posting_id,
                    original_source_url, employer_application_url,
                    fd.isoformat(), ls.isoformat(),
                ),
            )

            conn.commit()

            return {
                "action": "inserted",
                "canonical_id": canonical_id,
                "signals_used": signals_used,
            }

    # ── Database Info ───────────────────────────────────────────────

    def get_status(self) -> dict[str, Any]:
        """Get database status information."""
        with self._connect() as conn:
            try:
                row = conn.execute(
                    "SELECT version FROM schema_version "
                    "ORDER BY version DESC LIMIT 1"
                ).fetchone()
            except Exception:
                row = None

            try:
                job_count = conn.execute(
                    "SELECT COUNT(*) as cnt FROM canonical_jobs"
                ).fetchone()["cnt"]
            except Exception:
                job_count = 0

            try:
                source_count = conn.execute(
                    "SELECT COUNT(*) as cnt FROM job_sources"
                ).fetchone()["cnt"]
            except Exception:
                source_count = 0

            try:
                decision_count = conn.execute(
                    "SELECT COUNT(*) as cnt FROM opportunity_decisions"
                ).fetchone()["cnt"]
            except Exception:
                decision_count = 0

            try:
                application_count = conn.execute(
                    "SELECT COUNT(*) as cnt FROM application_records"
                ).fetchone()["cnt"]
            except Exception:
                application_count = 0

            return {
                "path": str(self.db_path),
                "exists": self.db_path.exists(),
                "schema_version": row["version"] if row else None,
                "job_count": job_count,
                "source_count": source_count,
                "decision_count": decision_count,
                "application_count": application_count,
            }
