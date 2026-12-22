# ABOUTME: Tests for scripts/operator_steps.py — TD reference numbers on Todoist operator steps.
# ABOUTME: Covers allocation, the local number file, each verb, TD ref parsing, literal Markdown.

from __future__ import annotations

import fcntl
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest
from markdown_it import MarkdownIt

_PROJECT = {
    "id": "proj-1",
    "name": "Operator Steps",
    "created_at": "2026-08-19T12:27:47.105056Z",
}


def _load_module():
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "operator_steps.py"
    spec = importlib.util.spec_from_file_location("oversteward_operator_steps", script_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ops():
    return _load_module()


@pytest.fixture(autouse=True)
def numbers(ops, tmp_path, monkeypatch) -> Path:
    """The local number file, in a temp directory: no test may touch the real one."""
    path = tmp_path / "state" / "operator-step-numbers"
    monkeypatch.setattr(ops, "_NUMBERS_PATH", path)
    return path


class FakeTodoist:
    """Records every request; serves projects, open tasks and completed windows."""

    def __init__(self, open_tasks, completed_by_window=None):
        self.open_tasks = open_tasks
        self.completed_by_window = completed_by_window or {}
        self.calls: list[tuple] = []
        self.fail_on: str | None = None

    @property
    def writes(self) -> list[tuple]:
        return [(path, body) for method, path, body, _ in self.calls if method == "POST"]

    def __call__(self, method, path, body=None, query=None):
        self.calls.append((method, path, body, query))
        if f"{method} {path}" == self.fail_on:
            sys.exit(f"Todoist {method} {path} failed: HTTP 503")
        if method == "GET" and path == "/projects":
            return {"results": [_PROJECT]}
        if method == "GET" and path == "/tasks":
            return {"results": list(self.open_tasks)}
        if method == "GET" and path == "/tasks/completed/by_completion_date":
            return {"items": self.completed_by_window.get(query["since"], [])}
        if method == "POST" and path == "/tasks":
            task = {"id": f"new-{len(self.calls)}", **body}
            self.open_tasks.append(task)
            return task
        if method == "POST" and path == "/comments":
            return {"id": "note-1", **body}
        if method == "POST" and path.startswith("/tasks/") and path.endswith("/close"):
            closed = path.removeprefix("/tasks/").removesuffix("/close")
            self.open_tasks[:] = [t for t in self.open_tasks if t["id"] != closed]
            return {}
        if method == "POST" and path.startswith("/tasks/"):
            task_id = path.removeprefix("/tasks/")
            for task in self.open_tasks:
                if task["id"] == task_id:
                    task.update(body)
                    return task
        raise AssertionError(f"unexpected request {method} {path}")


def _task(task_id, content, created_at="2026-09-01T00:00:00Z", due=None):
    task = {"id": task_id, "content": content, "created_at": created_at}
    if due:
        task["due"] = {"date": due}
    return task


@pytest.fixture
def fake(ops, monkeypatch):
    def install(open_tasks, completed_by_window=None):
        api = FakeTodoist(open_tasks, completed_by_window)
        monkeypatch.setattr(ops, "_request", api)
        return api

    return install


# --- TD reference parsing -------------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("TD12: Paste the block", 12),
        ("td7: lower case still counts", 7),
        ("TD3 no colon", 3),
        ("Paste TD12 into settings", None),
        ("TDX: not a number", None),
        ("", None),
    ],
)
def test_td_number_reads_only_a_leading_prefix(ops, content, expected):
    assert ops._td_number(content) == expected


@pytest.mark.parametrize("ref", ["TD12", "td12", "TD 12", "12"])
def test_parse_ref_accepts_the_forms_nathan_types(ops, ref):
    assert ops._parse_ref(ref) == 12


@pytest.mark.parametrize("ref", ["TD", "TDabc", "6hJ85VQqc6rCWmhX", "TD0", ""])
def test_parse_ref_rejects_ids_and_junk(ops, ref):
    with pytest.raises(SystemExit):
        ops._parse_ref(ref)


# --- allocation -----------------------------------------------------------------------


def test_next_number_starts_at_one_on_an_empty_project(ops, fake):
    fake([])
    assert ops._next_number() == 1


def test_next_number_is_one_past_the_highest_open_number(ops, fake):
    fake([_task("a", "TD4: x"), _task("b", "TD9: y"), _task("c", "unnumbered")])
    assert ops._next_number() == 10


def test_next_number_counts_completed_tasks_so_a_retired_number_is_never_reused(
    ops, fake, monkeypatch
):
    monkeypatch.setattr(ops, "_now_iso", lambda: "2026-09-13T00:00:00Z")
    fake(
        [_task("a", "TD4: open")],
        completed_by_window={"2026-08-19T12:27:47Z": [{"content": "TD11: closed last week"}]},
    )
    assert ops._next_number() == 12


def test_completed_history_is_paged_in_90_day_windows_from_project_creation(ops, fake, monkeypatch):
    monkeypatch.setattr(ops, "_now_iso", lambda: "2027-03-01T00:00:00Z")
    api = fake([], completed_by_window={"2026-11-17T12:27:47Z": [{"content": "TD40: old"}]})
    assert ops._next_number() == 41
    windows = [
        (q["since"], q["until"])
        for _, path, _, q in api.calls
        if path == "/tasks/completed/by_completion_date"
    ]
    assert windows == [
        ("2026-08-19T12:27:47Z", "2026-11-17T12:27:47Z"),
        ("2026-11-17T12:27:47Z", "2027-02-15T12:27:47Z"),
        ("2027-02-15T12:27:47Z", "2027-03-01T00:00:00Z"),
    ]
    assert all(q["project_id"] == "proj-1" for _, path, _, q in api.calls if "completed" in path)


# --- verbs ----------------------------------------------------------------------------


def test_add_prefixes_content_with_the_next_number(ops, fake, capsys):
    api = fake([_task("a", "TD22: last")])
    ops.cmd_add(ops._parse_args(["add", "Mint the token", "--description", "how"]))
    created = [b for m, p, b, _ in api.calls if (m, p) == ("POST", "/tasks")]
    assert created == [
        {
            "content": "TD23: Mint the token",
            "project_id": "proj-1",
            "priority": 3,
            "description": "how",
        }
    ]
    assert capsys.readouterr().out == "added TD23: Mint the token\n"


def test_list_shows_td_refs_and_flags_unnumbered_tasks(ops, fake, capsys):
    fake(
        [
            _task("a", "TD5: five", due="2026-09-15"),
            _task("b", "no number yet"),
            _task("c", "TD2: two"),
        ]
    )
    ops.cmd_list(ops._parse_args(["list"]))
    assert capsys.readouterr().out == (
        "TD2   two\n"
        "TD5   five  (due 2026-09-15)\n"
        "--    no number yet\n"
        "1 task lacks a TD number — run: operator_steps.py number\n"
    )


def test_done_resolves_a_td_ref_to_the_open_task_and_closes_it(ops, fake, capsys):
    api = fake([_task("a", "TD5: five"), _task("b", "TD6: six")])
    ops.cmd_done(ops._parse_args(["done", "td6"]))
    assert ("POST", "/tasks/b/close", None, None) in api.calls
    assert capsys.readouterr().out == "done TD6: six\n"


def test_done_refuses_an_unknown_or_already_closed_ref(ops, fake):
    api = fake([_task("a", "TD5: five")])
    with pytest.raises(SystemExit, match="TD9"):
        ops.cmd_done(ops._parse_args(["done", "TD9"]))
    assert not any(p.endswith("/close") for _, p, _, _ in api.calls)


def test_number_assigns_refs_to_unnumbered_tasks_in_creation_order(ops, fake, capsys, monkeypatch):
    monkeypatch.setattr(ops, "_now_iso", lambda: "2026-09-13T00:00:00Z")
    api = fake(
        [
            _task("late", "added later", created_at="2026-09-10T00:00:00Z"),
            _task("num", "TD3: already numbered"),
            _task("early", "added first", created_at="2026-08-20T00:00:00Z"),
        ],
        completed_by_window={"2026-08-19T12:27:47Z": [{"content": "TD7: closed"}]},
    )
    ops.cmd_number(ops._parse_args(["number"]))
    updates = [(p, b) for m, p, b, _ in api.calls if m == "POST" and not p.endswith("/close")]
    assert updates == [
        ("/tasks/early", {"content": "TD8: added first"}),
        ("/tasks/late", {"content": "TD9: added later"}),
    ]
    assert capsys.readouterr().out == "TD8: added first\nTD9: added later\n"


def test_number_is_idempotent_when_everything_is_numbered(ops, fake, capsys):
    api = fake([_task("a", "TD1: one")])
    ops.cmd_number(ops._parse_args(["number"]))
    assert not any(m == "POST" for m, _, _, _ in api.calls)
    assert capsys.readouterr().out == "all 1 open steps carry a TD number\n"


def test_completed_history_follows_the_cursor_within_a_window(ops, fake, monkeypatch):
    monkeypatch.setattr(ops, "_now_iso", lambda: "2026-09-13T00:00:00Z")
    api = fake([])
    pages = {
        None: {"items": [{"content": "TD3: first page"}], "next_cursor": "c2"},
        "c2": {"items": [{"content": "TD50: second page"}], "next_cursor": None},
    }
    api_call = api.__call__

    def with_cursor(method, path, body=None, query=None):
        if path == "/tasks/completed/by_completion_date":
            api.calls.append((method, path, body, query))
            return pages[query.get("cursor")]
        return api_call(method, path, body, query)

    monkeypatch.setattr(ops, "_request", with_cursor)
    assert ops._next_number() == 51
    cursors = [q.get("cursor") for _, p, _, q in api.calls if "completed" in p]
    assert cursors == [None, "c2"]


def test_done_refuses_when_two_open_steps_carry_the_same_number(ops, fake):
    api = fake([_task("real", "TD51: mint the token"), _task("dup", "TD51: paste the block")])
    with pytest.raises(SystemExit, match="TD51"):
        ops.cmd_done(ops._parse_args(["done", "TD51"]))
    assert not any(p.endswith("/close") for _, p, _, _ in api.calls)


def test_open_tasks_and_projects_follow_the_cursor_past_the_first_page(ops, monkeypatch):
    calls = []
    pages = {
        ("/projects", None): {"results": [{"id": "x", "name": "Inbox"}], "next_cursor": "p2"},
        ("/projects", "p2"): {"results": [_PROJECT], "next_cursor": None},
        ("/tasks", None): {"results": [_task("a", "TD1: one")], "next_cursor": "t2"},
        ("/tasks", "t2"): {"results": [_task("b", "TD60: on page two")], "next_cursor": None},
        ("/tasks/completed/by_completion_date", None): {"items": []},
    }

    def paged(method, path, body=None, query=None):
        calls.append((method, path, query))
        return pages[(path, (query or {}).get("cursor"))]

    monkeypatch.setattr(ops, "_request", paged)
    monkeypatch.setattr(ops, "_now_iso", lambda: "2026-09-13T00:00:00Z")
    assert ops._next_number() == 61
    assert [q.get("cursor") for m, p, q in calls if p == "/projects"] == [None, "p2"]
    assert [q.get("cursor") for m, p, q in calls if p == "/tasks"] == [None, "t2"]
    assert all(q.get("limit") == 200 for m, p, q in calls if p in ("/projects", "/tasks"))


def test_a_freshly_created_project_allocates_from_now_without_a_created_at(ops, monkeypatch):
    calls = []

    def creating(method, path, body=None, query=None):
        calls.append((method, path, query))
        if (method, path) == ("GET", "/projects"):
            return {"results": []}
        if (method, path) == ("POST", "/projects"):
            return {"id": "new-proj", "name": "Operator Steps"}
        if (method, path) == ("GET", "/tasks"):
            return {"results": []}
        raise AssertionError(f"unexpected {method} {path}")

    monkeypatch.setattr(ops, "_request", creating)
    assert ops._next_number() == 1
    assert ("POST", "/projects", None) in calls
    assert not any("completed" in p for _, p, _ in calls)


def test_a_found_project_without_created_at_fails_loudly_rather_than_skipping_history(
    ops, monkeypatch
):
    calls = []

    def found_but_bare(method, path, body=None, query=None):
        calls.append((method, path))
        if (method, path) == ("GET", "/projects"):
            return {"results": [{"id": "proj-1", "name": "Operator Steps"}]}
        if (method, path) == ("GET", "/tasks"):
            return {"results": [_task("a", "TD2: open")]}
        raise AssertionError(f"unexpected {method} {path}")

    monkeypatch.setattr(ops, "_request", found_but_bare)
    with pytest.raises(SystemExit, match="created_at"):
        ops._next_number()
    assert ("POST", "/projects") not in calls


# --- numbers Todoist cannot see yet (OS#631) -------------------------------------------


def run(ops, *argv: str) -> None:
    args = ops._parse_args(list(argv))
    args.func(args)


@pytest.mark.parametrize("close", [["done", "TD99"], ["cancel", "TD99", "--reason", "obsolete"]])
def test_a_step_closed_but_not_yet_listed_as_completed_still_blocks_its_number(
    ops, fake, capsys, close
):
    fake([_task("a", "TD99: x"), _task("b", "TD4: y")])
    run(ops, *close)
    run(ops, "add", "next")
    assert capsys.readouterr().out.endswith("added TD100: next\n")


def test_a_step_added_here_and_closed_elsewhere_still_blocks_its_number(ops, fake, capsys):
    api = fake([])
    run(ops, "add", "one")
    api.open_tasks.clear()
    run(ops, "add", "two")
    assert capsys.readouterr().out == "added TD1: one\nadded TD2: two\n"


def test_closing_a_low_number_does_not_lower_the_next_one(ops, fake, numbers, capsys):
    numbers.parent.mkdir()
    numbers.write_text("50\n")
    fake([_task("a", "TD3: x")])
    run(ops, "done", "TD3")
    run(ops, "add", "next")
    assert capsys.readouterr().out.endswith("added TD51: next\n")


def test_a_higher_number_in_todoist_wins_over_the_file(ops, fake, numbers, capsys):
    numbers.parent.mkdir()
    numbers.write_text("5\n")
    fake([_task("a", "TD80: x")])
    run(ops, "add", "next")
    assert capsys.readouterr().out == "added TD81: next\n"


def test_number_claims_each_number_it_gives(ops, fake, numbers, capsys):
    numbers.parent.mkdir()
    numbers.write_text("9\n")
    fake([_task("a", "one"), _task("b", "two")])
    run(ops, "number")
    assert capsys.readouterr().out == "TD10: one\nTD11: two\n"
    assert numbers.read_text().split() == ["9", "10", "11"]


def test_a_number_is_claimed_even_when_the_step_could_not_be_created(ops, fake, numbers):
    api = fake([_task("a", "TD4: x")])
    api.fail_on = "POST /tasks"
    with pytest.raises(SystemExit, match="503"):
        run(ops, "add", "next")
    assert numbers.read_text() == "5\n"


_CLAIM = """
import importlib.util, pathlib, sys
spec = importlib.util.spec_from_file_location("ops", sys.argv[1])
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)
ops._NUMBERS_PATH = pathlib.Path(sys.argv[2])
print("claiming", flush=True)
print(ops._claim(1))
"""


def test_a_second_session_waits_for_the_first_to_take_its_number(ops, numbers):
    numbers.parent.mkdir()
    with numbers.open("a", encoding="utf-8") as first:
        fcntl.flock(first, fcntl.LOCK_EX)
        argv = [sys.executable, "-c", _CLAIM, ops.__file__, str(numbers)]
        second = subprocess.Popen(argv, stdout=subprocess.PIPE, text=True)
        assert second.stdout.readline() == "claiming\n"
        with pytest.raises(subprocess.TimeoutExpired):
            second.wait(timeout=0.5)
        first.write("41\n")
    assert second.communicate(timeout=60)[0] == "42\n"
    assert numbers.read_text() == "41\n42\n"


def test_a_number_file_that_cannot_be_read_stops_the_add(ops, fake, numbers):
    numbers.parent.mkdir()
    numbers.write_text("12\nnot a number\n")
    api = fake([])
    with pytest.raises(SystemExit, match="cannot keep TD numbers in .*operator-step-numbers"):
        run(ops, "add", "next")
    assert api.writes == []


@pytest.mark.parametrize("verb", [["done", "TD5"], ["cancel", "TD5", "--reason", "obsolete"]])
def test_a_step_is_not_closed_until_its_number_is_on_file(ops, fake, numbers, verb):
    numbers.mkdir(parents=True)  # a directory where the file belongs: it cannot be opened
    api = fake([_task("a", "TD5: five")])
    with pytest.raises(SystemExit, match="cannot keep TD numbers"):
        run(ops, *verb)
    assert api.writes == []


# --- cancel (OS#381) --------------------------------------------------------------------


def test_cancel_records_the_reason_before_it_closes_the_step(ops, fake, capsys):
    api = fake([_task("a", "TD5: five"), _task("b", "TD6: six")])
    run(ops, "cancel", "TD6", "--reason", " superseded by TD5, see *.py ")
    assert api.writes == [
        ("/comments", {"task_id": "b", "content": "CANCELLED: superseded by TD5, see `*.py`"}),
        ("/tasks/b/close", None),
    ]
    assert capsys.readouterr().out == "cancelled TD6: six — superseded by TD5, see *.py\n"
    run(ops, "list")
    assert capsys.readouterr().out == "TD5   five\n"


def test_done_leaves_no_comment_so_it_never_reads_as_a_cancel(ops, fake):
    api = fake([_task("a", "TD5: five")])
    run(ops, "done", "TD5")
    assert api.writes == [("/tasks/a/close", None)]


def test_cancel_leaves_the_step_open_when_its_reason_cannot_be_recorded(ops, fake):
    api = fake([_task("a", "TD5: five")])
    api.fail_on = "POST /comments"
    with pytest.raises(SystemExit, match="503"):
        run(ops, "cancel", "TD5", "--reason", "obsolete")
    assert [path for path, _ in api.writes] == ["/comments"]


def test_cancel_refuses_a_blank_reason(ops, fake):
    api = fake([_task("a", "TD5: five")])
    with pytest.raises(SystemExit, match="--reason"):
        run(ops, "cancel", "TD5", "--reason", "  ")
    assert api.writes == []


def test_cancel_refuses_a_repeating_step_that_closing_would_not_remove(ops, fake):
    task = _task("a", "TD5: five", due="2026-09-15")
    task["due"]["is_recurring"] = True
    api = fake([task])
    with pytest.raises(SystemExit, match="TD5 repeats"):
        run(ops, "cancel", "TD5", "--reason", "obsolete")
    assert api.writes == []


@pytest.mark.parametrize(
    "verb", [["cancel", "TD9", "--reason", "x"], ["edit", "TD9", "--content", "x"]]
)
def test_cancel_and_edit_refuse_a_reference_to_no_one_step(ops, fake, verb):
    api = fake([_task("a", "TD5: five")])
    with pytest.raises(SystemExit, match="TD9 is not an open operator step"):
        run(ops, *verb)
    api.open_tasks += [_task("b", "TD9: one"), _task("c", "TD9: two")]
    with pytest.raises(SystemExit, match="TD9 names 2 open steps"):
        run(ops, *verb)
    assert api.writes == []


# --- edit (OS#561) ----------------------------------------------------------------------


def _described(task_id: str, content: str, description: str) -> dict:
    return {**_task(task_id, content), "description": description}


def test_edit_changes_only_the_field_it_is_given(ops, fake, capsys):
    api = fake([_described("a", "TD5: five", "old text")])
    run(ops, "edit", "TD5", "--description", "new text")
    assert api.writes == [("/tasks/a", {"description": "new text"})]
    run(ops, "edit", "TD5", "--content", "a better title")
    assert api.writes[1:] == [("/tasks/a", {"content": "TD5: a better title"})]
    assert capsys.readouterr().out.endswith("edited TD5: a better title\n")


@pytest.mark.parametrize(
    ("title", "stored"),
    [("TD5: six", "TD5: six"), ("six", "TD5: six"), ("TD6 follow-up", "TD5: TD6 follow-up")],
)
def test_an_edited_title_keeps_the_steps_own_number(ops, fake, title, stored):
    api = fake([_task("a", "TD5: five")])
    run(ops, "edit", "TD5", "--content", title)
    assert api.writes == [("/tasks/a", {"content": stored})]


def test_edit_prints_the_text_it_replaces_before_it_writes(ops, fake, capsys):
    api = fake([_described("a", "TD5: five", "line one\nline *two*")])
    api.fail_on = "POST /tasks/a"
    with pytest.raises(SystemExit, match="503"):
        run(ops, "edit", "TD5", "--description", "new text")
    assert capsys.readouterr().out == "TD5 description was:\nline one\nline *two*\n\n"
    assert api.open_tasks[0]["description"] == "line one\nline *two*"


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--description", ""],
        ["--content", " "],
        ["--content", "TD5:"],
        ["--content", "td5"],
        ["--content", "x", "--description", "\n"],
    ],
)
def test_edit_refuses_to_blank_a_field(ops, fake, argv):
    api = fake([_described("a", "TD5: five", "old text")])
    with pytest.raises(SystemExit, match="edit (needs|refuses)"):
        run(ops, "edit", "TD5", *argv)
    assert api.writes == []


# --- literal text in a description (OS#561) ---------------------------------------------


def _shown(markdown: str) -> str:
    """The text a CommonMark renderer shows for ``markdown``, one line per source line."""
    lines = []
    for token in MarkdownIt("commonmark").parse(markdown):
        if token.type in ("fence", "code_block"):
            lines.append(token.content.rstrip("\n"))
        elif token.type == "inline":
            lines.append(
                "".join("\n" if c.type == "softbreak" else c.content for c in token.children)
            )
    return "\n".join(lines)


@pytest.mark.parametrize(
    "text",
    [
        "Bash(tool enrich-profile:*)\nBash(tool apply-profile:*)",
        "allow Read(/srv/**) and Write(/srv/**)",
        "edit __init__.py and _private_name_, then stop.",
        "a ` tick beside a*b*c",
        "``` before prose, then *.py",
        "https://example.com/*, and https://example.com/a*b*",
        "say \\`*.py\\` twice",
    ],
)
def test_text_markdown_would_eat_is_shown_byte_for_byte(ops, fake, text):
    assert _shown(text) != text
    api = fake([_task("a", "TD5: five")])
    run(ops, "add", "x", "--description", text)
    run(ops, "edit", "TD5", "--description", text)
    stored = [body["description"] for _, body in api.writes]
    assert [_shown(description) for description in stored] == [text, text]


@pytest.mark.parametrize(
    "text",
    [
        "Open https://example.com/a_b/c_d and click Save.",
        "See [the a_b page](https://example.com/a_b).",
        "Paste `enrich-profile:*)`, then `a b_c`.",
        "```\ncp *.py _x_\n```\ndone",
        "~~~sh\ncp *.py _x_\n~~~",
        "Run:\n\n    cp *.py _x_\n    ls `x`",
        "Run:\n\n    cp a\n    cp *.py",
        "# Run\n    cp *.py",
        "1. Run this:\n\n       cp *.py /srv",
        "- Run:\n\n      rm build_dir/*.o",
        "- one\n  - two\n\n        cp *.py",
        "-\n      cp *.py",
        "1. ```bash\n   railway up\n   ```",
        "```bash title=run.sh\ncp *.py\n```\nSee [the page](https://example.com).",
        "> ```\n> cp *.py\n> ```",
        ">     cp *.py",
        "````\n```\na_b\n````",
        "```\n```sh\na_b\n```",
        "```\n    ```\na_b\n```",
        "```\na_b",
        "* first\n* second\n\n1. third",
        "plain text, no marks",
    ],
)
def test_links_lists_and_code_already_marked_are_stored_as_given(ops, text):
    assert ops._protect(text) == text


@pytest.mark.parametrize(
    ("text", "stored"),
    [
        ("Set API_KEY, then stop.", "Set `API_KEY`, then stop."),
        ("*/5 * * * * run", "`*/5` `*` `*` `*` `*` run"),
        ("- item\n\n    more *.py", "- item\n\n    more `*.py`"),
        ("text\n    cp *.py", "text\n    cp `*.py`"),
        ("- item\n\nout\n\n    a_b\n\nb*", "- item\n\nout\n\n    a_b\n\n`b*`"),
        ("- item\n# head\n\n    a_b\nb*", "- item\n# head\n\n    a_b\n`b*`"),
        ("> quote\n    a_b", "> quote\n    `a_b`"),
        ("text\n>     a_b\n> b*", "text\n>     a_b\n> `b*`"),
        ("x\n\n    ```\n\ny a_b", "x\n\n    ```\n\ny `a_b`"),
        ("* *.py", "* `*.py`"),
        ("* * * * * run", "`*` `*` `*` `*` `*` run"),
        ("> ```\n> a_b\n> ```\n> b*", "> ```\n> a_b\n> ```\n> `b*`"),
        ("text\n    ```\na_b", "text\n    ```` ``` ````\n`a_b`"),
        ("- 1\n  - 2\n\n  x\n\n     a_b", "- 1\n  - 2\n\n  x\n\n     `a_b`"),
        ("```\na*\n```\nb*", "```\na*\n```\n`b*`"),
        ("`a`_b", "`` `a`_b ``"),
    ],
)
def test_only_the_words_that_need_it_are_put_in_code(ops, text, stored):
    assert ops._protect(text) == stored
    assert ops._protect(stored) == stored
