ABOUTME: Overview + usage for the WSL resilience scripts (Windows-side PowerShell, Linux-side restic home backup and scratchpad janitor).
ABOUTME: Canonical source lives here in OverSteward; Install-WslResilience.ps1 deploys to a Windows path.

# WSL Resilience (`ops/wsl/`)

PowerShell tooling so a WSL **app** update can never silently wipe the Linux
environment again (origin: microsoft/WSL #40616, 2026-06-17). Full failure
signature, recovery paths, and policy: [`documentation/runbooks/wsl-recovery.md`](../../documentation/runbooks/wsl-recovery.md).

These are **Windows-side** scripts. This repo (in WSL) is the canonical source;
`Install-WslResilience.ps1` copies them to a Windows-native folder so Task
Scheduler can run them even when WSL itself is broken.

## Division of labor

- **Built in-repo (safe, version-controlled):** all four scripts + the runbook.
- **You run on Windows (system-touching — review first):**
  `Install-WslResilience.ps1` (registers the logon task) and, optionally,
  `Set-WslUpdatePolicy.ps1 -Apply` (elevated; writes a Store policy key).
  Nothing here runs automatically until you install it.

## The scripts

| Script | What it does | Who runs it |
|---|---|---|
| `Test-WslIntegrity.ps1` | The gate and logon canary: `system.vhd` + `modules.vhd` present/non-empty, `wsl -l -v` responds, and the C: mirror of `restic.last-ok` in `-StateDir` at most 48 h old (`RESTIC:`). Reads only C:, so it alerts with the distro dead. `-PlatformOnly` (used by `Update-WslSafely.ps1`) skips the backup check. Exit 0/1. Read-only, safe to run anytime. | auto (logon task, 30 min after logon) + you |
| `Update-WslSafely.ps1` | Run **instead of** `wsl --update`: snapshot → update → gate → auto `--rollback` on failure. | you, monthly |
| `Set-WslUpdatePolicy.ps1` | Reports update-control state; `-Apply` (elevated) disables Store auto-download. Best-effort. | you, once |
| `install-restic.sh`, `home-backup.{service,timer}` | Linux side: install the pinned restic binary, and the systemd `--user` timer for the daily `/home/natha` backup and its rebuild manifest. See below. | you, once |
| `Install-WslResilience.ps1` | Deploys the scripts to `%LOCALAPPDATA%\WslResilience` and registers the logon-integrity task. It removes the retired full-distro export tasks (monthly, and weekly before it) and their deployed script if an earlier install left them. The logon task waits 30 minutes, so a `home-backup.timer` catch-up started soon after logon finishes before the marker is judged, and its dialog shows the gate's own output. | you, once; again after any script change |

## Quick start (from Windows PowerShell, with WSL running so this path resolves)

```powershell
cd \\wsl.localhost\Ubuntu-24.04\home\natha\OverSteward\ops\wsl   # (after merge to master)

# 1. See current state, no changes:
powershell -NoProfile -ExecutionPolicy Bypass -File .\Test-WslIntegrity.ps1

# 2. Install the logon integrity check (and remove any retired backup task):
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-WslResilience.ps1

# 3. (optional, elevated) reduce silent Store updates:
#    Start an elevated PowerShell, then:
#    .\Set-WslUpdatePolicy.ps1 -Apply
```

From then on: the integrity gate alerts after logon if a future update breaks
the platform or the restic backup falls behind, and you update monthly via
`Update-WslSafely.ps1`.

## Why there is no full-distro export

Until OS#895 a monthly full export of the distro was the rebuild point. Taking
one terminates every process in the distro, so it ran only when a readiness
gate found the distro idle, and an estate that runs sessions and test
containers around the clock is never idle: from 2026-10-20 every nightly
attempt was skipped. The rebuild point now travels inside the daily restic
backup as the rebuild manifest (below), which needs no idle distro.
`Install-WslResilience.ps1` unregisters the export tasks. The last archive on
`E:\WSLBackups` stays until Nathan removes it; nothing reads it any more.

## The daily home backup: restic, with the distro running

Linux-side, not PowerShell. `scripts/backup_home.py` (service
`oversteward.backup.home`) backs up `/home/natha` to the restic repository at
`/mnt/e/WSLBackups/restic` every day at 04:00 through `home-backup.timer`
(`Persistent=true`, so a day the laptop was closed runs at the next boot).

- **Rebuild manifest first** (`oversteward.backup.manifest`): before restic
  starts, the run captures what a fresh distro is rebuilt from into
  `~/.local/state/oversteward/rebuild-manifest/`, inside the backed-up tree:
  `dpkg-selections.txt` (`dpkg --get-selections`), `apt-mark-manual.txt`
  (`apt-mark showmanual`), `systemd-enabled-units.txt`
  (`systemctl list-unit-files --state=enabled`), `os-release`, `wsl.conf`,
  `apt/` (`sources.list`, `sources.list.d`, `preferences.d`, `keyrings`,
  `trusted.gpg.d` from `/etc/apt`, whichever exist) and `usr-share-keyrings/`.
  It is built in a `.partial` directory and renamed into place only when
  every entry is written. A command that fails or prints nothing, a missing
  `os-release` or `wsl.conf`, no apt source, or a file that cannot be read
  fails the run (exit 1, `FAILED - manifest`) before restic starts, so no
  marker is written and the previous manifest is left as it was. The rebuild
  from it is `documentation/runbooks/wsl-recovery.md` §4.

- **Excluded** (regenerable): `~/.claude/tmp`, `~/.cache`, `~/.ollama`, `~/.npm`,
  `~/.vscode-server`, `~/grantspider/data/irs_cache`, and every `.venv` and
  `node_modules` at any depth.
- **Retention:** keeps the last snapshot of each of the last 14 days, 8 weeks and
  6 months, then prunes (`RETENTION` in `oversteward.backup.home`).
- **Self-verifying:** after the backup and prune, one git object (a loose object
  or pack written before the backup started; git never rewrites those) is
  restored from the new snapshot to a temp directory and its sha256 compared
  with the source. Only then is the marker `restic.last-ok` (timestamp and
  snapshot id) written, twice and byte-identical: first the **mirror** beside
  the key, `C:\Users\natha\AppData\Local\WslResilience\restic.last-ok`, then
  the primary, `~/.local/state/oversteward/backup/restic.last-ok`. Each goes
  through a `.partial` file renamed into place. The mirror sits on C: so a
  Windows-side check can read it while the distro is dead. A mirror that cannot
  be written fails the run (exit 1, `FAILED - marker`) and no primary marker is
  written, so the primary never records a success the mirror lacks.
- **Key:** `C:\Users\natha\AppData\Local\WslResilience\restic.key`
  (`/mnt/c/...` from WSL), passed to restic as `--password-file` and never read
  or printed by the script. It must not live inside the backed-up tree, or the
  snapshot would carry the key beside the repository it unlocks; the script
  refuses a key there.
- **Exit codes:** 0 ok; 1 a step failed (the manifest could not be captured in
  full, a restic error, a source file could not be read, the restore did not
  match, the mirror could not be written) and no primary marker is written;
  2 not configured (key, repository, restic or source missing, or a manifest
  directory outside the source or under an excluded tree), nothing attempted.
  Read the reason with `journalctl --user -u home-backup`.

Set up once, after this merges and the primary checkout has pulled:

```bash
cd /home/natha/OverSteward
ops/wsl/install-restic.sh                       # pinned restic -> ~/.local/bin, sha256-checked

# The key: random, outside /home, copied into the password manager.
K=/mnt/c/Users/natha/AppData/Local/WslResilience/restic.key
mkdir -p "$(dirname "$K")"
( umask 077 && head -c 48 /dev/urandom | base64 -w0 > "$K" )

~/.local/bin/restic init --repo /mnt/e/WSLBackups/restic --password-file "$K"
.venv/bin/python scripts/backup_home.py         # first run by hand; expect exit 0

cp ops/wsl/home-backup.service ops/wsl/home-backup.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now home-backup.timer
```

Restore a path: `restic restore latest --repo /mnt/e/WSLBackups/restic
--password-file <key> --target /tmp/restore --include /home/natha/<path>`.
Without the key the repository cannot be read, so the password-manager copy is
the only way back after a Windows rebuild.

## The health sweep: is the backup current and complete?

`scripts/backup_health.py` (service `oversteward.backup.health`) is a
session-start sweep in `CLAUDE.md`. It runs inside the distro, writes nothing,
and prints six named rows under a headline that names the count,
`6 backup checks measured — N RED`:

| Row | RED when |
|---|---|
| `snapshot` | the repository's latest snapshot (`restic snapshots --json --latest 1 --no-lock`) is older than 48 h, dated in the future, or absent. Reads **RUNNING**, not RED, while `home-backup.service` is active or activating. |
| `verified restore` | `restic.last-ok` is absent, unparseable, older than 48 h or in the future; it names a snapshot other than the repository's latest; or its C: mirror is absent or differs ("logon canary blind"). |
| `manifest` | the latest snapshot (`restic ls --json --no-lock <id> <manifest dir>`) holds no rebuild manifest, lacks one of its entries or holds one as the wrong type, or its oldest entry was captured more than 48 h ago or is dated in the future. |
| `E: free` | free space on the drive holding the repository is below 1.0 times the repository's size on disk (its files summed): the room a fresh repository needs to take a full copy of the latest snapshot if this one has to be replaced, since this repository already stores that snapshot inside its own size. An empty repository is RED too. |
| `AG restore`, `GS restore` | that product database's restore marker (contract below) is absent, unparseable, dated in the future, records a dump dated after its restore, or is older than 35 days. Absent is RED, not a note: a restore is proven only by a drill that passed. Every RED names the drill command that clears it. |

The logon canary reads the same marker from Windows, so a dead distro still
alerts: `Test-WslIntegrity.ps1` fails on the C: mirror over 48 h (absent,
unparseable or future-dated too). The threshold is the sweep's, pinned equal
by `tests/backup/test_test_wsl_integrity_ps1.py`. The manifest and free-space
rows are the sweep's alone.

Exit codes: **0** measured, RED rows included; **1** could not read (E: not
mounted, restic or systemctl exited non-zero, unparseable output, the
repository could not be sized, a restore marker that exists but cannot be
read, or the sweep crashed); **2** not
configured (restic, the key, or the repository with its parent present,
missing). A not-configured or unmounted sweep prints no rows at all, the restore
rows included.

### The restore marker: the contract a product-database drill writes

aigranthelper and grantspider each prove their production database restores
with a drill: it restores the newest dump into a throwaway local database and
asserts what it finds. A drill that passes writes one marker, and the
`AG restore` and `GS restore` rows read it. This section is the whole
interface; a drill implements it from this text alone.

**Path.** One file per repo, in one directory:

| Row | Repo | Marker | Drill command the row names |
|---|---|---|---|
| `AG restore` | aigranthelper | `~/.local/state/estate-restore/aigranthelper.last-ok` | `python manage.py restore_drill` |
| `GS restore` | grantspider | `~/.local/state/estate-restore/grantspider.last-ok` | `grantspider backup drill` |

`~` is the home directory of the user who runs the sweep, `/home/natha` on
this laptop. The drill must therefore run in this WSL distro as that user. A
drill run anywhere else (a cloud scheduler, a container with its own home)
writes nothing the sweep can see and clears nothing. The drill creates the
directory if it is missing (`mkdir -p`).

**When.** Only on a pass: after every assertion the drill makes has passed,
its own clean-up checks included, as the drill's last act. On any failure,
skip or crash it writes nothing, and it never deletes or edits a marker that
is already there: the marker records the last restore that passed.

**Format.** UTF-8 text, exactly one line, ending in a single LF (`\n`), holding
three fields separated by single ASCII spaces, in this order:

| # | Field | Type and meaning |
|---|---|---|
| 1 | `restored_at` | When the drill passed: the moment the marker is written. An ISO-8601 datetime in UTC, to the second, written `YYYY-MM-DDTHH:MM:SS+00:00` (Python: `datetime.now(timezone.utc).isoformat(timespec="seconds")`). |
| 2 | `dump_created_at` | The dump's creation time: the dump object's `LastModified` as reported by the same S3-compatible bucket listing the drill chose the dump from, converted to UTC and truncated to whole seconds. Same format as field 1. |
| 3 | `dump_key` | The dump's key: the object key within its bucket, exactly as that listing reports it. No bucket name, no `s3://` or `b2://` scheme, no leading `/`. It must hold no whitespace; a drill whose dump key does contain whitespace fails rather than write the marker. |

**Atomic write.** Write the whole line to `<repo>.last-ok.partial` in the
same directory, then rename it over `<repo>.last-ok` (`os.replace`,
`Path.replace`). Never write the marker in place: a reader must see the old
marker or the new one, never half of one. There is no C: mirror, because the
logon canary does not read these markers.

Example file, `~/.local/state/estate-restore/grantspider.last-ok`:

```text
2026-11-20T15:42:07+00:00 2026-11-15T03:00:41+00:00 db-backups/research/20261115T030000Z_scheduled.dump
```

**How the sweep reads it.** Freshness is judged on `restored_at` alone, held to
35 days. The dump's own age is not judged here: a drill that needs a recent
dump asserts that itself and fails.

| The marker | The row |
|---|---|
| absent | **RED**, "no restore drill has passed" |
| present but cannot be read (permissions, a directory in its place) | **COULD NOT READ**, and the sweep exits 1 |
| not UTF-8; once one final LF or CRLF is removed, not exactly three non-empty fields separated by single spaces, or any other whitespace left (a tab, a CR, a second line); a timestamp `datetime.fromisoformat` rejects or one with no UTC offset | **RED**, "marker unparseable" |
| `dump_created_at` later than `restored_at` | **RED**, the dump is dated after the restore |
| `restored_at` later than the sweep's clock | **RED**, in the future |
| `restored_at` more than 35 days before the sweep's clock | **RED**; exactly 35 days is still OK |
| anything else | **OK**, naming the key, the dump time, the restore time and its age |

Every RED restore row ends by naming the drill command that clears it. The
reader accepts any explicit UTC offset; the writer always writes `+00:00`.

The format follows `restic.last-ok`: one line, space-separated fields, the
timestamp first, written through a `.partial` file renamed into place. It
differs in fixing the zone to UTC, because two repos write it, from hosts and
containers whose local zones need not agree.

**A RED restore row is cleared by a session running that repo's drill, never
by an operator step.** Running a drill is not something only Nathan can do.

## The scratchpad janitor

Linux-side. Every Claude Code session writes under
`~/.claude/tmp/claude-1000/<slug>/<uuid>/` and nothing removes it, so the tree
grows without bound (43 GB in 1,691 session dirs, measured 2026-10-14), and the
VHDX it lives in never gives the space back to C: on its own.
`scripts/scratchpad_janitor.py` (service `oversteward.janitor.scratchpad`) runs
daily at 02:30 through `scratchpad-janitor.timer` (`Persistent=true`) and
deletes a `<slug>/<uuid>/` dir only when **all** of these hold:

- its newest regular file is at least 7 days old (`--days`; the dir's own mtime
  is not its age, because a file written two levels down does not change its
  top directory's mtime);
- no process it can inspect has its cwd, executable, an open file or a mapped
  file inside it
  (read from `/proc/<pid>` before the sweep and again just before each delete,
  so a session resumed mid-sweep is kept; on 2026-10-14 every running session
  held its own `<uuid>/tasks` open). The kernel withholds some processes of
  this uid from it: a non-dumpable one, whose `fd` directory it hands to root,
  and one with a capability or gid the janitor lacks (`systemd --user`, or
  anything started from an `sg docker` / `newgrp` shell), whose `cwd`, `exe`
  and `fd` links it lists but refuses to read (`EACCES`), and sometimes whose
  `maps`. Only the session managers `systemd` and `(sd-pam)` are tolerated:
  they are named on the `not inspected` line, and what they hold is unseen. It
  cannot see other uids'
  processes (root daemons, `sudo`), other WSL distros' (Docker Desktop's
  containers) or Windows-side access over 9p;
- it holds no git repository. Walking it without following symlinks, any entry
  named `.git` (directory, file or symlink) or any directory holding `HEAD`
  beside `objects/` and `refs/` (a bare or `--separate-git-dir` repository,
  whatever its name) keeps the whole dir as `SKIPPED`, and its row names the
  first marker found: "holds a git repository; remove it by hand or through
  worktree_doctor if it is a registered worktree". The janitor does not try to
  judge whether the repository is tied to a checkout outside the dir: git can
  make that tie without leaving any trace inside it (a `--separate-git-dir`
  repository records nothing about its checkout), so any repository is left
  for a person to remove. The cost is disk: in the 2026-10-14 dry run, 26 dirs
  past the age threshold were skipped this way, holding 3.7 GB.

It refuses, and deletes nothing, when it cannot see:

- a process of this uid whose own `fd` directory cannot be listed, any other
  withheld process (above), or a running `claude` holding nothing under the
  root makes the scan blind: it exits **1**, naming the process. A process of
  this uid that withholds its files is first read again, up to five times a
  tenth of a second apart, since one can be withheld for a moment only, and one
  that has exited but was not reaped holds nothing (OS#602);
- a dir it cannot list is `UNREADABLE`, kept, and exits **1**, as is a dir
  whose pre-delete `/proc` re-check went blind; a delete that stops partway is
  `PARTIAL` and exits **1**;
- a root that is missing, not a directory or a symlink, or `--days` below 1,
  exits **2**.

Everything under the root that is not a `<slug>/<uuid>/` directory (loose
files, `base1/`-style dirs, symlinks) is counted as unrecognised and never
touched. Without `--apply` it only reports (`WOULD-PRUNE`); the unit passes
`--apply`.

Install once, after this merges and the primary checkout has pulled:

```bash
cd /home/natha/OverSteward
.venv/bin/python scripts/scratchpad_janitor.py   # dry run first; read the report
cp ops/wsl/scratchpad-janitor.service ops/wsl/scratchpad-janitor.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now scratchpad-janitor.timer
```

`journalctl --user -u scratchpad-janitor` shows every dir with its size, age and
verdict, the totals, free space on `/mnt/c`, and the size of `ext4.vhdx`.

### Compacting the VHDX

Deleting files frees space inside the distro, not on C:. When the report prints
`COMPACT ADVISED` (the VHDX is more than 20 GB larger than the bytes `/` uses),
compact it from Windows, with nothing running in the distro:

```powershell
wsl --shutdown
# then, in an elevated (Administrator) prompt:
diskpart
```

```text
select vdisk file="C:\Users\natha\AppData\Local\wsl\<distro-guid>\ext4.vhdx"
attach vdisk readonly
compact vdisk
detach vdisk
exit
```

Find `<distro-guid>` with `ls /mnt/c/Users/natha/AppData/Local/wsl/*/ext4.vhdx`
from WSL before the shutdown; it is the glob the janitor measures. `diskpart` needs Administrator, which is why this stays a manual
step rather than part of the scheduled tasks.

## Uninstall

```powershell
Unregister-ScheduledTask -TaskName 'WSL Integrity Check' -Confirm:$false
Remove-Item -Recurse -Force "$env:LOCALAPPDATA\WslResilience"
# and, if you set it, revert the Store policy key (value 4 or delete it).
```
