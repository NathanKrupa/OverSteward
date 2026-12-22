# ABOUTME: Tests for review_input — the deterministic assembly of the adversarial reviewer's inputs.
# ABOUTME: The author agent must not be able to curate what the reviewer sees, so assembly is code.

from __future__ import annotations

import json

import pytest

from oversteward.review_input import (
    AFTER_A_PASSING_VERDICT,
    COULD_NOT_LOOK,
    DELETION_LIST_UNREADABLE,
    EXIT_COULD_NOT_LOOK,
    EXIT_OK,
    GAUDI_SECTION,
    PREVIOUS_VERDICT_SECTION,
    PUBLIC_REPO_RULE,
    SECTION_ORDER,
    TEST_FILES_SECTION,
    VISIBILITY_UNREAD,
    AssembledInput,
    CouldNotLookError,
    UnusableInputError,
    RoundCapError,
    Section,
    assemble,
    derive_round,
    exit_code_for,
    is_test_path,
    ledger_line,
    render,
    reviewed_branch,
)


#: The fake's default: a clean report, in gaudi 0.3.0's shape, for every file asked about.
_CLEAN_GAUDI = object()

#: What gaudi 0.3.0 on Python < 3.14 says about a PEP 758 `except A, B:` (AG PR #2335).
PEP758_SKIP = "syntax error at line 4: multiple exception types must be parenthesized"


def _gaudi_report(skips: dict[str, list[str]]) -> str:
    """The collector's merged report: one gaudi 0.3.0 JSON document per file, keyed by path."""
    return json.dumps(
        {
            path: {
                "version": "0.3.0",
                "findings": [],
                "skipped": [{"file": path.rsplit("/", 1)[-1], "reason": r} for r in reasons],
                "pack_errors": [],
                "examined": True,
            }
            for path, reasons in skips.items()
        }
    )


def _clean_report_except(path: str, **fields) -> str:
    """A clean one-file report with ``fields`` overridden; None removes the key.

    Each negative fixture breaks exactly one conjunct, so a mutant that deletes
    another conjunct cannot be what turns the section unmeasured.
    """
    file_report = json.loads(_gaudi_report({path: []}))[path]
    for key, value in fields.items():
        if value is None:
            file_report.pop(key, None)
        else:
            file_report[key] = value
    return json.dumps({path: file_report})


class _Collector:
    """A scripted stand-in for the git/gh/gaudi probes assembly depends on.

    Every probe is injected, so a test states exactly what the outside world
    answered — including "it refused", which is the case the gate exists for.
    """

    def __init__(
        self,
        *,
        diff: str | None = "diff --git a/x.py b/x.py\n",
        changed: list[str] | None = None,
        deleted: list[str] | None = (),
        issue: str | None = "the issue body",
        file_bodies: dict[str, str] | None = None,
        base_bodies: dict[str, str] | None = None,
        claude_md: str | None = "# CLAUDE.md\n",
        gaudi: str | None | object = _CLEAN_GAUDI,
        visibility: str | None = "public",
    ) -> None:
        self._diff = diff
        # `visibility=None` is "GitHub did not answer", which must never be
        # rendered the way an answer of "private" is.
        self._visibility = visibility
        self.visibility_calls: list[str] = []
        self._changed = ["src/x.py", "tests/test_x.py"] if changed is None else changed
        # `deleted=None` is "the deletion list could not be read", which is a
        # different state from "nothing was deleted" and must stay expressible.
        self._deleted = None if deleted is None else list(deleted)
        self._issue = issue
        # An explicitly empty mapping means "no file is readable" — a real
        # case — so it must not fall through to the default body.
        self._file_bodies = (
            {"tests/test_x.py": "def test_x():\n    assert True\n"}
            if file_bodies is None
            else file_bodies
        )
        self._base_bodies = base_bodies or {}
        self._claude_md = claude_md
        self._gaudi = gaudi
        self.gaudi_calls: list[list[str]] = []
        self.diff_calls: list[str] = []
        self.delta_calls: list[tuple[str, str]] = []
        self.changed_files_calls: list[str] = []
        self.deleted_files_calls: list[str] = []
        self.base_text_calls: list[str] = []

    def merge_base(self, base: str) -> str | None:
        return "f00dbase"

    def remote_branches_at_head(self) -> list[str] | None:
        raise AssertionError("assemble() never asks for the branch")

    local_branches_at_head = remote_branches_at_head

    def branch(self) -> str | None:
        return "feat/x"

    def diff(self, base: str) -> str | None:
        self.diff_calls.append(base)
        return self._diff

    def delta(self, since: str, base: str) -> str | None:
        self.delta_calls.append((since, base))
        return self._diff

    def changed_files(self, base: str) -> list[str] | None:
        self.changed_files_calls.append(base)
        return self._changed

    def deleted_files(self, base: str) -> list[str] | None:
        self.deleted_files_calls.append(base)
        return None if self._deleted is None else list(self._deleted)

    def issue_body(self, repo: str, number: int) -> str | None:
        return self._issue(number) if callable(self._issue) else self._issue

    def file_text(self, relpath: str) -> str | None:
        return self._file_bodies.get(relpath)

    def file_text_at_base(self, base: str, relpath: str) -> str | None:
        self.base_text_calls.append(base)
        return self._base_bodies.get(relpath)

    def claude_md(self) -> str | None:
        return self._claude_md

    def gaudi_json(self, relpaths: list[str]) -> str | None:
        self.gaudi_calls.append(list(relpaths))
        if self._gaudi is _CLEAN_GAUDI:
            return _gaudi_report({path: [] for path in relpaths})
        return self._gaudi

    def gaudi_used(self) -> str:
        return "gaudi 0.3.0 at `/venv/bin/gaudi`: the reviewed checkout's own."

    def repo_visibility(self, repo: str) -> str | None:
        self.visibility_calls.append(repo)
        return self._visibility


def _assemble(**kwargs) -> AssembledInput:
    collector = kwargs.pop("collector", None) or _Collector()
    params = {"base": "origin/master", "repo": "NathanKrupa/OverSteward", "issues": (428,)}
    params.update(kwargs)
    return assemble(collector, **params)


class TestAssembleGathersEveryInput:
    def test_the_diff_issue_tests_doctrine_and_gaudi_report_are_all_present(self):
        result = _assemble()
        names = [section.name for section in result.sections]
        assert names == list(SECTION_ORDER)

    def test_every_section_is_measured_when_every_probe_answers(self):
        assert all(section.measured for section in _assemble().sections)
        assert exit_code_for(_assemble()) == EXIT_OK

    def test_changed_test_files_are_included_whole_not_as_diff_hunks(self):
        result = _assemble()
        tests_section = next(s for s in result.sections if s.name == "changed-test-files")
        assert "def test_x():" in tests_section.body

    def test_a_diff_touching_no_test_file_says_so_rather_than_going_silent(self):
        result = _assemble(collector=_Collector(changed=["src/x.py"]))
        tests_section = next(s for s in result.sections if s.name == "changed-test-files")
        assert tests_section.measured
        assert "no test files" in tests_section.body.lower()


#: The deleted module's test function, asserted on from several angles.
DELETED_TEST_NAME = "test_a_blocked_url_never_reaches_httpx"


def _deleting_collector(**overrides) -> _Collector:
    """A diff that deletes a test module — the GS `b14cb9b4` shape, and the flagship case.

    The deleted test is precisely the reviewable material: it is the thing that
    could have failed, and the diff removed it.
    """
    params = {
        "changed": ["src/safe_http.py", "tests/test_safe_http.py"],
        "deleted": ["tests/test_safe_http.py"],
        "file_bodies": {},
        "base_bodies": {
            "tests/test_safe_http.py": "def test_a_blocked_url_never_reaches_httpx():\n    ...\n"
        },
    }
    params.update(overrides)
    return _Collector(**params)


class TestADeletedFileIsReviewableNotUnmeasurable:
    def test_the_deleted_test_is_rendered_from_its_base_version(self):
        result = _assemble(collector=_deleting_collector())
        section = next(s for s in result.sections if s.name == "changed-test-files")
        assert DELETED_TEST_NAME in section.body

    def test_the_section_is_measured_because_the_content_was_actually_obtained(self):
        result = _assemble(collector=_deleting_collector())
        section = next(s for s in result.sections if s.name == "changed-test-files")
        assert section.measured

    def test_the_base_version_is_labelled_deleted_never_passed_off_as_current(self):
        result = _assemble(collector=_deleting_collector())
        section = next(s for s in result.sections if s.name == "changed-test-files")
        assert "DELETED BY THIS DIFF" in section.body

    def test_a_diff_that_deletes_a_test_assembles_a_fully_measured_input(self):
        result = _assemble(collector=_deleting_collector())
        assert result.unmeasured == ()
        assert exit_code_for(result) == EXIT_OK

    def test_the_deleted_content_survives_into_the_rendered_document(self):
        # The section body is only worth gathering if it reaches the reviewer;
        # a body discarded at render time is the same as never reading it.
        text = render(_assemble(collector=_deleting_collector()))
        assert DELETED_TEST_NAME in text
        assert COULD_NOT_LOOK not in text

    def test_gaudi_reads_the_files_that_still_exist_and_skips_the_deleted_one(self):
        collector = _deleting_collector()
        result = _assemble(collector=collector)
        assert collector.gaudi_calls == [["src/safe_http.py"]]
        section = next(s for s in result.sections if s.name == "gaudi-warn")
        assert section.measured

    def test_a_deleted_python_file_is_recorded_as_skipped_by_design(self):
        result = _assemble(collector=_deleting_collector())
        section = next(s for s in result.sections if s.name == "gaudi-warn")
        assert "tests/test_safe_http.py" in section.body
        assert "skipped" in section.body.lower()

    def test_a_diff_deleting_every_python_file_leaves_gaudi_measured_and_honest(self):
        collector = _deleting_collector(
            changed=["tests/test_safe_http.py"], deleted=["tests/test_safe_http.py"]
        )
        result = _assemble(collector=collector)
        section = next(s for s in result.sections if s.name == "gaudi-warn")
        assert section.measured
        assert collector.gaudi_calls == []
        assert "tests/test_safe_http.py" in section.body


class TestMeasuredStillMeansMeasured:
    """Making deletions readable must not make everything read as measured."""

    def test_a_changed_test_file_that_is_neither_present_nor_deleted_is_unmeasured(self):
        collector = _Collector(changed=["tests/test_x.py"], file_bodies={}, deleted=[])
        result = _assemble(collector=collector)
        section = next(s for s in result.sections if s.name == "changed-test-files")
        assert not section.measured
        assert exit_code_for(result) == EXIT_COULD_NOT_LOOK

    def test_a_deleted_test_whose_base_version_cannot_be_read_is_unmeasured(self):
        collector = _deleting_collector(base_bodies={})
        result = _assemble(collector=collector)
        section = next(s for s in result.sections if s.name == "changed-test-files")
        assert not section.measured
        assert exit_code_for(result) == EXIT_COULD_NOT_LOOK

    def test_an_unreadable_deletion_list_is_not_read_as_nothing_deleted(self):
        # "Could not list the deletions" and "there were none" must not produce
        # the same document: the first cannot tell a gone file from a blind spot.
        collector = _deleting_collector(deleted=None)
        result = _assemble(collector=collector)
        section = next(s for s in result.sections if s.name == "changed-test-files")
        assert not section.measured
        assert exit_code_for(result) == EXIT_COULD_NOT_LOOK

    def test_an_unmeasured_section_is_named_in_the_header_of_a_deleting_diff(self):
        text = render(_assemble(collector=_deleting_collector(base_bodies={})))
        assert "UNMEASURED INPUTS: changed-test-files" in text


class TestAnUnreadableDeletionListNamesItselfRatherThanFoldingAway:
    """`None` and `frozenset()` must not produce the same document (OS#442).

    The third state used to be inert: `_gaudi_section` folded it away with
    `deleted or frozenset()`, and an empty set can never certify a missing
    file as deleted, so the mutation `deleted = frozenset(reported or ())`
    left every test green while the comment beside it claimed the distinction
    was load-bearing. A comment asserting an invariant is part of the security
    surface, so the claim is enforced here instead.
    """

    def test_a_missing_test_file_names_the_unreadable_deletion_list_as_the_reason(self):
        result = _assemble(collector=_deleting_collector(deleted=None))
        section = next(s for s in result.sections if s.name == TEST_FILES_SECTION)
        assert not section.measured
        assert DELETION_LIST_UNREADABLE in section.reason
        assert exit_code_for(result) == EXIT_COULD_NOT_LOOK

    def test_a_readable_deletion_list_never_blames_the_deletion_list(self):
        # The same missing file, but the list was read and did not name it:
        # the blind spot is the file, not the list, and saying otherwise would
        # send the reviewer after the wrong thing.
        collector = _Collector(changed=["tests/test_x.py"], file_bodies={}, deleted=[])
        result = _assemble(collector=collector)
        section = next(s for s in result.sections if s.name == TEST_FILES_SECTION)
        assert not section.measured
        assert DELETION_LIST_UNREADABLE not in section.reason
        assert DELETION_LIST_UNREADABLE not in section.body

    def test_the_reason_reaches_the_reviewer_and_not_only_the_section(self):
        # An unmeasured section renders as COULD NOT LOOK, so a reason held
        # only in the body is a reason the reviewer never sees.
        text = render(_assemble(collector=_deleting_collector(deleted=None)))
        assert DELETION_LIST_UNREADABLE in text

    def test_the_base_version_is_withheld_because_no_deletion_was_established(self):
        # Invariant pin: showing it would present a deletion this run never
        # established as the reviewable act.
        text = render(_assemble(collector=_deleting_collector(deleted=None)))
        assert DELETED_TEST_NAME not in text
        assert "DELETED BY THIS DIFF" not in text

    def test_gaudi_says_the_skip_reason_is_unknowable_rather_than_by_design(self):
        result = _assemble(collector=_deleting_collector(deleted=None))
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        assert DELETION_LIST_UNREADABLE in section.body
        assert "skipped by design" not in section.body.lower()

    def test_gaudi_skips_by_design_only_when_the_list_was_actually_read(self):
        result = _assemble(collector=_deleting_collector())
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        assert "Skipped by design" in section.body
        assert DELETION_LIST_UNREADABLE not in section.body


class TestAFileGaudiSkippedIsUnmeasuredNotClean:
    """A file gaudi could not parse is a file nobody linted (OS#552).

    gaudi 0.3.0 on Python 3.12 cannot parse PEP 758 `except A, B:`. It lists the
    file under `skipped` and exits 0, so on AG PR #2335 the section read as
    measured while two changed files had never been read.
    """

    def _skipping(self) -> _Collector:
        return _Collector(
            changed=["src/money.py", "src/x.py"],
            gaudi=_gaudi_report({"src/money.py": [PEP758_SKIP], "src/x.py": []}),
        )

    def test_a_skipped_file_makes_the_gaudi_section_unmeasured(self):
        result = _assemble(collector=self._skipping())
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        assert not section.measured
        assert exit_code_for(result) == EXIT_COULD_NOT_LOOK

    def test_the_skipped_file_and_gaudis_reason_reach_the_reviewer(self):
        text = render(_assemble(collector=self._skipping()))
        assert "UNMEASURED INPUTS: gaudi-warn" in text
        assert "src/money.py" in text
        assert PEP758_SKIP in text

    def test_the_skipped_file_is_named_with_its_reason_and_the_read_file_is_not(self):
        # Asserted before the embedded report, which carries both paths and the
        # reason anyway: the named list is what tells the reviewer which file.
        result = _assemble(collector=self._skipping())
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        named = section.reason.split("What gaudi did read", 1)[0]
        assert f"src/money.py: {PEP758_SKIP}" in named
        assert "src/x.py" not in named

    def test_a_report_that_does_not_say_what_it_skipped_is_unmeasured(self):
        # Without a `skipped` list there is no telling a clean file from one
        # gaudi never parsed, so the absence must not read as "none skipped".
        report = _clean_report_except("src/x.py", skipped=None)
        result = _assemble(collector=_Collector(changed=["src/x.py"], gaudi=report))
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        assert not section.measured
        assert "src/x.py" in section.reason

    def test_a_rule_pack_that_failed_to_load_is_unmeasured(self):
        # gaudi parsed the file but had no rules to apply: nothing was linted.
        report = _clean_report_except(
            "src/x.py", pack_errors=[{"pack": "python", "error": "ImportError"}]
        )
        result = _assemble(collector=_Collector(changed=["src/x.py"], gaudi=report))
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        assert not section.measured
        assert "ImportError" in section.reason.split("What gaudi did read", 1)[0]

    @pytest.mark.parametrize("examined", [False, None])
    def test_a_file_gaudi_did_not_examine_is_unmeasured(self, examined):
        report = _clean_report_except("src/x.py", examined=examined)
        result = _assemble(collector=_Collector(changed=["src/x.py"], gaudi=report))
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        assert not section.measured
        assert "src/x.py" in section.reason

    def test_a_file_missing_from_the_report_is_unmeasured(self):
        report = _gaudi_report({"src/x.py": []})
        collector = _Collector(changed=["src/money.py", "src/x.py"], gaudi=report)
        result = _assemble(collector=collector)
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        assert not section.measured
        assert "src/money.py" in section.reason

    def test_a_report_that_is_not_json_is_unmeasured(self):
        result = _assemble(collector=_Collector(gaudi="usage: gaudi check [OPTIONS]"))
        section = next(s for s in result.sections if s.name == GAUDI_SECTION)
        assert not section.measured

    def test_a_report_with_every_file_parsed_stays_measured(self):
        report = _gaudi_report({"src/money.py": [], "src/x.py": []})
        collector = _Collector(changed=["src/money.py", "src/x.py"], gaudi=report)
        section = next(
            s for s in _assemble(collector=collector).sections if s.name == GAUDI_SECTION
        )
        assert section.measured


class TestAssemblyIsDeterministic:
    def test_two_runs_over_the_same_inputs_render_byte_identical(self):
        assert render(_assemble()) == render(_assemble())

    def test_changed_files_are_sorted_regardless_of_probe_order(self):
        # The bodies must be readable, or both renders collapse to COULD NOT
        # LOOK and the comparison passes without ever exercising the ordering.
        bodies = {
            "tests/test_a.py": "def test_a(): ...\n",
            "tests/test_b.py": "def test_b(): ...\n",
        }
        forward = _assemble(
            collector=_Collector(changed=["tests/test_b.py", "tests/test_a.py"], file_bodies=bodies)
        )
        backward = _assemble(
            collector=_Collector(changed=["tests/test_a.py", "tests/test_b.py"], file_bodies=bodies)
        )
        assert "test_a" in render(forward)
        assert render(forward) == render(backward)


class TestCouldNotLookNeverReadsAsMeasured:
    @pytest.mark.parametrize(
        ("kwarg", "section_name"),
        [
            ("issue", "issue"),
            ("claude_md", "repo-doctrine"),
            ("gaudi", "gaudi-warn"),
        ],
    )
    def test_an_unavailable_probe_marks_its_section_unmeasured(self, kwarg, section_name):
        result = _assemble(collector=_Collector(**{kwarg: None}))
        section = next(s for s in result.sections if s.name == section_name)
        assert not section.measured
        assert "COULD NOT LOOK" in section.body

    @pytest.mark.parametrize("kwarg", ["issue", "claude_md", "gaudi"])
    def test_an_unavailable_probe_exits_two_not_zero(self, kwarg):
        result = _assemble(collector=_Collector(**{kwarg: None}))
        assert exit_code_for(result) == EXIT_COULD_NOT_LOOK

    def test_a_missing_diff_is_fatal_because_there_is_nothing_to_review(self):
        with pytest.raises(CouldNotLookError):
            _assemble(collector=_Collector(diff=None))

    def test_an_empty_diff_is_fatal_rather_than_an_empty_review(self):
        with pytest.raises(CouldNotLookError):
            _assemble(collector=_Collector(diff="   \n"))

    def test_omitting_the_issue_requires_an_explicit_decision(self):
        result = _assemble(issues=(), no_issue=True)
        section = next(s for s in result.sections if s.name == "issue")
        assert section.measured
        assert "no issue" in section.body.lower()

    def test_omitting_the_issue_without_saying_so_is_refused(self):
        with pytest.raises(CouldNotLookError):
            _assemble(issues=())


class TestAChangeClosingSeveralIssues:
    """OS#549: the reviewer judges each half of the diff against its own acceptance."""

    def _two(self, answers: dict[int, str | None]) -> AssembledInput:
        return _assemble(collector=_Collector(issue=answers.get), issues=(547, 548))

    def test_each_issue_has_its_own_section_with_its_own_body(self):
        sections = {s.name: s.body for s in self._two({547: "first ask", 548: "second"}).sections}
        assert "first ask" in sections["issue-547"] and "second" not in sections["issue-547"]
        assert "second" in sections["issue-548"] and "#548" in sections["issue-548"]

    def test_the_header_lists_both_sections_in_the_order_given(self):
        header = _header(render(self._two({547: "a", 548: "b"})))
        assert "sections: diff, issue-547, issue-548, changed-test-files," in header

    def test_one_unreadable_issue_is_named_and_the_other_stays_measured(self):
        assembled = self._two({547: "a", 548: None})
        assert assembled.unmeasured == ("issue-548",)
        assert exit_code_for(assembled) == EXIT_COULD_NOT_LOOK

    def test_the_same_issue_twice_is_one_issue(self):
        assert render(_assemble(issues=(428, 428))) == render(_assemble(issues=(428,)))

    def test_one_issue_keeps_the_section_name_it_always_had(self):
        assembled = _assemble(issues=(428,))
        assert tuple(s.name for s in assembled.sections) == SECTION_ORDER


class _Refs:
    """What git answers about HEAD's branch: its own, the remote's tips, the local tips."""

    def __init__(self, own=None, tips=(), local=()):
        self._own, self._tips, self._local = own, tips, local

    def branch(self):
        return self._own

    def remote_branches_at_head(self):
        return None if self._tips is None else list(self._tips)

    def local_branches_at_head(self):
        return None if self._local is None else list(self._local)


class TestTheRoundCountBelongsToANamedBranch:
    """OS#483: a detached checkout resolves its branch from the remote or refuses."""

    @pytest.mark.parametrize(
        ("refs", "branch"),
        [
            (_Refs(own="feat/x", tips=("feat/y",)), "feat/x"),
            (_Refs(tips=("feat/x",)), "feat/x"),
            (_Refs(tips=("feat/x",), local=("feat/x",)), "feat/x"),
        ],
    )
    def test_the_one_branch_that_fits_is_named(self, refs, branch):
        assert reviewed_branch(refs) == branch

    @pytest.mark.parametrize(
        ("refs", "found"),
        [
            (_Refs(), "none"),
            (_Refs(local=("a",)), "none"),
            (_Refs(tips=None), "could not be read"),
            (_Refs(tips=("a",), local=None), "could not be read"),
            (_Refs(tips=("a", "b")), "a, b"),
            (_Refs(tips=("child",), local=("a",)), r"child \(local: a\)"),
        ],
    )
    def test_none_or_several_is_a_refusal_that_names_them(self, refs, found):
        with pytest.raises(UnusableInputError, match=f"detached.*tip is this commit: {found};"):
            reviewed_branch(refs)


class TestRenderedDocumentIsSelfDescribing:
    def test_every_section_is_delimited_so_the_reviewer_cannot_confuse_them(self):
        text = render(_assemble())
        for name in ("diff", "issue", "changed-test-files", "repo-doctrine", "gaudi-warn"):
            assert f"<!-- review-input:{name} -->" in text

    def test_the_header_states_the_base_and_repo_the_diff_was_taken_against(self):
        text = render(_assemble())
        assert "origin/master" in text
        assert "NathanKrupa/OverSteward" in text

    def test_an_unmeasured_section_is_flagged_in_the_header_not_only_inline(self):
        text = render(_assemble(collector=_Collector(gaudi=None)))
        assert "UNMEASURED INPUTS: gaudi-warn" in text


class TestIsTestPath:
    @pytest.mark.parametrize(
        "path",
        ["tests/test_x.py", "tests/dev/test_y.py", "src/pkg/tests/test_z.py", "test_top.py"],
    )
    def test_recognises_a_test_module(self, path):
        assert is_test_path(path)

    @pytest.mark.parametrize("path", ["src/pkg/latest.py", "docs/testing.md", "src/x.py"])
    def test_does_not_claim_a_non_test_module(self, path):
        assert not is_test_path(path)

    def test_conftest_counts_because_it_carries_the_fixtures_a_test_leans_on(self):
        assert is_test_path("tests/conftest.py")


class TestSection:
    def test_a_section_body_is_never_empty_so_a_blank_never_reads_as_absent(self):
        section = Section(name="issue", body="", measured=True)
        assert section.rendered_body.strip()

    def test_an_unmeasured_section_states_its_reason_beside_could_not_look(self):
        # "This input is missing" and "this input is missing because the
        # deletion list could not be read" are different findings; only the
        # second is actionable.
        section = Section(name="x", body="", measured=False, reason="gaudi is not installed")
        assert COULD_NOT_LOOK in section.rendered_body
        assert "gaudi is not installed" in section.rendered_body

    def test_an_unmeasured_section_renders_could_not_look_even_carrying_a_body(self):
        # An unmeasured section can hold real text — the readable half of a
        # partly-unreadable file list. `measured` is the authority on whether
        # the reviewer may trust it, so the body must not be rendered as if it
        # were the whole answer.
        section = Section(name="changed-test-files", body="def test_x(): ...", measured=False)
        assert section.rendered_body == COULD_NOT_LOOK


_BLOCK_VERDICT = (
    "```reviewer-verdict\nverdict: BLOCK\nfindings: 2\ntokens: 1\n```\n"
    "1. [hole] x — y\n2. [pin] z — w\n"
)
_PASS_VERDICT = "```reviewer-verdict\nverdict: PASS\nfindings: 0\ntokens: 1\n```\n"


class TestARoundIsBookkeptNotAssumed:
    """The loop's economy (a delta re-review, a round cap) lives in the input's header."""

    def test_round_one_reads_the_whole_change_and_says_so(self):
        rendered = render(_assemble())

        assert "round: 1 of 3" in rendered
        assert "since: (none — the diff below is the whole change from base)" in rendered
        assert "Round 1 — there is no previous verdict." in rendered

    def test_a_re_review_diffs_only_since_the_reviewed_commit(self):
        collector = _Collector()

        assembled = _assemble(
            collector=collector, round_number=2, since="abc123", previous_verdict=_BLOCK_VERDICT
        )

        assert collector.delta_calls == [("abc123", "origin/master")]
        assert collector.diff_calls == [], "the whole-change diff is not the re-review's"
        assert "since: abc123" in render(assembled)

    def test_the_test_files_still_span_the_whole_branch_on_a_re_review(self):
        collector = _Collector()

        _assemble(
            collector=collector, round_number=2, since="abc123", previous_verdict=_BLOCK_VERDICT
        )

        assert collector.changed_files_calls == ["origin/master"], (
            "the changed-file list is taken from the branch base, not the re-review point"
        )
        assert collector.deleted_files_calls == ["origin/master"]

    def test_a_deleted_test_on_a_re_review_is_read_at_the_branch_base(self):
        collector = _Collector(
            changed=["tests/test_gone.py"],
            deleted=["tests/test_gone.py"],
            file_bodies={},
            base_bodies={"tests/test_gone.py": "def test_gone():\n    assert True\n"},
        )

        _assemble(
            collector=collector, round_number=2, since="abc123", previous_verdict=_BLOCK_VERDICT
        )

        assert collector.base_text_calls == ["origin/master"], (
            "a deleted test's base version comes from the branch base on a re-review too"
        )

    def test_the_previous_verdict_reaches_the_reviewer(self):
        rendered = render(_assemble(round_number=2, previous_verdict=_BLOCK_VERDICT))

        assert "## previous-verdict" in rendered
        assert "verdict: BLOCK\nfindings: 2" in rendered

    def test_a_previous_verdict_that_is_not_a_verdict_block_is_refused(self):
        with pytest.raises(CouldNotLookError, match="not a reviewer verdict"):
            _assemble(round_number=2, previous_verdict="The reviewer said it looked fine.")

    def test_a_previous_pass_without_the_reviewed_sha_is_refused(self):
        with pytest.raises(CouldNotLookError, match="needs --since <the sha that round reviewed>"):
            _assemble(round_number=2, previous_verdict=_PASS_VERDICT)

    def test_an_override_where_no_cap_is_in_play_is_refused(self):
        with pytest.raises(CouldNotLookError, match="cap is not in play"):
            _assemble(cap_override="no cap in play")

    def test_a_re_review_without_the_previous_verdict_is_refused(self):
        with pytest.raises(CouldNotLookError, match="needs --previous-verdict"):
            _assemble(round_number=2)

    def test_a_first_round_refuses_a_since_point(self):
        with pytest.raises(CouldNotLookError, match="round 1 reads the whole change"):
            _assemble(since="abc123")

    def test_a_previous_verdict_on_round_one_is_refused(self):
        with pytest.raises(CouldNotLookError, match="round 1 takes no --previous-verdict"):
            _assemble(previous_verdict=_BLOCK_VERDICT)

    def test_the_fourth_round_is_refused(self):
        with pytest.raises(RoundCapError, match="exceeds the 3-round cap"):
            _assemble(round_number=4, previous_verdict=_BLOCK_VERDICT)

    def test_the_cap_can_be_overridden_only_with_a_recorded_reason(self):
        with pytest.raises(RoundCapError):
            _assemble(round_number=4, previous_verdict=_BLOCK_VERDICT, cap_override="   ")

        rendered = render(
            _assemble(
                round_number=4, previous_verdict=_BLOCK_VERDICT, cap_override="Nathan: one more"
            )
        )

        assert "round: 4 of 3" in rendered
        assert "CAP OVERRIDDEN: Nathan: one more" in rendered

    def test_the_previous_verdict_section_keeps_the_fixed_order_last(self):
        assembled = _assemble()

        assert [section.name for section in assembled.sections] == list(SECTION_ORDER)
        assert SECTION_ORDER[-1] == PREVIOUS_VERDICT_SECTION


class TestAPreviousVerdictCarriesItsFindings:
    """OS#531: a re-review handed a count and no list has nothing to verify."""

    FENCE_ONLY = "```reviewer-verdict\nverdict: BLOCK\nfindings: 3\ntokens: 1\n```\n"

    @pytest.mark.parametrize(
        ("listed", "count"),
        [
            ("", 0),
            ("1. [hole] x\n2. [pin] y\n", 2),
            ("1. Ran the suite.\n2. Ran the mutants.\n3. Tore the copy down.\n", 0),
        ],
    )
    def test_fewer_findings_than_the_fence_claims_is_refused_by_name(self, listed, count):
        with pytest.raises(
            UnusableInputError, match=rf"claims findings: 3 but lists {count} numbered"
        ):
            _assemble(round_number=2, previous_verdict=self.FENCE_ONLY + listed)

    def test_a_passing_verdict_is_held_to_its_count_too(self):
        fence = self.FENCE_ONLY.replace("BLOCK", "PASS-WITH-FINDINGS")
        with pytest.raises(UnusableInputError, match="lists 0 numbered"):
            _assemble(round_number=2, since="abc123", previous_verdict=fence)

    def test_the_whole_list_assembles_and_reaches_the_reviewer(self):
        listed = "1. [hole] first\n2. [pin] second\n3. [doc] third\n"
        rendered = render(_assemble(round_number=2, previous_verdict=self.FENCE_ONLY + listed))
        assert listed in rendered

    def test_more_entries_than_the_count_is_not_a_missing_list(self):
        listed = "".join(f"{n}. [pin] x\n" for n in range(1, 5))
        assert _assemble(round_number=2, previous_verdict=self.FENCE_ONLY + listed)


class TestAnEmptySectionIsItsOwnState:
    """OS#531: "the file is blank" is neither measured nor could-not-look."""

    def test_a_blank_input_is_not_reported_as_measured(self):
        document = render(_assemble(collector=_Collector(claude_md=" \n")))
        header = _header(document)
        assert "EMPTY INPUTS: repo-doctrine" in header
        assert "Every input above was measured." not in header
        assert "UNMEASURED INPUTS" not in header

    def test_a_blank_input_exits_two(self):
        assembled = _assemble(collector=_Collector(claude_md=""))
        assert assembled.empty == ("repo-doctrine",)
        assert assembled.unmeasured == ()
        assert exit_code_for(assembled) == EXIT_COULD_NOT_LOOK

    def test_an_unavailable_input_is_unmeasured_and_not_also_empty(self):
        assembled = _assemble(collector=_Collector(claude_md=None))
        assert assembled.empty == ()
        assert assembled.unmeasured == ("repo-doctrine",)

    def test_a_section_nothing_measured_is_never_called_empty(self):
        assert not Section(name="x", body="", measured=False).empty
        assert Section(name="x", body="", measured=True).empty

    def test_a_full_assembly_has_no_empty_section(self):
        assert _assemble().empty == ()


_PASS_WITH_FINDINGS_VERDICT = (
    "```reviewer-verdict\nverdict: PASS-WITH-FINDINGS\nfindings: 1\ntokens: 1\n```\n"
    "1. [defect] x — y\n"
)


class TestACommitAfterAPassingVerdictGetsADeltaRound:
    """OS#564: a commit the post-review full gate forces is reviewed, on the delta.

    A `PASS` or `PASS-WITH-FINDINGS` certifies the SHA it read. A commit after
    it that the verdict did not ask for — a fix the one full `make verify`
    forced — is reviewed in a delta round that counts against the cap, rather
    than disclosed in the PR body where no gate reads it.
    """

    @pytest.mark.parametrize("verdict", [_PASS_VERDICT, _PASS_WITH_FINDINGS_VERDICT])
    def test_a_passing_verdict_with_the_reviewed_sha_assembles_a_delta_round(self, verdict):
        collector = _Collector()

        rendered = render(
            _assemble(collector=collector, round_number=2, since="abc123", previous_verdict=verdict)
        )

        assert collector.delta_calls == [("abc123", "origin/master")]
        assert collector.diff_calls == [], "the delta round reads only the new commits"
        assert "round: 2 of 3" in rendered and "since: abc123" in rendered
        assert verdict in rendered, "the passing verdict reaches the reviewer verbatim"

    @pytest.mark.parametrize("verdict", [_PASS_VERDICT, _PASS_WITH_FINDINGS_VERDICT])
    def test_the_reviewer_is_told_the_delta_follows_a_passing_verdict(self, verdict):
        rendered = render(_assemble(round_number=2, since="abc123", previous_verdict=verdict))

        assert AFTER_A_PASSING_VERDICT in rendered

    def test_a_delta_round_after_a_block_carries_no_passing_verdict_preface(self):
        rendered = render(_assemble(round_number=2, since="abc123", previous_verdict=_BLOCK_VERDICT))

        assert AFTER_A_PASSING_VERDICT not in rendered

    def test_a_passing_verdict_without_the_reviewed_sha_is_refused(self):
        with pytest.raises(CouldNotLookError, match="needs --since <the sha that round reviewed>"):
            _assemble(round_number=2, previous_verdict=_PASS_WITH_FINDINGS_VERDICT)

    def test_a_blank_since_after_a_passing_verdict_is_refused(self):
        with pytest.raises(CouldNotLookError, match="needs --since <the sha that round reviewed>"):
            _assemble(round_number=2, since="  ", previous_verdict=_PASS_VERDICT)

    def test_a_malformed_verdict_is_refused_even_with_the_reviewed_sha(self):
        inconsistent = "```reviewer-verdict\nverdict: PASS\nfindings: 2\ntokens: 1\n```\n"

        with pytest.raises(CouldNotLookError, match="not a reviewer verdict"):
            _assemble(round_number=2, since="abc123", previous_verdict=inconsistent)

    def test_a_delta_round_after_a_pass_with_nothing_new_is_refused(self):
        with pytest.raises(CouldNotLookError, match="is empty"):
            _assemble(
                collector=_Collector(diff=""),
                round_number=2,
                since="abc123",
                previous_verdict=_PASS_VERDICT,
            )

    def test_a_delta_round_after_a_pass_counts_against_the_cap(self):
        with pytest.raises(RoundCapError, match="exceeds the 3-round cap"):
            _assemble(round_number=4, since="abc123", previous_verdict=_PASS_VERDICT)


class TestTheRoundIsDerivedFromTheLedgerNotDeclared:
    """Dropping --round cannot turn a fourth round into a first: the ledger counts."""

    L1 = "round=1 branch=feat/x base=origin/master base_sha=aaa since=-\n"
    L2 = "round=2 branch=feat/x base=origin/master base_sha=aaa since=abc\n"
    L3 = "round=3 branch=feat/x base=origin/master base_sha=aaa since=def\n"

    def test_no_ledger_is_round_one(self):
        assert derive_round(None, None, branch="feat/x") == 1
        assert derive_round("", 1, branch="feat/x") == 1

    def test_the_next_round_is_one_more_than_the_ledger_holds(self):
        assert derive_round(self.L1 + self.L2, None, branch="feat/x") == 3
        assert derive_round(self.L1 + self.L2, 3, branch="feat/x") == 3

    def test_the_count_belongs_to_the_branch(self):
        """A new change on a new branch in the same checkout starts at round 1."""
        assert derive_round(self.L1 + self.L2 + self.L3, None, branch="feat/y") == 1
        assert derive_round(self.L1 + self.L2 + self.L3, None, branch="feat/x") == 4

    def test_a_line_with_no_branch_recorded_counts_for_every_branch(self):
        legacy = "round=1 since=-\n"

        assert derive_round(legacy + self.L1, None, branch="feat/x") == 3
        assert derive_round(legacy, None, branch="feat/y") == 2

    def test_a_declared_round_that_disagrees_with_the_ledger_is_refused(self):
        with pytest.raises(CouldNotLookError, match="already built"):
            derive_round(self.L1 + self.L2 + self.L3, 1, branch="feat/x")

    def test_a_corrupt_ledger_line_is_a_refusal_not_a_traceback(self):
        with pytest.raises(CouldNotLookError, match="cannot read"):
            derive_round(self.L1 + "round=two base=origin/master\n", None)
        with pytest.raises(CouldNotLookError, match="cannot read"):
            derive_round("garbage with no fields\n", None)

    def test_an_override_line_counts_as_a_round_and_is_marked(self):
        ledger = self.L1 + self.L2 + self.L3
        ledger += "round=4 branch=feat/x base=origin/master base_sha=aaa since=x override\n"

        assert derive_round(ledger, None, branch="feat/x") == 5

    def test_the_ledger_line_records_what_reconstructs_the_count(self):
        assert (
            ledger_line(2, "abc123", branch="feat/x", base_ref="origin/master", base_sha="aaa")
            == "round=2 branch=feat/x base=origin/master base_sha=aaa since=abc123"
        )
        assert (
            ledger_line(
                4, "def", branch="feat/x", base_ref="origin/master", base_sha="aaa", override="N"
            )
            == "round=4 branch=feat/x base=origin/master base_sha=aaa since=def override"
        )


def _header(document: str) -> str:
    """The rendered header: everything before the first section marker."""
    return document.split("<!-- review-input:", 1)[0]


class TestTheInputIsStampedWithWhetherTheRepoIsPublic:
    """OS#765: the reviewer's narrative can reach a public PR body, so the input says when.

    The reviewer can read private repos' issues. Whether its narrative may
    restate one depends on where the narrative is pasted, and that is a fact
    about the reviewed repo that GitHub holds — so the assembler reads it and
    stamps it, and the brief's rule is triggered by data rather than memory.
    """

    def test_the_visibility_is_read_for_the_repo_under_review(self):
        collector = _Collector()
        _assemble(collector=collector, repo="NathanKrupa/gaudi")
        assert collector.visibility_calls == ["NathanKrupa/gaudi"]

    def test_a_public_repo_is_stamped_public_and_carries_the_rule(self):
        header = _header(render(_assemble(collector=_Collector(visibility="public"))))
        assert "visibility: public" in header
        assert PUBLIC_REPO_RULE in header

    def test_a_private_repo_is_stamped_private_without_the_rule(self):
        header = _header(render(_assemble(collector=_Collector(visibility="private"))))
        assert "visibility: private" in header
        assert PUBLIC_REPO_RULE not in header

    def test_an_unreadable_visibility_is_treated_as_public(self):
        # The negative fixture: an assembler that reads "could not ask GitHub"
        # as "private" turns the rule off exactly when nobody checked.
        header = _header(render(_assemble(collector=_Collector(visibility=None))))
        assert PUBLIC_REPO_RULE in header
        assert "visibility: private" not in header

    def test_an_unreadable_visibility_says_the_read_failed(self):
        header = _header(render(_assemble(collector=_Collector(visibility=None))))
        assert VISIBILITY_UNREAD in header
        assert "visibility: public" not in header

    def test_unread_public_and_private_render_three_different_headers(self):
        headers = {
            _header(render(_assemble(collector=_Collector(visibility=value))))
            for value in ("public", "private", None)
        }
        assert len(headers) == 3

    @pytest.mark.parametrize("value", ["internal", "PRIVATE", "", "privat"])
    def test_any_answer_but_exactly_private_keeps_the_rule(self, value):
        header = _header(render(_assemble(collector=_Collector(visibility=value))))
        assert PUBLIC_REPO_RULE in header
        assert "visibility: private" not in header

    def test_the_stamp_does_not_change_whether_the_inputs_were_measured(self):
        # The stamp fails closed by applying the stricter rule; the review
        # material itself is unaffected, so the exit code is the sections'.
        assert exit_code_for(_assemble(collector=_Collector(visibility=None))) == EXIT_OK
