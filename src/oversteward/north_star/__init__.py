# ABOUTME: A repo's north star — the vision doc (and optional scorecard command) it declares in registry.yaml.
# ABOUTME: MIDDLE layer: reads and validates the declaration; the agent cards and sweeps look it up here.

"""The north-star declaration a context may carry in ``registry.yaml``.

A repo that has written down what it is for — a north-star vision with a
success scorecard and its anti-slop principles — declares it on its context::

    north_star:
      doc: docs/designs/north-star-vision.md   # relative to the repo's checkout
      scorecard: "<command> --json"            # optional

The dev, architect and reviewer cards look the declaration up through
``scripts/registry.py north-star <repo>`` (OS#893), so a repo gains their
north-star checks by declaring a doc, with no card naming its path. The doc is
read at the context's ``branch``, the branch its work lands on.

A context without the key declares none. A key that is present but malformed
raises :class:`NorthStarDeclarationError` instead: a misspelt ``scorcard`` or
an empty ``doc`` must not read the same as a repo that never declared one.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

#: The registry key, and the keys its mapping may hold.
KEY = "north_star"
_ALLOWED = frozenset({"doc", "scorecard"})


class NorthStarDeclarationError(ValueError):
    """A context's ``north_star`` key is present but not a well-formed declaration."""


class UnknownContextError(LookupError):
    """No registry context answers to the name asked for."""


@dataclass(frozen=True)
class NorthStar:
    """One repo's declared north star."""

    repo: str
    branch: str
    doc: str
    scorecard: str | None


def north_star_for(registry: Mapping[str, Any], repo: str) -> NorthStar | None:
    """The north star ``repo`` declares, or None when its context carries no ``north_star`` key.

    ``repo`` is a registry id or a GitHub ``owner/name`` (matched without regard
    to case). A name no context answers to raises :class:`UnknownContextError`,
    so a typo is never read as a repo that declares nothing.
    """
    for ctx in _contexts(registry):
        if _answers_to(ctx, repo):
            return _declaration(ctx)
    raise UnknownContextError(f"no registry context answers to {repo!r}")


def north_stars(registry: Mapping[str, Any]) -> list[NorthStar]:
    """Every declared north star, in registry order; raises on any malformed declaration."""
    return [star for ctx in _contexts(registry) if (star := _declaration(ctx)) is not None]


def _contexts(registry: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return list(registry.get("contexts") or [])


def _answers_to(ctx: Mapping[str, Any], repo: str) -> bool:
    if ctx.get("id") == repo:
        return True
    url = str(ctx.get("repo") or "")
    full_name = url.removeprefix("https://github.com/").removesuffix(".git")
    return "/" in repo and full_name.lower() == repo.lower()


def _declaration(ctx: Mapping[str, Any]) -> NorthStar | None:
    if KEY not in ctx:
        return None
    cid = str(ctx.get("id"))
    raw = ctx[KEY]
    if not isinstance(raw, Mapping):
        raise NorthStarDeclarationError(f"{cid}: {KEY} must be a mapping with a doc, not {raw!r}")
    unknown = sorted(set(raw) - _ALLOWED)
    if unknown:
        raise NorthStarDeclarationError(f"{cid}: {KEY} carries unknown key(s) {unknown}")
    return NorthStar(
        repo=cid,
        branch=str(ctx.get("branch") or ""),
        doc=_doc(cid, raw.get("doc")),
        scorecard=_scorecard(cid, raw),
    )


def _doc(cid: str, doc: Any) -> str:
    if not isinstance(doc, str) or not doc.strip():
        raise NorthStarDeclarationError(f"{cid}: {KEY}.doc must name the vision doc's path")
    path = PurePosixPath(doc)
    if path.is_absolute() or ".." in path.parts:
        raise NorthStarDeclarationError(
            f"{cid}: {KEY}.doc must be relative to the repo's checkout, not {doc!r}"
        )
    return doc


def _scorecard(cid: str, raw: Mapping[str, Any]) -> str | None:
    if "scorecard" not in raw:
        return None
    command = raw["scorecard"]
    if not isinstance(command, str) or not command.strip():
        raise NorthStarDeclarationError(f"{cid}: {KEY}.scorecard must be a command, when given")
    return command
