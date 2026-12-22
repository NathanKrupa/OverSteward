# ABOUTME: A `fixed` or `noise-resolved` verdict covers what had happened when it was recorded (OS#933):
# ABOUTME: an error seen since is back in the queue, and a time that cannot be read never keeps it out.

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from oversteward.sentry.render import render_sweep
from oversteward.sentry.triage import SweepResult, TriageStore, record, sweep

from .fakes import AG, AG_1, AG_2, FakeIssueStates, FakeSentry, issue

RULED = datetime(2026, 8, 10, 12, 0, tzinfo=UTC)
RULED_TEXT = "2026-08-10T12:00:00+00:00"
BEFORE = "2026-08-10T11:59:59.999999Z"
AFTER = "2026-08-10T12:00:00.000001Z"

final_verdicts = pytest.mark.parametrize("verdict", ["fixed", "noise-resolved"])


@pytest.fixture
def store(tmp_path: Path) -> TriageStore:
    return TriageStore(ledger_path=tmp_path / "ledger.jsonl", pending_path=tmp_path / "pending.json")


def _swept(store: TriageStore, last_seen: str) -> SweepResult:
    """One sweep of two unresolved issues, the first last seen at ``last_seen``."""
    queue = [issue(AG_1, last_seen=last_seen), issue(AG_2)]
    return sweep(FakeSentry({AG: queue}), store, FakeIssueStates())


def _rule(store: TriageStore, verdict: str = "fixed", ref: str = "AG#14") -> None:
    """Rule on both issues, so only a lapse can put one back."""
    store.save_pending([issue(AG_1), issue(AG_2)])
    record(store, AG_1, verdict, ref, RULED)
    record(store, AG_2, verdict, ref, RULED)


@final_verdicts
def test_an_error_seen_after_its_verdict_is_back_with_the_reason(store, verdict):
    _rule(store, verdict)
    result = _swept(store, AFTER)
    assert [i.short_id for i in result.new_issues] == [AG_1]
    assert dict(result.lapsed) == {
        AG_1: f"ruled {verdict} → AG#14 at {RULED_TEXT}, and last seen {AFTER}"
    }


@final_verdicts
def test_an_error_not_seen_since_its_verdict_stays_out(store, verdict):
    _rule(store, verdict)
    assert _swept(store, BEFORE).is_current


def test_an_error_seen_at_the_moment_of_its_verdict_is_back(store):
    _rule(store)
    assert set(_swept(store, "2026-08-10T12:00:00Z").lapsed) == {AG_1}


def test_times_are_compared_as_instants_not_as_text(store):
    _rule(store)
    assert _swept(store, "2026-08-10T13:30:00+02:00").is_current


@pytest.mark.parametrize("last_seen", ["", "yesterday", "2026-08-09T00:00:00"])
def test_a_last_seen_time_that_cannot_be_read_is_back(store, last_seen):
    _rule(store)
    assert dict(_swept(store, last_seen).lapsed) == {
        AG_1: f"ruled fixed → AG#14, and its last-seen time cannot be read: {last_seen!r}"
    }


@pytest.mark.parametrize("recorded_at", [None, "", "last week", "2026-08-10T12:00:00"])
def test_a_verdict_whose_own_time_cannot_be_read_is_back(store, recorded_at):
    _rule(store)
    row = json.loads(store.ledger_path.read_text().splitlines()[0]) | {"recordedAt": recorded_at}
    with store.ledger_path.open("a", encoding="utf-8") as ledger:
        ledger.write(json.dumps(row) + "\n")
    reasons = dict(_swept(store, BEFORE).lapsed)
    assert set(reasons) == {AG_1}
    assert reasons[AG_1].startswith("ruled fixed → AG#14, and the verdict's own time cannot be read")


def test_a_verdict_recorded_with_no_ref_says_so(store):
    _rule(store, ref="")
    assert _swept(store, AFTER).lapsed[AG_1].startswith("ruled fixed with no ref at ")


def test_an_open_filed_issue_holds_however_recently_the_error_was_seen(store):
    _rule(store, "filed", "AG#14")
    queue = FakeSentry({AG: [issue(AG_1, last_seen=AFTER)]})
    assert sweep(queue, store, FakeIssueStates({"aigranthelper#14": "open"})).is_current


def test_a_fresh_verdict_takes_the_error_out_again(store):
    _rule(store)
    store.save_pending(_swept(store, AFTER).new_issues)
    record(store, AG_1, "fixed", "AG#15", datetime(2026, 8, 11, tzinfo=UTC))
    assert _swept(store, AFTER).is_current


def test_the_queue_prints_when_each_error_was_last_seen(store):
    lines = render_sweep(_swept(store, AFTER)).splitlines()
    at = next(n for n, line in enumerate(lines) if AG_1 in line)
    assert f" · last seen {AFTER} · " in lines[at + 1]
    assert " · last seen unknown · " in render_sweep(_swept(store, ""))


def test_the_snapshot_keeps_the_last_seen_time_and_reads_one_written_without_it(store):
    store.save_pending([issue(AG_1, last_seen=AFTER)])
    assert store.pending()[AG_1].last_seen == AFTER
    rows = json.loads(store.pending_path.read_text())
    del rows[0]["lastSeen"]
    store.pending_path.write_text(json.dumps(rows))
    assert store.pending()[AG_1].last_seen == ""
