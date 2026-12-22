# ABOUTME: Audits the canonical shared/scripts/dev/ byte-copy family across every managed repo.
# ABOUTME: Compares canonical bytes against each repo's origin ref — never the stale working tree.

from __future__ import annotations

import hashlib
import posixpath
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FAMILY_SUBDIR = ("scripts", "dev")

PRESENT = "present-identical"
DRIFTED = "drifted"
ABSENT = "absent"
ABSENT_REFERENCED = "absent-but-doctrine-referenced"

SYMLINK_MODE = b"120000"
REGULAR_MODES = frozenset({b"100644", b"100755"})

# Members that deploy as registered Claude hooks rather than into <repo>/scripts/dev/.
HOOK_MEMBERS = frozenset(
    {
        "guard_main_worktree.py",
        "guard_metered_api.py",
        "guard_neon.py",
        "guard_shared_venv.py",
        "check_destructive_command.py",
        "guard_trunk_pull.py",
        "guard_promote_cadence.py",
        "guard_promote_ci_red.py",
        "guard_gate_pipe.py",
        "guard_endless_substitution.py",
        "guard_architect_readonly.py",
    }
)


@dataclass(frozen=True)
class OriginFamily:
    """One repo's deployed family copies, as they stand on its origin ref."""

    available: bool
    fetched: bool
    deployed: dict[str, str | None] = field(default_factory=dict)
    doctrine_text: str = ""


@dataclass(frozen=True)
class RepoFamilyStatus:
    """Every canonical member's status in one managed repo."""

    context_id: str
    branch: str
    available: bool
    fetched: bool
    members: dict[str, str] = field(default_factory=dict)

    def why_unread(self, fetch_requested: bool) -> str | None:
        """Why the origin ref cannot be trusted as current, or None when it can.

        A failed fetch leaves an older ref in place; reading it would report a
        repo's past as its present.
        """
        ref = f"origin/{self.branch}"
        if not self.available:
            return f"{ref} absent"
        if fetch_requested and not self.fetched:
            return f"fetch of {ref} failed"
        return None


def _git(root: Path, *args: str) -> bytes | None:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    return proc.stdout if proc.returncode == 0 else None


def _sha_or_none(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


class GitRepo:
    """Reads one repo's committed refs. Never touches its working tree or index."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def fetch(self, branch: str) -> bool:
        """Refresh a remote-tracking ref. Refs only — no working-tree or index change."""
        return _git(self._root, "fetch", "--quiet", "origin", branch) is not None

    def has_ref(self, ref: str) -> bool:
        return _git(self._root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is not None

    def resolve(self, ref: str, relpath: str) -> str:
        """The path whose bytes ``relpath`` delivers at ``ref``.

        A regular file is itself. A symlink whose target is a regular file
        inside the tree is that target: OverSteward deploys its own family that
        way (OS#576). Any other symlink — absolute, climbing above the root,
        dangling, or naming a directory or another link — is itself, so its
        bytes are the link text and the member reads as drifted: a link leaked
        into a consumer repo is a finding, never a silent pass, and never a
        "missing" member sow would deploy through.
        """
        if self._mode(ref, relpath) != SYMLINK_MODE:
            return relpath
        target = _git(self._root, "cat-file", "blob", f"{ref}:{relpath}")
        if target is None:
            return relpath
        text = target.decode("utf-8", errors="replace")
        if posixpath.isabs(text):
            return relpath
        # A target that climbs out of the tree is no entry git will list, so the
        # mode check below refuses it along with dangling and directory links.
        joined = posixpath.normpath(posixpath.join(posixpath.dirname(relpath), text))
        return joined if self._mode(ref, joined) in REGULAR_MODES else relpath

    def _mode(self, ref: str, relpath: str) -> bytes | None:
        """The tree-entry mode git records for ``relpath`` at ``ref``, or None if absent.

        Only the entry named ``relpath`` counts: for ``.`` ls-tree lists the
        root's contents, and the first of those is not the root itself.
        """
        listing = _git(self._root, "ls-tree", "-z", ref, "--", relpath) or b""
        for record in listing.split(b"\0"):
            meta, _, path = record.partition(b"\t")
            if path == relpath.encode():
                return meta.split(b" ", 1)[0]
        return None

    def entries(self, ref: str, directory: str) -> dict[str, bytes] | None:
        """Each entry directly under ``directory`` at ``ref``, by name, with its tree mode.

        An absent directory is an empty listing; None means git could not list the ref.
        """
        listing = _git(self._root, "ls-tree", "-z", ref, "--", f"{directory}/")
        if listing is None:
            return None
        found: dict[str, bytes] = {}
        for record in listing.split(b"\0"):
            meta, _, path = record.partition(b"\t")
            if path:
                name = posixpath.basename(path.decode("utf-8", errors="replace"))
                found[name] = meta.split(b" ", 1)[0]
        return found

    def blob(self, ref: str, relpath: str) -> bytes | None:
        return _git(self._root, "cat-file", "blob", f"{ref}:{self.resolve(ref, relpath)}")


def deployed_relpath(member: str) -> str:
    """Where a canonical family member lands inside a pickup repo."""
    if member.startswith("."):
        return member
    if member in HOOK_MEMBERS:
        return f".claude/hooks/{member}"
    if member.startswith("test_"):
        return f"tests/dev/{member}"
    return f"scripts/dev/{member}"


def canonical_family(canonical_shared: Path) -> dict[str, str]:
    """Hash every member of canonical ``shared/scripts/dev/``, keyed by filename."""
    root = canonical_shared.joinpath(*FAMILY_SUBDIR)
    if not root.is_dir():
        return {}
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.iterdir())
        if path.is_file()
    }


def classify_member(canonical_sha: str, deployed_sha: str | None, doctrine_referenced: bool) -> str:
    """One member's status in one repo.

    Absence is split in two: a member the repo's doctrine already tells agents to
    use is a broken instruction, not a not-yet-adopted file.
    """
    if deployed_sha is None:
        return ABSENT_REFERENCED if doctrine_referenced else ABSENT
    return PRESENT if deployed_sha == canonical_sha else DRIFTED


def classify_repo_family(
    canonical: dict[str, str], deployed: dict[str, str | None], doctrine_text: str
) -> dict[str, str]:
    """Status for every canonical member against one repo's observed copies."""
    return {
        member: classify_member(sha, deployed.get(member), member in doctrine_text)
        for member, sha in canonical.items()
    }


def read_origin_family(
    repo_root: Path,
    branch: str,
    members: Iterable[str],
    claude_md_path: str,
    fetch: bool = True,
) -> OriginFamily:
    """Read one repo's deployed family copies out of ``origin/<branch>``.

    The resident checkouts run stale, so the working tree is never consulted —
    comparing against it produces both false drift and false parity.
    """
    git = GitRepo(repo_root)
    fetched = git.fetch(branch) if fetch else False
    ref = f"origin/{branch}"
    if not git.has_ref(ref):
        return OriginFamily(available=False, fetched=fetched)
    doctrine = git.blob(ref, claude_md_path) or b""
    return OriginFamily(
        available=True,
        fetched=fetched,
        deployed={
            member: _sha_or_none(git.blob(ref, deployed_relpath(member))) for member in members
        },
        doctrine_text=doctrine.decode("utf-8", errors="replace"),
    )


def _status_for_context(
    ctx: dict[str, Any], canonical: dict[str, str], fetch: bool
) -> RepoFamilyStatus | None:
    local_path = ctx.get("local_path")
    if local_path is None or not Path(local_path).is_dir():
        return None
    branch = ctx.get("branch", "main")
    observed = read_origin_family(
        Path(local_path),
        branch,
        canonical,
        ctx.get("claude_md_path", "CLAUDE.md"),
        fetch=fetch,
    )
    return RepoFamilyStatus(
        context_id=ctx["id"],
        branch=branch,
        available=observed.available,
        fetched=observed.fetched,
        members=classify_repo_family(canonical, observed.deployed, observed.doctrine_text)
        if observed.available
        else {},
    )


def gather_family_status(
    registry: dict[str, Any], canonical_shared: Path, fetch: bool = True
) -> list[RepoFamilyStatus]:
    """Family status for every registry context with a local clone to read origin from."""
    canonical = canonical_family(canonical_shared)
    statuses = (
        _status_for_context(ctx, canonical, fetch) for ctx in registry.get("contexts", [])
    )
    return [status for status in statuses if status is not None]


def format_family_table(rows: list[RepoFamilyStatus]) -> list[str]:
    """Render the family status matrix as one line per repo x member."""
    lines: list[str] = []
    for row in rows:
        header = f"{row.context_id} (origin/{row.branch})"
        if not row.available:
            lines.append(f"{header}: origin ref unreadable — not checked")
            continue
        lines.append(f"{header}:")
        width = max((len(member) for member in row.members), default=0)
        lines.extend(
            f"  {member:<{width}}  {status}" for member, status in sorted(row.members.items())
        )
    return lines
