# Restarts the Research Scout daemon if it stops.
# The daemon holds a lock file, so a second copy exits by itself.
param([string]$Python = "")

$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$logDir = Join-Path $projectDir "logs"
$pidFile = Join-Path $projectDir "data\daemon.pid"
New-Item -ItemType Directory -Path $logDir -Force | Out-Null

if (-not $Python) {
    $venvPython = Join-Path $projectDir ".venv\Scripts\python.exe"
    $Python = if (Test-Path $venvPython) { $venvPython } else { "python" }
}

function Write-Log($message) {
    $entry = "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $message"
    Add-Content -Path (Join-Path $logDir "watchdog.log") -Value $entry
    Write-Host $entry
}

function Test-Daemon {
    if (-not (Test-Path $pidFile)) { return $false }
    $daemonPid = (Get-Content $pidFile -Raw).Trim()
    if ($daemonPid -notmatch '^\d+$') { return $false }
    # Get-Process has no CommandLine in Windows PowerShell 5.1, so ask WMI.
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $daemonPid" -ErrorAction SilentlyContinue
    return [bool]($process -and $process.CommandLine -like "*run.py*--daemon*")
}

Write-Log "Watchdog started"
while ($true) {
    if (-not (Test-Daemon)) {
        Write-Log "Daemon is not running, starting it"
        try {
            Start-Process -FilePath $Python -ArgumentList "run.py", "--daemon" -WorkingDirectory $projectDir `
                -RedirectStandardOutput (Join-Path $logDir "daemon.log") `
                -RedirectStandardError (Join-Path $logDir "daemon_error.log") -WindowStyle Hidden
        } catch {
            Write-Log "Could not start the daemon: $_"
        }
    }
    Start-Sleep -Seconds 60
}
