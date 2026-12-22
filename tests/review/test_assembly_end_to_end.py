# ABOUTME: End-to-end assembly over a real git repo whose branch deletes a test module.
# ABOUTME: Proves the deleted content reaches the document, and that blindness still exits 2.

"""The flagship case, run through the shipped script rather than a stub.

The unit tests state what the assembler does with a scripted collector; these
state what happens when git, gaudi and the CLI are the real ones. Both halves
are needed: a stub can be taught anything, and a script can diverge from the
service it wraps.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from oversteward.review_input import COULD_NOT_LOOK, EXIT_COULD_NOT_LOOK, EXIT_OK

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "review" / "assemble_review_input.py"

DELETED_TEST_BODY = "test_a_blocked_url_never_reaches_httpx"


def _assemble(root: Path, out: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--root",
            str(root),
            "--base",
            "master",
            "--no-issue",
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


class TestADeletingDiffAssemblesMeasured:
    def test_the_assembler_exits_zero_and_renders_the_deleted_test(
        self, repo_deleting_a_test, tmp_path
    ):
        out = tmp_path / "review-input.md"
        proc = _assemble(repo_deleting_a_test, out)
        document = out.read_text(encoding="utf-8")
        assert proc.returncode == EXIT_OK, proc.stderr
        assert DELETED_TEST_BODY in document
        assert "DELETED BY THIS DIFF" in document
        assert COULD_NOT_LOOK not in document

    def test_the_surviving_python_file_is_linted_and_the_deleted_one_named_as_skipped(
        self, repo_deleting_a_test, tmp_path
    ):
        out = tmp_path / "review-input.md"
        _assemble(repo_deleting_a_test, out)
        document = out.read_text(encoding="utf-8")
        assert "safe_http.py" in document
        assert "Skipped by design" in document


class TestBlindnessStillReadsAsBlindness:
    """The deleted-file fix must not turn every missing input into a measured one."""

    def test_a_changed_test_missing_for_no_stated_reason_is_could_not_look(
        self, repo_deleting_a_test, tmp_path
    ):
        # Added on the branch, then removed from the working tree without
        # being committed: the diff does not delete it, so nothing can say
        # where it went. That is the shape a too-eager fix would paper over.
        added = repo_deleting_a_test / "tests" / "test_added_then_vanished.py"
        added.parent.mkdir(exist_ok=True)
        added.write_text("def test_added():\n    assert True\n", encoding="utf-8")
        subprocess.run(
            ["git", "-C", str(repo_deleting_a_test), "add", "-A"],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(repo_deleting_a_test), "commit", "-qm", "add a test"],
            check=True,
            capture_output=True,
        )
        added.unlink()

        out = tmp_path / "review-input.md"
        proc = _assemble(repo_deleting_a_test, out)
        document = out.read_text(encoding="utf-8")
        assert proc.returncode == EXIT_COULD_NOT_LOOK, proc.stderr
        assert "UNMEASURED INPUTS: changed-test-files" in document
        assert COULD_NOT_LOOK in document
        assert "UNMEASURED: changed-test-files" in proc.stderr

    def test_a_repo_without_doctrine_is_unmeasured_while_the_deletion_stays_measured(
        self, repo_deleting_a_test, tmp_path
    ):
        (repo_deleting_a_test / "CLAUDE.md").unlink()
        out = tmp_path / "review-input.md"
        proc = _assemble(repo_deleting_a_test, out)
        assert proc.returncode == EXIT_COULD_NOT_LOOK, proc.stderr
        document = out.read_text(encoding="utf-8")
        header = next(
            line for line in document.splitlines() if line.startswith("UNMEASURED INPUTS:")
        )
        assert "repo-doctrine" in header
        # The same document measures the deleted test: one blind probe must not
        # be reported as blindness everywhere, nor the reverse.
        assert "changed-test-files" not in header
        assert DELETED_TEST_BODY in document


def _assemble_with(root: Path, out: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--root",
            str(root),
            "--base",
            "master",
            "--no-issue",
            "--out",
            str(out),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


BLOCK_VERDICT = (
    "```reviewer-verdict\nverdict: BLOCK\nfindings: 1\ntokens: 1\n```\n1. [hole] x — y\n"
)


def _verdict_file(root: Path) -> Path:
    """The previous verdict, inside the reviewed checkout as the assembler requires."""
    path = root / ".review-verdict.md"
    path.write_text(BLOCK_VERDICT, encoding="utf-8")
    return path


def _re_review(root: Path, out: Path, verdict: Path, *extra: str) -> subprocess.CompletedProcess:
    return _assemble_with(
        root, out, "--since", "master", "--previous-verdict", str(verdict), *extra
    )


class TestTheRoundIsCountedByTheLedgerAndCappedByTheScript:
    """The three-round budget is a refusal at the assembler, on a count silence cannot reset."""

    def test_the_first_assembly_is_round_one_and_writes_the_ledger(
        self, repo_deleting_a_test, tmp_path
    ):
        out = tmp_path / "out.md"

        result = _assemble_with(repo_deleting_a_test, out)

        assert result.returncode == 0, result.stderr
        assert "round: 1 of 3" in out.read_text(encoding="utf-8")
        ledger = (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8")
        assert ledger.startswith("round=1 branch=") and " base=master base_sha=" in ledger
        assert ledger.endswith(" since=-\n")

    def test_the_second_assembly_is_round_two_whether_or_not_the_caller_says_so(
        self, repo_deleting_a_test, tmp_path
    ):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")

        silent = _re_review(
            repo_deleting_a_test, tmp_path / "r2.md", _verdict_file(repo_deleting_a_test)
        )

        assert silent.returncode == 0, silent.stderr
        rendered = (tmp_path / "r2.md").read_text(encoding="utf-8")
        assert "round: 2 of 3" in rendered and "since: master" in rendered
        assert "## previous-verdict" in rendered and "1. [hole] x — y" in rendered

    def test_a_second_assembly_without_the_previous_verdict_is_refused(
        self, repo_deleting_a_test, tmp_path
    ):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")

        result = _assemble_with(repo_deleting_a_test, tmp_path / "r2.md", "--since", "master")

        assert result.returncode == 1
        assert "needs --previous-verdict" in result.stderr

    def test_the_fourth_round_is_refused_even_when_round_is_omitted(
        self, repo_deleting_a_test, tmp_path
    ):
        verdict = _verdict_file(repo_deleting_a_test)
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")
        for n in (2, 3):
            r = _re_review(repo_deleting_a_test, tmp_path / f"r{n}.md", verdict)
            assert r.returncode == 0, r.stderr

        fourth = _re_review(repo_deleting_a_test, tmp_path / "r4.md", verdict)

        assert fourth.returncode == 1
        assert "exceeds the 3-round cap" in fourth.stderr
        assert not (tmp_path / "r4.md").exists(), "a refused round writes no input"

    def test_a_declared_round_that_contradicts_the_ledger_is_refused(
        self, repo_deleting_a_test, tmp_path
    ):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")

        result = _assemble_with(repo_deleting_a_test, tmp_path / "again.md", "--round", "1")

        assert result.returncode == 1
        assert "already built" in result.stderr

    def test_a_missing_verdict_file_is_a_gate_refusal_not_a_traceback(
        self, repo_deleting_a_test, tmp_path
    ):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")

        result = _re_review(
            repo_deleting_a_test, tmp_path / "r2.md", repo_deleting_a_test / "nope.md"
        )

        assert result.returncode == 1
        assert "review-input:" in result.stderr and "could not be read" in result.stderr
        assert "Traceback" not in result.stderr

    def test_a_verdict_claiming_findings_it_does_not_list_exits_two_and_is_not_a_round(
        self, repo_deleting_a_test, tmp_path
    ):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")
        before = (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8")
        fence_only = repo_deleting_a_test / ".review-verdict.md"
        fence_only.write_text(BLOCK_VERDICT.split("1. [hole]")[0], encoding="utf-8")

        result = _re_review(repo_deleting_a_test, tmp_path / "r2.md", fence_only)

        assert result.returncode == EXIT_COULD_NOT_LOOK
        assert "claims findings: 1 but lists 0 numbered" in result.stderr
        assert "Traceback" not in result.stderr and "measured" not in result.stderr
        assert not (tmp_path / "r2.md").exists()
        assert (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8") == before

    def test_an_annotated_token_line_assembles_as_a_previous_verdict(
        self, repo_deleting_a_test, tmp_path
    ):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")
        verdict = repo_deleting_a_test / ".review-verdict.md"
        verdict.write_text(
            BLOCK_VERDICT.replace("tokens: 1", "tokens: unknown (self-estimate ~75000)"),
            encoding="utf-8",
        )

        result = _re_review(repo_deleting_a_test, tmp_path / "r2.md", verdict)

        assert result.returncode == 0, result.stderr

    def test_an_empty_doctrine_file_is_never_reported_as_measured(
        self, repo_deleting_a_test, tmp_path
    ):
        (repo_deleting_a_test / "CLAUDE.md").write_text("", encoding="utf-8")

        result = _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")

        assert result.returncode == EXIT_COULD_NOT_LOOK
        assert "EMPTY: repo-doctrine" in result.stderr
        assert "inputs measured" not in result.stderr

    def test_a_verdict_file_outside_the_checkout_is_refused(self, repo_deleting_a_test, tmp_path):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")
        outside = tmp_path / "elsewhere.md"
        outside.write_text(BLOCK_VERDICT, encoding="utf-8")

        result = _re_review(repo_deleting_a_test, tmp_path / "r2.md", outside)

        assert result.returncode == 1
        assert "must be inside the reviewed checkout" in result.stderr

    def test_a_refused_assembly_leaves_the_ledger_as_it_was(self, repo_deleting_a_test, tmp_path):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")
        before = (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8")

        refused = _assemble_with(repo_deleting_a_test, tmp_path / "r2.md", "--since", "master")

        assert refused.returncode == 1
        assert (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8") == before, (
            "a refusal is not a round"
        )

    def test_an_assembly_that_could_not_look_is_still_a_round(self, repo_deleting_a_test, tmp_path):
        """The reviewer reviews an unmeasured document too, so it is counted and handed forward."""
        doctrine = repo_deleting_a_test / "CLAUDE.md"
        kept = doctrine.read_text(encoding="utf-8")
        doctrine.unlink()

        blind = _assemble_with(repo_deleting_a_test, tmp_path / "blind.md")
        doctrine.write_text(kept, encoding="utf-8")
        repaired = _re_review(
            repo_deleting_a_test, tmp_path / "r2.md", _verdict_file(repo_deleting_a_test)
        )

        assert blind.returncode == 2, blind.stderr
        assert "round: 1 of 3" in (tmp_path / "blind.md").read_text(encoding="utf-8")
        assert repaired.returncode == 0, repaired.stderr
        assert "round: 2 of 3" in (tmp_path / "r2.md").read_text(encoding="utf-8"), (
            "the blind round was counted and its verdict handed forward"
        )

    def test_an_unknown_base_is_a_gate_refusal_not_a_traceback(
        self, repo_deleting_a_test, tmp_path
    ):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--root",
                str(repo_deleting_a_test),
                "--base",
                "no-such-ref",
                "--no-issue",
                "--out",
                str(tmp_path / "x.md"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode == 1
        assert (
            "could not resolve the merge base" in result.stderr and "Traceback" not in result.stderr
        )
        assert not (repo_deleting_a_test / ".review-rounds").exists(), "a refusal is not a round"

    def test_an_override_past_the_cap_is_recorded_in_the_ledger_and_the_header(
        self, repo_deleting_a_test, tmp_path
    ):
        verdict = _verdict_file(repo_deleting_a_test)
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")
        for n in (2, 3):
            assert _re_review(repo_deleting_a_test, tmp_path / f"r{n}.md", verdict).returncode == 0

        fourth = _re_review(
            repo_deleting_a_test, tmp_path / "r4.md", verdict, "--override-cap", "Nathan: one more"
        )

        assert fourth.returncode == 0, fourth.stderr
        assert "CAP OVERRIDDEN: Nathan: one more" in (tmp_path / "r4.md").read_text(
            encoding="utf-8"
        )
        ledger = (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8").splitlines()
        assert len(ledger) == 4 and ledger[3].endswith(" override")

    def test_a_document_that_cannot_be_written_is_a_refusal_and_not_a_round(
        self, repo_deleting_a_test, tmp_path
    ):
        result = _assemble_with(repo_deleting_a_test, tmp_path / "no-such-dir" / "x.md")

        assert result.returncode == 1
        assert "could not write the document" in result.stderr and "Traceback" not in result.stderr
        assert not (repo_deleting_a_test / ".review-rounds").exists(), "no document, no round"

    def test_a_new_branch_in_the_same_checkout_starts_its_own_count(
        self, repo_deleting_a_test, tmp_path
    ):
        verdict = _verdict_file(repo_deleting_a_test)
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")
        for n in (2, 3):
            assert _re_review(repo_deleting_a_test, tmp_path / f"r{n}.md", verdict).returncode == 0
        subprocess.run(
            ["git", "checkout", "-q", "-b", "another-change"], cwd=repo_deleting_a_test, check=True
        )
        (repo_deleting_a_test / "other.py").write_text("X = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "other.py"], cwd=repo_deleting_a_test, check=True)
        subprocess.run(
            ["git", "commit", "-q", "-m", "another change"], cwd=repo_deleting_a_test, check=True
        )

        result = _assemble_with(repo_deleting_a_test, tmp_path / "new1.md")

        assert result.returncode == 0, result.stderr
        assert "round: 1 of 3" in (tmp_path / "new1.md").read_text(encoding="utf-8")
        ledger = (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8").splitlines()
        assert len(ledger) == 4 and "branch=another-change" in ledger[3], (
            "appended under its own branch"
        )

    def test_an_override_at_round_one_is_refused(self, repo_deleting_a_test, tmp_path):
        result = _assemble_with(
            repo_deleting_a_test, tmp_path / "r1.md", "--override-cap", "no cap in play"
        )

        assert result.returncode == 1
        assert "cap is not in play" in result.stderr


PASS_WITH_FINDINGS_VERDICT = (
    "```reviewer-verdict\nverdict: PASS-WITH-FINDINGS\nfindings: 1\ntokens: 1\n```\n"
    "1. [defect] x — y\n"
)


def _passing_verdict_file(root: Path) -> Path:
    path = root / ".review-verdict-pass.md"
    path.write_text(PASS_WITH_FINDINGS_VERDICT, encoding="utf-8")
    return path


class TestACommitAfterAPassingVerdictIsADeltaRoundTheLedgerCounts:
    """OS#564, through the shipped script: the delta round after a pass is a counted round."""

    def test_a_delta_round_after_a_pass_is_assembled_and_recorded(
        self, repo_deleting_a_test, tmp_path
    ):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")

        result = _re_review(
            repo_deleting_a_test, tmp_path / "r2.md", _passing_verdict_file(repo_deleting_a_test)
        )

        assert result.returncode == 0, result.stderr
        rendered = (tmp_path / "r2.md").read_text(encoding="utf-8")
        assert "round: 2 of 3" in rendered and "since: master" in rendered
        assert "verdict: PASS-WITH-FINDINGS" in rendered
        ledger = (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8")
        assert ledger.splitlines()[-1].startswith("round=2 ")
        assert ledger.splitlines()[-1].endswith(" since=master")

    def test_a_pass_without_the_reviewed_sha_is_refused_and_not_counted(
        self, repo_deleting_a_test, tmp_path
    ):
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")
        before = (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8")

        refused = _assemble_with(
            repo_deleting_a_test,
            tmp_path / "r2.md",
            "--previous-verdict",
            str(_passing_verdict_file(repo_deleting_a_test)),
        )

        assert refused.returncode == 1
        assert "needs --since" in refused.stderr
        assert (repo_deleting_a_test / ".review-rounds").read_text(encoding="utf-8") == before

    def test_the_cap_counts_delta_rounds_after_a_pass_like_any_other(
        self, repo_deleting_a_test, tmp_path
    ):
        block = _verdict_file(repo_deleting_a_test)
        passing = _passing_verdict_file(repo_deleting_a_test)
        _assemble_with(repo_deleting_a_test, tmp_path / "r1.md")
        second = _re_review(repo_deleting_a_test, tmp_path / "r2.md", block)
        third = _re_review(repo_deleting_a_test, tmp_path / "r3.md", passing)
        assert second.returncode == 0 and third.returncode == 0, second.stderr + third.stderr

        fourth = _re_review(repo_deleting_a_test, tmp_path / "r4.md", passing)

        assert fourth.returncode == 1
        assert "exceeds the 3-round cap" in fourth.stderr
        assert not (tmp_path / "r4.md").exists()


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


class TestADetachedCheckoutIsCountedUnderItsRealBranch:
    """OS#483: `branch=HEAD` in the ledger started the count again on the real branch."""

    def _pushed(self, root: Path) -> None:
        bare = root.parent / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
        _git(root, "remote", "add", "origin", str(bare))
        _git(root, "push", "-q", "origin", "master", "feature")
        # The symbolic ref every clone has; it is not a second branch.
        _git(root, "remote", "set-head", "origin", "feature")

    def test_the_ledger_names_the_branch_and_the_next_round_on_it_is_two(
        self, repo_deleting_a_test, tmp_path
    ):
        root = repo_deleting_a_test
        self._pushed(root)
        _git(root, "checkout", "-q", "--detach")

        first = _assemble_with(root, tmp_path / "r1.md")
        _git(root, "checkout", "-q", "feature")
        second = _re_review(root, tmp_path / "r2.md", _verdict_file(root))

        assert first.returncode == 0, first.stderr
        ledger = (root / ".review-rounds").read_text(encoding="utf-8")
        assert ledger.startswith("round=1 branch=feature ") and "branch=HEAD" not in ledger
        assert second.returncode == 0, second.stderr
        assert "round: 2 of 3" in (tmp_path / "r2.md").read_text(encoding="utf-8")

    def _push_a_stacked_child(self, root: Path) -> None:
        _git(root, "checkout", "-q", "-b", "child")
        (root / "later.py").write_text("L = 1\n", encoding="utf-8")
        _git(root, "add", "later.py")
        _git(root, "commit", "-qm", "later")
        _git(root, "push", "-q", "origin", "child")
        _git(root, "checkout", "-q", "--detach", "feature")

    def test_a_branch_stacked_on_this_one_is_not_a_second_candidate(
        self, repo_deleting_a_test, tmp_path
    ):
        root = repo_deleting_a_test
        self._pushed(root)
        self._push_a_stacked_child(root)

        result = _assemble_with(root, tmp_path / "r1.md")

        assert result.returncode == 0, result.stderr
        ledger = (root / ".review-rounds").read_text(encoding="utf-8")
        assert ledger.startswith("round=1 branch=feature ")

    def test_an_unpushed_fix_is_never_counted_under_the_child_that_carries_it(
        self, repo_deleting_a_test, tmp_path
    ):
        root = repo_deleting_a_test
        self._pushed(root)
        (root / "fix.py").write_text("F = 1\n", encoding="utf-8")
        _git(root, "add", "fix.py")
        _git(root, "commit", "-qm", "unpushed fix")
        self._push_a_stacked_child(root)

        result = _assemble_with(root, tmp_path / "r1.md")

        assert result.returncode == EXIT_COULD_NOT_LOOK
        assert "the checkout is detached" in result.stderr
        assert not (root / ".review-rounds").exists()

    def test_an_unpushed_detached_commit_is_refused_and_not_counted(
        self, repo_deleting_a_test, tmp_path
    ):
        root = repo_deleting_a_test
        _git(root, "checkout", "-q", "--detach")

        result = _assemble_with(root, tmp_path / "r1.md")

        assert result.returncode == EXIT_COULD_NOT_LOOK
        assert "the checkout is detached" in result.stderr and "Traceback" not in result.stderr
        assert not (tmp_path / "r1.md").exists() and not (root / ".review-rounds").exists()


class TestAFailedRunLeavesNoInputThatLooksCurrent:
    """OS#529: a stale document beside a failed run was one short step from being reviewed."""

    def _stale(self, root: Path, tmp_path: Path) -> Path:
        out = tmp_path / ".review-input.md"
        assert _assemble_with(root, out).returncode == 0
        assert out.exists()
        return out

    def test_a_refused_run_marks_the_earlier_document_and_keeps_its_text(
        self, repo_deleting_a_test, tmp_path
    ):
        """Kept, because a blind round's document is counted and still has to be reviewed."""
        out = self._stale(repo_deleting_a_test, tmp_path)
        before = out.read_text(encoding="utf-8")

        for _ in range(2):
            assert _assemble_with(repo_deleting_a_test, out).returncode == 1

        marker, _, kept = out.read_text(encoding="utf-8").partition("\n\n")
        assert marker.startswith("# STALE") and "\n" not in marker
        assert kept == before, "marked once, however many runs fail"

    @pytest.mark.parametrize("flag", ["--out", "--ou"])
    def test_a_mistyped_flag_marks_it_too(self, repo_deleting_a_test, tmp_path, flag):
        out = self._stale(repo_deleting_a_test, tmp_path)
        result = subprocess.run(
            [sys.executable, str(SCRIPT), flag, str(out), "--isue", "4"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 2 and "unrecognized arguments" in result.stderr
        assert out.read_text(encoding="utf-8").startswith("# STALE")

    def test_a_run_that_succeeds_replaces_the_marked_document(self, repo_deleting_a_test, tmp_path):
        out = self._stale(repo_deleting_a_test, tmp_path)
        assert _assemble_with(repo_deleting_a_test, out).returncode == 1
        verdict = _verdict_file(repo_deleting_a_test)
        assert _re_review(repo_deleting_a_test, out, verdict).returncode == 0
        document = out.read_text(encoding="utf-8")
        assert "STALE" not in document and "round: 2 of 3" in document

    def test_out_without_a_path_is_a_usage_error_not_a_traceback(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--out"], capture_output=True, text=True, check=False
        )
        assert result.returncode == 2 and "expected one argument" in result.stderr
        assert "Traceback" not in result.stderr


    @pytest.mark.parametrize("extra", [(), ("--isue", "4")])
    def test_a_document_that_cannot_be_marked_is_named_not_a_traceback(
        self, repo_deleting_a_test, tmp_path, extra
    ):
        out = self._stale(repo_deleting_a_test, tmp_path)
        out.chmod(0o444)
        result = _assemble_with(repo_deleting_a_test, out, *extra)
        assert result.returncode in (1, 2)
        assert f"could not mark {out}" in result.stderr and "Traceback" not in result.stderr

    def test_an_out_that_is_not_a_regular_file_is_never_read(self, repo_deleting_a_test, tmp_path):
        """Reading a pipe or a terminal to see what it holds would wait forever."""
        pipe = tmp_path / "pipe"
        os.mkfifo(pipe)
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(repo_deleting_a_test)]
            + ["--base", "no-such-ref", "--no-issue", "--out", str(pipe)],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert result.returncode == 1 and "merge base" in result.stderr

    def test_asking_for_help_marks_nothing(self, repo_deleting_a_test, tmp_path):
        out = self._stale(repo_deleting_a_test, tmp_path)
        before = out.read_text(encoding="utf-8")
        assert _assemble_with(repo_deleting_a_test, out, "--help").returncode == 0
        assert out.read_text(encoding="utf-8") == before

    def test_a_file_that_is_not_a_review_input_is_left_alone(self, repo_deleting_a_test, tmp_path):
        self._stale(repo_deleting_a_test, tmp_path)
        notes = tmp_path / "notes.md"
        notes.write_text("my notes\n", encoding="utf-8")
        assert _assemble_with(repo_deleting_a_test, notes).returncode == 1
        assert notes.read_text(encoding="utf-8") == "my notes\n"


class TestTheScriptRunsByItsOwnPath:
    """OS#470: `env python` exits 127 on a machine that has only `python3`."""

    def _direct(self, script: Path, path: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(script), *args],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "PATH": path, "PYTHONPATH": ""},
        )

    def test_it_runs_where_only_python3_is_on_the_path(self, tmp_path):
        (tmp_path / "python3").symlink_to(sys.executable)

        result = self._direct(SCRIPT, str(tmp_path), "--help")

        assert result.returncode == 0, result.stderr
        assert "--previous-verdict" in result.stdout

    @pytest.mark.parametrize("broken", [None, "def f(:\n"])
    def test_a_python_that_cannot_import_the_package_says_so_without_a_traceback(
        self, tmp_path, broken
    ):
        """A module that is missing, and one this Python cannot parse."""
        alone = tmp_path / "scripts" / "review" / SCRIPT.name
        alone.parent.mkdir(parents=True)
        shutil.copy(SCRIPT, alone)
        package = tmp_path / "src" / "oversteward"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        if broken:
            (package / "review_collector.py").write_text(broken, encoding="utf-8")

        result = self._direct(alone, f"{Path(sys.executable).parent}{os.pathsep}/usr/bin")

        assert result.returncode == 2
        assert "cannot import the assembler" in result.stderr
        assert ".venv/bin/python" in result.stderr and "Traceback" not in result.stderr


def test_repeating_the_issue_flag_asks_for_every_issue(repo_deleting_a_test, tmp_path):
    """`gh` is a stub that answers each issue by its own number."""
    stub = tmp_path / "bin" / "gh"
    stub.parent.mkdir()
    stub.write_text(
        '#!/bin/sh\nn="${2##*/}"\nprintf \'{"title": "ask %s", "body": "do %s"}\' "$n" "$n"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    out = tmp_path / "r1.md"

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(repo_deleting_a_test), "--base", "master"]
        + ["--issue", "547", "--issue", "548", "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}"},
    )

    assert result.returncode == 0, result.stderr
    document = out.read_text(encoding="utf-8")
    assert "## issue-547\n" in document and "ask 547\n\ndo 547" in document
    assert "## issue-548\n" in document and "ask 548\n\ndo 548" in document
