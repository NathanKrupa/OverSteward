# ABOUTME: Lists what a worktree holds, ignored paths included, and what changed between two listings.
# ABOUTME: The review launcher takes one either side of the reviewer, so nothing left behind goes unnamed.

"""What a reviewer left in the author's worktree (OS#460).

The reviewer works in ``<worktree>.review`` and must leave the author's own tree
as it found it. One left a ``.env`` link into the primary checkout there. The
name is ignored, so ``git status`` never showed it, and five of the author's
tests went red for an hour.

A difference is **reported, never refused**. The author's own tools may write in
the tree while a review runs, and nothing here can tell whose write it was. So
that the report stays worth reading:

- the review's own files (:data:`REVIEW_FILES`) and tool caches are left out;
- an ignored path is compared by what it is and where a link points, not by its
  bytes, since tools rewrite their own ignored files;
- a directory git lists whole (``node_modules/``) is one entry, so a file added
  inside an untracked or ignored directory that was already there is not seen.

The commit and branch checked out are compared too: a reviewer that commits leaves
the tree as clean as it found it, and the author would push that commit.
"""

from __future__ import annotations

import stat
import subprocess  # nosec B404 - fixed git argv, no shell
from pathlib import Path

#: Each path ``git status`` lists, with a description that changes when it does.
Listing = dict[str, str]

#: How the names at the root begin that the assembler, the launcher and the author's
#: capture of the verdict write.
REVIEW_FILES = (".review-input", ".review-round", ".review-verdict")
CACHES = frozenset({"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"})

#: The entry for the commit and branch checked out, beside the paths.
HEAD = "git HEAD"

#: A slow disk must not hold up a review for a report.
STATUS_TIMEOUT_S = 60.0


def listing(worktree: Path, *, timeout: float = STATUS_TIMEOUT_S) -> Listing | None:
    """Every changed, untracked or ignored path in ``worktree``, and what is checked out.

    None when git cannot say.
    """
    head = _git(worktree, timeout, "rev-parse", "HEAD", "--symbolic-full-name", "HEAD")
    status = _git(
        worktree, timeout, "status", "--porcelain", "-z", "--untracked-files=normal",
        "--ignored=traditional", "--no-renames",
    )  # fmt: skip
    if head is None or status is None:
        return None
    commit, branch = head.split()
    paths = {
        entry[3:]: _describe(worktree / entry[3:], entry[:2])
        for entry in status.split("\0")
        if entry and not _expected(entry[3:])
    }
    return {HEAD: f"{branch} at {commit}", **paths}


def _git(worktree: Path, timeout: float, *args: str) -> str | None:
    """What git prints; None when it fails or runs out of time.

    ``--no-optional-locks`` keeps it from taking the index lock the author's own
    git command may want.
    """
    try:
        done = subprocess.run(  # nosec B603 - fixed argv, no shell
            ["git", "--no-optional-locks", "-C", str(worktree), *args],
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", "surrogateescape") if done.returncode == 0 else None


def differences(before: Listing, after: Listing) -> list[str]:
    """One phrase for each entry that appeared, changed or went."""
    return [
        _printable(f"{path} ({_verdict(before.get(path), after.get(path))})")
        for path in sorted(before.keys() | after.keys())
        if before.get(path) != after.get(path)
    ]


def _printable(text: str) -> str:
    """``text`` with any byte that is not UTF-8 escaped, so printing it cannot raise."""
    return text.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")


def _verdict(before: str | None, after: str | None) -> str:
    if after is None:
        return "gone, or as committed again"
    kind = after.partition(";")[0]
    return f"new: {kind}" if before is None else f"changed: {kind}"


def _expected(path: str) -> bool:
    return path.startswith(REVIEW_FILES) or not CACHES.isdisjoint(Path(path).parts)


def _describe(path: Path, code: str) -> str:
    """What ``path`` is, before a ``;``, and after it what else must not change."""
    try:
        found = path.lstat()
        if stat.S_ISLNK(found.st_mode):
            return f"link to {path.readlink()}"
    except OSError:
        return "deleted"
    if stat.S_ISDIR(found.st_mode):
        return "directory"
    if code == "!!":
        return "ignored file"
    return f"file;{code} {found.st_mode} {found.st_size} {found.st_mtime_ns}"
