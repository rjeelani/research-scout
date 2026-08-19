# Watchdog script for Research Scout daemon
# Run in background: Start-Process powershell -ArgumentList "-File watchdog.ps1" -WindowStyle Hidden
# Or: nohup powershell -File watchdog.ps1 &

$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$logDir = Join-Path $projectDir "logs"
$watchdogLog = Join-Path $logDir "watchdog.log"

if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

function Write-Log($message) {
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $entry = "[$timestamp] $message"
    Add-Content -Path $watchdogLog -Value $entry
    Write-Host $entry
}

Write-Log "Watchdog started"

while ($true) {
    $daemonProcess = Get-Process python -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*run.py*--daemon*" }

    if (-not $daemonProcess) {
        Write-Log "Daemon not running. Restarting..."
        try {
            Start-Process -FilePath "python" -ArgumentList "run.py", "--daemon" `
                -WorkingDirectory $projectDir `
                -RedirectStandardOutput (Join-Path $logDir "daemon.log") `
                -RedirectStandardError (Join-Path $logDir "daemon_error.log") `
                -NoNewWindow
            Write-Log "Daemon restarted successfully"
        } catch {
            Write-Log "Failed to restart daemon: $_"
        }
    }

    Start-Sleep -Seconds 60
}
