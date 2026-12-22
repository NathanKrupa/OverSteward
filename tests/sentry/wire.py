# ABOUTME: A stand-in for the Sentry API's wire: canned bodies and Link headers, no network and no token.
# ABOUTME: Every number, date and title is synthetic; only the shapes and reason names are Sentry's.

from __future__ import annotations

import json
import urllib.parse

from oversteward.sentry.client import SentryClient

from .fakes import AG, GS, LAST_SEEN, TOKEN

#: Four days of outcomes, oldest first: enough for "before", "yesterday" and "today".
DAYS = ("2026-03-01", "2026-03-02", "2026-03-03", "2026-03-04")

ACCEPTED = ("accepted", "none")
OVER_QUOTA = ("rate_limited", "error_usage_exceeded")
BACKOFF = ("client_discard", "ratelimit_backoff")
MONITOR_OVER_QUOTA = ("rate_limited", "over_quota")
UNKNOWN_MONITOR = ("invalid", "invalid_monitor")

PROJECT_IDS = {AG: "101", GS: "202"}


def stats_body(error: dict | None = None, monitor: dict | None = None) -> dict:
    """A stats_v2 body from ``{(outcome, reason): daily counts}`` for each category."""
    groups = [
        {
            "by": {"category": category, "outcome": outcome, "reason": reason},
            "totals": {"sum(quantity)": sum(counts)},
            "series": {"sum(quantity)": list(counts)},
        }
        for category, rows in (("error", error), ("monitor", monitor))
        for (outcome, reason), counts in (rows or {}).items()
    ]
    return {"intervals": [f"{day}T00:00:00Z" for day in DAYS], "groups": groups}


def monitor_row(slug: str, status: str = "disabled", *, project: str = AG) -> dict:
    """One cron monitor. ``disabled`` is what Sentry calls one it has no seat for."""
    return {
        "slug": slug,
        "name": slug,
        "status": status,
        "isMuted": False,
        "project": {"id": PROJECT_IDS[project], "slug": project},
    }


def issue_row(short_id: str) -> dict:
    return {
        "id": short_id.lower(),
        "shortId": short_id,
        "title": "synthetic failure",
        "firstSeen": LAST_SEEN,
        "lastSeen": LAST_SEEN,
        "count": 1,
    }


class Response:
    def __init__(self, body: bytes, link: str | None) -> None:
        self._body = body
        self.headers = {"Link": link} if link is not None else {}

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> bool:
        return False

    def read(self) -> bytes:
        return self._body


def link_header(cursor: str, *, more: bool) -> str:
    """The Link header Sentry sends on every page, first and last included."""
    url = "https://sentry.io/api/0/anything/"
    return (
        f'<{url}?cursor=0:0:1>; rel="previous"; results="false"; cursor="0:0:1", '
        f'<{url}?cursor={cursor}>; rel="next"; results="{str(more).lower()}"; cursor="{cursor}"'
    )


class SentryWire:
    """Routes a request to its canned answer. ``pages`` are the issue pages of the one project.

    ``stats`` is the organization's outcomes, ``project_stats`` those of one project by
    slug, and ``monitors`` the cron monitors. Any of them may be an exception to raise.
    ``monitor_pages`` answers the monitor list in pages instead.
    """

    def __init__(
        self,
        pages: list[list[dict]] | None = None,
        stats=None,
        *,
        monitors=(),
        monitor_pages: list[list[dict]] | None = None,
        project_stats: dict | None = None,
    ) -> None:
        self.monitor_pages = monitor_pages
        self.monitors = monitors
        self.project_stats = {PROJECT_IDS[k]: v for k, v in (project_stats or {}).items()}
        self.pages = pages if pages is not None else [[]]
        self.stats = stats if stats is not None else stats_body()
        self.requests: list = []

    def __call__(self, request, timeout=None) -> Response:
        self.requests.append(request)
        url = urllib.parse.urlsplit(request.full_url)
        query = urllib.parse.parse_qs(url.query)
        if url.path.endswith("/stats_v2/"):
            if "project" in query:
                return self._answer(self.project_stats.get(query["project"][0], stats_body()))
            return self._answer(self.stats)
        if url.path.endswith("/monitors/"):
            if self.monitor_pages is not None:
                return self._page(self.monitor_pages, query)
            return self._answer(self.monitors)
        if url.path.endswith("/issues/"):
            return self._page(self.pages, query)
        return self._page([[{"slug": AG, "name": AG}]], query)

    @staticmethod
    def _answer(body) -> Response:
        if isinstance(body, Exception):
            raise body
        return Response(json.dumps(body).encode(), link_header("1", more=False))

    @staticmethod
    def _page(pages: list, query: dict) -> Response:
        index = int(query.get("cursor", ["0"])[0])
        link = link_header(str(index + 1), more=index + 1 < len(pages))
        return Response(json.dumps(pages[index]).encode(), link)

    def client(self) -> SentryClient:
        return SentryClient(TOKEN, opener=self)
