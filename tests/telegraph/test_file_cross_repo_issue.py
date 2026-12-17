# ABOUTME: Tests for the cross-repo issue filer — the Telegraph's relay primitive.
# ABOUTME: Pure composition (labels, body, argv, URL parse) + flow with an injected runner.

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def _load_filer():
    """Load the canonical shared script by file path (no install needed)."""
    rel = Path("shared") / "scripts" / "telegraph" / "file_cross_repo_issue.py"
    for parent in Path(__file__).resolve().parents:
        candidate = parent / rel
        if candidate.exists():
            spec = importlib.util.spec_from_file_location("file_cross_repo_issue", candidate)
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise AssertionError(f"could not locate {rel}")


filer = _load_filer()


# --- compose_labels -------------------------------------------------------


def test_compose_labels_adds_provenance_when_source_given():
    assert filer.compose_labels("needs-scoping", "grantspider") == [
        "needs-scoping",
        "agent-finding",
        "from:grantspider",
    ]


def test_compose_labels_omits_provenance_without_source():
    assert filer.compose_labels("needs-scoping", None) == ["needs-scoping", "agent-finding"]


def test_compose_labels_marks_an_agent_filing_by_default():
    """OS#613: every agent filing carries agent-finding; forgetting a flag must not drop it."""
    assert "agent-finding" in filer.compose_labels("ready-for-agent", None)


def test_compose_labels_omits_agent_finding_only_when_told_nathan_filed_it():
    assert filer.compose_labels("ready-for-agent", None, agent_finding=False) == [
        "ready-for-agent"
    ]


def test_compose_labels_rejects_empty_primary_label():
    with pytest.raises(ValueError):
        filer.compose_labels("", "grantspider")


# --- compose_body ---------------------------------------------------------


def test_compose_body_appends_provenance_footer():
    out = filer.compose_body(
        "Need a funder_ein column.",
        "grantspider",
        "https://github.com/NathanKrupa/grantspider/issues/170",
    )
    assert out.startswith("Need a funder_ein column.")
    assert "grantspider" in out
    assert "issues/170" in out


def test_compose_body_without_source_is_unchanged():
    assert filer.compose_body("Body only.", None, None) == "Body only."


def test_compose_body_with_source_but_no_backlink_still_notes_origin():
    out = filer.compose_body("Body.", "grantspider", None)
    assert "grantspider" in out
    assert "Body." in out


# --- build_issue_argv -----------------------------------------------------


def test_build_issue_argv_repeats_label_flags():
    argv = filer.build_issue_argv(
        "NathanKrupa/aigranthelper", "Title", "Body", ["needs-scoping", "from:grantspider"]
    )
    assert argv[:5] == ["gh", "issue", "create", "--repo", "NathanKrupa/aigranthelper"]
    assert "--title" in argv and "Title" in argv
    assert "--body" in argv and "Body" in argv
    assert argv.count("--label") == 2
    label_idx = [i for i, a in enumerate(argv) if a == "--label"]
    assert {argv[i + 1] for i in label_idx} == {"needs-scoping", "from:grantspider"}


def test_build_issue_argv_rejects_empty_repo():
    with pytest.raises(ValueError):
        filer.build_issue_argv("", "T", "B", ["needs-scoping"])


def test_build_issue_argv_rejects_empty_title():
    with pytest.raises(ValueError):
        filer.build_issue_argv("owner/repo", "", "B", ["needs-scoping"])


# --- parse_issue_url ------------------------------------------------------


def test_parse_issue_url_returns_last_url_line():
    stdout = (
        "Creating issue in NathanKrupa/aigranthelper\n"
        "https://github.com/NathanKrupa/aigranthelper/issues/42\n"
    )
    assert (
        filer.parse_issue_url(stdout)
        == "https://github.com/NathanKrupa/aigranthelper/issues/42"
    )


def test_parse_issue_url_raises_without_url():
    with pytest.raises(ValueError):
        filer.parse_issue_url("no url here\n")


# --- file_cross_repo_issue (flow with injected runner) --------------------


def test_file_cross_repo_issue_files_and_returns_url():
    calls = []

    def fake_run(argv):
        calls.append(argv)
        return "https://github.com/NathanKrupa/aigranthelper/issues/7\n"

    url = filer.file_cross_repo_issue(
        "NathanKrupa/aigranthelper",
        "Add funder_ein",
        "Need a funder_ein column.",
        source_repo="grantspider",
        backlink="https://github.com/NathanKrupa/grantspider/issues/170",
        run=fake_run,
    )
    assert url == "https://github.com/NathanKrupa/aigranthelper/issues/7"
    assert len(calls) == 1
    argv = calls[0]
    labels = [argv[i + 1] for i, a in enumerate(argv) if a == "--label"]
    assert "needs-scoping" in labels
    assert "from:grantspider" in labels
    body = argv[argv.index("--body") + 1]
    assert "issues/170" in body


def test_file_cross_repo_issue_defaults_to_needs_scoping():
    captured = {}

    def fake_run(argv):
        captured["argv"] = argv
        return "https://github.com/owner/repo/issues/1\n"

    filer.file_cross_repo_issue("owner/repo", "T", "B", source_repo="grantspider", run=fake_run)
    labels = [captured["argv"][i + 1] for i, a in enumerate(captured["argv"]) if a == "--label"]
    assert "needs-scoping" in labels


def test_file_cross_repo_issue_conducted_mode_uses_ready_label():
    captured = {}

    def fake_run(argv):
        captured["argv"] = argv
        return "https://github.com/owner/repo/issues/2\n"

    filer.file_cross_repo_issue(
        "owner/repo",
        "T",
        "B",
        label="ready-for-agent",
        source_repo="aigranthelper",
        run=fake_run,
    )
    labels = [captured["argv"][i + 1] for i, a in enumerate(captured["argv"]) if a == "--label"]
    assert "ready-for-agent" in labels
    assert "from:aigranthelper" in labels


# --- agent-finding through the flow and the CLI (OS#613) -------------------


def _labels_of(argv):
    return [argv[i + 1] for i, a in enumerate(argv) if a == "--label"]


def test_file_cross_repo_issue_applies_agent_finding_by_default():
    captured = {}

    def fake_run(argv):
        captured["argv"] = argv
        return "https://github.com/owner/repo/issues/3\n"

    filer.file_cross_repo_issue("owner/repo", "T", "B", run=fake_run)
    assert "agent-finding" in _labels_of(captured["argv"])


def test_main_applies_agent_finding_by_default():
    captured = {}

    def fake_run(argv):
        captured["argv"] = argv
        return "https://github.com/owner/repo/issues/4\n"

    assert filer.main(["--repo", "owner/repo", "--title", "T"], run=fake_run) == 0
    assert "agent-finding" in _labels_of(captured["argv"])


def test_main_no_agent_finding_flag_drops_it_for_nathans_own_filing():
    captured = {}

    def fake_run(argv):
        captured["argv"] = argv
        return "https://github.com/owner/repo/issues/5\n"

    argv = ["--repo", "owner/repo", "--title", "T", "--no-agent-finding"]
    assert filer.main(argv, run=fake_run) == 0
    assert "agent-finding" not in _labels_of(captured["argv"])


# --- North star: line (OS#892) ---------------------------------------------


def _body_of(argv):
    return argv[argv.index("--body") + 1]


def test_with_north_star_follows_a_leading_capability_line():
    body = filer.with_north_star("Capability: ag.studio\n\n## Why\nx", "Match quality")
    assert body == "Capability: ag.studio\nNorth star: Match quality\n\n## Why\nx"


def test_with_north_star_follows_a_capability_only_body():
    assert filer.with_north_star("Capability: ag.studio", "ops") == (
        "Capability: ag.studio\nNorth star: ops"
    )


def test_with_north_star_leads_a_body_without_a_capability_line():
    assert filer.with_north_star("## Why\nx", "hygiene") == "North star: hygiene\n\n## Why\nx"
    assert filer.with_north_star("", "hygiene") == "North star: hygiene"


def test_with_north_star_leaves_the_body_alone_without_a_row():
    assert filer.with_north_star("## Why\nx", None) == "## Why\nx"


@pytest.mark.parametrize("row", ["", "   ", "Match\nquality", "ops\rhygiene"])
def test_with_north_star_refuses_a_row_that_names_nothing_or_spans_lines(row):
    with pytest.raises(ValueError, match="--north-star must name one scorecard row"):
        filer.with_north_star("B", row)


def test_the_emitted_line_is_one_the_intake_matcher_reads():
    from oversteward.intake.north_star import north_star_line

    body = filer.with_north_star("Capability: ag.studio\n## Acceptance", "  Match quality ")
    assert north_star_line(body) == "Match quality"


def test_main_files_the_north_star_line_into_the_body():
    captured = {}

    def fake_run(argv):
        captured["argv"] = argv
        return "https://github.com/owner/repo/issues/5\n"

    argv = ["--repo", "owner/repo", "--title", "T", "--body", "B", "--north-star", "ops"]
    assert filer.main(argv, run=fake_run) == 0
    assert _body_of(captured["argv"]).startswith("North star: ops\n\nB")


def test_main_files_no_north_star_line_unless_asked():
    captured = {}

    def fake_run(argv):
        captured["argv"] = argv
        return "https://github.com/owner/repo/issues/6\n"

    assert filer.main(["--repo", "owner/repo", "--title", "T", "--body", "B"], run=fake_run) == 0
    assert "North star" not in _body_of(captured["argv"])


def test_main_refuses_a_blank_north_star_and_files_nothing(capsys):
    calls = []

    def fake_run(argv):
        calls.append(argv)
        return "https://github.com/owner/repo/issues/7\n"

    argv = ["--repo", "owner/repo", "--title", "T", "--north-star", " "]
    assert filer.main(argv, run=fake_run) == 2
    err = capsys.readouterr().err
    assert "--north-star must name one scorecard row" in err
    assert "Traceback" not in err
    assert calls == []
