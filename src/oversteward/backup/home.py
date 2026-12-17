# ABOUTME: MIDDLE service for the daily live restic backup of /home — manifest, snapshot, prune, proven restore.
# ABOUTME: restic.last-ok is written only after the rebuild manifest and a sha256-checked restore both held.

"""Back up ``/home/natha`` with restic while the distro runs, and prove it worked.

One run is five steps, each of which must succeed before the next starts:

0. Capture the rebuild manifest (:mod:`oversteward.backup.manifest`) into its
   directory under the source, so the snapshot carries the system layer a
   fresh distro is rebuilt from. A manifest that cannot be captured in full
   fails the run before restic starts.
1. ``restic backup`` of the source, with the regenerable trees excluded.
2. ``restic forget`` with the retention policy and ``--prune``.
3. Restore one randomly chosen file from the *new* snapshot into a temporary
   directory and compare its sha256 against the source. The file is a git
   object (a loose object or a pack) written before the backup started: git
   names those files by their content and never rewrites them in place, so the
   source cannot have changed between the snapshot and the compare. ``git gc``
   can delete one in that window; that fails the run rather than passing it.
4. Write ``restic.last-ok`` (timestamp and snapshot id): first a byte-identical
   mirror in ``mirror_dir`` on C: (by default the key's directory), then the
   primary in the state directory. The mirror is on C: so a Windows-side check
   can read it while the distro is dead (no such reader exists yet; the backup
   health sweep compares the two). Writing it first means a primary marker
   never claims a success the mirror does not also record.

The key is only ever passed to restic as ``--password-file <path>``; this module
never opens it. It must live outside the backed-up tree, or the snapshot would
carry the key beside the repository it unlocks.

Exit codes:

* **0** — ok: snapshot taken, retention applied, restore verified, marker written.
* **1** — failed: the manifest could not be captured in full, a restic step
  failed, a source file could not be read, the restore did not match, or the
  mirror marker could not be written. No primary marker is written.
* **2** — not configured: the key, the repository, restic or the source is
  missing, or the manifest directory lies outside the backed-up source, so
  nothing was attempted. Never reads as ok.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from oversteward.backup import manifest

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_NOT_CONFIGURED = 2

DEFAULT_SOURCE = Path.home()
DEFAULT_REPOSITORY = Path("/mnt/e/WSLBackups/restic")
DEFAULT_PASSWORD_FILE = Path("/mnt/c/Users/natha/AppData/Local/WslResilience/restic.key")
DEFAULT_STATE_DIR = Path.home() / ".local" / "state" / "oversteward" / "backup"
DEFAULT_RESTIC = Path.home() / ".local" / "bin" / "restic"

LAST_OK_NAME = "restic.last-ok"

#: Regenerable trees directly under the source, anchored to it.
SOURCE_EXCLUDES: tuple[str, ...] = (
    ".claude/tmp",
    ".cache",
    ".ollama",
    ".npm",
    ".vscode-server",
    "grantspider/data/irs_cache",
)

#: Build trees excluded wherever they appear.
ANYWHERE_EXCLUDES: tuple[str, ...] = (".venv", "node_modules")

RETENTION: tuple[str, ...] = (
    "--keep-daily", "14",
    "--keep-weekly", "8",
    "--keep-monthly", "6",
    "--prune",
)

#: Content-addressed files that git writes once and never changes in place.
VERIFY_GLOBS: tuple[str, ...] = ("*/.git/objects/??/*", "*/.git/objects/pack/*.pack")

_ERROR_LINES_SHOWN = 10
_RESTIC_UNREADABLE = 3


@dataclass(frozen=True, slots=True)
class HomeBackupConfig:
    """Where the backup reads from, writes to, and records success."""

    source: Path = DEFAULT_SOURCE
    repository: Path = DEFAULT_REPOSITORY
    password_file: Path = DEFAULT_PASSWORD_FILE
    state_dir: Path = DEFAULT_STATE_DIR
    restic: Path = DEFAULT_RESTIC
    #: Where the marker's mirror goes; ``None`` means the password file's directory.
    mirror_dir: Path | None = None
    #: Where the rebuild manifest goes; ``None`` means its place under the source.
    manifest_dir: Path | None = None

    @property
    def mirror(self) -> Path:
        """The directory the marker is mirrored into."""
        return self.mirror_dir if self.mirror_dir is not None else self.password_file.parent

    @property
    def manifest(self) -> Path:
        """The directory the rebuild manifest is captured into."""
        if self.manifest_dir is not None:
            return self.manifest_dir
        return self.source / manifest.MANIFEST_RELATIVE


@dataclass(frozen=True, slots=True)
class RunResult:
    """What one restic invocation returned."""

    returncode: int
    stdout: str
    stderr: str


@dataclass(frozen=True, slots=True)
class BackupOutcome:
    """The verdict of one run: an exit code, a headline, and the lines behind it."""

    exit_code: int
    headline: str
    details: tuple[str, ...] = ()


class StepFailed(Exception):
    """A step did not succeed; its message is the headline's reason."""

    def __init__(self, step: str, reason: str, details: Sequence[str] = ()) -> None:
        super().__init__(f"{step}: {reason}")
        self.step = step
        self.reason = reason
        self.details = tuple(details)


Runner = Callable[[Sequence[str]], RunResult]
Chooser = Callable[[Sequence[Path]], Path]
Capturer = Callable[[Path], object]


def run_command(argv: Sequence[str]) -> RunResult:
    """Run ``argv`` to completion with no timeout; a missing program is exit 127."""
    try:
        proc = subprocess.run(list(argv), capture_output=True, text=True, check=False)
    except OSError as exc:
        return RunResult(127, "", f"{argv[0]}: {exc}")
    return RunResult(proc.returncode, proc.stdout, proc.stderr)


def exclude_patterns(source: Path) -> list[str]:
    """restic ``--exclude`` patterns: source-level trees anchored, build trees anywhere."""
    return [str(source / rel) for rel in SOURCE_EXCLUDES] + list(ANYWHERE_EXCLUDES)


def _is_excluded(path: Path, source: Path) -> bool:
    rel = path.relative_to(source)
    if any(rel.is_relative_to(anchored) for anchored in SOURCE_EXCLUDES):
        return True
    return any(part in ANYWHERE_EXCLUDES for part in rel.parts)


def verify_candidates(source: Path, started: float) -> list[Path]:
    """Git objects under ``source`` that the snapshot must hold, sorted.

    A candidate is a regular file (not a symlink) matching :data:`VERIFY_GLOBS`,
    last modified before ``started`` (so it existed when the backup began), and
    outside every excluded tree.
    """
    found: set[Path] = set()
    for pattern in VERIFY_GLOBS:
        for path in source.glob(pattern):
            if path.is_symlink() or not path.is_file() or _is_excluded(path, source):
                continue
            if path.stat().st_mtime < started:
                found.add(path)
    return sorted(found)


def capture_manifest(target: Path) -> tuple[str, ...]:
    """Capture the rebuild manifest from this distro into ``target``."""
    return manifest.capture(target, run_command)


def _manifest_problem(config: HomeBackupConfig) -> str | None:
    """Why the manifest would not reach the snapshot, or ``None`` when it would."""
    source = config.source.resolve()
    target = config.manifest.resolve()
    if not target.is_relative_to(source) or target == source:
        return f"manifest dir {config.manifest} is not inside the backed-up source {config.source}"
    if _is_excluded(target, source):
        return f"manifest dir {config.manifest} is under an excluded tree"
    return None


def preflight(config: HomeBackupConfig) -> list[str]:
    """Everything missing before a run can start; empty means configured."""
    problems = []
    if not (config.restic.is_file() and os.access(config.restic, os.X_OK)):
        problems.append(f"restic binary not found at {config.restic} (ops/wsl/install-restic.sh)")
    if not config.password_file.is_file() or config.password_file.stat().st_size == 0:
        problems.append(f"password file missing or empty: {config.password_file}")
    elif config.password_file.resolve().is_relative_to(config.source.resolve()):
        problems.append(f"password file {config.password_file} is inside the backed-up source")
    if not (config.repository / "config").is_file():
        problems.append(f"{config.repository} is not an initialised restic repository")
    if not config.source.is_dir():
        problems.append(f"source directory missing: {config.source}")
    elif problem := _manifest_problem(config):
        problems.append(problem)
    return problems


def _restic(config: HomeBackupConfig, *args: str) -> list[str]:
    return [
        str(config.restic),
        *args,
        "--repo", str(config.repository),
        "--password-file", str(config.password_file),
    ]


def _tail(text: str) -> str:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


def _unreadable_items(stderr: str) -> list[str]:
    items = []
    for line in stderr.splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(message, dict) and message.get("message_type") == "error":
            items.append(str(message.get("item") or message.get("error", {}).get("message")))
    return items


def _summary(stdout: str) -> dict | None:
    for line in reversed(stdout.splitlines()):
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(message, dict) and message.get("message_type") == "summary":
            return message
    return None


def _backup(config: HomeBackupConfig, run: Runner) -> dict:
    excludes = [arg for pattern in exclude_patterns(config.source) for arg in ("--exclude", pattern)]
    result = run(_restic(config, "backup", str(config.source), "--json", "--quiet", *excludes))
    if result.returncode == _RESTIC_UNREADABLE:
        items = _unreadable_items(result.stderr)
        shown = [f"unreadable: {item}" for item in items[:_ERROR_LINES_SHOWN]]
        raise StepFailed("backup", f"{len(items)} source file(s) could not be read", shown)
    if result.returncode != 0:
        raise StepFailed("backup", f"restic exited {result.returncode}: {_tail(result.stderr)}")
    summary = _summary(result.stdout)
    if summary is None or not summary.get("snapshot_id"):
        raise StepFailed("backup", "restic reported no snapshot")
    return summary


def _forget(config: HomeBackupConfig, run: Runner) -> None:
    result = run(_restic(config, "forget", *RETENTION, "--quiet"))
    if result.returncode != 0:
        raise StepFailed("forget", f"restic exited {result.returncode}: {_tail(result.stderr)}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify(
    config: HomeBackupConfig, run: Runner, snapshot_id: str, choose: Chooser, started: float
) -> tuple[Path, str]:
    candidates = verify_candidates(config.source, started)
    if not candidates:
        raise StepFailed("verify", f"no git object under {config.source} to restore and compare")
    chosen = choose(candidates)
    with tempfile.TemporaryDirectory(prefix="home-backup-verify-") as target:
        result = run(_restic(config, "restore", snapshot_id, "--target", target,
                             "--include", str(chosen), "--quiet"))
        if result.returncode != 0:
            raise StepFailed("verify", f"restic restore exited {result.returncode}: "
                                       f"{_tail(result.stderr)}")
        restored = Path(target) / chosen.relative_to(chosen.anchor)
        if not restored.is_file():
            raise StepFailed("verify", f"snapshot {snapshot_id[:8]} did not restore {chosen}")
        got = _sha256(restored)
    try:
        want = _sha256(chosen)
    except FileNotFoundError:
        raise StepFailed("verify", f"{chosen} vanished before the compare (git gc?)") from None
    if got != want:
        raise StepFailed("verify", f"sha256 mismatch on {chosen}: restored {got}, source {want}")
    return chosen, want


def _replace_marker(directory: Path, text: str) -> Path:
    marker = directory / LAST_OK_NAME
    partial = directory / f"{LAST_OK_NAME}.partial"
    partial.write_text(text, encoding="utf-8")
    partial.replace(marker)
    return marker


def _write_last_ok(config: HomeBackupConfig, stamp: datetime, snapshot_id: str) -> Path:
    """Write the mirror, then the primary; a mirror that cannot be written stops both."""
    text = f"{stamp.isoformat(timespec='seconds')} {snapshot_id}\n"
    try:
        _replace_marker(config.mirror, text)
    except OSError as exc:
        raise StepFailed("marker", f"mirror {config.mirror} not written: {exc}") from None
    config.state_dir.mkdir(parents=True, exist_ok=True)
    return _replace_marker(config.state_dir, text)


def _ok_headline(config: HomeBackupConfig, summary: dict, chosen: Path, digest: str) -> str:
    mib = 1024 * 1024
    seconds = float(summary.get("total_duration") or 0)
    processed = int(summary.get("total_bytes_processed") or 0)
    rate = processed / mib / seconds if seconds else 0.0
    return (
        f"OK - snapshot {summary['snapshot_id'][:8]} of {config.source}: "
        f"{summary.get('files_new', 0)} new, {summary.get('files_changed', 0)} changed, "
        f"{int(summary.get('data_added') or 0) / mib:.1f} MiB added, "
        f"{processed / mib:.1f} MiB read in {seconds:.0f}s ({rate:.1f} MiB/s); "
        f"retention applied; restore of {chosen.relative_to(config.source)} verified "
        f"(sha256 {digest[:12]})"
    )


def _capture(config: HomeBackupConfig, capture: Capturer) -> None:
    try:
        capture(config.manifest)
    except manifest.ManifestFailed as failure:
        raise StepFailed("manifest", str(failure)) from None


def run_backup(
    config: HomeBackupConfig = HomeBackupConfig(),
    run: Runner = run_command,
    choose: Chooser = random.SystemRandom().choice,
    now: Callable[[], datetime] = datetime.now,
    capture: Capturer = capture_manifest,
) -> BackupOutcome:
    """Run manifest, backup, forget, verify and the marker in order; stop at the first failure."""
    problems = preflight(config)
    if problems:
        return BackupOutcome(
            EXIT_NOT_CONFIGURED,
            f"NOT CONFIGURED - {len(problems)} problem(s); nothing backed up",
            tuple(problems),
        )
    started = now().timestamp()
    try:
        _capture(config, capture)
        summary = _backup(config, run)
        _forget(config, run)
        chosen, digest = _verify(config, run, summary["snapshot_id"], choose, started)
        marker = _write_last_ok(config, now(), summary["snapshot_id"])
    except StepFailed as failure:
        return BackupOutcome(
            EXIT_FAILED, f"FAILED - {failure.step}: {failure.reason}", failure.details
        )
    return BackupOutcome(
        EXIT_OK,
        _ok_headline(config, summary, chosen, digest),
        (
            f"manifest: {config.manifest}",
            f"marker: {marker}",
            f"mirror: {config.mirror / LAST_OK_NAME}",
        ),
    )


def render(outcome: BackupOutcome) -> str:
    """The headline, then each detail line indented beneath it."""
    return "\n".join([outcome.headline, *(f"  {line}" for line in outcome.details)])


__all__ = [
    "ANYWHERE_EXCLUDES",
    "DEFAULT_PASSWORD_FILE",
    "DEFAULT_REPOSITORY",
    "DEFAULT_RESTIC",
    "DEFAULT_SOURCE",
    "DEFAULT_STATE_DIR",
    "EXIT_FAILED",
    "EXIT_NOT_CONFIGURED",
    "EXIT_OK",
    "LAST_OK_NAME",
    "RETENTION",
    "SOURCE_EXCLUDES",
    "VERIFY_GLOBS",
    "BackupOutcome",
    "Capturer",
    "HomeBackupConfig",
    "RunResult",
    "StepFailed",
    "capture_manifest",
    "exclude_patterns",
    "preflight",
    "render",
    "run_backup",
    "run_command",
    "verify_candidates",
]
