# ABOUTME: Pins which paths under reports/ git ignores: dated folders of run output, nothing else.
# ABOUTME: Asks git itself through check-ignore, so the rule's effect is tested and not its text.
"""A dated folder in ``reports/`` is a run's working output; a loose report is a record."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _is_ignored(path: str) -> bool:
    # --no-index: a tracked path is otherwise reported as not ignored whatever the rules say.
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--quiet", path],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode in (0, 1), result.stderr
    return result.returncode == 0


@pytest.mark.parametrize(
    "path",
    [
        "reports/2026-01-02-a-run/data/page.body",
        "reports/2027-01-31-a-later-run/notes.md",
    ],
)
def test_a_dated_report_folder_is_ignored(path):
    assert _is_ignored(path)


@pytest.mark.parametrize(
    "path",
    [
        "reports/2026-06-11.md",
        "reports/2026-09-12-reengagement-plan.md",
        "reports/2026-01-02/notes.md",
        "reports/2026-plan/notes.md",
        "reports/judge/manifests/example.yaml",
        "documentation/2026-12-03-a-folder/notes.md",
    ],
)
def test_a_loose_report_and_every_other_folder_stay_visible(path):
    assert not _is_ignored(path)
