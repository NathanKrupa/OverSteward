# ABOUTME: The tool registry is never written without a console script's subcommands it could not read (OS#455, OS#865).
# ABOUTME: Runs the canonical generator in a repo of its own, through a stand-in venv holding fake console scripts.

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.git_fixtures import _init_repo

REPO_ROOT = Path(__file__).resolve().parents[1]
CANONICAL = REPO_ROOT / "shared" / "scripts" / "tools" / "generate_tool_registry.py"
DEPLOYED = "scripts/tools/generate_tool_registry.py"
PYPROJECT = '[project]\nname = "p"\nversion = "0"\n[project.scripts]\ntoolbox = "toolbox.cli:main"\n'
COMMITTED = "# the registry as committed\n"

CLICK = "Usage: toolbox [OPTIONS] COMMAND [ARGS]...\n\nCommands:\n  {0}  Does it.\n"
ARGPARSE = "usage: toolbox [-h] {alpha,beta} ...\n\npositional arguments:\n  {alpha,beta}\n    alpha  Do alpha.\n"
BOTH = ["toolbox alpha / Do alpha.", "toolbox beta / Do beta."]
NO_COMMANDS = "Usage: toolbox [OPTIONS]\n\nOptions:\n  --help  Show this message.\n"


def _script(directory: Path, help_text: str, *, then: str = "exit 0", mode: int = 0o755) -> None:
    """A fake ``toolbox`` in ``directory`` that prints ``help_text``."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "toolbox"
    path.write_text(f"#!/bin/sh\ncat <<'EOF'\n{help_text}EOF\n{then}\n", encoding="utf-8")
    path.chmod(mode)


class Project:
    """A repo that declares one console script, and the interpreter its generator runs under."""

    def __init__(self, tmp_path: Path) -> None:
        files = {
            DEPLOYED: CANONICAL.read_text(encoding="utf-8"),
            "pyproject.toml": PYPROJECT,
            "data/tool_registry.md": COMMITTED,
        }
        self.root = _init_repo(tmp_path / "project", files)
        self.registry = self.root / "data" / "tool_registry.md"
        self.venv_bin = tmp_path / "venv" / "bin"
        self.venv_bin.mkdir(parents=True)
        self.python = self.venv_bin / "python"
        self.python.symlink_to(Path(sys.executable).resolve())
        self.on_path = tmp_path / "elsewhere"

    def generate(self) -> subprocess.CompletedProcess[str]:
        """The generator run as ``.venv/bin/python …``, without that ``bin`` on PATH."""
        path = os.pathsep.join([str(self.on_path), "/usr/bin", "/bin"])
        return subprocess.run(
            [str(self.python), str(self.root / DEPLOYED)],
            capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "PATH": path},
        )


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


def _written(project: Project) -> str:
    done = project.generate()
    assert done.returncode == 0, done.stderr
    return project.registry.read_text(encoding="utf-8")


def _refused(project: Project, reason: str) -> None:
    done = project.generate()
    assert done.returncode == 2, (done.returncode, done.stderr)
    assert "console script 'toolbox'" in done.stderr and reason in done.stderr
    assert "NOT written" in done.stderr
    assert "Traceback" not in done.stderr
    assert "Wrote" not in done.stdout
    assert project.registry.read_text(encoding="utf-8") == COMMITTED


def test_a_script_beside_the_interpreter_is_found_without_path(project: Project) -> None:
    _script(project.venv_bin, CLICK.format("crawl"))
    assert "crawl" in _written(project)


def test_the_script_beside_the_interpreter_wins_over_path(project: Project) -> None:
    _script(project.venv_bin, CLICK.format("crawl"))
    _script(project.on_path, CLICK.format("stranger"))
    body = _written(project)
    assert "crawl" in body
    assert "stranger" not in body


def test_a_script_only_on_path_is_still_found(project: Project) -> None:
    _script(project.on_path, CLICK.format("crawl"))
    assert "crawl" in _written(project)


def test_argparse_subcommands_are_still_read(project: Project) -> None:
    _script(project.venv_bin, ARGPARSE)
    assert "alpha" in _written(project)


def test_a_script_that_is_no_group_is_a_measured_answer(project: Project) -> None:
    _script(project.venv_bin, NO_COMMANDS)
    body = _written(project)
    assert "toolbox" in body
    assert "Console Script Subcommands" not in body


def test_a_script_that_is_not_installed_is_refused(project: Project) -> None:
    _refused(project, "not found in")


def test_a_help_that_fails_is_refused(project: Project) -> None:
    _script(project.venv_bin, CLICK.format("crawl"), then="echo 'no module named x' >&2; exit 1")
    _refused(project, "--help exited 1: no module named x")


def test_a_script_that_cannot_be_run_is_refused(project: Project) -> None:
    (project.venv_bin / "toolbox").write_text("#!/no/such/interpreter\n", encoding="utf-8")
    (project.venv_bin / "toolbox").chmod(0o755)
    _refused(project, "could not run")


def test_a_click_group_whose_commands_do_not_parse_is_refused(project: Project) -> None:
    _script(project.venv_bin, "Usage: toolbox [OPTIONS] COMMAND [ARGS]...\n\nSub-commands:\n  crawl\n")
    _refused(project, "listed no parseable commands")


def test_a_help_that_never_answers_is_refused(project: Project) -> None:
    """The generator's own limit is shortened in the copy, so the test need not wait it out."""
    generator = project.root / DEPLOYED
    text = generator.read_text(encoding="utf-8")
    [limit] = [line for line in text.splitlines() if line.startswith("_HELP_TIMEOUT_SECONDS =")]
    generator.write_text(text.replace(limit, "_HELP_TIMEOUT_SECONDS = 0.5"), encoding="utf-8")
    _script(project.venv_bin, CLICK.format("crawl"), then="exec sleep 20")
    _refused(project, "--help timed out after 0.5s")


def _rows(body: str) -> list[str]:
    """The rows of toolbox's own subcommand table, cells stripped."""
    section = body.split("### `toolbox`\n", 1)[1].split("\n---\n", 1)[0]
    cells = [[c.strip(" `") for c in line.strip("|").split("|")] for line in section.splitlines() if line.startswith("|")]
    return [" / ".join(row) for row in cells[2:]]


def _argparse_help(build: Callable[[argparse._SubParsersAction], None], **group: str) -> str:
    """What argparse itself prints for a script with this subparser group, and an example below it."""
    parser = argparse.ArgumentParser(
        prog="toolbox", epilog="example:\n    toolbox  alpha", formatter_class=argparse.RawDescriptionHelpFormatter
    )
    build(parser.add_subparsers(**group))
    return parser.format_help()


def _alpha_beta(subparsers: argparse._SubParsersAction) -> None:
    subparsers.add_parser("alpha", help="Do alpha.")
    subparsers.add_parser("beta", help="Do beta.")


def _no_help(subparsers: argparse._SubParsersAction) -> None:
    subparsers.add_parser("alpha")
    subparsers.add_parser("beta")


def _some_help(subparsers: argparse._SubParsersAction) -> None:
    subparsers.add_parser("alpha", help="Do alpha.")
    subparsers.add_parser("beta")


def _long_name(subparsers: argparse._SubParsersAction) -> None:
    subparsers.add_parser("a-name-too-long-for-its-column", help="Wrapped.")


def _alias(subparsers: argparse._SubParsersAction) -> None:
    subparsers.add_parser("alpha", aliases=["al", "a"], help="Do alpha.")
    subparsers.add_parser("beta", help="Do beta.")


@pytest.mark.parametrize(
    ("build", "group", "rows"),
    [
        pytest.param(_no_help, {}, ["toolbox alpha / —", "toolbox beta / —"], id="no-command-has-help"),
        pytest.param(_some_help, {}, ["toolbox alpha / Do alpha.", "toolbox beta / —"], id="one-command-has-help"),
        pytest.param(_alpha_beta, {"help": "what to do"}, BOTH, id="group-help"),
        pytest.param(_alpha_beta, {"metavar": "COMMAND"}, BOTH, id="metavar"),
        pytest.param(
            _long_name, {"metavar": "COMMAND"}, ["toolbox a-name-too-long-for-its-column / —"], id="help-on-the-next-line"
        ),
        pytest.param(_alias, {}, BOTH, id="aliases"),
    ],
)
def test_every_argparse_subcommand_is_listed(
    project: Project, build: Callable[[argparse._SubParsersAction], None], group: dict[str, str], rows: list[str]
) -> None:
    _script(project.venv_bin, _argparse_help(build, **group))
    assert _rows(_written(project)) == rows


def test_a_choice_of_values_is_no_group(project: Project) -> None:
    parser = argparse.ArgumentParser(prog="toolbox")
    parser.add_argument("colour", choices=["red", "blue"])
    _script(project.venv_bin, parser.format_help())
    assert "Console Script Subcommands" not in _written(project)


def test_a_group_under_a_usage_of_its_own_is_still_read(project: Project) -> None:
    _script(project.venv_bin, ARGPARSE.replace("{alpha,beta} ...", "<command>", 1))
    assert _rows(_written(project)) == ["toolbox alpha / Do alpha."]


def test_argparse_arguments_that_are_no_group_are_not_listed(project: Project) -> None:
    parser = argparse.ArgumentParser(prog="toolbox")
    parser.add_argument("--format", choices=["json", "text"])
    parser.add_argument("colour", choices=["red", "blue"])
    parser.add_argument("command")
    parser.add_argument("rest", nargs=argparse.REMAINDER, help="passed on")
    _script(project.venv_bin, parser.format_help())
    assert "Console Script Subcommands" not in _written(project)


@pytest.mark.parametrize(
    "usage",
    [
        pytest.param(f"Usage: {'t' * 60} [OPTIONS] COMMAND\n       [ARGS]...\n", id="wrapped"),
        pytest.param(" Usage: toolbox [OPTIONS] COMMAND [ARGS]...\n", id="indented"),
        pytest.param("Usage: toolbox [OPTIONS] COMMAND1 [ARGS]... [COMMAND2 [ARGS]...]...\n", id="chained"),
    ],
)
def test_a_click_group_is_known_however_its_usage_is_laid_out(project: Project, usage: str) -> None:
    _script(project.venv_bin, usage + "\n+- Commands -+\n| crawl      |\n")
    _refused(project, "listed no parseable commands")
