# ABOUTME: Tests for the worktree doctor (scripts/dev/worktree_doctor.py).
# ABOUTME: Captured shebangs, captured editable .pth, docker capture, clean tree, idempotent repair.

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import types
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest


def _find(*relatives: str) -> Path | None:
    """The first of ``relatives`` that exists above this test file, or None."""
    for parent in Path(__file__).resolve().parents:
        for relative in relatives:
            candidate = parent / relative
            if candidate.is_file():
                return candidate
    return None


def _locate(*relatives: str) -> Path:
    found = _find(*relatives)
    if found is None:
        raise FileNotFoundError(f"could not locate any of {relatives} above {__file__}")
    return found


SCRIPT = _locate("scripts/dev/worktree_doctor.py", "shared/scripts/dev/worktree_doctor.py")
DB_SCRIPT = _locate("scripts/dev/worktree_db.py", "shared/scripts/dev/worktree_db.py")

#: Only OverSteward holds the canonical source; a pickup repo has the deployed
#: copy and no ``shared/`` tree at all. Absence must skip the byte-identity
#: assertion, not raise at import — a module-scope raise fails COLLECTION, which
#: takes every other test in this file down with it in exactly the repos the
#: family exists to serve.
CANONICAL = _find("shared/scripts/dev/worktree_doctor.py")

#: This file, and its canonical twin. The doctor's tests are deployed the same
#: way the doctor is, so they drift the same way — and nothing was watching.
TESTS = _locate("tests/dev/test_worktree_doctor.py", "shared/scripts/dev/test_worktree_doctor.py")
CANONICAL_TESTS = _find("shared/scripts/dev/test_worktree_doctor.py")


def _import(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # Registered before exec: @dataclass resolves annotations through
    # sys.modules[cls.__module__], which is None for an unregistered module.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _scrub_git_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every inherited ``GIT_*`` variable from this test's environment.

    A git hook passes its location variables to the suite it runs (measured:
    pre-push from a linked worktree exports ``GIT_DIR``, pre-commit exports
    ``GIT_INDEX_FILE``), and each one re-points git away from the ``-C`` tree:
    every scratch-repo command would act on the hook's repository instead of
    ``tmp_path`` (OS#807).
    """
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(name)


@pytest.fixture(autouse=True)
def _no_inherited_git_env(monkeypatch):
    """The one place this file's git calls are isolated from a hook's environment."""
    _scrub_git_env(monkeypatch)


@pytest.fixture(scope="module")
def doctor():
    return _import("worktree_doctor", SCRIPT)


@pytest.fixture(scope="module")
def wdb():
    """The name derivation itself — a test must never recompute what it asserts."""
    return _import("worktree_db", DB_SCRIPT)


class FakeDocker:
    """A docker seam under test control — records every argv, returns canned stdout."""

    def __init__(self, output: str | None = "") -> None:
        self.output = output
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> str | None:
        self.calls.append(args)
        return self.output


def _make_repo(tmp_path: Path, *, captured: bool) -> tuple[Path, Path]:
    """A checkout with a venv, plus a session worktree that borrows it.

    ``captured`` decides whether the venv's console script and editable pointer
    name the worktree (the bug) or the checkout itself (healthy).
    """
    repo = tmp_path / "repo"
    worktree = repo / ".claude" / "worktrees" / "demo"
    (worktree / "src").mkdir(parents=True)
    (repo / "src").mkdir()

    venv_bin = repo / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "python").write_text("", encoding="utf-8")
    (worktree / ".venv").symlink_to(repo / ".venv")

    owner = worktree if captured else repo
    (venv_bin / "alembic").write_text(
        f"#!{owner}/.venv/bin/python\n# -*- coding: utf-8 -*-\nimport alembic\n", encoding="utf-8"
    )
    site = repo / ".venv" / "lib" / "python3.12" / "site-packages"
    site.mkdir(parents=True)
    (site / "__editable__.demo-0.1.0.pth").write_text(f"{owner}/src\n", encoding="utf-8")
    return repo, worktree


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
    )


# ---------------------------------------------------------------------------
# uncapture_path — the one path rewrite both repairs are built on
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("captured", "expected"),
    [
        ("/home/n/Repo/.claude/worktrees/wt/.venv/bin/python", "/home/n/Repo/.venv/bin/python"),
        ("/home/n/Repo/.claude/worktrees/wt/src", "/home/n/Repo/src"),
        ("/home/n/Repo/.claude/worktrees/wt", "/home/n/Repo"),
    ],
)
def test_uncapture_path_rewrites_through_the_worktree(doctor, captured, expected):
    assert doctor.uncapture_path(captured) == expected


@pytest.mark.parametrize(
    "path",
    ["/home/n/Repo/.venv/bin/python", "/usr/bin/python3", "", "/home/n/Repo/src"],
)
def test_uncapture_path_leaves_uncaptured_paths_alone(doctor, path):
    assert doctor.uncapture_path(path) is None


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------


def test_check_detects_a_captured_console_script_shebang(tmp_path):
    repo, worktree = _make_repo(tmp_path, captured=True)
    result = _run("check", str(worktree), "--repo", str(repo), "--no-docker")

    assert result.returncode != 0
    assert "alembic" in result.stdout
    assert "shebang" in result.stdout.lower()


def test_check_detects_a_captured_editable_pth(tmp_path):
    repo, worktree = _make_repo(tmp_path, captured=True)
    result = _run("check", str(worktree), "--repo", str(repo), "--no-docker")

    assert result.returncode != 0
    assert "__editable__.demo-0.1.0.pth" in result.stdout


def test_check_is_silent_and_clean_for_an_uncaptured_worktree(tmp_path):
    repo, worktree = _make_repo(tmp_path, captured=False)
    result = _run("check", str(worktree), "--repo", str(repo), "--no-docker")

    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_check_detects_a_compose_project_stamped_on_a_container(doctor, tmp_path):
    repo, worktree = _make_repo(tmp_path, captured=False)
    docker = ScriptedDocker(
        {
            "ps -a": "9fa1c0de\tdemo-db-1\n",
            "range .Mounts": f"{worktree}/data\n",
        }
    )

    hits = doctor.check_worktree(worktree, [repo / ".venv"], docker=docker)

    assert [hit.kind for hit in hits] == [doctor.DOCKER_CAPTURE]
    assert "demo-db-1" in hits[0].where
    # The label is still the cheap candidate filter, even though the bind mount
    # is what decides.
    assert f"label=com.docker.compose.project.working_dir={worktree}" in " ".join(docker.calls[0])


def test_check_survives_a_machine_without_docker(doctor, tmp_path):
    repo, worktree = _make_repo(tmp_path, captured=False)

    assert doctor.check_worktree(worktree, [repo / ".venv"], docker=lambda args: None) == []


# ---------------------------------------------------------------------------
# repair
# ---------------------------------------------------------------------------


def test_repair_repoints_shebang_and_editable_pth_at_the_primary_checkout(tmp_path):
    repo, _ = _make_repo(tmp_path, captured=True)
    result = _run("repair", "--repo", str(repo), "--no-docker")

    assert result.returncode == 0
    script = repo / ".venv" / "bin" / "alembic"
    assert script.read_text(encoding="utf-8").splitlines()[0] == f"#!{repo}/.venv/bin/python"
    pth = repo / ".venv" / "lib" / "python3.12" / "site-packages" / "__editable__.demo-0.1.0.pth"
    assert pth.read_text(encoding="utf-8") == f"{repo}/src\n"


def test_repair_leaves_the_rest_of_a_console_script_untouched(tmp_path):
    repo, _ = _make_repo(tmp_path, captured=True)
    _run("repair", "--repo", str(repo), "--no-docker")

    body = (repo / ".venv" / "bin" / "alembic").read_text(encoding="utf-8").splitlines()[1:]
    assert body == ["# -*- coding: utf-8 -*-", "import alembic"]


def test_repair_leaves_an_uncaptured_pth_byte_for_byte_alone(doctor, tmp_path):
    """Not even a normalising rewrite: a write to shared state must mean a real fix."""
    repo, _ = _make_repo(tmp_path, captured=False)
    site = repo / ".venv" / "lib" / "python3.12" / "site-packages"
    other = site / "_virtualenv.pth"
    other.write_bytes(b"import _virtualenv")  # no trailing newline, as venv ships it

    assert doctor.repair_venv(repo / ".venv") == []
    assert other.read_bytes() == b"import _virtualenv"


def test_repair_is_idempotent(tmp_path):
    repo, _ = _make_repo(tmp_path, captured=True)
    first = _run("repair", "--repo", str(repo), "--no-docker")
    after_first = (repo / ".venv" / "bin" / "alembic").read_bytes()

    second = _run("repair", "--repo", str(repo), "--no-docker")

    assert first.returncode == second.returncode == 0
    assert (repo / ".venv" / "bin" / "alembic").read_bytes() == after_first
    assert "nothing to repair" in second.stdout.lower()


def test_repair_reports_a_stale_container_without_removing_it(doctor, tmp_path):
    repo, _ = _make_repo(tmp_path, captured=False)
    gone = tmp_path / "repo" / ".claude" / "worktrees" / "deleted"
    docker = FakeDocker(f"9fa1c0de\tdemo-db-1\t{gone}\n")

    report = doctor.stale_container_report(docker=docker)

    assert any("docker rm -f 9fa1c0de" in line for line in report)
    assert docker.calls[0][0] == "ps"
    assert "rm" not in docker.calls[0]


def test_repair_never_shells_out_to_sudo(tmp_path):
    """Privilege escalation is the human's call — the doctor only prints the line.

    Asserted against ``SCRIPT``, the copy that actually ran above. ``CANONICAL``
    is absent in a pickup repo, and the file whose behaviour is in question is
    the deployed one anyway.
    """
    repo, _ = _make_repo(tmp_path, captured=True)
    _run("repair", "--repo", str(repo), "--no-docker")

    source = SCRIPT.read_text(encoding="utf-8")
    for line in source.splitlines():
        code = line.split("#", 1)[0]
        assert "subprocess" not in code or "sudo" not in code


def test_repair_emits_a_sudo_line_for_a_root_owned_skeleton(doctor, tmp_path):
    repo, _ = _make_repo(tmp_path, captured=False)
    skeleton = repo / ".claude" / "worktrees" / "deleted"
    skeleton.mkdir()

    report = doctor.skeleton_report(repo, is_root_owned=lambda path: True)

    assert any(f"sudo rm -rf {skeleton}" in line for line in report)


def test_a_live_worktree_is_not_reported_as_a_skeleton(doctor, tmp_path):
    repo, worktree = _make_repo(tmp_path, captured=False)
    (worktree / ".git").write_text(f"gitdir: {repo}/.git/worktrees/demo\n", encoding="utf-8")

    assert doctor.skeleton_report(repo, is_root_owned=lambda path: True) == []


# ---------------------------------------------------------------------------
# byte-copy family discipline
# ---------------------------------------------------------------------------


@pytest.mark.skipif(CANONICAL is None, reason="no shared/ tree — this is a pickup repo")
def test_deployed_copy_is_byte_identical_to_canonical() -> None:
    assert CANONICAL is not None
    assert SCRIPT.read_bytes() == CANONICAL.read_bytes()


@pytest.mark.skipif(CANONICAL_TESTS is None, reason="no shared/ tree — this is a pickup repo")
def test_this_test_file_is_byte_identical_to_canonical() -> None:
    """The regression tests deploy with the script, or a pickup repo runs unguarded.

    The script had this assertion from the start; the tests did not, and drifted
    the first time a fix was written against ``tests/dev/`` alone. A repo that
    picks up the doctor gets whatever ``shared/scripts/dev/`` holds — so a test
    that never reached the canonical copy protects nowhere but here.
    """
    assert CANONICAL_TESTS is not None
    assert TESTS.read_bytes() == CANONICAL_TESTS.read_bytes()


# ---------------------------------------------------------------------------
# the worktree's database on the shared test container
# ---------------------------------------------------------------------------


#: A second stem, the way aigranthelper keeps one: nothing shares a prefix
#: with the project name, so only the derivation can find it.
RESEARCH = "test_research_demo"

#: The container was asked what databases it serves — the step that must
#: happen while the worktree still exists.
LISTED = "listed"

#: The compose label every estate bench carries (measured 2026-11-24): the
#: directory ``compose up`` ran in, which places the bench in its checkout.
WORKDIR_LABEL = "com.docker.compose.project.working_dir"


class ScriptedDocker:
    """A docker seam that answers per-argv, so a query can be told apart from a drop.

    ``psql``/``dropdb`` calls are modelled the way libpq actually behaves: with no
    ``-d``, the client connects to a database named after the *user*, and a
    connection to a database that does not exist fails outright. A fake that
    answered on the SQL text alone would pass a probe that can never connect —
    which is exactly the defect this models (OS#278).

    ``events`` records what the container was actually made to do, in order, so a
    test can assert that the drop came *after* the worktree was removed.
    """

    def __init__(
        self,
        responses: Mapping[str, str | None] | None = None,
        *,
        databases: frozenset[str] = frozenset(),
        user: str = "grantspider",
        events: list[str] | None = None,
        home: Path | None = None,
    ) -> None:
        self.responses = responses or {}
        self.home = home
        self.databases = databases
        self.user = user
        self.events = [] if events is None else events
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> str | None:
        self.calls.append(args)
        if args[:1] == ["exec"] and ("psql" in args or "dropdb" in args):
            flag = "-d" if "psql" in args else "--maintenance-db"
            target = args[args.index(flag) + 1] if flag in args else self.user
            if target not in self.databases:
                return None  # FATAL: database "<target>" does not exist
            if "dropdb" in args:
                self.events.append(f"dropped {args[-1]}")
            elif args[-1].startswith("SELECT datname"):
                self.events.append(LISTED)
                return "".join(f"{name}\n" for name in sorted(self.databases))
        if args[:1] == ["inspect"] and WORKDIR_LABEL in args[2]:
            return f"{self.home or ''}\n"
        for marker, output in self.responses.items():
            if marker in " ".join(args):
                return output
        return ""


def _bench_docker(
    *databases: str,
    home: Path,
    container: str = "grantspider-test-pg",
    events: list[str] | None = None,
) -> ScriptedDocker:
    """A container running postgres that serves ``databases``, labelled into ``home``.

    ``home`` is the directory its compose ``working_dir`` label names — a
    checkout or one of its worktrees, as on a real bench — and so the checkout
    whose bench it is. Required, so no fixture's bench is unplaced by accident.

    ``repo_test`` is always there: it is the primary checkout's own database, and
    every discovery test needs the bench present to prove it is left alone.
    ``grantspider`` — the superuser's name — is deliberately NOT a database here,
    because it is not one on any estate container: ``POSTGRES_DB`` is
    ``<project>_test``, never ``<project>``.
    """
    return ScriptedDocker(
        {
            "ps --format": f"{container}\nsome-unrelated-app\n",
            f"inspect --format {{{{range .Config.Env}}}}{{{{println .}}}}{{{{end}}}} {container}": (
                "POSTGRES_USER=grantspider\nPOSTGRES_PASSWORD=testpass\n"
            ),
        },
        databases=frozenset({"postgres", "grantspider_test", "repo_test", *databases}),
        events=events,
        home=home,
    )


def test_the_worktrees_database_is_found_on_the_shared_container(doctor, tmp_path):
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = _bench_docker("repo_test_demo", home=worktree)

    hits = doctor.database_hits(worktree, docker, name="repo_test_demo")

    assert len(hits) == 1
    assert hits[0].kind == doctor.DATABASE_OWNED
    assert "repo_test_demo" in hits[0].detail
    assert "grantspider-test-pg" in hits[0].where


def test_no_database_no_hit(doctor, tmp_path):
    """A running bench that lacks the database — not a bench that is absent (OS#502)."""
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = _bench_docker(home=worktree)

    assert doctor.database_hits(worktree, docker, name="repo_test_demo") == []


def test_a_container_that_is_not_postgres_is_skipped(doctor, tmp_path):
    """No POSTGRES_USER means the image is not a postgres — never exec into it.

    The bench runs beside it: with no Postgres at all the listing refuses (OS#502).
    """
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = _bench_docker(home=worktree)

    doctor.database_hits(worktree, docker, name="repo_test_demo")

    execs = [call for call in docker.calls if call[0] == "exec"]
    assert execs, "the bench beside it was never asked"
    assert not any(call[1] == "some-unrelated-app" for call in execs)


def test_the_database_does_not_block_removal(doctor, tmp_path):
    """It is owned state to drop, not capture that breaks another checkout.

    ``check`` exits non-zero on capture; if a database counted, every teardown
    of every worktree would be blocked forever.
    """
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = _bench_docker("repo_test_demo", home=worktree)

    assert doctor.check_worktree(worktree, [], docker=docker) == []


def test_dropping_the_database_targets_the_right_container(doctor, tmp_path):
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = _bench_docker("repo_test_demo", home=worktree)

    dropped = doctor.drop_database(worktree, docker, name="repo_test_demo")

    assert dropped == ["repo_test_demo (grantspider-test-pg)"]
    drops = [call for call in docker.calls if "dropdb" in call]
    assert drops, "no dropdb issued"
    assert drops[0][:3] == ["exec", "grantspider-test-pg", "dropdb"]
    assert "--if-exists" in drops[0]
    assert drops[0][-1] == "repo_test_demo"


def test_dropping_an_absent_database_is_a_no_op(doctor, tmp_path):
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = _bench_docker(home=worktree)

    assert doctor.drop_database(worktree, docker, name="repo_test_demo") == []
    assert not any("dropdb" in call for call in docker.calls)


def test_teardown_names_then_removes_then_drops(doctor, tmp_path):
    """The order IS the fix (OS#286): nothing irreversible until nothing can fail.

    The names must be taken while the worktree exists — they are derived from
    its path — and the drop must come after the removal git can still refuse.
    """
    repo, worktree = _make_repo(tmp_path, captured=False)
    events: list[str] = []
    docker = _bench_docker("repo_test_demo", events=events, home=worktree)

    rc = doctor.teardown(
        worktree,
        [doctor.venv_of(repo)],
        docker=docker,
        remove=lambda path: events.append(f"removed {path}"),
        name="repo_test_demo",
    )

    assert rc == 0
    assert events == [LISTED, f"removed {worktree}", "dropped repo_test_demo"]


def test_a_refused_removal_leaves_every_database_intact(doctor, tmp_path, capsys):
    """OS#286: a worktree that will not go must still have its databases."""
    repo, worktree = _make_repo(tmp_path, captured=False)
    docker = _bench_docker("repo_test_demo", RESEARCH, home=worktree)

    def refuse(path: Path) -> None:
        raise doctor.WorktreeRemovalRefused(f"'{path}' contains modified or untracked files")

    rc = doctor.teardown(
        worktree, [doctor.venv_of(repo)], docker=docker, remove=refuse, name="repo_test_demo"
    )

    assert rc == 1
    assert not any("dropdb" in call for call in docker.calls)
    assert "contains modified or untracked files" in capsys.readouterr().out


def test_teardown_refuses_while_something_still_points_here(doctor, tmp_path):
    """Capture first, drop second: a blocked teardown must change nothing."""
    repo, worktree = _make_repo(tmp_path, captured=True)
    docker = _bench_docker("repo_test_demo", home=worktree)
    removed: list[Path] = []

    rc = doctor.teardown(
        worktree,
        [doctor.venv_of(repo)],
        docker=docker,
        remove=removed.append,
        name="repo_test_demo",
    )

    assert rc == 1
    assert removed == []
    assert not any("dropdb" in call for call in docker.calls)


def _git(tree: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(tree), *args], check=True, capture_output=True)


def _make_git_repo(
    tmp_path: Path, name: str = "demo", *, tracked: tuple[str, ...] = (), checkout: str = "repo"
) -> tuple[Path, Path]:
    """A real checkout with a real linked worktree — the database name needs git.

    Built git-first: ``git worktree add`` refuses a directory that already has
    content, so the venv scaffolding goes on afterwards.

    ``tracked`` names files committed *before* the worktree is added, so the
    worktree checks them out under version control — grantspider's ``.envrc``
    is one (OS#308).

    ``checkout`` names the primary checkout, and so its stem: a second repo
    beside the first gets ``<checkout>_test`` rather than ``repo_test``.
    """
    repo = tmp_path / checkout
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "README.md").write_text("x", encoding="utf-8")
    _git(repo, "add", "README.md")
    for relative in tracked:
        (repo / relative).write_text(f"committed {relative}\n", encoding="utf-8")
        _git(repo, "add", relative)
    _git(repo, "commit", "-qm", "init")

    worktree = repo / ".claude" / "worktrees" / name
    worktree.parent.mkdir(parents=True)
    _git(repo, "worktree", "add", "-q", "-b", f"session/{name}", str(worktree))

    venv_bin = repo / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "python").write_text("", encoding="utf-8")
    (worktree / ".venv").symlink_to(repo / ".venv")
    return repo, worktree


def test_check_names_the_database_without_blocking_removal(tmp_path, monkeypatch):
    """The operator must see the database; it must not fail the gate."""
    repo, worktree = _make_git_repo(tmp_path)
    fake_docker = tmp_path / "docker"
    fake_docker.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        '  *"--format {{.Names}}"*) echo repo-test-pg ;;\n'
        '  *"{{range .Config.Env}}"*) echo POSTGRES_USER=repo ;;\n'
        f'  *"{WORKDIR_LABEL}"*) echo {repo} ;;\n'
        "  *pg_database*) echo repo_test; echo repo_test_demo ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    fake_docker.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{__import__('os').environ['PATH']}")

    result = _run("check", str(worktree), "--repo", str(repo))

    assert result.returncode == 0
    assert "repo_test_demo" in result.stdout


def test_the_probe_names_a_database_it_can_actually_connect_to(doctor, tmp_path):
    """OS#278: ``psql -U <user>`` with no ``-d`` connects to a database named
    after the user, which no estate container has — so the probe never ran and
    every worktree looked database-free."""
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = _bench_docker("repo_test_demo", home=worktree)

    doctor.database_hits(worktree, docker, name="repo_test_demo")

    probes = [call for call in docker.calls if "psql" in call]
    assert probes, "no psql probe issued"
    assert "-d" in probes[0], "psql must be told which database to connect to"
    assert probes[0][probes[0].index("-d") + 1] != "grantspider", (
        "connecting to a database named after the superuser is the OS#278 bug"
    )


def test_the_drop_connects_through_a_maintenance_database(doctor, tmp_path):
    """``dropdb`` cannot connect to the database it is dropping."""
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = _bench_docker("repo_test_demo", home=worktree)

    doctor.drop_database(worktree, docker, name="repo_test_demo")

    drops = [call for call in docker.calls if "dropdb" in call]
    assert drops, "no dropdb issued"
    assert "--maintenance-db" in drops[0]
    assert drops[0][drops[0].index("--maintenance-db") + 1] != "repo_test_demo"


def test_a_container_that_only_carries_the_stale_label_is_not_capture(doctor, tmp_path):
    """A shared bench keeps whichever tree ran ``compose up`` first in its label.

    Under one fixed compose project name the bench container outlives every
    worktree, so its ``working_dir`` is an accident of who created it. With no
    bind mount under the worktree there is nothing for docker to re-materialise,
    and treating the label alone as capture blocks that tree's teardown forever.
    """
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = ScriptedDocker(
        {
            "ps -a": "7c1182b75f03\tgrantspider-test-pg\n",
            "range .Mounts": "",  # a named volume only — no bind
        }
    )

    assert doctor.check_worktree(worktree, [], docker=docker) == []


def test_a_container_bind_mounting_the_worktree_is_capture(doctor, tmp_path):
    """The real breakage: docker re-creates the path as root-owned dirs."""
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = ScriptedDocker(
        {
            "ps -a": "7c1182b75f03\tdemo-db-1\n",
            "range .Mounts": f"{worktree}/scripts/init.sql\n",
        }
    )

    hits = doctor.check_worktree(worktree, [], docker=docker)

    assert [hit.kind for hit in hits] == [doctor.DOCKER_CAPTURE]
    assert "init.sql" in hits[0].detail


def test_a_bind_mount_merely_sharing_a_prefix_is_not_capture(doctor, tmp_path):
    """``/wt/demo-old`` is not inside ``/wt/demo``."""
    _, worktree = _make_repo(tmp_path, captured=False)
    docker = ScriptedDocker(
        {
            "ps -a": "7c1182b75f03\tdemo-db-1\n",
            "range .Mounts": f"{worktree}-old/scripts/init.sql\n",
        }
    )

    assert doctor.check_worktree(worktree, [], docker=docker) == []


# ---------------------------------------------------------------------------
# a worktree can own more than one database (OS#283)
# ---------------------------------------------------------------------------


def _named(hits) -> set[str]:
    return {hit.detail for hit in hits}


def test_check_names_every_database_the_worktree_owns(doctor, tmp_path):
    """aigranthelper keeps two per checkout, and the second stem shares no prefix.

    Nothing tells the doctor that ``test_research`` is a stem of this repo; both
    names are found because both were derived from the worktree's own path.
    """
    _, worktree = _make_git_repo(tmp_path)
    docker = _bench_docker("repo_test_demo", RESEARCH, home=worktree)

    named = _named(doctor.database_hits(worktree, docker))

    assert named == {"database repo_test_demo", f"database {RESEARCH}"}


def test_teardown_drops_every_database_the_worktree_owns(doctor, tmp_path):
    """Dropping one and removing the worktree orphans the other forever."""
    _, worktree = _make_git_repo(tmp_path)
    events: list[str] = []
    docker = _bench_docker("repo_test_demo", RESEARCH, events=events, home=worktree)

    rc = doctor.teardown(worktree, [], docker=docker, remove=lambda path: events.append("removed"))

    assert rc == 0
    assert events == [LISTED, "removed", "dropped repo_test_demo", f"dropped {RESEARCH}"]


def test_a_hashed_database_is_found_by_its_digest_suffix(doctor, wdb, tmp_path):
    """Past 63 bytes the slug is cut away and only the path digest is left to match."""
    long_name = "os-286-283-teardown-with-a-name-long-enough-to-overflow-the-identifier-limit"
    _, worktree = _make_git_repo(tmp_path, name=long_name)
    hashed = wdb.database_name(worktree)
    digest = hashed.rsplit("_", 1)[1]
    docker = _bench_docker(hashed, f"test_research_{digest}", home=worktree)

    named = _named(doctor.database_hits(worktree, docker))

    assert not hashed.endswith(wdb.sanitize(long_name)), "not a shortened name — test is vacuous"
    assert named == {f"database {hashed}", f"database test_research_{digest}"}


def test_a_primary_checkout_owns_no_databases(doctor, tmp_path):
    """The unsuffixed database is the shared bench — reporting it invites its loss."""
    repo, _ = _make_git_repo(tmp_path)
    docker = _bench_docker("repo_test_demo", home=repo)

    assert doctor.database_hits(repo, docker) == []
    assert doctor.drop_database(repo, docker) == []
    assert not any("dropdb" in call for call in docker.calls)


def test_the_shared_bench_survives_a_worktree_whose_slug_is_the_stem(doctor, tmp_path):
    """A worktree named ``test`` derives ``_test`` — what every bench name ends with.

    ``grantspider_test`` belongs to another repo on the same container and
    ``repo_test`` is this repo's own; neither is worktree-owned. The name is
    ambiguous, so discovery stands down to the one certain name — the extra
    stem this worktree may also own is knowingly not found, which orphans a
    database rather than destroying a shared one.
    """
    _, worktree = _make_git_repo(tmp_path, name="test")
    docker = _bench_docker("repo_test_test", "test_research_test", home=worktree)

    named = _named(doctor.database_hits(worktree, docker))

    assert named == {"database repo_test_test"}


# ---------------------------------------------------------------------------
# a worktree claims its own databases and no other tree's (OS#555)
# ---------------------------------------------------------------------------


def _add_worktree(repo: Path, path: Path, branch: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", "-b", branch, str(path))
    return path


def _home_tree(repo: Path, name: str) -> Path:
    return _add_worktree(repo, repo / ".claude" / "worktrees" / name, name)


def _dropped_by_teardown(doctor, worktree: Path, repo: Path, *databases: str) -> list[str]:
    """The databases a teardown of ``worktree`` drops, on a scripted bench holding these."""
    events: list[str] = []
    docker = _bench_docker(*databases, events=events, home=repo)
    assert doctor.teardown(worktree, [], docker=docker, remove=lambda path: None) == 0
    return [event for event in events if event.startswith("dropped ")]


def test_teardown_outside_the_home_leaves_the_home_trees_database(doctor, wdb, tmp_path):
    """``demo`` in a scratchpad and ``.claude/worktrees/demo`` are two trees with one name."""
    repo, home_tree = _make_git_repo(tmp_path)
    outside = _add_worktree(repo, tmp_path / "scratchpad" / "demo", "outside")
    own = wdb.database_name(outside)

    assert _dropped_by_teardown(doctor, outside, repo, "repo_test_demo", RESEARCH, own) == [
        f"dropped {own}"
    ]
    assert _dropped_by_teardown(doctor, home_tree, repo, "repo_test_demo", own) == [
        "dropped repo_test_demo"
    ]


def test_teardown_leaves_a_sibling_whose_name_ends_with_this_ones(doctor, tmp_path):
    """``ci-lock``'s database ends with ``_lock``, so a suffix alone would hand it over."""
    repo, _ = _make_git_repo(tmp_path)
    home = repo / ".claude" / "worktrees"
    lock = _add_worktree(repo, home / "lock", "lock")
    ci_lock = _add_worktree(repo, home / "ci-lock", "ci-lock")
    held = ("repo_test_lock", "repo_test_ci_lock", "test_research_ci_lock")

    assert _dropped_by_teardown(doctor, lock, repo, *held) == ["dropped repo_test_lock"]
    assert _dropped_by_teardown(doctor, ci_lock, repo, *held) == ["dropped repo_test_ci_lock"]


@pytest.mark.parametrize("sibling", ["test-lock", "research-lock", "ci-lock"])
def test_teardown_never_drops_a_live_siblings_database(doctor, wdb, tmp_path, sibling):
    """A sibling's name can begin with the tail of a stem, so the longer match proves nothing."""
    repo, _ = _make_git_repo(tmp_path)
    trees = [_home_tree(repo, "lock"), _home_tree(repo, sibling)]
    names = {
        tree: {wdb.database_name(tree), wdb.database_name(tree, base="test_research")} for tree in trees
    }
    bench = (*names[trees[0]], *names[trees[1]])

    for tree, other in (trees, trees[::-1]):
        dropped = _dropped_by_teardown(doctor, tree, repo, *bench)
        assert f"dropped {wdb.database_name(tree)}" in dropped
        assert not {f"dropped {name}" for name in names[other]} & set(dropped)


def test_a_name_two_live_trees_could_own_is_left_and_said(doctor, tmp_path, capsys):
    repo, _ = _make_git_repo(tmp_path)
    lock, research = _home_tree(repo, "lock"), _home_tree(repo, "research-lock")

    assert _dropped_by_teardown(doctor, research, repo, "bench_research_lock") == []
    out = capsys.readouterr().out
    assert f"left bench_research_lock (grantspider-test-pg): {lock} may own it" in out

    (candidate,) = [
        c
        for c in doctor.sweep_candidates(
            repo, _bench_docker("repo_test_lock", "bench_research_lock", home=repo)
        )
        if c.database == "bench_research_lock"
    ]
    assert candidate.contested == (lock, research)

    _git(repo, "worktree", "remove", str(research))
    assert _dropped_by_teardown(doctor, lock, repo, "bench_research_lock") == [
        "dropped bench_research_lock"
    ]


def test_sweep_drops_no_contested_database(doctor, tmp_path, capsys):
    repo, _ = _make_git_repo(tmp_path)
    _home_tree(repo, "lock"), _home_tree(repo, "research-lock")
    events: list[str] = []
    held = ("repo_test_lock", "bench_research_lock")

    assert doctor.sweep(repo, _bench_docker(*held, events=events, home=repo), drop=True) == 0
    assert not any(event.startswith("dropped") for event in events)
    assert "open between:" in capsys.readouterr().out


def test_a_home_tree_leaves_the_former_name_an_outside_tree_may_still_use(doctor, tmp_path):
    repo, _ = _make_git_repo(tmp_path)
    lock = _home_tree(repo, "lock")
    _add_worktree(repo, tmp_path / "research-lock", "outside")

    assert _dropped_by_teardown(doctor, lock, repo, "bench_research_lock") == []


def test_a_second_stems_own_bench_is_no_worktrees(doctor, tmp_path):
    """``research`` matches ``test_research``, which is the primary checkout's own bench."""
    repo, _ = _make_git_repo(tmp_path)
    research = _home_tree(repo, "research")
    held = ("test_research", "repo_test_research", "test_research_other")
    events: list[str] = []

    doctor.sweep(repo, _bench_docker(*held, events=events, home=repo), drop=True)

    assert not any(event.startswith("dropped") for event in events)
    assert _dropped_by_teardown(doctor, research, repo, *held) == ["dropped repo_test_research"]


def test_an_outside_tree_named_test_does_not_call_the_benches_its_own(doctor, tmp_path, capsys):
    repo, _ = _make_git_repo(tmp_path)
    tree = _add_worktree(repo, tmp_path / "scratchpad" / "test", "outside")

    assert _dropped_by_teardown(doctor, tree, repo, "other_test", "repo_test_test") == []
    left = [line for line in capsys.readouterr().out.splitlines() if line.startswith("left ")]
    assert len(left) == 1 and left[0].startswith("left repo_test_test ")


def test_two_names_that_fold_to_one_keep_their_shared_database(doctor, tmp_path, capsys):
    repo, _ = _make_git_repo(tmp_path)
    dashed, _under = _home_tree(repo, "a-b"), _home_tree(repo, "a_b")

    assert _dropped_by_teardown(doctor, dashed, repo, "repo_test_a_b") == []
    assert "left repo_test_a_b" in capsys.readouterr().out


def test_teardown_says_it_leaves_the_former_name_of_the_tree_it_removes(doctor, tmp_path, capsys):
    """This tree is the only thing that explains the name, so silence would lose it."""
    repo, _ = _make_git_repo(tmp_path)
    crawl = _add_worktree(repo, tmp_path / "repo-crawl", "crawl")

    assert _dropped_by_teardown(doctor, crawl, repo, "repo_test_repo_crawl") == []
    assert "left repo_test_repo_crawl (grantspider-test-pg): a former name" in capsys.readouterr().out


def test_teardown_leaves_the_former_name_of_a_tree_that_still_stands(doctor, tmp_path):
    """An older ``worktree_db.py`` named the crawl tree's database without a digest."""
    repo, _ = _make_git_repo(tmp_path)
    crawl = _add_worktree(repo, repo / ".claude" / "worktrees" / "crawl", "crawl")
    _add_worktree(repo, tmp_path / "repo-crawl", "repo-crawl")
    held = ("repo_test_crawl", "repo_test_repo_crawl")

    assert _dropped_by_teardown(doctor, crawl, repo, *held) == ["dropped repo_test_crawl"]


def test_check_reports_only_the_digest_name_outside_the_home(doctor, wdb, tmp_path):
    repo, _ = _make_git_repo(tmp_path)
    outside = _add_worktree(repo, tmp_path / "scratchpad" / "demo", "outside")
    own = wdb.database_name(outside)
    docker = _bench_docker("repo_test_demo", own, home=repo)

    assert _named(doctor.database_hits(outside, docker)) == {f"database {own}"}


def test_sweep_pairs_each_database_with_its_own_tree(doctor, wdb, tmp_path):
    repo, home_tree = _make_git_repo(tmp_path)
    outside = _add_worktree(repo, tmp_path / "scratchpad" / "demo", "outside")
    lock = _add_worktree(repo, repo / ".claude" / "worktrees" / "lock", "lock")
    ci_lock = _add_worktree(repo, repo / ".claude" / "worktrees" / "ci-lock", "ci-lock")
    z_lock = _add_worktree(repo, repo / ".claude" / "worktrees" / "z-lock", "z-lock")
    own = wdb.database_name(outside)
    locks = ("repo_test_lock", "repo_test_ci_lock", "repo_test_z_lock")
    docker = _bench_docker("repo_test_demo", own, *locks, home=repo)

    found = doctor.sweep_candidates(repo, docker)

    assert not any(candidate.formerly for candidate in found), "each has its own live tree"
    assert {candidate.database: candidate.claimed_by for candidate in found} == {
        "repo_test_demo": home_tree,
        own: outside,
        "repo_test_lock": lock,
        "repo_test_ci_lock": ci_lock,
        "repo_test_z_lock": z_lock,
    }


def test_sweep_keeps_the_former_name_of_a_tree_that_still_stands(doctor, tmp_path, capsys):
    """``/home/natha/grantspider-crawl`` made its database, if any, under the bare name."""
    repo, _ = _make_git_repo(tmp_path)
    crawl = _add_worktree(repo, tmp_path / "repo-crawl", "crawl")
    events: list[str] = []
    docker = _bench_docker("repo_test_repo_crawl", events=events, home=repo)

    assert doctor.sweep(repo, docker, drop=True) == 0
    assert not any(event.startswith("dropped") for event in events)
    assert f"former name: {crawl}" in capsys.readouterr().out

    _git(repo, "worktree", "remove", str(crawl))
    assert doctor.sweep(repo, docker, drop=True) == 0
    assert "dropped repo_test_repo_crawl" in events


def test_a_tree_outside_the_home_reveals_no_stem(doctor, tmp_path):
    """``other_demo`` is not a stem of this repo's just because a tree here is named ``demo``."""
    repo, home_tree = _make_git_repo(tmp_path)
    _git(repo, "worktree", "remove", "--force", str(home_tree))
    _add_worktree(repo, tmp_path / "scratchpad" / "demo", "outside")
    docker = _bench_docker("other_demo", "other_gone", home=repo)

    found = doctor.reconcile(repo, docker)

    assert found.candidates == ()
    assert {"other_demo", "other_gone"} <= set(found.unattributed)


def test_an_older_worktree_db_beside_the_doctor_is_could_not_look(doctor, tmp_path, monkeypatch):
    repo, worktree = _make_git_repo(tmp_path)
    older = types.SimpleNamespace(sanitize=lambda text: text)
    monkeypatch.setattr(doctor, "_load_worktree_db", lambda: older)

    with pytest.raises(doctor.CouldNotLook, match="older than"):
        doctor.teardown(worktree, [], docker=_bench_docker(home=repo), remove=lambda path: None)


# ---------------------------------------------------------------------------
# the removal itself (OS#286)
# ---------------------------------------------------------------------------


def test_new_session_scaffolding_does_not_block_the_removal(doctor, tmp_path):
    """The launcher's own untracked ``.venv`` symlink and ``.envrc`` refused every teardown."""
    _, worktree = _make_git_repo(tmp_path)
    (worktree / ".envrc").write_text('export PYTHONPATH="$PWD/src"\n', encoding="utf-8")

    doctor.remove_worktree(worktree)

    assert not worktree.exists()


def test_an_unexpected_untracked_file_still_refuses_the_removal(doctor, tmp_path):
    """``--force`` would discard real work — the loss this family exists to prevent."""
    _, worktree = _make_git_repo(tmp_path)
    (worktree / "notes.md").write_text("a session's uncommitted work\n", encoding="utf-8")

    with pytest.raises(doctor.WorktreeRemovalRefused):
        doctor.remove_worktree(worktree)

    assert (worktree / "notes.md").read_text(encoding="utf-8") == "a session's uncommitted work\n"


def test_a_real_venv_directory_is_never_deleted_as_scaffolding(doctor, tmp_path):
    """The launcher writes a symlink; a private venv is an environment, not scaffolding."""
    _, worktree = _make_git_repo(tmp_path)
    (worktree / ".venv").unlink()
    (worktree / ".venv" / "bin").mkdir(parents=True)

    doctor.clear_launcher_scaffolding(worktree)

    assert (worktree / ".venv" / "bin").is_dir()


def _dedicated_venv(worktree: Path, *, ignored: bool) -> Path:
    """A private venv built inside ``worktree`` in place of the launcher's symlink.

    Its console script's shebang names the worktree, the way ``uv venv`` writes
    one. ``ignored`` commits a ``.venv`` ignore line first, as every estate repo
    carries; without it git sees the venv as untracked work.
    """
    if ignored:
        (worktree / ".gitignore").write_text(".venv\n", encoding="utf-8")
        _git(worktree, "add", ".gitignore")
        _git(worktree, "commit", "-qm", "ignore the venv")
    (worktree / ".venv").unlink()
    venv_bin = worktree / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "pytest").write_text(f"#!{venv_bin / 'python'}\n", encoding="utf-8")
    return worktree / ".venv"


def test_an_ignored_dedicated_venv_goes_with_the_worktree(doctor, tmp_path):
    """OS#674: the removal takes a private venv itself, so no agent needs ``rm -rf``.

    The AG#2736 agent deleted its own venv before the doctor ran, and the
    confirmation prompt that ``rm -rf`` raises held it for 6h44m. An ignored
    directory never refuses ``git worktree remove``; this pins that it is gone
    afterwards, through the full verb.
    """
    repo, worktree = _make_git_repo(tmp_path)
    venv = _dedicated_venv(worktree, ignored=True)
    docker = _bench_docker("repo_test_demo", home=repo)

    rc = doctor.teardown(
        worktree,
        doctor.default_venvs(worktree),
        docker=docker,
        remove=doctor.remove_worktree,
        name="repo_test_demo",
    )

    assert rc == 0
    assert not venv.exists()
    assert not worktree.exists()


def test_an_unignored_dedicated_venv_refuses_and_is_kept(doctor, tmp_path):
    """A venv git cannot see as ignored is untracked work: refuse, delete nothing."""
    repo, worktree = _make_git_repo(tmp_path)
    venv = _dedicated_venv(worktree, ignored=False)
    docker = _bench_docker("repo_test_demo", home=repo)

    rc = doctor.teardown(
        worktree,
        doctor.default_venvs(worktree),
        docker=docker,
        remove=doctor.remove_worktree,
        name="repo_test_demo",
    )

    assert rc == 1
    assert (venv / "bin" / "pytest").is_file()
    assert not any("dropdb" in call for call in docker.calls)


def test_a_tracked_envrc_is_never_deleted_as_scaffolding(doctor, tmp_path):
    """OS#308: grantspider commits its ``.envrc``, so the name alone proves nothing.

    The launcher's ``.venv`` symlink still goes — the rule is *tracked*, not
    *named ``.envrc``*.
    """
    _, worktree = _make_git_repo(tmp_path, tracked=(".envrc",))

    cleared = doctor.clear_launcher_scaffolding(worktree)

    assert (worktree / ".envrc").read_text(encoding="utf-8") == "committed .envrc\n"
    assert cleared == [".venv"]


def _git_answering_ls_files(shim_dir: Path, status: int) -> None:
    """A ``git`` that exits ``status`` for ``ls-files`` and runs the real git otherwise."""
    real_git = shutil.which("git")
    assert real_git, "the shim delegates to a real git"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    shim.write_text(
        "#!/bin/sh\n"
        'case " $* " in\n'
        f'  *" ls-files "*) exit {status} ;;\n'
        "esac\n"
        f'exec {real_git} "$@"\n',
        encoding="utf-8",
    )
    shim.chmod(0o755)


@pytest.mark.parametrize(
    ("status", "kept"),
    [
        (128, True),  # git ran and could not answer: a corrupt index, an unreadable repo
        (2, True),  # any other non-zero exit: still not git's "did not match"
        (1, False),  # git's "did not match": the launcher's own untracked file
        (0, True),  # git has it under version control
    ],
)
def test_only_a_did_not_match_answer_clears_the_envrc(
    doctor, tmp_path, monkeypatch, status, kept
):
    """OS#609: only exit 1 reads as untracked, the rule ``new-session.sh`` keeps (OS#608).

    Any other exit is git failing to answer, and an unanswered question reads as
    tracked: deleting a file that should have stayed costs the operator's work.
    """
    _, worktree = _make_git_repo(tmp_path)
    (worktree / ".envrc").write_text('export PYTHONPATH="$PWD/src"\n', encoding="utf-8")
    _git_answering_ls_files(tmp_path / "shim", status)
    monkeypatch.setenv("PATH", f"{tmp_path / 'shim'}:{os.environ['PATH']}")

    cleared = doctor.clear_launcher_scaffolding(worktree)

    assert (worktree / ".envrc").is_file() is kept
    assert (".envrc" in cleared) is not kept


def test_a_worktree_whose_envrc_is_tracked_tears_down(doctor, tmp_path):
    """The grantspider shape end to end — previously blocked on every retry.

    Deleting the tracked file left ` D .envrc` behind, so git refused; the next
    attempt deleted it again. The worktree could never go through the sanctioned
    path.
    """
    _, worktree = _make_git_repo(tmp_path, tracked=(".envrc",))

    doctor.remove_worktree(worktree)

    assert not worktree.exists()


def _snapshot(tree: Path) -> dict[str, str]:
    """Every path under ``tree`` and what it holds — symlinks by target, files by text."""
    contents: dict[str, str] = {}
    for path in sorted(tree.rglob("*")):
        key = str(path.relative_to(tree))
        if path.is_symlink():
            contents[key] = f"-> {path.readlink()}"
        elif path.is_file():
            contents[key] = path.read_text(encoding="utf-8", errors="replace")
    return contents


def test_a_refused_removal_leaves_the_working_tree_byte_identical(doctor, tmp_path):
    """OS#286 promised a refused teardown changes nothing. OS#308 broke the tree half.

    The refusal was always clean about the databases; it was not clean about the
    working tree, because the scaffolding clear ran *before* the step git can
    still refuse. The operator was left restoring by hand what the doctor
    deleted on the way to failing.
    """
    _, worktree = _make_git_repo(tmp_path, tracked=(".envrc",))
    (worktree / "notes.md").write_text("a session's uncommitted work\n", encoding="utf-8")
    before = _snapshot(worktree)

    with pytest.raises(doctor.WorktreeRemovalRefused):
        doctor.remove_worktree(worktree)

    assert _snapshot(worktree) == before


def test_a_refused_teardown_keeps_the_launcher_symlink(doctor, tmp_path):
    """Through the full verb, with the real removal — the symlink is a mutation too."""
    repo, worktree = _make_git_repo(tmp_path)
    (worktree / "notes.md").write_text("a session's uncommitted work\n", encoding="utf-8")
    docker = _bench_docker("repo_test_demo", home=repo)

    rc = doctor.teardown(
        worktree,
        [doctor.venv_of(repo)],
        docker=docker,
        remove=doctor.remove_worktree,
        name="repo_test_demo",
    )

    assert rc == 1
    assert (worktree / ".venv").is_symlink()
    assert not any("dropdb" in call for call in docker.calls)


# ---------------------------------------------------------------------------
# sweep — the databases whose worktree is already gone (OS#296)
# ---------------------------------------------------------------------------


def _orphans(candidates) -> set[str]:
    return {candidate.database for candidate in candidates if candidate.claimed_by is None}


def _databases(candidates) -> set[str]:
    return {candidate.database for candidate in candidates}


def test_sweep_finds_a_database_whose_worktree_is_gone(doctor, tmp_path):
    """The recovery direction: enumerate what exists, subtract what is live.

    ``repo_test_ghost`` is what a ``git worktree remove --force`` leaves behind —
    the path that named it is gone, so no forward derivation can reach it again.
    """
    repo, worktree = _make_git_repo(tmp_path)
    docker = _bench_docker("repo_test_demo", "repo_test_ghost", home=repo)

    candidates = doctor.sweep_candidates(repo, docker)

    assert _orphans(candidates) == {"repo_test_ghost"}
    assert {c.database: c.claimed_by for c in candidates if c.claimed_by} == {
        "repo_test_demo": worktree
    }


def test_sweep_never_reports_the_shared_bench(doctor, tmp_path):
    """The primary checkout's unsuffixed name is every session's bench, not an orphan."""
    repo, _ = _make_git_repo(tmp_path)
    docker = _bench_docker("repo_test_demo", home=repo)

    assert "repo_test" not in _databases(doctor.sweep_candidates(repo, docker))


def test_sweep_never_reports_another_repos_database(doctor, tmp_path):
    """A name outside this repo's stems on its own bench — hand-made — is never claimed."""
    repo, _ = _make_git_repo(tmp_path)
    docker = _bench_docker("grantspider_test_gs_2044", home=repo)

    assert doctor.sweep_candidates(repo, docker) == []


def test_sweep_finds_an_orphan_on_a_second_stem(doctor, tmp_path):
    """Nothing can tell this file that ``test_research`` is a stem of this repo.

    A *live* worktree reveals it: every database it owns ends with the suffix its
    own path derives, and what stands in front of that suffix is a stem.
    """
    repo, _ = _make_git_repo(tmp_path)
    docker = _bench_docker("repo_test_demo", RESEARCH, "test_research_ghost", home=repo)

    assert _orphans(doctor.sweep_candidates(repo, docker)) == {"test_research_ghost"}


def test_a_live_worktree_with_a_hashed_name_is_not_swept(doctor, wdb, tmp_path):
    """Past 63 bytes the slug is cut away — only the path digest still matches."""
    long_name = "os-296-orphan-sweep-with-a-name-long-enough-to-overflow-the-identifier-limit"
    repo, worktree = _make_git_repo(tmp_path, name=long_name)
    hashed = wdb.database_name(worktree)
    docker = _bench_docker(hashed, home=repo)

    assert not hashed.endswith(wdb.sanitize(long_name)), "not a shortened name — test is vacuous"
    assert _orphans(doctor.sweep_candidates(repo, docker)) == set()


def test_a_worktree_named_test_never_makes_a_bench_an_orphan(doctor, tmp_path):
    """``_test`` is the suffix every bench name ends with, so it reveals no stem.

    Read as one, ``repo_test`` would yield the stem ``repo`` — and every bench on
    the container would then look like an orphan of it.
    """
    repo, _ = _make_git_repo(tmp_path, name="test")
    docker = _bench_docker("repo_test_test", home=repo)

    candidates = doctor.sweep_candidates(repo, docker)

    assert _orphans(candidates) == set()
    assert not {"repo_test", "grantspider_test"} & _databases(candidates)


def test_the_default_sweep_destroys_nothing(doctor, tmp_path, capsys):
    """A heuristic match may not destroy on its own say-so."""
    repo, _ = _make_git_repo(tmp_path)
    docker = _bench_docker("repo_test_ghost", home=repo)

    rc = doctor.sweep(repo, docker)

    assert rc == 1
    assert not any("dropdb" in call for call in docker.calls)
    assert "repo_test_ghost" in capsys.readouterr().out


def test_sweep_drops_only_the_orphan_and_only_when_told(doctor, tmp_path):
    repo, _ = _make_git_repo(tmp_path)
    docker = _bench_docker("repo_test_demo", "repo_test_ghost", home=repo)

    rc = doctor.sweep(repo, docker, drop=True)

    assert rc == 0
    assert [call[-1] for call in docker.calls if "dropdb" in call] == ["repo_test_ghost"]


def test_sweep_names_what_each_candidate_was_matched_against(doctor, tmp_path, capsys):
    """The inference is absence, not derivation — the operator has to audit it."""
    repo, worktree = _make_git_repo(tmp_path)
    docker = _bench_docker("repo_test_demo", "repo_test_ghost", home=repo)

    doctor.sweep(repo, docker)

    printed = capsys.readouterr().out
    assert str(worktree) in printed
    assert "repo_test_demo" in printed


def test_sweep_refuses_when_docker_will_not_answer(doctor, tmp_path):
    """Silence is not an empty container — that is an orphan wearing a success message."""
    repo, _ = _make_git_repo(tmp_path)

    with pytest.raises(doctor.CouldNotLook):
        doctor.sweep_candidates(repo, lambda args: None)


def test_sweep_refuses_when_no_postgres_is_running(doctor, tmp_path):
    """A stopped bench still holds every database; it just cannot be asked."""
    repo, _ = _make_git_repo(tmp_path)
    docker = ScriptedDocker({"ps --format": "redis\n"})

    with pytest.raises(doctor.CouldNotLook):
        doctor.sweep_candidates(repo, docker)


def _deployed(tmp_path: Path, *sources: Path) -> Path:
    """The deploy shape a pickup repo gets: named files, no ``shared/`` tree, no siblings."""
    target = tmp_path / "deployed"
    target.mkdir()
    for source in sources:
        (target / source.name).write_bytes(source.read_bytes())
    return target / "worktree_doctor.py"


def _fake_docker(tmp_path: Path, *databases: str, home: Path) -> None:
    """A ``docker`` on PATH that answers the reads the sweep makes, its bench in ``home``."""
    listing = "".join(f"echo {name}; " for name in databases)
    script = tmp_path / "docker"
    script.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        '  *"--format {{.Names}}"*) echo repo-test-pg ;;\n'
        '  *"{{range .Config.Env}}"*) echo POSTGRES_USER=repo ;;\n'
        f'  *"{WORKDIR_LABEL}"*) echo {home} ;;\n'
        f"  *pg_database*) {listing};;\n"
        "esac\n",
        encoding="utf-8",
    )
    script.chmod(0o755)


def test_a_doctor_without_the_derivation_refuses_the_sweep(tmp_path):
    """``_load_worktree_db`` tolerates absence — a sweep inheriting that would lie.

    With no derivation the sweep matches nothing, and nothing reads as "the
    container is clean" when the truth is "I could not look". Stdout must stay
    empty: a refusal belongs on stderr, where nothing mistakes it for a result.
    """
    repo, _ = _make_git_repo(tmp_path)
    lone = _deployed(tmp_path, SCRIPT)

    result = subprocess.run(
        [sys.executable, str(lone), "sweep", "--repo", str(repo)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert result.stdout.strip() == ""
    assert "worktree_db" in result.stderr


def test_the_cli_sweeps_a_materialised_copy_through_repo(tmp_path, monkeypatch):
    """``--repo`` is what makes the doctor work outside its own checkout.

    That path must not need ``guard_shared_venv.py`` either: the sweep looks at
    databases, not venvs, and the guard is not deployed beside this copy.
    """
    repo, _ = _make_git_repo(tmp_path)
    lone = _deployed(tmp_path, SCRIPT, DB_SCRIPT)
    _fake_docker(
        tmp_path, "postgres", "repo_test", "repo_test_demo", "repo_test_ghost", home=repo
    )
    monkeypatch.setenv("PATH", f"{tmp_path}:{__import__('os').environ['PATH']}")

    result = subprocess.run(
        [sys.executable, str(lone), "sweep", "--repo", str(repo)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1, result.stderr
    assert "repo_test_ghost" in result.stdout


def test_the_cli_refuses_a_sweep_it_was_told_not_to_look_at(tmp_path):
    """``--no-docker`` leaves a docker-only verb nothing to reconcile against."""
    repo, _ = _make_git_repo(tmp_path)

    result = _run("sweep", "--repo", str(repo), "--no-docker")

    assert result.returncode == 2
    assert result.stdout.strip() == ""
    assert "reconcile" in result.stderr


# ---------------------------------------------------------------------------
# a doctor that cannot derive a name must not act (OS#305)
# ---------------------------------------------------------------------------


def test_ownership_refuses_rather_than_reporting_an_unowned_tree(doctor, tmp_path, monkeypatch):
    """``UNOWNED`` is a finding. "I could not derive any name" is not one.

    Folding them together is what let a teardown remove the worktree and report
    success while dropping nothing.
    """
    _, worktree = _make_git_repo(tmp_path)
    monkeypatch.setattr(doctor, "_load_worktree_db", lambda: None)

    with pytest.raises(doctor.CouldNotLook):
        doctor._ownership(worktree)


def test_a_primary_checkout_is_still_genuinely_unowned(doctor, tmp_path):
    """The sentinel must keep working where it means what it says."""
    repo, _ = _make_git_repo(tmp_path)

    assert doctor._ownership(repo) == doctor.UNOWNED


def test_teardown_refuses_before_removing_when_it_cannot_derive(doctor, tmp_path, monkeypatch):
    """The refusal has to land before the removal, or the names are unreachable forever.

    Once the path is gone no forward derivation can reach those databases again —
    the asymmetry that made this worse in ``teardown`` than in ``sweep``.
    """
    repo, worktree = _make_git_repo(tmp_path)
    docker = _bench_docker("repo_test_demo", home=repo)
    removed: list[Path] = []
    monkeypatch.setattr(doctor, "_load_worktree_db", lambda: None)

    with pytest.raises(doctor.CouldNotLook):
        doctor.teardown(worktree, [doctor.venv_of(repo)], docker=docker, remove=removed.append)

    assert removed == []
    assert not any("dropdb" in call for call in docker.calls)


def test_a_lone_doctor_refuses_the_teardown_and_removes_nothing(tmp_path, monkeypatch):
    """The shape that actually occurs: the doctor materialised **alone** at a scratch path.

    Agents extract it there because a checkout's own copy is stale, and the
    sanctioned workaround silently disarmed half the tool — four orphan
    databases in one dispatch. Stdout must stay empty: nothing may read as a
    result the verb never reached.
    """
    repo, worktree = _make_git_repo(tmp_path)
    lone = _deployed(tmp_path, SCRIPT)
    _fake_docker(tmp_path, "postgres", "repo_test", "repo_test_demo", home=repo)
    monkeypatch.setenv("PATH", f"{tmp_path}:{__import__('os').environ['PATH']}")

    result = subprocess.run(
        [sys.executable, str(lone), "teardown", str(worktree), "--repo", str(repo)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert result.stdout.strip() == ""
    assert "worktree_db" in result.stderr
    assert worktree.is_dir()


def test_the_pair_tears_the_same_worktree_down(tmp_path, monkeypatch):
    """The negative control in the same run: extracted *with* its sibling, it works.

    Without this beside the refusal, a doctor broken outright would pass the
    test above for the wrong reason.
    """
    repo, worktree = _make_git_repo(tmp_path)
    pair = _deployed(tmp_path, SCRIPT, DB_SCRIPT)
    _fake_docker(tmp_path, "postgres", "repo_test", "repo_test_demo", home=repo)
    monkeypatch.setenv("PATH", f"{tmp_path}:{__import__('os').environ['PATH']}")

    result = subprocess.run(
        [sys.executable, str(pair), "teardown", str(worktree), "--repo", str(repo)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert not worktree.exists()


def test_a_lone_doctor_refuses_the_check_it_cannot_answer(tmp_path):
    """``check`` reports owned databases; with no derivation it reports none of them."""
    repo, worktree = _make_git_repo(tmp_path)
    lone = _deployed(tmp_path, SCRIPT)

    result = subprocess.run(
        [sys.executable, str(lone), "check", str(worktree), "--repo", str(repo)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "worktree_db" in result.stderr


def test_a_no_docker_teardown_says_the_databases_were_left(doctor, tmp_path, capsys):
    """Explicit intent, but the same silence — and silence reads as "there were none"."""
    _, worktree = _make_git_repo(tmp_path)

    rc = doctor.teardown(worktree, [], docker=None, remove=lambda path: None)

    assert rc == 0
    assert "neither named nor dropped" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# a docker that cannot list the databases must not let teardown act (OS#502)
# ---------------------------------------------------------------------------
#
# Each shape below occurred in grantspider on 2026-09-17: Docker Desktop hung
# (`docker ps` timed out, so the runner answered None), and Docker Desktop
# restarted with no bench running (`docker ps` answered an empty list). Both
# times teardown printed `removed <path>`, dropped nothing and exited 0, and
# the worktree's database was left where only `sweep` could find it again.

PG_ENV = "inspect --format {{range .Config.Env}}{{println .}}{{end}} grantspider-test-pg"
OTHER_ENV = "inspect --format {{range .Config.Env}}{{println .}}{{end}} other-pg"

#: Every way the docker runner can fail to say what the bench holds.
SILENCES = {
    "ps-unanswered": lambda: FakeDocker(output=None),
    "no-postgres-running": lambda: ScriptedDocker({"ps --format": ""}),
    # A second Postgres that answers, so the bench's silence cannot pass for
    # "no Postgres running": skipping it would leave a listing with no owned name.
    "inspect-unanswered": lambda: ScriptedDocker(
        {
            "ps --format": "other-pg\ngrantspider-test-pg\n",
            OTHER_ENV: "POSTGRES_USER=grantspider\n",
            PG_ENV: None,
        },
        databases=frozenset({"postgres", "repo_test"}),
    ),
    "listing-unanswered": lambda: ScriptedDocker(
        {"ps --format": "grantspider-test-pg\n", PG_ENV: "POSTGRES_USER=grantspider\n"},
        databases=frozenset(),  # no maintenance database: the psql listing gets None
    ),
}


@pytest.mark.parametrize("silence", sorted(SILENCES))
def test_teardown_refuses_before_removing_when_docker_cannot_list(doctor, tmp_path, silence):
    """The refusal must land before ``remove``: after it, no derivation reaches the names."""
    repo, worktree = _make_git_repo(tmp_path)
    docker = SILENCES[silence]()
    removed: list[Path] = []

    with pytest.raises(doctor.CouldNotLook):
        doctor.teardown(worktree, [doctor.venv_of(repo)], docker=docker, remove=removed.append)

    assert removed == []
    assert not any("dropdb" in call for call in docker.calls)


@pytest.mark.parametrize("silence", sorted(SILENCES))
def test_check_and_drop_refuse_when_docker_cannot_list(doctor, tmp_path, silence):
    """``check`` reports the owned databases; an empty report would read as "none"."""
    _, worktree = _make_git_repo(tmp_path)

    with pytest.raises(doctor.CouldNotLook):
        doctor.database_hits(worktree, SILENCES[silence]())
    docker = SILENCES[silence]()
    with pytest.raises(doctor.CouldNotLook):
        doctor.drop_database(worktree, docker)
    assert not any("dropdb" in call for call in docker.calls)


def test_a_primary_checkout_needs_no_docker_to_own_nothing(doctor, tmp_path):
    """``UNOWNED`` is derived from the path alone, so a silent docker cannot change it."""
    repo, _ = _make_git_repo(tmp_path)
    docker = FakeDocker(output=None)

    assert doctor.database_hits(repo, docker) == []
    assert docker.calls == []


#: The `docker` stub's answer to each read, per shape. A `case` arm that runs
#: `exit 1` is docker failing, which the runner turns into None.
CLI_SILENCES = {
    "ps-unanswered": ("exit 1", "exit 1", "exit 1"),
    "no-postgres-running": (":", "exit 1", "exit 1"),
    "inspect-unanswered": (
        "echo other-pg; echo repo-test-pg",
        'case "$*" in *other-pg) echo POSTGRES_USER=repo ;; *) exit 1 ;; esac',
        "echo postgres; echo repo_test",
    ),
    "listing-unanswered": ("echo repo-test-pg", "echo POSTGRES_USER=repo", "exit 1"),
}


def _logging_docker(
    tmp_path: Path, names: str, env: str, listing: str, drop: str = ":", *, label: str = ":"
) -> Path:
    """A ``docker`` on PATH that logs every argv, so a test can prove no drop was made.

    ``drop`` is what ``dropdb`` does; the default succeeds silently, as dropdb does.
    ``label`` answers the compose ``working_dir`` read; the default prints nothing,
    so the bench is unplaced unless a test places it.
    """
    log = tmp_path / "docker-calls"
    script = tmp_path / "docker"
    script.write_text(
        "#!/bin/sh\n"
        f'echo "$*" >> {log}\n'
        'case "$*" in\n'
        f'  *"--format {{{{.Names}}}}"*) {names} ;;\n'
        f'  *"{{{{range .Config.Env}}}}"*) {env} ;;\n'
        f'  *"{WORKDIR_LABEL}"*) {label} ;;\n'
        f"  *pg_database*) {listing} ;;\n"
        f"  *dropdb*) {drop} ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    log.touch()
    return log


#: What each refusal must tell the operator — the fix differs per shape.
SILENCE_REASONS = {
    "ps-unanswered": "did not answer `docker ps`",
    "no-postgres-running": "no running Postgres container",
    "inspect-unanswered": "did not answer `docker inspect repo-test-pg`",
    "listing-unanswered": "repo-test-pg did not answer `SELECT datname",
}


@pytest.mark.parametrize("silence", sorted(CLI_SILENCES))
def test_the_cli_teardown_exits_2_and_keeps_the_worktree(tmp_path, monkeypatch, silence):
    """OS#502 as the operator met it: exit 2, the refusal on stderr, nothing removed."""
    repo, worktree = _make_git_repo(tmp_path)
    log = _logging_docker(tmp_path, *CLI_SILENCES[silence])
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("teardown", str(worktree), "--repo", str(repo))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "teardown refused" in result.stderr
    assert SILENCE_REASONS[silence] in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout.strip() == ""
    assert worktree.is_dir()
    assert "dropdb" not in log.read_text(encoding="utf-8")


@pytest.mark.parametrize("silence", sorted(CLI_SILENCES))
def test_the_cli_check_exits_2_when_docker_cannot_list(tmp_path, monkeypatch, silence):
    repo, worktree = _make_git_repo(tmp_path)
    _logging_docker(tmp_path, *CLI_SILENCES[silence])
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("check", str(worktree), "--repo", str(repo))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "check refused" in result.stderr
    assert "Traceback" not in result.stderr


def test_the_cli_teardown_still_drops_what_a_live_bench_holds(tmp_path, monkeypatch):
    """The regression pin: a docker that answers still gets its database dropped."""
    repo, worktree = _make_git_repo(tmp_path)
    log = _logging_docker(
        tmp_path,
        "echo repo-test-pg",
        "echo POSTGRES_USER=repo",
        "echo postgres; echo repo_test; echo repo_test_demo",
        label=f"echo {repo}",
    )
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("teardown", str(worktree), "--repo", str(repo))

    assert result.returncode == 0, result.stderr
    assert f"removed {worktree}" in result.stdout
    assert "dropped repo_test_demo (repo-test-pg)" in result.stdout
    assert not worktree.exists()
    drops = [line for line in log.read_text(encoding="utf-8").splitlines() if "dropdb" in line]
    assert len(drops) == 1 and drops[0].endswith(" repo_test_demo")


# ---------------------------------------------------------------------------
# a drop docker did not confirm is not a drop (OS#717)
# ---------------------------------------------------------------------------
#
# ``drop_held`` used to append every database it had *asked* docker to drop, so a
# dropdb that failed printed ``dropped <name>`` and exited 0 — the OS#502 shape
# on the drop side. The worktree is already gone by then, so the name can no
# longer be derived: the operator has to be told, on stderr, to run ``sweep``.


def _unconfirmed_drops(bench: ScriptedDocker, events: list[str]) -> Callable:
    """``bench`` for every read; ``None`` — docker's "did not happen" — for each dropdb."""

    def answer(args: list[str]) -> str | None:
        if "dropdb" in args:
            bench.calls.append(args)
            events.append(f"drop attempted {args[-1]}")
            return None
        return bench(args)

    return answer


def _drop_outcome(doctor, capsys, rc: int) -> tuple[str, str]:
    out, err = capsys.readouterr()
    assert rc == 3, (out, err)
    assert doctor.DROP_UNCONFIRMED == 3
    assert "Traceback" not in err
    return out, err


def test_teardown_reports_a_drop_docker_did_not_confirm(doctor, tmp_path, capsys):
    repo, worktree = _make_repo(tmp_path, captured=False)
    events: list[str] = []
    docker = _unconfirmed_drops(_bench_docker("repo_test_demo", home=worktree), events)

    rc = doctor.teardown(
        worktree,
        [doctor.venv_of(repo)],
        docker=docker,
        remove=lambda path: events.append(f"removed {path}"),
        name="repo_test_demo",
    )

    out, err = _drop_outcome(doctor, capsys, rc)
    assert events == [f"removed {worktree}", "drop attempted repo_test_demo"]
    assert "dropped repo_test_demo" not in out
    assert "NOT dropped repo_test_demo (grantspider-test-pg)" in err
    assert "worktree_doctor.py sweep" in err


def test_sweep_drop_reports_each_database_on_its_own_answer(doctor, tmp_path, capsys):
    """One drop refused, then one confirmed: each is reported by its own result.

    The refused one comes first, so a drop loop that gave up at the first
    failure would leave the second unattempted.
    """
    repo, _ = _make_git_repo(tmp_path)
    bench = _bench_docker("repo_test_ghost", "repo_test_wraith", home=repo)

    def answer(args: list[str]) -> str | None:
        if "dropdb" in args and args[-1] == "repo_test_ghost":
            bench.calls.append(args)
            return None
        return bench(args)

    rc = doctor.sweep(repo, answer, drop=True)

    out, err = _drop_outcome(doctor, capsys, rc)
    assert [call[-1] for call in bench.calls if "dropdb" in call] == [
        "repo_test_ghost",
        "repo_test_wraith",
    ]
    assert "dropped repo_test_wraith (grantspider-test-pg)" in out
    assert "dropped repo_test_ghost" not in out
    assert "NOT dropped repo_test_ghost (grantspider-test-pg)" in err
    assert "repo_test_wraith" not in err
    assert "worktree_doctor.py sweep" in err


def test_the_cli_teardown_reports_a_dropdb_that_exited_non_zero(tmp_path, monkeypatch):
    """The real seam: ``docker_output`` turns dropdb's non-zero exit into the refusal."""
    repo, worktree = _make_git_repo(tmp_path)
    log = _logging_docker(
        tmp_path,
        "echo repo-test-pg",
        "echo POSTGRES_USER=repo",
        "echo postgres; echo repo_test; echo repo_test_demo",
        drop='echo "dropdb: error: database removal failed" >&2; exit 1',
        label=f"echo {repo}",
    )
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("teardown", str(worktree), "--repo", str(repo))

    assert result.returncode == 3, (result.stdout, result.stderr)
    assert "Traceback" not in result.stderr
    assert f"removed {worktree}" in result.stdout
    assert "dropped repo_test_demo" not in result.stdout
    assert "NOT dropped repo_test_demo (repo-test-pg)" in result.stderr
    assert "worktree_doctor.py sweep" in result.stderr
    assert not worktree.exists()
    drops = [line for line in log.read_text(encoding="utf-8").splitlines() if "dropdb" in line]
    assert len(drops) == 1 and drops[0].endswith(" repo_test_demo")


# ---------------------------------------------------------------------------
# a repo that declares no bench of its own (OS#716)
# ---------------------------------------------------------------------------
#
# The doctor is byte-identical everywhere, so it cannot know which repos keep a
# Postgres bench. A repo that has none says so in a file of its own; there, and
# only there, "no Postgres running" reads as "owns nothing". Every other silence
# still refuses, and an absent or unreadable declaration means "has a bench".

NO_BENCH = "# ABOUTME: this repo keeps no Postgres test bench.\n# ABOUTME: second line.\nnone\n"

#: Declarations that must read as "has a bench" — the fail-closed side.
NOT_DECLARED = {
    "absent": None,
    "empty": "",
    "only-comments": "# ABOUTME: none\n",
    "another-word": "no\n",
    "two-values": "none\nnone\n",
    "trailing-text": "none please\n",
    "undecodable": b"\xff\xfenone\n",
    "a-directory": "dir",
}

#: Docker up, answering ``ps``, with no Postgres among what it runs.
DOCKER_UP_NO_POSTGRES = "redis\n"


def _declare(root: Path, content: str | bytes | None) -> None:
    """Write ``root``'s bench declaration; None leaves it absent, ``dir`` makes it unreadable."""
    target = root / ".worktree-bench"
    if content is None:
        return
    if content == "dir":
        target.mkdir()
    elif isinstance(content, bytes):
        target.write_bytes(content)
    else:
        target.write_text(content, encoding="utf-8")


def _no_postgres() -> ScriptedDocker:
    return ScriptedDocker({"ps --format": DOCKER_UP_NO_POSTGRES})


def test_a_declaration_of_none_reads_as_no_bench(doctor, tmp_path):
    _declare(tmp_path, NO_BENCH)

    assert doctor.declares_no_bench(tmp_path) is True


def test_a_declaration_with_no_comments_reads_as_no_bench(doctor, tmp_path):
    _declare(tmp_path, "  none  \n\n")

    assert doctor.declares_no_bench(tmp_path) is True


@pytest.mark.parametrize("shape", sorted(NOT_DECLARED))
def test_anything_but_a_well_formed_declaration_means_a_bench(doctor, tmp_path, shape):
    """Fail closed: a typo or an unreadable file keeps today's refusal."""
    _declare(tmp_path, NOT_DECLARED[shape])

    assert doctor.declares_no_bench(tmp_path) is False


def test_no_root_means_a_bench(doctor):
    """A tree git cannot place has no declaration to read."""
    assert doctor.declares_no_bench(None) is False


def test_a_benchless_teardown_proceeds_with_docker_up_and_no_postgres(doctor, tmp_path, capsys):
    repo, worktree = _make_git_repo(tmp_path)
    _declare(repo, NO_BENCH)
    docker = _no_postgres()
    removed: list[Path] = []

    rc = doctor.teardown(worktree, [doctor.venv_of(repo)], docker=docker, remove=removed.append)

    assert rc == 0
    assert removed == [worktree]
    assert "declares no bench" in capsys.readouterr().out
    assert not any("dropdb" in call for call in docker.calls)


def test_the_declaration_is_read_from_the_primary_checkout(doctor, tmp_path):
    """The worktree's own copy is the branch's; the repo's word is its primary's."""
    repo, worktree = _make_git_repo(tmp_path)
    _declare(worktree, NO_BENCH)
    removed: list[Path] = []

    with pytest.raises(doctor.CouldNotLook):
        doctor.teardown(
            worktree, [doctor.venv_of(repo)], docker=_no_postgres(), remove=removed.append
        )

    assert removed == []


def test_a_benchless_teardown_still_refuses_a_docker_silent_on_ps(doctor, tmp_path):
    """The declaration answers "no Postgres running", never "docker would not say"."""
    repo, worktree = _make_git_repo(tmp_path)
    _declare(repo, NO_BENCH)
    removed: list[Path] = []

    with pytest.raises(doctor.CouldNotLook, match="did not answer `docker ps`"):
        doctor.teardown(
            worktree, [doctor.venv_of(repo)], docker=FakeDocker(output=None), remove=removed.append
        )

    assert removed == []


@pytest.mark.parametrize("silence", sorted(set(SILENCES) - {"no-postgres-running"}))
def test_a_benchless_teardown_still_refuses_every_other_silence(doctor, tmp_path, silence):
    """A Postgres that will not describe or list itself may be a bench after all."""
    repo, worktree = _make_git_repo(tmp_path)
    _declare(repo, NO_BENCH)
    docker = SILENCES[silence]()
    removed: list[Path] = []

    with pytest.raises(doctor.CouldNotLook):
        doctor.teardown(worktree, [doctor.venv_of(repo)], docker=docker, remove=removed.append)

    assert removed == []
    assert not any("dropdb" in call for call in docker.calls)


@pytest.mark.parametrize("shape", sorted(NOT_DECLARED))
def test_an_undeclared_repo_with_no_postgres_still_refuses(doctor, tmp_path, shape):
    """The OS#502 pin: without a well-formed declaration, no Postgres is "could not look"."""
    repo, worktree = _make_git_repo(tmp_path)
    _declare(repo, NOT_DECLARED[shape])
    removed: list[Path] = []

    with pytest.raises(doctor.CouldNotLook, match="no running Postgres container"):
        doctor.teardown(
            worktree, [doctor.venv_of(repo)], docker=_no_postgres(), remove=removed.append
        )

    assert removed == []


def test_a_benchless_repo_still_drops_what_a_running_postgres_holds(doctor, tmp_path, capsys):
    """The declaration short-circuits only the empty listing; a live bench is still read."""
    repo, worktree = _make_git_repo(tmp_path)
    _declare(repo, NO_BENCH)
    docker = _bench_docker("repo_test_demo", home=repo)

    rc = doctor.teardown(worktree, [doctor.venv_of(repo)], docker=docker, remove=lambda path: None)

    out = capsys.readouterr().out
    assert rc == 0
    assert "dropped repo_test_demo (grantspider-test-pg)" in out
    assert "declares no bench" not in out, "a teardown that dropped something owned something"


def test_an_undeclared_teardown_that_drops_nothing_says_nothing_of_a_bench(
    doctor, tmp_path, capsys
):
    """The note is the declaration's; a bench that held nothing must not print it."""
    repo, worktree = _make_git_repo(tmp_path)

    rc = doctor.teardown(
        worktree, [doctor.venv_of(repo)], docker=_bench_docker(home=repo), remove=lambda path: None
    )

    assert rc == 0
    assert "declares no bench" not in capsys.readouterr().out


def test_a_benchless_sweep_with_no_postgres_finds_nothing_to_reconcile(doctor, tmp_path, capsys):
    repo, _ = _make_git_repo(tmp_path)
    _declare(repo, NO_BENCH)

    assert doctor.sweep(repo, _no_postgres()) == 0
    out = capsys.readouterr().out
    assert "declares no bench" in out
    assert "No orphans" not in out, "a benchless pass must not read like a bench that was asked"


def test_a_benchless_sweep_of_a_running_postgres_still_reconciles(doctor, tmp_path, capsys):
    """The declaration answers only the empty listing; a live Postgres is reconciled."""
    repo, _ = _make_git_repo(tmp_path)
    _declare(repo, NO_BENCH)

    assert doctor.sweep(repo, _bench_docker("repo_test_ghost", home=repo)) == 1
    out = capsys.readouterr().out
    assert "repo_test_ghost" in out
    assert "declares no bench" not in out


def test_a_benchless_sweep_still_refuses_a_docker_silent_on_ps(doctor, tmp_path):
    repo, _ = _make_git_repo(tmp_path)
    _declare(repo, NO_BENCH)

    with pytest.raises(doctor.CouldNotLook):
        doctor.sweep_candidates(repo, lambda args: None)


def test_the_cli_tears_down_a_benchless_worktree_with_no_postgres(tmp_path, monkeypatch):
    repo, worktree = _make_git_repo(tmp_path)
    _declare(repo, NO_BENCH)
    log = _logging_docker(tmp_path, "echo redis", "echo REDIS_VERSION=7", "exit 1")
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("teardown", str(worktree), "--repo", str(repo))

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"removed {worktree}" in result.stdout
    assert "declares no bench" in result.stdout
    assert not worktree.exists()
    assert "dropdb" not in log.read_text(encoding="utf-8")


def test_the_cli_still_refuses_a_benchless_teardown_when_ps_is_silent(tmp_path, monkeypatch):
    repo, worktree = _make_git_repo(tmp_path)
    _declare(repo, NO_BENCH)
    _logging_docker(tmp_path, "exit 1", "exit 1", "exit 1")
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("teardown", str(worktree), "--repo", str(repo))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "did not answer `docker ps`" in result.stderr
    assert result.stdout.strip() == ""
    assert worktree.is_dir()


# ---------------------------------------------------------------------------
# cleanup-merged — dispatch SKILL.md §5 as one command (OS#571)
# ---------------------------------------------------------------------------
#
# Real git throughout: a bare ``origin``, a primary checkout, a session worktree
# whose branch was merged on the "server" from a scratch clone. ``gh`` is a stub
# on PATH that answers from files and logs every argv, so a test can assert the
# refs-API DELETE was — or was never — made. Nothing here touches the network.

HEAD_BRANCH = "session/demo"
DELETE_CALL = f"api -X DELETE repos/o/r/git/refs/heads/{HEAD_BRANCH}"

GH_STUB = r"""#!/bin/sh
echo "$*" >> "$GH_STUB/calls"
echo "${GIT_DIR-unset}" > "$GH_STUB/git_dir"
case "$*" in
  "pr view"*)
    if [ -f "$GH_STUB/fail" ]; then echo "HTTP 502: Bad Gateway" >&2; exit 1; fi
    if [ -f "$GH_STUB/pr-$3.json" ]; then cat "$GH_STUB/pr-$3.json"; else cat "$GH_STUB/pr.json"; fi ;;
  "repo view"*) cat "$GH_STUB/default" ;;
  "pr list"*"--state merged"*) cat "$GH_STUB/merged-$(echo "$6" | tr / _).json" ;;
  "pr list"*) cat "$GH_STUB/children.json" ;;
  "api --paginate repos/o/r/branches?protected=true "*) cat "$GH_STUB/protected" ;;
  "api graphql"*) for arg; do last=$arg; done; cat "$GH_STUB/timeline-${last#number=}.json" ;;
  "api -X DELETE"*) exit 0 ;;
  *) echo "unexpected gh $*" >&2; exit 64 ;;
esac
"""


def _pr_json(state: str = "MERGED", head: str = HEAD_BRANCH, base: str = "main") -> str:
    return (
        f'{{"state": "{state}", "headRefName": "{head}", "baseRefName": "{base}", '
        '"isCrossRepository": false, "url": "https://github.com/o/r/pull/7"}'
    )


@pytest.fixture
def gh(tmp_path, monkeypatch):
    """The stub's control directory: write ``pr.json`` / ``children.json`` / ``fail``."""
    stub = tmp_path / "gh-stub"
    (stub / "bin").mkdir(parents=True)
    script = stub / "bin" / "gh"
    script.write_text(GH_STUB, encoding="utf-8")
    script.chmod(0o755)
    (stub / "pr.json").write_text(_pr_json(), encoding="utf-8")
    (stub / "children.json").write_text("[]", encoding="utf-8")
    (stub / "default").write_text("main\n", encoding="utf-8")
    (stub / "protected").write_text("main\n", encoding="utf-8")
    (stub / "calls").write_text("", encoding="utf-8")
    monkeypatch.setenv("GH_STUB", str(stub))
    monkeypatch.setenv("PATH", f"{stub / 'bin'}:{os.environ['PATH']}")
    return stub


def _gh_calls(stub: Path) -> list[str]:
    return (stub / "calls").read_text(encoding="utf-8").splitlines()


def _has_branch(repo: Path, branch: str = HEAD_BRANCH) -> bool:
    return (
        subprocess.run(
            ["git", "-C", str(repo), "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
            check=False,
        ).returncode
        == 0
    )


def _merged_repo(tmp_path: Path, *, siblings: bool = False) -> tuple[Path, Path]:
    """A primary checkout whose session branch was pushed and merged on origin.

    The primary checkout has not fetched since the merge — the shape a real
    session sees — so its ``origin/main`` does not yet carry the branch.
    """
    repo, worktree = _make_git_repo(tmp_path)
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(repo, "remote", "add", "origin", str(origin))
    _git(repo, "push", "-q", "-u", "origin", "main")
    (worktree / "feature.txt").write_text("feature\n", encoding="utf-8")
    _git(worktree, "add", "feature.txt")
    _git(worktree, "commit", "-qm", "feature")
    _git(worktree, "push", "-q", "-u", "origin", HEAD_BRANCH)

    server = tmp_path / "server"
    _git(tmp_path, "clone", "-q", str(origin), str(server))
    _git(server, "config", "user.email", "t@example.com")
    _git(server, "config", "user.name", "t")
    _git(server, "merge", "-q", "--no-ff", f"origin/{HEAD_BRANCH}", "-m", "Merge #7")
    _git(server, "push", "-q", "origin", "main")

    if siblings:
        for suffix in (".baseline", ".review"):
            _git(repo, "worktree", "add", "-q", "--detach", f"{worktree}{suffix}", "main")
    return repo, worktree


def _bench(repo: Path) -> ScriptedDocker:
    """``repo``'s running Postgres holding only the shared bench — the sweep finds no orphan."""
    return _bench_docker(home=repo)


def test_cleanup_refuses_an_open_pr_and_touches_nothing(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path)
    (gh / "pr.json").write_text(_pr_json(state="OPEN"), encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)
    assert "OPEN" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# cleanup-merged --with-ancestors — a stack, from its last PR (OS#573)
# ---------------------------------------------------------------------------


def _timeline(*bases: str, more: bool = False) -> str:
    """The GraphQL reply for a PR that left each of ``bases`` in turn, oldest first."""
    items = {"pageInfo": {"hasNextPage": more}, "nodes": [{"oldBase": base} for base in bases]}
    return json.dumps({"data": {"repository": {"pullRequest": {"timelineItems": items}}}})


def _stack(tmp_path: Path, gh: Path) -> tuple[Path, dict[int, Path]]:
    """PR #7 (session/demo) over #6 (session/mid) over #5 (session/low), all merged to main.

    Each has its worktree standing. Returns the checkout and each PR's worktree.
    """
    repo, worktree = _merged_repo(tmp_path)
    trees = {7: worktree}
    for number, name in ((6, "mid"), (5, "low")):
        trees[number] = worktree.parent / name
        _git(repo, "worktree", "add", "-q", "-b", f"session/{name}", str(trees[number]), "main")
        (gh / f"pr-{number}.json").write_text(_pr_json(head=f"session/{name}"), encoding="utf-8")
        (gh / f"merged-session_{name}.json").write_text(f'[{{"number": {number}}}]', encoding="utf-8")
    (gh / "timeline-7.json").write_text(_timeline("session/mid"), encoding="utf-8")
    (gh / "timeline-6.json").write_text(_timeline("session/low"), encoding="utf-8")
    (gh / "timeline-5.json").write_text(_timeline(), encoding="utf-8")
    return repo, trees


def _verdicts(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith("cleanup-merged #")]


def test_a_stack_is_cleaned_from_its_last_pr(doctor, tmp_path, gh, capsys):
    repo, trees = _stack(tmp_path, gh)

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert not any(tree.exists() for tree in trees.values())
    assert not any(_has_branch(repo, b) for b in (HEAD_BRANCH, "session/mid", "session/low"))
    assert _verdicts(out) == [f"cleanup-merged #{n}: clean" for n in (7, 6, 5)]


def test_without_the_flag_the_stack_is_neither_read_nor_touched(doctor, tmp_path, gh, capsys):
    repo, trees = _stack(tmp_path, gh)

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    out = capsys.readouterr().out
    assert rc == 0, out
    assert trees[6].is_dir() and trees[5].is_dir()
    assert not any(call.startswith("api graphql") for call in _gh_calls(gh))


def test_an_ancestor_already_clean_costs_nothing(doctor, tmp_path, gh, capsys):
    repo, trees = _stack(tmp_path, gh)
    for number in (6, 5):
        assert doctor.cleanup_merged(repo, number, _bench(repo)) == 0
    capsys.readouterr()

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert "branch session/mid: absent" in out
    assert "branch session/low: absent" in out
    assert len(_verdicts(out)) == 3


def test_an_ancestors_refusal_stops_the_stack_and_names_it(doctor, tmp_path, gh, capsys):
    repo, trees = _stack(tmp_path, gh)
    (trees[6] / "unsaved.txt").write_text("work\n", encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 1, out
    assert not trees[7].exists()
    assert trees[6].is_dir() and trees[5].is_dir()
    assert _verdicts(out) == ["cleanup-merged #7: clean", "cleanup-merged #6: refused"]
    assert out.splitlines()[-1] == "stopped at #6 — ancestors not cleaned: #5"


def test_the_childs_own_refusal_leaves_every_ancestor_standing(doctor, tmp_path, gh, capsys):
    repo, trees = _stack(tmp_path, gh)
    (trees[7] / "unsaved.txt").write_text("work\n", encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 1, out
    assert all(tree.is_dir() for tree in trees.values())
    assert out.splitlines()[-1] == "stopped at #7 — ancestors not cleaned: #6, #5"


@pytest.mark.parametrize(
    "reply", ["not json", '{"data": {"repository": {"pullRequest": null}}}', _timeline("x", more=True)]
)
def test_a_stack_that_cannot_be_read_removes_nothing(doctor, tmp_path, gh, capsys, reply):
    repo, trees = _stack(tmp_path, gh)
    (gh / "timeline-6.json").write_text(reply, encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 2, out
    assert all(tree.is_dir() for tree in trees.values())
    assert "#6" in out


def test_a_trunk_the_pr_was_moved_off_is_not_its_parent(doctor, tmp_path, gh, capsys):
    """``develop`` is the default branch: its merged PRs are promotes, never this PR's parent."""
    repo, trees = _stack(tmp_path, gh)
    (gh / "default").write_text("develop\n", encoding="utf-8")
    (gh / "timeline-7.json").write_text(_timeline("develop", "main"), encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert "ancestors: absent" in out
    assert not any("--state merged" in call for call in _gh_calls(gh))


def test_a_former_base_with_no_merged_pr_is_said_and_left(doctor, tmp_path, gh, capsys):
    repo, trees = _stack(tmp_path, gh)
    (gh / "merged-session_mid.json").write_text("[]", encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert "ancestor session/mid: absent — no merged PR has it as its head" in out
    assert trees[6].is_dir()


def test_a_stack_that_names_itself_ends(doctor, tmp_path, gh, capsys):
    """Two PRs that were each once based on the other must not walk for ever."""
    repo, trees = _stack(tmp_path, gh)
    (gh / "timeline-6.json").write_text(_timeline(HEAD_BRANCH), encoding="utf-8")
    (gh / "merged-session_demo.json").write_text('[{"number": 7}]', encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert _verdicts(out) == ["cleanup-merged #7: clean", "cleanup-merged #6: clean"]


def test_an_ancestor_reached_twice_is_cleaned_once_latest_base_first(doctor, tmp_path, gh, capsys):
    """#7 left #5's branch for #6's, and #6 stands on #5 too."""
    repo, _ = _stack(tmp_path, gh)
    (gh / "timeline-7.json").write_text(_timeline("session/low", "session/mid"), encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert "ancestors: done — #6, #5\n" in out
    assert _verdicts(out) == [f"cleanup-merged #{n}: clean" for n in (7, 6, 5)]


def test_both_ways_a_pr_leaves_a_base_are_asked_for(doctor, tmp_path, gh):
    repo, _ = _stack(tmp_path, gh)

    doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    asked = (gh / "calls").read_text(encoding="utf-8")
    assert "itemTypes: [AUTOMATIC_BASE_CHANGE_SUCCEEDED_EVENT, BASE_REF_CHANGED_EVENT]" in asked
    assert "... on AutomaticBaseChangeSucceededEvent { oldBase }" in asked
    assert "... on BaseRefChangedEvent { oldBase: previousRefName }" in asked


def test_a_merged_pr_lookup_that_cannot_be_read_removes_nothing(doctor, tmp_path, gh, capsys):
    """Read as "no merged PR", it would report a clean stack that was never looked at."""
    repo, trees = _stack(tmp_path, gh)
    (gh / "merged-session_mid.json").write_text("not json", encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 2, out
    assert all(tree.is_dir() for tree in trees.values())


def test_a_second_trunk_the_pr_was_moved_off_is_not_its_parent(doctor, tmp_path, gh, capsys):
    """``staging`` is no base, default or current branch here; only its protection names it."""
    repo, _ = _stack(tmp_path, gh)
    _git(repo, "branch", "staging", "main")
    _git(repo, "push", "-q", "origin", "staging")
    (gh / "protected").write_text("main\nstaging\n", encoding="utf-8")
    (gh / "timeline-7.json").write_text(_timeline("staging"), encoding="utf-8")
    (gh / "pr-9.json").write_text(_pr_json(head="staging"), encoding="utf-8")
    (gh / "merged-staging.json").write_text('[{"number": 9}]', encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    assert rc == 0
    assert "ancestors: absent" in capsys.readouterr().out
    assert _has_branch(repo, "staging")
    assert "api -X DELETE repos/o/r/git/refs/heads/staging" not in _gh_calls(gh)


def test_a_promote_named_by_hand_is_refused_by_its_heads_protection(doctor, tmp_path, gh, capsys):
    repo, _ = _merged_repo(tmp_path)
    _git(repo, "branch", "staging", "main")
    (gh / "protected").write_text("main\nstaging\n", encoding="utf-8")
    (gh / "pr.json").write_text(_pr_json(head="staging"), encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 9, _bench(repo))

    assert rc == 1
    assert "its head staging is a trunk" in capsys.readouterr().out
    assert _has_branch(repo, "staging")


def _merged_into_its_parent(tmp_path: Path, gh: Path) -> tuple[Path, dict[int, Path]]:
    """The stack, where #6 merged into #5's branch and that branch is gone from origin."""
    repo, trees = _stack(tmp_path, gh)
    (gh / "pr-6.json").write_text(_pr_json(head="session/mid", base="session/low"), encoding="utf-8")
    (gh / "timeline-7.json").write_text(_timeline("session/mid", "session/low"), encoding="utf-8")
    return repo, trees


def test_an_ancestor_merged_into_a_branch_now_gone_is_proven_on_the_trunk(
    doctor, tmp_path, gh, capsys
):
    repo, trees = _merged_into_its_parent(tmp_path, gh)

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert "every copy of session/mid that remains is on origin/main" in out
    assert not any(tree.exists() for tree in trees.values())


def test_that_ancestor_is_refused_when_its_work_is_not_on_the_trunk(doctor, tmp_path, gh, capsys):
    repo, trees = _merged_into_its_parent(tmp_path, gh)
    (trees[6] / "late.txt").write_text("late\n", encoding="utf-8")
    _git(trees[6], "add", "late.txt")
    _git(trees[6], "commit", "-qm", "after the merge")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    assert rc == 1
    assert "carries commits not on origin/main" in capsys.readouterr().out
    assert trees[6].is_dir() and _has_branch(repo, "session/mid")


def test_an_ancestor_whose_base_still_stands_is_proven_there(doctor, tmp_path, gh, capsys):
    """Its work is on ``release`` alone, so the stack's own trunk would refuse it."""
    repo, trees = _stack(tmp_path, gh)
    (trees[6] / "mid.txt").write_text("mid\n", encoding="utf-8")
    _git(trees[6], "add", "mid.txt")
    _git(trees[6], "commit", "-qm", "mid")
    _git(trees[6], "push", "-q", "origin", "session/mid:release")
    (gh / "pr-6.json").write_text(_pr_json(head="session/mid", base="release"), encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert "every copy of session/mid that remains is on origin/release" in out


def test_work_that_is_only_on_origins_copy_is_still_refused(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path)
    (worktree / "late.txt").write_text("late\n", encoding="utf-8")
    _git(worktree, "add", "late.txt")
    _git(worktree, "commit", "-qm", "after the merge")
    _git(worktree, "push", "-q", "origin", HEAD_BRANCH)
    _git(worktree, "checkout", "-q", "--detach")
    _git(repo, "branch", "-q", "-D", HEAD_BRANCH)

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert f"origin's {HEAD_BRANCH} carries commits not on origin/main" in capsys.readouterr().out
    assert DELETE_CALL not in _gh_calls(gh)


def test_a_pr_with_no_copy_left_needs_no_base_to_prove_it_on(doctor, tmp_path, gh, capsys):
    repo, _ = _merged_repo(tmp_path)
    (gh / "pr.json").write_text(_pr_json(head="session/gone", base="session/lost"), encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    out = capsys.readouterr().out
    assert rc == 0, out
    assert "merged content: absent — no copy of session/gone remains" in out


def test_a_reused_branch_name_is_its_newest_merged_pr(doctor, tmp_path, gh, capsys):
    repo, trees = _stack(tmp_path, gh)
    (gh / "merged-session_mid.json").write_text('[{"number": 3}, {"number": 6}]', encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo), with_ancestors=True)

    assert rc == 0
    assert "ancestors: done — #6, #5" in capsys.readouterr().out


def test_the_cli_passes_the_flag_through(tmp_path, gh, monkeypatch):
    repo, trees = _stack(tmp_path, gh)
    _fake_docker(tmp_path, "postgres", "repo_test", home=repo)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("cleanup-merged", "7", "--repo", str(repo), "--with-ancestors")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ancestors: done — #6, #5" in result.stdout
    assert not any(tree.exists() for tree in trees.values())


# ---------------------------------------------------------------------------
# a git hook's GIT_DIR must reach neither these tests nor the doctor (OS#807)
# ---------------------------------------------------------------------------

#: The location variables a git hook can export, each of which overrides ``-C``.
GIT_LOCATION_VARIABLES = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
)


def test_the_scrub_removes_every_git_location_variable(tmp_path, monkeypatch):
    for name in GIT_LOCATION_VARIABLES:
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setenv("KEEP_ME", "1")

    _scrub_git_env(monkeypatch)

    assert [name for name in GIT_LOCATION_VARIABLES if name in os.environ] == []
    assert os.environ["KEEP_ME"] == "1"


def test_a_hooks_git_dir_does_not_reach_the_scratch_repos(tmp_path):
    """Run a cleanup test the way fiscus's pre-push hook runs this file.

    The decoy is a repository of its own, so a test that leaked to it reads the
    decoy's refs (it has no session branch) and fails, and writes nowhere real.
    """
    decoy = tmp_path / "decoy"
    _git(tmp_path, "init", "-q", "-b", "main", str(decoy))
    env = {**os.environ, "GIT_DIR": str(decoy / ".git")}

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            f"{__file__}::test_cleanup_refuses_an_open_pr_and_touches_nothing",
            "-q",
            "-p",
            "no:cacheprovider",
            f"--basetemp={tmp_path / 'child'}",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


def test_gh_never_inherits_a_hooks_git_dir(doctor, tmp_path, gh, monkeypatch):
    """gh finds its repository through git, so an inherited GIT_DIR re-aims it.

    Measured: ``GIT_DIR=<fiscus>/.git gh repo view`` from OverSteward answers
    ``NathanKrupa/Fiscus``. Under a hook, ``cleanup-merged <n>`` would read PR
    ``<n>`` of the hook's repository, and delete a ref there by its slug.
    """
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "hook-repo" / ".git"))

    doctor._gh(["repo", "view"], tmp_path)

    assert _gh_calls(gh) == ["repo view"]
    assert (gh / "git_dir").read_text(encoding="utf-8").strip() == "unset"


def test_cleanup_refuses_under_an_open_child_and_names_it(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path)
    (gh / "children.json").write_text(
        '[{"number": 12, "url": "https://github.com/o/r/pull/12"}]', encoding="utf-8"
    )

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert "#12" in capsys.readouterr().out
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)
    assert f"pr list --repo o/r --base {HEAD_BRANCH} --state open --json number,url" in (
        _gh_calls(gh)
    )


def test_cleanup_could_not_look_when_gh_fails(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path)
    (gh / "fail").write_text("", encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 2
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert "502" in capsys.readouterr().out


def test_cleanup_refuses_a_promote_whose_head_is_the_default_branch(
    doctor, tmp_path, gh, capsys
):
    """GS's promote: head ``staging`` is the default branch, the checkout sits on ``main``."""
    repo, _ = _merged_repo(tmp_path)
    _git(repo, "branch", "staging", "main")
    (gh / "pr.json").write_text(_pr_json(head="staging", base="main"), encoding="utf-8")
    (gh / "default").write_text("staging\n", encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert _has_branch(repo, "staging")
    assert not any(call.startswith("api -X DELETE") for call in _gh_calls(gh))
    assert "trunk" in capsys.readouterr().out


def test_cleanup_refuses_a_back_merge_whose_head_is_checked_out(doctor, tmp_path, gh, capsys):
    """AG's back-merge: head ``main`` is neither base nor default, but the checkout's own."""
    repo, _ = _merged_repo(tmp_path)
    (gh / "pr.json").write_text(_pr_json(head="main", base="staging"), encoding="utf-8")
    (gh / "default").write_text("staging\n", encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert _has_branch(repo, "main")
    assert not any(call.startswith("api -X DELETE") for call in _gh_calls(gh))
    assert "trunk" in capsys.readouterr().out


def test_cleanup_refuses_a_pr_from_a_fork(doctor, tmp_path, gh, capsys):
    """A fork's head shares only a name with any branch in this checkout."""
    repo, worktree = _merged_repo(tmp_path)
    forked = _pr_json().replace('"isCrossRepository": false', '"isCrossRepository": true')
    (gh / "pr.json").write_text(forked, encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert "fork" in capsys.readouterr().out


def test_cleanup_reports_an_orphan_and_never_drops_it(doctor, tmp_path, gh, capsys):
    """The sweep step is the report, never ``--drop`` — the orphan is the operator's call."""
    repo, _ = _merged_repo(tmp_path)
    docker = _bench_docker("repo_test_ghost", home=repo)

    rc = doctor.cleanup_merged(repo, 7, docker)

    out = capsys.readouterr().out
    assert rc == 1
    assert "repo_test_ghost" in out
    assert not any("dropdb" in call for call in docker.calls)
    assert not _has_branch(repo), "an orphan elsewhere must not stop this PR's own cleanup"


def test_cleanup_surfaces_a_drop_docker_did_not_confirm(doctor, tmp_path, gh, capsys):
    """OS#717: a teardown whose drop failed must not end in "clean".

    The worktree is gone, so the branch steps still run; the verdict carries the
    undropped database and the sweep that follows names it as the orphan it now is.
    """
    repo, worktree = _merged_repo(tmp_path)
    events: list[str] = []
    docker = _unconfirmed_drops(_bench_docker("repo_test_demo", home=repo), events)

    rc = doctor.cleanup_merged(repo, 7, docker)

    out, err = _drop_outcome(doctor, capsys, rc)
    assert events == ["drop attempted repo_test_demo"]
    assert not worktree.exists()
    assert "dropped repo_test_demo" not in out
    assert "NOT dropped repo_test_demo (grantspider-test-pg)" in err
    assert not out.splitlines()[-1].endswith(": clean")
    assert out.splitlines()[-1] == f"cleanup-merged #7: {doctor.VERDICTS[3]}"
    assert "orphaned repo_test_demo" in out
    assert not _has_branch(repo)


def test_an_undropped_database_outranks_a_stray_sibling(doctor, tmp_path, gh, capsys):
    """Exit 3 wins over the stray's 1: the module docstring's ranking, pinned."""
    repo, worktree = _merged_repo(tmp_path)
    stray = tmp_path / "repo" / ".claude" / "worktrees" / "gone.baseline"
    _git(repo, "worktree", "add", "-q", "--detach", str(stray), "main")
    docker = _unconfirmed_drops(_bench_docker("repo_test_demo", home=repo), [])

    rc = doctor.cleanup_merged(repo, 7, docker)

    out, _ = _drop_outcome(doctor, capsys, rc)
    assert f"{stray} outlived its worktree" in out
    assert out.splitlines()[-1] == f"cleanup-merged #7: {doctor.VERDICTS[3]}"


def test_an_undropped_database_outranks_a_sweep_that_could_not_look(
    doctor, tmp_path, gh, capsys
):
    """Docker dies between the naming and the drop: the sweep's 2 must not hide the 3."""
    repo, _ = _merged_repo(tmp_path)
    bench = _bench_docker("repo_test_demo", home=repo)
    dead: list[str] = []

    def dies_at_the_drop(args: list[str]) -> str | None:
        if dead or "dropdb" in args:
            dead.append(" ".join(args))
            return None
        return bench(args)

    rc = doctor.cleanup_merged(repo, 7, dies_at_the_drop)

    out, err = _drop_outcome(doctor, capsys, rc)
    assert "sweep: could not look" in out
    assert "NOT dropped repo_test_demo (grantspider-test-pg)" in err
    assert out.splitlines()[-1] == f"cleanup-merged #7: {doctor.VERDICTS[3]}"


def test_cleanup_removes_everything_a_merged_pr_left(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path, siblings=True)

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    out = capsys.readouterr().out
    assert rc == 0, out
    for path in (worktree, Path(f"{worktree}.baseline"), Path(f"{worktree}.review")):
        assert not path.exists(), path
    assert not _has_branch(repo)
    assert DELETE_CALL in _gh_calls(gh)
    assert "clean" in out.splitlines()[-1]


def test_cleanup_of_an_already_clean_pr_is_a_pass(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path)
    (worktree / ".venv").unlink()
    _git(repo, "worktree", "remove", str(worktree))
    _git(repo, "branch", "-D", HEAD_BRANCH)
    _git(repo, "push", "-q", "origin", "--delete", HEAD_BRANCH)

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    out = capsys.readouterr().out
    assert rc == 0, out
    assert f"branch {HEAD_BRANCH}: absent" in out
    assert f"remote {HEAD_BRANCH}: absent" in out
    assert "worktree: absent" in out
    assert not any(call.startswith("api -X DELETE") for call in _gh_calls(gh))


def test_a_dirty_worktree_stops_cleanup_before_the_branch(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path)
    (worktree / "notes.txt").write_text("unsaved\n", encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    out = capsys.readouterr().out
    assert rc == 1
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)
    assert "was not removed" in out
    assert f"branch {HEAD_BRANCH}:" not in out, "the sequence ran on past the refusal"


def test_a_pruned_tracking_ref_is_answered_with_the_trunk_not_minus_D(
    doctor, tmp_path, gh, capsys
):
    """§5's recipe: prove the merge against origin/<trunk>, point -d at it, -d again."""
    repo, _ = _merged_repo(tmp_path)
    _git(repo, "update-ref", "-d", f"refs/remotes/origin/{HEAD_BRANCH}")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    out = capsys.readouterr().out
    assert rc == 0, out
    assert not _has_branch(repo)
    assert f"branch {HEAD_BRANCH}: done — git branch -d against origin/main" in out


def test_a_branch_carrying_unmerged_work_is_never_deleted(doctor, tmp_path, gh, capsys):
    """The recipe's proof must bite: a commit on no trunk keeps the branch."""
    repo, worktree = _merged_repo(tmp_path)
    (worktree / "late.txt").write_text("after the merge\n", encoding="utf-8")
    _git(worktree, "add", "late.txt")
    _git(worktree, "commit", "-qm", "late")
    _git(repo, "update-ref", "-d", f"refs/remotes/origin/{HEAD_BRANCH}")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert _has_branch(repo)
    assert worktree.is_dir(), "the proof must come before the teardown"
    assert DELETE_CALL not in _gh_calls(gh)
    assert "not on origin/main" in capsys.readouterr().out


def _push_from_server(tmp_path: Path, name: str) -> None:
    """Someone else pushes a commit to the head on origin, from another clone."""
    server = tmp_path / "server"
    _git(server, "fetch", "-q", "origin")
    _git(server, "checkout", "-q", "-B", HEAD_BRANCH, f"origin/{HEAD_BRANCH}")
    (server / name).write_text("pushed from elsewhere\n", encoding="utf-8")
    _git(server, "add", name)
    _git(server, "commit", "-qm", name)
    _git(server, "push", "-q", "origin", HEAD_BRANCH)


def test_work_pushed_after_the_merge_is_never_deleted(doctor, tmp_path, gh, capsys):
    """``-d`` passes a branch merged into its own upstream — which holds the late work too."""
    repo, worktree = _merged_repo(tmp_path)
    (worktree / "late.txt").write_text("after the merge\n", encoding="utf-8")
    _git(worktree, "add", "late.txt")
    _git(worktree, "commit", "-qm", "late")
    _git(worktree, "push", "-q", "origin", HEAD_BRANCH)

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)
    assert "not on origin/main" in capsys.readouterr().out


def test_a_remote_ahead_of_the_merge_is_kept(doctor, tmp_path, gh, capsys):
    """Origin's tip was never fetched here; a tip nothing can place is refused."""
    repo, worktree = _merged_repo(tmp_path)
    _push_from_server(tmp_path, "elsewhere.txt")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)
    assert f"origin's {HEAD_BRANCH} carries commits not on origin/main" in (
        capsys.readouterr().out
    )


def test_a_remote_that_moves_during_cleanup_is_not_deleted(doctor, tmp_path, gh, capsys):
    """The DELETE is for the sha step 3 proved, not whatever origin holds later."""
    repo, _ = _merged_repo(tmp_path)
    bench = _bench(repo)
    pushed: list[bool] = []

    def docker(args: list[str]) -> str | None:
        if not pushed:  # the first docker call is the teardown, after the proof
            pushed.append(True)
            _push_from_server(tmp_path, "racing.txt")
        return bench(args)

    rc = doctor.cleanup_merged(repo, 7, docker)

    assert rc == 1
    assert DELETE_CALL not in _gh_calls(gh)
    assert "moved" in capsys.readouterr().out


def test_an_unreachable_origin_could_not_look(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path)
    _git(repo, "remote", "set-url", "origin", str(tmp_path / "missing.git"))

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 2
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)
    assert "ls-remote" in capsys.readouterr().out


def test_a_base_origin_cannot_fetch_could_not_look(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path)
    (gh / "pr.json").write_text(_pr_json(base="gone"), encoding="utf-8")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 2
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert "fetch origin gone" in capsys.readouterr().out


def test_a_sweep_that_cannot_look_exits_2_and_the_pr_is_still_cleaned(
    doctor, tmp_path, gh, capsys
):
    """A sweep that cannot look is the repo's finding, not a reason to keep the PR's.

    The docker here answers the teardown's listing and then falls silent, so the
    PR's own worktree was accounted for before the sweep lost its answer.
    """
    repo, worktree = _merged_repo(tmp_path)

    rc = doctor.cleanup_merged(repo, 7, _silent_after_one_listing(doctor, repo))

    out = capsys.readouterr().out
    assert rc == 2
    assert "sweep: could not look" in out
    assert not worktree.exists()
    assert not _has_branch(repo)


def _silent_after_one_listing(doctor, repo: Path) -> Callable[[list[str]], str | None]:
    """A running bench that stops answering once it has listed its databases once."""
    bench = _bench(repo)
    listed: list[bool] = []

    def docker(args: list[str]) -> str | None:
        if listed:
            return None
        answer = bench(args)
        if args[-1] == doctor.LIST_DATABASES:
            listed.append(True)
        return answer

    return docker


def test_a_docker_that_cannot_list_stops_cleanup_before_the_teardown(
    doctor, tmp_path, gh, capsys
):
    """OS#502 through cleanup-merged: the worktree is the only key to its databases.

    Removing it under a silent docker orphans them, so the sequence stops at the
    teardown, before the branch and the remote ref, the way any refusal does.
    """
    repo, worktree = _merged_repo(tmp_path)

    rc = doctor.cleanup_merged(repo, 7, lambda args: None)

    out = capsys.readouterr().out
    assert rc == 2
    assert "could not look" in out
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)
    assert f"branch {HEAD_BRANCH}:" not in out, "the sequence ran on past the refusal"


def test_an_absent_remote_ref_makes_no_delete_call(doctor, tmp_path, gh, capsys):
    repo, _ = _merged_repo(tmp_path)
    _git(repo, "push", "-q", "origin", "--delete", HEAD_BRANCH)

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    out = capsys.readouterr().out
    assert rc == 0, out
    assert f"remote {HEAD_BRANCH}: absent" in out
    assert not any(call.startswith("api -X DELETE") for call in _gh_calls(gh))


def test_a_ref_merely_ending_in_the_branch_is_not_the_branch(doctor, tmp_path, gh, capsys):
    """``ls-remote`` matches patterns by tail, so presence must be the exact ref."""
    repo, _ = _merged_repo(tmp_path)
    _git(repo, "push", "-q", "origin", f"main:refs/heads/x/refs/heads/{HEAD_BRANCH}")
    _git(repo, "push", "-q", "origin", "--delete", HEAD_BRANCH)

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    out = capsys.readouterr().out
    assert rc == 0, out
    assert f"remote {HEAD_BRANCH}: absent" in out
    assert not any(call.startswith("api -X DELETE") for call in _gh_calls(gh))


def test_a_sibling_on_another_branch_is_refused(doctor, tmp_path, gh, capsys):
    """A ``.baseline`` path is only this PR's when it is detached or on its branch."""
    repo, worktree = _merged_repo(tmp_path)
    _git(repo, "worktree", "add", "-q", "-b", "other", f"{worktree}.baseline", "main")

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert Path(f"{worktree}.baseline").is_dir()
    assert _has_branch(repo)
    assert "other" in capsys.readouterr().out


def test_a_stray_sibling_of_a_removed_worktree_is_reported(doctor, tmp_path, gh, capsys):
    """With no worktree on the branch, a ``.baseline`` left behind is still found."""
    repo, worktree = _merged_repo(tmp_path)
    _git(repo, "worktree", "add", "-q", "--detach", f"{worktree}.baseline", "main")
    (worktree / ".venv").unlink()
    _git(repo, "worktree", "remove", str(worktree))

    rc = doctor.cleanup_merged(repo, 7, _bench(repo))

    assert rc == 1
    assert f"{worktree}.baseline" in capsys.readouterr().out
    assert Path(f"{worktree}.baseline").is_dir()


def test_the_cli_reports_could_not_look_with_exit_2(tmp_path, gh):
    repo, worktree = _merged_repo(tmp_path)
    (gh / "fail").write_text("", encoding="utf-8")

    result = _run("cleanup-merged", "7", "--repo", str(repo))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "502" in result.stdout
    assert worktree.is_dir()


def test_the_cli_cleans_a_merged_pr_end_to_end(tmp_path, gh, monkeypatch):
    repo, worktree = _merged_repo(tmp_path)
    _fake_docker(tmp_path, "postgres", "repo_test", home=repo)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("cleanup-merged", "7", "--repo", str(repo))

    assert result.returncode == 0, result.stdout + result.stderr
    assert not worktree.exists()
    assert not _has_branch(repo)
    assert DELETE_CALL in _gh_calls(gh)


def test_cleanup_of_a_benchless_repo_proceeds_with_no_postgres(doctor, tmp_path, gh, capsys):
    """OS#716: the teardown and the sweep both read "no Postgres" as "owns nothing" here."""
    repo, worktree = _merged_repo(tmp_path)
    _declare(repo, NO_BENCH)

    rc = doctor.cleanup_merged(repo, 7, _no_postgres())

    out = capsys.readouterr().out
    assert rc == 0, out
    assert "declares no bench" in out
    assert any(
        line.startswith("sweep: done") and "declares no bench" in line for line in out.splitlines()
    ), out
    assert not worktree.exists()
    assert not _has_branch(repo)
    assert DELETE_CALL in _gh_calls(gh)


def test_cleanup_of_a_benchless_repo_still_stops_when_ps_is_silent(doctor, tmp_path, gh, capsys):
    repo, worktree = _merged_repo(tmp_path)
    _declare(repo, NO_BENCH)

    rc = doctor.cleanup_merged(repo, 7, lambda args: None)

    out = capsys.readouterr().out
    assert rc == 2
    assert "did not answer `docker ps`" in out
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)
    assert f"branch {HEAD_BRANCH}:" not in out, "the sequence ran on past the refusal"


def test_cleanup_of_an_undeclared_repo_with_no_postgres_still_stops(doctor, tmp_path, gh, capsys):
    """The OS#502 pin through cleanup-merged: no declaration, no Postgres, no teardown."""
    repo, worktree = _merged_repo(tmp_path)

    rc = doctor.cleanup_merged(repo, 7, _no_postgres())

    out = capsys.readouterr().out
    assert rc == 2
    assert "no running Postgres container" in out
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)


def test_the_cli_cleans_a_benchless_merged_pr_with_no_postgres(tmp_path, gh, monkeypatch):
    repo, worktree = _merged_repo(tmp_path)
    _declare(repo, NO_BENCH)
    _logging_docker(tmp_path, "echo redis", "echo REDIS_VERSION=7", "exit 1")
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("cleanup-merged", "7", "--repo", str(repo))

    assert result.returncode == 0, result.stdout + result.stderr
    assert "declares no bench" in result.stdout
    assert not worktree.exists()
    assert not _has_branch(repo)
    assert DELETE_CALL in _gh_calls(gh)


# ---------------------------------------------------------------------------
# two repos' worktrees sharing a slug: only this checkout's bench is read (OS#480)
# ---------------------------------------------------------------------------
#
# A worktree's names are found by suffix, and another repo's worktree of the same
# name derives the same ``_<slug>``. Each repo runs its own bench container, so
# the suffix is evidence only on a container placed in this checkout by its
# compose ``working_dir`` label. Another checkout's container is never exec'd
# into; one nothing places stops the verb when it holds a name this one claims.

SLUG = "promote-2026-11-24"
SLUGGED = "promote_2026_11_24"


class MultiBench:
    """Several Postgres containers, each with its own label, databases and drops.

    ``containers`` maps a name to ``(working_dir label or None, databases)``.
    ``drops`` records ``(container, database)`` for every ``dropdb`` asked for,
    so a test can assert the drop seam was never reached for another repo's name.
    """

    def __init__(self, containers: dict[str, tuple[str | None, frozenset[str]]]) -> None:
        self.containers = containers
        self.calls: list[list[str]] = []
        self.drops: list[tuple[str, str]] = []

    def __call__(self, args: list[str]) -> str | None:
        self.calls.append(args)
        if args[:2] == ["ps", "--format"]:
            return "".join(f"{name}\n" for name in self.containers)
        if args[0] == "inspect" and args[-1] in self.containers:
            label, _ = self.containers[args[-1]]
            if "Config.Env" in args[2]:
                return f"POSTGRES_USER={args[-1]}\n"
            if WORKDIR_LABEL in args[2]:
                return f"{label or ''}\n"
        if args[0] == "exec" and "dropdb" in args:
            self.drops.append((args[1], args[-1]))
            label, databases = self.containers[args[1]]
            self.containers[args[1]] = (label, databases - {args[-1]})
        elif args[0] == "exec" and "psql" in args:
            _, databases = self.containers[args[1]]
            return "".join(f"{name}\n" for name in sorted(databases))
        return ""

    def touched(self, container: str) -> list[list[str]]:
        """Every exec made inside ``container`` — a listing or a drop."""
        return [call for call in self.calls if call[:2] == ["exec", container]]


def _other_repo(tmp_path: Path, name: str) -> tuple[Path, Path]:
    """Repo B: stem ``other_test`` and a second stem, its own worktree named ``name``."""
    return _make_git_repo(tmp_path, name=name, checkout="other")


def _two_benches(repo: Path, other: Path, slug: str, *extra_ours: str) -> MultiBench:
    """A's bench, labelled with a long-gone worktree; B's, labelled with B's checkout.

    The two labels take the two routes :func:`bench_checkout` has: the
    ``.claude/worktrees/`` layout for a path that is gone, git for one that exists.
    """
    return MultiBench(
        {
            "repo-test-pg": (
                f"{repo}/.claude/worktrees/bench-maker",
                frozenset({"postgres", "repo_test", f"repo_test_{slug}", *extra_ours}),
            ),
            "other-test-pg": (
                str(other),
                frozenset(
                    {"postgres", "other_test", f"other_test_{slug}", f"test_research_{slug}"}
                ),
            ),
        }
    )


def test_teardown_never_drops_another_repos_databases_of_the_same_slug(doctor, tmp_path):
    repo, worktree = _make_git_repo(tmp_path, name=SLUG)
    other, other_worktree = _other_repo(tmp_path, SLUG)
    docker = _two_benches(repo, other, SLUGGED)
    removed: list[Path] = []

    rc = doctor.teardown(worktree, [], docker=docker, remove=removed.append)

    assert rc == 0
    assert removed == [worktree]
    assert docker.drops == [("repo-test-pg", f"repo_test_{SLUGGED}")]
    assert not [drop for drop in docker.drops if drop[0] == "other-test-pg"]
    assert docker.touched("other-test-pg") == [], "another repo's bench was exec'd into"
    assert other_worktree.is_dir()


def test_check_never_names_another_repos_database_as_owned(doctor, tmp_path):
    repo, worktree = _make_git_repo(tmp_path, name=SLUG)
    other, _ = _other_repo(tmp_path, SLUG)

    named = _named(doctor.database_hits(worktree, _two_benches(repo, other, SLUGGED)))

    assert named == {f"database repo_test_{SLUGGED}"}


def test_cleanup_merged_never_drops_another_repos_databases_of_the_same_slug(
    doctor, tmp_path, gh, capsys
):
    repo, worktree = _merged_repo(tmp_path)
    other, other_worktree = _other_repo(tmp_path, worktree.name)
    docker = _two_benches(repo, other, "demo")

    rc = doctor.cleanup_merged(repo, 7, docker)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert docker.drops == [("repo-test-pg", "repo_test_demo")]
    assert docker.touched("other-test-pg") == [], "another repo's bench was exec'd into"
    assert not worktree.exists()
    assert other_worktree.is_dir()


def test_sweep_drop_never_drops_another_repos_databases(doctor, tmp_path, capsys):
    """A live worktree of this repo named like one of B's would reveal B's stems.

    Read off every container, ``other_test_demo`` reveals the stem ``other_test``,
    and B's ``other_test_wip`` — a worktree of B's this repo cannot see — then
    reads as this repo's orphan.
    """
    repo, _ = _make_git_repo(tmp_path)
    other, _ = _other_repo(tmp_path, "wip")
    docker = _two_benches(repo, other, "demo", "repo_test_ghost")
    other_dbs = docker.containers["other-test-pg"][1] | {"other_test_wip"}
    docker.containers["other-test-pg"] = (str(other), other_dbs)

    rc = doctor.sweep(repo, docker, drop=True)

    out = capsys.readouterr().out
    assert rc == 0, out
    assert docker.drops == [("repo-test-pg", "repo_test_ghost")]
    assert docker.touched("other-test-pg") == [], "another repo's bench was exec'd into"
    assert f"other-test-pg ({other.resolve()})" in out, "the skipped bench went unreported"


def _with_unplaced(repo: Path, slug: str) -> MultiBench:
    """This repo's own bench, plus one with no label holding a name this repo derives."""
    return MultiBench(
        {
            "repo-test-pg": (
                f"{repo}/.claude/worktrees/bench-maker",
                frozenset({"postgres", "repo_test", f"repo_test_{slug}"}),
            ),
            "loose-pg": (None, frozenset({"postgres", f"test_research_{slug}"})),
        }
    )


def test_teardown_refuses_when_a_container_nothing_places_holds_its_name(doctor, tmp_path):
    repo, worktree = _make_git_repo(tmp_path)
    docker = _with_unplaced(repo, "demo")
    removed: list[Path] = []

    with pytest.raises(doctor.CouldNotLook, match="loose-pg holds test_research_demo"):
        doctor.teardown(worktree, [], docker=docker, remove=removed.append)

    assert removed == []
    assert docker.drops == []


def test_cleanup_merged_exits_2_when_a_container_nothing_places_holds_its_name(
    doctor, tmp_path, gh, capsys
):
    repo, worktree = _merged_repo(tmp_path)
    docker = _with_unplaced(repo, "demo")

    rc = doctor.cleanup_merged(repo, 7, docker)

    out = capsys.readouterr().out
    assert rc == 2, out
    assert "loose-pg holds test_research_demo" in out
    assert docker.drops == []
    assert worktree.is_dir()
    assert _has_branch(repo)
    assert DELETE_CALL not in _gh_calls(gh)


def test_sweep_refuses_when_a_container_nothing_places_holds_its_stem(doctor, tmp_path):
    repo, _ = _make_git_repo(tmp_path)
    docker = _with_unplaced(repo, "demo")
    docker.containers["loose-pg"] = (None, frozenset({"repo_test_ghost"}))

    with pytest.raises(doctor.CouldNotLook, match="loose-pg holds repo_test_ghost"):
        doctor.sweep(repo, docker, drop=True)

    assert docker.drops == []


def test_an_unplaced_container_holding_nothing_of_ours_does_not_stop_teardown(doctor, tmp_path):
    repo, worktree = _make_git_repo(tmp_path)
    docker = _with_unplaced(repo, "demo")
    docker.containers["loose-pg"] = (None, frozenset({"postgres", "scratch"}))

    rc = doctor.teardown(worktree, [], docker=docker, remove=lambda path: None)

    assert rc == 0
    assert docker.drops == [("repo-test-pg", "repo_test_demo")]


def test_the_cli_teardown_exits_2_over_a_container_nothing_places(tmp_path, monkeypatch):
    repo, worktree = _make_git_repo(tmp_path)
    log = tmp_path / "docker-calls"
    script = tmp_path / "docker"
    script.write_text(
        "#!/bin/sh\n"
        f'echo "$*" >> {log}\n'
        'case "$*" in\n'
        '  *"--format {{.Names}}"*) echo repo-test-pg; echo loose-pg ;;\n'
        '  *"{{range .Config.Env}}"*) echo POSTGRES_USER=repo ;;\n'
        f'  *"{WORKDIR_LABEL}"*repo-test-pg) echo {repo} ;;\n'
        f'  *"{WORKDIR_LABEL}"*) echo ;;\n'
        "  *repo-test-pg*pg_database*) echo repo_test; echo repo_test_demo ;;\n"
        "  *pg_database*) echo test_research_demo ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    log.touch()
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    result = _run("teardown", str(worktree), "--repo", str(repo))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "teardown refused" in result.stderr
    assert "loose-pg holds test_research_demo" in result.stderr
    assert "Traceback" not in result.stderr
    assert worktree.is_dir()
    assert "dropdb" not in log.read_text(encoding="utf-8")


def test_only_another_repos_bench_running_is_could_not_look(doctor, tmp_path):
    """This repo's bench is stopped: B's running beside it holds nothing of A's to rule out."""
    repo, worktree = _make_git_repo(tmp_path, name=SLUG)
    other, _ = _other_repo(tmp_path, SLUG)
    docker = _two_benches(repo, other, SLUGGED)
    del docker.containers["repo-test-pg"]
    removed: list[Path] = []

    with pytest.raises(doctor.CouldNotLook, match="no running Postgres container"):
        doctor.teardown(worktree, [], docker=docker, remove=removed.append)

    assert removed == []
    assert docker.touched("other-test-pg") == []


def test_only_an_unplaced_bench_running_is_could_not_look(doctor, tmp_path):
    """This repo's bench is stopped; an unlabelled Postgres beside it holds nothing it claims.

    That Postgres may be this repo's own bench started outside compose, so its
    silence about this worktree is not "owns nothing" — the OS#502 false green.
    """
    repo, worktree = _make_git_repo(tmp_path)
    docker = _with_unplaced(repo, "demo")
    del docker.containers["repo-test-pg"]
    docker.containers["loose-pg"] = (None, frozenset({"postgres", "scratch"}))
    removed: list[Path] = []

    with pytest.raises(doctor.CouldNotLook, match="no running Postgres container"):
        doctor.teardown(worktree, [], docker=docker, remove=removed.append)

    assert removed == []
    assert docker.drops == []


def test_a_benchless_repo_beside_another_repos_bench_drops_nothing(doctor, tmp_path, capsys):
    repo, worktree = _make_git_repo(tmp_path, name=SLUG)
    _declare(repo, NO_BENCH)
    other, _ = _other_repo(tmp_path, SLUG)
    docker = _two_benches(repo, other, SLUGGED)
    del docker.containers["repo-test-pg"]

    rc = doctor.teardown(worktree, [], docker=docker, remove=lambda path: None)

    assert rc == 0
    assert docker.drops == []
    assert docker.touched("other-test-pg") == []
    assert "declares no bench" in capsys.readouterr().out


def test_a_repo_with_two_stems_still_drops_both_on_its_own_bench(doctor, tmp_path):
    """The control: scoping by container must not narrow what a worktree owns there."""
    repo, worktree = _make_git_repo(tmp_path, name=SLUG)
    other, _ = _other_repo(tmp_path, SLUG)
    docker = _two_benches(repo, other, SLUGGED, f"test_research_{SLUGGED}")

    rc = doctor.teardown(worktree, [], docker=docker, remove=lambda path: None)

    assert rc == 0
    assert docker.drops == [
        ("repo-test-pg", f"repo_test_{SLUGGED}"),
        ("repo-test-pg", f"test_research_{SLUGGED}"),
    ]
    assert docker.touched("other-test-pg") == []


def test_a_bench_is_placed_by_git_where_its_label_still_exists(doctor, tmp_path):
    repo, worktree = _make_git_repo(tmp_path)
    docker = MultiBench({"pg": (str(worktree), frozenset())})

    assert doctor.bench_checkout("pg", docker) == repo.resolve()


def test_a_bench_is_placed_by_the_layout_where_its_label_is_gone(doctor, tmp_path):
    docker = MultiBench({"pg": (f"{tmp_path}/r/.claude/worktrees/gone", frozenset())})

    assert doctor.bench_checkout("pg", docker) == (tmp_path / "r").resolve()


@pytest.mark.parametrize(
    "label",
    [None, "<no value>", "/nowhere/outside/the/layout", "/.claude/worktrees/gone", "here"],
)
def test_a_bench_nothing_places_is_nobodys(doctor, tmp_path, label):
    """No label, a template's nil answer, a gone path, or a real dir git does not know.

    A label that *starts* with the layout marker names no checkout before it: read
    as one, the empty prefix would resolve to whatever directory the doctor ran in.
    """
    if label == "here":
        label = str(tmp_path)
    docker = MultiBench({"pg": (label, frozenset())})

    assert doctor.bench_checkout("pg", docker) is None


def test_a_bench_docker_will_not_describe_is_could_not_look(doctor):
    def docker(args: list[str]) -> str | None:
        return None if WORKDIR_LABEL in " ".join(args) else ""

    with pytest.raises(doctor.CouldNotLook, match="for its labels"):
        doctor.bench_checkout("pg", docker)
