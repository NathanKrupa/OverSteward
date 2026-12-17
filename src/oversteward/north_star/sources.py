# ABOUTME: INNER connectors for the north-star review: a repo's scorecard command, run in its checkout,
# ABOUTME: and the pull requests merged to its integration branch, read from GitHub page by page.

"""What the weekly north-star review reads from outside OverSteward.

:class:`ScorecardCli` runs the command a context declares as
``north_star.scorecard`` from that repo's checkout and hands back its exit code
and stdout, unjudged; :mod:`oversteward.north_star.review` decides what they
mean. A command whose first word names a console script in the checkout's own
``.venv/bin`` runs that script, since no venv is active when the sweep runs.

:class:`GithubMergedPulls` reads every pull request merged to a branch since a
moment, through GitHub's search a page at a time, and proves the read complete
against the search's own count, so a short read is a
:class:`~oversteward.board.client.TruncatedReadError`, never a quieter week.
"""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from oversteward.board.client import GhError, Runner, TruncatedReadError, gh_json

#: Seconds a scorecard command may run before the read is abandoned.
DEFAULT_TIMEOUT_SECONDS = 600.0

#: Pages read before a merged-PR list is refused as incomplete (search answers 1,000 at most).
MAX_PAGES = 10

_MERGED = """
query($q: String!, $cursor: String) {
  search(query: $q, type: ISSUE, first: 100, after: $cursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { number title body mergedAt } }
  }
}
"""


class ScorecardUnavailableError(RuntimeError):
    """The scorecard command could not be started, or ran past its timeout."""


@dataclass(frozen=True)
class ScorecardRun:
    """What the scorecard command left behind: its exit code and its stdout."""

    returncode: int
    stdout: str


@dataclass(frozen=True)
class MergedPull:
    """One pull request merged to the branch: its number, title, body and merge time."""

    number: int
    title: str
    body: str
    merged_at: str


class ScorecardCli:
    """Runs a declared scorecard command in a repo's checkout."""

    def __init__(
        self,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        run: Callable[..., Any] = subprocess.run,
    ) -> None:
        self._timeout = timeout
        self._run = run

    @staticmethod
    def argv(command: str, checkout: Path) -> list[str]:
        words = shlex.split(command)
        local = checkout / ".venv" / "bin" / words[0]
        if local.is_file():
            words[0] = str(local)
        return words

    def __call__(self, command: str, checkout: Path) -> ScorecardRun:
        argv = self.argv(command, checkout)
        try:
            proc = self._run(
                argv,
                cwd=checkout,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=self._timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ScorecardUnavailableError(
                f"`{command}` timed out after {self._timeout:.0f}s in {checkout}"
            ) from exc
        except OSError as exc:
            raise ScorecardUnavailableError(
                f"could not run `{command}` in {checkout}: {type(exc).__name__}"
            ) from exc
        return ScorecardRun(returncode=proc.returncode, stdout=proc.stdout or "")


def search_query(full_name: str, branch: str, since: datetime) -> str:
    """The search that finds the pull requests merged to ``branch`` at or after ``since``."""
    moment = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"repo:{full_name} is:pr is:merged base:{branch} merged:>={moment}"


class GithubMergedPulls:
    """Reads the pull requests merged to one branch since a moment, proved complete."""

    def __init__(self, *, run: Runner = gh_json) -> None:
        self._run = run

    def __call__(self, full_name: str, branch: str, since: datetime) -> list[MergedPull]:
        query = search_query(full_name, branch, since)
        rows: dict[int, MergedPull] = {}
        totals: set[int] = set()
        cursor: list[str] = []
        try:
            for _ in range(MAX_PAGES):
                connection = self._page(query, cursor)
                totals.add(int(connection["issueCount"]))
                for node in connection["nodes"]:
                    pull = _pull(node)
                    rows[pull.number] = pull
                if not connection["pageInfo"]["hasNextPage"]:
                    break
                cursor = ["-f", f"cursor={connection['pageInfo']['endCursor']}"]
            else:
                raise TruncatedReadError(f"{full_name}: merged PRs ran past {MAX_PAGES} pages")
        except (KeyError, TypeError, ValueError) as exc:
            raise GhError(f"{full_name}: merged PRs came back unreadable: {exc!r}") from exc
        if len(totals) != 1 or len(rows) != next(iter(totals)):
            counted = ", ".join(str(total) for total in sorted(totals))
            raise TruncatedReadError(
                f"{full_name}: read {len(rows)} merged PRs but GitHub counts {counted}"
                " — the read is incomplete"
            )
        return sorted(rows.values(), key=lambda pull: pull.number)

    def _page(self, query: str, cursor: list[str]) -> dict:
        data = self._run(["api", "graphql", "-f", f"query={_MERGED}", "-f", f"q={query}", *cursor])
        if data.get("errors"):
            raise GhError(f"GraphQL errors {data['errors']}")
        return data["data"]["search"]


def _pull(node: dict) -> MergedPull:
    return MergedPull(
        number=int(node["number"]),
        title=str(node.get("title") or ""),
        body=str(node.get("body") or ""),
        merged_at=str(node["mergedAt"]),
    )


__all__ = [
    "GhError",
    "GithubMergedPulls",
    "MergedPull",
    "ScorecardCli",
    "ScorecardRun",
    "ScorecardUnavailableError",
    "search_query",
]
