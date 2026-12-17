# ABOUTME: MIDDLE service for the backup health sweep — restic, manifest, E: free, AG/GS drills.
# ABOUTME: Runner, clock and disk readers are injected; "could not read" never prints as measured.

"""Measure whether the estate's backups are current and its databases restorable, from the distro.

Six rows, each OK or RED (the snapshot row may also read RUNNING):

1. **snapshot** — the restic repository's latest snapshot, read lock-free. RED
   when older than 48 hours, dated in the future, or absent; RUNNING instead of
   RED while ``home-backup.service`` is active or activating, because a backup
   in flight is the remedy, not the fault.
2. **verified restore** — ``restic.last-ok``, which the backup writes only after
   a restored file's sha256 matched its source. RED when absent, unparseable,
   older than 48 hours or in the future; when it names a snapshot other than
   the repository's latest; and when its C: mirror is absent or differs, which
   leaves the Windows logon check reading stale news ("logon canary blind").
3. **manifest** — the rebuild manifest (:mod:`oversteward.backup.manifest`) in
   the repository's latest snapshot, listed lock-free. RED when there is no
   snapshot, when the snapshot lacks the manifest directory or any of its
   entries (or holds one as the wrong type), and when its oldest entry was
   captured more than 48 hours ago or is dated in the future.
4. **E: free** — free space on the drive holding the repository. RED below
   1.0 times the repository's size on disk: the room a fresh repository needs
   to take a full copy of the latest snapshot if this one has to be replaced,
   since this repository already stores that snapshot, with the same
   compression, inside its own size. An empty repository is RED too:
   unmeasured is not ok.
5. **AG restore** and 6. **GS restore** — ``<repo>.last-ok`` in the restore
   marker dir, which a product database's restore drill writes only on a pass
   (the contract is in ops/wsl/README.md). RED when absent, unparseable, dated
   in the future, recording a dump dated after its restore, or older than 35
   days; each RED names the drill command that clears it. Absent is RED, not a
   note: a restore is proven only by a drill that passed.

Exit codes, the session-start contract:

* **0** — measured: all six rows were read, whatever they say.
* **1** — could not read: the repository's parent is not mounted, restic or
  systemctl exited non-zero, restic's JSON did not parse, the repository could
  not be sized, or a restore marker exists but cannot be read.
* **2** — not configured: restic, the key, or the repository (with its parent
  present) is missing, so there was nothing to look with.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from oversteward.backup.home import (
    DEFAULT_PASSWORD_FILE,
    DEFAULT_REPOSITORY,
    DEFAULT_RESTIC,
    DEFAULT_STATE_DIR,
    LAST_OK_NAME,
    Runner,
    run_command,
)
from oversteward.backup.manifest import DEFAULT_MANIFEST_DIR, ENTRIES

EXIT_MEASURED = 0
EXIT_COULD_NOT_READ = 1
EXIT_NOT_CONFIGURED = 2

BACKUP_UNIT = "home-backup.service"

SNAPSHOT_MAX_AGE = timedelta(hours=48)
#: Where a product database's restore drill writes ``<repo>.last-ok`` (ops/wsl/README.md).
DEFAULT_RESTORE_MARKER_DIR = Path.home() / ".local" / "state" / "estate-restore"
RESTORE_MAX_AGE = timedelta(days=35)
#: Free space on the repository's drive, as a multiple of the repository's size on disk.
FREE_SPACE_FACTOR = 1.0

OK = "OK"
RED = "RED"
RUNNING = "RUNNING"
COULD_NOT_READ = "COULD NOT READ"

_RUNNING_STATES = frozenset({"active", "activating"})
_GIB = 1024**3


@dataclass(frozen=True, slots=True)
class BackupHealthConfig:
    """Where the two backups and their markers live, and the thresholds they are held to."""

    repo: Path = DEFAULT_REPOSITORY
    key: Path = DEFAULT_PASSWORD_FILE
    restic: Path = DEFAULT_RESTIC
    state_dir: Path = DEFAULT_STATE_DIR
    #: The Windows-side state dir holding the marker's mirror; ``None`` means the key's directory.
    mirror_dir: Path | None = None
    #: Where the home backup captures the rebuild manifest; the snapshot must hold it here.
    manifest_dir: Path = DEFAULT_MANIFEST_DIR
    snapshot_max_age: timedelta = SNAPSHOT_MAX_AGE
    restore_marker_dir: Path = DEFAULT_RESTORE_MARKER_DIR
    restore_max_age: timedelta = RESTORE_MAX_AGE

    @property
    def mirror(self) -> Path:
        """The directory holding the C: mirror."""
        return self.mirror_dir if self.mirror_dir is not None else self.key.parent


@dataclass(frozen=True, slots=True)
class Row:
    """One check's verdict, with the measurement behind it."""

    name: str
    status: str
    detail: str


@dataclass(frozen=True, slots=True)
class HealthReport:
    """The sweep's verdict: the rows read, or why nothing could be read."""

    rows: tuple[Row, ...] = ()
    problems: tuple[str, ...] = ()
    not_configured: bool = False

    @property
    def exit_code(self) -> int:
        if self.not_configured:
            return EXIT_NOT_CONFIGURED
        if self.problems or any(row.status == COULD_NOT_READ for row in self.rows):
            return EXIT_COULD_NOT_READ
        return EXIT_MEASURED


class CouldNotRead(Exception):
    """A check's source could not be read; the message is the reason."""


@dataclass(frozen=True, slots=True)
class _Snapshot:
    time: datetime
    id: str


@dataclass(slots=True)
class _Sweep:
    config: BackupHealthConfig
    run: Runner
    now: datetime
    free_bytes: Callable[[Path], int]
    repo_bytes: Callable[[Path], int]
    latest: _Snapshot | None = None
    latest_read: bool = False


def local_now() -> datetime:
    """The current time, aware, in the box's own zone."""
    return datetime.now().astimezone()


def disk_free(path: Path) -> int:
    """Free bytes on the filesystem holding ``path``."""
    return shutil.disk_usage(path).free


def directory_bytes(path: Path, stat: Callable[[str], os.stat_result] = os.lstat) -> int:
    """Bytes held by the files under ``path``.

    A file gone between the listing and its ``stat`` is skipped: the daily
    backup's prune deletes packs, and may run while this walks.
    """

    def _fail(exc: OSError) -> None:
        raise exc

    total = 0
    for folder, _dirs, files in os.walk(path, onerror=_fail):
        for name in files:
            try:
                total += stat(os.path.join(folder, name)).st_size
            except FileNotFoundError:
                continue
    return total


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.astimezone()


def _age(now: datetime, then: datetime) -> str:
    hours = (now - then).total_seconds() / 3600
    return f"{hours / 24:.1f} days" if abs(hours) >= 48 else f"{hours:.1f} h"


def _tail(text: str) -> str:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


# --- preflight ---------------------------------------------------------------


def preflight(config: BackupHealthConfig) -> HealthReport | None:
    """A report when the sweep cannot start; ``None`` when it can."""
    unmounted = [
        f"{config.repo.parent} missing - backup drive not mounted?"
    ] if not config.repo.parent.is_dir() else []
    missing = []
    if not (config.restic.is_file() and os.access(config.restic, os.X_OK)):
        missing.append(f"restic binary not found at {config.restic} (ops/wsl/install-restic.sh)")
    if not config.key.is_file():
        missing.append(f"restic key missing: {config.key}")
    if config.repo.parent.is_dir() and not (config.repo / "config").is_file():
        missing.append(f"{config.repo} is not an initialised restic repository")
    if missing:
        return HealthReport(problems=tuple(missing + unmounted), not_configured=True)
    if unmounted:
        return HealthReport(problems=tuple(unmounted))
    return None


# --- 1. snapshot -------------------------------------------------------------


def _restic_argv(config: BackupHealthConfig) -> list[str]:
    return [
        str(config.restic), "snapshots", "--json", "--latest", "1", "--no-lock",
        "--repo", str(config.repo),
        "--password-file", str(config.key),
    ]


def _parse_snapshots(stdout: str) -> _Snapshot | None:
    try:
        snapshots = json.loads(stdout)
        if not isinstance(snapshots, list):
            raise TypeError(f"expected a list, got {type(snapshots).__name__}")
        if not snapshots:
            return None
        newest = max(
            (_Snapshot(_aware(datetime.fromisoformat(s["time"])), str(s["id"])) for s in snapshots),
            key=lambda snap: snap.time,
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise CouldNotRead(f"restic snapshots JSON unreadable: {type(exc).__name__}: {exc}") from None
    return newest


def _latest_snapshot(sweep: _Sweep) -> _Snapshot | None:
    result = sweep.run(_restic_argv(sweep.config))
    if result.returncode != 0:
        raise CouldNotRead(f"restic snapshots exited {result.returncode}: {_tail(result.stderr)}")
    return _parse_snapshots(result.stdout)


def _backup_unit_state(sweep: _Sweep) -> str:
    result = sweep.run(["systemctl", "--user", "show", BACKUP_UNIT, "--property=ActiveState"])
    if result.returncode != 0:
        raise CouldNotRead(f"systemctl exited {result.returncode}: {_tail(result.stderr)}")
    for line in result.stdout.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "ActiveState":
            return value.strip()
    raise CouldNotRead(f"systemctl did not report ActiveState for {BACKUP_UNIT}")


def check_snapshot(sweep: _Sweep) -> Row:
    sweep.latest = _latest_snapshot(sweep)
    sweep.latest_read = True
    if sweep.latest is None:
        return Row("snapshot", RED, f"no snapshot in {sweep.config.repo}")
    snap = sweep.latest
    detail = f"latest {snap.id[:8]} at {snap.time.isoformat(timespec='seconds')}"
    if snap.time > sweep.now:
        return Row("snapshot", RED, f"{detail} is in the future")
    age = sweep.now - snap.time
    detail = f"{detail}, {_age(sweep.now, snap.time)} old"
    if age <= sweep.config.snapshot_max_age:
        return Row("snapshot", OK, detail)
    state = _backup_unit_state(sweep)
    if state in _RUNNING_STATES:
        return Row("snapshot", RUNNING, f"{detail}; {BACKUP_UNIT} is {state}")
    limit = sweep.config.snapshot_max_age.total_seconds() / 3600
    return Row("snapshot", RED, f"{detail} (limit {limit:.0f} h; {BACKUP_UNIT} {state})")


# --- 2. verified restore -----------------------------------------------------


def _read_marker(path: Path) -> bytes | None:
    """The marker's raw bytes: the mirror is compared byte for byte, line endings included."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise CouldNotRead(f"{path}: {exc}") from None


def _marker_problems(sweep: _Sweep, text: str) -> list[str]:
    parts = text.split()
    try:
        stamp = _aware(datetime.fromisoformat(parts[0]))
        marker_id = parts[1]
    except (IndexError, ValueError):
        return [f"marker unreadable: {text.strip()!r}"]
    problems = []
    if stamp > sweep.now:
        problems.append(f"marker {stamp.isoformat(timespec='seconds')} is in the future")
    elif sweep.now - stamp > sweep.config.snapshot_max_age:
        problems.append(f"last verified restore {_age(sweep.now, stamp)} ago")
    latest_id = sweep.latest.id if sweep.latest else None
    if marker_id != latest_id:
        latest = latest_id[:8] if latest_id else "none"
        problems.append(f"marker names {marker_id[:8]}, repository latest is {latest}")
    return problems


def check_verified_restore(sweep: _Sweep) -> Row:
    if not sweep.latest_read:
        raise CouldNotRead("repository latest unread, so the marker cannot be matched to it")
    primary = sweep.config.state_dir / LAST_OK_NAME
    raw = _read_marker(primary)
    if raw is None:
        return Row("verified restore", RED, f"no verified restore on record ({primary} absent)")
    text = raw.decode("utf-8", errors="replace")
    problems = _marker_problems(sweep, text)
    mirror = sweep.config.mirror / LAST_OK_NAME
    mirrored = _read_marker(mirror)
    if mirrored is None:
        problems.append(f"C: mirror {mirror} absent - logon canary blind")
    elif mirrored != raw:
        problems.append(f"C: mirror {mirror} differs - logon canary blind")
    if problems:
        return Row("verified restore", RED, "; ".join(problems))
    return Row("verified restore", OK, f"{text.split()[0]} restored {text.split()[1][:8]}, mirrored")


# --- 3. manifest -------------------------------------------------------------


def _ls_argv(config: BackupHealthConfig, snapshot_id: str) -> list[str]:
    return [
        str(config.restic), "ls", "--json", "--no-lock", snapshot_id, str(config.manifest_dir),
        "--repo", str(config.repo),
        "--password-file", str(config.key),
    ]


def _manifest_nodes(sweep: _Sweep, snapshot_id: str) -> dict[str, dict]:
    """The snapshot's nodes at and directly under the manifest dir, keyed by path."""
    result = sweep.run(_ls_argv(sweep.config, snapshot_id))
    if result.returncode != 0:
        raise CouldNotRead(f"restic ls exited {result.returncode}: {_tail(result.stderr)}")
    nodes = {}
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CouldNotRead(f"restic ls JSON unreadable: {exc}") from None
        if isinstance(message, dict) and message.get("struct_type") == "node":
            nodes[str(message.get("path"))] = message
    return nodes


def _captured_at(nodes: list[dict]) -> datetime:
    try:
        return min(_aware(datetime.fromisoformat(node["mtime"])) for node in nodes)
    except (KeyError, TypeError, ValueError) as exc:
        raise CouldNotRead(f"restic ls mtime unreadable: {type(exc).__name__}: {exc}") from None


def check_manifest(sweep: _Sweep) -> Row:
    if not sweep.latest_read:
        raise CouldNotRead("repository latest unread, so its manifest cannot be listed")
    if sweep.latest is None:
        return Row("manifest", RED, "no snapshot to hold the rebuild manifest")
    snap_id, where = sweep.latest.id, sweep.config.manifest_dir
    nodes = _manifest_nodes(sweep, snap_id)
    if nodes.get(str(where), {}).get("type") != "dir":
        return Row("manifest", RED, f"snapshot {snap_id[:8]} holds no rebuild manifest at {where}")
    wrong = [
        name for name, kind in ENTRIES.items()
        if nodes.get(str(where / name), {}).get("type") != kind
    ]
    if wrong:
        return Row("manifest", RED, f"snapshot {snap_id[:8]} manifest lacks {', '.join(wrong)}")
    captured = _captured_at([nodes[str(where / name)] for name in ENTRIES])
    detail = (
        f"snapshot {snap_id[:8]} holds all {len(ENTRIES)} entries, "
        f"captured {captured.isoformat(timespec='seconds')}"
    )
    if captured > sweep.now:
        return Row("manifest", RED, f"{detail}, in the future")
    limit = sweep.config.snapshot_max_age
    if sweep.now - captured > limit:
        hours = limit.total_seconds() / 3600
        return Row(
            "manifest", RED, f"{detail}, {_age(sweep.now, captured)} ago (limit {hours:.0f} h)"
        )
    return Row("manifest", OK, f"{detail}, {_age(sweep.now, captured)} ago")


# --- 4. E: free --------------------------------------------------------------


def check_free_space(sweep: _Sweep) -> Row:
    repo = sweep.config.repo
    try:
        free = sweep.free_bytes(repo)
        size = sweep.repo_bytes(repo)
    except OSError as exc:
        raise CouldNotRead(f"sizing {repo}: {exc}") from None
    detail = f"{free / _GIB:.1f} GiB free beside {repo}, which holds {size / _GIB:.1f} GiB"
    if size == 0:
        return Row("E: free", RED, f"{detail}; an empty repository leaves nothing to size against")
    if free < size * FREE_SPACE_FACTOR:
        return Row(
            "E: free", RED,
            f"{detail} (needs {FREE_SPACE_FACTOR}x the repository, room for a fresh one)",
        )
    return Row("E: free", OK, detail)


# --- 5, 6. product-database restores ----------------------------------------


@dataclass(frozen=True, slots=True)
class RestoreDrill:
    """One product database's restore drill: its row, its marker's repo name, its command."""

    row: str
    repo: str
    command: str

    @property
    def marker_name(self) -> str:
        return f"{self.repo}.last-ok"


RESTORE_DRILLS = (
    RestoreDrill("AG restore", "aigranthelper", "python manage.py restore_drill"),
    RestoreDrill("GS restore", "grantspider", "grantspider backup drill"),
)


def _parse_restore_marker(raw: bytes) -> tuple[datetime, datetime, str]:
    """``<restored_at> <dump_created_at> <dump_key>`` on one line; ValueError otherwise."""
    text = raw.decode("utf-8")
    line = text.removesuffix("\n")
    if line != text:  # one final LF or CRLF is the line ending; a lone CR is not
        line = line.removesuffix("\r")
    fields = line.split(" ")
    if len(fields) != 3 or not all(fields) or any(ch.isspace() for ch in "".join(fields)):
        raise ValueError("expected one line of three fields separated by single spaces")
    restored, created = (datetime.fromisoformat(field) for field in fields[:2])
    if restored.tzinfo is None or created.tzinfo is None:
        raise ValueError("a timestamp carries no UTC offset")
    return restored, created, fields[2]


def _restore_problem(sweep: _Sweep, raw: bytes) -> tuple[str | None, str]:
    """The reason the marker is RED (``None`` when it is not), and what it records."""
    try:
        restored, created, key = _parse_restore_marker(raw)
    except ValueError as exc:  # UnicodeDecodeError is a ValueError
        return f"marker unparseable ({exc}): {raw[:120]!r}", ""
    recorded = (
        f"restored {key} (dumped {created.isoformat(timespec='seconds')}) "
        f"at {restored.isoformat(timespec='seconds')}"
    )
    if created > restored:
        return f"{recorded}: the dump is dated after the restore", recorded
    if restored > sweep.now:
        return f"{recorded}: in the future", recorded
    limit = sweep.config.restore_max_age
    if sweep.now - restored > limit:
        return f"{recorded}, {_age(sweep.now, restored)} ago (limit {limit.days} days)", recorded
    return None, f"{recorded}, {_age(sweep.now, restored)} ago"


def check_restore(sweep: _Sweep, drill: RestoreDrill) -> Row:
    marker = sweep.config.restore_marker_dir / drill.marker_name
    clear = f" - clear it by running `{drill.command}` in {drill.repo}"
    raw = _read_marker(marker)
    if raw is None:
        return Row(drill.row, RED, f"no restore drill has passed ({marker} absent){clear}")
    problem, recorded = _restore_problem(sweep, raw)
    if problem is not None:
        return Row(drill.row, RED, f"{problem}{clear}")
    return Row(drill.row, OK, recorded)


def _restore_check(drill: RestoreDrill) -> Callable[[_Sweep], Row]:
    return lambda sweep: check_restore(sweep, drill)


# --- the sweep ---------------------------------------------------------------

CHECKS: tuple[tuple[str, Callable[[_Sweep], Row]], ...] = (
    ("snapshot", check_snapshot),
    ("verified restore", check_verified_restore),
    ("manifest", check_manifest),
    ("E: free", check_free_space),
    *((drill.row, _restore_check(drill)) for drill in RESTORE_DRILLS),
)


def check_health(
    config: BackupHealthConfig = BackupHealthConfig(),
    run: Runner = run_command,
    now: Callable[[], datetime] = local_now,
    free_bytes: Callable[[Path], int] = disk_free,
    repo_bytes: Callable[[Path], int] = directory_bytes,
) -> HealthReport:
    """Run every check; one that cannot read is recorded and never stops the others."""
    blocked = preflight(config)
    if blocked is not None:
        return blocked
    sweep = _Sweep(
        config=config, run=run, now=_aware(now()), free_bytes=free_bytes, repo_bytes=repo_bytes
    )
    rows = []
    for name, check in CHECKS:
        try:
            rows.append(check(sweep))
        except CouldNotRead as exc:
            rows.append(Row(name, COULD_NOT_READ, str(exc)))
    return HealthReport(rows=tuple(rows))


def _headline(report: HealthReport) -> str:
    code = report.exit_code
    if code == EXIT_NOT_CONFIGURED:
        return f"NOT CONFIGURED - {len(report.problems)} problem(s); no backup check measured"
    reds = sum(row.status == RED for row in report.rows)
    if code == EXIT_COULD_NOT_READ and not report.rows:
        return f"COULD NOT READ - {len(report.problems)} problem(s); no backup check measured"
    if code == EXIT_COULD_NOT_READ:
        unread = sum(row.status == COULD_NOT_READ for row in report.rows)
        measured = len(report.rows) - unread
        return (
            f"COULD NOT READ - {unread} of {len(report.rows)} backup checks unreadable; "
            f"{measured} measured — {reds} RED"
        )
    return f"{len(report.rows)} backup checks measured — {reds} RED"


def render(report: HealthReport) -> str:
    """The headline naming the count, then every row and problem beneath it."""
    lines = [_headline(report)]
    lines += [f"  {problem}" for problem in report.problems]
    for row in report.rows:
        lines.append(f"  {row.name:<17} {row.status:<8} {row.detail}")
    return "\n".join(lines)


__all__ = [
    "BACKUP_UNIT",
    "COULD_NOT_READ",
    "EXIT_COULD_NOT_READ",
    "EXIT_MEASURED",
    "EXIT_NOT_CONFIGURED",
    "FREE_SPACE_FACTOR",
    "OK",
    "RED",
    "RUNNING",
    "SNAPSHOT_MAX_AGE",
    "DEFAULT_RESTORE_MARKER_DIR",
    "RESTORE_DRILLS",
    "RESTORE_MAX_AGE",
    "BackupHealthConfig",
    "HealthReport",
    "RestoreDrill",
    "Row",
    "check_health",
    "directory_bytes",
    "disk_free",
    "local_now",
    "preflight",
    "render",
    "run_command",
]
