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

- the review's own files (``.review-*`` at the root) and tool caches are left out;
- an ignored path is compared by what it is and where a link points, not by its
  bytes, since tools rewrite their own ignored files;
- a directory git lists whole (``node_modules/``) is one entry, so a file added
  inside an untracked or ignored directory that was already there is not seen.
"""

from __future__ import annotations

import stat
import subprocess  # nosec B404 - fixed git argv, no shell
from pathlib import Path

#: Each path ``git status`` lists, with a description that changes when it does.
Listing = dict[str, str]

#: Written by the assembler, the launcher and the author's capture of the verdict.
REVIEW_FILES = ".review-"
CACHES = frozenset({"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"})

#: A slow disk must not hold up a review for a report.
STATUS_TIMEOUT_S = 60.0


def listing(worktree: Path, *, timeout: float = STATUS_TIMEOUT_S) -> Listing | None:
    """Every changed, untracked or ignored path in ``worktree``; None when git cannot say.

    ``--no-optional-locks`` keeps it from taking the index lock the author's own
    git command may want.
    """
    command = ["git", "--no-optional-locks", "-C", str(worktree)]
    command += ["status", "--porcelain", "-z", "--untracked-files=normal"]
    command += ["--ignored=traditional", "--no-renames"]
    try:
        status = subprocess.run(  # nosec B603 - fixed argv, no shell
            command, capture_output=True, check=False, timeout=timeout
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if status.returncode != 0:
        return None
    entries = status.stdout.decode("utf-8", "surrogateescape").split("\0")
    return {
        entry[3:]: _describe(worktree / entry[3:], entry[:2])
        for entry in entries
        if entry and not _expected(entry[3:])
    }


def differences(before: Listing, after: Listing) -> list[str]:
    """One phrase for each path that appeared, changed or went."""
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
