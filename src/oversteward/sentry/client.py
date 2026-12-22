# ABOUTME: INNER connector for the Sentry REST API — lists unresolved issues and resolves them.
# ABOUTME: Token is injected via __init__; only client_from_env() reads the environment (ARCH-020).

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path

from .models import (
    CATEGORY_ERROR,
    CATEGORY_MONITOR,
    OutcomeRow,
    Outcomes,
    SentryIssue,
    SentryMonitor,
    SentryProject,
)

# Repo root: src/oversteward/sentry/client.py -> up three parents.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DOTENV_PATH = _REPO_ROOT / ".env"

TOKEN_ENV = "SENTRY_API_TOKEN"
DEFAULT_ORG = "the-almoner-llc"
DEFAULT_BASE_URL = "https://sentry.io/api/0"
DEFAULT_TIMEOUT = 30.0
DEFAULT_PAGE_SIZE = 100
UNRESOLVED_QUERY = "is:unresolved"
RESOLVED_STATUS = "resolved"
#: Far more pages than any project here fills; reaching it means the paging is broken.
MAX_PAGES = 100
#: The part of a Link header that says whether another page follows, and its cursor.
_NEXT_LINK = re.compile(r'rel="next";\s*results="(?P<more>true|false)";\s*cursor="(?P<cursor>[^"]+)"')

#: The window the intake is judged over, one count per UTC day.
STATS_PERIOD = "30d"
QUANTITY = "sum(quantity)"


class SentryConfigError(RuntimeError):
    """Raised when the Sentry API token is not configured."""


class SentryUnavailableError(RuntimeError):
    """Raised when Sentry could not be read or written.

    Deliberately distinct from "there was nothing to report": a sweep that could
    not look must never render like a sweep that looked and found nothing.
    """


class SentryClient:
    """Talks to exactly one external system: the Sentry REST API.

    No decisions live here — it fetches, parses, and writes status. What counts
    as triaged, and what to do about an issue, belong to the triage service.
    """

    def __init__(
        self,
        token: str,
        *,
        org: str = DEFAULT_ORG,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        opener: Callable | None = None,
    ) -> None:
        if not token:
            raise ValueError(f"{TOKEN_ENV} must not be empty — build the client via client_from_env().")
        self._token = token
        self.org = org
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._opener = opener if opener is not None else urllib.request.urlopen

    def list_projects(self) -> list[SentryProject]:
        """Every project in the organization, enumerated rather than hardcoded."""
        rows = self._pages(f"/organizations/{urllib.parse.quote(self.org)}/projects/", {})
        return [_project_from_api(row) for row in rows if row.get("slug")]

    def list_unresolved_issues(
        self,
        project_slug: str,
        *,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> list[SentryIssue]:
        """Every unresolved issue of one project, read ``limit`` to a page."""
        path = f"/projects/{urllib.parse.quote(self.org)}/{urllib.parse.quote(project_slug)}/issues/"
        rows = self._pages(path, {"query": UNRESOLVED_QUERY, "limit": limit})
        return [_issue_from_api(row, project_slug) for row in rows]

    def list_monitors(self) -> list[SentryMonitor]:
        """Every cron monitor in the organization, disabled ones included."""
        rows = self._pages(f"/organizations/{urllib.parse.quote(self.org)}/monitors/", {})
        return [_monitor_from_api(row) for row in rows]

    def read_outcomes(self, project_id: str = "") -> Outcomes:
        """What Sentry did with the errors and cron check-ins sent to it, by day.

        For the whole organization, or for one project by its numeric id. The two are
        separate requests because Sentry sends no daily counts when grouping by project.
        """
        query = urllib.parse.urlencode(
            {
                "field": QUANTITY,
                "groupBy": ("category", "outcome", "reason"),
                "category": (CATEGORY_ERROR, CATEGORY_MONITOR),
                "statsPeriod": STATS_PERIOD,
                "interval": "1d",
                **({"project": project_id} if project_id else {}),
            },
            doseq=True,
        )
        path = f"/organizations/{urllib.parse.quote(self.org)}/stats_v2/"
        return _outcomes_from_api(self._request(f"{path}?{query}"))

    def resolve_issue(self, issue_id: str, *, comment: str = "") -> None:
        """Mark an issue resolved — never ignored, so a regression reopens loudly."""
        if comment:
            self._request(
                f"/issues/{urllib.parse.quote(issue_id)}/comments/",
                method="POST",
                payload={"text": comment},
            )
        self._request(
            f"/issues/{urllib.parse.quote(issue_id)}/",
            method="PUT",
            payload={"status": RESOLVED_STATUS},
        )

    def _pages(self, path: str, query: Mapping[str, object]) -> list[dict]:
        """Every row of a paged list. Raises rather than return a list that may be short.

        Only the cursor is taken from the Link header, never its URL: the token
        goes to the configured host alone.
        """
        rows: list[dict] = []
        cursor: dict[str, str] = {}
        for _ in range(MAX_PAGES):
            encoded = urllib.parse.urlencode({**query, **cursor})
            body, link = self._send(f"{path}?{encoded}" if encoded else path)
            page = _decode(body, "GET", path)
            if not isinstance(page, list):
                raise SentryUnavailableError(f"Sentry sent a page that is not a list (GET {path})")
            rows.extend(page)
            following = _NEXT_LINK.search(link)
            if following is None and len(page) >= query.get("limit", DEFAULT_PAGE_SIZE):
                raise SentryUnavailableError(
                    f"Sentry filled a page without saying whether more follow (GET {path})"
                )
            if following is None or following["more"] == "false":
                return rows
            cursor = {"cursor": following["cursor"]}
        raise SentryUnavailableError(f"Sentry still had more after {MAX_PAGES} pages (GET {path})")

    def _request(self, path: str, *, method: str = "GET", payload: dict | None = None):
        """One HTTP round-trip, decoded."""
        body, _link = self._send(path, method=method, payload=payload)
        return _decode(body, method, path)

    def _send(
        self, path: str, *, method: str = "GET", payload: dict | None = None
    ) -> tuple[bytes, str]:
        """One HTTP round-trip. Failures surface as SentryUnavailableError, never as a token.

        The exception chain is deliberately suppressed (``from None``): a
        dispatch transcript renders tracebacks, and the underlying ``HTTPError``
        carries the response object — headers and body included — while adding
        nothing the connector's own message does not already say.
        """
        request = urllib.request.Request(  # noqa: SEC-006 — base_url is injected config, not user input
            f"{self._base_url}{path}",
            data=json.dumps(payload).encode("utf-8") if payload is not None else None,
            method=method,
        )
        request.add_header("Authorization", f"Bearer {self._token}")
        request.add_header("Content-Type", "application/json")
        try:
            with self._opener(request, timeout=self._timeout) as response:
                return response.read(), response.headers.get("Link") or ""
        except urllib.error.HTTPError as exc:
            raise SentryUnavailableError(f"Sentry returned HTTP {exc.code} for {method} {path}") from None
        except urllib.error.URLError as exc:
            raise SentryUnavailableError(f"Sentry unreachable {_where(method, path)}{exc.reason}") from None
        except OSError as exc:
            raise SentryUnavailableError(f"Sentry read failed {_where(method, path)}{exc}") from None


def _where(method: str, path: str) -> str:
    """The call site, as a message prefix. Never carries credentials."""
    return f"({method} {path}): "


def _decode(body: bytes, method: str, path: str):
    """Parse a Sentry response body, or say plainly that it was unreadable."""
    if not body:
        return []
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise SentryUnavailableError(f"Sentry sent unparseable JSON {_where(method, path)}{exc}") from None


def _project_from_api(payload: dict) -> SentryProject:
    """Wire format is the connector's business; the model stays a plain value."""
    slug = str(payload.get("slug", ""))
    return SentryProject(slug=slug, name=str(payload.get("name") or slug))


def _issue_from_api(payload: dict, project_slug: str) -> SentryIssue:
    return SentryIssue(
        id=str(payload.get("id", "")),
        short_id=str(payload.get("shortId", "")),
        project=project_slug,
        title=str(payload.get("title", "")),
        first_seen=str(payload.get("firstSeen") or ""),
        permalink=str(payload.get("permalink") or ""),
        count=int(payload.get("count") or 0),
        last_seen=str(payload.get("lastSeen") or ""),
    )


def _monitor_from_api(payload) -> SentryMonitor:
    """Parse one monitor, refusing one that does not say whose it is or whether it is disabled."""
    try:
        project = payload["project"]
        fields = (payload["slug"], project["slug"], project["id"], payload["status"])
    except (KeyError, TypeError) as exc:
        raise SentryUnavailableError(
            f"Sentry sent a cron monitor in an unknown shape: {type(exc).__name__} {exc}"
        ) from None
    if not all(fields):
        raise SentryUnavailableError("Sentry sent a cron monitor with no slug, project or status")
    slug, project_slug, project_id, status = map(str, fields)
    return SentryMonitor(slug=slug, project=project_slug, project_id=project_id, status=status)


def _outcomes_from_api(payload) -> Outcomes:
    """Parse a stats body, refusing any shape whose counts could not be lined up with their days."""
    try:
        days = tuple(str(moment)[:10] for moment in payload["intervals"])
        rows = tuple(_outcome_row(group, len(days)) for group in payload["groups"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SentryUnavailableError(
            f"Sentry sent outcome counts in an unknown shape: {type(exc).__name__} {exc}"
        ) from None
    if not days:
        raise SentryUnavailableError("Sentry sent outcome counts for no days at all")
    return Outcomes(days=days, rows=rows)


def _outcome_row(group: dict, day_count: int) -> OutcomeRow:
    by, counts = group["by"], tuple(group["series"][QUANTITY])
    if len(counts) != day_count or not all(isinstance(count, int) for count in counts):
        raise ValueError(f"expected {day_count} daily counts")
    return OutcomeRow(
        category=by["category"], outcome=by["outcome"], reason=by["reason"], counts=counts
    )


def resolve_token(
    env: dict[str, str] | None = None,
    dotenv_path: Path | None = None,
) -> str:
    """Read the Sentry API token from the environment (ARCH-020).

    This is the only place that touches ``os.environ``. If the token is not
    already exported, fall back to the OverSteward repo-root ``.env``, parsed
    in-process — never shell-sourced (credential-hygiene.md). An exported value
    wins over ``.env``, matching ``load_dotenv``'s ``override=False`` default.
    """
    source = env if env is not None else os.environ
    token = source.get(TOKEN_ENV) or _token_from_dotenv(dotenv_path)
    if not token:
        raise SentryConfigError(
            f"{TOKEN_ENV} is not set — the Sentry triage sweep needs an API token with "
            "org:read, project:read and event:write scopes. Export it or add it to the "
            "OverSteward repo-root .env."
        )
    return token


def client_from_env(
    env: dict[str, str] | None = None,
    dotenv_path: Path | None = None,
    *,
    org: str = DEFAULT_ORG,
) -> SentryClient:
    """Factory: build a client around the configured token."""
    return SentryClient(resolve_token(env, dotenv_path), org=org)


def _token_from_dotenv(dotenv_path: Path | None) -> str | None:
    """Return the token from a ``.env`` file, or None if unavailable.

    ``dotenv_values`` parses without mutating the process environment; the
    exported-wins ordering is enforced by the caller.
    """
    path = dotenv_path if dotenv_path is not None else _DEFAULT_DOTENV_PATH
    if not path.is_file():
        return None
    from dotenv import dotenv_values  # noqa: PLC0415 — optional dep, imported lazily

    return dotenv_values(path).get(TOKEN_ENV) or None
