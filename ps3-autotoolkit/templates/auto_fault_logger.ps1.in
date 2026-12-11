param([string]$WatchDir = (Get-Location).Path)
Get-EventSubscriber | Unregister-Event -ErrorAction SilentlyContinue
if ($Global:RecompWatcher) { $Global:RecompWatcher.Dispose(); $Global:RecompWatcher = $null }

$Global:RecompWatcher = New-Object System.IO.FileSystemWatcher $WatchDir, "*.txt"
$Global:RecompWatcher.IncludeSubdirectories = $true
$Global:RecompWatcher.NotifyFilter = [System.IO.NotifyFilters]'LastWrite, FileName'
$Global:RecompWatcher.EnableRaisingEvents = $true

Register-ObjectEvent -InputObject $Global:RecompWatcher -EventName Changed -SourceIdentifier "RecompLogWatcher" -Action {
    $p = $Event.SourceEventArgs.FullPath
    if ($p -match "boot_err\.txt|crash\.txt|rsx_render_audit\.txt") {
        Start-Sleep -Milliseconds 300
        $hit = Get-Content $p -Tail 10 -ErrorAction SilentlyContinue | Where-Object { $_ -match "crash|last_pc=|Exit|error|LV2-STUB|HLE-STUB|Stalls" } | Select-Object -Last 1
        if ($hit) {
            $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
            $logOut = Join-Path (Split-Path $p) "watcher_log.txt"
            Add-Content -Path $logOut -Value "[$ts] $hit" -Encoding UTF8
        }
    }
} | Out-Null
Write-Host "[Background Watcher Active -> $WatchDir]" -ForegroundColor Green