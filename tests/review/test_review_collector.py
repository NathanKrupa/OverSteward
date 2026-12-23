# ABOUTME: Tests for review_collector — the probes that answer None rather than "" when blind.
# ABOUTME: Also pins gaudi resolution to the interpreter's sibling, never a stranger on PATH.

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from oversteward.gaudi_binary import gaudi_binary
from oversteward.review_collector import ShellCollector
from oversteward.review_input import GAUDI_SECTION, assemble
from oversteward.reviewed_gaudi import ReviewedGaudi, assemblers_gaudi

COPY = "print('copy')\n"

#: Python 3.14's parenthesis-free multi-except (PEP 758) — the AG PR #2335 shape.
PEP758_SOURCE = (
    "def to_cents(value):\n"
    "    try:\n"
    "        return int(value)\n"
    "    except ValueError, TypeError:\n"
    "        return 0\n"
)


@pytest.fixture
def repo(tmp_path):
    """A throwaway git repo with one commit on master and one on a branch."""
    root = tmp_path / "repo"
    root.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    git("init", "-q", "-b", "master")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "T")
    (root / "CLAUDE.md").write_text("# doctrine\n", encoding="utf-8")
    (root / "keep.py").write_text("x = 1\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "base")
    git("checkout", "-qb", "feature")
    (root / "tests").mkdir()
    (root / "tests" / "test_new.py").write_text("def test_new():\n    assert True\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "work")
    # master moves on after the branch point. Without a merge-base diff the
    # reviewer would be handed this commit as if the author had written it —
    # the divergence is the whole reason the probe resolves a merge base.
    git("checkout", "-q", "master")
    (root / "moved_on.py").write_text("y = 2\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "base moves on")
    git("checkout", "-q", "feature")
    return root


class TestGaudiResolution:
    def test_resolves_the_binary_beside_the_running_interpreter(self, tmp_path):
        bindir = tmp_path / "venv" / "bin"
        bindir.mkdir(parents=True)
        (bindir / "gaudi").write_text("#!/bin/sh\n", encoding="utf-8")
        assert gaudi_binary(str(bindir / "python")) == bindir / "gaudi"

    def test_returns_none_when_the_sibling_is_absent_rather_than_reaching_for_path(self, tmp_path):
        bindir = tmp_path / "venv" / "bin"
        bindir.mkdir(parents=True)
        (bindir / "python").write_text("", encoding="utf-8")
        assert gaudi_binary(str(bindir / "python")) is None

    def test_a_venv_whose_python_is_a_symlink_still_finds_its_own_gaudi(self, tmp_path):
        # Every venv's `bin/python` is a symlink to a system interpreter, so
        # resolving the *executable* walks out of the venv into /usr/bin and
        # finds no gaudi at all — silently disabling the input the reviewer
        # relies on. The bin directory is the thing to look in, not wherever
        # the interpreter it points at happens to live.
        system_bin = tmp_path / "usr" / "bin"
        system_bin.mkdir(parents=True)
        (system_bin / "python3.12").write_text("#!/bin/sh\n", encoding="utf-8")
        venv_bin = tmp_path / "venv" / "bin"
        venv_bin.mkdir(parents=True)
        (venv_bin / "python").symlink_to(system_bin / "python3.12")
        (venv_bin / "gaudi").write_text("#!/bin/sh\n", encoding="utf-8")
        assert gaudi_binary(str(venv_bin / "python")) == venv_bin / "gaudi"

    def test_a_gaudi_elsewhere_on_path_is_never_adopted(self, tmp_path, monkeypatch):
        stranger = tmp_path / "elsewhere"
        stranger.mkdir()
        (stranger / "gaudi").write_text("#!/bin/sh\n", encoding="utf-8")
        monkeypatch.setenv("PATH", str(stranger))
        bindir = tmp_path / "venv" / "bin"
        bindir.mkdir(parents=True)
        assert gaudi_binary(str(bindir / "python")) is None


def _stand_in(repo, path, script):
    """A gaudi that states its version, then does whatever ``script`` says."""
    path.write_text(
        f'#!/bin/sh\n[ "$1" = "--version" ] && {{ echo "gaudi, version 1"; exit 0; }}\n{script}\n',
        encoding="utf-8",
    )
    path.chmod(0o755)
    return ReviewedGaudi(repo, (str(path),), str(path), "a stand-in")


@pytest.mark.skipif(gaudi_binary() is None, reason="no gaudi beside this interpreter")
@pytest.mark.skipif(sys.version_info >= (3, 14), reason="this gaudi can parse PEP 758")
class TestAnOldGaudiThatCannotParseAFileIsUnmeasured:
    """The real gaudi, on a Python that predates PEP 758, against a real file."""

    def test_the_unparseable_file_is_named_and_the_gate_unmeasured(self, repo):
        (repo / "money.py").write_text(PEP758_SOURCE, encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "money.py"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-qm", "pep758"], check=True, capture_output=True
        )
        collector = ShellCollector(repo, gaudi=assemblers_gaudi(repo))
        result = assemble(collector, repo="o/r", base="master", no_issue=True)
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        assert not section.measured
        assert "money.py" in section.reason
        assert "parenthesized" in section.reason


class TestDiffProbes:
    def test_the_diff_covers_the_branch_and_not_the_base(self, repo):
        diff = ShellCollector(repo).diff("master")
        assert "tests/test_new.py" in diff
        assert "keep.py" not in diff

    def test_commits_the_base_gained_after_the_branch_point_are_not_shown_as_the_authors(
        self, repo
    ):
        diff = ShellCollector(repo).diff("master")
        assert "moved_on.py" not in diff

    def test_changed_files_lists_the_branch_additions(self, repo):
        assert ShellCollector(repo).changed_files("master") == ["tests/test_new.py"]

    def test_a_copy_replaced_by_a_link_to_the_same_bytes_is_one_line(self, linked):
        diff = linked({"shared/tool.py": COPY}, "../shared/tool.py")
        assert "deployed/tool.py: regular file -> symlink to ../shared/tool.py (the same bytes)" in diff
        assert "-print('copy')" not in diff
        assert "+++ b/other.py" in diff, "the rest of the change must still be there"

    @pytest.mark.parametrize(
        ("canonical", "target"),
        [({"shared/tool.py": "print('another')\n"}, "../shared/tool.py"), ({}, "../shared/gone.py")],
        ids=["other-bytes", "dangling"],
    )
    def test_a_link_that_changes_the_content_shows_what_was_deleted(self, linked, canonical, target):
        diff = linked(canonical, target)
        assert "-print('copy')" in diff
        assert f"+{target}" in diff
        assert "the same bytes" not in diff

    def test_a_link_that_loses_the_executable_bit_shows_the_mode_it_had(self, linked):
        diff = linked({"shared/tool.py": COPY}, "../shared/tool.py", mode=0o755)
        assert "deleted file mode 100755" in diff
        assert "the same bytes" not in diff

    def test_a_link_whose_name_is_a_glob_hides_no_other_file(self, linked, repo):
        linked({"shared/tool.py": COPY, "deployed/[ab].py": COPY, "deployed/a.py": "guard\n"}, "../shared/tool.py")
        self._git(repo, "branch", "-f", "master", "feature")
        (repo / "deployed" / "[ab].py").unlink()
        (repo / "deployed" / "[ab].py").symlink_to("../shared/tool.py")
        (repo / "deployed" / "a.py").write_text("no guard\n", encoding="utf-8")
        self._git(repo, "commit", "-qam", "link one, change the other")
        diff = ShellCollector(repo).diff("master")
        assert "deployed/[ab].py: regular file -> symlink" in diff
        assert "+no guard" in diff

    def test_a_link_replaced_by_a_file_is_shown_in_full(self, linked, repo):
        linked({"shared/tool.py": COPY}, "../shared/tool.py")
        self._git(repo, "branch", "-f", "master", "feature")
        (repo / "deployed" / "tool.py").unlink()
        (repo / "deployed" / "tool.py").write_text(COPY, encoding="utf-8")
        self._git(repo, "commit", "-qam", "unlink")
        diff = ShellCollector(repo).diff("master")
        assert "+print('copy')" in diff and "regular file -> symlink" not in diff

    def test_a_link_replaced_by_a_binary_file_is_not_read_as_a_path(self, linked, repo):
        linked({"shared/tool.py": COPY}, "../shared/tool.py")
        self._git(repo, "branch", "-f", "master", "feature")
        (repo / "deployed" / "tool.py").unlink()
        (repo / "deployed" / "tool.py").write_bytes(b"a\0b")
        self._git(repo, "commit", "-qam", "unlink")
        assert "Binary files" in ShellCollector(repo).diff("master")

    def test_a_delta_shows_the_link_as_one_line_too(self, linked, repo):
        linked({"shared/tool.py": COPY}, "../shared/tool.py")
        diff = ShellCollector(repo).delta("feature~1", "master")
        assert "deployed/tool.py: regular file -> symlink" in diff
        assert "-print('copy')" not in diff

    @staticmethod
    def _git(repo, *args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

    @pytest.fixture
    def linked(self, repo):
        """Give the base a copy at deployed/tool.py, replace it by a link, and return the diff."""

        def build(canonical, target, mode=0o644):
            for rel, text in {**canonical, "deployed/tool.py": COPY}.items():
                (repo / rel).parent.mkdir(exist_ok=True)
                (repo / rel).write_text(text, encoding="utf-8")
            (repo / "deployed" / "tool.py").chmod(mode)
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-qm", "the copy")
            self._git(repo, "branch", "-f", "master", "feature")
            (repo / "deployed" / "tool.py").unlink()
            (repo / "deployed" / "tool.py").symlink_to(target)
            (repo / "other.py").write_text("z = 3\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-qm", "the link")
            return ShellCollector(repo).diff("master")

        return build

    def test_an_unknown_base_ref_answers_none_not_an_empty_diff(self, repo):
        collector = ShellCollector(repo)
        assert collector.diff("origin/no-such-branch") is None
        assert collector.changed_files("origin/no-such-branch") is None


class TestFileProbes:
    def test_reads_a_tracked_file(self, repo):
        assert "def test_new" in ShellCollector(repo).file_text("tests/test_new.py")

    def test_a_deleted_file_answers_none_rather_than_empty(self, repo):
        assert ShellCollector(repo).file_text("tests/gone.py") is None

    def test_claude_md_is_read_from_the_repo_root(self, repo):
        assert ShellCollector(repo).claude_md() == "# doctrine\n"

    def test_a_repo_without_doctrine_answers_none(self, tmp_path):
        assert ShellCollector(tmp_path).claude_md() is None


class TestGaudiProbe:
    def test_absent_gaudi_answers_none_so_the_section_cannot_read_as_clean(self, repo):
        collector = ShellCollector(repo, gaudi="there is none")
        assert collector.gaudi_json(["keep.py"]) is None

    def test_a_gaudi_that_fails_answers_none_rather_than_a_partial_report(self, repo, tmp_path):
        broken = _stand_in(repo, tmp_path / "broken-gaudi", "exit 3")
        assert ShellCollector(repo, gaudi=broken).gaudi_json(["keep.py"]) is None

    def test_a_gaudi_that_prints_a_clean_report_and_still_fails_answers_none(self, repo, tmp_path):
        # The failing stub above prints nothing, so it would pass even if the
        # returncode were ignored entirely — the empty stdout is doing the
        # work. Only a stub that emits a *valid, clean-looking* report and
        # then exits nonzero proves the filter is the exit status.
        lying = _stand_in(repo, tmp_path / "lying-gaudi", 'echo \'{"findings": []}\'\nexit 3')
        assert ShellCollector(repo, gaudi=lying).gaudi_json(["keep.py"]) is None

    def test_a_report_is_keyed_by_file_and_ordered_deterministically(self, repo, tmp_path):
        stub = _stand_in(repo, tmp_path / "stub-gaudi", 'echo \'{"findings": []}\'')
        collector = ShellCollector(repo, gaudi=stub)
        report = collector.gaudi_json(["b.py", "a.py"])
        assert list(json.loads(report)) == ["a.py", "b.py"]
        assert report == collector.gaudi_json(["a.py", "b.py"])

    def test_non_json_output_answers_none_rather_than_being_passed_through(self, repo, tmp_path):
        noisy = _stand_in(repo, tmp_path / "noisy-gaudi", "echo 'usage: gaudi check [OPTIONS]'")
        assert ShellCollector(repo, gaudi=noisy).gaudi_json(["keep.py"]) is None


class TestDeletionProbes:
    def test_the_paths_the_branch_deleted_are_listed(self, repo_deleting_a_test):
        collector = ShellCollector(repo_deleting_a_test)
        assert collector.deleted_files("master") == ["tests/test_safe_http.py"]

    def test_a_modified_file_is_not_reported_as_deleted(self, repo_deleting_a_test):
        assert "safe_http.py" not in ShellCollector(repo_deleting_a_test).deleted_files("master")

    def test_a_branch_deleting_nothing_answers_an_empty_list_not_none(self, repo):
        assert ShellCollector(repo).deleted_files("master") == []

    def test_an_unknown_base_ref_answers_none_rather_than_no_deletions(self, repo):
        assert ShellCollector(repo).deleted_files("origin/no-such-branch") is None

    def test_a_deleted_file_is_still_readable_at_the_base(self, repo_deleting_a_test):
        collector = ShellCollector(repo_deleting_a_test)
        assert collector.file_text("tests/test_safe_http.py") is None
        base_text = collector.file_text_at_base("master", "tests/test_safe_http.py")
        assert "test_a_blocked_url_never_reaches_httpx" in base_text

    def test_a_path_that_never_existed_answers_none_at_the_base_too(self, repo_deleting_a_test):
        collector = ShellCollector(repo_deleting_a_test)
        assert collector.file_text_at_base("master", "tests/test_invented.py") is None

    def test_an_unknown_base_ref_cannot_produce_a_base_version(self, repo_deleting_a_test):
        collector = ShellCollector(repo_deleting_a_test)
        assert collector.file_text_at_base("origin/nope", "tests/test_safe_http.py") is None


class TestIssueProbe:
    def test_a_gh_failure_answers_none(self, repo, monkeypatch):
        monkeypatch.setenv("PATH", "")
        assert ShellCollector(repo).issue_body("NathanKrupa/OverSteward", 428) is None


def _fake_gh(tmp_path, script: str):
    """A `gh` on PATH that answers as ``script`` says, so no test reaches GitHub."""
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text("#!/bin/sh\n" + script + "\n", encoding="utf-8")
    gh.chmod(0o755)
    return str(bindir)


class TestVisibilityProbe:
    """OS#765: whether the reviewed repo is public, as GitHub says it — or None."""

    @pytest.mark.parametrize("answer", ["public", "private"])
    def test_github_s_answer_is_returned_as_given(self, repo, tmp_path, monkeypatch, answer):
        monkeypatch.setenv("PATH", _fake_gh(tmp_path, f"echo '{{\"visibility\": \"{answer}\"}}'"))
        assert ShellCollector(repo).repo_visibility("NathanKrupa/OverSteward") == answer

    def test_the_repo_asked_about_is_the_one_named(self, repo, tmp_path, monkeypatch):
        log = tmp_path / "argv"
        monkeypatch.setenv(
            "PATH", _fake_gh(tmp_path, f'echo "$@" > {log}; echo \'{{"visibility": "public"}}\'')
        )
        ShellCollector(repo).repo_visibility("NathanKrupa/gaudi")
        assert log.read_text(encoding="utf-8").split() == ["api", "repos/NathanKrupa/gaudi"]

    def test_a_gh_that_cannot_run_answers_none(self, repo, monkeypatch):
        monkeypatch.setenv("PATH", "")
        assert ShellCollector(repo).repo_visibility("NathanKrupa/OverSteward") is None

    def test_a_gh_that_fails_answers_none(self, repo, tmp_path, monkeypatch):
        monkeypatch.setenv("PATH", _fake_gh(tmp_path, "echo '{\"visibility\": \"private\"}'; exit 1"))
        assert ShellCollector(repo).repo_visibility("NathanKrupa/OverSteward") is None

    @pytest.mark.parametrize(
        "output", ["not json", "[]", '{"private": true}', '{"visibility": null}', '{"visibility": 1}']
    )
    def test_an_answer_without_a_visibility_string_answers_none(
        self, repo, tmp_path, monkeypatch, output
    ):
        monkeypatch.setenv("PATH", _fake_gh(tmp_path, f"echo '{output}'"))
        assert ShellCollector(repo).repo_visibility("NathanKrupa/OverSteward") is None
