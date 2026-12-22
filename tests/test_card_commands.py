# ABOUTME: The commands the agent cards, skills and references prescribe are ones an unattended agent can run.
# ABOUTME: Pins the gh view form (OS#942), gates without a checkout's env file (OS#945, OS#773) and kill-by-PID (OS#580).

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARED = REPO_ROOT / "shared"
SKILLS = REPO_ROOT / ".claude" / "skills"
DEV_CARDS = sorted((SHARED / "agents").glob("*-dev.md"))
PLAYBOOK = SHARED / "skills" / "dispatch" / "playbook.md"
AG_CARD = SHARED / "agents" / "aigranthelper-dev.md"
DOCUMENTS = [
    *sorted((SHARED / "agents").glob("*.md")),
    *sorted((SHARED / "skills").rglob("*.md")),
    *sorted((SHARED / "references").rglob("*.md")),
    *sorted((SHARED / "scripts").rglob("*.md")),
    *sorted(SKILLS.rglob("*.md")),
    REPO_ROOT / "CLAUDE.md",
    REPO_ROOT / "OVERSTEWARD.md",
]


def _id(path: Path) -> str:
    return str(path.relative_to(REPO_ROOT))


def _joined(text: str) -> str:
    """``text`` with each shell continuation on one line."""
    return re.sub(r"\\\n\s*", " ", text)


def test_there_are_documents_to_check() -> None:
    """A parametrized guard over an empty glob passes vacuously."""
    assert len(DEV_CARDS) >= 8
    assert all(path.is_file() for path in DOCUMENTS)
    assert {PLAYBOOK, AG_CARD, SKILLS / "answer" / "SKILL.md"} <= set(DOCUMENTS)


# --- gh issue view / gh pr view (OS#942) -------------------------------------

#: One view command and its words, to the end of its line, its quotes or its part of a
#: pipeline. A quoted word is a word; a closing quote around the whole command ends it.
VIEW = re.compile(
    r"""gh(?: (?:-R|--repo)[ =]\S+)? (?:issue|pr) view(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|[^\s`"';|&)]+))*"""
)
#: What makes a mention of the command a use of it: a number, a placeholder or an option.
VIEW_ARGUMENT = re.compile(r"[<$\d]|--")


def bare_views(text: str) -> list[str]:
    """Each ``gh … view`` in ``text`` that is given something to view and not ``--json``."""
    used = [m.group(0) for m in VIEW.finditer(_joined(text)) if VIEW_ARGUMENT.search(m.group(0))]
    return [command for command in used if "--json" not in command]


@pytest.mark.parametrize(
    "text",
    [
        "`gh issue view <n> --repo <owner>/<repo> --comments`. Read body",
        "gh pr view <n> --repo <owner>/<name>\n",
        'probe: "gh pr view 1853 --repo NathanKrupa/aigranthelper"',
        "gh issue view $N",
        'gh issue view "$N" --repo o/r --comments',
        "gh issue view '5' --comments",
        "gh -R o/r issue view 5",
        "(`gh issue view … --comments`)",
        "gh issue view <n> \\\n  --repo o/r\n--json body",
    ],
)
def test_the_view_forms_that_fail_are_found(text: str) -> None:
    assert len(bare_views(text)) == 1


@pytest.mark.parametrize(
    "text",
    [
        "gh issue view <n> --repo o/r \\\n  --json number,body",
        'gh -R o/r issue view "$N" --json body',
        "$(gh issue view <n> --json body --jq '.body | length')",
        "re-polling `gh pr view` by hand",
    ],
)
def test_a_view_with_json_or_a_bare_mention_is_not_found(text: str) -> None:
    assert bare_views(text) == []


@pytest.mark.parametrize("document", DOCUMENTS, ids=_id)
def test_no_document_prescribes_a_view_without_json(document: Path) -> None:
    """Without ``--json`` the installed gh exits 1 on a Projects (classic) error and shows nothing."""
    assert bare_views(document.read_text(encoding="utf-8")) == []


def test_the_playbook_reads_every_part_of_the_issue_and_a_failed_read_as_one() -> None:
    text = PLAYBOOK.read_text(encoding="utf-8")
    step = text[text.index("7. **Read issue.**") : text.index("8. **Preflight the issue.**")]
    fields = re.search(r"`gh issue view <n> --repo <owner>/<repo> --json ([\w,]+)`", step)
    assert fields and {"body", "labels", "state", "comments"} <= set(fields[1].split(","))
    assert "A non-zero exit is a failed read" in step


# --- gates run on stub settings (OS#945, OS#773) ------------------------------

#: A checkout's own env file handed to a command: named by an option, copied, linked or sourced.
CHECKOUT_ENV = re.compile(
    r"--env-file[ =]\S*\.env(?![\w.])"
    r"|(?:\b(?:cp|ln|source)\b|(?:^|[\s;&(`])\.[ \t])[^\n`]*/\.env(?![\w.])",
    re.MULTILINE,
)


@pytest.mark.parametrize(
    "text",
    [
        "with_test_env.py --env-file /home/natha/aigranthelper/.env make verify",
        "with_test_env.py --env-file <repo-primary-checkout>/.env make verify",
        "with_test_env.py \\\n    --env-file /home/x/.env pytest",
        "cp <repo-primary-checkout>/.env <worktree-path>/.env",
        "source /home/x/.env",
        ". /home/x/.env",
        "cd repo && . ./.env",
    ],
)
def test_a_command_given_a_checkouts_env_file_is_found(text: str) -> None:
    assert CHECKOUT_ENV.search(_joined(text))


@pytest.mark.parametrize(
    "text", ["with_test_env.py --env-file .env.test python -m mytool", "never load a checkout's `.env`"]
)
def test_a_test_env_file_or_a_mention_is_not_found(text: str) -> None:
    assert not CHECKOUT_ENV.search(text)


@pytest.mark.parametrize("document", [*DEV_CARDS, PLAYBOOK], ids=_id)
def test_no_card_or_playbook_command_loads_a_checkouts_env_file(document: Path) -> None:
    found = CHECKOUT_ENV.findall(_joined(document.read_text(encoding="utf-8")))
    assert not found, f"{document.name} runs a gate on a working checkout's settings: {found}"


def test_the_ag_full_gate_is_make_verify_alone() -> None:
    """``make verify`` supplies its own stub settings and names its own databases."""
    lines = [
        line.strip()
        for line in AG_CARD.read_text(encoding="utf-8").splitlines()
        if re.search(r"\bmake verify\s*$", line)
    ]
    assert lines == ["make verify"]


# --- stopping a process, writing prose (OS#580) -------------------------------

OWN_PROCESS_RULES = (
    "**Stop your own process by PID**",
    "`readlink /proc/<pid>/cwd` prints your own worktree",
    "**Write prose with the Write tool, never an unquoted heredoc**",
)


@pytest.mark.parametrize("document", [*DEV_CARDS, PLAYBOOK], ids=_id)
def test_every_dispatch_document_stops_by_pid_and_writes_prose_with_the_write_tool(
    document: Path,
) -> None:
    prose = " ".join(document.read_text(encoding="utf-8").split())
    missing = [rule for rule in OWN_PROCESS_RULES if rule not in prose]
    assert not missing, f"{document.name} lacks {missing}"


def test_the_doctrine_stops_a_process_by_pid() -> None:
    doctrine = (SHARED / "references" / "pr-workflow.md").read_text(encoding="utf-8")
    assert "**Stop your own process by PID, never by name.**" in doctrine


# --- merging and PR bodies (OS#551) ------------------------------------------

#: `gh pr merge … --auto` given something to merge or a merge method. `gh pr merge --auto`
#: on its own is how a document names the thing it forbids, and stays allowed.
AUTO_MERGE = re.compile(r"gh pr merge(?=[^`\n]*--auto)(?=[^`\n]*(?:--merge\b|[<$\d]))[^`\n]*")
#: The two flags together without the command, and the standing phrase for switching it on.
AUTO_MERGE_ADVICE = re.compile(
    r"`--auto --merge`|`--merge --auto`|enables? auto-merge|PR (?:with|→) auto-merge", re.IGNORECASE
)
PR_EDIT = re.compile(r"gh pr edit[^`\n]*(?:[<$\d]|--)")


#: A merge command with a pull request to merge, up to the end of its code span or line.
MERGE_COMMAND = re.compile(r"gh pr merge [<$\d][^`\n]*")
#: An inline code span, which hard-wrapped prose can break across lines.
CODE_SPAN = re.compile(r"(?<!`)`(?!`)([^`]+)`(?!`)")


def _spans_joined(text: str) -> str:
    """``text`` with each shell continuation and each inline code span on one line."""
    return CODE_SPAN.sub(lambda m: "`" + " ".join(m[1].split()) + "`", _joined(text))


def auto_merges(text: str) -> list[str]:
    """Each place ``text`` tells its reader to merge without waiting for the checks."""
    text = _spans_joined(text)
    return [m.group(0) for m in (*AUTO_MERGE.finditer(text), *AUTO_MERGE_ADVICE.finditer(text))]


@pytest.mark.parametrize(
    "text",
    [
        "Run `gh pr merge <PR#> --auto --merge --repo <owner>/<repo>`",
        "`gh pr merge --auto --merge` lands your PR as soon as it opens",
        "gh pr merge 12 --auto",
        "`gh pr merge <PR#>\n--auto --merge`",
        "gh pr merge --merge --auto",
        "**Merge with `gh pr merge --merge` (or `--auto --merge`)**",
        "16. **Enable auto-merge immediately, then verify.**",
        "opens PR → enables auto-merge → polls",
        "tests, opens PR with auto-merge, polls",
        "(implement → test → PR → auto-merge)",
    ],
)
def test_the_wordings_that_merge_ahead_of_the_checks_are_found(text: str) -> None:
    assert auto_merges(text)


@pytest.mark.parametrize(
    "text",
    [
        "so `gh pr merge --auto` cannot stick",
        "Never `gh pr merge --auto`: no base requires a check",
        "`gh pr merge <PR#> --merge --match-head-commit <sha>`",
        "**Auto-merge is switched off in this repo**",
    ],
)
def test_naming_what_is_forbidden_is_not_prescribing_it(text: str) -> None:
    assert not auto_merges(text)


@pytest.mark.parametrize("path", DOCUMENTS, ids=_id)
def test_no_document_merges_ahead_of_the_checks(path: Path) -> None:
    assert auto_merges(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", DOCUMENTS, ids=_id)
def test_every_merge_command_names_the_commit_it_merges(path: Path) -> None:
    commands = MERGE_COMMAND.findall(_spans_joined(path.read_text(encoding="utf-8")))
    assert [c for c in commands if "--match-head-commit" not in c] == []


def test_merge_commands_are_found_in_the_playbook_and_the_cards() -> None:
    """The check above passes on a document in which it finds no command."""
    found = {p.name for p in DOCUMENTS if MERGE_COMMAND.search(_spans_joined(p.read_text("utf-8")))}
    assert found >= {"playbook.md", "pr-workflow.md", *MERGE_CARDS}


MERGE_CARDS = (
    "exchequer-dev.md",
    "fiscus-dev.md",
    "grantspider-dev.md",
    "marketing-manager-dev.md",
    "oversteward-dev.md",
)

#: Each rule the merge rests on, in the document that states it. Reversing one is a decision,
#: so it changes this list too.
MERGE_RULES = (
    (PLAYBOOK, "**Wait for every check on the head, then merge. Never `--auto`.**"),
    (PLAYBOOK, "judge only the newest entry of each check"),
    (PLAYBOOK, "is terminal CI_FAILED: do not merge."),
    (PLAYBOOK, "only your card can put you in one"),
    (PLAYBOOK, "Nothing merges the PR after you leave"),
    (SHARED / "references" / "pr-workflow.md", "once every check on that sha is green; never `--auto`"),
    (REPO_ROOT / "OVERSTEWARD.md", "The agent merges once every check on the head is green"),
    (AG_CARD, "merge once every check on your head is green"),
    (SHARED / "agents" / "wphelper-dev.md", "merge once every check on your head is green"),
)


@pytest.mark.parametrize(("path", "rule"), MERGE_RULES, ids=lambda v: getattr(v, "name", None))
def test_each_rule_the_merge_rests_on_is_stated(path: Path, rule: str) -> None:
    assert rule in " ".join(path.read_text(encoding="utf-8").split())


def _step(number: str, following: str) -> str:
    text = PLAYBOOK.read_text(encoding="utf-8")
    start = text.index(f"\n{number}. **")
    return text[start : text.index(f"\n{following}. **", start)]


def test_the_playbook_waits_for_the_checks_and_merges_the_commit_they_ran_on() -> None:
    step = _step("16", "17")
    waits = step.index("Wait until every entry has completed")
    merges = step.index(
        "`gh pr merge <PR#> --merge --match-head-commit <headRefOid> --repo <owner>/<repo>`"
    )
    assert waits < merges
    assert '**An empty list is "not started", never "green"**' in step


def test_only_the_last_pr_of_a_split_closes_the_issue() -> None:
    step = _step("15", "15a")
    assert "**Only the PR that finishes an issue names it after a closing word.**" in step
    assert "`Part of #<n>`" in step


@pytest.mark.parametrize("path", DOCUMENTS, ids=_id)
def test_no_document_edits_a_pr_through_the_form_that_fails(path: Path) -> None:
    """`gh pr edit` exits 1 on a Projects (classic) error in these repos."""
    assert not PR_EDIT.search(_joined(path.read_text(encoding="utf-8")))


def test_the_failing_edit_form_is_found() -> None:
    assert PR_EDIT.search('`gh pr edit <existing-pr> --body "..."`')
    assert not PR_EDIT.search("`gh pr edit` fails here")
