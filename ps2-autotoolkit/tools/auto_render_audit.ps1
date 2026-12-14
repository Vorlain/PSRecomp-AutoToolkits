param(
    [Parameter(Mandatory=$true)][string]$ExePath,
    [int]$TimeoutSec = 50
)
$workDir = Split-Path -Parent $ExePath
$p = Start-Process -FilePath $ExePath -WorkingDirectory $workDir -PassThru
if (-not $p.WaitForExit($TimeoutSec * 1000)) {
    $p.Kill()
    Write-Host "[AUTO-AUDIT] Capture window complete (${TimeoutSec}s)"
} else {
    Write-Host "[AUTO-AUDIT] Process exited with code $($p.ExitCode)"
}
$report = Join-Path $workDir "render_audit.txt"
if (Test-Path $report) {
    Get-Content $report
} else {
    Write-Warning "render_audit.txt not found in $workDir"
}
