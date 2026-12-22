#!/usr/bin/env python3
# ABOUTME: Keep dev-machine checkouts current with origin — auto-unshallow, ff-only, loud-skip on drift.
# ABOUTME: Registry-driven; pure plan_sync split from injected git IO so the decision logic is unit-tested.
"""Bring every managed local checkout up to origin's default branch — safely.

The dev machine's checkouts drift from the "official" state two ways: they fall
*behind* as PRs merge, and a *shallow* clone can fake a huge bogus divergence
(aigranthelper showed "756 ahead" that was really 0 ahead / 39 behind; the cure
was ``git fetch --unshallow`` then a fast-forward). Plus a stale ``origin/HEAD``
can point at a retired default branch.

This tool reads ``registry.yaml`` and, for each context with a ``local_path``
git checkout, heals ``origin/HEAD``, unshallows a shallow clone, and **only when
provably safe** moves the target branch to its remote. Anything risky — a
tracked change, a feature branch checked out, or real local commits — is left
untouched and reported with how far behind it is.

It moves a branch in two ways only, and never runs ``checkout``, ``switch``,
``pull`` or a force:

- ``git merge --ff-only`` when the branch is behind. Untracked files do not block
  it: git refuses a merge that would overwrite one, changing nothing, and that
  refusal is reported as ``collision``.
- ``git reset --hard`` when the branch is ahead of its remote but every commit on
  it is published on some remote ref. A hard reset may overwrite an untracked
  file the target carries, so any untracked file turns this repair into a skip.

Git overwrites an *ignored* file in either move without a word, so this tool
makes its own check before each (``_ignored_in_the_way``): an ignored file where
the target adds a path is a ``collision`` too, and the branch does not move. A
dry run plans the move without that check.

A fetch that failed is ``unfetched``: ahead and behind would be measured against
an old remote ref, so nothing is decided from them.

The pure decision (``plan_sync``) is split from the git IO so the logic is
unit-tested without a real repo or network, mirroring
``scripts/dispatch/dispatch_watchdog.py``.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import yaml

REGISTRY_PATH = Path(__file__).resolve().parent.parent.parent / "registry.yaml"
_GIT_TIMEOUT_S = 300
#: File names a collision prints before it counts the rest.
_NAMED_FILES = 5

Runner = Callable[..., subprocess.CompletedProcess]


@dataclass(frozen=True)
class RepoState:
    """Observed state of one checkout. Counts are only trusted when not shallow."""

    repo_id: str
    present: bool
    shallow: bool
    current_branch: str
    target_branch: str
    ahead: int
    behind: int
    #: Tracked changes: staged, unstaged or unmerged. They block every action.
    dirty: int
    #: Commits on the current branch reachable from NO remote ref. Zero means
    #: everything here is published somewhere, so resetting to the target's
    #: remote cannot lose work — which is what makes strand repair automatic.
    unpushed: int = 0
    #: Untracked entries (a wholly untracked directory counts once). They block
    #: the reset repair alone.
    untracked: int = 0
    #: The first local read that failed and why, empty when all worked. The field
    #: it feeds then holds a default, not a measurement.
    unread: str = ""
    #: Why ``git fetch`` failed, empty when it worked. ``ahead``, ``behind`` and
    #: ``unpushed`` then describe a remote ref of unknown age.
    fetch_error: str = ""

    @property
    def on_target(self) -> bool:
        return bool(self.target_branch) and self.current_branch == self.target_branch


#: Actions that mean "I could not look at this checkout at all". They are kept
#: as distinct action values rather than being recognised by their reason text:
#: classifying an outcome by string-matching its prose is precisely how a
#: could-not-look gets filed as a deliberate skip (OS#384).
ACTION_ABSENT = "absent"
ACTION_UNREADABLE = "unreadable"
ACTION_UNFETCHED = "unfetched"
_BLIND_ACTIONS = frozenset({ACTION_ABSENT, ACTION_UNREADABLE, ACTION_UNFETCHED})

#: Outcomes of an action that was planned and refused: an incoming commit would
#: overwrite an untracked or ignored file, or git failed for another reason.
ACTION_COLLISION = "collision"
ACTION_FAILED = "failed"
#: Git's words for the first: a file in the way, or a directory holding one.
_COLLISION_REFUSALS = (
    "untracked working tree files would be",
    "directories would lose untracked files",
)
_REFUSED_ACTIONS = frozenset({ACTION_COLLISION, ACTION_FAILED})

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_COULD_NOT_LOOK = 2


@dataclass(frozen=True)
class SyncPlan:
    """The decided action for one repo and the reason, for the report."""

    repo_id: str
    action: str  # see the ACTION_* constants
    reason: str


def _skip(state: RepoState, reason: str) -> SyncPlan:
    """A skip that also says how far behind it leaves the checkout, where that is known."""
    if state.behind > 0 and not state.shallow:
        reason += f"; {state.behind} behind origin/{state.target_branch}"
    return SyncPlan(state.repo_id, "skip", reason)


def plan_sync(state: RepoState) -> SyncPlan:
    """Decide the safe action from a repo's state.

    Order matters: the gates that are reliable even on a shallow clone (missing
    checkout, failed fetch, failed local read, tracked changes, wrong branch) come
    first; then a shallow clone is sent to unshallow-then-ff because its ahead/behind
    counts can't be trusted yet; only on a full clone do we act on the ahead/behind
    counts.
    """
    rid = state.repo_id
    if not state.present:
        return SyncPlan(rid, ACTION_ABSENT, "no local checkout")
    if not state.target_branch:
        return SyncPlan(rid, ACTION_UNREADABLE, "could not determine origin default branch")
    if state.fetch_error:
        return SyncPlan(
            rid,
            ACTION_UNFETCHED,
            f"git fetch of origin/{state.target_branch} failed: {state.fetch_error}",
        )
    if state.unread:
        return SyncPlan(rid, ACTION_UNREADABLE, state.unread)
    if state.dirty > 0:
        return _skip(state, f"{state.dirty} uncommitted change(s) — left untouched")
    if not state.on_target:
        return _skip(state, f"on '{state.current_branch}', not target '{state.target_branch}'")
    if state.shallow:
        return SyncPlan(rid, "unshallow_ff", "shallow clone → unshallow + fast-forward")
    if state.ahead > 0:
        # Ahead of its own remote with nothing unique: the branch was moved onto
        # a foreign tip (a hygiene ``pull`` aimed at the wrong ref does exactly
        # this) and every commit it carries is published elsewhere. Resetting is
        # lossless for commits, so it needs no human. Unique work does, and so
        # does an untracked file: a hard reset may overwrite it.
        if state.unpushed == 0:
            if state.untracked > 0:
                return _skip(
                    state,
                    f"{state.ahead} ahead, all published, but a reset could overwrite "
                    f"{state.untracked} untracked file(s) — manual reconcile",
                )
            return SyncPlan(
                rid,
                "reset",
                f"{state.ahead} ahead but no unpushed commits — lossless reset to origin/{state.target_branch}",
            )
        return _skip(state, f"{state.unpushed} unpushed commit(s) — manual reconcile")
    if state.behind > 0:
        return SyncPlan(rid, "ff", f"{state.behind} behind → fast-forward")
    return SyncPlan(rid, "current", "already current")


def _git(runner: Runner, path: str, *args: str) -> subprocess.CompletedProcess:
    """Run one git command. One that outlives the timeout is a failed command."""
    argv = ["git", "-C", path, *args]
    try:
        # LC_ALL=C: _fast_forward reads git's refusal text, which git translates.
        # The decoding is explicit because ``-z`` prints file names as raw bytes.
        return runner(
            argv,
            capture_output=True,
            encoding="utf-8",
            errors="backslashreplace",
            timeout=_GIT_TIMEOUT_S,
            env={**os.environ, "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", f"timed out after {_GIT_TIMEOUT_S}s")


def _ok(result: subprocess.CompletedProcess) -> bool:
    return getattr(result, "returncode", 1) == 0


def _why(result: subprocess.CompletedProcess) -> str:
    """The first line git printed on a failure; the lines after it are advice."""
    lines = result.stderr.strip().splitlines()
    return lines[0] if lines else f"exit {result.returncode}, no reason given"


def gather_state(
    repo_id: str, path: str, *, runner: Runner = subprocess.run, primary_branch: str = ""
) -> RepoState:
    """Probe a checkout's state via git. ``runner`` is injected for testing.

    Heals ``origin/HEAD`` (``remote set-head --auto``) before reading the default
    branch, and fetches so ahead/behind are measured against a fresh remote.

    ``primary_branch`` (registry ``primary_branch``) wins over ``origin/HEAD``.
    The two differ wherever a checkout deliberately tracks the branch production
    runs rather than the repo's integration default — grantspider defaults to
    ``staging`` but its primary checkout must sit on ``main``, because
    ``db migrate-prod run`` refuses anywhere else. Inferring the target from
    ``origin/HEAD`` there makes the tool skip the very checkout it should tend.
    """
    absent = RepoState(repo_id, False, False, "", "", 0, 0, 0)
    if not Path(path, ".git").exists():
        return absent

    depth = _git(runner, path, "rev-parse", "--is-shallow-repository")
    shallow = depth.stdout.strip() == "true"
    branch = _git(runner, path, "rev-parse", "--abbrev-ref", "HEAD")
    current = branch.stdout.strip()

    _git(runner, path, "remote", "set-head", "origin", "--auto")
    head = _git(runner, path, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    default = primary_branch or (head.stdout.strip().removeprefix("origin/") if _ok(head) else "")
    if not default:
        return RepoState(repo_id, True, shallow, current, "", 0, 0, 0)

    fetch = _git(runner, path, "fetch", "origin", default)
    # The mode is explicit because ``status.showUntrackedFiles=no`` would hide
    # untracked files from the reset gate.
    status = _git(runner, path, "status", "--porcelain", "--untracked-files=normal")
    entries = [ln for ln in status.stdout.splitlines() if ln]
    untracked = sum(ln.startswith("?? ") for ln in entries)
    dirty = len(entries) - untracked
    counts = _git(runner, path, "rev-list", "--left-right", "--count", f"{current}...origin/{default}")
    ahead, behind = _parse_counts(counts.stdout)
    # Commits here that no remote ref carries. ``--not --remotes`` subtracts
    # every origin branch, not just this one's — a branch stranded onto another
    # branch's tip therefore scores zero, which is exactly the lossless case.
    unpushed_out = _git(runner, path, "rev-list", "--count", current, "--not", "--remotes")
    unpushed = int(unpushed_out.stdout.strip() or 0) if _ok(unpushed_out) else ahead
    # A failed unpushed count needs no entry: it falls back to ``ahead``, which skips.
    reads = {
        "git rev-parse --is-shallow-repository": depth,
        "git rev-parse --abbrev-ref": branch,
        "git status": status,
        "git rev-list --left-right": counts,
    }
    unread = [f"{name} failed: {_why(read)}" for name, read in reads.items() if not _ok(read)]
    return RepoState(
        repo_id, True, shallow, current, default, ahead, behind, dirty, unpushed, untracked,
        unread=unread[0] if unread else "", fetch_error="" if _ok(fetch) else _why(fetch),
    )


def _parse_counts(stdout: str) -> tuple[int, int]:
    """Parse ``git rev-list --left-right --count`` output ('<ahead>\\t<behind>')."""
    parts = stdout.split()
    if len(parts) != 2:
        return (0, 0)
    try:
        return (int(parts[0]), int(parts[1]))
    except ValueError:
        return (0, 0)


def apply_plan(
    plan: SyncPlan, path: str, *, runner: Runner = subprocess.run, target_branch: str
) -> tuple[str, str]:
    """Carry out a plan's git action. Returns (outcome, note).

    The outcome is the plan's own action when it happened, ``ACTION_COLLISION``
    or ``ACTION_FAILED`` when it was refused, and ``ACTION_UNREADABLE`` when the
    check for ignored files in the way could not be made.

    ``target_branch`` is passed in rather than re-resolved here: this function
    must act on the branch :func:`plan_sync` actually validated. Re-reading
    ``origin/HEAD`` at apply time let it operate on a branch nothing had
    checked — the same wrong-ref shape that strands a trunk branch.
    """
    if plan.action == "ff":
        refusal, note = _fast_forward(path, runner, target_branch)
        return (refusal or plan.action, note)
    if plan.action == "unshallow_ff":
        unshallow = _git(runner, path, "fetch", "--unshallow")
        if not _ok(unshallow):
            return (ACTION_FAILED, f"unshallow failed: {_why(unshallow)}")
        refusal, note = _fast_forward(path, runner, target_branch)
        return (refusal or plan.action, note)
    if plan.action == "reset":
        refusal, note = _reset_to_remote(path, runner, target_branch)
        return (refusal or plan.action, note)
    return (plan.action, plan.reason)


def _parents(path: str) -> set[str]:
    return {str(parent) for parent in PurePosixPath(path).parents} - {"."}


def _ignored_in_the_way(path: str, runner: Runner, branch: str) -> tuple[str, str]:
    """Find ignored files that moving HEAD to the remote branch would destroy.

    Returns (refusal, note), the refusal empty when none is in the way. An ignored
    file is lost when an added file takes its path, when an added file replaces a
    directory above it, or when it stands where an added file needs a directory.

    Git lists a nested repository or worktree as its directory alone and never
    names the files inside, so an added path anywhere under one is refused.
    """
    diff = _git(
        runner, path, "diff-tree", "-r", "-z", "--name-only", "--no-renames",
        "--diff-filter=A", "HEAD", f"origin/{branch}",
    )
    if not _ok(diff):
        return (ACTION_UNREADABLE, f"could not list the incoming files: {_why(diff)}")
    added = {name for name in diff.stdout.split("\0") if name}
    if not added:
        return ("", "")
    taken = added.union(*map(_parents, added))
    for kind, ignored_only in (("ignored", ["--ignored"]), ("nested repository", [])):
        listing = _git(
            runner, path, "ls-files", "-z", "--others", "--exclude-standard", *ignored_only
        )
        if not _ok(listing):
            return (ACTION_UNREADABLE, f"could not list the {kind} files: {_why(listing)}")
        # Only a nested repository ends in a slash. The second listing is read for
        # those alone: git itself refuses to overwrite its other files.
        names = [
            name.rstrip("/")
            for name in listing.stdout.split("\0")
            if name and (ignored_only or name.endswith("/"))
        ]
        lost = [name for name in names if name in taken or added & _parents(name)]
        if lost:
            return (ACTION_COLLISION, _collision_note(kind, lost))
    return ("", "")


def _collision_note(kind: str, files: Sequence[str]) -> str:
    shown = ", ".join(files[:_NAMED_FILES])
    if len(files) > _NAMED_FILES:
        shown += f" and {len(files) - _NAMED_FILES} more"
    return (
        f"an incoming commit would overwrite {kind} {shown} — nothing changed; "
        "move them aside"
    )


def _fast_forward(path: str, runner: Runner, branch: str) -> tuple[str, str]:
    """Advance the checked-out branch to its remote, without ``git pull``.

    ``git pull <remote> <ref>`` merges into whatever is checked out regardless
    of what it is named, so a wrong ``<ref>`` silently rewrites a trunk branch.
    ``merge --ff-only origin/<branch>`` names the destination explicitly and
    cannot do that; ``gather_state`` has already fetched. Returns (refusal,
    note), the refusal empty when git did as asked.
    """
    refusal, note = _ignored_in_the_way(path, runner, branch)
    if refusal:
        return (refusal, note)
    merge = _git(runner, path, "merge", "--ff-only", f"origin/{branch}")
    if _ok(merge):
        return ("", f"fast-forwarded to origin/{branch}")
    lines = merge.stderr.strip().splitlines()
    if any(refusal in merge.stderr for refusal in _COLLISION_REFUSALS):
        # Git lists the paths one per line, each indented by a tab.
        files = [ln.strip() for ln in lines if ln.startswith("\t")]
        return (ACTION_COLLISION, _collision_note("untracked", files))
    return (ACTION_FAILED, f"ff-only merge failed: {lines[-1] if lines else 'unknown'}")


def _reset_to_remote(path: str, runner: Runner, branch: str) -> tuple[str, str]:
    """Move a diverged-but-fully-published branch back onto its remote.

    Only reached when no tracked change and no untracked file is present and no
    commit here is missing from every remote. Returns as ``_fast_forward`` does.
    """
    refusal, note = _ignored_in_the_way(path, runner, branch)
    if refusal:
        return (refusal, note)
    reset = _git(runner, path, "reset", "--hard", f"origin/{branch}")
    if _ok(reset):
        return ("", f"reset to origin/{branch} (was diverged, nothing unpushed)")
    tail = reset.stderr.strip().splitlines()
    return (ACTION_FAILED, f"reset failed: {tail[-1] if tail else 'unknown'}")


def _local_paths() -> list[tuple[str, str, str]]:
    """(id, checkout path, declared primary branch) for every managed checkout."""
    data = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))
    return [
        (ctx["id"], ctx["local_path"], ctx.get("primary_branch", ""))
        for ctx in data.get("contexts", [])
        if ctx.get("local_path")
    ]


def sync_one(
    repo_id: str,
    path: str,
    *,
    apply: bool,
    primary_branch: str = "",
    runner: Runner = subprocess.run,
) -> tuple[SyncPlan, str]:
    """Plan one checkout and, when applying, act. The plan returned carries the outcome."""
    state = gather_state(repo_id, path, runner=runner, primary_branch=primary_branch)
    plan = plan_sync(state)
    if not apply or plan.action not in ("ff", "unshallow_ff", "reset"):
        return (plan, plan.reason)
    outcome, note = apply_plan(plan, path, runner=runner, target_branch=state.target_branch)
    return (SyncPlan(repo_id, outcome, note), note)


def sync_all(
    *,
    apply: bool,
    only: Sequence[str] | None = None,
    checkouts: Sequence[tuple[str, str, str]] | None = None,
) -> list[tuple[SyncPlan, str]]:
    """Plan (and optionally apply) a sync for every managed checkout.

    ``checkouts`` holds (id, path, primary branch) rows, the registry's by default.
    """
    results: list[tuple[SyncPlan, str]] = []
    for repo_id, path, primary in _local_paths() if checkouts is None else checkouts:
        if only and repo_id not in only:
            continue
        results.append(sync_one(repo_id, path, apply=apply, primary_branch=primary))
    return results


def _render(results: list[tuple[SyncPlan, str]], *, apply: bool) -> str:
    header = "Applied" if apply else "DRY-RUN (no writes)"
    lines = [f"== sync_repos [{header}] =="]
    for plan, note in results:
        lines.append(f"  {plan.repo_id:16} {plan.action:13} {note}")
    return "\n".join(lines)


def exit_code_for(plans: list[SyncPlan]) -> int:
    """0 when every checkout was measured, 1 when a planned action was refused, by
    git or by this tool's own check, 2 when any could not be looked at. 2 outranks 1.

    The deliberate skips — tracked changes, unpushed commits, off-target branch — are
    *measured answers* and stay green. Reddening the nightly timer for those
    would make it fire every time a developer had uncommitted work, and a
    monitor that cries wolf gets muted, which is the failure this exists to
    prevent rather than cause.

    An empty result is could-not-look too: sixteen configured contexts and none
    visited is the false green itself, not a clean estate.
    """
    if not plans:
        return EXIT_COULD_NOT_LOOK
    if any(plan.action in _BLIND_ACTIONS for plan in plans):
        return EXIT_COULD_NOT_LOOK
    if any(plan.action in _REFUSED_ACTIONS for plan in plans):
        return EXIT_REFUSED
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Keep managed checkouts current with origin (auto-unshallow, ff-only, loud-skip)."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="report only; make no changes"
    )
    parser.add_argument(
        "--only", nargs="*", default=None, help="limit to these repo ids"
    )
    args = parser.parse_args(argv)

    results = sync_all(apply=not args.dry_run, only=args.only)
    print(_render(results, apply=not args.dry_run))

    plans = [plan for plan, _ in results]
    code = exit_code_for(plans)
    if code == EXIT_COULD_NOT_LOOK:
        blind = [p for p in plans if p.action in _BLIND_ACTIONS]
        if blind:
            for plan in blind:
                print(
                    f"  sync_repos: COULD NOT LOOK — {plan.repo_id}: {plan.reason}",
                    file=sys.stderr,
                )
        else:
            print(
                "  sync_repos: COULD NOT LOOK — no checkouts were visited at all.",
                file=sys.stderr,
            )
    return code


if __name__ == "__main__":
    sys.exit(main())
