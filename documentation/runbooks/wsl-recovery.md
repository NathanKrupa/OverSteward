ABOUTME: Runbook + policy for surviving a WSL platform-update wipe (microsoft/WSL #40616 class).
ABOUTME: Failure signature, minutes-not-hours diagnosis, three recovery paths, and the standing resilience policy.

# WSL Resilience — Recovery Runbook & Policy

**Origin:** On 2026-06-17 a WSL **app** auto-update (the 2.7.x line) broke the
Linux environment on this Windows 11 Home machine. It cost ~4 hours and risked
total data loss. Root cause was **not** our code, antivirus, or the distro — it
was [microsoft/WSL #40616](https://github.com/microsoft/WSL/issues/40616) /
[#40488](https://github.com/microsoft/WSL/issues/40488): an interrupted WSL
2.7.3 update silently left `C:\Program Files\WSL\system.vhd` and
`C:\Program Files\WSL\tools\modules.vhd` missing, so every distro failed VM
creation. Data survived only because `ext4.vhdx` is independent of the app
binaries — and **there was no backup.** This runbook + the `ops/wsl/` scripts
exist so this class of failure cannot recur silently and recovery is fast and
data-safe.

---

## 1. Failure signature — recognize it in seconds

You are almost certainly hitting this class if **all** of these are true:

- Launching any distro errors with
  `Wsl/Service/CreateInstance/CreateVm/MountVhd/HCS/ERROR_FILE_NOT_FOUND`
  (the message names a missing `system.vhd`).
- **Docker Desktop also fails to start** at the same time (it runs on WSL2, so
  it dies with the same root cause — a strong tell it's the platform, not one
  distro).
- A WSL app update happened recently (Store update, Windows Update, or a manual
  `wsl --update`), possibly interrupted by a reboot/shutdown.

## 2. Diagnose — one command

From PowerShell:

```powershell
'system.vhd : ' + (Test-Path 'C:\Program Files\WSL\system.vhd')
'modules.vhd: ' + (Test-Path 'C:\Program Files\WSL\tools\modules.vhd')
wsl --version
```

Either path `False` ⇒ confirmed #40616-class. (`ops/wsl/Test-WslIntegrity.ps1`
automates this and exits non-zero when broken. It also fails when the restic
backup is behind, named `RESTIC:`; `-PlatformOnly` checks only the VHDs and WSL.)

## 3. Recover — three paths, fastest first

**Path A — Roll back the WSL app (try first, ~2 min).**
```powershell
wsl --update --rollback
```
Then re-run the diagnosis. Rolling back to the last-good build (e.g. **2.6.3.0**,
the version confirmed healthy in #40616) restores the missing VHDs. If healthy,
**stop here** and do not re-update until the target build is confirmed fixed.

**Path B — Repair the install (if rollback won't run).**
Download the matching WSL release MSI from
<https://github.com/microsoft/WSL/releases>, exit Docker Desktop, right-click
the installer → **Show more options** → **Repair**. Re-run the diagnosis.

**Path C — Reinstall + rebuild from the restic backup (if A and B fail).**
This is why we keep the backup: the daily restic repository at
`E:\WSLBackups\restic` holds `/home/natha` as of the last verified backup, and
with it the **rebuild manifest** of the system layer, captured just before each
snapshot into `~/.local/state/oversteward/rebuild-manifest/`: the package
selections, the packages installed by name, the apt sources, preferences and
keys, `/etc/wsl.conf`, the enabled system units and the release
([the daily home backup](../../ops/wsl/README.md#the-daily-home-backup-restic-with-the-distro-running)).
Your data may also still be in the old `ext4.vhdx`: `wsl --unregister` deletes
it, so copy it aside before unregistering anything.

1. Repair or reinstall the WSL app (uninstall it, reboot, reinstall from the
   MSI above), then confirm the platform is healthy:
   ```powershell
   wsl --status
   ```
2. Get the restic key. It is
   `C:\Users\natha\AppData\Local\WslResilience\restic.key`; if C: was
   rebuilt it is gone, and the **copy in Nathan's password manager** is the
   only way back into the repository. Write that copy to the same path, as
   one line, before restoring.
3. **A fresh distro and restic.** `wsl --install -d Ubuntu-24.04`, creating the
   user `natha` when it asks. Inside it, install the pinned restic from the
   public repo (the checkout is not back yet):
   ```bash
   curl -fsSLO https://raw.githubusercontent.com/NathanKrupa/OverSteward/master/ops/wsl/install-restic.sh
   bash install-restic.sh                      # pinned, sha256-checked -> ~/.local/bin/restic
   ```
4. **Restore the manifest, then the system layer from it.**
   ```bash
   R=/mnt/e/WSLBackups/restic
   K=/mnt/c/Users/natha/AppData/Local/WslResilience/restic.key
   M=/home/natha/.local/state/oversteward/rebuild-manifest
   ~/.local/bin/restic restore latest --repo "$R" --password-file "$K" --target / --include "$M"
   cat "$M/os-release"                         # the release it was taken from
   sudo cp "$M/wsl.conf" /etc/wsl.conf
   sudo cp -r "$M/apt/." /etc/apt/             # sources, preferences, keyrings, trusted.gpg.d
   sudo cp -n "$M"/usr-share-keyrings/* /usr/share/keyrings/
   ```
   Then from PowerShell `wsl --shutdown`, and reopen the distro so
   `/etc/wsl.conf` (systemd, the default user, the boot command) takes effect.
   Reinstall the packages:
   ```bash
   sudo apt-get update
   sudo apt-cache dumpavail | sudo dpkg --merge-avail
   sudo dpkg --set-selections < "$M/dpkg-selections.txt"
   sudo apt-get -y dselect-upgrade
   xargs -a "$M/apt-mark-manual.txt" sudo apt-mark manual > /dev/null
   ```
   A source whose `Signed-By` key lives outside the manifest fails
   `apt-get update` until its vendor's setup is rerun. On 2026-12-17 that was
   the PostgreSQL source (`pgdg.list`), whose key its setup script placed in
   `/usr/share/postgresql-common/pgdg/`, owned by no package. Move that source
   file aside, finish, rerun the vendor's setup, and put it back.
5. **Restore `/home/natha`:**
   ```bash
   ~/.local/bin/restic restore latest --repo "$R" --password-file "$K" \
       --target / --include /home/natha
   ```
   Then regenerate the trees the backup excludes: each repo's `.venv`
   (`uv sync --extra dev`) and `node_modules`; `~/.cache`, `~/.npm`,
   `~/.vscode-server` and `~/.ollama` refill as their tools run (re-pull Ollama
   models); `~/grantspider/data/irs_cache` refills as GrantSpider fetches.
6. **Re-enable the system units** the old distro had enabled and the new one
   does not:
   ```bash
   comm -13 <(systemctl list-unit-files --state=enabled --no-legend | awk '{print $1}' | sort) \
            <(awk '{print $1}' "$M/systemd-enabled-units.txt" | sort) \
       | xargs -r sudo systemctl enable
   ```
7. **Finish** in the restored distro and then on Windows:
   ```bash
   cd /home/natha/OverSteward
   systemctl --user daemon-reload
   systemctl --user enable --now home-backup.timer
   .venv/bin/python scripts/backup_home.py       # a verified backup now; expect exit 0
   .venv/bin/python scripts/backup_health.py     # expect exit 0
   ```
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-WslResilience.ps1   # from ops\wsl
   ```
   `backup_health.py` exits 0 whenever it could measure, so read its rows too:
   every one should be OK.

With a current backup the only loss is the changes since the last verified
restic backup, at most about a day.

---

## 4. Standing policy (defense-in-depth — prevention can't be trusted)

You **cannot** fully stop WSL from updating itself
([#10799](https://github.com/microsoft/WSL/issues/10799),
[#12675](https://github.com/microsoft/WSL/discussions/12675)), and on Windows 11
Home there is no `gpedit`. So the policy is layered, and the last three layers are
the ones that actually save you:

1. **Reduce silent updates (best-effort).** `Set-WslUpdatePolicy.ps1` documents
   the levers and can disable Store auto-download (`-Apply`, elevated). Also
   pause Windows Update in ~5-week cycles.
2. **Update deliberately, never bare.** Run `Update-WslSafely.ps1` instead of
   `wsl --update` — it verifies integrity and auto-rolls-back on failure. Do it
   in a window where you can afford recovery (not before something time-critical).
3. **Integrity gate.** `Test-WslIntegrity.ps1` runs 30 minutes after every
   logon (via the scheduled task) and alerts if an update broke the platform
   or the backup is behind — so you learn at logon, not mid-task, and not when
   you need the backup.
4. **The daily backup.** `home-backup.timer` backs up `/home/natha` with
   restic at 04:00, with the distro running, to `E:\WSLBackups\restic`
   (separate physical drive from C:), and first captures the rebuild manifest
   of the system layer into the same snapshot. A wipe becomes Path C: a fresh
   distro, rebuilt from the manifest, with `/home/natha` restored. Until
   OS#895 a monthly full export of the distro was the rebuild point; it could
   run only on an idle distro, the estate is never idle, and it was retired.
5. **Backup checks** — two readers of the same marker, so one of them works
   whatever is down:
   - **The health sweep**, `scripts/backup_health.py`, a session-start sweep,
     inside the distro: the restic repository's latest snapshot (RED over
     48 h), the verified-restore marker `restic.last-ok` and its C: mirror, the
     rebuild manifest in that snapshot (RED absent, incomplete or over 48 h),
     and free space on E: against the repository's size. See
     [the health sweep](../../ops/wsl/README.md#the-health-sweep-is-the-backup-current-and-complete).
   - **The logon canary**, `Test-WslIntegrity.ps1` from the logon task, on
     Windows, so it alerts with the distro dead: the C: mirror of
     `restic.last-ok` (`RESTIC:`, over 48 h). Its threshold equals the sweep's,
     pinned by a test.

**Cadence & retention defaults:** the restic backup daily at 04:00
(`home-backup.timer`, `Persistent=true`), keeping a snapshot for each of the
last 14 days, 8 weeks and 6 months, each success stamping
`~/.local/state/oversteward/backup/restic.last-ok` - see
[the daily home backup](../../ops/wsl/README.md#the-daily-home-backup-restic-with-the-distro-running).
Monthly deliberate update via `Update-WslSafely.ps1`. Keep the last-good WSL MSI
beside the backup so Path B/C never waits on a download. Docker Desktop volumes
live in the `docker-desktop` distro and are **not** in the backup.

**Test the restore quarterly** — a backup never restored is not a backup. The
daily run already restores one file; this restores the manifest and compares it
with the live one:
```bash
R=/mnt/e/WSLBackups/restic
K=/mnt/c/Users/natha/AppData/Local/WslResilience/restic.key
M=/home/natha/.local/state/oversteward/rebuild-manifest
T=$(mktemp -d)
~/.local/bin/restic restore latest --repo "$R" --password-file "$K" --target "$T" --include "$M"
diff -r "$T$M" "$M" && echo "manifest restores intact"
```
A difference is expected only when the manifest was recaptured after the
latest snapshot.

## 5. Tradeoffs (chosen defaults in **bold**)

- **Update cadence:** pinning/delaying updates **delays security fixes**. Mitigated
  by a *monthly* deliberate window rather than freezing forever — the regression
  is fixed in later builds, so staying current (carefully) is the goal.
- **Rebuild speed vs a backup that runs:** a full-distro image would restore
  in one import, but taking one stops every process in the distro, so it could
  run only when the distro was idle, and the estate never is. **The rebuild is
  scripted from the manifest instead** (Path C): slower, but its source is
  refreshed every day.
- **`run only when logged on`:** the logon task needs **no stored password** but
  only fires while you're logged in (which is also what lets its alert dialog
  show); `StartWhenAvailable` makes it catch up.

## 6. One-paragraph summary

WSL app updates can silently break the Linux platform by removing
`system.vhd`/`modules.vhd`, taking every distro and Docker Desktop down at once.
Because the update cannot be reliably prevented on Windows 11 Home, this process
is defense-in-depth: reduce silent updates where possible, **never** run a bare
`wsl --update` (use `Update-WslSafely.ps1`, which verifies and auto-rolls-back),
catch breakage and a stale backup at logon with an integrity gate, and back up
`/home/natha` daily with restic to a separate drive, carrying a manifest of the
system layer, so any wipe is a fresh distro rebuilt from that manifest and a
`restic restore` instead of a four-hour crisis. Scripts live in `ops/wsl/`;
install with `Install-WslResilience.ps1`.
