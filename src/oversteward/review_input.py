# ABOUTME: Assembles the adversarial reviewer's inputs deterministically from the repo and gh.
# ABOUTME: The author agent runs this; it never writes the reviewer's prompt, so it cannot curate.

"""Deterministic assembly of the adversarial pre-PR reviewer's inputs (OS#428).

The reviewer's whole value is that it never saw the author's rationale. If the
*author* composes what the reviewer reads, that guarantee degrades silently: a
summary of the diff instead of the diff, a test file omitted, a gaudi report
never run. None of those leave a trace, and all of them make the reviewer
cheaper and more agreeable — which is exactly the pressure the instrument
exists to resist. So the inputs are gathered by code, in a fixed order, from
fixed probes, and the author's only move is to run it.

Rule 5 (`pr-workflow.md` § False greens) is the spine of the design: a probe
that could not answer is never rendered as an empty answer. Each section
carries ``measured``; an unmeasured section prints ``COULD NOT LOOK``, is named
in the header, and turns the exit code into 2. "gaudi found nothing" and "gaudi
was not installed" must not reach the reviewer looking the same, or the
reviewer certifies a tree it never saw linted.

Stdlib only, deliberately: this module is read by a byte-copy family script and
must run under a bare interpreter in any repo.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from oversteward.review_verdict import (
    BLOCK,
    BRIEF,
    MalformedVerdictError,
    MissingVerdictError,
    numbered_findings,
    parse_verdict,
)

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_COULD_NOT_LOOK = 2

#: Printed in place of a body a probe could not produce. Greppable on purpose:
#: a reviewer transcript containing it names an input nobody actually checked.
COULD_NOT_LOOK = "COULD NOT LOOK — this input was unavailable; do not treat it as clean."

#: Precedes a file the diff deleted, whose body is the base-branch version. The
#: deletion is the reviewable act, so the content must arrive labelled as gone
#: rather than looking like code that still exists.
DELETED_BY_THIS_DIFF = (
    "DELETED BY THIS DIFF — the body below is the base-branch version, i.e. the "
    "material this change removed from review. It no longer exists on the branch."
)

#: Names *why* an input is missing when the reason is that the deletion list
#: itself could not be read. "Missing because this diff removed it" and
#: "missing for a reason nobody can name" are different reviewable facts, and
#: only the first licenses showing the base-branch version.
DELETION_LIST_UNREADABLE = (
    "The list of paths this diff deleted could not be read, so a file absent "
    "from the working tree cannot be told from one the diff removed."
)

#: Section order is fixed so two runs over one tree render byte-identically.
ISSUE_SECTION = "issue"
TEST_FILES_SECTION = "changed-test-files"
GAUDI_SECTION = "gaudi-warn"
PREVIOUS_VERDICT_SECTION = "previous-verdict"
SECTION_ORDER = (
    "diff",
    ISSUE_SECTION,
    TEST_FILES_SECTION,
    "repo-doctrine",
    GAUDI_SECTION,
    PREVIOUS_VERDICT_SECTION,
)

#: Opens every document `render` makes, so a file can be recognised as one.
DOCUMENT_TITLE = "# Review input (assembled deterministically — do not edit)"

#: Heads the previous-verdict section of a delta round that follows a passing
#: verdict (OS#564), so the reviewer knows there are no holes to verify closed:
#: the round exists because commits landed after a SHA that verdict certified.
AFTER_A_PASSING_VERDICT = (
    "The previous round did not BLOCK. This delta round exists because commits landed "
    "after the SHA it certified that its verdict did not ask for — typically a fix the "
    "post-review full gate forced. Review those commits as you would a first round, "
    "limited to the delta; the verdict below is what the earlier round found."
)

#: How many review rounds one change may take before the loop stops and the
#: remaining findings go to Nathan as issues. GS#2540's first PR ran eleven
#: rounds at roughly 110k reviewer tokens each; the cap is the mechanism the
#: brief's "do not enter a third round" never had.
MAX_ROUNDS = 3

#: Where the assembler records each round it built, in the reviewed checkout.
#: The round number is derived from this ledger, never taken on the caller's
#: word: dropping ``--round`` cannot turn a fourth round into a first.
ROUND_LEDGER = ".review-rounds"

#: The one visibility answer under which a narrative may restate a private
#: issue: the PR body it is pasted into is itself private. Every other answer,
#: and no answer, keeps the public-repo rule on (OS#765).
VISIBILITY_PRIVATE = "private"

#: The reviewer brief's public-repo rule, as the header states it. The input
#: carries it whenever the repo is not known to be private, so the rule is
#: triggered by data rather than by the reviewer remembering it.
PUBLIC_REPO_RULE = (
    "PUBLIC-REPO RULE: your narrative may be pasted into a public PR body. Name an "
    "issue or PR of any private repo by number only (`<repo>#<n>`), and never restate, "
    "quote or paraphrase what it says (reviewer brief § A public repo)."
)

#: Stamped when GitHub did not say whether the repo is public. It must never
#: read like an answer of "private": the rule stays on and the header says why.
VISIBILITY_UNREAD = (
    "visibility: UNREAD — GitHub did not say whether this repo is public, so it is "
    "treated as public."
)

_TEST_FILENAME_PREFIX = "test_"
_TEST_FILENAME_SUFFIX = "_test.py"
_TEST_DIR_NAMES = frozenset({"tests", "test"})
_FIXTURE_MODULE = "conftest.py"


class CouldNotLookError(RuntimeError):
    """A required input was unavailable, so no review input can honestly be built."""


class UnusableInputError(CouldNotLookError):
    """An input was supplied but holds nothing the review can use; the assembler exits 2."""


class RoundCapError(RuntimeError):
    """The change has used its review rounds; the loop stops here unless overridden."""


@dataclass(frozen=True)
class Section:
    """One labelled input the reviewer reads, and whether anything actually measured it."""

    name: str
    body: str
    measured: bool
    #: Why the probe could not answer, when it could not. An unmeasured body
    #: is discarded at render time, so a reason held only in the body never
    #: reaches the reviewer — and "missing" without "why" is not actionable.
    reason: str = ""

    @property
    def empty(self) -> bool:
        """The probe answered, and its answer was blank — not measured, and not unavailable."""
        return self.measured and not self.body.strip()

    @property
    def rendered_body(self) -> str:
        """The body, or an explicit statement of absence — never a blank that reads as clean."""
        if not self.measured:
            return f"{COULD_NOT_LOOK}\n\n{self.reason}" if self.reason else COULD_NOT_LOOK
        return "(empty — the probe answered with nothing)" if self.empty else self.body


@dataclass(frozen=True)
class AssembledInput:
    """Every input the reviewer gets, plus the provenance needed to reproduce it."""

    repo: str
    base: str
    sections: tuple[Section, ...]
    #: Which review round this input serves; round 1 reads the whole change.
    round_number: int = 1
    #: For a re-review, the commit the previous round reviewed: the diff section
    #: then carries only what changed since, and the header says so.
    since: str | None = None
    #: The operator's stated reason for reviewing past :data:`MAX_ROUNDS`.
    cap_override: str = ""
    #: GitHub's visibility for ``repo``; None when it could not be read, which
    #: renders as :data:`VISIBILITY_UNREAD` and keeps the public-repo rule on.
    visibility: str | None = None

    @property
    def unmeasured(self) -> tuple[str, ...]:
        return tuple(section.name for section in self.sections if not section.measured)

    @property
    def empty(self) -> tuple[str, ...]:
        return tuple(section.name for section in self.sections if section.empty)


class Collector(Protocol):
    """The outside world, as this module is allowed to touch it.

    Injected rather than called directly so a test can state what git, gh and
    gaudi answered — including "nothing", which is the branch that matters.
    """

    def merge_base(self, base: str) -> str | None: ...

    def branch(self) -> str | None: ...

    def remote_branches_at_head(self) -> list[str] | None: ...

    def local_branches_at_head(self) -> list[str] | None: ...

    def diff(self, base: str) -> str | None: ...

    def delta(self, since: str, base: str) -> str | None: ...

    def changed_files(self, base: str) -> list[str] | None: ...

    def deleted_files(self, base: str) -> list[str] | None: ...

    def issue_body(self, repo: str, number: int) -> str | None: ...

    def file_text(self, relpath: str) -> str | None: ...

    def file_text_at_base(self, base: str, relpath: str) -> str | None: ...

    def claude_md(self) -> str | None: ...

    def gaudi_json(self, relpaths: list[str]) -> str | None: ...

    def gaudi_used(self) -> str: ...

    def repo_visibility(self, repo: str) -> str | None: ...


def is_test_path(relpath: str) -> bool:
    """Whether a repo-relative path is test code the reviewer must read in full.

    A diff hunk of a test file is not enough to judge whether the test would
    have been red before the fix — the reviewer needs the whole module, plus
    the ``conftest.py`` carrying the fixtures it leans on.
    """
    path = Path(relpath)
    if path.suffix != ".py":
        return False
    if path.name == _FIXTURE_MODULE:
        return True
    if path.name.startswith(_TEST_FILENAME_PREFIX) or path.name.endswith(_TEST_FILENAME_SUFFIX):
        return True
    return any(part in _TEST_DIR_NAMES for part in path.parts[:-1])


def reviewed_branch(collector: Collector) -> str:
    """The branch the round count belongs to, never the literal ``HEAD`` (OS#483).

    A detached checkout has no branch of its own, so it takes the one remote
    branch whose tip is its commit. A branch that only carries the commit is no
    answer: one stacked on this branch carries it too. A local branch of another
    name at the same commit makes the answer two, since the remote may hold the
    child and not yet the branch itself. Anything but one is a refusal: a
    guessed name would start the count again on the real branch.
    """
    branch = collector.branch()
    if branch is not None:
        return branch
    remote, local = collector.remote_branches_at_head(), collector.local_branches_at_head()
    if remote is None or local is None:
        found = "could not be read"
    else:
        if len(remote) == 1 and set(local) <= set(remote):
            return remote[0]
        found = ", ".join(remote) or "none"
        if remote and local:
            found += f" (local: {', '.join(local)})"
    raise UnusableInputError(
        "the checkout is detached, and the round count belongs to a branch. Remote branches "
        f"whose tip is this commit: {found}; exactly one is needed. Push the branch and fetch, or "
        "assemble from a worktree that has it checked out."
    )


def _diff_section(collector: Collector, base: str, since: str | None = None) -> Section:
    diff = collector.delta(since, base) if since else collector.diff(base)
    against = since or base
    if diff is None:
        raise CouldNotLookError(
            f"could not read the diff against {against!r} — check the ref exists and is fetched"
        )
    if not diff.strip():
        raise CouldNotLookError(
            f"the diff against {against!r} is empty; there is nothing to review. "
            "Commit the work before assembling review input."
        )
    return Section(name="diff", body=diff, measured=True)


def _issue_sections(
    collector: Collector, repo: str, issues: Sequence[int], no_issue: bool
) -> list[Section]:
    """One section per issue the change closes, each measured on its own (OS#549)."""
    numbers = list(dict.fromkeys(issues))
    if not numbers:
        if not no_issue:
            raise CouldNotLookError(
                "no issue number supplied. Pass --issue <n>, or --no-issue to record "
                "deliberately that this change closes none — an omission must be a "
                "decision, not a default."
            )
        return [
            Section(
                name=ISSUE_SECTION,
                body="No issue: the author declared this change closes none (--no-issue).",
                measured=True,
            )
        ]
    if len(numbers) == 1:
        return [_issue_section(collector, repo, numbers[0], ISSUE_SECTION)]
    return [_issue_section(collector, repo, n, f"{ISSUE_SECTION}-{n}") for n in numbers]


def _issue_section(collector: Collector, repo: str, issue: int, name: str) -> Section:
    body = collector.issue_body(repo, issue)
    if body is None:
        return Section(name=name, body=COULD_NOT_LOOK, measured=False)
    return Section(name=name, body=f"{repo}#{issue}\n\n{body}", measured=True)


def _previous_verdict_section(
    previous_verdict: str | None, round_number: int, since: str | None = None
) -> Section:
    """What the last round found — a re-review must see it, a first review has none."""
    if round_number == 1:
        if previous_verdict is not None:
            raise CouldNotLookError(
                "round 1 takes no --previous-verdict; a first review reads the whole change"
            )
        return Section(
            name=PREVIOUS_VERDICT_SECTION,
            body="Round 1 — there is no previous verdict.",
            measured=True,
        )
    if previous_verdict is None or not previous_verdict.strip():
        raise CouldNotLookError(
            f"round {round_number} needs --previous-verdict <file>: a re-review that cannot "
            "see what the last round found re-derives it at full price."
        )
    # The file is the operator's, so it is the one input a caller could
    # compose. It must be a well-formed verdict that lists the findings it
    # counts. What this cannot prove is that the listed findings are the
    # reviewer's own words.
    try:
        parsed = parse_verdict(previous_verdict)
    except (MissingVerdictError, MalformedVerdictError) as exc:
        raise CouldNotLookError(
            f"--previous-verdict is not a reviewer verdict: {exc} Pass the file holding the "
            "last round's ```reviewer-verdict block and its findings, verbatim."
        ) from exc
    listed = numbered_findings(previous_verdict)
    if listed < parsed.findings:
        raise UnusableInputError(
            f"--previous-verdict claims findings: {parsed.findings} but lists {listed} numbered "
            "finding(s), so the re-review would have nothing to verify the rest against. Pass the "
            "reviewer's whole answer, verbatim: the ```reviewer-verdict block and every finding, "
            f"each opening `N. [hole|defect|pin|doc]` ({BRIEF} § Your output)."
        )
    if parsed.verdict == BLOCK:
        return Section(name=PREVIOUS_VERDICT_SECTION, body=previous_verdict, measured=True)
    # A passing verdict certifies the SHA it read. A commit after it that the
    # verdict did not ask for — a fix the post-review full gate forced — is
    # reviewed on the delta and counted like any round (OS#564). Without the
    # reviewed SHA the round would re-read the whole change, which a pass
    # already certified.
    if not (since or "").strip():
        raise CouldNotLookError(
            f"the previous verdict is {parsed.verdict}, so this round reviews only the commits "
            "after the SHA it certified, and needs --since <the sha that round reviewed>."
        )
    return Section(
        name=PREVIOUS_VERDICT_SECTION,
        body=f"{AFTER_A_PASSING_VERDICT}\n\n{previous_verdict}",
        measured=True,
    )


def _check_round(round_number: int, since: str | None, cap_override: str) -> None:
    """The round bookkeeping the loop's economy rests on."""
    if round_number < 1:
        raise CouldNotLookError(f"round must be 1 or more, got {round_number}")
    if round_number == 1 and since:
        raise CouldNotLookError(
            "--since is for a re-review (round 2+); round 1 reads the whole change"
        )
    if round_number > MAX_ROUNDS and not cap_override.strip():
        raise RoundCapError(
            f"round {round_number} exceeds the {MAX_ROUNDS}-round cap. Stop: file the remaining "
            "findings as issues and hand the change to Nathan, or pass "
            "--override-cap '<reason>' to record why one more round is worth its cost."
        )
    if round_number <= MAX_ROUNDS and cap_override.strip():
        raise CouldNotLookError(
            f"--override-cap given at round {round_number}, but the cap is not in play until "
            f"round {MAX_ROUNDS + 1}; an override recorded where nothing was overridden is a "
            "false header line."
        )


@dataclass(frozen=True)
class LedgerLine:
    """One round the assembler built for this checkout, as the ledger records it."""

    round_number: int
    branch: str
    base_ref: str
    base_sha: str
    since: str

    @classmethod
    def parse(cls, line: str) -> LedgerLine:
        fields = dict(part.split("=", 1) for part in line.split() if "=" in part)
        try:
            round_number = int(fields["round"])
        except (KeyError, ValueError) as exc:
            raise CouldNotLookError(
                f"{ROUND_LEDGER} carries a line this assembler cannot read: {line!r}. The ledger "
                "is the round count; repair it by hand from the PR body's verdict blocks, or "
                "delete it and say so in the PR."
            ) from exc
        return cls(
            round_number=round_number,
            branch=fields.get("branch", ""),
            base_ref=fields.get("base", ""),
            base_sha=fields.get("base_sha", ""),
            since=fields.get("since", "-"),
        )


def derive_round(ledger: str | None, requested: int | None, *, branch: str = "") -> int:
    """The round this assembly is, from the ledger the last assemblies wrote.

    The count belongs to the **branch**: the ledger holds one line per round
    already built in this checkout, and the rounds counted are the ones on the
    branch being assembled (a line with no branch recorded counts too). A new
    change on a new branch in the same worktree starts at round 1; a branch
    renamed to dodge the cap is the same act as deleting the ledger, and the PR
    body, which carries every round's verdict block, is where that shows.
    Every assembly that produced a document counts, measured or not — the
    reviewer reviews an unmeasured document too, with the blindness named in
    its header. The next round is one more than the count, whatever the caller
    says; ``requested`` may only confirm it. Past :data:`MAX_ROUNDS` the single
    escape is ``--override-cap``, recorded here and printed in the header.
    """
    lines = [LedgerLine.parse(raw) for raw in (ledger or "").splitlines() if raw.strip()]
    built = [line for line in lines if not line.branch or line.branch == branch]
    next_round = len(built) + 1
    if requested is None:
        return next_round
    if requested != next_round:
        raise CouldNotLookError(
            f"--round {requested} but the ledger ({ROUND_LEDGER}) shows {len(built)} round(s) "
            f"already built, so this is round {next_round}. Omit --round."
        )
    return requested


def ledger_line(
    round_number: int,
    since: str | None,
    *,
    branch: str = "",
    base_ref: str = "",
    base_sha: str = "",
    override: str = "",
) -> str:
    """The line the ledger gains for this round — enough to reconstruct the count and its escapes."""
    tag = " override" if override.strip() else ""
    return (
        f"round={round_number} branch={branch} base={base_ref} base_sha={base_sha} "
        f"since={since or '-'}{tag}"
    )


def _labelled(relpath: str, body: str, *, state: str = "") -> str:
    """One file under a delimiter the reviewer cannot mistake for the file's own text."""
    return f"----- {relpath}{state} -----\n{body}"


def _test_file_chunk(
    collector: Collector, base: str, relpath: str, deleted: frozenset[str] | None
) -> tuple[str, bool]:
    """One file's rendering, and whether anything actually produced its content."""
    text = collector.file_text(relpath)
    if text is not None:
        return _labelled(relpath, text), True
    # Not in the working tree. That is reviewable material when the diff
    # deleted it — a deleted test is the one that could have failed — and an
    # unmeasured input when nobody can say why it is missing. Under a `None`
    # deletion list nothing can be certified as deleted, so this falls through
    # to the unmeasured rendering; the *reason* is named once, by the section
    # (`_test_files_section`), because an unmeasured body is discarded at
    # render time and a second copy here would reach nobody.
    if deleted is not None and relpath in deleted:
        base_text = collector.file_text_at_base(base, relpath)
        if base_text is not None:
            body = f"{DELETED_BY_THIS_DIFF}\n\n{base_text}"
            return _labelled(relpath, body, state=" (deleted)"), True
    return _labelled(relpath, COULD_NOT_LOOK), False


def _test_files_section(
    collector: Collector, base: str, changed: Sequence[str], deleted: frozenset[str] | None
) -> Section:
    test_paths = [path for path in changed if is_test_path(path)]
    if not test_paths:
        return Section(
            name=TEST_FILES_SECTION,
            body=(
                "This diff changes no test files. A behaviour change with no test "
                "change is itself a finding worth stating."
            ),
            measured=True,
        )
    rendered = [_test_file_chunk(collector, base, path, deleted) for path in test_paths]
    measured = all(obtained for _, obtained in rendered)
    return Section(
        name=TEST_FILES_SECTION,
        body="\n\n".join(chunk for chunk, _ in rendered),
        measured=measured,
        # An unmeasured body is discarded at render time, so the reason has to
        # travel beside `measured` or the reviewer reads only that something
        # was missing, never that the deletion list was the blind spot.
        reason="" if measured or deleted is not None else DELETION_LIST_UNREADABLE,
    )


def _doctrine_section(collector: Collector) -> Section:
    text = collector.claude_md()
    if text is None:
        return Section(name="repo-doctrine", body=COULD_NOT_LOOK, measured=False)
    return Section(name="repo-doctrine", body=text, measured=True)


def _skipped_note(skipped: Sequence[str]) -> str:
    """Names the files gaudi did not read, so a narrower run is never silent."""
    if not skipped:
        return ""
    return (
        "\n\nSkipped by design — deleted by this diff, so there is no file to lint: "
        + ", ".join(skipped)
    )


#: Replaces the skipped-by-design note when the deletion list is unreadable.
#: Nothing may be skipped as deleted then, because nothing can be shown to be.
_DELETIONS_UNKNOWABLE_NOTE = (
    "\n\nNothing above was skipped as deleted, and nothing could be: "
    + DELETION_LIST_UNREADABLE
    + " Every changed Python file was submitted to gaudi, so a file this diff "
    "removed was read as absent rather than as clean."
)


def _gaudi_scope(
    python_files: Sequence[str], deleted: frozenset[str] | None
) -> tuple[list[str], str]:
    """The files gaudi reads, and the note accounting for the ones it does not."""
    if deleted is None:
        return list(python_files), _DELETIONS_UNKNOWABLE_NOTE
    return (
        [path for path in python_files if path not in deleted],
        _skipped_note([path for path in python_files if path in deleted]),
    )


def _gaudi_body(report: str, note: str, used: str) -> str:
    return (
        used + "\n\n"
        "gaudi check --severity warn --format json, per changed Python file that "
        "still exists.\n"
        "A warn finding is a QUESTION, not a defect — report one only where it "
        "hides a defect.\n\n" + report + note
    )


def _why_unread(file_report: object) -> str | None:
    """Why gaudi did not fully read one file, or None when its report says it did.

    gaudi 0.3.0's JSON carries three kinds of "could not look", and every one
    exits 0: a file it cannot parse goes under `skipped` (gaudi on Python 3.12
    does this to PEP 758 `except A, B:`, OS#552), a rule pack that failed to
    load goes under `pack_errors`, and `examined` is false when nothing was
    read. A report missing `skipped` is unread too: without the list a clean
    file and an unparsed one look the same.
    """
    if not isinstance(file_report, dict):
        return "gaudi returned no report for this file"
    skipped = file_report.get("skipped")
    if not isinstance(skipped, list):
        return "gaudi's report does not say whether this file was parsed"
    if skipped:
        return "; ".join(
            str(entry.get("reason", entry)) if isinstance(entry, dict) else str(entry)
            for entry in skipped
        )
    if file_report.get("pack_errors"):
        return f"gaudi rule packs failed to load: {file_report['pack_errors']}"
    if file_report.get("examined") is not True:
        return "gaudi reports it did not examine this file"
    return None


def _unread_files(report: str, submitted: Sequence[str]) -> dict[str, str] | None:
    """Each submitted file gaudi did not read, with why; None when the report is not gaudi's."""
    try:
        reports = json.loads(report)
    except json.JSONDecodeError:
        return None
    if not isinstance(reports, dict):
        return None
    unread: dict[str, str] = {}
    for path in submitted:
        why = _why_unread(reports.get(path))
        if why is not None:
            unread[path] = why
    return unread


def _unread_reason(unread: dict[str, str], body: str) -> str:
    named = "\n".join(f"- {path}: {why}" for path, why in sorted(unread.items()))
    return (
        "gaudi did not read these files, so the gate is UNMEASURED for them — "
        "do not treat them as lint-clean:\n" + named + "\n\nWhat gaudi did read:\n\n" + body
    )


def _gaudi_section(
    collector: Collector, changed: Sequence[str], deleted: frozenset[str] | None
) -> Section:
    python_files = [path for path in changed if path.endswith(".py")]
    if not python_files:
        return Section(
            name=GAUDI_SECTION,
            body="This diff changes no Python files, so there is nothing for gaudi to read.",
            measured=True,
        )
    # A deleted file has nothing to lint, and naming it as skipped is a
    # measurement; letting it poison the whole probe into COULD NOT LOOK would
    # hide the findings on the files that do still exist. When the deletion
    # list could not be read, no file may be named as skipped-by-design — the
    # note says the skip reason is unknowable instead.
    present, note = _gaudi_scope(python_files, deleted)
    if not present:
        return Section(
            name=GAUDI_SECTION,
            body=(
                "Every Python file this diff touches was deleted by it, so gaudi has "
                "nothing to read. The deleted sources are reproduced above where they "
                "are test modules." + note
            ),
            measured=True,
        )
    report = collector.gaudi_json(present)
    if report is None:
        return Section(
            name=GAUDI_SECTION,
            body=COULD_NOT_LOOK,
            measured=False,
            reason=f"gaudi gave no report for these files. {collector.gaudi_used()}",
        )
    return _gaudi_report_section(report, present, note, collector.gaudi_used())


def _gaudi_report_section(
    report: str, present: Sequence[str], note: str, used: str
) -> Section:
    """Measured only when gaudi says it parsed every file it was handed."""
    body = _gaudi_body(report, note, used)
    unread = _unread_files(report, present)
    if unread is None:
        return Section(
            name=GAUDI_SECTION,
            body=body,
            measured=False,
            reason="gaudi's output is not a per-file JSON report:\n\n" + body,
        )
    if unread:
        return Section(
            name=GAUDI_SECTION, body=body, measured=False, reason=_unread_reason(unread, body)
        )
    return Section(name=GAUDI_SECTION, body=body, measured=True)


def assemble(
    collector: Collector,
    *,
    repo: str,
    base: str,
    issues: Sequence[int] = (),
    no_issue: bool = False,
    since: str | None = None,
    round_number: int = 1,
    previous_verdict: str | None = None,
    cap_override: str = "",
) -> AssembledInput:
    """Gather every reviewer input in a fixed order from a fixed set of probes.

    A re-review (``round_number`` 2+) may name ``since``, the commit the last
    round reviewed: the diff section then carries only what the author changed
    since, without what a back-merge of ``base`` brought in, while
    the changed-test-files list still spans the whole branch — a reviewer
    mutates whole test modules, not hunks. The previous verdict rides along so
    the round verifies fixes instead of re-deriving findings.
    """
    _check_round(round_number, since, cap_override)
    diff = _diff_section(collector, base, since)
    changed = collector.changed_files(base)
    if changed is None:
        raise CouldNotLookError(f"could not list the files changed against {base!r}")
    changed = sorted(set(changed))
    # None means the deletion list itself could not be read, which is not
    # "nothing was deleted". Under None no missing file can be certified as
    # deleted, so the base version is withheld and both sections name
    # DELETION_LIST_UNREADABLE as the blind spot — pinned by
    # TestAnUnreadableDeletionListNamesItselfRatherThanFoldingAway, because an
    # unenforced comment is the distinction rotting quietly (OS#442).
    reported_deletions = collector.deleted_files(base)
    deleted = None if reported_deletions is None else frozenset(reported_deletions)
    sections = (
        diff,
        *_issue_sections(collector, repo, issues, no_issue),
        _test_files_section(collector, base, changed, deleted),
        _doctrine_section(collector),
        _gaudi_section(collector, changed, deleted),
        _previous_verdict_section(previous_verdict, round_number, since),
    )
    return AssembledInput(
        repo=repo,
        base=base,
        sections=sections,
        round_number=round_number,
        since=since,
        cap_override=cap_override,
        visibility=collector.repo_visibility(repo),
    )


def _visibility_lines(visibility: str | None) -> list[str]:
    """The header's stamp: the answer GitHub gave, or that it gave none, and the rule.

    Fails closed: only GitHub's exact answer ``private`` turns the rule off, and
    no answer at all is stamped as unread, never as private.
    """
    if visibility == VISIBILITY_PRIVATE:
        return [f"visibility: {visibility} — the public-repo rule does not apply"]
    stamp = VISIBILITY_UNREAD if visibility is None else f"visibility: {visibility}"
    return [stamp, PUBLIC_REPO_RULE]


def exit_code_for(assembled: AssembledInput) -> int:
    """0 when every input was measured, 2 when any was unavailable or blank."""
    return EXIT_COULD_NOT_LOOK if assembled.unmeasured or assembled.empty else EXIT_OK


def render(assembled: AssembledInput) -> str:
    """The reviewer's whole prompt payload, deterministic and self-describing.

    No timestamp, no host, no ordering that depends on how the probes answered
    — two runs over one tree must produce identical bytes, so a diff between
    two assemblies is a diff in the tree and never in the assembler.
    """
    unmeasured = assembled.unmeasured
    header = [
        DOCUMENT_TITLE,
        "",
        f"repo: {assembled.repo}",
        f"base: {assembled.base}",
        f"round: {assembled.round_number} of {MAX_ROUNDS}",
        (
            f"since: {assembled.since} — the diff below is only what changed since the "
            "last round, without what a back-merge of the base brought in; the test files "
            "are whole"
            if assembled.since
            else "since: (none — the diff below is the whole change from base)"
        ),
        f"sections: {', '.join(section.name for section in assembled.sections)}",
        *_visibility_lines(assembled.visibility),
    ]
    if assembled.cap_override:
        header.append(f"CAP OVERRIDDEN: {assembled.cap_override}")
    if unmeasured:
        header.append(f"UNMEASURED INPUTS: {', '.join(unmeasured)}")
        header.append(
            "At least one input could not be gathered. Say so in the verdict block; "
            "do not review as if it were clean."
        )
    if assembled.empty:
        header.append(f"EMPTY INPUTS: {', '.join(assembled.empty)}")
        header.append(
            "The probe answered with nothing at all. Say so in your findings; "
            "a blank input is not a clean one."
        )
    if not unmeasured and not assembled.empty:
        header.append("Every input above was measured.")
    parts = ["\n".join(header)]
    for section in assembled.sections:
        parts.append(
            f"<!-- review-input:{section.name} -->\n## {section.name}\n\n{section.rendered_body}"
        )
    return "\n\n".join(parts) + "\n"
