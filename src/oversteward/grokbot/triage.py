# ABOUTME: MIDDLE service for the grokbot sweep — which open grokbot issues still await a verdict,
# ABOUTME: and the record verb that verifies a verdict's ref, posts it as a comment, and closes when final.

"""The grokbot sweep (OS#861): the ninth session-start sweep.

Grokbot, an outside marketing agent, files issues for estate sessions in one
repository under one label; filing is its ping. This sweep reads every open
issue carrying that label and says which still await a session's verdict.

**Handled** has one meaning: an open issue is handled only when its newest
comment is an ``answered`` verdict this module wrote. Everything else awaits a
verdict — no comment at all, any comment Grokbot or anyone else wrote, a reply
after an answer, and an open issue whose newest verdict is ``fixed`` or
``moved`` (both close the issue, so it was reopened, or its close failed). A
verdict comment opens with :data:`MARKER_PREFIX`, an HTML comment no one writes
by hand, and is recognised only at the very start of the body, so prose that
mentions or quotes a verdict is not one.

``record`` checks everything before it writes anything: the issue is open and
carries the label, the ref is well formed, and a ``moved`` ref names an issue
that exists. Only then does it post the comment, and, for a final verdict,
close the issue.

Configuration is a ``grokbot:`` block on exactly one ``registry.yaml`` context
(``label: <name>``). No block, a malformed one, a repository or label GitHub
answers 404 for: :class:`NotConfigured`. Any other failed read or write:
:class:`GrokbotUnreadable`. A verdict that does not verify:
:class:`VerdictError`, with nothing written.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from oversteward.board.config import RepoRef, github_repos_from_registry
from oversteward.grokbot.source import GhError, IssueState, NotFoundError, OpenIssue

FIXED, MOVED, ANSWERED = "fixed", "moved", "answered"
VERDICTS = (FIXED, MOVED, ANSWERED)
#: A final verdict closes the issue; ``answered`` leaves it open for Grokbot's reply.
FINAL_VERDICTS = frozenset({FIXED, MOVED})
MARKER_PREFIX = "<!-- oversteward:grokbot-verdict"
_MARKER = re.compile(r"\A<!-- oversteward:grokbot-verdict (fixed|moved|answered) -->")
_MOVED_REF = re.compile(r"\A(?P<repo>[\w.-]+(?:/[\w.-]+)?)#(?P<number>[0-9]+)\Z")

_EXPLAIN = {
    FIXED: "An estate session fixed this; closing.",
    MOVED: "Moved to the issue above, where the work continues; closing here.",
    ANSWERED: (
        "Answered; left open for your reply. A new comment here puts it back in the "
        "session's queue."
    ),
}


class NotConfigured(Exception):
    """Nothing to look at: no grokbot block, or a repository or label that does not exist."""


class GrokbotUnreadable(Exception):
    """GitHub could not be read or written; nothing read may be reported."""


class VerdictError(Exception):
    """The verdict does not verify; nothing was written."""


class GrokbotSource(Protocol):
    def require_repo(self, repo: RepoRef) -> None: ...

    def require_label(self, repo: RepoRef, label: str) -> None: ...

    def open_issues(self, repo: RepoRef, label: str) -> tuple[OpenIssue, ...]: ...

    def issue(self, full_name: str, number: int) -> IssueState: ...

    def comment(self, full_name: str, number: int, body: str) -> None: ...

    def close(self, full_name: str, number: int) -> None: ...


@dataclass(frozen=True, slots=True)
class GrokbotConfig:
    repo: RepoRef
    label: str


def config_from_registry(registry: dict[str, Any]) -> GrokbotConfig:
    """The one context carrying a ``grokbot:`` block, with its label; anything else is refused."""
    contexts = [c for c in registry.get("contexts") or [] if c.get("grokbot")]
    if not contexts:
        raise NotConfigured("no registry.yaml context carries a grokbot: block")
    if len(contexts) > 1:
        names = ", ".join(str(c.get("id")) for c in contexts)
        raise NotConfigured(f"more than one context carries a grokbot: block ({names})")
    context = contexts[0]
    found = github_repos_from_registry({"contexts": [context]})
    block, repo = context["grokbot"], (found[0] if found else None)
    label = block.get("label") if isinstance(block, dict) else None
    if repo is None or not isinstance(label, str) or not label.strip():
        raise NotConfigured(
            f"context {context.get('id')!r}: grokbot: needs a label and a GitHub https repo URL"
        )
    return GrokbotConfig(repo=repo, label=label.strip())


def verdict_of(comment: str | None) -> str | None:
    """The verdict a comment records, or ``None`` when it is not a verdict comment."""
    match = _MARKER.match(comment or "")
    return match[1] if match else None


def is_handled(issue: OpenIssue) -> bool:
    """Whether an open issue's newest comment is an ``answered`` verdict."""
    return verdict_of(issue.last_comment) == ANSWERED


@dataclass(frozen=True, slots=True)
class SweepResult:
    config: GrokbotConfig
    issues: tuple[OpenIssue, ...]

    @property
    def awaiting(self) -> tuple[OpenIssue, ...]:
        return tuple(i for i in self.issues if not is_handled(i))

    @property
    def answered(self) -> tuple[OpenIssue, ...]:
        return tuple(i for i in self.issues if is_handled(i))


def sweep(config: GrokbotConfig, source: GrokbotSource) -> SweepResult:
    """Every open issue carrying the label; the repository and label must exist."""
    try:
        source.require_repo(config.repo)
        source.require_label(config.repo, config.label)
    except NotFoundError as exc:
        raise NotConfigured(
            f"{config.repo.full_name} or its {config.label!r} label does not exist: {exc}"
        ) from exc
    except GhError as exc:
        raise GrokbotUnreadable(str(exc)) from exc
    try:
        issues = source.open_issues(config.repo, config.label)
    except GhError as exc:
        raise GrokbotUnreadable(str(exc)) from exc
    return SweepResult(config=config, issues=issues)


@dataclass(frozen=True, slots=True)
class Ruling:
    key: str
    verdict: str
    ref: str
    closed: bool


def _read(source: GrokbotSource, full_name: str, number: int) -> IssueState | None:
    """The issue, or ``None`` when GitHub says there is none; other failures are unreadable."""
    try:
        return source.issue(full_name, number)
    except NotFoundError:
        return None
    except GhError as exc:
        raise GrokbotUnreadable(str(exc)) from exc


def _check_target(config: GrokbotConfig, source: GrokbotSource, number: int) -> str:
    key = f"{config.repo.full_name}#{number}"
    state = _read(source, config.repo.full_name, number)
    if state is None or state.is_pull:
        raise VerdictError(f"{key} is not an issue")
    if not state.is_open:
        raise VerdictError(f"{key} is not open")
    if config.label not in state.labels:
        raise VerdictError(f"{key} does not carry the {config.label!r} label")
    return key


def _check_moved_ref(
    config: GrokbotConfig, source: GrokbotSource, number: int, ref: str,
    repos: Mapping[str, str],
) -> None:
    match = _MOVED_REF.match(ref)
    if match is None:
        raise VerdictError(f"moved needs --ref <repo>#<issue>, not {ref!r}")
    repo, target = match["repo"], int(match["number"])
    full_name = repo if "/" in repo else repos.get(repo)
    if full_name is None:
        raise VerdictError(f"{repo!r} is not a registry context or an owner/name")
    if full_name == config.repo.full_name and target == number:
        raise VerdictError("an issue cannot be moved to itself")
    state = _read(source, full_name, target)
    if state is None or state.is_pull:
        raise VerdictError(f"moved ref {ref} is not an existing issue")


def verdict_comment(verdict: str, ref: str) -> str:
    """The comment ``record`` posts: the marker, then the verdict and ref for Grokbot to read."""
    return f"{MARKER_PREFIX} {verdict} -->\n**Verdict: {verdict}** — {ref}\n\n{_EXPLAIN[verdict]}\n"


def record(
    config: GrokbotConfig,
    source: GrokbotSource,
    number: int,
    verdict: str,
    ref: str,
    *,
    repos: Mapping[str, str],
) -> Ruling:
    """Verify, then post the verdict on ``number``, then close it if the verdict is final.

    ``repos`` maps registry ids to ``owner/name``, for a ``moved`` ref written
    as ``<repo>#<n>``.
    """
    if verdict not in VERDICTS:
        raise VerdictError(f"unknown verdict {verdict!r}")
    ref = ref.strip()
    if not ref or "\n" in ref:
        raise VerdictError("--ref must be one non-empty line")
    key = _check_target(config, source, number)
    if verdict == MOVED:
        _check_moved_ref(config, source, number, ref, repos)
    ruling = Ruling(key=key, verdict=verdict, ref=ref, closed=verdict in FINAL_VERDICTS)
    return _write_verdict(config, source, number, ruling)


def _write_verdict(
    config: GrokbotConfig, source: GrokbotSource, number: int, ruling: Ruling
) -> Ruling:
    """Post the verdict comment, then close the issue if the verdict is final."""
    try:
        source.comment(config.repo.full_name, number, verdict_comment(ruling.verdict, ruling.ref))
    except GhError as exc:
        raise GrokbotUnreadable(f"{ruling.key}: the verdict comment was not posted: {exc}") from exc
    if ruling.closed:
        try:
            source.close(config.repo.full_name, number)
        except GhError as exc:
            raise GrokbotUnreadable(
                f"{ruling.key}: verdict posted but the close failed, so the sweep keeps it "
                f"awaiting; record it again: {exc}"
            ) from exc
    return ruling


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def render_sweep(result: SweepResult) -> str:
    """Numbers and titles only: an issue body or comment is never printed."""
    config, awaiting = result.config, result.awaiting
    lines = [
        f"grokbot sweep — {_plural(len(result.issues), f'{config.label} issue')} open in "
        f"{config.repo.full_name}, {len(awaiting)} awaiting a verdict"
    ]
    if awaiting:
        lines.append(f"Awaiting a verdict ({len(awaiting)}):")
        lines.extend(f"  #{issue.number} — {issue.title}" for issue in awaiting)
        lines.append(
            f"Record: scripts/grokbot_triage.py record <n> {'|'.join(VERDICTS)} --ref <ref>"
        )
    if result.answered:
        lines.append(f"Answered, open for a reply ({len(result.answered)}):")
        lines.extend(f"  #{issue.number} — {issue.title}" for issue in result.answered)
    return "\n".join(lines) + "\n"


def render_record(ruling: Ruling) -> str:
    outcome = "closed" if ruling.closed else "left open"
    return f"recorded {ruling.key}: {ruling.verdict} → {ruling.ref}, {outcome}"
