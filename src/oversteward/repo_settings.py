# ABOUTME: INNER connector — reads each dispatch target's merge settings from the GitHub API.
# ABOUTME: A repo whose settings could not be read says so; it is never reported as compliant.

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from oversteward.intake.github import GhError, gh_json

Runner = Callable[[list[str]], Any]

_SLUG = re.compile(r"\Ahttps://github\.com/([^/\s]+/[^/\s]+?)(?:\.git)?/?\Z")

DELETE_BRANCH = "delete_branch_on_merge"
AUTO_MERGE = "allow_auto_merge"


@dataclass(frozen=True)
class RepoSettings:
    """One repo's merge settings, or why they were not read."""

    context_id: str
    delete_branch_on_merge: bool | None = None
    allow_auto_merge: bool | None = None
    unreadable: str | None = None


def read_repo_settings(context_id: str, repo_url: str | None, *, run: Runner = gh_json) -> RepoSettings:
    """Both settings, or neither: GitHub omits them from a reply to a caller who may not see them."""
    match = _SLUG.match(repo_url or "")
    if match is None:
        return RepoSettings(context_id, unreadable=f"registry names no GitHub repo: {repo_url!r}")
    slug = match.group(1)
    try:
        reply = run(["api", f"repos/{slug}"])
    except (GhError, OSError, ValueError) as failure:
        return RepoSettings(context_id, unreadable=f"settings of {slug} not read: {failure}")
    values = [reply.get(key) if isinstance(reply, dict) else None for key in (DELETE_BRANCH, AUTO_MERGE)]
    if not all(isinstance(value, bool) for value in values):
        return RepoSettings(context_id, unreadable=f"GitHub's reply for {slug} carries no merge settings")
    return RepoSettings(context_id, *values)


def gather_repo_settings(registry: dict[str, Any], *, run: Runner = gh_json) -> list[RepoSettings]:
    """The settings of every context marked ``dispatch_target: true``, in registry order."""
    return [
        read_repo_settings(ctx["id"], ctx.get("repo"), run=run)
        for ctx in registry.get("contexts", [])
        if ctx.get("dispatch_target") is True
    ]
