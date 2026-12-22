# ABOUTME: Tests for the dream-cycle systemd unit — what a headless run can find by bare name.
# ABOUTME: Reads the committed unit file; nothing here installs, reloads or starts a unit.

from __future__ import annotations

import subprocess
from pathlib import Path

UNIT = Path(__file__).resolve().parents[2] / "shared/scripts/dream/dream-cycle.service"


def _environment(home: Path) -> dict[str, str]:
    """The unit's Environment= settings, with systemd's %h expanded to ``home``."""
    lines = UNIT.read_text(encoding="utf-8").splitlines()
    settings = [line.removeprefix("Environment=") for line in lines if line.startswith("Environment=")]
    return dict(setting.replace("%h", str(home)).split("=", 1) for setting in settings)


def test_a_run_finds_the_nested_claude_and_jq_by_bare_name(tmp_path: Path) -> None:
    """Both live in ~/.local/bin, which a --user manager's own PATH does not carry (OS#866)."""
    tools = tmp_path / ".local" / "bin"
    tools.mkdir(parents=True)
    for name in ("claude", "jq"):
        (tools / name).write_text(f"#!/bin/sh\necho nested {name}\n", encoding="utf-8")
        (tools / name).chmod(0o755)

    found = subprocess.run(
        ["/bin/sh", "-c", "claude; jq"],
        env=_environment(tmp_path),
        capture_output=True,
        text=True,
    )

    assert found.stdout == "nested claude\nnested jq\n", found.stderr


def test_the_system_directories_stay_on_the_path(tmp_path: Path) -> None:
    """Setting PATH replaces the manager's own, so git and gh need their directories named."""
    path = _environment(tmp_path)["PATH"].split(":")
    assert {"/usr/local/bin", "/usr/bin", "/bin"} <= set(path)
