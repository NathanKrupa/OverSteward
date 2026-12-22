# ABOUTME: Tests for the weekly north-star review sweep (OS#891): due/not due, the scorecard read, last
# ABOUTME: week's column, the two flags, the ledger's closing row, record, and the GitHub/CLI connectors.

from __future__ import annotations

import importlib.util
import json
import stat
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from oversteward.board.client import GhError, TruncatedReadError
from oversteward.north_star.review import (
    NO_LINE,
    NorthStarLedger,
    RecordError,
    ScorecardUnreadable,
    parse_scorecard,
    record,
    stamp,
)
from oversteward.north_star.sources import (
    GithubMergedPulls,
    MergedPull,
    ScorecardCli,
    ScorecardRun,
    ScorecardUnavailableError,
    search_query,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
COMMAND = "scorecard --json"
GS = "NathanKrupa/grantspider"


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "north_star_review_script", REPO_ROOT / "scripts/north_star_review.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = _load_script()

#: The heading over the merged PRs whose line matches no scorecard row.
UNMATCHED = "of them carry a North star line that matches no scorecard row"


def scorecard_doc(**values: object) -> str:
    rows = [
        {"row": name, "value": value, "target": 10, "status": "below", "evidence": "invented"}
        for name, value in values.items()
    ]
    return json.dumps(
        {"schema": "north-star-scorecard/1", "measured_at": "2026-12-17T11:00:00Z", "rows": rows}
    )


class Scorecards:
    """A fake scorecard runner: one canned run, and a record of what it was asked."""

    def __init__(self, returncode: int = 0, stdout: str = "") -> None:
        self.result = ScorecardRun(returncode, stdout or scorecard_doc(**{"Match quality": 3}))
        self.calls: list[tuple[str, Path]] = []

    def __call__(self, command: str, checkout: Path) -> ScorecardRun:
        self.calls.append((command, checkout))
        return self.result


class Pulls:
    """A fake merged-PR reader."""

    def __init__(self, *pulls: MergedPull, error: Exception | None = None) -> None:
        self.pulls = list(pulls)
        self.error = error
        self.calls: list[tuple[str, str, datetime]] = []

    def __call__(self, full_name: str, branch: str, since: datetime) -> list[MergedPull]:
        self.calls.append((full_name, branch, since))
        if self.error is not None:
            raise self.error
        return self.pulls


def pull(number: int, body: str = "") -> MergedPull:
    return MergedPull(number, f"Invented PR {number}", body, "2026-12-16T10:00:00Z")


def registry_file(tmp_path: Path, *, scorecard: str | None = COMMAND, declare: bool = True) -> Path:
    context: dict = {
        "id": "grantspider",
        "repo": f"https://github.com/{GS}.git",
        "branch": "staging",
        "local_path": str(tmp_path / "gs"),
    }
    if declare:
        context["north_star"] = {"doc": "docs/designs/north-star-vision.md"}
        if scorecard is not None:
            context["north_star"]["scorecard"] = scorecard
    path = tmp_path / "registry.yaml"
    path.write_text(yaml.safe_dump({"contexts": [{"id": "other"}, context]}), encoding="utf-8")
    return path


def reviewed_row(at: datetime, **values: object) -> dict:
    return {"event": "reviewed", "at": stamp(at), "repo": "grantspider", "note": "invented",
            "values": values, "measured_run": "r0"}


def run_sweep(tmp_path, capsys, *, scorecards=None, pulls=None, ledger_rows=(), **registry):
    ledger = NorthStarLedger(tmp_path / "state" / "ledger.jsonl")
    if ledger_rows:
        ledger.append(list(ledger_rows))
    scorecards = scorecards or Scorecards()
    pulls = pulls or Pulls()
    code = script.main(
        [],
        registry_path=registry_file(tmp_path, **registry),
        ledger=ledger,
        now=lambda: NOW,
        run_scorecard=scorecards,
        merged_pulls=pulls,
    )
    out = capsys.readouterr()
    return code, out.out, out.err, ledger, scorecards, pulls


def closed_rows(ledger: NorthStarLedger) -> list[dict]:
    return [row for row in ledger.rows() if row["event"] == "closed"]


# --- due and not due -------------------------------------------------------------


def test_a_verdict_six_days_twenty_three_hours_old_is_not_due(tmp_path, capsys):
    last = reviewed_row(NOW - timedelta(days=6, hours=23), **{"Match quality": 3})
    code, out, _, _, scorecards, pulls = run_sweep(tmp_path, capsys, ledger_rows=[last])
    assert code == 0
    assert "grantspider: not due (last reviewed 2026-12-10)" in out
    assert scorecards.calls == [] and pulls.calls == []


def test_a_verdict_seven_days_one_hour_old_is_due(tmp_path, capsys):
    reviewed_at = NOW - timedelta(days=7, hours=1)
    last = reviewed_row(reviewed_at, **{"Match quality": 3})
    code, out, _, _, scorecards, pulls = run_sweep(tmp_path, capsys, ledger_rows=[last])
    assert code == 0
    assert "grantspider: due (last reviewed 2026-12-10)" in out
    assert scorecards.calls == [(COMMAND, tmp_path / "gs")]
    assert pulls.calls == [(GS, "staging", reviewed_at)]


def test_a_repo_never_reviewed_is_due_over_the_last_seven_days(tmp_path, capsys):
    code, out, _, _, _, pulls = run_sweep(tmp_path, capsys)
    assert code == 0
    assert "grantspider: due (never reviewed)" in out
    assert pulls.calls == [(GS, "staging", NOW - timedelta(days=7))]


def test_the_newest_verdict_decides_due_whatever_its_place_in_the_file(tmp_path, capsys):
    rows = [reviewed_row(NOW - timedelta(days=1)), reviewed_row(NOW - timedelta(days=9))]
    code, out, *_ = run_sweep(tmp_path, capsys, ledger_rows=rows)
    assert code == 0
    assert "grantspider: not due (last reviewed 2026-12-16)" in out


# --- the scorecard read ----------------------------------------------------------


def test_a_scorecard_that_exits_one_is_exit_one_naming_the_repo_and_no_table(tmp_path, capsys):
    code, out, _, ledger, _, pulls = run_sweep(tmp_path, capsys, scorecards=Scorecards(1, "{}"))
    assert code == 1
    assert "grantspider: due (never reviewed) but COULD NOT READ" in out
    assert "exited 1" in out
    assert "last week" not in out and "Verdict:" not in out
    assert pulls.calls == []
    assert [row["event"] for row in ledger.rows()] == ["closed"]
    assert closed_rows(ledger)[0]["unreadable"] == 1


def test_an_unknown_schema_is_unreadable(tmp_path, capsys):
    doc = json.dumps({"schema": "north-star-scorecard/2", "rows": [{"row": "a"}]})
    code, out, *_ = run_sweep(tmp_path, capsys, scorecards=Scorecards(0, doc))
    assert code == 1
    assert "unknown scorecard schema 'north-star-scorecard/2'" in out


@pytest.mark.parametrize(
    ("stdout", "message"),
    [
        ("not json", "no JSON document"),
        (json.dumps({"schema": "north-star-scorecard/1", "rows": []}), "no rows"),
        (json.dumps({"schema": "north-star-scorecard/1", "rows": [{"status": "met"}]}), "no name"),
        (
            json.dumps({"schema": "north-star-scorecard/1",
                        "rows": [{"row": "a", "status": "met"}, {"row": "a", "status": "met"}]}),
            "names a row twice",
        ),
        (json.dumps({"schema": "north-star-scorecard/1", "rows": [{"row": "a", "status": "ok"}]}),
         "unknown status 'ok'"),
        (json.dumps({"schema": "north-star-scorecard/1", "rows": ["a"]}), "is not an object"),
    ],
)
def test_a_document_that_is_not_a_scorecard_is_refused(stdout, message):
    with pytest.raises(ScorecardUnreadable, match=message):
        parse_scorecard(ScorecardRun(0, stdout))


def test_any_other_nonzero_exit_is_unreadable():
    with pytest.raises(ScorecardUnreadable, match="exited 3"):
        parse_scorecard(ScorecardRun(3, scorecard_doc(a=1)))


def test_a_due_repo_without_a_scorecard_is_not_configured_and_exit_two(tmp_path, capsys):
    code, out, _, ledger, scorecards, pulls = run_sweep(tmp_path, capsys, scorecard=None)
    assert code == 2
    assert "grantspider: due (never reviewed) but NOT CONFIGURED" in out
    assert "declares no north_star.scorecard command" in out
    assert "last week" not in out
    assert scorecards.calls == [] and pulls.calls == []
    assert closed_rows(ledger)[0]["not_configured"] == 1


def test_a_scorecard_command_reporting_nothing_configured_is_exit_two(tmp_path, capsys):
    code, out, *_ = run_sweep(tmp_path, capsys, scorecards=Scorecards(2, ""))
    assert code == 2
    assert "reports nothing configured (exit 2)" in out


def test_a_not_due_repo_without_a_scorecard_is_measured(tmp_path, capsys):
    last = reviewed_row(NOW - timedelta(days=1))
    code, out, *_ = run_sweep(tmp_path, capsys, scorecard=None, ledger_rows=[last])
    assert code == 0
    assert "grantspider: not due" in out


def test_no_declared_north_star_is_exit_two_and_still_closes(tmp_path, capsys):
    code, out, _, ledger, *_ = run_sweep(tmp_path, capsys, declare=False)
    assert code == 2
    assert "no registry.yaml context declares a north star" in out
    assert closed_rows(ledger) == [
        {"event": "closed", "run": closed_rows(ledger)[0]["run"], "at": stamp(NOW), "repos": 0,
         "due": 0, "measured": 0, "not_configured": 0, "unreadable": 0, "exit": 2}
    ]


def test_an_unreadable_repo_outranks_a_not_configured_one(tmp_path, capsys):
    path = registry_file(tmp_path)
    data = yaml.safe_load(path.read_text())
    data["contexts"].append(
        {"id": "aigranthelper", "repo": "https://github.com/NathanKrupa/aigranthelper.git",
         "branch": "staging", "north_star": {"doc": "docs/ns.md"}}
    )
    path.write_text(yaml.safe_dump(data))
    ledger = NorthStarLedger(tmp_path / "ledger.jsonl")
    code = script.main([], registry_path=path, ledger=ledger, now=lambda: NOW,
                       run_scorecard=Scorecards(1, ""), merged_pulls=Pulls())
    out = capsys.readouterr().out
    assert code == 1
    assert "aigranthelper: due (never reviewed) but NOT CONFIGURED" in out
    assert "1 not configured, 1 unreadable" in out


def test_github_unreadable_is_exit_one(tmp_path, capsys):
    pulls = Pulls(error=TruncatedReadError("read 3 merged PRs but GitHub counts 4"))
    code, out, _, ledger, *_ = run_sweep(tmp_path, capsys, pulls=pulls)
    assert code == 1
    assert "merged PRs could not be read — read 3 merged PRs" in out
    assert [row["event"] for row in ledger.rows()] == ["closed"]


def test_a_repo_with_no_checkout_is_unreadable(tmp_path, capsys):
    path = registry_file(tmp_path)
    data = yaml.safe_load(path.read_text())
    del data["contexts"][1]["local_path"]
    path.write_text(yaml.safe_dump(data))
    code = script.main([], registry_path=path, ledger=NorthStarLedger(tmp_path / "l.jsonl"),
                       now=lambda: NOW, run_scorecard=Scorecards(), merged_pulls=Pulls())
    assert code == 1
    assert "has no local_path" in capsys.readouterr().out


def test_a_malformed_declaration_is_exit_one(tmp_path, capsys):
    path = registry_file(tmp_path)
    data = yaml.safe_load(path.read_text())
    data["contexts"][1]["north_star"]["scorcard"] = "x"
    path.write_text(yaml.safe_dump(data))
    code = script.main([], registry_path=path, ledger=NorthStarLedger(tmp_path / "l.jsonl"),
                       now=lambda: NOW, run_scorecard=Scorecards(), merged_pulls=Pulls())
    assert code == 1
    assert "could not read the registry's north stars" in capsys.readouterr().err


# --- last week's column ----------------------------------------------------------


def test_last_weeks_column_reads_the_newest_of_two_prior_verdicts(tmp_path, capsys):
    rows = [
        reviewed_row(NOW - timedelta(days=21), **{"Match quality": 1}),
        reviewed_row(NOW - timedelta(days=14), **{"Match quality": 2}),
    ]
    scorecards = Scorecards(0, scorecard_doc(**{"Match quality": 5}))
    code, out, *_ = run_sweep(tmp_path, capsys, scorecards=scorecards, ledger_rows=rows)
    assert code == 0
    line = next(line for line in out.splitlines() if line.strip().startswith("Match quality"))
    assert line.split()[2:5] == ["5", "2", "+3"]


def test_a_row_absent_last_week_reads_new(tmp_path, capsys):
    rows = [reviewed_row(NOW - timedelta(days=8), **{"Other": 1})]
    code, out, *_ = run_sweep(tmp_path, capsys, ledger_rows=rows)
    line = next(line for line in out.splitlines() if line.strip().startswith("Match quality"))
    assert line.split()[2:5] == ["3", "-", "new"]


def test_non_numeric_values_read_equal_or_changed(tmp_path, capsys):
    rows = [reviewed_row(NOW - timedelta(days=8), a="x", b="y")]
    code, out, *_ = run_sweep(tmp_path, capsys, ledger_rows=rows,
                              scorecards=Scorecards(0, scorecard_doc(a="x", b="z")))
    by_row = {line.split()[0]: line.split() for line in out.splitlines() if line.startswith("  ")}
    assert by_row["a"][3] == "=" and by_row["b"][3] == "changed"


# --- the two flags and the PR lines ----------------------------------------------


def test_no_row_moved_fires_on_merged_prs_and_identical_values(tmp_path, capsys):
    rows = [reviewed_row(NOW - timedelta(days=8), **{"Match quality": 3})]
    pulls = Pulls(pull(1, "North star: Match quality"))
    code, out, *_ = run_sweep(tmp_path, capsys, ledger_rows=rows, pulls=pulls)
    assert code == 0
    assert "FLAG: no scorecard row moved this week, with 1 PR(s) merged" in out


def test_no_row_moved_is_silent_when_a_row_changed(tmp_path, capsys):
    rows = [reviewed_row(NOW - timedelta(days=8), **{"Match quality": 2})]
    pulls = Pulls(pull(1, "North star: Match quality"))
    code, out, *_ = run_sweep(tmp_path, capsys, ledger_rows=rows, pulls=pulls)
    assert "no scorecard row moved" not in out


def test_no_row_moved_is_silent_when_no_pr_merged(tmp_path, capsys):
    rows = [reviewed_row(NOW - timedelta(days=8), **{"Match quality": 3})]
    code, out, *_ = run_sweep(tmp_path, capsys, ledger_rows=rows)
    assert "0 PR(s) merged to staging since 2026-12-09:" in out
    assert "FLAG" not in out


def test_no_row_moved_needs_a_prior_verdict_to_compare_with(tmp_path, capsys):
    pulls = Pulls(pull(1, "North star: Match quality"))
    code, out, *_ = run_sweep(tmp_path, capsys, pulls=pulls)
    assert "FLAG" not in out


def test_a_pr_with_no_north_star_line_is_listed_as_none(tmp_path, capsys):
    pulls = Pulls(pull(7, "Closes #1\n\nNo line here."), pull(8, "North star: match QUALITY"))
    code, out, *_ = run_sweep(tmp_path, capsys, pulls=pulls)
    assert f"#7 Invented PR 7 — North star: {NO_LINE}" in out
    assert "#8 Invented PR 8 — North star: match QUALITY" in out
    assert "2 PR(s) merged to staging" in out


def test_mostly_unnamed_fires_when_most_prs_name_no_row(tmp_path, capsys):
    pulls = Pulls(pull(1, "North star: hygiene"), pull(2), pull(3, "North star: Match quality"))
    code, out, *_ = run_sweep(tmp_path, capsys, pulls=pulls)
    assert "FLAG: 2 of 3 merged PRs name no scorecard row" in out


def test_mostly_unnamed_is_silent_at_exactly_half(tmp_path, capsys):
    pulls = Pulls(pull(1), pull(2, "North star: Match quality"))
    code, out, *_ = run_sweep(tmp_path, capsys, pulls=pulls)
    assert "name no scorecard row" not in out


ROWS = Scorecards(0, scorecard_doc(match_quality=3, **{"Funder pages, live": 1, "p@10 0.85": 2}))


@pytest.mark.parametrize(
    "line",
    [
        "Match Quality",
        "match quality — the ranking reads past grants",
        "MATCH-QUALITY – the ranking",
        "Match Quality - the ranking",
        "match quality -the ranking",
        "match quality- the ranking",
        "Match quality.",
        "match_quality--the ranking",
        "Match  Quality (the ranking)",
        "match quality, by way of the ranking",
        "Match quality. The ranking reads past grants",
        "`match_quality` — the ranking",
        "match_quality` (the ranking)",
        "**Match quality** — the ranking",
        "Funder pages, live",
        "funder-pages, live",
        "P@10 0.85",
        "p@10 0.85 — the ranking",
    ],
)
def test_a_line_naming_a_row_in_the_docs_words_names_it(tmp_path, capsys, line):
    pulls = Pulls(pull(1, f"North star: {line}"))
    code, out, *_ = run_sweep(tmp_path, capsys, scorecards=ROWS, pulls=pulls)
    assert code == 0
    assert "merged PRs name no scorecard row" not in out
    assert UNMATCHED not in out


@pytest.mark.parametrize(
    "line", ["hygiene", "ops", "none", "Hygiene — a tidy-up", "ops (a timer)", "`none`"]
)
def test_a_line_declaring_no_row_names_none_and_is_not_unmatched(tmp_path, capsys, line):
    pulls = Pulls(pull(1, f"North star: {line}"))
    _, out, *_ = run_sweep(tmp_path, capsys, scorecards=ROWS, pulls=pulls)
    assert "FLAG: 1 of 1 merged PRs name no scorecard row" in out
    assert UNMATCHED not in out


@pytest.mark.parametrize(
    "line",
    ["funder matching quality", "match", "match quality index", "the ranking — match quality",
     "opsec", "matchquality"],
)
def test_a_line_matching_no_row_is_unmatched_and_still_names_none(tmp_path, capsys, line):
    pulls = Pulls(pull(1, f"North star: {line}"))
    _, out, *_ = run_sweep(tmp_path, capsys, scorecards=ROWS, pulls=pulls)
    assert "FLAG: 1 of 1 merged PRs name no scorecard row" in out
    assert f"  1 {UNMATCHED}:\n    #1 Invented PR 1 — North star: {line}\n" in out


def test_unmatched_lines_are_listed_after_the_others_and_only_there(tmp_path, capsys):
    pulls = Pulls(
        pull(1, "North star: a paraphrase"), pull(2), pull(3, "North star: hygiene"),
        pull(4, "North star: match quality"), pull(5, "North star: another"),
    )
    _, out, *_ = run_sweep(tmp_path, capsys, scorecards=ROWS, pulls=pulls)
    lines = out.splitlines()
    first = next(n for n, line in enumerate(lines) if "PR(s) merged to staging" in line)
    assert lines[first].startswith("  5 PR(s) merged")
    assert [line.split()[0] for line in lines[first + 1 : first + 7]] == [
        "#2", "#3", "#4", "2", "#1", "#5"
    ]
    assert lines[first + 4] == f"  2 {UNMATCHED}:"
    assert "FLAG: 4 of 5 merged PRs name no scorecard row" in out


# --- the ledger ------------------------------------------------------------------


def test_a_run_with_nothing_due_still_writes_its_closing_row(tmp_path, capsys):
    last = reviewed_row(NOW - timedelta(days=2))
    code, _, _, ledger, *_ = run_sweep(tmp_path, capsys, ledger_rows=[last])
    assert code == 0
    closed = closed_rows(ledger)
    assert len(closed) == 1
    assert closed[0]["repos"] == 1 and closed[0]["due"] == 0 and closed[0]["exit"] == 0
    assert closed[0]["at"] == stamp(NOW)


def test_a_measured_run_writes_its_values_beside_its_closing_row(tmp_path, capsys):
    pulls = Pulls(pull(1), pull(2))
    code, _, _, ledger, *_ = run_sweep(tmp_path, capsys, pulls=pulls)
    measured, closed = ledger.rows()
    assert measured["event"] == "measured" and measured["run"] == closed["run"]
    assert measured["values"] == {"Match quality": 3} and measured["pulls"] == 2
    assert closed["measured"] == 1 and closed["due"] == 1


def test_a_malformed_ledger_line_is_exit_one(tmp_path, capsys):
    ledger_path = tmp_path / "state" / "ledger.jsonl"
    ledger_path.parent.mkdir(parents=True)
    ledger_path.write_text(json.dumps(reviewed_row(NOW)).replace("+00:00", "") + "\n")
    code = script.main([], registry_path=registry_file(tmp_path),
                       ledger=NorthStarLedger(ledger_path), now=lambda: NOW,
                       run_scorecard=Scorecards(), merged_pulls=Pulls())
    assert code == 1
    assert "ledger.jsonl:1" in capsys.readouterr().err


@pytest.mark.parametrize(
    "line",
    [
        '{"event": "opened", "at": "2026-12-16T00:00:00+00:00"}',
        '{"event": "reviewed", "at": "2026-12-16T00:00:00+00:00", "repo": "grantspider"}',
        '{"event": "reviewed", "at": "2026-12-16T00:00:00+00:00", "repo": "g", "values": []}',
        '{"event": "closed", "run": "r1", "at": "2026-12-16T00:00:00"}',
        '{"event": "measured", "at": "2026-12-16T00:00:00+00:00", "repo": "g", "values": {}}',
        "not json",
    ],
)
def test_ledger_rows_that_do_not_parse_are_refused(tmp_path, line):
    path = tmp_path / "ledger.jsonl"
    path.write_text(line + "\n")
    with pytest.raises(Exception, match="ledger.jsonl:1"):
        NorthStarLedger(path).rows()


# --- record ----------------------------------------------------------------------


def measured_rows(at: datetime, run: str = "r1", *, close: bool = True, **values) -> list[dict]:
    rows = [{"event": "measured", "run": run, "at": stamp(at), "repo": "grantspider",
             "measured_at": "", "values": values, "pulls": 0}]
    if close:
        rows.append({"event": "closed", "run": run, "at": stamp(at)})
    return rows


def run_record(tmp_path, capsys, rows, *argv):
    ledger = NorthStarLedger(tmp_path / "ledger.jsonl")
    if rows:
        ledger.append(rows)
    argv = list(argv) or ["record", "grantspider", "reviewed", "--note", "on course"]
    code = script.main(argv, registry_path=registry_file(tmp_path), ledger=ledger,
                       now=lambda: NOW)
    out = capsys.readouterr()
    return code, out.out, out.err, ledger


def test_record_copies_the_newest_closed_measurement(tmp_path, capsys):
    rows = [*measured_rows(NOW - timedelta(hours=5), "r1", a=1),
            *measured_rows(NOW - timedelta(hours=1), "r2", a=2)]
    code, out, _, ledger = run_record(tmp_path, capsys, rows)
    assert code == 0
    assert "Recorded grantspider as reviewed" in out
    review = ledger.rows()[-1]
    assert review == {"event": "reviewed", "at": stamp(NOW), "repo": "grantspider",
                      "note": "on course", "values": {"a": 2}, "measured_run": "r2"}


def test_record_skips_a_measurement_whose_run_never_closed(tmp_path, capsys):
    rows = [*measured_rows(NOW - timedelta(hours=5), "r1", a=1),
            *measured_rows(NOW - timedelta(hours=1), "r2", close=False, a=2)]
    code, _, _, ledger = run_record(tmp_path, capsys, rows)
    assert code == 0
    assert ledger.rows()[-1]["values"] == {"a": 1}


def test_record_refuses_with_no_measurement(tmp_path, capsys):
    code, _, err, ledger = run_record(tmp_path, capsys, [])
    assert code == 2
    assert "no measured review to record; run the sweep first" in err
    assert ledger.rows() == []


def test_record_refuses_a_measurement_a_day_old(tmp_path, capsys):
    rows = measured_rows(NOW - timedelta(hours=24), a=1)
    code, _, err, ledger = run_record(tmp_path, capsys, rows)
    assert code == 2
    assert "over a day old" in err
    assert len(ledger.rows()) == 2


def test_record_accepts_a_measurement_just_under_a_day_old(tmp_path, capsys):
    rows = measured_rows(NOW - timedelta(hours=23, minutes=59), a=1)
    code, *_ = run_record(tmp_path, capsys, rows)
    assert code == 0


def test_record_refuses_a_measurement_already_reviewed(tmp_path, capsys):
    rows = [*measured_rows(NOW - timedelta(hours=2), a=1),
            reviewed_row(NOW - timedelta(hours=1), a=1)]
    code, _, err, ledger = run_record(tmp_path, capsys, rows)
    assert code == 2
    assert "already reviewed" in err
    assert len(ledger.rows()) == 3


def test_record_refuses_an_undeclared_repo(tmp_path, capsys):
    rows = measured_rows(NOW - timedelta(hours=1), a=1)
    code, _, err, _ = run_record(tmp_path, capsys, rows,
                                 "record", "other", "reviewed", "--note", "x")
    assert code == 2
    assert "other declares no north star" in err


@pytest.mark.parametrize("note", ["", "   ", "two\nlines"])
def test_record_refuses_a_note_that_is_not_one_line(tmp_path, note):
    ledger = NorthStarLedger(tmp_path / "ledger.jsonl")
    ledger.append(measured_rows(NOW - timedelta(hours=1), a=1))
    with pytest.raises(RecordError, match="one non-empty line"):
        record(ledger, ["grantspider"], "grantspider", note, NOW)
    assert len(ledger.rows()) == 2


def test_a_recorded_review_makes_the_repo_not_due(tmp_path, capsys):
    code, *_ , ledger, _, _ = run_sweep(tmp_path, capsys)
    assert code == 0
    record(ledger, ["grantspider"], "grantspider", "on course", NOW)
    code = script.main([], registry_path=registry_file(tmp_path), ledger=ledger,
                       now=lambda: NOW + timedelta(days=1), run_scorecard=Scorecards(),
                       merged_pulls=Pulls())
    assert code == 0
    assert "grantspider: not due (last reviewed 2026-12-17)" in capsys.readouterr().out


# --- the connectors --------------------------------------------------------------


def write_fixture_command(checkout: Path, stdout: str, code: int = 0) -> None:
    binary = checkout / ".venv" / "bin" / "scorecard"
    binary.parent.mkdir(parents=True)
    payload = checkout / "payload.json"
    payload.write_text(stdout)
    binary.write_text(f"#!/bin/sh\ncat {payload}\nexit {code}\n")
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)


def test_the_cli_runs_the_checkouts_own_console_script(tmp_path):
    write_fixture_command(tmp_path, scorecard_doc(a=4))
    run = ScorecardCli()(COMMAND, tmp_path)
    assert run.returncode == 0
    assert parse_scorecard(run).values() == {"a": 4}


def test_the_cli_reports_a_fixture_commands_exit(tmp_path):
    write_fixture_command(tmp_path, "boom", code=1)
    assert ScorecardCli()(COMMAND, tmp_path) == ScorecardRun(1, "boom")


def test_the_cli_leaves_a_command_with_no_local_script_alone(tmp_path):
    assert ScorecardCli.argv("grantspider dev north-star-scorecard --json", tmp_path) == [
        "grantspider", "dev", "north-star-scorecard", "--json"
    ]


def test_the_sweep_end_to_end_through_a_fixture_command(tmp_path, capsys):
    write_fixture_command(tmp_path / "gs", scorecard_doc(**{"Match quality": 9}))
    ledger = NorthStarLedger(tmp_path / "ledger.jsonl")
    code = script.main([], registry_path=registry_file(tmp_path), ledger=ledger,
                       now=lambda: NOW, merged_pulls=Pulls(pull(1)))
    out = capsys.readouterr().out
    assert code == 0
    assert "Match quality" in out and " 9 " in out


def search_page(nodes, count, cursor=None):
    return {"data": {"search": {"issueCount": count,
                                "pageInfo": {"hasNextPage": cursor is not None,
                                             "endCursor": cursor},
                                "nodes": nodes}}}


def pr_node(number):
    return {"number": number, "title": f"t{number}", "body": "b", "mergedAt": "2026-12-16T00:00:00Z"}


def test_merged_pulls_reads_every_page():
    pages = [search_page([pr_node(2)], 2, "c1"), search_page([pr_node(1)], 2)]
    calls = []

    def run(args):
        calls.append(args)
        return pages[len(calls) - 1]

    pulls = GithubMergedPulls(run=run)(GS, "staging", NOW)
    assert [p.number for p in pulls] == [1, 2]
    assert "cursor=c1" in calls[1]
    assert f"q={search_query(GS, 'staging', NOW)}" in calls[0]


def test_merged_pulls_refuses_a_short_read():
    with pytest.raises(TruncatedReadError, match="read 1 merged PRs but GitHub counts 2"):
        GithubMergedPulls(run=lambda args: search_page([pr_node(1)], 2))(GS, "staging", NOW)


def test_merged_pulls_refuses_an_unreadable_payload():
    with pytest.raises(GhError, match="came back unreadable"):
        GithubMergedPulls(run=lambda args: {"data": {}})(GS, "staging", NOW)


def test_merged_pulls_refuses_graphql_errors():
    with pytest.raises(GhError, match="GraphQL errors"):
        GithubMergedPulls(run=lambda args: {"errors": ["x"]})(GS, "staging", NOW)


def test_the_search_names_the_branch_and_the_moment_in_utc():
    since = datetime(2026, 12, 10, 7, 30, tzinfo=UTC)
    assert search_query(GS, "staging", since) == (
        f"repo:{GS} is:pr is:merged base:staging merged:>=2026-12-10T07:30:00Z"
    )


# --- the session-start doctrine --------------------------------------------------


def test_claude_md_runs_the_north_star_review_at_session_start():
    text = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "## Session start — the ten sweeps" in text
    section = text.split("## Session start", 1)[1].split("\n## ", 1)[0]
    block = section.split("```bash", 1)[1].split("```", 1)[0]
    assert [line for line in block.splitlines() if "north_star_review.py" in line] == [
        ".venv/bin/python scripts/north_star_review.py      # whether the work still serves its north star"
    ]
    assert "**North-star review** (`scripts/north_star_review.py`" in section


def test_a_ledger_that_cannot_be_written_is_exit_one(tmp_path, capsys):
    blocker = tmp_path / "state"
    blocker.write_text("a file where the ledger's directory should be")
    code = script.main([], registry_path=registry_file(tmp_path),
                       ledger=NorthStarLedger(blocker / "ledger.jsonl"), now=lambda: NOW,
                       run_scorecard=Scorecards(), merged_pulls=Pulls())
    assert code == 1
    assert "could not read or write the ledger" in capsys.readouterr().err


def test_a_scorecard_that_cannot_be_started_is_unreadable(tmp_path, capsys):
    def refuse(argv, **kwargs):
        raise FileNotFoundError(argv[0])

    with pytest.raises(ScorecardUnavailableError, match="could not run `scorecard --json`"):
        ScorecardCli(run=refuse)(COMMAND, tmp_path)

    def timeout(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, 1)

    with pytest.raises(ScorecardUnavailableError, match="timed out"):
        ScorecardCli(run=timeout, timeout=1)(COMMAND, tmp_path)

    def broken(command, checkout):
        raise ScorecardUnavailableError("could not run it")

    code, out, *_ = run_sweep(tmp_path, capsys, scorecards=broken)
    assert code == 1
    assert "scorecard could not be read — could not run it" in out


def test_last_week_reads_the_verdict_and_record_the_measurement_when_both_are_in_the_ledger(
    tmp_path, capsys
):
    rows = [
        reviewed_row(NOW - timedelta(days=8), **{"Match quality": 1}),
        *measured_rows(NOW - timedelta(days=1), "r-unrecorded", **{"Match quality": 2}),
    ]
    scorecards = Scorecards(0, scorecard_doc(**{"Match quality": 5}))
    code, out, _, ledger, *_ = run_sweep(tmp_path, capsys, scorecards=scorecards, ledger_rows=rows)
    assert code == 0
    line = next(line for line in out.splitlines() if line.strip().startswith("Match quality"))
    assert line.split()[2:5] == ["5", "1", "+4"]
    recorded = record(ledger, ["grantspider"], "grantspider", "on course", NOW)
    assert recorded["values"] == {"Match quality": 5}


def test_record_copies_the_newest_measurement_whatever_its_place_in_the_file(tmp_path, capsys):
    rows = [*measured_rows(NOW - timedelta(hours=1), "r-new", a=2),
            *measured_rows(NOW - timedelta(hours=5), "r-old", a=1)]
    code, _, _, ledger = run_record(tmp_path, capsys, rows)
    assert code == 0
    assert ledger.rows()[-1]["measured_run"] == "r-new"


def test_a_first_review_with_a_null_valued_row_raises_no_flag(tmp_path, capsys):
    doc = json.dumps({"schema": "north-star-scorecard/1", "measured_at": "x",
                      "rows": [{"row": "Match quality", "value": None, "target": 10,
                                "status": "unmeasured", "evidence": None}]})
    pulls = Pulls(pull(1, "North star: Match quality"))
    code, out, *_ = run_sweep(tmp_path, capsys, scorecards=Scorecards(0, doc), pulls=pulls)
    assert code == 0
    assert "FLAG" not in out


def test_merged_pulls_refuses_a_count_that_changed_between_pages():
    pages = [search_page([pr_node(1)], 2, "c1"), search_page([pr_node(2)], 1)]
    calls = []

    def run(args):
        calls.append(args)
        return pages[len(calls) - 1]

    with pytest.raises(TruncatedReadError, match="GitHub counts 1, 2"):
        GithubMergedPulls(run=run)(GS, "staging", NOW)
