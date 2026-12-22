# ABOUTME: Tests for src/oversteward/repo_settings.py — each dispatch target's merge settings.
# ABOUTME: A canned gh reply per repo; a reply without the settings must never read as compliant.

from __future__ import annotations

import pytest

from oversteward.diff import diff_state, exit_code, format_report
from oversteward.intake.github import GhError
from oversteward.repo_settings import RepoSettings, gather_repo_settings, read_repo_settings

URL = "https://github.com/o/demo.git"
ON = {"delete_branch_on_merge": True, "allow_auto_merge": False}


def _surface(rows):
    findings = diff_state({"contexts": []}, settings_rows=rows)
    return [f for f in findings if f["surface"] == "repo-settings"]


def _severities(rows):
    return [(f["severity"], f["context"]) for f in _surface(rows) if f["severity"] != "info"]


class TestRead:
    def test_both_settings_are_read_from_the_repo_the_registry_names(self):
        calls = []

        def run(args):
            calls.append(args)
            return {"delete_branch_on_merge": True, "allow_auto_merge": False}

        assert read_repo_settings("demo", URL, run=run) == RepoSettings("demo", True, False)
        assert calls == [["api", "repos/o/demo"]]

    @pytest.mark.parametrize(
        "reply",
        [
            {},
            [],
            None,
            {"allow_auto_merge": True},
            {"delete_branch_on_merge": True},
            {"delete_branch_on_merge": None, "allow_auto_merge": None},
            {"delete_branch_on_merge": "false", "allow_auto_merge": False},
        ],
    )
    def test_a_reply_without_the_settings_is_unreadable(self, reply):
        row = read_repo_settings("demo", URL, run=lambda args: reply)
        assert row.unreadable == "GitHub's reply for o/demo carries no merge settings"

    @pytest.mark.parametrize("failure", [GhError("HTTP 502"), OSError("no gh"), ValueError("not JSON")])
    def test_a_failed_read_is_unreadable_and_names_why(self, failure):
        def run(args):
            raise failure

        row = read_repo_settings("demo", URL, run=run)
        assert row.unreadable == f"settings of o/demo not read: {failure}"

    @pytest.mark.parametrize("url", [None, "", "https://example.com/o/demo", "https://github.com/o"])
    def test_a_context_with_no_github_repo_is_unreadable_and_asks_nothing(self, url):
        def run(args):
            raise AssertionError("asked GitHub about a repo the registry does not name")

        assert "names no GitHub repo" in read_repo_settings("demo", url, run=run).unreadable

    def test_only_dispatch_targets_are_read(self):
        registry = {
            "contexts": [
                {"id": "in", "repo": URL, "dispatch_target": True},
                {"id": "unmarked", "repo": URL},
                {"id": "off", "repo": URL, "dispatch_target": False},
            ]
        }
        rows = gather_repo_settings(registry, run=lambda args: ON)
        assert [row.context_id for row in rows] == ["in"]


class TestFindings:
    def test_the_setting_off_is_drift_naming_the_repo(self):
        rows = [RepoSettings("good", True, False), RepoSettings("bad", False, False)]
        assert _severities(rows) == [("drift", "bad")]
        assert "delete_branch_on_merge is off" in _surface(rows)[0]["message"]
        assert exit_code(_surface(rows)) == 1

    def test_all_on_is_clean_and_names_the_count_and_the_auto_merge_repos(self):
        rows = [RepoSettings("a", True, False), RepoSettings("b", True, True)]
        (info,) = _surface(rows)
        assert info["severity"] == "info"
        assert info["message"] == (
            "read 2 of 2 dispatch targets: delete_branch_on_merge on in 2; allow_auto_merge on: b"
        )
        assert exit_code([info]) == 0

    def test_an_unread_repo_is_could_not_read_never_clean(self):
        findings = _surface([RepoSettings("a", True, False), RepoSettings("b", unreadable="HTTP 502")])
        assert [(f["severity"], f["context"], f["message"]) for f in findings if f["context"]] == [
            ("unreadable", "b", "HTTP 502")
        ]
        assert "read 1 of 2" in findings[-1]["message"]
        assert exit_code(findings) == 2
        assert not any("In lockstep" in line for line in format_report(findings))

    def test_reading_no_repo_at_all_is_could_not_read(self):
        assert _severities([]) == [("unreadable", None)]

    def test_no_rows_supplied_means_the_audit_did_not_run(self):
        assert _surface(None) == []
