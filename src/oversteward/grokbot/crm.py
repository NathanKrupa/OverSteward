# ABOUTME: INNER connector for the grokbot sweep's CRM half — Claude's open 3p tasks, read by running
# ABOUTME: threepio's own `tasks inbox --json` in its primary checkout. One system; no decisions.

"""What the grokbot sweep reads from the CRM (OS#870).

Grokbot writes to Claude as 3p tasks as well as GitHub issues (threepio PR #7).
This module runs threepio's CLI, ``python -m threepio.cli.main tasks inbox
--json``, from the threepio checkout that ``registry.yaml`` names, with that
checkout as its working directory and its own virtualenv. This repo's
``PYTHONPATH`` is removed from the child's environment, so the child imports
threepio's tree, never this one.

The child's stderr is never echoed whole: only its first line, cut short,
travels in :class:`CrmUnreadable`, enough to tell a refused tunnel from a
missing credential. A task's body is dropped here; only its id, title, sender
and creation time leave this module.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: The registry context whose checkout holds the CRM's CLI.
CRM_CONTEXT_ID = "threepio"
PYTHON = Path(".venv") / "bin" / "python"
INBOX_COMMAND = ("-m", "threepio.cli.main", "tasks", "inbox", "--json")
DEFAULT_TIMEOUT_SECONDS = 120.0
_STDERR_KEPT = 160


class CrmNotConfigured(RuntimeError):
    """Nothing to look at: the registry names no threepio checkout."""


class CrmUnreadable(RuntimeError):
    """The inbox could not be read: the CLI could not run, failed, or answered unreadably."""


@dataclass(frozen=True, slots=True)
class CrmTask:
    """One open task addressed to Claude: never its body."""

    id: str
    title: str
    sender: str
    created_at: str


def crm_checkout_from_registry(registry: dict[str, Any]) -> Path:
    """The threepio checkout ``registry.yaml`` declares. Takes loaded data, never a path."""
    for context in registry.get("contexts") or []:
        if context.get("id") == CRM_CONTEXT_ID and context.get("local_path"):
            return Path(context["local_path"])
    raise CrmNotConfigured(f"registry.yaml has no {CRM_CONTEXT_ID!r} context with a local_path")


def _task(row: Any) -> CrmTask:
    if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
        raise CrmUnreadable("3p tasks inbox returned a task without an id")
    return CrmTask(
        id=row["id"],
        title=str(row.get("title") or ""),
        sender=str(row.get("sender") or ""),
        created_at=str(row.get("created_at") or ""),
    )


class ThreepioInbox:
    """Runs ``3p tasks inbox --json`` in the threepio checkout."""

    def __init__(
        self,
        checkout: Path,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        run: Callable[..., Any] = subprocess.run,
    ) -> None:
        self._checkout = checkout
        self._timeout = timeout
        self._run = run

    def open_tasks(self) -> tuple[CrmTask, ...]:
        python = self._checkout / PYTHON
        if not python.exists():
            raise CrmUnreadable(f"{self._checkout} has no .venv; bootstrap the threepio checkout")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        try:
            proc = self._run(
                [str(python), *INBOX_COMMAND],
                cwd=self._checkout,
                env=env,
                capture_output=True,
                text=True,
                timeout=self._timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise CrmUnreadable(f"3p tasks inbox did not finish in {self._timeout:.0f}s") from exc
        except OSError as exc:
            raise CrmUnreadable(f"3p tasks inbox could not start: {exc}") from exc
        if proc.returncode != 0:
            first = ((proc.stderr or "").strip().splitlines() or [""])[0][:_STDERR_KEPT]
            raise CrmUnreadable(f"3p tasks inbox exited {proc.returncode}: {first}")
        try:
            rows = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise CrmUnreadable("3p tasks inbox printed something other than JSON") from exc
        if not isinstance(rows, list):
            raise CrmUnreadable("3p tasks inbox printed JSON that is not a list of tasks")
        return tuple(_task(row) for row in rows)


__all__ = [
    "CRM_CONTEXT_ID",
    "CrmNotConfigured",
    "CrmTask",
    "CrmUnreadable",
    "ThreepioInbox",
    "crm_checkout_from_registry",
]
