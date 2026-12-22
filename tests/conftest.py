# ABOUTME: Clears a git hook's GIT_* variables before anything under tests/ is imported or run.
# ABOUTME: They re-point every scratch-repo git call at the repository the hook runs in (OS#363).

"""Isolation from the environment a git hook gives the suite it runs.

``GIT_DIR`` and its siblings override both ``cwd`` and ``git -C``. With one
inherited, a test that builds a throwaway repository writes to the hook's
repository instead: on 2026-08-15 that set ``core.bare`` on two primary checkouts and
replaced a worktree's index, and the next commit deleted most of ``master``
(OS#363).

It runs at import, before any test module, because some modules call git while
they are collected and no fixture runs that early. ``shared/scripts/dev/`` is
not under this file: its test files are deployed to other repos, and only the ones
that build repositories clear the variables, each for itself.
"""

from __future__ import annotations

import os

for _name in [name for name in os.environ if name.startswith("GIT_")]:
    del os.environ[_name]
