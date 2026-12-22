# ABOUTME: Stopping a gate or a test runner by its name is denied; stopping one process by PID is not (OS#580).
# ABOUTME: Runs the deployed check_destructive_command hook over its stdin contract, never a real kill.

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "check_destructive_command.py"
HEADLINE = "STOPPING A GATE BY NAME"


def _decide(command: str) -> tuple[str, str]:
    """``(decision, reason)``; two empty strings when the hook says nothing."""
    event = {"tool_name": "Bash", "tool_input": {"command": command}}
    proc = subprocess.run(
        [sys.executable, str(HOOK)], input=json.dumps(event), capture_output=True, text=True, check=False
    )
    assert (proc.returncode, proc.stderr) == (0, "")
    if not proc.stdout:
        return "", ""
    decision = json.loads(proc.stdout)["hookSpecificOutput"]
    return decision["permissionDecision"], decision["permissionDecisionReason"]


@pytest.mark.parametrize(
    "command",
    [
        "pkill -f scripts/ci/verify.sh",
        "pkill -f scripts/ci/run-local.sh",
        "pkill -f run-local.sh",
        "pkill -f 'make verify'",
        "pkill -f pytest",
        "pkill -9 -f '.venv/bin/python -m pytest tests'",
        "pkill --full make",
        "pkill pytest",
        "pkill -f '[p]ytest'",
        "killall pytest",
        "killall -q make",
        "/usr/bin/pkill -f verify",
        "sudo pkill -f pytest",
        "echo stopping; pkill -f pytest || true",
        "bash -c 'pkill -f pytest'",
        "$(pkill -f pytest)",
    ],
)
def test_stopping_a_gate_by_name_is_denied(command: str) -> None:
    decision, reason = _decide(command)
    assert decision == "deny"
    assert reason.startswith(HEADLINE)
    assert "kill <pid>" in reason and "/proc/<pid>/cwd" in reason


@pytest.mark.parametrize(
    "command",
    [
        "kill 4242",
        "kill -9 4242",
        "pkill -f review_probe.py",
        "pkill -f cmake",
        "pkill -f verify_dump.py",
        "killall makeinfo",
        "killall chrome",
        "ps -o pid,args -C pytest",
        "make verify",
        "echo 'never pkill -f pytest'",
        "git commit -m 'docs: no pkill -f pytest'",
        "gh issue comment 1 --body \"$(cat <<'EOF'\npkill -f pytest\nEOF\n)\"",
    ],
)
def test_a_pid_another_program_or_prose_is_left_alone(command: str) -> None:
    assert _decide(command) == ("", "")


def test_a_destructive_command_beside_it_does_not_soften_the_deny() -> None:
    decision, reason = _decide("pkill -f pytest; git reset --hard")
    assert decision == "deny"
    assert reason.startswith(HEADLINE)


def test_hook_evasion_beside_it_is_named_first() -> None:
    decision, reason = _decide("pkill -f pytest; git commit --no-verify -m x")
    assert decision == "deny"
    assert reason.startswith("HOOK-EVASION")
