# ABOUTME: Guards agent cards against hand-written volatile facts; pair identity is test_deployed_links.py's.
# ABOUTME: A card carries judgment and doctrine; a derivable number typed into one rots silently.

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from oversteward.dream.promotion import KNOWN_TARGETS
from oversteward.trajectory_tags import CATEGORIES, COSTS

REPO_ROOT = Path(__file__).resolve().parents[1]
CANONICAL_DIR = REPO_ROOT / "shared" / "agents"
DEPLOYED_DIR = REPO_ROOT / ".claude" / "agents"
WORKFLOW_DIR = REPO_ROOT / ".github" / "workflows"

# A count is volatile whether it is typed as a digit or spelled out: "the two
# sanctioned gate shells" rots exactly as fast as "the 2 sanctioned gate
# shells", and it is the spelled form that prose reaches for. "One" is left out
# deliberately — "one PR = one logical change" is doctrine, not an inventory.
_SPELLED_COUNT = "two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
_COUNT = rf"(?:\d[\d,]*\+?|{_SPELLED_COUNT})"

# Things the estate accumulates. Any of them counted in prose is a number that
# was true on the day it was typed.
_COUNTABLE = (
    r"tools?|tests?|categories|articles|lines|files|shells?|scripts?|hooks?|"
    r"agents?|cards?|skills?|repos?|repositories|gates?|checks?|workflows?|"
    r"cases?|probes?|sections?|commands?|fixtures?|mutations?"
)

# Shapes that were true once and are wrong now. Each is a *derivable* fact — the
# card must state the command that answers it, never the answer itself.
VOLATILE_SHAPES = {
    "asserted-inventory-count": re.compile(
        # Up to three words may sit between the count and the noun — the
        # wording that shipped the false positive was "the two sanctioned
        # commit-time gate shells".
        rf"\b{_COUNT}\s+(?:[\w-]+\s+){{0,3}}(?:{_COUNTABLE})\b",
        re.IGNORECASE,
    ),
    "asserted-approximate-timing": re.compile(
        r"~\s*\d+(?:\.\d+)?\s*(?:s|secs?|seconds?|m|mins?|minutes?|h|hrs?|hours?)\b"
    ),
    "restated-playbook-cap": re.compile(r"\b\d+\s*/\s*\d+\s+cap\b"),
}

#: A template slot the author fills in. `<one or two lines>` instructs the
#: author how long to write; it asserts nothing about the estate and cannot rot.
_PLACEHOLDER = re.compile(r"<[^<>]{0,120}>")

#: The fixture that makes each shape fire. A pattern nobody has watched catch
#: anything is a pattern that may catch nothing (`pr-workflow.md` § False
#: greens: a new check ships with the fixture that makes it fail).
VOLATILE_EXEMPLARS = {
    "asserted-inventory-count": [
        # Verbatim from PR#432's brief. It taught every reviewer to flag three
        # of this repo's own sanctioned shells, because the count was written
        # down instead of derived (OS#440, verdict finding 2).
        "**`sys.path` manipulation** outside the two sanctioned commit-time gate",
        "the repo ships 47 tools",
        "all three dispatch agents read this first",
        # The same claim as it is actually written in a card: hard-wrapped, so
        # the count sits on one physical line and its noun on the next. A
        # line-by-line scan finds nothing here, which is what made an innocent
        # reflow enough to disarm the guard (OS#442, finding 1).
        "**`sys.path` manipulation** outside the two sanctioned commit-time\n"
        "gate shells is refused by the hook.",
        # `shells?` had no exemplar of its own: every fixture that appeared to
        # exercise it also matched via `gates?`, so deleting the alternation
        # left the suite green. Here "shells" is the only countable within
        # reach of the count, so the alternation is load-bearing.
        "the two commit-time shells run on every commit",
        # A claim inside angle brackets that a line break falls in. A template
        # slot never wraps, so this is prose, and reading it as a slot would
        # delete the claim before any shape ran (OS#453).
        "Run the gate <as described\nin the two sanctioned shells> before pushing.",
        # A line holding nothing but a slot is not a blank line: the sentence goes on.
        "Every push runs the two\n<repo>\ngate shells in turn.",
    ],
    "asserted-approximate-timing": ["the sweep takes ~30s end to end"],
    "restated-playbook-cap": ["keep the diff under the 12/400 cap"],
}

#: Prose that must stay legal, or the guard cries wolf and gets ignored.
CLEAN_PROSE = [
    "One PR = one logical change.",
    "Read `git grep -n \"sys.path\" -- '*.py'` rather than trusting a count.",
    "The verdict is three-valued, and a skip is not a pass.",
    "<one or two lines>",
    "- `<file>` — <what>",
    # Wrapped prose that claims nothing: joining must widen what the guard can
    # see without widening what it fires on.
    "Every card is hard-wrapped prose, and a claim can straddle the wrap; a\n"
    "scan that reads one physical line at a time never sees it.",
    # Two paragraphs, each innocent. Joining across the blank line would
    # manufacture "2026 Cards" out of a year and a following sentence.
    "The estate has run this gate since 2026\n"
    "\n"
    "Cards that state a count instead of a command rot.",
    # Two list items, each innocent. A bullet opens a new logical unit even
    # with no blank line above it.
    "- The hook has refused this shape since 2026\n"
    "- Cards that restate a count rot within weeks.",
    # Two lines of one fenced block, each an innocent command. A scanner that
    # joined fenced lines would read "4 workflows" across the newline and
    # flag a shell script as an inventory claim. The count sits at the end of
    # one line and its noun at the start of the next with no fence delimiter
    # between them — a delimiter in the middle would break the count-to-noun
    # regex on its own and the fixture would prove nothing.
    "Read the current count from the command, never from this card:\n"
    "```bash\n"
    "gh run list --limit 4\n"
    "workflows=$(gh workflow list)\n"
    "```\n"
    "Neither line above states anything about the estate.",
]

#: Delimits a fenced block. Its lines are commands, not prose, so they are
#: scanned on their own and never joined to the paragraphs around them.
_FENCE = re.compile(r"^\s*(?:```|~~~)")

#: A heading or a list marker opens a new logical unit even with no blank line
#: above it. Joining across one would invent a sentence neither line wrote.
_UNIT_BREAK = re.compile(r"^\s*(?:#{1,6}\s|(?:[-*+]|\d+[.)])\s)")


@dataclass(frozen=True)
class Paragraph:
    """One logical unit of card prose, and the physical line it opens at."""

    start_line: int
    text: str


def _assertions_only(line: str) -> str:
    """One physical line with its template slots removed, since a slot claims nothing.

    Always before lines are joined: a slot never wraps, so angle brackets that
    open on one line and close on the next hold prose.
    """
    return _PLACEHOLDER.sub(" ", line)


def _numbered_lines(card: str) -> Iterator[tuple[int, str, bool]]:
    """Each line, its number, and whether it is fenced code — which is never joined.

    A fence delimiter yields as a blank line, so it ends the unit above it
    without becoming prose of its own.
    """
    in_fence = False
    for number, line in enumerate(card.splitlines(), start=1):
        if _FENCE.match(line):
            in_fence = not in_fence
            yield number, "", False
            continue
        yield number, line.strip(), in_fence


def _paragraphs(card: str) -> list[Paragraph]:
    """Card prose as logical units — wrapped lines joined, everything else apart.

    Every card is hard-wrapped, so a count and its noun routinely straddle a
    line break and a per-line scan sees neither half (OS#442). A blank line, a
    fence delimiter, a heading and a list marker each end a unit, because
    joining across one would fabricate a claim the card never made.
    """
    units: list[Paragraph] = []
    current: list[str] = []
    start = 0
    for number, line, fenced in _numbered_lines(card):
        if current and (fenced or not line or _UNIT_BREAK.match(line)):
            units.append(Paragraph(start_line=start, text=" ".join(current)))
            current = []
        if not line:
            continue
        if fenced:
            units.append(Paragraph(start_line=number, text=_assertions_only(line)))
            continue
        if not current:
            start = number
        current.append(_assertions_only(line))
    if current:
        units.append(Paragraph(start_line=start, text=" ".join(current)))
    return units


def _volatile_findings(paragraph: str) -> list[str]:
    """Every shape that fires on one logical unit of card prose."""
    return [shape for shape, pattern in VOLATILE_SHAPES.items() if pattern.search(paragraph)]


def _volatile_findings_in(card: str) -> list[str]:
    """Each rotting claim in a card, named with the line its paragraph opens at."""
    return [
        f"line {unit.start_line}: [{shape}] {unit.text[:160]}"
        for unit in _paragraphs(card)
        for shape in _volatile_findings(unit.text)
    ]


def test_every_volatile_shape_has_an_exemplar_that_makes_it_fire() -> None:
    """A shape with no negative fixture is a guard nobody has proven can bite."""
    assert set(VOLATILE_EXEMPLARS) == set(VOLATILE_SHAPES)


@pytest.mark.parametrize(
    ("shape", "text"),
    [(shape, text) for shape, texts in VOLATILE_EXEMPLARS.items() for text in texts],
)
def test_a_volatile_shape_catches_the_wording_that_shipped(shape: str, text: str) -> None:
    findings = _volatile_findings_in(text)
    assert any(f"[{shape}]" in finding for finding in findings), (
        f"[{shape}] no longer catches: {text}"
    )


@pytest.mark.parametrize("text", CLEAN_PROSE)
def test_ordinary_card_prose_is_not_flagged(text: str) -> None:
    """A guard that cries wolf gets overridden reflexively."""
    assert not _volatile_findings_in(text)


# "OverSteward has no CI" misled at least two pickups (issue #328). The claim is
# checkable against this repo, so the guard is derived rather than hand-listed.
NO_CI_CLAIM = re.compile(r"\bno\s+CI\b", re.IGNORECASE)


MARKDOWN_GLOB = "*.md"


def _cards_in(directory: Path) -> list[Path]:
    return sorted(directory.glob(MARKDOWN_GLOB))


def _agent_cards() -> list[Path]:
    return _cards_in(CANONICAL_DIR) + _cards_in(DEPLOYED_DIR)


def _card_pair(name: str) -> tuple[Path, Path]:
    """The canonical source and its deployed link, in that order."""
    return CANONICAL_DIR / name, DEPLOYED_DIR / name


def _paired_card_names() -> list[str]:
    canonical = {p.name for p in _cards_in(CANONICAL_DIR)}
    deployed = {p.name for p in _cards_in(DEPLOYED_DIR)}
    return sorted(canonical & deployed)


def test_agent_card_directories_are_populated() -> None:
    """A guard over an empty glob passes vacuously — assert there is something to guard."""
    assert _paired_card_names(), "no shared/.claude agent-card pairs found"


@pytest.mark.parametrize("card", _agent_cards(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_agent_cards_carry_no_hand_written_volatile_facts(card: Path) -> None:
    """State the command that answers a derivable fact, never the answer."""
    findings = _volatile_findings_in(card.read_text(encoding="utf-8"))
    assert not findings, (
        f"{card.parent.name}/{card.name} states a derivable fact that will rot "
        f"(line numbers name where the paragraph opens):\n  "
        + "\n  ".join(findings)
        + "\nReplace it with the command that answers it."
    )


DEV_CARD_GLOB = "*-dev.md"

#: The reviewer only exists if every card that opens a PR runs it. A card that
#: skips the step is not a card with a gap — it is a repo with no reviewer
#: (OS#428: "added to every *-dev card in the same PR, or the reviewer is
#: decoration").
REVIEWER_STEP_MARKERS = (
    "## Adversarial review",
    "assemble_review_input.py",
    "require_review_verdict.py",
    # The reviewer runs as a separate `claude -p` process, started by this
    # script. A dev card is launched with `tools: Bash, Read, Edit, Write, Grep,
    # Glob` and cannot launch a subagent, so a card that prescribes an in-session
    # launch prescribes a step the agent cannot take (OS#493 — four pickups each
    # rediscovered the headless form).
    "review_run.py launch",
)

#: The launch shape the dev cards used to prescribe and no dispatch agent can
#: execute. Matched as prose so a comment or a parenthetical reintroducing it
#: goes red too.
REVIEWER_LAUNCH_FORBIDDEN = re.compile(r"\bTask\s+tool\b", re.IGNORECASE)

#: The loop is three rounds (`shared/references/pr-workflow.md`,
#: `shared/agents/adversarial-reviewer.md`): a `BLOCK` earns a re-review on the
#: delta, and it is the *third* `BLOCK` that hands the change to Nathan. A card
#: that stops on the second contradicts the fourth-round refusal it states two
#: lines later, and one pickup ran the three rounds and had to flag the
#: conflict (OS#493).
THIRD_BLOCK_STOPS = "a *third* `BLOCK` on the same change stops the pickup"
SECOND_BLOCK_STOPS = re.compile(r"\bsecond\b\W{0,4}BLOCK", re.IGNORECASE)


def _unwrapped(card: str) -> str:
    """Card prose with hard wraps closed, so a phrase is found wherever the wrap falls."""
    return " ".join(card.split())


def _dev_cards() -> list[Path]:
    return sorted(CANONICAL_DIR.glob(DEV_CARD_GLOB)) + sorted(DEPLOYED_DIR.glob(DEV_CARD_GLOB))


def test_there_are_dev_cards_to_check() -> None:
    """A parametrized guard over an empty glob passes vacuously."""
    assert _dev_cards()


@pytest.mark.parametrize("card", _dev_cards(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_dev_card_runs_the_adversarial_reviewer_before_opening_a_pr(card: Path) -> None:
    text = card.read_text(encoding="utf-8")
    missing = [marker for marker in REVIEWER_STEP_MARKERS if marker not in text]
    assert not missing, (
        f"{card.parent.name}/{card.name} does not run the adversarial reviewer "
        f"(missing: {', '.join(missing)}). A dev card that opens a PR without a "
        f"verdict makes the reviewer decoration — see shared/agents/adversarial-reviewer.md."
    )
    forbidden = REVIEWER_LAUNCH_FORBIDDEN.search(_unwrapped(text))
    assert forbidden is None, (
        f"{card.parent.name}/{card.name} launches the reviewer through a tool a "
        f"dispatch agent does not have: {forbidden.group(0)!r}"
    )


SCRATCHPAD_DELETE_LINE = "In a delete, write the scratchpad path in full."
DISPATCH_DOCS = (
    REPO_ROOT / "shared" / "skills" / "dispatch" / "playbook.md",
    REPO_ROOT / "shared" / "skills" / "dispatch" / "SKILL.md",
)


@pytest.mark.parametrize(
    "doc", _dev_cards() + list(DISPATCH_DOCS), ids=lambda p: f"{p.parent.name}/{p.name}"
)
def test_every_dev_card_and_the_dispatch_docs_say_to_write_the_scratchpad_path_in_full(
    doc: Path,
) -> None:
    """The gate's scratchpad exception reads only a literal path (OS#821)."""
    assert SCRATCHPAD_DELETE_LINE in _unwrapped(doc.read_text(encoding="utf-8"))


#: One session's agents share its scratchpad, and two of them ran each other's
#: `mutate.py` (OS#737, OS#760, OS#499). The brief hands each its own directory.
OWN_SCRATCH_DIRECTORY = "`<scratchpad>/<repo>-<issue>/`"
MUTATION_STAYS_HOME = (
    "mutation script resolves each target path and refuses, before its first write, any that is"
    " not inside"
)
#: A file placed directly at the scratchpad's root, or in `/tmp`, by a dispatch document.
SHARED_SCRATCH_FILE = re.compile(r"(?<!\w)/tmp/[\w<]|<scratchpad>/[\w<>.-]+[\s`)]")


@pytest.mark.parametrize(
    "doc", _dev_cards() + list(DISPATCH_DOCS), ids=lambda p: f"{p.parent.name}/{p.name}"
)
def test_every_dispatch_document_gives_the_agent_its_own_scratch_directory(doc: Path) -> None:
    prose = _unwrapped(doc.read_text(encoding="utf-8"))
    assert OWN_SCRATCH_DIRECTORY in prose
    assert not SHARED_SCRATCH_FILE.findall(prose), f"{doc.name} writes where siblings write"


@pytest.mark.parametrize(
    "text",
    ["> /tmp/after.json )", "in `/tmp/after.json`", "tee <scratchpad>/verify.txt `x`"],
)
def test_a_scratch_file_siblings_would_share_is_found(text: str) -> None:
    assert SHARED_SCRATCH_FILE.search(text)


@pytest.mark.parametrize(
    "doc",
    [*_dev_cards(), DISPATCH_DOCS[0], CANONICAL_DIR / "adversarial-reviewer.md"],
    ids=lambda p: f"{p.parent.name}/{p.name}",
)
def test_a_mutation_script_is_held_to_its_own_worktree(doc: Path) -> None:
    prose = _unwrapped(doc.read_text(encoding="utf-8"))
    assert MUTATION_STAYS_HOME in prose, f"{doc.name} lets a mutation script write anywhere"


def test_the_reviewer_and_the_watcher_keep_their_files_off_the_shared_root() -> None:
    reviewer = _unwrapped((CANONICAL_DIR / "adversarial-reviewer.md").read_text(encoding="utf-8"))
    assert "named after `<D>.review`, never at its root" in reviewer
    watch = (CANONICAL_DIR / "watch.md").read_text(encoding="utf-8")
    ledgers = re.findall(r"scratchpad/(\S+\.jsonl)", watch)
    assert ledgers and all("/" in ledger for ledger in ledgers), ledgers


def test_the_batch_section_hands_each_parallel_agent_its_own_scratch_directory() -> None:
    skill = DISPATCH_DOCS[1].read_text(encoding="utf-8")
    batch = skill[skill.index("## Batch mode") : skill.index("## Limitations")]
    assert "is the full §3 brief for its issue" in batch and OWN_SCRATCH_DIRECTORY in batch


def test_the_dispatch_brief_carries_the_scratch_path_and_an_explicit_foreground_flag() -> None:
    """The brief is the mechanism: the agent is handed the path, never left to pick one."""
    skill = DISPATCH_DOCS[1].read_text(encoding="utf-8")
    brief = skill[skill.index("Invoke the `Agent` tool with:") : skill.index("### 3.5")]
    assert "own scratch directory" in brief and OWN_SCRATCH_DIRECTORY in brief
    assert "- `run_in_background: false`, **written out**" in brief


@pytest.mark.parametrize("card", _dev_cards(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_no_dev_card_mentions_the_stash(card: Path) -> None:
    """The playbook forbids it in every worktree, and one card prescribed it (OS#388)."""
    assert "stash" not in card.read_text(encoding="utf-8").lower()


def test_the_playbooks_note_step_names_every_tag_the_gate_enforces() -> None:
    """An agent that follows the step writes a note the gate accepts (OS#391)."""
    playbook = DISPATCH_DOCS[0].read_text(encoding="utf-8")
    step = playbook[playbook.index("\n13.5. ") : playbook.index("\n14. ")]
    for tag, values in {
        "`[category]`": CATEGORIES, "`[cost]`": COSTS, "`→ promote: <target>`": KNOWN_TARGETS,
    }.items():  # fmt: skip
        listed = re.search(rf"{re.escape(tag)}[^.]*?: ((?:`[\w.]+`(?:, | or )?)+)", step)
        assert listed is not None, f"step 13.5 does not list the values of {tag}"
        assert tuple(re.findall(r"`([\w.]+)`", listed[1])) == values


def test_the_fiscus_card_never_calls_the_lesson_check_without_its_base() -> None:
    """Without ``--base`` the script exits on a usage error, having checked nothing (OS#410)."""
    card = (CANONICAL_DIR / "fiscus-dev.md").read_text(encoding="utf-8")
    calls = re.findall(r"python scripts/promotion_lesson_check\.py(.*)", card)
    assert calls and all(rest.startswith(" --base ") for rest in calls), calls


def test_the_playbook_leaves_hook_registration_to_the_operator() -> None:
    """A dispatch agent's write to settings.json never returns (OS#364)."""
    playbook = DISPATCH_DOCS[0].read_text(encoding="utf-8")
    rules = playbook[playbook.index("## Non-negotiables") : playbook.index("## Workflow")]
    (rule,) = [line for line in rules.splitlines() if "hook-registration surface" in line]
    assert rule.startswith("- **Never** change a hook-registration surface: ")
    assert "`.claude/settings.json` or `.claude/settings.local.json`" in rule
    assert "Write, Edit, a shell redirect and a script alike" in rule
    assert "`STOPPED_FOR_INPUT`, and put the file and the exact JSON to add in `question`" in rule
    assert "already names the step as the operator's, do not stop for it" in rule
    assert "finish and merge as usual, and put the same JSON in the report's `notes`" in rule


def _hook_preflight() -> str:
    skill = DISPATCH_DOCS[1].read_text(encoding="utf-8")
    preflight = skill[skill.index("### 2. Preflight") : skill.index("### 3. Run the agent")]
    section = preflight[preflight.index("**Hook registration") :]
    return section[: section.index("\n\n")]


def test_the_dispatch_preflight_carves_hook_registration_out_of_the_brief() -> None:
    section = _hook_preflight()
    assert "warn the operator: that step is theirs" in section
    assert "Write the brief without the step" in section


@pytest.mark.parametrize(
    ("line", "flagged"),
    [
        ("- [ ] The guard is registered in `.claude/settings.json`", True),
        ("- [ ] Add it to settings.local.json", True),
        ("- [ ] A PreToolUse guard refuses the shape", True),
        ("- [ ] Register the new hook in every repo", True),
        ("- [ ] The hook is registered for Bash", True),
        ("- [ ] Registration of the hook in both homes", True),
        ("- [ ] The hook's registration is deployed", True),
        ("- [ ] The hook is wired into every repo", True),
        ("- [ ] SessionStart prints the inbox", True),
        ("- [ ] UserPromptSubmit adds the date", True),
        ("- [ ] A Stop hook blocks the turn", True),
        ("- [ ] The sweep prints one line per issue", False),
        ("- [ ] `registry.yaml` names the repo", False),
        ("- [ ] The pre-commit hook prints the count", False),
    ],
)
def test_the_hook_preflight_command_finds_the_acceptance_lines_it_is_for(
    line: str, flagged: bool
) -> None:
    (pattern,) = re.findall(r"grep -Ein '([^']+)'", _hook_preflight())
    grep = subprocess.run(["grep", "-Ein", pattern], input=line, capture_output=True, text=True)
    assert grep.returncode == (0 if flagged else 1), grep.stderr


@pytest.mark.parametrize("doc", DISPATCH_DOCS, ids=lambda p: p.name)
def test_no_dispatch_document_says_to_leave_the_background_flag_out(doc: Path) -> None:
    """Left out, the flag launches the agent in the background (OS#605)."""
    text = doc.read_text(encoding="utf-8")
    assert not re.search(r"\b[Nn]o `run_in_background`|\((?:fable|sonnet), foreground", text)


#: Cards whose repo has auto-merge switched off, with the hand merge each states.
#: Each pins the commit whose checks were read (OS#551).
MANUAL_MERGE_CARDS = {
    "exchequer-dev.md": "gh pr merge <PR#> --merge --match-head-commit <sha> --repo NathanKrupa/exchequer",
    "marketing-manager-dev.md": (
        "gh pr merge <PR#> --merge --match-head-commit <sha> --repo NathanKrupa/marketing-manager"
    ),
    "oversteward-dev.md": "gh pr merge <PR#> --merge --match-head-commit <sha>",
}
AUTO_MERGE_OFF = "**Auto-merge is switched off in this repo**"

#: A repo-specific exception to the merge-commit-only, auto-merge rule: "X is
#: allowed", "allows X". Every dispatch target is locked to merge commits
#: (OS#849), so a doc still granting one sends an agent down a retired path.
MERGE_EXCEPTION = re.compile(
    r"\b(?:auto-merge|squash|rebase)\b[\w\s-]{0,30}?\b(?:is|are)\s+allowed\b"
    r"|\ballows?\s+(?:auto-merge|squash|rebase)\b",
    re.IGNORECASE,
)


@pytest.mark.parametrize("name", sorted(MANUAL_MERGE_CARDS))
def test_a_manual_merge_card_states_its_merge_path(name: str) -> None:
    for card in _card_pair(name):
        text = _unwrapped(card.read_text(encoding="utf-8"))
        assert AUTO_MERGE_OFF in text, f"{card} does not say auto-merge is off"
        assert MANUAL_MERGE_CARDS[name] in text, f"{card} does not state its hand merge"


@pytest.mark.parametrize(
    "text",
    [
        "Auto-merge is allowed in this repo, but with no required check it lands a PR",
        "Squash and rebase merges are allowed too, so the merge method is held",
        "**Exception: marketing-manager** allows auto-merge and requires no check",
    ],
)
def test_the_merge_exception_shape_catches_the_wording_that_shipped(text: str) -> None:
    assert MERGE_EXCEPTION.search(text)


@pytest.mark.parametrize(
    "doc", _dev_cards() + list(DISPATCH_DOCS), ids=lambda p: f"{p.parent.name}/{p.name}"
)
def test_no_dev_card_or_dispatch_doc_grants_a_merge_method_exception(doc: Path) -> None:
    found = MERGE_EXCEPTION.search(_unwrapped(doc.read_text(encoding="utf-8")))
    assert found is None, f"{doc} grants a merge-method exception: {found.group(0)!r}"

@pytest.mark.parametrize("card", _dev_cards(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_dev_card_states_that_a_block_stops_the_pickup(card: Path) -> None:
    """A verdict that cannot stop anything is a report, not a gate."""
    text = card.read_text(encoding="utf-8")
    assert "`BLOCK` means do not open the PR" in text, (
        f"{card.parent.name}/{card.name} names the reviewer but not its authority."
    )
    prose = _unwrapped(text)
    assert THIRD_BLOCK_STOPS in prose, (
        f"{card.parent.name}/{card.name} does not say which BLOCK stops the pickup; "
        f"the loop is three rounds and the third BLOCK goes to Nathan."
    )
    early_stop = SECOND_BLOCK_STOPS.search(prose)
    assert early_stop is None, (
        f"{card.parent.name}/{card.name} stops on a second BLOCK, one round short of "
        f"the cap it states beneath: {early_stop.group(0)!r}"
    )



#: How a lite-gate line carries its failure past the commands after it.
LITE_GATE_FAILURE = "|| rc=1"

RUFF_CHECK = ("lite-gate ruff check", "ruff check")
RUFF_FORMAT = ("lite-gate ruff format", "ruff format --check")
TOUCHED_TESTS = ("lite-gate pytest on the touched tests", "-m pytest $tests")

#: Bandit as each repo's full gate runs it, with its scope and its
#: `pyproject.toml` config (OS#677). A lite gate without it passes a test that
#: uses `subprocess`, and the full gate first fails it after review. fiscus and
#: ai-assistants carry no bandit in any gate, so their cards carry no step.
AG_BANDIT = ("lite-gate bandit", "bandit -r apps/ config/ scripts/ -c pyproject.toml")
GS_BANDIT = ("lite-gate bandit", ".venv/bin/bandit -r src/ tests/ -c pyproject.toml")
WPHELPER_BANDIT = ("lite-gate bandit", ".venv/bin/bandit -r src/ -c pyproject.toml")
EXCHEQUER_BANDIT = ("lite-gate bandit", ".venv/bin/bandit -q -r src/ -c pyproject.toml")
MARKETING_MANAGER_BANDIT = ("lite-gate bandit", ".venv/bin/bandit -q -r src/ -c pyproject.toml")

#: A line that runs `make verify`, bare or through the sanctioned `.env` runner.
MAKE_VERIFY_RUN = re.compile(
    r"^[ \t]*(?:\S*with_test_env\.py(?:[ \t]+--env-file[ \t]+\S+)?[ \t]+)?make verify[ \t]*$",
    re.MULTILINE,
)
MAKE_VERIFY_NAMED = re.compile(re.escape("make verify"))


@dataclass(frozen=True)
class PreRoundSequence:
    """One card's lite gate, and the line that runs its one full gate.

    Each of ``full_gate_runs`` matches a line that runs part of the full gate;
    each must occur once in the review block, after the findings step.
    ``full_gate_named``
    matches any mention of that gate, and none may come before the findings
    step anywhere in the card: a card that names its full gate earlier is
    prescribing it before review.
    """

    lite_gate: tuple[tuple[str, str], ...]
    full_gate_runs: tuple[re.Pattern[str], ...]
    full_gate_named: re.Pattern[str]


MAKE_VERIFY_SEQUENCE = ((MAKE_VERIFY_RUN,), MAKE_VERIFY_NAMED)

#: ai-assistants' full gate is its whole suite and then `make verify`, which
#: runs only the lint matrix there.
MAKE_CI_TEST_RUN = re.compile(r"^[ \t]*make ci-test[ \t]*$", re.MULTILINE)
AI_ASSISTANTS_FULL_NAMED = re.compile(r"make (?:verify|ci-test)\b")

#: wphelper has no `make verify`: its full gate is CI's lint, test and
#: security jobs run locally, and the unscoped pytest is the line that only
#: the full gate runs.
WPHELPER_FULL_PYTEST = re.compile(r"^\.venv/bin/python -m pytest \|\| rc=1$", re.MULTILINE)

#: fiscus has no `make verify`: its pre-push hook runs the full gate on every
#: push, so the push after the findings is the full run.
FISCUS_PUSH = re.compile(r"^[ \t]*git push\b.*$", re.MULTILINE)

#: The cards that carry the pre-round-1 sequence (OS#563, OS#566): a lite gate
#: and the diff ceiling before round 1, then one full gate after the findings
#: are fixed. Running the full gate before review as well doubled its cost on
#: every PR, and checking the ceiling only after the rounds let the largest
#: diffs spend those rounds first (`shared/references/pr-workflow.md`). Each
#: lite gate is the repo's own lint, architecture gate and pytest, and drops a
#: step the repo does not have.
PRE_ROUND_SEQUENCE_CARDS = {
    "aigranthelper-dev.md": PreRoundSequence(
        (
            RUFF_CHECK,
            RUFF_FORMAT,
            # The full gate's whole gaudi job, ratchets included (OS#678): a
            # ratchet first seen in `make verify` is seen after review.
            ("lite-gate gaudi with its ratchets", "make ci-gaudi"),
            # The full gate's types job, whose hard gate is the untyped-function
            # ratchet (OS#591): AG#2904 first met it in `make verify`.
            ("lite-gate untyped-function ratchet", "make ci-types"),
            AG_BANDIT,
            # The full gate's semgrep job (OS#857).
            ("lite-gate semgrep", "make ci-semgrep"),
            # The touched tests run on this worktree's bench databases, which
            # only bench.py names; without it they reach no database (OS#678).
            (
                "lite-gate pytest on the touched tests, on the worktree's bench",
                "scripts/dev/bench.py run -- .venv/bin/python -m pytest $tests",
            ),
        ),
        *MAKE_VERIFY_SEQUENCE,
    ),
    "grantspider-dev.md": PreRoundSequence(
        (
            RUFF_CHECK,
            RUFF_FORMAT,
            ("lite-gate gaudi", "scripts/lint/gaudi_check_files.py"),
            ("lite-gate boy-scout", "make ci-boy-scout"),
            # The full gate's Dagster asset-check coverage ratchet (OS#591).
            ("lite-gate asset-check coverage ratchet", "make ci-asset-check-coverage"),
            GS_BANDIT,
            TOUCHED_TESTS,
        ),
        *MAKE_VERIFY_SEQUENCE,
    ),
    "wphelper-dev.md": PreRoundSequence(
        (
            RUFF_CHECK,
            RUFF_FORMAT,
            ("lite-gate gaudi", "scripts/lint/gaudi_gate.py"),
            WPHELPER_BANDIT,
            TOUCHED_TESTS,
        ),
        (WPHELPER_FULL_PYTEST,),
        WPHELPER_FULL_PYTEST,
    ),
    "ai-assistants-dev.md": PreRoundSequence(
        (RUFF_CHECK, TOUCHED_TESTS),
        (MAKE_CI_TEST_RUN, MAKE_VERIFY_RUN),
        AI_ASSISTANTS_FULL_NAMED,
    ),
    "fiscus-dev.md": PreRoundSequence(
        (
            RUFF_CHECK,
            RUFF_FORMAT,
            ("lite-gate gaudi", "scripts/gaudi_gate.py"),
            ("lite-gate boy-scout", "scripts/boy_scout_check.py"),
            TOUCHED_TESTS,
        ),
        (FISCUS_PUSH,),
        FISCUS_PUSH,
    ),
    "exchequer-dev.md": PreRoundSequence(
        (
            RUFF_CHECK,
            RUFF_FORMAT,
            ("lite-gate gaudi", "gaudi check src/ --severity error --exit-code"),
            EXCHEQUER_BANDIT,
            TOUCHED_TESTS,
        ),
        *MAKE_VERIFY_SEQUENCE,
    ),
    "marketing-manager-dev.md": PreRoundSequence(
        (
            RUFF_CHECK,
            RUFF_FORMAT,
            ("lite-gate gaudi", "gaudi check src/ --severity error --exit-code"),
            MARKETING_MANAGER_BANDIT,
            TOUCHED_TESTS,
        ),
        *MAKE_VERIFY_SEQUENCE,
    ),
}

#: The one dispatch target whose card still runs playbook step 10 before
#: review: OverSteward's own gates are pytest and gaudi, with no lite form.
FULL_SUITE_BEFORE_REVIEW = frozenset({"oversteward-dev.md"})

FINDINGS_STEP = ("findings step", "`PASS-WITH-FINDINGS` gets no re-review")


def _pre_round_sequence(spec: PreRoundSequence) -> tuple[tuple[str, str, bool], ...]:
    """Each step as the command or sentence that carries it, in the card's order.

    The flag says whether the marker is a line of the lite gate's shell block,
    where it is looked for; prose that names a command is not the command. The
    first step is what makes "one full run" true: the playbook's step 10 runs
    the full suite before anything the card adds.
    """
    return (
        ("playbook step 10 override", "Playbook step 10's full suite does not run here", False),
        *((step, marker, True) for step, marker in spec.lite_gate),
        ("diff ceiling", "diff --numstat", True),
        ("block exit status", "(exit $rc)", True),
        ("review assembly", "assemble_review_input.py", False),
        (*FINDINGS_STEP, False),
    )


#: A full-suite run inside the lite gate — the cost the sequence exists to
#: remove: a pytest not scoped to the touched test files, in any spelling, or a
#: make target that runs the suite or the whole gate.
FULL_SUITE_IN_LITE = re.compile(
    r"(?:^|[\s/])pytest\b(?! \$tests\b)|\bmake (?:verify|test|ci-test|ci-local)\b"
)

#: A lite-gate line that runs nothing: a comment, or a message it prints.
NOT_A_COMMAND = re.compile(r"^\s*(?:#|echo\b)")

#: A pipe (not `||`): a step piped into a filter hands `|| rc=1` the filter's status.
PIPE = re.compile(r"(?<!\|)\|(?!\|)")

REVIEW_BLOCK = re.compile(r"^## Adversarial review\b.*?(?=^## )", re.MULTILINE | re.DOTALL)

#: The lite gate's own shell block: the fence after its heading, up to the
#: status it exits with.
LITE_GATE_BLOCK = re.compile(
    r"\*\*Before round 1: the lite gate.*?^```bash\n(?P<code>.*?^\(exit \$rc\)$)",
    re.MULTILINE | re.DOTALL,
)

#: The base the lite gate diffs against, which must be the PR's own base.
LITE_GATE_BASE = re.compile(
    r"git diff --(?:name-only|numstat)\b[^\n]*?\borigin/([\w./-]+)\.\.\.HEAD"
)

PR_WORKFLOW = REPO_ROOT / "shared" / "references" / "pr-workflow.md"

#: The ceiling a card compares against, and the one the doctrine states.
CARD_CEILING = re.compile(r"^ceiling=(\d+)$", re.MULTILINE)
DOCTRINE_CEILING = r"\b{repo} (\d{{1,3}}(?:,\d{{3}})*)"


def _pre_round_sequence_cards() -> list[Path]:
    return [
        directory / name
        for name in PRE_ROUND_SEQUENCE_CARDS
        for directory in (CANONICAL_DIR, DEPLOYED_DIR)
    ]


def _card_id(card: Path) -> str:
    return card.relative_to(REPO_ROOT).as_posix()


def _review_block(card: Path) -> str:
    block = REVIEW_BLOCK.search(card.read_text(encoding="utf-8"))
    assert block is not None, f"{_card_id(card)} has no review block"
    return block.group(0)


def _lite_gate_match(card: Path, review: str) -> re.Match[str]:
    block = LITE_GATE_BLOCK.search(review)
    assert block is not None, f"{_card_id(card)} has no lite-gate block ending `(exit $rc)`"
    return block


def _lite_gate_block(card: Path) -> str:
    return _lite_gate_match(card, _review_block(card)).group("code")


def test_every_dispatch_target_card_but_oversteward_carries_the_sequence() -> None:
    """A dispatch target added without a lite gate would quietly keep two full runs."""
    contexts = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["contexts"]
    targets = {
        f"{context['id']}{DEV_CARD_SUFFIX}.md"
        for context in contexts
        if context.get("dispatch_target")
    }
    assert targets, "registry.yaml names no dispatch target; the guard would be vacuous"
    assert targets == set(PRE_ROUND_SEQUENCE_CARDS) | FULL_SUITE_BEFORE_REVIEW, (
        f"dispatch-target cards {sorted(targets)} differ from the cards that carry the "
        f"pre-round-1 sequence {sorted(PRE_ROUND_SEQUENCE_CARDS)} plus "
        f"{sorted(FULL_SUITE_BEFORE_REVIEW)}; pr-workflow.md names them."
    )


@pytest.mark.parametrize("card", _pre_round_sequence_cards(), ids=_card_id)
def test_the_review_block_checks_the_ceiling_first_and_runs_the_full_gate_once_last(
    card: Path,
) -> None:
    """Lite gate, ceiling, review, fixes, then the one full run — reordering any step is red."""
    spec = PRE_ROUND_SEQUENCE_CARDS[card.name]
    text = card.read_text(encoding="utf-8")
    review = _review_block(card)
    lite = _lite_gate_match(card, review)
    sequence = _pre_round_sequence(spec)
    positions = []
    for step, marker, in_lite_gate in sequence:
        where, offset = (lite.group("code"), lite.start("code")) if in_lite_gate else (review, 0)
        assert marker in where, f"{_card_id(card)} review block lacks the {step}"
        positions.append((offset + where.index(marker), step))
    assert positions == sorted(positions), (
        f"{_card_id(card)} gives the pre-round-1 steps out of order: "
        f"{[step for _, step in sorted(positions)]}; the order is "
        f"{[step for step, _, _ in sequence]}."
    )
    for full_gate_run in spec.full_gate_runs:
        runs = list(full_gate_run.finditer(review))
        assert len(runs) == 1, (
            f"{_card_id(card)} runs `{full_gate_run.pattern}` {len(runs)} times in its "
            f"review block; the sequence runs it once, after the findings are fixed."
        )
        assert runs[0].start() > review.index(FINDINGS_STEP[1]), (
            f"{_card_id(card)} runs `{full_gate_run.pattern}` before the findings step."
        )
    findings_at = text.index(FINDINGS_STEP[1])
    early = [m.start() for m in spec.full_gate_named.finditer(text) if m.start() < findings_at]
    assert not early, (
        f"{_card_id(card)} names its full gate before the findings step "
        f"(line {text.count(chr(10), 0, early[0]) + 1}); the full run comes after review."
    )


@pytest.mark.parametrize("card", _pre_round_sequence_cards(), ids=_card_id)
def test_the_lite_gate_fails_closed_and_runs_only_the_touched_tests(card: Path) -> None:
    """A step whose failure the next command hides, or an unscoped pytest, defeats the gate."""
    lite = _lite_gate_block(card)
    for step, marker in PRE_ROUND_SEQUENCE_CARDS[card.name].lite_gate:
        lines = [
            line
            for line in lite.splitlines()
            if marker in line and not NOT_A_COMMAND.match(line)
        ]
        assert lines, f"{_card_id(card)} lite gate lacks the {step} (a comment or echo runs nothing)"
        unchained = [line.strip() for line in lines if LITE_GATE_FAILURE not in line]
        assert not unchained, (
            f"{_card_id(card)}: the {step} does not fold its failure into "
            f"the block's status ({LITE_GATE_FAILURE!r}): {unchained}"
        )
        piped = [
            line.strip()
            for line in lines
            if PIPE.search(line.split(LITE_GATE_FAILURE, 1)[0])
        ]
        assert not piped, (
            f"{_card_id(card)}: the {step} pipes its output, so `{LITE_GATE_FAILURE}` "
            f"reads the last command's status, not the step's: {piped}"
        )
    full_runs = [
        line.strip()
        for line in lite.splitlines()
        if not NOT_A_COMMAND.match(line) and FULL_SUITE_IN_LITE.search(line)
    ]
    assert not full_runs, (
        f"{_card_id(card)} runs the full suite in its lite gate, which is a full run "
        f"before review: {full_runs}"
    )


@pytest.mark.parametrize("card", _pre_round_sequence_cards(), ids=_card_id)
def test_the_lite_gate_diffs_against_the_registry_branch(card: Path) -> None:
    """A lite gate on the wrong base measures commits that are not the PR's."""
    context_id = card.stem.removesuffix(DEV_CARD_SUFFIX)
    expected = _registry_branches()[context_id]
    bases = LITE_GATE_BASE.findall(_lite_gate_block(card))
    assert len(bases) >= 2, (
        f"{_card_id(card)} lite gate states {len(bases)} diff bases; the changed-file list "
        f"and the ceiling each need one."
    )
    wrong = sorted({base for base in bases if base != expected})
    assert not wrong, (
        f"{_card_id(card)} lite gate diffs against {wrong}, but registry.yaml says "
        f"`{context_id}` work lands on `{expected}`."
    )


@pytest.mark.parametrize("card", _pre_round_sequence_cards(), ids=_card_id)
def test_the_card_ceiling_is_the_one_the_doctrine_states(card: Path) -> None:
    """The number lives in two places so the check can fail; this holds them equal."""
    repo = card.stem.removesuffix(DEV_CARD_SUFFIX)
    in_card = CARD_CEILING.findall(_lite_gate_block(card))
    assert len(in_card) == 1, f"{_card_id(card)} sets the diff ceiling {len(in_card)} times"
    stated = re.findall(DOCTRINE_CEILING.format(repo=repo), PR_WORKFLOW.read_text("utf-8"))
    assert len(stated) == 1, f"pr-workflow.md states the {repo} ceiling {len(stated)} times"
    assert int(in_card[0]) == int(stated[0].replace(",", "")), (
        f"{_card_id(card)} compares against {in_card[0]}, but pr-workflow.md "
        f"states the {repo} ceiling as {stated[0]}."
    )


#: The doctrine's list of the repos whose lite gate runs bandit (OS#677).
DOCTRINE_BANDIT = re.compile(
    r"bandit with the full gate's own scope and `pyproject\.toml` config where the "
    r"full gate runs it \(([^)]*)\)"
)


def test_the_doctrine_names_the_lite_gates_that_run_bandit() -> None:
    """The bandit list in pr-workflow.md and the cards' bandit steps stay one set."""
    stated = DOCTRINE_BANDIT.findall(PR_WORKFLOW.read_text(encoding="utf-8"))
    assert len(stated) == 1, f"pr-workflow.md states the lite-gate bandit list {len(stated)} times"
    named = {repo.strip() for repo in stated[0].split(",")}
    carried = {
        name.removesuffix(f"{DEV_CARD_SUFFIX}.md")
        for name, spec in PRE_ROUND_SEQUENCE_CARDS.items()
        if any(step == "lite-gate bandit" for step, _ in spec.lite_gate)
    }
    assert carried, "no card carries a lite-gate bandit step; the comparison would be vacuous"
    assert named == carried, (
        f"pr-workflow.md says the lite gate runs bandit in {sorted(named)}, but the cards "
        f"that carry the step are {sorted(carried)}."
    )


#: The doctrine's lite-gate clause, from its heading to the diff ceiling's.
DOCTRINE_LITE_GATE = re.compile(r"\(1\) \*\*Lite gate\*\*(?P<clause>.*?)\(2\) \*\*Diff ceiling\*\*")

#: A `make ci-*` target, named in the doctrine or run by a card's lite gate.
MAKE_CI_TARGET = re.compile(r"\bmake (ci-[\w-]+)")


def _doctrine_lite_gate_clause() -> str:
    clauses = DOCTRINE_LITE_GATE.findall(PR_WORKFLOW.read_text(encoding="utf-8"))
    assert len(clauses) == 1, f"pr-workflow.md states the lite-gate clause {len(clauses)} times"
    return clauses[0]


def test_the_doctrine_names_every_make_target_the_lite_gates_run() -> None:
    """The ratchet jobs in pr-workflow.md and the cards' lite gates stay one set (OS#591)."""
    named = set(MAKE_CI_TARGET.findall(_doctrine_lite_gate_clause()))
    run = {
        target
        for card in _pre_round_sequence_cards()
        for line in _lite_gate_block(card).splitlines()
        if not NOT_A_COMMAND.match(line)
        for target in MAKE_CI_TARGET.findall(line)
    }
    assert run, "no lite gate runs a `make ci-*` job; the comparison would be vacuous"
    assert named == run, (
        f"pr-workflow.md's lite gate names {sorted(named)}, but the cards' lite gates "
        f"run {sorted(run)}."
    )


#: The instruction to re-run the lite gate on each round's fixes (OS#591): a fix
#: moves a ratchet too, and one first seen in the full gate costs a delta round.
LITE_GATE_RERUN = "**After each round's fixes, run block 0a again**"
DOCTRINE_LITE_GATE_RERUN = "(4) Fix its findings, then run the lite gate again"


def test_the_doctrine_reruns_the_lite_gate_after_each_round() -> None:
    text = PR_WORKFLOW.read_text(encoding="utf-8")
    assert DOCTRINE_LITE_GATE_RERUN in text, (
        "pr-workflow.md's pre-round-1 sequence does not re-run the lite gate on the fixes"
    )


@pytest.mark.parametrize("card", _pre_round_sequence_cards(), ids=_card_id)
def test_the_card_reruns_the_lite_gate_after_each_round(card: Path) -> None:
    """Between the lite gate's block and the first assembly, so it is read in order."""
    review = _review_block(card)
    lite_end = _lite_gate_match(card, review).end()
    assert review.count(LITE_GATE_RERUN) == 1, (
        f"{_card_id(card)} states the lite-gate re-run {review.count(LITE_GATE_RERUN)} "
        f"times in its review block; it belongs once, after the lite gate's block."
    )
    at = review.index(LITE_GATE_RERUN)
    assert lite_end < at < review.index("assemble_review_input.py", lite_end), (
        f"{_card_id(card)} states the lite-gate re-run outside the span between the "
        f"lite gate's block and the review assembly."
    )


#: A command that runs bandit: the tool after the start of a line or a shell
#: separator, bare or by path, behind any env assignment, `uv run` or `cd … &&`.
#: Prose names it in backticks, which this does not match.
BANDIT_COMMAND = re.compile(r"(?:^|[\s;&(])(?:\S*/)?bandit -")


@pytest.mark.parametrize("card", _dev_cards(), ids=_card_id)
def test_every_bandit_command_reads_the_repo_config(card: Path) -> None:
    """Bandit without `-c pyproject.toml` loses the repo's skips and fails on what it accepts."""
    lines = card.read_text(encoding="utf-8").splitlines()
    runs = [
        line.strip()
        for line in lines
        if BANDIT_COMMAND.search(line) and not NOT_A_COMMAND.match(line)
    ]
    bare = [run for run in runs if "-c pyproject.toml" not in run]
    assert not bare, f"{_card_id(card)} runs bandit without its pyproject.toml config: {bare}"


#: Both halves an AG pytest line needs in a worktree (OS#678, OS#945): a stub for
#: SECRET_KEY, the one setting with no default that bench.py does not supply, and
#: bench.py for the worktree's own database pair. Either half alone fails, at
#: settings import or at the first connection.
AG_PYTEST_HALVES = (
    "SECRET_KEY=bench-stub ",
    "scripts/dev/bench.py run -- .venv/bin/python -m pytest",
)
AG_CARDS = [directory / "aigranthelper-dev.md" for directory in (CANONICAL_DIR, DEPLOYED_DIR)]


def _commands(text: str) -> list[str]:
    """Each shell command in ``text``, with its backslash continuations joined."""
    return re.sub(r"\\\n\s*", " ", text).splitlines()


@pytest.mark.parametrize("card", AG_CARDS, ids=_card_id)
def test_every_ag_pytest_line_binds_the_settings_and_the_worktree_bench(card: Path) -> None:
    """A pytest line missing either half runs nothing in a dispatch worktree."""
    text = card.read_text(encoding="utf-8")
    runs = [
        command.strip()
        for command in _commands(text)
        if "-m pytest" in command and not NOT_A_COMMAND.match(command)
    ]
    assert len(runs) >= 2, (
        f"{_card_id(card)} runs pytest {len(runs)} times; the full-suite command and the "
        f"lite gate's touched tests should each run it."
    )
    unbound = [run for run in runs if not all(half in run for half in AG_PYTEST_HALVES)]
    assert not unbound, (
        f"{_card_id(card)} runs pytest without both {AG_PYTEST_HALVES}: {unbound}"
    )


#: A tool the lite gate runs, named as a word. A dispatch worktree has none of
#: them on PATH, so each must be reached through the worktree's own venv
#: (OS#828); a repo's make target names none of them and is never matched.
VENV_TOOL = re.compile(r"\b(?:ruff|pyright|bandit|pytest)\b")

#: The two spellings that reach a tool through the worktree's venv.
VENV_PREFIXES = (".venv/bin/", ".venv/bin/python -m ")

#: A trailing shell comment, which runs nothing.
TRAILING_COMMENT = re.compile(r"\s#.*$")


def _bare_tool_calls(block: str, prefixes: tuple[str, ...] = VENV_PREFIXES) -> list[str]:
    """Each command in ``block`` that calls a gate tool through none of ``prefixes``."""
    bare = []
    for command in _commands(block):
        if NOT_A_COMMAND.match(command):
            continue
        command = TRAILING_COMMENT.sub("", command)
        for tool in VENV_TOOL.finditer(command):
            before = command[: tool.start()]
            if not before.endswith(prefixes):
                bare.append(command.strip())
                break
    return bare


@pytest.mark.parametrize(
    "command",
    [
        "ruff check src/ tests/ || rc=1",
        "ruff format --check src/ tests/ || rc=1",
        "uv run --no-sync ruff check . || rc=1",
        "uv run --no-sync bandit -r apps/ -c pyproject.toml || rc=1",
        "FOO=1 bandit -r src/ -c pyproject.toml || rc=1",
        "cd sub && pyright || rc=1",
        "python -m pytest $tests || rc=1",
        "    .venv/bin/python -m pytest $tests && pytest $tests || rc=1",
        "some/other/bin/ruff check . || rc=1",
    ],
)
def test_a_lite_gate_tool_called_outside_the_venv_is_found(command: str) -> None:
    """The negative fixtures: each spelling a dispatch worktree cannot run is reported."""
    assert _bare_tool_calls(f"rc=0\n{command}\n(exit $rc)\n") == [command.strip()]


@pytest.mark.parametrize(
    "command",
    [
        ".venv/bin/ruff check src/ tests/ || rc=1",
        ".venv/bin/python -m ruff format --check . || rc=1",
        ".venv/bin/bandit -q -r src/ -c pyproject.toml || rc=1",
        "    .venv/bin/python -m pytest $tests || rc=1",
        "GRANTSPIDER_CI_LOCAL_SKIP_DB_READY=1 make ci-boy-scout || rc=1",
        "# Bandit as the full gate's security job runs it, tests/ included",
        '    echo "LITE GATE: the diff touches no test file, so pytest ran nothing"',
        ".venv/bin/ruff check . || rc=1  # ruff on the whole tree",
    ],
)
def test_a_lite_gate_tool_called_through_the_venv_is_not_found(command: str) -> None:
    """A venv path, a make target, a comment or an echo is not a bare call."""
    assert _bare_tool_calls(f"rc=0\n{command}\n(exit $rc)\n") == []


@pytest.mark.parametrize("card", _pre_round_sequence_cards(), ids=_card_id)
def test_the_lite_gate_calls_every_tool_through_the_worktree_venv(card: Path) -> None:
    """A bare tool is not on PATH in a dispatch worktree, so the step goes red (OS#828)."""
    bare = _bare_tool_calls(_lite_gate_block(card))
    assert not bare, (
        f"{_card_id(card)} lite gate calls a tool outside the worktree venv; use "
        f"`.venv/bin/<tool>`, `.venv/bin/python -m <tool>` or the repo's make target: {bare}"
    )


#: Outside the lite gate a card may also give a repo's primary-checkout form,
#: which `uv run` resolves to the project venv; a tool with neither in front of
#: it is looked up on PATH, where a dispatch worktree has none (OS#828).
CARD_TOOL_PREFIXES = (*VENV_PREFIXES, "uv run ", "uv run --no-sync ")

BASH_FENCE = re.compile(r"^```bash\n(?P<code>.*?)^```", re.MULTILINE | re.DOTALL)


def test_a_card_command_outside_any_venv_is_found() -> None:
    """The negative fixture: a bare tool in an ordinary commands block is reported."""
    card = "```bash\nuv run pytest\n.venv/bin/ruff check .\nbandit -r src/\n```\n"
    blocks = [fence.group("code") for fence in BASH_FENCE.finditer(card)]
    assert [_bare_tool_calls(block, CARD_TOOL_PREFIXES) for block in blocks] == [
        ["bandit -r src/"]
    ]


@pytest.mark.parametrize("card", _dev_cards(), ids=_card_id)
def test_no_card_command_looks_a_gate_tool_up_on_path(card: Path) -> None:
    """A commands block that calls a tool bare prints "command not found" in a worktree."""
    bare = [
        call
        for fence in BASH_FENCE.finditer(card.read_text(encoding="utf-8"))
        for call in _bare_tool_calls(fence.group("code"), CARD_TOOL_PREFIXES)
    ]
    assert not bare, (
        f"{_card_id(card)} calls a tool bare, which a dispatch worktree has no PATH entry "
        f"for; use `.venv/bin/<tool>` or the repo's `uv run` form: {bare}"
    )


#: The launch and the wait go through one script, which keys the wait to the
#: worktree and round it launched (OS#864) and sets the variable that keeps the
#: reviewer's mutation loop in the foreground (OS#682; `test_review_run.py`).
REVIEW_RUN = (
    "/home/natha/OverSteward/.venv/bin/python /home/natha/OverSteward/scripts/review/review_run.py "
)
REVIEW_LAUNCH = re.compile(
    re.escape(REVIEW_RUN + "launch --worktree <worktree-path> --primary /home/natha/")
    + r"(?P<repo>[\w-]+) --round 1"
)
REVIEW_WAIT = REVIEW_RUN + "wait --worktree <worktree-path> --round 1"

#: The capture, and the check on it that turns a result with no verdict fence
#: into a blind round: recorded, its scratch copy restored and torn down.
VERDICT_CAPTURE = (
    "jq -r .result <worktree-path>/.review-round-1.json > <worktree-path>/.review-verdict-1.md"
)
VERDICT_CHECK = (
    "/home/natha/OverSteward/.venv/bin/python "
    "/home/natha/OverSteward/scripts/review/check_verdict_capture.py "
    "<worktree-path>/.review-verdict-1.md"
)
#: The relaunch is captured under its own name: the check reads a second blind
#: round from that name, so a relaunch saved over the first capture would be
#: told to relaunch again, without end.
RELAUNCH_CAPTURE = "`.review-verdict-<N>-relaunch.md`"
BLIND_ROUND_RULE = "Any other code stops the pickup"


def _live_commands(text: str) -> list[str]:
    """Each command in ``text`` that runs: continuations joined, spacing closed, comments dropped."""
    return [
        " ".join(command.split())
        for command in _commands(text)
        if not NOT_A_COMMAND.match(command)
    ]


#: A relaunch or a later round is where a wait left on the first launch's flags
#: ends at once, on that launch's finished record (OS#868).
LATER_LAUNCHES = (
    "adding `--relaunch` to the step 3 launch and wait",
    "`--round <N>` on both commands, `.review-round-<N>.json` and `.review-verdict-<N>.md` in the"
    " capture and its check",
)


@pytest.mark.parametrize("card", _dev_cards(), ids=_card_id)
def test_every_dev_card_moves_the_wait_with_each_later_launch(card: Path) -> None:
    prose = _unwrapped(card.read_text(encoding="utf-8"))
    missing = [phrase for phrase in LATER_LAUNCHES if phrase not in prose]
    assert not missing, f"{_card_id(card)} leaves the wait on an earlier launch: {missing}"


@pytest.mark.parametrize("card", _dev_cards(), ids=_card_id)
def test_every_dev_card_launches_waits_and_captures_in_that_order(card: Path) -> None:
    """A hand-written launch leaves no run record, so nothing could tell its end from another's."""
    text = card.read_text(encoding="utf-8")
    commands = _live_commands(text)
    by_hand = [command for command in commands if re.search(r"\bclaude -p\b", command)]
    assert not by_hand, f"{_card_id(card)} launches the reviewer by hand: {by_hand}"
    runs = [command for command in commands if REVIEW_RUN in command]
    assert len(runs) == 2, f"{_card_id(card)} calls review_run.py as {runs}"
    launched = REVIEW_LAUNCH.fullmatch(runs[0])
    assert launched, f"{_card_id(card)} launches the reviewer as {runs[0]!r}"
    assert launched["repo"].lower() == card.name.removesuffix("-dev.md")
    assert runs[1] == REVIEW_WAIT
    assert commands.index(runs[1]) < commands.index(VERDICT_CAPTURE)
    assert "`5` means the reviewer is still running" in _unwrapped(text)
    assert "prints NOT LAUNCHED started nothing" in _unwrapped(text)


@pytest.mark.parametrize("card", _dev_cards(), ids=_card_id)
def test_every_dev_card_checks_the_captured_result_for_a_verdict(card: Path) -> None:
    """A capture nobody checks reads a blind round as an empty verdict."""
    text = card.read_text(encoding="utf-8")
    commands = _live_commands(text)
    captures = [at for at, command in enumerate(commands) if command == VERDICT_CAPTURE]
    assert len(captures) == 1, f"{_card_id(card)} captures the verdict {len(captures)} times"
    checks = [
        at for at, command in enumerate(commands) if "check_verdict_capture.py" in command
    ]
    assert checks, f"{_card_id(card)} never checks the capture (a comment or echo runs nothing)"
    assert [commands[at] for at in checks] == [VERDICT_CHECK], (
        f"{_card_id(card)} checks the capture as {[commands[at] for at in checks]}; the check "
        f"runs once, bare, so nothing after it can hide its exit code: {VERDICT_CHECK!r}"
    )
    assert checks[0] > captures[0], f"{_card_id(card)} checks the capture before writing it"
    prose = _unwrapped(text)
    assert BLIND_ROUND_RULE in prose, (
        f"{_card_id(card)} does not say that every code but a verdict or a first blind "
        f"round stops the pickup."
    )
    assert RELAUNCH_CAPTURE in prose, (
        f"{_card_id(card)} does not capture the relaunch as {RELAUNCH_CAPTURE}, so a "
        f"second blind round would read as a first."
    )


REVIEWER_CARDS = [directory / "adversarial-reviewer.md" for directory in (CANONICAL_DIR, DEPLOYED_DIR)]
FOREGROUND_RULE = "**Run every command in the foreground, the mutation loop included.**"


@pytest.mark.parametrize("card", REVIEWER_CARDS, ids=_card_id)
def test_the_reviewer_runs_its_mutation_loop_in_the_foreground(card: Path) -> None:
    """The variable removes the tool's background parameter; a shell `&` needs the rule."""
    prose = _unwrapped(card.read_text(encoding="utf-8"))
    assert FOREGROUND_RULE in prose, f"{_card_id(card)} lacks the foreground rule (OS#682)"
    assert "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1" in prose, (
        f"{_card_id(card)} does not name the variable its launch sets"
    )


REGISTRY = REPO_ROOT / "registry.yaml"

#: The base branch a card hands the review assembler. A wrong base feeds the
#: reviewer every commit between the two trunks instead of the PR's own diff
#: (OS#547: AG PR #2263's round 1 read 35 merged staging commits).
REVIEW_BASE = re.compile(r"--repo\s+NathanKrupa/[\w.-]+\s+--base\s+origin/([\w./-]+)")

#: The branch a card substitutes into the playbook, which every worktree is
#: branched from and every PR opened against.
PLAYBOOK_BASE = re.compile(r"Substitute `<default-branch>` = `([^`]+)`")


def _registry_branches() -> dict[str, str]:
    """Each registry context id mapped to the branch its work lands on."""
    contexts = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["contexts"]
    return {context["id"]: context["branch"] for context in contexts}


@pytest.mark.parametrize("card", _dev_cards(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_dev_card_bases_its_work_on_the_registry_branch(card: Path) -> None:
    """`registry.yaml`'s `branch` is the base; a card that types its own drifts from it."""
    branches = _registry_branches()
    context_id = card.stem.removesuffix(DEV_CARD_SUFFIX)
    assert context_id in branches, (
        f"{card.parent.name}/{card.name} names no registry context `{context_id}`, so its "
        f"base branch cannot be checked."
    )
    expected = branches[context_id]
    prose = _unwrapped(card.read_text(encoding="utf-8"))
    for role, pattern in (("review base", REVIEW_BASE), ("playbook base", PLAYBOOK_BASE)):
        found = pattern.findall(prose)
        assert found, f"{card.parent.name}/{card.name} states no {role}; the regex has rotted."
        wrong = sorted({branch for branch in found if branch != expected})
        assert not wrong, (
            f"{card.parent.name}/{card.name} sets its {role} to {wrong}, but registry.yaml "
            f"says `{context_id}` work lands on `{expected}`."
        )


#: The mobile-excellent rule (Nathan-law 2026-10-02, OS#548) is stated twice:
#: in the AG dev card for dispatch agents and in a shared reference for live
#: sessions. Its checklist is the bullet list opening at the widths line.
MOBILE_REFERENCE = REPO_ROOT / "shared" / "references" / "mobile-excellence.md"
MOBILE_RULE = re.compile(r"^- \*\*Widths:\*\*.*?(?=\n\n)", re.MULTILINE | re.DOTALL)


def _mobile_rule(document: Path) -> str:
    found = MOBILE_RULE.findall(document.read_text(encoding="utf-8"))
    assert len(found) == 1, f"{document.name} states the mobile rule {len(found)} times, not once"
    return found[0]


def test_the_ag_card_and_live_sessions_read_the_same_mobile_rule() -> None:
    """Two copies of a checklist drift unless something holds them together."""
    card_rule = _mobile_rule(CANONICAL_DIR / "aigranthelper-dev.md")
    assert card_rule == _mobile_rule(MOBILE_REFERENCE), (
        "the mobile-excellent checklist in shared/agents/aigranthelper-dev.md differs from "
        "shared/references/mobile-excellence.md; edit one and copy it to the other."
    )


#: The seeded-row rule (OS#847), promoted from a kaizen cluster of AG PRs. It is
#: one gotcha bullet; each fragment below is a load-bearing part of it, and the
#: citations are the evidence the rule was read from.
SEEDED_ROW_RULE = re.compile(r"^- \*\*A migration-seeded, admin-editable row\b.*$", re.MULTILINE)
SEEDED_ROW_FRAGMENTS = (
    "seeds it from the current code",
    "`--reuse-db`",
    "the migration's own seed function",
    "`update_or_create`",
    "never `create`",
    "by key, never by position",
    "reaches no existing row",
    "#2675",
    "#2727",
    "#2731",
    "#2762",
    "#2771",
    "#2832",
)


def test_the_ag_card_states_the_seeded_row_rule_with_its_mechanism() -> None:
    """A rule nothing an agent reads states is a rule that recurs."""
    found = SEEDED_ROW_RULE.findall((CANONICAL_DIR / "aigranthelper-dev.md").read_text("utf-8"))
    assert len(found) == 1, f"aigranthelper-dev.md states the seeded-row rule {len(found)} times"
    missing = [fragment for fragment in SEEDED_ROW_FRAGMENTS if fragment not in found[0]]
    assert not missing, f"the seeded-row rule in aigranthelper-dev.md lost {missing}"


#: A file the card writes into the worktree, named relative to it. Every such
#: file must be ignored, or the pickup leaves untracked files that a `git add .`
#: would commit and that `worktree_doctor.py teardown` (which never forces)
#: refuses over.
WORKTREE_ARTEFACT = re.compile(r"<worktree-path>/(\.review-[\w.-]+)")


def _worktree_artefacts(card: Path) -> list[str]:
    return sorted(set(WORKTREE_ARTEFACT.findall(card.read_text(encoding="utf-8"))))


def _is_ignored(path: str) -> bool:
    return (
        subprocess.run(
            ["git", "-C", str(REPO_ROOT), "check-ignore", "--quiet", path],
            check=False,
        ).returncode
        == 0
    )


def test_the_oversteward_card_writes_review_artefacts_this_repo_ignores() -> None:
    """The card names the files; the repo's `.gitignore` has to know the same names."""
    artefacts = _worktree_artefacts(CANONICAL_DIR / "oversteward-dev.md")
    assert artefacts, "the card writes nothing into the worktree — the regex has rotted"
    tracked = [name for name in artefacts if not _is_ignored(name)]
    assert not tracked, (
        f"oversteward-dev.md writes {tracked} into the worktree and .gitignore does not "
        f"cover them: they would block teardown and could be committed."
    )


def test_the_reviewer_card_itself_is_deployed_alongside_the_dev_cards() -> None:
    """The cards reference an agent; the agent has to exist where they run."""
    canonical = CANONICAL_DIR / "adversarial-reviewer.md"
    deployed = DEPLOYED_DIR / "adversarial-reviewer.md"
    assert canonical.is_file() and deployed.is_file()


def test_oversteward_card_does_not_deny_the_ci_this_repo_has() -> None:
    """The card's CI-presence claim is checked against this repo, not against a memory."""
    workflows = sorted(WORKFLOW_DIR.glob("*.yml")) + sorted(WORKFLOW_DIR.glob("*.yaml"))
    if not workflows:
        pytest.skip("this repo currently defines no workflows; the claim would be true")
    for card in _card_pair("oversteward-dev.md"):
        offenders = [
            line.strip()
            for line in card.read_text(encoding="utf-8").splitlines()
            if NO_CI_CLAIM.search(line)
        ]
        assert not offenders, (
            f"{card.parent.name}/{card.name} claims OverSteward has no CI, but "
            f"{[w.name for w in workflows]} exist:\n  " + "\n  ".join(offenders)
        )


# A card that names no model inherits the session's. When the session default
# moved to Opus (2026-09-16), that silently promoted every unpinned card and
# demoted nothing — no error, no diff, no way to see it from the card. The pin
# below is what makes a card's model a contract rather than a side effect
# (OS#490).

#: The aliases Claude Code documents for a card's `model:` key.
MODEL_ALIASES = frozenset({"sonnet", "opus", "haiku", "fable", "inherit"})

#: A full model id is accepted wherever an alias is — e.g. `claude-opus-5[1m]`.
MODEL_ID = re.compile(r"^claude-[a-z0-9][a-z0-9.\-]*(?:\[[a-z0-9]+\])?$")

#: Cards whose model is part of the contract, not a preference. `architect`
#: exists only to run on a different model from the session that launches it, so
#: an unpinned `architect` is not a slower planner — it is no planner at all.
#: `enrich-worker`'s cost gate is priced at Sonnet rates (GS#3239), so its model is
#: part of the budget the drain was approved on.
PINNED_MODELS = {"architect": "fable", "watch": "sonnet", "enrich-worker": "sonnet"}

#: Roles that are Opus work by the same rule that puts the dev cards there:
#: reading a repo's doctrine and out-reading the author of a diff.
OPUS_ROLES = ("adversarial-reviewer",)

#: `*-dev` cards are matched as a family rather than listed, so adding a repo
#: cannot quietly add an unpinned card.
DEV_CARD_SUFFIX = "-dev"

_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_MODEL_KEY = re.compile(r"^model:[ \t]*(\S.*?)[ \t]*$", re.MULTILINE)


def _card_model(card: Path) -> str | None:
    """The card's frontmatter `model:` value, or None when it names none.

    Only the frontmatter is read: a card that *discusses* another agent's model
    in its prose has not pinned its own.
    """
    frontmatter = _FRONTMATTER.match(card.read_text(encoding="utf-8"))
    if frontmatter is None:
        return None
    found = _MODEL_KEY.search(frontmatter.group(1))
    return found.group(1) if found else None


def _expected_model(card: Path) -> str | None:
    """The model this card must pin, or None when only the vocabulary binds."""
    if card.stem.endswith(DEV_CARD_SUFFIX) or card.stem in OPUS_ROLES:
        return "opus"
    return PINNED_MODELS.get(card.stem)


def _contractual_model_cards() -> list:
    return [
        pytest.param(card, _expected_model(card), id=f"{card.parent.name}/{card.name}")
        for card in _agent_cards()
        if _expected_model(card) is not None
    ]


def test_every_card_with_a_pinned_model_is_present() -> None:
    """A pin over a card that does not exist passes vacuously — renaming one must go red."""
    present = {card.stem for card in _agent_cards()}
    missing = sorted((set(PINNED_MODELS) | set(OPUS_ROLES)) - present)
    assert not missing, f"pinned but no such card: {missing}"


def test_the_dev_card_family_is_not_empty() -> None:
    """The `*-dev` half of the pin is derived from a glob; an empty glob pins nothing."""
    assert [card for card in _agent_cards() if card.stem.endswith(DEV_CARD_SUFFIX)]


@pytest.mark.parametrize("card", _agent_cards(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_agent_card_names_a_documented_model(card: Path) -> None:
    """An absent `model:` is not a default — it is the session's model, whatever that is."""
    model = _card_model(card)
    assert model is not None, (
        f"{card.parent.name}/{card.name} names no `model:` in its frontmatter, so it "
        f"runs on whatever model the launching session happens to be using."
    )
    assert model in MODEL_ALIASES or MODEL_ID.match(model), (
        f"{card.parent.name}/{card.name} declares `model: {model}`, which is neither a "
        f"documented alias ({', '.join(sorted(MODEL_ALIASES))}) nor a full model id."
    )


@pytest.mark.parametrize(("card", "expected"), _contractual_model_cards())
def test_a_card_whose_model_is_contractual_pins_it(card: Path, expected: str) -> None:
    """Implementation and review run on opus; `architect` plans on fable; `watch` waits on sonnet."""
    assert _card_model(card) == expected, (
        f"{card.parent.name}/{card.name} must pin `model: {expected}` and declares "
        f"`model: {_card_model(card)}`."
    )


# `enrich-worker` runs the enrich-drain claim queue. On GrantSpider's bench
# (GS#3239) a worker under this card dropped a 20-person board roster that the
# same prompt without the card wrote out in full: "do exactly the task" read as
# licence to shorten. The card must say a list is never cut, and it must stay
# short, because the card exists to keep every worker's start-up prefix small
# (OS#603).

ENRICH_WORKER_CARD = CANONICAL_DIR / "enrich-worker.md"

#: Phrases of the completeness rule, matched against the body with whitespace
#: collapsed, so a rewrap does not break the pin but dropping the rule does.
ENRICH_WORKER_COMPLETENESS = (
    "never shorten, summarise or sample a list",
    "a long list is still written in full",
)

#: Non-blank body lines the card may carry; the frontmatter is not counted.
ENRICH_WORKER_MAX_BODY_LINES = 15


def _card_body(card: Path) -> str:
    """The card's text after its frontmatter — what the worker reads as its prompt."""
    text = card.read_text(encoding="utf-8")
    frontmatter = _FRONTMATTER.match(text)
    assert frontmatter is not None, f"{card.name} has no frontmatter"
    return text[frontmatter.end() :]


@pytest.mark.parametrize("phrase", ENRICH_WORKER_COMPLETENESS)
def test_enrich_worker_forbids_shortening_a_list(phrase: str) -> None:
    """The rule lives in the body: the description is not part of the worker's prompt."""
    body = " ".join(_card_body(ENRICH_WORKER_CARD).split()).lower()
    assert phrase in body, f"enrich-worker body lacks the completeness rule: {phrase!r}"


def test_enrich_worker_body_stays_short() -> None:
    """Every line here is paid by every worker the drain launches."""
    lines = [line for line in _card_body(ENRICH_WORKER_CARD).splitlines() if line.strip()]
    assert len(lines) <= ENRICH_WORKER_MAX_BODY_LINES, (
        f"enrich-worker body has {len(lines)} non-blank lines, over the "
        f"{ENRICH_WORKER_MAX_BODY_LINES} it is allowed."
    )


# The estate map renders one slice per repo into `shared/references/estate-map/`,
# deployed to both Claude homes. A dev card whose repo has a slice must send the
# agent to it at scope time, or the agent plans against a map it never saw
# (OS#640). The repo set is read from the map, so a repo that gains its first
# capability makes its card red until the card reads the slice.
SLICE_PATH = "~/.claude/shared/references/estate-map/{repo}.md"


def _slice_repos() -> frozenset[str]:
    from oversteward.estate_map.model import load
    from oversteward.estate_map.render import slice_repos

    return frozenset(slice_repos(load(REPO_ROOT / "estate-map.yaml")))


def _slice_findings(card_name: str, text: str, repos: frozenset[str]) -> list[str]:
    """What a card fails to say about its repo's slice: empty when it reads it at scope time."""
    repo = card_name.removesuffix(".md").removesuffix(DEV_CARD_SUFFIX)
    if repo not in repos:
        return []
    path = SLICE_PATH.format(repo=repo)
    naming = [unit.text for unit in _paragraphs(text) if path in unit.text]
    if not naming:
        return [f"does not name `{path}`"]
    if not any("scope time" in unit for unit in naming):
        return ["does not say to read it at scope time"]
    return []


def test_some_dev_card_has_a_slice_to_read() -> None:
    """The slice guard below is vacuous if no dev card's repo has a slice."""
    repos = _slice_repos()
    assert any(card.stem.removesuffix(DEV_CARD_SUFFIX) in repos for card in _dev_cards())


def test_a_card_that_never_names_its_slice_is_flagged() -> None:
    repos = frozenset({"grantspider"})
    text = "Read the playbook at scope time. See `~/.claude/shared/references/estate-map/x.md`."
    assert _slice_findings("grantspider-dev.md", text, repos) == [
        "does not name `~/.claude/shared/references/estate-map/grantspider.md`"
    ]
    assert _slice_findings("wphelper-dev.md", text, repos) == []


def test_a_card_that_names_its_slice_without_a_time_is_flagged() -> None:
    # "scope time" in another paragraph does not attach to the slice.
    text = (
        "Read the issue at scope time.\n\n"
        "See `~/.claude/shared/references/estate-map/grantspider.md` when convenient."
    )
    assert _slice_findings("grantspider-dev.md", text, frozenset({"grantspider"})) == [
        "does not say to read it at scope time"
    ]


def test_a_card_that_reads_its_slice_at_scope_time_is_clean() -> None:
    text = (
        "At scope time, read\n`~/.claude/shared/references/estate-map/grantspider.md`, "
        "this repo's slice."
    )
    assert _slice_findings("grantspider-dev.md", text, frozenset({"grantspider"})) == []


@pytest.mark.parametrize("card", _dev_cards(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_dev_card_reads_its_repos_estate_map_slice_at_scope_time(card: Path) -> None:
    findings = _slice_findings(card.name, card.read_text(encoding="utf-8"), _slice_repos())
    assert not findings, f"{card.parent.name}/{card.name}: " + "; ".join(findings)


@pytest.mark.parametrize("card", _card_pair("architect.md"), ids=lambda p: p.parent.name)
def test_the_architect_reads_the_full_map_and_the_slices(card: Path) -> None:
    prose = _unwrapped(card.read_text(encoding="utf-8"))
    assert "`estate-map.yaml`" in prose
    assert "~/.claude/shared/references/estate-map/<repo>.md" in prose


#: OS#734. The launching session reads only the card's `description:`, never its
#: body, so the brief contract must be stated there or the card refuses a prose
#: brief after the launch is paid for.
ARCHITECT_BRIEF_FIELDS = ("`task:`", "`repos:`", "`constraints:`", "`output_max_lines:`")

#: The refusal conditions in the body's own words. The description must quote
#: them as the body states them, so the two cannot drift apart.
ARCHITECT_REFUSALS = (
    "`task` is absent or empty",
    "`output_max_lines` is absent",
    "a path in `repos` is not readable",
)


@pytest.mark.parametrize("card", _card_pair("architect.md"), ids=lambda p: p.parent.name)
def test_the_architect_description_states_the_brief_contract(card: Path) -> None:
    text = card.read_text(encoding="utf-8")
    frontmatter = _FRONTMATTER.match(text)
    assert frontmatter is not None, f"{card.name} has no frontmatter"
    description = yaml.safe_load(frontmatter.group(1))["description"]
    assert isinstance(description, str), "description must stay a single YAML scalar"
    body = _unwrapped(text[frontmatter.end() :])
    missing = [field for field in ARCHITECT_BRIEF_FIELDS if field not in description]
    assert not missing, f"architect description does not name brief fields {missing}"
    for refusal in ARCHITECT_REFUSALS:
        assert refusal in body, f"architect body no longer states the refusal {refusal!r}"
        assert refusal in description, f"architect description omits the refusal {refusal!r}"


#: OS#723. Each phrase names the forbidden wait or a sanctioned one; a document
#: that a dispatch agent works from must carry every one of them.
WAIT_DOCTRINE = (
    # The forbidden shape: a sleep built from a timed read on an endless substitution.
    "`read -t N < <(… exec cat /dev/zero …)`",
    "`guard_endless_substitution.py`",
    # The sanctioned waits, each with a deadline.
    "Every wait carries a deadline",
    "review_run.py wait`",
    "the Monitor tool",
    "`timeout N tail --pid=<pid> -f /dev/null`",
    "a loop on its state under `timeout N`",
    # What ended other agents' waits, or never ended (OS#837, OS#864, OS#868, OS#747).
    "Never wait by matching a process name",
    "Never wait on a file's existence alone",
)

DISPATCH_SKILL_DIRS = (
    REPO_ROOT / "shared" / "skills" / "dispatch",
    REPO_ROOT / ".claude" / "skills" / "dispatch",
)
WAIT_DOCTRINE_DOCUMENTS = _dev_cards() + [
    directory / name for directory in DISPATCH_SKILL_DIRS for name in ("SKILL.md", "playbook.md")
]


#: The common spellings of a wait on a process name, or on a file with no
#: deadline. It is a list of known shapes, not a proof that no other wait is
#: unbounded. None may appear where an agent is told what to run, a refusal's
#: advice included: a rule against a shape is inert beside a line prescribing it.
FORBIDDEN_WAIT = re.compile(
    r"\bpgrep\b|\bps\s+[^|\n]*\|\s*grep\b"
    r"|\b(?:until|while)\s+(?:!\s*)?(?:\[|test\b)|until-loop"
)
WAIT_ADVICE = [
    *sorted((REPO_ROOT / "shared" / "agents").glob("*.md")),
    *sorted((REPO_ROOT / "shared" / "skills").rglob("*.md")),
    *sorted((REPO_ROOT / "shared" / "references").glob("*.md")),
    *sorted((REPO_ROOT / ".claude" / "skills").rglob("*.md")),
    REPO_ROOT / "shared" / "scripts" / "dev" / "guard_endless_substitution.py",
]


@pytest.mark.parametrize(
    "text",
    [
        'while pgrep -f "make verify"; do sleep 5; done',
        "while ps aux | grep -q reviewer; do sleep 5; done",
        "until [ -f $W/.review-round-1.rc ]; do sleep 20; done",
        "while [ ! -f $W/x.done ]; do sleep 20; done",
        "while ! test -f $W/x.done; do sleep 20; done",
        "a `run_in_background` until-loop with `sleep` inside it",
    ],
)
def test_the_waits_that_leaked_are_found(text: str) -> None:
    assert FORBIDDEN_WAIT.search(text)


@pytest.mark.parametrize("document", WAIT_ADVICE, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_no_document_prescribes_a_wait_on_a_process_name_or_a_bare_file(document: Path) -> None:
    text = document.read_text(encoding="utf-8")
    assert not FORBIDDEN_WAIT.findall(text), f"{document.name} still shows a forbidden wait"


def test_the_wait_doctrine_has_documents_to_check() -> None:
    """A parametrized guard over an empty list passes vacuously."""
    assert len(WAIT_DOCTRINE_DOCUMENTS) > len(_dev_cards())
    assert all(path.is_file() for path in WAIT_DOCTRINE_DOCUMENTS)


@pytest.mark.parametrize("document", WAIT_DOCTRINE_DOCUMENTS, ids=_card_id)
def test_every_dispatch_document_forbids_the_endless_wait_and_names_the_sanctioned_ones(
    document: Path,
) -> None:
    prose = _unwrapped(document.read_text(encoding="utf-8"))
    missing = [phrase for phrase in WAIT_DOCTRINE if phrase not in prose]
    assert not missing, (
        f"{_card_id(document)} does not carry the wait doctrine: {missing}. A wait "
        f"built from `read -t` on an endless substitution leaks a spinning process per call."
    )
