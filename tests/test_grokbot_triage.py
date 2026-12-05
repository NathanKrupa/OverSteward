# ABOUTME: Tests for the grokbot sweep — handled vs awaiting, every page read, exit codes, record's checks.
# ABOUTME: GitHub is an injected fake gh runner; every title and comment here is invented, never real.

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
import yaml

from oversteward.board.client import GhError, NotFoundError
from oversteward.grokbot.source import GithubGrokbot
from oversteward.grokbot.triage import verdict_comment, verdict_of

REPO_ROOT = Path(__file__).resolve().parents[1]
MM = "NathanKrupa/marketing-manager"
REGISTRY = {
    "contexts": [
        {"id": "oversteward", "repo": "https://github.com/NathanKrupa/OverSteward.git"},
        {
            "id": "marketing-manager",
            "repo": f"https://github.com/{MM}.git",
            "grokbot": {"label": "grokbot"},
        },
    ]
}
ANSWERED = verdict_comment("answered", "https://example.invalid/reply")
FIXED = verdict_comment("fixed", "marketing-manager#5")
SECRET = "INVENTED-PRIVATE-BODY-TEXT"


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "grokbot_triage_script", REPO_ROOT / "scripts/grokbot_triage.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = _load_script()


def node(number: int, title: str, *comments: str) -> dict:
    """An issue node as the sweep's GraphQL query returns it, plus a body it must never print."""
    return {
        "number": number,
        "title": title,
        "body": SECRET,
        "comments": {"nodes": [{"body": body} for body in comments[-1:]]},
    }


def _fields(args: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for flag, value in zip(args, args[1:]):
        if flag in ("-f", "-F"):
            key, _, val = value.partition("=")
            out[key] = val
    return out


class FakeGh:
    """A ``gh`` runner: GraphQL issue pages of 100, REST reads by path, and recorded writes."""

    def __init__(
        self,
        nodes: list[dict] = (),
        *,
        missing: set[str] = frozenset(),
        issues: dict[str, dict] | None = None,
        total: int | None = None,
        fail: set[str] = frozenset(),
        fail_writes: set[str] = frozenset(),
    ) -> None:
        self.nodes = list(nodes)
        self.missing = set(missing)
        self.issues = issues or {}
        self.total = total
        self.fail = set(fail)
        self.fail_writes = set(fail_writes)
        self.graphql_calls = 0
        self.writes: list[list[str]] = []

    def __call__(self, args: list[str]):
        if args[:2] == ["api", "graphql"]:
            return self._page(args)
        if args[1] == "-X":
            return self._write(args)
        path = args[1]
        if path in self.fail:
            raise GhError(f"gh api {path} failed (exit 1): HTTP 502")
        if path in self.missing:
            raise NotFoundError(f"gh api {path} failed (exit 1): HTTP 404")
        if "/issues/" in path:
            if path not in self.issues:
                raise NotFoundError(f"gh api {path} failed (exit 1): HTTP 404")
            return self.issues[path]
        return {"ok": True}

    def _page(self, args: list[str]) -> dict:
        if "graphql" in self.fail:
            raise GhError("gh api graphql failed (exit 1): HTTP 502")
        self.graphql_calls += 1
        fields = _fields(args)
        assert fields["labels[]"] == "grokbot"
        start = int(fields.get("cursor") or 0)
        page = self.nodes[start : start + 100]
        more = start + 100 < len(self.nodes)
        total = len(self.nodes) if self.total is None else self.total
        issues = {
            "totalCount": total,
            "pageInfo": {"hasNextPage": more, "endCursor": str(start + 100)},
            "nodes": page,
        }
        return {"data": {"repository": {"issues": issues}}}

    def _write(self, args: list[str]):
        path = args[3]
        if path in self.fail_writes:
            raise GhError(f"gh api {path} failed (exit 1): HTTP 502")
        self.writes.append(args)
        return {}


def issue(number: int, *, state: str = "open", labels=("grokbot",), pull: bool = False) -> dict:
    payload = {"number": number, "state": state, "labels": [{"name": n} for n in labels]}
    if pull:
        payload["pull_request"] = {}
    return payload


def run(argv: list[str], gh: FakeGh, registry: dict = REGISTRY) -> int:
    return script.main(argv, registry_loader=lambda: registry, source=GithubGrokbot(run=gh))


# --- the sweep: handled has one meaning ------------------------------------------


@pytest.mark.parametrize(
    "comments",
    [
        pytest.param((), id="no-comment-at-all"),
        pytest.param(("Verdict: fixed. Thanks for the quick turnaround!",), id="grokbot-prose"),
        pytest.param(("answered",), id="grokbot-bare-word"),
        pytest.param((f"> {ANSWERED}",), id="grokbot-quoting-a-verdict"),
        pytest.param((f"See below.\n{ANSWERED}",), id="marker-not-at-start"),
        pytest.param((ANSWERED, "Grokbot follow-up: one more question."), id="reply-after-answer"),
        pytest.param((FIXED,), id="final-verdict-but-still-open"),
    ],
)
def test_an_issue_without_a_standing_answer_awaits_and_is_never_handled(comments, capsys):
    gh = FakeGh([node(7, "Invented outreach question", *comments)])
    assert run(["sweep"], gh) == 0
    out = capsys.readouterr().out
    assert "1 grokbot issue open in NathanKrupa/marketing-manager, 1 awaiting a verdict" in out
    assert "Awaiting a verdict (1):\n  #7 — Invented outreach question" in out
    assert "Answered, open" not in out


def test_only_an_answered_verdict_as_the_newest_comment_is_handled(capsys):
    gh = FakeGh(
        [
            node(1, "Invented handled ask", "Grokbot opening note", ANSWERED),
            node(2, "Invented fresh ask"),
        ]
    )
    assert run(["sweep"], gh) == 0
    out = capsys.readouterr().out
    assert "2 grokbot issues open in NathanKrupa/marketing-manager, 1 awaiting a verdict" in out
    awaiting, answered = out.split("Answered, open for a reply (1):\n")
    assert "#2 — Invented fresh ask" in awaiting and "#1" not in awaiting
    assert answered == "  #1 — Invented handled ask\n"


def test_every_page_is_read(capsys):
    nodes = [node(n, f"Invented ask {n}", ANSWERED) for n in range(1, 231)]
    nodes[-1] = node(230, "Invented ask on the last page")
    gh = FakeGh(nodes)
    assert run(["sweep"], gh) == 0
    out = capsys.readouterr().out
    assert gh.graphql_calls == 3
    assert "230 grokbot issues open in NathanKrupa/marketing-manager, 1 awaiting a verdict" in out
    assert "  #230 — Invented ask on the last page" in out


def test_a_read_short_of_githubs_count_could_not_read(capsys):
    gh = FakeGh([node(1, "Invented ask")], total=2)
    assert run(["sweep"], gh) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "could not read" in captured.err and "Traceback" not in captured.err


def test_zero_open_is_a_measured_answer(capsys):
    assert run(["sweep"], FakeGh([])) == 0
    out = capsys.readouterr().out
    assert out == "grokbot sweep — 0 grokbot issues open in NathanKrupa/marketing-manager, " \
        "0 awaiting a verdict\n"


def test_a_github_failure_could_not_read(capsys):
    assert run(["sweep"], FakeGh([node(1, "Invented ask")], fail={"graphql"})) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "could not read" in captured.err


def test_neither_a_body_nor_a_comment_is_ever_printed(capsys):
    gh = FakeGh([node(1, "Invented ask", f"{SECRET} in a comment")])
    assert run(["sweep"], gh) == 0
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err


@pytest.mark.parametrize(
    ("registry", "missing"),
    [
        pytest.param({"contexts": [{"id": "x", "repo": f"https://github.com/{MM}.git"}]}, set(),
                     id="no-grokbot-block"),
        pytest.param({"contexts": REGISTRY["contexts"] * 2}, set(), id="two-blocks"),
        pytest.param(
            {"contexts": [{"id": "x", "repo": f"https://github.com/{MM}.git", "grokbot": {}}]},
            set(), id="block-without-label",
        ),
        pytest.param(REGISTRY, {f"repos/{MM}"}, id="repo-does-not-exist"),
        pytest.param(REGISTRY, {f"repos/{MM}/labels/grokbot"}, id="label-does-not-exist"),
    ],
)
def test_nothing_configured_exits_2(registry, missing, capsys):
    gh = FakeGh([node(1, "Invented ask")], missing=missing)
    assert run(["sweep"], gh, registry) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "not configured" in captured.err
    assert gh.graphql_calls == 0


def test_the_live_registry_configures_marketing_manager():
    registry = yaml.safe_load((REPO_ROOT / "registry.yaml").read_text(encoding="utf-8"))
    from oversteward.grokbot.triage import config_from_registry

    config = config_from_registry(registry)
    assert (config.repo.full_name, config.label) == (MM, "grokbot")


# --- record ----------------------------------------------------------------------


def _target(number: int = 7, **kwargs) -> dict[str, dict]:
    return {f"repos/{MM}/issues/{number}": issue(number, **kwargs)}


def test_a_verdict_comment_round_trips_through_the_marker():
    for verdict in ("fixed", "moved", "answered"):
        assert verdict_of(verdict_comment(verdict, "ref")) == verdict


def test_record_fixed_posts_the_verdict_then_closes(capsys):
    gh = FakeGh(issues=_target())
    assert run(["record", "7", "fixed", "--ref", "marketing-manager#9"], gh) == 0
    comment, close = gh.writes
    assert comment[:4] == ["api", "-X", "POST", f"repos/{MM}/issues/7/comments"]
    assert verdict_of(comment[5].removeprefix("body=")) == "fixed"
    assert close[:4] == ["api", "-X", "PATCH", f"repos/{MM}/issues/7"]
    assert "state=closed" in close
    assert capsys.readouterr().out.endswith("fixed → marketing-manager#9, closed\n")


def test_record_answered_posts_and_leaves_open_and_the_sweep_then_counts_it_handled(capsys):
    gh = FakeGh(issues=_target())
    assert run(["record", "7", "answered", "--ref", "https://example.invalid/a"], gh) == 0
    assert [write[2] for write in gh.writes] == ["POST"]
    posted = gh.writes[0][5].removeprefix("body=")
    assert capsys.readouterr().out.endswith("answered → https://example.invalid/a, left open\n")
    assert run(["sweep"], FakeGh([node(7, "Invented ask", posted)])) == 0
    assert "1 grokbot issue open in NathanKrupa/marketing-manager, 0 awaiting" in (
        capsys.readouterr().out
    )


def test_record_moved_to_an_existing_issue_by_registry_id_posts_and_closes():
    issues = {**_target(), "repos/NathanKrupa/OverSteward/issues/40": issue(40, labels=())}
    gh = FakeGh(issues=issues)
    assert run(["record", "7", "moved", "--ref", "oversteward#40"], gh) == 0
    assert [w[2] for w in gh.writes] == ["POST", "PATCH"]


@pytest.mark.parametrize(
    ("ref", "issues"),
    [
        pytest.param("oversteward#40", {}, id="ref-does-not-exist"),
        pytest.param("oversteward#40", {"repos/NathanKrupa/OverSteward/issues/40":
                                        issue(40, pull=True)}, id="ref-is-a-pull-request"),
        pytest.param("not a ref", {}, id="ref-unparseable"),
        pytest.param("nosuchrepo#40", {}, id="ref-repo-unknown"),
        pytest.param("marketing-manager#7", {}, id="ref-is-the-issue-itself"),
    ],
)
def test_a_moved_ref_that_does_not_verify_writes_nothing_and_exits_2(ref, issues, capsys):
    gh = FakeGh(issues={**_target(), **issues})
    assert run(["record", "7", "moved", "--ref", ref], gh) == 2
    assert gh.writes == []
    err = capsys.readouterr().err
    assert "nothing written" in err and "Traceback" not in err


@pytest.mark.parametrize(
    "issues",
    [
        pytest.param({}, id="no-such-issue"),
        pytest.param(_target(state="closed"), id="closed"),
        pytest.param(_target(labels=("bug",)), id="not-labelled"),
        pytest.param(_target(pull=True), id="pull-request"),
    ],
)
def test_record_on_an_issue_that_is_not_an_open_grokbot_issue_writes_nothing(issues):
    gh = FakeGh(issues=issues)
    assert run(["record", "7", "fixed", "--ref", "x#1"], gh) == 2
    assert gh.writes == []


def test_an_unreadable_moved_ref_could_not_read_and_writes_nothing():
    gh = FakeGh(issues=_target(), fail={"repos/NathanKrupa/OverSteward/issues/40"})
    assert run(["record", "7", "moved", "--ref", "oversteward#40"], gh) == 1
    assert gh.writes == []


def test_a_failed_comment_could_not_read_and_does_not_close(capsys):
    gh = FakeGh(issues=_target(), fail_writes={f"repos/{MM}/issues/7/comments"})
    assert run(["record", "7", "fixed", "--ref", "x#1"], gh) == 1
    assert gh.writes == []
    assert "was not posted" in capsys.readouterr().err


def test_a_failed_close_after_the_comment_could_not_read(capsys):
    gh = FakeGh(issues=_target(), fail_writes={f"repos/{MM}/issues/7"})
    assert run(["record", "7", "fixed", "--ref", "x#1"], gh) == 1
    assert [w[2] for w in gh.writes] == ["POST"]
    assert "close failed" in capsys.readouterr().err


# --- doctrine ----------------------------------------------------------------------


def test_claude_md_runs_the_grokbot_sweep_at_session_start():
    text = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    section = text.split("## Session start", 1)[1].split("\n## ", 1)[0]
    block = section.split("```bash", 1)[1].split("```", 1)[0]
    assert [line for line in block.splitlines() if "grokbot_triage.py" in line] == [
        ".venv/bin/python scripts/grokbot_triage.py sweep     # what Grokbot is waiting on"
    ]


def test_stepping_away_checks_the_grokbot_sweep_while_the_lanes_run():
    skill = (REPO_ROOT / ".claude/skills/stepping-away/SKILL.md").read_text(encoding="utf-8")
    phase4 = skill.split("## Phase 4", 1)[1].split("\n## ", 1)[0]
    assert "scripts/grokbot_triage.py sweep" in phase4
