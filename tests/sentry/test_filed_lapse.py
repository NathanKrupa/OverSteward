# ABOUTME: A `filed` verdict holds only while the issue it names is open (OS#856): the sweep offers the
# ABOUTME: Sentry issue again once that closes, and an issue it cannot read is "could not look".

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from oversteward.board.client import GhError
from oversteward.sentry.render import render_record, render_sweep
from oversteward.sentry.triage import TriageStore, record, sweep
from oversteward.stage_health.sources import GithubIssueStates, IssueStateUnavailableError

from .fakes import AG_1, AG_2, GS_9, FakeIssueStates, one_issue_sentry, two_project_sentry
from .test_sentry_triage_cli import CLEAN_LINE, SWEEP, _load_cli

WHEN = datetime(2026, 8, 10, 12, 0, tzinfo=UTC)

cli = _load_cli()


@pytest.fixture
def store(tmp_path: Path) -> TriageStore:
    return TriageStore(ledger_path=tmp_path / "ledger.jsonl", pending_path=tmp_path / "pending.json")


def _filed(store: TriageStore, **refs: str) -> None:
    """Rule every issue of the two-project queue ``filed`` with the ref given for it."""
    store.save_pending(sweep(two_project_sentry(), store, FakeIssueStates()).new_issues)
    for short_id, ref in zip((AG_1, AG_2, GS_9), refs.values(), strict=False):
        record(store, short_id, "filed", ref, WHEN)


def _queue(store: TriageStore, states: FakeIssueStates) -> dict[str, str]:
    """Each queued issue ruled on before, with the reason it is back."""
    return dict(sweep(two_project_sentry(), store, states).lapsed)


# --- the lapse ----------------------------------------------------------------


def test_only_the_issue_whose_filed_ref_closed_comes_back(store):
    _filed(store, a="AG#10", b="AG#11", c="GS#12")
    states = FakeIssueStates(
        {"aigranthelper#10": "open", "aigranthelper#11": "closed", "grantspider#12": "open"}
    )
    result = sweep(two_project_sentry(), store, states)
    assert [i.short_id for i in result.new_issues] == [AG_2]
    assert dict(result.lapsed) == {AG_2: "ruled filed → AG#11, and AG#11 is closed"}


def test_a_ref_to_an_issue_that_does_not_exist_lapses(store):
    _filed(store, a="AG#10")
    reason = _queue(store, FakeIssueStates({"aigranthelper#10": "missing"}))[AG_1]
    assert reason == "ruled filed → AG#10, and AG#10 does not exist"


@pytest.mark.parametrize(
    "ref, read",
    [
        ("GS#12 — the slow query", "NathanKrupa/grantspider#12"),
        ("OS#12 (a tool of ours)", "NathanKrupa/OverSteward#12"),
        (" AG#12, then AG#13", "NathanKrupa/aigranthelper#12"),
        ("NathanKrupa/threepio#12", "NathanKrupa/threepio#12"),
    ],
)
def test_the_issue_is_the_ref_the_verdict_opens_with(store, ref, read):
    _filed(store, a=ref)
    states = FakeIssueStates({read.removeprefix("NathanKrupa/"): "open"})
    assert _queue(store, states) == {}
    assert states.read == [read]


@pytest.mark.parametrize("ref", ["", "a Todoist step", "XX#12", "AG#0", "AG#12b", "see AG#12"])
def test_a_ref_naming_no_issue_lapses_and_reads_nothing(store, ref):
    _filed(store, a=ref)
    states = FakeIssueStates()
    assert _queue(store, states)[AG_1] == f"ruled filed with a ref that names no issue: {ref!r}"
    assert states.read == []


def test_an_issue_many_verdicts_name_is_read_once(store):
    _filed(store, a="AG#10", b="AG#10 — the same fault", c="AG#10")
    states = FakeIssueStates({"aigranthelper#10": "closed"})
    assert set(_queue(store, states)) == {AG_1, AG_2, GS_9}
    assert states.read == ["NathanKrupa/aigranthelper#10"]


def test_a_filed_issue_no_longer_unresolved_in_sentry_is_not_read(store):
    _filed(store, a="AG#10", b="AG#11")
    states = FakeIssueStates({"aigranthelper#10": "open"})
    assert sweep(one_issue_sentry(), store, states).is_current
    assert states.read == ["NathanKrupa/aigranthelper#10"]


def test_the_newest_verdict_is_the_one_that_can_lapse(store):
    _filed(store, a="AG#10")
    record(store, AG_1, "filed", "AG#20", WHEN)
    states = FakeIssueStates({"aigranthelper#10": "closed", "aigranthelper#20": "open"})
    assert _queue(store, states) == {}


@pytest.mark.parametrize("verdict", ["fixed", "noise-resolved"])
def test_a_closed_ref_does_not_lapse_the_other_verdicts(store, verdict):
    _filed(store)
    record(store, AG_1, verdict, "AG#10", WHEN)
    states = FakeIssueStates({"aigranthelper#10": "closed"})
    assert _queue(store, states) == {}
    assert states.read == []


# --- what cannot be read ------------------------------------------------------


@pytest.mark.parametrize("states", [{}, {"aigranthelper#10": ""}, {"aigranthelper#10": "locked"}])
def test_an_issue_state_that_cannot_be_read_is_could_not_look(store, capsys, states):
    _filed(store, a="AG#10")
    before = store.pending_path.read_text()
    code = cli.main(SWEEP, client_factory=two_project_sentry, store=store,
                    issue_states=FakeIssueStates(states))
    out = capsys.readouterr()
    assert code == cli.EXIT_COULD_NOT_LOOK == 1
    assert out.err.startswith("ERROR: could not look — ")
    assert "aigranthelper#10" in out.err
    assert out.out == ""
    assert store.pending_path.read_text() == before


def test_the_sweep_raises_rather_than_leaving_the_issue_out(store):
    _filed(store, a="AG#10")
    with pytest.raises(IssueStateUnavailableError, match="aigranthelper#10"):
        sweep(two_project_sentry(), store, FakeIssueStates())


# --- the way out --------------------------------------------------------------


def test_a_deleted_issue_does_not_block_the_sweep(store, capsys):
    _filed(store, a="AG#10")

    def gh(_args: list[str]) -> dict:
        raise GhError("gh: This issue was deleted (HTTP 410)")

    code = cli.main(SWEEP, client_factory=one_issue_sentry, store=store,
                    issue_states=GithubIssueStates(run=gh))
    assert code == cli.EXIT_OK
    assert "AG#10 does not exist" in capsys.readouterr().out
    assert list(store.pending()) == [AG_1]


def test_a_lapsed_issue_can_be_recorded_fixed_and_resolved(store, capsys):
    sentry = one_issue_sentry()
    closed = FakeIssueStates({"aigranthelper#10": "closed"})

    def run(*argv: str) -> int:
        return cli.main(list(argv), client_factory=lambda: sentry, store=store, issue_states=closed)

    assert run("sweep") == 0
    assert run("record", AG_1, "filed", "--ref", "AG#10") == 0
    assert run("sweep") == 0
    assert "ruled filed → AG#10, and AG#10 is closed" in capsys.readouterr().out
    assert run("record", AG_1, "fixed", "--ref", "AG#14", "--resolve") == 0
    assert sentry.resolved == [("aigranthelper1", "AG#14")]
    ruling = store.recorded()[AG_1]
    assert (ruling.verdict, ruling.ref) == ("fixed", "AG#14")
    capsys.readouterr()
    assert run("sweep") == 0
    assert CLEAN_LINE in capsys.readouterr().out


# --- what is printed ----------------------------------------------------------


def test_the_report_counts_what_came_back_and_gives_each_reason_under_its_issue(store):
    _filed(store, a="AG#10")
    lines = render_sweep(
        sweep(two_project_sentry(), store, FakeIssueStates({"aigranthelper#10": "closed"}))
    ).splitlines()
    assert lines[lines.index("") + 1] == (
        "3 Sentry issue(s) awaiting a verdict (3 unresolved across 2 project(s); 1 ruled on, "
        "1 of them back in the queue)."
    )
    at = next(n for n, line in enumerate(lines) if AG_1 in line)
    assert lines[at + 2] == "     back in the queue: ruled filed → AG#10, and AG#10 is closed"
    assert "\n".join(lines).count("back in the queue:") == 1


@pytest.mark.parametrize(
    "verdict, ref, warned",
    [("filed", "", True), ("filed", "soon", True), ("filed", "AG#1", False), ("fixed", "", False)],
)
def test_recording_filed_without_an_issue_says_it_will_come_back(store, verdict, ref, warned):
    _filed(store)
    text = render_record(record(store, AG_1, verdict, ref, WHEN))
    assert ("the next sweep offers it again" in text) is warned
