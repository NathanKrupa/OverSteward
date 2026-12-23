# ABOUTME: INNER connectors, one class per external system: git, gh, ruff, make, uv, the worktree doctor, the lock.
# ABOUTME: No decisions here; each maps a command's exit status onto a CommandResult the service reads.

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType, TracebackType

#: Every command is argv, never a shell string — a repo path with a space in it
#: must not become two arguments, and nothing sow runs is ever concatenated.
_CAPTURE = {"capture_output": True, "text": True}


class SowError(RuntimeError):
    """A step sow attempted could not be completed. Always names what failed."""


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    out: str
    err: str

    @property
    def text(self) -> str:
        return (self.out + self.err).strip()


def _run(argv: list[str], cwd: Path) -> CommandResult:
    proc = subprocess.run(argv, cwd=str(cwd), check=False, **_CAPTURE)
    return CommandResult(proc.returncode == 0, proc.stdout, proc.stderr)


class GitCommand:
    """Runs git in a named directory."""

    def run(self, cwd: Path, *args: str) -> CommandResult:
        return _run(["git", *args], cwd)


class GhCommand:
    """Talks to GitHub through the `gh` CLI, which owns the credential."""

    def open_sync_branches(self, cwd: Path, prefix: str) -> tuple[str, ...] | None:
        """Open sync branches on this repo, or None when the list could not be read.

        None is not an empty list: a gh that cannot answer must never read as
        "no prior sync PR", or sow stacks a second one on top.
        """
        result = _run(
            ["gh", "pr", "list", "--state", "open", "--limit", "100", "--json", "headRefName"], cwd
        )
        if not result.ok:
            return None
        try:
            listed = json.loads(result.out)
        except json.JSONDecodeError:
            return None
        return tuple(
            str(pr.get("headRefName", ""))
            for pr in listed
            if str(pr.get("headRefName", "")).startswith(prefix)
        )

    def create_pr(self, cwd: Path, base: str, head: str, title: str, body_path: Path) -> str:
        result = _run(
            [
                "gh", "pr", "create",
                "--base", base,
                "--head", head,
                "--title", title,
                "--body-file", str(body_path),
            ],
            cwd,
        )
        if not result.ok:
            raise SowError(f"gh pr create failed: {result.text}")
        url = next((line for line in reversed(result.out.splitlines()) if line.strip()), "")
        if not url.startswith("http"):
            raise SowError(f"gh pr create printed no pull request URL: {result.text}")
        return url.strip()


class RuffCommand:
    """The TARGET repo's own ruff, so its pyproject decides — never OverSteward's."""

    def _binary(self, repo_root: Path) -> Path:
        return repo_root / ".venv" / "bin" / "ruff"

    def available(self, repo_root: Path) -> bool:
        return self._binary(repo_root).is_file()

    def objections(
        self, repo_root: Path, worktree: Path, relpaths: tuple[str, ...]
    ) -> tuple[str, ...]:
        """Whatever the target's formatter and linter say about the copied bytes.

        `--force-exclude` is what makes the answer meaningful: without it the
        repo's `extend-exclude` is ignored for explicitly-named paths, so an
        excluded family member would be judged anyway and every repo would look
        like it needed a fix it already has.
        """
        ruff = str(self._binary(repo_root))
        findings: list[str] = []
        for argv in (
            [ruff, "format", "--check", "--force-exclude", *relpaths],
            [ruff, "check", "--force-exclude", *relpaths],
        ):
            result = _run(argv, worktree)
            if not result.ok:
                findings.extend(line for line in result.text.splitlines() if line.strip())
        return tuple(findings)


class MakeCommand:
    """The target repo's `make verify`, written to a log file rather than a pipe.

    Never `| tail` — a pipeline reports the filter's exit status, so a failing
    verify would read as a pass (pr-workflow.md § False greens).
    """

    def verify(self, worktree: Path, log_path: Path) -> CommandResult:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(["make", "verify"], cwd=str(worktree), check=False, **_CAPTURE)
        log_path.write_text(proc.stdout + proc.stderr, encoding="utf-8")
        return CommandResult(proc.returncode == 0, proc.stdout, proc.stderr)

    def has_verify_rule(self, worktree: Path) -> bool:
        """False only when make itself says the tree has no `verify` rule.

        Any other answer, a broken Makefile or a missing prerequisite among
        them, reads as "has one", so the real `make verify` runs and its
        failure aborts the context.
        """
        result = _run(["make", "-n", "verify"], worktree)
        return result.ok or not names_no_verify_rule(result.text)


class VenvBuilder:
    """Builds a worktree's own `.venv` with uv: the dispatch playbook's step 6a, `--locked`.

    `UV_PROJECT_ENVIRONMENT` names the worktree's venv outright, replacing any
    inherited value, and `VIRTUAL_ENV`, which names sow's own interpreter, is
    dropped. Every command runs with the worktree as its working directory.
    """

    def __init__(self, uv: str = "uv") -> None:
        self._uv = uv

    def commands(
        self, worktree: Path, sync_args: tuple[str, ...], carried: tuple[tuple[str, ...], ...]
    ) -> list[list[str]]:
        venv = worktree / ".venv"
        python = str(venv / "bin" / "python")
        return [
            [self._uv, "venv", str(venv)],
            [self._uv, "sync", "--locked", *sync_args],
            *([self._uv, "pip", "install", "--python", python, *args] for args in carried),
        ]

    def environment(self, worktree: Path) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
        env["UV_PROJECT_ENVIRONMENT"] = str(worktree / ".venv")
        return env

    def build(
        self,
        worktree: Path,
        sync_args: tuple[str, ...],
        carried: tuple[tuple[str, ...], ...],
        log_path: Path,
    ) -> CommandResult:
        """Run each command in the worktree, stopping at the first failure; output to a log."""
        log_path.parent.mkdir(parents=True, exist_ok=True)
        env = self.environment(worktree)
        transcript: list[str] = []
        result = CommandResult(True, "", "")
        for argv in self.commands(worktree, sync_args, carried):
            try:
                proc = subprocess.run(argv, cwd=str(worktree), env=env, check=False, **_CAPTURE)
                result = CommandResult(proc.returncode == 0, proc.stdout, proc.stderr)
            except OSError as exc:
                result = CommandResult(False, "", f"could not start {argv[0]}: {exc}")
            transcript.append(f"$ {' '.join(argv)}\n{result.out}{result.err}")
            if not result.ok:
                break
        log_path.write_text("\n".join(transcript), encoding="utf-8")
        return result


#: The top-level make's own message for a goal with no rule. "needed by" marks a
#: missing prerequisite, a broken verify rule rather than an absent one, and a
#: `make[N]:` line is a sub-make's answer about its own directory, so neither
#: matches.
_NO_VERIFY_RULE = re.compile(
    r"^\S*make: \*\*\* No rule to make target [`']verify'\.\s+Stop\.", re.MULTILINE
)


def names_no_verify_rule(text: str) -> bool:
    """Whether make's output says there is no rule for the `verify` goal."""
    return _NO_VERIFY_RULE.search(text) is not None


class BenchDoctor:
    """OverSteward's own ``worktree_doctor.py``, asked to tear down one worktree.

    Its teardown names the worktree's databases before the removal and drops them
    after it; once the directory is gone nothing can name them (OS#812).
    ``docker`` replaces the module's own docker reader, so a test reaches none.
    """

    def __init__(self, script: Path, docker: Callable[[list[str]], str | None] | None = None):
        self._script = Path(script)
        self._docker = docker

    def _module(self) -> ModuleType:
        spec = importlib.util.spec_from_file_location("sow_worktree_doctor", self._script)
        if spec is None or spec.loader is None:
            raise SowError(f"{self._script} cannot be loaded")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module  # its dataclasses look their own module up here
        spec.loader.exec_module(module)
        return module

    def tear_down(self, worktree: Path, remove: Callable[[Path], None]) -> CommandResult:
        """Not ok unless every database the worktree owns is confirmed dropped.

        ``remove`` is called only once the databases have been named, so a doctor
        that refuses or cannot look leaves the worktree standing for the caller.
        Not looking is worded apart from a drop that failed: a repo with no bench
        that does not declare so answers the first on every run.
        """
        said = io.StringIO()
        ending = ""
        try:
            doctor = self._module()
            slug = doctor.require_worktree_db().sanitize(worktree.name)
            ending = f"; a database of this run would end with _{slug}"
            docker = self._docker or doctor.docker_output
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                code = doctor.teardown(worktree, [], docker=docker, remove=remove)
        except Exception as failure:  # the doctor's CouldNotLook is known only once it is loaded
            return CommandResult(False, "", f"test databases not looked for: {failure}{ending}")
        if code == 0:
            return CommandResult(True, said.getvalue(), "")
        failed = "the doctor refused, so no test database was dropped"
        if code == doctor.DROP_UNCONFIRMED:
            failed = "a test database was not dropped"
        return CommandResult(False, "", f"{failed}: {said.getvalue().strip()}{ending}")


class SowLock:
    """One sow run at a time, per machine. Atomic O_EXCL create; released on exit."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._fd: int | None = None

    @property
    def acquired(self) -> bool:
        return self._fd is not None

    def acquire(self) -> bool:
        if self._fd is not None:
            return True
        try:
            self._fd = os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            return False
        os.write(self._fd, f"{os.getpid()}\n".encode())
        return True

    def release(self) -> None:
        if self._fd is None:
            return
        os.close(self._fd)
        self._fd = None
        self._path.unlink(missing_ok=True)

    def __enter__(self) -> SowLock:
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()
