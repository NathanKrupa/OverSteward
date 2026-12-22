#!/usr/bin/env python3
# ABOUTME: Names the Postgres database a checkout owns on the shared test container.
# ABOUTME: Canonical in OverSteward shared/scripts/dev/; deployed to <repo>/scripts/dev/.
"""Give every checkout its own database on the one shared test container.

The local test bench used to be a single database at a fixed name, shared by
the primary checkout and every session worktree. Whoever migrated it last won,
silently, for everyone — so a dead agent's orphan alembic stamp could make every
gate in every tree vacuous, and two worktrees could never gate at the same time.

The fix is not a container per worktree: that is N postgres processes, N volumes
and runtime port discovery. Postgres already serves many databases from one
instance. So the container, its port and its credentials stay fixed, and only
the *database name* varies:

    primary checkout                        ->  grantspider_test
    .claude/worktrees/gs-2043-ci-lock       ->  grantspider_test_gs_2043_ci_lock
    /anywhere/else/gs-2043-ci-lock          ->  grantspider_test_gs_2043_ci_lock_<digest>

Only the trees side by side in ``.claude/worktrees/`` are sure to have different
directory names (two that differ in punctuation alone still fold to one). A worktree registered anywhere else can share its name with one there, or
with another elsewhere, so its database carries a digest of its path (OS#555).

The primary checkout keeps the unsuffixed name, so anything that predates this
split — a committed URL in the docs, an operator's shell history — still points
where it always did.

    worktree_db.py                  # the name for the current tree
    worktree_db.py --tree <path>    # the name for another tree
    worktree_db.py --base other     # override the derived <project>_test stem

Every consumer must read the name from here rather than compute its own. Two
places deriving the same name independently is the split brain this exists to
prevent — one of them will be left behind.

Layer: INNER. Pure name derivation plus ``git rev-parse``; no database, no
docker, no business logic.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess  # list-form argv, no shell; git reads only
import sys
from pathlib import Path

#: PostgreSQL truncates identifiers at NAMEDATALEN-1 bytes. A name that
#: overflows is silently cut, and two worktrees whose names agree on the first
#: 63 characters would then share a database — the exact collision this module
#: exists to stop. Long names get hashed instead of cut.
MAX_IDENTIFIER = 63

#: Characters an unquoted PostgreSQL identifier can carry without ceremony.
_UNSAFE = re.compile(r"[^a-z0-9_]+")

#: Hex digits of path digest appended to a name that had to be shortened.
_DIGEST_LENGTH = 8

SUFFIX = "_test"

#: Where the estate keeps its worktrees, beneath the primary checkout.
WORKTREE_HOME = Path(".claude") / "worktrees"


class UnregisteredTree(FileNotFoundError):
    """A tree git calls linked, but whose registration names another directory.

    A copy of a linked worktree — rsync, ``cp -a`` — carries the original's
    ``.git`` file, so git answers every question as the original would, while
    ``git worktree list`` never names the copy. A database named after it is
    shared with every other copy of the same name and is claimed by no live
    worktree: an orphan from birth (OS#553). A ``FileNotFoundError`` so every
    caller that already refuses "not a checkout" refuses this the same way.
    """


def sanitize(text: str) -> str:
    """Fold ``text`` into the lowercase identifier alphabet.

    Runs of anything outside ``[a-z0-9_]`` collapse to a single underscore, so
    ``GS-2043.ci lock`` and ``gs_2043_ci_lock`` reach the same shape. Leading
    and trailing underscores are dropped; a name that starts with a digit gets
    an underscore in front, because a bare leading digit is not a legal
    unquoted identifier.
    """
    folded = _UNSAFE.sub("_", text.lower()).strip("_")
    if not folded:
        return ""
    return f"_{folded}" if folded[0].isdigit() else folded


def path_digest(key: str) -> str:
    """The digest a shortened name ends with, derived from the worktree path.

    Public because a shortened name can only be recognised by whoever knows this
    expression: the doctor finds the databases a worktree owns by matching the
    suffixes ``derive`` can append, and computing the digest a second time there
    is the split brain this module exists to prevent.
    """
    return hashlib.blake2s(key.encode("utf-8"), digest_size=_DIGEST_LENGTH // 2).hexdigest()


def _shorten(base: str, slug: str, key: str) -> str:
    """``base_slug`` cut to fit, with a digest of ``key`` keeping it unique.

    The digest is taken over the full worktree path rather than the truncated
    slug: two worktrees can share a 60-character prefix, but not a path.
    """
    digest = path_digest(key)
    room = MAX_IDENTIFIER - len(base) - len("_") - len("_") - len(digest)
    if room <= 0:
        # The stem alone is near the limit; keep the digest and cut the stem,
        # since the digest is the only part carrying uniqueness.
        keep = MAX_IDENTIFIER - len("_") - len(digest)
        return f"{base[:keep]}_{digest}"
    return f"{base}_{slug[:room]}_{digest}"


def derive(base: str, worktree: str | None, *, key: str = "", by_path: bool = False) -> str:
    """The database name for a tree.

    ``worktree`` is None for a primary checkout, which keeps ``base`` unchanged.
    ``key`` is the value hashed when the name has to be shortened — callers pass
    the worktree's absolute path. ``by_path`` adds that digest whatever the
    length, for a worktree whose name alone does not tell it from another's.
    """
    slug = sanitize(worktree or "")
    if by_path:
        return _shorten(base, slug, key)
    if not slug:
        return base
    full = f"{base}_{slug}"
    if len(full) <= MAX_IDENTIFIER:
        return full
    return _shorten(base, slug, key or full)


def _git(tree: Path, *args: str) -> str | None:
    """One ``git -C tree`` read, or None when git has nothing to say.

    GIT_* is scrubbed from the environment: inside a git hook (pre-push
    exports GIT_DIR) the ambient variables override ``-C`` discovery, and
    every answer would describe the hook's repository instead of ``tree``.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        result = subprocess.run(  # list-form argv, no shell
            ["git", "-C", str(tree), *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env=env,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def primary_checkout(tree: Path) -> Path | None:
    """The checkout owning ``tree``'s git directory — a worktree's primary."""
    common = _git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(common).parent if common else None


def toplevel(tree: Path) -> Path | None:
    """The root of the working tree ``tree`` sits in."""
    top = _git(tree, "rev-parse", "--path-format=absolute", "--show-toplevel")
    return Path(top) if top else None


def is_linked_worktree(tree: Path) -> bool:
    """True when ``tree`` is a linked worktree rather than the primary checkout.

    A linked worktree's ``--git-dir`` lives under the primary's
    ``.git/worktrees/``, so the two paths differ; in the primary they agree.
    """
    own = _git(tree, "rev-parse", "--path-format=absolute", "--git-dir")
    common = _git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if own is None or common is None:
        return False
    return Path(own).resolve() != Path(common).resolve()


def registered_root(tree: Path) -> Path | None:
    """The directory git registered for the linked worktree ``tree`` answers as.

    Read from ``<git-dir>/gitdir``, the back-pointer ``git worktree add`` writes
    and ``git worktree list`` reads. A relative entry is resolved against the
    file's own directory, as git does. None when there is no such record.
    """
    git_dir = _git(tree, "rev-parse", "--path-format=absolute", "--git-dir")
    if git_dir is None:
        return None
    record = Path(git_dir) / "gitdir"
    try:
        recorded = Path(record.read_text(encoding="utf-8").strip())
    except OSError:
        return None
    if not recorded.is_absolute():
        recorded = record.parent / recorded
    return recorded.parent


def is_home_worktree(root: Path, primary: Path) -> bool:
    """True when ``root`` sits directly in ``<primary>/.claude/worktrees/``.

    Directly, because only siblings in one directory are sure to differ by name.
    """
    return root.resolve().parent == (primary / WORKTREE_HOME).resolve()


def path_key(root: Path) -> str:
    """What a worktree's digest is taken over: its real path, however it was reached."""
    return str(root.resolve())


def owned_suffixes(root: Path, primary: Path) -> tuple[str, ...]:
    """What the name of every database the worktree at ``root`` owns can end with.

    The doctor matches on these and derives none itself. A home worktree's name
    ends with its slug, or with its digest when it had to be shortened. One
    registered elsewhere always ends with its digest: the bare slug may be the
    name of a home worktree's database, so it is never a claim.
    """
    digest = f"_{path_digest(path_key(root))}"
    if not is_home_worktree(root, primary):
        return (digest,)
    slug = sanitize(root.name)
    return (f"_{slug}", digest) if slug else ()


def base_name(primary: Path) -> str:
    """``<project>_test`` — the stem every tree of one repo shares."""
    return f"{sanitize(primary.name)}{SUFFIX}"


def database_name(tree: Path | None = None, *, base: str | None = None) -> str:
    """The database ``tree`` owns on the shared test container.

    Raises ``FileNotFoundError`` when ``tree`` is not inside a git checkout —
    the name is derived from the repository, so there is nothing to guess — and
    :class:`UnregisteredTree` when it is a copy of a worktree rather than one.
    """
    tree = Path(tree) if tree is not None else Path.cwd()
    primary = primary_checkout(tree)
    if primary is None:
        raise FileNotFoundError(f"not inside a git checkout: {tree}")
    stem = base if base is not None else base_name(primary)
    if not is_linked_worktree(tree):
        return stem
    root = toplevel(tree) or tree
    registered = registered_root(tree)
    if registered is None or registered.resolve() != root.resolve():
        owner = f"the worktree git registered at {registered}" if registered else "a worktree"
        raise UnregisteredTree(
            f"{root} is a copy of {owner}, not one git lists — make a real worktree "
            "with `git worktree add` and name its database there"
        )
    by_path = not is_home_worktree(root, primary)
    return derive(stem, root.name, key=path_key(root), by_path=by_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Print the test database name this checkout owns.",
    )
    parser.add_argument(
        "--tree",
        default=None,
        help="checkout to name a database for (default: the current directory)",
    )
    parser.add_argument(
        "--base",
        default=None,
        help="override the derived <project>_test stem",
    )
    args = parser.parse_args(argv)
    try:
        print(database_name(args.tree, base=args.base))
    except FileNotFoundError as exc:
        print(f"worktree_db: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
