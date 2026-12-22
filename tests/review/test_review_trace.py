# ABOUTME: A reviewer that leaves anything in the author's worktree is named by the capture check (OS#460).
# ABOUTME: Real git worktrees and stub reviewers; the report never changes the check's exit code.

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from oversteward.review_run import Launch, launch, trace
from oversteward.review_trace import differences, listing

CHECK = Path(__file__).resolve().parents[2] / "scripts" / "review" / "check_verdict_capture.py"
VERDICT = "```reviewer-verdict\nverdict: PASS\nfindings: 0\ntokens: 1200\n```\n"
CLEAN = "nothing compared in"
GIT = "import subprocess\nsubprocess.run(['git', {}], check=True, capture_output=True)"


@pytest.fixture
def worktree(tmp_path: Path) -> Path:
    """An author's checkout with a tracked file, an untracked one, and an ignored one."""
    root = tmp_path / "dispatch-1"
    root.mkdir()

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    git("init", "-q", "-b", "master")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "T")
    (root / ".gitignore").write_text(".env\n*.log\n.review-*\ncache/\n", encoding="utf-8")
    (root / "code.py").write_text("A = 1\n", encoding="utf-8")
    git("add", ".gitignore", "code.py")
    git("commit", "-qm", "base")
    (root / "notes.txt").write_text("the author's own\n", encoding="utf-8")
    (root / "gate.log").write_text("green\n", encoding="utf-8")
    (root / "cache").mkdir()
    (root / "cache/one").write_text("1\n", encoding="utf-8")
    (root / ".review-input.md").write_text("the input\n", encoding="utf-8")
    return root


def _review(worktree: Path, act: str = "", *, relaunch: bool = False) -> Launch:
    """Launch a stub reviewer that runs ``act`` inside the author's worktree."""
    this = Launch(worktree, 1, relaunch)
    source = f"import os, pathlib, sys\nsys.stdin.read()\nos.chdir({str(worktree)!r})\n{act}\n"
    launch(this, [sys.executable, "-c", source], checkout=worktree.parent)
    return this


def _check(worktree: Path, name: str = ".review-verdict-1.md", text: str = VERDICT):
    (worktree / name).write_text(text, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(CHECK), str(worktree / name)], capture_output=True, text=True
    )


class TestWhatTheReviewerLeft:
    def test_an_ignored_link_out_of_the_worktree_is_named_with_its_target(self, worktree) -> None:
        """The incident: ``git status`` showed nothing, and the author's tests changed."""
        this = _review(worktree, "os.symlink('/primary/.env', '.env')")
        status = subprocess.run(
            ["git", "-C", str(worktree), "status", "--porcelain"], capture_output=True, text=True
        )
        assert ".env" not in status.stdout
        assert "1 difference(s)" in trace(this)
        assert ".env (new: link to /primary/.env)" in trace(this)

    @pytest.mark.parametrize(
        ("act", "phrase"),
        [
            ("pathlib.Path('mutate.log').write_text('x')", "mutate.log (new: ignored file)"),
            ("pathlib.Path('probe.py').write_text('x')", "probe.py (new: file)"),
            ("os.mkdir('out'); pathlib.Path('out/a').write_text('x')", "out/ (new: directory)"),
            ("pathlib.Path('code.py').write_text('A = 2')", "code.py (new: file)"),
            ("os.unlink('code.py')", "code.py (new: deleted)"),
            ("pathlib.Path('notes.txt').write_text('mine')", "notes.txt (changed: file)"),
            ("os.unlink('notes.txt')", "notes.txt (gone, or as committed again)"),
            ("os.unlink('gate.log')", "gate.log (gone, or as committed again)"),
            (
                "os.unlink('gate.log'); os.symlink('/x', 'gate.log')",
                "gate.log (changed: link to /x)",
            ),
        ],
    )
    def test_each_kind_of_trace_is_named(self, worktree, act, phrase) -> None:
        assert f"started: {phrase}. Remove" in trace(_review(worktree, act))

    @pytest.mark.parametrize(
        "act",
        [
            "p = pathlib.Path('notes.txt'); s = p.stat(); p.write_text('THE AUTHOR\\'S OWN\\n')\n"
            "os.utime(p, ns=(s.st_atime_ns, s.st_mtime_ns + 1))",
            "p = pathlib.Path('notes.txt'); s = p.stat(); p.write_text('longer than it was before')\n"
            "os.utime(p, ns=(s.st_atime_ns, s.st_mtime_ns))",
            "os.chmod('notes.txt', 0o755)",
            GIT.format("'add', 'notes.txt'"),
        ],
        ids=["same-size", "same-time", "mode-only", "staged-only"],
    )
    def test_a_file_already_dirty_is_a_change_on_any_one_field(self, worktree, act) -> None:
        os.chmod(worktree / "notes.txt", 0o644)
        this = _review(worktree, act)
        assert "1 difference(s)" in trace(this) and "notes.txt (changed: file)" in trace(this)

    def test_a_commit_is_named_though_it_leaves_the_tree_clean(self, worktree) -> None:
        """The author would push it (the reviewer's first prohibition)."""
        act = "pathlib.Path('code.py').write_text('A = 2')\n" + GIT.format("'commit', '-qam', 'm'")
        this = _review(worktree, act)
        head = subprocess.run(
            ["git", "-C", str(worktree), "rev-parse", "HEAD"], capture_output=True, text=True
        ).stdout.strip()
        assert "1 difference(s)" in trace(this)
        assert f"git HEAD (changed: refs/heads/master at {head})" in trace(this)

    def test_a_branch_switched_at_the_same_commit_is_named(self, worktree) -> None:
        this = _review(worktree, GIT.format("'checkout', '-qb', 'other'"))
        assert "1 difference(s)" in trace(this)
        assert "git HEAD (changed: refs/heads/other at " in trace(this)

    def test_a_staged_rename_names_both_paths_whole(self, worktree) -> None:
        """A rename entry carries a second, bare path, which would lose its first characters."""
        this = _review(worktree, GIT.format("'mv', 'code.py', 'moved.py'"))
        assert "started: code.py (new: deleted); moved.py (new: file). Remove" in trace(this)

    def test_a_file_that_only_borrows_the_reviews_prefix_is_named(self, worktree) -> None:
        this = _review(worktree, "pathlib.Path('.review-mutant.py').write_text('x')")
        assert ".review-mutant.py (new: ignored file)" in trace(this)

    def test_a_link_pointed_somewhere_else_is_a_change(self, worktree) -> None:
        (worktree / ".env").symlink_to("/mine")
        act = "os.unlink('.env'); os.symlink('/theirs', '.env')"
        assert ".env (changed: link to /theirs)" in trace(_review(worktree, act))

    def test_a_name_that_is_not_utf8_can_still_be_printed(self, worktree) -> None:
        _review(worktree, "open(b'bad\\xff.log', 'w').close()")
        done = _check(worktree)
        assert done.returncode == 0, done.stderr
        assert "bad\\xff.log (new: ignored file)" in done.stdout


class TestWhatIsNotATrace:
    def test_a_review_that_leaves_nothing_says_so(self, worktree) -> None:
        """The author's own untracked and ignored files were there before."""
        this = _review(worktree)
        assert CLEAN in trace(this)
        assert "Not compared: what an ignored file holds" in trace(this)
        assert json.loads(this.record.read_text(encoding="utf-8"))["left_behind"] == []

    @pytest.mark.parametrize(
        "act",
        [
            "os.mkdir('__pycache__'); pathlib.Path('__pycache__/a.pyc').write_text('x')",
            "os.mkdir('.pytest_cache'); pathlib.Path('.pytest_cache/a').write_text('x')",
            "pathlib.Path('gate.log').write_text('green, twice')",
            "pathlib.Path('cache/two').write_text('2')",
        ],
        ids=["bytecode", "pytest-cache", "an-ignored-file-rewritten", "inside-an-ignored-dir"],
    )
    def test_the_authors_tools_at_work_are_not_named(self, worktree, act) -> None:
        assert CLEAN in trace(_review(worktree, act))

    def test_the_reviews_own_files_are_not_named_even_when_they_are_not_ignored(
        self, worktree
    ) -> None:
        (worktree / ".gitignore").write_text(".env\n*.log\ncache/\n", encoding="utf-8")
        assert CLEAN in trace(_review(worktree, "pathlib.Path('.review-rounds').write_text('1')"))
        assert "sub/.review-x" in trace(
            _review(
                worktree,
                "os.mkdir('sub'); pathlib.Path('sub/.review-x').write_text('1')\n"
                "import subprocess; subprocess.run(['git', 'add', '-N', 'sub/.review-x'])",
                relaunch=True,
            )
        )


class TestNotMeasured:
    def test_a_worktree_git_cannot_read_is_not_measured_and_not_clean(self, tmp_path) -> None:
        plain = tmp_path / "plain"
        plain.mkdir()
        (plain / ".review-input.md").write_text("the input\n", encoding="utf-8")
        assert trace(_review(plain)).startswith("not measured: no listing")

    def test_a_listing_that_takes_too_long_is_not_measured(self, worktree) -> None:
        assert listing(worktree, timeout=0) is None

    def test_a_worktree_that_was_readable_only_before_is_not_measured(self, worktree) -> None:
        assert trace(_review(worktree, "os.rename('.git', '../git')")).startswith("not measured")

    def test_a_record_from_a_launch_that_took_no_listing_is_not_measured(self, worktree) -> None:
        """A review started before this shipped finishes under the check that ships it."""
        this = Launch(worktree, 1)
        this.record.write_text(
            json.dumps({"boot_id": "b", "processes": [], "exit_code": 0}), encoding="utf-8"
        )
        assert trace(this).startswith("not measured: no listing")
        done = _check(worktree)
        assert done.returncode == 0 and "worktree — not measured" in done.stdout


class TestTheCheckPrintsIt:
    @pytest.mark.parametrize(
        ("name", "text", "code"),
        [
            (".review-verdict-1.md", VERDICT, 0),
            (".review-verdict-1.md", "", 3),
            (".review-verdict-1-relaunch.md", "", 4),
            (".review-verdict-1.md", "```reviewer-verdict\nverdict: MAYBE\n```\n", 2),
        ],
        ids=["a-verdict", "blind", "blind-twice", "unreadable-fence"],
    )
    def test_a_trace_is_printed_and_the_exit_code_kept(self, worktree, name, text, code) -> None:
        _review(worktree, "os.symlink('/p', '.env')", relaunch="relaunch" in name)
        done = _check(worktree, name, text)
        assert done.returncode == code, done.stderr
        assert "worktree — 1 difference(s)" in done.stdout and "link to /p" in done.stdout

    def test_each_round_is_judged_on_its_own_record(self, worktree) -> None:
        _review(worktree, "os.symlink('/p', '.env')")
        second = Launch(worktree, 2)
        launch(second, [sys.executable, "-c", ""], checkout=worktree.parent)
        assert "link to /p" in _check(worktree).stdout
        assert CLEAN in _check(worktree, ".review-verdict-2.md").stdout

    def test_a_record_nobody_can_read_is_not_measured_and_no_crash(self, worktree) -> None:
        Launch(worktree, 1).record.write_text("{", encoding="utf-8")
        done = _check(worktree)
        assert done.returncode == 0 and "Traceback" not in done.stderr
        assert "worktree — not measured: " in done.stdout

    def test_a_review_launched_the_old_way_is_judged_as_before(self, worktree) -> None:
        done = _check(worktree)
        assert done.returncode == 0 and "verdict captured" in done.stdout
        assert "worktree — not measured: no listing" in done.stdout

    def test_a_running_review_and_a_name_that_is_no_capture_print_no_trace(self, worktree) -> None:
        assert "worktree —" not in _check(worktree, "verdict.md").stdout
        boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
        started = int(Path("/proc/self/stat").read_text().rpartition(")")[2].split()[19])
        me = {"pid": os.getpid(), "started": started}
        Launch(worktree, 1).record.write_text(
            json.dumps({"boot_id": boot, "processes": [me], "exit_code": None}), encoding="utf-8"
        )
        done = _check(worktree, text="")
        assert done.returncode == 5 and "worktree —" not in done.stdout


def test_a_listing_never_rewrites_the_authors_index(worktree) -> None:
    """A plain ``git status`` refreshes the index, taking the lock the author's git may want."""
    before = (worktree / ".git/index").stat().st_mtime_ns
    os.utime(worktree / "code.py", (1, 1))
    assert listing(worktree) is not None
    assert (worktree / ".git/index").stat().st_mtime_ns == before


def test_the_same_listing_twice_has_no_differences(worktree) -> None:
    first = listing(worktree)
    assert first is not None and {"notes.txt", "gate.log", "cache/"} <= first.keys()
    assert differences(first, dict(first)) == []
