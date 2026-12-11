"""Discovery engine and configuration models.

Implements the discovery orchestration workflow:
  1. Load configured discovery sources from search_preferences.yaml.
  2. Initialize a discovery run record (non-dry-run only).
  3. Retrieve published jobs from each configured source.
  4. Validate response structure before processing.
  5. Normalize each posting through the adapter.
  6. Pass normalized records to StorageEngine.ingest_job().
  7. Preserve canonical job identity and source provenance.
  8. Update discovery run counts and completion status.
  9. Record controlled failures without corrupting the database.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import Settings
from src.data_dir import search_preferences_path
from src.discovery.base import DiscoverySource
from src.discovery.exceptions import DiscoveryError
from src.loader import load_search_preferences
from src.storage import StorageEngine
from src.storage.records import DiscoveryRun

logger = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class DiscoverySourceConfig:
    """Configuration for a single discovery source."""

    adapter_name: str
    employer: str | None = None
    board_token: str | None = None
    timeout: int = 30
    max_retries: int = 3
    limit: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DiscoverySourceConfig":
        """Create a DiscoverySourceConfig from a YAML dict.

        Validates the actual supported source configuration.

        Args:
            data: Dict with keys like adapter_name, board_token, employer.

        Returns:
            A validated DiscoverySourceConfig.

        Raises:
            ValueError: If required fields are missing.
        """
        adapter_name = data.get("adapter_name", "")
        if not adapter_name:
            raise ValueError(
                "discovery_sources must specify 'adapter_name'"
            )

        # Supported adapter names
        SUPPORTED = {"greenhouse"}
        if adapter_name not in SUPPORTED:
            raise ValueError(
                f"Unsupported discovery adapter: {adapter_name}. "
                f"Supported: {', '.join(sorted(SUPPORTED))}"
            )

        board_token = data.get("board_token")
        if not board_token:
            raise ValueError(
                f"Discovery source '{adapter_name}' must specify 'board_token'"
            )

        return cls(
            adapter_name=adapter_name,
            employer=data.get("employer"),
            board_token=board_token,
            timeout=data.get("timeout", 30),
            max_retries=data.get("max_retries", 3),
            limit=data.get("limit"),
        )


@dataclasses.dataclass(frozen=True)
class DiscoveryConfig:
    """Aggregated discovery configuration from search_preferences.yaml."""

    sources: list[DiscoverySourceConfig]
    preferences: Any  # SearchPreferences (loaded but not used for discovery)

    @classmethod
    def from_preferences(
        cls,
        prefs: Any,
    ) -> "DiscoveryConfig":
        """Build a DiscoveryConfig from SearchPreferences.

        Args:
            prefs: A SearchPreferences instance.

        Returns:
            A DiscoveryConfig with resolved source configurations.
        """
        raw_sources = prefs.discovery_sources or []
        source_configs: list[DiscoverySourceConfig] = []

        for raw in raw_sources:
            if not isinstance(raw, dict):
                logger.warning(
                    "Skipping non-dict discovery source config: %s", raw
                )
                continue
            try:
                cfg = DiscoverySourceConfig.from_dict(raw)
                source_configs.append(cfg)
            except ValueError as exc:
                logger.warning("Invalid discovery source config: %s", exc)

        return cls(
            sources=source_configs,
            preferences=prefs,
        )


@dataclasses.dataclass
class DiscoverySummary:
    """Concise summary of a discovery run.

    Tracks per-source and aggregate counts, plus failures.
    """

    sources_attempted: list[str] = dataclasses.field(default_factory=list)
    sources_completed: list[str] = dataclasses.field(default_factory=list)
    sources_failed: list[str] = dataclasses.field(default_factory=list)
    postings_retrieved: int = 0
    postings_ingested: int = 0
    postings_skipped: int = 0
    new_canonical_jobs: int = 0
    existing_canonical_jobs: int = 0
    source_records_added: int = 0
    source_records_refreshed: int = 0
    failures: list[str] = dataclasses.field(default_factory=list)

    def to_output_lines(self) -> list[str]:
        """Format the summary for CLI output."""
        lines = [
            f"  Sources attempted:       {len(self.sources_attempted)}",
            f"  Sources completed:       {len(self.sources_completed)}",
            f"  Sources failed:          {len(self.sources_failed)}",
            f"  Postings retrieved:      {self.postings_retrieved}",
            f"  Postings ingested:       {self.postings_ingested}",
            f"  Postings skipped:        {self.postings_skipped}",
            f"  New canonical jobs:      {self.new_canonical_jobs}",
            f"  Existing canonical:      {self.existing_canonical_jobs}",
            f"  Source records added:    {self.source_records_added}",
            f"  Source records refreshed: {self.source_records_refreshed}",
        ]
        if self.failures:
            lines.append(f"  Failures: {len(self.failures)}")
            for failure in self.failures:
                lines.append(f"    - {failure}")
        return lines


class DiscoveryEngine:
    """Orchestrates the discovery workflow.

    Connects configured discovery sources to the storage engine,
    normalizes postings, and ingests them atomically.

    Failure isolation:
      - One failing source does not prevent other configured sources
        from completing.
      - Individual posting ingestion failures are logged and counted
        but do not stop processing subsequent postings.
    """

    def __init__(
        self,
        storage: StorageEngine,
        settings: Settings | None = None,
    ) -> None:
        """Initialize the discovery engine.

        Args:
            storage: The storage engine to use for ingestion.
            settings: Application settings (used for timeout defaults).
        """
        self.storage = storage
        self.settings = settings

    def load_config(
        self,
        preferences_path: str | None = None,
    ) -> DiscoveryConfig:
        """Load discovery configuration from search_preferences.yaml.

        Args:
            preferences_path: Optional override for the preferences file path.

        Returns:
            A DiscoveryConfig with resolved source configurations.

        Raises:
            FileNotFoundError: If preferences file not found.
            ValueError: If preferences file is malformed.
        """
        path = (
            search_preferences_path()
            if preferences_path is None
            else Path(preferences_path)
        )
        prefs = load_search_preferences(path)
        return DiscoveryConfig.from_preferences(prefs)

    def run(
        self,
        config: DiscoveryConfig,
        source_filter: str | None = None,
        board_filter: str | None = None,
        global_limit: int | None = None,
        dry_run: bool = False,
    ) -> DiscoverySummary:
        """Execute a full discovery run across configured sources.

        One failing source does not prevent other configured sources
        from completing.

        Args:
            config: The discovery configuration.
            source_filter: If set, only process this adapter name.
            board_filter: If set, only process this board token.
            global_limit: Maximum postings per source.
            dry_run: If True, retrieve and preview without persistent writes.

        Returns:
            A DiscoverySummary with run results.
        """
        summary = DiscoverySummary()

        # Filter configured sources
        active_sources = []
        for src_cfg in config.sources:
            if source_filter and src_cfg.adapter_name != source_filter:
                continue
            if board_filter and src_cfg.board_token != board_filter:
                continue
            active_sources.append(src_cfg)

        if not active_sources:
            logger.info("No configured sources match filters.")
            summary.sources_attempted = [
                s.adapter_name for s in config.sources
            ]
            return summary

        for src_cfg in active_sources:
            source_label = f"{src_cfg.adapter_name}/{src_cfg.board_token}"
            summary.sources_attempted.append(source_label)
            self._run_source(
                src_cfg,
                config,
                global_limit=global_limit,
                dry_run=dry_run,
                summary=summary,
            )

        return summary

    def _run_source(
        self,
        src_cfg: DiscoverySourceConfig,
        config: DiscoveryConfig,
        *,
        global_limit: int | None = None,
        dry_run: bool,
        summary: DiscoverySummary,
    ) -> None:
        """Run discovery for a single source.

        Args:
            src_cfg: Configuration for this source.
            config: Full discovery configuration.
            global_limit: Overall limit.
            dry_run: If True, skip database writes.
            summary: Accumulator for results.
        """
        source_label = f"{src_cfg.adapter_name}/{src_cfg.board_token}"
        adapter = None

        try:
            adapter = self._instantiate_adapter(src_cfg, config)
        except Exception as exc:
            logger.error(
                "Failed to instantiate adapter %s: %s",
                source_label,
                exc,
            )
            summary.sources_failed.append(source_label)
            summary.failures.append(f"{source_label}: setup error — {exc}")
            return

        try:
            raw_jobs = adapter.fetch_jobs(limit=src_cfg.limit)
        except Exception as exc:
            logger.error(
                "Failed to fetch jobs from %s: %s",
                source_label,
                exc,
            )
            summary.sources_failed.append(source_label)
            summary.failures.append(
                f"{source_label}: fetch error — {exc}"
            )
            return
        finally:
            # Always close the HTTP client after use
            adapter.close()

        retrieved = len(raw_jobs)
        summary.postings_retrieved += retrieved

        logger.info(
            "Retrieved %d jobs from %s",
            retrieved,
            source_label,
        )

        # Record discovery run (non-dry-run only, with accurate counts)
        if not dry_run:
            self._record_discovery_run(
                src_cfg,
                discovered_count=retrieved,
                dry_run=False,
            )

        # Ingest each posting — isolate failures per posting
        # Note: postings_retrieved is already set to len(raw_jobs) above;
        # in dry-run mode we simply skip the DB writes below.
        for job_record in raw_jobs:
            if dry_run:
                continue

            try:
                result = self.storage.ingest_job(
                    source_id=job_record["source_id"],
                    external_posting_id=job_record.get(
                        "external_posting_id"
                    ),
                    employer_requisition_id=job_record.get(
                        "employer_requisition_id"
                    ),
                    employer=job_record["employer"],
                    title=job_record["title"],
                    location=job_record.get("location"),
                    work_arrangement=job_record.get(
                        "work_arrangement"
                    ),
                    original_posting_text=job_record.get(
                        "original_posting_text", ""
                    ),
                    compensation_json=(
                        json.dumps(job_record["compensation"])
                        if job_record.get("compensation")
                        else None
                    ),
                    employer_application_url=job_record.get(
                        "employer_application_url"
                    ),
                    original_source_url=job_record.get(
                        "original_source_url"
                    ),
                )

                if result["action"] == "inserted":
                    summary.new_canonical_jobs += 1
                    summary.source_records_added += 1
                elif result["action"] == "duplicate":
                    summary.existing_canonical_jobs += 1
                    summary.source_records_refreshed += 1

                summary.postings_ingested += 1

            except Exception as exc:
                # Isolate ingestion failure — don't stop processing
                summary.postings_skipped += 1
                logger.warning(
                    "Failed to ingest job %s from %s: %s",
                    job_record.get("external_posting_id", "?"),
                    source_label,
                    exc,
                )

        summary.sources_completed.append(source_label)

    def _instantiate_adapter(
        self,
        src_cfg: DiscoverySourceConfig,
        config: DiscoveryConfig,
    ) -> DiscoverySource:
        """Create an adapter instance from configuration.

        Args:
            src_cfg: Source configuration.
            config: Full discovery configuration.

        Returns:
            A DiscoverySource implementation.
        """
        from src.discovery.adapters.greenhouse import (
            GreenhouseAdapter,
        )

        adapter_map = {
            "greenhouse": GreenhouseAdapter,
        }

        adapter_cls = adapter_map.get(src_cfg.adapter_name)
        if adapter_cls is None:
            raise ValueError(
                f"No adapter registered for: {src_cfg.adapter_name}"
            )

        kwargs: dict[str, Any] = {
            "board_token": src_cfg.board_token,
            "employer": src_cfg.employer,
            "timeout": src_cfg.timeout,
            "max_retries": src_cfg.max_retries,
        }

        return adapter_cls(**kwargs)  # type: ignore[arg-type]

    def _record_discovery_run(
        self,
        src_cfg: DiscoverySourceConfig,
        *,
        discovered_count: int = 0,
        imported_count: int | None = None,
        status: str = "completed",
        dry_run: bool,
    ) -> None:
        """Record a discovery run in the database.

        Uses accurate ingestion counts.  If imported_count is not
        provided, defaults to discovered_count.

        Args:
            src_cfg: Source configuration.
            discovered_count: Number of jobs the API returned.
            imported_count: Number of jobs actually ingested;
                defaults to discovered_count if not provided.
            status: Run status ("completed", "failed", etc.).
            dry_run: If True, don't persist.
        """
        if dry_run:
            return

        run_id = f"run-{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)
        imported = imported_count if imported_count is not None else discovered_count

        self.storage.record_discovery_run(
            run_id=run_id,
            source_id=f"{src_cfg.adapter_name}:{src_cfg.board_token}",
            search_query=None,
            status=status,
            discovered_count=discovered_count,
            imported_count=imported,
            completed_at=now,
        )


# ── CLI Convenience Functions ─────────────────────────────────────────


def discover_jobs(
    settings: Settings | None = None,
    *,
    source_filter: str | None = None,
    board_filter: str | None = None,
    limit: int | None = None,
    dry_run: bool = False,
    preferences_path: str | None = None,
    db_path: str | None = None,
    summary_callback: Any = None,
) -> DiscoverySummary:
    """High-level entry point for job discovery.

    Loads config, runs discovery, and returns a summary.

    Args:
        settings: Optional application settings.
        source_filter: Only process this adapter name.
        board_filter: Only process this board token.
        limit: Maximum postings per source.
        dry_run: If True, no persistent writes.
        preferences_path: Override search_preferences.yaml path.
        db_path: Override database path.
        summary_callback: Optional callable(summary_lines) for output.

    Returns:
        DiscoverySummary with run results.
    """
    from src.data_dir import database_path

    if dry_run:
        # Dry-run: use an in-memory database that won't persist.
        db_path_resolved = Path(":memory:")
    elif db_path:
        db_path_resolved = Path(db_path).resolve()
    else:
        db_path_resolved = database_path()

    storage = StorageEngine(db_path_resolved)
    storage.initialize()

    engine = DiscoveryEngine(storage, settings=settings)
    config = engine.load_config(preferences_path)

    # Apply the CLI --limit override
    if limit is not None:
        config = dataclasses.replace(
            config,
            sources=[
                dataclasses.replace(src, limit=limit)
                for src in config.sources
            ],
        )

    summary = engine.run(
        config,
        source_filter=source_filter,
        board_filter=board_filter,
        global_limit=limit,
        dry_run=dry_run,
    )

    # Print summary
    lines = summary.to_output_lines()
    for line in lines:
        print(line)

    return summary
