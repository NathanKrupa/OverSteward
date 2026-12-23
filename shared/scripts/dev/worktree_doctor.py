#!/usr/bin/env python3
# ABOUTME: Detects worktree paths captured by a shared venv or docker, and repairs them.
# ABOUTME: Canonical in OverSteward shared/scripts/dev/; deployed to <repo>/scripts/dev/.
"""Find out what still points at a worktree before you remove it — and fix what does.

``guard_shared_venv.py`` stops *new* capture. This is the other half: capture
that already happened, and the sweep that would detonate it.

Two things quietly record a worktree's path and outlive the worktree:

* **The shared venv.** ``new-session.sh`` symlinks a worktree's ``.venv`` at the
  primary checkout's, so an env-mutating ``uv`` run from inside the worktree
  rewrites every console-script shebang and the ``__editable__*.pth`` pointer to
  the worktree's path. Remove the worktree and every entry point in every
  checkout on that venv breaks at once.
* **Docker compose.** A compose project stamps ``project.working_dir`` and its
  bind *source* paths onto each container. If the source is gone at restart,
  Docker recreates the deleted worktree path as root-owned directories to
  materialise the mount — a skeleton only ``sudo`` can remove.

Both failures are badly misattributed: the removal looks like the cause, when
the capture happened weeks earlier. Hence ``check`` before the removal.

    worktree_doctor.py check <worktree-path>    # exit 1 if anything points here
    worktree_doctor.py repair [--repo <path>]   # fix the venv, in place

``repair`` is deliberately narrow about what it will do on its own: it rewrites
shebangs and ``.pth`` entries, and it *reports* — never performs — anything
needing docker state changes or root. Those get the exact command to run, and a
human decides.

``teardown`` is the one verb that changes state, and it runs in strict order of
recoverability: check what still points here, name the databases the worktree
owns, remove the worktree, and only then drop them. Everything that can fail
happens before anything that cannot be undone, so a teardown that stops halfway
has destroyed nothing.

The drop is the one step that comes after something irreversible, so its
failure has its own exit code. A ``dropdb`` docker did not confirm prints
``NOT dropped <name>`` on stderr, never ``dropped <name>``, and the verb exits 3
(:data:`DROP_UNCONFIRMED`): not 1, which means nothing was changed, and not 2,
which means the verb could not look before it acted. The worktree is gone by
then and the name with it, so the message points at ``sweep``, which finds a
database by absence (OS#717). ``sweep --drop`` reports its drops the same way.

Naming the databases needs a Postgres to ask, so a docker that runs none of
this checkout's is "could not look" (exit 2) — a stopped bench still holds every
database it had.

Each repo runs its own bench, and a worktree of the same name in another repo
derives the same ``_<slug>`` suffix, so every verb reads only this checkout's
own bench (OS#480). A Postgres container belongs to the checkout its compose
``working_dir`` label lies in: git places a label path that still exists, and
the ``.claude/worktrees/`` layout one that is gone. Another checkout's container
is never exec'd into. One that nothing places is read, and if it holds a name
this checkout would claim the verb stops with "could not look" and drops
nothing, since nothing tells this repo's database there from another's.
A repo with no bench of its own says so in ``.worktree-bench`` at its primary
checkout's root, a repo-owned file outside this byte-copy family; there, and
only there, a docker that answers ``ps`` and runs no Postgres means "owns
nothing". An absent, unreadable or malformed declaration means "has a bench".

``sweep`` is the recovery path for the worktrees that never went through
``teardown``. Every other verb names a database by deriving it from a worktree's
path; remove the worktree by any other means and the path is gone, the
derivation has no input, and nothing can name the database again — it simply
sits on the container. So the sweep reconciles the other way: enumerate what the
container holds, subtract what the live worktrees account for, and report the
difference.

    worktree_doctor.py sweep [--repo <path>]    # report; destroys nothing
    worktree_doctor.py sweep --drop             # destroy what it reported

That is a match on *absence*, not a derivation, which makes it the one place
here that could destroy something it never positively named. It is therefore
dry-run by default, it prints which live worktree each database was matched
against so the inference can be audited before it is authorised, and it leaves
alone every name it cannot attribute to this repo's own stems.

``cleanup-merged`` is the dispatch skill's §5 — everything a merged PR leaves —
as one command, run from the PR's checkout:

    worktree_doctor.py cleanup-merged <pr> [--repo <path>] [--worktree <path>] [--with-ancestors]

It confirms with ``gh`` that the PR is ``MERGED`` and that no open PR bases on
its head, proves every remaining copy of the head (local and on ``origin``) is
on ``origin/<base>`` — refusing a branch that carries work pushed after the
merge — tears down its worktree and the ``.baseline``/``.review`` siblings
through ``teardown``, runs ``sweep`` without ``--drop``, deletes the local
branch with ``git branch -d`` (never ``-D``), and deletes the remote ref
through the refs API after re-checking, immediately before the delete, that
``origin`` still holds the sha it proved. The refs API takes no expected sha,
so a push landing between that re-check and the DELETE is not caught. One line
per step, then a verdict: exit 0 clean (already-gone included), 1 refused, 2 could not look,
3 a database its teardown could not confirm dropping. The worktree is gone by
then, so that one is a finding like the sweep's: the branch steps still run.
When findings meet, 3 outranks 2 and 1: it is the one outcome that left
something behind after a step nothing can undo, and its remedy (``sweep``,
once docker answers) is the one the operator must not miss.

``--with-ancestors`` cleans a stack from its last PR (OS#573): after the PR, the
same sequence for the merged PR behind each branch it was once based on, latest
first, stopping at the first that does not exit 0 and naming those not reached.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess  # list-form argv, no shell
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NoReturn

# The estate's session-worktree layout, from new-session.sh: a worktree always
# lives at <primary-checkout>/.claude/worktrees/<name>. That shape is what makes
# the repair a pure path rewrite — the primary checkout is the prefix.
WORKTREE_MARKER = "/.claude/worktrees/"

WORKING_DIR_LABEL = "com.docker.compose.project.working_dir"

SHEBANG_CAPTURE = "venv-script-shebang"
PTH_CAPTURE = "editable-pth"
DOCKER_CAPTURE = "docker-compose-project"

# Not a capture: state the worktree owns and teardown drops. Kept out of the
# blocking set deliberately — see check_worktree.
DATABASE_OWNED = "worktree-database"

# The database every psql/dropdb call connects THROUGH. Never the database being
# looked for or dropped, and never the implicit default: with no ``-d``, libpq
# connects to a database named after the user, which no estate container has
# (OS#278). ``postgres`` is created by the official image on every bootstrap.
MAINTENANCE_DB = "postgres"

#: What ``new-session.sh`` writes into every worktree it creates: a symlink to
#: the primary checkout's venv, and a direnv file. Neither is tracked, and
#: neither is reliably ignored — a ``.venv/`` pattern matches a directory but
#: not the symlink git sees as a file — so git counts them as untracked and
#: refuses the removal. The tool's own scaffolding blocked its own teardown on
#: every worktree it had ever created (OS#286).
LAUNCHER_ARTIFACTS = (".venv", ".envrc")

# The docker seam: a callable taking an argv tail and returning stdout, or None
# when docker is absent or unhappy. Injected so tests never need a daemon.
DockerRunner = Callable[[list[str]], "str | None"]


#: The exit code of a verb that removed a worktree, or ran ``sweep --drop``, and
#: then could not confirm a database drop. See the module docstring (OS#717).
DROP_UNCONFIRMED = 3


class WorktreeRemovalRefused(RuntimeError):
    """``git worktree remove`` declined — uncommitted work, or a held lock."""


class DropsUnconfirmed(RuntimeError):
    """``dropdb`` calls docker did not confirm, with the drops it did confirm.

    Raised rather than returned so no caller of :func:`drop_held` can count a
    drop it only asked for.
    """

    def __init__(self, dropped: list[str], unconfirmed: list[str]) -> None:
        super().__init__(", ".join(unconfirmed))
        self.dropped = dropped
        self.unconfirmed = unconfirmed


@dataclass(frozen=True)
class Hit:
    """One thing that still references the worktree, and what breaks if it goes."""

    kind: str
    where: str
    detail: str
    breaks: str


def format_hit(hit: Hit) -> str:
    return f"{hit.kind}: {hit.where}\n    references: {hit.detail}\n    breaks:     {hit.breaks}"


def report_capture(worktree: Path, hits: Sequence[Hit], verdict: str) -> None:
    """Print what still points at ``worktree`` — the same account for both verbs."""
    print(f"{len(hits)} reference(s) to {worktree} — {verdict}:\n")
    print("\n\n".join(format_hit(hit) for hit in hits))
    print("\nRun `worktree_doctor.py repair` first, or accept the breakage knowingly.")


# ---------------------------------------------------------------------------
# The one path rewrite both repairs are built on
# ---------------------------------------------------------------------------


def uncapture_path(path: str) -> str | None:
    """Rewrite a path that runs through a session worktree back at its checkout.

    ``/home/n/Repo/.claude/worktrees/wt/.venv/bin/python`` becomes
    ``/home/n/Repo/.venv/bin/python``. None means the path never went through a
    worktree — which is also what makes ``repair`` idempotent: a repaired path
    no longer carries the marker, so the second pass finds nothing.
    """
    index = path.find(WORKTREE_MARKER)
    if index == -1:
        return None
    primary = path[:index]
    _, _, tail = path[index + len(WORKTREE_MARKER) :].partition("/")
    return f"{primary}/{tail}" if tail else primary


def references(text: str, worktree: Path) -> bool:
    """True if ``text`` names ``worktree`` itself or something beneath it."""
    root = str(worktree).rstrip("/")
    return re.search(re.escape(root) + r"(?=/|\s|\"|'|$)", text) is not None


# ---------------------------------------------------------------------------
# Where to look
# ---------------------------------------------------------------------------


def console_scripts(venv: Path) -> list[Path]:
    """Every regular file in a venv's ``bin/`` — console scripts carry shebangs."""
    bin_dir = venv / "bin"
    if not bin_dir.is_dir():
        return []
    return sorted(path for path in bin_dir.iterdir() if path.is_file())


def pth_files(venv: Path) -> list[Path]:
    """Every ``.pth`` in the venv's site-packages, editable pointers included."""
    return sorted(venv.glob("lib/*/site-packages/*.pth"))


def shebang(path: Path) -> str | None:
    """The script's shebang line, or None if it has none / is not text."""
    try:
        with path.open("rb") as handle:
            first = handle.readline(512)
    except OSError:
        return None
    if not first.startswith(b"#!"):
        return None
    return first.decode("utf-8", errors="replace").rstrip("\n")


def _load_sibling(name: str, *relatives: str):
    """Import a family member by path, or None when it is not deployed here.

    Deliberately imported rather than reimplemented: two copies of the same
    predicate drifting apart is the exact failure this family exists to prevent.
    Every deploy shape is covered — canonical sibling, and the hook location a
    pickup repo installs to.
    """
    here = Path(__file__).resolve().parent
    for relative in relatives:
        candidate = (here / relative).resolve()
        if not candidate.is_file():
            continue
        spec = importlib.util.spec_from_file_location(name, candidate)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    return None


def _load_guard():
    """The shared-venv predicate from its canonical owner, ``guard_shared_venv.py``."""
    module = _load_sibling(
        "guard_shared_venv", "guard_shared_venv.py", "../../.claude/hooks/guard_shared_venv.py"
    )
    if module is None:
        raise FileNotFoundError(
            "guard_shared_venv.py not found beside this script or in .claude/hooks/ — "
            "deploy the shared/scripts/dev/ family, or pass --repo explicitly."
        )
    return module


def _load_worktree_db():
    """The database-name derivation from ``worktree_db.py``, or None if not deployed.

    Absence is reported, never interpreted. Every verb that reasons about
    databases goes through :func:`require_worktree_db`, which turns the None
    into a refusal; ``repair`` never asks, so a partial deploy still repairs.
    """
    return _load_sibling("worktree_db", "worktree_db.py")


def require_worktree_db():
    """The derivation, or a refusal. Absence must stop the verb, not quieten it.

    Every database name in this file comes from ``worktree_db.py``. Without it a
    verb matches nothing, and nothing reads as "there is nothing here" when the
    truth is "I could not look" — so the sweep reports no orphans and the
    teardown drops none, both while printing success.

    The way this actually fails is not a repo that skipped a family member: it is
    the doctor **extracted alone to a scratch path**, which is the sanctioned
    workaround when a checkout's own copy is stale. There the sibling is missing
    because the extraction separated them, and that repo very much does have
    per-worktree databases (OS#305 — four orphaned in one dispatch).
    """
    module = _load_worktree_db()
    if module is None:
        raise CouldNotLook(
            "worktree_db.py is not deployed beside this script — every database "
            "name the doctor reasons about comes from it, so without it a "
            "worktree that owns databases and one that owns none look alike. "
            "Extract it beside this copy, or deploy the shared/scripts/dev/ family."
        )
    if not hasattr(module, "owned_suffixes"):
        raise CouldNotLook(
            "the worktree_db.py beside this script is older than it, and does not say which "
            "names a worktree owns — take both files from the same commit"
        )
    return module


def venv_of(checkout: Path) -> Path:
    """Where a checkout keeps its environment."""
    return checkout / ".venv"


def default_venvs(worktree: Path) -> list[Path]:
    """The venvs a worktree could have captured: the one it borrows, and its owner's.

    A worktree that was given a private venv can still have captured the shared
    one earlier, so the owning checkout's venv is always included.
    """
    borrowed = _load_guard().shared_venv_target(str(worktree))
    candidates = [Path(borrowed)] if borrowed else []
    owner = primary_checkout(worktree)
    if owner is not None:
        candidates.append(venv_of(owner))
    seen: dict[Path, Path] = {}
    for venv in candidates:
        if venv.is_dir():
            seen.setdefault(venv.resolve(), venv)
    return list(seen.values())


def _clean_git_env() -> dict[str, str]:
    """``os.environ`` minus ``GIT_*`` — inside a git hook (pre-push exports
    GIT_DIR) the ambient variables override ``-C`` discovery, and every git
    answer would describe the hook's repository instead of the named tree."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def primary_checkout(tree: Path) -> Path | None:
    """The checkout that owns ``tree``'s git directory — a worktree's primary."""
    try:
        result = subprocess.run(  # list-form argv, no shell
            ["git", "-C", str(tree), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env=_clean_git_env(),
        )
    except OSError:
        return None
    common = result.stdout.strip()
    return Path(common).parent if result.returncode == 0 and common else None


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------


def venv_hits(venv: Path, worktree: Path) -> list[Hit]:
    """Everything in one venv that still names ``worktree``."""
    hits = []
    for script in console_scripts(venv):
        line = shebang(script)
        if line and references(line, worktree):
            hits.append(
                Hit(
                    SHEBANG_CAPTURE,
                    str(script),
                    line,
                    f"`{script.name}` stops running for every checkout on {venv}",
                )
            )
    for pth in pth_files(venv):
        text = pth.read_text(encoding="utf-8", errors="replace")
        if references(text, worktree):
            hits.append(
                Hit(
                    PTH_CAPTURE,
                    str(pth),
                    text.strip(),
                    f"imports from this editable install resolve into {worktree}",
                )
            )
    return hits


def docker_output(args: list[str]) -> str | None:
    """Run a read-only docker query; None when docker is absent or fails."""
    try:
        result = subprocess.run(  # list-form argv, no shell
            ["docker", *args], capture_output=True, text=True, timeout=20, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def bind_sources(container: str, docker: DockerRunner) -> list[str]:
    """The host paths a container bind-mounts. Named volumes are not paths."""
    output = docker(
        [
            "inspect",
            "--format",
            '{{range .Mounts}}{{if eq .Type "bind"}}{{println .Source}}{{end}}{{end}}',
            container,
        ]
    )
    return [line.strip() for line in (output or "").splitlines() if line.strip()]


def _under(path: str, root: Path) -> bool:
    """True when ``path`` is ``root`` or sits beneath it — not merely prefixed."""
    base = str(root).rstrip("/")
    return path == base or path.startswith(f"{base}/")


def docker_hits(worktree: Path, docker: DockerRunner) -> list[Hit]:
    """Containers that bind-mount a path inside ``worktree``.

    The compose ``working_dir`` label narrows the candidates cheaply, but it is
    not the breakage on its own. A shared bench container under one fixed
    compose project outlives every worktree, so its label names whichever tree
    happened to run ``compose up`` first — and blocking that tree's teardown for
    a container it does not own is a false positive that never clears. What
    actually breaks is a *bind mount*: with the source gone, docker recreates the
    deleted path as root-owned directories to materialise it.
    """
    output = docker(
        [
            "ps",
            "-a",
            "--filter",
            f"label={WORKING_DIR_LABEL}={worktree}",
            "--format",
            "{{.ID}}\t{{.Names}}",
        ]
    )
    hits = []
    for line in (output or "").splitlines():
        container, _, name = line.partition("\t")
        if not container:
            continue
        captured = [source for source in bind_sources(container, docker) if _under(source, worktree)]
        if not captured:
            continue
        hits.append(
            Hit(
                DOCKER_CAPTURE,
                f"{container} ({name})" if name else container,
                f"bind mount {captured[0]}",
                "docker recreates this path as root-owned dirs on restart",
            )
        )
    return hits


def check_worktree(
    worktree: Path, venvs: Iterable[Path], docker: DockerRunner | None = None
) -> list[Hit]:
    """Everything that would break, or be resurrected, by removing ``worktree``.

    The worktree's own database is deliberately NOT here: it is state the
    worktree owns and teardown drops, not capture that breaks another checkout.
    Counting it would block every teardown of every worktree forever. See
    :func:`database_hits`.
    """
    hits: list[Hit] = []
    for venv in venvs:
        hits.extend(venv_hits(venv, worktree))
    if docker is not None:
        hits.extend(docker_hits(worktree, docker))
    return hits


# ---------------------------------------------------------------------------
# the worktree's database on the shared test container
# ---------------------------------------------------------------------------


def postgres_containers(docker: DockerRunner) -> list[tuple[str, str]]:
    """Running containers that are a Postgres, as ``(container, superuser)``.

    The superuser comes from the image's own ``POSTGRES_USER`` rather than a
    constant, because the name differs per repo (``grantspider``,
    ``aigranthelper``) and this file is a byte-identical copy in all of them. A
    container with no ``POSTGRES_USER`` is not a Postgres, and is never exec'd
    into. A container docker will not describe is a refusal, not a skip: it may
    be the bench, and skipping it reads as "it holds nothing".
    """
    listing = docker(["ps", "--format", "{{.Names}}"])
    found = []
    for container in (listing or "").split():
        env = docker(
            ["inspect", "--format", "{{range .Config.Env}}{{println .}}{{end}}", container]
        )
        if env is None:
            raise CouldNotLook(f"docker did not answer `docker inspect {container}`")
        for line in env.splitlines():
            key, _, value = line.partition("=")
            if key == "POSTGRES_USER" and value:
                found.append((container, value))
                break
    return found


@dataclass(frozen=True)
class Ownership:
    """Which database names one worktree owns — the only names teardown may drop.

    A worktree can own more than one: aigranthelper keeps two per checkout, and
    the second stem (``test_research``) shares no prefix with the project name.
    The doctor cannot be told them — this file is a byte-identical copy in every
    repo, so per-repo configuration is not available to it. What every database
    a worktree owns *does* share is the derivation in ``worktree_db.derive``:

    * a short name gets ``_<slug>`` appended verbatim;
    * a name that overflowed the 63-byte identifier limit gets ``_<digest>``,
      the digest taken over the worktree's path;
    * a worktree outside ``.claude/worktrees/`` always gets ``_<digest>``, and
      never owns the bare ``_<slug>``: a home worktree may (OS#555).

    ``worktree_db.owned_suffixes`` says which of them apply, so matching on the suffix finds
    every database it owns with no per-repo knowledge at all — on this
    checkout's own bench. A match is a claim, not yet ownership: another live
    worktree can match the same name, and :func:`_settled` decides. Anywhere else the ``_<slug>`` suffix is no evidence:
    another repo's worktree of the same name derives it too. So the suffix is
    only ever matched against a container :func:`bench_checkout` places in this
    checkout (OS#480).
    """

    #: A name the caller supplied outright — matched exactly, nothing derived.
    exact: str | None = None
    #: The suffixes ``worktree_db.derive`` can append for this worktree.
    suffixes: tuple[str, ...] = ()

    def matches(self, database: str) -> bool:
        if self.exact is not None:
            return database == self.exact
        return any(database.endswith(suffix) for suffix in self.suffixes)


#: A tree with no worktree-owned databases at all: a primary checkout, or a repo
#: that has not picked up ``worktree_db.py``.
UNOWNED = Ownership()


def _suffix_claims(module, root: Path, primary: Path) -> Ownership:
    """The suffixes ``worktree_db.derive`` can append for a tree at ``root``.

    The one place either verb turns a path into database names. ``teardown``
    reaches it forwards through :func:`_ownership`; the sweep reaches it for a
    tree it already knows is linked, because git said so.
    """
    return Ownership(suffixes=module.owned_suffixes(root, primary))


def _ownership(worktree: Path) -> Ownership:
    """The names ``worktree`` owns, derived from its path — see :class:`Ownership`.

    A tree that is not a *linked* worktree owns nothing. The primary checkout's
    unsuffixed database is the shared bench every session gates against;
    reporting it as state teardown drops would be an invitation to destroy it.

    Raises :class:`CouldNotLook` when the derivation is missing, rather than
    folding that into ``UNOWNED``. The sentinel means *this tree owns no
    databases*, which is a finding; a doctor that cannot derive any name at all
    has made no finding, and the two must not share a return value (OS#305).
    """
    module = require_worktree_db()
    if not module.is_linked_worktree(worktree):
        return UNOWNED
    root = module.toplevel(worktree) or worktree
    claims = _suffix_claims(module, root, checkout_of(worktree))
    if module.SUFFIX in claims.suffixes:
        # A worktree named `test` derives the very suffix every *bench* name
        # ends with — `<project>_test`, for this repo and for every other repo
        # sharing the container. Nothing in the name distinguishes the two, so
        # rather than guess, the doctor claims only the one name it is certain
        # of and discovers no further stems.
        return Ownership(exact=module.database_name(worktree))
    return claims


#: Every database the server knows. The doctor filters the listing itself, since
#: what a worktree owns is a question about its path, not one postgres can answer.
LIST_DATABASES = "SELECT datname FROM pg_database"


def _psql(container: str, user: str, sql: str) -> list[str]:
    """A ``docker exec`` argv running one query through the maintenance database."""
    return ["exec", container, "psql", "-U", user, "-d", MAINTENANCE_DB, "-tAc", sql]


def _listed(answer: str | None) -> list[str]:
    """The database names in a ``psql -tA`` listing, in a stable order."""
    return sorted(line.strip() for line in (answer or "").splitlines() if line.strip())


def _marked_checkout(path: str) -> Path | None:
    """The primary checkout a path names by the estate layout, or None.

    ``<primary>/.claude/worktrees/<name>[/...]`` names ``<primary>`` whether or
    not the worktree still exists — the same rule :func:`uncapture_path` reads.
    """
    index = path.find(WORKTREE_MARKER)
    return Path(path[:index]) if index > 0 else None


def compose_working_dir(container: str, docker: DockerRunner) -> str | None:
    """The directory ``docker compose`` ran in for ``container``, or None if unlabelled.

    A container docker will not describe is a refusal, as in
    :func:`postgres_containers`: it may be this checkout's bench.
    """
    answer = docker(
        ["inspect", "--format", '{{index .Config.Labels "' + WORKING_DIR_LABEL + '"}}', container]
    )
    if answer is None:
        raise CouldNotLook(f"docker did not answer `docker inspect {container}` for its labels")
    return answer.strip() or None


def bench_checkout(container: str, docker: DockerRunner) -> Path | None:
    """The primary checkout whose bench ``container`` is, or None when nothing says.

    The compose ``working_dir`` label is the one record a container carries of
    where it came from. On an estate bench it is the primary checkout or one of
    its worktrees — whichever ran ``compose up`` first (see
    :func:`docker_hits`), so possibly a worktree long gone. Git places a path
    that still exists; the ``.claude/worktrees/`` layout places one that does
    not. Anything else — no label, or a removed directory outside that layout —
    is unplaced, and an unplaced container is never assumed to be anyone's.
    """
    label = compose_working_dir(container, docker)
    if label is None:
        return None
    path = Path(label)
    owner = primary_checkout(path) if path.is_dir() else None
    owner = owner or _marked_checkout(label)
    return owner.resolve() if owner is not None else None


@dataclass(frozen=True)
class Benches:
    """Every running Postgres, sorted by whose bench it is.

    Only ``own`` is ever a source of names to drop. ``foreign`` containers are
    never exec'd into; ``unplaced`` ones are listed only so a name this checkout
    would claim can stop the verb (:func:`refuse_unplaced_claims`).
    """

    #: ``(container, superuser, databases)`` on this checkout's own benches.
    own: tuple[tuple[str, str, tuple[str, ...]], ...]
    #: The same, for containers no label places in any checkout.
    unplaced: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    #: ``(container, checkout)`` for benches another checkout owns.
    foreign: tuple[tuple[str, Path], ...] = ()


def refuse_unplaced_claims(benches: Benches, claims: Callable[[str], bool]) -> None:
    """Refuse when a container nothing places holds a name this checkout would claim.

    Such a database may be this worktree's, on a bench started outside
    compose, or another repo's that shares the slug. Nothing tells the two
    apart, so nothing on that container is dropped and the verb could not look.
    """
    for container, _, databases in benches.unplaced:
        claimed = [database for database in databases if claims(database)]
        if claimed:
            raise CouldNotLook(
                f"{container} holds {', '.join(claimed)}, a name this checkout's worktrees "
                f"derive, but no `{WORKING_DIR_LABEL}` label places it in any checkout — "
                "so it cannot be told from another repo's, and nothing on it was dropped"
            )


def checkout_of(worktree: Path) -> Path:
    """The primary checkout ``worktree`` belongs to — the one whose benches it may use."""
    owner = primary_checkout(worktree) or _marked_checkout(str(worktree))
    if owner is None:
        raise CouldNotLook(
            f"cannot tell which checkout owns {worktree}, so cannot tell its bench "
            "from another repo's"
        )
    return owner.resolve()


@dataclass(frozen=True)
class Holdings:
    """What a teardown drops, and what it matched and leaves standing, each with the reason."""

    held: tuple[tuple[str, str, str], ...] = ()
    left: tuple[str, ...] = ()


def _holdings(worktree: Path, docker: DockerRunner, name: str | None) -> Holdings:
    """Every database ``worktree`` owns, and those it only might.

    Listing every database and filtering here — rather than asking after one
    name — is what lets a worktree own N of them without the doctor knowing any
    repo's stems. See :class:`Ownership`. The listing reads only this
    checkout's own benches: a suffix match is evidence only on a container the
    worktree's own repo runs, because another repo's worktree of the same name
    derives the same suffix (OS#480).

    The listing is :func:`_database_listings`, the sweep's, so a docker that
    cannot say what the bench holds raises :class:`CouldNotLook` here too rather
    than answer "nothing" (OS#502). An ``UNOWNED`` tree returns before docker is
    asked: its answer comes from the path alone, and no listing could change it.

    Whether the repo declares no bench is read from the primary checkout, not
    from ``worktree``: a branch's copy of the declaration is not the repo's word.

    A name is held only when :func:`_settled` gives it to this worktree alone. One
    it leaves open between live worktrees is left standing and said aloud, and so
    is this worktree's former name (OS#555).
    """
    ownership = Ownership(exact=name) if name is not None else _ownership(worktree)
    if ownership == UNOWNED:
        return Holdings()
    home = checkout_of(worktree)
    benches = _database_listings(docker, home=home, benchless=declares_no_bench(home))
    refuse_unplaced_claims(benches, ownership.matches)
    listed = [(c, user, database) for c, user, databases in benches.own for database in databases]
    if name is not None:
        return Holdings(tuple(row for row in listed if ownership.matches(row[2])))
    module = require_worktree_db()
    base = module.base_name(home)
    # A copy of a worktree is not in the list, so it holds nothing (OS#553).
    here = (module.toplevel(worktree) or worktree).resolve()
    _, linked = live_worktrees(home)
    trees = [_live_tree(module, path, home) for path in map(Path.resolve, linked)]
    held, left = [], []
    for row in listed:
        claims = _settled(row[2], trees, base)
        mine = next((claim for claim in claims if claim.path == here), None)
        if mine is None or (ownership.exact is not None and not ownership.matches(row[2])):
            continue
        if mine.former and mine.suffix == module.SUFFIX and not mine.certain:
            continue  # every bench name ends with this one, so the match says nothing
        if mine.former:
            left.append(f"{row[2]} ({row[0]}): a former name of this worktree's database (OS#555)")
        elif len(claims) > 1:
            others = ", ".join(sorted(str(claim.path) for claim in claims if claim != mine))
            left.append(f"{row[2]} ({row[0]}): {others} may own it")
        else:
            held.append(row)
    return Holdings(tuple(held), tuple(left))


def database_hits(
    worktree: Path, docker: DockerRunner, name: str | None = None
) -> list[Hit]:
    """The databases ``worktree`` owns on the shared test container.

    Reported as owned state, not as a blocker — see :func:`check_worktree`.
    """
    return [
        Hit(
            DATABASE_OWNED,
            f"{container} ({database})",
            f"database {database}",
            "left behind on the shared container when the worktree goes",
        )
        for container, _, database in _holdings(worktree, docker, name).held
    ]


def drop_database(worktree: Path, docker: DockerRunner, name: str | None = None) -> list[str]:
    """Name every database the worktree owns and drop them; return what went."""
    return drop_held(_holdings(worktree, docker, name).held, docker)


def drop_held(held: Iterable[tuple[str, str, str]], docker: DockerRunner) -> list[str]:
    """Drop already-named databases; return what was dropped.

    A drop docker answered with ``None`` — no docker, or a non-zero ``dropdb`` —
    is not a drop. Every database is still tried, and then
    :class:`DropsUnconfirmed` carries both lists.

    Separate from the naming because teardown must name them *before* the
    worktree goes and drop them *after* — every name is derived from the
    worktree's path, so nothing can work them out once it has been removed.

    Unlike ``repair`` — which reports docker work rather than doing it — this is
    reached only through an explicit ``teardown``, where dropping the database
    is the whole point of the verb. Nothing else on the container is touched.
    """
    dropped, unconfirmed = [], []
    for container, user, database in held:
        # ``--maintenance-db`` for the same reason as the probe's ``-d``, with
        # one addition: a client cannot drop the database it is connected to.
        answer = docker(
            [
                "exec",
                container,
                "dropdb",
                "--if-exists",
                "-U",
                user,
                "--maintenance-db",
                MAINTENANCE_DB,
                database,
            ]
        )
        (unconfirmed if answer is None else dropped).append(f"{database} ({container})")
    if unconfirmed:
        raise DropsUnconfirmed(dropped, unconfirmed)
    return dropped


def report_drops(held: Iterable[tuple[str, str, str]], docker: DockerRunner) -> int:
    """Drop ``held``, print each outcome, and return 0 or :data:`DROP_UNCONFIRMED`.

    A confirmed drop goes to stdout as ``dropped <name>``; an unconfirmed one to
    stderr, with the command that can still find it.
    """
    try:
        dropped, unconfirmed = drop_held(held, docker), []
    except DropsUnconfirmed as partial:
        dropped, unconfirmed = partial.dropped, partial.unconfirmed
    for name in dropped:
        print(f"dropped {name}")
    for name in unconfirmed:
        print(
            f"NOT dropped {name} — docker did not confirm the drop. It may still be on "
            "the container: run `worktree_doctor.py sweep` to find it.",
            file=sys.stderr,
        )
    return DROP_UNCONFIRMED if unconfirmed else 0


# ---------------------------------------------------------------------------
# sweep — the databases whose worktree is already gone
# ---------------------------------------------------------------------------
#
# Everywhere else the doctor acts on a name it *derived* from a path it can see.
# Here the path is gone — that is the whole premise — so the only question left
# is which names nothing live accounts for. That is an inference from absence,
# and it is the one place in this family where the doctor could destroy
# something it did not positively derive. Hence: it reports by default, it shows
# which live worktree each database was matched against so the inference can be
# audited, and it drops nothing it cannot attribute to this repo's own stems.


class CouldNotLook(RuntimeError):
    """A verb could not look — never to be reported as having found nothing.

    Shared by ``sweep`` and ``teardown`` because the rule is: "I found nothing"
    and "I could not look" must never print the same. Which verb was asking is
    the caller's to say; that it could not look is the same fact either way.
    """


@dataclass(frozen=True)
class Candidate:
    """A database in this repo's derivation shape, and the live tree claiming it."""

    container: str
    user: str
    database: str
    #: The live worktree whose path derives this name. None is the whole finding,
    #: unless one of the next two says why nothing can be concluded from it.
    claimed_by: Path | None
    #: A live worktree outside ``.claude/worktrees/`` whose bare name this is — what
    #: its database was called before OS#555, and still is under an older
    #: ``worktree_db.py``. No claim, so no teardown drops it; reason enough not to
    #: call it an orphan while that tree stands.
    formerly: Path | None = None
    #: The live worktrees that could each own it, when nothing tells them apart.
    contested: tuple[Path, ...] = ()

    @property
    def held(self) -> tuple[str, str, str]:
        """The triple :func:`drop_held` drops."""
        return (self.container, self.user, self.database)


@dataclass(frozen=True)
class LiveTree:
    """A linked worktree git still knows about, and the names it accounts for."""

    path: Path
    #: The verbatim ``_<slug>`` its name derives — "" when it derives none.
    suffix: str
    ownership: Ownership
    #: The bare ``_<slug>`` a tree outside the home does not own — "" for a home tree.
    former: str = ""


@dataclass(frozen=True)
class Reconciliation:
    """What the container holds, sorted by whether this repo can account for it."""

    candidates: tuple[Candidate, ...]
    #: Databases outside this repo's stems — another repo's, or hand-made. Never
    #: dropped: the doctor has no derivation that could have written them.
    unattributed: tuple[str, ...]
    #: The primary checkout whose bench declaration answered an empty listing —
    #: set only when the repo declares no bench and no Postgres was running, so
    #: that pass never reads like a bench that was asked and held nothing.
    no_bench: Path | None = None
    #: ``(container, checkout)`` for the benches another checkout owns — never
    #: read, and printed so the operator can see what the sweep left alone.
    foreign: tuple[tuple[str, Path], ...] = ()

    @property
    def orphans(self) -> tuple[Candidate, ...]:
        return tuple(
            candidate
            for candidate in self.candidates
            if candidate.claimed_by is None
            and candidate.formerly is None
            and not candidate.contested
        )


#: Databases the server creates for itself. Nobody's bench, so listing them as
#: unattributable would be noise on every run.
SYSTEM_DATABASES = frozenset({"postgres", "template0", "template1"})


def live_worktrees(repo: Path) -> tuple[Path, list[Path]]:
    """``(primary checkout, linked worktrees)`` as git currently knows them.

    ``git worktree list`` always names the main worktree first. A failure raises
    rather than returning nothing, because nothing is the answer that makes every
    database on the container look unclaimed.
    """
    trees = [path for path, _ in worktree_checkouts(repo)]
    return trees[0], trees[1:]


def worktree_checkouts(repo: Path) -> list[tuple[Path, str | None]]:
    """Every worktree git lists, main first, with the branch it has checked out.

    The branch is None for a detached HEAD — the shape of a ``.baseline`` or
    ``.review`` sibling. Raises :class:`CouldNotLook` rather than answer empty.
    """
    try:
        result = subprocess.run(  # list-form argv, no shell
            ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=_clean_git_env(),
        )
    except OSError as failure:
        raise CouldNotLook(f"git could not be run in {repo}: {failure}") from failure
    if result.returncode != 0:
        raise CouldNotLook(f"git could not list the worktrees of {repo}: {result.stderr.strip()}")
    trees: list[tuple[Path, str | None]] = []
    for line in result.stdout.splitlines():
        if line.startswith("worktree "):
            trees.append((Path(line[len("worktree ") :].strip()), None))
        elif line.startswith("branch refs/heads/") and trees:
            trees[-1] = (trees[-1][0], line[len("branch refs/heads/") :].strip())
    if not trees:
        raise CouldNotLook(f"{repo} is not inside a git checkout")
    return trees


def _live_tree(module, path: Path, primary: Path) -> LiveTree:
    """One worktree git listed, with the names its path derives."""
    slug = module.sanitize(path.name)
    bare = f"_{slug}" if slug else ""
    ownership = _suffix_claims(module, path, primary)
    if bare in ownership.suffixes:
        return LiveTree(path, bare, ownership)
    return LiveTree(path, "", ownership, former=bare)


#: What is left of ``test_research`` when a worktree named ``research`` matches it.
#: No repo has a stem of this one word, and several have one that begins with it, so
#: a name it is left of is the primary checkout's own bench, or another tree's.
NO_STEM = "test"


@dataclass(frozen=True)
class Claim:
    """One live worktree's match on a database name."""

    path: Path
    suffix: str
    #: The name is exactly what this tree derives on the repo's own stem.
    certain: bool
    #: A match on the bare name of a tree outside the home, which no longer derives it.
    former: bool


def _claims(database: str, trees: Sequence[LiveTree], base: str) -> list[Claim]:
    claims = []
    for tree in trees:
        for suffix in {*tree.ownership.suffixes, tree.former} - {""}:
            if database.endswith(suffix) and database.removesuffix(suffix) != NO_STEM:
                certain = database == f"{base}{suffix}"
                former = suffix == tree.former
                claims.append(Claim(tree.path, suffix, certain, former))
    return claims


def _settled(database: str, trees: Sequence[LiveTree], base: str) -> list[Claim]:
    """Who owns ``database``: one claim when that is settled, more when it is open.

    One worktree's suffix can end another's name: ``repo_test_ci_lock`` ends with
    ``_lock``, and ``test_research_lock`` with both ``_lock`` and ``_research_lock``.
    How much of the name a suffix covers does not decide it, because the rest may
    be the tail of a stem. Being exactly what a tree derives on the repo's own stem
    does. On any other stem, which the doctor cannot know, several claims stay
    several (OS#555).

    A former name yields to a tree that derives the same name today.

    Only :data:`NO_STEM` keeps a worktree from matching the bare name of a second
    stem, so a stem of three words or more whose tail is a worktree's whole name,
    ``test_big_research`` and ``research``, is still read as that worktree's.
    """
    claims = _claims(database, trees, base)
    claims = [claim for claim in claims if claim.certain] or claims
    current = {claim.suffix for claim in claims if not claim.former}
    return [claim for claim in claims if not (claim.former and claim.suffix in current)]


def _candidate(
    container: str, user: str, database: str, trees: Sequence[LiveTree], base: str
) -> Candidate:
    claims = _settled(database, trees, base)
    if len(claims) > 1:
        contested = tuple(sorted(claim.path for claim in claims))
        return Candidate(container, user, database, None, contested=contested)
    claimed = next((claim.path for claim in claims if not claim.former), None)
    formerly = next((claim.path for claim in claims if claim.former), None)
    return Candidate(container, user, database, claimed, formerly)


def _revealed_stem(database: str, tree: LiveTree, bench_suffix: str) -> str | None:
    """The stem standing in front of a live worktree's verbatim suffix.

    A repo can own more than one stem — aigranthelper's ``test_research`` shares
    nothing with its project name — and this file is a byte-identical copy in
    every repo, so it cannot be told them. A live worktree reveals them instead:
    every database it owns ends with the suffix its own path derives.

    Only the verbatim ``_<slug>`` reveals anything, and only a home worktree has
    one. The digest form cannot: a
    shortened name is ``<stem>_<cut-slug>_<digest>``, so what precedes the digest
    is the slug, not a stem. Nor can a worktree named ``test``, which derives the
    very suffix every bench name ends with — read as a revelation,
    ``<project>_test`` would yield the stem ``<project>``, and every bench on the
    container would then look like an orphan of it. Same refusal as
    :func:`_ownership`: where the name is ambiguous, discover nothing.
    """
    if not tree.suffix or tree.suffix == bench_suffix:
        return None
    if not database.endswith(tree.suffix) or len(database) <= len(tree.suffix):
        return None
    stem = database[: -len(tree.suffix)]
    return None if stem == NO_STEM else stem


def _stems(module, primary: Path, trees: Sequence[LiveTree], databases: Iterable[str]) -> set[str]:
    """Every stem this repo owns: its own, plus whatever a live worktree reveals."""
    stems = {module.base_name(primary)}
    for database in databases:
        for tree in trees:
            revealed = _revealed_stem(database, tree, module.SUFFIX)
            if revealed:
                stems.add(revealed)
    return stems


def _attributed(module, database: str, stems: Iterable[str]) -> str | None:
    """The stem ``database`` was derived from, or None when nothing here owns it.

    ``derive`` only ever writes ``<stem>_<slug>`` or ``<stem>_<cut-slug>_<digest>``,
    every character of it inside the alphabet ``sanitize`` folds to. A name
    outside that shape was not written by the derivation, so nothing here can
    attribute it — and what cannot be attributed is reported, never dropped.

    A bare stem never matches: the shared bench carries no suffix, so no worktree
    ever derived it. That is what keeps ``<project>_test`` out of the result by
    construction rather than by special case.
    """
    if module.sanitize(database) != database:
        return None
    for stem in sorted(stems, key=len, reverse=True):
        if database.startswith(f"{stem}_") and len(database) > len(stem) + 1:
            return stem
    return None


#: The repo-owned file, at the primary checkout's root, in which a repo with no
#: Postgres test bench of its own says so (OS#716). This file is a byte-identical
#: copy in every repo, so it cannot know which repos keep a bench; the repo has
#: to tell it. Its one meaningful line is ``none``; ``#`` lines are comments.
BENCH_DECLARATION = ".worktree-bench"


def declares_no_bench(root: Path | None) -> bool:
    """True only when ``root`` holds a well-formed declaration that it has no bench.

    Fails closed: an absent, unreadable or malformed declaration — anything but
    exactly one non-comment line reading ``none`` — means "has a bench", so the
    refusal for a missing Postgres stands wherever a repo has not said otherwise.
    """
    if root is None:
        return False
    try:
        text = (root / BENCH_DECLARATION).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    values = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    return values == ["none"]


def _database_listings(docker: DockerRunner, *, home: Path, benchless: bool = False) -> Benches:
    """Every running Postgres, placed by :func:`bench_checkout`, with what it holds.

    ``home`` is this repo's primary checkout. Another checkout's bench is never
    asked anything: a database there is never this repo's to name or drop,
    whatever its suffix (OS#480). An unplaced one is listed, and the caller
    refuses if it holds a name this repo would claim.

    Every silence is a refusal. ``docker`` answers None when it is absent or
    unhappy, which by the time it reaches a caller is indistinguishable from an
    empty answer — and an empty answer here reads as "nothing is orphaned". So
    is a docker running no Postgres of this checkout's: a stopped bench still
    holds its databases while another repo's runs beside it.

    The one exception is ``benchless``: in a repo that declares no bench (see
    :func:`declares_no_bench`), a docker that answered ``ps`` and runs no
    Postgres of this repo's holds nothing of this repo's, so the empty listing
    is the answer. A docker that does not answer, or a Postgres that will not
    describe or list itself, still refuses there.
    """
    if docker(["ps", "--format", "{{.Names}}"]) is None:
        raise CouldNotLook("docker did not answer `docker ps` — is the daemon running?")
    own, unplaced, foreign = [], [], []
    for container, user in postgres_containers(docker):
        owner = bench_checkout(container, docker)
        if owner is not None and owner != home:
            foreign.append((container, owner))
            continue
        answer = docker(_psql(container, user, LIST_DATABASES))
        if answer is None:
            raise CouldNotLook(f"{container} did not answer `{LIST_DATABASES}`")
        (own if owner == home else unplaced).append((container, user, tuple(_listed(answer))))
    if not own and not benchless:
        raise CouldNotLook(
            f"no running Postgres container is {home}'s bench — a stopped bench still "
            "holds every database it ever had, so none of them can be named or ruled out"
        )
    return Benches(tuple(own), tuple(unplaced), tuple(foreign))


def reconcile(repo: Path, docker: DockerRunner) -> Reconciliation:
    """Match every database on the container against the worktrees git still lists."""
    module = require_worktree_db()
    primary, linked = live_worktrees(repo)
    trees = [_live_tree(module, path, primary) for path in linked]
    benchless = declares_no_bench(primary)
    benches = _database_listings(docker, home=primary.resolve(), benchless=benchless)
    listings = benches.own
    everything = [database for _, _, databases in listings for database in databases]
    stems = _stems(module, primary, trees, everything)
    refuse_unplaced_claims(
        benches, lambda database: _attributed(module, database, stems) is not None
    )
    candidates = [
        _candidate(container, user, database, trees, module.base_name(primary))
        for container, user, databases in listings
        for database in databases
        if _attributed(module, database, stems) is not None
    ]
    named = {candidate.database for candidate in candidates}
    return Reconciliation(
        tuple(candidates),
        tuple(sorted(set(everything) - named - SYSTEM_DATABASES)),
        no_bench=primary if benchless and not listings else None,
        foreign=benches.foreign,
    )


def _no_bench_running(root: Path) -> str:
    """What a sweep says when a benchless repo's empty listing was the answer."""
    return f"{root} declares no bench in {BENCH_DECLARATION} and runs no Postgres of its own"


def sweep_candidates(repo: Path, docker: DockerRunner) -> list[Candidate]:
    """Every database in this repo's shape, with the live tree that claims it."""
    return list(reconcile(repo, docker).candidates)


def format_candidate(candidate: Candidate) -> str:
    """One reconciled database and what it was matched against — the audit trail."""
    if candidate.formerly is not None:
        return (
            f"  keep    {candidate.database} ({candidate.container})\n"
            f"            former name: {candidate.formerly} stands outside .claude/worktrees/ and "
            "no longer derives it (OS#555); an orphan once that tree is gone"
        )
    if candidate.contested:
        return (
            f"  keep    {candidate.database} ({candidate.container})\n"
            f"            open between: {', '.join(map(str, candidate.contested))} — "
            "kept while more than one of them stands"
        )
    if candidate.claimed_by is None:
        return (
            f"  ORPHAN  {candidate.database} ({candidate.container})\n"
            "            matched: no live worktree derives this name"
        )
    return (
        f"  keep    {candidate.database} ({candidate.container})\n"
        f"            matched: {candidate.claimed_by}"
    )


def report_reconciliation(found: Reconciliation) -> None:
    """Print the whole working — what was matched, what was not, what is unclaimed."""
    print(f"{len(found.candidates)} database(s) in this repo's derivation shape:\n")
    print("\n".join(format_candidate(candidate) for candidate in found.candidates) or "  (none)")
    if found.unattributed:
        print("\nOutside this repo's stems — left alone, never dropped:")
        print("\n".join(f"    {name}" for name in found.unattributed))
    if found.foreign:
        print("\nAnother checkout's bench — not read, never dropped:")
        print("\n".join(f"    {container} ({owner})" for container, owner in found.foreign))


def sweep(repo: Path, docker: DockerRunner, drop: bool = False) -> int:
    """Report the databases no live worktree accounts for; drop them only if asked.

    Non-zero means orphans were found and left standing — a question the operator
    still has to answer. Answering it with ``--drop`` exits 0, or
    :data:`DROP_UNCONFIRMED` when docker did not confirm a drop.
    """
    found = reconcile(repo, docker)
    if found.no_bench is not None:
        print(f"{_no_bench_running(found.no_bench)} — there was nothing to reconcile")
        return 0
    report_reconciliation(found)
    if not found.orphans:
        print("\nNo orphans — every database in this repo's shape has a live worktree.")
        return 0
    if not drop:
        print(
            f"\n{len(found.orphans)} orphan(s). Nothing was dropped: this is a match on "
            "absence, not a derivation.\nAudit the pairing above, then re-run with --drop."
        )
        return 1
    print()
    return report_drops([candidate.held for candidate in found.orphans], docker)


# ---------------------------------------------------------------------------
# repair
# ---------------------------------------------------------------------------


def repair_shebang(script: Path) -> str | None:
    """Repoint a captured shebang at the owning checkout. None if it was fine."""
    line = shebang(script)
    if line is None:
        return None
    fixed = uncapture_path(line)
    if fixed is None or fixed == line:
        return None
    body = script.read_bytes()
    script.write_bytes(fixed.encode("utf-8") + body[body.index(b"\n") :])
    return fixed


def _repair_pth_line(line: str) -> str:
    """Repoint one ``.pth`` entry, keeping its line ending exactly as it was."""
    entry = line.rstrip("\r\n")
    fixed = uncapture_path(entry)
    return line if fixed is None else fixed + line[len(entry) :]


def repair_pth(pth: Path) -> str | None:
    """Repoint captured ``.pth`` entries at the owning checkout. None if fine.

    A file with nothing captured is left byte-for-byte alone — a rewrite that
    "only" normalises a missing trailing newline is still a write to shared
    state, and it would make every run look like it repaired something.
    """
    text = pth.read_text(encoding="utf-8")
    fixed = "".join(_repair_pth_line(line) for line in text.splitlines(keepends=True))
    if fixed == text:
        return None
    pth.write_text(fixed, encoding="utf-8")
    return fixed.strip()


def repair_venv(venv: Path) -> list[str]:
    """Fix every captured shebang and ``.pth`` in one venv; report what changed."""
    fixed = []
    for script in console_scripts(venv):
        repaired = repair_shebang(script)
        if repaired is not None:
            fixed.append(f"shebang  {script} -> {repaired.removeprefix('#!')}")
    for pth in pth_files(venv):
        repaired = repair_pth(pth)
        if repaired is not None:
            fixed.append(f"editable {pth} -> {repaired}")
    return fixed


def stale_container_report(docker: DockerRunner) -> list[str]:
    """Containers whose compose ``working_dir`` is gone — reported, never removed.

    Removing a container is a state change on something a human may still be
    using, so the doctor hands back the exact command instead of running it.
    """
    output = docker(
        ["ps", "-a", "--format", '{{.ID}}\t{{.Names}}\t{{.Label "' + WORKING_DIR_LABEL + '"}}']
    )
    report = []
    for line in (output or "").splitlines():
        fields = line.split("\t")
        if len(fields) < 3:
            continue
        container, name, working_dir = fields[0], fields[1], fields[2]
        if not working_dir or Path(working_dir).is_dir():
            continue
        report.append(f"docker rm -f {container}    # {name} — working_dir {working_dir} is gone")
    return report


def is_root_owned(path: Path) -> bool:
    try:
        return path.stat().st_uid == 0
    except OSError:
        return False


def skeleton_report(repo: Path, is_root_owned: Callable[[Path], bool] = is_root_owned) -> list[str]:
    """Worktree paths with no git link left — docker bind-mount skeletons.

    Root-owned ones get a ``sudo`` line to copy. The doctor never escalates.
    """
    worktrees = repo / ".claude" / "worktrees"
    if not worktrees.is_dir():
        return []
    report = []
    for path in sorted(worktrees.iterdir()):
        if not path.is_dir() or (path / ".git").exists():
            continue
        prefix = "sudo " if is_root_owned(path) else ""
        report.append(f"{prefix}rm -rf {path}    # worktree skeleton, no git link")
    return report


def is_tracked(worktree: Path, relative: str) -> bool:
    """True when git has ``relative`` under version control inside ``worktree``.

    A tracked path is by definition not the launcher's scaffolding, whatever its
    name — grantspider commits its ``.envrc``. Asking git makes the rule true
    rather than assumed, and an unanswerable git reads as *tracked*: the cost of
    keeping a file that could have gone is a retry, the cost of deleting one
    that should have stayed is the operator's work. Only exit 1, git's "did not
    match", is untracked; any other exit (128 for a corrupt index or an
    unreadable repository) is git failing to answer — the rule
    ``new-session.sh`` keeps for the same question.
    """
    try:
        result = subprocess.run(  # list-form argv, no shell
            ["git", "-C", str(worktree), "ls-files", "--error-unmatch", "--", relative],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env=_clean_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return True
    return result.returncode != 1


def clear_launcher_scaffolding(worktree: Path) -> list[str]:
    """Delete only what ``new-session.sh`` wrote, so it cannot block the removal.

    Deliberately not ``--force``: that discards uncommitted work, the exact loss
    this family exists to prevent. Only the launcher's own symlink and file go —
    a real ``.venv`` *directory* is left alone, because the launcher never
    writes one and deleting a whole environment is no longer scaffolding, and a
    *tracked* path is left alone because it belongs to the repository rather
    than to the launcher. Every other untracked file still refuses the removal.
    """
    cleared = []
    for artifact in LAUNCHER_ARTIFACTS:
        path = worktree / artifact
        if not (path.is_symlink() or path.is_file()):
            continue
        if is_tracked(worktree, artifact):
            continue
        path.unlink()
        cleared.append(artifact)
    return cleared


def dirty_paths(worktree: Path) -> list[str] | None:
    """The paths ``git status`` reports in ``worktree`` — what would refuse a removal.

    ``None`` when git could not be asked, which the caller must read as "there
    may be work here", never as "the tree is clean".
    """
    try:
        result = subprocess.run(  # list-form argv, no shell
            ["git", "-C", str(worktree), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=_clean_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    # `XY path`: the status columns are fixed-width, the path starts at 3. A
    # quoted or renamed entry simply will not equal an artifact name, which
    # lands on the safe side — nothing is cleared.
    return [line[3:] for line in result.stdout.splitlines() if line.strip()]


def blocked_only_by_scaffolding(worktree: Path) -> bool:
    """True when the launcher's own artifacts are all that stands in git's way.

    Clearing is a mutation, so it must not happen on a removal that was going to
    be refused anyway (OS#286: a refused teardown changes nothing). No success
    case turns on this — if anything beyond the artifacts is dirty, git refuses
    whether or not they were cleared first.
    """
    dirty = dirty_paths(worktree)
    return dirty is not None and all(path in LAUNCHER_ARTIFACTS for path in dirty)


def remove_worktree(worktree: Path) -> None:
    """``git worktree remove`` — run from the checkout that owns the worktree.

    A refusal raises :class:`WorktreeRemovalRefused`, carrying git's own reason,
    rather than a raw ``CalledProcessError``: the operator is being told their
    work is uncommitted, which is a message, not a traceback.
    """
    if blocked_only_by_scaffolding(worktree):
        clear_launcher_scaffolding(worktree)
    owner = primary_checkout(worktree) or worktree.parent
    result = subprocess.run(  # list-form argv, no shell
        ["git", "-C", str(owner), "worktree", "remove", str(worktree)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=_clean_git_env(),
    )
    if result.returncode != 0:
        reason = result.stderr.strip() or result.stdout.strip()
        raise WorktreeRemovalRefused(reason or f"git worktree remove {worktree} failed")


def teardown(
    worktree: Path,
    venvs: Iterable[Path],
    docker: DockerRunner | None = None,
    remove: Callable[[Path], None] = remove_worktree,
    name: str | None = None,
) -> int:
    """Check, remove the worktree, then drop what it owned.

    0 is done; 1 refused, before anything changed; :data:`DROP_UNCONFIRMED` is a
    removed worktree with a drop docker did not confirm.

    Most recoverable step first, irreversible last — the ordering rule in the
    module docstring. The databases are *named* before the removal, because
    every name is derived from the worktree's path; they are *dropped* after it,
    because a removal git refuses must cost nothing (OS#286).

    Naming first is also what makes the OS#305 and OS#502 refusals safe:
    :class:`CouldNotLook` escapes from the naming step — a missing derivation, or
    a docker that cannot list the bench — so it lands before the removal and the
    worktree, the only thing that can still produce the names, is still there.
    """
    hits = check_worktree(worktree, venvs, docker=docker)
    if hits:
        report_capture(worktree, hits, "teardown refused")
        return 1
    owned = _holdings(worktree, docker, name) if docker is not None else Holdings()
    # Resolved before the removal: once the worktree is gone git cannot place it.
    root = primary_checkout(worktree)
    try:
        remove(worktree)
    except WorktreeRemovalRefused as refused:
        print(f"{worktree} was not removed — nothing was dropped:\n\n    {refused}")
        return 1
    print(f"removed {worktree}")
    if docker is None:
        # Silence here would read exactly like a worktree that owned nothing.
        print("--no-docker: this worktree's databases were neither named nor dropped")
        return 0
    code = report_drops(owned.held, docker)
    for database in owned.left:
        print(f"left {database} — `worktree_doctor.py sweep` lists it")
    if not owned.held and declares_no_bench(root):
        # Said aloud, so a benchless pass never reads like a bench that held nothing.
        print(f"{root} declares no bench in {BENCH_DECLARATION} — no database was dropped")
    return code


def repair_repo(repo: Path, docker: DockerRunner | None = None) -> tuple[list[str], list[str]]:
    """Repair ``repo``'s venv in place; return (what was fixed, what needs a human)."""
    fixed = repair_venv(venv_of(repo))
    manual = skeleton_report(repo)
    if docker is not None:
        manual.extend(stale_container_report(docker))
    return fixed, manual


# ---------------------------------------------------------------------------
# cleanup-merged — dispatch SKILL.md §5 as one command
# ---------------------------------------------------------------------------
#
# Every step is the hand sequence §5 documents, in its order, with its existence
# tests: absent is a pass, so a PR whose leftovers were already cleaned exits 0.
# A refusal (exit 1) and a "could not look" (exit 2) at any step that guards a
# deletion stop the sequence there, so nothing after it runs.

#: The outcome words every step line carries.
DONE, ABSENT, REFUSED, UNLOOKED = "done", "absent", "refused", "could not look"

#: What a worktree can leave beside itself: the dispatch playbook's
#: baseline-comparison tree, and the adversarial reviewer's scratch copy.
SIBLING_SUFFIXES = (".baseline", ".review")

GITHUB_SLUG = re.compile(r"github\.com/([^/]+/[^/]+)/pull/\d+")

VERDICTS = {
    0: "clean",
    1: "refused",
    2: "could not look",
    DROP_UNCONFIRMED: (
        "a database was not dropped — run `worktree_doctor.py sweep` once docker answers"
    ),
}


class CleanupStopped(RuntimeError):
    """A step refused; its line is already printed and nothing after it may run."""

    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class MergedPr:
    """A PR ``gh`` confirmed is merged, with the names every later step acts on."""

    number: int
    #: ``owner/repo``, read from the PR's own URL.
    slug: str
    head: str
    base: str


def _step(subject: str, outcome: str, detail: str = "") -> None:
    print(f"{subject}: {outcome}" + (f" — {detail}" if detail else ""))


def _refuse(subject: str, reason: str) -> NoReturn:
    _step(subject, REFUSED, reason)
    raise CleanupStopped(1)


def _gh(args: list[str], cwd: Path) -> str:
    """Run ``gh`` from ``cwd``. Any failure is "could not look", never an empty answer.

    gh finds its repository through git, so it gets the same scrubbed
    environment: an inherited GIT_DIR would aim it at the hook's repository.
    """
    try:
        result = subprocess.run(  # list-form argv, no shell
            ["gh", *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
            cwd=cwd,
            env=_clean_git_env(),
        )
    except (OSError, subprocess.SubprocessError) as failure:
        raise CouldNotLook(f"gh {' '.join(args)} could not run: {failure}") from failure
    if result.returncode != 0:
        reason = (result.stderr or result.stdout).strip()
        raise CouldNotLook(f"gh {' '.join(args)} failed: {reason}")
    return result.stdout


def _git(repo: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    """One git command in ``repo``, answered whatever its exit code."""
    try:
        return subprocess.run(  # list-form argv, no shell
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=_clean_git_env(),
        )
    except (OSError, subprocess.SubprocessError) as failure:
        raise CouldNotLook(f"git {' '.join(args)} could not run in {repo}: {failure}") from failure


def _said(result: subprocess.CompletedProcess[str]) -> str:
    return (result.stderr or result.stdout).strip()


def _trunks(primary: Path, slug: str, base: str) -> set[str]:
    """The branches no cleanup may delete: the base, the default, the checkout's own, the protected.

    A repo can have a trunk that is none of the first three: ``staging``, seen from a
    checkout on ``main`` cleaning a PR that merged to ``main``. GitHub's protection
    is what still names it.
    """
    default = ["repo", "view", slug, "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name"]
    protected = ["api", "--paginate", f"repos/{slug}/branches?protected=true", "--jq", ".[].name"]
    trunks = {base, _gh(default, primary).strip(), *_gh(protected, primary).split()}
    current = _git(primary, "symbolic-ref", "--quiet", "--short", "HEAD")
    if current.returncode == 0:
        trunks.add(current.stdout.strip())
    return trunks


def merged_pr(primary: Path, number: int) -> MergedPr:
    """Step 1: the PR is ``MERGED``, from this repo, and its head is no trunk.

    The trunk test is what keeps a promote (head ``staging``) or a back-merge
    (head ``main``) from reading as a merged feature branch to delete.
    """
    subject = f"PR #{number}"
    fields = "state,headRefName,baseRefName,isCrossRepository,url"
    raw = _gh(["pr", "view", str(number), "--json", fields], primary)
    try:
        view = json.loads(raw)
        state, head, base, url = view["state"], view["headRefName"], view["baseRefName"], view["url"]
    except (ValueError, KeyError, TypeError) as failure:
        raise CouldNotLook(f"gh pr view {number} answered {raw.strip()!r}") from failure
    if state != "MERGED":
        _refuse(subject, f"it is {state}, not MERGED — its branch is still the work")
    if view.get("isCrossRepository"):
        _refuse(subject, f"it came from a fork — {head} is not this checkout's branch")
    match = GITHUB_SLUG.search(url)
    if match is None:
        raise CouldNotLook(f"no owner/repo in PR #{number}'s url {url!r}")
    slug = match.group(1)
    trunks = _trunks(primary, slug, base)
    if head in trunks:
        _refuse(subject, f"its head {head} is a trunk ({', '.join(sorted(trunks))})")
    _step(subject, DONE, f"MERGED {head} into {base} on {slug}")
    return MergedPr(number, slug, head, base)


def no_open_children(primary: Path, pr: MergedPr) -> None:
    """Step 2: nothing open bases on the head. A refs-API delete under a child closes it."""
    subject = "open children"
    query = ["pr", "list", "--repo", pr.slug, "--base", pr.head, "--state", "open"]
    raw = _gh([*query, "--json", "number,url"], primary)
    try:
        children = [f"#{child['number']}" for child in json.loads(raw)]
    except (ValueError, KeyError, TypeError) as failure:
        raise CouldNotLook(f"gh pr list answered {raw.strip()!r}") from failure
    if children:
        _refuse(subject, f"{', '.join(children)} base on {pr.head} — retarget them first")
    _step(subject, ABSENT, f"no open PR bases on {pr.head}")


#: Every base a PR has had. A merged child's ``baseRefName`` is the trunk GitHub
#: retargeted it to, so its parent's branch survives only in these two events:
#: the automatic retarget (read back from a merged child on 2026-12-22) and a
#: change made by hand (read back from OS#509, which carries both).
BASE_CHANGES = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      timelineItems(
        first: 100
        itemTypes: [AUTOMATIC_BASE_CHANGE_SUCCEEDED_EVENT, BASE_REF_CHANGED_EVENT]
      ) {
        pageInfo { hasNextPage }
        nodes {
          ... on AutomaticBaseChangeSucceededEvent { oldBase }
          ... on BaseRefChangedEvent { oldBase: previousRefName }
        }
      }
    }
  }
}
"""


def _former_bases(primary: Path, slug: str, number: int) -> list[str]:
    """The branches PR ``number`` was based on before its present base, latest first."""
    owner, _, name = slug.partition("/")
    fields = ["-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}"]
    raw = _gh(["api", "graphql", "-f", f"query={BASE_CHANGES}", *fields], primary)
    try:
        items = json.loads(raw)["data"]["repository"]["pullRequest"]["timelineItems"]
        truncated = items["pageInfo"]["hasNextPage"]
        bases = [node["oldBase"] for node in items["nodes"]]
    except (ValueError, KeyError, TypeError) as failure:
        raise CouldNotLook(f"the timeline of PR #{number} answered {raw.strip()!r}") from failure
    if truncated:
        raise CouldNotLook(f"PR #{number} changed base over 100 times — not all of them were read")
    return bases[::-1]


def _merged_from(primary: Path, slug: str, branch: str) -> int | None:
    """The newest merged PR whose head was ``branch``, or None when none was."""
    query = ["pr", "list", "--repo", slug, "--head", branch, "--state", "merged"]
    raw = _gh([*query, "--json", "number"], primary)
    try:
        return max((pr["number"] for pr in json.loads(raw)), default=None)
    except (ValueError, KeyError, TypeError) as failure:
        raise CouldNotLook(f"gh pr list answered {raw.strip()!r}") from failure


def merged_ancestors(primary: Path, pr: MergedPr) -> list[int]:
    """The merged PRs ``pr`` was stacked on, the latest base first.

    A trunk is nobody's parent: a PR moved from one trunk to another was never
    stacked, and the merged PRs whose head is a trunk are promotes. ``_trunks``
    says what a trunk is, so an unprotected second trunk is not recognised.
    """
    trunks = _trunks(primary, pr.slug, pr.base)
    ancestors: list[int] = []
    children = [pr.number]
    while children:
        for branch in _former_bases(primary, pr.slug, children.pop(0)):
            if branch in trunks:
                continue
            parent = _merged_from(primary, pr.slug, branch)
            if parent is None:
                _step(f"ancestor {branch}", ABSENT, "no merged PR has it as its head")
            elif parent != pr.number and parent not in ancestors:
                ancestors.append(parent)
                children.append(parent)
    found = ", ".join(f"#{number}" for number in ancestors)
    _step("ancestors", DONE if found else ABSENT, found or f"PR #{pr.number} was stacked on none")
    return ancestors


def _checkouts(primary: Path) -> dict[Path, str | None]:
    return {path.resolve(): branch for path, branch in worktree_checkouts(primary)}


def _tear_down(
    path: Path, pr: MergedPr, checkouts: dict[Path, str | None], docker: DockerRunner
) -> int:
    """One tree through :func:`teardown`, whose refusal stops the sequence unchanged.

    Returns :data:`DROP_UNCONFIRMED` for a tree that went but left a database:
    nothing later depends on that drop, so the sequence carries on.
    """
    subject = f"teardown {path}"
    if not path.exists():
        _step(subject, ABSENT)
        return 0
    branch = checkouts.get(path.resolve())
    if branch not in (None, pr.head):
        _refuse(subject, f"it has {branch} checked out, not {pr.head} — not this PR's tree")
    code = teardown(path, default_venvs(path), docker=docker)
    if code == DROP_UNCONFIRMED:
        _step(subject, REFUSED, "removed, but a database was not dropped (above)")
        return code
    if code != 0:
        _step(subject, REFUSED, "the doctor refused it (above) — fix that, then re-run")
        raise CleanupStopped(code)
    _step(subject, DONE)
    return 0


def stray_siblings(primary: Path) -> list[Path]:
    """Every ``.baseline``/``.review`` worktree whose own worktree is gone."""
    trees = set(_checkouts(primary))
    return sorted(
        tree
        for tree in trees
        for suffix in SIBLING_SUFFIXES
        if tree.name.endswith(suffix) and Path(str(tree)[: -len(suffix)]) not in trees
    )


def cleanup_worktrees(
    primary: Path, pr: MergedPr, docker: DockerRunner, worktree: Path | None
) -> int:
    """Step 4: the PR's worktree and its siblings. Returns 1 for a stray left standing,
    or :data:`DROP_UNCONFIRMED` for a database a teardown did not drop.

    The worktree is the one named, else the one with the head branch checked
    out. A sibling of a worktree already gone cannot be tied to this PR, so it
    is reported rather than removed.
    """
    checkouts = _checkouts(primary)
    main = worktree or next((p for p, branch in checkouts.items() if branch == pr.head), None)
    undropped = 0
    if main is None:
        _step("worktree", ABSENT, f"no worktree has {pr.head} checked out")
    else:
        for path in (main, *(Path(f"{main}{suffix}") for suffix in SIBLING_SUFFIXES)):
            undropped = max(undropped, _tear_down(path, pr, checkouts, docker))
    strays = stray_siblings(primary)
    if strays:
        _step(
            "siblings",
            REFUSED,
            f"{', '.join(map(str, strays))} outlived its worktree — "
            "`worktree_doctor.py teardown` each once you know whose it is",
        )
        return max(undropped, 1)
    _step("siblings", ABSENT, "no .baseline/.review outlives its worktree")
    return undropped


def cleanup_sweep(primary: Path, docker: DockerRunner) -> int:
    """Step 5: the sweep's report, never its ``--drop``. Returns the finding's code."""
    try:
        found = reconcile(primary, docker)
    except CouldNotLook as unavailable:
        _step("sweep", UNLOOKED, str(unavailable))
        return 2
    if found.no_bench is not None:
        _step("sweep", DONE, _no_bench_running(found.no_bench))
        return 0
    if found.orphans:
        names = ", ".join(candidate.database for candidate in found.orphans)
        _step("sweep", REFUSED, f"orphaned {names} — audit `worktree_doctor.py sweep`, then --drop")
        return 1
    _step("sweep", DONE, f"no orphans among {len(found.candidates)} database(s)")
    return 0


def _remote_tip(primary: Path, ref: str) -> str | None:
    """The sha ``origin`` holds at exactly ``ref`` — ``ls-remote`` matches by tail."""
    listed = _git(primary, "ls-remote", "--heads", "origin", ref, timeout=120)
    if listed.returncode != 0:
        raise CouldNotLook(f"git ls-remote origin failed: {_said(listed)}")
    rows = (line.split("\t") for line in listed.stdout.splitlines())
    return next((row[0] for row in rows if row[-1] == ref), None)


@dataclass(frozen=True)
class Tips:
    """Where the head branch still exists, every copy proven to be on the trunk."""

    local: bool
    #: The sha ``origin`` held when it was proven, or None when it had none.
    remote: str | None


def merged_tips(primary: Path, pr: MergedPr) -> Tips:
    """Step 3: each copy of the head a later step deletes is on ``origin/<base>``.

    ``delete_branch_on_merge`` removes the head as the PR merges, so a head that
    still exists may carry work pushed or committed after the merge — and
    ``git branch -d`` passes it, because it checks the branch's own upstream,
    which holds that work too. Proven before any teardown, so a refusal leaves
    the worktree standing as resumable state. A tip ``merge-base`` cannot place
    on the trunk — an object never fetched included — is refused. With no copy
    left there is nothing to prove, and the base may be gone with it.
    """
    subject = "merged content"
    ref = f"refs/heads/{pr.head}"
    remote = _remote_tip(primary, ref)
    local = _git(primary, "show-ref", "--verify", "--quiet", ref).returncode == 0
    if remote is None and not local:
        _step(subject, ABSENT, f"no copy of {pr.head} remains")
        return Tips(local, remote)
    fetched = _git(primary, "fetch", "--quiet", "origin", pr.base, timeout=120)
    if fetched.returncode != 0:
        raise CouldNotLook(f"git fetch origin {pr.base} failed: {_said(fetched)}")
    trunk = f"origin/{pr.base}"
    for name, tip in ((f"local {pr.head}", ref if local else None), (f"origin's {pr.head}", remote)):
        if tip is None:
            continue
        proof = _git(primary, "merge-base", "--is-ancestor", tip, trunk)
        if proof.returncode != 0:
            reason = f" ({_said(proof)})" if _said(proof) else ""
            _refuse(subject, f"{name} carries commits not on {trunk}{reason} — never -D")
    _step(subject, DONE, f"every copy of {pr.head} that remains is on {trunk}")
    return Tips(local, remote)


def cleanup_branch(primary: Path, pr: MergedPr, tips: Tips) -> None:
    """Step 6: ``git branch -d``, never ``-D``.

    ``-d`` checks the branch's tracking ref, or HEAD once that is pruned — and
    the primary checkout's HEAD need not be the trunk the PR merged into. Step 3
    already proved the branch is on ``origin/<base>``, so when ``-d`` refuses,
    §5's recipe points the branch's upstream there and runs ``-d`` again, which
    still refuses unmerged work.
    """
    subject = f"branch {pr.head}"
    if not tips.local:
        _step(subject, ABSENT)
        return
    first = _git(primary, "branch", "-d", pr.head)
    if first.returncode == 0:
        _step(subject, DONE, "git branch -d")
        return
    trunk = f"origin/{pr.base}"
    for args in ((f"--set-upstream-to={trunk}", pr.head), ("-d", pr.head)):
        retried = _git(primary, "branch", *args)
        if retried.returncode != 0:
            _refuse(subject, _said(retried))
    _step(subject, DONE, f"git branch -d against {trunk}, after: {_said(first)}")


def cleanup_remote(primary: Path, pr: MergedPr, tips: Tips) -> None:
    """Step 7: the refs-API delete, after re-checking origin still holds the proven sha.

    The re-check runs immediately before the DELETE, which takes no expected
    sha — a push landing between the two is not caught.
    """
    subject = f"remote {pr.head}"
    ref = f"refs/heads/{pr.head}"
    if tips.remote is None:
        _step(subject, ABSENT)
        return
    now = _remote_tip(primary, ref)
    if now is None:
        _step(subject, ABSENT, "gone since step 3")
        return
    if now != tips.remote:
        _refuse(subject, f"it moved from {tips.remote} to {now} during the cleanup")
    _gh(["api", "-X", "DELETE", f"repos/{pr.slug}/git/{ref}"], primary)
    _step(subject, DONE, f"deleted {ref} on {pr.slug}")


def _landed(primary: Path, pr: MergedPr, trunk: str | None) -> MergedPr:
    """``pr`` with ``trunk`` for its base, when its own base is gone from ``origin``.

    An ancestor may have merged into its parent's branch, which GitHub then
    deleted. Its commits reached the trunk the stack merged into, and that is
    where the later steps can still prove them.
    """
    if trunk is None or _remote_tip(primary, f"refs/heads/{pr.base}") is not None:
        return pr
    return replace(pr, base=trunk)


def _clean_ancestors(repo: Path, ancestors: list[int], docker: DockerRunner, trunk: str) -> int:
    """Each ancestor's own cleanup, up to the first that is not clean; returns its code."""
    for reached, number in enumerate(ancestors, start=1):
        findings = cleanup_merged(repo, number, docker, trunk=trunk)
        if findings:
            _name_unreached(number, ancestors[reached:])
            return findings
    return 0


def _name_unreached(stopped_at: int, ancestors: list[int]) -> None:
    if ancestors:
        left = ", ".join(f"#{number}" for number in ancestors)
        print(f"stopped at #{stopped_at} — ancestors not cleaned: {left}")


def cleanup_merged(
    repo: Path,
    number: int,
    docker: DockerRunner,
    worktree: Path | None = None,
    *,
    with_ancestors: bool = False,
    trunk: str | None = None,
) -> int:
    """§5 in order: merged, childless, on the trunk, worktrees, sweep, branch, remote.

    0 is clean, already-gone included. A refusal or an unanswerable question at
    a step that guards a deletion stops there; the sweep, a stray sibling and a
    database a removed worktree left undropped are findings that guard no later
    step, so they set the exit code and the sequence carries on.

    ``with_ancestors`` finds the stack beneath the PR before anything is removed,
    so a stack that could not be read leaves everything standing, and cleans it
    after the PR. Any exit but 0 stops it there. ``trunk`` is where that stack
    landed, for an ancestor whose own base is gone.
    """
    findings = 0
    ancestors: list[int] = []
    try:
        primary = primary_checkout(repo)
        if primary is None:
            raise CouldNotLook(f"{repo} is not inside a git checkout")
        pr = _landed(primary, merged_pr(primary, number), trunk)
        if with_ancestors:
            ancestors = merged_ancestors(primary, pr)
        no_open_children(primary, pr)
        tips = merged_tips(primary, pr)
        findings = cleanup_worktrees(primary, pr, docker, worktree)
        findings = max(findings, cleanup_sweep(primary, docker))
        cleanup_branch(primary, pr, tips)
        cleanup_remote(primary, pr, tips)
    except CleanupStopped as stopped:
        findings = stopped.code
    except CouldNotLook as unavailable:
        _step("cleanup", UNLOOKED, str(unavailable))
        findings = 2
    print(f"cleanup-merged #{number}: {VERDICTS[findings]}")
    if findings:
        _name_unreached(number, ancestors)
        return findings
    return _clean_ancestors(repo, ancestors, docker, pr.base)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _venvs_for(args: argparse.Namespace, worktree: Path) -> list[Path]:
    return [venv_of(Path(args.repo).resolve())] if args.repo else default_venvs(worktree)


def _refused(verb: str, unavailable: CouldNotLook) -> int:
    """The one way any verb reports that it could not look: stderr, exit 2.

    Kept apart from the 1 that means "found something": a caller has to be able
    to tell a finding from a failure, and nothing on stdout may read as a result
    the verb never reached.
    """
    print(f"{verb} refused — {unavailable}", file=sys.stderr)
    return 2


def _check(args: argparse.Namespace) -> int:
    worktree = Path(args.worktree).resolve()
    venvs = _venvs_for(args, worktree)
    docker = None if args.no_docker else docker_output
    hits = check_worktree(worktree, venvs, docker=docker)
    if docker is not None:
        try:
            owned = database_hits(worktree, docker)
        except CouldNotLook as unavailable:
            return _refused("check", unavailable)
        if owned:
            print("Worktree-owned state — `worktree_doctor.py teardown` drops it:\n")
            print("\n\n".join(format_hit(hit) for hit in owned))
            print()
    if not hits:
        return 0
    report_capture(worktree, hits, "removing it now would break them")
    return 1


def _repair(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve() if args.repo else Path.cwd().resolve()
    fixed, manual = repair_repo(repo, docker=None if args.no_docker else docker_output)
    print("\n".join(fixed) if fixed else f"nothing to repair in {venv_of(repo)}")
    if manual:
        print("\nNeeds a human — the doctor will not do these itself:")
        print("\n".join(f"    {line}" for line in manual))
    return 0


def _teardown(args: argparse.Namespace) -> int:
    """A teardown that cannot name the databases removes nothing (OS#305).

    Without the derivation this verb used to remove the worktree and print
    ``removed <path>`` while dropping nothing — and once the path is gone no
    forward derivation can reach those names again, so the refusal has to come
    before the removal, not after it.
    """
    worktree = Path(args.worktree).resolve()
    try:
        return teardown(
            worktree,
            _venvs_for(args, worktree),
            docker=None if args.no_docker else docker_output,
        )
    except CouldNotLook as unavailable:
        return _refused("teardown", unavailable)


def _cleanup_merged(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve() if args.repo else Path.cwd().resolve()
    worktree = Path(args.worktree).resolve() if args.worktree else None
    return cleanup_merged(
        repo, args.pr, docker_output, worktree=worktree, with_ancestors=args.with_ancestors
    )


def _sweep(args: argparse.Namespace) -> int:
    """The verb refuses rather than answers whenever it could not look."""
    if args.no_docker:
        print(
            "sweep reconciles the container against the live worktrees — "
            "with --no-docker there is nothing to reconcile against",
            file=sys.stderr,
        )
        return 2
    repo = Path(args.repo).resolve() if args.repo else Path.cwd().resolve()
    try:
        return sweep(repo, docker_output, drop=args.drop)
    except CouldNotLook as unavailable:
        return _refused("sweep", unavailable)


#: What ``--repo`` means to the verbs that start from a worktree and work outwards.
DERIVED_REPO_HELP = "checkout whose venv to scan (default: derive from the worktree)"


def _add_scan_flags(verb: argparse.ArgumentParser, repo_help: str) -> None:
    """The two flags every verb shares: which checkout, and whether to ask docker."""
    verb.add_argument("--repo", help=repo_help)
    verb.add_argument("--no-docker", action="store_true", help="skip the docker query")


def _add_check_verb(sub) -> None:
    check = sub.add_parser("check", help="fail if anything still references a worktree")
    check.add_argument("worktree", help="the worktree about to be removed")
    _add_scan_flags(check, DERIVED_REPO_HELP)
    check.set_defaults(func=_check)


def _add_repair_verb(sub) -> None:
    repair = sub.add_parser("repair", help="repoint captured shebangs and .pth entries")
    _add_scan_flags(repair, "checkout to repair (default: the current directory)")
    repair.set_defaults(func=_repair)


def _add_teardown_verb(sub) -> None:
    down = sub.add_parser(
        "teardown", help="check, remove the worktree, then drop the databases it owned"
    )
    down.add_argument("worktree", help="the worktree to remove")
    _add_scan_flags(down, DERIVED_REPO_HELP)
    down.set_defaults(func=_teardown)


def _add_sweep_verb(sub) -> None:
    orphans = sub.add_parser(
        "sweep",
        help="report bench databases no live worktree accounts for; --drop destroys them",
    )
    _add_scan_flags(orphans, "checkout to reconcile (default: the current directory)")
    orphans.add_argument(
        "--drop",
        action="store_true",
        help="destroy the reported orphans (the default reports and destroys nothing)",
    )
    orphans.set_defaults(func=_sweep)


def _add_cleanup_verb(sub) -> None:
    clean = sub.add_parser(
        "cleanup-merged",
        help="after a PR merges: tear down its worktrees, sweep, delete its branches",
    )
    clean.add_argument("pr", type=int, help="the merged PR's number")
    clean.add_argument(
        "--repo",
        help="the PR's checkout, primary or any worktree of it (default: the current directory)",
    )
    clean.add_argument(
        "--worktree",
        help="the PR's worktree, when its branch is no longer checked out there "
        "(default: the worktree that has the PR's head branch checked out)",
    )
    clean.add_argument(
        "--with-ancestors",
        action="store_true",
        help="then clean each merged PR this one was stacked on, stopping at the first "
        "that is not clean",
    )
    clean.set_defaults(func=_cleanup_merged)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="mode", required=True)
    _add_check_verb(sub)
    _add_repair_verb(sub)
    _add_teardown_verb(sub)
    _add_sweep_verb(sub)
    _add_cleanup_verb(sub)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else sys.argv[1:])
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
