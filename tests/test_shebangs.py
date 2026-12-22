# ABOUTME: Holds every tracked file to an interpreter this machine has: python3, never bare python.
# ABOUTME: A bare one exits 127 when run by its own path, which cost the review gate a run (OS#529).

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Commit hooks: `.pre-commit-config.yaml` runs each as `python <path>`, so neither is
# started through its shebang. Changing a hook file is a step of its own.
COMMIT_HOOKS = frozenset(
    {"scripts/lint/gaudi_check_files.py", "scripts/lint/trajectory_tags.py"}
)


def _names_bare_python(first_line: str) -> bool:
    """True for a shebang whose interpreter is `python`, whatever follows it."""
    return first_line.startswith("#!") and any(
        Path(word).name == "python" for word in first_line[2:].split()
    )


def _bare_python_files(root: Path, tracked: list[str]) -> set[str]:
    found = set()
    for name in tracked:
        path = root / name
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as handle:
            first_line = handle.readline().decode("utf-8", errors="replace")
        if _names_bare_python(first_line):
            found.add(name)
    return found


def test_no_tracked_file_asks_for_a_bare_python():
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    )
    tracked = [name for name in listed.stdout.split("\0") if name]
    assert "scripts/review/assemble_review_input.py" in tracked

    assert _bare_python_files(REPO_ROOT, tracked) == COMMIT_HOOKS


def test_the_check_finds_a_bare_python_and_passes_the_others(tmp_path):
    shebangs = {
        "bare.py": "#!/usr/bin/env python",
        "flags.py": "#!/usr/bin/env -S python -u",
        "absolute.py": "#!/usr/bin/python",
        "three.py": "#!/usr/bin/env python3",
        "shell.sh": "#!/usr/bin/env bash",
        "none.py": "# talks about env python",
    }
    for name, line in shebangs.items():
        (tmp_path / name).write_text(line + "\nVALUE = 1\n", encoding="utf-8")

    assert _bare_python_files(tmp_path, list(shebangs)) == {"bare.py", "flags.py", "absolute.py"}
