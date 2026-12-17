# ABOUTME: Installer - deploy the WSL resilience scripts to a Windows path and register the logon check.
# ABOUTME: NATHAN RUNS THIS on Windows (PowerShell). System-touching; review before running.
#requires -Version 5

<#
.SYNOPSIS
  Deploy the resilience scripts to a Windows-native folder, register the logon
  integrity check, and remove the retired export-based backup tasks.

.DESCRIPTION
  WHY DEPLOY OUT OF THE REPO: the canonical scripts live in the OverSteward repo
  inside WSL (\\wsl.localhost\...). Task Scheduler cannot reliably reach that
  path - and the integrity check specifically must run even when WSL is broken,
  which is exactly when the WSL filesystem is unreachable. So this copies the
  scripts to a Windows-native folder and points the task there. Re-run after
  changing the repo scripts to redeploy.

  Task registered (in the current user's context, "run only when logged on",
  so no stored password is needed):
    - "WSL Integrity Check"      -> Test-WslIntegrity.ps1 30 minutes after logon;
                                    pops an alert dialog carrying the gate's own
                                    output if the platform is broken or the
                                    restic backup is behind (restic.last-ok in
                                    InstallDir over 48 h). After days closed,
                                    home-backup.timer's Persistent catch-up runs
                                    when the distro starts; the delay lets one
                                    started soon after logon finish before the
                                    marker is judged.

  The distro is backed up by the daily restic backup of /home/natha inside it
  (home-backup.timer), which carries the rebuild manifest of the system layer
  (ops/wsl/README.md). The full-distro export tasks it replaced, monthly and
  weekly before that, are unregistered if an earlier install left them, and
  their deployed script is removed.

  This does NOT change update settings - run Set-WslUpdatePolicy.ps1 separately
  (elevated) if you want the Store auto-download key set.

.PARAMETER InstallDir
  Windows folder to deploy scripts into. Default: %LOCALAPPDATA%\WslResilience.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-WslResilience.ps1
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'WslResilience')
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

# 1. Deploy scripts to a Windows-native folder.
if (-not (Test-Path -LiteralPath $InstallDir)) {
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
}
$scripts = @('Test-WslIntegrity.ps1', 'Update-WslSafely.ps1', 'Set-WslUpdatePolicy.ps1')
foreach ($s in $scripts) {
    Copy-Item -LiteralPath (Join-Path $here $s) -Destination (Join-Path $InstallDir $s) -Force
}
Write-Host "Deployed scripts to $InstallDir" -ForegroundColor Green

$gatePath = Join-Path $InstallDir 'Test-WslIntegrity.ps1'

# 2. Retired backup tasks and the script they ran: removed if an earlier install left them.
$retired = @{ Tasks = @('WSL Weekly Backup', 'WSL Monthly Backup'); Script = 'Backup-Wsl.ps1' }
foreach ($task in $retired.Tasks) {
    if ((Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) -and
        $PSCmdlet.ShouldProcess($task, 'Unregister-ScheduledTask')) {
        Unregister-ScheduledTask -TaskName $task -Confirm:$false
        Write-Host "Removed the retired task '$task'." -ForegroundColor Green
    }
}
$retiredScript = Join-Path $InstallDir $retired.Script
if ((Test-Path -LiteralPath $retiredScript) -and
    $PSCmdlet.ShouldProcess($retiredScript, 'Remove-Item')) {
    Remove-Item -LiteralPath $retiredScript -Force
    Write-Host "Removed the retired script $retiredScript." -ForegroundColor Green
}

# 3. Logon integrity check; on failure the dialog shows the gate's own output,
#    which names each problem (VHD, WSL, RESTIC). A gate that throws
#    alerts too: the task runs hidden, so an uncaught error would be silent.
$logonCmd = "try { `$out = & '$gatePath' -Quiet -StateDir '$InstallDir' *>&1 | Out-String; `$code = `$LASTEXITCODE } catch { `$out = 'WSL integrity check could not run: ' + `$_; `$code = 1 }; if (`$code -ne 0) { Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show(`$out,'WSL RESILIENCE ALERT','OK','Error') }"
$logonArgs = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command `"$logonCmd`""
$logonAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $logonArgs
# Scope the logon trigger to the current user — a bare -AtLogOn is an "any user"
# (machine-wide) trigger that requires elevation; per-user does not.
$logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
# Wait 30 minutes: after days closed, home-backup.timer's Persistent catch-up runs
# once the distro starts, and the restic marker should be judged after it. The
# one run in the journal on 2026-10-14 took 17 s (journalctl --user -u home-backup).
$logonTrigger.Delay = 'PT30M'
$logonSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable
if ($PSCmdlet.ShouldProcess('WSL Integrity Check', 'Register-ScheduledTask')) {
    Register-ScheduledTask -TaskName 'WSL Integrity Check' -Action $logonAction -Trigger $logonTrigger `
        -Settings $logonSettings -Description 'WSL platform integrity and backup-age check 30 minutes after logon; alerts if broken or behind (OverSteward WSL resilience).' -Force | Out-Null
    Write-Host "Registered 'WSL Integrity Check' (30 minutes after logon)." -ForegroundColor Green
}

Write-Host "`nDone. Verify with:  Get-ScheduledTask -TaskName 'WSL *'" -ForegroundColor Cyan
Write-Host "Uninstall:  Unregister-ScheduledTask -TaskName 'WSL Integrity Check' -Confirm:`$false"
