# ABOUTME: dispatch_run on background subagents: a call held with no hook ask (OS#860), the span of the
# ABOUTME: agent's own turns (OS#885), and a --session that names nothing (OS#886). Synthetic transcripts.

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from oversteward import dispatch_run
from tests.dispatch.test_dispatch_run import _before_the_answer, cli

START = datetime(2026, 12, 4, 4, 0, tzinfo=UTC)
SESSION = "0a1b2c3d-0000-4000-8000-000000000001"


def _at(minutes: float) -> str:
    return f"{START + timedelta(minutes=minutes):%Y-%m-%dT%H:%M:%S.000Z}"


def _turn(minutes: float, turn_id: str, *calls: tuple[str, str], **given) -> dict:
    """One assistant entry: its message id, then a (tool, id) pair per call."""
    blocks = [{"type": "tool_use", "id": i, "name": tool, "input": given} for tool, i in calls]
    return {
        "type": "assistant",
        "timestamp": _at(minutes),
        "message": {"id": turn_id, "content": blocks or [{"type": "text", "text": "Done."}]},
    }


def _result(minutes: float, tool_use_id: str) -> dict:
    block = {"type": "tool_result", "tool_use_id": tool_use_id, "content": "ok"}
    return {"type": "user", "timestamp": _at(minutes), "message": {"content": [block]}}


def _queued(minutes: float) -> dict:
    """A message for the session, copied into the subagent's transcript."""
    return {
        "type": "attachment",
        "timestamp": _at(minutes),
        "attachment": {"type": "queued_command", "prompt": "a task finished"},
    }


def _write(root: Path, entries: list[dict], name: str = "a", session: str = SESSION) -> Path:
    path = root / "project" / session / "subagents" / f"agent-{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
    return path


def _held(entries: list[dict], minutes: float, **thresholds) -> list[str]:
    now = START + timedelta(minutes=minutes)
    found = dispatch_run.held_calls(entries, now, thresholds.pop("warn_min", 10), **thresholds)
    return [call.tool_use_id for call in found]


# --- a call held with no hook ask (OS#860) -----------------------------------

HELD = [_turn(0, "m1", ("Bash", "t1")), _result(1, "t1"), _turn(2, "m2", ("Bash", "t2"))]


def test_an_unanswered_call_with_no_hook_ask_is_held():
    assert _held(HELD, 2 + 90) == ["t2"]


def test_an_answered_call_is_not_held():
    assert _held([*HELD, _result(3, "t2")], 2 + 90) == []


def test_an_agent_that_ended_its_turn_is_not_held():
    assert _held([*HELD, _result(3, "t2"), _turn(4, "m3")], 2 + 90) == []


@pytest.mark.parametrize("quiet, held", [(10, []), (12.9, []), (13, ["t2"])])
def test_the_silence_must_outlast_any_foreground_command(quiet, held):
    """A foreground command is stopped at 10 minutes, so 10 quiet minutes can be work."""
    assert dispatch_run.SILENT_MIN > 10
    assert _held(HELD, 2 + quiet) == held


def test_a_call_queued_behind_others_in_its_turn_is_not_held():
    """The third call is 24 minutes old, but the second finished 6 minutes ago."""
    batch = [
        _turn(0, "m1", ("Bash", "t1")),
        _turn(0, "m1", ("Bash", "t2")),
        _turn(0, "m1", ("Bash", "t3")),
        _result(9, "t1"),
        _result(18, "t2"),
    ]
    assert _held(batch, 24) == []
    assert _held(batch, 18 + 13) == ["t3"]


def test_the_first_unanswered_call_of_the_turn_is_the_one_named():
    batch = [_turn(0, "m1", ("Bash", "t1")), _turn(0, "m1", ("Read", "t2"))]
    assert _held(batch, 60) == ["t1"]


def test_a_call_the_agent_went_past_is_not_held():
    """An interrupted call can keep no result while the agent works on."""
    later = [*HELD, _turn(5, "m3", ("Bash", "t3")), _result(6, "t3"), _turn(7, "m4")]
    assert _held(later, 7 + 90) == []


@pytest.mark.parametrize("tool", ["Agent", "Task"])
def test_a_turn_waiting_on_a_nested_agent_is_not_held(tool):
    assert _held([_turn(0, "m1", (tool, "t1"))], 300) == []


def test_a_call_held_ahead_of_a_nested_agent_in_its_turn_is_held():
    batch = [_turn(0, "m1", ("Bash", "t1")), _turn(0, "m1", ("Agent", "t2"))]
    assert _held(batch, 60) == ["t1"]


def test_a_message_sent_to_a_held_agent_does_not_restart_the_clock():
    note = {"type": "user", "timestamp": _at(80), "message": {"content": "are you there?"}}
    assert _held([*HELD, _queued(80), note], 2 + 90) == ["t2"]


def test_an_unstamped_copy_of_the_request_is_not_read_as_the_transcript():
    """The harness logs each request beside the turns, with the calls and no timestamp."""
    copy = {"type": "api-request-blob", "message": {"content": [_result(0, "t2")["message"]["content"][0]]}}
    assert _held([*HELD, copy], 2 + 90) == ["t2"]


def test_a_hook_ask_keeps_its_own_threshold_and_is_named_once():
    asked = _before_the_answer()
    at = dispatch_run.pending_prompts(asked)[0].asked_at

    def held(minutes: float, warn_min: float):
        return dispatch_run.held_calls(asked, at + timedelta(minutes=minutes), warn_min)

    assert [call.tool for call in held(11, 10)] == [""]
    assert [call.tool for call in held(60, 10)] == [""]
    assert held(20, 30) == []


@pytest.mark.parametrize("stamp", [None, "yesterday"])
def test_a_newest_turn_that_cannot_be_dated_is_unreadable_not_clear(tmp_path, capsys, stamp):
    entries = [*HELD[:-1], {**HELD[-1], "timestamp": stamp}]
    path = _write(tmp_path, entries)

    rc = cli.main(["prompts", "--root", str(tmp_path)])

    out = capsys.readouterr().out
    assert rc == 1
    assert f"could not read a transcript: {path}: the newest turn carries no readable" in out
    assert "held prompt(s)" not in out


def _recent(entries: list[dict]) -> list[dict]:
    """``entries`` moved so that their last one is 30 minutes old by the real clock."""
    last = max(dispatch_run.parse_stamp(e["timestamp"]) for e in entries)
    shift = datetime.now(UTC) - timedelta(minutes=30) - last
    return [
        {**e, "timestamp": (dispatch_run.parse_stamp(e["timestamp"]) + shift).isoformat()}
        for e in entries
    ]


@pytest.mark.parametrize("watch", [[], ["--watch", "--for-min", "0"]])
def test_the_cli_alerts_on_a_silent_call_and_says_the_prompt_is_inferred(tmp_path, capsys, watch):
    path = _write(tmp_path, _recent(HELD))

    rc = cli.main(["prompts", "--root", str(tmp_path), "--session", SESSION, *watch])

    out = capsys.readouterr().out
    assert rc == 3
    assert f"BLOCKED {path}: Bash call t2 has no result" in out
    assert "not moved for 30m" in out and "probably on a permission prompt" in out


@pytest.mark.parametrize("watch", [[], ["--watch", "--for-min", "0"]])
def test_the_cli_takes_the_silence_threshold(tmp_path, capsys, watch):
    _write(tmp_path, _recent(HELD))

    rc = cli.main(["prompts", "--root", str(tmp_path), "--silent-min", "45", *watch])

    assert rc == 0
    assert "0 held prompt(s) across 1 transcript(s) checked" in capsys.readouterr().out


# --- the span of the agent's own turns (OS#885) --------------------------------


def _report(minutes: float, seconds: int, turn_id: str = "m9") -> dict:
    return _turn(
        minutes, turn_id, ("SubagentHandback", f"h{minutes}"),
        message=f"```yaml\nduration_seconds: {seconds}\n```",
    )


RUN = [_turn(0, "m1", ("Bash", "t1")), _result(1, "t1"), _report(95, 5700), _result(95, "h95")]


@pytest.mark.parametrize(
    "entries",
    [
        [_queued(-192), _queued(-30), *RUN],
        [*RUN, _queued(150), {"type": "user", "timestamp": _at(160), "message": {"content": "hi"}}],
        [*RUN, _turn(160, "m10"), _turn(161, "m11", ("SubagentHandback", "h2"), message="Noted.")],
    ],
    ids=["queued-before-launch", "written-after-return", "woken-after-return"],
)
def test_foreign_entries_at_either_end_do_not_stretch_the_span(tmp_path, capsys, entries):
    assert dispatch_run.transcript_span_s(entries) == 95 * 60

    transcript = _write(tmp_path, entries)
    report = tmp_path / "report.md"
    report.write_text(
        f"```yaml\nduration_seconds: 5700\nstarted_at: {_at(0)}\nended_at: {_at(95)}\n```\n",
        encoding="utf-8",
    )
    assert cli.main(["report", str(report), "--transcript", str(transcript)]) == 0
    assert "measured: duration_seconds 5700" in capsys.readouterr().out


def test_a_second_report_extends_the_span_to_itself():
    """An agent resumed for more work reports again; its later report covers the whole run."""
    assert dispatch_run.transcript_span_s([*RUN, _report(200, 12000, "m12")]) == 200 * 60


def test_an_agent_with_no_hand_back_is_measured_to_its_last_turn():
    assert dispatch_run.transcript_span_s([*RUN[:2], _turn(40, "m2"), _queued(90)]) == 40 * 60


def test_only_a_hand_back_ends_the_span():
    draft = _turn(5, "m2", ("Write", "t1"), content="duration_seconds: 2400")
    assert dispatch_run.transcript_span_s([_turn(0, "m1"), draft, _turn(40, "m3")]) == 2400


@pytest.mark.parametrize("wrong", [5700 - 301, 5700 + 301])
def test_a_wrong_duration_is_still_refused_between_foreign_entries(wrong):
    entries = [_queued(-192), *RUN, _queued(150)]
    ended = START + timedelta(seconds=wrong)
    report = {"duration_seconds": wrong, "started_at": _at(0), "ended_at": ended.isoformat()}

    problems = dispatch_run.duration_problems(report, dispatch_run.transcript_span_s(entries))

    assert len(problems) == 1 and "disagrees with the transcript's span of 5700s" in problems[0]


@pytest.mark.parametrize("entries", [[_queued(0), _queued(95)], [_queued(0), _turn(95, "m1")]])
def test_a_transcript_without_two_own_turns_cannot_confirm_a_report(tmp_path, capsys, entries):
    transcript = _write(tmp_path, entries)
    report = tmp_path / "report.md"
    report.write_text(
        f"```yaml\nduration_seconds: 5700\nstarted_at: {_at(0)}\nended_at: {_at(95)}\n```\n",
        encoding="utf-8",
    )

    rc = cli.main(["report", str(report), "--transcript", str(transcript)])

    out = capsys.readouterr().out
    assert rc == 2
    assert "could not read" in out and "fewer than two turns" in out


# --- a --session that names nothing (OS#886) -----------------------------------


@pytest.mark.parametrize("watch", [[], ["--watch", "--for-min", "0"]])
def test_an_id_with_no_subagents_directory_names_the_expected_form(tmp_path, capsys, watch):
    """The number above ``scratchpad`` is no session id, and a watch on it sees nothing."""
    _write(tmp_path, HELD)

    rc = cli.main(["prompts", "--root", str(tmp_path), "--session", "539785849354", *watch])

    out = capsys.readouterr().out
    assert rc == 2
    assert "'539785849354' has no subagents directory" in out
    assert "$CLAUDE_CODE_SESSION_ID" in out and "<uuid>.jsonl" in out
    assert "nothing to look at" not in out


def test_a_known_session_with_nothing_recent_still_reads_as_nothing_to_look_at(tmp_path, capsys):
    (tmp_path / "project" / SESSION / "subagents").mkdir(parents=True)

    rc = cli.main(["prompts", "--root", str(tmp_path), "--session", SESSION])

    assert rc == 2
    assert "nothing to look at" in capsys.readouterr().out
