# ABOUTME: Read-only state extraction across all registry contexts (H2-3).
# ABOUTME: Repo surfaces come from origin/<branch>, shared deploy trees from disk. No writes.

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from oversteward.dev_family import GitRepo, RepoFamilyStatus

MANAGED_BLOCK_RE = re.compile(
    r"<!-- \[oversteward:managed(?: \| synced: (?P<synced>[0-9-]+))?\] -->\n"
    r"(?P<text>.*?)"
    r"<!-- \[oversteward:managed:end\] -->",
    re.DOTALL,
)
LOCAL_BLOCK_MARKER = "<!-- [oversteward:local] -->"

# Per-target mutable files: deployed copies legitimately diverge from canonical.
# frozenset, not set: this is read-only lookup data and nothing should be able
# to mutate it at runtime from another module.
MUTABLE_SHARED_FILES = frozenset({"inbox.md"})

GITLEAKSIGNORE_RELPATH = ".gitleaksignore"
SETTINGS_RELPATH = ".claude/settings.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_managed_block(text: str) -> dict[str, Any]:
    """Parse the [oversteward:managed] block out of a CLAUDE.md body."""
    match = MANAGED_BLOCK_RE.search(text)
    if match is None:
        return {"present": False, "synced": None, "text": None}
    return {"present": True, "synced": match.group("synced"), "text": match.group("text")}


def _parse_claude_md(data: bytes | None) -> dict[str, Any]:
    if data is None:
        return {"exists": False}
    # The managed-block markers end in a bare newline; a CRLF commit carries the same block.
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n")
    return {
        "exists": True,
        "sha256": hashlib.sha256(data).hexdigest(),
        "managed": extract_managed_block(text),
        "local_block_present": LOCAL_BLOCK_MARKER in text,
    }


def _why_unreadable(local_path: str | None) -> dict[str, Any]:
    """Why a context could not be read — a choice, or a defect.

    A path that was configured and isn't there is a different animal from one
    that was never configured: the registry believes the repo is managed, so
    every sweep drops it while reporting nothing amiss.
    """
    if local_path is None:
        return {"unreachable_reason": "unconfigured"}
    return {"unreachable_reason": "missing-on-disk", "local_path": local_path}


def _why_unread(row: RepoFamilyStatus, fetch_requested: bool) -> str | None:
    """Why the repo's origin ref cannot be trusted as current, or None when it can.

    A failed fetch leaves an older ref in place; reading it would report a repo's
    past as its present.
    """
    ref = f"origin/{row.branch}"
    if not row.available:
        return f"{ref} absent"
    if fetch_requested and not row.fetched:
        return f"fetch of {ref} failed"
    return None


def _read_repo_surfaces(git: GitRepo, ref: str, claude_md_path: str) -> dict[str, Any]:
    settings = git.blob(ref, SETTINGS_RELPATH)
    return {
        "claude_md": _parse_claude_md(git.blob(ref, claude_md_path)),
        "settings_sha256": None if settings is None else hashlib.sha256(settings).hexdigest(),
        "gitleaksignore_present": git.blob(ref, GITLEAKSIGNORE_RELPATH) is not None,
    }


def gather_context(
    ctx: dict[str, Any],
    row: RepoFamilyStatus | None,
    fetch_requested: bool,
    repo_factory: Callable[[Path], GitRepo] = GitRepo,
) -> dict[str, Any]:
    """Extract one registry context's governance state at the ref ``row`` names.

    ``row`` is the family audit's row for this context, None when it has no local
    clone. The clone's working tree is never read: resident checkouts lag origin,
    so it reports drift already fixed and parity already lost (OS#64).
    """
    base = {
        "id": ctx["id"],
        "type": ctx.get("type"),
        "skip_sow": ctx.get("skip_sow", False),
        "soul": ctx.get("soul"),
        "soul_in_local": ctx.get("soul_in_local", False),
        "references_always_on": list(ctx.get("references_always_on") or []),
    }
    local_path = ctx.get("local_path")
    if local_path is None or row is None:
        return {**base, "reachable": False, **_why_unreadable(local_path)}
    unread = _why_unread(row, fetch_requested)
    if unread is not None:
        return {
            **base,
            "reachable": False,
            "unreachable_reason": "origin-unread",
            "unread": unread,
        }
    git = repo_factory(Path(local_path))
    surfaces = _read_repo_surfaces(git, f"origin/{row.branch}", ctx["claude_md_path"])
    return {**base, "reachable": True, **surfaces}


def gather_shared_tree(root: Path) -> dict[str, str] | None:
    """Hash every file under a shared tree, keyed by POSIX relpath.

    Returns None when the tree doesn't exist (a missing deploy target is a
    finding for diff, not an error here). Bytecode caches and per-target
    mutable files are excluded.
    """
    if not root.is_dir():
        return None
    tree: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if "__pycache__" in rel.parts or rel.name in MUTABLE_SHARED_FILES:
            continue
        tree[rel.as_posix()] = _sha256(path)
    return tree


def gather_state(
    registry: dict[str, Any],
    canonical_shared: Path,
    deploy_targets: dict[str, Path],
    family_rows: list[RepoFamilyStatus],
    fetch_requested: bool,
    repo_factory: Callable[[Path], GitRepo] = GitRepo,
) -> dict[str, Any]:
    """Assemble the full read-only snapshot: contexts + canonical shared + deploy targets.

    Each context is read on the ref the family audit fetched, with no second fetch.
    The shared trees are read from disk: ``~/.claude/shared`` is a local deployment.
    """
    rows = {row.context_id: row for row in family_rows}
    return {
        "contexts": [
            gather_context(ctx, rows.get(ctx["id"]), fetch_requested, repo_factory)
            for ctx in registry.get("contexts", [])
        ],
        "canonical_shared": gather_shared_tree(canonical_shared) or {},
        "deploy_targets": {
            name: gather_shared_tree(path) for name, path in deploy_targets.items()
        },
    }


def default_paths() -> dict[str, Any]:
    """Factory for the real estate layout. The only place real paths live."""
    repo_root = Path(__file__).resolve().parent.parent.parent
    return {
        "repo_root": repo_root,
        "canonical_shared": repo_root / "shared",
        "deploy_targets": {
            "wsl": Path.home() / ".claude" / "shared",
            "windows": Path("/mnt/c/Users/natha/.claude/shared"),
        },
    }
