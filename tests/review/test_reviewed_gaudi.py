# ABOUTME: Tests for reviewed_gaudi — the reviewed checkout's own gaudi answers, or nobody's does.
# ABOUTME: Every gaudi here is a stand-in that names itself, so a wrong one shows in the report.

from __future__ import annotations

import json
import sys

import pytest

from oversteward.review_collector import ShellCollector
from oversteward.review_input import GAUDI_SECTION, assemble
from oversteward.reviewed_gaudi import ReviewedGaudi, reviewed_gaudi

OURS = "0.3.0"
THEIRS = "9.9.9"


def _script(path, version, marker):
    """A gaudi that answers `--version`, and puts ``marker`` in every report."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '#!/bin/sh\nif [ "$1" = "--version" ]; then\n'
        f'  echo "gaudi, version {version}"; exit 0\nfi\n'
        f'echo \'{{"marker": "{marker}", "skipped": [], "examined": true}}\'\n',
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def _source_tree(root, version=THEIRS, marker="the-tree"):
    """A checkout of gaudi itself: `src/gaudi/cli.py`, run as `python -m gaudi.cli`.

    Its `--version` line is the real one's: another program name, and the version
    of whatever gaudi-linter is installed beside it.
    """
    package = root / "src" / "gaudi"
    package.mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "gaudi-linter"\nversion = "{version}"\n', encoding="utf-8"
    )
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "cli.py").write_text(
        "import json, sys\n"
        "if sys.argv[1:] == ['--version']:\n"
        "    print('python -m gaudi.cli, version 0.1.0')\n"
        "else:\n"
        f"    print(json.dumps({{'marker': '{marker}', 'skipped': [], 'examined': True}}))\n",
        encoding="utf-8",
    )
    return package


@pytest.fixture
def root(tmp_path):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "a.py").write_text("x = 1\n", encoding="utf-8")
    return checkout


@pytest.fixture
def ours(tmp_path):
    """The assembler's own venv: a python with a gaudi beside it, at a version of its own."""
    binary = _script(tmp_path / "ours" / "bin" / "gaudi", OURS, "ours")
    (binary.parent / "python").symlink_to(sys._base_executable)
    return binary


def _collector(root, ours):
    return ShellCollector(root, python=str(ours.parent / "python"))


def _marker(root, ours):
    report = _collector(root, ours).gaudi_json(["a.py"])
    return None if report is None else json.loads(report)["a.py"]["marker"]


def _used(root, ours):
    return _collector(root, ours).gaudi_used()


class TestACheckoutOfGaudiIsReadByItsOwnTree:
    def test_the_tree_answers_and_not_the_binary_in_its_venv(self, root, ours):
        """In a worktree that binary imports the primary checkout's `src/`."""
        _source_tree(root)
        _script(root / ".venv" / "bin" / "gaudi", "0.4.1", "the-primary")
        assert _marker(root, ours) == "the-tree"

    def test_the_section_names_the_trees_version_and_file(self, root, ours):
        package = _source_tree(root)
        used = _used(root, ours)
        assert f"gaudi {THEIRS} at `{package / '__init__.py'}`" in used
        assert "the reviewed checkout's own source tree" in used
        assert "0.1.0" not in used
        assert "is the installed package's, not this tree's" in used

    def test_it_is_run_by_the_checkouts_own_python_where_there_is_one(self, root, ours):
        _source_tree(root)
        python = root / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.symlink_to(sys._base_executable)
        assert reviewed_gaudi(root, str(ours.parent / "python")).argv[0] == str(python)

    def test_a_tree_that_states_no_version_is_not_believed(self, root, ours):
        _source_tree(root)
        (root / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
        assert _marker(root, ours) is None

    def test_a_tree_that_cannot_run_is_not_replaced(self, root, ours):
        package = _source_tree(root)
        (package / "cli.py").write_text("def broken(:\n", encoding="utf-8")
        assert _marker(root, ours) is None
        assert "could not run" in _used(root, ours)

    def test_a_tree_that_cannot_be_imported_is_not_replaced(self, root, ours):
        package = _source_tree(root)
        (package / "__init__.py").write_text("raise ImportError('no')\n", encoding="utf-8")
        assert _marker(root, ours) is None
        assert "No other gaudi was used" in _used(root, ours)

    def test_a_rule_pack_the_tree_adds_but_no_install_knows_is_refused(self, root, ours):
        """gaudi loads the installed package's packs, and never mentions the new one."""
        _source_tree(root)
        with (root / "pyproject.toml").open("a", encoding="utf-8") as pyproject:
            pyproject.write('[project.entry-points."gaudi.packs"]\nnovel = "gaudi.novel:Pack"\n')
        assert _marker(root, ours) is None
        assert "novel=gaudi.novel:Pack" in _used(root, ours)

    def test_a_tree_whose_installed_packs_cannot_be_listed_is_refused(self, root, ours):
        _source_tree(root)
        python = root / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_text(
            '#!/bin/sh\ncase "$2" in *entry_points*) exit 1;; esac\n'
            f'exec {sys._base_executable} "$@"\n',
            encoding="utf-8",
        )
        python.chmod(0o755)
        assert _marker(root, ours) is None
        assert "rule packs could not be listed" in _used(root, ours)

    def test_a_tree_whose_declared_packs_are_the_installed_ones_answers(self, root, ours):
        _source_tree(root)
        with (root / "pyproject.toml").open("a", encoding="utf-8") as pyproject:
            pyproject.write('[project.entry-points."gaudi.packs"]\nknown = "gaudi.known:Pack"\n')
        info = root / "src" / "gaudi_linter-0.1.0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text("Name: gaudi-linter\nVersion: 0.1.0\n", encoding="utf-8")
        (info / "entry_points.txt").write_text(
            "[gaudi.packs]\nknown = gaudi.known:Pack\n", encoding="utf-8"
        )
        assert _marker(root, ours) == "the-tree"

    def test_a_gaudi_imported_from_elsewhere_is_refused(self, root, tmp_path, ours):
        """A python whose own path puts another gaudi first."""
        _source_tree(root)
        stranger = _source_tree(tmp_path / "stranger", marker="stranger")
        python = root / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_text(
            f'#!/bin/sh\nPYTHONPATH={stranger.parent} exec {sys._base_executable} "$@"\n',
            encoding="utf-8",
        )
        python.chmod(0o755)
        assert _marker(root, ours) is None
        assert str(stranger / "__init__.py") in _used(root, ours)


class TestACheckoutThatPinsGaudi:
    def test_the_gaudi_in_its_venv_answers_and_is_named(self, root, ours):
        theirs = _script(root / ".venv" / "bin" / "gaudi", THEIRS, "theirs")
        assert _marker(root, ours) == "theirs"
        used = _used(root, ours)
        assert f"gaudi {THEIRS} at `{theirs}`: the reviewed checkout's own." in used
        assert f"The assembler's own gaudi is {OURS}, and was not used." in used

    def test_a_matching_version_is_not_reported_as_a_difference(self, root, ours):
        _script(root / ".venv" / "bin" / "gaudi", OURS, "theirs")
        assert "was not used" not in _used(root, ours)

    def test_an_assembler_with_no_gaudi_of_its_own_is_not_compared(self, root, tmp_path):
        _script(root / ".venv" / "bin" / "gaudi", THEIRS, "theirs")
        assert "The assembler's own gaudi" not in _used(root, tmp_path / "nowhere" / "gaudi")

    def test_an_assembler_whose_gaudi_cannot_run_is_not_compared(self, root, ours):
        _script(root / ".venv" / "bin" / "gaudi", THEIRS, "theirs")
        ours.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
        assert "The assembler's own gaudi" not in _used(root, ours)

    def test_one_that_cannot_run_is_not_replaced(self, root, ours):
        broken = _script(root / ".venv" / "bin" / "gaudi", THEIRS, "theirs")
        broken.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
        assert _marker(root, ours) is None
        assert f"could not run: the reviewed checkout's own, `{broken}`" in _used(root, ours)

    def test_one_that_does_not_say_its_version_is_not_believed(self, root, ours):
        silent = _script(root / ".venv" / "bin" / "gaudi", THEIRS, "theirs")
        silent.write_text('#!/bin/sh\necho \'{"skipped": []}\'\n', encoding="utf-8")
        assert _marker(root, ours) is None

    def test_a_missing_one_is_not_replaced_by_ours(self, root, ours):
        (root / "pyproject.toml").write_text(
            '[project.optional-dependencies]\ndev = ["gaudi-linter>=0.4.1"]\n', encoding="utf-8"
        )
        assert _marker(root, ours) is None
        assert "its `.venv` has no gaudi. No other gaudi was used." in _used(root, ours)

    def test_a_pyproject_that_cannot_be_read_counts_as_naming_gaudi(self, root, ours):
        (root / "pyproject.toml").write_bytes(b"\xff\xfe")
        assert _marker(root, ours) is None


class TestACheckoutThatUsesNoGaudi:
    def test_ours_answers_and_the_section_says_whose_it_is(self, root, ours):
        (root / "pyproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")
        assert _marker(root, ours) == "ours"
        assert f"gaudi {OURS} at `{ours}`: the assembler's own" in _used(root, ours)

    def test_with_none_anywhere_the_reason_says_so(self, root, tmp_path):
        ours = tmp_path / "nowhere" / "gaudi"
        assert _marker(root, ours) is None
        assert "the assembler has none either" in _used(root, ours)


def test_the_callers_pythonpath_does_not_reach_the_gaudi_that_runs(root, ours, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/another/gaudi/src")
    shows = root / ".venv" / "bin" / "gaudi"
    _script(shows, THEIRS, "theirs")
    shows.write_text(
        '#!/bin/sh\n[ "$1" = "--version" ] && { echo "gaudi, version 1"; exit 0; }\n'
        'echo "{\\"marker\\": \\"path=$PYTHONPATH\\"}"\n',
        encoding="utf-8",
    )
    assert _marker(root, ours) == "path="


def test_the_report_asked_for_is_the_warn_tier_in_json(root, ours):
    """At `--severity error` a file of warnings comes back empty, and reads as clean."""
    echoes = _script(root / ".venv" / "bin" / "gaudi", THEIRS, "theirs")
    echoes.write_text(
        '#!/bin/sh\n[ "$1" = "--version" ] && { echo "gaudi, version 1"; exit 0; }\n'
        'echo "{\\"marker\\": \\"$*\\"}"\n',
        encoding="utf-8",
    )
    assert _marker(root, ours) == "check --severity warn --format json --no-exit-code a.py"


class _Answers:
    """Every probe but gaudi's, answered; the gaudi probes are the real collector's."""

    def __init__(self, root, ours):
        self._real = _collector(root, ours)
        self.gaudi_json = self._real.gaudi_json
        self.gaudi_used = self._real.gaudi_used

    def diff(self, base):
        return "diff --git a/a.py b/a.py\n"

    def changed_files(self, base):
        return ["a.py"]

    def deleted_files(self, base):
        return []

    def claude_md(self):
        return "# doctrine\n"

    def repo_visibility(self, repo):
        return "public"


def _section(root, ours):
    result = assemble(_Answers(root, ours), repo="o/r", base="master", no_issue=True)
    return next(s for s in result.sections if s.name == GAUDI_SECTION)


def test_the_section_opens_with_the_gaudi_that_answered(root, ours):
    _source_tree(root)
    section = _section(root, ours)
    assert section.measured
    assert section.body.startswith(f"gaudi {THEIRS} at `")
    assert '"marker": "the-tree"' in section.body


def test_an_unrunnable_gaudi_leaves_the_section_unmeasured_with_the_reason(root, ours):
    package = _source_tree(root)
    (package / "cli.py").write_text("def broken(:\n", encoding="utf-8")
    section = _section(root, ours)
    assert not section.measured
    assert "gaudi gave no report" in section.reason and "could not run" in section.reason
    assert "ours" not in section.rendered_body


def test_a_gaudi_that_starts_and_then_fails_leaves_the_section_unmeasured(root, ours):
    failing = root / ".venv" / "bin" / "gaudi"
    _script(failing, THEIRS, "theirs")
    failing.write_text(
        '#!/bin/sh\n[ "$1" = "--version" ] && { echo "gaudi, version 1"; exit 0; }\nexit 3\n',
        encoding="utf-8",
    )
    section = _section(root, ours)
    assert not section.measured
    assert "gaudi gave no report" in section.reason and str(failing) in section.reason


def test_a_command_that_does_not_exist_answers_nothing(root):
    gone = ReviewedGaudi(root, (str(root / "gone"),), "gone", "nobody's")
    assert gone.version is None and gone.report(["a.py"]) is None
