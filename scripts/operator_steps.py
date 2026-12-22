#!/usr/bin/env python3
# ABOUTME: Operator-steps channel — pushes steps Nathan must perform to his Todoist
# ABOUTME: "Operator Steps" project so they never get lost in a session log.
"""CLI: add, list, number, edit, complete and cancel operator steps in Todoist.

Doctrine (Nathan's order, 2026-08-19): whenever a session surfaces a step only
Nathan can perform — a secret to mint, a settings paste, a dashboard click, an
approval — it MUST also be pushed here, and marked done when the step is
verified complete. The session log is not a to-do list.

Every step carries a reference number at the front of its content — ``TD12:
Paste the autoMode block`` — so Nathan can name it in chat ("TD12 is done").
The number is one past the highest TD number Todoist holds for the project,
open steps and completed history alike, or this machine has given out or closed.
Todoist's completed listing lags a close by some seconds (OS#631), so each number
is also kept in a local file, claimed under a lock before its step is created.
Close steps, never delete them: another machine could give a deleted step's
number out again. A verb refuses a reference that names more than one open step.

A step that is no longer needed is cancelled, not done: `cancel` puts the reason
on the step as a comment opening "CANCELLED", then closes it. `done` leaves no
comment, so the two read differently in Todoist's history.

Todoist renders a description as Markdown, which eats a literal `*`, `_` or
backtick. `add` and `edit` therefore put each word holding one in a code span,
where Todoist shows every character as typed (OS#561). Links, code spans and code
blocks already in the text are left as they are.

Stdlib-only (urllib), like every canonical shared script, so it runs from any
repo's venv or bare python3. The token is read in-process from the
ai-assistants context's .env (`TODOIST_API_KEY`), the one place it is
provisioned; never printed.

Usage:
    operator_steps.py add "Paste the autoMode block into settings.json" \
        --description "…full instructions…" [--due tomorrow] [--priority 3]
    operator_steps.py list
    operator_steps.py number          # give any unnumbered open step a TD number
    operator_steps.py edit TD12 --description "…corrected instructions…"
    operator_steps.py done TD12
    operator_steps.py cancel TD12 --reason "superseded by TD15"
"""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

_TOKEN_ENV_PATH = "/home/natha/ai-assistants/.env"
_TOKEN_KEY = "TODOIST_API_KEY"
_API = "https://api.todoist.com/api/v1"
_PROJECT_NAME = "Operator Steps"
_TIMEOUT = 15
_ISO = "%Y-%m-%dT%H:%M:%SZ"
# The completed-tasks endpoint refuses a window wider than about three months.
_COMPLETED_WINDOW = dt.timedelta(days=90)
_PAGE = 200
_TD_PREFIX = re.compile(r"^TD(\d+)\b", re.IGNORECASE)
_TD_REF = re.compile(r"^(?:TD\s*)?(\d+)$", re.IGNORECASE)
# Every TD number this machine has given out or closed, one per line.
_NUMBERS_PATH = Path.home() / ".local" / "state" / "oversteward" / "operator-step-numbers"
_CANCELLED = "CANCELLED"

# Todoist's own editor parses descriptions as CommonMark with bare URLs linked
# (github.com/Doist/typist, src/serializers/html/html.ts), and its help centre names
# code formatting as the way to stop text being reformatted
# (todoist.com/help/articles/format-text-in-a-todoist-task-e5dHw9).
_FENCE = re.compile(r"(`{3,}(?=[^`]*$)|~{3,})\s*(.*)$")
_LANGUAGE = re.compile(r"[\w+#.-]*\s*")
_QUOTE = re.compile(r"(?: {0,3}> ?)+")
# A lone `*` before another is a cron field or a separator, not a bullet.
_LIST_ITEM = re.compile(r" *(?:(?:[-+]|\*(?! +\*(?: |$))|\d{1,9}[.)])(?: {1,4}(?=\S)|\s*$))+")
_HEADING = re.compile(r"#{1,6}(?: |$)")
_CODE_SPAN = r"(?<![\\`])(?P<tick>`+)(?!`).+?(?<!`)(?P=tick)(?!`)"
_MD_LINK = r"\[[^\]]*\]\([^()\s]*\)"
_WORD = re.compile(rf"(?:{_MD_LINK}|{_CODE_SPAN}|\S)+")
# What already shows as typed; a URL holding a `*` is a pattern, not a link.
_LITERAL = re.compile(rf"{_MD_LINK}|{_CODE_SPAN}|https?://[^\s*`]+")


def _token() -> str:
    """Parse the .env in-process; only the one key is read, nothing printed."""
    try:
        with open(_TOKEN_ENV_PATH, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith(f"{_TOKEN_KEY}="):
                    return line.split("=", 1)[1].strip().strip("'\"")
    except OSError as exc:
        sys.exit(f"cannot read {_TOKEN_ENV_PATH}: {exc}")
    sys.exit(f"{_TOKEN_KEY} not found in {_TOKEN_ENV_PATH}")


def _request(method: str, path: str, body: dict | None = None, query: dict | None = None):
    url = f"{_API}{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {_token()}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        sys.exit(f"Todoist {method} {path} failed: HTTP {exc.code} {exc.reason}")
    except urllib.error.URLError as exc:
        sys.exit(f"Todoist unreachable: {exc.reason}")
    return json.loads(raw) if raw else {}


def _paged(path: str, query: dict | None = None, key: str = "results") -> list[dict]:
    """Every v1 collection endpoint pages by next_cursor; read the whole collection."""
    query = {**(query or {}), "limit": _PAGE}
    rows: list[dict] = []
    while True:
        page = _request("GET", path, query=query)
        rows.extend(page.get(key, []))
        cursor = page.get("next_cursor")
        if not cursor:
            return rows
        query = {**query, "cursor": cursor}


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime(_ISO)


def _project() -> dict:
    """The Operator Steps project, created if absent.

    A project created here dates from now — it has no history to read — so the
    create response is not relied on to carry created_at.
    """
    for project in _paged("/projects"):
        if project.get("name") == _PROJECT_NAME:
            return project
    created = _request("POST", "/projects", body={"name": _PROJECT_NAME, "color": "red"})
    return {**created, "created_at": created.get("created_at") or _now_iso()}


def _open_tasks(project_id: str) -> list[dict]:
    return _paged("/tasks", {"project_id": project_id})


def _td_number(content: str) -> int | None:
    """The TD number a task's content leads with, or None when it carries none."""
    match = _TD_PREFIX.match(content)
    return int(match.group(1)) if match else None


def _strip_prefix(content: str) -> str:
    return _TD_PREFIX.sub("", content).lstrip(": ").strip()


def _parse_ref(ref: str) -> int:
    """A reference as Nathan types it — TD12, td12, TD 12 or bare 12 — as its number."""
    match = _TD_REF.match(ref.strip())
    if not match or int(match.group(1)) < 1:
        sys.exit(f"not a TD reference: {ref!r} (expected e.g. TD12)")
    return int(match.group(1))


def _completed_numbers(project: dict) -> list[int]:
    """TD numbers of every completed step, in windows from the project's creation."""
    if not project.get("created_at"):
        sys.exit(f"{_PROJECT_NAME} project payload carries no created_at; cannot read history")
    numbers: list[int] = []
    since = dt.datetime.fromisoformat(project["created_at"]).replace(microsecond=0)
    now = dt.datetime.strptime(_now_iso(), _ISO).replace(tzinfo=dt.timezone.utc)
    while since < now:
        until = min(since + _COMPLETED_WINDOW, now)
        query = {
            "project_id": project["id"],
            "since": since.strftime(_ISO),
            "until": until.strftime(_ISO),
        }
        rows = _paged("/tasks/completed/by_completion_date", query, key="items")
        numbers.extend(n for n in (_td_number(t.get("content", "")) for t in rows) if n)
        since = until
    return numbers


def _next_number(project: dict | None = None) -> int:
    """One past the highest TD number Todoist lists; :func:`_claim` adds what it cannot see yet."""
    project = project or _project()
    open_numbers = [n for n in (_td_number(t["content"]) for t in _open_tasks(project["id"])) if n]
    return max([0, *open_numbers, *_completed_numbers(project)]) + 1


def _claim(number: int, *, closed: bool = False) -> int:
    """Take ``number``, or one past the highest number on file if that is higher.

    The file is read and appended to under an exclusive lock, so two sessions on this
    machine never take the same number. ``closed`` records ``number`` itself, as
    already used. A file that cannot be read stops the command: a guessed number is
    how two steps come to share one.
    """
    try:
        _NUMBERS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with _NUMBERS_PATH.open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            fh.seek(0)
            highest = max((int(line) for line in fh.read().split()), default=0)
            taken = number if closed else max(number, highest + 1)
            fh.write(f"{taken}\n")
    except (OSError, ValueError) as exc:
        sys.exit(f"cannot keep TD numbers in {_NUMBERS_PATH}: {exc}")
    return taken


def _as_code(text: str) -> str:
    """``text`` in a code span, with a delimiter longer than any run of backticks in it."""
    ticks = max((len(run) for run in re.findall("`+", text)), default=0)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{'`' * (ticks + 1)}{pad}{text}{pad}{'`' * (ticks + 1)}"


def _protect_word(match: re.Match) -> str:
    word = match.group()
    if not re.search(r"[*_`]", _LITERAL.sub("", word)):
        return word
    core = word.rstrip(".,;:!?")
    return _as_code(core) + word[len(core) :]


def _fence_length(lines: list[str], body: str, column: int) -> int:
    """How many of ``lines`` the code fence ``body`` opens takes up; 0 when it opens none.

    ``body`` is the first line without its indent, quote and list markers, and ``column``
    is where its list item's text starts: a closing delimiter four columns past that is
    code. A fence never closed runs to the end, unless prose follows its delimiter: that
    is a stray delimiter. One left open when its list or quote ends is not told apart: the
    lines up to the next delimiter are kept as typed.
    """
    opener = _FENCE.match(body)
    if not opener:
        return 0
    mark, info = opener.groups()
    for count, line in enumerate(lines[1:], start=2):
        inner = _QUOTE.sub("", line, count=1).expandtabs(4).rstrip()
        closer = inner.lstrip()
        if closer.startswith(mark) and not closer.strip(mark[0]):
            if len(inner) - len(closer) < column + 4:
                return count
    return len(lines) if _LANGUAGE.fullmatch(info) else 0


def _protect(text: str) -> str:
    """``text`` as Markdown that shows its ``*``, ``_`` and backticks as typed.

    Lines Markdown already reads as a code block are left alone: a fence, or a line
    indented four columns past its list item's text where no paragraph is open.
    """
    lines, out = text.split("\n"), []
    columns: list[int] = []  # where the text of each open list item starts
    quoted, in_paragraph = 0, False
    while len(out) < len(lines):
        raw = lines[len(out)]
        quote = _QUOTE.match(raw)
        rest = raw[quote.end() :] if quote else raw
        depth = quote.group().count(">") if quote else 0
        if depth != quoted:
            columns, in_paragraph, quoted = [], in_paragraph and depth < quoted, depth
        body = rest.lstrip()
        indent = len(rest[: len(rest) - len(body)].expandtabs(4))
        column = columns[-1] if columns else 0
        if not body or (indent < column + 4 and _HEADING.match(body)):
            in_paragraph = False
        while columns and body and indent < columns[-1] and not in_paragraph:
            columns.pop()
        column = columns[-1] if columns else 0
        deep = indent >= column + 4
        if not body or (deep and not in_paragraph):
            out.append(raw)
            continue
        if not deep and (item := _LIST_ITEM.match(" " * indent + body)):
            body = body[item.end() - indent :]
            column = item.end() if body else len(item.group().rstrip()) + 1
            columns = [outer for outer in columns if outer <= indent] + [column]
        length = 0 if deep else _fence_length(lines[len(out) :], body, column)
        if length:
            out.extend(lines[len(out) : len(out) + length])
        else:
            out.append(raw[: len(raw) - len(body)] + _WORD.sub(_protect_word, body))
        in_paragraph = bool(body) and not length and not _HEADING.match(body)
    return "\n".join(out)


def _open_step(ref: str) -> tuple[int, dict]:
    """The one open step ``ref`` names, with its number; exits when there is none or two."""
    number = _parse_ref(ref)
    matches = [t for t in _open_tasks(_project()["id"]) if _td_number(t["content"]) == number]
    if len(matches) > 1:
        sys.exit(
            f"TD{number} names {len(matches)} open steps — close the duplicate in Todoist "
            "by hand first"
        )
    if not matches:
        sys.exit(
            f"TD{number} is not an open operator step — already closed, or never numbered "
            "(run: operator_steps.py number)"
        )
    return number, matches[0]


def cmd_add(args: argparse.Namespace) -> None:
    project = _project()
    body: dict[str, object] = {
        "content": f"TD{_claim(_next_number(project))}: {args.content}",
        "project_id": project["id"],
        "priority": args.priority,
    }
    if args.description:
        body["description"] = _protect(args.description)
    if args.due:
        body["due_string"] = args.due
    task = _request("POST", "/tasks", body=body)
    print(f"added {task['content']}")


def cmd_list(_: argparse.Namespace) -> None:
    rows = _open_tasks(_project()["id"])
    if not rows:
        print("no open operator steps")
        return
    numbered = sorted(
        (t for t in rows if _td_number(t["content"])), key=lambda t: _td_number(t["content"])
    )
    unnumbered = [t for t in rows if not _td_number(t["content"])]
    for task in numbered:
        due = (task.get("due") or {}).get("date", "")
        ref = f"TD{_td_number(task['content'])}"
        print(f"{ref:<6}{_strip_prefix(task['content'])}" + (f"  (due {due})" if due else ""))
    for task in unnumbered:
        print(f"{'--':<6}{task['content']}")
    if unnumbered:
        noun = "task lacks" if len(unnumbered) == 1 else "tasks lack"
        print(f"{len(unnumbered)} {noun} a TD number — run: operator_steps.py number")


def cmd_number(_: argparse.Namespace) -> None:
    project = _project()
    rows = _open_tasks(project["id"])
    unnumbered = sorted(
        (t for t in rows if not _td_number(t["content"])), key=lambda t: t.get("created_at", "")
    )
    if not unnumbered:
        print(f"all {len(rows)} open steps carry a TD number")
        return
    first = _next_number(project)
    for task in unnumbered:
        content = f"TD{_claim(first)}: {task['content']}"
        _request("POST", f"/tasks/{task['id']}", body={"content": content})
        print(content)


def cmd_done(args: argparse.Namespace) -> None:
    number, task = _open_step(args.ref)
    _claim(number, closed=True)
    _request("POST", f"/tasks/{task['id']}/close")
    print(f"done TD{number}: {_strip_prefix(task['content'])}")


def cmd_cancel(args: argparse.Namespace) -> None:
    """Close a step that is no longer needed, its reason on record first."""
    reason = args.reason.strip()
    if not reason:
        sys.exit("cancel needs a --reason: why the step is no longer needed")
    number, task = _open_step(args.ref)
    if (task.get("due") or {}).get("is_recurring"):
        sys.exit(
            f"TD{number} repeats, and closing it only moves it to its next date — "
            "remove its due date in Todoist, then cancel it"
        )
    _claim(number, closed=True)
    comment = {"task_id": task["id"], "content": f"{_CANCELLED}: {_protect(reason)}"}
    _request("POST", "/comments", body=comment)
    _request("POST", f"/tasks/{task['id']}/close")
    print(f"cancelled TD{number}: {_strip_prefix(task['content'])} — {reason}")


def cmd_edit(args: argparse.Namespace) -> None:
    """Replace a step's text, printing the text it replaces before anything is written."""
    given = {"content": args.content, "description": args.description}
    given = {field: text for field, text in given.items() if text is not None}
    if not given:
        sys.exit("edit needs --content, --description or both")
    for field, text in given.items():
        if not text.strip():
            sys.exit(f"edit refuses an empty --{field}: it would erase the step's text")
    number, task = _open_step(args.ref)
    body = {}
    if "content" in given:
        title = given["content"].strip()
        if _td_number(title) == number:
            title = _strip_prefix(title)
        if not title:
            sys.exit(f"edit refuses a --content that is only TD{number}'s own number")
        body["content"] = f"TD{number}: {title}"
    if "description" in given:
        body["description"] = _protect(given["description"])
    for field in body:
        print(f"TD{number} {field} was:\n{task.get(field) or '(empty)'}\n", flush=True)
    _request("POST", f"/tasks/{task['id']}", body=body)
    print(f"edited TD{number}: {_strip_prefix(body.get('content', task['content']))}")


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="push an operator step to Nathan's Todoist")
    add.add_argument("content")
    add.add_argument("--description", default="")
    add.add_argument("--due", default=None)
    add.add_argument("--priority", type=int, default=3, choices=(1, 2, 3, 4))
    add.set_defaults(func=cmd_add)

    lst = sub.add_parser("list", help="list open operator steps by TD number")
    lst.set_defaults(func=cmd_list)

    number = sub.add_parser("number", help="give every unnumbered open step a TD number")
    number.set_defaults(func=cmd_number)

    done = sub.add_parser("done", help="mark an operator step complete (verified), by TD number")
    done.add_argument("ref", help="the step's reference, e.g. TD12")
    done.set_defaults(func=cmd_done)

    cancel = sub.add_parser(
        "cancel", help="close a step that is no longer needed, with the reason on record"
    )
    cancel.add_argument("ref", help="the step's reference, e.g. TD12")
    cancel.add_argument("--reason", required=True, help="why the step is no longer needed")
    cancel.set_defaults(func=cmd_cancel)

    edit = sub.add_parser("edit", help="replace an open step's title, description or both")
    edit.add_argument("ref", help="the step's reference, e.g. TD12")
    edit.add_argument("--content", default=None, help="the step's title; it keeps its number")
    edit.add_argument("--description", default=None)
    edit.set_defaults(func=cmd_edit)

    return parser.parse_args(argv)


def main() -> None:
    args = _parse_args(sys.argv[1:])
    args.func(args)


if __name__ == "__main__":
    main()
