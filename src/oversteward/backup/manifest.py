# ABOUTME: MIDDLE service capturing the rebuild manifest — packages, apt, wsl.conf, units.
# ABOUTME: Written under /home so restic carries it; a failed capture leaves no partial.

"""Capture what a fresh distro is rebuilt from, beside the home the restic backup carries.

The daily restic backup holds ``/home/natha`` but not the system layer, so before
each run :func:`capture` writes the rebuild manifest into a directory under the
backed-up source (by default ``~/.local/state/oversteward/rebuild-manifest``):

* ``dpkg-selections.txt`` — ``dpkg --get-selections``, every package and its state;
* ``apt-mark-manual.txt`` — ``apt-mark showmanual``, the packages asked for by name;
* ``systemd-enabled-units.txt`` — the system units enabled at boot;
* ``os-release`` and ``wsl.conf`` — the distro release and its WSL configuration;
* ``apt/`` — ``sources.list``, ``sources.list.d``, ``preferences.d``, ``keyrings``
  and ``trusted.gpg.d`` from ``/etc/apt``, whichever exist;
* ``usr-share-keyrings/`` — ``/usr/share/keyrings``, where sources' ``Signed-By``
  keys usually live.

The capture is all or nothing. It is built in a ``.partial`` sibling and renamed
into place only once every entry is written, so a command that exits non-zero or
prints nothing, a missing ``os-release`` or ``wsl.conf``, an apt configuration
with no source in it, or any file that cannot be read raises
:class:`ManifestFailed`, removes the partial, and leaves the previous manifest as
it was. The home backup turns that into a failed run with no ``restic.last-ok``.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol


class CommandResult(Protocol):
    """What a command runner returns: home's ``RunResult`` is one."""

    returncode: int
    stdout: str
    stderr: str


Runner = Callable[[Sequence[str]], CommandResult]

#: Where the manifest lives, relative to the backed-up source.
MANIFEST_RELATIVE = Path(".local/state/oversteward/rebuild-manifest")
DEFAULT_MANIFEST_DIR = Path.home() / MANIFEST_RELATIVE

#: Each command's output file and argv; an exit other than 0, or no output, fails the capture.
COMMANDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("dpkg-selections.txt", ("dpkg", "--get-selections")),
    ("apt-mark-manual.txt", ("apt-mark", "showmanual")),
    (
        "systemd-enabled-units.txt",
        ("systemctl", "list-unit-files", "--state=enabled", "--no-pager", "--no-legend"),
    ),
)

#: System files copied by content (a symlink is followed), by path under the root; each must exist.
REQUIRED_FILES: tuple[tuple[str, str], ...] = (
    ("etc/os-release", "os-release"),
    ("etc/wsl.conf", "wsl.conf"),
)

#: apt configuration and keys copied when present, by path under the root.
OPTIONAL_PATHS: tuple[tuple[str, str], ...] = (
    ("etc/apt/sources.list", "apt/sources.list"),
    ("etc/apt/sources.list.d", "apt/sources.list.d"),
    ("etc/apt/preferences.d", "apt/preferences.d"),
    ("etc/apt/keyrings", "apt/keyrings"),
    ("etc/apt/trusted.gpg.d", "apt/trusted.gpg.d"),
    ("usr/share/keyrings", "usr-share-keyrings"),
)

#: The top-level entries every complete manifest holds, and the type of each.
#: The backup health sweep checks the latest snapshot against this.
ENTRIES: dict[str, str] = {
    **{name: "file" for name, _argv in COMMANDS},
    **{name: "file" for _rel, name in REQUIRED_FILES},
    "apt": "dir",
}


class ManifestFailed(Exception):
    """The manifest could not be captured in full; the message says which part."""


def _write_command(path: Path, argv: tuple[str, ...], run: Runner) -> None:
    result = run(argv)
    if result.returncode != 0:
        tail = (result.stderr.strip().splitlines() or ["no output"])[-1]
        raise ManifestFailed(f"{' '.join(argv)} exited {result.returncode}: {tail}")
    if not result.stdout.strip():
        raise ManifestFailed(f"{' '.join(argv)} printed nothing")
    path.write_text(result.stdout, encoding="utf-8")


def _copy_required(source: Path, dest: Path) -> None:
    if not source.is_file():
        raise ManifestFailed(f"{source} is missing")
    dest.write_bytes(source.read_bytes())


def _copy_optional(source: Path, dest: Path) -> None:
    if not source.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, dest, copy_function=shutil.copyfile)
    else:
        shutil.copyfile(source, dest)


def _has_apt_source(staging: Path) -> bool:
    apt = staging / "apt"
    if (apt / "sources.list").is_file():
        return True
    listed = apt / "sources.list.d"
    return listed.is_dir() and any(path.is_file() for path in listed.iterdir())


def _fill(staging: Path, run: Runner, root: Path) -> None:
    for name, argv in COMMANDS:
        _write_command(staging / name, argv, run)
    for relative, name in REQUIRED_FILES:
        _copy_required(root / relative, staging / name)
    (staging / "apt").mkdir()
    for relative, name in OPTIONAL_PATHS:
        _copy_optional(root / relative, staging / name)
    if not _has_apt_source(staging):
        raise ManifestFailed(f"no apt source under {root / 'etc/apt'}")


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def capture(target: Path, run: Runner, root: Path = Path("/")) -> tuple[str, ...]:
    """Write the complete manifest to ``target``, or raise :class:`ManifestFailed` and write none.

    Returns the top-level entries written, sorted.
    """
    staging = target.with_name(f"{target.name}.partial")
    try:
        _remove(staging)
        staging.mkdir(parents=True)
        _fill(staging, run, root)
        _remove(target)
        staging.rename(target)
    except (ManifestFailed, OSError) as exc:
        shutil.rmtree(staging, ignore_errors=True)
        if isinstance(exc, ManifestFailed):
            raise
        raise ManifestFailed(f"{type(exc).__name__}: {exc}") from None
    return tuple(sorted(ENTRIES))


__all__ = [
    "COMMANDS",
    "CommandResult",
    "DEFAULT_MANIFEST_DIR",
    "ENTRIES",
    "MANIFEST_RELATIVE",
    "OPTIONAL_PATHS",
    "REQUIRED_FILES",
    "ManifestFailed",
    "Runner",
    "capture",
]
