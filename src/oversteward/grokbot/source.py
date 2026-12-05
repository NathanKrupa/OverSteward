# ABOUTME: INNER connector for the grokbot sweep — reads one repository's open labelled issues via gh,
# ABOUTME: and makes the sweep's two writes: a verdict comment, and the close a final verdict needs.

"""What the grokbot sweep reads from GitHub, and the writes ``record`` makes.

Open issues are read through GraphQL a page at a time and proved complete
against GitHub's own count (:func:`oversteward.board.client._counted`), so a
short read is a :class:`TruncatedReadError`, never a shorter list. Each issue
comes back with its number, its title and its newest comment, nothing more.
Issue bodies are never requested: they are private data, and what a session
prints can reach a public PR.

A repository or issue GitHub answers 404 for raises :class:`NotFoundError`
(a label it answers 404 for is ``has_label`` returning ``False``); every other
failure, an unreadable payload included, raises :class:`GhError`. Both come from the board's transport, whose runner
this module shares.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

from oversteward.board.client import GhError, NotFoundError, Runner, _counted, gh_json
from oversteward.board.config import RepoRef

_OPEN_ISSUES = """
query($owner: String!, $name: String!, $labels: [String!], $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(states: [OPEN], labels: $labels, first: 100, after: $cursor,
           orderBy: {field: CREATED_AT, direction: ASC}) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes { number title comments(last: 1) { nodes { body } } }
    }
  }
}
"""


@dataclass(frozen=True, slots=True)
class OpenIssue:
    """One open issue: its number, its title, and its newest comment's body (``None``: none)."""

    number: int
    title: str
    last_comment: str | None


@dataclass(frozen=True, slots=True)
class IssueState:
    """One issue or pull request, read by number: what ``record`` checks before it writes."""

    number: int
    is_open: bool
    is_pull: bool
    labels: frozenset[str]


def _open_issue(node: dict) -> OpenIssue:
    comments = node["comments"]["nodes"]
    last = (comments[-1].get("body") or "") if comments else None
    return OpenIssue(number=int(node["number"]), title=str(node.get("title") or ""),
                     last_comment=last)


def _issue_state(payload: dict, where: str) -> IssueState:
    if not isinstance(payload, dict) or not isinstance(payload.get("number"), int):
        raise GhError(f"{where}: gh returned no issue object")
    labels = frozenset(str(label.get("name") or "") for label in payload.get("labels") or ())
    return IssueState(
        number=payload["number"],
        is_open=payload.get("state") == "open",
        is_pull="pull_request" in payload,
        labels=labels,
    )


class GithubGrokbot:
    """The grokbot sweep's GitHub reads, and its writes: one comment, and one close."""

    def __init__(self, *, run: Runner = gh_json) -> None:
        self._run = run

    def require_repo(self, repo: RepoRef) -> None:
        """Return if the repository exists; :class:`NotFoundError` if GitHub says it does not."""
        self._run(["api", f"repos/{repo.full_name}"])

    def has_label(self, repo: RepoRef, label: str) -> bool:
        """Whether the repository defines ``label``; a failure other than 404 raises."""
        try:
            self._run(["api", f"repos/{repo.full_name}/labels/{quote(label, safe='')}"])
        except NotFoundError:
            return False
        return True

    def open_issues(self, repo: RepoRef, label: str) -> tuple[OpenIssue, ...]:
        """Every open issue carrying ``label``, proved complete against GitHub's count."""
        what = f"open {label} issues"
        try:
            nodes = _counted(self._run, _OPEN_ISSUES, repo, "issues", "number", what,
                             labels=[label])
            return tuple(_open_issue(node) for node in nodes)
        except (KeyError, TypeError, ValueError) as exc:
            raise GhError(f"{repo.full_name}: {what} came back unreadable: {exc!r}") from exc

    def issue(self, full_name: str, number: int) -> IssueState:
        """One issue (or pull request) by number."""
        where = f"{full_name}#{number}"
        return _issue_state(self._run(["api", f"repos/{full_name}/issues/{number}"]), where)

    def comment(self, full_name: str, number: int, body: str) -> None:
        self._run(
            ["api", "-X", "POST", f"repos/{full_name}/issues/{number}/comments", "-f", f"body={body}"]
        )

    def close(self, full_name: str, number: int) -> None:
        self._run(
            [
                "api", "-X", "PATCH", f"repos/{full_name}/issues/{number}",
                "-f", "state=closed", "-f", "state_reason=completed",
            ]
        )


__all__ = ["GhError", "GithubGrokbot", "IssueState", "NotFoundError", "OpenIssue"]
