# ABOUTME: Reads a dispatched agent's transcript for what its own report cannot be trusted to say.
# ABOUTME: Finds a tool call held on an unanswered `ask` prompt, and checks a reported duration.
"""What a dispatched run's transcript shows, as opposed to what the run reports.

Two questions, both raised by OS#674 (AG#2736, 2026-11-07):

* **Is the agent held on a confirmation prompt?** ``check_destructive_command.py``
  answers some commands with ``permissionDecision: "ask"``. An unattended
  subagent then waits for a human who is not watching, and nothing reaches the
  orchestrator. The transcript records it: a ``PreToolUse`` hook attachment
  carrying the ``ask`` for a ``tool_use`` id, and no ``tool_result`` for that id
  after it. AG#2736 sat that way from 03:52 to 10:36 UTC. A prompt the harness
  raises by its own permission rules leaves no such attachment (OS#860), only a
  call with no result and a transcript that stops growing. That shape is read as
  held once it is older than any foreground command may run: see
  :func:`silent_call` for what it cannot tell apart.
* **Was ``duration_seconds`` measured?** That agent reported 9000 for a run of
  about 27,060 seconds. A duration is measured when it equals the difference of
  the ``started_at`` and ``ended_at`` stamps the report carries, and, given the
  transcript, when it agrees with the span of the agent's own turns in it.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml

#: The hook decision that waits for a human rather than refusing.
ASK = "ask"

#: Slack between a report's duration and the transcript's span. The agent takes
#: its stamps a little after its first entry and a little before its last.
SPAN_TOLERANCE_S = 300

#: Minutes a transcript may stand still on an unanswered call before the call is
#: read as held. It has to exceed the longest legitimate wait, and the Bash tool
#: caps a foreground command at 10 minutes. The hook ``ask`` keeps its
#: own, shorter threshold: that prompt is on record and needs no inference.
SILENT_MIN = 13.0

#: Tools that run another agent, so a call with no result for hours is at work.
NESTED_AGENT_TOOLS = frozenset({"Agent", "Task"})

#: The tool whose call carries an agent's final report.
HANDBACK_TOOL = "SubagentHandback"


class TranscriptUnreadable(RuntimeError):
    """A transcript that could not be read or parsed — never "nothing pending"."""


@dataclass(frozen=True)
class PendingPrompt:
    """A tool call that nobody answered: one a hook asked about, or a silent one.

    ``tool`` is set for a silent call alone, whose prompt is inferred; ``asked_at``
    is then the last time its transcript moved.
    """

    transcript: str
    tool_use_id: str
    asked_at: datetime
    reason: str
    tool: str = ""

    def age_min(self, now: datetime) -> float:
        return (now - self.asked_at).total_seconds() / 60.0


def parse_stamp(text: str) -> datetime:
    """An ISO-8601 stamp as an aware UTC datetime. A naive stamp is rejected."""
    stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError(f"stamp {text!r} carries no timezone")
    return stamp.astimezone(UTC)


def read_entries(path: Path) -> list[dict]:
    """Every JSON entry of a transcript, in order: :func:`iter_entries` as a list."""
    return list(iter_entries(path))


def iter_entries(path: Path) -> Iterator[dict]:
    """Every JSON entry of a transcript, in order, read one line at a time.

    A transcript is JSON Lines, so it is split on ``\\n`` alone. Claude Code writes
    U+2028 and U+2029 raw inside JSON strings, JSON allows U+0085 there too, and
    ``str.splitlines()`` breaks on all three; the bytes are read in binary, so a
    ``\\r`` is not a break either (OS#740).

    A transcript is appended while the agent runs, so a final line that does not
    decode or parse is read as a write still in progress and dropped; each line is
    decoded on its own, so a write cut inside a character spoils only its own line.
    A bad line anywhere else means the file is not a transcript, and raises, after
    the entries before it have been yielded.
    """
    try:
        with path.open("rb") as stream:
            held: tuple[int, bytes] | None = None
            for number, raw in enumerate(stream, start=1):
                if held is not None:
                    entry = _parse_line(path, *held, last=False)
                    if entry is not _NO_ENTRY:
                        yield entry
                held = (number, raw.removesuffix(b"\n"))
            if held is not None:
                entry = _parse_line(path, *held, last=True)
                if entry is not _NO_ENTRY:
                    yield entry
    except OSError as error:
        raise TranscriptUnreadable(f"{path}: {error}") from error


#: What :func:`_parse_line` returns for a line that holds no entry; ``None`` is an entry.
_NO_ENTRY = object()


def _parse_line(path: Path, number: int, line: bytes, *, last: bool) -> object:
    """The entry on one transcript line, or ``_NO_ENTRY`` for a blank or cut-off last line."""
    if not line.strip():
        return _NO_ENTRY
    try:
        return json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        if last:
            return _NO_ENTRY
        raise TranscriptUnreadable(f"{path}:{number}: {error}") from error


def _ask_reason(entry: Mapping) -> tuple[str, str] | None:
    """(tool_use_id, reason) when ``entry`` is a PreToolUse hook answering ``ask``."""
    attachment = entry.get("attachment")
    if not isinstance(attachment, Mapping) or attachment.get("hookEvent") != "PreToolUse":
        return None
    try:
        output = json.loads(attachment.get("stdout") or "")
    except json.JSONDecodeError:
        return None
    decision = output.get("hookSpecificOutput", {}) if isinstance(output, Mapping) else {}
    if not isinstance(decision, Mapping) or decision.get("permissionDecision") != ASK:
        return None
    reason = str(decision.get("permissionDecisionReason", "")).splitlines()
    return str(attachment.get("toolUseID", "")), (reason[0] if reason else ASK)


def _blocks(entry: Mapping, kind: str) -> list[Mapping]:
    """The content blocks of type ``kind`` in an entry's message."""
    message = entry.get("message")
    content = message.get("content") if isinstance(message, Mapping) else None
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, Mapping) and b.get("type") == kind]


def _answered_ids(entry: Mapping) -> set[str]:
    """The ``tool_use`` ids a user entry carries results for."""
    return {str(block.get("tool_use_id")) for block in _blocks(entry, "tool_result")}


def _is_own_turn(entry: Mapping) -> bool:
    return entry.get("type") == "assistant"


def silent_call(entries: Iterable[Mapping], transcript: str = "") -> PendingPrompt | None:
    """The call the agent's newest turn is waiting on, or None when it waits on none.

    The clock is the last time the transcript moved, not the call's own stamp:
    calls made in one turn run one after another, so a call may wait far longer
    than a foreground command can run while those before it finish. For the same
    reason the call named is the first unanswered one. A message sent to the agent
    is not movement, since a held agent does not read it.

    Nothing here says why a call is silent. A permission prompt, an agent whose
    session died and a laptop that slept through the call all look the same. A
    turn waiting on a nested agent is never reported, so neither is a call held
    behind one.
    """
    turn: object = None
    waiting: dict[str, str] = {}
    moved: Mapping | None = None
    for entry in entries:
        if _is_own_turn(entry):
            message = entry.get("message")
            this = message.get("id") if isinstance(message, Mapping) else None
            if this is None or this != turn:
                waiting = {}  # the agent went on to a new turn, so older calls are settled
            turn = this
            for block in _blocks(entry, "tool_use"):
                waiting[str(block.get("id"))] = str(block.get("name"))
        elif entry.get("type") == "user" and (answered := _answered_ids(entry)):
            for tool_use_id in answered:
                waiting.pop(tool_use_id, None)
        else:
            continue
        moved = entry
    if moved is None or not waiting:
        return None
    tool_use_id, tool = next(iter(waiting.items()))
    if tool in NESTED_AGENT_TOOLS:
        return None
    try:
        stamp = parse_stamp(str(moved["timestamp"]))
    except (KeyError, ValueError) as error:
        raise TranscriptUnreadable(
            f"{transcript}: the newest turn carries no readable timestamp"
        ) from error
    return PendingPrompt(transcript, tool_use_id, stamp, "no result", tool)


def pending_prompts(entries: Iterable[Mapping], transcript: str = "") -> list[PendingPrompt]:
    """Every ``ask`` decision whose tool call has no result after it."""
    asked: dict[str, PendingPrompt] = {}
    for entry in entries:
        found = _ask_reason(entry)
        if found is not None:
            tool_use_id, reason = found
            stamp = parse_stamp(str(entry["timestamp"]))
            asked[tool_use_id] = PendingPrompt(transcript, tool_use_id, stamp, reason)
            continue
        for answered in _answered_ids(entry):
            asked.pop(answered, None)
    return list(asked.values())


def blocked_prompts(
    entries: Iterable[Mapping], now: datetime, warn_min: float, transcript: str = ""
) -> list[PendingPrompt]:
    """The pending prompts that have waited at least ``warn_min`` minutes."""
    return [p for p in pending_prompts(entries, transcript) if p.age_min(now) >= warn_min]


def recent_transcripts(
    root: Path, now: datetime, window_hours: float, session: str | None = None
) -> list[Path]:
    """Subagent transcripts under ``root`` written to within ``window_hours``.

    ``session`` limits the sweep to one session's subagents, so an orchestrator
    watches the agents it launched and not another session's. A held agent
    writes nothing while it waits, so the window must outlast the longest hold
    worth reporting; it bounds the sweep, not the detection.

    Raises ``ValueError`` for a ``session`` that is not an id, or that has no
    ``subagents`` directory: an id that names nothing is not an empty session.
    """
    if session is not None and (session in {"", ".", ".."} or set(session) & set("/\\*?[]")):
        raise ValueError(f"session {session!r} is not a session id")
    if session is not None and not any(p.is_dir() for p in root.glob(f"*/{session}/subagents")):
        raise ValueError(
            f"session {session!r} has no subagents directory under {root}. --session takes the "
            "session's UUID, the name of its transcript (<project>/<uuid>.jsonl), which Bash "
            "prints as $CLAUDE_CODE_SESSION_ID; the number in a scratchpad path is not it. If "
            "the UUID is right, the session has launched no subagent yet"
        )
    cutoff = now.timestamp() - window_hours * 3600
    recent = []
    for path in root.glob(f"*/{session or '*'}/subagents/agent-*.jsonl"):
        try:
            written = path.stat().st_mtime
        except FileNotFoundError:
            continue  # removed between the listing and the stat: nothing to read
        if written >= cutoff:
            recent.append(path)
    return sorted(recent)


def _carries_report(entry: Mapping) -> bool:
    """Whether ``entry`` hands back a report that states a duration."""
    return any(
        block.get("name") == HANDBACK_TOOL and "duration_seconds" in str(block.get("input"))
        for block in _blocks(entry, "tool_use")
    )


def transcript_span_s(entries: Iterable[Mapping]) -> float | None:
    """Seconds from the agent's first own turn to its last; None if fewer than two.

    Only the agent's own turns count. A background subagent's transcript can open
    with messages queued for the session hours before the agent was launched, and
    can gain a notification after it returned (OS#885). An agent woken by such a
    notification takes further turns, so the span ends at the last hand-back that
    carries a report, where there is one.
    """
    own = [e for e in entries if _is_own_turn(e) and e.get("timestamp")]
    reports = [number for number, entry in enumerate(own, start=1) if _carries_report(entry)]
    if reports:
        own = own[: reports[-1]]
    if len(own) < 2:
        return None
    stamps = [parse_stamp(str(entry["timestamp"])) for entry in own]
    return (max(stamps) - min(stamps)).total_seconds()


def _stamp_field(report: Mapping, key: str, problems: list[str]) -> datetime | None:
    value = report.get(key)
    if value is None:
        problems.append(f"{key} is missing — take it with `date -u +%Y-%m-%dT%H:%M:%SZ`")
        return None
    try:
        return parse_stamp(str(value))
    except ValueError:
        problems.append(f"{key} {value!r} is not an ISO-8601 UTC stamp")
        return None


def duration_problems(report: Mapping, span_s: float | None = None) -> list[str]:
    """Why ``report``'s ``duration_seconds`` is not a measurement; empty when it is.

    It must equal ``ended_at - started_at`` to the second. When ``span_s`` (the
    span of the agent's turns in its transcript) is given, it must also agree with that within
    :data:`SPAN_TOLERANCE_S`, so a pair of stamps written to fit an estimate
    fails as well.
    """
    problems: list[str] = []
    reported = report.get("duration_seconds")
    if not isinstance(reported, int) or isinstance(reported, bool):
        problems.append(f"duration_seconds {reported!r} is not an integer")
    started = _stamp_field(report, "started_at", problems)
    ended = _stamp_field(report, "ended_at", problems)
    if started and ended and isinstance(reported, int):
        measured = int((ended - started).total_seconds())
        if measured < 0:
            problems.append(f"ended_at {ended:%H:%M:%S} is before started_at {started:%H:%M:%S}")
        elif abs(reported - measured) > 1:
            problems.append(f"duration_seconds {reported} != ended_at - started_at = {measured}")
    if span_s is not None and isinstance(reported, int):
        if abs(reported - span_s) > SPAN_TOLERANCE_S:
            problems.append(
                f"duration_seconds {reported} disagrees with the transcript's span of "
                f"{span_s:.0f}s (tolerance {SPAN_TOLERANCE_S}s)"
            )
    return problems


@dataclass(frozen=True)
class Sweep:
    """One pass over a set of transcripts: how many were read, and what is held."""

    checked: int
    blocked: tuple[PendingPrompt, ...]


def held_calls(
    entries: Sequence[Mapping],
    now: datetime,
    warn_min: float,
    silent_min: float = SILENT_MIN,
    transcript: str = "",
) -> list[PendingPrompt]:
    """The hook prompts held past ``warn_min``, then the call silent past ``silent_min``.

    A call a hook asked about is judged by ``warn_min`` alone and named once.
    """
    held = blocked_prompts(entries, now, warn_min, transcript)
    asked = {prompt.tool_use_id for prompt in pending_prompts(entries)}
    silent = silent_call(entries, transcript)
    if (
        silent is not None
        and silent.tool_use_id not in asked
        and silent.age_min(now) >= silent_min
    ):
        held.append(silent)
    return held


def sweep(
    paths: Sequence[Path], now: datetime, warn_min: float, silent_min: float = SILENT_MIN
) -> Sweep:
    """Read every transcript in ``paths`` and collect what :func:`held_calls` finds.

    Raises :class:`TranscriptUnreadable` on the first transcript that cannot be
    read, so a sweep that could not look never reports a clear result.
    """
    blocked: list[PendingPrompt] = []
    for path in paths:
        blocked.extend(held_calls(read_entries(path), now, warn_min, silent_min, str(path)))
    return Sweep(len(paths), tuple(blocked))


def watch(
    find: Callable[[datetime], Sequence[Path]],
    warn_min: float,
    for_min: float,
    poll_sec: float,
    *,
    silent_min: float = SILENT_MIN,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleeper: Callable[[float], None] = time.sleep,
) -> Sweep:
    """Sweep every ``poll_sec`` until a prompt is held or ``for_min`` has passed.

    Returns the first sweep that found a held prompt, else the last sweep. It
    ends once either way, so a background run notifies its caller exactly once.
    """
    start = clock()
    while True:
        now = clock()
        result = sweep(find(now), now, warn_min, silent_min)
        if result.blocked or (now - start).total_seconds() >= for_min * 60:
            return result
        sleeper(poll_sec)


_YAML_FENCE = re.compile(r"```ya?ml\n(.*?)```", re.S)


def report_from_text(text: str) -> Mapping:
    """The structured report in ``text``: its first ```yaml fence, else the whole text.

    Raises ``ValueError`` when no mapping can be read from it.
    """
    fence = _YAML_FENCE.search(text)
    try:
        report = yaml.safe_load(fence.group(1) if fence else text)
    except yaml.YAMLError as error:
        raise ValueError(f"report is not YAML: {error}") from error
    if not isinstance(report, Mapping):
        raise ValueError("report holds no YAML mapping")
    return report
