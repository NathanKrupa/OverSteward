# ABOUTME: The backlog triage workflow verifies every close, buckets every issue, and refuses a cut worklist.
# ABOUTME: Runs the shipped file under node with every agent stubbed; no model, no GitHub and no cost.

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parents[2] / ".claude/workflows/backlog-staleness-triage.js"
RUNNER = Path(__file__).with_name("run_workflow.mjs")
REPO = "demo"
CUTOFF = "2026-03-01"
BUCKETS = ("errors", "closeConfirmed", "closeDisputed", "rescope", "prioritize", "keep")
FAILS = {"__throw": "synthetic failure"}


def _judged(verdict: str, action: str, *, gem: bool = False) -> dict:
    return {
        "verdict": verdict,
        "recommended_action": action,
        "is_gem": gem,
        "confidence": "high",
        "value": "medium",
        "rationale": "synthetic",
        "evidence": "synthetic",
    }


def _worklist(count: int, **changes) -> dict:
    issues = [{"number": n, "title": f"issue {n}"} for n in range(1, count + 1)]
    return {"fetched": count, "matched": count, "issues": issues} | changes


def _run(replies: dict, repos: tuple[str, ...] = (REPO,), dropped: tuple[int, ...] = ()) -> dict:
    """Run the workflow with ``replies`` by agent label; the baselines answer by themselves."""
    baselines = {f"baseline:{repo}": f"what {repo} has built" for repo in repos}
    request = {
        "path": str(WORKFLOW),
        "args": {"repos": list(repos), "cutoff": CUTOFF},
        "replies": baselines | replies,
        "dropped": list(dropped),
    }
    done = subprocess.run(
        ["node", str(RUNNER)], input=json.dumps(request), capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _triage(classified: list, verdicts: dict[int, object] | None = None) -> dict:
    """Triage one repo whose issue *n* was judged ``classified[n - 1]``; it must finish."""
    replies = {f"worklist:{REPO}": _worklist(len(classified))}
    replies |= {f"classify:{REPO}#{n}": reply for n, reply in enumerate(classified, 1)}
    replies |= {f"verify:{REPO}#{n}": reply for n, reply in (verdicts or {}).items()}
    run = _run(replies)
    assert run["error"] is None
    return run


def _placed(run: dict) -> dict[str, list[int]]:
    return {name: [r["number"] for r in run["result"].get(name, [])] for name in BUCKETS}


def _verified(run: dict) -> list[str]:
    return [call["label"] for call in run["calls"] if call["label"].startswith("verify:")]


AGREES = {"agrees_close": True, "reason": "synthetic"}
DISAGREES = {"agrees_close": False, "reason": "synthetic"}


# --- every close is verified ------------------------------------------------


@pytest.mark.parametrize("verdict", ["PARTIAL", "STILL_VALID", "NEEDS_RESCOPE", "REDUNDANT", "OVERTAKEN"])
def test_a_close_recommendation_is_verified_whatever_the_verdict(verdict) -> None:
    run = _triage([_judged(verdict, "CLOSE"), _judged(verdict, "CLOSE")], {1: AGREES, 2: DISAGREES})

    assert _verified(run) == [f"verify:{REPO}#1", f"verify:{REPO}#2"]
    assert _placed(run)["closeConfirmed"] == [1]
    assert _placed(run)["closeDisputed"] == [2]


@pytest.mark.parametrize("reply", [FAILS, None], ids=["it threw", "it returned nothing"])
def test_a_close_whose_verifier_failed_is_not_confirmed(reply) -> None:
    run = _triage([_judged("PARTIAL", "CLOSE")], {1: reply})

    assert _placed(run)["closeConfirmed"] == []
    assert _placed(run)["closeDisputed"] == [1]


def test_nothing_but_a_close_is_verified() -> None:
    run = _triage([_judged("REDUNDANT", a) for a in ("KEEP", "RESCOPE", "PRIORITIZE")])

    assert _verified(run) == []


# --- an issue nothing judged ------------------------------------------------


@pytest.mark.parametrize("reply", [FAILS, None], ids=["it threw", "it returned nothing"])
def test_a_classifier_failure_is_an_error_and_not_a_keep(reply) -> None:
    run = _triage([reply, _judged("STILL_VALID", "KEEP")])

    assert _placed(run) == dict.fromkeys(BUCKETS, []) | {"errors": [1], "keep": [2]}
    [error] = run["result"]["errors"]
    assert error["recommended_action"] is None
    assert error["rationale"].startswith("classifier ")
    assert "1 ERRORS (not judged)" in run["logs"][-1]


def test_an_issue_the_pipeline_dropped_is_an_error_and_still_counted() -> None:
    kept = _judged("STILL_VALID", "KEEP")
    replies = {f"worklist:{REPO}": _worklist(2)} | {f"classify:{REPO}#{n}": kept for n in (1, 2)}
    run = _run(replies, dropped=(0,))

    assert run["error"] is None
    assert _placed(run)["errors"] == [1]
    assert run["result"]["total"] == 2


def test_an_action_outside_the_vocabulary_is_an_error() -> None:
    run = _triage([_judged("STILL_VALID", "LATER")])

    assert _placed(run)["errors"] == [1]


# --- every issue is in exactly one bucket -----------------------------------


def test_every_verdict_and_action_lands_in_exactly_one_bucket() -> None:
    verdicts = ("STILL_VALID", "REDUNDANT", "PARTIAL", "OVERTAKEN", "NEEDS_RESCOPE")
    actions = ("CLOSE", "KEEP", "RESCOPE", "PRIORITIZE")
    items = [_judged(v, a, gem=g) for v in verdicts for a in actions for g in (False, True)]
    closes = {n: AGREES for n, item in enumerate(items, 1) if item["recommended_action"] == "CLOSE"}
    run = _triage(items, closes)

    everywhere = [number for numbers in _placed(run).values() for number in numbers]
    assert sorted(everywhere) == list(range(1, len(items) + 1))
    assert run["result"]["total"] == len(items)


@pytest.mark.parametrize("verdict", ["STILL_VALID", "PARTIAL"])
def test_the_bucket_follows_the_action(verdict) -> None:
    run = _triage([_judged(verdict, a) for a in ("RESCOPE", "PRIORITIZE", "KEEP")])

    assert _placed(run) == dict.fromkeys(BUCKETS, []) | {"rescope": [1], "prioritize": [2], "keep": [3]}


def test_gems_are_seen_in_whatever_bucket_they_are() -> None:
    run = _triage(
        [
            _judged("PARTIAL", "RESCOPE", gem=True),
            _judged("STILL_VALID", "KEEP", gem=True),
            _judged("STILL_VALID", "PRIORITIZE"),
            _judged("STILL_VALID", "KEEP"),
        ]
    )

    assert [r["number"] for r in run["result"]["gems"]] == [1, 2, 3]


# --- a worklist that is not whole -------------------------------------------


def _limit() -> int:
    command = _worklist_command()
    return int(re.search(r"--limit (\d+)", command).group(1))


def _worklist_command() -> str:
    """The ``gh`` command the worklist agent is told to run, as it is told it."""
    prompt = next(c["prompt"] for c in _run({f"worklist:{REPO}": _worklist(0)})["calls"]
                  if c["label"].startswith("worklist:"))
    return re.search(r"`(gh issue list .*?)`", prompt, re.S).group(1)


@pytest.mark.parametrize(
    "worklist, reason",
    [
        (lambda: _worklist(2, fetched=_limit()), "filled its limit"),
        (lambda: _worklist(2, matched=3), "3 matched"),
        (lambda: _worklist(2, matched=2, issues=[{"number": 1, "title": "a"}] * 2), "1 distinct"),
        (lambda: _worklist(1, matched=1, issues=[{"number": 1, "title": "a"}] * 2), "of 2 listed"),
        (lambda: None, "could not be read"),
        (lambda: FAILS, "could not be read"),
    ],
    ids=["it filled its limit", "an issue was left out", "one listed twice for another", "one listed twice", "nothing", "it threw"],
)
def test_a_worklist_not_shown_to_be_whole_stops_the_run_before_it_spends(worklist, reason) -> None:
    replies = {f"worklist:{REPO}": worklist(), "worklist:other": _worklist(1)}
    run = _run(replies, repos=("other", REPO))

    assert run["error"] is not None, "it triaged a list that is not whole"
    assert run["error"].startswith(f"{REPO}: ")
    assert reason in run["error"]
    assert {call["label"].split(":")[0] for call in run["calls"]} == {"worklist"}


@pytest.mark.parametrize("baseline", [FAILS, None, " \n"], ids=["it threw", "nothing", "blank"])
def test_a_repo_with_no_baseline_stops_the_run_before_anything_is_judged(baseline) -> None:
    replies = {f"worklist:{REPO}": _worklist(1), "worklist:other": _worklist(1)}
    run = _run(replies | {f"baseline:{REPO}": baseline}, repos=("other", REPO))

    assert run["error"] is not None, "it judged issues against an empty baseline"
    assert run["error"].startswith(f"{REPO}: ")
    assert "baseline" in run["error"]
    assert {call["label"].split(":")[0] for call in run["calls"]} == {"worklist", "baseline"}


def test_an_empty_backlog_is_a_whole_worklist() -> None:
    run = _triage([])

    assert run["result"]["total"] == 0


def test_the_list_command_counts_what_it_fetched_and_filters_after() -> None:
    """The command's own jq filter, run on a synthetic list: the cutoff day itself is excluded."""
    listed = [
        {"number": 3, "title": "newer", "createdAt": "2026-04-01T00:00:00Z"},
        {"number": 2, "title": "on the day", "createdAt": f"{CUTOFF}T00:00:00Z"},
        {"number": 1, "title": "older", "createdAt": "2026-02-28T23:59:59Z"},
    ]
    jq_filter = re.search(r"--jq '([^']+)'", _worklist_command()).group(1)
    done = subprocess.run(
        ["jq", "-c", jq_filter], input=json.dumps(listed), capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr

    assert json.loads(done.stdout) == {
        "fetched": 3, "matched": 1, "issues": [{"number": 1, "title": "older"}]
    }


def test_two_repos_are_triaged_against_their_own_lists_and_baselines() -> None:
    replies = {"worklist:one": _worklist(1), "worklist:two": _worklist(2)}
    labels = ("classify:one#1", "classify:two#1", "classify:two#2")
    run = _run(replies | dict.fromkeys(labels, _judged("STILL_VALID", "KEEP")), repos=("one", "two"))

    assert [(r["repo"], r["number"]) for r in run["result"]["all"]] == [("one", 1), ("two", 1), ("two", 2)]
    for call in run["calls"]:
        if call["label"].startswith("classify:"):
            repo = call["label"].removeprefix("classify:").split("#")[0]
            assert f"what {repo} has built" in call["prompt"]
