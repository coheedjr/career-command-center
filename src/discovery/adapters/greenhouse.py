"""Greenhouse Job Board API adapter.

Read-only adapter using the documented public Greenhouse Job Board API.

Official documentation:
  https://docs.greenhouse.io/job-board

List postings:
  GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true

The listing response has this structure:

  {
    "jobs": [ ... ],        // array of job objects (NOT "results")
    "meta": {
      "total": 64            // total postings on the board
    }
  }

Each job object includes:
  - id (int) — Greenhouse internal job ID
  - requisition_id (str) — employer's requisition number
  - title (str) — job title
  - company_name (str) — employer display name
  - location (object) — { "name": "City, State" }
  - absolute_url (str) — application URL like
      https://job-boards.greenhouse.io/{board_token}/jobs/{id}
  - content (str) — HTML job description (may be double-escaped)
  - first_published (str | null) — ISO-8601 creation timestamp
  - updated_at (str | null) — ISO-8601 last-modified timestamp
  - pay_scales (list | None) — usually None on listing endpoint
  - departments (list), offices (list), etc.

Compensation detail (pay_scales / pay_input_ranges) is available on the
per-posting detail endpoint (pay_transparency=true) but NOT on the listing.
We defer compensation enrichment to a later workflow.

Uses public GET requests only. No authentication required for public boards.
"""

from __future__ import annotations

import html
import logging
import re
import time
from html.parser import HTMLParser
from typing import Any

import httpx

from src.discovery.base import DiscoverySource
from src.discovery.exceptions import (
    DiscoveryConnectionError,
    DiscoveryHTTPError,
    DiscoveryRateLimitError,
    DiscoveryTimeoutError,
)

logger = logging.getLogger(__name__)

# Default timeout per request (seconds)
_DEFAULT_TIMEOUT = 30
# Maximum retries for transient errors
_MAX_RETRIES = 3
# Base backoff for exponential retry (seconds)
_BACKOFF_BASE = 1.0
# Maximum backoff cap (seconds)
_BACKOFF_MAX = 30

# Expected root key for the jobs listing response
_LISTING_JOBS_KEY = "jobs"

# Fields that are required for a job posting to be considered valid
_VALID_MINIMUM_FIELDS = {"title"}


class GreenhouseAdapter(DiscoverySource):
    """Adapter for the Greenhouse Job Board API.

    Fetches public job postings from a Greenhouse-hosted career board
    and normalizes them into project-standard records.
    """

    BASE_URL = "https://boards-api.greenhouse.io/v1/boards"

    def __init__(
        self,
        board_token: str,
        employer: str | None = None,
        timeout: int = _DEFAULT_TIMEOUT,
        max_retries: int = _MAX_RETRIES,
    ) -> None:
        """Initialize the Greenhouse adapter.

        Args:
            board_token: The Greenhouse board token
                (e.g. 'stokespacetechnologies').
            employer: Human-readable employer name. Defaults to the
                board token if not provided.
            timeout: Request timeout in seconds.
            max_retries: Maximum retry attempts for transient failures.
        """
        self.board_token = board_token
        self.employer = employer or board_token.replace("-", " ").title()
        self.timeout = timeout
        self.max_retries = max_retries
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout),
            headers={"Accept": "application/json"},
        )

    @property
    def source_id(self) -> str:
        return f"greenhouse:{self.board_token}"

    @property
    def adapter_name(self) -> str:
        return "Greenhouse Job Board"

    def fetch_jobs(
        self,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch published job postings from the Greenhouse board.

        Validates that the listing response contains the expected
        ``jobs`` key.  A missing key indicates a malformed or
        unexpected response and raises ``DiscoveryHTTPError``.

        Skips individual postings that lack a valid title but
        continues processing remaining postings.

        Args:
            limit: Optional maximum number of postings to return.

        Returns:
            List of normalized job records.

        Raises:
            DiscoveryConnectionError: On connection failures.
            DiscoveryTimeoutError: On request timeouts.
            DiscoveryHTTPError: On unexpected response structure or
                HTTP errors.
        """
        logger.info(
            "Fetching jobs from Greenhouse board: %s", self.board_token
        )

        # Fetch the listing
        jobs_data = self._fetch_listing()

        # Validate response structure
        if not isinstance(jobs_data, dict):
            raise DiscoveryHTTPError(
                f"Greenhouse listing response is not a JSON object "
                f"(got {type(jobs_data).__name__}). Board: "
                f"{self.board_token}"
            )

        if _LISTING_JOBS_KEY not in jobs_data:
            raise DiscoveryHTTPError(
                f"Greenhouse listing response missing expected "
                f"'{_LISTING_JOBS_KEY}' key. Response keys: "
                f"{list(jobs_data.keys())}. Board: "
                f"{self.board_token}"
            )

        raw_jobs = jobs_data[_LISTING_JOBS_KEY]
        if not isinstance(raw_jobs, list):
            raise DiscoveryHTTPError(
                f"Greenhouse listing 'jobs' field is not an array "
                f"(got {type(raw_jobs).__name__}). Board: "
                f"{self.board_token}"
            )

        total = jobs_data.get("meta", {}).get("total")
        logger.info(
            "Board %s reports %d total postings; listing returned %d",
            self.board_token,
            total if total else "?",
            len(raw_jobs),
        )

        # Normalize each job
        normalized: list[dict[str, Any]] = []
        skipped = 0
        for raw_job in raw_jobs:
            if limit is not None and len(normalized) >= limit:
                break
            try:
                record = self._normalize_job(raw_job)
                if record is not None:
                    normalized.append(record)
                else:
                    skipped += 1
            except Exception as exc:
                # Log but don't fail the entire run for one bad job
                logger.warning(
                    "Failed to normalize Greenhouse job %s: %s",
                    raw_job.get("id", "?"),
                    exc,
                )

        logger.info(
            "Normalized %d jobs from Greenhouse board %s "
            "(skipped %d)",
            len(normalized),
            self.board_token,
            skipped,
        )
        return normalized

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._client.close()

    def __enter__(self) -> "GreenhouseAdapter":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    # ── Fetching ─────────────────────────────────────────────────────

    def _fetch_listing(self) -> dict[str, Any]:
        """Fetch the job listing from the Greenhouse API.

        Returns:
            Parsed JSON response as a dict.

        Raises:
            Discovery*Error: On connection, timeout, or HTTP errors.
        """
        url = f"{self.BASE_URL}/{self.board_token}/jobs"
        params = {"content": "true"}

        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = self._client.get(url, params=params)

                if response.status_code == 200:
                    return response.json()

                if response.status_code == 429:
                    last_error = DiscoveryRateLimitError(
                        f"Rate limited by Greenhouse API (HTTP 429). "
                        f"Board: {self.board_token}"
                    )
                    wait = min(
                        _BACKOFF_BASE * (2 ** attempt),
                        _BACKOFF_MAX,
                    )
                    logger.warning(
                        "Rate limited (attempt %d/%d), retrying in %ds",
                        attempt,
                        self.max_retries,
                        wait,
                    )
                    time.sleep(wait)
                    continue

                if response.status_code >= 500:
                    last_error = DiscoveryHTTPError(
                        f"Server error from Greenhouse API (HTTP "
                        f"{response.status_code}). Board: "
                        f"{self.board_token}",
                        status_code=response.status_code,
                    )
                    wait = min(
                        _BACKOFF_BASE * (2 ** attempt),
                        _BACKOFF_MAX,
                    )
                    logger.warning(
                        "Server error (attempt %d/%d), retrying in %ds",
                        attempt,
                        self.max_retries,
                        wait,
                    )
                    time.sleep(wait)
                    continue

                if response.status_code == 404:
                    raise DiscoveryHTTPError(
                        f"Board not found (HTTP 404). Token: "
                        f"{self.board_token}. The board may be private.",
                        status_code=response.status_code,
                    )

                # Non-retryable client error (400-499 except 429)
                raise DiscoveryHTTPError(
                    f"HTTP {response.status_code} from Greenhouse API: "
                    f"{response.text[:200]}",
                    status_code=response.status_code,
                )

            except httpx.ConnectError as exc:
                last_error = DiscoveryConnectionError(
                    f"Cannot connect to Greenhouse API: {exc}"
                )
                logger.warning(
                    "Connection failed (attempt %d/%d)",
                    attempt,
                    self.max_retries,
                )
            except httpx.TimeoutException as exc:
                last_error = DiscoveryTimeoutError(
                    f"Request timed out: {exc}"
                )
                logger.warning(
                    "Timeout (attempt %d/%d)",
                    attempt,
                    self.max_retries,
                )

        raise last_error or DiscoveryError(
            f"Failed to fetch jobs from board {self.board_token} "
            f"after {self.max_retries} attempts"
        )

    # ── Normalization ────────────────────────────────────────────────

    def _normalize_job(
        self,
        raw: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Normalize a single Greenhouse job into a standard record.

        Returns None (rather than a record) when the posting lacks
        a valid title, indicating it cannot be processed.

        Args:
            raw: Raw job data from the Greenhouse API.

        Returns:
            Normalized job record dict, or None if the posting is
            malformed (missing required fields).
        """
        # Validate minimum required fields
        for field in _VALID_MINIMUM_FIELDS:
            if field not in raw or not raw.get(field):
                logger.info(
                    "Skipping Greenhouse job without %s "
                    "(id=%s)",
                    field,
                    raw.get("id", "?"),
                )
                return None

        job_id = str(raw.get("id", ""))
        # Use requisition_id (not req_id) per the documented API contract
        requisition_id = raw.get("requisition_id") or None
        title = (raw.get("title") or "").strip()

        # Use the employer's own name when available
        company_name = (raw.get("company_name") or "").strip()
        employer = company_name or self.employer

        # Location is a single object with a name field (not an array)
        location = self._extract_location(raw)

        # Do NOT infer work arrangement from description or benefits text.
        # Only explicit structured fields should determine this.
        work_arrangement = self._extract_work_arrangement(raw)

        # Compensation: pay_scales and pay_input_ranges are None on
        # the listing endpoint.  We return None rather than inventing
        # values; enrichment happens later.
        compensation = None

        # Application URL uses the job-boards.greenhouse.io path
        application_url = (raw.get("absolute_url") or None)

        # Source URL for the Greenhouse job board
        source_url = (
            f"https://job-boards.greenhouse.io/"
            f"{self.board_token}/jobs/{job_id}"
        )

        # Decode HTML to plain text for the description.
        # The API may return double-escaped HTML entities
        # (e.g. &amp;lt;p&amp;gt;). We unescape twice, then parse
        # the HTML to preserve structure.
        raw_html = raw.get("content") or ""
        description_text = self._decode_html(raw_html)

        if not description_text.strip():
            description_text = (
                f"Job: {title} at {employer}\nURL: {application_url}"
            )

        # Timestamps per the documented API contract:
        #   first_published — when the posting was initially published
        #   updated_at      — last modification timestamp
        first_published = raw.get("first_published") or None
        updated_at = raw.get("updated_at") or None

        return {
            "source_id": self.source_id,
            "external_posting_id": job_id,
            "employer_requisition_id": requisition_id,
            "employer": employer,
            "title": title,
            "location": location,
            "work_arrangement": work_arrangement,
            "compensation": compensation,
            "original_posting_text": description_text,
            "original_source_url": source_url,
            "employer_application_url": application_url,
            "discovered_at": first_published,
            "updated_at": updated_at,
        }

    def _extract_location(self, raw: dict[str, Any]) -> str | None:
        """Extract location from a Greenhouse job.

        The listing endpoint returns ``location`` as a single object:
        ``{"name": "City, State"}``.

        Args:
            raw: Raw job data.

        Returns:
            Location string or None.
        """
        loc_obj = raw.get("location")
        if isinstance(loc_obj, dict) and loc_obj.get("name"):
            return loc_obj["name"]

        # Fallback: some boards may still return a locations array
        locations = raw.get("locations")
        if locations and isinstance(locations, list):
            names = [
                loc.get("name", "")
                for loc in locations
                if isinstance(loc, dict) and loc.get("name")
            ]
            if names:
                return ", ".join(names)
        return None

    def _extract_work_arrangement(
        self, raw: dict[str, Any]
    ) -> str | None:
        """Extract work arrangement from a Greenhouse job.

        Only uses explicit structured fields (rendering_options).
        Does NOT infer Remote from description or benefits text.

        Args:
            raw: Raw job data.

        Returns:
            Work arrangement string or None if uncertain.
        """
        rendering_opts = raw.get("rendering_options") or {}
        work_arr = (rendering_opts.get("work_arrangement") or "").strip()
        if work_arr:
            return work_arr

        return None

    def _decode_html(self, html_text: str) -> str:
        """Safely decode HTML from a Greenhouse job posting.

        Handles double-escaped HTML entities (e.g. &amp;lt;p&amp;gt;)
        by unescaping twice, then uses the standard-library HTMLParser
        to preserve meaningful structure:

        - Paragraph boundaries (<p>, <br>)
        - Section headings (<h1>–<h6>)
        - List items (<li>)
        - Line breaks (<br/>)
        - HTML entities (decoded via html.unescape)
        - Script/style content removed (not rendered)
        - Escaped and double-escaped HTML supported

        No embedded content is executed.

        Args:
            html_text: Raw HTML string from the Greenhouse API.

        Returns:
            Plain text with structure preserved.
        """
        if not html_text:
            return ""

        # Unescape HTML entities (handles double-escaping)
        text = html.unescape(html_text)
        text = html.unescape(text)

        # Use HTMLParser to preserve meaningful structure
        parser = _GreenhouseHTMLParser()
        parser.feed(text)
        return parser.get_text()


class _GreenhouseHTMLParser(HTMLParser):
    """HTML parser that preserves paragraph, heading, and list structure."""

    # Block-level elements that produce paragraph breaks
    _BLOCK_ELEMENTS = frozenset({
        "p", "h1", "h2", "h3", "h4", "h5", "h6",
        "div", "section", "article", "header", "footer",
        "blockquote", "pre", "table", "ul", "ol", "dl",
    })

    # Elements whose content should be stripped entirely
    _SKIP_ELEMENTS = frozenset({"script", "style", "head"})

    def __init__(self) -> None:
        super().__init__()
        self._output: list[str] = []  # Cumulative cleaned lines
        self._pending: list[str] = []  # Raw parts for current block
        self._skip_depth: int = 0
        self._in_list_item: bool = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()

        # Skip script/style content entirely
        if tag_lower in self._SKIP_ELEMENTS:
            self._skip_depth += 1
            return

        if self._skip_depth > 0:
            return

        # Block elements produce paragraph breaks
        if tag_lower in self._BLOCK_ELEMENTS:
            self._flush_block()
            if tag_lower in ("h1", "h2", "h3", "h4", "h5", "h6"):
                self._pending.append("\n")  # Heading already has break
            elif tag_lower == "p":
                self._pending.append("\n\n")
            elif tag_lower in ("ul", "ol"):
                self._pending.append("\n")

        # Line breaks
        if tag_lower == "br":
            self._pending.append(" ")

        # List items
        if tag_lower == "li":
            self._in_list_item = True
            self._pending.append("- ")

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()

        # Exit skip mode
        if tag_lower in self._SKIP_ELEMENTS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return

        if self._skip_depth > 0:
            return

        # Close list items
        if tag_lower == "li" and self._in_list_item:
            self._in_list_item = False
            self._pending.append("\n")

        # Close block elements
        if tag_lower in self._BLOCK_ELEMENTS:
            self._flush_block()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        self._pending.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth > 0:
            return
        decoded = html.unescape(f"&{name};")
        self._pending.append(decoded)

    def handle_charref(self, name: str) -> None:
        if self._skip_depth > 0:
            return
        prefix = "&#x" if name.startswith("x") else "&#"
        decoded = html.unescape(prefix + name + ";")
        self._pending.append(decoded)

    def _flush_block(self) -> None:
        """Collapse the pending parts into a cleaned line and append to output."""
        if not self._pending:
            return
        # Join all accumulated parts
        text = "".join(self._pending)
        # Collapse excessive whitespace while preserving line breaks
        lines = text.split("\n")
        cleaned_lines: list[str] = []
        for line in lines:
            line = re.sub(r" {2,}", " ", line)
            line = line.strip()
            if line:
                cleaned_lines.append(line)
        self._output.extend(cleaned_lines)
        self._pending = []

    def get_text(self) -> str:
        """Return the final normalized text."""
        self._flush_block()
        return "\n".join(self._output).strip()
