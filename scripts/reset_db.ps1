<#
.SYNOPSIS
  Wipes the Asclepius simulation database so the next backend start reseeds.
.DESCRIPTION
  Stop the backend (close its window or kill the uvicorn process) first -
  SQLite WAL files cannot be safely removed while the server is writing.
.EXAMPLE
  powershell -File scripts\reset_db.ps1          # prompts
  powershell -File scripts\reset_db.ps1 -Force   # no prompt
#>
param([switch]$Force)

$dataDir = Join-Path $PSScriptRoot "..\backend\data"
$files = Get-ChildItem -Path $dataDir -Filter "asclepius.db*" -ErrorAction SilentlyContinue

if (-not $files) {
    Write-Host "No database files found in $dataDir - nothing to do."
    exit 0
}

if (-not $Force) {
    $answer = Read-Host "Delete $($files.Count) database file(s)? Simulation restarts from day zero [y/N]"
    if ($answer -ne "y") { Write-Host "Aborted."; exit 1 }
}

# refuse to run while the API is listening
$conn = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($conn) {
    Write-Warning "Backend still running on :8000 (pid $($conn[0].OwningProcess)). Stop it first."
    exit 1
}

$files | Remove-Item -Force
Write-Host "Deleted:"; $files | ForEach-Object { Write-Host "  $($_.Name)" }
Write-Host "Next backend start will seed a fresh simulation."
