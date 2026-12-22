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
