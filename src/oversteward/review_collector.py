# ABOUTME: Reads the diff, the issue, the tests, the doctrine and the gaudi report for a review.
# ABOUTME: Every probe answers None when it could not look, never an empty string that reads clean.

"""The outside world, as review-input assembly is allowed to touch it (OS#428).

One method per question, and every one of them returns ``None`` — never ``""``
— when the answer could not be obtained. That distinction is the whole contract:
`review_input` turns a ``None`` into an ``UNMEASURED`` section and exit 2, and an
empty string into a measured empty answer. Collapsing the two is the false green
this instrument exists to remove.

Stdlib only. `gh` is invoked through the REST API rather than `gh issue view`
because the GraphQL path 500s on Projects-classic in this org, which would make
every issue read a silent could-not-look.
"""

from __future__ import annotations

import json
import posixpath
import subprocess
import sys
from pathlib import Path

from oversteward.reviewed_gaudi import ReviewedGaudi, assemblers_gaudi, reviewed_gaudi

_GIT = "git"
_GH = "gh"
_HEAD = "HEAD"
_DIFF = "diff"

#: The mode git records for a symlink.
_SYMLINK = "120000"

#: `git merge-tree` exits 0 on a clean merge and 1 on a conflicted one; both
#: name a tree. Any other code is git failing to answer.
_MERGED = (0, 1)

_CONFLICT_NOTE = (
    "A back-merge since the last round conflicts with the reviewed work. The diff below "
    "starts from git's own unresolved merge, so removed `<<<<<<<`/`=======`/`>>>>>>>` lines "
    "are where the author resolved a conflict: judge each resolution. git reported:\n\n"
)


def _run(args: list[str], cwd: Path) -> str | None:
    """Stdout of a successful command, or None. Never raises, never returns ''."""
    try:
        proc = subprocess.run(  # nosec B603 - fixed argv, no shell, no untrusted words
            args, cwd=str(cwd), capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    return proc.stdout if proc.returncode == 0 else None


class ShellCollector:
    """Answers the assembler's questions from one checkout, via git / gh / gaudi."""

    def __init__(
        self,
        root: Path,
        *,
        gaudi: ReviewedGaudi | str | None = None,
        python: str = sys.executable,
    ) -> None:
        self._root = root
        self._python = python
        # A string is the reason no gaudi can answer, which a test must be able to state.
        self._gaudi = reviewed_gaudi(root, python) if gaudi is None else gaudi

    def _git(self, *args: str) -> subprocess.CompletedProcess[str] | None:
        """Git's whole answer, for the callers that must read its exit code."""
        try:
            return subprocess.run(  # nosec B603 - fixed argv, no shell
                [_GIT, *args], cwd=self._root, capture_output=True, text=True, check=False
            )
        except OSError:
            return None

    def _merge_base(self, base: str) -> str | None:
        out = _run([_GIT, "merge-base", base, _HEAD], self._root)
        return out.strip() if out else None

    def merge_base(self, base: str) -> str | None:
        """The commit the branch forked from ``base``, recorded on every ledger line."""
        return self._merge_base(base)

    def branch(self) -> str | None:
        """The checked-out branch, or None on a detached HEAD, which has none."""
        out = _run([_GIT, "symbolic-ref", "--quiet", "--short", _HEAD], self._root)
        return out.strip() if out else None

    def _tips_at_head(self, namespace: str, depth: int) -> list[str] | None:
        name = f"%(if)%(symref)%(then)%(else)%(refname:lstrip={depth})%(end)"
        out = _run(
            [_GIT, "for-each-ref", f"--points-at={_HEAD}", f"--format={name}", namespace],
            self._root,
        )
        return None if out is None else sorted({line for line in out.splitlines() if line})

    def remote_branches_at_head(self) -> list[str] | None:
        """The remote's branches whose tip is HEAD, `origin/HEAD` itself excluded."""
        return self._tips_at_head("refs/remotes", 3)

    def local_branches_at_head(self) -> list[str] | None:
        """This clone's own branches whose tip is HEAD."""
        return self._tips_at_head("refs/heads", 2)

    def diff(self, base: str) -> str | None:
        """The branch's own changes — merge-base, so base-branch commits are excluded."""
        point = self._merge_base(base)
        if point is None:
            return None
        return self._diff_to_head(point)

    def _linked_copies(self, start: str) -> dict[str, str] | None:
        """Each path that was a file and is now a link to that file's bytes, with the link's target.

        A link whose target holds other bytes, another mode, or nothing is left out:
        there the deletion changes something, and the reviewer has to read it.
        """
        raw = _run(
            [_GIT, _DIFF, "--raw", "-z", "--no-abbrev", "--diff-filter=T", start, _HEAD], self._root
        )
        if raw is None:
            return None
        fields = raw.split("\0")
        links = {}
        for meta, path in zip(fields[::2], fields[1::2], strict=False):
            before, mode, old, new, _ = meta.split(" ")
            if mode != _SYMLINK:
                continue
            target = _run([_GIT, "cat-file", "blob", new], self._root)
            if target is None:
                return None
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
            held = _run([_GIT, "ls-tree", "--full-tree", _HEAD, "--", resolved], self._root)
            if held is not None and held.split()[:3] == [before.removeprefix(":"), "blob", old]:
                links[path] = target
        return links

    def _diff_to_head(self, start: str) -> str | None:
        """The diff from ``start`` to HEAD, a copy replaced by its link shown as one line.

        In full, 35 such links were 13.6k deleted lines of a 900 KB review input (OS#578).
        """
        links = self._linked_copies(start)
        if links is None:
            return None
        without = [f":(top,exclude,literal){path}" for path in links]
        scope = ["--", ":(top)", *without] if without else []
        diff = _run([_GIT, _DIFF, "--no-color", start, _HEAD, *scope], self._root)
        if diff is None:
            return None
        lines = [
            f"{path}: regular file -> symlink to {target} (the same bytes)\n"
            for path, target in links.items()
        ]
        return diff + "".join(lines)

    def delta(self, since: str, base: str) -> str | None:
        """What the author changed since ``since``, without what a back-merge of ``base`` brought.

        The diff runs from the tree git itself makes by merging the base commit
        HEAD now carries into ``since``. A clean back-merge is then on both
        sides and drops out; every commit the author wrote, and every departure
        from git's own merge — a conflict resolution above all — is on one side
        only and stays. With no back-merge the tree is ``since``'s own, so this
        is the plain diff. Writes unreferenced objects, never a ref (OS#470).
        """
        point = self._merge_base(base)
        if point is None:
            return None
        merged = self._git(
            "-c",
            "merge.conflictStyle=merge",
            "merge-tree",
            "--write-tree",
            "--name-only",
            since,
            point,
        )
        if merged is None or merged.returncode not in _MERGED:
            return None
        tree, _, conflicts = merged.stdout.partition("\n")
        diff = self._diff_to_head(tree)
        if diff is None or merged.returncode == 0:
            return diff
        return f"{_CONFLICT_NOTE}{conflicts.strip()}\n\n{diff}"

    def changed_files(self, base: str) -> list[str] | None:
        point = self._merge_base(base)
        if point is None:
            return None
        out = _run([_GIT, _DIFF, "--name-only", point, _HEAD], self._root)
        if out is None:
            return None
        return [line for line in out.splitlines() if line.strip()]

    def deleted_files(self, base: str) -> list[str] | None:
        """The paths this branch removed, or None when that could not be established.

        An empty list means "the branch deleted nothing" and None means "the
        question could not be answered" — the assembler needs both, because a
        file it cannot read is reviewable material when it was deleted and an
        unmeasured input when nobody can say.
        """
        point = self._merge_base(base)
        if point is None:
            return None
        out = _run([_GIT, _DIFF, "--diff-filter=D", "--name-only", point, _HEAD], self._root)
        if out is None:
            return None
        return [line for line in out.splitlines() if line.strip()]

    def file_text_at_base(self, base: str, relpath: str) -> str | None:
        """A file's content at the merge base — the only place a deleted file still exists."""
        point = self._merge_base(base)
        if point is None:
            return None
        return _run([_GIT, "show", f"{point}:{relpath}"], self._root)

    def issue_body(self, repo: str, number: int) -> str | None:
        out = _run([_GH, "api", f"repos/{repo}/issues/{number}"], self._root)
        if out is None:
            return None
        try:
            payload = json.loads(out)
        except json.JSONDecodeError:
            return None
        title = payload.get("title")
        body = payload.get("body")
        if title is None:
            return None
        return f"{title}\n\n{body or '(the issue has an empty body)'}"

    def repo_visibility(self, repo: str) -> str | None:
        """GitHub's ``visibility`` for ``repo`` (``public``, ``private``, …), or None.

        None means GitHub was not asked or did not say — never "private". The
        assembler treats None as public (OS#765), so the strict rule is the one
        a failed read turns on.
        """
        out = _run([_GH, "api", f"repos/{repo}"], self._root)
        if out is None:
            return None
        try:
            payload = json.loads(out)
        except json.JSONDecodeError:
            return None
        visibility = payload.get("visibility") if isinstance(payload, dict) else None
        return visibility if isinstance(visibility, str) else None

    def file_text(self, relpath: str) -> str | None:
        path = self._root / relpath
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            # None means only "not in the working tree". Whether that is a
            # deletion (reviewable — read it at the base) or a blind spot is
            # `deleted_files`' question, never this one's.
            return None

    def claude_md(self) -> str | None:
        try:
            return (self._root / "CLAUDE.md").read_text(encoding="utf-8")
        except OSError:
            return None

    def gaudi_json(self, relpaths: list[str]) -> str | None:
        """The reviewed checkout's own gaudi report for each file, or None when it cannot run."""
        return None if isinstance(self._gaudi, str) else self._gaudi.report(relpaths)

    def gaudi_used(self) -> str:
        """Which gaudi answered :meth:`gaudi_json`, or why none did."""
        if isinstance(self._gaudi, str):
            return self._gaudi
        return self._gaudi.described(assemblers_gaudi(self._root, self._python))
