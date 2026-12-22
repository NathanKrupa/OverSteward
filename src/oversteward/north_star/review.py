# ABOUTME: MIDDLE service for the weekly north-star review: which repo is due, its scorecard against last
# ABOUTME: week's, the PRs merged since and the row each names, and the append-only ledger of verdicts.

"""The weekly north-star review (OS#891), the tenth session-start sweep.

A repo that declares ``north_star`` in ``registry.yaml`` (OS#893) is **due**
when no ``reviewed`` verdict has been recorded for it in the last seven days.
A due repo's scorecard command is run from its checkout and each row printed
beside the value recorded with the last verdict; the pull requests merged to
its ``branch`` since that verdict are listed with the ``North star:`` line each
body carries (:func:`oversteward.intake.north_star.north_star_line`), ``none``
when it carries none. A line that matches no row, and does not say ``none``,
``hygiene`` or ``ops``, is listed in a group of its own. Two flags: a week in
which PRs merged and no row moved, and a week in which most merged PRs name no
scorecard row.

The ledger is one JSON object per line, outside git, with three row shapes:

- ``measured`` ``{run, at, repo, measured_at, values, pulls}`` — a due repo
  whose scorecard and merged PRs were both read;
- ``closed`` ``{run, at, repos, due, measured, not_configured, unreadable,
  exit}`` — written by every sweep, zero included, in the same write as its
  ``measured`` rows, so a sweep that never ran cannot read as a quiet one;
- ``reviewed`` ``{at, repo, note, values, measured_run}`` — the verdict
  ``record`` writes, carrying the values of the newest measured row.

A ``measured`` row counts only once its run has a ``closed`` row. A line that
does not parse is :class:`LedgerUnreadable`, never a skip.

Exit codes: **0** measured (due or not), **1** a scorecard, GitHub or the
ledger could not be read, **2** nothing configured: no repo declares a north
star, or a due repo declares no scorecard command (or its command says it has
nothing configured). 1 outranks 2. A due repo with no scorecard prints a
not-configured line and no table, so an unmeasured week is never shown as a
review.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from oversteward.board.client import GhError
from oversteward.intake.north_star import north_star_line
from oversteward.north_star import NorthStar, north_stars
from oversteward.north_star.sources import MergedPull, ScorecardRun, ScorecardUnavailableError

SCHEMA = "north-star-scorecard/1"
STATUSES = frozenset({"met", "below", "unmeasured"})
VERDICTS = ("reviewed",)

#: A repo is due once its last verdict is this old.
DUE_AFTER = timedelta(days=7)
#: ``record`` copies only a measurement this fresh: the sweep read this session.
FRESH_FOR = timedelta(hours=24)

#: Printed in place of a ``North star:`` line a body does not carry.
NO_LINE = "none"

#: What a line says when the work moves no row.
NO_ROW_WORDS = frozenset({NO_LINE, "hygiene", "ops"})
#: Where a line's row ends and its explanation starts: a dash (a hyphen only beside
#: a space or doubled, since row ids hold hyphens), a parenthesis, or a comma or
#: full stop that ends a word.
_EXPLANATION = re.compile(r"[\u2013\u2014(]|--|\s-|-\s|[,.](?=\s|$)")
_SEPARATORS = re.compile(r"[\s_-]+")

MEASURED, CLOSED, REVIEWED = "measured", "closed", "reviewed"
NOT_DUE, NOT_CONFIGURED, UNREADABLE = "not-due", "not-configured", "unreadable"

EXIT_MEASURED, EXIT_UNREADABLE, EXIT_NOT_CONFIGURED = 0, 1, 2

#: The keys each ledger row must carry to be read.
_REQUIRED = {
    MEASURED: frozenset({"run", "at", "repo", "values"}),
    CLOSED: frozenset({"run", "at"}),
    REVIEWED: frozenset({"at", "repo", "values"}),
}

ScorecardRunner = Callable[[str, Path], ScorecardRun]
MergedPulls = Callable[[str, str, datetime], list[MergedPull]]


class ScorecardUnreadable(RuntimeError):
    """The scorecard command ran but its output is not a scorecard this sweep can read."""


class LedgerUnreadable(RuntimeError):
    """The ledger exists but a line in it could not be read. The message names the file and line."""


class RecordError(ValueError):
    """A verdict that cannot be recorded; nothing was written."""


# --- the scorecard --------------------------------------------------------------


@dataclass(frozen=True)
class ScoreRow:
    row: str
    value: Any
    target: Any
    status: str
    evidence: Any


@dataclass(frozen=True)
class Scorecard:
    measured_at: str
    rows: tuple[ScoreRow, ...]

    def values(self) -> dict[str, Any]:
        return {row.row: row.value for row in self.rows}


def parse_scorecard(run: ScorecardRun) -> Scorecard | None:
    """The scorecard a run printed; None when its command says nothing is configured (exit 2).

    Exit 1, any other non-zero exit, an unknown ``schema``, no rows, a row
    without a name, a duplicate name or an unknown status raise
    :class:`ScorecardUnreadable`.
    """
    if run.returncode == EXIT_NOT_CONFIGURED:
        return None
    if run.returncode != 0:
        raise ScorecardUnreadable(f"the scorecard command exited {run.returncode}")
    try:
        doc = json.loads(run.stdout)
    except json.JSONDecodeError as exc:
        raise ScorecardUnreadable(f"the scorecard printed no JSON document: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        schema = doc.get("schema") if isinstance(doc, dict) else None
        raise ScorecardUnreadable(f"unknown scorecard schema {schema!r}; expected {SCHEMA!r}")
    raw_rows = doc.get("rows")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ScorecardUnreadable("the scorecard carries no rows")
    rows = tuple(_score_row(raw, index) for index, raw in enumerate(raw_rows))
    names = [row.row for row in rows]
    if len(set(names)) != len(names):
        raise ScorecardUnreadable(f"the scorecard names a row twice: {names}")
    return Scorecard(measured_at=str(doc.get("measured_at") or ""), rows=rows)


def _score_row(raw: Any, index: int) -> ScoreRow:
    if not isinstance(raw, dict):
        raise ScorecardUnreadable(f"scorecard row {index} is not an object")
    name = raw.get("row")
    if not isinstance(name, str) or not name.strip():
        raise ScorecardUnreadable(f"scorecard row {index} has no name")
    status = raw.get("status")
    if status not in STATUSES:
        raise ScorecardUnreadable(f"scorecard row {name!r} has unknown status {status!r}")
    return ScoreRow(
        row=name,
        value=raw.get("value"),
        target=raw.get("target"),
        status=status,
        evidence=raw.get("evidence"),
    )


# --- the ledger -----------------------------------------------------------------


def stamp(moment: datetime) -> str:
    """``moment`` as the ledger writes it: ISO seconds in UTC."""
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]


class NorthStarLedger:
    """The append-only review ledger at ``path``."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    def append(self, rows: Sequence[dict[str, Any]]) -> None:
        """Append ``rows`` in a single write, so a closing row never lands without its measurements."""
        text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(text)

    def rows(self) -> list[dict[str, Any]]:
        """Every row in file order; an absent file is a ledger nothing has written yet."""
        if not self._path.exists():
            return []
        try:
            text = self._path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise LedgerUnreadable(f"{self._path}: {exc}") from exc
        return [
            self._parse(line, number)
            for number, line in enumerate(text.splitlines(), start=1)
            if line.strip()
        ]

    def _parse(self, line: str, number: int) -> dict[str, Any]:
        try:
            row = json.loads(line)
            missing = _REQUIRED[row["event"]] - set(row)
            if missing:
                raise ValueError(f"{row['event']} row lacks {sorted(missing)}")
            if row["event"] != CLOSED and not isinstance(row["values"], dict):
                raise ValueError(f"{row['event']} row's values are not a mapping")
            _moment(row["at"])
        except (ValueError, KeyError, TypeError) as exc:
            raise LedgerUnreadable(f"{self._path}:{number}: {exc}") from exc
        return row

    def last_review(self, repo: str) -> dict[str, Any] | None:
        """The newest ``reviewed`` row for ``repo``, or None when it was never reviewed."""
        reviews = [row for row in self.rows() if row["event"] == REVIEWED and row["repo"] == repo]
        return max(reviews, key=lambda row: _moment(row["at"]), default=None)

    def last_measurement(self, repo: str) -> dict[str, Any] | None:
        """The newest ``measured`` row for ``repo`` whose run closed."""
        rows = self.rows()
        closed = {row["run"] for row in rows if row["event"] == CLOSED}
        measured = [
            row for row in rows
            if row["event"] == MEASURED and row["repo"] == repo and row["run"] in closed
        ]
        return max(measured, key=lambda row: _moment(row["at"]), default=None)


def _moment(text: Any) -> datetime:
    moment = datetime.fromisoformat(str(text))
    if moment.tzinfo is None:
        raise ValueError(f"timestamp {text!r} carries no UTC offset")
    return moment


# --- one repo's review ----------------------------------------------------------


@dataclass(frozen=True)
class ReviewTarget:
    """A declared north star, with the checkout its scorecard runs in and its GitHub name."""

    star: NorthStar
    checkout: Path | None
    full_name: str


def targets(registry: Mapping[str, Any]) -> list[ReviewTarget]:
    """Every repo declaring a north star, in registry order."""
    contexts = {ctx.get("id"): ctx for ctx in registry.get("contexts") or []}
    found = []
    for star in north_stars(registry):
        ctx = contexts[star.repo]
        url = str(ctx.get("repo") or "")
        local = ctx.get("local_path")
        found.append(
            ReviewTarget(
                star=star,
                checkout=Path(local) if local else None,
                full_name=url.removeprefix("https://github.com/").removesuffix(".git"),
            )
        )
    return found


@dataclass(frozen=True)
class RowChange:
    row: ScoreRow
    previous: Any
    has_previous: bool

    @property
    def moved(self) -> bool:
        return not self.has_previous or self.row.value != self.previous

    @property
    def change(self) -> str:
        if not self.has_previous:
            return "new"
        value, previous = self.row.value, self.previous
        if _number(value) and _number(previous):
            delta = value - previous
            return "0" if delta == 0 else f"{delta:+g}"
        return "=" if value == previous else "changed"


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


@dataclass(frozen=True)
class PullLine:
    pull: MergedPull
    line: str
    names_a_row: bool
    #: It carries a line that names no row and does not say so (:data:`NO_ROW_WORDS`).
    unmatched: bool = False


@dataclass
class RepoReview:
    target: ReviewTarget
    status: str
    last_reviewed: datetime | None
    since: datetime
    scorecard: Scorecard | None = None
    previous_values: dict[str, Any] | None = None
    changes: tuple[RowChange, ...] = ()
    pulls: tuple[PullLine, ...] = ()
    flags: tuple[str, ...] = ()
    reason: str = ""

    @property
    def repo(self) -> str:
        return self.target.star.repo


def compare(scorecard: Scorecard, previous: dict[str, Any] | None) -> tuple[RowChange, ...]:
    """Each row beside the value recorded with the last verdict."""
    if previous is None:
        return tuple(RowChange(row, None, False) for row in scorecard.rows)
    return tuple(
        RowChange(row, previous.get(row.row), row.row in previous) for row in scorecard.rows
    )


def _row_key(text: str) -> str:
    """``text`` as rows are compared: no case or markup; a space, hyphen or underscore alike."""
    return _SEPARATORS.sub("_", text.replace("`", "").replace("*", "").casefold()).strip("_")


def pull_lines(pulls: Sequence[MergedPull], scorecard: Scorecard) -> tuple[PullLine, ...]:
    """Every merged PR with its ``North star:`` line, ``none`` when its body carries none.

    A line names a row by its id or by the same words written another way, with
    or without an explanation after it (OS#913). A paraphrase names no row.
    """
    names = {_row_key(row.row) for row in scorecard.rows}
    lines = []
    for pull in pulls:
        line = north_star_line(pull.body)
        if line is None:
            lines.append(PullLine(pull, NO_LINE, False))
            continue
        # The whole line too: a row's own name may hold a comma or a dash.
        said = {_row_key(line), _row_key(_EXPLANATION.split(line, maxsplit=1)[0])}
        named = bool(said & names)
        lines.append(PullLine(pull, line, named, not named and not said & NO_ROW_WORDS))
    return tuple(lines)


def flags(changes: Sequence[RowChange], pulls: Sequence[PullLine]) -> tuple[str, ...]:
    """The week's two warnings: PRs merged with no row moving, and PRs mostly naming no row.

    With no verdict to compare against every row reads ``new``, which counts as
    moved, so the first review never raises the first flag.
    """
    found = []
    if pulls and not any(change.moved for change in changes):
        found.append(
            f"no scorecard row moved this week, with {len(pulls)} PR(s) merged"
        )
    unnamed = sum(1 for pull in pulls if not pull.names_a_row)
    if pulls and unnamed * 2 > len(pulls):
        found.append(f"{unnamed} of {len(pulls)} merged PRs name no scorecard row")
    return tuple(found)


def due(last: dict[str, Any] | None, now: datetime) -> tuple[bool, datetime | None, datetime]:
    """Whether a repo is due, when it was last reviewed, and where its merged-PR window starts."""
    if last is None:
        return True, None, now - DUE_AFTER
    reviewed = _moment(last["at"])
    return now - reviewed >= DUE_AFTER, reviewed, reviewed


def review_one(
    target: ReviewTarget,
    ledger: NorthStarLedger,
    now: datetime,
    run_scorecard: ScorecardRunner,
    merged_pulls: MergedPulls,
) -> RepoReview:
    last = ledger.last_review(target.star.repo)
    is_due, reviewed, since = due(last, now)
    review = RepoReview(target=target, status=NOT_DUE, last_reviewed=reviewed, since=since)
    if not is_due:
        return review
    command = target.star.scorecard
    if command is None:
        review.status, review.reason = NOT_CONFIGURED, "declares no north_star.scorecard command"
        return review
    if target.checkout is None:
        review.status, review.reason = UNREADABLE, "has no local_path to run its scorecard in"
        return review
    try:
        scorecard = parse_scorecard(run_scorecard(command, target.checkout))
    except (ScorecardUnavailableError, ScorecardUnreadable) as exc:
        review.status, review.reason = UNREADABLE, f"scorecard could not be read — {exc}"
        return review
    if scorecard is None:
        review.status = NOT_CONFIGURED
        review.reason = "its scorecard command reports nothing configured (exit 2)"
        return review
    try:
        pulls = merged_pulls(target.full_name, target.star.branch, since)
    except GhError as exc:
        review.status, review.reason = UNREADABLE, f"merged PRs could not be read — {exc}"
        return review
    previous = last["values"] if last is not None else None
    review.status = MEASURED
    review.scorecard = scorecard
    review.previous_values = previous
    review.changes = compare(scorecard, previous)
    review.pulls = pull_lines(pulls, scorecard)
    review.flags = flags(review.changes, review.pulls)
    return review


# --- the sweep and the verdict --------------------------------------------------


@dataclass
class SweepResult:
    reviews: list[RepoReview] = field(default_factory=list)
    exit_code: int = EXIT_MEASURED

    def count(self, status: str) -> int:
        return sum(1 for review in self.reviews if review.status == status)


def exit_code(reviews: Sequence[RepoReview]) -> int:
    statuses = {review.status for review in reviews}
    if not reviews:
        return EXIT_NOT_CONFIGURED
    if UNREADABLE in statuses:
        return EXIT_UNREADABLE
    if NOT_CONFIGURED in statuses:
        return EXIT_NOT_CONFIGURED
    return EXIT_MEASURED


def sweep(
    review_targets: Sequence[ReviewTarget],
    *,
    ledger: NorthStarLedger,
    now: datetime,
    run_scorecard: ScorecardRunner,
    merged_pulls: MergedPulls,
    run_id: str | None = None,
) -> SweepResult:
    """Review every declared repo, then write its measurements and the run's closing row at once."""
    run = run_id or new_run_id()
    reviews = [review_one(t, ledger, now, run_scorecard, merged_pulls) for t in review_targets]
    result = SweepResult(reviews=reviews, exit_code=exit_code(reviews))
    at = stamp(now)
    rows = [_measured_row(run, at, review) for review in reviews if review.status == MEASURED]
    rows.append(
        {
            "event": CLOSED,
            "run": run,
            "at": at,
            "repos": len(reviews),
            "due": len(reviews) - result.count(NOT_DUE),
            "measured": result.count(MEASURED),
            "not_configured": result.count(NOT_CONFIGURED),
            "unreadable": result.count(UNREADABLE),
            "exit": result.exit_code,
        }
    )
    ledger.append(rows)
    return result


def _measured_row(run: str, at: str, review: RepoReview) -> dict[str, Any]:
    scorecard = review.scorecard or Scorecard(measured_at="", rows=())
    return {
        "event": MEASURED,
        "run": run,
        "at": at,
        "repo": review.repo,
        "measured_at": scorecard.measured_at,
        "values": scorecard.values(),
        "pulls": len(review.pulls),
    }


def record(
    ledger: NorthStarLedger, declared: Sequence[str], repo: str, note: str, now: datetime
) -> dict[str, Any]:
    """Record ``repo`` as reviewed with ``note`` and the values of its newest measurement."""
    note = note.strip()
    if not note or "\n" in note:
        raise RecordError("--note must be one non-empty line")
    if repo not in declared:
        raise RecordError(f"{repo} declares no north star in registry.yaml")
    measured = ledger.last_measurement(repo)
    if measured is None:
        raise RecordError(f"{repo} has no measured review to record; run the sweep first")
    measured_at = _moment(measured["at"])
    last = ledger.last_review(repo)
    if last is not None and _moment(last["at"]) >= measured_at:
        raise RecordError(
            f"{repo} was already reviewed at {last['at']}, after its newest measurement"
            f" ({measured['at']}); run the sweep first"
        )
    if now - measured_at >= FRESH_FOR:
        raise RecordError(
            f"{repo}'s newest measurement ({measured['at']}) is over a day old; run the sweep first"
        )
    row = {
        "event": REVIEWED,
        "at": stamp(now),
        "repo": repo,
        "note": note,
        "values": measured["values"],
        "measured_run": measured["run"],
    }
    ledger.append([row])
    return row
